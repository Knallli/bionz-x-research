# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-25, current through E6700072)

This file is the handoff only: current state, open items, next steps. It holds no rules; the rules are in
[AGENTS.md](AGENTS.md) (ILCE-6700 research) and `emulators/qemu-a6700/AGENTS.md` (emulators checkout).
Older handoffs: [docs/archives/next-session-history-2026-12.md](../archives/next-session-history-2026-12.md) and Git.

Look things up on demand: `python -m tools.research.knowledge_map query <id|address|term> --short`, then the one
section you need of [FINDINGS.md](FINDINGS.md), [INVENTORY.md](INVENTORY.md), [frontier/F33.toml](frontier/F33.toml) or
[A6700_SESSION_SETUP.md section 3.11](../A6700_SESSION_SETUP.md#311-rom-only-power-on-a6700-power-on-e6700020-e6700059).

**The simulator is not complete.** The section "State after E6700072" wins where the rest of this file differs.

## State after E6700072 (2026-12-25, emulators `fd47a9d`)

**`fd47a9d` as a whole has had no co-simulation run** (host tests and boot head only), and simulator runs are paused by
the owner ([E6700072](../evidence/6700072-a6700-integration-checks-and-reviews.md)). What was seen, each on the build of
its own package:

- Developed pictures as ARW and JPEG on the card with the RAW + JPEG setting, quick shots, the SPI link to Adam
  ([E6700067](../evidence/6700067-a6700-still-development-jpeg-file-and-quick-shots.md)). Runs need that stored setting.
- Generic lens (switch at MF), aperture, focus drive ([E6700068](../evidence/6700068-a6700-generic-lens-aperture-focus-drive.md)).
- Automatic exposure ([E6700069](../evidence/6700069-a6700-automatic-exposure-opd.md)).
- Movie live view and encoder core ([E6700070](../evidence/6700070-a6700-movie-live-view-and-encoder-core.md)).
- 64 GiB UHS-I card ([E6700071](../evidence/6700071-a6700-uhs-card-link-stop-and-lockstep-skew.md)).

Do not work on main: photo after the movie position, autofocus, a steady F11, HEIF, recording, audio. The branches
`fc-dgain`, `en-sacore` and `fb-af7` are **unproven** and not on main.

Next, when the owner lifts the pause: one integration branch of the three; one run at MF (photos, F11, movie, photo
after movie) and one at AF.

**Static survey of 2026-12-29** (no run, no code; stopped after 6 of 25 areas, not reviewed):
[R6](research/R6-static-gap-scouts-2026-12-29.md). Before the MF run, build in the DSP stop handshake (R6 section 2),
without which photo after movie most likely hangs one step later, and the playback fill address (section 3), which today
overwrites AP memory. Before the AF run, settle the scan direction (section 4).

## What works

From ROM, the way the camera boots: shooting screen with colour live view (a test pattern), menus, keys, dials, touch,
eye sensor, hinge, SD card, idle Wi-Fi and Bluetooth (E6700052 to E6700057); playback of card pictures, upright
(E6700059, E6700061); return from playback to live view, also through MENU (E6700065); a shot that ends in live view
with the buffer count 1 and no camera error screen (E6700064, with assumed MCU revision and shutter times; files since
E6700067); power-off by the switch with the setting kept (E6700060). Stand-ins and assumptions are labelled in
those records (test scene, battery stand-in `darwin-battery-sim`, pin levels). All new models are default on with `=off`.
Speed: a run resumes its own boot at 6.0 s; the running simulator needed 8.7 host s per guest s when measured, more on a
loaded host or with traces (E6700051).

## How to run

```sh
(cd ../emulators/emulators/qemu-a6700 && PRISM_RESEARCH_ROOT=<this checkout> sh a6700-build)   # prints QBIN=
export A6700_QBIN=<that QBIN>
python -m tools.research.a6700_sd_fixture --out <card.img>                                     # once
caffeinate -i python -m tools.research.a6700 power-on --run-dir <fresh> --sd-card <card.img> --keys <keys> --budget 17
```

Standard start keys, the first two lines of every key file (ENTER alone switches the camera off; E6700060):

```
3000 up tap 100
4000 enter tap 100
```

`caffeinate` is macOS; a host that sleeps kills a run. The first run of a new binary or option set boots for real (leave
it untraced to store the boot checkpoint). Keep runs short and ask one question per run.

## Open work, in order

1. **Integration run** of emulators main and the three unproven branches (E6700072); needs the owner's word to run.
2. **Photo after movie:** F33-H8 (E6700070 section 3).
3. **Autofocus:** F33-H9, the kept peak and the path to the focus mark (E6700068 section 4).
4. **Exposure:** F11 (E6700069 section 3), digital gain, movie metering, brightness jumps between quick shots.
5. **Smaller:** HEIF (no HEVC encoder), thumbnail lower lines, recording, dark green frames, AP SABIN programs, empty
   exposure value after a second start (run `po-18`), battery number, long stability run, selfie touch axis (needs one
   real-camera observation), Wi-Fi op_mode and scans (E6700057), `boot-uart` head on the current HEAD.
   Older, not scheduled: R2 acceptance step 3 (E6700031 section 7); F12 frozen, F26 (owner go-ahead per run), F27 paused.

## Regression heads (the one place for these numbers)

AP `boot-uart` head (`--stop-on-uart 'Brought up 4 CPUs' --budget 60`, runner passes `-smp 4 -m 4G`):

| Configuration | icount | guest ns | Since |
| --- | --- | --- | --- |
| Default (every default-on model on, `parallel-time` on) | **144,962,536** | 595,665,208 | measured on emulators `8906696` (build `89066966da33-a09a3e34`), since `parallel-time` became default on (E6700039, plan AF, patch 0021) |
| `scu-seed=off` control (`parallel-time` on) | **144,967,455** | 595,675,208 | measured on emulators `8906696` (build `89066966da33-a09a3e34`), since E6700039 |
| `parallel-time=off` control (the shared clock) | **145,053,219** | 595,710,400 | the default head through `058d077` (ROM-path plans D-T.1, E6700020-E6700034; run x-e3-default); reproduced on `8906696` (build `89066966da33-a09a3e34`) by `--machine-opts gpe-execute=on,hwtimer-irq=on,parallel-time=off` |

PC `0xffffff80082f4ad4` in all three. A default-on head that moves is a signal, not a failure, as long as the
`=off` control reproduces its value (E6700019 section 1): here the `parallel-time=off` row does, so the move is
the parallel-time change (E6700039). The `scu-seed=off` control was not re-measured with `parallel-time=off`.
The pre-AP-02 control (`defon-r1`, 145,058,138) is no longer a row here. A ladder build must reproduce the head that
matches its options (E9431). The heads are from the legacy `boot-uart` preset and were not re-run on the builds of
E6700052 to E6700063.

Binaries: build from the current `emulators` HEAD; a run on an older binary is no receipt for newer code. Check an
option with `strings $QBIN | rg '<option>'`.

## Live camera data and owner questions

Live-state captures: E9566 and the dumps of 2026-12-13 (E6700012-E6700018). Camera access rules: root `AGENTS.md`
section 2 and [AGENTS.md](AGENTS.md) hard rules; no go-ahead is open.

- One guarded read of 0x4002F000 on the camera's Darwin MCU would replace the assumed revision 2 (E6700064); no route
  to it is established [U].
- AP-14: accept a GIC saved-state change (every pinned rung refuses and must be re-pinned) to match the live
  288-INTID GIC?
- The selfie touch check above.
