# E9518 - ILCE-6700 co-sim: the `0x0304` HDMI-format message is a framed kind-1 message (not kind 2); the CP ADF agent is in readiness mode 0 and parks it in its pending queue (`0x19457C`), so the source router `0x1943F0` is never reached. The two ADF readiness callbacks never fire. Supersedes the E9517 router-drop hypothesis

Date: 2026-12-02/03. Host: Windows PC, QEMU in WSL Debian, run directory `~/a6700-runs/e9518-c1`. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown. Follow-up of E9517 section 4. No camera, no USB. No QEMU/runner source change; the only new files are gate lists and a launcher.

## 0. Verdict

| Question | Answer |
| --- | --- |
| Is the router `0x1943F0` the drop point (E9517 [I])? | **Refuted [O + static].** `w_by_src` (`0x1943F0`) and `w_unknown_src` (`0x1944EC`) have 0 hits; the E9517 kind-2 classification was derived from the *unframed* payload bytes. |
| What does the receive wrapper make of the message? | **[O]** buffer at `0x16E57E4` (gate `w_dispatch`, 2nd hit): `[+4] = 1` (kind 1), `[+0xC] = 0x928407B9` (source word), frame body `[+0x18] = 0xA0A0A0A0`. **[I static]** `0x69A72E` -> `0x677D8C` writes the frame header (`word0 = reply`, `word1 = 0xA0A0A0A0`) in front of the payload; the wrapper `0x1A35D8` therefore takes the `0xA0A0A0A0` branch (`0x1A36EA`, kind 1). `0x67944E(0x928407B9)` is false (`(src & 0x70000000) == 0x10000000`), so no chip-transfer handling. |
| Where does kind 1 go? | `0x666DC0` kind 1 -> item loop -> `0x666A0C(0x66688C())` = `[0x10B05E8]` ("ADF mode"). **[O]** `mode_chk` (`0x666E40`) `r0 = 0` on both hits. Mode `2` -> class router `0x666EA8` -> `FUN_00174750`; any other mode -> `0x666A10` -> `0x19457C`, which forwards the frame to queue `0x90580465` (the pending queue). **[O]** `pend_fwd` (`0x19457C`) hit 2 with the same frame (`b9078492 b9078492 04200403 0c000100`: reply, source, `{0x2004, 0x0304, 0xC, 1}`). So the message is **parked, not dropped**, and `FUN_00174750` is never entered because ADF mode is 0. |
| Why is the mode 0? | **[I static]** the mode is set to 2 only in `0x193AA4`, which runs from two completion callbacks and requires both `[obj+8] == 2` (set by `0x193B30`, entry thunk `0x66694C`) and `[obj+0xC] == 2` (set by `0x193A18`, entry thunk `0x6669C8`, which first issues AUDIOIP request `0x129` when `0x66607C == 1`). When both are set and the pending count (`0x666FAE`) is 0 it stores mode 2 (`0x193B08`); with a backlog it posts an event whose callback `0x666A01` -> `0x193B94` drains the pending queue through `0x194674`/`0x666F2C`. **[O]** none of these ran: `cb_A_thunk`, `cb_B_thunk`, `bootcomp_A`, `bootcomp_B`, `ready_chk`, `ready_set2`, `drain_entry` all 0 hits in the whole run. |
| Were the callbacks registered? | **[O]** yes, by the agent task start `0x1994C8` -> `0x666896` (`adf_task`, `adf_start` 1 hit each): (B) `adf_reg_bk` `0x6668AE`: object `0x16EAE20` (`0x6F6942()`, the AVIO wrapper), `r2 = 0x21B325` (wrapper register method), callback `r1 = 0x66694D`; `avio_reg` (`0x21B324`) hit with the same arguments. (A) `adf_reg_au` `0x66698A`: object `0x19C0A64` (`0x516110(1)` = AUDIOIP instance), `r12 = 0x513469` (`0x513468` = AUDIOIP init/register, a long function that stores the callback and initialises the IP), callback `r3 = 0x6669C9`. |
| What never completes? | **Candidate root cause [I]: a real-firmware path that needs a device/Backup state.** Not a missing registration (registered, [O]), not a wrong frame kind in the sense of a routing bug. The ADF stays "not ready" because the AVIO system (`GleeSystem`/`HibikiSystem` selected by Backup item `0x5E028A`) and the AUDIOIP never signal init-complete. **[O]** `avio_cfg` (`0x21B17C`): the Backup read `0xBCCD8A(0x5E028A, &x, 4)` returned `r0 = 0xFFFFFFFF` (the stack value `x` is `unreadable(stale aa32 sp)` in the gate, so the selected branch is [U]; with a failed read `x` is uninitialised stack and may fall to the default `FUN_006F6946` branch). **[A]** Backup item `0x5E028A` is absent from the overlay `a8736fb2...1056` (a read of -1; the item semantics are [U]). |
| Who legitimately reaches `FUN_00174750`? | Only kind-1 frames that reach `0x666EA8` with ADF mode 2 (`u16(+8) == 0x2004`, class `u16(+10) >> 8 = 3`). A sender with `dst 0x9058003F` is therefore not special: **every** sender is parked until ADF is ready. The `reply` argument selects the reply queue, not the handler. |
| Opt-in model? | **None.** The missing events are init completions of the AVIO system and the AUDIOIP; no evidence-backed contract for them exists (stand-in completion would be a fabricated callback). Stopped at the boundary below. |

## 1. Static decode [I, ghidra-cp read-only, `a6700_disasm`]

- `0x69A72E(dst, msg, len, reply)`: `0x677B52` init, `0x677DF4` (`[frame+0xC] = reply`), `0x677D8C` (type 0: `[hdr+4] = 0xA0A0A0A0`, `[hdr+0xA] = 0x18`, ...), `0x677B74` (add item), `0x679082` (alloc, copy, `0x558AC4` send).
- `0x1A35D8` kind logic as in E9517 but with the framed body: `buf+0x18 == 0xA0A0A0A0` selects kind 1; E9517 evaluated the unframed payload word.
- `0x666DC0`: kind 2 -> `0x1943F0` (static 5-entry source switch, as in E9517; not filled at run time); kind 1 -> items -> mode check -> `0x666EA8` or `0x666A10`.
- ADF boot object `0x10B05E4` (`[+4]` mode, `[+8]`/`[+0xC]` completion flags): `0x666100` -> `0x1938F0` BootInit (ran: E9465 gate `L1_045`, 1 hit in `e9517-g1`), `0x666110` -> `0x193970` BootExit (sets mode 3; not reached in `e9517-g1`, `L1_125` 0 hits).
- Registration function `0x666896` also creates the agent queue (`0x666AFA(0x9058003F)`), so the queue exists before the callbacks fire.

## 2. Run [O]

| Item | Value |
| --- | --- |
| Run | `e9518-c1`, cold, lockstep 1 ms, `--stop-at-epoch 29000`, wall about 7.5 min plus rung writing; harness ended `stop-epoch` 29000, rc 0. The AP `uart0.log` (`9d38cf90...`) is byte-identical to `e9517-g1`, so request `#63` is the same event. |
| Binary / plugin | `bins/aa32v-07a4879c` (`qemu-system-aarch64` sha256 `07a4879cfc33be42...`), plugin `artifacts/a6700-boot/plugins/aa32v-07a4879c/libpc_gate_trace.so` |
| Gates | CP `artifacts/a6700-boot/gates/e9518_cp_gates.txt` (E9517 `e9517_cp_gates_r2.txt` with `w_*` `max=400` plus the E9518 block), AP `e9517_ap_gates.txt` unchanged |
| Launcher | `artifacts/a6700-boot/analysis/notes/e9518/cosim.sh`; command in section 5 |
| Log copy | `artifacts/a6700-boot/analysis/notes/e9518/cp_pc_gates.log` |
| Backup overlay [A] | `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB.bin` `a8736fb2...1056` |

Key hits (CP plugin icounts, which run ahead of machine icount): `avio_init` 1 (`r0 = 0x16EAE20`, icount 166,661,317), `avio_cfg` 1 (`r0 = 0xFFFFFFFF`), `adf_task`/`adf_start`/`adf_reg_bk`/`avio_reg` at 174,549,166..194, `adf_reg_au` 174,638,474, a first parked frame (`w_dispatch` hit 1, `mode_chk r0 = 0`, `pend_fwd` hit 1) at 174,883,962 (source `0x90BF0274`, before the HDMI request), the HDMI frame (`w_dispatch` hit 2) at 441,485,272, `mode_chk r0 = 0` 441,487,101, `pend_fwd` 441,487,125. `adfout_disp`, `adfout_hdmifmt`, `adf_reply_*`, `w_by_src`, `w_unknown_src`, `w_by_class`: 0.
**[O]** Observer-free control (E9211): no stop is claimed from this run; the claim "ADF mode 0 at the HDMI request" rests on a value read, and the end state (no reply) was already shown observer-free in `e9516-of`.

## 3. Rolling rungs (E9518 pair `e9518`)

Saved `e9518-e26000` .. `e9518-e29000` every 250 epochs (13 saves, `--pair-keep 12`, rungs for the newest 12). Request `#63` (WRITE `#124`): the pair manifest bridge counters show ap->cp writes 113 at epoch 28250, 114 at 28500 and 124 at 28750, so `#63` is delivered between epochs 28500 and 28750. The frontier rung is therefore `e9518-e28500`; the earlier rung kept is `e9518-e28250`. All others and the obsolete `e9517hdmi` were deleted (rung sizes about 5.4 GB each on the Windows checkout, not 1.7 GB: they include the eMMC qcow2 overlays).

| Rung | Epoch | Size | Role | Manifest sha256 (prefix) |
| --- | --- | --- | --- | --- |
| `artifacts/a6700-boot/snapshots/cosim/e9518-e28500` | 28500 | 5.4 GB | **frontier rung** (last before request `#63`) | `499dd225df7a2d6c` |
| `artifacts/a6700-boot/snapshots/cosim/e9518-e28250` | 28250 | 5.4 GB | earlier rung | `1814addb630dc277` |

Identity pins: QEMU `bins/aa32v-07a4879c` (`07a4879cfc33be42...`), quantum 1 ms, `-rtc base=2026-01-01T00:00:00,clock=vm`, co-sim option set of `notes/e9518/cosim.sh` (E9465 r4 + `cp-gpe=sync`), Backup overlay `a8736fb2...1056`; gates and `--pc-gate-plugin` are not part of the identity. Load with:

```text
GATES=1 CP_GATES=<gate list> artifacts/a6700-boot/analysis/notes/e9518/cosim.sh NAME BUDGET --load-pair e9518-e28500 --stop-at-epoch X [--pair-save TAG --snapshot-at-epoch N+ --pair-save-every E --pair-keep K]
```

The rung was written by this run and has not yet been loaded; per the owner rule the next run that loads it checks it (its log up to request `#63` must match `e9518-c1`).

## 4. Next boundary

A run from the frontier rung cannot observe the readiness callbacks (their registration, `icount` about 174.6 M, is far before epoch 28500; the callbacks, if they were to fire, would fire later). Open [U]: (1) what the AUDIOIP init `0x513468` and the AVIO system wait for and where each would invoke its callback (`0x6669C9` / `0x66694D`): static decode of `0x513468` (stores the callback via `0xB4F526`) and of the inner AVIO object selected in `0x21B164`; (2) the Backup item `0x5E028A` (model id of the AVIO system; read failed with -1) and the value real firmware has; (3) whether a rung run to epoch beyond 29000 shows a later readiness (the run stopped at 29000; AP-side request `#63` was still unanswered at that point in `e9516`/`e9517`, 60 s guest). If an observation is needed for (1)/(2) it needs gates placed after the epoch-28500 rung (e.g. `0xB4F526`, AUDIOIP completion posts) and a longer horizon; no cold boot.

## 5. Files and commands

Files: `artifacts/a6700-boot/gates/e9518_cp_gates.txt`, `artifacts/a6700-boot/analysis/notes/e9518/cosim.sh`, `artifacts/a6700-boot/analysis/notes/e9518/cp_pc_gates.log`, `docs/map/sources/qemu-a6700.toml` (C8820..C8826; C8812 refuted).

```text
GATES=1 artifacts/a6700-boot/analysis/notes/e9518/cosim.sh c1 60 --cold "E9518 cold run: ADF readiness gates + rolling pair rungs 26000..28750" --pair-save e9518 --snapshot-at-epoch 26000 --pair-save-every 250 --pair-keep 12 --stop-at-epoch 29000
ghidra-cp get_functions 0x1a35d8 0x1943f0 0x666dc0 0x666ea8 0x69a72e 0x677d8c 0x666fde 0x516110 0x6f6942 0x666a24 0x66607c 0x21b164 (read-only)
python -m tools.research.a6700_disasm disasm|xrefs artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space vaddr --arch thumb ...
```

CP research map: `cpmap_query` for `0x666896 0x193a18 0x193b30 0x193aa4 0x19457c 0x516110 0x6f6942 0x9058003f`: all `not in the map` / `unverified` (reach: not reached statically from any root; the registrations are indirect calls). No shard has an ADF-readiness entry; unverified items above were verified by this run's gates (O).
