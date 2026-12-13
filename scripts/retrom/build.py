#!/usr/bin/env python3
"""Build the isolated MAME dynamic-linking experiment with a pinned SDK."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build" / "retrom"


def run(argv, **kwargs):
    print("+", " ".join(map(str, argv)), flush=True)
    subprocess.run(list(map(str, argv)), cwd=ROOT, check=True, **kwargs)


def toolchain():
    sdk = Path(os.environ["RETROM_EMSDK_ROOT"]).resolve()
    emscripten = sdk / "upstream" / "emscripten"
    version = (emscripten / "emscripten-version.txt").read_text().strip().strip('"')
    if version != "3.1.74":
        raise RuntimeError(f"Expected Emscripten 3.1.74, received {version}")
    node = sdk / "node/20.18.0_64bit/bin/node"
    if subprocess.check_output([node, "--version"]).decode().strip() != "v20.18.0":
        raise RuntimeError("Expected the Emscripten SDK's Node.js 20.18.0")
    env = dict(os.environ)
    env.update(EMSCRIPTEN=str(emscripten), RETROM_MAME_COMPRESSION_NODE=str(node), RETROM_DYLINK_POC="1",
               EM_CACHE=str(BUILD / "emscripten-cache"))
    env["PATH"] = str(emscripten) + ":" + env["PATH"]
    return env


def generate(name, sources, env):
    project = ROOT / "build" / "projects" / "retro" / f"mame{name}" / "gmake-asmjs"
    flags = ["SUBTARGET=" + name, "SOURCES=" + ",".join(sources), "OSD=retro",
             "CONFIG=libretro", "CC=emcc", "CXX=em++", "LD=em++", "AR=emar",
             "PTR64=0", "NOASM=1", "NOWERROR=1", "NO_OPENGL=1", "USE_QTDEBUG=0",
             "NO_USE_MIDI=1", "NO_USE_PORTAUDIO=1",
             "NO_USE_BGFX=1", "DONT_USE_NETWORK=1",
             "PRECOMPILE=0", "OPTIMIZE=s", "SYMBOLS=0", "REGENIE=1"]
    run(["make", "-j12", *flags, "generate", str(project.relative_to(ROOT) / "Makefile")], env=env)
    return project


def load_families(pilot=False):
    families = json.loads((ROOT / "scripts/retrom/families.json").read_text())
    legacy = json.loads((ROOT / "scripts/retrom/legacy_arcade_sources.json").read_text())
    if not pilot:
        if legacy["schemaVersion"] != 1 or legacy["oldMachineCount"] != 5294:
            raise RuntimeError("Arcade source inventory mismatch")
        families.update(legacy["families"])
        additions = json.loads((ROOT / "scripts/retrom/arcade_source_additions.json").read_text())
        for name, family in additions.items():
            current = families.get(name, family)
            families[name] = {
                **current,
                "sources": sorted(set(current["sources"]) | set(family["sources"])),
            }
    else:
        families["pacman"]["arcade"] = True
    return families, legacy


def main():
    output = Path(sys.argv[1]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    BUILD.mkdir(parents=True, exist_ok=True)
    env = toolchain()
    if not (ROOT / "3rdparty/genie/bin/linux/genie").is_file():
        host = ["make", "-C", ROOT / "3rdparty/genie/build/gmake.linux", "CC=gcc", "CXX=g++", "AR=ar"]
        run([*host, "clean"])
        run([*host, "-j4"])
    families, legacy = load_families(os.environ.get("RETROM_MAME_ARCADE_PILOT") == "1")
    projects = {name: generate("poc_" + name, family["sources"], env)
                for name, family in families.items()}
    union = sorted({source for family in families.values() for source in family["sources"]})
    project = generate("poc_all", union, env)
    # The final link is owned by link.py; upstream's executable link and unused
    # headless-stripped libraries stay unbuilt.
    skip_libraries = {"poc_all", "dasm", "lua", "lualibs", "linenoise", "sqlite3"}
    libraries = sorted(path.stem for path in project.glob("*.make") if path.stem not in skip_libraries)
    run(["make", "-C", project, "config=libretro", "-j" + os.environ.get("RETROM_BUILD_JOBS", "12"),
         *libraries], env=env)
    from link import link_all
    with tempfile.TemporaryDirectory(prefix="poc-build.", dir=BUILD) as temporary:
        poc = Path(temporary)
        link_all(ROOT, BUILD, poc, project, projects, families, env)
        if os.environ.get("RETROM_MAME_ARCADE_PILOT") != "1":
            included = {driver for family in families.values() for driver in family["drivers"]}
            missing = set(legacy["requiredCurrentNames"]) - included
            if missing:
                raise RuntimeError(f"Current Arcade driver coverage incomplete: {sorted(missing)[:20]}")
        run([sys.executable, ROOT / "scripts/retrom/generate_arcade_dat.py", poc,
             env["RETROM_MAME_COMPRESSION_NODE"]], env=env)
        from product_package import product_package
        product_package(ROOT, poc, output, Path(env["EMSCRIPTEN"]))
        shutil.copytree(poc, BUILD / "poc-current", dirs_exist_ok=True)


if __name__ == "__main__":
    main()
