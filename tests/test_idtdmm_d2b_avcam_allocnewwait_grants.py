"""D2B: av-cam AllocNewWait requests, serviced by dmm.ko's own receive loop (E2788).

Many av-cam units are requested through ``0x638e7830(ctx, unit, mode, out)`` ->
``0x63d3681a(unit, 0, mode, -1, out)`` -> AllocNewWait ``0x63940dc8``. Unlike
AllocNew, AllocNewWait does not call ``dmm.ko`` directly: it sends its request
to ``dmm.ko``'s UIPC queue ``0x0061003c`` (ORIL ``0x635dd3e8``) and then blocks on
its reply queue (ORIL ``0x635dd43c``, timeout -1). On the 7-binary VM nothing
runs ``dmm.ko``'s receive thread, so the call returns -3.

Declared, opt-in contract (``DMM_RECEIVE_LOOP``): when AllocNewWait enters that
receive, and only from its own call site, the replay runs ``dmm.ko``'s original
thread function ``dmm_ctrl_Main`` once, on the harness's existing thread block
``0x01F02000`` (the same VM task as every other call), until it returns to
``dmm_uipc_RcvMsg`` for its next message. Then av-cam resumes. No reply or
grant is written by the harness.

Controls: without the contract, ``0x26f`` returns -3. With it, ``0x2b4``
replays to the exact PA and size of its live QEMU row (E0878), and ``0xe0b00`` to
its live size. ``0x195`` (``R0=0``) is queued by ``dmm.ko`` instead of answered.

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

CTX_WRAPPER = 0x638E7830
WAIT_WRAPPER = 0x63D3681A
ALLOCNEWWAIT = 0x63940DC8
ORIL_SEND, ORIL_RECEIVE = 0x635DD3E8, 0x635DD43C
WAIT_RECEIVE_RETURN = 0x63940E58   # after ``bl 0x63cd3b98`` (a tail call to ORIL_RECEIVE)
DMM_THREAD_BLOCK = 0x01F02000      # an 8 KiB block of the harness thread area (s2d ``threads + 0x2000``)
AVCAM_THREAD_BLOCK = 0x01F1A000    # the block holding call_fn's stack top 0x01F1BF00
SENTINEL = 0x40000000              # an unmapped gap of the VM; mapped here only as a return address
DECLARED_IMPORTS = e2784.DECLARED_IMPORTS | {"_find_first_zero_bit_le"}

# Instructions the contract relies on (av-cam, Thumb).
FORWARDING = {
    CTX_WRAPPER: (0x58, [(0x638E7838, "mov", "r6, r2"), (0x638E7854, "mov", "r0, r1"),
                         (0x638E7856, "mov.w", "r3, #-1"), (0x638E785A, "movs", "r1, #0"),
                         (0x638E785C, "str", "r5, [sp]"), (0x638E785E, "bl", "#0x63d3681a")]),
    WAIT_WRAPPER: (0x62, [(0x63D36820, "mov", "r5, r2"), (0x63D36834, "movs", "r3, #5"),
                          (0x63D36838, "str", "r3, [sp, #4]"), (0x63D3683A, "mov", "r2, r5"),
                          (0x63D36840, "str", "r4, [sp]"), (0x63D36842, "bl", "#0x63940dc8")]),
    ALLOCNEWWAIT: (0x29C, [(0x63940E04, "ldr", "r2, [pc, #0x21c]"), (0x63940E30, "movs", "r3, #0x55"),
                           (0x63940E36, "str", "r6, [r0, #4]"), (0x63940E3E, "strh", "r5, [r0, #0x16]"),
                           (0x63940E42, "bl", "#0x63cd3b8a"), (0x63940E54, "bl", "#0x63cd3b98")]),
}
TAIL_CALLS = {0x63CD3B94: "#0x635dd3e8", 0x63CD3BA2: "#0x635dd43c"}

# unit -> (sites [(owner, size, (block start, site), key instructions)], grant (PA, size), run-time chain)
UNITS = {
    0x121: ([(0x635CD450, 0x2B8, (0x635CD49A, 0x635CD4AA), [(0x635CD49A, "movw", "r1, #0x121"), (0x635CD49E, "movs", "r2, #1")])],
            (0x1A000000, 0x4800000), [(0x15F, 0x1A000000, 0x0, 0x4800000, 0x01000001), (0x2F, 0x0, 0x1A000000, 0x6000000, 0x01000001)]),
    0x12E: ([(0x635CD450, 0x2B8, (0x635CD548, 0x635CD550), [(0x635CD548, "mov.w", "r1, #0x12e"), (0x635CD54C, "movs", "r2, #1")])],
            (0x1B295000, 0x300000), [(0x16C, 0x1A000000, 0x1295000, 0x300000, 0x01000001), (0x2F, 0x0, 0x1A000000, 0x6000000, 0x01000001)]),
    0x1C3: ([(0x638C6B18, 0x384, (0x638C6C20, 0x638C6C28), [(0x638C6C20, "movw", "r1, #0x1c3"), (0x638C6C24, "movs", "r2, #1")]),
             (0x638DDD40, 0x118, (0x638DDDF0, 0x638DDDF8), [(0x638DDDF0, "movw", "r1, #0x1c3"), (0x638DDDF4, "movs", "r2, #1")]),
             (0x638DDE58, 0xFC, (0x638DDE70, 0x638DDE7A), [(0x638DDE70, "movs", "r2, #1"), (0x638DDE74, "movw", "r1, #0x1c3")])],
            (0x12306000, 0x18000), [(0x20D, 0x12306000, 0x0, 0x18000, 0x01000001), (0x2AF, 0x10000000, 0x2306000, 0x270000, 0x01000001),
                                    (0x1D, 0x0, 0x10000000, 0x4000000, 0x01000001)]),
    0x173617: ([(0x638C81D0, 0x124, (0x638C8254, 0x638C825A), [(0x638C8254, "ldr", None), (0x638C8256, "movs", "r2, #1")]),
                (0x638D5A54, 0x5B0, (0x638D5E0A, 0x638D5E10), [(0x638D5E0A, "ldr", None), (0x638D5E0C, "movs", "r2, #1")]),
                (0x638D6248, 0xE0, (0x638D626E, 0x638D6274), [(0x638D626E, "ldr", None), (0x638D6270, "movs", "r2, #1")])],
               (0x13C9E000, 0x400), [(0x57, 0x13C9E000, 0x0, 0x400, 0x01000001), (0x2B1, 0x10000000, 0x3C9E000, 0xD000, 0x01000001),
                                     (0x1D, 0x0, 0x10000000, 0x4000000, 0x01000001)]),
    0x170417: ([(0x638D1DA0, 0x244, (0x638D1DEE, 0x638D1DF4), [(0x638D1DEE, "ldr", None), (0x638D1DF0, "movs", "r2, #1")])],
               (0x121A9A00, 0xAE2E0), [(0x54, 0x10000000, 0x21A9A00, 0xAE2E0, 0x01000001), (0x1D, 0x0, 0x10000000, 0x4000000, 0x01000001)]),
    0x30700: ([(0x638CF534, 0x140, (0x638CF56A, 0x638CF570), [(0x638CF56A, "ldr", None), (0x638CF56C, "movs", "r2, #1")])],
              (0x167C5200, 0xCB700), [(0x60, 0x14000000, 0x27C5200, 0xCB700, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x17D: ([(0x638D40D0, 0x2C4, (0x638D4134, 0x638D4142), [(0x638D4134, "movw", "r1, #0x17d"), (0x638D4138, "movs", "r2, #1")]),
             (0x638D40D0, 0x2C4, (0x638D416C, 0x638D4174), [(0x638D416C, "movw", "r1, #0x17d"), (0x638D4170, "movs", "r2, #1")]),
             (0x638D40D0, 0x2C4, (0x638D4192, 0x638D419A), [(0x638D4192, "movw", "r1, #0x17d"), (0x638D4196, "movs", "r2, #1")]),
             (0x638D40D0, 0x2C4, (0x638D41B0, 0x638D41BE), [(0x638D41B0, "movw", "r1, #0x17d"), (0x638D41B4, "movs", "r2, #1")])],
            (0x17C00000, 0x2F000), [(0x1BB, 0x14000000, 0x3C00000, 0x2F000, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
    0x1E5: ([(0x638D83E8, 0x518, (0x638D8434, 0x638D843C), [(0x638D8434, "movw", "r1, #0x1e5"), (0x638D8438, "movs", "r2, #1")])],
            (0x11E0D000, 0x15800), [(0x23C, 0x10000000, 0x1E0D000, 0x15800, 0x01000001), (0x1D, 0x0, 0x10000000, 0x4000000, 0x01000001)]),
    0x1E6: ([(0x638D83E8, 0x518, (0x638D845E, 0x638D8466), [(0x638D845E, "mov.w", "r1, #0x1e6"), (0x638D8462, "movs", "r2, #1")])],
            (0x11E22800, 0x6400), [(0x23D, 0x10000000, 0x1E22800, 0x6400, 0x01000001), (0x1D, 0x0, 0x10000000, 0x4000000, 0x01000001)]),
    0x173762: ([(0x638DDD40, 0x118, (0x638DDD4E, 0x638DDD54), [(0x638DDD4E, "ldr", None), (0x638DDD50, "movs", "r2, #1")])],
               (0x12A56000, 0xC000), [(0x4E, 0x12A56000, 0x0, 0xC000, 0x01000001), (0x2B0, 0x10000000, 0x2A56000, 0x3A8000, 0x01000001),
                                      (0x1D, 0x0, 0x10000000, 0x4000000, 0x01000001)]),
}
# 0x26f is requested straight through 0x63d3681a(unit, 0, mode 1, -1, out).
DIRECT = {
    0x26F: ([(0x638AEA84, 0xA4, (0x638AEABE, 0x638AEACC),
              [(0x638AEABE, "movs", "r2, #1"), (0x638AEAC0, "movw", "r0, #0x26f"), (0x638AEAC4, "movs", "r1, #0"),
               (0x638AEAC6, "mov.w", "r3, #-1")]),
             (0x638AEA84, 0xA4, (0x638AEADA, 0x638AEAE8),
              [(0x638AEADA, "movs", "r2, #1"), (0x638AEADC, "movw", "r0, #0x26f"), (0x638AEAE0, "movs", "r1, #0"),
               (0x638AEAE2, "mov.w", "r3, #-1")])],
            (0x17D4B000, 0x20BF80), [(0x329, 0x14000000, 0x3D4B000, 0x20BF80, 0x01000001), (0x4EC, 0x0, 0x14000000, 0x6000000, 0x01000001)]),
}
CONTROLS = {
    0x2B4: ((0x10B3C580, 0xC00000), 0x3C2),   # equal to the live QEMU row (E0878): pa=0x10b3c580, sz=0xc00000
    0xE0B00: ((0x1096C700, 0x1000), 0xE4),    # live QEMU row (E0878): pa=0x10971700, sz=0x1000 (size equal)
}


def _dmm_ko():
    from elftools.elf.elffile import ELFFile

    raw = (s2d._find_extracted_tar_root() / "0700_part_image/dev/nflasha15_unpacked/kmod/dmm.ko").read_bytes()
    elf = ELFFile(io.BytesIO(raw))
    symtab = elf.get_section_by_name(".symtab")
    relocs = {r["r_offset"]: symtab.get_symbol(r["r_info_sym"]).name
              for r in elf.get_section_by_name(".rel.text").iter_relocations()}
    return elf.get_section_by_name(".text").data(), relocs


def _replay(entry: int, args: tuple, extent_id: int | None, service: bool = True) -> dict:
    """Call ``entry`` on a fresh VM; with ``service`` run dmm_ctrl_Main when AllocNewWait blocks."""
    from unicorn import UC_HOOK_CODE
    from unicorn.arm_const import UC_ARM_REG_CPSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP

    (mu, call_fn, _fns, stub_hits, _sends, _reg), ext_rev, dmm_fns = e2783._build_vm()
    by_addr = {v & ~1: k for k, v in dmm_fns.items()}
    rec = {"imports": Counter(), "dmm": Counter(), "logs": 0, "runs": 0, "stops": [], "blocks": []}
    st = {"busy": False, "receives": 0}
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: rec["imports"].update([ext_rev[a & ~3]]) if (a & ~3) in ext_rev else None,
                begin=0x01F80000, end=0x01F81FFF)
    mu.hook_add(UC_HOOK_CODE, lambda _u, a, *_: rec["dmm"].update([by_addr[a]]) if a in by_addr else None,
                begin=e2783.DMM_BASE, end=e2783.DMM_BASE + 0x1FFFFF)
    mu.hook_add(UC_HOOK_CODE, lambda *_: rec.__setitem__("logs", rec["logs"] + 1), begin=e2784.LOG, end=e2784.LOG)
    rcv = dmm_fns["dmm_uipc_RcvMsg"] & ~1

    def on_dmm_receive(u, *_):
        if st["busy"]:
            st["receives"] += 1
            if st["receives"] == 2:   # back at the top of its loop, waiting for the next message
                u.emu_stop()

    def on_wait(u, *_):
        if st["busy"] or (u.reg_read(UC_ARM_REG_LR) & ~1) != WAIT_RECEIVE_RETURN:
            return
        rec["blocks"].append((bytes(u.mem_read(DMM_THREAD_BLOCK, 0x10)), bytes(u.mem_read(AVCAM_THREAD_BLOCK, 0x10))))
        st["busy"], st["receives"] = True, 0
        rec["runs"] += 1
        ctx = u.context_save()
        try:
            u.reg_write(UC_ARM_REG_SP, DMM_THREAD_BLOCK + 0x1F00)
            u.reg_write(UC_ARM_REG_LR, SENTINEL)
            u.reg_write(UC_ARM_REG_CPSR, u.reg_read(UC_ARM_REG_CPSR) & ~(0x20 | (3 << 25) | (0x3F << 10)))   # ARM state
            u.emu_start(dmm_fns["dmm_ctrl_Main"], SENTINEL, count=20_000_000)
            rec["stops"].append(u.reg_read(UC_ARM_REG_PC))
        finally:
            u.context_restore(ctx)
            st["busy"] = False

    if service:
        mu.mem_map(SENTINEL, 0x1000)
        mu.hook_add(UC_HOOK_CODE, on_dmm_receive, begin=rcv, end=rcv)
        mu.hook_add(UC_HOOK_CODE, on_wait, begin=ORIL_RECEIVE, end=ORIL_RECEIVE)
    ctx_obj, out = s2d.SCRATCH + 0x1D000, s2d.SCRATCH + 0x1E000
    mu.mem_write(ctx_obj, b"\0" * 0x40)
    mu.mem_write(out, b"\0" * 0x80)
    stub_hits.clear()
    if entry == CTX_WRAPPER:
        unit, mode = args
        ret = call_fn(CTX_WRAPPER | 1, ctx_obj, unit, mode, out)
    else:
        ret = call_fn(entry | 1, *args[:4], stack4=out)
    raw = bytes(mu.mem_read(out, 0x30))
    status, _z, handle, kind, n = struct.unpack_from("<5H", raw, 0)
    extents = [struct.unpack_from("<2I", raw, 0x10 + 8 * i) for i in range(min(n, 4))]
    chain = e2783._chain(mu, *extents[0], extent_id) if n == 1 and extent_id is not None else []
    return {"ret": ret, "status": status, "handle": handle, "kind": kind, "n": n, "extents": extents, "chain": chain,
            "ctx": bytes(mu.mem_read(ctx_obj, 0x30)), "rcv": rcv, **rec, "stub_hits": list(stub_hits)}


class TestIdtdmmD2bAvcamAllocNewWaitGrants(unittest.TestCase):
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
        cls.callers = handoff._direct_callers(cls.img, s2d.ORIL_BASE, {CTX_WRAPPER, WAIT_WRAPPER})
        cls.runs = {unit: _replay(CTX_WRAPPER, (unit, 1), chain[0][0]) for unit, (_s, _g, chain) in UNITS.items()}
        cls.runs[0x26F] = _replay(WAIT_WRAPPER, (0x26F, 0, 1, 0xFFFFFFFF), DIRECT[0x26F][2][0][0])
        cls.controls = {unit: _replay(CTX_WRAPPER, (unit, 1), extent_id) for unit, (_g, extent_id) in CONTROLS.items()}
        cls.queued = _replay(CTX_WRAPPER, (0x195, 1), None)
        cls.unserviced = _replay(WAIT_WRAPPER, (0x26F, 0, 1, 0xFFFFFFFF), None, service=False)

    def test_forwarding_instructions(self):
        for fn, (size, keys) in FORWARDING.items():
            by_addr = {i.address: (i.mnemonic, i.op_str) for i in e2780._insns(self.img, fn, size)}
            for addr, mnemonic, op_str in keys:
                self.assertEqual(by_addr[addr], (mnemonic, op_str), hex(addr))
        # r2 (the mode) reaches 0x63d3681a unchanged. The only r2 write in 0x638e7830 before its
        # call is in the "context full" block (0x638e783e..0x638e7852), which logs and leaves.
        insns = e2780._insns(self.img, CTX_WRAPPER, 0x58)
        by_addr = {i.address: (i.mnemonic, i.op_str) for i in insns}
        self.assertEqual(by_addr[0x638E783C], ("bne", "#0x638e7854"))
        self.assertEqual(by_addr[0x638E7852], ("b", "#0x638e787e"))
        self.assertEqual(e2785._unexpected_writers(insns, CTX_WRAPPER, 0x638E783E, ("r2",), set()), [])
        self.assertEqual(e2785._unexpected_writers(insns, 0x638E7854, 0x638E785E, ("r2",), set()), [])
        self.assertEqual(e2785._unexpected_writers(insns, 0x638E783E, 0x638E7854, ("r2",), set()), [0x638E7840])
        # The queue id loaded at 0x63940e04 is dmm.ko's queue 0x0061003c.
        ldr = {i.address: i for i in e2780._insns(self.img, ALLOCNEWWAIT, 0x29C)}[0x63940E04]
        lit = ((ldr.address + 4) & ~3) + int(ldr.op_str.split("#")[1].rstrip("]"), 16)
        self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], 0x0061003C)
        for addr, target in TAIL_CALLS.items():
            tail = {i.address: i for i in e2780._insns(self.img, addr - 0xA, 0xE)}[addr]
            self.assertEqual((tail.mnemonic, tail.op_str), ("b.w", target), hex(addr))

    def test_dmm_ctrl_main_receives_then_dispatches(self):
        text, relocs = _dmm_ko()
        self.assertEqual(relocs[0x702C], "dmm_uipc_RcvMsg")
        from capstone import CS_ARCH_ARM, CS_MODE_ARM, Cs

        found = {i.address: (i.mnemonic, i.op_str) for i in Cs(CS_ARCH_ARM, CS_MODE_ARM).disasm(text[0x6FFC:0x7070], 0x6FFC)}
        self.assertEqual(found[0x7030], ("cmp", "r0, #0"))
        self.assertEqual(found[0x7034], ("bne", "#0x700c"))   # no message: receive again
        self.assertEqual(found[0x706C], ("bl", "#0x6b20"))    # dispatch

    def test_site_blocks_fix_unit_and_mode(self):
        rows = [(unit, CTX_WRAPPER, ("r1", "r2"), site) for unit, (sites, *_r) in UNITS.items() for site in sites]
        rows += [(0x26F, WAIT_WRAPPER, ("r0", "r1", "r2", "r3"), site) for site in DIRECT[0x26F][0]]
        for unit, target, watched, (fn, size, (lo, site), keys) in rows:
            key = (hex(unit), hex(site))
            self.assertIn(site, self.callers[target], key)
            insns = e2780._insns(self.img, fn, size)
            by_addr = {i.address: i for i in insns}
            self.assertEqual((by_addr[site].mnemonic, by_addr[site].op_str), ("bl", f"#{target:#x}"), key)
            for addr, mnemonic, op_str in keys:
                insn = by_addr[addr]
                if op_str is None:   # ldr r1, [pc, #imm] loading the unit
                    self.assertEqual(insn.mnemonic, "ldr", key)
                    self.assertTrue(insn.op_str.startswith("r1, [pc, #"), key)
                    lit = ((addr + 4) & ~3) + int(insn.op_str.split("#")[1].rstrip("]"), 16)
                    self.assertEqual(struct.unpack_from("<I", self.img, lit - s2d.ORIL_BASE)[0], unit, key)
                else:
                    self.assertEqual((insn.mnemonic, insn.op_str), (mnemonic, op_str), key)
            self.assertEqual(e2780._entries(insns, lo, site), set(), key)
            self.assertEqual(e2785._unexpected_writers(insns, lo, site, watched, {a for a, *_x in keys}), [], key)

    def test_contract_is_needed(self):
        run = self.unserviced
        self.assertEqual(run["ret"], 0xFFFFFFFD)   # -3: the reply receive fails
        self.assertEqual((run["runs"], run["n"]), (0, 0))
        self.assertIn("schedule", run["imports"])
        self.assertNotIn("dmm_ctrl_AllocUnitNewHdlr", run["dmm"])

    def _assert_serviced(self, run, key):
        self.assertEqual(run["runs"], 1, key)
        self.assertEqual(run["stops"], [run["rcv"]], key)
        dmm_block, avcam_block = run["blocks"][0]
        self.assertEqual(dmm_block[0xC:0x10], avcam_block[0xC:0x10], key)   # same thread_info.task
        self.assertEqual(run["dmm"]["dmm_ctrl_Main"], 1, key)
        self.assertEqual(run["dmm"]["dmm_uipc_RcvMsg"], 2, key)
        self.assertEqual(run["dmm"]["dmm_ctrl_AllocUnitNewHdlr"], 1, key)
        self.assertEqual(run["stub_hits"], [], key)
        self.assertEqual(run["imports"]["_raw_spin_lock"], run["imports"]["_raw_spin_unlock"], key)

    def test_granted_units(self):
        for unit, (_sites, extent, chain) in {**UNITS, **DIRECT}.items():
            run, key = self.runs[unit], hex(unit)
            self._assert_serviced(run, key)
            self.assertEqual((run["ret"], run["status"], run["handle"], run["kind"], run["n"]), (0, 0x8001, 0x0403, 0x55, 1), key)
            self.assertEqual(run["extents"], [extent], key)
            self.assertEqual(run["chain"], chain, key)
            self.assertEqual(run["dmm"]["dmm_uipc_SndMsg"], 1, key)
            self.assertNotIn("dmm_ctrl_CmdEnqueue", run["dmm"], key)
            self.assertEqual(run["logs"], 0, key)
            self.assertLessEqual(set(run["imports"]), DECLARED_IMPORTS, key)
            if unit in UNITS:   # 0x638e7830 records the handle and mode 2 in its context
                self.assertEqual(struct.unpack_from("<2HI", run["ctx"], 0), (0x0403, 2, 0), key)
                self.assertEqual(struct.unpack_from("<I", run["ctx"], 0x28)[0], 1, key)

    def test_controls(self):
        for unit, (extent, extent_id) in CONTROLS.items():
            run, key = self.controls[unit], hex(unit)
            self._assert_serviced(run, key)
            self.assertEqual((run["ret"], run["n"], run["extents"]), (0, 1, [extent]), key)
            self.assertEqual(run["chain"][0][0], extent_id, key)

    def test_rule_0_unit_is_queued_not_answered(self):
        run = self.queued
        self._assert_serviced(run, "0x195")
        self.assertEqual(run["dmm"]["dmm_ctrl_CmdEnqueue"], 1)
        self.assertEqual((run["ret"], run["n"]), (0xFFFFFFFD, 0))
        self.assertEqual(set(run["imports"]), DECLARED_IMPORTS | {"hwtimer_mod_timer"})


if __name__ == "__main__":
    unittest.main()
