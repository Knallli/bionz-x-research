"""Offline checks for the read-only Ghidra program manifest.

Every server is a constructed fake: a dict of listings with an allowlisted fetch. No socket is
opened, no Ghidra is started, and the real artifacts directory is never written (the tests
redirect PROJECT_ROOT into artifacts/tests).
"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from project_paths import PROJECT_ROOT
from tools.research import a6700_ghidra_manifest as manifest


class FakeGhidra:
    """Answers the three listing endpoints for the ports it knows; other ports refuse."""

    def __init__(self, servers):
        self.servers = servers
        self.calls = []

    def __call__(self, port, path, params=None):
        self.calls.append((port, path, dict(params or {})))
        server = self.servers.get(port)
        if server is None:
            raise ConnectionRefusedError(111, "Connection refused")
        if path == "/get_project_info":
            return server["project_info"]
        if path == "/list_open_programs":
            return server["open_programs"]
        if path == "/list_project_files":
            folder = params["folder"]
            if folder not in server["folders"]:
                raise manifest.ManifestError(f"no listing for {folder}")
            return server["folders"][folder]
        raise manifest.ManifestError(f"unexpected endpoint {path}")


def program(name, folder):
    path = folder.rstrip("/") + "/" + name
    return {"name": name, "path": path, "content_type": "Program", "version": 2}


def data_file(name, folder):
    return {"name": name, "path": folder.rstrip("/") + "/" + name, "content_type": "Data"}


def headless_server():
    return {
        "project_info": {"project_name": "a6700-headless", "file_count": 5, "open_program_count": 1},
        "open_programs": {"programs": [{"name": "cpapp-b.bin", "path": "/cp/cpapp-b.bin",
                                        "language": "ARM:LE:32:v7", "image_base": "00108000"}]},
        "folders": {
            "/": {"current_folder": "/", "folders": ["cp", "e9309-thumb"],
                  "files": [program("mmc_core.ko", "/"), data_file("notes", "/")]},
            "/cp": {"current_folder": "/cp", "folders": ["nested"], "files": [program("cpapp-b.bin", "/cp")]},
            "/cp/nested": {"current_folder": "/cp/nested", "folders": [],
                           "files": [program("im.elf", "/cp/nested")]},
            "/e9309-thumb": {"current_folder": "/e9309-thumb", "folders": [],
                             "files": [program("cpapp-b.bin", "/e9309-thumb")]},
        },
    }


def appfw_server():
    return {
        "project_info": {"project_name": "a6700-appfw-full", "file_count": 4},
        "open_programs": {"programs": [{"name": "ghost.so", "path": "/ghost.so",
                                        "language": "ARM:LE:32:v7", "image_base": "00100000"}]},
        "folders": {
            "/": {"current_folder": "/", "folders": [],
                  "files": [program("appFw.so", "/"), program("x.so", "/"), data_file("y", "/")]},
        },
    }


def fixture_raw():
    """Raw listings for 8089 (healthy), 8090 (count mismatch) and 8091 (absent, refuses)."""
    fake = FakeGhidra({8089: headless_server(), 8090: appfw_server()})
    return manifest.collect_live([8089, 8090, 8091], fake), fake


def strmap_dir_with(root: Path) -> Path:
    directory = root / "strmap"
    directory.mkdir(parents=True)
    for name in ("bin__im.elf.sqlite", "lib__libObj.so.sqlite", "kmod__dmm.ko.sqlite",
                 "bin__cpapp-b.bin.sqlite", "summary.json"):
        (directory / name).write_text("", encoding="utf-8")
    return directory


class FixtureBase(unittest.TestCase):
    def setUp(self):
        base = PROJECT_ROOT / "artifacts" / "tests" / "a6700-ghidra-manifest"
        base.mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=base)
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)


class WalkTests(FixtureBase):
    def test_walk_visits_every_folder_once(self):
        fake = FakeGhidra({8089: headless_server()})
        listings = manifest.walk_project(8089, fake)
        self.assertEqual(sorted(listings), ["/", "/cp", "/cp/nested", "/e9309-thumb"])
        folder_calls = [call[2]["folder"] for call in fake.calls if call[1] == "/list_project_files"]
        self.assertEqual(sorted(folder_calls), ["/", "/cp", "/cp/nested", "/e9309-thumb"])

    def test_walk_stops_on_a_cycle(self):
        cyclic = {"project_info": {}, "open_programs": {"programs": []},
                  "folders": {
                      "/": {"folders": ["a"], "files": []},
                      "/a": {"folders": ["/"], "files": []},
                  }}
        listings = manifest.walk_project(8089, FakeGhidra({8089: cyclic}))
        self.assertEqual(sorted(listings), ["/", "/a"])

    def test_walk_refuses_more_folders_than_the_limit(self):
        with patch.object(manifest, "MAX_FOLDERS", 2):
            with self.assertRaises(manifest.ManifestError):
                manifest.walk_project(8089, FakeGhidra({8089: headless_server()}))

    def test_join_keeps_absolute_names_and_roots_relative_ones(self):
        self.assertEqual(manifest._join("/", "cp"), "/cp")
        self.assertEqual(manifest._join("/cp", "nested"), "/cp/nested")
        self.assertEqual(manifest._join("/cp", "/already"), "/already")


class ReadOnlyTests(FixtureBase):
    def test_non_listing_endpoint_is_refused_before_any_connection(self):
        with patch.object(manifest.http.client, "HTTPConnection") as connection:
            with self.assertRaises(manifest.ManifestError):
                manifest._get(8089, "/get_metadata", {"program": "/cp/cpapp-b.bin"})
            connection.assert_not_called()

    def test_fixture_calls_only_listing_endpoints(self):
        _, fake = fixture_raw()
        self.assertTrue({call[1] for call in fake.calls} <= manifest.ALLOWED_PATHS)

    def test_open_and_import_endpoints_are_not_allowlisted(self):
        for path in ("/open_program", "/close_program", "/import_file", "/save_program"):
            self.assertNotIn(path, manifest.ALLOWED_PATHS)


class CollectTests(FixtureBase):
    def test_absent_server_is_recorded_unreachable(self):
        raw, _ = fixture_raw()
        self.assertEqual(raw["8091"]["status"], "unreachable")
        self.assertIn("ConnectionRefusedError", raw["8091"]["error"])
        self.assertEqual(raw["8089"]["status"], "ok")

    def test_refused_listing_is_recorded_as_error_not_success(self):
        broken = {"project_info": {"project_name": "x"}, "open_programs": {"programs": []},
                  "folders": {"/": {"folders": ["missing"], "files": []}}}
        raw = manifest.collect_live([8089], FakeGhidra({8089: broken}))
        self.assertEqual(raw["8089"]["status"], "error")
        self.assertIn("missing", raw["8089"]["error"])


class BuildTests(FixtureBase):
    def build(self):
        raw, _ = fixture_raw()
        strmap_dir = strmap_dir_with(self.root)
        return manifest.build_manifest(raw, strmap_dir=strmap_dir, generated="2026-12-01T00:00:00+00:00")

    def server(self, built, port):
        return next(item for item in built["servers"] if item["port"] == port)

    def test_headless_counts_and_folder_breakdown(self):
        headless = self.server(self.build(), 8089)
        self.assertEqual(headless["project_name"], "a6700-headless")
        self.assertTrue(headless["project_name_matches"])
        self.assertEqual((headless["reported_file_count"], headless["walked_files"],
                          headless["walked_programs"]), (5, 5, 4))
        self.assertTrue(headless["reconciled"])
        folders = {folder["folder"]: folder for folder in headless["folders"]}
        self.assertEqual(folders["/"]["files"], 2)
        self.assertEqual(folders["/"]["programs"], 1)
        self.assertEqual(folders["/"]["subfolders"], ["cp", "e9309-thumb"])
        self.assertEqual(folders["/cp/nested"]["programs"], 1)

    def test_open_program_gets_language_and_hex_base(self):
        rows = {row["path"]: row for row in self.server(self.build(), 8089)["programs"]}
        opened = rows["/cp/cpapp-b.bin"]
        self.assertTrue(opened["open"])
        self.assertEqual(opened["language"], "ARM:LE:32:v7")
        self.assertEqual(opened["image_base"], "0x00108000")
        self.assertEqual(opened["metadata_source"], "list_open_programs")
        self.assertFalse(opened["needs_open"])

    def test_closed_program_is_null_and_needs_open(self):
        rows = {row["path"]: row for row in self.server(self.build(), 8089)["programs"]}
        closed = rows["/e9309-thumb/cpapp-b.bin"]
        self.assertFalse(closed["open"])
        self.assertIsNone(closed["language"])
        self.assertIsNone(closed["image_base"])
        self.assertIsNone(closed["metadata_source"])
        self.assertTrue(closed["needs_open"])

    def test_non_program_file_is_not_flagged_as_needing_open(self):
        rows = {row["path"]: row for row in self.server(self.build(), 8089)["programs"]}
        notes = rows["/notes"]
        self.assertFalse(notes["is_program"])
        self.assertFalse(notes["needs_open"])
        self.assertFalse(notes["strmap"]["present"])

    def test_strmap_matches_by_program_name(self):
        built = self.build()
        rows = {row["path"]: row for row in self.server(built, 8089)["programs"]}
        self.assertEqual(rows["/cp/cpapp-b.bin"]["strmap"],
                         {"present": True, "files": ["bin__cpapp-b.bin.sqlite"], "match": "name"})
        self.assertEqual(rows["/e9309-thumb/cpapp-b.bin"]["strmap"]["present"], True)
        self.assertEqual(rows["/cp/nested/im.elf"]["strmap"]["files"], ["bin__im.elf.sqlite"])
        self.assertFalse(rows["/mmc_core.ko"]["strmap"]["present"])
        self.assertEqual(built["strmap"]["sqlite_files"], 4)
        self.assertEqual(built["strmap"]["matched_program_rows"], 3)

    def test_count_mismatch_and_open_program_not_listed(self):
        appfw = self.server(self.build(), 8090)
        self.assertEqual((appfw["reported_file_count"], appfw["walked_files"]), (4, 3))
        self.assertFalse(appfw["reconciled"])
        self.assertEqual(appfw["open_not_listed"], ["/ghost.so"])

    def test_unreachable_server_has_no_counts(self):
        absent = self.server(self.build(), 8091)
        self.assertEqual(absent["status"], "unreachable")
        self.assertIsNone(absent["walked_files"])
        self.assertIsNone(absent["reconciled"])

    def test_totals_count_only_reachable_servers(self):
        totals = self.build()["totals"]
        self.assertEqual(totals["servers_requested"], 3)
        self.assertEqual(totals["servers_ok"], 2)
        self.assertEqual(totals["walked_files"], 8)
        self.assertEqual(totals["walked_programs"], 6)
        self.assertEqual(totals["reported_file_count"], 9)

    def test_project_name_mismatch_is_visible(self):
        raw, _ = fixture_raw()
        raw["8090"]["project_info"]["project_name"] = "some-other-project"
        built = manifest.build_manifest(raw, strmap_dir=self.root / "none", generated="t")
        self.assertFalse(self.server(built, 8090)["project_name_matches"])

    def test_strmap_index_ignores_non_sqlite_and_missing_dir(self):
        index, total = manifest.strmap_index(strmap_dir_with(self.root))
        self.assertEqual(total, 4)
        self.assertEqual(index["im.elf"], ["bin__im.elf.sqlite"])
        self.assertNotIn("summary.json", index)
        self.assertEqual(manifest.strmap_index(self.root / "absent"), ({}, 0))

    def test_hex_base_normalises_ghidra_bases(self):
        self.assertEqual(manifest._hex_base("00108000"), "0x00108000")
        self.assertIsNone(manifest._hex_base(None))
        self.assertIsNone(manifest._hex_base(""))


class OfflineAndOutputTests(FixtureBase):
    def test_saved_manifest_replays_offline_to_the_same_servers(self):
        raw, _ = fixture_raw()
        strmap = strmap_dir_with(self.root)
        first = manifest.build_manifest(raw, strmap_dir=strmap, generated="t1")
        saved = self.root / "saved.json"
        saved.write_text(json.dumps(first), encoding="utf-8")
        replayed = manifest.build_manifest(manifest.load_saved_raw(saved), strmap_dir=strmap, generated="t2")
        self.assertEqual(replayed["servers"], first["servers"])
        self.assertEqual(replayed["totals"], first["totals"])

    def test_saved_file_without_listings_is_refused(self):
        empty = self.root / "empty.json"
        empty.write_text("{}", encoding="utf-8")
        with self.assertRaises(manifest.ManifestError):
            manifest.load_saved_raw(empty)

    def test_offline_stdout_is_json_and_flags_the_unreachable_server(self):
        raw, _ = fixture_raw()
        saved = self.root / "saved.json"
        saved.write_text(json.dumps({"raw": raw}), encoding="utf-8")
        out = io.StringIO()
        with patch.object(manifest, "PROJECT_ROOT", self.root), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = manifest.main(["--offline", str(saved), "--stdout"])
        document = json.loads(out.getvalue())
        self.assertTrue(document["read_only"])
        self.assertEqual(document["source"], f"offline:{saved}")
        self.assertEqual(code, 1)

    def test_no_reachable_server_fails_closed_and_writes_nothing(self):
        unreachable = {port: {"port": port, "status": "unreachable", "error": "refused",
                              "project_info": None, "open_programs": None, "folders": {}}
                       for port in (8089, 8090, 8091)}
        err = io.StringIO()
        with patch.object(manifest, "PROJECT_ROOT", self.root), \
                patch.object(manifest, "collect_live", return_value=unreachable), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = manifest.main([])
        self.assertEqual(code, 2)
        self.assertIn("no Ghidra MCP server answers", err.getvalue())
        self.assertFalse((self.root / manifest.OUT_DIR_REL).exists())

    def test_live_run_writes_a_new_file_under_the_manifest_directory(self):
        real_collect = manifest.collect_live
        fake = FakeGhidra({8089: headless_server(), 8090: appfw_server()})
        with patch.object(manifest, "PROJECT_ROOT", self.root), \
                patch.object(manifest, "collect_live", side_effect=lambda ports: real_collect(ports, fake)), \
                contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()):
            code = manifest.main([])
        written = sorted((self.root / manifest.OUT_DIR_REL).glob("*.json"))
        self.assertEqual(len(written), 1)
        self.assertEqual(code, 1)  # port 8091 was not in the fake
        self.assertEqual(json.loads(written[0].read_text(encoding="utf-8"))["source"], "live")

    def test_write_new_refuses_to_overwrite(self):
        path = self.root / "ghidra-manifest" / "20261201T000000Z.json"
        manifest.write_new(path, "first\n")
        with self.assertRaises(FileExistsError):
            manifest.write_new(path, "second\n")
        self.assertEqual(path.read_text(encoding="utf-8"), "first\n")

    def test_summary_table_shows_reconciliation_per_server(self):
        raw, _ = fixture_raw()
        built = manifest.build_manifest(raw, strmap_dir=self.root / "none", generated="t")
        table = manifest.summary_table(built)
        self.assertIn("a6700-headless", table)
        self.assertIn("unreachable", table)
        self.assertIn("totals: servers ok 2/3", table)


if __name__ == "__main__":
    unittest.main()
