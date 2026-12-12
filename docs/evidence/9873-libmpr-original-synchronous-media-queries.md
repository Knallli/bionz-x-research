# E9873 - Original synchronous last-media queries

2026-12-11. The ILCE-6400 v2.00 `libmpr.so` original `MprIf::GetLastResumedMedia` and `MprIf::GetLastFocusedMedia` complete synchronous queries against original initialized history. Each of the two linked layouts reproduces 56 complete cases and the same result ledger in reverse order. Both exact M1B export and function rows qualify for SPEC_READY.

The 12,740,352-byte stock input is SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The original linked layouts place `libmpr.so` at `0x10600000` and `0x14600000`. The verifier reproduces the original-loader TLS setup, original allocator initialization and original NPTL callback table before calling the application factory. It uses the original E9824 allocation, timer and listener for the entry and completion binary records, with both recording-gate values. [E9812](9812-libmpr-initialized-object-family-contracts.md), [E9824](9824-libmpr-structured-recorder-sequences.md).

| Original synchronous query | Provider and observed output |
| --- | --- |
| `GetLastResumedMedia` `0x89ca0c` (48 bytes) | FeaIf `0x549bec` reads the original locked history snapshot at `0x8e8d4c`. Native setter `0x8e8d88` publishes the resumed receiver. Output one reads the media handle at `+0xbbc`. Output two projects its original kind at `+0xbb4`. The synchronous native command is `0x1000004a`. |
| `GetLastFocusedMedia` `0x89ca3c` (48 bytes) | FeaIf `0x549c72` reads the original locked focus snapshot at `0x8e8dd8`. Native setter `0x8e8e14` publishes the focus receiver. Output one reads the media handle at `+0xbbc`. Output two projects its original kind at `+0xbb8`. The synchronous native command is `0x1000004b`. |

The original factory `0x8e8d20` allocates the history object and calls `0x8e8cba` to build its native mutex and clear both records. It publishes the resulting original receiver in `0xcf75fc` and preserves that pointer when called again. Native setters take a slot and a media pointer and update the locked history. Cases use original factory-empty history, registered media with declared caller fields, all selector branches including kind `5` mapping to zero, and out-of-range kind controls. Out-of-range producer slot `22` preserves the history. The caller words and their adjacent guards agree with independent typed predictions. Both queries return `r0=0` for all admitted initialized cases, including empty history. The fixture requires two writable output words and the initialized history object.

The original `libObj.so` image is SHA-256 `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1`. Its resumed caller `0x814f72` calls PLT `0x1031d4` via GOT `0x136c39c`, checks the immediate status at `0x814f78`, and reads both returned words on the success branch at `0x814f9e` and `0x814fac`. Its focused caller `0x8146ce` calls PLT `0x104458` via GOT `0x136c97c`, checks the immediate status at `0x8146d4`, and reads both words at `0x81470e` and `0x81471c`. The verifier pins each call and linked target. A scan of the stock `libmpr.so` direct branches and relocated pointer references found no `MprIfMcmd` dispatch to either query. These are native synchronous callers in `libObj.so`. The MprIfMcmd registration/clear chain and the asynchronous recording callback chain are separate evidence.

```sh
python -m tools.research.libmpr_synchronous_media_queries verify
python -m tools.research.libmpr_synchronous_media_queries verify --reverse
```

The [pinned verifier ledger](../libmpr-map/synchronous-media-query-contracts.jsonl) records the exact bodies, native caller and GOT addresses and result hashes. Its SHA-256 is `2b617d918482978ac48cce77b69bd4f608571e483faf386ccdaff193cdaf661f`. Replay used Unicorn 2.1.4, Capstone 5.0.7 and pyelftools 0.33.
