# ILCE-6700 (A6700, CXD90057) firmware and dumping guide

This guide explains which ILCE-6700 partition images exist in the repository, where each came
from, how complete each source is, and what the QEMU `sony-a6700` machine and the Ghidra
projects need. It is built only from A6700 records (E-IDs), A6700 tools under
`tools/research/`, `emulators/qemu-a6700/`, the A6700 artifact receipts, and the rules in
[AGENTS.md](../AGENTS.md). It contains no firmware bytes and no camera commands to run.

Every step carries one label:

| Label | Meaning |
| --- | --- |
| **VERIFIED** | A repository record (E-ID) or receipt shows the step ran, with identities. |
| **PARTIAL** | Some parts are verified; the rest of the step is not recorded. |
| **UNVERIFIED** | The repository does not record a verified procedure or evidence for it. |
| **NOT RUN HERE** | Needs a camera, USB or a live session. This guide was written without any of them. |

Read the knowledge map before you act on any claim:

```sh
./venv/bin/python -m tools.research.knowledge_map query a6700            # macOS / Linux
```

```powershell
.\venv\Scripts\python.exe -m tools.research.knowledge_map query a6700   # Windows
```

## TL;DR

1. **A full dump of every partition is required before a partition set can be called complete.**
   The update file plus a partial camera read is **insufficient**. The update file carries
   5 of the 16 non-zero partitions that `partinf.conf` names (**VERIFIED**, E9200 section 4;
   correction in E9201 section 1). Its copies are also incomplete for the GUI work
   (`tools/research/a6700_jiritsu_dump.py`, `PARTITIONS` comment on nflasha15 and nflasha5).
   The camera-only inputs the emulator needs, `cxd90057.dtb` and `kemco.txt`, come from
   `/setting` (nflasha2) and are not in the update (emulator README; E9201).
2. **No complete A6700 dump is recorded.** E9201 read ten partitions once, under an approved
   service-mode session (**VERIFIED**). A later run, `artifacts/dumps/a6700-live-2026-11-29-full2/`,
   holds 16 partitions and says `complete: true` in its own `coverage.json` (**UNVERIFIED** as a
   dump: no E-ID, no recorded owner go-ahead, procedure only in its `report.json`). Section 2.3
   lists its details. Do not cite it as evidence until a record exists.
3. **`nflasha23` (PMBP, 64 MiB per E9201) has never been read on the A6700 by any recorded run.** AGENTS.md excludes it (`B:/dev/nflasha23` is internal flash and excluded, E0222).
   So "every partition" cannot be reached under the current rules without an owner decision
   (open frontier F02 in the [firmware-dumps map](map/firmware-dumps.md)).
4. **A whole-device image (`/dev/nflasha` alias, boot areas, unpartitioned gaps) is not recorded
   for the A6700.** Nothing in the A6700 records shows one was read, and E9201 read only
   allowlisted partitions.
5. **Any camera read needs an explicit owner go-ahead for that action.** A service-mode full dump
   is not standing-authorized (section 1). It must not run in ordinary tests.
6. Place inputs under `artifacts/a6700-boot/` (or point `A6700_EMMC`, `A6700_BACKUP` and `QBIN`
   at them). Hash every input against section 4. **The preflight checks existence, not hashes.**
7. Boot from a qcow2 overlay. The guest writes to the FAT boot sectors of `nflasha3` and
   `nflasha8` after mounting them, so a raw run damages the base image (**VERIFIED**, E9209).
8. Import copies, never originals, into Ghidra.

---

## 1. Safety limits (read before any camera-side step)

These limits are quoted from [AGENTS.md](../AGENTS.md) section 2, which controls. If anything
below disagrees with it, AGENTS.md wins.

> **Read-only camera observations (authorized 2026-11-10):** `tools/camera_debugger.py exec`,
> native read-only probes, `/proc`, `/sys`, bounded single-page (4 KiB) `/dev/mem` reads, and
> process-memory reads are always allowed. No writes, mode switches, SD changes, or teardown
> without explicit scope. Keep complete receipts, remove only owned helpers, and verify camera
> responsiveness (`/proc/uptime` monotonic, debugger responsive, `/tmp_bt` clean).

> **SAFETY NOTE (`E0314`, 2026-11-10; formerly cited as `E0454`):** Bulk `/dev/mem` physical scans
> (e.g., 16 MiB chunks) and page-table/kernel-memory sweeps dropped USB and **rebooted the camera**.
> They are **excluded** from standing read-only authorization; never run them without explicit
> per-incident user go-ahead.

> **SAFETY NOTE (`E0647`, 2026-11-19):** Reading PA `0x000F8000` through `/dev/mem` (single page)
> gave an external abort; Sony's exception monitor turns any such abort (even in user space) into
> a warm reboot. The kernel does not guard `/dev/mem`. Every camera `/dev/mem` access must pass
> `tools/devmem_policy.py`: only verified pages are standing-allowed; device-map/SRAM pages need
> per-address go-ahead; the first MiB and unmapped holes are forbidden unless the reader catches
> SIGBUS (`ro_page` v2, verified on the camera) and the address has a go-ahead; DRAM and `read()`
> on `/dev/mem` are forbidden.

> **SAFETY NOTE (`E0297`, `E0298`):** Do **not** read `/dev/stream` for OSD capture (rebooted
> camera). Use safe `im.elf` ptrace (`E0298`: OSD A/B `640×480` RGBA4444).

> **Device & storage boundaries (`E0219`, `E0222`):** Physical SD `E:\` is read-only for emulator
> inputs. Authorized diagnostic camera writes stay under `/tmp_bt` (except the explicitly
> authorized small SD diagnostic journal `E0219`, which remains unwritten and requires verified
> service ownership, non-overwrite creation, bounded write, flush/readback, and restart-survival
> evidence). `A:/dev/mmca` is SD (`E0222`); `B:/dev/nflasha23` is internal flash and **excluded**.
> Never guess from drive letters, concurrently write-mount SD, or issue raw storage writes.

> **Ordinary tests must never access USB, invoke service-mode backup, install firmware, replace
> drivers, or modify the camera.** A host monitoring window is not completion, successful STOP,
> restored hooks, drained DMA, or unloaded-module proof.

Additional rules for dumps (from this guide's author, consistent with AGENTS.md section 2):

- A **full dump** (every partition, or a whole-device read) is a service-mode operation on the
  A6700. It needs an **explicit per-action go-ahead from the owner**, naming the partitions and
  the output directory. A standing read-only authorization does not cover it.
- **Service-mode backups are excluded from ordinary tests.** No test, preflight or script may start
  one.
- Any `nflasha23` read is a decision for the owner, not a default (F02).
- **Personal data.** `nflasha2` (`/setting`), `nflasha11` (`/log`) and `nflasha12` (`/cert`) hold
  personal or device-identifying data (open frontier F02 in the
  [firmware-dumps map](map/firmware-dumps.md)). Do not commit, attach or publish their contents.
- **Never publish or commit** firmware, dumps, `BODYDATA.DAT`, extracted images, or camera-derived
  boot inputs. Cite only hashes, sizes and build strings (firmware-dumps rule H01).
- **Preserve originals.** Keep the update, the dumps and any backup unchanged; write outputs to
  separate directories; never refresh a hash silently (AGENTS.md section 4).

---

## 2. Sources and completeness

### 2.1 Summary by source

| Source | What it yields | Completeness for the A6700 | Evidence | Status |
| --- | --- | --- | --- | --- |
| **Update file** `BODYDATA.DAT` (Ver. 2.00, 1,024,017,848 bytes), decrypted offline | 5 partition images (`nflasha3, 5, 7, 8, 15`) plus `partinf.conf` and the updater tree | **Partial.** 5 of 16 non-zero partitions; the partitions it carries are shorter than their capacity and some are incomplete for the GUI work | E9200 sections 3-4; E9201 correction; `a6700_jiritsu_dump.py` `PARTITIONS` comments | **VERIFIED** (offline) |
| **Partial camera read** (E9201, Jiritsu `GET_FILE`) | 10 partitions absent from the update: `nflasha1, 2, 4, 6, 10, 11, 12, 13, 18, 22` (547,291,136 bytes) | **Partial.** Single pass; mounted partitions are live snapshots; nflasha23 excluded | E9201 sections 1-2 | **VERIFIED once**; **NOT RUN HERE** |
| **Run artifact `artifacts/dumps/a6700-live-2026-11-29-full2/`** (no E-ID) | 16 partitions: the 10 above plus `nflasha3, 5, 7, 8, 15, 30`, from a `2026-11-29` run of `a6700_jiritsu_dump` | Reports itself complete for the 16 allowed partitions (`coverage.json`: `complete: true`, `excluded: nflasha23`). Still not a whole-device image and not a second-pass confirmation | `report.json`, `coverage.json`, `SHA256SUMS.txt` in the artifact directory only | **UNVERIFIED** (section 2.3) |
| **Whole-device read** (`/dev/nflasha` alias, boot areas, gaps) | Would be the only source of unpartitioned bytes | **Not recorded** for the A6700 | none | **UNVERIFIED** |
| **`nflasha23`** (PMBP) | Would be the 2 MiB/64 MiB PMBP partition | **Not read**; excluded by AGENTS.md (E0222) | E9201 section 1; AGENTS.md | **Excluded** |

Consequence: no A6700 source yields the full partition set. The update plus E9201 gives 15 of
the 16 non-zero partitions that `partinf.conf` names, and nflasha23 is the sixteenth. The
2026-11-29 artifact would cover the same 15 plus `nflasha30`, but it has no evidence record.

### 2.2 Per-partition coverage

`partinf.conf` names 16 partitions with a non-zero size (E9200 section 4; E9201 correction).
Capacities below come from `tools/research/a6700_jiritsu_dump.py` (`PARTITIONS`, 512-byte sectors).

| Partition | partinf role (E9201) | Capacity (bytes) | Update image (E9200) | Camera read (E9201) | 2026-11-29 artifact |
| --- | --- | ---: | --- | --- | --- |
| nflasha1 | SYSTEM (Updater) | 25,100,288 | absent | yes, one pass | yes; SHA-256 prefix `2f716d79` matches E9201 |
| nflasha2 | SYSTEM (Setting) | 20,971,520 | absent | yes | yes; hash differs from E9201 (mounted, live) |
| nflasha3 | SYSTEM (Main) | 78,643,200 | 32,762,880 (FAT) | no | yes; update image is **not** a byte prefix of it |
| nflasha4 | MPR Flash Backup | 12,582,912 | absent | yes | yes; prefix `0e7efc1b` matches E9201 |
| nflasha5 | WBI2 boot image | 314,572,800 | 248,637,568 | no | yes; **update image is an exact byte prefix** |
| nflasha6 | Jiritsu | 26,214,400 | absent | yes | yes; hash differs from E9201 |
| nflasha7 | Rootfs (ext) | 16,777,216 | 5,222,400 | first 2 MiB only, equal to update | yes |
| nflasha8 | CP data (FAT) | 67,108,864 | 25,008,128 (FAT) | no | yes; update image is **not** a byte prefix of it |
| nflasha10 | Work | 12,582,912 | absent | yes | yes; hash differs from E9201 |
| nflasha11 | Log | 314,572,800 | absent | yes | yes; hash differs from E9201 |
| nflasha12 | Network/Cert | 41,943,040 | absent | yes | yes; prefix `0135c947` matches E9201 |
| nflasha13 | UpdaterWork | 4,194,304 | absent | yes | yes; prefix `5e943385` matches E9201 |
| nflasha15 | usr (ext) | 749,731,840 | 673,741,824 (`appFw.so` only, per the tool comment) | no | yes; **update image is an exact byte prefix** |
| nflasha18 | LensData | 20,971,520 | absent | yes | yes; prefix `99a7cca5` matches E9201 |
| nflasha22 | AiDictionary | 68,157,440 | absent | yes | yes; prefix `865b341e` matches E9201 |
| nflasha30 | reserved user group (optional in the tool) | 23,068,672 | absent | no | yes |
| nflasha23 | PMBP | 64 MiB (E9201) | absent | **not read** | **not read** |

"Prefix matches" compare a SHA-256 of the artifact file with a SHA-256 of the same length from the
start of the file (checked for the update images with local reads only). Differences in mounted
partitions (nflasha2, 6, 10, 11) between E9201 and the later run are consistent with E9201's own
warning that mounted partitions are non-atomic snapshots. They are not analysed here.

### 2.3 The 2026-11-29 run artifact (UNVERIFIED)

`artifacts/dumps/a6700-live-2026-11-29-full2/` contains 16 `.bin` files, `coverage.json`,
`report.json`, `info.txt` and `SHA256SUMS.txt`. Facts read from those files (not from a record):

- `report.json` names the tool `a6700_jiritsu_dump`, starts at `2026-11-29T00:45:20Z`, logs
  service authentication, a loader upload (SHA-256 `0891d189...`) and a ready worker.
- `coverage.json`: 16 selected and captured, `excluded: ["nflasha23"]`, `skipped: []`,
  `missing: []`, `complete: true`.
- Per-partition `zero_chunks` in `report.json` are 25 (nflasha3), 7 (nflasha8), 50 (nflasha15) and
  35 (nflasha30). Their meaning (genuine zero content or read gaps) is not recorded.
- `info.txt` is a `/proc/meminfo`-style snapshot taken during the run.

What this artifact does **not** establish: it has no E-ID, no receipt in `docs/evidence/`, no
recorded owner go-ahead, and no second-pass agreement. Its completeness claim is its own; the
repository has not checked it against a record. The owner should say whether this run was
authorized and whether it is the "full" dump meant in the request. Until an evidence record
exists, it must be labelled UNVERIFIED wherever it is cited.

---

## 3. Procedures

### 3.1 Offline decrypt of the 2.00 update (VERIFIED, E9200)

No camera, USB, SD, flash, service mode or `/dev/mem` is involved.

Inputs and tools (the decrypt scripts are **not** in this repository):

- `BODYDATA.DAT`, kept in a git-ignored directory. E9200 used `artifacts/firmware/a6700-2.00/`.
- [OlliV/fx30_fw](https://github.com/OlliV/fx30_fw) at commit `bfebe07` (`tools/decrypt_fdat.py`,
  `tools/fdat_to_tar.py`). Its keys and algorithm come from `DavidBuchanan314/fwtool.py`, branch
  `a7iv`. Python needs `pycryptodomex`.

Steps (E9200 sections 3 and 6):

1. Create an empty scratch directory for the decrypt output. Keep the scripts in their own
   directory. Pass the update as a path argument; do not run from inside the input directory.
2. Decrypt: `python decrypt_fdat.py BODYDATA.DAT fdat.bin`. Expected: `header magic:
   b'UDTRFIRM'`, `ok, last-flag True`, 1,020,017,152 bytes, every block checksum matched.
3. Unpack: `python fdat_to_tar.py fdat.bin firmware.tar`. Expected: `version 2.00  model
   0x20030001  region 0x00000000`, a firmware tar of 1,018,763,264 bytes.
4. Extract the partition images: `tar xf firmware.tar -C extracted 0700_part_image`. The images
   appear under `0700_part_image/dev/`.
5. Check: the `BODYDATA.DAT` SHA-256 must equal the pin in section 4, and each image must match
   E9200 section 4.

Windows note: the record gives POSIX commands. Run the same Python commands with `python` from the
scratch environment; no Windows run of this chain is recorded (**UNVERIFIED** on Windows).

### 3.2 Boot inputs and cp-fw from the update (PARTIAL)

- **VERIFIED:** `vmlinux.bin`, `initrd.img` and `av-cam.bin` are on `nflasha3`
  ([emulators/qemu-a6700/README.md](../emulators/qemu-a6700/README.md), "Inputs"; E9209 lists
  `/system` and finds `av-cam.bin` and `vmlinux.bin` there).
- **VERIFIED:** the listing form. For a standalone image, `mdir -i nflasha3.bin ::/` (mtools).
  The record uses `mdir -i "emmc-full.img@@0x2c00000" ::/` (E9210).
- **UNVERIFIED:** the exact copy commands. The records list files and hashes, not a verified copy
  step. Check the result against the pins in section 4.
- **VERIFIED (identity):** `cpapp-b.bin` (17,892,024 bytes) is a file on the FAT volume of
  `nflasha8` (E9230 input table lists `images/nflasha8.bin`, pinned at
  `f12fa369...`). The update's `nflasha8` is therefore sufficient for `cp-fw/cpapp-b.bin`.
  Other `cp-fw/` files (`tomco.txt`, `DmmCfg.bin`, `MIS.bin`, `cpImg.dat`, `OldAmtCL.bin`,
  `SysSound.bin`, `pcie_phy_fw.bin`) are listed in the same table; their copy step is not recorded
  as one command (**PARTIAL**).

### 3.3 Read the ten camera-only partitions (VERIFIED once, E9201; NOT RUN HERE)

This is a service-mode operation. It is **not** standing-authorized. Each run needs the owner's
explicit go-ahead; E9201 records that approval for its one run.

What the tool does (`tools/research/a6700_jiritsu_dump.py` docstring):

- Enters Senser service mode through the pinned Sony-PMCA-RE protocol.
- Uploads a worker script and an AArch64 loader through `SET_FILE_PATH` and `SET_FILE2`. On this
  body `/tmp/jiritsu` is the `nflasha6` mount, so both files are written to `nflasha6` and removed
  at the end.
- Reads allowlisted `/dev/nflasha*` partitions with `busybox dd` into one chunk file on the
  camera's `/tmp_wbshd` tmpfs, fetching each chunk with `GET_FILE`.
- Excludes `nflasha23`. It sends no raw write, format, firmware or factory command (E9201 lists
  `FORMAT`, `FIRMUP`, `FACTORY` among commands never sent).

Preconditions recorded in E9201 section 2:

- Windows host with WinUSB bound to `054C:0E76` (ILCE-6700 identity) and `054C:0336` (Senser
  service identity, staged by the owner).
- Sony-PMCA-RE at commit `a82f5baaa8e9c3d9f28f94699e860fb2e48cc8e0`.
- `libJit.so`, 2,760 bytes, built from `tools/native_camera/a6700_jiritsu_loader.S` with
  `aarch64-linux-gnu-gcc` 14.2 (`-shared -nostdlib`).
- The explicit flag `--confirm-helper-upload`, which the docstring names as required.

Command shape (read the file for the full flag list):

```sh
python -m tools.research.a6700_jiritsu_dump --output-dir <new-empty-dir> \
  --loader <path>/libJit.so --pmca-source <path>/Sony-PMCA-RE --confirm-helper-upload
```

Result (E9201 section 1): ten partitions, 547,291,136 bytes, per-chunk SHA-1 agreement, one pass.

Known limits:

- `GET_FILE` failed with status `0x10000006` on every file whose size is a multiple of 4096.
  Padding each chunk by three bytes made more than 1,000 reads succeed. The cause is not
  identified (C10, inference).
- One pass only. A second pass from a fresh power cycle is open (F02).
- Service-mode entry for CXD90057 is not a general, repeatable procedure. E9201 is one approved
  run. The BIONZ XR map frontier that says no verified entry sequence exists predates E9201
  (E9200 section 6a).

### 3.4 A full dump of every partition (UNVERIFIED; no recorded A6700 procedure beyond 3.3 and 2.3)

The repository records **no verified procedure** for a full A6700 dump:

- E9201 covers ten partitions, not sixteen, and excludes nflasha23 by rule.
- The 2026-11-29 artifact (section 2.3) shows a 16-partition run of the same tool, but no record
  states its command, its go-ahead, or its review. Its procedure is known only from its
  `report.json`.
- No A6700 record reads a whole-device `/dev/nflasha` image, the boot areas, or unpartitioned gaps.
- The A6700 map records one approved service-mode read and says no general service-mode
  sequence is verified.

So a full A6700 dump, as the owner defines it, currently has **no documented procedure, no
verified tool mode for every partition, and no recorded go-ahead**. Any such run would be a new,
explicit, per-action service-mode operation that needs the owner's go-ahead for the exact
partition list and output directory, and it must follow section 1. Do not derive steps from
another body's procedure.

### 3.5 Assemble the local eMMC image (PARTIAL)

Tool: `emulators/qemu-a6700/build_emmc_image.py` (its docstring gives the usage).

```sh
python3 emulators/qemu-a6700/build_emmc_image.py <partinf.conf> <images-dir> <output.img> [size-MiB]
```

- `partinf.conf` is `0300_partconf/partinf.conf` from the update's tar (E9200 section 4).
- The script writes a Sony partition table at sector 0 (magic `8246`, version `2.00`, one entry
  per partition from `partinf.conf`), then places each image at its start sector. A **missing
  image stays zero**, so a build from the update alone produces an image with zero partitions.
  This is a gap, not a verified partial state.
- E9202 used a 4 GiB image (`4096`). The driver reports `eMMC: 4096MiB`.
- **VERIFIED defect (E9209 section 1):** an image built from `partinf.conf` alone had zero bytes at
  the `nflasha3` and `nflasha8` offsets, so both FAT mounts failed with `EINVAL`. The local fix
  wrote the images into the file with `dd ... conv=notrunc` at sectors `0x16000` (`nflasha3`) and
  `0xEC000` (`nflasha8`). Apply only to a local image file.
- **Known-good identity:** `emmc-full.img`, SHA-256
  `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d` (E9209 section 1).
  **UNVERIFIED** whether a fresh build reproduces it byte for byte. Note: "emmc-full" is a name
  for the local image, not evidence of a complete device image; it contains the partitions that
  were placed in it.

### 3.6 Build the QEMU `sony-a6700` machine (PARTIAL)

```sh
sh emulators/qemu-a6700/build_qemu.sh /path/to/qemu-10.0.0
```

- Source tarball: QEMU 10.0.0, SHA-256 `22c075601fdcf8c7b2671a839ebdcef1d4f2973eb6735254fd2e1bd0f30b3896`
  (script header).
- The script first runs `install_machine.sh`, then configures and runs `ninja` for
  `qemu-system-aarch64`. Debian packages are in the script header.
- A macOS build is in use by the author; no separate build receipt is recorded.
- **UNVERIFIED:** a Windows build. The script is POSIX `sh`; use WSL and record the result as yours.

### 3.7 First boot (VERIFIED, E9202)

```sh
sh emulators/qemu-a6700/run_first_boot.sh <qemu-build-dir> <kernel-dir> [seconds] [emmc-image]
```

- `<kernel-dir>` must hold `vmlinux.bin`, `initrd.img`, `cxd90057.dtb` and `kemco.txt`.
- E9202 observed EL3 to EL1 hand-off, DTB parse, GIC probe, a 2 MHz timer, five PL011 UARTs,
  initrd unpack, `VFS: Mounted root (ext2 filesystem)`, and the real `/sbin/init`. Its
  `dma330_probe` stop is superseded; the current checkpoint is in AGENTS.md section 3.

### 3.8 Research runs with the shared runner (VERIFIED tool, used by recorded receipts)

```sh
./venv/bin/python -m tools.research.a6700_preflight                   # macOS / Linux
.\venv\Scripts\python.exe -m tools.research.a6700_preflight           # Windows
```

- Prints a PASS / WARN / FAIL table; exits 1 on any FAIL. It starts, stops and modifies nothing.
- It checks that inputs **exist** (`QBIN`, the eMMC image, `Backup.bin`, other boot inputs). It
  does **not** check their hashes (section 4).
- A running `qemu-system-aarch64` belongs to someone else until shown otherwise
  ([A6700_SESSION_SETUP.md](A6700_SESSION_SETUP.md) section 1).

```sh
./venv/bin/python -m tools.research.a6700_run <new-run-dir> --machine-opts gpe-execute=on,hwtimer-irq=on --timeout 200
```

- The run directory must be new. The runner creates the overlay with `qemu-img`, writes
  `summary.json`, and records the QEMU binary's SHA-256.
- **Observer-free rule (E9211; AGENTS.md section 4).** A claim that execution stops at a point
  needs one run without gdbstub or single-stepping. Use `tools/research/gdb_rsp.py` for stop
  claims, not `artifacts/a6700-boot/analysis/hwtimer_probe.py`.
- QEMU runs never touch the camera.

### 3.9 Ghidra import of copies (VERIFIED for the headless path, E9318)

Import copies, never originals. Dry run first (default; changes nothing):

```sh
./venv/bin/python -m tools.research.ghidra_mcp headless-import --file <copy> --sha256 <expected-sha256> \
  --project-dir <dir> --project-name <name>
```

Add `--run` to execute; `--overwrite` only to replace a same-named program. A refused import can
exit 0, so read the log (H25 in the [ghidra-a6700 map](map/ghidra-a6700.md)). The shared server on
`127.0.0.1:8089` is started with `./venv/bin/python -m tools.research.ghidra_mcp start --project
~/ghidra-projects/a6700-headless.gpr`. Do not run full auto-analysis on `appFw.so` or
`vmlinux.bin`; use `/vmlinux-kallsyms.elf` for kernel names.

---

## 4. Identity and hash rules

- Keep the update, dumps and backups as they are. Write outputs to separate directories.
- `artifacts/` and `dumps/` are git-ignored. Check with `git status` before any commit.
- A hash is a pin. A new hash is a new fact: record it in an evidence record and mark the
  superseded conclusion. Do not overwrite a pin (AGENTS.md section 4).

Checking a hash: `shasum -a 256 <file>` (macOS), `sha256sum <file>` (Linux),
`Get-FileHash -Algorithm SHA256 <file>` (Windows PowerShell).

**Pins recorded in the repository**

| Input | Size (bytes) | SHA-256 | Source |
| --- | ---: | --- | --- |
| `BODYDATA.DAT` (update 2.00) | 1,024,017,848 | `d3c7db5b9b40c89b11ecf03addf0f6ff1d9b917acf9f55e46360462e86db847c` | E9200 |
| `nflasha3` (update) | 32,762,880 | `19ea9c502eac74558cf296a02c3a78e555b6575929aff0e1ab7a72fbaf4602ed` | E9200 |
| `nflasha5` (update) | 248,637,568 | `f0f728ac06680e9e237383606d3b920ceebc94ee5a6bd5e00eba2929f88eba48` | E9200 |
| `nflasha7` (update) | 5,222,400 | `57d151c0fa87f0be54c541635b59bc4e5b2423c56ebdf51a50d6992a92bd4b52` | E9200 |
| `nflasha8` (update) | 25,008,128 | `f12fa3699da841786b9d55314c7e05c8fa27c2d1b60a0274e40026b4399a91ed` | E9200, E9230 |
| `nflasha15` (update) | 673,741,824 | `8dfa61a10f3c91f39e13fc640ad022afcd697168a9d3a3d15353a0ad1e70f872` | E9200 |
| `nflasha1` (camera, E9201) | 25,100,288 | `2f716d796d42f3367919ce5cdb4afb16f988e161f92106a2b85559c2e92b60bf` | E9201 |
| `nflasha4` (camera, E9201) | 12,582,912 | `0e7efc1b...82cb` (abbreviated in E9201; full value in its gitignored `SHA256SUMS.txt`) | E9201 |
| `vmlinux.bin` | 6,610,952 | `bf878384f09ac2fc7ca5cd673e7ededb803a214f3fb410e19102ce575d6b16da` | emulator README |
| `initrd.img` | 5,218,304 | `76e56da1585c60b3addede9e6180f8695a8aca7ab4077d3253300472df9a5a19` | emulator README |
| `cxd90057.dtb` | 16,875 | `c5735ad9c6da8c48fb24eeee0bb743d07c486a47d5db19bef13b5eaea24ad280` | emulator README, E9201 |
| `emmc-full.img` | (sparse) | `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d` | E9209 |
| `run/fat/Backup.bin` | 2,351,065 | `63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823` | E9218, E9219 |
| `cp-fw/cpapp-b.bin` | 17,892,024 | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` | E9230 |
| `sabin/idt_cam.bin` | 167,312 | `a418791bdaabde26582ff1ce3e3d2c68beb9282ba7da91d1ec14be73cd3d485b` | E9315 |
| `libJiritsu.so` (update `nflasha15`) | 233,416 | `f515adb30e562b98b5b4dfb4f9925221b78f8a2ccad1e8dfba62a42d4157db0e` | E9200 |
| `libsencore.so` (update `nflasha15`) | 385,520 | `62241744565abf87a683c94ea8e22357aaf3d5b10adecb0821f0a42192409ba7` | E9200 |

The qemu-a6700 map (C93) records that a `vmlinux.bin` size quoted in the emulator README
(7,008,256 bytes) did not match the measured size. Trust the hash, not a size quoted in prose.

---

## 5. Placement and preflight

Defaults come from `tools/research/a6700_run.py` and `tools/research/a6700_preflight.py`.
Paths are relative to the repository root.

| Input | Default path | Override | Used by |
| --- | --- | --- | --- |
| eMMC image | `artifacts/a6700-boot/emmc-full.img` | `A6700_EMMC` | `a6700_run`, `a6700_preflight` |
| Backup | `artifacts/a6700-boot/run/fat/Backup.bin` | `A6700_BACKUP` | `a6700_run`, `a6700_preflight` |
| Kernel | `artifacts/a6700-boot/vmlinux.bin` | none | `a6700_run`, `run_first_boot.sh` |
| Device tree | `artifacts/a6700-boot/cxd90057.dtb` | none | same |
| Initrd | `artifacts/a6700-boot/initrd.img` | none | same |
| AV-cam | `artifacts/a6700-boot/av-cam.bin` | none | `a6700_run` |
| Kernel parameters | `artifacts/a6700-boot/kemco.txt` | none | `a6700_run`, `run_first_boot.sh` |
| CP firmware | `artifacts/a6700-boot/cp-fw/` | none | CP runs (E9222, E9230) |
| QEMU binary | `~/qemu-a6700-build/qemu-10.0.0/build/qemu-system-aarch64` | `QBIN`, or the host config | `a6700_run` |

The host config (`artifacts/.host-state/<platform>/hostconfig.json`) is device-local and never
synced ([HOST_SWITCHING.md](HOST_SWITCHING.md)).

Checklist: 1. Hash every input against section 4 (the preflight will not). 2. Run the preflight; a
FAIL stops. 3. Make an overlay for any run that writes to the eMMC.

---

## 6. What the emulator and Ghidra need

| Need | Source that is sufficient | Completeness | Status |
| --- | --- | --- | --- |
| `vmlinux.bin`, `initrd.img`, `av-cam.bin` | update `nflasha3` | Sufficient as recorded | **PARTIAL** (copy steps unrecorded) |
| `cp-fw/cpapp-b.bin` (Ghidra `/cp/cpapp-b.bin`) | update `nflasha8` | Sufficient (E9230 hash check) | **VERIFIED** identity |
| `cxd90057.dtb`, `kemco.txt` | camera `/setting` (nflasha2) | **Camera-only**; not in the update | DTB **VERIFIED** (E9201); `kemco.txt` hash **not recorded** |
| `emmc-full.img` for boot | all 16 partitions placed | Gaps stay zero (section 3.5) | **PARTIAL** |
| `Backup.bin` (`run/fat/`) | none recorded | **Origin unknown**; E9218 and E9219 record it as stock, no read path | **UNVERIFIED** |
| nflasha23 | not needed by any recorded run | Not read | Excluded |

So the **update is sufficient** for the kernel, initrd, `av-cam.bin` and `cpapp-b.bin` identity.
It is **not sufficient** for a boot that needs the device tree, `kemco.txt`, the camera-only
partitions or a complete eMMC layout. Those come only from the camera.

---

## 7. FAQ

**Can I get the whole ILCE-6700 eMMC?**
Not from the repository. It holds the update's five images and E9201's ten camera-read partitions,
which is 15 of 16 non-zero partitions. nflasha23 is excluded. The 2026-11-29 artifact (section 2.3)
reports 16 partitions but has no record and no recorded go-ahead. A whole-device image is not
recorded.

**Is the update plus a partial read enough?**
For identity and for the kernel, initrd, `av-cam.bin` and `cpapp-b.bin`, yes. For a boot that
needs the device tree and `kemco.txt`, no: those exist only on the camera (`/setting`).
The owner's rule, that only a full dump yields all partitions completely, is consistent with this:
the update does not carry the camera-only partitions and does not show a whole-device image.

**Do I need the camera at all?**
For the offline route, no, for the components listed in section 6. The emulator's device tree
and `kemco.txt` need the camera.

**Is the update decrypt safe?**
It is offline. E9200 used no camera, USB, SD, flash, service mode or `/dev/mem`.

**Is the camera read safe?**
It is not standing-authorized. It needs service mode, a helper upload and an explicit owner
go-ahead. E9201 is the only recorded run; the 2026-11-29 artifact is unrecorded.

**Why does the preflight pass with a wrong file?**
It checks existence only. Hash every input yourself (section 4).

**Which QEMU runs the machine?**
QEMU 10.0.0 with the `sony-a6700` machine, built by `emulators/qemu-a6700/build_qemu.sh`. The
existing emulators do not run these partitions unmodified; the ILCE-6700 is AArch64 CXD90057
(E9200 section 7).

**What is `cpapp-b.bin`?**
The CP application on `nflasha8` (`/cp`), a flat ARM32 image loaded at `0x00108000` (ghidra-a6700
map, the shared CP program). Its hash is in section 4.

**Where does `Backup.bin` come from?**
E9218 and E9219 call it stock and record no read path. See section 8.

**Can I commit the results?**
No. Firmware, dumps and camera-derived inputs stay in git-ignored directories. Commit only the
evidence record, the hashes and the sizes.

**Is the 2.00 read a complete, two-pass dump?**
No. E9201 is one pass, ten partitions, with mounted partitions as live snapshots. The 2026-11-29
artifact is a separate, unrecorded run (section 2.3).

**Can this write to the camera or flash new firmware?**
No. Nothing in this guide does that, and AGENTS.md forbids it without explicit scope.

---

## 8. Troubleshooting

| Symptom | Likely cause (repository record) | Action |
| --- | --- | --- |
| Preflight shows `missing:` for an input | Input not placed (section 5) | Place it, then hash-check it. |
| eMMC boot reports `partition table invalid` | The image has no Sony partition table, or sector 0 is zero (E9202 section 4b) | Rebuild with `build_emmc_image.py` (section 3.5). |
| `nflasha3` or `nflasha8` mount fails with `EINVAL` | Zero bytes at the `partinf.conf` offsets (E9209 section 1) | Apply the local `dd` fix to the local image only. |
| FAT boot sector of `nflasha3` or `nflasha8` is zero after a run | The guest wrote 512 zero bytes to sector 0 after mounting (E9209) | Boot from an overlay. |
| Early boot stops at `dma330_probe` | The first-boot record's stop (E9202 section 3); superseded | Use `a6700_run` and check AGENTS.md section 3. |
| Camera read: `GET_FILE` status `0x10000006` | The file size is a multiple of 4096 (E9201 C10, inference) | The tool pads each chunk by three bytes. Cause not identified. |
| Preflight shows a running `qemu-system-aarch64` | Another session's run (A6700_SESSION_SETUP section 1) | Do not kill it. |
| Ghidra import exits 0 but logs `Found conflicting program file` | A refused import (H25, E9318) | Read the log. |
| Two programs named `cpapp-b.bin` in Ghidra | Two bases or languages (ghidra-a6700 F02) | Address `/cp/cpapp-b.bin` by full path. |
| Full analysis runs for hours on `vmlinux.bin` | Large programs are not for full auto-analysis | Use `/vmlinux-kallsyms.elf`. |
| Camera reboots, USB drops or a read aborts | The E0314 or E0647 incident class (section 1) | Stop all camera activity, keep the receipts, ask the owner. Do not retry. |

---

## 9. What we cannot tell you

These gaps are stated, not filled in.

- **A complete A6700 dump.** No record defines or performs one. The 2026-11-29 artifact claims 16
  partitions but has no evidence record, so it is not verified.
- **Whether the 2026-11-29 run was authorized.** Its artifact exists; no go-ahead is recorded.
- **Whether `zero_chunks` in the 2026-11-29 report are genuine zeros or read gaps.** Not analysed.
- **Why the update's `nflasha3` and `nflasha8` images are not prefixes of the live partitions.** The
  update and live reads differ in mounted FAT content; the cause is not recorded.
- **The reason the update lacks the ten partitions.** E9200 and E9201 record that the update does
  not carry them. No record says the updater never ships them, and no record shows the factory or
  calibration contents of `nflasha2` or `nflasha4`.
- **Origin of the stock `Backup.bin`.** E9218 and E9219 call it stock and record no read path.
- **nflasha23.** Excluded by AGENTS.md (E0222); the owner has not decided whether it may be read (F02).
- **Whole-device and boot-area coverage.** Not recorded for the A6700. The `partinf.conf` boot
  entries, if any, are not identified in the A6700 records.
- **Reproducibility of `emmc-full.img`.** A fresh build is not shown to match the pinned hash.
- **The copy steps out of the FAT images.** Only `mdir` listings are recorded.
- **`kemco.txt`.** Its hash is not recorded (emulator README).
- **A second camera pass.** Repeating the read in a fresh power cycle is open (F02).
- **Firmware newer than 2.00.** E9200 section 7 says this was not checked.
- **A general service-mode entry for CXD90057.** Only one approved run is recorded (E9201).
- **The Senser authentication path.** `libsencore.so` names an RSA public-key path; not derived
  (E9200 section 6a).
- **Windows QEMU build and run for the A6700.** Not recorded.
- **Whether the chain works on another host.** No A6700 run on a second host is recorded.
- **Consistency of the camera read.** Mounted partitions are live snapshots (E9201).

---

## 10. Related documents

- [A6700_SESSION_SETUP.md](A6700_SESSION_SETUP.md): start-of-session checklist, Ghidra MCP server,
  probe conventions and parallel-agent rules.
- [CONTAINER_WORKFLOW.md](CONTAINER_WORKFLOW.md): container image for offline RE work.
- [HOST_SWITCHING.md](HOST_SWITCHING.md): one checkout across hosts and device-local `artifacts/.host-state/`.
- [emulators/qemu-a6700/README.md](../emulators/qemu-a6700/README.md): the machine, its inputs and
  the first-boot record.
- Map pages: [firmware-dumps](map/firmware-dumps.md), [bionz-xr](map/bionz-xr.md),
  [qemu-a6700](map/qemu-a6700.md), [ghidra-a6700](map/ghidra-a6700.md).
- Evidence: E9200 (offline decrypt), E9201 (camera read), E9202 (first boot), E9209 (eMMC image),
  E9218, E9219 and E9230 (CP inputs), E9318 (headless import).
