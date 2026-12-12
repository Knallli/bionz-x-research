# CP static census map (`cpapp-b.bin`)

Deterministic, tool-generated static census of the ILCE-6700 CP firmware, in the pattern of
[`docs/dfeout-map/`](../../dfeout-map/README.md). The tracked shards in [`shards/`](shards/) hold
IDs, addresses, counts, states, evidence ids and short keywords only: **no firmware bytes and no
string text**. The generated data (SQLite database, site ledger, Ghidra function export) lives in
the git-ignored `artifacts/analysis/cpmap/`. Overview for readers: [docs/A6700_CP_RESEARCH_MAP.md](../../A6700_CP_RESEARCH_MAP.md).

This census **replaces** the Phase-0 Haiku leads (E9510 shards `M1..M7`, `B`, `C`, now in
[`shards/legacy/`](shards/legacy/README.md), marked superseded). The old MMIO leads decoded data
and misaligned code as Thumb (verifier precision 0-88 %). The read-only `compare-legacy`
command reads `M1..M7` to compare pages and poll loops. Only `B` and `C` (verified 19/19 and
25/25) seed the new INTID and task items.

Use the [AIF verifier results](shards/AIF.json) for the round-4 exceptions in
[E9525 §4](../../evidence/9525-a6700-cp-static-census-round-4-haiku-page-families-adf-p0-overrides-and-verified-failure-patterns.md).
[O, static] Six pages remain `LOCATED`. The four secondary dump blocks each test their own `+0x204`
before reading `+0x200`. The group dump also reads `0xF3830048` at `0x25D356`, and
`0x7948C8` reads the `0xF3850700` block outside the original accessor list.

| Item | Value |
| --- | --- |
| Input (pinned, fail-closed) | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, 17,892,024 B, SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` |
| Address | CP runtime VA = file offset + `0x108000` (= Ghidra address), mixed AArch32 ARM / Thumb-2 |
| Tools | `tools/research/cpmap_{ghidra,scan,sweep,domains,shards,indexer,dashboard,query,audit,fieldscan,fieldscan_verify,reach}.py`, `render_cpmap_status.py` |
| Tracked output | `shards/<DOMAIN>.json` (13 domains), `denominators.json`, `cpmap_progress.{json,md}`, `docs/images/cpmap-status.svg` |
| Generated (ignored) | `artifacts/analysis/cpmap/{ghidra_functions.jsonl,cpmap.sqlite,access-sites.jsonl,cpmap_index_report.json}` |

## Method

1. **Function extents and mode (Ghidra, read-only).** `cpmap_ghidra export` lists every function
   entry of the analysed program on the `ghidra-cp` server (port 8091, `/cpapp-b.bin`, `ARM:LE:32:v7`,
   base `0x00108000`) with `find_functions`, then reads the instruction addresses Ghidra decoded in
   each function with `disassemble_function` (GET only, one sequential connection). The listing is
   clipped to `[entry, next entry)` because Ghidra bodies can swallow other functions. The mode is
   decided per function by decoding the listed addresses with Capstone in ARM and in Thumb and
   comparing the mnemonics with Ghidra's (`ambiguous` single-instruction stubs are skipped and
   counted). The export records the program identity and is cross-checked with the strmap function
   list (`xcheck_strmap` in the database `meta`) and the `a6700_calls` side-car (call edges only).
2. **Scan (`cpmap_scan`).** Pass 1 walks only the Ghidra-listed instruction addresses are decoded, with the
   function's own mode; data and literal pools are never decoded as code. A bounded intra-function
   constant propagation tracks registers and `sp` spill slots: `MOVW`/`MOVT`, `MOV`/`MVN`
   immediates, `LDR Rd,[pc,#]` literals (ARM `pc+8`, Thumb `align4(pc+4)`), `ADD/SUB/RSB/ORR/EOR/AND/BIC`
   and shifts on known operands (immediate or known register, so base+offset resolves), and word
   loads from the image itself (pointer tables, origin `via-pointer-table`). A call clobbers
   `r0-r3,r12,lr`; a conditional definition makes its destination unknown. At a branch target a
   register keeps its value unless it is redefined between the earliest source and the target (or
   the target and the latest back-edge source); when the redefinition is on another incoming path and the
   previous instruction falls through into the target, the fall-through value is kept with the origin
   `path-join` (loop heads: the first-iteration value; it is dropped again behind every backward branch);
   after a terminator that is not a branch target only single-definition registers survive. Every load/store whose effective address lies in a declared
   device window is a **site**: function, site, page, offset, kind `R`/`W`/`RMW`, width, base
   origin (`movw/movt`, `literal`, `via-pointer-table`) and the stored constant when known. `RMW`
   marks a read and a later write to the same address in one function within 12 sites. Poll
   candidates are device-register loads followed within 10 instructions by a backward conditional
   branch (with the `tst`/`cmp` seen on the way). Everything is a *static candidate*: the join rule
   can miss a real value or, with a wrong extent, keep a stale one.
2b. **Off-function sweep (`cpmap_sweep`, pass 2).** Ghidra never made 10.2 MB of the image part of a function
   (13,468 gap regions); 28 % of the superseded legacy "strong" sites lie there. The sweep works on the gap
   bytes only (outside every Ghidra extent `[entry, last listed instruction + size)`) and never changes a Ghidra
   function:
   * *Data mask* (never a start, never executed): NUL-terminated printable runs of at least 10 bytes with 4
     letters, zero runs of at least 16 bytes, runs of at least 4 consecutive in-image pointer words and of at
     least 8 device-window words. (A first version without the NUL terminator masked Thumb `ldr rN,[rM]` code
     because those opcodes are printable ASCII; the terminator rule fixed it.)
   * *Entries*: strict prologues (Thumb `push {..,lr}`, `push.w`/`stmdb sp!,{..,lr}`, `str lr,[sp,#-4]!`; ARM
     `stmdb sp!,{..,lr}`, `str lr,[sp,#-4]!`), plus *seeds* without a prologue that have an incoming reference:
     a direct `bl`/`b` target seen in Ghidra code, or an image word with bit 0 set pointing into a gap
     (Thumb function-pointer idiom; confidence `medium` only inside a run of at least 3 in-image words).
   * *Validation*: recursive descent in the entry's mode (Thumb IT blocks tracked by hand). Accepted only when
     every reached instruction decodes and is not in the reject set (`udf`, `bkpt`, coprocessor load/store,
     `swp`, `rfe`, `srs`, `hvc`, `smc`), every direct branch target lies in the image and is aligned, no path
     enters data, a literal word the candidate itself reads, another claimed function (ends there) or runs off
     after something other than a `bl` (a no-return call tail is accepted, flag `noreturn-tail`), span
     <= 0x4000, decoded bytes >= 50 % of the span, >= 4 instructions (3 for seeds) and (ARM) <= 60 % conditional.
   * *Output*: synthetic functions, `source = sweep`, never merged into Ghidra functions, each with a
     `confidence` flag: `high` = pop restores the pushed registers and the entry has an incoming reference;
     `medium` = one of the two (seeds: returns and >= 4 instructions); `low` = only the code shape is valid.
   Round 3 (E9524) closed four gaps found by the recall audit: a Ghidra extent ends at the real size of its last
   instruction (a 2-byte `pop {..,pc}` no longer hides the first halfword of the next function: fn
   `0x007945C0`); the call targets of accepted sweep functions are seeds too (`chained_seeds`); the code
   directly behind a Ghidra or sweep function is an *adjacent* seed (packed leaf accessors such as
   `movw/movt/str/bx lr`; it must decode >= 4 instructions and return, otherwise `seed:adjacent-weak`;
   confidence `medium` only with an incoming reference, else `low`; literal pools the function reads are
   skipped); and two data-mask rules no longer mask code: a run of image-range words of which at least 75 % start
   with a Thumb-2 32-bit halfword (`movt rd,#small`), and a run of device-range words of which more than 1/8 are
   not 4-byte aligned (`ldr.w` pairs).
   They go through the same constant propagation (site `source` = `sweep`). Call-graph footprints of ISR
   handlers/tasks use the Ghidra call side-car for depth 1, which has no edges for sweep functions.
3. **Tables.** INTNO table `0x00E8B658` (stride `0x1C`, 195 slots = 194 INTIDs + the null
   terminator slot; `+0x0C` INTID, `+0x14` handler with bit 0 = Thumb, name pointer
   `word[0x00E8CB98 + intid*4]`) and the RTOS task table (`record(id) = 0x00E8E0D4 + id*0x28`,
   ids 1..280: entry|Thumb, priority, stack size, stack base). **`0x00E9049C` is the record of task
   `0xE5` (the capidtbl server, E9465), not the table base** and `[0x01A7A458 + id*4]` (E9507) is the
   *runtime* TCB pointer array in BSS, not the static record table. Footprints of ISR handlers and
   task entries are the pages of the device sites of the handler/entry function plus its direct
   callees (depth 1, from the side-car).
4. **Domains and model status (`cpmap_domains`).** Pages are grouped into 13 domains by ordered
   named ranges (evidence ids per range). Model status per page (`mapped`, `partial`, `opt-in`,
   `unmapped`) comes from a **declared table** `MODEL_WINDOWS` written from a read-only reading of
   `sony-a6700-cp.c` (line numbers recorded in each entry) and cross-checked by a test that parses
   every literal `cp_create_regs(...)` window of the source.
4b. **Table-indirect pages (`cpmap_domains.TABLE_INDIRECT`).** Pages whose base is not a constant in the
   code are *declared* with rule, evidence ids and status, and resolved from the image at build time (fail
   closed on any mismatch of a table word with its window or of the verified instruction bytes):
   `jpeg-unit-table` (0x00522234, E9470), `aic-port-table-display` / `aic-port-table-vph` (0x010E3920 stride 12,
   indices 0xBE..0xE2 and 0xE9..0xF0, E9480/E9481), `vfxmix-pointer-tables` (0x011A1874.., E9480),
   `vfxmix-unit-formula` (0xF5540000 + n*0x10000, n<3, E9480 section 4, inferred), `dcd-unit-table`
   (0x010E7AD8, E9480), `gpe-base-table` (E9495: the BSS table 0x01A6A398 is runtime-written, the two unit
   bases are cited constants), `isp-indexed-block` (0xF4009000 + idx*0x100000, idx 0..6, `disasm:0x00b5be3a`:
   `cmp r0,#7` / `add.w r0,r1,r0,lsl #20`, bytes verified in the image). They add 49 pages; a declared page
   with no constant-visible site is a `LOCATED` page with `source = table-indirect` (not seeded above LOCATED
   even inside an E9470 range), `declared_by`, `declared_status`, `declared_evidence`. No register
   addresses are invented for them.
5. **Windows.** Device space `0xF0000000..0xFFFFFFFF`, the Adam slave window
   `0xD4000000..0xDBFFFFFF` (`CP_ADAM_WIN_*`) and the PCIe-endpoint mailbox word `0x00107F00`
   (`CP_PCIE_EP_ADDR`); `0xFFFF0000+` addresses count only when dereferenced (mask-like constants
   are never *base* leads). No other windows are declared in `docs/A6700_ADDRESS_MAP.md`.

## Denominators and weights

Fixed in [`denominators.json`](denominators.json); the dashboard fails on any drift.

| Metric | Weight | Item key | Meaning |
| --- | ---: | --- | --- |
| Research contracts | 20 % | `dom-<domain>` (13), `x-*` cross-cutting (9) | one per domain plus named cross-cutting questions |
| Target device pages | 15 % | `0x<page>` | 4 KiB pages with at least one dereferencing site in a known function |
| Register addresses | 30 % | `0x<address>` | distinct device addresses with a site (register-offset granularity per page; sites themselves number in the tens of thousands and are in the ledger/database) |
| Accessor functions | 15 % | `0x<va>` | functions with at least one device site |
| INTIDs | 10 % | `intid:0x<id>` | INTNO table entries |
| RTOS tasks | 10 % | `task:0x<id>` | static task records, ids 1..280 |

### Origin of items and the denominator rule

Every item carries `source`: `ghidra` (a site in a Ghidra function), `sweep` (only sites in synthetic
sweep functions; also `confidence` and `sweep_sites`), `table-indirect` (declared page, no site), `table`
(INTNO/task records, contracts) or `audit` (page, register or function first added by a recall-audit round,
see below; `audit_via` = how the extent tools report it, `audit_round`). **Every item counts once in its metric and in the overall percentage,
whatever its source**; `denominators.json` also stores `sources` (per metric and per domain) and the dashboard
fails when the per-source counts drift. A page or register with sites from both passes is `ghidra` and keeps
`sweep_sites`. The dashboard prints the split in its "Origin of the items" table.

## States, evidence and promotion rules

| State | Weight | Meaning | Evidence required |
| --- | ---: | --- | --- |
| `UNMAPPED` | 0.00 | nothing known | none |
| `LOCATED` | 0.25 | static lead found by the tool | `tool:cpmap_scan` (seeded) |
| `DECODED` | 0.60 | semantics read from code | an E-id (`E9481`, `E9481:§5.1`), `disasm:0x...` or `ghidra:0x...` beyond the tool |
| `CONTRACT` | 1.00 | register-level behaviour written | as DECODED, plus `model_contract` = `modelled` / `opt-in` / `unmodelled-with-spec` |
| `CONTRACT` + `runtime: needs-runtime` | 0.80 | needs a runtime fact | plus a complete `probe` spec: `page`, `register`, `expected`, `cp_code` |
| `RESIDUE` | 1.00 | not a research target | `reason` in `not-device-access`, `misdecode`, `dead-code` **and** evidence |

`verifier` is `PASS` / `FAIL` / `unverified`, independent of the state. Workers cannot set it; only
`merge --verifier` (a verifier run) can. The INTID and task items start `PASS`/`FAIL` from an
independent recomputation of the table fields against the legacy E9510 shard (scope: table
fields, not semantics); every other item starts `unverified`.

Dashboard failures (`--check`, nonzero exit): count drift against `denominators.json`, duplicate or
missing key, a non-UNMAPPED item without evidence, `DECODED`/`CONTRACT` with only `tool:` evidence,
`RESIDUE` without a valid reason, `needs-runtime` without a full probe, `CONTRACT` without model
status, malformed evidence, invalid verifier mark, changed weights, other image identity.

## Commands (repository root, `venv`)

```powershell
# 1. one-time Ghidra export (read-only GETs, ~25 min; needs `python -m tools.research.ghidra_mcp start` for 8091)
.\venv\Scripts\python.exe -m tools.research.cpmap_ghidra export artifacts\a6700-boot\cp-fw\cpapp-b.bin --out artifacts\analysis\cpmap

# 2. build index + shards (minutes; merges by key, keeps states/evidence; stops if researched items would vanish)
.\venv\Scripts\python.exe -m tools.research.cpmap_indexer build artifacts\a6700-boot\cp-fw\cpapp-b.bin --out artifacts\analysis\cpmap --map-out docs\a6700-cp\cp-map

# 3. check / summary / SVG (`--out docs/a6700-cp/cp-map` is accepted as in the other maps' dashboards; it is the default)
.\venv\Scripts\python.exe -m tools.research.cpmap_dashboard --check
.\venv\Scripts\python.exe -m tools.research.render_cpmap_status --check
.\venv\Scripts\python.exe -m tools.research.cpmap_dashboard --markdown
.\venv\Scripts\python.exe -m tools.research.render_cpmap_status --write

# 4. query (read-only)
.\venv\Scripts\python.exe -m tools.research.cpmap_query 0xF42A0038 page:0xF42A0000 intid:0xA0 task:0xE5 fn:0x00BC72AA dom-vph VPH

# 5. supervisor/worker flow
.\venv\Scripts\python.exe -m tools.research.cpmap_indexer slice --domain VPH --state UNMAPPED,LOCATED --metric registers --limit 40
.\venv\Scripts\python.exe -m tools.research.cpmap_indexer merge worker-VPH-1.json [--dry-run]
.\venv\Scripts\python.exe -m tools.research.cpmap_indexer merge verifier-VPH-1.json --verifier
.\venv\Scripts\python.exe -m tools.research.cpmap_indexer promote 0xf42a0038 --metric registers --state DECODED --evidence E9481,disasm:0x00bc72c0 --note "status read"
.\venv\Scripts\python.exe -m tools.research.cpmap_indexer compare-legacy
```

Tests: `.\venv\Scripts\python.exe -m unittest tests.test_cpmap_scan tests.test_cpmap_sweep tests.test_cpmap_domains tests.test_cpmap_indexer tests.test_cpmap_status_svg` (`test_cpmap_status_svg` validates the tracked shards and the committed SVG and needs no image or database).
The build takes about 5 minutes (the sweep dominates); `compare-legacy` prints the legacy recall with a reason per missing page.
All writers (build, merge, promote, dashboard output) write a temporary file in the target directory
and `os.replace` it, so a shard is never left half-written; a merge with any invalid update writes nothing.

### Query command

`cpmap_query` accepts a device address (register, page and function matches are all printed), `page:A`,
`intid:N` (hex or decimal), `task:N`, `fn:A` / `FUN_xxxxxxxx`, a contract id or a domain id. Every answer
prints the **state label** (`UNMAPPED`/`LOCATED`/`DECODED`/`CONTRACT`/`RESIDUE`, with `needs-runtime`)
and the **verifier mark** (`PASS`/`FAIL`/`unverified`) of each item it names, plus the domain, evidence,
model status, accessor functions, polls/waits, handler/footprint and task data. A `LOCATED` label is a
tool-found lead, not a runtime observation. Without the generated database it still answers from the shards.

### Worker file (`cpmap-worker-v1`)

```json
{"schema": "cpmap-worker-v1", "worker": "vph-1", "updates": [
  {"metric": "registers", "key": "0xf42a00a0", "state": "DECODED",
   "evidence": ["E9481", "disasm:0x00bc7524"], "note": "VPH status; ISR 0xA0 reads it"},
  {"metric": "contracts", "key": "dom-vph", "state": "CONTRACT", "evidence": ["E9481"],
   "model_contract": "unmodelled-with-spec", "runtime": "needs-runtime",
   "probe": {"page": "0xf42a0000", "register": "+0x38", "expected": "bit 11 set around frame apply",
             "cp_code": "0x00ba9380"}}]}
```

Allowed update fields: `metric`, `key`, `state`, `evidence` (appended), `note`, `reason`, `runtime`,
`probe`, `model_contract`. A demotion needs `--allow-demote`. Verifier files carry only `metric`, `key`,
`verifier`, `verifier_note` and are merged with `--verifier`.

## Promoting an item, retraction, status image

The ladder, weights, who may promote and the retraction rule are in the hub
([A6700_CP_RESEARCH_MAP.md](../../A6700_CP_RESEARCH_MAP.md), "Maturity ladder, promotion and retraction rules");
the mapping to the other maps' ladder is `DECODED` = `DECOMPILED`, `CONTRACT` = `SPEC_READY` **without** an
original-code replay (static contract, label [I]). In short:

- Cite an evidence id (`E####`) or `disasm:0x...` / `ghidra:0x...` for `DECODED`; add `model_contract` for `CONTRACT`.
  Never promote an item from a QEMU model, a co-sim stop or a gdb-perturbed run alone.
- A verifier `FAIL` sends the item back to `LOCATED` with a note; demotions need `--allow-demote`. Refuted claims stay in
  their evidence record, marked superseded.
- One shard file per worker slice (`slice --domain`); the SQLite map is read-only; `cpmap_dashboard` refuses a shard
  set that does not cover `denominators.json` exactly; a fresh build is deterministic for the same image hash.
- **Status image:** `docs/images/cpmap-status.svg` is committed (no `status-assets` workflow exists for this map yet,
  unlike `.github/workflows/update-*-discord-status.yml` for the other maps). Run `render_cpmap_status --write` in
  the same change as any shard edit; `--check` and `tests/test_cpmap_status_svg.py` fail when it is stale. If a
  status-assets workflow is added, stop committing the SVG (the other maps' READMEs say the same).
- Slice workflow for agents: [`.github/skills/cpmap-slice-run/SKILL.md`](../../../.github/skills/cpmap-slice-run/SKILL.md).

## Recall audit (round 3, E9524)

`cpmap_audit` is an independent brute-force check that never uses a function boundary: it finds every code
construction of a device-space address followed by a dereference in a short straight-line window over **all**
bytes, in ARM and Thumb-2 (seeds: `movt rd,#>=0xF000`, `ldr rd,[pc,#]` of a device-range word, modified
immediates, `movs`+`lsls`; each seed is decoded forward from several start offsets, a small independent
propagator resolves `movw/movt`, literals, add/sub/orr/shifts and image loads), and compares the 11,892 sites with the
census. Causes: `found`; `data-region` (the window lies in a masked string/pointer run: audit false positive);
`phantom-decode` / `in-extent-not-listed` / `address-mismatch` (the audit's own instruction stream or partial
constant differs from Ghidra's or the sweep's: audit artifacts); `no-function` (real code in a gap that no
extent holds); `propagation-limit` / `base-pattern-unsupported` (a real stream the scanner missed).

```powershell
.\venv\Scripts\python.exe -m tools.research.cpmap_audit find artifacts\a6700-boot\cp-fw\cpapp-b.bin --out artifacts\analysis\cpmap\audit
.\venv\Scripts\python.exe -m tools.research.cpmap_audit census --out artifacts\analysis\cpmap\audit\v4        # scan + sweep in memory
.\venv\Scripts\python.exe -m tools.research.cpmap_audit compare --out artifacts\analysis\cpmap\audit\v4       # classification, report, 20-site spot sample
.\venv\Scripts\python.exe -m tools.research.cpmap_audit functions --out artifacts\analysis\cpmap\audit\v4     # audit functions
.\venv\Scripts\python.exe -m tools.research.cpmap_indexer build artifacts\a6700-boot\cp-fw\cpapp-b.bin --out <scratch> --index-only --audit-functions artifacts\analysis\cpmap\audit\v4\audit-functions.jsonl
.\venv\Scripts\python.exe -m tools.research.cpmap_indexer build artifacts\a6700-boot\cp-fw\cpapp-b.bin --out <scratch> --shards-from <scratch>\cpmap.sqlite --audit-round 1
.\venv\Scripts\python.exe -m tools.research.cpmap_audit preserved --backup artifacts\analysis\cpmap\backup-pre-audit
```

Result of round 1 (numbers in E9524): the fixes above raised the audit's `found` sites from 8,358 to 9,106; 258 clean
real misses remain (no validated entry: 153; descent rejected: 105). 665 items are new: 12 pages, 306 registers,
347 functions, all `LOCATED`, `source = audit`. **Denominators version 2** (`denominators.json`: `version`, `audit.rounds[]`
with the counts before and after); every old key keeps its state, evidence, verifier mark and note (`cpmap_audit preserved`
compares a backup with the shards: no missing key, no changed mark, equal `DECODED`/`CONTRACT`/`RESIDUE` totals and
verifier counts, every added item `LOCATED` + `audit`). Sites with origin `path-join` (435 sites; the base holds on the fall-through or first-iteration path
only) and `via-pointer-table` values are lower-confidence leads than `movw/movt` bases.

## Limits

* Static candidates only: no QEMU run, no camera access. A site proves that the code *can* access the
  register, not that it does, in what order, or with which value at runtime.
* Registers reached only through object-held bases or unresolved table indices are not constant-visible;
  such pages are listed as `lead_bases` (database table) but are not target pages unless declared in
  `TABLE_INDIRECT` (then page items only, no register addresses). Computed bases such as the per-unit offset
  families `0xF4x11000`/`0xF4x21000`/... (a shared accessor `0x00AFE89A` receives the block as an argument) remain open.
* Sweep precision is estimated, not proven: a 20-function sample (seed 20261203, `a6700_disasm`) was 19 real code, 1 data
  (a low-confidence pointer seed); several `pointer`/`low` entries start mid-function. Sweep sites are static candidates like all others.
* The Ghidra export depends on the analysed program (48,721 functions on port 8091 at export time);
  re-export and rebuild after a Ghidra re-analysis. Functions whose mode is `ambiguous` are skipped.
* Model status is a declared table, not a parse of every conditional in the QEMU source.

## Initial result (first build, 2026-12-02)

Ghidra program `/cpapp-b.bin` (port 8091): 48,721 functions, identical to the strmap function list (0 only-in-export,
0 only-in-strmap): 1,233 ARM, 47,484 Thumb, 4 `ambiguous` single-instruction stubs skipped; 2,588,885 instructions
walked. 6,186 sites (R 1,996, W 574, RMW 3,616; base origin `movw/movt` 5,926, `via-pointer-table` 236,
`literal` 24) on **92 pages / 1,661 register addresses / 1,864 accessor functions**; 15 poll candidates;
1,319 lead bases that are not dereferenced in the extent (database table `lead_bases`). Pages by model status:
unmapped 70, opt-in 10, mapped 8, partial 4. Overall maturity 27.02 %.

Known gaps (not hidden): the JPEG (`0xF55A0000+`), GPE (`0xF5500000/10000`) and loader pages have **no** constant-visible
site (bases come through tables or computed indices; sources: E9470, E9495); about 28 % of the superseded
legacy "strong" sites (456 of 1,632) lie in code that the analysed Ghidra program has not made part of any function,
so 63 of the 128 legacy strong pages are not in the new output (the 65 others are, and 72 of the 92 new pages were legacy-confirmed leads, plus 20 pages the legacy
leads did not confirm). Re-analysis of the Ghidra program (a write operation, not done here) and a new export
would close that gap. Comparison data: `cpmap_indexer compare-legacy`.

## Phase A2 result: off-function sweep and table-indirect pages (2026-12-02)

| Metric | Ghidra only | Now | ghidra / sweep / table-indirect |
| --- | ---: | ---: | --- |
| Target device pages | 92 | 163 | 92 / 28 / 43 |
| Register addresses | 1,661 | 2,765 | 1,661 / 1,104 / 0 |
| Accessor functions | 1,864 | 3,746 | 1,864 / 1,882 / 0 |
| Contracts, INTIDs, tasks | 22 / 194 / 280 | unchanged | table |

Sweep: 22,557 synthetic functions (6,864 prologue, 15,225 pointer seed, 468 call-target seed; confidence high
4,071, medium 15,829, low 2,657), 4,179 sites. Legacy recall: **92 of the 128 strong pages** are now in the
output (65 Ghidra, 22 sweep, 5 table-indirect). Of the 36 still missing, 33 are computed bases (the legacy site
is in a function that is constant-invisible: per-unit `0xF4x00000/11000/21000/61000/71000/b1000/c1000`
families, `0xF4331000`, `0xF3950000`, `0xF5405000/8000`, ...), 3 are data (`0xF0000000`, `0xF00E2000`,
`0xFFFF0000`) and `0xF01A2000` mixes data with code that Ghidra owns. Per page reason: `compare-legacy` output.
