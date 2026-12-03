# E9281 — BM-3.5 kernel-space movie CC hook: the `module_alloc`/`insmod` route installs and dispatches, and the stock continuation faults

- **ID:** E9281
- **Date:** 2026-11-30
- **Claim:**
  1. **A user-space process can reach the owned executable allocation through the ordinary module loader.** `insmod`
     (`/sbin/insmod` → busybox) calls `sys_init_module`; the loader allocates the module's `.text` from the boot's
     module region `0x5f000000 - 0x60000000`. The live guest's `/proc/kallsyms` lists `module_alloc` at
     `0x60111e38` and `v7_coherent_kern_range` at `0x60119de4` (run 1), matching the `MOD_LOADER_V2_DESIGN.md`
     "Arrivederci kernel placement" disassembly of the hash-checked `vmlinux.bin`. That capture proves **presence
     only**: `module_alloc` is present in kallsyms but **unexported** — `MOD_LOADER_V2_DESIGN.md:523-525` records
     that neither allocator appears in the retained export-symbol list, and the 4,047-line `__ksymtab_*` capture
     (`artifacts/tests/qemu-cp41/guest-kallsyms.txt`) contains no `module_alloc` entry. The route does **not** call
     `module_alloc` directly; the ordinary loader (`/sbin/insmod` → `sys_init_module`) supplies the supported
     allocation contract.
  2. **The module's text is the owned hook site, and the movie hook lands by rewriting the dispatcher entry from
     kernel context.** `movie_cc_trampoline` is placed in module text (observed C)
     `tramp=0x5f5582a4` run 6, `0x5f55839c` run 9, `0x5f558400` run 10, `0x5f55832c` run 11, `0x5f55849c` run 13;
     all inside `0x5f000000-0x60000000`). `init_module` runs in SVC and replaces the 12 stock dispatcher bytes at
     `0x63d8fec6` (`70b5 0546 0c46 44f5a4fa 2846`) with `MOVW r12,#lo; MOVT r12,#hi; BLX r12; NOP` pointing at the
     module trampoline; the QMP physical readback changes from `70b505460c4644f5a4fa2846` to
     `48f22d3cc5f6557ce04700bf` (run 11) and `48f29d4cc5f6557ce04700bf` (run 13) on every install that reached
     the verified readback.
     The arm-to-arm distance (`0x63d8fec6` to `0x5f558…` ≈ 68 MB) rules out a Thumb `BL`; the branch is absolute.
  3. **The trampoline executes on a real dispatch, reads `cc_out`, and then the stock continuation faults.** In
     run 13 the first dispatch entered the trampoline (`r0=60ba9efc`, `r1=60ba9d84`, `lr=63d8fed1`), the replayed
     callee `0x63ad4418` returned `r0=0x000000ff`, the counters recorded `hits=1 ctx=60ba9d84`, and the
     `cc_out = *(ctx+0x0c)` read produced `0xffff0000` (the early-boot record word). The very next stock call,
     `0x63d8fed4 bl 0x63ad2178`, faults: `Unhandled fault: page domain fault (0x01b) at 0x00000000`,
     `PC 0x63ad2178`, `LR 0x63d8fed9`, `r0=0`, CPU 3, SVC, `liro-kliro_81 (pid 232)`, guest time `3.427465 s`;
     the guest enters Sony's exception monitor. Run 11 (no trace build) reproduces the identical fault
     (`3.558178 s`, `PC 0x63ad2178`, `LR 0x63d8fed9`, `r0=0`). **This is a fault, not a working hook.** The
     install and the branch are verified; the continuation contract is not.
  4. **Two build-level constraints were found and bounded.** The 3.0.27 loader rejects `R_ARM_THM_MOVW_ABS_NC`
     (`unknown relocation: 47`, run 4, `insmod_rc=8`), so the module builds its `MOVW/MOVT` patch constants at load
     time from a supported `ABS32` trampoline relocation; `build_movie_cc_kmod.py` refuses a build that emits
     relocation 47/48. The first trampoline resumed with `ldr.w pc, [pc, #0]`; its `.word` was at
     `Align(PC,4)+2`, so the guest loaded `0xfed3f000` and took an Oops at the first dispatch (runs 9/10,
     `PC 0xfed3f000`). Unicorn 2.1.4 returned the unaligned word and did not catch this. The resume is now
     `MOVW/MOVT + BX` (run 11/13 still fault later, at `0x63ad2178`, so the fault is not the literal).
  5. **Offline verification is 34/34.** `test_mod_v2_unicorn.py` keeps the 21 photo + 6 movie cases and adds
     seven kernel-route cases (the shipped `.text` loaded at `0x5F400000` with its own `ABS32` relocations, the
     patch template, the constant, the SVC dispatch/resume, the hits/ctx/cc counters, and a static guard that the
     resume uses `BX` rather than an unaligned literal). The static guard is the regression for the run-10 fault.
- **Status:** **PARTIAL / NEGATIVE ON THE DISPATCH.** The kernel-space installation route is demonstrated end to
  end up to a real dispatch: module text in the module region, dispatcher bytes patched and read back, trampoline
  branch taken in SVC, `cc_out` read. The first dispatch then faults in the stock continuation at `0x63ad2178`
  (`r0=0`), so no working movie hook is claimed. Root cause of the `r0=0` continuation state is **UNKNOWN**.
  No camera, USB or physical SD card was used; nothing was written inside `emulators/qemu-a6400/data/`.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  - `qemu-system-arm` SHA-256 `3c9bff6e3e96e3c526b5c85398c40760e5ca17f6ff83d2efe669328fa2daa55b`
    (`~/sony-a6400-qemu-11.1.3/build`, the E9246/E9279 stable guest with `nfc-rfdet-idle`).
  - Guest recipe: the E0785 media driver (`artifacts/tests/qemu-cp29/filmpost_size_2c.py`), `norandmaps`,
    no SMOD v2 loader (`loader=None`), `still-capture`, `movie-codec-hle`, the stable `sd_kmod.img`
    (`8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2`).
  - Module carrier: pinned ZV-E10 `usbg_video.ko`, SHA-256
    `d385a051bf01b0e5ea37412623ae85cfe3cda76ab0d11e61d111994ca9fbf4fb` (E0403 convention); the module
    carries no carrier code (its own `.text`/`.data`/`.bss` and `.modinfo` are supplied by E9281 sources).
  - Guest kernel: `Linux 3.0.27_nl-rt106+ … #1 SMP PREEMPT RT`; boot log `modules : 0x5f000000 - 0x60000000 (16 MB)`.
- **Source / receipts:**
  - Sources (committed by this change): `tools/native_camera/movie_cc_hook.S`,
    `tools/native_camera/movie_cc_kmod.c`, `tools/native_camera/movie_cc_modinfo.S`,
    `tools/research/build_movie_cc_kmod.py`,
    `mods/film_sims/live_picker/test_mod_v2_unicorn.py` (`TestKernelRoute`).
  - Build receipts (git-ignored): `artifacts/tests/qemu-cp41/kmod*/manifest.json`; the reception run used
    `kmod-bx/final/movie_cc_hook.ko` (9,736 B, `98a8356d…`) and `kmod-bx-trace3/final/movie_cc_hook.ko`
    (12,588 B, `420265e3…`). The pre-fix modules are retained: `kmod/` (9,720 B, `10d15ce3…`),
    `kmod-trace/` (run-10 build), `kmod-diag-ldrbug/` (run-14 refusal build, 9,548 B, `39f67bea…` at
    `kmod-diag-ldrbug/manifest.json:16`). Run 14's `analysis.json:15` still names
    `kmod-diag/final/movie_cc_hook.ko` because that directory was later rebuilt for run 15
    (`kmod-diag/manifest.json:16` = `35894159…`): `kmod-diag/` now aliases run 15's build, and the run-14
    artifacts survive under `kmod-diag-ldrbug/`.
  - Guest receipts (git-ignored): `artifacts/tests/qemu-cp41/run{1..15}/analysis.json` where written and
    `run*/run1/serial.log`; `run1` is the invocation-path probe, `run10/run1/serial.log` is the only full
    trace-build serial (its `analysis.json` was not written), `run5` is a preliminary install (its module
    identity was not preserved in an `analysis.json`, so it is not used for a claim).
  - Offline receipt: `artifacts/tests/qemu-cp41/logs/live_picker_unicorn_34.log` (34 tests, OK);
    `logs/knowledge_map_check_remediation.log` and `logs/ci_check_remediation.log` for the post-remediation
    workspace gates (identical reruns of the original pair).
  - `artifacts/tests/qemu-cp41/guest-kallsyms.txt` at the `qemu-cp41` root (the `__ksymtab_*` export capture used
    for the module build, 4,047 lines; `run1/analysis.json:34` records that path) and
    `artifacts/tests/qemu-cp41/kallsyms-smoke.txt`.
- **Method / route design (each step cited):**
  1. **How user space reaches `module_alloc`.** `insmod /tmp_bt/movie_cc_hook.ko` (busybox; `/sbin/insmod`
     symlink observed in run 1) enters the kernel through `sys_init_module` (ARM syscall 128). The loader — not
     the mod — calls the executable allocator; `module_alloc` is present in kallsyms at `0x60111e38` and the
     module text lands in `0x5f000000-0x60000000` (run 1; module programs at `0x5f558…`). Direct calling of
     `module_alloc` is not used and would be unsupported: the allocator is **unexported** — not part of the
     module-visible export set under its own name (`MOD_LOADER_V2_DESIGN.md:523-525`) — while the loader path is
     the supported contract (E0403's carrier-module route; E0032's `im.elf l` load).
  2. **What is allocated and where the hook lands.** The module `.text` holds `movie_cc_trampoline` (Thumb).
     `init_module` rewrites the 12 bytes at `0x63d8fec6` (stock `70b505460c4644f5a4fa2846`, E9275/E9280) with
     `MOVW/MOVT r12 → trampoline`, `BLX r12`, `NOP`; the module trampoline replays `push {r4,r5,r6,lr}`,
     `mov r5,r0`, `mov r4,r1`, the original `bl 0x63ad4418` (replayed absolutely, as in E9280's user-space
     container), `mov r0,r5`, then resumes at `0x63d8fed3` (`BX`, Thumb bit) into `mov r1,r4; bl 0x63ad2178; …`.
     The resume address is not inferred from a fault LR: E9275
     (`docs/evidence/9275-bm35-multilook-movie-header-runtime-cc-out-and-derived-8257-movie-variant.md:36-38,58-59`)
     read the continuation halfword `2146` (`mov r1,r4`) directly from `av-cam.bin` at ORIL offset `0x7C9EC6`,
     i.e. `0x63D8FED2` — the same address as `0x63d8fed3` with the Thumb bit set. The look tables are carried but
     not applied (BM-3.2).
  3. **How the dispatcher is patched from kernel context.** `init_module` runs in SVC on the loader path, so it
     can write the LIRO linear-map page that the user-space loader cannot (E9280's section permission fault).
     It verifies the 12 stock bytes, the trampoline's module-region range and Thumb bit, and reconstructs the
     `MOVW/MOVT` constant; publication is `stop_machine(publish_patch)` (exported, GPL-only; design-document
     address `0x60173074`) with a data barrier between the second and third words, then data clean/invalidate and
     I-cache/branch-predictor maintenance **inlined in the module** (`movie_cc_kmod.c:72-85`, modeled on
     `v7_coherent_kern_range` at `0x60119de4` — kallsyms presence only; no `__ksymtab_*` entry in
     `guest-kallsyms.txt` — and the module does not call it). Readback is
     verified.
     `stop_machine` quiesces other CPUs but does not retire a task preempted inside the window (E0201); on this
     guest CPUs 1..3 are offline, and the SMP case remains **UNKNOWN**.
  4. **Fail-closed behaviour.** Any precheck mismatch refuses before a write (`-EINVAL`); the dispatcher-not-stock
     branch is **live-proven** (run 15 below); the trampoline-range and patch-constant prechecks
     (`movie_cc_kmod.c:170-186`) have source support only. Two `-EIO` paths are implemented but **UNTESTED** —
     neither was exercised live or offline: a `stop_machine` failure returns `-EIO` with **no** restoration
     (`movie_cc_kmod.c:188-192`), and a readback mismatch attempts `restore_stock` under `stop_machine` and
     returns `-EIO` (`movie_cc_kmod.c:194-197`). There is no fallback to the user-space loader or to a fixed
     address.
     **Verified control:** the refusal build (`kmod-diag`, expected first word `0x4605b571`) leaves the dispatcher
     stock; run 15 logs `FILMCC refuse: dispatcher is not stock` (twice), `init failed rc=-22`, `insmod_rc=22`,
     readback stock before/after/late (`70b505460c4644f5a4fa2846`), no module listed and no fault
     (uptime `5.89 17.49`).
  5. **Failure modes observed.** (a) The loader's relocation set: `unknown relocation: 47` (run 4) and
     `unknown relocation: 10` (run 8) are build/loader limits, not route failures; the shipped build passes the
     loader's relocation check. (b) The Thumb LDR-literal alignment fault (runs 9/10, `0xfed3f000`). (c) The
     stock-continuation fault at `0x63ad2178` (runs 6/7/11/13). (d) A diagnostic build that loaded the
     `movie_cc_trace_resume` function address instead of the `…_hook` variable (run 12, `PC 0xe92d4830`,
     receipted at `run12/run1/serial.log:3624`), fixed for run 13. The diagnostic runs are labelled and are not
     used for behaviour claims.
- **Observations (per-run table; guest time is the serial timestamp):**

  | run | mode / module | bytes / SHA-256 | `insmod` | dispatcher readback | outcome |
  |---|---|---|---|---|---|
  | 1 | probe | — | — | stock | `module_alloc 0x60111e38`, `v7_coherent_kern_range 0x60119de4`, `/sbin/insmod`, `kptr_restrict 0`, `liro` loaded, 4,047 `__ksymtab_` lines |
  | 2 | install, `kmod` | 9,548 `50a7db76…` | failed | stock | `/tmp_bt` read-only; push refused, no module |
  | 3 | install, `kmod` | 9,548 `50a7db76…` | rc 8 | stock | transfer wrote 0 B (`md5 d41d8cd9…`), invalid format |
  | 4 | install, `kmod` | 9,548 `50a7db76…` | rc 8 | stock | `unknown relocation: 47` (build limit) |
  | 6 | install, `kmod` | 9,232 `cd1f64fe…` | rc 0 | `48f2a52c…` | patched; fault `0x63ad2178` at `3.661944 s`, `r0=0` |
  | 7 | install, `kmod` | 9,720 `10d15ce3…` | rc 0 | `48f22d3c…` | patched; fault `0x63ad2178` at `3.733324 s` |
  | 8 | install, `kmod-trace` | 10,460 `10f82ae8…` | rc 8 | stock | `unknown relocation: 10` (build limit) |
  | 9 | install, `kmod-trace` | 10,640 `47266957…` | rc 0 | `48f29d3c…` | trampoline hit; `PC 0xfed3f000` at `3.595038 s` (literal alignment) |
  | 10 | install, `kmod-trace` | 11,468 (manifest `fa554dc7…`) | rc 0 | `48f29d3c…` | hit + ret (`r0=0xff`); `PC 0xfed3f000` at `3.530982 s`; `movie_cc_hook` listed at `0x5f558000` |
  | 11 | install, `kmod-bx` (fixed) | 9,736 `98a8356d…` | rc 0 | `48f22d3c…` | patched; fault `0x63ad2178` at `3.558178 s`, `r0=0` |
  | 12 | install, `kmod-bx-trace2` (diagnostic) | 12,588 `eb052006…` | rc 0 | `48f29d4c…` | hit/ret; diagnostic Oops `PC 0xe92d4830` (wrong hook symbol; `run12/run1/serial.log:3624`) |
  | 13 | install, `kmod-bx-trace3` (fixed trace) | 12,588 `420265e3…` | rc 0 | `48f29d4c…` | hit/ret/resume; `cc=0xffff0000`; fault `0x63ad2178` at `3.427465 s`, `r0=0` |
  | 14 | install, `kmod-diag-ldrbug` (pre-fix refusal) | 9,548 `39f67bea…` | rc 8 | stock | `unknown relocation: 47`; unusable as a refusal control (build limit) |
  | 15 | install, `kmod-diag` (current refusal) | 9,800 `35894159…` | rc 22 | stock before/after/late | `FILMCC refuse: dispatcher is not stock` ×2, `init failed rc=-22`, no module, no fault, guest uptime 5.89 |

- **Boundaries / unknowns:**
  - The continuation call at `0x63d8fed4` reaches `0x63ad2178` with `r0=0` in every run that reaches this
    continuation (6/7/11/13). Runs 9/10/12 also completed the install (`rc 0`) but faulted earlier (the
    `0xfed3f000` literal) or elsewhere (the run-12 diagnostic), so they do not bear on this observation. The
    trampoline has just executed `mov r0,r5` with `r5` = the entry `r0` (run 13: `r5=60ba9efc`), yet the fault
    shows `r0=0`. Any register-path explanation is **HYPOTHETICAL**: `r4`/`r5` are callee-saved across the
    replayed call and the fault is inside `0x63ad2178`, so the fault-time registers (`r5` does not read back as
    the entry `r0`, `ip=0xff`) prove nothing about the mapping the caller handed to it. The exact path is
    **UNKNOWN** and is the next boundary. This may mean the stock dispatcher has a second continuation entry or
    that the caller's frame/register contract is not reproduced; no claim is made.
  - `stop_machine` does not retire a preempted saved PC (E0201); with CPUs 1..3 offline this guest is single-core,
    but the SMP case and `rmmod` while a dispatch is live are **UNVERIFIED**; no `rmmod` was run.
  - The module is loaded after boot at `~3.5 s`; it is not a cold/early publication point, and no claim is made
    about a pre-start install.
  - No movie look is applied; BM-3.2 (per-look tuning) and BM-3.3 remain open. The user-space route's negative
    (E9280) is unchanged.
- **Next (reviewer-defined gate order):**
  1. **Gate now:** a clean, fault-free continuation through `0x63ad2178`, established with **paired stock and
     non-trace-hook register captures at the same early dispatch instant** (without gdbstub for the behaviour
     claim). The checkpoint's dispatch observation — install + real dispatch + observed `cc_out` (run 13) — is
     already reached; it is not the open gate.
  2. **Later gate:** movie-time pointers (`0x643AFB84`/`0x643AE994`, unlike the ~3.4 s dispatch's `cc=0xffff0000`)
     and only then a real movie encode with the look tables, confirming the `cc_out` record and image bytes; keep
     the fail-closed refusal control in the same receipt set.
  3. Keep the user-space loader route closed (E9280) and do not claim deployment safety.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
