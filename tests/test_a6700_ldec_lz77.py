"""Focused test of the a6700-ldec decoder header against the A6400 reference (no QEMU).

The C header `a6700-ldec-lz77.h` is compiled with the host C compiler and run on six
consecutive chunk starts of the A6700 `image_02_32_IPSX.uxc` atlas (R5 section 2.1). Its output
must equal the repository A6400 decoder `ldec_lz77_decode` byte for byte (E0657 contract). Both
sides see the same bytes; this is a fixture comparison, not a re-implementation of the algorithm.
The test skips when the atlas or a C compiler is not available.
"""

import hashlib
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from src.a6400.devices.cxd90045_peripherals import ldec_lz77_decode

ROOT = Path(__file__).resolve().parents[1]
ATLAS = ROOT / "artifacts/a6700-boot/analysis/usr_full/share/app/image_02_32_IPSX.uxc"
HEADER_DIR = ROOT / "emulators/qemu-a6700/hw/misc"
CHUNK_STARTS = (0xF7CC, 0xFB43, 0x1013C, 0x104A7, 0x10A9C, 0x10E50)
BLOCK = 4096
WINDOW = 0x4000   # input bytes handed to both decoders; the decode stops at BLOCK output bytes

HARNESS = r"""
#include <stdio.h>
#include <stdlib.h>
#include "a6700-ldec-lz77.h"
int main(int argc, char **argv)
{
    FILE *f = fopen(argv[1], "rb");
    long off = strtol(argv[2], 0, 0);
    size_t n = strtoul(argv[3], 0, 0), cap = strtoul(argv[4], 0, 0), i = 0, o = 0, k;
    unsigned char *in = malloc(n), *out = malloc(cap);
    bool complete;
    int rc;
    fseek(f, off, SEEK_SET);
    n = fread(in, 1, n, f);
    rc = a6700_ldec_lz77_stream(in, n, out, cap, &i, &o, &complete);
    printf("%d %zu ", rc, o);
    for (k = 0; k < o; k++) printf("%02x", out[k]);
    printf("\n");
    return 0;
}
"""


@unittest.skipUnless(ATLAS.exists(), "image_02 atlas not extracted on this host")
@unittest.skipUnless(shutil.which("cc"), "no C compiler")
class LdecLz77HeaderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        src = Path(cls.tmp.name) / "harness.c"
        src.write_text(HARNESS)
        cls.exe = Path(cls.tmp.name) / "harness"
        subprocess.run(
            ["cc", "-O1", "-Wall", "-I", str(HEADER_DIR), str(src), "-o", str(cls.exe)],
            check=True,
        )
        cls.data = ATLAS.read_bytes()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_c(self, off, window, cap):
        res = subprocess.run(
            [str(self.exe), str(ATLAS), str(off), str(window), str(cap)],
            check=True, capture_output=True, text=True,
        )
        rc, length, hexdata = (res.stdout.split() + [""])[:3]
        return int(rc), int(length), bytes.fromhex(hexdata)

    def test_six_image02_chunks_match_a6400_decoder(self):
        for start in CHUNK_STARTS:
            with self.subTest(start=hex(start)):
                ref = ldec_lz77_decode(self.data[start:start + WINDOW], BLOCK)
                self.assertIsNotNone(ref)
                self.assertEqual(len(ref), BLOCK)
                rc, length, out = self.run_c(start, WINDOW, BLOCK)
                self.assertEqual(rc, 0)
                self.assertEqual(length, BLOCK)
                self.assertEqual(hashlib.sha256(out).digest(), hashlib.sha256(ref).digest())

    def test_truncated_input_is_incomplete_not_an_error(self):
        # Cutting the chunk short must leave the resume state at the chunk start (0 bytes out).
        rc, length, _ = self.run_c(CHUNK_STARTS[0], 64, BLOCK)
        self.assertEqual((rc, length), (0, 0))

    def test_output_overflow_is_malformed(self):
        # A cap smaller than the first chunk's output is refused, never truncated.
        rc, _, _ = self.run_c(CHUNK_STARTS[0], WINDOW, 1024)
        self.assertNotEqual(rc, 0)


if __name__ == "__main__":
    unittest.main()
