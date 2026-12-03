# E2768 — ILCE-7RM3A 8.2.6.0: Mod Loader v2 `ilce_7rm3a` target; the five sites `tools/fw_profiles` left to a person, proved from the 7RM3A files; guard, shim, core and WiFiSync load checked in Unicorn

Date: 2026-12-01. Offline only: an owner's read-only ILCE-7RM3A dump, the ILCE-6400 2.00 files, the
ILCE-7M3 4.04 values the repository records (E0807) and the 4.04 `viewUnified2.so` they come from,
capstone, the repository's ELF helpers and Unicorn.
No camera, no USB device, no emulator run. Not run on an ILCE-7RM3A.

Labels: [C] confirmed in the 7RM3A files (disassembly, `.dynsym`, `.rel.plt`, RTTI, call graph) or by a
Unicorn receipt, [I] inference, [A] assumption.

## Short answer

- [C] **This body runs the ILCE-7M3 4.04 menu code, not the ILCE-6400 one.** The three 4.04 hook
  signals that E0807 pins each occur exactly once in the 7RM3A `viewUnified2.so` (`e2ebab96…`), at
  `0x56E8A8` (`set_root`), `0x56EA00` (`refresh`) and `0x56EFB0` (`open_item`); none of the ILCE-6400
  signals occurs. The root pointer is at `menu + 0x181AC`, there is no `enterSelectedItem`, and the
  exported `PAS_MenuListTab::openLevel2Popup(CmnViewSettingNode*)` is what the ViewSettingMenu enter
  action calls. Every address the loader uses inside `PAS_MenuListTab` (`0x56CB2C..0x56F0BA`), that
  is every 4.04 address E0807 records there (sites, resume points, epilogues, binding, tab bar, page
  dots, getters, row draw, widget list, tab draw, row registration, menu refresh), is `0x14020` higher
  on 4.04, with the same instructions apart from call targets outside the class. The shift does not
  hold for the whole class: five small helpers at `0x56E494..0x56E556` are in another order than on
  4.04 (the one at `0x56E494` is the 4.04 one at `0x58255A`; the other four are `0x14000` higher on
  4.04), and `openLevel2Popup` calls `PAS_MenuListPopup::setScrollMode` directly (`bl 0x53B636`, after
  the resume point) where 4.04 goes through its PLT entry (`blx 0x157F68`). The loader uses none of
  these.
- [C] **The five sites the profile tool left to a person** (`python -m tools.fw_profiles resolve`
  on this body: Mod Loader v2, 13 sites, 8 automatic):

  | Site | 7RM3A | ILCE-6400 2.00 | Proof |
  | --- | --- | --- | --- |
  | `MLV2.HOOK_SET_ROOT` | `0x56E8AA` (2 mod 4) | `0x5AB654` | same instructions, root store at `+0x181AC` (6400 `+0x186AC`); three callers in ViewSettingMenu code on both bodies |
  | `MLV2.HOOK_REFRESH` | `0x56EA00` | `0x5ABA80` | the row draw; its only caller is the menu refresh; frame `0x5C/0x10` (6400 `0x6C/0x18`) |
  | `MLV2.HOOK_OPEN_ITEM` | `0x56EFB0` | `0x5AC044` | `.dynsym` `openLevel2Popup`; called through its PLT entry by the enter action at `0x216DEE`, whose code matches the 6400 caller of `0x5AC044` |
  | `MLV2.MENU_REFRESH` | `0x56F06C` | `0x5AC110` | slot 107 of the vtable whose typeinfo names `15PAS_MenuListTab`, the slot of `0x5AC110` on the 6400; same callee sequence |
  | `MLV2.RECT_TBL2_SLOT6` | `0x77C77C` | `0x802A84` | 48-byte six-tab prefix at `0x77C74C` (twice in the file, the other is table 1); loaded by the tab draw and indexed by `tab * 8` |

- [C] **The other eight sites** are the profile tool's values: `setTextDirect`/`setMode` PLT entries
  `0x153F44`/`0x15A2B8` (by `.rel.plt` symbol), table 1 slot 6 `0x77C6FC`, the `libtestcmd.so` cave
  `+0x2800`, libObj `_Znwj` ARM PLT entry `0xFD25C`, `Event::Event` `0x82D09D`,
  `EventManager::push` `0x82E649`, `g_pEvtMgr` (`.bss`) `0x12D4BE0`. With the target registered in
  `tools/fw_profiles/catalog.json`, `check_repo_targets` reports these eight `same` and the five
  above as given by the target.
- [C] **Menu members are the 4.04 ones**: tab `0x1D4`, page `0x1D8`, row `0x1DC`, root `0x181AC`,
  title label `0x542C`, six rows at `0x9298` with stride `0x10A8`, row name label `+0x7A8`, value
  label `+0xB18`, tab-bar icon `0x960`. E0807 marked the tab-bar icon [H] on 4.04; here it is [C]:
  it is the third widget `PAS_MenuListTab` registers, and the `GEN_Icon` the tab draw gives an image
  chosen by the number of tabs, as `0x97C` on the ILCE-6400.
- [C] **The target is the 7M3 code with 7RM3A addresses.** `build_wsl.sh --target ilce_7rm3a`
  (`arm-linux-gnueabi-gcc` 13.3, `-mfpu=vfpv3-d16`, NEON check) builds. Against the `ilce_7m3` build
  of the same tree, `shim.bin` differs in five words (`setMode` and the four resume addresses) and
  `core.bin` only in address constants (v1 anchor, the four libObj entries, the menu refresh, two
  `setTextDirect` literals, header hash). The five existing targets give byte-identical outputs before
  and after the change (38 files: shim, core, request, guard and test mods).
- [C] **Unicorn.** The reference guard (`build_wsl.sh` output, a glibc static executable) passes 24/24
  checks against a model `im.elf` mapping the real 7RM3A libraries at other bases; shim + core pass
  46/46 checks executing the real patched 7RM3A hook sites: the E0807 scenarios (Mods tab, rows, ON/OFF,
  native leaf, other tab, SD disable, bad core, bad mod, action item with the MENU key at the 7RM3A
  libObj entries, submenu through the native refresh) and WiFiSync below.
- [C] **WiFiSync agrees with this loader.** The committed `WiFiSync.mod` (72,452 B, `3d9e46b3…`) is
  listed as "WiFiSync OFF >" with its submenu; with `libmpr.so` mapped at a non-reference base, ON
  checks the code hash, moves all 10 RLC1 words by that base and reaches `on(1)`; the 7RM3A capture
  trampoline's two words then point at the live `ConPutWriteStill + 0x10C` (literal `0x00AEBA90`) and
  `+ 0x0D`, and the 12 site bytes hash to the profile's `0x955CB16F`. The package has no SMOD hook
  record, so the loader writes nothing for it; `libmpr.so` is unchanged after ON and OFF. WiFiSync's own
  writes (`libmpr.so + 0x84AA04`, 12 bytes; two `im.elf` GOT words) and the loader's
  (`viewUnified2.so` sites and slots, `libtestcmd.so` cave) are in different files.
- **Emulator.** The repository has an ILCE-7RM3A profile (`emulators/qemu-a7rm3a`, on the
  `qemu-a7c` `sony-a7c` machine, QEMU 10.1.0). It was not run: that QEMU build is not on this host and
  its setup downloads QEMU; by its own note the profile reaches AV-CAM and live-view DMA, not a visible
  UI or the menu, so at most a read-only `mlv2_guard check` from its UART shell would be possible.

## 1. Inputs

| Item | Size | SHA-256 |
| --- | ---: | --- |
| ILCE-7RM3A `viewUnified2.so` (Sony CE Linux 8.2.6.0, system version `37161_01.2021032401`) | 10,752,440 | `e2ebab963acb6da26de7d4c2a59acc9004b6f9a4dcd776650b372f8a273ee011` |
| ILCE-7RM3A `libObj.so` | 19,484,036 | `f1351204d2dd1c4033d427e09e7848fbbff0dd577abb205e00ef97bb4e6b81ed` |
| ILCE-7RM3A `libtestcmd.so` | 10,080 | `e3f6c7c4b573639bfe16a625173febfb1ed2d8c107eca2838858bd8a2b8864e4` |
| ILCE-7RM3A `CautionConfig.so` | 10,114,420 | `588d50a8844f3b49978f36f15fb466812bfca1e101c0960f294ae4ef2aa935fd` |
| ILCE-7RM3A `libmpr.so` | 12,454,172 | `4a291b8507b35d92983446f913e1aa66f8fd5ea2e4b67b6738ceeaf07faba3e9` |
| ILCE-7RM3A `im.elf` (the ILCE-6400 8.2.6.0 file) | 21,820 | `ab7eed01e7ac204f555298bdfd13c0ffa89b34d1f1cd399bd74ad734ede8d93e` |
| Control: ILCE-6400 2.00 `viewUnified2.so`, 8.2.6.0 dump / 8.2.5.7 updater | | `fa534aa2…` / `1e2867b6…` |
| Control: ILCE-6400 2.00 `libObj.so` / `CautionConfig.so` (8.2.6.0) | | `e88b7e0f…` / `4f928698…` |
| ILCE-7M3 4.04 values | | `tools/native_camera/mlv2/ilce7m3_layout.py`, E0807 |
| ILCE-7M3 4.04 `viewUnified2.so` (the file `ilce7m3_layout.py` pins; used for the class comparison in section 2, step 5) | | `f561a1e5fa0d10d55727dd4a10ced97c9613b698a40b489ff9317634485e5129` |

The 7RM3A files come from the owner's dump through `tools/fw_profiles` (`/usr` from `nflasha15`);
they are not in the repository. `tools/native_camera/mlv2/ilce7rm3a_layout.py` pins them and
`verify()` refuses any other build.

## 2. Method

1. Re-run `python -m tools.fw_profiles resolve ilce7rm3a-fwunknown-8260` on a private copy of the
   cache: Mod Loader v2 has 13 sites, 8 automatic; `HOOK_SET_ROOT`, `HOOK_REFRESH`, `HOOK_OPEN_ITEM`,
   `MENU_REFRESH` and `RECT_TBL2_SLOT6` "not found by any method" (its signatures are learned from the
   ILCE-6400 and 6400A only).
2. Search the 7RM3A file for the ILCE-6400 and the ILCE-7M3 4.04 hook signals (`ilce7m3_layout.HOOKS`).
3. For each site: disassemble it and the same function on the ILCE-6400 2.00 file (capstone, Thumb),
   list `.dynsym` names, Thumb `bl`/`blx` callers at every halfword, words equal to the address,
   PLT entries (`Elf32Image.plt_map()`), vtables found through their typeinfo name, and PC-relative
   loads (`ldr rX, [pc]` then `add rX, pc`). Compare with the 4.04 addresses E0807 records.
4. Write the target, build all six targets in the `mlv2-build:24.04` container (no network, source
   mounted read-only), run the Unicorn harnesses on the 7RM3A files, and the existing tests.
5. Compare `PAS_MenuListTab` (`0x56CB2C..0x56F0BA`) with the 4.04 file at `+0x14020`, instruction by
   instruction, by recursive descent from the 73 function entries in the class (its `.dynsym`
   functions and every `bl` target inside it; 2,459 instructions; jump-table cases not followed).
   Calls into the class are compared at the same shift, PLT calls by imported symbol, literal loads by
   instruction only. The only differences are the five helpers and the `setScrollMode` call named in
   the short answer.

## 3. The five sites

**`set_root` (`0x56E8AA`).** The function starts at `0x56E8A8` with `push {r3, r4, r7, lr}`, then
`mov r4, r0`, `add r7, sp, #0`, `cbz r1`, root store at `menu + 0x18000 + 0x1AC`, `bl 0x56E640`
(binding), `strb 1` at `+0x1E4`, return. The ILCE-6400 function at `0x5AB652` is the same with
`+0x186AC`, `bl 0x5AB430` and `+0x200`. Callers: `0x20ECC6`, `0x20ED66`, `0x2178AE` on 7RM3A;
`0x207D7E`, `0x207E1E`, `0x21338A` on the 6400 (ViewSettingMenu code, same pattern: two close
together, one further). The 16 hooked bytes and the 20-byte signal are the 4.04 ones; resume points
`+0x10` (`bl` binding) and `+0x1C` (`cbz` target, `mov r0, r1`) as on 4.04. The site is 2 mod 4, so
the guard writes the 4.04 two-byte `nop` before `ldr.w pc`.

**`refresh` (`0x56EA00`).** `push.w {r4-r11, lr}`, `sub sp, #0x5C`, `add r7, sp, #0x10`,
`mov r4, r0`, `add.w r0, r7, #0x18`; it loads the root from `menu + 0x181AC`, calls the tab, page and
row getters (`0x56D69A`, `0x56D6A4`, `0x56D6AE`: loads of `+0x1D4`, `+0x1D8`, `+0x1DC`), draws six
rows through `0x56E8F8` and leaves at `0x56EC3E`. Its only caller is `0x56F0AC` in the menu refresh.
The ILCE-6400 row draw `0x5ABA80` has the same structure (frame `0x6C/0x18`, getters `+0x1F0..0x1F8`,
only caller `0x5AC154` in `0x5AC110`). Resume `+0x0E` as on 4.04.

**`open_item` (`0x56EFB0`).** `.dynsym` names `0x56EFB1`
`_ZN15PAS_MenuListTab15openLevel2PopupEP18CmnViewSettingNode` (188 bytes; the ILCE-6400 exports no such
symbol). Its only caller goes through its PLT entry (`0x15506C`): the enter action at `0x216DC0`
requires view state 1 or 2 (`view + 0x130`), fetches widget `0xA056F604`, casts it with
`Check_PAS_MenuListTab`, gets the leaf through `0x20EB92`, calls `openLevel2Popup(menu, leaf)` and
sets state 2 on a non-zero return, 1 otherwise. The ILCE-6400 enter action at `0x2127E8` is the same
code (`view + 0x14C`, same widget id, leaf `0x207C4A`) and calls `0x5AC044` with the same arguments.
Prologue `push.w {r4-r9, lr}; mov r5, r1; sub sp, #0x2C` (the 4.04 replay), resume `+8`, own epilogue
`0x56F060`.

**`MENU_REFRESH` (`0x56F06C`).** The function right after `openLevel2Popup`: clears a flag at
`menu + 0x181A8`, then calls binding `0x56E640`, four widget-group draws, tab bar `0x56EC70`, rows
`0x56EA00` (the refresh hook) and tail-calls page dots `0x56EF10`. The ILCE-6400 `0x5AC110` is the same
sequence (flag `+0x186A8`, `0x5AB430`, …, `0x5ABCD8`, `0x5ABA80`, `0x5ABF80`), except that it passes
`r1` to the row draw. Its only reference is the word at `0x8BCCC4`: the vtable at `0x8BCB10` has
offset-to-top 0 and typeinfo `0x8BCCD0`, whose name pointer is `"15PAS_MenuListTab"`; the word is
virtual slot 107 (byte `0x1AC`), and the ILCE-6400 `0x5AC110` is slot 107 of its `15PAS_MenuListTab`
vtable (`0x9391C8`). The core calls it as `refresh(menu, 0)`; the 7RM3A function ignores `r1`.

**`RECT_TBL2_SLOT6` (`0x77C77C`).** The 48-byte prefix (tabs 0..5: x = `0x11 + 0x56 * n`, y 0,
w `0x5B`, h `0x42`) occurs exactly twice in the file, at `0x77C6CC` and `0x77C74C`; slot 6 is 8 zero
bytes at `+48` in both. The tab draw `0x56DC28` (third callee of the menu refresh) loads both bases
(`0x56DD2C`, `0x56DD46`) and, for each tab of the root, passes `base + tab * 8` to the tab box
(`menu + 0xB80 + tab * 0x220`) and its icon (`+0x1A60`); the ILCE-6400 tab draw `0x5AAA50` does the
same with `0x8029D4`/`0x802A54` (boxes `+0xB9C`, icons `+0x1A7C`). The tool missed this slot because
its signature includes the next four bytes, which differ (`00000100` here, `00010000` on the 6400):
they belong to another object, loaded on its own at `0x56E916` (6400 `0x5AB8BE`).

The other two members the tool does not cover:

- Rows: the row draw computes `menu + 0x9200 + 0x98 + row * 0x10A8` and calls
  `PAS_BtnPopup::setPopupState`/`setHltOnOff` on it; the constructor at `0x59E1C4` stores the vtable
  whose typeinfo names `12PAS_BtnPopup` (GOT `0x8D4640`, `R_ARM_RELATIVE`) and builds its first two
  `GEN_Label`s at `+0x7A8` and `+0xB18`; the value setter calls `setTextDirect(this + 0xB18)` at
  `0x59DFFA`. ILCE-6400: `+0x7C8`, `+0xB60`, stride `0x1118`.
- `CmnViewSettingNode` (`CautionConfig.so`): `getSelectedItem`, `getIndexSelectedItem`,
  `getIndexById`, `getIndexBySRNum` and `getLayerDepth` are byte-identical to the ILCE-6400 ones; the
  two constructors differ only in literal-pool words. The core's node layout holds.

## 4. Change

- `tools/native_camera/mlv2/ilce7rm3a_layout.py`: hashes, sites with their 4.04 and ILCE-6400
  offsets, original bytes, replays, unique signals and resume points, PLT entries checked by symbol,
  the `openLevel2Popup` symbol, the menu refresh slot checked through the vtable's typeinfo name,
  rectangle slots, v1 anchor (end of `.bss`, `0xA48C58 + 0x6EDD4 = 0xAB7A2C`), cave, libObj entries.
- `mlv2.h`, `mlv2_guard.c`, `mlv2_trampoline.S`, `core.c`: an `MLV2_TARGET_ILCE7RM3A` block with these
  addresses; the 4.04 replays, original bytes and the non-ILCE-6400 paths (no CTX v2 migration, no
  ModsTabLook, direct `g_pEvtMgr`) apply to it as to `MLV2_TARGET_ILCE7M3`. It calls the native menu
  refresh (not the ILCE-6100/7C redraw-only path).
- `package.py`, `build_wsl.sh` (`--target ilce_7rm3a`, `-mfpu=vfpv3-d16`, NEON check, the hookless
  diagnostic mods), the CI build, and a `repo_targets` entry in `tools/fw_profiles/catalog.json`.
- `tests/test_mlv2_ilce7rm3a_layout.py` (file checks gated on `A7RM3A_LIB_DIR`, wiring checks always),
  `test_mlv2_ilce7rm3a_unicorn.py`, `test_mlv2_ilce7rm3a_guard_unicorn.py`. The guard harness runs the
  `build_wsl.sh` guard (glibc static): all segments, auxiliary vector, ARM kernel user helpers, VFP on.

## 5. Results

| Output (`build_wsl.sh --target ilce_7rm3a`) | Bytes | SHA-256 |
| --- | ---: | --- |
| `shim.bin` (16 relocations) | 1,028 | `09f6277769b5a965d359827e0c0909c1106d74014136032b79011aed9c851cc7` |
| `core.bin` | 10,692 | `d383ebbf3d1c7a07e82e41a053e29603c08e0424d4ef743bd03dfb43d693146e` |
| `mlv2.req` (ML2Q v2) | 1,144 | `0950c1dd9acad05da8dc3673d21bd7627b0dbd835eac5db6b153c1bfd4bfb29f` |
| `mlv2_guard_arm` | 620,616 | `3754986b8f1cadd8b7db3fd98cacfefed58c291a528ab66527d553385206014f` |

Unicorn on the 7RM3A files: guard 24/24 (`check` stock, biases from `/proc/<pid>/maps`, install at
the three sites and both slots, relocated shim, nothing else in `viewUnified2.so` changed, `check`
after install, second install a no-op, one changed byte at `set_root`, at `refresh` and at
`open_item` each refused with nothing written, a non-zero rectangle slot 6 refused (`-14`), a
corrupted request refused, and the guards built for `ilce_6400`, `ilce_6400a`, `a6100`, `a7c` and
`ilce_7m3` each refuse these libraries with nothing written); shim + core 46/46. A control run of
the shim + core harness with the `ilce_7m3` build faults (wrong addresses).
Existing targets: `test_mlv2_unicorn.py` passes on the `ilce_6400` (72 checks) and `ilce_6400a`
(70 checks) builds; the layout tests of the 7M3 and 7C targets pass (7C with its file).

## 6. Reproduce

```sh
# LIB = the body's /usr/lib (never commit it); container: Ubuntu 24.04, arm-linux-gnueabi-gcc, libc6-dev-armel-cross
CI_SKIP_SYSROOT=1 bash tools/native_camera/mlv2/build_wsl.sh OUT --target ilce_7rm3a
python tools/native_camera/mlv2/test_mlv2_ilce7rm3a_guard_unicorn.py OUT "$LIB" OTHER_OUT...   # builds of the other targets
python tools/native_camera/mlv2/test_mlv2_ilce7rm3a_unicorn.py OUT "$LIB"      # WiFiSync: mods/wifisync/WiFiSync.mod
A7RM3A_LIB_DIR="$LIB" python -m unittest tests.test_mlv2_ilce7rm3a_layout -v
```

## 7. Not established

- Any run on an ILCE-7RM3A, or in an emulator. A read-only `mlv2_guard check` on the body (or in the
  `qemu-a7rm3a` profile) would show whether the live `im.elf` maps these exact library builds and
  holds the original bytes at the three sites; it writes nothing.
- [A] The body's CPU has at least VFPv3-D16, like the ILCE-7M3 (E0807); the dump's text files do not
  say. The build refuses NEON; the integer code does not need the FPU.
- No install path is qualified for this body (same open point as E0807 section 6 for the ILCE-7M3).
- The Mods tab uses the sixth tab's icon (no ModsTabLook port for this libObj). WiFiSync's own code
  was not run here (trapped at `on()`); `mods/wifisync/test_wifisync_unicorn.py` covers its 7RM3A profile.
