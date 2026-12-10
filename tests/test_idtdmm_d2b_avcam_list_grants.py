"""D2B: six av-cam DMM units selected by a keyed list or a mode byte (E2782).

* ``0x637a315c`` (E2780's ``0x218`` owner) copies a 48-byte key/unit list from
  ``0x63e140f4`` (writable data) to ``sp+0x78`` and searches it 4 bytes at a
  time for a key byte: ``ldr r2, [r3], #4; cmp r2, r6; beq; cmp r2, #0; bne``.
  The unit is the word after the matching key (``ldr r0, [r1, #4]``), and the
  zero terminator's unit is used when no key matches. The list holds
  ``5 -> 0x21a, 6 -> 0x219, 7 -> 0x218, 8 -> 0x217, 0xff -> 0x1df,
  0 -> 0x50d17``. Unit words are all above ``0xff``, so only key words can
  match the byte key. The request is count 1, flag 0, rule 5.
* ``0x6383e8f2`` (E2781's mode switch): any mode byte other than 0..3 keeps
  ``r0 = 0x94c69`` and joins the same constant tail.

The test checks the code, the list words in the image and after the VM build,
runs a writer-probe control on the copying function, and replays the units not
yet covered through av-cam's ``AllocNew`` into the original ``dmm.ko``. The
whole-image writer scan for the list is a receipt in E2782.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1b_seven_binary_register as d1b
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_site_grants as e2779

LIST_FN, LIST_FN_SIZE = 0x637A315C, 0x1C6
LIST = 0x63E140F4
LIST_ENTRIES = ((0x5, 0x21A), (0x6, 0x219), (0x7, 0x218), (0x8, 0x217), (0xFF, 0x1DF), (0x0, 0x50D17))
MODE_FN, MODE_FN_SIZE = 0x6383E8F2, 0x148

LIST_PATH = [
    # copy the list to the stack, then point r3 at it and search
    (0x637A3232, "ldr.w", "lr, [pc, #0x5c]"), (0x637A3236, "add", "r7, sp, #0x78"),
    (0x637A3238, "add", "lr, pc"), (0x637A323A, "ldm.w", "lr!, {r0, r1, r2, r3}"),
    (0x637A323E, "stm", "r7!, {r0, r1, r2, r3}"), (0x637A3240, "ldm.w", "lr!, {r0, r1, r2, r3}"),
    (0x637A3244, "stm", "r7!, {r0, r1, r2, r3}"), (0x637A3246, "ldm.w", "lr, {r0, r1, r2, r3}"),
    (0x637A324A, "stm.w", "r7, {r0, r1, r2, r3}"), (0x637A325C, "add", "r3, sp, #0x78"),
    (0x637A325E, "b", "#0x637a3190"),
    (0x637A3190, "mov", "r1, r3"), (0x637A3192, "ldr", "r2, [r3], #4"), (0x637A3196, "cmp", "r2, r6"),
    (0x637A3198, "beq", "#0x637a319e"), (0x637A319A, "cmp", "r2, #0"), (0x637A319C, "bne", "#0x637a3190"),
    # request: unit = [r1 + 4], count 1, flag 0, rule 5
    (0x637A319E, "movs", "r6, #5"), (0x637A31A0, "movs", "r2, #0"), (0x637A31A2, "str", "r6, [sp]"),
    (0x637A31A6, "ldr", "r0, [r1, #4]"), (0x637A31A8, "movs", "r1, #1"), (0x637A31AA, "bl", "#0x63940284"),
]
MODE_OTHER_PATH = [
    (0x6383E914, "ldr", "r0, [pc, #0xec]"), (0x6383E916, "cmp", "r3, #3"), (0x6383E918, "movw", "r3, #0x2fa"),
    (0x6383E924, "it", "eq"), (0x6383E926, "moveq", "r0, r3"), (0x6383E928, "b", "#0x6383e93c"),
]

GRANTS = {  # unit -> (PA, size); count 1, flag 0, rule 5
    0x21A: (0x1A000000, 0x400000), 0x219: (0x1A000000, 0x800000), 0x217: (0x1A000000, 0x2000000),
    0x1DF: (0x1A000000, 0x3000000), 0x50D17: (0x1A000000, 0xC00000), 0x94C69: (0x3E000000, 0x753000),
}
E0884_BUDGET_0X94C69 = 7_680_000   # configured budget decoded in E0884


class TestIdtdmmD2bAvcamListGrants(unittest.TestCase):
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
        cls.grants = {unit: e2779._grant(unit, 1, 0, 5) for unit in GRANTS}

    def _words(self, va: int, n: int) -> tuple:
        return struct.unpack_from(f"<{n}I", self.img, va - s2d.ORIL_BASE)

    def test_selection_code(self):
        for fn, size, path in ((LIST_FN, LIST_FN_SIZE, LIST_PATH), (MODE_FN, MODE_FN_SIZE, MODE_OTHER_PATH)):
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, ops in path:
                self.assertEqual(by_addr.get(addr), (mnemonic, ops), hex(addr))

    def test_search_is_entered_only_after_the_copy(self):
        insns = e2780._insns(self.img, LIST_FN, LIST_FN_SIZE)
        # Into the loop and request (0x637a3190..0x637a31aa): its own back-edge and
        # the exit test, plus the branch right after the copy.
        self.assertEqual(e2780._entries(insns, 0x637A318F, 0x637A31AA),
                         {(0x637A3198, 0x637A319E), (0x637A319C, 0x637A3190), (0x637A325E, 0x637A3190)})
        # Into the copy block (0x637a3232..0x637a325e): one branch.
        self.assertEqual(e2780._entries(insns, 0x637A3231, 0x637A325E), {(0x637A318C, 0x637A3232)})

    def test_list_address_and_words(self):
        lit = ((0x637A3232 + 4) & ~3) + 0x5C
        self.assertEqual((self._words(lit, 1)[0] + 0x637A3238 + 4) & 0xFFFFFFFF, LIST)
        flat = tuple(w for entry in LIST_ENTRIES for w in entry)
        self.assertEqual(self._words(LIST, 12), flat)
        # Only key words can match a byte key: every unit word is above 0xff.
        self.assertTrue(all(unit > 0xFF for _key, unit in LIST_ENTRIES))
        self.assertEqual(LIST_ENTRIES[-1][0], 0)   # terminator, its unit is the default

    def test_mode_other_literal(self):
        lit = ((0x6383E914 + 4) & ~3) + 0xEC
        self.assertEqual(self._words(lit, 1)[0], 0x94C69)

    def test_list_is_unchanged_after_the_vm_build(self):
        _helper, (mu, *_rest), _rev = d1b._build_vm()
        flat = tuple(w for entry in LIST_ENTRIES for w in entry)
        self.assertEqual(struct.unpack("<12I", bytes(mu.mem_read(LIST, 48))), flat)

    def test_writer_probe_control(self):
        from tools.research import avcam_table_writers as tw
        from tools.research import dmm_unit_consumers as duc

        probe = tw.TableProbe(self.img, duc.ORIL_BASE, LIST, LIST + 48, 0x400)
        result = probe.probe(LIST_FN, LIST_FN_SIZE)
        self.assertIn(0x637A323A, result["refs"])     # the copy source is seen
        self.assertEqual(result["stores"], [])

    def test_dmm_ko_grants_each_unit(self):
        declared = {"__memzero", "memset", "memcpy", "hwtimer_read_clock_cpu", "_raw_spin_lock", "_raw_spin_unlock"}
        for unit, granted in GRANTS.items():
            g = self.grants[unit]
            key = hex(unit)
            self.assertEqual(g["ret"], 0, key)
            self.assertEqual(g["handle"], 0x0403, key)
            self.assertEqual(g["extents"], [granted], key)
            self.assertEqual(g["logs"], [], key)
            self.assertEqual(g["stub_hits"], [], key)
            self.assertLessEqual(set(g["imports"]), declared, key)

    def test_0x94c69_matches_the_configured_budget(self):
        self.assertEqual(self.grants[0x94C69]["extents"][0][1], E0884_BUDGET_0X94C69)


if __name__ == "__main__":
    unittest.main()
