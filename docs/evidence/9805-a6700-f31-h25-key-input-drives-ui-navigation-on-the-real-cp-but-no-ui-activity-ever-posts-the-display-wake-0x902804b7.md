# E9805 — F31-H25: key input drives UI navigation on the real CP (drive-mode menu opens, the E9450 behaviour, no stand-in) yet no UI activity ever posts the display wake 0x902804B7; the whole UI stack is queue-parked and the wake producer stays unnamed

Record: E9805 (2026-12-12). Round E9805 of the a6700 frontier chain, row F31-H25
(`docs/a6700-cp/frontier/F31.toml`, opened by E9804 at playbook section 2c item 3). Input: the
E9804 probe result (the wake chain is dormant end to end; the poke anchor is unreachable) and the
owner framing in `docs/a6700-cp/NEXT_SESSION.md` "Current frame-path blocker".

**Run kind:** a COLD gated run with the opt-in synthetic input `ap-keys` (E9448 machine feature:
an ADC/GPIO key-level schedule; a peripheral input source, not a canned reply, never default-on).
The run is a probe-lineage diagnostic: what it shows is a lead for the model, never a hardware
claim, and a negative here does not prove the absence of the wake on real hardware.

## 1. Inputs and identities

- Rung attempt `e9772c-e36004` (preset `e9772-head`, binary `lensdet-1521a1ee`, sha256
  `1521a1ee...e0ccb74`) warm-fork was REFUSED by the pair-identity fence: adding the param-group
  machine option `ap-keys` changes ap_args/machine_opts (P-004 waives diagnostic-group options
  only). Receipt kept: `/home/simon/a6700-runs/gate-e9805-apkeys-c1*` (refused, no guest run).
- Run `gate-e9805-apkeys-c2`: cold (no rung), preset `e9772-head`, epochs 1..60000 in 510.1 s
  wall, verdict peer-stop at the harness window end (normal); doorbells bell_in/out 6128/6128,
  `bell_out_dropped 0`. Option check verified on the QEMU command lines: AP carries
  `ap-keys=/mnt/c/.../artifacts/a6700-boot/keys/ap-keys-m0.txt`, CP the preset options.
- Schedule `artifacts/a6700-boot/keys/ap-keys-m0.txt` (E9448): enter press 40000 ms, then
  left/down/up/enter/right/down/enter/custom/down/enter/up/enter presses through 128300 (guest
  ms). Presses inside the 60 s window: 40000 enter, 48000 left, 56000 down.
- CP gates: `artifacts/a6700-boot/gates/e9804_probe_gates.txt` (E9804 wake chain, log-only, no
  poke). AP gates: `artifacts/a6700-boot/gates/e9805_ap_gates.txt` (built this round: the
  E9767/E9771 user-lib osal gates with `deref=x1:48` + the E9771 kernel `K_` osal_uipc gates;
  duplicates dropped, names unique). Kernel base 0xffffff80005c9000 verified against this
  lineage's module list (`a6700-ap-tasks --modules`).

## 2. Observations

[O] CP wake-chain gates: `E9804_WAKE_POLL 0x731962` hits=1 (icount 357408665, boot phase),
`E9804_WAKE_PRODUCER 0x73218C` hits=1 (icount 169131631, boot), `E9804_DAEMON_TASK 0x58FD94`
hits=1 (icount 172748350 - the single boot cycle of E9790), `E9804_MONITOR_TASK 0xBFC908`
hits=0; control `ctl_cp_sys_ev_notify` 10731 hits across the run. After boot the wake chain
never executes again.

[O] AP osal gates (91503 log lines): user `E9767_AP_OSAL_SND` 24575 hits,
`E9771_AP_OSAL_SND_SYNC_DIRECT` 34613, kernel `E9771_K_OSAL_SND` 82749 hits through icount
~29.9e9 (epoch ~53-60 s) - the AP keeps sending late in the window. Destination distribution
(kernel send x0): `0x8f013a` x3330 (AP-local report queue, E9800), `0x910043` x908,
`0x80916000` x781, `0x80c2019f` x146 (CP SYSV time-stamp queue, E9771), `0x807a0020` x24
(InfraInput, E9448). The only `0x9028xxxx` destination in the whole run is `0x902808ad` (the
av-cam CP relay of E9780, one send, x30=0xffffffc0012fb30c in av-cam space). **No send to
`0x902804b7` at any point.**

[O] Keys demonstrably reach the UI: `ap/uart0.log` screen transitions `scr0039_boot -> rep_boot`,
`rep_boot -> rep_shooting`, `rep_boot -> dlg_etc019` (NTSC notice), `rep_shooting ->
scr0132_0001`, and `scr0132_0001 -> scr7036_0009` - LEFT opens the drive-mode menu, the E9450
navigation behaviour, on this lineage with the REAL CP and no stand-in. ENTER at 40000 dismisses
the notice; input.ko sends to InfraInput (x30=0xffffff80006403e4 inside input.ko
0xffffff800063F000..0x64A000).

[O] Wait-state picture on the rung (`a6700-ap-tasks --pid 505 --threads`, E9805 §1-§2): im.elf
carries ~1100 threads; every UI thread parks in `osal_rcv_msg_tmo` (via the osal_uipc ioctl,
kernel PC chain 0x5CD3CC < 0x5CA034 < 0x5C9584), a futex wait, or a driver read - nothing spins,
no retry loop. Typed decode (Ghidra `osal_uipc.ko`, read-only, closed without save): the ioctl
wait frame 0x5CA034 is the return address of `bl osal_rcv_msg_tmo` (Ghidra 0x101058 -> 0x1041c0;
calibration: osal_rcv_msg_tmo Ghidra 0x1041c0 = runtime offset 0x4198 per E9771, so runtime =
Ghidra - 0x28). The module list (49 modules incl. osal_uipc 0x5C9000, input 0x63F000, pcie_if
0x5E3000, liro 0xBEA000) and the maps file were written to /tmp/e9805_maps.txt.

## 3. Inference

[I] The co-sim AP UI stack is initialised, idle-parked and REACTIVE: key input drives navigation
on the real CP, yet key-driven UI activity does not produce a display-update request to the CP
wake queue `0x902804B7`. The wake producer is therefore not "the UI reacting to keys" in this
stack state. The specific wait naming the row: the whole stack parks on queue/futex waits fed by
external events; the missing driver for the wake is not input events.

[I] Remaining producer candidates (unchanged by this round, sharpened): (a) the sub-micro
ObjPower producer class (L3 lineage; not connected to co-sim by design), (b) a UI operation not
reached here (liveview start / playback - the E9451/E9452 menu/play lineage needed the
`cp-front-key` stand-in and the [A] key overlay, so playback state is reachable only with those
opt-ins), (c) a run-time-config qid this lineage's configuration does not carry.

## 4. Assumptions, failures, limits

- The c1 warm fork was refused by the identity fence and is kept as the failed receipt; the cold
  c2 route avoids the fence by design (no rung identity).
- `ap-keys` classification depends on the Backup key table; on this lineage (ms-lg + caminit
  overlay) the E9448 map-A bands classified correctly (screen transitions prove it).
- The run is a synthetic-input diagnostic (lead); a negative result does not prove the absence
  of the wake on hardware. No value was forced; no gate byte was poked.
- [U] Which UI operation (if any) posts `0x902804B7` on real hardware is not decidable from the
  repository inputs: the E9800-E9802 statics are negative and this run is negative for the
  key-navigation state. The row's boundary is extended, not closed.

## 5. Repeatability

Command (WSL, repo root): `python3 -m tools.research.a6700_gate_run --preset e9772-head --cold
<F31-H25 reason> --gates-cp artifacts/a6700-boot/gates/e9804_probe_gates.txt --gates-ap
artifacts/a6700-boot/gates/e9805_ap_gates.txt --ap-opt
ap-keys=/mnt/c/Users/rahns/Dev/AlphaPrism/prism-research/artifacts/a6700-boot/keys/ap-keys-m0.txt
--epoch 60000 --max-wall 1800 --name e9805-apkeys-c2`. Working notes:
`artifacts/a6700-boot/analysis/notes/e9805/notes.md` (§1-§6); run logs beside it.