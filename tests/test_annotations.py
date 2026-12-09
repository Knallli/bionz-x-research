"""Ledger parse and check of tools.research.annotations on constructed fixtures (hermetic)."""
import tempfile
import tomllib
import unittest
from pathlib import Path

from tools.research import annotations as an

LEDGER = """
schema = 1
program = "fx"
image = "artifacts/missing.bin"
base = 0x1000
language = "ARM:LE:32:v7"
arch = "arm32"

[[struct]]
name = "Obj"
evidence = ["E0001"]
[[struct.field]]
offset = 0x0
name = "vtbl"
type = "Obj_vtbl *"
[[struct.field]]
offset = 0x8
name = "flag"
type = "u32"

[[vtable]]
addr = 0x2000
class = "NS::Obj"
struct = "Obj_vtbl"
slots = 4
evidence = ["C0001"]
[[vtable.slot]]
offset = 0x4
name = "getFlag"
impl = 0x1100
prototype = "u32 getFlag(Obj * this)"

[[function]]
addr = 0x1200
name = "NS::Obj::execute"
evidence = ["note:E0002"]
"""


class AnnotationsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        (root / "docs" / "evidence").mkdir(parents=True)
        (root / "docs" / "evidence" / "0001-fixture.md").write_text("# x\n")
        (root / "docs" / "map" / "sources").mkdir(parents=True)
        (root / "docs" / "map" / "sources" / "a.toml").write_text(
            '[[claim]]\nid = "C0001"\nstatus = "verified-offline"\n'
            '[[claim]]\nid = "C0002"\nstatus = "retracted"\n')
        self.cat = an.Catalog.load(root)

    def tearDown(self):
        self.tmp.cleanup()

    def run_check(self, text):
        return an.validate(tomllib.loads(text), self.cat, "fx")

    def test_valid_fixture_only_warns_for_note(self):
        rep = self.run_check(LEDGER)
        self.assertEqual(rep.errors, [])
        self.assertEqual(len(rep.warnings), 1)
        self.assertIn("note:E0002", rep.warnings[0])

    def test_reference_errors(self):
        rep = self.run_check(LEDGER.replace('["C0001"]', '["C0002"]').replace('["E0001"]', '["E0009"]'))
        text = "\n".join(rep.errors)
        self.assertIn("C0002 is retracted", text)
        self.assertIn("E0009 has no record", text)
        rep = self.run_check(LEDGER.replace('evidence = ["note:E0002"]', "evidence = []"))
        self.assertTrue(any("non-empty evidence" in e for e in rep.errors))

    def test_layout_and_name_errors(self):
        bad = LEDGER.replace('offset = 0x8\nname = "flag"', 'offset = 0x2\nname = "flag"')
        self.assertTrue(any("overlap" in e for e in self.run_check(bad).errors))
        bad = LEDGER.replace('type = "u32"', 'type = "Missing"')
        self.assertTrue(any("unknown type 'Missing'" in e for e in self.run_check(bad).errors))
        bad = LEDGER.replace("addr = 0x1200", "addr = 0x1100")   # slot impl already named
        self.assertTrue(any("already named" in e for e in self.run_check(bad).errors))
        bad = LEDGER.replace("offset = 0x4\nname = \"getFlag\"", "offset = 0x6\nname = \"getFlag\"")
        self.assertTrue(any("not a multiple of 4" in e for e in self.run_check(bad).errors))
        bad = LEDGER.replace("addr = 0x1200", "addr = 0x1201")
        self.assertTrue(any("Thumb bit" in e for e in self.run_check(bad).errors))
        self.assertTrue(any("unknown key" in e for e in self.run_check(LEDGER + "\nbogus = 1\n").errors))

    def test_prototype_and_export(self):
        p = an.parse_prototype("VDF_Rec * get(Obj * this, u8[4] buf)")
        self.assertEqual(p["ret"], {"base": "VDF_Rec", "ptr": 1, "count": 0})
        self.assertEqual([q["name"] for q in p["params"]], ["this", "buf"])
        self.assertEqual(p["params"][1]["type"]["count"], 4)
        out = an.export(tomllib.loads(LEDGER), index_entries=[0x1300])
        self.assertEqual(out["structs"][0]["size"], 0xC)          # computed from fields
        self.assertEqual(out["vtables"][0]["struct"], "Obj_vtbl")
        self.assertTrue(out["functions"][0]["thumb"])
        self.assertEqual(out["index_entries"], [0x1300])
        self.assertNotEqual(an.ledger_hash(out, "a"), an.ledger_hash(out, "b"))


if __name__ == "__main__":
    unittest.main()
