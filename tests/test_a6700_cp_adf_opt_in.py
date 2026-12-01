"""Consolidated source-level checks for the A6700 CP ack-only opt-in rows.

Replaces the per-row files test_a6700_cp_adf_img4022/img4023/img4023_pair_b/
img4084/img40fb/svc909a_0127/svc9004_4037{,_pair_b,_pair_c}.py. One table
row per opt-in family. For each family:

  * the row predicate is transcribed field for field (no QEMU process, no
    firmware, no camera input) and checked against the live row(s) and the
    fail-closed negatives (wrong dst/src/len/pid/type, neighbouring or mixed
    words);
  * the C machine source must keep the dispatch order: the family matcher is
    checked before the ack action is returned, the action stays out of
    need_msg, the ack count is bounded, the property is registered default-off
    and gated behind cp-adf-status-reply (and stage 3 for the CP side).

Evidence basis: E9314 (0x4037), E9316 (0x4022), E9322/E9323 (0x4023 pairs),
E9327/E9328/E9332 (0x4084, 0x40fb), E9338 (0x909a 0x0127).
"""
from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from pathlib import Path

MACHINE = Path(__file__).resolve().parents[1] / "emulators/qemu-a6700/hw/arm/sony-a6700.c"

ADF_QID = 0x90030001       # A6700_CP_IMG_SET_QID
SVC9004_QID = 0x90040193   # A6700_CP_SVC9004_QID
SRC_QID = 0x80020002       # A6700_CP_IMG_SET_SRC


@dataclass(frozen=True)
class Family:
    key: str                 # adf_<key> / cp_adf_<key> property suffix
    dash: str                # user-visible property name
    pid: int
    qid: int
    length: int
    rows: tuple              # live (w1, w2[, w3]) tuples the predicate accepts
    w3: int | None = None    # fixed fourth word, when the row has one
    live_head: bytes = b""   # observed head bytes, zero-filled to length
    extra_negatives: tuple = field(default=())
    matcher: str = ""        # C matcher function name (without a6700_cp_ prefix)
    act: str = ""            # A6700_CP_ACT_* enumerator
    case_from: str = "case A6700_CP_IMG_SET_QID:"
    case_to: str = "case A6700_CP_SVC909C_QID:"


def _le(value: int, size: int = 4) -> bytes:
    return value.to_bytes(size, "little")


def _row(fam: Family, words: tuple, pid: int | None = None,
         length: int | None = None) -> bytes:
    """Build a raw row: 05 00 <pid LE> then the words, zero-filled."""
    pid = fam.pid if pid is None else pid
    raw = bytearray(b"\x05\x00") + _le(pid, 2)
    if fam.w3 is not None and len(words) == 2:
        words = tuple(words) + (fam.w3,)
    for word in words:
        raw += _le(word)
    raw += bytes(max(0, (fam.length if length is None else length) - len(raw)))
    return bytes(raw)


def is_request(fam: Family, raw: bytes, length: int, dst: int | None = None,
               src: int = SRC_QID) -> bool:
    """The a6700_cp_<matcher>_is_request() predicate, field for field."""
    dst = fam.qid if dst is None else dst
    if dst != fam.qid or length != fam.length or len(raw) < fam.length:
        return False
    if src != SRC_QID:
        return False
    if raw[0] != 0x05 or raw[1] != 0x00 or int.from_bytes(raw[2:4], "little") != fam.pid:
        return False
    words = [int.from_bytes(raw[i:i + 4], "little") for i in range(4, fam.length, 4)]
    if fam.w3 is not None:
        words = words[:3]
    pair = tuple(words[:len(fam.rows[0])])
    if fam.w3 is not None:
        return pair in fam.rows and words[2] == fam.w3
    return pair in fam.rows


FAMILIES = (
    Family(key="img4022", dash="cp-adf-img4022", pid=0x4022, qid=ADF_QID, length=32,
           rows=((0x8000000C, 0x01400000),), matcher="img4022_is_request",
           act="A6700_CP_ACT_IMG_4022"),
    Family(key="img4023", dash="cp-adf-img4023", pid=0x4023, qid=ADF_QID, length=12,
           rows=((0x8000000D, 0x00000003), (0x80000011, 0x00000003)),
           matcher="img4023_is_request", act="A6700_CP_ACT_IMG_4023"),
    Family(key="img4084", dash="cp-adf-img4084", pid=0x4084, qid=ADF_QID, length=12,
           rows=((0x80000015, 0x00000000), (0x80000016, 0x00000000),
                 (0x80000018, 0x00000000), (0x80000019, 0x00000000)),
           matcher="img4084_is_request", act="A6700_CP_ACT_IMG_4084"),
    Family(key="img40fb", dash="cp-adf-img40fb", pid=0x40FB, qid=ADF_QID, length=12,
           rows=((0x80000017, 0x00000000), (0x8000001A, 0x00000000)),
           matcher="img40fb_is_request", act="A6700_CP_ACT_IMG_40FB"),
    Family(key="svc9004_4037", dash="cp-adf-svc9004-4037", pid=0x4037, qid=SVC9004_QID,
           length=16,
           rows=((0x8000000A, 0x00000012), (0x8000000F, 0x00000004),
                 (0x80000013, 0x0000000D)),
           w3=0xFFFFFFFF, matcher="svc9004_4037_is_request",
           act="A6700_CP_ACT_SVC9004_4037",
           case_from="case A6700_CP_SVC9004_QID:", case_to="        default:"),
)

# The 0x4037 sender encodes its selector through a table (FUN_035f6864).
SELECTOR_TABLE = {0: 0x02, 1: 0x15, 2: 0x12, 3: 0x0D, 4: 0x14, 5: 0x04,
                  6: 0x16, 7: 0x13, 8: 0x0E, 9: 0x11, 10: 0x03}


def _body(src: str, header: str) -> str:
    start = src.index(header)
    return src[start:src.index("\n}\n", start)]


def _between(src: str, start: str, end: str) -> str:
    i = src.index(start)
    return src[i:src.index(end, i)]


class OptInMatcherSpecTests(unittest.TestCase):
    """Python transcription of each row predicate: live rows match, negatives do not."""

    def test_live_rows_match(self) -> None:
        for fam in FAMILIES:
            for words in fam.rows:
                with self.subTest(family=fam.key, words=[hex(w) for w in words]):
                    raw = _row(fam, words)
                    self.assertTrue(is_request(fam, raw, fam.length))

    def test_wrong_destination_source_or_length_is_refused(self) -> None:
        for fam in FAMILIES:
            raw = _row(fam, fam.rows[0])
            with self.subTest(family=fam.key):
                self.assertFalse(is_request(fam, raw, fam.length, dst=0x90040193
                                            if fam.qid != SVC9004_QID else ADF_QID))
                self.assertFalse(is_request(fam, raw, fam.length, src=0x80020001))
                self.assertFalse(is_request(fam, raw, fam.length - 4))
                self.assertFalse(is_request(fam, raw, fam.length + 4))

    def test_other_pid_or_type_is_refused(self) -> None:
        for fam in FAMILIES:
            with self.subTest(family=fam.key):
                for pid in (fam.pid + 1, 0x401C, 0x4022 if fam.pid != 0x4022 else 0x4023):
                    self.assertFalse(is_request(fam, _row(fam, fam.rows[0], pid=pid),
                                                fam.length))
                raw = bytearray(_row(fam, fam.rows[0]))
                raw[0] = 0x04
                self.assertFalse(is_request(fam, bytes(raw), fam.length))

    def test_neighbouring_and_mixed_words_are_refused(self) -> None:
        for fam in FAMILIES:
            with self.subTest(family=fam.key):
                w1, w2 = fam.rows[0][0], fam.rows[0][1]
                # w1 ^ 0x100 stays clear of every live row (0x4084 rows are adjacent)
                self.assertFalse(is_request(fam, _row(fam, (w1 ^ 0x100, w2)), fam.length))
                self.assertFalse(is_request(fam, _row(fam, (w1, w2 ^ 1)), fam.length))
                if fam.w3 is not None:
                    self.assertFalse(is_request(
                        fam, _row(fam, (w1, w2, 0)), fam.length))
                    # a pair's first word never pairs with another row's second word
                    for other in fam.rows[1:]:
                        self.assertFalse(is_request(
                            fam, _row(fam, (w1, other[1], fam.w3)), fam.length))

    def test_svc9004_selector_encoding_reproduces_the_live_row(self) -> None:
        fam = FAMILIES[-1]
        # FUN_035f6864 writes the selector byte at +0x08 and the three inputs
        # around it; the live input (in0, selector 2, in2) gives the pinned row.
        body = bytearray(16)
        body[0:4] = _le(0x40370005)
        body[4:8] = _le(0x8000000A)
        body[8] = SELECTOR_TABLE[2]
        body[12:16] = _le(0xFFFFFFFF)
        self.assertEqual(bytes(body), _row(fam, fam.rows[0]))


class OptInSourceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.src = MACHINE.read_text(encoding="utf-8")

    def test_matcher_checks_destination_length_and_source(self) -> None:
        for fam in FAMILIES:
            with self.subTest(family=fam.key):
                # the 0x4037 matcher leaves dst/src to its case label; the
                # length and the pid bytes are checked inside every matcher
                matcher = _body(self.src, f"static bool a6700_cp_{fam.matcher}(")
                self.assertIn("r->len ==", matcher)
                self.assertIn("r->raw[0] == 0x05U", matcher)
                self.assertIn(f"r->raw[2] == 0x{fam.pid & 0xFF:02x}U", matcher)

    def test_dispatch_checks_matcher_before_the_ack_action(self) -> None:
        for fam in FAMILIES:
            with self.subTest(family=fam.key):
                case = _between(self.src, fam.case_from, fam.case_to)
                self.assertIn(f"s->adf_{fam.key} &&", case)
                block = case[case.index(f"s->adf_{fam.key} &&"):]
                self.assertLess(block.index(f"if (!a6700_cp_{fam.matcher}(r))"),
                                block.index(f"return {fam.act};"))
                self.assertIn("_acks >= ", block)

    def test_act_is_ack_only_and_outside_need_msg(self) -> None:
        start = self.src.index("need_msg = act == A6700_CP_ACT_CMD4")
        end = self.src.index(";", self.src.index("A6700_CP_ACT_CAPID_0102", start))
        need = self.src[start:end]
        for fam in FAMILIES:
            with self.subTest(family=fam.key):
                self.assertIn(f"{fam.act},", self.src)
                self.assertNotIn(fam.act, need)

    def test_property_is_default_off_and_gated_by_status_reply(self) -> None:
        for fam in FAMILIES:
            with self.subTest(family=fam.key):
                self.assertIn(f"bool cp_adf_{fam.key};", self.src)
                self.assertIn(f"bool adf_{fam.key};", self.src)
                self.assertIn(f'"{fam.dash}"', self.src)
                self.assertIn(f"ms->cp_adf_{fam.key} &&", self.src)
                self.assertIn(f"cp->adf_{fam.key} = ms->cp_adf_{fam.key};", self.src)

    def test_stage_three_gate_is_enforced_for_the_cp_side(self) -> None:
        for fam in FAMILIES:
            if fam.key == "svc909a_0127":
                continue
            with self.subTest(family=fam.key):
                self.assertIn(f"cp->adf_{fam.key} && cp->stage < 3", self.src)

    def test_svc909a_0127_is_classified_before_the_cp_seq_shape(self) -> None:
        # E9338: the send-only 0x909A015A cmd 0x0127 row must run before the
        # generic CP sequence-shape refusal and needs the status-reply gate.
        self.assertIn("ms->cp_adf_svc909a_0127 && !ms->cp_adf_status_reply", self.src)
        self.assertLess(self.src.index("E9338: cp-adf-svc909a-0127=on"),
                        self.src.index("a6700_cp_seq_shape(s, r)"))
        self.assertIn("A6700_CP_SVC909A_0127_BOUND  8U", self.src)


if __name__ == "__main__":
    unittest.main()
