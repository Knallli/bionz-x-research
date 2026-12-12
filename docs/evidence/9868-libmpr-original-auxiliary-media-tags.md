# E9868 — Original media diagnostic formatting and context selection

2026-12-11. The pinned 12,740,352-byte ILCE-6400 v2.00 updater `libmpr.so` has SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Six existing LOCATED tags advance to SPEC_READY based on exact, zero-substitution original-code replay.

| Tag | Original source load at ELF VA | Verified diagnostic scope |
| --- | ---: | --- |
| DIF_DB | `0x445cf8` | Original formatter emits the receiver address and signed source word with the original fixed format. |
| MSL | `0x47b41e` | Original caller loads the word at receiver +4 and the formatter emits two eight-digit uppercase hexadecimal fields. |
| Delete | `0x258130` | Original branch joins the common text and terminator routines and returns to the bounded diagnostic join. |
| HEADER | `0x56770e` | Original branch forwards the selected header error label through `0x34e80e`. |
| RecCnt | `0x2cd91a` | Original timestamp-off caller formats and emits the count heading through its original context gate. |
| PROGRESS | `0x8cbb24` | Original context initializer installs the exact relocated label at +4, original vtable at +0 and enabled byte at +8. |

Two traversal orders reproduce 15 cases in the E2749 run layout using original linked firmware, Unicorn 2.1.4 and Capstone 5.0.7. Exact ring output, wrap and disabled controls agree. The original source tuples come from verified Thumb owners, relocations and the case-sensitive tag identity. The guarded context cases compare the complete original initialization and preserve adjacent bytes. These replays stop after the specified diagnostic effect, before later filesystem operations or diagnostic registration. The [compact ledger](../libmpr-map/media-auxiliary-tag-contracts.jsonl) is SHA-256 `b1c4e119d8fbdef256118b84b25ff7f8cafd7433ebd80c3a8700307ac97c3317`.

```sh
python -m tools.research.libmpr_media_auxiliary_tags verify
python -m tools.research.libmpr_media_auxiliary_tags verify --reverse
```
