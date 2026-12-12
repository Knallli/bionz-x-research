"""D2B: libObj.so and libInfraMakeScenario.so units requested through libmprctrl's DmmAccess (E2799).

``libmprctrl.so`` exports ``DmmAccess::DmmAllocateAndOpen(unit)`` and ``DmmAccess::DmmAllocate(unit)``.
Both call ``DmmAccess::DmmAllocateNEWAndOpen_body(unit, 0, kind, mode)`` (through the PLT entry
``0x11484``): ``DmmAllocateAndOpen`` with kind 1 and mode 1, ``DmmAllocate`` with kind 1 and mode 0.
The body's ``tbb`` sends kind 1 to ``0x1fdfa``, which builds AllocUnitNew: opcode 1 at ``+0``, the unit
at ``+4``, -1 at ``+0xc``, 0 at ``+0x14`` and the mode at ``+0x16`` - av-cam's synchronous message
(E2794, E2798; ``+8`` does not change the grant, E2796).

``libObj.so`` (13 + 3 sites) and ``libInfraMakeScenario.so`` (2 sites) call those exports through
their own PLTs with the unit in ``r0``. Replay: mode-1 units are sent as the same message through
av-cam ``0x63a7d834`` (E2798); mode-0 units through av-cam ``0x637034dc`` and then opened with
E2791's Open arguments (E2795). The libraries' own code is not executed.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_sync_allocnew_more_grants as e2795
from tests import test_idtdmm_d2b_libmprctrl_table_grants as e2798

LIB_DIR = "0700_part_image/dev/nflasha15_unpacked/lib/"
ALLOC_AND_OPEN = "_ZN9DmmAccess18DmmAllocateAndOpenEj"
ALLOCATE = "_ZN9DmmAccess11DmmAllocateEj"
BODY = "_ZN9DmmAccess26DmmAllocateNEWAndOpen_bodyEjttt"

# libmprctrl.so: entry -> (size, key instructions)
MPR_ENTRIES = {
    0x20240: (0x34, [(0x20266, "movs", "r2, #1"), (0x2026A, "movs", "r1, #0"), (0x2026C, "mov", "r3, r2"),
                     (0x2026E, "blx", "#0x11484")]),
    0x20298: (0x34, [(0x202BE, "movs", "r1, #0"), (0x202C2, "movs", "r2, #1"), (0x202C4, "mov", "r3, r1"),
                     (0x202C6, "blx", "#0x11484")]),
}
BODY_KEYS = (0x1FD34, 0x110, [(0x1FD3E, "mov", "sl, r0"), (0x1FD40, "str", "r2, [r7, #4]"), (0x1FD50, "mov", "r8, r3"),
                              (0x1FDCE, "ldr", "r1, [r7, #4]"), (0x1FDD0, "subs", "r3, r1, #1"), (0x1FDD2, "cmp", "r3, #4"),
                              (0x1FE04, "movs", "r1, #1"), (0x1FE06, "mov.w", "r3, #-1"), (0x1FE0A, "strh", "r1, [r6]"),
                              (0x1FE0C, "str.w", "sl, [r6, #4]"), (0x1FE10, "str", "r3, [r6, #0xc]"),
                              (0x1FE1A, "movs", "r2, #0"), (0x1FE1C, "strh", "r2, [r6, #0x14]"),
                              (0x1FE1E, "strh.w", "r8, [r6, #0x16]")])
BODY_TABLE = 0x1FDDA   # tbb table: kind 1 -> 0x1fdfa

# library -> {unit: (call site, r0 setter)}
SITES = {
    "libObj.so": {
        0x8372F: (0x9A3CF0, 0x9A3CDC), 0x80D61: (0x9BA70C, 0x9BA70A), 0x84D6D: (0x9A3318, 0x9A3316),
        0x22F: (0x9B9554, 0x9B9550), 0x230: (0x9B9564, 0x9B9560), 0x231: (0x9B9574, 0x9B9570),
        0x238: (0x9B9DC8, 0x9B9DC4), 0x239: (0x9B9DD8, 0x9B9DD4), 0x29C: (0x9B9D34, 0x9B9D30),
        0x2C8: (0x9B9584, 0x9B9580), 0x2D3: (0x9B9DE8, 0x9B9DE4), 0x2F7: (0x9BB6E2, 0x9BB6DE),
        0x31C: (0x8BB510, 0x8BB50C),
        0x80561: (0xDEE6B4, 0xDEE6AE), 0x27F: (0xDEE7B4, 0xDEE7AC), 0x29B: (0x9B9CD8, 0x9B9CD4),
    },
    "libInfraMakeScenario.so": {0x31A: (0x1E0E6, 0x1E0E2), 0x31B: (0x1E2C8, 0x1E2C4)},
}
MODE_0 = {0x80561, 0x27F, 0x29B}   # called through DmmAllocate
GRANTS = {
    0x8372F: (0x3E380000, 0x20000), 0x80D61: (0x1891C000, 0x20000), 0x84D6D: (0x09930000, 0x10000),
    0x22F: (0x1A100000, 0x3FC000), 0x230: (0x1A500000, 0xC8000), 0x231: (0x1A600000, 0xF000),
    0x238: (0x146A4000, 0x151000), 0x239: (0x1A000000, 0x10000), 0x29C: (0x1B0DE000, 0x8000),
    0x2C8: (0x1A100000, 0xFD2000), 0x2D3: (0x1A000000, 0x800000), 0x2F7: (0x1B0E6000, 0x300000),
    0x31C: (0x1A500000, 0x7D000), 0x31A: (0x1A000000, 0x500000), 0x31B: (0x1A57D000, 0xA00000),
    0x80561: (0x3E000000, 0x40000), 0x27F: (0x15EF9000, 0x1000), 0x29B: (0x1B0D2000, 0xC000),
}


def _info(lib: str) -> dict:
    from pathlib import Path

    from tools.research import dmm_userspace_consumers as us

    return us.load_elf(Path(s2d._find_extracted_tar_root()) / (LIB_DIR + lib))


def _thumb(info: dict, start: int, size: int) -> dict:
    from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

    raw, base = info["raw"], info["base"]
    return {i.address: (i.mnemonic, i.op_str) for i in Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(raw[start - base:start - base + size], start)}


class TestIdtdmmD2bLibDmmAccessCallerGrants(unittest.TestCase):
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
        cls.libs = {lib: _info(lib) for lib in ("libmprctrl.so", *SITES)}
        cls.runs = {u: (e2795._replay(u, e2795.D, 0) if u in MODE_0 else e2798._send(u)) for u in GRANTS}

    def test_libmprctrl_entries_and_body(self):
        mpr = self.libs["libmprctrl.so"]
        self.assertEqual(mpr["plt"][0x11484], BODY)
        self.assertEqual(mpr["exports"][0x20240], ALLOC_AND_OPEN)
        self.assertEqual(mpr["exports"][0x20298], ALLOCATE)
        for entry, (size, keys) in MPR_ENTRIES.items():
            found = _thumb(mpr, entry, size)
            for addr, mnemonic, op_str in keys:
                self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        start, size, keys = BODY_KEYS
        found = _thumb(mpr, start, size)
        for addr, mnemonic, op_str in keys:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        first = mpr["raw"][BODY_TABLE - mpr["base"]]
        self.assertEqual(BODY_TABLE + 2 * first, 0x1FDFA)   # kind 1

    def test_call_sites(self):
        for lib, sites in SITES.items():
            info = self.libs[lib]
            raw, base, plt = info["raw"], info["base"], info["plt"]
            for unit, (site, setter) in sites.items():
                key = (lib, hex(unit))
                found = _thumb(info, setter, site + 4 - setter)
                mnemonic, op_str = found[site]
                self.assertEqual(mnemonic, "blx", key)
                target = int(op_str.split("#")[1], 16)
                self.assertEqual(plt[target], ALLOCATE if unit in MODE_0 else ALLOC_AND_OPEN, key)
                m, o = found[setter]
                if m == "ldr":
                    self.assertTrue(o.startswith("r0, [pc, #"), key)
                    lit = ((setter + 4) & ~3) + int(o.split("#")[1].rstrip("]"), 16)
                    self.assertEqual(struct.unpack_from("<I", raw, lit - base)[0], unit, key)
                else:
                    self.assertEqual(o, f"r0, #{unit:#x}", key)
                between = [a for a in found if setter < a < site]
                for a in between:   # nothing between the setter and the call writes r0
                    self.assertFalse(found[a][1].startswith("r0,") and not found[a][0].startswith(("str", "cmp", "tst")), (key, hex(a)))

    def test_grants(self):
        for unit, extent in GRANTS.items():
            run, key = self.runs[unit], hex(unit)
            if unit in MODE_0:
                self.assertEqual((run["ret"], run["n"], run["open_ret"], run["open"]), (0, 0, 0, (0x8005, 1, extent)), key)
            else:
                self.assertEqual((run["ret"], run["status"], run["unit"], run["n"], run["extents"]), (0, 0x8001, unit, 1, [extent]), key)
            self.assertEqual(run["stub_hits"], [], key)


if __name__ == "__main__":
    unittest.main()
