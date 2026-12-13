import unittest
from build_graph import closed_common, reachable_objects, select_partition


class SharedBoundaryTests(unittest.TestCase):
    def test_shared_device_with_private_dependency_remains_inside_families(self):
        definitions = {"bus": {"bus.o"}, "card": {"card.o"}, "cpu": {"cpu.o"}}
        required = {"bus.o": {"card"}, "cpu.o": {"memcpy"}}
        self.assertEqual(closed_common({"bus.o", "cpu.o"}, definitions, required), {"cpu.o"})

    def test_removal_propagates_to_shared_dependents(self):
        definitions = {"a": {"a.o"}, "b": {"b.o"}, "private": {"private.o"}}
        required = {"a.o": {"b"}, "b.o": {"private"}}
        self.assertEqual(closed_common({"a.o", "b.o"}, definitions, required), set())

    def test_closed_cycle_and_alternate_weak_definition_can_be_shared(self):
        definitions = {"a": {"a.o"}, "b": {"b.o"}, "helper": {"a.o", "private.o"}}
        required = {"a.o": {"b"}, "b.o": {"a", "helper"}}
        self.assertEqual(closed_common({"a.o", "b.o"}, definitions, required), {"a.o", "b.o"})

    def test_reachable_objects_prefers_strong_and_skips_core_and_unused_siblings(self):
        strong = {"m68000": {"m68000.o"}, "m68008": {"m68008.o"}, "helper": {"helper.o"}}
        weak = {"tpl": {"unrelated_a.o", "m68000.o"}}
        undef = {"m68000.o": {"helper", "core_sym", "tpl"}}
        closure = reachable_objects(
            seed_undefs={"m68000", "core_sym"},
            local_defs=set(),
            core_defs={"core_sym"},
            strong_defs=strong,
            weak_defs=weak,
            pool_undefs=undef,
        )
        self.assertEqual(closure, {"m68000.o", "helper.o"})
        self.assertNotIn("m68008.o", closure)
        self.assertNotIn("unrelated_a.o", closure)

    def test_select_partition_respects_threshold_and_keeps_formats_private(self):
        family_reachable = {
            f"f{i}": {"z80.o", "fmt.o"} if i < 6 else {"z80.o"}
            for i in range(6)
        }
        family_reachable["f0"].add("voodoo.o")
        family_reachable["f1"].add("voodoo.o")
        strong = {"z80": {"z80.o"}, "fmt": {"fmt.o"}, "voodoo": {"voodoo.o"}, "ram": {"ram.o"}}
        common, specific = select_partition(
            family_reachable,
            strong_defs=strong,
            weak_defs={},
            pool_undefs={},
            core_defs=set(),
            core_required={"ram.o"},
            excluded_from_common={"fmt.o"},
            min_shared_families=6,
        )
        self.assertEqual(common, ["ram.o", "z80.o"])
        self.assertEqual(specific["f0"], ["fmt.o", "voodoo.o"])
        self.assertEqual(specific["f1"], ["fmt.o", "voodoo.o"])
        self.assertEqual(specific["f2"], ["fmt.o"])


if __name__ == "__main__":
    unittest.main()
