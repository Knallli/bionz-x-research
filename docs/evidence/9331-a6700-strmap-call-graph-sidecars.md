# E9331 - A6700 strmap call graph: `callers` / `callees` over side-car call tables

Date: 2026-12-01. Scope: a call graph for the two Ghidra strmaps that answer sender questions
(`/appFw.so` in `a6700-appfw-full`, `/cp/cpapp-b.bin` in `a6700-headless`), a query subcommand pair in
`tools.research.a6700_strmap`, offline tests, and the workflow in docs/A6700_SESSION_SETUP.md section 2.10.
No camera, USB, SD, `/dev/mem`, service mode or QEMU run. Ghidra was used only through read-only GETs
(`get_xrefs_to`, `disassemble_function`); no program was opened, closed, saved, renamed or analysed. No
existing strmap file was written; the side-cars are new gitignored files next to them.

Labels: **[O]** observed (tool output or test run); **[I]** inference; **[A]** assumption; **[U]** unknown.

## 1. Inputs and identities

| Input | Identity | Source |
| --- | --- | --- |
| `usr_full/lib/appFw.so` (ELF AArch64, ET_DYN, 89,027,992 bytes) | SHA-256 `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3`, equal to the strmap `executable_sha256` [O] | `ghidra__a6700-appfw-full__appFw.so.sqlite`, Ghidra base `0x00100000` |
| `cp-fw/cpapp-b.bin` (raw blob, 17,892,024 bytes) | SHA-256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`, equal to the strmap [O] | `ghidra__a6700-headless__cp__cpapp-b.bin.sqlite`, language `ARM:LE:32:v7`, base `0x00108000` |
| Ghidra servers | 8090 holds `/appFw.so`; 8089 holds `/cp/cpapp-b.bin` (open on the query and build days; not the `/e9309-thumb/` copy) [O] | `list_open_programs` |
| Tools | `tools/research/a6700_calls.py` (new), `a6700_strmap.py` (callers, callees), `a6700_string_index.py` (summary excludes side-cars), Capstone 5.0.9 in `venv/`, pyelftools | this change |

## 2. Method and what was built

- **appFw (AArch64):** offline. Every executable ELF section (`.plt`, `.text`, `.init`, `.fini`; 32,280,308
  bytes) is decoded with Capstone (linear sweep, `detail` off), at address `vaddr + 0x100000`. `bl` is a call
  edge, unconditional `b` a branch edge, `blr`/`br` indirect sites. The caller is the nearest preceding function
  start in the same section (the strmap keeps starts only). Built at 44.6 s [O]: 8,070,077 instructions, 0
  undecodable steps, 1,139,043 call edges (1,138,788 to function starts), 181,628 branch edges, 27,077 indirect
  sites, 0 unattributed sites. Side-car `ghidra__a6700-appfw-full__appFw.so.calls.sqlite`.
- **CP (ARM image, mixed ARM and Thumb):** the offline sweep is not valid here. The first attempt swept the image
  in one mode (`--arch arm`, 23.1 s, 122,702 calls) and matched Ghidra on 0 of 20 sampled functions (0 agreeing
  sites; Ghidra function starts such as `0x63d916` are 2-byte aligned, so Thumb code is present). That side-car
  was discarded and is not kept [O]. The accepted method is `build-ghidra`: batched read-only `get_xrefs_to` on
  every function start (48,721 starts, 200 per request, 244 requests), token before and after unchanged [O].
  Built at 12.0 s: 211,750 edges (209,951 call, 1,611 branch, 188 data), 27,518 references whose `from_function`
  is None (outside any Ghidra function: entry point or data sites). Side-car `ghidra__a6700-headless__cp__cpapp-b.bin.calls.sqlite`.
- **Sample check (`a6700_calls sample`, seed 1, 200 functions per program).** Ghidra `disassemble_function` bodies
  compared with the side-car, counting Ghidra call sites before the next start only (the side-car's rule). Two
  appFw bodies run to about 1.2 M instructions (Ghidra extends them into data; 460,543 call sites excluded, not
  counted as misses) [O].

| Program | Functions with exact match (all bl edges) | Ghidra call sites to starts missing from side-car | Side-car sites not in Ghidra's body |
| --- | --- | --- | --- |
| appFw (Capstone) | 199 of 200 (exact on starts only: 143) | 0 of 1,354 | 162 |
| CP (Ghidra xrefs) | 183 of 200 (exact on starts only: 177) | 0 of 747 | 39 |

The 162 and 39 side-only sites are attribution differences: the site is in a block that Ghidra's body of
the attributed function does not own (a body boundary Ghidra drew differently). [I] They are not missing
edges. Non-start targets (14 Ghidra calls in CP, 146 in appFw in the sample) are not in the side-car by
design, as documented.

## 3. Query and worked example

`callers` / `callees` with `--depth` (1 to 5, default 1), `--limit` (60), `--compact`, the program identity
label, placement and a runnable `a6700_disasm disasm` line per edge, and the indirect-site count program-wide.
A missing or stale side-car prints `no call graph in this strmap, rebuild or use a6700_disasm xrefs`.

Worked example, `callers FUN_036015a4 --depth 3` and `callers FUN_0360151c --depth 3` in appFw [O]:

- `FUN_036015a4` (the 0x4084 sender) <- `FUN_03599144` (site `0x359916c`, the single caller) <- `FUN_03548814`
  (site `0x3548834`) and `FUN_0358f2e8` (site `0x358f300`) <- `FUN_0358f30c` (site `0x358f454`).
- `FUN_0360151c` (the 0x40fb sender) <- `FUN_03599184` (site `0x35991ac`) <- `FUN_0354d984` (site `0x354d9a0`).

Agreement with the F12 records [O/I]: E9328 states the single caller of `FUN_036015a4` is `FUN_03599144`, and
E9327 records `FUN_03599144` as reached from `FUN_03548814` (agreement). E9328 says the 0x40fb sender's caller is
`FUN_03599184` (agreement). E9327 names `FUN_03548814` as the aelock routine that sends 0x4084; the graph does not
find a direct caller of it. Ghidra `get_xrefs_to` shows its only reference is `DATA` at `0x04f3d770` (and the
same for `FUN_0354d984` at `0x04f3e670`): both are function-pointer table entries, so the chains end at a
dispatch table, not at a call site. The records do not say which table; the next boundary is that table.
**No contradiction:** E9327 names `FUN_03548814` as the sender of 0x4084 and the graph agrees that it calls
`FUN_03599144`; the walk stops at `FUN_03548814` only because its callers are reached through the pointer table
(the limit above), so the graph cannot say what calls the aelock routine. [I]

## 4. Failed receipts and limits

- The first CP sweep (ARM mode, 0 of 20 agreeing) is a failed receipt; the side-car was replaced (`--replace`)
  by the Ghidra method. The first appFw sample reported 436,437 "missing" sites, caused by two huge Ghidra bodies;
  the rule that counts only sites before the next start fixed the comparison (the earlier numbers are not used).
- Limits (also in every side-car `meta.limits` and query output): indirect calls and function pointers are not
  edges; `DATA` references (dispatch tables, vtables, literal pools) are not in the appFw side-car (only CP's
  Ghidra method records `data`); conditional branches are not edges; the Capstone method's caller is the nearest
  preceding start; Ghidra method records only edges whose target is a function start and does not enumerate
  indirect sites. Zero edges is not proof of no call (H24).
- Not done: the A6700 av-cam ELF (not built; no sample check), merging `DATA` references into the appFw side-car
  (about 464 batched `get_xrefs_to` requests, similar to CP), and the ADRP+ADD address-taken edges.

## 5. Repeatability and next boundary

- Repeatable offline for appFw: the same binary and strmap give the same side-car (`build --replace`, 44.6 s on
  this machine). CP needs the Ghidra server, program open on port 8089, and the same program identity; the build
  refuses an identity or token mismatch.
- Tests: `tests/test_a6700_calls.py` (AArch64 fixture with BL, B and BLR; the Ghidra reference-kind map; sidecar
  name; refusal of a wrong SHA, of an overwrite and of a missing arch; strmap unchanged by the build; discover
  ignores side-cars; callers and callees at depth 2; a missing or stale side-car is reported; CLI compact output),
  with `tests/test_a6700_strmap.py` and `tests/test_a6700_string_index.py`: 59 tests, OK [O].
- Next boundary: decide whether `DATA` references are added to the appFw side-car, and identify the pointer table
  at `0x04f3d770` / `0x04f3e670` (which entries, and their indices) before treating the aelock routine's caller
  as known.
