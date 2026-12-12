# E9849 - Original ARM compact unwind dispatch

2026-12-11. The ILCE-6400 v2.00 `libmpr.so` unwind tables use compact personalities 0 and 1. Original libc finds the updater's unwind index, original libgcc selects the two exact personality providers, and the original provider routines reconstruct two independent declared stack frames. The specialist import rows advance to SPEC_READY on this compact-runtime contract.

## ELF identity and dependency

The updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Its `.ARM.exidx` starts at ELF VA `0xbb7b94`. The 36,842 index rows comprise 23,211 inline personality-0 entries, 12,274 out-of-line personality-1 entries, 1,356 generic entries and one cannot-unwind entry. The 1,356 generic extab PREL31 values select updater `0x1924c4`. The verifier computes the entire census from the original `.ARM.exidx` and `.ARM.extab` bytes.

The `libmpr.so` undefined dynamic entries `__aeabi_unwind_cpp_pr0` and `__aeabi_unwind_cpp_pr1` have indices 45 and 24, respectively, and no dynamic relocation. The compact personality selectors in the actual unwind tables are the runtime dependency. The ARM Exception Handling ABI specifies the compact personality index and the relocatable object's link-time `R_ARM_NONE` dependency. The original verified runtime resolves these two indices via the separate libgcc GOT. [Arm EHABI32 compact model](https://github.com/ARM-software/abi-aa/blob/main/ehabi32/ehabi32.rst#the-arm-defined-compact-model).

| Stock provider | Verified identity or route |
| --- | --- |
| `libgcc_s.so.1` | SHA-256 `8bd5d5090857668a81b23077a662a7749279ff1c729fb205b9c886d2178a51a9`. Original index selector `0x645c` loads either GOT `0x10464` at original `0x65ae` or GOT `0x10474` at original `0x65a0`. The GOT cells retain the original `R_ARM_GLOB_DAT` bindings to Thumb `0x6c01` and `0x6bfd`. |
| `libc.so.6` | SHA-256 `bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb`. Original `__gnu_Unwind_Find_exidx` `0xc8ab4` calls original `dl_iterate_phdr` `0xc7e64`, using the actual original program headers. |
| `libpthread.so.0` | SHA-256 `938387093567f5721bdeafa5bf68275d3a8705c8c6536745358e229af27fcab8`. Original initialization at `0x40ac` and `0x40b4` installs original loader lock and unlock providers `0x6ba5` and `0x7de9`. Both callbacks execute in the fixture. |
| `ld-linux.so.3` | SHA-256 `7c215cee6c4175079d69cb1433c6be90189e793f6e44f068ed6ac97621dd7a2c`. The declared one-object namespace uses its original `_rtld_global` `0x20048`, `link_map` record layout and an original recursive mutex layout. |

## Original selection and execution

| Original PC selection | Observed provider and outcome |
| --- | --- |
| `0x1935dc`, `0x1935de` | Original inline descriptor at `0xbb7ba8`, word `0x80978408`, selects libgcc personality 0. Declared VRS `r7` supplies the virtual SP. The original routine pops `r7` and LR, advances SP by 8 and copies LR to PC. Return is 8. |
| `0x193578`, `0x19357a` | Original extab descriptor at `0xb86d6c`, words `0x8101b108` and `0x8400b0b0`, selects original personality 1. The original routine pops `r3` and LR, advances SP by 8 and copies LR to PC. Return is 8. |
| `0x194830` | Generic extab descriptor at `0xb86df0` selects updater `0x1924c4`. The lookup returns 0. The generic provider remains outside this run. |
| `0x95dd5c` | Original cannot-unwind entry returns 5 with a zero personality pointer. |
| `0x0` | The original lookup finds no unwind owner and returns 9 with a zero personality pointer. |

The guarded virtual register records and input stacks contain declared fixture values. Original code owns lookup, selection, restoration and status. Executing the restored PC, higher-level exception landing pads, and concurrent loader namespace changes are outside the scoped frame contract. `__timezone` retains its grade because the observed compact route provides no timezone consumer.

## Verification

The experiments used the E2749 linked images, E9826 verified original helper bytes, Python 3.15.2 and Unicorn 2.1.4. The prototype exposed stale emulator Thumb IT latch bits after the stock libc block ending at `0xc8a2c`. Without repair, the original instruction at `0xc8a32` left its destination unchanged and lookup returned 9 for an in-range PC. An uncorrected core-pop run also left the virtual SP unchanged. The final verifier clears only stale ITSTATE at the exact known post-block libc and libgcc boundaries, preserving all other processor state and executing the stock instruction bytes. The ARM flag transitions, original restores and complete expected records agree after these corrections. It uses no substituted call results. Both traversal orders reproduce the same seven lookups and four scoped restorations at target load bases `0x02000000` and `0x06000000`.

```sh
python -m tools.research.knowledge_map query __aeabi_unwind_cpp_pr0
python -m tools.research.libmpr_unwind_dispatch verify
python -m tools.research.libmpr_unwind_dispatch verify --reverse
```

The [pinned unwind ledger](../libmpr-map/unwind-dispatch-contracts.jsonl) is SHA-256 `3a67596714fe0095412c9f1d351f34f905439ef6a5bc5a961751c5adb05b7da9`. These tests use private guest memory and no physical device or filesystem I/O.
