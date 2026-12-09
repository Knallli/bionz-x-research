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

    def test_c_type_aliases(self):   # F-138
        p = an.parse_prototype("uint f(int a, undefined4 * b)")
        self.assertEqual(p["ret"]["base"], "u32")
        self.assertEqual([q["type"]["base"] for q in p["params"]], ["i32", "u32"])



# ---- multi-program ledger, ELF checks, RTTI anchors, add, names (hermetic fixtures)

import json
import struct


def tiny_elf(e_type: int, sections: list) -> bytes:
    """ELF64 LE: sections = [(name, type, flags, addr, data_or_size, align)] plus a symtab of
    FUNC symbols [(name, value, shndx)] passed as the 'symbols' pseudo section."""
    syms = next((s for s in sections if s[0] == "symbols"), ("symbols", []))[1]
    secs = [s for s in sections if s[0] != "symbols"]
    names = b"\0"
    blobs, hdrs = b"", []
    off = 64
    strtab = b"\0" + b"\0".join(n.encode() for n, _v, _i in syms) + b"\0"
    symtab = b"\0" * 24
    pos = 1
    for n, v, i in syms:
        symtab += struct.pack("<IBBHQQ", pos, 0x12, 0, i, v, 4)
        pos += len(n) + 1
    allsecs = [("", 0, 0, 0, b"", 0)] + secs + [(".symtab", 2, 0, 0, symtab, 8),
                                               (".strtab", 3, 0, 0, strtab, 1), (".shstrtab", 3, 0, 0, None, 1)]
    for n, *_ in allsecs:
        hdrs.append(len(names))
        names += n.encode() + b"\0"
    rows = []
    for k, (n, typ, flags, addr, data, align) in enumerate(allsecs):
        if n == ".shstrtab":
            data = names
        size = data if isinstance(data, int) else len(data)
        link = len(allsecs) - 2 if n == ".symtab" else 0
        rows.append((hdrs[k], typ, flags, addr, off + len(blobs), size, link, 0, align, 24 if n == ".symtab" else 0))
        if not isinstance(data, int):
            blobs += data
    shoff = off + len(blobs)
    head = bytearray(64)
    head[:6] = b"\x7fELF\x02\x01"
    struct.pack_into("<HH", head, 16, e_type, 183)
    struct.pack_into("<Q", head, 0x28, shoff)
    struct.pack_into("<HHH", head, 0x3A, 64, len(allsecs), len(allsecs) - 1)
    return bytes(head) + blobs + b"".join(struct.pack("<IIQQQQIIQQ", *r) for r in rows)


MULTI = """
schema = 1
description = "fixture"

[program.libx]
image = "img/libx.so"
base = 0x100000
language = "AARCH64:LE:64:v8A"
arch = "aarch64"
[[program.libx.function]]
addr = 0x101000
name = "send"
evidence = ["E0001"]

[program.kmod]
image = "img/k.ko"
base = 0x100000
language = "AARCH64:LE:64:v8A"
arch = "aarch64"
[[program.kmod.struct]]
name = "Obj"
evidence = ["E0001"]
[[program.kmod.struct.field]]
offset = 0x0
name = "flags"
type = "u8"
[[program.kmod.function]]
addr = 0x100030
name = "core"
evidence = ["E0001"]
[[program.kmod.label]]
addr = 0x100100
name = "slot"
data = true
evidence = ["E0001"]
"""


class MultiProgramTest(AnnotationsTest):
    def write_tree(self):
        root = Path(self.tmp.name)
        (root / "img").mkdir(exist_ok=True)
        # libx.so: .text at VA 0x1000, symbol send at 0x1000
        (root / "img" / "libx.so").write_bytes(tiny_elf(3, [
            (".text", 1, 0x6, 0x1000, b"\0" * 0x100, 8), ("symbols", [("send", 0x1000, 1)])]))
        # k.ko: note (0x24) then .text aligned 8 -> 0x100028; core at .text+8; .bss after
        (root / "img" / "k.ko").write_bytes(tiny_elf(1, [
            (".note", 7, 0x2, 0, b"\0" * 0x24, 4), (".text", 1, 0x6, 0, b"\0" * 0x40, 8),
            (".bss", 8, 0x3, 0, 0x200, 64), ("symbols", [("core", 0x8, 2)])]))
        (root / "docs" / "map" / "annotations").mkdir(parents=True, exist_ok=True)
        (root / "docs" / "map" / "annotations" / "ap.toml").write_text(MULTI, encoding="utf-8")
        return root

    def test_multi_validates_per_program(self):
        rep = an.validate(tomllib.loads(MULTI), self.cat, "ap")
        self.assertEqual(rep.errors, [])
        self.assertEqual([q for q, _ in an.programs_in(tomllib.loads(MULTI), "ap")], ["ap:libx", "ap:kmod"])
        bad = 'image = "y"\n' + MULTI.replace('[program.kmod]\n', '[program.kmod]\nprogram = "x"\n')
        rep = an.validate(tomllib.loads(bad), self.cat, "ap")
        self.assertTrue(any("unknown top-level key 'image'" in e for e in rep.errors))
        self.assertTrue(any("belong at the top level" in e for e in rep.errors))
        # the same name in two programs is fine; twice in one program is not
        dup = MULTI + '[[program.kmod.function]]\naddr = 0x100034\nname = "core"\nevidence = ["E0001"]\n'
        rep = an.validate(tomllib.loads(dup), self.cat, "ap")
        self.assertTrue(any("ap:kmod" in e and "already used" in e for e in rep.errors))

    def test_elf_layout_and_checks(self):
        root = self.write_tree()
        spans, _ = an.elf_layout((root / "img" / "k.ko").read_bytes(), 0x100000)
        self.assertEqual([(hex(a), n) for a, _b, n, _x in spans],
                         [("0x100000", ".note"), ("0x100028", ".text"), ("0x100080", ".bss")])
        rep = an.check(root, ["ap"])
        self.assertEqual(rep.errors, [])
        moved = MULTI.replace("addr = 0x100030", "addr = 0x100038").replace("addr = 0x100100", "addr = 0x900000")
        (root / "docs" / "map" / "annotations" / "ap.toml").write_text(moved, encoding="utf-8")
        text = "\n".join(an.check(root, ["ap"]).errors)
        self.assertIn("the ELF symbol core is at 0x100030", text)
        self.assertIn("0x900000: outside every section", text)

    def test_export_names_and_module_lookup(self):
        root = self.write_tree()
        ex = an.export_ledger(tomllib.loads(MULTI), "ap")
        self.assertEqual([p["name"] for p in ex["programs"]], ["ap:libx", "ap:kmod"])
        names = an.ledger_names(root)
        self.assertEqual(names["ap:kmod"][0x100030], "core")
        self.assertEqual(an.module_name_lookup(root)("libx.so", 0x1000), "send")
        self.assertIsNone(an.module_name_lookup(root)("other.so", 0x1000))

    def test_add_entry_inserts_validates_and_restores(self):
        root = self.write_tree()
        path = root / "docs" / "map" / "annotations" / "ap.toml"
        an.add_entry(root, "ap:kmod", "field", {"struct": "Obj", "offset": 8, "name": "next",
                                                "type": "Obj *", "evidence": ["E0001"]})
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        self.assertEqual([f["name"] for f in data["program"]["kmod"]["struct"][0]["field"]], ["flags", "next"])
        an.add_entry(root, "ap:kmod", "function", {"addr": 0x100038, "name": "helper", "evidence": ["E0001"]})
        with self.assertRaises(an.LedgerError):        # an existing address needs --replace
            an.add_entry(root, "ap:kmod", "function", {"addr": 0x100038, "name": "h2", "evidence": ["E0001"]})
        an.add_entry(root, "ap:kmod", "function", {"addr": 0x100038, "name": "h2", "evidence": ["E0001"]},
                     replace=True)
        fns = tomllib.loads(path.read_text(encoding="utf-8"))["program"]["kmod"]["function"]
        self.assertEqual(sorted(f["name"] for f in fns), ["core", "h2"])
        import contextlib, io
        out = io.StringIO()
        with contextlib.redirect_stdout(out), self.assertRaises(an.LedgerError):   # F-134
            an.add_entry(root, "ap:kmod", "label", {"addr": 0x100038, "name": "h3", "evidence": ["E0042"]})
        self.assertIn("function h2", out.getvalue())
        before = path.read_text(encoding="utf-8")
        with self.assertRaises(an.LedgerError) as cm:  # evidence id without a record: rejected
            an.add_entry(root, "ap:kmod", "label", {"addr": 0x100104, "name": "x", "evidence": ["E0042"]})
        self.assertIn("E0042", str(cm.exception))
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_add_slot_into_vtable_block(self):
        root = Path(self.tmp.name)
        (root / "docs" / "map" / "annotations").mkdir(parents=True, exist_ok=True)
        path = root / "docs" / "map" / "annotations" / "fx.toml"
        path.write_text(LEDGER.replace('note:E0002', 'E0001'), encoding="utf-8")
        an.add_entry(root, "fx", "slot", {"vtable": 0x2000, "offset": 8, "name": "run", "evidence": ["E0001"]})
        vt = tomllib.loads(path.read_text(encoding="utf-8"))["vtable"][0]
        self.assertEqual([s["name"] for s in vt["slot"]], ["getFlag", "run"])

    def test_base_key_ignores_ledger_changes(self):
        ex = an.export(tomllib.loads(LEDGER), index_entries=[1, 2])
        ex2 = an.export(tomllib.loads(LEDGER.replace("execute", "run")), index_entries=[1, 2])
        self.assertNotEqual(an.ledger_hash(ex, "s"), an.ledger_hash(ex2, "s"))
        self.assertEqual(an.base_export(ex), an.base_export(ex2))


class FakeIx:
    """Words and names of a constructed image for rtti_anchors."""
    def __init__(self, words, names, vtables):
        self.w, self.n, self.v = words, names, vtables

    def word(self, a):
        return self.w.get(a)

    def name_at(self, a):
        return self.n.get(a)

    def vtables(self):
        return iter(self.v)


class RttiAnchorsTest(unittest.TestCase):
    def test_specials_typeinfos_bases_and_primary_vtable(self):
        cls, si = 0x9008, 0x9108
        words = {0x5000: cls, 0x5004: 0x6000,                       # typeinfo Base (class)
                 0x5100: si, 0x5104: 0x6100, 0x5108: 0x5000}         # typeinfo NS::D : Base (si)
        names = {0x6000: "4Base", 0x6100: "N2NS1DE"}
        vts = [{"base": cls, "rtti": "N10__cxxabiv117__class_type_infoE", "typeinfo": 0x8000, "count": 2},
               {"base": si, "rtti": "N10__cxxabiv120__si_class_type_infoE", "typeinfo": 0x8100, "count": 2},
               {"base": 0x7108, "rtti": "N2NS1DE", "typeinfo": 0x5100, "count": 2},
               {"base": 0x7208, "rtti": "N2NS1DE", "typeinfo": 0x5100, "count": 2},  # secondary
               {"base": 0x7408, "rtti": None, "typeinfo": 0x1234, "count": 3}]       # not a typeinfo
        a = an.rtti_anchors(FakeIx(words, names, vts), code_entries=[0x7300])
        self.assertEqual([s["kind"] for s in a["specials"]], ["class", "si"])
        self.assertEqual([(t["raw"], t["kind"], t["words"]) for t in a["typeinfos"]],
                         [("4Base", "class", 2), ("N2NS1DE", "si", 3)])
        self.assertEqual(a["vtables"], [{"addr": 0x7100, "raw": "N2NS1DE"}])
        # data ranges merge across gaps without code (0x7100..0x7210), never across 0x7300
        self.assertIn([0x7100, 0x7210], a["data_ranges"])
        self.assertEqual(an.merge_ranges([(0, 4), (8, 12), (16, 20)], [10], 64), [[0, 4], [16, 20]])
        self.assertEqual(an.merge_ranges([(0, 4), (8, 12)], [6], 64), [[0, 4], [8, 12]])
        json.dumps(a)


class ProjectLockTest(unittest.TestCase):
    def test_stale_lock_is_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "p.lock").write_text("x")
            (d / "p.lock~").write_text("x")
            self.assertFalse(an.project_locked(d))
            self.assertEqual(list(d.iterdir()), [])


if __name__ == "__main__":
    unittest.main()


class ApDerivedApplyTest(unittest.TestCase):
    def test_plan_ap_apply_process_or_import(self):
        rec = {"project_dir": "/d/kmods-1", "project_name": "kmods-1"}
        data = {"image": "artifacts/x/osal_uipc.ko", "base": 0x100000}
        cfg = {"ghidra_home": "/g"}
        from unittest import mock
        with mock.patch("tools.research.ghidra_mcp.resolve_analyze_headless", return_value="aH"):
            argv, files = an.plan_ap_apply(Path("/r"), "ap:osal_uipc", rec, data, cfg, imported=True)
            self.assertEqual(argv[3:6], ["-process", "osal_uipc.ko", "-recursive"])
            self.assertTrue(files["applied"].endswith("ap-osal_uipc.applied.json"))
            argv, _ = an.plan_ap_apply(Path("/r"), "ap:osal_uipc", rec, data, cfg, imported=False)
            self.assertIn("-import", argv)
            self.assertEqual(argv[argv.index("-loader-imagebase") + 1], "100000")
        self.assertEqual(set(an.AP_DERIVED.values()), {"appfw", "kmods"})
