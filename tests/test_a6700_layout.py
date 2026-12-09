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


if __name__ == "__main__":
    unittest.main()
