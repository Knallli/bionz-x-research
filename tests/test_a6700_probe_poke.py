"""Hermetic tests for the Rec 4 probe fences: a6700_probe_poke, probe_fence and the tools that must refuse or
flag a probe run (a6700_gate_run, a6700_verdict, a6700_cosim_snapshot, a6700_link_harness, a6700_layout,
claim_coverage, knowledge_map, the runners). Constructed fixtures only; no QEMU, no host paths."""
import argparse
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools.research import a6700_gate_run as gr
from tools.research import a6700_probe_poke as pp
from tools.research import a6700_verdict as verdict
from tools.research import a6700_cosim_snapshot as cosnap
from tools.research import a6700_layout as layout
from tools.research import claim_coverage
from tools.research import probe_fence

POKES = """\
# clear the readiness word at the next execute
side=cp at=E9630_HELP hit=3 mem=r4+0x4@+0x30:4=00000000 ptr=4 name=clear_ready
side=cp at=0x1e396c hit=1 mem=0x1000:2=beef
"""


class ParseTests(unittest.TestCase):
    VAS = {"cp": {"E9630_HELP": 0x6BB1FC}}

    def test_good_file(self):
        pokes, errs = pp.parse_poke_text(POKES, self.VAS)
        self.assertEqual(errs, [])
        self.assertEqual(pokes[0].plugin_line(),
                         "clear_ready abs 6bb1fc hit=3 mem=r4+0x4@+0x30:4=00000000 ptr=4")
        self.assertEqual(pokes[1].plugin_line(), "poke2 abs 1e396c hit=1 mem=0x1000:2=beef")

    def test_refusals(self):
        bad = {
            "side=cp at=E9630_HELP mem=0x10:1=00": "hit=N",
            "side=xx at=0x10 hit=1 mem=0x10:1=00": "side=",
            "side=cp at=NOPE hit=1 mem=0x10:1=00": "not an abs gate label",
            "side=cp at=0x10 hit=1 mem=0x10:2=00": "data has 1 byte",
            "side=cp at=0x10 hit=1 mem=r4@+0x30:4=00000000": "need ptr=4",
            "side=ap at=0x10 hit=1 reg=pc=0": "program counter",
            "side=cp at=0x10 hit=1 reg=r0=1": "not supported on the CP",
            "side=cp at=0x10 hit=1 reg=r0=1 mem=0x10:1=00": "exactly one",
            "side=cp at=0x10 hit=1 mem=0x10:1=00 bogus=1": "unknown key",
        }
        for line, want in bad.items():
            _, errs = pp.parse_poke_text(line, self.VAS)
            self.assertTrue(any(want in e for e in errs), (line, errs))

    def test_poke_log_parse(self):
        log = ["PROBE run=gate-probe-x pokes=1 stamp=A6700-PROBE-RUN",
               "POKESTEP name=a step=0 at=0x1004 ptr=0x2000",
               "POKE name=a at=0x10 hit=3 vcpu=0 pc=0x10 icount=500 kind=mem addr=0x2030 len=4 old=01000000 "
               "new=00000000 readback=00000000 ok=1",
               "POKEEXIT applied=1 pokes=1 total_icount=900"]
        parsed = pp.parse_poke_log(log)
        self.assertEqual(parsed["pokes"][0]["old"], "01000000")
        self.assertEqual(parsed["exit"]["applied"], "1")
        self.assertEqual(parsed["steps"][0]["ptr"], "0x2000")


class FenceModuleTests(unittest.TestCase):
    def test_names_and_markers(self):
        self.assertTrue(probe_fence.is_probe_name("gate-probe-smoke-1"))
        self.assertTrue(probe_fence.is_probe_name("/x/runs/probe-a/cp"))
        self.assertFalse(probe_fence.is_probe_name("e9630-g6"))
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / "e9999-plain"
            (run / "cp").mkdir(parents=True)
            self.assertFalse(probe_fence.is_probe_run(run / "cp"))
            Path(str(run) + ".PROBE").write_text("{}", encoding="utf-8")
            self.assertTrue(probe_fence.is_probe_run(run / "cp" / "summary.json"))
            with self.assertRaises(probe_fence.ProbeFenceError):
                probe_fence.refuse_probe(run, "test")

    def test_claim_form(self):
        self.assertTrue(probe_fence.claim_allowed("Forcing [[fb+4]+0x30] to 0 is not sufficient to release 0x0119"))
        self.assertFalse(probe_fence.claim_allowed("The DevPanel releases 0x0119 after the readiness clear"))


class GateRunFenceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        (self.base / "pairs" / "e9590").mkdir(parents=True)
        (self.base / "pairs" / "e9590" / "pair.manifest.json").write_text("{}", encoding="utf-8")
        qdir = self.base / "qemu" / "bins" / "mtgst-e9607eq-fed95516"
        qdir.mkdir(parents=True)
        (qdir / "qemu-system-aarch64").write_text("x", encoding="utf-8")
        (self.base / "emmc.img").write_text("x", encoding="utf-8")
        self.runs = self.base / "runs"
        self.cp = self.base / "cp.txt"
        self.cp.write_text("E9630_HELP abs 6bb1fc regs=r0\n", encoding="utf-8")
        plugin = self.base / "plugins" / "libpc_gate_trace.so"
        plugin.parent.mkdir()
        plugin.write_text("x", encoding="utf-8")
        (plugin.parent / pp.PLUGIN_NAME).write_text("probe", encoding="utf-8")
        self.pokes = self.base / "pokes.txt"
        self.pokes.write_text(POKES, encoding="utf-8")
        self.env = {"A6700_PAIR_ROOT": str(self.base / "pairs"), "A6700_EMMC": str(self.base / "emmc.img"),
                    "A6700_QEMU_BUILD": str(self.base / "qemu"), "A6700_RUNS": str(self.runs),
                    "A6700_GATE_PLUGIN": str(plugin), "PATH": "/usr/bin"}
        self.args = SimpleNamespace(rung="e9590", preset="e9590", cp_backup="6cB", gates_cp=str(self.cp), gates_ap=None,
                                    epoch=33000, name="probe-t1", budget=3000, prefix="gate",
                                    probe_poke=str(self.pokes), no_control=True)

    def tearDown(self):
        self._tmp.cleanup()

    def _plan(self, **kw):
        return gr.build_plan(SimpleNamespace(**dict(vars(self.args), **kw)), environ=self.env)

    def test_probe_plan_loads_plugin_on_cp_only(self):
        plan = self._plan()
        self.assertEqual(plan.run_dir.name, "gate-probe-t1")
        cp_more = plan.run_spec["cp_more"]
        self.assertIn("--qemu-arg=-plugin", cp_more)
        self.assertIn("libprobe_poke.so,pokes=", cp_more)
        self.assertIn("run=gate-probe-t1", cp_more)
        self.assertEqual(plan.run_spec["ap_more"], "")
        gr.write_launch_files(plan)
        marker = json.loads(plan.probe.marker.read_text(encoding="utf-8"))
        self.assertTrue(marker["probe"])
        self.assertEqual(marker["stamp"], probe_fence.PROBE_STAMP)
        self.assertEqual(len(marker["pokes"]), 2)
        text = plan.probe.files["cp"].read_text(encoding="utf-8")
        self.assertIn("clear_ready abs 6bb1fc hit=3", text)

    def test_name_must_start_with_probe(self):
        with self.assertRaisesRegex(gr.GateRunError, "probe-"):
            self._plan(name="t1")

    def test_saves_refused(self):
        with self.assertRaisesRegex(gr.GateRunError, "refuses pair saves"):
            self._plan(save_tag="x1", save_from=32950, save_every=None, save_keep=None)

    def test_plugin_never_on_non_probe_run(self):
        env = dict(self.env, CP_MORE="--qemu-arg=-plugin --qemu-arg=/p/libprobe_poke.so,pokes=x")
        with self.assertRaisesRegex(gr.GateRunError, "FENCE"):
            gr.build_plan(SimpleNamespace(**dict(vars(self.args), probe_poke=None, name="t1")), environ=env)

    def test_bad_poke_file_refused(self):
        self.pokes.write_text("side=cp at=NOPE hit=1 mem=0x10:1=00\n", encoding="utf-8")
        with self.assertRaisesRegex(gr.GateRunError, "poke file rejected"):
            self._plan()

    def test_receipt_propagates_marker(self):
        plan = self._plan()
        gr.write_launch_files(plan)
        (plan.run_dir / "cp").mkdir(parents=True)
        plan.probe.logs["cp"].write_text(
            "PROBE run=gate-probe-t1 pokes=2 stamp=A6700-PROBE-RUN\n"
            "POKE name=clear_ready at=0x6bb1fc hit=3 vcpu=0 pc=0x6bb1fc icount=10 kind=mem addr=0x2030 len=4 "
            "old=01000000 new=00000000 readback=00000000 ok=1\nPOKEEXIT applied=1 pokes=2 total_icount=20\n",
            encoding="utf-8")
        block = gr.probe_block(plan.run_dir)
        self.assertTrue(block["probe"])
        rec = block["probe_receipt"]
        self.assertEqual(rec["applied"][0]["old"], "01000000")
        self.assertEqual(rec["not_applied"], ["poke2"])
        self.assertTrue((plan.run_dir / probe_fence.PROBE_MARKER).is_file())
        self.assertTrue(probe_fence.is_probe_run(plan.run_dir / "cp" / "summary.json"))
        self.assertIn("PROBE RUN", "\n".join(pp.report_lines(rec)))
        self.assertEqual(gr.probe_block(self.base), {})


class EnsureReadyTests(unittest.TestCase):
    def test_missing_inputs_named(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(pp.ProbeError, "pair rung 'e1' missing.*A6700_PAIR_ROOT"):
                pp.ensure_ready({}, pair_root=Path(d), rung="e1")
            with self.assertRaisesRegex(pp.ProbeError, "build_qemu.sh.*A6700_QEMU_TREE"):
                pp.ensure_ready({"PATH": "/usr/bin"}, qbin=Path(d) / "qemu-system-aarch64")
            with self.assertRaisesRegex(pp.ProbeError, "not a QEMU tree"):
                pp.ensure_ready({pp.TREE_ENV: d})

    def test_tree_from_bin_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            tree = root / "q11" / "qemu-11.1.4"
            (tree / "include" / "plugins").mkdir(parents=True)
            (tree / "include" / "plugins" / "qemu-plugin.h").write_text("#define QEMU_PLUGIN_VERSION 7\n")
            bindir = root / "bins" / "x-12345678"
            bindir.mkdir(parents=True)
            qbin = bindir / "qemu-system-aarch64"
            qbin.write_text("")
            self.assertIsNone(pp.tree_from_bin_manifest(qbin))
            (bindir / pp.BIN_MANIFEST).write_text(json.dumps({"tree": "q11/qemu-11.1.4"}))
            self.assertEqual(pp.find_tree({}, qbin), tree.resolve())
            (bindir / pp.BIN_MANIFEST).write_text(json.dumps({"tree": "gone"}))
            with self.assertRaisesRegex(pp.ProbeError, "names tree 'gone'"):
                pp.find_tree({}, qbin)

    def test_tree_from_preset_or_build_record_without_manifest(self):
        """F-126: a binary frozen before tree.json resolves its tree from the preset or the build record,
        only when that tree's build/qemu-system-aarch64 is the same binary."""
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            bindir = root / "bins" / "mb-0123abc-1075b4b1"
            bindir.mkdir(parents=True)
            qbin = bindir / "qemu-system-aarch64"
            qbin.write_bytes(b"binary-A")

            def mk(rel, content):
                t = root / rel
                (t / "include" / "plugins").mkdir(parents=True)
                (t / "include" / "plugins" / "qemu-plugin.h").write_text("#define QEMU_PLUGIN_VERSION 7\n")
                (t / "build").mkdir()
                (t / "build" / "qemu-system-aarch64").write_bytes(content)
                return t

            other = mk("elsewhere/qemu-11.1.4", b"binary-B")
            with self.assertRaisesRegex(pp.ProbeError, "no preset tree or build record"):
                pp.find_tree({}, qbin, "elsewhere/qemu-11.1.4")
            rec = mk("mb-0123abc/tree/qemu-11.1.4", b"binary-A")
            self.assertEqual(pp.find_tree({}, qbin), rec.resolve())
            self.assertEqual(pp.find_tree({}, qbin, "elsewhere/qemu-11.1.4"), rec.resolve())
            (other / "build" / "qemu-system-aarch64").write_bytes(b"binary-A")
            self.assertEqual(pp.find_tree({}, qbin, "elsewhere/qemu-11.1.4"), other.resolve())

    def test_env_plugin_wins(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / pp.PLUGIN_NAME
            p.write_text("x", encoding="utf-8")
            self.assertEqual(pp.ensure_ready({pp.PLUGIN_ENV: str(p)}), p)


class DownstreamFenceTests(unittest.TestCase):
    def test_verdict_stamps_and_refuses(self):
        summary = {"command": ["qemu", "-plugin", "/b/libprobe_poke.so,pokes=x"]}
        v = {"name": "reached", "exit_code": 0, "source": "runctl"}
        out = verdict.summary_v2(summary, v)
        self.assertTrue(out["probe"])
        with self.assertRaises(probe_fence.ProbeFenceError):
            verdict.same_result(out["run_verdict"], {"name": "reached"})
        plain = verdict.summary_v2({"command": ["qemu"]}, v)
        self.assertNotIn("probe", plain)
        self.assertTrue(verdict.same_result(plain["run_verdict"], plain["run_verdict"]))

    def test_identity_drops_probe_plugin_only(self):
        cmd = ["py", "-m", "mod", "rd", "--max-wall", "5", "--qemu-arg=-plugin",
               "--qemu-arg=/b/libprobe_poke.so,pokes=x", "--qemu-arg=-machine", "--qemu-arg=a=on"]
        self.assertEqual(cosnap.runner_identity_args(cmd), ["--qemu-arg=-machine", "--qemu-arg=a=on"])

    def test_rung_save_refused_from_probe_run(self):
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / "gate-probe-x"
            (run / "ap").mkdir(parents=True)
            with self.assertRaisesRegex(cosnap.PairSnapshotError, "pair rung save"):
                cosnap.finalize_rung(record={"tag": "t"}, root=Path(d) / "pairs",
                                     ap_overlay=run / "ap" / "o.qcow2", cp_drive=run / "cp" / "c.qcow2",
                                     identity={}, ap_identity={}, options={}, clone=lambda a, b: "copy")

    def test_harness_refuses_pair_save_on_probe(self):
        from tools.research import a6700_link_harness as h
        with self.assertRaisesRegex(h.HarnessError, "FENCE"):
            h.build_plan("rd", side="both", timebase="lockstep", pair_save={"tag": "t", "at_epoch": 5},
                         cp_extra=("--qemu-arg=-plugin", "--qemu-arg=/b/libprobe_poke.so,pokes=x"))

    def test_layout_bind_refused(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(layout.LayoutError, "layout bind"):
                layout.bind(Path(d) / "rung", Path(d) / "gate-probe-x")

    def test_runner_refuses_plugin_outside_probe_dir(self):
        from tools.research import a6700_cp_run, a6700_run
        for mod in (a6700_run, a6700_cp_run):
            ap = argparse.ArgumentParser()
            ap.error = lambda msg: (_ for _ in ()).throw(ValueError(msg))
            args = SimpleNamespace(rundir="/runs/e9999-g1/cp", legacy=False, runctl=False,
                                   qemu_arg=["-plugin", "/b/libprobe_poke.so,pokes=x"])
            with self.assertRaisesRegex(ValueError, "FENCE"):
                mod.resolve_legacy(args, ap)

    def test_claim_coverage_r10(self):
        with tempfile.TemporaryDirectory() as d:
            ev = Path(d)
            (ev / "9999-probe.md").write_text(f"# x\n{probe_fence.RECORD_SENTENCE}\n", encoding="utf-8")
            (ev / "9998-plain.md").write_text("# y\n", encoding="utf-8")
            self.assertTrue(claim_coverage.evidence_is_probe("E9999", ev))
            self.assertFalse(claim_coverage.evidence_is_probe("E9998", ev))

    def test_knowledge_map_probe_record(self):
        from tools.research import knowledge_map as km
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            evd = root / "docs" / "evidence"
            evd.mkdir(parents=True)
            (evd / "9999-probe.md").write_text(f"# x\n{probe_fence.PROBE_STAMP}\n", encoding="utf-8")
            catalog = km.evidence_catalog(evd)
            self.assertTrue(km.probe_record("E9999", catalog, root))


if __name__ == "__main__":
    unittest.main()
