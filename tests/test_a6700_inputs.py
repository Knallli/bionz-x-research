"""Hermetic tests for the a6700 input manifest reader and the setup orchestrator."""

import hashlib
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_inputs, a6700_setup

PAYLOAD = b"constructed fixture bytes"


def manifest(sha=None, size=None):
    return {"firmware": "X 1.00", "input": {
        "blob": {"group": "A", "path": "in/blob.bin", "size": size or len(PAYLOAD),
                 "sha256": sha or hashlib.sha256(PAYLOAD).hexdigest(), "origin": "fixture"},
        "tree": {"group": "A", "kind": "tree", "path": "in/t", "glob": "*.ko", "count": 1,
                 "tree_sha256": hashlib.sha256(b"k").hexdigest()},
        "opt": {"group": "B", "path": "in/none.bin", "size": 1, "sha256": "0" * 64, "bootstrap": False},
    }}


class InputsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "in" / "t").mkdir(parents=True)
        (self.root / "in" / "blob.bin").write_bytes(PAYLOAD)
        (self.root / "in" / "t" / "a.ko").write_bytes(b"k")

    def tearDown(self):
        self.tmp.cleanup()

    def states(self, m, verify):
        cache = self.root / "cache.json"
        return {s.name: s.state for s in a6700_inputs.check(root=self.root, manifest=m, verify=verify,
                                                            cache_path=cache)}

    def test_states(self):
        self.assertEqual(self.states(manifest(), False), {"blob": "unverified", "tree": "ok", "opt": "missing"})
        self.assertEqual(self.states(manifest(), True)["blob"], "ok")
        self.assertEqual(self.states(manifest(sha="1" * 64), True)["blob"], "sha")
        self.assertEqual(self.states(manifest(size=3), False)["blob"], "size")

    def test_missing_message_names_path_identity_and_guide(self):
        (self.root / "in" / "blob.bin").unlink()
        with self.assertRaises(a6700_inputs.InputError) as ctx:
            a6700_inputs.require(["blob"], root=self.root, manifest=manifest())
        text = str(ctx.exception)
        self.assertIn("in/blob.bin", text)
        self.assertIn(hashlib.sha256(PAYLOAD).hexdigest(), text)
        self.assertIn(a6700_inputs.GUIDE, text)

    def test_repository_manifest_is_well_formed(self):
        m = a6700_inputs.load()
        for name, spec in m["input"].items():
            self.assertIn(spec["group"], ("A", "B"), name)
            self.assertFalse(Path(spec["path"]).is_absolute(), name)
            if spec.get("kind", "file") == "file":
                self.assertEqual(len(spec["sha256"]), 64, name)
        for step in a6700_setup.STEPS:
            for need in step.inputs:
                self.assertIn(need, m["input"], step.name)


class SetupOrderTest(unittest.TestCase):
    def test_blocked_dependency_and_not_applicable(self):
        def boom(root):
            raise a6700_setup.Blocked("install x")

        def other_side(root):
            raise a6700_setup.NotApplicable("wsl only")

        steps = (a6700_setup.Step("a", (), boom, ""),
                 a6700_setup.Step("b", (), lambda r: "done", "", ("a",)),
                 a6700_setup.Step("c", (), other_side, ""),
                 a6700_setup.Step("d", (), lambda r: "done", ""))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "tools" / "research").mkdir(parents=True)
            (root / a6700_inputs.MANIFEST_REL).write_text("schema = 1\n[input]\n", encoding="utf-8")
            res = a6700_setup.run(root=root, steps=steps, log=lambda *_: None)
        self.assertEqual(res["a"], ("blocked", "install x"))
        self.assertEqual(res["b"][0], "blocked")
        self.assertEqual(res["c"][0], "n/a")
        self.assertEqual(res["d"][0], "ok")


if __name__ == "__main__":
    unittest.main()
