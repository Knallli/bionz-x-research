# E0895: ILCE-7RM4A 1.13 first-install route candidate — `libJiritsu.so` `SET_FILE2` → `dlopen`

- **Date:** 2026-12-11
- **Status:** static analysis of the 1.13 `/usr` image only. **Not run in QEMU, not run on a camera.**
- **Firmware:** `libJiritsu.so` from `0700_part_image/.../nflasha15_unpacked/lib/`, SHA-256
  `6c7ae7e7055e50ae862a2cffaff04cdebee81d0d9cb140b1ee1b51adf1685aaf` (166,664 B). Firmware is never committed.
- **Motive:** [E0828](0828-ilce-7rm4a-one-switch-recipe-and-mod-loader-v2.md) §5 flagged the one open
  blocker for using the mods on a real body: "No camera-side path for that first write (service mode,
  USB) is qualified for the ILCE-7RM4A." Mod Loader v2 boots from the SD card every time, but the
  loader has to be written once to `/setting` and `/etc/ld.so.preload`. On the ILCE-7M3 that first
  write was done on the camera with the libJiritsu `SET_FILE2` route, confirmed end to end in
  [E0811](0811-ilce-7m3-jiritsu-ram-route-and-read-only-partition-capture-on-the-camera.md). This
  record asks whether the same route exists on the 7RM4A 1.13 firmware.

Tags: [S] static; [I] inference; [A] assumption. No [C]: nothing here was executed.

## 0. Short answer

- [S] The 7RM4A 1.13 `libJiritsu.so` ships the **same command set** the proven E0811 7M3 route used:
  `adj_cmd_set_file_path`, `adj_cmd_set_file2`, `adj_cmd_get_file2`, `cmd_file_delete2`,
  `cmd_mount`, `adj_cmd_get_file_hash`.
- [S] The handler `adj_cmd_set_file2` (`0x5a70`, len `0x374`) **calls `dlopen`** at `0x5d10`
  with the operated path in `r8` and `RTLD_LAZY` in `r1`. `adj_cmd_set_file` (`0x5630`) does the
  same at `0x57d4`. So the handler that writes the uploaded file then loads it as a library, which
  runs its `DT_INIT` constructor in the firmware's own process.
- [S] The binary carries the literal path **`/tmp/jiritsu/libJit.so`** (and
  `/tmp/jiritsu/ramdsk_libJit/libJit.so`), the exact upload target E0811 used.
- [I] Therefore the E0811 first-install mechanism — service mode → `MOUNT` → `SET_FILE_PATH` →
  `SET_FILE2` of a small `libJit.so` whose constructor does the first write — **appears present and
  wired on the 7RM4A 1.13**. This is a candidate route, not a qualified one.

## 1. Evidence

```
objdump -T libJiritsu.so
  00000000  DF *UND*  dlopen (GLIBC_2.4)
  00005a70  DF .text  00000374  adj_cmd_set_file2

bl/blx dlopen@plt (0x329c) call sites, by containing function:
  _init
  adj_cmd_set_file   @ 0x57d4
  adj_cmd_set_file2  @ 0x5d10   (0x5a70..0x5de4, inside set_file2)
  cmd_high_capacity_get_file @ 0x7604

0x5d0c  mov  r0, r8        ; r8 = operated path (a fixed /tmp/jiritsu/... string)
0x5d0e  movs r1, #1        ; RTLD_LAZY
0x5d10  blx  dlopen@plt

.rodata literals: "/tmp/jiritsu/libJit.so", "/tmp/jiritsu/ramdsk_libJit/libJit.so", "dlopen err pErr"
```

The callers of `libJiritsu` on this image are `adjstctl.elf`, `libInfraMediaCommon.so`, `libIMDB.so`,
`libsencore.so`, `viewUnified4.so` and `libObj.so` — the service / adjustment stack, as on the 7M3.

## 2. What is still unknown (all camera-side)

- [A] **Service-mode entry and auth** (`senserShellCommand`) on the 7RM4A. Not attempted. The 7M3 used
  `tools/setup_usb_debugger.py --check-only` to enter Senser and authenticate (E0811 §146).
- [A] **The AdjustControl command codes** on 1.13. E0811 used category `0x1001`, command `0x4000|code`
  with `MOUNT 0x02`, `SET_FILE_PATH 0x0F`, `SET_FILE2 0x10`. The code map was not re-derived here.
  **Update ([E0897](0897-ilce-7rm4a-113-jiritsu-command-code-map.md)):** the 1.13 code map is now
  re-derived and equals this map; the `cmd_mask` / envelope value (`0x4000` on the 7M3) is still open.
- [A] **The constructor runs as uid 0** on 1.13. Very likely (same stack as the 7M3), unverified.
- [A] **A `-M sony-a7rm4a` service / Jiritsu harness.** None exists; E0811's dry-run used `sony-a7m3`.
- [A] **im.elf restore-from-DDR at power-on** (E0806): whether a preload hook survives every power-on
  on the 7RM4A is unexamined.

## 3. Not done

- No service mode, no `SET_FILE2`, no `dlopen` was triggered — not in QEMU, not on a camera.
- No 7RM4A Jiritsu loader (`.S` constructor) was built. The existing ones are
  `jiritsu_ram_loader_ilce7m3.S`, `a6700_jiritsu_loader.S` and the generic `jiritsu_ram_loader.S`.
- This does not change the E0828 §5 conclusion for anyone acting today: the route is a static
  candidate only.

## 4. If pursued next

1. Re-derive the 1.13 AdjustControl code map (from `adjstctl.elf` / `libInfraMediaCommon.so`).
2. Retarget a Jiritsu loader for the 7RM4A (as 7M3 → 7RM4A), carrying a first-write `libJit.so`.
3. Dry-run in a `-M sony-a7rm4a` service harness, if one can be built.
4. Only then, with the owner's explicit approval and a 7RM4A on 1.13 they can risk, the owner runs
   the host steps and installs the loader alone, verified with the physical test report template.
