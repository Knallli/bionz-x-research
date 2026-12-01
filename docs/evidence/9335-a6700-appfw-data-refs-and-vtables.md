# E9335 - A6700 appFw call graph: data references from relocations, and the two pointer-table callers

Date: 2026-12-01. Scope: `a6700_calls` side-car gains dynamic-relocation data references and recovered vtables;
`a6700_strmap callers` shows them; the two routines E9327 could not place (FUN_03548814, FUN_0354d984) are traced
through their pointer tables. No camera, USB, SD, `/dev/mem`, service mode or QEMU run. Ghidra was used only
through read-only GETs (`get_xrefs_to`, `list_open_programs`); no program was opened, saved, renamed or analysed.

Labels: **[O]** observed (tool output, test run); **[I]** inference; **[A]** assumption; **[U]** unknown.

## 1. Inputs and identities

| Input | Identity |
| --- | --- |
| `artifacts/firmware/a6700-2.00/rootfs15/lib/appFw.so` (ELF64 AArch64 ET_DYN) | SHA-256 `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3`, equal to the strmap [O] |
| strmap `artifacts/a6700-boot/analysis/strmap/ghidra__a6700-appfw-full__appFw.so.sqlite` | unchanged; side-car `...calls.sqlite` rebuilt (`build --replace`, 31 s) [O] |
| Ghidra `a6700-appfw-full` `/appFw.so` on 8090 | read-only GETs only [O] |

Address spaces [O, `a6700_address_map convert`]: Ghidra = ELF VA + 0x100000 for both `.text` and `.data.rel.ro`.
The two DATA refs are at Ghidra `0x04f3d770` and `0x04f3e670` = ELF VA `0x04e3d770` / `0x04e3e670` = file offset
`0x04e2d770` / `0x04e2e670`, inside `.data.rel.ro` (VA `0x449a430`..`0x4e463f0`), not in `.data` as first assumed.

## 2. Method

- `scan_relocs` (new, offline): every `.rela.dyn` entry (1,019,710): `R_AARCH64_RELATIVE` 1,006,507 (target = addend
  + bias), `R_AARCH64_ABS64` 13,166 (all to undefined `.dynsym` symbols, 0 defined), 37 other. `.dynsym` has 881
  symbols. No `.symtab` (stripped). The pass reads the relocation bytes, the section table and typeinfo name strings;
  it decodes no instruction. About 1 s.
- Edges: a RELATIVE target that is a function start becomes `calls` row kind `data-ref` (slot to function, caller
  NULL): **42,379 data-ref edges**. Tables: `relocs` (1,019,710 - 37 rows), `vtables`: **42,988** address points
  (**119,668** entries) from **7,502** typeinfo structs.
- Vtable rule [I, test-covered]: a slot whose predecessor is a RELATIVE pointer to a typeinfo struct, where the
  typeinfo vptr is an ABS64 to `_ZTVN10__cxxabiv1*` and its name slot points to a printable string; the offset-to-top
  slot before the address point has no relocation; entries run while slots are code pointers or imports, and stop at
  the next typeinfo vptr or a data pointer.
- Build time: 31.0 s total (Capstone sweep 8,070,077 instructions unchanged: 1,139,043 calls, 181,628 branches,
  27,077 indirect sites, 0 undecoded). Call-edge counts are identical to E9331.

## 3. Verification

- **Known refs [O]:** `get_xrefs_to` on Ghidra `0x3548814` and `0x354d984` returns `DATA` from `0x04f3d770` and
  `0x04f3e670`. The offline `data-ref` slots are the same two addresses. Both agree.
- **Sample [O]:** `sample-data --n 100 --seed 1 --extra 0x3548814 --extra 0x354d984` (102 starts, one batched
  read-only GET, 0.8 s): 83 agree (exact slot sets), 19 differ. Of the differences, 11 Ghidra-only slots are code
  addresses in `.text` (0x1b3cf0c, 0x1b42b78, ...) that are not relocations (not in `relocs`): Ghidra's code-side
  references, not pointer tables (outside this graph, as documented). 10 offline-only slots are `.data.rel.ro`
  relocations that Ghidra did not record as xrefs. **[O] Neither difference was found to be a wrong pointer; they
  are source-definition differences.** The sample has few data refs per start (most starts have none), so the
  agreement count is weak evidence; the two known refs are the strong check.
- **Tests [O]:** `tests/test_a6700_calls.py` (19 tests, constructed ELF64 AArch64 fixture with a typeinfo, a vtable
  with an import entry, a pointer run, and dynamic relocations): scan counts, the vtable and its class name, the
  table index and neighbours, the callers output (`via pointer table slot`, `<- this slot`, import name, no disasm
  for a slot), summary counts. `tests/test_a6700_strmap.py` and `tests/test_a6700_string_index.py`: 44 OK.

## 4. The two pointer tables (observation)

| Table (address point, Ghidra) | Class (typeinfo name) | run() (index 2) | Index 0 / 1 | Installs the vptr (Ghidra DATA xref from code) | Direct callers of the run() |
| --- | --- | --- | --- | --- | --- |
| `0x04f3d760` (typeinfo `0x04f3d738`) | `N5model24sequence_set_aelock_modeE` | **FUN_03548814** (the 0x4084 aelock routine) | FUN_03548840, FUN_03548854 (dtors) | FUN_033f0a2c (write at `0x033f0a50`), and FUN_03548840 (write at `0x0354884c`, the dtor) | **none** (only the vtable slot) |
| `0x04f3e660` (typeinfo `0x04f3e638`) | `N5model20sequence_set_awblockE` | **FUN_0354d984** (the 0x40fb routine) | FUN_0354d9ac, FUN_0354d9c0 (dtors) | FUN_033f0f64 (write at `0x033f0f88`), and FUN_0354d9ac (write at `0x0354d9b8`) | **none** |
| `0x04f45a70` (typeinfo pointer slot `0x04f45a68`; struct address not printed) | `N5model23sequence_touch_ae_stateE` | **FUN_0358f30c** (touch-AE state routine) | FUN_0358f45c (ctor-like, vptr at `0x0358f468`), FUN_0358f470 | FUN_0358f45c (`0x0358f468`), FUN_034618f0 (`0x03461914`) | **none** |

- Dtor pattern [I]: Itanium puts the two virtual destructors in slots 0 and 1, so index 2 is the first virtual method.
  That matches `run()` (the task's "virtual run()" for both aelock routines).
- The vptr installer at `0x033f0a50` is FUN_033f0a2c, which has 9 direct callers (`callers FUN_033f0a2c`: e.g.
  FUN_033f0a9c, FUN_033f0c00, FUN_033f0d04, FUN_033f0db8, FUN_033f0ee8). [I] These are likely construction paths of
  derived or sibling sequence objects; not decoded further.
- FUN_034618f0 (installs the touch-AE vptr at `0x03461914`) has 9 direct callers (FUN_034619c8, FUN_03461b2c,
  FUN_03461c30, FUN_03461ce4, FUN_03461e14, ...). [I] It is a factory-like routine for touch-AE state objects.
- The touch-AE ctor-like FUN_0358f45c has no direct caller other than FUN_0358f470 (site `0x358f480`, the dtor chain). [I]
  The object is built by FUN_034618f0 (inlined ctor). [U] Who calls FUN_034618f0 in this boot: not traced here.

## 5. Direct answers to E9327 (M1, M3)

- **Who calls `run()` of the aelock class (FUN_03548814)?** No direct call. Its only caller is the vtable slot
  `0x04f3d770` (data-ref). [O] The scheduler that dispatches through vtable index 2 is an indirect call (`blr`); the
  side-car does not resolve it. [U] which call site dispatches it.
- **Does the w2 judge FUN_03548700 run?** [O] Its only caller is FUN_03548814 (site `0x3548824`). It runs if and only if
  the aelock `run()` runs. So the 0x4084 sequence and the judge are one path.
- **Does the touch-AE chain FUN_0358f30c run in this boot (M1)?** [O] FUN_0358f30c has no direct caller; it is vtable
  index 2 of `sequence_touch_ae_state` (slot `0x04f45a80`). It runs only if an object of that class is constructed
  (FUN_034618f0 or FUN_0358f45c paths) and its `run()` is dispatched. The observed log (E9326) shows no 0x4048 or 0x402e
  send, so this boot did not reach a dispatch of that object. [I] Not proven: the log does not show the dispatch.
- M3 (w2 for 0x4084): unchanged by this record; the judge's inputs are in FUN_03548814's body before the call at
  `0x3548824`, not decoded here.

## 6. Failed receipts and limits

- A first build failed with `NameError` (missing `import struct`) before writing; the old side-car stayed in place
  until the successful `--replace` build. No output of the failed run was kept.
- A first ELF fixture builder was wrong (header placement) and was rewritten; the committed test is the corrected one.
- Limits: ADRP+ADD address computations are not in the side-car (the vptr installers above are found with Ghidra
  `get_xrefs_to`, not the side-car); indirect calls (`blr` through vtables) are not resolved; the vtable entries 3 and
  4 point to `0x02e0fe2c`/`0x02e0fe30`, which are not Ghidra function starts in the strmap (shared by both classes;
  [U] what they are). Zero edges is not proof of no call (H24).

## 7. Repeatability and next boundary

- Repeatable offline: `build --strmap <appFw strmap> --binary <rootfs15 appFw.so> --arch arm64 --replace` (31 s) gives the
  same tables; the sample check needs the appFw Ghidra server on 8090.
- Next boundary for F12: identify the caller chain of FUN_034618f0 (touch-AE factory) and of FUN_033f0a2c (aelock
  ctor); decode the `blr` site that dispatches vtable index 2 (search indirect sites whose preceding `ldr [x, #0x10]`
  loads from an object of these classes). See the F12 handoff in `docs/a6700-cp/F12_STATIC_SEQUENCE.md`.
