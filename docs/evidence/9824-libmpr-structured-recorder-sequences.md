# E9824 - Original structured MprIfLog recorder sequences

2026-12-11. Twelve exports and their distinct M1A function rows advance from `DECOMPILED` to `SPEC_READY`. The original ILCE-6400 v2.00 library is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The [pinned proof ledger](../libmpr-map/iflog-sequence-contracts.jsonl) records the exact mangled symbols, original VA and extent, control-flow digest, linked images and normalized outcomes. Its SHA-256 is `f820de425080fc5609eb5e7262e4b907dd8475848b3674061f0f4c29b81003d6`.

| Original ELF VA | Export | Observed input contract |
| --- | --- | --- |
| `0x88281a` | `GetMediaId` | Scans five `u32` handles from the original relocated table at `0xcea80c`. Zero entries are skipped. The first matching slot wins, with `0xffff` on a miss. This operation emits zero messages. |
| `0x88299a` | `RecorderCallback` | Formats the low API byte, low ordinal byte, two low argument halfwords and the table-selected media ID. The original tail call writes the selected ID over the fifth outgoing argument. |
| `0x882a78` | `PlayStillMulti` | Reads halfwords at `+0x00` and `+0x0c` and bytes at `+0x04` and `+0x05`. |
| `0x882abc` | `PlayMovie` | Uses the API argument and logs control fields at `+0x00`, `+0x04`, `+0x08`, `+0x1d` and `+0x1e`. Cases cross `0x41000000`, where the group changes from `0xe1` to `0xe2`. |
| `0x882b58` | `PlayStillSingle` | Emits nine ordered records for the supplied still control, including halfword pairs at `+0x12/+0x14` and `+0x16/+0x18`. |
| `0x882bd4` | `WriteStill` | Looks up the handle at `+0x18` before six records of caller-supplied still fields. |
| `0x882c74` | `EncodeStill` | Checks all four argument pointers. An optional group of three records depends on region byte `+0x17`. The enabled group yields sixteen records from supplied region, table and metadata fields. |
| `0x882e04` | `PlayStillSingleByAddress` | Projects the value at `+0x08` to pointer presence and records halfwords at `+0x10`, `+0x14` and `+0x18`. |
| `0x882ea8` | `AudioDecOpen` | Emits eight records from interleaved full words and halfwords. |
| `0x882f2c` | `AudioDecStart` | Emits the word at `+0x00` and the halfwords at `+0x04` and `+0x06`. |
| `0x882f6c` | `EncOpen` | Emits fourteen records spanning input bytes `+0x00` through `+0x4f`. |
| `0x883044` | `EncStart` | Emits eight records spanning input bytes `+0x00` through `+0x2f`. |

## Replay results and limits

Each provider layout at `0x10600000` and `0x14600000` completes 168 cases in each recorder mode and processes 551 original messages per mode. The comparison covers null pointer paths, sparse/duplicate/missing media handles, boundary API values, full original export CFGs and both linear and wrapping ring offsets. Both layouts reproduce byte-identical normalized receipts. Changed expected payload controls fail before consumption. All recorded input buffers retain their guard bytes and the lookup table keeps its supplied values.

E9809 and E9818 establish the original provider closure and the single-message listener. This experiment schedules one original worker iteration after a send and before the next allocation. It preserves the waiting original user context, returns original kernel ioctl status, checks the original allocator's block reuse, and drains the last message at the end of the user call. Positive cases compare every 12-byte payload and every 28-byte ring envelope, the original MMIO counter read, the exact output order and the full ring image. Disabled cases execute the original listener's release path while leaving the ring header and bytes unchanged. The fixtures supply the timer counter, writable table contents and initial ring state. An initial run reached the former syscall budget at the third message. The final bridge sets an explicit per-case bound of three syscalls per expected message and stops before servicing any operation beyond that bound.

These are diagnostic projections from supplied records. Codec execution, camera media discovery, recording lifecycle, and worker scheduling under concurrent producers remain open in this evidence. The repository's standard `SPEC_READY` rule is satisfied for the listed bounded export bodies at both layouts with zero stubbed calls.

## Reproduction

```sh
python -m tools.research.knowledge_map query E9818
python -m tools.research.libmpr_iflog_sequence_contracts verify
python -m tools.research.libmpr_iflog_sequence_contracts verify --reverse-bases
python -m tools.research.libmpr_iflog_sequence_contracts apply
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

The local replay used Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4. The apply command is idempotent and preserves the function denominator.
