# E9287 — M3 sub-gates: movie CC-row LutMode activation, camera B8 bake, and live Level/ConvSD/YCbCr dispatch capture

- **ID:** E9287
- **Date:** 2026-12-01
- **Claim:**
  1. **What selects the movie CC-row `LutMode` is decoded, not inferred.** `FUN_63ad4418`
     (the dispatcher's first callee) calls `FUN_63ad396c(mode, ctx)` with
     `mode = *(byte *)(*(param_1 + 4) + 3)`; that selector loads the CC tuning object from
     GOT slot `0x645a6d1c` (value `0x6442d768`, the profile's `color_mode_va`) and returns
     the row byte at `+0x150` (MOV/MON, split flag clear), `+0x152` (MOV/MON, split flag set),
     `+0x154`/`+0x156` (CAP) or `+0x158`/`+0x15c` (SA). `FUN_63ad4418` stores it to
     `cc_out + 4` at `0x63ad4aa8`. `FUN_63ad0fc8` then maps `LutMode & 0xf` to
     `RefAdr[0..2]` (`0x64490025` / `0x64490659` / `0x64490cf9`) into `cc_out + 0x64`,
     writes the LUT type to `cc_out + 0x68`, and derives `ConvSD` (`cc_out + 0x69`) from
     bit 4 of `LutMode`: `ConvSD = 1` only when `LutMode != 0xFF`, `(LutMode & 0x60) == 0`
     and bit 4 is set (`FUN_63ad08c8` uses `(r1 >> r0) & 1` at `0x63d8dcce`). Disassembly
     receipts: `analysis/fun_63ad396c.txt`, `analysis/fun_63ad4418_full.txt`,
     `analysis/fun_63ad0fc8.txt`, `analysis/fun_63ad0930_full.txt`.
  2. **The packaged QEMU boot runs the MOV/MON row already active with a real 3D table, not
     the S-Log3 bypass.** 51 stock probes record `mode = 1`, row `+0x150 = 0x02`,
     `cc_out+4 = 0x02`, `cc_out+0x64 = 0x64490cf9` (RefAdr[2]) and `cc_out+0x68 = 1`, one
     pack of 405 nodes (`run1/trace.jsonl`; `verification.json:89-92`). In an observer-free
     stock boot RefAdr[2] holds 679 nonzero bytes and its packed form equals the live SRAM
     bank byte for byte, SHA-256 `d0b9b04b…` (`verification.json:14-18`,
     `run9/refadr2_stock.bin`, `run9/bank_stock.bin`). This is the monitor/live-view row;
     E0612's 4K S-Log3 recording row (`LutMode = 0xFF`) is reproduced as a control write
     (claim 4), not by this guest state.
  3. **Activation through the kernel route is consumed exactly.** The activation build
     (`kmod-activate`, `--cc-row 0x00`) stages a deterministic 1215-byte 3-plane table into
     RefAdr[0] and writes `+0x150`/`+0x152 = 0x00` under `stop_machine` after identity checks.
     Post-patch dispatches record `cc_out+4 = 0x00`, `cc_out+0x64 = 0x64490025`,
     `cc_out+0x68 = 1` (49 of 82 dispatches plus one transition dispatch,
     `verification.json:143-148`), and the one pack
     equals the offline prediction from the image's 405-node permutation table
     (`0x63e69238`) and the staged pattern: SHA-256 `1ff51661…` (`verification.json:11-12,22-24`).
     The observer-free run produces the identical 1620 bytes (`run4/analysis.json:42-43`,
     `verification.json:23`). Module line: `FILMCC cc row=02/01 -> 00 refadr=64490025
     len=1215` (`run4/analysis.json:31`), row readback `00…/…00` (`:34`), staged head
     `00050a0f…` (`:35`).
  4. **The `0xFF` bypass control is inert.** The bypass build (`--cc-row 0xff`) writes the
     same staged table but `LutMode = 0xFF`: 37 of 61 post-patch dispatches record
     `cc_out+4 = 0xFF`, `cc_out+0x64 = 0` and `cc_out+0x68 = 0` plus one transition
     (`verification.json:198-203`), no pack runs, and the bank stays at the stock
     RefAdr[2] pack (`equals_stock_refadr2_pack: true`, `verification.json:32`), never the
     staged pattern (`:29-30`). Observer-free identical (`:31`).
  5. **ConvSD selects the BT.601↔709 Q14 conversion, and the value is captured.** The
     ConvSD build (`--cc-row 0x10`) records `cc_out+0x69 = 0x01` and `cc_out+0x68 = 1`
     on 49 of 83 dispatches plus one transition (`verification.json:285-290`), enters the full
     pack path once (`pathA` 1 hit), runs the
     Q14 conversion once per node (405 hits at `0x63ad0c56`, `pack` 405 at `0x63ad0d8e`,
     `verification.json:242-254`), and produces a different bank (SHA-256 `3aa296c1…`, 1115
     nonzero bytes) than the ConvSD=0 pack (`verification.json:37-39`). With `LutMode = 0x00`
     / `0x02` (`ConvSD = 0`) the conversion path is never entered (0 `pathA` hits) and the
     simple planar pack at `0x63ad0e66` runs instead. The coefficient set applied in the
     conversion is the E0505 BT.601↔709 matrix: `0x4000, 0xd17, 0x6eb, 0x3f45, -0x71e,
     -0x4b1, 0x3ef2` with the non-linearization tables `0x63ad049c`/`0x63ad0460`
     (`analysis/fun_63ad0930_full.txt`, instructions `0x63ad0cc4..0x63ad0d24`).
  6. **`Level` is captured per pack.** Every pack reads `Level = 8` from `*param_1 + 0x29`
     (`verification.json:64` run1, `:115` run2, `:256` run6). At Level 8 the scaling test at
     `0x63ad0bbc` (`[sp,#0x38] = Level-1`, `cmp #6; bhi`) takes the unscaled branch; the
     `(Level * delta) >> 3` branch for Level ≤ 7 was not exercised (boundary below).
  7. **The fail-closed guard still holds with the activation code compiled in.** The
     diagnostic build (`--diag-expect-word 0xb571 --cc-row 0x00`) refuses at the dispatcher
     precheck with `insmod_rc=22`, leaves the row `02/01`, RefAdr[0] and the dispatcher
     stock, and the module is absent (`run8/analysis.json`; `verification.json:306-317`).
  8. **The camera B8 base matrix is baked into the emitted movie path.** `bionz-cli pack
     --target a6400_8257 --mode movie` succeeds on a shipped preset whose Movie variant has
     `base_matrix = None` and emits `COLOR_B8_PA 0x0442e8f8`, `COLOR_B8_STOCK =
     {1181,-188,31,51,1024,-51,118,-356,1263}` and `COLOR_B8[0]` equal to the same matrix
     (`movie_payload_generated.h:7,26,29`), i.e. the E9246 live-captured B8. The host wiring
     (`bake_camera_b8` called from `pack_movie`) predates this round and was verified here,
     not reimplemented.
  9. **Offline suites stay green.** `test_mod_v2_unicorn.py` 38/38 (two new E9287 cases) with
     the fixed, baseline and activation modules (`logs/live_picker_unicorn_cp43fix.log:45-47`,
     `logs/live_picker_unicorn_base.log:45-47`, `logs/live_picker_unicorn_activate_final.log:45-47`).
     Superseded default run retained in receipts as `logs/live_picker_unicorn_default.log` (`FAILED` at `:100-102`).
     `cargo test -p bionz-cli` 9/9; `knowledge_map check` OK; `ci_check --summary` 6/6 PASS.
- **Status:** **SUB-GATES 1 AND 3 ACTIVATED/VERIFIED (QEMU MOV/MON row); SUB-GATE 2 VERIFIED
  (host emission).** The row byte that drives `LutMode` is identified and the kernel route
  makes the dispatcher consume exactly the selected `RefAdr` table, byte-for-byte against an
  offline model, with observer-free controls for each arm. The `Level`/`ConvSD` values the
  packer consumes are captured per pack and their branch selection is observed. Boundaries:
  the guest runs the MOV/MON monitor row (`LutMode = 0x02`), so the camera's 4K S-Log3
  recording row (`0xFF`, E0612) is represented by the module's control write, not by a
  reached PP8/PP9 recording state; the Level ≤ 7 scaling branch is not exercised; the B8
  color-mode block reads zero in this media boot (run10), so the constant rests on E9246's
  retained live capture; QEMU has no ISP/encoder color model, so pixel colorimetry is out of
  scope. No camera, USB or physical SD was used.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256
    `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`
    (`run4/analysis.json`, `verification.json:3`).
  - `qemu-system-arm` SHA-256 `3c9bff6e3e96e3c526b5c85398c40760e5ca17f6ff83d2efe669328fa2daa55b`,
    unchanged; no rebuild. TCG observer dylib `2246eedb…`; `sd_kmod.img` `8f3436af…`.
  - Guest recipe: the E0785 media driver (`artifacts/tests/qemu-cp29/filmpost_size_2c.py`),
    `norandmaps`, `loader=None`, stock `still-capture` media boot; `Linux 3.0.27_nl-rt106+
    #1 SMP PREEMPT RT`.
  - Modules (zig 0.17.1): baseline `b7408ade…` `9,324 B` (no `--cc-row`); activation
    `e46ce53d…` `17,748 B` (`--cc-row 0x00`); bypass `1f7b09be…` `17,808 B` (`0xff`);
    ConvSD `e46e8035…` `17,808 B` (`0x10`); refusal `db854f0a…` `17,748 B`
    (`--diag-expect-word 0xb571 --cc-row 0x00`). The baseline's `.text`/`.bss` are identical
    to a build of the pre-round source (`9e0d6f98…` file hash differs only in
    `.debug_*`/`.strtab`; the E9285 `2097f10f…` file hash differs because that build used a
    different LLVM/zig), so the E9285 behavior is unchanged when `--cc-row` is absent.
- **Source / receipts (git-ignored):** `artifacts/tests/qemu-cp45/`
  - `run1/` stock, TCG probes (mode/selector/control/level/ConvSD/pack/dst);
    `run2/` activation 0x00 probes (`bank_activate.bin`); `run3/` bypass 0xff probes;
    `run4/` activation 0x00 observer-free (`bank_activate_noobs.bin`);
    `run5/` bypass 0xff observer-free; `run6/` ConvSD 0x10 probes (`bank_convsd.bin`);
    `run7/` ConvSD 0x10 observer-free (`bank_convsd_noobs.bin`);
    `run8/` refusal with the activation code compiled in; `run9/` stock observer-free
    (RefAdr[1]/[2] + bank); `run10/` stock observer-free (live B8 block).
  - `verification.json` + `verify.py` (offline model, comparisons, per-run trace statistics);
    `logs/verify.log`, `logs/live_picker_unicorn_base.log`,
    `logs/live_picker_unicorn_activate_final.log`, `logs/live_picker_unicorn_cp43fix.log`,
    plus the earlier `logs/live_picker_unicorn_default.log`; `logs/knowledge_map_check.log`,
    `logs/ci_check.log`, `logs/remediation_knowledge_map.log`, `logs/remediation_ci_check.log`;
    `analysis/` (Capstone disassembly of `FUN_63ad396c`, `FUN_63ad4418`, `FUN_63ad0fc8`,
    `FUN_63ad0930`, `FUN_63ad04dc`, `FUN_63d8fec6`); `movie_payload_generated.h`;
    `probe.py`, `diff.patch`.
- **Method:**
  1. Map-first: `knowledge_map query 0x63ad2178`/`E9285`/`E0505`/`E0612`/`B8 matrix`; read
     E9285, E0505, E0612 and the M3 acceptance criteria in `MASTER_PLAN.md` §M3.
  2. Capstone disassembly of the selector/packer chain to locate the tuning object, the row
     bytes, the `RefAdr` mapping, the `ConvSD` bit and the `Level`/conversion branches.
  3. Paired TCG captures on the E9285 stable guest: stock, activation `0x00`, bypass `0xFF`,
     ConvSD `0x10`, plus refusal. One observer-free run per arm (no plugin at all).
  4. Offline model (`verify.py`): parse the image's permutation table, regenerate the staged
     pattern from the module's formula, pack `dst + 4*perm[n]`, and compare the QMP
     `pmemsave` banks; recompute the stock bank from the live RefAdr[2] dump.
  5. Host B8 check: run `bionz-cli pack --mode movie` against a shipped preset and inspect the
     emitted header; run the bionz-cli test suite.
- **Verification table (guest uptime from each `analysis.json`):**

  | run | build / observer | row `+0x150/+0x152` | `cc_out+4/0x64/0x68/0x69` | outcome |
  |---|---|---|---|---|
  | 1 | none, 10 probes | `02/01` | `02 / 64490cf9 / 1 / 0` | 51 dispatches, one pack of RefAdr[2] (`run1/trace.jsonl`) |
  | 2 | activation `0x00`, probes | `00/00` | `00 / 64490025 / 1 / 0` | 82 dispatches, one pack; bank = predicted `1ff51661…` (`verification.json:22`) |
  | 3 | bypass `0xff`, probes | `ff/ff` | `ff / 00000000 / 0 / 0` | 61 dispatches, no post-patch pack; bank = stock `d0b9b04b…` (`:32`) |
  | 4 | activation `0x00`, observer-free | `00/00` | n/a (host read) | `insmod_rc=0`, row/RefAdr readback, bank = predicted `1ff51661…` (`:23`) |
  | 5 | bypass `0xff`, observer-free | `ff/ff` | n/a | bank = stock `d0b9b04b…`, not the staged table (`:29-32`) |
  | 6 | ConvSD `0x10`, probes | `10/10` | `10 / 64490025 / 1 / 1` | 83 dispatches, path A 1×, conversion 405×, bank `3aa296c1…` (`:37-39`) |
  | 7 | ConvSD `0x10`, observer-free | `10/10` | n/a | bank identical to run 6 (`:38`) |
  | 8 | refusal `0xb571`, observer-free | `02/01` | n/a | `insmod_rc=22`, row/RefAdr/dispatcher stock, module absent |
  | 9 | none, observer-free | `02/01` | n/a | RefAdr[2] pack equals the live bank (`:16`) |
  | 10 | none, observer-free | `02/01` | n/a | live B8 block `0x0442E8F8` reads zero in this boot |

- **Boundaries / unknowns:**
  - **No PP8/PP9 recording state in this flow.** The media boot runs the MOV/MON monitor
    row with `LutMode = 0x02`; the camera's 4K S-Log3 recording row is `0xFF` (E0612). The
    0xFF arm is the module's control write over the same row, not a reached recording mode.
    The claim is that the row byte drives selection and that the dispatcher consumes the row
    it selects — not that this guest entered S-Log3 recording.
  - **The Level ≤ 7 scaling branch is not exercised** (stock `Level = 8`). The value and the
    branch condition are captured; `(Level * delta) >> 3` remains an offline E0505 contract.
  - **The live B8 block reads zero in this media boot** (`run10/b8_stock.bin`), so the baked
    constant is taken from E9246's retained live capture, not re-observed here. The guest-side
    B8 write belongs to the user-space `MovieFilmSims` container, which cannot install its
    hook in this guest (E9280); the kernel route does not write B8.
  - **QEMU has no ISP/encoder color model** (Tier 3): the capture proves which table and
    coefficients the firmware would consume, not their pixel result. The colorimetric
    direction (601→709 vs 709→601) is from the E0505 coefficient identification.
  - The `0x63d8fed0`-window publication race, SMP and `rmmod` boundaries from E9285 are
    unchanged and not claimed safe. `cleanup_module` now also restores the row and RefAdr[0];
    it was not executed in these runs (the modules stayed `Live`).
- **Next:**
  1. Reach the PP8/PP9 recording row in QEMU (menu/PP flow) and repeat runs 2–7 there, so the
     activation is observed in the state E0612 measured.
  2. Exercise the Level ≤ 7 scaling branch with a bounded Unicorn replay of `FUN_63ad0930`
     (original code, fixture context) and compare `(Level * delta) >> 3` per node.
  3. When the movie container route is installable, verify the B8 write and the eSRAM
     publication in the same run, then close the `Level`/`ConvSD` model in `lut_core`.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
