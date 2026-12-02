# E9449 - ILCE-6700 M0 input cycle 2: opt-in `cp-osd-bound` (LOOKAHEAD) keeps the UI frame loop running; ENTER dismisses the NTSC dialog and LEFT opens `scr7036_0009` (drive mode), then the FBRM worker waits forever on a GPE command the model refuses (sprite type 2, zoom)

Date: 2026-12-02. Scope: one C change (one build), one ladder, seven runs (`nav7-r1` .. `nav13-r1`). The first is the navigation run; the other six are gate-only probes that locate its stop. LOOKAHEAD PROBE as in E9448. Follows E9448.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Change (default unchanged)

- `sony-a6700.c`: machine property **`cp-osd-bound=N`** (uint32, default 8 = the earlier [A] `A6700_CP_OSD_BOUND`, so default runs are unchanged).
  - `cp-osd-reply` serves each osdTrans row (`0x2001` reply, `0x2002` ack) at most N times. The reply content is unchanged: the same [A] CP handle `0x8001` every time.
  - LOOKAHEAD: the real CP's per-frame handle is [U].
- Binary `bins/g28-7b690ded`, SHA-256 `7b690dedc1816b7a9448e92cab2f2bb3476ddd552d2b9d02ee587afe77beff9a`. Options `g28-opts.txt` = `g27-opts.txt` + `cp-osd-bound=4096`. Ladder `ap-g28`. Focused tests 60 OK.

## 2. Navigation run `nav7-r1` [O]

- Settings: gates `e9448_nav3_gates.txt`, budget 150 s, scanout 1024 frames. Verdict `budget`. `osd replies 22`, `icdt replies 22`, refused 0.
- Screens (UART `open screen`): `... rep_shooting -> scr0132_0001`, then **`scr0132_0001 -> scr7036_0009`**.
- **ENTER at 40 s:**
  - the app gets `{0x1AC,1}`/`{0x1AC,0}` while the loop runs (71 iterations by then);
  - at 41.04 s the presented frame changes from the dialog (`58826f09e7fd`) to the shooting OSD (`dfbc44504338`): **the NTSC dialog is dismissed** by the firmware.
  - `dfbc...` and `0edd8a7d...` then alternate about every 2 s ("NO CARD" blinking [I]).
- **LEFT at 48 s:** `scr7036_0009` opens. Draw 228 at 49.35 s shows only its guide bar ("🗑 ? | MENU Abbr. | ● OK").
- The loop stops at iteration 120, and the later keys reach the app callback but are not consumed.

## 3. Locating the stop (probes `nav8`..`nav13`, budget 30 s each) [O]

- **`nav8-r1`** (libosal + `grm::Semaphore` gates): the main thread's last call is `osal_snd_sync_msg(0x014C0424, ...)` from libObj `0x1224fc`. This is an `ma::MAMessage` (Message.h) type-9 request to `grm_ma.ko`.
- **`grm_ma.ko` decode:**
  - The sync callback `FUN_001000d0` runs every request under `ma_g_mutex`. Type 9 is `ma_malloc_impl`, which uses mspace memalign.
  - `ma_dmm_open` (type 1) sends to DMM `0x0061003C` and loops on `osal_rcv_msg_tmo(0x014C0424, 30 s)` until it gets reply `0x8020`.
- **`nav9-r1`, `nav10-r1`** (kernel-module gates; `rel` = `.text` offset): the last type-9 dispatch is the main thread's own. It reaches `MA_LOCKED` (after `mutex_lock`), `ma_malloc_impl`, `ma_mspace_memalign_wrapper` (size `0x21C0`, align `0x40`) and the dispatcher epilogue. **Not an MA stall.**
- **`nav11-r1`** (memalign result): the allocation succeeds, `0xffffffc010a9e6c0`, right after LDEC jobs 33/34 at `0x10a9d8c0`/`0x10a9dfc0`. No LDEC job 35 starts [O-neg].
- **`nav12-r1`** (glibc 2.25 entry points, initrd `/lib`): the main thread waits in `pthread_cond_wait` on a stack condvar, from libObj `0x11c094` (`FUN_0021c05c`: completion object, flag `+8`, value `+0xc`).
- **`nav13-r1`** (completion wait/set `0x11c05c`/`0x11c010`):
  - The waiter is `FUN_0021acdc` (enqueue to the FBRM worker, then wait). Two earlier requests were completed by worker thread `0x7f72f7e8d0` (caller `0x11fd24`, generic task done); the third never is.
  - From `nav8-r1`'s OSAL receipts: that worker last sits in libgpe `0xded4`, `osal_rcv_msg_tmo(0x808261CD, 5 s)`, repeated. That is a GPE completion wait.
- **Cause, in `nav7-r1`'s `unimp.log`:** `a6700-gpe0: SPC command refused at word 54: sprite type not modelled, no completion`.
  - The command draws into `PE[0x20] = 0x10a9e6c0` (the new MA buffer, stride 80).
  - Word 54 is `0x00002010`, a type-2 sprite.

## 4. Findings

- With enough osdTrans replies the firmware's own UI consumes the AP hardware key path: **ENTER dismisses the NTSC notice, LEFT opens the drive-mode screen** [O, frames in section 2].
- The next boundary is a GPE gap, not input [O]: the gpe-draw-spc model has no type-2 sprite. libgpe's FBRM worker waits for a completion that a refused command never produces, and the main thread waits on that worker.
- The osdTrans `0x2001` reply bound was the earlier stop (E9448). Each frame needs one reply, so a real CP must answer it every frame [I].

## 5. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3        # g28
QBIN=~/qemu-a6700-build/bins/g28-7b690ded/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g28.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/nav7-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g28 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g28-opts.txt)" --gates artifacts/a6700-boot/gates/e9448_nav3_gates.txt --scanout --scanout-png --scanout-max-frames 1024 --budget 150 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
# nav8..nav13: same machine, --budget 30, no --scanout, gates e9449_nav8..nav13_gates.txt
```

Gate probes are observer-free (plugin only); the stop claim rests on the observer-free `nav7-r1`. Not repeated. Overlays deleted after use (receipts kept).
