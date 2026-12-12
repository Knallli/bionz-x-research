"""D2B: the av-cam id -> unit switch 0x636c9004 and the request that follows it (E2804).

``0x636c9004(ctx, id, out)`` maps ``id`` (1..0x3b) to a DMM unit with a ``tbh`` (each case loads the unit into
``r3`` and joins ``str r3, [r2]; movs r0, #0; bx lr`` at ``0x636c91aa``; out-of-range ids give ``0xe0b00``).
``0x63c69cee(ctx, id, out1, out2, [sp])`` calls it, puts the unit at the head of a descriptor and calls
``0x636ca324``, which builds AllocUnitNew at ``sp+0x208`` (opcode 1, the unit at ``+4``, -1 at ``+0xc``, a
halfword cookie at ``+0x14`` and a halfword mode at ``+0x16``) and sends it through ``0x63a92a88`` to
ORIL ``0x635dd404`` on ``dmm.ko``'s queue, served synchronously (no replay contract).

Replay: ``0x63c69cee`` with each id; the request each run actually sends is recorded (opcode 1, the
switch's unit, mode 4, which grants like mode 1, E2800) and ``dmm.ko``'s reply is read from it. Controls:
id 1 (``0xe0b00``), 4 (``0x50b0b``) and 5 (``0x50b0c``) give the sizes E2788 and E2791 recorded. Ids
``0x30``..``0x35`` (``0x261``..``0x25c``) are refused (handle ``0xffff``) under rule 0 and under every
rule av-cam can set (E2793); they are not promoted.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783

SWITCH, TBH, TABLE, TAIL = 0x636C9004, 0x636C900C, 0x636C9010, 0x636C91AA
CALLER, BUILDER, SEND = 0x63C69CEE, 0x636CA324, 0x635DD404
S = s2d.SCRATCH

SWITCH_KEYS = [(0x636C9004, "subs", "r1, #1"), (0x636C9006, "cmp", "r1, #0x3a"), (0x636C9008, "bhi.w", "#0x636c91b0"),
               (TBH, "tbh", "[pc, r1, lsl #1]"), (TAIL, "str", "r3, [r2]"), (0x636C91AC, "movs", "r0, #0"),
               (0x636C91AE, "bx", "lr")]
CALLER_KEYS = [(0x63C69CF2, "mov", "r4, r1"), (0x63C69D00, "mov", "r1, r4"), (0x63C69D02, "add", "r2, sp, #0x68"),
               (0x63C69D04, "bl", "#0x636c9004"), (0x63C69D26, "ldr", "r3, [sp, #0x68]"), (0x63C69D28, "add", "r1, sp, #0x5c"),
               (0x63C69D30, "str", "r3, [sp, #0x5c]"), (0x63C69D36, "bl", "#0x636ca324")]
BUILDER_KEYS = [(0x636CA330, "mov", "r7, r1"), (0x636CA3EA, "ldr", "r3, [r7]"), (0x636CA3EC, "movs", "r0, #1"),
                (0x636CA3F2, "strh.w", "r0, [sp, #0x208]"), (0x636CA3F8, "str", "r3, [sp, #0x20c]"),
                (0x636CA402, "mov.w", "r3, #-1"), (0x636CA406, "str", "r3, [sp, #0x214]"),
                (0x636CA40C, "strh.w", "r2, [sp, #0x21c]"), (0x636CA410, "strh.w", "r3, [sp, #0x21e]"),
                (0x636CA41A, "add", "r1, sp, #0x208"), (0x636CA420, "bl", "#0x63a92a88")]

# id -> (unit, grant (PA, size)); promoted units
GRANTS = {
    0x08: (0x152A48, (0x0A000000, 0x2000000)), 0x0A: (0x161148, (0x0A000000, 0x1000000)),
    0x0B: (0x160B48, (0x0A000000, 0x2000000)), 0x0D: (0x152B48, (0x0A000000, 0x2000000)),
    0x0F: (0x152B02, (0x0A000000, 0x400000)), 0x10: (0x153154, (0x1A000000, 0x96000)),
    0x11: (0x153156, (0x1B479000, 0x12C000)), 0x12: (0x153152, (0x1AA3C800, 0x96000)),
    0x13: (0x153155, (0x1A096000, 0x9A6800)), 0x14: (0x153157, (0x1B5A5000, 0x9A6800)),
    0x15: (0x153153, (0x1AAD2800, 0x9A6800)), 0x16: (0x153216, (0x0A000000, 0x1200000)),
    0x17: (0x155316, (0x0C000000, 0x100000)), 0x1A: (0x80153316, (0xFE000000, 0x271780)),
    0x1B: (0x152A02, (0x0A000000, 0x400000)), 0x1C: (0x152A49, (0x0A000000, 0x3200000)),
    0x1D: (0x155502, (0x0A000000, 0x400000)), 0x1E: (0x17C, (0x0A000000, 0x800000)),
    0x1F: (0x1A5, (0x0A000000, 0x2000000)), 0x21: (0x1B3, (0x0A000000, 0x3000000)),
    0x22: (0x1B4, (0x0A000000, 0x3000000)), 0x25: (0x257, (0x11E53C00, 0x9800)),
    0x26: (0x235, (0x0A000000, 0x800000)), 0x28: (0x28F, (0x0AE8F400, 0x480000)),
    0x29: (0x28E, (0x0A000000, 0x3000000)), 0x2A: (0x290, (0x0B30F400, 0x200000)),
    0x2B: (0x291, (0x0B50F400, 0x320A0)), 0x2C: (0x14F, (0xFE271780, 0x400)),
    0x2D: (0x15A, (0x1B595000, 0x400000)), 0x2E: (0x2BA, (0x0A000000, 0x4800000)),
    0x2F: (0x2BB, (0x0A000000, 0x4800000)), 0x36: (0x2F2, (0x0A000000, 0x2800000)),
    0x37: (0x2F1, (0x0A000000, 0x2800000)), 0x38: (0x294, (0x0AF88F00, 0xFD400)),
    0x39: (0x33B, (0x0A000000, 0x5400000)), 0x3A: (0x33C, (0x0A000000, 0x5400000)),
    0x3B: (0x3A5, (0x11D70000, 0x20000)),
}
CONTROLS = {0x01: (0xE0B00, (0x1096C700, 0x1000)), 0x04: (0x50B0B, (0x19136800, 0x3F4800)),
            0x05: (0x50B0C, (0x11DFA000, 0x9800))}
REFUSED = {0x30: 0x261, 0x31: 0x260, 0x32: 0x25F, 0x33: 0x25E, 0x34: 0x25D, 0x35: 0x25C}


def _case_unit(img: bytes, ident: int) -> int:
    from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

    target = TABLE + 2 * struct.unpack_from("<H", img, TABLE + 2 * (ident - 1) - s2d.ORIL_BASE)[0]
    first = next(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(img[target - s2d.ORIL_BASE:target - s2d.ORIL_BASE + 4], target))
    assert first.op_str.startswith("r3, "), (hex(ident), first.mnemonic, first.op_str)
    if first.mnemonic == "ldr":
        lit = ((target + 4) & ~3) + int(first.op_str.split("#")[1].rstrip("]"), 16)
        return struct.unpack_from("<I", img, lit - s2d.ORIL_BASE)[0]
    return int(first.op_str.split("#")[1], 0)


def _request(ident: int) -> dict:
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R1

    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, _dmm = e2783._build_vm()
    sent = []

    def at_send(u, *_):
        msg = u.reg_read(UC_ARM_REG_R1)
        sent.append((msg, bytes(u.mem_read(msg, 0x18))))

    mu.hook_add(UC_HOOK_CODE, at_send, begin=SEND, end=SEND)
    for page in (S + 0x1B000, S + 0x1C000, S + 0x1D000, S + 0x1E000):
        mu.mem_write(page, b"\0" * 0x100)
    stub_hits.clear()
    ret = call_fn(CALLER | 1, S + 0x1C000, ident, S + 0x1D000, S + 0x1E000, stack4=S + 0x1B000)
    msg, request = sent[0]
    raw = bytes(mu.mem_read(msg, 0x50))
    n = struct.unpack_from("<H", raw, 8)[0]
    return {"ret": ret, "sends": len(sent), "opcode": struct.unpack_from("<H", request, 0)[0],
            "req_unit": struct.unpack_from("<I", request, 4)[0], "mode": struct.unpack_from("<H", request, 0x16)[0],
            "status": struct.unpack_from("<H", raw, 0)[0], "handle": struct.unpack_from("<H", raw, 4)[0], "n": n,
            "extents": [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 4))],
            "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamUnitSwitchGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {SWITCH, BUILDER})
        cls.runs = {i: _request(i) for i in (*GRANTS, *CONTROLS, *REFUSED)}

    def test_code(self):
        for fn, size, keys in ((SWITCH, 0x1B0, SWITCH_KEYS), (CALLER, 0x50, CALLER_KEYS), (BUILDER, 0x100, BUILDER_KEYS)):
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        self.assertIn(0x63C69D04, self.callers[SWITCH])
        self.assertIn(0x63C69D36, self.callers[BUILDER])

    def test_switch_cases(self):
        for ident, (unit, _g) in {**GRANTS, **CONTROLS}.items():
            self.assertEqual(_case_unit(self.img, ident), unit, hex(ident))
        for ident, unit in REFUSED.items():
            self.assertEqual(_case_unit(self.img, ident), unit, hex(ident))

    def test_requests_and_grants(self):
        for ident, (unit, extent) in {**GRANTS, **CONTROLS}.items():
            run, key = self.runs[ident], (hex(ident), hex(unit))
            self.assertEqual((run["ret"], run["sends"], run["opcode"], run["req_unit"], run["mode"]), (0, 1, 1, unit, 4), key)
            self.assertEqual((run["status"], run["handle"], run["n"], run["extents"]), (0x8001, 0x0403, 1, [extent]), key)
            self.assertEqual(run["stub_hits"], [], key)

    def test_refused_ids(self):
        for ident, unit in REFUSED.items():
            run = self.runs[ident]
            self.assertEqual((run["req_unit"], run["mode"], run["handle"], run["n"]), (unit, 4, 0xFFFF, 0), hex(ident))
            self.assertNotEqual(run["ret"], 0, hex(ident))


if __name__ == "__main__":
    unittest.main()
