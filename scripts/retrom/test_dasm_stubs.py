"""Unit tests for headless P2a subsystem stripping and WASM disassembler stubs."""
from pathlib import Path
import struct
import unittest

import dasm_stubs

ROOT = Path(__file__).resolve().parents[2]


def _leb_u(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def _section(sec_id, payload):
    return bytes([sec_id]) + _leb_u(len(payload)) + payload


def _make_relocatable_wasm(func_imports, data_undefs, defined_data=()):
    # Type section: collect unique signatures
    sigs = []
    val_code = {"i32": 0x7F, "i64": 0x7E}
    for _, sig in func_imports:
        if sig not in sigs:
            sigs.append(sig)
    type_body = _leb_u(len(sigs)) + b"".join(
        b"\x60" + _leb_u(len(p)) + bytes(val_code[t] for t in p)
        + _leb_u(len(r)) + bytes(val_code[t] for t in r)
        for p, r in sigs
    )
    # Import section
    imp_entries = []
    for name, sig in func_imports:
        nb = name.encode("utf-8")
        imp_entries.append(b"\x03env" + _leb_u(len(nb)) + nb + b"\x00" + _leb_u(sigs.index(sig)))
    imp_body = _leb_u(len(imp_entries)) + b"".join(imp_entries)
    # Linking custom section (WASM_SYMBOL_TABLE = 8)
    syms = []
    for idx, (name, _) in enumerate(func_imports):
        syms.append(b"\x00" + _leb_u(0x10) + _leb_u(idx))
    for name in data_undefs:
        nb = name.encode("utf-8")
        syms.append(b"\x01" + _leb_u(0x10) + _leb_u(len(nb)) + nb)
    for name in defined_data:
        nb = name.encode("utf-8")
        syms.append(b"\x01" + _leb_u(0x00) + _leb_u(len(nb)) + nb + _leb_u(0) + _leb_u(0) + _leb_u(4))
    symtab = _leb_u(len(syms)) + b"".join(syms)
    linking_payload = _leb_u(7) + b"linking" + _leb_u(2) + b"\x08" + _leb_u(len(symtab)) + symtab
    return (
        b"\x00asm\x01\x00\x00\x00"
        + _section(1, type_body)
        + _section(2, imp_body)
        + _section(0, linking_payload)
    )


class DasmStubTests(unittest.TestCase):
    def test_parses_unresolved_disassembler_funcs_and_data_respecting_known_defined(self):
        wasm_bytes = _make_relocatable_wasm(
            func_imports=[
                ("_ZN16z80_disassemblerC1Ev", (("i32",), ("i32",))),
                ("_ZN23hyperstone_disassemblerC1EPNS_6configE", (("i32", "i32"), ("i32",))),
                ("_ZN23device_disasm_interfaceC2ERK14machine_configR8device_t", (("i32", "i32", "i32"), ("i32",))),
                ("_Z10normal_funv", ((), ())),
            ],
            data_undefs=["_ZTV18mips3_disassembler", "_ZTV12other_device"],
            defined_data=["_ZTV16local_disassembler"],
        )
        defined, undef_funcs, undef_data = dasm_stubs._parse_wasm_object(wasm_bytes)
        self.assertIn("_ZTV16local_disassembler", defined)
        self.assertIn("_ZN16z80_disassemblerC1Ev", undef_funcs)
        self.assertEqual(undef_funcs["_ZN23hyperstone_disassemblerC1EPNS_6configE"], (("i32", "i32"), ("i32",)))
        self.assertIn("_ZTV18mips3_disassembler", undef_data)

    def test_render_stub_assembly_returns_this_for_constructors_and_hidden_visibility(self):
        asm = dasm_stubs.render_stub_assembly(
            {
                "_ZN23hyperstone_disassemblerC1EPNS_6configE": (("i32", "i32"), ("i32",)),
                "_ZN18mips3_disassembler8dasm_oneEv": (("i32",), ("i32",)),
                "_ZN15sh_disassembler5resetEv": (("i32",), ()),
            },
            ["_ZTV18mips3_disassembler"],
        )
        self.assertIn(".hidden _ZN23hyperstone_disassemblerC1EPNS_6configE", asm)
        self.assertIn("local.get 0\n    return", asm)
        self.assertIn("i32.const 0\n    return", asm)
        self.assertIn('.section .rodata._ZTV18mips3_disassembler,"",@', asm)
        self.assertIn(".hidden _ZTV18mips3_disassembler", asm)

    def test_headless_p2a_lua_http_debug_ui_guards_present(self):
        frontend_lua = (ROOT / "scripts/src/mame/frontend.lua").read_text()
        self.assertIn('os.getenv("RETROM_DYLINK_POC") ~= "1"', frontend_lua)
        emu_lua = (ROOT / "scripts/src/emu.lua").read_text()
        self.assertIn("src/emu/http_stub.cpp", emu_lua)
        self.assertIn("src/emu/debug/debug_stub.cpp", emu_lua)
        main_lua = (ROOT / "scripts/src/main.lua").read_text()
        self.assertIn('os.getenv("RETROM_DYLINK_POC") ~= "1"', main_lua)


if __name__ == "__main__":
    unittest.main()
