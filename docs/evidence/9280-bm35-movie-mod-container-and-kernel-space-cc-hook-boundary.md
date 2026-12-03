# E9280 — BM-3.5 movie container: the movie payload branch, an ARM `MovieFilmSims.mod`, and the kernel-space CC-dispatcher boundary

- **ID:** E9280
- **Date:** 2026-11-30
- **Claim:**
  1. **The shared Live Picker source now has a movie payload branch.** `mods/film_sims/live_picker/film_sim_live_template.c`
     compiles the photo picker under `#ifndef LIVE_MOVIE` (bit-identical photo build) and a movie container under
     `#ifdef LIVE_MOVIE`: it includes the emitted `movie_payload_generated.h` (the E9275 contract),
     validates `MOVIE_N_LOOKS` (1..`MOVIE_LOOK_CAP`), embeds the EC/B8/name tables, arms an 8-byte state,
     and exposes `movie_life` and `movie_cc_hook`. The hook replays the 12-byte dispatcher prologue,
     calls the stock `bl` at +6 by **absolute** address (`0x63AD4418`, decoded from the recorded bytes),
     resumes at `0x63D8FED2`, and logs the first 8 dispatches with the context and `cc_out = *(r1+0x0c)`.
     It does **not** apply the look tables yet (BM-3.2 owns that write timing).
  2. **A build route exists and produces the container.** `build_movie_macos.sh` runs
     `bionz-cli pack --target a6400_8257 --mode movie`, decodes/validates the hook record, compiles
     with the repo's macOS llvm@22 route, and packs with `pack_mod_v2` (auto-on, `--bss 8`, one hook).
     The 2-look header (`classic-chrome`, `velvia`) is 7,380 B, SHA-256 `77ddd982…1283`.
     `MovieFilmSims.mod` is **9,336 B**, SHA-256 `ef469701…ced`; the payload-only control
     (no hook) is 9,296 B, SHA-256 `2b53e03b…64b`.
  3. **Offline verification passes.** `test_mod_v2_unicorn.py` is **27/27**: the 21 photo cases are
     unchanged, plus six movie cases (header/hook-record parse, lifecycle, absolute-forward dispatch
     with `cc_out`, bounded logging, inert-before-arming, and a byte-replay control showing the
     PC-relative copy lands somewhere other than the absolute callee).
  4. **The on-guest hook is blocked by an address-space boundary, and this is the decisive result.**
     The CC dispatcher at `0x63D8FEC6` is LIRO/av-cam **kernel** code (E0031: LIRO PA `0x035c6000`
     maps to VA `0x635c6000` through the kernel's `pa + 0x60000000` mapping). A TCG probe in this
     round's liveview boot records **232** dispatcher hits, every one with `cpsr & 0x1f = 0x13`
     (**SVC/supervisor**; observed `0x33`/`0x133`), dereferencing `cc_out` `0x643AFB84`/`0x643AE994`
     (116/116) — the E9256 two-buffer pointers. The ELF-mod loader runs in user space: with the hook build it faults in its
     own `ml_memcmp` on the supervisor-only page (page-table permission fault at `0x63D8FEC6`, mode
     USR, PC in the loader core) and the guest enters Sony's exception monitor. No byte is written:
     the stock prologue `70b505460c4644f5a4fa2846` is still in place at PA `0x03D8FEC6` afterwards.
     The **payload-only** container (same code, no hook) auto-ONs cleanly and logs `movie_on`.
- **Status:** **PARTIAL** (confirmation recorded: `ses_dd7635c4affeUvb5a1YPvXyQ4k`, verdict: pass;
  on-guest hook install bounded at the kernel-LIRO boundary). The movie payload
  branch, the ARM container and its offline verification are done. The on-guest CC hook is **not
  installable by the SMOD v2 user-space loader**; a kernel-space mechanism is required. No camera,
  USB or SD access; nothing written inside `emulators/qemu-a6400/data/`.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  - `qemu-system-arm` SHA-256 `3c9bff6e3e96e3c526b5c85398c40760e5ca17f6ff83d2efe669328fa2daa55b`
    (`~/sony-a6400-qemu-11.1.3/build`, the E9246 stable build with `nfc-rfdet-idle`).
  - Guest recipe: the E0785 media driver (`artifacts/tests/qemu-cp29/filmpost_size_2c.py`),
    `EXTRA=norandmaps`, `SUBMICRO_SYNTHETIC`, `REAR_CONTROLS`, `ULOGIO=artifacts/tests/ulogio-a6400-wbi.bin`.
    Loader `artifacts/tests/mlv2-fw200-build-1`.
  - Header: `bionz-cli pack --target a6400_8257 --mode movie` with
    `mods/film_sims/presets/classic-chrome.bzlook` and `velvia.bzlook`.
  - TCG observer `/tmp/a6400-tcg-plugins/libtcg_trace.dylib` SHA-256
    `2246eedb89423d1b49693b849bc3c3d7bf045566ef88fa64abe91badf2566122`, probe
    `cc:0x63d8fec6` with `deref=cc:r1+12:4`.
- **Source / receipts:**
  - `mods/film_sims/live_picker/film_sim_live_template.c` (movie branch),
    `film_sim_movie_trampoline.S` (absolute callee + resume), `build_movie_macos.sh`,
    `test_mod_v2_unicorn.py` (`TestMovieContainer`).
  - Build receipts (git-ignored): `artifacts/tests/qemu-cp40/build/{build.json,derived.json,pack.json,movie.sym}`
    and `artifacts/tests/qemu-cp40/build-payload/`.
  - Guest receipts: `artifacts/tests/qemu-cp40/run{1..4}/analysis.json`, `run*/run1/serial.log`,
    `run4/trace.jsonl` (101,044 B), and `artifacts/tests/qemu-cp40/logs/`.
  - Workspace suite logs: `artifacts/tests/qemu-cp40/logs/workspace-tests-final39.log` (system
    `/usr/bin/python3` 3.9: 3,322 tests, 6 failures / 78 errors / 215 skipped) and
    `workspace-tests-final.log` (`/tmp/qm4-venv` Python 3.15: 2,660 tests, 21 failures / 201
    errors / 266 skipped). The two Live Picker modules `test_look_lab_smod_v2` and
    `test_look_lab_live_smod_v2` **are among the 78 Python-3.9 errors**: both fail at import with
    `ImportError: Failed to import test module` raised by `tools/camera_debugger.py:91`
    (`transport_name: str | None` — the PEP 604 union is a `TypeError` on 3.9). "No
    film/live_picker/movie failure" therefore holds only for the **6 FAILs**, not for the errors.
    No pre-round full-suite baseline receipt exists in this checkout (the only earlier run on
    record is `ci_check`'s 104-test guardrail set), so "pre-existing/environment" is **not
    verified against a baseline**; what is verified is that no test of the changed code (the C/ARM
    template, trampoline or shell build script) runs and fails — those files are not discovered by
    `tests/` at all, and the changed suite was run directly (27/27).
- **Method:**
  1. Emit the 2-look movie header with the existing CLI (E9275 contract), decode `MOVIE_CC_HOOK_ORIG`
     at +6 to the absolute callee, and refuse anything that is not a Thumb-2 BL or whose resume is
     not dispatch + 12.
  2. Compile the `LIVE_MOVIE` branch + trampoline, pack the hook build and the payload-only control,
     and record size/SHA-256/symbol offsets.
  3. Run the Live Picker Unicorn suite (photo asset unchanged) and the workspace suite.
  4. Run four observer-free QEMU boots: hook build, loader-only control, payload-only control, and
     payload-only + TCG dispatcher probe. QMP physical reads sampled the dispatcher bytes and both
     `cc_out` records.
  5. Verification venues: the Unicorn 27/27 ran under system `/usr/bin/python3` **3.9** (the only
     interpreter here with `unicorn` 2.1.4 and `capstone`); `cargo test --workspace` ran under
     `~/.cargo/bin/cargo` **1.100.1** (a Rust toolchain, not Python); the four QEMU driver runs
     used `/tmp/qm4-venv` **Python 3.15** (the repo driver modules use 3.10+ syntax); the
     `knowledge_map` and `ci_check` runs also used `/tmp/qm4-venv` Python 3.15 (`tomllib`).
- **Observation:**
  - Offline: 27/27 (`OK`); `MovieFilmSims.mod` 9,336 B `ef469701…ced`; payload-only 9,296 B
    `2b53e03b…64b`; header 7,380 B `77ddd982…1283`; decoded callee `0x63AD4418`, resume `0x63D8FED2`.
    The photo skeleton still rebuilds byte-identically (`3cee83e2…`, 41,908 B) with the new
    `#ifndef LIVE_MOVIE` guard.
  - On-guest table:

    | run | build | loader / mod | dispatcher bytes PA `0x03D8FEC6` | movie log | fault |
    | --- | --- | --- | --- | --- | --- |
    | 1 | hook `ef469701…` | guard install; fault at the first menu root | stock `70b50546…2846` | none (shell lost) | **yes** — section permission fault at `0x63D8FEC6`, mode USR, PC in the loader core (`ml_memcmp` loop, r1=target, r5=12, r0=`0x70`); exception monitor, warm reboot (`banners=2`) |
    | 2 | none (loader only) | core_load, no mod | stock | — | no (`monitor=false`), uptime `10.86` |
    | 3 | payload-only `2b53e03b…` | auto_on/mod_on true | stock | `movie_on 00020003` | no, uptime `11.23` |
    | 4 | payload-only + probe | auto_on/mod_on true | stock | `movie_on 00020003` | no; **232** kernel dispatcher hits |
  - run 4 probe: every hit `cpsr & 0x1f = 0x13` (SVC; `0x33` ×203, `0x133` ×29),
    `r1=0x60b9bd84` (`ctx+0x0c = 0x60b9bd90`);
    `cc_out` `0x643AFB84`/`0x643AE994` alternate 116/116. Both QMP-read records are
    `0000ffff 02000000 00400500 01202000`, matching E9256.
- **Conclusion and its limits:**
  - The movie payload/container half of BM-3.5 is implemented and offline-verified; the emitted
    header is consumed by a real ARM build with the absolute-call constraint satisfied.
  - The on-guest movie CC proof **cannot** be produced with the SMOD v2 user-space loader: the
    dispatcher is supervisor-only LIRO code. The observed fault happens before any write (stock
    bytes intact), so it is an address-space boundary, not a container bug; the payload-only control
    isolates it.
  - The look tables are carried but not applied; that is BM-3.2 (write timing on the kernel-side
    record) and remains open.
  - The movie **recording** trigger was not needed: liveview already executes the CC dispatcher in
    the kernel. The mode-dial/recording input model (BM-7.4) stays a separate boundary.
- **Next experiment:**
  1. Choose a kernel-space installation route for the CC hook (a LIRO-side patch stage using the
     debugger's `/dev/mem` write under an explicit per-address go-ahead, or a module/notifier
     mechanism — explicitly, `MOD_LOADER_V2_DESIGN.md`'s `module_alloc` kernel-module route
     [`module_alloc` at `0x60111e38`, the owned executable module-text candidate documented with
     the Arrivederci placement constraints]) and re-scope BM-3.5 accordingly; the user-space
     container cannot own this address.
  2. If a kernel hook is authorized, reuse `movie_cc_hook`'s absolute-call/resume logic and the
     E9256 runtime `cc_out` resolution; only the installation path changes.
  3. Then canary the per-look CC tuning word (BM-3.2) and the live `Level`/`ConvSD` check (BM-3.3).

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
