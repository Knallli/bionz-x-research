# E9319 - A6700 Ghidra strmap index: read-only builds for the missing programs, a meta-keyed manifest, and a decompile-dump address index

Date: 2026-12-01. Tools: `tools/research/a6700_string_index.py` (new), `tools/research/a6700_dump_index.py`
(new), `tools/research/a6700_ghidra_manifest.py` (meta matching and analysis state). Tests:
`tests/test_a6700_string_index.py` (19 offline tests, constructed fakes) and `tests/test_a6700_ghidra_manifest.py`
(27 tests, one expectation extended with the new `match` key). No camera, USB, SD, `/dev/mem`, QEMU guest,
firmware write, save, rename or set call was made. Ghidra was used through its GET endpoints, and through
`open_program` and `close_program` with `save=false` on programs this work opened.

Labels: **[O]** observed (a server reply, a log count, a file hash); **[I]** inference from [O]; **[A]** assumption or
chosen value; **[U]** unknown.

Builds on [E9318](9318-ghidra-headless-import-and-language.md) (the headless import and the language check)
and [E9316](9316-a6700-bk4-idt-cam-observer-free.md) (the observer-free run, whose `/cp/cpapp-b.bin` token is
used below as a no-change check).

## Summary

- **Five strmaps are built, one per requested program.** `/cp/cpapp-b.bin`, `/appFw.so` (the full project on
  8090), `vmlinux-kallsyms.elf` and both `av-cam-a6700*.elf` now have a `ghidra__<project>__<path>.sqlite` in
  `artifacts/a6700-boot/analysis/strmap/`. None existed before. All five were written with the final tool
  version and exited 0 [O].
- **No shared analysis was changed.** Both shared open programs (`/cp/cpapp-b.bin`, `/e9309-thumb/cpapp-b.bin`)
  and `/appFw.so` are read with GETs only. The `/cp` token is `1796058712823:83c207be:577` before and after
  the reads, and it equals the E9309 value [O]. The builder checks the token around the reads and fails closed
  if it moves.
- **Three closed programs were opened and closed by the tool, never saved.** `vmlinux-kallsyms.elf`,
  `av-cam-a6700.elf` and `av-cam-a6700-v2.elf` were opened with `auto_analyze=false`. Each already had its
  functions in the saved project (20863, 12052 and 12892), so no analysis ran (`analysed_by_tool: false`).
  Each was closed with `save=false` after the reads [O].
- **Program identity is now in the meta.** Each file records project, port, program path and name, language,
  image base, the executable path, and the SHA-256 of that executable when it exists on disk. The three
  `cpapp-b.bin` programs (`a6700-headless /cp/...`, `a6700-headless /e9309-thumb/...`, `a6700-cp /cpapp-b.bin`)
  are told apart by `(project, program_path)`, not by name [O].
- **The manifest matches by meta and reports analysis state.** Strmaps with meta match only their own
  program. Legacy files without meta still match by bare name, marked `match: "name"`. Each program row has an
  `analysis` record: a live `function_count` if open, a build-time state if a strmap exists, else `unknown`.
  The 149-program walk gives 143 matched rows and 6 analysed programs (3 open, 3 closed with meta) [O].
- **A decompile-dump address index exists.** 33 `cp-f382/ghidra` dumps are indexed by their address prefix.
  31 of them start at a function of `/cp/cpapp-b.bin`, so that is the program they came from [O][I]. The 128
  `sony-gpl/` files are kernel source, not decompile output, and are counted but not indexed.

## Tool identities and exact commands

| Item | Value |
| --- | --- |
| Builder | `tools/research/a6700_string_index.py`, `TOOL_VERSION = a6700_string_index/1` |
| Dump index | `tools/research/a6700_dump_index.py`, `TOOL_VERSION = a6700_dump_index/1` |
| Manifest | `tools/research/a6700_ghidra_manifest.py`, `TOOL_VERSION = a6700_ghidra_manifest/1` |
| Servers | 8089 `a6700-headless` (147 files), 8090 `a6700-appfw-full` (1), 8091 `a6700-cp` (1) |

Commands (run from the repository root; the output file for each is a new file):

```
python3 -m tools.research.a6700_string_index build --port 8089 --program /cp/cpapp-b.bin
python3 -m tools.research.a6700_string_index build --port 8090 --program /appFw.so
python3 -m tools.research.a6700_string_index build --port 8089 --program /vmlinux-kallsyms.elf --open --analyze
python3 -m tools.research.a6700_string_index build --port 8089 --program /av-cam-a6700.elf --open --analyze
python3 -m tools.research.a6700_string_index build --port 8089 --program /av-cam-a6700-v2.elf --open --analyze
python3 -m tools.research.a6700_string_index summary
python3 -m tools.research.a6700_dump_index build
python3 -m tools.research.a6700_ghidra_manifest            # writes ghidra-manifest/20261201T154333Z.json
python3 -m unittest discover -s tests -p 'test_a6700_string_index.py' -q
python3 -m unittest discover -s tests -p 'test_a6700_ghidra_manifest.py' -q
```

Input identities (SHA-256 of the executable file the server reports, recorded in each strmap's meta) [O]:

| Program | Server | SHA-256 (prefix) | Language, base |
| --- | --- | --- | --- |
| `/cp/cpapp-b.bin` | 8089 | `61b7fe5c0ce227ea` | `ARM:LE:32:v7`, `0x00108000` |
| `/appFw.so` | 8090 | `e65fd595052be5d0` | `AARCH64:LE:64:v8A`, `0x00100000` |
| `/vmlinux-kallsyms.elf` | 8089 | `384631de6753a6da` | `AARCH64:LE:64:v8A`, `0xffffff8008080000` |
| `/av-cam-a6700.elf` | 8089 | `eb735c2736d6348a` | `AARCH64:LE:64:v8A`, `0xffffffc001000000` |
| `/av-cam-a6700-v2.elf` | 8089 | `7934c257b8584219` | `AARCH64:LE:64:v8A`, `0xffffffc001000000` |

## Counts (from the final build logs) [O]

| Program | Strings read / total | Functions read / total | Refs | Duplicate names / ambiguous-name refs | Xref calls | Opened by tool |
| --- | --- | --- | --- | --- | --- | --- |
| `/cp/cpapp-b.bin` | 38427 / 38427 | 48724 / 48724 | 37021 | 355 / 20 | 193 | no |
| `/appFw.so` | 87219 / 87219 | 92627 / 92627 | 188936 | 2139 / 90 | 526 | no |
| `/vmlinux-kallsyms.elf` | 41657 / 41657 (1 duplicate address skipped, 41656 stored) | 20863 / 20863 | 1098 (7 with source `Entry Point`, skipped) | 155 / 0 | 209 | yes, closed `save=false` |
| `/av-cam-a6700.elf` | 12654 / 12654 | 12052 / 12052 | 966 | 265 / 10 | 64 | yes, closed `save=false` |
| `/av-cam-a6700-v2.elf` | 13070 / 13070 | 12892 / 12892 | 26367 (1 duplicate skipped) | 184 / 0 | 66 | yes, closed `save=false` |

Every build had `strings_truncated: false`, no unresolved `from_function` name (`refs_from_function_unresolved: 0`
everywhere), and no non-default-space address (`non_default_space_items_skipped: 0`) [O].

Failed attempts kept as receipts (all before the final tool version, none left in the outputs):
- First `/cp` build: a name shared by two functions was resolved to the first one (355 names). Fixed: an ambiguous
  name gives a NULL `func_start` and is counted.
- First `/vmlinux-kallsyms.elf` build: refused on the `Entry Point` source (EXTERNAL) and on a kernel VA above
  `2**63` that SQLite cannot store as a signed INTEGER. The program was closed `save=false` by the tool's
  `finally` path (its analysis was the saved one, so nothing was lost). Fixed: non-address sources are
  counted, and addresses are stored as `va - 2**64` with `va_encoding` in meta.
- A `post(path=...)` keyword clash in the client: refused before any call reached the server. Fixed by
  renaming the parameter.
- An earlier probe on `/cpapp-b.bin` (8091) by hand: `open_program auto_analyze=false`, reply `function_count
  0`, `unsaved_changes: false`, `list_strings` total 0 (a raw import has no defined strings), then `close_program
  save=false`. That program is not in the outputs.

## Observations, inferences and limits

- **[O] Strings and refs come from Ghidra's model, not a raw byte scan.** `list_strings` lists defined strings,
  and `get_xrefs_to` lists Ghidra's references. Counts are therefore not comparable with the byte-scan
  `string_xref_index` outputs in `strmap/` (for example 38427 defined strings here, where the older tool scanned
  the raw ELF).
- **[O] A raw import has no defined strings.** The 8091 copy of `cpapp-b.bin` opened with 0 functions and 0
  strings. Any build against a raw program would be empty, so such programs need analysis first.
- **[I] Zero references is not proof of no references (H24).** The `refs` table is what Ghidra reports, and
  register-built addresses are invisible to it. The meta carries this note.
- **[O] The `/e9309-thumb/cpapp-b.bin` program on 8089 has `unsaved_changes: true`** (token `1796057735264:a7d7d210:200060`).
  That is someone else's analysis (H22). It was not closed, analysed or changed by this work.
- **[O] Analysis state of the closed programs.** Only programs opened this time were checked: the three
  above, plus `/cpapp-b.bin` (8091, raw). The other 143 manifest rows are `unknown`, because the manifest
  never opens a program and a closed program has no live count. Legacy name-matched rows, such as the 8089
  `/appFw.so` matched to `lib__appFw.so.sqlite`, keep `match: "name"` and are not evidence for that program.
- **[O] Functions carry no end address.** `find_functions` gives starts, names and xref counts only, so
  `functions.end` is NULL. No body range was guessed.
- **[O] Missing from the listed set and not built:** `/libSTMcmdexecute.so` (8089, closed, no strmap),
  `/e9301-cortex/cpapp-b.bin`, `/e9308-thumb/cpapp-b.bin` (closed), `/e9309-thumb/cpapp-b.bin` (open, not built
  here) and `/cpapp-b.bin` (8091, raw). `/e9309-thumb` is open and cheap, but it is not one of the requested
  programs and it has unsaved changes, so it was left alone.
- **[O] Dump index.** 33 dumps; 31 have an address that is a function start in the `/cp` strmap; 2 are `none`
  (recorded as `none`, not matched to another program). The dump index is new and never replaces an existing
  file.
- **[O] Manifest.** Walked 149 programs on 3 servers, all reconciled. Matched strmap rows: 143 (was 139 before
  the meta match). Analysis states: 6 `analysed`, 143 `unknown`.

## Next boundary

1. Analysis of raw programs (8091 `cpapp-b.bin`, and any closed kernel module) needs an explicit go-ahead,
   because `--analyze` on a shared server is bulk work that uses the server's memory.
2. A bounded `--open` pass over the 120 closed kernel modules would give their real analysis state. It opens
   120 programs in the shared headless server and needs a go-ahead.
3. `/e9309-thumb/cpapp-b.bin` strmap: deferred until its unsaved analysis owner is known (H22).
