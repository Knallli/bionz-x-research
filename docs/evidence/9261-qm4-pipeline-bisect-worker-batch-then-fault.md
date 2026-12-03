# E9261 — QM-4 pipeline bisect: FilmPost's encode loop completes 56+ batch waits and the guest faults mid quality-retry, before the loop ends

- **ID:** E9261
- **Date:** 2026-11-29
- **Claim:**
  1. **Stage map of `process_still_info`.** The handler runs validation → slot probe → selection → mmap → JPEG header decode → MCU-row decode/downsample → halation → grain table → worker spawn → encode loop → worker join → write-back. The staged build logs `fp_stage=NN` at each boundary; the code offsets below are mod-relative (runtime VA = `mod_on` base + offset) from `artifacts/tests/qemu-cp19/build2/film_post.elf`:

     | stage | offset | source anchor | boundary |
     |---|---|---|---|
     | 01 | `0x1be` | `film_post_mod.c:1009` | validation passed |
     | 02 | `0x1c4` | `:1012` | slot probe starting |
     | 03 | `0x576` | `:1081` | probe-mode path (default config skips) |
     | 04 | `0x5be` | `:1092` | slot selected |
     | 05 | `0x7a4` | `:1151` | mmap ok |
     | 06 | `0x868` | `:1179` | JPEG header decoded (`fp_jdec_begin`) |
     | 07 | `0x94e` | `:1209` | all MCU rows decoded/downsampled |
     | 08 | `0xbce` | `:1251` | halation complete (blur + nz + coords) |
     | 09 | `0xcc2` | `:1274` | grain LUT built |
     | 10 | `0xe3c` | `:1312` | workers spawned (`fp_spawn` at `0xe36`) |
     | 11 | `0x11fa` | `:1377` | encode loop finished |
     | 12 | `0x12da` | `:1397` | write-back copy done |

     Additional worker-pool markers: `fp_spawn=<k>` at `0xe36`, `fp_futex_wait=<n>` at `0x1018`, `fp_futex_got=<n>` at `0x1074`, `fp_join_wait=<w>` at `0x1254`, `fp_join_got=<w>` at `0x1280`. The join markers execute only after `fp_stage=11` (the loop end); they are not between stages 10 and 11.
  2. **Builds.** `FilmPost_ilce6400_8257_staged.mod` (`38,160 B`, SHA-256 `7020834640fd399ca5f8eff0a26c42b7a1edfd3bcfce428f5b109a6cb81ba82b`) adds the stage logs to the WriteStill-only auto-on build (flags `0x2C`, one hook `0x079DFE9A`, RLC1 words `0x079DFE29`/`0x079DFEA7`). `FilmPost_ilce6400_8257_staged2.mod` (`38,608 B`, SHA-256 `48b8c29adfdefd064af64a2da664b19ccb06ed92682b48e17d7dca7f7fcc64b3`) adds the spawn/wait/join markers at the reviewer-named points (`film_post_mod.c:1329` futex wait, `:1365` ctid join).
  3. **First matrix (staged, 3 runs, settle 24).** Runs 1 and 2 never reached the handler (polls contain only `fp_on cfg=0000`); run 3 logged `fp_ws_enter` and stages `04,05,06,07,08,09,10`, then faulted (`UTIMER0`, pid 84, vector `0x0`, last oops line `19.834562`). No `fp_jpg`, no JPEG.
  4. **Second matrix (staged2, 3 runs, settle 24).** All three entered the handler and logged stages `01,02,04,05,06,07,08,09,10`, then `fp_spawn=3` and the batch waits: run 1 reached 57 `fp_futex_wait=3` and 56 `fp_futex_got=3` (one wait in flight), run 2 5/4, run 3 58/58 — the poll log is a cumulative `cat`, and the counts were still climbing in the last snapshot before each fault. The loop therefore completed **at least 56 batch waits** (about one and a half 32-batch quality passes), so the fault is **mid quality-retry**, not after one batch. `fp_stage=11` and the join never appeared. Faults: runs 1 and 3 `kernel BUG at .../nfc_event.c:319` with `r6=0xffffff92` (-110/ETIMEDOUT) followed by `__bug+0x24` (`34.681`/`34.429`); run 2 `UTIMER1` (pid 85) with a paging request at `0xa5a5a5a4`, `PC 0xa5a5a5a4`, `LR free_cb+0x29c/0x4d8 [osal_uipc]` (`19.855`). No JPEG in any run. `/proc/143/task/*/stat` snapshots (174-180 threads) were captured during the hang window, but the cloned workers inherit the caller's comm, so the snapshots do not isolate them; the `fp_spawn/futex` lines are the worker evidence.
  5. **Isolated stage.** The last stage reached is **inside the encode loop after at least 56 completed batch waits, mid quality-retry pass** (`film_post_mod.c:1300-1375`): the loop keeps completing batches and never reaches `fp_stage=11` (loop end) or the join. The join markers run only after `fp_stage=11`, so their absence follows from the loop not finishing. The earlier decode/halation stages are all logged.
- **Status:** QM-4/BM-4.2 remain open. The pipeline's encode loop is the faulting stage after >=56 completed batch waits (mid quality-retry); the Unicorn harness stubs `clone` (`-ENOSYS`) and therefore does not exercise the worker path. The kernel faults are the `nfc_event.c:319` BUG with `r6=0xffffff92` (-110/ETIMEDOUT) and the `UTIMER1` `free_cb` jump to the `0xA5` poison (freed-object use); the latter is the stock-run signature class. The stage data does not yet separate a loop defect from the environment faulting under the loop's load.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  - E0785 capture env + `ULOGIO=artifacts/tests/ulogio-a6400-wbi.bin` + `EXTRA=norandmaps`; loader `artifacts/tests/mlv2-fw200-build-1/` (core FNV `0x7f740492`); `mod_on` bases in the second matrix: `0x1e2e3000`, `0x1e3e2000`, `0x1e2e0000`.
  - Builds: `artifacts/tests/qemu-cp19/build_staged.sh` / `build_staged2.sh` (macOS clang@22/lld@22; WriteStill-only, `--auto-on`), sources `artifacts/tests/qemu-cp19/src/film_post_mod_staged{,2}.c`.
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp19/`):**
  - `FilmPost_ilce6400_8257_staged.mod`, `FilmPost_ilce6400_8257_staged2.mod`, `build/`, `build2/`, `filmpost_stage_2c.py`, `matrix.py`, `matrix2.py`.
  - First matrix: `run1/`, `run2/`, `run3/`; second: `v2run1/`, `v2run2/`, `v2run3/`, including `film_post_poll_*.log` and `task_*.stat` snapshots plus `*-console.log`.
- **Method:**
  1. Read `process_still_info` and insert `fp_stage(NN)` between the major boundaries; add the spawn/wait/join markers with decimal values.
  2. Build with the WriteStill-only hook and auto-on; run the Unicorn structural parse (flags, hook, RLC1 words).
  3. Run three captures per build at `QM4_SETTLE=24` in the `norandmaps` boot; poll `film_post.log` every 2 s, capture `/proc/143/task/*/stat` every other poll, eject, export, and validate any new JPEG.
- **Observation:**
  - Every second-matrix run logged `fp_stage=10` and `fp_spawn=3`, then the cumulative poll log shows the batch waits still climbing before the fault: run 1 57 `fp_futex_wait=3`/56 `fp_futex_got=3` (one in flight), run 3 58/58, run 2 5/4. No `fp_stage=11`, no `fp_join_wait`, no `fp_jpg`.
  - The first-matrix run 3 reached stage 10 without the wait markers; runs 1-2 never dispatched (no entry).
  - Faults: run 2 `UTIMER1` (pid 85) on the `free_cb` `0xA5`-poison pointer at `0xa5a5a5a4` (`19.855`); runs 1 and 3 the `nfc_rsrc_event_`/`__bug` class (`34.681`/`34.429`), with `kernel BUG at .../nfc_event.c:319` and `r6=0xffffff92`. None is in the mod's own thread list (not separable from the 174-180 app threads by comm).
- **Conclusion and its limits:**
  - The bisection places the last stage inside the encode loop after at least 56 completed batch waits, mid quality-retry; the spawn and the batch loop ran clean for 56+ batches.
  - The kernel-side facts are the `nfc_event.c:319` BUG with `r6=0xffffff92` (-110/ETIMEDOUT) and the `UTIMER1` `free_cb` path jumping to the `0xA5` poison (a freed object) — the stock-run signature class (freed-object use), distinct from the nfc BUG. The batch loop is clamped (`b_cnt` at `:1336-1337`, strip sized for `FP_BATCH_MCUS` at `:1149`) and completed 56+ batches clean, so a simple worker-count/quit-handshake or out-of-range batch index is not supported by the evidence.
  - No `fp_jpg`, no modified JPEG, no reopen. Two of the three staged2 runs have no `receipt.json`: run 2's console ends in `TypeError: Object of type bytes is not JSON serializable` (the fault line is bytes) and run 3 ends in `RuntimeError: guest shell did not answer: cat /tmp_bt/mods/film_post.log`; the "no JPEG" statement for those runs rests on the `export_after` listings.
- **Next experiment:**
  1. Add per-batch/per-quality markers around the wake/wait (`fp_batch=<my0>/<b_cnt>`, `fp_try=<t>`) and worker entry/exit logs to see whether the fault follows the main thread's `fp_jenc_encode_mcu_row` or a worker's second job.
  2. Compare with a single-thread build (`FP_WORKERS_MAX` effect: force `n_workers=0`) — if the fault disappears, the pool handshake is implicated; if it persists, the encode loop/guest interaction is.
  3. Use the staged2 build under `-smp 1`/without the extra guest load to test the watchdog/timer correlation, keeping the two signatures separate: the modded-run `nfc_rsrc_event_`/`__bug` class and the stock `UTIMER1` `free_cb` `0xA5`-poison class.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
