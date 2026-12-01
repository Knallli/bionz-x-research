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


if __name__ == "__main__":
    unittest.main()
