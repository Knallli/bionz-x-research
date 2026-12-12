# E9826 - Original MP4 AVC sample-entry construction and sizing

2026-12-11. The stock ILCE-6400 v2.00 updater `libmpr.so` builds an `avc1` entry from a supplied geometry descriptor and generates its `avcC` child from separately supplied AVC configuration and SPS/PPS records. The original size pass updates all three nested box sizes. The existing E9816 buffered writer consumes those same guest-created objects. Four complete original replays per layout reproduce a byte oracle for every output byte, with all output buffer guards preserved.

## Identities and fixture

- `nflasha15_unpacked/lib/libmpr.so` is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The replay inherits the E9816 verified original linked-image loader and build-specific provider pins. Load bases `0x02000000` and `0x06000000` have linked-set digests `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` and `84b5eb48b995c2f3e327e90a67ecb3f782b0097540d06d9431634036d0da474c`.
- Allocation runs through the actual libmpr allocation wrapper `0x861570`, libstdc++ `operator new[](unsigned int)`, stock libc 2.11.2 `malloc` and the real ARM atomic helpers. The fixture runs libc's original arena initialization branch at libc VA `0x57b58`, then declares a `0x20000`-byte contiguous RW guest heap at `0x09000000` as the allocator's current top chunk. Arena VA `0xf7230`, its top pointer at `+0x30` and system-memory words `+0x444/+0x448`, the TP-relative current-arena slot, and the zero initial `__malloc_hook` are supplied post-initialization state. The original stock library owns the subsequent allocations and memory writes. The genuine E0016 kernel helper template is pinned by kernel SHA-256 `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` and 160-byte template SHA-256 `f9e6a6128970c915c1b372dbeb16ebed77e032b9be042e21f1540c466d5f4297`. The observed allocation operations execute the helper at `0xffff0fc0` and its tail barrier at `0xffff0fa0`. Each call runs under the same fail-closed invalid memory, unsupported import and syscall boundaries as E9816, with a 90,000-instruction ceiling and an AAPCS return check. Scratch, staged track, AVC inputs, empty diagnostic records and output buffer are explicit guest data.
- The harness runs on Python 3.15.2, Unicorn 2.1.4, Capstone 5.0.7 and pyelftools 0.33. The verifier reads the compressor label from the pinned local image at `0xb1cc64` through the relocated literal at `0x870ae4`. Original `strncpy` at `0x870ab4` writes it to the buffered visual input. The original copy at `0x8709da` writes the length-prefixed label to visual `+0x22`. No label text is stored in the ledger.

## Original producer chain

All libmpr addresses are updater ELF virtual addresses. Buffer and file offsets are byte offsets from the start of their named records.

| Stage | Input and original effect |
| --- | --- |
| Geometry wrapper `0x8582a0` → `0x870a74` → `0x870a34` → `0x870940` | `r0=track`, `r1=0x14`-byte source, `r2=output entry-pointer word`. Source `+0x0` is the `avc1` FourCC word, `+0x04` the data-reference pointer, `+0x08/+0x0a` two LE `u16` dimensions, `+0x0c/+0x10` 32-bit horizontal and vertical resolution words. `0x870a74` stages dimensions at local frame `+0x18/+0x1a` and requests mode 5. The track is admitted if handler at `+0xd8` is `vide`. `0x870940` allocates a `0x3c` entry and `0x48` visual descriptor, writes dimensions to visual `+0x10/+0x12` at `0x87099e/0x8709a2`, writes visual pointer at entry `+0x24` and appends the entry to the `stsd` node at track `+0x1a8`. The node count is at `+0x0c` and its first entry pointer at `+0x10`; the first entry is also recorded at track `+0x2a0`. The data-reference index is read from the pointed input at `+0x10` and becomes wire entry `+0x0e`. E2894 had staged the instruction windows only. |
| AVC configuration `0x870c14` | `r0=entry`, `r1=4`-byte `{profile, compatibility, level, lengthSizeMinusOne}`. The routine compares entry `+0x04` with `avc1`. For an initially null child it allocates an original `avcC` record and two original growable 8-byte-element lists with growth capacity 5. It attaches the child at entry `+0x2c`. The four input bytes become child `+0x09..+0x0b` and `+0x0d`. Valid selectors 0, 1 and 3 update those four offsets on an existing child. Reserved selector 2 and out-of-range selector 4 return 6 with unchanged child bytes. |
| SPS `0x870cd8`, PPS `0x870d68` | `r0=entry`, `r1=positive byte length in the tested cases`, `r2=NAL buffer`. Both allocate and copy payload bytes, then pass an 8-byte `{u16 length, padding, pointer}` record to original append `0x859118`. SPS list is child `+0x10`, count mirror `+0x0f`. PPS list is child `+0x18`, count mirror `+0x14`. The test overwrites source payloads after each append and full output still contains their original values. An absent child returns `0x2003`. At SPS 31 and PPS 255, the original count-limit guard returns `0x0e` before allocation and preserves the child. These count-limit controls set the mirror count directly and therefore verify the guard, which is independent of vector contents. |
| Original sizing `0x85b4ac` → `0x85b436` | `r0=stsd`, `r1=zero-based first entry`, `r2=entry count`. The real linked-list lookup selects entries, the `vide` body starts at 86 bytes including the entry header, and the `avcC` base starts at 15. The routine enumerates both parameter lists, adds each `2 + NAL length` and stores child, entry and `stsd` sizes to offset 0 of each record. `stsd` adds its 16-byte full-box header. The verifier compares these three original size words before the writer starts. |
| Original serialization `0x86f36c` → `0x86f33e`, `0x86f1ec`, `0x86ea06` | Mode 3 selects the complete `stsd` wire. Coded width and height land at `avc1+0x20/+0x22` big-endian. `avcC` encodes the supplied profile/compatibility/level, the NAL length-field selector and SPS/PPS list counts, then each list's ordered big-endian lengths and original payload copies. |

## Replay results and limits

| Width × height | SPS/PPS count | stsd bytes | SHA-256 |
| --- | ---: | ---: | --- |
| 1920 × 1080 | 0/0 | 117 | `b332ab65194f909c02c29f1d39da99456a7e91cec950388acfe870e88e0cfc79` |
| 1620 × 1080 | 1/1 | 129 | `e4f4d5210964ccd20f258faa23e9efaacff13caa70d47a85e702e91f03a29f4f` |
| 3240 × 2160 | 2/2 | 140 | `03c0acf1224d78117db197304dbc47852b3382954efc7e30021bfefb1c24d4e0` |
| `0x8123 × 0xabcd` | 1/2 | 127 | `4611f880d76c8343083762d41ef514490f5a5b4107fa4d29e17ca1ca9a51424d` |

The other 12 cases at each base exercise existing configuration update, invalid selector, absent or wrong geometry inputs, absent AVC configuration and maximum parameter-set guards. The null wrapper track, non-video handler and missing data reference return `4`, `0x100f` and `0x1006` respectively, before allocation or writing the descriptor output.

Each original positive case reaches the original buffered writer return with preserved SP and callee-saved registers. The verifier stages no final output sizes. The initial prototype with host-sized records is retained as `producer-first.json`; the final original size pass supersedes that receipt. The E9816 pipeline serializer expected outputs and current AVC test bytes are constructed local fixtures. Their validity as coded pictures, the origin of geometry and SPS/PPS in the stock recorder, and the recorder's runtime reachability of these APIs are open. The complete individual function grades stay as recorded in their existing ledgers because the fixtures cover the AVC descriptor pipeline, including interior entry `0x870d68`, with other FourCCs and allocator failure paths outside this evidence. A local scan found no Thumb direct `BL` or `BLX` or matching `R_ARM_RELATIVE` word for `0x870c14`, `0x870cd8` or `0x870d68`. Thumb `B.W` tails and indirect dispatch remain outside that scan. The experiment supplies the geometry and NALs independently, so it establishes packaging without inferring geometry from a sequence parameter set.

## Reproduction

```sh
python -m tools.research.knowledge_map query E9816
python -m tools.research.libmpr_avc_entry_producer verify
python -m tools.research.libmpr_avc_entry_producer verify --reverse
```

The [pinned receipt](../libmpr-map/avc-entry-producer-contracts.json) records result sizes, digests and original instruction counts. Fresh-process forward and reverse receipts match exactly, SHA-256 `30a791a39a52b6f712b3a6a0e0e61b142b77afc2fb2a0a36a99ffcfe54a6bc94`.
