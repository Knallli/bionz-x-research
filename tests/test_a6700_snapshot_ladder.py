"""Snapshot ladder (tools/research/a6700_snapshot_ladder.py): definition, status, build, staleness.

No QEMU: the runner, qemu-img, the identity and the disk are fakes; a fake runner writes the manifest
exactly like ``a6700_run --snapshot-on`` would.
"""
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_snapshot as snap
from tools.research import a6700_snapshot_ladder as lad


def definition(d: Path, **head) -> dict:
    gates = d / "gates.txt"
    gates.write_text("G1 abs 1000\nG2 abs 2000\n")
    return {"ladder": dict({"name": "t", "snapshot_dir": str(d / "snap"), "rundir_root": str(d / "runs"),
                            "machine_opts": "a=on", "gates": str(gates), "min_free_gib": 1}, **head),
            "rung": [{"name": "boot", "event": "uart-stop", "uart": "login"},
                     {"name": "g1", "event": "G1"},
                     {"name": "g2", "event": "G2"}]}


class Fake:
    """Fake runner + qcow2 info + identity; ``qbin`` is the identity ingredient tests change."""

    def __init__(self, ladder: lad.Ladder, free=50 * lad.GIB):
        self.ladder, self.qbin, self.free, self.fail = ladder, "q1", free, set()
        self.cmds, self.tags = [], {}

    def identity(self, ladder, rung):
        return {"machine": "sony-a6700", "machine_opts": ["a=on"], "icount": "i", "inputs": {},
                "qemu": {"sha256": self.qbin}, "plugin": None, "backing": None, "generated": {}}

    def info(self, overlay):
        return {"snapshots": [dict(e) for e in self.tags.values()]}

    def run(self, cmd):
        self.cmds.append(cmd)
        tag = cmd[cmd.index("--snapshot-tag") + 1]
        if tag in self.fail:
            return 50
        d = Path(cmd[cmd.index("--snapshot-dir") + 1])
        d.mkdir(parents=True, exist_ok=True)
        (d / "emmc.qcow2").write_bytes(b"x" * 1000)
        entry = {"id": str(len(self.tags) + 1), "name": tag, "vm-state-size": 100 + len(self.tags),
                 "date-sec": 1, "date-nsec": 2, "vm-clock-sec": 3, "vm-clock-nsec": 4}
        self.tags[tag] = entry
        rung = self.ladder.rung(tag)
        ident = self.identity(self.ladder, rung)
        parent = cmd[cmd.index("--load-snapshot") + 1] if "--load-snapshot" in cmd else None
        m = snap.build_manifest(tag=tag, event=rung.event, identity=ident, verdict={"event": {"name": rung.event}},
                                stop={"stop_guest_ns": 10 * len(self.tags), "stop_icount": 5 * len(self.tags)},
                                entry=entry, qcow2=d / "emmc.qcow2", qcow2_bytes=1000, parent=parent)
        snap.write_manifest(d, m)
        return 0

    def env(self):
        return lad.Env(identity=self.identity, info=self.info, run=self.run,
                       free_bytes=lambda p: self.free, gates_sha=lambda p: "gates-sha")


class LadderTests(unittest.TestCase):
    def setUp(self):
        self.d = Path(tempfile.mkdtemp(prefix="lad"))
        self.ladder = lad.parse_ladder(definition(self.d))
        self.fake = Fake(self.ladder)
        self.env = self.fake.env()
        self.out = []

    def build(self, **kw):
        return lad.build(self.ladder, self.env, out=self.out.append, **kw)

    def states(self):
        return {r["rung"]: r["state"] for r in lad.status(self.ladder, self.env)}

    # -- definition ------------------------------------------------------------------------
    def test_definition_defaults_and_validation(self):
        r = {x.name: x for x in self.ladder.rungs}
        self.assertIsNone(r["boot"].parent)
        self.assertEqual((r["g1"].parent, r["g2"].parent), ("boot", "g1"))
        self.assertFalse(r["boot"].gates)       # a machine event needs no plugin
        self.assertTrue(r["g1"].gates)
        data = definition(self.d)
        data["rung"][0].pop("uart")
        for bad in (lambda x: x["rung"].append({"name": "boot", "event": "G1"}),         # duplicate
                    lambda x: x["rung"][1].update(parent="nope"),
                    lambda x: x["rung"][0].pop("uart"),                                    # uart-stop needs uart
                    lambda x: x["rung"][1].update(uart="x"),
                    lambda x: x["rung"][1].update(name="bad name"),
                    lambda x: x["ladder"].pop("gates"),                                    # gate rung, no gates
                    lambda x: x.update(rung=[])):
            with self.subTest(bad), self.assertRaises((lad.LadderError, snap.SnapshotError)):
                d = definition(self.d)
                bad(d)
                lad.parse_ladder(d)

    def test_shipped_definition_parses(self):
        # The shipped definition names a machine-options file under artifacts/ (git-ignored); parse it
        # with the options given inline so the test needs no local file.
        import tomllib
        data = tomllib.loads(Path(lad.DEFAULT_LADDER).read_text(encoding="utf-8"))
        data["ladder"].pop("machine_opts_file", None)
        data["ladder"]["machine_opts"] = "a=on"
        ladder = lad.parse_ladder(data, Path(lad.DEFAULT_LADDER))
        self.assertEqual(len(ladder.rungs), 3)
        self.assertTrue(all(len(r.tag) <= 32 for r in ladder.rungs))
        # every rung event can be placed: the automatic start orders run targets against it
        keys = [lad.rung_event_key(r) for r in ladder.rungs]
        self.assertEqual(keys, [k for k in ladder.event_order if k in keys])

    # -- build / skip / chain --------------------------------------------------------------
    def test_build_creates_missing_rungs_from_the_previous_one(self):
        self.assertEqual(self.build(), 0)
        self.assertEqual(self.states(), {"boot": "fresh", "g1": "fresh", "g2": "fresh"})
        first, second, third = self.fake.cmds
        self.assertNotIn("--load-snapshot", first)
        self.assertEqual(second[second.index("--load-snapshot") + 1], "boot")
        self.assertEqual(third[third.index("--load-snapshot") + 1], "g1")
        self.assertEqual(first[first.index("--snapshot-on") + 1], "uart-stop")
        self.assertEqual(first[first.index("--stop-on-uart") + 1], "login")
        self.assertIn("--gates", second)
        self.assertNotIn("--gates", first)
        self.assertEqual(len({c[3] for c in self.fake.cmds}), 3)   # distinct run directories

    def test_second_build_skips_fresh_rungs(self):
        self.build()
        n = len(self.fake.cmds)
        self.assertEqual(self.build(), 0)
        self.assertEqual(len(self.fake.cmds), n)
        self.assertTrue(any("fresh, skipped" in x for x in self.out))

    def test_through_stops_early_and_dry_run_runs_nothing(self):
        self.assertEqual(self.build(through="g1"), 0)
        self.assertEqual(self.states()["g2"], "missing")
        self.assertEqual(len(self.fake.cmds), 2)
        self.assertEqual(self.build(dry_run=True), 0)
        self.assertEqual(len(self.fake.cmds), 2)

    def test_status_blocked_when_parent_missing(self):
        self.assertEqual(self.states(), {"boot": "missing", "g1": "blocked", "g2": "blocked"})

    # -- staleness ---------------------------------------------------------------------------
    def test_changed_qemu_makes_every_rung_stale_and_build_refuses(self):
        self.build()
        self.fake.qbin = "q2"
        self.assertEqual(self.states(), {"boot": "stale", "g1": "stale", "g2": "stale"})
        n = len(self.fake.cmds)
        self.out.clear()
        self.assertEqual(self.build(), lad.EXIT_STALE)
        self.assertEqual(len(self.fake.cmds), n)                  # nothing rebuilt
        self.assertTrue(any("qemu binary" in x for x in self.out))

    def test_changed_rung_definition_stales_it_and_its_children(self):
        self.build()
        self.ladder.rung("g1").event = "G2"
        self.assertEqual(self.states(), {"boot": "fresh", "g1": "stale", "g2": "stale"})
        row = [r for r in lad.status(self.ladder, self.env) if r["rung"] == "g2"][0]
        self.assertTrue(any("parent rung" in x for x in row["reasons"]))

    def test_changed_gates_file_stales_gate_rungs_only(self):
        self.build()
        self.env.gates_sha = lambda p: "other-gates"
        self.assertEqual(self.states(), {"boot": "fresh", "g1": "stale", "g2": "stale"})

    def test_qcow2_entry_change_or_missing_tag_is_stale(self):
        self.build()
        self.fake.tags["g1"]["vm-state-size"] = 1
        self.assertEqual(self.states()["g1"], "stale")
        del self.fake.tags["boot"]
        self.assertEqual(self.states()["boot"], "stale")

    def test_missing_overlay_is_stale_not_fresh(self):
        self.build()
        (self.ladder.snapshot_dir / "emmc.qcow2").unlink()
        self.assertEqual(set(self.states().values()), {"stale"})

    # -- failures and safety -----------------------------------------------------------------
    def test_failed_runner_creates_no_rung_and_stops(self):
        self.fake.fail = {"g1"}
        self.assertEqual(self.build(), lad.EXIT_FAILED)
        self.assertEqual(self.states(), {"boot": "fresh", "g1": "missing", "g2": "blocked"})
        self.assertEqual(len(self.fake.cmds), 2)

    def test_low_disk_refuses_before_running(self):
        self.fake.free = 1
        self.assertEqual(self.build(), lad.EXIT_FAILED)
        self.assertEqual(self.fake.cmds, [])
        self.assertTrue(any("free" in x for x in self.out))

    def test_overlay_without_first_rung_is_not_touched(self):
        (self.ladder.snapshot_dir).mkdir()
        (self.ladder.snapshot_dir / "emmc.qcow2").write_text("x")
        self.assertEqual(self.build(), lad.EXIT_STALE)
        self.assertEqual(self.fake.cmds, [])

    # -- run / reset / report ------------------------------------------------------------------
    def test_run_refuses_stale_and_starts_from_a_fresh_rung(self):
        self.build()
        self.fake.cmds.clear()
        rc = lad.start_from(self.ladder, self.env, "g1", ["--until", "G2", "--budget", "5"], None,
                            dry_run=True, out=self.out.append)
        self.assertEqual(rc, 0)
        self.assertEqual(self.fake.cmds, [])
        self.assertTrue(self.out[-1].endswith("--until G2 --budget 5"))
        self.assertIn("--load-snapshot g1", self.out[-1])
        self.fake.qbin = "q2"
        self.assertEqual(lad.start_from(self.ladder, self.env, "g1", [], None, out=self.out.append),
                         lad.EXIT_STALE)

    def test_run_argv_loads_the_rung_without_snapshot_on(self):
        argv = lad.runner_argv(self.ladder, self.ladder.rung("g1"), self.d / "r", build=False)
        self.assertEqual(argv[argv.index("--load-snapshot") + 1], "g1")
        self.assertNotIn("--snapshot-on", argv)
        self.assertIn("--runctl", argv)

    def test_reset_removes_only_ladder_files(self):
        self.build()
        keep = self.ladder.snapshot_dir / "other.txt"
        keep.write_text("keep")
        lad.reset(self.ladder, out=self.out.append)
        self.assertTrue(keep.exists())
        self.assertFalse((self.ladder.snapshot_dir / "emmc.qcow2").exists())
        self.assertFalse(list(self.ladder.snapshot_dir.glob("*.manifest.json")))

    # -- automatic start (a6700_run) -------------------------------------------------------
    def names(self, rungs):
        return [r.name for r in rungs]

    def test_eligible_rungs_lie_before_every_target(self):
        rungs, _ = lad.eligible_rungs(self.ladder, ["G2"])
        self.assertEqual(self.names(rungs), ["g1", "boot"])          # latest first; g2 is the target itself
        rungs, why = lad.eligible_rungs(self.ladder, ["G1", "uart:login"])
        self.assertEqual(rungs, [])                                   # the boot marker is a target too
        self.assertTrue(why)

    def test_unknown_target_needs_event_order_or_from_rung(self):
        rungs, why = lad.eligible_rungs(self.ladder, ["G9"])
        self.assertEqual(rungs, [])
        self.assertIn("--from-rung", " ".join(why))
        self.assertEqual(self.names(lad.eligible_rungs(self.ladder, ["G9"], from_rung="g1")[0]), ["g1", "boot"])
        ordered = lad.parse_ladder(definition(self.d, event_order=["uart:login", "G1", "G1b", "G2"]))
        self.assertEqual(self.names(lad.eligible_rungs(ordered, ["G1b"])[0]), ["g1", "boot"])

    def test_budget_end_must_follow_the_rung(self):
        ns = {"boot": 10, "g1": 20, "g2": 30}
        rungs, _ = lad.eligible_rungs(self.ladder, [], budget_ns=25, rung_ns=ns)
        self.assertEqual(self.names(rungs), ["g1", "boot"])
        rungs, why = lad.eligible_rungs(self.ladder, [])               # no target, no budget: cold
        self.assertEqual(rungs, [])
        self.assertTrue(why)

    def test_select_start_takes_the_latest_rung_of_the_same_identity(self):
        self.build()
        ident = self.fake.identity(None, None)
        verify = lambda d, tag, i: snap.read_manifest(d, tag)         # the qcow2 entry check is not faked here
        rung, m, _ = lad.select_start(self.ladder, ident, ["G2"], verify=verify)
        self.assertEqual(rung.name, "g1")
        self.assertEqual(m["tag"], "g1")
        other = dict(ident, qemu={"sha256": "q2"})
        rung, m, why = lad.select_start(self.ladder, other, ["G2"], verify=verify)
        self.assertIsNone(rung)
        self.assertIn("qemu binary", " ".join(why))

    def test_select_start_without_manifests_is_cold(self):
        rung, _, why = lad.select_start(self.ladder, self.fake.identity(None, None), ["G2"])
        self.assertIsNone(rung)
        self.assertIn("no rung manifest", why[0])

    def test_render_reports_sizes_and_reasons(self):
        self.build()
        self.fake.qbin = "q2"
        rows = lad.status(self.ladder, self.env)
        text = lad.render(rows, lad.disk_report(self.ladder, self.env, rows))
        self.assertIn("stale", text)
        self.assertIn("qemu binary", text)
        self.assertIn("overlay", text)
        self.assertEqual(lad.disk_report(self.ladder, self.env, rows)["overlay_bytes"], 1000)


if __name__ == "__main__":
    unittest.main()
