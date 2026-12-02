# E9428 - ILCE-6700 CP (M4/M8): Backup map-A rebuild, `cp-dma330` and `adam-stub` (E9423 section 5); after six cycles the standalone CP boots the Adam loader through the real DMA330 path and waits at G8 (`adam_app.bin` LoadFile) for the AP file service

Date: 2026-12-02. Scope: E9423 section 6 steps 1-8, then the owner's mandate "own the Adam boot loop until G8 or a hard
boundary" (decode, opt-in fix, incremental rc4 build, one run per cycle). Labels: **[O]** observed, **[I]** inference,
**[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 0. Answer

1. **Boundary reached [O, run `adam-r8`].** With the rebuilt Backup (map A from map B, [A]), `cp-dma330` and `adam-stub`, the
   standalone config-E CP runs these gates in order on vcpu 1:
   - G2: P8.4 SET; P9.7 rises after 1 ms [A]; P9.4 = 1 [A].
   - `OctalSPI_Adam_hw_init` succeeds; the AOSPI task starts (`0x01A1248A = 1`).
   - G3, G4, then G5: the loader DMA runs through QEMU pl330 into the Adam window, then the DMA callback `0x153E18` and the
     `twai_flg` return.
   - G6a: the four security words. G6b: entry `0x0FEC0000`.
   - G7: parameter block 1 `0x0FE0A300` (0x200 B), boot request 1, parameter block 2.
   - G8: entry `0x1541B4`, then the LoadFile reply wait `0x62BE40`.

   After that all four CPUs idle (`0x5E94F8`) to the budget end (300 s guest, runctl verdict `budget`). The state word
   `0x010BC9EC` stays 1 (no failure code).

   **The loader bytes Adam receives hash to `6652725601dc…`, exactly the loader body of the CP image** (VA `0xC2EA20`,
   `0x1AB68` B) [O]. The next step, G8 (the AP file service answering `/system/adam_app.bin`, queue `0x80BD017A`), needs a
   co-sim. That is the mandate's hard boundary.
2. **Contract fixes found on the way** (each decoded, opt-in, one run each):
   - **(a) Input [A].** Map-A rebuild (E9423 items 1-2), confirmed in the run: the pins reach the GPIO block and G3 passes.
   - **(b) Drive register.** Adam `0x01010C50` is a write-only drive register. hw_init writes it at `0x15FC04`;
     `param_2 < 1<<22`; error string "DRIVE Change".
   - **(c) RDID capture window.** Without one, the calibration counter `r6` (+2 per pass, `lsls r0,r6,#0x18; beq`) wraps to
     0 when all 256 delays pass, giving CalibrateRx error 7. hw_init then fails, `sys_adam_ospi_initialize` (`0x161F3C`)
     returns `0x18` without starting the AOSPI task, and the G5 send `0x16294C` fails. The stub now answers RDID only for
     `+0xB4[6:0]` in `0x20..0x3F` [A].
3. **Not reached in a standalone run:** G11..G17 and `ADAM_READY`. They follow G8 in code order (`0x154332..`). The status
   script and the CRC accumulator were not exercised. **[O-neg]** The boot transfers G5/G7 issued no STIG `0x72`/`0x65`
   (no CRC check), which settles the E9423 4.4 [U] for G5/G7.
4. **Tool generalised (M6a request).**
   - `make-mapb --ids adam,0x01250003[,…]` rebuilds map A for any listed map-B ids:
     `Backup-caminit-overlay-6c7b-mapB-mapAfix.bin`, SHA-256
     `69e7eea2308ddb8e9d055b177ed449226f986dabe1d25f4bd70a43c9da4cecc3`, [A].
   - `list-missing` reports every map-B item map A lacks: **5,405** in the config-E Backup (5,106 with no map-A record,
     299 with the all-ones sentinel); per-module counts are in section 7.
   - The Adam runs used the earlier Adam-only file `fe17d65b…`.

## 1. Inputs and tool identities

| Input / tool | Identity |
| --- | --- |
| CP image | `artifacts/a6700-boot/cp-fw/cpapp-b.bin`, `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559` |
| Config-E Backup (input, unchanged) | `analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin`, `3b6c1c4dcc8ddb91b30df25462bed182bd17bc2eb7bec3aa2cf50944b77d729e` |
| **Adam Backup ([A], used by every run)** | `analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB-adam.bin`, `fe17d65bfb4c8dfe0ea9b926b1a11d30dad5543c9e2a449880766093aaa62051` (`make-adam`) |
| **General Backup ([A], for M6a, unrun here)** | `analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB-mapAfix.bin`, `69e7eea2308ddb8e9d055b177ed449226f986dabe1d25f4bd70a43c9da4cecc3` (`make-mapb --ids adam,0x01250003`) |
| Missing-item list | `analysis/caminit-overlay/mapb-missing-from-mapA-configE.txt`, SHA-256 `5c689348515dbcae…` |
| Status script ([A]) | `analysis/adam-stub/adam-status-g11-g17.txt`, `ae816d934734963ecbd162bb1c5bc563e408752e8aa43aa8a6cac6b3d9471dc8` (G11 -> 0 after 2 polls, G17 -> 3); loaded, never read |
| QEMU binaries (rc4, incremental) | `bins/adam-3d8363e7` (initial), `bins/adam-93b23dcf` (+ drive register), **`bins/adam-4ae933e1` (+ RDID window; run of record)**; plugins copied to `artifacts/a6700-boot/plugins/<id>/` (`libpc_gate_trace.dylib` `5c38f0b1…` unchanged) |
| Gate files | `artifacts/a6700-boot/gates/e9428_adam_gates.txt` (`e93b8dbc…`), `_v2` (`4b9e27aa…`), `_v3` (`83eb5667…`), `_v4` (`d3a4d638…`, run of record) |
| Cycle driver | `analysis/adam-stub/run_adam_cycle.sh` (`0b2410cc…`) |
| Loader body (reference) | VA `0xC2EA20`, `0x1AB68` B: `6652725601dc049696e32fafade1499d7e635859188a10e64d6e8abeccee65ab`; package incl. header `a97180d9…` (E9423) |
| Static tools | `a6700_disasm` (Capstone), `cp_volume`, `ghidra-cp` (read-only `get_functions`: decompile and callers of `0x15F854`, `0x161F3C`, `0x1600D8`) |

## 2. Backup tool (`tools/research/a6700_cp_backup_overlay.py`)

- **BK4 layout [O]:** `+0x18` is the 32-aligned, zero-padded record-array end; `+0x1C` is the payload byte count; the span is
  `round4k(+0x18 + +0x1C)`. The tail is zero.
- **`make-adam`:**
  - Six pin ids are patched in place (`ffffffff` -> `08/04/09/07/09/04`).
  - The map-B record runs of `0x2F0`/`0x2F1`/`0x30C` are appended: 21 records, 14 of them absent words.
  - The map-B payload span is copied verbatim; shift `0x80`; span `0xE4000` and block 1 unchanged.
- **`make-mapb`:** classes are sentinel -> in place, absent word -> repoint, no record -> module run relocated to the
  array end. A differing non-sentinel map-A value refuses.
- **Common to both:**
  - `+0x20` is kept (no reader, E9233 [O-neg]).
  - Every rebuild checks the rebased records, the bytes outside block 0, and that each id now equals map B.
  - [A]: no payload holds a block-relative offset.
- **Tests:** `tests/test_a6700_cp_backup_adam.py`, synthetic two-block volume. They cover both modes, `list-missing`,
  refusals, the CLI, the status-script parser and the runner options.
- `venv/bin/python -m unittest tests.test_a6700_cp_backup_adam tests.test_a6700_cp_backup_overlay tests.test_a6700_cp_run -q`:
  **84 OK (4 skipped)**.

## 3. Machine contract (`emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`, all default off)

### `cp-dma330=on`

- **Device:** QEMU `pl330` x2 (the AP's DMA330 pattern), using the CP system address space (VA = PA [A]).
- **IRQs:** event n -> INTID `0x138+n` / `0x159+n`; abort -> `0x158` / `0x179` [O image INTNO table; the ISR `0xBD98FC`
  tests INT_EVENT_RIS bit n, and the manager entry reads FSRC].
- **Configuration:** the driver uses only DSR, INTEN, DBGSTATUS/DBGINST0/1/DBGCMD (DMAGO `0xA2`, ns = 1),
  INT_EVENT_RIS/INTCLR/FSRC, with no CR0..CRD read [O-neg].
- **Other:** `0xF1058000..0xF1059FFF` channel config is storage [A]. It replaces `cp-dma-window`.

### `adam-stub=on`

Requires `cp-ospi-model`, `cp-ospi-flash` and `cp-dma330`. Properties: `adam-stub-status=<path>`,
`adam-stub-rdy-ns` (default 1 ms [A]).

- **GPIO:**
  - `reset-high=9.4`.
  - P8.4 0->1 schedules P9.7 = 1; 1->0 drops it.
- **STIG:**
  - `0x72` writes config register `0x100` (arms the CRC-32).
  - `0x65` reads config register `0x200` (returns ~crc).
  - The extension byte `+0xE0[7:0]` must be `~op` [O `0x160E80..`, `0x160CD4..`].
  - RDSR -> 0.
  - **RDID -> `0x003A80C2` only for `+0xB4[6:0]` in `0x20..0x3F` [A], else 0 (cycle 6).**
- **Window `0xD4000000..0xDBFFFFFF`:**
  - Translation and bank register as in E9423 4.2. The CPU-write translation at `0x1600D8` was re-read and matches.
  - Writes only while `+0x08[7:0] == 0x12`.
  - Write regions: loader, app, param `0x0FE0A300..0x0FE0A6FF`, trace, NB, register page.
  - **Adam `0x01010C50` drive register: 4-byte write, value < `1<<22` (cycle 3).**
  - Reads: `0x0101B000`/`0x0101B004` only.
- **Register page:**
  - Boot request: value 0, at most 2.
  - Entry: `0x0FEC0000` / `0x0FE10000`, exact.
  - The four security words: exact.
  - Status: only from the [A] script.
  - On each boot request, the per-region SHA-256 is logged.
- **Refusal:** `adam-stub: REFUSE <what> pc= adam= val=` -> `cp_unmapped` -> runctl `adam-refuse`.
- **Snapshot:** blob `cp-adam` plus 2 MiB and 40 MiB buffers plus the BOOT_RDY timer (`a6700-snap.h`).

**Runner (`tools/research/a6700_cp_run.py`):** `--cp-dma330`, `--adam-stub`, `--adam-stub-status` (validated by `parse_adam_status`,
SHA-256 in `summary.json`), `adam_refuse` / verdict `adam-refuse`.

## 4. Cycles (one run each)

Every run is standalone config E (E9398 section 6) with the Adam Backup, `--cp-dma330 --adam-stub --adam-stub-status`, the
PC sampler and probes, a gate file, `--until adam_ready --idle 0`, cold (no CP ladder; "new CP devices change identity").
From `adam-r2` on, runs used `--no-icount`.

| Run | QEMU | Gates | Verdict | Observation | Cause and action |
| --- | --- | --- | --- | --- | --- |
| `adam-r1` (failed receipt) | 3d8363e7 | v1 | stopped by SIGTERM at 45 s guest | under the runctl default icount, cores 1..3 stay in the loader pen `0xFE0494CC`; core 0 waits in the step barrier `0x6079F0` (`[0x019E9614] = 1`) from 0.5 s, the E9244 one-core state | run-mode problem before any Adam code; cause [U]; rerun with `--no-icount` (MTTCG, the E9398 timing) |
| `adam-r2` | 3d8363e7 | v1 | `fault` 9.266 s | G0, G2a (stub `P8.4 1`, PC `0xBDAC16`), G2b, vcpu 1 in the G2c poll; stop on gate `cp_fault_store` 0x44C536 | **false-positive gate:** FUN_0044C4D0's success path (`0x44C53E` -> `0x44C52E`) executes the same `str r1,[r0]`; failure-only entry is `0x44C52C`; gates v2 |
| `adam-r3` | 3d8363e7 | v2 | `refused` 12.015 s | P9.7 rises 1 ms after P8.4; `REFUSE write address pc=0x001601ca adam=0x01010c50 val=0x003fffff` | hw_init `0x15FC04` -> `0x1600D8(0x01010C50, param_2)`; contract fix (b) |
| `adam-r4` | 93b23dcf | v2 | `reached` (gate `adam_ready` 0x1548EC) | drive write accepted, RDSR + RDID sweep, G3, G4, G5 call, then `0x1548EC` (the end routine, also on failure); no window write | instrument next |
| `adam-r5` | 93b23dcf | v3 (`regs=`) | `reached` 8.80 s | G5 -> `clr_flg` -> send returns -> `g5_ret` without `twai_flg`: the AOSPI send `0x16294C` failed | send needs `[0x01A1248A] != 0`, set only by `sys_adam_ospi_initialize` `0x161F3C` on success. The plugin's AArch32 `regs=` dumps read "unreadable" (tooling gap) |
| `adam-r7` | 93b23dcf | v4 (every `bl 0x15F810` in hw_init / init / RDSR) | `reached` 9.93 s | error chain `0x15FF22 -> 0x15FF34 -> 0x15FF4C -> 0x15FF5E` (CalibrateRx, PHY_Init, PhyInit, FrequencyChange), then `0x161F5A` (init error, return `0x18`) | the chain starts at `0x15FF0C` (pass count low byte 0); contract fix (c) |
| **`adam-r8`** (record) | **4ae933e1** | v4 | `budget` 300.000 s (runctl.jsonl) | see section 5 | boundary reached |

`adam-r6` is a failed tooling receipt: 122 gates exceeded the plugin's limit of 64 and QEMU exited at 0.3 s. The gate file
was trimmed to v4.

## 5. Run of record `adam-r8`

**Stub log [O]:**
- P8.4 1 at `0xBDAC16`; P9.7 1 after 1 ms; drive `0x3FFFFF`; RDSR (ext `0xFA`).
- RDID: 0 at delays 0x00/0x40/0x60, `0x3A80C2` at 0x20 (both halves); final RDSR at delay `0x30` (the CP's chosen centre).
- Loader writes from PC `0xBD9C1A` (the pl330 run inside the DBGCMD write); RDSR after each CPU write.
- `security[0..3] ok`; `entry <- 0x0fec0000`; `boot 1 entry=0x0fec0000`.
- `region loader len=0x1ab68 sha256=6652725601dc…` (equals the image loader body).
- `region param adam=0x0fe0a300 len=0x200 sha256=403def98af30924ab8ccc1b8d206cad2d81eb31a9909c1c7a3a33d8397b4f4a6`.
- No REFUSE, no STIG `0x72`/`0x65`.

**Gate hits [O]:**

| Gate | Site | Hit |
| --- | --- | --- |
| G2a, G2b | `0x153ECA`, `0x153ED0` | 1 each |
| hw_init return, check, AOSPI start | `0x161F4A`, `0x161F50`, `0x162066` | 1 each (no `aerr_*` hit) |
| G3, G5 | `0x1540A2`, `0x15410A` | 1 each |
| DMA330 job | `0x572BFC` | 1 |
| G5 send / callback / `twai` / return | `0x153D52`, `0x153E18`, `0x153D70`, `0x15410E` | 1 each |
| G6b, G7 param 2 | `0x154132`, `0x1541AA` | 1 each |
| **G8 entry, LoadFile reply wait** | **`0x1541B4`, `0x62BE40`** | **1 each** |
| G11, G17, `ADAM_READY` (gate set v4 has none of G11/G17; `adam_ready` 0x1548EC) | - | 0 |

**Probes and end state:**
- `0x010BC9EC = 1`.
- `0x011E31AC = 1` (hw_init ok flag).
- Word `0x01A12488 = 0x00010000`, i.e. `0x01A1248A = 1`: AOSPI initialised, not latched busy.
- `0x016C08E4 = 0` (G5 status).
- At 299.66 s all four vcpus are halted in the idle loop `0x5E94F8`; machine verdict `budget` at 300000075000 ns.
- The runner hung after the verdict (no `summary.json`) and was ended with SIGTERM. The machine receipts (`runctl.jsonl`,
  `pc_gates.log`, `stderr.log`) are complete.

**[I]:** the sequencer task blocks in the LoadFile reply wait, and nothing else runs.

## 6. Observer status

- All cycles used the log-only gate plugin and the 0.5 s `cp-pc-sample` timer (an observer that can shift the schedule,
  E9358).
- No gdb, `-S`, single-stepping, `--trace-int` or HMP was used.
- The G8 stop is therefore [I] from gate hits plus all-idle vcpus at budget end, not an observer-free stop claim.

## 7. `list-missing` (config-E Backup, map B vs map A)

- **Total 5,405:** no-record 5,106, sentinel 299.
- **Modules (count):**

  0x3:53 0x6:27 0xb:4 0xd:81 0xe:9 0xf:52 0x17:24 0x58:320 0x59:29 0x5a:4 0x5d:63 0x5e:671 0x66:1600 0x69:756 0x76:1
  0x80:3 0x89:55 0x9a:13 0x9b:46 0x9c:3 0xa3:40 0xb5:1 0xb7:1 0xb8:2 0xb9:1 0xba:1 0xbb:3 0xbc:4 0xbf:5 0xd1:61 0xf9:238
  0xfa:67 0x101:119 0x109:1 0x10e:12 0x117:7 0x118:149 0x125:10 0x12f:33 0x133:164 0x134:1 0x136:48 0x13b:2 0x152:2
  0x165:3 0x167:13 0x16c:24 0x16d:45 0x185:6 0x186:3 0x197:108 0x198:45 0x1dc:6 0x212:4 0x222:11 0x27d:3 0x284:21
  0x29a:32 0x29c:1 0x2a2:4 0x2a3:119 0x2a4:19 0x2a5:12 0x2a6:30 0x2b1:20 0x2bb:20 0x2c8:3 0x2c9:4 0x2cc:42 0x2d0:14
  0x2f0:1 0x2f1:5.
- Only listed ids that a decoded reader needs should be carried over. A blanket copy would assert 5,405 [A] values at once.

## 8. Corrections

- **Gate `cp_fault_store abs 44c536 stop=fault` (`gates/rc_cp_fault.txt`):** not a fault discriminator once item
  `0xFA006C` resolves (config E onward). Use `0x44C52C`. Config-D receipts stay valid.
- **E9357/E9356 RDID model:** an ID at every capture delay makes the CP's own calibration fail (error 7). The sweep result
  of any `cp-ospi-flash` run without a window is not a pass.
- **E9423 4.4:** the G5/G7 boot transfers do not arm the CRC check ([O-neg] in `adam-r8`).
- **E9423 G11 expectation** ("one standalone run shows G11"): G11 is after G8 in code order, so it needs the AP file
  service.
- **INVENTORY C8** "direct window plain RAM today": with `adam-stub=on` it is the stub region.

## 9. Limits, repeatability, next boundary

- One run per configuration, no repeats.
- No flag-off control run: flag-off is byte-identical by construction (no region, wire, global write or snapshot section).
- [A] values: the map-A contents, 1 ms BOOT_RDY, P9.4 = 1, the RDID window `0x20..0x3F`, region bounds, the drive-register
  meaning, and the status script (unused).
- Open items:
  - the icount pen race (`adam-r1`) [U]; **closed by E9432**: the first `-icount` round-robin slice (12.5 M instructions
    for core 0) covered both loader releases; opt-in `cp-rr-slice-ns` fixes it (`icx-r1` reaches the same G8 wait);
  - the runner hang after a `budget` verdict (`adam-r8`) [U];
  - the plugin's AArch32 `regs=` reads "unreadable" (r0 names on this CPU) [U].
- **Next (hard boundary, needs a co-sim):** the AP file service must answer LoadFile `/system/adam_app.bin` on queue
  `0x80BD017A` (E9409), which needs the E9422 CP->AP pull. Then G9/G10 (NB LoadFile), G11 (status script `1 2 0xFFFFFFFF`,
  `1 - 0`), G12/G13 (app DMA, region hash expected `436c2426…`-derived body), G14..G17, `ADAM_READY`.

## Commands

```text
venv/bin/python -m tools.research.a6700_cp_backup_overlay make-adam --base artifacts/a6700-boot/analysis/caminit-overlay/Backup-caminit-overlay-6c7b-mapB.bin
venv/bin/python -m tools.research.a6700_cp_backup_overlay make-mapb --base <same> --ids adam,0x01250003
venv/bin/python -m tools.research.a6700_cp_backup_overlay list-missing <same> --out artifacts/a6700-boot/analysis/caminit-overlay/mapb-missing-from-mapA-configE.txt
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc4   # logs rc4-build7..9.log; bins/adam-<sha8>
venv/bin/python -m unittest tests.test_a6700_cp_backup_adam tests.test_a6700_cp_backup_overlay tests.test_a6700_cp_run -q
# cycles (r1/r2 by hand with the same options; r1 without --no-icount and --budget 150)
PROBE_EXTRA=";0x011E31AC;0x01A12488" sh artifacts/a6700-boot/analysis/adam-stub/run_adam_cycle.sh adam-r8 adam-4ae933e1 artifacts/a6700-boot/gates/e9428_adam_gates_v4.txt
#   = a6700_cp_run <rundir> --backup <adam Backup> --loader-exec --pcie-ep-respond --cp-timer-irq --cp-dma-window --cp-aif-window
#     --cp-aif-window2 --cp-aif-family 9 --cp-f348-window --cp-zpd-window --cp-camtdl-window --cp-tdlaif-ports 3 --cp-camtdl-ports 5
#     --mmio-stop off --cp-ospi-model --cp-ospi-flash artifacts/tests/a6700-nor-image/nor_flash.bin --cp-dram-window --cp-dma330
#     --adam-stub --adam-stub-status <script> --cp-pc-sample --cp-pc-sample-probe <words> --gates <file> --pc-gate-plugin <plugin>
#     --until adam_ready --idle 0 --budget 300 --no-icount --max-wall 1500 --preload (E9398 section 6 set)
# adam-r5 added --qemu-arg=-trace for pl330_* events (no pl330 line: no DMA was issued in that run)
# static: a6700_disasm thumb 0x161C8C, 0x160230 (tbh 0x160262), 0x1607F0, 0x160E50, 0x160CD0, 0x1600D8, 0x16294C, 0x162A60,
#   0x153CD0, 0x153E18, 0x154140, 0x15FD7A..0x15FF90, 0xBD9000..0xBDB800, 0x44C4D0; arm 0x6079C8; arm64 loader 0xFE049480;
#   ghidra-cp get_functions 0x15F854, 0x161F3C, 0x1600D8 (callers)
```

Processes: every runner and QEMU of `adam-r1..r8` was started by me in slot 3. `adam-r1` and `adam-r8` were ended by SIGTERM
to their runner; the others ended themselves. Two monitor `tail` processes were killed. Afterwards `ps` shows no
`adam-*` QEMU; the remaining QEMUs (g14, m6a, q11) belong to other agents.

Claims C1179-C1181 and C1188 in `docs/map/sources/qemu-a6700.toml`.
