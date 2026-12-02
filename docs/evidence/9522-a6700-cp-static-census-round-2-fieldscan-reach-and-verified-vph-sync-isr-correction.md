# E9522 - ILCE-6700 CP static census round 2: deterministic accessor classifier (`cpmap_fieldscan`), static reachability (`cpmap_reach`), simulator-priority classes, and the verified refutation of the E9510 VPH `+0x38` claim

Date: 2026-12-02. Static only; no emulator run, no camera. Tooling: E9520; round 1: E9521. Labels as in E9520.

## 1. Swarm and precision

| Worker / tool | Scope | Updates | Verifier result |
| --- | --- | ---: | --- |
| intid-1, intid-2 | INTIDs | 34 + 19 | 30/34 sampled PASS (4 FAIL, demoted) |
| task-1, task-3 (task-2: 0 decoded) | RTOS tasks | 9 + 49 | 21/21 PASS |
| vph-2 | VPH | 49 | 41/41 PASS |
| stor-2 | STOR, SCU | 39 | 38/39 (1 FAIL) |
| aif-2, isp-2 | AIF, ISP, round-1 redo | 115 + 44 | 151/159 (8 FAIL) |
| fieldscan (Sonnet-built classifier) | 2,485 functions, 946 registers | exact only | 66/67 functions, 42/42 registers; author's own Unicorn differential 2,598/2,598 |
| reach (Sonnet-built) | call graph, ranking | - | tool tests 93 pass |

Verifiers (Sonnet): v4 49/53, v5 79/80, v6 151/159, v7 108/109. 13 items demoted to `LOCATED`. Children this round: 8 Haiku workers, 2 Sonnet tool builders, 4 Sonnet verifiers. Overall dashboard 29.05 % -> 38.63 %.

## 2. Findings

1. **[O, verifier PASS] E9510 item 5 is refuted.** ISRs `0x00BC72AA` (INTID `0xC6`) and `0x00BC7370` (`0xC5`) do not read or clear VPH `+0x38`. They call `0x00BA9380(r0, 1, 9|10)`, a RMW of bit 9 or 10 in the RAM halfword `0x02267730`, which tail-calls `0x00BC95BE` -> `0x00B9FDFE`; `0x00B9FDFE` is the only code that touches `0xF42A0038` (`ldr`, `pkhbt`, `str`).
2. **[O, PASS]** VPH status core: `0x00B9FFE0` reads `+0xA0`; `0x00B9FFEA` writes `+0xA4`; `0x00B9FFF4` writes `+0xA8`. ISR `0x00BC7524` maps status bits 4..7 to event flag `0x48` with masks `0x10000..0x80000` through `0x00BCC5D8`, then writes the status back (write-1-to-clear is inferred).
3. **[O, PASS]** More unbounded or bounded waits: SCU command block (`0x00BEF642`) unbounded; `0x010A0228` on `0xF13A8100/0x108` bounded (returns 2), exits on nibble 0xF or 8 after an initial 0xE; `0xF35A1000` `+0x284` only if bit 31 is set on entry.
4. **[O, PASS]** INTID dispatch slots `0x0170B2CC..E4` (INTIDs `0x6C..0x72`) are filled by installer `0x008552E8` through setters `0x007989EC..0x00798A34`.
5. **[O, PASS]** Handlers in `0x0052E2xx..0x0052F0xx` end in `set_flg(0x47, bit)` gated by `0xB89146(obj) == 1`, waking task `0xAF` (`clr_flg(0x47,0xFFF00000)`, then `wai_flg(0x47,0xFFFFF,1)`); 20 `set_flg(0x47)` sites in `0x52E336..0x52F018`. 43 tasks share the trampoline entry `0x00B277DC` (object via `0x005FA064`, `blx r1` at `0x00B27810`): their real bodies are runtime-registered.
6. **[O]** Static reach is weak: 74,269 functions, 20,738 indirect transfers of which 116 resolved; 6 of 163 pages reached from boot lists 1/2 or the phase task (`0xF5400000`, `0xF1250000`, `0xF5500000`, `0xF5510000`, `0xF5410000`, ...); 26 more only from tasks/ISRs; 131 not reached statically. Simulator classes P0 10, P1 98, P2 3, P3 52.
7. **[O]** The TCB `0x01A6CD2C` belongs to task `0x10` (the phase task, entry `0x00670172`, record at `0x00E8E34C`); candidates `0xD1`/`0xD2` are excluded. `0x0066DDF2` is not reachable from `0x00670172`; its only caller is `tsk_init` `0x00153354` (E9507 over E9465). Task `0xE5` `0x00E9049C` base arithmetic agrees with the record base `0x00E8E0D4`.
8. **[I] Classifier label.** `cpmap_fieldscan` notes state mechanics only (address, width, direction, mask, shift, constants, argument-bit mapping); they do not state field meaning. Five notes carry a wrong data-source wording (`mem@<insn VA>`), seven multi-store notes under-specify the per-store shift (coverage-audit child regenerates them).

## 3. Limits and next boundary

Sampled verification covers 15-100 % of each worker; unsampled `DECODED` items stay `unverified`. The 87 roots without a function (22 tasks, 65 ISRs) have no reach closure. Next: round 3 (P0 contracts, E9523).
