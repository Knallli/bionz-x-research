# E9525 - ILCE-6700 CP static census round 4: Haiku page-family contracts, ADF readiness chain as P0 items, corrected contract documents; verifier precision and the failure patterns that cost every CONTRACT promotion

Date: 2026-12-03. Static only; no emulator run, no camera, no USB. Tooling E9520, rounds E9521-E9524. Owner rule of 2026-12-03: Haiku agents only (workers and verifiers); a first launch with six Sonnet children was cancelled before any output. Labels as in E9520. IDs and addresses only.

## 1. Output and precision

| Worker | Scope | Updates | Verifier |
| --- | --- | ---: | --- |
| fixes | contract-document fixes, 20 registers `0xF48A3010..305C`, 17 getters `0xF3590000` | 37 | v10 36/37 |
| c4h-aif-a | pages `0xF3015000`, `0xF3115000`, `0xF3415000`, `0xF3515000`, `0xF3C15000` | 157 | v11 44/46 |
| c4h-aif-b | 16 AIF pages (13 promoted to CONTRACT by the worker) | 175 | v12 44/56 (pages 4/16: **all 13 CONTRACT fell**) |
| c4h-stor, c4h-vph | `0xF48A` block, VPH/P2 | 140 + 27 | v13 66/80 |
| c4h-res | RES/SCU/PERI pages | 69 | v14 24/29 |
| c4h-isp | ISP pages (3 functions only) | 3 | v11 3/3 |
| adf | INTID `0xFB`, task `0x33` | 2 | v14 PASS |
| tasks-tramp | task bodies behind trampoline `0xB277DC` | 0 | n/a |
| retry-aif / retry-res / retry-stor-vph | fixes after v12/v13/v14 | 18 + 15 + 17 | v15 8/15, v16 17/19 |

Children: 17 Haiku 5.5 (8 workers + 3 retries + 6 verifiers), 6 Sonnet 5.5 launched and cancelled before output, 0 Opus. Verifier precision per round: v10 97.3 %, v11 95.7 %, v12 78.6 %, v13 82.5 %, v14 82.8 %, v15 53 %, v16 89 %. Dashboard 38.56 % -> 40.87 %.

## 2. Findings [O unless marked]

1. **Task trampoline:** 84 tasks (not 43) use entry `0xB277DC` (41 LOCATED `task:0x4b..0x73`, 43 DECODED `0x7d..0xaa`). The 41 register through wrappers `0xB27816`/`0xBFE4C2` with RAM structs outside the image; their bodies are not statically readable [needs-runtime: dump struct `0x016EF8A4` after init]. The 43 DECODED notes say "set at runtime", which does not satisfy the DECODED rule; `task:0xb9`/`0xba` register a code address (`0x008F013A`) and have record entry `0x55BBA4`.
2. **ISP:** the 17 pages are reached through base table `0x010E7A80`; only `0x0051a6e4` (stores 2 to `f40bb000+0`), `0x005198d4` and `0x00518fb4` were read. One poll candidate `f4001000 +0x0FC` (`0x00b5f526`) is undecided.
3. **RES/SCU/PERI:** the only wait is `0x0038E6CE` (bit 25 of `+0x008`, capped at 0x2711 reads, then continues): plain storage cannot hang the CP. `0xF1280420` is a byte (expects 2, writes 3). `0xF138A000` has 27 base sites, not 9 accessors. `F1030000` labels INV/TTS/HE/LE/OEMASK come from the port-19 branch of dump `0x626AE4` (format at `0xFD0E16`), v16 PASS.
4. **VPH/P2:** `f4808000 +0x1E0` (`0xA46F66..6A`) is the one unbounded poll; a self-clear rule is an assumption [A]. cp-pipe polls are counted loops; six self-tests fail on plain storage [I]. `0x007945C0` has no loop.
5. **AIF:** pages `0xF3015000..F3C15000` have no polls or IRQs; plain storage reset 0 suffices for the code shown. The `+0x5000` pages of the RdcL0 unit bases are touched at boot (E9350).
6. **ADF readiness (E9550 corrected):** INTID `0xFB` is the MTG RECV sync channel (period register `0xF5410A30`, counter `0xF54115BC`), not `INT_NO_ZPD_GENERAL`; gate byte `0x01A16D46` gates only log events. The chain from the ISR to the readiness callbacks is in `contracts/adf-readiness-chain.md`; 13 declared P0 items are in `p0-overrides.json` and the `items` section of `sim-priority.json` (page classes now P0 15, P1 103, P2 4, P3 53).
7. **Census gaps:** the retry workers found 31 registers not in the denominator (`F300C300..C310`, `F300C400`, `F300C430`, `F3850604`, `F3820820`, ...; list `workers/r4/retry-aif-gaps.txt`) and accessors that pass bases through pointers; the denominators need a rebuild.

## 3. Failure patterns (feed into every brief)

Direction (read then immediate store is not RMW; OR-merge is not a plain store; stores through `bl` callees); sites must be `ldr`/`str`, never ALU, branch or load lines; counts only with a re-run scan (`movw`/`movt` and `movs`+`movt`, any `movw` with a shared `movt`); gates per block, not per function; no semantic labels (channel-index, IMSC) without a string or constant; table-walk loops over the CP image are not argument-buffer copies; E9510 is not a register-map source; width wording must match the instruction (`ldrb`/`ldrh`).

## 4. Escalation list (failed verification twice; only these may get a Sonnet child)

`pages 0xf3822000`, `0xf3832000`, `0xf3922000`, `0xf3932000` (per-block gates `F3822204`, `F3832204`, `F3922204`, `F3932204`), `0xf3830000` (read of `F3830048` at `0x25D356`), `0xf3850000` (accessor `0x7948C8` reads block `F3850700`), register `0xf3411304`. Not yet retried: ISP pages (3 of 19 updates), the 41 trampoline tasks, 4 LOCATED RES pages.

## 5. Limits and next boundary

Sampling was 20-100 %; unsampled `DECODED` items stay `unverified`. No page was promoted to CONTRACT this round by a Haiku worker and kept. Next: second Haiku pass for ISP/VPH large pages and RES gaps, census denominator rebuild with the audit gaps, the 41-task needs-runtime probe batch, and the escalation list.
