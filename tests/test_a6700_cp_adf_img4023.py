"""Source-level checks for the E9322 row 0x90030001 pid 0x4023 (cp-adf-img4023).

Same pattern as tests/test_a6700_cp_adf_img4022.py: the machine source is read
(no QEMU process, firmware or camera input), the matcher is transcribed field
for field, and the guest-side contract is the read-only appFw.so decode of
E9322 section 2:

  * the id 0x4023 is the AF-mode set (set_af_mode_i, body builder FUN_035d8600),
    built by the sender FUN_03600608 (one caller FUN_035995c4) and sent by
    FUN_035f2360(0x90030001, buf, 0xc, 0, 0, 0) with a NULL reply buffer;
  * the observed row is len 12, src 0x80020002, header 05 00 23 40 with
    w1 0x8000000d and w2 0x00000003;
  * the row is ack-only behind cp-adf-img4023 (requires cp-adf-status-reply=on
    and cp-img-set-ack=on at stage 3); with the property off the row keeps the
    byte-identical queue refusal.

No QEMU process, firmware or camera input is involved.
"""
from __future__ import annotations

import unittest
from pathlib import Path

MACHINE = Path(__file__).resolve().parents[1] / "emulators/qemu-a6700/hw/arm/sony-a6700.c"

QID = 0x90030001
SRC_QID = 0x80020002
LEN = 12
PID = 0x4023
W1 = 0x8000000D
W2 = 0x00000003
BOUND = 8

# Observed head word and body (E9316/E9317 control, head 41).
LIVE_BODY = bytes([0x05, 0x00, 0x23, 0x40, 0x0D, 0x00, 0x00, 0x80,
                   0x03, 0x00, 0x00, 0x00])


def _is_request(raw: bytes, length: int, dst: int = QID,
                src: int = SRC_QID) -> bool:
    """The a6700_cp_img4023_is_request() predicate, field for field."""
    if dst != QID or length != LEN or len(raw) < LEN or src != SRC_QID:
        return False
    if raw[0] != 0x05 or raw[1] != 0x00 or raw[2] != 0x23 or raw[3] != 0x40:
        return False
    return (int.from_bytes(raw[4:8], "little") == W1 and
            int.from_bytes(raw[8:12], "little") == W2)


class Img4023MatcherTests(unittest.TestCase):
    def _raw(self, body: bytes = LIVE_BODY, fill: int = 0xA5) -> bytes:
        return body + bytes([fill]) * max(0, LEN - len(body))

    def test_live_body_matches(self) -> None:
        self.assertTrue(_is_request(self._raw(), LEN))

    def test_length_is_exact(self) -> None:
        self.assertFalse(_is_request(self._raw(), 32))
        self.assertFalse(_is_request(self._raw(), 16))
        self.assertFalse(_is_request(self._raw(), 8))

    def test_short_raw_is_refused(self) -> None:
        self.assertFalse(_is_request(LIVE_BODY[:8], LEN))

    def test_wrong_dst_or_src_is_refused(self) -> None:
        self.assertFalse(_is_request(self._raw(), LEN, dst=0x90040193))
        self.assertFalse(_is_request(self._raw(), LEN, src=0x80020001))

    def test_wrong_pid_is_refused(self) -> None:
        for pid in (0x4022, 0x4037, 0x401C):
            body = bytearray(LIVE_BODY)
            body[2:4] = pid.to_bytes(2, "little")
            self.assertFalse(_is_request(self._raw(bytes(body)), LEN))

    def test_wrong_type_is_refused(self) -> None:
        body = bytearray(LIVE_BODY)
        body[0] = 0x04
        self.assertFalse(_is_request(self._raw(bytes(body)), LEN))

    def test_wrong_body_words_are_refused(self) -> None:
        body = bytearray(LIVE_BODY)
        body[4] = 0x0C
        self.assertFalse(_is_request(self._raw(bytes(body)), LEN))
        body = bytearray(LIVE_BODY)
        body[8:12] = (0x00000002).to_bytes(4, "little")
        self.assertFalse(_is_request(self._raw(bytes(body)), LEN))

    def test_bound_is_eight(self) -> None:
        self.assertEqual(BOUND, 8)


class Img4023SourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = MACHINE.read_text(encoding="utf-8")

    def _block(self, start: str, end: str) -> str:
        i = self.src.index(start)
        return self.src[i:self.src.index(end, i)]

    def test_constants_and_matcher_present(self) -> None:
        for text in ("#define A6700_CP_IMG4023_PID         0x4023U",
                     "#define A6700_CP_IMG4023_LEN         12U",
                     "#define A6700_CP_IMG4023_W1          0x8000000dU",
                     "#define A6700_CP_IMG4023_W2          0x00000003U",
                     "#define A6700_CP_IMG4023_BOUND       8U",
                     "static bool a6700_cp_img4023_is_request(const A6700CpReq *r)"):
            self.assertIn(text, self.src)
        matcher = self._block("static bool a6700_cp_img4023_is_request(",
                              "\n}\n")
        self.assertIn("r->dst == A6700_CP_IMG_SET_QID", matcher)
        self.assertIn("r->len == A6700_CP_IMG4023_LEN", matcher)
        self.assertIn("r->rawlen >= A6700_CP_IMG4023_LEN", matcher)
        self.assertIn("r->src == A6700_CP_IMG_SET_SRC", matcher)
        self.assertIn("r->raw[2] == 0x23U && r->raw[3] == 0x40U", matcher)
        self.assertIn("r->w[1] == A6700_CP_IMG4023_W1", matcher)
        self.assertIn("r->w[2] == A6700_CP_IMG4023_W2", matcher)

    def test_sender_decode_is_recorded(self) -> None:
        # the E9322 Ghidra basis: sender, body builder, trace and send
        for text in ("FUN_03600608", "FUN_035d8600", "FUN_035f2360",
                     "NULL reply buffer", "E9322"):
            self.assertIn(text, self.src)

    def test_action_is_ack_only(self) -> None:
        self.assertIn("A6700_CP_ACT_IMG_4023,", self.src)
        need = self._block("need_msg = act == A6700_CP_ACT_CMD4",
                           "CAPID_0102;")
        self.assertNotIn("A6700_CP_ACT_IMG_4023", need)
        self.assertIn("if (act == A6700_CP_ACT_IMG_4023) {\n"
                      "            s->img4023_acks++;", self.src)

    def test_dispatch_is_opt_in_and_fail_closed(self) -> None:
        case = self._block("case A6700_CP_IMG_SET_QID:",
                           "case A6700_CP_SVC909C_QID:")
        self.assertIn("if (s->adf_img4023 &&\n"
                      "                    (r->w[0] >> 16) == A6700_CP_IMG4023_PID) {",
                      case)
        block = case[case.index("s->adf_img4023 &&"):]
        self.assertLess(block.index("if (!a6700_cp_img4023_is_request(r))"),
                        block.index("return A6700_CP_ACT_IMG_4023;"))
        self.assertIn("if (!s->adf_status_reply) {", block)
        self.assertIn("if (s->img4023_acks >= A6700_CP_IMG4023_BOUND) {", block)
        # the 0x4023 branch runs after the 0x4022 branch and before the
        # queue classifier, which keeps the generic refusal
        self.assertLess(case.index("s->adf_img4022 &&"),
                        case.index("s->adf_img4023 &&"))
        self.assertLess(case.index("s->adf_img4023 &&"),
                        case.index("a6700_cp_img_queue_classify(s, r)"))

    def test_property_is_registered_default_off(self) -> None:
        self.assertIn("bool cp_adf_img4023;", self.src)
        self.assertIn("bool adf_img4023;", self.src)
        self.assertIn("unsigned img4023_acks;", self.src)
        self.assertIn("cp->adf_img4023 = ms->cp_adf_img4023;", self.src)
        self.assertRegex(
            self.src,
            r'object_class_property_add_bool\(oc, "cp-adf-img4023",\s*'
            r"sony_a6700_get_cp_adf_img4023,\s*"
            r"sony_a6700_set_cp_adf_img4023\);")
        self.assertIn('object_class_property_set_description(oc, "cp-adf-img4023"',
                      self.src)

    def test_gates_are_enforced(self) -> None:
        self.assertIn("cp-adf-img4023 requires cp-adf-status-reply=on and",
                      self.src)
        self.assertIn("if (ms->cp_adf_img4023 &&\n"
                      "        (!ms->cp_adf_status_reply || !ms->cp_img_set_ack)) {",
                      self.src)
        self.assertIn("if (cp->adf_img4023 && cp->stage < 3) {", self.src)


if __name__ == "__main__":
    unittest.main()
