"""Constructed-fixture tests for the CP register-site scanner (ARM and Thumb-2 blobs)."""
from __future__ import annotations

import json
from pathlib import Path
import struct
import unittest

from tools.research import cpmap_ghidra as gh
from tools.research import cpmap_scan as scan

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "artifacts" / "tests" / "cpmap"
BASE = 0x108000
REAL_IMAGE = ROOT / "artifacts" / "a6700-boot" / "cp-fw" / "cpapp-b.bin"


def t16(*hw: int) -> bytes:
    return b"".join(struct.pack("<H", h) for h in hw)


def a32(*w: int) -> bytes:
    return b"".join(struct.pack("<I", x) for x in w)


def put(blob: bytearray, va: int, raw: bytes) -> None:
    blob[va - BASE:va - BASE + len(raw)] = raw


def addrs(va: int, sizes: list[int]) -> list[int]:
    out, a = [], va
    for s in sizes:
        out.append(a)
        a += s
    return out


def fn(va: int, mode: str, sizes: list[int]) -> dict:
    return {"va": va, "mode": mode, "ins": addrs(va, sizes), "n": len(sizes)}


# Thumb-2 encodings used below
T_MOVW_R0_0 = t16(0xF240, 0x0000)            # movw r0,#0
T_MOVT_R0_F42A = t16(0xF2CF, 0x402A)         # movt r0,#0xf42a
T_STR_R1_R0_38 = t16(0x6381)                 # str r1,[r0,#0x38]
T_LDR_R2_R0_20 = t16(0x6A02)                 # ldr r2,[r0,#0x20]
T_BX_LR = t16(0x4770)
# ARM encodings
A_MOVW_R0_0 = a32(0xE3000000)
A_MOVT_R0_F42A = a32(0xE34F042A)
A_STR_R1_R0_38 = a32(0xE5801038)
A_LDR_R2_R0_20 = a32(0xE5902020)
A_BX_LR = a32(0xE12FFF1E)


class ScanFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        FIX.mkdir(parents=True, exist_ok=True)
        blob = bytearray(0x1000)
        # Thumb: movw/movt page build, store and load
        put(blob, 0x108000, T_MOVW_R0_0 + T_MOVT_R0_F42A + T_STR_R1_R0_38 + T_LDR_R2_R0_20 + T_BX_LR)
        # Thumb: literal pool; the pool word (not an instruction) sits at 0x108108
        put(blob, 0x108100, t16(0x4801) + t16(0x6041) + T_BX_LR + t16(0x46C0) + a32(0xF4800000))
        # ARM: same page build
        put(blob, 0x108200, A_MOVW_R0_0 + A_MOVT_R0_F42A + A_STR_R1_R0_38 + A_LDR_R2_R0_20 + A_BX_LR)
        # ARM: literal pool at 0x108208 (pc+8), then bx lr after it
        put(blob, 0x108300, a32(0xE59F0000, 0xE5801008, 0xF4A00000) + A_BX_LR)
        # ARM: pointer table word at 0x108400, loaded through movw/movt of its address
        put(blob, 0x108400, a32(0xF3000000))
        put(blob, 0x108410, a32(0xE3080400, 0xE3400010, 0xE5901000, 0xE5812004) + A_BX_LR)  # movw r0,#0x8400; movt r0,#0x10
        # ARM: base + offset (add r1,r0,#0x100) then store
        put(blob, 0x108500, A_MOVW_R0_0 + A_MOVT_R0_F42A + a32(0xE2801C01, 0xE5812008) + A_BX_LR)
        # Thumb data masquerading as code: a store into a device page that Ghidra did NOT list
        put(blob, 0x108600, T_MOVW_R0_0 + T_MOVT_R0_F42A + T_STR_R1_R0_38 + T_BX_LR)
        # ARM: join conflict - the branch path leaves r0 unknown, the fall-through path builds it
        put(blob, 0x108700, a32(0xE3520000, 0x0A000001) + A_MOVW_R0_0 + A_MOVT_R0_F42A + A_STR_R1_R0_38 + A_BX_LR)
        # ARM: loop head - r0 is redefined in the body; the first iteration uses the entry value
        put(blob, 0x108800, A_MOVW_R0_0 + A_MOVT_R0_F42A + a32(0xE5802038, 0xE2800C01, 0xE2533001, 0x1AFFFFFB, 0xE580203C)
            + A_BX_LR)
        cls.blob = bytes(blob)
        (FIX / "fixture.bin").write_bytes(cls.blob)

    def _scan(self, funcs):
        return scan.scan_functions(self.blob, funcs, BASE)

    def test_thumb_movw_movt_page_build_store_and_load(self):
        res = self._scan([fn(0x108000, "thumb", [4, 4, 2, 2, 2])])
        got = {(s.address, s.kind, s.width, s.origin) for s in res.sites}
        self.assertEqual(got, {(0xF42A0038, "W", 4, "movw/movt"), (0xF42A0020, "R", 4, "movw/movt")})
        self.assertEqual(res.stats.functions_thumb, 1)
        self.assertEqual({s.page for s in res.sites}, {0xF42A0000})
        self.assertEqual(sorted(s.offset for s in res.sites), [0x20, 0x38])

    def test_thumb_literal_pool_load_and_pool_not_decoded(self):
        res = self._scan([fn(0x108100, "thumb", [2, 2, 2])])
        self.assertEqual([(s.address, s.kind, s.origin) for s in res.sites], [(0xF4800004, "W", "literal")])

    def test_arm_mode_movw_movt_store_load(self):
        res = self._scan([fn(0x108200, "arm", [4] * 5)])
        got = {(s.address, s.kind, s.origin) for s in res.sites}
        self.assertEqual(got, {(0xF42A0038, "W", "movw/movt"), (0xF42A0020, "R", "movw/movt")})
        self.assertEqual(res.stats.functions_arm, 1)

    def test_arm_literal_pool_uses_pc_plus_8(self):
        res = self._scan([{"va": 0x108300, "mode": "arm", "ins": [0x108300, 0x108304, 0x10830C], "n": 3}])
        self.assertEqual([(s.address, s.origin) for s in res.sites], [(0xF4A00008, "literal")])

    def test_via_pointer_table_origin(self):
        res = self._scan([fn(0x108410, "arm", [4] * 5)])
        self.assertEqual([(s.address, s.origin) for s in res.sites], [(0xF3000004, "via-pointer-table")])

    def test_base_plus_offset_with_add_immediate(self):
        res = self._scan([fn(0x108500, "arm", [4] * 5)])
        self.assertEqual([(s.address, s.kind) for s in res.sites], [(0xF42A0108, "W")])

    def test_mode_switch_two_functions_in_one_scan(self):
        res = self._scan([fn(0x108000, "thumb", [4, 4, 2, 2, 2]), fn(0x108200, "arm", [4] * 5)])
        self.assertEqual(res.stats.functions_arm, 1)
        self.assertEqual(res.stats.functions_thumb, 1)
        self.assertEqual({s.function_va for s in res.sites}, {0x108000, 0x108200})

    def test_wrong_mode_does_not_invent_sites(self):
        res = self._scan([fn(0x108200, "thumb", [4] * 5)])
        self.assertNotIn((0xF42A0038, "W"), {(s.address, s.kind) for s in res.sites})

    def test_only_ghidra_listed_instructions_are_walked(self):
        # Ghidra did not list the movt: no device base is ever built
        res = self._scan([{"va": 0x108600, "mode": "thumb", "ins": [0x108600, 0x108608, 0x10860A], "n": 3}])
        self.assertEqual(res.sites, [])

    def test_ambiguous_mode_function_is_skipped_and_counted(self):
        res = self._scan([{"va": 0x108000, "mode": "ambiguous", "ins": [0x108000], "n": 1}])
        self.assertEqual(res.stats.functions_ambiguous_skipped, 1)
        self.assertEqual(res.sites, [])

    def test_read_modify_write_marks_pair(self):
        # ldr r2,[r0,#0x20]; str r1,[r0,#0x20]  (thumb)
        blob = bytearray(self.blob)
        put(blob, 0x108700, T_MOVW_R0_0 + T_MOVT_R0_F42A + t16(0x6A02) + t16(0x6202) + T_BX_LR)
        res = scan.scan_functions(bytes(blob), [fn(0x108700, "thumb", [4, 4, 2, 2, 2])], BASE)
        self.assertEqual(sorted((s.address, s.kind) for s in res.sites), [(0xF42A0020, "RMW")] * 2)

    def test_poll_loop_detected(self):
        # movw/movt; loop: ldr r2,[r0,#0x20]; cmp r2,#0; beq loop; bx lr  (thumb)
        blob = bytearray(self.blob)
        raw = T_MOVW_R0_0 + T_MOVT_R0_F42A + t16(0x6A02) + t16(0x2A00) + t16(0xD0FC) + T_BX_LR
        put(blob, 0x108800, raw)
        res = scan.scan_functions(bytes(blob), [fn(0x108800, "thumb", [4, 4, 2, 2, 2, 2])], BASE)
        self.assertEqual(len(res.polls), 1)
        p = res.polls[0]
        self.assertEqual((p.address, p.site_va, p.test), (0xF42A0020, 0x108808, "cmp"))

    def test_join_drops_value_redefined_between_branch_and_target(self):
        # movw r0,#0; movt r0,#0xf42a; cbz r1,L; movw r0,#0 (only on the fall-through path); L: str r1,[r0,#0x38]
        blob = bytearray(self.blob)
        put(blob, 0x108900, T_MOVW_R0_0 + T_MOVT_R0_F42A + t16(0xB109) + T_MOVW_R0_0 + T_STR_R1_R0_38 + T_BX_LR)
        res = scan.scan_functions(bytes(blob), [fn(0x108900, "thumb", [4, 4, 2, 4, 2, 2])], BASE)
        self.assertEqual(res.sites, [])
        # same shape without the redefinition keeps the base across the merge point
        put(blob, 0x108A00, T_MOVW_R0_0 + T_MOVT_R0_F42A + t16(0xB109) + t16(0x46C0, 0x46C0) + T_STR_R1_R0_38 + T_BX_LR)
        res = scan.scan_functions(bytes(blob), [fn(0x108A00, "thumb", [4, 4, 2, 2, 2, 2, 2])], BASE)
        self.assertEqual([(s.address, s.kind) for s in res.sites], [(0xF42A0038, "W")])

    def test_determinism(self):
        funcs = [fn(0x108000, "thumb", [4, 4, 2, 2, 2]), fn(0x108200, "arm", [4] * 5), fn(0x108500, "arm", [4] * 5)]
        a = self._scan(funcs)
        b = self._scan(list(reversed(funcs)))
        self.assertEqual(a.sites, b.sites)
        self.assertEqual(a.polls, b.polls)

    def test_identity_is_pinned(self):
        with self.assertRaises(scan.ScanError):
            scan.check_identity(b"\0" * 16)


class ModeDecision(unittest.TestCase):
    def test_thumb_vs_arm_by_mnemonics(self):
        blob = bytearray(0x100)
        put(blob, 0x108000, T_MOVW_R0_0 + T_MOVT_R0_F42A + T_STR_R1_R0_38)
        mode, a, t = gh.decide_mode(bytes(blob), BASE, [0x108000, 0x108004, 0x108008], ["movw", "movt", "str"])
        self.assertEqual(mode, "thumb")
        put(blob, 0x108040, A_MOVW_R0_0 + A_MOVT_R0_F42A + A_STR_R1_R0_38)
        mode, a, t = gh.decide_mode(bytes(blob), BASE, [0x108040, 0x108044, 0x108048], ["movw", "movt", "str"])
        self.assertEqual(mode, "arm")


class Tables(unittest.TestCase):
    def test_intno_and_task_tables_synthetic(self):
        data = bytearray(scan.IMAGE_BYTES)
        b = scan.IMAGE_BASE
        for k, (intid, handler) in enumerate([(0x120, 0x6299B3), (0x124, 0x62D977)]):
            struct.pack_into("<7I", data, scan.INTNO_BASE + k * scan.INTNO_STRIDE - b, 0xFFFFFFE1, 2, 0, intid, 0, handler, 2)
            struct.pack_into("<I", data, scan.INTNO_NAME_TABLE + intid * 4 - b, 0xFCF65F)
        # all remaining slots are null terminators except the last must be (0,0)
        tbl = scan.read_intno_table(bytes(data))
        self.assertEqual(tbl[0].handler, 0x6299B2)
        self.assertEqual(tbl[0].mode, "thumb")
        self.assertEqual(tbl[1].intid, 0x124)
        rec = scan.TASK_ID0_RECORD + 0xE5 * scan.TASK_STRIDE
        self.assertEqual(rec, 0x00E9049C)  # E9465: record of task 0xE5, not the table base
        struct.pack_into("<10I", data, rec - b, 0x5814F5, 0x9B, 0x2000, 0x2CDF000, 0, 0, 1, 0xF, 0, 0)
        tasks = scan.read_task_table(bytes(data))
        self.assertEqual(len(tasks), 280)
        t = tasks[0xE5 - 1]
        self.assertEqual((t.task_id, t.entry, t.mode, t.prio, t.stack_size, t.stack_addr),
                         (0xE5, 0x5814F4, "thumb", 0x9B, 0x2000, 0x2CDF000))

    @unittest.skipUnless(REAL_IMAGE.exists(), "cpapp-b.bin not available")
    def test_real_image_tables(self):
        data = REAL_IMAGE.read_bytes()
        scan.check_identity(data)
        intids = scan.read_intno_table(data)
        self.assertEqual(len(intids), 194)
        by = {i.intid: i for i in intids}
        self.assertEqual(by[0x8E].handler, 0x00B5B522)
        self.assertEqual(by[0x7B].handler, 0x00BD725C)
        tasks = scan.read_task_table(data)
        self.assertEqual(tasks[0xE5 - 1].entry, 0x005814F4)
        self.assertEqual(tasks[-1].task_id, 280)


class PathJoin(unittest.TestCase):
    """Round 3: a conflicting definition at a branch target no longer hides the fall-through value."""

    @classmethod
    def setUpClass(cls):
        ScanFixtures.setUpClass.__func__(cls)

    def _scan(self, funcs):
        return scan.scan_functions(self.blob, funcs, BASE)

    def test_join_conflict_keeps_the_fall_through_value_as_path_join(self):
        res = self._scan([fn(0x108700, "arm", [4] * 6)])
        self.assertEqual([(s.address, s.kind, s.origin) for s in res.sites], [(0xF42A0038, "W", "path-join")])

    def test_loop_head_uses_the_first_iteration_value_only(self):
        res = self._scan([fn(0x108800, "arm", [4] * 8)])
        self.assertEqual([(s.address, s.origin) for s in res.sites], [(0xF42A0038, "path-join")])
        self.assertNotIn(0xF42A013C, {s.address for s in res.sites})  # behind the loop: not valid
        self.assertNotIn(0xF42A0138, {s.address for s in res.sites})

    def test_join_after_a_terminator_still_drops_the_value(self):
        # r0 is built, an unconditional branch ends the block, the next block is a branch target of an
        # earlier instruction and redefines nothing: the value is not carried through the dead fall-through
        res = self._scan([fn(0x108600, "thumb", [4, 4, 2, 2])])
        self.assertEqual({s.origin for s in res.sites}, {"movw/movt"})


class ParallelAndCacheTest(unittest.TestCase):
    """The process pool and the result cache must reproduce the single-process engine exactly."""

    def _image(self):
        blob = bytearray(0x200000)
        funcs = []
        for k in range(24):
            va = scan.IMAGE_BASE + 0x1000 + k * 0x40
            put(blob, va, a32(0xE3A00000 + k, 0xE12FFF1E))
            funcs.append({"va": va, "mode": "arm", "ins": [va, va + 4], "n": 2, "source": "ghidra"})
        return bytes(blob), funcs

    def test_pool_equals_serial(self):
        import dataclasses
        data, funcs = self._image()
        old = scan.PARALLEL_MIN_FUNCTIONS
        scan.PARALLEL_MIN_FUNCTIONS = 4
        try:
            serial = scan._scan_serial(data, funcs)
            pooled = scan.scan_functions(data, funcs, workers=2)
        finally:
            scan.PARALLEL_MIN_FUNCTIONS = old
        self.assertEqual(dataclasses.asdict(serial), dataclasses.asdict(pooled))

    def test_cache_key_changes_with_inputs(self):
        data, funcs = self._image()
        key = scan._cache_key(data, funcs, scan.IMAGE_BASE)
        self.assertEqual(key, scan._cache_key(data, funcs, scan.IMAGE_BASE))
        self.assertNotEqual(key, scan._cache_key(data + b"\x01", funcs, scan.IMAGE_BASE))
        self.assertNotEqual(key, scan._cache_key(data, funcs[:-1], scan.IMAGE_BASE))


if __name__ == "__main__":
    unittest.main()
