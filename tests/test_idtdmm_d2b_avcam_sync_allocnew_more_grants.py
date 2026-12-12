"""D2B: two more synchronous AllocUnitNew wrappers, 0x637038a0 and 0x637034dc (E2795).

E2794 found av-cam wrappers that build an AllocUnitNew message and send it to
``dmm.ko``'s queue with the synchronous ORIL call ``0x635dd404``. Of the 49 av-cam
functions that send synchronously to that queue, eleven write opcode 1. This record
replays two more:

* ``0x637038a0(unit, r1, out, r3)`` writes the unit at ``+4``, ``r1`` at ``+8`` and mode
  ``r3 | 1`` at ``+0x16``. Its callers here pass ``r3 = r1 = 0``, so mode 1.
* ``0x637034dc(unit, r1, out)`` writes mode 0 at ``+0x16``; as in E2791, the memory is
  placed when the handle is opened (``Open 0x63940978(handle, 0, 0xffffffff, out, 5)``).

No replay contract is needed for these sends (E2794). Control: ``0xe1700`` through
``0x637038a0`` replays to PA ``0x1096b700``, ``0x100`` B, equal to its live QEMU row.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

C, D, OPEN = 0x637038A0, 0x637034DC, 0x63940978
WRAPPER_KEYS = {
    C: (0xE0, [(0x637038BA, "orr", "sb, sb, #1"), (0x637038C4, "ldr", "r0, [pc, #0xa8]"), (0x637038D0, "strh", "r3, [r4]"),
               (0x637038D6, "str", "r7, [r4, #4]"), (0x637038DC, "str.w", "r8, [r4, #8]"), (0x637038E2, "strh.w", "sb, [r4, #0x16]"),
               (0x637038F8, "ldr", "r0, [pc, #0x74]"), (0x637038FA, "bl", "#0x635dd404")]),
    D: (0xC8, [(0x637034FA, "ldr", "r0, [pc, #0x98]"), (0x63703508, "strh.w", "r3, [r8]"), (0x63703510, "str.w", "r6, [r8, #4]"),
               (0x6370351A, "str.w", "r7, [r8, #8]"), (0x63703518, "movs", "r3, #0"), (0x63703522, "strh.w", "r3, [r8, #0x16]"),
               (0x63703538, "ldr", "r0, [pc, #0x58]"), (0x6370353A, "bl", "#0x635dd404")]),
}
QUEUE_LITERALS = (0x637038C4, 0x637038F8, 0x637034FA, 0x63703538)

DDR_0A = [(0x30, 0x0A000000, 0x0, 0x3000000, 0x01000001), (0x2E, 0x0A000000, 0x0, 0x6000000, 0x01000001),
          (0x0F, 0x0, 0x0A000000, 0x6000000, 0x01000001)]
# unit -> (wrapper, sites [(fn, size, site, [(address, mnemonic, op_str or None for a literal load)])], r1, grant, chain)
UNITS = {
    0x184: (C, [(0x6370A09C, 0x12, 0x6370A0AA, [(0x6370A09C, "movs", "r1, #0"), (0x6370A09E, "mov.w", "r0, #0x184"),
                                                  (0x6370A0A8, "mov", "r3, r1")])], 0, (0x1B258000, 0x3DE000), None),
    0x2D6: (C, [(0x6370EBDC, 0x5C, 0x6370EBEC, [(0x6370EBE2, "movs", "r1, #0"), (0x6370EBE4, "movw", "r0, #0x2d6"),
                                                  (0x6370EBEA, "mov", "r3, r1")])], 0, (0x0A6A4000, 0x1FA400), None),
    0x2E2: (C, [(0x6370EC38, 0x14, 0x6370EC48, [(0x6370EC3E, "movs", "r1, #0"), (0x6370EC40, "movw", "r0, #0x2e2"),
                                                  (0x6370EC46, "mov", "r3, r1")])], 0, (0x0A15E000, 0x1C2000), None),
    0x141716: (C, [(0x6372B3D0, 0x434, 0x6372B6D6, [(0x6372B6C8, "movs", "r1, #0"), (0x6372B6CC, "ldr", None),
                                                      (0x6372B6D2, "mov", "r3, r1")])], 0, (0x10993300, 0x84), None),
    0x1E1: (C, [(0x6372D874, 0x20EE, 0x6372DEB4, [(0x6372DEAA, "movs", "r1, #0"), (0x6372DEAC, "movw", "r0, #0x1e1"),
                                                    (0x6372DEB2, "mov", "r3, r1")])], 0, (0x10B1B6C0, 0x240), None),
    0x240B2E: (D, [(0x6372D874, 0x20EE, s, [(u, "ldr", None), (u + 2, "movs", "r1, #0")])
                   for s, u in ((0x6372F46C, 0x6372F466), (0x6372F514, 0x6372F50E), (0x6372F5BA, 0x6372F5B4))],
               0, (0x14E90000, 0x96000), None),
    0x50B3F: (D, [(0x636FF2AC, 0x13C, 0x636FF2D8, [(0x636FF2D0, "ldr", None), (0x636FF2D2, "mov.w", "r1, #-0x1010102")])],
              0xFEFEFEFE, (0x3C000000, 0x3FC000), None),
}
CONTROL = (0xE1700, (0x1096B700, 0x100))   # live QEMU row (E0878): pa=0x1096b700, sz=0x100


def _replay(unit: int, wrapper: int, r1: int) -> dict:
    from unicorn import UC_HOOK_CODE

    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, dmm = e2783._build_vm()
    by_addr = {v & ~1: k for k, v in dmm.items()}
    hits = {}
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: hits.__setitem__(by_addr[a], hits.get(by_addr[a], 0) + 1)
                if a in by_addr else None, begin=e2783.DMM_BASE, end=e2783.DMM_BASE + 0x1FFFFF)
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x40)
    stub_hits.clear()
    if wrapper == C:
        ret = call_fn(C | 1, unit, r1, out, 0)
    else:
        ret = call_fn(D | 1, unit, r1, out)
    got_unit, handle, n, _pad, pa, size = struct.unpack_from("<IHHIII", bytes(mu.mem_read(out, 0x14)))
    result = {"ret": ret, "unit": got_unit, "handle": handle, "n": n, "extent": (pa, size), "dmm": hits}
    if wrapper == D:
        out2 = s2d.SCRATCH + 0x1C000
        mu.mem_write(out2, b"\0" * 0x40)
        result["open_ret"] = call_fn(OPEN | 1, handle, 0, 0xFFFFFFFF, out2, stack4=5)
        raw = bytes(mu.mem_read(out2, 0x18))
        result["open"] = (struct.unpack_from("<H", raw, 0)[0], struct.unpack_from("<H", raw, 8)[0],
                          struct.unpack_from("<2I", raw, 0x10))
    result["stub_hits"] = list(stub_hits)
    return result


class TestIdtdmmD2bAvcamSyncAllocNewMoreGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {C, D})
        cls.runs = {u: _replay(u, w, r1) for u, (w, _s, r1, _g, _c) in UNITS.items()}
        cls.control = _replay(CONTROL[0], C, 0)

    def test_wrappers(self):
        for fn, (size, keys) in WRAPPER_KEYS.items():
            by_addr = {i.address: i for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual((by_addr[addr].mnemonic, by_addr[addr].op_str), (mnemonic, op_str), hex(addr))
            for addr in QUEUE_LITERALS:
                if addr in by_addr:
                    lit = ((addr + 4) & ~3) + int(by_addr[addr].op_str.split("#")[1].rstrip("]"), 16)
                    self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], 0x0061003C, hex(addr))

    def test_sites(self):
        for unit, (wrapper, sites, *_r) in UNITS.items():
            for fn, size, site, keys in sites:
                key = (hex(unit), hex(site))
                self.assertIn(site, self.callers[wrapper], key)
                insns = e2780._insns(self.img, fn, size)
                by_addr = {i.address: i for i in insns}
                self.assertEqual((by_addr[site].mnemonic, by_addr[site].op_str), ("bl", f"#{wrapper:#x}"), key)
                for addr, mnemonic, op_str in keys:
                    insn = by_addr[addr]
                    if op_str is None:
                        self.assertEqual(insn.mnemonic, "ldr", key)
                        self.assertTrue(insn.op_str.startswith("r0, [pc, #"), key)
                        lit = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
                        self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], unit, key)
                    else:
                        self.assertEqual((insn.mnemonic, insn.op_str), (mnemonic, op_str), key)
                lo = min(a for a, *_x in keys)
                watched = ("r0", "r1", "r3") if wrapper == C else ("r0", "r1")
                self.assertEqual(e2780._entries(insns, lo, site), set(), key)
                self.assertEqual(e2785._unexpected_writers(insns, lo, site, watched, {a for a, *_x in keys}), [], key)

    def test_control_equals_its_live_row(self):
        run = self.control
        self.assertEqual((run["ret"], run["unit"], run["handle"], run["n"], run["extent"]), (0, CONTROL[0], 0x0403, 1, CONTROL[1]))

    def test_mode_1_units(self):
        for unit, (wrapper, _s, _r1, extent, _c) in UNITS.items():
            if wrapper != C:
                continue
            run = self.runs[unit]
            self.assertEqual((run["ret"], run["unit"], run["handle"], run["n"], run["extent"]), (0, unit, 0x0403, 1, extent), hex(unit))
            self.assertEqual(run["dmm"].get("dmm_uipc_SyncRcvMsg"), 1, hex(unit))
            self.assertNotIn("dmm_ctrl_Main", run["dmm"], hex(unit))
            self.assertEqual(run["stub_hits"], [], hex(unit))

    def test_mode_0_units_open(self):
        for unit, (wrapper, _s, _r1, extent, _c) in UNITS.items():
            if wrapper != D:
                continue
            run = self.runs[unit]
            self.assertEqual((run["ret"], run["unit"], run["handle"], run["n"]), (0, unit, 0x0403, 0), hex(unit))
            self.assertEqual((run["open_ret"], run["open"]), (0, (0x8005, 1, extent)), hex(unit))
            self.assertEqual(run["dmm"].get("dmm_ctrl_OpenUnitHdlr"), 1, hex(unit))
            self.assertEqual(run["stub_hits"], [], hex(unit))


if __name__ == "__main__":
    unittest.main()
