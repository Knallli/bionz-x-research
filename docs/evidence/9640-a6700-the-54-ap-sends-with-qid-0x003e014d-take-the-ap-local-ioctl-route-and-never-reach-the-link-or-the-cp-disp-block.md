# E9640 - the 54 AP sends with qid 0x003E014D take the AP-local ioctl route to the kernel UIPC driver, never reach the link or the CP, and refute the E9639 DISP reading for these sends

- **Superseded in part by:** E9643 section 4 item 4 (the zero count of the CP label `E9640_RXALLOC` at 0x55F702 does not show that the allocation is off the receive path: 0x55F702 is the retry allocation, and the first allocation at 0x55F606 runs as often as the pull). The AP route, the zero link frames and the refutation below stand. It refutes E9639 section 0 item 3 and section 3 (the reading that the sends reach CP DISP block 0x4D; claim C9254). It answers E9639 section 5 item 3 (the CP-side receiver: none for these sends) and the sender question of E9636 section 4 item 3 for the route only (the AP consumer is still open, C9257).
- **Date:** 2026-12-09. **Scope:** static decode of the AP `libosal_uipc.so` (read-only, `a6700_disasm`, PLT stubs mapped by hand); one gate run `gate-e9640-a` from rung `e9590` (`--like e9639-g3`, epochs 32900 to 60000, log-only); mining of the `e9639-g3` link log and the `e9640-a` receipt. No camera, USB, SD, `/dev/mem`, firmware write, Ghidra save, tracked-file edit or commit.
- **Labels:** [O] observed (gate hit, decoded bytes, log line); [I] inference; [U] undetermined; [O-neg] zero hits within the window to epoch 60000.
- **Stop claims:** none. The run is log-only (gate plugin, no `stop=`, no gdb), so it is observer-free under E9211. It carries an automatic positive control, `ctl_cp_sys_ev_notify` (27,912 hits).
- **Related:** E9636 (`OSAL_SND_SYNC_6458`, 56 sends), E9639 (the 54 sends, the payload, and the DISP reading that this record refutes), E9582 and E9586 (the 0x0119 request on the link), E9422 (CP receive path), E9641 (the release paths that these sends do not feed).
- **Identities:** the QEMU binary and rung as E9639 (`bins/e9634-12005d8-on-e9607eq/qemu-system-aarch64`, WSL build root, not tracked; sha256 `1e89fd69...`), gate plugin `artifacts/a6700-boot/plugins/mtgst-e9607/libpc_gate_trace.so`. Diagnostic stand-in `cp-evr-diag-pulse=15`, 1 ms (as E9639). AP gates `artifacts/a6700-boot/gates/e9640_ap_gates.txt` (5 gates; sha256 `3d163c30...`); CP gates `artifacts/a6700-boot/gates/e9640_cp_gates.txt` (7 gates plus the control; sha256 `0aa68254...`). The AP library is identified by file offset (ELF VA), the same as E9636.
- **Command:** `--rung e9590 --like e9639-g3 --gates-ap artifacts/a6700-boot/gates/e9640_ap_gates.txt --gates-cp artifacts/a6700-boot/gates/e9640_cp_gates.txt --epoch 60000 --name e9640-a` (the run prefix is `gate`, so the run directory is `gate-e9640-a`; launched detached). Wall 154 s, reached 60000.
- **Working notes (untracked):** `artifacts/a6700-boot/analysis/notes/e9640/e9640_ap_send_route.md`.

## 0. Answer in short

1. [O] **AP route.** The 56 sends enter the sync core `__osal_snd_sync_msg` (`0x61E8`, `E9640_SYNC_CORE`, 56 hits). The core tests bit 15 of the qid (`tbz w19,#0xF` at `0x6244`). The qid `0x003E014D` has bit 15 clear, so the core tail-calls `u_osal_snd_sync_msg` (`0x3A98`) through the PLT stub at `0x2370`. That routine calls `ioctl` through the stub at `0x2530` on the UIPC descriptor with a `{qid, msg}` block. The queue-object transport `blr [queue+0x10]` at `0x62F0` is **never reached** (`E9640_TRANSPORT`, 0 hits). So the 54 sends are not routed through the link transport (C9255).
2. [O-neg] **Link.** In the run to epoch 60000 the AP publishes 41 numbered link requests. None has destination `0x003E014D`. The destinations are `0x92B4086F` (27), `0x90030001` (6), `0x92840747` (5), `0x912F0335` (1), `0x91170319` (1) and `0x9061003C` (1). The same 41 records and the same 77 bank-A route lines appear in `e9639-g3`. The link logs have no refusal, drop or local-route line. No link frame is logged for the 54 sends (C9256).
3. [O-neg] **CP.** The CP pulls the 41 requests (`E9640_PULL`, 41 hits, epochs 32905 to 59056), and the AP bell handler runs 67 times (`E9640_INTID290`). The DISP dispatch (`E9640_TBH`) fires once, at epoch 32931, with index `0x19` (the 0x0119 request). `E9640_DBLK` fires only before epoch 32931, as in E9639. No CP handler sees a frame with the `0x003E014D` payload.
4. [I] **Identity of the qid.** `0x003E014D` has no 0x8 or 0x9 type nibble (the CP queues are in the 0x9 range and the AP reply queues in the 0x8 range), and bit 15 is clear. It is consistent with an AP-local dynamic queue handed to the kernel UIPC driver. The kernel side is not gated, and no kernel symbol is in the artifacts, so the consumer is [U] (C9257).
5. **Verdict.** The E9639 reading, that the 0x003E014D sends could reach CP DISP block 0x4D and reset readiness or release the entry, is **refuted for these sends** (C9254). The payload stays on the AP. The sends are not the missing CP input, and they do not feed the DevPanel release. The frontier of E9635, E9636 and E9639 is unchanged. The AP does send them (E9636), so the AP is not missing an input either.

## 1. AP send path (`libosal_uipc.so`; file offset = ELF VA; decoded with `a6700_disasm`)

| step | address | decode | gate, hits |
| --- | --- | --- | --- |
| export `osal_snd_sync_msg` | `0x6458` | `mov x3,#0; mov x2,#0; b 0x2790` (tail call) | `OSAL_SND_SYNC_6458`, 56 (33028 to 59054) |
| PLT stub `0x2790` | GOT slot `0x1A258` = `__osal_snd_sync_msg` (self import) | | |
| sync core `__osal_snd_sync_msg` | `0x61E8` | `ands w5,w0,#0x7FFF`; then `tbz w19,#0xF` on the qid | `E9640_SYNC_CORE`, 56 |
| bit 15 clear | `0x6244` `tbz` to `0x6390` | `bl 0x2370`, return its value | (branch, not gated) |
| stub `0x2370` | GOT slot `0x1A048` = `u_osal_snd_sync_msg` | | |
| `u_osal_snd_sync_msg` | `0x3A98` | `bl 0x2530` (ioctl stub, GOT `0x1A128`) with a `{qid, msg}` block, `cmn w0,#1` retry | (not gated) |
| bit 15 set branch | `0x6278` to `0x62E0`; queue object from `bl 0x50B8` (dynamic lookup, 15 qid bits) | `blr x3 = [queue+0x10]` at `0x62F0` | `E9640_TRANSPORT`, **0** |
| dynamic lookup | `0x50B8` (`E9640_DYNLOOKUP`; the gate comment says "only for qid&0x7FFF > 0x3F") | called from the bit-15-set branch, per the decode | 3,317 (32920 to 59969) [U: no qid recorded] |
| async core `osal_snd_msg` | `0x5E60` (`E9640_ASYNC_CORE`) | other send entry, not the sync wrapper | 4,182 (32902 to 59994) [O: not on the sync path] |

- [U] `E9640_DYNLOOKUP` counts calls to `0x50B8` and records no qid, so it cannot be split between the 54 sends and other traffic. The decode places the call on the bit-15-set branch only, but the gate comment's condition (`qid & 0x7FFF > 0x3F`) would also hold for `0x003E014D`. So whether the lookup is reached for the 54 sends is not established. What is established is that the transport call at `0x62F0` is not reached for them (0 hits), and that no link frame carries their destination.
- [O] `E9640_ASYNC_CORE` (`0x5E60`) counts the async send entry, which the 54 sync sends do not use.
- [O] The two sends with `x0 = 0x80924127` also have bit 15 clear in the low half (`0x4127`), so they take the same branch (not separately gated).
- [I] The ioctl route to `/dev/uipc` (the kernel UIPC driver) carries the 54 messages. The kernel's routing of the qid is [U].

## 2. Link and CP evidence (run `gate-e9640-a`; the same 41 requests and 77 route lines in `e9639-g3`)

| item | `gate-e9640-a` (epochs 32900 to 60000) | `e9639-g3` (same window) |
| --- | --- | --- |
| published AP requests (`AP request #N published`) | 41 | 41 |
| destinations of those requests | `0x92B4086F` 27, `0x90030001` 6, `0x92840747` 5, `0x912F0335` 1, `0x91170319` 1, `0x9061003C` 1 | same |
| destination `0x003E014D` | 0 [O-neg] | 0 [O-neg] |
| bank-A route lines (`link route bank A`) | 77 | 77 |
| refusal, drop or local-route lines | none (grep `refus|drop|local|no route|invalid`) | none |
| CP `E9640_PULL` (`0x55F77A`, bank-B pull of one AP request) | 41 (32905 to 59056) | - |
| CP `E9640_INTID290` (AP bell handler, `0xBD2330`) | 67 (32904 to 59351) | - |
| CP `E9640_RXALLOC` (`0x55F702`, buffer allocation before the pull) | **0** | - |
| CP `E9640_OSAL_SND` (`0x558AC4`, CP OSAL send, dst in `r0`) | 112,945 (32900 to 59999) | - |
| CP `E9640_OSAL_RCV` (`0x559334`, CP OSAL receive) | 137,475 (32900 to 59999) | - |
| CP `E9640_TBH` (DISP dispatch, `0x1BC13A`) | 1 (epoch 32931, index `0x19`) | 1 (epoch 32931) |
| CP `E9640_DBLK` (block `0x1BC46A`) | 6 (32900 to 32931) | 6 |
| control `ctl_cp_sys_ev_notify` | 27,912 | 27,912 |

- [O] The 41 published records and the 41 pulls agree.
- [I] The 77 bank-A route lines are the 41 requests plus 36 other frames. Those 36 have no published record and are most likely receive-acks (E9422) [I]. They are not evidence for the 54 sends.
- [U] `E9640_RXALLOC` never hit while `E9640_PULL` hit 41 times. The gate tool warned that one CP label never fired. The allocation is therefore not on the path that pulls these requests, or the gate sits on a branch that is not taken. This does not change the verdict, but it is not explained.
- [U] The 67 bell-handler hits are not reconciled with 77 ap-to-cp doorbell lines in the bridge counters. The handler count may be per ring scan rather than per bell.
- [O] The CP-side OSAL send and receive counts (112,945 and 137,475) are whole-window totals of CP OSAL traffic. The gate does not filter them by qid, so they cannot be attributed to the 54 sends.

## 3. What the 54 sends are, for the record

- [O] Payload (E9639 section 3; the same bytes in `gate-e9640-a`): `+0x10 = 0x003E014D`, inner header `0x0201` at `+0x30`, length `0x28` at `+0x38`. The qid is the same value as the payload word `+0x10`.
- [I] An AP-local message with qid `0x003E014D` (a dynamic AP queue, not a CP queue). The E9639 mapping of its low half to DISP index `0x4D` describes how the CP dispatches a 16-bit command word, which these messages never reach.

## 4. Verdict for the frontier

- Firmware path (CP DevPanel release through the DISP block): **not reached by these sends, and they are not its input** [O-neg] (C9254 refuted).
- Missing AP input: **not the explanation**. The AP does send the messages (E9636). The AP-side consumer of the qid is [U] (C9257).
- Missing hardware model: **not shown** by this record. The kernel `/dev/uipc` routing of AP-local qids is kernel behaviour, not a modelled device, and the link model is not involved for these frames [I].
- Next boundary (not run): (a) the AP receiver of the qid, a gate on `osal_rcv_msg_tmo` (`0x6468`) with `x0`, or on the kernel driver's queue for that id, to see whether an AP task consumes them; (b) a gate on the `u_osal_snd_sync_msg` ioctl call site (around `0x3AF4`) with `x0` and `x1`, to log the ioctl command and the `{qid, msg}` block. Both need one new gate run, so they wait for the owner's go-ahead under the no-verification rule.

## 5. Runs and receipts

| run | reason it was needed | gates | result |
| --- | --- | --- | --- |
| `gate-e9640-a` | Static decode gave the bit-15 branch. Only a run shows whether the transport call (`0x62F0`) and the link frames fire for the 56 sends. One run, all gates for the question (AP 5, CP 7, plus the automatic control). | `e9640_ap_gates.txt`, `e9640_cp_gates.txt` | reached 60000 in 154 s; log-only, observer-free. Receipt in the WSL run root (not tracked). |

No other run was made. The coordinator's rule (no verification or control runs; all gates in one run; gate-plugin runs without gdb are observer-free) was applied: the control is the automatic one in the same run.

## 6. Corrections to earlier records

1. E9639 section 0 item 3 and section 3: the reading that the 0x003E014D sends reach CP DISP block 0x4D through the link, and so could reset readiness or release the entry. Refuted for these sends (C9254).
2. E9639 section 5 item 3: the CP-side receiver of the sends is not identified. Answered: there is none on the link path; the sends stay on the AP.
3. E9636 section 4 item 3 ("the sender is not decoded beyond the message id"): the route is now decoded (section 1). The consumer is still open.
