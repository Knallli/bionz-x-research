# E9642 - the kernel /dev/uipc route keeps the AP sends with qid 0x003E014D AP-local: request 0x80000005 reaches the kernel local queue, bit 15 is clear, and the forwarder slot is never taken

- **Superseded in part by:** none. It completes the kernel side of E9640 section 3 and leaves the AP-side receiver of the key open (item 5). E9643 section 3 identifies that receiver (a kernel callback in `backup.ko`) and replaces the ioctl-registration reading in the working note.
- **Date:** 2026-12-09. **Scope:** static reading only: the `osal_uipc.ko` module (Ghidra headless project, opened with `read_only` false, never saved, renamed or retyped), the `libosal_uipc.so` disassembly export, the GPL `udif` cdev source, the binary string search over the AP image tree, and the E9640 record. No run, no gate, no camera, USB, SD, `/dev/mem`, firmware write, Ghidra save or tracked-file edit beyond this record, its map claims and its ledger entries.
- **Labels:** [O] observed in decoded bytes, GPL source or binary strings; [I] inference from names or structure; [U] undetermined.
- **Stop claims:** none. No run was made.
- **Related:** E9640 (AP route of the 54 sends, the zero link frames, claim C9254 refuted), E9639 (the sends and the DISP reading), E9641 (the release paths they do not feed), E9643 (backup.ko receiver of the key).
- **Identities:** the AP module and library are the ILCE-6700 2.00 user and kernel images in the analysis tree (`usr_full/kmod/osal_uipc.ko`, `usr_full/lib/libosal_uipc.so`, not published). Ghidra address = `0x100028` + symbol value for the `.ko` (ET_REL), and `0x100000` + ELF VA for the shared object. Disassembly export: `appfw-work/gates17/dis/lib/libosal_uipc.so.txt`. Working note: `artifacts/a6700-boot/analysis/notes/e9642/e9642_kernel_uipc_route.md` (untracked).

## 0. Answer in short

1. [O] The AP sends issue ioctl request `0x80000005` (libosal `u_osal_snd_sync_msg`, VA 0x3A98, the `ioctl` call at 0x3AF4). The kernel ops table takes `request & 0x7FFFFFFF` = 5 as an index and runs `FUN_001012B0`, which calls the kernel sync core `__osal_snd_sync_msg` (Ghidra 0x103F40).
2. [O] For qid `0x003E014D` (bit 31 clear, bit 15 clear, type nibble 0x0) the sync core never calls the forwarder. It looks up the kernel queue object for key `0x014D` in a radix table and delivers to that object's sync receiver record at object+0x28. With no receiver registered it returns `0xfffffc04`.
3. [O] Routing: bit 15 set is refused by the kernel (`0xfffffc00`). With bit 15 clear and bit 31 set and a type nibble of 0x9 to 0xF, the call goes to the single forwarder slot `DAT_0010CD18` (set by `osal_reg_public`, first registration wins). Nibble 0x8 and bit-31-clear qids stay in the kernel local queue table.
4. [I] The forwarder is `pcie-if.ko`: the only module in `usr_full/kmod` that imports `osal_reg_public`. It exports `pcieif_reg_public` and has the strings "pcieif_send_request err" and "SndMsg TMO %lu. 0x%x <- 0x%x". Its role as the CP link transport rests on names and strings only; its code was not read.
5. [U] The receiver of key `0x014D` is not identified in this record. The 32-bit literal `0x003E014D` is absent from every file under `usr_full/`, and the working note's reading (a user-side ioctl request `0x80000008` creates the record) was not confirmed. E9643 section 3 answers this: the receiver is registered by `backup.ko` in kernel code, not through that ioctl.
6. [O] Consequence: the 54 sends never reach the forwarder, so they cannot reach the CP link. This is the static half of the H8 refutation in F29 (E9640 is the dynamic half: zero link frames with that destination).

## 1. AP side (`libosal_uipc.so`)

- `u_osal_snd_sync_msg` (VA 0x3A98) builds a 0x20-byte block: u32 qid at +0x58, a pointer to the message slot at +0x60, the message pointer at +0x68, a zero callback at +0x70 and a zero extra word at +0x78. The fd comes from GOT slot 0x19FC8.
- The request is `0x80000005` (`-0xfffb | 0x8000 << 16` in the decode). A return of -1 takes the retry path; any other value is returned.
- Other request indices in the same disassembly (low 31 bits): 0 stat_sem, 1 wai_sem_tmo, 2 sig_sem, 3 stat_msgq, 4 snd_sync_direct [I name], 5 snd_sync_msg, 6 the snd_sync_direct family [I], 7 rcv_msg_tmo (the request at 0x3C94 inside `u_osal_rcv_msg_tmo`, 0x3C60), 8 reg_msg_queue_cb or reg_sync_msg_queue_cb (wrappers at 0x3CEC and 0x3D80; which is which is not settled here), 9 unreg_msg_queue_cb (0x3E14), 10 and 11 unnamed, 12 dynamic id (0x3FC4 [I]), 13 unnamed (0x3280), 14 broadcast mode (0x3928 [I]), 15 log mode (0x39CC [I]), 16 dynamic id (0x3424 [I]).

## 2. Kernel ioctl dispatch

- The device is the `udif` cdev (GPL `drivers/udif/cdev.c`): `cdev_ioctl` passes the request and the user argument to the registered ops. The module registers its node in `k_uipc_init` (0x102620) and the proc entry `/proc/osal/uipc`.
- The ops ioctl slot `FUN_001004FC` (`__k_uipc_dispatcher`, log string at 0x1075E0) reads the u32 command at offset 0 and the user pointer at offset 8, copies 16 bytes (qid and a pointer), requires `cmd & 0x7FFFFFFF <= 0x10` (or cmd 0x10) and an active mmap, requires the caller to be the process that opened the device ("called from different process" otherwise), then calls `table[cmd](qid, ptr, file)` with the 17-entry table at 0x1075F8.
- Table (index: kernel function): 0 `FUN_001014E0` (stat_sem), 1 `FUN_001014C8` (wai_sem_tmo), 2 `FUN_001014B0` (sig_sem), 3 `FUN_00101430` (stat_msgq), 4 `0x1013E8` (not decoded), 5 `FUN_001012B0` (sync send), 6 `FUN_001010F8` (copy-in, valloc, sync send, copy-out), 7 `0x100FF8` (not decoded here; see E9643 section 3), 8 `FUN_00100EB8` (register record), 9 `FUN_00100EA0` (unregister), 10 `0x100C98` and 11 `0x1007A0` (not decoded), 12 `FUN_001007E8` (dynamic id), 13 `0x1008B8` (wake helper [I]), 14 `FUN_00100E88` (broadcast mode), 15 `FUN_00100788` (log mode), 16 `FUN_00100B78` (dynamic id, mutex).
- `FUN_00100D98` is the mmap handler: it maps a 2 MiB window of the shared pool and stores its base at file+0x30.

## 3. Send path for index 5

`FUN_001012B0` copies 0x18 bytes from the user block (message pointer, callback slot, extra word), requires `msg - (file+0x30) <= 0x1FFFFF` (the message lies in the window), and calls `__osal_snd_sync_msg(qid, base + offset, &LAB_00100170, &reply)`. A supplied callback goes through `__osal_finish_sync_cb` instead. A reply, if set, is copied back.

## 4. `__osal_snd_sync_msg` (Ghidra 0x103F40)

Checks for qid `q`, in order:

1. `(q & 0x7FFF) == 0` returns `0xfffffc00` without sending.
2. `(q & 0x8000) == 0` and a nonzero message are required; otherwise `0xfffffc00`. Bit 15 set is refused by the kernel.
3. Bit 31 set and `(q & 0x70000000) != 0` (nibble 0x9 to 0xF): the forwarder `DAT_0010CD18 + 8`, or "No snd_sync_msg registered" and return 0 when the slot is empty.
4. Otherwise the queue object for key `q & 0xFFFF`: keys below 0x40 use the direct table `DAT_0010C8D0`; larger keys use the radix table (`FUN_00102960`, levels bits 9..14, 6..8, 3..5, 0..2), and an absent object is created by `FUN_00102F10`.
5. If the object's flag bit 3 is set and its pool pointer (object+0x30) is zero: "Dynamic QID is not allocated", `0xfffffc00`.
6. The sync receiver record at object+0x28. Zero gives `0xfffffc04` (no receiver).
7. Otherwise the message is queued (record flag 0x8 and the filter) or the record handler (record+0x10) is called.

Object layout from `FUN_00102F10`: +0x00 flags (bit 0 for qid 0x4000 to 0x5FFF, bit 3 for 0x6000 to 0x7FFF), +0x10 message list head, +0x18 tail, +0x28 sync receiver record, +0x30 dynamic pool, +0x38 lock. For `0x003E014D` the key is `0x014D`, outside both flag ranges, so step 5 does not apply and the send reaches step 6.

## 5. Forwarder and the routing rule

- `DAT_0010CD18` is set only by `osal_reg_public` (`FUN_00103BD0`); a second registration returns `0xfffffc06`.
- The only importer of `osal_reg_public` in `usr_full/kmod` is `pcie-if.ko` (binary string search).

| qid bits | kernel result | route |
| --- | --- | --- |
| bit 15 set | refused (`0xfffffc00`) | libosal takes its own transport branch (E9640; 0 hits) |
| bit 15 clear, bit 31 set, nibble 0x9 to 0xF | forwarder slot | [I] CP link |
| bit 15 clear, nibble 0x8 | kernel local queue table | AP-local |
| bit 15 clear, bit 31 clear | kernel local queue table | AP-local |

Qid `0x003E014D` has nibble 0x0 and bit 15 clear, so it is AP-local by the kernel rule. The libosal and kernel checks agree on bit 15.

## 6. Gaps

- [U] Index 4 (0x1013E8) and indices 10 and 11 (0x100C98, 0x1007A0) are not decoded. Index 7 is decoded in E9643 section 3 (receive wrapper at 0x1000 in the `.ko` layout), so the receive path is no longer open.
- [U] The dynamic-id and mode requests (12, 14, 15, 16) are named only by their wrapper behaviour, not confirmed by a caller.
- [U] The AP-side receiver: see item 5. Answered by E9643 section 3.

## 7. Working-note correction

The working note's section 7 proposed that request `0x80000008` (`u_osal_reg_*_msg_queue_cb`) from some AP process creates the key-`0x014D` record. E9643 found no such call: the record is registered by `backup.ko` in kernel code (`osal_reg_sync_msg_queue_cb`). This record therefore does not state the receiver; it leaves item 5 open until E9643.

## 8. Effect on F29 and H8

- H8 (the 54 sends reach the CP and reset readiness or release the entry) stays refuted. The kernel now explains the refutation: the sends stay in the kernel local queue (bit 15 clear, nibble 0x0), are never forwarded to the `pcie-if` slot, and no link frame carries that destination (E9640).
- No new F29 hypothesis row. The AP-local receiver is outside the frontier chain (E9635, E9636, E9639 readiness and owner flag).

## 9. Runs and tools

- No run.
- Ghidra: `osal_uipc.ko` in the headless server, opened with `read_only` false, no save, no rename, no retype; the project was left open.
- Files read: the `osal_uipc` and `libosal_uipc` decompiles and strings above; the GPL `udif` `cdev.c` and `devno.h`; the E9640 record.
