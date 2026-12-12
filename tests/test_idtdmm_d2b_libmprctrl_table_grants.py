"""D2B: libmprctrl.so's per-mode unit tables, requested with av-cam's synchronous message (E2798).

``libmprctrl.so`` is not loaded in the 7-binary VM. Its ``DmmAccess::GetDmmExtList``
(``.text+0x20334``) walks a unit table chosen by ``DmmAccess::UnitTypeTableSelect(mode)``
(``0x1f74c``, a 45-case ``tbh``) and, for each 12-byte entry, sends ``dmm.ko`` an
AllocUnitNew message on queue ``0x0061003c``:

* opcode 1 at ``+0``; the entry's unit at ``+4``; ``sl`` at ``+8`` (0 on this path: the
  send block is reached only through ``cmp.w sl, #0; beq``); -1 at ``+0xc``;
  a halfword cookie at ``+0x14``; mode 1 at ``+0x16``.

av-cam's ``0x63a7d834`` (E2794) sends the same message with ``+8 = r1`` and ``+0x14 = 0``.
E2796 showed ``+8`` does not change the grant; this test shows that ``+0x14`` is only
echoed back (reply ``+6``) and does not change it either. So each library unit is
replayed by sending that message through av-cam's wrapper into the original ``dmm.ko``
(a message-equivalent replay: the library's own code is not executed).

The tables are read by running the library's original ``UnitTypeTableSelect`` in a
standalone Unicorn instance for modes ``0..0x2c``; an entry list ends at the entry whose
``+0xa`` halfword is ``0xffff``.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import io
import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783

A, SEND = 0x63A7D834, 0x635DD404
LIB = "0700_part_image/dev/nflasha15_unpacked/lib/libmprctrl.so"
SELECT, MODES = 0x1F74C, 0x2D
# GetDmmExtList's send block (Thumb)
SEND_BLOCK = [(0x203F4, "cmp.w", "sl, #0"), (0x203F8, "beq", "#0x20414"), (0x20422, "movs", "r1, #1"),
              (0x20424, "strh.w", "r1, [r8]"), (0x20428, "ldr", "r3, [r5]"), (0x2042E, "str.w", "r3, [r8, #4]"),
              (0x20432, "mov.w", "r3, #-1"), (0x20436, "str.w", "sl, [r8, #8]"), (0x2043A, "str.w", "r3, [r8, #0xc]"),
              (0x2044A, "strh.w", "r2, [r8, #0x14]"), (0x20446, "movs", "r3, #1"), (0x20450, "strh.w", "r3, [r8, #0x16]")]

# unit -> (extent count, first extent (PA, size)) from the replay
GRANTS = {
    0x158: (1, (0x1C02E000, 0x300000)), 0x189: (4, (0x1A000000, 0xB00000)), 0x1A3: (1, (0x87000000, 0xC00000)),
    0x1A4: (1, (0x1A000000, 0x3000000)), 0x1BE: (1, (0x1A000000, 0x300000)), 0x1BF: (1, (0x1A000000, 0x3000000)),
    0x2BC: (1, (0x87000000, 0xF000000)), 0x2BD: (1, (0x1A152000, 0x480000)), 0x2BE: (1, (0x1A000000, 0x3000000)),
    0x2BF: (1, (0x87000000, 0x2000000)), 0x2C0: (1, (0x1CD00000, 0x80000)), 0x2C1: (1, (0x1A000000, 0x4400000)),
    0x2C6: (1, (0x1A5D2000, 0x800000)), 0x311: (1, (0x1A000000, 0x3000000)), 0x321: (1, (0x87000000, 0xF000000)),
    0x328: (4, (0x1A000000, 0xD00000)), 0x329: (4, (0x1A000000, 0x2500000)), 0x336: (1, (0x87000000, 0xF000000)),
    0x337: (1, (0x1A000000, 0x3000000)), 0x342: (1, (0x87000000, 0xF000000)), 0x343: (1, (0x1A000000, 0x3000000)),
    0x399: (1, (0x1A000000, 0x3000000)), 0x39A: (1, (0x1A000000, 0x3000000)), 0x39B: (1, (0x1A000000, 0x3000000)),
    0x3AB: (1, (0x11DF8000, 0x1000)), 0x3C2: (1, (0x1A000000, 0x1C00000)), 0x3C3: (1, (0x1A000000, 0x1C00000)),
    0x3C4: (1, (0x84000000, 0x1800000)), 0x3C6: (1, (0x85800000, 0x1800000)), 0x3CE: (1, (0x1B9BC000, 0xA00000)),
    0x3CF: (1, (0x1B1BC000, 0x800000)), 0x80F1A: (1, (0x87000000, 0x800000)), 0x80F1B: (1, (0x87800000, 0x500000)),
    0x80F1C: (1, (0x87000000, 0x500000)), 0x80F1D: (1, (0x84000000, 0x500000)), 0x8101A: (1, (0x1CD80000, 0x80000)),
    0x8101B: (1, (0x1CE00000, 0x80000)), 0x8101C: (1, (0x1A052000, 0x80000)), 0x8101D: (1, (0x1A0D2000, 0x80000)),
    0x8105C: (1, (0x1C32E000, 0x500000)), 0x8111E: (1, (0x1A000000, 0x1400000)), 0x8111F: (6, (0x1A000000, 0x4AAAAA)),
    0x81120: (2, (0x1A000000, 0xE00000)), 0x81123: (3, (0x1A000000, 0x800000)), 0x81159: (1, (0x1A000000, 0x1800000)),
    0x8120C: (1, (0x3E566000, 0x100000)), 0x81227: (1, (0x3E666000, 0x80000)), 0x8122A: (1, (0x1A984000, 0x200000)),
    0x8122B: (1, (0x1CA80000, 0x280000)), 0x8125B: (1, (0x1B1D2000, 0x600000)), 0x30000003: (1, (0x1A000000, 0x1C00000)),
    0x30000004: (1, (0x1A000000, 0x1C00000)), 0x30000007: (1, (0x1A000000, 0x3000000)),
}
NOT_D2B_PENDING = 8   # the tables hold 61 units; 8 were already SPEC_READY


def _library():
    raw = (s2d._find_extracted_tar_root() / LIB).read_bytes()
    from elftools.elf.elffile import ELFFile

    return raw, ELFFile(io.BytesIO(raw))


def _tables():
    """Run the library's UnitTypeTableSelect for every mode and walk the returned tables."""
    from unicorn import UC_ARCH_ARM, UC_MODE_THUMB, UC_PROT_ALL, Uc
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_SP

    _raw, elf = _library()
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    for seg in elf.iter_segments():
        if seg["p_type"] == "PT_LOAD":
            lo = seg["p_vaddr"] & ~0xFFF
            hi = (seg["p_vaddr"] + seg["p_memsz"] + 0xFFF) & ~0xFFF
            mu.mem_map(lo, hi - lo, UC_PROT_ALL)
            mu.mem_write(seg["p_vaddr"], seg.data())
    mu.mem_map(0x70000000, 0x10000)
    ret = 0x70008000
    tables, units = {}, {}
    for mode in range(MODES):
        mu.reg_write(UC_ARM_REG_SP, 0x7000F000)
        mu.reg_write(UC_ARM_REG_R0, mode)
        mu.reg_write(UC_ARM_REG_LR, ret | 1)
        mu.emu_start(SELECT | 1, ret, count=10_000)
        tables[mode] = table = mu.reg_read(UC_ARM_REG_R0)
        if not table:
            continue
        for index in range(400):
            entry = table + 12 * index
            if struct.unpack("<H", bytes(mu.mem_read(entry + 0xA, 2)))[0] == 0xFFFF:
                break
            units.setdefault(struct.unpack("<I", bytes(mu.mem_read(entry, 4)))[0], set()).add(mode)
    return tables, units


def _send(unit: int, cookie: int = 0) -> dict:
    """av-cam 0x63a7d834(unit, 0, out); the message's +0x14 is set to ``cookie`` before the send."""
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R1

    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, _dmm = e2783._build_vm()
    sent = []

    def at_send(u, *_):
        msg = u.reg_read(UC_ARM_REG_R1)
        u.mem_write(msg + 0x14, struct.pack("<H", cookie))
        sent.append(msg)

    mu.hook_add(UC_HOOK_CODE, at_send, begin=SEND, end=SEND)
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x40)
    stub_hits.clear()
    ret = call_fn(A | 1, unit, 0, out)
    raw = bytes(mu.mem_read(sent[0], 0x50))
    status, _err, handle, echo, n = struct.unpack_from("<HHHHH", raw, 0)
    extents = [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 8))]
    return {"ret": ret, "status": status, "handle": handle, "echo": echo, "n": n, "extents": extents,
            "unit": struct.unpack_from("<I", raw, 0xC)[0], "stub_hits": list(stub_hits)}


class TestIdtdmmD2bLibmprctrlTableGrants(unittest.TestCase):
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
        cls.tables, cls.units = _tables()
        cls.runs = {u: _send(u) for u in GRANTS}
        cls.cookie = {c: _send(0x8105C, c) for c in (1, 0x30)}

    def test_get_dmm_ext_list_sends_allocunitnew(self):
        from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

        raw, elf = _library()
        text = elf.get_section_by_name(".text")
        start = 0x203F4
        body = raw[text["sh_offset"] + (start - text["sh_addr"]):text["sh_offset"] + (0x20456 - text["sh_addr"])]
        found = {i.address: (i.mnemonic, i.op_str) for i in Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(body, start)}
        for addr, mnemonic, op_str in SEND_BLOCK:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))

    def test_tables_hold_the_units(self):
        self.assertEqual(sum(1 for t in self.tables.values() if t), MODES - 2)   # modes 5 and 8 have no table
        self.assertEqual(len(self.units), len(GRANTS) + NOT_D2B_PENDING)
        self.assertLessEqual(set(GRANTS), set(self.units))

    def test_cookie_is_echoed_and_does_not_change_the_grant(self):
        base = self.runs[0x8105C]
        for cookie, run in self.cookie.items():
            self.assertEqual(run["echo"], cookie)
            self.assertEqual((run["n"], run["extents"]), (base["n"], base["extents"]))

    def test_units_are_granted(self):
        for unit, (n, first) in GRANTS.items():
            run, key = self.runs[unit], hex(unit)
            self.assertEqual((run["ret"], run["status"], run["handle"], run["unit"]), (0, 0x8001, 0x0403, unit), key)
            self.assertEqual((run["n"], run["extents"][0]), (n, first), key)
            self.assertEqual(run["stub_hits"], [], key)


if __name__ == "__main__":
    unittest.main()
