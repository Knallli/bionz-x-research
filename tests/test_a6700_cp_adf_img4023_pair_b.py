"""E9323: second exact row for the cp-adf-img4023 opt-in (0x90030001 pid 0x4023, len 12).

The row is the head-44 row of the E9323 flag-on run (r23-on, model.log idx 44):
    dst=0x90030001 len=12 src=0x80020002
    body 05 00 23 40 11 00 00 80 03 00 00 00
Sender FUN_03600608 (send-only, NULL reply); in[0] = 0x80000011, w2 = 0x03.
Source-level checks only: no QEMU process, firmware or camera input.
"""

from __future__ import annotations

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
MACHINE_C = ROOT / "emulators" / "qemu-a6700" / "hw" / "arm" / "sony-a6700.c"

QID = 0x90030001
SRC = 0x80020002
LEN = 12
W2 = 0x00000003
PAIR_A = 0x8000000D   # E9322 head-41 row
PAIR_B = 0x80000011   # E9323 head-44 row

LIVE_B = bytes.fromhex("05 00 23 40 11 00 00 80 03 00 00 00")


def _is_request(raw: bytes, length: int, dst: int = QID, src: int = SRC) -> bool:
    if dst != QID or length != LEN or len(raw) < LEN or src != SRC:
        return False
    if raw[0] != 0x05 or raw[1] != 0x00 or raw[2] != 0x23 or raw[3] != 0x40:
        return False
    w1 = int.from_bytes(raw[4:8], "little")
    w2 = int.from_bytes(raw[8:12], "little")
    return w1 in (PAIR_A, PAIR_B) and w2 == W2


class Img4023PairB(unittest.TestCase):
    def test_live_row_matches(self) -> None:
        self.assertTrue(_is_request(LIVE_B, LEN))

    def test_pair_a_still_matches(self) -> None:
        raw = bytes.fromhex("05 00 23 40 0d 00 00 80 03 00 00 00")
        self.assertTrue(_is_request(raw, LEN))

    def test_neighbouring_w1_never_matches(self) -> None:
        for w1 in (0x80000010, 0x80000012, 0x8000000E, 0):
            raw = bytes([5, 0, 0x23, 0x40]) + w1.to_bytes(4, "little") \
                + W2.to_bytes(4, "little")
            self.assertFalse(_is_request(raw, LEN), hex(w1))

    def test_wrong_length_dst_src_never_matches(self) -> None:
        self.assertFalse(_is_request(LIVE_B, 16))
        self.assertFalse(_is_request(LIVE_B, LEN, dst=0x90040193))
        self.assertFalse(_is_request(LIVE_B, LEN, src=0x80020003))

    def test_wrong_selector_never_matches(self) -> None:
        raw = LIVE_B[:8] + (0x04).to_bytes(4, "little")
        self.assertFalse(_is_request(raw, LEN))


class Img4023PairBSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = MACHINE_C.read_text(encoding="utf-8")

    def test_pair_b_is_defined_and_matched(self) -> None:
        self.assertIn("#define A6700_CP_IMG4023_W1B         0x80000011U", self.src)
        self.assertIn("(pair_a || pair_b);", self.src)

    def test_ack_only_act_unchanged(self) -> None:
        self.assertIn("A6700_CP_ACT_IMG_4023,      /* consume + ack only", self.src)


if __name__ == "__main__":
    unittest.main()
