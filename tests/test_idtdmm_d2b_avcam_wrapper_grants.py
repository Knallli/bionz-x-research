"""D2B: nine av-cam DMM units requested through the C++ AllocNew wrapper 0x63940be4 (E2784).

The wrapper ``0x63940be4`` (E0871, E2778) takes ``(this r0, unit r1, count r2,
flag r3, rule [sp])``. It passes ``r1, r2, r3`` and the halfword rule to
``AllocNew`` ``0x63940284`` at ``0x63940bfa`` and, on success, writes the handle,
the extent count, the unit and the first extent into ``this``. For nine units,
each call site sets every argument in the straight-line block just before the
``bl``. This test:

* checks each site's key instructions, that the ``bl`` is a direct caller of
  the wrapper, and that no branch in the owning function enters the block
  except the listed ones (E2780's entry scan);
* replays each argument set on a freshly built accepted 7-binary VM: the
  wrapper is called on zeroed scratch ``this`` with the site's arguments, and
  reaches the original ``dmm.ko`` through ``AllocNew``;
* follows ``dmm.ko``'s run-time extent records from each grant to its root
  (E2783).

Declared input: ``this`` is zeroed scratch memory, not the site's own object
(a PC-relative global, or ``sp + 8`` for ``0x14b``). The wrapper writes
``this`` and reads back only what it wrote.

``0x14b`` asks for count 0 and gets a handle with no extent; it is recorded,
not promoted. ``0x3ee`` has a second site at ``0x63774660``: a retry with the
same arguments, reached only when the first call returns non-zero (``cbz r0``
skips it on success). The rule register ``r6`` survives the first call
because the wrapper saves ``r4-r6``.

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

ALLOCNEW = 0x63940284
WRAPPER = 0x63940BE4
WRAPPER_ALLOCNEW_SITE = 0x63940BFA
LOG = 0x6393FF0C
DECLARED_IMPORTS = e2783.DECLARED_IMPORTS
SUBS5 = ("subs", "r3, #5")    # r3 = 5 (the stored rule) - 5 = 0

# unit -> sites [(owner fn, fn size, (block start, site), allowed entries, key instructions)],
#         (count, flag, rule), first extent (PA, size) or None,
#         run-time chain from the granted extent to its root: (id, base, offset, size, attribute)
UNITS = {
    0x113: ([(0x6376ABF4, 0xA8, (0x6376AC36, 0x6376AC48), set(),
              [(0x6376AC36, "movs", "r3, #5"), (0x6376AC3A, "movw", "r1, #0x113"), (0x6376AC3E, "str", "r3, [sp]"),
               (0x6376AC40, "movs", "r2, #1"), (0x6376AC44, *SUBS5)])],
            (1, 0, 5), (0xFE471E80, 0x2300),
            [(0x151, 0xFE3D2000, 0x9FE80, 0x2300, 0x01010000), (0x026, 0xFE000000, 0x3D2000, 0xFB900, 0x01010000),
             (0x00C, 0x0, 0xFE000000, 0x600000, 0x01010000)]),
    # 0x638f5e92 is a join: the other path reaches it with r1 = r2 + 0x27 or r3, so the unit
    # is 0x14b only on the path that starts at 0x638f5e8e.
    0x14B: ([(0x638F5E50, 0x98, (0x638F5E8E, 0x638F5E9E), {(0x638F5E8C, 0x638F5E92)},
              [(0x638F5E8E, "movw", "r1, #0x14b"), (0x638F5E92, "add", "r5, sp, #8"), (0x638F5E94, "movs", "r2, #0"),
               (0x638F5E96, "movs", "r3, #5"), (0x638F5E98, "mov", "r0, r5"), (0x638F5E9A, "str", "r3, [sp]"),
               (0x638F5E9C, "mov", "r3, r2")])],
            (0, 0, 5), None, []),
    0x31D: ([(0x6377395C, 0x144, (0x6377399E, 0x637739B0), set(),
              [(0x6377399E, "movs", "r3, #5"), (0x637739A2, "movw", "r1, #0x31d"), (0x637739A6, "str", "r3, [sp]"),
               (0x637739A8, "movs", "r2, #1"), (0x637739AC, *SUBS5)])],
            (1, 0, 5), (0x17CCB000, 0x80000),
            [(0x453, 0x14000000, 0x3CCB000, 0x80000, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x331: ([(0x63B2AB66, 0x94, (0x63B2AB74, 0x63B2AB86), set(),
              [(0x63B2AB76, "movs", "r3, #5"), (0x63B2AB78, "movw", "r1, #0x331"), (0x63B2AB7C, "str", "r3, [sp]"),
               (0x63B2AB80, "movs", "r2, #1"), (0x63B2AB84, *SUBS5)])],
            (1, 0, 5), (0x1A000000, 0x19CD000),
            [(0x46E, 0x1A000000, 0x0, 0x19CD000, 0x01000001), (0x033, 0x1A000000, 0x0, 0x3000000, 0x01000001),
             (0x02F, 0x0, 0x1A000000, 0x6000000, 0x01000001)]),
    0x338: ([(0x63772E6C, 0x9C, (0x63772EA2, 0x63772EB4), set(),
              [(0x63772EA2, "movs", "r3, #5"), (0x63772EA6, "mov.w", "r1, #0x338"), (0x63772EAA, "str", "r3, [sp]"),
               (0x63772EAC, "movs", "r2, #0x11"), (0x63772EB0, *SUBS5)])],
            (0x11, 0, 5), (0xFE32D500, 0xC800),
            [(0x476, 0xFE000000, 0x32D500, 0xC800, 0x01010000), (0x025, 0xFE000000, 0x0, 0x3D2000, 0x01010000),
             (0x00C, 0x0, 0xFE000000, 0x600000, 0x01010000)]),
    0x346: ([(0x63B3BC9E, 0x5A, (0x63B3BCA6, 0x63B3BCB8), set(),
              [(0x63B3BCA8, "movs", "r3, #5"), (0x63B3BCAA, "movw", "r1, #0x346"), (0x63B3BCAE, "str", "r3, [sp]"),
               (0x63B3BCB2, "movs", "r2, #1"), (0x63B3BCB6, *SUBS5)])],
            (1, 0, 5), (0x17AE3000, 0x25800),
            [(0x488, 0x14000000, 0x3AE3000, 0x25800, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x3A6: ([(0x6376BC44, 0xD8, (0x6376BC7A, 0x6376BC8C), set(),
              [(0x6376BC7A, "movs", "r3, #5"), (0x6376BC7E, "movw", "r1, #0x3a6"), (0x6376BC82, "str", "r3, [sp]"),
               (0x6376BC84, "movs", "r2, #0x11"), (0x6376BC88, *SUBS5)])],
            (0x11, 0, 5), (0x17CBC000, 0xF000),
            [(0x4EE, 0x14000000, 0x3CBC000, 0xF000, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x3EC: ([(0x637744B0, 0x14C, (0x637744E6, 0x637744F8), set(),
              [(0x637744E6, "movs", "r3, #5"), (0x637744EA, "mov.w", "r1, #0x3ec"), (0x637744EE, "str", "r3, [sp]"),
               (0x637744F0, "movs", "r2, #0x11"), (0x637744F4, *SUBS5)])],
            (0x11, 0, 5), (0x1991F800, 0x18000),
            [(0x544, 0x14000000, 0x591F800, 0x18000, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x3EE: ([(0x63774638, 0x138, (0x6377463A, 0x6377464C), set(),
              [(0x6377463A, "movs", "r2, #0x11"), (0x6377463E, "movw", "r1, #0x3ee"), (0x63774642, "movs", "r3, #0"),
               (0x63774644, "movs", "r6, #5"), (0x63774648, "str", "r6, [sp]")]),
             # Retry: only after the first call returns non-zero (cbz r0 skips it on success).
             (0x63774638, 0x138, (0x63774650, 0x63774660), set(),
              [(0x63774650, "mov", "r5, r0"), (0x63774652, "cbz", "r0, #0x63774678"),
               (0x63774656, "movw", "r1, #0x3ee"), (0x6377465A, "movs", "r2, #0x11"), (0x6377465C, "movs", "r3, #0"),
               (0x6377465E, "str", "r6, [sp]")])],
            (0x11, 0, 5), (0xFE4CE000, 0x18000),
            [(0x54B, 0xFE4CE000, 0x0, 0x18000, 0x01010000), (0x54D, 0xFE4CE000, 0x0, 0x61A80, 0x01010000),
             (0x569, 0xFE4CE000, 0x0, 0xC7E80, 0x01010000), (0x027, 0xFE000000, 0x4CE000, 0x12CF00, 0x01010000),
             (0x00C, 0x0, 0xFE000000, 0x600000, 0x01010000)]),
}


def _replay(unit: int, count: int, flag: int, rule: int, extent_id: int | None) -> dict:
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2

    (mu, call_fn, _fns, stub_hits, _sends, _reg), ext_rev, _dmm = e2783._build_vm()
    rec: dict[str, list] = {"imports": [], "allocnew": [], "logs": []}
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: rec["imports"].append(ext_rev[a & ~3]) if (a & ~3) in ext_rev else None,
                begin=0x01F80000, end=0x01F81FFF)
    mu.hook_add(UC_HOOK_CODE, lambda u, *_: rec["allocnew"].append(
        (u.reg_read(UC_ARM_REG_R0), u.reg_read(UC_ARM_REG_R1), u.reg_read(UC_ARM_REG_R2),
         (u.reg_read(UC_ARM_REG_LR) & ~1) - 4)), begin=ALLOCNEW, end=ALLOCNEW)
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: rec["logs"].append(a), begin=LOG, end=LOG)
    obj = s2d.SCRATCH + 0x1E000
    mu.mem_write(obj, b"\0" * 0x40)
    stub_hits.clear()
    ret = call_fn(WRAPPER | 1, obj, unit, count, flag, stack4=rule)
    handle, n, got_unit, pa, size = struct.unpack("<HBxIII", bytes(mu.mem_read(obj, 16)))
    chain = e2783._chain(mu, pa, size, extent_id) if n == 1 and extent_id is not None else []
    return {"ret": ret, "handle": handle, "n": n, "unit": got_unit, "extent": (pa, size), "chain": chain,
            "imports": Counter(rec["imports"]), "allocnew": rec["allocnew"], "logs": rec["logs"],
            "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamWrapperGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {ALLOCNEW, WRAPPER})
        cls.runs = {unit: _replay(unit, *args, chain[0][0] if chain else None)
                    for unit, (_sites, args, _g, chain) in UNITS.items()}

    def test_wrapper_forwards_its_arguments_to_allocnew(self):
        insns = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, WRAPPER, 0x1C)}
        self.assertEqual(insns[0x63940BE8], ("mov", "r5, r1"))
        self.assertEqual(insns[0x63940BEC], ("ldrh.w", "r1, [sp, #0x88]"))   # rule: caller's [sp] after push + 0x78
        self.assertEqual(insns[0x63940BF0], ("mov", "r0, r5"))
        self.assertEqual(insns[0x63940BF2], ("str", "r1, [sp]"))
        self.assertEqual(insns[0x63940BF4], ("mov", "r1, r2"))
        self.assertEqual(insns[0x63940BF6], ("mov", "r2, r3"))
        self.assertEqual(insns[0x63940BE4], ("push", "{r4, r5, r6, lr}"))      # r6 survives the call (0x3ee retry)
        self.assertIn(WRAPPER_ALLOCNEW_SITE, self.callers[ALLOCNEW])

    def test_site_blocks_fix_the_arguments(self):
        for unit, (sites, *_rest) in UNITS.items():
            for fn, size, (lo, site), entries, keys in sites:
                key = (hex(unit), hex(site))
                self.assertIn(site, self.callers[WRAPPER], key)
                insns = e2780._insns(self.img, fn, size)
                by_addr = {i.address: (i.mnemonic, i.op_str) for i in insns}
                self.assertEqual(by_addr.get(site), ("bl", "#0x63940be4"), key)
                for addr, mnemonic, op_str in keys:
                    self.assertEqual(by_addr.get(addr), (mnemonic, op_str), (key, hex(addr)))
                self.assertEqual(e2780._entries(insns, lo, site), entries, key)
                # Between the block start and the call, nothing else writes r1, r2, r3 or the rule register.
                setters = {addr for addr, *_x in keys}
                for i in insns:
                    if lo <= i.address < site and i.address not in setters:
                        dest = i.op_str.split(",")[0].strip()
                        self.assertFalse(i.mnemonic not in ("cmp", "cbz", "cbnz", "str", "strh", "strb", "bl")
                                         and dest in ("r1", "r2", "r3", "r6"), (key, hex(i.address)))

    def test_dmm_ko_grants_through_the_wrapper(self):
        for unit, (_sites, (count, flag, _rule), extent, _chain) in UNITS.items():
            run = self.runs[unit]
            key = hex(unit)
            self.assertEqual(run["ret"], 0, key)
            self.assertEqual(run["allocnew"], [(unit, count, flag, WRAPPER_ALLOCNEW_SITE)], key)
            self.assertEqual(run["handle"], 0x0403, key)
            self.assertEqual(run["unit"], unit, key)
            self.assertEqual(run["n"], 0 if extent is None else 1, key)
            if extent is not None:
                self.assertEqual(run["extent"], extent, key)
            self.assertEqual(run["logs"], [], key)
            self.assertEqual(run["stub_hits"], [], key)
            self.assertLessEqual(set(run["imports"]), DECLARED_IMPORTS, key)
            self.assertEqual(run["imports"]["_raw_spin_lock"], run["imports"]["_raw_spin_unlock"], key)

    def test_granted_extent_chain_to_root(self):
        for unit, (*_head, chain) in UNITS.items():
            self.assertEqual(self.runs[unit]["chain"], chain, hex(unit))


if __name__ == "__main__":
    unittest.main()
