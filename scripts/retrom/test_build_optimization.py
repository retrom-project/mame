"""Regression checks for MAME WASM size/optimization configuration (P0b + P1)."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[2]


class BuildOptimizationTests(unittest.TestCase):
    def test_libretro_video_buffer_is_dynamically_allocated(self):
        source = (ROOT / "src/osd/libretro/libretro-internal/libretro.cpp").read_text()
        self.assertIsNone(re.search(r"videoBuffer\s*\[", source), "videoBuffer must not be a static array")
        self.assertIn("std::vector<video_pixel_t> videoBuffer", source)
        self.assertIn("ensure_video_buffer(", source)
        self.assertIn("free_video_buffer()", source)

    def test_build_uses_os_with_hot_cpu_and_sound_o2_overrides(self):
        build_py = (ROOT / "scripts/retrom/build.py").read_text()
        self.assertIn('"OPTIMIZE=s"', build_py)
        self.assertNotIn('"OPTIMIZE=2"', build_py)
        devices_lua = (ROOT / "scripts/src/devices.lua").read_text()
        for prefix in ("src/devices/cpu/", "src/devices/sound/", "src/devices/video/"):
            self.assertIn(f"$(OBJDIR)/{prefix}%%.o: ALL_CFLAGS += -O2", devices_lua)
            self.assertIn(f"$(OBJDIR)/{prefix}%%.o: ALL_CXXFLAGS += -O2", devices_lua)
        self.assertIn("$(OBJDIR)/src/devices/machine/intelfsh.o: ALL_CXXFLAGS += -O2", devices_lua)
        for prefix in ("src/devices/cpu/psx/", "src/devices/cpu/tms57002/", "src/devices/cpu/mn10200/"):
            self.assertIn(f"$(OBJDIR)/{prefix}%%.o: ALL_CXXFLAGS += -O3", devices_lua)
        emu_lua = (ROOT / "scripts/src/emu.lua").read_text()
        for obj in ("schedule", "diexec", "sound", "resampler", "screen", "video", "render",
                    "tilemap", "attotime", "emumem", "emumem_hem", "emumem_hep", "emumem_het",
                    "emumem_hedp", "emumem_aspace", "devcb"):
            self.assertIn(f"$(OBJDIR)/src/emu/{obj}.o: ALL_CXXFLAGS += -O2", emu_lua)
        retro_lua = (ROOT / "scripts/src/osd/retro.lua").read_text()
        self.assertIn("$(OBJDIR)/src/osd/modules/render/drawretro.o: ALL_CXXFLAGS += -O2", retro_lua)
        main_lua = (ROOT / "scripts/src/main.lua").read_text()
        self.assertIn("$(OBJDIR)/src/osd/libretro/libretro-internal/libretro.o: ALL_CXXFLAGS += -O2", main_lua)

    def test_link_disables_assertions_and_lowers_initial_memory(self):
        link_py = (ROOT / "scripts/retrom/link.py").read_text()
        self.assertIn('"-sASSERTIONS=0"', link_py)
        self.assertNotIn('"-sASSERTIONS=1"', link_py)
        self.assertIn('"-sALLOW_MEMORY_GROWTH=1"', link_py)
        match = re.search(r'"-sINITIAL_MEMORY=(\d+)"', link_py)
        self.assertIsNotNone(match)
        initial_memory = int(match.group(1))
        self.assertGreaterEqual(initial_memory, 16 * 1024 * 1024)
        self.assertLessEqual(initial_memory, 32 * 1024 * 1024)
        self.assertEqual(initial_memory % 65536, 0)

    def test_headless_ui_initialize_applies_throttle_option(self):
        mame_cpp = (ROOT / "src/frontend/mame/mame.cpp").read_text()
        match = re.search(r"void mame_machine_manager::ui_initialize\([^)]*\)\s*\{(.*?)\n\}", mame_cpp, re.S)
        self.assertIsNotNone(match)
        self.assertIn("machine.video().set_throttled(machine.options().throttle());", match.group(1))

    def test_neogeo_uses_classic_retropad_layout_in_retrom_build(self):
        input_retro = (ROOT / "src/osd/modules/input/input_retro.cpp").read_text()
        # Default classic layout [B, A, Y, X, L, R] matches FBNeo RETROPAD_CLASSIC.
        self.assertIn(
            "   button_mapping[0] = RETROPAD_B;\n"
            "   button_mapping[1] = RETROPAD_A;\n"
            "   button_mapping[2] = RETROPAD_Y;\n"
            "   button_mapping[3] = RETROPAD_X;\n"
            "   button_mapping[4] = RETROPAD_L;\n"
            "   button_mapping[5] = RETROPAD_R;",
            input_retro,
        )
        # NeoGeo Mini override must be disabled under RETROM_DYLINK_POC so neogeo/neopcb
        # fall through to the classic layout while preserving Capcom 6-button fighters.
        match = re.search(
            r"#ifndef RETROM_DYLINK_POC\s*\n\s*else if \(\s*core_filename_extract_base\(machine\.system\(\)\.type\.source\(\), true\) == \"neogeo\" \|\|\s*core_filename_extract_base\(machine\.system\(\)\.type\.source\(\), true\) == \"neopcb\"\s*\)\s*\{.*?\}\s*\n#endif",
            input_retro,
            re.S,
        )
        self.assertIsNotNone(match, "neogeo/neopcb NeoGeo Mini override must be guarded by #ifndef RETROM_DYLINK_POC")
        self.assertIn("/* 6-button fighting games (Mainly Capcom", input_retro)


if __name__ == "__main__":
    unittest.main()
