# E9329 - A6700 strmap query CLI (`tools.research.a6700_strmap`) and strmap-first workflow

Date: 2026-12-01. Scope: a read-only query tool over the existing local strmaps, offline tests on
constructed fixtures, and the workflow documentation. No Ghidra server call, no QEMU run, no camera,
USB, SD, `/dev/mem` or service mode. No strmap, builder output or shared program was written or
changed. One offline manifest run (`a6700_ghidra_manifest --offline`, no network) wrote a new file to
the gitignored `artifacts/a6700-boot/analysis/ghidra-manifest/` directory while checking the hint line.

Labels: **[O]** observed (tool output or test run); **[I]** inference; **[A]** assumption; **[U]** unknown.

## 1. Inputs and identities

| Input | Identity | Source |
| --- | --- | --- |
| `artifacts/a6700-boot/analysis/strmap/` | 622 `*.sqlite` at run time: 127 `ghidra__` with `meta` (project, program path, image base, language, input sha256), 495 legacy `string_xref_index` files (`input_path`, no project) [O] | `a6700_string_index` (E9319) and `string_xref_index` builders |
| `a6700_address_map` table | `cpapp-b.bin` (project `a6700-headless`, base `0x108000`); `appFw.so` (project `a6700-appfw-full`, base `0x100000`) [O] | tracked table |
| `cpapp-b.bin` sha256 | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` on the local file and in the `a6700-cp` and `a6700-headless` `/cp` strmaps [O] | E9308, E9325 |

Three strmaps hold the same CP bytes: `a6700-headless:/cp/cpapp-b.bin` (base `0x108000`, v7),
`a6700-cp:/cpapp-b.bin` (base `0x108000`, v7, port 8091) and `a6700-headless:/e9309-thumb/cpapp-b.bin`
(base `0`, Cortex). The tool labels all three and never merges them.

## 2. What was built

- `tools/research/a6700_strmap.py`: subcommands `programs`, `search <text|regex>` (`--regex`, `-i`,
  `--program`, `--limit`), `func <name|0xaddr>`, `refs 0xaddr`, `export --json [pattern]`; `--compact`
  before or after the subcommand; `--dir` for another directory. Every database is opened with
  `file:...?mode=ro` and closed after its query. Nothing is cached on disk. Bad regexes, ambiguous or
  unknown program selectors, and a missing directory fail closed with exit 2 and a rebuild pointer.
- Placement: an address is converted with `a6700_address_map` only when the table entry matches the
  strmap's project and base, or when the table file's sha256 equals the strmap's `executable_sha256` and
  the base matches. Otherwise the hit records the reason. A legacy `elf_va` strmap applies the table
  slide; `shndx<<32|off` (ET_REL) strmaps are not mapped.
- Next step: each hit gives one runnable `venv/bin/python -m tools.research.a6700_disasm disasm ...`
  command at the first referencing function's start (not at the reference site, which can be a literal
  word), with `--space ghidra --arch thumb` for `ARM:LE:32` and `arm64` for AArch64. When no function
  references a string, the hit says so and points to Ghidra `get_xrefs_to`.
- Manifest hint: `a6700_ghidra_manifest` prints one `strmap hint:` line after its summary table when a
  program row has a strmap. `--stdout` output is unchanged.
- Tests: `tests/test_a6700_strmap.py` (25 offline tests, constructed SQLite fixtures in a temporary
  directory: search, regex, ignore-case, limit, selectors, func, refs, placement, programs warnings,
  missing directory, read-only open and unchanged files, export JSON). Focused runs only:
  `tests.test_a6700_strmap` (25 OK), `tests.test_a6700_ghidra_manifest` and `tests.test_a6700_address_map`
  (62 OK together).
- Docs: `docs/A6700_SESSION_SETUP.md` section 2.10 (strmap-first table, query examples, sender-hunting
  recipe, rebuild recipe); one row in `docs/INDEX.md`.

## 3. Worked examples on the real strmaps [O]

Commands run from the repository root with `venv/bin/python`.

1. `search "dmm_module_GetConfigData" --compact` returned 4 hits in 4 programs. The two CP copies
   (`a6700-cp`, `a6700-headless /cp`) reference the string at `0x591fc0` from `FUN_00591f04` (refs=1).
   `a6700-headless:/dmm.ko` (`0xce1`) and `a6700-headless:/e9309-thumb/cpapp-b.bin` (`0x489fc0`) have
   refs=0, which is not proof of no reference (H24).
2. `search "CamCore: Spinlock end ERROR" -i --limit 50 --compact` returned 6 hits: 2 strings in each of the
   three CP strmaps, with the `0x2645f4` string referenced from `FUN_00264530`. Output
   `truncated=False`. Wall time 0.62-0.85 s over all 622 files; a no-hit scan (`zz_absent_zz`) took 0.85 s.
3. `func FUN_00264530 --program a6700-cp:/cpapp-b.bin`: xrefs 5, strings referenced at sites `0x26455c`,
   `0x264560`, `0x2645a8`, `0x2645ae`. Placement `ghidra 0x264530 | file-offset 0x15c530`, which matches
   `a6700_address_map convert --program cpapp-b.bin --from file-offset --value 0x15c5f4` ->
   `ghidra 0x2645f4` for the string. The next-step command
   `disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --space ghidra --arch thumb --addr 0x264530 --count 8`
   decodes a Thumb prologue (`add r7, sp, #0xc`, `str fp, [sp, #-0x4]!`) [O].
4. `refs 0x2645f4 --program a6700-cp:/cpapp-b.bin`: one reference, site `0x2645a8` in `FUN_00264530`.
5. `search "set_default_value_i" --program a6700-appfw-full:/appFw.so`: one string at `0x402d898` with
   2406 references; the first is site `0x30b786c` in `FUN_031d9e90`. `func FUN_031d9e90` lists 20
   referenced strings. The next-step command at `0x31d9e90` with `--arch arm64` decodes
   `stp x29, x30, [sp, #-0x10]!` and `bl #0x30ac2b4` [O].
6. Legacy: `search "pam_set_data" --program legacy:lib/libpam.so.0.84.2` placed the reference
   `0x8c28` at Ghidra `0x108c28`, which is the table convention for a derived ET_DYN (base `0x100000`).
   The reason text says "derived convention: not a live Ghidra program" [O].
7. Refusals [O]: `search ... --program appFw.so` -> refused, matches 2 strmaps (`a6700-appfw-full:/appFw.so`,
   `legacy:lib/appFw.so`). `--program cpapp-b.bin` lists three labels. `--dir /nonexistent programs` ->
   exit 2 with the rebuild pointer.
8. `programs` output: 622 strmaps, 127 ghidra and 495 legacy. Warnings include "same name as N other
   strmap(s)", "same executable sha256 as N other", and "analysis_state=raw" (fixture only; the real Cortex copy is `analysed`),
   and "no meta table" for files without one. Wall time about 0.7-1.1 s.

## 4. Failures and corrections during the work [O]

- Argument parsing: a subcommand default overwrote `--dir` given before the subcommand, so a test
  silently read the real strmaps. Fixed with `default=argparse.SUPPRESS` on the subcommand copies.
  `test_cli_compact_is_one_line_per_hit` and `test_missing_directory_fails_closed_with_rebuild_hint`
  failed before the fix and pass now.
- The first `next` for a string pointed at the reference site, which can be a literal word (PARAM refs);
  `disasm` reported "no instruction decodes". Changed to the referencing function's start.
- The flat CP image defaulted to `arm64` in `a6700_disasm` and failed; the tool now passes
  `--arch thumb` for `ARM:LE:32` languages.
- A same-bytes copy under another project was unmapped by name only; it is mapped by the sha256
  comparison against the local table file when that file exists (verified on this checkout).

## 5. Limits [I] [A]

- No cache index: the full scan over 520,832 strings across 622 files is under one second on this
  checkout. Revisit if the directory grows several-fold.
- Thumb is assumed for `ARM:LE:32` programs. That is verified for the CP function decoded above and
  for the 2.7 statement that the CP body is Thumb-2, not for every function. E9306 records the v7
  variant as ambiguous.
- A zero-reference result is not evidence of absence (H24). The strmap has no call graph; callers come
  from `a6700_disasm xrefs`, which sees direct BL/B and ADRP+ADD only.
- Local-only: the SQLite files are not in git. A second machine needs the rebuild recipe in section 2.10.
  The mapping by bytes needs the local `artifacts/a6700-boot/cp-fw/cpapp-b.bin`.
- The legacy builder replaces its own outputs; the Ghidra builder refuses to overwrite.

## 6. Next boundary

Use `a6700_strmap` for string and reference questions in F12 and sender hunts. A decompile still
needs the Ghidra MCP server. No runtime claim follows from this record: it is static and read-only.
