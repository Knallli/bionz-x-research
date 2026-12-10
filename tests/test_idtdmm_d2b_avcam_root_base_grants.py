"""D2B: where the PA-0 grants of units 0x324 and 0x320 get their address (E2783).

E2780 and E2782 replayed units ``0x324`` and ``0x320`` through av-cam's
``AllocNew`` (``0x63940284``) into the original ``dmm.ko`` and got grants at
physical address 0. Unit ``0x12e``, whose configured extent chain was read as
the same ``0x45b -> 0x45a`` tail, was granted at ``0x1B295000``. This test reads
``dmm.ko``'s own records after each grant and shows where the address comes
from:

* ``dmm_ext_tbl_GetRootExtentTbl`` returns the root table that ``dmm.ko``
  parsed from ``DmmConfig.bin``. Each 20-byte row is
  ``(base, parent, id, size, attribute)``; ``dmm_ext_ctrl_Init`` copies base,
  id, size and attribute into each run-time root record.
* Root ``0x45a`` is configured with base ``0x00000000``, size ``0x20000000``
  and attribute ``0x00020000``. It is the only root with that attribute; the
  DDR roots use ``0x01000001``.
* After each grant, the run-time extent record that holds the granted
  ``(PA, size)`` is found in ``dmm.ko``'s memory and its parent pointers are
  followed to the root. Each record holds ``base`` and ``offset`` (the
  ``/proc/udm/dmm_extents`` header labels the address ``base + offset``), the
  size, the attribute, a parent pointer and the extent id.
* ``0x324`` (extent ``0x461``) and ``0x320`` (extent ``0x459``) are allocated
  under ``0x45b``, under root ``0x45a``: base 0 and offset 0, so the grant is
  at PA 0 because the root's configured base is 0.
* ``0x12e``'s extent ``0x16c`` is allocated as a leaf under root ``0x2f``
  (base ``0x1A000000``, offset ``0x1295000``), not on the ``0x45b`` tail.

Unit ``0x324``'s arguments are also checked in code (E2780 stated them; here
they are tested): in function ``0x638a6b18``, ``r5`` is the result of
``bl 0x63d1ff94``, and ``cmp r0, #0; bne`` leaves only ``r5 == 0`` on the
fall-through. No branch in the function enters the segment
``(0x638a6b72, 0x638a6bb2]``, ``r5`` is not written in it (it is callee-saved
across the one call there), and the request is ``AllocNew(0x324, 1, r5 = 0,
out, rule 5)``.

The meaning of attribute ``0x00020000`` is not decoded here. The test runs one
freshly built accepted 7-binary VM per unit, as in E2779-E2782.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import gc
import struct
import unittest
from collections import Counter

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_site_grants as e2779

ALLOCNEW = e2779.ALLOCNEW
DMM_BASE = 0x01200000          # where the harness loads dmm.ko
DMM_SPAN = 0x00200000          # dmm.ko text, data and bss in the VM
ROOT_ROW = 0x14                # (base, parent, id, size, attribute)
DECLARED_IMPORTS = {"__memzero", "memset", "memcpy", "hwtimer_read_clock_cpu", "_raw_spin_lock", "_raw_spin_unlock"}

# unit -> (count, flag, rule), granted (PA, size), chain from the granted extent to its root:
#   (id, base, offset, size, attribute)
UNITS = {
    0x324: ((1, 0, 5), (0x0, 0x1800000), [
        (0x461, 0x0, 0x0, 0x1800000, 0x00020000),
        (0x45B, 0x0, 0x0, 0x2EF9200, 0x00020000),
        (0x45A, 0x0, 0x0, 0x20000000, 0x00020000),
    ]),
    0x320: ((1, 0, 5), (0x0, 0x2EF9200), [
        (0x459, 0x0, 0x0, 0x2EF9200, 0x00020000),
        (0x45B, 0x0, 0x0, 0x2EF9200, 0x00020000),
        (0x45A, 0x0, 0x0, 0x20000000, 0x00020000),
    ]),
    0x12E: ((1, 0, 5), (0x1B295000, 0x300000), [
        (0x16C, 0x1A000000, 0x1295000, 0x300000, 0x01000001),
        (0x02F, 0x0, 0x1A000000, 0x6000000, 0x01000001),
    ]),
}
# 0x324's request path: owner function, its size, segment (lo, site), key instructions
PATH_0X324 = (0x638A6B18, 0xE6, (0x638A6B72, 0x638A6BB2), [
    (0x638A6B6E, "bl", "#0x63d1ff94"), (0x638A6B72, "mov", "r5, r0"), (0x638A6B74, "cmp", "r0, #0"),
    (0x638A6B76, "bne", "#0x638a6be0"), (0x638A6BA4, "movs", "r3, #5"), (0x638A6BA6, "movs", "r1, #1"),
    (0x638A6BA8, "str", "r3, [sp]"), (0x638A6BAA, "mov.w", "r0, #0x324"), (0x638A6BAE, "mov", "r2, r5"),
    (0x638A6BB2, "bl", "#0x63940284"),
])
# Root rows as dmm.ko parsed them: id -> (base, parent, size, attribute)
ROOTS = {
    0x45A: (0x00000000, 0x14, 0x20000000, 0x00020000),
    0x02F: (0x1A000000, 0x15, 0x06000000, 0x01000001),
}


def _build_vm():
    """Build the accepted VM and also return the import names and dmm.ko's symbols."""
    gc.collect()  # each VM commits about 2.5 GB; see tests/test_idtdmm_d1b_seven_binary_register.py
    cls = s2d.s1b_harness.OriginalFirmwareS1bLiroBackupCommandReplayTests
    original = cls.__dict__["_load_ko"]
    captured: dict = {}

    def capture(mu, raw, base, ext_base, ext_dict, ext_rev):
        captured["rev"] = ext_rev
        result = original.__func__(mu, raw, base, ext_base, ext_dict, ext_rev)
        if base == DMM_BASE:
            captured["dmm"] = result[0]
        return result

    s2d.TestAvcamS2dSevenBinaryTagsAndContracts.setUpClass()
    helper = s2d.TestAvcamS2dSevenBinaryTagsAndContracts()
    cls._load_ko = staticmethod(capture)
    try:
        vm = helper._build_seven_binary_vm()
    finally:
        cls._load_ko = original
    return vm, captured["rev"], captured["dmm"]


def _root_table(mu, call_fn, dmm_fns) -> list[tuple[int, int, int, int, int]]:
    """Rows (base, parent, id, size, attribute) up to the id == 0xffffffff end row."""
    # The getter returns the address of the module's pointer to the table.
    table = struct.unpack("<I", bytes(mu.mem_read(call_fn(dmm_fns["dmm_ext_tbl_GetRootExtentTbl"]), 4)))[0]
    rows = []
    for index in range(64):
        row = struct.unpack("<5I", bytes(mu.mem_read(table + ROOT_ROW * index, ROOT_ROW)))
        if row[2] == 0xFFFFFFFF:
            return rows
        rows.append(row)
    raise AssertionError("root table has no end row within 64 rows")


def _chain(mu, pa: int, size: int, extent_id: int) -> list[tuple[int, int, int, int, int]]:
    """Run-time extent records from the one holding (pa, size, id) up through parent pointers.

    Record words: +0x04 base, +0x08 offset, +0x0C size, +0x10 attribute,
    +0x1C parent record (0 at a root), +0x20 extent id.
    """
    mem = bytes(mu.mem_read(DMM_BASE, DMM_SPAN))
    found = []
    for off in range(0, DMM_SPAN - 0x24, 4):
        w = struct.unpack_from("<9I", mem, off)
        if w[8] == extent_id and w[3] == size and (w[1] + w[2]) & 0xFFFFFFFF == pa:
            found.append(DMM_BASE + off)
    assert len(found) == 1, (hex(extent_id), [hex(a) for a in found])
    chain, record = [], found[0]
    while record:
        w = struct.unpack("<9I", bytes(mu.mem_read(record, 0x24)))
        chain.append((w[8], w[1], w[2], w[3], w[4]))
        assert len(chain) <= 16, "parent loop"
        record = w[7]
    return chain


def _grant(unit: int, count: int, flag: int, rule: int, extent_id: int) -> dict:
    from unicorn import UC_HOOK_CODE

    (mu, call_fn, _fns, stub_hits, _sends, _reg), ext_rev, dmm_fns = _build_vm()
    roots = _root_table(mu, call_fn, dmm_fns)
    imports: list[str] = []
    logs: list[int] = []
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: imports.append(ext_rev[a & ~3]) if (a & ~3) in ext_rev else None,
                begin=0x01F80000, end=0x01F81FFF)
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: logs.append(a), begin=e2779.LOG, end=e2779.LOG)
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x80)
    stub_hits.clear()
    ret = call_fn(ALLOCNEW | 1, unit, count, flag, out, stack4=rule)
    raw = bytes(mu.mem_read(out, 0x80))
    n = raw[8]
    extents = [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 8))]
    chain = _chain(mu, *extents[0], extent_id) if n == 1 else []
    return {"ret": ret, "handle": struct.unpack_from("<H", raw, 4)[0], "n": n, "extents": extents,
            "chain": chain, "roots": roots, "imports": Counter(imports), "logs": logs,
            "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamRootBaseGrants(unittest.TestCase):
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
        cls.grants = {unit: _grant(unit, *args, chain[0][0]) for unit, (args, _g, chain) in UNITS.items()}

    def test_0x324_path_fixes_the_arguments(self):
        fn, size, (lo, site), keys = PATH_0X324
        insns = e2780._insns(self.img, fn, size)
        by_addr = {i.address: (i.mnemonic, i.op_str) for i in insns}
        for addr, mnemonic, op_str in keys:
            self.assertEqual(by_addr.get(addr), (mnemonic, op_str), hex(addr))
        self.assertEqual(e2780._entries(insns, lo, site), set())
        # r5 is not written between the test and the call.
        for i in insns:
            if lo < i.address < site:
                self.assertFalse(i.op_str.startswith("r5,") and i.mnemonic not in ("cmp", "str", "strh", "strb"),
                                 hex(i.address))
        self.assertIn(site, handoff._direct_callers(self.img, s2d.ORIL_BASE, {ALLOCNEW})[ALLOCNEW])

    def test_dmm_ko_grants(self):
        for unit, (_args, granted, _chain) in UNITS.items():
            g = self.grants[unit]
            key = hex(unit)
            self.assertEqual(g["ret"], 0, key)
            self.assertEqual(g["handle"], 0x0403, key)
            self.assertEqual(g["n"], 1, key)
            self.assertEqual(g["extents"], [granted], key)
            self.assertEqual(g["logs"], [], key)
            self.assertEqual(g["stub_hits"], [], key)
            self.assertLessEqual(set(g["imports"]), DECLARED_IMPORTS, key)
            self.assertEqual(g["imports"]["_raw_spin_lock"], g["imports"]["_raw_spin_unlock"], key)

    def test_root_rows_as_parsed_by_dmm_ko(self):
        for unit, g in self.grants.items():
            self.assertEqual(len(g["roots"]), 25, hex(unit))  # E0866 saw 25 roots live
            for root, (base, parent, size, attribute) in ROOTS.items():
                rows = [row for row in g["roots"] if row[2] == root]
                self.assertEqual(rows, [(base, parent, root, size, attribute)], (hex(unit), hex(root)))
            # 0x45a is the only root with attribute 0x00020000, and the only root at base 0.
            self.assertEqual([r[2] for r in g["roots"] if r[4] == 0x00020000], [0x45A], hex(unit))
            self.assertEqual([r[2] for r in g["roots"] if r[0] == 0], [0x45A], hex(unit))

    def test_granted_extent_chain_to_root(self):
        for unit, (_args, (pa, size), chain) in UNITS.items():
            got = self.grants[unit]["chain"]
            self.assertEqual(got, chain, hex(unit))
            leaf = got[0]
            self.assertEqual(((leaf[1] + leaf[2]) & 0xFFFFFFFF, leaf[3]), (pa, size), hex(unit))
            root_id, _b, root_offset, root_size, root_attr = got[-1]
            base, _parent, cfg_size, cfg_attr = ROOTS[root_id]
            # A root record's offset is its configured base; base and attribute come from the config row.
            self.assertEqual((root_offset, root_size, root_attr), (base, cfg_size, cfg_attr), hex(unit))

    def test_pa_zero_comes_from_root_0x45a(self):
        for unit in (0x324, 0x320):
            chain = self.grants[unit]["chain"]
            self.assertEqual(chain[-1][0], 0x45A, hex(unit))
            self.assertTrue(all(base == 0 and offset == 0 for _i, base, offset, _s, _a in chain), hex(unit))

    def test_0x12e_extent_is_not_on_the_0x45b_tail(self):
        ids = [entry[0] for entry in self.grants[0x12E]["chain"]]
        self.assertEqual(ids, [0x16C, 0x02F])
        self.assertNotIn(0x45B, ids)


if __name__ == "__main__":
    unittest.main()
