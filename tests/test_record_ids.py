"""Id lanes (tools/research/record_ids.py): lane ids, legacy acceptance, cut-over rules.

Hermetic: temporary directories and in-memory lists only; the last class reads the tracked
registry and map sources of this checkout.
"""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import knowledge_map as km
from tools.research import record_ids as ri

REGISTRY = """
legacy_records = "0468 0900 9801 9880-9883"
legacy_shared_records = "0900 9801"

[[lane]]
id = 67
area = "qemu-a6700"
legacy_claim_max = 9507

[[lane]]
id = 23
area = "libmpr"
legacy_claim_max = 0
"""


class IdFormTest(unittest.TestCase):
    def test_file_names(self):
        self.assertEqual(ri.file_number("0468-ep0.md"), 468)
        self.assertEqual(ri.file_key("0407b1-tree.md"), "0407")  # legacy letter suffix
        self.assertEqual(ri.file_number("6700001-a6700-x.md"), 6700001)
        self.assertEqual(ri.file_key("6700001-a6700-x.md"), "6700001")
        self.assertIsNone(ri.file_number("README.md"))
        # Only exactly seven digits with a non-zero lead are a lane id; anything else that
        # starts with four digits is a legacy number with a suffix, as before.
        for name in ("67001-five.md", "670001-six.md", "67000011-eight.md"):
            self.assertEqual(ri.file_number(name), 6700, name)
        self.assertEqual(ri.file_number("0123456-leading-zero.md"), 123)

    def test_lane_arithmetic_and_format(self):
        self.assertEqual(ri.lane_of(6700001), 67)
        self.assertIsNone(ri.lane_of(9883))
        self.assertEqual(ri.format_eid(468), "E0468")
        self.assertEqual(ri.format_eid(6700001), "E6700001")
        self.assertEqual(ri.next_in_lane(67, [9883, 2300004]), 6700001)
        self.assertEqual(ri.next_in_lane(67, [6700001, 6700007, 2300009]), 6700008)
        self.assertIsNone(ri.next_in_lane(67, [6799999]))
        self.assertGreater(ri.lane_number(ri.LANE_MIN, 0), 9999)  # never equals a legacy number

    def test_number_sets_round_trip(self):
        numbers = {1, 2, 3, 7, 9880, 9881, 9883}
        text = ri.format_number_set(numbers)
        self.assertEqual(text, "0001-0003 0007 9880-9881 9883")
        self.assertEqual(ri.parse_number_set(text), numbers)
        self.assertIsNone(ri.parse_number_set("12 0005-0001"))


class RegistryTest(unittest.TestCase):
    def test_parse(self):
        reg = ri.parse_registry(REGISTRY)
        self.assertEqual(reg.problems, [])
        self.assertEqual([lane.id for lane in reg.lanes_of("qemu-a6700")], [67])
        self.assertEqual(reg.legacy_claim_max("qemu-a6700"), 9507)
        self.assertIsNone(reg.legacy_claim_max("mods"))
        self.assertIn(9882, reg.legacy_records)
        self.assertEqual(reg.legacy_shared_records, frozenset({"0900", "9801"}))

    def test_same_lane_taken_twice_is_refused(self):
        # Two branches each add a row with the same free number; git merges both rows cleanly.
        reg = ri.parse_registry(REGISTRY + '\n[[lane]]\nid = 67\narea = "mods"\n')
        self.assertTrue(any("registered twice" in p for p in reg.problems), reg.problems)

    def test_bad_rows(self):
        reg = ri.parse_registry('legacy_records = "12"\n[[lane]]\nid = 7\narea = "x"\n'
                                '[[lane]]\nid = 20\n')
        text = "\n".join(reg.problems)
        self.assertIn("legacy_records must be", text)
        self.assertIn("lane id 7", text)
        self.assertIn("lane 20 needs an area", text)

    def test_checkout_without_registry_has_no_rules(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = ri.load_registry(Path(tmp))
            self.assertEqual(ri.id_problems(reg, ["9999-new.md"], {}, {"x": ["C99999"]}), [])


class RuleTest(unittest.TestCase):
    AREAS = {"qemu-a6700": [], "libmpr": []}

    def setUp(self):
        self.reg = ri.parse_registry(REGISTRY)

    def problems(self, names, area_records=None, area_claims=None):
        return ri.id_problems(self.reg, names, area_records or {},
                              {**self.AREAS, **(area_claims or {})})

    def test_everything_from_before_the_cut_over_is_accepted(self):
        names = ["0468-a.md", "0900-x.md", "0900-y.md", "9801-a6700-p.md", "9801-libmpr-q.md",
                 "9883-a6700-last.md"]
        self.assertEqual(self.problems(
            names, {"qemu-a6700": ["9801-a6700-p.md", "9883-a6700-last.md"]},
            {"qemu-a6700": ["C01", "C9507"], "libmpr": ["MPR108"]}), [])

    def test_fresh_legacy_record_is_refused(self):
        found = self.problems(["9884-a6700-new.md"], {"qemu-a6700": ["9884-a6700-new.md"]})
        self.assertEqual(len(found), 1, found)
        self.assertIn("E9884 is a new legacy id", found[0])
        self.assertIn("knowledge_map renumber", found[0])

    def test_legacy_number_reused_for_a_second_record_is_refused(self):
        found = self.problems(["9882-a6700-p.md", "9882-libmpr-q.md"])
        self.assertEqual(len(found), 1, found)
        self.assertIn("legacy id E9882 names more than one record", found[0])

    def test_fresh_legacy_claim_is_refused_per_area(self):
        found = self.problems([], area_claims={"qemu-a6700": ["C9507", "C9508"],
                                               "libmpr": ["C1", "MPR109"]})
        self.assertEqual(len(found), 2, found)
        self.assertIn("libmpr.toml: claim C1 is a new legacy id", found[0])
        self.assertIn("qemu-a6700.toml: claim C9508 is a new legacy id", found[1])

    def test_lane_ids_are_accepted_in_their_area(self):
        names = ["6700001-a6700-a.md", "6700002-a6700-b.md", "2300001-libmpr-c.md"]
        self.assertEqual(self.problems(
            names, {"qemu-a6700": names[:2], "libmpr": names[2:]},
            {"qemu-a6700": ["C6700001"], "libmpr": ["C2300001"]}), [])

    def test_lane_id_rules(self):
        found = self.problems(
            ["6700001-a6700-a.md", "6700001-a6700-b.md", "5500001-x.md", "2300001-stray.md"],
            {"qemu-a6700": ["6700001-a6700-a.md", "2300001-stray.md"]},
            {"qemu-a6700": ["C2300001", "C5500001"]})
        text = "\n".join(found)
        self.assertIn("lane id E6700001 names more than one record", text)
        self.assertIn("record 5500001-x.md: lane 55 is not registered", text)
        self.assertIn("record 2300001-stray.md: lane 23 belongs to map area libmpr", text)
        self.assertIn("claim C2300001 uses lane 23, which belongs to map area libmpr", text)
        self.assertIn("claim C5500001: lane 55 is not registered", text)

    def test_every_area_needs_a_lane(self):
        found = self.problems([], area_claims={"new-area": []})
        self.assertEqual(found, ["map area new-area has no id lane: add a [[lane]] row with a "
                                 "free number to docs/map/id-lanes.toml"])

    def test_base_clashes(self):
        base = ["9880-libmpr-a.md", "9772-a6700-old.md", "0900-x.md", "0900-y.md"]
        local = ["9880-a6700-mine.md", "9772-a6700-old.md", "0900-x.md", "0900-z.md",
                 "6700001-a6700-new.md"]
        found = ri.base_clashes(local, base, {"qemu-a6700": ["C9382", "C9383"]},
                                {"qemu-a6700": ["C9382"], "mods": ["C9383"]}, excused={"0900"})
        self.assertEqual(len(found), 2, found)
        self.assertIn("E9880 is already used on the base by 9880-libmpr-a.md", found[0])
        self.assertIn("claim C9383 is already used on the base in mods.toml", found[1])
        self.assertEqual(ri.base_clashes(base + ["6700001-a6700-new.md"], base, {}, {}), [])


def make_root(tmp) -> Path:
    """A small checkout: two areas, legacy and lane records, the registry."""
    root = Path(tmp)
    ev = root / "docs" / "evidence"
    ev.mkdir(parents=True)
    for name in ("9883-a6700-last-legacy.md", "9801-a6700-p.md", "9801-libmpr-q.md",
                 "6700001-a6700-first-lane.md", "6700002-a6700-second-lane.md"):
        (ev / name).write_text(f"# E{name.split('-')[0]} - title\n", encoding="utf-8")
    sources = root / "docs" / "map" / "sources"
    sources.mkdir(parents=True)
    (sources / "qemu-a6700.toml").write_text(
        '[meta]\nrecords = ["E9883", "E9801:a6700", "E6700001-E6700002"]\n'
        '[[claim]]\nid = "C9507"\nevidence = ["E9883"]\n'
        '[[claim]]\nid = "C6700003"\nevidence = ["E6700001"]\n', encoding="utf-8")
    (sources / "libmpr.toml").write_text(
        '[meta]\nrecords = ["E9801:libmpr"]\n[[claim]]\nid = "MPR108"\nevidence = ["E9801:libmpr"]\n',
        encoding="utf-8")
    (root / ri.REGISTRY_REL).write_text(REGISTRY, encoding="utf-8")
    return root


class _NoRuns:
    """Point the run directory lookup at an empty place for the duration of a test."""

    def __enter__(self):
        self.old = os.environ.get("A6700_RUNS")
        os.environ["A6700_RUNS"] = os.path.join(tempfile.gettempdir(), "prism-no-such-runs")

    def __exit__(self, *exc):
        if self.old is None:
            os.environ.pop("A6700_RUNS", None)
        else:
            os.environ["A6700_RUNS"] = self.old


class KnowledgeMapIdsTest(unittest.TestCase):
    """knowledge_map resolves, lists, allocates and converts both id forms."""

    def test_catalog_resolve_and_ranges(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            catalog = km.evidence_catalog(root / "docs" / "evidence")
            self.assertEqual(km.resolve_evidence("E6700001", catalog), "6700001-a6700-first-lane.md")
            self.assertEqual(km.resolve_evidence("E9883", catalog), "9883-a6700-last-legacy.md")
            self.assertEqual(km.resolve_evidence("E9801:libmpr", catalog), "9801-libmpr-q.md")
            for bad in ("E9801", "E67001", "E670001", "E67000011"):
                with self.assertRaises(LookupError, msg=bad):
                    km.resolve_evidence(bad, catalog)
            files = km.evidence_files(root / "docs" / "evidence")
            chosen, problems = km.expand_records(["E6700001-E6700002", "E9883"], files, catalog)
            self.assertEqual((len(chosen), problems), (3, []))
            _, problems = km.expand_records(["E9883-E6700002"], files, catalog)
            self.assertTrue(problems)
            self.assertEqual(km.evidence_label("E6700001"), "E6700001")
            areas = km.load_areas(root / km.SOURCES_DIR_REL)
            self.assertEqual(km.id_rule_problems(root, areas), [])

    def test_next_ids_uses_the_area_lane_without_any_setup(self):
        with tempfile.TemporaryDirectory() as tmp, _NoRuns():
            root = make_root(tmp)
            (root / km.GATES_DIR_REL).mkdir(parents=True)
            (root / km.GATES_DIR_REL / "e6700005_cp_gates.txt").write_text("", encoding="utf-8")
            text = km.next_ids("qemu-a6700", root)
            self.assertIn("next evidence: E6700006", text)   # one past the gate file's id
            self.assertIn("next claim:    C6700004", text)
            text = km.next_ids("libmpr", root)
            self.assertIn("next evidence: E2300001", text)
            self.assertIn("next claim:    C2300001", text)
            with self.assertRaises(km.MapError):
                km.next_ids("no-such-area", root)

    def test_find_matches_both_forms(self):
        self.assertEqual(km.NAME_EID_RE.findall("e9641_cp_gates.txt"), ["9641"])
        self.assertEqual(km.NAME_EID_RE.findall("gate-e6700012-cold"), ["6700012"])

    def test_renumber_converts_fresh_legacy_ids(self):
        with tempfile.TemporaryDirectory() as tmp, _NoRuns():
            root = make_root(tmp)
            ev = root / "docs" / "evidence"
            # A branch that still allocated legacy ids: one unshared record, one that reuses
            # the number of a libmpr record, and one claim.
            (ev / "9884-a6700-fresh.md").write_text("# E9884 - fresh\nsee E9883\n", encoding="utf-8")
            (ev / "9882-a6700-mine.md").write_text("# E9882 - mine\n", encoding="utf-8")
            (ev / "9882-libmpr-theirs.md").write_text("# E9882 - theirs\n", encoding="utf-8")
            a6700 = root / "docs" / "map" / "sources" / "qemu-a6700.toml"
            a6700.write_text(
                '[meta]\nrecords = ["E9883", "E9801:a6700", "E6700001-E6700002", "E9884", '
                '"E9882:a6700"]\n'
                '[[claim]]\nid = "C9507"\nevidence = ["E9883"]\n'
                '[[claim]]\nid = "C9508"\nevidence = ["E9884", "E9882:a6700"]\n', encoding="utf-8")
            libmpr = root / "docs" / "map" / "sources" / "libmpr.toml"
            libmpr.write_text('[meta]\nrecords = ["E9801:libmpr", "E9882:libmpr"]\n'
                              '[[claim]]\nid = "MPR108"\nevidence = ["E9882:libmpr"]\n',
                              encoding="utf-8")
            notes = root / "docs" / "notes.md"
            notes.write_text("E9884 and C9508; link [x](evidence/9884-a6700-fresh.md); "
                             "E9882 is unclear here; E98841 stays.\n", encoding="utf-8")
            areas = km.load_areas(root / km.SOURCES_DIR_REL)
            before = km.id_rule_problems(root, areas)
            self.assertEqual(len(before), 3, before)   # E9884, shared E9882, C9508

            with self.assertRaises(km.MapError):   # which 9882 record is the new one?
                km.renumber(root)
            base = [n for n in km.evidence_files(ev) if n not in ("9884-a6700-fresh.md", "9882-a6700-mine.md")]
            plan = km.renumber(root, dry_run=True, base_names=base)
            self.assertIn("E9884 -> E6700004", plan)
            self.assertTrue((ev / "9884-a6700-fresh.md").is_file())

            report = km.renumber(root, base_names=base)
            self.assertIn("E9882 -> E6700003", report)
            self.assertIn("E9884 -> E6700004", report)
            self.assertIn("C9508 -> C6700001", report)
            self.assertTrue((ev / "6700004-a6700-fresh.md").is_file())
            self.assertTrue((ev / "6700003-a6700-mine.md").is_file())
            self.assertFalse((ev / "9884-a6700-fresh.md").exists())
            self.assertEqual((ev / "6700004-a6700-fresh.md").read_text(encoding="utf-8"),
                             "# E6700004 - fresh\nsee E9883\n")
            text = notes.read_text(encoding="utf-8")
            self.assertIn("E6700004 and C6700001; link [x](evidence/6700004-a6700-fresh.md)", text)
            self.assertIn("E98841 stays", text)
            # E9882 also names the base's libmpr record, so a bare citation outside the area's
            # own map source is left for review.
            self.assertIn("E9882 is unclear here", text)
            self.assertIn("review: docs/notes.md cites E9882", report)
            self.assertIn('"E9882:libmpr"', libmpr.read_text(encoding="utf-8"))
            self.assertTrue((ev / "9882-libmpr-theirs.md").is_file())
            source = a6700.read_text(encoding="utf-8")
            self.assertNotIn("E9882", source)
            self.assertNotIn("C9508", source)

            areas = km.load_areas(root / km.SOURCES_DIR_REL)
            self.assertEqual(km.id_rule_problems(root, areas), [])
            self.assertEqual(km.renumber(root), "no fresh legacy ids\n")

    def test_lanes_init_freezes_the_checkout(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = make_root(tmp)
            (root / "docs" / "evidence" / "9884-a6700-pre-cut-over.md").write_text("# E9884\n", encoding="utf-8")
            (root / "docs" / "map" / "sources" / "mods.toml").write_text(
                '[meta]\nrecords = []\n[[claim]]\nid = "C33"\n', encoding="utf-8")
            (root / ri.REGISTRY_REL).write_text("# header kept\n", encoding="utf-8")
            summary = km.init_lanes(root)
            self.assertIn("3 lanes", summary)
            reg = ri.load_registry(root)
            self.assertEqual(reg.problems, [])
            self.assertEqual(sorted(reg.legacy_records), [9801, 9883, 9884])
            self.assertEqual(reg.legacy_shared_records, frozenset({"9801"}))
            self.assertEqual({lane.area: (lane.id, lane.legacy_claim_max) for lane in reg.lanes.values()},
                             {"libmpr": (10, 0), "mods": (11, 33), "qemu-a6700": (12, 9507)})
            self.assertTrue((root / ri.REGISTRY_REL).read_text(encoding="utf-8").startswith("# header kept\n"))
            # A second run changes nothing, and existing rows keep their lane.
            before = (root / ri.REGISTRY_REL).read_text(encoding="utf-8")
            km.init_lanes(root)
            self.assertEqual((root / ri.REGISTRY_REL).read_text(encoding="utf-8"), before)


class OtherToolsAcceptBothFormsTest(unittest.TestCase):
    def test_reference_patterns(self):
        from tools.research import a6400_status_data, claim_coverage
        for ref in ("E9883", "E6700001"):
            self.assertTrue(claim_coverage.EVIDENCE_RE.match(ref), ref)
            self.assertTrue(claim_coverage.EVIDENCE_RE.match(ref + ":a6700"), ref)
        for bad in ("E67001", "E670001", "E67000011", "E0123456"):
            self.assertIsNone(claim_coverage.EVIDENCE_RE.match(bad), bad)
        self.assertEqual(a6400_status_data.EVIDENCE_RECORD_RE.match("6700001-x.md").group(1), "6700001")
        self.assertEqual(a6400_status_data.EVIDENCE_RECORD_RE.match("9883-x.md").group(1), "9883")

    def test_claim_coverage_resolves_a_lane_record(self):
        from tools.research import claim_coverage
        with tempfile.TemporaryDirectory() as tmp:
            ev = Path(tmp)
            (ev / "6700001-a6700-x.md").write_text("# E6700001\n", encoding="utf-8")
            (ev / "9883-a6700-y.md").write_text("# E9883\n", encoding="utf-8")
            self.assertTrue(claim_coverage.evidence_resolves("E6700001", ev))
            self.assertTrue(claim_coverage.evidence_resolves("E9883", ev))
            self.assertFalse(claim_coverage.evidence_resolves("E6700002", ev))
            self.assertFalse(claim_coverage.evidence_resolves("E6700", ev))  # no prefix match


class TrackedRegistryTest(unittest.TestCase):
    """The checkout itself: the registry parses and every existing id passes the rules."""

    def test_registry_parses_and_covers_every_area(self):
        reg = ri.load_registry(PROJECT_ROOT)
        self.assertEqual(reg.problems, [])
        areas = {p.stem for p in (PROJECT_ROOT / km.SOURCES_DIR_REL).glob("*.toml")}
        self.assertEqual({lane.area for lane in reg.lanes.values()}, areas)

    def test_every_existing_id_is_accepted(self):
        areas = km.load_areas(PROJECT_ROOT / km.SOURCES_DIR_REL)
        self.assertEqual(km.id_rule_problems(PROJECT_ROOT, areas), [])


if __name__ == "__main__":
    unittest.main()
