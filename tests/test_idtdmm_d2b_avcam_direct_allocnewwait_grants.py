"""D2B: two direct AllocNewWait call sites (E2802).

``0x6395a9b2`` (in ``0x6395a990``) and ``0x63afc0a2`` (in ``0x63afc08c``) call AllocNewWait
``0x63940dc8`` directly with ``(unit, 0, mode 1, -1, [sp] = out, [sp+4] = rule 5)``: the arguments
``0x63d3681a`` forwards to it (E2788). They are replayed through ``0x63d3681a`` with E2788's declared
``DMM_RECEIVE_LOOP`` contract.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_allocnewwait_grants as e2788
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

WAIT = 0x63940DC8
ARGS = ("r0", "r1", "r2", "r3")

# unit -> (owner, size, block start, site, key instructions (None: a literal-pool load of the unit), grant, chain)
UNITS = {
    0x278: (0x6395A990, 0x30, 0x6395A99E, 0x6395A9B2,
            [(0x6395A99E, "add", "r3, sp, #8"), (0x6395A9A0, "mov.w", "r0, #0x278"), (0x6395A9A4, "str", "r3, [sp]"),
             (0x6395A9A6, "movs", "r1, #0"), (0x6395A9A8, "movs", "r2, #1"), (0x6395A9AA, "mov.w", "r3, #-1"),
             (0x6395A9AE, "movs", "r4, #5"), (0x6395A9B0, "str", "r4, [sp, #4]")],
            (0x09940000, 0x25800),
            [(0x336, 0x09916000, 0x2A000, 0x25800, 0x01000001), (0x1B, 0x0, 0x09916000, 0x1EA000, 0x01000001)]),
    0x174F60: (0x63AFC08C, 0x1C, 0x63AFC090, 0x63AFC0A2,
               [(0x63AFC090, "add", "r3, sp, #8"), (0x63AFC094, "str", "r3, [sp]"), (0x63AFC096, "movs", "r3, #5"),
                (0x63AFC098, "ldr", None), (0x63AFC09A, "movs", "r1, #0"), (0x63AFC09C, "str", "r3, [sp, #4]"),
                (0x63AFC09E, "movs", "r2, #1"), (0x63AFC0A0, "subs", "r3, #6")],
               (0x16115C80, 0x400),
               [(0x130, 0x14000000, 0x2115C80, 0x400, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
}
SETTERS = {0x278: {0x6395A9A0, 0x6395A9A6, 0x6395A9A8, 0x6395A9AA},
           0x174F60: {0x63AFC098, 0x63AFC09A, 0x63AFC09E, 0x63AFC0A0}}


class TestIdtdmmD2bAvcamDirectAllocNewWaitGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {WAIT})[WAIT]
        cls.runs = {u: e2788._replay(e2788.WAIT_WRAPPER, (u, 0, 1, 0xFFFFFFFF), chain[0][0])
                    for u, (*_x, chain) in UNITS.items()}

    def test_sites(self):
        for unit, (fn, size, lo, site, keys, _g, _c) in UNITS.items():
            key = hex(unit)
            self.assertIn(site, self.callers, key)
            insns = e2780._insns(self.img, fn, size)
            by_addr = {i.address: i for i in insns}
            self.assertEqual((by_addr[site].mnemonic, by_addr[site].op_str), ("bl", f"#{WAIT:#x}"), key)
            for addr, mnemonic, op_str in keys:
                insn = by_addr[addr]
                if op_str is None:
                    self.assertTrue(insn.op_str.startswith("r0, [pc, #"), key)
                    lit = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
                    self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], unit, key)
                else:
                    self.assertEqual((insn.mnemonic, insn.op_str), (mnemonic, op_str), (key, hex(addr)))
            self.assertEqual(e2780._entries(insns, lo, site), set(), key)
            self.assertEqual(e2785._unexpected_writers(insns, lo, site, ARGS, SETTERS[unit]), [], key)

    def test_wait_wrapper_forwards_the_same_arguments(self):
        by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, e2788.WAIT_WRAPPER, 0x62)}
        for addr, mnemonic, op_str in e2788.FORWARDING[e2788.WAIT_WRAPPER][1]:
            self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))

    def test_grants(self):
        for unit, (*_x, extent, chain) in UNITS.items():
            run, key = self.runs[unit], hex(unit)
            e2788.TestIdtdmmD2bAvcamAllocNewWaitGrants._assert_serviced(self, run, key)
            self.assertEqual((run["ret"], run["status"], run["handle"], run["n"]), (0, 0x8001, 0x0403, 1), key)
            self.assertEqual(run["extents"], [extent], key)
            self.assertEqual(run["chain"], chain, key)


if __name__ == "__main__":
    unittest.main()
