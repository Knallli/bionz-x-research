# E0895: ILCE-6400 8.2.6.0 power-switch OFF is suspend to RAM with DRAM self-refresh; off factor `0x27` has no known normal-use producer

Date: 2026-12-10. Static analysis of one owner's ILCE-6400 2.00 (build 8.2.6.0) flash dump, plus the owner's earlier live notes on the same body. No camera contact and no emulator run for the static analysis. The dump is not in this repository. Updated the same day with a static read of `libObj.so` (short answer 4, the lever's off type, short answer 6, Not established), and again with a read-only check on the physical body (Physical camera confirmation, 2026-12-10). Updated again the same day with WiFiSync loaded through power-switch OFF/ON cycles and a battery-pull control (Physical camera with WiFiSync loaded, 2026-12-10).

For the ILCE-6400 8.2.6.0 this narrows E0866's open item "which producer sends off factor `0x27`, the only factor that makes `im.elf` write `warm`" (`docs/evidence/0866-ilce-7m3-404-slot2-card-reader-and-preload-loader-not-reached-after-resume.md:169`) and narrows E0866's [I] "Why RAM is always lost" (`:201`). E0866 is an ILCE-7M3 4.04 record; nothing here was read from a 7M3 file.

Labels: [C] confirmed by decompilation, disassembly or a byte read in the owner's files; [O] owner observation on the same body, without a captured log; [P] read on the physical body over the service shell, the native USB debugger's `exec`, or from WiFiSync's own `/status` over Wi-Fi, with the raw output kept by the owner (not in this repository); [I] inference.

Addresses: `im.elf` is an `ET_EXEC` file, so its addresses are file virtual addresses. `upm.ko` is relocatable; its addresses here are Ghidra's, which are the objdump `.text` offset plus `0x10000` (Ghidra `0x1B380` is objdump `b380`). `libObj.so` addresses are Ghidra's too: the ELF virtual address plus `0x10000`.

## Short answer

1. [C] The power switch is upm off factor 7, one of the "normal user" off factors (`k_upm_is_normal_user_off_factor`: 7, 10, `0xB`, `0x28`); E0525 logged `EV OFF add_off_factor: 0x7 :0x920168` for the lever in QEMU (`docs/evidence/0525-qemu-a6400-ulogio-queue-unblocks-appframework.md:36`). `im.elf` stores word `[1]` of upm's `0x00920143` (the off factor) at `0x14ED8`, and on `0x0092014F` calls `0x93D8(0x14ED8 == 0x27)`. Factor 7 therefore writes `mem` to `/sys/power/state`.
2. [C] `mem` keeps DRAM contents. The operational kernel command line on `nflasha2` sets `pm.ddr_ctrl=sref pm.ddr_ctrl2=sref` (the kernel accepts `no`, `sref` or `dpd`), so DRAM sits in self-refresh during the suspend. The only code that switches to deep power-down is `k_upm_snd_hcrn_ura` (`0x1B948`), which writes `dpd,dpd` to `/sys/module/pm/parameters/ddr_ctrl` only when the off type is `0x1C` and the factor is not `0x27`.
3. [C] `add_off_factor` (`0x19590`) forces type `0x1C` when backup item `0x920020` is non-zero, and otherwise maps any type other than `0x1B` or `0x1C` to `0x1B`. In the owner's saved `Backup.bin`, `0x920020` is `0`. Type `0x1C` also calls `k_upm_set_sus_error`, which marks it as the error class of off.
4. [C] upm never builds factor `0x27` itself: every immediate `0x27` in `upm.ko` is a compare (`active`, `k_upm_snd_hcrn_ura`) or a byte offset in two Senser parsers. `upm_senser_set_off_factor` (`0x1E798`) posts `0x00920141` with factor, type and sub-code taken straight from the command words, sender `0x0092026F`; the service command table on `nflasha6` lists it as `#401D,1D,SET_OFF_FACTOR,P4,3,P4,1,0092026F` in category `0x0D03`, next to `#001E,1E,WBI_DROP`. On factor `0x27`, `active` sleeps 2 s and stops SSBoot profiling first (`ssboot_is_profiling`, `ssboot_optimizer_stop_profiling`): the factory profile-then-snapshot flow. [C] In `libObj.so`, M_ROOT `ActionReqPowerOff` maps an app key to the off factor through a 39-row table at `0x130FF88` (`getPmOffFactor`, `0x6C5268`), and that table maps `OFF_BY_BIS` (key `0x21`) to factor `0x27`; a search of `libObj.so` found no producer of key `0x21`. [C] Two `libObj.so` routes pass a raw factor to `requestPowerOff` (`0x3990B0`), so either could carry `0x27`: `testSetCautionOffFactor` (`0x6C24D4`) passes a number from a test command, and InfraInput's `Reboot` (`0x873AEC`) takes it from byte 2 of a record word at the call site `0x8742FE`. [I, medium] Both are test channels (the second belongs to InfraInput's ilog key-record and replay harness; its record table was not traced). [I, medium] Nothing in normal shooting sends `0x27`.
5. [O] On the same body, power-switch OFF then ON after 5 s, after 10 s and after an overnight OFF kept the boot id, uptime, loaded kernel modules and tmpfs contents; after a 60 s battery pull, `dmesg` began with `WARMBOOT`. [P] A logged 10 s OFF on 2026-12-10 kept the boot id (Physical camera confirmation), and WiFiSync's `/status` `uptime_ms` never reset across twelve OFF/ON cycles of up to 30 s; [I] so the mod stayed loaded (Physical camera with WiFiSync loaded).
6. [I] So on this build a RAM-only mod survives a power-switch OFF/ON. It is lost when DRAM loses power (battery pull or a flat battery), on a type `0x1C` off, on a crash restart through the exception monitor, or after a service-mode restart; each of these resumes Sony's factory snapshot. [C] Named type `0x1C` offs: `libObj.so` `ExeColdOff` (`0x8E5C9C`) sends factor `0x14` (`OFF_BY_SALVAGE`) or `0x1D` (`OFF_BY_MEDIA_THERMAL`), always type `0x1C`, so by short answer 2 these offs write `dpd,dpd` and RAM is lost.

## The chain

### Power switch to upm: off factor 7, type `0x1B`

- [C] An off request is upm message `0x00920141` with words `[1]` off factor, `[2]` off type and `[3]` sub-code. `k_upm_off_factor_handler_active` (`0x1B330`) copies them into the current-off record (`0x26AB4..0x26AC0`) and the strongest-off record (`0x26AC4..0x26AD0`), then sends `0x00920143 {factor, type, sub}` toward the app queue `0x920168`.
- [C] `add_off_factor` (`0x19590`) normalises the type (short answer 3). `0x26AF4`, its cached copy of backup item `0x920020`, is written only by `k_upm_Backup_read_off_factor` (`0x190F4`, `Backup_read(0x920020)`).
- [C] Factor classes: normal user off 7, 10, `0xB`, `0x28`; auto power-off (`is_APO_off_factor`) 8 and 9; a higher factor is "stronger" (`a_is_stronger_off_factor`).
- [C] The `libObj.so` sender: `requestPowerOff` (`0x3990B0`) posts `0x00920141 {factor, type, sub}` to upm with sender `0x920168`, the sender in E0525's `add_off_factor` log line. It has three callers: a recovery reset (`0x37EAF8`, fixed factor `0x14`), `testSetCautionOffFactor` (`0x6C24D4`) and the M_ROOT dispatcher (`0x6C4A38`). In the dispatcher, case `0xB` is `ActionReqPowerOff`: the factor comes from event param `0x105` through the table at `0x130FF88` (`OFF_BY_KEY`, key `0x0E`, gives factor 7), and the type from param `0x106` (`getPmOffType`, `0x6C52D0`): absent gives `0x1A`, which upm turns into `0x1B`; 2 gives `0x1B`; 3 or any other value gives `0x1C`.
- [I, high] The lever is `ActionReqPowerOff` with key `0x0E`: E0525's factor 7 and sender `0x920168` fit it, and the other two callers use a fixed factor or a test number.
- [I, high] The A6400 lever sends type `0x1B`: the ILCE-7M3 lever carried `0x1B` in QEMU (`docs/evidence/0799-ilce-7m3-avcam-suspend-ter-tsk-stall-and-power-lever-chain.md:176`), and by the rule above the lever reaches upm as `0x1B` unless whoever posts its event sets param `0x106` to 3 or another unsupported value. That producer was not found (see Not established).
- [C] The owner's `Backup.bin` (BK4, read with `src/a6400/execution/backup_service.py` `search_id`): item `0x920020` = `00`, so no off is forced to type `0x1C` on this camera. This is the last saved file; the live RAM copy was not read.

### upm to `im.elf`: the factor becomes `im.elf`'s mode word

- [C] `inacting_app2` (`0x1A8C8`) re-sends `0x00920143` with the current-off record to `im.elf`'s queue `0x920169`.
- [C] `im.elf` dispatcher `0x9A5C`, case `0x920143`: `0x14ED8` = word `[1]` (the off factor), `0x14D18` = word `[2]` (the type); boot state `0x14ED4` = 8 if the factor is `0x27`, 4 if the type is `0x1B`, else 1; then `0xAF60`. `0x14ED8` has two references: this store (`0x9B22`) and the read for `0x92014F` (`0x9C54`).
- Naming: E0866 calls `0x27` the "off mode" and E0799 calls the same word the "mode word"; in upm's own terms it is the off factor (word `[1]` of the off command), and E0799's "factor `0x1B`" is upm's off type.

### upm `inactive` to `im.elf` `0x93D8`: `mem` unless the factor is `0x27`

- [C] `k_upm_off_factor_handler_inactive` (`0x1A350`), on `0x92014E`: state `0x22`, `dmm_pre_suspend()`, logs `EV OFF Warm boot` when `0x18E5C()` is true, then sends `0x0092014F {[1] = 0x18E5C()}` to `im.elf`. upm's `inactive` state is the only sender of `0x0092014F` (E0799:150).
- [C] `0x18E5C` is true when backup item `0x510023` is non-zero, the type is `0x1B` and the factor is 7, 8, 9, 10, `0x17` or `0x1F`. The owner's `0x510023` is `02`, so a lever OFF logs `EV OFF Warm boot`. `im.elf` ignores that word: its `0x92014F` case calls `0x93D8(0x14ED8 == 0x27)`. [I] "Warm boot" in that log line is Sony's name for the fast resume, not the `warm` state string; the line does not mean a snapshot write.
- [C] `0x93D8` (the writer E2760 found, same addresses in 8.2.6.0): argument 1 writes `warm` (string at `0xBF6F`); otherwise, unless bit 2 of `0x14EE8` is set, it writes `mem` (`0xBF74`). Its only caller is `0x9A5C`. Bit 2 of `0x14EE8` is set only by the `im.elf` argument `dummy_susres` in the argv parser `0xA4E8`; with it nothing is written (a test mode).

### What `mem` does to DRAM

- [C] The kernel parameter `pm.ddr_ctrl` accepts `no`, `sref` or `dpd` (kernel strings `pm.ddr_ctrl`, `pm.ddr_ctrl2`, `Usage: %s={no|sref|dpd}`), and the owner's operational command line sets both to `sref` (short answer 2).
- [C] `k_upm_snd_hcrn_ura` (`0x1B948`) is called only from `inacting_im2` (`0x1BA94`); it is the only writer of `dpd,dpd` (short answer 2).
- [C] The same function sends the sub-micro an end-of-off record (`k_upm_snd_front_enddata`, queue `0x28023B`) whose byte 4 bit 0 is 1 for type `0x1B` and 0 for `0x1C`, and whose byte 8 is the off factor. [I] That bit plausibly tells the sub-micro whether to keep DRAM powered; the sub-micro firmware was not analysed.
- So E0866:201's "RAM is always lost" does not hold for a normal power-switch OFF on this ILCE-6400 8.2.6.0: DRAM stays in self-refresh [C for the Linux side; I for the sub-micro side, consistent with the owner's live OFF/ON sessions in short answer 5]. It holds for a type `0x1C` off or a body with `0x920020` set. The ILCE-7M3 4.04 observation behind E0866:201 (an empty `/tmp_bt` after a switch-off) is not re-examined here.

## Other findings

- [C] On factor 7 the upm `active` and `inacting` paths differ from power-save (factor 8) only by a lens-retract message and the factor byte sent to the sub-micro; both reach the same `0x92014F` message and the same `0x93D8(0)` `mem` write. [I, high] WiFiSync's pre-suspend teardown on `im.elf`'s `/sys/power/state` writer (E2760) therefore runs on every power-switch OFF too, and its cold start after the resume should bring the AP back as after a power-save sleep.
- [I, high] E0411's preload debug daemon alive as PID 700 after a battery-out boot (`docs/evidence/0411-p4-preload-isolation-result.md:70`, `:80`) fits the warm-resume model: the snapshot's own processes have low PIDs, every process created after a resume reads `/etc/ld.so.preload` (E0866), and that test created several (a Wi-Fi activation and a USB reconnect). It does not show that `im.elf` was cold-started. Which process loaded the launcher was not checked.

## Physical camera confirmation, 2026-12-10

This section is a physical observation, not static analysis: a read-only check on the same ILCE-6400 2.00 (8.2.6.0) body through `pmca-console serviceshell` over USB, with the owner present. No mod was loaded and nothing was written to the camera.

- [P] `/proc/cmdline` contains `warm.mode=2` and `wbimem=0x3916000@0x20200000`, the values already recorded live on an ILCE-6400 2.00 in E0073 (`docs/evidence/0073-live-hardware-ground-truth-and-a6400-boot-telemetry.md:17`) and E0084 (`docs/evidence/0084-live-hardware-touch-subsystem-and-input-event-architecture.md:47`); this read is on the 8.2.6.0 body.
- [P] `ls -l /proc/ssboot` lists `mode`, `operation`, `optimizer`, `region`, `resmode`, `section`, `state` and `swapfile`. Names only; no entry was opened.
- [P] Suspend test: before OFF, `/proc/uptime` 2015 s and `/proc/sys/kernel/random/boot_id` `1ce1b58c-…`. The shell was left cleanly, the power switch set OFF for 10 s and back ON, and a new service-shell session opened (Mass Storage to service switch). After: uptime 2466 s and the same boot id.
- [I] A `WARMBOOT` return gives a new boot id (`docs/evidence/0794-custom-os-ui-handshake-console-stall-and-layout-paths.md:146`), so this OFF was a suspend, as short answers 1 to 3 predict.
- [P] Method: `pmca-console serviceshell` needed the camera's USB Connection set to Mass Storage (`054C:0CA8`). With Auto the camera enumerated as MTP (`054C:0CA7`) and the shell stopped with `Error: Cannot use camera in this mode.` The Mod Manager GUI switches out of MTP by itself (`docs/MOD_MANAGER_GUI.md:36`); `pmca-console` does not.
- Not covered by this check: a loaded mod (see the next section), `ddr_ctrl`, a tmpfs marker, `dmesg`, an OFF of 30 minutes or more, and the battery-pull control (next section and Next boundary).

## Physical camera with WiFiSync loaded, 2026-12-10

Same ILCE-6400 2.00 (8.2.6.0) body, later the same day, owner present. Mod Loader v2 and WiFiSync were installed with the Mod Manager (WiFiSync: `mods/wifisync/build_wsl.sh` output of `main` at `37b4f88d0`, SHA-256 `4b5827107ae69e4bf386e5fad1ec8d19b199ce7ac00748119ad72a51ba92440f`). The counters below are WiFiSync's own `/status` fields, read over Wi-Fi. The Mod Manager's first-time setup also installed the native USB debugger (`/etc/ld.so.preload` and two files in `/setting`); nothing else was written to the camera.

- [P] Power switch OFF for about 30 s and back ON, three times, with WiFiSync left ON. After the first cycle `/status` read `wakes 7`, `presuspends 7`, `last_presuspend_rc 0`, `restart_needed 0`, `uptime_ms 2776837`; after the third, `wakes 10`, `presuspends 10`, `uptime_ms 3094402`. The earlier wakes are power-save sleeps of the same session.
- [P] Then eight cycles of about 10 s OFF with one JPEG after each ON: every JPEG reached the client, and `/status` read `wakes 19`, `presuspends 19`, `last_presuspend_rc 0`, `restart_needed 0`, `uptime_ms 3889308`. One more cycle with a 3 to 5 s OFF: `wakes 21`, `presuspends 21`, `uptime_ms 4159397`.
- [I] WiFiSync's `uptime_ms` kept counting from before the first cycle to after the last, so the mod stayed loaded in RAM through twelve power-switch OFF/ON cycles, as short answers 1 to 3 predict.
- [P] `presuspends` matched `wakes` at every read and rose by at least one per power-switch OFF (7 to 10 over cycles 2 and 3, 10 to 19 over the eight short cycles, 19 to 21 over the last cycle plus a power-save sleep). The access point came back after every ON. [I] So WiFiSync's pre-suspend teardown on `im.elf`'s `/sys/power/state` writer ran for the lever as well, as "Other findings" infers.
- [P] Battery-pull control: WiFiSync OFF, battery out 60 s, ON. `/tmp_bt/mods` was absent, so Mod Loader v2 and WiFiSync were no longer loaded. The Mod Manager's first 1-Click Install reported the files already matched and loaded nothing; a second run with WiFiSync ticked pushed and verified it, and WiFiSync's `uptime_ms` started again (59761 at the first read).
- [P] An earlier 60 s battery pull the same day, with the debugger preload installed (Mod Loader v2 and WiFiSync state not checked), gave a new boot id and an uptime of 84.66 s. [I] A `WARMBOOT` return also gives a new boot id (`docs/evidence/0794-custom-os-ui-handshake-console-stall-and-layout-paths.md:146`), so this does not tell a cold boot from a `WARMBOOT` resume; `dmesg` was not read.
- Not covered: the mod's PID, `ddr_ctrl`, a tmpfs marker file, `dmesg`, and an OFF of 30 minutes or more. The longest OFF with the mod loaded was about 30 s.

## Inputs and tools

| Input (owner's ILCE-6400 2.00 8.2.6.0 dump) | Bytes | SHA-256 |
| --- | ---: | --- |
| `/usr/bin/im.elf` (`nflasha15`) | 21,820 | `ab7eed01e7ac204f555298bdfd13c0ffa89b34d1f1cd399bd74ad734ede8d93e` (the `ilce6400-fw200-8260` WiFiSync profile's file) |
| `/usr/kmod/upm.ko` (`nflasha15`) | 136,700 | `33a5b1d00607e473a0dc844c51587b508d4b68f4e8e6350530c9510802464169` |
| `/lib/libObj.so` (`nflasha15`) | 20,862,756 | `e88b7e0fc61b8c98ac06c1979e6ebdd3fa8a2a49384b3fd5ffc8d06da4174ef1` |
| `vmlinux.bin` (`nflasha3`) | | `d7a9ae09d2195c1b5151e60f3ff1344715b619631cfad608d9a5fcf7a876c618` |
| operational command line (`nflasha2`, byte offset 1,445,218) | | one body's partition; only `pm.ddr_ctrl=sref pm.ddr_ctrl2=sref` is quoted |
| service command table (`nflasha6`, byte offset 1,869,212) | | only the `SET_OFF_FACTOR` and `WBI_DROP` rows are quoted |
| `/setting/Backup.bin` (`nflasha2`) | | one body's settings, not published; only items `0x920020` and `0x510023` were read |

Tools: REA with Ghidra 12.1.4 for every decompilation, caller and cross-reference in `im.elf`, `upm.ko` and `libObj.so` (the `libObj.so` import needed a Ghidra startup limit of 2,400 s; the factor table's bytes were read with REA and its key names decoded from those bytes with a short Python script); `strings` for the kernel and the two data partitions (string presence only); GNU objdump for the sweep of immediate `#0x27` operands in `upm.ko` (no Ghidra query searches operands across a whole binary); `src/a6400/execution/backup_service.py` for the two BK4 items. Owner observations are from the owner's session notes, not a captured log in this repository.

## Not established

- Which code posts the M_ROOT event that runs `ActionReqPowerOff` for the lever, and whether it sets param `0x106` (absent or 2 gives type `0x1B`; 3 or another value gives `0x1C`). It may sit outside `libObj.so`, in the app layer that posts to M_ROOT.
- Who, if anyone, posts app key `0x21` (`OFF_BY_BIS`), the table's one route to factor `0x27`; none was found in `libObj.so`.
- Whether the sub-micro keeps DRAM powered for an arbitrarily long OFF (the owner's longest OFF was overnight; its length was not recorded).
- The live RAM value of backup item `0x920020` (the saved file has `00`).
- Any ILCE-7M3 or other body: this record reads only ILCE-6400 8.2.6.0 files.

## Next boundary

Done on the physical body: the 10 s OFF with boot id and uptime, without a mod (Physical camera confirmation), and twelve OFF/ON cycles of up to 30 s with WiFiSync loaded plus a battery-pull control (Physical camera with WiFiSync loaded). Still open, read-only with a mod loaded: the mod's PID before and after, `cat /sys/module/pm/parameters/ddr_ctrl` (expect `sref`), a marker file in a tmpfs, an OFF of at least 30 minutes, and `dmesg` after ON (expect no `WARMBOOT` or `liro resume (WBI)`); for the battery-pull control, `dmesg` to tell a cold boot from a `WARMBOOT` resume. No writes to `/proc/ssboot`, `/sys/power/*`, `ddr_ctrl` or backup items, and no Senser adjust codes.
