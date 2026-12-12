# E9843 - Original XAVC record event dispatch and bounded native box I/O

2026-12-11. The updater `libmpr.so` identity remains the E2740 SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`, 12,740,352 bytes, ILCE-6400 v2.00. ELF addresses below are updater virtual addresses without the runtime base. E9838 is the separate original QEMU graph and constructor observation. E9830 and E9826 cover the recorder geometry and pure sample entry stages.

## Isolated original callback

`0x374b70` is an anonymous M9R `.ARM.exidx` entry. The next entry is `0x374c20`. Thumb code from `0x374b70` through the final `pop.w` at `0x374c08` spans 156 bytes and 56 instructions. Five relocated words at `0x374c0c` through `0x374c1c` point to original diagnostics. The original 176-byte ELF span SHA-256 is `5652ef2ddc567e3b540ad747837b02146143434b080980a12c13ee15abed4280`. The 156-byte code SHA-256 `6c2314c04e5f0f48ee148fccd9e52bfa45518f7c26ed0b0e0d832d63075fc666` matches the existing bounded P-code ledger. The two linked layouts at `0x02000000` and `0x06000000` also resolve the same literal RVAs and cover all 56 own instructions.

| Input | Stock use |
| --- | --- |
| `r0`, `r1` | Two 32-bit event values, copied verbatim to slot `+0` and `+4`. |
| `r2`, `r3` | Payload pointer and length. The queue checks the declared length, stores it at slot `+8`, and copies exactly that many bytes to slot `+0xc` if nonzero. |
| incoming `sp+0` | The caller passes a boolean word. Both `0` and `1` yield the same scoped callback results. |
| incoming `sp+4` | The receiver context. `+0x1c` selects the enqueue object, and `+0x14` selects the notifier. |

The original receiver constructor `0x374a1c` allocates both queues via `0x7214a8` and the notifier via `0x2cd184`. The fixture passes two declared capacity/maximum-payload pairs and uses the original linked allocator and POSIX object initialization. The single-thread fixture extends the mapped thread-pointer area with an ARM `struct pthread` page and TID `1234` at `TP-0x4c0+0x68`, the exact word read at native libpthread mutex-lock offset `0x6bbe`. Original uncontended mutex and condition-variable instructions run with the pinned kernel barrier and compare/exchange helper bytes. The E9802 descriptors provide ring output for the original diagnostic calls. Any other kernel helper, syscall, unmapped access or unresolved call is terminal. Receipts cover queue, payload slots, notifier, context and immutable input bytes. Queue generations for the busy and full cases come from independent prior original callback invocations.

At `0x374b92` the callback calls `0x721514` with queue, event, second event word, payload pointer, length and zero wait. A slot stride is `12 + payload_capacity`; the insertion index is `(read_index + occupancy) % capacity`. The queue increments occupancy at `+0x10`, leaving read index `+0x0c` in place. At `0x374bfc` the callback calls the original notifier `0x721478` with code `2`. A clear notifier writes code `2` at `+0x48` and sets byte `+0x4c` to `1`; a pending notifier returns zero without overwriting its signal. The callback returns `1` independently of the notifier's return value whenever queue status differs from `2`.

| Independent fixture | Queue result | Callback result | Observed side effect |
| --- | ---: | ---: | --- |
| stock-shaped queue 60 × 768 with generated 12-byte event payload | `0` | `1` | Message and payload appended, notifier set. |
| zero length and null payload pointer | `0` | `1` | Slot header appended, notifier set. |
| pending notifier | `0` | `1` | Message appended. Original notifier returned `0` and its pending state stayed byte-identical. |
| full queue with zero wait | `2` | `0` | Queue slots and notifier unchanged, original diagnostic wrote 193 bytes. |
| null pointer with positive length | `1` | `1` | No append, notifier set, original diagnostic wrote 98 bytes. |
| length above capacity | `1` | `1` | No append, notifier set, original diagnostic wrote 98 bytes. |

There are 12 event executions per layout across both flag values. The queue status `1` behavior is observable at its completed epilogue, so the upstream caller's `true` result alone cannot certify that a message was enqueued. Parallel producers, readers, notifier delivery, contention and scheduler behavior are outside the isolated replay.

## Stock QEMU dispatch and box writers

A new headless virtual card and fresh guest overlay were used. The pinned QEMU snapshot input remained `5163ebf2377ab64ce44be5e2e3fffe0b4332738b8914ccd09616b98960a21889`; original `libmpr.so` mapped at `0x06d00000`. The package and original tools match E9838. The only plugin was the existing TCG observer and networking was disabled. The QEMU model retains the explicit movie codec HLE and simulated live-view and storage. The assertions concern stock application callbacks, queue dispatch and wire output within this model.

A complete XAVC S recording produced a 4,197,977-byte MP4 with SHA-256 `e3a361d126916fc0281d4599dab8c170846032ca8da56c049e6b55d9575e315c`. The TCG trace SHA-256 is `91006e01eef1552cfabecac3bb104f5f42422cb0b72566020e313eee95d6983e`; the joined receipt SHA-256 is `e7899722b13c0bdb0650c8b2f96d55c37912cc5d24289d3e83c53f070a776466`. All 24 entries of `0x374b70` used the same `0x002a81a8` context passed to the observed manager constructor. The original return addresses identify `0x553ac6` (`blx r5`, 17 hits), `0x4ebd72` (`blx r5`, 2 hits), and `0x400d40` (`bl 0x374b70`, 5 hits). The captured enqueue object had capacity 60 and payload capacity 768 and every queue call returned `0`. The notifier received code 2 each time and the callback returned `1`. The recording trace provides no runtime negative status observation. Some callback observations precede construction of the manager object, so common context alone does not establish that the manager directly called each one.

The stream adapter `0x837c12` dispatched through vtable `0xb1af10` slot `+0x10` to native buffered write `0x7e5300`. All 180 original provider returns were `0` and reported the exact requested byte count. Stream adapter `0x837b54` dispatched through slot `+0x14` to native seek `0x7e5f00`; all 155 provider returns were `0` with native origin `0`. The seek adapter discards its local result word, so the recorded provider status establishes success and the host comparison of headers establishes placement. There were 467 generic header offers, 387 count-only and 80 backed by a stream. All 80 backed offers matched a unique native write's input pointer and byte count, provider return and bytes at the submitted offset in the final clip. The observer separately matched 79 8-byte headers and one 16-byte extended `mdat` header.

The original vtable was reused in eight narrower independent Thumb adapter replays at each base. Writes of `0`, `16` and `123` bytes within the stock 128-byte cache check the complete buffer and in/out count, mark byte `+0x40` only on nonzero writes and preserve the declared backend data. Seek replays map origin enums `0/1/2` as in the original table, and original origin `3` to provider origin `0`. Four requests resolve to the current offset and leave the object unchanged. In a separate clean-cache mode-2 seek, the original provider moves both 64-bit base positions to 56 and resets buffer position at `+0x28`. A declared backend pointer stays intact and no backend virtual call executes in these eight cases. The native stock QEMU trace covers successful backend use; cache-filling, flush, and the full storage-error contract require separate evidence.

## Reproduction and grading

Run from the root with the repository's configured Python and local provisioned packages. The first command verifies the [pinned original replay ledger](../libmpr-map/xavc-record-callback-contracts.json). The second verifies the [pinned trace receipt](../libmpr-map/stock-xavc-record-callback-trace.json) from the ignored exact trace and MP4 inputs.

```sh
python -m tools.research.libmpr_xavc_record_callback verify --reverse
python -m tools.research.libmpr_xavc_record_callback apply-grade
python -m tools.research.libmpr_xavc_callback_trace artifacts/analysis/libmpr-goal80/mp4-multiplex/stock-muxer-callback-trace-e9843
```

The scratch record command is `PYTHONPATH="$PWD" python "$probe/libmpr_xavc_record_callback.py" record --ledger "$probe/xavc-record-callback-contracts.json"`. The SHA-256 is `c9f4aa25744e4eb0011622b86c7b0f235fed9af9d896bee3434db9a9a073ca8d`.

The stock observation used the same provisioned input hashes as E9838, and these exact runner arguments from the repository root:

```sh
probe="$PWD/artifacts/analysis/libmpr-goal80/mp4-multiplex"
pkg=/Users/teurus/projects/bionz-x-a6400-sensor-to-memory/artifacts/analysis
qemu="$pkg/dfeout-qemu-8143"
A6400_QEMU_DIR="$qemu/src" PYTHONPATH="$PWD" \
PATH="$pkg/dfeout-build-tools/kegs/mtools/4.0.50/bin:$pkg/dfeout-build-tools/kegs/dosfstools/4.2/sbin:$PATH" \
python "$probe/trace_stock_callbacks.py" "$probe/stock-avc-ready-pinned/identity.json" \
  "$probe/stock-muxer-callback-trace-e9843" "$qemu/data" "$qemu/ulogio-wbi.bin" "$probe/tcg_trace.dylib"
```

`0x374b70` advances from DECOMPILED to SPEC_READY as one exact original M9R callback. [The grade receipt](../libmpr-map/xavc-record-callback-grade.json) binds it to its original E9651 code digest and the E9843 replay, and the verifier checks its membership against the E9844 ownership withdrawals. `0x837b54` has its own unwind row. The original write adapter starts internally at `0x837c12` within `.ARM.exidx` ownership spanning `0x837bc4..0x837c52`. `0x7e5300` and `0x7e5f00` are separate M9R producer bodies. The bounded I/O results cover the specified cases, with more paths to verify in both providers and the enclosing write-adapter extent. The full M2B `xavc-multiplex-abi` box and callback contract also requires further coverage.
