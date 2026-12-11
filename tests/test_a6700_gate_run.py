"""Hermetic tests for tools/research/a6700_gate_run.py: gate-file validation, log parsing, epoch mapping,
run classification and the plan. Constructed fixtures only; no firmware, no QEMU, no host paths."""
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path
from types import SimpleNamespace

from tools.research import a6700_gate_run as gr

GOOD_CP = """\
# comment line
E9630_HELP abs 6bb1fc regs=r0,r14 max=100000
E9630_NOTIFY abs 1e396c regs=r0,r14 max=100000
E9630_DEREF abs 6cc5f8 regs=r0 deref=r0+0x18:8 deref2=+0x0:8 max=10
E9630_LOOP abs 6d0d2a skip=2 after=E9630_HELP stop=target
E9630_REL rel 190ca5c ffc30cd1fd7bbaa9fd030091f35301a9  # Ghidra 0x01a0ca5c
"""


def _errs(text):
    return gr.validate_gate_text(text, source="fixture.txt")[1]


class GateFileValidationTests(unittest.TestCase):
    def test_accepts_plugin_forms(self):
        gates, errors, warnings = gr.validate_gate_text(GOOD_CP, source="fixture.txt")
        self.assertEqual(errors, [])
        self.assertEqual([g.name for g in gates],
                         ["E9630_HELP", "E9630_NOTIFY", "E9630_DEREF", "E9630_LOOP", "E9630_REL"])
        self.assertEqual(gates[0].regs, ["r0", "r14"])
        self.assertEqual(gates[2].deref, "r0+0x18:8")
        self.assertEqual(gates[2].deref2, "+0x0:8")
        self.assertEqual(gates[3].after, "E9630_HELP")
        self.assertEqual(gates[3].stop, "target")
        self.assertEqual(gates[4].sig, "ffc30cd1fd7bbaa9fd030091f35301a9")
        self.assertEqual(warnings, [])

    def test_nine_registers_rejected_with_line(self):
        text = "G1 abs 1000 regs=r0,r1,r2,r3,r4,r5,r6,r7,r8\n"
        errors = _errs(text)
        self.assertEqual(len(errors), 1)
        self.assertIn("fixture.txt:1:", errors[0])
        self.assertIn("9 registers", errors[0])

    def test_bad_kind_address_and_empty_register(self):
        errors = _errs("G1 sym 1000\nG2 abs zz\nG3 abs 1000 regs=r0,,r1\n")
        joined = "\n".join(errors)
        self.assertIn("kind must be 'abs' or 'rel'", joined)
        self.assertIn("not hexadecimal", joined)
        self.assertIn("empty register name", joined)
        self.assertTrue(all(e.startswith("fixture.txt:") for e in errors))

    def test_deref_limits(self):
        errors = _errs("G1 abs 1000 deref=r0+0x10:65\n"
                       "G2 abs 1000 deref=toolongname1:8\n"
                       "G3 abs 1000 deref=rel:0x10:8\n"
                       "G4 abs 1000 deref=r0:0\n")
        joined = "\n".join(errors)
        self.assertIn("1..64", joined)
        self.assertIn("longer than 11", joined)
        self.assertIn("needs a rel gate", joined)
        self.assertEqual(len(errors), 4)

    def test_deref2_needs_deref(self):
        errors = _errs("G1 abs 1000 deref2=+0x0:8\n")
        self.assertTrue(any("deref2= needs deref=" in e for e in errors))

    def test_rel_signature_rules(self):
        self.assertTrue(any("needs the" in e for e in _errs("R1 rel 1000\n")))
        self.assertTrue(any("even number of hex digits" in e for e in _errs("R1 rel 1000 abc\n")))
        self.assertTrue(any("even number of hex digits" in e for e in _errs("R1 rel 1000 abcdefg0\n")))
        self.assertEqual(_errs("R1 rel 1000 abcdef01\n"), [])

    def test_abs_gate_stray_token_is_an_error(self):
        # The plugin accepts this silently and ignores the token; the tool refuses it.
        errors = _errs("G1 abs 1000 regz=r0\n")
        self.assertTrue(any("stray token" in e or "unknown option" in e for e in errors))

    def test_stop_and_option_rules(self):
        errors = _errs("G1 abs 1000 stop=halt\nG2 abs 1000 max=x\nG3 abs 1000 regs=r0 regs=r1\n")
        joined = "\n".join(errors)
        self.assertIn("stop=halt", joined)
        self.assertIn("max=x", joined)
        self.assertIn("given twice", joined)

    def test_token_and_line_limits(self):
        nine = "G1 abs 1000 tkey tkey tkey tkey tkey tkey tkey\n"
        self.assertIn("10 tokens", _errs(nine)[0])
        long_line = "G1 abs 1000 " + "# " + "x" * 600 + "\n"
        self.assertIn("characters", _errs(long_line)[0])

    def test_names_unique_and_after_resolves(self):
        _, errors, warnings = gr.validate_gate_text("G1 abs 1000\nG1 abs 2000\nG2 abs 3000 after=NOPE\n",
                                                    "fixture.txt")
        self.assertIn("repeats the line 1", "\n".join(warnings))     # the plugin accepts duplicates
        self.assertIn("names no other gate", "\n".join(errors))

    def test_long_name_is_a_truncation_warning(self):
        name = "N" * 60
        gates, errors, warnings = gr.validate_gate_text(f"{name} abs 1000\n", "fixture.txt")
        self.assertEqual(errors, [])
        self.assertIn("N" * gr.MAX_NAME, warnings[0])

    def test_empty_file_and_odd_thumb_warning(self):
        self.assertIn("no gate lines", _errs("# nothing\n")[0])
        _, errors, warnings = gr.validate_gate_text("G1 abs 1001\n")
        self.assertEqual(errors, [])
        self.assertTrue(any("odd address" in w for w in warnings))

    def test_load_gate_file_reports_every_error(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "bad.txt"
            path.write_text("G1 abs 1000 regs=r0,r1,r2,r3,r4,r5,r6,r7,r8\nG2 sym 1\n", encoding="utf-8")
            with self.assertRaises(gr.GateRunError) as ctx:
                gr.load_gate_file(path, "CP")
            text = str(ctx.exception)
            self.assertIn("9 registers", text)
            self.assertIn("kind must be", text)


SAMPLE_LOG = """\
HIT name=E9630_NOTIFY hits=1 seq=0 vcpu=1 pc=0x1e396c base=- icount=204070 wall_ns=1
REGS name=E9630_NOTIFY hit=1 r0=0x5 r14=0x5e9a0c
HIT name=E9630_NOTIFY hits=10 seq=9 vcpu=1 pc=0x1e396c base=- icount=8745941 wall_ns=2
DEREF name=E9630_DEREF hit=1 addr=0x7fa0 len=8 data=2f70726f632f7365
DEREF name=E9630_DEREF hit=2 addr=0x7fa8 len=8 data=0102030405060708
DEREF2 name=E9630_DEREF hit=2 addr=0x1234 len=4 data=unreadable
EVENT name=E9630_LOOP kind=target icount=1 vcpu=0 pc=0x1 via=runctl
"""

FINAL_LOG = SAMPLE_LOG + """\
GATE name=E9630_HELP kind=abs va=0x6bb1fc hits=0 first_vcpu=-1 first_pc=0x0 first_base=- last_base=- base_changes=0 first_icount=- last_icount=- first_seq=0 last_seq=0 sig_miss=0
GATE name=E9630_NOTIFY kind=abs va=0x1e396c hits=813 first_vcpu=1 first_pc=0x1e396c first_base=- last_base=- base_changes=0 first_icount=204070 last_icount=725342737 first_seq=0 last_seq=812 sig_miss=0
GATE name=E9630_DEREF kind=abs va=0x6cc5f8 hits=2 first_vcpu=0 first_pc=0x0 first_base=- last_base=- base_changes=0 first_icount=10 last_icount=20 first_seq=0 last_seq=1 sig_miss=0
EXIT total_icount=725581745 gates=3 reached=2
"""


class LogParseTests(unittest.TestCase):
    def test_partial_log_uses_printed_hits_as_lower_bound(self):
        parsed = gr.parse_gate_log(SAMPLE_LOG.splitlines())
        self.assertIsNone(parsed["exit"])
        n = parsed["labels"]["E9630_NOTIFY"]
        self.assertIsNone(n["gate"])
        self.assertEqual(n["printed_hits"], 10)
        self.assertEqual(n["first_icount"], 204070)
        self.assertEqual(n["last_icount"], 8745941)
        self.assertEqual(parsed["labels"]["E9630_DEREF"]["deref"]["hit"], 2)
        self.assertEqual(parsed["labels"]["E9630_DEREF"]["deref2"]["data"], "unreadable")

    def test_final_log_gate_lines_are_authoritative(self):
        parsed = gr.parse_gate_log(FINAL_LOG.splitlines())
        self.assertEqual(parsed["order"], ["E9630_HELP", "E9630_NOTIFY", "E9630_DEREF", "E9630_LOOP"])
        self.assertEqual(parsed["labels"]["E9630_NOTIFY"]["gate"]["hits"], 813)
        self.assertEqual(parsed["labels"]["E9630_NOTIFY"]["gate"]["last_icount"], 725342737)
        self.assertEqual(parsed["labels"]["E9630_HELP"]["gate"]["hits"], 0)
        self.assertEqual(parsed["exit"], {"total_icount": 725581745, "gates": 3, "reached": 2})

    def test_gzipped_cp_log_is_summarized(self):
        import gzip
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / "cp").mkdir()
            (run / "ap").mkdir()
            with gzip.open(run / "cp" / (gr.GATE_LOG + ".gz"), "wt", encoding="utf-8") as fh:
                fh.write(FINAL_LOG)
            summary = gr.summarize_run(run)
            rows = {r["label"]: r for r in summary["components"]["cp"]["rows"]}
            self.assertEqual(rows["E9630_NOTIFY"]["hits"], 813)
            self.assertTrue(summary["components"]["cp"]["final"])
            self.assertIn("ap", summary["missing_logs"])

    def test_epoch_mapping_from_runctl_and_timebase(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / "cp").mkdir()
            (run / "cp" / "runctl.jsonl").write_text(
                json.dumps({"runctl": "run", "guest_ns": 32900000000, "icount": 1000}) + "\n", encoding="utf-8")
            rows = [{"cp_icount": 1000 + 5000 * (i + 1), "epoch": 32901 + i, "ap_icount": 0} for i in range(3)]
            (run / gr.TIMEBASE).write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            at = gr.epoch_index(run, "cp")
            self.assertEqual(at(0), 32900)        # before the first row: the start epoch
            self.assertEqual(at(4999), 32900)
            self.assertEqual(at(5000), 32901)     # row at icount 6000 (absolute) -> epoch 32901
            self.assertEqual(at(10000), 32902)
            self.assertIsNone(at(None))
            # plugin total 30000 over a machine span of 15000: plugin counts are halved
            scaled = gr.epoch_index(run, "cp", plugin_total=30000)
            self.assertEqual(scaled(9999), 32900)
            self.assertEqual(scaled(10000), 32901)
            self.assertEqual(scaled(30000), 32903)

    def test_epoch_index_without_runctl_is_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(gr.epoch_index(Path(d), "ap")(5))

    def test_summarize_run_table_and_zero_hit_warning(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / "cp").mkdir()
            (run / "cp" / gr.GATE_LOG).write_text(FINAL_LOG, encoding="utf-8")
            (run / "cp" / "runctl.jsonl").write_text(
                json.dumps({"runctl": "run", "guest_ns": 32900000000, "icount": 0}) + "\n", encoding="utf-8")
            summary = gr.summarize_run(run)
            rows = {r["label"]: r for r in summary["components"]["cp"]["rows"]}
            self.assertEqual(rows["E9630_NOTIFY"]["hits"], 813)
            self.assertEqual(rows["E9630_HELP"]["hits"], 0)
            self.assertIsNone(rows["E9630_HELP"]["first_epoch"])
            self.assertEqual(rows["E9630_NOTIFY"]["source"], "exit")
            warns = gr.zero_hit_warnings(summary)
            self.assertEqual(len([w for w in warns if "never hit" in w]), 1)
            self.assertIn("F-005", warns[0])
            # F-072: per-hit lines capped by max= are reported as "logged N of M"
            logged = rows["E9630_NOTIFY"]["logged"]
            self.assertEqual(any(f"logged {logged} of 813" in w for w in warns), 0 < logged < 813)
            lines = gr.format_table("CP", summary["components"]["cp"]["rows"])
            self.assertTrue(any("E9630_NOTIFY" in ln and "813" in ln for ln in lines))
            self.assertTrue(any(ln.strip().startswith("zero hits") and "E9630_HELP" in ln for ln in lines))

    def test_partial_run_has_no_zero_hit_warning_and_marks_lower_bounds(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d)
            (run / "ap").mkdir()
            (run / "ap" / gr.GATE_LOG).write_text(SAMPLE_LOG, encoding="utf-8")
            summary = gr.summarize_run(run)
            self.assertEqual(gr.zero_hit_warnings(summary), [])
            lines = gr.format_table("AP", summary["components"]["ap"]["rows"])
            self.assertTrue(any("10+" in ln for ln in lines))


class ClassifyTests(unittest.TestCase):
    def _run(self, harness_log="", out="", rc=0, hung=None):
        d = tempfile.mkdtemp()
        run = Path(d) / "gate-x"
        run.mkdir()
        (run / "harness.log").write_text(harness_log, encoding="utf-8")
        (Path(d) / "gate-x.out").write_text(out, encoding="utf-8")
        return gr.classify_run(run, launcher_rc=rc, hung_reason=hung)

    def test_reached(self):
        r = self._run(harness_log="harness verdict: reached (--stop-at-epoch 60000)\n")
        self.assertEqual(r["outcome"], "reached")

    def test_refused_prints_diff(self):
        out = ("pair rung /x/e9590 does not match this run; refusing to load:\n"
               "  - qemu_sha256: 'aa' -> 'bb'\n"
               "  - cp_args: ['x'] -> ['y']\n")
        r = self._run(out=out, rc=1)
        self.assertEqual(r["outcome"], "refused")
        self.assertEqual(r["refusal"], ["qemu_sha256: 'aa' -> 'bb'", "cp_args: ['x'] -> ['y']"])

    def test_hung_wins_over_exit_code(self):
        r = self._run(rc=None, hung="no epoch progress for 120 s wall")
        self.assertEqual(r["outcome"], "hung")

    def test_crashed_on_nonzero_exit(self):
        r = self._run(out="boom\n", rc=2)
        self.assertEqual(r["outcome"], "crashed")
        self.assertIn("exit 2", r["reason"])

    def test_unreached_on_clean_exit_without_verdict_reached(self):
        r = self._run(harness_log="harness verdict: peer-stop (x)\n", rc=0)
        self.assertEqual(r["outcome"], "unreached")
        self.assertIn("peer-stop", r["reason"])

    def test_harness_refusal_wins_over_launcher_rc0(self):
        # F-116 (e9639-g1): launcher exit 0, harness refused at pair resume.
        d = tempfile.mkdtemp()
        run = Path(d) / "gate-x"
        run.mkdir()
        (run / "harness.log").write_text("harness verdict: error (x)\n", encoding="utf-8")
        (run / "harness.json").write_text(json.dumps({
            "failures": ["harness refusal: machine barrier not supported by this binary"],
            "run_verdict": {"name": "error", "exit_code": 2, "reason": "x"}}), encoding="utf-8")
        r = gr.classify_run(run, launcher_rc=0, hung_reason=None)
        self.assertEqual(r["outcome"], "refused")
        self.assertEqual(r["refusal"], ["machine barrier not supported by this binary"])
        (run / "harness.json").write_text(json.dumps({
            "failures": [], "run_verdict": {"name": "error", "exit_code": 2, "reason": "boom"}}), encoding="utf-8")
        r = gr.classify_run(run, launcher_rc=0, hung_reason=None)
        self.assertEqual(r["outcome"], "crashed")
        self.assertIn("exit 2", r["reason"])

    def test_launcher_rc_from_pids_line(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "gate-x.pids"
            p.write_text("start 2026\nend 2026-12-09T15:01:41+01:00 rc 0\n", encoding="utf-8")
            self.assertEqual(gr._launcher_rc(p), 0)
            p.write_text("start 2026\nend x rc 7\n", encoding="utf-8")
            self.assertEqual(gr._launcher_rc(p), 7)
            self.assertIsNone(gr._launcher_rc(Path(d) / "missing.pids"))


class TimebaseTests(unittest.TestCase):
    def test_read_epoch_ignores_partial_last_line(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / gr.TIMEBASE
            p.write_text(json.dumps({"epoch": 32901}) + "\n" + json.dumps({"epoch": 32902}) + "\n"
                         + '{"epoch": 3290', encoding="utf-8")
            self.assertEqual(gr.read_epoch(p), 32902)
            self.assertIsNone(gr.read_epoch(Path(d) / "absent.jsonl"))


VALUES_LOG = """\
REGS name=G1 hit=1 r0=0x1 r14=0x5e9a0c
REGS name=G1 hit=2 r0=0x1 r14=0x5e9b00
REGS name=G1 hit=3 r0=0x2 r14=0x5e9a0c
REGS name=OTHER hit=1 r0=0x9
DEREF name=G1 hit=1 addr=0x7fa0 len=4 data=01000000
DEREF name=G1 hit=2 addr=0x7fa8 len=4 data=01000000
DEREF2 name=G1 hit=2 addr=0x1234 len=4 data=unreadable
"""


class ValuesTests(unittest.TestCase):
    def _run(self, d: str) -> Path:
        run = Path(d)
        (run / "cp").mkdir()
        (run / "cp" / gr.GATE_LOG).write_text(VALUES_LOG, encoding="utf-8")
        return run

    def test_distribution_counts_each_register_and_deref(self):
        with tempfile.TemporaryDirectory() as d:
            dist = gr.value_distribution(self._run(d), "G1")
        self.assertEqual(list(dist), ["cp"])
        self.assertEqual(dist["cp"]["r0"], {"0x1": 2, "0x2": 1})
        self.assertEqual(dist["cp"]["r14"], {"0x5e9a0c": 2, "0x5e9b00": 1})
        self.assertEqual(dist["cp"]["deref"], {"01000000": 2})
        self.assertEqual(dist["cp"]["deref2"], {"unreadable": 1})
        self.assertNotIn("hit", dist["cp"])

    def test_format_caps_at_top_and_cli_prints(self):
        dist = {"cp": {"r0": {hex(i): i + 1 for i in range(25)}}}
        lines = gr.format_values("G1", dist)
        self.assertIn("  r0: 25 distinct, 325 samples (+5 more distinct)", lines)
        self.assertEqual(sum(1 for ln in lines if ln.startswith("    ")), gr.VALUES_TOP)
        self.assertTrue(lines[2].strip().startswith("25  0x18"))
        with tempfile.TemporaryDirectory() as d:
            run = self._run(d)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                rc = gr.main(["--summarize", str(run), "--values", "G1"])
        self.assertEqual(rc, 0)
        self.assertIn("cp: values for G1", out.getvalue())
        self.assertIn("r0: 2 distinct, 3 samples", out.getvalue())
        self.assertEqual(gr.format_values("NONE", {}),
                         ["values for NONE: no REGS/DEREF lines in any component"])


class PlanTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.pair_root = self.base / "pairs"
        (self.pair_root / "e9590").mkdir(parents=True)
        (self.pair_root / "e9590" / "pair.manifest.json").write_text("{}", encoding="utf-8")
        self.qbin_dir = self.base / "qemu" / "bins" / "mtgst-e9607eq-fed95516"
        self.qbin_dir.mkdir(parents=True)
        (self.qbin_dir / "qemu-system-aarch64").write_text("x", encoding="utf-8")
        self.emmc = self.base / "emmc.img"
        self.emmc.write_text("x", encoding="utf-8")
        self.runs = self.base / "runs"
        self.cp = self.base / "cp.txt"
        self.cp.write_text("E9630_HELP abs 6bb1fc regs=r0\n", encoding="utf-8")
        self.ap = self.base / "ap.txt"
        self.ap.write_text("A1 abs 1000\n", encoding="utf-8")
        self.plugin = self.base / "libpc.so"
        self.plugin.write_text("x", encoding="utf-8")
        self.env = {"A6700_PAIR_ROOT": str(self.pair_root), "A6700_EMMC": str(self.emmc),
                    "A6700_QEMU_BUILD": str(self.base / "qemu"), "A6700_RUNS": str(self.runs),
                    "A6700_GATE_PLUGIN": str(self.plugin), "PATH": "/usr/bin"}
        self.args = SimpleNamespace(rung="e9590", preset="e9590", cp_backup="6cB", gates_cp=str(self.cp),
                                    gates_ap=str(self.ap), epoch=60000, name="t1", budget=3000,
                                    prefix="gate")

    def tearDown(self):
        self._tmp.cleanup()

    def test_dry_plan_resolves_command_and_run_spec(self):
        plan = gr.build_plan(self.args, environ=self.env)
        spec_file = str(self.runs / "gate-t1.runspec.json")
        self.assertEqual(plan.argv[1:8], ["-m", "tools.research.a6700_runspec", "launch", spec_file, "t1", "3000",
                                          "--load-pair"])
        self.assertEqual(plan.spec_file, Path(spec_file))
        self.assertNotIn("QBIN", plan.env)          # P-004: only through the run spec
        spec = plan.run_spec
        self.assertEqual(spec["rebind"]["qemu_sha256"], None)      # the preset carries no rebind (R3)
        self.assertEqual(plan.rebind, {})
        self.assertEqual(spec["prefix"], "gate")
        self.assertEqual(spec["gates"]["cp"], str(self.runs / "gate-t1.cp_gates.txt"))   # + control
        self.assertEqual(spec["gates"]["plugin"], str(self.plugin))
        self.assertEqual(plan.gate_files["cp"].source_path, str(self.cp.resolve()))
        self.assertEqual(plan.control, "ctl_cp_sys_ev_notify")
        self.assertEqual(plan.run_dir, self.runs / "gate-t1")
        self.assertTrue(spec["qbin"].endswith("qemu-system-aarch64"))
        self.assertFalse(spec["strict_identity"])
        self.assertNotIn("env", gr.PRESETS["e9590"])
        text = "\n".join(gr.env_lines(plan))             # F-061: the dry run prints the whole spec
        for key in ("qbin", "python", "gates.cp", "cp_more", "ap_standins", "rebind.qemu_sha256",
                    "strict_identity", "inputs.nor_image"):
            self.assertIn(key, text)

    def test_cold_plan_passes_cold_and_no_load_pair(self):
        args = SimpleNamespace(**dict(vars(self.args), rung=None, cold="cold boot: no rung"))
        plan = gr.build_plan(args, environ=self.env)
        self.assertNotIn("--load-pair", plan.argv)
        self.assertEqual(plan.argv[plan.argv.index("--cold") + 1], "cold boot: no rung")
        self.assertIsNone(plan.rung)
        self.assertEqual(len(plan.gate_files), 2)
        self.assertIn("cold boot", "\n".join(gr._decision_text(plan)))
        with self.assertRaises(gr.GateRunError):          # a rung and --cold together are refused
            gr.build_plan(SimpleNamespace(**dict(vars(self.args), cold="x")), environ=self.env)

    def test_like_without_gate_json_takes_emmc_from_the_run_spec(self):
        run = self.base / "old-run"
        run.with_name("old-run.runspec.json").write_text(
            json.dumps({"qbin": "/q/qemu-system-aarch64", "emmc": "/in/emmc-full.img"}), encoding="utf-8")
        out = gr.like_defaults(run)
        self.assertEqual(out["qbin"], "/q/qemu-system-aarch64")
        self.assertEqual(out[gr.LIKE_EMMC_KEY], "/in/emmc-full.img")

    def test_name_repeating_prefix_is_not_doubled(self):
        args = SimpleNamespace(**dict(vars(self.args), prefix="e9636", name="e9636-g1"))
        plan = gr.build_plan(args, environ=self.env)
        self.assertEqual(plan.run_dir, self.runs / "e9636-g1")
        self.assertEqual(plan.argv[5], "g1")
        self.assertEqual(plan.run_spec["prefix"], "e9636")
        self.assertTrue(plan.notes)
        args = SimpleNamespace(**dict(vars(self.args), prefix="e9636", name="g1"))
        plan = gr.build_plan(args, environ=self.env)
        self.assertEqual(plan.run_dir, self.runs / "e9636-g1")
        self.assertEqual([n for n in plan.notes if not n.startswith("control:")], [])

    def test_caller_rebind_is_read_into_the_spec_and_deprecated(self):
        sha = "ab" * 32
        env = dict(self.env, A6700_REBIND_QEMU=sha, A6700_REBIND_CP_ARGS="--cp-x",
                   A6700_REBIND_DROPPED_OPTS="mine", A6700_REBIND_DROPPED_CP_ARGS="--a --b")
        plan = gr.build_plan(self.args, environ=env)
        self.assertEqual(plan.run_spec["rebind"], {
            "qemu_sha256": sha, "dropped_ap_opts": ["mine"], "dropped_cp_args": ["--a", "--b"],
            "added_cp_args": ["--cp-x"], "added_ap_opts": []})
        self.assertEqual(plan.rebind["A6700_REBIND_DROPPED_OPTS"], "mine")
        self.assertTrue(any("DEPRECATED caller environment" in n for n in plan.notes))
        qbin = self.base / "other-qemu"
        qbin.write_text("x", encoding="utf-8")
        plan = gr.build_plan(SimpleNamespace(**dict(vars(self.args), qbin=str(qbin), name="t3")),
                             environ=dict(env, QBIN="/nonexistent"))
        self.assertEqual(plan.run_spec["qbin"], str(qbin))

    def test_strict_identity_and_empty_caller_values_are_recorded(self):
        plan = gr.build_plan(SimpleNamespace(**dict(vars(self.args), strict_identity=True)),
                             environ=dict(self.env, CP_MORE=""))
        self.assertTrue(plan.run_spec["strict_identity"])
        self.assertTrue(any("CP_MORE is set but empty" in n for n in plan.notes))        # F-061

    def test_missing_host_paths_are_named(self):
        nowhere = self.base / "nowhere"
        with mock.patch.multiple(gr, DEFAULT_PAIR_ROOT=nowhere, DEFAULT_EMMC=nowhere,
                                 DEFAULT_QEMU_BUILD=str(nowhere), host_config=lambda *a, **k: {}):
            for var in ("A6700_PAIR_ROOT", "A6700_EMMC", "A6700_QEMU_BUILD"):
                env = {k: v for k, v in self.env.items() if k != var}
                with self.assertRaises(gr.GateRunError) as ctx:
                    gr.build_plan(self.args, environ=env)
                self.assertIn(var, str(ctx.exception))

    def test_qemu_build_falls_back_to_host_config_key(self):
        env = {k: v for k, v in self.env.items() if k != "A6700_QEMU_BUILD"}
        hc = {"a6700_qemu_build": str(self.base / "qemu")}
        with mock.patch.object(gr, "host_config", lambda *a, **k: hc):
            plan = gr.build_plan(self.args, environ=env)
        self.assertTrue(plan.run_spec["qbin"].startswith(str(self.base / "qemu")))

    def test_gate_files_one_side_alone_and_must_exist(self):
        # F-100: one side alone is allowed; the other side gets no gate file.
        plan = gr.build_plan(SimpleNamespace(**dict(vars(self.args), gates_ap=None)), environ=self.env)
        self.assertIsNotNone(plan.run_spec["gates"]["cp"])
        self.assertIsNone(plan.run_spec["gates"]["ap"])
        plan = gr.build_plan(SimpleNamespace(**dict(vars(self.args), gates_cp=None, name="t2")),
                             environ=self.env)
        self.assertEqual(set(plan.gate_files), {"ap"})
        self.assertIsNone(plan.run_spec["gates"]["cp"])
        missing = SimpleNamespace(**dict(vars(self.args), gates_cp=str(self.base / "nope.txt")))
        with self.assertRaises(gr.GateRunError) as ctx:
            gr.build_plan(missing, environ=self.env)
        self.assertIn("not found", str(ctx.exception))

    def test_unknown_rung_preset_and_used_name(self):
        with self.assertRaises(gr.GateRunError):
            gr.build_plan(SimpleNamespace(**dict(vars(self.args), rung="e0000")), environ=self.env)
        with self.assertRaises(gr.GateRunError) as ctx:
            gr.build_plan(SimpleNamespace(**dict(vars(self.args), preset="zz")), environ=self.env)
        self.assertIn("unknown preset", str(ctx.exception))
        self.runs.mkdir()
        (self.runs / "gate-t1").mkdir()
        with self.assertRaises(gr.GateRunError) as ctx:
            gr.build_plan(self.args, environ=self.env)
        self.assertIn("already used", str(ctx.exception))

    def test_no_gates_sets_gates_off(self):
        plan = gr.build_plan(SimpleNamespace(**dict(vars(self.args), gates_cp=None, gates_ap=None)),
                             environ=self.env)
        self.assertEqual(plan.run_spec["gates"], {"plugin": None, "cp": None, "ap": None})


@unittest.skipUnless(Path("/proc/self/stat").is_file(), "needs Linux /proc")
class KillTests(unittest.TestCase):
    def test_kills_only_recorded_processes_with_matching_start_time(self):
        mine = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        try:
            stat = gr._proc_stat(mine.pid)
            tracked = {mine.pid: stat[2]}
            # a stale record for the other process: same pid, wrong start time (simulates pid reuse)
            wrong = gr._proc_stat(other.pid)[2] + "x"
            tracked_other = {other.pid: wrong}
            killed, left = gr.kill_tracked({**tracked, **tracked_other}, grace_s=5)
            self.assertEqual(killed, [mine.pid])
            self.assertEqual(left, [])
            mine.wait(timeout=10)
            self.assertIsNone(other.poll())
        finally:
            for proc in (mine, other):
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()


class RungPreflightTests(unittest.TestCase):
    """F-162: a rung's recorded options and backing image are checked at plan time (the dry run)."""

    REC = {"cp_args": ["--cores", "4", "--qemu-arg=-machine", "--qemu-arg=cp-vph-pnl-frame=on"],
           "backing": {"policy": "size-mtime", "path": "/x/emmc-full.img", "bytes": 3, "mtime_ns": 1_000_000_000}}

    def test_missing_cp_opt_names_the_fix(self):
        out = gr.rung_preflight({"cp_args": self.REC["cp_args"]}, "", Path("nope"))
        self.assertEqual(len(out), 1)
        self.assertIn("--cp-opt cp-vph-pnl-frame=on", out[0])

    def test_passed_or_dropped_option_is_clean(self):
        tok = "--qemu-arg=-machine --qemu-arg=cp-vph-pnl-frame=on"
        self.assertEqual(gr.rung_preflight({"cp_args": self.REC["cp_args"]}, tok, Path("nope")), [])
        self.assertEqual(gr.rung_preflight({"cp_args": self.REC["cp_args"]}, "", Path("nope"),
                                           ["--qemu-arg=cp-vph-pnl-frame=on"]), [])

    def test_backing_mismatch_names_a6700_emmc(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            img = Path(d) / "emmc.img"
            img.write_bytes(b"abc")
            out = gr.rung_preflight({"backing": self.REC["backing"]}, "", img)
            self.assertEqual(len(out), 1)
            self.assertIn("set A6700_EMMC=/x/emmc-full.img", out[0])


class MachineOptTests(unittest.TestCase):
    """F-061: --cp-opt/--ap-opt build runner tokens and the rebind declaration; missing options are detected."""

    def test_cp_tokens_and_rebind_env(self):
        env, notes = gr.machine_opt_env({}, ["cp-vph-sync=on", "cp-evr-diag-pulse=15"], [])
        toks = "--qemu-arg=-machine --qemu-arg=cp-vph-sync=on --qemu-arg=-machine --qemu-arg=cp-evr-diag-pulse=15"
        self.assertEqual(env, {"CP_MORE": toks, "A6700_REBIND_CP_ARGS": toks})
        self.assertEqual(notes, [])

    def test_caller_cp_more_is_merged_and_reported(self):
        env, notes = gr.machine_opt_env({"CP_MORE": "--foo", "A6700_REBIND_CP_ARGS": "--foo"}, ["a=1"], [])
        self.assertEqual(env["CP_MORE"], "--foo --qemu-arg=-machine --qemu-arg=a=1")
        self.assertEqual(env["A6700_REBIND_CP_ARGS"], "--foo --qemu-arg=-machine --qemu-arg=a=1")
        self.assertTrue(any("CP_MORE merged" in n for n in notes))

    def test_option_recorded_in_the_rung_is_passed_but_not_declared(self):
        rec = {"cp_args": ["--cores", "4", "--qemu-arg=-machine", "--qemu-arg=a=1"],
               "ap_args": ["--machine-opts", "x=on,z=1"]}
        env, notes = gr.machine_opt_env({}, ["a=1", "b=2"], ["x=on", "y=2"], recorded=rec)
        self.assertEqual(env["CP_MORE"], "--qemu-arg=-machine --qemu-arg=a=1 --qemu-arg=-machine --qemu-arg=b=2")
        self.assertEqual(env["A6700_REBIND_CP_ARGS"], "--qemu-arg=-machine --qemu-arg=b=2")
        self.assertEqual(env["AP_STANDINS"], "x=on,y=2")
        self.assertEqual(env["A6700_REBIND_AP_OPTS"], "y=2")
        self.assertEqual(len(notes), 2)
        env, _ = gr.machine_opt_env({}, ["a=1"], [], recorded=rec)
        self.assertNotIn("A6700_REBIND_CP_ARGS", env)

    def test_ap_opts_go_to_standins_and_rebind(self):
        env, _ = gr.machine_opt_env({"AP_STANDINS": "cp-front-key=on"}, [], ["x=on", "y=2"])
        self.assertEqual(env["AP_STANDINS"], "cp-front-key=on,x=on,y=2")
        self.assertEqual(env["A6700_REBIND_AP_OPTS"], "x=on,y=2")

    def test_sd_card_inputs(self):
        # E9783: --sd-card sets A6700_SD (AP runner overlay + drive) and adds the AP machine options.
        # E9789: it also returns the CP front media contract option (caller dedupes).
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            fixture = Path(d) / "card.raw"
            fixture.write_bytes(b"\x00" * 16)
            env, add, cp_add, notes = gr.sd_card_inputs(str(fixture), [])
            self.assertEqual(env, {"A6700_SD": str(fixture.resolve())})
            self.assertEqual(add, ["sd-slot=on", "sd-card-detect=on"])
            self.assertEqual(cp_add, [f"cp-front-media={gr.SD_FRONT_MEDIA_MS}"])
            self.assertTrue(any("A6700_SD=" in n for n in notes))
            self.assertTrue(any("cp-front-media" in n for n in notes))
            # options the caller already gave are not duplicated
            env, add, _, _ = gr.sd_card_inputs(str(fixture), ["sd-card-detect=on", "x=1"])
            self.assertEqual(add, ["sd-slot=on"])
            # no --sd-card: nothing
            self.assertEqual(gr.sd_card_inputs(None, []), ({}, [], [], []))
            # a missing fixture is a named error
            with self.assertRaises(gr.GateRunError):
                gr.sd_card_inputs(str(Path(d) / "missing.raw"), [])

    def test_bad_and_duplicate_opts_rejected(self):
        for bad in (["noval"], ["a=1,b=2"], ["a=1", "a=2"]):
            with self.assertRaises(gr.GateRunError):
                gr.check_opts(bad, "--cp-opt")

    def test_missing_option_detection(self):
        cp = ["/b/qemu-system-aarch64", "-M", "sony-a6700-cp,cp-image=x,cp-vph-sync=off",
              "-machine", "cp-vph-sync=on", "-machine", "cp-evr-diag-pulse=15"]
        self.assertEqual(gr.qemu_side(cp), "cp")
        self.assertEqual(gr.missing_opts(cp, ["cp-vph-sync=on", "cp-evr-diag-pulse=15"]), [])
        self.assertEqual(gr.missing_opts(cp, ["cp-evr-diag-pulse=16", "cp-nope=on"]),
                         ["cp-evr-diag-pulse=16", "cp-nope=on"])
        ap = ["qemu-system-aarch64", "-M", "sony-a6700,cp-stub=on,x=on", "-machine", "x=off"]
        self.assertEqual(gr.qemu_side(ap), "ap")
        self.assertEqual(gr.missing_opts(ap, ["x=on"]), ["x=on"])     # a later -machine wins
        self.assertIsNone(gr.qemu_side(["python", "-M", "sony-a6700"]))

    def test_new_gate_file_refuses_existing(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "g.txt"
            gr.new_gate_file(path, "A abs 1000\n")
            with self.assertRaises(gr.GateRunError):
                gr.new_gate_file(path, "B abs 2000\n")
            self.assertEqual(path.read_text(encoding="utf-8"), "A abs 1000\n")


class EarlyStopTests(unittest.TestCase):
    """P-003 item 1: label selection, incremental HIT reading, stop request, control (F-041)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _gf(self, comp, text):
        path = self.base / f"{comp}.txt"
        path.write_text(text, encoding="utf-8")
        return gr.load_gate_file(path, comp)

    def test_until_labels_adds_control_and_checks_names(self):
        files = {"cp": self._gf("cp", "C1 abs 1000\nCTL abs 2000\n"), "ap": self._gf("ap", "A1 abs 3000\n")}
        self.assertEqual(gr.until_labels("A1, C1", None, "CTL", files), ["A1", "C1", "CTL"])
        self.assertEqual(gr.until_labels(None, None, "CTL", files), [])
        self.assertEqual(gr.until_labels("A1", "C1", "CTL", files), ["A1", "C1"])   # explicit control wins
        with self.assertRaises(gr.GateRunError):
            gr.until_labels("NOPE", None, "CTL", files)
        with self.assertRaises(gr.GateRunError):
            gr.until_labels("A1", None, None, files)          # no control at all
        with self.assertRaises(gr.GateRunError):
            gr.until_labels("A1", None, "CTL", {})            # no gates

    def test_add_control_generates_file_or_reuses_gate(self):
        preset = {"control": {"cp": "ctl_x abs 1e396c"}}
        files = {"cp": self._gf("cp", "C1 abs 1000"), "ap": self._gf("ap", "A1 abs 3000\n")}
        out = self.base / "gen.txt"
        label, note = gr.add_control(files, preset, out)
        self.assertEqual(label, "ctl_x")
        self.assertEqual(files["cp"].path, str(out))
        self.assertTrue(files["cp"].source_path.endswith("cp.txt"))
        self.assertTrue(files["cp"].text.endswith("C1 abs 1000\n# a6700_gate_run positive control (F-041; "
                                                  "--no-control leaves it out)\nctl_x abs 1e396c\n"))
        self.assertFalse(out.exists())                        # written at launch, not at plan time
        files = {"cp": self._gf("cp", "MINE abs 1e396d regs=r0\n"), "ap": self._gf("ap", "A1 abs 3000\n")}
        label, _ = gr.add_control(files, preset, out)
        self.assertEqual(label, "MINE")                       # same address (Thumb bit ignored): reused
        self.assertIsNone(files["cp"].text)

    def test_watcher_reads_appended_lines_and_partial_line(self):
        (self.base / "ap").mkdir()
        (self.base / "cp").mkdir()
        ap_log = self.base / "ap" / gr.GATE_LOG
        cp_log = self.base / "cp" / gr.GATE_LOG
        ap_log.write_text("HIT name=A1 hits=1 icount=5\n", encoding="utf-8")
        w = gr.HitWatcher(self.base, ["A1", "CTL"])
        self.assertFalse(w.poll(100))
        self.assertEqual(w.seen["A1"]["epoch_seen"], 100)
        with open(cp_log, "w", encoding="utf-8") as fh:
            fh.write("REGS name=CTL r0=1\nHIT name=CT")         # partial line: not yet a hit
        self.assertFalse(w.poll(101))
        with open(cp_log, "a", encoding="utf-8") as fh:
            fh.write("L hits=1 icount=9\n")
        self.assertTrue(w.poll(102))
        self.assertEqual(w.seen["CTL"], {"component": "cp", "epoch_seen": 102, "wall_unix": w.seen["CTL"]["wall_unix"]})
        stop = self.base / "run.stop"
        reason = gr.request_stop(stop, w, "CTL")
        self.assertEqual(reason, "until-hit: A1 hit; control CTL hit")
        self.assertEqual(stop.read_text(encoding="utf-8"), reason + "\n")
        with self.assertRaises(FileExistsError):
            gr.request_stop(stop, w, "CTL")                   # never rewritten

    def test_control_warning(self):
        summary = {"components": {"cp": {"rows": [{"label": "CTL", "hits": 0}]}}}
        self.assertIn("zero hits", gr.control_warnings(summary, "CTL")[0])
        summary["components"]["cp"]["rows"][0]["hits"] = 3
        self.assertEqual(gr.control_warnings(summary, "CTL"), [])
        self.assertEqual(gr.control_warnings(summary, None), [])


class RateAndStatusTests(unittest.TestCase):
    """P-004 R1 epoch rate and F-002/F-025 status classification."""

    def test_harness_points_and_rates(self):
        lines = ["[100.000] pair resume: both machines at epoch 32900 (...)",
                 "[100.500] bridge cp->ap: WRITE",
                 "[105.000] epoch 33000 boundary: skew 0 ns, rounds 0, boundary work 1.0 ms",
                 "[110.000] epoch 34000 boundary: skew 0 ns, rounds 0, boundary work 1.0 ms",
                 "[120.000] epoch 35000 boundary: skew 0 ns, rounds 0, boundary work 1.0 ms",
                 "[121.000] --stop-at-epoch 35100: co-sim ends at epoch 35100"]
        pts = gr.harness_points(lines)
        self.assertEqual([e for _, e in pts], [32900, 33000, 34000, 35000, 35100])
        rates = gr.epoch_rates(pts)
        self.assertEqual(rates["start"], 9.091)           # 32900 -> 34000 (nearest to 33900): 10 s / 1100
        self.assertEqual(rates["end"], 10.0)              # 34000 -> 35100: 11 s / 1100
        self.assertEqual(rates["overall"], round(21000 / 2200, 3))
        self.assertEqual((rates["first_epoch"], rates["last_epoch"]), (32900, 35100))
        self.assertIsNone(gr.epoch_rates(pts[:1]))

    def test_classify_status(self):
        c = gr.classify_status
        self.assertEqual(c(ended={"outcome": "answered"}, alive=False, last_epoch=1, target=9,
                           progress_age=1, hung_after=300), "answered")
        self.assertEqual(c(ended={"outcome": "crashed"}, alive=False, last_epoch=1, target=9,
                           progress_age=1, hung_after=300), "ended")
        self.assertEqual(c(ended=None, alive=True, last_epoch=5, target=9, progress_age=10,
                           hung_after=300), "running")
        self.assertEqual(c(ended=None, alive=True, last_epoch=5, target=9, progress_age=301,
                           hung_after=300), "hung")
        self.assertEqual(c(ended=None, alive=False, last_epoch=9, target=9, progress_age=1,
                           hung_after=300), "reached")
        self.assertEqual(c(ended=None, alive=False, last_epoch=5, target=9, progress_age=1,
                           hung_after=300), "ended")


class SpecTests(unittest.TestCase):
    """P-004 R2: typed run spec."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def _spec(self, text):
        path = self.base / "run.toml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_spec_maps_to_cli_destinations(self):
        path = self._spec('name = "x"\nrung = "e9590"\npreset = "e9590"\nepoch = 40000\n'
                          'cp_opts = ["a=on"]\nuntil_hit = ["L1", "L2"]\ncontrol = false\n'
                          '[gates]\ncp = "g/cp.txt"\nap = ' + json.dumps(str(self.base / "ap.txt")) + '\n')
        out, info = gr.load_spec(path)
        self.assertEqual(out["name"], "x")
        self.assertEqual(out["epoch"], 40000)
        self.assertEqual(out["cp_opt"], ["a=on"])
        self.assertEqual(out["until_hit"], "L1,L2")
        self.assertTrue(out["no_control"])
        self.assertEqual(Path(out["gates_cp"]), (self.base / "g" / "cp.txt").resolve())   # relative to the spec
        self.assertEqual(out["gates_ap"], str(self.base / "ap.txt"))
        self.assertEqual(len(info["sha256"]), 64)

    def test_spec_rejects_unknown_keys_and_types(self):
        for text in ('nmae = "x"\n', 'epoch = "60000"\n', 'cp_opts = "a=on"\n', '[gates]\nxp = "a"\n',
                     'epoch = true\n', 'name = = \n'):
            with self.assertRaises(gr.GateRunError, msg=text):
                gr.load_spec(self._spec(text))

    def test_cli_flags_win_over_spec(self):
        path = self._spec('name = "fromspec"\nrung = "nope"\npreset = "e9590"\n')
        seen = {}

        def fake_build(args, environ=None):
            seen.update(vars(args))
            raise gr.GateRunError("stop here")
        with mock.patch.object(gr, "build_plan", fake_build), contextlib.redirect_stderr(io.StringIO()):
            rc = gr.main(["--spec", str(path), "--name", "fromcli", "--dry-run"])
        self.assertEqual(rc, gr.EXIT_CODES["setup"])
        self.assertEqual((seen["name"], seen["rung"]), ("fromcli", "nope"))
        self.assertEqual(seen["spec_info"]["path"], str(path.resolve()))


class EarlyDeathTests(unittest.TestCase):
    """A started member that dies is classified at once (bug 2), not by the hung watchdog."""

    def test_roles(self):
        self.assertEqual(gr.process_role(["/b/qemu-system-aarch64", "-M", "sony-a6700-cp,cp-cores=4"]), "cp-qemu")
        self.assertEqual(gr.process_role(["/b/qemu-system-aarch64", "-M", "sony-a6700,ldec=on"]), "ap-qemu")
        self.assertEqual(gr.process_role(["py", "-m", "tools.research.a6700_link_harness", "rd"]), "harness")
        self.assertEqual(gr.process_role(["py", "-m", "tools.research.a6700_cp_run", "rd/cp"]), "cp-runner")
        self.assertEqual(gr.process_role(["py", "-m", "tools.research.a6700_run", "rd/ap"]), "ap-runner")
        self.assertIsNone(gr.process_role(["bash", "a6700_cosim.sh"]))

    def test_grace_and_orderly_end(self):
        gone = {11: ("cp-qemu", 100.0), 12: ("cp-runner", 100.5)}
        self.assertEqual(gr.early_death(gone, 101.0, orderly_end=False, grace_s=15.0), [])
        self.assertEqual(gr.early_death(gone, 115.2, orderly_end=False, grace_s=15.0), [(11, "cp-qemu")])
        self.assertEqual(gr.early_death(gone, 200.0, orderly_end=False, grace_s=15.0),
                         [(11, "cp-qemu"), (12, "cp-runner")])
        self.assertEqual(gr.early_death(gone, 200.0, orderly_end=True, grace_s=15.0), [])
        self.assertEqual(gr.early_death({}, 200.0, orderly_end=False), [])

    def test_death_report_enomem_is_transient(self):
        with tempfile.TemporaryDirectory() as tmp:
            rd = Path(tmp) / "gate-det-x"
            (rd / "cp").mkdir(parents=True)
            (rd / "cp" / "summary.json").write_text(json.dumps(
                {"exit_status": "error at 1.0 s wall: QEMU exited with status 1 without a runctl verdict"}))
            (rd / "cp" / "stderr.log").write_text(
                "line a\nqemu-system-aarch64: cannot read backup.bin: Failed to read from file: "
                "Cannot allocate memory\n")
            reason, transient = gr.death_report(rd, [(7, "cp-qemu")])
            self.assertTrue(transient)
            self.assertIn("cp-qemu pid 7", reason)
            self.assertIn("QEMU exited with status 1", reason)
            self.assertIn("Cannot allocate memory", reason)
            (rd / "cp" / "stderr.log").write_text("qemu-system-aarch64: guest abort\n")
            self.assertFalse(gr.death_report(rd, [(7, "cp-qemu")])[1])

    def test_orderly_end_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            rd = Path(tmp) / "gate-det-y"
            rd.mkdir()
            plan = SimpleNamespace(epoch=46000, stop_file=Path(tmp) / "gate-det-y.stop", run_dir=rd)
            paths = (Path(tmp) / "gate-det-y.out", rd / "harness.log")
            self.assertFalse(gr._orderly_end(plan, paths, 33000))
            self.assertTrue(gr._orderly_end(plan, paths, 46000))
            (rd / "harness.log").write_text("x\nharness verdict: reached (stop epoch)\n")
            self.assertTrue(gr._orderly_end(plan, paths, 33000))

    def test_set_aside_keeps_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            rd = Path(tmp) / "gate-det-z"
            (rd / "cp").mkdir(parents=True)
            Path(tmp, "gate-det-z.out").write_text("o")
            moved = gr._set_aside(SimpleNamespace(run_dir=rd), 1)
            self.assertFalse(rd.exists())
            self.assertTrue(Path(tmp, "gate-det-z.start1", "cp").is_dir())
            self.assertTrue(Path(tmp, "gate-det-z.out.start1").is_file())
            self.assertEqual(len(moved), 2)


class DoorbellCountersTests(unittest.TestCase):
    """F-149: exact exit counters are read from the AP model log tail."""

    def test_counters_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "ap").mkdir()
            (Path(tmp) / "ap" / "model.log").write_text(
                "noise\na6700-cp: bell pulse P17.4 (n 1)\n"
                "a6700-cp-counters: pulses 250 raises 130 latched 4 reraised 3 latch_clear 1 "
                "bell_in 385 bell_out 7 bell_out_dropped 0 (pulses: this process only)\n",
                encoding="utf-8")
            got = gr.doorbell_counters(Path(tmp))["doorbell_counters"]
            self.assertEqual((got["pulses"], got["raises"], got["bell_in"], got["bell_out_dropped"]),
                             (250, 130, 385, 0))
            self.assertEqual(gr.doorbell_counters(Path(tmp) / "none"), {})


class TimebaseModeReportTests(unittest.TestCase):
    """F-152: the report names the barrier mode that produced the samples."""

    def _report(self, **extra):
        out = io.StringIO()
        gr.print_report({"outcome": "summary", "components": {}, **extra}, out=out)
        return out.getvalue()

    def test_mode_line(self):
        self.assertIn("machine barrier ON (holds 3, skipped 9)",
                      self._report(machine_barrier_stats={"holds": 3, "skipped": 9}))
        self.assertIn("machine barrier off", self._report(machine_barrier_stats=None))
        self.assertNotIn("timebase mode", self._report())

    def test_reached_never_hides_a_failing_harness_verdict(self):
        """F-160: run f085-r2 was ``reached`` with receipt verdict ``fail`` (47 time base rows)."""
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp) / "r"
            run.mkdir()
            (run / "harness.json").write_text(json.dumps({
                "verdict": "fail", "run_verdict": {"name": "reached", "exit_code": 0},
                "failures": ["timebase: epoch 80035: boundary missed", "timebase: epoch 80043: x"]}))
            hv = gr.harness_verdict_block(run)
            self.assertEqual((hv["harness_receipt_verdict"], hv["harness_failure_count"]), ("fail", 2))
            out = io.StringIO()
            gr.print_report({"outcome": "reached", "components": {}, **hv}, out=out)
            self.assertIn("reached (HARNESS VERDICT FAIL, 2 failures)", out.getvalue())
            self.assertIn("harness failure: timebase: epoch 80035", out.getvalue())
        clean = io.StringIO()
        gr.print_report({"outcome": "reached", "components": {}, "harness_receipt_verdict": "pass",
                         "harness_failure_count": 0,
                         "layout_sidecar": [{"tag": "t", "status": "none", "reason": "run is not clean"}]},
                        out=clean)
        self.assertNotIn("HARNESS VERDICT", clean.getvalue())
        self.assertIn("layout sidecar none: rung t - run is not clean", clean.getvalue())


class PlanTimeOptionTests(unittest.TestCase):
    """F-224 preflight, F-217 --qemu-arg, F-211 --send, F-220 --find-option."""

    def test_exclusive_options_refused(self):
        probs = gr.machine_opt_preflight(["cp-front-key=on"], ["cp-peer=on"], None)
        self.assertEqual(len(probs), 1)
        self.assertIn("mutually exclusive", probs[0])
        self.assertEqual(gr.machine_opt_preflight(["cp-front-key=off"], ["cp-peer=on"], None), [])

    def test_missing_property_names_its_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            qbin = Path(tmp) / "qemu"
            qbin.write_bytes(b"x\0sony-a6700\0cp-stub\0y")
            probs = gr.machine_opt_preflight(["cp-front-media=16000", "cp-stub=on"], [], qbin,
                                             {"cp-front-media": "--sd-card"})
            self.assertEqual(len(probs), 1)
            self.assertIn("cp-front-media (added by --sd-card)", probs[0])
            other = Path(tmp) / "notqemu"
            other.write_bytes(b"nothing")
            self.assertEqual(gr.machine_opt_preflight(["zzz=1"], [], other), [])   # not an a6700 build: no claim

    def test_qemu_arg_env(self):
        env, notes = gr.qemu_arg_env({"CP_MORE": "--a"}, ["cp:-drive", "cp:if=sd,file=x", "ap:-S"])
        self.assertEqual(env["CP_MORE"], "--a --qemu-arg=-drive --qemu-arg=if=sd,file=x")
        self.assertEqual(env["A6700_REBIND_CP_ARGS"], "--qemu-arg=-drive --qemu-arg=if=sd,file=x")
        self.assertEqual(env["AP_MORE"], "--qemu-arg=-S")
        for bad in ("x:-S", "cp:", "cp:-machine", "cp:a b"):
            with self.assertRaises(gr.GateRunError):
                gr.qemu_arg_env({}, [bad])

    def test_send_goes_into_the_plugin_argument(self):
        env = {"AP_MORE": "--trace-plugin=/p.so,out=/o,side=ap,mem=off"}
        out, _ = gr.add_send_entries(env, ["ap:0xffffffc0001234"])
        self.assertEqual(out["AP_MORE"], "--trace-plugin=/p.so,out=/o,side=ap,send=ffffffc0001234,mem=off")
        with self.assertRaises(gr.GateRunError):
            gr.add_send_entries(env, ["cp:1234"])         # no cp trace plugin
        with self.assertRaises(gr.GateRunError):
            gr.add_send_entries(env, ["ap:1D0"])          # not a lowercase hex token

    def test_find_option(self):
        hits = gr.find_option("cp-camv-sync")
        self.assertTrue(any(h.startswith("e9772-head: passes cp-camv-sync=on") for h in hits))

if __name__ == "__main__":
    unittest.main()


class SaveArgsTests(unittest.TestCase):
    """F-067: rolling pair-save flags map onto the harness flags, incomplete sets are refused."""

    def _a(self, **kw):
        base = dict(save_tag=None, save_from=None, save_every=None, save_keep=None, epoch=60000)
        base.update(kw)
        return SimpleNamespace(**base)

    def test_mapping(self):
        self.assertEqual(gr.save_args(self._a()), [])
        self.assertEqual(gr.save_args(self._a(save_tag="p3", save_from=35000, save_every=5000, save_keep=6)),
                         ["--pair-save", "p3", "--snapshot-at-epoch", "35000", "--pair-save-every", "5000",
                          "--pair-keep", "6"])
        self.assertEqual(gr.save_args(self._a(save_tag="p3", save_from=35000)),
                         ["--pair-save", "p3", "--snapshot-at-epoch", "35000"])

    def test_refusals(self):
        for kw in (dict(save_from=35000), dict(save_tag="p3"),
                   dict(save_tag="p3", save_from=35000, save_every=5000),
                   dict(save_tag="p3", save_from=70000), dict(save_tag="a b", save_from=1)):
            with self.assertRaises(gr.GateRunError):
                gr.save_args(self._a(**kw))


class MachineBarrierArgTests(unittest.TestCase):
    setUp = PlanTests.setUp
    tearDown = PlanTests.tearDown

    def test_flag_refused_for_binary_without_barrier(self):
        # F-094: the binary is checked before launch (dry run included).
        self.args.machine_barrier = True
        with self.assertRaises(gr.GateRunError) as ctx:
            gr.build_plan(self.args, environ=self.env)
        self.assertIn("timebase-barrier", str(ctx.exception))
        old = self.base / "old-qemu"
        old.write_bytes(b"x" * 10)
        (self.qbin_dir / "qemu-system-aarch64").write_bytes(b"\0" * 5 + gr.BARRIER_MARKER + b"\0")
        self.args.qbin = str(old)
        with self.assertRaises(gr.GateRunError) as ctx:
            gr.build_plan(self.args, environ=self.env)
        self.assertIn("--qbin " + str(self.qbin_dir / "qemu-system-aarch64"), str(ctx.exception))

    def test_flag_passes_through_and_refuses_saves(self):
        self.args.machine_barrier = True
        (self.qbin_dir / "qemu-system-aarch64").write_bytes(gr.BARRIER_MARKER)
        plan = gr.build_plan(self.args, environ=self.env)
        self.assertEqual(plan.argv[-1], "--machine-barrier")
        self.args.save_tag, self.args.save_from = "p", 40000
        with self.assertRaises(gr.GateRunError):
            gr.build_plan(self.args, environ=self.env)

    def test_progress_reads_barrier_logs(self):
        run = self.base / "r"
        run.mkdir()
        (run / gr.TIMEBASE).write_text('{"epoch": 33000}\n', encoding="utf-8")
        (run / "barrier-ap.log").write_text("33050 1 2\n33051 1", encoding="utf-8")
        self.assertEqual(gr.read_progress(run), 33050)


def _elf64(payload: bytes, vaddr: int, file_off: int = 0x100) -> bytes:
    """Minimal little-endian ELF64 with one PT_LOAD mapping ``payload`` at ``vaddr``."""
    import struct
    hdr = bytearray(0x40)
    hdr[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<Q", hdr, 0x20, 0x40)
    struct.pack_into("<HH", hdr, 0x36, 56, 1)
    ph = struct.pack("<IIQQQQQQ", 1, 5, file_off, vaddr, vaddr, len(payload), len(payload), 0x1000)
    body = bytes(hdr) + ph
    return body + b"\0" * (file_off - len(body)) + payload


class RelGateLineTests(unittest.TestCase):
    def test_line_from_elf_va_is_valid_and_reports_duplicates(self):
        payload = bytes(range(64)) + bytes(range(16))
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / "libx.so"
            lib.write_bytes(_elf64(payload, 0x6000))
            line, warns = gr.rel_gate_line(lib, "0x6010", "G_X")
            self.assertTrue(line.startswith("G_X rel 6010 " + bytes(range(16, 32)).hex()))
            self.assertEqual(warns, [])
            self.assertEqual(_errs(line.split("#")[0]), [])
            _, warns = gr.rel_gate_line(lib, "6000", "G_DUP")
            self.assertIn("2 times", warns[0])
            with self.assertRaises(gr.GateRunError):
                gr.rel_gate_line(lib, "6048", "G_SHORT")   # runs past the segment end
            with self.assertRaises(gr.GateRunError):
                gr.rel_gate_line(lib, "9000", "G_OUT")

    def test_signature_past_segment_end_is_rejected_even_with_file_bytes_after(self):
        payload = bytes(range(64))
        with tempfile.TemporaryDirectory() as tmp:
            lib = Path(tmp) / "liby.so"
            lib.write_bytes(_elf64(payload, 0x6000) + bytes(range(100, 164)))   # trailing non-segment bytes
            with self.assertRaisesRegex(gr.GateRunError, "past the end of its PT_LOAD segment"):
                gr.rel_gate_line(lib, "6038", "G_TAIL")
            line, _ = gr.rel_gate_line(lib, "6030", "G_FIT")
            self.assertIn(bytes(range(0x30, 0x40)).hex(), line)


class ModuleKeyTests(unittest.TestCase):
    """F-088: mod= on rel gates is checked against the rootfs and stripped for the plugin."""

    def test_mod_checked_and_stripped(self):
        payload = bytes(range(0x20, 0x60))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rootfs"
            (root / "lib").mkdir(parents=True)
            (root / "lib" / "libosal_uipc.so").write_bytes(_elf64(payload, 0x6400))
            gates = Path(tmp) / "g.txt"
            sig = bytes(range(0x38, 0x48)).hex()                     # ELF VA 0x6418
            gates.write_text(f"SND rel 6418 {sig} mod=libosal_uipc.so regs=x0  # keep\n", encoding="utf-8")
            gf = {"ap": gr.load_gate_file(gates, "AP")}
            self.assertEqual(gf["ap"].gates[0].module, "libosal_uipc.so")
            stem = Path(tmp) / "e1-x"
            env = {"A6700_ROOTFS": str(root)}
            notes = gr.check_modules(gf, stem, env)
            self.assertEqual(len(notes), 1)
            self.assertNotIn("mod=", gf["ap"].text)
            self.assertIn("# keep", gf["ap"].text)
            self.assertEqual(gf["ap"].source_path, str(gates.resolve()))
            self.assertTrue(gf["ap"].path.endswith("e1-x.ap_gates.txt"))
            gates.write_text(f"SND rel 6420 {sig} mod=libosal_uipc.so\n", encoding="utf-8")
            with self.assertRaisesRegex(gr.GateRunError, "not at ELF VA 0x6420"):
                gr.check_modules({"ap": gr.load_gate_file(gates, "AP")}, stem, env)
            gates.write_text(f"SND abs 6420 mod=libosal_uipc.so\n", encoding="utf-8")
            with self.assertRaisesRegex(gr.GateRunError, "abs gates have none"):
                gr.load_gate_file(gates, "AP")

    def test_mod_kept_for_a_plugin_that_knows_it(self):
        payload = bytes(range(0x20, 0x60))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "rootfs"
            (root / "lib").mkdir(parents=True)
            (root / "lib" / "liba.so").write_bytes(_elf64(payload, 0x6400))
            gates = Path(tmp) / "g.txt"
            gates.write_text(f"G rel 6418 {bytes(range(0x38, 0x48)).hex()} mod=liba.so\n", encoding="utf-8")
            plugin = Path(tmp) / "libpc_gate_trace.so"
            plugin.write_bytes(b"\0ELF..." + gr.MOD_KEY_MARKER + b"\0")
            gf = {"ap": gr.load_gate_file(gates, "AP")}
            gr.check_modules(gf, Path(tmp) / "e1-y", {"A6700_ROOTFS": str(root)}, plugin)
            self.assertIsNone(gf["ap"].text)                      # passed through unchanged
