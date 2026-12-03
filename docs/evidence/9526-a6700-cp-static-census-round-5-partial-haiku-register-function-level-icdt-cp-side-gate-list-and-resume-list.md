# E9526 - ILCE-6700 CP static census round 5 (partial): Haiku register/function work verified, Icdt PCIe-DMA CP side, census declared items, bundled probe gate list, resume list

Date: 2026-12-03. Static only; no emulator run, no camera, no USB. Tooling E9520, rounds E9521-E9525. Owner rule of 2026-12-03: Haiku agents only; the one Sonnet child allowed for page-level escalation was launched at the end of the round and cancelled before any output (session closed). Round 5 is **partial**: page-level CONTRACT synthesis was not done. Labels as in E9520. IDs and addresses only.

## 1. Output and precision

| Worker | Scope | DECODED updates | Verifier |
| --- | --- | ---: | --- |
| r5-vph | VPH registers `f42a6xxx`, `f54c0008/18/20..80`, 117 functions | 157 | v18: 39/40 (FAIL `0x007942a8`: write order vs `bl` chain misdescribed) |
| r5-tasks | 43 trampoline tasks re-checked; `task:0xb9`, `task:0xba` | 2 (+43 demoted to LOCATED) | v18: 2/2 |
| r5-isp | ISP registers/functions, poll candidate `0x00b5f4dc` | 20 | v17: 12/12 |
| r5-pipe-res | PIPE setters (42 bits[17:16], 38 bit31), RES | 96 | v17: 30/32 (FAIL `0xf5410214` skipped-store guard, `0x005897fc` gate list) |
| r5-gaps | 25 declared registers + 6 declared functions, per-block dumper gates | 39 | v19: 14/17 (FAIL `0xf3932204`, `0x00afe89a`, `0xf300c304`) |
| r5-icdt | CP side of AP Icdt PCIe-DMA (LINK) | 20 | v19: 8/11 (FAIL `0xf811e700`, `0xf67800c4`, `0xf678000c`: negative claims without a full scan) |

Children: Haiku 5.5: 6 workers + 3 verifiers (v17-v19); Sonnet 5.5: 1 launched at the end, cancelled without output; Opus 0. Verifier precision: v17 95.5 % (42/44), v18 97.6 % (41/42), v19 78.6 % (22/28). Dashboard 40.81 % (start of round, after declared-items rebuild) -> 40.90 %; denominators 3,151 registers (+55 declared) / 4,099 functions. Nine r5-gaps registers on page `0xf3a50000` (no census page) are kept in `workers/r5/declare-unknown-pages.json`.

## 2. Findings [O unless marked]

1. **Trampoline tasks:** `0xB277DC` is a one-shot dispatcher: lookup `0x5FA064` returns `[0x1A73B20 + 4*id]`, then it calls the pmf at `[obj+0]`. The 43 DECODED tasks `0x7d..0xaa` pass objects in RAM (`0x01xxxxxx`) through wrappers `0xB27816` (81 sites) and `0xBFE4C2` (6 sites); none is statically resolvable. All 43 are back at LOCATED. `task:0xb9`/`0xba` are two receivers on mailbox id `0x008F013A` (not code; error strings `ID_TSK_ULOGIO_LOGREC1/2`), body `0x55BBA4`, endless receive (timeout -1).
2. **ISP:** `0x00b5f4dc` is not a poll (two counted loops, 7 iterations; reads `0xf40010fc..0xf46010fc` via table `0x00E715D4`); the simulator needs those seven reads answerable. `0xf4331440..58` is written by `0x53c05c` (tbb entry 3, decodable).
3. **VPH:** state word `0x017059b0` gates the block writers: `0x7942a8` needs 0, `0x794334` needs `[0x59b4]==arg0` and 1 then sets 2, `0x2708c0` needs 2 and sets 3. No polls in the 119 functions.
4. **Icdt, CP side:** the CP has no register-level step for an AP bank-A q=5 transfer; the AP writes CP DRAM and rings INTID 290 (IN0, `0xBD2330`) or 289 (IN1, `0xBD2348`); binding table `0xE8C244/0xE8C260` [verifier PASS]. The E9551 refusal ("q != 0: not pcie-if") is an AP-side link-model decision. CP init `0x561320` writes `F6780000` `+0x0C/+0x2C/+0x54/+0xA8/+0x90/+0xC4` (E9239 said never). Details in `contracts/icdt-pcidma-cp-side.md`; six needs-runtime probes. Six items added to `p0-overrides.json` (19 declared P0 items).
5. **Dumper gates:** each block of `0x25DB90` has its own gate; zero skips only its block. `F3932204` was graded FAIL (`mov.w r0,#0x10000` at `0x25E1B2` overwrites the gate value before the load). `0x00afe89a` reads 12 words through a pointer argument; "MMIO" and "11 callers" are unproven (64 call sites by xrefs).

## 3. Failure patterns added to the briefs

Guards that skip stores (`bhi`/`cmp`) must appear in notes; selectors that only choose a payload are not gates; early-return branches before a store block are gates; check the base/gate register is not reassigned between load and use; negative claims ("only access", "written once", "unmapped") need xrefs or a complete scan; no MMIO claim from a pointer argument alone; write order relative to `bl` must come from offsets; `blx` targets switch to ARM; the evidence format admits only `E####`, `doc:`, `disasm:`, `ghidra:`, `tool:` (not `xrefs:`).

## 4. Resume list

See "Resume here" in `docs/A6700_CP_RESEARCH_MAP.md`. Bundled needs-runtime probe gate list (not run): `artifacts/a6700-boot/gates/cpmap_r5_probe_gates.txt`.

## 5. Limits

All r5 DECODED items other than the 108 verifier-sampled ones stay `unverified`. No page-level CONTRACT was created. The gate list names PCs only; register selections (`regs=`) are placeholders where the value register is not established.
