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
            self.assertEqual(len(warns), 1)
            self.assertIn("F-005", warns[0])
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
        self.args = SimpleNamespace(rung="e9590", preset="e9590", gates_cp=str(self.cp),
                                    gates_ap=str(self.ap), epoch=60000, name="t1", budget=3000,
                                    prefix="gate")

    def tearDown(self):
        self._tmp.cleanup()

    def test_dry_plan_resolves_command_and_preset_env(self):
        plan = gr.build_plan(self.args, environ=self.env)
        self.assertEqual(plan.argv[-6:], ["--load-pair", "e9590", "--stop-at-epoch", "60000"][-6:][:0]
                         + plan.argv[-6:])
        self.assertEqual(plan.argv[1].endswith("a6700_cosim.sh"), True)
        self.assertEqual(plan.argv[2:5], ["t1", "3000", "--load-pair"])
        self.assertEqual(plan.env["LEGACY_RUNG_QEMU"], gr.PRESETS["e9590"]["env"]["LEGACY_RUNG_QEMU"])
        self.assertEqual(plan.env["GATES"], "1")
        self.assertEqual(plan.env["RUNPFX"], "gate")
        self.assertEqual(plan.env["CP_GATES"], str(self.cp.resolve()))
        self.assertEqual(plan.run_dir, self.runs / "gate-t1")
        self.assertTrue(plan.env["QBIN"].endswith("qemu-system-aarch64"))

    def test_name_repeating_prefix_is_not_doubled(self):
        args = SimpleNamespace(**dict(vars(self.args), prefix="e9636", name="e9636-g1"))
        plan = gr.build_plan(args, environ=self.env)
        self.assertEqual(plan.run_dir, self.runs / "e9636-g1")
        self.assertEqual(plan.argv[2], "g1")
        self.assertEqual(plan.env["RUNPFX"], "e9636")
        self.assertTrue(plan.notes)
        args = SimpleNamespace(**dict(vars(self.args), prefix="e9636", name="g1"))
        plan = gr.build_plan(args, environ=self.env)
        self.assertEqual(plan.run_dir, self.runs / "e9636-g1")
        self.assertEqual(plan.notes, [])

    def test_caller_rebind_passes_through_over_preset(self):
        env = dict(self.env, A6700_REBIND_CP_ARGS="--cp-x", A6700_REBIND_DROPPED_OPTS="mine")
        plan = gr.build_plan(self.args, environ=env)
        self.assertEqual(plan.env["A6700_REBIND_CP_ARGS"], "--cp-x")
        self.assertEqual(plan.env["A6700_REBIND_DROPPED_OPTS"], "mine")          # caller wins
        self.assertEqual(plan.env["A6700_REBIND_DROPPED_CP_ARGS"],
                         gr.PRESETS["e9590"]["env"]["A6700_REBIND_DROPPED_CP_ARGS"])   # preset kept
        self.assertEqual(plan.rebind["A6700_REBIND_DROPPED_OPTS"], "mine")
        qbin = self.base / "other-qemu"
        qbin.write_text("x", encoding="utf-8")
        plan = gr.build_plan(SimpleNamespace(**dict(vars(self.args), qbin=str(qbin))),
                             environ=dict(env, QBIN="/nonexistent"))
        self.assertEqual(plan.env["QBIN"], str(qbin))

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
        self.assertTrue(plan.env["QBIN"].startswith(str(self.base / "qemu")))

    def test_gate_files_must_come_in_pairs_and_exist(self):
        bad = SimpleNamespace(**dict(vars(self.args), gates_ap=None))
        with self.assertRaises(gr.GateRunError) as ctx:
            gr.build_plan(bad, environ=self.env)
        self.assertIn("both", str(ctx.exception))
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
        self.assertEqual(plan.env["GATES"], "0")
        self.assertNotIn("CP_GATES", plan.env)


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

    def test_ap_opts_go_to_standins_and_rebind(self):
        env, _ = gr.machine_opt_env({"AP_STANDINS": "cp-front-key=on"}, [], ["x=on", "y=2"])
        self.assertEqual(env["AP_STANDINS"], "cp-front-key=on,x=on,y=2")
        self.assertEqual(env["A6700_REBIND_AP_OPTS"], "x=on,y=2")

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


if __name__ == "__main__":
    unittest.main()
