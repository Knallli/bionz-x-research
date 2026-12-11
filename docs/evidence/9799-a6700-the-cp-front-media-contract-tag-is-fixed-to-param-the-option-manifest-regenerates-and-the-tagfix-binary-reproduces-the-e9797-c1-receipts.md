# E9799 — the cp-front-media contract tag is fixed to [param], the option manifest regenerates, and the tag-fix binary reproduces the e9797-c1 receipts

- Date: 2026-12-11
- Round: E9799 (tooling/manifest round; one bounded cold consistency run; no camera)
- Frontier: no row change (resolves the deferred manifest item of the E9797/E9789 notes)
- Labels: [O] observed, [I] inference, [A] assumption, [U] unknown
- Inputs: the emulators checkout (`AlphaPrism-dev/emulators`, `emulators/qemu-a6700/`),
  `options_manifest.py`, `build_qemu.sh` (private tree `fm-e9789`, frozen id
  `tagfix-e9799`), run `e9799-c1` (WSL `~/a6700-runs`), prior records E9789 and E9797.

## 1. The defect and the fix

The option-manifest generator `options_manifest.py` allows only the group tags
`model`, `stand-in`, `diagnostic`, `param`, `harness` as the first token of a
property description. The `cp-front-media` description (introduced by `1aadf24`/E9789
without regenerating `a6700_options.json`) started with `[contract]` — an invalid tag —
so the generator aborted with `unknown group tag(s) ['contract']` and the committed
manifest lagged the source since E9789; the E9797 `cp-vph-line-frame` model could not
enter it (DEV_FRICTION 2026-12-11 E9797 entry).

Fix (this round, the dedicated round E9797 deferred to):

- Tag scan of all three description sources ([O]): `sony-a6700.c` 105 tags,
  `sony-a6700-cp.c` 61 tags, `a6700-layout.h` 1 tag; the only invalid tag is
  `cp-front-media` -> `contract`. The generator's group for a non-boolean value of a
  model or stand-in is `[param]`; `cp-front-media` is a `uint32` fire-time parameter,
  so the description tag was changed `[contract]` -> `[param]` in
  `hw/arm/sony-a6700-cp.c` (string only; no code, no struct, no layout change).
- `options_manifest.py` then regenerates `a6700_options.json` ([O]): sony-a6700 106
  options {model 26, stand-in 54, diagnostic 13, param 10, harness 3}, sony-a6700-cp
  62 options {model 28, stand-in 6, diagnostic 7, param 18, harness 3};
  `cp-front-media` -> `param`, and `cp-vph-line-frame` -> `model` enters the manifest
  as planned in E9797. `options_manifest.py --check` passes.
- Focused tests ([O]): emulators tree `unittest discover -s emulators/qemu-a6700/tests`
  73 tests OK (3 skipped); research-side `cp-front-media` is uint32 and therefore out
  of the bool classification of `tests/test_a6700_default_on.py`; `cp-vph-line-frame`
  was already classified default-on there in E9797.

## 2. The frozen rebuild

`build_qemu.sh /home/simon/qemu-a6700-build/q11.1.4/qemu-11.1.4
/home/simon/qemu-a6700-build/fm-e9789` with `A6700_BIN_ID=tagfix-e9799`
([O], `~/a6700-runs/e9799-build.log`):

- Binary: `~/qemu-a6700-build/bins/tagfix-e9799-4066c806/qemu-system-aarch64`,
  SHA-256 `4066c8063e026dd709ec558e01d35f2de146d2ec4e1345e4ee80e11d260a13f8`;
  `tree.json`: emulators `d28b5af26ef94a665fd0a4bbe4634d6dd16f2b28-dirty` (the tag
  edit on top of the E9797 commit), tree `fm-e9789/qemu-11.1.4`.
- Strings check ([O], emulators AGENTS.md s2): `cp-front-media` present, the
  description reads `[param] E9789` (no `[contract]` remains), `cp-vph-line-frame`
  present.
- The pre-copy tree state was verified byte-identical to the emulators checkout for
  `hw/arm/sony-a6700.c` and `hw/arm/a6700-layout.h`; the only diff was the tag edit
  in `hw/arm/sony-a6700-cp.c` ([O], `cmp`).
- Layout check: the known drift warnings fire (blob count 58 -> 59, `cp-vph-line-frame`
  new/not inert for rungs saved before E9797 — the E9797 note; description-only, the
  snapshot layout is unchanged). `machine-identity.json` recorded per pinned rung.

## 3. The consistency run e9799-c1

Recipe core = `e9797_run.sh` (E9797) with the QBIN swapped to the frozen tag-fix
binary (`notes/e9799/scripts/e9799_c1_run.sh`): `--preset e9772-head`, `--cp-backup
ms-lg`, `--sd-card e9783-ilce6700-sd.raw` (passes `cp-front-media=16000`),
`--epoch 34800`, `--cold` (the CP-init VPH_LINE enable and the 16000 ms front-media
fire precede every pinned rung; the new binary also has no compatible rung).

Receipt ([O], `~/a6700-runs/e9799-c1`):

- Verdict: reached, exit 0, event epoch 34800, `pass: 0 of 12 checks failed`;
  245.2 s wall for 34800 epochs (7.04 ms/epoch).
- Option check: CP `['cp-vph-pnl-frame=on', 'cp-camv-sync=on', 'cp-mtg-ref-tick=on',
  'cp-front-media=16000']`, AP `['sd-slot=on', 'sd-card-detect=on']`.
- Front-media contract (E9789) fires: slot 6 armed (pending `0x16B21B0`=1, route-B
  guard `0x16B21B3`=1, event state `0x16B21BD`=1) and media fields `{02 00 02 00}`
  at `0x10BA3C0` — same line as e9797-c1.
- `cp-vph-line-frame` (E9797): 29 stderr log lines, **byte-identical to the e9797-c1
  lines modulo the ns timestamps** ([O], diff): frame 1 VFC_EN 0x28d / VFC3 MAIN_L
  0x1 / channels 0x20 / status 0x60; frame 8 status 0x64; frame 100 MAIN_L 0x64;
  frame 1000 MAIN_L 0x3e8; frame 2000 MAIN_L 0x7d0; frame period exactly
  16 683 333 ns (100->1000 and 1000->2000 deltas) = 59.94 Hz.

## 4. Disposition

- The manifest is regenerated and consistent with the source; `cp-front-media`
  (param) and `cp-vph-line-frame` (model) are in it. The E9797 deferral is closed.
- The tag-fix binary reproduces the E9797/E9789 receipts with identical run
  behaviour — the description-tag change is behaviour-inert ([O] within this window;
  [I] in general, since only a QOM description string changed).
- Rungs saved before E9797 keep loading through their existing rebind story (the
  E9797 drift note); no rung was invalidated by this round.

## 5. Reproduction

```
# tag scan + regeneration (emulators checkout)
python3 options_manifest.py && python3 options_manifest.py --check
# frozen build (WSL)
A6700_BIN_ID=tagfix-e9799 sh build_qemu.sh \
  /home/simon/qemu-a6700-build/q11.1.4/qemu-11.1.4 /home/simon/qemu-a6700-build/fm-e9789
# consistency run (WSL)
sh notes/e9799/scripts/e9799_c1_run.sh
# receipt comparison
sh notes/e9799/scripts/e9799_diff.sh
```

No camera; no USB; Ghidra not used this round.