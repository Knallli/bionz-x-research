"""ILCE-7RM4A still capture to a JPEG on the card (E0820).

* caif-capture-sync=on (CAIF_CAPTURE_SYNC=1) is an opt-in startup option of
  the sony-a6400 machine family: (3, 12) EBC follows (3, 5) CAP_DATA after
  500 us instead of 2 ms, and the 50 ms sub-micro heartbeat makes no strobe
  or SM_REQ edge while the CAIF link is busy.  Off, the CAIF timing is the
  one every earlier record used.
* caif-frame-pad (CAIF_FRAME_PAD, default on, E0821) sends the (3, 0) and
  (3, 12) frames as 24 B: av-cam (ILCE-7RM4A 1.13 and ILCE-6400 2.00)
  receives a CAIF body at offset 8 of an osal_uipc message allocated with
  exactly the header length, which overruns the pool block for lengths with
  length % 32 in 13..20.  CAIF_FRAME_PAD=0 reproduces the overrun.
* The SA tanz_sort full-frame bound admits the 9504 x 6336 ILCE-7RM4A frame
  (198 tanzaku strips), above the 8192 bound kept for single encode ops.
"""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from project_paths import PROJECT_ROOT
from tests.test_qemu_emmc import NATIVE_AVAILABLE
from tests import test_qemu_liveview
from tests.doc_pins import doc_pin  # doc/source-text pins run with PRISM_DOC_TESTS=1

OVERLAY = PROJECT_ROOT / 'emulators/qemu-a6400/qemu-overlay'


@unittest.skipUnless(NATIVE_AVAILABLE, 'Optional WSL/Linux sony-a6400 QEMU build absent')
class QemuA7rm4aCaifCaptureSyncTests(unittest.TestCase):
    start_qtest = test_qemu_liveview.QemuLiveViewPipelineTests.start_qtest
    _stop_proc = test_qemu_liveview.QemuLiveViewPipelineTests._stop_proc
    qtest = test_qemu_liveview.QemuLiveViewPipelineTests.qtest

    def test_machine_accepts_caif_capture_sync(self):
        for machine in ('sony-a7rm4a,still-capture=on,caif-capture-sync=on',
                        'sony-a6400,caif-capture-sync=off',
                        'sony-a6400,still-capture=on,caif-frame-pad=off'):
            with self.subTest(machine=machine):
                proc, _ = self.start_qtest(machine)
                pending = [b'']
                self.qtest(proc, pending, 'clock_step 100000000')
                self.assertIsNone(proc.poll())


class A7rm4aJpegCaptureSourceTests(unittest.TestCase):
    @doc_pin
    def test_run_sh_maps_caif_capture_sync(self):
        text = (PROJECT_ROOT / 'emulators/qemu-a6400/run.sh').read_text(encoding='utf-8')
        self.assertIn('CAIF_CAPTURE_SYNC=1', text)
        self.assertIn('MACHINE="$MACHINE,caif-capture-sync=on"', text)

    @doc_pin
    def test_run_sh_maps_caif_frame_pad_opt_out(self):
        text = (PROJECT_ROOT / 'emulators/qemu-a6400/run.sh').read_text(encoding='utf-8')
        self.assertIn('if [ "${CAIF_FRAME_PAD:-1}" = 0 ]; then', text)
        self.assertIn('MACHINE="$MACHINE,caif-frame-pad=off"', text)

    def test_caif_capture_sync_is_off_by_default(self):
        text = (OVERLAY / 'hw/arm/sony_a6400.c').read_text(encoding='utf-8')
        self.assertRegex(text, r'\nstatic bool sony_a6400_caif_capture_sync;\n')
        self.assertIn('"caif-capture-sync is a startup option"', text)

    def test_caif_frame_pad_is_on_by_default(self):
        text = (OVERLAY / 'hw/arm/sony_a6400.c').read_text(encoding='utf-8')
        self.assertRegex(text, r'\nstatic bool sony_a6400_caif_frame_pad = true;\n')
        self.assertIn('"caif-frame-pad is a startup option"', text)

    def test_caif_frame_len_helper_is_gated_and_used(self):
        text = (OVERLAY / 'hw/arm/sony_a6400.c').read_text(encoding='utf-8')
        helper = re.search(r'static uint16_t caif_capture_frame_len\(uint16_t len\)\n\{(.*?)\n\}',
                           text, re.S).group(1)
        self.assertIn('sony_a6400_caif_frame_pad && r >= 13 && r <= 20', helper)
        self.assertNotIn('caif_capture_sync', helper)
        self.assertIn('(len & ~31u) + 24', helper)
        enqueue = re.search(r'static void caif_enqueue\(.*?\n\}', text, re.S).group(0)
        self.assertIn('len = caif_capture_frame_len(len);', enqueue)

    def test_padded_lengths_fit_the_osal_uipc_block(self):
        # osal_uipc (ILCE-7RM4A 1.13; ILCE-6400 2.00 differs only by a 4- or
        # 8-byte shift of these functions): message = block + 12; lengths <= 20
        # take a 32-byte fblock, others a ((len + 0x2B) & ~0x1F) vblock.
        # av-cam writes 8 + len bytes from the message start.
        def overrun(length):
            block = 32 if length <= 0x14 else (length + 0x2B) & ~0x1F
            return max(0, 12 + 8 + length - block)

        def padded(length):  # mirrors caif_capture_frame_len() when on
            r = length & 31
            return (length & ~31) + 24 if 13 <= r <= 20 else length

        for length in range(1, 4097):
            with self.subTest(length=length):
                self.assertEqual(overrun(length) > 0, 13 <= length % 32 <= 20)
                self.assertEqual(overrun(padded(length)), 0)
                self.assertGreaterEqual(padded(length), length)
        self.assertEqual((overrun(0x14), overrun(0x0E)), (8, 2))
        self.assertEqual((padded(0x14), padded(0x0E)), (24, 24))
        for length in (0x60, 0x0A, 0x0608):
            self.assertEqual(padded(length), length)

    def test_tanz_sort_bound_admits_the_ilce_7rm4a_frame(self):
        text = (OVERLAY / 'hw/misc/cxd90014_sa.c').read_text(encoding='utf-8')
        bound = int(re.search(r'#define SA_TANZ_SORT_MAX_DIM (\d+)u', text).group(1))
        self.assertGreaterEqual(bound, 9504)
        self.assertLessEqual(bound, 65535)
        self.assertIn('t_total_width <= SA_TANZ_SORT_MAX_DIM', text)


PLUGIN = PROJECT_ROOT / 'emulators/qemu-a6400/tools/osal_uipc_fbwatch.c'
QEMU_PLUGIN_INCLUDE = Path(os.environ.get('A6400_QEMU_DIR', str(Path.home() / 'sony-a6400-qemu-11.1.3'))) / 'include/plugins'


class OsalUipcFbwatchPluginTests(unittest.TestCase):
    def test_plugin_knows_both_bodies(self):
        text = PLUGIN.read_text(encoding='utf-8')
        self.assertIn('sioread = 0x63aa23c8 - 0x45f8c;', text)
        self.assertIn('OFF_VALLOC += 4; OFF_ALLOC += 8;', text)
        self.assertIn('OFF_INIT = 0x504c', text)

    @unittest.skipUnless((QEMU_PLUGIN_INCLUDE / 'qemu-plugin.h').is_file() and shutil.which('gcc')
                         and shutil.which('pkg-config'), 'QEMU plugin headers or gcc absent')
    def test_plugin_compiles(self):
        glib = subprocess.run(['pkg-config', '--cflags', '--libs', 'glib-2.0'],
                              capture_output=True, text=True)
        if glib.returncode:
            self.skipTest('glib-2.0 development files absent')
        with tempfile.TemporaryDirectory() as tmp:
            out = subprocess.run(['gcc', '-O2', '-shared', '-fPIC', '-Wall', '-Werror',
                                  f'-I{QEMU_PLUGIN_INCLUDE}', *glib.stdout.split(), str(PLUGIN),
                                  '-o', str(Path(tmp) / 'fbwatch.so')], capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)


if __name__ == '__main__':
    unittest.main()
