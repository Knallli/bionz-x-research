# E9813 — the standin-wake-cmd stand-in fires and raises the decoded doorbell line, but the CP ring scan 0xBD25AE is index-driven and does not consume the out-of-band slot

Date: 2026-12-11. Round E9813, the playbook §2c item 4 fallback (opt-in `standin-*`)
for the wake delivery that stays open behind F31-H28. Machine change in the emulators
checkout; one gated run from the saved rung. No camera, no host `/dev/mem`, Ghidra MCP
read-only. The run is a stand-in line, not a firmware observation.

## Question (as opened by E9808/E9811)

The display-service wake chain is dormant end to end because nothing delivers the
daemon wake. §2c items 1–3 are exhausted (probe E9804, AP-side rows E9805/E9806,
vcom peer is the external producer). The remaining fallback is an opt-in stand-in that
fabricates the AP command the receiver would accept: a message with byte 0 = 1 into the
CP command queue `0x901502C7`, so dispatcher `0x234768` case 1 calls the wake slot
`0x731F68` -> `Display_Info_Msg_Send 0x73218C` -> posts `0x902804B6` -> daemon advances.
This round implements that stand-in and asks whether it delivers.

## Machine change [O]

Emulators checkout `Cp/Devices` commit `5b21ae5` (amended): a new machine option
`standin-wake-cmd` in `hw/arm/sony-a6700-cp.c` (+246 lines), default off. When on, at
the configured fire epoch the machine writes a fabricated command slot into CP shadow
RAM at a fixed PA and raises the CP doorbell line directly on the GIC input
(`qdev_get_gpio_in(gic, CP_LINK_SPI_CH0/CH1)`, INTID 290/289, held 1 ms via a one-shot
timer, mirroring `CP_LINK_BELL_HOLD_NS`) so it works without the `cp-link` chardev. Only
`cp-dmac-model=on` is required. Binary `standin-e9813-2e5b0d15`
sha256 `2e5b0d1565495b0c753f7e31ae61feca2601d620fd83b13c737e57c262550048`.

The stand-in is named `standin-wake-cmd`, never default-on, and its rung lineage is a
stand-in line. It is not a hardware model and its message format is the receiver's own
decode (byte 0 = 1 on the CA queue), per §2c item 4.

## Run — `gate-standin-e9813-wake-c2` (from rung `e9772c-e36004`, log-only) [O]

Receipts `/home/simon/a6700-runs/gate-standin-e9813-wake-c2/` (+ `.runspec.json`,
`.gate.json`). The stand-in FIRED: `cp/stderr.log` shows the body written at shadow off
`0x1e000`, the slot at CP PA `0x3f82420`, and the doorbell line raised directly. Gate
counts over the window:

| gate | addr | hits |
|---|---|---|
| E9813_DISPATCH | 0x234768 | 240 |
| E9813_RXPOST | 0x55F8BE | 248 |
| E9813_CONTROL | 0x1E396C | 1916 |
| E9813_WAKESLOT | 0x731F68 | **0** |
| E9813_WAKESEND | 0x73218C | **0** |
| E9813_DAEMON | 0x58FD94 | **0** |
| E9813_MONITOR | 0xBFC908 | **0** |

DISPATCH 240 matches the E9809 baseline and RXPOST 248 sits at it, so the CP scheduled
and received normally; the stand-in's slot produced no dispatcher case-1 dispatch and the
wake chain stayed dormant. **The wake was NOT delivered.**

## Root cause — the ring scan is index-driven [O]

Static decode of the CP ring scan `FUN_00BD25AE` (`a6700_disasm`, typed per F-214) shows
it does NOT scan slots for a ready flag. It is index-driven:

1. It reads a ring-control base from `[ring_state+4]`.
2. It loads an index pair: `A = LE32[base+0..3]`, `B = LE32[base+4..7]` (the byte
   assembly at `0xBD25C4..0xBD25F6` is clean little-endian for both).
3. `cmp A, B`; equal -> ring empty, return no slot.
4. Otherwise it computes the slot address by scatter: `slot = base + ((r4|r3) << 5)`
   where the scatter mask is `0x7FFE0` applied to `(A+1)<<2` (`and.w r4, r4, r3, lsl #2`),
   i.e. the slot PA is derived from the index, not found by flag scan.

Rung read (`a6700_ram`, rung `e9772c-e36004`) confirms the base and the empty pair:
`[0x3F80000] = 0x36`, `[0x3F80004] = 0x36` (both equal = empty at rung time).

The scatter was inverse-verified against the real AP slots the run logged
(`cp/stderr.log`): with base `0x3F80000`, index+1 = 115 -> `0x3860`, +116 -> `0x3880`,
+117 -> `0x38A0`, and the log carries `slot CP PA 0x3f83860 / 0x3f83880 / 0x3f838a0`
(x4 each). The formula reproduces the AP's slot PAs exactly.

> **Correction (E9814, 2026-12-11, in place; record not rewritten):** the scatter match
> above measured the emulator's AP **write** positions (the `cp_peer_pull_note` log), which
> E9814 showed are NOT the scan's **read** base. The scan base is the runtime pointer
> `[ring_state+4] = [r4+0x30]` (the receive thread sets `ring_state = r4+0x2c` at `0x55F442`),
> so `0x3F80000` here is an unverified assumption, not a confirmed base, and the page+0x0/+0x4
> pair (54/54) is distinct from the E9240 HIGH tail `+0x2004` (26). The core conclusion (the
> scan is index-driven, a fixed-PA slot is invisible to it) is unaffected; see
> [E9814](9814-a6700-the-cp-ring-scan-0xbd25ae-is-confirmed-on-the-receive-path-but-its-base-is-the-runtime-pointer-and-the-e9240-high-window-tail-is-a-distinct-index-set.md),
> claim C9424.

## Inference [I]

The stand-in wrote its slot at a fixed PA (`0x3f82420`) out of band. Because the scan
computes the slot address from the ring index pair, a slot at any PA that is not the
current `scatter(A+1)` is invisible to the scan, and the index pair (unchanged by the
stand-in) still reads empty. The fixed-PA injection therefore cannot deliver the wake.
To deliver, the stand-in must integrate with the ring index protocol: place the slot at
the address the scan will compute and make the index pair read non-empty at the matching
position — which requires the producer/consumer index roles and who advances which word
to be traced against the AP ring writer first (see limits).

## Limits and next step [U]

- The producer/consumer roles of `[base+0]` / `[base+4]` and which side advances which
  word are not settled by this static pass; the scatter is verified but the update
  protocol is not. A probe result here would be `[A]` diagnostic only.
- The wake delivery to `0x902804B7` stays the single open link. Statics negative
  (E9800/E9801/E9802), probe recorded (E9804), key-navigation negative (E9805),
  playback structurally unreachable (E9806), daemon wake never repeats (E9807), repeat
  source named as the vcom frame (E9808), wake path armed end-to-end (E9809), AP-side
  CA id producer refuted (E9810), responder unnamed (E9811), responder + receiver
  settled (E9812). Fabricating the wake message stays rejected (E9791); this round's
  stand-in is the §2c item 4 fallback and its first attempt is recorded negative.
- Next step: trace the AP ring writer (who advances `[0x3F80000]` / `[0x3F80004]` and at
  what scatter position slots are written) and revise the stand-in to write at the
  computed slot address with a matching index update, or record the boundary that the
  ring index protocol is the model gap.

## Repeatability

- Emulators `5b21ae5`; binary `standin-e9813-2e5b0d15` sha256 `2e5b0d15…50048`.
- Build: `sh build_qemu.sh /home/simon/qemu-a6700-build/q11.1.4/qemu-11.1.4
  /home/simon/qemu-a6700-build/standin-e9813` with `A6700_BIN_ID=standin-e9813`.
- Gates: `artifacts/a6700-boot/gates/e9813_standin_gates.txt` (7 gates).
- Run: `python -m tools.research.a6700_gate_run --preset e9772-head --rung e9772c-e36004
  --gates-cp artifacts/a6700-boot/gates/e9813_standin_gates.txt
  --name gate-standin-e9813-wake-c2` with `A6700_REBIND_QEMU=2e5b0d15…50048`.
- Rung RAM read: `a6700_ram` at `0x3F80000` (4 words) on rung `e9772c-e36004`.