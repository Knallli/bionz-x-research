"""D2B: the av-cam AllocNew selector 0x63ac54f0 and its three units (E2787).

E2779 replayed unit ``0x3a8`` at AllocNew site ``0x63ac5528`` in ``0x63ac54f0``.
The same block picks one of three units from the function's first argument
(``r6``), then makes one call with fixed count 1, flag ``0xffffffff`` and rule 5:

* ``r6 == 0``: ``cbz r6`` -> ``mov.w r0, #0x3a8``;
* ``r6 == 1``: ``movw r0, #0x347``, ``cmp r6, #1; it ne`` skips the ``movne``;
* any other ``r6``: ``movne.w r0, #0x166``.

All three callers pass a constant: ``0x63d89d58`` passes 0, ``0x63d89d64``
passes 1 and ``0x63ac5654`` passes 2.

Replayed through av-cam AllocNew on the 7-binary VM, ``dmm.ko`` grants ``0x347``
the whole of extent ``0x30`` (the parent of ``0x3a8``'s extent ``0x4f0``). It
refuses ``0x166``: its candidate extent ``0x33`` has a per-rule limit of 0 under
rule 0, and the module's current allocation rule on the VM is 0. The extent
search (static ``.text+0xa658``) ends with status ``0xfeff`` and AllocNew
returns -4.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import io
import struct
import unittest
from collections import Counter

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_avcam_wrapper_grants as e2784
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

ALLOCNEW = e2784.ALLOCNEW
LOG = e2784.LOG
SELECTOR, SELECTOR_SIZE = 0x63AC54F0, 0x8C
SITE = 0x63AC5528
JOIN = 0x63AC551C
LEAF = 0x63AC54D4   # called between ``mov r6, r0`` and the selector

SELECTOR_KEYS = [
    (0x63AC54F4, "mov", "r6, r0"),
    (0x63AC54F8, "bl", "#0x63ac54d4"),
    (0x63AC5508, "cbz", "r6, #0x63ac5518"),
    (0x63AC550A, "movw", "r0, #0x347"),
    (0x63AC550E, "cmp", "r6, #1"),
    (0x63AC5510, "it", "ne"),
    (0x63AC5512, "movne.w", "r0, #0x166"),
    (0x63AC5516, "b", "#0x63ac551c"),
    (0x63AC5518, "mov.w", "r0, #0x3a8"),
    (0x63AC551C, "movs", "r3, #5"),
    (0x63AC551E, "movs", "r1, #1"),
    (0x63AC5520, "str", "r3, [sp]"),
    (0x63AC5522, "mov.w", "r2, #-1"),
    (0x63AC5526, "add", "r3, sp, #8"),
    (SITE, "bl", "#0x63940284"),
]
JOIN_SETTERS = {0x63AC551C, 0x63AC551E, 0x63AC5522, 0x63AC5526}

# caller function -> (size, [(address, mnemonic, op_str)]) ending in the call
CALLERS = {
    0x63D89D4E: (0x70, [(0x63D89D54, "cbz", "r3, #0x63d89d5c"), (0x63D89D56, "movs", "r0, #0"),
                        (0x63D89D58, "bl", "#0x63ac54f0"), (0x63D89D5E, "cbz", "r3, #0x63d89d68"),
                        (0x63D89D60, "movs", "r0, #1"), (0x63D89D62, "mov", "r1, r4"),
                        (0x63D89D64, "bl", "#0x63ac54f0")]),
    0x63AC5604: (0x108, [(0x63AC564C, "movs", "r0, #2"), (0x63AC564E, "mov", "r1, r5"),
                         (0x63AC5650, "add", "r3, pc"), (0x63AC5652, "strb", "r2, [r3]"),
                         (0x63AC5654, "bl", "#0x63ac54f0")]),
}
SELECTOR_ARGUMENT = {0x63D89D58: 0, 0x63D89D64: 1, 0x63AC5654: 2}
ARGUMENT_SETTER = {0x63D89D58: 0x63D89D56, 0x63D89D64: 0x63D89D60, 0x63AC5654: 0x63AC564C}   # last r0 write

# dmm.ko .text offsets in the static extent search (no symbol; called from dmm_ext_ctrl_AllocExtent)
SEARCH = 0xA658
LIMIT_CMP = 0xA8FC
SEARCH_EXIT = 0xAD04   # shared exit; r7 holds the status
DMM_KEYS = [
    (0xA8C4, "bl", "#0xa23c"),               # r0 = current use count of the candidate extent
    (0xA8F0, "ldr", "r1, [fp, #-0x54]"),     # the allocation rule
    (0xA8F4, "add", "r2, r4, r1"),
    (0xA8F8, "ldrb", "r2, [r2, #0x10]"),     # the candidate's limit under that rule
    (LIMIT_CMP, "cmp", "r0, r2"),
    (0xA900, "bhs", "#0xa914"),
    (0xA914, "orr", "r7, r7, #4"),
    (0xA990, "tst", "r7, #4"),
    (0xA994, "movwne", "r7, #0xfeff"),
    (0xA998, "bne", "#0xad04"),
]

# unit -> (selector argument, granted (PA, size) or None, run-time chain (id, base, offset, size, attribute))
UNITS = {
    0x347: (1, (0x0A000000, 0x3000000),
            [(0x030, 0x0A000000, 0x0, 0x3000000, 0x01000001), (0x02E, 0x0A000000, 0x0, 0x6000000, 0x01000001),
             (0x00F, 0x0, 0x0A000000, 0x6000000, 0x01000001)]),
    0x166: (2, None, []),
}


def _dmm_text() -> bytes:
    from elftools.elf.elffile import ELFFile

    raw = (s2d._find_extracted_tar_root() / "0700_part_image/dev/nflasha15_unpacked/kmod/dmm.ko").read_bytes()
    return ELFFile(io.BytesIO(raw)).get_section_by_name(".text").data()


def _dmm_insns(text: bytes, lo: int, hi: int) -> dict:
    from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs

    return {i.address: (i.mnemonic, i.op_str) for i in Cs(CS_ARCH_ARM, CS_MODE_ARM).disasm(text[lo:hi], lo)}


def _replay(unit: int, extent_id: int | None) -> dict:
    """AllocNew(unit, 1, 0xffffffff, out, rule 5) on a fresh VM, watching dmm.ko's limit check."""
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_FP, UC_ARM_REG_R0, UC_ARM_REG_R2, UC_ARM_REG_R4, UC_ARM_REG_R7

    (mu, call_fn, _fns, stub_hits, _sends, _reg), ext_rev, dmm_fns = e2783._build_vm()
    text_base = (dmm_fns["dmm_ext_ctrl_AllocExtent"] & ~1) - 0xB6FC
    rec: dict[str, list] = {"imports": [], "logs": [], "limits": [], "exits": []}
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: rec["imports"].append(ext_rev[a & ~3]) if (a & ~3) in ext_rev else None,
                begin=0x01F80000, end=0x01F81FFF)
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: rec["logs"].append(a), begin=LOG, end=LOG)

    def limit(u, *_):
        row = u.reg_read(UC_ARM_REG_R4)
        rule = struct.unpack("<I", bytes(u.mem_read(u.reg_read(UC_ARM_REG_FP) - 0x54, 4)))[0]
        rec["limits"].append((struct.unpack("<I", bytes(u.mem_read(row + 8, 4)))[0], u.reg_read(UC_ARM_REG_R0), rule,
                              u.reg_read(UC_ARM_REG_R2), bytes(u.mem_read(row + 0x10, 0x40))))

    mu.hook_add(UC_HOOK_CODE, limit, begin=text_base + LIMIT_CMP, end=text_base + LIMIT_CMP)
    mu.hook_add(UC_HOOK_CODE, lambda u, *_: rec["exits"].append(u.reg_read(UC_ARM_REG_R7) & 0xFFFF),
                begin=text_base + SEARCH_EXIT, end=text_base + SEARCH_EXIT)
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x80)
    current_rule = call_fn(dmm_fns["dmm_ext_ctrl_GetCurrentAllocRule"], out), struct.unpack(
        "<H", bytes(mu.mem_read(out, 2)))[0]
    mu.mem_write(out, b"\0" * 0x80)
    stub_hits.clear()
    ret = call_fn(ALLOCNEW | 1, unit, 1, 0xFFFFFFFF, out, stack4=5)
    raw = bytes(mu.mem_read(out, 0x80))
    n = raw[8]
    extents = [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 8))]
    chain = e2783._chain(mu, *extents[0], extent_id) if n == 1 and extent_id is not None else []
    return {"ret": ret, "handle": struct.unpack_from("<H", raw, 4)[0], "n": n, "extents": extents, "chain": chain,
            "current_rule": current_rule, "text_base": text_base, "limits": rec["limits"], "exits": rec["exits"],
            "imports": Counter(rec["imports"]), "logs": rec["logs"], "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamSelectorGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {ALLOCNEW, SELECTOR})
        cls.runs = {unit: _replay(unit, chain[0][0] if chain else None) for unit, (_a, _g, chain) in UNITS.items()}

    def test_selector_block_picks_the_unit_and_fixes_the_rest(self):
        insns = e2780._insns(self.img, SELECTOR, SELECTOR_SIZE)
        by_addr = {i.address: (i.mnemonic, i.op_str) for i in insns}
        for addr, mnemonic, op_str in SELECTOR_KEYS:
            self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        self.assertIn(SITE, self.callers[ALLOCNEW])
        # Only the selector's own two branches land in it; nothing jumps into the join block.
        self.assertEqual(e2780._entries(insns, 0x63AC5506, SITE), {(0x63AC5508, 0x63AC5518), (0x63AC5516, JOIN)})
        self.assertEqual(e2780._entries(insns, JOIN, SITE), set())
        # The join block writes r1..r3 only with its setters and leaves r0 (the unit) alone.
        self.assertEqual(e2785._unexpected_writers(insns, JOIN, SITE, ("r0", "r1", "r2", "r3"), JOIN_SETTERS), [])
        # r6 is set once from the first argument and kept to the selector (the leaf call does not write it).
        self.assertEqual(e2785._unexpected_writers(insns, 0x63AC54F4, 0x63AC5508, ("r6",), {0x63AC54F4}), [])
        leaf = e2780._insns(self.img, LEAF, 0x12)
        self.assertEqual((leaf[-1].mnemonic, leaf[-1].op_str), ("bx", "lr"))
        self.assertEqual(e2785._unexpected_writers(leaf, LEAF, LEAF + 0x12, ("r6",), set()), [])

    def test_writer_check_control(self):
        insns = e2780._insns(self.img, SELECTOR, SELECTOR_SIZE)
        self.assertEqual(e2785._unexpected_writers(insns, JOIN, SITE, ("r0", "r1", "r2", "r3"),
                                                   JOIN_SETTERS - {0x63AC5522}), [0x63AC5522])

    def test_callers_pass_constant_selector_arguments(self):
        self.assertEqual(set(self.callers[SELECTOR]), set(SELECTOR_ARGUMENT))
        for fn, (size, keys) in CALLERS.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        keys = {addr: (mnemonic, op_str) for _size, rows in CALLERS.values() for addr, mnemonic, op_str in rows}
        for site, value in SELECTOR_ARGUMENT.items():
            self.assertEqual(keys[ARGUMENT_SETTER[site]], ("movs", f"r0, #{value}"), hex(site))
        self.assertEqual({arg: unit for unit, (arg, *_r) in UNITS.items()}, {1: 0x347, 2: 0x166})

    def test_dmm_ko_limit_check_instructions(self):
        text = _dmm_text()
        found = _dmm_insns(text, 0xA8C0, 0xA9A0)
        for addr, mnemonic, op_str in DMM_KEYS:
            self.assertEqual(found[addr], (mnemonic, op_str), hex(addr))
        for run in self.runs.values():
            self.assertEqual(run["text_base"], e2783.DMM_BASE)

    def test_0x347_is_granted_extent_0x30(self):
        run = self.runs[0x347]
        _arg, extent, chain = UNITS[0x347]
        self.assertEqual((run["ret"], run["handle"], run["n"], run["extents"]), (0, 0x0403, 1, [extent]))
        self.assertEqual(run["chain"], chain)
        self.assertEqual(run["exits"], [0, 0, 0])   # status at the search exit, once per level
        self.assertEqual([(rid, count, rule, lim) for rid, count, rule, lim, _l in run["limits"]],
                         [(0x30, 0, 0, 2), (0x2E, 0, 0, 1), (0x0F, 0, 0, 1)])
        self.assertEqual(run["logs"], [])
        self.assertEqual(run["stub_hits"], [])
        self.assertLessEqual(set(run["imports"]), e2784.DECLARED_IMPORTS)
        self.assertEqual(run["imports"]["_raw_spin_lock"], run["imports"]["_raw_spin_unlock"])

    def test_0x166_is_refused_by_the_rule_0_limit(self):
        run = self.runs[0x166]
        self.assertEqual(run["current_rule"], (0, 0))
        self.assertEqual((run["ret"], run["handle"], run["n"], run["extents"]), (0xFFFFFFFC, 0, 0, []))
        self.assertEqual(len(run["limits"]), 1)
        rid, count, rule, lim, limits = run["limits"][0]
        self.assertEqual((rid, count, rule, lim), (0x33, 0, 0, 0))
        # Limit 0 under rule 0, 1 under rules 1..5 and 12..13, 0 elsewhere.
        self.assertEqual([i for i, b in enumerate(limits) if b], [1, 2, 3, 4, 5, 12, 13])
        self.assertEqual(set(limits), {0, 1})
        self.assertEqual(run["exits"], [0xFEFF])
        self.assertEqual(len(run["logs"]), 1)
        self.assertEqual(run["stub_hits"], [])
        self.assertLessEqual(set(run["imports"]), e2784.DECLARED_IMPORTS)
        self.assertEqual(run["imports"]["_raw_spin_lock"], run["imports"]["_raw_spin_unlock"])


if __name__ == "__main__":
    unittest.main()
