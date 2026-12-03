# E9285 — M3 continuation gate: the `0x63ad2178` fault is the dispatcher's saved link word, and the hook now continues cleanly

- **ID:** E9285
- **Date:** 2026-12-01
- **Claim:**
  1. **The stock continuation contract at the dispatcher window is register-exact.** On a stock boot
     (no hook, no module) the TCG observer records the same early dispatch at four points:
     `0x63d8fec6` entry `r0=0x60b8befc r1=0x60b8bd84 sp=0x60b8ba90 lr=0x63d8f539`; the stock
     `bl 0x63ad4418` enters with `lr=0x63d8fed1`; `0x63d8fed0` sees the callee's return `r0=0xff`;
     `0x63d8fed2` sees `r0=0x60b8befc` (the stock `mov r0,r5`); and `0x63ad2178` is entered with
     `r0=0x60b8befc r1=0x60b8bd84 r4=0x60b8bd84 r5=0x60b8befc sp=0x60b8ba80 lr=0x63d8fed9`
     (`artifacts/tests/qemu-cp43/run1/summary.txt:8-12`, 98 hits per probe at `:2-6`). Every stock
     call therefore hands the second callee a non-NULL `r0`: the dispatcher's entry argument.
  2. **The E9281 fault was not a register-contract violation at the continuation; it was the
     dispatcher's saved link word.** The 12-byte patch replaced the stock `push {r4,r5,r6,lr}` and
     entered the trampoline through a patched `BLX`, which sets LR to the window address
     `0x63d8fed1`; the trampoline's own push saved *that* as the dispatcher frame's link word. The
     probe captures prove the value: at the trampoline entry the old build shows
     `lr=0x63d8fed1` (`run3/summary.txt:12`) while the stock dispatcher entry shows
     `lr=0x63d8f539` (`run1/summary.txt:8`). At the dispatcher tail
     (`0x63d8fefc pop.w {r4,r5,r6,lr}`) the pop thus restored `0x63d8fed1`, and the tail-called
     continuation returned to `0x63d8fed0` — the NOP that had replaced the stock `mov r0,r5`. The
     trace catches that arrival exactly: `0x63d8fed0` executes with `sp=0x60b8fa90` (the
     dispatcher's *entry* SP, i.e. the frame was popped), `r4=0x60b8fefc r5=0x60b8fd2c` (the
     callee-saved caller values restored by the pop), `r0=0` (the tail call's return value) and
     `lr=0x63ad3827` (`run3/summary.txt:17-21`), then `mov r1,r4` at `0x63d8fed2` and
     `bl 0x63ad2178` with `r0=0`. Compare the stock probe at the same PC, which runs with
     `sp=0x60b8ba80` (frame present) and `r0=0xff` (`run1/summary.txt:10`).
  3. **The faulting access is a NULL dereference at the callee's first instruction.** The Oops is
     `Unhandled fault: page domain fault (0x01b) at 0x00000000` with `PC 0x63ad2178`,
     `LR 0x63d8fed9`, `r0=0`, `r4=0x60a9befc`, `r5=0x60a9bd2c`, `sp=0x60a9ba90`, SVC/Thumb
     (`run2/run1/serial.log:3568,3573-3582`; the same Oops in `run3/run1/serial.log:3566,3571-3580`).
     The faulting instruction is `6803` = `ldr r3,[r0]` (`run2/run1/serial.log:3630`,
     `run3/run1/serial.log:3628`), the first instruction of `FUN_63ad2178` (E0505). The Oops is
     taken in the `liro-kliro_81` task context (pid 232); the shell survives and the module stays
     `Live` (`run3/run1/serial.log:3635`), and `run3/analysis.json:44` records `monitor: false` for
     these two runs, unlike E9281 run 13.
  4. **The fix keeps the stock prologue and redirects only the inner `bl`.** The patch is now an
     8-byte write at `0x63d8fecc`: `df f8 00 f0` (`ldr.w pc,[pc,#0]`, reading Align(PC,4) =
     `0x63d8fed0`) plus the trampoline address with its Thumb bit at `0x63d8fed0`. The stock
     `push {r4,r5,r6,lr}; mov r5,r0; mov r4,r1` at `0x63d8fec6..0x63d8fecb` is untouched, so its
     push saves the dispatcher's real entry LR; the trampoline runs with that frame already on the
     stack, replays `0x63ad4418`, restores `r0=r5`/`r1=r4` (the two halfwords the literal
     clobbered), and resumes at `0x63d8fed4` (Thumb `0x63d8fed5`) with no frame of its own. Fix
     sources: `tools/native_camera/movie_cc_hook.S`, `tools/native_camera/movie_cc_kmod.c`,
     `tools/research/build_movie_cc_kmod.py`, `mods/film_sims/live_picker/test_mod_v2_unicorn.py`.
  5. **The hooked dispatch now continues cleanly and repeatedly.** Observer-free runs (no gdbstub,
     no plugin): the fixed module installs (`insmod_rc=0`), the dispatcher readback is stock
     prologue + redirect (`70b505460c46dff800f0cd82`, literal `0x5f5582cd`), the module is
     `Live`, and the guest stays up for the whole window (`run4/analysis.json:29-32`). That
     readback is a 12-byte host read, so it cuts the 8-byte patch mid-literal (two of the four
     literal bytes); the in-kernel readback compares both patched words before the module returns
     0 (`movie_cc_kmod.c:181-185`). The trace build logs **five** consecutive hooked dispatches
     (`n=1..5`, with `trr/trs` hit counts `1..5`, `ctx=60badd84 cc=ffff0000`) at 3.75-3.89 s with no
     fault (`run5/analysis.json:39-53`), and its `trc` line reports the trampoline entry LR as
     `0x63d8f539` — the real dispatcher entry LR, not `0x63d8fed1` (`run5/analysis.json:39`).
  6. **The probe trace confirms the mechanism and the absence of the old path.** With the fixed
     build, 57 trampoline entries are followed by `0x63d8fed4` and `0x63ad2178` every time with
     `r0=0x60b93efc` (the dispatcher argument) and no fault; after the first trampoline hit, the
     two clobbered stock PCs (`0x63d8fed0`, `0x63d8fed2`) record **0** hits
     (`run7/summary.txt:2-12`, `run7/analysis.json:38-39`), and the trampoline entry shows
     `sp=0x60b93a80 lr=0x63d8f539` (`run7/summary.txt:10`).
  7. **The fail-closed refusal control still holds.** The diagnostic build (expected push halfword
     `0xb571`) refuses with `FILMCC refuse: dispatcher is not stock`, `init failed rc=-22`,
     `insmod_rc=22`, and the dispatcher bytes are stock before and after
     (`run6/analysis.json:29-30,38-39`); no fault (`run6/run1/serial.log`, 0 matches).
  8. **Offline verification is 36/36.** `test_mod_v2_unicorn.py` keeps the 21 photo + 6 movie cases
     and the kernel-route class is now nine cases: the redirect template, the literal, the
     stock-prologue check and the new `test_trampoline_keeps_the_dispatcher_link_word` regression
     (the resume stack is entry SP-16 with the entry LR in `[sp+12]`) join the prior five
     (`artifacts/tests/qemu-cp43/logs/live_picker_unicorn_36.log:41`).
- **Status:** **CONTINUATION CLEAN (offline).** The E9281 continuation fault is root-caused to the
  trampoline's saved link word (the patched `BLX` return, not the dispatcher entry LR), fixed by
  redirecting only the inner `bl` and leaving the stock prologue in place, and verified with paired
  stock/hooked register captures plus observer-free runs (5 logged dispatches; 57 probe-level
  dispatches; no fault; module `Live`; guest up). Residual boundaries: the publication race for a
  task preempted between the stock BL's return and the clobbered halfwords (below), SMP and `rmmod`
  untested, and the look tables are still not applied (BM-3.2/3.3 open). No camera, USB or physical
  SD card was used; nothing was written inside `emulators/qemu-a6400/data/`.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256
    `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`
    (`artifacts/tests/qemu-cp43/inputs.txt:1`).
  - `qemu-system-arm` SHA-256 `3c9bff6e3e96e3c526b5c85398c40760e5ca17f6ff83d2efe669328fa2daa55b`
    (the E9281/E9280 stable guest with `nfc-rfdet-idle`), unchanged; no rebuild (`inputs.txt:2`).
    The TCG observer is the same dylib `2246eedb…` (`inputs.txt:7`).
  - Guest recipe: the E0785 media driver (`artifacts/tests/qemu-cp29/filmpost_size_2c.py`),
    `norandmaps`, `loader=None`, `still-capture`, `movie-codec-hle`, the E9281 `sd_kmod.img`
    (`8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2`, `inputs.txt:3`), guest
    kernel `Linux 3.0.27_nl-rt106+ #1 SMP PREEMPT RT`.
  - Module builds (this round): `kmod-fix/final/movie_cc_hook.ko` `9,224 B` SHA-256
    `2097f10f68b0f4ba94663519c08a54a4e03c1ccf484eb40d6bfb52589592d7d9` (`inputs.txt:4`);
    trace `c1c93944…` `11,988 B` (`inputs.txt:5`); refusal `5a3c4aec…` `9,224 B`
    (`inputs.txt:6`); per-build manifests carry the same values (`kmod-fix/manifest.json:16-17`).
- **Source / receipts (git-ignored):** `artifacts/tests/qemu-cp43/`
  - `run1/` stock control, five probes at `0x63d8fec6`, `0x63ad4418`, `0x63d8fed0`, `0x63d8fed2`,
    `0x63ad2178`; `run1/trace.jsonl`, `run1/summary.txt`.
  - `run2/`, `run3/` old-build reproduction (kmod-bx `98a8356d…`, non-trace): fault serial
    (`run2/run1/serial.log`, `run3/run1/serial.log`), `analysis.json`, `summary.txt`
    (`run3` adds `tramp`/`fed4`/`fed8` probes).
  - `run4/` fixed non-trace, observer-free (`--no-probes`); `run5/` fixed trace build,
    observer-free; `run6/` fixed refusal build; `run7/` fixed non-trace with the five probe sites
    plus `tramp`.
  - `logs/live_picker_unicorn_36.log`; `logs/knowledge_map_check_final.log:1` (knowledge map OK);
    `logs/ci_check_final.log:19` (ci_check 6/6 PASS); `logs/` also holds the build outputs'
    manifests.
  - `diff.patch` (round commit diff), `summarize.py`, `gate_probe.py`.
- **Method:**
  1. Map-first: `python -m tools.research.knowledge_map query 0x63ad2178` / `E9281` (claim
     C7940), then read E9281 and E9280.
  2. Paired captures with the QEMU Plugin API v7 observer (`tcg_trace`): the same five PCs at the
     same early dispatch (first dispatches of the media boot) on (a) a stock boot with no hook and
     (b) the hooked boot. No gdbstub, no single-step.
  3. Root cause from the register deltas, then patch design: keep every stock instruction whose
     effect the continuation needs (the prologue push that saves the entry LR), redirect only the
     inner `BL`, and resume at the next stock `BL` with the two clobbered moves replayed by the
     trampoline.
  4. Rebuild three modules (normal, trace, refusal), rerun `TestKernelRoute` (+2 regression
     tests), then observer-free install, trace, refusal and probe boots.
- **Verification table (guest time from the serial log):**

  | run | build / observer | dispatcher readback | outcome |
  |---|---|---|---|
  | 1 | none, 5 probes | stock `70b505460c4644f5a4fa2846` | 98 dispatches, 98 second-callee calls all `r0=entry r0`, no fault (`run1/summary.txt:1-12`) |
  | 2 | old `kmod-bx`, 5 probes | `48f22d3cc5f6557ce04700bf` | Oops at `0x63ad2178` 3.261784 s, `r0=0` (`run2/run1/serial.log:3568-3582`) |
  | 3 | old `kmod-bx`, 7 probes | `48f22d3cc5f6557ce04700bf` | same Oops 3.337185 s; trampoline entry `lr=0x63d8fed1`; fault arrival `sp=entry SP, r0=0` (`run3/summary.txt:12,18-21`) |
  | 4 | fixed `2097f10f`, observer-free | `70b505460c46dff800f0cd82` | `insmod_rc=0`, module `Live`, no fault, uptime 5.72 (`run4/analysis.json:29-32`) |
  | 5 | fixed trace `c1c93944`, observer-free | `70b505460c46dff800f03d84` | five hooked dispatches `n=1..5`, no fault, uptime 8.26 (`run5/analysis.json:39-53`) |
  | 6 | fixed refusal `5a3c4aec`, observer-free | stock before/after | `rc=-22`, `insmod_rc=22`, no write, no fault (`run6/analysis.json:29-30,38-39`) |
  | 7 | fixed `2097f10f`, 6 probes | `70b505460c46dff800f0cd82` | 57 trampoline entries, 83 dispatcher/second-callee calls all `r0=0x60b93efc`, 0 post-install hits at the clobbered PCs, no fault (`run7/summary.txt:1-12,15-19`) |
- **Boundaries / unknowns:**
  - **Publication race (residual, not observed):** the redirect overwrites `0x63d8fed0..0x63d8fed3`
    with the literal. A task preempted between the stock `bl 0x63ad4418`'s return and
    `0x63d8fed0` would resume on that literal; `stop_machine` does not retire saved PCs (E0201).
    The pre-fix build's *deterministic* fault was not this race, and none of the 57 post-install
    dispatches in run 7 resumed there (`run7/summary.txt:9`), but the class is not claimed safe.
  - On this guest CPUs 1..3 are offline; the SMP case and `rmmod` while a dispatch is live are
    **unverified** (no `rmmod` run). The tail-called continuation function's identity is inferred
    from the observed pop/return trace, not disassembled.
  - The movie look tables are still not applied: BM-3.2 (per-look tuning) and BM-3.3 remain open;
    the observed `cc_out` at ~3.4 s is the early-boot word `0xffff0000`, not a movie-time record.
  - The pre-fix Oops killed the `liro-kliro_81` task (pid 232); runs 2/3 kept a responsive shell
    and recorded `monitor: false`, unlike E9281 run 13's exception monitor — the outcome depends
    on the task's fault handler path and is not claimed further.
- **Next:**
  1. BM-3.2/BM-3.3: apply the per-look tables in the trampoline and verify movie-time `cc_out`
     (`0x643AFB84`/`0x643AE994`) and the encode bytes.
  2. Close the publication-race boundary: either publish before the first dispatch (early module
     load) or prove no task can be parked in the two-halfword window (quiesce + task saved-PC
     audit), then test SMP/`rmmod`.
  3. Keep the refusal control and the 36-test Unicorn suite in the same receipt set.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
