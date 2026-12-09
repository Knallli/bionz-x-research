"""a6700_trace: table parsing, queries and the backward slicer on a constructed fixture (hermetic).

The fixture is written under artifacts/tests/a6700_trace/ in the window_trace format. When the native
reader is built (tools/native/a6700-trace/target/release), every query is also run through it and must
give the same objects as the pure-Python engine.
"""
from __future__ import annotations

import shutil
import struct
import unittest
from pathlib import Path

from tools.research import a6700_trace as tr

FIX = Path(__file__).resolve().parents[1] / "artifacts" / "tests" / "a6700_trace"
UMAX = 2 ** 64 - 1


def table(path: Path, kind: str, rec: int, rows: list, count=None) -> None:
    hdr = b"A6700TR1" + kind.encode().ljust(8, b"\0") + struct.pack("<IIQ", 1, rec, len(rows) if count is None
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
                                     struct.pack("<QIIQQQ", 0x200, 0x10, 4, 1, 60, 60)])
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

    def test_killed_run_reads_to_eof(self):
        t = tr.Table(FIX, "irq")
        self.assertEqual(t.n, 5)


if __name__ == "__main__":
    unittest.main()
