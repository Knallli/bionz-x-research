"""E9324: third exact row for the cp-adf-svc9004-4037 opt-in (0x90040193 pid 0x4037).

The row is the head-47 row of the E9323 flag-on run r23b-on:
    dst=0x90040193 len=16 src=0x80020002
    body 05 00 37 40 13 00 00 80 0d 00 00 00 ff ff ff ff
decoded as in = {0x80000013, 3, 0xffffffff}; the sender FUN_035f6864 maps
in[1]=3 to the selector byte 0x0d (jump-table case 3). Source-level checks only:
no QEMU process, firmware or camera input.
"""

from __future__ import annotations

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
MACHINE_C = ROOT / "emulators" / "qemu-a6700" / "hw" / "arm" / "sony-a6700.c"

PID = 0x4037
QID = 0x90040193
SRC_QID = 0x80020002
LEN = 16
W3 = 0xFFFFFFFF
PAIR_A = (0x8000000A, 0x12)   # E9314/E9310 row (in[1]=2)
PAIR_B = (0x8000000F, 0x04)   # E9322 head-43 row (in[1]=5)
PAIR_C = (0x80000013, 0x0D)   # E9323 head-47 row (in[1]=3)

SELECTOR_TABLE = {0: 0x02, 1: 0x15, 2: 0x12, 3: 0x0D, 4: 0x14, 5: 0x04,
                  6: 0x16, 7: 0x13, 8: 0x0E, 9: 0x11, 10: 0x03}


def _sender_body(in0: int, in1: int, in2: int) -> bytes:
    """Encode the body FUN_035f6864 writes (selector from the jump table)."""
    sel = SELECTOR_TABLE[in1]
    return (0x40370005).to_bytes(4, "little") + in0.to_bytes(4, "little") \
        + bytes([sel, 0, 0, 0]) + in2.to_bytes(4, "little")


LIVE_C = bytes.fromhex("05 00 37 40 13 00 00 80 0d 00 00 00 ff ff ff ff")


def _is_request(raw: bytes, length: int, dst: int = QID,
                src: int = SRC_QID) -> bool:
    """The a6700_cp_svc9004_4037_is_request() predicate, field for field."""
    if dst != QID or length != LEN or len(raw) < LEN or src != SRC_QID:
        return False
    if raw[0] != 0x05 or raw[1] != 0x00 or raw[2] != 0x37 or raw[3] != 0x40:
        return False
    w1 = int.from_bytes(raw[4:8], "little")
    w2 = int.from_bytes(raw[8:12], "little")
    w3 = int.from_bytes(raw[12:16], "little")
    return ((w1, w2) in (PAIR_A, PAIR_B, PAIR_C)) and w3 == W3


class Pair_C_Encoding(unittest.TestCase):
    def test_live_row_is_the_sender_encoding_of_the_observed_input(self) -> None:
        self.assertEqual(_sender_body(0x80000013, 3, 0xFFFFFFFF), LIVE_C)

    def test_selector_three_is_0x0d(self) -> None:
        self.assertEqual(SELECTOR_TABLE[3], 0x0D)
        self.assertEqual(_sender_body(0x80000013, 3, 0xFFFFFFFF)[0x08], 0x0D)


class Pair_C_Matcher(unittest.TestCase):
    def test_live_row_matches(self) -> None:
        self.assertTrue(_is_request(LIVE_C, LEN))

    def test_pairs_a_and_b_still_match(self) -> None:
        self.assertTrue(_is_request(_sender_body(0x8000000A, 2, 0xFFFFFFFF), LEN))
        self.assertTrue(_is_request(_sender_body(0x8000000F, 5, 0xFFFFFFFF), LEN))

    def test_mixed_pairs_never_match(self) -> None:
        # w1 of one pair with the selector word of another, all combinations
        words = [PAIR_A, PAIR_B, PAIR_C]
        for w1, _ in words:
            for _, w2 in words:
                if (w1, w2) in words:
                    continue
                raw = bytes([5, 0, 0x37, 0x40]) + w1.to_bytes(4, "little") \
                    + w2.to_bytes(4, "little") + W3.to_bytes(4, "little")
                self.assertFalse(_is_request(raw, LEN), (hex(w1), hex(w2)))

    def test_neighbouring_config_words_never_match(self) -> None:
        # the head-46/48 neighbours of w1 and a few near-miss selectors
        for w1, w2 in ((0x80000012, 0x0D), (0x80000014, 0x0D),
                       (0x80000013, 0x0C), (0x80000013, 0x0E),
                       (0x80000013, 0x12), (0x80000013, 0x04)):
            raw = bytes([5, 0, 0x37, 0x40]) + w1.to_bytes(4, "little") \
                + w2.to_bytes(4, "little") + W3.to_bytes(4, "little")
            self.assertFalse(_is_request(raw, LEN), (hex(w1), hex(w2)))

    def test_wrong_length_dst_src_never_match(self) -> None:
        self.assertFalse(_is_request(LIVE_C, 12))
        self.assertFalse(_is_request(LIVE_C, LEN, dst=0x90030001))
        self.assertFalse(_is_request(LIVE_C, LEN, src=0x80020003))

    def test_wrong_w3_never_matches(self) -> None:
        raw = LIVE_C[:12] + (0).to_bytes(4, "little")
        self.assertFalse(_is_request(raw, LEN))

    def test_wrong_pid_never_matches(self) -> None:
        raw = bytes([5, 0, 0x3D, 0x40]) + LIVE_C[4:]
        self.assertFalse(_is_request(raw, LEN))


class Pair_C_Source(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = MACHINE_C.read_text(encoding="utf-8")

    def test_pair_c_constants_are_defined(self) -> None:
        self.assertIn("#define A6700_CP_SVC9004_4037_W1C    0x80000013U", self.src)
        self.assertIn("#define A6700_CP_SVC9004_4037_W2C    0x0000000dU", self.src)

    def test_matcher_accepts_exactly_the_three_pairs(self) -> None:
        self.assertIn("(pair_a || pair_b || pair_c) &&", self.src)
        self.assertIn("r->w[3] == A6700_CP_SVC9004_4037_W3;", self.src)

    def test_act_is_still_ack_only_and_bounded(self) -> None:
        # the act is unchanged: no reply builder, no need_msg entry
        self.assertIn("A6700_CP_ACT_SVC9004_4037,  /* consume + ack only", self.src)
        self.assertIn("A6700_CP_SVC9004_4037_BOUND", self.src)

    def test_no_silent_success_reply_for_pair_c(self) -> None:
        # the ack branch publishes nothing (existing contract, must not change)
        self.assertIn("send-only PID set consumed, nothing ", self.src)


if __name__ == "__main__":
    unittest.main()
