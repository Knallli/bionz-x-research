"""Region handling and rendering of tools.research.a6700_summaries on constructed inputs."""
import shutil
import unittest
import uuid
from pathlib import Path

from tools.research import a6700_summaries as gen

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class RegionTests(unittest.TestCase):
    def test_replace_keeps_text_outside_markers(self):
        text = "head\n<!-- generated:x -->\nold\n<!-- /generated:x -->\ntail\n"
        out = gen.replace_region(text, "x", "new body")
        self.assertEqual(out, "head\n<!-- generated:x -->\nnew body\n<!-- /generated:x -->\ntail\n")
        self.assertEqual(gen.region_body(out, "x"), "new body")

    def test_replace_is_idempotent(self):
        text = "a <!-- generated:x --> b <!-- /generated:x --> c"
        once = gen.replace_region(text, "x", "body")
        self.assertEqual(gen.replace_region(once, "x", "body"), once)

    def test_regions_are_independent(self):
        text = "<!-- generated:a -->1<!-- /generated:a -->|<!-- generated:b -->2<!-- /generated:b -->"
        out = gen.replace_region(text, "a", "X")
        self.assertEqual(gen.region_body(out, "b"), "2")

    def test_missing_duplicated_or_reversed_markers_raise(self):
        for text in (
            "no markers",
            "<!-- generated:x --> only begin",
            "<!-- generated:x --><!-- /generated:x --><!-- generated:x -->",
            "<!-- /generated:x --> reversed <!-- generated:x -->",
        ):
            with self.subTest(text=text), self.assertRaises(gen.RegionError):
                gen.replace_region(text, "x", "body")


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.root = PROJECT_ROOT / "artifacts" / "tests" / f"a6700-summaries-{uuid.uuid4().hex}"
        self.addCleanup(shutil.rmtree, self.root, True)
        ev = self.root / "docs" / "evidence"
        ev.mkdir(parents=True)
        for num, title in ((9300, "old record"), (9301, "first of batch"), (9302, "second of batch")):
            (ev / f"{num}-a6700-r{num}.md").write_text(
                f"# E{num} - {title}\n\n- **Date:** 2026-12-0{num - 9299}. **Scope:** x\n", encoding="utf-8")
        (ev / "9303-other-body.md").write_text("# E9303 - not a6700\n", encoding="utf-8")
        src = self.root / "docs" / "map" / "sources"
        src.mkdir(parents=True)
        (src / "qemu-a6700.toml").write_text(
            '[[claim]]\nid = "C10"\nstatus = "retracted"\nsuperseded_by = "C11"\ntext = "t"\nevidence = ["E9300"]\n\n'
            '[[claim]]\nid = "C11"\nstatus = "verified-offline"\ntext = "t"\nevidence = ["E9301"]\n\n'
            '[[claim]]\nid = "C12"\nstatus = "inference"\ntext = "t"\nevidence = ["E9302:x"]\n\n'
            '[[frontier]]\nid = "F1"\ntitle = "Frontier title."\nstate = "open"\nnext = "Do this."\n',
            encoding="utf-8")
        (src / "a6700-cp.toml").write_text("", encoding="utf-8")
        (self.root / "docs" / "a6700-cp").mkdir(parents=True)
        (self.root / "docs" / "a6700-cp" / "summary.toml").write_text(
            '[findings]\nupdate_from = "E9301"\nfrontiers = ["F1"]\nindex_from = "E9300"\n'
            '[agents]\ntemplate = "- line `{first}-{last}` {frontier}"\n', encoding="utf-8")
        self.findings = self.root / "docs" / "a6700-cp" / "FINDINGS.md"
        self.findings.write_text(
            "hand A\n<!-- generated:a6700-update -->\n<!-- /generated:a6700-update -->\nhand B\n"
            "<!-- generated:a6700-index -->\nstale\n<!-- /generated:a6700-index -->\nhand C\n", encoding="utf-8")
        (self.root / "AGENTS.md").write_text(
            "x\n<!-- generated:a6700-checkpoint -->\n<!-- /generated:a6700-checkpoint -->\ny\n", encoding="utf-8")
        (self.root / "docs" / "CURRENT_STATE.md").write_text(
            "<!-- generated:a6700-current --><!-- /generated:a6700-current -->\n", encoding="utf-8")

    def run_main(self, *args):
        return gen.main([*args, "--root", str(self.root)])

    def test_write_then_check_is_current_and_hand_text_survives(self):
        self.assertEqual(self.run_main("--check"), 1)
        self.assertEqual(self.run_main("--write"), 0)
        self.assertEqual(self.run_main("--check"), 0)
        text = self.findings.read_text(encoding="utf-8")
        for hand in ("hand A", "hand B", "hand C"):
            self.assertIn(hand, text)
        self.assertNotIn("stale", text)

    def test_update_block_carries_batch_claims_withdrawals_and_frontier(self):
        ctx = gen.build_context(self.root)
        update = gen.render_update(ctx)
        self.assertIn("**Update 2026-12-03 (E9301-E9302; map claims C11-C12; C10 retracted (superseded by C11))", update)
        self.assertIn("**F1 (open):** Frontier title.", update)
        self.assertIn("**Next:** Do this.", update)
        self.assertIn("[E9302](../evidence/9302-a6700-r9302.md) second of batch", update)
        self.assertNotIn("old record", update)
        index = gen.render_index(ctx)
        self.assertIn("old record", index)
        self.assertNotIn("E9303", index)
        self.assertEqual(gen.render_checkpoint(ctx), "- line `E9201-E9302` F1: Frontier title.")

    def test_frontier_paragraph_comes_from_hypothesis_table_and_drift_is_caught(self):
        self.assertEqual(self.run_main("--write"), 0)
        tdir = self.root / "docs" / "a6700-cp" / "frontier"
        tdir.mkdir()
        (tdir / "F1.toml").write_text(
            '[frontier]\nid = "F1"\nstatement = "Table statement."\nupdated = "2026-12-09"\nfacts = ["E9301"]\n\n'
            '[[hypothesis]]\nid = "F1-H1"\nstatement = "Open row."\nstatus = "open"\n'
            '[hypothesis.discriminator]\nkind = "symbolic"\ntool = "a6700_symreach"\ntext = "Lead."\n\n'
            '[[hypothesis]]\nid = "F1-H2"\nstatement = "Gone."\nstatus = "refuted"\n', encoding="utf-8")
        self.assertEqual(self.run_main("--check"), 1)          # the table changed: region is stale
        update = gen.render_update(gen.build_context(self.root))
        self.assertIn("**F1 (open):** Table statement. Facts: E9301.", update)
        self.assertIn("**F1-H1 (open):** Open row. *Discriminator (symbolic):* Lead.", update)
        self.assertIn("**F1-H2 (refuted):** Gone.", update)
        self.assertNotIn("**Next:** Do this.", update)
        self.assertEqual(self.run_main("--write"), 0)
        self.assertEqual(self.run_main("--check"), 0)
        # F-144: a status change in the table alone reaches every region.
        path = tdir / "F1.toml"
        path.write_text(path.read_text(encoding="utf-8").replace(
            'updated = "2026-12-09"', 'updated = "2026-12-09"\nstatus = "resolved"\ntitle = "Table title"'),
            encoding="utf-8")
        ctx = gen.build_context(self.root)
        self.assertIn("**F1 (resolved):**", gen.render_update(ctx))
        self.assertEqual(gen.render_checkpoint(ctx), "- line `E9201-E9302` F1: Table title.")

    def test_unknown_frontier_fails_closed(self):
        cfg = self.root / "docs" / "a6700-cp" / "summary.toml"
        cfg.write_text(cfg.read_text(encoding="utf-8").replace('["F1"]', '["F9"]'), encoding="utf-8")
        self.assertEqual(self.run_main("--check"), 2)

    def test_missing_marker_fails_closed(self):
        (self.root / "AGENTS.md").write_text("no markers\n", encoding="utf-8")
        self.assertEqual(self.run_main("--check"), 2)


if __name__ == "__main__":
    unittest.main()
