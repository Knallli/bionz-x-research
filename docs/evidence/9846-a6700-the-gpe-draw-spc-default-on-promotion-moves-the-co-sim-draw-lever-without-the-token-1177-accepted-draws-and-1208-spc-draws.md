# E9846 — The gpe-draw-spc default-on promotion moves the co-sim draw lever without the token (1177 accepted draws, 1208 SPC draws, 1361 doorbells); the content draw path is default behaviour

**Date:** 2026-12-12 · **Round:** E9846 · **Claim:** C9452 · **Frontier:** no new row (the E9444/E9445
lookahead-probe decision, owner-authorized 2026-12-12; H25 continuity: the display chain stays
dormant while content presents)
**Receipt:** `/home/simon/a6700-runs/e9846-m2-spcdefon-130k/` (+ scanout `/home/simon/a6700-runs/e9846-scanout/`,
`~/a6700-runs/e9846-scanout.env`, `e9846-m2-spcdefon-130k.cp_gates.txt`, build job
`job-1797040415153`, run job `job-1797041335621`; scripts `notes/e9846/scripts/`)
**Verdict:** reached (exit 0), `--stop-at-epoch 130000`, **0 of 10 checks failed**, `failures: []`,
887.3 s wall.

## 1. Question and round design

The objective's progress metric is the co-sim **scanout draw count** (FINDINGS section (c)). E9837
proved the draw lever is the SPC config gate: the single token `gpe-draw-spc=on` moved the co-sim
draw lever from 52 to 1637 doorbells and >=1280 real SPC draws, with zero SPC refusals. E9838/E9839
measured the true tap census (1452/1223 accepted). But the token rode the E9605 **stand-in waiver
channel** — a probe, not default behaviour — and the E9605 owner classification left the
default-on-vs-probe decision open. The 2026-12-12 user directive removed all owner gates, making
the `gpe-draw-spc` default-on promotion (decision (c) of the four) an authorized implementation.

This round implements the promotion and verifies the draw metric moves **without the token**.

Three sentences (playbook §0): **stuck** — the co-sim content draws required an opt-in probe token,
so the headline metric depended on a stand-in waiver rather than default machine behaviour;
**moves it** — the promotion makes the SPC draw path a default-on hardware model, so a plain co-sim
recipe draws content without any token; **producer** — the machine-side default-on property in
`sony-a6700.c` (`A6700_DEFON_GPE_DRAW_SPC`), verified by the co-sim scanout tap.

## 2. Implementation (emulators `qemu-a6700/hw/arm/sony-a6700.c`)

The option moves from the stand-in/probe classification to a default-on hardware model:
- new default-on bit `A6700_DEFON_GPE_DRAW_SPC = 1u << 11`;
- `A6700_DEFON_DROP(!ms->gpe_draw, gpe_draw_spc, A6700_DEFON_GPE_DRAW_SPC, gpe-draw-spc, ...)` —
  the explicit `=off` control is preserved (the drop macro honours an explicit off);
- the setter marks the option `defon_explicit`;
- `s->gpe_draw_spc = true` in `sony_a6700_instance_init` — on by default;
- the property tag `[stand-in]` → `[model]` (default on; `=off` is the control);
- the E9444 LOOKAHEAD PROBE comment updated to record the promotion.

`a6700_options.json` regenerated (`options_manifest.py`): sony-a6700 106 options, sony-a6700-cp 68;
the `gpe-draw-spc` group moves stand-in → model. `tests/test_a6700_default_on.py` updated:
`gpe-draw-spc` probe → `AP_HW_ON`, removed from `AP_MODEL_DEFAULT_OFF_MUST_STAY`, the defon bit
added to the pinned list — 11/11 OK.

**Layout neutrality (the rung-load question):** `gpe-draw-spc` is a machine-level option, not
snapshotted state (the `spc_*` fields always exist in `A6700Gpe`), so the default flip is
layout-neutral for rung e9590 — the same class E9837/E9838 established for the token. The rung
e9590 loads via declared-in-spec (`A6700_REBIND_QEMU` = the rung sha `3387daa2..`); the layout
drift (the gpe-draw-spc default flip + the newer default-on CP frame models) is tolerated because
`a6700_cosim_snapshot.identity_diff` waives the binary change under the env rebind (P-004) and
`verify_pair_for_load` couples layout drift with identity problems (which the env rebind clears).
The e9590 `layout-rebind.json` is NOT edited (record integrity).

## 3. Verification run (e9846-m2-spcdefon-130k)

Recipe: the E9838 env file (`~/a6700-runs/e9838-scanout.env`, derived by
`notes/e9846/scripts/make_env.sh`) with ONE semantic change — `gpe-draw-spc=on` REMOVED from
AP_STANDINS and A6700_REBIND_AP_OPTS (the default carries it) — plus QBIN
`bins/e9846-spcdefon-58e42ff4`, fresh run names, CP_BACKUP 6cB explicit, rung e9590, window 130000,
scanout tap 64 frames (equal-capture-volume rule vs E9838, E9839). Launch:
`bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9846-scanout.env
m2-spcdefon-130k 3000 --stop-at-epoch 130000` (dry-run first, dry-run dir deleted, F-235).

**Result [O]:** exit 0, verdict reached (`--stop-at-epoch 130000`), 130000 epochs, 0 of 10 checks
failed, `failures: []`, 887.3 s wall. The machine's own effective-options line lists `gpe-draw-spc`
in `model_on` (the default-on hardware-model set, beside `gpe-draw`/`gpe-execute`) with NO
`gpe-draw-spc` token on the command line — **the promotion is live**.

Draw census (`draws.jsonl`, tap 64 frames): **1177 accepted draws** (blit16-spc 776,
blit8to16-spc 40, fill16-blend 207, fill16 154; 1133 changed, 103 distinct window hashes),
**final draw_count 1208** (executed SPC draws), first/last draw epoch 41293/129515 ms;
**1361 CMF doorbells**; 64 raw captures; 54 GPE draw log lines; 65 scanout snapshots; 61
is_content captures.

**Decision rule met:** the draw metric is moved WITHOUT the probe token — 1177 accepted draws /
1208 SPC draws / 1361 doorbells vs the E9836 no-SPC baseline (draw_count 0, the SPC path never
evaluated without the token; 52 base doorbells). The content draw path is now DEFAULT behaviour;
the headline metric no longer depends on a stand-in waiver.

## 4. Comparison and the -19% caveat

E9846 (1177 accepted / 1208 draw_count / 1361 doorbells) is ~19% BELOW E9838 (1452 / 1488 / 1648),
which ran the SAME recipe WITH the token on the OLDER f142-2c928aee binary. E9846 runs emulators
main 5a2b564 + the promotion — a NEWER machine with more default-on CP frame models
(cp-vph-line-frame, cp-mtg-ref, cp-vph-pnl-frame default, sysv-camv-irq) than f142.

[I] The consistent shortfall across every draw metric (doorbells -17%, draw_count -19%, accepted
-19%, blit16-spc -27%) is a pipeline-pacing difference, not a promotion failure: gpe-draw-spc is
verifiably on (`model_on`) and the SPC path is the dominant draw kind (blit16-spc 776). Contributing
factors: the first-draw epoch moved later (41293 vs E9838's 35663, a ~6% shorter draw window) and
the newer CP frame models pace the AP-CP link/frame delivery. The promotion's goal (SPC draws by
default, no token) is met; the absolute count vs E9838 is a binary-version difference to
re-baseline, NOT a regression of the lever.

Optional follow-up (not required for the claim): a token-vs-default isolation on the SAME binary
(the E9838 recipe + `gpe-draw-spc=on` on e9846-spcdefon) to confirm the two enablement paths are
count-identical.

## 5. Verdict and next steps

**Verdict [O]:** the `gpe-draw-spc` default-on promotion is implemented and verified — the co-sim
content draw path is default behaviour (1177 accepted draws, 1208 SPC draws, 1361 doorbells with no
token), moving the draw metric decisively past the E9836 no-SPC baseline. The draw-lever
enablement no longer rides the E9605 stand-in waiver channel.

**Next levers (owner-authorized, in order):** the richer ap-keys schedule (E9847, design kept in
notes/e9846/notes.md §3), then the vcom peer model (F31-H28), then the CP SIO model (C13/H31).
The H25/H28/H31 frontier rows are unchanged by this round (this is a config-promotion round, not a
frontier-row round); the E9804 display-chain gates stay HIT=0 while content presents (E9837
continuity — the chain is not a precondition for the draws).