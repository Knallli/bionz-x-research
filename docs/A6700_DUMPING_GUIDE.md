# ILCE-6700 (A6700, CXD90057) firmware and dumping guide

This guide explains how firmware and partition images for the ILCE-6700 are obtained, where
they go, and how the QEMU `sony-a6700` machine and the Ghidra projects consume them. It is
built only from what the repository documents and verifies: the evidence records (E-IDs),
the tools under `tools/research/` and `emulators/qemu-a6700/`, and the project rules in
[AGENTS.md](../AGENTS.md). It contains no firmware bytes and no camera commands to run.

Every step carries one of these labels:

| Label | Meaning |
| --- | --- |
| **VERIFIED** | A repository record (E-ID) or receipt shows the step ran, with identities. |
| **PARTIAL** | Some parts are verified; the rest of the step is not recorded. |
| **UNVERIFIED** | The repository does not record a verified procedure for it. |
| **NOT RUN HERE** | Needs a camera, USB or a live session. This guide was written without any of them. |

Read the knowledge map before you act on any claim:

```sh
./venv/bin/python -m tools.research.knowledge_map query a6700            # macOS / Linux
```

```powershell
.\venv\Scripts\python.exe -m tools.research.knowledge_map query a6700   # Windows
```

## TL;DR checklist

1. Read section 1 first. Nothing in this guide authorizes camera access. Any read from the
   running camera needs an explicit go-ahead from the owner for that action.
2. The official 2.00 update decrypts on the host, with no camera involved **VERIFIED**
   (E9200). It gives five of the sixteen non-zero partitions.
3. Ten more partitions exist only on the camera. They were read once, under an approved
   service-mode session **VERIFIED** (E9201). Do not repeat that read without go-ahead.
4. Place inputs under `artifacts/a6700-boot/` (or point `A6700_EMMC`, `A6700_BACKUP` and
   `QBIN` at them). Section 5 has the full table.
5. Check each input against the hash pins in section 4. **The preflight checks that files
   exist, not their hashes.**
6. Boot from a qcow2 overlay. The guest writes to the FAT boot sectors of `nflasha3` and
   `nflasha8` after mounting them, so a raw run damages the base image **VERIFIED** (E9209).
7. Run `python -m tools.research.a6700_preflight`, then `python -m tools.research.a6700_run`.
8. Import copies, never originals, into Ghidra. Use the dry run first.

---

## 1. Safety limits (read before any camera-side step)

These limits come from [AGENTS.md](../AGENTS.md) section 2, which is the controlling
document. If anything below disagrees with it, AGENTS.md wins.

- **Read-only camera observations (authorized 2026-11-10).** `tools/camera_debugger.py exec`,
  native read-only probes, `/proc`, `/sys`, bounded single-page (4 KiB) `/dev/mem` reads and
  process-memory reads are allowed. There are no writes, mode switches, SD changes or
  teardown without explicit scope. Keep complete receipts, remove only owned helpers, and
  verify responsiveness (`/proc/uptime` monotonic, debugger responsive, `/tmp_bt` clean).
- **Bulk `/dev/mem` scans (E0314, warning).** AGENTS.md: "Bulk `/dev/mem` physical scans (e.g.,
  16 MiB chunks) and page-table/kernel-memory sweeps dropped USB and **rebooted the camera**.
  They are **excluded** from standing read-only authorization; never run them without
  explicit per-incident user go-ahead."
- **Single-page `/dev/mem` reads (E0647, warning).** AGENTS.md: reading PA `0x000F8000`
  through `/dev/mem` "gave an external abort; Sony's exception monitor turns any such abort
  (even in user space) into a warm reboot. The kernel does not guard `/dev/mem`." Every camera
  `/dev/mem` access must pass `tools/devmem_policy.py`. DRAM and `read()` on `/dev/mem` are
  forbidden. Device-map and SRAM pages need per-address go-ahead. The default single-page
  reader is described in AGENTS.md; use it only when the owner has authorized `/dev/mem`.
- **`/dev/stream` (E0297, E0298, warning).** Do not read `/dev/stream` for OSD capture; it
  rebooted the camera. AGENTS.md names safe `im.elf` ptrace as the route.
- **Devices and storage (E0219, E0222).** Physical SD `E:\` is read-only for emulator inputs.
  `A:/dev/mmca` is SD. `B:/dev/nflasha23` is internal flash and **excluded**. Never guess
  from drive letters, and never issue raw storage writes.
- **Ordinary tests.** They must never access USB, invoke service-mode backup, install
  firmware, replace drivers or modify the camera (AGENTS.md section 2).
- **Partition `nflasha23` (PMBP)** is excluded from every read in this repository.
- **Personal data.** The repository keeps `nflasha2`, `nflasha11` and `nflasha12` under
  personal-data rules (open frontier F02 in the [firmware-dumps map](map/firmware-dumps.md)).
  Do not commit, attach or publish their contents.
- **Never publish or commit** firmware, dumps, `BODYDATA.DAT`, extracted images or the
  camera-derived boot inputs. Cite only hashes, sizes and build strings
  (firmware-dumps rule H01).
- **Preserve originals.** Keep the update, the dumps and any backup unchanged. Write outputs
  to separate directories. Never refresh a hash silently (AGENTS.md section 4).

---

## 2. What can be obtained

| Artifact | Where it comes from | Route | Status |
| --- | --- | --- | --- |
| `BODYDATA.DAT` (Sony update Ver.2.00, 1,024,017,848 bytes) | Sony's official update download, supplied by the owner | Host only | **VERIFIED** (E9200 section 2) |
| `firmware.tar` (version 2.00, model `0x20030001`) | Decrypted and unpacked from `BODYDATA.DAT` | Host only | **VERIFIED** (E9200 section 3) |
| `nflasha3` (SYSTEM FAT, 32,762,880 bytes) | Update, `0700_part_image/dev/` | Host only | **VERIFIED** (E9200 section 4) |
| `nflasha5` (WBI2 boot image, 248,637,568 bytes) | Update | Host only | **VERIFIED** identity; **UNVERIFIED** role in the emulator |
| `nflasha7` (rootfs ext, 5,222,400 bytes) | Update | Host only | **VERIFIED** identity; the first 2 MiB equal the live camera read (E9201) |
| `nflasha8` (CP data FAT `/cp`, 25,008,128 bytes) | Update | Host only | **VERIFIED** (E9200, E9209); carries `cpapp-b.bin` (E9230) |
| `nflasha15` (usr ext, 673,741,824 bytes) | Update | Host only | **VERIFIED** identity; holds `libJiritsu.so` and `libsencore.so` (E9200 section 6a) |
| `nflasha1, 2, 4, 6, 10, 11, 12, 13, 18, 22` (ten partitions, 547,291,136 bytes total) | Camera only, not in the update | Service-mode read on the camera | **VERIFIED once** (E9201); **NOT RUN HERE**; go-ahead required |
| `nflasha23` (PMBP, 64 MiB) | Camera only | Not read | **Excluded** (E0222, AGENTS.md) |
| `emmc-full.img` (local eMMC image for QEMU) | Built locally from `partinf.conf` plus partition images | Host only | **PARTIAL** (section 3.4) |
| `vmlinux.bin`, `initrd.img`, `av-cam.bin` | `nflasha3` of the update | Host only | **PARTIAL** (section 3.2) |
| `cxd90057.dtb`, `kemco.txt` | `/setting` (`nflasha2`) on the camera | Camera read | **VERIFIED** for the DTB (E9201); `kemco.txt` hash **not recorded** |
| `Backup.bin` (stock, under `run/fat/`) | Recorded as "captured" in E9218 and E9219 | Not recorded | **UNVERIFIED origin** (section 8) |
| `cp-fw/*` (`cpapp-b.bin`, `tomco.txt`, `DmmCfg.bin`, `MIS.bin`, ...) | `nflasha8` | Host only | **PARTIAL** (section 3.2) |
| `sabin/idt_cam.bin` (167,312 bytes) | Read from `nflasha3.bin` (E9315) | Host only | **VERIFIED** (E9315); git-ignored |

Important: the update is **not** a whole-device image. The repository holds bytes for 15 of the
16 non-zero partitions named in `partinf.conf`: five from the update and ten from the camera
read. `nflasha23` is excluded (E9200 section 4, E9201 section 1).

---

## 3. Procedures

### 3.1 Offline decrypt of the 2.00 update (VERIFIED, E9200)

No camera, USB, SD, flash, service mode or `/dev/mem` is involved.

Inputs and tools (the decrypt scripts are **not** in this repository):

- `BODYDATA.DAT`, kept in a git-ignored directory. E9200 used `artifacts/firmware/a6700-2.00/`.
- [OlliV/fx30_fw](https://github.com/OlliV/fx30_fw) at commit `bfebe07` (`tools/decrypt_fdat.py`,
  `tools/fdat_to_tar.py`). Its keys and algorithm come from `DavidBuchanan314/fwtool.py`,
  branch `a7iv`. Python needs `pycryptodomex`.

Steps (E9200 sections 3 and 6):

1. Create an empty scratch directory for the decrypt output. Keep the scripts in their own
   directory. Pass the update as a path argument; do not run from inside the input directory.
2. Decrypt:
   ```sh
   python decrypt_fdat.py BODYDATA.DAT fdat.bin
   ```
   Expected: `header magic: b'UDTRFIRM'`, `ok, last-flag True`, 1,020,017,152 bytes, and every
   block checksum matched.
3. Unpack:
   ```sh
   python fdat_to_tar.py fdat.bin firmware.tar
   ```
   Expected: `version 2.00  model 0x20030001  region 0x00000000`, a firmware tar of
   1,018,763,264 bytes.
4. Extract the partition images:
   ```sh
   tar xf firmware.tar -C extracted 0700_part_image
   ```
   The images appear under `0700_part_image/dev/`.
5. Check: the `BODYDATA.DAT` SHA-256 must equal the pin in section 4, and each image must match
   E9200 section 4.

Windows note: the record gives these commands in POSIX form. Run the same Python commands
with `python` from the scratch environment; no Windows run of this chain is recorded.

### 3.2 Boot inputs and cp-fw from the update (PARTIAL)

- **VERIFIED:** `vmlinux.bin`, `initrd.img` and `av-cam.bin` are on `nflasha3`. The emulator
  README lists `vmlinux.bin` and `initrd.img` as coming from `nflasha3`
  ([emulators/qemu-a6700/README.md](../emulators/qemu-a6700/README.md), "Inputs"). E9209 lists
  `/system` with `mdir` and finds `av-cam.bin` and `vmlinux.bin` there.
- **VERIFIED:** the listing form. The record uses `mdir` (mtools) on FAT images, for example
  `mdir -i "emmc-full.img@@0x2c00000" ::/` (E9210). For a standalone partition image the
  equivalent is `mdir -i nflasha3.bin ::/`. This is the standard mtools form, not a repository
  script.
- **UNVERIFIED:** the exact copy commands. The records list the files and hashes but do not
  record a verified copy step. Check the result against the pins in section 4.
- **PARTIAL:** the `cp-fw/` set (`cpapp-b.bin`, `tomco.txt`, `DmmCfg.bin`, `MIS.bin`, `cpImg.dat`,
  `OldAmtCL.bin`, `SysSound.bin`, `pcie_phy_fw.bin`) comes from `nflasha8` (E9230 input
  table; E9209 lists `DGU.bin`, `cpapp-b.bin`, `cpImg.dat` and `loader_spi.bin` on `/cp`). The
  copy step is not recorded as one command.

### 3.3 Read the ten camera-only partitions (VERIFIED once, E9201; NOT RUN HERE)

This is a service-mode operation. It is **not** standing-authorized. Each run needs the owner's
explicit go-ahead, and E9201 records that approval.

What the tool does, per its docstring in `tools/research/a6700_jiritsu_dump.py`:

- It enters Senser service mode through the pinned Sony-PMCA-RE protocol.
- It uploads a worker script and an AArch64 loader through `SET_FILE_PATH` and `SET_FILE2`.
  On this body `/tmp/jiritsu` is the `nflasha6` mount, so both files are written to `nflasha6`
  and removed at the end.
- It reads allowlisted `/dev/nflasha*` partitions with `busybox dd` into one chunk file on the
  camera's `/tmp_wbshd` tmpfs, fetching each chunk with `GET_FILE`.
- It excludes `nflasha23`. It sends no raw write, format, firmware or factory command.

Preconditions recorded in E9201 section 2:

- Windows host with WinUSB bound to `054C:0E76` (ILCE-6700 identity) and `054C:0336`
  (Senser service identity, staged by the owner).
- Sony-PMCA-RE checked out at commit `a82f5ba` (`a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0`).
- `libJit.so`, 2,760 bytes, built from `tools/native_camera/a6700_jiritsu_loader.S` with
  `aarch64-linux-gnu-gcc` 14.2 (`-shared -nostdlib`).
- The explicit flag `--confirm-helper-upload`, which the tool's docstring names as required.

Command shape (from the argparse block of the tool; read the file for the full flag list):

```sh
python -m tools.research.a6700_jiritsu_dump --output-dir <new-empty-dir> \
  --loader <path>/libJit.so --pmca-source <path>/Sony-PMCA-RE --confirm-helper-upload
```

Result recorded in E9201 section 1: ten partitions, 547,291,136 bytes, per-chunk SHA-1
agreement, one pass. The first 2 MiB of the live `nflasha7` equal the update image. Mounted
partitions are live snapshots, not frozen images.

Known limits:

- `GET_FILE` failed with status `0x10000006` on every file whose size is a multiple of 4096.
  Padding each chunk by three bytes made more than 1,000 reads succeed. The cause is not
  identified (C10, inference).
- There was a single pass. A second pass from a fresh power cycle is open (F02).
- Service-mode entry for CXD90057 is not a general, repeatable procedure. E9201 is one approved
  run. The BIONZ XR map frontier that says no verified entry sequence exists predates E9201
  (E9200 section 6a).

### 3.4 Assemble the local eMMC image (PARTIAL)

Tool: `emulators/qemu-a6700/build_emmc_image.py` (its docstring gives the usage).

```sh
python3 emulators/qemu-a6700/build_emmc_image.py <partinf.conf> <images-dir> <output.img> [size-MiB]
```

- `partinf.conf` is `0300_partconf/partinf.conf` from the update's tar (E9200 section 4).
- The script writes a Sony partition table at sector 0 (magic `8246`, version `2.00`, one entry
  per partition from `partinf.conf`), then places each partition image at its start sector. A
  missing image stays zero. The output is a sparse file.
- E9202 used a 4 GiB image (`4096`). The driver reports `eMMC: 4096MiB` for that size.
- **Known gap (VERIFIED defect, E9209 section 1):** an image built from `partinf.conf` alone had
  zero bytes at the `nflasha3` and `nflasha8` offsets, so both FAT mounts failed with `EINVAL`.
  The local fix wrote the images into the file with `dd ... conv=notrunc` at sectors
  `0x16000` (`nflasha3`) and `0xEC000` (`nflasha8`). Apply this only to a local image file.
- **Known-good identity:** `emmc-full.img`, SHA-256
  `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d` (E9209 section 1). **UNVERIFIED:** whether a fresh build with the steps above reproduces that hash
  byte for byte. Compare before you trust a rebuilt image.

### 3.5 Build the QEMU `sony-a6700` machine (PARTIAL)

```sh
sh emulators/qemu-a6700/build_qemu.sh /path/to/qemu-10.0.0
```

- Source tarball: QEMU 10.0.0, SHA-256 `22c075601fdcf8c7b2671a839ebdcef1d4f2973eb6735254fd2e1bd0f30b3896`
  (the script header).
- The script first runs `install_machine.sh`, which copies `sony-a6700.c` and related files into
  the tree. It then configures and runs `ninja` for `qemu-system-aarch64`.
- Debian packages are listed in the script header. The CPU count uses `nproc`, with a
  `sysctl -n hw.ncpu` branch for macOS.
- The author's checkout uses `~/qemu-a6700-build` (defaults in `a6700_env` and `a6700_run`). A
  macOS build is therefore in use, but no separate build receipt is recorded.
- **UNVERIFIED:** a Windows build. The script is POSIX `sh`. Use WSL for it, and record the
  result as your own.

### 3.6 First boot (VERIFIED, E9202)

```sh
sh emulators/qemu-a6700/run_first_boot.sh <qemu-build-dir> <kernel-dir> [seconds] [emmc-image]
```

- `<kernel-dir>` must hold `vmlinux.bin`, `initrd.img`, `cxd90057.dtb` and `kemco.txt`.
  The script exits with usage text if the first two or `kemco.txt` are missing.
- The default run is 30 seconds. Output goes to `uart0.log` and `unimp.log` in the current
  directory. The script also writes `kemco.emu.txt`.
- Environment: `SMP` (default 1), `GPE_EXECUTE=1`, `NOICOUNT=1`, `QEMU_EXTRA`.
- What E9202 observed: EL3 to EL1 hand-off, DTB parse, GIC probe, a 2 MHz timer, five PL011
  UARTs, initrd unpack, `VFS: Mounted root (ext2 filesystem)`, and the real `/sbin/init`. That
  first record also stopped at a `dma330_probe` NULL dereference. That point is superseded.
  The current checkpoint is in AGENTS.md section 3: the stock `/sbin/init`, 9 mounts, 39 `.ko`
  modules, the `LIRO` `entry_main`, and `/bin/ash`.

### 3.7 Research runs with the shared runner (VERIFIED tool, used by recorded receipts)

Preflight first:

```sh
./venv/bin/python -m tools.research.a6700_preflight                   # macOS / Linux
.\venv\Scripts\python.exe -m tools.research.a6700_preflight           # Windows
```

- It prints a PASS / WARN / FAIL table and exits 1 on any FAIL.
- It starts, stops and modifies nothing. Gdb ports are tested by a local bind, not a connect,
  because a connect pauses a QEMU guest.
- It checks that inputs **exist** (`QBIN`, the eMMC image and `Backup.bin`, and the other boot
  inputs). It does **not** check their hashes (section 4).
- A running `qemu-system-aarch64` belongs to someone else until shown otherwise. Do not kill
  it unless your own session started it. Report its pid and run directory instead
  ([A6700_SESSION_SETUP.md](A6700_SESSION_SETUP.md) section 1).

Run:

```sh
./venv/bin/python -m tools.research.a6700_run <new-run-dir> --machine-opts gpe-execute=on,hwtimer-irq=on --timeout 200
```

```powershell
.\venv\Scripts\python.exe -m tools.research.a6700_run <new-run-dir> --machine-opts gpe-execute=on,hwtimer-irq=on --timeout 200
```

The QEMU lane runs natively on the host that owns the build. The Windows form of `a6700_run` is
the same module launch; no Windows receipt for this command is recorded in the repository.

- The run directory is meant to be new (the session setup writes `<new-rundir>`). The runner
  creates the overlay with `qemu-img`, writes `summary.json`, and records the QEMU binary's
  SHA-256 in the receipt.
- The defaults are `gpe-execute=on,hwtimer-irq=on` and 200 seconds. Logs above 50 MB are deleted
  unless `--keep-big-logs` is given.
- **Observer-free rule (E9211; AGENTS.md section 4).** A claim that execution stops or blocks at
  a point needs one run without gdbstub or single-stepping before it is recorded. Gdb probes
  perturb the guest. For stop claims, use `tools/research/gdb_rsp.py`, not the untrusted
  `artifacts/a6700-boot/analysis/hwtimer_probe.py`.
- QEMU runs never touch the camera. They use only the local files.

### 3.8 Ghidra import of copies (VERIFIED for the headless path, E9318)

Import copies. Never import the originals in place.

Dry run (the default; prints the command and changes nothing):

```sh
./venv/bin/python -m tools.research.ghidra_mcp headless-import --file <copy> --sha256 <expected-sha256> \
  --project-dir <dir> --project-name <name>
```

```powershell
.\venv\Scripts\python.exe -m tools.research.ghidra_mcp headless-import --file <copy> --sha256 <expected-sha256> --project-dir <dir> --project-name <name>
```

Execute with `--run`. Add `--overwrite` only when you mean to replace a program with the same
name. A refused import can still exit 0, so read the log (H25 in the
[ghidra-a6700 map](map/ghidra-a6700.md)). The Ghidra 12.2 headless import was run in the
container image (E9318, [CONTAINER_WORKFLOW.md](CONTAINER_WORKFLOW.md)).

The shared server, on `127.0.0.1:8089`, is started with:

```sh
./venv/bin/python -m tools.research.ghidra_mcp start --project ~/ghidra-projects/a6700-headless.gpr
```

```powershell
.\venv\Scripts\python.exe -m tools.research.ghidra_mcp start --project <path>\a6700-headless.gpr
```

Do not start a second server against the same project. It is locked by the running one
([A6700_SESSION_SETUP.md](A6700_SESSION_SETUP.md) section 2). Do not run full auto-analysis on
large programs such as `appFw.so` or `vmlinux.bin`. Use `/vmlinux-kallsyms.elf` for kernel names.

---

## 4. Identity and hash rules

**The rules**

- Keep the update, dumps and backups as they are. Write outputs to separate directories.
- `artifacts/` and `dumps/` are git-ignored (`.gitignore` lines 16 and 19). Keep every input and
  output in one of them, and check with `git status` before any commit.
- E9200 keeps its inputs under `artifacts/firmware/a6700-2.00/`. The firmware-dumps rule
  names `dumps/` for dump sets. Both are ignored, so both are safe. Use one and record which.
- A hash is a pin. A new hash is a new fact: record it in an evidence record, and mark the
  superseded conclusion. Do not overwrite a pin (AGENTS.md section 4).

**Checking a hash** (standard OS tools, not repository scripts)

| Host | Command |
| --- | --- |
| macOS | `shasum -a 256 <file>` |
| Linux | `sha256sum <file>` |
| Windows (PowerShell) | `Get-FileHash -Algorithm SHA256 <file>` |

**Pins recorded in the repository**

| Input | Size (bytes) | SHA-256 | Source |
| --- | ---: | --- | --- |
| `BODYDATA.DAT` (update 2.00) | 1,024,017,848 | `d3c7db5b9b40c89b11ecf03addf0f6ff1d9b917acf9f55e46360462e86db847c` | E9200 |
| `nflasha3` (update) | 32,762,880 | `19ea9c502eac74558cf296a02c3a78e555b6575929aff0e1ab7a72fbaf4602ed` | E9200 |
| `nflasha5` (update) | 248,637,568 | `f0f728ac06680e9e237383606d3b920ceebc94ee5a6bd5e00eba2929f88eba48` | E9200 |
| `nflasha7` (update) | 5,222,400 | `57d151c0fa87f0be54c541635b59bc4e5b2423c56ebdf51a50d6992a92bd4b52` | E9200 |
| `nflasha8` (update) | 25,008,128 | `f12fa3699da841786b9d55314c7e05c8fa27c2d1b60a0274e40026b4399a91ed` | E9200 |
| `nflasha15` (update) | 673,741,824 | `8dfa61a10f3c91f39e13fc640ad022afcd697168a9d3a3d15353a0ad1e70f872` | E9200 |
| `vmlinux.bin` | 6,610,952 | `bf878384f09ac2fc7ca5cd673e7ededb803a214f3fb410e19102ce575d6b16da` | emulator README |
| `initrd.img` | 5,218,304 | `76e56da1585c60b3addede9e6180f8695a8aca7ab4077d3253300472df9a5a19` | emulator README |
| `cxd90057.dtb` | 16,875 | `c5735ad9c6da8c48fb24eeee0bb743d07c486a47d5db19bef13b5eaea24ad280` | emulator README, E9201 |
| `emmc-full.img` | (sparse) | `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d` | E9209 |
| `run/fat/Backup.bin` | 2,351,065 | `63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823` | E9218 |
| `cp-fw/cpapp-b.bin` | 17,892,024 | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` | E9230 |
| `sabin/idt_cam.bin` | 167,312 | `a418791bdaabde26582ff1ce3e3d2c68beb9282ba7da91d1ec14be73cd3d485b` | E9315 |
| `libJiritsu.so` (update `nflasha15`) | 233,416 | `f515adb30e562b98b5b4dfb4f9925221b78f8a2ccad1e8dfba62a42d4157db0e` | E9200 |
| `libsencore.so` (update `nflasha15`) | 385,520 | `62241744565abf87a683c94ea8e22357aaf3d5b10adecb0821f0a42192409ba7` | E9200 |

The qemu-a6700 map (C93) records that a `vmlinux.bin` size quoted in the emulator README
(7,008,256 bytes) did not match the measured size. Trust the hash, not a size quoted in prose.

---

## 5. Placement and preflight

The QEMU and Ghidra tools read the paths below. `artifacts/` is relative to the repository root.
Defaults come from `tools/research/a6700_run.py` and `tools/research/a6700_preflight.py`.

| Input | Default path | Override | Used by |
| --- | --- | --- | --- |
| eMMC image | `artifacts/a6700-boot/emmc-full.img` | `A6700_EMMC` | `a6700_run`, `a6700_preflight` |
| Backup | `artifacts/a6700-boot/run/fat/Backup.bin` | `A6700_BACKUP` | `a6700_run`, `a6700_preflight` |
| Kernel | `artifacts/a6700-boot/vmlinux.bin` | none | `a6700_run`, `run_first_boot.sh` (via `<kernel-dir>`) |
| Device tree | `artifacts/a6700-boot/cxd90057.dtb` | none | same |
| Initrd | `artifacts/a6700-boot/initrd.img` | none | same |
| AV-cam | `artifacts/a6700-boot/av-cam.bin` | none | `a6700_run` |
| Kernel parameters | `artifacts/a6700-boot/kemco.txt` | none | `a6700_run`, `run_first_boot.sh` |
| CP firmware | `artifacts/a6700-boot/cp-fw/` | none | CP runs (E9222, E9230) |
| QEMU binary | `~/qemu-a6700-build/qemu-10.0.0/build/qemu-system-aarch64` | `QBIN`, or the host config | `a6700_run` |

The host config (`artifacts/.host-state/<platform>/hostconfig.json`) pins paths per machine. It is
device-local and never synced ([HOST_SWITCHING.md](HOST_SWITCHING.md)). Its environment-variable
table lists `A6700_EMMC` and `A6700_BACKUP` with the same defaults.

Checklist after placement:

1. Hash every input against section 4. The preflight will not do it for you.
2. Run the preflight. A FAIL means a missing input or a broken tool. Stop and fix it.
3. Make an overlay for any run that writes to the eMMC (section 3.7).

---

## 6. FAQ

**Can I get the whole ILCE-6700 eMMC?**
No. The repository holds bytes for 15 of the 16 non-zero partitions in `partinf.conf`. Five come
from the update and ten from one camera session. `nflasha23` is excluded. See section 2.

**Do I need the camera at all?**
For the offline route, no. The update gives the kernel, initrd, `av-cam.bin` and the CP and rootfs
partitions. The emulator, however, also needs `cxd90057.dtb` and `kemco.txt`. The device tree
"exists only on the camera (not in the update)" (emulator README), and both come from `/setting`
(E9201). So a boot from the offline set alone is not documented.

**Is the update decrypt safe?**
It is offline. E9200 used no camera, USB, SD, flash, service mode or `/dev/mem`.

**Is the camera read safe?**
It is not standing-authorized. It needs service mode, a helper upload and an explicit owner
go-ahead, and it was run once (E9201). Section 3.3 and section 1 describe the limits.

**Why does the preflight pass with a wrong file?**
The preflight checks existence only. Hash every input yourself against section 4.

**Which QEMU runs the machine?**
QEMU 10.0.0 with the `sony-a6700` machine, built by `emulators/qemu-a6700/build_qemu.sh`. The
repository states that the existing emulators do not run these partitions unmodified. The
ILCE-6700 is a different SoC (AArch64, CXD90057) (E9200 section 7).

**What is `cpapp-b.bin`?**
The CP application in `nflasha8` (`/cp`). It is a flat ARM32 image loaded at `0x00108000`
(ghidra-a6700 map, the shared CP program). The `cpapp-b.bin` hash is in section 4.

**Where does `Backup.bin` come from?**
The repository calls the stock file "captured" (E9218, E9219) but records no read procedure for
it. See section 8.

**Can I commit the results?**
No. Firmware, dumps and camera-derived inputs stay in git-ignored directories. Commit only the
evidence record, the hashes and the sizes.

**Is the 2.00 read a complete, two-pass dump?**
No. The camera read is a single pass. Mounted partitions are live snapshots (E9201).

**Can this write to the camera or flash new firmware?**
No. Nothing in this guide does that, and AGENTS.md forbids it without explicit scope.

---

## 7. Troubleshooting

| Symptom | Likely cause (repository record) | Action |
| --- | --- | --- |
| Preflight shows `missing:` for an input | Input not placed (section 5) | Place it, then hash-check it. A FAIL stops the run. |
| eMMC boot reports `partition table invalid` | The image has no Sony partition table, or sector 0 is all zero (E9202 section 4b) | Rebuild with `build_emmc_image.py` (section 3.4). |
| `nflasha3` or `nflasha8` mount fails with `EINVAL` | Zero bytes at the `partinf.conf` offsets (E9209 section 1) | Apply the local `dd` fix to the local image only, then re-check. |
| FAT boot sector of `nflasha3` or `nflasha8` is zero after a run | The guest wrote 512 zero bytes to sector 0 after mounting (E9209; C12 in the qemu-a6700 map) | Boot from an overlay, or re-apply the two sectors before every raw run. |
| Early boot stops at `dma330_probe` with `Exception>` | The first-boot record's stop (E9202 section 3). That state is superseded. | Use `a6700_run`, and check the current checkpoint in AGENTS.md section 3. |
| Camera read: `GET_FILE` status `0x10000006` | The file size is a multiple of 4096 (E9201 C10, inference) | The tool pads each chunk by three bytes. The cause is not identified. |
| Preflight shows a running `qemu-system-aarch64` | Another session's run (A6700_SESSION_SETUP section 1) | Do not kill it. Report its pid and run directory. |
| Ghidra import exits 0 but logs `Found conflicting program file` | A refused import (H25, E9318) | Read the log. Use `--overwrite` only on purpose. |
| Two programs named `cpapp-b.bin` in Ghidra | Two bases or languages (ghidra-a6700 F02) | Address the program by its full path, `/cp/cpapp-b.bin`. |
| Full analysis runs for hours on `vmlinux.bin` | Large programs are not for full auto-analysis (A6700_SESSION_SETUP) | Use `/vmlinux-kallsyms.elf`. |
| Tests fail with missing `unicorn`, `capstone` or `pyelftools` | Bare Homebrew `python3` lacks them (A6700_SESSION_SETUP section 1) | Use `./venv/bin/python`. |
| Camera reboots, USB drops or a read aborts | The E0314 or E0647 incident class (section 1) | Stop all camera activity, keep the receipts, and ask the owner before anything else. Do not retry. |

---

## 8. What we cannot tell you

These gaps are stated, not filled in.

- **Origin of the stock `Backup.bin`.** The records call it "captured" (E9218, E9219) and do not
  record a read path. Treat its origin as unknown until a record shows it.
- **Reproducibility of `emmc-full.img`.** The repository does not show that a fresh build with
  `build_emmc_image.py` plus the local `dd` fixes matches the pinned hash.
- **The copy steps out of the FAT images.** Only the `mdir` listings are recorded. Copy commands
  are not.
- **`kemco.txt`.** Its hash is not recorded (emulator README).
- **A second camera pass.** Repeating the read in a fresh power cycle is open (F02).
- **`nflasha23`.** Excluded. The owner has not decided whether it may be read (F02).
- **Firmware newer than 2.00.** E9200 section 7 says this was not checked.
- **A general service-mode entry for CXD90057.** Only one approved run is recorded (E9201). No
  general sequence is verified.
- **The Senser authentication path.** `libsencore.so` names an RSA public-key path. It was not
  derived (E9200 section 6a).
- **Windows QEMU build and run for the A6700.** Not recorded. The emulator scripts are POSIX `sh`.
- **A full Ghidra import recipe for each program.** The map and session setup cover the projects
  and the strmap index. No single document gives the import commands for every program.
- **Whether the whole chain works on another host.** HOST_SWITCHING defines the per-device
  bootstrap. No a6700 run on a second host is recorded.
- **Consistency of the camera read.** The mounted partitions are live snapshots, so the ten
  partitions were not captured at one instant (E9201).

---

## 9. Related documents

- [A6700_SESSION_SETUP.md](A6700_SESSION_SETUP.md): the start-of-session checklist, the Ghidra MCP
  server, probe conventions and the parallel-agent rules.
- [CONTAINER_WORKFLOW.md](CONTAINER_WORKFLOW.md): the container image for offline RE work (Ghidra
  headless import, disassembly). QEMU guests stay native.
- [HOST_SWITCHING.md](HOST_SWITCHING.md): one checkout across macOS, Windows and WSL, and the
  device-local `artifacts/.host-state/`.
- [ADDING_A_BIONZX_CAMERA.md](ADDING_A_BIONZX_CAMERA.md): the general steps for a new body. It
  warns that package images are not complete dumps.
- [LIVE_CAMERA_EMULATOR_WORKFLOW.md](LIVE_CAMERA_EMULATOR_WORKFLOW.md): the live-camera procedure
  for the a6400 line.
- [emulators/qemu-a6700/README.md](../emulators/qemu-a6700/README.md): the machine, its inputs and
  the first-boot record.
- Map pages: [firmware-dumps](map/firmware-dumps.md), [bionz-xr](map/bionz-xr.md),
  [qemu-a6700](map/qemu-a6700.md), [ghidra-a6700](map/ghidra-a6700.md).
- Evidence: E9200 (offline decrypt), E9201 (camera read), E9202 (first boot), E9209 (eMMC image),
  E9218 and E9230 (CP inputs), E9318 (headless import).
