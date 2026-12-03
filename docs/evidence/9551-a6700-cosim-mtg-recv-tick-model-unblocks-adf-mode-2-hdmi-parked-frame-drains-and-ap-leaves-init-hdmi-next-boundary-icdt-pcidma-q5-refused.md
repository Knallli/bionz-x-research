# E9551 - ILCE-6700 co-sim: opt-in `cp-mtg-recv-tick=on` (MTG RECV tick on CP INTID `0xFB`, derived from `0xF5410A30`) lets both ADF readiness callbacks fire, ADF mode becomes 2, the parked `0x0304` HDMI frame drains, the CP replies and the AP leaves init_hdmi; the first run crashed on a model mistake. Next boundary: AP Icdt PCIe-DMA transfers (bank A q=5, cmd 0x300) are refused

Date: 2026-12-03. Host: Windows PC, QEMU built and run in WSL Debian, run directories `~/a6700-runs/e9551-r1` (failed, tooling/model crash) and `~/a6700-runs/e9551-r2` (result). Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown. Implements the contract proposal of E9550 section 6 (goal E9551). No camera, no USB, no SD. Observer rule E9211: plugin gates only, no gdbstub, no single-step; the rung read in section 3.1 ran with the guest paused (`-S`), no guest instruction executed.

## 0. Verdict

| Question | Answer |
| --- | --- |
| Pass criterion: ADF mode word 2 (`0x193AA4` hit) | **Met [O].** `ready_chk` (`0x193AA4`) 2 hits (r0 `0x10B05E4`); `mode_chk` (`0x666E40`) `r0 = 0` on hit 1, `r0 = 2` on hits 2..45. |
| Parked HDMI frame drains | **Met [O].** `ready_pend` (`0x193AC4`) `r5 = 2` (two parked frames), `drain_entry` (`0x193B94`) 1 hit, `pend_drain2` (`0x194674`) 2 hits, then the kind-1 frames reach the class router `0x666EA8` (`w_by_class` 44 hits). |
| CP sends the `0x032F` reply | **Observed as a send, content [I].** `adf_audmon_call` (`0x174A42`, `r1 = 3`) then `adf_reply_snd` (`0x174A94`, `r0 = 0x02B1DA94`, `r1 = 0x928407B9` = the request's source word) 1 hit each. The message bytes were not dereferenced; that it is the `0x032F` reply is **[I]** from E9516/E9518 and from the AP gates below. |
| AP leaves init_hdmi | **Met [O].** AP gates (E9516 set): `HF_r_sendwait` and `W26_r_hdmifmt` 1 hit (the set-HDMI-format call returns), `IH_r_3494504` and `IH_r_3495ac4` 1 hit each, `IH_fatal_after_usleep` 0, `W7d_entry` 2, `ADF7d_entry` 1; `SW_r_rcv` 59 hits. The AP then reaches `G3_first_screen_req`, `G6_boot_presenter`, `G8_redraw` and `G8d_drawFramebuffer` (1 hit each) and prints on its UART beyond request #63 (1224 bytes, last line at guest 35.215 s). |
| Derived mode or PROBE? | **Derived mode only [O].** Section 3.1: the rung already holds `0xF5410A30 = 0x800DBF23` (bit 31 set, period word row 0 = 900,900 clocks). `cp-mtg-recv-period-ns` (PROBE) was **not** used; no result here depends on an assumed period beyond the 27 MHz clock **[A]**. |
| First gate with 0 hits | None among the pass gates. 0-hit gates and why: `mtg_vt_init`, `mtg_cfg`, `mtg_recv_cfg`, `mtg_enable`, `sys_ev_task` (all ran before the rung; expected [I]), `ready_set2` (`0x193B08`: the mode was set through the drain path, not the zero-backlog path), `glee_guard_entry`/`glee_pw_guard` (guard not called), `vt_wait`/`vt_apply` (no format change in the window), `adf_task`/`adf_start`/`avio_*` (before the rung). |
| Next blocker | AP-side, **[I]**: the AP Icdt PCIe-DMA transfers on bank A q=5 cmd `0x300` are refused by the pciedma link model (section 6). |

## 1. Inputs and identities

| Item | Value |
| --- | --- |
| Source state | repository `emulators/qemu-a6700` (sha256 of `hw/arm/sony-a6700-cp.c` `32e04991ef22574f5e456d778a49a4dcc361dbcbe9285d26dca71a7fca4b5f45`); other machine sources byte-identical to the tree of `bins/aa32v-07a4879c` (checked with `cmp`/`diff -rq` against `~/qemu-a6700-build/aa32v-e9517/qemu-11.1.4`, only `sony-a6700-cp.c` differs) |
| Build | `sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/aa32v-e9517/qemu-11.1.4 ~/qemu-a6700-build/mtg-e9551` (private clone of the aa32v tree, full build, QEMU 11.1.4 plus `patch_gdb_aa32_view.py`; logs `~/qemu-a6700-build/build-mtg-e9551{,-b,-c}.log`) |
| Binary used for the result | `~/qemu-a6700-build/bins/mtg-e9551-1853a081/qemu-system-aarch64` sha256 `1853a081512f19bfac3514ed009a645b5621d5c593488254a9348a7c4b718066`; plugins `artifacts/a6700-boot/plugins/mtg-e9551-1853a081/` (`libpc_gate_trace.so` sha256 `dd8258a11b50d4cadfa4a2c52ce96d15b15ada027d7c16f9769a82122d1ee5b3`, byte-identical to the aa32v plugin) |
| Failed first binary | `bins/mtg-e9551-d0c5c720` sha256 `d0c5c72047104819...82ed7` (kept as a receipt; crashed, section 4) |
| Existing bins | `bins/current` (`wsl-def-63f23667`) and `bins/aa32v-07a4879c` untouched; no rebuild of an existing bin |
| Rung loaded | `artifacts/a6700-boot/snapshots/cosim/e9518-e28500` (manifest sha256 prefix `499dd225df7a2d6c`), saved with `bins/aa32v-07a4879c` (sha256 `07a4879cfc33be42398120691d6f950868262e66c91d04cef6258a73e5246c71`), epoch 28500 |
| Backup overlay [A] | `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB.bin` sha256 `a8736fb2bf47d847371db95742e47d877b78179a9e01583374e71eb92d301056` |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin` sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` |
| Gate lists | CP `artifacts/a6700-boot/gates/e9551_cp_gates.txt` (sha256 `1d4d2858...`; E9519 list plus 13 gates), AP `e9517_ap_gates.txt` unchanged |
| Launcher | `artifacts/a6700-boot/analysis/notes/e9551/cosim.sh` (sha256 `aada28ce...`) |
| Logs | `artifacts/a6700-boot/analysis/notes/e9551/{r1,r2}/` (harness logs, CP/AP gate logs, `cp_mtg_recv.log`, AP UART, `ap_run.out`) |
| New rungs written | `e9551-e37000` (frontier, manifest prefix `7cb329bddad06763`, identity prefix `6ee8d96a76f3cc63`), `e9551-e36500` (`1cda330c83263be7`); each about 12.9 GB (AP overlay 10,966 MiB, CP state 1,910 MiB) |

## 2. Implementation

Files: `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` (model, properties), `tools/research/a6700_snapshot.py` and `tools/research/a6700_cosim_snapshot.py` (recorded identity rebind, section 2.3), `tests/test_a6700_cosim_snapshot.py` (`RebindTests`), `artifacts/...` gate list and launcher.

### 2.1 Properties (both on `sony-a6700-cp`, default off)

| Property | Default | Meaning |
| --- | --- | --- |
| `cp-mtg-recv-tick` (bool) | off | The E9550 section 6 contract. While bit 31 of the guest-written `0xF5410A30` is set: one pulse on SPI 219 (INTID 251) per `((reg & 0x3FFFFF) + 1)` clocks of 27 MHz **[A]** (integer ns `clocks * 10^9 / 27 MHz`, floor; 900,900 clocks = 33,366,666 ns), period re-read at every tick, `0xF54115BC[23:0] += 1` before each pulse, pulse width `min(1 ms, period / 2)` **[A]** (bell precedent), no acknowledge register, no other register, status or reply. |
| `cp-mtg-recv-period-ns` (uint32) | 0 | **PROBE stand-in [A], not a device model.** Fixed tick period (0 or >= 100000, needs `cp-mtg-recv-tick=on`); ticks start at the first run instant even if the guest never sets the enable. Labelled in the code comment, the property help, the run log lines (`PROBE period [A]`) and this record. Not used in E9551. |

### 2.2 Mechanics

- **Start/stop [I]:** a hook in `cp_regs_write` (after the store, for the `cp-pipe` page word `0xA30` only) starts the tick on a write with bit 31 set (first tick one period later) and stops it on a write with bit 31 clear. The hook is one NULL-pointer test when the option is off; `CpRegs` is unchanged, so the `cp-regs` snapshot blobs keep their size.
- **Run-start re-derivation (this is how the rung without the model state works):** a VM run-state handler (`qemu_add_vm_change_state_handler`) runs at every `cont`. If no tick timer is pending and the enable (or the PROBE period) is set, it arms the timer one period after the resume instant. Rung `e9518-e28500` has the register set and no model state, so the first tick was at 28,533,366,666 ns (28.5 s + one period). Because the lockstep harness pauses/continues every 1 ms, the handler is idempotent (nothing happens while the timer is pending).
- **Snapshot state:** a blob `cp-mtg-recv` (`a6700-snap`, with the two timers) is registered only with the option on. Option off: no section, no timer, no handler, so every existing rung loads as before. Option on and a rung without the section (e9518-e28500): QEMU loads the sections present in the stream, the model keeps its initial state and re-derives from the register as above (**[O]**: loaded and ran). A rung saved with the option on carries the timers and keeps the phase; it can only be loaded with the option on (an unknown section is refused). New rungs `e9551-e36500/e9551-e37000` are of the second kind and have not been loaded yet.
- **GIC trigger [A]:** the firmware never programs ICFGR for INTID 251 (E9550 2.3) and the QEMU GIC default for SPIs is level, where a held pulse is taken twice (the line is still high at EOI). The handler therefore sets `irq_state[251].edge_trigger` in the GIC state at run start (logged as `[A] GIC INTID 251 set to edge trigger`). **[O]** with it, 254 ticks gave exactly 254 notify calls (`0x1E396C`), no doubles. The distributor MMIO route crashed (section 4).
- **Option off is bit-identical by construction [I]** (no code path, state or section exists); no control run was made (owner rule: one run).

### 2.3 Recorded identity rebind (tooling change, default off)

The pair identity and the AP snapshot identity pin the QEMU binary hash and the CP runner arguments, so a rebuilt binary plus one added CP option cannot load a rung (the loader refuses, fail-closed). Instead of editing manifests (a silent hash refresh), `a6700_snapshot.py` gets an explicit, logged waiver: `A6700_REBIND_QEMU=<full sha256 of the binary the rung was saved with>` waives only the `qemu binary` entry of the AP identity and, in `a6700_cosim_snapshot.identity_diff`, `qemu_sha256` and the digest `ap_identity_sha256` that contains it; `A6700_REBIND_CP_ARGS="<tokens>"` removes one contiguous run of the named added CP runner tokens from the current arguments before the comparison. Everything else stays strict (machine options, inputs, backing image, RTC, plugin build, quantum, all other tokens). Each use prints a `NOTICE` naming old and new hash. Unset = no waiver. Focused tests: `python -m unittest tests.test_a6700_cosim_snapshot tests.test_a6700_snapshot -q` -> 39 tests OK (new `RebindTests`: default refuses; rebind accepts only the named binary and the declared tokens; other binary, undeclared token and changed quantum still refuse). Rungs written by the new binary carry the new identity (binary `1853a081...`, the extra CP tokens), so the next load needs no rebind.

## 3. Observations

### 3.1 Rung contents [O] (run `e9551-peek`, guest paused, old binary `aa32v-07a4879c`, CP state drive copy; no guest instruction executed; directory removed)

`-loadvm e9518-e28500 -S` with the co-sim CP command line of E9519 (plugin and runctl sockets replaced), HMP `xp /1wx`:

| Address | Value | Meaning [I] |
| --- | --- | --- |
| `0xF5410A30` | `0x800DBF23` | RECV period register: bit 31 enable set, period word = row 0 of table `0x00E777C4` (900,900 clocks, 33.367 ms at 27 MHz) |
| `0xF5410A34` | `0x00000002` | window (2 in every row) |
| `0xF541080C`, `0xF5410800`, `0xF5410214`, `0xF5410024` | `0` | hsmode off, bit 28 off, RECV offset 0, `0xF5410024` 0 |
| `0xF5410210` | `1` | CDC RECV select 1 |
| `0xF54115B8`, `0xF54115BC` | `0` | frame counter, never incremented before (no model) |

So the video-timing manager ran `0xB7B8FE(0)` -> `0xB828B6` and `0xB82856(1)` before epoch 28500 (**[O]** state, **[I]** the writers; the 4 MTG gates are 0 hits by design). No PROBE was needed.

### 3.2 Run `e9551-r2` [O]

```text
GATES=1 artifacts/a6700-boot/analysis/notes/e9551/cosim.sh r2 120 --load-pair e9518-e28500 --stop-at-epoch 37000 --pair-save e9551 --snapshot-at-epoch 29000 --pair-save-every 500 --pair-keep 3
```

(`cosim.sh` exports `A6700_REBIND_QEMU=07a4879c...` and `A6700_REBIND_CP_ARGS="--qemu-arg=-machine --qemu-arg=cp-mtg-recv-tick=on"`, passes the same tokens in the CP extra arguments, runs `bins/mtg-e9551-1853a081`.) Harness verdict `reached (--stop-at-epoch 37000)`, runner exits 0, QMP quit closed on both, no QEMU process left, rungs `e9551-e36000/36500/37000` written (e36000 deleted afterwards).

- Rung check: identity accepted with the recorded rebind NOTICE; pair resume at epoch 28500 on both machines; the AP UART after the rung differs from the E9518 end state as expected (it stopped at request #63 there; the first 30,407 bytes belong to the cold run).
- Model log (`cp_mtg_recv.log`): `run start, enable (bit 31) found set, period from the register: tick every 33366666 ns from 28533366666 ns (reg 0x800dbf23); gic enabled=0xff target=0x2 prio=0x0 pending=0x0 active=0x0 edge=1 distctl=0x3` (**[O]** GIC state: INTID 251 enabled by the SYS_EVENT task, targeted at CPU 1, priority 0). Ticks 1..8 at 33.37 ms spacing, counter 1..8, `pending=0x2` right after each pulse; tick 100 at 31.837 s, tick 200 at 35.173 s, 254 ticks in 8.5 s.
- CP gates (plugin icounts, which are not machine icounts): `sys_ev_dispatch`, `sys_ev_notify`, `sys_ev_send`, `adf_cycle`, `adf_tick4`, `au_tick`, `avio_tick`, `glee_pw_proc` all **254** hits (one per tick, none doubled). `au_handler` 10 (counter x period product `au_cnt_a/b` 10 each), `au_cb_call` 1 at icount 6,013,402, `cb_A_thunk` 1, `bootcomp_A` 1, `bootcomp_A_66607c` 1; the HDMI frame arrives at 6,839,843 (`mode_chk r0 = 0`, `pend_fwd` 1: parked again); `glee_boot_step` and `glee_step_rec` 13 hits (steps 0..12), `cb_B_thunk` 1 at 7,667,032 (13th AVIO record), `bootcomp_B` 1; `ready_chk` hit 2 at 7,668,821 (`r14 = 0x2168F3`), `ready_pend r5 = 2`, `ready_drainpost` 1; `drain_entry` 1 at 8,274,774, `pend_drain2` 2 hits (8,275,002 and 8,303,954); `adf_audmon_call` 8,307,394, `adf_reply_snd` 8,334,636.
- This confirms the E9519/E9550 chain: AUDIOIP callback after 10 ticks (0.33 s), AVIO callback after 13 steps (0.43 s), mode 2 through the drain path, reply right after.
- AP gates: see section 0. AP UART: `[Icdt](946)pcidma_transfer_async_cb err(-1)` at 29.62 s, `pcie_set_link: current Link Speed does not match the target: ch=0, current=1, target=3` at 29.64, 30.65, 32.94, 32.95 s, `[UDTR_MEDIA] ...` (2 x), four more `pcidma_transfer_async_cb err(-1)` at 35.12..35.22 s (`ap/uart0.log` sha256 prefix `b2007c5113670b71`, 1224 bytes).

## 4. Failure of the first attempt (`e9551-r1`, preserved)

Binary `bins/mtg-e9551-d0c5c720`. The rung loaded (both machines at epoch 28500, `prelaunch`) and the harness sent `cont`; the CP QEMU died with SIGSEGV (`dmesg`: `segfault at 2b0 ... in qemu-system-aarch64`), the harness reported `unexpected harness error:` and quit. Cause **[I, from the faulting offset and the code]**: the run-state handler read the GIC distributor through `address_space_ldl_le`; the distributor read path uses `current_cpu`, which is NULL in the main-loop handler. **Tooling/model mistake, not a guest result;** this used the one allowed retry. Fix: set the edge flag directly in the GIC state (`GICState.irq_state[251].edge_trigger`), plus read-only GIC diagnostics in the log. The retry is `e9551-r2`. No guest instruction of the failed run counts as evidence.

## 5. Repeatability and limits

- Single run (owner rule), no repeat, no control run. The next agent's load of `e9551-e37000` (`--load-pair e9551-e37000`, option on, no rebind needed) is the check of the new rung.
- **[A]** 27 MHz clock, edge trigger, 1 ms (capped at half a period) pulse width, no acknowledge; the period itself is **[O]** register content times the **[A]** clock. If the real clock differs, the tick rate differs by the same factor (AUDIOIP would need 10 ticks either way; the 16/20 ms vs 33.4 ms question of E9550 section 4.2 remains **[U]**).
- The tick runs at a fixed 33.367 ms; format changes by the guest re-read the register at the next tick only. A video-timing format change in the window was not observed (`vt_wait`, `vt_apply` 0 hits).
- The `0x032F` content, the exact CP instruction that sets mode 2 in the drain path and the interplay with the earlier parked frame were not dereferenced; mode 2 is **[O]** through `mode_chk`.
- Rungs are 12.9 GB each (AP overlay 11 GB), larger than the 5.4 GB of `e9518-e28500`.

## 6. Next boundary

1. **AP Icdt PCIe DMA, bank A q=5 cmd `0x300` (first refusal after the pass) [O + I].** `a6700-pciedma: link REFUSE bank A q=5 cmd=0x300: q != 0: not pcie-if (A5/B3) (refused #3..#7)` (`sony-a6700.c` lines 13481 / 14766, the `why` string) five times in `ap/run.out`; each is followed by `[Icdt](946)pcidma_transfer_async_cb err(-1)` on the AP UART (29.62 s and 35.12..35.22 s). `#1/#2` and the 102 `pcie_set_link` errors belong to the cold run before the rung. Last UART line at 35.215 s, then silence until 37.0 s. The AP frame loop gates stop after plugin icount 569.2M (`D1_process_event 0x26D1584` last hit 569,238,642, `L6_tail` last 569,132,355), while `SW_entry/SW_r_rcv` continue to 3.5G: the main loop iteration that handles a type-5 event does not return **[I]**; whether it waits for the Icdt transfer is **[U]**. Arguments of the AP call and its PC are **[U]** (no AP gate on the Icdt module). Next step: decode the Icdt module call (`pcidma_transfer_async`) and the bank A q=5 contract, as an opt-in model.
2. `pcie_set_link ... current=1, target=3`: the co-sim option set does not include the AP machine's `pcie-link-gen3` (E9490 used it); four errors after the pass, effect on the above **[U]**.
3. AP `a6700-cp: unmodelled request dst=0x8285074f len=24 src=0x92850750` and `dst=0x81cf61cf len=56 src=0x90590818` (`no reply`, AP `run.out` lines 79 / 1684); same family as in E9518 (6 in the cold run); meaning **[U]**.
4. Rungs: frontier `e9551-e37000`, earlier `e9551-e36500`; `e9518-e28500` is kept (the repeat of this run needs it; it may be deleted by the orchestrator, 5.4 GB).

## 7. Files

`emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`, `tools/research/a6700_snapshot.py`, `tools/research/a6700_cosim_snapshot.py`, `tests/test_a6700_cosim_snapshot.py`, `docs/map/sources/qemu-a6700.toml` (E9551 in `records`, claims C8846..C8852; C8844/C8845 status updated), this record; git-ignored: `artifacts/a6700-boot/gates/e9551_cp_gates.txt`, `artifacts/a6700-boot/analysis/notes/e9551/`, `artifacts/a6700-boot/plugins/mtg-e9551-*`, rungs `artifacts/a6700-boot/snapshots/cosim/e9551-e36500|e37000`, `~/qemu-a6700-build/bins/mtg-e9551-{d0c5c720,1853a081}`.
