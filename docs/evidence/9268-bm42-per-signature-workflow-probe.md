# E9268 — BM-4.2 per-signature workflow probe: the `nfc_rsrc_event_` BUG is time-locked at ~36 s after boot and does not need the shutter or the eject, so the QM-4 capture and eject paths are exonerated

- **ID:** E9268
- **Date:** 2026-11-29
- **Claim:**
  1. **The probe.** Four arms × three settle-24 captures with the E9265 guard-only configuration (shipped guard installed, `core.bin` absent, no mod, no MENU press), E0785 media env + native `ulogio` + `norandmaps`: **A** baseline (shutter + 20 polls + eject), **B** shutter skipped (eject at the window end), **C** eject skipped (25 polls ≈ 50 s, shutter), **D** both skipped (no shutter, 25 polls, no eject). Driver `artifacts/tests/qemu-cp26/filmpost_probe_2c.py` with `QM4_SKIP_SHUTTER`/`QM4_SKIP_EJECT`/`QM4_POLLS`.
  2. **Results.** A: `nfc_rsrc_event_` at `36.138128` after a `819,200 B` JPEG (`b151fafe…`), then two clean runs (JPEGs `0d551796…`, `298e1fb2…`). B: three clean runs, no JPEGs. C: `nfc_rsrc_event_` in **all three** (`36.407317`, `36.142588`, `36.169295`; JPEGs `5505dbdd…`, `d00b6a7a…`; c2 also rebooted under the watchdog with 2 ash banners). D: `nfc_rsrc_event_` in one run (`36.162681`), two clean, no JPEGs (no shutter). One banner otherwise; no other fault class appeared.
  3. **2 × 2 class × arm (faults / runs):**

     | class | A shutter + eject | B no shutter | C no eject (50 s) | D neither |
     |---|---|---|---|---|
     | `UTIMER*` | 0/3 | 0/3 | 0/3 | 0/3 |
     | `nfc_rsrc_event_` | 1/3 | 0/3 | 3/3 | 1/3 |

     The `UTIMER*` class did not occur at all in these twelve runs, so this probe does not test the "UTIMER tracks the capture write" half: it has no sample to attribute. The `nfc` class does the opposite of the E9267 prediction — it **persists with the eject removed** (C 3/3) and **with both workflow steps removed** (D 1/3).
     The negative arms are not equally exposed: A and B run 20 polls (≈40 s wall, which lands near the 36 s guest deadline), while C and D run 25 polls (≈50 s) and so watch past it. The A2/A3/B1-B3 serials stop at ≈30-32 s guest, so their "clean" verdict is near-deadline and weak; the interpretation below therefore rests on C and D, which had the time to fault and did so (C 3/3, D 1/3).
  4. **The nfc fault is one deterministic site.** All five samples report `kernel BUG at …/Nfc-RsrcCommon_132H/driver/nfc_event.c:319!`, `Unable to handle kernel NULL pointer dereference at virtual address 00000000`, `PC is at __bug+0x24/0x30` (`pc = 0x60111104`), `LR is at __migrate_enable+0x108/0x144` (`lr = 0x6012bfe8`), `psr 60000013`, and the same `sp/ip/fp` frame offsets. `nfc_event.c:319` is also the signature of E9264 arm C3.
  5. **It is time-locked, not workflow-locked.** The five faults land at `36.138128`, `36.142588`, `36.162681`, `36.169295`, `36.407317` — a 0.27 s band — although the arms differ in shutter, in window length (40 s vs 50 s) and in eject. Clean runs print nothing at all around the 36 s mark, so nothing periodic is logged before the BUG. The fault is therefore ≈36 s **after boot** (≈32 s after the guard install at ~4 s); those two anchors are collinear in every run, so this probe cannot separate a boot-locked timer from an install-anchored timeout.
  6. **Fix surface.** Not the capture/write path (D faults with no shutter), not the unmount/eject path (C faults with no eject). The invariants across the five faulting runs are the MLV2 guard install (freeze/resume of 172-173 `im.elf` threads at ~4 s) and the guest's own NFC driver check at ~36 s; E9266's zero-write arm F faulted the same class at `36.49` with no cave and no hook jump, so neither the persistent writes nor the shim are required. The fix therefore lives in the **MLV2 guard install/transient × the guest driver's ~36 s check**, i.e. the MLV2/QEMU side, not in the QM-4 workflow. A deadline route exists in principle, but its workload is larger than this record first stated: the mod encodes `FP_BATCH_MCUS=8` MCU rows per batch (`film_post_mod.c:875`, batch loop at `:1300`) and a 6000x4000 4:2:0 image has 250 MCU rows, i.e. **32 batches per quality pass**, with the three-try quality ladder (`q_tries = {92, 78, 65}`, `:1291-1294`) taking up to **3 passes**; E9261's ≥56 batch waits (≈1.75 passes) at ~3 batches/s put one pass at ≈11 s, two at ≈21 s and three at ≈32 s. With the shutter at ~12 s guest, the route closes only if one or two passes suffice.
- **Status:** QM-4 / BM-4.2 remain open. The workflow steps are exonerated for the `nfc` class; the `UTIMER*` class is untested by this probe (0/12). No modified JPEG, `fp_jpg`, `mmap` record or reopen exists.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  - E0785 capture env + `ULOGIO=artifacts/tests/ulogio-a6400-wbi.bin` + `EXTRA=norandmaps`; `QM4_SETTLE=24`; polls 20 (A/B) or 25 (C/D); shutter `hold_shutter(1.5, 1.5)` unless skipped.
  - Guard `artifacts/tests/mlv2-fw200-build-1/mlv2_guard_arm` (`7fbeb06a…`) + `mlv2.req` (`285a2df4…`), installed as in E9265 (`INSTALLED`, `FREEZE threads=172|173`, `RESUME` matching).
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp26/`):**
  - `filmpost_probe_2c.py`, `make_driver.py`, `matrix.py`, `matrix.log`, `analyze.py`, `matrix.json`; runs `a1-a3/ b1-b3/ c1-c3/ d1-d3/` with `receipt.json`, `guard_check.log`, `guard_install.log`, `guard_check_after.log`, `run1/serial.log`, `film_post_poll_*.log`, `task_*.stat`, `export_after/`.
- **Method:**
  1. Install the shipped guard (check → install → check) exactly as E9265.
  2. Arm-specific capture: settle 24 s, optional shutter, poll loop of 20 or 25 × 2 s, optional eject, export, `verify_photo`, `fault_info`.
  3. Classify by faulting program from the serial and cross-check the receipt's `fault`/`watchdog`/`ash_banners` fields.
- **Observation:**
  - Guard receipts are uniform: `FREEZE threads=173` (172 in one run) / `RESUME` matching / `MLV2_RESULT=0 changed=1`; post-check `hooks=v2 shim=shim`.
  - `nfc` faults: `nfc_event.c:319`, PC `0x60111104`, LR `0x6012bfe8`, psr `60000013`; c2 additionally reboots (watchdog, `ash_banners: 2`).
  - Poll counts: A/B 20/20; C 23/25, 23/25, 25/25; D 25/25. After a fault the console returns monitor text, so a full count is not evidence of a healthy shell.
- **Conclusion and its limits:**
  - The E9267 reading that `nfc` tracks the window end/eject is refuted: with the eject removed it fires 3/3, and it also fires with no shutter (D 1/3).
  - The fault is a fixed ~36 s guest-time check in the NFC driver; the workflow only appears to matter when the window ends near that time (20 polls ≈ 40 s wall ≈ the same guest moment).
  - Sample sizes are three per arm; B 0/3 vs C 3/3 is p = 0.10 and (A+B) 1/6 vs (C+D) 4/6 is p = 0.24, so no arm difference is significant. The time-lock, not the arm split, is the robust observation.
  - The 20-poll arms (A, B) stop ≈40 s wall ≈ the deadline, so a clean A2/A3/B1-B3 is only "clean until near the deadline"; the arms that could have faulted and were watched past it are C and D.
  - The `UTIMER*` class did not appear; this probe cannot say whether it tracks the shutter.
  - The boot-vs-install anchor is unresolved (collinear here).
  - No modified JPEG, `fp_jpg`, `mmap` record or reopen.
- **Next experiment:**
  1. **Stock at the same window:** no guard at all, 25 polls (≈50 s), n ≥ 6. If the `nfc_event.c:319` BUG also appears at ~36 s, this is a guest/emulator defect and QM-4 must capture before it; if stock stays clean at n = 6, the guard install is the trigger.
  2. **Anchor discriminator:** install the guard at ~20 s boot instead of ~4 s and capture; if the BUG moves to ≈ install + 32 s the clock is install-anchored, if it stays at ≈36 s it is boot-anchored.
  3. **QM-4 deadline route (workload corrected):** with the guard installed, drive the shutter so that the capture plus **32 batches per pass** finish before ~36 s guest. At ~3 batches/s that is ≈11 s for one pass and ≈21 s for two, so with a ~12 s shutter only a single- or two-pass encode fits; three passes (~32 s) cannot. The supporting fact is only that a *stock* capture in a guard-only arm fired its shutter at guest `11.78` and wrote its JPEG before the `36.14` fault — that is a shutter timestamp and a stock capture, not a measurement of the mod's encode duration. The mod-side lever is therefore the pass count (single-pass diagnostic) or a smaller frame, not a shorter settle alone.
  4. **Re-exercise `UTIMER*`:** raise its rate before drawing conclusions about the capture-write link (the class had 0/12 here against ~1/3 in earlier arms).

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
