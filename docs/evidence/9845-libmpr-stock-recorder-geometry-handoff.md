# E9845 - Stock track and AVC description geometry handoff

2026-12-11. The original ILCE-6400 v2.00 stock recorder reads the same 1920×1080 fields to create the MP4 video track and its first AVC sample entry. The stock SPS path reaches the recorder through `0x921468`, which is independent of the alternative SPS facade surveyed in E9830. Separate original Thumb replays show that the video track uses independent coded and display fields. A supplied coded width of 1440 produces display width 1920 in this projection.

## Identities and stock observation

The updater `libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. All addresses below are updater ELF VAs. The headless run used E9838's packaged QEMU 11.1.3, the same modeled encoder, the pinned `avc-ready` snapshot SHA-256 `5163ebf2377ab64ce44be5e2e3fffe0b4332738b8914ccd09616b98960a21889`, original library at runtime base `0x06d00000`, a fresh virtual SD image and the existing TCG observer. Networking was disabled. The original MP4 closed at 4,197,841 bytes with SHA-256 `20d6bb3975d9db0b646b7c0000b1c8a0fa5b2255c60a66045b2ed796c2875991`. ffprobe reports H.264, 1920×1080, and 60000/1001. The trace SHA-256 is `a4408ad5ff06537ff52c89eab98d61151f89a57bf35f0926c84ec7140c107028`. [E9838](9838-libmpr-stock-xavc-muxer-ownership.md).

| Observation | Original route and result |
| --- | --- |
| Track construction | `0x7e3786` calls `0x7d8f58` with recorder object `0x237d57a0`. The observed object carries u16 `(1920,1080)` at `+0x64/+0x66`. The trace observes the initial reads at `0x7d92c2`, coded stores at `0x7d9356` and display preparation at `0x7d9830`. |
| Native track handoff | At `0x7d985a`, the original code calls `0x7eaa1c` with MP4 handle `0x0028fa00`, descriptor `recorder+0x2310` and outgoing index pointer `recorder+0x20`. A captured descriptor tail confirms 1920 and 1080 with zero fractional halves. |
| SPS route | The original AVC branch at `0x921494` calls `0x7e3a4c`, which selects the underlying recorder and calls `0x7dad3c` at `0x7e3a7a`. The SPS arrives with positive length 21 and selector zero. The same recorder object reaches `0x7da708` from `0x7dae5a`. |
| Native AVC handoff | The same recorder still carries `(1920,1080)` at `+0x64/+0x66`. At `0x7dab30` the original sample-description call uses the same MP4 handle as track creation, track index 1 and a kind-2 template with `(1920,1080)` at `+8/+0xa`. Configuration and SPS list insertion at `0x7dab6c` and `0x7dac88` use the same handle. |

The encoder handoff at `0x35f450` also executes once. This capture has zero hits at the separately probed `MprLibCore::EncOpen` `0x87fab0`. The trace establishes the shared recorder fields and native handle. The first producer of those fields, their relationship to the original encoder parameters and the corresponding captured-build function remain open.

## Original coded and display projections

`0x7d92c2..0x7d92dc` reads the supplied original recorder geometry and spills height at frame `+0x30`. It computes the display width in `r8` as fixed-point `u16_width << 16`, with special case width 1440 giving `0x07800000` (1920.0). `0x7d9346..0x7d935a` reads the same original input and writes the unscaled coded dimensions at recorder `+0x2308/+0x230a`. `0x7d9818..0x7d985a` fills the integer and fractional halves of the display dimensions at recorder `+0x2354..+0x235b` and prepares the original track call. These ranges share the same guarded records and live display register and enter independently at documented cuts.

| Supplied source record | Coded fields | Display fields |
| --- | --- | --- |
| 1440×1080 | 1440×1080 | 1920×1080 |
| 1920×1080 | 1920×1080 | 1920×1080 |
| 1620×1080 | 1620×1080 | 1620×1080 |
| 3240×2160 | 3240×2160 | 3240×2160 |
| `0x8001`×`0x9123` | `0x8001`×`0x9123` | `0x8001`×`0x9123` |
| 0×0 | 0×0 | 0×0 |

Both layouts reproduce the exact code traces, original record bytes, output fields and outgoing register arguments for all six cases. These static cuts end before the original track call. Passing supplied 1620 or 3240 through the projection does not reach sample-entry creation. The separate original AVC width gate rejects both, as recorded in E9830. This scoped evidence leaves the enclosing routine's grade unchanged. [E9830](9830-libmpr-record-side-avc-stbl.md).

## Verification

```sh
python -m tools.research.knowledge_map query 0x7da708
python -m tools.research.libmpr_recorder_geometry verify
run=artifacts/analysis/libmpr-goal80/e9845/stock-geometry-trace
python -m tools.research.libmpr_recorder_geometry verify --reverse \
  --trace "$run/trace.jsonl" --clip "$run/export/PRIVATE/M4ROOT/CLIP/C0001.MP4"
```

The stock observation used the local `artifacts/analysis/libmpr-goal80/e9845/trace_record_geometry.py` QEMU runner with the E9838 hashed snapshot, package, logger and observer. The join above checks the exact trace and MP4 identities, decoded geometry, original caller links and common MP4 handle. The raw firmware-generated output and observations remain in the ignored tree. The [pinned projection ledger](../libmpr-map/recorder-geometry-contracts.jsonl) is SHA-256 `d036f52ba13ca64a7603d0018904bd8ece2f518685628a162f2dce637df17e59`.
