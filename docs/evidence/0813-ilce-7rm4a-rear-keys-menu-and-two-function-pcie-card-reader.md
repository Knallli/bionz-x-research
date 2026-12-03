# E0813 — ILCE-7RM4A 1.13 in QEMU `sony-a7rm4a`: the rear keys reach the shooting screen and drive the stock menu; this body's PCIe card reader is one two-function O2 Micro device, and a hot-inserted card is admitted as SLOT 1

Date: 2026-12-01. Offline only: QEMU on a Linux host (Xeon Silver 4208, run as a Proxmox guest
with `cpu=host`), with the boot inputs of
[E0812](0812-ilce-7rm4a-qemu-first-boot-dmp-and-submicro-ui.md). The public 1.13 updater was
read as data and never executed. No camera, physical SD card, USB device or service mode was
involved. The method follows the ILCE-7M3 records
[E0793](0793-ilce-7m3-first-boot-language-menu-and-rear-keys.md) and
[E0805](0805-ilce-7m3-virtual-sd-slot1-mount-and-sd-staged-diagnostic.md). Every register, ID
and table below was read from this body's own modules; none was copied from the a7 III.

Labels: [C] confirmed by a run receipt or disassembly, [I] inference, [A] assumption.

## 0. Short answer

1. **The stock firmware reaches its shooting screen from the rear keys [C].** On the E0812
   software-version notice, `down` then `enter` select `OK`. The firmware then draws the
   shooting screen: `P`, blinking `NO CARD`, SteadyShot `OFF`. Unlike the a7 III, there is no
   Language wizard before the notice.
2. **The a6400 rear-key model fits this body's arrow ladder [C].** The guest's
   `/proc/udm/input` lists ADC port `0x0F` with the same five bands and codes as the a7 III
   table of E0793. MENU is FRONT(CA) port `0x6000` bit 2, active high. Port `0x0C` is absent:
   on this body Fn (`0x7095`) and C2/Delete (`0x1F8`) are GPIO keys, so the model's `f` and
   `Delete` bindings do not apply [C, not pressed].
3. **One short press is one step [C].** With a 200 ms or 100 ms host hold, each key moves the
   stock menu by exactly one row or page. `right` goes to page 2/15 and `left` comes back;
   MENU opens and closes `Quality/Image Size1`. A 1 s hold is about 0.26 s of guest time here
   and auto-repeats: the cursor kept moving for tens of seconds (run k3).
4. **This body's `mmc_drv` wants two O2 functions, not the a7 III `1217:8520` [C].** Its PCI
   ID table binds 1217:8520, 8750 and 8751. Its slot table, however, maps only `1217:8750` to
   the first PCI-bus slot and `1217:8751` to the second, and gives both entries PCIe channel 1.
   `pcie-card-reader-device=0x8750+0x8751` models one two-function endpoint behind RC1. With it,
   both functions bind without errors. With a single function, the firmware logs
   `Legacy_ops is NULL` and `slot is NULL` for the missing slot.
5. **A card inserted at run time is admitted as SLOT 1 [C, 4/4].** With no card the firmware
   powers the reader down: both functions are removed at about 0.99 s. When a card is
   hot-inserted on the shooting screen (QMP `blockdev-change-medium`), the firmware re-enumerates
   bus `0000:81`, probes both functions and initialises the card in High Speed mode. The kernel
   reads its partition table (`mmca10: p1`). The OSD replaces `NO CARD` with the SLOT 1 media
   icon. Ejecting the card removes both functions again (`mmc_pci_remove_cb(0)`/`(1)`), and
   `NO CARD` returns.
6. **Open:** the firmware looks up `A:\AVF_INFO\AVIN0001.INP`, `A:\PRIVATE` and `A:\M4ROOT`,
   but writes nothing to the card in 4 minutes. The remaining-shot count stays `----` and the
   icon stays orange. A card present at cold boot leaves the shooting screen black. A card in
   slot 2 is never powered up.

The QEMU change is opt-in. The default `pcie-card-reader` stays the single-function 0x8520
contract, so no other machine changes.

## 1. Inputs and tools

| item | value |
| --- | --- |
| repository | branch `qemu/ilce-7rm4a-keys-and-sd` on top of E0812 `6fee3e7d` |
| QEMU | v11.1.3 `005c61c0` + overlay of this branch |
| boot inputs | E0812 `inputs-v113` (frames powered, `--body ilce_7rm4a`) |
| `mmc_drv.ko` | `2db1e4a8bbafbeb7bbe9e292de4df18947c7231bd430b2a46c5c5a81a3915a6d` (`nflasha15` `/kmod`) |
| `mcmn_drv.ko` | `0b8d66b230af7afec5caa8e764c3537f2da99c4124abba1e3f76f9882a0a78f0` |
| `av-cam.bin` | `44e0c17bde9477fca8e2b3b6c2b0c93f309491a78134a4ec230dceeecb9c49fa` |
| card | `qemu_media create-sdhc`: 4 GiB SDHC FAT32, blank, one qcow2 overlay per run |
| disassembly | Bootlin `arm-linux-objdump` (modules), capstone Thumb (av-cam) |

Base command (E0812 recipe plus the new options; `pcie-sd0` empty at boot):

```sh
MACHINE_NAME=sony-a7rm4a A6400_PACKAGED_DATA_DIR=<inputs> RUN_DIR=<new> ULOGIO= \
CRCDC_MODEL=1 PCIE_LINKUP=1 DFE_DDR_READY=1 DFE_DDR_LP=1 PCIE_ROOTPORT=1 \
SUBMICRO_FRAMES=<inputs>/submicro-frames-powered.bin SUBMICRO_FRAMES_SHA=<sha> REAR_CONTROLS=1 \
PCIE_CARD_READER=1 PCIE_CARD_READER_DEVICE=0x8750+0x8751 \
QEMU_EXTRA="-icount shift=0,sleep=on -qmp tcp:127.0.0.1:<port>,server=on,wait=off \
  -drive if=none,id=pcie-sd0" bash run.sh
# then: QMP send-key (hold-time 200), screendump device=vph head=0,
#       blockdev-change-medium device=pcie-sd0 filename=<card.qcow2>, eject device=pcie-sd0
```

Observers: QMP `send-key`, `screendump`, `blockdev-change-medium`, `eject`, `pmemsave`, HMP
`x`/`xp`, and shell commands on the serial console. None of them stops or single-steps the
guest. `-icount` stayed on for every run.

## 2. Rear keys

`/proc/udm/input` (run k1), the rows used here:

```text
ID: 0-1  port: f-0    0/ 5b ... H2 key: 1ac-1
ID: 0-1  port: f-0   5c/111 ... H2 key:   3-1
ID: 0-1  port: f-0  112/1b7 ... H2 key:  15-1
ID: 0-1  port: f-0  1b8/257 ... H2 key:  30-1
ID: 0-1  port: f-0  258/304 ... H2 key: 1af-1
ID: 0-2  port: 0-11   0/  0 ... L2 key:7095-1
ID: 0-2  port: 0-13   0/  0 ... L2 key: 1f8-1
ID: 0-4  port:6000-2    0/  0 ... H1 key: 1ab-1
```

The `rear-controls` levels 45, 182, 356, 520 and 686 fall one into each port `0x0F` band. The
table starts at port `0x0F`; there is no port `0x0C` row.

| run | hold | sequence | result |
| --- | --- | --- | --- |
| k1 | 1 s | down, enter on the notice | `OK` highlighted, then the shooting screen (`P`, `NO CARD`, SteadyShot `OFF`) |
| k2 | 1 s | MENU | `Quality/Image Size1`, 1/15 |
| k3 | 1 s | MENU, down ×2, right, MENU | the menu opens; one `down` moved 3 rows and the movement continued to page 9/15 (auto-repeat backlog); MENU did not close it |
| k4 | 200/100 ms | down ×3, right, left, MENU | one row per key, page 2/15, back to 1/15, menu closed, shooting screen |
| sd12 | 200 ms | MENU, right ×4 | page 5/15 `AF1` |

Guest time runs at about 0.26× wall time on the shooting screen: in run sd11, `/proc/uptime`
advanced 8.2–8.3 s between console reads about 32 s of wall time apart (38.87, 47.09, 55.37,
63.58 s). A 1 s host hold is therefore about 0.26 s of key-down in the guest, enough to
start auto-repeat.

## 3. Card reader: contracts read from this body's modules

| item | where | value |
| --- | --- | --- |
| PCI ID table | `mmc_pci_id_table`, `mmc_drv.ko` `.data+0x2A0` | 1217:8520, 1217:8750, 1217:8751 |
| slot table | `.rodata+0xCE`, 6-byte rows `{vendor, device, s8 channel, pad}`, end at channel −1 | `{1217, 8750, 1}`, `{1217, 8751, 1}` |
| probe | `mmc_pci_sd_probe` `.text+0x8558` | the n-th matching table row selects the n-th PCI-bus slot; no row → `Not found a corresponding slot` (line 1579) |
| chip type | `.text+0x885C..0x8910` | 8750 → 2, 8751 → 3; only 8520 reads config `0xDC` and wants byte `0xDF` in 0x11..0x12 |
| slot → channel | `mmc_pci_regist` `.text+0x8BF8` | channel = slot-table byte +4 = 1 for both slots |
| IRQ | `mmc_pci_regist_irq_handler` `.text+0x8DD8` | `request_threaded_irq(pdev->irq, …, flags 0x80 = IRQF_SHARED)` |
| card detect | `mcmnd_core_getmmccddata` `mcmn_drv.ko` `.text+0x878` | MODEREAD `0xF2915010` bit 24 (MMC0/RM1), bit 26 (MMC1/RM2); a set bit means no card |
| write protect | `mcmnd_core_getmmcwpdata` `.text+0x788` | bit 25 (MMC0/RM1), bit 27 (MMC1/RM2) |
| sub-micro media decoders | av-cam `0x63AAD9F0` / `0x63AADB70` | link mode 1: slot A byte 2 bit 4 → media A, bit 5 → media B; mode read from config `+0x14` |
| link mode at run time | pointer `0x6467D1E8` → `0x645B09C0`, byte `+0x14` | `0x0C` → mode 0; the mode-1 decoders do not run on this body |

Both slot rows say channel 1, and RC1 has a single root port. So the two slots are one
two-function device below it [I: no schematic was read]. The driver's
`mmc_pci_multifunctionmutex_*` helpers and its shared IRQ are consistent with that.

## 4. Card reader: runs

| run | reader | card | result |
| --- | --- | --- | --- |
| p4-sm-reader (E0812) | 8520 | — | `Not found a corresponding slot`, probe fails |
| sd1 | 8750 only | — | binds as slot 0; `HW_WRAPPER … Legacy_ops is NULL (hw_id = 1)`, `Unused. ch = 1`, `slot is NULL`; `remove_cb(0)` |
| sd2 | 8751 only | — | symmetric: `hw_id = 0`, `ch = 0`; `remove_cb(1)` |
| sd3 | 8750+8751 | — | `0000:81:00.0` and `.1` enabled; no driver errors; `remove_cb(0)`, `remove_cb(1)` at 0.99 s |
| sd4, sd5, sd8, sd9 | 8750+8751 | slot 1 from boot | `[UHS-II]Host Ver = 2`, `isUSH2 = 0`, `High Speed mode`, `mmca10: p1` at about 1.8 s; after the notice the OSD stays black (MENU still opens; DISP, half-press and playback show nothing) |
| sd10, sd11 | 8750+8751 | slot 1 hot-inserted | re-enumeration at the insert, `mmca10: p1`, SLOT 1 icon |
| fin1–fin3 | 8750+8751 | slot 1 hot-inserted, then ejected | 3/3: `mmca10: p1` at 25.2 / 24.5 / 23.8 s, SLOT 1 icon; eject → `remove_cb(0)`, `remove_cb(1)` at 42.4 / 41.9 / 40.1 s, `NO CARD` |
| fin4 (final build) | 8750+8751 | slot 1 hot-inserted, then ejected | `mmca10: p1` at 24.8 s, SLOT 1 icon; eject → `remove_cb(0)`/`(1)` at 41.8 s |
| fin1–fin3, earlier build | 8750+8751, no slot A bit | slot 1 hot-inserted | 3/3: no re-enumeration, `NO CARD` stays |
| sd12 | 8750+8751 | slot 2 hot-inserted | no re-enumeration, `NO CARD` stays |

No run wrote to the card: every qcow2 overlay kept its initial 196,672 bytes (`qemu-img map`
shows no allocated cluster). The av-cam LOGB ring (`LOGB` record: PA `0x03085000`, size
`0x478000`) differs from a no-card run (nc7) by `A:\AVF_INFO`, `A:\AVF_INFO\AVIN0001.INP`,
`A:\AVF_INFO\PRV00001.BIN`, `A:\PRIVATE`, `A:/PRIVATE/SONY/GPS/*.LOG`, `ActionSetCurrentMedi…`,
`EntryStMediaChg` and `DestroyMedia`.

## 5. QEMU change (opt-in)

- `pcie-card-reader-device` (string; `0x8520` by default, or `0x8750`, `0x8751`,
  `0x8750+0x8751`). Any other value is refused. `+` is used because `,` separates `-M`
  options. Two functions get two SDHCI controllers, the multi-function header bit on
  function 0, and an OR gate into GIC 240.
- Optional drives `pcie-sd0` (function 0) and `pcie-sd1` (function 1) attach `sd-card`s.
  With either one present and no `miscreg`, MODEREAD `0xF2915010` reads bit 16 set (no Memory
  Stick), plus bit 24/26 (card detect, active low) and bit 25/27 (write protect) per function.
  `a6400-sd` and `pcie-sd0` together are refused, because both would own bit 24.
- With such a drive, sub-micro slot A byte 2 bit 4 (function 0) or bit 5 (function 1) follows
  the medium. Bit 4 is required by observation (§4). Bit 5 is by symmetry [A].
- `run.sh`: `PCIE_CARD_READER_DEVICE`. The build patch adds `select OR_IRQ` to `SONY_A6400`.

## 6. Observation, inference and limits

- **Observed:** key tables, screens, kernel log lines, card overlay sizes and LOGB strings,
  each from a named run above.
- **Static:** the ID and slot tables, the probe, the IRQ flags and the card-detect and
  write-protect bits come from this body's `mmc_drv.ko` and `mcmn_drv.ko`. The decoders and
  their mode switch come from its `av-cam.bin`.
- **Inferred:** one two-function device rather than two devices [I]. Slot 2 likely needs a
  detect source other than bit 5 / bit 26, not identified [I].
- **Unknown:** which code reads slot A byte 2 bit 4 on this body. The mode-1 decoder is idle
  (§3), but the bit changes the outcome 3/3 against 3/3.
- **Assumptions:** BAR1 is plain storage, and the subsystem IDs equal the device IDs [A,
  inherited from qemu-a7c]. The card-reader SDHCI is a standard QEMU SDHCI with
  `capareg 0x05e830b0`. It negotiates High Speed, not UHS-II [A: the driver printed
  `isUSH2 = 0` and took the legacy path].
- QEMU refuses read-only drives as SD cards, so the write-protect bits were only exercised in
  the writable state.

## 7. Next boundary

1. Why the firmware does not create the image database or write to an admitted card. Trace
   which task waits after `EntryStMediaChg` (LOGB record format, or `tcg_trace` on the media
   task). The orange icon with `----` points to a media state the firmware rejects.
2. Cold insertion: the black screen with a card present at boot.
3. Slot 2: find its detect source on this body.

## 8. Regression

- `tests/test_qemu_a7rm4a_card_reader.py`: 7 qtests. Two functions answer 8750/8751, and only
  function 0 carries the multi-function bit. The default stays a single-function 8520. A
  foreign ID is refused. Card detect follows the slot 1 and slot 2 media; an empty drive reads
  no card. Without reader drives MODEREAD stays unmodelled.
- `tests/test_qemu_a7rm4a_boot.py` and `tests/test_qemu_packaged_inputs.py` pass unchanged.
- The E0812 recipe without the new options still reaches `DMP_2D_Initialize` (run reg-e0812,
  19.1 s of wall time).
