# E9345 - ILCE-6700 AP: what the guest does after `uipc_stat_kernel.txt Created.` (static, no run)

Date: 2026-12-01. Static only: no QEMU run, no gdbstub, no HMP, no single-stepping. Follows E9344 (opt-in
`pcie-rtsta-w1c`, last uart line `uipc_stat_kernel.txt Created.` at guest 168.73 s, flat for 40 s wall). No camera,
USB, SD, `/dev/mem`. Emulator not changed.

## 1. Question

Which kernel module prints `uipc_stat_kernel.txt Created.`, what does the code do after that line, and does the
code name a concrete awaited device or register (the condition for a confirming run under the F28 rule)?

## 2. Inputs and identities

| Item | Identity |
| --- | --- |
| Run that produced the line | `artifacts/a6700-boot/f28-rtsta-w1c/` (E9344, `uart0.log` lines 380 to 389) |
| Base eMMC | `artifacts/a6700-boot/emmc-full-live2.img` (the base named by E9344; not the wrong `emmc-full.img`) |
| Module | `artifacts/a6700-boot/analysis/usr_full/kmod/osal_uipc.ko` (kmod set from the update rootfs, `docs/A6700_SESSION_SETUP.md` section 2) |
| Ghidra program | shared headless project `a6700-headless` (port 8089), program `/osal_uipc.ko`, read-only queries; no save, no close |
| Strings | `tools.research.a6700_strmap search` on `a6700-headless:/osal_uipc.ko` |

Where the string lives: `grep -a` finds `uipc_stat_kernel.txt Created` in the eMMC raw image and in the
partition images `images/nflasha5.bin`, `nflasha8.bin`, `nflasha15.bin` as blob data only. The module itself
is the `.ko` under `usr_full/kmod`; it contains the string once as a format literal and the paths as literals.

## 3. Observations [O]

1. **Producer.** `FUN_00102228` (Ghidra program `/osal_uipc.ko`, address `0x102228`) references the
   literals at `0x107ea0` (`/tmp/uipc_stat_kernel.txt`), `0x107ec0` (`****** uipc_stat_kernel.txt Created.`) and
   `0x107f00` (`[K]****** uipc_stat_kernel.txt Created.\n`). The other path literal, `/proc/osal/uipc`, is the
   second open in the same function.
2. **Sequence in `FUN_00102228`** (98 instructions, `disassemble_function` on `a6700-headless`):
   - `filp_open("/tmp/uipc_stat_kernel.txt", flags 0xc1, mode 0x124)` at `0x102268`. The `0xc1` flag set is
     `O_CREAT|O_EXCL|O_WRONLY` [I]. An error return (`cmn x0,#0xfff` `b.hi`) exits to the sp_el0 restore at `0x102390`.
   - `osal_valloc_msg_wait` (`0x1044e8`, name from the callee's own disassembly, `0x10e...` import table) on
     msg id `0x8F013A`, with the `0x34` size, at `0x102294`. A non-zero result skips the message fill.
   - `0x1022e8`: printk of the `Created.` literal (`0x107ec0` family), via `0x10e0d8`. This is the uart line.
   - `filp_open("/proc/osal/uipc", flags 0, mode 0x124)` at `0x1022fc`.
   - Loop `0x102348..0x102374`: `snprintf`-style format (`0x10e010`, buffer 0x80 bytes, argument `w22` = the
     function's `w0` flag) and a write to the created file (`0x10e008`), then `vfs_read` of `/proc/osal/uipc`
     (`0x10e110`, 0x80 bytes) at `0x10235c`. The loop runs while the read count is positive.
   - Close both files (`0x10e138`) and return. No printk in the loop; the only printk on this path is the `Created.` line.
3. **Meaning** [I]: `FUN_00102228` is the OSAL UIPC stat dump. It copies the kernel's `/proc/osal/uipc` text into
   `/tmp/uipc_stat_kernel.txt`. The uart line is printed before the copy. After the line the guest has no
   printk on the success path, so a silent UART after `Created.` is what this code predicts when the copy succeeds.
4. **Awaited object** [I]: the only blocking point on this path is the kernel `vfs_read` of `/proc/osal/uipc`
   (the stat-generating proc handler) and the `vfs_write` to `/tmp`. The module names no device register and no
   device MMIO in this function. The proc handler's wait (if any) is not decoded here.
5. **Caller.** Not resolved. `FUN_00102228` is a `PARAM`-referenced function in `find_functions` output; the
   strmap call graph for `osal_uipc.ko` is not built, so `callers` was not run. Zero callers in one table is not
   absence (H24).

## 4. Findings

1. The line is printed by `FUN_00102228` in `osal_uipc.ko` ([O]), the OSAL UIPC dump helper that copies `/proc/osal/uipc`
   into `/tmp/uipc_stat_kernel.txt` ([O] literals and call order; [I] for the purpose).
2. The code after the line prints nothing on success ([O]). A flat UART after the line is not, by itself, a wait on a device.
3. The awaited condition is not a device register. The candidates are the `/proc/osal/uipc` read handler and the
   `/tmp` write path, both kernel software ([I]). No concrete MMIO or device register is named, so the F28 rule
   for a confirming run (a named awaited device or register) is not met. No run was made.

## 5. Failures and limits

- The Ghidra connect changed the MCP bridge to `a6700-headless` (`connect_instance`); no program was saved or closed.
- The ET_REL `.ko` addresses are the Ghidra program addresses; the caller and the proc handler are not resolved here.
- `FUN_00102228` was the only function traced. `/proc/osal/uipc` show handler not located.
- Two `disassemble_function` calls returned `body_degenerate` for thunk-like imports (`vfs_read`, `filp_open`);
  the names are from the Ghidra thunk resolution, the bytes were still listed.

## 6. Next boundary

- Locate the `/proc/osal/uipc` read handler in `osal_uipc.ko` (the `proc_create`/`seq_show` of the `uipc` entry)
  and decide statically whether it waits (lock, `wait_event`, msgq read) and on what. Read-only, no run.
- Only if that names a concrete awaited register or device does the next step become one observer-free run:
  `tools.research.a6700_run --stop-on-uart "uipc_stat_kernel.txt Created" --stall-after 60 --max-wall 200`
  on the `emmc-full-live2` base, with the E9344 flags. The E9344 flag-on run already gives the same endpoint.

## 7. Commands

```
venv/bin/python -m tools.research.a6700_strmap search "uipc_stat_kernel" --program a6700-headless:/osal_uipc.ko --limit 10
venv/bin/python -m tools.research.a6700_strmap search "/proc/osal/uipc" --limit 5
# Ghidra MCP (read-only): connect_instance a6700-headless; disassemble_function 0x102228, 0x1044e8, 0x10e000, 0x10e110
grep -a -b -o "uipc_stat_kernel.txt Created" artifacts/a6700-boot/emmc-full-live2.img
```

## 8. Correction (E9346, 2026-12-01)

- Section 5 "the only blocking point on this path is the kernel vfs_read" is superseded. `FUN_00102228` also calls
  `osal_snd_sync_msg` (`0x1041a0`), which E9346 section 3.6 lists; the proc read handler `FUN_001018f8` (reached by
  that `vfs_read`) sends sync messages to user-process queues and takes `user_ctl`. Still no device register.
- Section 2 "Caller not resolved": resolved in E9346. The only caller is the `uipc_dumper` kthread `FUN_001023f0`.
