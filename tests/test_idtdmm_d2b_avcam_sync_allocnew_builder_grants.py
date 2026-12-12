"""D2B: two more av-cam AllocUnitNew builders that send synchronously (E2801).

* ``0x63c16054(out, unit, mode, flag, [sp])`` builds AllocUnitNew on its stack: opcode 1, the unit
  (``r1``) at ``+4``, ``r3`` at ``+0xc``, cookie ``0x1111`` at ``+0x14``, mode ``r2`` at ``+0x16``, and
  sends it through ``0x6363a5d0``. Six sites pass a constant unit and mode 1 (``0x34c``/``0x34d``
  chosen by ``r1 == 1`` at ``0x6364f9c2``).
* ``0x63c13d48(ctx, unit, out)`` fills a descriptor ``{unit, ?, 1, 0}`` and calls ``0x63c14106``, which
  builds AllocUnitNew with the mode ``0x6362e054(ctx, 1)``: a halfword table ``{1, 2, 4}`` indexed by
  ``n - 1``, so mode 1. Two sites pass ``0x386`` and ``0x365``.

On the 7-binary VM both reach ``dmm.ko`` through ORIL ``0x635dd404`` on queue ``0x0061003c`` and are
served by ``dmm_uipc_SyncRcvMsg`` (no replay contract); E2796's reply reader is used.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_sync_allocnew_fixed_grants as e2796

G, H = 0x63C16054, 0x63C13D48
S = e2796.S

CODE = {
    G: (0x64, [(0x63C16056, "mov", "r5, r1"), (0x63C1605A, "mov", "r6, r2"), (0x63C1605E, "mov", "r7, r3"),
               (0x63C16092, "movs", "r3, #1"), (0x63C16094, "str", "r5, [sp, #0x78]"), (0x63C16096, "strh.w", "r3, [sp, #0x74]"),
               (0x63C1609A, "movw", "r3, #0x1111"), (0x63C1609E, "str", "r7, [sp, #0x80]"),
               (0x63C160A0, "strh.w", "r3, [sp, #0x88]"), (0x63C160A4, "strh.w", "r6, [sp, #0x8a]"),
               (0x63C160B2, "bl", "#0x6363a5d0")]),
    H: (0x18, [(0x63C13D4C, "movs", "r3, #0"), (0x63C13D50, "str", "r1, [sp, #4]"), (0x63C13D54, "str", "r3, [sp, #0x10]"),
               (0x63C13D58, "adds", "r3, #1"), (0x63C13D5A, "str", "r3, [sp, #0xc]"), (0x63C13D5C, "bl", "#0x63c14106")]),
    0x63C14106: (0x44, [(0x63C1411A, "movs", "r3, #1"), (0x63C1411C, "strh.w", "r3, [sp]"), (0x63C14122, "ldr", "r3, [r4]"),
                        (0x63C14124, "ldr", "r1, [r4, #8]"), (0x63C14126, "str", "r3, [sp, #4]"),
                        (0x63C1412C, "movw", "r3, #0x1111"), (0x63C14134, "bl", "#0x6362e054"),
                        (0x63C1413C, "strh.w", "r0, [sp, #0x16]"), (0x63C14142, "bl", "#0x6362e06c")]),
    0x6362E054: (0x10, [(0x6362E054, "subs", "r1, #1"), (0x6362E056, "cmp", "r1, #2"), (0x6362E05E, "ldrh.w", "r0, [r3, r1, lsl #1]")]),
}
MODE_TABLE = (0x63E443EC, (1, 2, 4))

# unit -> (wrapper, site, owner fn, size, key instructions, replay args, stack arg, grant (PA, size))
UNITS = {
    0x34C: (G, 0x6364F9C2, 0x6364F99C, 0x2A, [(0x6364F9A2, "movw", "r4, #0x34d"), (0x6364F9A8, "cmp", "r1, #1"),
                                                (0x6364F9AA, "it", "eq"), (0x6364F9AC, "moveq.w", "r4, #0x34c"),
                                                (0x6364F9B8, "mov", "r1, r4"), (0x6364F9BA, "movs", "r2, #1"),
                                                (0x6364F9BE, "mov.w", "r3, #-1")],
            (S + 0x1C000, 0x34C, 1, 0xFFFFFFFF), 0x5700FA, (0x1C00C800, 0x24000)),
    0x34D: (G, 0x6364F9C2, 0x6364F99C, 0x2A, [(0x6364F9A2, "movw", "r4, #0x34d"), (0x6364F9B8, "mov", "r1, r4"),
                                                (0x6364F9BA, "movs", "r2, #1"), (0x6364F9BE, "mov.w", "r3, #-1")],
            (S + 0x1C000, 0x34D, 1, 0xFFFFFFFF), 0x5700FA, (0x1C030800, 0x24000)),
    0x34E: (G, 0x63C236BE, 0x63C2369E, 0x24, [(0x63C236B2, "movw", "r1, #0x34e"), (0x63C236B6, "movs", "r2, #1"),
                                                (0x63C236B8, "movs", "r3, #0")],
            (S + 0x1C000, 0x34E, 1, 0), 0, (0x1C054800, 0x3800)),
    0x37D: (G, 0x639D8CB8, 0x639D8C94, 0x28, [(0x639D8CAE, "movw", "r1, #0x37d"), (0x639D8CB2, "movs", "r2, #1"),
                                                (0x639D8CB6, "movs", "r3, #0")],
            (S + 0x1C000, 0x37D, 1, 0), 0x68015F, (0x1C004800, 0x1000)),
    0x37E: (G, 0x639D8BD0, 0x639D8BAC, 0x28, [(0x639D8BC6, "movw", "r1, #0x37e"), (0x639D8BCA, "movs", "r2, #1"),
                                                (0x639D8BCE, "movs", "r3, #0")],
            (S + 0x1C000, 0x37E, 1, 0), 0x68015F, (0x1C05C800, 0x24000)),
    0x37F: (G, 0x639D8AA0, 0x639D8A7C, 0x28, [(0x639D8A96, "movw", "r1, #0x37f"), (0x639D8A9A, "movs", "r2, #1"),
                                                (0x639D8A9E, "movs", "r3, #0")],
            (S + 0x1C000, 0x37F, 1, 0), 0x68015F, (0x1C05B800, 0x800)),
    0x386: (H, 0x63C13DD8, 0x63C13DCC, 0x10, [(0x63C13DCE, "movw", "r1, #0x386")],
            (S + 0x1C000, 0x386, S + 0x1D000), None, (0x1A000000, 0x2000000)),
    0x365: (H, 0x63C13DF4, 0x63C13DE2, 0x16, [(0x63C13DEC, "movw", "r1, #0x365")],
            (S + 0x1C000, 0x365, S + 0x1D000), None, (0x1A000000, 0x14FA000)),
}


class TestIdtdmmD2bAvcamSyncAllocNewBuilderGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {G, H})
        cls.runs = {u: e2796._replay(w, args, stack4=st) for u, (w, _s, _f, _z, _k, args, st, _g) in UNITS.items()}

    def test_builders(self):
        for fn, (size, keys) in CODE.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), (hex(fn), hex(addr)))
        table, values = MODE_TABLE
        self.assertEqual(struct.unpack_from("<3H", self.img, table - s2d.ORIL_BASE), values)

    def test_sites(self):
        for unit, (wrapper, site, fn, size, keys, *_r) in UNITS.items():
            key = (hex(unit), hex(site))
            self.assertIn(site, self.callers[wrapper], key)
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            self.assertEqual(by_addr[site], ("bl", f"#{wrapper:#x}"), key)
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), (key, hex(addr)))
            last = max(a for a, *_x in keys)
            watched = ("r1", "r2", "r3") if wrapper == G else ("r1",)   # 0x63c13d48's r2 is only its output pointer
            for addr, (mnemonic, op_str) in by_addr.items():
                if last < addr < site:
                    self.assertFalse(op_str.split(",")[0] in watched and not mnemonic.startswith(("str", "cmp")),
                                     (key, hex(addr)))

    def test_grants(self):
        for unit, (*_x, extent) in UNITS.items():
            run, key = self.runs[unit], hex(unit)
            self.assertEqual(run["ret"], 0, key)
            self.assertEqual(run["replies"], [(0x0061003C, 0x8001, 0x0403, 1, unit, extent)], key)
            self.assertEqual(run["stub_hits"], [], key)


if __name__ == "__main__":
    unittest.main()
