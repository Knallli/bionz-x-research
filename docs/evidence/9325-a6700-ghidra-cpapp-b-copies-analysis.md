# E9325 - A6700 CP image: raw `/cpapp-b.bin` analysed on 8091, and the `/e9309-thumb` copy on 8089 rebuilt after a discard

Date: 2026-12-01. Static analysis only: Ghidra MCP reads, the authorised analysis and save of the two
programs named below, and the strmap and manifest builders. No QEMU run, no camera, USB, SD, `/dev/mem`
or service mode. No `save_all_programs`. No other shared program was saved or closed. The
`/e9309-thumb/cpapp-b.bin` state that existed before this work is not recoverable (section 2).

Labels: **[O]** observed (MCP response, builder output, file byte); **[I]** inference from [O];
**[A]** assumption; **[U]** unknown.

## 1. Inputs and identities

| Input | Identity | Source |
| --- | --- | --- |
| `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, 17,892,024 bytes | E9308 input table; both strmaps report the same sha256 prefix `61b7fe5c0ce2` [O] |
| `/cp/cpapp-b.bin` (8089, shared) | `ARM:LE:32:v7`, base `0x00108000`, saved | reference; E9312 section 1 records it at the E9309 saved state |
| `/e9309-thumb/cpapp-b.bin` (8089) | `ARM:LE:32:Cortex`, base `0x00000000` | same bytes, Cortex language, base 0 (E9308 copy recipe) |
| `/cpapp-b.bin` (8091, project `a6700-cp`) | `ARM:LE:32:v7`, raw import at base 0 | the 8091 raw copy named in the brief |

Language note [I]: E9306 records `ARM:LE:32:v7` as "variant ambiguous". This work kept `v7` on 8091 to
match `/cp`; the Cortex copy was kept for `/e9309-thumb` because E9308 used it. No variant was
asserted by this work.

## 2. `/e9309-thumb/cpapp-b.bin` on 8089: state before acting

Observed before any action [O]:

- `get_change_token`: `1796057735264:a7d7d210:200060`, `unsaved_changes: true`.
- `get_metadata`: `ARM:LE:32:Cortex`, base `00000000`, function_count 872, symbol_count 2647.
- `analysis_status`: `analyzing: false`, `analyzed: false` (auto-analysis had never completed).
- Starts that match `/cp` (same size, same body end):
  `0x1F1634` (406 B, body end `0x1F17C9`, `/cp` `0x2F9634` is the same size), `0x1F1844` (42 B),
  `0x1F1890` (84 B), `0x1F1908` (170 B), `0x1F1550` (116 B), `0x1F15E0` (26 B).
- Anomaly [O]: `0x1F146C` is 328 B with `body_end` `0x0074D371`, a body range that leaves the
  image. The `/cp` function at `0x2F946C` is 188 B (`IdtTopSaVersionInitCaller`, body end `0x2F9527`).
  This is a junk range, not a valid body.
- `0x16F964` (182 B) is a function in this copy.

**The "872 functions per E9309" claim is not confirmed.** E9309 documents the shared `/cp` program only
and never names `/e9309-thumb`. A grep of `docs/evidence/` for `872` finds no record that gives 872
for any copy (the only hits are unrelated). The copy is named in E9319 (its state was not built there)
and in the map source as an open frontier (F02). Its 872 figure therefore comes from the unknown earlier
session, and no record supports it.

Decision [I]: **discard.** Reasons: (a) unsaved work of unknown origin with a junk body range; (b)
matches no documented state (no record gives 872 for this copy); (c) the brief's rule is "if it does
not match or is clearly junk, close with save false and re-analyse". Action taken:
`close_program(name="/e9309-thumb/cpapp-b.bin", save=false)` (dry run is not supported for close).
Result: `success: true`. The program was then reopened with `open_program(auto_analyze=false)`:
`function_count: 0` and `get_change_token` `1796057735264:ff0804a7:3`, `unsaved_changes: false`.
So the saved version on disk was a raw import, and the 872-function state was never saved. It is lost,
and no copy of it was taken [O].

## 3. Re-analysis of `/e9309-thumb/cpapp-b.bin` (8089)

Settings unchanged: `ARM:LE:32:Cortex`, base `0`, `reanalyze` (full auto-analysis) [O]. The `reanalyze`
POST timed out with "may have been applied"; `analysis_status` then reported `analyzing: true`, so it
had been applied [O]. The bridge was switched to 8091 and back during the wait, so the function counts
below were read from one server per phase.

Function count trace (`analysis_status`, `analyzing: true` unless marked): 3,354 -> 8,562 -> 13,155 ->
16,667 -> 19,240 -> 22,473 (flat for several polls) -> 31,289 -> 31,358 -> 31,361 -> 36,070 -> final
`analyzing: false`, `analyzed: true`, `get_function_count` 34,884. The strmap later counted 34,883 functions.

Final [O]: `get_change_token` `1796140859849:ff0804a7:6871057`, `unsaved_changes: false`, `save_program`
returned `No unsaved changes` (the analysis had already saved), so no save was needed.

Starts after analysis [O]: `0x1F1634` (406 B), `0x1F1890` (84 B) and `0x1F1908` (170 B) are functions
with the same sizes as in `/cp`. `0x1F1844`, `0x1F146C`, `0x1F1550` and `0x1F15E0` are **not** function
starts in the re-analysed copy (no function at or containing them returned for the first three, and
`0x1F15E0` also returned no function). The copy's boundaries therefore differ from the old hand-built
state and from `/cp` at these addresses [O]. Whether the difference is a Cortex-vs-v7 effect or a
boundary error is [U].

## 4. `/cpapp-b.bin` on 8091 (`a6700-cp`): Part 1

Before [O]: `open_program` (path form, `auto_analyze: false`) gave `ARM:LE:32:v7`, base 0, 0 functions,
16 symbols, `function_count: 0`.

Setting: `set_image_base 0x00108000`, the recipe of E9301 C03 (rebase then full auto-analysis) [O].

First attempt (stalled):
- The `set_image_base` POST timed out but applied: base `00108000`, function_count 853, `analyzing: true`.
- The count stayed at 853 for about 20 minutes while the JVMs were busy (`ps`: the 8091 JVM at about 147 %
  CPU). It did not move.
- Per the coordinator's 15-minute rule, the program was closed with `close_program(save=false)`. Nothing
  of value was discarded: the program held only the raw import and the base change. Closing did not
  save anything [O].

Retry (completed):
- Reopened raw (`open_program`, `function_count: 0`), `set_image_base 0x00108000` again (timed out but
  applied; 853 functions, `analyzing: true`).
- Count trace: 853 -> 36,668 -> 43,620 -> 48,721 -> `analyzing: false`, `analyzed: false` (the flag stayed
  false in MCP output; the analysis itself completed).
- `save_program` (this program only): `success: true, saved: true`.

Final [O]: `get_metadata` `00108000`, `ARM:LE:32:v7`, function_count 48,721, symbol_count 869 at the 853
point (not re-read at completion).

## 5. Strmaps (new files, `a6700_string_index build`)

Produced under `artifacts/a6700-boot/analysis/strmap/` (git-ignored) [O]:

| Strmap file | Program | Language, base | strings | functions | refs |
| --- | --- | --- | --- | --- | --- |
| `ghidra__a6700-headless__cp__cpapp-b.bin.sqlite` (existing, E9319) | `/cp/cpapp-b.bin` | v7, `00108000` | 38,427 | 48,724 | 37,021 |
| `ghidra__a6700-cp__cpapp-b.bin.sqlite` (new) | `/cpapp-b.bin` (8091) | v7, `00108000` | 38,429 | 48,721 | 37,021 |
| `ghidra__a6700-headless__e9309-thumb__cpapp-b.bin.sqlite` (new) | `/e9309-thumb/cpapp-b.bin` | Cortex, `00000000` | 37,840 | 34,883 | 6,599 |

`strings_truncated: false` for both new files. The 8091 build reported `refs_from_function_ambiguous_name`
20 (`/cp` E9319 reported 20 as well) [O].

Comparison with `/cp` (the 48,724 reference) [O]:

- Functions: 8091 has 48,721, `/cp` has 48,724. Difference **-3**. Cause [U]: the 8091 analysis
  finished without the 3 functions that `/cp` holds, or `/cp` holds 3 that were created by hand (E9301
  and E9306 record function creations in `/cp`). Not resolved here.
- Strings: 38,429 vs 38,427 (+2) [O]. Cause [U].
- Refs: 37,021 in both [O].
- The raw image sha256 matches (`61b7fe5c0ce2`) [O].

The Cortex copy has 6,599 refs against 37,021 for the v7 program. That gap comes from the language and
the copy's partial function starts, and it is not a comparable count [I].

## 6. Manifest

`python -m tools.research.a6700_ghidra_manifest` (read-only GETs): 8089 `ok`, 147 reported / 147 walked,
2 open, reconciled True; 8090 `ok` 1/1; 8091 `ok` 1/1, reconciled True. Totals: 149 walked, 149 reported.
Folders on 8089: `/` 143, `/cp` 1, `/e9301-cortex` 1, `/e9308-thumb` 1, `/e9309-thumb` 1 [O].

## 7. Limits and assumptions

- [A] The brief's "872 functions per E9309" is taken as unverified. No record supports it, so the
  discard decision rests on the junk range and the unsaved state, not on a documented mismatch.
- [U] The pre-discard 872 state is gone. It was never saved, and no copy of it was taken.
- [O] The 8091 first attempt stalled at 853 functions for about 20 minutes, and the retry completed. Only
  one retry was run, so it is one completed run, not a repeatability claim.
- [U] Whether 8091's 3-function shortfall against `/cp` is a real analysis difference is open.
- [O] `analyzed` stayed `false` on 8091 in MCP output after `analyzing` went `false`. Not explained.
- The manifest and strmap files are git-ignored and are not evidence themselves; this record is the
  evidence.

## 8. Next boundary

1. Explain the 3-function gap between 8091 (48,721) and `/cp` (48,724): diff the two function-start lists
   (paged `get_functions`/`find_functions` reads) and check whether `/cp` holds hand-created starts.
2. Decide whether `/e9309-thumb` should be re-used for Cortex decodes: its function starts at
   `0x1F1844`, `0x1F146C`, `0x1F1550`, `0x1F15E0` do not exist after re-analysis, so any E9309-style claim
   that uses that copy needs a fresh check before it cites addresses.
3. Confirm F02 (which `cpapp-b.bin` each record used) once the copy's role is fixed.
