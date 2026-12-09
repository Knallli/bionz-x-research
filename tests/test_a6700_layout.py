"""Layout identity and diagnostic-option waiver (P-004, F-054 follow-up).  No QEMU: dumps are faked."""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.research import a6700_cosim_snapshot as cs
from tools.research import a6700_layout as L
from tools.research import a6700_snapshot as snaps

GROUPS = {"cp-evr-diag-pulse": "diagnostic", "display-scanout": "diagnostic", "cp-stub": "stand-in",
          "ldec": "model"}
DIAG = {"cp-evr-diag-pulse", "display-scanout"}
OLD, VERIFIED, NEW = "a" * 64, "b" * 64, "c" * 64


def _layout(**over):
    d = {"schema": "a6700-snap-layout", "schema_version": 1, "machine": "sony-a6700", "incomplete": False,
         "build": {"core_tree_sha256": "1" * 64, "structs": {"A6700CpStub": "s1", "CpLink": "s2"}},
         "blobs": [{"name": "a6700-cp-stub", "instance": 0, "size": 76376, "keep": [[8, 8]], "bufs": [4096],
                    "timers": 1}],
         "vmsd": [{"instance": 0, "vmsd": {"name": "a6700-timebase", "version_id": 1, "fields": []}}],
         "qdev": [{"path": "/machine/x", "type": "t", "vmsd": {"name": "t", "fields": []}}],
         "options": [{"name": "ldec", "value": "true", "group": "model"},
                     {"name": "cp-evr-diag-pulse", "value": "-1", "group": "diagnostic"}]}
    d.update(over)
    return d


class DiagnosticWaiverTests(unittest.TestCase):
    def test_only_added_diagnostic_options_are_waived(self):
        cur, w = L.waive_added_diagnostic_opts(["ldec=on"], ["ldec=on", "display-scanout=on", "cp-stub=on"],
                                               diag=DIAG)
        self.assertEqual(w, ["display-scanout=on"])
        self.assertEqual(cur, ["ldec=on", "cp-stub=on"])
        # a diagnostic the rung recorded is compared as usual
        cur, w = L.waive_added_diagnostic_opts(["display-scanout=on"], ["display-scanout=off"], diag=DIAG)
        self.assertEqual((cur, w), (["display-scanout=off"], []))

    def test_runner_args_pairs_and_machine_opts(self):
        rec = ["--image", "x", "--machine-opts", "ldec=on"]
        cur = ["--image", "x", "--machine-opts", "ldec=on,display-scanout=on",
               "--qemu-arg=-machine", "--qemu-arg=cp-evr-diag-pulse=15",
               "--qemu-arg=-machine", "--qemu-arg=cp-stub=on"]
        out, w = L.waive_added_diagnostic_args(rec, cur, diag=DIAG)
        self.assertEqual(sorted(w), ["cp-evr-diag-pulse=15", "display-scanout=on"])
        self.assertEqual(out, ["--image", "x", "--machine-opts", "ldec=on",
                               "--qemu-arg=-machine", "--qemu-arg=cp-stub=on"])

    def test_pair_identity_diff_waives_added_cp_diagnostic_only(self):
        rec = cs.pair_identity(qemu_sha256=OLD, quantum_ns=1, ap_runner=[], cp_runner=["--k"],
                               ap_identity={"machine_opts": ["ldec=on"]})
        add = ["--k", "--qemu-arg=-machine", "--qemu-arg=cp-evr-diag-pulse=15"]
        with mock.patch.object(L, "option_groups", return_value=GROUPS), \
                mock.patch.dict(os.environ, {"A6700_REBIND_QEMU": ""}):
            cur = cs.pair_identity(qemu_sha256=OLD, quantum_ns=1, ap_runner=[], cp_runner=add,
                                   ap_identity={"machine_opts": ["ldec=on", "display-scanout=on"]})
            self.assertEqual(cs.identity_diff(rec, cur), [])
            stand_in = cs.pair_identity(qemu_sha256=OLD, quantum_ns=1, ap_runner=[],
                                        cp_runner=["--k", "--qemu-arg=-machine", "--qemu-arg=cp-stub=on"],
                                        ap_identity={"machine_opts": ["ldec=on"]})
            self.assertTrue(cs.identity_diff(rec, stand_in))

    def test_ap_manifest_identity_waives_added_diagnostic_only(self):
        rec = {"machine": "m", "machine_opts": ["ldec=on"], "qemu": {"sha256": OLD}}
        with mock.patch.object(L, "option_groups", return_value=GROUPS), \
                mock.patch.dict(os.environ, {"A6700_REBIND_QEMU": ""}):
            self.assertEqual(snaps.compare_identity(rec, dict(rec, machine_opts=["ldec=on", "display-scanout=on"])), [])
            self.assertTrue(snaps.compare_identity(rec, dict(rec, machine_opts=["ldec=on", "cp-stub=on"])))
            self.assertTrue(snaps.compare_identity(dict(rec, machine_opts=["ldec=on", "display-scanout=on"]), rec))


class LogOnlyPluginRebindTests(unittest.TestCase):
    """F-127: a gated run under a rebound binary carries that binary's build of the log-only gate plugin."""

    def _ids(self, plugin_name="libpc_gate_trace.so"):
        rec = {"machine": "m", "machine_opts": [], "qemu": {"sha256": OLD},
               "plugin": {"path": "p/old/libpc_gate_trace.so", "sha256": "d" * 64, "policy": "sha256"},
               "gates_source": {"path": "g1.txt", "sha256": "1" * 64, "policy": "sha256"}}
        cur = dict(rec, qemu={"sha256": NEW},
                   plugin={"path": f"p/new/{plugin_name}", "sha256": "e" * 64, "policy": "sha256"},
                   gates_source={"path": "g2.txt", "sha256": "2" * 64, "policy": "sha256"})
        return rec, cur

    def test_rebound_binary_accepts_its_log_only_plugin_build(self):
        rec, cur = self._ids()
        rebind = L.RungRebind(rung="r", rung_qemu_sha256=OLD, current_qemu_sha256=NEW, reason="t")
        with mock.patch.object(L, "option_groups", return_value=GROUPS), \
                mock.patch.dict(os.environ, {"A6700_REBIND_QEMU": ""}):
            self.assertEqual(snaps.compare_identity(rec, cur, rebind=rebind), [])
            # same binary: the plugin build stays pinned
            same = dict(cur, qemu={"sha256": OLD})
            self.assertTrue(any("plugin" in d for d in snaps.compare_identity(rec, same)))
            # a plugin that is not log-only stays strict even with the rebind
            _, probe = self._ids("libprobe_poke.so")
            self.assertTrue(any("plugin" in d for d in snaps.compare_identity(rec, probe, rebind=rebind)))
            # the pair digest ignores the gate file and the log-only plugin
            self.assertEqual(cs.observer_free_identity(rec)["plugin"], None)
            self.assertEqual(snaps.identity_digest(cs.observer_free_identity(rec)),
                             snaps.identity_digest(cs.observer_free_identity(dict(rec, plugin=cur["plugin"],
                                                                              gates_source=cur["gates_source"]))))


class CompareLayoutTests(unittest.TestCase):
    def test_identical_and_allowed_additions(self):
        cur = _layout()
        cur["build"] = dict(cur["build"], structs=dict(cur["build"]["structs"], NewDiag="s9"))
        cur["options"] = cur["options"] + [{"name": "cp-new", "value": "false", "group": "stand-in"},
                                           {"name": "cp-diag2", "value": "5", "group": "diagnostic"}]
        self.assertEqual(L.compare_layout(_layout(), cur), [])

    def test_qemu_formatted_inert_values(self):
        for v in ('""', "0 (0x0)", "off", "false", None):
            self.assertTrue(L._inert(v), v)
        for v in ('"listen:/tmp/x"', "1 (0x1)", "on"):
            self.assertFalse(L._inert(v), v)

    def test_drift_is_refused(self):
        cases = {
            "blob size": {"blobs": [dict(_layout()["blobs"][0], size=76400)]},
            "keep": {"blobs": [dict(_layout()["blobs"][0], keep=[[16, 8]])]},
            "struct": {"build": {"core_tree_sha256": "1" * 64, "structs": {"A6700CpStub": "zz", "CpLink": "s2"}}},
            "core": {"build": {"core_tree_sha256": "2" * 64, "structs": {"A6700CpStub": "s1", "CpLink": "s2"}}},
            "no build": {"build": None},
            "incomplete": {"incomplete": True},
            "default flip": {"options": [{"name": "ldec", "value": "false", "group": "model"}]},
            "new active option": {"options": _layout()["options"] + [{"name": "x", "value": "true",
                                                                       "group": "stand-in"}]},
            "vmsd": {"vmsd": [{"instance": 0, "vmsd": {"name": "a6700-timebase", "version_id": 2,
                                                       "fields": []}}]},
        }
        for label, over in cases.items():
            with self.subTest(label):
                self.assertTrue(L.compare_layout(_layout(), _layout(**over)))


class SubsectionAndOptionLineTests(unittest.TestCase):
    """E2: only the part outside the subsections decides; E1: the effective option line parses."""

    @staticmethod
    def _vm(fields=("a",), subs=()):
        return {"name": "dev", "needed": False, "version_id": 1, "minimum_version_id": 1,
                "fields": [{"name": n, "size": 4} for n in fields], "subsections": list(subs)}

    def _with(self, vmsd):
        return _layout(vmsd=[{"instance": 0, "vmsd": vmsd}])

    def _sub(self, needed, fields=("x",)):
        return dict(self._vm(fields), name="dev/opt", needed=needed)

    def test_new_needed_subsection_is_accepted_and_keeps_the_identity_rule(self):
        base = self._with(self._vm())
        new = self._with(self._vm(subs=[self._sub(True)]))
        self.assertEqual(L.compare_layout(base, new), [])
        # the identity differs (a new layout item), so the full comparison decides, and it accepts
        self.assertNotEqual(L.side_identity(base), L.side_identity(new))

    def test_needed_flag_alone_does_not_change_the_identity(self):
        a = self._with(self._vm(subs=[self._sub(True)]))
        b = self._with(self._vm(subs=[self._sub(False)]))
        self.assertEqual(L.side_identity(a), L.side_identity(b))

    def test_subsection_without_needed_and_changes_outside_subsections_are_refused(self):
        base = self._with(self._vm(subs=[self._sub(True)]))
        cases = {
            "added without needed": (self._with(self._vm()), self._with(self._vm(subs=[self._sub(False)]))),
            "field outside": (base, self._with(self._vm(fields=("a", "b"), subs=[self._sub(True)]))),
            "subsection removed": (base, self._with(self._vm())),
            "subsection changed": (base, self._with(self._vm(subs=[self._sub(True, fields=("x", "y"))]))),
        }
        for label, (rec, cur) in cases.items():
            with self.subTest(label):
                self.assertTrue(L.compare_layout(rec, cur))

    def test_effective_options_line(self):
        doc = {"schema": L.EFFECTIVE_SCHEMA, "version": 1, "machine": "m", "models": "verified",
               "model_on": ["ldec"], "model_off": [], "stand_in_on": [], "stand_in_off": ["cp-stub"],
               "diagnostic_on": [], "harness_set": [], "params": {}}
        text = "noise\na6700-options: " + json.dumps(doc) + "\na6700-options: {broken\n"
        self.assertEqual(L.parse_effective_options(text), doc)
        self.assertIsNone(L.parse_effective_options("no line here"))
        self.assertIsNone(L.parse_effective_options('a6700-options: {"schema": "other"}'))

    def test_pinned_tags_read_the_store_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "PINNED").write_text("e9590  # c\nold-rung  # x\n\n", encoding="utf-8")
            with mock.patch.object(L, "_pair_roots", return_value=[Path(tmp)]), \
                    mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(L.PINNED_ENV, None)
                tags = L.pinned_tags()
        self.assertEqual(tags[:4], list(L.DEFAULT_PINNED))
        self.assertIn("old-rung", tags)
        self.assertEqual(tags.count("e9590"), 1)


class RungRebindTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.rung = Path(self.tmp.name) / "e1"
        self.rung.mkdir()
        self.qbin = Path(self.tmp.name) / "qemu"
        self.qbin.write_bytes(b"new binary")
        self.cur_sha = L.sha256_file(self.qbin)
        rec = {"schema": L.SCHEMA, "schema_version": L.SCHEMA_VERSION, "tag": "e1", "rung_qemu_sha256": OLD,
               "dropped_ap_opts": ["ldec=on"], "dropped_cp_args": ["--cp-ospi-model"],
               "dump_args": {"ap": ["-M", "a"], "cp": ["-M", "c"]},
               "layout": {"ap": _layout(), "cp": _layout(machine="sony-a6700-cp")},
               "verified_by": {"qemu_sha256": VERIFIED, "run": "r"}}
        (self.rung / L.RECORD).write_text(json.dumps(rec), encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def _dump(self, layouts):
        def dump(qbin, args, **kw):
            return copy.deepcopy(layouts[args[1]])
        return dump

    def test_matching_layout_is_accepted_and_drift_refused(self):
        ok = self._dump({"a": _layout(), "c": _layout(machine="sony-a6700-cp")})
        bound, reasons = L.rung_rebind(self.rung, OLD, self.qbin, dump=ok)
        self.assertEqual(reasons, [])
        self.assertEqual((bound.current_qemu_sha256, bound.dropped_cp_args), (self.cur_sha, ["--cp-ospi-model"]))
        drift = self._dump({"a": _layout(blobs=[]), "c": _layout(machine="sony-a6700-cp")})
        bound, reasons = L.rung_rebind(self.rung, OLD, self.qbin, dump=drift)
        self.assertIsNone(bound)
        self.assertTrue(any("blob" in r for r in reasons))
        # a record for another rung binary, a missing record, or a QBIN that is not the run's binary
        self.assertIsNone(L.rung_rebind(self.rung, NEW, self.qbin, dump=ok)[0])
        self.assertIsNone(L.rung_rebind(self.tmp.name, OLD, self.qbin, dump=ok)[0])
        self.assertIsNone(L.rung_rebind(self.rung, OLD, self.qbin, qbin_sha=NEW, dump=ok)[0])
        with mock.patch.dict(os.environ, {L.STRICT_ENV: "1"}):
            self.assertIsNone(L.rung_rebind(self.rung, OLD, self.qbin, dump=ok)[0])

    def test_pair_identity_diff_with_layout_rebind(self):
        rec = cs.pair_identity(qemu_sha256=OLD, quantum_ns=1, ap_runner=["--machine-opts", "a=on,ldec=on"],
                               cp_runner=["--k", "--cp-ospi-model"], ap_identity={"q": OLD})
        cur = cs.pair_identity(qemu_sha256=self.cur_sha, quantum_ns=1, ap_runner=["--machine-opts", "a=on"],
                               cp_runner=["--k"], ap_identity={"q": self.cur_sha})
        ok = self._dump({"a": _layout(), "c": _layout(machine="sony-a6700-cp")})
        bound, _ = L.rung_rebind(self.rung, OLD, self.qbin, dump=ok)
        with mock.patch.object(L, "option_groups", return_value=GROUPS), \
                mock.patch.dict(os.environ, {"A6700_REBIND_QEMU": ""}):
            self.assertTrue(cs.identity_diff(rec, cur))                  # no rebind: strict
            self.assertEqual(cs.identity_diff(rec, cur, rebind=bound), [])
            other = dict(cur, quantum_ns=2)
            self.assertEqual(cs.identity_diff(rec, other, rebind=bound), ["quantum_ns: 1 -> 2"])
            # F-137: a declared added opt-in CP option loads through the layout rebind, an undeclared one not
            opt = dict(cur, cp_args=["--k", "--qemu-arg=cp-new=on"])
            self.assertTrue(cs.identity_diff(rec, opt, rebind=bound))
            with mock.patch.dict(os.environ, {"A6700_REBIND_CP_ARGS": "--qemu-arg=cp-new=on"}):
                self.assertEqual(cs.identity_diff(rec, opt, rebind=bound), [])


class SavedRungSidecarTests(unittest.TestCase):
    """F-161: a clean saving run writes the rung's layout-rebind.json; an unclean one writes none."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.run = root / "runs" / "r1"
        self.rung = root / "rungs" / "t1"
        self.qbin = root / "qemu"
        self.qbin.write_bytes(b"saving binary")
        self.sha = L.sha256_file(self.qbin)
        for d in (self.run / "ap", self.run / "cp", self.rung):
            d.mkdir(parents=True)
        for side in ("ap", "cp"):
            (self.run / side / "summary.json").write_text(json.dumps({
                "qemu_sha256": self.sha, "command": [str(self.qbin), "-M", side]}))
        (self.rung / "pair.manifest.json").write_text(json.dumps({
            "tag": "t1", "identity": {"qemu_sha256": self.sha}, "options": {"harness_dir": str(self.run)}}))

    def _receipt(self, **over):
        rec = {"verdict": "pass", "failures": [], "start": "cold",
               "pair_snapshot": {"rung": str(self.rung), "saved": {"tag": "t1"}}}
        rec.update(over)
        (self.run / "harness.json").write_text(json.dumps(rec))

    def _dump(self, qbin, args, **kw):
        return _layout(machine="sony-a6700" if args[1] == "ap" else "sony-a6700-cp")

    def test_clean_run_writes_the_record_once(self):
        self._receipt()
        with mock.patch.object(L, "dump_args_from_command", side_effect=lambda c: [c[1], c[2]]):
            rows = L.bind_saved_rungs(self.run, dump=self._dump)
            self.assertEqual([(r["tag"], r["status"]) for r in rows], [("t1", "written")], rows)
            rec = json.loads((self.rung / L.RECORD).read_text())
            self.assertEqual((rec["verified_by"]["mode"], rec["rung_qemu_sha256"]), ("saved-by", self.sha))
            again = L.bind_saved_rungs(self.run, dump=self._dump)
            self.assertEqual(again[0]["status"], "kept")

    def test_unclean_run_writes_no_record_and_says_why(self):
        for over in ({"verdict": "fail"},
                     {"failures": ["timebase: epoch 80035: boundary missed"]}):
            self._receipt(**over)
            rows = L.bind_saved_rungs(self.run, dump=self._dump)
            self.assertEqual(rows[0]["status"], "none")
            self.assertIn("run is not clean", rows[0]["reason"])
            self.assertFalse((self.rung / L.RECORD).exists())

    def _legacy_run(self, overshoot_ns):
        """A pre-F-161 receipt: verdict fail on the strict 'skew -1 ns (expected 0)' rows."""
        fails = ["timebase: epoch 3: skew -1 ns (expected 0)"]
        self._receipt(verdict="fail", failures=fails, timebase={"quantum_ns": 1000})
        rows = [{"epoch": e, "ap_vclock_ns": e * 1000, "cp_vclock_ns": e * 1000 + (overshoot_ns if e == 3 else 0)}
                for e in range(1, 5)]
        (self.run / "timebase-samples.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

    def test_legacy_one_ns_rows_are_superseded_by_the_contract(self):
        self._legacy_run(1)
        with mock.patch.object(L, "dump_args_from_command", side_effect=lambda c: [c[1], c[2]]):
            rows = L.bind_saved_rungs(self.run, dump=self._dump)
        self.assertEqual(rows[0]["status"], "written", rows)
        self.assertEqual(L._run_machines(self.run)[3], self.sha)      # loaded-by bind accepts it as well

    def test_legacy_rows_with_a_real_contract_error_stay_failures(self):
        self._legacy_run(2)                                            # two instructions late
        rows = L.bind_saved_rungs(self.run, dump=self._dump)
        self.assertEqual(rows[0]["status"], "none")
        with self.assertRaises(L.LayoutError):
            L._run_machines(self.run)

    def test_run_without_a_saved_rung_has_no_rows(self):
        self._receipt(pair_snapshot={"rung": None})
        self.assertEqual(L.bind_saved_rungs(self.run, dump=self._dump), [])

    def test_bind_refusal_is_reported_not_raised(self):
        self._receipt()
        (self.rung / "pair.manifest.json").write_text(json.dumps({
            "tag": "t1", "identity": {"qemu_sha256": "0" * 64}, "options": {"harness_dir": str(self.run)}}))
        with mock.patch.object(L, "dump_args_from_command", side_effect=lambda c: [c[1], c[2]]):
            rows = L.bind_saved_rungs(self.run, dump=self._dump)
        self.assertEqual(rows[0]["status"], "refused")
        self.assertIn("not the rung's", rows[0]["reason"])


if __name__ == "__main__":
    unittest.main()
