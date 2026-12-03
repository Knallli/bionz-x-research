# E9282 — M2 close-out: five `RecipeChart` v2 look gates, `lint_waivers`, the shared cross-host fixture and the `lut_bridge` conversion glue

- **ID:** E9282
- **Date:** 2026-11-30
- **Claim:**
  1. **The five Redlamp gates are one contract with three transcriptions.** The vendored
     `pdcgomes/redlamp` sources at `dfcd8f54f2ab` (`MPL-2.0`, under
     `artifacts/external/fuji-color-repos/redlamp`) define `RecipeChart` v2 and the five
     `RecipeLint.Check` cases. The Swift `(warn, fail)` pairs (`RecipeLint.swift:29-37`), the Rust
     `Gate::thresholds` (`bionz-preset/src/look_lint.rs`) and the Python `GATES`
     (`mods/film_sims/look_lint.py`) are identical:

     | gate | Swift `Check.thresholds` | Rust `Gate::thresholds` | Python `GATES` |
     | --- | --- | --- | --- |
     | `neutral-axis` | `(0.025, 0.05)` | `(0.025, 0.05)` | `(0.025, 0.05)` |
     | `skin-hue` | `(10, 20)` | `(10.0, 20.0)` | `(10.0, 20.0)` |
     | `monotonic-luminance` | `(0.004, 0.012)` | `(0.004, 0.012)` | `(0.004, 0.012)` |
     | `banding` | `(2.5, 4.5)` | `(2.5, 4.5)` | `(2.5, 4.5)` |
     | `clipping` | `(0.03, 0.1)` | `(0.03, 0.1)` | `(0.03, 0.1)` |

     Each host renders the same synthetic 1024×400 chart (grey ramp, hue/chroma sweep, eight skin
     patches, two gradients — `mods/film_sims/look_lint.py:20-21`; the geometry both hosts pin is
     `mods/film_sims/fixtures/look_lint_gates.json:4`) through its own chain — Rust through
     `integer_pipeline` at `gamma_max`, Python through `lut_core`'s continuous model — and each
     measurement follows the Swift line it cites.
  2. **Waivers are data with a default-deny rule.** `look.toml` may carry
     `lint_waivers = ["neutral-axis", "skin-hue"]`; a listed gate reports `waived` instead of
     `fail`, every other gate stays enforced, and an unknown name is refused rather than ignored
     (`unknown lint waiver`), so a typo can neither waive nothing nor everything. Acros ships the
     two B&W waivers; `export_golden.py` writes them for `monochrome` and `sepia` recipes. The
     Sepia test is load-bearing: with no waivers the recipe's neutral axis and skin hue are at
     warn/fail, and with the two names they are `waived` and the verdict is not `fail`.
  3. **`preset-eval --lint-only` gates the 52 real-stock Photo/Movie tables.** The CLI lints every
     `.bzlook` without an ARW, writes `preset-lint.json` (`schema: bionz-look-lint/1`,
     `chart_version: 2`, per table: container, target, mode, `real-stock` provenance, waivers,
     every gate's value, thresholds and status) and exits 1 on an unwaived failure.
     `--no-lint` skips the pass on the ARW path. The result is **52 tables over 13 presets:
     50 pass, 2 warn, 0 fail** (`artifacts/tests/m2-glue/cli-lint-only.log:53` for the 52/13
     tally, `cli-table-summary.txt:2` for the split); both warnings are `ETERNA` Movie `skin-hue`
     at 10.0027 (`cli-table-summary.txt:5-6`; warn threshold 10, fail 20). Eight gate rows are
     `waived` (`cli-table-summary.txt:13`; the four Acros tables are the four rows carrying the two
     B&W waivers in `cli-lint-only.log:1-4`). Maximum readings per gate: `neutral-axis` 5.6e-09,
     `skin-hue` 10.0027, `monotonic-luminance` 0.0, `banding` 2.0, `clipping` 0.0
     (`cli-table-summary.txt:8-12`).
  4. **The 13-vs-12 preset failure is pre-existing, not M2.** `tests/test_look_lab_smod_v2.py:400`
     asserts exactly 12 shipped `.bzlook` presets and the tree ships 13
     (`presets-after_remediation2.sha256:1-13` lists the 13 files):
     `mods/film_sims/presets/nostalgic-neg.bzlook` was added by `b8a44f68` (M0), which updated the
     Rust bundled-preset counts but not that assertion (nor
     `test_look_lab_live_smod_v2.py:293/375`). The clean-`HEAD` control from the first M2 round — a
     detached worktree at `4140858f` (`artifacts/tests/m2-look-lint/README.md:73-74,92`) — fails the
     same assertion: `AssertionError: 13 != 12 : expected the twelve shipped presets`
     (`artifacts/tests/m2-look-lint/m2-baseline-modules.log:360`; that log's tracebacks run from the
     worktree path `/private/tmp/m2-baseline`, e.g. `:334`, and the summary sentence "the failure
     reproduces on the clean `HEAD` worktree: `13 != 12`" is in `README.md:81`, not in the log
     itself). This round does not touch either file; the pre-existing failure is left for the
     M4/M0 owners.
  5. **One shared fixture now holds the cross-host known answers.** `mods/film_sims/fixtures/`
     `look_lint_gates.json` (`schema: bionz-look-gate-fixture/1`, 22 cases — `:15` opens the case
     list, and the exact-count guards are `diff-glue-remediation.patch:13` (Rust) and `:328`
     (Python)) is read by the Rust
     `look_lint::tests::shared_gate_fixture_matches_the_python_twin` test and by
     `tests/test_look_lint_gates.py::TestSharedGateFixture`. Each case names one gate, one
     declarative mutation of the chart, the expected metric, the expected status and a tolerance.
     The mutation set is `tint_greys_chroma`, `rotate_skin_degrees`, `dip_ramp_lightness`,
     `posterize_steps` and `clip_rows`, covering pass/warn/fail/waived tiers. Expected values are
     derived from the mutation, not read back from a renderer: a tint reads the added chroma, a
     rotation reads its degrees, `n` clipped rows read `n / 336` (`look_lint_gates.json:70-78`: the
     one-row, eleven-row and forty-row cases expect 0.0029762, 0.0327381 and 0.1190476), the 8-step
     posterization reads its 28 abrupt changes (`look_lint_gates.json:66-68`), and a ramp dip reads
     `dip − ΔL(799→800)` (= 0.02 → 0.0192235; the ramp's own step 0.00077645 L and the derivation
     note are `look_lint_gates.json:11-12`, the expectations `:60-61`). Real-preset equality is
     deliberately **not** asserted:
     the two renderers (integer chain vs continuous model) intentionally differ, so a real-preset
     equality test would be a false contract.
  6. **`lut_bridge` now refuses an unwaived lint failure before returning tables.** The glue is
     `mods/film_sims/look_lint.py::check_look` (raise `LookLintError(ValueError)` on `fail`,
     return the report on pass/warn) plus `mods/film_sims/lut_bridge.py::convert_fuji_look`, which
     runs the M1 `lut_core.aces_fuji` conversion and threads `lint_waivers`/`lint_domain` into the
     same `_fit_cube_python` preset that is packed. The bridge therefore lints exactly the look it
     converts, never a second fit; no gate logic is duplicated in the bridge. `warn` proceeds and
     is recorded in `report["lint"]`; the direct API default (`lint_waivers=None`) preserves every
     earlier caller, while `convert_fuji_look` defaults to an empty waiver list, i.e. fail closed.
     The two production recipe paths are gated as well: `export_golden.lint_all_looks()` runs
     before any golden or preset is written, in both the default and `--golden-only` modes, and
     `studio_core.resolve_isp_tables` gates the recipe it emits; both go through
     `look_lint.lint_recipe` (65³ intermediate, `look_lint.waivers_for_recipe`), so an unwaived
     failure raises `LookLintError`. The 65³ choice is receipted in
     `artifacts/tests/m2-glue/banding-33_remediation.log:3-4`: Classic Chrome photo reads
     `banding=11` (refused) at 33³ (`:3`) and `banding=4.0` (`warn`) at 65³ (`:4`).
- **Status:** **PASS (host-only).** All five gates, the waiver model, the CLI, the shared fixture
  and the conversion glue are implemented and verified. No camera, USB, `/dev/mem`, QEMU or
  physical SD card was used. Findings MED Q1 is taken; LOW-2…LOW-5 are recorded as future folds
  (below), not silently absorbed. The glue round's strike-1 and strike-2 findings are remediated in
  code (review chain below); review pass 3 returned changes-required on record-fold items only, so
  pass 4 (this round) is that record fold and review pass 4 is the confirmation gate.
- **Firmware / configuration:** none. This is a host-side linter and bridge change; the shipped
  presets' stock provenance is still the hash-identified `av-cam.bin` recorded in their BZLK
  headers (`real-stock`, 52/52 tables; `cli-table-summary.txt:3`).
- **Source / receipts:**
  - New: `mods/film_sims/fixtures/look_lint_gates.json` (shared fixture).
  - Changed: `apps/isp-studio/crates/bionz-preset/src/look_lint.rs` (fixture test),
    `tests/test_look_lint_gates.py` (fixture test + three glue tests),
    `mods/film_sims/look_lint.py` (`LookLintError`, `check_look`),
    `mods/film_sims/lut_bridge.py` (lint parameters + `convert_fuji_look`),
    `docs/BIONZ_LOOK_LAB.md` (shared-fixture and glue paragraph).
  - Record plumbing (required by the repository guards for a new evidence record):
    `docs/map/sources/imaging-pipeline.toml` (`records` gains `E9282`), the regenerated
    `docs/map/imaging-pipeline.md` and `docs/map/index.json`, `tools/research/a6400_status_data.py`
    (`STATUS_SNAPSHOT.latest`), and the regenerated `docs/images/research-status.svg` plus the
    `README.md` evidence row and cache buster.
  - Round receipts under `artifacts/tests/m2-glue/`: `python-look-lint.log` (32 tests, OK,
    `:35-37`), `m1-fuji-bridge.log` (18 tests, OK, `:35-37`), `cargo-test-workspace.log`
    (131 passed over its nine non-empty suites, `:89,104,112,141,157,174,220,234,243`),
    `cli-lint-only.log` (`:53`: 52 tables over 13 presets, 0 unwaived failures, rc 0) and
    `cli-out/preset-lint.json`, `cli-table-summary.txt` (verdict split, max readings and waived row
    count, `:2,8-13`), `ci-check.log` (PASS 6/6, `:19`), `knowledge-map-check.log` (rc 0),
    `knowledge-map-build.log`, `status-write.log`, `status-check.log`, `status-tests.log`
    (29 tests, OK, `:2-4`), `diff.patch` (round diff), `cargo-build-cli.log`.
  - Strike-2 receipts (`artifacts/tests/m2-glue/`; mostly suffixed `_remediation2`, but
    `banding-33_remediation.log` is named as written and this round's `README-remediation2.md` is
    edited in place): `banding-33_remediation.log` (`:3-4`: 33³ Classic Chrome photo `banding=11`,
    refused by `look_lint.lint_recipe`; 65³ `banding=4.0`, `warn`),
    `python-look-lint_remediation2.log` (`:43-45`: 38 tests, OK),
    `m1-fuji-bridge_remediation2.log` (`:35-37`: 18 tests, OK),
    `cargo-test-workspace_remediation2.log` (`:91,106,114,143,159,176,222,236,245`; `rc=0` at
    `:301`), `ci-check_remediation2.log` (`:19`: PASS 6/6),
    `export-golden-default_remediation2.log` (`:8`: 24 reports, 18 pass, 6 warn, 0 fail; `:12`:
    real `OUT` untouched), `knowledge-map-check_remediation2.log` (rc 0), the
    `presets-*_remediation2.sha256` and `golden-*_remediation2.sha256` pairs (both list the same 13
    presets at `:1-13` and the same 9 golden files at `:1-9` before and after, so the digests
    `ab5d3acc…`/`4558c790…` are unchanged), `diff-glue-remediation2.patch` and
    `README-remediation2.md`.
  - Earlier M2 receipts retained under `artifacts/tests/m2-look-lint/` (README, gate table,
    broken-table control, clean-HEAD baseline).
- **Method / implementation:**
  1. **Fixture.** `mods/film_sims/fixtures/` sits beside the two implementations and the presets,
     which both hosts already resolve from the repository root: Rust uses
     `env!("CARGO_MANIFEST_DIR")/../../../../mods/film_sims/...` (the same idiom as its
     `presets_dir()`), Python uses `ROOT/mods/film_sims/...`. Each case is data only; the mutation
     helpers in the two tests are short (no gate logic) and the fixture also pins
     `chart_version` and the 1024×400 geometry so a chart edit cannot pass silently.
  2. **Gate engine.** The Rust test module keeps the chart, measurement and status functions
     public; the fixture test calls `measure_*`/`status_for` directly and compares to the JSON with
     the per-case tolerance. The Python test does the same through `MEASUREMENTS`,
     `status_for` and `parse_waivers`. No expected number is produced by either implementation.
  3. **Glue.** `check_look(preset, profile, waivers, domain)` calls `lint_preset` and raises
     `LookLintError` when the verdict is `fail`, listing the failing gates and values. The bridge's
     `_fit_cube_python` computes that report from the preset it is about to pack (including the
     `bionz_isp` fast path when installed), adds `report["lint"]`, and `convert_fuji_look` is the
     fail-closed entry point over `fit_fuji_cube_to_isp`. The bridge's own diff is
     `artifacts/tests/m2-glue/diff.patch:558-680` (argument threading, the conditional `check_look`
     call, the report key and the wrapper); the gate logic and error type live in `look_lint.py`.
  4. **Focused glue tests** build a 33³ synthetic Fujifilm cube (a real `.cube` size; a 5³ cube
     aliases the log curves inside the fit and reads residual chroma on the neutral axis; the
     rationale and `n = 33` are `tests/test_look_lint_gates.py:435-437`): an
     all-black look fails `clipping` and is refused; the same look with
     `waivers=("clipping",)` proceeds and reports `waived`; a mild warm gain (1.09/1.0/0.91;
     `tests/test_look_lint_gates.py:469`)
     reports `warn` on `neutral-axis` and proceeds with `report["lint"]["verdict"] == "warn"`.
- **Review chain:**
  - Pre-gather: `ses_dd0347ad0ffeu9RAv22Q342scv`.
  - Reviewer: `ses_dd032a4a6ffec5q6kAk4hsuCPW`, verdict **pass**, five non-blocking findings:
    - **MED Q1 — shared gate fixture before the glue dispatch.** Taken by this round: the JSON
      fixture is the drift guard, and the glue tests exercise the refusal boundary.
    - **LOW-2 — Sepia pin (future fold).** The Sepia test asserts the two gates are
      `warn`/`fail` rather than pinning their exact values; fold by pinning the numbers.
    - **LOW-3 — round-trip waiver assertion (future fold).** The container test asserts the
      enforced render has no `waived` status but does not assert the same gates come back as
      `waived`; fold by asserting the round trip.
    - **LOW-4 — waiver count (future fold).** The checkpoint README says "four waived gate
      results" where the receipt has eight gate rows across four Acros tables
      (`cli-table-summary.txt:13`); fold by stating tables and rows separately.
    - **LOW-5 — README qualification (future fold).** The look-lint paragraph should qualify
      that cross-host agreement is asserted through the shared fixture (real-preset renders
      intentionally differ); this round adds the fixture/glue paragraph but leaves the broader
      qualification to the fold.
- **Observations (this round):**

  | Command | Result |
  | --- | --- |
  | `venv/bin/python -m unittest tests.test_look_lint_gates -v` | 38 tests, OK (`python-look-lint_remediation2.log:43-45`); 32 first round (`python-look-lint.log:35-37`) + 4 production-path + 2 `--golden-only` CLI (`tests/test_look_lint_gates.py:514,522,559,569,597,605`) |
  | `venv/bin/python -m unittest tests.test_lut_fuji_bridge_m1 -v` | 18 tests, OK (`m1-fuji-bridge_remediation2.log:35-37`; M1 suite unchanged) |
  | `cargo test --workspace` | 131 passed, 0 failed — suite sum `31+9+2+23+10+11+40+2+3=131` (`cargo-test-workspace_remediation2.log:91,106,114,143,159,176,222,236,245`; the log's ten further suites are empty and report `0 passed`; `rc=0` at `:301`) |
  | `bionz-cli preset-eval --lint-only --presets mods/film_sims/presets` | rc 0, 52 tables over 13 presets, 0 unwaived failures (`cli-lint-only.log:53`) |
  | `venv/bin/python -m tools.research.ci_check --summary` | PASS 6/6 (`ci-check_remediation2.log:19`) |
  | `venv/bin/python -m unittest tests.test_research_status_sync tests.test_research_status_dashboard` | 29 tests, OK (`status-tests.log:2-4`) |
  | `venv/bin/python -m tools.research.knowledge_map check` | `knowledge map OK`, rc 0 (`knowledge-map-check_remediation2.log:1`) |

  Fixture agreement is by construction in this round: both hosts read the same 22 cases
  (`diff-glue-remediation.patch:13,328`) and the Rust test reported `ok` at the first attempt with
  the Python-derived tolerances, including the 28-abrupt posterization
  (`look_lint_gates.json:66-68`) and the 1/336, 11/336, 40/336 clipping fractions
  (`look_lint_gates.json:70-78`).
- **Boundaries / unknowns:**
  - The fixture guards the *gate measurements* on synthetic renders, not the two production
    renderers. `preset-eval` (integer chain, shipped tables) and `lut_bridge` (continuous model,
    65³ recipe rebuild) still read different numbers on real looks by design; a claim that they
    agree on a real preset would need a separately specified renderer, which is out of scope.
  - The lint is opted in at every production recipe fit: `export_golden.lint_all_looks()` gates all
    shipped Photo/Movie recipes at 65³ before any golden or preset is written in both the default
    and `--golden-only` modes (the 33³/65³ `banding` pair is receipted in
    `artifacts/tests/m2-glue/banding-33_remediation.log:3-4`), and
    `studio_core.resolve_isp_tables` gates the recipe it emits (a caller-supplied cube is gated on
    the fitted preset). `warn` proceeds and stays in `report["lint"]`; the direct
    `fit_cube_to_isp` default (`lint_waivers=None`) still skips, so a new caller must opt in.
  - A `warn` is disclosed in `report["lint"]` (and on the `export_golden` console); no CLI surface
    consumes the bridge report yet.
  - The 13-vs-12 preset test failure belongs to `nostalgic-neg.bzlook` (M0) and is not fixed here.
  - No QEMU, camera, USB, `/dev/mem` or SD was used, so nothing in this record is a device or
    deployment-safety claim.

- **Glue round review chain:**
  - Reviewer `ses_dd015d5d3ffe1a9qys6n2H7zlk`, strike 1, verdict **changes-required**: production
    fits bypassed the lint (only tests called `convert_fuji_look`); the fixture holds 22 cases
    (`diff-glue-remediation.patch:13,328`) while this record, `BIONZ_LOOK_LAB.md` and the
    then-current status snapshot claimed 21 (`diff-glue-remediation.patch:104,114,149` show the
    removed 21-case lines), and
    neither host's `>= 20` assertion (`diff-glue-remediation.patch:12,327`) could catch it; the Rust
    fixture test asserted `chart_version`
    but not the 1024×400 chart geometry. (README carried no case count; verification of the
    reviewer's README line found only the unrelated Unicorn `21/21` in `README.md:22`.)
  - Reviewer `ses_dcff83f3effe0fRdrtF14JSRrr`, strike 2, verdict **changes-required**: `--golden-only` bypassed the lint before writing recipe-derived fixtures, and the 33^3 `banding=11` claim was unreceipted. Oracle `ses_dcff5a114ffem1yf5hhAtnnf51` answered **'Plan assumption broken: no'**, diagnosing an entry-point-versus-write-path altitude error. Pass-3 remediation `b2795553` hoists `lint_all_looks()` unconditionally before `OUT.mkdir`, leaves `LookLintError` uncaught, adds the two tempdir CLI tests, and receipts the 33^3/65^3 values in `banding-33_remediation.log:3-4`.
  - Remediation (pass 3, `b2795553`; receipt `README-remediation2.md`): `export_golden.py` runs
    `lint_all_looks()` before any write in both the default and `--golden-only` modes, and
    `studio_core.resolve_isp_tables` gates every recipe look (all through
    `look_lint.check_look`/`LookLintError`, no duplicated gate logic); both hosts assert exactly 22
    cases (`diff-glue-remediation.patch:13,328`); the Rust fixture test pins
    `chart.width`/`chart.height`; six production-path fail/warn tests cover both paths
    (`tests/test_look_lint_gates.py:514,522,559,569,597,605`), including two `--golden-only`
    CLI-level tests in `tests/test_look_lint_gates.py::TestProductionLintPaths` that pin the refusal
    before `OUT.mkdir` and the Classic Chrome warn disclosure. An attempted full `export_golden.py`
    run lints 24 look/domain reports (18 pass, 6 warn, 0 fail;
    `export-golden-default_remediation2.log:8`) and then stops at the pre-existing missing
    hash-verified `av-cam.bin` inputs without changing any preset or golden fixture (real `OUT`
    untouched, `export-golden-default_remediation2.log:12`).
  - Review pass 3 confirmed the code clean and returned changes-required on record-fold items only.
    Pass 4 (this round) is the record fold — `README-remediation2.md` plus
    `diff-glue-remediation3.patch` — and review pass 4 is the confirmation gate.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
