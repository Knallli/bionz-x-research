# E9803 - Original loader lazy binding for ILCE-6400 libmpr.so

2026-12-11. The ILCE-6400 2.00 updater's loader resolves 279 `libmpr.so` lazy imports and terminates with status 127 for 287 absent strong imports in the E2752 lookup scope. The original resolver executes both outcomes from independent guest state. Credit applies to the lazy relocation contract, through the GOT store and return or through the fatal diagnostic and syscall boundary.

## Input identity and scope

| Input | Identity |
| --- | --- |
| Updater `libmpr.so` | 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`; replay base `0x40000000` |
| Original `ld-2.11.2.so` | SHA-256 `7c215cee6c4175079d69cb1433c6be90189e793f6e44f068ed6ac97621dd7a2c`; replay base `0x20000000` |
| E2752 relocation and provider ledger | SHA-256 `8b935b779ffe63675f507888a5395c18b624b87dd5082170257fd207f6237e7b` |
| Guest Linux helper | E0016 kernel `nflasha3_unpacked/vmlinux.bin`, SHA-256 `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707`; original barrier entry `0xffff0fa0` |
| Process search scope | Startup list of 14 objects followed by the `libObj.so` list of 42, including 11 repeated objects. The receipt header pins all 45 distinct mapped ELF files by relative path, byte count and SHA-256. |
| Toolchain | Python 3.15.2, Unicorn 2.1.4, Cortex-A9 CPU model |
| Prior tracked grades | `6f2a5518c`, after E9802 |

E2752 reconstructs the startup objects and the `libObj.so` scope based on the `im.elf` call at `0xb21c`. E9803 maps the pinned ELF `PT_LOAD` segments, applies the loader's own relocations, and constructs the minimum guest metadata for that scope. Relevant 32-bit `link_map` fields are `l_versions` at `+0x170`, `l_versyms` at `+0x1a4`, `l_scope` at `+0x1cc` and `l_initfini` at `+0x1f0`. The latter admits the `libmpr.so` dependency closure. Version records contain the name pointer, ELF hash, hidden flag and filename pointer in four consecutive words. The loader's original `_dl_setup_hash` at ELF VA `0x809c` initializes the hash tables from the mapped dynamic entries.

The fixture initializes the ARM thread pointer and maps the E0016 kernel helper page. Original loader startup instructions at `0x1660..0x16a8` and the original NPTL initializer at `0x4082..0x40ba` prepare the error callback with original libc TLS data. The callback slot is first written by the loader at `0x16a0` and later by NPTL at `0x40b0` to the Thumb entry of libc's `__libc_dl_error_tsd` at `0xc89dc`. Every slot starts with the relocated word `0x401919c4` from the ELF. Before each case the harness restores the post-initialization ARM context and the pre-write content of every page written by the previous case. The bounded entry at original `_dl_fixup` receives the guest requester map and `8 * slot` byte offset into `.rel.plt`. It allows 50,000 instructions per case. The `R_ARM_JUMP_SLOT` records start at ELF VA `0x1907e0` and GOT words start at `0xc0875c` with stride four.

Upstream glibc's `dl-runtime.c`, `dl-lookup.c`, `dl-error.c`, `rtld.c` and `include/link.h` provided leads for the data layout and error route. The observed execution addresses and results come from the pinned updater binaries. [glibc 2.11.2 source, commit `f2020c64596a90ca8d7d93afa1b8ad155d716f0e`](https://github.com/bminor/glibc/tree/f2020c64596a90ca8d7d93afa1b8ad155d716f0e)

## Observed original-code behavior

| Stage | Observation |
| --- | --- |
| Lookup | The loader runs `_dl_fixup` at `0xa6f4`, reads the ARM thread pointer at `0xa758`, and calls `_dl_lookup_symbol_x` at `0x7534`. Entry registers and the version requirement agree with the ELF relocation in every admitted case. |
| 279 bindings | The provider map and exact ELF symbol are returned to `0xa784`. Original instruction `0xa7ae` performs a single four-byte GOT write of provider load base plus `st_value`, including the Thumb bit. The same address returns in `r0`; SP and AAPCS callee-saved registers are restored. For slot 1, the loader stores and returns `0x6062d3a5` from `libstdc++.so.6`. |
| 287 strong missing imports | The original loader calls `_dl_signal_cerror` at `0xae30` from `0x7e46`, emits exactly the checked diagnostic bytes, preserves the lazy GOT word and requests `exit_group(127)`. The host consumes the guest `writev` iovec in a bounded in-memory stderr sink and returns the byte count consumed. Both ARM EABI calls use the original `svc` at ELF VA `0x10b14`, reported at post-SVC `0x10b16`. Execution ends on `exit_group`. The E2752 same-image provider census has no definition for any of the 287 names. |
| Linux helper | 88 cases execute the original barrier at `0xffff0fa0` once. The remaining 478 complete without a kernel helper. |

All 566 receipts match in fresh forward and reverse runs, including the instruction counts, destination words and output digests. Execution took 934 to 8,277 instructions per admitted case. The harness executes the real hash, version comparison, TLS, diagnostic and caller return paths with zero substituted callee responses. The only serviced syscall is the bounded guest `writev`.

Two controls exercise the original resolver with one metadata change at a time.

- Slot 4 (`pclose`) binds the original `GLIBC_2.4` definition. A `GLIBC_2.11` request for the same symbol and libc produces the versioned missing-symbol diagnostic through `_dl_signal_cerror` from `0x776c`, leaves the GOT unchanged and requests `exit_group(127)`. Restoring the original version reproduces the baseline receipt.
- Slot 317 (`lseek`) binds from `libpthread.so.0` in the E2752 order. Swapping the two startup entries for `libpthread.so.0` and `libc.so.6` selects the different libc definition. Restoring the original order reproduces the baseline receipt.

## Coverage limits and grade delta

The replay starts at the lazy fixup entry in a constructed process state. Application reachability, the loaded provider routines, actual process state after other `RTLD_GLOBAL` loads, and data relocations remain separate contracts. Four late-provider cases (slots 47, 106, 230 and 336) entered original dependency bookkeeping and exceeded the 50,000-instruction bound. Slot 148 is weak undefined and remains open after a memory fault in the direct-entry fixture. The raw receipts for those exploratory runs stay in `artifacts/analysis/libmpr-goal70/provider-binding-probe-gaps.json`. Six of the 566 successful replays also have a `.rel.dyn` relocation, so their combined import rows retain their prior grades.

The replay covers the full lazy-binding role of 560 tracked imports. Of these, 273 return a bound address and 287 take the verified fatal path. A total of 538 `DECOMPILED` and 22 `LOCATED` rows reach `SPEC_READY`; the remaining 26 imports are 3 `DECOMPILED` and 23 `LOCATED`. The same 586-import denominator now scores 96.85%. Weighted maturity rises from 63.52% to 71.43%.

## Reproduce

```bash
python -m tools.research.knowledge_map query libmpr.import-providers
python -m tools.research.libmpr_binding_contracts build --out artifacts/analysis/libmpr-goal70/binding-forward.jsonl
python -m tools.research.libmpr_binding_contracts build --reverse --out artifacts/analysis/libmpr-goal70/binding-reverse.jsonl
cmp artifacts/analysis/libmpr-goal70/binding-forward.jsonl artifacts/analysis/libmpr-goal70/binding-reverse.jsonl
python -m tools.research.libmpr_binding_contracts verify
python -m tools.research.libmpr_binding_contracts apply
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

The [address and hash receipt ledger](../libmpr-map/lazy-binding-contracts.jsonl) is pinned at SHA-256 `9188d89127f2c83be95e47d39f243ad18124d85f8fe6aaee6edaa4dd9f5005cb`. A second application moves zero rows.
