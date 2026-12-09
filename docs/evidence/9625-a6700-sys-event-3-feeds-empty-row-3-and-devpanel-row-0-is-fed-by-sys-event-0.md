# E9625 - sys-event 3 maps to row 3, which is empty; sys-event 0 feeds DevPanel's row 0 and its raiser is not identified; the INT_NO_ZPD names of E9519 and E9550 do not apply to these INTIDs

- **Date:** 2026-12-09. **Scope:** CP side only. Capstone decode and Ghidra read-only use of `cpapp-b.bin` (Ghidra instance `ghidra-cp`; no save), ROM and RAM reads, and gate-only runs with one observer-free control, all from rung `e9590`. No camera, USB, SD, `/dev/mem`, firmware or capture write; no emulator source edit; no tracked-file edit; no commit.
- **Labels:** [O] observed (CP bytes, ROM and RAM reads, gate log lines of a run); [I] inference; [A] assumption; [U] undetermined; [O-neg] gate with 0 hits in a stated window; [A] owner-reported state where marked.
- **Corrections in this record:** E9624 section 1 item 2 and section 3 (event 3 maps to row 3, not row 0); E9519 and E9550 (the `INT_NO_ZPD_*` names).
- **Related:** E9624 (the tick fan-out), E9623 (the walker and sweep chain), E9596 and E9598 (the VPH sync INTIDs), E9550 and E9551 (the MTG RECV channel), E9211.
- **Note:** `artifacts/a6700-boot/analysis/notes/e9625/e9625_event3_source.md`; launchers `artifacts/a6700-boot/analysis/notes/e9625/launch_g1.sh`, `launch_g2.sh`, `launch_g3.sh`, `launch_ctl.sh`; gate files `artifacts/a6700-boot/gates/e9625_cp_gates.txt` and `e9625b_cp_gates.txt`.

## 0. Corrections to earlier records (read first)

1. **Event 3 is not row 0.** [O] The ROM table `0xD02B98` (8-byte `(event, row)` words) reads `(5,5) (7,7) (8,7) (0,0) (1,1) (2,2) (3,3) (4,4) (6,6) (9,8)`. The notify ISR `0x1E396C` (`movw r1,#0x2B98; movt r1,#0xD0`, loop `ldr r2,[r1,r0,lsl#3]; cmp r2,r4`) compares the **first** word with the event id and returns the **second** word as the row. So event 3 -> row 3. This corrects E9624 section 1 item 2 and section 3 (`event 3 -> row 0`, and `row 0 is fed by event 3`). [O]
2. **Row 0 (DevPanel) is fed by event 0**, not event 3 (ROM `(0,0)`). Event 0 has no INTID handler (section 2), so the source of the DevPanel fan-out is unidentified. [O] and [U]
3. **The ZPD names of E9519 and E9550 do not apply to these INTIDs.** The INTID-indexed name array `0xE8CB98[INTID]` (the E9550 finding, re-verified here) gives: `0xF5` `O_V_SCK1_MONAB`, `0xF6` `O_V_SCK1_MONCD`, `0xF7` `O_V_SCK1_EXT`, `0xFB` `RECV`, `0xFD` `STMV`, `0xCA` `REF_HD_X2`, `0xCD` `REF_24_X2`, `0xA2` `ZPDPRE`, `0xC5` `VPH_PALV`, `0xC6` `VPH_NTSCV`. The strings `INT_NO_ZPD_*` belong to INTIDs 5, 6 and 7, which is a slot-indexed read of the same array (see E9550). So E9519's `INT_NO_ZPD_GENERAL` name for INTID `0xFB` and the `INT_NO_ZPD` names of E9550 are void for these INTIDs. [O]
4. **Row 3 is empty at runtime** (section 4). Even if event 3 fired, the fan-out to row 3 would send to nothing. [O]

## 1. Answer in short

1. **Event 3 source chain (static, [O] unless marked):** MTG DPLMONCD pulse generator (period word `0xF54109D0`) -> SCK1 output sync `O_V_SCK1_MONCD` -> GIC INTID `0xF6` (SPI line 214) -> INTNO record slot 6 -> handler thunk `0x6A7A36` (`movs r0,#3; b.w 0x1E396C`) -> notify(3) -> ROM `(3,3)` -> row 3 (`0x16E7354`, empty).
2. **The register and its bits:** `0xF54109D0` bit 31 = enable [O: writer `0xB81D1C`, reader `0xB81D74`]; bits 21:0 = period in clocks minus 1 [A, by analogy with the RECV word `0xF5410A30`, E9550 and E9551]; `0xF54109D4` = window; `0xF54109D8` = half period [O: descriptor writes at `0xB73EA0`]. The 27 MHz clock is [A].
3. **The first unreached link:** the enable write of bit 31 of `0xF54109D0` (or any write to the DPLMONCD block). No write and no read of it occurs in epochs 32900 to 60000 in two gated runs (section 5) [O-neg]. Whether the rung already holds an enabled DPLMONCD from boot is [U]: no gate could read it, because its readers are not called in the window.
4. **Why the co-sim stays silent:** (a) the firmware does not enable the DPLMONCD generator in the window [O-neg]; (b) even when enabled, the model has no DPLMON pulse source (`sony-a6700-cp.c` has no DPLMON code; `rg -i "dpl|0xf54109|sck1"` returns only VPH comments) [O]; (c) INTID `0xF6` is never enabled by the boot enable wrapper (section 2.3), so the GIC would not deliver it even if the line pulsed [O for the wrapper; [A] for the absence of other enable paths]. Any one of (a) to (c) is sufficient. (b) is the only model gap.
5. **Row 0 and DevPanel:** row 0 holds `0x90590819` (DevPanel) and `0x9059081A` at runtime [O]. They are fed by event 0 (ROM), whose source is [U]. [I] The DevPanel release chain of E9620 and E9623 would need an event-0 record delivered to the DevPanel row, not an event-3 record. Whether such a record is walker-bearing (E9623 section 1, item 7) is [U].
6. **Proposed model:** section 7. Design only; not implemented.

## 2. Static chain: event, INTNO slot, INTID, handler, row

INTNO table: records of `0x1C` bytes at `0xE8B658`, with slot `k` at `0xE8B658 + 0x1C*k`. The INTID is at `+0x0C` and the Thumb handler at `+0x14` (verified for all 120 slots; slot 26 = INTID `0xA2` handler `0x772690`, the ZPD ISR). Name pointers: `0xE8CB98[INTID]` (INTID-indexed; verified on `0xFB` = RECV, `0xC5`/`0xC6` = VPH and `0x25` = FRC0).

| event | ROM row (`0xD02B98`) | INTID (name) | handler or stub (Thumb) | INTNO slot | notes |
|---|---|---|---|---|---|
| 0 | 0 | none | stub `0x6A7894` (`movs r0,#0; b.w 0x1E396C` at `0x6A7896`) | - | no INTNO record; reached only through a movw/movt pointer `0x6A7895` in init `0x6A7FE0` (store at object `0x16E7074+8`, insn `0x6A8048`) [O]; invoker [U] |
| 1 | 1 | none | stub `0x6A789A` (b.w at `0x6A789C`) | - | pointer `0x6A789B` in `0x6A7FE0` (`0x6A808C`, object `0x16E7088+8`) [O]; invoker [U] |
| 2 | 2 | `0xF5` O_V_SCK1_MONAB | `0x6A7A30` (`movs r0,#2`, b.w at `0x6A7A32`) | 5 | [O] |
| 3 | 3 | `0xF6` O_V_SCK1_MONCD | `0x6A7A36` (`movs r0,#3`, b.w at `0x6A7A38`) | 6 | [O]; no direct branch to `0x6A7A36` (no xrefs) and no movw/movt reference [O] |
| 4 | 4 | `0xF7` O_V_SCK1_EXT | `0x6A7A3C` (b.w `0x6A7A3E`) | 4 | [O] |
| 5 | 5 | `0xFB` RECV (MTG tick) | `0x6A7A42` (b.w `0x6A7A44`) | 7 | modelled (`cp-mtg-recv-tick`, E9550 and E9551) |
| 6 | 6 | `0xFD` STMV | `0x6A7A48` (b.w `0x6A7A4A`) | 10 | [O] |
| 7 | 7 | `0xCA` REF_HD_X2 | `0x6A7A4E` (table lookup `0xD02D48`, `bl 0xB7B778`, `movs #7`, b.w `0x6A7A96`) | 9 | [O] |
| 8 | 7 | `0xCD` REF_24_X2 | `0x6A7A9A` (lookup, `movs #8`, b.w `0x6A7AE4`) | 8 | [O] |
| 9 | 8 | none | stub `0x6A78A0` (b.w `0x6A78A2`) | - | pointer `0x6A78A1` in `0x6A7FE0` (`0x6A80C2`, object `0x16E709C+8`) [O]; invoker [U] |

Direct callers of the notify ISR `0x1E396C` (`a6700_disasm xrefs`) are exactly the ten stub branches `0x6A7896`, `0x6A789C`, `0x6A78A2`, `0x6A7A32`, `0x6A7A38`, `0x6A7A3E`, `0x6A7A44`, `0x6A7A4A`, `0x6A7A96` and `0x6A7AE4` [O].

### 2.1 The notify ISR also reads a RAM table

After the event-row lookup, `0x1E396C` scans six records of 20 bytes at `0x16E6FC4` (`ldr r2,[r0,#-4]; cmp r2,r4`; `0x1E3AC2..0x1E3ADC`). The same table is written by `0x6A78A6` (six `0x795736` event-router registrations, `0x6A78B0..0x6A78E6`). [O] Whether events 0, 1 and 9 are raised through these registrations is [U].

### 2.2 The row of event 3 and its state

Row `r` maps to device state `CB4D20[r]` = `[0,1,2,3,4,5,6,7,9,0]` (32-bit words) [O]. Row 3 maps to state 3 and device key `0x9059081D` (class 2 entries at state-table indices 79, 87 and 89 of `0x10C2698`) [O]. The key is **not** in row 3 at runtime (section 4).

### 2.3 Who enables INTID `0xF6` (GIC)

- The enable wrapper is `0x6A78F0` (the `ena_int` wrapper, which calls `0x603184`, `0x5D8C0C` and ARM helpers). Its only Thumb callers are three sites in the frame task `0x1E3258`: `movs r0,#0xFB; bl 0x6A78F0` (`0x1E32DE`), `movs r0,#0xCA` (`0x1E32E4`) and `movs r0,#0xCD` (`0x1E32EA`) [O].
- So the firmware enables INTIDs `0xFB`, `0xCA` and `0xCD` at boot through this wrapper. **It never passes `0xF5`, `0xF6`, `0xF7` or `0xFD`.** [O]
- Direct GICD ISENABLER writes from ARM driver code are not excluded [U]. The distributor literal `0xF13A1000` occurs at `0x109E6EC`, `0x109E720`, `0x109E754` and `0x11C76C8` (ARM), not decoded.
- Boot-time enables happen before rung `e9590` (epoch 32900), so they cannot be gated from that rung [O].

## 3. The DPLMONCD pulse generator (MTG, page `0xF5410000`)

Names (string table; the INTID-indexed name array does not point to them, and code references them instead): `MTG_REG_SYN_DPLMONCD_PERIOD` `0xFB66BD`, `_WINDOW` `0xFB66D9`, `_HALFPERIOD` `0xFB66F5`, `MTG_REG_CDC_DPLMONCD_SEL` `0xFB570D`, `_OFST` `0xFB5726` [O].

Descriptor writes in function `0xB73EA0` (op 7), Thumb, via `a6700_disasm` [O]:
- Block `0xF5410804`, with `r0 = addr`, width 4, offset and name passed through `0xB67BC6`: `0x80C` (name `0xFB5C34`), `0x818` (name `0xFB5C21`), `0x9D0` (name `0xFB66BD`, PERIOD), `0x9D4` (name `0xFB66D9`, WINDOW), `0x9D8` (name `0xFB66F5`, HALFPERIOD).
- So DPLMONCD PERIOD = `0xF54109D0`, WINDOW = `0xF54109D4`, HALFPERIOD = `0xF54109D8` [O].

Accessors for `0xF54109D0` [O]:
- Bit-31 writer `0xB81D1C`: `ldr r2,[0xF54109D0]; bic #0x80000000; orr r0 lsl #31; str` (value in r0), then readback. Callers: `0xB73E2C` (op-2 setter `0xB73E08`), `0xB78614` (in `0xB785F0`), `0xB46714` (ARM).
- Bit-31 reader `0xB81D6A`: `ldr r1,[0xF54109D0]; lsrs #31; str [r0]`. Callers: `0xB73E6A` (op-1 setter `0xB73E58`), `0xB7861A` (in `0xB785F0`).
- Full-word writer at `0xB8581E` (`str r0,[0xF54109D0]`), in `0xB8493E` (+0xEE0) [O].
- Setters: `0xB73E08` (op 2, enable from `[r4+4]` via `0x6115F4`), `0xB73E58` (op 1, read-back), `0xB73EA0` (op 7, six words). None has a direct caller; they are reached through a table of handler pointers (no direct sites) [O].

RECV for comparison (E9550, E9551 and the E9606 census): enable `0xF5410A30` bit 31 (writer `0xB82856`), period bits 21:0 (writer `0xB828B6`), window `0xF5410A34`, HSMODE `0xF541080C` bit 24 [O].

Census context: the PIPE census (`docs/a6700-cp/cp-map/shards/PIPE.json`) lists the 0x10-byte MTG sync groups `0xF5410900..0xF5410AA0` with a bit-31 read-modify-write on each group head [O]. The DPLMONCD group head `0xF54109D0` is decoded (5 references). No DPLMON model exists [O].

## 4. Runtime row contents (gate reads; static dereference at the row-processing site `0x1E36EA`)

| row | address | runtime content | label |
|---|---|---|---|
| 0 | `0x16E7294` | `0x90590819` (DevPanel), `0x9059081A`, 14 empty slots (813 reads, identical each time) | [O] (`E9625_ROW0`, g1 and g3) |
| 3 | `0x16E7354` | all 16 slots zero (813 reads in g3) | [O] (`E9625_ROW3`, g3) |
| 5 | `0x16E73D4` | `0x9284074C`, `0x90590818`, `0x905A0048`, `0x91670464`, `0x9058003F`, `0x9059000E`, rest zero | [O] (matches E9624) |

Row 3 being empty means that a DPLMONCD pulse, even when produced, would fan out to no queue. Row 0 is populated, but its feeder is event 0 (no INTID; section 2), not event 3.

## 5. Runs

All from rung `e9590` (epoch 32900), binary `mtgst-e9607eq-fed95516`, rebind as E9616; no RAM or CPU setting changed; no cold boot.

| run (WSL run root, not tracked) | gates | window | result | purpose |
|---|---|---|---|---|
| `e9625-g1` | `e9625_cp_gates.txt` (log only) | to 60000 | reached (exit 0); 813 notify, event 5 only; row 0 read; all DPL, RECV and non-5 gates 0 | event stubs, row 0, DPL writers and readers |
| `e9625-g3` | `e9625b_cp_gates.txt` (g1 plus row 3 and row 5 dereference) | to 60000 | reached, same counts; row 3 = 0; row 5 = E9624 | row 3 contents (the event 3 target) |
| `e9625-ctl` | none (observer-free, E9211) | to 60000 | reached | control; no gate claim rests on it |
| `e9625-g2` | `e9625_cp_gates.txt` | to 100000 | **stopped on request at epoch 80000 (incomplete)**. Not a stall: epochs advanced at about 35 s of wall time per 1000 (79000 to 80000 in 40 s). No verdict; a stop receipt is in the WSL run root; both QEMU processes were stopped. | long window; no result used |

Harness verdicts (`harness.log`): `g1`, `g3` and `ctl` `reached (--stop-at-epoch 60000)`. Gate-log maxima (g1 and g3): `E9625_NOTIFY` 813, `E9625_ISR_EV5` 813, `E9625_DISP` 813, `E9625_ROW0` 813; `E9625_ROW3` 813 (g3) and `E9625_ROW5` 813 (g3). Zero for `ISR_EV0,1,2,3,4,6,7,8,9`, `DPLCD_EN_W`, `DPLCD_PER_W`, `DPLCD_RD`, `DPL_OP1`, `DPL_OP2`, `DPL_OP7`, `RECV_EN` and `RECV_PER` [O-neg, epochs 32900 to 60000].

Launchers: `artifacts/a6700-boot/analysis/notes/e9625/launch_g1.sh`, `launch_g2.sh`, `launch_g3.sh`, `launch_ctl.sh`.

## 6. Open questions and owner-reported state

1. [U] Who raises **event 0** (DevPanel row 0): the callers of the stub pointer `0x6A7895` (object `0x16E7074`), or the registrations in table `0x16E6FC4` (`0x6A78A6`). This is the next link for the DevPanel release.
2. [U] Whether `0xF54109D0` is already enabled at the rung. No reader was called in the window. A gate-free read would settle it; a gate needs a call site.
3. [U] Whether the firmware enables INTID `0xF6` other than through `0x6A78F0`. The ARM GICD writers (literals `0x109E6EC..`, `0x11C76C8`) are not decoded.
4. [A] The DPLMONCD period unit (27 MHz) and the period-minus-one encoding are assumed from RECV. The real period and trigger type are not measured.
5. [A] **Owner-reported state at the live capture** (`artifacts/dumps/a6700-live-2026-12-06-state-3/state/`): monitor folded, display facing out, no HDMI connected. Whether DPLMONCD is the panel path is [U]. No HDMI model exists (E9624 section 0).

## 7. Hardware model design (NOT implemented; no stand-in, no fabricated reply)

Scope: a pure pulse source for INTID `0xF6`, analogous to `cp-mtg-recv-tick` (E9551), default on under the policy that verified device models default on. It is inert unless the firmware sets the enable bit, so default-on cannot change any run where the firmware leaves the bit clear.

- Register: `0xF54109D0` (cp-pipe page, plain storage otherwise). Enable = bit 31 [A]. Period = `(reg & 0x3FFFFF) + 1` clocks at 27 MHz [A]. Window `0xF54109D4` and half period `0xF54109D8` are log only in this model.
- Output: one edge pulse on GIC input line `214` (INTID `0xF6` = SPI 214) per period while bit 31 is set, held about 1 ms (as the RECV model does), with no acknowledge register [A].
- GIC: set INTID `0xF6` to edge trigger at run start, as RECV does [A; the firmware never programs ICFGR for it in the observed code].
- Counter: none identified. A counter would be a [U] addition and is not proposed.
- The trigger type and edge choice are the open [A] items. No firmware evidence of the real timing is cited.
- Gate: only with `CP_DEFON`-style default-on. The RECV pattern in `sony-a6700-cp.c` (`cp_mtg_recv_create`, `cp_mtg_written`) is the template. Not implemented here. The model also needs `0xF54109D0` in the cp-pipe write hook.
- Expected firmware values for validation: none observed yet. The first validation run must show a DPL write (writer `0xB81D1C` or `0xB8581E` with value 1) before the tick is expected.

Even with the model, event 3 would reach an empty row 3 (section 4). A row-3 device must be registered first, which is not observed. So the model alone would not reproduce a DevPanel or any queue delivery. Event 0 is the link that matters for DevPanel.

## 8. Next boundary

1. Static: decode the callers of the event-0 stub pointer `0x6A7895` (object `0x16E7074`) and of the table `0x16E6FC4` registrations (`0x6A78A6`) to find the event-0 raiser. [U]
2. One gate run from `e9590` on the event-0 raiser candidates (log only), then an observer-free control if a stop claim is made (E9211).
3. Only after a DPL enable is observed in a run: design the INTID `0xF6` pulse with the observed period.

Items 1 and 2 are the research of E9626, which is in progress and is not written in this record.
