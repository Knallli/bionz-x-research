# Emulators

Machines that boot captured Sony firmware on a PC. Firmware images and captures stay
local and are never committed.

| Folder | What it is |
| :--- | :--- |
| [`qemu-a6400/`](qemu-a6400/README.md) | QEMU `sony-a6400` machine family (`CXD90045`, 8 bodies): boot, browser rear panel, mod hot-reload ([status](qemu-a6400/STATUS.md)) |
| [`qemu-a6700/`](https://github.com/AlphaPrism-dev/emulators/tree/main/emulators/qemu-a6700) | BIONZ XR `ILCE-6700` AP/CP QEMU research. The active machine sources live in `AlphaPrism-dev/emulators`. See the [checkout and PR layout](../docs/A6700_SESSION_SETUP.md#0-repository-layout-split-of-2026-12-09). |
| [`qemu-a7c/`](qemu-a7c/README.md) | `ILCE-7C` QEMU machine (`sony-a7c`), `hostwin` shared-RAM mod loader. [FocusBracket](../mods/focus_bracket_a7c/README.md) has separate Unicorn tests. End-to-end capture remains open |
| [`qemu-a7rm3a/`](qemu-a7rm3a/README.md) | Standalone `ILCE-7RM3A` QEMU machine (`sony-a7rm3a`, derived from `sony-a7c` CXD900X0), browser panel, and local dump inputs |
| [`a6000/`](a6000/README.md) | `ILCE-6000` emulator run/provisioning scripts and web UI |

In the frozen a6700 [GPE example](qemu-a6700/README.md), use `GPE_EXECUTE=1 QEMU_EXTRA="..."`.
The [first-boot script](qemu-a6700/run_first_boot.sh) ignores `EXTRA_QEMU` and drops those options.

The fast Unicorn engine (kernel `L2` and user-space `L3` slices) is a Python package in
`src/a6400/execution/`, not here.
