# C40 CP OPD unit and sensor exposure

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Added 2026-12-25 (E6700069).

## Identity

- Side: CP (Cetus, AArch32).
- Block: OPD statistics unit and the exposure of the test scene.
- Base / IRQ: OPD `0xF3590000`, APB page `0xF3591000` [O].
- Clocks, resets and nets: [U].

## Status and options

- **model**, default on. Shares the page with C25 (`cp-idt-sa`, off by default).
- Options (`=off` controls): `cp-opd`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (`cp_opd_job`).

## Contract

- Job kick: write 1 to `+0x310`; result buffers from the work area base word; status 0x1000 [O code].
- The job also writes the EC result block's eight area sums, at a fixed offset from the output area named in `0xF35917DC` (E6700074). Stand-in [A]: rectangles and gain byte come from fixed CP RAM addresses (v2.00 only).
- A live picture takes the shutter of the sensor frame before and the gain at once; the tone curve of the CamCore units (`0xF3x3BD00`) is folded into the displayed pictures, not into statistics or RAW; photo input 0.25 [A] (E6700076).
- 99 zones of 12 bytes: count and two sums; the second sum is the brightness [O].
- Exposure = shutter position x sensor gain / N^2 of the lens aperture; gain = 4095 / (4095 - code) [O code]; unit count per frame fitted [A].
- EC area sums (`+0x4F28`) are written to both result slots, distance `0xA000` [I]; the CP has one address list per slot [O] (E6700073 section 3.6, emulators `318b87f`).

## Open

- F11 and F2.8 stills match within 2 % (E6700076).
- The s709 look tables are not applied.
- Movie metering source [U].

## Records

- E6700069, E6700074, E6700076
