# E9853 - Original recorder-control and storage diagnostics

2026-12-11. The original ILCE-6400 v2.00 `libmpr.so` emits eleven previously LOCATED tags through original recorder reports, storage commands and state setters. Both replay orders reproduce 41 exact cases, including wrapped output, original disabled output and alternate selectors.

The updater `libmpr.so` input is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The E2749 linked set at `0x02000000` is `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71`. The original diagnostic constructors and two-ring boundary from E9802 furnish the replay environment. Each run compares the entire destination ring, wrap positions and untouched second ring, and fails on an unsupported operation or unexpected stop. The scoped replays execute original code without substituted calls and use only declared guest memory. [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md).

| Tag | Exact original path and result |
| --- | --- |
| `ThreadInfo` | `0x8e895c..0x8e896e` loads `0x8e8964`, reaches original `0x8e862c` and emits the same 36-byte heading at ordinary and wrapped cursors. The later thread enumeration is outside this scope. |
| `MCMD` | Original returning `0x61b7ac` selects its missing-instance diagnostic at `0x61b7b6`, uses the original `0x61b668` output gate and returns 1. Enabled output is 47 bytes. The original disabled gate preserves the same returned value and writes zero bytes. |
| `RECBUF` | Owners `0x5dfbc0`, `0x5e2c54` and `0x5e4814` copy their original 14-byte tagged headings from `0x5dfbce`, `0x5e2c62` and `0x5e4822`, then call `0x5dc274` for heading and suffix. Exact output is 69 bytes for HD, MP4 and WAV at both cursors. The caller record and guards remain untouched before subsequent media queries. |
| `writeSize`, `writeChar` | The original write handler compares its second `argv` value using `0x350c3e`. The usage option reaches the shared source at `0x4a27c8` and produces 26 bytes through `0x49e468` and the trailing-line writer. A different token reaches original numeric argument handling and writes zero tagged bytes. Both cases preserve the caller argument vector. |
| `MDV` | Original `0x70b9dc` uses source `0x70b9ea` and chooses original true or false text from the caller's full input word. The original byte store at `0x70ba10` writes its low byte to receiver `+0x2dc`. The noncanonical `0x102` case selects true while storing `2`. All three values preserve every other receiver byte and its guards. |
| `INVALID` | `0x789ecc..0x789ede` executes the original conditional literal load and `0x7870bc` writer. Values `0x211` and `0xffffffff` produce the exact nine-byte tag. `0x200` selects an original alternate five-byte output. |
| `Func` | Both original function reports `0x6ce000` and `0x6ce038` return, selecting their original tagged sources at `0x6ce00c` and `0x6ce042`. The original TBB prefix selector and default, supplied label, fixed-width hexadecimal output and disabled-context controls agree with the byte oracle. |
| `330Dmac` | Original `0x710550..0x71056c` reads its two original diagnostic sources at `0x710558` and `0x710560` and emits 48 bytes through `0x710528`. With the original context disabled it emits zero. The later DMA statistics reads are outside the scoped replay. |
| `Src`, `Dst` | Original `0x5ea130..0x5ea138` and `0x5ea162..0x5ea16a` select their original tagged headings at `0x5ea132` and `0x5ea164`. Both use `0x5e8b9a` and the original indexed logger context. Both original headings emit 25 bytes with the decoded TBB-selected prefix, or zero with the context disabled. |

These contracts cover original diagnostic source selection, formatting and bounded side effects. Subsequent media operations, recorder-buffer queries, DMA status collection and the thread enumerator retain their earlier scope. The eleven M9R tags reach SPEC_READY, with no function or ABI grade change from these diagnostics.

```sh
python -m tools.research.libmpr_record_control_diagnostics verify
python -m tools.research.libmpr_record_control_diagnostics verify --reverse
```

The [pinned diagnostic ledger](../libmpr-map/record-control-diagnostic-contracts.jsonl) is SHA-256 `abb6f0377c44a8c8601ff319cf94df3bded3c320c4f60e3241cc943bd2865e4c`. It contains exact scopes, widths and hashes without firmware string bodies. The experiments used no physical device or filesystem I/O.
