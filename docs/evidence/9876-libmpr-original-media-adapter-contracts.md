# E9876 - Original media adapters and metadata projections

2026-12-11. Eleven stock ILCE-6400 v2.00 Thumb-2 exports returned in both stock-linked Unicorn layouts. Each layout executed 643 fixtures covering all 384 owned instruction starts. Independent predictions matched the typed fields, guards, preserved inputs, meaningful return values and complete diagnostic rings. The forward and reverse runs produced the same ledger with zero substituted calls.

| Shard | Original ELF entry | Checked behavior |
| --- | --- | --- |
| M1B | `0x5390b0`, `0x539128`, `0x539190` | `FeaCore::SetStillCamInfo`, `SetStillGpsInfo` and `SetExifInfo` update or clear the two still-parameter records at a stride of `0x258`. They distinguish inactive targets, unsupported content, null enable inputs, accepted clear/copy calls and the observed GPS/Exif suppression flag. The Exif case also checks null data and zero size separately. |
| M2C | `0x385744` | `DubPlayRecToM2ps::GetFilterConfigParam` reads its selector table at `0x9bd0b4` and uses the original projection provider at `0x37602c`. |
| M2E | `0x4cbdd4` | `CompositChpList::GetCurrentContentType` selects a child from owner `+0x6c` using index `+0x84` when count `+0x80` permits it. It reads the selected child's content type at `+0x94` and returns zero. An empty table or the no-selection index returns `0x1a` with output zero. |
| M2E | `0x5be930` | `PlaybackManager::setStartInfoMetaInfo` copies source fields `+0x5fea4/+0x5fe9c/+0x5fea0/+0x5feac` into the metadata record. It emits the original validity, rate and initialized fields at `+0xdc..+0x130`. The cases cover all 23 original speed selectors, the zero-result fallback to 100 and unsigned out-of-range controls. |
| M2E | `0x77e8b4` | `AviMMgr::ConvRemcapMxfContentType` projects mask `0x4ffc00` and accepts its nine single-bit content values from `0x400` through `0x40000`. Other masked selections return `0x27fc00`. The original diagnostic parser consumes the unrecognized percent-zero sequence in its format field and emits the remaining two characters. |
| M2F | `0x3d4aa0` | `StillPlayer::PrintTimeInfo` emits the original ordered date fields from one guarded input. The original signed halfword loads at `+0/+2` reach an unsigned decimal renderer. The original bytes at `+4..+8` supply the other five displayed values. |
| M2F | `0x4bc63c`, `0x4bc68c` | `DirectEngPlaylist::SetHighlightCommonInfo` and `GetHighlightCommonInfo` transfer two separate 10-byte values, a theme word and a flag byte at owner offsets `+0xc/+0x16/+0x20/+0x24`. Both return zero. The setter exercises both states of the detail-dump flag at `+0x3c` with the secondary text context disabled. |
| M9R | `0x3e4658` | `MRecFltMgr_bni::GetFilterConfigParam` reads its distinct selector table at `0x9d9c88` and uses the same original projection provider at `0x37602c`. |

The two filter wrappers reuse the [E9846 oracle](9846-libmpr-dubbing-filter-configuration.md). Each independently covers six definition records, all six explicit device selectors, out-of-range controls and four rate/flag fixtures. The 36-byte projected results and signed or unsigned source fields are compared against the immutable pinned tables and explicit typed behavior. The still-parameter tests use a guarded caller-supplied FeaCore layout with the four 0x108-byte eligibility slots at owner `+0x163c`. The cases activate different slots and verify the corresponding original content predicate before checking both complete parameter records. The copied Exif data comprises the buffer descriptor fields. Its target buffer remains outside that operation.

## Reproduction

The original 12,740,352-byte `libmpr.so` SHA-256 is `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The verifier checks the original linked provider identities and matches the dynamic symbol, size, shard and exact function ownership against the read-only local SQLite index. Both bases `0x02000000` and `0x06000000` use the established original diagnostic ring and halt at an unresolved transfer, kernel helper, missing return or execution limit. Instruction ownership comes from recursive Thumb decoding of each exact export extent and runtime observations made without modifying instructions.

```sh
python -m tools.research.libmpr_media_adapter_contracts build \
  --out artifacts/analysis/libmpr-goal80/e9876/media-adapter-contracts.jsonl
python -m tools.research.libmpr_media_adapter_contracts verify
python -m tools.research.libmpr_media_adapter_contracts verify --reverse
```

[The exact ledger](../libmpr-map/media-adapter-contracts.jsonl) records symbol and body identity and normalized expected-result hashes. Its SHA-256 is `2078e1c40d9a1eaa1c5b03cc2eafdd20ca49ed61e503ec789c1d4614f67b6b62`. Production ownership of the supplied still and playback records, broader filter execution and the secondary highlight diagnostic text remain open.
