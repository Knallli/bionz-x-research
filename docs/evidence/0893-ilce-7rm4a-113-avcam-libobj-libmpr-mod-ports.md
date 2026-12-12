# E0893: ILCE-7RM4A 1.13 ports of SLog3Ext, BitrateBoost, Arrivederci, MovieNR, Cine422, FilmPost, SilentShutterUnlock and ModsUI

- **Date:** 2026-12-11
- **Status:** static analysis of the 1.13 images, Unicorn, and two QEMU `sony-a7rm4a` runs (§7).
  **No camera.**
- **Firmware:** `Update_ILCE7RM4AV113.exe` (SHA-256 `545fdf6c…1246aa1`), build `39103_07.2026013101`;
  `av-cam.bin` SHA-256 `44e0c17bde9477fca8e2b3b6c2b0c93f309491a78134a4ec230dceeecb9c49fa`.
  Firmware and extracted images are never committed.
- **Supersedes in part:** [E0829](0829-ilce-7rm4a-ilce-6400-mods-port-in-qemu.md) "Not ported"
  (SilentShutterUnlock, BitrateBoost, MovieNR, SLog3Ext).

Tags: [S] static, read from the 1.13 binaries; [U] Unicorn on the real 1.13 bytes; [C] QEMU run;
[I] inference.

## 1. av-cam layout [S]

`av-cam.bin` loads flat at VA `0x635C6000` (PA = VA − `0x60000000`). ORIL header `+0xB8` data VA
`0x645B1A00`, `+0xBC` data size `0x000C8B1C`; GOT base = data end = `0x6467A51C`. Every av-cam mod
checks both header words before it writes (fail closed).

## 2. Sites

| Mod | Target define | Sites [S] | Notes |
| :--- | :--- | :--- | :--- |
| `SLog3Ext` | `TARGET_ILCE7RM4A_113` | EC record 31 at `0x63EB41FC` (u32 record, FNV `0x0F64E280`); `EC_DIR` `0x64648DC4`, slot 63 PA `0x04648EC0` | record found by the stock top codes `803<<6`; `EC_DIR` is the only pointer to it |
| `BitrateBoost` | same | `config_start_param_avc` row 0 PA `0x03E96244` | one match of the 4K + HD row signature |
| `Arrivederci` | same | gamma PA `0x03EB41FC`, element 4 B; `--no-sabin --no-refadr` | the EC record above |
| `MovieNR` | same | NR GOT slot PA `0x0467EFF4` (GOT `+0x4AD8`), work VA `0x6441ED1C` (`0x3100` B); five S2 thresholds at `+0x1B00..+0x1B40`; CamShadow ptr/NTSC/PAL tables `0x04623888` / `0x04623314` / `0x046235C8`, PAL flag `0x0456D7CB`; BK4 live offsets NTSC `0x3C5A8`, PAL `0x50F34` | `CAMNRSTL` (`0x639BD164`) reads no `+0x2FA0` gate, so the mod does not write one; the 169 pointer entries are spaced exactly by their BK4 property sizes; BK4 offsets identical in all 28 presets |
| `Cine422` | same (+ `CINE_NO_HD1080`) | row base `0x03E96244`; channel tables `0x03E9ABE4` (4K) / `0x03E9AD74` (HD) = row base + `0x49A0`; NR = MovieNR values | the 1080p runtime YC bypass is left out (needs camera dumps), as on the A6100; DCV tables equal the 6400 fingerprints `c895f1e0` / `f7a5de6e` / `3075f916` |
| `FilmPost` | same | `libmpr.so` (ref base `0x078B9000`): WriteStill `+0x89D796` (VA `0x08156796`), EncodeStill `+0x89D718` (VA `0x08156718`); resume `+13` | the 6400 12-byte prologues, each unique |
| `SilentShutterUnlock` | same | `libObj.so` (ref base `0x0614E000`): ExcMgr evaluator `+0xC690C0` (VA `0x06DB70C0`, pivot `0xC041`); strobe-OFF gate `+0xB55352` (VA `0x06CA3352`) | see §3 |
| `ModsUI` | same | `libObj.so` `InfraInput::SendAttachEvent` `+0x8CED60` (VA `0x06A1CD60`), resume `0x06A1CD6D`; OSD see §4 | key codes excluded from relocation, §4 |

## 3. SilentShutterUnlock [S][U]

E0829 searched for the ILCE-6400 12-byte preimage. The evaluator's `movw r0,#pivot` changes per body;
with the pivot wildcarded, `push.w {r4-r8,lr}; mov r4,r0; movw r0,#imm; add r7,sp,#0` occurs once in
1.13 `libObj.so` (pivot `0xC041`), and the body is the a6400 one (`ldr r5,[r7,#0x18]`,
`ldr r6,[r7,#0x1c]`, compare tree on `r1`). The a6400 strobe gate context
`40f25143 9842 03d0 42f2e633 9842 06d1 2046 ab21` occurs once, after a ParamDB read of `0x9983`.

The `PARAMID_*` name table (file `0x1342D58`, 3331 entries, id = `0x9500` + index, `0x9500..0xA202`)
gives every a6400 id its a6400 name, `PARAMID_EXC_SILENT_SHUTTER_MODE` included (`0xA013`). `0xC00D` /
`0xC0F1` have no name and are left out (`SILENT_NO_EXC_C0`). DefInh is not mapped on this body
(`SILENT_NO_DEFINH`), as on the ILCE-7M3 (E0871): the PP / Picture Effect menu items may stay greyed.

`tests/test_silent_shutter_unlock_ilce7rm4a.py` (2 tests, PASS): real 1.13 `libObj.so` at the
reference base and at `+0xA73000`; preimage = live prologue; 13 unlocked pairs return 0 both ways;
6 stock pairs and OFF reach the original body with the original arguments; gate `0xD003` ↔ `0xE00A`
with `mprotect` / `cacheflush`.

## 4. ModsUI [S][U][C]

- **OSD.** [C] In both QEMU runs `im.elf` (pid 157) maps the two OSD planes from `/dev/stream` at
  offsets `0x22A87000` and `0x22B1D000`, `0x96000` B each (= 640·480·2); `0x22B1D000` is the VPH
  ch53 base E0825 §2 recorded. `OSD_A_PA` / `OSD_B_PA` are these two. (A first build guessed the
  partner from `0x22B1D000 ± 0x96000` and drew only if exactly one candidate was mapped; run r1
  showed it picked `0x22A87000`, and the guess was replaced by the measured pair.) Nothing in the
  1.13 images names these addresses (aligned search of the whole extracted tree).
- **Relocation.** In the 7RM4A layout `CautionConfig.so` spans `0x14C71000..0x15B6F000`, so the
  key / touch codes `0x1101xxxx` / `0x150xxxxx` looked like pointers to `pack_mod_v2` (12 false RLC1
  words). The build passes all 16 codes as `--no-reloc`; the package now has one RLC1 word (resume).
- `mods/mods_ui/test_mod_v2_unicorn.py`: PASS at `delta=0` and `0x408000` (key and touch forwarding,
  top-bar pass-through, MENU yield).

## 5. Builds (GCC 14.2 Linux-ABI shim, WSL scripts) [U]

| Mod | Command | Size (B) | SHA-256 (prefix) | Check |
| :--- | :--- | ---: | :--- | :--- |
| `SLog3Ext` | `bash mods/slog3_ext/build_wsl.sh OUT -DTARGET_ILCE7RM4A_113=1` | 1,652 | `ea8aeaa2` | `tests/test_ilce7rm4a_avcam_mods.py` |
| `BitrateBoost` | `bash mods/bitrate_boost/build_wsl.sh OUT -DTARGET_ILCE7RM4A_113=1` | 4,816 | `75a4dee1` | same |
| `Arrivederci` | `bash mods/arri_isp/arrivederci/build_v3_wsl.sh OUT --from-v5-mod --target ilce_7rm4a` | 1,744 | `1a3fb963` | same |
| `MovieNR` | `bash mods/movie_nr/build_wsl.sh OUT -DTARGET_ILCE7RM4A_113=1` | 4,640 | `e7e489d1` | same |
| `Cine422` | `bash mods/cine422/build_wsl.sh OUT --target ilce_7rm4a` | 7,024 | `965f3d1f` | same |
| `FilmPost` | `bash mods/film_sims/film_post_mod/build_wsl.sh OUT --target ilce_7rm4a` | 43,724 | `551252c6` | `test_mod_v2_unicorn.py OUT --target ilce_7rm4a_113` (5 JPEG cases) |
| `SilentShutterUnlock` | `bash mods/silent_shutter_unlock/build_v2_wsl.sh OUT --target ilce_7rm4a` | 1,308 | `45475d83` | `tests/test_silent_shutter_unlock_ilce7rm4a.py` |
| `ModsUI` | `bash mods/mods_ui/build_v2_wsl.sh OUT --target ilce_7rm4a` | 28,868 | `3c323704` | `mods/mods_ui/test_mod_v2_unicorn.py` |

Hashes depend on the compiler; sizes of the unchanged 6400 / 7C / 7M3 targets are as before.
`tests/test_ilce7rm4a_avcam_mods.py` maps the real 1.13 `av-cam.bin`, a BK4 preset and the sabin
tables, emulates the mods' syscalls, and checks the exact words written on ON, restored on OFF, and
that a wrong ORIL header or record fingerprint writes nothing.

## 6. Not ported: FilmSimulations (LCC1)

Found [S]: `CC_Cap` / `CC_MonLV` vtables `0x64643A88` / `0x64643AA8` (one `cc_vtable_scanner` hit;
`orig_cap0 0x63B3C331`, `orig_live0 0x63DF63C5`); `EC_DIR` `0x64648DC4` with u32 EC records (the
a6400 / 7C format). Missing: the rest of a `bionz-target` profile (PP8 state bytes, `cc_out*`
double buffers, `cc_buf_idx`, colour / `RefAdr` tables, OSD pair, free LIRO tail RAM for SHM/code).
On the other bodies these came from live QEMU `pmemsave` diffs; there is no 7RM4A capture yet.

## 7. QEMU [C]

QEMU 11.1.3 with the repository patch and overlay (`setup-qemu.sh`, built headless: no SDL, internal
`libfdt`), machine `sony-a7rm4a`, `RECIPE=ilce_7rm4a` with inputs from
`qemu_packaged_inputs --body ilce_7rm4a` on the 1.13 updater (no camera dump). Mod Loader v2
`MLV2_TARGET=ilce_7rm4a`; the guard was built with Zig 0.17.1 against musl
(`-target arm-linux-musleabi -mcpu=cortex_a5 -static`) because the guest kernel is 3.0.27 and a
current static glibc requires 3.2. The panel (`rear_panel.py --loader`) needs captured inputs, so the
runs used a wrapper that waives only that argument check. Receipts (git-ignored):
`artifacts/qemu-work/a7rm4a/runs-e0893/` (serial and panel logs, guest mod logs, screenshots).

Both runs: guard `check` then `install` on `/proc/157`, `FREEZE threads=188`, `RESUME count=188
result=0`, `MLV2_RESULT=0 changed=1`; mods ON and OFF from the Mods tab; `dmesg` 0 Oops.

| Mod | Run | ON | OFF |
| :--- | :--- | :--- | :--- |
| `SLog3Ext` | r1 | `st=ok`, record 31 top `0xC8C0` (stock `803<<6`) → `0xDC80`, 8 words | `st=ok`, top back to `0xC8C0` |
| `MovieNR` | r1 | `st=ok` (working copy = Backup live copy, 12,544 B), CamShadow slot → `0x62EBC5A8` (= `0x60000000 + 0x02E80000 + 0x3C5A8`), 2 words | `st=ok`, bytes and slot (`0x6441ED1C`) restored |
| `BitrateBoost` | r1 | `st=ok`, 30 writes; HD row 10 `…/01336401` | `st=ok`, HD row 10 stock `000bebc1/00003937/012a6401`; row 0 unchanged |
| `SilentShutterUnlock` | r1 | `on=1 gate=w` | `on=0`; no ExcMgr pair was exercised (`bypass=0`) |
| `Arrivederci` | r2 | `gamma=w` (`color=u`, no sabin, no 3D LUT, as built) | `on=0` |
| `Cine422` | r2 | `st=ok dcv=mmm nr=o` | `st=ok dcv=uuu nr=s` |
| `FilmPost` | r2, card in slot 1 | one shutter press: `fp_jpg #0001 wh=1616x1080 76,353 → 66,355 B` (grain 35mm ISO 250) | `fp_off ok=0001 skip=0000` |
| `ModsUI` | r1, r2 | `maps_ok`, dark card menu on the Mods tab, cursor, toggles and submenus drive the other mods; MENU and LEFT leave cleanly | — |

ModsUI, two observations from r1 [C]: (1) the first entry after the version notice showed Sony's
rows and ModsUI's rows interleaved; later entries in r1 and the first entry in r2 (after the card's
database preparation) drew cleanly. [I] ModsUI flushes only scanlines that changed in its own frame,
so lines Sony redraws after ModsUI's first full frame keep Sony's pixels. (2) Once the menu had
closed without a MENU or tab key (cause not identified; no key was sent), ModsUI stayed active and
painted changed rows over the shooting screen on the next DOWN: the core clears `on_mods_tab` only on
a refresh of another tab, not when the menu closes. Neither was reproduced; both apply to every
ModsUI target, not only this body.

## 8. Open

- Every mod here: first run on an ILCE-7RM4A.
- ModsUI: interleaved first frame and the menu-closed-without-key case (§7).
- SilentShutterUnlock: an ExcMgr pair in QEMU (Silent Shooting ON, then Picture Profile).
- SilentShutterUnlock: DefInh map (`GetInhInfo` trace with Silent Shooting OFF/ON).
- Cine422: the 1080p YC bypass sites.
