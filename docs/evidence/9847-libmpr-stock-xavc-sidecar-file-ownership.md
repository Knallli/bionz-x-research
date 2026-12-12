# E9847 - Original standard XAVC CLIP and MEDIAPRO file ownership

2026-12-11. Stock ILCE-6400 v2.00 wrote both `PRIVATE/M4ROOT/CLIP/C0001M01.XML` and `PRIVATE/M4ROOT/MEDIAPRO.XML` during a completed recording in isolated QEMU. The original CLIP lower file provider received the exact 1,424 bytes emitted by its original serializer, transferred all 1,424 bytes, and then closed the pathname's handle. Five successful original MEDIAPRO transfers reconstruct every byte of the final 789-byte file. Independent FAT export and XML parsing agreed with both original file histories. E9840 and E9842 establish controlled in-memory XML serialization coverage for the same writer family.

## Identity and run boundary

The E9838 observer-free `avc-ready` snapshot has SHA-256 `5163ebf2377ab64ce44be5e2e3fffe0b4332738b8914ccd09616b98960a21889`. Its stock `libmpr.so` SHA-256 is `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`, `/usr/lib/libmpr.so` inode 14207, and zero file-offset runtime load base `0x06d00000`. The stock partition SHA-256 is `0e9b19144b021d8b1b1908554a7ac9cdc6f8b9599eeeb1d53118b8832a296e56`. QEMU, manifest, native WBI logger and read-only TCG tracer identities match [E9838](9838-libmpr-stock-xavc-muxer-ownership.md). Their SHA-256 values are `0d749026d3f13fc131bb69837eb2df2f488a403e19bf13df558bfba02c66d441`, `bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148`, `a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44`, and `926f14bbb07f81553d043f9dfc09d8c43c137c9cde6b5a4490c72e7285702173`, respectively.

Each run resumed a disposable snapshot overlay, inserted a fresh private virtual FAT32 card, completed original stock database repair, recorded a clip, and ejected the virtual card before export. The bounded TCG recorder read guest registers and at most 2,048 contiguous bytes for each selected XML buffer. The run used `-nic none`, no gdbstub, and no guest code changes, forced return, or fabricated file-provider reply. The harness limits execution to 220 wall-clock seconds and has no physical-device access. Raw XML, guest byte captures and virtual card data stay in ignored analysis output.

## CLIP ownership

The runtime vtables at ELF VAs `0xb69aa0`, `0xb684b8`, `0xb685e0`, and `0xb5f3e0` resolve through the original ELF typeinfo relocations to `xavcIfo_DbSequencer`, `xavcIfo_M4MainNRTMeta`, `xavcIfo_M4MainNRTMetaParser`, and `xavcIfo_FileAcsr`. The original sequence is:

| Original code | Observed handoff |
| --- | --- |
| `0x918f9c → 0x90d7ae → 0x90f848` | Sequencer, facade, serializer. Caller observed the original allocated pointer and explicit 1,424-byte length. |
| `0x90f550`, `0x90f57c`, `0x6c64a8 → 0x49cb0c` | Original parser opened the CLIP path with mode `6`, received status `0` and a nonzero file handle. |
| `0x90f5d2`, `0x6c629c → 0x49d594`, return `0x90f5d4` | The same handle received the original allocated pointer and exact 1,424 bytes. Both upper and lower sources match the exported file. Status `0` and the transferred-count output reported 1,424 bytes. |
| `0x90f61c`, `0x6c63d8 → 0x499030`, return `0x90f61e` | Original close received the same handle. Status `0`, handle field cleared, and original file writer returned `0`. |

## MEDIAPRO ownership

Observed parser-state vtables `0xb65a80` and `0xb65980` identify `xavcIfo_MediaProfileParserImpl` unload/create and loaded update paths. The original create entry `0x9074cc` opened `MEDIAPRO.XML` in mode `6`, executed the Properties call at `0x90750a` to `0x90a6a0`, and closed its original handle at `0x90757e`, with status `0` and a cleared handle. The later mode-`3` open resolved the same pathname. The material writer `0x907a98` called `0x90a9e0` at `0x907b44` and returned from that serializer with status `0`. Its owner used the original suffix-preserving patch writer at `0x907914` and final flush call at `0x907c18`.

The original write buffer `0x906d7c` called seek through `0x6c618c` and write through `0x6c623c`, whose file-facing provider was `0x49d54c`. Each lower call received its owning `xavcIfo_FileAcsr` context and the exact handle opened for the named path. Successful seek/write pairs transferred 406 bytes at offset 0, 41 at 389, 387 at 401, 1 at 788, and 26 at 120, in that order. Every transferred-count output matched its supplied length. Applying the writes in order, preserving overlap, reproduced the entire FAT-exported file. The trace observes creation close and identifies the update handle through each call and flush. Closure of the specific material update handle remains open.

Independent XML parsing compared the CLIP target material identifier and duration to the profile's material identifier and duration. It checked the profile links to the MP4, CLIP and thumbnail paths, the Properties/System/Attached elements, and matched `1920×1080`, `59.94p` and `16:9`. Two complete provider traces reproduced both entire files and verified the same transfer lengths, original handles and close observations. The initial observer run and the intermediate provider-discovery run also reproduced both complete sidecars. Dynamics varied across runs, so byte equality is measured against each run's own original lower-provider output and exported file. The full trace SHA-256 is `1bdefbd085981f047440bcc26cb186c86482a4efaa192a77a90680db92667a68`, with 404 events. CLIP SHA-256 is `cbd3381bbf23c464073bea468ca143fbc8d9162af4377a9899d24d3d49dbc71a`. MEDIAPRO SHA-256 is `fc6e173f9a252fe176a807999e84582b273f993d859743934fa414dc4f5b94e6`.

The fresh full-provider repeat also has 404 events, trace SHA-256 `baabf7e3439ce261920c7382031f286713725bd3cf76d3c0e184e6a05c4bc685`. Its CLIP SHA-256 is `d99d0b94e375acc4c7519d0f3918cc58680b2d025bbf4f5bd84fa52eb5df74d6`, and its MEDIAPRO SHA-256 is `461042e785ee7c0d1f9435297110d0db9acc496954c463e3ca1882b55a22658d`. Both complete traces reported 60 frames.

## Original failure paths

Fresh bounded replay tested five original rejection paths twice and repeated them in reverse order. Each fixture preserved the guarded caller state and returned through original instructions before any file provider call:

| Original entry | Fixture | Return |
| --- | --- | --- |
| `0x90f550` | CLIP pending buffer at owner `+0x88` absent. Original diagnostic context constructed with output disabled. | `2` |
| `0x918f9c` | CLIP sequencer state at `+4` is `1`, where ready state is `2`. | `0xb0100006` |
| `0x907a98` | Insert index exceeds available count. | `0x67` |
| `0x907a98` | Insert index exceeds original `0x3a95` ceiling, with the supplied count set above it. | `0x67` |
| `0x907a98` | Table flag at `+0xecb0` is set and index is zero. | `0x67` |

The invalid CLIP sequencer state additionally reached the E9809 original OSAL allocator, original timestamp service and original logger send. The original kernel listener consumed the 12-byte diagnostic with the expected 16-byte envelope and recycled the block. The independent expected record SHA-256 is `20f0d226b1489888d3a616d5b9b93126ea8d3d65ed2a246256edc40c689fc3fa`. The constructed text console uses the original context constructor with emission disabled. The prior uninitialized console attempts are retained as stops at the original `0x7cb0c4` context field read. The fixture changed only the declared guest data. It did not supply a successful filesystem reply.

The exact scoped contract covers the stock standard XAVC file-writing path and its tested caller-state rejections. Provider open/write/close error handling, the last MEDIAPRO update handle teardown, other recording modes, read/update ownership by `MMgrMp4IfoAcsr`, and the rest of the IFO/chapter contract remain open. No `ifo-metadata-abi` grade change is proposed.

## Reproduction

Run from the repository root with the E9838 QEMU, logger, plugin and firmware inputs and the same per-command filesystem-tool PATH. Use a fresh output directory for each run.

```sh
py=/Users/teurus/projects/bionz-x-research/.venv/bin/python
proof=artifacts/analysis/libmpr-goal80/e9847
mux=artifacts/analysis/libmpr-goal80/mp4-multiplex
qemu=/Users/teurus/projects/bionz-x-a6400-sensor-to-memory/artifacts/analysis/dfeout-qemu-8143
A6400_QEMU_DIR="$qemu/src" PYTHONPATH=. "$py" "$proof/trace_metadata_full.py" \
  "$mux/stock-avc-ready-pinned/identity.json" "$proof/new-stock-sidecar-run" \
  "$qemu/data" "$qemu/ulogio-wbi.bin" "$mux/tcg_trace.dylib"
"$py" -m tools.research.libmpr_xavc_sidecar_rejections
"$py" -m tools.research.libmpr_xavc_sidecar_trace "$proof/stock-sidecars-full-trace" "$proof/stock-sidecars-full-repeat"
```

The four capture receipts, exact reconstruction, original rejection results, replay scripts and static address notes are under `artifacts/analysis/libmpr-goal80/e9847/`. The [four-run reconciled ledger](../libmpr-map/xavc-stock-sidecar-receipts.json) SHA-256 is `1767fa4b064b6b0a071ea8b32ac8787a55ed7651623417cf812136c2c0306c5d`. The [negative replay ledger](../libmpr-map/xavc-stock-sidecar-rejections.json) SHA-256 is `bf669c91ed855a052e64d39ca379312fbc595cd942916a43fd0dcbf7247009cf`.
