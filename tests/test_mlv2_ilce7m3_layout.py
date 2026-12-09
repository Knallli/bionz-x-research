"""Mod Loader v2 retargeted to the ILCE-7M3 (a7 III) 4.04 build (E0807).

Binary checks run only when the extracted 4.04 package is present (firmware is never committed);
the wiring checks always run and keep the C/assembly sources in step with ilce7m3_layout.py.
"""

import os
import re
import unittest
from pathlib import Path

from tools.native_camera.mlv2 import ilce7m3_layout as layout
from tests.doc_pins import doc_pin  # doc/source-text pins run with PRISM_DOC_TESTS=1

ROOT = Path(__file__).resolve().parents[1]
MLV2 = ROOT / 'tools/native_camera/mlv2'
LIB_DIR = Path(os.environ.get('A7M3_LIB_DIR', ROOT / 'firmware/extracted_a7iii_v4.04/firmware.tar_unpacked/'
                                                     '0700_part_image/dev/nflasha15_unpacked/lib'))


def _target_block(text: str, macro: str) -> str:
    """Source text between '#elif defined(MACRO)' / '#ifdef MACRO' and the next preprocessor branch."""
    m = re.search(r'#(?:elif defined\(|ifdef )' + macro + r'\)?\n(.*?)\n#(?:elif|else|endif)', text, re.S)
    if not m:
        raise AssertionError(f'{macro} block not found')
    return m.group(1)


@unittest.skipUnless((LIB_DIR / 'viewUnified2.so').is_file(), '4.04 package not extracted in this checkout')
class TestIlce7m3Binaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.view = (LIB_DIR / 'viewUnified2.so').read_bytes()

    def test_layout_verifies_against_the_404_files(self):
        out = layout.from_dir(LIB_DIR)
        self.assertEqual(out['set_root']['offset'], 0x5828CA)
        self.assertFalse(out['set_root']['aligned'])
        self.assertTrue(out['refresh']['aligned'] and out['open_item']['aligned'])
        self.assertEqual(out['cave']['shim_offset'], 0x2800)

    def test_other_build_is_refused(self):
        with self.assertRaises(layout.LayoutMismatch):
            layout.verify(self.view, expect_sha256='0' * 64)
        data = bytearray(self.view)
        data[layout.HOOKS['open_item']['a7m3'] + 2] ^= 1
        with self.assertRaises(layout.LayoutMismatch):
            layout.verify(bytes(data), expect_sha256=None)

    def test_resume_points_follow_the_replayed_bytes(self):
        # Trampolines jump back right after the bytes they re-execute (set_root: +0x10 and the cbz target).
        self.assertEqual(layout.HOOKS['set_root']['resume'], (0x5828CA + 16, 0x5828CA + 0x1C))
        self.assertEqual(layout.HOOKS['refresh']['resume'], (0x582A20 + len(layout.HOOKS['refresh']['replay']),))
        self.assertEqual(layout.HOOKS['open_item']['resume'], (0x582FD0 + len(layout.HOOKS['open_item']['replay']),))

    def test_v1_anchor_fits_before_the_page_end(self):
        a = layout.V1_ANCHOR
        self.assertEqual(a['offset'], a['bss_vaddr'] + a['bss_size'])
        self.assertLessEqual(a['offset'] + 8, (a['offset'] + 0xFFF) & ~0xFFF)


class TestIlce7m3Wiring(unittest.TestCase):
    def test_header_constants_match_the_layout(self):
        block = _target_block((MLV2 / 'mlv2.h').read_text(encoding='utf-8'), 'MLV2_TARGET_ILCE7M3')
        want = {'MLV2_SET_TEXT_OFF': layout.CONSTANTS['SET_TEXT']['a7m3'],
                'MLV2_SET_MODE_OFF': layout.CONSTANTS['SET_MODE']['a7m3'],
                'MLV2_MENU_TAB': layout.MENU_FIELDS['tab']['a7m3'],
                'MLV2_MENU_PAGE': layout.MENU_FIELDS['page']['a7m3'],
                'MLV2_MENU_ROW': layout.MENU_FIELDS['row']['a7m3'],
                'MLV2_MENU_TITLE': layout.MENU_FIELDS['title']['a7m3'],
                'MLV2_MENU_ROWS': layout.MENU_FIELDS['rows']['a7m3'],
                'MLV2_MENU_ROW_STRIDE': layout.MENU_FIELDS['row_stride']['a7m3'],
                'MLV2_ROW_LABEL': layout.MENU_FIELDS['row_label']['a7m3'],
                'MLV2_ROW_VALUE': layout.MENU_FIELDS['row_value']['a7m3'],
                'MLV2_MENU_TABBAR_ICON': layout.MENU_FIELDS['tabbar_icon']['a7m3']}
        for name, value in want.items():
            m = re.search(rf'#define {name}\s+(0x[0-9a-fA-F]+)u', block)
            self.assertIsNotNone(m, name)
            self.assertEqual(int(m.group(1), 16), value, name)
        self.assertIn(f'0x{layout.V1_ANCHOR["offset"]:x}u', block)
        self.assertIn(f'#define MLV2_MENU_REFRESH_OFF 0x{layout.MENU_REFRESH:x}u', block)

    def test_guard_constants_and_original_bytes_match_the_layout(self):
        text = (MLV2 / 'mlv2_guard.c').read_text(encoding='utf-8')
        block = _target_block(text, 'MLV2_TARGET_ILCE7M3')
        for macro, value in (('HOOK_SET_ROOT', layout.HOOKS['set_root']['a7m3']),
                             ('HOOK_REFRESH', layout.HOOKS['refresh']['a7m3']),
                             ('HOOK_OPEN_ITEM', layout.HOOKS['open_item']['a7m3']),
                             ('RECT_TBL1_SLOT6', layout.RECT_TABLES['rect_tbl1_slot6']['a7m3']),
                             ('RECT_TBL2_SLOT6', layout.RECT_TABLES['rect_tbl2_slot6']['a7m3'])):
            self.assertIn(f'#define {macro:<21} (REF_VIEW_BASE + 0x{value:x}u)', block)
        orig = text[text.index('defined(MLV2_TARGET_ILCE7M3) || defined(MLV2_TARGET_ILCE7RM3A)\n/* 4.04: root'):]
        orig = orig[:orig.index('#else')]
        arrays = re.findall(r'orig_(set_root|refresh|open_item)\[\d+\] = \{(.*?)\};', orig, re.S)
        self.assertEqual(len(arrays), 3)
        for name, body in arrays:
            got = bytes(int(x, 16) for x in re.findall(r'0x([0-9a-f]{2})', body))
            self.assertEqual(got, layout.HOOKS[name]['original'], name)
        self.assertIn('#define SET_ROOT_PAD 2u', orig)

    def test_trampoline_replays_the_404_prologues(self):
        text = (MLV2 / 'mlv2_trampoline.S').read_text(encoding='utf-8')
        block = _target_block(text, 'MLV2_TARGET_ILCE7M3')
        for name, macro in (('set_root', 'HOOK_SET_ROOT_OFF'), ('refresh', 'HOOK_REFRESH_OFF'),
                            ('open_item', 'HOOK_OPEN_ITEM_OFF')):
            self.assertIn(f'#define {macro:<18} 0x{layout.HOOKS[name]["a7m3"]:x}', block)
        self.assertIn('add.w r3, r0, #0x18000\n    add.w r3, r3, #0x1ac', text)
        self.assertIn('sub sp, #92\n    add r7, sp, #16\n    mov r4, r0\n    add.w r0, r7, #24', text)
        self.assertIn('push.w {r4, r5, r6, r7, r8, r9, lr}\n    mov r5, r1\n    sub sp, #44', text)

    def test_core_uses_the_404_libobj_symbols(self):
        block = _target_block((MLV2 / 'core.c').read_text(encoding='utf-8'), 'MLV2_TARGET_ILCE7M3')
        for name, row in (('REF_EVMGR_DIRECT', 'event_mgr'), ('REF_OP_NEW', 'event_new'),
                          ('REF_EV_CTOR', 'event_ctor'), ('REF_EVMGR_PUSH', 'event_push')):
            m = re.search(rf'#define {name}\s+\(REF_LIBOBJ_BASE \+ 0x([0-9a-f]+)u\)', block)
            self.assertIsNotNone(m, name)
            self.assertEqual(int(m.group(1), 16), layout.LIBOBJ_EVENTS[row]['a7m3'], name)

    def test_core_has_no_hard_coded_ilce6400_menu_offsets(self):
        code = (MLV2 / 'core.c').read_text(encoding='utf-8')
        for literal in ('0x1f0u', '0x1f4u', '0x1f8u', '0x5470u', '0x9350u', '0x1118u', '0x7c8u', '0xb60u'):
            self.assertNotIn(f'menu + {literal}', code)
            self.assertNotIn(f'btn + {literal}', code)
        self.assertNotIn('0x97cu', (MLV2 / 'shim.c').read_text(encoding='utf-8'))

    def test_build_and_package_know_the_target(self):
        self.assertIn('ilce_7m3', (MLV2 / 'package.py').read_text(encoding='utf-8'))
        build = (MLV2 / 'build_wsl.sh').read_text(encoding='utf-8')
        self.assertIn('-DMLV2_TARGET_ILCE7M3=1', build)

    @doc_pin
    def test_gcc_build_is_neon_free_and_runs_in_ci(self):
        build = (MLV2 / 'build_wsl.sh').read_text(encoding='utf-8')
        self.assertIn('target_defs=(-DMLV2_TARGET_ILCE7M3=1 -mfpu=vfpv3-d16)', build)
        self.assertIn('NEON instruction in', build)
        for mod in ('HelloA7M3.mod', 'HelloAction.mod', 'HelloOptions.mod'):
            self.assertIn(mod, build)
        ci = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8')
        self.assertIn('MLV2_TARGET=ilce_7m3 bash tools/native_camera/mlv2/build_wsl.sh', ci)

    def test_diagnostic_mods_have_no_firmware_hooks(self):
        src = (MLV2 / 'hello_mod.c').read_text(encoding='utf-8')
        self.assertNotRegex(src, r'0x[0-9a-fA-F]{6,}')        # no firmware address anywhere
        for entry in ('hello_life', 'hello_action', 'hello_opts', 'hello_opts_cfg'):
            self.assertIn(f'void {entry}(int', src)
        build = (MLV2 / 'build_wsl.sh').read_text(encoding='utf-8')
        block = build[build.index('# ILCE-7M3: hookless'):]
        self.assertNotIn('--hook', block)

    def test_ilce6400_offsets_are_not_reused(self):
        for row in layout.HOOKS.values():
            self.assertNotEqual(row['a7m3'], row['a6400'])
        for row in layout.MENU_FIELDS.values():
            self.assertNotEqual(row['a7m3'], row['a6400'])


if __name__ == '__main__':
    unittest.main()
