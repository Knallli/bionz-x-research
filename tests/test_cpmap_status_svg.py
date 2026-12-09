"""Tracked CP static census map: shards validate against denominators, the SVG is deterministic and in sync.

Mirrors ``tests/test_avcam_status_svg.py`` and the tracked-map checks of ``tests/test_libmpr_phase0.py``.
Uses only the tracked files under ``docs/a6700-cp/cp-map/`` and ``docs/images/``: no firmware image,
no generated database, no Ghidra server and no emulator.
"""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from tools.research import cpmap_dashboard as dashboard
from tools.research import render_cpmap_status as renderer
from tests.doc_pins import doc_pin  # doc/source-text pins run with PRISM_DOC_TESTS=1

ROOT = Path(__file__).resolve().parents[1]
TRACKED_MAP = ROOT / "docs" / "a6700-cp" / "cp-map"
TRACKED_SVG = ROOT / "docs" / "images" / "cpmap-status.svg"
HUB = ROOT / "docs" / "A6700_CP_RESEARCH_MAP.md"


class CpmapTrackedMapTests(unittest.TestCase):
    def test_tracked_shards_validate_against_denominators(self) -> None:
        denom = dashboard.load_denominators(TRACKED_MAP)
        summary = dashboard.compute_summary(TRACKED_MAP)
        self.assertEqual(denom["image_sha256"], dashboard.IMAGE_SHA256)
        for metric, _weight in dashboard.WEIGHTS:
            self.assertEqual(
                summary["metrics"][metric]["denominator"],
                denom[f"{metric}_count"],
                metric,
            )
        self.assertGreaterEqual(summary["overall_pct"], 0.0)
        self.assertLessEqual(summary["overall_pct"], 100.0)

    def test_weights_sum_to_one_hundred_percent(self) -> None:
        self.assertEqual(round(sum(w for _m, w in dashboard.WEIGHTS), 6), 1.0)

    def test_svg_renders_deterministically_as_valid_xml(self) -> None:
        svg = renderer.render_svg(TRACKED_MAP)
        root = ET.fromstring(svg)
        self.assertTrue(root.tag.endswith("svg"))
        self.assertEqual(svg, renderer.render_svg(TRACKED_MAP))

    def test_committed_svg_matches_the_shards(self) -> None:
        self.assertTrue(TRACKED_SVG.exists(), "docs/images/cpmap-status.svg is not committed")
        self.assertEqual(
            renderer.main(["--map-dir", str(TRACKED_MAP), "--out", str(TRACKED_SVG), "--check"]),
            0,
            "docs/images/cpmap-status.svg is stale: run render_cpmap_status --write",
        )

    def test_stale_svg_fails_the_check(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            stale = Path(td) / "cpmap-status.svg"
            stale.write_text("<svg/>\n", encoding="utf-8")
            self.assertEqual(
                renderer.main(["--map-dir", str(TRACKED_MAP), "--out", str(stale), "--check"]), 1
            )

    def test_dashboard_accepts_out_like_the_other_maps(self) -> None:
        self.assertEqual(dashboard.main(["--check", "--out", str(TRACKED_MAP)]), 0)
        self.assertEqual(dashboard.main(["--check", "--map-dir", str(TRACKED_MAP)]), 0)

    def test_tampered_tracked_shard_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            shutil.copy(TRACKED_MAP / "denominators.json", tmp / "denominators.json")
            shutil.copytree(TRACKED_MAP / "shards", tmp / "shards", ignore=shutil.ignore_patterns("legacy"))
            shard = tmp / "shards" / "TMR.json"
            data = json.loads(shard.read_text(encoding="utf-8"))
            data["registers"] = data["registers"][:-1]  # drop one item: the count must drift
            shard.write_text(json.dumps(data), encoding="utf-8")
            self.assertEqual(dashboard.main(["--check", "--out", str(tmp)]), 1)

    def test_tracked_shards_carry_no_firmware_bytes_or_string_text(self) -> None:
        for shard in sorted((TRACKED_MAP / "shards").glob("*.json")):
            data = json.loads(shard.read_text(encoding="utf-8"))
            self.assertEqual(data["image_sha256"], dashboard.IMAGE_SHA256, shard.name)
            self.assertNotIn("bytes", data, shard.name)
            self.assertNotIn("strings", data, shard.name)

    @doc_pin
    def test_hub_links_its_map_readme_and_status_image(self) -> None:
        text = HUB.read_text(encoding="utf-8")
        self.assertIn("a6700-cp/cp-map/README.md", text)
        self.assertIn("images/cpmap-status.svg", text)


if __name__ == "__main__":
    unittest.main()
