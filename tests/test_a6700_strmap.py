"""Offline checks for the strmap query CLI (tools.research.a6700_strmap).

Every strmap is a constructed fixture in a temporary directory, with the table shapes of the two
builders (a6700_string_index ``ghidra__`` with meta; string_xref_index legacy). Nothing reads
artifacts/, so these run on a machine without local strmaps.
"""
import contextlib
import hashlib
import io
import json
from unittest import mock
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_strmap as sm

SHA_CP = hashlib.sha256(b"cpapp-b fixture").hexdigest()
SHA_OTHER = hashlib.sha256(b"other image").hexdigest()

GHIDRA_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE strings (va INTEGER PRIMARY KEY, section TEXT NOT NULL, text TEXT NOT NULL, length INTEGER);
CREATE TABLE functions (start INTEGER PRIMARY KEY, end INTEGER, name TEXT, source TEXT NOT NULL,
                        xref_count INTEGER, is_external INTEGER, is_thunk INTEGER);
CREATE TABLE refs (func_start INTEGER, site_va INTEGER NOT NULL, string_va INTEGER NOT NULL,
                   kind TEXT NOT NULL, from_function TEXT, PRIMARY KEY (site_va, string_va, kind));
CREATE INDEX refs_func ON refs(func_start);
CREATE INDEX refs_string ON refs(string_va);
"""

LEGACY_SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE strings (va INTEGER PRIMARY KEY, section TEXT NOT NULL, text TEXT NOT NULL);
CREATE TABLE functions (start INTEGER PRIMARY KEY, end INTEGER NOT NULL, name TEXT, source TEXT NOT NULL);
CREATE TABLE refs (func_start INTEGER NOT NULL, site_va INTEGER NOT NULL, string_va INTEGER NOT NULL,
                   kind TEXT NOT NULL, PRIMARY KEY (site_va, string_va, kind));
CREATE INDEX refs_func ON refs(func_start);
CREATE INDEX refs_string ON refs(string_va);
"""


def make_ghidra(path, *, project, program_path, image_base, language, sha, strings, functions, refs,
                state="analysed"):
    conn = sqlite3.connect(path)
    conn.executescript(GHIDRA_SCHEMA)
    meta = {"tool": "a6700_string_index", "tool_version": "a6700_string_index/1", "project": project,
            "program_path": program_path, "program_name": program_path.rsplit("/", 1)[-1],
            "image_base": image_base, "language": language, "executable_sha256": sha,
            "analysis_state": state, "port": "8091", "strings_truncated": "false"}
    conn.executemany("INSERT INTO meta VALUES (?, ?)", sorted(meta.items()))
    conn.executemany("INSERT INTO strings VALUES (?, ?, ?, ?)",
                     [(va, "ghidra:list_strings", text, len(text)) for va, text in strings])
    conn.executemany("INSERT INTO functions VALUES (?, ?, ?, ?, ?, ?, ?)",
                     [(start, None, name, "ghidra:find_functions", 1, 0, 0) for start, name in functions])
    conn.executemany("INSERT INTO refs VALUES (?, ?, ?, ?, ?)", refs)
    conn.commit()
    conn.close()


def make_legacy(path, *, input_path=None, strings, functions, refs):
    conn = sqlite3.connect(path)
    conn.executescript(LEGACY_SCHEMA)
    if input_path is not None:
        conn.executemany("INSERT INTO meta VALUES (?, ?)", [("input_path", input_path), ("va_mode", "elf_va")])
    conn.executemany("INSERT INTO strings VALUES (?, ?, ?)", [(va, ".rodata", text) for va, text in strings])
    conn.executemany("INSERT INTO functions VALUES (?, ?, ?, ?)",
                     [(start, start + 0x40, name, "symtab") for start, name in functions])
    conn.executemany("INSERT INTO refs VALUES (?, ?, ?, ?)", refs)
    conn.commit()
    conn.close()


class FixtureCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name) / "strmap"
        self.dir.mkdir()
        # Two copies of the same bytes in two projects, base 0x108000 (CP image).
        make_ghidra(self.dir / "ghidra__a6700-cp__cpapp-b.bin.sqlite", project="a6700-cp",
                    program_path="/cpapp-b.bin", image_base="00108000", language="ARM:LE:32:v7",
                    sha=SHA_CP,
                    strings=[(0x129937, "AdfSoundAnalyzerBase::ConvVfcMic2Ddr = %d"),
                             (0x591FC0, "dmm_module_GetConfigData"),
                             (0x129A00, "Sugilite GPU job")],
                    functions=[(0x591F04, "FUN_00591f04"), (0x600000, "thunk_FUN_00591f04")],
                    refs=[(0x591F04, 0x591F50, 0x591FC0, "PARAM", "FUN_00591f04"),
                          (0x600000, 0x600010, 0x591FC0, "DATA", "thunk_FUN_00591f04"),
                          (None, 0x600020, 0x129A00, "READ", "FUN_unresolved")])
        make_ghidra(self.dir / "ghidra__a6700-headless__cp__cpapp-b.bin.sqlite", project="a6700-headless",
                    program_path="/cp/cpapp-b.bin", image_base="00108000", language="ARM:LE:32:v7",
                    sha=SHA_CP,
                    strings=[(0x129937, "AdfSoundAnalyzerBase::ConvVfcMic2Ddr = %d")],
                    functions=[(0x129000, "FUN_00129000")],
                    refs=[(0x129000, 0x129010, 0x129937, "PARAM", "FUN_00129000")])
        # Same name, different bytes and base (e9309-style Cortex copy at base 0).
        make_ghidra(self.dir / "ghidra__a6700-headless__e9309-thumb__cpapp-b.bin.sqlite",
                    project="a6700-headless", program_path="/e9309-thumb/cpapp-b.bin", image_base="00000000",
                    language="ARM:LE:32:Cortex", sha=SHA_OTHER,
                    strings=[(0x21937, "AdfSoundAnalyzerBase::ConvVfcMic2Ddr = %d")],
                    functions=[], refs=[], state="raw")
        make_legacy(self.dir / "lib__appFw.so.sqlite", input_path="lib/appFw.so",
                    strings=[(0x8C28, "PAM pam_set_data: NULL pam handle passed")],
                    functions=[(0x28B0, "pam_set_data")],
                    refs=[(0x28B0, 0x2938, 0x8C28, "adrp+add")])
        conn = sqlite3.connect(self.dir / "scenario__no_meta.sqlite")
        conn.execute("CREATE TABLE strings (va INTEGER PRIMARY KEY, section TEXT, text TEXT)")
        conn.execute("INSERT INTO strings VALUES (1, '.rodata', 'legacy only string')")
        conn.commit()
        conn.close()
        (self.dir / "ghidra__broken.sqlite").write_bytes(b"not a sqlite file at all " * 40)
        (self.dir / "summary.json").write_text("{}")

    def tearDown(self):
        self._tmp.cleanup()

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sm.main(["--dir", str(self.dir), *argv])
        return code, out.getvalue(), err.getvalue()


class SearchTests(FixtureCase):
    def test_search_names_every_program_and_its_refs(self):
        hits, truncated = sm.search(self._programs(), pattern="dmm_module_GetConfigData", regex=False,
                                    ignore_case=False, limit=10)
        self.assertFalse(truncated)
        labels = sorted(h["label"] for h in hits)
        self.assertEqual(labels, ["a6700-cp:/cpapp-b.bin"])
        hit = hits[0]
        self.assertEqual(hit["va"], 0x591FC0)
        self.assertEqual(hit["refs_total"], 2)
        self.assertEqual(hit["refs"][0]["function"], "FUN_00591f04")
        self.assertEqual(hit["refs"][0]["function_start"], 0x591F04)

    def test_same_text_in_three_copies_keeps_three_labels(self):
        hits, _ = sm.search(self._programs(), pattern="ConvVfcMic2Ddr", regex=False, ignore_case=False, limit=10)
        self.assertEqual(sorted(h["label"] for h in hits), [
            "a6700-cp:/cpapp-b.bin", "a6700-headless:/cp/cpapp-b.bin", "a6700-headless:/e9309-thumb/cpapp-b.bin"])

    def test_regex_and_ignore_case(self):
        hits, _ = sm.search(self._programs(), pattern=r"^Sugilite\s+GPU", regex=True, ignore_case=False, limit=10)
        self.assertEqual(len(hits), 1)
        hits, _ = sm.search(self._programs(), pattern="SUGILITE", regex=False, ignore_case=True, limit=10)
        self.assertEqual(len(hits), 1)
        hits, _ = sm.search(self._programs(), pattern="SUGILITE", regex=False, ignore_case=False, limit=10)
        self.assertEqual(hits, [])

    def test_limit_truncates_and_says_so(self):
        hits, truncated = sm.search(self._programs(), pattern="AdfSound", regex=False, ignore_case=False, limit=2)
        self.assertEqual(len(hits), 2)
        self.assertTrue(truncated)

    def test_bad_regex_is_refused(self):
        with self.assertRaises(sm.StrmapError):
            sm.search(self._programs(), pattern="([", regex=True, ignore_case=False, limit=5)

    def test_program_selector_refuses_ambiguous_and_unknown_names(self):
        programs, _ = sm.discover(self.dir)
        with self.assertRaisesRegex(sm.StrmapError, "matches 3 strmaps"):
            sm.select(programs, "cpapp-b.bin")
        with self.assertRaisesRegex(sm.StrmapError, "no strmap matches"):
            sm.select(programs, "nope.bin")
        self.assertEqual([p.label for p in sm.select(programs, "a6700-cp:/cpapp-b.bin")],
                         ["a6700-cp:/cpapp-b.bin"])

    def test_single_ghidra_strmap_wins_over_legacy_copies(self):   # F-047
        g = sm.Program(file=Path("g"), kind="ghidra", label="p:/appFw.so", name="appFw.so", selectors=("appfw.so",))
        legacy = sm.Program(file=Path("l"), kind="legacy", label="legacy:lib/appFw.so",
                        name="appFw.so", selectors=("appfw.so",))
        self.assertEqual(sm.select([legacy, g], "appFw.so"), [g])

    def test_cli_search_output_has_next_step_and_placement(self):
        # The next step names a local executable when one exists; pin that lookup so the output does
        # not depend on which firmware images the machine running the test happens to have.
        patcher = mock.patch.object(sm, "_local_executable", return_value=Path("fixture-cpapp-b.bin"))
        patcher.start()
        self.addCleanup(patcher.stop)
        code, out, _ = self.run_cli("search", "dmm_module_GetConfigData", "--program", "a6700-cp:/cpapp-b.bin")
        self.assertEqual(code, 0)
        self.assertIn("[a6700-cp:/cpapp-b.bin] 0x591fc0", out)
        # Same base, other project and fixture bytes: the table entry is not applied by name.
        self.assertIn("map:  unmapped (address-map entry a6700-headless base 0x108000", out)
        self.assertIn("next: (not mapped", out)
        code, out, _ = self.run_cli("search", "ConvVfcMic2Ddr",
                                    "--program", "a6700-headless:/cp/cpapp-b.bin")
        self.assertIn("map:  ghidra 0x129937 | file-offset 0x21937", out)
        self.assertIn("a6700_disasm disasm", out)
        self.assertIn("--space ghidra --arch thumb --addr 0x129000", out)

    def test_cli_compact_is_one_line_per_hit(self):
        code, out, _ = self.run_cli("--compact", "search", "AdfSound")
        lines = [line for line in out.splitlines() if line]
        self.assertEqual(code, 0)
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(line.count("\t") == 4 for line in lines))

    def _programs(self):
        return sm.discover(self.dir)[0]


class FuncAndRefsTests(FixtureCase):
    def test_func_by_name_lists_strings_and_callers_are_marked_absent(self):
        programs, _ = sm.discover(self.dir)
        items = sm.func(sm.select(programs, "a6700-cp:/cpapp-b.bin"), "FUN_00591f04", limit=10)
        self.assertIn("FUN_00591f04", [i["name"] for i in items])
        self.assertEqual(items[0]["strings"][0]["text"], "dmm_module_GetConfigData")
        code, out, _ = self.run_cli("func", "0x591f04", "--program", "a6700-cp:/cpapp-b.bin")
        self.assertEqual(code, 0)
        self.assertIn("callers: not in strmap", out)

    def test_func_by_name_substring_also_finds_thunks(self):
        programs, _ = sm.discover(self.dir)
        items = sm.func(sm.select(programs, "a6700-cp:/cpapp-b.bin"), "FUN_00591F04", limit=10)
        self.assertEqual(sorted(i["name"] for i in items), ["FUN_00591f04", "thunk_FUN_00591f04"])

    def test_refs_by_address_lists_referencing_functions(self):
        programs, _ = sm.discover(self.dir)
        hits = sm.string_refs(programs, 0x591FC0, limit=10)
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0]["refs_total"], 2)
        self.assertEqual({r["function"] for r in hits[0]["refs"]}, {"FUN_00591f04", "thunk_FUN_00591f04"})

    def test_unresolved_reference_keeps_its_name(self):
        programs, _ = sm.discover(self.dir)
        hits = sm.string_refs(sm.select(programs, "a6700-cp:/cpapp-b.bin"), 0x129A00, limit=10)
        self.assertEqual(hits[0]["refs"][0]["function_start"], None)
        self.assertEqual(hits[0]["refs"][0]["function"], "FUN_unresolved")

    def test_cli_refs_rejects_non_hex_address(self):
        code, _, err = self.run_cli("refs", "591fc0")
        self.assertEqual(code, 2)
        self.assertIn("0x-prefixed", err)


class PlacementTests(FixtureCase):
    def test_table_program_with_same_project_and_base_is_mapped(self):
        programs, _ = sm.discover(self.dir)
        program = sm.select(programs, "a6700-headless:/cp/cpapp-b.bin")[0]
        placed = sm.locate(program, 0x129937)
        self.assertTrue(placed["mapped"])
        self.assertEqual(placed["ghidra"], 0x129937)
        self.assertEqual(placed["file_offset"], 0x21937)

    def test_same_bytes_in_another_project_are_not_mapped_by_name(self):
        programs, _ = sm.discover(self.dir)
        program = sm.select(programs, "a6700-cp:/cpapp-b.bin")[0]
        placed = sm.locate(program, 0x129937)
        # Same base as the table entry but other bytes (fixture sha) and another project: unmapped.
        self.assertFalse(placed["mapped"])
        self.assertIn("differs", placed["reason"])

    def test_base_zero_copy_is_unmapped_with_reason(self):
        programs, _ = sm.discover(self.dir)
        program = sm.select(programs, "a6700-headless:/e9309-thumb/cpapp-b.bin")[0]
        placed = sm.locate(program, 0x21937)
        self.assertFalse(placed["mapped"])
        self.assertIsNone(placed["file_offset"])

    def test_legacy_elf_va_uses_the_table_program(self):
        programs, _ = sm.discover(self.dir)
        program = sm.select(programs, "legacy:lib/appFw.so")[0]
        placed = sm.locate(program, 0x8C28)
        self.assertTrue(placed["mapped"])
        self.assertEqual(placed["ghidra"], 0x100000 + 0x8C28)


class ProgramsTests(FixtureCase):
    def test_programs_reports_identity_counts_and_warnings(self):
        programs, problems = sm.discover(self.dir)
        by_label = {p.label: p for p in programs}
        self.assertIn("a6700-cp:/cpapp-b.bin", by_label)
        self.assertIn("legacy:lib/appFw.so", by_label)
        self.assertIn("legacy:scenario__no_meta", by_label)
        cp = by_label["a6700-cp:/cpapp-b.bin"]
        self.assertEqual(cp.counts["strings"], 3)
        self.assertTrue(any("same name as 2 other" in w for w in cp.warnings))
        self.assertTrue(any("same executable sha256" in w for w in cp.warnings))
        e9309 = by_label["a6700-headless:/e9309-thumb/cpapp-b.bin"]
        self.assertTrue(any("analysis_state=raw" in w for w in e9309.warnings))
        scen = by_label["legacy:scenario__no_meta"]
        self.assertTrue(any("no meta table" in w for w in scen.warnings))
        self.assertTrue(any(p.startswith("ghidra__broken.sqlite: unreadable") for p in problems), problems)
        self.assertNotIn("summary.json", {p.file.name for p in programs})

    def test_programs_footer_counts_legacy_and_ghidra(self):
        code, out, _ = self.run_cli("programs")
        self.assertEqual(code, 0)
        self.assertIn("ghidra (project and path in meta)", out)
        self.assertIn("legacy (identity by input path", out)


class ReadOnlyAndFailClosedTests(FixtureCase):
    def test_missing_directory_fails_closed_with_rebuild_hint(self):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = sm.main(["--dir", str(self.dir / "absent"), "programs"])
        self.assertEqual(code, 2)
        self.assertIn("strmap directory not found", err.getvalue())
        self.assertIn("a6700_string_index build", err.getvalue())
        self.assertIn("section 2.10", err.getvalue())

    def test_open_is_read_only_and_queries_leave_files_unchanged(self):
        before = {p.name: (p.stat().st_mtime_ns, p.stat().st_size) for p in self.dir.iterdir()}
        self.run_cli("search", "AdfSound")
        self.run_cli("func", "FUN_00591f04")
        self.run_cli("export", "--json", "dmm")
        after = {p.name: (p.stat().st_mtime_ns, p.stat().st_size) for p in self.dir.iterdir()}
        self.assertEqual(before, after)
        conn = sm.open_ro(self.dir / "ghidra__a6700-cp__cpapp-b.bin.sqlite")
        try:
            with self.assertRaises(sqlite3.OperationalError):
                conn.execute("INSERT INTO strings VALUES (99, 'x', 'y', 1)")
                conn.commit()
        finally:
            conn.close()

    def test_no_sidecar_files_are_created(self):
        self.run_cli("programs")
        names = sorted(p.name for p in self.dir.iterdir())
        self.assertFalse([n for n in names if n.endswith(("-journal", "-wal", "-shm"))])


class ExportTests(FixtureCase):
    def test_export_search_is_valid_json_with_hits(self):
        code, out, _ = self.run_cli("export", "--json", "ConvVfc")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["query"], "ConvVfc")
        self.assertEqual(len(payload["hits"]), 3)
        self.assertFalse(payload["truncated"])
        self.assertIn("placed", payload["hits"][0])

    def test_export_catalog_without_pattern(self):
        code, out, _ = self.run_cli("export", "--json")
        self.assertEqual(code, 0)
        payload = json.loads(out)
        labels = {p["label"] for p in payload["programs"]}
        self.assertIn("a6700-cp:/cpapp-b.bin", labels)

    def test_export_requires_json_flag(self):
        with self.assertRaises(SystemExit):
            self.run_cli("export", "dmm")


if __name__ == "__main__":
    unittest.main()
