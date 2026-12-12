# E9876 - appFw.so callers of the display commands `vdf_set_panel_out` and `vdf_update_yuv` (static leads [I], tool caveats)

**Date:** 2026-12-12 · **Type:** static lookup with `a6700_strmap`, no run, no camera. Id note: `knowledge_map next-ids` offered E9874 but that id is used by a parallel agent's notes folder, so this record takes E9876 (E9875 is also taken by a parallel notes folder); the Bonobo record is E9873.

Labels: [I] inferred from the strmap call graph (a lead, not a verified contract), [U] unknown. These are leads from a local worker model; two addresses were spot-checked with `a6700_strmap` before citing (`callers FUN_035b81d8` and `func FUN_0334dd84` reproduce the sites and the `set panel out:` strings below).

## Inputs and tools

`python -m tools.research.a6700_strmap` over the Ghidra strmap `a6700-appfw-full:/appFw.so` (Ghidra addresses; the only call-graph sidecars are appFw.so and `cpapp-b.bin`; none for kernel modules). Notes (untracked): `artifacts/a6700-boot/analysis/notes/e9873/notes.md`, `callers-*.txt`, `dsetup-*.txt`, `got-*.txt`, `name-table.txt`. Tool limits as printed: indirect calls are not resolved (27077 indirect sites program-wide), callers are nearest preceding Ghidra function starts, conditional branches are not edges, data-ref edges are only `R_AARCH64_RELATIVE` pointers; zero edges is not proof of no call (H24).

## Observations

- `vdf_set_panel_out` (signature string at `0x41a7da8`, 6 refs): the wrapper `FUN_035b81d8` is called via `FUN_03594384` (site `0x35943ac`) from `FUN_0334dd84` (site `0x334de54`) and `FUN_0351af44` (site `0x351b040`). `FUN_0334dd84` references `'set panel out:sel[%d]'`, `'sequence/sequence_display_setup.cpp'` and `'virtual void model::sequence_display_setup::run()'`: it is `model::sequence_display_setup::run()`, slot 2 of the vtable of `N5model22sequence_display_setupE` (base `0x4f37328`, slot `0x4f37338`) [I]. `FUN_0351af44` is slot 2 of `N5model26sequence_prepare_power_offE` (base `0x4f3bbd0`) [I].
- `vdf_update_yuv` (wrapper `FUN_035bca4c`): called via `FUN_03593dc4` (site `0x3593dec`) from several sequence-class functions (`FUN_03326210`, `FUN_0334e584`, `FUN_0334eb28`, `FUN_0335049c`, `FUN_03353a48`, `FUN_03354700`, `FUN_035124e8`, `FUN_035185d4`); `FUN_03326d64` is slot 2 of `sequence_auto_review`, `FUN_035185d4` slot 4 of `sequence_playback_zoom` [I].
- `vdf_set_osd_layout`: the bare string (`0x445933d`) has no referencing function in the strmap; no `infra_wrapper_bb::detail::vdf_set_osd_layout` signature string exists; siblings (`vdf_set_osd_luminance`, `_alpha`, `_on_off`, `_mute_notify`) are also refs=0. This is not proof that no caller exists (H24) [U]. `vdf_set_yuv_layout` (`0x41a7ed0`, 11 refs) exists; its relation to the OSD layout command is not established.
- Construction: no constructor of `sequence_display_setup` was found by direct xrefs; the vtable address appears only in what look like relocation entries with word `0x403` next to it [I]. The table at Ghidra `0x4a196f8` is a list of 48 `sequence_*` name strings without code pointers.
- Kernel side: no `vdf_` string in the kernel ELF strmaps; the kernel has VDT/OSD flow log strings that are unrelated names.
- knowledge_map queries for the three names return only adjacent offline claims (C70, C9198, C9230, C9477) and F12.

## Failures

`a6700_strmap callers <name>` is refused for the three bare names (exit 2: "no strmap with a call graph has a function ..."); the workable chain is `search` -> `refs` -> `callers <containing function>`.

## Next boundary

A gate on the AP `FUN_0334dd84` (`sequence_display_setup::run()`) and on the CP command receive decides F31-H33 ("AP never sends" versus "CP drops"). These addresses are Ghidra addresses of appFw.so, not runtime addresses.
