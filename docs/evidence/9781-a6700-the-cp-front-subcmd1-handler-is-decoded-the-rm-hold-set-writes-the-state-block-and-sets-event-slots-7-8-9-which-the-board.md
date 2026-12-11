# E9781 — the CP Front_SubCmd1_Handler is decoded: the RM-hold SET writes the state block and sets event slots 7/8/9, which the board daemon pin family consumes

- Date: 2026-12-11
- Round: E9781 (F31-H22 static pass; no new run)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H22 (CP-side landing of the AP-issued RM-hold command)
- Labels: [O] observed/static decode, [I] inference, [U] unknown
- Inputs: `cpapp-b.bin` (Ghidra MCP read-only, variant v7), `libInfraMediaDetect.so` disassembly, ledger program `ap:av_cam` (new this round, user-authorized).

## 1. Question

E9780 named the AP-side issuer (`InfraMediaDetectThreadRM::SetRMDATAHold` -> MWF event
`0x82C40153` -> av-cam Front Resource MP -> relay queue `0x902808C1`). This round decodes
the CP landing: what `Front_SubCmd1_Handler 0xBF21C6` does with the message, and whether
the chain reaches the board/CA-notify family.

## 2. Findings (all [O], typed decode Ghidra v7 + project tools)

### 2.1 `Front_SubCmd1_Handler 0xBF21C6` decoded

Message layout: `[0]` = mode byte, `[1]` = hold-kind flag, `[2]` = status, `[3..6]` = data.

- **mode 1 (SET):** `FUN_00BFCB92()` (lock) -> `FUN_0058BCB0(msg)` (dispatch) ->
  `FUN_00BFCB98()` (unlock); on error status != 0 returns; on success calls
  **`Board_Event_Post(2, 0, 4, 0xC, msg+3, 1)`** — the board daemon poster of E9775/E9776.
- **mode 0 (query):** `FUN_00BFC69E()` -> state bytes `+0x10..+0x13` of the state block,
  packed bit-by-bit into the reply `[3..6]`, status 0. No post.
- other modes: status 1, return.

### 2.2 `FUN_0058BCB0` = `Front_RM_Hold_Dispatch`

`iVar4 = FUN_00BFC6FA()` (state block); `switch(msg[1])`:

| hold kind | action |
|---|---|
| 0 | bits 0-2 of `[iVar4+0x14]` := msg[3] bits; `Front_Event_Slot_Set(7)` + `(8)` |
| 1 | bit 0 of `[iVar4+0x14]` := msg[3] bit 0; `(7)`; `(8)` guarded by `DAT_01ACDE30` |
| 2 | bit 1 of `[iVar4+0x14]` := msg[3] bit 1; `(8)`; guarded by `DAT_01ACDE30` |
| 3 | bit 2 of `[iVar4+0x14]` := msg[3] bit 2 |
| default | status 2 |

then `Front_Event_Slot_Set(9)` on the fall-through paths.

### 2.3 State block and event slots

- `FUN_00BFC6FA` returns **`&DAT_010B9E88`** — the front/RM state block (24 callers, all in
  the `0xBF`/`0x58` front-resource family).
- `FUN_00BFC9EE(n)` = **`Front_Event_Slot_Set`** on the array at **`0x16B2150`**:
  0x42 entries of 0x10 bytes; sets `+0 := 1` when `+2 == 0` and `n < 0x42` (20 callers
  across the family; the RM-hold path uses slots 7/8/9).
- The slot checker family (`FUN_00BFCC06` region, `a6700_binsearch consts 0x16B2150`:
  14 construction sites, all in `0xBFCCxx`): checker `FUN_00BFCCFA`-family tests `+5`,
  clears `+3`; its **9 callers include `Board_PinState_Handler 0xBF3C4A`** — the E9777
  CA-notify feeder. The RM-hold event slots are therefore consumed by the board daemon
  pin family; the internal slot-consumer detail map stays a follow-up [U].

### 2.4 AP side confirms mode 1

`InfraMediaDetectThreadRM::SetRMDATAHold` (libInfraMediaDetect.so `0x10508`):
`mov w2, #1; strb w2, [x29, #0x30]` — the mode byte is **1 (SET)**; payload from
`RMDATAInfo` (flag at `+0x12` -> msg[1], device id at `+4` selects the path). The len-4
payload matches the `0x902808C1` relay length (E9780).

### 2.5 Ledger

New ledger program **`ap:av_cam`** (raw LIRO image, sha256 `d31bdf03…80ad` = the E9216
identity; ledger addr = 0x100000 + file offset): 12 function names (Front Resource MP
family + the six sub-command handlers) and the module-name string label. CP ledger:
`Front_RM_Hold_Dispatch` (0x58BCB0), `Front_Resource_State_Block` (0xBFC6FA),
`Front_Event_Slot_Set` (0xBFC9EE), labels `front_event_slots` (0x16B2150) and
`front_resource_state_block` (0x10B9E88). `annotations check`: 0 errors.

## 3. Conclusion

- [O] The AP->CP chain is structurally complete: `SetRMDATAHold(mode 1, kind, bits)` ->
  `0x82C40153` -> av-cam `0x2F9B78` -> relay `0x902808C1` -> CP `0xBF21C6` ->
  state block `0x10B9E88+0x14` + event slots 7/8/9 + `Board_Event_Post(2,0,4,0xC)` ->
  board daemon family, whose pin handler (`0xBF3C4A`, E9777) consumes the event slots and
  feeds the CA-notify path. The CP side needs no model (all named firmware behaviour).
- [I] The remaining co-sim question is AP-side only: whether the co-sim AP stage starts
  `InfraMediaDetectThreadRM` and issues `SetRMDATAHold` at all (run question; gate av-cam
  `0x2FB2B0` or CP `0x5903FE`/`0xBF21C6`).
- [U] internal slot-consumer map of `0x16B2150` beyond the checker family; senders of the
  other five command ids (E9780 background job: `0x82C404D3` has 3 construction sites in
  the tree, files pending in the job log).
- Tools: Ghidra MCP read-only (`cpapp-b.bin`), `a6700_disasm disasm` (arm64),
  `a6700_binsearch consts`, `tools.research.annotations` (ledger program `ap:av_cam`
  created per user authorization 2026-12-11). No new run, no machine-code change.