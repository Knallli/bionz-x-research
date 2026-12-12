# E9847 — the richer ap-keys schedule nearly doubles the co-sim draw census (2203 accepted draws, 619 distinct frames)

**Date:** 2026-12-12
**Round:** E9847 (owner authorization 2026-12-12, decision (d): the richer ap-keys schedule)
**Type:** host input-schedule config decision — no machine-code change
**Predecessor:** E9846 (the `gpe-draw-spc` default-on promotion; evidence `9846-…-1177-accepted-draws-and-1208-spc-draws.md`)

## 1. Question and design

The m0 ap-keys schedule (`artifacts/a6700-boot/keys/ap-keys-m0.txt`) is 13 press/release pairs over
40000..128300 guest ms. E9846 measured its co-sim scanout census at **1177 accepted draws / 1208
draw_count / 1361 CMF doorbells** with that sparse schedule. Question: does a **denser** key
schedule — more press/release pairs cycling the reachable UI — move the scanout draw count?

Design (`notes/e9846/notes.md` §3): densify to ~3000-4000 ms spacing, cycling the
transition-producing keys (shooting screen, drive-mode menu via LEFT, selection via DOWN/UP, notices
via RIGHT/CUSTOM, AF toggle / DISP cycle via ENTER/UP) so each transition redraws. All events stay
below ~129000 guest ms (inside the 130000-epoch window). Keys remain the map-A set (enter/up/
left/down/right + custom GPIO 17.18); front keys (MENU/PLAY/POWER) stay excluded — `cp-front-key`
needs `cp-peer`, mutually exclusive with `cp-link` (E9806); playback is unreachable in co-sim.

**Like-for-like constraint:** SAME binary (`e9846-spcdefon-58e42ff4`), SAME default-on config
(`gpe-draw-spc`), SAME env recipe and capture volume as E9846 — ONLY the ap-keys schedule differs.
The census is stable at EQUAL capture volume only (E9839 correction).

## 2. Implementation (host schedule only)

- **Schedule:** `artifacts/a6700-boot/keys/ap-keys-e9847.txt` — 26 press/release pairs at ~3500 ms
  spacing, first press 40000, last release 127800 guest ms, key cycle `[enter, left, down, up,
  right, custom]` repeating, press→release 300 ms. A git-ignored generated fixture, like m0; the
  durable description is this record.
- **Env:** `/home/simon/a6700-runs/e9847-keys.env` derived from the proven `e9846-scanout.env`
  (`notes/e9847/scripts/make_env.sh`): `RUNPFX=e9847`, run name `e9847-m2-keys-130k`, scanout
  `e9847-scanout`, `ap-keys`→`ap-keys-e9847.txt`. QBIN / plugins / gates / CP args unchanged.
- **No emulators-checkout change:** the binary is E9846's (`e9846-spcdefon-58e42ff4`, sha256
  `58e42ff4aaa45fff13c0a236b2a7c616adab7af68081041aac6c79aff9a51c55`); the schedule is a host
  input exercised through the existing `ap-keys` hardware-key model (ADC bands + GPIO 17.18).

## 3. Verification run

Command (WSL, proven env-file recipe, `~/venvs/bionz-x`):

```
bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9847-keys.env m2-keys-130k 3000 --stop-at-epoch 130000
```

- **Dry-run validated first** (harness.json: `ap-keys-e9847.txt` present, NO `gpe-draw-spc` token on
  the command line); run-dir cleaned per F-235 (kept gate file + fresh scanout dir + env).
- **Run `e9847-m2-keys-130k`: rc 0**, 941.8 s wall (start 03:52:06, end 04:08:32 local).
- **harness.json verdict: `pass`**; `run_verdict` ended_by `stop-epoch`, epochs 130000, name
  `reached`, exit 0. Validation: **10/10 checks ok** (ap/cp runner summaries, ap/cp link reopened,
  bridge handshake, bridge no-error, bridge routes, ap-to-cp publish **227104** WRITE frames
  cumulative, no link error, no DMA fail). `failures: []`.
- **NOTE on "peer-stop":** `ap/summary.txt` and the runner-summary checks read "peer-stop at ~942 s
  wall: QEMU quit on the harness's QMP request before this machine reached a verdict". That is the
  machine-level QMP quit the harness issues AFTER the stop-epoch verdict — not a failure and not a
  truncated run. The authoritative harness verdict is `pass` / `reached` 130000 epochs; `runctl.jsonl`
  shows progress to guest_ns ≈ 129.97 s (the full window).
- **Log identities** (`ap/compressed.json`): `run.out.gz` sha256 `b97529740cae4da8925a437c30363b72e44681a1ae13c5540ca6bff20ee12d0c`
  (original `277d133d86700e1b2cdbbe3ad061135a2bd41cc498d711fc639ff2953a491501`, 15171661 B);
  `model.log.gz` sha256 `e3a9ece39d775b536b01862b3f8bd3e97bd59195844a48c6c3844080f311b8e2`
  (original `8045275ecf2ae9a074a88fed1b023ecf468c666806ae83502a3d41b99085bcbb`, 15171301 B).
- **Gates** (`ap/gates.json`): `kernel-boot` reached (uart, guest 38.03 s); next gate `shell-up`
  pending at window end (verdict state `running`, no deadline). The M0 boot-gate list is unchanged
  from the baseline — this round's lever is the scanout draw count, not the boot gates.

## 4. Results and analysis (the draw census moved)

| metric | E9846 (m0, 13 pairs) | E9847 (26 pairs) | delta |
|---|---|---|---|
| accepted draws (`draws.jsonl`) | 1177 | **2203** | +87 % |
| final `draw_count` | 1208 | **2266** | +88 % |
| CMF doorbells | 1361 | **2373** | +74 % |
| changed draws | 1133 | 2182 | +93 % |
| distinct sha256 | 103 | **619** | +501 % |
| blit16-spc | 776 | **2025** | +161 % |
| fill16 / fill16-blend / blit8to16-spc | 154 / 207 / 40 | 107 / 59 / 12 | — |
| first / last draw epoch (ms) | 41293 / 129515 | 41293 / 127728 | — |
| GPE draw log lines | 54 | 58 | — |
| scanout snapshots / is_content=1 / raw frames | 65 / 61 / 64 | 65 / 61 / 64 | equal |

- The denser schedule (13→26 pairs) **nearly doubles the accepted-draw census** and multiplies
  distinct frame content ~6× (103→619 sha256): more UI transitions redraw, and the captured frames
  are far more diverse.
- The mix shifts heavily toward `blit16-spc` (776→2025, SPC surface-to-surface blits for UI
  transitions); the fill ops shrink. Consistent with navigation-driven redraw rather than idle fills.
- **Like-for-like:** same binary, same 64-frame capture volume, same env recipe, same window
  (stop-epoch 130000); only the schedule differs. The census comparison is valid.
- `gpe-draw-spc` appears once in `run.out` (the default-on model announcement), never as a
  command-line token — the E9846 promotion stays in effect and the schedule rides it.

## 5. Caveats and verdict

- Caveat [I]: the denser schedule slows the AP (941.8 s wall vs E9846's 887 s for the same 130000
  epochs) — more UI processing per guest second. Not a failure; the run reached the window.
- Caveat [I]: "peer-stop" in the machine summaries is the post-verdict QMP quit; do not read it as
  a truncated run (runctl shows the full ~130 s window).
- **Verdict:** the richer ap-keys schedule **confirms the draw lever moves with schedule density.**
  The co-sim scanout draw count is now **2203 accepted / 2266 draw_count by default** (no probe
  token), on top of the E9846 `gpe-draw-spc` default-on promotion. Progress is the draw count
  (FINDINGS section (c)), not a closed frontier row.
- **Next levers (owner-authorized):** the vcom peer model (F31-H28), then the CP SIO model
  (C13/H31). One-line next-run command: see `docs/a6700-cp/NEXT_SESSION.md`.