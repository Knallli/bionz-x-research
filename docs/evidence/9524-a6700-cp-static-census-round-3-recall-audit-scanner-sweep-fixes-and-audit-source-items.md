# E9524 - ILCE-6700 CP static census round 3: brute-force recall audit (`cpmap_audit`), scanner and sweep fixes, `audit` items (denominators version 2), fieldscan wording fix

Date: 2026-12-02/03. Static only; no emulator run, no camera, no Ghidra write. Tooling: E9520; rounds 1 and 2: E9521, E9522. Labels: **[O]** observation, **[I]** inference, **[A]** assumption.

## 1. Inputs and identities

| Item | Value |
| --- | --- |
| Image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, 17,892,024 B, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, base `0x108000` (identity checked fail-closed by every tool) |
| Ghidra export | `artifacts/analysis/cpmap/ghidra_functions.jsonl` (48,721 functions, unchanged; no re-export) |
| Tools | `tools/research/cpmap_audit.py` (new), `cpmap_scan.py`, `cpmap_sweep.py`, `cpmap_shards.py`, `cpmap_indexer.py`, `cpmap_fieldscan.py`; tests `tests/test_cpmap_{audit,scan,sweep,indexer,fieldscan}.py` |
| Audit window parameters | `WINDOW` 48 instructions, start offsets up to 16 halfwords (Thumb) / 8 words (ARM) before each seed, windows clipped at unconditional terminators |
| Spot-check seed | 20261203 (`random.Random`) |

## 2. Recall audit (PART 1)

**Method [O].** `cpmap_audit find` ignores function boundaries. Seeds from raw encodings over all bytes: `movt rd,#>=0xF000` (Thumb-2 and ARM), `ldr rd,[pc,#]` whose literal word is >= `0xF0000000`, `mov/mvn/orr/add` with a modified immediate >= `0xF0000000`, `movs rm,#imm8` + `lsls/lsl rd,rm,#>=20`. 32,490 seeds. Each seed is decoded forward from several start offsets (the stream whose instruction boundaries before the seed win the vote), an independent propagator (`movw/movt`, `mov/mvn`, literals, add/sub/orr/eor/and/bic/rsb, shifts, image word loads) runs over the window, and every memory operand whose base resolves to `0xF0000000..0xFFFFFFFF` is a site: **11,892 sites** (ARM and Thumb). Example: fn `0x007945C0` builds `0xF54C0004` with `movs r5,#4; movt r5,#0xF54C` and polls it; the census had no site and no function there.

**Result against the census before any fix [O].** 8,358 sites found; 3,534 not found:

| Cause | Sites | Meaning |
| --- | ---: | --- |
| `data-region` | 1,590 | the window lies in an ASCII string or pointer run (audit false positive; 6 samples read as text) |
| `phantom-decode` | 831 | the audit's seed is not an instruction of the Ghidra or sweep listing (audit artifact: desynchronised Thumb-2 stream) |
| `in-extent-not-listed` | 17 | the site itself is not a listed instruction (audit artifact) |
| `no-function` (gap code, no extent) | 1,000 | **function not in Ghidra and not swept**: the main real miss class |
| real in-extent miss | 96 | **propagation limit**: 81 branch-target joins (the other path redefines the base register, or a loop head), 15 straight-line of which 9 are audit partial constants (`address-mismatch`: the window began between a `movw` and its `movt`) |
| unsupported base pattern | 0 | every in-extent site that is a real instruction uses a base pattern the scanner knows |

Causes inside the 1,000 gap sites **[O]** (fn `0x007945C0` is the model case): (a) the 2-byte `pop {..,pc}` of the preceding Ghidra function was counted as 4 bytes, so the extent hid the first halfword (`push {..,lr}`) of the next function, whose prologue the sweep therefore never saw; (b) prologue-less leaf accessors (`movw/movt/str/bx lr`) packed directly behind another function and referenced by nothing the sweep sees; (c) call targets reached only from sweep functions; (d) code swallowed by two data-mask rules (see section 3). Spot check by disassembly of 20 random remaining misses after the fixes (`audit-spot.json`, seed above): 15 real code in large gap functions (log-print wrappers around `bl 0xB287B4` with `movw/movt` device bases at `0x0025D1xx..0x0025D8xx`, `0x0052B4xx`, `0x0083xxxx` literal-base structure writers, `0x00BF13B8`), 5 data or nonsense (`movs r0,r0` zero runs, `0xFFFFFFFE` literals). All 20 are static candidates; none is promoted.

## 3. Fixes (PART 2) [O], each with constructed-fixture tests

1. **Exact extent end** (`cpmap_sweep.extent_end/extent_mask(.., data)`): a Ghidra extent ends at the real size of its last instruction. Test: `ExtentEndAndChaining`.
2. **Chained call-target seeds**: call targets of accepted sweep functions are seeds (786-1,410 depending on the pass).
3. **Adjacent seeds**: the code directly behind a Ghidra or sweep function, validated like seeds and in addition >= 4 instructions and a return (`seed:adjacent-weak` otherwise; literal pools the function reads are skipped); confidence `medium` only with an incoming reference, else `low`. Sample of 8 adjacent functions with device sites: 8 real code.
4. **Join conflicts keep the fall-through value** (`cpmap_scan`, origin `path-join`): a register that another incoming path redefines keeps the value that falls through into the target (loop heads: first iteration); such values are dropped again behind any backward branch and never survive a terminator. Tests: `PathJoin` (join conflict, loop head, behind-loop, after terminator).
5. **Data mask**: a run of >= 4 image-range words is not data when >= 75 % of the words start with a Thumb-2 32-bit halfword (`movt rd,#small`); a run of >= 8 device-range words is not data when more than 1/8 are not 4-byte aligned (`ldr.w` pairs). Masked bytes in the image 3,367,923 -> 3,013,129. Test: `DataMaskCodeLikeRuns`.

Census engine (Ghidra scan + sweep, in memory) before and after: sites 10,365 -> 11,578 (0 lost, 1,213 gained: origin `movw/movt` 659, `path-join` 431, `via-pointer-table` 84, `literal` 39; source `sweep` 822, `ghidra` 391); pages with sites 120 -> 130; registers 2,765 -> 3,069; accessor functions 3,746 -> 4,091; sweep functions 22,557 -> 27,510. Audit sites found 8,358 -> **9,106** of 11,892.

**Remaining after the fixes [O]**: `no-function` 277 (258 clean) on 57 pages / 209 registers; `data-region` 1,555; `phantom-decode` 928; `in-extent-not-listed` 17; `address-mismatch` 9; real in-extent misses 0. `cpmap_audit functions` (entry = nearest prologue within 0x3000 bytes in the same gap, or the window start right behind a terminator; full sweep descent must reach the site): 4 audit functions accepted; of the rest: no entry 153, descent rejected 99 (`path-into-data` 33, `span-too-large` 38, `undecodable` 22, `low-density` 6 incl. earlier), 6 covered. Per-page and per-register lists: `artifacts/analysis/cpmap/audit/v4/audit-report.json` (`miss_pages`). [I] The 258 are real code in large gap functions whose entry no heuristic identifies; a Ghidra re-analysis (a write operation, not done here) is the clean fix.

## 4. `audit` items and denominators version 2 (PART 3) [O]

New source `audit` (`cpmap_shards.SOURCES`): page, register or function first added by a recall-audit round; carries `audit_round` and `audit_via` (`ghidra`, `sweep` or `audit`, how the extent tools see it). Build: `cpmap_indexer build --index-only --audit-functions` into a scratch directory, then `--shards-from <db> --audit-round 1` (merge by key, no `--allow-drop`). `denominators.json` gets `version` 2 and `audit.rounds[]` with the counts before and after.

| Metric | Before | Added (`audit`) | After |
| --- | ---: | ---: | ---: |
| Target device pages | 163 | 12 | 175 |
| Register addresses | 2,765 | 306 | 3,071 |
| Accessor functions | 3,746 | 347 | 4,093 |
| Contracts / INTIDs / tasks | 22 / 194 / 280 | 0 | unchanged |

New items by domain (pages / registers / functions): AIF 4/113/31, ISP 4/75/7, RES 3/38/17, STOR 1/46/82, VPH 0/22/156, PIPE 0/1/35, SCU 0/6/9, TMR 0/2/7, LDR 0/2/1, PERI 0/1/1, GPE 0/0/1. `audit_via`: functions sweep 324 / ghidra 21 / audit 2; registers sweep 177 / ghidra 129; pages sweep 6 / ghidra 6. All are `LOCATED` (`tool:cpmap_scan`), verifier `unverified`. New pages: `0xF1056000`, `0xF105C000`, `0xF105D000`, `0xF13B2000`, `0xF3950000`, `0xF4001000`, `0xF4330000`, `0xF4331000` (211 sites, 71 registers, `isp-indexed-block` family), `0xF4442000`, `0xF4930000`, `0xF4DE9000`, and `0xF0000000` (2 sites, `path-join` + image table word: the legacy comparison already classed this page as data; treat as a probable `RESIDUE/misdecode` candidate, not decided here).

**Merge preservation [O]** (`cpmap_audit preserved --backup artifacts/analysis/cpmap/backup-pre-audit`): every old key present, no changed `state`/`evidence`/`verifier`/`verifier_note`/`note`/`reason`/`runtime`/`probe`/`model_contract`, equal `DECODED`/`CONTRACT`/`RESIDUE` totals and equal verifier counts over the old keys, every added item `LOCATED` + `audit`. The dashboard `--check` is green.

## 5. Fieldscan wording (PART 4) [O]

`cpmap_fieldscan` named a RAM data source `mem@<insn VA>`, which reads like a memory address. It is now `*arg<N>+<off>` (a field of an argument object), `*[<src>]+<off>` (a field behind another loaded pointer), `*<addr>` (constant address) or `*[<reg>]+<off>`; two loads of one field stay distinct values internally (the load site is an internal suffix that is dropped from every printed name). Each store of a multi-store field-read now states its own register bits (`store arg0+0x0 bits 0x000000ff from register bits 0x00ff0000, store arg0+0x1 bits 0x00000003 from register bits 0x00000003`). Seven regenerated function updates (`0x00B471C0`, `0x00B4723C`, `0x00B47256`, `0x0109FB60`, `0x00B46F10`, `0x00B7ECA6`, `0x00B7F196`) are in `artifacts/analysis/cpmap/workers/r3/fieldscan-fix.json` (`cpmap_fieldscan rewrite`); they are **not merged**. Tests: `DataSourceWording`.

## 6. Limits and next boundary

* Every site is a static candidate. `path-join` (431 new sites) and `via-pointer-table` bases hold on one path or one table entry only; they are weaker leads than `movw/movt` bases.
* The audit's own decoder desynchronises on Thumb-2 (928 phantom windows); a miss is only counted real when the stream is not contradicted by Ghidra or the sweep.
* Next: merge `fieldscan-fix.json`; decide `0xF0000000`; re-analyse the 258 gap sites in Ghidra (needs a write go-ahead); verifier sampling of the 665 `audit` items.
