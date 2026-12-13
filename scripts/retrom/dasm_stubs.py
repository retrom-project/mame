"""Generate minimal hidden WASM stubs for unreachable CPU disassembler symbols.

In the headless Retrom build, MAME's interactive debugger is disabled and
device_disasm_interface::get_disassembler() never instantiates any CPU
disassembler. CPU device objects still reference their *_disassembler classes
from dead virtual create_disassembler() vtable slots. Rather than compiling and
shipping ~5 MiB of libdasm.a opcode tables, inspect each module's relocatable
WASM objects for unresolved disassembler function/data symbols and emit tiny
module-local (.hidden) trap/zero stubs with exact WASM signatures.
"""
import hashlib
from pathlib import Path
import subprocess

VALTYPES = {
    0x7F: "i32",
    0x7E: "i64",
    0x7D: "f32",
    0x7C: "f64",
    0x7B: "v128",
    0x70: "funcref",
    0x6F: "externref",
}


def _read_leb_u(buf, pos):
    val = 0
    shift = 0
    while True:
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7


def is_disassembler_symbol(name):
    lower = name.lower()
    return "disassembler" in lower or "dasm" in lower


def _parse_wasm_object(buf):
    """Return (defined_names, undef_funcs, undef_data) for one relocatable WASM .o."""
    if len(buf) < 8 or buf[:8] != b"\x00asm\x01\x00\x00\x00":
        return set(), {}, set()
    pos = 8
    types = []
    func_imports = []
    defined = set()
    undef_funcs = {}
    undef_data = set()
    while pos < len(buf):
        sec_id = buf[pos]
        pos += 1
        sec_size, pos = _read_leb_u(buf, pos)
        end = pos + sec_size
        if sec_id == 1:  # Type
            count, p = _read_leb_u(buf, pos)
            for _ in range(count):
                if buf[p] != 0x60:
                    raise ValueError(f"Unsupported WASM type form: 0x{buf[p]:02x}")
                p += 1
                np, p = _read_leb_u(buf, p)
                params = tuple(VALTYPES[buf[p + i]] for i in range(np))
                p += np
                nr, p = _read_leb_u(buf, p)
                results = tuple(VALTYPES[buf[p + i]] for i in range(nr))
                p += nr
                types.append((params, results))
        elif sec_id == 2:  # Import
            count, p = _read_leb_u(buf, pos)
            for _ in range(count):
                mlen, p = _read_leb_u(buf, p)
                p += mlen
                nlen, p = _read_leb_u(buf, p)
                name = buf[p : p + nlen].decode("utf-8")
                p += nlen
                kind = buf[p]
                p += 1
                if kind == 0:  # func
                    tidx, p = _read_leb_u(buf, p)
                    func_imports.append((name, types[tidx]))
                elif kind == 1:  # table
                    p += 1
                    flags, p = _read_leb_u(buf, p)
                    _, p = _read_leb_u(buf, p)
                    if flags & 1:
                        _, p = _read_leb_u(buf, p)
                elif kind == 2:  # memory
                    flags, p = _read_leb_u(buf, p)
                    _, p = _read_leb_u(buf, p)
                    if flags & 1:
                        _, p = _read_leb_u(buf, p)
                elif kind == 3:  # global
                    p += 2
                elif kind == 4:  # tag
                    p += 1
                    _, p = _read_leb_u(buf, p)
                else:
                    raise ValueError(f"Unsupported WASM import kind: {kind}")
        elif sec_id == 0:  # Custom
            nlen, p = _read_leb_u(buf, pos)
            cname = buf[p : p + nlen].decode("utf-8", "replace")
            p += nlen
            if cname == "linking":
                _, p = _read_leb_u(buf, p)  # version
                while p < end:
                    sub_id = buf[p]
                    p += 1
                    sub_sz, p = _read_leb_u(buf, p)
                    sub_end = p + sub_sz
                    if sub_id == 8:  # WASM_SYMBOL_TABLE
                        scnt, sp = _read_leb_u(buf, p)
                        for _ in range(scnt):
                            skind = buf[sp]
                            sp += 1
                            sflags, sp = _read_leb_u(buf, sp)
                            undef = bool(sflags & 0x10)
                            explicit_name = bool(sflags & 0x40)
                            if skind in (0, 2, 4, 5):  # FUNC, GLOBAL, EVENT, TABLE
                                idx, sp = _read_leb_u(buf, sp)
                                if not undef or explicit_name:
                                    slen, sp = _read_leb_u(buf, sp)
                                    sname = buf[sp : sp + slen].decode("utf-8")
                                    sp += slen
                                elif skind == 0 and idx < len(func_imports):
                                    sname = func_imports[idx][0]
                                else:
                                    sname = ""
                                if sname:
                                    if undef:
                                        if skind == 0 and idx < len(func_imports):
                                            undef_funcs[sname] = func_imports[idx][1]
                                    else:
                                        defined.add(sname)
                            elif skind == 1:  # DATA
                                slen, sp = _read_leb_u(buf, sp)
                                sname = buf[sp : sp + slen].decode("utf-8")
                                sp += slen
                                if undef:
                                    undef_data.add(sname)
                                else:
                                    defined.add(sname)
                                    _, sp = _read_leb_u(buf, sp)  # segment index
                                    _, sp = _read_leb_u(buf, sp)  # offset
                                    _, sp = _read_leb_u(buf, sp)  # size
                            elif skind == 3:  # SECTION
                                _, sp = _read_leb_u(buf, sp)
                            else:
                                raise ValueError(f"Unsupported WASM symbol kind: {skind}")
                    p = sub_end
        pos = end
    return defined, undef_funcs, undef_data


def _iter_object_bytes(paths):
    for path in paths:
        data = Path(path).read_bytes()
        if data.startswith(b"!<arch>\n"):
            pos = 8
            while pos + 60 <= len(data):
                header = data[pos : pos + 60]
                name = header[:16].decode("ascii", "replace").strip()
                size = int(header[48:58].decode("ascii").strip())
                body_start = pos + 60
                body_end = body_start + size
                if name not in ("/", "//", "/SYM64/"):
                    yield data[body_start:body_end]
                pos = body_end + (body_end & 1)
        else:
            yield data


def collect_defined_symbols(inputs):
    """Return the set of all defined symbol names across .o/.a inputs."""
    defined = set()
    for buf in _iter_object_bytes(inputs):
        o_def, _, _ = _parse_wasm_object(buf)
        defined.update(o_def)
    return defined


def collect_unresolved_disassembler_symbols(inputs, known_defined=()):
    """Scan .o/.a inputs and return sorted (undef_funcs, undef_data) for unresolved dasm symbols."""
    defined = set(known_defined)
    undef_funcs = {}
    undef_data = set()
    for buf in _iter_object_bytes(inputs):
        o_def, o_fu, o_du = _parse_wasm_object(buf)
        defined.update(o_def)
        for name, sig in o_fu.items():
            if is_disassembler_symbol(name):
                if name in undef_funcs and undef_funcs[name] != sig:
                    raise RuntimeError(f"Conflicting WASM signature for {name}: {undef_funcs[name]} vs {sig}")
                undef_funcs[name] = sig
        for name in o_du:
            if is_disassembler_symbol(name):
                undef_data.add(name)
    funcs = {name: sig for name, sig in sorted(undef_funcs.items()) if name not in defined}
    data = sorted(name for name in undef_data if name not in defined)
    return funcs, data


def render_stub_assembly(funcs, data):
    lines = [".text"]
    for name, (params, results) in sorted(funcs.items()):
        pstr = ", ".join(params)
        rstr = ", ".join(results)
        # C++ constructors (C1/C2 in Itanium ABI on wasm32) take `this` as param 0
        # and return `this`. Returning param 0 lets CPUs that embed a disassembler
        # member (e.g. e132xs) construct cleanly even when disassembly is disabled.
        if params and params[0] == "i32" and results == ("i32",) and ("C1" in name or "C2" in name):
            body = ["    local.get 0", "    return"]
        elif results == ():
            body = ["    return"]
        elif results == ("i32",):
            body = ["    i32.const 0", "    return"]
        elif results == ("i64",):
            body = ["    i64.const 0", "    return"]
        else:
            body = ["    unreachable"]
        lines.extend([
            f".hidden {name}",
            f".globl {name}",
            f".type {name},@function",
            f"{name}:",
            f"    .functype {name} ({pstr}) -> ({rstr})",
            *body,
            "    end_function",
        ])
    for name in sorted(data):
        lines.extend([
            f'.section .rodata.{name},"",@',
            f".hidden {name}",
            f".globl {name}",
            ".p2align 2",
            f"{name}:",
            "    .skip 16",
            f"    .size {name}, 16",
        ])
    return "\n".join(lines) + "\n"


def build_disassembler_stub(output_obj, inputs, env, known_defined=()):
    """Emit and assemble a module-local .o stub for unresolved disassembler symbols, or None."""
    funcs, data = collect_unresolved_disassembler_symbols(inputs, known_defined=known_defined)
    output_obj = Path(output_obj)
    if not funcs and not data:
        output_obj.unlink(missing_ok=True)
        return None
    asm = render_stub_assembly(funcs, data)
    asm_path = output_obj.with_suffix(".s")
    stamp_path = output_obj.with_suffix(".sha256")
    digest = hashlib.sha256(asm.encode("utf-8")).hexdigest()
    if output_obj.is_file() and stamp_path.is_file() and stamp_path.read_text().strip() == digest:
        return output_obj
    asm_path.write_text(asm)
    emcc = Path(env["EMSCRIPTEN"]) / "emcc"
    subprocess.run([str(emcc), "-c", "-fPIC", str(asm_path), "-o", str(output_obj)], env=env, check=True)
    stamp_path.write_text(digest + "\n")
    return output_obj
