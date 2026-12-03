"""FUJI-CP-1 tests: offline harness for user-downloaded official Fujifilm LUTs.

Everything here is synthetic: no network, no camera, no ``av-cam.bin`` and no
proprietary input.  The tests cover the selection rules with their recorded
reasons, fail-closed space classification, the ``unavailable`` fit stage when
the stock tables are absent, extraction path-traversal rejection, write
confinement, the deterministic fit-failure paths (lint refusal, input error,
internal error) and the metrics/preset-mapping code paths that do not need the
real stock tables.
"""
from __future__ import annotations

import ast
import contextlib
import dataclasses
import io
import json
import struct
import sys
import tempfile
import unittest
import unittest.mock as mock
import zipfile
from pathlib import Path

try:
    import numpy as np
except ImportError:  # pragma: no cover - exercised by stdlib-only interpreters
    np = None

ROOT = Path(__file__).resolve().parents[1]
CONVERTER = ROOT / "apps/lut-converter"
if np is not None and str(CONVERTER) not in sys.path:
    sys.path.insert(0, str(CONVERTER))

if np is not None:
    from lut_core.aces_fuji import FujiSpaceError, bridge_cube, detect_fuji_space
    from lut_core.cube import parse_cube
    from lut_core.decompose import decompose
    from lut_profiles.a6400 import a6400_profile
    from mods.film_sims import verify_official_luts as v
    from mods.film_sims.studio_core import get_target
else:  # pragma: no cover
    v = None


def _cube_text(gamma: str | None = None, gamut: str | None = None, size: int = 3,
               title: str | None = None, headers: bool = True) -> str:
    """A synthetic non-identity cube in official-style header form."""
    ax = np.linspace(0.0, 1.0, size)
    grid = np.stack(np.meshgrid(ax, ax, ax, indexing="ij"), -1).reshape(-1, 3)
    table = np.clip(grid * np.array([1.05, 0.97, 0.92]) + 0.01, 0.0, 1.0)
    lines = []
    if headers:
        lines.append("#FUJIFILM Corporation")
        lines.append(f"#Gamma:{gamma}")
        lines.append(f"#Gamut:{gamut}")
    if title:
        lines.append(f'TITLE "{title}"')
    lines.append(f"LUT_3D_SIZE {size}")
    lines.extend("%.6f %.6f %.6f" % tuple(row) for row in table)
    return "\n".join(lines) + "\n"


def _write_cube(path: Path, **kwargs) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_cube_text(**kwargs), encoding="utf-8")
    return path


def _fake_avcam(path: Path, *, profile: str = "a6400-8257", reverse_ec: bool = False,
                ramp: bool = True) -> Path:
    """A stand-in image whose EC/FC tables sit at one profile's own offsets.

    The buffer is not Sony stock data; it only exercises the identity and
    offset-sanity plumbing, so nothing derived from it is reported as a
    measurement.  ``reverse_ec`` breaks monotonicity on purpose (a wrong-offset
    read looks like that); ``ramp=False`` gives a flat, span-less curve.
    """
    entry = next(item for item in v.OFFSET_PROFILES if item.key == profile)
    # Cover every profile's offsets so ``load_stock_tables`` can also read its
    # own (discarded) addresses without running past the fixture.
    extent = max(item.ec_pa for item in v.OFFSET_PROFILES)
    extent = max(extent, max(item.fc_pa for item in v.OFFSET_PROFILES))
    extent = extent - v.IMAGE_BASE_PA + 4096
    buffer = bytearray(extent)
    values = np.linspace(0.0, 1023.0, 96)
    if reverse_ec:
        values = values[::-1].copy()
    if not ramp:
        values = np.full(96, 512.0)
    struct.pack_into("<96I", buffer, entry.ec_pa - v.IMAGE_BASE_PA,
                     *[int(round(value)) << 6 for value in values])
    struct.pack_into("<96H", buffer, entry.fc_pa - v.IMAGE_BASE_PA,
                     *[int(round(value)) for value in values])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bytes(buffer))
    return path


def _sha256(path: Path) -> str:
    import hashlib
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _register_identity(case: unittest.TestCase, image: Path) -> str:
    """Bind a synthetic image's digest to the real 8.2.5.7 offset profile.

    Production accepts only pinned digests, so a fixture image can never be
    trusted by accident; the test explicitly registers its own digest on a copy
    of the real profile and removes it again afterwards.
    """
    digest = _sha256(image)
    real = v.PROFILE_BY_SHA[v.PACKAGED_AVCAM_SHA256]
    v.PROFILE_BY_SHA[digest] = dataclasses.replace(real, image_sha256=digest)
    case.addCleanup(v.PROFILE_BY_SHA.pop, digest, None)
    return digest


def _report(sources, drop: Path, **kwargs):
    return v.build_report(sources, drop=drop, **kwargs)


def _staged_task(drop: Path, name: str = "ETERNA_F-Log2_to_BT709_33grid.cube"):
    """A classified and bridged cube task, ready for the fit stage."""
    path = _write_cube(drop / name, gamma="F-Log2 to ETERNA",
                       gamut="F-Gamut to ITU-R BT.709")
    task = v.load_and_classify(path)
    if v.run_bridge(task)["status"] != "ok":  # pragma: no cover - fixture guard
        raise AssertionError("fixture cube did not bridge")
    return task


def _outside_write_root(label: str) -> Path:
    """A path beside the patched write root: production must refuse it."""
    return Path(tempfile.gettempdir()) / f"fuji-cp1-{label}-outside"


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class WriteRootCase(unittest.TestCase):
    """A test case whose harness write root is its own temporary directory.

    Production confines every write to ``artifacts/`` (``WRITE_ROOT``); the
    harness reads the module attribute at call time, so patching it here is the
    same boundary rather than a bypass.  ``tmpdir()`` hands out child
    directories *inside* that root, so a test can never accidentally exercise a
    path production would refuse.
    """

    def setUp(self):
        super().setUp()
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self._write_root = Path(root.name)
        patcher = mock.patch.object(v, "WRITE_ROOT", self._write_root)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tmpdir(self):
        return tempfile.TemporaryDirectory(dir=self._write_root)


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestSelectionRules(WriteRootCase):
    def test_keeps_33grid_and_65grid_bt709(self):
        for name in ("ETERNA_F-Log2_to_BT709_33grid.cube",
                     "GFX100II/ETERNA_F-Log2C_to_Rec.709_65grid.cube"):
            with self.subTest(name=name):
                decision = v.select_member(name)
                self.assertTrue(decision.keep)
                self.assertIn(decision.reason, ("33grid-bt709", "65grid-bt709"))

    def test_skips_with_explicit_reasons(self):
        cases = {
            "ETERNA_F-Log2_to_BT709_17grid.cube": "17grid",
            "ETERNA_F-Log2_to_HLG_33grid.cube": "hlg",
            "ETERNA_F-Log2_to_WDR_33grid.cube": "wdr",
            "ETERNA_F-Log2_to_BT709.cube": "no-grid-marker",
            "F-Log2_to_sRGB_33grid.cube": "no-709-marker",
            "readme.txt": "non-cube-member",
            "folder/": "directory-entry",
            "../../escape_33grid_BT709.cube": "path-traversal",
            "/abs_33grid_BT709.cube": "path-traversal",
        }
        for name, reason in cases.items():
            with self.subTest(name=name):
                decision = v.select_member(name)
                self.assertFalse(decision.keep)
                self.assertEqual(decision.reason, reason)
                self.assertTrue(decision.detail)

    def test_skips_are_reported_not_dropped(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            with zipfile.ZipFile(drop / "pack.zip", "w") as archive:
                archive.writestr("a_F-Log2_to_BT709_33grid.cube",
                                 _cube_text("F-Log2 to PROVIA", "F-Gamut to ITU-R BT.709"))
                archive.writestr("a_F-Log2_to_HLG_33grid.cube",
                                 _cube_text("F-Log2 to PROVIA", "F-Gamut to ITU-R BT.709"))
            report = _report(v.scan_inputs(drop), drop,
                             avcam_path=drop / "absent-av-cam.bin")
            decisions = {row.get("member") or row.get("file"): row
                         for row in report["inputs"]["members"]}
            self.assertEqual(decisions["a_F-Log2_to_BT709_33grid.cube"]["decision"], "keep")
            self.assertEqual(decisions["a_F-Log2_to_HLG_33grid.cube"]["reason"], "hlg")
            self.assertEqual([item["reason"] for item in report["inputs"]["skipped"]], ["hlg"])

    def test_scan_ignores_own_extraction_output(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            _write_cube(drop / v.EXTRACTED_DIRNAME / "cached" / "x_33grid_709.cube",
                        gamma="F-Log2 to PROVIA", gamut="F-Gamut to ITU-R BT.709")
            self.assertEqual(v.scan_inputs(drop), [])

    def test_markers_are_matched_against_the_basename_only(self):
        keep = v.select_member("65grid/ETERNA_F-Log2_to_BT709_33grid.cube")
        self.assertTrue(keep.keep)
        self.assertEqual(keep.reason, "33grid-bt709")
        keep = v.select_member("33grid/ETERNA_F-Log2_to_BT709_65grid.cube")
        self.assertTrue(keep.keep)
        self.assertEqual(keep.reason, "65grid-bt709")

    def test_a_basename_with_both_grids_prefers_65grid(self):
        decision = v.select_member("pack/ETERNA_65grid_and_33grid_BT709.cube")
        self.assertTrue(decision.keep)
        self.assertEqual(decision.reason, "65grid-bt709")

    def test_a_parent_grid_directory_never_decides_the_variant(self):
        decision = v.select_member("65grid/ETERNA_F-Log2_to_HLG_33grid.cube")
        self.assertFalse(decision.keep)
        self.assertEqual(decision.reason, "hlg")
        decision = v.select_member("65grid/ETERNA_F-Log2_to_BT709.cube")
        self.assertFalse(decision.keep)
        self.assertEqual(decision.reason, "no-grid-marker")


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestSimulationLookRule(WriteRootCase):
    """D-015: the simulation-look rescue, pinned to the retained inventory.

    ``INVENTORY_SIMULATION_TOKENS`` is the enumeration a reviewer can check
    against ``artifacts/tests/fuji-cp2/inventory.txt`` (the ``no-709-marker``
    members of the five packs); the test asserts the module constant against
    this fixture list instead of reading the repository file at test time.
    """

    INVENTORY_SIMULATION_TOKENS = (
        "classic-chrome",
        "classic-neg",
        "eterna-bb",
        "reala-ace",
        "eterna",
        "pro-neg",
        "provia",
        "velvia",
        "acros",
        "astia",
    )

    # One real member per token, copied verbatim from the inventory receipt.
    INVENTORY_SIMULATION_MEMBERS = {
        "gfx-eterna-55-3d-lut-v110/33Grid/F-Log/FLog_to_ETERNA-BB_33grid_V.1.00.cube":
            "eterna-bb",
        "gfx-eterna-55-3d-lut-v110/33Grid/F-Log/FLog_to_ETERNA_33grid_V.1.00.cube":
            "eterna",
        "gfx-eterna-55-3d-lut-v110/33Grid/F-Log2/FLog2_to_ACROS_33grid_V.1.00.cube":
            "acros",
        "gfx-eterna-55-3d-lut-v110/33Grid/F-Log2/FLog2_to_ASTIA_33grid_V.1.00.cube":
            "astia",
        "gfx-eterna-55-3d-lut-v110/33Grid/F-Log2/"
        "FLog2_to_CLASSIC-CHROME_33grid_V.1.00.cube": "classic-chrome",
        "gfx-eterna-55-3d-lut-v110/33Grid/F-Log2/"
        "FLog2_to_CLASSIC-Neg._33grid_V.1.00.cube": "classic-neg",
        "gfx-eterna-55-3d-lut-v110/33Grid/F-Log2/"
        "FLog2_to_PRO-Neg.Std_33grid_V.1.00.cube": "pro-neg",
        "gfx-eterna-55-3d-lut-v110/33Grid/F-Log2/FLog2_to_PROVIA_33grid_V.1.00.cube":
            "provia",
        "gfx-eterna-55-3d-lut-v110/33Grid/F-Log2/"
        "FLog2_to_REALA-ACE_33grid_V.1.00.cube": "reala-ace",
        "gfx-eterna-55-3d-lut-v110/65Grid/F-Log2C/"
        "FLog2C_to_Velvia_65grid_V.1.00.cube": "velvia",
    }

    def test_enumeration_matches_the_inventory_receipt(self):
        self.assertEqual(v.SIMULATION_TOKENS, self.INVENTORY_SIMULATION_TOKENS)
        # Most specific token first: a longer normalized token must never sit
        # behind one it contains, or "eterna" would name an ETERNA-BB member.
        keys = [v.normalize_name(token) for token in v.SIMULATION_TOKENS]
        self.assertEqual(keys, sorted(keys, key=lambda key: (-len(key), key)))

    def test_inventory_simulation_members_are_kept(self):
        self.assertEqual(set(self.INVENTORY_SIMULATION_MEMBERS.values()),
                         set(self.INVENTORY_SIMULATION_TOKENS))
        for name, token in self.INVENTORY_SIMULATION_MEMBERS.items():
            with self.subTest(name=name):
                decision = v.select_member(name)
                self.assertTrue(decision.keep)
                self.assertEqual(decision.reason, "simulation-look")
                self.assertIn(repr(token), decision.detail)

    def test_grid_variant_is_reported_for_simulation_looks(self):
        for grid in ("33grid", "65grid"):
            with self.subTest(grid=grid):
                decision = v.select_member(f"pack/FLog2_to_ETERNA_{grid}_V.1.00.cube")
                self.assertEqual(decision.reason, "simulation-look")
                self.assertTrue(decision.detail.startswith(grid))
                self.assertEqual(v.grid_marker(f"pack/x_{grid}_y.cube"), grid)

    def test_709_marker_still_wins_over_the_simulation_token(self):
        cases = {
            # ETERNA is both a simulation token and a log-passthrough target.
            "gfx100II-3d-lut-v100/F-Log/"
            "GFX100II_FLog_FGamut_to_ETERNA-BB_BT.709_33grid_V.1.00.cube":
                "33grid-bt709",
            "gfx100II-3d-lut-v100/F-Log/"
            "GFX100II_FLog_FGamut_to_ETERNA_BT.709_33grid_V.1.00.cube":
                "33grid-bt709",
            "x-pro3-3d-lut-v101/F-Log/"
            "XPro3_FLog_FGamut_to_ETERNA_BT.709_33grid_V.1.01.cube": "33grid-bt709",
            "gfx-eterna-55-3d-lut-v110/65Grid/F-Log/"
            "FLog_to_FLog-709_65grid_V.1.00.cube": "65grid-bt709",
        }
        for name, reason in cases.items():
            with self.subTest(name=name):
                decision = v.select_member(name)
                self.assertTrue(decision.keep)
                self.assertEqual(decision.reason, reason)

    def test_17grid_hlg_wdr_skip_even_with_a_simulation_token(self):
        cases = {
            "pack/FLog2_to_ETERNA_17grid_V.1.00.cube": "17grid",
            "pack/FLog2_to_ETERNA_HLG_33grid_V.1.00.cube": "hlg",
            "pack/FLog2_to_ETERNA-BB_WDR_33grid_V.1.00.cube": "wdr",
            "pack/FLog2C_to_Velvia_WDR-709_65grid_V.1.10.cube": "wdr",
        }
        for name, reason in cases.items():
            with self.subTest(name=name):
                decision = v.select_member(name)
                self.assertFalse(decision.keep)
                self.assertEqual(decision.reason, reason)

    def test_unenumerated_look_names_are_not_rescued(self):
        # D-015's example list mentions these; no pack ships one, so the
        # enumeration (not the example) decides and they keep the old skip.
        for token in ("Nostalgic-Neg", "Monochrome", "Sepia"):
            with self.subTest(token=token):
                decision = v.select_member(f"pack/FLog2_to_{token}_33grid_V.1.00.cube")
                self.assertFalse(decision.keep)
                self.assertEqual(decision.reason, "no-709-marker")

    def test_separators_and_case_are_normalized(self):
        for name in ("pack/FLog2_to_CLASSIC_NEG_33grid.cube",
                     "pack/FLog2_to_classic neg_33grid.cube",
                     "pack/FLog2_to_ClassicNeg_33grid.cube",
                     "pack/FLog2_to_eterna.bb_65grid.cube"):
            with self.subTest(name=name):
                decision = v.select_member(name)
                self.assertTrue(decision.keep)
                self.assertEqual(decision.reason, "simulation-look")

    def test_report_records_per_rule_counts_and_look_provenance(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            with zipfile.ZipFile(drop / "pack.zip", "w") as archive:
                archive.writestr("a_F-Log2_to_ETERNA_33grid.cube",
                                 _cube_text("F-Log2 to ETERNA",
                                            "F-Gamut to ITU-R BT.709"))
                archive.writestr("b_F-Log2_to_BT709_33grid.cube",
                                 _cube_text("F-Log2 to PROVIA",
                                            "F-Gamut to ITU-R BT.709"))
                archive.writestr("c_FLog2_to_ETERNA_17grid.cube",
                                 _cube_text("F-Log2 to ETERNA",
                                            "F-Gamut to ITU-R BT.709"))
            report = _report(v.scan_inputs(drop), drop,
                             avcam_path=drop / "absent-av-cam.pin")
            counts = report["inputs"]["selection_counts"]
            self.assertEqual(counts["keep"], {"33grid-bt709": 1,
                                              "simulation-look": 1})
            self.assertEqual(counts["skip"], {"17grid": 1})
            self.assertEqual(report["inputs"]["simulation_tokens"],
                             list(self.INVENTORY_SIMULATION_TOKENS))
            looks = [entry for entry in report["cubes"]
                     if entry["source"]["selection_reason"] == "simulation-look"]
            self.assertEqual(len(looks), 1)
            source = looks[0]["source"]
            self.assertEqual(source["member"], "a_F-Log2_to_ETERNA_33grid.cube")
            self.assertEqual(source["grid"], "33grid")
            self.assertEqual(len(source["zip_sha256"]), 64)
            self.assertEqual(len(source["sha256"]), 64)
            matrix = report["preset_mapping_matrix"]
            self.assertEqual([row["member"] for row in matrix["simulation_luts"]],
                             ["a_F-Log2_to_ETERNA_33grid.cube"])
            self.assertEqual(matrix["simulation_luts"][0]["presets"], ["eterna"])
            self.assertIn("nostalgic-neg",
                          matrix["shipped_presets_without_official_lut"])
            self.assertEqual(matrix["status"], "report only")


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestClassification(WriteRootCase):
    def test_three_spaces_detected_from_synthetic_headers(self):
        cases = {
            ("F-Log to PROVIA", "F-Gamut to ITU-R BT.709"): "flog-rec2020",
            ("F-Log2 to PROVIA", "F-Gamut to ITU-R BT.709"): "flog2-rec2020",
            ("F-Log2 C to PROVIA", "F-GamutC to ITU-R BT.709"): "flog2c-fgamutc",
        }
        with self.tmpdir() as tmp:
            for index, ((gamma, gamut), key) in enumerate(cases.items()):
                with self.subTest(key=key):
                    path = _write_cube(Path(tmp) / f"cube{index}_33grid_709.cube",
                                       gamma=gamma, gamut=gamut)
                    task = v.load_and_classify(path)
                    self.assertEqual(task.stage_classify["status"], "ok")
                    self.assertEqual(task.stage_classify["space"], key)
                    self.assertIsNotNone(task.space)
                    self.assertEqual(task.cube.size, 3)
                    # The M1 bridge runs offline and exposes its evidence.
                    stage = v.run_bridge(task)
                    self.assertEqual(stage["status"], "ok")
                    self.assertEqual(stage["report"]["target"], "S-Gamut3.Cine")
                    self.assertEqual(stage["report"]["source"], key)
                    self.assertTrue(stage["report"]["route"])
                    self.assertIsNotNone(task.bridged)

    def test_missing_headers_is_an_error_not_a_guess(self):
        with self.tmpdir() as tmp:
            path = _write_cube(Path(tmp) / "no_headers_33grid_709.cube",
                               headers=False, title="ETERNA conversion")
            task = v.load_and_classify(path)
            self.assertEqual(task.stage_classify["status"], "error")
            self.assertIn("FujiSpaceError", task.stage_classify["error"])
            self.assertIsNone(task.space)
            self.assertNotIn("space", task.stage_classify)

            report = _report(v.scan_inputs(Path(tmp)), Path(tmp),
                             avcam_path=Path(tmp) / "absent-av-cam.bin")
            entry = report["cubes"][0]
            self.assertEqual(entry["classify"]["status"], "error")
            self.assertNotIn("space", entry["classify"])
            self.assertEqual(entry["bridge"]["status"], "unavailable")
            self.assertIn("classification failed", entry["bridge"]["reason"])

    def test_detect_fuji_space_still_fails_closed(self):
        text = _cube_text(headers=False)
        with self.assertRaises(FujiSpaceError):
            detect_fuji_space(parse_cube(text), text)


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestFitAndMetrics(WriteRootCase):
    def test_fit_is_unavailable_without_avcam_and_bridge_still_runs(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            absent = drop / "nowhere" / "av-cam.bin"
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            report = _report(v.scan_inputs(drop), drop, avcam_path=absent)
            self.assertEqual(report["stock_tables"]["status"], "unavailable")
            self.assertIn("av-cam.bin missing", report["stock_tables"]["reason"])
            entry = report["cubes"][0]
            self.assertEqual(entry["classify"]["space"], "flog2-rec2020")
            self.assertEqual(entry["bridge"]["status"], "ok")
            self.assertEqual(entry["fit"]["status"], "unavailable")
            self.assertEqual(entry["fit"]["checked_path"], str(absent))
            self.assertIn("av-cam.bin missing", entry["fit"]["reason"])
            self.assertEqual(entry["metrics"]["status"], "unavailable")
            self.assertIsNone(entry["metrics"].get("de76"))

    def test_metrics_compare_bridged_cube_against_fitted_pipeline(self):
        with self.tmpdir() as tmp:
            path = _write_cube(Path(tmp) / "ETERNA_F-Log2_to_BT709_33grid.cube",
                               gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            task = v.load_and_classify(path)
            self.assertEqual(task.stage_classify["status"], "ok")
            self.assertEqual(v.run_bridge(task)["status"], "ok")
            task.preset, _ = decompose(task.bridged, a6400_profile)
            metrics = v.measure(task)
            self.assertEqual(metrics["status"], "ok")
            self.assertEqual(metrics["grid"], 33)
            self.assertEqual(metrics["grid_samples"], 33 ** 3)
            self.assertGreater(metrics["samples"], 0)
            self.assertLessEqual(metrics["samples"], 33 ** 3)
            self.assertEqual(metrics["colorchecker"]["patches"], 24)
            self.assertEqual(metrics["skin_tones"]["patches"], 45)
            for name in ("mean", "p95", "max"):
                self.assertTrue(np.isfinite(metrics["de76"][name]))
            self.assertLessEqual(metrics["de76"]["mean"], metrics["de76"]["p95"])
            self.assertLessEqual(metrics["de76"]["p95"], metrics["de76"]["max"])
            for name in ("mean", "p95"):
                self.assertTrue(np.isfinite(metrics["de00"][name]))
            self.assertTrue(np.isfinite(metrics["skin_hue"]["mean_abs_deg"]))
            self.assertLessEqual(metrics["skin_hue"]["mean_abs_deg"], 180.0)
            self.assertTrue(np.isfinite(metrics["neutral_chroma"]["app_mean"]))
            self.assertEqual(metrics["skin_hue"]["patches"], 45)
            self.assertEqual(metrics["neutral_chroma"]["ramp"], 512)

    def test_metrics_refuse_a_missing_fit(self):
        task = v.CubeWork(path=Path("unused.cube"), source={}, stage_classify={})
        metrics = v.measure(task)
        self.assertEqual(metrics["status"], "unavailable")
        self.assertIsNone(metrics.get("de76"))

    def test_fit_stage_records_lint_failure_with_full_gate_report(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            fake = _fake_avcam(drop / "fixture-av-cam.bin")
            digest = _register_identity(self, fake)
            report = _report(v.scan_inputs(drop), drop, avcam_path=fake,
                             avcam_sha256=digest)
            self.assertEqual(report["stock_tables"]["status"], "available")
            self.assertEqual(report["stock_tables"]["identity"]["offset_profile"],
                             "a6400-8257")
            self.assertTrue(report["stock_tables"]["sanity"]["ok"])
            self.assertEqual(report["stock_tables"]["identity"]["sha256"], digest)
            entry = report["cubes"][0]
            self.assertIn(entry["fit"]["status"], ("ok", "lint-fail"))
            if entry["fit"]["status"] == "lint-fail":
                gate = entry["fit"]["report"]
                self.assertEqual(gate["verdict"], "fail")
                self.assertEqual(len(gate["results"]), 5)
                self.assertEqual(gate["waivers"], [])
                self.assertEqual(entry["metrics"]["status"], "unavailable")
            else:
                self.assertEqual(entry["fit"]["report"]["lint"]["waivers"], [])
                self.assertEqual(entry["metrics"]["status"], "ok")


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestStockIdentityAndOffsets(WriteRootCase):
    """The stock tables are only trusted after identity and offset checks."""

    def test_verified_identity_is_accepted(self):
        with self.tmpdir() as tmp:
            image = _fake_avcam(Path(tmp) / "av-cam.bin")
            digest = _register_identity(self, image)
            state = v.resolve_stock(avcam_path=image, avcam_sha256=digest)
            self.assertTrue(state.available)
            self.assertIsNone(state.reason)
            self.assertEqual(state.target, "a6400")
            self.assertEqual(state.identity["offset_profile"], "a6400-8257")
            self.assertEqual(state.identity["sha256"], digest)
            self.assertTrue(state.sanity["ok"])
            self.assertEqual(state.sanity["profile"]["ec_pa"], "0x03e3e6cc")
            self.assertEqual(state.sanity["profile"]["fc_pa"], "0x03e784f0")
            self.assertEqual(len(state.stock["ec_stock"]), 96)
            self.assertEqual(len(state.stock["fc_stock"]), 96)

    def test_hash_mismatch_is_refused_fail_closed(self):
        with self.tmpdir() as tmp:
            image = _fake_avcam(Path(tmp) / "av-cam.bin")
            _register_identity(self, image)
            state = v.resolve_stock(avcam_path=image, avcam_sha256="00" * 32)
            self.assertFalse(state.available)
            self.assertIsNone(state.stock)
            self.assertIn("does not match the expected", state.reason)
            self.assertEqual(state.candidates[-1]["status"], "hash-mismatch")
            self.assertEqual(state.candidates[-1]["sha256"], _sha256(image))

    def test_unknown_path_without_expected_hash_is_refused(self):
        with self.tmpdir() as tmp:
            image = _fake_avcam(Path(tmp) / "copied.bin")
            state = v.resolve_stock(avcam_path=image)
            self.assertFalse(state.available)
            self.assertIn("no evidenced sha256", state.reason)
            self.assertEqual(state.candidates[-1]["status"], "unverified")

    def test_matching_hash_without_offset_profile_is_refused(self):
        with self.tmpdir() as tmp:
            image = _fake_avcam(Path(tmp) / "av-cam.bin")
            foreign = "ab" * 32
            state = v.resolve_stock(avcam_path=image, avcam_sha256=foreign)
            self.assertFalse(state.available)
            self.assertEqual(state.candidates[-1]["status"], "hash-mismatch")

    def test_offset_sanity_refuses_a_non_monotone_curve(self):
        with self.tmpdir() as tmp:
            image = _fake_avcam(Path(tmp) / "av-cam.bin", reverse_ec=True)
            digest = _register_identity(self, image)
            state = v.resolve_stock(avcam_path=image, avcam_sha256=digest)
            self.assertFalse(state.available)
            self.assertIn("offset sanity failed", state.reason)
            row = state.candidates[-1]
            self.assertEqual(row["status"], "sanity-fail")
            self.assertFalse(row["sanity"]["checks"]["ec_monotone"])
            self.assertEqual(row["sanity"]["numbers"]["ec"]["first_decrease_index"], 0)

    def test_offset_sanity_refuses_a_flat_curve(self):
        with self.tmpdir() as tmp:
            image = _fake_avcam(Path(tmp) / "av-cam.bin", ramp=False)
            digest = _register_identity(self, image)
            state = v.resolve_stock(avcam_path=image, avcam_sha256=digest)
            self.assertFalse(state.available)
            row = state.candidates[-1]
            self.assertFalse(row["sanity"]["checks"]["ec_span"])
            self.assertFalse(row["sanity"]["checks"]["fc_span"])

    def test_cross_checks_record_the_rejected_release_offsets(self):
        with self.tmpdir() as tmp:
            image = _fake_avcam(Path(tmp) / "av-cam.bin")
            digest = _register_identity(self, image)
            state = v.resolve_stock(avcam_path=image, avcam_sha256=digest)
            cross = state.sanity["cross_checks"]
            self.assertEqual({item["profile"] for item in cross},
                             {"a6400-8260", "a6100-8260"})
            for item in cross:
                self.assertFalse(item["applies"])
                self.assertIsNone(item["checks"].get("a0_row_sums_q10"))

    def test_packaged_image_matches_its_manifest_identity(self):
        if not v.PACKAGED_AVCAM.is_file():  # pragma: no cover - gitignored input
            self.skipTest("packaged av-cam.bin is not present in this checkout")
        state = v.resolve_stock()
        self.assertTrue(state.available, state.reason)
        manifest_sha, _ = v.packaged_avcam_sha256()
        self.assertEqual(state.identity["sha256"], manifest_sha)
        self.assertEqual(state.identity["offset_profile"], "a6400-8257")
        self.assertTrue(state.sanity["ok"])


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestExtraction(WriteRootCase):
    def test_path_traversal_is_rejected(self):
        with self.tmpdir() as tmp:
            root = Path(tmp) / "extracted"
            root.mkdir()
            archive_path = Path(tmp) / "evil.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("../../escape.cube", "x")
                archive.writestr("/absolute.cube", "x")
                archive.writestr("nested/ok.cube", "x")
            with zipfile.ZipFile(archive_path) as archive:
                for member in ("../../escape.cube", "/absolute.cube"):
                    with self.subTest(member=member):
                        with self.assertRaises(v.ExtractionPathError):
                            v.extract_member(archive, member, root)
                written = v.extract_member(archive, "nested/ok.cube", root)
            self.assertEqual(written.read_text(), "x")
            self.assertTrue(written.is_relative_to(root.resolve()))
            self.assertFalse((Path(tmp) / "escape.cube").exists())
            self.assertFalse((Path(Path(tmp).anchor) / "absolute.cube").exists())

    def test_traversal_member_is_recorded_as_skipped(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            with zipfile.ZipFile(drop / "pack.zip", "w") as archive:
                archive.writestr("../escape_33grid_BT709.cube",
                                 _cube_text("F-Log2 to PROVIA", "F-Gamut to ITU-R BT.709"))
            report = _report(v.scan_inputs(drop), drop,
                             avcam_path=drop / "absent-av-cam.bin")
            row = report["inputs"]["members"][0]
            self.assertEqual(row["decision"], "skip")
            self.assertEqual(row["reason"], "path-traversal")
            self.assertEqual(report["inputs"]["kept_cubes"], 0)
            self.assertFalse((drop.parent / "escape_33grid_BT709.cube").exists())


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestCliAndReports(WriteRootCase):
    def test_missing_and_empty_drop_exit_2_without_a_report(self):
        with self.tmpdir() as tmp:
            out = Path(tmp) / "out"
            missing = Path(tmp) / "missing"
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(v.run(drop=missing, out_dir=out), 2)
            self.assertIn("--init", stderr.getvalue())
            empty = Path(tmp) / "empty"
            empty.mkdir()
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(v.run(drop=empty, out_dir=out), 2)
            self.assertIn("no .zip or .cube", stderr.getvalue())
            self.assertFalse(out.exists())

    def test_init_writes_readme_once(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            readme = v.init_drop(drop)
            self.assertTrue(readme.is_file())
            text = readme.read_text(encoding="utf-8")
            self.assertIn("noncommercial", text)
            self.assertIn("33grid", text)
            self.assertIn("https://fujifilm-x.com/global/support/download/lut/", text)
            readme.write_text("sentinel", encoding="utf-8")
            v.init_drop(drop)
            self.assertEqual(readme.read_text(encoding="utf-8"), "sentinel")

    def test_report_files_carry_interpreter_and_git_identity(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            drop.mkdir()
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            report = _report(v.scan_inputs(drop), drop,
                             avcam_path=drop / "absent-av-cam.bin")
            out = Path(tmp) / "out"
            json_path, md_path = v.write_reports(report, out_dir=out)
            self.assertTrue(json_path.is_file() and md_path.is_file())
            loaded = json.loads(json_path.read_text(encoding="utf-8"))
            self.assertEqual(loaded["schema"], v.SCHEMA)
            self.assertEqual(loaded["interpreter"]["executable"], sys.executable)
            self.assertEqual(set(loaded["git"]), {"branch", "head"})
            self.assertEqual(loaded["preset_comparison"]["status"], "unavailable")
            self.assertIn("PROVIA", loaded["preset_comparison"]["reason"])
            markdown = md_path.read_text(encoding="utf-8")
            self.assertIn("# Official Fujifilm LUT verification", markdown)
            self.assertIn("flog2-rec2020", markdown)

    def test_cli_reports_zero_on_a_populated_drop(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            drop.mkdir()
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            out = Path(tmp) / "out"
            argv = ["--drop", str(drop), "--out-dir", str(out)]
            with contextlib.redirect_stdout(io.StringIO()) as stdout:
                self.assertEqual(v.main(argv), 0)
            self.assertIn("report:", stdout.getvalue())
            self.assertEqual(len(list(out.glob("report-*.json"))), 1)
            self.assertEqual(len(list(out.glob("summary-*.md"))), 1)


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestPresetMapping(WriteRootCase):
    def test_maps_official_names_to_shipped_presets(self):
        cases = {
            "ETERNA_F-Log2_to_BT709_33grid": (["eterna"], ["ETERNA"]),
            "GFX100II_CLASSIC_CHROME_F-Log2C_to_BT709_65grid": (["classic-chrome"],
                                                                ["Classic Chrome"]),
            "X-T5_Eterna_Bleach_Bypass_F-Log2_to_BT709_33grid": (
                ["eterna-bleach-bypass"], ["Eterna Bleach Bypass"]),
            "GFX100II_FLog2_FGamut_to_ETERNA-BB_BT.709_33grid_V.1.00": (
                ["eterna-bleach-bypass"], ["Eterna Bleach Bypass"]),
            "FLog2_to_PRO-Neg.Std_33grid_V.1.00": ([], []),
            "no_simulation_in_this_name_33grid_709": ([], []),
        }
        for name, (presets, recipes) in cases.items():
            with self.subTest(name=name):
                mapping = v.map_presets(name)
                self.assertEqual(sorted(mapping["presets"]), sorted(presets))
                self.assertEqual(sorted(mapping["recipes_3d"]), sorted(recipes))

    def test_preset_comparison_computes_metrics_with_provia_baseline(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            drop.mkdir()
            _write_cube(drop / "FLog2_to_PROVIA_33grid_V.1.00.cube",
                        gamma="F-Log2 to PROVIA", gamut="F-Gamut to ITU-R BT.709")
            _write_cube(drop / "FLog2_to_ETERNA_33grid_V.1.00.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            report = _report(v.scan_inputs(drop), drop,
                             avcam_path=drop / "absent-av-cam.bin")
            comp = report["preset_comparison"]
            self.assertEqual(comp["status"], "ok")
            self.assertEqual(comp["baseline_cube"], "FLog2_to_PROVIA_33grid_V.1.00.cube")
            recipes = {row["recipe"]: row for row in comp["presets"]}
            self.assertIn("PROVIA", recipes)
            self.assertIn("ETERNA", recipes)
            self.assertTrue(np.isfinite(recipes["ETERNA"]["recipe_colorchecker_de00"]["mean"]))
            self.assertTrue(np.isfinite(recipes["ETERNA"]["isp_colorchecker_de00"]["mean"]))
            self.assertEqual(len(recipes["ETERNA"]["top_3_worst_patches"]), 3)

    def test_preset_mapping_is_resolved_by_the_bridge(self):
        with self.tmpdir() as tmp:
            path = _write_cube(Path(tmp) / "ETERNA_F-Log2_to_BT709_33grid.cube",
                               gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            task = v.load_and_classify(path)
            bridged = v.run_bridge(task)
            self.assertEqual(bridged["status"], "ok")
            self.assertEqual(v.map_presets(path.stem)["presets"], ["eterna"])


GATE_NAMES = {"neutral-axis", "skin-hue", "monotonic-luminance", "banding", "clipping"}


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestFitFailurePaths(WriteRootCase):
    """F1/F2/F9: a failed or mis-gated fit never leaves metrics behind."""

    def _stock(self, drop: Path) -> "v.StockState":
        image = _fake_avcam(drop / "fixture-av-cam.bin")
        digest = _register_identity(self, image)
        state = v.resolve_stock(avcam_path=image, avcam_sha256=digest)
        self.assertTrue(state.available, state.reason)
        return state

    def test_lint_refusal_is_deterministic_and_keeps_the_full_gate_report(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            task = _staged_task(drop)
            stock = self._stock(drop)
            with mock.patch.object(
                    v, "convert_fuji_look",
                    side_effect=v.LookLintError(
                        "look failed an unwaived look gate: skin-hue=25.4")):
                stage = v.run_fit(task, stock)
            self.assertEqual(stage["status"], "lint-fail")
            self.assertIn("skin-hue=25.4", stage["error"])
            gate = stage["report"]
            self.assertIn("verdict", gate)
            self.assertEqual(gate["waivers"], [])
            self.assertEqual(len(gate["results"]), 5)
            self.assertEqual({result["gate"] for result in gate["results"]}, GATE_NAMES)
            for result in gate["results"]:
                self.assertIn(result["status"], {"pass", "warn", "fail", "waived"})
                self.assertTrue(np.isfinite(result["value"]))
                self.assertTrue(result["detail"])
            self.assertIsNone(task.preset)
            metrics = v.measure(task)
            self.assertEqual(metrics["status"], "unavailable")
            self.assertIsNone(metrics.get("de76"))

    def test_lint_refusal_withholds_metrics_in_the_report(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            image = _fake_avcam(drop / "fixture-av-cam.bin")
            digest = _register_identity(self, image)
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            with mock.patch.object(v, "convert_fuji_look",
                                   side_effect=v.LookLintError("refused by mock")):
                report = _report(v.scan_inputs(drop), drop, avcam_path=image,
                                 avcam_sha256=digest)
            entry = report["cubes"][0]
            self.assertEqual(entry["fit"]["status"], "lint-fail")
            self.assertEqual(len(entry["fit"]["report"]["results"]), 5)
            self.assertEqual(entry["metrics"]["status"], "unavailable")
            self.assertEqual(entry["metrics"]["fit_status"], "lint-fail")
            self.assertIsNone(entry["metrics"].get("de76"))
            # A refused look is a finding, not a harness error.
            self.assertEqual(report["errors_summary"]["count"], 0)

    def test_generic_exception_clears_the_preset_and_counts_as_an_error(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            task = _staged_task(drop)
            stock = self._stock(drop)
            with mock.patch.object(v, "convert_fuji_look",
                                   side_effect=RuntimeError("boom")):
                stage = v.run_fit(task, stock)
            self.assertEqual(stage["status"], "error")
            self.assertTrue(stage["internal"])
            self.assertIn("RuntimeError: boom", stage["error"])
            self.assertIsNone(task.preset)
            self.assertEqual(v.measure(task)["status"], "unavailable")

    def test_generic_exception_is_counted_and_shouts_on_stderr(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            image = _fake_avcam(drop / "fixture-av-cam.bin")
            digest = _register_identity(self, image)
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            with mock.patch.object(v, "convert_fuji_look",
                                   side_effect=RuntimeError("boom")):
                report = _report(v.scan_inputs(drop), drop, avcam_path=image,
                                 avcam_sha256=digest)
            entry = report["cubes"][0]
            self.assertEqual(entry["fit"]["status"], "error")
            self.assertTrue(entry["fit"]["internal"])
            self.assertEqual(entry["metrics"]["status"], "unavailable")
            self.assertEqual(report["errors_summary"]["count"], 1)
            self.assertEqual(report["errors_summary"]["internal"], 1)
            self.assertEqual(report["errors_summary"]["member_errors"], 0)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr):
                self.assertTrue(v.warn_on_errors(report))
            self.assertIn("WARNING", stderr.getvalue())
            self.assertIn("1 recorded harness error(s)", stderr.getvalue())

    def test_input_error_is_unavailable_not_an_internal_error(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            task = _staged_task(drop)
            stock = self._stock(drop)
            with mock.patch.object(v, "convert_fuji_look",
                                   side_effect=ValueError("bad cube")):
                stage = v.run_fit(task, stock)
            self.assertEqual(stage["status"], "unavailable")
            self.assertFalse(stage["internal"])
            self.assertIsNone(task.preset)
            self.assertEqual(v.measure(task)["status"], "unavailable")

    def test_metrics_are_withheld_when_the_gate_uses_the_rust_preset(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            task = _staged_task(drop)
            stock = self._stock(drop)
            stub = mock.Mock(report={"stub": True})
            with mock.patch.object(v, "gate_preset_source", return_value=v.GATE_PRESET_RUST), \
                    mock.patch.object(v, "convert_fuji_look", return_value=stub):
                stage = v.run_fit(task, stock)
            self.assertEqual(stage["status"], "ok")
            self.assertEqual(stage["gate_preset_source"], "bionz_isp")
            self.assertEqual(stage["measured_preset_source"], v.MEASURED_PRESET_SOURCE)
            self.assertFalse(stage["metrics_allowed"])
            self.assertIn("metrics_parity", stage["metrics_reason"])
            metrics = v.measure(task)
            self.assertEqual(metrics["status"], "unavailable")
            self.assertIn("bionz_isp", metrics["reason"])
            self.assertIsNone(metrics.get("de76"))

    def test_metrics_are_allowed_when_gate_and_measurement_agree(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            task = _staged_task(drop)
            stock = self._stock(drop)
            stub = mock.Mock(report={"stub": True})
            with mock.patch.object(v, "gate_preset_source",
                                   return_value=v.MEASURED_PRESET_SOURCE), \
                    mock.patch.object(v, "convert_fuji_look", return_value=stub):
                stage = v.run_fit(task, stock)
            self.assertEqual(stage["status"], "ok")
            self.assertTrue(stage["metrics_allowed"])
            self.assertNotIn("metrics_reason", stage)
            self.assertEqual(v.measure(task)["status"], "ok")

    def test_metrics_are_allowed_when_bionz_isp_present_but_fit_used_python(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            task = _staged_task(drop)
            stock = self._stock(drop)
            stub = mock.Mock(report={"source": "python"})
            with mock.patch.object(v, "gate_preset_source", return_value=v.GATE_PRESET_RUST), \
                    mock.patch.object(v, "convert_fuji_look", return_value=stub):
                stage = v.run_fit(task, stock)
            self.assertEqual(stage["status"], "ok")
            self.assertTrue(stage["metrics_allowed"])
            self.assertEqual(stage["gate_preset_source"], v.MEASURED_PRESET_SOURCE)
            self.assertEqual(v.measure(task)["status"], "ok")

    def test_run_fit_decomposes_once_per_cube(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            task = _staged_task(drop)
            stock = self._stock(drop)
            with mock.patch.object(v, "decompose", wraps=v.decompose) as spy:
                stage = v.run_fit(task, stock)
            self.assertIn(stage["status"], ("ok", "lint-fail"))
            self.assertEqual(spy.call_count, 1)

    def _override_matrices(self):
        """A live-JSON style override: a valid A0 that is not the pinned rows."""
        identity = [1024, 0, 0, 0, 1024, 0, 0, 0, 1024]
        real = v.load_stock_tables

        def fake(target, avcam_path=None):
            tables = dict(real(target, avcam_path=avcam_path))
            tables["a0_stock"] = list(identity)
            return tables

        return mock.patch.object(v, "load_stock_tables", side_effect=fake)

    def test_live_matrix_override_fails_closed_by_default(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            image = _fake_avcam(drop / "fixture-av-cam.bin")
            digest = _register_identity(self, image)
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            with self._override_matrices():
                report = _report(v.scan_inputs(drop), drop, avcam_path=image,
                                 avcam_sha256=digest)
            entry = report["cubes"][0]
            self.assertEqual(entry["fit"]["status"], "unavailable")
            self.assertIn("--allow-live-matrices", entry["fit"]["reason"])
            matrix = entry["fit"]["matrix_source"]
            self.assertTrue(matrix["active"])
            self.assertEqual(matrix["replaced"], ["a0"])
            self.assertEqual(matrix["source"], "live-json-override")
            self.assertEqual(matrix["evidence"], v.STOCK_MATRIX_EVIDENCE)
            self.assertEqual(report["stock_tables"]["matrix_source"]["active"], True)
            self.assertEqual(entry["metrics"]["status"], "unavailable")

    def test_live_matrix_override_is_allowed_explicitly(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            image = _fake_avcam(drop / "fixture-av-cam.bin")
            digest = _register_identity(self, image)
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            with self._override_matrices():
                report = _report(v.scan_inputs(drop), drop, avcam_path=image,
                                 avcam_sha256=digest, allow_live_matrices=True)
            entry = report["cubes"][0]
            self.assertIn(entry["fit"]["status"], ("ok", "lint-fail"))
            self.assertTrue(entry["fit"]["matrix_source"]["active"])
            self.assertEqual(entry["fit"]["matrix_source"]["replaced"], ["a0"])

    def test_default_matrix_source_is_the_verified_image(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp)
            stock = self._stock(drop)
            self.assertEqual(stock.matrix_source["source"], "av-cam-stock-constants")
            self.assertFalse(stock.matrix_source["active"])
            self.assertEqual(stock.matrix_source["replaced"], [])
            self.assertIn("studio_core.py", stock.matrix_source["override_code"])


@unittest.skipIf(np is None, "numpy required for the official-LUT harness")
class TestWriteConfinement(WriteRootCase):
    """F5: no harness write path may resolve outside ``WRITE_ROOT``."""

    def test_drop_folder_outside_the_write_root_is_refused(self):
        outside = _outside_write_root("drop")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(v.run(drop=outside), 2)
        self.assertIn("outside the write root", stderr.getvalue())
        self.assertIn("nothing was written", stderr.getvalue())
        self.assertFalse(outside.exists())

    def test_init_target_outside_the_write_root_is_refused(self):
        outside = _outside_write_root("init")
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(v.main(["--init", "--drop", str(outside)]), 2)
        self.assertIn("refusing", stderr.getvalue())
        self.assertFalse(outside.exists())

    def test_report_directory_outside_the_write_root_is_refused(self):
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            outside = _outside_write_root("out")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(v.run(drop=drop, out_dir=outside), 2)
            self.assertIn("outside the write root", stderr.getvalue())
            self.assertFalse(outside.exists())
            self.assertFalse((drop / v.EXTRACTED_DIRNAME).exists())

    def test_explicit_json_path_outside_the_write_root_is_refused(self):
        """The ``--json`` branch itself must refuse, with its own label.

        ``out_dir`` is an in-root path on purpose: with a default ``out_dir``
        outside the patched root the refusal would fire at the ``--out-dir``
        branch instead and this test would pass without ever exercising the
        explicit report path.  The drop folder is populated so a dropped
        confinement check cannot hide behind the empty-drop exit ``2``.
        """
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            out = Path(tmp) / "reports"
            outside = _outside_write_root("json")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    v.run(drop=drop, out_dir=out, json_path=outside / "r.json"), 2)
            message = stderr.getvalue()
            self.assertIn("--json path", message)
            self.assertIn("outside the write root", message)
            self.assertFalse(outside.exists())
            # Refused before the first write: no report directory, no extraction.
            self.assertFalse(out.exists())
            self.assertFalse((drop / v.EXTRACTED_DIRNAME).exists())

    def test_explicit_markdown_path_outside_the_write_root_is_refused(self):
        """Twin of the ``--json`` branch: the ``--markdown`` label must refuse."""
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to BT.709")
            out = Path(tmp) / "reports"
            outside = _outside_write_root("markdown")
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(
                    v.run(drop=drop, out_dir=out, markdown_path=outside / "s.md"), 2)
            message = stderr.getvalue()
            self.assertIn("--markdown path", message)
            self.assertIn("outside the write root", message)
            self.assertFalse(outside.exists())
            self.assertFalse(out.exists())
            self.assertFalse((drop / v.EXTRACTED_DIRNAME).exists())

    def test_explicit_in_root_report_paths_are_written_exactly(self):
        """A confined ``--json``/``--markdown`` pair is written where asked."""
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to BT.709")
            out = Path(tmp) / "timestamped"
            report = Path(tmp) / "reports" / "nested" / "r.json"
            summary = Path(tmp) / "reports" / "nested" / "s.md"
            argv = ["--drop", str(drop), "--out-dir", str(out),
                    "--json", str(report), "--markdown", str(summary)]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(v.main(argv), 0)
            self.assertTrue(report.is_file())
            self.assertTrue(summary.is_file())
            loaded = json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(loaded["schema"], v.SCHEMA)
            self.assertIn("# Official Fujifilm LUT verification",
                          summary.read_text(encoding="utf-8"))
            # Explicit paths only: the timestamped defaults were never created.
            self.assertFalse(out.exists())

    def test_init_refuses_a_dangling_readme_symlink_pointing_outside(self):
        """A link is never written through, even when it dangles out of the root.

        ``README.md`` resolving to a nonexistent target fails the ``is_file()``
        guard, so the write is attempted and must be refused by
        ``write_text_confined`` instead of following the link.
        """
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            drop.mkdir()
            outside = _outside_write_root("readme-target")
            (drop / "README.md").symlink_to(outside)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(v.main(["--init", "--drop", str(drop)]), 2)
            message = stderr.getvalue()
            self.assertIn("refusing write path", message)
            self.assertIn("symlink", message)
            self.assertFalse(outside.exists())

    def test_init_refuses_a_dangling_readme_symlink_pointing_inside(self):
        """Even an in-root link target is refused: no write through any link."""
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            drop.mkdir()
            in_root = Path(tmp) / "elsewhere-readme.md"
            (drop / "README.md").symlink_to(in_root)
            stderr = io.StringIO()
            with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(v.main(["--init", "--drop", str(drop)]), 2)
            self.assertIn("refusing write path", stderr.getvalue())
            self.assertIn("symlink", stderr.getvalue())
            self.assertFalse(in_root.exists())

    def test_init_never_writes_through_a_readme_symlink_to_an_existing_file(self):
        """An existing README is kept: the guard never follows the link either."""
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            drop.mkdir()
            target = Path(tmp) / "existing-readme.md"
            target.write_text("sentinel", encoding="utf-8")
            (drop / "README.md").symlink_to(target)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(v.main(["--init", "--drop", str(drop)]), 0)
            self.assertEqual(target.read_text(encoding="utf-8"), "sentinel")

    def test_report_paths_that_are_symlinks_are_refused(self):
        """``write_reports`` refuses an in-root link instead of writing through it."""
        with self.tmpdir() as tmp:
            drop = Path(tmp) / "drop"
            _write_cube(drop / "ETERNA_F-Log2_to_BT709_33grid.cube",
                        gamma="F-Log2 to ETERNA", gamut="F-Gamut to ITU-R BT.709")
            report = _report(v.scan_inputs(drop), drop,
                             avcam_path=drop / "absent-av-cam.bin")
            target = Path(tmp) / "target.json"
            target.write_text("sentinel", encoding="utf-8")
            link = Path(tmp) / "report.json"
            link.symlink_to(target)
            summary = Path(tmp) / "summary.md"
            with self.assertRaises(v.WriteConfinementError):
                v.write_reports(report, json_path=link, markdown_path=summary)
            self.assertEqual(target.read_text(encoding="utf-8"), "sentinel")
            self.assertFalse(summary.exists())

    def test_build_report_refuses_an_extraction_root_outside_the_write_root(self):
        outside = _outside_write_root("extract-report")
        with self.assertRaises(v.WriteConfinementError):
            v.build_report([], drop=outside)
        self.assertFalse(outside.exists())

    def test_member_extraction_outside_the_write_root_is_refused(self):
        with self.tmpdir() as tmp:
            archive_path = Path(tmp) / "pack.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("nested/ok.cube", "x")
            outside = _outside_write_root("extract")
            with zipfile.ZipFile(archive_path) as archive:
                with self.assertRaises(v.WriteConfinementError):
                    v.extract_member(archive, "nested/ok.cube", outside / "extracted")
                # A traversal member is refused before the root is even resolved.
                with self.assertRaises(v.ExtractionPathError):
                    v.extract_member(archive, "../../escape.cube", outside / "extracted")
            self.assertFalse(outside.exists())


HARNESS_SOURCE = ROOT / "mods/film_sims/verify_official_luts.py"

# The only function allowed to make a raw write call.  ``extract_member``
# resolves its destination through ``_inside(dest_root, ...)`` after
# ``confine_write`` resolved ``dest_root`` itself, so both the directory and the
# ``open("wb")`` are confined by a resolved path (``verify_official_luts.py``
# ``_inside``/``extract_member``); it is the single documented exemption.
RAW_WRITE_EXEMPT = {"extract_member"}

WYSIWYG_WRITE_ATTRS = {"write_text", "write_bytes", "mkdir"}


def _write_call_sites(source: str) -> list[tuple[str, int, str]]:
    """``(function, lineno, what)`` for every raw write call in ``source``.

    Detected: ``<expr>.write_text(...)``, ``<expr>.write_bytes(...)``,
    ``<expr>.mkdir(...)``, and ``open(...)``/``<expr>.open(...)`` whose mode is
    a write mode (any of ``w``/``a``/``x``/``+``, or a missing mode is a read).
    Everything else - ``read_text``, ``read_bytes``, ``open("rb")`` - is a read
    and not reported.
    """
    tree = ast.parse(source)
    sites: list[tuple[str, int, str]] = []

    def mode_is_write(call: ast.Call, first_arg: int) -> bool | None:
        mode = call.args[first_arg] if len(call.args) > first_arg else None
        for keyword in call.keywords:
            if keyword.arg == "mode":
                mode = keyword.value
        if mode is None:
            return None  # default mode is "r"
        if isinstance(mode, ast.Constant) and isinstance(mode.value, str):
            return any(flag in mode.value for flag in ("w", "a", "x", "+"))
        return True  # a computed mode cannot be proven read-only: treat as write

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            func = child.func
            if isinstance(func, ast.Attribute) and func.attr in WYSIWYG_WRITE_ATTRS:
                sites.append((node.name, child.lineno, f".{func.attr}(...)"))
            elif isinstance(func, ast.Attribute) and func.attr == "open":
                # ``handle.open(mode)``: the bound method takes the mode first.
                if mode_is_write(child, 0):
                    sites.append((node.name, child.lineno, ".open(mode=w...)"))
            elif isinstance(func, ast.Name) and func.id == "open":
                if mode_is_write(child, 1):
                    sites.append((node.name, child.lineno, "open(mode=w...)"))
    return sites


class TestRawWriteCallSites(unittest.TestCase):
    """Item 6: no raw write call outside a ``*_confined`` helper or the exemption.

    The confinement helpers are only a fix if every write actually goes through
    them, so this invariant is checked on the syntax tree instead of by reading
    the file: each ``write_text``/``write_bytes``/``mkdir``/write-mode ``open``
    must be lexically inside a ``*_confined`` helper, or be
    :data:`RAW_WRITE_EXEMPT` (``extract_member``, see the comment above).
    """

    def test_every_raw_write_call_site_is_confined_or_documented(self):
        source = HARNESS_SOURCE.read_text(encoding="utf-8")
        sites = _write_call_sites(source)
        # Guard the guard: a parser or naming change must not make this vacuous.
        self.assertGreaterEqual(len(sites), 4, sites)
        functions = {name for name, _, _ in sites}
        self.assertIn("mkdir_confined", functions)
        self.assertIn("write_text_confined", functions)
        self.assertIn("extract_member", functions)
        offenders = [
            f"{name}:{lineno} {what}" for name, lineno, what in sites
            if not name.endswith("_confined") and name not in RAW_WRITE_EXEMPT
        ]
        self.assertEqual(
            offenders, [],
            "raw write calls outside a *_confined helper (or the documented "
            f"extract_member exemption): {offenders}")

    def test_the_exemption_is_the_only_raw_open_and_is_inside_removed(self):
        """``extract_member`` writes below ``_inside``-resolved paths only."""
        source = HARNESS_SOURCE.read_text(encoding="utf-8")
        tree = ast.parse(source)
        exempt = [node for node in ast.walk(tree)
                  if isinstance(node, ast.FunctionDef) and node.name in RAW_WRITE_EXEMPT]
        self.assertEqual(len(exempt), 1)
        body = ast.get_source_segment(source, exempt[0]) or ""
        self.assertIn("_inside(", body)
        self.assertIn("confine_write(", body)
        self.assertIn('open("wb")', body)


if __name__ == "__main__":
    unittest.main()