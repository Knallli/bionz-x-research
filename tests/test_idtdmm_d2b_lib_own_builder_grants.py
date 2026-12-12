"""D2B: user-space libraries with their own AllocUnitNew builders (E2800).

Four libraries build an AllocUnitNew message (opcode 1) for ``dmm.ko`` themselves (E2771 lists
them as senders on ``QUEUE_DMM 0x0061003c``). Each places its first argument (the unit) at ``+4``;
the other fields differ from av-cam's synchronous message (E2794) only in ways this test shows
do not change the grant:

==========================  =========================================  ===================================
builder                     fields                                     caller (unit in ``r0``)
==========================  =========================================  ===================================
libupdaterufp udtr_alloc    ``+0xc = 0x7530``, mode 1                  ``0x172e``: ``0x1b2``
libInfraDlnaControl         ``+0xc = -1``, ``+0x14 = 0``, mode 1        ``0x30730``: ``0x23b``
libInfraMediaCommon mcmn    message at ``r7+0xc``; ``+0xc = 0x2710``,   libInfraFsys ``0x29cac``: ``0x15b``
                            mode 4
libBizFw DmmCh::allocNew    unit ``r2``, mode ``r3``, ``+0x10`` from     libObj ``0x128d82``/``0x117b38``/
                            the object                                 ``0x12afec``: ``0x205``/``0x243``/``0x28a``,
                                                                       ``r3 = -1 + 2 = 1``
==========================  =========================================  ===================================

Replay: av-cam ``0x63a7d834`` sends each unit, once as av-cam builds it and once with the
library's differing fields written into the message just before the send; both grant the same
extent. The libraries' own code is not executed (a message-equivalent replay, as E2798).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799

A, SEND = 0x63A7D834, 0x635DD404

# library -> (builder entry, size, key instructions)
BUILDERS = {
    "libupdaterufp.so": (0x1D2C, 0x50, [(0x1D3A, "mov", "r8, r0"), (0x1D5A, "str.w", "sb, [r0, #8]"),
                                        (0x1D5E, "strh", "r3, [r0]"), (0x1D60, "movw", "r3, #0x7530"),
                                        (0x1D68, "str", "r3, [r0, #0xc]"), (0x1D6C, "str.w", "r8, [r0, #4]"),
                                        (0x1D70, "strh", "r3, [r0, #0x16]")]),
    "libInfraDlnaControl.so": (0x323E8, 0x84, [(0x323F0, "mov", "sb, r0"), (0x32450, "movs", "r2, #1"),
                                               (0x32452, "str.w", "sb, [r8, #4]"), (0x32456, "strh.w", "r2, [r8]"),
                                               (0x3245A, "str.w", "sl, [r8, #0xc]"), (0x3245E, "strh.w", "r5, [r8, #0x14]"),
                                               (0x32462, "strh.w", "r2, [r8, #0x16]")]),
    "libInfraMediaCommon.so": (0xA8E0, 0x90, [(0xA8E4, "mov", "r8, r0"), (0xA93A, "mov.w", "ip, #1"),
                                              (0xA940, "mov.w", "lr, #4"), (0xA94A, "movw", "r5, #0x2710"),
                                              (0xA94E, "str.w", "r8, [r7, #0x10]"), (0xA952, "str", "r5, [r7, #0x18]"),
                                              (0xA958, "strh.w", "ip, [r7, #0xc]"), (0xA962, "strh.w", "lr, [r7, #0x22]")]),
    "libBizFw.so": (0x35C18, 0x68, [(0x35C22, "mov", "r5, r2"), (0x35C24, "mov", "sb, r3"), (0x35C5A, "movs", "r3, #1"),
                                    (0x35C5C, "strh", "r3, [r7]"), (0x35C6E, "str", "r5, [r7, #4]"),
                                    (0x35C70, "str.w", "r8, [r7, #0x10]"), (0x35C7C, "strh.w", "sb, [r7, #0x16]")]),
}
EXPORTS = {"libupdaterufp.so": "udtr_alloc_dmm", "libInfraMediaCommon.so": "mcmn_dmm_alloc",
           "libInfraDlnaControl.so": "_ZN15DlnaControlUser11DlnaControl14dmm_alloc_unitEjRsRi",
           "libBizFw.so": "_ZN17OBJAVBBCBASECLASS5DmmCh8allocNewEP17dmm_comp_alc_unitjtj"}

# unit -> (calling library, call site, [(address, mnemonic, op_str)] before it, imported builder,
#          fields the library writes differently: {offset: (format, value)}, grant (PA, size))
UNITS = {
    0x1B2: ("libupdaterufp.so", 0x172E, [(0x171E, "mov.w", "r0, #0x1b2")], "udtr_alloc_dmm",
            {0xC: ("<I", 0x7530)}, (0x0A000000, 0x200000)),
    0x23B: ("libInfraDlnaControl.so", 0x30730, [(0x30724, "movw", "r0, #0x23b")], EXPORTS["libInfraDlnaControl.so"],
            {}, (0x1BCE6000, 0x400000)),
    0x15B: ("libInfraFsys.so", 0x29CAC, [(0x29CA4, "movw", "r0, #0x15b")], "mcmn_dmm_alloc",
            {0xC: ("<I", 0x2710), 0x16: ("<H", 4)}, (0x1A000000, 0x400000)),
    0x205: ("libObj.so", 0x128D82, [(0x128D6E, "mov.w", "r3, #-1"), (0x128D7C, "movw", "r2, #0x205"),
                                    (0x128D80, "adds", "r3, #2")], EXPORTS["libBizFw.so"],
            {0x10: ("<I", 0x12345678)}, (0x1174E000, 0x2000)),
    0x243: ("libObj.so", 0x117B38, [(0x117B24, "mov.w", "r3, #-1"), (0x117B32, "movw", "r2, #0x243"),
                                    (0x117B36, "adds", "r3, #2")], EXPORTS["libBizFw.so"],
            {0x10: ("<I", 0x12345678)}, (0x1A000000, 0xFD2000)),
    0x28A: ("libObj.so", 0x12AFEC, [(0x12AFD8, "mov.w", "r3, #-1"), (0x12AFE6, "movw", "r2, #0x28a"),
                                    (0x12AFEA, "adds", "r3, #2")], EXPORTS["libBizFw.so"],
            {0x10: ("<I", 0x12345678)}, (0x0AE8D000, 0x400)),
}


def _send(unit: int, patches: dict) -> dict:
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_R1

    (mu, call_fn, _fns, stub_hits, _s, _r), _rev, _dmm = e2783._build_vm()
    sent = []

    def at_send(u, *_):
        msg = u.reg_read(UC_ARM_REG_R1)
        for offset, (fmt, value) in patches.items():
            u.mem_write(msg + offset, struct.pack(fmt, value))
        sent.append(msg)

    mu.hook_add(UC_HOOK_CODE, at_send, begin=SEND, end=SEND)
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x40)
    stub_hits.clear()
    ret = call_fn(A | 1, unit, 0, out)
    raw = bytes(mu.mem_read(sent[0], 0x50))
    n = struct.unpack_from("<H", raw, 8)[0]
    return {"ret": ret, "status": struct.unpack_from("<H", raw, 0)[0], "unit": struct.unpack_from("<I", raw, 0xC)[0],
            "extents": [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 8))],
            "stub_hits": list(stub_hits)}


class TestIdtdmmD2bLibOwnBuilderGrants(unittest.TestCase):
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
        names = set(BUILDERS) | {u[0] for u in UNITS.values()}
        cls.libs = {lib: e2799._info(lib) for lib in names}
        cls.plain = {u: _send(u, {}) for u in UNITS}
        cls.patched = {u: _send(u, patches) for u, (*_x, patches, _g) in UNITS.items()}

    def test_builders(self):
        for lib, (entry, size, keys) in BUILDERS.items():
            info = self.libs[lib]
            self.assertEqual(info["exports"][entry], EXPORTS[lib], lib)
            found = e2799._thumb(info, entry, size)
            for addr, mnemonic, op_str in keys:
                self.assertEqual(found[addr], (mnemonic, op_str), (lib, hex(addr)))

    def test_call_sites(self):
        for unit, (lib, site, keys, builder, *_r) in UNITS.items():
            info = self.libs[lib]
            key = (lib, hex(unit))
            lo = min(a for a, *_x in keys)
            found = e2799._thumb(info, lo, site + 4 - lo)
            mnemonic, op_str = found[site]
            self.assertEqual(mnemonic, "blx", key)
            self.assertEqual(info["plt"][int(op_str.split("#")[1], 16)], builder, key)
            for addr, m, o in keys:
                self.assertEqual(found[addr], (m, o), (key, hex(addr)))
            unit_reg = "r2" if builder == EXPORTS["libBizFw.so"] else "r0"
            setter = next(a for a, m, o in keys if o.startswith(unit_reg + ","))
            for addr in found:
                if setter < addr < site:
                    self.assertFalse(found[addr][1].startswith(unit_reg + ",") and
                                     not found[addr][0].startswith(("str", "cmp", "tst")), (key, hex(addr)))

    def test_grants_do_not_depend_on_the_differing_fields(self):
        for unit, (*_x, extent) in UNITS.items():
            key = hex(unit)
            for run in (self.plain[unit], self.patched[unit]):
                self.assertEqual((run["ret"], run["status"], run["unit"], run["extents"]), (0, 0x8001, unit, [extent]), key)
                self.assertEqual(run["stub_hits"], [], key)


if __name__ == "__main__":
    unittest.main()
