"""D2B: seven av-cam wrapper requests whose unit is a PC-relative literal (E2786).

E2784 and E2785 replayed units requested through the C++ ``AllocNew`` wrapper
``0x63940be4`` with the unit in a ``movw``/``mov.w`` immediate. A scan of the
wrapper's direct call sites for a unit loaded by ``ldr r1, [pc, #imm]`` finds
seven more D2B units that were still ``DECOMPILED`` and whose other arguments
are fixed in the same block:

* ``0x32217``, ``0x25416`` (function ``0x63765450``) and ``0x80024a67``
  (``0x63769ff8``): count, flag 0 (``movs r3, #5; str r3, [sp]; subs r3, #5``)
  and rule 5, all constants.
* ``0xe1800`` (two sites, ``0x638a9310`` and ``0x638a9440``): count 1, rule 5,
  and flag ``0xffffffff`` (``movs r3, #5; str r3, [sp]; subs r3, #6``).
* ``0x20500`` (``0x63ac8e60``): flag ``r3 = r0``, the result of
  ``bl 0x63d405b4`` proven 0 by ``cbnz r0``; count ``r2 = 5 - 4 = 1``.
* ``0x20600`` (``0x63b3aa14``) and ``0x80020500`` (``0x63b3ab10``): flag
  ``r3 = r7`` / ``r6``, a global proven 0 by ``cbnz``.

Left out: unit ``0x20221d`` (sites ``0x6390ec76``, ``0x6391195a``), whose count
and rule come from registers set further back in two very large functions.

For each block the test checks the key instructions, the literal word, the
E2780 branch-entry scan and E2785's writer check, then replays the request
through the wrapper (E2784) and records ``dmm.ko``'s run-time extent chain
(E2783).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_wrapper_grants as e2784
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

WRAPPER = e2784.WRAPPER
R123 = ("r1", "r2", "r3")

# unit -> sites [(owner fn, fn size, (block start, site), allowed entries, watched registers,
#                 unit literal load address, key instructions)],
#         (count, flag, rule), first extent (PA, size), run-time chain (id, base, offset, size, attribute)
UNITS = {
    0x32217: ([(0x63765450, 0x108, (0x63765452, 0x63765462), set(), R123, 0x6376545E,
                [(0x63765452, "movs", "r3, #5"), (0x63765456, "movs", "r2, #1"), (0x63765458, "str", "r3, [sp]"),
                 (0x6376545A, "subs", "r3, #5")])],
              (1, 0, 5), (0x167BE000, 0x54C),
              [(0x125, 0x14000000, 0x27BE000, 0x54C, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x25416: ([(0x63765450, 0x108, (0x637654B2, 0x637654C0), set(), R123, 0x637654B2,
                [(0x637654B8, "movs", "r3, #5"), (0x637654BA, "movs", "r2, #1"), (0x637654BC, "str", "r3, [sp]"),
                 (0x637654BE, "subs", "r3, #5")])],
              (1, 0, 5), (0x167BB800, 0x2800),
              [(0x13E, 0x14000000, 0x27BB800, 0x2800, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x80024A67: ([(0x63769FF8, 0x70, (0x63769FFA, 0x6376A00A), set(), R123, 0x6376A006,
                   [(0x63769FFA, "movs", "r3, #5"), (0x63769FFE, "movs", "r2, #0x11"), (0x6376A000, "str", "r3, [sp]"),
                    (0x6376A002, "subs", "r3, #5")])],
                 (0x11, 0, 5), (0xFE3D0000, 0x9C4),
                 [(0x06D, 0xFE000000, 0x3D0000, 0x9C4, 0x01010000), (0x025, 0xFE000000, 0x0, 0x3D2000, 0x01010000),
                  (0x00C, 0x0, 0xFE000000, 0x600000, 0x01010000)]),
    0xE1800: ([(0x638A9310, 0x130, (0x638A931C, 0x638A9328), set(), R123, 0x638A9322,
                [(0x638A931C, "movs", "r3, #5"), (0x638A9320, "str", "r3, [sp]"), (0x638A9324, "movs", "r2, #1"),
                 (0x638A9326, "subs", "r3, #6")]),
               (0x638A9440, 0x154, (0x638A944E, 0x638A945A), set(), R123, 0x638A9456,
                [(0x638A944E, "movs", "r3, #5"), (0x638A9452, "str", "r3, [sp]"), (0x638A9454, "movs", "r2, #1"),
                 (0x638A9458, "subs", "r3, #6")])],
              (1, 0xFFFFFFFF, 5), (0x10992300, 0x100),
              [(0x0E3, 0x10992300, 0x0, 0x100, 0x01000001), (0x236, 0x10000000, 0x992300, 0x800, 0x01000001),
               (0x01D, 0x0, 0x10000000, 0x4000000, 0x01000001)]),
    0x20500: ([(0x63AC8E60, 0xA0, (0x63AC8E92, 0x63AC8EA4), set(), R123, 0x63AC8EA2,
                [(0x63AC8E92, "bl", "#0x63d405b4"), (0x63AC8E96, "mov", "r3, r0"), (0x63AC8E98, "cbnz", "r0, #0x63ac8ecc"),
                 (0x63AC8E9A, "movs", "r2, #5"), (0x63AC8E9E, "str", "r2, [sp]"), (0x63AC8EA0, "subs", "r2, #4")])],
              (1, 0, 5), (0x187D2E00, 0x2F000),
              [(0x06A, 0x14000000, 0x47D2E00, 0x2F000, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x20600: ([(0x63B3AA14, 0x7E, (0x63B3AA1E, 0x63B3AA32), set(), R123 + ("r7",), 0x63B3AA26,
                [(0x63B3AA1E, "ldr", "r7, [r5]"), (0x63B3AA20, "cbnz", "r7, #0x63b3aa66"), (0x63B3AA24, "movs", "r3, #5"),
                 (0x63B3AA28, "movs", "r2, #1"), (0x63B3AA2C, "str", "r3, [sp]"), (0x63B3AA30, "mov", "r3, r7")])],
              (1, 0, 5), (0x16796000, 0x25800),
              [(0x069, 0x14000000, 0x2796000, 0x25800, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x80020500: ([(0x63B3AB10, 0x80, (0x63B3AB16, 0x63B3AB2A), set(), R123 + ("r6",), 0x63B3AB1E,
                   [(0x63B3AB16, "ldr", "r6, [r5]"), (0x63B3AB18, "cbnz", "r6, #0x63b3ab6c"),
                    (0x63B3AB1C, "movs", "r3, #5"), (0x63B3AB20, "movs", "r2, #1"), (0x63B3AB24, "str", "r3, [sp]"),
                    (0x63B3AB28, "mov", "r3, r6")])],
                 (1, 0, 5), (0xFE413E80, 0x5E000),
                 [(0x06B, 0xFE3D2000, 0x41E80, 0x5E000, 0x01010000), (0x026, 0xFE000000, 0x3D2000, 0xFB900, 0x01010000),
                  (0x00C, 0x0, 0xFE000000, 0x600000, 0x01010000)]),
}


def _literal(img: bytes, insn) -> int:
    """The word loaded by a Thumb ``ldr rX, [pc, #imm]``."""
    lit = ((insn.address + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
    return struct.unpack_from("<I", img, lit - s2d.ORIL_BASE)[0]


class TestIdtdmmD2bAvcamWrapperLiteralGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {WRAPPER})[WRAPPER]
        cls.runs = {unit: e2784._replay(unit, *args, chain[0][0]) for unit, (_s, args, _g, chain) in UNITS.items()}

    def test_site_blocks_fix_the_arguments(self):
        for unit, (sites, *_rest) in UNITS.items():
            for fn, size, (lo, site), entries, watched, ldr_at, keys in sites:
                key = (hex(unit), hex(site))
                self.assertIn(site, self.callers, key)
                insns = e2780._insns(self.img, fn, size)
                by_addr = {i.address: i for i in insns}
                self.assertEqual((by_addr[site].mnemonic, by_addr[site].op_str), ("bl", "#0x63940be4"), key)
                for addr, mnemonic, op_str in keys:
                    self.assertEqual((by_addr[addr].mnemonic, by_addr[addr].op_str), (mnemonic, op_str), (key, hex(addr)))
                ldr = by_addr[ldr_at]
                self.assertEqual(ldr.mnemonic, "ldr", key)
                self.assertTrue(ldr.op_str.startswith("r1, [pc, #"), key)
                self.assertEqual(_literal(self.img, ldr), unit, key)
                self.assertEqual(e2780._entries(insns, lo, site), entries, key)
                setters = {addr for addr, *_x in keys} | {ldr_at}
                self.assertEqual(e2785._unexpected_writers(insns, lo, site, watched, setters), [], key)

    def test_writer_check_control(self):
        fn, size, (lo, site), _e, watched, ldr_at, keys = UNITS[0x20600][0][0]
        insns = e2780._insns(self.img, fn, size)
        setters = ({addr for addr, *_x in keys} | {ldr_at}) - {0x63B3AA30}
        self.assertEqual(e2785._unexpected_writers(insns, lo, site, watched, setters), [0x63B3AA30])

    def test_dmm_ko_grants_through_the_wrapper(self):
        for unit, (_sites, (count, flag, _rule), extent, _chain) in UNITS.items():
            run = self.runs[unit]
            key = hex(unit)
            self.assertEqual(run["ret"], 0, key)
            self.assertEqual(run["allocnew"], [(unit, count, flag, e2784.WRAPPER_ALLOCNEW_SITE)], key)
            self.assertEqual((run["handle"], run["unit"], run["n"], run["extent"]), (0x0403, unit, 1, extent), key)
            self.assertEqual(run["logs"], [], key)
            self.assertEqual(run["stub_hits"], [], key)
            self.assertLessEqual(set(run["imports"]), e2784.DECLARED_IMPORTS, key)
            self.assertEqual(run["imports"]["_raw_spin_lock"], run["imports"]["_raw_spin_unlock"], key)

    def test_granted_extent_chain_to_root(self):
        for unit, (*_head, chain) in UNITS.items():
            self.assertEqual(self.runs[unit]["chain"], chain, hex(unit))


if __name__ == "__main__":
    unittest.main()
