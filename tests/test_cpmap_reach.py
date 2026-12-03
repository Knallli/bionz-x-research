"""Constructed-fixture tests for the CP static call-graph reach tool (Thumb-2 blobs)."""
from __future__ import annotations

from pathlib import Path
import sqlite3
import struct
import unittest

from tools.research import cpmap_query as q
from tools.research import cpmap_reach as reach

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "artifacts" / "tests" / "cpmap" / "reach"
BASE = 0x108000
PUSH, POP, BXLR, BLX_R3, BLX_R4 = 0xB500, 0xBD00, 0x4770, 0x4798, 0x47A0


def t16(*hw: int) -> bytes:
    return b"".join(struct.pack("<H", h) for h in hw)


def bl(src: int, dst: int) -> bytes:
    off = dst - (src + 4)
    assert 0 <= off < 0x400000
    return t16(0xF000 | ((off >> 12) & 0x3FF), 0xF800 | ((off >> 1) & 0x7FF))


def ldr_lit(src: int, lit: int, rt: int) -> bytes:
    pc = (src + 4) & ~3
    return t16(0x4800 | (rt << 8) | ((lit - pc) // 4))


F = {n: BASE + 0x40 * i for i, n in enumerate("ABCDEFGH")}
GAP = BASE + 0x400


def build_blob():
    blob = bytearray(0x600)

    def put(va, raw):
        blob[va - BASE:va - BASE + len(raw)] = raw

    put(F["A"], t16(PUSH) + bl(F["A"] + 2, F["B"]) + bl(F["A"] + 6, F["D"]) + t16(POP))
    put(F["B"], t16(PUSH) + bl(F["B"] + 2, F["C"]) + t16(POP))
    put(F["C"], t16(BXLR))
    lit_d = F["D"] + 0x10
    put(F["D"], t16(PUSH) + ldr_lit(F["D"] + 2, lit_d, 3) + t16(BLX_R3, POP))
    put(lit_d, struct.pack("<I", F["E"] | 1))
    put(F["E"], t16(BXLR))
    put(F["F"], t16(PUSH, BLX_R4, POP))
    put(F["G"], t16(PUSH) + bl(F["G"] + 2, GAP) + t16(POP))
    lit_h = F["H"] + 0x10
    put(F["H"], t16(PUSH) + ldr_lit(F["H"] + 2, lit_h, 3) + t16(0xF853, 0x3022, BLX_R3, POP))
    put(lit_h, struct.pack("<I", lit_h + 4))
    put(lit_h + 4, struct.pack("<III", F["E"] | 1, F["C"] | 1, 0))
    return bytes(blob)


SIZES = {"A": [2, 4, 4, 2], "B": [2, 4, 2], "C": [2], "D": [2, 2, 2, 2], "E": [2], "F": [2, 2, 2], "G": [2, 4, 2],
         "H": [2, 2, 4, 2, 2]}


def funcs():
    out = []
    for n, va in F.items():
        ins, a = [], va
        for s in SIZES[n]:
            ins.append(a)
            a += s
        out.append({"va": va, "mode": "thumb", "ins": ins, "n": len(ins)})
    return out


def graph(act_tsk=0):
    data = build_blob()
    fl = funcs()
    ends, decoded = reach.compute_ends(data, BASE, fl)
    fmap = reach.FunctionMap(fl, ends)
    ent = ({va for va in fmap.starts}, set())
    edges, indirect, acts, per_fn = reach.extract(data, BASE, fmap, decoded, ent, act_tsk or reach.ACT_TSK)
    return reach.Graph(fmap, edges, indirect, acts, per_fn, set()), indirect


class ReachTests(unittest.TestCase):
    def test_direct_and_const_edges(self):
        g, _ = graph()
        depth, parent = reach.bfs(g.strict, F["A"])
        self.assertEqual(depth, {F["A"]: 0, F["B"]: 1, F["D"]: 1, F["C"]: 2, F["E"]: 2})
        self.assertEqual(reach.path_to(parent, F["A"], F["C"]), [F["A"], F["B"], F["C"]])
        self.assertEqual(g.closure_unresolved(depth), 0)

    def test_table_dispatch_over_approximates_in_image_words(self):
        g, ind = graph()
        depth, _ = reach.bfs(g.strict, F["H"])
        self.assertIn(F["E"], depth)
        self.assertIn(F["C"], depth)
        kinds = {(fn, k, r) for fn, _s, k, r, _t in ind if fn == F["H"]}
        self.assertEqual(kinds, {(F["H"], "blx-reg", 1)})

    def test_unresolved_indirect_and_unknown_target_are_counted(self):
        g, _ = graph()
        self.assertEqual(g.per_fn[F["F"]]["unresolved"], 1)
        self.assertEqual(g.per_fn[F["G"]]["unknown_target"], 1)
        d, _ = reach.bfs(g.strict, F["F"])
        self.assertEqual(g.closure_unresolved(d), 1)

    def test_not_reached_is_never_unreachable_with_unresolved_calls(self):
        g, _ = graph()
        accessors = {0x1000: {F["C"]}, 0x2000: {F["G"]}}
        roots = [{"name": "boot1", "kind": "boot", "entry": F["F"], "fn": F["F"]},
                 {"name": "boot2", "kind": "boot", "entry": F["A"], "fn": F["A"]},
                 {"name": "phase", "kind": "boot", "entry": F["G"], "fn": F["G"]}]
        _rows, _fn, stats, best = reach.analyse(g, roots, accessors)
        loose = reach.early_depths(g, roots, accessors)
        summ = reach.summarize(best, loose, stats, g, {})
        p1 = summ["0x00001000"]
        self.assertEqual(p1["early_boot"], "yes")
        self.assertEqual(p1["roots"], ["boot2@2"])
        self.assertEqual(p1["min_depth"], 2)
        self.assertEqual(summ["0x00002000"]["boot_depth"], {"phase": 0})
        # the boot1 (F) closure has an unresolved indirect call: a page it misses is 'unknown', never 'no'
        _r, _f, stats2, best2 = reach.analyse(g, roots[:1], {0x3000: {F["C"]}})
        s2 = reach.summarize(best2, {0x3000: {}}, stats2, g, {})
        self.assertEqual(s2["0x00003000"]["early_boot"], "unknown")
        self.assertEqual(s2["0x00003000"]["reach"], "not reached statically")

    def test_act_tsk_site_with_constant_id(self):
        data = bytearray(build_blob())
        fl = funcs()
        tgt = F["C"]
        raw = t16(PUSH, 0x2005) + bl(F["B"] + 4, tgt) + t16(POP)
        data[F["B"] - BASE:F["B"] - BASE + len(raw)] = raw
        for f in fl:
            if f["va"] == F["B"]:
                f["ins"] = [F["B"], F["B"] + 2, F["B"] + 4, F["B"] + 8]
        ends, decoded = reach.compute_ends(bytes(data), BASE, fl)
        fmap = reach.FunctionMap(fl, ends)
        _e, _i, acts, _p = reach.extract(bytes(data), BASE, fmap, decoded, ({va for va in fmap.starts}, set()), tgt)
        self.assertEqual([(a[0], a[2]) for a in acts], [(F["B"], 5)])

    def test_query_reach_lines(self):
        FIX.mkdir(parents=True, exist_ok=True)
        db = FIX / "reach.sqlite"
        if db.exists():
            db.unlink()
        c = sqlite3.connect(db)
        c.executescript(reach.SCHEMA_SQL)
        c.execute("INSERT INTO nodes VALUES (?,?,?,?,?,?,?)", (0x1000, "thumb", "ghidra", 2, 1, 0, 3))
        c.execute("INSERT INTO fn_reach VALUES (?,?,?)", (0x1000, "boot1", 3))
        c.commit()
        c.close()

        class Stub:
            reach = {"0xf0000000": {"roots": ["boot1@3"], "min_depth": 3, "early_boot": "yes",
                                    "unresolved_indirect": 7, "reach": "reached"},
                     "0xf0001000": {"roots": [], "min_depth": None, "early_boot": "unknown",
                                    "unresolved_indirect": 7, "reach": "not reached statically"}}
            reach_db = sqlite3.connect(f"file:{db}?mode=ro", uri=True)

        a = q.reach_page_line(Stub, 0xF0000000)[0]
        self.assertIn("boot1@3", a)
        self.assertIn("early boot yes", a)
        b = q.reach_page_line(Stub, 0xF0001000)[0]
        self.assertIn("not reached statically", b)
        self.assertEqual(q.reach_page_line(Stub, 0xF0002000), [])
        self.assertIn("boot1@3", q.reach_fn_line(Stub, 0x1000)[0])
        self.assertIn("not reached statically", q.reach_fn_line(Stub, 0x2000)[0])
        Stub.reach_db.close()


if __name__ == "__main__":
    unittest.main()


class P0OverrideTests(unittest.TestCase):
    def test_overrides_need_evidence(self):
        import json
        import shutil
        import tempfile
        from pathlib import Path
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        (d / reach.OVERRIDES_NAME).write_text(json.dumps({"items": [{"key": "intid:0x0fb", "reason": "x"}]}))
        with self.assertRaises(ValueError):
            reach.load_p0_overrides(d)
        (d / reach.OVERRIDES_NAME).write_text(json.dumps({"items": [{"key": "intid:0x0fb", "reason": "x", "evidence": ["E9550"]}]}))
        self.assertEqual(reach.load_p0_overrides(d)["intid:0x0fb"]["sim_priority"], "P0")
