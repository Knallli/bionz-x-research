"""D2B: mode-0 AllocNewWait units get their memory at Open (E2791).

``0x638e7830(ctx, unit, mode, out)`` (E2788) is called with mode 0 at 24 sites for 14
D2B units. With E2788's declared ``DMM_RECEIVE_LOOP`` contract, ``dmm.ko`` answers
mode 0 with a handle and no extent. ``dmm.ko``'s dispatch table (``.rodata+0x80``)
maps opcode 5 to ``dmm_ctrl_OpenUnitHdlr``; av-cam's opcode-5 sender is
``0x63940978`` (Open), a synchronous call like AllocNew. ``0x638b5e0e`` opens a
handle with ``Open(handle, 0, 0xffffffff, out, rule 5)``, the most common argument
form among Open's 52 direct callers (25 sites).

Replay: AllocNewWait in mode 0, then Open on the returned handle in the same VM.
Control: ``0x2b5`` (requested in mode 0 at ``0x638b5b3a``) opens at PA
``0x1173c580``, ``0xf000`` B, equal to its live QEMU ``/proc/udm/dmm_units`` row
(E0878). Each of the 14 units opens with one extent.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import io
import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_allocnewwait_grants as e2788
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

CTX_WRAPPER, WAIT_WRAPPER = e2788.CTX_WRAPPER, e2788.WAIT_WRAPPER
OPEN = 0x63940978
OPEN_KEYS = [(0x6394099C, "movs", "r3, #5"), (0x6394099E, "strh.w", "r3, [sp, #0xc]"),   # opcode 5
             (0x639409B4, "strh.w", "r5, [sp, #0xe]"), (0x639409F2, "bl", "#0x635dd770")]
OPENER = (0x638B5E0E, 0x62, [(0x638B5E1A, "movs", "r3, #5"), (0x638B5E1C, "mov", "r0, r1"), (0x638B5E1E, "str", "r3, [sp]"),
                             (0x638B5E20, "movs", "r1, #0"), (0x638B5E22, "mov.w", "r2, #-1"), (0x638B5E26, "add", "r3, sp, #8"),
                             (0x638B5E28, "bl", "#0x63940978")])
# dmm.ko .rodata offsets of the async dispatch table, by opcode
DISPATCH = {0x84: "dmm_ctrl_AllocUnitNewHdlr", 0x94: "dmm_ctrl_OpenUnitHdlr", 0xE4: "dmm_ctrl_GetUnitMaxAllocHdlr"}

# unit -> (sites [(owner, size, site, unit setter, mode setter)], Open grant (PA, size))
UNITS = {
    0x50B0B: ([(0x635CD708, 0x728, 0x635CD792, 0x635CD78C, 0x635CD78E), (0x638C4A54, 0x532, 0x638C4B72, 0x638C4B6C, 0x638C4B6E),
               (0x638D34F4, 0x670, 0x638D35BA, 0x638D35B4, 0x638D35B6), (0x638D6CCC, 0xBC, 0x638D6CEC, 0x638D6CE6, 0x638D6CE8),
               (0x638D8EFC, 0xAC, 0x638D8F1A, 0x638D8F14, 0x638D8F16)], (0x19136800, 0x3F4800)),
    0x29A: ([(0x638C2004, 0x114, 0x638C202E, 0x638C2026, 0x638C202A)], (0x3EAFB000, 0x280)),
    0x2AA: ([(0x638C2CD0, 0x1DC, 0x638C2D1A, 0x638C2D12, 0x638C2D16)], (0x3EAFB280, 0xF00)),
    0x2AB: ([(0x638C60FC, 0x1A8, 0x638C6130, 0x638C6128, 0x638C612C), (0x638C62A4, 0xA4, 0x638C62D6, 0x638C62CE, 0x638C62D2)],
            (0x11E79C00, 0xA0800)),
    0x170D0B: ([(0x638C8934, 0x31C, 0x638C8998, 0x638C8992, 0x638C8994), (0x638C9320, 0x294, 0x638C9384, 0x638C937E, 0x638C9380),
                (0x638C9C44, 0x148, 0x638C9C6E, 0x638C9C68, 0x638C9C6A)], (0x16E0E000, 0x151000)),
    0x50B0C: ([(0x638C8D24, 0x254, 0x638C8DC8, 0x638C8DC2, 0x638C8DC4), (0x638D6BBC, 0x110, 0x638D6BE6, 0x638D6BE0, 0x638D6BE2)],
              (0x11DFA000, 0x9800)),
    0x170D0C: ([(0x638C904C, 0x200, 0x638C90B6, 0x638C90B0, 0x638C90B2), (0x638C99CC, 0x138, 0x638C99E4, 0x638C99DE, 0x638C99E0),
                (0x638C9B04, 0x140, 0x638C9B24, 0x638C9B1E, 0x638C9B20)], (0x1774C000, 0x8000)),
    0x23D: ([(0x638CF274, 0xA4, 0x638CF2A6, 0x638CF29E, 0x638CF2A2)], (0x1174B580, 0x2000)),
    0x131: ([(0x638D2D0C, 0x240, 0x638D2D46, 0x638D2D3E, 0x638D2D42)], (0x1A000000, 0x4E4000)),
    0x2A9: ([(0x638D31D4, 0x320, 0x638D31F6, 0x638D31EC, 0x638D31F2)], (0x1BD95000, 0x455380)),
    0x2A8: ([(0x638D31D4, 0x320, 0x638D32C0, 0x638D32AC, 0x638D32B0)], (0x11FC9A00, 0x80000)),
    0x1E0: ([(0x638D34F4, 0x670, 0x638D3606, 0x638D35FE, 0x638D3602)], (0x1B195000, 0x100000)),
    0x50B2E: ([(0x638D6FF0, 0x114, 0x638D7056, 0x638D704C, 0x638D704E)], (0x14E90000, 0x96000)),
    0x22B: ([(0x638D8FA8, 0x2B0, 0x638D8FE4, 0x638D8FDC, 0x638D8FE0)], (0x17784000, 0x7D00)),
}
CONTROL = (0x2B5, (0x1173C580, 0xF000))   # live QEMU row (E0878): pa=0x1173c580, sz=0xf000


def _alloc_then_open(unit: int) -> dict:
    """AllocNewWait(unit, mode 0) with DMM_RECEIVE_LOOP, then Open(handle, 0, -1, out, 5) in the same VM."""
    captured = {}
    original = e2783._build_vm

    def capture():
        captured["vm"] = original()
        return captured["vm"]

    e2783._build_vm = capture
    try:
        alloc = e2788._replay(WAIT_WRAPPER, (unit, 0, 0, 0xFFFFFFFF), None)
    finally:
        e2783._build_vm = original
    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, _dmm = captured["vm"]
    out = s2d.SCRATCH + 0x1C000
    mu.mem_write(out, b"\0" * 0x80)
    stub_hits.clear()
    ret = call_fn(OPEN | 1, alloc["handle"], 0, 0xFFFFFFFF, out, stack4=5)
    raw = bytes(mu.mem_read(out, 0x30))
    status, _z, handle, kind, n = struct.unpack_from("<5H", raw, 0)
    extents = [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 4))]
    return {"alloc": alloc, "ret": ret, "status": status, "handle": handle, "kind": kind, "n": n, "extents": extents,
            "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamMode0OpenGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {CTX_WRAPPER, OPEN})
        cls.runs = {unit: _alloc_then_open(unit) for unit in UNITS}
        cls.control = _alloc_then_open(CONTROL[0])

    def test_open_is_opcode_5_and_dispatches_to_open_unit(self):
        by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, OPEN, 0x158)}
        for addr, mnemonic, op_str in OPEN_KEYS:
            self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        from elftools.elf.elffile import ELFFile

        raw = (s2d._find_extracted_tar_root() / "0700_part_image/dev/nflasha15_unpacked/kmod/dmm.ko").read_bytes()
        elf = ELFFile(io.BytesIO(raw))
        symtab = elf.get_section_by_name(".symtab")
        rodata = {r["r_offset"]: symtab.get_symbol(r["r_info_sym"]).name
                  for r in elf.get_section_by_name(".rel.rodata").iter_relocations()}
        for offset, name in DISPATCH.items():
            self.assertEqual(rodata[offset], name, hex(offset))
        self.assertEqual((0x94 - 0x80) // 4, 5)

    def test_opener_arguments(self):
        fn, size, keys = OPENER
        by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
        for addr, mnemonic, op_str in keys:
            self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        self.assertIn(0x638B5E28, self.callers[OPEN])

    def test_sites_request_the_unit_in_mode_0(self):
        for unit, (sites, _g) in UNITS.items():
            for fn, size, site, unit_at, mode_at in sites:
                key = (hex(unit), hex(site))
                self.assertIn(site, self.callers[CTX_WRAPPER], key)
                insns = e2780._insns(self.img, fn, size)
                by_addr = {i.address: i for i in insns}
                self.assertEqual((by_addr[site].mnemonic, by_addr[site].op_str), ("bl", "#0x638e7830"), key)
                setter = by_addr[unit_at]
                if setter.mnemonic == "ldr":
                    self.assertTrue(setter.op_str.startswith("r1, [pc, #"), key)
                    lit = ((unit_at + 4) & ~3) + int(setter.op_str.split("#")[1].rstrip("]"), 16)
                    self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], unit, key)
                else:
                    self.assertEqual(setter.op_str, f"r1, #{unit:#x}", key)
                self.assertEqual((by_addr[mode_at].mnemonic, by_addr[mode_at].op_str), ("movs", "r2, #0"), key)
                lo = min(unit_at, mode_at)
                self.assertEqual(e2780._entries(insns, lo, site), set(), key)
                self.assertEqual(e2785._unexpected_writers(insns, lo, site, ("r1", "r2"), {unit_at, mode_at}), [], key)

    def _assert_opened(self, run, extent, key):
        alloc = run["alloc"]
        self.assertEqual((alloc["ret"], alloc["handle"], alloc["n"], alloc["runs"]), (0, 0x0403, 0, 1), key)
        self.assertEqual(alloc["dmm"]["dmm_ctrl_AllocUnitNewHdlr"], 1, key)
        self.assertLessEqual(set(alloc["imports"]), e2788.DECLARED_IMPORTS, key)
        self.assertEqual((run["ret"], run["status"], run["handle"], run["kind"], run["n"]), (0, 0x8005, 0x0403, 0x55, 1), key)
        self.assertEqual(run["extents"], [extent], key)
        self.assertEqual(run["stub_hits"], [], key)

    def test_control_matches_its_live_row(self):
        self._assert_opened(self.control, CONTROL[1], hex(CONTROL[0]))

    def test_units_open_with_one_extent(self):
        for unit, (_sites, extent) in UNITS.items():
            self._assert_opened(self.runs[unit], extent, hex(unit))


if __name__ == "__main__":
    unittest.main()
