# E9842 - Original libmpr MEDIAPRO XML serializers

2026-12-11. The original ILCE-6400 2.00 `libmpr.so` serializes a complete MEDIAPRO Properties document and a complete Material element into its original bounded memory writer. The two serializer entries are `0x90a6a0` and `0x90a9e0`. Positive outputs match an independent byte and XML-field oracle, and the original capacity failure and recovery paths execute on both ELF layouts.

## Identity and scope

| Input | Identity |
| --- | --- |
| Updater `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| ELF target bases | `0x02000000`, `0x06000000` |
| Original libc, allowlisted allocation and helper setup | E9826 pinned linked input and extracted helper template |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

Static original file-facing instruction `0x90750a` calls `0x90a6a0`, passing the renderer from owner `+0x1c`, output descriptor from `+0x20` and a supplied Properties record. Original `0x907b44` passes corresponding owner fields and a Material record to `0x90a9e0`. The verifier checks the actual relocated BL target at each layout. It executes each complete original serializer from its entry with guarded, supplied records and a declared memory descriptor. Subsequent file replacement, filesystem I/O and asynchronous recorder ownership are separate scopes. The E9838 stock output corroborates the MEDIAPRO element hierarchy. E9840 records the separate CLIP XML writer at `0x90f848`. [E9826](9826-libmpr-avc-sample-entry-producer.md), [E9838](9838-libmpr-stock-xavc-muxer-ownership.md), [E9840](9840-libmpr-original-clip-xml-video-layout.md).

## Original Properties and Material serialization

| Entry | Typed inputs and exact results |
| --- | --- |
| `0x90a6a0` | Original `0x90a550` serializes root attributes from namespace `+0`, date `+0x6c`, base URI `+0x84` and version `+0xd8`. The original `0x909dc8` and `0x909df6` predicates govern the System and Attached elements. `0x90a64c` serializes the system ID as uppercase hex from its eight supplied bytes, along with supplied system kind and master version. `0x909fb4` emits a 16-byte uppercase hex media ID, kind and name. The exact document lengths are 99 bytes with no fields, 407 with all supplied fields, 274 with a negative timezone and no Attached element, and 389 with a positive timezone and an unselected base-URI status. The three dates match the independent UTC/offset projections. |
| `0x90a9e0` | Original `0x90a85c` serializes all 17 Material attributes in original order for the full case. The controlled values include file size `0x176543210`, date, four channel/duration/offset numbers, rate fields, and the 32-byte uppercase hex UMID from record `+0x210`. Counts at `+0x244`, `+0x3d4` and `+0x3e0` drive the original Component, Proxy and RelevantInfo loops. The full record contains two Component children, one Proxy and one RelevantInfo in order and occupies 703 bytes. The alternate record occupies 436 bytes with a different 64-bit size, signed-timezone date, changed aspect and frame rate, duration `0x80000000`, offset `0xffffffff`, three omitted status-2 fields and one RelevantInfo. The empty original Material element occupies 27 bytes. |

The fixture's string fields carry a separate state and byte count. Original accessors format the supplied numeric, date and binary fields. The verifier compares the entire byte result against independently assembled markup, then parses the XML and checks the exact attributes and child order. It also checks each original successful append source before the real copy, the number of copies through `0x908372`, all input and output guards, the untouched trailing buffer and the final cursor.

## Bounded writer and error return

The original append routine `0x908358` reads capacity, destination pointer and cursor at descriptor offsets `+0`, `+4` and `+8`. An append larger than the available extent sets the original byte at `+0xc` and performs no partial copy. Both serializers return status 13 when this byte is set. Zero capacity leaves the entire guarded destination untouched. The short Properties capacity is 40 bytes and preserves the 39-byte declaration already emitted. The short Material capacity is 19 bytes and preserves its first 18 bytes. All later attempted appends stop at the latched byte.

Both complete outputs succeed with exact-fit capacity from cursor 13 while preserving the original 13-byte prefix. The short-capacity tests enlarge the descriptor capacity and execute the original writer again. The error remains latched and the cursor and emitted prefix stay unchanged. Original reset `0x90834c` clears cursor and error, after which the complete serializer succeeds in the same declared destination. No original field fixture or guard changes.

## Verification

The verifier reproduces 13 cases on each of the two layouts in either traversal direction. Its XML inputs are synthetic field values, while formatting, byte copies, optional-field decisions, output status and reset are owned by original code. The receipt contains output hashes and field counts without copied firmware extracts. No physical device or filesystem I/O is part of the proof. The in-memory evidence leaves the broad M2E ABI grade unchanged.

```sh
python -m tools.research.libmpr_media_profile_writer verify
python -m tools.research.libmpr_media_profile_writer verify --reverse
```

[The pinned output ledger](../libmpr-map/media-profile-output-contracts.jsonl) has SHA-256 `4a1ed35521e3f69a00dd9165f99f8ebf54755fff2573d3b1c7ab581afbdfda29`.
