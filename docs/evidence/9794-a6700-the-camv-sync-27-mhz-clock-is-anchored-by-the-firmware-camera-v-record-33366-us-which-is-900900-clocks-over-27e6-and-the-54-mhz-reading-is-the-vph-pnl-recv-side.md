# E9794 — the camv-sync 27 MHz clock is anchored: the firmware camera V record holds 33366 us = 900 900 clocks / 27 MHz, and the 54 MHz reading is the VPH_PNL/RECV side

- Date: 2026-12-11
- Round: E9794 (F31-H13 decision round; no new run; comment-only code change)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H13 (open -> supported)
- Labels: [O] observed, [I] inference, [A] assumption, [U] unknown
- Inputs: run `e9792-c1` receipts (`/home/simon/a6700-runs/e9792-c1/cp/stderr.log`,
  121 `a6700-cp-camv-sync` model lines; the run used the emulators tree at
  HEAD `1aadf24`, QBIN `fm-e9789`), Ghidra static reads of `cpapp-b.bin`
  (read-only, port 8089-8092), the row's own owner_note and discriminator.

## 1. The row and its static alternative

F31-H13 is the model contract of `cp-camv-sync` (needed for default-on). The
model (E9767) is already implemented and default-on (`camv_sync = true`, owner
decision 2026-12-10). The open [U] is the clock: *"27 MHz for this generator
against the 54 MHz reading of E9648 for VPH_PNL/RECV [U which is right, or
whether input 22 sees every second period]"*. The row's discriminator offers a
static alternative — *"decode the clock source of the MTG camera generators
against the E9648 period table"* — because the camera discriminator (owner read
of `0xF5410888`, `0xF5411414`, `0xF48300E0`/`0xF4830020`) needs camera access,
which is unavailable in this session. The static alternative is the route taken.

## 2. [O] The decode chain (Ghidra `cpapp-b.bin`, read-only)

- `FUN_00b0b682` (0xB0B682) is a per-mode camera V period constant table. Its
  default mode (param_1 not 1/2/3) returns `uVar1 = 0x8256` = **33366** (us).
  The other modes return 40000 (25 Hz), 41708 (23.98 Hz), 41666 (24.0 Hz) — a
  frame-period-per-mode table.
- `FUN_00b0b746` (0xB0B746) is the timing record initialiser. It calls
  `FUN_00b0b682(mode, 0, rec+7, rec+9, rec+0xb)`, so `uVar1` (33366) lands in
  `rec[0xb]` = byte **+0x2C**. It then derives
  `rec[0xc] = rec[0xb] >> 2` -> +0x30 = 33366/4 = **8341**, and
  `rec[0xd] = rec[0xb] >> 3` -> +0x34 = 33366/8 = **4170**.
  All three C9366 timing-record fields (record `0x1695970`: +0x2C = 33366,
  +0x30 = 8341, +0x34 = 4170) are reproduced by this one function — the
  decisive link between the constant table and the firmware's camera V period.
- The camera generator period word is `0x800DBF23` -> 900 900 clocks (E9646;
  C9366: every MTG camera generator — CAMLV `+0x878`, CAM0_1 `+0x888`,
  CAM0_2 `+0x898`, CAM1_1 `+0x8A8`, CAM1_2 `+0x8B8`, DMYCAMLV/0/1
  `+0x8C8/+0x8D8/+0x8E8` — holds this word).
- **900 900 clocks / 33 366 us = 27.0 MHz exactly.** The firmware's own camera
  V period record is consistent only with a 27 MHz camera generator clock.

## 3. [O] Receipts (e9792-c1)

- `MTG CAM0_1 enabled (reg 0x800dbf23): camera V every 33366666 ns` — the model
  period (33 366 666 ns) matches the firmware record (33 366 us) exactly.
- `unit 0 timer 7 started: mode 16, compare 355186, counter 335187 (in 19999 us)`.
- e9767-c3 ran without `FW: HS jump` or int_HS timing errors at this rate
  (C9365/C9366); the int_HS chain re-arms at `+0x34` = 4170 us.

## 4. Decision

F31-H13 is **decided (supported)**:

- The camera generator family counts at **27 MHz** — the E9767 model reading is
  correct. Anchored [I-strong] by the firmware record arithmetic (33366 us =
  900 900 / 27e6, §2) plus E9646's design-time arithmetic (0x800DBF23 =
  27 MHz x 1001/30000, one NTSC frame).
- E9648's **54 MHz** reading is for the VPH_PNL/RECV output side (CHG_CLK table,
  VEF DOWNCON) — a separate reading, not a contradiction. The VPH_PNL model
  (E9644/E9793) uses 54 MHz -> 16.68 ms frames (59.94 Hz), receipt-confirmed in
  E9793. The same period word 900 900 therefore means 33.366 ms in the camera
  domain and 16.683 ms in the output domain.
- The *"input 22 sees every second period"* alternative (generator 54 MHz
  prescaled to 29.97 Hz events) also fits the 33366 record numerically, but is
  less parsimonious (an extra prescale stage no evidence names) and contradicts
  the design-time framing of the period word in 27 MHz units. Considered and
  set aside; recorded as residual, not rung-relevant.
- The camera discriminator was **not performed** — no camera access in this
  session; recorded as unavailable, not as passing.
- Residual model assumptions accepted as not rung-relevant (the row's own
  reading): timer mode bits 1, 3, 0x41 [U]; unit-0 inputs 0x15/0x1D and event
  0x19 [U]; free-running counter [A]; input 22 = CAM0_1 wiring [A] (the
  firmware does not name the wiring; all camera generators hold the same word).

## 5. Code change (emulators `da38918`, comment-only)

`CP_CAMV_CLK_HZ` in `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` was labelled
`/* [I] E9767: 900,900 clocks = 33,366 us */`. The comment is upgraded to the
E9794 anchor (27 MHz anchored by the firmware camera V record; E9648's 54 MHz
is for VPH_PNL/RECV). No behavior change — the model already ran at 27 MHz.

## 6. Repeatability

- Receipts: `grep "a6700-cp-camv-sync" /home/simon/a6700-runs/e9792-c1/cp/stderr.log`.
- Static: Ghidra `cpapp-b.bin` — `FUN_00b0b682` (0xB0B682), `FUN_00b0b746`
  (0xB0B746); constant 0x8256 via `python -m tools.research.a6700_binsearch
  consts 0x8256 --cp --only-hits`.
- Code: `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` — `CP_CAMV_CLK_HZ`,
  `cp_camv_period_ns`, `cp_camv_tick`.