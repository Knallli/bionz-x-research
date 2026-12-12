# E9877 — Original metadata assertion diagnostic formatting

2026-12-11. The stock ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes with SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Three bounded original metadata conversion paths select the `17` tag embedded in their original assertion signatures. Each path uses a replayed width comparison with an accepted-size control. Addresses below are ELF virtual addresses.

| Original function | Size check | Tagged signature pointer load | Original source line | Equality control stops before store |
| --- | --- | --- | ---: | --- |
| `0x5594e0` | `0x559512` | `0x55951e` | 584 | `0x559524` |
| `0x559540` | `0x559566` | `0x559572` | 603 | `0x559578` |
| `0x559674` | `0x5596a6` | `0x5596b2` | 697 | `0x5596b8` |

Each mismatched check reaches the original `__assert_fail` PLT at `0x191eb0` with its exact expression, filename, line and signature pointers. The source tuples and case-sensitive tag agree with the verified E2742 Thumb literal references. Original libc loads the diagnostic format and calls original `__asprintf` with the declared program name, original diagnostic fields and original separators. At libc `+0x1f9f0`, the replay compares the returned length and complete NUL-terminated heap buffer to independent formatting of those fields. This boundary comes before the original fatal-message dispatch. Termination and delivery to a device remain open. The equality controls reach their original continuation with zero assertion calls.

The fixture uses the E2749 linked image at `0x02000000`, the E9864 original loader TLS layout and the E9826 bounded libc arena and original helper template. During fixture construction, original libc `+0x5bc3c` clears both allocation bootstrap hooks before `+0x5bc58`. The harness carries those two observed values into the initialized arena. Original malloc, realloc and all diagnostic code execute during replay. Early incomplete fixtures stopped at the locale access at libc `+0x1f8fe` and the allocator bootstrap's null indirect target at `+0xc8072`. Both are recorded as failed attempts. Passing cases substitute zero calls and require the precise comparison or formatting boundary.

Both traversal orders reproduced all six cases with Unicorn 2.1.4 and Capstone 5.0.9. The [compact ledger](../libmpr-map/metadata-assertion-tag.jsonl) is SHA-256 `9fa48f995554931218a8a51bb270b57b28285b814b8ab92ebe56a70b33738da9`.

```sh
python -m tools.research.knowledge_map query libmpr.tag-strings
python -m tools.research.libmpr_metadata_assertion_tag verify
python -m tools.research.libmpr_metadata_assertion_tag verify --reverse
```
