# E9871 — Original camera media diagnostic contracts

2026-12-11. The stock ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes with SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Replayed 50 cases with Unicorn 2.1.4 and Capstone 5.0.9 using the original E2749 loader set. The replays substituted zero calls. All addresses below are ELF virtual addresses.

| Tags | Original source loads | Observed behavior and boundary |
| --- | --- | --- |
| `AppFormat`, `AppFormatSub` | `0x8d8688`, `0x8d86cc` | At `0x8d8688` the original code reads the primary and secondary selectors and the supplied proxy-presence flag. Both TBB tables agree with the decoded label destinations. The replay verifies each original label pointer and argument at `0x8cbfa6` in call order, exact ring output, default selection beyond selector 9 and omission of the secondary heading on the no-proxy path. Stops at `0x8d8712`. |
| `CMD_FACE_SET`, `CMD_NEXT_PHOTO_MOVIE` | `0x36295a` | The selected original usage literal carries both tags. The branch through `0x362a0c` executes the original diagnostic writer and produces exact ring bytes. Stops at `0x362a12`. |
| `cache` | `0x8e0cec` | Whole original entry `0x8e0ce4` returns 1 for the zero, one and 255 gate fixtures. Zero suppresses ring output. |
| `mbpMemMgr` | `0x7041e4` | The original selected path prints the three eight-digit fields read from record offsets `+0x00`, `+0x04` and `+0x0c`. The unallocated branch starts at `0x70420c` and prints its own original text. Both stop at `0x704216`. The record and adjacent guards remain intact. |
| `Unknown` | `0x1d746a` | The original aspect-ratio reporting slice joins its prefix, selected label and suffix in the ring with the timestamp flag clear. Zero mask and disabled report-byte cases suppress output independently. Stops at `0x1d7474`. |
| `MemInfo` | `0x714710`, `0x71475c`, `0x714776` | Whole original mode selector at `0x7146f8` writes both mode outputs and returns the found flag. Two system modes and exact-match, wildcard and miss cases reproduce the diagnostic bytes. The disabled miss retains its output fields and return flag. |
| `MemCondig` | `0x712a70`, `0x712a8e` | Both original diagnostic slices load the word at `+0x14` from their supplied receiver. Output uses eight uppercase hexadecimal digits. Disabled and wrapped cases agree. The slices stop at `0x712a78` and `0x712a96`. |
| `MPR_UTIL`, `QUEUE` | `0x502026`, `0x502084`, `0x5017bc` | The original empty front, empty pop and full push paths reach `0x721ea8` with the original format, source path, line and operation. Original libc formatting creates the exact NUL-terminated buffer. The original submit entry `0x721dec` is an observation boundary before lower transport runs. Nonempty front returns the selected element pointer with zero formatter calls. |

Source checks validate each original Thumb literal load and relocation. The application headings, command usage literal, cache gate slice and mux-work heading agree with the E2742 Thumb candidates previously marked `not_reached`. Their modeled entry points begin at independent decoded instructions, and the original instructions establish the runtime path from each bounded entry. The case-sensitive `MemInfo` sources are verified directly from the three original literal loads. The other proven sources agree with E2742 verified tuples. All media fields are constructed guest fixtures. The queue source paths and original diagnostic text are represented in the [compact ledger](../libmpr-map/residual-camera-tag-contracts.jsonl) through RVAs, lengths and digests. Both traversal orders reproduce SHA-256 `b726d93ec4e03191985eb1b88c578778a49b0f41e395c2d87b3f3f22c8a1bdce`.

The bounded entries leave runtime menu or recorder configuration, memory allocation, queue transport registration and physical verification open. The queue observer runs at the downstream Thumb entry. An earlier stop hook at `0x721eca`, immediately after the ARM libc return, let emulation continue to the unsupported helper boundary and is excluded from all passing cases. A memory probe that cleared the common output selector also hit the unsupported helper boundary. The passing memory fixture selects the original ring output and runs the original formatter and mode selector.

```sh
python -m tools.research.knowledge_map query libmpr.tag-strings
python -m tools.research.libmpr_residual_camera_tag_contracts verify
python -m tools.research.libmpr_residual_camera_tag_contracts verify --reverse
```
