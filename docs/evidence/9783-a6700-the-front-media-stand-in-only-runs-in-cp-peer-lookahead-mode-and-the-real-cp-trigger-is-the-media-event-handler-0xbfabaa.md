# E9783 — the front-media stand-in only runs in cp-peer lookahead mode, the real CP trigger is decoded (media event handler 0xBFABAA), and the gate-run tool gains --sd-card

- Date: 2026-12-11
- Round: E9783 (F31-H23 run round: SD activation attempt, tool friction fix, CP trigger decode)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, materially progressed)
- Labels: [O] observed, [O-neg] observed negative, [I] inference, [U] unknown
- Inputs: runs `e9783-c1` (refused receipt) and `e9783-c2` (receipt, verdict reached);
  `cpapp-b.bin` (Ghidra MCP read-only, variant v7); emulators checkout read-only.

## 1. Question

F31-H23: exercise the AP->CP front-command chain once in co-sim. E9782 showed the chain is
never exercised without SD/media-detect activity, so this round activates the M0/E9461 SD
contract (`sd-slot`, `sd-card-detect`, `cp-front-media=16000`) under the E9782 gates.

## 2. Findings

### 2.1 [O] Run c1 refused: machine options belong to the AP machine

`e9783-c1` (receipt kept): the SD machine options passed through `CP_MORE` reached the CP
QEMU, which refused the unknown properties and exited 1 within 0.1 s (harness refusal,
exit 30). `sd-slot`, `sd-card-detect` and `cp-front-media` are properties of the AP machine
(`sony-a6700.c`), never of the CP machine.

### 2.2 [O] Tool fix: `--sd-card` (user-authorized friction fix, same day)

`tools/research/a6700_gate_run.py` gains `--sd-card PATH`: it sets `A6700_SD` (not one of
the managed/legacy/dropped variables, so it reaches the harness and the AP runner by
inheritance; `a6700_run` creates the per-run `sd.qcow2` overlay from the raw fixture and
adds `-drive if=sd,index=1,format=qcow2`), and adds the AP machine options `sd-slot=on`
and `sd-card-detect=on` (deduped against caller-given options). Helper `sd_card_inputs`
with test `test_sd_card_inputs` (tests/test_a6700_gate_run.py, green).

### 2.3 [O-neg] Run c2: the chain still does not exercise - the stand-in is inert in co-sim

`e9783-c2` (receipt; preset `e9772-head`, `--sd-card` fixture sha256 `e7929fc4..7f33`,
`--ap-opt cp-front-media=16000`, bound epoch 34800, verdict reached, 372.5 s):

- the AP runner created `ap/sd.qcow2` (overlay of the fixture) and the AP QEMU command
  line carried the three AP options (tool-verified);
- `E9782_RM_HOLD_LANDING` (0xBF21C6), `E9782_RM_DISPATCH` (0x58BCB0) and
  `E9782_PIN_HANDLER` (0xBF3C4A): **0 hits each**; `E9782_BOARD_POST`: 12 boot-phase hits;
  control: alive across the window.
- **Root cause (emulators read-only):** the `cp-front-media` emitter lives in
  `a6700_cp_peer_page` (`A6700CpStub`) - the cp-peer **stand-in** path. In co-sim
  `cp-peer` is off (the real CP machine serves the link; `ap/model.log` lists `cp-peer`
  under `stand_in_off`), so the emitter never runs regardless of the option. The emitter
  additionally requires `s->stage >= 3` while the `cp-peer-stage` parameter defaults to 2.
- c2 is therefore an instrumented demonstration that the stand-in path is inert in
  co-sim; it is not evidence about AP behaviour.

### 2.4 [O] The real CP trigger is decoded

Ghidra (`cpapp-b.bin`, v7): the emulator comment's `FUN_00af2cac` attribution mislabels
the function - the front-media notify sender is **`FUN_00BFACAC`** (found via
`a6700_binsearch consts 0x8028017C`, one construction site 0xBFACB6/0xBFACCE):

- allocates 7 bytes for queue `0x8028017C` (`FUN_00559190`), fills `{2, 0, 0, b3, b4, b5, b6}`
  from the media state, sends with `osal_snd_msg 0x558AC4`, then posts
  `Board_Event_Post(..., 0x13, ...)` (op 0x13); the last notify pointer lands in `0x19D71C8`.
- Sole caller **`FUN_00BFABAA`** (the media event handler): copies `msg[0x10..0x13]`
  (EnFlag, rm1..rm3 {hold bit 0, port_state bit 1, RemoveCnt}) into the media state
  `0x19D71D4..DA`, switches on `FUN_00BFCC66` (the event-state checker of the
  `0x16B2150` slot family, E9781): states 1/2/3 each send the notify and clear the slot
  (state 3 first commits through `0xBFAB52`/`0x612240` at `0x1A69201`).
- `FUN_00BFABAA` has **zero static callers** - it is a registered callback (board/pin
  family; it is not in the `0xBF2288` registration table, so its registration site is [U]).

## 3. Conclusion

- [O] Activating the M0 SD contract in co-sim does not exercise the chain: the
  `cp-front-media` stand-in belongs to the cp-peer lookahead mode and is inert in co-sim.
- [I] To exercise the chain in co-sim, the REAL CP path must fire: something must set the
  media event state (1/2/3 of the slot family) that drives `FUN_00BFABAA` - i.e. the CP-side
  card/media sensor hardware behind it must be identified and modelled in the CP machine,
  or the stop is recorded as a boundary. The AP-side SD fixture alone cannot do it (the
  notify originates on the CP).
- [U] the CP hardware source behind the media event (sensor GPIO/register feeding the
  slot-family event state); the registration site of `FUN_00BFABAA`.
- Ledger names (E9783): `Front_Media_Notify_Send` (0xBFACAC), `Front_Media_Event_Handler`
  (0xBFABAA). Tool: `--sd-card` + test; DEV_FRICTION entry for the CP_MORE pass-through
  stands, superseded for SD by `--sd-card`.