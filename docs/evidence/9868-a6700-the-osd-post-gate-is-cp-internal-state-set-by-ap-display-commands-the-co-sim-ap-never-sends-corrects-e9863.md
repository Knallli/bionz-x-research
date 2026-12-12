# E9868 — Static analysis of the OSD post gate: the gap is CP-internal state set by AP commands the co-sim AP never sends (`vdf_set_panel_out` -> `SetOutSel` `0x6CFA8C` through `0x1F98C8`, then `vdf_set_osd_layout`, `vdf_update_yuv`); a second gap is that the OsdPinIF notify `0x566B08` never runs; no receiver of queues `0x92900779..7C` was found; corrects E9863 (`0x6C746A` does not take the defer branch `0x6C7624`)

**Date:** 2026-12-12 · **Round:** E9868 · **Type:** static analysis over existing run data (`e9866-m2-vph-timing-130k`, `e9860`; no new run) · **Repo:** research

## Question

After E9866 the frame apply runs 2756 times per window, but the OSD stage post `0xBA525A` and the GO `0xB44A36` still never run. Why does nothing get posted per output slot, and which input is missing?

## Inputs and tools

- Image `cpapp-b.bin` (VA = file offset + `0x108000`), Capstone decode, gate log `cp/pc_gates.log.gz`, `a6700_trace never-ran|sends`, `a6700_refs who|vcalls`, `a6700_binsearch consts`. Helper scripts kept under `notes/e9868/scripts/` (`vt_dump.py`, `long_vt.py`, `acc_slots.py`, `msg_table.py`, `rd.py`, `find_word.py`; git-ignored). Run data: e9866 (CP, epochs 38016..130000) and e9860.

## Correction to E9863

- [O] E9863 stated that in e9860 the owner compare at `0x6C750C` -> `0x6C7552` "takes `0x6C7624` (no post)". That is wrong. In e9866: `0x6C746A` x3, `0x6C7552` (compare passed) x3, `0x6C7624` NEVER, `0x6C7632` x3, `0x6C7666` x3, reply `0x6C7686` x3; gates `E9644_DPEXEC` 3, `E9644_DP_DEFER` 0, `E9644_DP_REPLY` 3 (r2 = 0, status 0). e9860 has the same counts. The stop is after the compare, at `IsOutSel` (below). The statement is marked superseded in the E9863 record (dated note), and no map claim repeats it.

## Q1: why `SetPanelReverse` `0x6C746A` posts nothing

- [O] Compare: request = `sb->vt[0x34]` = [inner+0x10] & `0xFFFFFF`; owner = `fb->vt[0xA0]` = S+4 & `0xFFFFFF` (slot `0x6CF124`). Modular compare: request > owner (difference <= `0x800000`) -> defer `0x6C7624`; request <= owner continues `0x6C7552` (matches E9643/C9276; equality continues). The owner source is MTG VFC2 `0xF5411484`; the `cp-vph-pnl-frame` model makes owner >= request, so no defer. The two values were not recorded (the DPEXEC gate has registers only); only the outcome request <= owner is [O].
- [O] After `0x6C7552`: the mask test `0x1F5E8C` passes (`0x6C75B2` x3), then `0x6C75BA..0x6C75C4`: `fb->vt[0x40C](fb, 0x100)` must return 1, else `bne 0x6C7632` -> `0x6C7666` -> reply `0x6C73F6`. `0x6C75C6`, `0x6C7604`, `0x6C7640`, `0x6C7660` NEVER (e9866 and e9860).
- [O] `vt+0x40C` is slot 259 of `VDF::SubsystemAccessor` (vtable `0xD06C04`, 577 slots) = `IsOutSel(mask)` at `0x6CFA9E`: w = [[fb+8]+0x70]; mask `0x100` is true iff (w & 0xFF) == 1, or (w & 0xFF) == 4 and (w & 0x100); masks 1..8 compare the low byte; `0x200/0x400/0x800` like `0x100`. Companion slots: +0x3FC get [+0x6C], +0x400 set [+0x6C], +0x404 get [+0x70], +0x408 `SetOutSel(v)` `0x6CFA8C` (bits `0xFF00` in v are OR-ed into the old word, otherwise overwritten), +0x40C `IsOutSel`.
- [O] Writers of +0x70 through slot +0x408: the `SetPanelOutSequencer` executes `0x1F98C8` (-> `0x1F9938`, which sets 4, 0x100, 5, 1, 0x200; sub-steps `0x6BFA1E/0x6BFB4C/0x6BFC1E/0x6BFCF0`) of DevPanel/Dev/DevEvf/DevExtEvf, and `SetLineOutSequencer` `0x1F926C` (-> `0x1F92D8`, `0x6BE688`, `0x6BFE92`). In e9866 (38016..130k) none ran and `0x6CFA8C` NEVER ran; `0x6CFA9E` ran x16553. [I] [[fb+8]+0x70] keeps its pre-rung value, which fails `IsOutSel(0x100)` (value 0 or another mode; not read).
- [O] The same 0x100 test guards the other DevPanel/Dev*Cmd executes (`0x6BF41A` SetMonitorLut, `0x6BF4D8` SetOsdAlpha, `0x6BF6AE` SetOsdLuminance, `0x6BF8BC` SetPanelColor, `0x6C3F56`, `0x6C5356`, `0x6C692A`); the HDMI path `0x6C663C` (x5514) exits earlier at `0x6C6664`.
- [I] Verdict: not a stuck counter. For this panel state the path is "nothing to do"; the post needs panel-out select = LCD (4) + `0x100` group or 1, which only a `SetPanelOutSequencer` sequence writes. The AP command behind it is `vdf_set_panel_out` (MSG_ID_INFRABB_VIDEO_DISP_SET_PANEL_OUT); its command id is not decoded [U]. F29 is unaffected.

## Q2: other callers and chain heads

| Address | Function | Trigger |
|---|---|---|
| `0x6BF5A0` | `DevCmdSetOsdLayout` execute (vtable `0xD05294` slot 5) | AP `vdf_set_osd_layout`; gate before `0x1F71FC`: `0x6B9968` == 1 |
| `0x6C0468` | slot 26 of Dev/DevEvf/DevExtEvf `SetPanelOutSequencer` | panel-out sequencer step; AP `vdf_set_panel_out` |
| `0x6C35AA` | body of `DevCmdUpdateOsdPin` execute `0x6C34E2` | AP `set_output_pin_osd_param` or CP OsdPinIF; cmd id [U] |
| `0x6C18FE` | `DevCmdUpdateYuvReDisplay` | AP `vdf_update_yuv` (cmd `0x014F`, len `0xA0`, E9616) |
| `0x6C4B92` | `DevCmdUpdateYuvPin` | same (YUV pin update) |
| `0x6C6B04` | `DevHdmiCmdUpdateRawPin` | HDMI RAW pin, only with the HDMI path up |
| `0x1F47F4` | `SystemCmdDebug` execute | debug, not expected |

- [O] All of these and `0x1F98C8` NEVER ran in e9866. The AP sent 18 requests to DevPanel queue `0x92840747` (epochs 38065..40382) with lengths `0x1c` (cmd `0x0119`), `0xa`, `0xe`, `0x16`, `0xc`, `0x1a`, `0x10`, `0x2a8`, `0x28`; none is `0xA0` (no `update_yuv`). Other AP traffic: `0x9088076B` bursts, `0x92A208FC` x1943, `0x9281074E` x1822 (OSD trans), `0x9061003C` x912. The AP command ids behind `0x92840747` are not in the logs [U] (the peer-pull log carries only len/dst/src).

## Q3: the hop after `lockAndUpdateOsdTransData` `0x16B500`

- [O] e9866 counts: `0x16B500` x2757 (910 reach `0x16B5B8`/`0xBD389A`/`0xBD4DDC`; memcpy `0x612170` x910); 58 call `updateLayoutAndSend` `0x16BBC4` -> `allocLayoutChangeRT` `0x16A534` x58 -> `0x63F0BC(outputId, msg)` x58 (table `0xCEF32C` = queues `0x92900779..0x9290077C`, enable byte [`0x01A12534`+id]) -> `0x16A1C4` -> `osal_snd_msg(0x92900779)` x58 from `0x16A238` (epochs 41780..126898). Not run: `0x16BFA0`, `0x16A6E0`, `0x16A468/0x16A78C/0x16A8FC`, `0x16AF56`.
- [O-neg] No consumer of queues `0x92900779..7C` was located; no function reading table `0xCEF32C` as a receiver ran.
- [O] OsdPinIF (`0x565AC0..0x567F00`: Initialize, SendInitializeMessages, `HandleReceivePinMsg` `0x566B08` "Output Change Notify", `0x566E84`, `0x567070`, `0x56755C`) is entirely NEVER RAN in the window, as are the VDF OSD-pin sequencer `0x19BEFC/0x19C850/0x19D37C` and dispatcher `0x66E848/0x66EB18`. [I] The message toward a VDF OSD-pin update is the pin-framework path (OsdPinIF, queue `0x90BF0274`, E9653), not the RT layout message. Entry condition: an OsdPinIF event (E9661/E9663/E9666/E9667: notify ring `0x026362E4`, written only by the kind-7 handler `0x56727C`); this is a different blocker from Q1. E9661's "per-frame VDF output-change event" is still not produced [O-neg]: `0x56727C` and all of OsdPinIF NEVER in e9866 although `0xBCC544`/`0xBCC2C2` now run 2756 times; producer class `VDF::PinMemMgrCmdOsdNotifyOutputInfo` (E9663) [I].

## Q4: what decides "nothing posted per slot"

- [O] Per-frame chain: `0xBCC2C2` -> `0xBA5D3A` (receive loop on stage queue `0x906605A9`; `0x5597A8` count into [`0x02263BA0`], then `0x5430C4(queue, block 0x02263BB0)` per message) -> `0xBA73FE` -> `0xBA7026` (apply walk, x2756) -> `0xBBCDBA` (OSD slot, x2756) / `0xBA7286` (second slot, NEVER).
- [O] `0x5430C4` is a stage-command receiver (switch r3 = cmd-1, 35 cases, table `0x5430F2`): cmd `0x20` (case `0x1F`, `0x5433F4`) sets `[0x02263BB0 + n*0x488 + 0x190] = 1` and copies `0x3C` bytes to +0x198 (for n = 1: flag `0x022641C8`, descriptor `0x022641D0`); cmd `0x22` (case `0x21`, `0x54347A`) sets `[block + n*0x488 + 0x38] = 1` and copies `0x98` bytes (YUV). Both NEVER. Only cmd 1 (x5511) and cmd `0xB` (x2 at about 38033..38043) ran.
- [O] `0xBA7026` passes the flag byte as r1 to `0xBBCDBA(desc = block+0x620, r1)`; with r1 != 1 and byte [`0x02293A64`] = 0 the walk takes the default branch `0xBBCE56` x2756 (zero-filled 640x480 descriptor `0x01E00280` to `0xBBCE90`); the real branch `0xBBCDD8/0xBBCDE0` and `0xBBCE0A..0xBBCE3E` (-> `0xB4568C` cmd `0xEA`) NEVER.
- [O] The only clear of the request bytes is `0xBA7556`; the only setter is the `0x5430C4` case. Posters to stage queue `0x906605A9`: `0x542FF0`, `0xBA5032` (`0xBA500E` YUV, cmd `0x22`), `0xBA5064`, `0xBA527E` (`0xBA525A` OSD, cmd `0x20`), `0xBA534C`, `0xBA56C4`, `0xBA56FC`, `0xBA57D2`, `0xBA8780`; `osal_snd_msg(0x906605A9)` has no record in e9866.
- Answer: the per-slot dirty word is [`0x02263BB0 + n*0x488 + 0x190`] (OSD) and [`... + 0x38`] (YUV); its only writer is `0x5430C4` on a stage command 0x20/0x22 whose only posters are `0xBA525A`/`0xBA500E`. The descriptor pointer is not the gate; the flag is.

## Q5 verdict

- [I, from the [O] facts] The next missing piece is a CP-internal state gap fed by an AP command, not a hardware model: (1) frame apply, the stage receiver and the slot walk all run and idle because the stage queue never receives cmd 0x20/0x22; (2) every poster sits behind a DevCmd execute (`0x1F71FC` builder, `0x6CC978/0x6CC9F0` YUV) that never ran, and the one DevPanel command that did run stops at `IsOutSel`, whose word is only written by the panel/line out sequencers; (3) so the first missing producer is the AP command chain `vdf_set_panel_out` -> `SetPanelOutSequencer` `0x1F98C8` and, for OSD content, `vdf_set_osd_layout`, `set_output_pin_osd_param`, `vdf_update_yuv`. Why the co-sim AP does not send them is [U] (final screen `scr7036_0009` -> `exclusionreason_2line`: AP UI/boot state). (4) Independent second gap: the OsdPinIF notify (E9661/E9667) never runs, so the OSD plane never reaches VPH/GO.
- Cheapest discriminating observation (not run; one gated finding run from the e9866 rung): gates `0x6CFA9E regs=r0,r1 deref=r0+0x8:4 deref2=+0x70:4`, `0x6CFA8C regs=r0,r1`, `0x1F98C8 regs=r0,r1,r2,r14`, `0x5433F4`, `0x6C7570 regs=r5,r6,r8`; then an AP gate on appFw `vdf_set_panel_out`. A fenced probe poke of [[fb+8]+0x70] = `0x104` would test sufficiency only and is not evidence.

## Assumptions

- [A] Names of the AP wrappers map to the CP command classes as listed (string/vtable adjacency); the cmd ids are not decoded.

## Failures and gaps

- No tool prints the AP command id for a link request; `a6700_refs vtable` reported "no vtable candidate" for a typeinfo-first layout (the 577-slot vtable needed a custom run-scan script); the gate logs lack a deref for DPEXEC/IsOutSel, so the compared values and [+0x70] could not be read from existing data; `a6700_binsearch consts` without `--cp` scans the whole 50k-file tree (about 25 s); `never-ran` takes only addresses.
- Static analysis over one run window; the value of [[fb+8]+0x70] is not observed.

## Repeatability

The counts come from the named run receipts and are recomputable with `a6700_trace never-ran|sends` on the e9866 and e9860 CP traces; the decode is static.

## Next boundary

Resolve statically whether the co-sim AP is expected to send `vdf_set_panel_out`/`vdf_set_osd_layout` at all in its boot state (and what triggers them), then the OsdPinIF event producer. Rows F31 (new) cover both; nothing is closed.
