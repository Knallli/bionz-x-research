"""Offline checks for the Ghidra strmap builder, the dump index and the manifest's meta matching.

Every server is a constructed fake transport: a dict of answers keyed by endpoint, recording every
call. No socket is opened, no Ghidra is started, and every output goes to a temporary directory.
"""
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_dump_index as dump_index
from tools.research import a6700_ghidra_manifest as manifest
from tools.research import a6700_string_index as sidx


class FakeGhidra:
    """Answers the read endpoints from a small program model; records every call."""

    def __init__(self, *, open_programs=None, strings=(), functions=(), xrefs=None, token="t0",
                 unsaved=False, moving_token=False, open_reply_count=None, closed=None):
        self.open_programs = list(open_programs or [])
        self.strings = list(strings)
        self.functions = list(functions)
        self.xrefs = dict(xrefs or {})  # address -> list of refs
        self.token = token
        self.unsaved = unsaved
        self.moving_token = moving_token
        self.token_reads = 0
        self.closed = dict(closed or {})  # path -> entry opened by open_program
        self.calls = []

    def __call__(self, method, endpoint, params):
        self.calls.append((method, endpoint, dict(params)))
        if endpoint == "/list_open_programs":
            return {"programs": list(self.open_programs), "count": len(self.open_programs)}
        if endpoint == "/get_change_token":
            self.token_reads += 1
            token = self.token if not self.moving_token else f"{self.token}:{self.token_reads}"
            return {"program": params["program"], "token": token, "unsaved_changes": self.unsaved}
        if endpoint == "/get_program_options":
            return {"group": params.get("group"), "options": []}
        if endpoint == "/list_strings":
            offset, limit = int(params.get("offset", 0)), int(params["limit"])
            page = self.strings[offset:offset + limit]
            return {"strings": page, "count": len(page), "total": len(self.strings)}
        if endpoint == "/find_functions":
            offset, limit = int(params.get("offset", 0)), int(params["limit"])
            page = self.functions[offset:offset + limit]
            return {"functions": page, "count": len(page), "total": len(self.functions)}
        if endpoint == "/get_xrefs_to":
            limit = int(params["limit"])
            if "addresses" in params:
                return {"references_by_address": {a: list(self.xrefs.get(a, []))
                                                  for a in params["addresses"].split(",")},
                        "count": len(params["addresses"].split(","))}
            refs = self.xrefs.get(params["address"], [])
            offset = int(params.get("offset", 0))
            page = refs[offset:offset + limit]
            return {"references": page, "count": len(page), "total": len(refs)}
        if method == "POST" and endpoint == "/open_program":
            entry = self.closed.pop(params["path"], None)
            if entry is None:
                raise sidx.StrmapError(f"no closed program {params['path']} in fake")
            self.open_programs.append(entry)
            return {"success": True, "path": params["path"], "function_count": entry["function_count"]}
        if method == "POST" and endpoint == "/close_program":
            self.open_programs = [p for p in self.open_programs if p["path"] != params["name"]]
            return {"success": True, "closed_count": 1}
        raise AssertionError(f"unexpected call {method} {endpoint} {params}")

    def posts(self):
        return [(e, p) for m, e, p in self.calls if m == "POST"]


PROG = {"path": "/cp/cpapp-b.bin", "name": "cpapp-b.bin", "language": "ARM:LE:32:v7",
        "image_base": "00108000", "executable_path": "/nonexistent/cpapp-b.bin", "function_count": 3}


def small_program(**overrides):
    strings = [
        {"address": "00129000", "value": "alpha", "length": 5},
        {"address": "00129010", "value": "beta", "length": 4},
        {"address": "00129010", "value": "beta-dup", "length": 8},  # duplicate address
        {"address": "00129020", "value": "gamma", "length": 5},
    ]
    functions = [
        {"name": "FUN_00108000", "address": "00108000", "xref_count": 1},
        {"name": "FUN_00108010", "address": "00108010", "xref_count": 2},
        {"name": "FUN_00108010", "address": "00108020", "xref_count": 0},  # duplicate name
    ]
    xrefs = {
        "00129000": [{"from_address": "00108004", "type": "DATA", "from_function": "FUN_00108000"},
                     {"from_address": "00108040", "type": "PARAM", "from_function": "FUN_00108010"}],
        "00129010": [{"from_address": "00108012", "type": "READ", "from_function": "FUN_00108010"}],
        "00129020": [{"from_address": "00108011", "type": "DATA", "from_function": "FUN_00108010"},
                     {"from_address": "00108021", "type": "DATA", "from_function": "FUN_00108010"},
                     {"from_address": "Entry Point", "type": "EXTERNAL", "from_function": None}],
    }
    values = {"strings": strings, "functions": functions, "xrefs": xrefs}
    values.update(overrides)
    return values


class ParsingTests(unittest.TestCase):
    def test_default_space_hex_only(self):
        self.assertEqual(sidx._parse_va("00108000"), 0x108000)
        self.assertIsNone(sidx._parse_va("Entry Point"))
        self.assertIsNone(sidx._parse_va("mem:1000"))
        self.assertIsNone(sidx._parse_va(""))

    def test_kernel_addresses_round_trip_through_signed_storage(self):
        kernel = 0xFFFFFF80084B0000
        stored = sidx.db_int(kernel)
        self.assertLess(stored, 0)
        self.assertEqual(stored & ((1 << 64) - 1), kernel)
        self.assertEqual(sidx.db_int(0x108000), 0x108000)
        self.assertIsNone(sidx.db_int(None))

    def test_db_name_keeps_project_and_path(self):
        self.assertEqual(sidx.db_name("a6700-headless", "/cp/cpapp-b.bin"),
                         "ghidra__a6700-headless__cp__cpapp-b.bin.sqlite")
        self.assertNotEqual(sidx.db_name("a6700-cp", "/cpapp-b.bin"),
                            sidx.db_name("a6700-headless", "/cp/cpapp-b.bin"))


class AllowlistTests(unittest.TestCase):
    def test_refuses_writes_and_unlisted_reads(self):
        client = sidx.Client(8089, transport=FakeGhidra())
        with self.assertRaises(sidx.StrmapError):
            client.get("/save_program", program="/cp/cpapp-b.bin")
        with self.assertRaises(sidx.StrmapError):
            client.post("/save_program", program="/cp/cpapp-b.bin")
        with self.assertRaises(sidx.StrmapError):
            client.post("/open_program", path="/x")  # no explicit auto_analyze
        with self.assertRaises(sidx.StrmapError):
            client.post("/close_program", name="/x", save="true")
        with self.assertRaises(sidx.StrmapError):
            client.get("/rename_function", program="/x")

    def test_allowed_calls_pass_through(self):
        fake = FakeGhidra(open_programs=[dict(PROG)], closed={"/x": dict(PROG)})
        client = sidx.Client(8089, transport=fake)
        client.get("/list_open_programs")
        client.post("/open_program", path="/x", auto_analyze="false")
        client.post("/close_program", name="/x", save="false")
        self.assertEqual([c[1] for c in fake.calls], ["/list_open_programs", "/open_program", "/close_program"])


class CollectTests(unittest.TestCase):
    def _collect(self, fake, **kwargs):
        client = sidx.Client(8089, transport=fake)
        identity = {"port": 8089, "project": "a6700-headless", "program_path": "/cp/cpapp-b.bin"}
        analysis = {"analysis_state": "analysed", "function_count_at_open": 3,
                    "opened_by_tool": False, "analysed_by_tool": False}
        options = dict(max_strings=None, page=2, xref_batch=2, xref_limit=1000)
        options.update(kwargs)
        return sidx.collect(client, "/cp/cpapp-b.bin", identity=identity, analysis=analysis, **options)

    def test_counts_duplicates_ambiguous_names_and_non_address_sources(self):
        fake = FakeGhidra(open_programs=[dict(PROG)], **small_program())
        result = self._collect(fake)
        counts = result["counts"]
        self.assertEqual(counts["strings_total"], 4)
        self.assertEqual(counts["strings_in_default_space"], 3)
        self.assertEqual(counts["strings_duplicate_address_skipped"], 1)
        self.assertEqual(counts["functions_duplicate_names"], 1)
        self.assertEqual(counts["refs"], 5)
        self.assertEqual(counts["refs_non_address_source_skipped"], 1)
        # FUN_00108010 is ambiguous: its refs keep a NULL func_start, counted separately.
        self.assertEqual(counts["refs_from_function_ambiguous_name"], 4)
        self.assertEqual(counts["refs_from_function_unresolved"], 0)
        resolved = [r for r in result["refs"] if r[4] == "FUN_00108000"]
        self.assertEqual(resolved[0][0], 0x108000)

    def test_only_reads_are_sent(self):
        fake = FakeGhidra(open_programs=[dict(PROG)], **small_program())
        self._collect(fake)
        self.assertEqual(fake.posts(), [])
        self.assertTrue(all(m == "GET" for m, _, _ in fake.calls))

    def test_token_movement_during_reads_fails_closed(self):
        fake = FakeGhidra(open_programs=[dict(PROG)], moving_token=True, **small_program())
        with self.assertRaises(sidx.StrmapError):
            self._collect(fake)

    def test_refs_at_the_limit_are_paged_on_their_own(self):
        many = [{"from_address": f"0010{i:04x}", "type": "DATA", "from_function": "FUN_00108000"}
                for i in range(5)]
        fake = FakeGhidra(open_programs=[dict(PROG)], **small_program(xrefs={"00129000": many}))
        result = self._collect(fake, xref_limit=2)
        self.assertEqual(result["counts"]["refs"], 5)
        single_calls = [p for m, e, p in fake.calls if e == "/get_xrefs_to" and "address" in p]
        self.assertGreaterEqual(len(single_calls), 3)

    def test_string_bound_is_recorded_as_truncation(self):
        fake = FakeGhidra(open_programs=[dict(PROG)], **small_program())
        result = self._collect(fake, max_strings=2)
        self.assertTrue(result["counts"]["strings_truncated"])
        self.assertEqual(result["counts"]["strings_read"], 2)


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "strmap"

    def tearDown(self):
        self.tmp.cleanup()

    def test_open_program_is_refused_unless_asked(self):
        fake = FakeGhidra(open_programs=[], closed={"/cp/cpapp-b.bin": dict(PROG)}, **small_program())
        client = sidx.Client(8089, transport=fake)
        with self.assertRaises(sidx.StrmapError):
            sidx.build(client, "/cp/cpapp-b.bin", self.out, open_if_closed=False, analyze=False,
                       max_strings=None, page=2, xref_batch=2, xref_limit=10)
        self.assertFalse(self.out.exists())

    def test_closed_program_opened_then_closed_without_save(self):
        fake = FakeGhidra(open_programs=[], closed={"/cp/cpapp-b.bin": dict(PROG, function_count=0)},
                          **small_program())
        client = sidx.Client(8089, transport=fake)
        report = sidx.build(client, "/cp/cpapp-b.bin", self.out, open_if_closed=True, analyze=False,
                            max_strings=None, page=2, xref_batch=2, xref_limit=10)
        self.assertEqual(fake.posts()[0][0], "/open_program")
        self.assertEqual(fake.posts()[0][1]["auto_analyze"], "false")
        self.assertEqual(fake.posts()[-1], ("/close_program", {"name": "/cp/cpapp-b.bin", "save": "false"}))
        self.assertTrue(report["opened_by_tool"])
        self.assertEqual(report["analysis_state"], "raw")

    def test_analyze_refuses_a_program_already_open(self):
        fake = FakeGhidra(open_programs=[dict(PROG)], **small_program())
        client = sidx.Client(8089, transport=fake)
        with self.assertRaises(sidx.StrmapError):
            sidx.build(client, "/cp/cpapp-b.bin", self.out, open_if_closed=True, analyze=True,
                       max_strings=None, page=2, xref_batch=2, xref_limit=10)

    def test_existing_output_is_never_replaced(self):
        fake = FakeGhidra(open_programs=[dict(PROG)], **small_program())
        client = sidx.Client(8089, transport=fake)
        report = sidx.build(client, "/cp/cpapp-b.bin", self.out, open_if_closed=False, analyze=False,
                            max_strings=None, page=2, xref_batch=2, xref_limit=10)
        before = Path(report["path"]).read_bytes()
        with self.assertRaises(sidx.StrmapError):
            sidx.build(client, "/cp/cpapp-b.bin", self.out, open_if_closed=False, analyze=False,
                       max_strings=None, page=2, xref_batch=2, xref_limit=10)
        self.assertEqual(Path(report["path"]).read_bytes(), before)

    def test_written_strmap_has_identity_meta_and_consistent_rows(self):
        fake = FakeGhidra(open_programs=[dict(PROG)], **small_program())
        client = sidx.Client(8089, transport=fake)
        report = sidx.build(client, "/cp/cpapp-b.bin", self.out, open_if_closed=False, analyze=False,
                            max_strings=None, page=2, xref_batch=2, xref_limit=10)
        self.assertEqual(Path(report["path"]).name, "ghidra__a6700-headless__cp__cpapp-b.bin.sqlite")
        connection = sqlite3.connect(f"file:{report['path']}?mode=ro", uri=True)
        try:
            meta = dict(connection.execute("SELECT key, value FROM meta").fetchall())
            self.assertEqual(meta["program_path"], "/cp/cpapp-b.bin")
            self.assertEqual(meta["project"], "a6700-headless")
            self.assertEqual(meta["image_base"], "00108000")
            self.assertEqual(meta["language"], "ARM:LE:32:v7")
            self.assertIn("int64_twos_complement", meta["va_encoding"])
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM refs WHERE string_va NOT IN (SELECT va FROM strings)").fetchone()[0], 0)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM functions WHERE end IS NOT NULL").fetchone()[0], 0)
        finally:
            connection.close()
        rows = sidx.summary(self.out)
        self.assertEqual(rows[0]["refs"], report["refs"])

    def test_summary_is_read_only_and_lists_only_ghidra_files(self):
        self.out.mkdir(parents=True)
        (self.out / "lib__appFw.so.sqlite").write_bytes(b"not ours")
        self.assertEqual(sidx.summary(self.out), [])


class ManifestMetaMatchTests(unittest.TestCase):
    """Two programs named cpapp-b.bin must not share one strmap; the meta names the match."""

    def test_meta_match_wins_over_bare_name(self):
        with tempfile.TemporaryDirectory() as tmp:
            strmap_dir = Path(tmp) / "strmap"
            fake = FakeGhidra(open_programs=[dict(PROG)], **small_program())
            report = sidx.build(sidx.Client(8089, transport=fake), "/cp/cpapp-b.bin", strmap_dir,
                                open_if_closed=False, analyze=False, max_strings=None, page=2,
                                xref_batch=2, xref_limit=10)
            (strmap_dir / "lib__cpapp-b.bin.sqlite").write_bytes(b"")  # legacy, same bare name, no meta
            built = manifest.ghidra_strmap_index(strmap_dir)
            self.assertEqual(built[("a6700-headless", "/cp/cpapp-b.bin")]["file"], Path(report["path"]).name)
            self.assertEqual(built[("a6700-headless", "/cp/cpapp-b.bin")]["function_count"], 3)

            entry = {"status": "ok", "error": None,
                     "project_info": {"project_name": "a6700-headless", "file_count": 2},
                     "open_programs": {"programs": [dict(PROG, path="/cp/cpapp-b.bin", function_count=3)]},
                     "folders": {"/": {"files": [{"name": "cpapp-b.bin", "path": "/cp/cpapp-b.bin",
                                                  "content_type": "Program"}], "folders": ["cp"]},
                                 "/cp": {"files": [{"name": "cpapp-b.bin", "path": "/cp/cpapp-b.bin",
                                                    "content_type": "Program"}], "folders": []}}}
            # The root copy is not open and has no meta: only the bare-name legacy file could match it.
            entry["folders"]["/"]["files"] = [{"name": "cpapp-b.bin", "path": "/cpapp-b.bin",
                                               "content_type": "Program"}]
            entry["project_info"]["file_count"] = 2
            record = manifest._server_record(8089, entry, manifest.strmap_index(strmap_dir)[0], built)
            rows = {r["path"]: r for r in record["programs"]}
            self.assertEqual(rows["/cp/cpapp-b.bin"]["strmap"]["match"], "meta")
            self.assertEqual(rows["/cp/cpapp-b.bin"]["analysis"]["state"], "analysed")
            self.assertEqual(rows["/cpapp-b.bin"]["strmap"]["files"], ["lib__cpapp-b.bin.sqlite"])
            self.assertEqual(rows["/cpapp-b.bin"]["strmap"]["match"], "name")
            self.assertEqual(rows["/cpapp-b.bin"]["analysis"]["state"], "unknown")

    def test_closed_program_reports_build_time_state_when_meta_exists(self):
        built = {"file": "x.sqlite", "analysis_state": "raw", "function_count": 0, "strings_total": 0}
        self.assertEqual(manifest._analysis_row(None, built)["state"], "raw")
        self.assertEqual(manifest._analysis_row(None, None)["state"], "unknown")
        self.assertEqual(manifest._analysis_row({"function_count": 0}, None)["state"], "raw")
        self.assertEqual(manifest._analysis_row({"function_count": None}, None)["state"], "unknown")


class DumpIndexTests(unittest.TestCase):
    def test_scan_and_annotate_with_constructed_tree(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "analysis"
            (root / "cp-f382" / "ghidra").mkdir(parents=True)
            (root / "sony-gpl" / "drivers").mkdir(parents=True)
            (root / "cp-f382" / "ghidra" / "00B44E46-FUN_00b44e46.c").write_text("void FUN_00b44e46(void)\n{\n}\n")
            # "?" is invalid in Windows file names, so use "_" there.
            (root / "cp-f382" / "ghidra" / ("00540574-_.c" if os.name == "nt" else "00540574-?.c")).write_text("void f(void)\n{\n}")
            (root / "sony-gpl" / "drivers" / "x.c").write_text("int x;\n")
            (root / "notes.c").write_text("int y;\n")
            strmap_dir = Path(tmp) / "strmap"
            strmap_dir.mkdir()
            conn = sqlite3.connect(strmap_dir / "ghidra__a6700-headless__cp__cpapp-b.bin.sqlite")
            conn.executescript("CREATE TABLE meta (key TEXT, value TEXT); "
                               "CREATE TABLE functions (start INTEGER, end INTEGER, name TEXT, source TEXT);")
            conn.execute("INSERT INTO functions VALUES (?, NULL, 'FUN_00b44e46', 'ghidra:find_functions')",
                         (sidx.db_int(0x00B44E46),))
            conn.commit()
            conn.close()
            out = Path(tmp) / "idx" / "decompile_dumps.sqlite"
            report = dump_index.build(root, out, strmap_dir)
            self.assertEqual(report["dumps"], 2)
            self.assertEqual(report["other"], {"kernel_source_sony_gpl": 1, "other_c_unindexed": 1})
            self.assertEqual(report["in_some_strmap"], 1)
            hit = dump_index.lookup(out, 0x00B44E46)
            self.assertEqual(hit[0][1], "FUN_00b44e46")
            self.assertEqual(hit[0][4], "ghidra__a6700-headless__cp__cpapp-b.bin.sqlite")
            self.assertEqual(dump_index.lookup(out, 0x00540574)[0][4], "none")
            with self.assertRaises(dump_index.DumpIndexError):
                dump_index.build(root, out, strmap_dir)


if __name__ == "__main__":
    unittest.main()
