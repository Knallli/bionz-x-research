"""D2B: three av-cam wrapper requests whose register argument is fixed in the same function (E2785).

E2784 replayed nine units requested through the C++ ``AllocNew`` wrapper
``0x63940be4`` whose arguments are all set just before the call. It left three
sites out because one argument is a register: ``0x323`` (rule ``r7``), ``0x2b2``
and ``0x348`` (flag ``r3 = r4``). In each case the register is fixed earlier in
the same function:

* ``0x323`` (function ``0x6377395c``): ``movs r7, #5`` at ``0x637739e0`` sets
  the rule before the first call at ``0x637739f6``. The second call at
  ``0x63773a0a`` is a retry after that call fails (``cbz r0`` skips it on
  success), with the same arguments. ``r7`` survives the first call: the
  wrapper body (``0x63940be4..0x63940c4a``, checked here) never writes it, and
  its callees ``AllocNew`` and the log routine are assumed to follow AAPCS,
  under which ``r7`` is callee-saved.
* ``0x2b2`` (function ``0x63b3ab90``): ``r4`` is loaded from a global and
  ``cmp r4, #0; bne`` leaves only ``r4 == 0`` on the fall-through.
* ``0x348`` (function ``0x63b3aa92``): ``r4`` is loaded from a global and
  ``cbnz r4`` leaves only ``r4 == 0``.

For each block the test checks the key instructions, the E2780 branch-entry
scan and that nothing else in the block writes the argument registers, then
replays the request through the wrapper (E2784's replay, zeroed scratch
``this``) and records ``dmm.ko``'s run-time extent chain (E2783).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_wrapper_grants as e2784

WRAPPER = e2784.WRAPPER
WRAPPER_SIZE = 0x6C            # wrapper body 0x63940be4..0x63940c4f (local index), returns at 0x63940c4a
ALLOCNEW = e2784.ALLOCNEW
# Instructions that do not write their first operand.
NON_WRITERS = ("cmp", "cbz", "cbnz", "str", "strh", "strb", "bl", "b", "bne", "beq", "tst")

# unit -> sites [(owner fn, fn size, (block start, site), allowed entries, watched registers, key instructions)],
#         (count, flag, rule), first extent (PA, size), run-time chain (id, base, offset, size, attribute)
UNITS = {
    0x323: ([(0x6377395C, 0x144, (0x637739D8, 0x637739F6), set(), ("r1", "r2", "r3", "r7"),
              [(0x637739DA, "movw", "r1, #0x323"), (0x637739E0, "movs", "r7, #5"), (0x637739F0, "movs", "r2, #0x11"),
               (0x637739F2, "movs", "r3, #0"), (0x637739F4, "str", "r7, [sp]")]),
             # Retry: only after the first call returns non-zero.
             (0x6377395C, 0x144, (0x637739FA, 0x63773A0A), set(), ("r1", "r2", "r3", "r7"),
              [(0x637739FA, "mov", "r6, r0"), (0x637739FC, "cbz", "r0, #0x63773a24"),
               (0x63773A00, "movw", "r1, #0x323"), (0x63773A04, "movs", "r2, #0x11"), (0x63773A06, "movs", "r3, #0"),
               (0x63773A08, "str", "r7, [sp]")])],
            (0x11, 0, 5), (0xFE4CE000, 0x61A80),
            [(0x460, 0xFE4CE000, 0x0, 0x61A80, 0x01010000), (0x54D, 0xFE4CE000, 0x0, 0x61A80, 0x01010000),
             (0x569, 0xFE4CE000, 0x0, 0xC7E80, 0x01010000), (0x027, 0xFE000000, 0x4CE000, 0x12CF00, 0x01010000),
             (0x00C, 0x0, 0xFE000000, 0x600000, 0x01010000)]),
    # cbnz r0 at 0x63b3aba2 jumps forward inside the block; the other path leaves via b 0x63b3ac18.
    0x2B2: ([(0x63B3AB90, 0xC0, (0x63B3AB9A, 0x63B3ABC0), {(0x63B3ABA2, 0x63B3ABAE)}, ("r1", "r2", "r3", "r4"),
              [(0x63B3AB9A, "ldr", "r4, [r4]"), (0x63B3AB9E, "cmp", "r4, #0"), (0x63B3ABA0, "bne", "#0x63b3ac18"),
               (0x63B3ABAC, "b", "#0x63b3ac18"), (0x63B3ABB0, "movs", "r3, #5"), (0x63B3ABB2, "movw", "r1, #0x2b2"),
               (0x63B3ABB6, "str", "r3, [sp]"), (0x63B3ABBA, "movs", "r2, #1"), (0x63B3ABBE, "mov", "r3, r4")])],
            (1, 0, 5), (0x16118480, 0xA80),
            [(0x3C0, 0x14000000, 0x2118480, 0xA80, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x348: ([(0x63B3AA92, 0x7E, (0x63B3AAAA, 0x63B3AAC0), set(), ("r1", "r2", "r3", "r4"),
              [(0x63B3AAAA, "ldr", "r4, [r5]"), (0x63B3AAAC, "cbnz", "r4, #0x63b3aaea"), (0x63B3AAB0, "movs", "r3, #5"),
               (0x63B3AAB2, "mov.w", "r1, #0x348"), (0x63B3AAB6, "str", "r3, [sp]"), (0x63B3AABA, "movs", "r2, #1"),
               (0x63B3AABE, "mov", "r3, r4")])],
            (1, 0, 5), (0x17B08800, 0x25800),
            [(0x48A, 0x14000000, 0x3B08800, 0x25800, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
}


def _unexpected_writers(insns, lo: int, site: int, watched, setters) -> list[int]:
    """For each watched register, its last write in [lo, site) if that write is not a listed setter.

    Earlier writes (for example a scratch load overwritten later by the setter)
    do not reach the call. Linear order is enough because every block here is
    entered only at its start (checked by the entry scan) and its in-block
    branches leave the block or jump forward over code that does not write the
    watched registers.
    """
    last: dict[str, int] = {}
    for i in insns:
        if lo <= i.address < site and i.mnemonic not in NON_WRITERS:
            dest = i.op_str.split(",")[0].strip()
            if dest in watched:
                last[dest] = i.address
    return sorted(addr for addr in last.values() if addr not in setters)


class TestIdtdmmD2bAvcamWrapperRegisterGrants(unittest.TestCase):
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
            for fn, size, (lo, site), entries, watched, keys in sites:
                key = (hex(unit), hex(site))
                self.assertIn(site, self.callers, key)
                insns = e2780._insns(self.img, fn, size)
                by_addr = {i.address: (i.mnemonic, i.op_str) for i in insns}
                self.assertEqual(by_addr.get(site), ("bl", "#0x63940be4"), key)
                for addr, mnemonic, op_str in keys:
                    self.assertEqual(by_addr.get(addr), (mnemonic, op_str), (key, hex(addr)))
                self.assertEqual(e2780._entries(insns, lo, site), entries, key)
                setters = {addr for addr, *_x in keys}
                self.assertEqual(_unexpected_writers(insns, lo, site, watched, setters), [], key)

    def test_wrapper_does_not_write_r7(self):
        insns = [i for i in e2780._insns(self.img, WRAPPER, WRAPPER_SIZE) if i.address <= 0x63940C4A]
        self.assertEqual((insns[0].mnemonic, insns[0].op_str), ("push", "{r4, r5, r6, lr}"))
        self.assertEqual((insns[-1].address, insns[-1].mnemonic, insns[-1].op_str), (0x63940C4A, "pop", "{r4, r5, r6, pc}"))
        self.assertEqual(_unexpected_writers(insns, WRAPPER, 0x63940C4B, ("r7",), set()), [])

    def test_writer_check_control(self):
        # Dropping a known setter must be caught.
        fn, size, (lo, site), _e, watched, keys = UNITS[0x2B2][0][0]
        insns = e2780._insns(self.img, fn, size)
        setters = {addr for addr, *_x in keys} - {0x63B3ABBE}
        self.assertEqual(_unexpected_writers(insns, lo, site, watched, setters), [0x63B3ABBE])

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
