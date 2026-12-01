"""Source-level checks for the opt-in a6700 ``cp-seq-reply`` property.

The a6700 machine has no C unit-test harness, and QEMU runs are owned by a
later phase, so the property cannot be exercised by booting the model here.
These tests read the machine source instead (the same pattern as
tests/test_a6700_cp_capidtbl_reply.py) and pin the parts a regression would
silently change:

  * the property is registered as a boolean and hard-errors without cp-peer;
  * the default refusal of both destinations (0x92840747, 0x909A015A) stays
    unchanged when the flag is off, and the property is stage 3 only;
  * the two table rows match exactly (header words, length, raw[8..11]) and
    nothing else on the two destinations does;
  * the reply is 12 zero bytes: the builder path stores nothing beyond the
    message buffer memset;
  * the reply reuses the single cp-peer publisher and goes to the request src;
  * the tripwire runs before any ack, and each row is bounded;
  * the scan lines and the heartbeat suffix are flag-gated.

No QEMU process, firmware or camera input is involved.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

MACHINE = Path(__file__).resolve().parents[1] / "emulators/qemu-a6700/hw/arm/sony-a6700.c"


def _source() -> str:
    return MACHINE.read_text(encoding="utf-8")


def _body(text: str, signature: str) -> str:
    """Return the definition of `signature` up to its matching closing brace.

    Comment- and string-aware, so braces inside literals do not end the scan
    early.
    """
    start = text.index(signature)
    i = text.index("{", start)
    depth = 0
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if ch == "/" and nxt == "*":
            i = text.index("*/", i + 2) + 2
            continue
        if ch == "/" and nxt == "/":
            i = text.index("\n", i + 1) + 1
            continue
        if ch in "\"'":
            quote = ch
            i += 1
            while text[i] != quote:
                i += 2 if text[i] == "\\" else 1
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    raise AssertionError(f"unterminated definition: {signature}")


def _case(text: str, label: str, stop: str) -> str:
    start = text.index(label)
    return text[start:text.index(stop, start)]


class CpSeqReplyPropertyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = _source()

    def test_property_is_a_boolean(self) -> None:
        self.assertRegex(
            self.src,
            r"object_class_property_add_bool\(oc, \"cp-seq-reply\",\s*"
            r"sony_a6700_get_cp_seq_reply,\s*"
            r"sony_a6700_set_cp_seq_reply\);",
        )
        getter = _body(self.src, "static bool sony_a6700_get_cp_seq_reply(")
        setter = _body(self.src, "static void sony_a6700_set_cp_seq_reply(")
        self.assertIn("s->cp_seq_reply", getter)
        self.assertIn("s->cp_seq_reply = value", setter)

    def test_default_is_off(self) -> None:
        self.assertIn("bool cp_seq_reply;", self.src)
        instance_init = _body(self.src,
                              "static void sony_a6700_instance_init(Object *obj)")
        self.assertNotIn("cp_seq_reply", instance_init)

    def test_requires_cp_peer_with_a_hard_error(self) -> None:
        init = _body(self.src, "static void sony_a6700_init(MachineState *machine)")
        guard = re.search(
            r"if \(ms->cp_seq_reply && !ms->cp_peer\) \{\s*"
            r"error_report\(\"cp-seq-reply requires cp-peer=on", init)
        self.assertIsNotNone(guard)
        self.assertIn("exit(1);", init[guard.start():guard.start() + 500])
        self.assertLess(guard.start(), init.index("migrate_add_blocker"))

    def test_flag_reaches_the_stub_and_stage_note(self) -> None:
        init = _body(self.src, "static void sony_a6700_init(MachineState *machine)")
        self.assertIn("cp->seq_reply = ms->cp_seq_reply;", init)
        self.assertIn("cp->seq_reply && cp->stage < 3", init)
        note = init[init.index("cp->seq_reply && cp->stage < 3"):]
        note = note[:note.index("\n                }")]
        self.assertIn("SEQ replies stay disabled", note)


class CpSeqReplyClassifyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = _source()
        cls.classify = _body(cls.src, "static A6700CpAct a6700_cp_classify(")
        cls.case = _case(cls.classify, "case A6700_CP_SEQ_HDMI_QID:",
                         "        default:")
        cls.shape = _body(cls.src, "static A6700CpAct a6700_cp_seq_shape(")
        start = cls.src.index("static const A6700CpSeqRow a6700_cp_seq_rows[")
        cls.table = cls.src[start:cls.src.index("\n};", start)]

    def test_one_dispatch_for_both_destinations(self) -> None:
        # Both qids label the same case; it goes through the table once.
        head = self.case[:self.case.index("if (s->seq_reply")]
        self.assertIn("case A6700_CP_SEQ_HDMI_QID:", head)
        self.assertIn("case A6700_CP_ADF_QID:", head)
        self.assertEqual(self.classify.count("a6700_cp_seq_shape(s, r)"), 1)
        self.assertIn("return a6700_cp_seq_shape(s, r);", self.case)

    def test_stage_three_only_and_flag_gated(self) -> None:
        self.assertIn("if (s->seq_reply && s->stage >= 3) {", self.case)

    def test_flag_off_refusal_is_unchanged_for_both_qids(self) -> None:
        gate = self.case.index("if (s->seq_reply && s->stage >= 3) {")
        after = self.case[gate:]
        # 0x909A015A: the generic refusal text.
        hdmi = after[after.index("if (r->dst == A6700_CP_SEQ_HDMI_QID) {"):]
        hdmi = hdmi[:hdmi.index("break;")]
        self.assertIn('r->why = "destination not in the allow-list";', hdmi)
        self.assertNotIn("tripwire", hdmi)
        # 0x92840747: the pre-existing dmm-gated ADF handling stays verbatim.
        self.assertIn("if (!s->dmm_reply) {", after)
        self.assertIn('r->why = "ADF 0x92840747 (voice guidance playback not '
                      'modelled)";', after)
        self.assertIn("r->tripwire = true;", after)
        # The only things before the seq gate are the separate opt-in gates:
        # cp-adf-svc909a (E9303: exact 12-byte 0x0109, dst 0x909A015A only,
        # first in the case), cp-adf-016a-reply (exact 8-byte 0x016a),
        # cp-adf-async (exact 22-byte 0x0118) and cp-adf-status-reply (the
        # exact 0x0159 / 0x013d / 0x014c status rows).  All are flag-gated and
        # match only their own exact shapes, so with cp-seq-reply only (or
        # every property off) the verdicts above are untouched.
        before = self.case[:gate]
        self.assertIn("if (r->dst == A6700_CP_SEQ_HDMI_QID && s->adf_svc909a &&",
                      before)
        self.assertLess(before.index("if (r->dst == A6700_CP_SEQ_HDMI_QID && "
                                     "s->adf_svc909a"),
                        before.index("if (s->adf016a_reply"))
        self.assertIn("if (s->adf016a_reply && s->stage >= 3 &&", before)
        self.assertIn("a6700_cp_adf016a_is_request(r)", before)
        self.assertLess(before.index("if (s->adf016a_reply"),
                        before.index("ADF 0x016a with reply qid 0"))
        self.assertIn("if (s->adf_async && s->stage >= 3 &&", before)
        self.assertIn("a6700_cp_adf_async_is_request(r)", before)
        self.assertIn("if (s->adf_status_reply && s->stage >= 3 &&", before)
        self.assertIn("a6700_cp_adf_status_row(r)", before)
        # E9304: cp-adf-svc9284 (exact 10-byte 0x0161, dst 0x92840747 only)
        # is one more flag-gated return in the prefix, ahead of the 016a gate.
        self.assertIn("if (r->dst == A6700_CP_ADF_QID && s->adf_svc9284 &&",
                      before)
        self.assertLess(before.index("if (r->dst == A6700_CP_ADF_QID && "
                                     "s->adf_svc9284"),
                        before.index("if (s->adf016a_reply"))
        # E9338: cp-adf-svc909a-0127 (exact 12-byte 0x0127, dst 0x909A015A
        # only) is a sixth flag-gated return in the prefix; flag off it is
        # skipped, so the flag-off refusal is unchanged.
        self.assertEqual(before.count("return"), 6)

    def test_table_has_exactly_two_rows(self) -> None:
        self.assertEqual(self.table.count(".name ="), 2)
        self.assertIn("#define A6700_CP_SEQ_NROWS        2U", self.src)
        self.assertIn("a6700_cp_seq_rows[A6700_CP_SEQ_NROWS]", self.src)
        self.assertEqual(len(re.findall(r"\.dst\s*=", self.table)), 2)

    def test_row_r1_adf_set_hdmi_format(self) -> None:
        r1 = self.table[:self.table.index("hdmi_set_premium_photo")]
        self.assertIn('.name = "adf_set_hdmi_format"', r1)
        self.assertIn(".dst = A6700_CP_ADF_QID", r1)
        self.assertIn(".len = 10,", r1)
        self.assertIn(".w0 = 0x032f200dU", r1)
        self.assertIn(".w1 = 0x8001000aU", r1)
        self.assertIn(".raw8_max = 1,", r1)
        self.assertIn(".reply_len = A6700_CP_SEQ_REPLY_LEN", r1)
        self.assertIn("#define A6700_CP_ADF_QID    0x92840747U", self.src)

    def test_row_r2_hdmi_set_premium_photo(self) -> None:
        r2 = self.table[self.table.index("hdmi_set_premium_photo") - 40:]
        self.assertIn('.name = "hdmi_set_premium_photo"', r2)
        self.assertIn(".dst = A6700_CP_SEQ_HDMI_QID", r2)
        self.assertIn(".len = 12,", r2)
        self.assertIn(".w0 = 0x01022500U", r2)
        self.assertIn(".w1 = 0x0001000cU", r2)
        self.assertIn(".raw8_max = 1,", r2)
        self.assertIn(".reply_len = A6700_CP_SEQ_REPLY_LEN", r2)
        self.assertRegex(self.src,
                         r"#define A6700_CP_SEQ_HDMI_QID\s+0x909A015AU")

    def test_no_other_command_word_matches(self) -> None:
        # The only command words in the table are 0x032f (R1) and 0x0102 (R2)
        # inside w0, and the refused classes never appear as table words.
        words = re.findall(r"\.w0 = (0x[0-9a-fA-F]+)U", self.table)
        self.assertEqual(sorted(words), ["0x01022500", "0x032f200d"])
        for refused in ("0x0326", "0x0327", "0x033e", "0x033f", "0x0346",
                        "0x016a", "0x0156", "0x0140", "0x0329", "0x0342",
                        "0x0203", "0x0225", "0x909C015B", "0x912F0335"):
            self.assertNotIn(refused, self.table)
            # The shape function may NAME a class in a log string, but never
            # compares or switches on it.
            self.assertNotRegex(self.shape,
                                rf"(?:[=!]=|case)\s*{re.escape(refused)}")
        self.assertNotIn("switch", self.shape)
        # w0 and w1 are compared for equality, never masked.
        self.assertIn("r->w[0] != row->w0", self.shape)
        self.assertIn("r->w[1] != row->w1", self.shape)
        self.assertNotRegex(self.shape, r"r->w\[[01]\]\s*&")
        self.assertIn("r->dst != row->dst || r->len != row->len", self.shape)

    def test_raw_bytes_are_read_from_the_request_struct(self) -> None:
        # A6700CpReq.raw is 32 bytes, so raw[8..11] need no AP DRAM re-read.
        struct = _body(self.src, "typedef struct A6700CpReq {")
        self.assertIn("uint8_t raw[32];", struct)
        self.assertNotIn("a6700_cp_read", self.shape)
        self.assertIn("r->raw[8] > row->raw8_max", self.shape)
        self.assertIn("r->rawlen < row->len", self.shape)
        # raw[9..len-1] must be zero: raw[9] for R1, raw[9..11] for R2.
        self.assertIn("for (b = 9; b < row->len; b++) {", self.shape)
        self.assertIn("r->raw[b] != 0", self.shape)

    def test_unmatched_requests_are_named_tripwires(self) -> None:
        trip = self.shape[self.shape.rindex("r->seq_tripwire = true;"):]
        self.assertIn("SEQ 0x92840747: not the adf_set_hdmi_format 0x032f row",
                      trip)
        self.assertIn("SEQ 0x909A015A: not the hdmi_set_premium_photo 0x0102 "
                      "row", trip)
        self.assertTrue(trip.rstrip().endswith("return A6700_CP_ACT_REFUSE;\n}"))
        # The only success verdict of the whole shape function.
        self.assertEqual(self.shape.count("return A6700_CP_ACT_SEQ;"), 1)
        for m in re.finditer(r"r->seq_tripwire = true;", self.shape):
            branch = self.shape[m.end():]
            branch = branch[:branch.index("return A6700_CP_ACT_REFUSE;")]
            self.assertNotRegex(branch, r"return A6700_CP_ACT_(?!REFUSE)")

    def test_refused_classes_are_documented(self) -> None:
        comment = self.src[self.src.index("cp-seq-reply=on: table-driven"):
                           self.src.index("#define A6700_CP_SEQ_HDMI_QID")]
        self.assertIn("Deliberately REFUSED", comment)
        for token in ("0x0326/0x0327/0x033e/0x033f/", "0x0346/0x016a/0x0156/0x0140",
                      "0x0203/0x0225", "0x0329 and 0x0342", "0x909C015B",
                      "0x912F0335", "cp-seq-rpc-family-decode.md",
                      "u32[+0x08]", "0x0102 with header {0x2500, 0x0102, 0x000c"):
            self.assertIn(token, comment)

    def test_per_row_bound(self) -> None:
        self.assertRegex(self.src, r"#define A6700_CP_SEQ_BOUND\s+4U")
        self.assertIn("unsigned seq_replies[2];", self.src)
        start = self.shape.index("if (s->seq_replies[i] >= A6700_CP_SEQ_BOUND) {")
        branch = self.shape[start:self.shape.index("return A6700_CP_ACT_SEQ;")]
        self.assertIn("r->seq_tripwire = true;", branch)
        self.assertIn("return A6700_CP_ACT_REFUSE;", branch)
        self.assertIn("bounded at 4", branch)
        # The bound is checked only after the row matched exactly.
        self.assertLess(self.shape.index("r->raw[b] != 0"), start)

    def test_src_zero_is_a_tripwire(self) -> None:
        # A reply to qid 0 would be a fabricated delivery; refuse instead
        # (same rule as the DMM alloc-with-reply-qid-0 tripwire).  The check
        # runs after the row matched and before the bound.
        start = self.shape.index("if (r->src == 0) {")
        branch = self.shape[start:self.shape.index("return A6700_CP_ACT_SEQ;")]
        self.assertIn("r->seq_tripwire = true;", branch)
        self.assertIn("return A6700_CP_ACT_REFUSE;", branch)
        self.assertIn("nowhere to publish", branch)
        self.assertLess(self.shape.index("r->raw[b] != 0"), start)
        self.assertLess(start, self.shape.index(
            "if (s->seq_replies[i] >= A6700_CP_SEQ_BOUND) {"))


class CpSeqReplyBuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = _source()
        cls.page = _body(cls.src, "static bool a6700_cp_peer_page(")
        start = cls.page.index("} else if (act == A6700_CP_ACT_SEQ) {\n"
                               "                m->len")
        cls.branch = cls.page[start:cls.page.index(
            "} else if (act == A6700_CP_ACT_DMM) {", start)]

    def test_reply_is_twelve_bytes(self) -> None:
        self.assertRegex(self.src, r"#define A6700_CP_SEQ_REPLY_LEN\s+12U")
        self.assertIn("m->len = a6700_cp_seq_rows[r.seq_row].reply_len;",
                      self.branch)
        self.assertEqual(
            len(re.findall(r"\.reply_len = A6700_CP_SEQ_REPLY_LEN", self.src)), 2)

    def test_reply_body_is_zero_by_the_memset_alone(self) -> None:
        # No builder and no store into m->data in the SEQ branch: the status
        # word at +0x08 is zero by the memset of the message buffer.
        self.assertNotIn("m->data", self.branch)
        self.assertNotRegex(self.branch, r"\bst[a-z]*_(le_)?p\(")
        self.assertNotIn("memcpy", self.branch)
        self.assertIn("memset(m, 0, sizeof(*m));", self.page)
        self.assertLess(self.page.index("memset(m, 0, sizeof(*m));"),
                        self.page.index("act == A6700_CP_ACT_SEQ) {\n"
                                        "                m->len"))
        self.assertIn("zero BY that memset", self.branch)

    def test_reply_source_is_the_rows_dst_qid(self) -> None:
        self.assertIn("m->src = a6700_cp_seq_rows[r.seq_row].dst;", self.branch)

    def test_reply_destination_is_the_request_src(self) -> None:
        self.assertIn("m->dst = r.src;", self.page)
        self.assertNotIn("m->dst =", self.branch)


class CpSeqReplyPublishTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = _source()
        cls.page = _body(cls.src, "static bool a6700_cp_peer_page(")

    def test_reply_reuses_the_single_cp_peer_publisher(self) -> None:
        self.assertEqual(self.src.count("stl_le_p(md + 0x0c, m->dst);"), 1)
        self.assertEqual(self.src.count("a6700_cp_peer_put32(s, page, "
                                        "A6700_CP_SLOTS + 4, new_tail)"), 1)
        self.assertEqual(self.src.count("need_msg = act =="), 1)
        need = self.page[self.page.index("need_msg = act == A6700_CP_ACT_CMD4"):
                         self.page.index("if (!a6700_cp_peer_room(s, page, "
                                         "false, p->cp_tail_lo))")]
        self.assertIn("act == A6700_CP_ACT_SEQ", need)
        self.assertIn("act == A6700_CP_ACT_CAPID_0102;", need)

    def test_reply_log_line(self) -> None:
        self.assertIn("replied SEQ %s", self.page)
        self.assertIn("a6700_cp_seq_rows[r.seq_row].name, r.dst,", self.page)
        self.assertIn("r.w[0] >> 16, r.src, m->len, m->dst", self.page)
        self.assertIn("{zero, status +0x08 = 0}", self.page)
        self.assertIn("s->seq_replies[r.seq_row]++;", self.page)

    def test_tripwire_refuses_before_any_ack(self) -> None:
        trip = self.page.index("cp-seq TRIPWIRE")
        ack = self.page.index("CP->AP ack of the request")
        self.assertLess(trip, ack)
        self.assertIn("else if (r.seq_tripwire) {", self.page)
        self.assertIn("s->seq_trips++", self.page)
        # First trip of each why-class is logged unconditionally.
        self.assertIn("s->seq_why_seen[w] == r.why", self.page)
        self.assertIn("s->seq_why_n++", self.page)

    def test_scan_lines_and_heartbeat_are_flag_gated(self) -> None:
        scan = _body(self.src, "static void a6700_cp_peer_scan(")
        self.assertIn("dst == A6700_CP_ADF_QID && !s->seen_seq_adf && "
                      "s->seq_reply", scan)
        self.assertIn("SEQ request (dst 0x92840747) queued", scan)
        self.assertIn("dst == A6700_CP_SEQ_HDMI_QID && !s->seen_seq_hdmi &&",
                      scan)
        self.assertIn("SEQ request (dst 0x909A015A) queued", scan)
        tick = _body(self.src, "static void a6700_cp_peer_tick(")
        guard = tick.index("if (s->seq_reply) {")
        self.assertLess(guard, tick.index('" seq replies %u/%u trips %u"'))
        self.assertIn("seq[0] = '\\0';", tick)
        self.assertLess(tick.index("capidtbl[0]"), guard)


if __name__ == "__main__":
    unittest.main()
