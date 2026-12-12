# E9840 - Original XAVC S clip XML video layout

2026-12-11. The original ILCE-6400 v2.00 clip XML writer serializes coded width and height independently of its aspect selector. The stock 1920×1080 headless recording calls this writer and produces a `C0001M01.XML` sidecar. In direct original-code replay, supplied 1620×1080 and 3240×2160 records both retain the supplied 16:9 aspect selection. The original selector has no 3:2 label.

## Runtime route and inputs

E9838 observes one entry to updater ELF VA `0x90f848` at runtime `0x0760f848`, under a file-zero executable mapping at `0x06d00000`. The original indirect call at `0x90d7ca` returns to Thumb LR `0x0760d7cd`. The caller takes the receiver from its owner at `+0x3c` and loads the function from the receiver's vtable `+0x64` at `0x90d7c8`. The observed call has `r0=0x00389208` and `r1=0x002ea700`. The trace did not capture the receiver's fields. The observer-free stock sidecar supplies independent 1920×1080, 59.94p and 16:9 output, including the port and codec label digests checked by the verifier. [E9838](9838-libmpr-stock-xavc-muxer-ownership.md).

The updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Original Thumb-2 instructions and the Ghidra 12.2 decompilation identify the fields. E9826 supplies the hash-checked linked image, original libc allocator and explicit guest kernel helpers. The fixture initializes caller records and an original disabled logger through `0x7cb0a4`. The replay executes the writer and its original formatting and allocation providers in Unicorn 2.1.4, with a 90,000-instruction bound per call at load bases `0x02000000` and `0x06000000`. It uses no substituted call results. An initial run with no original logger context stopped at unmapped access in `0x7cb0c4`. The verified runs alias shared logger cells to the original initialized context. [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9826](9826-libmpr-avc-sample-entry-producer.md).

| Record | Offset and width | Verified meaning |
| --- | --- | --- |
| Writer | `+0x14`, pointer | LTC record is mandatory. A null pointer returns zero without updating the guarded writer. |
| LTC | `+0x04`, u32 | Supplies the `LtcChangeTable` `tcFps` field. |
| Writer | `+0x1c`, pointer | Optional video record. A null pointer omits the video elements. |
| Video | `+0x00`, `+0x04`, u32 | Port and codec selectors. Replay uses selectors 7 and 16 and verifies the table cells referenced from `0x8fb5fc` and `0x8fb7f4` against the stock sidecar digests. |
| Video | `+0x08`, `+0x10`, u32 | Capture and format frame rates in hundredths. The formatter omits the decimal when the fractional part is zero. |
| Video | `+0x0c`, `+0x14`, u32 | Capture and format scan flags. Zero selects `p` and nonzero selects `i`. |
| Video | `+0x18`, `+0x1a`, u16 | Width and height loaded at `0x910852` and `0x910892`, serialized as decimal. |
| Video | `+0x1c`, u32 | Aspect selector passed to `0x8fbd7c` from `0x9108d0`. Selectors 0–3 give 4:3, 16:9, 256:135 and 512:389 in order. Selector 4 and the out-of-range fallback produce non-ratio labels from the original table and default. The table and fallback pointers are at `0x8fbd90` and `0x8fbd94`. |
| Writer | `+0x4c`, u32, and `+0x88`, pointer | Successful return is the original heap-backed buffer at `+0x88`. `+0x4c` counts the XML bytes preceding its terminating NUL. |

## Verification and coverage

```sh
python -m tools.research.knowledge_map query 0x90f848
python -m tools.research.libmpr_nrt_xml_writer verify
python -m tools.research.libmpr_nrt_xml_writer verify --reverse
```

Both traversal orders reproduce eleven returning cases per load base. The cases include missing LTC, missing video, stock dimensions, the two supplied 3:2 dimension pairs with aspect selector 1, every other in-range aspect selection, and out-of-range values 5 and `0xffffffff`. The remaining video records use `0x8123` and `0xabcd` to verify unsigned dimensions and contain both interlaced and progressive rates. The verifier parses the original XML, compares the full video projection, confirms the exact output digests and verifies the supplied input records, guards, output pointer, length and NUL. The [pinned receipt](../libmpr-map/nrt-xml-writer-contracts.jsonl) is SHA-256 `fcc2a926cbfc68c356f3586b9d380523731e6ff158008ab5922fc781bd2b6627`.

The direct replay covers the in-memory video projection. The stock capture verifies 1920×1080. E9830's earlier original AVC description gate rejects the supplied 1620 and 3240 pixel widths before native sample-entry creation. Optional XML branches, `MEDIAPRO.XML`, and the producer of a native arbitrary-aspect video record remain open. No maturity grade changes follow from this isolated writer contract. [E9830](9830-libmpr-record-side-avc-stbl.md).
