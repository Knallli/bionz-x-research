# E9249 — CP-7: the 8.2.5.7 stills boot never enters the CC dispatcher, so `cc_out_pa` stays unidentified

- **ID:** E9249
- **Date:** 2026-11-29
- **Claim:** In the packaged 8.2.5.7 `-M sony-a6400` boot, the CC dispatcher at av-cam VA `0x63D8FEC6` is **never entered** — a TCG probe on that entry records `0` hits across the whole boot, a MENU/RIGHT/LEFT/MENU key sequence and a 60 s hold, while a liveness probe on `0x635DEB36` in the same run records 4,963 hits. The `cc_out` pointer therefore cannot be captured in this boot, so `cc_out_pa` stays at its `0` default in `a6400_8257.toml` (the key is not set).
- **Status:** **negative for this boot** (emulator only). No camera, USB or SD access; nothing written inside `emulators/qemu-a6400/data/`.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, PA `0x035C6000` (VA base `0x635C6000`, fixed — unlike `libObj`, see E9248).
  - Machine string: `sony-a6400,submicro-synthetic=on,rear-controls=on,pmic-reset=on`; `SUBMICRO_SYNTHETIC=1`, `REAR_CONTROLS=1`, `PMIC_RESET=1`, `ULOGIO=` (no `ulogio.bin` in the packaged input set), `TIMEOUT=0`, `SERIAL=file:…/serial.txt`, `QEMU_EXTRA="-icount shift=0,sleep=on -qmp unix:… -plugin …"`.
  - TCG observer `/tmp/a6400-tcg-plugins/libtcg_trace.dylib` SHA-256 `2246eedb89423d1b49693b849bc3c3d7bf045566ef88fa64abe91badf2566122`, built on macOS from `emulators/qemu-a6400/tools/tcg_trace.c` `3798d074…` (E9247 records the build command); `qemu-system-arm` `d581a305…`.
- **Source:**
  - [cc_probe.py](../../artifacts/tests/qemu-cp8/cc_probe.py) SHA-256 `0adcdbb0acf85643f40217724a0433f0b8d919fcfdc4f82c50208f3b2a51305e`: boots `run.sh`, waits for the CP-5 standby marker, sends four rear-panel keys and then quits. Probes: `probe=cc:0x63d8fec6` with `deref=cc:r1+12:4` (the plan in BM-2.2 / E9246: `cc_out = *(r1 + 0xc)` after the handlers pass `r1 = ctx + 0x58`) and `probe=hot:0x635deb36`; `max_events=20000`.
  - Receipts (git-ignored `artifacts/tests/qemu-cp8/cc/`): `run1/trace.jsonl` `1,929,500 B` SHA-256 `8bcb4d5e…cd3d`, `summary.json` SHA-256 `79fc6db7…3772` (regenerated from the preserved trace with [summarize_cc.py](../../artifacts/tests/qemu-cp8/summarize_cc.py) SHA-256 `b23a6a77…f25f`, not re-booted), `driver.log` (argv + QEMU_EXTRA + machine line) SHA-256 `e1fd6830…5a83`, `qmp_transcript.txt` SHA-256 `5f855ed5…f1cd`.
- **Method:**
  1. Boot with the probe set above; wait for `[VPH] YUV layer still off at vsync 3600`.
  2. Send `m`, `right`, `left`, `m` (rear controls) with 12 s between them, logging the CC hit count after each.
  3. Hold 60 s, then quit; summarize the JSONL by probe id.
- **Observation:**
  - Standby marker at 138.5 s (transcript), with the first key sent immediately after it; after each key step the CC hit count was `0`; final `summary.json` = `{"cc_hits": 0, "trace_bytes": 1929500}` (the trace is `1,929,500 B` and holds 4,963 `hot` probe rows).
  - The liveness probe `hot` fired 4,963 times in the same trace, so the instrument and the boot were live.
  - No `ulogio.bin` exists in the packaged input set, so the `[ulogio] ulogiod init failed` line in the console is expected and the `CC:` diagnostics cannot be read either way; the probe result does not depend on logging.
- **Conclusion:** the CC job (dispatcher `0x63D8FEC6` → handler `0x63AD0FC8`) does not run in the stills-standby boot, with or without the four key events. `cc_out` has no captured pointer, so no PA can be derived; writing a guess into `cc_out_pa` would violate the fail-closed profile rule, and the field stays `0`.
- **Next experiment:** drive a boot that actually runs CC — Live View (`LIVEVIEW_SOURCE=…`) or a still capture (`STILL_CAPTURE=1`), which E0505/E0612 associate with CC activity — and repeat the same probe; the deref of `r1+0xc` should then print the `cc_out` VA, whose PA follows the av-cam delta (`VA - 0x60000000`), to be checked for a nonzero 1 KiB window, a plausible `+0x69` ConvSD byte and stability across two quits before it is written into `a6400_8257.toml`.
- **Dependent implementation/scenarios:** `BM-3.3`/`BM-3.4` (`Level`, `ConvSD`, `cc_out`), the `a6400_8257.toml` `cc_out_pa` (still unset, default `0`), and BM-1.1's third target.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
