"""Offline tests for the A6700 call-graph side-cars (tools.research.a6700_calls) and their query.

Every fixture is constructed in artifacts/tests/a6700_calls (no artifacts/ dependence, no Ghidra).
"""
import contextlib
import hashlib
import io
import shutil
import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import a6700_calls as calls
from tools.research import a6700_string_index as si
from tools.research import a6700_strmap as strmap

BASE = 0x400000
FUNC_A, FUNC_B, FUNC_C = BASE, BASE + 0x10, BASE + 0x20


def _bl(pc, target):
    return struct.pack("<I", 0x94000000 | (((target - pc) >> 2) & 0x3FFFFFF))


def _b(pc, target):
    return struct.pack("<I", 0x14000000 | (((target - pc) >> 2) & 0x3FFFFFF))


RET = struct.pack("<I", 0xD65F03C0)
BLR_X8 = struct.pack("<I", 0xD63F0100)


def _image() -> bytes:
    # A: bl B ; ret   B: b C (pad)   C: blr x8 ; ret      (AArch64, 4-byte instructions)
    code = {}
    code[FUNC_A] = _bl(FUNC_A, FUNC_B) + RET
    code[FUNC_B] = _b(FUNC_B, FUNC_C) + b"\x1f\x20\x03\xd5" * 2
    code[FUNC_C] = BLR_X8 + RET
    blob = bytearray(0x30)
    for start, data in code.items():
        blob[start - BASE:start - BASE + len(data)] = data
    return bytes(blob)


class CallsFixture(unittest.TestCase):
    def setUp(self):
        root = PROJECT_ROOT / "artifacts" / "tests" / "a6700_calls"
        root.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="case-", dir=root))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.binary = self.dir / "image.bin"
        self.image = _image()
        self.binary.write_bytes(self.image)
        self.strmap = self.dir / "ghidra__fixture-proj__image.bin.sqlite"
        self._write_strmap(sha=hashlib.sha256(self.image).hexdigest())

    def _write_strmap(self, sha: str, built: str = "2026-01-01T00:00:00+00:00"):
        if self.strmap.exists():
            self.strmap.unlink()
        conn = sqlite3.connect(self.strmap)
        conn.executescript(si.SCHEMA)
        meta = {"tool": "a6700_string_index", "project": "fixture-proj", "program_path": "/image.bin",
                "language": "AARCH64:LE:64:v8A", "image_base": f"{BASE:08x}", "built_utc": built,
                "executable_sha256": sha}
        conn.executemany("INSERT INTO meta VALUES (?, ?)", sorted(meta.items()))
        for start, name in ((FUNC_A, "FUN_00400000"), (FUNC_B, "FUN_00400010"), (FUNC_C, "FUN_00400020")):
            conn.execute("INSERT INTO functions VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (start, None, name, "ghidra:find_functions", 0, 0, 0))
        conn.commit()
        conn.close()


class ClassifyTests(unittest.TestCase):
    def test_arm64_forms(self):
        self.assertEqual(calls.classify("arm64", "bl", "#0x400010"), ("call", 0x400010))
        self.assertEqual(calls.classify("arm64", "b", "#0x400020"), ("branch", 0x400020))
        self.assertEqual(calls.classify("arm64", "blr", "x8"), ("indirect-call", None))
        self.assertIsNone(calls.classify("arm64", "b.eq", "#0x400020"))  # conditional: not an edge

    def test_thumb_and_arm_forms(self):
        self.assertEqual(calls.classify("thumb", "bl", "#0x108a4c"), ("call", 0x108A4C))
        self.assertEqual(calls.classify("thumb", "blx", "r3"), ("indirect-call", None))
        self.assertEqual(calls.classify("thumb", "b.w", "#0x108100"), ("branch", 0x108100))
        self.assertEqual(calls.classify("thumb", "bx", "r3"), ("indirect-jump", None))
        self.assertIsNone(calls.classify("thumb", "bx", "lr"))  # return
        self.assertEqual(calls.classify("arm", "bleq", "#0x108000"), ("call", 0x108000))
        self.assertIsNone(calls.classify("arm", "beq", "#0x108000"))

    def test_ghidra_reference_kinds(self):
        self.assertEqual(calls.ref_kind("UNCONDITIONAL_CALL"), "call")
        self.assertEqual(calls.ref_kind("CONDITIONAL_JUMP"), "branch")
        self.assertEqual(calls.ref_kind("COMPUTED_JUMP"), "computed")
        self.assertEqual(calls.ref_kind("DATA"), "data")

    def test_sidecar_name(self):
        path = Path("/x/ghidra__p__a.so.sqlite")
        self.assertEqual(calls.sidecar_path(path).name, "ghidra__p__a.so.calls.sqlite")
        with self.assertRaises(calls.CallsError):
            calls.sidecar_path(Path("/x/ghidra__p__a.so.calls.sqlite"))


class BuildTests(CallsFixture):
    def test_capstone_edges_and_indirect_site(self):
        result = calls.build(self.strmap, self.binary, "arm64")
        self.assertEqual(result["counts"]["calls"], 1)
        self.assertEqual(result["counts"]["branches"], 1)
        self.assertEqual(result["counts"]["indirect_sites"], 1)
        conn = sqlite3.connect(calls.sidecar_path(self.strmap))
        rows = conn.execute("SELECT site_va, caller_start, callee_va, kind FROM calls ORDER BY site_va").fetchall()
        self.assertEqual(rows, [(FUNC_A, FUNC_A, FUNC_B, "call"), (FUNC_B, FUNC_B, FUNC_C, "branch")])
        indirect = conn.execute("SELECT site_va, caller_start, mnemonic FROM indirect_sites").fetchall()
        self.assertEqual(indirect, [(FUNC_C, FUNC_C, "blr")])
        conn.close()

    def test_refuses_wrong_image_and_overwrite(self):
        self._write_strmap(sha="0" * 64)
        with self.assertRaisesRegex(calls.CallsError, "differs from the strmap"):
            calls.build(self.strmap, self.binary, "arm64")
        self._write_strmap(sha=hashlib.sha256(self.image).hexdigest())
        calls.build(self.strmap, self.binary, "arm64")
        with self.assertRaisesRegex(calls.CallsError, "refusing to overwrite"):
            calls.build(self.strmap, self.binary, "arm64")
        calls.build(self.strmap, self.binary, "arm64", replace=True)

    def test_refuses_missing_arch(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            calls.main(["build", "--strmap", str(self.strmap), "--binary", str(self.binary)])

    def test_strmap_itself_is_not_modified(self):
        before = self.strmap.read_bytes()
        calls.build(self.strmap, self.binary, "arm64")
        self.assertEqual(self.strmap.read_bytes(), before)


class QueryTests(CallsFixture):
    def setUp(self):
        super().setUp()
        calls.build(self.strmap, self.binary, "arm64")

    def _callgraph(self, target, direction, depth=1, program="fixture-proj:/image.bin"):
        programs, _ = strmap.discover(self.dir)
        return strmap.callgraph(programs, target, direction=direction, depth=depth, limit=50,
                                program_text=program)

    def test_discover_ignores_sidecar(self):
        programs, problems = strmap.discover(self.dir)
        self.assertEqual(len(programs), 1)
        self.assertEqual(problems, [])

    def test_callers_depth_and_names(self):
        result = self._callgraph("FUN_00400010", "callers", depth=2)[0]
        self.assertEqual([(e["depth"], e["site"], e["caller"]) for e in result["edges"]], [(1, FUNC_A, FUNC_A)])
        text = strmap.format_callgraph([result], compact=False)
        self.assertIn("callers of FUN_00400010", text)
        self.assertIn("<- FUN_00400000", text)
        self.assertIn("disasm: ", text)  # no local executable in the fixture: the reason is printed
        self.assertIn("limits:", text)

    def test_callees_depth_two_follows_branch(self):
        result = self._callgraph("FUN_00400000", "callees", depth=2)[0]
        pairs = [(e["depth"], e["callee"], e["kind"]) for e in result["edges"]]
        self.assertEqual(pairs, [(1, FUNC_B, "call"), (2, FUNC_C, "branch")])
        self.assertEqual(result["indirect_in_target"], 0)
        self.assertEqual(self._callgraph("FUN_00400020", "callees")[0]["indirect_in_target"], 1)

    def test_strmap_without_sidecar_says_so(self):
        calls.sidecar_path(self.strmap).unlink()
        result = self._callgraph("FUN_00400000", "callees")[0]
        self.assertEqual(result["error"], "no call graph in this strmap, rebuild or use a6700_disasm xrefs")

    def test_stale_sidecar_is_reported_not_used(self):
        self._write_strmap(sha=hashlib.sha256(self.image).hexdigest(), built="2026-02-02T00:00:00+00:00")
        out = self._callgraph("FUN_00400000", "callees")[0]
        self.assertIn("different build", out["error"])
        self.assertNotIn("edges", out)

    def test_depth_and_limit_bounds(self):
        with self.assertRaises(strmap.StrmapError):
            self._callgraph("FUN_00400000", "callees", depth=0)
        with self.assertRaises(strmap.StrmapError):
            self._callgraph("FUN_00400000", "callees", depth=strmap.CALLS_DEPTH_MAX + 1)

    def test_cli_compact_output(self):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = strmap.main(["--dir", str(self.dir), "callees", "FUN_00400000",
                                "--program", "fixture-proj:/image.bin", "--compact"])
        self.assertEqual(code, 0)
        self.assertIn("\tcall\t-> FUN_00400010", buffer.getvalue())


# ---- ELF relocations and pointer tables (constructed AArch64 shared object) --------------------

ELF_BASE = 0x400000                       # strmap image base; strmap address = ELF address + ELF_BASE
ELF_FUN_A, ELF_FUN_B = 0x1000, 0x1010     # ELF addresses of two function starts in .text
NAME_VA, TYPEINFO_VA = 0x2000, 0x3000     # mangled class name string, abi typeinfo struct
VTABLE_VA = 0x3030                        # vtable address point (offset-to-top at 0x3020, typeinfo at 0x3028)
RUN_VA = 0x3100                           # a plain pointer run with no typeinfo
IMAGE_SIZE = 0x3400
ABI_VPTR = b"_ZTVN10__cxxabiv120__si_class_type_infoE"
PURE = b"__cxa_pure_virtual"
R_ABS64, R_RELATIVE = 257, 1027


def _elf_object() -> bytes:
    """ELF64 AArch64 ET_DYN with one PT_LOAD (vaddr == file offset) and the sections the scan reads."""
    image = bytearray(IMAGE_SIZE)
    ret = struct.pack("<I", 0xD65F03C0)
    image[ELF_FUN_A:ELF_FUN_A + 4] = ret
    image[ELF_FUN_B:ELF_FUN_B + 4] = ret
    image[NAME_VA:NAME_VA + 14] = b"N5model4TestE\0"
    dynstr = b"\0" + ABI_VPTR + b"\0" + PURE + b"\0"
    name_abi, name_pure = dynstr.index(ABI_VPTR), dynstr.index(PURE)
    dynsym = bytes(24) + struct.pack("<IBBHQQ", name_abi, 0x11, 0, 0, 0, 0) \
        + struct.pack("<IBBHQQ", name_pure, 0x12, 0, 0, 0, 0)
    relas = [(TYPEINFO_VA, R_ABS64, 1, 0), (TYPEINFO_VA + 8, R_RELATIVE, 0, NAME_VA),
             (VTABLE_VA - 8, R_RELATIVE, 0, TYPEINFO_VA), (VTABLE_VA, R_RELATIVE, 0, ELF_FUN_A),
             (VTABLE_VA + 8, R_RELATIVE, 0, ELF_FUN_B), (VTABLE_VA + 16, R_ABS64, 2, 0),
             (VTABLE_VA + 24, R_RELATIVE, 0, NAME_VA), (RUN_VA, R_RELATIVE, 0, ELF_FUN_B),
             (RUN_VA + 8, R_RELATIVE, 0, ELF_FUN_A)]
    rela = b"".join(struct.pack("<QQq", off, (sym << 32) | kind, add) for off, kind, sym, add in relas)
    names = b"\0.text\0.rodata\0.data.rel.ro\0.rela.dyn\0.dynsym\0.dynstr\0.shstrtab\0"
    placed = {}
    for label, data in (("rela", rela), ("dynsym", dynsym), ("dynstr", dynstr), ("names", names)):
        placed[label] = len(image)
        image += data + b"\0" * (-len(data) % 8)
    shoff = len(image)

    def name_at(text: str) -> int:
        return names.index(b"\0" + text.encode() + b"\0") + 1

    # (name, type, flags, address, offset, size, link, info, align, entsize)
    sections = [
        (".text", 1, 0x6, 0x1000, 0x1000, 0x20, 0, 0, 4, 0),
        (".rodata", 1, 0x2, 0x2000, 0x2000, 0x100, 0, 0, 1, 0),
        (".data.rel.ro", 1, 0x3, 0x3000, 0x3000, 0x200, 0, 0, 8, 0),
        (".rela.dyn", 4, 0x2, 0, placed["rela"], len(rela), 5, 0, 8, 24),
        (".dynsym", 11, 0x2, 0, placed["dynsym"], len(dynsym), 6, 1, 8, 24),
        (".dynstr", 3, 0x2, 0, placed["dynstr"], len(dynstr), 0, 0, 1, 0),
        (".shstrtab", 3, 0, 0, placed["names"], len(names), 0, 0, 1, 0),
    ]
    headers = bytes(64)  # null section
    for name, typ, flags, addr, off, size, link, info, align, entsize in sections:
        headers += struct.pack("<IIQQQQIIQQ", name_at(name), typ, flags, addr, off, size, link, info,
                               align, entsize)
    image += headers
    ehdr = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01" + bytes(9), 3, 183, 1, 0, 64, shoff,
                       0, 64, 56, 1, 64, len(sections) + 1, len(sections) + 0)
    phdr = struct.pack("<IIQQQQQQ", 1, 7, 0, 0, 0, IMAGE_SIZE, IMAGE_SIZE, 0x1000)
    image[0:64] = ehdr
    image[64:120] = phdr
    return bytes(image)


class RelocFixture(unittest.TestCase):
    def setUp(self):
        root = PROJECT_ROOT / "artifacts" / "tests" / "a6700_calls"
        root.mkdir(parents=True, exist_ok=True)
        self.dir = Path(tempfile.mkdtemp(prefix="reloc-", dir=root))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.binary = self.dir / "libfixture.so"
        self.image = _elf_object()
        self.binary.write_bytes(self.image)
        self.strmap = self.dir / "ghidra__fixture-proj__libfixture.so.sqlite"
        conn = sqlite3.connect(self.strmap)
        conn.executescript(si.SCHEMA)
        meta = {"tool": "a6700_string_index", "project": "fixture-proj", "program_path": "/libfixture.so",
                "language": "AARCH64:LE:64:v8A", "image_base": f"{ELF_BASE:08x}",
                "built_utc": "2026-01-01T00:00:00+00:00",
                "executable_sha256": hashlib.sha256(self.image).hexdigest()}
        conn.executemany("INSERT INTO meta VALUES (?, ?)", sorted(meta.items()))
        for start in (ELF_BASE + ELF_FUN_A, ELF_BASE + ELF_FUN_B):
            conn.execute("INSERT INTO functions VALUES (?, ?, ?, ?, ?, ?, ?)",
                         (start, None, f"FUN_{start:08x}", "ghidra:find_functions", 0, 0, 0))
        conn.commit()
        conn.close()
        calls.build(self.strmap, self.binary, "arm64")
        self.side = calls.open_calls(self.strmap)
        self.addCleanup(self.side.close)

    def test_scan_finds_pointer_slots_and_vtable(self):
        starts = [ELF_BASE + ELF_FUN_A, ELF_BASE + ELF_FUN_B]
        ranges = [(0x1000, ELF_BASE + 0x1000, 0x20, ".text")]
        relocs, edges, vtables, counts = calls.scan_relocs(self.binary, ranges, ELF_BASE, starts)
        self.assertEqual(counts["relative"], 7)
        self.assertEqual(counts["abs64_import"], 2)
        self.assertEqual(counts["typeinfo"], 1)
        self.assertEqual(vtables, [(VTABLE_VA + ELF_BASE, TYPEINFO_VA + ELF_BASE, "N5model4TestE", 3)])
        sites = sorted((slot, callee) for slot, _c, callee, _s, kind, _m in edges if kind == "data-ref")
        self.assertEqual(sites, sorted([(VTABLE_VA + 8 + ELF_BASE, ELF_BASE + ELF_FUN_B),
                                        (RUN_VA + ELF_BASE, ELF_BASE + ELF_FUN_B),
                                        (VTABLE_VA + ELF_BASE, ELF_BASE + ELF_FUN_A),
                                        (RUN_VA + 8 + ELF_BASE, ELF_BASE + ELF_FUN_A)]))

    def test_pointer_table_vtable_and_run(self):
        vt = calls.pointer_table(self.side, VTABLE_VA + 8 + ELF_BASE)
        self.assertEqual((vt["kind"], vt["index"], vt["entries"]), ("vtable", 1, 3))
        self.assertEqual(vt["class_name"], "N5model4TestE")
        self.assertEqual(vt["members"][2]["symbol"], PURE.decode())
        self.assertIsNone(vt["members"][2]["target"])
        run = calls.pointer_table(self.side, RUN_VA + ELF_BASE)
        self.assertEqual((run["kind"], run["index"], run["entries"]), ("pointer run", 0, 2))
        self.assertIsNone(run["class_name"])

    def test_callers_show_pointer_table_and_neighbours(self):
        programs, _ = strmap.discover(self.dir)
        result = strmap.callgraph(programs, f"FUN_{ELF_BASE + ELF_FUN_B:08x}", direction="callers", depth=1,
                                  limit=50, program_text="fixture-proj:/libfixture.so")[0]
        kinds = sorted(e["kind"] for e in result["edges"])
        self.assertEqual(kinds, ["data-ref", "data-ref"])
        text = strmap.format_callgraph([result], compact=False)
        self.assertIn(f"via pointer table slot 0x{VTABLE_VA + 8 + ELF_BASE:x}", text)
        self.assertIn("vtable of N5model4TestE", text)
        self.assertIn("<- this slot", text)
        self.assertIn("import __cxa_pure_virtual", text)
        self.assertIn("(a pointer, not a call site)", text)
        self.assertNotIn("disasm:", text.split("data-ref")[1].split("\n")[0])
        compact = strmap.format_callgraph([result], compact=True)
        self.assertIn("via pointer table", compact)

    def test_summary_counts_relocations(self):
        summary = calls.side_summary(self.side)
        self.assertEqual(summary["relocs"], 9)  # 7 RELATIVE + 2 ABS64 imports
        self.assertEqual(summary["vtables"], 1)
        self.assertEqual(summary["data_ref_edges"], 4)


if __name__ == "__main__":
    unittest.main()

