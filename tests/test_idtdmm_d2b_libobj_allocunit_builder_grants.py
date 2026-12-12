"""D2B: libObj.so's own AllocUnitNew builder 0x9640c8 and its eight DECOMPILED units (E2805).

``libObj.so`` ``0x9640c8(this, unit, out)`` builds a 0x18-byte AllocUnitNew message itself:
opcode 1 at ``+0``, the unit (``r1``) at ``+4``, 0 at ``+8``, -1 at ``+0xc``, a 0 halfword cookie at
``+0x14`` and mode 1 at ``+0x16``. It copies the message into an ``osal_valloc_msg_wait`` buffer and
sends it with ``osal_snd_msg`` to ``0x0061003c`` (``dmm.ko``'s queue), then waits in
``osal_rcv_msg_tmo``. Its callers pass the unit as a constant:

* ``0x9643c0`` / ``0x9643d4``: ``0x1bb`` / ``0x1ba``; ``0x964f6a`` / ``0x964f9e``: ``0x23a`` / ``0x2f9``;
* ``0x964410`` (after an ``0xe0b00`` request), when its fourth argument is 1: a ``tbb`` on its second
  argument goes to ``0x50b79`` / ``0x145`` / ``0x50b58`` by its third argument (1 / 2 / other) in case 0,
  to ``0x22d`` in case 2 (case 1 gives ``0x50b3f``, case 3 ``0x232``, case 4 ``0x243``).

Replay: av-cam ``0x63a7d834`` sends each unit, once as av-cam builds the message and once with
libObj's fields written into it just before the send; both grant the same extent. libObj's own
code is not executed (a message-equivalent replay, as E2798 and E2800).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800

BUILDER, QUEUE_LIT, QUEUE = 0x9640C8, 0x964350, 0x0061003C
BUILDER_KEYS = [(0x9640D8, "mov", "sl, r1"), (0x9640E4, "blx", "#0xfd974"), (0x964106, "str.w", "sb, [r5, #8]"),
                (0x96410A, "strh.w", "sb, [r5, #0x14]"), (0x96410E, "movs", "r3, #1"), (0x964114, "strh", "r3, [r5]"),
                (0x964118, "strh", "r3, [r5, #0x16]"), (0x96411A, "str.w", "sl, [r5, #4]"),
                (0x964120, "str.w", "r8, [r5, #0xc]"), (0x9641A4, "ldr", "r0, [pc, #0x1a8]"),
                (0x9641AA, "blx", "#0x1030a0"), (0x9641CE, "ldr", "r0, [pc, #0x180]"), (0x9641D2, "blx", "#0x1047a4"),
                (0x9641F8, "blx", "#0x1041d0")]
IMPORTS = {0xFD974: "_Znwj", 0x1030A0: "osal_valloc_msg_wait", 0x1047A4: "osal_snd_msg", 0x1041D0: "osal_rcv_msg_tmo"}
LIBOBJ_FIELDS = {0x8: ("<I", 0), 0xC: ("<I", 0xFFFFFFFF), 0x14: ("<H", 0), 0x16: ("<H", 1)}

# unit -> (call site of 0x9640c8, how r1 gets the unit (address, mnemonic, op_str) or a literal word address,
#          grant (PA, size))
UNITS = {
    0x1BB: (0x9643CC, (0x9643C2, "movw", "r1, #0x1bb"), (0x3E564000, 0x80)),
    0x1BA: (0x9643E0, (0x9643D6, "mov.w", "r1, #0x1ba"), (0x3E560000, 0x4000)),
    0x23A: (0x964F76, (0x964F6C, "movw", "r1, #0x23a"), (0x3E4C0000, 0x10000)),
    0x2F9: (0x964FAA, (0x964FA0, "movw", "r1, #0x2f9"), (0x1B9E6000, 0x300000)),
    0x22D: (0x9644E8, (0x96445C, "movw", "r1, #0x22d"), (0x3C000000, 0x3FC000)),
    0x145: (0x9644E8, (0x9644A4, "movw", "r1, #0x145"), (0x20192000, 0x4)),
    0x50B79: (0x9644E8, (0x96448C, "ldr", "r1, [pc, #0x68]"), (0x1A000000, 0x2BF4000)),
    0x50B58: (0x9644E8, (0x9644BA, "ldr", "r1, [pc, #0x40]"), (0x1A000000, 0x2E92800)),
}
SELECTOR_KEYS = [(0x964414, "mov", "r6, r1"), (0x964416, "mov", "r5, r2"), (0x964438, "tbb", "[pc, r6]"),
                 (0x964460, "b", "#0x9644e6"), (0x964478, "cmp", "r5, #1"), (0x96448E, "b", "#0x9644e6"),
                 (0x964490, "cmp", "r5, #2"), (0x9644A8, "b", "#0x9644e6"), (0x9644BC, "b", "#0x9644e6"),
                 (0x9644E6, "mov", "r2, r0"), (0x9644E8, "bl", "#0x9640c8")]


TBB_TABLE, TBB_CASES = 0x96443C, {0: 0x964478, 1: 0x964442, 2: 0x96444C, 3: 0x964462, 4: 0x9644BE}


def _word(info: dict, va: int) -> int:
    return struct.unpack_from("<I", info["raw"], va - info["base"])[0]


class TestIdtdmmD2bLibObjAllocUnitBuilderGrants(unittest.TestCase):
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
        cls.patched = {u: e2800._send(u, LIBOBJ_FIELDS) for u in UNITS}

    def test_builder(self):
        found = e2799._thumb(self.lib, BUILDER, 0x140)
        for addr, mnemonic, op_str in BUILDER_KEYS:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        for target, name in IMPORTS.items():
            self.assertEqual(self.lib["plt"][target], name, hex(target))
        self.assertEqual(QUEUE_LIT, ((0x9641CE + 4) & ~3) + 0x180)
        self.assertEqual(QUEUE_LIT, ((0x9641A4 + 4) & ~3) + 0x1A8)
        self.assertEqual(_word(self.lib, QUEUE_LIT), QUEUE)

    def test_call_sites(self):
        found = {**e2799._thumb(self.lib, 0x9643C0, 0x28), **e2799._thumb(self.lib, 0x964410, 0xE0),
                 **e2799._thumb(self.lib, 0x964F6A, 0x48)}
        for addr, mnemonic, op_str in SELECTOR_KEYS:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        raw, base = self.lib["raw"], self.lib["base"]
        for case, target in TBB_CASES.items():
            self.assertEqual(TBB_TABLE + 2 * raw[TBB_TABLE - base + case], target, case)
        for unit, (site, (addr, mnemonic, op_str), _g) in UNITS.items():
            self.assertEqual(found[site], ("bl", "#0x9640c8"), hex(unit))
            self.assertEqual(found[addr], (mnemonic, op_str), hex(unit))
            if mnemonic == "ldr":
                lit = ((addr + 4) & ~3) + int(op_str.split("#")[1].rstrip("]"), 16)
                self.assertEqual(_word(self.lib, lit), unit, hex(unit))
            else:
                self.assertEqual(int(op_str.split("#")[1], 16), unit)

    def test_grants_do_not_depend_on_libobj_fields(self):
        for unit, (*_x, extent) in UNITS.items():
            for run in (self.plain[unit], self.patched[unit]):
                self.assertEqual((run["ret"], run["status"], run["unit"], run["extents"]), (0, 0x8001, unit, [extent]), hex(unit))
                self.assertEqual(run["stub_hits"], [], hex(unit))


if __name__ == "__main__":
    unittest.main()
