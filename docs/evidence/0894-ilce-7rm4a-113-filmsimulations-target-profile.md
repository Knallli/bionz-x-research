# E0894: ILCE-7RM4A 1.13 FilmSimulations target profile (`a7rm4a_113`) from QEMU captures

- **Date:** 2026-12-11
- **Status:** static analysis of the 1.13 images, live `-M sony-a7rm4a` `pmemsave` dumps, Unicorn, and
  QEMU runs of the packed mod, including PP Off and PP8 picks by touch (§6). **No camera.**
- **Firmware:** as [E0893](0893-ilce-7rm4a-113-avcam-libobj-libmpr-mod-ports.md): `av-cam.bin` SHA-256
  `44e0c17bde9477fca8e2b3b6c2b0c93f309491a78134a4ec230dceeecb9c49fa`, `libObj.so` reference base
  `0x05D18000`. Firmware, dumps and packed `.mod` files are never committed.
- **Supersedes:** E0893 §6 ("Not ported: FilmSimulations").

Tags: [S] static; [D] read from QEMU `pmemsave` dumps; [U] Unicorn; [C] QEMU run; [I] inference.

Dumps (git-ignored, `artifacts/qemu-work/a7rm4a/runs-e0893/`): QMP `pmemsave 0x035C6000 0x01C00000`
(28 MiB) in live view, `liro_dump_a.bin` and `liro_dump_b.bin` 8 s apart with PP Off; `pp_off.bin`
with the Picture Profile popup open on Off; `pp_8.bin` and `pp_8_b.bin` after selecting PP8 and leaving
the menu (the screen shows `PP8`, D-R off).

## 1. Static fields [S]

| Field | Value | Method |
| :--- | :--- | :--- |
| `ec_gamma_pa`, `fc_gamma_pa`, `record31_ec_pa` | `0x03EB5EF0`, `0x03EF3F1A`, `0x03EB41FC` | Content search of the ILCE-7C 2.03 `EC_REC28_V1` (u32), `FC_TBL0` (u16) and record-31 tables: one hit each. EC is u32 (`ec_is_u16 = false`). Record 31 agrees with E0893. |
| `event_push_va` | `0x065C61D8` (resume `+0xD`) | `.dynsym` `EventManager::push` (+`0x8AE1D9`). The 12-byte prologue also matches at +`0xA42778`; the symbol decides. |
| `render_end_va`, `ppf_submit_va` | `0x06418D4A`, `0x06499CC0` (resume `+0xD`) | The only match of each 12-byte prologue. |
| `pa_to_va_va` | `0x064ABC61` | `find_pa_to_va --unicorn`: `va_to_pa` at `0x064ABC91`, null-singleton check PASS. |
| `view_mgr_va`, `id_gen_get_va` | `0x07189284`, `0x05E6A7E7` | `.dynsym` `pViewManager` (+`0x1471284`) and `IdGenerator::Get` (+`0x1527E7`). |
| `movie_cc_dispatch_va` | `0x63DEDAD6`, `70b505460c4626f590fa2846` | 44 functions in `av-cam.bin` share the `70b5 0546 0c46 bl 2846` prologue; this is the one that 14 of the 24 `CC_MonLV` vtable entries reach (directly or one `bl` deep). Its neighbour at `+0x3E` matches the 7M3's neutral setter at `+0x36` [I]. |
| `cc_buf_idx_pa` | `0x04578083` | Double-buffer getter `0x63B0FAA0`: `movw r0,#0x1250` (stride), selector byte `0x04578083`, buffer 0 `0x04488ED4`. Three other getters have the same shape with other strides. |
| `refadr0_pa` | `0x0456DA3C` | `av-cam.bin` stores the colour-mode base `0x6450A79C` at `0x64623680`; the words after it include `0x6456DA3C`, `+0x634`, `+0x6A0`, `+0x768`, the same spacing as the ILCE-6400 8.2.5.7 RefAdr banks. The banks are zero in the dumps (no LUT loaded). |
| LIRO CC vtables, `EC_DIR` | `0x64643A88` / `0x64643AA8`, `0x64648DC4`; `orig_cap0 0x63B3C331`, `orig_live0 0x63DF63C5`, `orig_ec0 0x63EB7BE4` | `cc_vtable_scanner --ec-pa 0x03EB5EF0`: one hit, as in E0893. |
| `oril_*`, `osd_*` | as E0893 | |

## 2. Colour matrices [D]

In both `liro_dump` files, each matrix is a single stable hit at the offsets the 7C and 7M3 use from the
colour-mode block `0x0450A79C`:

| | PA | Offset | Values (A0/A1 equal to the other full-frame bodies) |
| :--- | :--- | :--- | :--- |
| A0 | `0x0450A99C` | `+0x200` | `1141 -205 88 / -52 1229 -154 / 70 -225 1179` |
| A1 | `0x0450A9AE` | `+0x212` | `1078 -154 100 / 15 1214 -205 / -69 -236 1328` |
| B2 | `0x0450B8C0` | `+0x1124` | `762 304 -41 / -46 1163 -93 / -57 -317 1399` |
| B slot 7 | `0x0450B91A` | `+0x117E` | `1269 -182 -62 / 17 1167 -161 / 77 -294 1241` |
| B8 | `0x0450B92C` | `+0x1190` | `1063 -5 -34 / -55 1048 31 / 0 -190 1214` |

`movie_cc_pa` = `+0x150` (`0x0450A8EC`, bytes `02 02 01 01`), `cc_tuning_pa` = `+0x15A` (`0x0450A8F6`).
Every row sums to about 1024.

## 3. CC output double buffer [D]

A0 occurs five times in the dumps: at the colour block, and twice in each CC buffer. For the
template's layout (`idx + 0x50` = copy 1, `idx − 0xD4` = strided copy), `cc_out0_idx` = buffer 0
`+ 0x320` = `0x044891F4`:

| | idx | copy 1 (`idx+0x50`) | copy 2 |
| :--- | :--- | :--- | :--- |
| buffer 0 | `0x044891F4` | `0x04489244` | `0x044897EA` (`idx+0x5F6`) |
| buffer 1 | `0x0448A444` (`+0x1250`) | `0x0448A494` | `0x0448AA3A` |

PP Off → PP8: both idx bytes go `0 → 23` (the template's `CC_MODE_SGAMUT3CINE`), and the selector
`0x04578083` goes `0 → 1`. The strided copy at `idx − 0xD4` holds A0 in columns 0–2. Columns 3–5 are
**not** zero here (`-117 205 -88 / 52 -206 154 / -70 225 -155`); `write_cc_buf` writes zeros there.
The effect of that on this body is not known [I].

**With PP8, all four copies hold B-table slot 7, not B8**, in both PP8 dumps. The ILCE-7C behaves
the same way with slot 6, and the template drives that slot beside B8. For the ILCE-7RM4A the profile
instead sets `color_b8_pa` to slot 7 (`0x0450B91A`), and `bake_camera_b8` uses the slot-7 stock
(`STOCK_B7_SG3C`) as the base matrix. The picker's PP8 writes, drift check and stock restore then all
use the matrix the dispatcher rebuilds `cc_out` from, and B8 itself is never written. This needs no
change to the shared template or its packaged asset.

## 4. Picture Profile state [D]

In the PP Off → PP8 diff, four 0x30-byte blocks change identically: mode `0→1`, `+0x04` `0→11`, and
`+0x25` `0→12`. They are at `0x0419D990`, `0x041A2730`, `0x041A74D0` and `0x044E1E10`. The profile uses
`0x044E1E10`: it is `0x2898C` below the colour-mode block, near the 7C (`0x287F6`) and 7M3 (`0x278C2`)
distances [I]. So `pp_mode_pa 0x044E1E10`, `pp_color_mode_pa 0x044E1E14`, `pp_gamma_type_pa 0x044E1E35`.

## 5. Free tail RAM [D]

Past the end of the ORIL image (`0x0467A51C`), `0x04686000..0x048C6000` (2.25 MiB) is zero in all
three dumps (`liro_dump_a`, `liro_dump_b`, `pp_8`). This is almost the same span as the 7C's
`0x04660000..0x048C0000`. LCC1 uses SHM `0x04780000` and CODE `0x04784000`, which leaves about 1 MiB
of margin on each side. QEMU leaves unused RAM zero, where a camera shows the `0xAAAAAAAA` fill, so
this is not a camera survey. The LCC1 installer's own guard-window check is the only protection on a
body.

## 6. Packed mod: Unicorn and QEMU

`bionz-cli live-mod --targets a7rm4a_113 -o FilmSimulations.mod mods/film_sims/presets` with the
committed template: 102,436 B, 13 looks, `movie_pp8_embedded = true`, SHA-256 `7c367556…` (Rust
toolchain of this host). It is not committed (E0829).

[U] `test_a7rm4a_113_filmsimulations_mod_photo_and_movie` (runs when `FILMSIM_7RM4A_MOD` is set),
seeded with the dumped stock state:
- PP Off: Acros moves A0 and all four `cc_out` copies.
- PP8: slot 7 and all four copies take the PP8 look, and B8 stays stock.
- OFF: A0, slot 7 and B8 return to stock.

It passes, along with the existing 7C, 7M3 and LCC1 cases.

[C] Run r4: Mod Loader v2 installed (guard `MLV2_RESULT=0 changed=1`), with `FilmSimulations.mod` and
`MenuTouchFull.mod` (built `--target ilce_7rm4a`).
- **ON:** `live_auto`, `ppf_hit 22a87000`. The picker found OSD plane A, and the collapsed `FS` badge
  draws bottom left.
- **With ON and no look picked:** EC record 28, FC table 0, record 31, A0, A1, B2, slot 7, B8, CC
  tuning and movie CC all equal `liro_dump_a.bin` (r3, PP Off; r4 also booted with PP Off).
- **OFF:** `cc_std_live 00000000`, `live_off`, the same tables still equal `liro_dump_a.bin`, `dmesg` 0 Oops.

[C] Run r5 showed that no touch had reached the guest in r4. The touch IC was polled only
with `40 02` followed by a 1-byte read of `TD_STATUS`, and that read always returned 0. The QEMU model
(`cxd90045_touch.c`) built a report only for a read of 6 or more bytes from `0x02`, which is what the
ILCE-6400 driver does. The 7RM4A 1.13 driver reads the finger count alone first. Now a short read of
`0x02` takes the report, and the following burst or point read (`0x03..0x0E`) returns that same report.
`report_taken` is left out of the VM state, so existing snapshots still load. The touch-wiring backup
keys of the 7RM4A presets are `0x00F90819 = 0` and `0x0101003E = 0x20`, as on the ILCE-6400; the
`0x00F9037B/C` GPIO is `2.19`, where the 6400 has `5.9`.

[C] Run r6, with the rebuilt model, Touch Operation On (Setup2), and both mods ON:
- **Menu touch:** a tab tap switched tab, and a row tap selected and opened a popup. Tapping an
  option inside the Power Save popup did not apply.
- **Arming:** a badge tap at (64, 440) logged `touch_summon` and drew the ribbon. A tap at (40, 454)
  did nothing, in the dead edge noted in E0829.
- **PP Off, swipe to Acros:** `lcc_installed 04780000`, `cc_verify_ok`. A0, A1 and B2 are
  monochrome (A0 `273 732 19 / 222 763 38 / 279 725 20`), and all four `cc_out` copies equal A0.
  EC record 28 and FC table 0 changed. Slot 7, B8 and record 31 are unchanged. The LCC1 SHM header
  is `SCCB`, version 1.
- **PP8 by touch and keys:** `pipe_switch 00010000`, badge `P8 S-LOG3`, `drift_ok`.
- **Arm and swipe to Acros in PP8:** `cc_b8_live 00000003`. Slot 7 and all four copies hold
  `-44 1490 -422` in each row, and record 31 changed. B8, A0 and EC record 28 are at stock: the
  picker restored the PP Off pipe when it switched. The values are unchanged 10 s later, through the
  dispatcher's rebuilds.
- **OFF in PP8:** `live_off`. A0, A1, B2, slot 7, B8, the four `cc_out` copies, EC, FC, record 31,
  movie CC and CC tuning all equal `pp_8.bin`. `dmesg` 0 Oops.

The emulated live view is a grey test pattern, so these results are about memory, not looks.
Some still settings (File Format RAW, JPEG Extra fine, APS-C On) changed during r6. That was most
likely from early key presses that landed out of order; they do not touch the colour tables.

Side finding [C]: the QEMU backup sets `Power Save Start Time` to 1 min. In r1 and r4 the menu closed
without a key; power save is the likely cause [I]. That is the case where ModsUI stayed active
(E0893 §7).

## 7. Files

- Profile `apps/isp-studio/crates/bionz-target/profiles/a7rm4a_113.toml`, mirrored in
  `bionz-preset` `known_target()`.
- `known_liro_cc("a7rm4a_113")`, `bake_camera_b8`, the live-table derivation, `movie_variant_for`, and
  `bionz-cli` `live-mod` movie targets.
- `stock_a7rm4a_113.rs`, generated by `tools/research/emit_stock_rs_a7rm4a_113.py` (`--check`,
  `--locate --dump`).
- `mods/film_sims/liro_cc/targets/a7rm4a_113.h`, `liro_cc_ctl.c` `TARGET_A7RM4A_113`, `build_wsl.sh`.
- Tests: `bionz-target` and `bionz-preset` unit tests; the Unicorn case above.

## 8. Open

- A visible colour change: QEMU live view is a test pattern; that needs a body.
- Option taps inside Sony popups did not apply in r6 (E0829 saw them work).
- The strided-copy columns 3–5 (§3).
- The choice among the four PP-state blocks (§4) rests on distance only.
- LCC1 tail RAM has not been surveyed on a camera.
- Which B slot stills use on this body (only movie `cc_out` was read).
