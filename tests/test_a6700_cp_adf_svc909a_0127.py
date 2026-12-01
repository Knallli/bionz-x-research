"""E9338: opt-in row for cp-adf-svc909a-0127 (0x909A015A cmd 0x0127, len 12).

The row is the head-56 row of the E9336 flag-on run (r30-on, model.log line 806):
    dst=0x909A015A len=12 src=0x81CF6195
    body 00 25 27 01 0c 00 01 00 16 01 2a 80
Sender FUN_035b45cc (read-only Ghidra, a6700-appfw-full): header {0x2500, 0x0127,
0x000c, 0x0001}, w2 0x802a0116; FUN_035ac8e8 sends it with no pending entry and no
wait (send-only), and the caller stores 0 and ignores it.
Source-level checks only: no QEMU process, firmware or camera input.
"""

from __future__ import annotations

import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
MACHINE_C = ROOT / "emulators" / "qemu-a6700" / "hw" / "arm" / "sony-a6700.c"

QID = 0x909A015A
LEN = 12
W0 = 0x01272500
W1 = 0x0001000C
W2 = 0x802A0116
LIVE_SRC = 0x81CF6195
LIVE = bytes.fromhex("00 25 27 01 0c 00 01 00 16 01 2a 80")


def _is_request(raw: bytes, length: int, dst: int = QID, src: int = LIVE_SRC) -> bool:
    if dst != QID or length != LEN or len(raw) < LEN:
        return False
    if src == 0 or (src >> 16) != 0x81CF:
        return False
    return (int.from_bytes(raw[0:4], "little") == W0
            and int.from_bytes(raw[4:8], "little") == W1
            and int.from_bytes(raw[8:12], "little") == W2)


class Svc909a0127Row(unittest.TestCase):
    def test_live_row_matches(self) -> None:
        self.assertTrue(_is_request(LIVE, LEN))

    def test_other_cmds_never_match(self) -> None:
        for cmd in (0x0102, 0x0109, 0x0123, 0x0124, 0x0203, 0x0225):
            raw = bytes.fromhex("00 25") + cmd.to_bytes(2, "little") + LIVE[4:]
            self.assertFalse(_is_request(raw, LEN), hex(cmd))

    def test_neighbouring_tail_words_never_match(self) -> None:
        for w2 in (0x802A0115, 0x802A0117, 0x00000000, 0x802A0000):
            raw = LIVE[:8] + w2.to_bytes(4, "little")
            self.assertFalse(_is_request(raw, LEN), hex(w2))

    def test_non_dynamic_or_zero_src_never_matches(self) -> None:
        for src in (0, 0x80020002, 0x91CA0816, 0x81D06195):
            self.assertFalse(_is_request(LIVE, LEN, src=src), hex(src))

    def test_wrong_length_or_short_body_never_matches(self) -> None:
        self.assertFalse(_is_request(LIVE, 10))
        self.assertFalse(_is_request(LIVE[:8], LEN))

    def test_wrong_destination_never_matches(self) -> None:
        self.assertFalse(_is_request(LIVE, LEN, dst=0x92840747))


class Svc909a0127Source(unittest.TestCase):
    def setUp(self) -> None:
        self.text = MACHINE_C.read_text(encoding="utf-8")

    def test_property_is_registered_default_off(self) -> None:
        self.assertIn("bool cp_adf_svc909a_0127;", self.text)
        self.assertIn('"cp-adf-svc909a-0127"', self.text)
        self.assertIn("default: off", self.text)

    def test_cp_flag_is_plumbed_from_machine(self) -> None:
        self.assertIn("cp->adf_svc909a_0127 = ms->cp_adf_svc909a_0127;", self.text)
        self.assertIn("bool adf_svc909a_0127;", self.text)

    def test_requires_status_reply_gate(self) -> None:
        self.assertIn("ms->cp_adf_svc909a_0127 && !ms->cp_adf_status_reply", self.text)

    def test_action_is_ack_only_and_not_in_need_msg(self) -> None:
        self.assertIn("A6700_CP_ACT_SVC909A_0127,", self.text)
        start = self.text.index("need_msg = act == A6700_CP_ACT_CMD4")
        end = self.text.index(";", self.text.index("A6700_CP_ACT_CAPID_0102", start))
        self.assertNotIn("A6700_CP_ACT_SVC909A_0127", self.text[start:end])

    def test_bound_is_eight(self) -> None:
        self.assertIn("#define A6700_CP_SVC909A_0127_BOUND  8U", self.text)

    def test_classify_runs_before_cp_seq_shape(self) -> None:
        case = self.text.index("E9338: cp-adf-svc909a-0127=on")
        shape = self.text.index("a6700_cp_seq_shape(s, r)", 0)
        self.assertLess(case, shape)


if __name__ == "__main__":
    unittest.main()
