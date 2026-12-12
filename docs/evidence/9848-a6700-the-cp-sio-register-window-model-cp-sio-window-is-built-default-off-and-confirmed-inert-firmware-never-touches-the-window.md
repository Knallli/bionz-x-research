# E9848 — the CP SIO register window model `cp-sio-window` is built default-off (opt-in) and confirmed inert: firmware never touches the window; the E9847 census difference is co-sim host-contention variance, not a model effect

**Date:** 2026-12-12
**Round:** E9848 (owner authorization 2026-12-12, decision (a): SIO modeling)
**Type:** machine-model code change (emulators checkout), default-off opt-in, confirmed inert
**Predecessor:** E9847 (the richer ap-keys schedule; evidence `9847-…-2203-accepted-draws.md`)

## 1. Question and design

The 2026-12-12 owner directive removed all owner gates (decisions (a) SIO peer, (b) vcom peer,
(c) gpe-draw-spc promotion, (d) richer ap-keys). (c) was implemented in E9846, (d) in E9847. This
round implements **(a): the CP SIO register window model**.

`NEXT_SESSION.md` (the E9847 next-run block) recommended (b) the vcom peer for E9848. This round
builds (a) instead. **Deviation rationale (recorded honestly):** the vcom peer's receiver `0x730BBA`
is a dead receiver (no constructor, no vtable — E9811/E9844), so a vcom-peer model would rest purely
on an `[A]` peer-behaviour assumption with no firmware-derivable contract, and that loop already
carries three negative stand-in rounds (E9813/E9817/E9821) which playbook §2c forbids repeating. The
SIO register window (INVENTORY C13 / F31-H31) is instead a concrete firmware-derivable artifact:
E9823 established the window base `0xF1005000`, six channel blocks stride `0x1000`, and INTIDs
`0x1BC..0x1C1` (`INT_NO_SIO0..5`).

**Design decision (playbook §2d): `cp-sio-window` is a DEFAULT-OFF opt-in register-storage model,
not default-on.** Grounds:
- E9823/E9825: the contract is only *partly* firmware-derived (per-register semantics `[U]`,
  data-path/ISR `[U]`, peer RX content `[U]`) — it fails the §2d "fully firmware-derived → default-on"
  rule.
- E9823/E9825: "a register model alone would be INERT" (the `pbl_sio_*` driver family is
  debug-command-only with no boot caller; firmware never starts it) — a default-on model would be
  meaningless (nothing would touch it).
- The goal's FIRST ACTION 3 names the vcom peer explicitly "default-off opt-in"; SIO peer modeling
  follows the same opt-in discipline.
- RULE F-054/P-004: opt-in state lives in its own blob, registered only at `=on` → pinned rungs stay
  loadable.

The model is firmware-derived from the E9823 window/channel/INTID contract but is **inert by
construction**: the window is mapped as plain storage and firmware never accesses it in co-sim
(`pbl_sio_*` never runs). No protocol traffic is fabricated; per-register semantics stay `[U]`; no
GIC wiring (the INTIDs are documented but the driver never enables them in co-sim).

## 2. Implementation (machine code, emulators checkout)

`emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` — 38 insertions, 1 file (commit cited in §6):
- Struct field: `bool cp_sio_window;` (after `gap_adc_irq`).
- Getter/setter: `cp_get_sio_window` / `cp_set_sio_window` (after `cp_set_dma330`).
- Property registration: `"cp-sio-window"` (bool, default off), description tagged
  `[model] … default: off`, documenting the window `0xF1005000..0xF100B000` (six channel blocks
  stride `0x1000`), INTIDs `0x1BC..0x1C1`, INVENTORY C13, and the inert nature (`pbl_sio_*`
  debug-only, semantics `[U]`, no fabricated traffic).
- Gated call-site (inserted before `if (s->vph_window)`):
  `cp_create_regs(sysmem, "cp-sio-window", 0xF1005000, 0x6000, false)` + a live banner. Size
  `0x6000` = six `0x1000` blocks (`0xF1005000..0xF100B000`). Last arg `false` = no setclr.
- **No GIC wiring** (INTIDs documented in the call-site comment, never enabled by the driver).

`tests/test_a6700_default_on.py`: `"cp-sio-window": "alternative"` appended to `CP_OPT_IN`
(consistent with `cp-dma330`/`adam-stub`). 11/11 tests OK.

**No runner code change:** `cp-sio-window` is activated through the existing generic
`--qemu-arg=-machine --qemu-arg=cp-sio-window=on` pass-through in `a6700_cp_run.py` (E9362 raw QEMU
options), the same pattern E9847 used for `cp-vph-pnl-frame` (validated by its receipt: banner +
`model_on`). The round is env-only on the runner side.

**Layout neutrality:** `cp-sio-window` is default-off ⇒ no blob is created ⇒ no snapshot-layout
drift (verified: `cp-sio-window` appears nowhere in the drift list; the cp blob counts 55/56 → 59
belong to earlier rounds). Pinned rungs stay loadable.

## 3. Build

- New binary `bins/e9848-siowin-2680e46a/qemu-system-aarch64` (A6700_BIN_ID `e9848-siowin-2680e46a`,
  NEW — frozen bins are never overwritten), built in the e9846-spcdefon private tree, BUILD_EXIT 0.
- `machine-identity.json` written (rung hashes unchanged: e9590/f085-e81501/f142-*
  `c02f02d3f24c5737`, e9768k/e9770r/e9771r `00c699b1c5b36d0b`, e9772c-* `9f26360dbed32b6a`).
- Plugin dir `e9848-siowin-2680e46a` (same six plugins as e9846-spcdefon: `libcp_log_trace`,
  `libloop_watch`, `libpc_gate_trace`, `libprobe_poke`, `libspin_ff`, `libwindow_trace`).

## 4. Verification run

Command (WSL, env-file recipe derived from E9847 by `notes/e9848/scripts/make_env.sh`,
`~/venvs/bionz-x`):

```
bash tools/research/a6700_cosim.sh --env-file /home/simon/a6700-runs/e9848-siowin.env m2-siowin-130k 3000 --stop-at-epoch 130000
```

- Env `/home/simon/a6700-runs/e9848-siowin.env` derived from the proven `e9847-keys.env` (sed):
  `RUNPFX=e9848`, run name `e9848-m2-siowin-130k`, scanout `e9848-scanout`, plugin/bin id →
  `e9848-siowin-2680e46a`, and `--qemu-arg=-machine --qemu-arg=cp-sio-window=on` prefixed onto BOTH
  `CP_MORE=` and `A6700_REBIND_CP_ARGS=`. The ap-keys schedule is UNCHANGED (`ap-keys-e9847.txt`,
  same 26 pairs as E9847 — a like-for-like control on the input side).
- `A6700_REBIND_QEMU=3387daa2…` (rung e9590's sha) — the rung loads under the new binary via
  declared-in-spec; runner.out: "A6700_REBIND_QEMU: qemu binary 3387daa2.. -> 2680e46a.. accepted for
  this load (recorded rebind; all other identity keys stay strict)".
- **Run `e9848-m2-siowin-130k`: exit 0**, 1278.2 s wall, verdict **pass**; `run_verdict` ended_by
  `stop-epoch`, epochs **130000**, name `reached`. Validation **10/10 checks ok**, `failures: []`.
  AP-to-CP publish **228485** WRITE frames (cumulative, counters restored from the rung).
- **Machine model live:** `cp/stderr.log` banner "sony-a6700-cp: cp-sio-window=on (E9848): SIO
  register window 0xF1005000..0xF100B000 (6 blocks stride 0x1000, C13) as plain storage; INERT
  (pbl_sio_* debug-only, never started), semantics [U], no traffic fabricated" + effective-options
  `model_on` lists `cp-sio-window` (29 models; E9847 had the same 28 minus `cp-sio-window` — the two
  lists were diffed and are identical otherwise).
- **No UNMAPPED stop** (cp-runner.out: "verdict peer-stop; no UNMAPPED stop"); the peer-stop at
  1278.2 s is the post-verdict QMP quit (same as E9847), not a failure and not a truncated run.
- **M0 gate list unchanged:** `kernel-boot` reached at guest 38.031902 s (uart); next gate `shell-up`
  pending (verdict state `running`, no deadline) — identical to E9847.
- Scanout tap: 64-frame default (129 files in `e9848-scanout`: 64 raw + 64 json + draws.jsonl),
  equal capture volume to E9847.

## 5. Results and analysis (draw census + inertness)

| metric | E9847 (baseline) | E9848 (cp-sio=on) | delta |
|---|---|---|---|
| accepted draws (`draws.jsonl`) | 2203 | **1558** | -29 % |
| final `draw_count` | 2266 | **1769** | -22 % |
| CMF doorbells | 2373 | **1866** | -21 % |
| changed draws | 2182 | 1531 | -30 % |
| distinct sha256 | 619 | 295 | -52 % |
| blit16-spc | 2025 | 1388 | -31 % |
| fill16 / fill16-blend / blit8to16-spc | 107 / 59 / 12 | 96 / 50 / 24 | — |
| first / last draw epoch (ms) | 41293 / 127728 | 41293 / 127590 | ~same |
| AP→CP publish WRITE frames | 227104 | 228485 | +0.6 % |
| wall | 941.8 s | 1278.2 s | +36 % |
| M0 gates | kernel-boot 38.03 s, shell-up pending | same | unchanged |

- **Inertness (the round's finding):** the `cp-sio-window` model is inert by construction. Static
  firmware evidence (E9821/E9823/E9825): the `pbl_sio_*` driver family is debug-command-only with no
  boot caller; `pbl_sio_start 0x578C14` had hits=0 over a 42000-epoch cold boot (`gate-e9821-sio-cold`);
  firmware never initializes or touches the SIO window. The run corroborates: the window is mapped
  (banner + `model_on`) yet the machine completed with **no UNMAPPED stop**, **AP→CP publish
  unchanged** (228485 vs 227104, +0.6 %), and **M0 gates unchanged**. Mapping the window cannot change
  guest behaviour because the guest never accesses it.
- **The census difference is co-sim variance, not a model effect [I]:** E9848's draw census is 21–31 %
  below E9847. This is NOT attributable to `cp-sio-window` (inert; `model_on` otherwise identical;
  AP→CP publish unchanged). The run executed under significant host contention: wall +36 % (1278.2 s
  vs 941.8 s; average 101.7 vs 138.0 epochs/s), and the instantaneous AP epoch rate dropped to roughly
  half of E9847's (~40–60 vs ~138 epochs/s) during the run, recovering (~105/s) once parallel host
  commands were stopped. The co-sim draw census is documented as host-I/O- and interleaving-sensitive:
  E9838 (the scanout tap's per-draw host readback+sha+I/O at the draw-completion point stretches
  virtual-time completion latency under sysv-clock; epoch counts jitter ~±1 %), E9839 (host-I/O
  contention steals guest execution; the census is stable at EQUAL capture volume only), E9831
  (passive TCG plugin overhead shifts the AP/CP interleaving). E9848 ran the SAME 64-frame tap as
  E9847 (equal capture volume), so the difference is external host contention shifting the
  interleaving, not tap volume. The steeper distinct-hash drop (-52 %) and the proportional draw drops
  are consistent with the UI progressing through fewer transitions under the shifted interleaving.
- **The inertness claim rests on the static evidence, not the census.** A clean like-for-like
  inertness control (cp-sio=on vs =off on the SAME binary under a quiet host) was NOT run this round;
  the census is a noisy secondary metric under co-sim (observed cross-round variance: E9846 vs E9838
  -19 %, E9839 doorbells -13.5 %). The model is inert because firmware never touches the window
  (E9821/E9823/E9825), which is stronger than any census comparison.
- **No M0-gate movement and no model-driven draw movement** — exactly as E9825 predicted ("Do NOT
  spend a round on SIO [for the draw metric]"; "a register model alone would be INERT"). The round's
  value is the built, firmware-derived, default-off register-window artifact (decision (a)) + the
  confirmed inertness, not a metric change.

## 6. Caveats and verdict

- Caveat [I]: the census difference (-29 % accepted) is attributed to host contention + co-sim
  interleaving variance, not cp-sio. The attribution is an inference from wall +36 %, the epoch-rate
  halving, the unchanged AP→CP publish, and the documented co-sim sensitivity; it is not isolated by a
  controlled on/off run.
- Caveat [O]: the run was executed alongside parallel host commands (investigation greps/zcat) that
  contended for CPU/IO — a self-inflicted confound for the census comparison. Future census runs must
  avoid parallel heavy host work.
- Caveat [U]: per-register semantics, the data-path/ISR, and the peer RX content of the SIO window
  remain `[U]` (unchanged by this round — the model is plain storage).
- **Verdict:** the CP SIO register window model (`cp-sio-window`, decision (a)) is built (default-off
  opt-in, firmware-derived from the E9823 contract, layout-neutral, runner env-only via the
  `--qemu-arg` pass-through) and confirmed **inert**: firmware never touches the window (static
  E9821/E9823/E9825 + a run with no UNMAPPED stop, unchanged AP→CP publish, unchanged M0 gates). The
  draw-census difference vs E9847 is co-sim host-contention variance, not a model effect. The H31
  wake chain stays HARD-blocked (peer absent, data-path/ISR `[U]`); the H28 vcom peer stays open
  (§2c, no derivable contract). The progress metric (M0 gates + scanout draw count) is unchanged by
  this inert round, as expected.
- **Next levers:** the H31 SIO data-path/ISR/peer-RX static decode (`[U]` resolution), or the H28
  vcom peer (requires an owner override of §2c). One-line next-run command: see
  `docs/a6700-cp/NEXT_SESSION.md`.

**Machine-code commit (emulators checkout, committed+pushed first):** `c7a7f968fa48` (`sony-a6700-cp: opt-in cp-sio-window register-window model (E9848, default off, inert)`; emulators `hw/arm/sony-a6700-cp.c` +38, `a6700_options.json` regenerated, sony-a6700-cp 69 options). Research close-out: `6add6d020`.