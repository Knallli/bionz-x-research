# E9446 - ILCE-6700 co-sim M6f..M6i: with the touch-panel ids carried over, the real CP OptionInstall server answers request A (12 B, `+4 = 3`) and B; the LIF server start then faults on two more map-A gaps (blob `0x01250005`, LENS_DATA area items `0xFA0112`/`0xFA00AB`); with those carried over ([A], decoded readers) LIF runs and the real CP answers cmd 4 with the E9425 8-byte `{4, 0}` reply twice; the AP still stops at G1

Date: 2026-12-02. Scope: M6 cycles 6 to 9 (co-sim runs `m6f-r1`, `m6g-r1` stopped early, `m6h-r1`, `m6i-r1`; 2-s probe runs `m6g-p1`, `m6g-p2`, `m6g-p4`, `m6h-p1`; one standalone CP run `m6g-p3`). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation. Follows E9439 (its "cycle 6 (E9441)" is this record; E9441..E9445 were taken by the M0 lookahead agent). Claims C1980-C1984.

## 0. Answer

| Question | Answer |
| --- | --- |
| E9425 row: request A (`0x90280964` -> 12 B to `0x8277096F`, `u32[+4] == 1`) | **Answered by the real CP** in `m6f-r1` and `m6i-r1` [O]: AP pull #16, 12 B, `00 01 00 00 03 00 00 00 00 00 00 00` (bytes recovered by matching the AP pull SHA-256 against candidates). The `+4` word is **3, not 1** [O]; the AP consumed it and went on to request B (pull #17, `00 02 00 00 00 00 00 00 00 00 00 00`) and the third `0x90280964` row (byte 1 = 3, "set"), which gets no reply [O-neg]. Whether 3 is the retail value or a consequence of the [A] Backup is [U]. CP gates: `opt_rcv_ret`, `opt_reqA`, `opt_alloc_ret`, `opt_send_ret` 1 hit each (icount 11.996 G) [O]. |
| E9425 row: cmd 4 (`0x912503D0` -> 8 B `{4, 0}` to `0x811D619D`) | **Answered by the real CP** in `m6i-r1` [O]: the AP sent cmd 4 twice (requests #41 src `0x811D619E`, #46 src `0x811D61CF`); CP gates `lif_rcv_ret` 2 hits, `lif_handler` and `lif_reply` 1 hit each (icount 22,298,252,147 / 164 / 191); AP pulls #18 and #19 are 8 B `04 00 00 00 00 00 00 00` each [O]. |
| Other CP replies [O] | `0x909C07FD` (180 B, src `0x807A0029`) -> 12 B to `0x807A0029` (m6f, m6i); new in `m6i-r1`: AP request #48 `0x9004015E` len 0x18 src `0x803061CE` -> 16 B to `0x803061CE` (pull #20); pull #21 8 B `01 00 00 00 01 10 00 00` (destination not logged). |
| AP | **G1 once, G2 0 hits** in every run (m6f-r1 G1 icount 12,237,182,507; m6i-r1 identical) [O]; 1 `BUG` string (the wlan `DEBUG MODE` line), no Oops. Requests with a reply queue and no CP reply seen: `0x9101085C` (src `0x807B002B`), `0x916C0738` (src `0x807C0038`), `0x928708F7` (src `0x82C408AE`), `0x92F00962` (src `0x830A097D`), the third `0x90280964` row [O-neg in the pending-slot lines, I: candidates for the pre-G2 wait]. |
| LIF fault 1 (`m6g`, `g29a-tp-lif` Backup) [O] | QEMU `-d int`: `Data Abort` on CPU 2, DFSR `0x807` (WnR), DFAR `0x0` (`m6g-p2`). The CP abort frame (vector table at VBAR `0x128180`, data abort entry `0x1282F0`, common handler `0x1281D4` stores `r0..r12`, `sp_sys`, `lr_sys`, `lr_abt` at `sp_abt - 0x4C`; CPU 2 `sp_abt` = `0x01B13000` from the stack table read by `0x60DAD4`) read by the PC sampler (`m6g-p4`): **faulting PC `0x00A74668`** (`strb r1,[r0]`), `r0 = 0`, `r1 = 3`, `lr_sys = 0x00A74665`. `0xA74658` writes through the pointer `0xA2C2EC() = [0x01939B38]`, which `0x3D6104` (`InitializeLensDataArea`) leaves 0 when `0xBCCB2E(0x01250005)` fails. Item `0x01250005` is a 0x402-byte type-0xFF blob, absent from map A, present in map B [O, BK4 lookup]. |
| LIF fault 2 (`m6h`, `+0x01250005`) [O] | `lif_bk5_ok 0x3D61A2` hit, the same abort follows (`m6h-p1`: CPU 2 `lr_abt = 0x00A74668`, `-d int` DFAR 0). `0x3D6B18` -> `0x3D6BF8` reads the LENS_DATA area address `0x00FA0112` (u64) and size `0x00FA00AB` (u64, high word must be 0), translates the address through the window table `0x00CD0EE0` and needs size >= `0x86B8` (`0x88B8 - [0x00DD47BC]`, static `0x200`); both items are the all-ones sentinel in map A; map B: address `0x8_08000500` (CP VA `0x08000500`, inside `cp.dram`), size `0xB980` [O]. |
| With both fixed (`m6i-r1`) [O] | `lif_init`, `lif_start`, `lif_bk5_ok`, `lens_area_ok 0x3D6C8C`, `lif_task_entry` hit in order (icount 152.47 M .. 152.57 M); `em_exc_hdl` and the park loop 0 hits for 40 s; 61 peer pulls, 61 serve-pull SERVE lines, 0 refusals. |
| Standalone CP (`m6g-p3`, no link) | the CP sets its mode stacks (`0x60DAFC..0x60DB4C`) and then makes no further progress in 25 s wall (no exception logged), so the LIF fault is not reproducible without the AP link [O]. |

## 1. Inputs and runs [O]

| Item | Identity |
| --- | --- |
| Binary | `bins/m6d-6fb66407` (E9439), plugin `plugins/m6d-6fb66407/libpc_gate_trace.dylib` |
| Overlay tool | `a6700_cp_backup_overlay make-mapb --grow-block0` (opt-in, default off; committed in `841c699b`): when the rebuilt block 0 exceeds its span, grow it to the next 4 KiB and move later blocks unchanged. Basis: the CP chains BK4 blocks by `round4k(+0x18 + +0x1C)` (`cp_volume` `Header.span`, `FUN_00bcd774`/`FUN_00bcd804`), and record offsets are block-relative. Without the flag the `g29a-tp-lif` recipe reproduces `1644abac...` byte for byte. Tests `test_a6700_cp_backup_adam` 17 OK. |
| Backups [A] (base config E `3b6c1c4d...`) | `m6f`: `...-mapB-g29a-tp.bin` `af771cde...` (E9439 ids + 7 touch-panel ids); `m6g`: `...-g29a-tp-lif.bin` `1644abac35c00e4ec0f6ae11625a26db9b26168375417ff14b90a273580b649c` (+ `0x01250003/07/08/09`); `m6h`: `...-g29a-tp-lif-l5.bin` `48e2a57ec3f92a919c3370372b05baed398564c389ed00a3d907fa746712325c` (+ `0x01250005`, block 1 moved to `0xE5000`); `m6i`: `...-g29a-tp-lif-l5-ld.bin` `1390c6f8dd5f5b97ee4c67d446421682f9f1cb5207a692a2c3c43adccbcf374e` (+ `0xFA00AB`, `0xFA0112` sentinel -> in place). Every carried id has a decoded reader that the boot cannot pass without it. |
| Gates | `m6f_cp_gates.txt` `b9742ca5...`, `m6h_cp_gates.txt` `4f1151c6...` (+ `lif_bk5_fail 0x3D6172`, `lif_bk5_ok 0x3D61A2`, `lif_buf_user 0xA74658`), `m6i_cp_gates.txt` `ce7b0b0b...` (+ `lens_area_fail 0x3D6C5C`, `lens_area_ok 0x3D6C8C`, `lif_buf_ok 0xA74664`) |
| Co-sim runs | E9437 recipe (lockstep, quantum 1 ms, `cp-link-peer-pull`, `cp-link-serve-pull`, no Adam stub), 40-s budget, pair rungs `m6f`/`m6g`/`m6h`/`m6i` saved at `link-first-ap-publish` (cold: each Backup changes the identity). `m6f-r1`: `harness.json` `77ff7cd9...`, `cp/stderr.log` `55a30b65...`; `m6g-r1`: stopped by its owner after `em_exc_hdl` (`cp/stderr.log` `e2e4d4b7...`); `m6h-r1` (harness 543): `harness.json` `693001f9...`, verdict `budget`, harness `pass`; `m6i-r1` (harness 6675): `harness.json` `80fe4131...`, `cp/stderr.log` `1f59aa21...`, `ap/model.log` `0323c5c9...`, `cp/pc_gates.log` `6cf7b9df...`, verdict `budget`, harness `fail` only on `ap-first-publish` (as E9412) |
| Probe runs (2-s budget) | `m6g-p1` (per-core records `0x019E9580..`, uninformative), `m6g-p2` (`--trace-int`, `cp/qemu.log` `f1d05596...`), `m6g-p4` (CPU 2 abort frame, `cp/stderr.log` `8059ccff...`), `m6h-p1` (harness 6021; abort and undef frames of all four CPUs + `--trace-int`, `cp/stderr.log` `8b996a02...`) |
| Processes | every harness tree ended by budget or its owner; `ps` shows none afterwards |

## 2. Limits

- Reply bytes come from SHA-256 matches of the AP pull lines against enumerated candidates; pulls #1..#15 and #20 did not match a small-value candidate and stay [U].
- The abort frame read uses the firmware's own frame layout (static decode of `0x1281D4`) and the stack table; one frame per CPU, read at the first sample (guest 0.5 s).
- All Backups are [A] inputs (E9233: no CP code selects the block). `--grow-block0` moves map B by 0x1000 in the file; the CP walks the chain by size words, so no CP read depends on the old offset [I].
- The LENS_DATA area `0x08000500..+0xB980` is taken from map B; what else the retail CP keeps there is [U].

## 3. Next boundary

Decode which AP thread waits before G2 in co-sim: the unanswered requests with reply queues (`0x9101085C`, `0x916C0738`, `0x928708F7`, `0x92F00962`, the `0x90280964` "set" row) against the CP servers of those queues (static), then one co-sim run on the `m6i` rung.

## 4. Commands

```text
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --arch arm --space vaddr --addr 0x128180   # also 0x1281C0, 0x1282C4, 0x60DAB0 (arm); 0xA7461E, 0xA2C27C, 0x3D6104, 0x3D6B18, 0x3D6BF8, 0x3D6D74, 0xBCCB2E (thumb)
venv/bin/python -m tools.research.a6700_cp_backup_overlay make-mapb --base .../Backup-caminit-overlay-6c7b-mapB.bin --ids <E9439 ids>,0x1250003,0x1250007,0x1250008,0x1250009,0x1250005,0xfa00ab,0xfa0112 --grow-block0 --out .../Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld.bin
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/m6i-r1 ... (E9437 recipe, --backup ...-l5-ld.bin, --gates gates/m6i_cp_gates.txt) --pair-save m6i --snapshot-on link-first-ap-publish
# probes: --budget 2 --cp-pc-sample-probe 0x1b12fb4;...;0x1b12ff0 (m6g-p4) ; --trace-int (m6g-p2, m6h-p1)
python3 (inline): SHA-256 candidate match of a6700-pull DONE lines; BK4 lookups of 0x0125xxxx and 0x00FA00AB/0x00FA0112 in map A / map B
```
