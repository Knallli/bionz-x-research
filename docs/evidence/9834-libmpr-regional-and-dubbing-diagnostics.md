# E9834 - Original libmpr regional and dubbing diagnostic output

2026-12-11. The original ILCE-6400 2.00 `libmpr.so` emits five previously LOCATED tags through the original dubbing command and post-process writers, two related count commands, and the M2D bad-block diagnostic formatter. Both replay orders reproduce 30 exact ring cases.

## Replay environment

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Linked stock `libc.so.6` | SHA-256 `bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

E9802 supplies the original context and ring initialization, a configured guest ring and the fail-closed kernel-helper boundary. The verifier derives the byte oracle from pinned original literal loads, supplied state and the original format layout. It checks every ring byte, both indices, the untouched secondary ring and the original linkage at each claimed writer. Every run has a 50,000-instruction bound. A fault, limit or wrong stop address fails verification. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md), [E9831](9831-libmpr-supplied-state-media-diagnostics.md).

## Original dubbing command and post-process diagnostics

- Whole original `MprIfMcmd::NewDubbingList` at `0x886b80` returns 1 for the tested invalid argument counts, with the original manager pointer supplied. Counts 0, 13 and 15 select the usage path. The original `0x886f26` heading and `0x886f2e` source use the same relocated context and original writer `0x874968`. The latter literal carries `bDifference` and `vQuality`. Two complete lines occupy 344 bytes, including ordinary and wrapped cases. An absent manager selects original `0x876c50`, emits a distinct 47-byte record and returns 1. Disabling the original contexts suppresses both outputs, with original handoffs and returns preserved. The guarded object and argument memory agree with their initial data. The valid-argument dubbing operation is outside this scope.
- Original owner `0x378330` emits `DubbinbListPostProcess` from two original source sites. The pre-dispatch range `0x37836a..0x37839c` executes all five original writers at `0x37836e`, `0x37837a`, `0x378384`, `0x37838e` and `0x378398`, using the actual nested context at object `+0xc` and supplied live-in numeric values. The outputs are 177 and 179 bytes. The separate post-dispatch range `0x3783ac..0x3783b6` executes the original second source and writer, preserves the supplied result in `r5` and emits 32 bytes. Both ranges have corresponding zero-byte context-disabled controls. The original virtual dispatch between the ranges remains a separate boundary.
- Original count commands `0x62d764` and `0x62da4c` select `DUBCNT` usage at the original relocated literal loads `0x62d772` and `0x62da5a`. Counts 0 and 1 execute their real short-usage branch and writer `0x6384ac`. The resulting 53- and 49-byte records are tested at ordinary and wrapped indices. The range ends at the original call continuation before further argument parsing. Count 2 takes the original skip to that continuation and emits zero bytes. A disabled context also emits zero bytes. With three arguments and a nonmatching option, both whole original functions return 0 after their distinct original 18-byte rejection path. The guarded argument vector and strings stay intact.

## Bad-block diagnostic scope

Original owner `0x347d2c` uses source loads `0x347d92` and `0x347dc2` for `mb_BadBlockEmergence` and calls the original variadic writer `0x33f67c`. The stock PLT at `0x192210` binds the linked libc `vsnprintf` provider at guest `0x11252f9c` in Thumb mode. The hook checks the actual destination, 512-byte capacity, format pointer, supplied variadic word when used and original Thumb return address. At the formatter continuation it checks the exact return length, terminated bytes and untouched neighbors, including the separate gated byte at relative `0xc87cd4`.

| Original range | Positive and negative cases |
| --- | --- |
| `0x347d8e..0x347d9a` or original alternate `0x347db2` | A supplied nonzero prior status follows the original test and prints the block number with `%u`, producing 55 or 56 bytes for 37 or 104. A zero status branches around the source. Clearing the original format gate also produces zero bytes. Execution starts after the preceding operation has provided the status. |
| `0x347db2..0x347dc8` or original alternate `0x347ddc` | Original cached lookup `0x33e300` reads the supplied entry in the original cache twice, at `0x33e338` and `0x33e344`, and stores the result into local byte `+7`. The nonzero cases write exact lookup and tagged diagnostic records of 83 and 84 bytes. A zero cached result emits only its 34-byte lookup record. The original disabled gate still executes the lookup and store. Cache miss resolution, later remediation and physical storage I/O are outside the replay ranges. |

## Residual regional scope

The regional census had 15 residual tags outside M9R before this batch. The pinned E2742 ledger contains zero admitted code or relocated-data witnesses for `Avi`, `CPR`, `DFB`, `IFO`, `M2PS`, `METAMGR`, `MMgrtoMprIf`, `MON`, `MemInfo`, `Mon`, `MprLib` and `SEQ`. `DSCMP4MMGR` has a source in type 5 of the constructor at `0x786a14`, while the exercised original caller sites in E9817 supply types 2 and 6. Those 13 regional grades remain unchanged. [E9817](9817-libmpr-selector-and-copied-usage-contracts.md).

## Verification and grade preview

The replay covers six command cases, eight block diagnostic cases, six post-process cases and ten count cases. The read-only plan advances `bDifference` and `mb_BadBlockEmergence` in M2D and `DUBCNT`, `DubbinbListPostProcess` and `vQuality` in M9R from LOCATED to SPEC_READY. These five tag uses add 0.05636 weighted percentage points with the unchanged 998-tag denominator.

```sh
python -m tools.research.libmpr_regional_diagnostic_contracts verify
python -m tools.research.libmpr_regional_diagnostic_contracts verify --reverse
python -m tools.research.libmpr_regional_diagnostic_contracts plan
```

[The pinned output ledger](../libmpr-map/regional-diagnostic-output-contracts.json) has SHA-256 `84a1a3e5cf278183110a1b334392b936b85da853a49cfd340a7cb2dd62a50673`. It records the fixture values and digest metadata without firmware string bodies. The experiments used only a declared guest namespace. No device I/O occurred.
