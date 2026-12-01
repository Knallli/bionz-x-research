# E9365 - ILCE-6700 co-sim: expected CP behaviour per decoded AP row, and a log-only per-row checker (`a6700_cosim_rowcheck`)

Date: 2026-12-02. Scope: after the owner moved F12 from per-row AP-side replies to the real two-machine co-sim (`tools.research.a6700_link_harness --side both`), this record fixes what the real CP firmware must do for the rows decoded so far, and adds an offline checker that reports, per AP ring row, how far the row got in a co-sim run. No QEMU was started for this record (owner slot rule); the checker is validated offline on the E9361 run directory.

Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Expected CP behaviour per row (reference for co-sim runs)

Handlers are CP image VAs (Ghidra `a6700-cp`). "Row" is the AP ring row; the reply goes to the row's `src` (scoped one-shot queue) unless stated.

| row (dst, cmd) | AP behaviour | expected CP handler | expected reply and state effect | source |
| --- | --- | --- | --- | --- |
| `0x92840747` cmd `0x0330` (set_volume, len 10) | waits (`send_and_wait`, no timeout) | `FUN_00653988` -> `FUN_006539A0` [A: dispatch undecoded] | 12 bytes `04 20 11 83 0c 00 01 00 00 00 00 00`; volume function writes out+4 only | E9339, E9347 |
| `0x92840747` cmd `0x033f` (SYS_GET_SYSTEM_SOUND_ADDRESS, len 8) | waits; status must be 0, 8-byte payload = beep-signal address | `0x66A68A` | 0x18-byte body: u64 payload read from CP RAM `0x01A1463F` (zero at boot [O], later value [U]), u32 status 0 at +8; no state change | E9356, E9362 |
| `0x9059000e` cmd `0x0205` (vdf set_timecode, len 52) | waits, no timeout | Validate `0x6B8DE2`, Execute `0x6B8E48` | reply id `0x1205`, 4-byte status 0, in a 0x24-byte dataflow message; Execute forwards to another task (`0x6B8E70`) | E9352 |
| `0x92840747` cmd `0x0142`, `0x015a`, `0x0160`, `0x0145`, `0x011b` | send-only, never receives | [U] | none; CP-side setting [U] | E9364 section 3 |
| `0x9059000e` cmd `0x020b` (len 40) | send-only (`SendAsync`, no `ReceiveASync`) | [U] | none awaited | E9364 section 3 |
| `0x92B4086F` stream (len 1504, src `0x00A1E057` or itself) | fire and forget | the CP link RX path must enqueue with `osal_snd_msg` `0x558AC4` into local queue `0x92B4086F` | no reply; a `0x5D8`-byte message with tag `0x238F` as `0xBE534C` builds; the queue consumer task is [U] | E9364 section 2 |
| link bell, ring consume | AP rings P18.9 (INTID 290 ch 0) after a publish [A, E9361: not seen] | ISR `0xBD2330`, flag writer (E9360) | CP reads the slot from the HIGH window `0x03F82020 + 0x20*i`, tail `0x03F82004`, flag `0x03F83CE8`, then writes its LOW-window ack and a reply | E9360, E9361 |

## 2. The checker

`venv/bin/python -m tools.research.a6700_cosim_rowcheck <harness dir> [--ident-log AP_MODEL_LOG] [--json]`

- Inputs: `harness.json` (the bridge decision stream, the one common timeline of both machines), `ap/model.log` and `cp/stderr.log`. It starts nothing and writes nothing.
- Per AP row (one bank-A WRITE frame per row): ring slot, identity (dst, len, src, cmd) when `ap-send-trace=on`, BELL forwarded, CP READ_REQ seen, CP->AP WRITE after the row (reply), AP LOW-head word updated by that write, and "handler reached" against the table above. The handler column is run level: the CP logs have no per-row PC timeline; the input is `cp-pc-sample` and `mmio-trace` PCs, so "no" means not sampled. Missing data prints `n/o` ([U]).
- Limits: the harness decision log is capped (`FRAME_LOG_CAP`) and the checker notes it; the harness refuses CP READ_REQ frames (E9254), so "fetched" reports what the CP asked for, not what was served; the CP reply layout is not checked against the table (only that a CP->AP WRITE followed).
- A co-sim run that needs identity for every row: AP machine options `ap-send-trace=on` (log-only, E9352); the harness `--machine-opts` takes the AP set.
- One constructed-fixture test (`tests/test_a6700_cosim_rowcheck.py`): bell and reply attach to the preceding row and the cmd is parsed from the trace payload.

## 3. Offline validation on the E9361 run [O]

`a6700_cosim_rowcheck artifacts/a6700-boot/c9361`: 26 rows, slots 0..25, every `bell`, `fetch`, `reply`, `head` cell `no`, identity `n/o` (E9361 had `ap-send-trace` off); run level handler samples 0 for every handler in the table; counters bells ap->cp 0, writes ap->cp 26 / cp->ap 0 (matches E9361 sections 2 and 3). With `--ident-log artifacts/a6700-boot/st1-on/model.log` (identity from a different run of the same boot, paired by order only) the rows read `0x92a208fc len 96`, `0x9092083f len 20`, `0x928708f7 len 16`, ... and the checker maps cmd to the expected-behaviour entry where the table has one. This is a parser check, not a claim about the co-sim rows.

## 4. Command for a co-sim run (not run here; owner slot rule)

```text
venv/bin/python -m tools.research.a6700_link_harness artifacts/a6700-boot/c9365 --side both --peer protocol --qemu-timeout 220 --machine-opts "<AP set incl. ap-send-trace=on>" --cp-extra "--mmio-stop off --cp-ospi-model --cp-ospi-flash artifacts/tests/a6700-nor-image/nor_flash.bin --cp-dram-window --cp-pc-sample --mmio-trace --stall-after 60 --max-wall 200"
venv/bin/python -m tools.research.a6700_cosim_rowcheck artifacts/a6700-boot/c9365
```

## 5. Next boundary

The first row that matters is the first one the real CP must consume: the bell (F17), then the INTID 290 dispatch (F25, E9363/E9368). The checker turns each of those into a per-row yes/no.
