"""E9327: opt-in row for the cp-adf-img4084 gate (0x90030001 pid 0x4084, len 12).

The row is the head-49 row of the E9326 flag-on run (r24-on, model.log):
    dst=0x90030001 len=12 src=0x80020002
    body 05 00 84 40 15 00 00 80 00 00 00 00
Sender FUN_036015a4 (send-only, NULL reply); in[0] = 0x80000015, w2 = 0x00
(AE-lock mode 0, mapped by FUN_035e0e3c).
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
W1 = 0x80000015
W2 = 0x00000000

LIVE = bytes.fromhex("05 00 84 40 15 00 00 80 00 00 00 00")


W1B = 0x80000016  # E9327 head-50 row (pair B), same sender and w2
W1C = 0x80000018  # E9328 head-52 row (pair C), same sender and w2
W1D = 0x80000019  # E9328 head-53 row (pair D), same sender and w2


def _is_request(raw: bytes, length: int, dst: int = QID, src: int = SRC) -> bool:
    if dst != QID or length != LEN or len(raw) < LEN or src != SRC:
        return False
    if raw[0] != 0x05 or raw[1] != 0x00 or raw[2] != 0x84 or raw[3] != 0x40:
        return False
    w1 = int.from_bytes(raw[4:8], "little")
    w2 = int.from_bytes(raw[8:12], "little")
    return w1 in (W1, W1B, W1C, W1D) and w2 == W2


class Img4084Row(unittest.TestCase):
    def test_live_row_matches(self) -> None:
        self.assertTrue(_is_request(LIVE, LEN))

    def test_pair_b_head_50_row_matches(self) -> None:
        raw = bytes.fromhex("05 00 84 40 16 00 00 80 00 00 00 00")
        self.assertTrue(_is_request(raw, LEN))

    def test_pair_c_head_52_row_matches(self) -> None:
        raw = bytes.fromhex("05 00 84 40 18 00 00 80 00 00 00 00")
        self.assertTrue(_is_request(raw, LEN))

    def test_pair_d_head_53_row_matches(self) -> None:
        raw = bytes.fromhex("05 00 84 40 19 00 00 80 00 00 00 00")
        self.assertTrue(_is_request(raw, LEN))

    def test_neighbouring_w1_never_matches(self) -> None:
        for w1 in (0x80000013, 0x80000014, 0x80000017, 0x8000001A, 0x80000005, 0):
            raw = bytes([5, 0, 0x84, 0x40]) + w1.to_bytes(4, "little") \
                + W2.to_bytes(4, "little")
            self.assertFalse(_is_request(raw, LEN), hex(w1))

    def test_nonzero_w2_never_matches(self) -> None:
        for w2 in (1, 2, 0x0D):
            raw = LIVE[:8] + w2.to_bytes(4, "little")
            self.assertFalse(_is_request(raw, LEN), hex(w2))

    def test_wrong_length_dst_src_never_matches(self) -> None:
        self.assertFalse(_is_request(LIVE, 16))
        self.assertFalse(_is_request(LIVE, 0xC - 4))
        self.assertFalse(_is_request(LIVE, LEN, dst=0x90040193))
        self.assertFalse(_is_request(LIVE, LEN, src=0x80020003))

    def test_other_pid_never_matches(self) -> None:
        for pid in (0x4023, 0x4037, 0x40AF, 0x4085):
            raw = bytes([5, 0, pid & 0xFF, pid >> 8]) + LIVE[4:]
            self.assertFalse(_is_request(raw, LEN), hex(pid))


class Img4084RowSource(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = MACHINE_C.read_text(encoding="utf-8")

    def _has(self, needle: str) -> None:
        # Short message on failure: never print the whole source file.
        self.assertTrue(needle in self.src, "missing: " + needle[:80])

    def test_matcher_constants_pinned(self) -> None:
        self._has("#define A6700_CP_IMG4084_W1          0x80000015U")
        self._has("#define A6700_CP_IMG4084_W1B         0x80000016U")
        self._has("#define A6700_CP_IMG4084_W2          0x00000000U")
        self._has("#define A6700_CP_IMG4084_BOUND       8U")

    def test_act_is_ack_only(self) -> None:
        self._has("A6700_CP_ACT_IMG_4084,      /* consume + ack only")
        self._has("return A6700_CP_ACT_IMG_4084;")

    def test_property_is_default_off_and_gated(self) -> None:
        self._has("bool cp_adf_img4084;")
        self._has('object_class_property_add_bool(oc, "cp-adf-img4084",')
        self._has('"cp-adf-img4084 requires cp-adf-status-reply=on and "')

    def test_queue_refusal_text_unchanged(self) -> None:
        self._has('r->why = "0x90030001: not one of the four decoded "')
        self._has('"TYPE_PARAM_SET rows (IMG-0..IMG-3)";')


if __name__ == "__main__":
    unittest.main()
