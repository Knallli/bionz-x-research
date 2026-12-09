"""Input checks of tools.research.derived_ghidra on constructed fixtures (hermetic)."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from tools.research import derived_ghidra as dg


class DerivedInputsTest(unittest.TestCase):
    def test_missing_wrong_and_good_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "d").mkdir()
            (root / "d" / "a.ko").write_bytes(b"A")
            (root / "d" / "b.ko").write_bytes(b"B")
            (root / "f.bin").write_bytes(b"x")
            manifest = {"how_to_get": "HINT", "input": {
                "f": {"path": "f.bin", "sha256": hashlib.sha256(b"x").hexdigest()},
                "g": {"path": "missing.bin", "sha256": "0" * 64},
                "k": {"path": "d", "glob": "*.ko", "count": 2,
                      "tree_sha256": hashlib.sha256(b"AB").hexdigest()},
            }}
            shas = dg.check_inputs(["f", "k"], root, manifest)
            self.assertEqual(shas["k"], hashlib.sha256(b"AB").hexdigest())
            with self.assertRaises(dg.SetupError) as ctx:
                dg.check_inputs(["f", "g"], root, manifest)
            self.assertIn("missing file missing.bin", str(ctx.exception))
            self.assertIn("HINT", str(ctx.exception))
            manifest["input"]["f"]["sha256"] = "1" * 64
            with self.assertRaises(dg.SetupError) as ctx:
                dg.check_inputs(["f"], root, manifest)
            self.assertIn("expected 1111", str(ctx.exception))

    def test_ghidra_unset_names_the_fix(self):
        with self.assertRaises(dg.SetupError) as ctx:
            dg.check_ghidra({"ghidra_home": ""})
        self.assertIn("GHIDRA_HOME", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
