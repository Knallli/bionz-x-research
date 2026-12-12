"""D2B: mode-0 AllocNewWait units chosen by selectors or a table, opened (E2792).

E2791 showed that a mode-0 AllocNewWait request gets a handle, and that Open
(opcode 5) of the handle places the memory. This record covers three more
mode-0 request sites whose unit is not a constant at the call:

* ``0x638af55c`` in ``0x638af49c``: ``r0`` = the return of selector ``0x638af368``
  (``0x12d`` if ``[ctx+0x6fc4] == 3``, else ``0x132``, on the path through its
  ``0x638af3b6`` block), reached on two paths, both with ``r1 = r2 = 0``.
* ``0x638af7b0`` in ``0x638af6d2``: ``r5`` = the unit chosen by the argument ``r1``:
  ``0xd`` -> selector ``0x638af674`` (``0x144`` if ``[ctx+0x200] == 7``, ``0x224`` if
  ``[ctx+0x38] == 2``, else ``0x50d16``); ``0xe`` -> selector ``0x638af698`` (``0x133``,
  ``0x170d0b``, ``0x223`` or ``0x50d17``). ``r1 = r2 = 0``.
* ``0x639ae0c4``, E2772's table-index sink: ``r0`` = ``[0x63e220dc + 4 * r1]``, then
  ``0x63940dc8(unit, 0, 0, -1, out, 5)``; its two callers pass ``r1 = 1``, so the
  unit is ``0x209``.

Replayed with E2788's declared ``DMM_RECEIVE_LOOP`` and E2791's Open, each of the
eight units opens with one extent. The same switch also requests ``0x2b7``,
``0x196`` and ``0x155`` (arguments ``0x17``, ``0x22``, ``0x31``); ``dmm.ko`` queues
those on the VM's rule 0, so they are not promoted here.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_mode0_open_grants as e2791
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

WAIT_WRAPPER, ALLOCNEWWAIT = 0x63D3681A, 0x63940DC8
ARGS = ("r0", "r1", "r2", "r3")

# (function, size, [(address, mnemonic, op_str)])
CHECKS = {
    "site_0x638af55c": (0x638AF49C, 0x236, [
        (0x638AF504, "bl", "#0x638af368"), (0x638AF512, "mov", "r8, r0"),
        (0x638AF522, "cbnz", "r5, #0x638af52c"), (0x638AF526, "mov", "r1, r5"), (0x638AF528, "mov", "r2, r5"),
        (0x638AF52A, "b", "#0x638af558"),
        (0x638AF54E, "movs", "r1, #0"), (0x638AF550, "mov", "r0, r8"), (0x638AF552, "mov", "r2, r1"),
        (0x638AF554, "add", "r3, sp, #8"), (0x638AF558, "mov.w", "r3, #-1"), (0x638AF55C, "bl", "#0x63d3681a")]),
    "site_0x638af7b0": (0x638AF6D2, 0x13E, [
        (0x638AF6F2, "cmp", "r1, #0xd"), (0x638AF6F4, "beq", "#0x638af716"), (0x638AF6F6, "cmp", "r1, #0xe"),
        (0x638AF716, "bl", "#0x638af674"), (0x638AF71E, "mov", "r5, r0"), (0x638AF724, "b", "#0x638af784"),
        (0x638AF726, "bl", "#0x638af698"), (0x638AF732, "mov", "r5, r0"),
        (0x638AF7A2, "movs", "r1, #0"), (0x638AF7A4, "add", "r3, sp, #8"), (0x638AF7A6, "mov", "r0, r5"),
        (0x638AF7AA, "mov", "r2, r1"), (0x638AF7AC, "mov.w", "r3, #-1"), (0x638AF7B0, "bl", "#0x63d3681a")]),
    "sink_0x639ae0c4": (0x639AE0C4, 0x24, [
        (0x639AE0CE, "ldr.w", "r0, [r3, r1, lsl #2]"), (0x639AE0D2, "movs", "r1, #0"), (0x639AE0D6, "mov.w", "r3, #-1"),
        (0x639AE0DE, "movs", "r2, #5"), (0x639AE0E0, "str", "r2, [sp, #4]"), (0x639AE0E2, "mov", "r2, r1"),
        (0x639AE0E4, "bl", "#0x63940dc8")]),
    "selector_0x638af368": (0x638AF368, 0x82, [
        (0x638AF3BA, "movw", "r3, #0x12d"), (0x638AF3BE, "ldr.w", "r0, [r0, #0xc4]"), (0x638AF3C2, "cmp", "r0, #3"),
        (0x638AF3C4, "ite", "eq"), (0x638AF3C6, "moveq", "r0, r3"), (0x638AF3C8, "movne.w", "r0, #0x132"),
        (0x638AF3CC, "pop", "{r3, pc}")]),
    "selector_0x638af674": (0x638AF674, 0x1E, [
        (0x638AF674, "ldr.w", "r3, [r0, #0x200]"), (0x638AF678, "cmp", "r3, #7"), (0x638AF67A, "beq", "#0x638af68c"),
        (0x638AF680, "cmp", "r0, #2"), (0x638AF682, "ite", "ne"), (0x638AF684, "movne", "r0, r3"),
        (0x638AF686, "moveq.w", "r0, #0x224"), (0x638AF68C, "mov.w", "r0, #0x144")]),
    "selector_0x638af698": (0x638AF698, 0x2A, [
        (0x638AF69C, "cmp", "r3, #7"), (0x638AF6A6, "movw", "r0, #0x133"), (0x638AF6AE, "movw", "r3, #0x223"),
        (0x638AF6B4, "cmp", "r0, #2"), (0x638AF6B6, "ite", "ne"), (0x638AF6BA, "moveq", "r0, r3")]),
    "caller_0x639a78b8": (0x639A7818, 0x1B0, [(0x639A78B2, "movs", "r1, #1"), (0x639A78B8, "bl", "#0x639ae0c4")]),
    "caller_0x639a7a0a": (0x639A79C8, 0x1BC, [(0x639A7A04, "movs", "r1, #1"), (0x639A7A0A, "bl", "#0x639ae0c4")]),
}
LITERALS = {0x638AF67E: 0x50D16, 0x638AF6B2: 0x50D17}   # ldr rX, [pc, #imm] in the selectors
TABLE = 0x63E220DC

# unit -> Open grant (PA, size)
UNITS = {
    0x12D: (0x1A000000, 0x4A9C00), 0x132: (0x24000000, 0x2BF4000),
    0x144: (0x1A000000, 0x1194D00), 0x224: (0x1A000000, 0x1800000), 0x50D16: (0x1A000000, 0xC00000),
    0x133: (0x1A000000, 0x1195000), 0x223: (0x1A000000, 0x1800000),
    0x209: (0x3E79A400, 0xA0000),
}
QUEUED = (0x2B7, 0x196, 0x155)


class TestIdtdmmD2bAvcamMode0SelectorOpenGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {WAIT_WRAPPER, ALLOCNEWWAIT, 0x639AE0C4})
        cls.insns = {name: e2780._insns(cls.img, fn, size) for name, (fn, size, _k) in CHECKS.items()}
        cls.runs = {unit: e2791._alloc_then_open(unit) for unit in (*UNITS, *QUEUED)}

    def test_key_instructions(self):
        for name, (_fn, _size, keys) in CHECKS.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in self.insns[name]}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), (name, hex(addr)))
        for addr, value in LITERALS.items():
            insn = next(i for name in ("selector_0x638af674", "selector_0x638af698") for i in self.insns[name]
                        if i.address == addr)
            lit = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
            self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], value, hex(addr))
        self.assertEqual(struct.unpack_from("<2I", self.img, TABLE - s2d.ORIL_BASE), (0x207, 0x209))
        for site, target in ((0x638AF55C, WAIT_WRAPPER), (0x638AF7B0, WAIT_WRAPPER), (0x639AE0E4, ALLOCNEWWAIT),
                             (0x639A78B8, 0x639AE0C4), (0x639A7A0A, 0x639AE0C4)):
            self.assertIn(site, self.callers[target], hex(site))

    def test_dataflow_to_the_calls(self):
        a = self.insns["site_0x638af55c"]
        # The selector result stays in r0 to 0x638af52a and in r8 to 0x638af550. The r0 load at
        # 0x638af51e is on the [ctx+0x6c44] == 1 path, which branches to the share call instead.
        by_addr = {i.address: (i.mnemonic, i.op_str) for i in a}
        self.assertEqual(by_addr[0x638AF514], ("bne", "#0x638af522"))
        self.assertEqual(by_addr[0x638AF520], ("b", "#0x638af546"))
        self.assertEqual(by_addr[0x638AF548], ("bl", "#0x63d36734"))
        self.assertEqual(e2785._unexpected_writers(a, 0x638AF508, 0x638AF516, ("r0",), set()), [])
        self.assertEqual(e2785._unexpected_writers(a, 0x638AF522, 0x638AF52C, ("r0",), set()), [])
        self.assertEqual(e2785._unexpected_writers(a, 0x638AF514, 0x638AF550, ("r8",), set()), [])
        self.assertEqual(e2780._entries(a, 0x638AF54E, 0x638AF55C), {(0x638AF52A, 0x638AF558)})
        self.assertEqual(e2785._unexpected_writers(a, 0x638AF54E, 0x638AF55C, ARGS,
                                                   {0x638AF54E, 0x638AF550, 0x638AF552, 0x638AF554, 0x638AF558}), [])
        b = self.insns["site_0x638af7b0"]
        # r5 keeps the selector result from each case to the call.
        for lo, hi in ((0x638AF720, 0x638AF726), (0x638AF734, 0x638AF754), (0x638AF784, 0x638AF7A6)):
            self.assertEqual(e2785._unexpected_writers(b, lo, hi, ("r5",), set()), [], hex(lo))
        self.assertEqual(e2780._entries(b, 0x638AF7A2, 0x638AF7B0), set())
        self.assertEqual(e2785._unexpected_writers(b, 0x638AF7A2, 0x638AF7B0, ARGS,
                                                   {0x638AF7A2, 0x638AF7A4, 0x638AF7A6, 0x638AF7AA, 0x638AF7AC}), [])
        c = self.insns["sink_0x639ae0c4"]
        self.assertEqual(e2780._entries(c, 0x639AE0C4, 0x639AE0E4), set())
        self.assertEqual(e2785._unexpected_writers(c, 0x639AE0CE, 0x639AE0E4, ARGS,
                                                   {0x639AE0CE, 0x639AE0D2, 0x639AE0D6, 0x639AE0E2}), [])

    def test_units_open_with_one_extent(self):
        for unit, extent in UNITS.items():
            e2791.TestIdtdmmD2bAvcamMode0OpenGrants._assert_opened(self, self.runs[unit], extent, hex(unit))

    def test_rule_gated_cases_are_queued(self):
        for unit in QUEUED:
            alloc = self.runs[unit]["alloc"]
            self.assertEqual((alloc["ret"], alloc["handle"], alloc["n"]), (0xFFFFFFFD, 0, 0), hex(unit))
            self.assertEqual(alloc["dmm"]["dmm_ctrl_CmdEnqueue"], 1, hex(unit))


if __name__ == "__main__":
    unittest.main()
