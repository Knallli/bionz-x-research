"""F-121: queue-id search finds literals and movz/movk pairs (constructed words, no firmware)."""
import struct
import unittest
from unittest import mock

from tools.research import a6700_binsearch as bs


def movz(rd, imm, hw=0, x=False):
    return (0xD2800000 if x else 0x52800000) | (hw << 21) | (imm << 5) | rd


def movk(rd, imm, hw=0, x=False):
    return (0xF2800000 if x else 0x72800000) | (hw << 21) | (imm << 5) | rd


class QidTests(unittest.TestCase):
    def test_pairs_literal_and_lone(self):
        nop = 0xD503201F
        words = [nop, movz(3, 0x014D), nop, movk(3, 0x003E, hw=1), nop, movz(5, 0x014D), nop]
        code = struct.pack(f"<{len(words)}I", *words)
        data = code + struct.pack("<I", 0x003E014D)
        with mock.patch.object(bs, "exec_ranges", return_value=[(0, len(code), 0x1000)]):
            res = bs.scan_qid(data, 0x003E014D, window=4)
        self.assertEqual(res["movz_movk_pairs"], [{"va": "0x1004", "high_va": "0x100C", "reg": 3}])
        self.assertEqual(res["low_half_only"], [{"va": "0x1014", "reg": 5}])
        self.assertEqual(res["literal_offsets"], [f"0x{len(code):X}"])

    def test_low_half_prefilter(self):
        rx = bs.low_half_regex(0x014D)
        self.assertTrue(rx.search(struct.pack("<I", movz(17, 0x014D, x=True))))
        self.assertIsNone(rx.search(struct.pack("<I", movz(17, 0x014E))))


if __name__ == "__main__":
    unittest.main()
