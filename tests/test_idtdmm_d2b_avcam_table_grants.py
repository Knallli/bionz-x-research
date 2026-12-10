"""D2B: ten av-cam DMM units selected by a unit table or a mode byte (E2781).

Two av-cam functions already traced in E2780 choose their unit before a
constant ``AllocNew`` tail (count 1, flag 0, rule 5):

* ``0x63bb5a78``: ``r0 = table[[r4, #0x1b]]`` when the byte is at most 10,
  else ``0x20f``. The 11-word table at ``0x63e419fc`` (writable data) holds
  ``0x20f..0x216, 0x5056e, 0x50504, 0x50505``.
* ``0x6383e8f2``: mode byte ``[r7, #0x83]`` 0 → ``0x2af``, 1 → ``0x276``,
  2 → ``0x5056e`` (E2780), 3 → ``0x2fa`` (E2779), other → ``0x94c69``.

This test checks those selections in the code, checks the table words in the
image and in the VM after its build, runs a control of the table-writer probe
(``tools/research/avcam_table_writers.py``) on the reading function, and
replays the ten units not yet covered through av-cam's ``AllocNew`` into the
original ``dmm.ko`` on a freshly built 7-binary VM. The whole-image writer
scan is a receipt recorded in E2781 (about 3.5 minutes), not run here.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1b_seven_binary_register as d1b
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_site_grants as e2779

TABLE_FN, TABLE_FN_SIZE = 0x63BB5A78, 0x288
TABLE = 0x63E419FC
TABLE_UNITS = (0x20F, 0x210, 0x211, 0x212, 0x213, 0x214, 0x215, 0x216, 0x5056E, 0x50504, 0x50505)
MODE_FN, MODE_FN_SIZE = 0x6383E8F2, 0x148

TABLE_PATH = [
    (0x63BB5ACC, "ldrb", "r2, [r4, #0x1b]"), (0x63BB5ACE, "cmp", "r2, #0xa"),
    (0x63BB5AD0, "bhi", "#0x63bb5adc"), (0x63BB5AD2, "ldr", "r3, [pc, #0x1dc]"),
    (0x63BB5AD4, "add", "r3, pc"), (0x63BB5AD6, "ldr.w", "r0, [r3, r2, lsl #2]"),
    (0x63BB5ADA, "b", "#0x63bb5ae0"),
    (0x63BB5AE2, "movs", "r2, #0"), (0x63BB5AE6, "movs", "r1, #1"),
    (0x63BB5AEE, "movs", "r3, #5"), (0x63BB5AF4, "str", "r3, [sp]"), (0x63BB5AF8, "bl", "#0x63940284"),
]
MODE_PATH = [
    (0x6383E906, "ldrb.w", "r3, [r7, #0x83]"), (0x6383E90A, "cbz", "r3, #0x6383e92a"),
    (0x6383E90C, "cmp", "r3, #1"), (0x6383E90E, "beq", "#0x6383e930"),
    (0x6383E92A, "movw", "r0, #0x2af"), (0x6383E92E, "b", "#0x6383e938"),
    (0x6383E930, "movw", "r0, #0x276"), (0x6383E934, "b", "#0x6383e938"),
    (0x6383E93E, "movs", "r3, #5"), (0x6383E940, "movs", "r1, #1"),
    (0x6383E942, "str", "r3, [sp]"), (0x6383E946, "movs", "r2, #0"), (0x6383E94A, "bl", "#0x63940284"),
]

# unit -> granted (PA, size); all requested with count 1, flag 0, rule 5
GRANTS = {
    0x210: (0x1A000000, 0x1000000), 0x211: (0x1A000000, 0x800000), 0x212: (0x1A000000, 0x400000),
    0x213: (0x1A000000, 0x200000), 0x214: (0x1A000000, 0x100000), 0x215: (0x1A000000, 0x80000),
    0x216: (0x1A000000, 0x40000), 0x50504: (0x96000000, 0xC00000),
    0x2AF: (0x1A000000, 0x1800000), 0x276: (0x14300000, 0x200000),
}
# Physical ILCE-6400 (E0148): AllocUnitNew(0x276, 0) -> handle 0x08d0, PA 0x14300000, 2 MiB.
PHYSICAL_0X276 = (0x14300000, 0x200000)


class TestIdtdmmD2bAvcamTableGrants(unittest.TestCase):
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
        for fn, size, path in ((TABLE_FN, TABLE_FN_SIZE, TABLE_PATH), (MODE_FN, MODE_FN_SIZE, MODE_PATH)):
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, ops in path:
                self.assertEqual(by_addr.get(addr), (mnemonic, ops), hex(addr))

    def test_table_address_and_words(self):
        lit = ((0x63BB5AD2 + 4) & ~3) + 0x1DC
        self.assertEqual((self._words(lit, 1)[0] + 0x63BB5AD4 + 4) & 0xFFFFFFFF, TABLE)
        self.assertEqual(self._words(TABLE, len(TABLE_UNITS)), TABLE_UNITS)

    def test_table_is_unchanged_after_the_vm_build(self):
        _helper, (mu, *_rest), _rev = d1b._build_vm()
        words = struct.unpack(f"<{len(TABLE_UNITS)}I", bytes(mu.mem_read(TABLE, 4 * len(TABLE_UNITS))))
        self.assertEqual(words, TABLE_UNITS)

    def test_writer_probe_control(self):
        from tools.research import avcam_table_writers as tw
        from tools.research import dmm_unit_consumers as duc

        probe = tw.TableProbe(self.img, duc.ORIL_BASE, TABLE, TABLE + 4 * len(TABLE_UNITS), 0x400)
        result = probe.probe(TABLE_FN, TABLE_FN_SIZE)
        self.assertIn(0x63BB5AD6, result["refs"])     # the table read is seen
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

    def test_0x210_to_0x216_halve(self):
        sizes = [self.grants[u]["extents"][0][1] for u in range(0x210, 0x217)]
        self.assertEqual(sizes, [0x1000000 >> k for k in range(7)])

    def test_0x276_matches_the_physical_allocation(self):
        self.assertEqual(self.grants[0x276]["extents"], [PHYSICAL_0X276])


if __name__ == "__main__":
    unittest.main()
