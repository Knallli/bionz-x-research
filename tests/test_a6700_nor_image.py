"""Tests for the constructed NOR flash image layout (E9356).

The pformat parser, the 512-byte sector placement and the overlap refusal are the real logic
here. Fixtures are synthetic; the pinned update-package hashes are checked by ``build`` itself.
"""

import unittest

from tools.research import a6700_nor_image as nor

PFORMAT = """
# IPS-X : Information Sector parameters
load_param {
    awake_start    = 4
    awake_memaddr  = 0xFE040800
}
file_param{
    path    = "DGU.bin"
    load    = 0xFE040800
    start   = 4
    size    = 64
    ldrinfo = 0
    enc     = 1
}
file_param{
    path    = "LdrBkup.bin"
    load    = 0xFE048800
    start   = 68
    size    = 4
}
file_param{
    path    = "MIS.bin"
    load    = 0xFE080000
    start   = 512
    size    = 256
    ddr     = 1
}
"""


class NorImageLayoutTest(unittest.TestCase):

    def test_parse_and_place_at_sector_offsets(self):
        members = nor.parse_pformat(PFORMAT)
        self.assertEqual([m.path for m in members], ["DGU.bin", "LdrBkup.bin", "MIS.bin"])
        self.assertEqual(members[0].offset, 4 * nor.SECTOR)
        data = {"DGU.bin": b"\x11" * 16, "MIS.bin": b"\x22" * 8}
        image, placed = nor.build_image(members, data)
        self.assertEqual(image[4 * nor.SECTOR:4 * nor.SECTOR + 16], b"\x11" * 16)
        self.assertEqual(image[4 * nor.SECTOR + 16], 0xFF)
        self.assertEqual(image[512 * nor.SECTOR:512 * nor.SECTOR + 8], b"\x22" * 8)
        statuses = {p["path"]: p["status"] for p in placed}
        self.assertEqual(statuses["LdrBkup.bin"], "unsourced")
        self.assertEqual(len(image) & (len(image) - 1), 0)  # power of two

    def test_overlap_is_refused(self):
        members = nor.parse_pformat(PFORMAT)
        data = {"DGU.bin": b"\x11" * (64 * nor.SECTOR), "LdrBkup.bin": b"\x33" * 8}
        # DGU starts at sector 4 and spans 64 sectors, so a member at sector 68 is not an overlap;
        # shift LdrBkup to sector 10 to force one.
        shifted = PFORMAT.replace("start   = 68", "start   = 10")
        with self.assertRaisesRegex(ValueError, "overlaps"):
            nor.build_image(nor.parse_pformat(shifted), data)

    def test_oversized_member_is_refused(self):
        members = nor.parse_pformat(PFORMAT)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            nor.build_image(members, {"DGU.bin": b"\x11" * (64 * nor.SECTOR + 1)})


if __name__ == "__main__":
    unittest.main()
