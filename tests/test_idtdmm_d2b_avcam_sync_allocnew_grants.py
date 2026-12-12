"""D2B: av-cam wrappers that send AllocUnitNew synchronously (E2794).

``0x63a7d834`` and ``0x63733a54`` take ``(unit, r1, out)``. Each builds an AllocUnitNew
message itself (opcode 1 at ``+0``, the unit at ``+4``, ``r1`` at ``+8``, flag -1 at ``+0xc``,
mode 1 at ``+0x16``), sends it to ``dmm.ko``'s queue ``0x0061003c`` with ORIL ``0x635dd404``
and reads the reply from the same buffer: handle to ``out+4``, extent count to ``out+6``,
first extent to ``out+0xc``. On the 7-binary VM that send is served synchronously by
``dmm.ko``'s ``dmm_uipc_SyncRcvMsg`` -> ``dmm_ctrl_SyncMsg`` -> ``dmm_ctrl_AllocUnitNewHdlr``,
so no replay contract is needed.

Control: ``0x276`` (site ``0x63a829ba``) replays to PA ``0x14300000``, ``0x200000`` B: the
grant E2781 recorded through AllocNew and the physical E0148 allocation.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest
from collections import Counter

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_avcam_wrapper_grants as e2784
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

A, B = 0x63A7D834, 0x63733A54
WRAPPER_KEYS = {
    A: [(0x63A7D84A, "ldr", "r0, [pc, #0x60]"), (0x63A7D84C, "bl", "#0x635dd4ac"), (0x63A7D85A, "strh", "r2, [r3]"),
        (0x63A7D85C, "str", "r6, [r3, #4]"), (0x63A7D85E, "str", "r7, [r3, #8]"), (0x63A7D860, "str", "r1, [r3, #0xc]"),
        (0x63A7D864, "strh", "r2, [r3, #0x16]"), (0x63A7D86E, "ldr", "r0, [pc, #0x3c]"), (0x63A7D870, "bl", "#0x635dd404")],
    B: [(0x63733A6A, "ldr", "r0, [pc, #0x58]"), (0x63733A6C, "bl", "#0x635dd4ac"), (0x63733A7A, "strh", "r2, [r3]"),
        (0x63733A7C, "str", "r6, [r3, #4]"), (0x63733A7E, "str", "r7, [r3, #8]"), (0x63733A80, "str", "r1, [r3, #0xc]"),
        (0x63733A84, "strh", "r2, [r3, #0x16]"), (0x63733A8E, "ldr", "r0, [pc, #0x34]"), (0x63733A90, "bl", "#0x635dd404")],
}
QUEUE_LITERALS = (0x63A7D84A, 0x63A7D86E, 0x63733A6A, 0x63733A8E)   # each loads 0x0061003c

ROOT_2F = [(0x33, 0x1A000000, 0x0, 0x3000000, 0x01000001), (0x2F, 0x0, 0x1A000000, 0x6000000, 0x01000001)]
ROOT_31 = [(0x26E, 0x3C000000, 0x0, 0x400000, 0x01000001), (0x31, 0x0, 0x3C000000, 0x2000000, 0x01000001)]
# unit -> (wrapper, sites [(fn, size, site, unit setter, r1 setter)], grant (PA, size), run-time chain)
UNITS = {
    0x272: (A, [(0x63A84378, 0x1F4, 0x63A8442C, 0x63A84424, 0x63A84428), (0x63A84F7C, 0x198, 0x63A85058, 0x63A85054, 0x63A85050),
                (0x63A85A94, 0xE8, 0x63A85AAE, 0x63A85AA6, 0x63A85AAA), (0x63A8835A, 0x26E, 0x63A88448, 0x63A8843A, 0x63A8843E)],
            (0x10994400, 0x1000), [(0x32C, 0x10994400, 0x0, 0x1000, 0x01000001), (0x25F, 0x10000000, 0x994400, 0x8000, 0x01000001),
                                   (0x1D, 0x0, 0x10000000, 0x4000000, 0x01000001)]),
    0x295: (A, [(0x63A887D2, 0x32C, 0x63A889D4, 0x63A889C8, 0x63A889D0)], (0x1A000000, 0x1FA400),
            [(0x38E, 0x1A000000, 0x0, 0x1FA400, 0x01000001), *ROOT_2F]),
    0x2DE: (A, [(0x63A8934A, 0x228, 0x63A8946E, 0x63A89464, 0x63A89468)], (0x1A000000, 0x3F4800),
            [(0x3F9, 0x1A000000, 0x0, 0x3F4800, 0x01000001), *ROOT_2F]),
    0x2C9: (A, [(0x63A895BA, 0x1A8, 0x63A89638, 0x63A89634, 0x63A8962E)], (0x1A000000, 0x1400000),
            [(0x3DE, 0x1A000000, 0x0, 0x1400000, 0x01000001), *ROOT_2F]),
    0x2CA: (A, [(0x63A895BA, 0x1A8, 0x63A89648, 0x63A89644, 0x63A8963C)], (0x1B400000, 0xA00000),
            [(0x3DF, 0x1A000000, 0x1400000, 0xA00000, 0x01000001), *ROOT_2F]),
    0x2CB: (A, [(0x63A895BA, 0x1A8, 0x63A89658, 0x63A89654, 0x63A8964C)], (0x1BE00000, 0x300000),
            [(0x3E0, 0x1A000000, 0x1E00000, 0x300000, 0x01000001), *ROOT_2F]),
    0x2CD: (A, [(0x63A8A044, 0xAA, 0x63A8A0B2, 0x63A8A0A8, 0x63A8A0AC)], (0x1C100000, 0x96000),
            [(0x3E2, 0x1A000000, 0x2100000, 0x96000, 0x01000001), *ROOT_2F]),
    0x2CC: (A, [(0x63A8A240, 0x1AE, 0x63A8A268, 0x63A8A254, 0x63A8A258)], (0x3C000000, 0x3F4800),
            [(0x3E1, 0x3C000000, 0x0, 0x3F4800, 0x01000001), *ROOT_31]),
    0x2D5: (A, [(0x63A8A240, 0x1AE, 0x63A8A2AC, 0x63A8A2A4, 0x63A8A2A8)], (0x16115200, 0x380),
            [(0x3ED, 0x14000000, 0x2115200, 0x380, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x319: (B, [(0x6373D4B4, 0x208, 0x6373D65A, 0x6373D64E, 0x6373D64C)], (0x1B62F800, 0x400000),
            [(0x44F, 0x1A000000, 0x162F800, 0x400000, 0x01000001), *ROOT_2F]),
    0x186: (B, [(0x6373DD7C, 0x198, 0x6373DEB2, 0x6373DEA6, 0x6373DEA4)], (0x1A000000, 0xD8000),
            [(0x1C4, 0x1A000000, 0x0, 0xD8000, 0x01000001), *ROOT_2F]),
    0x13260D: (B, [(0x6373E720, 0x190, 0x6373E766, 0x6373E75C, 0x6373E75A)], (0x1B13F100, 0x184200),
               [(0xFF, 0x1A000000, 0x113F100, 0x184200, 0x01000001), *ROOT_2F]),
    0x61940: (B, [(0x637462D8, 0xC92, 0x6374674E, 0x63746748, 0x63746744)], (0x3C000000, 0xFD200),
              [(0x8D, 0x3C000000, 0x0, 0xFD200, 0x01000001), *ROOT_31]),
    0x149: (B, [], (0x1A785000, 0x1FE000), [(0x187, 0x1A000000, 0x785000, 0x1FE000, 0x01000001), *ROOT_2F]),
    0x14A: (B, [], (0x1A000000, 0x785000), [(0x188, 0x1A000000, 0x0, 0x785000, 0x01000001), *ROOT_2F]),
}
# 0x149 and 0x14a: one join block in 0x63cb8c80 after a selector on r3 (5 -> 0x149, 3 -> 0x14a)
SELECTOR = (0x63CB8C80, 0x88, [
    (0x63CB8C94, "cmp", "r3, #5"), (0x63CB8C96, "bne", "#0x63cb8cfe"), (0x63CB8C98, "b", "#0x63cb8ca6"),
    (0x63CB8C9A, "cmp", "r3, #3"), (0x63CB8C9C, "bne", "#0x63cb8cd6"), (0x63CB8CA0, "mov.w", "r0, #0x14a"),
    (0x63CB8CA4, "b", "#0x63cb8cac"), (0x63CB8CA8, "movw", "r0, #0x149"), (0x63CB8CAC, "add.w", "sb, sp, #0x9c"),
    (0x63CB8CB0, "movs", "r1, #0"), (0x63CB8CB2, "mov", "r2, sb"), (0x63CB8CB4, "bl", "#0x63733a54")])
CONTROL = (0x276, A, (0x63A82942, 0x176, 0x63A829BA, 0x63A829B4, 0x63A829B8), (0x14300000, 0x200000))


def _sync_replay(wrapper: int, unit: int, extent_id: int | None) -> dict:
    from unicorn import UC_HOOK_CODE

    (mu, call_fn, _fns, stub_hits, _s, _r), ext_rev, dmm = e2783._build_vm()
    by_addr = {v & ~1: k for k, v in dmm.items()}
    hits, imports = Counter(), Counter()
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: hits.update([by_addr[a]]) if a in by_addr else None,
                begin=e2783.DMM_BASE, end=e2783.DMM_BASE + 0x1FFFFF)
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: imports.update([ext_rev[a & ~3]]) if (a & ~3) in ext_rev else None,
                begin=0x01F80000, end=0x01F81FFF)
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x40)
    stub_hits.clear()
    ret = call_fn(wrapper | 1, unit, 0, out)
    got_unit, handle, n, _pad, pa, size = struct.unpack_from("<IHHIII", bytes(mu.mem_read(out, 0x14)))
    chain = e2783._chain(mu, pa, size, extent_id) if n == 1 and extent_id is not None else []
    return {"ret": ret, "unit": got_unit, "handle": handle, "n": n, "extent": (pa, size), "chain": chain,
            "dmm": hits, "imports": imports, "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamSyncAllocNewGrants(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not s2d.HAVE_RUNTIME:
            raise unittest.SkipTest("Unicorn / pyelftools not installed")
        try:
            import capstone  # noqa: F401
        except ImportError:
            raise unittest.SkipTest("Capstone not installed") from None
        if s2d._find_extracted_tar_root() is None:
            raise unittest.SkipTest("Local extracted ILCE-6400 2.00 firmware not present")
        cls.img = (s2d._find_extracted_tar_root() / "0700_part_image/dev/nflasha3_unpacked/av-cam.bin").read_bytes()
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {A, B})
        cls.runs = {u: _sync_replay(w, u, chain[0][0]) for u, (w, _s, _g, chain) in UNITS.items()}
        cls.control = _sync_replay(CONTROL[1], CONTROL[0], None)

    def test_wrappers_build_allocunitnew(self):
        for fn, keys in WRAPPER_KEYS.items():
            by_addr = {i.address: i for i in e2780._insns(self.img, fn, 0x74)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual((by_addr[addr].mnemonic, by_addr[addr].op_str), (mnemonic, op_str), hex(addr))
            for addr in QUEUE_LITERALS:
                if addr in by_addr:
                    insn = by_addr[addr]
                    lit = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
                    self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], 0x0061003C, hex(addr))

    def test_sites_fix_unit_and_r1(self):
        rows = [(u, w, s) for u, (w, sites, *_r) in UNITS.items() for s in sites] + [(CONTROL[0], CONTROL[1], CONTROL[2])]
        for unit, wrapper, (fn, size, site, unit_at, r1_at) in rows:
            key = (hex(unit), hex(site))
            self.assertIn(site, self.callers[wrapper], key)
            insns = e2780._insns(self.img, fn, size)
            by_addr = {i.address: i for i in insns}
            self.assertEqual((by_addr[site].mnemonic, by_addr[site].op_str), ("bl", f"#{wrapper:#x}"), key)
            setter = by_addr[unit_at]
            if setter.mnemonic == "ldr":
                lit = ((unit_at + 4) & ~3) + int(setter.op_str.split("#")[1].rstrip("]"), 16)
                self.assertTrue(setter.op_str.startswith("r0, [pc, #"), key)
                self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], unit, key)
            else:
                self.assertEqual(setter.op_str, f"r0, #{unit:#x}", key)
            self.assertEqual((by_addr[r1_at].mnemonic, by_addr[r1_at].op_str), ("movs", "r1, #0"), key)
            lo = min(unit_at, r1_at)
            self.assertEqual(e2780._entries(insns, lo, site), set(), key)
            self.assertEqual(e2785._unexpected_writers(insns, lo, site, ("r0", "r1"), {unit_at, r1_at}), [], key)

    def test_selector_join_for_0x149_and_0x14a(self):
        fn, size, keys = SELECTOR
        insns = e2780._insns(self.img, fn, size)
        by_addr = {i.address: (i.mnemonic, i.op_str) for i in insns}
        for addr, mnemonic, op_str in keys:
            self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        self.assertIn(0x63CB8CB4, self.callers[B])
        self.assertEqual(e2780._entries(insns, 0x63CB8CAC, 0x63CB8CB4), set())
        self.assertEqual(e2785._unexpected_writers(insns, 0x63CB8CAC, 0x63CB8CB4, ("r0", "r1"), {0x63CB8CB0}), [])

    def _assert_granted(self, run, unit, extent, key):
        self.assertEqual((run["ret"], run["unit"], run["handle"], run["n"], run["extent"]), (0, unit, 0x0403, 1, extent), key)
        self.assertEqual(run["dmm"]["dmm_uipc_SyncRcvMsg"], 1, key)
        self.assertEqual(run["dmm"]["dmm_ctrl_AllocUnitNewHdlr"], 1, key)
        self.assertNotIn("dmm_ctrl_Main", run["dmm"], key)
        self.assertEqual(run["stub_hits"], [], key)
        self.assertLessEqual(set(run["imports"]), e2784.DECLARED_IMPORTS, key)

    def test_control_matches_e2781_and_e0148(self):
        self._assert_granted(self.control, CONTROL[0], CONTROL[3], "0x276")

    def test_units_are_granted(self):
        for unit, (_w, _s, extent, chain) in UNITS.items():
            self._assert_granted(self.runs[unit], unit, extent, hex(unit))
            self.assertEqual(self.runs[unit]["chain"], chain, hex(unit))


if __name__ == "__main__":
    unittest.main()
