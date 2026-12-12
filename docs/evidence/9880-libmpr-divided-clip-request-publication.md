# E9880 — Original divided-clip request publication and rejection

2026-12-11. The stock ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes with SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. This replay extends the E2912 call-site result through both original export returns and the original queue reader. It checks all reachable instructions in the two owned exports. The table gives ELF virtual addresses and the union of instructions observed over four cases per export at each linked layout.

| Export owner | ELF VA | ELF bytes | Original instructions |
| --- | ---: | ---: | ---: |
| `AviMMgr::RunConvertMp4AutoDividedGrpToCondition` | `0x76ab68` | 316 | 104 |
| `AviMMgrIf::RunConvertMp4AutoDividedGrpToCondition` | `0x7a6b84` | 140 | 45 |

The original queue constructor at `0x7214a8` allocates and initializes four slots. For each of two structurally valid request frames the original manager guard at `0x79980c` admits the operation, `0x782806` forwards it to `0x721514`, and the original pthread notification at `0x782842` executes once. Both exports return zero. The initial queue receives exactly one header `{0x23000088, 0, 0x80}` followed by the E2912 128-byte payload. The original queue reader at `0x721788` copies that header and payload into guarded destination records and advances the read index. The interface writes the three documented mapper inputs at the start of its incoming parameter extent after the manager returns. The remaining incoming bytes and the asynchronous output buffer stay intact.

A running-manager fixture with a 127-byte queue payload slot reaches the original sender and rejects the 128-byte request. A separate busy-manager fixture exits before the original sender. Both leave queue indices and backing bytes intact, skip notification, and return `0x31000005` from `AviMMgr` and 9 from `AviMMgrIf`. The preserved manager flag and service reference count are independently checked in every case. The senders use the stock E2749 linked providers, the E9864 allocator and original loader TLS layout, and the original E9818 logger services under the fixture's disabled recorder policy. The fixture supplies the already-running registry reference, manager state and typed request storage. All replays substitute zero calls.

The scopes proved here are the original asynchronous exports and the separately replayed original queue reader. The request operands exercise field placement, slot admission and byte fidelity with a guarded output pointer. Backend acceptance of the media operands as real clips, divided-clip grouping and MP4 box effects remain open. Early incomplete fixtures stopped at the original text ring capacity query (`0x7ccfcc`) and at queue mutex acquisition (`0x721530`) when the queue pointer slot was unset. Passing cases use original ring and queue initialization.

The [compact ledger](../libmpr-map/divided-clip-contracts.jsonl) is SHA-256 `0c74cdc970de6ede2cd636cc40875de5e9e64bb41e6e93163302f7d0e11acd34`. The replays use build-pinned original inputs, Unicorn 2.1.4 and Capstone 5.0.9. Both traversal orders require the same eight-case receipt across two independently relocated original linkage layouts.

```sh
python -m tools.research.knowledge_map query RunConvertMp4AutoDividedGrpToCondition
python -m tools.research.libmpr_divided_clip_contracts verify
python -m tools.research.libmpr_divided_clip_contracts verify --reverse
```
