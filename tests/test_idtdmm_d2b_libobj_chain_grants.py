"""D2B: eight more libObj.so units, through a second own builder and two call chains (E2806).

* **Own builder ``0x83f4c0(unit, ...)``** (one caller, ``0x83e744`` with ``0x164``): opcode 1, the unit
  (``r0``) at ``+4``, 0 at ``+8``, ``0x7530`` at ``+0xc``, a 0 halfword at ``+0x14``, mode 1 at ``+0x16``;
  ``osal_valloc_msg_wait`` and ``osal_snd_msg`` on the queue word at ``0x83f57c`` (``0x0061003c``).
* **libBizFw chain:** ``0x19956e(a, b, unit, d)`` calls ``0x199470(a, b, buf, unit)``, which requests
  ``0xe0b00`` through ``0x199404`` and, if that succeeds, its fourth argument the same way;
  ``0x199404(this, out, unit)`` calls ``DmmCh::allocNew(this+4, msg, unit, -1 + 2)`` (E2800's builder,
  mode 1). Callers: ``0x12895e`` (``0x220``), ``0x128b6a`` (``0x284``), ``0x12ae7e`` (``0x28c``) into
  ``0x19956e``; ``0x12c9c4`` (``0x28b``) into ``0x199470``.
* **libInfraMediaCommon chain:** ``0x159c20(obj, n, unit)`` calls ``mcmn_dmm_alloc(unit, 0, obj+0xc)``
  (E2800's builder, mode 4). Callers: ``0x150d0c`` and ``0x1511fc`` (``0x160``); ``0x15624c`` with
  ``0x3a3`` / ``0x3a4`` / ``0x160`` chosen by a byte (1 / 2 / other).

Replay: av-cam ``0x63a7d834`` sends each unit, once as av-cam builds the message and once with the
builder's differing fields written into it just before the send; both grant the same extent.
libObj's code is not executed (a message-equivalent replay, as E2800 and E2805).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800

ALLOC_NEW = "_ZN17OBJAVBBCBASECLASS5DmmCh8allocNewEP17dmm_comp_alc_unitjtj"
IMPORTS = {0x1030A0: "osal_valloc_msg_wait", 0x1047A4: "osal_snd_msg", 0xFD42C: ALLOC_NEW, 0x10317C: "mcmn_dmm_alloc"}
OWN_FIELDS = {0x8: ("<I", 0), 0xC: ("<I", 0x7530), 0x14: ("<H", 0), 0x16: ("<H", 1)}
BIZFW_FIELDS = {0x10: ("<I", 0x12345678)}
MCMN_FIELDS = {0xC: ("<I", 0x2710), 0x16: ("<H", 4)}

# function -> (size, key instructions)
FUNCTIONS = {
    0x83F4C0: (0x60, [(0x83F4CE, "mov", "r8, r0"), (0x83F4D8, "ldr", "r0, [pc, #0xa0]"), (0x83F4E0, "blx", "#0x1030a0"),
                      (0x83F4F4, "movs", "r3, #1"), (0x83F4F6, "str.w", "sb, [r0, #8]"), (0x83F4FA, "strh", "r3, [r0]"),
                      (0x83F4FC, "movw", "r3, #0x7530"), (0x83F500, "strh.w", "sb, [r0, #0x14]"),
                      (0x83F504, "str", "r3, [r0, #0xc]"), (0x83F508, "str.w", "r8, [r0, #4]"),
                      (0x83F50C, "strh", "r3, [r0, #0x16]"), (0x83F512, "ldr", "r0, [pc, #0x68]"),
                      (0x83F516, "blx", "#0x1047a4")]),
    0x19956E: (0x30, [(0x19957A, "mov", "r4, r2"), (0x19958E, "mov", "r3, r4"), (0x199596, "bl", "#0x199470")]),
    0x199470: (0x58, [(0x19947C, "mov", "sb, r3"), (0x19947A, "mov", "r6, r2"), (0x1994AC, "ldr", "r2, [pc, #0x4c]"),
                      (0x1994AE, "bl", "#0x199404"), (0x1994B4, "cbz", "r0, #0x1994be"), (0x1994C0, "mov", "r1, r6"),
                      (0x1994C2, "mov", "r2, sb"), (0x1994C4, "bl", "#0x199404")]),
    0x199404: (0x2C, [(0x19940C, "mov", "r5, r2"), (0x19941A, "mov.w", "r3, #-1"), (0x19941E, "adds", "r0, r6, #4"),
                      (0x199424, "mov", "r2, r5"), (0x199426, "adds", "r3, #2"), (0x199428, "blx", "#0xfd42c")]),
    0x159C20: (0x18, [(0x159C2C, "mov", "r0, r2"), (0x159C2E, "mov", "r1, r6"), (0x159C30, "add.w", "r2, r4, #0xc"),
                      (0x159C34, "blx", "#0x10317c")]),
}
LITERALS = {(0x83F4D8, 0xA0): 0x0061003C, (0x83F512, 0x68): 0x0061003C, (0x1994AC, 0x4C): 0xE0B00}

# unit -> (fields of its builder, [(call site, callee, [(address, mnemonic, op_str) setting the unit])], grant)
UNITS = {
    0x164: (OWN_FIELDS, [(0x83E744, 0x83F4C0, [(0x83E73C, "mov.w", "r0, #0x164")])], (0x1A000000, 0x3000)),
    0x220: (BIZFW_FIELDS, [(0x12895E, 0x19956E, [(0x128958, "mov.w", "r2, #0x220")])], (0x1BF4B800, 0xC8000)),
    0x284: (BIZFW_FIELDS, [(0x128B6A, 0x19956E, [(0x128B64, "mov.w", "r2, #0x284")])], (0x1C200000, 0x1C2100)),
    0x28C: (BIZFW_FIELDS, [(0x12AE7E, 0x19956E, [(0x12AE76, "mov.w", "r2, #0x28c")])], (0x1A000000, 0xC8000)),
    0x28B: (BIZFW_FIELDS, [(0x12C9C4, 0x199470, [(0x12C9C0, "movw", "r3, #0x28b")])], (0x1A190000, 0xC8000)),
    0x160: (MCMN_FIELDS, [(0x150D0C, 0x159C20, [(0x150CFE, "mov.w", "r2, #0x160")]),
                          (0x1511FC, 0x159C20, [(0x1511EA, "mov.w", "r2, #0x160")]),
                          (0x15624C, 0x159C20, [(0x156232, "movne.w", "r2, #0x160"), (0x156238, "mov.w", "r2, #0x160")])],
            (0x1A000000, 0x4000000)),
    0x3A3: (MCMN_FIELDS, [(0x15624C, 0x159C20, [(0x15623E, "movw", "r2, #0x3a3")])], (0x8A000000, 0x4000000)),
    0x3A4: (MCMN_FIELDS, [(0x15624C, 0x159C20, [(0x15622E, "moveq.w", "r2, #0x3a4")])], (0xA7000000, 0x4000000)),
}
SELECTOR_KEYS = [(0x156222, "ldrb.w", "r2, [r7, #0x22f]"), (0x156226, "cmp", "r2, #1"), (0x156228, "beq", "#0x15623e"),
                 (0x15622A, "cmp", "r2, #2"), (0x15622C, "ite", "eq"), (0x156236, "b", "#0x156242"),
                 (0x15623C, "b", "#0x156242")]


class TestIdtdmmD2bLibObjChainGrants(unittest.TestCase):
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
        cls.lib = e2799._info("libObj.so")
        cls.plain = {u: e2800._send(u, {}) for u in UNITS}
        cls.patched = {u: e2800._send(u, fields) for u, (fields, *_r) in UNITS.items()}

    def _word(self, va: int) -> int:
        return struct.unpack_from("<I", self.lib["raw"], va - self.lib["base"])[0]

    def test_builders_and_chains(self):
        for fn, (size, keys) in FUNCTIONS.items():
            found = e2799._thumb(self.lib, fn, size)
            for addr, mnemonic, op_str in keys:
                self.assertEqual(found[addr], (mnemonic, op_str), (hex(fn), hex(addr)))
        for target, name in IMPORTS.items():
            self.assertEqual(self.lib["plt"][target], name, hex(target))
        for (addr, disp), value in LITERALS.items():
            self.assertEqual(self._word(((addr + 4) & ~3) + disp), value, hex(addr))

    def test_call_sites(self):
        found = e2799._thumb(self.lib, 0x156222, 0x30)
        for addr, mnemonic, op_str in SELECTOR_KEYS:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        for unit, (_f, sites, _g) in UNITS.items():
            for site, callee, setters in sites:
                lo = min(a for a, *_x in setters)
                if site == 0x15624C:
                    lo = 0x156222   # decode from before the IT block so its conditions are kept
                found = e2799._thumb(self.lib, lo, site + 4 - lo)
                self.assertEqual(found[site], ("bl", f"#{callee:#x}"), (hex(unit), hex(site)))
                reg = setters[0][2].split(",")[0]
                for addr, mnemonic, op_str in setters:
                    self.assertEqual(found[addr], (mnemonic, op_str), (hex(unit), hex(addr)))
                    self.assertEqual(int(op_str.split("#")[1], 16), unit)
                # the selector's setters are on separate branches that join at 0x156242
                last = 0x156240 if site == 0x15624C else max(a for a, *_x in setters)
                for addr, (mnemonic, op_str) in found.items():
                    if last < addr < site and not mnemonic.startswith(("b", "str", "cmp", "tst")):
                        self.assertFalse(op_str.startswith(reg + ","), (hex(unit), hex(addr), mnemonic, op_str))

    def test_grants_do_not_depend_on_the_builder_fields(self):
        for unit, (*_x, extent) in UNITS.items():
            for run in (self.plain[unit], self.patched[unit]):
                self.assertEqual((run["ret"], run["status"], run["unit"], run["extents"]), (0, 0x8001, unit, [extent]), hex(unit))
                self.assertEqual(run["stub_hits"], [], hex(unit))


if __name__ == "__main__":
    unittest.main()
