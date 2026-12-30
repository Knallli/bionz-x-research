# C39 CP still development units

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Added 2026-12-25 (E6700067).

## Identity

- Side: CP (Cetus, AArch32).
- Block: detection jobs, DCVP, CamCore CDET, SPC, MBL, VFX and resize engines of a still.
- Base / IRQ: DCVP `0xF54C0000` (INTID 0x93); per core n `0xF4n00000`, `0xF4n10000`, `0xF4n20000`; CDET `0xF3820000`/`0xF3920000` [O].
- Clocks, resets and nets: [U].

## Status and options

- **model**: the units end their jobs; the pictures come from the model's own pixel math (stand-in quality [A]). Default on.
- Options (`=off` controls): `cp-camcore-events`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c, hw/misc/a6700-develop.h, hw/misc/a6700-arw2.h.

## Contract

- The resize engines apply the frame stage, so the still thumbnail has its black bars (E6700076); they scale a one-plane compressed 10-bit YC source for the movie thumbnail (E6700073).
- The still JPEG and thumbnail use the live unit's tone curve (E6700076) [U which unit].
- A job end drops GO on the unit's DMA ports; a port that keeps GO refuses the next start [O].
- Main 6192x4128, screennail 1616x1080, thumbnail 160x120; output packed 4:2:2 [O sizes][A packing].
- Detection units report nothing found; no other output of them is written [A].

## Open

- Sony's image pipeline is not modelled.
- HEIF: no HEVC encoder.

## Records

- E6700067, E6700073, E6700076
