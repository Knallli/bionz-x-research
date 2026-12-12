# E9855 - Original libmpr media-field and status diagnostics

2026-12-11. The original ILCE-6400 v2.00 `libmpr.so` emits ten previously LOCATED M9R tags across 33 exact output cases. These replays also verify the original arbitration count store, big-endian timestamp projection and signed-rating formatting.

The 12,740,352-byte updater `libmpr.so` image is SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Its E2749 linked image at `0x02000000` is `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71`. E9802 supplies the original constructed diagnostic objects and complete ring comparisons. Both traversal orders exercise ordinary, wrapped, suppressed or alternate output as appropriate. All input records are declared guest fixtures. A fault or unexpected original end PC fails each scoped replay. [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md).

| Tag | Exact original scope |
| --- | --- |
| `OK`, `BLANK` | `0x34165e..0x341676` compares the supplied result of a preceding original media helper. Values 0, 1 and 2 select original literal loads at `0x341668`, `0x34166c` and `0x341670`. Each reaches `0x33fc0c`, with original result 2 choosing the error label. A result of 3 reaches the exit without output. Clearing the original gate suppresses the blank result. |
| `current` | `0x8a9de8..0x8a9dfa` compares the original selected value with a supplied stored byte, reads the equal or unequal original literal and emits the complete line. Equal values 3 and 255 and an unequal control preserve the guarded input byte. |
| `INITTABLE` | `0x3625e2..0x3625ee` reaches the original command-list emitter `0x34e80e`. The original alternate command list at `0x3625e6` uses the same writer. Both cases end before any later original command operation. |
| `0x00000000` | `0x624740..0x62474a` emits the original absent DFS-instance label. The original formatter at `0x623b44` uses its original context gate and supplied prefix option. Each enabled case emits the same tagged suffix, with or without the prefix as selected. |
| `63-32` | `0x5ab498..0x5ab4a4` reads the word at caller `+0xc4` and formats eight uppercase hexadecimal digits through `0x5b15da`. Zero, `0x12345678` and `0xffffffff` reproduce exact output without changing the source or its guards. |
| `CNTWT` | `0x5fc80a..0x5fc842` uses original heading and field writers to print the supplied directory, file and rating before the next media operation. The original rating byte is sign-extended. The resulting u32 is shown as the final eight decimal digits. The cases include both negative ratings, maximum supplied directory/file fields and disabled output. |
| `KKAB` | `0x583e9c..0x583ea8` clears the original count at the supplied object's first word and emits that value with the original code `0x30` through `0x60839c`. Disabling the original writer preserves the original store, and all other record bytes and guards remain unchanged. |
| `KKAD` | `0x620646..0x620658` calls the original `0x720ab0` accessor, which reads the four supplied source bytes as big-endian. The original `0x623298` wrapper prints the decoded word with its original code `0x123a`. Zero, 123 and `0x12345678` agree at ordinary and wrapped cursors. |
| `Value...` | `0x4b4278..0x4b42a6` compares the supplied argument using original `0x725e7a`. A mismatch emits the source loaded at `0x4b4298` through `0x4b5d94`. With the original token and count 2 the alternate usage source is selected. The guarded argument record is unchanged. |

The tag-level evidence covers output and stated field effects. Original disk checking, deferred command processing and DFS construction retain their existing scope. Ten M9R tag rows reach SPEC_READY.

```sh
python -m tools.research.libmpr_media_field_diagnostics verify
python -m tools.research.libmpr_media_field_diagnostics verify --reverse
```

The [pinned diagnostic ledger](../libmpr-map/media-field-diagnostic-contracts.jsonl) is SHA-256 `de3103cd30f8afb912fd3cc839b7d4a4d5651e2f41816e3930583d8e6e02692a`. The ledger contains output hashes and bounds without firmware string bodies. No external I/O was part of these runs.
