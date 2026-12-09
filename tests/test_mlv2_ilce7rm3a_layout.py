"""ILCE-7RM3A Mod Loader v2 target (E2768): the layout against the owner's 8.2.6.0 files, and the wiring of
mlv2.h, mlv2_guard.c, mlv2_trampoline.S, core.c, package.py and build_wsl.sh to that layout.

The firmware files are never committed: the binary checks run when A7RM3A_LIB_DIR names the body's
/usr/lib (viewUnified2.so, libtestcmd.so, libObj.so) and are skipped otherwise.
"""
import json
import os
import re
import unittest
from pathlib import Path

from tools.fw_profiles import catalog as catmod
from tools.native_camera.mlv2 import ilce7m3_layout as l7m3
from tools.native_camera.mlv2 import ilce7rm3a_layout as layout

from tests import test_mlv2_target_wiring as wiring
from tests.doc_pins import doc_pin  # doc/source-text pins run with PRISM_DOC_TESTS=1

ROOT = Path(__file__).resolve().parents[1]
MLV2 = ROOT / 'tools/native_camera/mlv2'
LIB_DIR = Path(os.environ['A7RM3A_LIB_DIR']) if os.environ.get('A7RM3A_LIB_DIR') else None


def _target_block(text: str, macro: str) -> str:
    """Source text between '#elif defined(MACRO)' / '#ifdef MACRO' and the next preprocessor branch."""
    m = re.search(r'#(?:elif defined\(|ifdef )' + macro + r'\)?\n(.*?)\n#(?:elif|else|endif)', text, re.S)
    if not m:
        raise AssertionError(f'{macro} block not found')
    return m.group(1)


@unittest.skipUnless(LIB_DIR and (LIB_DIR / 'viewUnified2.so').is_file(), 'A7RM3A_LIB_DIR not set')
class TestIlce7rm3aBinaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.view = (LIB_DIR / 'viewUnified2.so').read_bytes()

    def test_layout_verifies_against_the_files(self):
        out = layout.from_dir(LIB_DIR)
        self.assertEqual(out['set_root']['offset'], 0x56E8AA)
        self.assertFalse(out['set_root']['aligned'])
        self.assertTrue(out['refresh']['aligned'] and out['open_item']['aligned'])
        self.assertEqual(out['MENU_REFRESH']['vtable_slot'], 107)
        self.assertEqual(out['cave']['shim_offset'], 0x2800)

    def test_other_build_is_refused(self):
        with self.assertRaises(layout.LayoutMismatch):
            layout.verify(self.view, expect_sha256='0' * 64)
        for name in ('set_root', 'refresh', 'open_item'):
            data = bytearray(self.view)
            data[layout.HOOKS[name]['a7rm3a'] + 2] ^= 1
            with self.assertRaises(layout.LayoutMismatch, msg=name):
                layout.verify(bytes(data), expect_sha256=None)

    def test_a_neighbouring_plt_entry_is_refused(self):
        data = bytearray(self.view)
        row = layout.CONSTANTS['SET_TEXT']
        data[row['a7rm3a']:row['a7rm3a'] + 4] = b'\0' * 4
        with self.assertRaises(layout.LayoutMismatch):
            layout.verify(bytes(data), expect_sha256=None)

    def test_the_4_04_bytes_sit_0x14020_lower(self):
        # The hook sites carry the ILCE-7M3 4.04 originals; every address the loader uses inside
        # PAS_MenuListTab is 0x14020 higher on 4.04 (E2768; five helpers it does not use are reordered).
        for name, row in layout.HOOKS.items():
            self.assertEqual(row['original'], l7m3.HOOKS[name]['original'], name)
            self.assertEqual(row['a7m3'] - row['a7rm3a'], 0x14020, name)
        self.assertEqual(l7m3.MENU_REFRESH - layout.MENU_REFRESH, 0x14020)


class TestIlce7rm3aWiring(unittest.TestCase):
    def test_header_constants_match_the_layout(self):
        block = _target_block((MLV2 / 'mlv2.h').read_text(encoding='utf-8'), 'MLV2_TARGET_ILCE7RM3A')
        f = {k: v['a7rm3a'] for k, v in layout.MENU_FIELDS.items()}
        want = {'MLV2_SET_TEXT_OFF': layout.CONSTANTS['SET_TEXT']['a7rm3a'],
                'MLV2_SET_MODE_OFF': layout.CONSTANTS['SET_MODE']['a7rm3a'],
                'MLV2_MENU_REFRESH_OFF': layout.MENU_REFRESH,
                'MLV2_MENU_TAB': f['tab'], 'MLV2_MENU_PAGE': f['page'], 'MLV2_MENU_ROW': f['row'],
                'MLV2_MENU_TITLE': f['title'], 'MLV2_MENU_ROWS': f['rows'], 'MLV2_MENU_ROW_STRIDE': f['row_stride'],
                'MLV2_ROW_LABEL': f['row_label'], 'MLV2_ROW_VALUE': f['row_value'],
                'MLV2_MENU_TABBAR_ICON': f['tabbar_icon']}
        for name, value in want.items():
            m = re.search(rf'#define {name}\s+(0x[0-9a-fA-F]+)u', block)
            self.assertIsNotNone(m, name)
            self.assertEqual(int(m.group(1), 16), value, name)
        self.assertIn(f'(MLV2_REF_VIEW_BASE + 0x{layout.V1_ANCHOR["offset"]:x}u)', block)
        self.assertIn('#define MLV2_REF_SHIM_ADDR    0x05662800u', block)

    def test_guard_constants_and_original_bytes_match_the_layout(self):
        text = (MLV2 / 'mlv2_guard.c').read_text(encoding='utf-8')
        block = _target_block(text, 'MLV2_TARGET_ILCE7RM3A')
        for macro, value in (('HOOK_SET_ROOT', layout.HOOKS['set_root']['a7rm3a']),
                             ('HOOK_REFRESH', layout.HOOKS['refresh']['a7rm3a']),
                             ('HOOK_OPEN_ITEM', layout.HOOKS['open_item']['a7rm3a']),
                             ('RECT_TBL1_SLOT6', layout.RECT_TABLES['rect_tbl1_slot6']['a7rm3a']),
                             ('RECT_TBL2_SLOT6', layout.RECT_TABLES['rect_tbl2_slot6']['a7rm3a']),
                             ('RECT_TBL1_SLOT6_FW200', layout.RECT_TABLES['rect_tbl1_slot6']['a7rm3a']),
                             ('RECT_TBL2_SLOT6_FW200', layout.RECT_TABLES['rect_tbl2_slot6']['a7rm3a'])):
            self.assertIn(f'#define {macro:<21} (REF_VIEW_BASE + 0x{value:x}u)', block)
        start = text.index('#if defined(MLV2_TARGET_ILCE7M3) || defined(MLV2_TARGET_ILCE7RM3A)\n')
        orig = text[start:text.index('#else', start)]
        arrays = re.findall(r'orig_(set_root|refresh|open_item)\[\d+\] = \{(.*?)\};', orig, re.S)
        self.assertEqual(len(arrays), 3)
        for name, body in arrays:
            got = bytes(int(x, 16) for x in re.findall(r'0x([0-9a-f]{2})', body))
            self.assertEqual(got, layout.HOOKS[name]['original'], name)
        self.assertIn('#define SET_ROOT_PAD 2u', orig)
        self.assertEqual(layout.HOOKS['set_root']['a7rm3a'] % 4, 2)

    def test_trampoline_offsets_and_replays(self):
        text = (MLV2 / 'mlv2_trampoline.S').read_text(encoding='utf-8')
        block = _target_block(text, 'MLV2_TARGET_ILCE7RM3A')
        for name, macro in (('set_root', 'HOOK_SET_ROOT_OFF'), ('refresh', 'HOOK_REFRESH_OFF'),
                            ('open_item', 'HOOK_OPEN_ITEM_OFF')):
            self.assertIn(f'#define {macro:<18} 0x{layout.HOOKS[name]["a7rm3a"]:x}', block)
        # The three replays are the 4.04 ones, selected for both targets.
        self.assertEqual(text.count('#if defined(MLV2_TARGET_ILCE7M3) || defined(MLV2_TARGET_ILCE7RM3A)\n'), 3)
        # Resume points: +0x11 and +0x1d (set_root), +0x0f (refresh), +0x09 (open_item), Thumb bit set.
        self.assertEqual(layout.HOOKS['set_root']['resume'], (0x56E8AA + 0x10, 0x56E8AA + 0x1C))
        self.assertEqual(layout.HOOKS['refresh']['resume'], (0x56EA00 + len(layout.HOOKS['refresh']['replay']),))
        self.assertEqual(layout.HOOKS['open_item']['resume'], (0x56EFB0 + len(layout.HOOKS['open_item']['replay']),))

    def test_core_uses_the_7rm3a_libobj_symbols_and_the_4_04_paths(self):
        code = (MLV2 / 'core.c').read_text(encoding='utf-8')
        block = _target_block(code, 'MLV2_TARGET_ILCE7RM3A')
        for name, row in (('REF_EVMGR_DIRECT', 'event_mgr'), ('REF_OP_NEW', 'event_new'),
                          ('REF_EV_CTOR', 'event_ctor'), ('REF_EVMGR_PUSH', 'event_push')):
            m = re.search(rf'#define {name}\s+\(REF_LIBOBJ_BASE \+ 0x([0-9a-f]+)u\)', block)
            self.assertIsNotNone(m, name)
            self.assertEqual(int(m.group(1), 16), layout.LIBOBJ_EVENTS[row]['a7rm3a'], name)
        # No ILCE-6400 CTX v2 migration and no ModsTabLook; MENU key through the direct g_pEvtMgr. Read from
        # what the preprocessor keeps for this target, whatever form the shared conditions take.
        kept = {src for src, _, _ in wiring.compiled(code, 'ilce_7rm3a')[0]}
        self.assertNotIn('#define V2_MAX_MODS  12u', kept)
        self.assertNotIn('if (c->magic == CTX_MAGIC && c->version == 2u) {', kept)
        self.assertIn("return 0;   /* a6100/a7c have no v1 ModsTabLook hook; always use the sixth tab's icon */", kept)
        self.assertIn('uint32_t mgr = *(volatile uint32_t *)(REF_EVMGR_DIRECT + b);', kept)
        header = (MLV2 / 'mlv2.h').read_text(encoding='utf-8')
        no_refresh = re.search(r'#if ([^\n]*)\n#define MLV2_NO_MENU_REFRESH', header)
        self.assertIsNotNone(no_refresh)
        self.assertNotIn('ILCE7RM3A', no_refresh.group(1))   # the native refresh is called

    @doc_pin
    def test_build_and_package_know_the_target(self):
        self.assertIn('"ilce_7rm3a"', (MLV2 / 'package.py').read_text(encoding='utf-8'))
        build = (MLV2 / 'build_wsl.sh').read_text(encoding='utf-8')
        self.assertIn('target_defs=(-DMLV2_TARGET_ILCE7RM3A=1 -mfpu=vfpv3-d16)', build)
        self.assertIn('if [[ "$TARGET" == "ilce_7m3" || "$TARGET" == "ilce_7rm3a" || "$TARGET" == "ilce_7rm4a" ]]; then', build)
        ci = (ROOT / '.github/workflows/ci.yml').read_text(encoding='utf-8')
        self.assertIn('MLV2_TARGET=ilce_7rm3a bash tools/native_camera/mlv2/build_wsl.sh', ci)

    def test_profile_tool_agrees_where_it_found_a_value(self):
        # tools/fw_profiles resolved 8 of the loader's 13 sites on this body by itself and flagged 5 for a
        # person; the target supplies those 5 and matches the other 8 (committed profile, no firmware needed).
        prof = json.loads((ROOT / 'tools/fw_profiles/profiles/ilce7rm3a-fwunknown-8260.json').read_text(encoding='utf-8'))
        rows = {c['target']: c for c in catmod.check_repo_targets(catmod.load(), [prof])}['MLV2_TARGET_ILCE7RM3A']['rows']
        verdicts = {r['site']: r['verdict'] for r in rows}
        flagged = {'MLV2.HOOK_SET_ROOT', 'MLV2.HOOK_REFRESH', 'MLV2.HOOK_OPEN_ITEM', 'MLV2.MENU_REFRESH',
                   'MLV2.RECT_TBL2_SLOT6'}
        self.assertEqual({s for s, v in verdicts.items() if v == 'not found'}, flagged)
        self.assertTrue(all(v == 'same' for s, v in verdicts.items() if s not in flagged), verdicts)
        self.assertEqual(len(verdicts), 13)

    def test_layout_tables_are_consistent(self):
        for row in layout.RECT_TABLES.values():
            self.assertEqual(row['a7rm3a'], row['prefix_off'] + len(layout.RECT_PREFIX))
        self.assertEqual(layout.MENU_REFRESH_VTABLE_SLOT, layout.MENU_LIST_TAB_VTABLE + 8 + 107 * 4)
        a = layout.V1_ANCHOR
        self.assertEqual(a['offset'], a['bss_vaddr'] + a['bss_size'])
        self.assertLessEqual(a['offset'] + 8, (a['offset'] + 0xFFF) & ~0xFFF)
        for row in layout.MENU_FIELDS.values():
            self.assertEqual(row['a7rm3a'], row['a7m3'])
        for row in layout.HOOKS.values():
            self.assertNotEqual(row['a7rm3a'], row['a6400'])


if __name__ == '__main__':
    unittest.main()
