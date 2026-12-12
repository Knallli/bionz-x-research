# E9806 - Original libmpr.so data relocations and late lazy dependencies

2026-12-11. The original ILCE-6400 2.00 dynamic loader completes all 167,961 entries of the updater `libmpr.so` `DT_REL` table. Four additional lazy bindings add their original loader dependencies and return the expected addresses. The experiments use independent guest state and the E2752 lookup order.

## Input identities and entry conditions

| Input | Identity |
| --- | --- |
| Updater `libmpr.so` | 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`; replay base `0x40000000` |
| Original `ld-2.11.2.so` | SHA-256 `7c215cee6c4175079d69cb1433c6be90189e793f6e44f068ed6ac97621dd7a2c`; replay base `0x20000000` |
| E2752 lookup scope | Ledger SHA-256 `8b935b779ffe63675f507888a5395c18b624b87dd5082170257fd207f6237e7b` |
| E9803 original-code loader setup | Ledger SHA-256 `9188d89127f2c83be95e47d39f243ad18124d85f8fe6aaee6edaa4dd9f5005cb`; 45-file manifest SHA-256 `49580858b322e4afd686f97afbc593c3898a976d76908f4dc3e04cf9f6974d28` |
| Tools | Python 3.15.2, Unicorn 2.1.4, Cortex-A9 CPU model |

Both experiments reuse the original E9803 loader startup, thread-pointer data and Linux helper template. The data experiment supplies the original ELF32 program headers and the full `DT_REL` span `0x48718..0x1907e0`, `DT_RELSZ=0x1480c8` and `DT_RELCOUNT=166652`. The loader reads its constructed `link_map` pointers to those metadata at `+0x64`, `+0x68` and `+0xbc`. The PLT phase is separate, so this fixture omits `DT_JMPREL` from its data-phase map. The original text relocation flag and 4 KiB guest page size select the original text permission path.

## Observed original execution

| Stage | Observation |
| --- | --- |
| Data table | The original loader enters `_dl_relocate_object` at ELF VA `0x8628`, processes the exact original table and returns in 1,138,256 instructions. Every destination is written once. The oracle checks all 166,652 `R_ARM_RELATIVE` values as load base plus original addend, all 1,305 `R_ARM_ABS32` values as resolved address plus addend, and all four `R_ARM_GLOB_DAT` values as the resolved address. The latter two stores occur at `0x8c88` and `0x8850` respectively. |
| Guest text protections | The stock `DT_TEXTREL` path at `0x97a6` requests `mprotect` for exactly the guest interval `0x40000000..0x40c00000`. The original ARM SVC at `0x10f38` opens it read-write and later restores read-execute. The harness applies those two transitions to the mapped Unicorn guest pages. Neither host memory nor a host syscall is exposed to the guest. |
| Provider differences | In data-class lookup, the original relocation for `free` stores `im.elf` address `0x8f78` at ELF VA `0x510c1c`. Both `free` and `malloc` bind to `im.elf` for their data relocations, while their lazy slots use libc as verified by E9803. The two missing weak `R_ARM_GLOB_DAT` definitions yield zero. |
| Late lazy dependencies | A constructed, doubly linked namespace lists the 45 pinned ELF objects in E2752 order with distinct serials. The four E9803 deferred slots 47, 106, 230 and 336 execute the original `_dl_fixup` and complete the original dependency insertion before the validated GOT store at `0xa7ae`. Both original kernel helpers reached by this path execute from the verified E0016 page. The loader's actual allocation and insertion run without syscalls or synthesized returns. |

Each late slot returns the exact provider symbol to its caller, preserves SP and callee-saved registers, and independently grows the original dependency list from zero to one. In a separate warm sequence, the three `libmprctrl.so` bindings share one dependency entry. The final `libutil_date.so` binding increases the count to two. The observed sequence is `0→1, 1→1, 1→1, 1→2`. This verifies the add-dependency branch with the original 45-object namespace fixture. Later process unload behavior remains open.

The upstream source supplies the loader algorithm and relocation-type leads, and the original updater code supplies the execution receipts. [Pinned glibc relocation source](https://github.com/bminor/glibc/blob/f2020c64596a90ca8d7d93afa1b8ad155d716f0e/elf/dl-reloc.c) [Pinned glibc lookup source](https://github.com/bminor/glibc/blob/f2020c64596a90ca8d7d93afa1b8ad155d716f0e/elf/dl-lookup.c)

## Grade delta and remaining boundary

The external data table spans 19 distinct imports. E9803 already proves the lazy part of six mixed rows. The newly verified data stage completes those six and 12 data-only rows. The four late-slot contracts raise four more rows, for **22** new `SPEC_READY` imports. The mixed weak `__gmon_start__` row retains its grade because the separate weak lazy path remains open. Three undefined symbols without entries in either relocation table also retain their prior grades.

Maturity across the 586 imports reaches 99.49% with 582 `SPEC_READY` and four `LOCATED`. The overall weighted dashboard reaches 72.70% after E9804, E9805 and E9806.

## Reproduce

```bash
python -m tools.research.knowledge_map query E9803
python -m tools.research.libmpr_dynamic_relocations build --out artifacts/analysis/libmpr-goal80/data-final-forward.jsonl
python -m tools.research.libmpr_dynamic_relocations build --reverse --out artifacts/analysis/libmpr-goal80/data-final-reverse.jsonl
cmp artifacts/analysis/libmpr-goal80/data-final-forward.jsonl artifacts/analysis/libmpr-goal80/data-final-reverse.jsonl
python -m tools.research.libmpr_dynamic_relocations verify
python -m tools.research.libmpr_dynamic_relocations apply
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

Fresh forward and reverse runs reproduce the same [numeric relocation ledger](../libmpr-map/dynamic-relocation-contracts.jsonl), SHA-256 `e3296d8ba755d35d1bb85dc2d480ab77d900e8232aff18e8ba57ea602fa09116`. Applying it again moves zero rows.
