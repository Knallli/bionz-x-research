# E9253 — CP-11: the packaged QEMU boot cannot start the app UI here because `/setting/ulogio.bin` is missing; the powered sub-micro variant changes nothing

- **ID:** E9253
- **Date:** 2026-11-29
- **Claim:** The EventManager hub still does not run in this checkout, and the reason is an **input gap, not emulator device work**: the a6400 updater does not carry `/setting/ulogio.bin`, its absence makes `osal_ulogio.ko` fail (`ulogiod init failed`), and the app framework never reaches the menu. Swapping the packaged sub-micro extract for the powered one (plus `EVSEL_LATE_US=500`, `CAMPIG_ENABLE_READBACK=1`, `SGC1_EVENT_A=1`) changes nothing: both variants show the same `[VPH]` milestones, the YUV layer still off, and **0** hits at the address-correct push probe (fixed base `0x055D4000 + 0x842598 = 0x05E16598`) with a live `hot` control (1739–1825 hits).
- **Status:** Negative, scoped to a named missing input. No camera, USB or SD access; nothing written inside `emulators/qemu-a6400/data/`. Emulator only.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, PA `0x035C6000`; kernel/initrd/setting from the same packaged input set (`manifest.json`).
  - `qemu-system-arm` SHA-256 `d581a30579409f1b6853ee5f18e08788dce2cacfa331a110b1f99678612ba71c` (11.1.3-dirty) via `run.sh`.
  - Both runs: `EXTRA=norandmaps`, `REAR_CONTROLS=1`, `PMIC_RESET=1`, `SERIAL=unix:…,server=on,wait=off`, `QEMU_EXTRA="-icount shift=0,sleep=on -qmp unix:… -plugin …"`; machine string `sony-a6400,submicro-synthetic=on|submicro-frames=<powered>,rear-controls=on,pmic-reset=on` printed in each `driver.log`.
  - Plugin `/tmp/a6400-tcg-plugins/libtcg_trace.dylib` SHA-256 `2246eedb89423d1b49693b849bc3c3d7bf045566ef88fa64abe91badf2566122`; probes `hot:0x635deb36`, `push:0x05e16598` (`deref=r1+4:4`), `flush1..3` at `0x638ffbfc`/`0x639004f4`/`0x638ff564`.
- **Source:**
  - Map: `knowledge_map query ulogio` returns the qemu-a6400 claims **C02** (`E0525:qemu`, "osal_ulogio.ko failed to load because /setting/ulogio.bin was missing. Supplying it unblocks Appframework") and **C21** (`E0665`, "QEMU reaches the a6400 shooting screen … plus ulogio.bin from the ZV-E10 package"); `menu checkpoint`, `EventManager push`, `CC: LutMode` have no address-level entries.
  - Docs read: `emulators/qemu-a6400/README.md` (controls; "Without `ulogio.bin`, `osal_ulogio` fails and the rear LCD stays black"; the E0665 input recipe), `MOD_DEVELOPMENT.md` (the guest runs Sony's menu once the mod-dev inputs are supplied), `docs/evidence/0665-qemu-boots-from-the-public-updater.md` (rows `pku` with `ulogio.bin` → module 1 `0x0118`; row `pkn` with `ULOGIO=` → `insmod osal_ulogio.ko … failed`, module 1 `0x0100`, ch51 never on, console black), `docs/evidence/0524-…-liro-waits.md`.
  - Receipts (git-ignored `artifacts/tests/qemu-cp11/`): `v-powered-1/summary.json` `a6f93f9f…213b`, `v-powered-1/serial.raw` `552d68cb…185a`, `v-packaged-1/summary.json` `eeb86e56…6ea8`, `proc/serial.raw` `715a14b3…74b1`; scripts `run_variant.py` `aa5df372…1dc6`, `proc_probe.py` `8476c1ff…1ef8`.
- **Method:**
  1. `run_variant.py` boots one variant with the push/hot/flush probes and the serial shell; it reads the libObj base (E9248 method), the process/thread list and `wchan`, then counts hits and `[VPH]` milestones after a 90 s hold. Variants: `powered` (SUBMICRO_FRAMES=powered + the E0665 options) and `packaged` (SUBMICRO_SYNTHETIC=1, the E9251 configuration).
  2. `proc_probe.py` repeats the powered boot for `/proc/*/comm` and two QMP `xp /1hx 0x04353570` reads (E0665's module-1 word).
- **Observation:**
  - **Powered:** `libobj_pid 140 base 055d4000`; `hots 1825`, `pushes 0`, `flush 0`; `vsync` milestones `120, 600, 600, 1800`; `ulogiod init failed` in the console; `YUV layer still off` at vsync 3600.
  - **Packaged:** `hots 1739`, `pushes 0`, `flush 0`; same `vsync` milestones; `ulogiod init failed`; `YUV layer still off`.
  - **App state (powered, pid 140 = `im.elf`):** 7 threads — main plus `uipc_proxy_0..3`, `InfraOnDmdLdr`, `mwf_monitor_inp`; `wchan`: `0` (main), `__k_4u_wait_cb` ×4, `osal_rcv_msg_tmo`, `hrtimer_nanosleep`. `Threads: 7`, `State: R`, `VmRSS 6,464 kB`. No `liro-kliro_*` or `ulogio` process appears in the early `/proc/*/comm` listing.
  - **Packaged anomaly:** the libObj-bearing pid in that boot was `138` and had disappeared by the next shell command (`ls: /proc/138/task: No such file or directory`) — either a short-lived instance or a probe race; not interpreted further.
- **Conclusion and its limits:**
  - The UI cannot start in this checkout because `/setting/ulogio.bin` is absent. The E0665 default path `firmware/extracted_zve10_v203_packman/firmware.tar_unpacked/0800_appli/setting/ulogio.bin` does not exist here; `firmware/` contains only `downloads`, `extracted_a6400`, `extracted_FirmwareData_ILCE6400V200` (the a6400 updater, which lacks the file), `extracted_zv1` (no `0800_appli/setting/ulogio.bin`) and `sfx_Update_ILCE6400V200`. Only `ulogio.elf`, `osal_ulogio.ko` and `libosal_ulogio.so` are present.
  - No emulator device work is named as the blocker by these receipts; the failing module is the OSAL logging service, and the documented working recipe (`E0665` row `pku`) differs from ours only by that input file.
  - The powered sub-micro extract and the E0665 options are not sufficient on their own; they are necessary-but-not-sufficient.
  - Because the hub never ran, the E9251 BM-2.2 recipe (menu keys, raw event ids, power-off, flush ordering) was not applied, and no event id or ordering is reported.
- **Next experiment:**
  - Obtain the ZV-E10 updater's `0800_appli/setting/ulogio.bin` (SHA-256 `5def1fa87d8d19e895f848572d995e377099e865ddcde37cb22d12f885eceb7e` per E0665), pass it as `ULOGIO=<path>` with `SUBMICRO_FRAMES=data/submicro-frames-powered.bin`, `SUBMICRO_FRAMES_SHA=7dfdd07a…c664c2`, `EVSEL_LATE_US=500`, `CAMPIG_ENABLE_READBACK=1`, `SGC1_EVENT_A=1`, and confirm module 1 (`xp /1hx 0x04353570`) reaches `0x0118` and `[VPH]` reports the YUV layer on. In that boot, immediately replay the E9251 slice: MENU keys, `push` hits with the raw `r1+4` id, the power-off sequence, and the flush-site ordering.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
