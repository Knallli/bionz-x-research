"""D2B: six av-cam DMM units whose AllocNew arguments are fixed on the calling path (E2780).

E2779 replayed the ten units whose ``AllocNew`` ``0x63940284`` call sites set
every argument in the instructions just before the call. The units here take
one argument from a register that is set further back, or select the unit by
a mode byte. On the path that reaches the call, each argument is still fixed in
code:

* ``0x218``: fallback after a first ``AllocNew`` fails (``cbnz r0``); the
  rule register ``r6`` was set to 5 before that call. ``AllocNew`` saves
  ``r6`` in its prologue, so it survives.
* ``0x275``: ``r2`` set to 0 at ``0x63b20cd8``, untouched on the ``bls`` path;
  rule 6.
* ``0x3af``: rule ``r3 = 5`` (a byte proven 0 by ``cbnz``, then ``adds r3, #5``);
  flag ``r2`` proven 0 by ``cmp r2, #0; bne``.
* ``0x5056e``: the unit chosen when mode byte ``[r7, #0x83] == 2``; the other
  arguments are constants shared by every branch.
* ``0x20f``: the default unit when byte ``[r4, #0x1b] > 10``; other arguments
  constant.
* ``0x2b6``: two sites, count/flag/rule loaded as constants into
  ``r8``/``fp``, ``sb`` and ``sl``/``sb`` before the call.

For each unit the test checks the key instructions, checks that no branch in
the owning function lands inside the path segment other than the expected
ones (a ``tbb`` table is decoded), and replays the request through av-cam's
``AllocNew`` into the original ``dmm.ko`` on a freshly built 7-binary VM.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_site_grants as e2779

ALLOCNEW = e2779.ALLOCNEW

# unit -> list of sites; each site: (owner fn, fn size, segment (lo, site),
#          allowed entries {(branch, target)}, key instructions, (count, flag, rule)), granted (PA, size)
UNITS = {
    0x218: ([(0x637A315C, 0x1C6, (0x637A319E, 0x637A31C2), {(0x637A31AE, 0x637A31B6)},
              [(0x637A319E, "movs", "r6, #5"), (0x637A31AA, "bl", "#0x63940284"), (0x637A31AE, "cbnz", "r0, #0x637a31b6"),
               (0x637A31B6, "mov.w", "r0, #0x218"), (0x637A31BA, "movs", "r1, #1"), (0x637A31BC, "movs", "r2, #0"),
               (0x637A31C0, "str", "r6, [sp]")], (1, 0, 5))],
            (0x1A000000, 0x1000000)),
    0x275: ([(0x63B20CC0, 0x31A, (0x63B20CD8, 0x63B20D02), {(0x63B20CE0, 0x63B20CF6)},
              [(0x63B20CD8, "movs", "r2, #0"), (0x63B20CE0, "bls", "#0x63b20cf6"), (0x63B20CF6, "movs", "r3, #6"),
               (0x63B20CF8, "movw", "r0, #0x275"), (0x63B20CFC, "str", "r3, [sp]"), (0x63B20CFE, "movs", "r1, #1")],
              (1, 0, 6))],
            (0x16116C80, 0x200)),
    0x3AF: ([(0x63971CD8, 0x1CA, (0x63971D4C, 0x63971D68), set(),
              [(0x63971D4C, "ldrb", "r3, [r5, #0x15]"), (0x63971D4E, "cbnz", "r3, #0x63971d8e"),
               (0x63971D54, "ldrb.w", "r2, [r5, #0x70]"), (0x63971D58, "cmp", "r2, #0"), (0x63971D5A, "bne", "#0x63971dc2"),
               (0x63971D5C, "adds", "r3, #5"), (0x63971D5E, "movw", "r0, #0x3af"), (0x63971D62, "str", "r3, [sp]"),
               (0x63971D64, "movs", "r1, #1")], (1, 0, 5))],
            (0x1A000000, 0x2000000)),
    # The other mode branches (unit 0x2af, 0x276, 0x94c69/0x2fa) join after r0 is chosen and
    # share the constant tail; only the path through 0x6383e936 carries 0x5056e.
    0x5056E: ([(0x6383E8F2, 0x148, (0x6383E936, 0x6383E94A),
                {(0x6383E928, 0x6383E93C), (0x6383E92E, 0x6383E938), (0x6383E934, 0x6383E938)},
                [(0x6383E906, "ldrb.w", "r3, [r7, #0x83]"), (0x6383E910, "cmp", "r3, #2"), (0x6383E912, "beq", "#0x6383e936"),
                 (0x6383E936, "ldr", "r0, [pc, #0xd0]"), (0x6383E93E, "movs", "r3, #5"), (0x6383E940, "movs", "r1, #1"),
                 (0x6383E942, "str", "r3, [sp]"), (0x6383E946, "movs", "r2, #0")], (1, 0, 5))],
              (0x96000000, 0x3000000)),
    0x20F: ([(0x63BB5A78, 0x288, (0x63BB5ADC, 0x63BB5AF8), {(0x63BB5ADA, 0x63BB5AE0)},
              [(0x63BB5ACC, "ldrb", "r2, [r4, #0x1b]"), (0x63BB5ACE, "cmp", "r2, #0xa"), (0x63BB5AD0, "bhi", "#0x63bb5adc"),
               (0x63BB5ADC, "movw", "r0, #0x20f"), (0x63BB5AE2, "movs", "r2, #0"), (0x63BB5AE6, "movs", "r1, #1"),
               (0x63BB5AEE, "movs", "r3, #5"), (0x63BB5AF4, "str", "r3, [sp]")], (1, 0, 5))],
            (0x1A000000, 0x2000000)),
    0x2B6: ([(0x638EFA7C, 0x284, (0x638EFAB6, 0x638EFAEA), set(),
              [(0x638EFAB8, "movw", "r0, #0x2b6"), (0x638EFABE, "mov.w", "sb, #0"), (0x638EFAC8, "mov.w", "r8, #1"),
               (0x638EFAD2, "mov", "r1, r8"), (0x638EFAD8, "mov", "r2, sb"), (0x638EFADC, "mov.w", "sl, #5"),
               (0x638EFAE6, "str.w", "sl, [sp]")], (1, 0, 5)),
             (0x638EFD00, 0x2D0, (0x638EFD4C, 0x638EFD74), set(),
              [(0x638EFD4E, "movw", "r0, #0x2b6"), (0x638EFD54, "mov.w", "fp, #1"), (0x638EFD5A, "mov", "r1, fp"),
               (0x638EFD5E, "movs", "r2, #0"), (0x638EFD62, "mov.w", "sb, #5"), (0x638EFD70, "str.w", "sb, [sp]")],
              (1, 0, 5))],
            (0x0A000000, 0x980000)),
}
# Replay of 0x324 (E2780). Its PA 0 is root 0x45a's configured base; E2783 tests its path and promotes it.
UNIT_0X324 = (0x324, (1, 0, 5), (0x0, 0x1800000))
TBB_0X3AF = (0x63971D1E, 0x63971D22, 4)   # tbb [pc, r3] with r3 <= 3


def _insns(img: bytes, fn: int, size: int):
    from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    return list(md.disasm(img[fn - s2d.ORIL_BASE:fn - s2d.ORIL_BASE + size], fn))


def _entries(insns, lo: int, site: int) -> set[tuple[int, int]]:
    """Branches (not calls) in ``insns`` whose target lies in ``(lo, site]``."""
    found = set()
    for i in insns:
        if not i.mnemonic.startswith(("b", "cb")) or i.mnemonic in ("bl", "blx", "bic", "bics", "bfi", "bfc"):
            continue
        if "#" not in i.op_str:
            continue
        target = int(i.op_str.split("#")[-1], 16)
        if lo < target <= site:
            found.add((i.address, target))
    return found


class TestIdtdmmD2bAvcamPathGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {ALLOCNEW})[ALLOCNEW]
        cls.grants = {}
        for unit, (sites, _g) in UNITS.items():
            count, flag, rule = sites[0][5]
            cls.grants[unit] = e2779._grant(unit, count, flag, rule)
        unit, (count, flag, rule), _g = UNIT_0X324
        cls.grant_324 = e2779._grant(unit, count, flag, rule)

    def test_sites_call_allocnew(self):
        for unit, (sites, _g) in UNITS.items():
            for _fn, _size, (_lo, site), *_rest in sites:
                self.assertIn(site, self.callers, (hex(unit), hex(site)))

    def test_key_instructions_on_the_path(self):
        for unit, (sites, _g) in UNITS.items():
            for fn, size, _seg, _allowed, key, _args in sites:
                by_addr = {i.address: (i.mnemonic, i.op_str) for i in _insns(self.img, fn, size)}
                for addr, mnemonic, ops in key:
                    self.assertEqual(by_addr.get(addr), (mnemonic, ops), (hex(unit), hex(addr)))

    def test_no_other_entry_into_the_path(self):
        for unit, (sites, _g) in UNITS.items():
            for fn, size, (lo, site), allowed, _key, _args in sites:
                self.assertEqual(_entries(_insns(self.img, fn, size), lo, site), allowed, hex(unit))

    def test_tbb_targets_stay_outside_the_0x3af_path(self):
        tbb, table, n = TBB_0X3AF
        insn = next(i for i in _insns(self.img, 0x63971CD8, 0x1CA) if i.address == tbb)
        self.assertEqual(insn.mnemonic, "tbb")
        targets = [table + 2 * b for b in self.img[table - s2d.ORIL_BASE:table - s2d.ORIL_BASE + n]]
        self.assertEqual(targets, [0x63971D44, 0x63971DDE, 0x63971DF2, 0x63971E0E])
        lo, site = UNITS[0x3AF][0][0][2]
        self.assertFalse([t for t in targets if lo < t <= site])

    def test_5056e_literal(self):
        lit = ((0x6383E936 + 4) & ~3) + 0xD0
        self.assertEqual(int.from_bytes(self.img[lit - s2d.ORIL_BASE:lit - s2d.ORIL_BASE + 4], "little"), 0x5056E)

    def test_dmm_ko_grants_each_unit(self):
        for unit, (_sites, granted) in UNITS.items():
            g = self.grants[unit]
            key = hex(unit)
            self.assertEqual(g["ret"], 0, key)
            self.assertEqual(g["handle"], 0x0403, key)
            self.assertEqual(g["extents"], [granted], key)
            self.assertEqual(g["logs"], [], key)
            self.assertEqual(g["stub_hits"], [], key)
            declared = {"__memzero", "memset", "memcpy", "hwtimer_read_clock_cpu", "_raw_spin_lock", "_raw_spin_unlock"}
            self.assertLessEqual(set(g["imports"]), declared, key)

    def test_0x324_grant_is_recorded(self):
        _unit, _args, granted = UNIT_0X324
        self.assertEqual(self.grant_324["ret"], 0)
        self.assertEqual(self.grant_324["extents"], [granted])


if __name__ == "__main__":
    unittest.main()
