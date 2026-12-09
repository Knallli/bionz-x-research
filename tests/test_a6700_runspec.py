"""Typed run spec, legacy environment input and the rung load decision (P-004 R2, R3, E3).  Hermetic:
no QEMU is started; layout dumps are faked."""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.research import a6700_layout as L
from tools.research import a6700_runspec as R

OLD, VER, SHA = "a" * 64, "b" * 64, "c" * 64


def _layout(machine="sony-a6700"):
    return {"schema": "a6700-snap-layout", "schema_version": 1, "machine": machine, "incomplete": False,
            "build": {"core_tree_sha256": "1" * 64, "structs": {"S": "s1"}, "emulators_commit": "deadbeef"},
            "blobs": [{"name": "b", "instance": 0, "size": 8, "keep": [], "bufs": [], "timers": 0}],
            "vmsd": [], "qdev": [],
            "options": [{"name": "ldec", "value": "true", "group": "model"},
                        {"name": "cp-evr-diag-pulse", "value": "-1", "group": "diagnostic"}]}


class SpecTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.qbin = self.base / "qemu"
        self.qbin.write_bytes(b"x" + R.DEFON_MARKER)
        os.chmod(self.qbin, 0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def spec(self, **kw):
        return R.new_spec(qbin=self.qbin, python="py", runs=self.base / "runs", prefix="g", **kw)

    def test_round_trip_and_unknown_keys_refused(self):
        spec = self.spec(cp_more="--x", ap_standins="cp-front-key=on")
        path = self.base / "s.json"
        R.write_spec(spec, path)
        self.assertEqual(R.read_spec(path), spec)
        with self.assertRaises(FileExistsError):                  # the record is never overwritten
            R.write_spec(spec, path)
        bad = dict(spec, qbni="x")
        with self.assertRaises(R.SpecError):
            R.validate(bad)
        for patch in ({"strict_identity": "yes"}, {"gates": {"plugin": None, "cp": "g.txt", "ap": None}},
                      {"rebind": dict(spec["rebind"], qemu_sha256="short")},
                      {"rebind": dict(spec["rebind"], dropped_ap_opts=["x=on"])}):
            with self.assertRaises(R.SpecError, msg=patch):
                R.validate(dict(spec, **patch))
        # added opt-in options need no declared binary (they ride on the rung's own record)
        R.validate(dict(spec, rebind=dict(spec["rebind"], added_cp_args=["--k"])))

    def test_harness_argv_matches_the_former_launcher(self):
        spec = self.spec(gates={"plugin": "/p.so", "cp": "/cp.txt", "ap": None}, cp_more="--m",
                         ap_more="--a")
        argv = R.harness_argv(spec, self.base / "rd", 3000, ["--load-pair", "e1"], Path("/s.json"))
        self.assertEqual(argv[:3], ["py", "-m", "tools.research.a6700_link_harness"])
        cp = next(a for a in argv if a.startswith("--cp-extra="))
        self.assertIn("--gates /cp.txt --pc-gate-plugin /p.so --m", cp)
        ap = next(a for a in argv if a.startswith("--ap-extra="))
        self.assertTrue(ap.endswith("--log-level summary --a"))          # no AP gate file: no plugin
        self.assertEqual(argv[-4:], ["--run-spec", "/s.json", "--load-pair", "e1"][-4:][:0] + argv[-4:])
        self.assertIn("--budget", argv)
        self.assertNotIn("--machine-opts", argv)                          # no stand-ins: the harness base list

    def test_process_env_and_child_env(self):
        sha = "d" * 64
        spec = self.spec(rebind={"qemu_sha256": sha, "dropped_ap_opts": ["a=on"], "dropped_cp_args": ["--m"],
                                 "added_cp_args": [], "added_ap_opts": []}, strict_identity=True)
        env = R.process_env(spec)
        self.assertEqual(env["A6700_REBIND_QEMU"], sha)
        self.assertEqual(env["A6700_REBIND_DROPPED_OPTS"], "a=on")
        self.assertEqual(env[R.STRICT_ENV], "1")
        self.assertEqual(env["QBIN"], str(self.qbin))
        dirty = {"PATH": "/bin", "CP_MORE": "--loose", "A6700_REBIND_CP_ARGS": "--loose", "QBIN": "/other"}
        child = R.child_env(spec, dirty)
        self.assertEqual(child["PATH"], "/bin")
        self.assertNotIn("CP_MORE", child)                                # nothing loose is inherited
        self.assertNotIn("A6700_REBIND_CP_ARGS", child)
        self.assertEqual(child["QBIN"], str(self.qbin))

    def test_harness_verifies_what_the_process_runs(self):
        spec = self.spec()
        path = self.base / "s.json"
        R.write_spec(spec, path)
        env = R.child_env(spec, {})
        info = R.verify_in_harness(path, env, self.qbin)
        self.assertEqual(info["sha256"], R.spec_sha256(spec))
        with self.assertRaises(R.SpecError):                              # another binary
            R.verify_in_harness(path, dict(env, QBIN="/other"), self.qbin)
        with self.assertRaises(R.SpecError):                              # a rebind the spec does not declare
            R.verify_in_harness(path, dict(env, A6700_REBIND_QEMU=SHA), self.qbin)
        with self.assertRaises(R.SpecError):                              # strict set only in the environment
            R.verify_in_harness(path, dict(env, A6700_STRICT_BINARY="1"), self.qbin)


class LegacyEnvTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.qbin = self.base / "qemu"
        self.qbin.write_bytes(b"x")
        os.chmod(self.qbin, 0o755)
        self.rung = self.base / "pairs" / "e1"
        self.rung.mkdir(parents=True)
        rec = {"schema": L.SCHEMA, "schema_version": L.SCHEMA_VERSION, "tag": "e1", "rung_qemu_sha256": OLD,
               "dropped_ap_opts": ["ldec=on"], "dropped_cp_args": ["--cp-ospi-model"]}
        (self.rung / L.RECORD).write_text(json.dumps(rec), encoding="utf-8")
        self.env = {"QBIN": str(self.qbin), "A6700_RUNS": str(self.base / "runs"), "RUNPFX": "p",
                    "A6700_PAIR_ROOT": str(self.base / "pairs")}

    def tearDown(self):
        self.tmp.cleanup()

    def test_env_becomes_a_spec_with_a_deprecation_note(self):
        env = dict(self.env, CP_MORE="--x", AP_STANDINS="a=on", GATES="1", A6700_GATE_PLUGIN="/p.so",
                   CP_GATES="/c.txt", A6700_REBIND_CP_ARGS="--k")
        spec, notes = R.from_env(env)
        self.assertTrue(notes and "DEPRECATED" in notes[0])
        self.assertEqual((spec["prefix"], spec["cp_more"], spec["ap_standins"]), ("p", "--x", "a=on"))
        self.assertEqual(spec["gates"], {"plugin": "/p.so", "cp": "/c.txt", "ap": None})
        self.assertEqual(spec["rebind"]["added_cp_args"], ["--k"])
        with self.assertRaises(R.SpecError):
            R.from_env(dict(self.env, GATES="1"))                          # F-061 style misuse refused
        with self.assertRaises(R.SpecError):
            R.from_env({"QBIN": "/nonexistent"})

    def test_legacy_rung_lists_come_from_the_rung_record(self):
        spec, notes = R.from_env(dict(self.env, LEGACY_RUNG_QEMU=OLD), "e1")
        self.assertEqual(spec["rebind"]["qemu_sha256"], OLD)
        self.assertEqual(spec["rebind"]["dropped_ap_opts"], ["ldec=on"])
        self.assertEqual(spec["rebind"]["dropped_cp_args"], ["--cp-ospi-model"])
        self.assertTrue(any("layout-rebind.json" in n for n in notes))
        with self.assertRaises(R.SpecError):                              # no rung given
            R.from_env(dict(self.env, LEGACY_RUNG_QEMU=OLD), None)
        with self.assertRaises(R.SpecError):                              # record names another binary
            R.from_env(dict(self.env, LEGACY_RUNG_QEMU=SHA), "e1")
        spec, _ = R.from_env(dict(self.env, LEGACY_RUNG_QEMU=OLD, A6700_REBIND_DROPPED_OPTS="z=on"), "e1")
        self.assertEqual(spec["rebind"]["dropped_ap_opts"], ["z=on"])      # explicit lists win


class LoadDecisionTests(unittest.TestCase):
    """R3/E3: the decision comes from the rung's record and the binary, with the binary hash as information."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.qbin = self.base / "qemu"
        self.qbin.write_bytes(b"new binary")
        self.cur = L.sha256_file(self.qbin)
        self.rung = self.base / "e1"
        self.rung.mkdir()
        (self.rung / "pair.manifest.json").write_text(
            json.dumps({"identity": {"qemu_sha256": OLD}}), encoding="utf-8")
        layouts = {"ap": _layout(), "cp": _layout("sony-a6700-cp")}
        self.rec = {"schema": L.SCHEMA, "schema_version": L.SCHEMA_VERSION, "tag": "e1",
                    "rung_qemu_sha256": OLD, "dropped_ap_opts": [], "dropped_cp_args": [],
                    "dump_args": {"ap": ["-M", "a"], "cp": ["-M", "c"]}, "layout": layouts,
                    "machine_identity": L.machine_identity(layouts), "verified_by": {"qemu_sha256": VER, "run": "r"}}
        self.write()
        self.spec = R.new_spec(qbin=self.qbin, python="py", runs=self.base, prefix="g")

    def tearDown(self):
        self.tmp.cleanup()

    def write(self):
        (self.rung / L.RECORD).write_text(json.dumps(self.rec), encoding="utf-8")

    def dump(self, drift=False):
        def fn(qbin, args, **kw):
            d = _layout("sony-a6700" if args[1] == "a" else "sony-a6700-cp")
            if drift:
                d["blobs"][0]["size"] = 16
            return d
        return fn

    def test_machine_identity_accepts_a_different_binary_hash(self):
        with mock.patch.object(L, "dump_layout", self.dump()):
            dec = R.load_decision(self.rung, self.qbin, self.spec)
        self.assertTrue(dec["accepted"], dec)
        self.assertEqual(dec["via"], "machine-identity")
        self.assertEqual((dec["qemu_sha256"], dec["rung_qemu_sha256"]), (self.cur, OLD))
        self.assertEqual(dec["machine_identity"], self.rec["machine_identity"]["sha256"])

    def test_layout_drift_still_refuses_and_strict_refuses_everything(self):
        with mock.patch.object(L, "dump_layout", self.dump(drift=True)):
            dec = R.load_decision(self.rung, self.qbin, self.spec)
        self.assertFalse(dec["accepted"])
        self.assertIn("blob", dec["reason"])
        strict = R.new_spec(qbin=self.qbin, python="py", runs=self.base, prefix="g", strict_identity=True)
        with mock.patch.object(L, "dump_layout", self.dump()):
            dec = R.load_decision(self.rung, self.qbin, strict)
        self.assertFalse(dec["accepted"])
        self.assertIn("strict", dec["reason"])

    def test_stale_recorded_identity_falls_back_to_the_full_comparison(self):
        self.rec["machine_identity"]["sha256"] = "0" * 64              # edited: not the record's layout
        self.write()
        with mock.patch.object(L, "dump_layout", self.dump()):
            dec = R.load_decision(self.rung, self.qbin, self.spec)
        self.assertEqual((dec["accepted"], dec["via"]), (True, "layout-compare"))
        with mock.patch.object(L, "dump_layout", self.dump(drift=True)):
            self.assertFalse(R.load_decision(self.rung, self.qbin, self.spec)["accepted"])

    def test_declared_binary_and_exact_binary(self):
        self.rec["declared_binaries"] = [{"qemu_sha256": self.cur, "run": "r9", "reason": "no descriptor"}]
        self.write()
        dec = R.load_decision(self.rung, self.qbin, self.spec)             # no dump needed
        self.assertEqual((dec["accepted"], dec["via"]), (True, "declared-binary"))
        (self.rung / "pair.manifest.json").write_text(
            json.dumps({"identity": {"qemu_sha256": self.cur}}), encoding="utf-8")
        self.assertEqual(R.load_decision(self.rung, self.qbin, self.spec)["via"], "exact-binary")

    def test_no_record_refuses_and_spec_declaration_is_explicit(self):
        (self.rung / L.RECORD).unlink()
        dec = R.load_decision(self.rung, self.qbin, self.spec)
        self.assertFalse(dec["accepted"])
        spec = R.new_spec(qbin=self.qbin, python="py", runs=self.base, prefix="g",
                          rebind={"qemu_sha256": OLD})
        self.assertEqual(R.load_decision(self.rung, self.qbin, spec)["via"], "declared-in-spec")
        self.assertIn("ACCEPTED", R.decision_lines(R.load_decision(self.rung, self.qbin, spec))[0])


class LayoutIdentityTests(unittest.TestCase):
    def test_identity_is_stable_and_sensitive(self):
        a = {"ap": _layout(), "cp": _layout("sony-a6700-cp")}
        same = copy.deepcopy(a)
        self.assertEqual(L.machine_identity(a)["sha256"], L.machine_identity(same)["sha256"])
        diag = copy.deepcopy(a)                       # a diagnostic option value is not part of the identity
        diag["ap"]["options"][1]["value"] = "15"
        self.assertEqual(L.machine_identity(a)["sha256"], L.machine_identity(diag)["sha256"])
        commit = copy.deepcopy(a)                     # the commit id is information, not identity
        commit["ap"]["build"]["emulators_commit"] = "other"
        self.assertEqual(L.machine_identity(a)["sha256"], L.machine_identity(commit)["sha256"])
        for mutate in (lambda d: d["blobs"][0].update(size=9), lambda d: d["build"]["structs"].update(S="s2"),
                       lambda d: d["build"].update(core_tree_sha256="2" * 64),
                       lambda d: d["options"][0].update(value="false")):
            drift = copy.deepcopy(a)
            mutate(drift["cp"])
            self.assertNotEqual(L.machine_identity(a)["sha256"], L.machine_identity(drift)["sha256"])
        incomplete = copy.deepcopy(a)
        incomplete["ap"]["incomplete"] = True
        with self.assertRaises(L.LayoutError):
            L.machine_identity(incomplete)
        self.assertEqual(L.machine_identity(a)["source"]["emulators_commit"], "deadbeef")


if __name__ == "__main__":
    unittest.main()
