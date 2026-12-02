# E9447 - ILCE-6700 CP key and dial scan contract (static)

Date: 2026-12-02. Static only: Ghidra CP MCP (`/cpapp-b.bin`, port 8091, read-only decompile and xrefs), capstone over
`cpapp-b.bin`, and read-only parsing of `run/fat/Backup.bin`. No QEMU, no build, no C edit, no camera.
(The task named this record E9446; that ID was already taken by the M6f-M6i record, so this is the next free ID.)
Labels: **[O]** observed in bytes/decompile, **[I]** inference, **[A]** assumption, **[U]** unknown.

Inputs: `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (SHA-256 `61b7fe5c...`, VA = file offset + `0x108000`);
`artifacts/a6700-boot/run/fat/Backup.bin` (2,351,065 B, same bytes as `analysis/setting_x/Backup.bin` at the key-table offset);
prior records E9212 section 7, E9224/E9235 (CP `pbl_adc`), E9425, `analysis/input-path-static.md` (AP side), R3.

## 1. Result in one paragraph

The CP does **not** scan a key matrix and does not emit a "key pressed" message to the AP. [O] Its only key/dial reads are
**pull** reads for a handful of keys it needs itself: mode dial (`0x71C9`, `0x71CA`), drive mode (`0x70FA`, `0x708E`), the EV
dial pair (`0x70D2`, `0x70D3`). Ladder keys are read from the CP's **own PBL ADC** (`0xF1040000`, 12 ports x 2 units) through
the same `liro_adc` queue service the AP has (`0x00720018`), classified by a keymap read from Backup unit `0x01120000`. [O] The
EV pair is requested from queue `0x00410025` ("Get_EC_GetExtInfoFromAPP.cpp"); no CP-side registration of that queue exists, so
the server is outside the CP image ([I] the AP). Shutter S1/S2 reaches the CP as AP-originated sequencer parameters
(`SET_S1_KEYON`, `s1_key_on`, `S1_UM_Rcv_S2C`), the opposite direction of "CP builds the key message" [I]. A host "button press"
therefore needs the **AP's** input path (`input.ko`/av-cam ADC and GPIO, `analysis/input-path-static.md`) for UI keys; the CP
needs ADC levels only for the mode/drive dials.

## 2. Code map [O]

| Item | Address | Fact |
| --- | --- | --- |
| Keymap load `FUN_0016C0D0` | `0x16C0D0` | `Backup_get_datasize(0x01120000)`; error strings `keymap table size error`, `keymap size is over` (limit `0x1F98`); copies the unit to `0x01A1253D`, flag `0x01A1253C`. |
| Keymap lookup `FUN_0016C290(keycode)` | `0x16C290` | Groups the unit by a type word into lists (types 1, 2, 4; type 3 skipped), sends `{op 0xFFF1, unit 0}` then `{0xFFF1, unit 1}` to queue `0x00720018` (24 B of u16 each), compares each sample with the entry band, runs a stability filter, returns the key value or `-2` (`0xFFFFFFFE`, not in table / table missing) or `-1` after 51 retries (`CheckADC(keycode:0x%x) Stability`). Retry delay: queue `0x00910040`, field `2000` (unit [U], probably us). |
| CP `liro_adc` service | `0xBD90FA` | `osal_reg_sync_msg_queue_cb(0x00720018, ..., 0xBD90FB)`: op `0xFFF0` one value (unit<=1, port<=11, else `0xFFFF`), `0xFFF1` all 12, `0xFFF2` debug write into the cache (only while freeze byte `0x01A68C24`==0). Cache `0x016AE488`, 2 units x 12 x u16, stride `0x18`, init `0xFF` bytes. |
| Scan callbacks | `0xBD8F3E` (unit 0), `0xBD8F7A` (unit 1) | Read `*(u16*)(0xF1040000 + unit*0x1000 + 0x14 + 4*port)` for ports 0..11 into the cache, re-arm (`0xBD8D40`, 10), signal sem `0x00720205`/`0x00720206`. Port mask `0xFFF`, INTID 452/453 (E9235). Enable bytes from Backup `0x00720006/7` = 1/1 in `Backup.bin` [O]. |
| Mode dial read `FUN_0063F39A` | `0x63F39A` | `{-2, KeyGet(0x71C9), KeyGet(0x71CA)}`. |
| Boot-mode check `FUN_00165244` | `0x165244` | Formats `modeDialPos %d_%d_%d_%d_%d_%d`, compares current triple with Backup item `0x0089100E` (12 B); `Backup.bin` holds `{-2, 1, 3}` [O]. Mismatch logs `[AppSequencer] Mode Dial Changed key:%d pos:%d` and `mode Dial unmatch` and returns 0; match continues to the boot-mode selection (`bootMode`). |
| Drive/panel change `FUN_00165B8C`, `FUN_00630E0C` | `0x165B8C`, `0x630E0C` | `KeyGet(0x70FA)`, `KeyGet(0x708E)` compared with cached values: `driveModeChanged`, `isKeyUnKnown <AfWindow>` when either is `-1`. |
| EV dial `FUN_003276EC` | `0x3276EC` | On message id `0x326`: `FUN_003277C4(0x70D2)` and `(0x70D3)` send `{op 1, key, 0, 0, 0}` (20 B) to queue `0x00410025`, result `[+0xC]`; sentinel `0x7FFFFFFE` = no answer, `0x7FFFFFFD` = alloc/queue error. Both 0 -> value 0; exactly one non-zero -> `0x3F`; both non-zero or `...FD` -> `EvDial Read ERROR !!! EV_P:%x, EV_M:%x` (`0x32779C`). |
| Power-on key-scan stop | `0x1C4364` | Only a BizBB (CP internal) completion message (`MSG_ID_INFRABB_SYS_POWERON_REC_KEY_SCAN_STOP[%d]`), header words `0x200D 0x1413 0x0010 0x8001`, value in word 4, via `FUN_001C47D4` (`sendMessageToBizBB`, sender id `0x92840747`). Not a hardware read and not a CP->AP key frame [O]. |
| GPIO pin reads | `0xBDB09A` (`gpio get(port, bit)`) | About 100 call sites; pin ids always come from Backup (`FUN_00BCCE8C`). Example `FUN_001A043C`: `eyeSens`, `panelOpen`, flash-hotshoe pins, `evfFramerate`. No GPIO key pin map for UI keys was decoded [U]. |

## 3. Keymap content in `Backup.bin` [O unless marked]

E9212 section 7 located the unit at file offset `0x74284` (4632 B, header `BIN!` `0x2C` B). The unit holds **6 records**
(`+0x14` = `0x180` bytes): five ladder bands and one 0/0 entry. The CP reads the unit from its header start; its entries
begin `0x14` B before the records, so the **type word of entry j is the `+0x30` word of record j-1** and the ADC index
(`+0x08`) is the `+0x34` word of record j-1 (decoded by overlap [I]):

| Entry | Band lo..hi | Key | Value | Type | ADC index (unit*12+port) [I] |
| --- | --- | --- | --- | --- | --- |
| 0 | `0x000..0x05B` | `0x1AC` | 1 | 1 | 0 (unit 0 port 0) |
| 1 | `0x05C..0x111` | `0x003` | 1 | 1 | 0 |
| 2 | `0x112..0x1B7` | `0x015` | 1 | 1 | 0 |
| 3 | `0x1B8..0x257` | `0x030` | 1 | 1 | 0 |
| 4 | `0x258..0x304` | `0x1AF` | 1 | 1 | 0 |
| 5 | `0x000..0x000` | `0x066` | 1 | 2 | `0x11` = 17 (unit 1 port 5), link word `0x12` |

Debounce word `+0x08` = 10 in all six (unit [U], E9212 says ms). Band top `0x304` shows a 10-bit ADC; released is above it
(`0x3FF` derived).
**None of the CP-requested keys `0x71C9`, `0x71CA`, `0x70FA`, `0x708E` is in this table**, so with this Backup every such
lookup returns `-2` [I from the decoded lookup]. This is consistent with E9438/E9439 (the Backup used for the co-sim is
missing retail items). Discrepancy [U]: `tools.research.cp_volume.Block.lookup(0x01120000)` reports the id absent in both
chained blocks, while the raw BK4 parse (E9212) finds it; the CP-side lookup path for this id is unresolved.

## 4. Per-key table (what is pinned and what is not)

| Key | Who reads it | Source | Polarity / level | Debounce |
| --- | --- | --- | --- | --- |
| Mode dial (`0x71C9`, `0x71CA`) | CP `FUN_00165244` | keymap lookup over CP ADC cache (ports [U]) | stored pos `{1, 3}` in Backup `0x0089100E` [O]; ADC level per position [U] | stability filter, up to 51 polls [O]; counter mechanics [I] |
| Drive mode (`0x70FA`, `0x708E`) | CP `FUN_00165B8C` | keymap lookup over ADC cache | [U] | as above |
| EV dial (`0x70D2`, `0x70D3`) | CP `FUN_003276EC` | queue `0x00410025`, answered outside the CP [I AP] | one of the two non-zero = step; encoder hardware [U] | none seen |
| Power key, S1/S2, MENU, Fn, C1/C2, AEL, control wheel (4 dirs + center), front/rear dial, playback, trash | **not read by the CP** [I] | AP: `input.ko` over ADC (`0xF1040000`), GPIO, sub-micro "FRONT" (`analysis/input-path-static.md`); S1 reaches the CP as `SET_S1_KEYON` | bands for 5 keys only (`0x1AC`, `0x003`, `0x015`, `0x030`, `0x1AF`), port-to-name mapping [U] | 10 (Backup) |
| Eye sensor, panel open | CP `FUN_001A043C` | GPIO pin from Backup via `0xBDB09A` | `eyeSens = (read == 0)`; `panelOpen = read ^ 1` (case 0) [O] | none |
| Lens-side ring dials (`CRingDial`, `CTpuRingDial`, `CBearFgRingDial`, `CBonoboRingDial`) | CP lens classes | lens/Bonobo/TPU hardware | not body keys | n/a |

The control wheel and dial **encoder hardware** (quadrature pins, TPU counter, or a ladder) is [U]: no body-dial pin or
counter was found on the CP side.

## 5. CP -> AP key message (question 3)

[O-neg] No CP code path was found that builds a "key" frame for the AP. The strings that contain "KEY" are the BizBB power-on
completion above and the S1 setters. [I] The only key-like CP->AP traffic is the request on queue `0x00410025` (op 1, key code,
20 B, reply word `[+0xC]`), which is a request for key state **from** the AP, not an event. Cross-check target for G14: whether
the AP registers a server for queue `0x00410025` and what it returns for keys `0x70D2`/`0x70D3` (`0`, a key value, `0x7FFFFFFE`).

## 6. What the CP machine models today (question 4)

[O from `sony-a6700-cp.c`] `cp-adc0` (`0xF1040000`) and `cp-adc1` (`0xF1041000`) are plain storage (`cp_create_regs`):
no START/done, no result registers, no IRQ 452/453. The CP therefore boots with `pbl_adc_open` timing out by design
(E9224) and the scan callback never runs, so the cache stays `0xFF` bytes and every key lookup returns `-1` after 51 retries or
`-2`. GPIO `a6700-gpio` at `0xF101D000` exists with `reset-high 9.4` only for Adam. No SIO model (CP SIO ch0/ch1 are Bonobo).
The AP machine has `adc-complete` / `adc-released` (E9212 section 8) but not on the CP. Missing: (a) a CP ADC device
(result regs, START, done IRQ 452/453, auto re-scan), (b) an ADC level source per port, (c) the retail keymap (`0x01120000`
including the mode/drive dial entries), (d) the AP-side server for queue `0x00410025`.

## 7. Minimal opt-in contract for host-driven keys (question 5)

All default-off; the unmodified CP firmware must read levels through its own driver.

1. **CP ADC device** (reuse `a6700-pbl-adc` from the AP machine, mapped at CP `0xF1040000` and `0xF1041000`, level IRQs on the
   CP GIC 452/453): result `u16` at `+0x14 + 4*port`, ports 0..11 latched on START (`+0x04` bit 0) for the mask in `+0x00`,
   busy `+0x10` bit 0, done `+0x0C` bit 0, ack bit 4, enable bit 8. Reset value of every port = released (`0x3FF`, above
   the top band `0x304`) [A until the retail table is decoded].
2. **Property `cp-keys=<file>`** (opt-in): one JSON object per line `{"guest_ns": <virtual ns>, "key": "<name or 0xCODE>",
   "action": "press"|"release"}`. At `guest_ns` the device sets the mapped ADC port to a level inside the band of that keymap entry
   (band midpoint, e.g. `0x2D` for entry 0) or back to `0x3FF`; the guest sees it at its next scan. Names resolve only through
   the keymap entries decoded in section 3 (`0x1AC`, `0x003`, `0x015`, `0x030`, `0x1AF`, port 0 [I]); an unknown name is a hard
   error, never a guessed port. Hold each press at least 120 ms virtual (51 polls x 2 ms plus two scan periods [I]).
3. **Mode dial**: a named dial position sets the ADC port(s) behind keys `0x71C9`/`0x71CA` once their entries are in the
   keymap; reset position = Backup `0x0089100E` `{1, 3}` so that `FUN_00165244` matches and does not log
   `Mode Dial Changed`.
4. **EV dial / control wheel**: no CP hardware contract is specifiable [U]. Quadrature steps would be injected on the AP side
   (queue `0x00410025` server) once G14 decodes it; do not model a CP encoder.
5. **GPIO keys**: none specified; eye sensor and panel-open are GPIO reads whose pins and polarity (`eyeSens` low = eye near,
   `panelOpen = ~level`) are known but whose pin ids need the retail Backup [U].
6. **Never** write the cache through op `0xFFF2` or the `0x00720207` queue, and never answer queue `0x00410025` with a
   fixed value (those are firmware back doors / fabricated replies).

## 8. Open items

- [U] Retail keymap content with the mode/drive dial entries; whether the CP-side `0x01120000` lookup resolves (cp_volume says absent).
- [U] What triggers the periodic scan on the CP (the AP uses a cyclic wake of task `0x37`; the CP analogue was not found).
- [U] ADC port per physical key; GPIO key pins; encoder hardware for the wheel and dials.
- [U] AP server for queue `0x00410025`.
