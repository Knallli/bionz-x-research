# E9816 - Original buffered tkhd and avc1 sample-entry writer contracts

2026-12-11. The ILCE-6400 v2.00 updater's original in-memory box writers emit complete `tkhd` boxes and `stsd` boxes with `avc1` entries. The replays cover a 3:2 display and coded geometry of 1620 × 1080 and 3240 × 2160, stock 1920 × 1080 dimensions, and configured AVC parameter-set lists. Every test uses explicit input records and the original buffered stream operations.

## Inputs

| Input | Identity |
| --- | --- |
| Updater `libmpr.so` | 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| Stock `libc-2.11.2.so` | SHA-256 `bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb` |
| E2749 linked layouts | `0x02000000` and `0x06000000`, linked-set digests `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` and `84b5eb48b995c2f3e327e90a67ecb3f782b0097540d06d9431634036d0da474c` |
| Runtime | Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4 |

## tkhd

The original I/O table initializer at `0x7e8b6c` installs the observed Thumb callbacks at table offsets `+0x08`, `+0x0c`, `+0x2c` and `+0x34`. The first pair selects `0x837d2a` and `0x837c78`, which write and seek the buffered stream through the original `0x856304` and `0x856a6c`. The `0x837238` builder takes I/O table, size-selector pointer and stream in r0 through r2. Its stack arguments are position low/high, descriptor, out-count and accumulation pointer. The proof uses selector word 1 and both zero and nonzero starting offsets.

The original `0x836fa4` payload serializer consumes the descriptor version byte, flags, timestamps, track matrix and the two 16.16 dimension words from `+0x5c/+0x60`. It calls the original byte writers and stock libc routines. The verifier independently packs every expected output byte and checks both result count words, accumulation, cursor and the full surrounding output buffer.

| Track version | Complete box size | Width offset | Height offset |
| --- | ---: | ---: | ---: |
| 0 | 92 bytes | `+0x54` | `+0x58` |
| 1 | 104 bytes | `+0x60` | `+0x64` |

Both versions pass 1620 × 1080 and a fractional 16.16 sentinel pair. The version-1 cases carry timestamps above 32 bits. Missing I/O table, selector or descriptor each causes the original return value 1, no payload call and no write. [E2881](2881-libmpr-tkhd-dimension-offsets.md), [E9568](9568-libmpr-mp4-box-writer-chain.md).

## stsd, avc1 and avcC

The original `0x86f36c` parent takes a node, first entry index, count and stream context in r0 through r3. With the mode at context `+0x50` set to 0, the zero-entry fixture writes only the 16-byte full-box header. Mode 1 writes zero bytes. Mode 2 writes the configured sample entries alone. Mode 3 writes the header and the configured entries in order. The original `0x861de4` list lookup feeds the `0x86f33e` common header and `0x86f1ec` visual body writer through the `vide` dispatch. The visual body pointed to by entry `+0x24` supplies its width and height at `+0x10/+0x12`. The big-endian values appear at `avc1+0x20/+0x22`, measured from the start of the sample entry.

A nonnull `avcC` child at entry `+0x2c` reaches `0x86ea06` at `0x86f478`. The writer reads the constructed sequence and picture parameter-set lists from child `+0x10/+0x18`, updates count fields `+0x0f/+0x14` and emits each selected 16-bit length and payload. The verifier independently assembles and compares the complete wires for zero, one and two sets of each type, plus a two-entry `stsd` case. The tests verify serialization of the supplied records. Encoded picture compatibility and playability would require an original recording with matching coded data. [E2892](2892-visual-sample-entry-dimensions.md).

## Result and reproduction

Fifteen cases at each load base return with authentic callees, preserved AAPCS state, exact output bytes and untouched guards. The verifier refuses unexpected kernel helpers, incomplete returns and mismatched calls. Forward and reverse traversal reproduce the [pinned size and digest ledger](../libmpr-map/mp4-writer-contracts.json), SHA-256 `a76b6304d778cba23b200f006b31c1d81a37fab27707ecd25e46afc1f5b19063`.

This completes the tested M2B `tkhd-stsd-writer-abi` buffered serialization contract. The two original writer families consume supplied descriptors. Separately, E0893 observes the captured-build `tkhd` writer at QEMU clip close, and E0895 verifies 3:2 display metadata on camera. E0894 measures `1920x1080` in the `avc1` entry and SPS of the QEMU clip with `1920x1280` in `tkhd`. Arbitrary native coded dimensions and the runtime `stsd` descriptor path remain open. U-13 remains partial. [E0893](0893-a6400-opengate-a3-live-tkhd-qemu-and-smod-v2.md), [E0894](0894-a6400-opengate-v3-unified-smod-qemu-e2e.md), [E0895](0895-a6400-opengate-v3-4k-wrap-and-5k1-fixes.md).

```sh
python -m tools.research.knowledge_map query tkhd
python -m tools.research.libmpr_mp4_writers
python -m tools.research.libmpr_mp4_writers --reverse
```
