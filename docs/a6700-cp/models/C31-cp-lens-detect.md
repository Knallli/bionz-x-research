# C31 CP lens detect

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP lens detect.
- Base / IRQ (as recorded): P17.21, Backup `0xF90AA4`/`0xF90AA5`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status: **model**. A generic lens is attached from power-on (no hot plug); the CP reaches LIF state 6 and keeps the connection [O]
- Options (`=off` controls): `cp-lens` (the lens, default on), `cp-lens-mf` (its AF/MF switch at MF, default on; `=off`: AF), `cp-fopd-events`, `cp-lens-detect-open`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/misc/a6700-lens.c (device: UART, DMAC `0xF1058000`, CS and detect lines), hw/misc/a6700-lens-proto.h (frames and replies; host test tests/test_a6700_lens.py).
- hw/arm/sony-a6700-cp.c: `cp-lens`, the lens V line (event unit 2 input 19).

## Contract

- Frames: `F0`, length, type, sequence, items, byte sum, `55`; item length table at CP `0x11D4E0E` [O].
- Start-up: items 0x01, 0x07, 0x0B, 0x08, 0x09, 0x0D, 0x10, 0x0A [O]. The values are a neutral 35 mm F2.8 to F22 lens [A].
- After each V the lens sends two frames of its own with the requested blocks: item 0x05 and item 0x06. In one frame the CP's parsers lose the 0x05 blocks [O]. Their sequence byte must be the CP's V counter (0 to 0xEF); 239 wrong V in a row end the connection [O]. That the lens takes it from the CP's last frame plus one is [I].
- AF/MF switch: capability item 0x08 byte 0x0D bit 0, position block 7 byte 2 bit 1 (set = MF [I]) [O].
- Aperture code `0x1000 + 256 * Av`; the body's per-V item 0x03 payload byte 3 drives the aperture [O]; 0x2F does not follow the F-number [O].
- Focus: item 0x1F names two positions, the reply ends the scan, 0x1C stops, 0x1D moves; finite speed [A]. Block 0x43 marks scan frames [O]; block 0x41 word 0 is the focus position [I].
- `cp-fopd-events`: FOPD focus detection start and end once per sensor frame (`SVR + 1` camera V); result registers follow a focus curve by field kind and the contrast at the current exposure (E6700074) [I], partly [A]. Lens scene distance option `cp-lens-scene`.
- Per-V block `0x42` reports the focus depth (range 263 units [A]); item `0x3C` is a signed speed; `0x1D` with flags type 3 is a move by distance; `0x1F` honours its direction bit and moves at its commanded speed (E6700074).

## Open

- AF-S locks in one run (E6700074); AF-C is open, [I] it needs phase detection.
- Release lag about 2 s before the first shot after a half press.
- Zoom, stabiliser, firmware identity and hot plug are not modelled.

## Records

- E9772, E6700063, E6700068, E6700074
