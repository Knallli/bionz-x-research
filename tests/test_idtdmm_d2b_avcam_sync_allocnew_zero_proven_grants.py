"""D2B: synchronous AllocUnitNew sites whose register arguments are proven 0 (E2797).

E2795 left out the ``0x637038a0`` sites for ``0xe2c51`` and ``0x299``, and E2796 left out
``0x274`` (``0x63a7d558``), because an argument comes from a register. At each of these
sites the register is the value the code has just tested and branched away on when it
was not 0 (``cmp rX, #0; bne`` or ``cbnz rX``), as in E2785:

* ``0xe2c51``: three sites, ``r1 = r3 = r7`` or ``r6``, so ``+8 = 0`` and mode ``0 | 1``;
* ``0x299``: four sites, ``r1 = r3`` proven 0, so mode 1;
* ``0x274`` at ``0x63a82ede``: ``r3 = 1``, so ``0x63a7d558`` writes mode ``0x10`` (its
  ``cbz r6`` path); ``r1 = r6`` (the ``+8`` field, which does not change the grant, E2796).

Replayed with E2796's reply reader (no replay contract), ``0xe2c51`` and ``0x299`` are
granted one extent in mode 1. Mode ``0x10`` answers with a handle and no extent, like
mode 0; Open (E2791's arguments) then places ``0x274``'s extent.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_sync_allocnew_fixed_grants as e2796
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

C, F = 0x637038A0, 0x63A7D558
S = e2796.S

# unit -> (wrapper, call args for the replay, sites [(fn, size, site, [(address, mnemonic, op_str or None for a literal)])],
#          watched registers, expected reply extent (mode 1) or None, Open grant or None)
UNITS = {
    0xE2C51: (C, (0xE2C51, 0, S + 0x1E000, 0), [
        (0x63702C12, 0x108, 0x63702C50, [(0x63702C42, "ldr", "r7, [sp, #0x7c]"), (0x63702C44, "cmp", "r7, #0"),
                                         (0x63702C46, "bne", "#0x63702cee"), (0x63702C48, "ldr", None),
                                         (0x63702C4A, "mov", "r1, r7"), (0x63702C4E, "mov", "r3, r7")]),
        (0x63702D1A, 0x2F2, 0x63702DD4, [(0x63702DC4, "mov", "r7, r0"), (0x63702DC6, "cmp", "r0, #0"),
                                         (0x63702DC8, "bne.w", "#0x63702fba"), (0x63702DCC, "ldr", None),
                                         (0x63702DCE, "mov", "r1, r7"), (0x63702DD2, "mov", "r3, r7")]),
        (0x6370300C, 0x12E, 0x63703038, [(0x6370302A, "ldr", "r6, [sp, #0x90]"), (0x6370302C, "cmp", "r6, #0"),
                                         (0x6370302E, "bne", "#0x637030f6"), (0x63703030, "ldr", None),
                                         (0x63703032, "mov", "r1, r6"), (0x63703036, "mov", "r3, r6")])],
              (0x10991300, 0x100), None),
    0x299: (C, (0x299, 0, S + 0x1E000, 0), [
        (0x6370C86A, 0x858, 0x6370C96A, [(0x6370C95A, "mov", "r1, r0"), (0x6370C95C, "cmp", "r0, #0"),
                                         (0x6370C95E, "bne", "#0x6370c9fa"), (0x6370C962, "movw", "r0, #0x299"),
                                         (0x6370C966, "mov", "r3, r1")]),
        (0x6370F8C6, 0x5B0, 0x6370F978, [(0x6370F964, "ldrh.w", "r1, [sp, #0x8e]"), (0x6370F968, "cmp", "r1, #0"),
                                         (0x6370F96A, "bne.w", "#0x6370fe18"), (0x6370F970, "movw", "r0, #0x299"),
                                         (0x6370F974, "mov", "r3, r1")]),
        (0x63C9C270, 0x3C, 0x63C9C280, [(0x63C9C274, "cbnz", "r1, #0x63c9c286"), (0x63C9C276, "movw", "r0, #0x299"),
                                        (0x63C9C27E, "mov", "r3, r1")]),
        (0x63C9C270, 0x3C, 0x63C9C294, [(0x63C9C286, "ldr", "r1, [r4, #0x60]"), (0x63C9C288, "cbnz", "r1, #0x63c9c29a"),
                                        (0x63C9C28A, "movw", "r0, #0x299"), (0x63C9C292, "mov", "r3, r1")])],
            (0x1B3CE000, 0x7E9000), None),
    0x274: (F, (0x274, 0, S + 0x1E000, 1), [
        (0x63A82E88, 0x11C, 0x63A82EDE, [(0x63A82ED4, "movs", "r3, #1"), (0x63A82ED6, "mov", "r1, r6"),
                                         (0x63A82ED8, "mov.w", "r0, #0x274")])],
            None, (0x14000000, 0x40000)),
}
MODE_0x10 = (F, 0x80, [(0x63A7D566, "mov", "r6, r3"), (0x63A7D57A, "str", "r5, [r3, #4]"), (0x63A7D582, "str", "r7, [r3, #8]"),
                       (0x63A7D58A, "cbz", "r6, #0x63a7d592"), (0x63A7D58C, "movs", "r2, #0x10"),
                       (0x63A7D58E, "strh", "r2, [r3, #0x16]"), (0x63A7D592, "strh", "r6, [r3, #0x16]")])


class TestIdtdmmD2bAvcamSyncAllocNewZeroProvenGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {C, F})
        cls.runs = {u: e2796._replay(w, args, open_handle=True) for u, (w, args, *_r) in UNITS.items()}

    def test_mode_0x10_path(self):
        fn, size, keys = MODE_0x10
        by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
        for addr, mnemonic, op_str in keys:
            self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))

    def test_sites(self):
        for unit, (wrapper, _a, sites, *_r) in UNITS.items():
            for fn, size, site, keys in sites:
                key = (hex(unit), hex(site))
                self.assertIn(site, self.callers[wrapper], key)
                insns = e2780._insns(self.img, fn, size)
                by_addr = {i.address: i for i in insns}
                self.assertEqual((by_addr[site].mnemonic, by_addr[site].op_str), ("bl", f"#{wrapper:#x}"), key)
                for addr, mnemonic, op_str in keys:
                    insn = by_addr[addr]
                    if op_str is None:
                        self.assertTrue(insn.op_str.startswith("r0, [pc, #"), key)
                        lit = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
                        self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], unit, key)
                    else:
                        self.assertEqual((insn.mnemonic, insn.op_str), (mnemonic, op_str), key)
                lo = keys[0][0]
                self.assertEqual(e2780._entries(insns, lo, site), set(), key)
                watched = ("r0", "r1", "r3")
                setters = {a for a, m, o in keys if m not in ("cmp", "bne", "bne.w", "cbnz")}
                self.assertEqual(e2785._unexpected_writers(insns, lo, site, watched, setters), [], key)

    def test_grants(self):
        for unit, (_w, _a, _s, extent, opened) in UNITS.items():
            run, key = self.runs[unit], hex(unit)
            self.assertEqual(run["ret"], 0, key)
            self.assertEqual(run["stub_hits"], [], key)
            if extent is not None:
                self.assertEqual(run["replies"], [(0x0061003C, 0x8001, 0x0403, 1, unit, extent)], key)
            else:
                self.assertEqual([r[:5] for r in run["replies"]], [(0x0061003C, 0x8001, 0x0403, 0, unit)], key)
                self.assertEqual((run["open_ret"], run["open"]), (0, (0x8005, 1, opened)), key)


if __name__ == "__main__":
    unittest.main()
