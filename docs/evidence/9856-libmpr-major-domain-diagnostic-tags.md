# E9856 — Original media, sequence and buffer diagnostic paths

2026-12-11. The pinned ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Ten case-sensitive tags advance from LOCATED to SPEC_READY across six existing domains. Each advancement covers the specified diagnostic use.

| Tags | Original literal load and consumer | Observed operation |
| --- | --- | --- |
| Avi, Mon | `0x256450 → 0x1938ba` | One shared literal and terminator. The original owner at `0x25644c` returns 1. |
| CPR | `0x608a64 → 0x611f34` | Context-gated line 80 with the input word at +4 formatted in decimal. The replay stops at `0x608a6a`. |
| DFB | `0x33e5d6 → 0x33fc0c` | The early original ready-byte check selects this report. The output gate suppresses the complete line. The selected path returns zero. |
| IFO | `0x6f52fc → 0x1938ba` | The original GPS validity and output-enable tests select two consecutive fields. Zero-valid and disabled controls divert before those writes. |
| M2PS | `0x48e44e → 0x1938ba` | The original caller appends the word at r4−4 as eight uppercase hexadecimal digits. |
| METAMGR | `0x614b0e → 0x611f34` | The separate original error call uses line 1480 and the word at +4. |
| MMgrtoMprIf | `0x7aa2ca → 0x7871cc` | The original mount diagnostic passes the first input byte as its enable argument. |
| MON | `0x255296 → 0x1938ba` | Original repair heading and terminator are emitted before the next field load. |
| SEQ | `0x6d0450 → 0x6f248c` | The original sequence entry uses its relocated global output gate. |

The verifier resolves each original relocation, checks the exact tag on the original target bytes and follows Thumb control flow from the indexed owner to the load. It then executes 28 bounded cases with the original linked renderer and original ring initializers. The byte oracle uses the independently resolved original literals and formats only the observed input fields. Empty, disabled, alternate input, maximum-width and ring-wrap cases check exact output, guards and cursor movement. The two full returning cases use the original return. Other calls stop at the specified instruction boundaries after their original formatting effects. Declared writable fixtures supply live registers, context enable fields and guarded records. There are zero substituted calls. The complete IFO GPS operation, media transfer and command effects beyond the diagnostic cuts remain open.

The two traversal orders use fresh original linked instances at the E2749 run layout with Unicorn 2.1.4 and Capstone 5.0.7. The [compact receipt](../libmpr-map/major-tag-diagnostic-contracts.jsonl) is SHA-256 `25831fdd446f3d1c45512f3a2a889791aaf00014b01eb288c8112b49e0571b26`. It stores original addresses, lengths, ring cursors and output digests.

```sh
python -m tools.research.libmpr_major_tag_diagnostics verify
python -m tools.research.libmpr_major_tag_diagnostics verify --reverse
```
