# E9866 — CP VPH unit-2 timers are compare values on a free-running 1 us counter and sync inputs 24/25 fire at every second VPH_PNL tick (33.366 ms): the timer callback runs 6.99 times per sync, 0xBCC544 runs 2754 times and the frame apply 0xBCC2C2 2756 times (2 before); the OSD post 0xBA525A and GO 0xB44A36 still never run

**Date:** 2026-12-12 · **Round:** E9866 · **Type:** static analysis + two machine models + one co-sim run (130k epochs) · **Repo:** research + emulators commits `81de1da`, `74bc0a5`

## Question

E9863 found that the VPH frame-apply loop never reruns because the sync-ISR timer chain needs about 25 ms against a 16.68 ms sync period, and named two candidate gaps: the `cp-vph-sync` period and the unit-2 timer delay semantics. Which firmware contract holds, and does a model that follows it make the chain complete?

## Static analysis (round note `notes/e9866/vph-sync-timing.md`)

- [O static, `cpapp-b.bin` via the CP Ghidra instance] Sync ISR `0xBC72AA` (r0 = event latch) -> `0xBC7420` (counter `0x019CA2F8` := 0, mode word `0x019CA2FC` := 1) -> `0xBC7500`: delay `0x104A` (`0x1388` if mode 2) + r0 -> `0xBC75EC` -> `0x7957C4` (slot `0x14` = unit 2 channel 0, mode 1, callback `0x54F369`). Callback `0x54F368` (r0 = r4): counter = (counter+1) & 7; cases 1,3,5,7 post `0x400`, 2 posts `0x200`, 4 posts `0x800` (+`0xBC743A`, `0x6B0A5C(0x35)`), 6 posts `0x100` (`0x6B0A5C(0x39)`); re-arm only while the counter is <= 6, delay = (mode == 2 ? `0x1388` : `0x104A`) + r4.
- [O] Delay units: `0x104A` = 4170 us = 33366/8 (E9794: SyncTask record +0x34 = 4170, +0x30 = 8341, +0x2C = 33366); `0x1388` = 5000 us = 40000/8 (PAL, 25 Hz). One chain is 7 callbacks at n*4170 us = 29.19 ms inside a 33.366 ms (NTSC) or 35 ms inside 40 ms (PAL) period; `& 7` gives 8 slices per V.
- [O] The timer stub `0x795A4E` passes the ARMED value as callback argument (comment in `sony-a6700-cp.c` near 2698; e9767-c1 armed 4170/8340/12510). [I] Each re-arm is therefore the previous armed value + 4170: the register is a COMPARE value on a free-running counter, and the first value is the event latch (+0x20+4k, a counter timestamp) + 4170.
- [O code] Before this round: `cp_vphs_period_ns` = ((reg `0x9A0` & `0x3FFFFFF`) + 1) * 1e9 / 54e6 = 16.683 ms for `0x800DBF23`; `cp_vphs_u2_written` set the deadline to now + delay (relative), the latch +0x20+4k was never written. e9860 CP stderr: per sync arms of 4170, 8340, 12510 us; expiries at +4.31 and +12.65 ms; the third is cut off by the next pulse at +16.68 ms, so the callback ran 2 per sync.
- [I] Two defects, both needed: (1) the unit-2 timer was relative; the firmware, like the unit-0 CamV model since E9767, needs compare-against-free-running-counter plus a latch of the counter at the event; (2) inputs 24/25 (VPH_NTSCV/PALV) were delivered every 16.683 ms, while the firmware design period is 33.366 ms (7 steps of 4170 and `& 7`); input 24 fires at every second VPH_PNL tick (PAL input 25: 40 ms, the 5000 us mode-2 chain). VPH_PNL and VFC2/input 15 stay at 59.94 Hz (E9793 receipts; 54 MHz [I] stays for the panel side). Alternative `CP_VPHS_CLK_HZ` = 27e6 (E9794 anchors 27 MHz for the same period word on the camera side) was rejected because it would halve VFC2/input 15 and undo E9648/E9644, on which E9793/E9797 rest.

## Models (emulators, default on)

- [O] `cp-vph-u2-compare` (`81de1da`): unit-2 one-shot timers are compare values on a free-running 1 us counter, and sync events latch it. [A] the 1 MHz counter clock (shared with the a5000/a6400 evsel model and the Sony GPL `hwtimer.c` semantics, see E9867; the a5000 value is itself an [?] inference).
- [O] `cp-vph-sync-frame` (`74bc0a5`): unit-2 sync inputs 24/25 fire once per frame, i.e. at every second VPH_PNL tick (2:1 [I]).
- [U] Whether a compare value that is already passed fires at once (sibling) or waits for the 32-bit wrap (firmware note for unit 0); the run logged "already passed by": 0.

## Run identity

- Run `~/a6700-runs/e9866-m2-vph-timing-130k`; env `~/a6700-runs/e9866-vph-timing.env` = the E9864 env with only the binary id, plugin paths, token, scanout dir and `RUNPFX` changed; binary `~/qemu-a6700-build/bins/e9865-e9866-sio-xfer-vph-timing-b14390cf` (sha256 prefix `b14390cf`; carries `cp-sio-xfer`, off by default, and both VPH models); rung `e9581-e38000` loaded without refusal; schedule `ap-keys-e9856.txt` (250 events).
- Command: `bash tools/research/a6700_cosim.sh --env-file ~/a6700-runs/e9866-vph-timing.env m2-vph-timing-130k 3000 --stop-at-epoch 130000` (a foreground `exec` launcher under background execution; three earlier launches through `nohup`/`setsid` died when `wsl.exe` returned and created no harness dir).

## Observations

- [O] End state: verdict reached at `--stop-at-epoch 130000`, exit 0, wall 829.2 s (E9864: 826.9 s), skew 0 at every boundary, failures `[]`, `checks.failed []`. 40 "open screen" lines (E9864: 37); final screen `scr7036_0009` -> `exclusionreason_2line`, as in E9864. `bell_line_edges` 9919 (E9864: 9649); bells in = out 15898 (E9864: 15628), dropped 0; link counters raises 183 / latched 127 / reraised 16 / latch_clear 15 (identical to E9864). Edges against CP channel-0 sends not counted separately by existing tools.
- [O] Timer chain: start lines `cp-vph-u2-compare=on` and `cp-vph-sync-frame=on ... 2:1`. First compare lines: timer 0 started mode 1, compare 104269, counter 100130 (in 4139 us), expired #1 at 38104269000 ns; next compares 108439, 112609, 116779, 120949, 125119 (spacing 4170 us). "already passed by": 0. Input-24 pulses logged at even ticks only.
- [O] Hit counts (`a6700_trace never-ran`, CP trace; E9866 / E9864): `0xBC72AA` 2757 / 5514; `0x54F368` 19279 / 11023; `0x54F396` 11017 / 5512; `0x54F3CC` 2754 / 5511; `0x54F3A2` 2754 / never; `0x54F3BE` 2754 / never; `0xBC75EC` 19280 / 16535; `0x54FA44` 22038 / 16537; `0x54FA56` 2754 / never; `0x54F946` 22034 / 16535; `0xBCC544` 2754 / never; `0xBCC2C2` 2756 / 2; `0xBBCDBA` 2756 / 2; `0x5430C4` 5513 / 2. Never in both: `0x54FA3E`, `0x54F89A`, `0xBA525A`, `0xBA500E`, `0xB44A36`, `0xBC7524`, `0xB93850`, `0x6C7640`, `0x6C7660`, `0x1F71FC`. `0x6C746A` ran 3 times in both.
- [O] Callbacks per sync: 19279 / 2757 = 6.99 (prediction 7; E9864 2.0). Syncs now every 33.4 ms.
- [O] `0xBCC544` (2754 times, once per sync) callees: `0xBA9836` x2754 (new), `0xBAD1A0` x96453 (E9864 22104), `0xBCBB7C` x19292, `0x5E38E4` x5508 (new), `0xBCC2C2` x2756 (frame apply). Never ran: `0x5D8C0C`, `0xBCC89C`.
- [O] MMIO: `0xF42A0000-0xF42AFFFF` 101 distinct registers (as in E9864: 0 new, 0 gone) with much higher counts (for example `0xF42A0220` W27560 against W20; `0xF42A0038` W2757); VFXMIX `0xF5540000-0xF556FFFF` 0 registers; DPL `0xF4C00000-0xF4C4FFFF` 0 registers. Unmodelled top list unchanged except `0xF4810180` R9160 (about as before); no new unmodelled address.
- [O] Draw census (`analyze_e9859.py` via `scripts/analyze.sh`; the analyzer prints its first argument under the label "E9859"): accepted **9236** (draw_count 9904, acceptance 93.3 %, 857 distinct hashes) against 7940 (E9864), 10135 (E9856), 11676 (E9859 as quoted in the round brief; not re-derived here, the analyzer's own header prints 9236 for this run). 10 s bins (40..130 s): 619, 1256, 1491, 1850, 857, 831, 851, 745, 736. No attribution of the census (it is a tooling metric and the host-timing band is about +/-15 %, E9859).
- [O] No UNMAPPED line, no abort, only the two expected option lines in the error grep.

## Assumptions

- [A] 1 MHz free-running counter and 2:1 frame period (see above). [A] The unit-2 latch value passed to the chain equals the counter at the event.

## Failures and gaps

- The chain now completes, but the first consumer of it does not change the end state: the OSD post `0xBA525A`, the YUV post `0xBA500E`, the GO `0xB44A36`, `0xBC7524` and `0xB93850` never run (E9868 explains the OSD side as CP-internal state set by AP commands).
- No `=off` controls for either model; one sample.
- The tools have no per-address hit-count verb (`never-ran` prints block-start counts and is used as the hit counter), no tool line for "keys delivered of 250", none for CP channel-0 BELL sends. `a6700_disasm` needs `--space vaddr --cp` with a raw blob and `--base` (friction).

## Repeatability

Same env file, command and binary. Counts such as 2757 syncs and 6.99 callbacks per sync are structural (period and delay arithmetic) and should reproduce within one unit; the census does not (+/-15 % band).

## Next boundary

Frame apply runs each sync and its stage receiver `0x5430C4` runs, but no stage command 0x20/0x22 arrives. The next missing producer is analysed in E9868 (AP display commands the co-sim AP never sends). Open: [U] compare-already-passed semantics; [A] 1 MHz counter.
