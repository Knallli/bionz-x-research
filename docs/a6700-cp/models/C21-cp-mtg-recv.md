# C21 CP MTG sync channel RECV

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CP MTG sync channel `RECV`.
- Base / IRQ (as recorded): period `0xF5410A30`, counter `0xF54115BC`, INTID `0xFB`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (edge pulse per period while enabled; 27 MHz unit [A]); status bit 28 of `0xF5410800` read-side model
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-mtg-recv-tick`, `cp-mtg-status`; opt-in PROBE `cp-mtg-recv-period-ns`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level).

## Open

- timing-table boot row, GIC trigger type

The receive tick is also latched into the unit-2 channel-3 capture (E6700073); it is the frame-count base of the AP's sys-V counter.

## Records

- E9550, E9551, E9607, E6700073
