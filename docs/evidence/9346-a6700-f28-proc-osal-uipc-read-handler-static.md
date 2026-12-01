# E9346 - ILCE-6700 AP: `/proc/osal/uipc` read handler and the dumper caller (static, no run)

Date: 2026-12-01. Static only: Ghidra MCP read-only queries on the shared `a6700-headless` instance (port 8089).
No program was saved or closed. No QEMU run, no gdbstub, no HMP, no single-stepping. No camera, USB, SD, `/dev/mem`.
Emulator not changed. Follows E9345 (producer `FUN_00102228` of `uipc_stat_kernel.txt Created.`, no run).

## 1. Question

E9345 left two items open: (a) the caller of `FUN_00102228`, and (b) the `/proc/osal/uipc` read handler, which
`FUN_00102228` reads with `vfs_read` after the `Created.` line. Question: can that path block (waits, semaphores,
mutexes, device or register access), what does the guest do after the copy loop, and does the code name a concrete
awaited device register or an expected next UART line (the F28 rule for a run)?

## 2. Inputs and identities

| Item | Identity |
| --- | --- |
| Module | `artifacts/a6700-boot/analysis/usr_full/kmod/osal_uipc.ko` (E9345 section 2), Ghidra program `/osal_uipc.ko`, AARCH64 `v8A` (variant ambiguous, see limits), image base `0x100000` |
| Ghidra instance | `a6700-headless` (pid 23209, project `/Users/simon/ghidra-projects/a6700-headless.gpr`), already connected |
| Queries | `list_strings`, `get_functions` (callers, callees, xrefs, decompiled_code), `read_memory` of the ops table at `0x109810` (96 bytes) |

## 3. Observations [O]

1. **Caller of `FUN_00102228`.** The only caller is `FUN_001023f0` (188 bytes, the xref at `0x102494`). It is a
   thread loop: it takes a raw spin lock, sets state 2, calls `schedule_timeout(0x7fff...)` until the flag
   `DAT_0010c888` is set, clears it, and calls `FUN_00102228`. Then it loops back to the sleep. The thread is
   started in `k_uipc_init` (`0x102620`) with `osal_create_waitable_thread(PTR "uipc_dumper", &DAT_0010c890)`.
   `k_uipc_init` is called from `FUN_00106f48` (module init). So the `Created.` line is printed by a sleeping kernel
   thread, not by a request path. [O]
2. **Who sets `DAT_0010c888`.** Not located in this pass (no data-xref query was run). [U]
3. **The proc entry.** `k_uipc_init` calls `proc_create_data(name at 0x1080c0, mode 0x180, osal_dir, ops at 0x109810, data 0)`
   and prints `Error creating proc entry!` on failure. The ops table at `0x109810` holds, after the zero word at
   `0x109810`: `0x1018f8` at `0x109818` and `0x1005f0` at `0x109820`. [O] for the words. Which struct field each slot
   is: [I] (`0x1018f8` has the read shape `(file, user buf, count, ppos)` and ends in `__arch_copy_to_user`; `0x1005f0`
   has the write shape, `__arch_copy_from_user`, and parses `debug` commands).
4. **Read handler `FUN_001018f8`** (2156 bytes, 19 callees, no callers in the table, reached through the proc ops):
   - State machine over `*(lVar19+0x60)`, sections 0 to 4, filling a 0x8000-byte buffer from `vmalloc(0x8000)`
     (`FUN_001018f8` takes a spin lock to publish it). The copy to user is at the end (`__arch_copy_to_user`).
   - Section 0: `scnprintf` text (`OSAL Version 4.2`, `Compiled at May 24 2025`), `osal_get_uipc_stat` (pure walk of
     pool counters, no lock), `fblock_dump`, `vpool_dump`, `did_dump`.
   - Section 1: `msgq_dump`. Section 2: `bsem_dump`. Section 4: `EOF`.
   - Section 3 (per process): `mutex_lock(user_ctl)`, then for each process node in `user_ctl`, when its state
     is 1, `osal_snd_sync_msg(qid = node+0x68, msg = node+0x58)` with reply length `0x1e7`, copied into the buffer
     (offsets from the `undefined8 *` indexing in the decompile, [I] for the field names).
     If the node is in state 0 and a valloc fails, `osal_valloc_msg_wait(qid, &buf, 0x200, 0)` is retried 5 times with
     `msleep(10)`, then `busy...escaped`. Then `mutex_unlock`.
   - If the process list is empty (head `0x109d80` or the sentinel `user_ctl+0x28`), section 3 skips the loop and
     returns 0. [I] for the empty-list reading of `0x109d80`.
   - Callees: no `readl`, `writel`, `ioremap`, or MMIO helper. No `printk` in this handler. [O]
5. **Blocking candidates in the read path.** All are software: `mutex_lock(user_ctl)` (a kernel mutex); `osal_snd_sync_msg`
   to a user-process queue, which calls `__osal_snd_sync_msg` (`0x103f40`: `osal_lock` on the queue, then the queue's
   send op at `queue+0x10`, which is not decoded); `msleep(10)` (bounded, 5 times). [O] for the calls; [U] whether the
   send op blocks for a reply.
6. **Correction to E9345 section 2.** `FUN_00102228` also has `osal_snd_sync_msg` (`0x1041a0`) and `osal_free_msg`
   (`0x104678`) among its callees. E9345 listed only `valloc_msg_wait`, `vfs_read` and `vfs_write`. The position of the
   sync send inside `FUN_00102228` was not re-read in this pass. [O] for the callee list.
7. **Next UART line.** The read handler prints nothing (no `printk` callee). The `__osal_snd_sync_msg` error prints are
   `No snd_sync_msg registered`, `Dynamic QID %08x is not allocated` and `queue get NG`. They appear only on error paths,
   not on the success path. No success-path line is named. [O]

## 4. Findings

1. The `Created.` line is printed by the OSAL UIPC dumper kthread (`FUN_001023f0` to `FUN_00102228`), which sleeps
   in `schedule_timeout` between dumps. After the copy loop the thread goes back to sleep. A flat UART after the line is
   consistent with that thread idling, not with a spin. [I]
2. The `/proc/osal/uipc` read handler `FUN_001018f8` has no device or register access. Its only potentially blocking
   operations are kernel mutexes, software queue sends to user-process queues, and bounded `msleep` calls. [O]
3. The awaited condition, if the guest waits there, is a user-process reply on a software queue (`osal_snd_sync_msg`
   with a process node in state 1), or the `user_ctl` mutex. Neither is a device or register. Whether such a process
   node exists at this boot is [U]. [I] for the shape; no runtime value was observed.
4. No concrete awaited device, register, or expected next UART line is named. The F28 rule for a confirming run is not
   met. **No run was made.**

## 5. Failures and limits

- The ops-table slot-to-field mapping is inferred from function shapes (finding 3, [I]). The ET_REL relocations appear
  applied by the Ghidra loader (the table shows image addresses).
- `FUN_00102228` is an `ARM`/`AARCH64 v8A` decode; Ghidra flagged `AppleSilicon` and `v8A` as ambiguous. Output is from `v8A`
  (the loader choice). Not re-imported. Byte-level claims rest on that decode.
- The send op at `queue+0x10` (what the user-process send does and whether it waits) is not decoded.
- The writer of `DAT_0010c888` (the dump trigger) and the registration of user-process nodes were not searched.
- The proc name string at `0x1080c0` was not read in this pass.

## 6. Next boundary

- Decode the queue send op at `queue+0x10` for the user-process sync send (`__osal_snd_sync_msg` callers and the
  function pointer assignment): does it wait for a reply, and on what (semaphore, `wait_event`, msgq read)?
- Find the writer of `DAT_0010c888` and the place where a process node enters `user_ctl`, so the empty-list case can be
  tied to the guest's `/proc` or service start order.
- Run only if one of these names a concrete awaited device, register, or expected success-path UART line. Until then, no
  observer-free run is justified by this record.

## 7. Commands and queries (Ghidra MCP, read-only)

```
list_strings   program=/osal_uipc.ko filter=uipc
get_functions  program=/osal_uipc.ko functions=FUN_00102228  fields=callers,callees,xrefs
get_functions  program=/osal_uipc.ko functions=FUN_001023f0,k_uipc_init,osal_get_uipc_stat  fields=signature,callers,callees,xrefs,decompiled_code
read_memory    program=/osal_uipc.ko address=0x109810 length=96
get_functions  program=/osal_uipc.ko functions=0x1018f8,0x1005f0,0x102960  fields=signature,callers,callees,decompiled_code
get_functions  program=/osal_uipc.ko functions=0x1041a0,0x1044e8  fields=signature,callers,callees,decompiled_code
get_functions  program=/osal_uipc.ko functions=0x103f40,0x103270  fields=callees,decompiled_code
```
