"""The ILCE-6700 tools accept legacy four-digit ids and seven-digit lane ids.

Hermetic: patterns and temporary directories only (rules: tools/research/record_ids.py).
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_summaries, annotations, frontier_check


class A6700ToolsAcceptBothIdFormsTest(unittest.TestCase):
    def test_reference_patterns(self):
        for ref in ("E9883", "E6700001"):
            self.assertTrue(frontier_check.REF_RE.match(ref), ref)
            self.assertTrue(frontier_check.REF_RE.match("note:" + ref), ref)
            self.assertTrue(annotations.EVIDENCE_RE.match(ref), ref)
            self.assertTrue(annotations.NOTE_RE.match("note:" + ref), ref)
        for ref in ("C9507", "C6700001"):
            self.assertTrue(frontier_check.REF_RE.match(ref), ref)
            self.assertTrue(annotations.CLAIM_RE.match(ref), ref)
        for bad in ("E67001", "E670001", "E67000011", "E0123456"):
            self.assertIsNone(frontier_check.REF_RE.match(bad), bad)
            self.assertIsNone(annotations.EVIDENCE_RE.match(bad), bad)

    def test_summaries_patterns(self):
        self.assertEqual(a6700_summaries._EID.match("E6700001").group(1), "6700001")
        self.assertEqual(a6700_summaries._EID.match("E9636:a6700").group(1), "9636")
        self.assertEqual(a6700_summaries._RECORD_FILE.match("6700001-a6700-x.md").group(1), "6700001")
        self.assertEqual(a6700_summaries._RECORD_FILE.match("9883-a6700-x.md").group(1), "9883")
        self.assertIsNone(a6700_summaries._RECORD_FILE.match("9883-libmpr-x.md"))
        self.assertEqual(a6700_summaries._TITLE.match("# E6700001 - Title").group(1), "Title")
        self.assertEqual(a6700_summaries._TITLE.match("# E9883 - Title").group(1), "Title")

    def test_summaries_load_a_lane_record_after_the_legacy_ones(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ev = root / a6700_summaries.EVIDENCE_REL
            ev.mkdir(parents=True)
            (ev / "9883-a6700-old.md").write_text("# E9883 - Old\n\n**Date:** 2026-12-12\n", encoding="utf-8")
            (ev / "6700001-a6700-new.md").write_text("# E6700001 - New\n\n**Date:** 2026-12-13\n", encoding="utf-8")
            (ev / "9883-libmpr-other.md").write_text("# E9883 - Other\n", encoding="utf-8")
            records = a6700_summaries.load_records(root)
            self.assertEqual(sorted(records), [9883, 6700001])
            self.assertEqual(records[6700001].eid, "E6700001")
            self.assertEqual(records[6700001].title, "New")
            self.assertEqual(records[9883].title, "Old")

    def test_annotations_catalog_lists_both_forms(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ev = root / annotations.EVIDENCE_DIR_REL
            ev.mkdir(parents=True)
            for name in ("9883-a6700-old.md", "6700001-a6700-new.md", "0407b1-suffix.md"):
                (ev / name).write_text("x", encoding="utf-8")
            self.assertEqual(annotations.evidence_ids(root), {"E9883", "E6700001", "E0407"})


if __name__ == "__main__":
    unittest.main()
