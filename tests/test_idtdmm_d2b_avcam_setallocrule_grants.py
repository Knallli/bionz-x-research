"""D2B: av-cam sets dmm.ko's allocation rule; eight rule-gated units are granted (E2793).

E2787-E2792 found units that ``dmm.ko`` refuses or queues on the 7-binary VM because
its current allocation rule is 0. av-cam changes that rule itself:

* ``0x638b5f7c`` maps the camera mode to a rule: an override byte if non-zero,
  else a ``tbb`` over modes ``0..0x21`` returning 0, 1, 2, 4, ``0xc``, ``0xd`` or
  (through ``0x638b5f54``) 4 or 5.
* ``0x63d368ba(rule, out)`` calls ``0x63941064(rule, 5, out)``, which sends opcode
  ``0x14`` with the rule at message ``+2`` to ``dmm.ko``'s queue and waits for the reply
  (``0x639410da``). ``dmm.ko``'s dispatch table maps opcode ``0x14`` to
  ``dmm_ctrl_SetAllocRuleHdlr``.

Replay: E2788's declared ``DMM_RECEIVE_LOOP``, applied at SetAllocRule's reply
receive as well as AllocNewWait's. After ``0x63d368ba(rule)``, ``dmm.ko``'s current rule
is ``rule``. Under each non-zero rule av-cam can set (1, 2, 4, 5, ``0xc``, ``0xd``) the
units below are granted, through the same entry points as their owners use, with
the same size under every rule that grants them.

Skips without Unicorn, Capstone or the extracted ILCE-6400 2.00 updater tree.
"""
from __future__ import annotations

import io
import struct
import unittest
from collections import Counter

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d
from tests import test_idtdmm_d1a_idt_block_handoff as handoff
from tests import test_idtdmm_d2b_avcam_allocnewwait_grants as e2788
from tests import test_idtdmm_d2b_avcam_path_grants as e2780
from tests import test_idtdmm_d2b_avcam_root_base_grants as e2783
from tests import test_idtdmm_d2b_avcam_wrapper_register_grants as e2785

ALLOCNEW, WAIT_WRAPPER, OPEN = 0x63940284, 0x63D3681A, 0x63940978
RULE_WRAPPER, SET_RULE = 0x63D368BA, 0x63941064
RECEIVE_RETURNS = {e2788.WAIT_RECEIVE_RETURN, 0x639410DE}   # AllocNewWait's and SetAllocRule's reply receives
AVCAM_RULES = (1, 2, 4, 5, 0xC, 0xD)
MODE_TO_RULE = 0x638B5F7C
TBB_TABLE, MODES = 0x638B5F98, 0x22

CODE = {
    SET_RULE: (0x184, [(0x639410B8, "movs", "r3, #0x14"), (0x639410BC, "strh", "r3, [r0]"), (0x639410BE, "strb", "r4, [r0, #2]"),
                       (0x639410CA, "bl", "#0x63cd3b8a"), (0x639410DA, "bl", "#0x63cd3b98")]),
    RULE_WRAPPER: (0x2E, [(0x63D368BC, "mov", "r4, r0"), (0x63D368CC, "movs", "r1, #5"), (0x63D368CE, "mov", "r2, r5"),
                          (0x63D368D0, "mov", "r0, r4"), (0x63D368D2, "bl", "#0x63941064")]),
    MODE_TO_RULE: (0x5C, [(0x638B5F86, "ldrb.w", "r3, [r3, #0xaf]"), (0x638B5F8A, "cbz", "r3, #0x638b5f90"),
                          (0x638B5F90, "cmp", "r1, #0x21"), (0x638B5F92, "bhi", "#0x638b5fd6"), (0x638B5F94, "tbb", "[pc, r1]")]),
    0x638B61B0: (0x1B4, [(0x638B62CA, "bl", "#0x638b5f7c"), (0x638B62D4, "uxtb", "r0, r0"), (0x638B62D8, "bl", "#0x63d368ba")]),
}
# tbb target -> rule it returns directly (None: through 0x638b5f54, 4 or 5; 0x638b5fbe: 2 or through 0x638b5f54)
CASES = {0x638B5FBA: 1, 0x638B5FCA: 2, 0x638B5FD6: 0, 0x638B5FDA: 4, 0x638B5FD2: 0xD, 0x638B5FCE: 0xC}

# unit -> (how it is requested, owner sites [(fn, size, [(address, mnemonic, op_str)])], grant (PA, size), granting rules)
UNITS = {
    0x166: ("allocnew", [], (0x1B7FFA00, 0x2A0C00), AVCAM_RULES),       # E2787: 0x63ac54f0 selector, argument 2
    0x195: ("mode1", [(0x638D9258, 0x608, [(0x638D92CC, "movw", "r1, #0x195"), (0x638D92D0, "movs", "r2, #1"),
                                           (0x638D92D4, "bl", "#0x638e7830")])],
            (0x1B74B000, 0xB4A00), AVCAM_RULES),
    0x236: ("mode1", [], (0x1B800000, 0x1800000), AVCAM_RULES),         # E2789 sites
    0x23E: ("mode1", [], (0x1B800000, 0x600000), AVCAM_RULES),          # E2789 sites
    0x167: ("mode0", [(0x638D76E4, 0x32C, [(0x638D7702, "movs", "r1, #0"), (0x638D7706, "movw", "r0, #0x167"),
                                           (0x638D770C, "mov", "r2, r1"), (0x638D770E, "mov.w", "r3, #-1"),
                                           (0x638D7712, "bl", "#0x63d3681a")])],
            (0x1BAA0600, 0x14B80), AVCAM_RULES),
    0x2B7: ("mode0", [(0x638AF6D2, 0x13E, [(0x638AF6EC, "cmp", "r1, #0x17"), (0x638AF6EE, "beq", "#0x638af706"),
                                           (0x638AF706, "movs", "r4, #5"), (0x638AF708, "movw", "r5, #0x2b7"),
                                           (0x638AF70C, "b", "#0x638af786")])],
            (0x1A000000, 0xC5C100), AVCAM_RULES),
    0x196: ("mode0", [(0x638AF6D2, 0x13E, [(0x638AF6FC, "cmp", "r1, #0x22"), (0x638AF6FE, "beq", "#0x638af70e"),
                                           (0x638AF70E, "movs", "r4, #5"), (0x638AF710, "mov.w", "r5, #0x196"),
                                           (0x638AF714, "b", "#0x638af786")])],
            (0x1AC5C100, 0xAEE460), AVCAM_RULES),
    0x155: ("mode0", [(0x638AF6D2, 0x13E, [(0x638AF700, "cmp", "r1, #0x31"), (0x638AF704, "b", "#0x638af77c"),
                                           (0x638AF77C, "movs", "r4, #5"), (0x638AF77E, "movw", "r5, #0x155"),
                                           (0x638AF782, "b", "#0x638af786")])],
            (0x1B800000, 0xC5C100), (0xC, 0xD)),
}


def _session():
    """A fresh VM with DMM_RECEIVE_LOOP serviced at both reply receives."""
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP

    (mu, call_fn, _fns, stub_hits, _s, _r), ext_rev, dmm = e2783._build_vm()
    by_addr = {v & ~1: k for k, v in dmm.items()}
    rec = {"dmm": Counter(), "imports": Counter(), "runs": 0, "stops": []}
    st = {"busy": False, "receives": 0}
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: rec["dmm"].update([by_addr[a]]) if a in by_addr else None,
                begin=e2783.DMM_BASE, end=e2783.DMM_BASE + 0x1FFFFF)
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: rec["imports"].update([ext_rev[a & ~3]]) if (a & ~3) in ext_rev else None,
                begin=0x01F80000, end=0x01F81FFF)
    rcv = dmm["dmm_uipc_RcvMsg"] & ~1
    mu.mem_map(e2788.SENTINEL, 0x1000)

    def on_dmm_receive(u, *_):
        if st["busy"]:
            st["receives"] += 1
            if st["receives"] == 2:
                u.emu_stop()

    def on_wait(u, *_):
        if st["busy"] or (u.reg_read(UC_ARM_REG_LR) & ~1) not in RECEIVE_RETURNS:
            return
        st["busy"], st["receives"] = True, 0
        rec["runs"] += 1
        ctx = u.context_save()
        try:
            u.reg_write(UC_ARM_REG_SP, e2788.DMM_THREAD_BLOCK + 0x1F00)
            u.reg_write(UC_ARM_REG_LR, e2788.SENTINEL)
            u.reg_write(UC_ARM_REG_CPSR, u.reg_read(UC_ARM_REG_CPSR) & ~(0x20 | (3 << 25) | (0x3F << 10)))
            u.emu_start(dmm["dmm_ctrl_Main"], e2788.SENTINEL, count=20_000_000)
            rec["stops"].append(u.reg_read(UC_ARM_REG_PC))
        finally:
            u.context_restore(ctx)
            st["busy"] = False

    mu.hook_add(UC_HOOK_CODE, on_dmm_receive, begin=rcv, end=rcv)
    mu.hook_add(UC_HOOK_CODE, on_wait, begin=e2788.ORIL_RECEIVE, end=e2788.ORIL_RECEIVE)
    return mu, call_fn, dmm, stub_hits, rec, rcv


def _current_rule(mu, call_fn, dmm) -> int:
    out = s2d.SCRATCH + 0x1B000
    mu.mem_write(out, b"\0" * 4)
    call_fn(dmm["dmm_ext_ctrl_GetCurrentAllocRule"], out)
    return struct.unpack("<H", bytes(mu.mem_read(out, 2)))[0]


def _reply(mu, out):
    raw = bytes(mu.mem_read(out, 0x30))
    handle, n = struct.unpack_from("<H", raw, 4)[0], struct.unpack_from("<H", raw, 8)[0]
    return handle, [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 4))]


def _under_rule(unit: int, kind: str, rule: int | None) -> dict:
    mu, call_fn, dmm, stub_hits, rec, rcv = _session()
    before = _current_rule(mu, call_fn, dmm)
    if rule is not None:
        mu.mem_write(s2d.SCRATCH + 0x1A000, b"\0" * 0x40)
        set_ret = call_fn(RULE_WRAPPER | 1, rule, s2d.SCRATCH + 0x1A000)
    else:
        set_ret = None
    after = _current_rule(mu, call_fn, dmm)
    out = s2d.SCRATCH + 0x1E000
    mu.mem_write(out, b"\0" * 0x80)
    stub_hits.clear()
    if kind == "allocnew":
        ret = call_fn(ALLOCNEW | 1, unit, 1, 0xFFFFFFFF, out, stack4=5)
        raw = bytes(mu.mem_read(out, 0x30))
        extents = [struct.unpack_from("<2I", raw, 0x10)] if raw[8] == 1 else []
    elif kind == "mode1":
        ret = call_fn(WAIT_WRAPPER | 1, unit, 0, 1, 0xFFFFFFFF, stack4=out)
        _h, extents = _reply(mu, out)
    else:
        ret = call_fn(WAIT_WRAPPER | 1, unit, 0, 0, 0xFFFFFFFF, stack4=out)
        handle, _e = _reply(mu, out)
        extents = []
        if ret == 0:
            out2 = s2d.SCRATCH + 0x1C000
            mu.mem_write(out2, b"\0" * 0x80)
            ret = call_fn(OPEN | 1, handle, 0, 0xFFFFFFFF, out2, stack4=5)
            _h, extents = _reply(mu, out2)
    return {"before": before, "set_ret": set_ret, "after": after, "ret": ret, "extents": extents,
            "dmm": rec["dmm"], "imports": rec["imports"], "runs": rec["runs"], "stops": rec["stops"], "rcv": rcv,
            "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamSetAllocRuleGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {RULE_WRAPPER, SET_RULE})
        cls.runs = {(unit, rule): _under_rule(unit, kind, rule)
                    for unit, (kind, *_x) in UNITS.items() for rule in AVCAM_RULES}
        cls.rule0 = {unit: _under_rule(unit, kind, None) for unit, (kind, *_x) in UNITS.items()}

    def test_setallocrule_code_and_dispatch(self):
        for fn, (size, keys) in CODE.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), (hex(fn), hex(addr)))
        self.assertEqual(set(self.callers[SET_RULE]), {0x63D368D2})
        self.assertEqual(set(self.callers[RULE_WRAPPER]), {0x638B62D8, 0x638B6436, 0x638B6752, 0x638B6A06})
        from elftools.elf.elffile import ELFFile

        raw = (s2d._find_extracted_tar_root() / "0700_part_image/dev/nflasha15_unpacked/kmod/dmm.ko").read_bytes()
        elf = ELFFile(io.BytesIO(raw))
        symtab = elf.get_section_by_name(".symtab")
        rodata = {r["r_offset"]: symtab.get_symbol(r["r_info_sym"]).name
                  for r in elf.get_section_by_name(".rel.rodata").iter_relocations()}
        self.assertEqual(rodata[0x80 + 4 * 0x14], "dmm_ctrl_SetAllocRuleHdlr")

    def test_mode_to_rule_table(self):
        table = self.img[TBB_TABLE - s2d.ORIL_BASE:TBB_TABLE - s2d.ORIL_BASE + MODES]
        targets = [TBB_TABLE + 2 * b for b in table]
        insns = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, 0x638B5FBA, 0x26)}
        rules = set()
        for target, rule in CASES.items():
            self.assertIn(target, targets, hex(target))
            self.assertEqual(insns[target], ("movs", f"r0, #{rule:#x}" if rule > 9 else f"r0, #{rule}"), hex(target))
            rules.add(rule)
        self.assertEqual(sorted({targets[m] for m in range(MODES)} - set(CASES)), [0x638B5FBE, 0x638B5FC0])
        five = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, 0x638B5F54, 0x1E)}
        self.assertEqual((five[0x638B5F68], five[0x638B5F6A], five[0x638B5F6E]),
                         (("movhi", "r0, #5"), ("movls", "r0, #4"), ("movs", "r0, #4")))
        self.assertEqual(rules | {5}, {0, *AVCAM_RULES})

    def test_owner_sites(self):
        for unit, (_kind, sites, _g, _r) in UNITS.items():
            for fn, size, keys in sites:
                insns = e2780._insns(self.img, fn, size)
                by_addr = {i.address: (i.mnemonic, i.op_str) for i in insns}
                for addr, mnemonic, op_str in keys:
                    self.assertEqual(by_addr[addr], (mnemonic, op_str), (hex(unit), hex(addr)))
                lo, last = keys[0][0], keys[-1][0]
                if keys[-1][1] == "bl":
                    self.assertEqual(e2780._entries(insns, lo, last), set(), hex(unit))
                    regs = ("r0", "r1", "r2", "r3") if unit == 0x167 else ("r1", "r2")
                    setters = {a for a, m, o in keys if m != "bl"}
                    self.assertEqual(e2785._unexpected_writers(insns, lo, last, regs, setters), [], hex(unit))

    def test_rule_0_does_not_grant(self):
        for unit, run in self.rule0.items():
            self.assertEqual((run["before"], run["after"]), (0, 0), hex(unit))
            self.assertEqual(run["extents"], [], hex(unit))

    def test_avcam_rules_grant(self):
        for (unit, rule), run in self.runs.items():
            key = (hex(unit), rule)
            _kind, _sites, extent, granting = UNITS[unit]
            self.assertEqual((run["before"], run["set_ret"], run["after"]), (0, 0, rule), key)
            self.assertEqual(run["dmm"]["dmm_ctrl_SetAllocRuleHdlr"], 1, key)
            self.assertTrue(all(stop == run["rcv"] for stop in run["stops"]), key)
            self.assertEqual(run["stub_hits"], [], key)
            if rule in granting:
                self.assertEqual((run["ret"], run["extents"]), (0, [extent]), key)
                self.assertNotIn("dmm_ctrl_CmdEnqueue", run["dmm"], key)
            else:
                self.assertEqual(run["extents"], [], key)


if __name__ == "__main__":
    unittest.main()
