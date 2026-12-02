# E9523 - ILCE-6700 CP static census round 3: contracts for the 10 simulator-priority (P0) pages; the SCU command block is the real SCU hazard, no VPH model exists, the VPH frame-apply comes from a CP timer chain

Date: 2026-12-02/03. Static only; no emulator run, no camera, no USB. Tooling E9520, rounds E9521/E9522, recall audit E9524. A first attempt of this round was cut by a usage limit (nine children failed without output); the retry used three contract writers, one audit child and two verifiers (Sonnet 5.5 medium). Labels as in E9520.

## 1. Output and precision

| Worker | Pages | Updates | Verifier |
| --- | --- | ---: | --- |
| c-scu | `0xF1388000`, `0xF13A8000`, `0xF1250000`, `0xF1247000` | 107 | 18/20 (2 FAIL, `0x10A00B4` and the `0xF13A8000` page text) |
| c-aif | `0xF35A1000`, `0xF35A0000`, `0xF3590000`(+`0xF3591000`), `0xF3490000` | 68 | 12/15 (3 FAIL: 2 getter registers, `0xF3590000` page text) |
| c-vph | `0xF42A0000`, `0xF5412000` | 49 | 10/10 + `0xF5412000` PASS, `0xF42A0000` text FAIL |
| intid-wake | 26 INTIDs | 26 | 0/10 on one clause (corrected for all 26) |
| p1-stor-vph | P1 STOR/VPH regs | 57 | 7/10; 20 registers demoted (wrong store site) |

Contract documents: `docs/a6700-cp/cp-map/contracts/` (f35a1000, f35a0000, f3590000, f3490000, f1388000, f1250000, f1247000, f13a8000, f42a0000, f5412000). Pages at CONTRACT after the round: `0xF35A1000`, `0xF35A0000`, `0xF3590000`, `0xF1388000`, `0xF1250000`, `0xF42A0000`, `0xF5412000`; at DECODED: `0xF3490000`, `0xF1247000`, `0xF13A8000`. Pending text corrections are listed in `artifacts/analysis/cpmap/briefs/contract_fixes.md` and are applied by a round-4 child. Overall dashboard 38.66 % -> 39.57 % (denominators then grew with the audit, 38.56 %).

## 2. Findings for the simulator [O unless marked]

1. **SCU PLL waits already pass.** The five bit-24 waits are served by `cp_is_scu_pll` (`sony-a6700-cp.c:1825-1850`: bit 24 once bit 27 is set). E9521 item 1 was wrong on this and is corrected there. **Real SCU hazard:** the command block `+0xF48..+0xF58` (fn `0x00BEF642`): `+0xF48 := 0x101`, then an unbounded poll for `(v & 0x101) == 1` at `0xBEF680` when arg 1 is 1; `+0xF48` sits in a CLR-alias group and reads 0, so the CP hangs if that path runs. Model rule: exempt the block from aliasing and let `+0xF48` read with bit 8 clear and bit 0 set.
2. **`0xF13A8000`** is bounded (nibble wait up to 10000 reads, exits on `0xF` or `8` after an initial `0xE`); a plain 0 read returns result 1 at once. The identity "GIC-400" of E9510 is an unverified guess.
3. **`0xF1250000`** (display/panel output configuration [I]; reached from boot list 1 at depth 2 and from the sync ISRs): `+0xB0` latch poll bounded (11 reads), apply wait `0x724DB2` unbounded but exits when bit 0 is clear: plain storage with `+0x74` bit 0 set suffices.
4. **`0xF35A0000`:** the stop loop `0x799F12` spins forever unless `+0x110` bit 0 clears when `+0x100` is written 0; INTID `0x75` status `+0x004`, never raise it with status 0. **`0xF35A1000`:** the `+0x284` wait is entered only if bit 31 is set on entry and nothing in the CP sets it. **`0xF3590000`:** seven identical read-and-write-back stubs for INTIDs `0x6C..0x72`, slots `0x0170B2CC..E4` set up by `0x008552E8`; do not raise them by default. **`0xF3490000`** is the CetusSlvsec SLVS-EC link / M-PHY block (identified from the image's own strings); poll `0x38E208` bounded at 201 reads.
5. **VPH has no QEMU model.** `sony-a6700-cp.c` has no VPH region or tick (E9481 section 9 only proposes one); `0xF42A....` falls to `cp.unmapped`. The sync ISRs (INTIDs `0xC6`/`0xC5`) have no ack register: they call `0xBA9380` (writes `+0x38` on every pulse), set flag `0x48` bit 0/1 and arm a one-shot timer chain `0xBC7500 -> 0x7957C4(0x14, arg+0x104A or +0x1388, callback 0x54F369)`; callback `0x54F368` fires 7 events (`0x400,0x200,0x400,0x800,0x400,0x100,0x400`); the frame apply `0x100` is the sixth, so the CP timer service must deliver it (a flag shortcut is not acceptable); a sync pulse alone applies a frame only in VPH modes 6/7/8. VPH has no poll loops. The status core `+0xA0` (read), `+0xA4` (write-back clear), `+0xA8` (`0xF0` enable) is unchanged (E9522).
6. **`0xF5412000`** (cp-pipe upper page) lies outside the cp-pipe storage region (`0xF5410000`, size `0x2000`); ISR `0x00712E1A` acks six bits (8, 9, 10, 0, 17, 1) by write-back, reads 64-bit pairs at `+0x028/+0x02C`, writes `+0x030/+0x034`; a model must never set any other bit (level IRQ storm). No poll loops on this page.
7. **[O] INTID wake family:** each of 26 INTIDs in `0x52E2xx..0x52F0xx` logs only if `(companion|0x1000) != 0x1000` and calls `set_flg(0x47, bit)` (wrapper `0x5DD6B4`) when gate `0xB89146(obj)` returns 1 (latched pending bytes `obj+0xA0/+0xA1`, or `+0xA1` with `+0x94` bit 4); the latch inputs (`0xB8A76E`, `0xB8A75E`, `0xB8A360`, `0xB8A358`) are undecoded.

## 3. Limits and next boundary

Sampling is 15-30 % per worker. Census gaps found by the audit (E9524) mean some registers of these pages (for example VPH `+0x038`, `+0x0A0`, `+0x0A4`, built with movs+movt) are only in the contracts. Next: round 4 (contract fixes, P1 page-family contracts, task bodies).
