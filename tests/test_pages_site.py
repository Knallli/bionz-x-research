"""Verification tests for the contributor-focused GitHub Pages static site.

Standard-library only so CI ``guardrails`` and ``docs_only`` jobs run without
external dependencies.
"""
from __future__ import annotations

import json
import re
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path

from tools.research import (
    a6400_status_data,
    avcam_dashboard,
    build_pages_site,
    dfeout_dashboard,
    knowledge_map,
    libmpr_dashboard,
    libobj_dashboard,
    viewunified2_dashboard,
)

ROOT = Path(__file__).resolve().parents[1]
SITE_DIR = ROOT / "docs" / "site"


class _VisibleBodyTextParser(HTMLParser):
    """Extract visible body text, ignoring script, style, svg, template, and noscript."""

    SKIP_TAGS = {"script", "style", "svg", "template", "noscript"}

    def __init__(self) -> None:
        super().__init__()
        self._in_body = False
        self._skip_depth = 0
        self.chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t == "body":
            self._in_body = True
        elif self._in_body and t in self.SKIP_TAGS:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "body":
            self._in_body = False
        elif self._in_body and t in self.SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_body and self._skip_depth == 0:
            self.chunks.append(data)

    def text(self) -> str:
        return " ".join(self.chunks)


class TestPagesSiteBuild(unittest.TestCase):
    def test_deterministic_build_and_no_unresolved_placeholders(self):
        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
            out1 = Path(tmp1)
            out2 = Path(tmp2)
            build_pages_site.build_site(out_dir=out1, root=ROOT)
            build_pages_site.build_site(out_dir=out2, root=ROOT)

            for name in ("index.html", "lab.html", "styles.css", "app.js", "site-data.json", ".nojekyll"):
                p1 = out1 / name
                p2 = out2 / name
                self.assertTrue(p1.is_file(), f"missing generated file: {name}")
                b1 = p1.read_bytes()
                b2 = p2.read_bytes()
                self.assertEqual(b1, b2, f"non-deterministic build output for {name}")
                self.assertNotIn(b"\r\n", b1, f"{name} must use LF line endings")

            for page in ("index.html", "lab.html"):
                html_text = (out1 / page).read_text(encoding="utf-8")
                self.assertNotIn("{{", html_text, f"unresolved placeholder in {page}")
                self.assertNotIn("}}", html_text, f"unresolved placeholder in {page}")

    def test_site_data_matches_live_repository_truth(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            data = build_pages_site.build_site(out_dir=out, root=ROOT)
            parsed = json.loads((out / "site-data.json").read_text(encoding="utf-8"))

            snap = a6400_status_data.STATUS_SNAPSHOT
            cov = knowledge_map.compute_coverage()

            self.assertEqual(parsed["meta"]["latest"]["evidence_id"], snap.latest.evidence_id)
            self.assertEqual(parsed["meta"]["suite"]["test_count"], snap.suite.test_count)
            self.assertEqual(parsed["meta"]["summary_counts"]["areas"], len(cov.areas))
            self.assertEqual(parsed["meta"]["summary_counts"]["hazards"], cov.hazards)
            self.assertEqual(parsed["meta"]["summary_counts"]["evidence_total"], cov.evidence_total)

            by_id = {t["id"]: t for t in data["shard_targets"]}
            avcam_expected = round(
                avcam_dashboard.compute(avcam_dashboard.load_shards(ROOT / "docs" / "avcam-map"))["overall"] * 100.0,
                2,
            )
            self.assertEqual(by_id["avcam"]["overall_pct"], avcam_expected)
            for key, mod, rel in (
                ("dfeout", dfeout_dashboard, "docs/dfeout-map"),
                ("libmpr", libmpr_dashboard, "docs/libmpr-map"),
                ("libobj", libobj_dashboard, "docs/libobj-map"),
                ("viewunified2", viewunified2_dashboard, "docs/viewunified2-map"),
            ):
                expected_pct = round(mod.compute_summary(ROOT / rel)["overall_pct"], 2)
                self.assertEqual(by_id[key]["overall_pct"], expected_pct)

    def test_contributor_positioning_and_honest_metrics(self):
        home_text = (SITE_DIR / "index.html").read_text(encoding="utf-8")
        lab_text = (SITE_DIR / "lab.html").read_text(encoding="utf-8")

        self.assertIn("not testers", home_text.lower())
        self.assertIn("I want to help", home_text)
        self.assertIn("Seeking Contributors, Not End-User Testers Yet", lab_text)
        self.assertIn('never "overall emulator compatibility %"', lab_text)
        self.assertNotIn("1-Click Install", home_text)
        self.assertNotIn("1-Click Install", lab_text)

    def test_home_page_is_short_and_jargon_free(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            build_pages_site.build_site(out_dir=out, root=ROOT)
            home_html = (out / "index.html").read_text(encoding="utf-8")

        parser = _VisibleBodyTextParser()
        parser.feed(home_html)
        visible = parser.text()
        words = re.findall(r"\S+", visible)
        self.assertLessEqual(len(words), 350, f"home page has {len(words)} visible words (max 350)")
        self.assertIsNone(re.search(r"0x[0-9A-Fa-f]{4,}", visible), "home visible text must not contain hex addresses")
        self.assertIsNone(re.search(r"\bE(?:[1-9]\d{6}|\d{4})\b", visible), "home visible text must not contain E-IDs")
        self.assertIsNone(re.search(r"CXD9\d{4}", visible), "home visible text must not contain chip part numbers")

    def test_home_milestones_link_to_existing_proof(self):
        cfg = json.loads((SITE_DIR / "contributor_tracks.json").read_text(encoding="utf-8"))
        milestones = cfg.get("home_milestones", [])
        self.assertGreaterEqual(len(milestones), 4)
        for ms in milestones:
            self.assertTrue((ROOT / ms["proof"]).is_file(), f"missing proof file: {ms['proof']}")
        self.assertEqual(len(cfg.get("paths", [])), 4)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            build_pages_site.build_site(out_dir=out, root=ROOT)
            home_html = (out / "index.html").read_text(encoding="utf-8")
        self.assertIn("feature-flagship", home_html)
        self.assertIn("Flagship", home_html)
        self.assertIn("taylptrsn", home_html)

    def test_tracked_site_sources_under_size_limit(self):
        total = 0
        for p in SITE_DIR.iterdir():
            if p.is_file():
                size = p.stat().st_size
                total += size
                self.assertLess(size, 256 * 1024, f"{p.name} unexpectedly large: {size} B")
        self.assertLess(total, 512 * 1024)

    def test_invalid_track_path_fails_closed(self):
        with tempfile.TemporaryDirectory() as fake_root:
            with self.assertRaises(ValueError):
                build_pages_site._load_and_validate_tracks(Path(fake_root))
