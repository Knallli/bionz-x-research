# E9850 original returning export cohort

2026-12-11. The ILCE-6400 v2.00 `libmpr.so` with SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` produced 28 independently checked original contracts for DECOMPILED exports and 28 matching unique function rows. Their own halfwords are pairwise disjoint and disjoint from earlier SPEC_READY export bodies. Every contract covers the complete owned instruction set at both `0x02000000` and `0x06000000`. Forward and reversed traversals reproduced all five receipt sets byte for byte. The full verification runs 7,814 original cases per layout for the grade cohort.

## Verified cohorts

| Group | Export and function pairs | Cases per layout |
| --- | ---: | ---: |
| Immutable AVI mappings, picture quality, aspect, and DPOF default | 6 | 6,209 |
| Original FeaCore record setters | 5 | 156 |
| Original object and still-size state transitions | 7 | 321 |
| Original monitor flag commands | 8 | 456 |
| Original bounded thumbnail commands | 2 | 672 |

The matched grade tally is M1A 2, M1B 15, M2A 1, M2D 1, M2F 1, and M9R 8.

- The AVI error mapping covers all 63 entries in both directions and the separate default cases. The generic and content-aware picture quality routines cover every valid numeric index, exact content-ID equality classes, signed comparison partitions and default boundaries. The codec aspect routine writes one byte and returns one with independent sentinel bytes on each side. The DPOF fallback returns its original status without writing an external output.
- The five FeaCore setters exercise exact state and count gates, native slot status from the original accessor at `0x537bd0`, types `1` and `5`, partial writeback across record sequences, and every range guard of the substream setter. The oracle independently calculates each typed fixture's expected object bytes and native helper trace. The original debug command at `0x884158` establishes both values for the same configuration gate `0xCEF360` used by four setters.
- The object and state family covers the bounded original IndexPlayer copy, two restore-state methods with original local helper calls, three still-size/support configuration operations, and the original table selection and output guards of HddDcf remaining-capacity configuration. The object contracts use declared typed state fixtures; neither a complete media object lifecycle nor storage behavior is inferred from these returning methods.
- The monitor cases reuse the E9812 original monitor bootstrap, pthread callback installation, pinned kernel helpers and original diagnostic ring. The records cover gate on/off, original input string comparisons, case variants, unknown commands, signed argc partitions and protected flag neighbors. Two otherwise distinct monitor flag recordings initially differed because the fixture intentionally guarded the neighboring command's storage and a previous host fixture had left a different value there. Restoring each original input byte between command groups made the complete reversed receipts byte-identical. No firmware diagnostic text is included in the hash-only receipt.
- The thumbnail commands accept the original bounded argument counts 2 through 14. They run the exact original decimal parser at `0x725F3A`, including early non-digit and unsigned wrap cases, write only the declared original array or region ID and reproduce the original diagnostic ring on invalid counts. These command cases verify the bounded configuration and carry no claim about thumbnail decoding or output images.

## Scope boundaries

The three FlashLib lookup exports at `0x34B38C`, `0x34B3B4` and `0x34B3E0` each reproduce 80 cases per layout, including all 38 original record IDs and sentinel/default behavior. Their table is at `0xC1C3F8` in writable `.data`. The four direct original relocations into that table resolve to the three lookups and a fourth original read path at `0x33BA44`, but the complete runtime mutability contract remains open. They are kept as scoped original stock-linked observations and excluded from the 28 grade candidates.

The historic first stop for 1,247 of the 2,299 remaining DECOMPILED export names is the shared OSAL logger allocation. Other frequent stops are 457 indirect calls and 305 system or provider operations. Among 39 short MprIf wrappers whose direct application provider already had a historic SPEC_READY export grade, dynamic dependencies include 37 indirect calls and 209 PLT edges. Many of those historic provider grades are E0875 forwarding classifications. They do not prove the called application behavior under E0886. The deterministic-body search produced 15 fully closed leaf rows and 26 promising local graphs. Extending an initializer or logger alone does not establish a general promotion for these larger families.

## Local reproduction

Use the pinned original ELF and linked set at both layouts with Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4. The verifier derives the exact export ownership and local CFG from the original indexed ELF and checks the current shard state. Run from the repository root with its Python environment active. Use `--tree` and `--db` for a separate provisioned input tree and image-matched index.

```sh
python -m tools.research.libmpr_returning_exports verify
python -m tools.research.libmpr_returning_exports verify --reverse
```

[The compact receipt](../libmpr-map/returning-export-contracts.jsonl) has SHA-256 `ca667735b7d6cdb8652fa680e243c82547ecd320eb44df91e82b6068e4746228`. It contains exact address, symbol, size, shard membership, reachable original-code digest, and both layouts' case receipt hashes.
