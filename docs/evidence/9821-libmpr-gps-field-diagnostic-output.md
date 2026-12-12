# E9821 - Original libmpr GPS field diagnostic output

2026-12-11. The ILCE-6400 2.00 updater `libmpr.so` emits ten previously LOCATED M9R tags from the original GPS field formatter at `0x637940`. Original code reads the supplied guest record, selects the relocated literals, formats numeric fields and writes exact bytes into the configured diagnostic ring. The direct original entry returns with its callee-saved registers and stack pointer preserved.

## Inputs and boundary

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

The offline experiment begins directly at `0x637940` with the constructed record pointer in `r0`. The E9802 original ring and context constructors provide the configured output path. `0x638324` emits a string, `0x6383e0` emits a string and line ending, and the original decimal and hexadecimal helpers emit the number fields. The verifier derives the byte oracle from the decoded literals, input field values and number rules. It observes the actual pointer passed at every selected join, checks the complete ring and adjacent ring, and compares both index pairs and the guarded input record. The instruction limit is 500,000 per case. Calls to unsupported imports or kernel helpers, invalid memory and instruction limits stop the run. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md).

Three original callers pass local output records at `0x637e7c`, `0x637f76` and `0x638054` after original metadata acquisition. The replay covers the formatter's supplied-record ABI. Its callers' acquisition paths and physical GPS behavior remain open.

## Exact record fixture

The guest record has 0xc0 bytes and eight guard bytes on either side. The zero-filled baseline changes only as specified here. Words and halfwords are little-endian.

- `+0x10`, `+0x14` are `0x9abcdef0`, `0x12345678`. The helper prints the latter first. Halfword `+0x54` is 45. Bytes `+0x56` and `+0x57` are 6 and 7.
- Successive positive multiples of 19 fill 18 unsigned halfwords at `+0x30`, `+0x32`, `+0x34`, `+0x36`, `+0x38`, `+0x3a`, `+0x40`, `+0x42`, `+0x44`, `+0x46`, `+0x48`, `+0x4a`, `+0x74`, `+0x76`, `+0x7c`, `+0x7e`, `+0x84`, `+0x86` in that order.
- Presence bytes at `+0x19`, `+0x1a`, `+0x1e`, `+0x1f`, `+0x21`, `+0x22`, `+0x23` are all 1 in the positive cases. Their corresponding selectors are the words at `+0x2c`, `+0x3c`, `+0x64`, `+0x68`, `+0x70`, `+0x78`, `+0x80`.
- The primary case uses seven zero selectors. The second positive case changes `+0x68` to 1. The third changes `+0x70` to 1. The fourth sets the seven selectors to 1 through 7 in order, selecting `SPEED_REF_N` at `+0x70=5`. Each configuration runs at position zero and two bytes before the end of the output ring.
- The missing-field case clears all seven presence bytes and sets all seven selector words to 1. The output-disabled case uses the primary fixture and clears the original context gate in the writable object reached through literal `0x638338`.

## Original selection and output

| Tag | Presence and selector | Original literal load | Original emission join |
| --- | --- | --- | --- |
| `LATITUDE_REF_N` | `+0x19`, `+0x2c=0` | `0x6379b8` | `0x6379be` |
| `LATITUDE_REF_E` | `+0x1a`, `+0x3c=0` | `0x637a24` | `0x637a2a` |
| `GPS_STATUS_A` | `+0x1e`, `+0x64=0` | `0x637b86` | `0x637b90` |
| `GPS_MEASURE_MODE_2` | `+0x1f`, `+0x68=0` | `0x637ba8` | `0x637bb2` |
| `GPS_MEASURE_MODE_3` | `+0x1f`, `+0x68=1` | `0x637bac` | `0x637bb2` |
| `SPEED_REF_K` | `+0x21`, `+0x70=0` | `0x637c7c` | `0x637c88` |
| `SPEED_REF_M` | `+0x21`, `+0x70=1` | `0x637c84` | `0x637c88` |
| `SPEED_REF_N` | `+0x21`, `+0x70=5` | `0x637c86` | `0x637c88` |
| `TRACK_REF_T` | `+0x22`, `+0x78=0` | `0x637cc4` | `0x637cca` |
| `IMG_DIRECTION_REF_T` | `+0x23`, `+0x80=0` | `0x637d08` | `0x637d0e` |

Each original positive case emits 672 exact bytes. When presence is clear, the original formatter emits 488 bytes with zero selected tags. With output disabled, seven field selections still reach the original joins and zero bytes reach the ring. All ten cases returned in both traversal orders with identical output receipts and unchanged input guards. The ledger contains addresses, lengths, SHA-256 digests and indexed tag names.

The ten M9R tag uses move from LOCATED to SPEC_READY, adding 0.11273 weighted percentage points at the 998-tag denominator. The plan reads shards and prints candidate moves.

```sh
python -m tools.research.libmpr_gps_output_contracts verify
python -m tools.research.libmpr_gps_output_contracts verify --reverse
python -m tools.research.libmpr_gps_output_contracts plan
```

[The pinned output ledger](../libmpr-map/gps-output-contracts.json) preserves the original two-order receipt at SHA-256 `4adf2261e0e42ad29394d18a2390847fa751ed99393fd08c5702071cf90da693`.
