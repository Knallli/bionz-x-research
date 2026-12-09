"""a6700_symreach (Gap 8) on a tiny constructed Thumb fixture; angr-dependent tests skip without angr."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_symreach as sr

HAVE_ANGR = importlib.util.find_spec("angr") is not None
BASE = 0x1000
DATA = 0x2000


def _thumb(*halfwords: int) -> bytes:
    return b"".join(h.to_bytes(2, "little") for h in halfwords)


# 0x1000 ldr r1,[r0]; 0x1002 cmp r1,#0; 0x1004 bne 0x100C; 0x1006 movs r0,#1 (TARGET); 0x1008 bx lr
# 0x100A nop; 0x100C ldr r3,[r0,#4]; 0x100E blx r3 (call through a data word); 0x1010 cmp r0,#7
# 0x1012 beq 0x1006; 0x1014 movs r0,#0; 0x1016 bx lr
CODE = _thumb(0x6801, 0x2900, 0xD102, 0x2001, 0x4770, 0xBF00,
              0x6843, 0x4798, 0x2807, 0xD0F8, 0x2000, 0x4770)


def _request(**kw) -> sr.Request:
    base = dict(entry=BASE, target=0x1006, regs={"r0": DATA}, image=(CODE, BASE), max_steps=60)
    base.update(kw)
    return sr.Request(**base)


def _mem(word0: int = 5) -> sr.BytesSource:
    data = word0.to_bytes(4, "little") + (0).to_bytes(4, "little")
    return sr.BytesSource({BASE: CODE, DATA: data + bytes(0x1000 - len(data))}, "fixture")


class ExpressionTests(unittest.TestCase):
    def test_deref_registers_and_arith(self):
        mem = sr.BytesSource({0x100: (0x2000).to_bytes(4, "little")})
        self.assertEqual(sr.eval_addr("[r2+4]+0x30", {"r2": 0xFC}, mem), 0x2030)
        self.assertEqual(sr.eval_addr("0x10-4", {}, mem), 0xC)
        with self.assertRaises(sr.SymreachError):
            sr.eval_addr("[r5]", {}, mem)
        with self.assertRaises(sr.SymreachError):
            sr.eval_addr("[0x9000]", {}, mem)
        self.assertEqual(sr.parse_sym("[r2+8]+0x5C:4"), ("[r2+8]+0x5C", 4))


class ArgsFromTests(unittest.TestCase):
    LOG = ("HIT name=G hits=1 seq=0 vcpu=0 pc=0x1f8884 base=- icount=1 wall_ns=1\n"
           "REGS name=G hit=1 r0=0x1705d04 r1=0x1234e18 r2=0x0 r3=unreadable aa32_cpsr=0x1f3\n"
           "REGS name=G hit=2 r0=0x1 r1=0x2\n")

    def test_from_log(self):
        self.assertEqual(sr.args_from_log(self.LOG.splitlines(), "G"),
                         {"r0": 0x1705D04, "r1": 0x1234E18, "r2": 0})
        self.assertEqual(sr.args_from_log(self.LOG.splitlines(), "G", hit=2), {"r0": 1, "r1": 2})
        with self.assertRaisesRegex(sr.SymreachError, "2 REGS line"):
            sr.args_from_log(self.LOG.splitlines(), "G", hit=3)

    def test_from_run_dir(self):
        with tempfile.TemporaryDirectory() as d:
            cp = Path(d) / "gate-x" / "cp"
            cp.mkdir(parents=True)
            (cp / "pc_gates.log").write_text(self.LOG, encoding="utf-8")
            self.assertEqual(sr.args_from_run(str(cp.parent), "G")["r1"], 0x1234E18)


class FenceTests(unittest.TestCase):
    def test_lead_receipts_are_refused_as_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            rec = Path(tmp) / "lead.json"
            rec.write_text(json.dumps({"lead": True}), encoding="utf-8")
            with self.assertRaises(sr.LeadFenceError):
                sr.refuse_lead(rec, "claim evidence")
            md = Path(tmp) / "note.md"
            md.write_text(sr.LEAD_SENTENCE, encoding="utf-8")
            self.assertIsNotNone(sr.lead_reason(md))
            plain = Path(tmp) / "plain.md"
            plain.write_text("[O] observed", encoding="utf-8")
            self.assertIsNone(sr.lead_reason(plain))

    def test_claim_coverage_refuses_lead_records(self):
        from tools.research import claim_coverage
        with tempfile.TemporaryDirectory() as tmp:
            ev = Path(tmp)
            (ev / "9998-lead.md").write_text("x " + sr.LEAD_SENTENCE, encoding="utf-8")
            (ev / "9997-plain.md").write_text("[O] observed", encoding="utf-8")
            self.assertTrue(claim_coverage.evidence_is_lead("E9998", ev))
            self.assertFalse(claim_coverage.evidence_is_lead("E9997", ev))

    def test_out_under_docs_evidence_refused(self):
        rc = sr.main(["--image", "x.bin", "--base", "0", "--entry", "0", "--target", "2",
                      "--out", str(Path("docs") / "evidence" / "lead.json")]) if HAVE_ANGR else 2
        self.assertEqual(rc, 2)


class ReadyTests(unittest.TestCase):
    def test_missing_rung_names_the_fix(self):
        with tempfile.TemporaryDirectory() as tmp:
            problems = sr.ensure_ready(store=Path(tmp), rung="e0000")
        self.assertTrue(any("A6700_STORE" in p for p in problems))

    def test_pin_is_in_requirements(self):
        self.assertTrue(sr.angr_pin().startswith("angr=="))


@unittest.skipUnless(HAVE_ANGR, "angr not installed (python -m tools.research.a6700_symreach --setup)")
class ReachTests(unittest.TestCase):
    def test_symbolic_word_reaches_target_only_when_zero_or_call_returns_7(self):
        res = sr.run(_request(sym_mem=[("0x2000", 4)]), _mem())
        self.assertTrue(res["reached"])
        self.assertTrue(res["lead"])
        self.assertEqual(res["stamp"], sr.LEAD_STAMP)
        examples = [p["example"]["0x2000"] for p in res["paths"]]
        self.assertIn("0x0", examples)                       # direct path: word == 0
        direct = [p for p in res["paths"] if "0x100C" not in p["blocks"]]
        self.assertTrue(direct)
        via_call = [p for p in res["paths"] if "0x100C" in p["blocks"]]
        self.assertTrue(via_call, "the call through [0x2004] = 0 is a stubbed concrete call or symbolic")
        self.assertTrue(all(line.startswith(sr.LEAD_STAMP) or line.startswith("[I]")
                            for line in sr.format_report(res)))

    def test_concrete_nonzero_word_with_skip_call_value(self):
        # word = 5 (concrete), call at 0x100E skipped returning 7 -> target reached via the beq
        res = sr.run(_request(skip_calls={0x100E: 7}), _mem(5))
        self.assertTrue(res["reached"])
        self.assertTrue(any("skip-call" in s for p in res["paths"] for s in p["stubs"]))
        res = sr.run(_request(skip_calls={0x100E: 3}), _mem(5))
        self.assertFalse(res["reached"])


if __name__ == "__main__":
    unittest.main()
