# E9817 - Original libmpr object selection and copied diagnostic usage

2026-12-11. The ILCE-6400 2.00 updater `libmpr.so` implements two original contracts for 11 previously LOCATED tags. Six tags come from original selector stores and caller publication of a two-word object. Five usage tags reach the original diagnostic ring through the original ARM `memcpy` provider and the original caller's usage branch.

## Inputs and bounds

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Original `libc.so.6` | SHA-256 `bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

Each original execution is bounded to 50,000 instructions. The replay uses the E9802 guest stack and ring setup and its original diagnostic ring constructors. Original guest calls fault or stop at unsupported boundaries. No emulated camera, physical hardware, command handlers, substituted allocation result or synthetic copy services are used. The recorded caller slices start with declared preallocated guest storage at the register boundary immediately after each original allocation call. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md), [E9814](9814-libmpr-residual-table-diagnostic-output.md).

## Object selection and caller publication

- Original caller `0x767344` supplies type `2`, the storage selector in `r11` and variant from `[r5 + 8]`. `BL` at `0x76734c` enters `0x786a14` with the exact arguments and Thumb return address. The `TBB` table at `0x786a60` maps selectors `2..9`. The original comparison chooses the variant for selector `3`. Out-of-range values take the original generic field.
- Original caller `0x79c13c` supplies type `6`, selector from `[r5 + 4]` and variant `1`. Its `BL` at `0x79c144` reaches the same selector and chooses the original `BGMMMGR` field.
- The verifier observes the original load and the store at `0x786aa0`. It checks the complete guarded object words against the relocated common pointer at `0x786aac` and the selected literal. Original instructions at `0x767350` and `0x79c148` publish the supplied object pointer in owner field `+0xc`. The replay checks every surrounding owner and object word and all eleven original Thumb-pointer reset stores in the declared ELF writable ranges.
- The original nonnull owner branches execute from `0x76733a` and `0x79c132` and skip the constructor. Output fields, guards and reset words keep their initial values in those two cases. Two direct-AAPCS controls with unknown types take the original fallback field. The admitted tags are `AVIMMGR`, `BGMMMGR`, `FLASH`, `NAND`, `SSD` and `USB`.

The 16 caller cases end immediately after the original publication or skip branch. The two direct unknown-type calls return. This contract covers populated object fields and publication. Allocator behavior, later subsystem actions and selector types `1` and `5` in actual callers remain open.

## Diagnostic usage copied into the original caller frame

| Tag | Original caller | `memcpy` call | Copy bytes | Ring bytes, usage / rejection |
| --- | --- | --- | ---: | ---: |
| `LENGTH` | `0x337c30` | `0x337c42` | 34 | 37 / 33 |
| `WP` | `0x337ac4` | `0x337ad6` | 31 | 34 / 33 |
| `cnt` | `0x332454` | `0x33246a` | 40 | 43 / 15 |
| `loopcount` | `0x337fcc` | `0x337fe4` | 37 | 40 / 33 |
| `size` | `0x338208` | `0x33821a` | 36 | 39 / 33 |

The original call sites load their relocated sources and execute ARM PLT entry `0x192410`, which binds original `libc.so.6` `memcpy` at guest `0x112601c0`. An observer checks the exact source, length and return address on entry, then the original return value, every copied byte, and in-frame edge guards at the next original caller instruction. When a destination starts at SP, bytes below SP belong to the callee frame. The verifier checks the trailing in-frame guard in that case.

The original bad-argument usage paths reach `0x3307d8` with the same stack buffer, emit exact content through the original ring, and return a preserved AAPCS frame with value 0. Normal and wrapping cases differ only in the ring start index. Four negative controls clear the original writable index table's selected row. The `cnt` negative uses the original argument parser with three arguments and a nonnumeric requested field. The original copies still run in the negative cases, while the ring receives the distinct original rejection text. Both index pairs, the neighboring ring, and every output buffer byte are checked. The selected row fixture is an otherwise zero guest object, used only to admit the original usage branch.

The source census also found a reference to tag `17` at `0x558e60`. The tag begins 139 bytes beyond the referenced address while the original `0x558e62` copies only 64 bytes. The separately retained original 16-byte-record output replay verified valid selectors and invalid controls, and none of its records contains `17`. This reference earns no grade. The `DISCMMGR`, `ExtDVD`, and `DSCMP4MMGR` loads in selector types `1` and `5` lack an exercised caller supplying those types. Their grades remain unchanged.

## Verification and grade preview

Both traversal orders reproduced all 33 cases, including all 15 exact ring outputs and the original field and guard checks. The output ledger records addresses, lengths, control inputs and digest metadata without firmware string bodies. The quoted grade applies to the scoped use of each tag.

| Shard | LOCATED to SPEC_READY |
| --- | ---: |
| M1A | 1 |
| M9R | 10 |
| Total | 11 |

These tag uses add 0.12400 weighted percentage points with the 998-tag denominator. The plan reads shards and prints candidate moves.

```sh
python -m tools.research.libmpr_selection_output_contracts verify
python -m tools.research.libmpr_selection_output_contracts verify --reverse
python -m tools.research.libmpr_selection_output_contracts plan
```

[The pinned output ledger](../libmpr-map/selection-output-contracts.json) has SHA-256 `3572a15a823700228d4373e273203b8a1e3228073d86e070a0f87015889274c7`.
