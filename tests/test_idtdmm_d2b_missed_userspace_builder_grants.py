"""D2B: three user-space AllocUnitNew builders that E2771's list missed, and their four units (E2808).

A scan of every ILCE-6400 2.00 library for code that loads ``dmm.ko``'s queue word ``0x0061003c``
found three exported functions that build AllocUnitNew themselves and that E2771 did not list.
Each fills an ``osal_valloc_msg_wait`` buffer (reached only when that call returned 0) with opcode 1
at ``+0``, the unit at ``+4``, 0 at ``+8``, -1 at ``+0xc``, 0 at ``+0x14`` and mode 1 at ``+0x16``,
and sends it with ``osal_snd_msg`` to ``0x0061003c``:

====================================================  =====================  ==============================
builder                                               unit register          callers and units
====================================================  =====================  ==============================
libInfraMscServer ``UsbSyncAllocPhysBuffer`` 0x76e8   ``r1`` (kept in r8)    ``0x6c14``, ``0x6c92``: ``0x190800``
libInfraRemote ``usb_sync_alloc_phys_buffer`` 0xe900   ``r1`` (kept in r6)    ``MrpwObjectManager::Init`` ``0xea92``: ``0x3a9``
libInfraCacheMgr ``Canvas::AllocMemory`` 0x14f94       ``r1`` (kept in r8)    ``Canvas::AllocCanvas`` ``0x1528c``
                                                                             (its ``r1``), from
                                                                             ``Canvas::CreateCanvas`` ``0x15422``:
                                                                             ``0x82d0c`` / ``0x82d7e`` by
                                                                             ``[this+0x18]`` (0 / other)
====================================================  =====================  ==============================

(CacheMgr's ``+0x14`` is zeroed by ``0x14928``, ``memset(msg, 0, 0x18)``.)

Replay: av-cam ``0x63a7d834`` sends each unit, once as av-cam builds the message and once with the
libraries' fields written into it just before the send; both grant the same extent. The libraries'
code is not executed (a message-equivalent replay, as E2800 and E2805).

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import struct
import unittest

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799
from tests import test_idtdmm_d2b_lib_own_builder_grants as e2800

QUEUE = 0x0061003C
FIELDS = {0x8: ("<I", 0), 0xC: ("<I", 0xFFFFFFFF), 0x14: ("<H", 0), 0x16: ("<H", 1)}

# library -> (builder, export, size, key instructions, queue literal loads, imports {plt: name})
BUILDERS = {
    "libInfraMscServer.so": (0x76E8, "_ZN17MassStorageServer22UsbSyncAllocPhysBufferEtjPtPjS1_", 0x90,
                             [(0x76F8, "mov", "r8, r1"), (0x771E, "blx", "#0x3d1c"), (0x7722, "mov", "sb, r0"),
                              (0x7724, "cmp", "r0, #0"), (0x7726, "bne", "#0x77e0"), (0x772A, "movs", "r3, #1"),
                              (0x772E, "mov.w", "fp, #-1"), (0x7732, "strh", "r3, [r0]"), (0x7734, "str.w", "r8, [r0, #4]"),
                              (0x773A, "str.w", "sb, [r0, #8]"), (0x773E, "strh.w", "sb, [r0, #0x14]"),
                              (0x7742, "strh", "r3, [r0, #0x16]"), (0x7744, "str.w", "fp, [r0, #0xc]"),
                              (0x7750, "blx", "#0x3d9c")],
                             (0x7716, 0x774C), {0x3D1C: "osal_valloc_msg_wait", 0x3D9C: "osal_snd_msg"}),
    "libInfraRemote.so": (0xE900, "_Z26usb_sync_alloc_phys_buffertjPtPjS0_", 0x68,
                          [(0xE912, "mov", "r6, r1"), (0xE936, "blx", "#0x9004"), (0xE93A, "mov", "sb, r0"),
                           (0xE93C, "cmp", "r0, #0"), (0xE93E, "bne", "#0xe9a0"), (0xE942, "movs", "r3, #1"),
                           (0xE946, "strh", "r3, [r0]"), (0xE948, "str", "r6, [r0, #4]"), (0xE94A, "mov.w", "r6, #-1"),
                           (0xE94E, "str.w", "sb, [r0, #8]"), (0xE952, "strh.w", "sb, [r0, #0x14]"),
                           (0xE956, "strh", "r3, [r0, #0x16]"), (0xE958, "str", "r6, [r0, #0xc]"),
                           (0xE962, "blx", "#0x90c8")],
                          (0xE92E, 0xE95E), {0x9004: "osal_valloc_msg_wait", 0x90C8: "osal_snd_msg"}),
    "libInfraCacheMgr.so": (0x14F94, "_ZN6Canvas11AllocMemoryEjPtPNS_9MemExtentE", 0xC0,
                            [(0x14F9C, "mov", "r8, r1"), (0x15002, "blx", "#0xd5a4"), (0x15006, "mov", "sl, r0"),
                             (0x15008, "cbz", "r0, #0x1501e"), (0x15022, "movs", "r1, #0x18"), (0x15024, "mov", "r0, sb"),
                             (0x15026, "bl", "#0x14928"), (0x1502A, "movs", "r1, #1"), (0x1502C, "mov.w", "r3, #-1"),
                             (0x15030, "strh.w", "r1, [sb]"), (0x15034, "str.w", "r3, [sb, #0xc]"),
                             (0x15038, "strh.w", "r1, [sb, #0x16]"), (0x15040, "str.w", "r8, [sb, #4]"),
                             (0x15044, "str.w", "sl, [sb, #8]"), (0x15050, "blx", "#0xd708")],
                            (0x14FFC, 0x1504E), {0xD5A4: "osal_valloc_msg_wait", 0xD708: "osal_snd_msg"}),
}
MEMSET = ("libInfraCacheMgr.so", 0x14928, [(0x1492A, "mov", "r2, r1"), (0x1492E, "movs", "r1, #0"),
                                          (0x14934, "b.w", "#0xd19c")], (0xD19C, "memset"))

# unit -> (library, [(call site, callee, [(address, mnemonic, op_str)] setting the unit register, literal or not)],
#          grant (PA, size))
UNITS = {
    0x190800: ("libInfraMscServer.so", [(0x6C14, 0x3CEC, [(0x6C10, "ldr", "r1, [pc, #0x298]")]),
                                        (0x6C92, 0x3CEC, [(0x6C8A, "ldr", "r1, [pc, #0x220]")])], (0x1A000000, 0x80000)),
    0x3A9: ("libInfraRemote.so", [(0xEA92, 0x953C, [(0xEA7E, "movw", "r1, #0x3a9")])], (0x16115000, 0x200)),
    0x82D0C: ("libInfraCacheMgr.so", [(0x15422, 0xD8A0, [(0x153FE, "ldr.w", "sb, [pc, #0x90]")])], (0x1A258000, 0x400000)),
    0x82D7E: ("libInfraCacheMgr.so", [(0x15422, 0xD8A0, [(0x1540C, "ldr.w", "sb, [pc, #0x84]")])], (0x1A658000, 0x800000)),
}
PLT_NAMES = {("libInfraMscServer.so", 0x3CEC): BUILDERS["libInfraMscServer.so"][1],
             ("libInfraRemote.so", 0x953C): BUILDERS["libInfraRemote.so"][1],
             ("libInfraCacheMgr.so", 0xD8A0): "_ZN6Canvas11AllocCanvasEjPNS_7MemInfoE",
             ("libInfraCacheMgr.so", 0xDE24): BUILDERS["libInfraCacheMgr.so"][1]}
# Canvas::CreateCanvas 0x153b4: the unit in sb by [this+0x18], then AllocCanvas(this, sb, ...)
CREATE_KEYS = [(0x153F6, "ldr", "r3, [r4, #0x18]"), (0x153F8, "cbnz", "r3, #0x1540c"), (0x1540A, "b", "#0x15418"),
               (0x1541E, "mov", "r1, sb")]
# Canvas::AllocCanvas 0x15260: its r1 (kept in r6) is AllocMemory's r1
ALLOC_CANVAS_KEYS = [(0x15264, "mov", "r6, r1"), (0x15282, "mov", "r1, r6"), (0x1528C, "blx", "#0xde24")]


class TestIdtdmmD2bMissedUserspaceBuilderGrants(unittest.TestCase):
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
        cls.libs = {lib: e2799._info(lib) for lib in BUILDERS}
        cls.runs = {u: (e2800._send(u, {}), e2800._send(u, FIELDS)) for u in UNITS}

    def _lit(self, lib: str, addr: int, op_str: str) -> int:
        info = self.libs[lib]
        lit = ((addr + 4) & ~3) + int(op_str.split("#")[1].rstrip("]"), 16)
        return struct.unpack_from("<I", info["raw"], lit - info["base"])[0]

    def test_builders(self):
        for lib, (entry, export, size, keys, queue_loads, imports) in BUILDERS.items():
            info = self.libs[lib]
            self.assertEqual(info["exports"][entry], export, lib)
            found = e2799._thumb(info, entry, size)
            for addr, mnemonic, op_str in keys:
                self.assertEqual(found[addr], (mnemonic, op_str), (lib, hex(addr)))
            for addr in queue_loads:
                self.assertEqual(found[addr][0], "ldr", (lib, hex(addr)))
                self.assertEqual(self._lit(lib, addr, found[addr][1]), QUEUE, (lib, hex(addr)))
            for target, name in imports.items():
                self.assertEqual(info["plt"][target], name, (lib, hex(target)))
        lib, fn, keys, (plt, name) = MEMSET
        found = e2799._thumb(self.libs[lib], fn, 0x10)
        for addr, mnemonic, op_str in keys:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        self.assertEqual(self.libs[lib]["plt"][plt], name)

    def test_canvas_path(self):
        info = self.libs["libInfraCacheMgr.so"]
        found = {**e2799._thumb(info, 0x153F6, 0x30), **e2799._thumb(info, 0x15260, 0x30)}
        for addr, mnemonic, op_str in CREATE_KEYS + ALLOC_CANVAS_KEYS:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        for addr in range(0x15266, 0x1528C, 2):   # r6 is not written between AllocCanvas's entry and the call
            if addr in found:
                self.assertFalse(found[addr][1].startswith("r6,") and not found[addr][0].startswith(("str", "cmp")), hex(addr))

    def test_call_sites(self):
        for (lib, plt), name in PLT_NAMES.items():
            self.assertEqual(self.libs[lib]["plt"][plt], name, (lib, hex(plt)))
        for unit, (lib, sites, _g) in UNITS.items():
            info = self.libs[lib]
            for site, plt, setters in sites:
                lo = min(a for a, *_x in setters)
                if lib == "libInfraCacheMgr.so":
                    lo = 0x153F6   # decode from the branch on [this+0x18] so both setters are in the window
                found = e2799._thumb(info, lo, site + 4 - lo)
                self.assertEqual(found[site], ("blx", f"#{plt:#x}"), (hex(unit), hex(site)))
                for addr, mnemonic, op_str in setters:
                    self.assertEqual(found[addr], (mnemonic, op_str), (hex(unit), hex(addr)))
                    value = self._lit(lib, addr, op_str) if mnemonic.startswith("ldr") else int(op_str.split("#")[1], 16)
                    self.assertEqual(value, unit, (hex(unit), hex(addr)))
                    reg = op_str.split(",")[0]
                    start = 0x15418 if lib == "libInfraCacheMgr.so" else addr   # the two paths join at 0x15418
                    for a, (m, o) in found.items():
                        if start < a < site and o.startswith(reg + ",") and a != 0x1541E:
                            self.assertTrue(m.startswith(("str", "cmp")), (hex(unit), hex(a), m, o))

    def test_grants_do_not_depend_on_the_library_fields(self):
        for unit, (*_x, extent) in UNITS.items():
            for run in self.runs[unit]:
                self.assertEqual((run["ret"], run["status"], run["unit"], run["extents"]), (0, 0x8001, unit, [extent]), hex(unit))
                self.assertEqual(run["stub_hits"], [], hex(unit))


if __name__ == "__main__":
    unittest.main()
