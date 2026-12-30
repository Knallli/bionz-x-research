# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-30, current through E6700076)

This file is the handoff only: current state, open items, next steps. It holds no rules; the rules are in
[AGENTS.md](AGENTS.md) (ILCE-6700 research) and `emulators/qemu-a6700/AGENTS.md` (emulators checkout).
Older handoffs: [docs/archives/next-session-history-2026-12.md](../archives/next-session-history-2026-12.md) and Git.

Look things up on demand: `python -m tools.research.knowledge_map query <id|address|term> --short`, then the one
section you need of [FINDINGS.md](FINDINGS.md), [INVENTORY.md](INVENTORY.md), [frontier/F33.toml](frontier/F33.toml) or
[A6700_SESSION_SETUP.md section 3.11](../A6700_SESSION_SETUP.md#311-rom-only-power-on-a6700-power-on-e6700020-e6700059).

**The simulator is not complete.** The section "Current state" wins where the rest of this file differs.

## Current state (2026-12-30, emulators branch `a6700-int` at `907595a`)

The integration branch is local: **not pushed and not on emulators `main`**. prism-research `a6700-int` holds three test
classification commits (`cp-sacore`, `cp-audio`, `cp-dgain`) that are not on `main`.

## What works

From ROM, the way the camera boots: everything listed in E6700052 to E6700072 (shooting screen, menus, controls,
playback, stills to the card, generic lens, automatic exposure, movie live view, 64 GiB card), and since 2026-12-30:

- A movie is recorded to a finalized MP4 (all pictures decoded with AVAssetReader) and a photo follows
  ([E6700073](../evidence/6700073-a6700-movie-recording-end-to-end.md)). HEVC clips show the test scene in 32x32 blocks, silent
  sound.
- AF-S locks on the test scene ([E6700074](../evidence/6700074-a6700-autofocus-af-s.md)).
- Acceptance run `int-crash-2` on `907595a`: AF-S photo, three quick photos, PLAY, movie, photo after it; all files
  on the card.
- Exposure latch, camera tone curve, photo after movie
  ([E6700076](../evidence/6700076-a6700-live-picture-exposure-gamma-photo-after-movie.md)).
- The simulator is about 2 to 3 times faster ([E6700075](../evidence/6700075-a6700-simulator-host-speed.md)).

Stand-ins and assumptions are labelled in the records; all new models are default on with `=off`.

## How to run

```sh
(cd ../emulators/emulators/qemu-a6700 && PRISM_RESEARCH_ROOT=<this checkout> sh a6700-build)   # prints QBIN=
sh artifacts/a6700-work/run-cosim.sh <run-name> <keys> <budget-s> <QBIN> <emulators-commit> "<question>" [card] [args]
```

The wrapper keeps the RAW + JPEG storage state and resumes the boot checkpoint of the same binary (`--boot auto`);
a run with a trace argument boots from ROM. **Movie runs need the 64 GB card** (`artifacts/a6700-work/en/card-64g.img`);
AF runs need `--set cp:cp-lens-mf=off`. Standard start keys, the first two lines of every key file (ENTER alone switches
the camera off; E6700060):

```
3000 up tap 100
4000 enter tap 100
```

`caffeinate` is macOS; a host that sleeps kills a run. Keep runs short and ask one question per run.

## Open work

1. **Before emulators `main`:** the OPD gain byte is read from a fixed RAM address (stand-in); push needs the owner's word.
2. **Release lag** of the first shot: solved (125 ms, E6700074 section 5); the second press took 464 ms [U].
3. **Exposure after a movie:** the photo is too bright and the live picture is white while half pressed (E6700073
   section 5, branch `a6700-expo`). H.264 clips are grey; sound is silent.
4. **AF-C** (own project, E6700074 section 4): the scan finds the focus, but the lens stops past it and no move back
   follows. Start with who writes `+0x238 = 0x15` of the object at `0x15C1B98` and who writes `0x1A5FA25`.
5. **Owner decisions:** HEIF; a host video decoder for clip playback in the camera; audible sound or a microphone
   signal; push.
6. **Smaller:** the s709 look is not applied; panel black about 2 s in the second AF-S scan; focus frame colour;
   manual focus by ring untested; empty exposure value after a second start, battery number, long
   stability run, selfie touch axis (one real-camera observation), Wi-Fi op_mode and scans (E6700057), `boot-uart`
   head on the current HEAD. Older, not scheduled: R2 acceptance step 3 (E6700031 section 7); F12 frozen, F26 (owner
   go-ahead per run), F27 paused.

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
