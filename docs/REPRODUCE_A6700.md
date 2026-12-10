# Reproducing the ILCE-6700 environment from its inputs

Goal: a developer who has only the three inputs below rebuilds every derived artifact (Rust tools,
plugins, indexes, derived Ghidra projects, strmaps, maps) with one command. Nothing derived is
copied between hosts; Syncthing carries only inputs, notes and receipts ([HOST_SWITCHING.md](HOST_SWITCHING.md)).

The identities below are read by the tools from one manifest,
[`tools/research/a6700_inputs.toml`](../tools/research/a6700_inputs.toml). This page and the manifest
must agree. No proprietary content is published here or in the repository: only names, sizes and SHA-256.

## 0. Checkout (workspace layout)

```sh
git clone https://github.com/AlphaPrism-dev/workspace.git AlphaPrism
cd AlphaPrism && ./bootstrap.sh           # Windows: .\bootstrap.ps1 ; clones the repos of repos.lock
```

This gives `AlphaPrism/prism-research` (this repository) and `AlphaPrism/emulators` (QEMU machine and
plugin C code, found through `project_paths.emulators_location()`); see
[A6700_SESSION_SETUP.md section 0](A6700_SESSION_SETUP.md#0-repository-layout-split-of-2026-12-09).
Firmware identities are meant to move to the `devices` repository (follow-up, see the manifest header).

## A. ILCE-6700 firmware 2.00 and a camera dump

Paths are relative to the `prism-research` checkout. `bootstrap` = needed by the setup; the others
are recorded for provenance.

| Input | Path | Size (bytes) | SHA-256 | Setup needs it |
| --- | --- | ---: | --- | --- |
| firmware 2.00 tar | `artifacts/firmware/a6700-2.00/firmware.tar` | 1018763264 | `f38eaf5f7667261dedeec319e50c9cd22b78569c577f755b9391a879c05dbbdf` | no |
| FDAT | `artifacts/firmware/a6700-2.00/fdat.bin` | 1020017152 | `e48b05235ddba0d8098fa4d71dd88d85ffe4e5ab440581003c6c3b4d5a813373` | no |
| BODYDATA.DAT | `artifacts/firmware/a6700-2.00/BODYDATA.DAT` | 1024017848 | `d3c7db5b9b40c89b11ecf03addf0f6ff1d9b917acf9f55e46360462e86db847c` | no |
| eMMC image (dump) | `artifacts/a6700-boot/emmc-full.img` | 4294967296 | `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d` | yes |
| second eMMC capture | `artifacts/a6700-boot/emmc-full-live2.img` | 4294967296 | `155f0afe2646ac35181f2268d7426c4f5a6b94e77afc3b7bdd1a51d07f7abea8` | no |
| AP kernel | `artifacts/a6700-boot/vmlinux.bin` | 6610952 | `bf878384f09ac2fc7ca5cd673e7ededb803a214f3fb410e19102ce575d6b16da` | yes |
| AP device tree | `artifacts/a6700-boot/cxd90057.dtb` | 16875 | `c5735ad9c6da8c48fb24eeee0bb743d07c486a47d5db19bef13b5eaea24ad280` | yes |
| AP initrd | `artifacts/a6700-boot/initrd.img` | 5218304 | `76e56da1585c60b3addede9e6180f8695a8aca7ab4077d3253300472df9a5a19` | yes |
| av-cam.bin | `artifacts/a6700-boot/av-cam.bin` | 13805416 | `d31bdf03e736da47a1195170e8a72a00a3559ee594ac99799e070d5fa30080ad` | yes |
| kemco.txt | `artifacts/a6700-boot/kemco.txt` | 1731 | `1cdf25cf232a86f8a80298245d944e5913ade69dbd11f0bf870dabed57ef8772` | yes |
| Backup.bin | `artifacts/a6700-boot/run/fat/Backup.bin` | 2351065 | `63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823` | yes |
| CP application | `artifacts/a6700-boot/cp-fw/cpapp-b.bin` | 17892024 | `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` | yes |
| appFw.so | `artifacts/a6700-boot/analysis/usr_full/lib/appFw.so` | 89027992 | `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3` | yes |
| kallsyms ELF | `artifacts/a6700-boot/analysis/vmlinux-kallsyms.elf` | 8496097 | `384631de6753a6dae5c2324852a4b9b9dd912a679f67c20add765ae406188b24` | yes |
| kernel modules | `artifacts/a6700-boot/analysis/usr_full/kmod/*.ko` | 120 files | tree `db223188a51c6ef06b42014671146c5201bb84111db043209de55c2d0de0a377` | yes |
| extracted usr partition | `artifacts/a6700-boot/analysis/usr_full/` | directory | via appFw.so and kmod | yes |

How to get them: the dump with [A6700_DUMPING_GUIDE.md](A6700_DUMPING_GUIDE.md); the boot files,
`cpapp-b.bin` and `usr_full` from the dump as in [A6700_SESSION_SETUP.md](A6700_SESSION_SETUP.md)
sections 2.6, 2.7 and 2.10; the update package from Sony's ILCE-6700 2.00 download. The tree hash is
`cat <dir>/*.ko | sha256sum` over the names sorted.

## B. Sony GPL kernel source

| Input | Path | Size (bytes) | SHA-256 |
| --- | --- | ---: | --- |
| `linux-kernel.tar.gz` of the ILCE-6700 2.00 open-source release (oss.sony.net) | `artifacts/sony-gpl/ilce-6700-v200/linux-kernel.tar.gz` | 109976756 | `fb39a21e67d6728e716adce36505f2b38ef8b37a76e3560025059371f373ec90` |

The setup extracts it to `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel` (derived, not synced).

## C. Host tools

| Tool | Where | Used by |
| --- | --- | --- |
| Python >= 3.11 | Windows and WSL | everything (`venv/` per side) |
| Rust (stable, rustup) | Windows and WSL, each its own | `tools/native/*` crates (binsearch, trace reader, rootfs index) |
| WSL 2 (Ubuntu) | Windows hosts | QEMU and TCG plugins |
| QEMU build dependencies (gcc, meson, ninja, glib, pixman) | WSL/Linux | `emulators/qemu-a6700/build_qemu.sh`, plugins |
| Ghidra 12.2 + JDK 21+, `GHIDRA_HOME` | host running Ghidra | derived Ghidra projects, strmaps ([TOOLCHAIN.md](TOOLCHAIN.md)) |

## The one command

```sh
bash scripts/bootstrap.sh          # Linux / WSL (also builds the TCG plugins)
```

```powershell
.\scripts\bootstrap.ps1            # Windows
```

After the venv and host config it runs `python -m tools.research.a6700_setup`, which checks the
inputs above and then runs each tool's `ensure_ready()` in order: `gpl-source`, `rust`, `plugins`
(Linux/WSL), `rootfs-index`, `derived-ghidra` (with strmaps and the CP reference index), `symreach`,
`knowledge-map` (check only; tracked outputs are never rewritten), `cp-backup` (the default co-sim CP Backup overlay `ms`, sha256 `e6229f49...40aa1d1c9`: verified, or rebuilt from the pinned `6cB` overlay with `a6700_cp_backup_overlay make-mapb`, E9768; the bytes are never committed), `cp-map` (database only,
`--index-only`). A missing input stops only the steps that need it, with its path, size and SHA-256.

```sh
python -m tools.research.a6700_inputs            # presence and size of every input
python -m tools.research.a6700_inputs --verify   # also SHA-256 (cached per host)
python -m tools.research.a6700_setup --list      # steps and their inputs
python -m tools.research.a6700_setup --skip derived-ghidra,cp-map
```

Not covered by the bootstrap: the QEMU build itself (`emulators/qemu-a6700/build_qemu.sh` in WSL),
co-sim pair rungs (made by runs; pinned ones are receipts and sync), and the probe-poke plugin, which
builds on the first `a6700_gate_run --probe-poke` because it needs a rung.
