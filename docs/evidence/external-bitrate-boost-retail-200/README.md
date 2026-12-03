# External receipt: Bitrate Boost on ILCE-6400 retail FW 2.00 (`8.2.5.7`)

Date: 2026-11-29 (GOP item and Mod Loader v2 runs: 2026-11-30). Contributor: the author of the pull request that adds this file, working with
AI assistants. Scope: a new RAM-only mod, `mods/bitrate_boost/` (`BitrateBoost.mod`), for the build
that Sony's public updater installs. This record is **not an upstream a6400 milestone**. It does
not change the a6400 status snapshot or its test count.

## Summary

| Area | Result |
| --- | --- |
| Sony's row lookup, start-parameter packing, open-complete and QoS code on the patched image (Unicorn) | Verified |
| All option combinations (48 since the GOP item); OFF restores the image byte for byte (Unicorn) | Verified |
| Wrong build header, foreign word in any checked row: zero writes (Unicorn) | Verified |
| Two wrong-address builds rejected (Unicorn) | Verified |
| Sony's recorder accepts the patched row and closes the clip (QEMU, mod writes replayed through gdbstub) | Observed through a stand-in only |
| `BitrateBoost.mod` loaded by Mod Loader v2 and switched from the real Mods menu (QEMU) | Verified with the `nfc-rfdet-idle` machine option (#678); 0 kernel BUGs in 15 Mod Loader boots ([below](#gop-item-and-mod-loader-v2-runs-2026-11-30)) |
| Encoder start message built by Sony's code with the mod ON (QEMU, read live) | HD 59.94p: 97.0/99.999/104 Mbit, level 5.1, M/N/Nd 3/15/30 (`Short`) or 1/15/30 (`Short no-B`); stock 50.0/59.998/64, level 4.2, 3/30/60 |
| Persistent storage: eMMC and Backup RAM against a fail-closed control with the same keys (QEMU) | No difference attributable to the mod |
| Real bitrate in a clip, encoder behaviour above 100 Mbps, card throughput | Not verified |
| Physical camera | Not used |

## Inputs

| Input | Size (B) | SHA-256 |
| --- | ---: | --- |
| `Update_ILCE6400V200.exe` (Sony public updater) | `314,230,712` | `ea460cbec5f8b62119630f0a653eeca4f4ffad887670e60c0fd9c0345e6b30a6` |
| `nflasha3_unpacked/av-cam.bin` | `16,674,456` | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `mods/ilce_6400_8257/BitrateBoost.mod` (this receipt) | `3,612` | `3db8e829b4a4741fa26af786dfbb6868f6d234cd969452f4a14e8f1b3f73cb62` |
| `mods/ilce_6400_8257/BitrateBoost.mod` (GOP item; used by the 2026-11-30 QEMU runs) | `4,288` | `e3fdd25087dfe734d834f74a1eac3443b495bab680095be942208912dc4fda32` |
| `mods/ilce_6400_8257/BitrateBoost.mod` (current: GOP item + restore fix) | `4,488` | `04813cd26ed7a47d0accc7cf33eebdc0f3aa94f84514aa7982723cbacb5573a8` |

No firmware is included in this change.

## What the mod changes

Sony's XAVC S start-parameter table `config_start_param_avc` is at av-cam VA `0x63E24648`
(file offset = VA − `0x635C6000`, PA = VA − `0x60000000`), stride `0x64`, 148 rows. At every record
start, Sony's lookup (`0x639C8AF8`) selects one row by size, stream type, frame-rate enum and quality
enum, and copies it into the encoder start message (`0x639C8258..0x639C83CE`) and into the
open-complete message that carries trace bitrate, target bitrate and CPB size to the recorder
(`0x639C9544`). Bitrates are stored as `(v + 1) << (scale + 6)`, CPB as `(v + 1) << (scale + 4)`.

| Menu item (default first) | Rows | Words |
| --- | --- | --- |
| HD 24-60p: `100 Mbps` · `Stock 50 Mbps` | 10–14 (1920×1080 59.94/50/29.97/25/23.98p, quality 13) | target/peak/CPB set to Sony's own 100M words (`00172068`, `7`/`00002FAE`, `5`/`00031974`, as in 4K rows 0/1/4); level `0x2A`/`0x29` → `0x33` |
| 4K 24-30p: `Stock 100 Mbps` · `150` · `200` · `240 Mbps` | 0, 1, 4 (3840×2160 29.97/25/23.98p, quality 11) | target/peak/CPB values; scales unchanged |
| HD Slices: `Stock (4)` · `8 (as 120p)` | 10–14 | slices 4 → 8, only together with HD 100 Mbps |

Values that Sony's code derives from these words (target / peak / CPB):

| Setting | Target (bit/s) | Peak, trace (bit/s) | CPB (bit) |
| --- | ---: | ---: | ---: |
| HD stock | 50,000,000 | 59,998,208 | 64,000,000 |
| HD 100 | 97,000,000 | 99,999,744 | 104,000,000 |
| 4K stock | 97,000,000 | 99,999,744 | 104,000,000 |
| 4K 150 | 145,499,968 | 149,995,520 | 155,999,744 |
| 4K 200 | 194,000,000 | 199,999,488 | 208,000,000 |
| 4K 240 | 232,800,000 | 239,992,832 | 249,600,000 |

Every tier stays inside the H.264 High@L5.1 VCL limits (MaxBR 300 Mbit/s, CPB 300 Mbit). The 60M
4K rows, the 1080p 100/120p rows, S&Q, proxy and AVCHD rows are not touched.

## Safety logic in the mod

- Build check: the `ORIL` header at `PA 0x035C6000` must read `0x644D3380` / `0x000CEE64` at
  `+0xB8` / `+0xBC` (the 8.2.5.7 image); otherwise `err=oril_hdr` and nothing is written.
- Read-only preflight of 93 words before any write: row identity (stream type, size, frame-rate
  enum, quality enum, scale words) of all 8 rows, and every target word must be stock or a known
  patched value; otherwise `err=preflight idx=..` and nothing is written.
- Each write is read back; on a write error every word is restored to stock independently (a failed
  restore write does not stop the others), then all 55 words are read back. The log reports the
  failed apply write (`at=`), failed restore writes (`rbf=`, first at `rbat=`) and words not stock
  after the read-back (`bad=`); `rb=fail` if any. Restore fix added after review; see below.
- OFF writes all 44 words back to stock. A power cycle reloads `av-cam.bin` from flash.
- One log line per ON/OFF/option change in `/tmp_bt/mods/bitrate_boost.log`.

## Verification

### Unicorn (`tests/test_bitrate_boost_mod.py`)

The compiled Thumb mod runs in Unicorn with `/dev/mem` pages mapped onto the av-cam image
(syscalls emulated: `open`, `write`, `close`, `mmap2`, `munmap`). On the same memory, Sony's code
runs unmodified: the lookup `0x639C8AF8..0x639C8D0E`, start-parameter packing
`0x639C8258..0x639C83CE`, open-complete `0x639C9544` to return, the QoS setter `0x63D5701E` and the
QoS update `0x639C9FC4` to return. Only two log routines, the stream-type predicates and the copy
routine (`0x63AB8098`, replaced by a host `memcpy`) are stubbed.

| Class | Needs | What it checks |
| --- | --- | --- |
| `TestBitrateBoostPackaging` | nothing | SHA-256, SMOD v2 header, SMNU trailer (3 items, cfg at bss+4), labels |
| `TestBitrateBoostSyntheticTable` | nothing | the mod alone on a constructed image with the ORIL header and the 8 stock rows: 16 combinations, byte-exact OFF, wrong header, foreign words |
| `TestBitrateBoostRealFirmwareUnicorn` | retail `av-cam.bin` under `firmware/extracted_a6400/` | Sony's code on the untouched image gives the stock values; all 16 combinations select the right row and carry the expected target/peak/CPB, level `0x33` and slices into the start message and the open-complete message; only table bytes change; OFF restores the whole image byte for byte; live option changes; idempotent ON; wrong build header; foreign words at rows 4, 14, 10 and 0 give zero writes; QoS (below) |
| `TestBitrateBoostMutation` | `arm-linux-gnueabi-gcc` | packages rebuilt with the table at +4 bytes and at +1 row: `err=preflight`, nothing written, value checks fail |

Local result (Ubuntu VM, `~/venv` Python, unicorn 2.1.4, retail image staged): `Ran 14 tests, OK`
(3,612 B package); with the GOP item: `Ran 15 tests, OK`, 48 combinations; with the restore fix
(`04813cd2…`): `Ran 16 tests, OK`.
Without the retail image: 6 tests, 1 skipped (the real-firmware class).

Mutation checks on the test itself (run with `PYTHONDONTWRITEBYTECODE=1`, each reverted): a 4K 200
CPB expectation off by one, the table address moved by one row, a wrong stock level, and a
"not AVC" stream-type stub each make the suite fail.

Rebuild: `bash mods/bitrate_boost/build_wsl.sh OUT` with `arm-linux-gnueabi-gcc` 15.2.0
(Ubuntu 15.2.0-16ubuntu1) gives the packaged file byte for byte (`3db8e829…`).

### QoS clamp at av-cam `0x639CA06C`

Sony's QoS update (`0x639C9FC4`, called from the start-parameter builder at `0x639C89BE` with the
QoS object at `obj+0xE8A0`) returns at once unless the QoS object is valid. When it is, the target
becomes `min(qos+0x9C, qos+0xA4)` (`0x639CA06C..0x639CA07C`), that is min(target, trace bitrate),
and is written into the start message as an override. The QoS fields are written only by Sony's
setter `0x63D5701E`, reached through `0x63D56992` from `action_set_qos_static_command` (call at
`0x639D0280`) and `action_set_qos_dynamic_command` (call at `0x639D018C`), i.e. after a
`SET_QOS_PARAM` message.

In Unicorn: no QoS message → no override; message (200,000,000, trace 99,999,744) → 99,999,744;
(200,000,000, 200,000,000) → 200,000,000; (97,000,000, 99,999,744) → 97,000,000. In the two
emulated recordings below, the QoS object was not valid (all flags 0) mid-recording, so no
`SET_QOS_PARAM` message occurred there. Whether a camera sends one during card recording is not
known; if it does, the target is capped at the trace bitrate of the row.

### QEMU: recorder with the mod's writes replayed (stand-in)

Emulator of [E0786](../0786-qemu-f01-packaged-fsys-media-flows.md), packaged retail inputs,
headless movie flow (as `python -m tools.research.qemu_wbi_media_flows movie`) with a gdbstub. After
boot and card repair, the 30 words that `BitrateBoost.mod` writes for the default options were
written to guest physical RAM through the gdbstub (`Qqemu.PhyMemMode:1`), and read back. These 30
words were taken from the compiled mod's ON in Unicorn and are equal to it word for word. Then a
15 s recording, a 512 MiB RAM dump mid-recording, stop, and the stock words written back.

| | Stock run | Replayed run |
| --- | --- | --- |
| gdb writes | — | 30/30, readback OK; table restored after stop equals before |
| Kernel BUG during the run | none | none |
| Encoder parameter object (RAM) | PA `0x0411E998`, row pointer `0x63E24A30` (row 10) | same |
| QoS object | not valid | not valid |
| Open-complete trace / target / CPB in RAM (3 copies) | 59,998,208 / 50,000,000 / 64,000,000 | **99,999,744 / 97,000,000 / 104,000,000** |
| Clip | `C0001.MP4`, 4,197,693 B, `c809a657…` | `C0001.MP4`, 4,197,693 B, `ed05c461…` |
| Video track | 1920×1080, avcC High / level 42, 30 samples, 8,487 B | identical |
| `C0001M01.XML` | `AVC_1920_1080_HP@L42`, 59.94p | identical except times and UMID |

All 101 differing MP4 bytes are creation times and UMID-related metadata. With the replayed words,
Sony's software selected the patched row, carried the raised values into the open-complete message,
recorded and closed the clip normally. The emulator's encoder is a fixed stub that ignores every
start parameter (hard-coded 1080p High@L4.2 stream), so clip bytes and size say nothing about
bitrate.

In this first round `BitrateBoost.mod` itself did not run in QEMU (it did on 2026-11-30, see the
next section). Two `rear_panel.py --loader` boots on the E0786
inputs (touchscreen on and `--no-touchscreen`) staged the mod and then hit the kernel BUG in Sony's
NFC driver (`nfc_event.c:319`, thread `nfc_rsrc_event_`) at 33.99 s and 33.97 s guest uptime,
before the Mods menu was usable; the same BUG is recorded in the
[Open Gate retail receipt](../external-open-gate-retail-200/README.md) and listed as open in
[E0789](../0789-qemu-f01-raw-jpeg-capture-and-shutter-determinism.md). The panel's
`--loader needs --inputs` guard was relaxed locally for those runs only (not part of this change).

## GOP item and Mod Loader v2 runs (2026-11-30)

**GOP item** (`Stock` · `Short` · `Short no-B`): row words `+0x1C` (M | N << 16) and
`+0x20` (Nd | flags | slices) of rows 0, 1, 4 and 10–14 of `config_start_param_avc`
(VA `0x63E24648`). Sony's marshaller `0x639C8258` copies M, N, Nd unchecked into the start message
(`cmd+0x94/+0x98/+0x9A`). Short: N = largest multiple of M ≤ N/2, Nd = 2N (4K 24–30p and HD
24–30p: 6/12; HD 50p: 12/24; HD 59.94p: 15/30). Short no-B: same with M = 1. N = 1 is not offered.

Package with the GOP item: 4,288 B (`e3fdd250…`); preflight 104 words, OFF restores 55.

Restore fix (after review): 4,488 B (`04813cd2…`), rebuilt twice byte for byte. Before, the
rollback after a failed write reused the apply loop, so one failed restore write skipped every
later restore. Now each word is restored independently and all 55 are read back.
`test_rollback_continues_past_a_failed_restore_write` makes one word refuse writes (row 10 M/N):
the apply fails there, its restore fails, every other word is back to stock and the log says
`rb=fail at=08 rbf=1 rbat=08 bad=1`; the test fails on `e3fdd250…`. **The QEMU runs in this
section used `e3fdd250…` and were not repeated with `04813cd2…`.** The fix changes only the
write-error path, which those runs never reached (every logged apply was `st=ok`); the Unicorn
suite runs the current package.
`tests/test_bitrate_boost_mod.py` (15 tests) runs Sony's lookup, marshaller and open-complete
code on the retail image for all 48 option combinations (HD × 4K tier × slices × GOP), reads
M/N/Nd from Sony's start message, and checks the GOP words in the preflight (a foreign word at
row 12 `+0x1C` or row 1 `+0x20` gives zero writes). The same tests fail on the previous package
(`3db8e829…`) for every GOP combination.

Emulator: `sony-a6400` with the `nfc-rfdet-idle` option (#678) and the continuous audio ring
pointer (#744), E0786 packaged inputs, rear panel with `--loader` (its `--inputs` guard relaxed
locally for packaged inputs; not part of this change). These runs also loaded `MovieNR.mod`
(`mods/movie_nr/`, proposed separately): `pk` with both real packages, `ct` with fail-closed
wrong-address builds of both. Its own receipt covers that mod; the persistence result below bounds
both mods together.

### QEMU runs

Flow per run: paused start → copy of the eMMC overlay ("before") → boot → SD insert → RAM dumps T1
→ menu keys → T2 → REC → stop → T3 → T4 → power lever OFF → 40 s → T5 → SD removed → quit.
Dumps: Backup RAM (PA `0x02E80000`, `0x118484` B), table rows, NR working copy, NR output structs.

| Run | Mods | Result |
| --- | --- | --- |
| `pk` | real `BitrateBoost.mod` + `MovieNR.mod` | `BB_ON … gop=1 st=ok w=16`, `NR_ON … st=ok now=00000000/01020000`; clip `C0001.MP4` 4,197,941 B valid; 0 kernel BUGs |
| `ct` | wrong-address builds of both (same names, same menus) | `BB_ON … err=preflight idx=10`, `NR_ON … err=got`; clip 4,197,977 B valid; 0 kernel BUGs |
| `p1`, `p2` | real, TCG trace plugin | start message (above); `NR::CalcOnOff` `ApiIdx` 7 in live view and while recording |
| `of` | real; ON then OFF from the menu before recording | `BB_OFF … st=ok w=46 u=9`, `NR_OFF … st=ok now=01010101/01020001`; table and NR working copy byte-identical to T1; Sony's NR output back to `01 01 01 01 01 00`; the following clip has the stock layout (4,197,977 B, chunks of 30) |

The clip of `pk` holds 75 video samples in chunks of 15 (`stsc` 2 entries, last 15); `ct` holds
90 in chunks of 30: Sony's muxer used the N it was given. The encoder is a stub that emits a fixed
1080p stream, so this says nothing about the encoded GOP.

### Persistence check (pk against ct, same keys)

| Store | pk | ct |
| --- | --- | --- |
| eMMC overlay, all guest writes | `/setting` 843,935 B, `/tmp` 1,958,195 B, raw `nflasha4` 25,084 B | `/setting` 843,935 B, `/tmp` 1,958,195 B, `nflasha4` 25,105 B |
| `/setting` files changed | `Backup.bin` rewritten (save count 2), `Backup.bak` created (count 1), empty `gps/` | same |
| Saved `Backup.bin` / `.bak` vs packaged | 8 bytes: `+0x8`, checksum `+0x20..0x21`, count `+0x2C`, `+0x65E00..03` | same offsets |
| Saved `Backup.bin` pk vs ct | differ only at checksum `+0x20` and `+0x65E00..03` | |
| Backup RAM, mods switched ON (T1 → T2) | 1 byte: `0x64B80` | 1 byte: `0x64B80` |
| Backup RAM, whole run (T1 → T5) | 59 bytes; **0** outside the bytes that also change in the control runs (`ct` and an earlier control `c1`) | 83 bytes |

- Both Backup saves happen early in the boot (their content matches the packaged file except the
  8 bytes above, not the later RAM state). The power lever does not reach backup.ko's save in this
  emulator (as in E0797), so the Backup RAM comparison is the relevant one: what a camera would save
  at power-off is the Backup RAM, and the two mods change none of its bytes. The saved file is not a byte-exact copy of Backup RAM, so this comparison is evidence for the power-off save, not proof.
- `0x64B80` changes by itself every few seconds with no input (measured), in both runs.
- `nflasha4` starts with `CMMeX` and holds Sony's clip records; the 66 bytes that differ between
  runs sit in the record of the recorded clip, whose size differs.
- `/tmp` (`nflasha10`) is written identically in byte count by both runs.

### Emulator follow-ups (separate emulator changes)

Two `qemu-a6400` changes proposed separately make these clips measurable. Neither is needed by
this mod; they are listed so the numbers can be traced.

| Change | BitrateBoost HD 100, GOP Short, 59.94p (QEMU) |
| --- | --- |
| Opt-in IMOLA `codec-limits=on` (E0802) | video track 96.996 Mbit/s for the 97 Mbit/s target, SPS `level_idc` 51, IDR every 15 pictures (1, 16, 31, 46, 61); no class B/C reference exceeded with a U3 card reference |
| XDMAC descriptor chain (E0804) | 75 of 75 packets decode with zero FFmpeg errors (before: only the IDR pictures) |

Both are the emulator's own model output (fixed-content filler pictures), not an encoder
measurement.

## Boundaries

- No physical camera was used. Whether a body runs `8.2.5.7` or `8.2.6.0` is not visible in the
  menu (both show 2.00); the mod refuses any other build with `err=oril_hdr`.
- The emulator's encoder is a stub (or, with `codec-limits=on`, a model that
  pads to the requested rate). Not verified: the real bitrate of a clip, the SPS level written by
  the encoder, the GOP the encoder firmware really runs (including `M = 1`), encoder
  behaviour above 100 Mbit/s (HD 100 with 4 slices doubles the per-slice rate of Sony's HD 50M
  rows), stream-buffer headroom, card throughput.
- Card need at the peak rate plus LPCM audio (0.192 MB/s), before file-system overhead: HD 100
  ≈ 12.7 MB/s; 4K 150 ≈ 18.9, 200 ≈ 25.2, 240 ≈ 30.2 MB/s. 240 exceeds the V30 minimum of 30 MB/s
  (SD Video Speed Class, class B context, not a limit): use V60/V90 cards for 200 and 240. Sony
  admits cards by the menu quality. Test 150 before 200 or 240.
- File metadata keeps Sony's names (`AVC_1920_1080_HP@L42`, quality enum), and the remaining-time
  estimate still assumes the stock bitrate.
