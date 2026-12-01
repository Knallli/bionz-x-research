"""Source-level checks for the E9310 0x90030001 imaging PID queue (five rows).

Same pattern as tests/test_a6700_cp_adf_img401c.py: the machine source is read
(no QEMU process, firmware or camera input), the matcher is transcribed field
for field, and the guest-side contract is transcribed from the appFw.so decode:

  * the five pids are named by the appFw id table: 0x404e PID_SET_TRACKING_OFF,
    0x4043 PID_SET_P_SHIFT_RESET, 0x4070 PID_SET_BRAKET_STATE_CLEAR, 0x4028
    PID_SET_IRIS_DRIVE and 0x409c PID_SET_RESET_EZOOM_MAG;
  * each row has exactly one encoder (FUN_035ffae4, FUN_035fe3a0,
    FUN_035fe334, FUN_035f5f78, FUN_035ffb4c), and each calls
    execute_infra_cmd_i FUN_035f2360(0x90030001, body, len, 0, 0, 0) with a
    NULL reply buffer and reply length 0, then writes 0 to its output word:
    no future, no pid key, no wait, no compare;
  * the live bodies are the E9307 run-img401c-on/model.log:611-640 rows at
    idx 31..35;
  * the CP never receives on 0x90030001 and never publishes a completion for
    any of these pids (E9270 section 6.1 census), so every row is ack-only: no
    completion is invented;
  * one opt-in per row (cp-adf-img404e, cp-adf-img4043, cp-adf-img4070,
    cp-adf-img4028, cp-adf-img409c), each requiring cp-adf-status-reply=on and
    cp-img-set-ack=on at stage 3; with every flag off the row keeps the
    byte-identical E9274/E9305 refusal.

No QEMU process, firmware or camera input is involved.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from tests.test_a6700_cp_seq_reply import _body

MACHINE = Path(__file__).resolve().parents[1] / "emulators/qemu-a6700/hw/arm/sony-a6700.c"

QID = 0x90030001
SRC_QID = 0x80020002
TYPE_PARAM_SET = 0x0005
BOUND = 8

# name, flag, pid, len, w1, w2 (len >= 12), w3 (len >= 16), live body
ROWS = (
    {
        "name": "PID_SET_TRACKING_OFF", "flag": "cp-adf-img404e",
        "pid": 0x404E, "len": 8, "w1": 0x80000004, "w2": None, "w3": None,
        "live": bytes.fromhex("05004e4004000080"),
        "encoder": "FUN_035ffae4",
    },
    {
        "name": "PID_SET_P_SHIFT_RESET", "flag": "cp-adf-img4043",
        "pid": 0x4043, "len": 8, "w1": 0x80000005, "w2": None, "w3": None,
        "live": bytes.fromhex("0500434005000080"),
        "encoder": "FUN_035fe3a0",
    },
    {
        "name": "PID_SET_BRAKET_STATE_CLEAR", "flag": "cp-adf-img4070",
        "pid": 0x4070, "len": 12, "w1": 0x80000006, "w2": 0x00000000,
        "w3": None,
        "live": bytes.fromhex("050070400600008000000000"),
        "encoder": "FUN_035fe334",
    },
    {
        "name": "PID_SET_IRIS_DRIVE", "flag": "cp-adf-img4028",
        "pid": 0x4028, "len": 16, "w1": 0x80000007, "w2": 0x00000000,
        "w3": 0x00000000, "w1_alt": 0x8000001B,
        "live": bytes.fromhex("05002840070000800000000000000000"),
        "live_alt": bytes.fromhex("050028401b0000800000000000000000"),
        "encoder": "FUN_035f5f78",
    },
    {
        "name": "PID_SET_RESET_EZOOM_MAG", "flag": "cp-adf-img409c",
        "pid": 0x409C, "len": 8, "w1": 0x80000008, "w2": None, "w3": None,
        "live": bytes.fromhex("05009c4008000080"),
        "encoder": "FUN_035ffb4c",
    },
)


def _is_request(raw: bytes, length: int, row: int, dst: int = QID,
                src: int = SRC_QID) -> bool:
    """The a6700_cp_img_queue_is_request() predicate, field for field."""
    q = ROWS[row]
    if dst != QID or length != q["len"] or len(raw) < q["len"]:
        return False
    if src != SRC_QID:
        return False
    if raw[0] != 0x05 or raw[1] != 0x00:
        return False
    if int.from_bytes(raw[2:4], "little") != q["pid"]:
        return False
    words = [int.from_bytes(raw[4 + 4 * i:8 + 4 * i], "little")
             for i in range(3)]
    if words[0] not in (q["w1"], q.get("w1_alt")):
        return False
    if q["len"] >= 12 and words[1] != q["w2"]:
        return False
    if q["len"] >= 16 and words[2] != q["w3"]:
        return False
    return True


def _enc_words(pid: int, in0: int, length: int) -> bytes:
    """The shared shape of FUN_035ffae4 / 035fe3a0 / 035fe334 / 035ffb4c."""
    body = bytearray(length)
    body[0x00] = TYPE_PARAM_SET
    body[0x02:0x04] = pid.to_bytes(2, "little")
    body[0x04:0x08] = in0.to_bytes(4, "little")
    return bytes(body)


def _enc_iris(in0: int, in1: int, in2: int) -> bytes:
    """FUN_035f5f78, infra_wrapper_imaging::detail::set_iris_drive.

    +0x00 u8 5, +0x02 u16 0x4028, +0x04 u32 in[0], +0x08 u8 in[1] & 0xff.
    in[2] == 0 rewrites +0x08 = 0, +0x09 = 2 and +0x0c = u16 in[1]; in[2] == 1
    leaves the stored bytes; in[2] > 1 asserts (prints, usleep) and sends the
    in[2] == 1 layout.
    """
    body = bytearray(16)
    body[0x00] = TYPE_PARAM_SET
    body[0x02:0x04] = (0x4028).to_bytes(2, "little")
    body[0x04:0x08] = in0.to_bytes(4, "little")
    if in2 == 0:
        body[0x09] = 0x02
        body[0x0C:0x0E] = (in1 & 0xFFFF).to_bytes(2, "little")
    else:
        body[0x08] = in1 & 0xFF
    return bytes(body)


class ImgQueueMatcherTests(unittest.TestCase):
    def test_every_live_body_matches_its_row(self) -> None:
        for index, row in enumerate(ROWS):
            self.assertTrue(_is_request(row["live"], row["len"], index),
                            row["name"])

    def test_live_bodies_are_the_receipt_hex(self) -> None:
        self.assertEqual(ROWS[0]["live"].hex(), "05004e4004000080")
        self.assertEqual(ROWS[1]["live"].hex(), "0500434005000080")
        self.assertEqual(ROWS[2]["live"].hex(), "050070400600008000000000")
        self.assertEqual(ROWS[3]["live"].hex(),
                         "05002840070000800000000000000000")
        self.assertEqual(ROWS[4]["live"].hex(), "05009c4008000080")

    def test_live_bodies_are_the_encoder_output_of_the_observed_input(
            self) -> None:
        self.assertEqual(_enc_words(0x404E, 0x80000004, 8), ROWS[0]["live"])
        self.assertEqual(_enc_words(0x4043, 0x80000005, 8), ROWS[1]["live"])
        self.assertEqual(_enc_words(0x4070, 0x80000006, 12), ROWS[2]["live"])
        self.assertEqual(_enc_iris(0x80000007, 0, 1), ROWS[3]["live"])
        self.assertEqual(_enc_words(0x409C, 0x80000008, 8), ROWS[4]["live"])

    def test_iris_encoder_branches(self) -> None:
        # in[2] == 0 carries the +0x09 = 2 marker and u16 in[1] at +0x0c.
        body = _enc_iris(0x80000007, 0x1234, 0)
        self.assertEqual(body[0x09], 0x02)
        self.assertEqual(body[0x08], 0x00)
        self.assertEqual(body[0x0C:0x0E], b"\x34\x12")
        self.assertFalse(_is_request(body, 16, 3))
        # in[2] == 1 keeps in[1] at +0x08 and zero tail.
        body = _enc_iris(0x80000007, 0x12, 1)
        self.assertEqual(body[0x08], 0x12)
        self.assertEqual(body[0x09:0x10], b"\x00" * 7)
        self.assertFalse(_is_request(body, 16, 3))
        # in[2] > 1 sends the in[2] == 1 layout.
        self.assertEqual(_enc_iris(0x80000007, 0, 2), _enc_iris(0x80000007, 0, 1))

    def test_iris_pair_b_w1_0x8000001b_is_exact_and_nothing_else(self) -> None:
        # E9334: the head-55 row of r29-on is the same encoder output with
        # in[0] = 0x8000001b; only that word is added to the matcher.
        self.assertEqual(_enc_iris(0x8000001B, 0, 1), ROWS[3]["live_alt"])
        self.assertTrue(_is_request(ROWS[3]["live_alt"], 16, 3))
        for w1 in (0x8000001A, 0x8000001C, 0x80000008, 0x80000000):
            self.assertFalse(_is_request(_enc_iris(w1, 0, 1), 16, 3), hex(w1))
        self.assertFalse(_is_request(_enc_iris(0x8000001B, 0x12, 1), 16, 3))
        self.assertFalse(_is_request(_enc_iris(0x8000001B, 0, 0), 16, 3))

    def test_header_and_pid_are_pinned(self) -> None:
        for index, row in enumerate(ROWS):
            for position, value in ((0, 0x04), (1, 0x01)):
                body = bytearray(row["live"])
                body[position] = value
                self.assertFalse(_is_request(bytes(body), row["len"], index),
                                 (row["name"], position, value))

    def test_no_row_matches_another_pid(self) -> None:
        for index, row in enumerate(ROWS):
            for other in ROWS:
                if other is row:
                    continue
                body = bytearray(row["live"])
                body[2:4] = other["pid"].to_bytes(2, "little")
                self.assertFalse(_is_request(bytes(body), row["len"], index),
                                 (row["name"], other["name"]))

    def test_body_words_are_exact(self) -> None:
        for index, row in enumerate(ROWS):
            for offset in range(4, row["len"]):
                body = bytearray(row["live"])
                body[offset] ^= 0x01
                self.assertFalse(_is_request(bytes(body), row["len"], index),
                                 (row["name"], offset))

    def test_wrong_length_never_matches(self) -> None:
        for index, row in enumerate(ROWS):
            for length in (8, 12, 16):
                if length != row["len"]:
                    self.assertFalse(_is_request(row["live"], length, index),
                                     (row["name"], length))
            self.assertFalse(
                _is_request(row["live"][:row["len"] - 1], row["len"], index),
                row["name"])

    def test_wrong_destination_or_source_never_matches(self) -> None:
        for index, row in enumerate(ROWS):
            self.assertFalse(_is_request(row["live"], row["len"], index,
                                         dst=0x90040193))
            for src in (0, 0x90030001, 0x80020003, 0x81CF61D0):
                self.assertFalse(_is_request(row["live"], row["len"], index,
                                             src=src), (row["name"], hex(src)))

    def test_unobserved_inputs_do_not_match(self) -> None:
        for in0 in (0x80000000, 0x80000009, 0x00000004):
            for index, row in enumerate(ROWS):
                if row["pid"] == 0x4028:
                    body = _enc_iris(in0, 0, 1)
                else:
                    body = _enc_words(row["pid"], in0, row["len"])
                self.assertFalse(_is_request(body, row["len"], index),
                                 (row["name"], hex(in0)))


class ImgQueueNoCompletionTests(unittest.TestCase):
    """The AP senders never wait, so a completion must not be invented."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.src = MACHINE.read_text(encoding="utf-8")

    def test_no_reply_builder_or_reply_length_exists(self) -> None:
        self.assertNotIn("a6700_cp_img_queue_build_reply", self.src)
        self.assertNotIn("A6700_CP_IMG_QUEUE_REPLY_LEN", self.src)

    def test_act_is_not_in_the_need_msg_list(self) -> None:
        need = self.src[self.src.index("need_msg = act == A6700_CP_ACT_CMD4"):]
        need = need[:need.index(";")]
        self.assertNotIn("A6700_CP_ACT_IMG_QUEUE", need)

    def test_no_publisher_branch_for_the_act(self) -> None:
        self.assertNotIn("act == A6700_CP_ACT_IMG_QUEUE) {\n"
                         "                m->len", self.src)

    def test_ack_suffix_says_ack_only(self) -> None:
        self.assertIn('" (img-queue: send-only PID set, ack only; CP-side "\n'
                      '                     "store not modelled)" :', self.src)

    def test_ack_log_names_the_row_and_the_bound(self) -> None:
        self.assertIn("a6700-cp: img-queue ack (PID 0x%04x %s, ", self.src)
        self.assertIn("nothing published (row acks %u/%u)", self.src)


class ImgQueueSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = MACHINE.read_text(encoding="utf-8")
        cls.classify = _body(cls.src, "static A6700CpAct a6700_cp_classify(")
        cls.helper = _body(cls.src,
                           "static A6700CpAct a6700_cp_img_queue_classify(")
        cls.matcher = _body(cls.src,
                            "static bool a6700_cp_img_queue_is_request(")

    def test_constants_and_act(self) -> None:
        self.assertRegex(self.src, r"#define A6700_CP_IMG_QUEUE_NROWS\s+5U")
        self.assertRegex(self.src, r"#define A6700_CP_IMG_QUEUE_BOUND\s+8U")
        self.assertIn("A6700_CP_ACT_IMG_QUEUE,", self.src)
        self.assertIn("unsigned imgq_row;", self.src)

    def test_table_has_one_row_per_flag_and_holds_the_decoded_bodies(self) -> None:
        start = self.src.index("static const A6700CpImgQueueRow "
                               "a6700_cp_img_queue_rows[] = {")
        table = self.src[start:self.src.index("\n};", start)]
        for row in ROWS:
            self.assertIn(f'.pid = 0x{row["pid"]:04x},', table, row["name"])
            self.assertIn(f'.w1 = 0x{row["w1"]:08X}U', table, row["name"])
            self.assertIn(f'"{row["name"]}"', table)
            self.assertIn(f'.len = {row["len"]}', table)
        self.assertEqual(table.count(".pid = "), 5)
        self.assertEqual(len(ROWS), 5)

    def test_matcher_clauses_are_exact(self) -> None:
        for check in ("r->dst == A6700_CP_IMG_SET_QID",
                      "r->len == q->len",
                      "r->rawlen >= q->len",
                      "r->src == A6700_CP_IMG_SET_SRC",
                      "r->raw[0] == 0x05U", "r->raw[1] == 0x00U",
                      "r->raw[2] == (uint8_t)q->pid",
                      "r->raw[3] == (uint8_t)(q->pid >> 8)",
                      "r->w[1] == q->w1",
                      "r->w[2] == q->w2",
                      "r->w[3] == q->w3"):
            self.assertIn(check, self.matcher, check)
        self.assertNotRegex(self.matcher, r"r->w\[\d\]\s*&")
        self.assertNotIn("a6700_cp_read", self.matcher)

    def test_classifier_runs_before_the_generic_refusal(self) -> None:
        case = self.classify[self.classify.index("case A6700_CP_IMG_SET_QID:"):]
        case = case[:case.index("        default:")]
        self.assertIn("qact = a6700_cp_img_queue_classify(s, r);", case)
        self.assertLess(case.index("qact = a6700_cp_img_queue_classify(s, r);"),
                        case.index('r->why = "0x90030001: not one of the four '
                                   'decoded "'))
        self.assertIn("if (r->why) {", case)
        self.assertIn("return qact;", case)
        # The four-row matcher and the 0x401c branch stay in front.
        self.assertLess(case.index("row = a6700_cp_img_set_row(r);"),
                        case.index("qact = a6700_cp_img_queue_classify"))
        self.assertLess(case.index("s->adf_img401c"),
                        case.index("qact = a6700_cp_img_queue_classify"))
        self.assertEqual(case.count("return A6700_CP_ACT_IMG_SET;"), 1)
        self.assertEqual(case.count("case A6700_CP_IMG_SET_QID:"), 1)

    def test_helper_is_fail_closed_and_per_row_gated(self) -> None:
        self.assertIn("for (qi = 0; qi < A6700_CP_IMG_QUEUE_NROWS; qi++) {",
                      self.helper)
        self.assertIn("if (!s->adf_imgq[qi] || (r->w[0] >> 16) != q->pid) {\n"
                      "            continue;", self.helper)
        self.assertIn("if (!a6700_cp_img_queue_is_request(r, qi)) {", self.helper)
        self.assertIn("if (!s->adf_status_reply) {", self.helper)
        self.assertIn("if (s->imgq_acks[qi] >= A6700_CP_IMG_QUEUE_BOUND) {",
                      self.helper)
        self.assertIn("return A6700_CP_ACT_IMG_QUEUE;", self.helper)
        self.assertIn("r->img_set_tripwire = true;", self.helper)
        # The loop body returns on every enabled row; the only fall-through
        # is the no-match REFUSE that leaves r->why NULL.
        self.assertTrue(self.helper.rstrip().endswith(
            "return A6700_CP_ACT_REFUSE;\n}"))
        self.assertEqual(self.helper.count("r->why = "), 3)

    def test_properties_are_registered_default_off_and_require_both_gates(
            self) -> None:
        for row in ROWS:
            flag = row["flag"]
            field = flag.replace("-", "_")
            self.assertRegex(
                self.src,
                rf'object_class_property_add_bool\(oc, "{flag}",\s*'
                rf"sony_a6700_get_{field},\s*"
                rf"sony_a6700_set_{field}\);")
            start = self.src.index(
                f'object_class_property_set_description(oc, "{flag}"')
            desc = self.src[start:self.src.index('");', start)]
            for token in ("0x90030001", f"0x{row['pid']:04x}",
                          row["name"], "send-ack only",
                          "execute_infra_cmd_i", "NULL", "reply buffer",
                          "cp-adf-status-reply=on", "cp-img-set-ack=on",
                          "default: off"):
                self.assertIn(token, desc, (flag, token))
            self.assertIn(f"bool {field};", self.src)
            self.assertIn(f"cp->adf_imgq[{ROWS.index(row)}] = ms->{field};",
                          self.src)
        self.assertIn("bool adf_imgq[5];", self.src)
        self.assertIn("unsigned imgq_acks[5];", self.src)
        self.assertIn("if ((ms->cp_adf_img404e || ms->cp_adf_img4043 || "
                      "ms->cp_adf_img4070 ||\n"
                      "         ms->cp_adf_img4028 || ms->cp_adf_img409c) &&\n"
                      "        (!ms->cp_adf_status_reply || "
                      "!ms->cp_img_set_ack)) {", self.src)

    def test_row_bodies_are_named_in_the_tripwire_text(self) -> None:
        for row in ROWS:
            why = {
                0x404E: "05 00 4e 40 04 00 00 80",
                0x4043: "05 00 43 40 05 00 00 80",
                0x4070: "05 00 70 40 06 00 00 80 00 00 00 00",
                0x4028: "05 00 28 40 07 00 00 80 00 00 00 00 00 00 00 00",
                0x409C: "05 00 9c 40 08 00 00 80",
            }[row["pid"]]
            self.assertIn(why, self.src, row["name"])

    def test_counters_and_heartbeat(self) -> None:
        self.assertIn("s->imgq_acks[r.imgq_row]++;", self.src)
        self.assertIn("if (s->adf_imgq[0] || s->adf_imgq[1] || "
                      "s->adf_imgq[2] ||\n"
                      "            s->adf_imgq[3] || s->adf_imgq[4]) {", self.src)
        self.assertIn('snprintf(imgq, sizeof(imgq), " img-queue acks '
                      '%u/%u/%u/%u/%u",', self.src)
        self.assertIn("dmatx, imgq);", self.src)

    def test_stage_note(self) -> None:
        self.assertIn("cp-adf-img404e..img409c=on but ", self.src)
        self.assertIn("the 0x90030001 queue acks stay ", self.src)

    def test_seq_reply_table_still_owns_only_its_two_rows(self) -> None:
        start = self.src.index("static const A6700CpSeqRow a6700_cp_seq_rows[")
        table = self.src[start:self.src.index("\n};", start)]
        self.assertNotIn("0x90030001", table)
        for row in ROWS:
            self.assertNotIn(f'0x{row["pid"]:04x}', table)


if __name__ == "__main__":
    unittest.main()
