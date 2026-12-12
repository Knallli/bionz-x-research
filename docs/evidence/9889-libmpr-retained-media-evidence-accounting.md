# E9889 - Retained libmpr media evidence accounting

2026-12-11. Five indexed M9R functions for the original ILCE-6400 v2.00 `libmpr.so` move from DECOMPILED to SPEC_READY. The original ELF is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. This review used static instruction decoding, retained original replay receipts and host reads of closed media files. It ran no original firmware or camera commands.

## Original function ownership

| Entry VA | Original BL site | Owned bytes / instruction starts | Retained proof |
| --- | --- | ---: | --- |
| `0x007c7928` | `0x007c7d9c` | 124 / 45 | E9857. The caller supplies its output, source address and output capacity. Both null-input paths reproduce their retained trace hashes and the exact-fit and short-capacity cases exercise the size check. The original short path returns `0x31000001` with guards intact. |
| `0x0086f1ec` | `0x0086f43c` | 134 / 47 | E9816. The retained visual-entry tests count the original calls and compare complete `stsd` bytes and untouched suffixes at both linked layouts. The body has one straight-line path through its original calls to the tail at `0x0085cd60`. |
| `0x00908358` | `0x00907982` | 44 / 21 | E9842. Capacity, destination and cursor occupy descriptor offsets `+0`, `+4` and `+8`. The copy receipts and error latch at `+0xc` distinguish real copy, first overflow and later latched exits. |
| `0x0090a6a0` | `0x0090750a` | 288 / 108 | E9842. The retained Properties output covers presence and absence of System and Attached and the native full/short status `0`/`13`. The caller gets its renderer at owner `+0x1c` and descriptor at `+0x20`. |
| `0x0090a9e0` | `0x00907b44` | 376 / 134 | E9842. Empty, full and alternate Material outputs cover the loops for the Component, Proxy and RelevantInfo counts at `+0x244`, `+0x3d4` and `+0x3e0`. The retained capacity cases cover status `0` and `13`. |

The audit reconciles each indexed extent with its original BL, Thumb instruction starts, byte hash and previously published DECOMPILED ledger. E9842 branch outcomes are derived from retained original copy counts, guarded output bytes and return values. E9857 also preserves the two early-return PC trace hashes. E9816 verifies visual-mode call counts, successful return, exact bytes and guards in the parent, forcing the visual function through its original tail. All three archived proofs use the original calls for the credited paths. The index has no separate row for the visual entry's tail. [E9816](9816-libmpr-mp4-buffered-writer-contracts.md), [E9842](9842-libmpr-mediapro-output.md), [E9857](9857-libmpr-wfs-accessor-boundary.md).

## Retained stock media

The four hash-pinned XAVC S sets from E9838, E9845, E9847 and E9884 decode with FFmpeg 9.0.2. Every `tkhd` displays 1920 × 1080 in 16.16 units and every `avc1` entry codes 1920 × 1080. The video timescale is 60,000 with a sample delta of 1,001. Sample counts of 90, 60, 60 and 30 match both sidecar frame durations. Each top-level `meta/xml ` box contains the sibling 1,424-byte CLIP XML verbatim after four zero version/flags bytes and ends with one NUL. Each CLIP material reference matches its MEDIAPRO UMID. Both XML files report `16:9` and `59.94p`. The ledger records derived box offsets and digests. [E9838](9838-libmpr-stock-xavc-muxer-ownership.md), [E9845](9845-libmpr-stock-recorder-geometry-handoff.md), [E9847](9847-libmpr-stock-xavc-sidecar-file-ownership.md), [E9884](9884-libmpr-stock-xavc-profile-read-results.md).

These file checks supply zero additional grade credit. The retained media inventory provided no standalone valid MXF file. The MXF field converters already carry original-code credit. The last MEDIAPRO update-handle close, full IFO file ABI and original producer for arbitrary coded geometry remain open. The existing export proof rosters yielded no uncredited rows. [E9881](9881-libmpr-original-mxf-actions-and-timecode.md).

## Reproduction and score

Run the host checks with the retained index and media files. `LIBMPR` is the path to the exact updater ELF above. The static check used Python 3.15.2 and Capstone 5.0.7. For video decoding, repeat the FFmpeg command with each of the four hash-pinned `C0001.MP4` files from the file ledger.

```sh
python -m tools.research.knowledge_map query libmpr.function-rows
python -m tools.research.libmpr_media_evidence_review "$LIBMPR" --check
python -m tools.research.libmpr_stock_media_files artifacts/analysis/libmpr-goal80 | cmp docs/libmpr-map/stock-media-file-audit.json -
ffmpeg -v error -nostdin -xerror -i "$CLIP" -map 0:v:0 -f null -
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

The pinned [function accounting ledger](../libmpr-map/media-evidence-accounting.json) is SHA-256 `c7e1fd9a800a587fd4281213be9750f85ac85d91ef0a54fd198618015b2329ad`. The [stock file audit ledger](../libmpr-map/stock-media-file-audit.json) is SHA-256 `a058e93445f0462cee5c1b57b955749ee9eaccba31f67530d05628d8a19f0ee4`.

The five rows add `5 × 30 × (1 − 0.6) / 37,576`, or about 0.001596764 percentage points. The resulting evidence-backed score for the audited inputs is `79.43309398025299%`, leaving `0.56690601974701` percentage points to 80%. A single additional ABI promotion alone could supply 0.5 points. The five unfinished ABI items are OSAL/UIPC-to-av-cam, FeaCore lifecycle, MprIf command/reply, WFS/SD media I/O and IFO metadata. The other unready rows are 2,175 DECOMPILED exports, 32,268 DECOMPILED and 3,322 LOCATED functions, and one LOCATED diagnostic (`LIBMPR_INFO`). All 586 imports are SPEC_READY. [Dashboard](../libmpr-map/libmpr_progress.md).
