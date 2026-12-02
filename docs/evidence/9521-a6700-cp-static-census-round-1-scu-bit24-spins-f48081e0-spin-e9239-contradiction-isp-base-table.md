# E9521 - ILCE-6700 CP static census round 1: 9 Haiku workers, 3 Sonnet verifiers; verified SCU bit-24 spins, `0xF48081E0` spin, PCIDMA init contradicts E9239 section 2.4, ISP pages reached through a base table

Date: 2026-12-02. Static only; no emulator run, no camera. Tooling: E9520. Labels as in E9520.

## 1. Swarm and precision

| Worker | Domain | Updates | Verifier sample result |
| --- | --- | ---: | --- |
| scu-1 | SCU | 27 | 20/20 PASS |
| vph-1 | VPH (80 regs, 50 fns, pages) | 51 | 12/13 |
| pipe-1 | PIPE | 29 | 12/13 |
| isp-1 | ISP | 16 | 7/12 (5 FAIL) |
| jpggpe-1 | JPG, GPE | 70 | 8/10 random; 14 FAIL among 58 checked including must-check items |
| stor-1 | STOR | 63 | 9/10 random (14/15 rows) |
| tmrlink-1 | TMR, LINK | 35 | 10/10 random (19/19 rows) |
| aif-1 | AIF | 18 | 9/10 random (11/12 rows) |
| peri-1 | PERI, LDR | 135 (18 RESIDUE) | 33/35; all 18 RESIDUE PASS |

Totals: 444 worker updates (426 DECODED, 18 RESIDUE); 25 items demoted to LOCATED after FAIL (7 + 16 + 2). Children: 9 Haiku workers, 3 Sonnet verifiers. Overall dashboard 27.02 % -> 29.05 %. Worker yield was 15-35 % of each slice. Failure patterns: negative claims ("read-only", "no write") without an image-wide base scan, base tables hiding MMIO bases, stub entries taken as function entries, role words without inference tags.

## 2. Verified findings relevant to the co-sim [O, verifier PASS]

1. SCU wait-set: five loops (`0x00B58944`, `0x00B58A40`, `0x00B58AA4`, `0x00B58B88`, `0x00B58BE8`; registers SCU `+0x100..+0x110`) set bit 27, then spin until bit 24 reads 1, with no timeout. **Correction (round 3, read of `sony-a6700-cp.c:1825-1850`):** the co-sim already serves these: `cp_is_scu_pll` (`0xF1388100..0xF138811F`) reports bit 24 on the next read once bit 27 is set, so these five loops pass; the earlier statement that `cp-scu` is plain storage was wrong for this range. The SCU command block `+0xF48..+0xF58` (fn `0x00BEF642`) is the real hazard (E9523).
2. `0xF48081E0`: fn `0x00A46F5A` stores 1 at `0xA46F64`, then spins `0xA46F66..0xA46F6A` while it reads 1, no timeout. A read-back storage page never exits.
3. `0xF35A1000` `+0x284` (fn `0x0079A0C8`): polls only if bit 31 is set on entry, then spins until it clears.
4. PCIDMA init `0x00561320` writes eight DMAC registers (`+0x0C,+0x2C,+0x54,+0x58,+0x90,+0xA8,+0xAC,+0xC4`) and RMWs PHY `0xF11E0274` unless `[0x011A742C]` is 0. This contradicts the "never accessed" statement of E9239 section 2.4 for several of them.
5. cp-pipe `+0x400/+0x404/+0x408` "count polls" are bounded 5-6 iteration table write/read-back self-tests, **not** hardware waits (corrects E9510 item 4).
6. ISP pages (`0xF40BB000`, `0xF40BD000`, `0xF41BB000`, ...) are reached through the base table `0x010E7A80` (`table[idx]`), so `0x0051A0A8`, `0x0051A6E4`, `0x0051A900`, `0x005198D4`, `0x0051AACC` do access MMIO. The isp-1 "no device access" claim FAILED.
7. ADC: page `0xF1040000 + ch*0x1000`, `+0x04` start (bit 0), `+0x0C` bit 0 status / bit 8 enable / bit 4 OR'd by the ISR, ISRs `0xBD8EA0/0xBD8ED2`, dispatch table `0x019CC650`, INTIDs 452/453, 16-bit helper accesses. Write-1-to-clear is not proven by code.
8. GPE init and the four handlers match E9502/E9503. The JPEG enable-table dump `0x00496718` reads `0xF300B000+` (unmodelled in the default CP); word +0 bit 0 of the 12 port words is also written elsewhere (`0xB44EB6`, `0xB0A13A`, `0xB59504`, `0x76BFCC`).
9. GPIO: `0xF101D010` is port 0 RDATA (CP dump labels); `0xF1030000` is the gpioint block (INV, TTS, HE, LE, OEMASK), not GPIO RDATA.
10. Not confirmed: E9510 item 5 (`+0x38` read and clear in the NTSCV/PALV ISRs).

## 3. Limits and next boundary

Verifier samples are 10-26 % per worker; unsampled DECODED items stay `unverified`. Next: round 2 by page and accessor-function sets, so one decode promotes functions and registers together.
