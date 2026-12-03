"""M2 tests: the redlamp `RecipeChart` v2 five-gate look linter, its waivers and the pipeline.

The gate engine is `mods/film_sims/look_lint.py`, an independent implementation of the vendored
Redlamp algorithms (`packages/RedlampRecipes/Sources/Lint/{RecipeChart,RecipeLint}.swift` at
`dfcd8f54f2ab`).  The expected numbers below are hand-derived from those formulas, not read back
from the implementation: adding chroma `c` to a grey reads `c`; rotating a skin patch by `d`
degrees reads `d`; dropping one ramp pixel by `d` L reads `d`; `n` clipped rows out of the 336
sweep+skin+gradient rows read `n / 336`.

The model-render tests need numpy (the same optional dependency the M1 bridge tests use).
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONVERTER = ROOT / "apps/lut-converter"
for entry in (str(ROOT), str(CONVERTER)):
    if entry not in sys.path:
        sys.path.insert(0, entry)

try:
    import numpy as np
except ImportError:  # pragma: no cover - exercised by stdlib-only interpreters
    np = None

from mods.film_sims import look_lint as ll  # noqa: E402

PRESETS = ROOT / "mods/film_sims/presets"
SHIPPED = sorted(p for p in PRESETS.glob("*.bzlook"))
CLIP_ROWS = ll.GRADIENTS[1] - ll.SWEEP[0]


def _chart():
    return [tuple(px) for px in ll.chart()]


def _tint_greys(pixels, added, x=512):
    """Add `added` chroma to one grey-ramp pixel (OKLCh chroma, the gate's own unit)."""
    out = [tuple(px) for px in pixels]
    y = ll.RAMP[0] + (ll.RAMP[1] - ll.RAMP[0]) // 2
    lab = ll.srgb_to_oklab(out[y * ll.WIDTH + x])
    lightness, chroma, hue = ll.lch(lab)
    out[y * ll.WIDTH + x] = ll.oklab_to_srgb(ll.lch_to_lab((lightness, chroma + added, hue)))
    return out


def _rotate_skin(pixels, degrees, patch=3):
    out = [tuple(px) for px in pixels]
    y = ll.SKIN[0] + (ll.SKIN[1] - ll.SKIN[0]) // 2
    x = patch * ll.SKIN_PATCH_WIDTH + ll.SKIN_PATCH_WIDTH // 2
    lightness, chroma, hue = ll.lch(ll.srgb_to_oklab(out[y * ll.WIDTH + x]))
    out[y * ll.WIDTH + x] = ll.oklab_to_srgb(ll.lch_to_lab((lightness, chroma, (hue + degrees) % 360.0)))
    return out


def _dip_ramp(pixels, amount, x=800):
    out = [tuple(px) for px in pixels]
    y = ll.RAMP[0] + (ll.RAMP[1] - ll.RAMP[0]) // 2
    lightness, chroma, hue = ll.lch(ll.srgb_to_oklab(out[y * ll.WIDTH + x]))
    out[y * ll.WIDTH + x] = ll.oklab_to_srgb(ll.lch_to_lab((lightness - amount, chroma, hue)))
    return out


def _clip_rows(pixels, first, count):
    out = [tuple(px) for px in pixels]
    for y in range(first, first + count):
        for x in range(ll.WIDTH):
            out[y * ll.WIDTH + x] = (1.0, 1.0, 1.0)
    return out


def _posterize_gate_rows(pixels, steps=8):
    out = [tuple(px) for px in pixels]
    rows = [ll.RAMP[0] + (ll.RAMP[1] - ll.RAMP[0]) // 2]
    rows += list(range(ll.GRADIENTS[0] + 8, ll.GRADIENTS[1], 32))
    for y in rows:
        for x in range(ll.WIDTH):
            out[y * ll.WIDTH + x] = tuple(round(c * steps) / steps for c in out[y * ll.WIDTH + x])
    return out


def _gate(report, name):
    return next(result for result in report.results if result.gate == name)


class TestChartGeometry(unittest.TestCase):
    def test_rows_and_constants_match_recipe_chart_v2(self):
        self.assertEqual(ll.CHART_VERSION, 2)
        self.assertEqual((ll.WIDTH, ll.HEIGHT), (1024, 400))
        self.assertEqual((ll.RAMP[0], ll.SWEEP[0], ll.SKIN[0], ll.GRADIENTS[1]), (0, 64, 184, 400))
        self.assertEqual(len(ll.SKIN_TONES), 8)
        self.assertEqual(ll.SKIN_TONES[0], (0.86, 0.045, 62.0))
        self.assertEqual(len(_chart()), ll.WIDTH * ll.HEIGHT)

    def test_thresholds_are_the_recipe_lint_constants(self):
        expected = {
            "neutral-axis": (0.025, 0.05),
            "skin-hue": (10.0, 20.0),
            "monotonic-luminance": (0.004, 0.012),
            "banding": (2.5, 4.5),
            "clipping": (0.03, 0.1),
        }
        self.assertEqual({gate.name: (gate.warn, gate.fail) for gate in ll.GATES}, expected)

    def test_colour_transform_round_trips(self):
        for rgb in ((0.2, 0.5, 0.8), (0.5, 0.5, 0.5), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)):
            back = ll.oklab_to_srgb(ll.srgb_to_oklab(rgb))
            for a, b in zip(rgb, back):
                self.assertAlmostEqual(a, b, places=6)


class TestGates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chart = _chart()

    def test_identity_passes_every_gate(self):
        report = ll.lint(self.chart, self.chart)
        self.assertEqual(report.verdict, ll.PASS)
        for result in report.results:
            self.assertEqual((result.gate, result.status, result.value), (result.gate, ll.PASS, 0.0))

    def test_neutral_axis_pass_warn_fail_and_waiver(self):
        values = {}
        for added, expected in ((0.01, ll.PASS), (0.04, ll.WARN), (0.06, ll.FAIL)):
            report = ll.lint(self.chart, _tint_greys(self.chart, added))
            gate = _gate(report, "neutral-axis")
            values[added] = gate.value
            self.assertAlmostEqual(gate.value, added, places=5)
            self.assertEqual(gate.status, expected, added)
            self.assertIn("% grey", gate.detail)
        failing = ll.lint(self.chart, _tint_greys(self.chart, 0.06))
        self.assertEqual(failing.verdict, ll.FAIL)
        waived = ll.lint(self.chart, _tint_greys(self.chart, 0.06), ["neutral-axis"])
        self.assertEqual(_gate(waived, "neutral-axis").status, ll.WAIVED)
        self.assertEqual(waived.verdict, ll.PASS)
        self.assertEqual(waived.waived, ["neutral-axis"])

    def test_skin_hue_pass_warn_fail_and_waiver(self):
        for degrees, expected in ((5.0, ll.PASS), (12.0, ll.WARN), (25.0, ll.FAIL)):
            report = ll.lint(self.chart, _rotate_skin(self.chart, degrees))
            gate = _gate(report, "skin-hue")
            self.assertAlmostEqual(gate.value, degrees, places=4)
            self.assertEqual(gate.status, expected, degrees)
        waived = ll.lint(self.chart, _rotate_skin(self.chart, 25.0), ["skin-hue"])
        self.assertEqual(waived.verdict, ll.PASS)
        self.assertEqual(_gate(waived, "skin-hue").status, ll.WAIVED)

    def test_skin_hue_ignores_achromatic_patches(self):
        # A B&W look turns skin grey; the chroma guard (c > 0.02) skips the patch rather than
        # reading the hue of numerical noise.
        grey = [tuple(px) for px in self.chart]
        y = ll.SKIN[0] + (ll.SKIN[1] - ll.SKIN[0]) // 2
        for x in range(ll.WIDTH):
            lightness = ll.srgb_to_oklab(grey[y * ll.WIDTH + x])[0]
            grey[y * ll.WIDTH + x] = (lightness, lightness, lightness)
        self.assertEqual(ll.measure_skin_hue(self.chart, grey)[0], 0.0)

    def test_monotonic_luminance_pass_fail_and_waiver(self):
        report = ll.lint(self.chart, _dip_ramp(self.chart, 0.02))
        gate = _gate(report, "monotonic-luminance")
        self.assertGreater(gate.value, 0.012)
        self.assertLess(gate.value, 0.021)
        self.assertEqual(gate.status, ll.FAIL)
        self.assertIn("lightness falls by", gate.detail)
        self.assertEqual(report.verdict, ll.FAIL)
        waived = ll.lint(self.chart, _dip_ramp(self.chart, 0.02), ["monotonic-luminance"])
        self.assertEqual(_gate(waived, "monotonic-luminance").status, ll.WAIVED)
        self.assertNotEqual(waived.verdict, ll.FAIL)

    def test_banding_pass_and_fail(self):
        self.assertEqual(ll.measure_banding(self.chart, self.chart)[0], 0.0)
        report = ll.lint(self.chart, _posterize_gate_rows(self.chart))
        gate = _gate(report, "banding")
        # 8-step posterization makes 28 abrupt gain changes in one row band; the Rust twin pins
        # the same number (`look_lint.rs::banding_flags_a_posterized_ramp`).
        self.assertEqual(gate.value, 28.0)
        self.assertEqual(gate.status, ll.FAIL)
        waived = ll.lint(self.chart, _posterize_gate_rows(self.chart), ["banding"])
        self.assertEqual(waived.verdict, ll.PASS)

    def test_clipping_pass_warn_fail_and_waiver(self):
        pass_rows = ll.lint(self.chart, _clip_rows(self.chart, 100, 1))
        self.assertAlmostEqual(_gate(pass_rows, "clipping").value, 1 / CLIP_ROWS, places=12)
        self.assertEqual(_gate(pass_rows, "clipping").status, ll.PASS)
        warn_rows = ll.lint(self.chart, _clip_rows(self.chart, 100, 11))
        self.assertAlmostEqual(_gate(warn_rows, "clipping").value, 11 / CLIP_ROWS, places=12)
        self.assertEqual(_gate(warn_rows, "clipping").status, ll.WARN)
        fail_rows = ll.lint(self.chart, _clip_rows(self.chart, 100, 40))
        self.assertAlmostEqual(_gate(fail_rows, "clipping").value, 40 / CLIP_ROWS, places=12)
        self.assertEqual(fail_rows.verdict, ll.FAIL)
        waived = ll.lint(self.chart, _clip_rows(self.chart, 100, 40), ["clipping"])
        self.assertEqual(waived.verdict, ll.PASS)

    def test_lint_rejects_mis_sized_renders(self):
        with self.assertRaises(ValueError):
            ll.lint(self.chart[:-1], self.chart)


FIXTURE = ROOT / "mods/film_sims/fixtures/look_lint_gates.json"


def _apply_mutation(pixels, mutation):
    """Apply one declarative fixture mutation to this host's own chart."""
    out = [tuple(px) for px in pixels]
    if "tint_greys_chroma" in mutation:
        out = _tint_greys(out, mutation["tint_greys_chroma"])
    if "rotate_skin_degrees" in mutation:
        out = _rotate_skin(out, mutation["rotate_skin_degrees"])
    if "dip_ramp_lightness" in mutation:
        out = _dip_ramp(out, mutation["dip_ramp_lightness"])
    if "posterize_steps" in mutation:
        out = _posterize_gate_rows(out, mutation["posterize_steps"])
    if "clip_rows" in mutation:
        rows = mutation["clip_rows"]
        out = _clip_rows(out, rows["first"], rows["count"])
    return out


class TestSharedGateFixture(unittest.TestCase):
    """The Rust and Python linters read one synthetic fixture; the numbers must agree."""

    @classmethod
    def setUpClass(cls):
        cls.chart = _chart()
        cls.fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_schema_is_the_shared_contract(self):
        self.assertEqual(self.fixture["schema"], "bionz-look-gate-fixture/1")
        self.assertEqual(self.fixture["chart_version"], ll.CHART_VERSION)
        self.assertEqual(self.fixture["chart"], {"width": ll.WIDTH, "height": ll.HEIGHT})
        self.assertEqual(len(self.fixture["cases"]), 22)

    def test_every_case_reads_the_expected_metric_and_status(self):
        for case in self.fixture["cases"]:
            with self.subTest(case=case["name"]):
                render = _apply_mutation(self.chart, case.get("mutation", {}))
                value, _ = ll.MEASUREMENTS[case["gate"]](self.chart, render)
                self.assertAlmostEqual(value, case["expected_value"], delta=case["tolerance"])
                waivers = ll.parse_waivers(case.get("waivers", ()))
                status = ll.status_for(ll.GATE_BY_NAME[case["gate"]], value, waivers)
                self.assertEqual(status, case["expected_status"])


class TestWaiverModel(unittest.TestCase):
    def test_parse_accepts_known_gates_and_deduplicates(self):
        self.assertEqual(ll.parse_waivers(["neutral-axis"]), ("neutral-axis",))
        self.assertEqual(ll.parse_waivers(["skin-hue", "skin-hue"]), ("skin-hue",))
        self.assertEqual(ll.parse_waivers([]), ())
        self.assertEqual(ll.parse_waivers(None), ())

    def test_unknown_names_fail_closed(self):
        for name in ("neutral_axis", "sharpness", "Neutral-Axis"):
            with self.subTest(name=name):
                with self.assertRaises(ValueError):
                    ll.parse_waivers([name])

    def test_meta_reader_requires_a_list_of_names(self):
        self.assertEqual(ll.parse_waivers_from_meta({}), ())
        self.assertEqual(
            ll.parse_waivers_from_meta({"lint_waivers": ["neutral-axis", "skin-hue"]}),
            ("neutral-axis", "skin-hue"),
        )
        with self.assertRaises(ValueError):
            ll.parse_waivers_from_meta({"lint_waivers": "neutral-axis"})
        with self.assertRaises(ValueError):
            ll.parse_waivers_from_meta({"lint_waivers": ["unknown"]})

    def test_waiver_beats_fail_and_unknown_waives_nothing_by_default(self):
        base = _chart()
        failing = _tint_greys(base, 0.06)
        self.assertEqual(ll.lint(base, failing).verdict, ll.FAIL)
        self.assertEqual(ll.lint(base, failing, ["skin-hue"]).verdict, ll.FAIL)
        self.assertEqual(ll.lint(base, failing, ["neutral-axis"]).verdict, ll.PASS)

    def test_report_serializes_the_verdict_and_waivers(self):
        report = ll.lint(_chart(), _tint_greys(_chart(), 0.06), ["neutral-axis"])
        payload = report.as_dict()
        self.assertEqual(payload["chart_version"], 2)
        self.assertEqual(payload["verdict"], ll.PASS)
        self.assertEqual(payload["waivers"], ["neutral-axis"])
        gates = {row["gate"]: row for row in payload["results"]}
        self.assertEqual(gates["neutral-axis"]["status"], "waived")
        self.assertEqual((gates["neutral-axis"]["warn"], gates["neutral-axis"]["fail"]), (0.025, 0.05))
        self.assertIsInstance(gates["neutral-axis"]["value"], float)


class TestContainers(unittest.TestCase):
    @unittest.skipUnless(SHIPPED, "no shipped presets")
    def test_every_shipped_preset_has_real_stock_photo_and_movie_tables(self):
        self.assertGreaterEqual(len(SHIPPED), 13)
        for path in SHIPPED:
            with self.subTest(preset=path.stem):
                container = ll.read_container(path)
                self.assertTrue(container.name)
                self.assertEqual(container.targets("photo"), ["a6100", "a6400"])
                self.assertEqual(container.targets("movie"), ["a6100", "a6400"])
                for header in container.tables.values():
                    self.assertFalse(header.synthetic_stock, f"{path.stem} {header.target}")
                    self.assertEqual(header.avcam_sha256, container.tables[("a6400", "photo")].avcam_sha256)
                for target in container.targets("movie"):
                    self.assertEqual(
                        container.tables[(target, "movie")].ec_exponents, (3, 3, 4, 4, 3, 3, 3, 4, 3)
                    )

    def test_acros_carries_bw_waivers_in_its_container(self):
        container = ll.read_container(PRESETS / "acros.bzlook")
        self.assertEqual(container.waivers, ("neutral-axis", "skin-hue"))
        self.assertIn("monochrome", container.recipe)
        # Every colour look keeps every gate enforced.
        colour = ll.read_container(PRESETS / "velvia.bzlook")
        self.assertEqual(colour.waivers, ())

    def test_header_parser_rejects_a_non_bzlk_blob(self):
        with self.assertRaises(ValueError):
            ll.compiled_header(b"NOPE" + b"\0" * 64)


@unittest.skipIf(np is None, "numpy required for the model renders")
class TestModelLint(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from lut_profiles.a6400 import a6400_profile

        cls.profile = a6400_profile

    def test_identity_render_passes_in_both_domains(self):
        for domain in ("photo", "movie"):
            report = ll.lint_preset(ll.identity_preset(self.profile), self.profile, domain=domain)
            self.assertEqual(report.verdict, ll.PASS, domain)

    def test_movie_domain_routes_through_the_record31_table(self):
        from mods.film_sims import lut_bridge as lb

        preset_rng = np.linspace(0.0, 1.0, 96) ** 1.1 * 4095
        np.testing.assert_allclose(
            ll.movie_gamma_table(preset_rng.astype(np.uint16), self.profile),
            np.asarray(lb.apply_movie_gamma(preset_rng.astype(np.uint16))) >> 6,
        )
        # The Movie render of a look is not its Photo render: the domains differ.
        preset, _ = ll.preset_for_recipe(ll.read_container(PRESETS / "eterna.bzlook").recipe, self.profile, size=65)
        photo = ll.lint_preset(preset, self.profile, domain="photo")
        movie = ll.lint_preset(preset, self.profile, domain="movie")
        self.assertNotAlmostEqual(
            _gate(photo, "skin-hue").value, _gate(movie, "skin-hue").value, places=1
        )
        # Identical gate thresholds: no movie-specific divergence exists to cite.
        self.assertEqual(
            [ll.GATE_BY_NAME[g.gate].warn for g in photo.results],
            [ll.GATE_BY_NAME[g.gate].warn for g in movie.results],
        )
        self.assertEqual(
            [ll.GATE_BY_NAME[g.gate].fail for g in photo.results],
            [ll.GATE_BY_NAME[g.gate].fail for g in movie.results],
        )

    def test_acros_waivers_are_honoured_in_the_model_render(self):
        container = ll.read_container(PRESETS / "acros.bzlook")
        preset, _ = ll.preset_for_recipe(container.recipe, self.profile, size=65)
        waived = ll.lint_preset(preset, self.profile, container.waivers)
        self.assertEqual(_gate(waived, "neutral-axis").status, ll.WAIVED)
        self.assertEqual(_gate(waived, "skin-hue").status, ll.WAIVED)
        self.assertNotEqual(waived.verdict, ll.FAIL)
        enforced = ll.lint_preset(preset, self.profile, ())
        self.assertNotIn(ll.WAIVED, [g.status for g in enforced.results])

    def test_shipped_presets_have_no_unwaived_failures_in_either_domain(self):
        for path in SHIPPED:
            container = ll.read_container(path)
            with self.subTest(preset=path.stem):
                preset, _ = ll.preset_for_recipe(container.recipe, self.profile, size=65)
                for domain in ("photo", "movie"):
                    report = ll.lint_preset(preset, self.profile, container.waivers, domain=domain)
                    self.assertNotEqual(
                        report.verdict,
                        ll.FAIL,
                        (path.stem, domain, [(g.gate, g.value, g.status) for g in report.results]),
                    )

    def test_sepia_recipe_waivers_are_load_bearing(self):
        from dataclasses import asdict

        from mods.film_sims.film_recipes_3d import RECIPES_3D

        recipe = asdict(RECIPES_3D["Sepia"])
        preset, _ = ll.preset_for_recipe(recipe, self.profile, size=65)
        enforced = ll.lint_preset(preset, self.profile, ())
        # A sepia look tints the grey ramp and swings skin hue by design, so the two gates are
        # exactly the ones the container waives.
        self.assertIn(_gate(enforced, "neutral-axis").status, (ll.WARN, ll.FAIL))
        self.assertIn(_gate(enforced, "skin-hue").status, (ll.WARN, ll.FAIL))
        waived = ll.lint_preset(preset, self.profile, ("neutral-axis", "skin-hue"))
        self.assertEqual(_gate(waived, "neutral-axis").status, ll.WAIVED)
        self.assertEqual(_gate(waived, "skin-hue").status, ll.WAIVED)
        self.assertNotEqual(waived.verdict, ll.FAIL)

    def test_container_pipeline_reports_stock_and_verdict(self):
        row = ll.lint_container(PRESETS / "acros.bzlook", self.profile)
        self.assertEqual(row["name"], "Acros")
        self.assertEqual(row["domain"], "photo")
        self.assertEqual(row["waivers"], ["neutral-axis", "skin-hue"])
        self.assertEqual(row["targets"], ["a6100", "a6400"])
        self.assertEqual(len(set(row["stock"].values())), 1)
        self.assertNotEqual(row["lint"]["verdict"], ll.FAIL)
        movie = ll.lint_container(PRESETS / "acros.bzlook", self.profile, domain="movie")
        self.assertEqual(movie["domain"], "movie")
        self.assertNotEqual(movie["lint"]["verdict"], ll.FAIL)


@unittest.skipIf(np is None, "numpy required for the conversion glue")
class TestBridgeGlue(unittest.TestCase):
    """M2 gates the M1 `aces_fuji` conversion: an unwaived fail closes, warn is disclosed."""

    @classmethod
    def setUpClass(cls):
        from lut_core import aces_fuji as af
        from mods.film_sims import lut_bridge as lb

        cls.af, cls.lb = af, lb
        cls.stock = {
            "ec_stock": [((38 + i * 9) << 6) for i in range(96)],
            "fc_stock": [min(1023, 9 + i * 11) for i in range(96)],
            "a0_stock": [1241, -205, -12, 62, 1116, -154, 30, -251, 1245],
            "a1_stock": [0] * 9,
            "b2_stock": [0] * 9,
        }

    def _cube(self, scale=(1.0, 1.0, 1.0)):
        from lut_core.cube import Cube

        # 33^3 matches a published Fujifilm .cube; a coarse cube aliases the log
        # curves inside the fit and reads residual chroma on the neutral axis.
        n = 33
        axis = np.linspace(0.0, 1.0, n)
        grid = np.stack(np.meshgrid(axis, axis, axis, indexing="ij"), -1)
        table = np.clip(grid * np.asarray(scale, dtype=np.float64), 0.0, 1.0)
        return Cube(n, np.zeros(3), np.ones(3), table, title="glue")

    def _source(self):
        return self.af.FUJI_SPACES["flog2-rec2020"]

    def test_unwaived_failure_refuses_the_conversion(self):
        from mods.film_sims.look_lint import LookLintError

        with self.assertRaises(LookLintError) as caught:
            self.lb.convert_fuji_look(
                self._cube((0.0, 0.0, 0.0)), self.stock, source=self._source()
            )
        self.assertIsInstance(caught.exception, ValueError)
        self.assertIn("unwaived", str(caught.exception))

    def test_waived_failure_proceeds_with_disclosure(self):
        fitted = self.lb.convert_fuji_look(
            self._cube((0.0, 0.0, 0.0)), self.stock, source=self._source(),
            waivers=("clipping",),
        )
        self.assertEqual(len(fitted.ec_sim), 96)
        self.assertEqual(fitted.report["fuji_bridge"]["source"], "flog2-rec2020")
        self.assertNotEqual(fitted.report["lint"]["verdict"], ll.FAIL)
        gates = {row["gate"]: row for row in fitted.report["lint"]["results"]}
        self.assertEqual(gates["clipping"]["status"], ll.WAIVED)

    def test_warning_proceeds_and_is_disclosed(self):
        fitted = self.lb.convert_fuji_look(
            self._cube((1.11, 1.0, 0.89)), self.stock, source=self._source()
        )
        self.assertEqual(fitted.report["lint"]["verdict"], ll.WARN)
        gates = {row["gate"]: row for row in fitted.report["lint"]["results"]}
        self.assertEqual(gates["neutral-axis"]["status"], ll.WARN)


def _load_export_golden():
    """Import `apps/lut-converter/tools/export_golden.py` as the production export module."""
    import importlib.util

    path = ROOT / "apps/lut-converter/tools/export_golden.py"
    spec = importlib.util.spec_from_file_location("export_golden", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipIf(np is None, "the production fit paths need numpy")
class TestProductionLintPaths(unittest.TestCase):
    """The shipped conversion paths are gated: a broken look cannot reach a preset or a header."""

    @classmethod
    def setUpClass(cls):
        cls.export_golden = _load_export_golden()
        cls.stock = {
            "ec_stock": [((38 + i * 9) << 6) for i in range(96)],
            "fc_stock": [min(1023, 9 + i * 11) for i in range(96)],
            "a0_stock": [1241, -205, -12, 62, 1116, -154, 30, -251, 1245],
            "a1_stock": [0] * 9,
            "b2_stock": [0] * 9,
        }

    def _break_recipe(self, name="Classic Chrome"):
        """Make one shipped recipe an all-black look, restoring it after the test."""
        import dataclasses

        from mods.film_sims.film_recipes_3d import RECIPES_3D

        original = RECIPES_3D[name]
        RECIPES_3D[name] = dataclasses.replace(
            original, white_ceiling=0.0, black_fade=0.0, saturation=0.0
        )
        self.addCleanup(RECIPES_3D.__setitem__, name, original)

    def test_export_golden_refuses_a_broken_look(self):
        from mods.film_sims.look_lint import LookLintError

        self._break_recipe()
        with self.assertRaises(LookLintError) as caught:
            self.export_golden.lint_all_looks()
        self.assertIn("clipping", str(caught.exception))

    def test_export_golden_warn_look_proceeds_and_is_disclosed(self):
        report = self.export_golden.lint_shipped_look("Acros", "movie")
        self.assertEqual(report["verdict"], ll.WARN)
        gates = {row["gate"]: row for row in report["results"]}
        self.assertEqual(gates["banding"]["status"], ll.WARN)
        self.assertGreater(gates["banding"]["value"], ll.GATE_BY_NAME["banding"].warn)

    def _run_export_golden_cli(self, out: Path) -> str:
        """Run `main()` as `--golden-only` with OUT/PRESET_DIR redirected; always restores them."""
        import contextlib
        import io

        module = self.export_golden
        original_out, original_preset_dir = module.OUT, module.PRESET_DIR
        original_argv = sys.argv
        module.OUT = out
        module.PRESET_DIR = out.parent / "presets"
        sys.argv = ["export_golden.py", "--golden-only"]
        buffer = io.StringIO()
        try:
            with contextlib.redirect_stdout(buffer):
                module.main()
        finally:
            module.OUT = original_out
            module.PRESET_DIR = original_preset_dir
            sys.argv = original_argv
        return buffer.getvalue()

    def _temp_out(self, label: str) -> Path:
        """A not-yet-created output dir under a tempdir; the command must create it itself."""
        import shutil
        import tempfile

        tmp = Path(tempfile.mkdtemp(prefix=f"golden-cli-{label}-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        return tmp / "out"

    def test_export_golden_cli_golden_only_refuses_a_broken_look_before_any_write(self):
        """`--golden-only` lints all 24 look/domain reports before OUT.mkdir can create anything."""
        out = self._temp_out("broken")
        self._break_recipe()
        with self.assertRaises(ll.LookLintError) as caught:
            self._run_export_golden_cli(out)
        self.assertIn("clipping", str(caught.exception))
        self.assertFalse(out.exists(), "the gate must refuse before OUT.mkdir")
        self.assertFalse(out.parent.joinpath("presets").exists())

    def test_export_golden_cli_golden_only_writes_after_disclosing_the_warn(self):
        """`--golden-only` proceeds past a warn-verdict look and writes the recipe fixtures."""
        out = self._temp_out("healthy")
        stdout = self._run_export_golden_cli(out)
        self.assertIn("lint Classic Neg movie: warn", stdout)
        self.assertIn("presets untouched", stdout)
        self.assertEqual(
            sorted(p.name for p in out.iterdir()),
            sorted([
                "arri_rec709_fit.json",
                "arri_wide_fit.json",
                "decompose_tiny.json",
                "profile.json",
                "recipe_fits.json",
                "recipes.json",
                "stages.json",
                "stock.json",
                "tiny_probe.json",
            ]),
        )
        self.assertEqual(
            json.loads((out / "recipes.json").read_text())["Classic Chrome"]["fields"]["name"],
            "Classic Chrome",
        )
        self.assertFalse(
            out.parent.joinpath("presets").exists(), "`--golden-only` must not write presets"
        )

    def test_studio_core_refuses_a_broken_look(self):
        from mods.film_sims import studio_core as sc
        from mods.film_sims.look_lint import LookLintError

        self._break_recipe()
        with self.assertRaises(LookLintError):
            sc.resolve_isp_tables(sc.FilmSimParams(name="Classic Chrome"), self.stock, pipeline="full")

    def test_studio_core_warn_look_proceeds_and_is_disclosed(self):
        import dataclasses
        from mods.film_sims import studio_core as sc
        from mods.film_sims.film_recipes_3d import RECIPES_3D

        original = RECIPES_3D["Classic Chrome"]
        # Pin a deterministic warn-level recipe variant for this test so it stays decoupled from recipe tuning.
        RECIPES_3D["Classic Chrome"] = dataclasses.replace(original, warmth=0.14)
        self.addCleanup(RECIPES_3D.__setitem__, "Classic Chrome", original)

        tables = sc.resolve_isp_tables(
            sc.FilmSimParams(name="Classic Chrome"), self.stock, pipeline="full"
        )
        ec_sim, fc_sim, a0_sim, a1_sim, b2_sim, lut_bytes, report = tables
        self.assertEqual(len(ec_sim), 96)
        self.assertEqual(len(fc_sim), 96)
        self.assertEqual(len(a0_sim), 9)
        self.assertIsNotNone(report["lint"])
        self.assertEqual(report["lint"]["verdict"], ll.WARN)
        gates = {row["gate"]: row for row in report["lint"]["results"]}
        self.assertEqual(gates["neutral-axis"]["status"], ll.WARN)


def _ensure_cli():
    """Build `bionz-cli` (no GPU feature) once; skip when cargo is unavailable."""
    import os
    import shutil
    import subprocess

    studio = ROOT / "apps/isp-studio"
    exe = studio / "target/debug" / ("bionz-cli.exe" if os.name == "nt" else "bionz-cli")
    tool = shutil.which("cargo") or shutil.which("cargo.exe")
    if tool is None:
        return exe if exe.is_file() else None
    tmp = studio / "target/test-tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "TMP": str(tmp), "TEMP": str(tmp), "TMPDIR": str(tmp)}
    built = subprocess.run(
        [tool, "build", "--quiet", "-p", "bionz-cli", "--no-default-features"],
        cwd=studio, capture_output=True, text=True, timeout=3600, env=env,
    )
    if built.returncode != 0:
        raise unittest.SkipTest(f"cargo build -p bionz-cli failed: {built.stderr.strip()[-2000:]}")
    return exe if exe.is_file() else None


class TestCliLintOnly(unittest.TestCase):
    """`bionz-cli preset-eval --lint-only`: the pack -> lint -> verdict pipeline on real presets."""

    def setUp(self):
        self.cli = _ensure_cli()
        if self.cli is None:
            self.skipTest("bionz-cli is not built and cargo is unavailable")
        import tempfile

        self.tmp = Path(tempfile.mkdtemp(prefix="m2-look-lint-"))

    def test_shipped_presets_lint_clean_and_write_the_report(self):
        import json
        import subprocess

        out = self.tmp / "out"
        run = subprocess.run(
            [str(self.cli), "preset-eval", "--lint-only", "--presets", str(PRESETS), "--output", str(out)],
            capture_output=True, text=True, timeout=1800,
        )
        self.assertEqual(run.returncode, 0, run.stderr[-2000:])
        report = json.loads((out / "preset-lint.json").read_text(encoding="utf-8"))
        self.assertEqual(report["schema"], "bionz-look-lint/1")
        self.assertEqual(report["chart_version"], 2)
        tables = report["tables"]
        self.assertEqual(len(tables), 52)
        self.assertTrue(all(row["source"] == "real-stock" for row in tables))
        self.assertTrue(all(row["verdict"] in ("pass", "warn") for row in tables))
        modes = {(row["preset"], row["mode"]) for row in tables}
        self.assertIn(("Acros", "photo"), modes)
        self.assertIn(("Acros", "movie"), modes)
        acros = [row for row in tables if row["preset"] == "Acros" and row["mode"] == "photo"]
        self.assertTrue(all(sorted(row["waivers"]) == ["neutral-axis", "skin-hue"] for row in acros))

    def test_an_unwaived_failure_fails_the_run(self):
        import subprocess
        import zlib

        broken = self.tmp / "presets"
        broken.mkdir()
        data = (PRESETS / "velvia.bzlook").read_bytes()
        import io
        import zipfile

        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            entries = [(i.filename, i.date_time, i.compress_type, zf.read(i.filename)) for i in zf.infolist()]
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, date_time, compress, payload in entries:
                if name == "compiled/a6400.bin":
                    import struct

                    body = bytearray(payload[:-4])
                    offset = 76 + 384  # the FC curve
                    struct.pack_into("<96H", body, offset, *[min(1023, i * 1023 // 30) for i in range(96)])
                    payload = bytes(body) + struct.pack("<I", zlib.crc32(bytes(body)) & 0xFFFFFFFF)
                zf.writestr(zipfile.ZipInfo(name, date_time=date_time), payload, compress_type=compress)
        (broken / "velvia-broken.bzlook").write_bytes(out.getvalue())
        run = subprocess.run(
            [str(self.cli), "preset-eval", "--lint-only", "--presets", str(broken), "--output", str(self.tmp / "fail")],
            capture_output=True, text=True, timeout=1800,
        )
        self.assertEqual(run.returncode, 1, run.stdout[-2000:])
        self.assertIn("failed an unwaived look gate", run.stderr)


@unittest.skipIf(np is None, "numpy required for log-domain render")
class TestLogDomainLint(unittest.TestCase):
    def test_slog3_to_srgb_roundtrip_passes_log_lint_and_fails_photo_lint(self):
        from lut_core.color import source_to_lin709, srgb_oetf
        from lut_core.cube import Cube
        from lut_core.decompose import decompose
        from lut_profiles.a6400 import a6400_profile

        source = "S-Log3 / S-Gamut3.Cine"
        ax = np.linspace(0.0, 1.0, 17)
        u = np.stack(np.meshgrid(ax, ax, ax, indexing="ij"), -1).reshape(-1, 3)
        table = srgb_oetf(source_to_lin709(u, source)).reshape(17, 17, 17, 3)
        cube = Cube(17, np.zeros(3), np.ones(3), table, "S-Log3 identity")
        preset, _ = decompose(cube, a6400_profile, source=source, interpolation="trilinear")

        log_report = ll.check_log_look(preset, a6400_profile, source)
        self.assertIn(log_report.verdict, (ll.PASS, ll.WARN))
        photo_report = ll.lint_preset(preset, a6400_profile, domain="photo")
        self.assertEqual(photo_report.verdict, ll.FAIL)


if __name__ == "__main__":
    unittest.main()
