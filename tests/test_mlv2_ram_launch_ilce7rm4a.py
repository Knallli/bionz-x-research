"""ILCE-7RM4A 1.13 one-shot volatile launcher (tools/native_camera/mlv2/ram_launch_ilce7rm4a.sh):
syntax and safety.

The launcher is the ILCE-7M3 volatile launcher (E0808) retargeted for the 7RM4A: the SD worker's
runtime contract (sd_boot_ilce7rm4a.sh, E0828) without any persistent part. It must refuse to run
from a kit directory that is not on tmpfs, refuse when a persistent Mod Loader install exists, never
write /setting or /etc, check the archive before extracting, require a stock im.elf before installing,
and verify the v2 hooks after installing. It drives the Slot 1 card at the static node /dev/mmca1
(E0828), and sorts the 7RM4A colour mods into the core's Color folder. The RAM kit constructor it is
carried by is ram_kit_ilce7m3.c (body-agnostic; dlopened by libJiritsu SET_FILE2, E0895).
"""

import re
import shutil
import subprocess
import unittest

from project_paths import PROJECT_ROOT

LAUNCHER = PROJECT_ROOT / 'tools/native_camera/mlv2/ram_launch_ilce7rm4a.sh'
KIT = PROJECT_ROOT / 'tools/native_camera/mlv2/ram_kit_ilce7m3.c'


class RamLaunchIlce7rm4aTests(unittest.TestCase):
    def setUp(self):
        self.text = LAUNCHER.read_text(encoding='ascii')
        self.code = '\n'.join(line for line in self.text.splitlines() if not line.lstrip().startswith('#'))

    @unittest.skipUnless(shutil.which('sh'), 'no POSIX sh on this host')
    def test_posix_syntax(self):
        subprocess.run(['sh', '-n', str(LAUNCHER)], check=True)

    def test_fails_closed_without_a_pinned_digest(self):
        self.assertIn('set -eu', self.code)
        self.assertIn('[ "$#" -eq 1 ] || exit 2', self.code)

    def test_kit_must_be_on_tmpfs(self):
        self.assertIn('[ "$(fs_type_of "$kit")" = tmpfs ] || exit 3', self.code)
        self.assertLess(self.code.index('fs_type_of "$kit"'), self.code.index('mkdir "$stage"'))

    def test_never_writes_setting_or_etc(self):
        for line in self.code.splitlines():
            if '/setting' in line or '/etc' in line:
                self.assertNotRegex(line, r'>\s*"?/(setting|etc)|\b(rm|mv|cp|tee|dd|truncate|chmod)\b[^|]*/(setting|etc)')
        self.assertNotIn('ld.so.preload >', self.code)
        self.assertNotIn('remount', self.code)

    def test_refuses_an_existing_persistent_install(self):
        refuse = self.code.index('A7RM4A_RAM_REFUSED persistent preload hook present')
        self.assertLess(refuse, self.code.index('find_im_pid()'))
        self.assertIn('/setting/mlv2_sd_boot_hook.so', self.code)

    def test_archive_is_checked_and_listed_before_extraction(self):
        check = self.code.index('sha256sum -c -')
        listing = self.code.index('tar -tf card.tar')
        extract = self.code.index('tar -xf card.tar')
        self.assertLess(check, listing)
        self.assertLess(listing, extract)
        self.assertEqual(len(re.findall(r'tar -x', self.code)), 1)
        self.assertIn('*/*|.*) echo "A7RM4A_RAM_BAD_MEMBER', self.code)

    def test_guard_stock_before_install_and_v2_after(self):
        stock = self.code.index("'^STATE hooks=stock v1_build=-1 shim=zero$'")
        install = self.code.index('./guard install mlv2.req')
        verify = self.code.index("'^STATE hooks=v2 v1_build=-1 shim=shim$'")
        self.assertLess(stock, install)
        self.assertLess(install, verify)
        self.assertEqual(self.code.count('./guard install'), 1)
        self.assertNotIn('upgrade', self.code)

    def test_records_persistent_state_before_and_after(self):
        pre = self.code.index('echo "A7RM4A_RAM_PRE $pre"')
        post = self.code.index('echo "A7RM4A_RAM_POST $post"')
        self.assertLess(pre, self.code.index('./guard install'))
        self.assertLess(self.code.index('./guard install'), post)
        self.assertIn('A7RM4A_RAM_PERSISTENT_UNCHANGED', self.code)

    def test_slot1_is_the_static_node_mmca1_only(self):
        # E0828: this body exposes Slot 1 only at /dev/mmca1 (QEMU and camera); no /dev/mmcb1.
        self.assertIn('[ -b /dev/mmca1 ]', self.code)
        self.assertNotIn('/dev/mmcb1', self.code)
        self.assertIn("'/libtestcmd\\.so$'", self.code)
        self.assertIn("'/viewUnified2\\.so$'", self.code)

    def test_colour_mods_go_to_the_core_color_folder(self):
        self.assertIn('Arrivederci.mod|FilmSimulations.mod) d=$mods/Color', self.code)
        self.assertNotIn('FilmSims3D', self.code)

    def test_no_ilce7m3_markers_leak(self):
        self.assertNotIn('A7M3_RAM', self.text)


class RamKitConstructorTests(unittest.TestCase):
    """The carried constructor (ram_kit_ilce7m3.c) is body-agnostic and makes no persistent write."""

    def test_only_volatile_system_calls_and_no_setting_or_etc(self):
        text = KIT.read_text(encoding='ascii')
        body = text.split('*/', 1)[1]
        self.assertNotIn('/setting', body)
        self.assertNotIn('/etc', body)
        self.assertNotIn('nflasha', body)
        self.assertIn('"/tmp_bt"', text)
        self.assertIn('KIT_LAUNCHER KIT_DIR "/mlv2_ram_launch.sh"', text)


if __name__ == '__main__':
    unittest.main()
