# E9768 — The capcon request 0x3003 gets no reply because the CP mode-sequencer table lacks its configuration rows: six Backup items are absent from map A. With the six map-B values added ([A] input, overlay `6cB-ms`) the sequencer accepts the transition 0 -> 2 and sends its first twelve module commands

- **Frontier ids:** F31 (row F31-H14 decided; new row F31-H15, see E9769). Continues E9767.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/f31h14/` (scripts and `missing-6cB.txt`); gate file `artifacts/a6700-boot/gates/e9768_cp_gates.txt`.
- **Date:** 2026-12-10. **Scope:** offline static decoding of `cpapp-b.bin`, stored rung RAM reads, two finding runs (log-only gates, window trace, no gdbstub, no probe, no poke). No camera, USB, SD or `/dev/mem`. Ghidra ports read-only.
- **Labels:** [O] observed, [O-neg] observed negative (scope stated), [I] inference, [A] assumption, [U] unknown.
- **Identities:** CP `cpapp-b.bin` (Ghidra VA = file offset + 0x108000, sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`). Machine binary `bins/camv-d6ea5f05` (sha256 `d6ea5f05f3700dd977234b900d012e71fad8401cabd54ce7d6b5691e84e471b2`, emulators `0724702`). CP gate file `e9768_cp_gates.txt` sha256 `5f5a9afefad8a171e21e19d9c9165963bc158c256a7ff6191f47321f3e512f46` (36 gates incl. control); AP gate file `e9767_ap_gates.txt` sha256 `c24052b7596549c75e5c8d96c61e36e6f316d09f05a6de3819eb6820aeb9fd24`.
- **Runs (`python -m tools.research.a6700_gate_run`, preset `f085-head`, `--cp-opt cp-vph-pnl-frame=on --cp-opt cp-camv-sync=on`):**

| Run | Start | CP Backup input (sha256) | Epochs | Trace | Result |
|---|---|---|---|---|---|
| `e9768-s1` | rung `e9590` (`--like e9767-c3`) | `...-6cB.bin` `a8736fb2…2d301056` (in the rung) | 32900..35450 | both | verdict `reached`; rolling rungs `e9768-e35300/e35350/e35400/e35450` (old Backup lineage) |
| `e9768-k1` | cold boot (reason: the CP Backup input changed, and the mode-sequencer table is built from it at about epoch 5316, before every rung) | `...-6cB-ms.bin` `e6229f49…40aa1d1c9` | 1..42000 | cp | verdict `reached`, harness clean; rungs `e9768k-e30000` .. `e9768k-e41009` (12, about every 1000 epochs) |

## 1. Why no reply was pending (static, [O])

- The pending capcon reply id is the word `0x199E5E8`; `0xB03036` reads and clears it. Its only writer is `0xB03010` in `0xB02F66` (called from HS_Main at `0x4CED62`). That store needs byte `0x1A67783 == 1` and `CheckReturnAllModlueResponse` `0x4A6E9C(0x199E584) == 1` (name from its string); then it advances the step (`0xB03190`) or the path (`0xB0325C`) and at the end stores the request id `[0x199E5D8]` as the pending reply.
- Request intake: `0x4A6C20(req, flag)` (caller `0xB054B2`; error string `"FW: Error! Can't Transfer Request cur_state[%d] req[%d]"`) looks up the path selector object `0x168A668` (ROM table `0xD752A4`, 0x140 rows `{cur, req, fn, next}`). `(cur 0, req 0x3003)` gives fn `0x8C193E`, path list `0xEAEC6A = {1, 2}`: target state 2. State words: cur `0x199E5DC`, final `0x199E5E0`, next `0x199E5E4`, req `0x199E5D8`.
- Per frame (VD_Pre, call at `0x4CBB38`) `0x4A6D28` / `0x4A6D4C` (strings `"s_path_selector SetupTable"`, `"s_mode_sequencer SetupTable [%d]->[%d]"`) call `0xB030F4(0x199E584, cur, next)`, the row lookup of the mode sequencer.
- Mode sequencer object `0x199E584`: `+0` table pointer (`0x17BC3E4`, RAM), `+4` row count `0x134`, `+8` active byte, `+0xC` step list, `+0x10` step count, `+0x14` step index, `+0x18+2i` request u16[13], `+0x32+2i` response u16[13]. A step word `0xMMCC` gives module MM the command CC; `0x8mmm` is a wait mask over modules 1..13. Accessors: GetModeRequest `0xB02F3A`, GetModeResponse `0xB02F48`, SetModeResponse `0xB02F56` (12 calls in HS_Main `0x4CEBDC..0x4CED5E`).
- The RAM table is built once by `InitModeSequencerTable` `0x35B470` (from `0xB02C4A`, called by Liro Start `0x4AAF3C`): it reads six Backup items with the `Backup_nread` wrapper `0x504720` (error string `"%s: Backup_nread error. BKID[0x%x] ret:%d size:%d"`): `0x000300A5`, `0x000300A6`, `0x000300A7`, `0x000300A8`, `0x00030101`, `0x0003015E` into cfg `+0..+20`; it copies `0xF6` fixed rows from `0xD7424C`; then 62 builder functions (table `0xD751AC`) add one row each, chosen as `variant_table[cfg[k]]` (16-byte rows). cfg `+0` (`0x300A5`) indexes 10-variant tables (44 builders, among them the row 0 -> 2 at `0xD723EC`), `+4` 6 variants, `+8` 3, `+12` (`0x300A8`) 7, `+16` (`0x30101`) 2, `+20` (`0x3015E`) 2.

## 2. Root cause in the e9590 lineage ([O])

- All six items are absent from map A of the co-sim Backup input (class no-record in `a6700_cp_backup_overlay`), so the reads fail and the 62 configuration rows are `(0, 0, 0, 0)`. The row 0 -> 2 is missing.
- Run `e9767-c3` (trace): the error branch `0x4A6E0A` after the mode-sequencer setup ran 79 times (every frame after the request), the sequencer active byte stayed 0. So `0xB03010` can never run and no reply is made pending. This decides F31-H14: the step does not wait on a hardware event; it fails on missing configuration data.
- Map B of the same Backup (block 1, the camera's own values) holds the six items: `0x300A5 = 5`, `0x300A6 = 0`, `0x300A7 = 0`, `0x300A8 = 6`, `0x30101 = 1`, `0x3015E = 0`; all inside the variant ranges.

## 3. Input change ([A]) and its result ([O])

- **[A] input:** the six map-B items are added to map A (same pattern as E9428, E9446, E9513; the firmware reads map A, the values are the camera's own from map B, the copy is the assumption). Command: `python -m tools.research.a6700_cp_backup_overlay make-mapb --base <...-6cB.bin> --ids 300a5,300a6,300a7,300a8,30101,3015e --grow-block0`. Output `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB-ms.bin` (module 0x3 run relocated, 351 records added, span unchanged `0xE5000`). `make-mapb` now accepts the E9513 output as a pinned base (`MAPB_EXTRA_BASES`).
- The default run input is unchanged (`...-6cB.bin`); the new file is passed with `CP_BACKUP` for runs of this frontier. Making it the default needs a new rung lineage (every stored rung before `e9768k-*` holds the table built from the old input).
- Run `e9768-k1` [O]: `InitModeSequencerTable` ran once (~5316, cfg word 0 = 5). AP rec-still transition ~33189..33215, SendVEF ~33231, the 0x409D reply ~33366, capcon request 0x3003 at ~33405 (`0x4A6C20` r0 = 0x3003, r1 = 1). The setup error gate `0x4A6E0E` has 0 hits; the setup-ok gate `0xB0312A` 1 hit (0 -> 2, step list `0xEABE30`, 40 entries). Twelve step commands are sent at ~33408: `0x105, 0x285, 0x320, 0x400, 0x500, 0x600, 0x780, 0x910, 0xA10, 0xB00, 0xC01, 0xD00`.
- Step list 0 -> 2 (variant 5): `m1=05 m2=85 m3=20 m4=00 m5=00 m6=00 m7=80 m9=10 m10=10 m11=00 m12=01 m13=00 WAIT{1,2,3,7,9} m2=81 m3=23 m4=80 m5=80 m7=02 m9=20 WAIT{2,10} m1=18 m10=82 WAIT{} m2=82 WAIT{3,10} m3=26 WAIT{2,3,4} m4=81 m6=80 WAIT{4,5,6,10,12} m1=02 m2=02 m3=02 m4=05 m5=02 m6=02 m10=00 m11=10 m12=02 WAIT{1,..,7,9,12}`.
- **Next stop [O]:** the first wait never completes. `CheckReturnAllModlueResponse` fails 257 times (every frame to epoch 42000) on module index 0 (module 1): response `0x100`, request `0x105`. All other waited modules (2, 3, 7, 9) answered (rung RAM `e9768k-e34002`). The gates for the all-answered path, the pending reply and CapconReply `0x4AA6C4` have 0 hits; the AP await return has 0 hits [O-neg, to epoch 42000]. Decoded in E9769.

## 4. Other failed Backup reads in the cold boot ([O], not acted on)

The wrapper error gate `0x50473A` hit 13 times with ret -1: ids `0x301DB`, `0x301DC` (size 2), `0xB50000` (size 0x100), `0x30118`, `0x300A4` (twice), `0x3014C` (size 4), `0xA30005/6/7` (size 3) at epochs ~312..359, and three reads at ~5283..5713 and ~32983..33318 (`0x30160`, `0x30103` twice; the gate did not print which hit is which) [U]. `0x300A4`, `0x30103`, `0x30118` and `0x3014C` are in the map-B-only list (`notes/f31h14/missing-6cB.txt`, 5371 items); they are candidates for the same treatment once a consumer is shown to need them. None is on the path decoded here.

## 5. Assumptions, failures, repeatability

- [A] the map-B copy (section 3). [A]/[I] items of `cp-vph-pnl-frame` and `cp-camv-sync` are unchanged (F31-H6, F31-H13).
- Failed attempts kept: gate file first rejected (`deref2=r5:4` is not valid syntax; replaced by two register gates). No failed run.
- Both runs are single finding runs; no repeat run was made (owner rule). The cold boot is deterministic input-wise (same binary, options and files as listed).
- **Next boundary:** module 1 (ImagingMain) does not answer command 0x05 (E9769, row F31-H15).
