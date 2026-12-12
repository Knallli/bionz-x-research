"""D2B: AllocUnitRendezvous requests through 0x63940c50 (E2803).

``0x63940c50(this, unit, key, count, [sp] flag, [sp+4] rule)`` calls ``0x6394040c(unit, key, count, flag,
[sp] out, [sp+4] rule)``, which builds opcode ``0xc`` (``dmm.ko``'s dispatch table: AllocUnitRendezvous,
E2789/E2791) with the unit at ``+4``, the key at ``+8``, the flag at ``+0xc`` and the count at ``+0x16``, and
calls ``dmm.ko`` synchronously through ``0x635dd770``, like AllocNew.

Seven av-cam sites pass a constant unit and ``count = movs r3, #1``: ``0x293`` (four sites in
``0x6391ae64``), ``0x20221c`` (two sites) and ``0x6190e`` (``0x639121bc`` in ``0x63911240``). The key is
``r0 << 8`` of a value computed at run time; the flag and rule come from registers at the ``0x293`` and
``0x20221c`` sites. The replay shows the grant does not depend on the key, the flag or the rule.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest
from collections import Counter

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

WRAP, BODY = 0x63940C50, 0x6394040C
CALL_SP = 0x01F00000 + 0x1BF00   # s2d call_fn's stack pointer (threads + 0x1BF00)

CODE = {
    WRAP: (0x1E, [(0x63940C54, "mov", "r5, r1"), (0x63940C58, "ldrh.w", "r1, [sp, #0x8c]"), (0x63940C5E, "stm.w", "sp, {r0, r1}"),
                  (0x63940C62, "mov", "r1, r2"), (0x63940C64, "mov", "r0, r5"), (0x63940C66, "mov", "r2, r3"),
                  (0x63940C68, "ldr", "r3, [sp, #0x88]"), (0x63940C6A, "bl", "#0x6394040c")]),
    BODY: (0x80, [(0x63940412, "mov", "r7, r1"), (0x63940414, "mov", "r5, r0"), (0x6394041A, "mov", "r6, r2"),
                  (0x63940424, "mov", "r8, r3"), (0x63940430, "movs", "r3, #0xc"), (0x63940432, "strh.w", "r3, [sp, #0xc]"),
                  (0x63940446, "str", "r7, [sp, #0x14]"), (0x63940448, "str", "r5, [sp, #0x10]"),
                  (0x6394044A, "str.w", "r8, [sp, #0x18]"), (0x6394044E, "strh.w", "r6, [sp, #0x22]")]),
}
BODY_SEND = (0x63940488, "bl", "#0x635dd770")

OWNER_293 = (0x6391AE64, 0x2970)
OWNER_6190E = (0x63911240, 0x1F6C)
# unit -> sites [(owner, size, site, unit setter (None: literal load), count setter, key setter)]
SITES = {
    0x293: [(*OWNER_293, s, s - 0x1C, s - 0x18, s - 0x6) for s in (0x6391BFE2, 0x6391C41C, 0x6391C838, 0x6391CD9A)],
    0x20221C: [(*OWNER_293, 0x6391C8CC, 0x6391C8C2, 0x6391C8C6, 0x6391C8C4),
               (*OWNER_293, 0x6391CE2E, 0x6391CE24, 0x6391CE28, 0x6391CE26)],
    0x6190E: [(*OWNER_6190E, 0x639121BC, 0x639121B0, 0x639121BA, 0x639121B8)],
}
GRANTS = {0x293: (0x1C7C1180, 0x184400), 0x20221C: (0x0A000000, 0x6540), 0x6190E: (0x3C000000, 0xD2F00)}
VARIANTS = ((0x100, 0, 5), (0x200, 0xFFFFFFFF, 0))   # (key, flag, rule)


def _rendezvous(unit: int, key: int, flag: int, rule: int) -> dict:
    from unicorn import UC_HOOK_CODE

    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, dmm = e2783._build_vm()
    by_addr = {v & ~1: k for k, v in dmm.items()}
    hits = Counter()
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: hits.update([by_addr[a]]) if a in by_addr else None,
                begin=e2783.DMM_BASE, end=e2783.DMM_BASE + 0x1FFFFF)
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x80)
    mu.mem_write(CALL_SP + 4, struct.pack("<I", rule))   # the second stack argument
    stub_hits.clear()
    ret = call_fn(BODY | 1, unit, key, 1, flag, stack4=out)
    raw = bytes(mu.mem_read(out, 0x30))
    n = raw[8]
    return {"ret": ret, "handle": struct.unpack_from("<H", raw, 4)[0], "n": n,
            "extents": [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 4))],
            "dmm": hits, "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamRendezvousGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {WRAP})[WRAP]
        cls.owners = {fn: e2780._insns(cls.img, fn, size) for fn, size in (OWNER_293, OWNER_6190E)}
        cls.runs = {(u, v): _rendezvous(u, *v) for u in GRANTS for v in VARIANTS}

    def test_wrapper_and_body(self):
        for fn, (size, keys) in CODE.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        body = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, BODY, 0x90)}
        self.assertEqual(body[BODY_SEND[0]], BODY_SEND[1:])

    def test_sites(self):
        for unit, sites in SITES.items():
            for fn, _size, site, unit_at, count_at, key_at in sites:
                key = (hex(unit), hex(site))
                self.assertIn(site, self.callers, key)
                insns = self.owners[fn]
                by_addr = {i.address: i for i in insns}
                self.assertEqual((by_addr[site].mnemonic, by_addr[site].op_str), ("bl", f"#{WRAP:#x}"), key)
                setter = by_addr[unit_at]
                if setter.mnemonic == "ldr":
                    lit = ((unit_at + 4) & ~3) + int(setter.op_str.split("#")[1].rstrip("]"), 16)
                    self.assertTrue(setter.op_str.startswith("r1, [pc, #"), key)
                    self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], unit, key)
                else:
                    self.assertEqual((setter.mnemonic, setter.op_str), ("movw", f"r1, #{unit:#x}"), key)
                self.assertEqual((by_addr[count_at].mnemonic, by_addr[count_at].op_str), ("movs", "r3, #1"), key)
                self.assertTrue(by_addr[key_at].op_str.startswith("r2, "), key)
                lo = min(unit_at, count_at, key_at)
                self.assertEqual(e2780._entries(insns, lo, site), set(), key)
                # The last writes to r1 and r3 before the call are the unit and count setters.
                self.assertEqual(e2785._unexpected_writers(insns, lo, site, ("r1", "r3"), {unit_at, count_at}), [], key)

    def test_grants_do_not_depend_on_key_flag_or_rule(self):
        for unit, extent in GRANTS.items():
            for v in VARIANTS:
                run, key = self.runs[(unit, v)], (hex(unit), v)
                self.assertEqual((run["ret"], run["handle"], run["n"], run["extents"]), (0, 0x0403, 1, [extent]), key)
                self.assertEqual(run["dmm"]["dmm_ctrl_AllocUnitRendezvousHdlr"], 1, key)
                self.assertEqual(run["stub_hits"], [], key)


if __name__ == "__main__":
    unittest.main()
