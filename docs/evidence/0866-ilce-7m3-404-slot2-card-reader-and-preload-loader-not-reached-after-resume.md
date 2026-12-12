# E0866: ILCE-7M3 4.04 real body. The slot 2 card reader works; boots, including after a battery pull, resume a warm-boot image, so an `/etc/ld.so.preload` loader never reaches `im.elf`

Date: 2026-12-07/08. Body: one physical ILCE-7M3 on firmware 4.04, driven by its owner.
- **Transport:** the E0811 Jiritsu RAM route (`tools/research/run_a7m3_ram_test.py` sequence).
- **Reading results:** a read-only `GET_FILE2` reader fetched each worker's report from `/tmp_bt`.
- **Permissions:** the owner approved every camera command individually.
- **Not used:** flashing, `/dev/mem`, and the USB debugger.

Labels: [C] confirmed by a camera receipt or a QEMU run, [I] inference, [A] assumption, [O] owner statement.

> **Revision history.**
> 1. The first version concluded that a battery pull resumes a warm-boot image, but the boot it relied on had
>    **no** battery pull. The owner had not restarted the camera at all ([O]).
> 2. The second version therefore withdrew that conclusion.
> 3. The third version added a dedicated probe on the stock body right after an owner-confirmed battery
>    pull (section 3, step 8). It shows the same warm-boot-image resume, so the conclusion now rests on a
>    matching observation.
> 4. The fourth version added an offline map of the 4.04 WBI (section 6, no camera access): the resumed
>    image is the factory image shipped in the firmware package, and the WBI controls match the ZV-E10 ones.
> 5. This version adds section 6.8: the processes that are created after a resume, as leads for a
>    trigger-based loader.

## 0. Short answer

- [C] **Slot 2 is readable from Linux.** On this body the card in SLOT 2 (controller `mmc0`) is `/dev/mmca1`
  (250:11, kernel names `mmca10`/`mmca10p1`). Raw `dd` reads of sectors 0, 1 and 2048 return data;
  sector 0 starts `eb 76 90 "EXFAT   "`.
  - The Slot 1 card (UHS-II, `mmc-pci`) is `/dev/mmcb1`. With the card in slot 2, `/dev/mmcb1` gives ENXIO.
  - An earlier read with the card in slot 1 gave EIO on raw reads.
  - This narrows the `card_read.c` comment from PR #1253: the reader works on this body when the card is in slot 2.
- [C] **The repository card reader works on the real body.** `mlv2_card_read.elf` was built from
  `tools/native_camera/mlv2/card_read.c` at `76e5cd24` (13,888 B, SHA-256 `4adce4da…`) and inserted into an
  E0811 RAM pack.
  - It found and extracted a 901,120 B `MLV2.TAR` from the root of an exFAT card in slot 2.
  - The guard installed, and the seventh **Mods** tab appeared (owner observation).
  - This is the first real-body confirmation of the E0681/E0806 card path on an ILCE-7M3.
- [C] **A persistent preload install completes cleanly:**
  - `/setting/mlv2/lib/hook.so` (the E0806 hook, im.elf-only), a worker, a pinned backup `MLV2.TAR` and the
    card reader were written;
  - read-only `dosfsck -n` passed on `/setting` (`nflasha2`) and `/etc` (`nflasha10`) before and after
    (rc=0, 847 → 785 free clusters);
  - an `LD_PRELOAD` test load mapped the hook, and only then was `/etc/ld.so.preload` written;
  - the installer reported `INSTALL_DONE`.
- [C] **A battery pull resumes a warm-boot image.** On the stock body, about 33 s after an owner-confirmed
  battery pull ([O]; the camera was switched off with the power switch first, then the battery was removed):
  - `/proc/uptime` read 33 s and `/tmp_bt` was empty;
  - `dmesg` showed `[LIRO]: liro resume (WBI)`, `PM: resume of devices complete` and
    `Restarting tasks ... done.`;
  - `bootin.elf`, `ash` and `im.elf` had the same pids (155, 162, 163) and start ticks (95, 101, 102) as on
    every other boot observed.

  [I] The firmware restores a stored image of user space. `im.elf` is never executed again, so a preload line
  written after the image was made never reaches it. The empty tmpfs and the reset uptime show that the
  restored image predates every tmpfs this work created.
  - The switch-off just before the pull did not save the running state: `/tmp_bt`, mounted by the previous
    uninstall run in that session, was gone.
  - [A] A pull with the camera switched on was not tested separately. It ends in the same power loss.
- [C] **The boot after the install was the same kind of resume.** The owner did not restart the camera
  ([O]). [I] It most likely went to sleep on its own (power save or USB disconnect) and was woken.
  - On that boot `/tmp_bt` was empty and uptime read 163 s.
  - `dmesg` showed `PM: Waking up from system sleep` and `liro resume (WBI)`.
  - `im.elf` was pid 163, tick 102, and its `maps` had no `/setting` mapping.
  - The only process mapping `hook.so` was the probe's own `sh`: processes created after the resume read
    `/etc/ld.so.preload`, and the hook returns at once outside `im.elf`.
  - No worker receipt and no `/etc/mlv2_fails` existed.
- [C] **Offline: the body resumes the factory image from the 4.04 package** (section 6). The packaged
  `nflasha5` is a WBI1 image whose decoded memory holds `task_struct` records for `bootin.elf`, `ash` and
  `im.elf` with exactly the pids seen on the body (155, 162, 163). The kernel exposes the ZV-E10 controls
  `/sys/power/image_{mode,dev,mem,drop}`, and the command line sets `warm.mode=2` and `warm.ignore_drop=1`.
  [I] Stock firmware never rebuilds the image in normal use, so a preload line could only act after the
  image is dropped. That is a write to the boot image and stays out of scope.
- [C] **Uninstalled in two passes.**
  - Pass 1 removed the preload line and every file not in use, and left `lib/hook.so`, which its own `sh` had
    mapped (`UNINSTALL_PARTIAL`).
  - After a battery pull, pass 2 removed `/setting/mlv2` (`UNINSTALL_DONE`).
  - The body is back to its stock files.

## 1. What this changes

- [C] **E0806 (QEMU) and E0681 (ILCE-6400A, QEMU) show persistence only across QEMU cold boots.** QEMU runs
  `/sbin/init` from scratch on every start. The real ILCE-7M3 4.04 resumes its warm-boot image after a power
  cycle, after sleep and after a battery pull.
  - A user-space preload loader therefore does not load on this body, as installed here.
  - [I] The same may hold for other bodies with LIRO WBI, including the ILCE-6400/6400A, whose
    physical SD boot is still unverified (E0681).
- [I] **A preload line would act only on a boot that builds a new image.** That means a boot where the WBI
  is absent or invalid.
  - If such a boot happens while the line exists, the hook, the worker and possibly a guard-installed
    `im.elf` would run before the new image is taken, and could be captured inside it.
  - When the firmware takes or rebuilds the image is not mapped. Treat this as an open risk.
- [C] **Kit refusal rule.** A RAM kit refuses to run while `/tmp_bt` is still mounted from an earlier kit in
  the same image session.
- [C] **ZV-E10 lead, now mapped offline (section 6):** the ZV-E10 notes
  (`research/zve10/research/firmware/yuy2_transport_v37_event_yc/README.md` and
  `research/zve10/docs/archive/agents/STATE.md`) document `image_drop` and `image_mode`. The 4.04 kernel has
  the same four attributes, and their store handlers sit at the same addresses.

## 2. Inputs and tools

| Item | Identity |
| --- | --- |
| Card reader in the RAM pack and installer | `mlv2_card_read.elf` 13,888 B, SHA-256 `4adce4dae4e1e6c1fdc25b36071ce9f8f0b72a6dcef40a495ad9cfad92ba9c26a` (from `card_read.c` at `76e5cd24`) |
| Read-only slot survey worker (local) | SHA-256 `3d45e010…`: `/proc`, `/sys`, `/dev` listings, `dmesg`, three 512 B `dd` reads per node |
| Persistent installer libJit (local, not published) | 7,288 B, SHA-256 `9d7a8ba8b186cb850a9a2e7977f7d6ec35ddba62839e281304351315f63c14c7`; bundle 931,840 B `557f8873…` |
| Preload hook | E0806 `hook_persist` build, 984 B, SHA-256 `ca428bf6…` (exits after one `readlink` unless `/usr/bin/im.elf`, uid 0) |
| Resume probe | `tools/native_camera/mlv2/probe_wbi_resume_ilce7m3.sh` (this change), libJit 2,808 B `6f2383553b262d19b296e1043059a838b08f25eb286879bbfd54445352b1d50a` |
| Uninstaller libJit (local) | 3,824 B, SHA-256 `d4d990f4dfe81c93f7929975f2926b71a412efab50d6b8d3f4bfee0820907688` |

**Why the installer is not published:** the route does not load on this body. A tool that writes
`/etc/ld.so.preload` while the WBI rebuild behaviour is unmapped would invite the risk described in section 1.

Its safety design was QEMU-verified. It is described here so it need not be rediscovered:
- the hook alone in a directory that is never written after install;
- every file written as `.new`, checked, then moved into place;
- a fail counter in `/etc`, not on the hook's partition (three failed boots create `disable`);
- a read-only `dosfsck -n` gate before writing;
- an `LD_PRELOAD` test load before the preload line is written.

## 3. Sequence and observations (UTC 2026-12-08, host clock)

1. **Slot survey (read-only).** `/proc/partitions` listed `250 10 mmca10` and `250 11 mmca10p1`
   (124,852,224 blocks).
   - `/dev/mmca1` sectors 0, 1 and 2048 read with rc=0. Sector 0 is an exFAT boot sector.
   - `/dev/mmcb1` and `/dev/mmcb`: `No such device or address`.
2. **RAM pack with the card reader (owner run).**
   - First attempt: the kit exited because `/tmp_bt` was still mounted by the survey.
   - After a battery pull: the Mods tab appeared, loaded from `MLV2.TAR` on the slot 2 card.
3. **Install** at 01:37:05 (uptime 126–141 s). Report lines:
   - `dosfsck rc=0` (twice per partition);
   - `bundle.tar: OK`;
   - six `…: OK` lines after `drop_caches`;
   - `test load OK`;
   - `INSTALL_DONE`.
4. **01:38:33:** the install report was readable.
5. **01:42:26:** no restart by the owner ([O]), yet the install report was gone and there was no worker
   receipt.
6. **Probe** at 01:44:37 (uptime 163 s, `tmp_bt_was_mounted=no`). The findings are listed in section 0.
7. **Uninstall.**
   - Pass 1, at uptime 373 s: `UNINSTALL_PARTIAL`.
   - Battery pull, then pass 2 at 01:50:34 (uptime 41 s): `UNINSTALL_DONE`.
8. **Battery-pull probe on the stock body** at 02:06:57. The owner switched the camera off, removed the
   battery, refitted it and powered on ([O]):
   - uptime 33 s, `tmp_bt_was_mounted=no`, no `/etc/ld.so.preload`;
   - `dmesg`: `liro resume (WBI)`, `PM: resume of devices complete after 1.100 msecs`,
     `Restarting tasks ... done.`;
   - processes: `im.elf` pid 163 at tick 102, `bootin.elf` 155 at 95, `ash` 162 at 101.

## 4. QEMU lessons kept

These came from runs on disposable qcow2 overlays, before the hardware step:
- [C] **Deleting a mapped `hook.so` on vfat** keeps its clusters until the last unmap. A power cut then leaves
  lost clusters (`dosfsck -n` rc=1, "Reclaimed 3 unused clusters"). The uninstaller therefore leaves in-use
  files for a second pass after a battery pull.
- [C] **Overwriting a preloaded library in place** faults processes that already map it. Replace it only
  with `mv`.
- [C] **A truncated preloaded hook** makes `bootin.elf` fault. Sony's exception monitor then reboots the
  camera into a loop with no `im.elf` and no USB. Never write the hook while the preload line exists.

## 5. Next boundary

- **Mapped offline (section 6):** the WBI driver and its sysfs, where the image comes from, what invalidates
  it and what runs after a resume.
- **No safe persistent route was found.**
  - A preload line acts only on a cold boot, and a cold boot needs the image dropped (a boot-image write).
  - [I] With `warm.mode=2`, a later image build could capture the hooked state, and the trigger for an
    on-camera build is not fully mapped.
  - No stock code runs a file from `/etc` or `/setting` after a resume.
- **Open, offline only:**
  - which producer sends off factor `0x27`, the only factor that makes `im.elf` write `warm`;
    - **Narrowed for the ILCE-6400 8.2.6.0 (2026-12-10, [E0895](0895-ilce-6400-8260-power-switch-off-is-suspend-to-ram-with-ddr-self-refresh.md)):** upm never builds `0x27`; the Senser command `SET_OFF_FACTOR` (category `0x0D03`, code `0x1D`) posts it, the factory snapshot-rebuild path; in `libObj.so`, `OFF_BY_BIS` (`0x21`, no producer found) and two routes, apparently test-only, can. The ILCE-7M3 4.04 files were not re-read.
  - whether a cold boot without the image is viable on this body (QEMU always boots cold).
- **Verified way to load mods:** the E0811 RAM route with `MLV2.TAR` on the slot 2 card. It must be
  repeated after every battery pull.

## 6. Offline map of the 4.04 warm-boot image (no camera access)

Labels as above. [C] here means confirmed by static analysis of the preserved package or by the tool below,
not by a camera.

**Inputs and tool**

| Item | Identity |
| --- | --- |
| Packaged WBI `0700_part_image/dev/nflasha5` | 31,448,352 B, SHA-256 `112e5efe2845df2861b3b1dbae6ce84f7e2b5cf2098115b4cb511aa96b60a325` |
| Kernel `nflasha3_unpacked/vmlinux.bin` (loaded at `0x60108000`) | SHA-256 `175df4fc47ddf51c1677cb71066e76552c62cfbe0df1ea5fe752589098a06f4d`, symbols from `artifacts/analysis/a7iii-4.04/kallsyms.json` |
| Modules | `nflasha15_unpacked/kmod/{liro,upm,backup}.ko` |
| Map tool (this change) | `python -m tools.research.wbi_map_ilce7m3 --report <file>`: read-only, reuses `tools/research/wbi_memory.py`, reports only addresses, sizes and parameter values |
| Disassembly | Apple LLVM 21 `objdump --triple=armv7a-none-eabi` on the raw kernel wrapped in a one-section ELF (scratch only) |

### 6.1 What "liro resume (WBI)" is

- [C] **Two cooperating parts.**
  - Linux side: Sony SSBoot (`kernel/power/ssboot/{image,pgbmp,proc}.c`) and the CXD900x0 warm-boot writer
    (`wbi_*`, `cxd_create_warmbootimage`, `warm_boot_pm_{begin,prepare,finish}`).
  - RTOS side: `liro.ko` (`Etools-LIRO_171H`, "4-MUSASHI") loads the RTOS images (magic `ORIL`). On a wake
    it restores its own state and prints `[LIRO]: liro resume (WBI)`.
- [C] **The image header's resume vector is `0x124e1c`.** That is the physical address of
  `cxd900x0_cpu_resume_ssboot` (VA `0x60124e1c`).
- [C] **`cxd900x0_pm_enter` handles the wake.** It runs `pm_get_state() == 4` and `!pm_is_mem_alive()`,
  then clears the log buffer, prints `WARMBOOT` and calls `ssboot_setmode`. The generic path then prints
  `PM: Waking up from system sleep` and `Restarting tasks`, as seen on the body.
- [I] **Why RAM is always lost.** `upm.ko` names `/sys/module/pm/parameters/ddr_ctrl` and `dpd,dpd`, so
  power-off can put DDR into deep power-down. That fits the empty `/tmp_bt` after both a switch-off and a
  battery pull.
  - **Narrowed for the ILCE-6400 8.2.6.0 (2026-12-10, [E0895](0895-ilce-6400-8260-power-switch-off-is-suspend-to-ram-with-ddr-self-refresh.md)):** there `dpd,dpd` is written only for an off of type `0x1C` (forced when backup item `0x920020` is non-zero); a power-switch OFF (factor 7, type `0x1B`) writes `mem` with the command line's `pm.ddr_ctrl=sref`, so DRAM stays in self-refresh, and the owner saw RAM survive OFF/ON on that body. This 7M3 observation is not re-examined.

### 6.2 Where it lives and where it comes from

- [C] **The firmware package carries a complete image.** `nflasha5` in the 4.04 package has:
  - magic `WBI1`, version `0x20060224`, flags 9;
  - 617 sections, 0x1db9000 compressed bytes, 0x7b62000 (129,376,256) expanded bytes.
- [C] **It is the image the body resumes.** The decoded memory holds `task_struct` records whose `comm`
  and pid/tgid (228 bytes before `comm`) match the body exactly:
  - `bootin.elf` 155, `ash` 162, `im.elf` 163;
  - the same 4.04 kernel banner;
  - a saved command line with `warm.mode=2`.
- [I] **The updater writes it.** The firmware updater writes this partition, so every 4.04 body starts from
  Sony's factory snapshot.
  - Reinstalling the official firmware should restore a stock image. This is untested.

### 6.3 When an image is built

- [C] **Kernel build paths.**
  - `ssboot_prepare` is called from `suspend_devices_and_enter`, and `/proc/ssboot` accepts `snapshot`,
    `shutdown` and `reboot`.
  - `warm_boot_pm_begin` acts only for target state 4 (`warm`), with `image_mode != 0` and a registered
    device.
  - `cxd900x0_create_warmbootimage` builds an image and, for SSBoot state 2, reboots (`em_reboot`).
- [C] **Stock user space never calls the build controls.**
  - No root-filesystem file names `/sys/power/image_*`.
  - Only `bin/swap_prepare.sh` names `/proc/ssboot`, and only for `/proc/ssboot/swapfile`.
  - `im.elf` writes `warm` to `/sys/power/state` only for off mode `0x27`, and `mem` otherwise (E0799).
  - `upm.ko` handles off factor `0x27` next to `ssboot_is_profiling` and
    `ssboot_optimizer_stop_profiling`.
  - [I] Factor `0x27` is the factory profiling and image-build path. Its producer is not mapped.
- [C] **Settings saves do not drop the image.**
  - `backup.ko` `backupfile_save` and `backupfile_save_file` call the exported `wbi_drop`. Their callers
    include `backup_suspend`, `backup_shutdown`, `Backup_sync_all` and the Senser save command.
  - `wbi_drop` returns 0 without dropping when the ignore word (`+0x2c` of the WBI state at `0x604ff780`)
    is set.
  - Both `kemco.txt` files set `warm.ignore_drop=1`.
  - [I] The ignore word is loaded from `warm.ignore_drop`, so a settings reset leaves the image in place.
    This is not tested on hardware.

### 6.4 What invalidates it

- [C] **`/sys/power/image_drop`.** Writing `1` calls `_wbi_drop` directly and bypasses the ignore word.
  When `image_mode != 0` and a device and buffer exist, it zeroes a 512-byte buffer, writes sector 0
  (count 1) and prints `dropped wbi`.
- [C] **Other drop paths that do nothing with the stock command line:**
  - `wbi_resume_drop` (from `cxd900x0_pm_finish`) needs `warm.resume_drop` (0);
  - `upm_senser_wbi_drop` (a Senser command) and `cxd900x0_pm_prepare` (when `udif_driver_suspend` fails)
    go through the ignored `wbi_drop`.
- [C] **During a build only.** `warm_boot_pm_prepare` drops the image when files are still open
  (`some files are still opened, stopping all of operations`).
- [I] **Other ways to lose the image:** a firmware update rewrites it, and a header or checksum failure in
  the loader forces a cold boot.

### 6.5 The sysfs controls, as on the ZV-E10

- [C] `create_warm_boot_proc` registers four mode-0644 attributes on `power_kobj`.

  | Attribute | show | store |
  | --- | --- | --- |
  | `/sys/power/image_mode` | `image_mode_show` `0x6011bb08` | `image_mode_store` `0x6011b4bc` |
  | `/sys/power/image_dev` | `image_dev_show` `0x6011ba60` | `image_dev_store` `0x6011bb38` |
  | `/sys/power/image_mem` | `image_mem_show` `0x6011b9cc` | `image_mem_store` `0x6011b744` |
  | `/sys/power/image_drop` | `image_drop_show` `0x6011b504` | `image_drop_store` `0x6011c248` |

  - `image_mode_store` stores the digit for `0` to `3`, returns `-EINVAL` above `3`, and returns 0 without a
    change below `0`.
  - The `image_drop_store` and `image_mode_store` addresses are the ones the ZV-E10 notes cite for that
    kernel.
- [C] **Command-line parameters.**
  - `0800_appli/setting/kemco.txt` sets `warm.mode=2`, `warm.tmo=100000`, `warm.resume_drop=0`,
    `warm.boot_drop=0`, `warm.ignore_drop=1`, `basic.prof_path=/log/ssbi_prof.bin` and
    `cmpr.path=/system/sabin/ssboot.bin`.
  - The updater `kemco.txt` sets `warm.boot_drop=0` and `warm.ignore_drop=1`.

### 6.6 What runs after each resume

- [C] **Nothing is executed again.**
  - The kernel thaws the existing tasks.
  - `upm.ko` drives `UPM_CMD_LIRO_RESUME` and `UPM_CMD_IM_RESUME` to the processes that are already
    running.
  - `im.elf` and `bootin.elf` both contain the string `dummy_susres` (suspend/resume message names).
  - `backup_resume` reloads backup data.
- [I] **No resume hook was found.** No stock path re-reads `/etc/ld.so.preload` or runs a script or library
  from `/etc` or `/setting` after a resume. A resume hook would need code that is already inside the
  restored image.

### 6.7 Consequence for a persistent loader

- [I] **The only way in is a cold boot, and it is not safe.**
  - A preload line acts only on a cold boot, and on 4.04 that needs the image dropped (`image_drop` or a
    header write on eMMC). That is a boot-image write, outside this work's no-flash rule.
  - It is unknown whether this body cold-boots cleanly without the image.
  - With `warm.mode=2`, any later image build (the `warm` / SSBoot path above) could capture the hooked
    `im.elf`. The ZV-E10 work wrote `image_mode=0` before each reboot to stop that.
- **Recommendation:** keep the E0811 RAM route.

### 6.8 Processes created after a resume (leads for a trigger-based loader)

This follow-up looked for any process that is created after a resume, because such a process reads
`/etc/ld.so.preload`.

- [C] **The guard does not need to start inside `im.elf`.** `mlv2_guard` attaches to an `im.elf` that is
  already running (`PTRACE_ATTACH` on every thread, write, read back), as in the real-body RAM route
  (section 0). A root process created after a resume could therefore run the same launcher.
- [C] **New processes read the preload line after a resume.** The probe's own `sh` mapped `hook.so` and
  exited normally (section 0).
- [C] **User space in the factory image** (the `task_struct` scan of 6.2) is `launch_shell.elf` (pid 1),
  `bootin.elf`, `ash` and `im.elf` (130 threads). `bsa_server`, `wpa_supplicant` and `orb-server` are
  absent, so they are created after a resume whenever they are used.
- [C] **`im.elf` libraries that create processes** (all targets are dynamic executables):
  - Bluetooth: `libBTUtils.so` mounts a tmpfs on `/tmp_bt` (`BTUtils_::CTmpDir::mountPartition` checks
    `/proc/mounts`, then calls `mount`) and runs `system("/usr/bin/startBTCore.sh &")`. That script starts
    `bsa_server`.
  - Wi-Fi: `libNetService.so` calls `fork` + `execvp` for `wpa_supplicant`, `pump`, `dhcpd`, `wl`, `ping`,
    `pidof` and `busybox killall`.
  - Remote control: `libInfraWebApi.so` runs `/usr/bin/WebApiLauncher.sh &`, which starts `orb-server`.
  - USB: `libUsbChargingApp.so` runs `system("ujlog.elf usb > /log/blog_usb.txt")`. [I] When is not mapped.
  - `im.elf`'s own `dosfsck` / `e2fsck` / `sen.elf` launches belong to its start-up path, which runs only on
    a cold boot.
- [C] **No kernel-spawned helpers.**
  - The kernel holds no `/sbin/hotplug`, `/sbin/mdev` or `/sbin/modprobe` path, and none appears in the
    image either.
  - No module imports `call_usermodehelper*`.
- [C] **No code on writable partitions.** Code lives on `/usr` (`nflasha15`, ext2 or cramfs) and
  `/system` (`dnflasha3`, compressed). `/setting/env.txt`, `/setting/mode/dmode` and `/setting/sen/smode`
  are read by `/sbin/init`, which runs only on a cold boot.
- [C] **Bluetooth conflicts with the RAM kit.** `ram_kit_ilce7m3.c` refuses to run when `/tmp_bt` is
  already a mount point, and Bluetooth mounts its own tmpfs there.
  - [I] With Bluetooth on, the E0811 RAM kit is expected to exit without loading.
  - A persistent launcher must use another mount point.
- [I] **A trigger-based variant of the QEMU-verified hybrid loader is the remaining candidate.**
  - The hook would act in a permitted trigger process (for example `bsa_server`) instead of `im.elf`, and
    run the pinned launcher once per power-on.
  - Because the body never re-executes its start-up processes, a faulting hook would no longer cause the
    cold-boot reboot loop seen in QEMU (section 4), unless the trigger itself fires on every power-on.
  - Not built or tested.
  - Next step, read-only: a RAM-only exec watcher (`inotify` on `/lib` plus a `/proc` scan) during
    Bluetooth, Wi-Fi and USB actions, to learn which triggers exist and whether one fires on every
    power-on.

