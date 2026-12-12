# E9839 - Original libmpr media-stage trace output

2026-12-11. The original ILCE-6400 2.00 `libmpr.so` emits ten previously LOCATED M9R tags through original media command, recorder, input-stage, access and controller diagnostic paths. Both traversal orders reproduce 93 exact cases, including wrapped output, alternate branches and disabled controls.

## Replay environment

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

E9802 supplies the original context and ring initialization, a configured guest ring and the fail-closed kernel-helper boundary. The verifier derives the byte oracle from stock literals, supplied fields and decoded format rules. It checks every ring byte, both indices, the untouched secondary ring and the scoped input/output records. Writer observations identify the original caller handoff and link address. Every run has a 50,000-instruction bound. A fault, limit or different stop address fails verification. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md), [E9831](9831-libmpr-supplied-state-media-diagnostics.md).

## Media command diagnostics

Original entries `0x8558e4` and `0x94a8c8` compare supplied argument strings using their real original case-insensitive comparison routines. Their original literal sources for `SERIES` and `RESET` are `0x8558fc` and `0x855910`, and `0x94a8e0` and `0x94a8f2`, respectively. The original writers emit 46-byte series and 45-byte reset records before returning to the command. Uppercase inputs exercise the same original selection at a wrapped index. An unrecognized token instead selects the original 27-byte rejection and the whole command returns 0. The interpreter stops the recognized cases immediately after the complete diagnostic call, ahead of the actual reset or series operation. Disabling the original contexts suppresses output with the selected handoffs retained.

The original usage paths through entries `0x945614`, `0x945650` and `0x945670` emit the corresponding `USAGE` sources at `0x94562a`, `0x945662` and `0x945682` through the real `0x8f907c` writer. They return 0 after producing 41, 39 and 38 bytes for missing or excess arguments. Count 2 takes the distinct accepted-count paths, ending at their original operation boundaries. The argv vector and strings stay intact in all cases.

## Recorder diagnostics

| Original scope | Exact observation |
| --- | --- |
| `0x59b99e..0x59b9bc` in `0x59ae74` | The original byte read at object `+0xc8` selects `Proxy` at `0x59b9a6` for values 1 and 2 or `Main` at `0x59b9b0` for zero. Actual `0x59dd1c` receives the original tags, source lines `0x76a` or `0x76c` and the supplied prior-operation frame word at `+0x40`. Whole records are 47 to 49 bytes. This scope starts after the previous original media operation and ends at the original call continuation. |
| `0x59cc58..0x59cc6c`, then `0x59cc6c..0x59cc80` in `0x59c7c0` | The original comparison stores the larger of the two supplied values at `+0x308`. Inputs 311/139, 49/141 and 50/50 exercise both directions and equality. A separate original diagnostic range reads that stored field and emits the prior comparison value and `DEBUGGING` at `0x59cc72`, for 132 or 134 bytes. The two ranges preserve the same guest record between runs. The inactive context produces no output with the original field store retained. |
| `0x592b58..0x592b86` in `0x5927e0` | Four original `EF` literal loads at `0x592b58`, `0x592b62`, `0x592b6e` and `0x592b7a` reach `0x5938e0` and `0x593930`. The complete 218-byte output contains the original heading and three fixed-width hexadecimal fields. The fields include original zero plus the two distinct declared live-ins, verified both at ordinary and wrapped positions. |

A continuous probe of the `DEBUGGING` compare-and-report path, with no case-specific trace hooks, reaches a fault at `0x7cb27e` after setting object `+0x308` to 311. The instruction trace shows residual Thumb IT state reaching the writer after the original compare block. The two verified ranges use independently initialized processor state and a shared guarded record. The continuous execution remains unresolved.

## Original input-stage, access and controller output

- Original input-stage owners `0x6028d4`, `0x602938`, `0x60299c` and `0x602a30` execute their original entry, heading writer `0x6051ec` and selected `In` writer `0x6052fc`. The five witnessed literal loads are `0x6028e0`, `0x602944`, `0x6029bc`, `0x602a54` and `0x602a92`. The last owner uses both sides of the original branch controlled by its supplied second argument. Complete heading-plus-tag records occupy 60 to 92 bytes. Four gate combinations exercise each section independently and suppress both together. The original continuation is reached before the subsequent original media operation.
- Original owners `0x7c6ce4`, `0x7c6f74` and `0x7c71c0` execute `MbpAcsr` source loads at `0x7c6d0a`, `0x7c6f82` and `0x7c71ce` and return from the actual `0x7871cc` writer. The first owner clears the supplied output flag and copies all 140 descriptor bytes with the original libc `memcpy` at guest `0x112601c0`. The verifier checks the actual libc handoff, exact resulting bytes and input/output guards in the ordinary, changed and disabled cases. The original reports occupy 41, 41 and 23 bytes. The other two scopes end before accessing the later original media resources.
- The original `TBH` dispatch at `0x7ad820` uses the caller operation word at `r5` and its exit from the original range check. The seven indexed sources from `0x7ad838`, `0x7ad86c`, `0x7ad8a2`, `0x7ad8ce`, `0x7ad90a`, `0x7ad942` and `0x7ad9f0` each emit a complete `MMgrCtrltoMprIf` record through `0x7871cc` and return to the original caller. Their records occupy 35 to 55 bytes. The untagged case 6 and operations immediately outside the accepted range reach their original alternate boundaries before media transfer, with neither a tagged handoff nor ring output. Clearing the gate still reaches each of the seven original writer calls and emits zero bytes.

## Held scope and grade preview

`MPR_UTIL` and `QUEUE` have genuine original queue diagnostic source paths. An offline probe of the two-slot peek at `0x50201c` reached stock libc `+0x157b8`, where E9809 stopped on the read of unapplied ARM TLS relocation type 19 at libc `+0xf6168`, before the first SVC. This path also requests the distinct type-1 record shape. The complete original TLS and transport contract remains open. Both tags retain their grades. [E9809](9809-libmpr-original-logger-contract.md).

The verifier reproduces 24 media command cases, 11 recorder cases, 25 input-stage cases, nine access cases and 24 dispatch cases. The read-only plan advances ten M9R LOCATED rows to SPEC_READY, adding 0.11273 weighted percentage points with the unchanged 998-tag denominator.

```sh
python -m tools.research.libmpr_media_trace_contracts verify
python -m tools.research.libmpr_media_trace_contracts verify --reverse
python -m tools.research.libmpr_media_trace_contracts plan
```

[The pinned output ledger](../libmpr-map/media-trace-output-contracts.json) has SHA-256 `3c152a1b855d20c7659e6c19e1fe981f09e005c6555f174a002f1d432fbf4e25`. The ledger contains source and fixture metadata and output digests without firmware string bodies. The experiments used only a declared guest namespace. No device I/O occurred.
