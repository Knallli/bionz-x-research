# E9861 — Stock FeaCore recording requests and replies

2026-12-11. Two ILCE-6400 v2.00 QEMU recordings show the original MprIf and FeaIf inputs, FeaCore acceptance and queue handoff, the native pre-record codec command, and the original core reply boundary. The original 12,740,352-byte `libmpr.so` SHA-256 is `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`, mapped at `0x06d00000`. The FeaIf +4 object is the same original recorder-side FeaCore receiver with vtable `0xa35e18`.

| API | Original observed route | Original FeaCore reply |
| --- | --- | --- |
| EnterRec `0x4000000c` | `0x8a1304 → 0x5533d8` passes the same input pointer and count 1. Accept `0x51b158`, post `0x51b108`, prefilter `0x51d9a8` and dispatch `0x51c54c` use the same receiver and API. | `0x51b468` from Thumb LR `0x535d8d`, 128 bytes and first word zero. |
| PreRecStart `0x40000098` | `0x89bce8 → 0x552dac`, same queue and receiver. Original handler `0x532a30` sees all 20 exact input bytes. Original `0x35aed4` sends `0x210/0x8001` with length `0x20`. Both runs observe original decoder callback `0x35b890` on message first words `0x60030000` and `0x60040000` in order. | `0x51b468` from Thumb LR `0x51e3ef`, 4 bytes and first word zero. |
| Start `0x40000010` | Same original FeaCore acceptance, post and dispatch with four-byte queue payload. | `0x51b468` from Thumb LR `0x5336a7`, 56 bytes and first word zero. |
| Stop `0x40000011` | Same original acceptance, post and dispatch. Both virtual cards contain a valid closed MP4. | The probe records no same-ID core reply in either observed window. |

Both runs use QEMU 11.1.3, the E9838 `avc-ready` snapshot SHA-256 `5163ebf2377ab64ce44be5e2e3fffe0b4332738b8914ccd09616b98960a21889`, and the same log-only TCG tracer with newly created 4 GiB virtual FAT32 cards. The first run presses Movie twice and removes the virtual card through QMP after stop. The second additionally requests playback, return and power-lever input with the same virtual card attached. Neither trace observes the probed `ExitRec`, `PostRecStop` or destructor entries. The E9838 observer-free control establishes that recording and clean file export succeed without an observer. The limited observations here describe recorded events. They make no claim that unobserved commands block.

The original recorder and queue instructions execute natively in the guest. The known codec HLE supplies codec responses. These observations verify firmware-side request and reply handling under that fixture. Full teardown, native codec completion independent of the model, and the outward consumer of the FeaCore reply remain open. Both M1B ABI grades remain DECOMPILED.

The original [compact receipt](../libmpr-map/fea-stock-lifecycle.json) has SHA-256 `4cb127d9e49571afca29cd8d1e8ea4f1865fc4d6aba9e3e7e0cbbbf961b5514b`. Exact probe arguments and outputs are in the two ignored run directories. Reproduce the capture with the E9838 verified package and the corresponding `trace_lifecycle.py` or `trace_lifecycle_and_playback.py` runner in the ignored `m1b` research directory, using a fresh output directory for each. The verifier accepts the two pinned observations in either order.

```sh
run=artifacts/analysis/libmpr-goal80/m1b
python -m tools.research.libmpr_fea_stock_lifecycle verify \
  "$run/stock-lifecycle-01/trace.jsonl" "$run/stock-lifecycle-02/trace.jsonl"
```
