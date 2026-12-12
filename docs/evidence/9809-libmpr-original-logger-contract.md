# E9809 - Original ILCE-6400 libmpr diagnostic record replay

2026-12-11. The normal kernel recorder path of libmpr.so `0x6cec64`
emits one exact 28-byte record with the original ILCE-6400 2.00 user-space
and kernel code. The original receiver frees the message. A second
original allocation returns the same user and kernel block address. A
fresh repeat produced the same receipt. This proves one bounded
diagnostic operation for a declared recorder state.

## Pinned sources and execution

| File | SHA-256 |
| --- | --- |
| `libmpr.so` | `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `libosal_uipc.so` | `b6ded35add9582413b401cf4db78ec2c9a201b632e78c2731d6bbb379249b3eb` |
| `libc-2.11.2.so` | `bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb` |
| `vmlinux.bin` | `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707` |
| `osal_uipc.ko` | `3743275bc964a2804b80cde4f589f60876b795fbeeccd3cbf2c18a0da2dc8567` |
| `osal_ulogio.ko` | `9645f7bfc8148a5fcf52829dd3161fcbf95c58b246691e5d24ec5e302237c074` |
| `utimer.ko` | `10bf86d6b707dfaf5bc36b11cad2030d7f8e0fcc6603cddc4061c3b3dde29436` |

The user CPU maps the E2749 libObj DT_NEEDED closure with its target at
`0x02000000` and linked-set SHA-256
`16c395a2049a9ffddfa2a45a0faf2cf9f105819f4b2b21887bd9c1528e7b0b37`.
The original libmpr entry is Thumb at `0x10600000 + 0x6cec64`. Its
four OSAL slots and the provider's libc ioctl slot were checked
individually. The libmpr-to-OSAL definitions also agree with the
observed im.elf lookup order. [E2747](2747-libmpr-osal-uipc-feacore-lifecycle-wfs-fileif-abi.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E2752](2752-libmpr-im-elf-process-scope-import-providers.md).

The kernel CPU links the original Image at `0x60108000`, UIPC at
`0x60600000`, ulogio at `0x60620000` and utimer at `0x60680000`.
The original UIPC initializer constructs the pool and queue tables
from an explicit mapped page arena and stops before character-device
registration. A modeled descriptor exposes the original driver
entry, with a matching client/process cookie. An explicit one-channel
recorder state enables log ID `0x3c` and an initially empty 1 KiB
ring. The fixture encompasses setup state only. Allocation and
recycling, byte copies, queue linkage, parser/recorder operations and
timestamp computation execute the original code.

The kernel arena `0x62000000` and user pool VA `0x50000000` share the
same backing pages. The bounded user stack `0x52000000` and a user
result page share their addresses and backing between CPUs. The user bridge
accepts stock libc ARM SVC at `0x1329b078` with syscall 54,
fixture descriptor 17 and a declared ioctl/queue pair. It saves the user
Unicorn context at the post-SVC PC, runs the original driver dispatcher
in the separate kernel context, restores the user context and installs
the actual driver return word in r0. The remaining user register state is
preserved. Unmapped memory and unsupported kernel dependencies stop.

## Observed normal path and controls

| Step | Original path | Observation |
| --- | --- | --- |
| Allocate | libc ioctl `0x8000000a`, queue `0x008f013a` | `__k_4u_valloc_msg_wait` runs the real allocator, including original kernel copy-to-user, and returns user pointer `0x50015fec` for kernel VA `0x62015fec`. |
| Timestamp | libc ioctl `0x80000006`, queue `0x00910042` | Original input block starts with size word 0x20. A single word read at guest MMIO `0xf240350c` by stock instruction `0x6012571c` obtains fixture value `0x101`. The original utimer callback and stock driver put `0x1335` in the user block. |
| Send | libc ioctl `0x80000004`, queue `0x008f013a` | Original libmpr forms the type-2, ID-0x3c header, copies its 12-byte input projection into the shared message and returns 0 from its original logger call. |
| Consume | `osal_ulogio.ko` `__ulogio_listener_thread_entry` at .text+0xf40 | One loop iteration executes genuine receive, `ulogio_api_handler`, `ulogio_lbm_record`, original Image memcpy and original `osal_free_msg`/`vpool_free`. The record is size 12, ID 0x3c, channel 0, timestamp `0x1335`, followed by exactly `{0x1234,0x2345,0x3456,0,0,0x69cf}` as six little-endian halfwords. |
| Recycle | original user alloc followed by free ioctl | Reallocation returns the original user address. Cleanup uses original ioctl `0x8000000b`. |

The UTIMER interface registration uses its original code and the stock
kernel's original hwtimer0 descriptor initialization slice. The
declared recorder-time base is `0x1234`. Running with a new counter
value `0x201` produces `0x1435` with an unchanged data payload.
In the timer-disconnected control, original allocation succeeds and the
next SVC stops at the genuine timestamp request with all eight input
words preserved and no send. The archived exploratory kernel-only controls additionally cover
ring wraparound, disabled recorder and missing-ID drain/recycle, oversized
allocation rejection, and copyout-limit rejection with recycle. E0525's QEMU run established
the real configured logger and the effect of queue starvation. The local
host has the packaged kernel/modules but no checked QEMU build, snapshot,
or ulogio.bin. [E0525](0525-qemu-a6400-ulogio-queue-unblocks-appframework.md).

Normal initialized platform configuration, full Linux syscall entry
and FD/mmap lifecycle, autonomous concurrent scheduling, and the
libmpr error/urgent/POSIX output paths remain open. The proof covers
the declared armed kernel recorder path under an existing queued
record and a single deterministic timer input. Every dispatched ioctl returns the status from original kernel
execution. The record oracle checks data, timestamp, cursor and count.

The timer-only replay sequence uses counter words `0x101`, `0x80000001`
and `0x201` with expected 64-bit results `0x1335`, `0x80001235` and
`0x100001435`. This preserves the changed-counter and rollover controls
with the real callback, read instruction, UIPC dispatcher and copyout.

## Reproduce

From repository root, Unicorn 2.1.4 and Capstone 5.0.7 with the pinned
updater tree.

```sh
python -m tools.research.libmpr_original_logger verify
```

The [compact ledger](../libmpr-map/original-logger-contract.json) contains
the exact numerical observations and record digests. Its SHA-256 is
`247dc8d3b0d14cb4b4d7f8fdd8e5a06ea2f438311fe4f85b712e7022b3bdc30d`.
The verifier runs two independent cold replays at counter `0x101`, a
changed-counter replay at `0x201`, all three original timer-only controls,
and the timer-disconnected caller. The compact results match the exploratory
kernel, timer and user-space receipts, including instruction counts,
returned pointers, register access and full record SHA-256. The baseline
exploratory cold receipts are byte-identical with SHA-256
`e319a8cbe7a2030b2eceb3aecf89f7d2dadd0b2b64f64dd70fc018e736f147ed`
in the ignored local analysis directory.

`LoggerBridge.call(entry, *register_arguments, trace_sites=...)` accepts
original mapped entry addresses and up to four input registers. Trace sites
must belong to the executable image and collect bounded register snapshots.
`LoggerBridge.consume(expected_payload)` checks the single queued record's
input fields and executes one original listener iteration. The bridge
validates each diagnostic SVC command, addresses and message ownership.
A verification control exercised the bounded trace API and confirmed the
original data record, original block reuse and rejection of a data address
as a code entry.

The focused repository run reported 61 tests, with 59 passing and two
skipped, across GuestUipc, libmpr ABI replay, process scope and Phase 0.
