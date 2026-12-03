# E9318 — ILCE-7C Mod Loader v2: core load hangs the UI on CPU 2, and submenus need the list relayout

- **Date:** 2026-12-01
- **Scope:** Mod Loader v2 (`MLCR` core, `--target a7c`) in the `sony-a7c` QEMU machine (`emulators/qemu-a7c`), with ILCE-7C 2.00 `viewUnified2.so` and `libtestcmd.so`.
- **Code:**
  - `tools/native_camera/mlv2/mlv2_sys.h` (`ml_flush_all`, `MLV2_FLUSH_CPU_MASK`)
  - `tools/native_camera/mlv2/mlv2.h` (A7C `MLV2_MENU_REFRESH_OFF`)
- **Builds on:** [E9203](9203-ilce-7c-qemu-and-mlv2-port.md) and [E9204](9204-ilce-7c-menu-after-liveview-and-focus-bracket.md).

## Question

Once the panel's Mod Loader flow had installed the guard, `MENU` stopped answering in the A7C emulator. Which step causes this?

## Method

Everything was run in QEMU with `A7C_FRESH=1`.

**Patch bisection.** A test build of `mlv2_guard.c` takes `MLV2_ONLY=<mask>` and writes only the selected patches:

| Bit | Patch |
| --- | --- |
| 0 | shim |
| 1, 2 | tab rectangle slots |
| 3 | `set_root` hook |
| 4 | `refresh` hook |
| 5 | `open_item` hook |

When the mask is set, the cave, hook and rectangle checks are skipped, so the patches can be added one by one in one boot.

**Freeze test.** `ptfreeze` runs `PTRACE_ATTACH`/`DETACH` on all 185 `im.elf` threads and writes nothing.

**Core stages.** `core.bin` variants were built with `CORE_STAGE=0..4`, from `core_init` returning at once up to the full core.

**Transfer.** Files reached the guest through the hostwin window (`A7C_HOSTWIN`, `hostwin_get`), about 1 s per file.

## Results

### 1. The guard and its patches do not stop the UI

| Patches | `MENU` and keys |
| --- | --- |
| `ptfreeze` only (no writes) | normal |
| shim | menu opens |
| + rect slots | keys move focus |
| + `set_root` hook | tab switch works |
| + `refresh` hook | tab switch works |
| + `open_item` hook | an item ("File Format") opens |

With all six patches in place and no `/tmp_bt/mlv2/core.bin`, the menu works.

### 2. Loading `core.bin` pins the UI thread to a CPU that never runs it

- **Symptom.** With `core.bin` present, even the stage-0 core (`core_init` returns 0) hangs the menu. `mod_loader.log` stays empty, so `core_init` is never reached.
- **Thread state.** `Appframework` (tid 384, SCHED_RR) is `R` with `Cpus_allowed_list: 2` and is never scheduled.
  - `ptrace` cannot stop it.
  - `/proc/stat` shows CPU 2 and CPU 3 at about 100 % system time, taken by the camera core's kernel threads (`exec.coremode=1`).
  - CPU 0 and CPU 1 sit in `wfi`.
- **Cause.** `shim_try_core` calls `ml_flush_all`, which sets the calling thread's affinity to CPU 0, 1, 2 and 3 in turn and runs `cacheflush` on each. On the ILCE-6400 all four CPUs run Linux tasks. On the ILCE-7C the thread never comes back from CPU 2.
- **Confirmation.** `sched_setaffinity(384, {0,1})` from a helper released the thread. It finished the loop, and `stage0_init` and `core_load` appeared in the log; the menu opened.
- **Fix.** `MLV2_FLUSH_CPU_MASK` is `0x3` for `MLV2_TARGET_A7C` and `0xf` otherwise. `ml_flush_all` skips CPUs outside the mask. The shim and the core both use it, for core loads and mod hook installs.
- **Result.** In a clean boot with the panel's normal loader flow, `core_init`, `core_view_bias` and `core_load` are logged, the UI keeps running, and the seventh **Mods** tab lists **Focus Bracket – OFF >**.

### 3. Submenus need the list relayout

- **Symptom.** With `MLV2_NO_MENU_REFRESH` (the A7C used `refresh_rows` only), entering a submenu rewrote the row texts but kept the Mods tab's row count. Focus Bracket showed only "< Back".
- **Fix.** `MLV2_MENU_REFRESH_OFF` for the A7C is `viewUnified2.so + 0x7fada8`. That function:
  - clears `menu + 0x18400 + 0x2a8`;
  - calls the layout routines;
  - calls the hooked refresh (`+0x7fa718`);
  - tail-calls `+0x7fac18`.

  It sits at `open_item` hook + `0xcc`, the same distance as on the ILCE-6400 (`+0x5ac044` / `+0x5ac110`). The A7C no longer sets `MLV2_NO_MENU_REFRESH`.
- **Result.** The Focus Bracket submenu shows:
  - "< Back" and "Mod Status OFF";
  - Mode, Step Width, Shots and Order on page 1/2;
  - Exp Smooth and Interval on page 2.

## Remaining boundaries

- **First open after a fresh core.** The first time the menu opens after a new core loads, it draws an empty list and closes. The next `MENU` works. Not yet explained.
- **CPU mask.** The `0x3` mask assumes that ARMv7-MP broadcasts `DCCMVAU`/`ICIMVAU` to the inner-shareable domain, so UI threads that later run on CPU 2 or 3 see the new code. This has not been checked on a camera.
- **Not run:**
  - FocusBracket itself, switched ON: QEMU has no lens model and no completed still capture.
  - `tools/research.knowledge_map` was not rebuilt for this record.
