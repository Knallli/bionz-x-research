"""Unit tests for the frontier hypothesis-table checker (hermetic fixture trees)."""
import tempfile
import unittest
from pathlib import Path

from tools.research import frontier_check as fc


def base_table():
    return {
        "frontier": {"id": "F99", "statement": "s"},
        "hypothesis": [
            {"id": "F99-H1", "statement": "a", "status": "open",
             "evidence_for": ["E0001", "C0002"], "evidence_against": ["note:E0003"],
             "discriminator": {"kind": "static", "text": "t"}},
            {"id": "F99-H2", "statement": "b", "status": "refuted",
             "evidence_against": ["E0001"]},
        ],
    }


class FrontierCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "ev").mkdir()
        (root / "ev" / "0001-x.md").write_text("x", encoding="utf-8")
        (root / "src").mkdir()
        (root / "src" / "a.toml").write_text('[[claim]]\nid = "C0002"\n', encoding="utf-8")
        (root / "notes" / "e0003").mkdir(parents=True)
        self.resolver = fc.Resolver(root / "ev", root / "src", root / "notes")
        self.root = root

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, table):
        return fc.validate(table, "F99.toml", self.resolver)

    def test_clean_table_passes(self):
        self.assertEqual(self.run_check(base_table()), [])

    def test_open_row_needs_discriminator(self):
        t = base_table()
        del t["hypothesis"][0]["discriminator"]
        self.assertTrue(any("needs a [hypothesis.discriminator]" in p for p in self.run_check(t)))

    def test_unresolved_refs_fail(self):
        for ref in ("E0009", "C0009", "note:E0009", "X1", "note:C0002"):
            t = base_table()
            t["hypothesis"][0]["evidence_for"] = [ref]
            self.assertTrue(self.run_check(t), ref)

    def test_note_refs_format_only_without_notes_tree(self):
        r = fc.Resolver(self.root / "ev", self.root / "src", self.root / "missing")
        self.assertIsNone(r.problem("note:E0009"))

    def test_status_rules(self):
        t = base_table()
        t["hypothesis"][1]["evidence_against"] = []
        self.assertTrue(any("evidence_against" in p for p in self.run_check(t)))
        t = base_table()
        t["hypothesis"][1]["status"] = "maybe"
        self.assertTrue(any("status" in p for p in self.run_check(t)))
        t = base_table()
        t["hypothesis"][1].update(status="superseded", superseded_by="F99-H7")
        self.assertTrue(any("superseded_by" in p for p in self.run_check(t)))
        t["hypothesis"][1]["superseded_by"] = "F99-H1"
        self.assertEqual(self.run_check(t), [])
        t = base_table()
        t["hypothesis"][0].update(status="supported", evidence_for=[])
        self.assertTrue(any("evidence_for" in p for p in self.run_check(t)))
        for status in ("not-reached", "implausible"):          # F-132
            t = base_table()
            t["hypothesis"][1]["status"] = status
            self.assertTrue(any("reason" in p for p in self.run_check(t)))
            t["hypothesis"][1]["reason"] = "zero hits in every run"
            self.assertEqual(self.run_check(t), [])

    def test_ids_and_camera_go_ahead(self):
        t = base_table()
        t["hypothesis"][1]["id"] = "F99-H1"
        self.assertTrue(any("duplicate" in p for p in self.run_check(t)))
        t = base_table()
        t["hypothesis"][1]["id"] = "F98-H2"
        self.assertTrue(any("id must look like" in p for p in self.run_check(t)))
        t = base_table()
        t["hypothesis"][0]["discriminator"] = {"kind": "camera", "text": "t"}
        self.assertTrue(any("needs_go_ahead" in p for p in self.run_check(t)))
        t["hypothesis"][0]["discriminator"]["needs_go_ahead"] = True
        self.assertEqual(self.run_check(t), [])

    def test_symbolic_kind_names_symreach(self):
        t = base_table()
        t["hypothesis"][0]["discriminator"] = {"kind": "symbolic", "text": "t"}
        self.assertTrue(any("a6700_symreach" in p for p in self.run_check(t)))
        t["hypothesis"][0]["discriminator"]["tool"] = "a6700_symreach"
        self.assertEqual(self.run_check(t), [])

    def test_frontier_status_resolved(self):
        t = base_table()
        t["frontier"]["status"] = "resolved"
        self.assertTrue(any("resolved_by" in p for p in self.run_check(t)))
        t["frontier"]["resolved_by"] = ["E0001", "C0002"]
        self.assertTrue(any("resolution" in p for p in self.run_check(t)))
        t["frontier"]["resolution"] = "the blocker is met"
        self.assertEqual(self.run_check(t), [])
        t["frontier"]["resolved_by"] = ["E0009"]
        self.assertTrue(any("E0009" in p for p in self.run_check(t)))
        t["frontier"]["resolved_by"] = ["E0001"]
        t["frontier"]["status"] = "done"
        self.assertTrue(any("frontier status" in p for p in self.run_check(t)))

    def test_check_dir_counts_rows(self):
        d = self.root / "fr"
        d.mkdir()
        (d / "F99.toml").write_text(
            '[frontier]\nid = "F99"\nstatement = "s"\n[[hypothesis]]\nid = "F99-H1"\n'
            'statement = "a"\nstatus = "open"\n', encoding="utf-8")
        problems, count = fc.check_dir(d, self.resolver)
        self.assertEqual(count, 1)
        self.assertEqual(len(problems), 1)


if __name__ == "__main__":
    unittest.main()
