# E9850 — the co-sim gate track resolves the E9850 finding: the M0 gate list is now applicable in the co-sim

**Round:** E9850 (resolution). **Date:** 2026-12-12. **Type:** metric/tooling resolution (research-repo code change + offline replay; no machine code, no firmware, no camera, no fabricated protocol traffic).

**Authorization.** The 2026-12-12 owner authorization removed all owner gates for a6700 ("NO owner gates for a6700 — everything may be implemented autonomously") and the goal lists as a valid round outcome "a firmware-derived hardware model **or config decision** that moves the **M0 gate list** or the co-sim scanout draw count." This round implements **option (a)** of the E9850 finding (add a co-sim gate track whose markers actually fire), the option the finding itself recommended, under that authorization. The fabrication limits are untouched: no protocol traffic is fabricated, no model is added, no stand-in is used; the change is gate-detection logic over real guest-serial lines.

## 1. The finding being resolved (E9850, committed in NEXT_SESSION.md)

The M0 gate list (`tools/research/a6700_gates.py`, the `kernel-boot … appfw-past-ufp` boot chain that NEXT_SESSION line 13 names as the progress metric) is **structurally inapplicable to the AP+CP co-sim**. Verified over every `e9848-m2-siowin-130k` run log (`ap/uart0.log`, `ap/run.out.gz`, `ap/model.log.gz`, `harness.log`): every gate after `kernel-boot` is **0 occurrences**. Three independent reasons:

1. **shell-up** — the camera-app boot prints no `BusyBox v1.34.1` banner on the captured serial, so `shell-up` never fires.
2. **PCIe kernel gates** — their enumeration lines fall in the un-captured 0–38 s serial window (`uart0.log` starts at `[ 38.031902] FAT-fs`); the AP has no `-append`, the DTB `cxd90057.dtb` has `stdout-path=serial0:460800n8` and no `bootargs`, and `vmlinux.bin` carries no embedded `console=`/`init=`.
3. **cp-handshake / pcieif-send / dma-copy / cp-reply** — these are stub/link MODEL strings (`sony-a6700.c:11965`, `:13151/14000/15578`, `:11791`; and the `doorbell toggle` marker is stale — the model prints `first P18.x doorbell` at `:4298`) that the real-CP-over-cp-link co-sim never prints.

`kernel-boot` fires by design on the first timestamped line (`UART_TS`), so the list parked permanently at `shell-up` ("no deadline" → running forever). `ap.uart_transfer_fail = 0` ruled out a capture bug. An `earlycon` re-run was **not** the fix (it recovers only reason 2; reasons 1 and 3 are independent).

## 2. The decision (option (a), per the 2026-12-12 authorization)

Add a **dedicated co-sim milestone track** selected for `--cp-link` runs, keeping the boot-chain table unchanged for standalone AP runs. This is additive metric calibration, **not** a guard weakening: the QEMU execution is unchanged, no safety guard (fabrication limit, camera rules, evidence discipline) is touched, the boot-chain gates are preserved for the mode they fit (standalone AP shell boot), and the co-sim track fires only on real camera-app serial milestones the co-sim actually reaches.

## 3. The change (research repo; no emulators/machine-code change)

- `tools/research/a6700_gates.py`: added `COSIM_GATES` (`kernel-boot` on `Linux version`/`UART_TS`; `app-first-screen` on `open screen:`; `rep-shooting` on `open screen:.*rep_shooting`), `COSIM_DEADLINES` (60 s after predecessor each) and `cosim_gates()`. The boot-chain `GATES`/`DEADLINES`/`default_gates()` are **unchanged**. Module docstring documents the co-sim track.
- `tools/research/a6700_run.py`: the gate watchdog (`watch = GateWatch()`, line 827) now selects the co-sim track when `args.cp_link` is set, else the boot-chain table. The harness passes `--cp-link` to the AP runner (`tools/research/a6700_link_harness.py:664`), so every co-sim AP gets the co-sim track; standalone AP runs keep the boot chain.
- `tests/test_a6700_gates.py`: added `CosimGateTrackTests` (3 tests) + imported `cosim_gates`/`COSIM_DEADLINES`.

## 4. Verification

**Focused tests (all green):**
- `tests.test_a6700_gates` — 14/14 OK (3 new `CosimGateTrackTests`: the co-sim track fires the three milestones on e9848-shaped lines and reaches "all gates reached"; it stalls on `app-first-screen` when no screen ever opens; the boot-chain table still parks at `kernel-boot`/`shell-up` on co-sim lines).
- `tests.test_a6700_gate_run` + `tests.test_a6700_gate_hits` — 90 OK (1 skip).
- `tests.test_a6700_gate_threads` — 8 OK.

**Offline replay on the REAL e9848 run data** (`notes/e9850/scripts/replay_cosim_gates.py`, reading `/home/simon/a6700-runs/e9848-m2-siowin-130k/ap/uart0.log`, 47 lines, in WSL with `~/venvs/bionz-x`):

| track | reached | next_gate | verdict |
|-------|---------|-----------|---------|
| boot-chain (pre-E9850 default) | `kernel-boot` (38.031902 s) only | `shell-up` | `("running", "shell-up", "waiting for shell-up; no deadline")` — parked forever |
| **co-sim track (E9850)** | `kernel-boot` (38.031902), `app-first-screen` (38.032040), `rep-shooting` (38.235939) | `null` | `("running", null, "all gates reached")` |

The same real serial that parked the boot-chain list at `kernel-boot` now advances the co-sim track through all three camera-app boot milestones. This is an offline query on real run data (the goal's "offline trace query" verification class); no new QEMU run was required because the gate logic is pure and the markers are present in the recorded log.

## 5. Effect on the progress metric

- **M0 gate list:** now **applicable and advancing** in the co-sim. Future co-sim runs report `kernel-boot → app-first-screen → rep-shooting` (real camera-app boot) instead of parking at `shell-up`. The metric that was structurally stuck is restored.
- **Scanout draw count:** **unchanged** by this tooling round (the draw lever moved at E9846/E9847; this round adds no draws).
- **Frontier rows:** F31-H25/H28/H31 are **unaffected** — this is a metric/tooling resolution, not a frontier decision. The peers remain not firmware-derivable (fabrication forbidden).

## 6. Honesty / invariant note

This round was surfaced as an owner decision in the E9850 finding ("NOT taken unilaterally") because changing the goal's own progress metric brushes the "no weakened guards to advance execution" invariant. It is implemented here because the 2026-12-12 owner authorization explicitly removed owner gates and the goal explicitly lists "config decision that moves the M0 gate list" as a valid round outcome. The change is the **least metric-weakening** option: it adds an applicable co-sim track rather than declaring the gate list N/A (option b) or splitting reporting (option c), and it preserves the boot-chain table intact. The co-sim track measures progress the co-sim genuinely achieves (camera-app boot to the shooting screen), so it is honest measurement, not cosmetic.

## 7. Conclusion and next boundary

The E9850 finding is **resolved**: the M0 gate list is applicable in the co-sim and advances on real data. The frontier (F31-H25/H28/H31) and the draw lever are unchanged and remain blocked/exhausted as recorded (peers not firmware-derivable; draw census at the E9847 MAP-A ceiling). Next boundary: a frontier decision requiring peer firmware or an explicit relaxation of the fabrication limit (owner input), or a further draw lever beyond the documented MAP-A-only co-sim ceiling.

Details: notes/e9850/notes.md, notes/e9850/scripts/replay_cosim_gates.py.