# ISP / DCD page family (CP `cpapp-b.bin`): partial static contract, worker c4h-isp

Static analysis only (worker `c4h-isp`, no emulator, no camera). Image `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, VA = file offset + `0x108000`.
Labels: **[O]** observed in the image bytes or disassembly (cited VA); **[I]** inference; **[U]** unknown.
Status: **NOT a CONTRACT yet.** The instance identity and the DCD pointer tables are [O]; the register map is only partly decoded (sections c, d). Promotion needs the gaps in section (h).

## (a) Identity and evidence

- **[O]** The CP names the block family through debug strings of the PBL DCD driver: `[DCD_DEBUG]: (dcd_addr[N])->int_stat`, `->int_raw`, `->sw_rst`, `->status`, `->if_mask`, `->clk_mask`, and `pbl_dcd_ena_int`, `pbl_dcd_get_int`, `pbl_dcd_clr_int`, `pbl_dcd_stop`, `pbl_dcd_set_round_mode`. The expansion of "DCD" is not in the image [U]. Format strings only; the labels are the driver's register names, not verified against hardware.
- **[O]** A separate `dce_addr[...]` family (`PBL_DCE_IP_*` names) uses the same register labels. Its pages are not in the scope of this worker.
- **[O]** The 36-entry base array `dcd_addr[0..35]` is at **`0x010E7A80`** (`movw/movt #0x7A80, #0x10E`, read at `0x00519930`, `ldr.w r1,[r4,r0,lsl #2]`). Each entry is a **direct MMIO base**: the driver reads `[base+4]` (`0x00519936`, `ldr r2,[r1,#4]!`), so `table[idx]` is the base, not a record.
- **[O]** Other pointer tables that carry ISP-family bases (dumped from the image):

| Table VA | Entries | Pages (index: value) |
| --- | --- | --- |
| `0x010E7A80` (dcd_addr, 36) | 0..35 | 0 `f40bb000`, 1 `f40bd000`, 2 `f41bb000`, 3 `f41bd000`, 4 `f40cb000`, 5 `f40cd000`, 6 `f41cb000`, 7 `f41cd000`, 8 `f3c9b000`, 9 `f3c9d000`, 10 `f3d9b000`, 11 `f3d9d000`, 12 `f404d000`, 13 `f405d000`, 14 `f414d000`, 15 `f415d000`, 16 `f424d000`, 17 `f425d000`, 18 `f434d000`, 19 `f435d000`, 20 `f35bd000`, 21 `f35ed000`; 22..35 are VPH / VFXMIX / GPE pages (`f42a2000..f42ab000`, `f4c30000..f4c49000`, see E9480/E9495) |
| `0x010E7D44` (companion B) | 1..16 | 1 `f40bc000`, 2 `f41bc000`, 3 `f40cc000`, 4 `f41cc000`, 5 `f3c9c000`, 6 `f3c9e000`, 7 `f3d9c000`, 8 `f3d9e000`, 9 `f404c000`, 10 `f405c000`, 11 `f414c000`, 12 `f415c000`, 13 `f424c000`, 14 `f425c000`, 15 `f434c000` (entry 0 is 0) |
| `0x010E7D78` (companion C) | 0.. | 0 `f425c000`, 1 `f434c000`, 2 `f435c000`, 3 `f406c000`, 4 `f407c000`, 5 `f416c000`, 6 `f417c000`, 7 `f426c000`, 8 `f427c000`, 9 `f436c000`, 10 `f437c000`, 11 `f4002000`, 12 `f4102000`, 13 `f4202000`, 14 `f4302000`, 15 `f43a9000` |
| `0x010E7DB0` (companion D) | 0.. | 0 `f4302000`, 1 `f43a9000`, 2 `f43aa000` |
| `0x00E715B8` (family D, `cmp r0,#7` index, `disasm:0x00b5be3a`) | 0..6 | 0 `f4009000`, 1 `f4109000`, 2 `f4209000`, 3 `f4309000`, 4 `f4409000`, 5 `f4509000`, 6 `f4609000` (`base = 0xF4009000 + idx<<20`, [O] from the table; the arithmetic is the `add.w r0,r1,r0,lsl #20` at `0x00b5be3a`) |
| `0x0119E5AC` | 1 word | `f4330000` (single entry, user not yet located) |

- **[O]** Consequence: the per-instance bases of the DCD set are **pairs** (`x000` and `x002` / `x001`) and companion tables hold the `+0x1000` partner pages. The census page `f40bc000` (companion B) and `f435c000` (companion C) are **not** `dcd_addr` entries; their accessor functions are copies (see section c).
- **[O]** Model status (`sony-a6700-cp.c`): no region for `0xF40..`/`0xF41..`/`0xF42..` ISP pages; first touch of any of them falls to `cp.unmapped` (fail-closed). Stated for the census; not re-read in this worker (read-only use of the source was not needed for the table facts).

## (b) Instance table (scope pages)

| Page | Family / table index | Census accessor functions (sites) | Static reach | Status here |
| --- | --- | --- | --- | --- |
| `f4009000` | family D idx 0 | none | not reached (table-indirect) | LOCATED, identity [O] (table D) |
| `f4010000` | no table entry; constant base | `0x0050aa10` (6 sites, `movw/movt`) | not reached | LOCATED, **not decoded**: `0x0050aa10` is a loop of 0x49 calls over table `0x00E6C7C8` (`cmp r4,#0x49`, `0x0050aa7c`); the site is inside a callee, not read |
| `f40bb000` | `dcd_addr[0]` | `0x00518fb4` (42 R), `0x005198d4` (R), `0x00519bf4`, `0x00519cc8`, `0x0051a0a8`, `0x0051a5d0`, `0x0051a6e4` (W), `0x0051a900`, `0x0051aa0c`, `0x0051aacc`, `0x0051aecc`, `0x0051af4c` | not reached | DECODED (census, verifier PASS), partly re-read here: sections c, d |
| `f40bc000` | companion B idx 1 | `0x0051b9e4` and 11 more (copies of the `f40bb000` set, 42 R) | not reached | LOCATED, not decoded here |
| `f40bd000` | `dcd_addr[1]` | none in census | not reached | LOCATED, identity [O] only |
| `f4109000` / `f4209000` / `f4309000` / `f4409000` | family D idx 1..4 | none | not reached | LOCATED, identity [O] only |
| `f435c000` | companion C idx 2 | `0x0051ce84` (14 sites) and 5 more | not reached | LOCATED, not decoded |
| `f435d000` | `dcd_addr[19]` | `0x0051a41c` (14 sites) and 5 more | not reached | DECODED (census, verifier PASS); not re-read here |
| `f43aa000` | companion D idx 2 | `0x0051ccd0` (14 sites) and 7 more | not reached | LOCATED, not decoded |
| `f4401000` | constant base | `0x00b5f536` (2 W, `movw/movt`) | not reached | LOCATED, not decoded (see h) |
| `f4001000` | none | `0x00b5f4dc` (1 R, poll candidate at `+0x0FC`) | not reached | LOCATED, poll **not decided** (see e) |
| `f4330000` | `0x0119E5AC` single entry | `0x0053b8fc`, `0x0053bbc8` (reads `+0x24`, `+0x26`) | not reached | LOCATED, not decoded |
| `f4331000` | none | `0x0053bbc8` (71), `0x0053b8fc` (70), `0x0053bff4` (70): register array `+0x440..+0x46C` | not reached | LOCATED, not decoded |
| `f4442000` | none | `0x004da6dc` (1 W at `+0xB8`) | not reached | LOCATED, not decoded |

Reach: the census marks all 17 as "not reached statically" because their bases are table-indirect; that is "unknown", not "unreachable" [I].

## (c) Shared register map (DCD driver, `dcd_addr[]` instances)

| Offset | Access (observed) | Role | Evidence | Label |
| --- | --- | --- | --- | --- |
| `+0x000` | W: constant `0x2` stored at `0x0051A6FA`, function `0x0051A6E4` writes only `dcd_addr[0]` (`movw #0x7A80,#0x10E; ldr r1,[r0]; movs r0,#2; str r0,[r1]`) | write-only trigger of value 2 | `disasm:0x0051a6fa` | [O] access, [U] role. Labels `int_stat` (read in debug print at `0x0051A770`) and `sw_rst` (strings) conflict; not resolved |
| `+0x004` | R: `ldr r2,[r1,#4]!` in the get-int path, `0x00519936` (function `0x005198D4`, prints `int_raw(0x%08lX)`) | read-only status | `disasm:0x00519936`, string `int_raw` at `0x519891` | [O] access, [I] `int_raw` |
| `+0x024`, `+0x028`, `+0x02C`, `+0x030`, `+0x034`, `+0x054`, `+0x058` | R, each: `ldr r2,[r1,#off]!`, then `ldr r0,[r1]` and `cmp r0,r3` against a stack value, debug line `OK`/`NG` | self-check readback of the DCD configuration words; expected value is a stack argument (`ldrh/ldrb [sp,#0xd/#0xe]`) | `disasm:0x00519242`, `0x00519252`, `0x00519254` (function `0x00518FB4`) | [O] access and compare, [U] names |
| `+0x038..+0x04C`, `+0x0E0`, `+0x0FC`, `+0x100` | as census | [U] | census only | LOCATED |

- **[O]** `0x00518FB4` (492 instructions) is a **debug self-check** loop: it reads the seven words above with pre-indexed loads from the freshly reloaded base (`ldr.w r1,[r6,r0,lsl #2]` each block, so offsets are base-relative, not cumulative), compares each with a stack value and prints `[DCD_DEBUG]` lines. It is reached through the `debug_dcd_supply_clock` and `debug_dcd_pbl_dcd_*` string group. Whether it runs in normal boot is [U] (its entry mode argument is tested at `0x00518FD4`, `cmp r5,#1`).
- **[I]** The per-register roles of the shared map (status, mask, clock, reset) follow the driver labels only. They are not proven by any code path here.

## (d) Access sequences

- **[O]** Get-int path `0x005198D4` (called with an index): `table[idx]` load `0x00519930`, then a read of `+0x004` `0x00519936`, a compare and a debug print. Other DCD driver functions (`0x0051A0A8`, `0x0051A5D0`, `0x0051A900`, `0x0051AA0C`, `0x0051AACC`, `0x0051AECC`, `0x0051AF4C`, `0x0051A6E4`) were not read in this worker; their roles are [U].
- **[O]** The `f40bc000` / `f435c000` / `f43aa000` accessor sets (`0x0051B9E4`, `0x0051CE84`, `0x0051CCD0`) mirror the `f40bb000` / `f435d000` sets; the instance is selected by the companion table, not by a separate code path [I].
- **Reach:** unknown from boot lists (table-indirect base). No boot-list or ISR root reached any of these functions in the census.

## (e) Polls and waits

- **[O]** Census poll candidate: `f4001000` `+0x0FC`, fn `0x00b5f4dc`, load at `0x00b5f526`, test none. The surrounding code (`0x00b5f4dc`, loop over 7 items with `cmp r4,#7`, `0x00b5f510`) reads `+0x0FC` in a loop whose exit condition was **not read** in this worker. **Not decided**: bounded or unbounded, value sequence needed: [U].
- **[O]** No loop with a wait on a DCD register was read or verified in this worker. The debug self-check (`0x00518FB4`) does not loop on hardware values: it compares once per offset.

## (f) IRQ sources

- **[U]** Not decoded. The DCD driver has `pbl_dcd_ena_int`/`get_int`/`clr_int` strings; no INTID was tied to a DCD instance in this worker.

## (g) Minimal model spec

**Not written.** Without the register roles (section c) and the poll exit (section e), a minimal model would be an invention. What is known for a device model, [O]: the base table of section (a); accesses of word size at the offsets above; `+0x004` read-only; `+0x000` written with 2 by one code path.

## (h) Open questions and needs-runtime probes

1. **[U]** The role of `+0x000` (`int_stat` or `sw_rst`). Probe spec: page `0xf40bb000`, register `+0x000`, expected: a write of 2 is followed by a clear of a status bit set by the write, CP code `0x0051a6fa` (function `0x0051a6e4`). `needs-runtime`.
2. **[U]** Whether the debug self-check `0x00518FB4` is called in normal boot and what its mode argument is. Probe spec: stop at `0x00518fb4` with the argument in `r0`/`r1`, CP code `0x00518fb4`. `needs-runtime`.
3. **[U]** Exit condition of the `f4001000` `+0x0FC` loop in `0x00b5f4dc`, around `0x00b5f526`. Needs the loop body read (next step, static).
4. **[U]** The `f4401000` writes `+0xFC`, `+0x100` in `0x00b5f536` (the function loads 16 bytes from `0xCDFF48` and calls `0x0051E6C4` 4 times). The register offsets were not confirmed.
5. **[U]** Families `f4330000`/`f4331000` (71 registers) and `f4442000`: the base is a path-join; the accessor offsets were not read.
6. **[U]** Companion tables B/C/D are not in the census `dcd_addr` set, so `f40bc000`, `f435c000`, `f43aa000` have no confirmed owner. Needs a read of their accessor entry (the caller that passes the companion table).

## Appendix: census inventory (scope pages)

Census numbers from `cpmap_query` (not re-verified here): `f40bb000` 15 registers, 90 sites (84 R, 6 W); `f40bc000` 15 registers, 92 sites; `f435c000` 10 registers, 21 sites; `f435d000` 10 registers, 21 sites; `f43aa000` 13 registers, 36 sites; `f4331000` 71 registers, 211 sites; `f4330000` 2 registers, 5 sites; the rest 0 to 2 registers.
