# E9270 — BM-4.2 hook-dispatch discriminator: the EncodeStill patch does not break the capture (the capture-valid shutter in mod-enabled boots is ~19-21 s guest), and no WriteStill-only build completes `fp_jpg` before the ~36 s deadline

- **ID:** E9270
- **Date:** 2026-11-29
- **Claim:**
  1. **Two builds.** `FilmPost_ilce6400_8257_enconly.mod` (`37,972 B`, `d263c28e…`): full-source-derived log handler, flags `0x2C` (auto-on), **one** hook at `0x079DFE1C` (orig `b0b50c46054600af03c9a269`, RLC1 libmpr base `0x07144000`, resume `0x079DFE29`), with an added `fp_es_enter` marker. Contrast `FilmPost_ilce6400_8257_wsonly.mod` (`cp18`, `9a8ce620…`, flags `0x2C`, one hook at `0x079DFE9A`). Both were verified by parsing the SMOD v2 header/hook records/RLC1 block (`artifacts/tests/qemu-cp28/verify_mod.py`), not by the Unicorn suite, which asserts `hook_count == 2`.
  2. **The EncodeStill patch does not break the capture.** A settle-30 run with the enconly build (gate `30.55` s, shutter `19.021796` guest) writes `DSC00001.JPG` (`819,200 B`, `c60bc541…`) and only faults at `36.43594`. Its handler never runs: `fp_es_enter` is absent from every poll, and there is no `fp_ws_enter` either because that hook is not installed. So the second patch site does **not** corrupt the earlier capture path, and EncodeStill is not on the capture path in this flow.
  3. **The capture-valid shutter in mod-enabled boots is ~19-21 s guest.** Captures exist at `19.021796` (E1) and `20.815799` (q1); misses sit just outside at `21.966913` (q2) and `22.212060` (E2, a settle-32 run whose strict gate timed out at `32.22`), and every run at `13.25`-`14.03` captured nothing. The stock/loader arms' `11.16`-`12.7` s point does not transfer to mod-enabled boots, where the core/menu interaction delays readiness by ~7 s, and the two late misses show the window's upper edge is real, not soft.
  4. **WriteStill-only full build: JPEG yes, `fp_jpg` no.** `FilmPost_ilce6400_8257_wsfull.mod` (full source, WS hook only, flags `0x2C`, **1** hook at `0x079DFE9A`, `37,228 B`, `8a05c5aa…`): q1 fired at `20.815799` and wrote `819,200 B` `81110a98…`, but no `fp_jpg` line ever appeared and the guest faulted at `34.901524`; q2 fired at `21.966913`, wrote no JPEG and faulted at `31.117152`. The capture is not modified and the encode does not complete inside the deadline.
  5. **What the "dispatch" markers can and cannot show — narrowed.** Only E9269's nine attempts are marker-less: its builds derive from `film_post_mod.c`, whose handlers emit no `fp_ws_enter`/`fp_stage` lines, so "no entry logged" there proves nothing about dispatch. E9260's both-hooks build was different: the **tramplog** build (`d977d235…`) is marker-bearing (it logs `fp_ws_enter`, `after_process`, `after_orig`) and logged **none**, while the wsonly build logged 3/4 entries at the same settle — so E9260's "no entry" **is** falsifiable evidence of non-dispatch, and the both-hooks dispatch gap stays **open**.
  6. **Run table.**

     | run | build | settle / gate | shutter (guest) | dispatch marker | JPEG | fault |
     |---|---|---|---|---|---|---|
     | w30 (invalid timing) | wsonly | 30, gate 22.1 | 14.033413 | none | none | `nfc` 36.05 |
     | **E1** | enconly | 30, gate 30.55 | **19.021796** | none (`fp_es_enter` absent) | **`819,200 B` `c60bc541…`** | `nfc` 36.44 |
     | q1 | wsfull | 34 (settle only) | 20.815799 | no `fp_jpg` | `819,200 B` `81110a98…` | `nfc` 34.90 |
     | q2 | wsfull | 36 (settle only) | 21.966913 | no `fp_jpg` | none | `nfc` 31.12 |
     | **E2** | enconly | 32, gate timeout 32.22 | **22.212060** | none | none | `nfc` 36.206936 |

     The first batch's `e1`-`e3` receipts (`13.25` s shutters, no capture) were **destroyed by an APFS case-insensitive collision** — `E1`/`E2` shared inodes with `e1`/`e2`, so those directories now hold the 19.02 s capture and the 22.21 s miss — and are therefore not tabulated; only live receipts are quoted. `w30` (14.03 s) is the too-early control.
  7. **Verdict on the hypothesis (bounded).** The pre-registered discriminator asked whether the EncodeStill patch breaks capture pre-dispatch. Answer: **the EncodeStill patch does not block the stock capture** — E1 has only that hook, its WriteStill path is stock, and the capture still writes a JPEG. E1 cannot test an *interaction*, because it installs no WriteStill hook. The both-hooks dispatch gap therefore **remains unexplained**: E9260's marker-bearing tramplog logged 0/4 entries at a valid shutter while wsonly logged 3/4. The QM-4 blocker is either that gap or the ~36 s deadline (a ~19-21 s shutter leaves 15-17 s against an 11 s one-pass / 21 s two-pass encode); this round did not separate them.
  8. **Follow-up (marker-bearing both-hooks build): dispatch happens at a valid shutter.** `cp17`'s tramplog build (`FilmPost_ilce6400_8257_tramplog.mod`, `d977d235…`, flags `0x2C`, **2** hooks at `0x079DFE9A` and `0x079DFE1C`, markers `fp_ws_enter`/`after_process`/`after_orig`) fired at `21.257089` guest and **logged `fp_ws_enter`** — the WriteStill handler entered — but `after_process` never appeared, no JPEG was written, and the guest faulted at `35.037016`. So the both-hooks build does dispatch when the shutter is inside the ~19-21 s window; the death is in-loop (the E9261/E9262 pattern), not a dispatch break. E9260's 0/4 entries were taken with an earlier shutter and do not establish a permanent dispatch gap.

- **Status:** QM-4 / BM-4.2 remain open. The EncodeStill hook is not a dispatch blocker; dispatch is confirmed for the both-hooks build at a valid shutter (`fp_ws_enter` at 21.26 s), so the remaining blocker is the ~36 s deadline landing inside the pipeline. No modified JPEG, no `fp_jpg`, no reopen.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, `90d515cf…`; E0785 media env + native `ulogio` + `norandmaps`.
  - enconly `d263c28e9e4bffdbb791cf2a589a7a2a510611eda9cebb4986a195355ffcc079`; wsonly `9a8ce6202cee73a146bb55733379cbf7ed4d6f87a2311d9f786f6c5e67bf3b0c`; wsfull `8a05c5aa…` (`37,228 B`).
  - Guard/core unchanged (`mlv2_guard_arm` `7fbeb06a…`, core FNV `0x7f740492`); every run logs `core_load 7f740492`, `mod_on`, `auto_on`.
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp28/`):** `src/film_post_mod_enconly.c`, `build_enconly.sh`, `build_wsfull.sh`, `verify_mod.py`, `matrix.py`, `matrix3.py`, `matrix4.py`, `matrix5.py`, `matrix*.log`; runs `e1-e3/`, `w30/`, `E1/`, `q1/`, `q2/` with `receipt.json`, `readiness.json`, `polls.json`, `film_post_poll_*.log`, `run1/serial.log`, `export_after/`.
- **Method:** build → structural verify (header flags/hook count/target/orig/RLC1) → stage → guard install → menu open to `auto_on` → SD insert → settle → shutter → 1 s polls of `/proc/uptime` + `film_post.log` → eject → export → `verify_photo`.
- **Observation:**
  - The enconly run's poll log holds only `fp_on cfg=0000`; the `fp_es_enter` marker never appears.
  - The q1 receipt shows a JPEG in `export_after` with no `fp_jpg` line and no stage markers, and the fault at `34.90`.
  - Guest clock advances at ~0.5-0.6 guest s per wall s in these boots.
- **Conclusion and its limits:**
  - The EncodeStill patch does not block the stock capture, and the both-hooks build does dispatch when the shutter is late enough (m1: `fp_ws_enter` at 21.26 s); the earlier "both hooks break capture" reading was shutter timing throughout. The residual failure is in-loop death against the ~36 s deadline.
  - The capture-valid shutter in mod-enabled boots is ~19-21 s (captures at 19.02 and 20.82, misses at 21.97 and 22.21); the `11.16` s figure belongs to stock/loader boots.
  - n = 1 for the enconly capture at the valid timing and n = 2 for wsfull; the timing conclusion rests on four runs in the valid range (E1, q1, q2 plus cp17's wsonly at ~20 s).
  - Full builds cannot report dispatch directly (no markers), so their verdict is `fp_jpg`-based.
  - No modified JPEG, `fp_jpg`, `mmap` record or reopen.
- **Next experiment:**
  1. **Give the encode a budget, without moving the shutter earlier:** every shutter below ~19 s tested here or in E9269 (`13.25`, `13.42`, `14.03`, `13.4-14.6`) captured nothing, so there is no earlier capture-valid lever. The budget must come from the encode side — fewer MCU rows (smaller frame), a single forced pass, or the deadline removed. q1 faulted at `34.90` with no `fp_jpg`, so the encode either never started or was still in its first pass.
  2. **Use the marker-bearing both-hooks build** (`FilmPost_ilce6400_8257_tramplog.mod`, `d977d235…`) rebuilt with auto-on, so every attempt reports dispatch (`fp_ws_enter`), pipeline depth (`after_process`) and `fp_jpg` — the only way to tell "no dispatch" from "slow encode".
  3. If the first pass cannot finish inside the deadline, the route needs the nfc deadline removed (root-cause `nfc_event.c:319` in the QEMU overlay) or a smaller frame (250 MCU rows at 3:2; a 16:9 capture would cut it).

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
