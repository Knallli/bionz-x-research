# E9771 — SYS_EVENT op 3 is sent by `av-cam.bin` on the AP, from its camera V interrupt (INTID 32, SYSV block `0xF3402000`); model `sysv-camv-irq`. With it the time-stamp exchange runs, the MTG clock change is scheduled and the mode sequencer advances three steps; next stop: module index 2 (response 0x320, request 0x323)

- **Frontier ids:** F31 (row F31-H16 decided; row F31-H17 re-found without a probe and now the current stop). Continues E9770 and corrects two of its statements (section 6).
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9771/` (notes, scripts, outputs).
- **Date:** 2026-12-10. **Scope:** offline static decoding of the AP image `av-cam.bin` (13,805,416 bytes, loaded raw at AP physical `0x401000000`, kernel linear address = `0xffffffc001000000` + file offset; all `av-cam` addresses below are written as `0x11b....` = linear address minus `0xffffffc000000000`) and of `cpapp-b.bin` (sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`); two finding runs from rung `e9770r-e35000`. No camera, USB, SD or `/dev/mem`. Ghidra read-only.
- **Labels:** [O] observed, [O-neg] observed negative (scope given), [I] inference, [A] assumption, [U] unknown.

## 1. Runs and identities

| Run | Binary | Options | Epochs | Rungs |
|---|---|---|---|---|
| `e9771-r1` (finding run, before the model) | `bins/mtgref-d9570cc1` (sha256 `d9570cc11cc31def152ec293527ec5bfc468bed6bcbc7c992034bf0b6ffe4dcc`, emulators `d27de0c`) | preset `e9770r-head` | 35000..36200, reached | none |
| `e9771-r2` (finding run, with the model) | `bins/camvirq-f078a560` (sha256 `f078a560d6cd6f7857907ec1cc34ada277ee523c36d843aa06a693634f02f368`, emulators `8198e43`, tree `f31camv/qemu-11.1.4`) | preset `e9771-head`; `sysv-camv-irq`, `cp-vph-pnl-frame`, `cp-camv-sync`, `cp-mtg-ref-tick` are defaults of this binary | 35000..37200, reached, harness failures none | `e9771r-e36000`, `e9771r-e37000` (both pinned) |

- `r1`: `python -m tools.research.a6700_gate_run --rung e9770r-e35000 --preset e9770r-head --gates-cp artifacts/a6700-boot/gates/e9770_cp_gates.txt --gates-ap artifacts/a6700-boot/gates/e9771_ap_gates.txt --trace both --epoch 36200 --prefix e9771 --name r1`.
- `r2`: the same rung with `--preset e9771-head --gates-ap artifacts/a6700-boot/gates/e9771_apk_gates.txt --trace both --epoch 37200 --save-tag e9771r --save-from 36000 --save-every 1000 --save-keep 4`, and `A6700_REBIND_QEMU=d9570cc1…` in the environment: the rung was saved by `bins/mtgref-d9570cc1`, and the layout identity refuses a binary with a new option that is on by default, so the load names the rung's binary explicitly (decision `ACCEPTED via declared-in-spec`, recorded in the run spec).
- Gate files: `e9770_cp_gates.txt` sha256 `30c7e6f0…b617f86c`, `e9771_ap_gates.txt` sha256 `e5953881…edf7730f`, `e9771_apk_gates.txt` sha256 `26067635…6472d81a`. The last one gates `osal_uipc.ko` entry points at run-time addresses (module base `0xffffff80005c9000`, from the `/proc/modules` capture `analysis/run-applog-2/cmd_MODS.txt`; the saved kernel frame `0xFFFFFF80005CD3CC` of the waiting threads lies in `osal_rcv_msg_tmo` = `.text+0x4198`). Both runs carry the gate plugin only (log-only); no gdb.

## 2. The AP owner of queue `0x80C2019F` and the sender of op 3 / op 4 ([O], static, `av-cam.bin`)

- `0x11b6574 (w0 = op)`: allocates 0x10 bytes for `0x928C0786` (`0x102f028`), sets the source `0x80C2019F` (`0x102f0a0`), writes `{op, 0x80C2019F, 4}` and sends to `0x928C0786` (`0x102ef9c`). This is the SYS_EVENT request of E9770 section 6. Callers: `0x11b5ee4` (op 3), `0x11b5f60` (op 4) and the tail of `0x11b651c` (op 3).
- av-cam's interrupt handler table at `0x1bd8e08` has 0x20-byte records `{intno, 0, handler, type}`. Record 30 is `{0x20, 0x11b651c, 1}`; `{0x45, 0x11b6280, 2}` and `{0x46, 0x11b4d8c, 2}` are the two SYSV lines of E9212.
- Handler of interrupt 0x20, `0x11b651c`: reads SYSV `+0x000` (`0xF3402000`, accessor `0x129d9ec`); returns unless bit 8 is set; writes `+0x000` = bit 8 (write-one-to-clear); `+0x008 &= 0x31` (clears the bit-8 source enable); calls the liro services `0x102ee30(0x20)` and `0x102ee98(0x20)`; then `0x11b6574(3)`.
- Handler of INTID 69, `0x11b6280`, first call (byte `0x1ba3c60` == 0; E9212): `+0x000 = 0x100`, `0x102ee98(0x20)`, `0x102ee44(0x20)`, `+0x008 |= 0x100`, log `ENA_CAMV_INT`, byte = 1, `0x102ee30(0x45)`. So the first SYSV interrupt arms interrupt 0x20, and the firmware's name for it is the camera V interrupt. Later calls (byte != 0) read the counter block (`0x12a28ac`), store it at `0x1ba3c64..` and post a 0xC-byte message to the task's own queue `0x80C2019F`; they acknowledge nothing in `+0x000`.
- Task 2 (`0x11b5b60`, the receive loop on `0x80C2019F`), block `0x11b5e78..0x11b5f64`, on a CP time stamp while the byte is 1: asks the utimer for the current time (sync direct to `0x00910042`); if `now - stamp` exceeds the u16 limit at message `+6` it logs codes 0xE4 / 0xE5 / 0xE3 and sends op 3 again; otherwise it calls `0x11b6604(msg byte +4, msg word +0)` (it reads SYSV `+0x028`; not decoded further), `0x102ee98(0x45)`, `0x102ee44(0x45)`, sets the byte to 2 and sends op 4.
- [I] The exchange: camera V interrupt -> op 3 -> the CP enters state 1 and sends a time stamp at its next class-5 tick -> the AP checks the latency and sends op 4 -> CP state 2 (the MTG mailbox is served, E9770 section 6). It phase-locks the AP SYSV generator to the CP.
- [O-neg] Emulators `d27de0c`: the AP machine has no source on INTID 32; `a6700-sysv` drives INTID 69 only. Run `e9771-r1` (35000..36200): dispatcher ops 3 / 4 and the time-stamp sender never ran, the AP link log has no line for either queue.

## 3. Contract of `sysv-camv-irq` (emulators `8198e43`, default on, `=off` is the control)

| Item | Label |
|---|---|
| INTID 32 (SPI 0) is the level `(+0x000 bit 8) AND (+0x008 bit 8)` of the SYSV block | [I] from the handler: it tests and clears exactly these two bits and nothing else; the record type 1 of interrupt 0x20 against type 2 of 0x45 / 0x46 is not decoded |
| `+0x000` bit 8 is set by the existing SYSV tick (16,666,667 ns placeholder) | [A] The camera V source, its rate and its phase against the CP are not known; on the camera it is probably driven from the CP side |
| No register, no reply and no memory write is added; the line is derived from saved state, so the snapshot layout is unchanged | [O] (code) |
| INTID 69 is unchanged: level `status AND enable`, reset enable 0x100 (E9212) | [A], see section 7 |

Same commit: `cp-vph-pnl-frame` (E9644), `cp-camv-sync` (E9767) and `cp-mtg-ref-tick` (E9770) become default on (owner decision 2026-12-10: hardware models are integrated default on from one firmware-derived contract; `=off` stays as the control). `cp-vph-pnl-frame` is dropped as inert without `cp-vph-sync` or with an explicit `cp-evr-diag-pulse=15`.

## 4. Finding run `e9771-r2` ([O]; [O-neg] for epochs 35000..37200)

- AP request `{dst 0x928C0786, src 0x80C2019F, len 0x10}` is published at epoch 35000 (op 3; CP dispatcher op 3 `0x1E35BC` hit once at ~35002) and again at 35020 (op 4; `0x1E35E8` hit once at ~35022). Kernel gates: both sends come from `x30 = 0xffffffc0011b65e0` (inside `0x11b6574`).
- The CP time-stamp sender `0x6A7EC4` ran 132 times from ~35017; the AP received 132 messages on `0x80C2019F` (`osal_rcv_msg_tmo` from the liro wrapper `0xffffff8000beac58`), with no backlog in the link log and no AP UART output.
- `MTG::ReceiveSyncEvent 0x6732DE` ran 130 times from ~35036; `ChangeClockWorker 0x67286C` and `ScheduleChangeFrame 0x672A90` ran once at ~35036.
- The mode sequencer advanced three steps (`0xB0314E` sends at 35076..35143: commands 0x281, 0x323, 0x480, 0x580, 0x702, 0x920, 0x118, 0xA82, 0x282).
- New stop: `CheckReturnAllModlueResponse` (`0x4A6EE0`) then fails 61 times from ~35172 to the end on module index 2: response 0x320, request 0x323 (the first two failures, index 0 with 0x100 / 0x105, are the old stop before the clock change).

## 5. Decided and new rows

- F31-H16 decided: the first sender of op 3 is the AP (av-cam interrupt 0x20 handler); it was missing because INTID 32 had no source. Closed by the model of section 3 in `e9771-r2`.
- F31-H17 is now an observed stop (section 4, last item), no longer a probe lead.

## 6. Corrections of E9770

- E9770 section 6 [O-neg] "No AP binary ... builds `0x928C0786` ... or a queue with index 0x19F as a destination" is wrong for `av-cam.bin`: the search set of that pass did not hold this image in the movz / movk form (`mov w0, #0x80C20000; movk w0, #0x19F` at file offset `0x1b6398`, `0x928C0000 / 0x786` at `0x1b6584`). The statement holds for the files it listed (user-space `bin` and `lib`, kernel modules, `vmlinux.bin`).
- E9770 section 6 [I] "the AP peer of the exchange is a DataflowInfra receiver" is refuted: the peer is av-cam's task 2. The DataflowInfra list only marks `0x80C2019F` as a raw-message peer.

## 7. Assumptions, failures, repeatability, next boundary

- Assumptions: section 3 [A] rows. The record type field (1 for interrupt 0x20, 2 for 0x45 / 0x46) and the liro services `0x102ee30` / `0x102ee44` / `0x102ee98` are named only by their use (E9212 reads them as `dis_int`, `ena_int`, `clr_pic`).
- Open point on INTID 69 [U]: after op 4 the firmware re-enables interrupt 0x45 and expects one SYSV interrupt per frame, while the bit-8 enable in `+0x008` has been cleared by the camera V handler. With the present level model (`status AND enable`) INTID 69 then stays low, so the per-frame branch of `0x11b6280` does not run. Whether INTID 69 is an edge per SYSV frame, independent of `+0x008`, is not decided; it did not block this window.
- Failures and limits: the first build added a struct field and a qdev property and every pinned rung refused (layout drift); the committed form keeps the line in a file-scope variable. `a6700_disasm xrefs` with `--base 0xffffffc001000000 --space vaddr` reports no matches on this image (friction F-202); the callers above were read with `--space file`.
- Repeatability: both runs start from the pinned rung `e9770r-e35000` with deterministic binaries; neither was repeated.
- Next boundary (F31-H17): decode which module is index 2 of the mode sequencer table (`InitModeSequencerTable 0x35B470`, `Capcon::GetModeResponse 0xB02F48`) and what its response for command 0x23 waits for; continue from the pinned rung `e9771r-e37000` with preset `e9771-head`.
