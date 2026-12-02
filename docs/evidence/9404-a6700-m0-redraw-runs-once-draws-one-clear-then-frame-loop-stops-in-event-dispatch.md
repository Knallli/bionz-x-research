# E9404 - ILCE-6700 M0: the frame redraw `FUN_01a0bb94` runs exactly once and submits the single clear draw; the frame loop then stops inside the event dispatch (after the poll of iteration 4), with the CP seq row `0x033f` unanswered

Date: 2026-12-02. Scope: measurement on the critical path (M0), answering one question: after G7b, why is nothing drawn? Observer-free runctl runs on build rc5 (no gdbstub, no `-S`, no HMP, no single-stepping, no PC sampler), log-only PC-gate plugin with `icount=on`. Slot 2 only. Static work was limited to choosing gate addresses (read-only Ghidra MCP on `/appFw.so`). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Identities

| Item | Value |
| --- | --- |
| QEMU | `~/qemu-a6700-build/rc5/qemu-10.0.0/build/qemu-system-aarch64`, SHA-256 `579a1d21a062f81b3eddfc6f09acf05bdd0877d818e35d2856eccb635118528e` (as E9399; recorded as `qemu_sha256` in each `summary.json`) |
| Plugin | `artifacts/a6700-boot/plugins/rc5/libpc_gate_trace.dylib`, SHA-256 `80b10a57be2e2bd061f3eff1300cd6d3cad766117a85c0b2617d3ed99f2f8825` (`icount=on`) |
| Gate files | `artifacts/a6700-boot/gates/m0_g8_gates.txt` SHA-256 `b528ababdaa03d6fa3a05fde584b1efa5abec74eab6a1b9c96cb31e5241ddc16` (G1..G7b of E9401 plus G8, G8a..G8e); `m0_g8b_gates.txt` `930428aabfa7f772b5f748e81d7da41b79164c035147635e6fbc80c76e72953c` (adds L1..L6); `m0_g8c_gates.txt` `1ddf525dd702bcd372dbb50ae8be9fee1886186234ca402ac42447d5f6c68db5` (adds D1..D7). Module `appFw.so` `e65fd595...0b9ef` (ILCE-6700 2.00), gates are module-relative (ELF VA, Ghidra address minus `0x100000`), 16 signature bytes each, same method as E9401 |
| AP inputs | machine options `artifacts/a6700-boot/h28-base-opts.txt` (`43c26a95...`), eMMC `emmc-full-live2.img` (`155f0afe...`, fresh qcow2 overlay per run), driver `artifacts/a6700-boot/rc-acc-run.sh` |
| Runs | `artifacts/a6700-boot/e9404-r1` and `-r2` (gate file `m0_g8`), `-r3` (`m0_g8b`), `-r4` (`m0_g8c`); git-ignored |

## 2. Gates chosen (Ghidra MCP, no deep decoding) [O for the call graph, I for roles]

- `FUN_01a0bb94` (redraw, 176 B, one caller: the frame loop `FUN_01a0ca5c`). Its 13 direct callees are PLT stubs and helpers into the graphics-engine library. Gated: `isFrameDelay` `0x0186c4b0`, `processCommands` `0x0186bde0`, `updateFrame` `0x0186bed0`, `notifyDraw` `0x0186bc90`, `drawFramebuffer` `0x0186c260` (names are Ghidra's import names; the stubs are `adrp/ldr/add/br`).
- Frame loop internals (from the `FUN_01a0ca5c` decompile): `FUN_036721e0` (L1, loop top, before each poll), `FUN_01a0c5b0` (L2, timed receive inside the poll `FUN_01a0c904`), `FUN_01a0c6e0` (L3, end of the poll), `FUN_01a0b6b0` (L4, 25 ms tick clock read), `FUN_01a0ca18` (L5, per-frame mode, entry to the redraw timing), `FUN_03717858` (L6, end of an iteration).
- Dispatchers after a poll that returned a message: `FUN_027d1584` (D1 `process_event`), `FUN_027d20b0` (D2), `FUN_027d230c` (D3 direct key), `FUN_027d24ac` (D4), `FUN_027d2568` (D5), `FUN_027d24e4` (D6), `FUN_01a08a28` (D7 key filter).
- The AP-side GPE submit was **not** gated by a kernel symbol: the draw is observed at the model, `a6700-gpe0: CMF doorbell` and `draw #N` lines in `model.log` and the scanout tap, plus `drawFramebuffer` on the appFw side. A kernel or module symbol of the submit path was not looked up [U].

## 3. Results

### 3.1 Gate table (run 1; run 2 identical in hits and first/last icount; icount = plugin counter)

| Gate | Hits | First icount | Last icount |
| --- | --- | --- | --- |
| G1 frame loop | 1 | 11,589,964,093 | same |
| G2 msg poll | 4 | 13,392,392,752 | 13,564,907,912 |
| G3 first screen req | 1 | 13,392,581,303 | same |
| G7 open_screen_i | 1 | 13,392,581,915 | same |
| G4 open_screen_ii | 1 | 13,392,581,995 | same |
| G5 controller ctor | 1 | 13,392,582,041 | same |
| G6 boot presenter | 1 | 13,469,495,096 | same |
| G6b create_screen | 1 | 13,519,526,734 | same |
| G7b post open | 1 | 13,525,250,579 | same |
| **G8 redraw `FUN_01a0bb94`** | **1** | **13,539,664,270** | same |
| G8b processCommands | 1 | 13,539,874,027 | same |
| G8a isFrameDelay | 10 | 13,539,998,122 | 13,540,008,616 |
| G8c updateFrame | 10 | 13,540,000,517 | 13,540,008,642 |
| G8e notifyDraw | 1 | 13,540,179,372 | same |
| G8d drawFramebuffer | 1 | 13,540,203,017 | same |

- [O] 15/15 gates hit. Every gate fires once or a bounded number of times and **nothing fires after icount 13,564,931,803** (the run ends at guest 120 s, icount about 15.75 G): the AP frame work stops about 0.025 G instructions after the redraw. The hit counts are 1 for the redraw and its draw callees (`processCommands`, `notifyDraw`, `drawFramebuffer`), 10 each for `isFrameDelay` and `updateFrame` (one burst inside the single redraw, icounts 13,539,998,122..13,540,008,642).
- [O] Order inside the redraw: `processCommands` -> `isFrameDelay` -> `updateFrame` -> (burst) -> `notifyDraw` -> `drawFramebuffer`. `drawFramebuffer` is reached at icount 13,540,203,017, which is about 0.54 M instructions after the redraw entry.

### 3.2 Frame-loop internals (runs 3 and 4; the shared gates repeat run 1 exactly)

| Gate | Hits | First icount | Last icount |
| --- | --- | --- | --- |
| L1 loop top `FUN_036721e0` | 4 | 13,392,388,584 | 13,564,903,683 |
| L2 poll core `FUN_01a0c5b0` | 5 | 13,392,395,494 | 13,564,910,722 |
| L3 poll post `FUN_01a0c6e0` | 4 | 13,392,411,775 | 13,564,925,496 |
| L4 tick clock `FUN_01a0b6b0` | 2 | 13,392,357,533 | 13,539,660,875 |
| L5 mode `FUN_01a0ca18` | 3 | 13,539,660,863 | 13,564,890,249 |
| L6 tail `FUN_03717858` | 3 | 13,554,593,900 | 13,564,890,274 |
| D1 process_event `FUN_027d1584` | 3 | 13,529,704,863 | 13,564,931,803 |
| D2 `FUN_027d20b0` | 2 | 13,529,665,749 | 13,564,925,550 |
| D3 direct key `FUN_027d230c` | 1 | 13,554,709,468 | same |
| D7 key filter `FUN_01a08a28` | 1 | 13,554,708,123 | same |
| D5 `FUN_027d2568`, D6 `FUN_027d24e4` | 0 | - | - |
| D4 `FUN_027d24ac` | 12 | 4,510,961,734 | 14,015,686,083 |

- [O] The loop top (L1) runs 4 times and the poll returns 4 times (L3). L5 and L6 run 3 times, the redraw once (it runs on iteration 3 at icount 13,539,66x M, right after L5). **The 4th iteration reaches L1, G2, L2, L3 (13,564,925,496), then D2 (13,564,925,550) and D1 `process_event` (13,564,931,803), and never reaches L5 or L6.** [I] The loop thread stops inside the message dispatch of the 4th iteration (D2/D1 or their callees), so the 25 ms tick (`0x62f5` us) never gives a second redraw.
- [O-neg] D4 (`FUN_027d24ac`) has hits from icount 4.5 G, long before the appFw loop exists (G1 is at 11.59 G): its 16-byte signature `fd7bbea9fd030091f35301a9f30300aa` is a common prologue, so D4 matches another function. **D4 is not a valid gate**, its row is kept as a failed receipt.
- [O-neg] The pairs are not bit-exact at budget end: run 1 ended at icount 15,740,806,496, run 2 at 15,752,635,234 (same verdict `budget`, guest 120,000,000,000 ns). Runs 3 and 4 (different gate files) both ended at 15,753,787,831. All gate hit counts and first/last icounts are equal in run 1 and run 2 (checked per gate). The E9399 determinism statement covered budget ends of 8 s and 60 s; for 120 s with this gate file the end icount differs between two runs [O], cause not analysed [U].

### 3.3 Scanout, GPE and the CP exchange [O]

- `scanout/draws.jsonl` has **1** line in all four runs (identical SHA-256 `4431784caa31dd1a...` of the file): seq 0, op `0xe1`, `fill16`, 640x480 at PA `0x38fb4100`, `clear=true`, `all_zero=true`, window SHA `34c69899...3b3f`, guest 27,451,371,072 ns. `model.log` (identical in count over all four runs): 2 lines `a6700-gpe0: CMF doorbell <- 0x1`, then `draw #1 fill16 op=0xe1 640x480 dst=0x38fb4100`. No further `draw #N`.
- [I] The single clear is the output of the single redraw: `drawFramebuffer` (icount 13.5402 G) is the only redraw-path call after which a GPE doorbell can be expected, and the guest time of the draw (27.451 s) lies 0.35 s after G7 (27.097 s, E9399). The icount-to-guest-time link is by bracket, not by a per-hit guest time [A].
- [O] After the draw the AP exchanges with the CP model: OSD `0x2001` request and reply, ICDT resolve, a DMA TX of 0x140000 bytes into the CP shadow, OSD `0x2002` (fire-and-forget), ADF `0x016a` panelevf device info, ADF async `0x1118`, ADF status rows (`0x014c`, `0x013d`), hdmi/volume rows. [O] The log ends with the **cp-seq TRIPWIRE** (`model.log` line 811 of run 1, same line in all runs): `dst=0x92840747 len=8 src=0x81cf61d1 w0=0x033f200d` is not the modelled `adf_set_hdmi_format 0x032f` row: no ack, no reply, the request stays queued at ring head 28 (E9356/C990 names this word `MSG_ID_INFRABB_ADF_SYS_GET_SYSTEM_SOUND_ADDRESS`). After it the CP heartbeat shows `acks 152`, `refused 56`, `trips 56` at virtual t = 115 s: later AP messages keep arriving behind the stuck head and are refused.
- [O] From guest about 30 s the AP is nearly idle (`runctl.jsonl`: windows 3..10 have 152..155 M instructions per 10 s, 94 to 98 % idle polls), at the end all four vCPUs are in `cpu_do_idle` `0xffffff8008097988` (the wfi loop, E9337/E9340 label for this address). The verdict is `budget` (exit 11), not `idle`, because 155 M per 10 s is above the default 50 M per 5 s window threshold (E9399 proposal of 100 M per 5 s would have classified it as idle) [O, threshold from E9399].

## 4. Answer to the question

After G7b the boot screen is built (E9402), and then:

1. **The redraw `FUN_01a0bb94` runs, exactly once** (icount 13,539,664,270, vCPU 1), on the third loop iteration after the 25 ms tick elapsed. **Excluding (a) in its strong form.** [O]
2. It **reaches the GPE draw submit**: `processCommands`, `updateFrame`, `notifyDraw` and `drawFramebuffer` are all called, and the model shows two CMF doorbells and one `draw #1` (the clear). It is not a path that skips drawing at a branch (b is not supported): the one redraw produces the one clear and nothing else was submitted by the AP [O]. Whether that redraw could have drawn widget content (it ran before the 42 sub-presenters have model data) [U].
3. **(c) is not supported**: the GPE model executed what was submitted (2 doorbells, 1 draw) and no later submit exists to be dropped [O]. The scanout tap logs the draw it executed.
4. **What is observed instead of a second redraw (verdict, variant of (a))**: the loop thread does not return from the event dispatch of its 4th iteration (D2 `FUN_027d20b0` and D1 `process_event` entered at icount 13,564,925,550 and 13,564,931,803, no L5/L6, no further gate hit until the 120 s guest budget ends). The CP side stops at the same time on an unmodelled reply-required row: ring head 28 `0x92840747` cmd `0x033f` from sender queue `0x81cf61d1` is tripped and left unanswered, followed by refused traffic. All four vCPUs end in `cpu_do_idle` (no runnable thread) [O].
5. [I] The most direct reading is that the loop thread blocks on a reply of that CP request, so no second redraw happens and the content frame never comes. **It is a model/CP-data condition (an unmodelled CP reply), not a timer and not an AP device**: the AP idle is a software wait (wake-up event missing) [I]. The two facts are correlated in the guest run, not tied by decode: that sender queue `0x81cf61d1` belongs to the frame-loop thread, and that this thread's wait is the 4th-iteration dispatch, is not decoded [U]. The event type of the 4th poll and which D1 callee blocks are [U].

## 5. Limits

- No guest time per gate (plugin counter only, as E9399 3.1); the one guest time is the scanout draw. User-space waiting PCs of the loop thread are not observable in runctl (`wait_pcs` is the kernel idle).
- Redraw callees are PLT stubs: the gate shows the call, not the library function that did the work; the draw submit kernel/driver symbol was not located.
- One configuration (h28 opts, CP link default as the runner builds it, 120 s budget); no flag-off control for the CP model options.
- D4 invalid (shared prologue); sig_miss counts are in each `pc_gates.log` and were not analysed.

## 6. Repeatability and next boundary

- Runs 1 and 2 (same gate file): all 15 gates equal in hits and first/last icount, scanout file equal, `model.log` doorbell and draw lines equal; end icount differs (3.2). Runs 3 and 4 add gates and reproduce the shared gates exactly.
- Next boundary (one measurement): gate the callees of `process_event` `FUN_027d1584` and the controller handlers it forwards to (vfunc `+0x78/+0x80/+0x88`) and the unmodelled `0x033f` consumer on the AP side, to name the blocking call of the 4th iteration, and decide whether to model `GET_SYSTEM_SOUND_ADDRESS` (C990) under the contract rules (reply-required: a decoded driver contract first, no canned zero).

## 7. Commands

```text
# rc-acc-run.sh sets QBIN (rc5, 579a1d21...), A6700_EMMC (absolute emmc-full-live2.img), --machine-opts "$(cat h28-base-opts.txt)", --max-wall 1800
sh artifacts/a6700-boot/rc-acc-run.sh e9404-r1 --gates artifacts/a6700-boot/gates/m0_g8_gates.txt  --scanout --budget 120 --idle 10   # exit 11 budget
sh artifacts/a6700-boot/rc-acc-run.sh e9404-r2 --gates artifacts/a6700-boot/gates/m0_g8_gates.txt  --scanout --budget 120 --idle 10   # exit 11 budget
sh artifacts/a6700-boot/rc-acc-run.sh e9404-r3 --gates artifacts/a6700-boot/gates/m0_g8b_gates.txt --scanout --budget 120 --idle 10
sh artifacts/a6700-boot/rc-acc-run.sh e9404-r4 --gates artifacts/a6700-boot/gates/m0_g8c_gates.txt --scanout --budget 120 --idle 10
```

Ghidra MCP (read-only): `get_functions(0x01a0bb94, callees/callers)`, `get_functions(0x01a0ca5c, decompiled_code)`, `get_functions(0x01a0c904, decompiled_code)`, `read_memory` of the gate prologues. Processes: my QEMUs (one per run, runner parent) ended by the runner (`QEMU terminated`); no QEMU of mine remained after the last run (`ps`).
