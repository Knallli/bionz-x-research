# E9890 - Retained AVC sizing and MP4 timelines

2026-12-11. The ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. This review accounts for one original `avcC` sizing dependency from retained E9826 results. A separate host audit reconciles the sample tables and edit lists of 21 retained stock XAVC S clips and identifies the legacy MP4 seed. The review used static decoding and host-side media inspection.

## Original AVC parameter-set count

The exact unnamed M9R row `0x00859060` owns six Thumb instruction starts over 12 bytes with SHA-256 `891bac7f1306e6b34dd4817c32bb6e18a47c71b582a4fb24ecd84312bb8cef1e`. The branchless original body reads the 32-bit count at vector `+4`, stores it through the output pointer and returns zero. This scope uses the original sizing caller with valid vector and output pointers.

Both direct original call sites, `0x0085b44c` and `0x0085b47c`, belong to `0x0085b436`. They obtain the SPS and PPS counts before the length loops. On both linked layouts, the original successful E9826 size and byte checks cover the respective count pairs `0/0`, `1/1`, `2/2` and `1/2`. The archived size stages have 126, 382, 638 and 510 instructions, with 0, 2, 4 and 3 archived appends. E9826 requires the exact original loop traversal count, correct `avcC` size and complete `stsd` byte result with untouched guards. The branchless row moves from DECOMPILED to SPEC_READY. Its proof is the retained buffered sizing path, separate from the stock recorder's `stbl` route. [E9826](9826-libmpr-avc-sample-entry-producer.md), [E9830](9830-libmpr-record-side-avc-stbl.md).

| Source | SHA-256 |
| --- | --- |
| [E9826 original sizing receipt](../libmpr-map/avc-entry-producer-contracts.json) | `30a791a39a52b6f712b3a6a0e0e61b142b77afc2fb2a0a36a99ffcfe54a6bc94` |
| [Prior DECOMPILED extent ledger](../libmpr-map/linked-internal-object-03.jsonl) | `49bb8a36a9fbe03dff86e2d4f1968b2f6f4a868008fa2ff22dda1e15bcf92024` |

The neighboring lookup has untested miss and out-of-range returns. The neighboring vector append has untested capacity-growth and error branches. The MXF diagnostics constructors and the FileIf factory and separator fixtures provide isolated in-memory evidence of their own scopes. They carry zero credit in this stock output review. The MXF converters already carry credit, and no retained export was identified as a valid MXF file. [E9852](9852-libmpr-stock-fileif-dfs-and-wfs-guards.md), [E9881](9881-libmpr-original-mxf-actions-and-timecode.md).

## Host-side media provenance and timing

The host comparison uses 17 additional stock clips and the four clips audited in E9889. All 21 clips agree on 1920 × 1080 H.264 and a 60,000-tick clock with 1,001 ticks per sample. The host parses `stco`, `stsc` and `stsz` independently of FFprobe 9.0.2. All reconstructed video sample extents lie within `mdat` and match the demuxer's exact packet positions and lengths. The `stss` list matches packet keyframe flags. The `elst` starts media time at 1,001 ticks and the first demuxed packet has timestamp −1,001 with a discard flag. The other packet timestamps and durations agree with `stts`. The 21 container hashes are distinct. Within each sample-count group of 30, 60 or 90, the concatenated video sample payload is identical. This limits the evidence to three recorded payload lengths in the same codec mode. [E9838](9838-libmpr-stock-xavc-muxer-ownership.md), [E9889](9889-libmpr-retained-media-evidence-accounting.md).

The 13,507-byte `legacy-generated.mp4` fixture and both exported `MAH00001.MP4` copies share SHA-256 `01c17b7bd417bf4cecba3a8b70085f992a0cd3b950daadd278eae9b88a8ef211`. The retained control and observer receipts name the same fixture digest. The file is valid H.264 with 1440 × 1080 pixels, square pixels, 4:3 display and 60 samples at 30,000/1,001 fps. The equality proves the exported bytes preserve the seeded file. Any credit for native generation of legacy MP4 or file-facing IFO behavior still requires original ownership evidence. The two host comparisons carry zero maturity credit. [E9864](9864-libmpr-legacy-mp4-factories-and-loader-tls.md).

## Verification and impact

`LIBMPR` is the path to the exact updater ELF above. The default local SQLite index must match that image. The complete [host audit ledger](../libmpr-map/stock-media-timeline-audit.json) has SHA-256 `a41c840e3b05080ffe95c4976077dce4bffad4fd8ac75155ab1551e58643f362`.

```sh
python -m tools.research.knowledge_map query libmpr.function-rows
python -m tools.research.libmpr_media_evidence_review "$LIBMPR" --check-avc-count
python -m tools.research.libmpr_stock_media_timeline artifacts/analysis/libmpr-goal80 --check
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

One function promotion contributes `12 / 37,576`, or `0.0003193527783691718` percentage points. The resulting dashboard value is `79.43341333303135%`. The remaining gap to 80% is about `0.566586667` percentage points. [Dashboard](../libmpr-map/libmpr_progress.md).
