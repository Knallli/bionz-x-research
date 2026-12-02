"""Constructed-fixture tests for the off-function prologue sweep of the CP static census."""
from __future__ import annotations

from pathlib import Path
import struct
import unittest

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

from tools.research import cpmap_scan as scan
from tools.research import cpmap_sweep as sweep

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "artifacts" / "tests" / "cpmap"
BASE = 0x108000
SIZE = 0x20000


def t16(*hw: int) -> bytes:
    return b"".join(struct.pack("<H", h) for h in hw)


def a32(*w: int) -> bytes:
    return b"".join(struct.pack("<I", x) for x in w)


def t_bl(src: int, dst: int) -> bytes:
    """Thumb-2 ``bl`` at ``src`` to ``dst`` (checked against Capstone by the fixture)."""
    v = (dst - (src + 4)) & 0x1FFFFFF
    s, i1, i2 = (v >> 24) & 1, (v >> 23) & 1, (v >> 22) & 1
    j1, j2 = (~(i1 ^ s)) & 1, (~(i2 ^ s)) & 1
    return t16(0xF000 | (s << 10) | ((v >> 12) & 0x3FF), 0xD000 | (j1 << 13) | (j2 << 11) | ((v >> 1) & 0x7FF))


def put(blob: bytearray, va: int, raw: bytes) -> None:
    blob[va - BASE:va - BASE + len(raw)] = raw


def movt_r0(page_hi: int) -> bytes:
    """``movt r0, #page_hi`` for ``0xF4xx`` immediates (imm4 = 0xF, i = 0)."""
    return t16(0xF2CF, 0x4000 | (page_hi & 0xFF))


MOVW_R0_0 = t16(0xF240, 0x0000)
STR_R1_R0_38 = t16(0x6381)
LDR_R2_R0_20 = t16(0x6A02)
PUSH_R4_LR = t16(0xB510)
POP_R4_PC = t16(0xBD10)
BX_LR = t16(0x4770)
UDF = t16(0xDE00)

# Ghidra functions of the fixture
G = 0x108000          # push {r4,lr}; bl LEAF; pop {r4,pc}
LEAF = 0x108A00       # no prologue: movw/movt/str/bx lr (called from G only)
P1 = 0x108100         # Thumb sweep function with a store and a load
P2 = 0x108200         # ARM sweep function
N_UDF = 0x108300      # prologue, then an undefined opcode
N_ZERO = 0x108400     # prologue, then falls into a zero run (data)
N_PTR = 0x108600      # four in-image pointer words that contain push halfwords
G2 = 0x108700         # a Ghidra function that itself contains a push {r4,lr}: must not be re-found


def build_blob() -> bytes:
    b = bytearray(SIZE)
    put(b, G, PUSH_R4_LR + t_bl(G + 2, LEAF) + POP_R4_PC)
    put(b, LEAF, MOVW_R0_0 + movt_r0(0x2B) + STR_R1_R0_38 + BX_LR)
    put(b, P1, PUSH_R4_LR + MOVW_R0_0 + movt_r0(0x2A) + STR_R1_R0_38 + LDR_R2_R0_20 + POP_R4_PC)
    put(b, P2, a32(0xE92D4010, 0xE3000000, 0xE34F042A, 0xE5801038, 0xE8BD8010))
    put(b, N_UDF, PUSH_R4_LR + MOVW_R0_0 + movt_r0(0x2C) + STR_R1_R0_38 + UDF)
    put(b, N_ZERO, PUSH_R4_LR + MOVW_R0_0 + movt_r0(0x2D) + STR_R1_R0_38)  # 32 zero bytes follow
    put(b, N_PTR, a32(0x0010B510, 0x0010B510, 0x0010B510, 0x0010B510))
    put(b, G2, t16(0x46C0, 0x46C0) + PUSH_R4_LR + MOVW_R0_0 + movt_r0(0x2E) + STR_R1_R0_38 + POP_R4_PC)
    return bytes(b)


def ghidra_functions() -> list[dict]:
    def fn(va, sizes):
        ins, a = [], va
        for s in sizes:
            ins.append(a)
            a += s
        return {"va": va, "mode": "thumb", "ins": ins, "n": len(ins)}
    return [fn(G, [2, 4, 2]), fn(G2, [2, 2, 2, 4, 4, 2, 2])]


class SweepFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FIX.mkdir(parents=True, exist_ok=True)
        cls.blob = build_blob()
        (FIX / "sweep_fixture.bin").write_bytes(cls.blob)
        cls.funcs = ghidra_functions()

    def test_fixture_bl_encoding_matches_capstone(self):
        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        ins = next(md.disasm(t_bl(G + 2, LEAF), G + 2, 1))
        self.assertEqual((ins.mnemonic, ins.op_str), ("bl", f"#{LEAF:#x}"))

    def _run(self, funcs=None, targets=None):
        st = sweep.SweepStats()
        found = sweep.sweep(self.blob, funcs or self.funcs, BASE, targets if targets is not None else {LEAF: "thumb"}, st)
        return {f["va"]: f for f in found}, st

    def test_prologue_functions_are_found_and_carry_flags(self):
        found, st = self._run()
        self.assertIn(P1, found)
        self.assertIn(P2, found)
        self.assertEqual((found[P1]["mode"], found[P1]["entry"], found[P1]["source"]), ("thumb", "prologue", "sweep"))
        self.assertEqual((found[P2]["mode"], found[P2]["entry"]), ("arm", "prologue"))
        self.assertEqual(found[P1]["ins"][0], P1)
        self.assertEqual(found[P1]["n"], 6)
        self.assertTrue(found[P1]["epilogue_match"])
        self.assertEqual(found[P1]["confidence"], "medium")  # restored registers, no incoming reference
        self.assertEqual(st.accepted_thumb + st.accepted_arm, len(found))

    def test_call_target_seed_without_prologue(self):
        found, _ = self._run()
        self.assertIn(LEAF, found)
        self.assertEqual(found[LEAF]["entry"], "call-target")
        self.assertEqual(found[LEAF]["confidence"], "medium")
        found, _ = self._run(targets={})
        self.assertNotIn(LEAF, found)  # strict: without a reference a prologue-less entry is not a candidate

    def test_negative_fixtures_are_rejected(self):
        found, st = self._run()
        for va in (N_UDF, N_ZERO, N_PTR, N_PTR + 4, N_PTR + 8, N_PTR + 12):
            self.assertNotIn(va, found, hex(va))
        self.assertGreaterEqual(st.rejected_by_reason.get("reject-instruction", 0)
                                + st.rejected_by_reason.get("undecodable", 0), 1)
        self.assertGreaterEqual(st.rejected_by_reason.get("path-into-data", 0), 1)

    def test_pointer_run_is_a_data_mask(self):
        dm = sweep.data_mask(self.blob, BASE)
        self.assertTrue(all(dm[N_PTR - BASE + k] for k in range(16)))
        self.assertFalse(dm[P1 - BASE])

    def test_nothing_inside_a_ghidra_extent_is_rediscovered(self):
        found, _ = self._run()
        ghidra_ins = {a for f in self.funcs for a in f["ins"]}
        for f in found.values():
            self.assertFalse(ghidra_ins & set(f["ins"]), hex(f["va"]))
            self.assertNotIn(f["va"], {x["va"] for x in self.funcs})
        self.assertNotIn(G2 + 4, found)  # the push {r4,lr} inside G2

    def test_synthetic_functions_do_not_overlap(self):
        found, _ = self._run()
        seen: set[int] = set()
        for f in found.values():
            self.assertFalse(seen & set(f["ins"]))
            seen |= set(f["ins"])

    def test_determinism_and_input_order(self):
        a, _ = self._run()
        b, _ = self._run(funcs=list(reversed(self.funcs)))
        self.assertEqual(a, b)
        self.assertEqual(list(a), sorted(a))

    def test_gap_region_accounting(self):
        _, st = self._run()
        ext = sweep.extent_mask(self.funcs, SIZE, BASE, self.blob)
        self.assertEqual(st.gap_bytes, SIZE - sum(ext))
        self.assertGreater(st.data_masked_bytes, 0)

    def test_diagnose_reasons(self):
        ext = sweep.extent_mask(self.funcs, SIZE, BASE, self.blob)
        dm = sweep.data_mask(self.blob, BASE)
        self.assertEqual(sweep.diagnose(self.blob, BASE, ext, dm, P1, "thumb"), "accepted")
        self.assertEqual(sweep.diagnose(self.blob, BASE, ext, dm, G, "thumb"), "in-ghidra-extent")
        self.assertEqual(sweep.diagnose(self.blob, BASE, ext, dm, LEAF, "thumb"), "no-prologue")
        self.assertEqual(sweep.diagnose(self.blob, BASE, ext, dm, LEAF, "thumb", {LEAF}), "accepted")
        self.assertEqual(sweep.diagnose(self.blob, BASE, ext, dm, N_PTR, "thumb"), "data-region")
        self.assertIn(sweep.diagnose(self.blob, BASE, ext, dm, N_UDF, "thumb"), ("reject-instruction", "undecodable"))


class ScanWithSweep(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blob = build_blob()
        cls.funcs = ghidra_functions()
        cls.res, cls.synth, cls.stats = scan.scan_with_sweep(cls.blob, cls.funcs, BASE)

    def test_sites_carry_their_source(self):
        by_src = {}
        for s in self.res.sites:
            by_src.setdefault(s.source, set()).add((s.address, s.kind))
        self.assertEqual(by_src["ghidra"], {(0xF42E0038, "W")})
        self.assertEqual(by_src["sweep"], {(0xF42A0038, "W"), (0xF42A0020, "R"), (0xF42B0038, "W")})
        self.assertEqual(self.res.stats.sweep_functions, len(self.synth))

    def test_arm_sweep_function_site(self):
        fn_va = {s.function_va for s in self.res.sites if s.source == "sweep" and s.address == 0xF42A0038}
        self.assertTrue({P1, P2} <= fn_va)

    def test_no_site_from_the_negative_fixtures(self):
        for s in self.res.sites:
            self.assertNotIn(s.address >> 16, (0xF42C, 0xF42D))

    def test_ghidra_branch_targets_feed_the_seeds(self):
        self.assertEqual(self.res.branch_targets.get(LEAF), "thumb")

    def test_sweep_can_be_disabled(self):
        res, synth, st = scan.scan_with_sweep(self.blob, self.funcs, BASE, sweep=False)
        self.assertEqual((synth, st), ([], None))
        self.assertEqual({s.source for s in res.sites}, {"ghidra"})

    def test_two_scans_are_identical(self):
        res2, synth2, _ = scan.scan_with_sweep(self.blob, self.funcs, BASE)
        self.assertEqual(self.res.sites, res2.sites)
        self.assertEqual(self.synth, synth2)


# ---- round 3 (audit) fixtures: exact extent end and call targets of sweep functions
A_G = 0x108000   # Ghidra function ending in a 2-byte pop {r4,pc}
A_H = 0x108004   # sweep function that starts right after it (its push {r4,lr} sits in the old +4 overhang)
A_L = 0x108100   # prologue-less leaf, called only by the sweep function A_H
A_M = A_L + 12   # packed leaf accessor directly after A_L, never referenced
A_J = A_M + 12   # code that decodes but never returns (not an accessor): must not be taken


def audit_blob() -> bytes:
    b = bytearray(SIZE)
    put(b, A_G, PUSH_R4_LR + POP_R4_PC)
    put(b, A_H, PUSH_R4_LR + t_bl(A_H + 2, A_L) + MOVW_R0_0 + movt_r0(0x2A) + STR_R1_R0_38 + POP_R4_PC)
    put(b, A_L, MOVW_R0_0 + movt_r0(0x2B) + STR_R1_R0_38 + BX_LR)
    put(b, A_M, MOVW_R0_0 + movt_r0(0x2C) + STR_R1_R0_38 + BX_LR)
    put(b, A_J, t16(0x2000, 0x2001, 0x2002, 0x2003, 0xE7FE))
    return bytes(b)


class ExtentEndAndChaining(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.blob = audit_blob()
        cls.funcs = [{"va": A_G, "mode": "thumb", "ins": [A_G, A_G + 2], "n": 2}]

    def test_extent_ends_at_the_real_instruction_size(self):
        ext = sweep.extent_mask(self.funcs, SIZE, BASE, self.blob)
        self.assertEqual((ext[A_G - BASE], ext[A_G + 3 - BASE], ext[A_H - BASE]), (1, 1, 0))
        old = sweep.extent_mask(self.funcs, SIZE, BASE)  # no image: conservative 4 bytes
        self.assertEqual(old[A_H - BASE], 1)
        self.assertEqual(sweep.extent_end({"va": A_G, "mode": "arm", "ins": [A_G]}, self.blob, BASE), A_G + 4)
        w = bytearray(self.blob)
        put(w, A_G + 2, t_bl(A_G + 2, A_L))  # a 32-bit last instruction
        self.assertEqual(sweep.extent_end(self.funcs[0], bytes(w), BASE), A_G + 6)

    def test_function_right_after_a_two_byte_epilogue_is_found(self):
        found = {f["va"]: f for f in sweep.sweep(self.blob, self.funcs, BASE, {}, sweep.SweepStats())}
        self.assertIn(A_H, found)
        self.assertEqual(found[A_H]["entry"], "prologue")

    def test_call_target_of_a_sweep_function_is_a_seed(self):
        st = sweep.SweepStats()
        found = {f["va"]: f for f in sweep.sweep(self.blob, self.funcs, BASE, {}, st)}
        self.assertIn(A_L, found)
        self.assertEqual((found[A_L]["entry"], found[A_L]["mode"]), ("call-target", "thumb"))
        self.assertEqual(st.chained_seeds, 1)
        self.assertEqual(found[A_L]["confidence"], "medium")

    def test_chained_seeds_are_deterministic_and_do_not_overlap(self):
        a = sweep.sweep(self.blob, self.funcs, BASE, {}, sweep.SweepStats())
        b = sweep.sweep(self.blob, self.funcs, BASE, {}, sweep.SweepStats())
        self.assertEqual(a, b)
        seen: set[int] = set()
        for f in a:
            self.assertFalse(seen & set(f["ins"]))
            seen |= set(f["ins"])
        res = scan.scan_functions(self.blob, a, BASE)
        self.assertEqual({(s.address, s.kind) for s in res.sites},
                         {(0xF42A0038, "W"), (0xF42B0038, "W"), (0xF42C0038, "W")})

    def test_packed_leaf_after_a_function_is_found_but_a_non_returning_tail_is_not(self):
        st = sweep.SweepStats()
        found = {f["va"]: f for f in sweep.sweep(self.blob, self.funcs, BASE, {}, st)}
        self.assertIn(A_M, found)
        self.assertEqual((found[A_M]["entry"], found[A_M]["confidence"]), ("adjacent", "low"))
        self.assertNotIn(A_J, found)
        self.assertGreaterEqual(st.adjacent_seeds, 2)
        self.assertGreaterEqual(st.rejected_by_reason.get("seed:adjacent-weak", 0), 1)


class DataMaskCodeLikeRuns(unittest.TestCase):
    """Round 3: runs of Thumb-2 code words are not data (a masked function body was never swept)."""

    def test_register_address_table_is_masked_but_thumb2_words_are_not(self):
        b = bytearray(SIZE)
        table = 0x100
        put_words = lambda off, ws: b.__setitem__(slice(off, off + 4 * len(ws)), a32(*ws))  # noqa: E731
        put_words(table, [0xF42A0000 + 4 * k for k in range(8)])                 # aligned device addresses
        code = 0x200
        put_words(code, [0xF2C09503, 0xF2C000F3, 0xF0CB01F3, 0xF240DA35, 0xF2CF0818, 0xF8D83883, 0xF8D82010, 0xF8D83030])
        movts = 0x300
        put_words(movts, [0x0010F2C0, 0x0010F2C1, 0x0010F2C2, 0x0010F2C3])      # in-image looking movt words
        ptrs = 0x340
        put_words(ptrs, [0x00110000, 0x00110010, 0x00110020, 0x00110030])        # a real pointer run
        m = sweep.data_mask(bytes(b), BASE)
        self.assertTrue(all(m[table + k] for k in range(32)))
        self.assertFalse(any(m[code + k] for k in range(32)))
        self.assertFalse(any(m[movts + k] for k in range(12)))  # the last high byte joins a zero run
        self.assertTrue(all(m[ptrs + k] for k in range(16)))


if __name__ == "__main__":
    unittest.main()
