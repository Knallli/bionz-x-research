# E9623 - the release walker runs only from a SystemCmdSysv execute on the MsgAccessor handle; the DevPanel subsystem never reaches the walker or the sweep

- **Date:** 2026-12-09. **Scope:** CP side only. Static decode and Ghidra read-only use (`cpapp-b.bin`, no save), plus gate-only runs and one observer-free control from rung `e9590`. No camera, USB, SD, `/dev/mem`, firmware or capture write; no tracked-file edit; no commit.
- **Labels:** [O] observed (static bytes, vtables, gate log, or gate tally of an existing run); [I] inference; [A] assumption; [U] undetermined; [O-neg] gate with 0 hits in a stated window.
- **Corrections in this record:** E9622 section 6 (`0x6C3862` is not a subsystem sweep); E9620 sections 2.2, 3.2 and 5 (the walker is reached through the MsgAccessor handle, not the subsystem's own `+0x78`, and its caller is a SystemCmdSysv execute).
- **Related:** E9620 (the stop point), E9621 (callback invokers), E9622 (K and AWAIT<1>), E9624 and E9625 (the tick and sys-event sources), E9550 and E9551 (the MTG RECV tick model), E9211.
- **Note:** `artifacts/a6700-boot/analysis/notes/e9623/e9623_release_chain.md`; launchers `artifacts/a6700-boot/analysis/notes/e9623/launch_a1.sh`, `launch_a2.sh`, `launch_ctl.sh`; gates `artifacts/a6700-boot/gates/e9623_cp_gates.txt` and `e9623_cp_gates_a2.txt`.

## 0. Identities

- CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`. CP VA = file offset + `0x108000`.
- Binary `mtgst-e9607eq-fed95516` (SHA-256 `fed95516e4355f8e...`), rung `e9590` (epoch 32900). The rebound binary defaults `cp-mtg-recv-tick=on` and `cp-vph-sync=on` (runner notice in the run logs), so the MTG RECV tick is live in every run here.

## 1. Answer in short

1. [O] **The release pair is the head walker (`0x6D138C`, subsystem `vt+0x34`) and the sweep (`0x6D1504`, subsystem `vt+0x38`).** The walker sets `E+0xa` for every pool entry whose kind `E+8` equals its tag. The sweep releases every entry with `E+0xa` or `E+0xb` set and `E+0xd == 0` (pool release `0x6D251E`, whose only caller is the sweep at `0x6D153A`). Both run only on the subsystem object that is executing (`this`).
2. [O] **The walker is reached only from a SystemCmdSysv command execute.** The execute of class `N3VDF13SystemCmdSysv` (vptr `0xD0480C`, execute at `vt+0x14` = `0x1F5911`, body `0x1F5910`) calls `handle->vt[+0x78](handle, 2, 0)`. The handle is an `N3VDF11MsgAccessor` (vptr `0xD06B34`). Its `vt+0x78` is `0x6CEF27`, which tail-calls the subsystem walker: `if (handle+0xC == 1) return; subsys = handle+0x10; return subsys->vt[+0x34](subsys, tag, ...)`. Observed: `E9623_SYSV_WALK_CALL` with r3 = `0x6CEF27` and r1 = 2, 813 times to epoch 60000.
3. [O] **The SysV command is produced once per tick.** The tick task `0x6A7920` (which calls the helper `0x6A785A`, semantics not decoded [U]) calls the tick sender `0x1E3494`. That sends a record to queue `0x9059000E` (VdfDisplay, where SysV executes) and one to `0x90590818` (whose executes match the PinMemMgr execute count; the identity of `0x90590818` as PinMemMgr is [I], from counts). Tick count 813 = SysV executes 813 = walker calls 813 = sweeps on VdfDisplay 814 and on `0x123D990` 813 (to epoch 60000).
4. [O] **The MTG RECV tick is the hardware root of that chain in the model.** The contract in the emulator source (`sony-a6700-cp.c`, the comment block before `cp_mtg_recv_create`) names INTID `0xFB`, enable bit 31 of `0xF5410A30`, period `((reg & 0x3FFFFF)+1)` clocks, frame counter `0xF54115BC`, and ISR `0x1E396C` as its reader. These come from E9550 and were not re-verified here. The 27 MHz clock and the edge trigger are [A]. The rebound binary defaults the tick on, so it is a register-driven model, not a stand-in.
5. [O] **The DevPanel subsystem (`0x1239438`, queue `0x90590819`) never reaches the walker or the sweep.** In a2 (to epoch 60000) its executor ran once (`E9623_EXEC_REC`, record `0x123D788`, the `0xF02E` forward). The walker never ran for it, the sweep never ran for it, and the pool release never ran. The only send to queue `0x90590819` in 31,597 sends is that one forward (`E9623_SND`, a2, `r0 = 0x90590819`, hit 202). The forward is the second of two `E9623_FWD` hits (`0x0101` to `0x12058A8`, `0xF02E` to `0x123D7A0`).
6. [O] **The parked record is the kind-2 reply.** `E9623_SINK` with r0 = `0x12395D8` (DevPanel `this+0x1A0`) and r1 = `0x123D788`: the record is parked, not executed. The kind-1 execute does not run for DevPanel (`E9623_KIND1_EXEC` has no `0x1239438` entry).
7. **First unreached link for the DevPanel entry.** A walker-bearing command (a SystemCmdSysv, or any command whose execute calls `handle->vt[+0x78](2)`) must be executed on the DevPanel subsystem, that is, delivered to queue `0x90590819`. The tick fan-out does not include `0x90590819`: 813 tick sends go to `0x9059000E` and `0x90590818`, and none to `0x90590819` [O]. No other sender of a walker-bearing record to `0x90590819` was observed in 60,000 epochs [O].
8. **Root trigger for the DevPanel link: not identified.** The queue id `0x90590819` is present in RAM rows at `0x10C2B18`, `0x10C2B28`, `0x10C2BA8` and `0x10C2BB8` (a runtime-filled registry, not ROM). So the DevPanel row exists, but the tick's selection of its row is not decoded [U]. The only other producers of messages to `0x90590819` are the VFXMIX (`0x6BCB36`, type `0x39`) and UpdYuv callbacks, which never run in any window [O-neg] (E9621; `E9623_VFX_*` and `E9623_UPDYUV_ENTRY`, 0 hits), and whose invokers are not found [U].
9. **Proposed model: none.** No unmodelled hardware register or INTID is shown to be the missing input. The VdfDisplay side is already driven by the modelled MTG RECV tick. A DevPanel-side model would be a stand-in for a tick subscriber, which stays opt-in under AGENTS section 10 and is not proposed here. No reply was added.

## 2. Chain (window: rung e9590 to epoch 60000, run a2; icounts are CP icounts after the rung)

| link | evidence | count (a2, to 60000) |
| --- | --- | ---: |
| MTG RECV tick (INTID `0xFB`) -> tick task `0x6A7920` -> tick sender `0x1E3494` | `E9623_TICK` (`0x1E3494`) | 813 |
| tick sends SysV record to `0x9059000E` (VdfDisplay) | `E9623_SND` r0 = `0x9059000e` | 814 |
| tick sends PinMemMgr record to `0x90590818` | `E9623_SND` r0 = `0x90590818` | 813 |
| consumer loop `0x1FF280` (receive on `0x9059000E`) calls executor `0x6D100C` with r0 = VdfDisplay `0x1201540`, record `0x1205890` | `E9623_EXEC_REC` | 814 |
| VdfDisplay kind-1 execute `0x6D1154`, command vptr `0xD0480C` (SystemCmdSysv, object `0x10C3AB4`) | `E9623_KIND1_EXEC` | 814 including 1 `VdfDisplayCmdSetPanelReverse` |
| SysV execute `0x1F5910`, handle `0x2B73D74` (MsgAccessor) | `E9623_SYSV_EXEC` | 813 |
| handle `vt+0x78` `0x6CEF27`, tag 2 | `E9623_SYSV_WALK_CALL` r3 = `0x6CEF27`, r1 = 2 | 813 |
| walker `0x6D138C` with r0 = `0x1201540`, r1 = 2 | `E9623_WALK` | 813 |
| sweep `0x6D1504` with r0 = `0x1201540` / `0x123D990` | `E9623_SWEEP` | 814 / 813 |
| PinMem execute, command vptr `0xD0630C` (`N3VDF16PinMemMgrCmdRecv`, object `0x16E82F4`), subsystem `0x123D990` | `E9623_KIND1_EXEC`, `E9623_EXEC_REC` | 813 |
| DevPanel executor with r0 = `0x1239438`, record `0x123D788` (kind 1 at entry, `0xF02E`) | `E9623_EXEC_REC` | 1 |
| DevPanel dispatch sets kind 2; reply sink parks in pool entry `E = 0x1239720` (list head `0x12395D8`) | `E9623_SINK` r0 = `0x12395d8`, r1 = `0x123d788`; E9620 `POOL_SINK_OK` | 1 |
| DevPanel walker, sweep and release | `E9623_WALK` r0 never `0x1239438`; `E9623_SWEEP` never; `E9623_RELEASE` 0 | 0 |
| DevPanel execute `0x6C746A` (`vt+0x14` of `0xD06140`) | `E9623_DP_EXEC` | 0 [O-neg] |
| HDMI UpdateRawPin execute `0x6C3788` and body `0x6C3814` | `E9623_HDMI_EXEC`, `E9623_HDMI_BODY` | 0 [O-neg] |
| handle `vt+0x34` and `vt+0x38` sites `0x6C3848`, `0x6C3862` | `E9623_HANDLE_VT34`, `E9623_HANDLE_VT38` | 0 [O-neg] |
| VfxmixCb `0x1FB950`, UpdYuv `0x1F7144`, sender `0x6BCB36` | `E9623_VFX_*`, `E9623_UPDYUV_ENTRY` | 0 [O-neg] |

The frame task `0x1E3258` (INTID setup `0xFB`, `0xCA`, `0xCD`; `0x6A78F0`) is boot-time code. Its entry and its receive return have 0 hits in the window [O-neg], so it is not the per-tick loop. The per-tick loop is the task at `0x6A7920`.

## 3. Static identities (what each address is)

- **Subsystem vtable `0xD07598` = `N3VDF16SubsystemFactory`** (typeinfo `0xD075D4`). `vt+0x8` execute `0x6D1155`, `vt+0xC` reply `0x6D1197`, `vt+0x10` executor `0x6D100D`, `vt+0x34` walker `0x6D138D` (slot `0xD075CC`), `vt+0x38` sweep `0x6D1505` (slot `0xD075D0`). The only words equal to `0x6D138D` and `0x6D1505` in the image are these two slots. [O]
- **Sweep call sites.** No direct caller of `0x6D1504` exists; the execute tail at `0x6D1182` calls `this->vt[+0x38]` on the subsystem. The pool release `0x6D251E` has one direct caller, `0x6D153A`, inside the sweep. The walker `0x6D138C` has no direct caller and is reached through the vtables only. [O]
- **Walker entry `0x6CEF27` (MsgAccessor `vt+0x78`),** decoded at `0x6CEF26`: `ldr r3,[r0,#0xc]; cmp r3,#1; bne +; bx lr; ldr r0,[r0,#0x10]; ldr r3,[r0]; ldr r3,[r3,#0x34]; bx r3`. [O]
- **MsgAccessor vtable `0xD06B34` (`N3VDF11MsgAccessorE`).** `vt+0x8` `0x6CEE0B` (payload getter, `rec+0x20`), `vt+0x34` `0x6CEE4F` (returns `rec+0x10`), `vt+0x38` `0x6CEE55` (returns the byte `rec+0xF`), `vt+0x74` `0x6CEF19` (kind setter, the `vt[29](2)` of E9620), `vt+0x78` `0x6CEF27` (walker tail call). [O]
- **SystemCmdSysv vtable `0xD0480C`** (typeinfo `0xD04824`, `N3VDF13SystemCmdSysvE`): `vt+0x14` `0x1F5911` (execute, body `0x1F5910`). Other slots not decoded [U]. [O]
- **HDMI UpdateRawPin vtable `0xD05F30`** (typeinfo `0xD05F54`, `N3VDF22DevHdmiCmdUpdateRawPinE`): `vt+0x8` `0x1F8681` (validate), `vt+0x14` execute `0x6C3789` = `0x6C3788`. The execute calls `handle->vt[+0x30]` first, then the body `0x6C3814`, then `handle->vt[+0x8]`. [O]
- **Tick task `0x6A7920`:** callees include `0x6A785A` (helper, not decoded) and the tick sender `0x1E3494`. It has no direct callers (registered as a task or vector). [O]
- **Tick sender `0x1E3494`:** 14 direct callees (Ghidra call graph). The sends go through the OSAL send wrapper `0x558AC4`, with destinations taken from ROM tables at `0xD02AFC`, `0xD02B68` (stride 12), `0xD02B98` and `0xD02BE8`, keyed by RAM words `0x16E70D8` and `0x16E70B0`. Table addresses [O]; the selection logic [U].
- **Queue-id words `0x90590819` (DevPanel)** appear in initialized image data at VA `0x10C2738`, `0x10C2B18`, `0x10C2B28`, `0x10C2BA8` and `0x10C2BB8` (file offsets `0xFBA738` to `0xFBABB8`), with small neighbouring words (`0x0A`, `0x48`, `0x49`, `0x51`, `0x52`). Addresses [O]; the meaning of the neighbouring words and the row keys [U].

### 3.1 Corrections to earlier records (carried here)

- **E9622 section 6 is refuted.** `0x6C3862` is `handle->vt[+0x38]`, not the subsystem sweep. The handle is a MsgAccessor, whose `vt+0x38` is the getter `0x6CEE55` (`rec+0xF`). No gate reached it. The claim that it is a second walker and sweep pair is withdrawn. [O]
- **E9620 sections 2.2 and 5 are corrected.** The walker is not reached through the VdfDisplay subsystem's own `+0x78`. The `+0x78` slot is on the MsgAccessor handle, and `0x6CEF27` tail-calls the subsystem's `+0x34`. The subsystem is `handle+0x10` (`0x1201540` for VdfDisplay). [O]
- **E9620 section 3.2 is corrected.** The walker caller `0x1F5910` is the body of a SystemCmdSysv execute, whose handle is the MsgAccessor. It is not a subsystem method with `this = 0x1201540`. [O]
- **E9620 section 5 (open, "which vtable the object uses")** is resolved by the handle-slot identity above. [O]

## 4. Runs

| run (WSL run root, not tracked) | rung | gates | window | purpose | result |
| --- | --- | --- | --- | --- | --- |
| `e9623-a1` | e9590 | `e9623_cp_gates.txt` (log only) | to 44000 | first gated run of the walker and sweep chain and of the HDMI, handle and VFX sites | chain in sections 1 to 3. SND hits were capped at 8000 REGS (plugin maximum), so its destination tally is partial. |
| `e9623-ctl` | e9590 | none (observer-free, E9211) | to 44000 | control for the stop and write-stream claims | reached 44000. The AP model counters equal a1 (bells 46 both). No CP gate claim rests on it. |
| `e9623-a2` | e9590 | `e9623_cp_gates_a2.txt` (SND cap 100000) | to 60000 | full destination tally and a longer window for a late second message to `0x90590819` | 31,597 sends, one to `0x90590819`; the chain counts in section 2. |

Launchers: `notes/e9623/launch_a1.sh`, `launch_a2.sh`, `launch_ctl.sh` (copies of the E9620 recipe; rung `e9590`, binary `mtgst-e9607eq-fed95516`, rebind as E9616; no RAM or CPU setting changed; no cold boot). Each run took about 90 s (a1, ctl) and about 5 min (a2) of wall time.

Mined without a new run (existing logs): `e9621-e9621-a1` (to 36000) sends 93 SysV and 93 PinMemMgr records; its `E9589_CP_SWEEP_ENTRY` has r0 = `0x1201540` and `0x123D990` only.

Gate-only claims are [O] gate observations. The control is observer-free; the write-stream claims of E9620 (no reply after write #437) were not re-checked here.

## 5. Limits and open questions

1. [U] **Which code sends a walker-bearing record to `0x90590819`?** None in 60,000 epochs (a2). The VFXMIX (type `0x39`, `0x6BCB36`) and UpdYuv callbacks are the only other senders of `0x90590819`, and they do not run in any window. Their invokers are not found (E9621).
2. [U] **Why the tick does not select the DevPanel row.** The neighbouring words of the rows at `0x10C2B18` and `0x10C2B28` (`0x48`/`0xFF`, `0x49`/`0x02`) and at `0x10C2BA8` and `0x10C2BB8` (`0x51`/`0x52`) are not decoded, and the tick's selection through RAM words `0x16E70D8` and `0x16E70B0` is not traced. This is the first decode to do. If the DevPanel row is conditional on a panel or mode flag, that flag is the next link.
3. [U] **The real camera.** If the real tick reaches only `0x9059000E` and `0x90590818`, the DevPanel reply would park on hardware too, and the real AP would hang in AWAIT<1> as the emulator does. Either the real camera selects the DevPanel row (a runtime condition the emulator does not reach), or the real `0x0119` route differs (E9622 point (b), writer of `this+0x2EC` not found).
4. [A] The MTG RECV tick parameters (27 MHz clock, edge trigger, period from `0xF5410A30`) are the model's assumptions (E9550 and E9551 comments). The real period is not measured here.
5. [U] Whether another subsystem's tick subscription (for example the VFXMIX or UpdYuv consumer) also covers `0x90590819`.

## 6. Hardware status (`sony-a6700-cp.c`)

No change proposed. The modelled MTG RECV tick (INTID `0xFB`) is the upstream hardware event of the walker chain, and it is already present. The DevPanel link is missing in software (the tick fan-out), not a register or INTID that is unmodelled: no register, expected value or INTID is named with evidence for it. No reply was fabricated, and no stand-in was added.

## 7. Files

- Gates: `artifacts/a6700-boot/gates/e9623_cp_gates.txt` (a1) and `e9623_cp_gates_a2.txt` (a2, SND cap 100000).
- Launchers: `artifacts/a6700-boot/analysis/notes/e9623/launch_a1.sh`, `launch_a2.sh`, `launch_ctl.sh`.
- Run logs: in the WSL run root, under `e9623-a1/`, `e9623-a2/` (`cp/pc_gates.log`) and `e9623-ctl/`.
- Prior notes: `notes/e9620/e9620_0119_stop.md`, `notes/e9621/e9621_callback_invokers.md`, `notes/e9622/e9622_k_source_and_await1.md`.
