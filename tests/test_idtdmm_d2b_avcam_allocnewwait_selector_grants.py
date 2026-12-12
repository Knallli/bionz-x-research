"""D2B: AllocNewWait sites whose unit comes from a small selector function (E2789).

Three av-cam functions call ``0x63d3681a(unit, 0, mode 1, -1, out)`` (AllocNewWait,
E2788) with the unit returned by a selector that reads the camera context:

* ``0x638af810`` -> ``0x638af2d8``: ``0x23e`` when ``[ctx+0x200] == 0x1b``, ``0x236``
  for other values except 9 (9 goes to a ``tbb`` on ``[ctx+0x6fd8]``);
* ``0x638af22c`` -> ``0x638af138``: among others ``0x14c`` when ``[ctx+0x200] == 6``
  and ``[ctx+0x9c4] != 2``, and ``0x23e`` when ``[ctx+0x200] == 0x1b``;
* ``0x638af0c8`` -> ``0x638af08c``: ``0x236``, ``0x50505`` or ``0x5056e``.

Replayed with E2788's declared ``DMM_RECEIVE_LOOP`` contract, ``dmm.ko`` grants
``0x14c`` one extent of ``0x5ff800`` B (its E0884 budget). It queues ``0x236`` and
``0x23e`` without a grant: their E0884 rule mask ``0x303e`` excludes rule 0, the
VM's current rule (E2787). Controls: ``0x50505``, ``0x5056e`` and ``0x1df`` get the
sizes E2779/E2782 recorded through AllocNew.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_allocnewwait_grants as e2788
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

WAIT_WRAPPER = e2788.WAIT_WRAPPER
CALL_ARGS = ("r0", "r1", "r2", "r3")

# site -> (owner, size, selector call, register holding the selector's result, (block start, site), key instructions)
SITES = {
    0x638AF89E: (0x638AF810, 0xFA, (0x638AF840, "#0x638af2d8"), (0x638AF844, "r4"), (0x638AF890, 0x638AF89E),
                 [(0x638AF844, "mov", "r4, r0"), (0x638AF890, "add", "r3, sp, #8"), (0x638AF892, "mov", "r0, r4"),
                  (0x638AF894, "str", "r3, [sp]"), (0x638AF896, "movs", "r1, #0"), (0x638AF898, "movs", "r2, #1"),
                  (0x638AF89A, "mov.w", "r3, #-1")]),
    0x638AF28A: (0x638AF22C, 0xAC, (0x638AF25C, "#0x638af138"), (0x638AF260, "r4"), (0x638AF27C, 0x638AF28A),
                 [(0x638AF260, "mov", "r4, r0"), (0x638AF27C, "add", "r3, sp, #8"), (0x638AF27E, "movs", "r2, #1"),
                  (0x638AF280, "str", "r3, [sp]"), (0x638AF282, "mov", "r0, r4"), (0x638AF284, "movs", "r1, #0"),
                  (0x638AF286, "mov.w", "r3, #-1")]),
    0x638AF0FE: (0x638AF0C8, 0x78, (0x638AF0DE, "#0x638af08c"), (0x638AF0E2, "r0"), (0x638AF0F2, 0x638AF0FE),
                 [(0x638AF0E2, "mov", "r5, r0"), (0x638AF0E4, "cbnz", "r0, #0x638af0f2"), (0x638AF0F2, "add", "r3, sp, #8"),
                  (0x638AF0F4, "movs", "r2, #1"), (0x638AF0F6, "str", "r3, [sp]"), (0x638AF0F8, "movs", "r1, #0"),
                  (0x638AF0FA, "mov.w", "r3, #-1")]),
}
# selector -> (size, [(address, mnemonic, op_str)]) for the returns used here
SELECTORS = {
    0x638AF2D8: (0x90, [(0x638AF2DA, "ldr.w", "r3, [r0, #0x200]"), (0x638AF2E0, "cmp", "r3, #9"),
                        (0x638AF2E4, "beq", "#0x638af2f6"), (0x638AF2E6, "movw", "r2, #0x236"),
                        (0x638AF2EA, "movw", "r0, #0x23e"), (0x638AF2EE, "cmp", "r3, #0x1b"), (0x638AF2F0, "it", "ne"),
                        (0x638AF2F2, "movne", "r0, r2"), (0x638AF2F4, "pop", "{r3, pc}")]),
    0x638AF138: (0xD2, [(0x638AF138, "ldr.w", "r3, [r0, #0x200]"), (0x638AF154, "cmp", "r3, #6"),
                        (0x638AF156, "beq", "#0x638af1e6"), (0x638AF15E, "cmp", "r3, #0x1b"),
                        (0x638AF160, "beq", "#0x638af172"), (0x638AF172, "movw", "r0, #0x23e"),
                        (0x638AF176, "pop", "{r4, pc}"), (0x638AF1E6, "ldr.w", "r0, [r0, #0x9c4]"),
                        (0x638AF1EA, "movw", "r3, #0x236"), (0x638AF1EE, "cmp", "r0, #2"), (0x638AF1F0, "ite", "eq"),
                        (0x638AF1F2, "moveq", "r0, r3"), (0x638AF1F4, "movne.w", "r0, #0x14c"),
                        (0x638AF1F8, "pop", "{r4, pc}")]),
    0x638AF08C: (0x2C, [(0x638AF0A2, "ldr", "r2, [pc, #0x14]"), (0x638AF0A4, "movw", "r0, #0x236"),
                        (0x638AF0A8, "cmp", "r3, #1"), (0x638AF0AA, "it", "eq"), (0x638AF0AC, "moveq", "r0, r2"),
                        (0x638AF0AE, "pop", "{r4, pc}")]),
}
GRANTED = {
    0x14C: ([0x638AF28A], (0x845FF800, 0x5FF800),
            [(0x18A, 0x84000000, 0x5FF800, 0x5FF800, 0x01000002), (0x39, 0x80000000, 0x4000000, 0x3000000, 0x01000002),
             (0x12, 0x0, 0x80000000, 0x40000000, 0x01000002)]),
}
QUEUED = {0x236: [0x638AF89E, 0x638AF28A, 0x638AF0FE], 0x23E: [0x638AF89E, 0x638AF28A]}
CONTROLS = {0x50505: (0x96000000, 0x1800000), 0x5056E: (0x96000000, 0x3000000), 0x1DF: (0x1A000000, 0x3000000)}


def _wait(unit: int, extent_id: int | None = None) -> dict:
    return e2788._replay(WAIT_WRAPPER, (unit, 0, 1, 0xFFFFFFFF), extent_id)


class TestIdtdmmD2bAvcamAllocNewWaitSelectorGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {WAIT_WRAPPER})[WAIT_WRAPPER]
        cls.granted = {u: _wait(u, chain[0][0]) for u, (_s, _g, chain) in GRANTED.items()}
        cls.queued = {u: _wait(u) for u in QUEUED}
        cls.controls = {u: _wait(u) for u in CONTROLS}

    def test_sites_pass_the_selector_result_in_mode_1(self):
        for site, (fn, size, (call_at, selector), (held_at, reg), (lo, _site), keys) in SITES.items():
            key = hex(site)
            self.assertIn(site, self.callers, key)
            insns = e2780._insns(self.img, fn, size)
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in insns}
            self.assertEqual(by_addr[site], ("bl", f"#{WAIT_WRAPPER:#x}"), key)
            self.assertEqual(by_addr[call_at], ("bl", selector), key)
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), (key, hex(addr)))
            self.assertEqual(e2780._entries(insns, lo, site), set(), key)
            setters = {a for a, *_x in keys}
            self.assertEqual(e2785._unexpected_writers(insns, lo, site, CALL_ARGS, setters), [], key)
            # The selector's result is not overwritten between its call and the block.
            start = held_at if reg == "r4" else lo
            self.assertEqual(e2785._unexpected_writers(insns, start + 2, site, (reg,), set()), [], key)

    def test_selector_returns(self):
        for fn, (size, keys) in SELECTORS.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), (hex(fn), hex(addr)))

    def test_0x14c_is_granted(self):
        for unit, (sites, extent, chain) in GRANTED.items():
            run, key = self.granted[unit], hex(unit)
            self.assertTrue(set(sites) <= set(SITES), key)
            e2788.TestIdtdmmD2bAvcamAllocNewWaitGrants._assert_serviced(self, run, key)
            self.assertEqual((run["ret"], run["status"], run["handle"], run["n"]), (0, 0x8001, 0x0403, 1), key)
            self.assertEqual(run["extents"], [extent], key)
            self.assertEqual(run["chain"], chain, key)
            self.assertNotIn("dmm_ctrl_CmdEnqueue", run["dmm"], key)
            self.assertEqual(run["logs"], 0, key)
            self.assertLessEqual(set(run["imports"]), e2788.DECLARED_IMPORTS, key)

    def test_rule_0_masked_units_are_queued(self):
        for unit, run in self.queued.items():
            key = hex(unit)
            e2788.TestIdtdmmD2bAvcamAllocNewWaitGrants._assert_serviced(self, run, key)
            self.assertEqual(run["dmm"]["dmm_ctrl_CmdEnqueue"], 1, key)
            self.assertEqual((run["ret"], run["n"]), (0xFFFFFFFD, 0), key)
            self.assertEqual(set(run["imports"]), e2788.DECLARED_IMPORTS | {"hwtimer_mod_timer"}, key)

    def test_controls_match_allocnew_replays(self):
        for unit, extent in CONTROLS.items():
            run, key = self.controls[unit], hex(unit)
            e2788.TestIdtdmmD2bAvcamAllocNewWaitGrants._assert_serviced(self, run, key)
            self.assertEqual((run["ret"], run["n"], run["extents"]), (0, 1, [extent]), key)


if __name__ == "__main__":
    unittest.main()
