# E9837 - Original libmpr metadata and field diagnostics

2026-12-11. The original ILCE-6400 2.00 `libmpr.so` emits 12 previously LOCATED M9R tags through original file filter reports, demux metadata, directory and media ID usage, aspect-ratio projection and a DCIM diagnostic path. Both traversal orders reproduce 54 exact output cases.

## Replay environment

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

E9802 supplies the original context and ring initialization, a configured guest ring and the fail-closed kernel-helper boundary. The original library owns all observed report execution. An independent byte oracle renders the decoded fields and pinned literals, then compares every ring byte, both indices, the untouched secondary ring and the guarded input or output records. Handoff checks trace the original writer entries and scoped caller arguments. The ordinary instruction bound is 50,000, and the long file reports use 300,000. A fault, limit or different stop address fails verification. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md), [E9831](9831-libmpr-supplied-state-media-diagnostics.md).

## Returning file filter reports

| Tag and owner | Original source and complete observation |
| --- | --- |
| `BaseFileBufferFilter` at `0x555464` | Source `0x555470` reaches wrapper `0x5570ac`. The original entry emits a 1,708-byte report with its two child pointers cleared. The changed, wrapping case supplies both children at `+0x88` and `+0x8c` and emits 2,060 bytes. Original child readers `0x8e09b8`, `0x8e0988`, `0x8e0a3e` and `0x8e0a56` derive occupied and free counts and two cursor addresses. The children use capacity 1000 and cursor pairs `(641,123)` and `(20,761)` to exercise both subtraction directions. The original objects and all edge guards remain byte-identical. |
| `BaseFileReaderFilter` at `0x5a7b18` | Source `0x5a7b24` reaches wrapper `0x5a95a8`. The original returning report emits a heading and supplied fixed fields, including three inline strings and paired 32-bit words. Its ordinary and changed/wrapped cases emit 1,039 and 1,035 bytes. The changed fixture uses an empty first string. |
| `BaseFileWriterFilter` at `0x5fd4bc` | Source `0x5fd4c8` reaches wrapper `0x5ff11c`. Original `TBB` table `0x5fd582` selects four field literals for value `0..3` at record `+0x38`. Value 4 selects the original hexadecimal fallback. The full returning reports emit 1,020 to 1,025 bytes. The replay compares all label, numeric and line-ending call arguments and the unchanged guarded object. |
| `BgmReaderFilter` at `0x5a33f8` | The original loaded source `0x5a33fc` reaches the real `0x5a39c0` tail writer, completes the 20-byte line and returns. Its normal and wrapping cases agree. |

The disabled controls preserve the original source handoffs and suppress the entire output. Only the buffer reporter follows nested child pointers, each of which references a guarded supplied object.

## Demux, directory and media ID output

- Both original `PiDemuxData` reporters at `0x579a44` and `0x57c124` execute their original gate and their real tag calls from `0x579a52` and `0x57c132`. They render three supplied words and the three bit tests from record `+0xc`, including both input masks `0x5` and `0xa`, and return. Their complete 261- and 259-byte reports include the original heading and footer. The gate-closed variants visit no reporter calls and write zero bytes.
- The original `hdAvcDmx` caller range `0x576a0a..0x576a16` includes the same original gate, literal load at `0x576a10` and real formatter at `0x575c8c`. It emits 42 bytes if enabled and zero if disabled. The scope begins after the earlier original positioning operation and ends at the original call continuation before further media processing.
- Original `getEntryNum` sources at `0x4e7e4e` and `0x4e7f00` and `pathTblIdx` at `0x4e7964` reach `0x4e7700` through the real selected-device table. Both device slots are tested, with the original selected slot populated and a usage argument count. These returning paths emit 46, 39 and 37 bytes. A null selected slot produces a distinct 26-byte record. An original gate-cleared usage path emits zero bytes. The live directory lookup operation remains outside these usage controls.
- The `MEDIAID` sources `0x6f4ea8` and `0x6f4f2a` use original leading-question-mark checks. The real commands emit 48 and 18 bytes and return 1, both for a bare question mark and a longer supplied token beginning with it. The original missing-controller branch in the second command emits a distinct 18-byte record. Clearing the original byte gate suppresses output while the original command still returns.

## Aspect-ratio and DCIM field paths

- Whole returning `0x6149c8` selects `ASPECT_RATIO_4_TO_3` from the original jump-table branch at `0x6149fc`. It writes `(2,1)` to two guarded output words and passes the original tagged pointer, code `0xa49` and the supplied metadata word to `0x61260c`. The full output occupies 57 or 59 bytes. Selector 1 instead writes `(4,2)` and emits its 58-byte record with code `0xa4f`. The original special `(4096,2160)` dimensions and mode 3 take the distinct no-output branch and write `(8,3)`. Clearing the original output context keeps the selected word stores and suppresses ring writes.
- Original caller `0x4214b4` carries `DCIM_DIRFLG` at `0x421514`. Range `0x42150c..0x421550` begins after the prior event producer and supplies the selected original owner field at `+0x4084`. Original `0x41c300` and `0x41c1b0` perform region/slot selection, then emit the exact `DCIM_DIRFLG` line. The selector 8 admits the E2742 `HDM` source at `0x41c1e2`, validated at the original formatter handoff. Selectors 0 and 15 select different original sources. Each enabled case emits 35 bytes. The original region gate and original writer gate independently suppress output, with original call/skip behavior and exact outgoing argument stores observed.

## Remaining boundaries and grade preview

The starting residual census, after accounting for the five pending E9834 rows, contained 95 tags. There were 73 with only direct-source witnesses, three with both direct and relocated witnesses, one with only relocated witnesses and 18 with neither. The E9817 selector candidates `DISCMMGR`, `ExtDVD` and `DSCMP4MMGR` still lack an exercised original caller supplying the required types. `ThreadPlot` and `ThreadProt` are downstream of original file-control and open failure branches. Device control and those external error paths were outside this offline replay. [E9817](9817-libmpr-selector-and-copied-usage-contracts.md), [E9834](9834-libmpr-regional-and-dubbing-diagnostics.md).

Both traversal orders reproduce 54 cases, comprising 15 filter cases, nine demux cases, 12 directory cases, seven media ID cases, five aspect cases and six DCIM cases. The read-only plan advances all 12 M9R tags from LOCATED to SPEC_READY, adding 0.13527 weighted percentage points with the unchanged 998-tag denominator.

```sh
python -m tools.research.libmpr_metadata_diagnostic_contracts verify
python -m tools.research.libmpr_metadata_diagnostic_contracts verify --reverse
python -m tools.research.libmpr_metadata_diagnostic_contracts plan
```

[The pinned output ledger](../libmpr-map/metadata-diagnostic-output-contracts.json) has SHA-256 `06f719f18470b5e73b8a96933d5390873fa676367293f874f707453587f37bb1`. The ledger records scopes, fields and output digests without firmware string bodies. The experiments used only a declared guest namespace. No device I/O occurred.
