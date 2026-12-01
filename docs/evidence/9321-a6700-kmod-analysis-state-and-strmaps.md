# E9321 - A6700 kernel modules: analysis state learned, strmaps built for all 120 `.ko`, manifest regenerated

Date: 2026-12-01. Scope: the 120 kernel modules (`*.ko`, AArch64 ELF relocatable) at the root of the shared
Ghidra project `a6700-headless` (port 8089). Tools: `tools/research/a6700_string_index.py` (`build`, unchanged),
`tools/research/a6700_ghidra_manifest.py` (unchanged), a bounded Ghidra inline script (read-only survey) and a
local driver script in the session scratchpad (not in the repository). Tests: none run. The change is evidence and
artifacts only; no code was changed.

Labels: **[O]** observed (a server reply, a file header, a count); **[I]** inference from [O]; **[A]** assumption or
chosen value; **[U]** unknown.

Builds on [E9319](9319-a6700-ghidra-strmap-index.md), which introduced the meta-keyed manifest and the build-time
analysis state this record relies on.

## Summary

- **The 120 kmods were already analysed; the `unknown` state was a manifest artifact, not missing analysis.** A
  read-only survey (open each closed `.ko`, read its `Analyzed` program option and function count, release it, no
  save, no analysis) found all 120 with the `Analyzed` option set, no open errors, and no unsaved changes [O].
  The earlier manifest reported them as `unknown` because each had only a legacy `kmod__<name>.ko.sqlite` strmap
  with no meta, and a closed program has no live count [O].
- **Analysis was not run.** No `reanalyze`, `startAnalysis` or `save_program` call was made. Nothing needed it [O].
- **120 new strmaps were written** as `artifacts/a6700-boot/analysis/strmap/ghidra__a6700-headless__<name>.ko.sqlite`
  (new names; the legacy `kmod__*` files were not touched). Each carries the program's meta and its build-time
  analysis state [O].
- **The manifest is regenerated** (`artifacts/a6700-boot/analysis/ghidra-manifest/20261201T155339Z.json`). The 120 kmod
  rows are now `analysed` 119 and `raw` 1 (`compass.ko`, 0 functions). The total `unknown` count fell from 143 to
  23, all of which are non-kmod programs (see Limits) [O].
- **Failed modules: none on the final state.** One row failed during the driver run and was resolved; see below.

## Identities and commands

| Item | Value |
| --- | --- |
| Server | 8089, project `a6700-headless`, PID 23209, Ghidra 7.1.0 (MCP bridge), `/Users/simon/ghidra-projects/a6700-headless.gpr` |
| Analysis flag read | `Program.PROGRAM_INFO` option `Program.ANALYZED_OPTION_NAME` (value `true` on `/r8152.ko`, which the MCP `analysis_status` also reports as analysed) [O] |
| Strmap builder | `tools/research/a6700_string_index.py`, `TOOL_VERSION = a6700_string_index/1` |
| Manifest | `tools/research/a6700_ghidra_manifest.py`, `TOOL_VERSION = a6700_ghidra_manifest/1` |

Commands (from the repository root):

```
python -m tools.research.a6700_string_index build --port 8089 --program /<name>.ko --open      # x120 via driver
python -m tools.research.a6700_ghidra_manifest                                                   # -> 20261201T155339Z.json
```

Survey: one Ghidra inline script (`KmodSurvey`) run with `program=/r8152.ko`. It iterated the project root, opened
each `.ko` with `getDomainObject(consumer, okToUpgrade=false, okToRecover=false)`, read the `Analyzed` option and
`getFunctionCount()`, recorded `isChanged()`, and released each object. Output: `scratchpad/kmod-survey.jsonl` (120 rows).
Opening programs with `okToUpgrade=false` did not fail for any module, so no upgrade was triggered [O].

Driver: a Python loop over the 120 modules, one `build --open` subprocess each, batches of 10, progress checkpointed
after every module to `scratchpad/kmod-progress.json`. The builder opens a closed program with `auto_analyze=false`,
reads it, then closes it with `save=false` when it has no unsaved changes [O].

## Per-module outcome (120 kmods)

| Outcome | Count | Detail |
| --- | --- | --- |
| `analysed` (build state, function count > 0) | 119 | function counts from 1 (`crc-ccitt.ko`) to 1614 (`bcmdhd.ko`) |
| `raw` (build state, function count 0) | 1 | `compass.ko`: 0 functions, see below |
| failed | 0 | none in the final state |

Totals over the 120 strmaps: 21,677 functions, 30,770 defined strings, 27,365 refs. Largest: `bcmdhd.ko` 1614,
`mmc_drv.ko` 1240, `upm.ko` 806 functions. Build time: 37.2 s summed over all builds, 1.6 s maximum per module [O].

**`compass.ko` is `raw` by the builder's rule, and empty by its ELF.** Its Ghidra state is `Analyzed` with 0 functions.
Its section headers (parsed with a Python ELF reader from `artifacts/a6700-boot/analysis/usr_full/kmod/compass.ko`,
2256 bytes, `e_machine 0xb7`) show `.text` with size 0, `.data` size 0 and no `.bss`, with only `.modinfo` and
`.gnu.linkonce.this_module` as content [O]. So 0 functions is the correct result. The label `raw` is the builder's
name for "0 functions" (`_analysis_state`), not a claim that analysis is incomplete [I].

**Failure recorded and resolved: `crc-ccitt.ko`.** My first manual build wrote its strmap (receipt: `analysed`, 1 function,
27 strings, 4 refs, `opened_by_tool: true`). The driver's re-run then refused to overwrite it (`refusing to overwrite
existing strmap`), so the driver recorded `strmap_failed`. I set that row to `strmap_built` in `scratchpad/kmod-progress.json`
with the values from the first receipt. The file itself is the tool's own output [O]. The overwrite guard worked as
designed; the driver did not skip already-built rows, which was the actual error.

## Observed state of the shared project during the work

- **[O] The MCP bridge changed instance mid-run.** Another session connected the bridge to `a6700-cp` (8091), so later
  MCP calls reported `Program not found: /r8152.ko`. The bridge was reconnected to `a6700-headless` with
  `connect_instance`. The HTTP builder and manifest are unaffected because they address port 8089 directly.
- **[O] Shared programs were not touched.** `/cp/cpapp-b.bin` and `/e9309-thumb/cpapp-b.bin` remain open on 8089, were
  not saved, closed, analysed or read by this work. `save_all_programs` was not called.
- **[O] Programs this work opened were closed without a save.** `/r8152.ko` and `/compass.ko` (opened by me through
  `open_program`) and `/crc-ccitt.ko` (left open by the first build because the tool's close guard saw no analysis of
  its own) were checked with `get_change_token`, which reported `unsaved_changes: false` for each. They were closed with
  `save=false`. The 117 other builds were closed by the builder's own `finally` path (`save=false`) [O].
- **[O] No `.ko` program was saved.** No save call was made, and the survey reported `changed: false` for all 120.

## Observations, inferences and limits

- **[O] Closed-program analysis state is recorded only at build time.** The manifest never opens a program, so a closed
  program with no meta strmap is `unknown` (the state before this record). After this record every kmod has a meta strmap.
- **[I] The `Analyzed` flag is the state the tool trusts.** I did not compare it with a fresh analysis. A reanalysis could
  change function counts or names; that was not done, so the counts are the existing saved analysis, not re-derived ones [U].
- **[O] Strings and refs are Ghidra's model** (defined strings and reference lists), not a raw byte scan, as in E9319.
- **[I] Zero refs is not proof of no refs (H24),** as E9319 states; this affects the refs column only.
- **Out of scope, still `unknown` (23 manifest rows):** 22 non-kmod programs on 8089: 20 at the root (`/vmlinux.bin`,
  `/libInfraBluetooth.so`, `/libIMDB.so`, `/libupdaterufp.so`, `/ulogio.elf`, `/libObj.so`, `/libupdatermedia.so`,
  `/libupdatertalk.so`, `/libosal_uipc.so`, `/im.elf`, `/AdjChkConfig.so`, `/libInfraBluetoothLowEnergy.so`,
  `/libSTMcmdexecute.so`, `/appFw.so`, `/libgpe.so`, `/bootin.elf`, `/libInfraLensCommunicator.so`, `/libInfraGetVersion.so`,
  `/sen.elf`, `/libmpr.so`) plus `/e9301-cortex/cpapp-b.bin` and `/e9308-thumb/cpapp-b.bin`; and `/cpapp-b.bin` on 8091
  (`a6700-cp`). The `/cp/cpapp-b.bin` and `/e9309-thumb/cpapp-b.bin` rows are analysed. The task scope was the kmods only.

## Next boundary

- The 23 rows above are the remaining `unknown` rows. They need the same survey and build; they were not processed here
  because the scope was the `.ko` set. Several (`im.elf`, `appFw.so`, `sen.elf`, `bootin.elf`) are also the subject of other
  workstreams, so their current owner needs checking before any open or build.
- Reanalysis of any kmod, if wanted, is a separate step with its own record and per-program save.
