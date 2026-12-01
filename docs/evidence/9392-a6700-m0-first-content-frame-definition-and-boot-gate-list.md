# E9392 - ILCE-6700 M0: "first UI content frame" defined and measured (per-draw scanout log), and the appFw `sequence_boot::run_i` gate list

Date: 2026-12-02. Scope: milestone M0 of the A6400-vs-A6700 approach review. Static analysis (Ghidra MCP `a6700-appfw-full`, program `/appFw.so`, read-only; no rename, no save) plus a QEMU source change that compiles (private build `~/qemu-a6700-build/m0`). **No QEMU run was made** (this agent holds no run slot), so nothing here is a runtime receipt. Labels: **[O]** observed in decompile/bytes/build output, **[I]** inference, **[A]** assumption, **[U]** unknown.

## 1. The F20 tap already existed; what M0 added

- [O] The E9253 design was implemented by E9271 (`display-scanout=on`, `scanout-dir`, raw+JSON snapshot per accepted GPE draw, at most `scanout-max-frames`). The map text "design accepted, not implemented" for F20 was stale.
- [O] Gap: no record of draws beyond the frame limit, no clear/non-clear flag, no runner integration. M0 adds, in `sony-a6700.c` (`a6700_scanout_record`, called from `a6700_scanout_draw` for every accepted draw), a log-only line per draw in `<scanout-dir>/draws.jsonl`: `seq`, `gpe`, `draw_count`, `surface`, window geometry, `op`, `kind`, destination rectangle, `clear`, `changed`, `all_zero`, `uniform`, `nonzero_pixels`, window `sha256`, `guest_time_ns`. File created with exclusive mode (never overwrites), flushed per line, capped at 65,536 lines. Read-only guest access (`address_space_rw` read), no MMIO/IRQ/DMA/guest write; default off with the existing `display-scanout` property. `tools/research/a6700_scanout.py` summarises it; `tools/research/a6700_run.py --scanout [--scanout-png]` adds `<rundir>/scanout` and a `scanout` block to `summary.json` (`draws_logged`, `clear_draws`, `non_clear_draws`, `changed_draws`, `distinct_window_hashes`, `content_frame_reached`, `first_non_clear_draw`, `first_content_draw`, `last_draw`).
- Definition (measurement rule on guest DRAM bytes [I], not a compatibility claim, map H15): a **content draw** is a draw with `clear == false` (not a whole-window fill) that leaves a window with `uniform == false`. "First UI content frame" = first content draw, with draw count and window SHA-256. The tap's own `is_content` (non-zero, draw count >= 2) stays as a second, weaker flag in the snapshot receipt.
- [O] Build: `sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/m0` compiles `sony-a6700.c` (0 warnings; binary `~/qemu-a6700-build/m0/qemu-10.0.0/build/qemu-system-aarch64`, built from the working tree that also carried other agents' uncommitted hunks). Tests: `tests.test_a6700_scanout`, `tests.test_a6700_run` pass (summariser rules and missing-log fail-closed only).

## 2. Gate list: what `model::sequence_boot::run_i` needs

Addresses are Ghidra addresses of `/appFw.so` (ELF VA + 0x100000). The sequence runs on thread `SeqQueueCommon` (E9352) and is a straight line of synchronous infra calls. [O] Every failure takes the `SEQUENCE FATAL ERROR` path (log, `usleep(100000)`, return), so a missing reply either blocks the thread (no timeout, E9352) or ends the sequence.

Structure [O]: entry `FUN_03330fd8` calls `run_i` = `FUN_0332dfa4`, then sets the global app-model flag (`FUN_03237150`, mutex+condvar `DAT_139bf6f0`, the flag that `model::model_future::wait` `FUN_03237d14` waits on), mounts `/usr/data/lut` (`/dev/nflasha30`) and `/usr/data/gridline` (`/dev/nflasha6`) conditionally. `run_i` queues four async sub-sequences on the sequence executor (`FUN_0332d910` -> `FUN_0358ec24`) and awaits their completion events with `i_sequence::await` (`FUN_0332dc28`, `FUN_0332de04`).

| # | Step (function, run_i order) | What it does | Service / qid | CP reply needed | Status |
| --- | --- | --- | --- | --- | --- |
| 0 | `FUN_0332d910(FUN_0332c780)` license_get_i (async) | licence/sig.txt, model writes `0x1a75..` | AP-local file/model; `FUN_035a7344/7444/7724/76e4/0b04` | none seen | [U] not decoded further; it is the LAST await (`FUN_0332de04`), so run_i cannot return before it ends |
| 1 | date/time `FUN_0371bc40/c21c/c2e8` | boot-time sanity | libc, AP-local | none | [O] |
| 2 | `FUN_03597164` -> `create_get_server_info` `FUN_035c1fec` | WOLE-mode server info (`get_server_info`, line 0x145) | [U] qid not extracted | [U] | [U] |
| 3 | `FUN_035a5244` x10 -> `set_battery_level_option` `FUN_03664590`, args {3,0} {5,0x18} {0xb,2} {0xc,2} {0xf,2} {0x10,2} {0x11,2} {0x12,2} {0x19,0x6a} {0x1a,0x6a}; then `FUN_03593c84`, `FUN_035a5584` set_fan_mode `FUN_03667818` | battery/power option set (lines 0x17c..0x23b) | qid not extracted (43 KB function, indirect) | [U] | [U] |
| 4 | `FUN_035a5884` `FUN_03667f44` set_battery_level_option_multi_for_movie_format; `FUN_035a55c4/5644/5684/56c4` (`0x80920860`, `0x809243d8`, `0x80924223`, `0x809245dc`), `FUN_035a5704` mss_add_request_apo, `FUN_035a5784`, `FUN_035a5404` (`0x80924220`), `FUN_035a5804` power_save_timer_set, `FUN_035a5844` | power/UPM-family requests | `0x8092xxxx`, bit 31 only = AP-local per the E9215 rule [I] | none (AP-local server) | [I] same family as the E9215/E9216 AP-local rows; server identity [U] |
| 5 | `FUN_03597d84` set_buspower_setting, `FUN_035a4bc4` set_sircs_event_sw (`0x807d0035`), `FUN_035961c4` | bus power, SIRCS | `0x807d0035` AP-local | none | [O] qid, [U] server |
| 6 | **`FUN_03594a44` -> vdf_srvc_set_timecode `FUN_035b14a8`** | VDF set time code | `0x9059000e` CP-bound | 36-byte reply, status 0 (CP `VdfSrvcCmdSetTimeCode`) | [O] E9352; answered by opt-in `cp-vdf-timecode` ([A] reply wire) |
| 7 | `FUN_03594844/4884/48c4/4a04/4944` (`FUN_035b111c/117c/11dc/141c/12cc`) | VDF/infra setters; `FUN_035b141c` sends to `0x9059000e` | `0x9059000e` for 141c; others [U] | [U] | [U] |
| 8 | `FUN_035a4d24` set_touch_direction, `FUN_035a4ca4` set_touch_sensitivity (`0x807b002b`) | touch panel | AP-local | none | [O] qid |
| 9 | `FUN_035949c4` (`0x200d/0x160`), `FUN_03594984` (`0x200d/0x165`, `0x92840747`, reply 12 B), `FUN_03594344` (`0x200d/0x150`, 20 B) | ADF system setters | `0x92840747` for 4984 | 12-byte reply status (4984); others queued sends [U] | [I] 4984 is a sibling of the answered `cp-adf-svc9284` rows; exact cmd/row match [U] |
| 10 | `FUN_03595784` hdmi_set_definition_hd, `FUN_03595604` hdmi_init_resolution, `FUN_03595644` (cmd 0x117) | HDMI infra | `0x909a015a` CP-bound, cmds 0x10a/0x101/0x117, reply default `0xefffffff` | status word (`FUN_035abd44`) | [I] `cp-adf-svc909a`/`-0127` exist for some cmds; 0x10a/0x101/0x117 not verified against them |
| 11 | `FUN_035a7224` `FUN_0366e680` | AP-local table update under mutex | AP-local | none | [O] |
| 12 | `FUN_03595384` adf_sys_set_path, `FUN_035953c4` adf_sys_set_beep_volume | ADF path / beep volume (cmd 0x32a / 0x347) | `0x92840747` CP-bound, len 10, reply 12 B | status (`FUN_035aada8`) | [O] senders; [I] related to E9347/E9362 rows |
| 13 | async `adf_set_volume_i` `FUN_03328b84` (`FUN_03595244`) | SET_VOLUME cmd 0x0330 | `0x92840747` | 12 B status 0 (E9347) | [O] `cp-adf-svc0330` |
| 14 | async `adf_get_func_i` `FUN_0332b1ec` (`FUN_03595004`, `FUN_0359f944`) | ADF function table to model ids `0x11ad/0x11ae/0x99d/0x99e/0x967..` | CP-bound [I] | **data-returning** (function info) | [U] this is the data reply behind the head-28 `0x033f` row family; E9356/E9362 payload at risk |
| 15 | async `regist_beep_signals_i` `FUN_0332c2bc` (`FUN_03595344`, `FUN_0332bfc0` x18, `FUN_0332b710`) | 18 beep signal registrations, system sound files `/usr/share/avsystemsound/*.bin` | `SYS_GET_SYSTEM_SOUND_ADDRESS` `0x92840747` cmd 0x033f [O E9356] | 8 bytes from CP RAM + status | [U] value (E9362 zero payload is [A]) |
| 16 | `FUN_035961c4`.. `FUN_03595b84` (`FUN_035ba268`, `0x92840747` cmd 0x32b), `FUN_03596684` (`FUN_035b72ec`, `0x912f0335`, 24 B) , `FUN_03598664` (`FUN_035d0d14`, `0x91170319` send-only) | misc ADF / digital level / send-only | CP-bound | 0x32b: 12 B status; 0x912f0335: data-returning ([U] value); 0x91170319: none | [I] |
| 17 | `FUN_0359ad44/ad84` (`0x90030001` send-only, cmds 0x4051/0x40c5), `FUN_0359b104/b144` set_eye_af_mode / set_face_detection, `FUN_03599c04`, `FUN_0359f6a4` (dmm_get_unit_size, AP-local DMM), `FUN_0359c404/dcc4`, `FUN_035a8124/8164` | imaging mode setters (AF/face/eye), unit size, dev settings | `0x90030001` CP-bound send-only; others [U] | none for send-only | [I] qids [U] for the rest |
| 18 | `FUN_0359d644` set_release_lock, `FUN_035955c4` adf_set_mic_directivity (`FUN_035b3e68`) | release lock, mic directivity (line 0x82f) | [U] | [U] | [U] |
| 19 | `FUN_0332dc28(...)` await 4 events, `FUN_0332de04(license_get_i)` | run_i end | none | n/a | [O] |

Counts [O]: 52 wrapper/detail pairs resolved; 11 detail functions have an extracted constant qid; CP-bound (qid bit 28 set) senders seen: `0x9059000e`, `0x92840747`, `0x909a015a`, `0x912f0335`, `0x91170319`, `0x90030001`; AP-local (bit 31 only): `0x8092xxxx`, `0x807b002b`, `0x807d0035`.

## 3. Analog of A6400 `DefRootView`/`CheckerBootState`

- [O-neg] `appFw.so` (A6700) contains no `DefRootView`, `CheckerBoot*`, `RootView` or boot-state-checker string (Ghidra string search, 0 hits). The A6700 UI is the monolithic UIBiz appFw (`model::`, `view::create_screen` `FUN_01a453d4` virtual, vtable slot at `0x49faca8`, `100_view/cons/*` sources), not `viewUnified2.so` + `libObj` checkers. The A6400 gate has therefore **no named A6700 analogue** and must not be assumed to be `run_i`.
- [O] Facts that bound the gate: (a) the frame loop (`FUN_01a0ca5c`) has no boot-flag gate on its first draw (`appfw-gui-gate`, `frame-loop-readiness`), and a clear draw already happens, so `run_i` completion is not what releases the first clear; (b) `run_i` writes model values and notifies them (`FUN_0371810c(model,id,...)` + `FUN_02e0d52c(id)`, e.g. ids `0x195`, `0x598`, `0x11ad`, `0x1a75..`), which is the only channel from the boot sequence to widgets that was found; (c) the sequence end sets a global model flag (`FUN_03237150`).
- [U] Which model ids / events the first view (`view::create_screen` caller) needs, and whether it waits on the `FUN_03237150` flag. Callers of the virtual `create_screen` are invisible to xrefs (H24).

## 4. Prepared validation run (for a slot holder; not run)

Flag-off control, then flag-on, both observer-free (no gdbstub, no HMP), same machine options as the current best AP-only set `<OPTS>` (E9349 `l3-on` set plus whatever the holder's current opt-ins are):

```
Q=~/qemu-a6700-build/m0/qemu-10.0.0/build/qemu-system-aarch64
# control: tap off, ring head and last UART line are the regression reference
QBIN=$Q venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/m0-off --machine-opts "<OPTS>" --stall-after 60 --max-wall 200
# flag on: log-only tap, draws.jsonl + PNGs in the summary
QBIN=$Q venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/m0-on  --machine-opts "<OPTS>" --stall-after 60 --max-wall 200 --scanout --scanout-png
```

Acceptance: (1) `m0-on` UART last line and ring head equal `m0-off` (tap changes no guest state); (2) `m0-on/summary.json` `scanout.draws_logged >= 1`, `scanout.clear_draws == 1`, `scanout.non_clear_draws == 0`, `content_frame_reached == false` at today's frontier; the first record's `sha256` equals the E9271 `34c69899...` (all-zero 640x480 rgba4444) if the boot reaches draw 1; (3) `draws.jsonl` raw SHA of draw #1 equals the snapshot receipt's `raw_sha256`. `a6700_run` honours the `QBIN` environment variable (`_qemu_binary()`) [O].

## 5. Limits and next boundary

No run, so draw counts above are design/expected values, not receipts. Detail functions outside the 11 listed have no extracted qid; the reply data for steps 2, 3, 7, 9, 14-18 is [U]. Next boundary: (1) run the pair in section 4; (2) single missing fact for the gate: the model ids / events the first screen needs (Section 3 [U]); cheapest ways: runtime read of which model ids `run_i` notifies before the first content draw (log-only `FUN_02e0d52c` call trace via `ap-send-trace`-style hook is not available; use the tap's `first_non_clear_draw` timestamp against UART `[SEQ]` lines), or static decode of the vtable at `0x49fac20` owner and its constructor.
