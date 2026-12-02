# E9448 - ILCE-6700 M0 input cycle 1: opt-in `ap-keys` drives AP PBL-ADC result levels and GPIO input lines; `input.ko`'s own scan turns them into InfraInput key messages that reach `App::input_infra_callback`; the UI main loop parks on its 9th OSD swap present (cp-osd-reply bound) before any key is handled

Date: 2026-12-02. Scope: one C change (one build), one ladder, six runs (`nav1-r1` .. `nav6-r1`), each a gate-only follow-up of the previous stop. LOOKAHEAD PROBE: the E9429 zero-sync CP stand-ins stay on; nothing here is a CP fidelity claim. Follows E9445 (complete OSD frame) and E9447 (the CP does not scan UI keys).
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

Inputs: `analysis/usr_full/kmod/input.ko` SHA-256 `272fb35721fefe5481a21d1260a8c361bdaa7e66bf9d15eafa22c517b69f372a`; `run/fat/Backup.bin` `63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823`; libObj.so / libgpe.so as in E9445; Ghidra `a6700-headless` (8089: `input.ko`, `libObj.so`, `libgpe.so`, `grm_ma.ko`) read-only.

## 1. Static decode [O unless marked]

- **`input.ko` (AP kernel, "kbd")** registers the sync queue `0x00410025` (`osal_reg_sync_msg_queue_cb` in `FUN_00104710`). This answers E9447's open point: the EV-dial request the CP sends to `0x00410025` has an AP server.
- Key table: `Backup_read(0x01120000)` at `.init.text+0xac`. Blob header `{'BIN!', area size, infra number, effective size, set count n, n set sizes}`, then 64-byte records. Record fields from the init dump and the scan code (`FUN_00101f00`, `FUN_001016c0`):
  - `+0x04` source: 1 ADC, 2 GPIO, 4 FRONT (sub-micro `0x90280132` reply), 7 VGRIP (`0x918A04D1` reply). The table pointers are printed as "adc, gpio, front, vgrip".
  - `+0x08`: ADC index `unit*12+port` (`<= 0x17`) or GPIO port. `+0x0C`: GPIO pin. `+0x10`: active level (1 = pressed when the line reads 0).
  - `+0x14`/`+0x18`: band low/high. `+0x1C`: scan period (ms). `+0x20`: debounce count. `+0x24`: key code. `+0x28`: value.
- **This `Backup.bin` (map A, offset `0x74284`, 456 bytes, one set of 6 records)**:

  | Key | Code | Source |
  | --- | --- | --- |
  | ENTER | `0x1AC` | ADC unit 0 port 0, `0x000..0x05B` |
  | UP | `0x003` | ADC 0.0, `0x05C..0x111` |
  | LEFT | `0x015` | ADC 0.0, `0x112..0x1B7` |
  | DOWN | `0x030` | ADC 0.0, `0x1B8..0x257` |
  | RIGHT | `0x1AF` | ADC 0.0, `0x258..0x304` |
  | CUSTOM | `0x066` | GPIO 17.18, active low |

  E9212's layout (`+0x00` low, no port field) is superseded by this decode: E9212 read the records 0x14 bytes off.
- **The retail key table is in map B** (same file, offset `0x155944`, 2,760 bytes, 42 records; the same bytes are in `emmc-full.img` at `0x20ea344`). Its contents:
  - mode dial `0x71C9`/`0x71CA` on ADC 0.11 / 1.4 / 1.5;
  - GPIO keys on ports 6, 7, 11 and 17 (DELETE `0x1F8` = 17.18, FN `0x7095` = 17.12);
  - **FRONT keys (type 4, word `0x6000`)**: POWER `0x2` bit 0, PLAY `0x1F7` bit 1, **MENU `0x1AB` bit 2**, `0x70D5`, `0x7094`, `0x70F2`, `0x71C8`;
  - VGRIP type 7 (`0xA000`).

  The control-wheel codes `0x3/0x30/0x15/0x1AF/0x1AC` are not in it [O-neg]. Which map `Backup_read` serves on the AP is [I]: map A, because no run ever sent `0x90280132` (E9212 C27) and FRONT polling only happens with type-4 records.
- InfraInput path (libObj):
  - `RecvThread` `FUN_001d3900` receives on `0x807A0020`, looks the key up with `FUN_001d1ed4`, takes `FUN_001d2390` for a defined key, and posts 28 bytes to `0x007A804C`.
  - `MainThread` `FUN_001d406c` forwards a 32-byte `InfraInputEvent` to every subscriber queue.
  - appFw `App::input_infra_callback` (`FUN_01a0b558`, ELF `0x190b558`) copies it to the app queue `0x005503E0`, which the frame loop reads in `L2_poll_core` (`osal_rcv_msg_tmo` at ELF `0x190c5e8`).

## 2. Change (default off)

`sony-a6700.c`:

- **Removed:** the earlier, never-built `cp-key-script` (CP→AP key-row injection). The orchestrator's E9447 correction ruled it out.
- **ADC:** `a6700-pbl-adc` gains `key_level[2][12]` (-1 = none, not migrated) and `a6700_adc_set_key_level()`. On START a port with a key level latches that level, any other port latches `adc-released` (unchanged default).
- **Machine property `ap-keys=<file>`:**
  - Lines are `<guest_ms> <key> press|release`. Keys: the six names above (ADC keys drive the band midpoint), or raw `adc<u>.<p>=<level>` / `gpio<port>.<pin>=<pressed level>`.
  - A virtual-clock timer applies each event. ADC keys set the latch; GPIO keys drive the `a6700-gpio` qdev input line. Release returns ADC to released and GPIO to the opposite level. Each event is logged (`a6700-keys:`).
  - Needs `adc-complete` / `gpio-model`. A parse error exits. No queue write, UI message or input event is generated.
- `tools/research/a6700_run.py`: `--scanout-max-frames N` passes `scanout-max-frames` (the runner forbids `scanout-` tokens in `--machine-opts`).
- Binary `bins/g27-06468e36`, SHA-256 `06468e36a616564f9d182f72dde937914ac130bb0bc7eb51d78d352e10969c03` (`strings`: `ap-keys` present, `cp-key-script` absent).
- Options `g27-opts.txt` = `g24-opts.txt` + `gpio-reset-high=17.18` (the decoded active-low CUSTOM line at its released level; before this the line reset low, i.e. CUSTOM held since boot) + `ap-keys=<abs path>/artifacts/a6700-boot/keys/ap-keys-m0.txt`. The fixed path keeps the snapshot identity; the schedule starts at 40 s, after the G7b rung.
- Ladder `ap-g27`. Focused tests (`test_a6700_run`, `test_a6700_runctl_run`): 60 OK.

## 3. Runs [O]

All from rung `first-screen-G7b`, budget 150 s (45/30 s for the stall probes), observer-free (plugin gates only). Verdict `budget` in every run.

- **`nav1-r1`** (`e9448_gates.txt` = E9445 gates + `INFRA_KEY_LOOKUP_d1ed4`, `INFRA_KEY_DEFINED_d2390`):
  - All 26 events applied on time (`a6700-keys: #1 guest 40.000 s ... ADC unit 0 port 0 level 0x02d`, ...).
  - InfraInput received 13 press/release pairs as defined keys: `{0x1AC,1}`, `{0x1AC,0}`, `{0x15,1}`, ..., `{0x66,1}`, `{0x66,0}` (the GPIO key too).
  - No screen change and no draw after 38.0 s. Draws 125..128 at 38.0 s re-render the NTSC dialog.
- **`nav2-r1`** (+`INFRA_SEND_d5abc`): MainThread forwards every event to subscriber queue `0x007AE115` (32 bytes, e.g. `ac01 0000 0100 ...`).
- **`nav3-r1`** (+`APP_INFRA_CB_190b558`, loop gates with dumps):
  - `App::input_infra_callback` receives all 13 pairs.
  - The appFw loop (`L1_loop_top`) last iterates at seq 2017, before the first key (seq 2044); 66 iterations in the run, against 262 in E9445's `zs12-r1`.
- **`nav4-r1`, `nav5-r1`** (libosal_uipc `osal_snd_sync_msg`/`osal_rcv_msg_tmo`/`osal_wai_sem_tmo`/`osal_snd_sync_direct` with `tkey`; nav5 with `skip=` windows): the main thread (TPIDR_EL0 `0x7f4123a8d0`) ends in `osal_wai_sem_tmo(0x0288604D, -1)`, called from libObj `0x11bec8` = `grm::Semaphore::lock()`.
- **`nav6-r1`** (`grm::Semaphore::lock/unlock` `0x11beb4`/`0x11bef4`):
  - Before each frame the main thread locks `0x0288604D` (caller `0x111954`).
  - A worker unlocks it in `grm::ExternalOSDIF::handleExternalMsg` (`FUN_00210e44`): reply `0x6003` (swap done) → `FUN_00210ce8`, `0x6005` → `FUN_00210df4`.
  - After the swap present of unit `0x40F` at seq 2101 no unlock comes [O-neg].
  - The CP stub log shows that present's osdTrans request, `dst 0x9281074E` `{0x2001}` from `0x828061CD`, went to the ACKALL/ZSYNC probe ("ack only, no reply"). The 8 before it were answered by `cp-osd-reply`, whose bound is [A] 8 (`A6700_CP_OSD_BOUND`, "9th request per row trips").

## 4. Findings

- The AP hardware input path is end to end [O]:
  - PBL ADC result (or GPIO line), read by av-cam `liro_adc` or `gpio_get_data_bit`;
  - `input.ko` scan, using its band table from Backup `0x01120000`;
  - InfraInput Recv/Main threads;
  - `App::input_infra_callback`, then app queue `0x005503E0`.

  The emulator only sets device input levels.
- The UI loop stall at about 38 s is not an input problem. It is an emulator stand-in limit [I→O]: the 9th osdTrans `0x2001` request gets no reply, so `0x6003` never arrives and `grm::Semaphore 0x0288604D` stays locked. CUSTOM released (`gpio-reset-high=17.18`) makes the UI redraw more often than E9445's run (CUSTOM held), so it reaches the 9th present before the first key.
- MENU (`0x1AB`) is not in this Backup's key table. In the retail table it is a FRONT key (sub-micro reply word `0x6000`, bit 2, via `0x90280132`), whose server is not located (input-path-static.md section 4) [O for the table, U for the server].

## 5. Limits and next boundary

- Band midpoints and the 300 ms press length are [A]. The A6700 retail table is not the one this Backup serves [I].
- Next (E9449): raise the OSD reply bound as an opt-in lookahead.

## 6. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3        # g27
QBIN=~/qemu-a6700-build/bins/g27-06468e36/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g27.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/nav1-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g27 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g27-opts.txt)" --gates artifacts/a6700-boot/gates/e9448_gates.txt --scanout --scanout-png --scanout-max-frames 1024 --budget 150 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
# nav2..nav6: same, gates e9448_nav2..nav6_gates.txt (nav4..nav6: --budget 45/30, no --scanout for nav5/nav6)
```

Not repeated (owner run-minimization order). Overlays deleted after use (receipts kept).
