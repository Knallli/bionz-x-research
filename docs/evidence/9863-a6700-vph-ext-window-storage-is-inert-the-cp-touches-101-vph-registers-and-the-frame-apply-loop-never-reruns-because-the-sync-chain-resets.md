# E9863 — CP VPH: the CP does touch the VPH unit (101 registers), the storage window `cp-vph-ext-window` is inert for control flow, and the frame-apply loop never reruns because the sync-ISR timer chain is reset by every sync pulse

**Date:** 2026-12-12 · **Round:** E9863 · **Type:** static + existing e9860 CP trace, plus the model commit and one read of the E9864 run · **Repo:** research + emulators commit `e637776`

## Question

INVENTORY A36 (VPH scan-out 0xF42A0000) carried the gate text "model only after M6 co-sim stops UNMAPPED on 0xF42A", read as "the CP never touches the unit". Is that true, what do the unmapped pages do when they are made plain storage, and why does the frame-apply path (0xBCC2C2) run only twice at boot and never again?

## Inputs and tools (identity)

- Image: `artifacts/a6700-boot/cp-fw/cpapp-b.bin`. Run data: `~/a6700-runs/e9860-m2-keys700-floor-400k/cp/trace` (complete CP trace, total icount 14,414,491,492; mmio-stop off). Storage-window run: `~/a6700-runs/e9864-m2-bell-line-vph-ext-130k` (binary `e9863-e9864-vph-ext-bell-line-75191520`, sha256 `75191520731a6eeb503729af969df14934d5e12d1bf2d328cd4d281aeda8aff8`; see E9864 for the run).
- Tools: `a6700_trace mmio --side cp --range 0xF42A0000-0xF42B0000`, `a6700_trace never-ran`, `a6700_trace read-never-written`, `a6700_trace who-wrote`, `a6700_refs`.
- Notes: `artifacts/a6700-boot/analysis/notes/e9863/{a36-scout.md, vph-wake.md, mmio_f42a.txt, mmio_dpl.txt, mmio_vfxmix.txt}` (git-ignored). Prior records: E9480, E9481, E9522, E9644, E9646, E9647, E9648, E9855.
- Machine code: emulators commit `e637776` (`sony-a6700-cp: cp-vph-ext-window`), `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` and `a6700_options.json`.

## Observations

### 1. The CP touches the VPH unit in co-sim (corrects the A36 gate text)

- [O] `a6700_trace mmio --side cp --range 0xF42A0000-0xF42B0000` on e9860: **101 distinct registers** (saved `mmio_f42a.txt`, 102 lines). Example: 0xF42A0038 R13736/W13736 (pc 0xB9FE0A, the firmware's +0x38 marker RMW once per sync ISR, consistent with E9522); 0xF42A011C R70 (pc 0xBA4006, getters via 0xBCBB7C); 0xF42A00A8 W1 = 0xF0 (init, pc 0xB9FFFA); 0xF42A00A0/A4: 0 accesses.
- [O] VFXMIX (0xF5540000..0xF5570000) and DPLMON/DPLEXT (0xF4C00000..0xF4C80000): 0 registers (`mmio_vfxmix.txt`, `mmio_dpl.txt`).
- [O] Only the first page 0xF42A0000 was storage (`cp-vph-window`); sub-pages hit the catch-all (reads 0, writes dropped).
- [O] The stderr `UNMAPPED` log is capped at `CP_MAX_LOGGED = 64` addresses and `mmio-stop` is off in these runs, so the stderr log silently hid the touches. **The earlier "never touched / never reaches the VPH config path" text (E9821 notes sections 10-12, INVENTORY A36 gate) reads the capped log and is wrong**; the trace shows VPH init 0x545FB4 x1 and frame apply 0xBCC2C2 x2 (also 0xBBCDBA OSD slot-1 walk x2, logger 0xBA7A24 x2, receiver 0x5430C4 x2), all at epochs ~38016..38026 and then never again.
- [O] Never ran in e9860: 0xBCC544 (periodic dispatch), 0xBBF900 (YUV walk), 0xBC0A98 (YUV GO), 0xBC7524 (VPH status ISR), 0xBA525A / 0xBA500E (OSD/YUV post), 0xB44A36 (AIC port GO), 0xB93850 (VFXMIX start), 0x54F828 (task entry; before the window or via trampoline). 0xBCC1C8 shows "never ran" only because it was entered before the trace window ([O] limitation of `never-ran`).
- [O] Alive: sync ISR 0xBC72AA x13736, timer callback 0x54F368 x27467, flag setter 0xBCC5D8 x41202. The sync/timer chain runs; the apply loop is not woken.

### 2. Reads on the unmapped pages feed read-modify-write, not branches

- [O] 0xF42A6104..6454 (x4 blocks), 0xF42A6600/6800/6A00/6C00/7600, 0xF42A7330, 0xF42AE10C..1D0: `ldr; bfi; str` RMWs (pc 0xBA16AE.., 0xBA3B76, 0xBA3C8C ...), no branch. AIC ports 0xF42A1280/1580/4200/4280 R4 W2 at 0xB44AFE: port disable `ldr; bic #1; str`. 0xF42A1294.. at 0xB44E3A: `ldr [P+0x14]` stored to RAM 0x019BFD8C (read-back barrier). 0xF42A1004/1520..28/2004/3004: status logger 0xBA7AD0.. (values logged only).
- [I] Prediction recorded before the model run: plain storage changes RMW result bits and RAM 0x019BFD8C only, with no control-flow change.

### 3. The storage window `cp-vph-ext-window` (emulators `e637776`)

- [O] Option `cp-vph-ext-window`, **default on**, `=off` restores unmapped pages (group `model`). One `cp_create_regs(sysmem, "cp-vph-ext", CP_VPH_BASE + 0x1000, 0xF000, false)` region = 0xF42A1000..0xF42AFFFF, plain read/write storage, reset 0, no status bit, interrupt or GO; the snapshot blob is keyed by base >> 12 = 0xF42A1, distinct from `cp-vph-status` 0xF42A0. Layout-neutral by `a6700-layout-src check-source`. Addresses are firmware-derived (AIC plane read ports 0xF42A1280.., scaler config 0xF42A6100.., reader config 0xF42AE10C.., E9480/E9481); semantics beyond read-back [U].
- [O] Run `e9864-m2-bell-line-vph-ext-130k` (same binary also carries the E9864 line model): the same 101 registers are touched. Read-backs are now nonzero: 0xF42A6104/6204/6304/6404 = 0x3008080; the x11C registers = 0x2; 0xF42A6118/6218/6318/6418 = 0x1; x120 = 0x100; 0xF42A7330 = 0x70000 (written 0x10070000). (Values as stated in the round brief from the E9864 CP trace; this record's author did not re-read that trace. The e9860 `mmio_f42a.txt` still shows the pre-window reads of 0.)
- [O] Coverage of 0xBCC544, 0xBA525A, 0xBA500E, 0xB44A36, 0xBC7524, 0xB93850 (never ran) and 0xBCC2C2 x2, 0x545FB4 x1, 0xBBCDBA x2, 0x5430C4 x2 is unchanged: the storage is inert for control flow, as predicted.

### 4. Why the frame-apply loop never reruns

- [O] Chain: MTG VPH_PNL pulse -> unit-2 event -> ISR 0xBC72AA x13736. Registered path: 0xBC733E posts `set_flg(0x48,0x1)` via 0xBCC5D8 (x13734); 0xBC7420 clears the counter 0x019CA2F8 := 0 and sets the mode word 0x019CA2FC := 1; 0xBC7500 arms timer slot 0x14 via 0xBC75EC -> 0x7957C4, delay 0x104A (+arg).
- [O] Timer callback 0x54F368 x27467 = 2.00 per sync. Counter case table: 1 -> flag 0x400 (0x54F396 x13734), 2 -> 0x200 (0x54F3CC x13733), 3 -> 0x400, **4 -> 0x800 (0x54F3A2 NEVER)**, 5 -> 0x400, **6 -> 0x100 (0x54F3BE NEVER)**, 7 -> 0x400. Re-arm 0xBC75EC runs 41201 = 3 per sync (ISR + 2 callbacks). The third callback never fires because the next sync resets the counter via 0xBC7420. Delay word 0xF4850114: W41201, last 0x2094 (= 2 x 0x104A = 8340 us).
- [O] Task 0xB1 body 0x54F828 waits (0x5DDBD4, flag 0x48, mask 0x3F3F13), woken x41201 (0x54F862). Bit 0x100 -> 0x54FA44 -> 0xBCC544 (-> 0xBCC2C2 frame apply): 0x54FA56 NEVER. Bits 0x3 -> 0xBA8852, then 0xBAD1A0 reads the VPH mode word [0x02268C2C], which must be 6/7/8 -> 0xBCC544 at 0x54FA3E: NEVER (0x54FA30 ran x13734, so the mode is not 6/7/8).
- [O] Other wake branches: 0xBABF1A requires [0x02268AEC] == 0 and 0xBAC8BE requires [0x02268B10] != 1; on every wake 0x54F89A is NEVER and 0x54F946 ran x41201. Neither word is stored in the window (`read-never-written`: 0x2268B10 read x82414, no store); both are set before the rung by the reset 0xBABF4E / init 0xBACB02. Values [U].
- [O] 0x1F5A72 (executor set-mode block) ran once at ~38026, 0xBA4EF4 once: the single registration (E9604/E9606/E9607 path) happened.
- [I] The chain needs 6 callbacks at a step of 0x104A (4.17 ms) = about 25 ms, which is longer than the 16.68 ms VPH_PNL period (900,900 clk @ 54 MHz, 13736 pulses over ~229k epochs). With the 27 MHz assumption before E9648 the period was 33.36 ms and the chain fitted. Candidate model gaps: the `cp-vph-sync` period ([I] 54 MHz since E9648; the real NTSC-V sync could be 29.97 Hz, i.e. frame rate) or the unit-2 timer delay semantics (the callback argument may add delay that the model (`cp_vphs_u2_written`, deadline = now + delay_us*1000) does not apply) [U]. Second gate: state words 0x02268AEC / 0x02268B10 and the mode word 0x02268C2C.
- [O] Status ISR 0xBC7524: INTID 0xA0 bits 4..7 -> `set_flg(0x48, 0x10000<<n)`; task bits 16..19 -> 0xBAB8D8(n) sets request flag [0x2268ADC+4n] and compares it with [0x2268ACC+4n]; when all four n = 0..3 match it runs the completion callback [0x019CA278]. [I] These are four per-output "update applied" acks; hardware would set them after a GO is latched at frame sync. Enable 0xF0. No GO ran, so nothing to ack.

### 5. Stage messages and the OSD source

- [O] OSD cmd 0x20: 0xBA525A <- 0x6CCD44 <- {0x1F47F4 debug (vtable 0xD047A8 slot 5), 0x1F71FC OSD builder}; 0x1F71FC <- {0x6BF5A0, 0x6C0468, 0x6C35AA, 0x6C746A SetPanelReverse}. YUV cmd 0x22: 0xBA500E <- {0x6CC978 <- 0x1F47F4, 0x1F6CBC; 0x6CC9F0 <- 0x1F6ACC <- 0x6C6B04}; 0x1F6CBC <- {0x6C18FE, 0x6C4B92}. In e9860 all never ran except 0x6C746A (x3, ~38017..40222); there 0x6C750C -> 0x6C7552 compares two 24-bit values and takes 0x6C7624 (no post) [SUPERSEDED 2026-12-12 by E9868: wrong; the compare passes (0x6C7552 x3, 0x6C7624 never) and the path stops at IsOutSel, fb->vt[0x40C](0x100), whose output-select word is only written by the panel/line out sequencers that never ran]; 0x6C7640/0x6C7660 (-> 0x1F71FC) never ran. `sends` logged 0 calls with queue 0x906605A9 (send hooks 558ac4/558f38/5dd6b4/5e7094/5e7294).
- [O] OSD data does reach the CP and is consumed: task 0xD4 (0xBD893A, rcv 0x9281074E) -> 0xBD8638 x5198 -> `osdTrans::CmdProcessorApp` 0x56D7D0 x5198: 0x2001 slot lock 0xBD83AA x2599; 0x2002 -> 0x56DA40 x2599 -> 0xBD83DA x2599 -> updateOsdTrans 0x16A2EC x2599 -> {2, id} to 0x92900778 -> `BEAppManager::processMsgMix` case 2 0x16B43E x2599 (this+0x11C = 1) -> `BEAppManager::main` 0x16ADBE -> **`lockAndUpdateOsdTransData` 0x16B500 x6869** (full body incl. 0xBD389A, 0xBD4DDC, memcpy 0x612170 x2599). **Corrects E9647's "consumer not located" and "every 0x2002 site never ran in the window"**: in e9860 the 0x2002 path runs 2599 times; E9647's window was a different, shorter run.
- [O] Buffer: 0x2001 reply {0x7001, handle @+8, bus address @+0x10, size @+0x18} from the DoubleBufferManager slot; 0x2002 translates via window table 0xCD0960. The e9646 q=5 list wrote 206 x 3840 B (791,040 B) to CP PA 0x3A64xxxx..0x3A6Dxxxx. No receipt of the contents (`lastw` covers 0..0x10000000 only).
- [U] The hop from 0x16B500 to a VDF OSD-pin update (UpdateOsdImageMessage / DevCmdUpdateOsdPin); OSD-pin sequencer (task 0x6701B4/0x19BEFC on queue 0x90BF0274; 0x19C850, 0x19D37C, SendGlobalMsg 0x4191C8) never ran (E9653/E9655).
- [I] Pixel scan-out is not buildable from the current contract: no stage message reaches queue 0x906605A9, the panel reader type is [U], and the blend is [U].

## Assumptions

- [A] The e9860 CP trace window (rung ~38000 onward) is representative of the CP's VPH behaviour; boot-time touches before the window are not in it.
- [A] Plain storage matches hardware only for read-back; any status/GO semantics are absent by design.

## Failures and gaps

- The pre-model stderr log could not show the VPH touches (64-address cap); only the trace did.
- `a6700_trace read-never-written` prints no value, so 0x02268AEC / B10 / C2C values are unread.
- The E9864 read-back values above are from the round brief, not independently re-read here.

## Repeatability

`a6700_trace mmio --side cp --range 0xF42A0000-0xF42B0000 --dir ~/a6700-runs/e9860-m2-keys700-floor-400k/cp/trace` reproduces the 101 registers; `never-ran` on the named addresses reproduces the coverage; the model is `git -C emulators show e637776` and `a6700-layout-src check-source`.

## Next boundary

(1) Settle the `cp-vph-sync` period / unit-2 timer delay question: either the VPH_PNL period is a frame (29.97 Hz) rather than a field, or the callback argument adds delay; the discriminator is the 6-callback chain completing before the next sync. (2) Read the state words 0x02268AEC / B10 / C2C from a rung. (3) The A36 gate text is corrected; a scan-out pixel model remains unbuildable until a stage message, the reader type and the blend are decoded. No frontier row is decided.
