# E9828 - The cold co-sim disambiguation refutes the rendering opts: the no-opts config crashes deterministically at link-bridge boundary 29024 during media detection; the cold media-detection link exchange is the real blocker and the e9590 resume masked it

Date: 2026-12-11. Round E9828 (continues E9827 §13/§14; claim **C9434**).
Tools: three `tools.research.a6700_gate_run` cold runs (`gate-e9827-draw-cold` with the rendering opts
from E9827 §14; `gate-e9827-draw-noopt` and `gate-e9827-draw-noopt2` without), `rg -a` binary string
searches over the AP images, receipt reads under `~/a6700-runs` and `~/a6700-xfs/runs`. No camera, USB,
SD, or host `/dev/mem` access.

## Question

E9827 §13/§14 left `[U]`: both co-sim attempts WITH the rendering opts (`gpe-draw-spc`,
`pl330-dmaend-flush`) failed to reach the UI (resume: AP hung; cold: AP stuck at media detection), while
e9644-m2 (resume, NO opts) reached `rep_shooting` and the AP-only draw runs used the same opts fine. The
documented next step was one disambiguation run: the same cold run WITHOUT the rendering opts. If the AP
reached `rep_shooting` the opts were definitively the cause; if it stuck in the same media-path loop the
cold config / co-sim boot was the cause.

## Observations [O]

1. **`gate-e9827-draw-noopt`** (`--preset e9590-head --cp-backup 6cB --epoch 50000`, no `--ap-opt`;
   job-1797018572680): **crashed at boundary 29024** - harness verdict error (exit 2): `timebase: link
   delivery not acknowledged after 1000 polls: ['ap has 3880 outbound link bytes queued in the machine',
   'ap sent 1007 frames, bridge read 1006']`. The AP had reached media detection (`stella` init,
   `udtr_get_media_path` x2, `/nondev/rm2`) before the crash. This run also suffered a ~22x host
   slowdown (epoch rate middle 20.70 ms vs ~7 for a clean run), caused by a concurrent 4 GB
   `emmc-full.img` string scan starving the link bridge - a self-inflicted confound.
2. **`gate-e9827-draw-noopt2`** (clean re-run, no concurrent I/O, job-1797019110915; healthy epoch rate
   start 7.42 / middle 8.59 / end 5.92 ms, overall 6.21 ms, epochs 1..29000 in 180.2 s): **crashed at the
   SAME boundary 29024** with the same signature - `ap has 3880 outbound link bytes queued`, `ap sent
   1237 frames, bridge read 1236` (one frame short). **The crash is deterministic (2/2), not contention.**
3. **`gate-e9827-draw-cold`** (the E9827 §14 with-opts run) **passed boundary 29024** and ran to
   completion at epoch 50000 (peer-stop, 313 s), but the AP stuck at media detection: exactly 4
   `udtr_get_media_path` retries (all identical, mediaID `0x00001000` -> `/nondev/rm2`), then the uart
   went completely silent (ap/uart0.log line 397 = the last `[UDTR_MEDIA] end`), `ap_icount` kept burning
   at ~500K inst/epoch (silent poll-wait), `device_prefixes a6700-gpe0: 9`, `rep_shooting` count 0.
   [O] correction to §14: the "media-path query loop" is a finite 4-retry burst followed by a silent
   stall, not an endless loop.
4. **String searches** (`rg -a`; the first attempt with the GNU-grep-only `--binary-files` flag silently
   no-oped - recorded as DEV_FRICTION F-234): `udtr` / `get_media_path` / `UDTR_MEDIA` are genuinely
   absent from `vmlinux.bin`, `av-cam.bin`, `initrd.img` (ext2, uncompressed) and `usr_full` (the only
   hits were coincidental bytes in `.uxc` resources). The emmc rootfs is NOT raw-searchable - the control
   string `nondev` also misses - a compressed or proprietary filesystem. The udtr/media daemon's origin is
   therefore not identified by a raw scan.

## Inference [I]

1. **The rendering opts are refuted as the cause** of the cold co-sim AP failure. The no-opts config fails
   worse (deterministic link-bridge crash at 29024), the with-opts config fails at media detection (silent
   stall). The opts only shift WHEN the AP reaches media detection (no-opts ~29024, with-opts ~37612),
   hence when/whether the bridge check boundary fires. Neither §14 [U] branch applied as written.
2. **The real cold co-sim blocker is the media-detection link exchange.** The AP's outbound link
   frame(s) during media detection are not acknowledged by the bridge (no-opts: one frame stuck, 3880
   bytes queued, the watchdog fires at the next check boundary 29024), or the AP silently waits for a
   media reply that never arrives (with-opts: 4 retries -> stall). Both happen at the media-detection
   stage (`stella` -> `udtr_get_media_path` -> `/nondev/rm2`).
3. **The e9644-m2 resume masked the failure.** e9644-m2 (e9590 snapshot, epoch 32900) reached
   `rep_shooting` because the snapshot's AP was already PAST media detection (the original rung-creating
   boot succeeded there). The resume path does not exercise the cold media-detection exchange.

## Unknowns [U]

- What the stuck AP outbound frame is (media query request? card-event notification?), and whether the CP
  media service answers it in the current config (6cB Backup + binary `1075b4b1`).
- Why the with-opts AP's media detection is slower (~37612 vs ~29024): the opts affecting link timing, or
  just host pacing.
- The origin of the udtr/media daemon (not in the raw-searchable AP images; the emmc rootfs is compressed).

## Related next

Decode the media-detection link exchange (the cold co-sim blocker); do NOT re-run no-opts (the crash is
deterministic). Candidate tools: (a) an offline link-trace query of a run launched with the link trace on,
around the stall epoch; (b) identify the udtr/media daemon by gating the AP-side link send at runtime or
mounting/extracting the emmc rootfs; (c) diff the config against the e9590-era boot that passed media
detection (binary/Backup). The resume+draw test (resume e9590 no-opts on the current binary, count
`a6700-gpe0`) remains the nearest path to an actual co-sim draw count if the media-decode stalls.
F31 open rows (H7, H25, H28, H31) are unchanged by this finding; it is a refutation of the E9827
rendering-opts hypothesis, not a new mechanism hypothesis.