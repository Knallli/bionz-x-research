# E9451 - ILCE-6700 M0 input cycle 4: the front-key service 0x90280132 is an AP->CP synchronous query with an in-place reply; with a labelled Backup key overlay and an opt-in `cp-front-key` stand-in, MENU opens the firmware main MENU, then a wrapped-texture SPC sprite is refused

Date: 2026-12-02. Scope: static decode on both sides, one overlay file, one C change (one build `g30`), one ladder, ONE run (`menu1-r1`), not repeated. LOOKAHEAD PROBE as in E9448..E9450: E9429 zero-sync stand-ins, `cp-osd-bound=4096`, and the new stand-in below. Follows E9450.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Static decode: 0x90280132 on both sides [O unless marked]

### 1.1 AP side (`input.ko`, the scan owner)

- `FUN_001000e8` sends `osal_snd_sync_msg(0x90280132, msg)` with a 24-byte message `{[0] = 0, [1] = sub 0, [2] = rc 0, ...}`. After the call it treats `[2] != 0` as an error.
- `osal_snd_sync_msg` reaches pcie-if with `w2 = 1`: a **mode-1 (sync) page** request with `desc+0x18` = the sleep handle (E9215 3.5). Until this record, the cp-stub refused every sync request ("0xf64/0x3160 paths not modelled").
- The scan (`FUN_00101f00`) polls only when the loaded key table holds type-4 (FRONT) records (`DAT_00107be8`). It reads:
  - `msg[4]` flag bits: bit 0 → 0x40xx port keys in `[5]`, bit 1 → the 0x1000 AD value in `[6]`, bit 2 → 0x200x in `[7]`; the 0x8000-2 keys come from `[4]` bits;
  - CAkey words `0x6000..0x6003` from `msg+0x08/+0x0C/+0x10/+0x14` (no enable bit).
- FRONT record test: the key is down when `(bit ^ 1) == rec+0x10`.

### 1.2 CP side (`cpapp-b.bin`, the server)

- `FUN_00bf2288` registers about 30 `0x9028xxxx` services. Among them is `FUN_00558884(0x90280132, 0x1aceb6c, handler 0x58b6e5, 0)` (Thumb handler `FUN_0058b6e4`).
- Handler `FUN_0058b6e4`:
  - `[0] != 0` → rc 1.
  - `switch [1]`: sub 0 → `FUN_00bf97c8` + `FUN_00bf65c4` + `FUN_00bf94b8`, then the change detect; sub 1 → `FUN_00bf97c8` only; sub 2 → `FUN_00bf65c4`; sub 3 → `FUN_00bf94b8`; any other sub → rc 2.
- `FUN_00bf97c8` copies the CAkey words from the key-state struct (`FUN_00bfc69e()` + `0x18..0x27`) to `msg+0x08..+0x17`. It also sets `msg[4]` bits 0/3 from bit 0 of state `+0x15`.
- After a sub-0/1 request, `FUN_00bf216c` compares the words with the cache `0x016b1cc8`. On a change it calls `FUN_00bf2a46(2, 2, 5, 0xd, ..., 0x10)` and stores the new words (a CP-internal change notification [I]).
- **Verdict: an AP→CP synchronous query with the reply written in place** into the request buffer. It is not a CP→AP notification.
- The CP also sends `0x90280132` itself (`FUN_00aeba54`, and the kbd copy around `0x553a7e..0x555872`) [O]; its role there is [U].
- The producer of the key-state struct (Darwin power IC, CP GPIO or SIO) is **[U]**.
- VGRIP `0x918A04D1`: no CP registration found [O-neg]; only the CP kbd copy sends to it. Its server is [U].

### 1.3 Key tables (Backup.bin, item length `0x1218`, header `{'BIN!', area, 1, area, 1, set size}`)

- Map A, at `0x74284`, has 6 records and is the table this Backup loads (E9448):
  - ENTER, UP, LEFT, DOWN and RIGHT on ADC 0.0;
  - CUSTOM on GPIO 17.18.
- Map B, at `0x155944`, has 42 records (retail):
  - records 0..10: ADC mode-dial bands (0x71c9/0x71ca);
  - records 11..26: GPIO keys on ports 6/7/11/17;
  - **records 27..33: type 4 FRONT, word `0x6000`**: bit 0 POWER `0x2` (active 1), bit 1 PLAY `0x1f7` (0), bit 2 MENU `0x1ab` (0), bit 5 `0x70d5` (0), bit 9 `0x7094` (1), bit 10 `0x70f2` (1), bit 11 `0x71c8` (0);
  - records 34..41: type 7 VGRIP (`0xa000`).
  - Map B has no control-wheel keys [O-neg].

## 2. CP-side contract for the M6 co-sim (to be modelled from real hardware later; not implemented here)

| Item | Contract | Label |
| --- | --- | --- |
| Service | `0x90280132` registered by `FUN_00bf2288` through `FUN_00558884`, handler `FUN_0058b6e4` | [O] |
| Request | 24 bytes, sync (`osal_snd_sync_msg`, mode-1 page, `desc+0x18 != 0`), `{[0]=0, [1]=sub, [2]=0}`; AP sends sub 0 | [O] |
| Rate | `input.ko` polls every key period (record `+0x1C` = 10 ms): about 100 requests per guest second | [O] (15,317 replies in 150 s) |
| Reply | in place, same buffer: `[2]` = rc (0 ok, 1 `[0]!=0`, 2 bad sub); `[4]` part flags; `[5..7]` port / AD / ACVBATT parts (`FUN_00bf65c4`, `FUN_00bf94b8`); `+0x08..+0x17` CAkey words 0x6000..0x6003 from the key-state struct | [O] layout, [U] part contents |
| Transport | the CP writes the buffer back to the AP payload PA (`desc+0x00`), then sends the status-0 send-ack; the AP end-send path sees `desc+0x18 != 0` and wakes the waiter (`pcieif_sleep_wakeup`) | [I] (mirror of the AP's own sync write-back at pcie-if `0xf60`) |
| Key state | `FUN_00bfc69e()` struct `+0x15` (flag), `+0x18..+0x27` (words); its producer is the M6 hardware question | [U] |
| Released word | `0x601`: bit 0 (POWER, pressed at 0) and bits 9/10 (pressed at 0) are 1 | [I] from the map-B polarity |
| Side effect | change detect against `0x016b1cc8` → `FUN_00bf2a46(2,2,5,0xd,...)` inside the CP | [O] code, [U] consumer |

## 3. Changes (all opt-in, default off)

- **Backup key overlay [A], new file, hash pinned:** `tools/research/a6700_backup_keys_overlay.py` writes `artifacts/a6700-boot/keys/Backup-keys-overlay-e9451.bin`.
  - Input `run/fat/Backup.bin` SHA-256 `63a1f044…a25823`; output SHA-256 `0f5a8efe8e47d0cbf620d9fa0d6411c088459474cf07ab982a4609a42569c363`. The original Backup.bin is untouched.
  - The overlay rewrites only the map-A item into a **composite of 13 records**: map A's 6 plus map B's 7 FRONT records 27..33. The header is updated (area `0x388`, set size `0x340`). 63 bytes differ.
  - Why a composite instead of all 42 map-B records: map B has no wheel keys, so navigation would be lost. Map B's GPIO dial keys have unknown idle levels on this model, so they would risk stuck presses. Its VGRIP records would add a second sync query (`0x918A04D1`) with no decoded server. The composite adds exactly the MENU/PLAY/POWER path.
  - Selected with the existing `A6700_BACKUP` environment input, so it is part of the snapshot identity.
  - Fixture test: `tests/test_a6700_backup_keys_overlay.py` (3 OK).
- **`-machine cp-front-key=on` (LOOKAHEAD stand-in, `sony-a6700.c`):**
  - The classifier accepts a mode-1 request to `0x90280132` before the generic sync refusal. It must be ch 0, len 24, in AP DRAM, `[0] == 0`, sub 0 or 1, stage 3; everything else is a counted, visible refusal.
  - Action `A6700_CP_ACT_FRONT`: read the 24 bytes, set rc 0, zero `[4..]`, write the front word at `+0x08` [A], write the buffer back to `desc+0x00`, then send the normal status-0 ack. No CP->AP message is published.
  - Logging: the first 3 replies, every change of the word, and powers of two; the heartbeat prints `replies / trips / word`.
  - Requires `cp-peer=on`. With the property off, the destination keeps the byte-identical "sync request not modelled" refusal.
- **ap-keys:** the names `menu` / `play` / `power` set or clear bits 2 / 1 / 0 of the stand-in word with the map-B polarity (MENU press `0x605`, PLAY press `0x603`). A front name without `cp-front-key=on` exits at load. No AP level, queue or UI message is written.
- Binary `bins/g30-d5fbba4e` (SHA-256 `d5fbba4e7d61555db36c63f5cf7cc2d7099dda655676c54604f3a1b5577b9e96`). Options `g30-opts.txt` = `g28-opts.txt` with `ap-keys=keys/ap-keys-menu.txt` and `cp-front-key=on`. Ladder `ap-g30`.

## 4. Run `menu1-r1` [O]

- Verdict `budget` at guest 177.38 s (wall 63.4 s); no UART failure marker.
- The front-key stand-in served 15,317 sync replies with 0 trips. The ladder rungs already polled it (1,708 replies by G7b). Requests are `pay16: 00 00 00 00 80 ff ff ff 0a 00 …` (sub 0) from src `0x00410025` on the mode-1 page.
- Key events: 39 to `App::input_infra_callback`, including MENU `0x1ab` (hits 6/7, 29..32) and PLAY `0x1f7` (33/34, 38/39).
- Screens (UART): `scr0132_0001 -> rep_menu -> scr7001_1003` (MENU at 48 s) ... `-> rep_shooting` (MENU at 98 s) ... `-> rep_menu -> scr7001_1003 -> rep_playback -> dlg_dbl019 -> rep_shooting`.
- **Firmware-rendered main MENU** (draw 380 at 48.42 s): the Network page in German ("Verb/PC-Fernb", "Streaming", "Creators' Cloud", "Wi-Fi", "Bluetooth", "Verkabeltes LAN", "USB-LAN/Tether"). The frame is cut off mid-composition.
- **New boundary:** after draw 380, every GPE command is refused with "SPC command refused at word 60: texture out of DRAM or stride". The refused sprite is a 458x2 type-1 texture sprite at (16,0) into the offscreen MA buffer `0x10aa9a40` (stride 496). The texture is `0x10a93120`, stride 64, RGBA4444, with SPC reg 1 = `0x1fff001f` and `PE[0x474] = 0x001f0001`. It needs texel wrap, so the menu screens drawn after it stay unrendered. E9452 decodes and models it.

## 5. Limits

- The front word is a labelled stand-in [A]. The released value `0x601` is [I]. The other CAkey words and the part bytes are zero [A].
- The key-table overlay is [A]: it is a composite, and the retail mapping of this body is not verified.
- One run, not repeated. Frames are OSD-plane snapshots (E9445 section 4).

## 6. Commands

```text
venv/bin/python -m tools.research.a6700_backup_keys_overlay
cp emulators/qemu-a6700/hw/arm/sony-a6700.c ~/qemu-a6700-build/rc3/qemu-10.0.0/hw/arm/ && ninja -C ~/qemu-a6700-build/rc3/qemu-10.0.0/build qemu-system-aarch64   # g30, incremental
export A6700_BACKUP=$PWD/artifacts/a6700-boot/keys/Backup-keys-overlay-e9451.bin QBIN=~/qemu-a6700-build/bins/g30-d5fbba4e/qemu-system-aarch64
venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g30.toml build
venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/menu1-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g30 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g30-opts.txt)" --gates artifacts/a6700-boot/gates/e9448_nav3_gates.txt --scanout --scanout-png --scanout-max-frames 1024 --budget 150 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
```

Observer-free. The run overlay `emmc.qcow2` and snapshot dir `ap-g30` were deleted after use. The scanout raws were gzipped in place; receipts are kept.
