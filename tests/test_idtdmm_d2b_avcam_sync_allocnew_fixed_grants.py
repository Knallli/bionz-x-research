"""D2B: fixed-unit synchronous AllocUnitNew wrappers and register-r1 sites (E2796).

More of E2795's opcode-1 synchronous senders:

* ``0x636dabc8`` always requests ``0x159`` (``movw r3, #0x159; str r3, [r0, #4]``) and
  checks that the reply size is ``0x10000``;
* ``0x636da348`` always requests ``0x3cd`` and checks a reply size of ``0x10``;
* ``0x639f9190`` always requests ``0x50e16`` (literal word) with ``+0xc = 0x2710``;
* ``0x63a197cc(r0, unit, out1, out2, [sp] mode)`` writes the mode ``[sp] | 1``;
  ``0x63a0f960`` passes ``0x397`` with ``[sp] = 0x10``, so mode ``0x11``.

The ``+8`` field (``r1`` of ``0x63a7d834`` / ``0x6373380c``) does not change the grant:
``0x272`` (E2794), ``0x2f8`` and ``0x60b0d`` get the same reply for ``r1 = 0`` and
``0x5a5a5a5a``. So the sites that pass ``r1`` in a register are replayable:
``0x2f8`` (``0x63a7d834``, mode 1) and ``0x60b0d`` (``0x6373380c``, mode 0, then Open as in
E2791).

The replay records the message buffer each wrapper passes to ORIL ``0x635dd404`` and
reads ``dmm.ko``'s reply from it (``+0`` status, ``+4`` handle, ``+8`` extents, ``+0xc`` unit,
``+0x10`` PA, ``+0x14`` size). No replay contract is needed (E2794).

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

SEND, OPEN = 0x635DD404, 0x63940978
A, E = 0x63A7D834, 0x6373380C
S = s2d.SCRATCH

# fixed-unit wrappers: fn -> (size, key instructions, how to call (args), unit, grant (PA, size))
FIXED = {
    0x636DABC8: (0xB0, [(0x636DABCC, "ldr", "r0, [pc, #0x9c]"), (0x636DABF0, "movs", "r1, #1"), (0x636DABF2, "movw", "r3, #0x159"),
                        (0x636DABF8, "strh", "r1, [r0]"), (0x636DABFA, "str", "r3, [r0, #4]"), (0x636DAC04, "strh", "r1, [r0, #0x16]"),
                        (0x636DAC0E, "bl", "#0x635dd404"), (0x636DAC2C, "cmp.w", "r2, #0x10000")],
                 (S + 0x1E000,), 0x159, (0x1A000000, 0x10000)),
    0x636DA348: (0x16C, [(0x636DA34C, "ldr", "r0, [pc, #0x138]"), (0x636DA37A, "strh", "r3, [r0]"), (0x636DA37C, "movw", "r3, #0x3cd"),
                         (0x636DA382, "str", "r3, [r0, #4]"), (0x636DA38C, "strh", "r3, [r0, #0x16]"), (0x636DA396, "bl", "#0x635dd404"),
                         (0x636DA3B0, "cmp", "r1, #0x10")],
                 (S + 0x1E000,), 0x3CD, (0x3EAFC180, 0x10)),
    0x639F9190: (0x16C, [(0x639F919C, "ldr", "r0, [pc, #0x118]"), (0x639F91B6, "strh", "r3, [r4]"), (0x639F91B8, "movw", "r3, #0x2710"),
                         (0x639F91BC, "str", "r3, [r4, #0xc]"), (0x639F91C0, "strh", "r3, [r4, #0x16]"), (0x639F91C2, "ldr", "r3, [pc, #0xf8]"),
                         (0x639F91C6, "str", "r3, [r4, #4]"), (0x639F91D0, "bl", "#0x635dd404")],
                 (0, 0), 0x50E16, (0x15EF8000, 0x680)),
}
LITERALS = {0x636DABCC: 0x0061003C, 0x636DA34C: 0x0061003C, 0x639F919C: 0x0061003C, 0x639F91C2: 0x50E16}
SELECTOR_LOOKUP = (0x639F872C, 0x14, [(0x639F872C, "cmp", "r0, #1"), (0x639F872E, "bhi", "#0x639f873c")])  # index 0 or 1

# 0x397 through 0x63a197cc at 0x63a0f960
UNIT_IN_R1 = (0x63A197CC, 0x80, [(0x63A197D0, "mov", "r7, r1"), (0x63A197FA, "ldr", "r3, [sp, #0x20]"),
                                 (0x63A197FE, "orr", "r3, r3, #1"), (0x63A19804, "str", "r7, [r4, #4]"),
                                 (0x63A1980A, "strh", "r3, [r4, #0x16]"), (0x63A19814, "bl", "#0x635dd404")])
SITE_0x397 = (0x63A0F900, 0x70, 0x63A0F960, [(0x63A0F950, "movw", "r1, #0x397"), (0x63A0F954, "movs", "r3, #0x10"),
                                              (0x63A0F956, "str", "r3, [sp]"), (0x63A0F960, "bl", "#0x63a197cc")])
GRANT_0x397 = (0x12049A00, 0x160000)

# register-r1 units: unit -> (wrapper, mode, sites [(fn, size, site, unit setter, r1 setter text)], grant)
REGISTER_R1 = {
    0x2F8: (A, 1, [(0x63A86C04, 0x200, 0x63A86CCC, 0x63A86CC4, 0x63A86CBE, "mov r1, r4")], (0x11DF9000, 0x1000)),
    0x60B0D: (E, 0, [(0x6373F8F8, 0x18C, 0x6373F984, 0x6373F97A, 0x6373F976, "mov r1, r5"),
                     (0x6373F8F8, 0x18C, 0x6373F9A8, 0x6373F9A6, 0x6373F9A2, "mov r1, r5"),
                     (0x6373F8F8, 0x18C, 0x6373F9CC, 0x6373F9CA, 0x6373F9C6, "mov r1, r5"),
                     (0x6373FF00, 0x810, 0x637401C8, 0x637401C4, 0x637401C2, "mov r1, r7")], None),
}
OPENED = {0x60B0D: (0x3C000000, 0x34BC00)}   # Open of the mode-0 handle (E2791 arguments)
MODE_0_WRAPPER_KEYS = (E, 0x70, [(0x63733812, "movs", "r5, #0"), (0x63733838, "str.w", "r6, [r8, #4]"),
                                 (0x63733840, "str.w", "r7, [r8, #8]"), (0x63733848, "strh.w", "r5, [r8, #0x16]")])
R1_VALUES = (0, 0x5A5A5A5A)


def _replay(fn: int, args: tuple, stack4: int | None = None, open_handle: bool = False) -> dict:
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1

    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, _dmm = e2783._build_vm()
    sends = []
    mu.hook_add(UC_HOOK_CODE, lambda u, *_: sends.append((u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1))),
                begin=SEND, end=SEND)
    for page in (S + 0x1C000, S + 0x1D000, S + 0x1E000):
        mu.mem_write(page, b"\0" * 0x200)
    stub_hits.clear()
    ret = call_fn(fn | 1, *args, stack4=stack4) if stack4 is not None else call_fn(fn | 1, *args)
    replies = []
    for queue, msg in sends:
        raw = bytes(mu.mem_read(msg, 0x18))
        status, _e, handle, _p, n = struct.unpack_from("<HHHHH", raw, 0)
        unit, pa, size = struct.unpack_from("<3I", raw, 0xC)
        replies.append((queue, status, handle, n, unit, (pa, size)))
    result = {"ret": ret, "replies": replies, "stub_hits": list(stub_hits)}
    if open_handle and replies:
        out2 = S + 0x1B000
        mu.mem_write(out2, b"\0" * 0x40)
        result["open_ret"] = call_fn(OPEN | 1, replies[0][2], 0, 0xFFFFFFFF, out2, stack4=5)
        raw = bytes(mu.mem_read(out2, 0x18))
        result["open"] = (struct.unpack_from("<H", raw, 0)[0], struct.unpack_from("<H", raw, 8)[0],
                          struct.unpack_from("<2I", raw, 0x10))
    return result


class TestIdtdmmD2bAvcamSyncAllocNewFixedGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {A, E, 0x63A197CC})
        cls.fixed = {fn: _replay(fn, args) for fn, (_s, _k, args, _u, _g) in FIXED.items()}
        cls.r397 = _replay(0x63A197CC, (S + 0x1C000, 0x397, S + 0x1E000, S + 0x1D000), stack4=0x10)
        cls.reg = {(u, r1): _replay(w, (u, r1, S + 0x1E000), open_handle=(mode == 0))
                   for u, (w, mode, _s, _g) in REGISTER_R1.items() for r1 in R1_VALUES}

    def _keys(self, fn, size, keys):
        by_addr = {i.address: i for i in e2780._insns(self.img, fn, size)}
        for addr, mnemonic, op_str in keys:
            self.assertEqual((by_addr[addr].mnemonic, by_addr[addr].op_str), (mnemonic, op_str), hex(addr))
        return by_addr

    def test_fixed_wrappers_request_their_unit(self):
        for fn, (size, keys, _a, _u, _g) in FIXED.items():
            by_addr = self._keys(fn, size, keys)
            for addr, value in LITERALS.items():
                if addr in by_addr:
                    lit = ((addr + 4) & ~3) + int(by_addr[addr].op_str.split("#")[1].rstrip("]"), 16)
                    self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], value, hex(addr))
        self._keys(*SELECTOR_LOOKUP)

    def test_fixed_wrapper_grants(self):
        for fn, (_s, _k, _a, unit, extent) in FIXED.items():
            run, key = self.fixed[fn], hex(unit)
            self.assertEqual(run["ret"], 0, key)
            self.assertEqual(run["replies"], [(0x0061003C, 0x8001, 0x0403, 1, unit, extent)], key)
            self.assertEqual(run["stub_hits"], [], key)

    def test_0x397_mode_0x11(self):
        self._keys(*UNIT_IN_R1)
        fn, size, site, keys = SITE_0x397
        insns = e2780._insns(self.img, fn, size)
        self._keys(fn, size, keys)
        self.assertIn(site, self.callers[0x63A197CC])
        # The only branch into the block lands at the shared tail 0x63a0f958, from the 0x396 case.
        self.assertEqual(e2780._entries(insns, 0x63A0F950, site), {(0x63A0F946, 0x63A0F958)})
        self.assertEqual(e2785._unexpected_writers(insns, 0x63A0F950, site, ("r1",), {0x63A0F950}), [])
        self.assertEqual(self.r397["replies"], [(0x0061003C, 0x8001, 0x0403, 1, 0x397, GRANT_0x397)])

    def test_register_r1_sites_and_r1_independence(self):
        self._keys(*MODE_0_WRAPPER_KEYS)
        for unit, (wrapper, mode, sites, extent) in REGISTER_R1.items():
            for fn, size, site, unit_at, r1_at, r1_text in sites:
                key = (hex(unit), hex(site))
                self.assertIn(site, self.callers[wrapper], key)
                insns = e2780._insns(self.img, fn, size)
                by_addr = {i.address: i for i in insns}
                setter = by_addr[unit_at]
                if setter.mnemonic == "ldr":
                    lit = ((unit_at + 4) & ~3) + int(setter.op_str.split("#")[1].rstrip("]"), 16)
                    self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], unit, key)
                else:
                    self.assertEqual(setter.op_str, f"r0, #{unit:#x}", key)
                self.assertEqual(f"{by_addr[r1_at].mnemonic} {by_addr[r1_at].op_str}", r1_text, key)
                lo = min(unit_at, r1_at)
                self.assertEqual(e2780._entries(insns, lo, site), set(), key)
                self.assertEqual(e2785._unexpected_writers(insns, lo, site, ("r0", "r1"), {unit_at, r1_at}), [], key)
            first, second = (self.reg[(unit, r1)] for r1 in R1_VALUES)
            self.assertEqual(first["replies"], second["replies"], hex(unit))
            if mode == 1:
                self.assertEqual(first["replies"], [(0x0061003C, 0x8001, 0x0403, 1, unit, extent)], hex(unit))
            else:
                self.assertEqual([r[:4] for r in first["replies"]], [(0x0061003C, 0x8001, 0x0403, 0)], hex(unit))
                self.assertEqual((first["open_ret"], first["open"]), (0, (0x8005, 1, OPENED[unit])), hex(unit))
                self.assertEqual(first["open"], second["open"], hex(unit))



if __name__ == "__main__":
    unittest.main()
