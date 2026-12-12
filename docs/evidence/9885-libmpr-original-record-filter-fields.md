# E9885 - Original recording buffer frame rates and filter fields

2026-12-11. The ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Four original M9R functions returned in 712 guarded cases per linked layout. All 155 owned instruction starts agreed with an independent decode. The verifier compares the exact destination bytes, preserved input and adjacent guards, and original diagnostic-ring output. It executes with zero substituted calls.

| Original ELF entry | Guarded contract |
|---|---|
| `MRecFltMgr_bni::SetBaseRecBufInitParam` at `0x3e4bac` (264 bytes) | The line count is at input `+0`. The original scan uses stride `0xe4` with the content type at row `+8`, the movie index at row `+4`, and selector bytes at row `+0x1c/+0x1d`. The last matching row wins. With no match, the original uses movie index zero and both selectors zero. The movie table uses stride `0x1cc`. Rate code at movie `+0x74` maps through original table `0xad367c` to `24, 24, 25, 30, 50, 60, 100, 120, 200, 240`. An unsupported code returns default rate 30 from the helper at `0x723fd0`. Output `+0x24` receives the mapped rate. Output `+0x28` receives the unsigned halfword at movie `+0xb8` when the selected first byte is nonzero and the second is zero. It receives the mapped rate otherwise. |
| `0x3e4690` (24-byte indexed extent) | Uses the supplied recorder log context at receiver `+0x24` and conditionally emits its original diagnostic. Every case returns `0x1c000003`. The original relocated Thumb pointer at `0x9d8370` witnesses the entry. |
| `0x3e46a8` (36-byte indexed extent) | Passes its original fixed diagnostic text through the supplied recorder log context at receiver `+0x24` and returns zero. The two forwarded argument words preserve the fixed diagnostic bytes across tested numerical values. The original relocated Thumb pointer at `0x9d86a4` witnesses the entry. |
| `0x3e4912` (114-byte indexed extent) | Returns a mask with value 1 always set and optional values 4 and 2 from the supplied recording-line record. Addition of 4 requires an admitted line relationship, a provider whose link points to the queried row, and cleared provider inhibit. For kind zero the routine tests the queried line's byte at `0x488+0xfc*index`. For nonzero kind it tests equality of the linked rows' words at `+0xc`. Addition of 2 follows the queried line's byte at `0x484+0xfc*index`. Native helper lookups refuse indices above three. The original direct transfer at `0x3e49d2` enters this function. |

The frame-rate fixtures cover zero lines, unmatched lines, first and later matches, duplicate matches, all ten selectors and three unsigned defaults. They check both ordinary and overridden frame rates, both native diagnostic gate settings and untouched neighbor bytes. The two diagnostic helpers independently check enabled and suppressed output with normal and wrapping cursors. The flag fixtures check five row indices, both selector modes, equal and differing provider data, both row-link states and the relevant isolated bytes. The E9651 and E2751 receipts establish the prior grades for three exact unexported rows. The fourth is a single M9R export at its own indexed start.

```sh
python -m tools.research.knowledge_map query 0x3e4bac
python -m tools.research.knowledge_map query 0x3e4912
python -m tools.research.libmpr_record_filter_fields verify
python -m tools.research.libmpr_record_filter_fields verify --reverse
```

The [pinned result ledger](../libmpr-map/record-filter-field-contracts.jsonl) is SHA-256 `fb65e79646240b1a2131c2845165443491df8765392e164b89900f0899efe9c8`. It includes exact indexed extents, original body and result digests, previously graded entries and both pinned linked sets. Independent input vectors bound count and movie indices to the allocated records. The proof covers these projections and their native diagnostics. Native producer identity, selected codec behavior and real recording cadence remain independent questions.
