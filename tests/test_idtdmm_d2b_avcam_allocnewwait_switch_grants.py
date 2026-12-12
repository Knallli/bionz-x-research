"""D2B: the av-cam AllocNewWait switch in 0x638c1a4c and its six units (E2790).

``0x638c1a4c`` reads ``v = [r4+0x6368]`` and switches on ``v - 1`` with a ``tbb``.
Every case sets ``r1`` to a unit and reaches one join block, which calls
``0x638e7830(ctx, r1, mode 1, out)`` -> AllocNewWait (E2788):

======  =====================================================  ======
``v``   case                                                   unit
======  =====================================================  ======
1       ``0x638c1b04``                                          0x270
2       ``0x638c1b0a``                                          0x2e1
3       ``0x638c1a84``                                          0x326
4       ``0x638c1a8a``: ``[r3+0x64]`` 0 -> 0x33d, 1 -> 0x33e    -
5       ``0x638c1ad2``: ``[r3+0x64]`` 0 -> 0x345, 1 -> 0x3cb    -
6       ``0x638c1af0``                                          0x3a7
======  =====================================================  ======

``0x345`` and ``0x3cb`` are not D2B items. Replayed with E2788's declared
``DMM_RECEIVE_LOOP`` contract, ``dmm.ko`` grants each of the six D2B units one
extent, of exactly the size E0884 decoded as its budget.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_allocnewwait_grants as e2788
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

CTX_WRAPPER = e2788.CTX_WRAPPER
OWNER, OWNER_SIZE = 0x638C1A4C, 0x46C
TBB, TABLE = 0x638C1A7A, 0x638C1A7E
JOIN, SITE = 0x638C1B14, 0x638C1B1A
CASE_TARGETS = [0x638C1B04, 0x638C1B0A, 0x638C1A84, 0x638C1A8A, 0x638C1AD2, 0x638C1AF0]   # v = 1..6
SWITCH_KEYS = [(0x638C1A6E, "add.w", "r3, r4, #0x6300"), (0x638C1A72, "ldr", "r6, [r3, #0x68]"),
               (0x638C1A74, "subs", "r2, r6, #1"), (0x638C1A76, "cmp", "r2, #5"), (0x638C1A78, "bhi", "#0x638c1af6"),
               (TBB, "tbb", "[pc, r2]")]
JOIN_KEYS = [(0x638C1B14, "add", "r0, sp, #0x40"), (0x638C1B16, "movs", "r2, #1"), (0x638C1B18, "add", "r3, sp, #0x1e8"),
             (SITE, "bl", "#0x638e7830")]
# unit -> (case path [(address, mnemonic, op_str)] ending at the unit setter and its jump to the join,
#          grant (PA, size), E0884 budget in bytes, run-time chain (id, base, offset, size, attribute))
DDR_A = [(0x30, 0x0A000000, 0x0, 0x3000000, 0x01000001), (0x2E, 0x0A000000, 0x0, 0x6000000, 0x01000001),
         (0x0F, 0x0, 0x0A000000, 0x6000000, 0x01000001)]
UNITS = {
    0x270: ([(0x638C1B04, "mov.w", "r1, #0x270"), (0x638C1B08, "b", "#0x638c1b14")], (0x0A000000, 0x357000), 3502080,
            [(0x32A, 0x0A000000, 0x0, 0x357000, 0x01000001), *DDR_A]),
    0x2E1: ([(0x638C1B0A, "movw", "r1, #0x2e1"), (0x638C1B0E, "b", "#0x638c1b14")], (0x0A000000, 0x4623000), 73543680,
            [(0x400, 0x0A000000, 0x0, 0x4623000, 0x01000001), (0x3, 0x0A000000, 0x0, 0x6000000, 0x01000001), *DDR_A[1:]]),
    0x326: ([(0x638C1A84, "movw", "r1, #0x326"), (0x638C1A88, "b", "#0x638c1b14")], (0x0A000000, 0x6E400), 451584,
            [(0x463, 0x0A000000, 0x0, 0x6E400, 0x01000001), *DDR_A]),
    0x33D: ([(0x638C1A8A, "ldr", "r3, [r3, #0x64]"), (0x638C1A8C, "cbz", "r3, #0x638c1a94"),
             (0x638C1A98, "movw", "r1, #0x33d"), (0x638C1AAA, "b", "#0x638c1b14")], (0x0A000000, 0x295800), 2709504,
            [(0x47B, 0x0A000000, 0x0, 0x295800, 0x01000001), (0x2, 0x0A000000, 0x0, 0x3000000, 0x01000001), *DDR_A]),
    0x33E: ([(0x638C1A8A, "ldr", "r3, [r3, #0x64]"), (0x638C1A8E, "cmp", "r3, #1"), (0x638C1A90, "bne", "#0x638c1ac4"),
             (0x638C1A92, "b", "#0x638c1aac"), (0x638C1AB2, "movw", "r1, #0x33e"), (0x638C1AC2, "b", "#0x638c1b14")],
            (0x0A000000, 0x295800), 2709504,
            [(0x47C, 0x0A000000, 0x0, 0x295800, 0x01000001), (0x2, 0x0A000000, 0x0, 0x3000000, 0x01000001), *DDR_A]),
    0x3A7: ([(0x638C1AF0, "movw", "r1, #0x3a7"), (0x638C1AF4, "b", "#0x638c1b14")], (0x0A000000, 0x6AE00), 437760,
            [(0x4EF, 0x0A000000, 0x0, 0x6AE00, 0x01000001), *DDR_A]),
}
# Case blocks: [start, end) of straight-line code that leads to the join; r1 is written only by the setter.
CASE_BLOCKS = {0x270: (0x638C1B04, 0x638C1B0A), 0x2E1: (0x638C1B0A, 0x638C1B10), 0x326: (0x638C1A84, 0x638C1A8A),
               0x33D: (0x638C1A94, 0x638C1AAC), 0x33E: (0x638C1AAC, 0x638C1AC4), 0x3A7: (0x638C1AF0, 0x638C1AF6)}


class TestIdtdmmD2bAvcamAllocNewWaitSwitchGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {CTX_WRAPPER})[CTX_WRAPPER]
        cls.insns = e2780._insns(cls.img, OWNER, OWNER_SIZE)
        cls.by_addr = {i.address: (i.mnemonic, i.op_str) for i in cls.insns}
        cls.runs = {u: e2788._replay(CTX_WRAPPER, (u, 1), chain[0][0]) for u, (*_x, chain) in UNITS.items()}

    def test_switch_table(self):
        for addr, mnemonic, op_str in SWITCH_KEYS:
            self.assertEqual(self.by_addr[addr], (mnemonic, op_str), hex(addr))
        table = self.img[TABLE - s2d.ORIL_BASE:TABLE - s2d.ORIL_BASE + 6]
        self.assertEqual([TABLE + 2 * b for b in table], CASE_TARGETS)

    def test_cases_reach_the_join_with_the_unit_in_r1(self):
        for addr, mnemonic, op_str in JOIN_KEYS:
            self.assertEqual(self.by_addr[addr], (mnemonic, op_str), hex(addr))
        self.assertIn(SITE, self.callers)
        self.assertEqual(e2780._entries(self.insns, JOIN, SITE), set())
        # The join writes r0, r2 and r3 only with its setters and leaves r1 alone.
        self.assertEqual(e2785._unexpected_writers(self.insns, JOIN, SITE, ("r0", "r1", "r2", "r3"),
                                                   {0x638C1B14, 0x638C1B16, 0x638C1B18}), [])
        for unit, (path, *_r) in UNITS.items():
            for addr, mnemonic, op_str in path:
                self.assertEqual(self.by_addr[addr], (mnemonic, op_str), (hex(unit), hex(addr)))
            setter = next(a for a, m, o in path if o.startswith("r1, #"))
            lo, hi = CASE_BLOCKS[unit]
            self.assertEqual(e2785._unexpected_writers(self.insns, lo, hi, ("r1",), {setter}), [], hex(unit))
            self.assertEqual(e2780._entries(self.insns, setter, hi - 2), set(), hex(unit))
        self.assertEqual(set(CASE_TARGETS) & {CASE_BLOCKS[u][0] for u in (0x270, 0x2E1, 0x326, 0x3A7)},
                         {0x638C1B04, 0x638C1B0A, 0x638C1A84, 0x638C1AF0})

    def test_writer_check_control(self):
        lo, hi = CASE_BLOCKS[0x33E]
        self.assertEqual(e2785._unexpected_writers(self.insns, lo, hi, ("r1",), set()), [0x638C1AB2])

    def test_granted_units_match_e0884_budgets(self):
        for unit, (_path, extent, budget, chain) in UNITS.items():
            run, key = self.runs[unit], hex(unit)
            e2788.TestIdtdmmD2bAvcamAllocNewWaitGrants._assert_serviced(self, run, key)
            self.assertEqual((run["ret"], run["status"], run["handle"], run["n"]), (0, 0x8001, 0x0403, 1), key)
            self.assertEqual(run["extents"], [extent], key)
            self.assertEqual(extent[1], budget, key)
            self.assertEqual(run["chain"], chain, key)
            self.assertNotIn("dmm_ctrl_CmdEnqueue", run["dmm"], key)
            self.assertEqual(run["logs"], 0, key)
            self.assertLessEqual(set(run["imports"]), e2788.DECLARED_IMPORTS, key)


if __name__ == "__main__":
    unittest.main()
