"""Tests for the SPICA/CCNR Phase 0 shard map.

The fixtures are deliberately small and hand-written: a wrong state, a dropped
item, a duplicated item, a mismatched function count or a malformed citation must
fail here rather than in the generated page. The last group exercises the real
``docs/spica-map`` tree read-only and then a tampered copy, so the shipped map's
validation path is covered without touching the committed data.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest
import uuid
from tests.doc_pins import doc_pin  # doc/source-text pins run with PRISM_DOC_TESTS=1

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "research"))

import render_spica_status as renderer  # noqa: E402
import spica_dashboard as dashboard  # noqa: E402

ARTIFACTS = ROOT / "artifacts" / "tests"
SHARDS = ("S1_core", "S2_empty")


def _window() -> dict:
    return {"id": "w0", "shard": "S1_core", "start": "0xf3810000",
            "end": "0xf3811fff", "title": "synthetic window",
            "evidence": ["map:spica#SPC01"], "note": ""}


def denominators() -> dict:
    return {
        "schema_version": 1,
        "meta": {"image_sha256": "0" * 64, "image_size": 16,
                 "oril_base": "0x635c6000"},
        "windows": [_window()],
        "shards": list(SHARDS),
        "mmio": ["0xf3810000"],
        "tags": ["Zoom"],
        "anchors": ["a.one", "a.two"],
        "functions": {"0x63a1b9f4": "S1_core"},
    }


def _base_shard(shard_id: str, title: str) -> dict:
    return {
        "schema_version": 1,
        "shard": shard_id,
        "title": title,
        "phase": 1,
        "summary": "synthetic shard",
        "owner": "unassigned",
        "status": "UNMAPPED",
        "questions": ["What is this shard's question?"],
        "deliverable": "A synthetic deliverable.",
        "scope": {"mmio": 0, "tags": 0, "anchors": 0, "functions": 0},
        "items": {"mmio": [], "tags": [], "anchors": []},
        "functions": {"total": 0, "unmapped": 0, "located": 0, "decompiled": 0,
                      "spec_ready": 0, "entry_points": [], "credit": []},
        "notes": [],
    }


def shards() -> dict[str, dict]:
    core = _base_shard("S1_core", "synthetic core")
    core["items"]["mmio"] = [{
        "page": "0xf3810000", "window": "w0", "literal_loads": 2,
        "consumers": ["0x63a1b9f4"], "state": "LOCATED",
        "evidence": ["map:spica#SPC01"], "goal": "Name the register.",
        "note": "",
    }]
    core["items"]["tags"] = [{
        "tag": "Zoom", "strings": 2, "state": "LOCATED",
        "evidence": ["E2128"], "goal": "", "note": "",
    }]
    core["items"]["anchors"] = [
        {"id": "a.one", "address": "0xf3810034", "kind": "register",
         "title": "pinned register", "state": "LOCATED",
         "evidence": ["map:spica#SPC01"], "goal": "Decode it.", "note": ""},
        {"id": "a.two", "address": None, "kind": "question",
         "title": "unlocated question", "state": "UNMAPPED",
         "evidence": ["map:spica#F03"], "goal": "Find it.", "note": ""},
    ]
    core["scope"] = {"mmio": 1, "tags": 1, "anchors": 2, "functions": 1}
    core["functions"] = {
        "total": 1, "unmapped": 0, "located": 0, "decompiled": 0, "spec_ready": 1,
        "entry_points": ["0x63a1b9f4"],
        "credit": [{"va": "0x63a1b9f4", "state": "SPEC_READY",
                    "evidence": ["map:spica#SPC01"], "note": ""}],
    }
    return {"S1_core": core, "S2_empty": _base_shard("S2_empty", "synthetic empty")}


class ValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.denominators = denominators()
        self.shards = shards()

    def test_valid_fixture_passes(self) -> None:
        dashboard.validate(self.denominators, self.shards)

    def test_missing_shard_fails(self) -> None:
        del self.shards["S2_empty"]
        with self.assertRaisesRegex(dashboard.DashboardError, "missing shards"):
            dashboard.validate(self.denominators, self.shards)

    def test_unknown_shard_fails(self) -> None:
        self.shards["S3_extra"] = _base_shard("S3_extra", "extra")
        with self.assertRaisesRegex(dashboard.DashboardError, "not in denominators"):
            dashboard.validate(self.denominators, self.shards)

    def test_dropped_item_fails(self) -> None:
        self.shards["S1_core"]["items"]["tags"].pop()
        self.shards["S1_core"]["scope"]["tags"] = 0
        with self.assertRaisesRegex(dashboard.DashboardError, "in no shard"):
            dashboard.validate(self.denominators, self.shards)

    def test_duplicate_item_fails(self) -> None:
        duplicate = copy.deepcopy(self.shards["S1_core"]["items"]["tags"][0])
        self.shards["S2_empty"]["items"]["tags"].append(duplicate)
        self.shards["S2_empty"]["scope"]["tags"] = 1
        with self.assertRaisesRegex(dashboard.DashboardError, "appears in both"):
            dashboard.validate(self.denominators, self.shards)

    def test_invalid_state_fails(self) -> None:
        self.shards["S1_core"]["items"]["tags"][0]["state"] = "DONE"
        with self.assertRaisesRegex(dashboard.DashboardError, "invalid state"):
            dashboard.validate(self.denominators, self.shards)

    def test_scope_counter_mismatch_fails(self) -> None:
        self.shards["S1_core"]["scope"]["anchors"] = 1
        with self.assertRaisesRegex(dashboard.DashboardError, "scope.anchors"):
            dashboard.validate(self.denominators, self.shards)

    def test_function_state_conservation_fails(self) -> None:
        self.shards["S1_core"]["functions"]["unmapped"] = 1
        with self.assertRaisesRegex(dashboard.DashboardError, "do not sum to total"):
            dashboard.validate(self.denominators, self.shards)

    def test_credit_disagreement_fails(self) -> None:
        self.shards["S1_core"]["functions"]["credit"][0]["state"] = "LOCATED"
        with self.assertRaisesRegex(dashboard.DashboardError, "but credit lists"):
            dashboard.validate(self.denominators, self.shards)

    def test_function_without_credit_is_valid(self) -> None:
        self.shards["S1_core"]["functions"] = {
            "total": 1, "unmapped": 1, "located": 0, "decompiled": 0,
            "spec_ready": 0, "entry_points": ["0x63a1b9f4"], "credit": [],
        }
        dashboard.validate(self.denominators, self.shards)  # consistent, still valid

    def test_malformed_evidence_fails(self) -> None:
        self.shards["S1_core"]["items"]["anchors"][0]["evidence"] = ["looked at it"]
        with self.assertRaisesRegex(dashboard.DashboardError, "malformed evidence"):
            dashboard.validate(self.denominators, self.shards)

    def test_empty_evidence_fails(self) -> None:
        self.shards["S1_core"]["items"]["anchors"][0]["evidence"] = []
        with self.assertRaisesRegex(dashboard.DashboardError, "non-empty list"):
            dashboard.validate(self.denominators, self.shards)

    def test_address_pinned_anchor_cannot_be_unmapped(self) -> None:
        self.shards["S1_core"]["items"]["anchors"][0]["state"] = "UNMAPPED"
        with self.assertRaisesRegex(dashboard.DashboardError, "cannot be"):
            dashboard.validate(self.denominators, self.shards)

    def test_unlocated_anchor_must_stay_unmapped(self) -> None:
        self.shards["S1_core"]["items"]["anchors"][1]["state"] = "LOCATED"
        with self.assertRaisesRegex(dashboard.DashboardError, "no address"):
            dashboard.validate(self.denominators, self.shards)

    def test_function_in_wrong_shard_fails(self) -> None:
        self.denominators["functions"]["0x63a1b9f4"] = "S2_empty"
        with self.assertRaisesRegex(dashboard.DashboardError, "lives in"):
            dashboard.validate(self.denominators, self.shards)

    def test_mmio_page_outside_its_window_fails(self) -> None:
        self.shards["S1_core"]["items"]["mmio"][0]["page"] = "0xf3850000"
        self.denominators["mmio"] = ["0xf3850000"]
        with self.assertRaisesRegex(dashboard.DashboardError, "outside window"):
            dashboard.validate(self.denominators, self.shards)


class ArithmeticTests(unittest.TestCase):
    def test_maturity_and_state_totals(self) -> None:
        result = dashboard.compute(denominators(), shards())
        overall = result["overall"]
        self.assertEqual(overall["objects"], 5)
        # 3 LOCATED (mmio, tag, anchor) + 1 UNMAPPED + 1 SPEC_READY
        self.assertEqual(overall["states"]["LOCATED"], 3)
        self.assertEqual(overall["states"]["UNMAPPED"], 1)
        self.assertEqual(overall["states"]["SPEC_READY"], 1)
        self.assertAlmostEqual(overall["maturity"], (0.25 * 3 + 1.0) / 5)

    def test_empty_shard_is_zero(self) -> None:
        result = dashboard.compute(denominators(), shards())
        self.assertEqual(result["shards"]["S2_empty"]["maturity"], 0.0)

    def test_render_lists_every_shard(self) -> None:
        text = dashboard.render(dashboard.compute(denominators(), shards()),
                                denominators())
        for shard_id in SHARDS:
            self.assertIn(f"`{shard_id}`", text)
        self.assertIn("Overall maturity", text)


class CommandTests(unittest.TestCase):
    def setUp(self) -> None:
        ARTIFACTS.mkdir(parents=True, exist_ok=True)
        self.dir = ARTIFACTS / f"spica-phase0-{uuid.uuid4().hex[:8]}"
        (self.dir / "shards").mkdir(parents=True)
        (self.dir / "denominators.json").write_text(
            json.dumps(denominators(), indent=2), encoding="utf-8")
        for shard_id, payload in shards().items():
            (self.dir / "shards" / f"{shard_id}.json").write_text(
                json.dumps(payload, indent=2), encoding="utf-8")

    def tearDown(self) -> None:
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_dashboard_check_exit_codes(self) -> None:
        self.assertEqual(dashboard.main(["--check", "--out", str(self.dir)]), 0)
        path = self.dir / "shards" / "S1_core.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        payload["items"]["anchors"][0]["evidence"] = ["trust me"]
        path.write_text(json.dumps(payload), encoding="utf-8")
        self.assertEqual(dashboard.main(["--check", "--out", str(self.dir)]), 1)

    def test_renderer_splices_only_the_marked_block(self) -> None:
        doc = self.dir / "page.md"
        doc.write_text(
            "# Hand-written title\n\nintro\n\n"
            f"{renderer.MARKER_BEGIN}\nstale\n{renderer.MARKER_END}\n\nfooter\n",
            encoding="utf-8")
        _path, changed = renderer.update(doc, self.dir, write=True)
        self.assertTrue(changed)
        text = doc.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Hand-written title\n\nintro\n\n"))
        self.assertTrue(text.endswith("\n\nfooter\n"))
        self.assertIn("Generated status", text)
        self.assertNotIn("stale", text)
        _path, changed_again = renderer.update(doc, self.dir, write=True)
        self.assertFalse(changed_again)

    def test_renderer_requires_one_marker_pair(self) -> None:
        doc = self.dir / "page.md"
        doc.write_text("# no markers here\n", encoding="utf-8")
        with self.assertRaisesRegex(renderer.RenderError, "exactly one status block"):
            renderer.update(doc, self.dir, write=True)

    def test_renderer_check_detects_a_stale_block(self) -> None:
        doc = self.dir / "page.md"
        doc.write_text(
            f"# page\n\n{renderer.MARKER_BEGIN}\nold\n{renderer.MARKER_END}\n",
            encoding="utf-8")
        self.assertEqual(renderer.main(["--doc", str(doc), "--map", str(self.dir),
                                        "--check"]), 1)
        renderer.main(["--doc", str(doc), "--map", str(self.dir), "--write"])
        self.assertEqual(renderer.main(["--doc", str(doc), "--map", str(self.dir),
                                        "--check"]), 0)


def _real_map() -> tuple[dict, dict]:
    map_dir = ROOT / "docs" / "spica-map"
    return (dashboard.load_denominators(map_dir), dashboard.load_shards(map_dir))


class ShippedMapTests(unittest.TestCase):
    """The committed docs/spica-map tree is read-only here."""

    @unittest.skipUnless((ROOT / "docs" / "spica-map" / "denominators.json").is_file(),
                         "docs/spica-map is not present")
    def test_committed_map_validates(self) -> None:
        denominators, shards = _real_map()
        dashboard.validate(denominators, shards)
        result = dashboard.compute(denominators, shards)
        self.assertEqual(len(shards), 7)
        self.assertEqual(result["counts"]["anchors"], 35)
        self.assertGreater(result["overall"]["maturity"], 0.0)

    @doc_pin
    @unittest.skipUnless((ROOT / "docs" / "spica-map" / "denominators.json").is_file(),
                         "docs/spica-map is not present")
    def test_committed_page_block_is_current(self) -> None:
        doc = ROOT / "docs" / "SPICA_RESEARCH_MAP.md"
        _path, changed = renderer.update(doc, ROOT / "docs" / "spica-map",
                                         write=False)
        self.assertFalse(changed, "SPICA_RESEARCH_MAP.md status block is stale")


if __name__ == "__main__":
    unittest.main()
