"""F-121: queue-id search finds literals and movz/movk pairs (constructed words, no firmware)."""
import json
import struct
import tempfile
import unittest
from pathlib import Path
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


class ConstPartialTests(unittest.TestCase):
    """F-159: a partial names the address its companion half implies."""

    def test_partial_implies_other_base_or_none(self):
        # movw r2,#0xC1BC ; movt r2,#0x1A6 (builds 0x01A6C1BC) ; movw r4,#0xC1BC alone
        words = [0xE30C21BC, 0xE34021A6, 0xE30C41BC] + [0xE1A00000] * 20
        data = struct.pack(f"<{len(words)}I", *words)
        res = bs.scan_consts(data, 0x019CC1BC, 4, [(0, len(data), 0x1000, "arm", ".text")])
        self.assertEqual(res["matches"], [])
        near, lone = res["partial"]
        self.assertEqual((near["companion"], near["implied"]), ("0x1004", "0x1A6C1BC"))
        self.assertIsNone(lone["implied"])
        self.assertIn("cannot form", bs._partial_note(near, 0x019CC1BC))
        self.assertIn("no MOVT", bs._partial_note(lone, 0x019CC1BC))


def t_movt(rd, imm):
    return [0xF2C0 | ((imm >> 12) & 0xF) | (((imm >> 11) & 1) << 10),
            (((imm >> 8) & 7) << 12) | (rd << 8) | (imm & 0xFF)]


def t_movw(rd, imm):
    h = t_movt(rd, imm)
    return [h[0] & ~0x80, h[1]]


def t_movs(rd, imm8):
    return [0x2000 | (rd << 8) | imm8]


def t_movw_mod(rd, imm12):
    """mov.w rd,#ThumbExpandImm(imm12)."""
    return [0xF04F | (((imm12 >> 11) & 1) << 10), (((imm12 >> 8) & 7) << 12) | (rd << 8) | (imm12 & 0xFF)]


def a_movt(rd, imm):
    return 0xE3400000 | ((imm >> 12) << 16) | (rd << 12) | (imm & 0xFFF)


def thumb_ranges(halfwords):
    data = struct.pack(f"<{len(halfwords)}H", *halfwords)
    return data, [(0, len(data), 0x1000, "thumb", ".text")]


class ConstLowHalfBuilderTests(unittest.TestCase):
    """F-163, F-167: the low half may be built by movs / mov.w / A32 mov, not
    only by movw; a raw-pattern scan sees every site, also behind data blocks."""

    NOP = [0xBF00]
    Q = 0x9080003B

    def sites(self, data, ranges, value=Q, window=8):
        res = bs.scan_consts(data, value, window, ranges)
        return [m["va"] for m in res["matches"]], res["partial"]

    def test_thumb_movs_and_movw_pairs(self):
        data, rng = thumb_ranges(t_movs(0, 0x3B) + t_movt(0, 0x9080) + self.NOP * 2
                                 + t_movw(1, 0x3B) + t_movt(1, 0x9080))
        full, partial = self.sites(data, rng)
        self.assertEqual(full, ["0x1000", "0x100A"])
        self.assertEqual(partial, [])

    def test_thumb_mov_w_modified_immediate_low_half(self):
        # 0x12340F00: mov.w r1,#0x0F00 (imm12 0xE70) ; movt r1,#0x1234
        data, rng = thumb_ranges(t_movw_mod(1, 0xE70) + t_movt(1, 0x1234))
        self.assertEqual(self.sites(data, rng, 0x12340F00)[0], ["0x1000"])
        self.assertEqual(bs._thumb_expand(0xE70), 0x0F00)
        self.assertEqual(bs._thumb_expand(0x1AB), 0x00AB00AB)
        self.assertEqual(bs._thumb_expand(0x2AB), 0xAB00AB00)
        self.assertEqual(bs._thumb_expand(0x3AB), 0xABABABAB)

    def test_a32_mov_rotated_immediate(self):
        # mov r3,#0xFF00 (imm8 0xFF, rot 12) ; movt r3,#0x9080  builds 0x9080FF00
        words = [0xE3A03CFF, a_movt(3, 0x9080), 0xE3A0203B, a_movt(2, 0x9080)]
        data = struct.pack("<4I", *words)
        rng = [(0, len(data), 0x2000, "arm", ".text")]
        self.assertEqual(self.sites(data, rng, 0x9080FF00)[0], ["0x2000"])
        self.assertEqual(self.sites(data, rng, self.Q)[0], ["0x2008"])

    def test_sites_behind_a_data_block_are_found(self):
        junk = [0xFFFF, 0xFFFF, 0xE8E8, 0xB004, 0xFAD8] * 7 + [0x0000]
        data, rng = thumb_ranges(junk + t_movs(5, 0x3B) + t_movt(5, 0x9080))
        self.assertEqual(self.sites(data, rng)[0], [f"0x{0x1000 + 2 * len(junk):X}"])

    def test_movt_only_is_a_high_partial_with_the_implied_value(self):
        # movw r0,#0x911 ; movt r0,#0x9080 (a different qid) ; lone movt r4,#0x9080
        data, rng = thumb_ranges(t_movw(0, 0x911) + t_movt(0, 0x9080) + self.NOP * 20 + t_movt(4, 0x9080))
        full, partial = self.sites(data, rng, window=4)
        self.assertEqual(full, [])
        by_reg = {p["reg"]: p for p in partial}
        self.assertEqual(by_reg[0]["anchor"], "high")
        self.assertEqual(by_reg[0]["implied"], "0x90800911")
        self.assertIn("cannot form", bs._partial_note(by_reg[0], self.Q))
        self.assertIsNone(by_reg[4]["implied"])
        self.assertIn("MOVT only", bs._partial_note(by_reg[4], self.Q))

    def test_a_found_pair_is_not_repeated_as_a_high_partial(self):
        data, rng = thumb_ranges(t_movs(0, 0x3B) + t_movt(0, 0x9080))
        full, partial = self.sites(data, rng)
        self.assertEqual((full, partial), (["0x1000"], []))

    def test_native_engine_gives_the_same_rows(self):
        binary = bs.ensure_ready()
        if binary is None:
            self.skipTest("no native engine (cargo missing or the binary is locked)")
        halfwords = (t_movs(0, 0x3B) + t_movt(0, 0x9080) + self.NOP * 3 + t_movw_mod(1, 0x03B) + t_movt(1, 0x9080)
                     + t_movw(2, 0x911) + t_movt(2, 0x9080) + t_movt(6, 0x9080) + self.NOP * 30 + t_movs(7, 0x3B))
        data = struct.pack(f"<{len(halfwords)}H", *halfwords) + struct.pack("<2I", 0xE3A0203B, a_movt(2, 0x9080))
        with tempfile.TemporaryDirectory() as tmp:
            blob = Path(tmp) / "img.bin"
            blob.write_bytes(data)
            py = bs.consts_search(self.Q, file=blob, base=0x1000, arch="arm+thumb", engine="python")
            native = bs.consts_search(self.Q, file=blob, base=0x1000, arch="arm+thumb", engine="native")
        self.assertEqual(json.loads(json.dumps(py)), native)
        self.assertTrue(py[0]["matches"] and py[0]["partial"])


if __name__ == "__main__":
    unittest.main()


class OnlyHitsTests(unittest.TestCase):
    def test_within_filters_sites_and_parses_ranges(self):
        """F-179: --within keeps sites inside LO:HI and drops literal-only rows."""
        row = {"file": "a", "literal_offsets": ["0x4"],
               "matches": [{"va": "0x1000"}, {"va": "0x2000"}], "partial": [{"va": "0x1800"}, {"va": "0x9000"}]}
        out = bs.filter_within([row], bs.parse_within("0x1000:0x1900"))
        self.assertEqual([m["va"] for m in out[0]["matches"]], ["0x1000"])
        self.assertEqual([m["va"] for m in out[0]["partial"]], ["0x1800"])
        self.assertEqual(out[0]["literal_offsets"], [])
        self.assertEqual(bs.filter_within([row], [(0x5000, 0x6000)]), [])
        with self.assertRaises(bs.BinsearchError):
            bs.parse_within("0x1000")

    def test_only_hits_filters_rows(self):
        consts = [{"file": "a", "matches": [], "literal_offsets": [], "partial": [{}]},
                  {"file": "b", "matches": [{}], "literal_offsets": [], "partial": []}]
        self.assertEqual([r["file"] for r in bs.only_hits(consts, "consts")], ["b"])
        qid = [{"file": "a", "literal_offsets": [], "movz_movk_pairs": [], "low_half_only": [{}]},
               {"file": "b", "literal_offsets": ["0x4"], "movz_movk_pairs": [], "low_half_only": []}]
        self.assertEqual([r["file"] for r in bs.only_hits(qid, "qid")], ["b"])


class TreeScanTests(unittest.TestCase):
    """F-212, F-216: the parallel whole-tree scan equals the Python reference; error texts name the spelling."""

    def make_tree(self, tmp):
        root = Path(tmp) / "tree"
        (root / "sub").mkdir(parents=True)
        lit = struct.pack("<I", 0x19DA1B8)
        for i in range(12):
            (root / "sub" / f"m{i}.so").write_bytes(b"\x7fELF" + b"\0" * (i + 3) + (lit if i % 3 == 0 else b""))
        (root / "notes.txt").write_bytes(b"plain " + lit)
        return root

    def test_native_tree_equals_python_and_counts_files(self):
        if bs.ensure_ready() is None:
            self.skipTest("no native engine (cargo missing or the binary is locked)")
        with tempfile.TemporaryDirectory() as tmp:
            root = self.make_tree(tmp)
            py = bs.consts_search(0x19DA1B8, root=root, engine="python")
            for jobs in (1, 4):
                native = bs.consts_search(0x19DA1B8, root=root, engine="native", jobs=jobs)
                self.assertEqual(json.loads(json.dumps(py)), native)
                self.assertEqual(bs.TREE_STATS, (12, 1))
        self.assertEqual(len(py), 4)

    def test_raw_file_without_arch_suggests_the_spelling_before_scanning(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "x.bin"
            raw.write_bytes(b"\0" * 16)
            with mock.patch.object(bs, "run_native", side_effect=AssertionError("scanned")):
                with self.assertRaises(bs.BinsearchError) as cm:
                    bs.consts_search(0x1234, file=raw)
            self.assertIn("--file", str(cm.exception))
            self.assertIn("--arch", str(cm.exception))

    def test_positional_file_argument_is_explained(self):
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "x.bin"
            raw.write_bytes(b"\0" * 16)
            self.assertEqual(bs.main(["consts", "0x1234", str(raw)]), 2)
