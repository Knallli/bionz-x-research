# E9811 - Original loader and DT_INIT handling of the weak profiling hook

2026-12-11. In the pinned ILCE-6400 v2.00 `im.elf` process scope, the actual updater loader writes zero to the unresolved weak `__gmon_start__` slot. The original `libmpr.so` initializer observes the zero value and returns on its original path. This completes the import's weak-absence contract in the pinned stock lookup scope.

## Inputs and observed path

The updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The loader, executable and provider files use the exact E9806 checked manifest and E2752 lookup order. The loader executes the full original 167,961-entry `DT_REL` pass under Unicorn 2.1.4. The wild-card and versioned provider checks find no match for weak dynsym index 159. The actual `R_ARM_GLOB_DAT` write at ELF VA `0xc09048` is zero. The lookup scope is installed as the E9806 fixture.

The raw Thumb branch and relocated-data scans find one `b.w` source at `0x19356a` and the `0xc09048` data slot. The audit finds zero other aligned branch encodings or loadable aligned words targeting the associated PLT slots. With the actual loader output, `DT_INIT` at Thumb VA `0x1919b9` calls the original gate at `0x193560`. The zero check at `0x193568` skips the tail to the weak import, executes `0x19356e` and returns through `0x1919be` and `0x1919c0`.

A separate control writes a nonzero counterfactual input to the data slot and confirms the original `b.w` reaches the Thumb veneer at `0x1920f4`. The control stops at veneer entry. Restoring the loader result reproduces the full original return path. These replays synthesize no guest function response and use no proprietary binary material in the committed verification. A scope with a real profiling provider remains outside this proof. The three undefined names still graded `LOCATED` have no confirmed relocation use.

## Reproduce

```sh
python -m tools.research.knowledge_map query __gmon_start__
python -m tools.research.libmpr_dynamic_relocations verify-weak-init
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```
