"""Hermetic tests for tools.research.evidence_digest on constructed records."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.research import evidence_digest as ed

REC_A = """# E9001 - first record

- **Date:** 2026-12-09.
- **Corrections in this record:** E9000 section 2.

## 1. Result in one paragraph

[O] The thing works.
Second line.

## 2. Observations

### 2.1 Sub

Not a section.

## 8. Next boundary

Run the control.
"""

REC_B = """# E9003 - second record

## 0. Corrections to earlier records (read first)

1. E9001 was wrong.

## 1. Inputs, tools and policy

Inputs here.

## 4. Verdict [I]

It is a model gap.
"""


class DigestTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "9001-first.md").write_text(REC_A, encoding="utf-8")
        (self.root / "9003-second.md").write_text(REC_B, encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_parse_ids(self) -> None:
        self.assertEqual(ed.parse_ids(["E9001..E9003", "9010", "E9020-E9021,E9001"]),
                         [9001, 9002, 9003, 9010, 9020, 9021])
        with self.assertRaises(ed.DigestError):
            ed.parse_ids(["E9003..E9001"])
        with self.assertRaises(ed.DigestError):
            ed.parse_ids(["foo"])

    def test_sections_by_heading_and_header_bullet(self) -> None:
        recs = ed.digest([9001, 9002, 9003], ed.DEFAULT_SECTIONS, self.root)
        a, missing, b = recs
        self.assertEqual(a["title"], "E9001 - first record")
        self.assertEqual(a["result"]["lines"], ["[O] The thing works.", "Second line."])
        self.assertEqual(a["corrections"]["lines"], ["E9000 section 2."])
        self.assertEqual(a["next"]["lines"], ["Run the control."])
        self.assertTrue(missing["missing"])
        self.assertEqual(b["result"]["heading"], "4. Verdict [I]")
        self.assertEqual(b["corrections"]["lines"], ["1. E9001 was wrong."])
        self.assertIsNone(b["next"])

    def test_subsection_stays_in_body(self) -> None:
        recs = ed.digest([9001], ["title", "open"], self.root)
        self.assertIsNone(recs[0]["open"])
        _t, _h, sections = ed.split_sections(REC_A)
        self.assertEqual([h for h, _ in sections],
                         ["1. Result in one paragraph", "2. Observations", "8. Next boundary"])

    def test_format_is_bounded(self) -> None:
        recs = ed.digest([9001, 9003, 9005], ed.DEFAULT_SECTIONS, self.root)
        text = ed.format_digest(recs, ed.DEFAULT_SECTIONS, 1, 40, False)
        self.assertIn("next: -", text)
        self.assertIn("(no record file for: E9005)", text)
        self.assertTrue(all(len(ln) <= 90 for ln in text.splitlines()))


if __name__ == "__main__":
    unittest.main()
