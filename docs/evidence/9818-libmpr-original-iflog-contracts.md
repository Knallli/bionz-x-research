# E9818 - Original MprIfLog payload and recorder contracts

2026-12-11. Thirty-four original ILCE-6400 v2.00 `MprIfLog` exports return through the original userspace logger and stock kernel drivers. Each group replays with the declared kernel recorder enabled and disabled. All 604 reachable own instruction starts match the independent recursive Capstone decode in each mode. The grade covers those exact exported function extents and their configured recorder contracts.

## Pinned inputs and original execution

The ILCE-6400 image is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The two rebased libObj.so closure layouts retain the E2749 binding order. Their linked-set SHA-256 values are `16c395a2049a9ffddfa2a45a0faf2cf9f105819f4b2b21887bd9c1528e7b0b37` and `2b581bd72ff4b4909909741090147cc5715492879363c9c072e087b927c7ae60`. The actual libmpr.so bases are `0x10600000` and `0x14600000`. The ledger header records the pinned stock kernel, UIPC, ulogio and utimer input digests from E9809. The host used Python 3.15.2, Unicorn 2.1.4 and Capstone 5.0.9.

The E9809 driver bridge boots the original pool initializer from the declared shared arena, registers the original timer provider and admits the same bounded ioctl namespace. The original Thumb logger at ELF VA `0x6cec64` allocates 44 bytes with queue `0x008f013a`, invokes original utimer through `0x00910042`, writes a 12-byte type-2, ID-0x3c payload, and sends it through the original UIPC IOCTL. The original kernel worker dequeues and frees each block. The test allocates again through the original user API and verifies the same block address, then frees it through the original API. E9809's virtual descriptor ownership, user/kernel range checks, syscall instruction check and original return propagation remain in use.

Each case declares an empty, guard-filled ring and caller-owned stack and data. A stock MMIO read at kernel VA `0x6012571c` consumes the single fixture counter word at `0xf240350c`. Both timer result words and the stored 64-bit timestamp must equal the independent expected counter plus `0x1234`. Clock and shared allocator state persist through cases. The fixture toggles the logger enable word loaded by the original ulogio handler. When enabled, the original writer produces exactly 28 bytes, with correct indices and untouched bytes, at a normal cursor and near ring wrap. When disabled, the original handler receives and frees the message and the whole ring and header remain byte-identical. No result or application state is injected at a function return.

## Typed output and coverage

| Export cohort | Rows | Cases per recorder mode and load layout |
| --- | ---: | ---: |
| `AsyncApiCall` overloads | 15 | 75 |
| `SyncApiCall` overloads | 11 | 55 |
| Initialization area and media selection, self-check, async event, bool flags and structured entry ID | 8 | 104 |
| Total | 34 | 234 |

The typed payload oracle is independent of Unicorn outcomes. It constructs six little-endian halfwords from the verified group/command class, low byte of the API ID, ordinal, up to three projections and the modulo-65536 sum. Async split threshold `0x41000000` and sync threshold `0x20000000` select the group on both sides. The oracle compares signed ABI halfwords, unsigned halfwords, true/false bytes, null and non-null pointer presence, and one 32-bit split across two fields. Caller arguments include typed stack words and protected structured input. The eight special cases additionally exercise all 33 area cells at original immutable table VA `0xb321c4` and out-of-range keys, all four media bits and priority combinations, E1/E2 event threshold `0x41007fff`, all eight boolean combinations and the entry-ID fields at `+0`, `+4`, `+8`, `+0xc`. The verifier rejects a deliberately altered expected payload once per export and recorder mode.

Both mode receipts agree across the two actual load bases. The linked user code is bounded by the E9809 instruction and SVC budgets. Live index rows prove identical nominal ELF function sizes and neither competing export aliases nor nested index starts. All 34 export symbols and their 34 corresponding complete function rows belong to M1A. Promote them from DECOMPILED to SPEC_READY, preserving prior evidence, for `0.10092422` weighted percentage points. The existing 13 SPEC_READY MprIfLog exports and 12 other DECOMPILED MprIfLog exports are outside this batch.

The configured successful kernel allocation and timer path and original disabled-recorder state are verified here. Allocation fallback and urgent transport, POSIX printing, process startup, wide recipient scheduling, media-ID registration and the multi-record MprIfLog operations remain open. Local exploratory receipts preserve the timer rollover mismatch from a nonmonotonic sequence and the persistent full-ring mismatch from reusing a bounded recorder beyond the declared case. This proof declares an empty ring for each operation, verifies wrap within that operation, and keeps the original timer and allocator state live.

## Reproduce

From the repository root with the pre-existing input tree and ignored SQLite index.

```bash
python -m tools.research.libmpr_iflog_contracts verify
python -m tools.research.libmpr_iflog_contracts verify --reverse-bases
python -m tools.research.libmpr_original_logger verify
python -m unittest tests.test_guest_uipc tests.test_libmpr_abi_replay tests.test_libmpr_process_scope tests.test_libmpr_phase0 tests.test_elf_linked_specs -q
```

The [original IFLOG ledger](../libmpr-map/iflog-contracts.jsonl) is pinned at SHA-256 `b703d69b71a60eee92ccc6fa44b592bbca65edb1eea2ee2e3ead1628f9a45269`. It stores ELF addresses and symbol identities, counts, and normalized body and outcome hashes. A changed row count is rejected before replay.
