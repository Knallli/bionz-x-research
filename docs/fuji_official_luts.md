# Official Fujifilm LUT verification harness

Offline harness that measures the **user-downloaded official Fujifilm LUT
packs** against our three Fujifilm log code paths and the BIONZ X M1/M2 color
pipeline. It never downloads anything, never writes inside the source archives,
and never commits a LUT.

- Harness: [mods/film_sims/verify_official_luts.py](../mods/film_sims/verify_official_luts.py)
- Tests: [tests/test_verify_official_luts.py](../tests/test_verify_official_luts.py)

## Provenance and license

| Item | Rule |
| :--- | :--- |
| Source | <https://fujifilm-x.com/global/support/download/lut/> (Fujifilm download portal, terms accepted by the user) |
| License | **Personal, noncommercial use only.** Fujifilm retains all rights. |
| Storage | Gitignored `artifacts/external/fujifilm-official-luts/` (decision D-013) |
| Handling | Never committed, never redistributed, never modified; ZIPs are opened read-only and copies go to `<drop>/extracted/` |

The packs are **measurement ground truth only**. Nothing in this repository
ships or re-hosts them.

## Which packs to download (2-3)

1. **Primary** - GFX ETERNA 55 or GFX100 II. Carries ETERNA and the current film
   simulations in F-Log2 / F-Log2 C form.
2. **Cross-check** - one X-series pack (X-H2S, X-T5 or X-M5) so the same
   simulations are measured from a second body generation.
3. **Only if F-Log (first generation) LUTs are missing** - an X-T4 or X-T3 pack.

## Selection rules (recorded, never silent)

Every `.cube` member is either kept or skipped **with a reason string** in the
report; the full member list is written out even when nothing is kept.

Markers are matched against the member **basename** only (casefolded), never the
parent directory path, so a pack that files its cubes under `65Grid/` cannot turn
a `33grid` file into a `65grid` one. The ladder is evaluated top to bottom and
the first match wins:

| # | Decision | Reason | Rule (basename only) |
| ---: | :--- | :--- | :--- |
| 1 | skip | `path-traversal` | member path is absolute or holds a `..` component |
| 2 | skip | `directory-entry` | ZIP directory entry (name ends with `/`) |
| 3 | skip | `non-cube-member` | basename does not end in `.cube` |
| 4 | skip | `17grid` | 17^3 grid: too coarse for accuracy measurement |
| 5 | skip | `hlg` | HLG variant: not a BT.709 display transform |
| 6 | skip | `wdr` | WDR variant: not a BT.709 display transform |
| 7 | skip | `no-grid-marker` | basename carries no `33grid`/`65grid` marker |
| 8 | skip | `no-709-marker` | basename carries no BT.709 marker (`709`) **and** no known simulation token |
| 9 | keep | `simulation-look` | no BT.709 marker, but the basename names a Fujifilm simulation look (`SIMULATION_TOKENS`) |
| 10 | keep | `33grid-bt709` / `65grid-bt709` | basename carries a grid marker and a BT.709 marker |

A basename that names both grids (`..._65grid_and_33grid_...`) is kept as
`65grid-bt709`; the `65grid` marker is tested first. Steps 4-6 are tested before
the grid markers, so `..._to_HLG_33grid.cube` is an `hlg` skip even inside a
`65grid/` directory, and step 8 always precedes step 9, so a 33^3 BT.709
passthrough whose name also carries a simulation token (`..._to_ETERNA_BT.709_...`)
keeps its `33grid-bt709` reason.

### Simulation-look rescue (decision D-015)

The packs name their **simulation looks** without a BT.709 marker
(`FLog2_to_ETERNA_33grid_V.1.00.cube`) and reserve `-709` for the log
passthroughs, so a BT.709-only ladder skipped exactly the members the preset
cross-check needs. Step 9 keeps them with reason `simulation-look`.

The token list is **enumerated from the packs, never guessed**: every
`no-709-marker` member of the five user-downloaded packs reduces to one of these
ten names (`artifacts/tests/fuji-cp2/inventory.txt`), and the module constant
`SIMULATION_TOKENS` carries that enumeration plus the receipt line numbers:

| Token | Official member names it matches |
| :--- | :--- |
| `classic-chrome` | `..._to_CLASSIC-CHROME_...` |
| `classic-neg` | `..._to_CLASSIC-Neg._...` |
| `eterna-bb` | `..._to_ETERNA-BB_...` |
| `reala-ace` | `..._to_REALA-ACE_...` |
| `eterna` | `..._to_ETERNA_...` |
| `pro-neg` | `..._to_PRO-Neg.Std_...` |
| `provia` | `..._to_PROVIA_...` |
| `velvia` | `..._to_Velvia_...` |
| `acros` | `..._to_ACROS_...` |
| `astia` | `..._to_ASTIA_...` |

Matching folds case and separators (`-`, `_`, space, `.`), so `CLASSIC-Neg.`,
`CLASSIC_NEG` and `ClassicNeg` are the same token, and it looks at the basename
only. Tokens are ordered most-specific-first, so `ETERNA-BB` is named `eterna-bb`
and not `eterna`. D-015's example list also mentions `NOSTALGIC-NEG`,
`MONOCHROME` and `SEPIA`, but **no pack ships one** (`body_coverage.md`), so
they are deliberately absent: the enumeration follows the receipt, not the
example. Adding a token is a one-line change plus its inventory citation.

The report records the outcome of both rules: `inputs.selection_counts` holds
the keep **and** skip count per reason, and `inputs.simulation_tokens` echoes the
enumeration the run used.

Selection is deliberately filename based: a 17^3 BT.709 build and a 33^3 one
carry identical headers, so the content cannot decide.

## Stages, each recorded independently

| Stage | What runs | Needs an asset |
| :--- | :--- | :--- |
| `classify` | `lut_core.aces_fuji.detect_fuji_space` on the `#FUJIFILM` / `#Gamma:` / `#Gamut:` header only; a missing or contradictory header is a recorded `FujiSpaceError`, never a guessed space | no |
| `bridge` | `lut_core.aces_fuji.bridge_cube` to S-Gamut3.Cine, `ev = 0.0`, no Kelvin map, with the full route/matrix evidence | no |
| `fit+lint` | `mods.film_sims.lut_bridge.convert_fuji_look` with `waivers=()`: ISP fit (`source="S-Log3 / S-Gamut3.Cine"`) plus the log-domain M2 five-gate look lint (`check_log_look`). An unwaived gate failure is recorded with its complete per-gate report | identity-verified `av-cam.bin` |
| `metrics` | `typical_mask(u, source)` scene-valid subset (`dE76`/`dE00` mean/p95/max), `colorchecker` (24 patches), `skin_tones` (45 patches + hue error), `neutral_chroma` on the grey ramp, plus full-grid `grid_de76`/`grid_de00`; reference = bridged cube, application = `simulate_8bit(apply_ycc(...))` | a fit whose status is exactly `ok` |

`metrics` runs only when the fit stage returned exactly `ok`; any other fit
status (`unavailable`, `lint-fail`, `error`) records `metrics` as `unavailable`
with the fit status and its reason, never a number. The fit additionally clears
`task.preset` on every failure path through one `_clear_fit(task, reason)` helper
(which also sets `metrics_allowed = False` and `metrics_reason`), including the
stock-table and live-matrix refusals that return before any conversion is
attempted, so there is no partially fitted look left for the metrics stage to
measure.

### Stage statuses

| Status | Meaning |
| :--- | :--- |
| `ok` | the stage ran and produced its output |
| `lint-fail` | the M2 gate refused this look: a finding, recorded with all five gates, never waived |
| `unavailable` | an input is missing or unverified (no stock tables, no bridge, declined live-matrix override), or the conversion refused this input (`ValueError`/`TypeError`/`KeyError`/`IndexError`/`OSError` inside the stage) |
| `error` | the stage ran and failed. `internal: true` marks an unexpected exception, i.e. a harness regression rather than an input problem |

`errors_summary` in the report counts every `error` (stage and member rows,
split into `internal` and input-driven). A run that records any error still
writes its report and exits `0` - the report is the receipt - and prints a
`WARNING: ... recorded harness error(s)` line on stderr naming the count.

## Preset parity: the gate and the metrics must measure the same look

`lut_bridge.fit_cube_to_isp` fits and lints a **Rust** preset when the
`bionz_isp` module is importable (`lut_bridge.py:163`, `_rust_preset`), while
this harness measures the **Python** `lut_core.decompose` preset. Those are two
different fits, so a gate pass would not describe the tables the delta E was
computed from.

The harness therefore records, per fit:

- `gate_preset_source`: `bionz_isp` when that module is importable, otherwise
  `lut_core.decompose`;
- `measured_preset_source`: always `lut_core.decompose`;
- `metrics_allowed`: `false` when the two differ, with `metrics_reason`;
- `matrix_source`: see the next section.

When `bionz_isp` is importable the fit still runs and is reported, but `metrics`
is `unavailable` with the parity reason. In the current repository virtualenv
`bionz_isp` is **not** importable (`./venv/bin/python -c "import bionz_isp"` →
`ModuleNotFoundError`), so gate and metrics use the same preset and metrics are
reported. `lut_bridge.py` is deliberately not modified in this checkpoint.

## Matrix provenance

`studio_core.load_stock_tables` overrides the A0/A1/B2 stock matrices with
`data["live"]` / `matrix_table` rows when the target's `live_json_path` exists
(`studio_core.py:388-392`), so a live JSON file can outvote the image the
harness just hash-verified. The report records `matrix_source` (source name,
`active`, the replaced tables, the live JSON path, and the exact override code
location). When an override is active the fit stage **fails closed** to
`unavailable` with that path and asks for `--allow-live-matrices`; passing that
flag explicitly fits against the overridden tables and keeps the override in the
report. The evidence for the pinned rows is `studio_core.py STOCK_A0/A1/B2
(E0505)`.

## Preset mapping and domain-matched comparison (`FUJI-CP-3`)

`map_presets` matches normalized names plus official aliases (`ETERNA-BB` → `eterna-bleach-bypass` / `Eterna Bleach Bypass`, `PRO-Neg.Std` kept distinct from `pro-negative` / `PRO Neg. Hi`).

## Dynamic scene-referred verification (Layers 1–3)

Every check and report section is explicitly tagged by provenance so model self-consistency is never confused with Fujifilm LUT ground truth or physical camera captures:

- **`lut-ground-truth` (`mods/film_sims/dynamic_eval.py`, `verify_official_luts.py --dynamic`):** Evaluates the **compiled `.bzlook` presets** (`compiled/a6400.bin` Photo `Standard` path via `STILL_STANDARD_FC` + relative A0/FC/`5×9×9` and `compiled/a6400_movie.bin` Movie `S-Log3` path) against the official 65³ Fujifilm LUTs across 4 linear-light probe banks:
  1. **Exposure sweep:** ColorChecker 24 + 5 skin tones + 18% grey across `-2..+3 EV`.
  2. **Highlight shoulder & chroma roll-off:** Neutral ramp `0.18..16×` + 6 saturated hues `1.1..15×`, split at **Sony Record-31 S-Log3 ceiling (`10-bit code 803`, `+4.94 EV` — PR #865)** vs **`SLog3Ext` knots `88..95` (`816..882`, `+5.94 EV`)**.
  3. **WB / illuminant & wide-gamut sweep:** `3200K / 5500K / 7500K` + tint shifts + out-of-Rec.709 `Rec.2020` / `F-Gamut C` patches.
  4. **Continuity ramps & hardware health:** `512`-step neutral ramp, `3×360°` OKLCh hue rings, `int8` rail counts, and full/legal `look_lint` verdicts, guarded by pinned per-profile regression budgets (`--check-budgets`).
- **`model-consistency` (`tests/test_dynamic_recipe_suite.py`):** Offline CI suite (zero proprietary LUTs) checking `DR100→DR200→DR400`, `Highlight -2..+4`, `Shadow -2..+4`, and `WB Shift R/B` monotonicity plus 12 extreme stacked Fuji X Weekly-style recipes through `decompose` + `look_lint`.
- **`real-camera-capture` (`mods/film_sims/raw_visual_eval.py`, `tests/test_raw_visual_eval.py`):** Layer 4A decodes real Sony `.ARW` files to lossless float32 linear sRGB (`bionz-cli render --gamma-path linear-srgb`), renders `Official 65³ F-Log2 LUT` vs `Sony BIONZ X ISP + .bzlook` (`bionz-cli render --mode photo`), and produces 3-panel contact sheets + `ΔE2000` heatmaps with regional highlight/midtone/shadow/chroma statistics. Layer 4B (`bionz-cli still-eval` / `still-fit-tone` / `preset-eval`) calibrates `bionz-core` stages against matched in-camera `.ARW` + `.JPG` pairs (`still-eval` now dispatches `av-cam.bin` EC/FC offsets fail-closed by SHA-256 and supports `--gamma-path standard-fc`, measuring `6.68 ΔE00` mean / `5.39` color-matched across 10 `ILCE-6400` `VII` pairs at `ev=0.0`).
- **Unicorn `0x63BA88B8` EC-evaluator verification (`tests/test_ec_evaluator_presets.py`):** Replays the stock Record-31 curve (`REC31 = 0x63E3C9D8`) and all 13 shipped `.bzlook` presets' compiled Photo (`compiled/a6400.bin`) and Movie (`compiled/a6400_movie.bin`) EC tables through Sony's ARM Thumb three-stage EC evaluator (`0x63BA88B8`) in Unicorn against `emulators/qemu-a6400/data/av-cam.bin`, verifying bounded (`0..1023`), monotone, non-degenerate response across `q = 0..1023` (`wide=0`).
- **Clean-room 3D sliders & polish (`mods/film_sims/film_recipes_3d.py`, `apps/isp-studio/crates/bionz-fit/src/lib.rs`, `apps/isp-studio/crates/bionz-app/src/main.rs`):** Added backwards-compatible (`default=0.0`) `shadow_desat`, `red_sat`, and `yellow_hue` sliders in Python, Rust `bionz-fit`, and the `bionz-app` UI, tightened `Classic Neg` and `Eterna Bleach Bypass` against the official 65³ `GFX ETERNA 55` `F-Log2` LUTs (with tightened `DYNAMIC_REGRESSION_BUDGETS`), and lowered `Nostalgic Neg` `neutral-axis` chroma to `pass/pass` (`0.0196 < 0.025`). A refinement sweep across the remaining 6 color looks (`Astia`, `Classic Chrome`, `ETERNA`, `Pro Negative`, `Reala Ace`, `Velvia`) showed `< 0.25 ΔE00` / `< 1.5°` gain, so their already-tight (`0.90–1.47 ΔE00`) recipes were kept unchanged. Universal multi-target `FilmSimulations.mod` (`a6400,a6400_8257`, 13 looks, `43,908 B`) + `mlv2` (`19/19` scenarios), `live_picker` (`39/39` incl. `TestKernelRoute`), and `film_post` (`9/9`) Unicorn suites all pass.

When an official `PROVIA` baseline cube is present in the drop folder, `compare_shipped_presets` computes a domain-matched comparison on `COLORCHECKER_SRGB`, `skin_tones`, and `gray_gradient`: each display-referred recipe in `RECIPES_3D` and its BIONZ X ISP-fitted preset (`decompose(..., source=None)`) are evaluated on the official `PROVIA` output (`Recipe(Official_PROVIA(S-Log3))`) and compared against `Official_Sim(S-Log3)` in CIELAB (`dE00`, `dE76`, `dL`, `dC`, worst patches), alongside `.bzlook` parity checks and `F-Log2` vs `F-Log2 C` / cross-body consistency tables. When no `PROVIA` baseline cube is present, `preset_comparison.status` stays `unavailable`.

## Stock tables: identity first, offsets second

`studio_core.load_stock_tables` skips its hash assertion when a path is passed
explicitly, so the harness verifies identity itself on every run:

1. Candidate order: `--avcam PATH`, else the `TargetProfile` paths, else the
   packaged `emulators/qemu-a6400/data/av-cam.bin`.
2. The image SHA-256 is computed and compared with the pinned identity
   (`TargetProfile` pin, or the packaged image's `manifest.json` entry, or
   `--avcam-sha256`). A mismatch, a missing expectation or an unknown digest
   refuses the image; nothing falls back silently.
3. The verified digest selects an evidence-pinned EC/FC offset profile. Offsets
   are not interchangeable between Sony CE Linux releases: the retail 8.2.5.7
   image (`90d515cf...`) stores the photo tables at PA `0x03E3E6CC` /
   `0x03E784F0` ([tools/research/emit_stock_rs_8257.py](../tools/research/emit_stock_rs_8257.py)),
   while the 8.2.6.0 captures use the `TargetProfile` addresses.
4. The **offset sanity gate** decides: both 96-entry curves must be in the
   10-bit code domain, monotone, idempotent under cumulative maximum and
   non-flat, and each stock matrix row must compose at Q10 unity. Any failure
   leaves `fit+lint` and `metrics` `unavailable`, with the exact numbers.
   Curves for the other known profiles are evaluated on the same bytes and
   recorded as non-applicable cross-checks, so the report shows what the wrong
   offsets would have produced.

`emulators/qemu-a6400/data/` is read-only: the harness only reads it.

## How to run

From the repository root, with the repository virtualenv
(`venv/bin/python`, which supplies NumPy; a bare system `python3` has no
scientific stack and fails at import):

```sh
python3 -m mods.film_sims.verify_official_luts --init
python3 -m mods.film_sims.verify_official_luts
python3 -m mods.film_sims.verify_official_luts --avcam emulators/qemu-a6400/data/av-cam.bin
```

Options: `--drop DIR`, `--out-dir DIR`, `--json PATH`, `--markdown PATH`,
`--target KEY`, `--avcam PATH`, `--avcam-sha256 HEX`, `--allow-live-matrices`.

Exit codes: `0` report written (per-file errors live inside it, and a recorded
`error` status still exits `0` while shouting on stderr), `2` the drop folder is
missing or holds no `.zip` / `.cube` input, **or** a requested write path
resolves outside `artifacts/` - nothing is written and no report is fabricated
in either case.

### Write confinement

Every write the harness performs - the drop folder, its README, `<drop>/extracted/`,
the report directory/JSON/Markdown paths and the `--init` target - must resolve
inside the module constant `WRITE_ROOT` (default `<repo>/artifacts`, which is
gitignored). Resolution follows symlinks, so a link pointing out of the root is
refused too. A refused path produces an honest `refusing ... outside the write
root ...` message on stderr, exit code `2`, and no files or directories.
`emulators/` is never written. Tests monkeypatch `WRITE_ROOT` to a temporary
directory, which is the same boundary rather than a bypass.

Writes go through two helpers instead of raw `Path.write_text` / `Path.mkdir`
calls:

- `mkdir_confined(path, label)` - `confine_write` first, then `mkdir` on the
  **returned resolved** path, so nothing is created before the check passes.
- `write_text_confined(path, text, label)` - `confine_write`, then the write to
  the resolved target, with one extra rule: **a path that is itself a symlink is
  refused**, even when the link resolves inside `WRITE_ROOT` (`refusing ... is a
  symlink`). Resolving first and writing second would let a retargetable link
  swap the checked and the written target, so no link is ever written through:
  a dangling or redirected `README.md` in the drop folder is refused rather than
  followed, while an existing README (link or not) is still kept untouched.

`extract_member` is the single documented exemption: it resolves its destination
with `_inside()` after `confine_write` resolved the extraction root, and both its
`mkdir` and its `open("wb")` use that resolved path. An AST invariant test
(`TestRawWriteCallSites`) parses the harness and fails if any
`write_text`/`write_bytes`/`mkdir`/write-mode `open` call site sits outside a
`*_confined` helper or that exemption.

Verification:

```sh
python3 -m unittest tests.test_verify_official_luts -v
```

## Output

- `artifacts/analysis/fuji-official-luts/report-<UTC>.json` - every stage, every
  member decision, `inputs.selection_counts` (keeps and skips per rule),
  `inputs.simulation_tokens`, the per-file provenance of every selected cube
  (source ZIP + its SHA-256, member path, extracted cube SHA-256, detected space,
  selection reason, 33/65 grid) in `cubes[].source`, `preset_mapping_matrix`,
  interpreter identity (`sys.executable`, Python, NumPy), `errors_summary`,
  `stock_tables.matrix_source` and the recorded git branch/HEAD.
- `artifacts/analysis/fuji-official-luts/summary-<UTC>.md` - the compact table,
  the per-file provenance table and the preset-mapping matrix.
- `<drop>/extracted/<zip-stem>/...` - read-only copies of the kept members.

## Boundaries

- No network access, no camera access, no writes outside `artifacts/`
  (`WRITE_ROOT`); a path outside it is refused with exit `2`.
- Official LUTs and everything derived from them stay local and gitignored.
- A LUT that fails an M2 gate is a finding: it is reported with its gate report,
  never waived, suppressed or rewritten.
- Missing stock tables are an explicit `unavailable` boundary, never a
  substituted or synthetic table.
- No metric is reported for a look whose fit stage did not return exactly `ok`,
  nor for a look whose gate and metrics presets differ (`bionz_isp` present),
  nor when the stock matrices came from a live JSON override without
  `--allow-live-matrices`.
- Stage `error` means the stage ran and failed; `internal: true` marks an
  unexpected exception and is a harness defect to fix, not an input limitation.
