# ILCE-6700 (A6700, CXD90057): how to get a full dump for the emulator

This page is a how-to for people who own an ILCE-6700 and want the partition images that the
repository's QEMU `sony-a6700` machine and Ghidra work need. It explains what to run, what you
should see, how to check the result, and where to put the files.

Every step carries one status tag:

| Tag | Meaning |
| --- | --- |
| **VERIFIED** | A tracked evidence record (`docs/evidence/`) shows this step ran, with identities. |
| **SOURCE ONLY** | Taken from the tracked tool source or tracked docs. No tracked record shows it ran. |
| **NOT DOCUMENTED** | The repository does not say how to do this. Ask, or look it up yourself. |
| **NO RECORD** | A run exists locally but has no tracked evidence record yet. Do not cite it. |

---

## TL;DR checklist

- [ ] Read the warning in section 1. You act at your own risk.
- [ ] Get the official 2.00 update file yourself. The repository does not host it.
- [ ] Set up the Python environment (section 3, step 1) and install `libusb-package`.
- [ ] Check out Sony-PMCA-RE at commit `a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0` (step 2).
- [ ] Build the small AArch64 loader `libJit.so` (step 3).
- [ ] Set the camera's USB connection mode so that your host shows `054C:0E76` (step 4); select the mode by that USB ID, not by its menu name.
- [ ] Run the tool's `--help` and read its refusal message. This needs no camera (step 6).
- [ ] Run the full capture once, into a new empty folder (step 8).
- [ ] Check that the completeness file says `"complete": true`, and read the cleanup entry: an error there means
      cleanup is unconfirmed until your next run (step 9).
- [ ] Optional: take a runtime state snapshot with `--state` after a power cycle (section 6).
- [ ] Hash every file and keep the list. Never publish the files (section 4.3, 4.8).
- [ ] Place the boot inputs for the emulator, run the preflight, then start QEMU (section 4).

---

## 1. Who this is for, what you get, what you need

### 1.1 Who this is for

You own an ILCE-6700 and you want to run its firmware in the repository's emulator, or you want
its partitions for analysis. This guide is for you if you can follow a command-line procedure
and you accept the risks below.

> **WARNING: research tooling. Read before you start.**
>
> - This is research tooling. It talks to the camera over USB in a service mode, and it can
>   brick or reboot the camera.
> - You act at your own risk. Nothing here is endorsed by the camera vendor.
> - The goal is read-only. The one documented route is **not** purely read-only. It uploads two
>   small helper files to the camera, runs them, and then removes them (step 8). Do not use this
>   route unless you accept that write.
> - Never write to the camera, its SD card or its internal flash by hand. Do not run any command
>   that formats, flashes, installs firmware, or changes a mode, unless a step here names it.
> - Keep the camera on a stable power supply. Do not disconnect USB during a run.
> - If the camera misbehaves, stop, power it off properly, and do not retry at once (section 5).
> - Repository rule for its own authors: any camera action in this repository needs the repository
>   owner's per-action go-ahead ([AGENTS.md](../AGENTS.MD), section 2). External users decide for
>   themselves, at their own risk.

### 1.2 What you get

- Partition images, one file per partition, read from your own camera.
- A completeness file that lists which partitions were captured.
- A hash list for every file.
- With the update file as well: the boot inputs and the partition table the emulator needs.

### 1.3 What you need

| Item | Needed for | Notes |
| --- | --- | --- |
| ILCE-6700 with its battery | The full capture | Battery must stay charged. The tool does not check battery level. |
| USB cable (data cable, not charge-only) | The capture | Cable model not documented. |
| Host OS | Running the tools | Windows: the recorded route uses WinUSB (step 5). Linux and macOS: NOT DOCUMENTED for USB access. |
| Free disk space | Outputs and the emulator image | About 2 GB for the captured partitions, plus the emulator image (sparse, up to 4 GiB) and the update file (about 1 GB). Plan 10 GB free. |
| Time | The full capture | Not recorded. Plan a long session. The 10-partition pass in tracked record E9201 moved about 1,000 chunks in about 8 minutes. |
| Python 3 and a repository checkout | All tools | Set up with `scripts/bootstrap.sh` (macOS, Linux) or `scripts/bootstrap.ps1` (Windows). See [HOST_SWITCHING.md](HOST_SWITCHING.md). |
| Sony-PMCA-RE checkout | The capture | Used unmodified, at the pinned commit (step 2). |
| AArch64 cross compiler | Building the loader | `aarch64-linux-gnu-gcc` (14.2 was used in E9201). |
| Optional container | Offline analysis only | [CONTAINER_WORKFLOW.md](CONTAINER_WORKFLOW.md). USB work stays on the host. |

---

## 2. Why a full dump

No single source gives the emulator everything. The repository's records say so.

| Source | Partitions it gives | Evidence |
| --- | --- | --- |
| Official 2.00 update, decrypted offline | `nflasha3`, `5`, `7`, `8`, `15` (5 partitions) | [E9200](evidence/9200-a6700-bionz-xr-offline-firmware-decrypt.md) |
| Camera read, one pass, service mode | `nflasha1`, `2`, `4`, `6`, `10`, `11`, `12`, `13`, `18`, `22` (10 partitions, 547,291,136 bytes) | [E9201](evidence/9201-a6700-camera-partition-capture-via-jiritsu.md) |
| Full tool run, all readable partitions | Adds `nflasha30` (optional). The tool re-reads all 16 | [E9324](evidence/9324-a6700-live-full-dump-2026-11-29.md) |
| Excluded | `nflasha23` (PMBP, 64 MiB). Never read | [AGENTS.md](../AGENTS.MD) section 2 (E0222); open owner decision F02 in the [firmware-dumps map](map/firmware-dumps.md) |

Why the update alone is not enough:

- The update's copies of `nflasha15` and `nflasha5` are incomplete for the GUI work. The tool
  source says so in its partition comments (`tools/research/a6700_jiritsu_dump.py`).
- The update does not carry `cxd90057.dtb` or `kemco.txt`. Both come from the camera's
  `/setting` partition (E9201).
- The update does not carry the partitions that the camera read adds (E9201).

What the emulator needs, and from where:

| Input | Source | Status |
| --- | --- | --- |
| `vmlinux.bin`, `initrd.img`, `av-cam.bin` | Update `nflasha3` | VERIFIED (E9200, E9209). Copy steps not recorded as one command. |
| `cpapp-b.bin` (CP firmware) | Update `nflasha8` | VERIFIED identity (E9230) |
| `partinf.conf` (partition table) | Update tar, `0300_partconf` | VERIFIED (E9200 section 4). The capture does not produce it. |
| `cxd90057.dtb` | Camera `/setting` (`nflasha2`) | VERIFIED (E9201) |
| `kemco.txt` | Camera `/setting` (`nflasha2`) | Source is recorded. Hash is not recorded. |
| `Backup.bin` | Not recorded | **Origin unknown.** Use it only if you can name its source. |
| eMMC image (all partitions placed) | Your capture, plus the table | Placement and build: section 4.4 |

A partition table note: a copy of the update's partition table lists 17 non-zero entries,
including `nflasha30`. Tracked record E9201 counts 16 and does not include `nflasha30`. Excluding
`nflasha23` leaves 16 readable partitions, which is the tool's full set. This discrepancy is open.

---

## 3. Procedure

Use placeholders in angle brackets. Replace them with your own paths. On Windows, use
`.\venv\Scripts\python.exe` where this guide writes `./venv/bin/python`.

### Step 1. Set up the repository and its Python environment

**What you do:** Clone the repository. Run the bootstrap script for your OS. It creates `venv/`.

```sh
# macOS or Linux, from the repository root
sh scripts/bootstrap.sh
```

```powershell
# Windows PowerShell, from the repository root
.\scripts\bootstrap.ps1
```

The capture tool needs `libusb-package`. The bootstrap installs `requirements-tools.txt`, which
does not list it (it is in `requirements-gui.txt`). Install it yourself:

```sh
./venv/bin/python -m pip install "libusb-package>=1.0.26"
```

**You should see:** Bootstrap ends with an import check for `capstone`, `unicorn` and `elftools`.

**Check it worked:**

```sh
./venv/bin/python -c "import usb.core, libusb_package; print('ok')"
```

It prints `ok`.

**Status:** SOURCE ONLY. The bootstrap is documented in [HOST_SWITCHING.md](HOST_SWITCHING.md).
The `libusb-package` gap is from reading `requirements-tools.txt`, `requirements-gui.txt` and the tool.

**If not:** Read the first failing line of the bootstrap output. Re-run the bootstrap. Install
`libusb-package` again.

### Step 2. Get Sony-PMCA-RE at the pinned commit

**What you do:** Get Sony-PMCA-RE (an MIT-licensed USB protocol library, recorded in E9201). The
repository does not give a download URL. Find it yourself and check out this commit:

```
a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0
```

```sh
git -C <PMCA-DIR> rev-parse HEAD
```

**You should see:** `a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0`.

**Status:** VERIFIED for the commit (E9201 section 2). The download location is **NOT DOCUMENTED**.

**If not:** A different commit is not the tested setup. Check out the pinned commit or stop.

### Step 3. Build the AArch64 loader `libJit.so`

**What you do:** Build the small loader from the tracked source
`tools/native_camera/a6700_jiritsu_loader.S`. E9201 used `aarch64-linux-gnu-gcc` 14.2 with
`-shared -nostdlib`. The repository does not record the exact full command line.

```sh
aarch64-linux-gnu-gcc -shared -nostdlib -o <OUT-DIR>/libJit.so tools/native_camera/a6700_jiritsu_loader.S
```

The command above is a sketch built from E9201's flags. It is **NOT VERIFIED** as a full command.
Adjust it as needed and record what you did.

**You should see:** A file `libJit.so` of about 2.7 KB.

**Check it worked:**

```sh
file <OUT-DIR>/libJit.so          # should say ELF 64-bit, ARM aarch64
shasum -a 256 <OUT-DIR>/libJit.so # macOS; use sha256sum on Linux
```

The E9201 loader hash is `0891d189fc58143ac6210d0d0813a5802f23d35e41e4b2726ce7c176ce24976b`.
A different hash is **not** a tool error. The tool checks only that the file starts with an ELF
header, is AArch64 (machine type 0xB7), and is at most 16,000 bytes. Record your hash either way.

**Status:** SOURCE ONLY for the checks. The E9201 hash and compiler version are VERIFIED once.

**If not:** Confirm the compiler is an AArch64 cross compiler. Build again from the tracked source.

### Step 4. Set the camera's USB connection mode

**What you do:** On the camera, open the USB connection setting and select the connection mode
that makes your host show the device `054C:0E76`. Identify the mode by that USB ID, not by its
menu name or position: the wording differs by firmware version and menu language, and the first
ID you see after plugging in is not necessarily the right one. If the host shows a different ID,
choose another connection mode and check again until `054C:0E76` appears. This step only changes
the connection mode; it does not put the camera into service mode (the tool does that in step 8).

This is how the capture behind E9201 was done on Windows. Which menu entry it is on a given
firmware is not recorded in a tracked source, which is why the check is the USB ID.

**What the tracked sources establish about the host side:**

- The dump tool's first identity is `054C:0E76`. When that device is present, the tool claims it
  and authenticates (`tools/research/a6700_jiritsu_dump.py`, the entry block around lines
  245-248). It then waits for `054C:0336` (same file, around lines 255-263).
- `054C:0E76` is the ILCE-6700 Mass Storage product ID. E9200 (the UDID chunk, and section 5)
  records that `pmca-console.py info` over Mass Storage returned model ILCE-6700, firmware 2.00,
  at upstream Sony-PMCA-RE commit `a82f5ba`. E9201 section 4 step 1 records the same `0E76`
  identity query.
- Upstream Sony-PMCA-RE classifies cameras by USB class and manufacturer/model strings, not by
  product ID (`pmca/usb/sony.py`, `isSonyMscCamera`). Its Windows steps for the USB route say:
  "Make sure the camera is connected in mass storage mode" (`README.md`, Windows Drivers).
  Its code also treats a camera found in mass storage mode as the starting point of that route
  (`pmca/commands/usb.py`, `senserShellCommand`).
- The tools do not expect MTP, PTP, updater mode or any "PC Remote" entry for this route. No
  tracked source names a PC Remote mode for the ILCE-6700.

**Difference from the upstream instructions:** the upstream Sony-PMCA-RE README says to install
libusb-win32 through Zadig for these two steps (`README.md`, Windows Drivers). The capture for
this repository used WinUSB through Zadig instead (step 5, E9201). Only the WinUSB route has been
exercised on the ILCE-6700 here.

**Check it worked (before you go on):** Your host lists a device `054C:0E76`. Use your OS's USB
tool (for example Device Manager on Windows, `lsusb` on Linux, System Information on macOS).
These are generic host tools, not from tracked sources. Nothing else has changed on the camera.

**Status:** The `0E76` identity: VERIFIED as the ILCE-6700 Mass Storage ID (E9200, E9201). The
name and position of the menu entry: not recorded, so select by USB ID. The tool's use of `0E76`:
SOURCE ONLY (`a6700_jiritsu_dump.py`).

**If not:** Stop. Do not continue to step 8 while the host shows any ID other than `054C:0E76`.
Record which connection mode you chose and what the host showed.

### Step 5. Give your host USB access

**What you do (Windows, the only route used so far):** replace the driver with WinUSB using
[Zadig](https://zadig.akeo.ie/), for both USB identities the tool uses:

1. With the camera connected in the mode from step 4, select the `054C:0E76` device in Zadig and
   install **WinUSB** for it.
2. The service-mode identity `054C:0336` does not exist yet at this point: it only appears after
   the tool has switched the camera into service mode. Create it in Zadig beforehand with
   *Device > Create New Device*, enter USB ID `054C` / `0336`, and install **WinUSB** for it, so
   the driver is already bound when the device appears.

The tool does not install drivers. While WinUSB is bound, Windows no longer shows the camera as a
drive. Afterwards, remove the two WinUSB bindings again (Device Manager, uninstall the device and
its driver) to get the normal behaviour back. E9201 also records that the service driver
`ILCE-6700_Senser` was staged before entry.

On Linux and macOS, USB access for libusb is **NOT DOCUMENTED** in this repository. Do not guess
permissions or kernel settings. Look them up for your own OS. Upstream notes exist but are not
verified for the A6700: the Sony-PMCA-RE README says libusb "should work fine on Linux", and that
on macOS mass storage access needs Sony's Camera Driver and "may require some fiddling"
(upstream `README.md`, Linux and macOS sections). The Windows route in the README (libusb-win32
through Zadig) differs from the E9201 WinUSB route. See the discrepancy in step 4.

**Status:** Windows route VERIFIED once (E9201). Linux and macOS: **NOT DOCUMENTED** for the
A6700 (upstream README notes only).

**If not:** The tool stops with an error when it cannot find `054C:0E76` or `054C:0336`. Read
section 5.

### Step 6. Check the tool without the camera

**What you do:** Read the tool's built-in help. This needs no camera.

```sh
./venv/bin/python -m tools.research.a6700_jiritsu_dump --help
```

**You should see:** The usage text. It lists `--output-dir`, `--loader`, `--pmca-source`,
`--partitions`, `--max-chunks`, `--diagnose-first`, `--diagnose`, `--state`, `--state-input-modes`,
`--confirm-input-mode-write` and `--confirm-helper-upload`.

**Check it worked:** The help text names `--confirm-helper-upload` as required.

**Status:** VERIFIED (help output on the repository checkout). The refusal without the flag is
SOURCE ONLY: the tool prints "Refusing to contact the camera without --confirm-helper-upload"
and exits with status 2 before it opens USB.

**If not:** The help does not print. Check the Python environment from step 1.

### Step 7. Choose a new, empty output folder

**What you do:** Pick a folder that does **not** exist yet. Keep it inside the repository's
git-ignored area, for example `artifacts/dumps/<your-name>/`. The tool creates the folder itself.

**Why:** The tool refuses to write into a folder that exists (`mkdir(exist_ok=False)`). It also
refuses to run if its helper files already exist on the camera.

**Status:** SOURCE ONLY.

### Step 8. Run the full capture (camera step)

> **This step writes to the camera** (two helper files, then removed). Read section 1.1 first.
> The repository owner requires a per-action go-ahead for camera actions. External users decide
> for themselves.

**What you do:** Run the tool once with the default `all` partition set:

```sh
./venv/bin/python -m tools.research.a6700_jiritsu_dump \
  --output-dir <NEW-EMPTY-OUTPUT-DIR> \
  --loader <OUT-DIR>/libJit.so \
  --pmca-source <PMCA-DIR> \
  --confirm-helper-upload
```

Windows PowerShell: the same command with `.\venv\Scripts\python.exe` and backtick line breaks.

What the tool does (from its docstring and source):

1. Finds the camera at `054C:0E76`, authenticates, and waits for `054C:0336` to appear.
2. Uploads a small worker script `run.sh` and the loader `libJit.so` to the camera's
   `/tmp/jiritsu` folder. On this camera that folder is on the `nflasha6` partition. These are
   the **two helper files** that make this route a write. The tool reads both back to check them.
3. Reads each allowed partition in 512 KiB chunks with `busybox dd`, into one temporary file on
   the camera's RAM disk (`/tmp_wbshd`). It fetches each chunk and checks its SHA-1.
4. Keeps a guard: it refuses to run if the camera reports less than 8 MiB of free memory.
5. Sends a stop command, and the worker removes its files.

Repository safety limits that gate this step (from [AGENTS.md](../AGENTS.MD), section 2):

- "`B:/dev/nflasha23` is internal flash and **excluded**." The tool never reads `nflasha23`.
- "Ordinary tests must never access USB, invoke service-mode backup, install firmware, replace
  drivers, or modify the camera." This step is not an ordinary test. Do not run it from a test.
- Bulk `/dev/mem` scans are excluded and need an explicit per-incident go-ahead. The tool does not
  use `/dev/mem`.

The tool sends no raw write, format, firmware or factory command. E9201 lists the commands it
never sends: `MODE`, `MOUNT`, `FORMAT`, `START`, `DEBUG`, `FIRMUP`, `FACTORY`.

**Options you may hear about:**

| Option | Use |
| --- | --- |
| `--partitions nflasha1 nflasha2 ...` | Only named partitions. Not a full dump. |
| `--max-chunks N` | Stop each partition after N chunks. A stopped partition gets no final file. Use for testing only. |
| `--diagnose` | Only tests which small reads succeed. It still uploads the helper. Use only for troubleshooting. |
| `--diagnose-first` | Runs the diagnostics, then the full capture. |

**You should see:** Progress over time, then a final summary line of the form
`captured N/16 partitions; excluded=['nflasha23']; skipped=[]; missing=[]`.
The partition `nflasha30` may be skipped if the camera does not expose it (the tool notes that as
optional).

**Check it worked:** Go to step 9.

**If not:** Section 5 has the troubleshooting table. Do not rerun into the same folder.

### Step 9. Check the result

**What you do:** Read the completeness file and the cleanup section of the report in your output
folder (section 4.1 describes them).

**You should see:**

- `coverage.json` with `"complete": true`, `"excluded": ["nflasha23"]`, and an empty `"missing"` list.
- `report.json` with `"cleanup"` and no `"error"` field. If cleanup succeeded, the tool also
  records `run_sh_absent`, `loader_absent` and `ram_dir_absent` as `true`.

**Status:** The cleanup check was VERIFIED once in E9201 (a separate session found the helper
files gone). In the three later recorded runs (E9324, E9566) the stop file was written and the
check then failed with a USB error, so `report.json` shows `"error"` under `"cleanup"` and none of
the three fields. On that body the helper files were gone each time: the next run's start check
found neither file (E9566 section 9). Expect the same on your camera, but do not rely on it.

**If not:** Treat cleanup as **unconfirmed**. Power-cycle the camera. Your next run confirms it,
because the tool refuses to upload when either helper file is still present. Never start a second
run in the same boot (section 6.4).

### Step 10. After the run: power and cleanup

**What you do:** E9201 records that the worker removes its files on stop and that the camera leaves
service mode by itself. E9201 power-cycled the camera (battery out) before its repeat. Confirm that
the camera boots normally and that it shows its normal USB identity.

**Status:** VERIFIED for E9201. After a cleanup check that failed with a USB error the files were
gone in three recorded cases (E9566 section 9). What happens to them after a worker that hangs or
is interrupted is **NOT DOCUMENTED**.

**If not:** Stop. If the tool reports `Pre-existing /tmp/jiritsu/run.sh; refusing to overwrite`,
open an issue in the repository before any further camera access. Do not try to remove the files
by hand.

---

## 4. After the dump

### 4.1 Output layout

Your run writes these files into the output folder you chose in step 7:

```
<output-dir>/
  nflasha<N>.bin       one image per captured partition (written under a .partial name until complete)
  info.txt             a snapshot of memory and partition sizes taken during the run
  coverage.json        which partitions were selected, captured, skipped or missing; "complete" flag
  report.json          the full log: events, per-partition sizes, chunk counts, hashes, cleanup
  SHA256SUMS.txt       one SHA-256 line per captured file
```

The images are full copies of the partitions. They may contain personal data, including the device
serial number, certificates, network settings and logs (E9201 section 2). Keep the whole folder
private.

### 4.2 Completeness check: what the fields mean

| Field | Meaning |
| --- | --- |
| `selected` | The partitions this run asked for. Default: all allowed. |
| `allowed` | The tool's full allowlist (16 partitions). |
| `excluded` | Always `nflasha23`. |
| `captured` | Partitions whose images were finished and hashed. |
| `skipped` | Optional partitions the camera did not expose. |
| `missing` | Selected partitions that were neither captured nor skipped. Must be empty. |
| `complete` | `true` only when every selected partition was captured and nothing is missing. |

**Zero chunks.** The report lists `zero_chunks` per partition. The tool asks the camera for the
SHA-1 of each chunk. If that hash equals the SHA-1 of an all-zero block of the same size, the tool
writes zeros locally and does **not** transfer the chunk. So a zero chunk is checked on the camera
side, not copied. Whether those blocks are truly blank, or were written with zeros, is **not
analysed** in any tracked record. Do not read meaning into the count until someone has analysed it.

### 4.3 Record the hashes

Keep a hash list for every file. Use the command for your OS. The output should match
`SHA256SUMS.txt` in your output folder.

| OS | Command |
| --- | --- |
| Linux | `sha256sum <file>` |
| macOS | `shasum -a 256 <file>` |
| Windows PowerShell | `Get-FileHash -Algorithm SHA256 <file>` |

Check the captured files against the list:

```sh
cd <output-dir> && shasum -a 256 -c SHA256SUMS.txt   # macOS; use sha256sum -c on Linux
```

**Status:** The hash list format is SOURCE ONLY (tool source writes it). The three hash commands
are standard.

### 4.4 Where the files go

Only the paths below are read by the repository's tools. A dump folder is not read by any tool,
so put emulator inputs where the tools look.

| File | Place it here | Read by |
| --- | --- | --- |
| Emulator eMMC image | `artifacts/a6700-boot/emmc-full.img` (or set `A6700_EMMC`) | `a6700_run`, `a6700_preflight` |
| `Backup.bin` | `artifacts/a6700-boot/run/fat/Backup.bin` (or set `A6700_BACKUP`) | `a6700_run`, `a6700_preflight` |
| `vmlinux.bin`, `initrd.img`, `av-cam.bin` | `artifacts/a6700-boot/` | `a6700_run`, `a6700_preflight` |
| `cxd90057.dtb`, `kemco.txt` | `artifacts/a6700-boot/` | `a6700_run`, `a6700_preflight` |
| CP firmware (`cpapp-b.bin` and others) | `artifacts/a6700-boot/cp-fw/` | CP runs |

Source: the path constants in `tools/research/a6700_run.py` and the checks in
`tools/research/a6700_preflight.py`. Both use `artifacts/a6700-boot/` as the default.

**Build the eMMC image.** The tool `emulators/qemu-a6700/build_emmc_image.py` builds it from the
partition table and the images:

```sh
python3 emulators/qemu-a6700/build_emmc_image.py <partinf.conf> <IMAGES-DIR> <OUT>/emmc-full.img 4096
```

- `<partinf.conf>` comes from the official update's tar (section 2 table). The capture does not produce it.
- A missing image stays zero. A build with no images is an empty disk, not a partial state.
- A known defect: an image built from the table alone had zero bytes where the `nflasha3` and
  `nflasha8` FAT mounts go, so both mounts fail with `EINVAL` (E9209). Place every image before you
  build. If the mounts fail, read E9209.
- Recorded size: 4 GiB (`4096`) in E9202.

**Use scrubbed copies for the emulator, if you can.** `emulators/qemu-a6700/scrub_dump.sh` rebuilds
each FAT partition as a new image without free-space remnants, and replaces device-unique data with
zeros. The script is for Linux only. It needs root and loop mounts, so macOS and Windows need a Linux
VM or WSL. It is data hygiene for your own files. It is **not** permission to redistribute firmware.
Status: SOURCE ONLY.

### 4.5 Run the preflight

```sh
./venv/bin/python -m tools.research.a6700_preflight
```

**You should see:** A table of PASS, WARN and FAIL lines. It checks the QEMU binary, the eMMC image,
`Backup.bin`, the boot inputs, running QEMU processes, free ports, free disk and memory, and the
Python modules.

**Check it worked:** No FAIL line. The exit status is 1 when any check fails.

**Important:** The preflight checks that files **exist**. It does not check their hashes. Check the
hashes yourself (section 4.3). The preflight starts and stops nothing.

**Status:** SOURCE ONLY (the preflight's code and its documented checks, in
`tools/research/a6700_preflight.py`).

### 4.6 Build and start the QEMU machine

Build QEMU 10.0.0 with the tracked script:

```sh
sh emulators/qemu-a6700/build_qemu.sh /path/to/qemu-10.0.0
```

The script is POSIX `sh`. Windows users need WSL. The repository records no Windows build.

First boot check (E9202):

```sh
sh emulators/qemu-a6700/run_first_boot.sh <qemu-build-dir> <kernel-dir> 30 <emmc-image>
```

`<kernel-dir>` must hold `vmlinux.bin`, `initrd.img`, `cxd90057.dtb` and `kemco.txt`.

**You should see:** The kernel hands off to the real `/sbin/init` and mounts the root filesystem (E9202).

**Overlay rule (E9209).** The guest writes to the FAT boot sectors of `nflasha3` and `nflasha8`
after it mounts them. Never boot your base image in raw form. `a6700_run` makes a qcow2 overlay for
each run (source, `tools/research/a6700_run.py`). For manual runs, use an overlay too.

**Status:** First boot VERIFIED (E9202). The overlay rule VERIFIED (E9209). Windows build NOT VERIFIED.

For research runs, read [A6700_SESSION_SETUP.md](A6700_SESSION_SETUP.md) section 1 and section 3 first.
Check for running QEMU processes before you start one.

### 4.7 Import into Ghidra

- Start the Ghidra MCP server: `python -m tools.research.ghidra_mcp start` (see
  [HOST_SWITCHING.md](HOST_SWITCHING.md)).
- Import copies, never your originals. Keep the `0x100000` base for `.so` and `.ko` files
  ([A6700_SESSION_SETUP.md](A6700_SESSION_SETUP.md), section 2.5).
- For a Linux-only Ghidra setup, see [CONTAINER_WORKFLOW.md](CONTAINER_WORKFLOW.md). USB work stays
  on the host.

**Status:** Headless import VERIFIED for the repository's own copies (E9318). Your own import is
SOURCE ONLY.

### 4.8 Share findings without sharing firmware

Never publish or commit the dumps, the update file, the scrubbed images or the emulator image. The
firmware-dumps map gives the same rule (H01 in [map/firmware-dumps.md](map/firmware-dumps.md)).

| You may share | You may not share |
| --- | --- |
| Hashes and sizes of each file | The image files themselves |
| Partition list and the build strings you read | Device serial, certificates, network settings, logs |
| Your commands, tool versions and the repository commit | The update file or any part of it |
| Your observations, written as your own | Screenshots or dumps that show personal data |

---

## 5. FAQ and troubleshooting

### 5.1 Questions

**Can I get the emulator's eMMC from the update file alone?**
No. The update gives five partitions. The camera read adds ten more (E9200, E9201). `nflasha30`
and `nflasha23` need more work (section 2).

**Do I need the camera at all?**
For the full set, yes. The update alone is not enough for a boot that needs the device tree,
`kemco.txt` and the camera-only partitions (section 2).

**Is `nflasha23` in the dump?**
No. The repository excludes it (AGENTS.md section 2, E0222). Whether to ever read it is an open decision.

**Will the tool flash or format my camera?**
No. The tool sends no raw write, format, firmware or factory command (E9201). It does write two
helper files and removes them afterwards. That is a write (step 8).

**Does it work on macOS or Linux?**
Not documented. The only recorded route uses WinUSB on Windows (E9201). Linux and macOS USB access
is not documented in this repository.

**How long does it take?**
Not recorded in a tracked record. E9201's 10-partition pass moved about 1,000 chunks in about 8
minutes. A full run is longer. Plan a long session.

**Is it safe?**
Not verified. The repository records one approved run (E9201). The warning in section 1 applies.

**The camera rebooted during the run. What now?**
Stop. Power the camera off properly and back on. Do not run again at once. Open an issue in the repository
before any further camera access. Tracked records describe a camera reboot during bulk memory reads
(AGENTS.md section 2, E0314). The capture tool has no recorded reboot case.

**Can I run the capture again into the same folder?**
No. The tool refuses a folder that exists. It also refuses to overwrite a helper file that is still
on the camera. Use a new folder only after you understand why the first run stopped.

**Do I have to scrub the images before I use them?**
For the emulator, scrubbed copies are the recorded practice (section 4.4). The raw images stay
private. The scrub script runs on Linux only.

**Where does `partinf.conf` come from?**
From the official update's tar, `0300_partconf` (E9200 section 4). The capture does not write it.

**Where does `Backup.bin` come from?**
Not documented. Its origin is unknown. Do not use it unless you can name its source.

**What about `nflasha30`?**
It is optional. The tool skips it when the camera does not expose it (the tool's own note). It is
not in the 10-partition camera read in E9201.

**Can I share my dump with other people?**
Do not publish it. Share hashes, sizes and your observations (section 4.8).

**Does the repository have a record of a full dump?**
Yes: [E9324](evidence/9324-a6700-live-full-dump-2026-11-29.md) (16 of 17 non-zero partitions, one
pass). It carries hashes and sizes only. The images are not in the repository; read your own camera.

**The camera shows no USB menu. What now?**
Not documented. No tracked source records where the USB connection setting is on the ILCE-6700 or
what it looks like. Look it up in the camera's manual for your firmware version and language. While
you search, do not select any format, reset, update or factory entry. If you cannot find a USB
connection setting, stop. Do not go on to step 8.

**The host does not see the device (no `054C:0E76`).**
Check the cable first: it must be a data cable, not charge-only (section 1.3). Check that the battery
is charged. Then confirm the entry you chose in step 4 and look at the host's USB list again. The
host tools are generic (Device Manager, `lsusb`, System Information), not from tracked sources.
Do not run step 8 until `054C:0E76` shows.

**Which mode name is it in my language?**
Not documented. The repository is English-only, so no non-English menu wording is recorded. Match
the entry by the host's identity, not by its name: the Mass Storage identity is `054C:0E76` (E9200,
section 5). Switch connection modes until the host shows that ID (step 4).

**How do I leave the mode? Can I just remove the cable?**
Tracked sources: the tool sends a stop, the worker removes its helper files, and the camera returns
to `054C:0E76` and runs normally by itself (E9201 section 4 step 5 and section 5, observed once).
Check that files are gone and the camera shows `054C:0E76` again before you unplug. Before
unplugging, eject the camera's drive in your OS. Safe eject is generic OS practice, not an
ILCE-6700 procedure in tracked sources. Never pull the cable while the tool runs (section 1). On
Windows, remove the WinUSB bindings with the same tool you used to bind them (step 5). The upstream
README says to uninstall the libusb drivers in Device Manager (`README.md`, Windows Drivers).
If the camera does not come back normally, power it off properly and follow step 10.
Do not run the capture again until that is resolved.

### 5.2 Troubleshooting

| Symptom | Likely cause | What to do |
| --- | --- | --- |
| `ModuleNotFoundError: libusb_package` | Bootstrap does not install it (step 1) | `./venv/bin/python -m pip install "libusb-package>=1.0.26"` |
| `Refusing to contact the camera without --confirm-helper-upload` | You left the flag out | Add `--confirm-helper-upload`, but only after step 8's checks |
| `--output-dir` error or "already exists" | The folder exists | Use a new folder name |
| `Pre-existing /tmp/jiritsu/run.sh; refusing to overwrite` | A helper file is on the camera from an earlier run | Stop. Open an issue before touching the camera |
| `054C:0E76 did not appear` or no device | USB connection mode not set as step 4 describes, or USB access missing (step 5) | Check the USB identity and the cable. Do not try other menu entries to force an identity (see FAQ 5.1) |
| `054C:0336 did not appear` | Service identity did not come up in time | Power-cycle the camera, then check step 4 |
| `MemFree below guard` | Camera memory is under 8 MiB | Stop. Do not retry at once. Power-cycle and check again |
| `loader must be a small AArch64 ELF` | Wrong loader file | Rebuild `libJit.so` (step 3) |
| `job failed` or `transferred chunk differs from camera SHA-1` | Transfer error | Stop. Do not patch the output. Report the error |
| `captured N/16` with `complete: false` | A partition missing or failed | Read `missing` in `coverage.json` |
| Cleanup shows an `error` field | The check after the stop failed (seen in every recent recorded run) | Cleanup is unconfirmed. Power-cycle; the next run's start check confirms it (step 9, section 6.4) |
| Preflight shows FAIL for an input | File missing at its path | Place it (section 4.4) |
| First boot: FAT mount `EINVAL` | Image built without `nflasha3`/`nflasha8` (E9209) | Rebuild the image with all images present |

---

## 6. Runtime state snapshot (`--state`)

The partition images show what is stored. They do not show what the running camera does: which
interrupts fire, which modules and threads exist, which key table the input driver uses. The
`--state` mode collects that as text, for comparison with an emulator boot.

### 6.1 What it does

It uses the same session as the capture in step 8 (same two helper files on `nflasha6`, same
checks), but it reads **no partition**. It runs a fixed list of read-only commands and saves each
output as a text file:

- `/proc/uptime` at the start and the end, `/proc/interrupts` twice about five seconds apart;
- `/proc/version`, `/proc/cmdline`, `/proc/cpuinfo`, `/proc/modules`, `/proc/iomem`, `/proc/mounts`,
  the kernel log (`dmesg`, not cleared), one status line per task;
- the vendor directory `/proc/udm`: its listing, `gpio` (port registers) and `input` (key table);
- for up to 96 user processes, the command line, status, memory map and one line per thread.

The list is fixed in the tool and each command is checked before it is sent. The mode reads no
process memory, no `/dev/mem`, no device node and no debugfs file.

### 6.2 Run it

Same preparation as steps 1 to 7. **Power-cycle the camera first** (section 6.4).

```sh
./venv/bin/python -m tools.research.a6700_jiritsu_dump --state \
  --output-dir <NEW-EMPTY-OUTPUT-DIR> \
  --loader <OUT-DIR>/libJit.so \
  --pmca-source <PMCA-DIR> \
  --confirm-helper-upload
```

Write down the positions of the mode dial, the power switch and the display, what is on the
display, and whether a lens and a card are inserted. Without them the values cannot be assigned.

**You should see:** a run of well under a minute, a folder `state/` with about 40 text files, and
`report.json` with `"mode": "state"`, a `"provenance"` block (command line, tool hash) and one entry
per query with `"rc": 0`.

**Exit code 1 is expected** when the cleanup check fails (step 9). Judge the run by the query
entries, not by the exit code.

**Status:** VERIFIED on one body (E9566 sections 6–7). Queries succeeded in both runs.
The first used the wrong process filter and exhausted the 96-PID limit on kernel threads.
Only the corrected run captured application maps. Neither run confirmed its own cleanup.

### 6.3 Compare with an emulator boot

On the serial console of your own emulator run, capture the same reads into text files (for example
`cat /proc/interrupts`). Then:

```sh
./venv/bin/python -m tools.research.a6700_state_compare \
  --live-state <OUTPUT-DIR>/state \
  --sim-interrupts <FILE> [--sim-modules <FILE>] [--sim-mounts <FILE>] [--sim-tasks <FILE>] \
  --out artifacts/<your-folder>/state-vs-sim.md
```

The report lists, per interrupt, whether it fires on the camera, in the emulator, or both, and where
the trigger type differs. Read it as a list of leads. Two snapshots taken in different states differ
for that reason alone. Keep the report untracked: it is built from your captures.

### 6.4 Limits and risks

| Point | What it means |
| --- | --- |
| One launch per power cycle | The camera keeps the uploaded loader mapped. A second upload in the same boot does not start the worker, and its files would stay on `nflasha6`. Power-cycle before every run. |
| Cleanup cannot be confirmed by the same run | See step 9. Only the next run's start check confirms it. |
| Service mode | The snapshot shows the camera in Senser service mode. In the recorded runs the application was fully started and showed the playback screen, not the shooting screen. |
| Personal data | The kernel log, the process list and the maps hold network identifiers and device data. Keep the whole folder private (section 4.8). |
| `--state-input-modes` | A separate opt-in that **writes** a print mode to `/proc/udm/input` to read raw ADC and key values. NOT RUN in any record. A request that hangs would block the worker and leave the helper files on `nflasha6`. Do not use it until a record shows it is safe. |

---

## 7. Appendix: evidence summary

The records below are tracked. Open them to check each claim.

| Topic | Record | What it says |
| --- | --- | --- |
| Update decrypt (offline) | [E9200](evidence/9200-a6700-bionz-xr-offline-firmware-decrypt.md) | The 2.00 update decrypts offline. Five partition images. `partinf.conf` from the update's tar. Decrypt tooling is external and not in this repository. |
| Camera read, 10 partitions | [E9201](evidence/9201-a6700-camera-partition-capture-via-jiritsu.md) | One approved service-mode pass. Ten partitions, 547,291,136 bytes, per-chunk SHA-1 agreement. One pass only, no second pass. Windows WinUSB route. Helper files written to `nflasha6` and removed. |
| First boot | [E9202](evidence/9202-a6700-qemu-first-boot.md) | Kernel hand-off and the real `/sbin/init`. |
| eMMC build defect | [E9209](evidence/9209-a6700-emmc-partitions-and-gpe-service-boundary.md) | Missing FAT images give `EINVAL`. The guest writes boot sectors, so use overlays. |
| CP firmware identity | [E9230](evidence/9230-a6700-cp-loader-stage.md) | `cpapp-b.bin` identity from the update's `nflasha8`. |
| Ghidra import | [E9318](evidence/9318-ghidra-headless-import-and-language.md) | Headless import of copies. |
| Full dump, 16 partitions | [E9324](evidence/9324-a6700-live-full-dump-2026-11-29.md) | One pass, coverage complete, hashes and sizes. Cleanup check failed with a USB error. |
| Runtime state snapshot | [E9566](evidence/9566-a6700-live-state-snapshots-and-backup-generation-check.md) | Two `--state` runs, the key table in use, a first interrupt comparison with an emulator capture, and what is known about cleanup. |
| Safety rules | [AGENTS.md](../AGENTS.MD), section 2 | Read-only camera work, bulk `/dev/mem` exclusion (E0314), `nflasha23` exclusion (E0222), no service-mode backup in ordinary tests. |

**Open points (not resolved here):**

1. **Write route versus repository rule.** AGENTS.md says authorized diagnostic camera writes stay
   under `/tmp_bt`. The recorded capture route writes its helper files to `/tmp/jiritsu` on
   `nflasha6` (E9201). This guide describes that route as a write. Decision open.
2. **Partition count.** E9201 counts 16 non-zero partitions. A copy of the update's table lists 17,
   including `nflasha30`.
3. **Second pass.** Two-pass agreement is open (F02).
4. **nflasha23.** Excluded by AGENTS.md (E0222). Owner decision open (F02).
5. **Cleanup.** E9201 verified cleanup once. In E9324 and E9566 the check failed with a USB error each
   time; the files were gone at the next run's start check. The cause of the error is not known.
6. **Loader hash.** The tool does not enforce the loader's hash. Only the header and size are checked.
7. **Backup.bin origin** and **kemco.txt hash** are not recorded.
8. **libusb-package.** Not in `requirements-tools.txt`, which the bootstrap installs.
9. **The full run** is recorded in E9324. Its command line and tool revision are inferred there; from
   E9566 on the tool writes both into `report.json`.
10. **Step 4 menu entry.** The name and position of the connection mode that yields `054C:0E76` are
   not recorded; the guide selects it by USB ID. The Windows driver route used here (WinUSB through
   Zadig, with the service-mode device `054C:0336` created in Zadig beforehand) differs from the
   upstream README (libusb-win32 through Zadig).
