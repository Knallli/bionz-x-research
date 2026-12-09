"""Mod Loader v2 retargeted to the ILCE-7RM4A 1.13 build 39103_07.2026013101 (E0828).

Binary checks run only when the 1.13 libraries are present (firmware is never committed): ILCE7RM4A_LIB_DIR,
else the fw_profiles cache (FW_PROFILES_CACHE or .cache/fw-cache) entry ilce7rm4a-fw113/usr/lib.
The wiring checks always run and keep the C/assembly sources in step with ilce7rm4a_layout.py.
"""

import os
import re
import struct
import unittest
from pathlib import Path
from unittest import mock

from tools.native_camera.mlv2 import ilce7rm4a_layout as layout
from tests.doc_pins import doc_pin  # doc/source-text pins run with PRISM_DOC_TESTS=1

ROOT = Path(__file__).resolve().parents[1]
MLV2 = ROOT / 'tools/native_camera/mlv2'
_CACHE = Path(os.environ.get('FW_PROFILES_CACHE', ROOT / '.cache/fw-cache'))
LIB_DIR = Path(os.environ.get('ILCE7RM4A_LIB_DIR', _CACHE / 'ilce7rm4a-fw113/usr/lib'))
ILCE6400_ROW_DRAW = bytes.fromhex('2de9f04f9bb006af044607f12000')


def _target_block(text: str, macro: str) -> str:
    """Source text between '#elif defined(MACRO)' / '#ifdef MACRO' and the next preprocessor branch."""
    m = re.search(r'#(?:elif defined\(|ifdef )' + macro + r'\)?\n(.*?)\n#(?:elif|else|endif)', text, re.S)
    if not m:
        raise AssertionError(f'{macro} block not found')
    return m.group(1)


@unittest.skipUnless((LIB_DIR / 'viewUnified2.so').is_file(), 'ILCE-7RM4A 1.13 libraries not present in this checkout')
class TestIlce7rm4aBinaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.view = (LIB_DIR / 'viewUnified2.so').read_bytes()

    def test_layout_verifies_against_the_113_files(self):
        out = layout.from_dir(LIB_DIR)
        self.assertEqual((out['set_root']['offset'], out['refresh']['offset'], out['open_item']['offset']),
                         (0x6E22E4, 0x6E2728, 0x6E2CEC))
        self.assertTrue(all(out[k]['aligned'] for k in ('set_root', 'refresh', 'open_item')))
        self.assertEqual((out['rect_tbl1_slot6']['offset'], out['rect_tbl2_slot6']['offset']), (0x8DFB84, 0x8DFC04))
        self.assertEqual(out['cave']['shim_offset'], 0x2800)

    def test_the_ilce6400_row_draw_prologue_occurs_once(self):
        # The ILCE-7M3 4.04 row-draw prologue (frame 0x5c/0x10) occurs once, in PAS_ExtFlashMenuListTab (0x6da348).
        self.assertEqual(self.view.count(ILCE6400_ROW_DRAW), 1)
        self.assertEqual(self.view.count(bytes.fromhex('2de9f04f97b004af044607f11800')), 1)
        self.assertEqual(self.view.find(ILCE6400_ROW_DRAW), layout.HOOKS['refresh']['a7rm4a'])

    def test_menu_refresh_calls_the_row_draw_then_the_listed_callees(self):
        from tools.research.elf32_lite import thumb_bl_target
        self.assertEqual(layout.MENU_REFRESH, layout.HOOKS['open_item']['a7rm4a'] + 0xCC)   # as 0x5ac044 / 0x5ac110
        calls = []
        for off in range(layout.MENU_REFRESH, layout.MENU_REFRESH + 0x50, 2):
            t = thumb_bl_target(self.view, off, 0)
            if t is not None:
                calls.append(t & ~1)
        self.assertEqual(calls[:7], list(layout.MENU_REFRESH_CALLEES[:7]))
        self.assertEqual(calls[7], layout.HOOKS['refresh']['a7rm4a'])

    def test_other_build_is_refused(self):
        with self.assertRaises(layout.LayoutMismatch):
            layout.verify(self.view, expect_sha256='0' * 64)
        for site in ('set_root', 'refresh', 'open_item'):
            data = bytearray(self.view)
            data[layout.HOOKS[site]['a7rm4a'] + 2] ^= 1
            with self.assertRaises(layout.LayoutMismatch):
                layout.verify(bytes(data), expect_sha256=None)

    def test_rx_segment_is_the_113_one(self):
        phoff, phentsize, phnum = struct.unpack_from('<I', self.view, 0x1C)[0], *struct.unpack_from('<HH', self.view, 0x2A)
        rx = [phoff + i * phentsize for i in range(phnum)
              if struct.unpack_from('<I', self.view, phoff + i * phentsize)[0] == 1
              and struct.unpack_from('<I', self.view, phoff + i * phentsize + 24)[0] & 1]
        self.assertEqual(len(rx), 1)
        self.assertEqual(struct.unpack_from('<I', self.view, rx[0] + 16)[0], layout.VIEW_RX_FILESZ)
        data = bytearray(self.view)
        struct.pack_into('<I', data, rx[0] + 16, layout.VIEW_RX_FILESZ - 0x100)
        with self.assertRaises(layout.LayoutMismatch):
            layout.verify(bytes(data), expect_sha256=None)

    def test_plt_entry_of_another_import_is_refused(self):
        wrong = {**layout.CONSTANTS, 'SET_TEXT': {**layout.CONSTANTS['SET_TEXT'], 'a7rm4a': 0x175E30 - 0x10}}
        with mock.patch.object(layout, 'CONSTANTS', wrong):
            with self.assertRaises(layout.LayoutMismatch):
                layout.verify(self.view, expect_sha256=None)

    def test_resume_points_follow_the_replayed_bytes(self):
        self.assertEqual(layout.HOOKS['set_root']['resume'], (0x6E22E4 + 16, 0x6E22E4 + 0x1C))
        self.assertEqual(layout.HOOKS['refresh']['resume'], (0x6E2728 + len(layout.HOOKS['refresh']['replay']),))
        self.assertEqual(layout.HOOKS['open_item']['resume'], (0x6E2CEC + len(layout.HOOKS['open_item']['replay']),))

    def test_v1_anchor_fits_before_the_page_end(self):
        a = layout.V1_ANCHOR
        self.assertEqual(a['offset'], a['bss_vaddr'] + a['bss_size'])
        self.assertLessEqual(a['offset'] + 8, (a['offset'] + 0xFFF) & ~0xFFF)


class TestIlce7rm4aWiring(unittest.TestCase):
    def test_header_constants_match_the_layout(self):
        block = _target_block((MLV2 / 'mlv2.h').read_text(encoding='utf-8'), 'MLV2_TARGET_ILCE7RM4A')
        for name, value in (('MLV2_SET_TEXT_OFF', layout.CONSTANTS['SET_TEXT']['a7rm4a']),
                            ('MLV2_SET_MODE_OFF', layout.CONSTANTS['SET_MODE']['a7rm4a']),
                            ('MLV2_MENU_REFRESH_OFF', layout.MENU_REFRESH)):
            m = re.search(rf'#define {name}\s+(0x[0-9a-fA-F]+)u', block)
            self.assertIsNotNone(m, name)
            self.assertEqual(int(m.group(1), 16), value, name)
        self.assertIn(f'(MLV2_REF_VIEW_BASE + 0x{layout.V1_ANCHOR["offset"]:x}u)', block)
        self.assertNotIn('MLV2_MENU_TAB', block)       # the ILCE-6400 members (default block) apply

    def test_menu_members_are_the_ilce6400_defaults(self):
        header = (MLV2 / 'mlv2.h').read_text(encoding='utf-8')
        default = header[header.index('#ifndef MLV2_MENU_TAB'):]
        for macro, field in (('MLV2_MENU_TAB', 'tab'), ('MLV2_MENU_PAGE', 'page'), ('MLV2_MENU_ROW', 'row'),
                             ('MLV2_MENU_TITLE', 'title'), ('MLV2_MENU_ROWS', 'rows'),
                             ('MLV2_MENU_ROW_STRIDE', 'row_stride'), ('MLV2_ROW_LABEL', 'row_label'),
                             ('MLV2_ROW_VALUE', 'row_value'), ('MLV2_MENU_TABBAR_ICON', 'tabbar_icon')):
            m = re.search(rf'#define {macro}\s+(0x[0-9a-fA-F]+)u', default)
            self.assertEqual(int(m.group(1), 16), layout.MENU_FIELDS[field]['a7rm4a'], macro)
            self.assertEqual(layout.MENU_FIELDS[field]['a7rm4a'], layout.MENU_FIELDS[field]['a6400'], field)
        no_refresh = re.search(r'#if ([^\n]*)\n#define MLV2_NO_MENU_REFRESH', header).group(1)
        self.assertNotIn('MLV2_TARGET_ILCE7RM4A', no_refresh)    # the core calls the native 1.13 menu refresh

    def test_guard_constants_and_original_bytes_match_the_layout(self):
        text = (MLV2 / 'mlv2_guard.c').read_text(encoding='utf-8')
        block = _target_block(text, 'MLV2_TARGET_ILCE7RM4A')
        for macro, value in (('HOOK_SET_ROOT', layout.HOOKS['set_root']['a7rm4a']),
                             ('HOOK_REFRESH', layout.HOOKS['refresh']['a7rm4a']),
                             ('HOOK_OPEN_ITEM', layout.HOOKS['open_item']['a7rm4a']),
                             ('RECT_TBL1_SLOT6', layout.RECT_TABLES['rect_tbl1_slot6']['a7rm4a']),
                             ('RECT_TBL2_SLOT6', layout.RECT_TABLES['rect_tbl2_slot6']['a7rm4a']),
                             ('RECT_TBL1_SLOT6_FW200', layout.RECT_TABLES['rect_tbl1_slot6']['a7rm4a']),
                             ('RECT_TBL2_SLOT6_FW200', layout.RECT_TABLES['rect_tbl2_slot6']['a7rm4a'])):
            self.assertIn(f'#define {macro:<21} (REF_VIEW_BASE + 0x{value:x}u)', block)

        def array(src, name):
            m = re.search(rf'orig_{name}\[\d+\] = \{{(.*?)\}};', src, re.S)
            return bytes(int(x, 16) for x in re.findall(r'0x([0-9a-f]{2})', m.group(1)))

        # The ILCE-6400 branch of the original bytes (after the ZV-E10 row draw) is the one this target compiles.
        common = text[text.index('#else\nstatic const unsigned char orig_set_root[16]'):text.index('#define SET_ROOT_PAD 0u')]
        self.assertEqual(array(common, 'set_root'), layout.HOOKS['set_root']['original'])
        self.assertEqual(array(common, 'open_item'), layout.HOOKS['open_item']['original'])
        ilce6400 = common[common.index('#else\nstatic const unsigned char orig_refresh[16]', 1):]
        self.assertEqual(array(ilce6400, 'refresh'), layout.HOOKS['refresh']['original'])

    def test_trampoline_hook_offsets(self):
        block = _target_block((MLV2 / 'mlv2_trampoline.S').read_text(encoding='utf-8'), 'MLV2_TARGET_ILCE7RM4A')
        for name, macro in (('set_root', 'HOOK_SET_ROOT_OFF'), ('refresh', 'HOOK_REFRESH_OFF'),
                            ('open_item', 'HOOK_OPEN_ITEM_OFF')):
            self.assertIn(f'#define {macro:<18} 0x{layout.HOOKS[name]["a7rm4a"]:x}', block)

    def test_core_uses_the_113_libobj_symbols(self):
        block = _target_block((MLV2 / 'core.c').read_text(encoding='utf-8'), 'MLV2_TARGET_ILCE7RM4A')
        for name, row in (('REF_EVMGR_DIRECT', 'event_mgr'), ('REF_OP_NEW', 'event_new'),
                          ('REF_EV_CTOR', 'event_ctor'), ('REF_EVMGR_PUSH', 'event_push')):
            m = re.search(rf'#define {name}\s+\(REF_LIBOBJ_BASE \+ 0x([0-9a-f]+)u\)', block)
            self.assertIsNotNone(m, name)
            self.assertEqual(int(m.group(1), 16), layout.LIBOBJ_EVENTS[row]['a7rm4a'], name)
        self.assertEqual(layout.LIBOBJ_EVENTS['event_new']['a7rm4a'] & 1, 0)    # ARM half of the PLT entry
        for row in ('event_ctor', 'event_push'):
            self.assertEqual(layout.LIBOBJ_EVENTS[row]['a7rm4a'] & 1, 1)       # Thumb entries

    @doc_pin
    def test_build_and_package_know_the_target(self):
        self.assertIn('"ilce_7rm4a"', (MLV2 / 'package.py').read_text(encoding='utf-8'))
        build = (MLV2 / 'build_wsl.sh').read_text(encoding='utf-8')
        self.assertIn('target_defs=(-DMLV2_TARGET_ILCE7RM4A=1 -mfpu=vfpv3-d16)', build)
        self.assertIn('"$TARGET" == "ilce_7rm4a" ]]; then', build)
        ci = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8')
        self.assertIn('MLV2_TARGET=ilce_7rm4a bash tools/native_camera/mlv2/build_wsl.sh', ci)

    def test_offsets_differ_from_the_ilce6400_ones(self):
        for row in layout.HOOKS.values():
            self.assertNotEqual(row['a7rm4a'], row['a6400'])
            self.assertEqual(row['original'], {'set_root': bytes.fromhex('044600af51b100f5c23303f52b731960'),
                                               'refresh': bytes.fromhex('2de9f04f9bb006af044607f120004ff0'),
                                               'open_item': bytes.fromhex('00f5c23303f52c732de9f043')}[
                                                   next(k for k, v in layout.HOOKS.items() if v is row)])


if __name__ == '__main__':
    unittest.main()
