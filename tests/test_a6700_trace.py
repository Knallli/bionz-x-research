"""a6700_trace: table parsing, queries and the backward slicer on a constructed fixture (hermetic).

The fixture is written under artifacts/tests/a6700_trace/ in the window_trace format. When the native
reader is built (tools/native/a6700-trace/target/release), every query is also run through it and must
give the same objects as the pure-Python engine.
"""
from __future__ import annotations

import argparse
import shutil
import struct
import unittest
from pathlib import Path

from tools.research import a6700_trace as tr

FIX = Path(__file__).resolve().parents[1] / "artifacts" / "tests" / "a6700_trace"
UMAX = 2 ** 64 - 1


def table(path: Path, kind: str, rec: int, rows: list, count=None, version: int = 1) -> None:
    hdr = b"A6700TR1" + kind.encode().ljust(8, b"\0") + struct.pack("<IIQ", version, rec, len(rows) if count is None
                                                                      else count)
    body = b"".join(rows)
    assert all(len(r) == rec for r in rows)
    path.write_bytes(hdr + body)


def insn(pc, ic, op, regs, mems=(), thumb=True):
    regs = list(regs) + [0] * (16 - len(regs))
    head = struct.pack("<QQIBBH16III", pc, ic, op, 2, len(mems), 2 | int(thumb), *regs, 0x30, 0)
    body = b"".join(struct.pack("<QQII", a, v, f, 0) for a, v, f in mems)
    return head + body + b"\0" * (192 - len(body))


def build_fixture(d: Path) -> None:
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    (d / "meta.json").write_text('{"complete": true, "total_icount": 1000, "lastw": {"lo": 0, "hi": 268435456},'
                                 ' "watch": [{"id": 0, "spec": "cp:1000+8:rw"}], "devices": ["RAM", "unimp-x"]}')
    table(d / "cov.bin", "cov", 40, [struct.pack("<QIIQQQ", 0x100, 0x20, 8, 3, 10, 50),
                                     struct.pack("<QIIQQQ", 0x200, 0x10, 4, 1, 60, 60),
                                     # F-191: block 0x300 never entered at 0x308, which is also a block start
                                     struct.pack("<QIIQQQ", 0x300, 0x10, 4, 0, 0, 0),
                                     struct.pack("<QIIQQQ", 0x308, 0x8, 2, 7, 70, 90)])
    table(d / "edges.bin", "edges", 40, [struct.pack("<QQIIQQ", 0x110, 0x200, 1, 2, 1, 55),
                                         struct.pack("<QQIIQQ", 0x150, 0x300, 2, 2, 4, 70)])
    table(d / "lastw.bin", "lastw", 56, [struct.pack("<QQQQQQIBBH", 0x1000, 0x106, 0x1239, 40, 0x104, 20, 2, 4, 0, 0),
                                         struct.pack("<QQQQQQIBBH", 0x1004, 0x108, 7, 41, 0x108, 41, 1, 4, 0, 0)])
    table(d / "rbw.bin", "rbw", 32, [struct.pack("<QQQII", 0x2000, 0x120, 30, 9, 4 << 8),
                                     struct.pack("<QQQII", 0x2004, 0x122, 31, 2, 1 | 4 << 8),
                                     struct.pack("<QQQII", 0x2008, 0x124, 32, 9, 4 << 8)])
    table(d / "mmio.bin", "mmio", 88, [struct.pack("<QQQQQQQQQQII", 0xF0000000, 0xF0000000, 3, 1, 0x102, 0x102, 5,
                                                   1, 10, 20, 1, 0)])
    table(d / "irq.bin", "irq", 40, [struct.pack("<IIQQQQ", 4, 403, 5, 0x130, 0, 1 << 19),
                                     struct.pack("<IIQQQQ", 4, 413, 5, 0x130, 0, 1 << 29),
                                     struct.pack("<IIQQQQ", 1, 0xFFFFFFFF, 50, 0x140, 0x18, 0),
                                     struct.pack("<IIQQQQ", 2, 413, 51, 0x18, 0, 413),
                                     struct.pack("<IIQQQQ", 3, 413, 52, 0x1C, 0, 413)], count=UMAX)
    table(d / "watch.bin", "watch", 40, [struct.pack("<IIQQQQ", 0, 1 | 4 << 8, 0x1000, 0x106, 0x1239, 40),
                                         struct.pack("<IIQQQQ", 0, 4 << 8, 0x1000, 0x108, 0x1239, 42)])
    # Program: movw r1,#0x1234 ; ldr r2,[r0] (device) ; adds r3,r1,r2 ; str r3,[r4] ; ldr r5,[r4] ; ldr r6,[r4,#8]
    io = 1 << 16
    st = 1 | 4 << 8
    ld = 4 << 8
    table(d / "insn.bin", "insn", 288, [
        insn(0x100, 10, 1, [0xF0000000, 0, 0, 0, 0x1000]),
        insn(0x102, 10, 2, [0xF0000000, 0x1234, 0, 0, 0x1000], [(0xF0000000, 5, ld | io)]),
        insn(0x104, 10, 3, [0xF0000000, 0x1234, 5, 0, 0x1000]),
        insn(0x106, 10, 4, [0xF0000000, 0x1234, 5, 0x1239, 0x1000], [(0x1000, 0x1239, st)]),
        insn(0x108, 18, 5, [0xF0000000, 0x1234, 5, 0x1239, 0x1000], [(0x1000, 0x1239, ld)]),
        insn(0x10A, 18, 6, [0xF0000000, 0x1234, 5, 0x1239, 0x1000, 0x1239], [(0x1008, 77, ld)]),
        insn(0x10C, 18, 7, [0xF0000000, 0x1234, 5, 0x1239, 0x1000, 0x1239, 77]),
    ])
    dec = {"00000001:2:1": {"w": [1], "r": [], "ld": [], "st": [], "text": "movw r1, #0x1234"},
           "00000002:2:1": {"w": [2], "r": [0], "ld": [2], "st": [], "text": "ldr r2, [r0]"},
           "00000003:2:1": {"w": [3], "r": [1, 2], "ld": [], "st": [], "text": "adds r3, r1, r2"},
           "00000004:2:1": {"w": [], "r": [3, 4], "ld": [], "st": [3], "text": "str r3, [r4]"},
           "00000005:2:1": {"w": [5], "r": [4], "ld": [5], "st": [], "text": "ldr r5, [r4]"},
           "00000006:2:1": {"w": [6], "r": [4], "ld": [6], "st": [], "text": "ldr r6, [r4, #8]"},
           "00000007:2:1": {"w": [], "r": [], "ld": [], "st": [], "text": "nop"}}
    tr.write_decode(d / "insn.decode.txt", dec)


class TraceFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        build_fixture(FIX)
        cls.py = tr.PyEngine(FIX)
        binary = tr.native_binary()
        cls.native = tr.NativeEngine(FIX, binary) if binary.is_file() else None

    def both(self, fn):
        got = fn(self.py)
        if self.native is not None:
            self.assertEqual(fn(self.native), got, "native and Python engines differ")
        return got

    def test_who_wrote(self):
        r = self.both(lambda e: e.who_wrote(0x1000, 0x1008))
        self.assertEqual([w["addr"] for w in r["lastw"]], [0x1000, 0x1004])
        self.assertEqual(r["lastw"][0]["last_pc"], 0x106)
        self.assertEqual(len(r["watch"]), 1)        # only the store, not the read
        r = self.both(lambda e: e.who_wrote(0x1000, 0x1004, 30))
        self.assertEqual(r["watch"], [])

    def test_callers_and_ran(self):
        self.assertEqual([e["site"] for e in self.both(lambda e: e.callers(0x200, 0x201))["edges"]], [0x110])
        r = self.both(lambda e: e.ran([(0x118, 0x11A), (0x120, 0x122), (0x400, 0x402)]))["ranges"]
        self.assertEqual([x["tbs"] for x in r], [1, 0, 0])
        self.assertEqual(r[0]["first_ic"], 10)

    def test_ran_reports_blocks_and_mid_block_addresses(self):
        # F-191: the address is covered by an overlapping block (0x300, never entered) and a block that
        # starts at it (0x308, 7 runs); the tool must say so, in both engines
        row = self.both(lambda e: e.ran([(0x308, 0x30A), (0x304, 0x306)]))["ranges"]
        self.assertEqual([(b["va"], b["size"], b["count"]) for b in row[0]["blocks"]],
                         [(0x300, 0x10, 0), (0x308, 0x8, 7)])
        text = tr.describe_ran_blocks(row[0])
        self.assertIn("block start here x7", text)
        self.assertIn("inside block 0x300+0x10 x0", text)
        mid = tr.describe_ran_blocks(row[1])
        self.assertNotIn("block start here", mid)
        self.assertIn("mid-block", mid)
        self.assertEqual(tr.describe_ran_blocks({"lo": 0, "hi": 2, "tbs": 0, "blocks": []}), "")

    def test_rnw_irqs_watch_mmio(self):
        r = self.both(lambda e: e.rnw(1))
        self.assertEqual(r["total"], 2)
        self.assertEqual(r["words"][0]["addr"], 0x2000)    # count tie: lower address first
        irq = self.both(lambda e: e.irqs())
        self.assertEqual(irq["entries"], 1)
        enabled_never = [x["intid"] for x in irq["intids"] if x["enables"] and not x["acks"]]
        self.assertEqual(enabled_never, [403])
        self.assertEqual(self.both(lambda e: e.watch(0, 1))["total"], 2)
        self.assertEqual(self.both(lambda e: e.mmio())["regs"][0]["dev"], 1)

    def test_slice_chain(self):
        insns = tr.load_insns(FIX)
        at = tr.resolve_at(insns, "0x10A")
        r = self.both(lambda e: e.slice(FIX / "insn.decode.txt", "reg:5", at))
        self.assertEqual([s["pc"] for s in r["steps"]], [0x108, 0x106, 0x104, 0x100, 0x102])
        kinds = sorted(o["kind"] for o in r["origins"])
        self.assertEqual(kinds, ["constant", "device"])
        dev = next(o for o in r["origins"] if o["kind"] == "device")
        self.assertEqual((dev["addr"], dev["value"]), (0xF0000000, 5))
        r = self.both(lambda e: e.slice(FIX / "insn.decode.txt", "reg:6", tr.resolve_at(insns, "0x10C")))
        self.assertEqual([o["kind"] for o in r["origins"]], ["memory-before-window"])
        r = self.both(lambda e: e.slice(FIX / "insn.decode.txt", "reg:0", at))
        self.assertEqual([o["kind"] for o in r["origins"]], ["window-start"])

    def test_specs(self):
        self.assertEqual(tr.parse_watch("cp:1705D04+8:w"), ("cp", "1705D04+8:w"))
        self.assertEqual(tr.parse_watch("ap:0x10+0x20:rw"), ("ap", "10+32:rw"))
        with self.assertRaises(tr.TraceError):
            tr.parse_watch("cp:10:w")
        self.assertEqual(tr.parse_insn_spec("cp:6BB232"), (0x6BB232, 0x6BB232 + tr.FUNC_DEFAULT_LEN))
        self.assertEqual(tr.parse_insn_spec("cp:100-200"), (0x100, 0x200))
        self.assertEqual(tr.parse_window("33100..33200"), (33100, 33200))
        args = tr.plugin_args("cp", Path("/r/cp/trace"), ["10+4:w"], (0x100, 0x200), (1, 2))
        self.assertIn("insn_from_ns=1000000", args)
        self.assertIn("gicc=f13a2000", args)
        toks = tr.runner_tokens(Path("/p/libwindow_trace.so"), args)
        self.assertTrue(toks.startswith("--qemu-arg=-plugin --qemu-arg=/p/libwindow_trace.so,out="))

    def test_identity_drops_trace_plugin(self):
        from tools.research import a6700_cosim_snapshot as cs
        cmd = ["py", "-m", "mod", "rd", "--backup", "b", "--qemu-arg=-plugin",
               "--qemu-arg=/x/trace-1/libwindow_trace.so,out=/r/cp/trace,side=cp"]
        self.assertEqual(cs.runner_identity_args(cmd), ["--backup", "b"])
        tok = tr.runner_tokens(Path("/x/libwindow_trace.so"), ["out=/r/ap/trace", "side=ap"], "ap")
        self.assertEqual(tok, "--trace-plugin=/x/libwindow_trace.so,out=/r/ap/trace,side=ap")
        self.assertEqual(cs.runner_identity_args(["py", "-m", "mod", "rd", "--backup", "b", tok]), ["--backup", "b"])
        from tools.research import a6700_run
        with self.assertRaises(SystemExit):
            a6700_run.check_trace_plugin("/x/libprobe_poke.so,out=/r")

    def test_killed_run_reads_to_eof(self):
        t = tr.Table(FIX, "irq")
        self.assertEqual(t.n, 5)


V2 = FIX.parent / "a6700_trace_v2"
BIAS = 0x7F00000000
P1, P2 = 0x4000, 0x8000


def cov2(va, size, cnt, proc, code=b""):
    return struct.pack("<QIIQQQQ", va, size, 4, cnt, 1, 2, proc) + code[:16].ljust(16, b"\0")


def edge2(site, target, cnt, proc):
    return struct.pack("<QQIIQQQ", site, target, 1, 4, cnt, 3, proc)


def watch2(addr, pc, proc, store=True, ic=5):
    return struct.pack("<IIQQQQQ", 0, (1 if store else 0) | 4 << 8, addr, pc, 9, ic, proc)


def lastw(addr, pc, val):
    return struct.pack("<QQQQQQIBBH", addr, pc, val, 4, pc, 4, 1, 4, 0, 0)


def elf64(code_at: int, code: bytes) -> bytes:
    """Minimal ELF64 LE with one R+X PT_LOAD covering the whole file at vaddr 0."""
    size = code_at + len(code)
    eh = b"\x7fELF" + bytes([2, 1, 1]) + b"\0" * 9 + struct.pack("<HHIQQQIHHHHHH", 3, 183, 1, 0, 64, 0, 0, 64, 56,
                                                                     1, 0, 0, 0)
    ph = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, size, size, 0x1000)
    body = eh + ph
    return body + b"\0" * (code_at - len(body)) + code


CODE = bytes(range(0x40, 0x80))      # 64 distinctive bytes at file offset 0x200


def build_v2(d: Path) -> Path:
    """An AP-style v2 window (two processes) whose plugin was killed after two periodic dumps."""
    if d.exists():
        shutil.rmtree(d)
    d.mkdir(parents=True)
    (d / "meta.json").write_text('{"complete": false, "watch": [], "devices": []}')
    # streams in the top directory, read up to the counts of the dump
    table(d / "watch.bin", "watch", 48, [watch2(0x10, BIAS + 0x200, P1), watch2(0x10, BIAS + 0x210, P2),
                                         watch2(0x10, BIAS + 0x220, P1)], count=UMAX, version=2)
    snd = lambda e, lr, r0, ic: struct.pack("<QQQQQQ", e, lr, r0, 0, ic, ic * 1000)
    table(d / "sends.bin", "sends", 48, [snd(0x558AC4, 0x1001, 0x1003E, 5), snd(0x558AC4, 0x1001, 0x2003E, 6),
                                         snd(0x5DD6B4, 0x2001, 0x4D, 7), snd(0x558AC4, 0x3001, 0x1003E, 8),
                                         snd(0x558AC4, 0x3001, 0x55, 9)], count=UMAX, version=2)
    for epoch in (100, 200):
        e = d / "dumps" / f"e{epoch:06d}"
        e.mkdir(parents=True)
        (e / "meta.json").write_text('{"complete": false, "dump": {"this": {"epoch": %d}}}' % epoch)
        (e / "streams.txt").write_text("irq 0\nwatch 2\ninsn 0\nsends 4\n")
        table(e / "cov.bin", "cov", 64, [cov2(BIAS + 0x200, 16, 3, P1, CODE[0:16]),
                                         cov2(BIAS + 0x210, 16, 1, P1, CODE[16:32]),
                                         cov2(BIAS + 0x210, 16, 2, P2, CODE[16:32]),
                                         cov2(0x9000, 16, 1, P1, b"\xAA" * 16)], version=2)
        table(e / "edges.bin", "edges", 48, [edge2(BIAS + 0x20C, BIAS + 0x210, 4, P1),
                                             edge2(BIAS + 0x20C, BIAS + 0x210, 1, P2)], version=2)
        table(e / "lastw.bin", "lastw", 56, [lastw(0x100, 0x1, 7), lastw(0x104, 0x2, 8)])
    (d / "dumps" / "e000300.tmp").mkdir()            # an unfinished dump is ignored
    return d


class TraceV2(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.top = build_v2(V2)
        cls.d, cls.note = tr.select_tables(cls.top)
        cls.py = tr.PyEngine(cls.d)
        binary = tr.native_binary()
        cls.native = tr.NativeEngine(cls.d, binary) if binary.is_file() else None

    def both(self, fn):
        got = fn(self.py)
        if self.native is not None:
            self.assertEqual(fn(self.native), got, "native and Python engines differ")
        return got

    def test_newest_complete_dump(self):
        self.assertEqual(self.d.name, "e000200")
        self.assertIn("e000200", self.note)
        self.assertEqual([p.name for p in tr.complete_dumps(self.top)], ["e000100", "e000200"])
        self.assertEqual(tr.Table(self.d, "watch").n, 2)            # capped by streams.txt

    def test_proc_filters(self):
        self.assertEqual(self.both(lambda e: e.ran([(BIAS + 0x210, BIAS + 0x212)], P2))["ranges"][0]["count"], 2)
        self.assertEqual(self.both(lambda e: e.ran([(BIAS + 0x200, BIAS + 0x202)], P2))["ranges"][0]["tbs"], 0)
        self.assertEqual([x["proc"] for x in self.both(lambda e: e.callers(BIAS + 0x210, BIAS + 0x211, P1))["edges"]],
                         [P1])
        self.assertEqual(self.both(lambda e: e.watch(-1, 0, P2))["total"], 1)

    def test_diff(self):
        b = V2.parent / "a6700_trace_v2b"
        if b.exists():
            shutil.rmtree(b)
        b.mkdir()
        (b / "meta.json").write_text('{"complete": true}')
        table(b / "cov.bin", "cov", 64, [cov2(BIAS + 0x200, 16, 1, P1, CODE[0:16])], version=2)
        table(b / "edges.bin", "edges", 48, [edge2(BIAS + 0x20C, BIAS + 0x210, 9, P1)], version=2)
        table(b / "lastw.bin", "lastw", 56, [lastw(0x100, 0x1, 7), lastw(0x104, 0x3, 8), lastw(0x108, 0x4, 1)])
        r = self.both(lambda e: e.diff(b, 0, False))
        self.assertEqual((r["cov"]["only_a"], r["cov"]["only_b"]), (3, 0))
        self.assertEqual(r["edges"]["only_a"], 1)
        self.assertEqual((r["lastw"]["only_b"], r["lastw"]["changed"]), (1, 1))
        self.assertEqual(r["lastw"]["changed_rows"][0]["b_last_pc"], 3)
        r = self.both(lambda e: e.diff(b, 1, True))
        self.assertEqual((r["cov"]["only_a"], len(r["cov"]["a"])), (2, 1))   # P1/P2 copies merged
        self.assertEqual(r["edges"]["only_a"], 0)

    def test_modules_and_maps(self):
        root = V2.parent / "a6700_rootfs"
        if root.exists():
            shutil.rmtree(root)
        (root / "lib").mkdir(parents=True)
        (root / "lib" / "libdemo.so").write_bytes(elf64(0x200, CODE))
        (root / "lib" / "README").write_text("not an elf")
        fs = tr.Rootfs(root)
        t = tr.Table(self.d, "cov")
        blocks = [(*t.unpack("<QI", i), t.proc(i), t.code(i)) for i in range(t.n)]
        mods = {"procs": tr.resolve_modules(blocks, fs)}
        p1 = mods["procs"][f"0x{P1:x}"]
        self.assertEqual([(m["path"], m["bias"], m["tbs"]) for m in p1["modules"]], [("lib/libdemo.so", BIAS, 2)])
        self.assertEqual(p1["unmatched"], 1)
        self.assertEqual(sorted(p for p, _b, _lo, _hi in tr.module_ranges(mods, "libdemo.so")), [P1, P2])
        text, conflicts = tr.maps_text(mods)
        self.assertEqual(conflicts, [])
        from tools.research import a6700_gate_hits as gh
        maps = root / "maps.txt"
        maps.write_text(text)
        self.assertEqual(gh.map_addr(gh.read_maps(maps), BIAS + 0x210), "libdemo.so+0x210")

    def test_enabled_never_raised_joins_rung(self):
        irq = {"entries": 0, "intids": [{"intid": 40, "acks": 0, "eois": 0, "enables": 1, "disables": 0},
                                        {"intid": 41, "acks": 2, "eois": 2, "enables": 0, "disables": 0}]}
        gic = {40: (0, 0, 0, 0), 41: (1, 0, 0, 0), 42: (1, 1, 0, 1), 43: (0, 0, 0, 0)}
        rows = tr.enabled_never_raised(irq, gic)
        self.assertEqual([(r["intid"], r["enabled_at_start"]) for r in rows], [(40, False), (42, True)])
        self.assertEqual(rows[1]["start_pending"], 1)
        self.assertEqual([r["intid"] for r in tr.enabled_never_raised(irq, None)], [40])

    def test_sends_and_cp_waits_join(self):
        r = self.both(lambda e: e.sends(0x3E, 0))
        self.assertEqual(r["total"], 3)                      # 0x1003E twice, 0x2003E; the 5th record is past the dump
        g = r["groups"][0]
        self.assertEqual((g["id"], g["count"], [c["lr"] for c in g["callers"]]), (0x1003E, 2, [0x1001, 0x3001]))
        self.assertEqual(self.both(lambda e: e.sends(-1, 1))["groups"][0]["entry"], 0x558AC4)
        from tools.research import a6700_cp_waits as cw
        cov = {"sends": self.py.sends()["groups"]}
        q = cw.traced_senders(cov, [0x558AC4, 0x558F38], 0x3E, 0xFFFF)
        self.assertEqual(sum(t["count"] for t in q), 3)
        self.assertEqual(cw.traced_senders(cov, [0x5DD6B4], 0x4D)[0]["count"], 1)
        self.assertEqual(cw.traced_senders(cov, [0x5DD6B4], 0x4E), [])
        self.assertIsNone(cw.traced_senders({"sends": None}, [0x5DD6B4], 0x4D))
        self.assertEqual(tr.send_entries()[:2], [0x558AC4, 0x558F38])

    def test_sends_icount_window_and_helpers(self):
        # F-213: ic window on both engines (dump cap leaves records at ic 5..8)
        r = self.both(lambda e: e.sends(0x3E, 0, (6, 8)))
        self.assertEqual((r["total"], r["groups"][0]["id"], r["groups"][0]["first_ic"]), (2, 0x1003E, 8))
        self.assertEqual(tr.parse_ic_window("5.."), (5, UMAX))
        self.assertEqual(tr.parse_ic_window("0x10..32"), (16, 32))
        self.assertIsNone(tr.parse_ic_window(None))
        with self.assertRaises(tr.TraceError):
            tr.parse_ic_window("9..3")
        # F-190: LO-HI address ranges
        self.assertEqual(tr.parse_hex_range("f0000000-f0000100"), (0xF0000000, 0xF0000100))
        self.assertEqual(tr.parse_addr_len("1000-1008"), (0x1000, 0x1008))
        self.assertEqual(tr.parse_addr_len("1000+8"), (0x1000, 0x1008))
        with self.assertRaises(tr.TraceError):
            tr.parse_hex_range("20-10")

    def test_trace_extra_args_are_opt_in(self):
        self.assertEqual(tr.trace_extra_args("ap", {}), [])
        env = {"A6700_TRACE_AP_LASTW_PHYS": "0x80000000-0xC0000000", "A6700_TRACE_WRITERS": "1"}
        self.assertEqual(tr.trace_extra_args("ap", env), ["lastw_phys=80000000-C0000000", "writers=on"])
        self.assertEqual(tr.trace_extra_args("cp", env), ["writers=on"])        # phys range is AP only
        args = tr.plugin_args("ap", Path("/r/ap/trace"), extra=["lastw_phys=1000-2000"])
        self.assertNotIn("mem=off", args)
        self.assertIn("mem=off", tr.plugin_args("ap", Path("/r/ap/trace")))
        with self.assertRaises(tr.TraceError):
            tr.trace_extra_args("ap", {"A6700_TRACE_AP_LASTW_PHYS": "zz"})

    def test_writers_bin_rows_by_byte(self):
        d = V2.parent / "a6700_trace_writers"
        d.mkdir(exist_ok=True)
        stale = d / "writers.bin"
        if stale.exists():  # artifacts/tests persists across runs; the None check below needs the fixture absent
            stale.unlink()
        self.assertIsNone(tr.writers_rows(d, 0x1000, 0x1004))
        wr = lambda pc, size, off: struct.pack("<QQQQQIBBH", 0x1000, pc, 7, 1, 9, 2, size, off, 0)
        table(d / "writers.bin", "writers", 48, [wr(0x10, 1, 3), wr(0x20, 2, 0)], version=2)
        self.assertEqual([r["pc"] for r in tr.writers_rows(d, 0x1003, 0x1004)], [0x10])
        self.assertEqual([r["pc"] for r in tr.writers_rows(d, 0x1000, 0x1004)], [0x10, 0x20])

    def test_dump_every_and_versions(self):
        ns = argparse.Namespace
        self.assertEqual(tr.trace_dump_every(ns()), tr.DUMP_EVERY_DEFAULT)
        self.assertEqual(tr.trace_dump_every(ns(save_every=250)), 250)
        self.assertEqual(tr.trace_dump_every(ns(trace_dump_every=0, save_every=250)), 0)
        self.assertIn("dump_every=50", tr.plugin_args("ap", Path("/r/ap/trace"), dump_every=50))
        bad = V2.parent / "a6700_trace_v9"
        bad.mkdir(exist_ok=True)
        table(bad / "cov.bin", "cov", 64, [], version=9)
        with self.assertRaises(tr.TraceError):
            tr.Table(bad, "cov")


class LedgerNameTest(unittest.TestCase):
    def test_f128_value_search_multi_target_and_insn(self):
        base = dict(file=None, module=None, side="cp", proc=None, json=True, no_ledger_names=True, at=None,
                    limit=100, value=None, pc=None)
        build_fixture(FIX)
        eng = tr.PyEngine(FIX)
        run = lambda **kw: tr._dispatch(argparse.Namespace(**dict(base, **kw)), FIX, None,
                                        {"lastw": {"lo": 0, "hi": 1}}, eng, lambda ic: "-", None)
        self.assertEqual([w["addr"] for w in run(cmd="who-wrote", targets=[], value="1239")["lastw"]], [0x1000])
        self.assertEqual(run(cmd="who-wrote", targets=[], value="1239", pc="0x200-0x300")["lastw"], [])
        multi = run(cmd="who-wrote", targets=["0x1000", "0x1004"])["targets"]
        self.assertEqual([m["lastw"][0]["addr"] for m in multi], [0x1000, 0x1004])
        ins = run(cmd="insn", targets=[], pc="0x106")
        self.assertEqual(ins["total"], 1)
        self.assertEqual(ins["records"][0]["regs"][3], 0x1239)

    def test_never_ran_module_one_reader_call_per_process(self):
        # F-140: all module targets of one process go to the reader in one call
        from unittest import mock

        class Eng:
            calls = []

            def ran(self, ranges, proc=None):
                self.calls.append((proc, list(ranges)))
                return {"ranges": [{"lo": lo, "hi": hi, "tbs": int(lo == 0x5010), "count": int(lo == 0x5010)}
                                   for lo, hi in ranges]}

        targets = [(1, 0x5010, 0x5012, 0x10, 0x12), (2, 0x7010, 0x7012, 0x10, 0x12),
                   (1, 0x5020, 0x5022, 0x20, 0x22), (2, 0x7020, 0x7022, 0x20, 0x22)]
        args = argparse.Namespace(cmd="never-ran", targets=["0x10-0x12", "0x20-0x22"], file=None, module="m.so",
                                  side="ap", proc=None, json=True, no_ledger_names=True)
        eng = Eng()
        with mock.patch.object(tr, "_module_targets", return_value=targets):
            res = tr._dispatch(args, FIX, None, {}, eng, lambda ic: "-", None)
        self.assertEqual(len(eng.calls), 2)
        self.assertEqual([r["tbs"] for r in res["ranges"]], [1, 0])

    def test_code_namer_cp_only(self):
        from unittest import mock
        from tools.research import a6700_trace as tr, annotations
        with mock.patch.object(annotations, "name_lookup", return_value=lambda a: {0x1000: "f"}.get(a)):
            hc = tr.code_namer("cp")
            self.assertEqual(hc(0x1000), "0x1000 <f>")
            self.assertEqual(hc(0x1004), "0x1004")
            self.assertEqual(hc.names, {"0x1000": "f"})
            self.assertEqual(tr.code_namer("ap")(0x1000), "0x1000")
            self.assertEqual(tr.code_namer("cp", off=True)(0x1000), "0x1000")


if __name__ == "__main__":
    unittest.main()
