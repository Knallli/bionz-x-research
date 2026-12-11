# E9792 — the input state writer is resolved: the board daemon installs the arrays from firmware templates, and the watch stream lives in watch.bin

- Date: 2026-12-11
- Round: E9792 (F31-H23: the E9788 input-state-writer [U])
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, progressed)
- Labels: [O] observed, [I] inference, [U] unknown
- Inputs: finding run `e9792-c1` (34800 epochs, 388 s, QBIN `fm-e9789` sha
  `c859537b1bd7ac45`; watch `cp:0x16B2570+0x1D0:w`; gates
  `artifacts/a6700-boot/gates/e9792_cp_gates.txt`; script
  `artifacts/a6700-boot/analysis/notes/e9773/scripts/e9792_c1_run.sh`),
  offline readers `e9792_watch_probe.py` / `e9792_cov_window.py` /
  `e9792_edges_caller.py`, statics (`a6700_refs who`, Ghidra MCP read-only v7
  on 0xBFC9B8, 0xBFBD54, 0xBFCE40, 0x612240, 0x612940).

## 1. [O] Run receipts

- Gates: `E9792_ENABLE_SET 0xBFCADE`, `E9792_FLAG_SET 0xBFCB34`,
  `E9792_ACTIVE_SEARCH 0xBFCB6C`, `E9792_MONITOR_TASK 0xBFC908` — **zero hits
  over 34800 epochs**; `E9792_DAEMON_TASK 0x58FD94` ×1; positive control
  `ctl_cp_sys_ev_notify` 6198. The setter family and the monitor never run in
  the co-sim boot (consistent with E9790/E9791: no wake).
- `watch.bin`: 174 records, **all stores, all inside the input array**
  (records 0..173; two writer clusters):
  - early zeroing pass: PC `0x612988..0x6129BC` (`FUN_00612940`, no callees —
    a standalone zeroing routine), ic 11350727..11350745, entries 00..~30,
    value 0.
  - main install: PC `0x612274`/`0x61227C`/`0x612290` — **inside memcpy
    `FUN_00612240`** (1943 callers), ic 165006212..165006297, entries 00..57,
    +0 word and +4 word stores.
- Coverage window filter (functions executed at ic 165006100..165006400 with
  count <= 60): `0xBFC9D4` (in `FUN_00BFC9B8`, ic 165006195 — 17 ic before the
  first store), `0xBFBD54/6C/7E/DD6` (ic 165006313..165006389), `0xBFC9EC`,
  `0xBFCE5E`.

## 2. [O] The writer chain — template install by the board daemon

- `FUN_00BFC9B8` (contains 0xBFC9D4; executed ic 165006195):
  `memcpy(0x16B2150, 0xCE0E80, 0x420)` = slot-array template, and
  `memcpy(0x16B2570, 0xCE12A0, 0x1D0)` = input-record template. Sole caller:
  `FUN_00BFCE40`.
- `FUN_00BFCE40` (contains 0xBFCE5E): sole caller
  **`Board_Daemon_Init 0x58CA84`** (bl at 0x58CABE). It calls 0xBFC9B8 then
  `FUN_00BFBD54`.
- `FUN_00BFBD54` (executed ic 165006313..165006389): post-install commit —
  0x100-byte copy to `0x19D71E4`, XOR checksum family over `0x16B1FF0..FF8`,
  ExtFlMeterFeetDisp/ExtFlBacklight reads via `0xBCCB2E`/`0xBCCC92` into
  `0x19D71E8/EC`.
- **Template contents** (image bytes at 0xCE12A0): only 4 non-zero input
  entries — 00 = `00 01 00 01` (+1 clear-gate, +3 operating-gate), 11, 13 and
  **50** = `01 01 00 00` (+0 state, +1 clear-gate). Entry 50 = 0x32 = the
  GPIO port-1 input from the checkpoint. Slot-array template 0xCE0E80: 63 of
  0x84 entries non-zero.
- **The watch values match the template byte-exact** (entry 00 = 0x01000100
  little-endian = `00 01 00 01`; entries 11/13 = 0x00000101 = `01 01 00 00`).

## 3. Verdict on the E9788 [U]

The input state (+0) is **not hardware-written at boot** — the board daemon
installs both RAM tables from firmware image templates. The runtime writer
(setter family `0xBFCADE`/`0xBFCB34`, hardware ISR path if any) stays [U],
sharply scoped: zero calls over 34800 epochs and no other stores observed.
The boot-time writer question is closed; the co-sim boot therefore starts with
entries 11/13/50 state=1 armed by template — the input array is not empty at
boot, which the E9788 reading ("array starts zeroed") did not capture.

## 4. Correction to E9789/E9790 (in place, cited)

The watch stream is **`watch.bin`** (WatchRec 48 B: range u32, flags u32,
addr/pc/value/ic/proc u64), not `rbw.bin` (RbwRec 32 B, the read-before-write
table). E9789/E9790 cited "rbw.bin: zero records on contract addresses". The
e9789-c1 `watch.bin` holds **2 firmware records** at 0x16B21B0 (zeroing ic
11350601 PC 0x612994; template install ic 165006001 PC 0x612274) — the
contract's `address_space_rw` writes still bypass the plugin TB hooks, so the
observation gap stands, but the file reference and the record count were
wrong. Corrected in the E9789 record.

## 5. Repeatability

- Run: `bash artifacts/a6700-boot/analysis/notes/e9773/scripts/e9792_c1_run.sh`
  (WSL). Readers: `e9792_watch_probe.py <run>/cp/trace/watch.bin`,
  `e9792_cov_window.py <run>/cp/trace/cov.bin`.
- Plugin format source: `emulators/qemu-a6700/tools/window_trace.c`
  (WatchRec/RbwRec/CovRec/EdgeRec layouts).