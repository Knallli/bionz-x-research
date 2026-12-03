# External receipt: Movie NR (`MovieNR.mod`) on ILCE-6400 retail FW 2.00 (`8.2.5.7`)

Date: 2026-11-29/30. Contributor: the author of the change that adds this file, working with AI
assistants. Scope: a new RAM-only mod `mods/movie_nr/` with two options for the two YC NR blocks
Sony computes every frame, the CamShadow persistence finding that shaped it, and persistence checks
in the E0786 emulator. This record is **not an upstream a6400 milestone** and does not change the
status snapshot or its test count. **No physical camera, no recorded picture, no measured image
quality.**

## Summary

| Area | Result |
| --- | --- |
| `MovieNR.mod` loaded by Mod Loader v2 and switched from the real Mods menu (QEMU) | Verified (machine option `nfc-rfdet-idle=on`, #678) |
| Block 1 (`CAMNRMOV`) output computed by Sony's code with `Movie NR` = `Off` (QEMU) | six stage switches `00` (stock `01 01 01 01 01 00`), both pipelines, also while recording |
| Block 2 (`CAMNRSTL`) with `2nd NR block` = `Off` (QEMU) | its outputs `00`; the hardware parameter buffer `0x6440A550` holds `00 00 00 00 01 00` (Sony's own all-off state) |
| CamShadow save of the cleared switches into Backup | Found with the earlier package `a58fc104…` (NR off survived a reload with the mod OFF); fixed: while ON the CamShadow slot points at the Backup live copy. QEMU (package `04a8db1a…`, run `nf`): a save, a save-all and a reload left Backup stock. Shipped package: Unicorn only (the QEMU run was not repeated with it) |
| Persistent storage: eMMC and Backup RAM against fail-closed controls with the same keys (QEMU) | No difference attributable to the mod |
| Image effect of NR | Not verifiable: the emulator's ISP applies no NR |
| Physical camera | Not used |

## Inputs

| Input | Size (B) | SHA-256 |
| --- | ---: | --- |
| `nflasha3_unpacked/av-cam.bin` | `16,674,456` | `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `mods/ilce_6400_8257/MovieNR.mod` (this change, after the review fixes) | `4,564` | `bbb0f391a3e147fd64d645087e163b4c317429cab3f8c5ee4524d465c0936f92` |
| previous package, both blocks (QEMU run `p1`) | `3,880` | `c559e9be40163bab5789b786ecd1af6c0dbf3dcb377f8630bb92a6aa1909c433` |
| earlier package, block 1 + CamShadow redirect (QEMU run `nf`) | `2,756` | `04a8db1a6de3e8a9099bcb718f874969062c333c92c94d425fed3a52c1f908c2` |
| earlier package, block 1 only (the CamShadow finding; runs `pk`, `ct`, `of`, `nb`…`ne`) | `1,700` | `a58fc104…` |
| Mod Loader v2 build | — | `mlv2-fw200-build-1` (`core_load edb08afb`) |

Emulator: `sony-a6400` with the `nfc-rfdet-idle` option (#678) and the continuous 48 kHz audio
ring pointer (#744), E0786 packaged inputs, rear panel with `--loader` (its `--inputs` guard
relaxed locally for packaged inputs; not part of this change). No firmware is included in this
change. Some runs also loaded other mods proposed separately (`BitrateBoost.mod` in `pk`/`ct`/`of`,
`SLog3Ext.mod` in `p1`/`c1`); the persistence results bound those mods together with this one.

## Block 1 (`CAMNRMOV`): what `Movie NR` = `Off` changes

**Movie NR Off**: `CAMNRMOV::job_YC_CalcParam` (`0x6397EB20`) runs every frame and calls
`NR::CalcOnOff` (`0x6397CA18`); for `ApiIdx` 2/4/7 it copies bytes 0..5 of the NR working copy
(VA `0x64338B70`, through GOT slot `0x645A6B04`; filled at boot from Backup property `0x3002E`,
`Backup.bin` offset `0x36448`) into the movie NR output. ON saves 8 bytes and clears bytes 0..5;
OFF writes the saved bytes back.

The working copy belongs to CamShadow, av-cam's Backup shadow manager (`0x638F0A10..0x638F1C00`):
index 130 of its pointer table (`0x64542360`, slot `0x64542568`) and of its id tables
(`0x64541DF4` NTSC → `0x3002E`, `0x645420A4` PAL → `0x300D7`). CamShadow copies the working copy
**back** into Backup in `CamShadowWriteBackup(bkid)` (`0x638F1738`; bkid 0 = all 169 properties via
`CamShadowWriteBackupAll` `0x638F1078`), reached from adjust command `0x0404/0xE2`
(`G_SAVE_CAMSHDOW_TO_BKDATA`, Linux name in `libsencore.so`, sent e.g. by `/usr/bin/adjstctl.elf`),
and in `CamShadowFinalize` (`0x638F1548`), which av-cam's teardown task 8 (`0x635DDD50` →
`0x638E9CA4`) calls. A save while ON would store the cleared switches in Backup, so "NR off" would
survive a power cycle (shown in QEMU with the earlier package `a58fc104…`, see [Persistence through CamShadow](#persistence-through-camshadow-qemu-2026-11-30)).
While ON the mod therefore also points the CamShadow slot at the property's live copy in Backup RAM
(VA `0x62EB6448` NTSC / `0x62ECADD4` PAL; Backup RAM is mapped by the kernel at PA + `0x60000000`
like av-cam itself, `memrsv=0x1A5E000@0x02E68000`): a CamShadow save then copies Backup onto itself.
ON first checks the slot, the id for the current NTSC/PAL flag (`0x6448FBB4`) and that the working
copy equals the Backup live copy (12,544 B, Backup RAM mapped read-only). OFF restores the bytes,
then the slot.
Since the PR #863 review (2026-11-30) every ON and every option change re-reads the slot: if it no
longer holds the live copy, the saved words are written back first and the ON is redone (preflight,
redirect, save) or refused (`cs_lost`, slot elsewhere: left alone, `err=cs_tab`). OFF writes every
saved word back, past a failed one, and gives the slot back only once all are back; whatever could
not be restored stays pending (saved words and redirect kept), is retried by the next OFF or ON, and
that OFF logs `st=fail err=restore` / `st=fail err=cs_restore`, never `st=ok`. An ON never saves
words while a restore is pending, so a failed restore cannot turn cleared switches into the saved
"stock". The log's `cs=` is the slot value read at the end of the call. Every Backup write of the property also triggers Sony's change callback `0x63D3A6E0`
(registered for all 169 properties by `CamShadowRegisterCallbacks` with the working-copy address),
which copies the Backup data into the working copy: after a CamShadow save while ON the switches
come back on (nothing persists; the mod is undone until OFF/ON).

Every word the mod writes lies in av-cam RAM (the NR working copy at PA `0x04338B70` and the
CamShadow slot `0x04542568`). None is inside the Backup RAM image (PA `0x02E80000..0x02F98483`,
the `Backup.bin` size); the mod maps four Backup RAM pages read-only.

## Block 2 (`CAMNRSTL`)

- Calculation: `job_YC_MovItp_CalcParam_Sync` (`0x6397137C`) calls `CAMNRSTL::job_YC_CalcParam`
  (`0x63977E7C`, `ApiIdx` 2) before `CAMNRMOV` every frame. Its on/off routine `0x63975820`
  (`ApiIdx` 1/2) fills `out+6..+13` and `out+0xFC..+0xFF`: six bytes copied from working copy
  `+0xA60..+0xA65` (`out+6`, `+12`, `+11`, `+10`, `+0xFF`, `+0xFE`) and six gates comparing the query
  `param+0x5E` with halfword tables indexed by the bank `param+0x5C`: `+0x1B00` (`q < t` → `out+13`),
  `+0x1B10` (`q < t` → `out+8`), `+0x1B20` (→ `out+7`), `+0x2FA0` (→ `out+9`), `+0x1B30` (→ `+0xFC`),
  `+0x1B40` (→ `+0xFD`), all `q >= t`. `CamNrOnOff == 1` (`0x63977F54`) zeroes all twelve instead.
  Stages computed after it: `CalcNrBase` `0x63976580`, `CalcCnr` `0x63977750`, `CalcPbx` `0x63976C44`,
  `CalcNrLfnr` `0x63977D44`, `CalcNlap` `0x639770BC`, `CalcDebug` `0x63975AEC` (Sony log strings).
- Hardware path: the set sequence `0x639A2514` calls `0x63975B98`, which runs `SetNrOnOff`
  (`0x63975A4C`; log text `pbxh_on`, `pbxh_null`) on the switches and copies the `CAMNRSTL` output
  into a hardware parameter buffer (`0x6440A550` in QEMU); `0x6397CE24` copies the `CAMNRMOV` output
  into another (`0x644518EC`). Enables: `hw[0] = out+8`, `hw[1] = out+7`, `hw[2] = out+0xFC`,
  `hw[3] = out+0xFF` (`pbxh_on`), `hw[4]` = `pbxh_null` (`out+0xFE`) when `pbxh_on` is 1 and its inverse
  when `pbxh_on` is 0, `hw[5] = out+0xFD`.
- QEMU traces (runs o1, o2, plugin): the set sequence ran in live view (6.9 calls/s) and its call
  counter rose by 200 between t = 403 s and t = 452 s, a window that holds the 40 s recording
  (t ≈ 411–451 s); at 6.9/s the calls outside the recording account for about 60 of them, so it kept
  running while recording (inference from the rate); live view, PP off: `hw = 01 00 00 01 00 00`, switches `01 00 01 00 01 01 01 01`, `+0xFC..FF`
  `00 00 00 01`; right after the recording: `01 01 01 01 01 00`, all switches on. `ApiIdx` 2 in every
  logged `CalcCnr` call. The `E1988` gain helper `0x639753CC` never ran in the movie path.
- Stock tables (packaged Backup = QEMU working copy): `+0xA60` `01 01 01 01 01 00`; `+0x1B00`
  `FFFF ×5`; `+0x1B10` `0400 1000 0510 0510 0510`; `+0x1B20/30/40` `02F0 1000 03F0 03F0 03F0`;
  `+0x2FA0` `0000 1000 0000 0000 0000` (banks 0..4, banks 5..7 zero). Bank 1 in QEMU live view.
- Storage: Backup property `0x3002E` (CamShadow index 130), the same working copy as block 1. The
  chroma strengths in `CalcCnr` come from the same copy (`+0xAF0` gain knots; banks at `+0x1F50`,
  `+0x1FA0`, `+0x1FD0`, `+0x2000`, …): a noise-model threshold `sqrt(…)·a` (E2341) with `a`, `b` read
  there. Their polarity was not measured, so no "low" setting was built.

## `2nd NR block` option

Package 3,880 B, `c559e9be…` (the one QEMU run `p1` used; the shipped package keeps the same
writes and adds the ownership checks above); options
`Movie NR` (`Off` default, `Stock`) and `2nd NR block` (`Stock` default, `Off`). `Off` for block 2
writes `0` to `+0xA60..+0xA65`, `0` to `+0x1B00`/`+0x1B10` and `0xFFFF` to `+0x1B20`/`+0x1B30`/`+0x1B40`/
`+0x2FA0` (8 banks each): 26 words. Unicorn (`tests/test_movie_nr_mod.py`, 27 tests): Sony's
`0x63975820` returns the stock twelve bytes before ON (checked against an independent model for banks
0..7 and 15 queries), all zero with block 2 `Off`, stock after OFF; Sony's `SetNrOnOff` publishes
`00 00 00 00 01 00`; option changes while ON; odd switch bytes keep block 2 stock; Sony's
`CamShadowWriteBackup` while ON keeps Backup stock, and stores `00 ×6` at `+0xA60` without the redirect.
Boundary: the four `q >= t` gates are closed with `t = 0xFFFF`, so a query of exactly 65,535 still
passes them (Unicorn on the retail routine, all 8 banks: outputs not all zero at `0xFFFF`, all zero at
`0xFFFE`). Block 2 is all-off for queries 0..65,534; whether the movie path can produce 65,535 is
not known (QEMU live view used bank 1 with queries far below).

QEMU run p1 (Mod Loader v2, real Mods menu, `2nd NR block` = Off, `Movie NR` = Off, ON; then PP8,
15 s recording, power lever): log `NR_ON rsn=1 mov=o stl=o st=ok w=0000001a …`; both `CAMNRSTL`
outputs `00 ×8` / `00 ×4`; hardware buffer `0x6440A550` = `00 00 00 00 01 00` + `00 ×8`;
`CAMNRMOV` buffer `00 ×6`; CamShadow slot `0x62EB6448`; Backup live copy of `0x3002E` stock at T1…T5.

## Verification of block 1

### Unicorn

- `tests/test_movie_nr_mod.py` (earlier package): 11 tests. Sony's `NR::CalcOnOff` on the retail image returns the
  stock switches before ON, `00×6` for `ApiIdx` 2/4/7 after ON, unchanged values for `ApiIdx`
  0/1/3/5/6, stock after OFF; per-unit switch values restored as found; wrong build header, wrong
  GOT value, a switch byte not 0/1, and a wrong-slot build write nothing; only the ORIL, GOT and
  working-copy pages are mapped.

- `tests/test_movie_nr_mod.py` (package `04a8db1a…`): 20 tests. In addition: Sony's
  `CamShadowWriteBackup(0x3002E)` on the retail image (Backup_write modelled as a copy into the
  Backup live copy) saves from the Backup live copy while ON and leaves Backup stock; with the slot
  put back on the working copy the same save stores `00×6` (red check); PAL uses `0x300D7`'s live
  copy; wrong slot, wrong id, NTSC/PAL flag not 0/1, working copy out of sync with Backup and a
  wrong-slot build write nothing; OFF leaves a slot someone else moved; every Backup RAM page is
  mapped `PROT_READ` and Backup is never written.

The shipped package (4,564 B, `bbb0f391…`) passes 36 tests in `tests/test_movie_nr_mod.py` (block 1,
CamShadow and block 2). The 9 added for the review cover: ON after an OFF that found the slot put
back, an option change after the slot was put back (synthetic, and Sony's `CamShadowWriteBackup` on the
retail image still saving from the Backup live copy), an option change with a foreign slot, a failed
slot restore and a failed word restore (reported as `st=fail`, retried, never re-saved as stock), and
the `0xFFFF` query boundary. None of the QEMU runs in this record used the shipped package.

### QEMU runs (Mod Loader v2, real Mods menu)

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
| Backup RAM, whole run (T1 → T5) | 59 bytes; **0** outside the bytes that also change in the control runs (`ct`, `c1`) | 83 bytes |

- Both Backup saves happen early in the boot (their content matches the packaged file except the
  8 bytes above, not the later RAM state). The power lever does not reach backup.ko's save in this
  emulator (as in E0797), so the Backup RAM comparison is the relevant one: what a camera would save
  at power-off is the Backup RAM, and the two mods change none of its bytes.
- `0x64B80` changes by itself every few seconds with no input (measured), in both runs.
- `nflasha4` starts with `CMMeX` and holds Sony's clip records; the 66 bytes that differ between
  runs sit in the record of the recorded clip, whose size differs.
- `/tmp` (`nflasha10`) is written identically in byte count by both runs.

### Dither read (QEMU, trace plugin)

`GetDitherMode` (`0x63984BE8`) returned mode 2 for `ApiIdx` 16 and 18 before and during the
recording (index 17 → mode 0 once, at boot). All its callers and all four `CalcDither` callers sit
in `SHD::GetBaseData` / `SHD::job_YC_CalcParam` / `SHD::job_YC_SetParam` (lens shading). No dither
change was built.

## Persistence through CamShadow (QEMU, 2026-11-30)

| Run | Mod | Action | Backup RAM `0x3002E` bytes 0..7 | Working copy |
| --- | --- | --- | --- | --- |
| `nb` | `a58fc104…` ON | Long Exposure NR, High ISO NR, ISO, Picture Profile, movie File Format, Record Setting, NTSC/PAL | `0101010101000201` after every change | `00…` |
| `nc` | wrong-GOT control | same keys | `0101010101000201` | `01…` |
| `nd` | `a58fc104…` ON, trace | High ISO NR, NTSC→PAL | unchanged; no CamShadow call, no `0x0404/0xE0..0xE2` | `00…` |
| `ne` | `a58fc104…` ON, trace | `adjstctl.elf 0x0404 0x00e2 d:0x0003002E` | **`0000000000000201`** | `00…` |
| `ne` | then OFF, `0x00e1` reload | (= the boot read) | `0000000000000201` | **`00…` with the mod OFF** |
| `nf` | `04a8db1a…` ON, trace | `0x00e2` single, `0x00e2` all (bkid 0), `0x00e1` | `0101010101000201` | single/all: back to `01…` (callback); load: `00…` |
| `nf` | OFF, then `0x00e2` | | `0101010101000201` | `01…`, slot `0x64338B70` |

Menu changes write their own Backup properties (from Linux), never `0x3002E`/`0x300D7`; `nb` vs `nc`
differ only in units `0x010713E2/E4` (47-byte blobs that change in every run) and the `0x00280014`
counter. The power lever and the NTSC/PAL reboot did not run task 8 in QEMU (no `CamShadowFinalize`
in the trace) and no Backup save after boot reached `/setting`, so the teardown save is shown by
code, not by a run.

## Persistence with both blocks (p1 = MovieNR and SLog3Ext ON through power-off, c1 = fail-closed builds, same keys)

| Check | p1 | c1 |
| --- | --- | --- |
| Mod logs | `st=ok` (MovieNR 26 words, SLog3Ext 8) | `err=got`, `err=slot` |
| eMMC written | 2,800 ranges, 2,827,235 B | 2,800 ranges, 2,827,236 B |
| `/setting` files | `Backup.bin` rewritten, `Backup.bak`, `gps/` | same |
| Saved `Backup.bin`/`.bak` vs packaged | `+0x8`, `+0x20..21`, `+0x2C`, `+0x65E00..03` | same offsets |
| Saved `0x3002E` (offset `0x36448`) | = packaged | = packaged |
| Backup RAM `0x3002E` live copy T5 vs T1 | identical | identical |
| Backup RAM bytes changed only in p1 | 6 (`0xBE02A`, `0xBE03F`, `0xBE043`, `0xBE08A`, `0xBE09F`, `0xBE0A3`) | — |

The six bytes changed during the recording; a stock run without mods (o2) changed the same six
offsets during its recording, so they are Sony's recording bookkeeping, not the mods (inference from
that control). The power-off save does not reach `/setting` in this emulator (as in E0797); the
Backup RAM comparison is evidence for it, not proof.

## Boundaries

- No physical camera. The emulator's ISP applies no NR to the picture: QEMU shows computed
  switches and hardware parameter buffers, not the image. Noise and detail on a real body are
  unknown.
- After a movie stop the emulator's rear UI shows only the live-view colour and ignores keys, so
  menu OFF was checked in run `of`, before recording.
- `NR::CalcOnOff`'s `ApiIdx` on a real body while recording is unknown (7 in QEMU).
- The six block-1 switches are not mapped to named stages; `Off` turns all of them off. Which stage
  each `CAMNRSTL` switch controls is not decoded beyond the `pbxh` pair; luma vs chroma is unknown.
- The block-2 tables are also read by a sibling routine near `0x63979940` (not in the movie path in
  QEMU) and by the still path for `ApiIdx` 1/2; while ON and `Off`, those reads see the off state too.
- What starts av-cam's teardown task 8 (and so `CamShadowFinalize`) on a real body is not
  identified; it did not run on the emulator's power lever or NTSC/PAL reboot. The redirect makes
  that save harmless either way (shown by code and Unicorn, not by a run).
- The power-off save does not reach `/setting` in this emulator (as in E0797); the Backup RAM
  comparison is evidence for it, not proof.
