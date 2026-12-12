# E0902: ILCE-7RM4A 1.13 USB-chunk route — physical volatile install succeeds (Mods tab live)

- **Date:** 2026-12-11
- **Status:** [D] physical hardware. **First working MLV2 volatile install on an ILCE-7RM4A.**
  USB-chunk route (no SD card), RAM-only. After `--run --target a7rm4a_usb`, the camera comes back
  responsive with the **Mods tab present** in the menu. Camera binaries (`libJit.so`, `MLV2.TAR`) stay
  out of the repo (E0829).
- **Builds on:** [E0901](0901-ilce-7rm4a-113-usb-chunk-route-replaces-card-route.md) (the USB-chunk
  route, previously offline-tested only), [E0900](0900-ilce-7rm4a-113-physical-run-probe-ok-card-read-eio.md)
  (physical primitives proven; card read EIO), [E0811] (7M3 USB route proven on hardware),
  [E0895] (ILCE-6400 power-switch "off" is suspend-to-RAM with DDR self-refresh).

Tags: [D] dynamic, physical camera (ILCE-7RM4A, FW 1.13). Single body, operator Dominik Strebel.

## 1. Result

On the successful run the on-camera launcher reached the hook install with the archive reassembled and
verified in RAM:

```
A7M3_RAM_LAUNCH_START pid=1102 kit=/tmp_bt/kit
A7M3_RAM_PRE preload=absent setting_manifest=dd06587726ca41cb...
A7M3_RAM_READY im_pid=162
A7M3_RAM_USB_WAIT
A7M3_RAM_MEMFREE free=1968 buffers=1620 cached=52752 avail=56340
A7M3_RAM_BUSYBOX [ ... tar ... ]
card.tar: OK                              <- 46 USB chunks reassembled + SHA-verified in /tmp_bt
TARGET /proc/162 view_bias=00db3000 testcmd_bias=001bf000
STATE hooks=stock v1_build=-1 shim=zero   <- pre-install guard check: stock
MLV2_RESULT=0 changed=0
```

The camera menu then showed the **Mods tab** — the authoritative success signal — and the body was
fully responsive. All RAM-only: `/setting` untouched (`setting_manifest` stable across runs),
`preload=absent`, archive lives only in the `/tmp_bt` tmpfs, and the ~17 KB `libJit.so` dlopen trigger
is deleted from `/tmp` via `FILE_DELETE2`.

## 2. The last blocker: guard freeze refused with -96

The first two post-battery runs stopped at `MLV2_RESULT=-96 freeze`. `mlv2_guard.c`'s thread freeze
skips exactly one kernel-resident thread — `im.elf`'s accelerometer thread `psm_dig_level_main` (comm
truncated to 15 chars → `psm_dig_level_m`), which never responds to the `SIGSTOP` from
`PTRACE_ATTACH`, so attaching it would hang `waitpid` forever. The guard additionally required that
thread to show **zero** user time, to avoid skipping a wrongly-named active thread.

Read-only diagnostics added to the refuse path (`FREEZE_MATCH`, `FREEZE_REFUSE`) isolated the cause on
this body:

```
FREEZE_MATCH tid=998 utime=6
FREEZE_REFUSE tid=998 kr=-1 skipped=0
```

Exactly one thread matched (no ambiguity), but it had accrued **`utime=6`** (~60 ms of startup user
time), not the strict `0` the guard demanded — so `kernel_resident()` returned `-1` and `enumerate()`
refused with `-96`, **before any `PTRACE_ATTACH`** (so `im.elf` was never touched; the freeze is
fail-safe). Fix: accept up to `MLV2_FREEZE_SKIP_MAX_UTIME` (default **256** ticks, ≈2.5 s) instead of
requiring strict zero. A real view/libtestcmd render thread accrues thousands of ticks, so the
discriminator stays unambiguous, and the single-skip guard is retained. With that one change the
freeze proceeded and the install completed.

## 3. Operational note: a true power cycle requires removing the battery

Three runs returned a **byte-identical stale receipt** (`pid=1614`, instant read) before this was
understood: `/tmp_bt` is a RAM tmpfs, and the loader's constructor **refuses to run while `/tmp_bt` is
already mounted** (anti-double-launch guard). Flipping the power switch did **not** clear it — the
ILCE-7RM4A power switch is suspend-to-RAM with DDR self-refresh (same behaviour recorded for the
ILCE-6400 in E0895), so the tmpfs and the previous receipt survive. **Removing the battery** (true
power loss) clears `/tmp_bt`; only then does a fresh `libJit.so` run. Between any two `--run` attempts,
pull the battery.

## 4. Build artifacts (ubuntu:latest container, gcc-arm-linux-gnueabi 14.2)

Built per the E0901 recipe, from the `MLV2.TAR` carrying the fixed guard:

- `MLV2.TAR` SHA-256 `c4dd8e53c70928a47b2b6e3e4e2b755e8376ea443eee9a23c6e57b7a5699b3fa` (727,040 B, 46
  chunks of 16,000 B).
- reader-free USB `libJit.so` SHA-256
  `ee91f35e8b855f767747d7544abcdb04f132345a9752fdf410e6e8c2b6e3202d` (17,152 B).

## 5. Receipt behaviour on the successful run

`--poll-receipt` returned `receipt_status: null` / `receipt_text: null` on the winning run. This is
expected: the freeze stops `im.elf` (pid 162) to patch it, and `im.elf` is what serves the Senser
`GET_FILE2`, so the receipt cannot be read while the guard holds the target. The terminal
`A7M3_RAM_USB_DONE` marker is therefore not captured by the host on a successful install — **the Mods
tab on the camera is the success signal**, not the polled receipt. (A future refinement could poll
after a longer settle, once `im.elf` is resumed.)

## 6. Scope / non-claims

- One body, one successful run. The polled terminal marker was not captured (see §5); success is
  asserted from the on-camera Mods tab plus the pre-freeze receipt (`card.tar: OK`,
  `STATE hooks=stock`, `MLV2_RESULT=0`).
- Revert is a battery pull (RAM-only; nothing persists). No `/setting` or flash change.
- The diagnostic prints (`FREEZE_MATCH`/`FREEZE_REFUSE`) are retained in the guard — cheap, and they
  make any future freeze refusal self-explaining.
