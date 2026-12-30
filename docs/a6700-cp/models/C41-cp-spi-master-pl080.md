# C41 CP SPI master and PL080 DMA

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Added 2026-12-25 (E6700067).

## Identity

- Side: CP (Cetus, AArch32).
- Block: SPI master to Adam and the two PL080 controllers.
- Base / IRQ: SPI `0xF101C000 + n*0x100`; PL080 `0xF1058000`, `0xF1059000`, INTID 378 + channel; request lines 4/5 SPI, 8/9 lens UART [O].
- Clocks, resets and nets: [U].

## Status and options

- **model**, default on. One PL080 device serves the lens and the SPI master.
- Options (`=off` controls): `cp-aspi`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Memory-to-memory channel: linked list, terminal count, interrupt `378 + channel` | E6700073 | VFX look tables (channel 5) | yes | [O code]; two widths are an error |

## Code

- hw/misc/a6700-aspi.c, hw/misc/a6700-pl080.c.

## Contract

- DesignWare SPI master, 16-bit frames [O static].
- Per descriptor a 16-byte frame, data in blocks, a 16-byte status; each phase has a ready pin [O static].
- Adam end: PL022 slave `0x01009000` and its DMA; wires CP P0.7 to Adam 3.4 and Adam 3.6 to CP P17.4 [I].
- Bytes move at once, no bus timing [A].

## Open

- Meaning of the exchanged data [U].
- Other request lines not modelled [U].

## Records

- E6700067, E6700073
