"""Retention rule of tools/research/a6700_store_gc.py on constructed directories (no QEMU, no artifacts)."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import project_paths
from tools.research import a6700_store_gc as gc

OLD = 7200.0   # seconds; older than the live-run window


def _touch(p: Path, data: bytes = b"x", age: float | None = None) -> Path:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    if age is not None:
        stamp = time.time() - age
        os.utime(p, (stamp, stamp))
    return p


def _age_tree(d: Path, age: float) -> None:
    stamp = time.time() - age
    for f in [*d.rglob("*"), d]:
        os.utime(f, (stamp, stamp))


class StoreGcTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="storegc"))
        self.addCleanup(shutil.rmtree, self.d, True)

    def _run(self, name: str, age: float) -> Path:
        r = self.d / "runs" / name
        _touch(r / "ap" / "emmc.qcow2")
        _touch(r / "cp-snap.qcow2")
        _touch(r / "ap" / "model.log", b"log")
        _touch(r / "lastw.bin", b"t" * gc.BIG_BIN_BYTES)
        _touch(r / "small.bin", b"s")
        _age_tree(r, age + OLD)
        return r

    def _rung(self, tag: str, run: str | None = None, extra: str = "", age: float = OLD) -> Path:
        r = self.d / "cosim" / tag
        manifest = {"options": {"harness_dir": f"/runs/{run}"}} if run else {}
        _touch(r / "pair.manifest.json", json.dumps(manifest).encode())
        _touch(r / "layout-rebind.json", extra.encode() or b"{}")
        _touch(r / "ap" / "emmc.qcow2")
        _age_tree(r, age)
        return r

    # --- runs ----------------------------------------------------------------------------------

    def test_runs_keep_big_files_of_newest_and_always_keep_receipts(self):
        old, mid, new = self._run("a", 300), self._run("b", 200), self._run("c", 100)
        plan = gc.run_disk_plan(self.d / "runs", keep=2)
        self.assertEqual({p.name for p in plan}, {"emmc.qcow2", "cp-snap.qcow2", "lastw.bin"})
        self.assertTrue(all(old in p.parents for p in plan))
        self.assertEqual(gc.main(["--runs", str(self.d / "runs"), "--keep-run-disks", "2", "--apply"]), 0)
        self.assertFalse((old / "ap" / "emmc.qcow2").exists() or (old / "lastw.bin").exists())
        self.assertTrue((old / "ap" / "model.log").exists() and (old / "small.bin").exists())
        self.assertTrue((mid / "cp-snap.qcow2").exists() and (new / "lastw.bin").exists())

    def test_newer_run_dirs_without_disks_do_not_take_keep_slots(self):
        with_disks = self._run("old", 300)
        logs_only = self.d / "runs" / "newer-failed"
        _touch(logs_only / "harness.log", b"log")
        self.assertEqual(gc.run_disk_plan(self.d / "runs", keep=1), [])
        self.assertTrue((with_disks / "ap" / "emmc.qcow2").exists())

    def test_live_run_dirs_are_never_touched(self):
        old = self._run("old", 300)
        live = self._run("live", 400)
        _touch(live / "ap" / "pc_gates.log", b"still writing")  # fresh write = live run
        plan = gc.run_disk_plan(self.d / "runs", keep=0)
        self.assertTrue(plan and all(old in p.parents for p in plan))

    def test_protected_runs_keep_their_disks_and_take_no_slot(self):
        pinned, other, new = self._run("pinned-run", 500), self._run("other", 300), self._run("new", 100)
        plan = gc.run_disk_plan(self.d / "runs", keep=1, protect={"pinned-run"})
        self.assertTrue(plan and all(other in p.parents for p in plan))   # `new` holds the one slot
        self.assertFalse(any(pinned in p.parents or new in p.parents for p in plan))

    def test_runs_named_by_a_pinned_rung_manifest_or_the_pins_file_are_protected(self):
        self._run("saver-r1", 300)
        self._run("commented-r1", 300)
        self._run("free-r1", 300)
        self._rung("r1", run="saver-r1")
        (self.d / "cosim" / "PINNED").write_text("r1  # kept\nr9  # from cold run commented-r1 (E1)\n")
        run_names = {"saver-r1", "commented-r1", "free-r1"}
        pins = gc.read_pins(self.d / "cosim", [])
        self.assertEqual(gc.protected_runs(self.d / "cosim", pins, set(), run_names), {"saver-r1", "commented-r1"})
        # a preset naming the rung protects the run that saved it
        (self.d / "cosim" / "PINNED").write_text("")
        self.assertEqual(gc.protected_runs(self.d / "cosim", set(), {"r1"}, run_names), {"saver-r1"})

    # --- rungs ---------------------------------------------------------------------------------

    def test_rungs_keep_newest_per_family_and_pins(self):
        for tag in ("e1-e100", "e1-e200", "e1-e300", "e1-e400", "e2-e50", "e2-e60"):
            self._rung(tag)
        (self.d / "cosim" / "PINNED").write_text("e1-e100  # base rung\n")
        pins = gc.read_pins(self.d / "cosim", [])
        delete, kept = gc.rung_plan(self.d / "cosim", 2, pins)
        self.assertEqual([p.name for p in delete], ["e1-e200"])
        self.assertEqual([p.name for p in kept], ["e1-e100", "e1-e300", "e1-e400", "e2-e50", "e2-e60"])

    def test_family_of_the_newest_rung_is_kept_whole(self):
        for tag in ("e1-e1", "e1-e2", "e1-e3", "e1-e4", "e2-e1", "e2-e2", "e2-e3", "e2-e4"):
            self._rung(tag)
        delete, kept = gc.rung_plan(self.d / "cosim", 1, set(), keep_families={"e2"})
        self.assertEqual([p.name for p in delete], ["e1-e1", "e1-e2", "e1-e3"])
        self.assertEqual({p.name for p in kept}, {"e1-e4", "e2-e1", "e2-e2", "e2-e3", "e2-e4"})
    def test_preset_named_rungs_are_never_deleted(self):
        for tag in ("p-e1", "p-e2", "p-e3", "p-e4", "q-e1", "q-e2", "q-e3", "q-e4"):
            self._rung(tag)
        named = gc._named_rungs(self.d / "cosim", {"p-e1", "q-e"})
        self.assertEqual(named, {"p-e1", "q-e1", "q-e2", "q-e3", "q-e4"})
        delete, _ = gc.rung_plan(self.d / "cosim", 1, set(), protect=named)
        self.assertEqual([p.name for p in delete], ["p-e2", "p-e3"])

    def test_rung_named_by_a_kept_rung_record_is_kept_transitively(self):
        self._rung("base-e1")
        self._rung("mid-e1", extra='{"rebased_from": "/store/cosim/base-e1/ap"}')
        self._rung("top-e1", extra='{"chain": "mid-e1"}')
        self._rung("lone-e1")
        self._rung("lone-e2")
        self._rung("base-e2")   # not named by anything; family base keeps the newest 1 (base-e2)
        delete, kept = gc.rung_plan(self.d / "cosim", 1, {"top-e1"})
        names = {p.name for p in delete}
        self.assertEqual(names, {"lone-e1"})
        self.assertIn("base-e1", {p.name for p in kept})

    def test_fresh_rungs_and_rungs_of_a_live_run_are_kept(self):
        for tag in ("f-e1", "f-e2", "f-e3"):
            self._rung(tag)
        self._rung("f-e0", age=10)                  # written seconds ago
        self._rung("f-e00", run="live-run")
        delete, kept = gc.rung_plan(self.d / "cosim", 1, set(), live_runs={"live-run"})
        self.assertEqual({p.name for p in delete}, {"f-e1", "f-e2"})
        self.assertTrue({"f-e0", "f-e00", "f-e3"} <= {p.name for p in kept})

    # --- defaults: the tool works with no arguments --------------------------------------------

    def test_defaults_are_effective_and_dry_run_deletes_nothing(self):
        self.assertEqual((gc.KEEP_RUN_DISKS, gc.KEEP_RUNGS, gc.DEFAULT_FREE_GB), (10, 3, 100.0))
        for i in range(13):
            self._run(f"run{i:02d}", 1000 - i * 10)
        for i in range(6):
            self._rung(f"fam-e{i}")
        self._rung("zz-e1", age=3000)   # the newest rung: its family is kept whole
        env = {"A6700_RUNS": str(self.d / "runs"), "A6700_PAIR_ROOT": str(self.d / "cosim")}
        buf = io.StringIO()
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(buf):
            self.assertEqual(gc.main([]), 0)
        text = buf.getvalue()
        self.assertIn("would delete run file run00/", text.replace("\\", "/"))
        self.assertIn("would delete rung fam-e0", text)
        self.assertNotIn("would delete rung fam-e5", text)
        self.assertIn("apparent", text)
        self.assertTrue((self.d / "runs" / "run00" / "lastw.bin").exists())        # dry run
        with mock.patch.dict(os.environ, env), contextlib.redirect_stdout(io.StringIO()) as out:
            gc.main(["--apply"])
        self.assertFalse((self.d / "runs" / "run00" / "lastw.bin").exists())
        self.assertTrue((self.d / "runs" / "run12" / "lastw.bin").exists())
        self.assertFalse((self.d / "cosim" / "fam-e0").exists())
        self.assertTrue((self.d / "cosim" / "fam-e5").exists())
        self.assertIn("real free-space delta", out.getvalue())

    def test_deleting_run_files_does_not_make_the_run_look_live_for_its_rungs(self):
        self._run("saver-r1", 300)
        self._run("keep-r2", 100)
        self._rung("x-e1", run="saver-r1")
        self._rung("x-e2", run="saver-r1")
        self._rung("y-e1", age=3000)
        with contextlib.redirect_stdout(io.StringIO()):
            gc.retention(self.d / "runs", self.d / "cosim", None, keep_run_disks=1, keep_rungs=1, pins=(),
                         keep_trees=(), apply=True)
        self.assertFalse((self.d / "runs" / "saver-r1" / "lastw.bin").exists())
        self.assertFalse((self.d / "cosim" / "x-e1").exists())
        self.assertTrue((self.d / "cosim" / "x-e2").exists())

    def test_dry_run_deletes_nothing_and_ensure_free_fails_closed(self):
        r = self._run("a", 300)
        self._run("b", 100)
        rc = gc.main(["--runs", str(self.d / "runs"), "--keep-run-disks", "1", "--ensure-free", "1e9"])
        self.assertEqual(rc, 3)
        self.assertTrue((r / "ap" / "emmc.qcow2").exists())
        rc = gc.main(["--runs", str(self.d / "runs"), "--keep-run-disks", "5",
                      "--ensure-free", "0", "--free-path", str(self.d)])
        self.assertEqual(rc, 0)

    # --- automatic retention -------------------------------------------------------------------

    def test_auto_retention_runs_when_space_is_low_and_prints_one_line(self):
        for i in range(12):
            self._run(f"run{i:02d}", 1000 - i * 10)
        lines = []
        env = {"A6700_FREE_GB": "1e9", "A6700_RUNS": str(self.d / "runs"), "A6700_PAIR_ROOT": str(self.d / "cosim")}
        line = gc.auto_retention(env, say=lines.append)
        self.assertEqual(lines, [line])
        self.assertIn("removed", line)
        self.assertFalse((self.d / "runs" / "run00" / "lastw.bin").exists())
        self.assertTrue((self.d / "runs" / "run11" / "lastw.bin").exists())

    def test_auto_retention_is_silent_when_space_is_fine_or_disabled(self):
        self._run("a", 100)
        lines = []
        base = {"A6700_RUNS": str(self.d / "runs"), "A6700_PAIR_ROOT": str(self.d / "cosim")}
        self.assertIsNone(gc.auto_retention(dict(base, A6700_FREE_GB="0"), say=lines.append))
        self.assertIsNone(gc.auto_retention(dict(base, A6700_FREE_GB="1e9", A6700_AUTO_GC="0"), say=lines.append))
        self.assertEqual(lines, [])

    def test_auto_retention_hints_the_wsl_compaction_when_the_host_drive_is_low(self):
        self._run("a", 100)
        env = {"A6700_FREE_GB": "1e9", "A6700_RUNS": str(self.d / "runs"),
               "A6700_PAIR_ROOT": str(self.d / "cosim"), "A6700_HOST_FREE_PATH": str(self.d)}
        line = gc.auto_retention(env, say=lambda *_: None)
        self.assertIn("scripts/compact_wsl_disk.ps1", line)

    def test_a_failing_retention_never_raises(self):
        lines = []
        with mock.patch.object(gc, "retention", side_effect=RuntimeError("boom")):
            self._run("a", 100)
            env = {"A6700_FREE_GB": "1e9", "A6700_RUNS": str(self.d / "runs"), "A6700_PAIR_ROOT": str(self.d / "cosim")}
            self.assertIsNone(gc.auto_retention(env, say=lines.append))
        self.assertIn("skipped", lines[0])

    # --- build trees ---------------------------------------------------------------------------

    def _tree(self, build: Path, name: str, age: float, nested: str = "") -> Path:
        t = build / name / nested / "qemu-11.1.4"
        _touch(t / "hw" / "arm" / "virt.c")
        _touch(t / "build" / "qemu-system-aarch64", b"bin")
        _age_tree(build / name, age)
        return build / name

    def test_tree_plan_keeps_bins_base_newest_and_named_trees(self):
        b = self.d / "build"
        for n, age in (("old1", 9e5), ("old2", 8e5), ("bin-tree", 7e5), ("noted", 6e5), ("newest", 5e5)):
            self._tree(b, n, age + OLD)
        self._tree(b, "q11.1.4", 9e6)
        self._tree(b, "src", 9e6)
        self._tree(b, "legacy", 9e5 + OLD, nested="tree")
        _touch(b / "bins" / "new-aaaa" / "qemu-system-aarch64", b"b")
        _touch(b / "bins" / "new-aaaa" / "tree.json", json.dumps({"tree": "bin-tree/qemu-11.1.4"}).encode())
        _touch(b / "q11.1.4-core-backup" / "note.txt", b"not a tree")
        presets = {"p": {"qemu": "bins/new-aaaa/qemu-system-aarch64", "tree": "old2/qemu-11.1.4"},
                   "q": {"qemu": "bins/zzz/qemu-system-aarch64", "tree": "old1/qemu-11.1.4"}}
        delete, kept = gc.tree_plan(b, presets=presets, next_session="use the noted tree: `noted`")
        self.assertEqual([t.name for t in delete], ["legacy", "old1"])
        self.assertEqual({t.name for t, _ in kept}, {"q11.1.4", "src", "bin-tree", "old2", "noted", "newest"})
        self.assertTrue((b / "bins" / "new-aaaa").is_dir())     # bins/ is never a candidate
        self.assertTrue((b / "q11.1.4-core-backup").is_dir())
        # --apply removes exactly the planned trees
        with contextlib.redirect_stdout(io.StringIO()):
            gc.retention(None, None, b, keep_run_disks=10, keep_rungs=3, pins=(), keep_trees=("legacy",), apply=True)
        self.assertTrue((b / "legacy").exists())

    def test_trees_built_recently_are_kept(self):
        b = self.d / "build"
        self._tree(b, "fresh", 5)
        self._tree(b, "stale", 9e5)
        self._tree(b, "stale2", 8e5)
        delete, kept = gc.tree_plan(b)
        self.assertEqual({t.name for t in delete}, {"stale", "stale2"})
        self.assertEqual({t.name for t, _ in kept}, {"fresh"})

    def test_bin_manifest_falls_back_to_a_kept_tree_with_the_same_plugin_header(self):
        from tools.research import a6700_probe_poke as pp
        b = self.d / "build"
        header = b"/* plugin api */"
        kept = self._tree(b, "kept", 9e5)
        _touch(kept / "qemu-11.1.4" / "include" / "plugins" / "qemu-plugin.h", header)
        sha = pp._file_sha(kept / "qemu-11.1.4" / "include" / "plugins" / "qemu-plugin.h")
        _touch(b / "bins" / "x-1" / "qemu-system-aarch64", b"b")
        _touch(b / "bins" / "x-1" / "tree.json",
               json.dumps({"tree": "deleted/qemu-11.1.4", "qemu_plugin_h_sha256": sha}).encode())
        self.assertEqual(pp.tree_from_bin_manifest(b / "bins" / "x-1" / "qemu-system-aarch64"),
                         (kept / "qemu-11.1.4").resolve())
        _touch(b / "bins" / "y-1" / "qemu-system-aarch64", b"b")
        _touch(b / "bins" / "y-1" / "tree.json",
               json.dumps({"tree": "deleted/qemu-11.1.4", "qemu_plugin_h_sha256": "0" * 64}).encode())
        with self.assertRaises(pp.ProbeError):
            pp.tree_from_bin_manifest(b / "bins" / "y-1" / "qemu-system-aarch64")


class PairRootTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="pairroot"))
        self.addCleanup(shutil.rmtree, self.d, True)
        self.repo = self.d / "repo"
        self.repo.mkdir()

    def test_store_wins_over_the_checkout_and_explicit_root_wins_over_the_store(self):
        store = self.d / "store"
        (store / "cosim").mkdir(parents=True)
        (self.repo / project_paths.A6700_REPO_RUNG_REL).mkdir(parents=True)
        env = {"A6700_STORE": str(store)}
        self.assertEqual(project_paths.a6700_pair_root(self.repo, env), store / "cosim")
        env["A6700_PAIR_ROOT"] = str(self.d / "explicit")
        self.assertEqual(project_paths.a6700_pair_root(self.repo, env), self.d / "explicit")

    def test_without_a_store_the_checkout_directory_is_the_fallback(self):
        env = {"A6700_STORE": str(self.d / "no-store")}
        self.assertEqual(project_paths.a6700_pair_root(self.repo, env),
                         self.repo / project_paths.A6700_REPO_RUNG_REL)

    def test_writing_rungs_under_the_checkout_on_a_windows_drive_is_refused(self):
        repo_rungs = self.repo / project_paths.A6700_REPO_RUNG_REL
        with mock.patch.object(project_paths, "_on_windows_drive", return_value=True):
            with self.assertRaisesRegex(project_paths.RungRootError, "refusing to write pair rungs.*A6700_ALLOW_REPO_RUNGS"):
                project_paths.check_rung_write_root(repo_rungs, self.repo, {})
            self.assertEqual(project_paths.check_rung_write_root(repo_rungs, self.repo, {"A6700_ALLOW_REPO_RUNGS": "1"}),
                             repo_rungs)
            # a store path (or any path outside the checkout's rung directory) is fine
            self.assertEqual(project_paths.check_rung_write_root(self.d / "store" / "cosim", self.repo, {}),
                             self.d / "store" / "cosim")
        with mock.patch.object(project_paths, "_on_windows_drive", return_value=False):
            self.assertEqual(project_paths.check_rung_write_root(repo_rungs, self.repo, {}), repo_rungs)

    def test_windows_drive_paths_are_recognised(self):
        with mock.patch.object(project_paths.os, "name", "posix"):
            self.assertTrue(project_paths._on_windows_drive("/mnt/c/Users/x"))
            self.assertTrue(project_paths._on_windows_drive("D:\\work"))
            self.assertFalse(project_paths._on_windows_drive("/home/x/a6700-store"))

    def test_gate_run_cold_without_like_resolves_the_store(self):
        from tools.research import a6700_gate_run as gr
        store = self.d / "store"
        (store / "cosim").mkdir(parents=True)
        qbin, emmc = self.d / "qemu", self.d / "emmc.img"
        qbin.write_bytes(b"q")
        emmc.write_bytes(b"e")
        env = {"A6700_STORE": str(store), "QBIN": str(qbin), "A6700_EMMC": str(emmc)}
        paths = gr.resolve_paths(env, {"qemu": "x", "plugin": "p"})
        self.assertEqual(paths["pair_root"], store / "cosim")


if __name__ == "__main__":
    unittest.main()
