# E9782 — the full av-cam front family lands in the CP board daemon, and a bounded cold gate run shows the co-sim AP never issues the RM-hold command in its boot window

- Date: 2026-12-11
- Round: E9782 (F31-H22 run question; receipt-backed bounded cold run + static registration-table decode)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H22 (decided with a modelled boundary)
- Labels: [O] observed, [O-neg] observed negative, [I] inference, [U] unknown
- Inputs: `cpapp-b.bin` (Ghidra MCP read-only, variant v7); run `e9782-c1` (preset `e9772-head`,
  cold boot, bound epoch 34800, gates `artifacts/a6700-boot/gates/e9782_cold_gates.txt`,
  receipts `~/a6700-runs/e9782-c1/`).

## 1. Question

E9780 named the AP-side issuer (`InfraMediaDetectThreadRM::SetRMDATAHold` -> `0x82C40153` ->
av-cam Front Resource MP -> relay queue `0x902808C1`); E9781 decoded the CP landing
(`Front_SubCmd1_Handler 0xBF21C6`). Two follow-ups: (a) which CP handlers serve the other
four relay queues, and (b) does the co-sim AP stage ever issue the RM-hold command?

## 2. Findings

### 2.1 [O] The Board_Services_Register table (0xBF2288) maps all five av-cam relay queues

28 queue->handler registrations (`osal_reg_sync_msg_queue_cb 0x558884`, one `0x5586A4`):

| queue | CP handler (Thumb) | decoded behaviour |
|---|---|---|
| `0x902808C1` | `0xBF21C6` | E9778/E9781: RM-hold SET/Query |
| `0x902808C2` | `0xBF2A22` | mode 1: lock -> `FUN_00BFBCF2` -> unlock (a Front_Event_Slot_Set caller) |
| `0x902808C3` | `0xBF1D7A` | shared with `0x90280312` (param2 = registration flag); mode 0/sub 1 -> `0xBF3AF0`; mode 1/sub 1 -> `0xBF3A82` (+`0xBF3AAA` when param2=1); on success **`Board_Event_Post(2, 0, 3, 0xB, {param2, msg[3]}, 2)`** |
| `0x902808C4` | `0xBF219E` | mode 1: lock -> `FUN_00BFA258` -> unlock (a Front_Event_Slot_Set caller) |
| `0x902802CB` | `0xBF2066` | ADC dispatcher on msg[1] (0/1/0x20/0x40/0x80 x mode 0/1); reads state bytes `0xBFC69E/0xBFC6FA +0x136..+0x13A`; mode-1 branches `0xBF4976/49F8/4A1A/4A8E` (all Front_Event_Slot_Set callers) |

Pattern: the whole av-cam front family lands in the CP board daemon (0xBF...) family; four
of five handlers call `Front_Event_Slot_Set` (E9781), three post `Board_Event_Post` (C1 op 4
len 0xC, C3 op 3 len 0xB). Context registrations include `0x92870849`->`0xBF1E0A`
(CA_Power_Request_Handler, E9777) and `0x90280132`->`0x58B6E5` (front key, E9451).
The frontier [U] "per-slot command ids of the C family" is statically closed.

### 2.2 [O-neg] Bounded cold gate run: the co-sim AP never issues the RM-hold command

Run `e9782-c1` (cold, no rung; the decisive issue window - LIRO load, RM thread start, card
detect - precedes every pinned rung): preset `e9772-head`, `--cp-backup ms-lg`, bound epoch
34800. Harness verdict **reached**, total icount 1.9e9, CP runner exit 0.

Gate summary (`cp/pc_gates.log`):

- `E9782_RM_HOLD_LANDING abs bf21c6`: **0 hits** (sig_miss=0)
- `E9782_RM_DISPATCH abs 58bcb0`: 0 hits; `E9782_PIN_HANDLER abs bf3c4a`: 0 hits
- `E9782_BOARD_POST abs bf2a46`: 12 hits, all in the boot phase (icount 164.6M..172.9M)
- positive control `ctl_cp_sys_ev_notify`: 6198 hits (CP alive across the window)

AP side (`ap/uart0.log`, 408 lines): Linux boot (root ext2, eMMC init) and the camera app
stack running (BSA_trace / BTM_SetTraceLevel at 33.5 s guest time); no SD/mmc host lines -
the configuration carries no SD-card fixture, so the RM (media detect) thread has no card
state change to hold.

Interpretation: within the bounded window (cold boot -> CP epoch 34800) the co-sim AP runs
av-cam but never issues `SetRMDATAHold`; the `0x902808C1` landing is never reached. This is
a bounded negative, not an absence proof for all configurations.

## 3. Conclusion

- [O] The five-queue av-cam front family map on the CP side is complete and every handler
  belongs to the board daemon family (ledger names: `Front_SubCmd2_Handler 0xBF2A22`,
  `Front_SubCmd3_Handler 0xBF1D7A`, `Front_SubCmd4_Handler 0xBF219E`,
  `Front_ADC_Query_Handler 0xBF2066`).
- [O-neg] The co-sim AP does not issue the RM-hold command in its boot window; F31-H22 is
  **decided with a modelled boundary**: the chain (E9780 issuer, E9781 CP landing) is
  structurally complete and needs no model, but it is not exercised because the
  configuration has no media-detect activity.
- [I] The run that would exercise the chain for the first time needs SD/media-detect
  activation in the F31 lineage (sd-slot + sd-card-detect + the M0/E9461 card fixture, if
  available under the lineage binary) with the same gates. That is the follow-up row.
- [U] whether the RM thread would issue `SetRMDATAHold` on card insertion in this lineage;
  the senders of the other five command ids beyond the counts in the E9780 background job.