# E9789 — the front-media contract fires and the board daemon init runs, but the monitor task 0xBFC908 is never scheduled; the vtable-slot-1 creator stays the single link

- Date: 2026-12-11
- Round: E9789 (F31-H23: co-sim model contract implementation + finding run)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, progressed)
- Labels: [O] observed, [I] inference, [A] contract/model assumption
- Inputs: emulators commit `1aadf24` (`hw/arm/sony-a6700-cp.c`, property
  `cp-front-media`); harness `tools/research/a6700_gate_run.py` (`--sd-card` also
  passes `cp-front-media=16000`); QBIN build `fm-e9789`
  (`/home/simon/qemu-a6700-build/fm-e9789/qemu-11.1.4/build/qemu-system-aarch64`,
  sha256 c859537b1bd7ac45); run `e9789-c1` (preset `e9772-head`, fixture
  `e9783-ilce6700-sd.raw`, gates `e9789_cp_gates.txt`, epoch 34800, 377 s,
  `--trace cp`); `cpapp-b.bin` statics (`a6700_refs`, `a6700_disasm`, Ghidra MCP
  read-only v7); trace readers `e9789_cov_probe.py`, `e9789_rbw_probe.py`,
  `e9789_edges_probe.py` (notes/e9773/scripts).

## 1. The model contract (emulators 1aadf24) [A]

New CP machine property `cp-front-media` (uint32 ms, 0 = off). At fire time the
machine writes the bytes a hardware input writer would leave — [A] because the
real setter/writer is still [U] (E9788):

- slot 6 (array 0x16B2150, entry 6): `0x16B21B0 = 1` (pending),
  `0x16B21B3 = 1` (route-B guard, E9788 +3 contract), `0x16B21BD = 1` (event state);
- route-B buffer `0x10BA3C0..C3 = {02 00 02 00}` (EnFlag RM2, rm1, rm2
  port_state 1, rm3 — E9453 field names, the same values as the AP stand-in);
- `error_printf` receipt naming the firmware path
  `0xBFC908 -> 0xBFC644 -> 0xBFABAA -> 0xBFACAC -> AP qid 0x8028017C`.

From there the chain is real firmware only; no AP-side behaviour is fabricated.
Harness: `--sd-card` adds `cp-front-media=16000` to the CP machine options
(card-present = default semantics; explicit `--cp-opt` wins).

## 2. [O] Run e9789-c1: the contract fires; the consumer chain never runs

- **Receipt** in `/home/simon/a6700-runs/e9789-c1/cp/stderr.log`: the contract
  line appears (slot 6 armed, media fields written).
- **Coverage** (`cov.bin`, 120370 records, helper `e9789_cov_probe.py`):
  - executed: `Board_Config_Load 0xBF17DE` x1 (ic 164608861),
    `Board_Services_Register 0xBF2288` x1 (ic 164832857),
    `Board_Event_Post 0xBF2A46` x12 (ic 164599991..172932992 — boot window);
  - **no executed block covers**: `Board_Monitor_Task 0xBFC908`,
    `Board_Dispatch_Route_A 0xBFC306`, `Board_Dispatch_Route_B 0xBFC644`,
    `Board_Input_Scan 0x58C2B0`, `Front_Media_Event_Handler 0xBFABAA`,
    `Front_Media_Notify_Send 0xBFACAC`.
- **PC gates**: all 4 E9789 gates zero hits; positive control
  `ctl_cp_sys_ev_notify` 6198 hits (epoch rate 10.84 ms, 34800 epochs in 377 s).
- **AP uart**: reached the `/ #` prompt; no "First Event From Front" (expected —
  the CP never sends).
- **Observation gap (not a failure proof)**: the RAM watch recorded zero entries
  on 0x16B21B0../0x10BA3C0.. (`rbw.bin`, 126943 v1 records). The contract writes
  via `address_space_rw`, which bypasses the plugin's TB memory hooks — the watch
  cannot see contract writes by construction. Both addresses are inside mapped
  cp.dram `[0, 0x10000000)` (sony-a6700-cp.c cp_ram table).
  **Corrected by E9792**: the watch stream is `watch.bin` (WatchRec 48 B), not
  `rbw.bin` (RbwRec 32 B read-before-write table). The e9789-c1 `watch.bin`
  holds 2 firmware records at 0x16B21B0 (zeroing ic 11350601, template install
  ic 165006001); the contract's `address_space_rw` writes still bypass the TB
  hooks, so the gap stands but the file reference and record count were wrong.

## 3. [O] Statics: who could schedule the monitor task

- Sole caller of `Board_Dispatch_Route_B 0xBFC644` = `Board_Monitor_Task`
  (a6700_refs: 1 direct call at 0xBFC956) — E9787's dispatch-only-via-monitor
  reading holds; there is no second entry to the pair table.
- `0xBFC909` has **no direct call, no constant construction, one pointer word**:
  vtable `0xE82790` slot 1 (interface-style table, "no RTTI: may be instruction
  bytes"). The task body is reached through an instantiated object, not a
  registered function pointer.
- The board daemon init is `0x58CA84`: posts `(2,0,0x1D,0x9F)`, calls
  `0x58BBF0(0,&0x50)`, `Board_Config_Load 0xBF17DE`, `0x58C9C8`, `0xBFD84E`,
  `0x58C8A4`, `Board_Services_Register 0xBF2288`, `0xBFCE40`, `0xBFB6BC`,
  `0xBFDB40`, **`blx #0x58FD38`**, `0xBFD6EE`, `0xBFDABE`, posts
  `(2,0,0x1D,0xA0)`, tail-calls `0x58BBF0(1,&0x50)`. The init demonstrably ran
  (coverage receipts above), so the `blx` executed too.
- `0x58FD38` is an undecodable code+data mix (capstone and a6700_disasm both
  stop after the first literal load; Ghidra has no function there). It is the
  task-creation candidate; the interface-query region around 0x58FD94/0x58FE8C
  reads the 0xE82790 table (`ldr r0,[r1,r0,lsl#2]`, vcall form).

## 4. Verdict and the single remaining link

The contract works as designed (receipt, RAM writes into mapped DRAM, no
fabricated AP behaviour). The chain stops one level earlier than the contract
assumed: **the board monitor task body is never scheduled in the co-sim boot**
even though the daemon init runs to completion. E9788's "arming setter + input
writer" [U] is superseded by a nearer one:

- **[U] (F31-H23): what creates/schedules `Board_Monitor_Task`** (interface
  vtable slot 1 of the board object)? Candidates: (a) the task is created
  suspended and only resumed by a message/enable the co-sim AP never sends;
  (b) creation is gated by a board-capability flag read inside the opaque
  0x58FD38 region. Next probe: gate the interface-query region (0x58FD94 /
  0x58FEA8) at boot, or trace which object instance owns vtable 0xE82790.

## 5. Repeatability

- Build: `sh emulators/qemu-a6700/build_qemu.sh /home/simon/qemu-a6700-build/q11.1.4/qemu-11.1.4 /home/simon/qemu-a6700-build/fm-e9789`.
- Run: `artifacts/a6700-boot/analysis/notes/e9773/scripts/e9789_c1_run.sh`
  (preset e9772-head, fixture e9783-ilce6700-sd.raw, gates e9789_cp_gates.txt,
  watches 0x16B21B3+1 / 0x10BA3C0+4, `--until-hit E9789_NOTIFY_SEND`, epoch 34800).
- Trace readers: `e9789_cov_probe.py`, `e9789_rbw_probe.py`, `e9789_edges_probe.py`.
- Layout note: the fm-e9789 binary carries the pre-existing `cp-lens-detect-open`
  option (upstream merge); pinned rung e9772c still loads verified.

## Addendum (E9792, 2026-12-11)

The watch-stream file reference in section 2 is corrected in place above: the
watch data lives in `watch.bin`, and it contains 2 firmware records at
0x16B21B0 (zeroing pass `FUN_00612940` ic 11350601; template install
`FUN_00BFC9B8`→memcpy ic 165006001). The E9789 verdict (contract fires, daemon
init runs, monitor never scheduled) is unaffected — the contract's own
`address_space_rw` writes bypass the TB hooks either way. See E9792 section 4.