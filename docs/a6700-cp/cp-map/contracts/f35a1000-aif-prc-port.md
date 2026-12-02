# Page 0xF35A1000: AIF/AIC port page G9_PRC (ports 173 R0 and 174 W0)

Round 3 contract, static analysis only (no emulator run, no camera). Image `cpapp-b.bin`
(SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, VA = file offset + `0x108000`).
Labels: **[O]** observed in disassembly, the port table or a recorded run; **[I]** inference; **[U]** unknown.
Companion contract for the control page of the same unit: [f35a0000-prc0-control.md](f35a0000-prc0-control.md).

## (a) Identity and evidence

- **[O]** The page is the AIF/AIC port page of the image's own port names `PBL_AIC_PORT_G9_PRC_R0` (port 173,
  `0xAD`) and `PBL_AIC_PORT_G9_PRC_W0` (port 174, `0xAE`): descriptor table `0x010E391C`, rows
  `{base 0xF35A1000, secondary 0xF35A1200, cfg 0x00040000}` (R0, field 0) and
  `{0xF35A1000, 0xF35A1280, 0x00FF0101}` (W0, field 1) (port-table receipt
  `artifacts/a6700-boot/analysis/cp-aif-port/port-table.txt`; E9228 section 2.2, E9237 section 2).
- **[O]** The page is the second half of the PRC0 processing unit: the control page is `0xF35A0000`
  (the image's own log names `PRC0_R0` / `PRC0_W0` for the bandwidth-manager priority calls at `0x277DF8`).
  `0xF35A1000` is the AIC port file for the unit's read and write ports; `0xF35A0000` is the unit's own control block.
- **[O]** Two kinds of code touch this page:
  1. the generic AIC port API (`0x00B44xxx..0x00B45xxx`, E9237 section 4, E9268 section 3) which loads the base from the
     descriptor table and therefore does **not** appear in the movw/movt census;
  2. four functions with a literal page address (the census rows below).
- Evidence: E9228, E9237, E9268, E9510 item 4, E9521 item 3, E9522 item 3, and the disassembly cited per row.

## (b) Current model status

- **[O]** Unmodelled: `sony-a6700-cp.c` maps no region at `0xF35A1000` (`cp_aif_family_bases` has nine pages, none here;
  `CP_AIF_PORT17_BASE` is `0xF3511000`). First touch goes to the catch-all `cp.unmapped`; fail-closed run: stop at the
  first access, with `mmio-stop off` reads return 0 and writes are dropped (E9350 trace mode).
- **[O]** In the E9350 `mmio-trace` run (35.2 s guest time, E9342 flag set) the page was **never** touched, and neither
  was `0xF35A0000` or `0xF3490000`. Consistent with the static result: no census function of this page is reached from
  boot lists 1/2 (reach-summary) and the unit is started only by a runtime client that has not run yet.

## (c) Register table

Widths are 4 bytes. "Port" offsets are page offsets of the port API (E9268 section 3.2 word map: primary group at
`+0x00`, secondary group `sec`). Only `sec(W0) = +0x280` and the `+0x00/+0x08/+0x10/+0x18` primary words are shared by
both ports.

### c1. Census registers (literal address, direct accessors)

| Offset | Access | Bits and constants the code tests/sets/clears | Meaning | Accessors | Label |
| --- | --- | --- | --- | --- | --- |
| `+0x280` (W0 `sec+0x00`) | RMW | bits 2:1 replaced by value 1 (`bfi #1,#2`), no other bit touched | port W0 mode/enable word; bit 0 is the port-enable bit of the generic API (set `0xB44A4A`, clear `0xB44AF8`, test `0xB44AAA`) | `0x00799FB2` sites `0x0079A006`/`0x0079A00C` | [O] write, [I] meaning from E9268 |
| `+0x284` (W0 `sec+0x04`) | R, RMW | bit 31 tested (signed compare); bit 30 set (`orr #0x40000000`) | bit 30 = stop request (same bit as `0xB44A60`, the port-stop in the generic API); bit 31 = port busy / stop pending (generic reader `0xB44B0A` returns bit 31) | `0x0079A098` (read, test bit 31), `0x0079A0C8` (sites `0x0079A0DA`, `0x0079A0E2`, `0x0079A0E8`, `0x0079A0EA`) | [O] bits tested/set, [I] meaning |
| `+0x288` (W0 `sec+0x08`) | R, RMW | `tst #0x1F0000` (bits 20:16); if any set: bit 31 set | bits 20:16 = a 5-bit field read at stop (count or error field, [U] meaning); bit 31 = clear/reset request (same bit as generic `0xB44B52`, `sec+8 \|= 0x80000000`) | `0x0079A0C8` sites `0x0079A0F0`, `0x0079A0F8`, `0x0079A0FE` | [O] bits, [U] field meaning |
| `+0x298` (W0 `sec+0x18`) | RMW | bits 9:0 cleared (`bics #0x3FF`), then OR of `0x300 & (hi << 8)` where `hi` = high word of the translated address (window table `0xCD07E0`, record dst field `+0x10`); a miss writes 0 | address bits 33:32 of the translated plane base addresses (bits 9:8); the low word goes to `0xF35A0128..` (see the control page) | `0x0027822C` sites `0x002782AC`/`0x002782B8` | [O] |

### c2. Generic AIC port API words used for ports 173/174 (not in the census)

Reached through `FUN_00B4xxxx` wrappers with port number `0xAD` (R0) or `0xAE` (W0) in `r0`, base from `0x010E391C`
[O: `0x79A0AA`, `0x79A0BC`, `0x79A0C2`, `0x79A0CC`, `0x277E3C`, `0x277E50`, `0x277EB6`, `0x277F24`, `0x278156`]. Offsets
below are for R0 (`sec = +0x200`); the W0 secondary group is `+0x280` with the same layout:

| Word | Access (API function) | Notes |
| --- | --- | --- |
| `+0x00`, `+0x08`, `+0x10`, `+0x18` (primary) | field RMW/write by `0xB4486E` (`+0x08`), `0xB448D4` (`+0x00`), `0xB44904` (`+0x18`), `0xB4496A` (`+0x10`) | 4-bit fields at shift = descriptor byte `+0x09` (R0: 0, W0: 1) |
| `sec+0x00` | bit 0 set `0xB44A36`, cleared `0xB44AD4`, tested `0xB44AAA`; bits 5/11/12 tested by `0xB44680`/`0xB447E2` | port enable and status bits |
| `sec+0x04` | bit 30 set `0xB44A60`; bit 0 cleared `0xB44B28`; bit 31 read `0xB44B0A` | stop request / busy |
| `sec+0x08` | bit 31 set `0xB44B52` | clear request |
| `sec+0x0C`, `+0x14`, `+0x18`, `+0x1C`, `+0x20`, `+0x24`, `+0x28..+0x44`, `+0x50..+0x6C`, `+0x60` | descriptor programming (`0xB4499A`, `0xB449DC`, `0xB44E46`, `0xB447B6`, `0xB44680`) | programming words, no status |

Everything in c2 is the same register scheme E9268 maps for the CAMTDL/dual-role pages; the two additional facts from
this page are in section (e).

## (d) Access sequences in CP code order

All of this is **not reached statically from boot lists 1/2** (cpmap reach: not reached statically; early boot unknown);
no census function of this page is a task or ISR root. The runtime entry is a client of the PRC0 driver (object
`0x010C7E68`). Direct callers found by an image-wide `bl` scan [O]: start `0x00277C9C` from `0x0029F9B6`, `0x002A75D0`,
`0x004744EA`, `0x004C5A0E`; stop `0x00799EEA` from `0x0029FB16`, `0x00474440`, `0x004B0400`, `0x007E1270`; stop-by-slot
`0x00799F84` from `0x004B10A8`. The enclosing functions are not in the census function table (Thumb extents missing), so
which task runs them is [U].

**Open (`0x00799FB2`, object `0x010C7E68`; caller `0x00799ED2` under a lock `0x00557028`):**
1. slot id allocation (counter `0x0170B3C0`, free marker `0xFFFF`; busy returns 2);
2. `F35A0108` bit 8 cleared; `F35A011C = 0`; **`F35A1280` bits 2:1 := 1**; `F35A0100 = 1`; `F35A0108` bit 0 := arg;
3. if the argument is `<= 0x2A` a helper `0x0052B86C(0x30, ...)` is called.

**Start (`0x00277C9C`):**
`0x00277F74` (control `F35A0120`, then the R0 descriptor through `0xB4549C(0xAD, ...)`) -> `0x0027822C`
(**`F35A1298` RMW**, plane base words in `F35A0128..0138`, mask `F35A013C`) -> `0x00277DF8` (`0xB45860(0xAD/0xAE, ...)`
port configuration) -> `0x0079A0C2` (`0xB4568C(0xAD)`: port 173 enable, `sec+0 |= 1`) -> callback registration ->
`F35A0110 |= 1`.

**Stop (`0x00799EEA`, no ISR involvement, no timeout):** see section (e).

## (e) Polls and waits

| Loop | VAs | Exit condition | Bounded? | Required value sequence | Plain storage |
| --- | --- | --- | --- | --- | --- |
| **W0 stop-wait** | `0x0079A0EA..0x0079A0EE` in `0x0079A0C8` | `ldr [F35A1284]; cmp #0; blt` loops while **bit 31 is set**; exits when bit 31 reads 0 | **No** (no counter, no timer). **Conditional**: entered only when bit 31 is set on entry (`0x0079A0DC: cmp #-1; bgt` skips) | entry read: any; if bit 31 was set, bit 30 is set by the code, then the read sequence must reach bit 31 = 0 | bit 31 is never written 1 by CP code (writers of `+0x284` set bit 30 or clear bit 0 only), so reads give 0 -> the spin is skipped. **Safe.** |
| R0 port-stop wait | generic `0xB4595A` (called from `0xB456AC`, port `0xAD`) | loops while `sec+0x04` bit 31 of the port is set | **Yes**: time budget `0x10E577C = 0x64` timer units against `0xBD16E0` (a timeout logs and returns) | bit 31 may stay 1 for at most the budget | read 0 -> immediate exit |

Both waits sit in the stop path `0x00799EEA` (call `0x00799F42`), which is also unbounded in two other loops that are
documented in the control-page contract (status-clear loop and busy-clear loop).

Correction to an earlier note: E9268 section 3.4 says no AIF port read is polled; that is true for the CAMTDL pages it
covers, but the PRC0 W0 port has one conditional unbounded spin (this row).

## (f) IRQ sources

None on this page. The status and mask registers of the unit are on `0xF35A0000` (INTID `0x75`).

## (g) Minimal model spec (opt-in, fail-closed)

Proposed opt-in flag `cp-prc-ports` (property name is a suggestion). Map exactly `0xF35A1000..0xF35A1FFF` as 4 KiB
plain storage, reset 0, word access only, **plus** these rules:

1. `+0x284` bit 31 reads 0 unless an engine model sets it; if it is ever set it must clear when bit 30 has been written
   (immediately, or after a bounded delay) so `0x0079A0EA` terminates. Default: always 0.
2. Do not map any other page of this unit implicitly. `0xF35A0000` is the next page (see companion contract).
3. Everything else (programming words `+0x00..+0x1FF` primary, `+0x200..+0x2FF` secondaries) is plain storage:
   the code only reads back what it wrote (RMW), apart from bit 31 of `+0x204`/`+0x284`.
4. Not modelled: DMA, plane addressing, any completion or error flag (the `+0x288` bits 20:16 field stays 0).

## (h) Open questions and probes

- Which tasks own the callers listed in (d) and when they run (they sit in the `0x0029xxxx`, `0x0047xxxx`, `0x004Bxxxx`,
  `0x004Cxxxx`, `0x007Exxxx` ranges) [U]. A reach-closure over those callers would settle whether PRC0 start precedes the
  next co-sim stop; the page was never touched in the 35.2 s E9350 trace.
- Probe spec (needs-runtime): page `0xF35A1000`, register `+0x284`, expected: bit 31 reads 0 after `sec+0 |= 1` with no
  active transfer, bit 30 write accepted; CP code `0x0079A0C8`.
- The field `+0x288` bits 20:16 [U]: only tested at `0x0079A0F2`, no other reader.
