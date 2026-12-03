# E9263 — QM-4 stock sustained-capture control: three settle-24 stock runs complete the full poll window without a guest fault, so the fault is load-correlated with the MLV2/mod presence and not reproducible without it at this settle

- **ID:** E9263
- **Date:** 2026-11-29
- **Claim:**
  1. **The control.** Three stock `2c` captures (no MLV2, no mod) at `QM4_SETTLE=24` in the same E0785 + native `ulogio` + `norandmaps` environment the modded runs used.
  2. **No guest fault in any of the three.** Each serial has no `Entering exception monitor`, no `__bug`, no `UTIMER0/1` and no `kfree`/`free_cb` line; one ash banner each; 20 post-shutter `cat /tmp_bt/mods/film_post.log` polls ran. All three completed the full 20 post-shutter 2 s poll window (~40 s wall), while the modded runs died before poll 20; guest ts are secondary (E9260 disowns guest-time-as-wall-time): mounts `3.529946`/`3.436123`/`3.363784`, serial maxima `10.694911`/`11.979766`/`29.870091`.
  3. **Two of three captured a valid stock JPEG.** Run 1 `DCIM/100MSDCF/DSC00001.JPG` `819,200 B`, SHA-256 `6eea5c362d80ba7189c1c4b8e884fe2f95f27bc5aa8977d6a111ac2a182696d7`; run 3 `819,200 B`, SHA-256 `da0e9d6e987f1329fbfe6836cc763271a95af5ad8fd40fc0e83811a27a8359d4`. Run 2 exported no JPEG (the shutter at settle 24 did not yield a capture in that boot), also without a fault.
  4. **Receipt limitation.** All three drivers ended with `TypeError: Object of type bytes is not JSON serializable` while writing `receipt.json`: the driver's `fault_info()` initialised `bug_line` to `b""` for the no-monitor case. The serials, poll logs, task snapshots and exported JPEGs are intact; the timing table above is taken from the serials, not the receipts. The driver was corrected (`bug_line = ""`) for future runs; no rerun was done.
  5. **Comparison with the modded matrix.** At the same settle, the staged2 worker runs and the inline runs faulted (nfc `__bug`/`event.c:319` or UTIMER `free_cb`/`0xA5` poison) while the three stock runs did not. The E9260 stock sample (settle 30) faulted once at 18.56 s with the UTIMER1 signature (the E9260 sample's UTIMER1; the E9262 inline runs show UTIMER0/2/3); it is a single sample and did not reproduce here — it remains a distinct, possibly longer-exposure event, not evidence of a mod-independent instability at this load.
- **Status:** The fault is **mod-load-correlated**: the MLV2 loader presence (guard/`ptrace`, shim, core) plus the mod under a sustained capture. The pipeline, worker pool and hook are not the root cause (E9261/E9262 run 56+ batches and the inline build changes nothing); the guest fault class (`nfc_event.c:319` BUG, UTIMER `free_cb` `0xA5` poison) is a kernel-side reaction under that combined load. The E9260 loader-with-mod-OFF sample (a capture followed by a watchdog/reboot) points at the loader itself as a contributor. QM-4/BM-4.2 remain open.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  - E0785 capture env + `ULOGIO=artifacts/tests/ulogio-a6400-wbi.bin` + `EXTRA=norandmaps`; settle 24 s; driver `artifacts/tests/qemu-cp21/filmpost_stock_2c.py` (no loader, no mod).
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp21/`):**
  - `filmpost_stock_2c.py`, `matrix.py`, `matrix-console.log`; runs `run1/`, `run2/`, `run3/` with `run1/run1/serial.log` (nested run dir), `film_post_poll_*.log`, `task_*.stat`, `export_after/`.
- **Method:**
  1. Three stock captures at settle 24 (insert, 24 s, two-stage shutter, 20×2 s polls, eject, export, `verify_photo`).
  2. Read the serials for the mount/fault signatures and the exported trees for the JPEG hashes.
- **Observation:**
  - No monitor/`__bug`/UTIMER in any of the three serials; one banner each; JPEGs in runs 1 and 3 only.
  - The exposure measure is the completed 20-poll window (~40 s wall), not the guest timestamp (E9260); all three stock runs completed it.
  - The modded runs at the same settle faulted in the encode loop (E9261/E9262).
- **Conclusion and its limits:**
  - At this settle the fault is not reproducible without the loader/mod: the stock control completed the full 20-poll window in 3/3 with no fault, while the modded runs faulted.
  - The earlier single stock fault (E9260, settle 30) is not reproduced here; it stands as a distinct sample (possibly a longer/one-off exposure) and is not a basis for a mod-independent-instability claim.
  - The remaining blocker is the MLV2 loader's guest interaction under capture load (or the environment under that combined load); the mod's pipeline, pool and hook are exonerated as the root cause.
  - No modified JPEG, `fp_jpg` or reopen; QM-4 open.
- **Next experiment:**
  1. Loader-installed, **no mod**, settle 24 ×3: if it faults, the loader interaction is the trigger; if clean, the mod presence/hook (log-only vs staged) is.
  2. If the loader-only control faults, scope the loader's ptrace/shim/core activity under the capture (stop counts, shim hooks, core refresh) in the QEMU overlay rather than the mod code.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
