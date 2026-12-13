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
        for prefix in ("src/devices/cpu/", "src/devices/sound/"):
            self.assertIn(f"$(OBJDIR)/{prefix}%%.o: ALL_CFLAGS += -O2", devices_lua)
            self.assertIn(f"$(OBJDIR)/{prefix}%%.o: ALL_CXXFLAGS += -O2", devices_lua)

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


if __name__ == "__main__":
    unittest.main()
