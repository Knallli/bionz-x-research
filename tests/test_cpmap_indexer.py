"""Shard build, merge, dashboard, atomic-write and query tests on a constructed index database."""
from __future__ import annotations

import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import unittest
from unittest import mock

from tools.research import cpmap_audit as audit
from tools.research import cpmap_dashboard as dash
from tools.research import cpmap_domains as dom
from tools.research import cpmap_indexer as ix
from tools.research import cpmap_query as q
from tools.research import cpmap_shards as sh

ROOT = Path(__file__).resolve().parents[1]
FIX = ROOT / "artifacts" / "tests" / "cpmap" / "indexer"
SHA = dash.IMAGE_SHA256


def make_db(path: Path) -> Path:
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path)
    c.executescript(ix.SCHEMA_SQL)
    c.executemany("INSERT INTO meta VALUES (?,?)", [("image_sha256", SHA), ("image_bytes", "17892024"),
                                                    ("image_base", "0x00108000")])

    def page(p, regs, sites, r, w, rmw, fns, polls):
        blk, ev = dom.block_of_page(p)
        st, ref = dom.model_of_page(p)
        return (p, dom.domain_of_page(p), blk, ",".join(ev), st, ref, regs, sites, r, w, rmw, fns, polls, "movw/movt")

    c.executemany("INSERT INTO pages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", [
        page(0xF42A0000, 2, 3, 1, 2, 0, 2, 1), page(0xF55A0000, 1, 1, 0, 1, 0, 1, 0), page(0xF9000000, 1, 1, 1, 0, 0, 1, 0)])
    regs = [(0xF42A0038, 0xF42A0000, "VPH", 1, 1, 1, 2, 0, "4", "movw/movt", "0x00000800"),
            (0xF42A00A0, 0xF42A0000, "VPH", 1, 0, 0, 1, 1, "4", "movw/movt", ""),
            (0xF55A0000, 0xF55A0000, "JPG", 0, 1, 0, 1, 0, "4", "literal", ""),
            (0xF9000010, 0xF9000000, "RES", 1, 0, 0, 1, 0, "4", "movw/movt", "")]
    c.executemany("INSERT INTO registers VALUES (?,?,?,?,?,?,?,?,?,?,?)", regs)
    c.executemany("INSERT INTO functions VALUES (?,?,?,?,?,?,?,?,?)", [
        (0xBC72AA, "thumb", 40, "VPH", "0xf42a0000", 1, 2, 1, 1), (0xB5B522, "thumb", 12, "JPG", "0xf55a0000", 0, 1, 0, 0)])
    c.executemany("INSERT INTO function_extents VALUES (?,?,?,?,?)", [
        (0xBC72AA, "thumb", 40, 0xBC72AA, 0xBC72F6), (0xB5B522, "thumb", 12, 0xB5B522, 0xB5B53C)])
    c.executemany("INSERT INTO sites VALUES (?,?,?,?,?,?,?,?,?,?)", [
        (0xBC72AA, 0xBC72C0, 0xF42A0038, 0xF42A0000, 0x38, "RMW", 4, "movw/movt", None, 0),
        (0xBC72AA, 0xBC72C6, 0xF42A0038, 0xF42A0000, 0x38, "RMW", 4, "movw/movt", 0x800, 0),
        (0xBC72AA, 0xBC72D0, 0xF42A00A0, 0xF42A0000, 0xA0, "R", 4, "movw/movt", None, 0)])
    c.executemany("INSERT INTO polls VALUES (?,?,?,?,?)", [(0xBC72AA, 0xBC72D0, 0xF42A00A0, 0xBC72D6, "tst")])
    c.executemany("INSERT INTO intids VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", [
        (0xA0, 0, 0xE8B658, 0xBC7524, "thumb", 0xFCF000, "vph", "VPH", "0xf42a0000", 0xBC72AA, 0, "1,2,3"),
        (0x8E, 1, 0xE8B674, 0xB5B522, "thumb", 0xFCF010, "jpeg", "JPG", "0xf55a0000", 0xB5B522, 0, "1,2,3")])
    c.executemany("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?)", [
        (0xB1, 0xE8F000, 0x54F828, "thumb", 12, 0x2000, 0x2C00000, "VPH", "0xf42a0000", ""),
        (0x01, 0xE8E0FC, 0x1551B4, "thumb", 34, 0x2000, 0x2B00000, "RES", "", "")])
    c.executemany("INSERT INTO contracts VALUES (?,?,?)", dom.CONTRACTS)
    c.commit()
    c.close()
    return path


class IndexerTestCase(unittest.TestCase):
    def setUp(self):
        self.root = FIX / self._testMethodName
        shutil.rmtree(self.root, ignore_errors=True)
        self.map = self.root / "map"
        self.db = make_db(self.root / "out" / "cpmap.sqlite")
        self.counts = sh.build_shards(self.db, self.map)

    def shard(self, did):
        return sh.load_shard(self.map / "shards" / dom.DOMAIN_BY_ID[did].filename)

    def item(self, did, metric, key):
        for it in self.shard(did)[sh.FIELD_OF[metric]]:
            if str(it[sh.KEY_OF[metric]]) == key:
                return it
        raise KeyError(key)


class BuildAndDashboard(IndexerTestCase):
    def test_counts_and_initial_states(self):
        self.assertEqual(self.counts["pages"], 3)
        self.assertEqual(self.counts["registers"], 4)
        self.assertEqual(self.counts["intids"], 2)
        self.assertEqual(self.item("VPH", "registers", "0xf42a0038")["state"], "LOCATED")
        self.assertEqual(self.item("VPH", "registers", "0xf42a0038")["evidence"], [sh.TOOL_EVIDENCE])
        self.assertEqual(self.item("VPH", "pages", "0xf42a0000")["state"], "DECODED")  # E9481 seed
        self.assertEqual(self.item("JPG", "pages", "0xf55a0000")["state"], "CONTRACT")  # E9470 seed
        self.assertEqual(self.item("JPG", "pages", "0xf55a0000")["model_contract"], "opt-in")
        self.assertEqual(self.item("RES", "pages", "0xf9000000")["state"], "LOCATED")
        s = dash.compute_summary(self.map)
        self.assertGreater(s["overall_pct"], 0)

    def test_check_passes_and_is_deterministic(self):
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 0)
        before = {p.name: p.read_bytes() for p in (self.map / "shards").glob("*.json")}
        sh.build_shards(self.db, self.map)
        after = {p.name: p.read_bytes() for p in (self.map / "shards").glob("*.json")}
        self.assertEqual(before, after)

    def test_rebuild_preserves_states_and_evidence_by_key(self):
        sh.apply_updates(self.map, [{"metric": "registers", "key": "0xf42a00a0", "state": "DECODED",
                                     "evidence": ["E9481", "disasm:0x00bc72d0"], "note": "VPH status read"}])
        sh.build_shards(self.db, self.map)
        it = self.item("VPH", "registers", "0xf42a00a0")
        self.assertEqual(it["state"], "DECODED")
        self.assertIn("E9481", it["evidence"])
        self.assertEqual(it["note"], "VPH status read")

    def test_rebuild_refuses_to_drop_researched_item(self):
        sh.apply_updates(self.map, [{"metric": "registers", "key": "0xf9000010", "state": "DECODED",
                                     "evidence": ["E9510"]}])
        c = sqlite3.connect(self.db)
        c.execute("DELETE FROM registers WHERE address=?", (0xF9000010,))
        c.commit()
        c.close()
        with self.assertRaises(sh.ShardError):
            sh.build_shards(self.db, self.map)
        sh.build_shards(self.db, self.map, allow_drop=True)

    def _mutate(self, did, fn):
        p = self.map / "shards" / dom.DOMAIN_BY_ID[did].filename
        d = sh.load_shard(p)
        fn(d)
        p.write_text(json.dumps(d), encoding="utf-8")

    def test_check_detects_count_drift(self):
        self._mutate("VPH", lambda d: d["registers"].pop())
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)

    def test_check_detects_duplicate_key(self):
        def dup(d):
            d["registers"][1]["address"] = d["registers"][0]["address"]
        self._mutate("VPH", dup)
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)

    def test_check_detects_non_unmapped_without_evidence(self):
        def strip(d):
            d["registers"][0]["evidence"] = []
        self._mutate("VPH", strip)
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)

    def test_check_detects_residue_without_reason(self):
        def res(d):
            d["registers"][0]["state"] = "RESIDUE"
            d["registers"][0]["evidence"] = ["E9510"]
        self._mutate("VPH", res)
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)

    def test_residue_with_reason_counts_as_done(self):
        sh.apply_updates(self.map, [{"metric": "registers", "key": "0xf9000010", "state": "RESIDUE",
                                     "reason": "misdecode", "evidence": ["disasm:0x00bc72d0"]}])
        s = dash.compute_summary(self.map)
        self.assertEqual(s["metrics"]["registers"]["states"].get("RESIDUE"), 1)
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 0)

    def test_check_detects_needs_runtime_without_probe(self):
        def nr(d):
            d["contracts"][0]["state"] = "CONTRACT"
            d["contracts"][0]["evidence"] = ["E9481"]
            d["contracts"][0]["model_contract"] = "unmodelled-with-spec"
            d["contracts"][0]["runtime"] = "needs-runtime"
        self._mutate("VPH", nr)
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)

    def test_needs_runtime_with_probe_counts_80_percent(self):
        probe = {"page": "0xf42a0000", "register": "+0x38", "expected": "bit 11 toggles around frame apply",
                 "cp_code": "0x00ba9380"}
        sh.apply_updates(self.map, [{"metric": "contracts", "key": "dom-vph", "state": "CONTRACT",
                                     "evidence": ["E9481"], "model_contract": "unmodelled-with-spec",
                                     "runtime": "needs-runtime", "probe": probe}])
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 0)
        self.assertAlmostEqual(sh.maturity_of(self.item("VPH", "contracts", "dom-vph")), 0.8)

    def test_check_detects_contract_without_model_status(self):
        def c(d):
            d["contracts"][0]["state"] = "CONTRACT"
            d["contracts"][0]["evidence"] = ["E9481"]
            d["contracts"][0].pop("model_contract", None)
        self._mutate("VPH", c)
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)

    def test_check_detects_denominator_and_identity_drift(self):
        p = self.map / "denominators.json"
        d = json.loads(p.read_text())
        d["registers_count"] += 1
        p.write_text(json.dumps(d))
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)
        d["registers_count"] -= 1
        d["image_sha256"] = "0" * 64
        p.write_text(json.dumps(d))
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)

    def test_check_detects_invalid_verifier_mark(self):
        self._mutate("VPH", lambda d: d["registers"][0].__setitem__("verifier", "MAYBE"))
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)


class MergeRules(IndexerTestCase):
    def merge(self, updates, **kw):
        return sh.apply_updates(self.map, updates, **kw)

    def test_promotion_without_evidence_is_refused_and_nothing_is_written(self):
        before = (self.map / "shards" / "VPH.json").read_bytes()
        with self.assertRaises(sh.ShardError):
            self.merge([{"metric": "registers", "key": "0xf42a0038", "state": "DECODED"},
                        {"metric": "registers", "key": "0xf42a00a0", "state": "DECODED", "evidence": ["E9481"]}])
        self.assertEqual((self.map / "shards" / "VPH.json").read_bytes(), before)

    def test_decoded_needs_evidence_beyond_the_tool(self):
        with self.assertRaises(sh.ShardError):
            self.merge([{"metric": "registers", "key": "0xf42a0038", "state": "DECODED", "evidence": ["tool:cpmap_scan"]}])

    def test_unknown_key_and_metric_refused(self):
        with self.assertRaises(sh.ShardError):
            self.merge([{"metric": "registers", "key": "0xf42affff", "state": "DECODED", "evidence": ["E9481"]}])
        with self.assertRaises(sh.ShardError):
            self.merge([{"metric": "bogus", "key": "x", "state": "DECODED", "evidence": ["E9481"]}])

    def test_worker_cannot_set_verifier_and_verifier_cannot_set_state(self):
        with self.assertRaises(sh.ShardError):
            self.merge([{"metric": "registers", "key": "0xf42a0038", "state": "DECODED", "evidence": ["E9481"],
                         "verifier": "PASS"}])
        with self.assertRaises(sh.ShardError):
            self.merge([{"metric": "registers", "key": "0xf42a0038", "state": "DECODED", "evidence": ["E9481"]}],
                       verifier=True)
        self.merge([{"metric": "registers", "key": "0xf42a0038", "verifier": "PASS", "verifier_note": "recomputed"}],
                   verifier=True)
        self.assertEqual(self.item("VPH", "registers", "0xf42a0038")["verifier"], "PASS")

    def test_demotion_needs_flag(self):
        self.merge([{"metric": "registers", "key": "0xf42a0038", "state": "DECODED", "evidence": ["E9481"]}])
        with self.assertRaises(sh.ShardError):
            self.merge([{"metric": "registers", "key": "0xf42a0038", "state": "LOCATED"}])
        self.merge([{"metric": "registers", "key": "0xf42a0038", "state": "LOCATED"}], allow_demote=True)

    def test_key_normalization_and_cli_merge_and_slice(self):
        w = self.root / "worker.json"
        w.write_text(json.dumps({"schema": sh.WORKER_SCHEMA, "worker": "w1", "updates": [
            {"metric": "intids", "key": "intid:160", "state": "DECODED", "evidence": ["E9481"], "note": "VPH status"},
            {"metric": "tasks", "key": "task:0xB1", "state": "DECODED", "evidence": ["E9481", "E9437"]}]}))
        self.assertEqual(ix.main(["merge", str(w), "--map-dir", str(self.map)]), 0)
        self.assertEqual(self.item("VPH", "intids", "intid:0x0a0")["state"], "DECODED")
        self.assertEqual(self.item("VPH", "tasks", "task:0xb1")["state"], "DECODED")
        bad = self.root / "bad.json"
        bad.write_text(json.dumps({"schema": "nope", "updates": []}))
        self.assertEqual(ix.main(["merge", str(bad), "--map-dir", str(self.map)]), 2)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ix.main(["slice", "--map-dir", str(self.map), "--domain", "VPH", "--state", "LOCATED", "--limit", "10"])
        out = json.loads(buf.getvalue())
        self.assertTrue(out["count"] >= 1)
        self.assertTrue(all(i["domain"] == "VPH" and i["state"] == "LOCATED" for i in out["items"]))

    def test_promote_command_requires_evidence(self):
        rc = ix.main(["promote", "0xf42a0038", "--map-dir", str(self.map), "--metric", "registers",
                      "--state", "DECODED"])
        self.assertEqual(rc, 2)
        rc = ix.main(["promote", "0xf42a0038", "--map-dir", str(self.map), "--metric", "registers",
                      "--state", "DECODED", "--evidence", "E9481,disasm:0x00bc72c0", "--note", "n"])
        self.assertEqual(rc, 0)
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 0)


class AtomicWrites(IndexerTestCase):
    def test_failed_replace_leaves_old_shard_and_no_temp_file(self):
        p = self.map / "shards" / "VPH.json"
        before = p.read_bytes()
        with mock.patch("os.replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                sh.write_shard(p, {"schema": "x", "domain": "VPH", "contracts": []})
        self.assertEqual(p.read_bytes(), before)
        self.assertEqual([x.name for x in p.parent.iterdir() if ".tmp" in x.name], [])

    def test_merge_failure_midway_never_half_writes(self):
        p = self.map / "shards" / "VPH.json"
        before = p.read_bytes()
        with mock.patch("os.replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                sh.apply_updates(self.map, [{"metric": "registers", "key": "0xf42a0038", "state": "DECODED",
                                             "evidence": ["E9481"]}])
        self.assertEqual(p.read_bytes(), before)
        json.loads(p.read_text())


class QueryTests(IndexerTestCase):
    def setUp(self):
        super().setUp()
        self.ix = q.Index(self.map, self.db)

    def tearDown(self):
        self.ix.db.close()

    def text(self, arg):
        return "\n".join(q.answer(self.ix, arg))

    def test_register_answer_has_state_label_verifier_and_details(self):
        t = self.text("0xF42A0038")
        self.assertIn("state LOCATED", t)
        self.assertIn("verifier unverified", t)
        self.assertIn("domain VPH", t)
        self.assertIn("model unmapped", t)
        self.assertIn("accessor 0x00bc72aa", t)
        self.assertIn("page state DECODED", t)

    def test_poll_and_page_answers(self):
        t = self.text("0xF42A00A0")
        self.assertIn("poll/wait candidate", t)
        t = self.text("page:0xF42A0000")
        self.assertIn("[PAGE 0xf42a0000]", t)
        self.assertIn("state DECODED", t)
        self.assertIn("touched by INTID 0x0a0", t)
        self.assertIn("touched by task 0xb1", t)

    def test_function_intid_task_contract_domain(self):
        self.assertIn("is the handler function of INTID 0x0a0", self.text("fn:0xBC72AA"))
        self.assertIn("is the handler function of INTID 0x0a0", self.text("FUN_00bc72aa"))
        t = self.text("intid:0xa0")
        self.assertIn("state LOCATED", t)
        self.assertIn("verifier", t)
        self.assertIn("handler 0x00bc7524", t)
        t = self.text("task:0xb1")
        self.assertIn("priority 12", t)
        self.assertIn("state LOCATED", t)
        self.assertIn("state CONTRACT", self.text("dom-jpg"))
        self.assertIn("[DOMAIN VPH]", self.text("VPH"))

    def test_verifier_mark_is_printed_after_a_verifier_merge(self):
        sh.apply_updates(self.map, [{"metric": "registers", "key": "0xf42a0038", "verifier": "FAIL",
                                     "verifier_note": "site is data"}], verifier=True)
        ix2 = q.Index(self.map, self.db)
        try:
            t = "\n".join(q.answer(ix2, "0xf42a0038"))
        finally:
            ix2.db.close()
        self.assertIn("verifier FAIL", t)

    def test_unknown_inputs(self):
        self.assertIn("not in the map", self.text("0xF42AFFFC"))
        self.assertIn("cannot parse", self.text("hello world"))
        self.assertIn("not in the INTNO table", self.text("intid:0x7ff"))

    def test_cli_without_db_still_answers_from_shards(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = q.main(["intid:0xa0", "--map-dir", str(self.map), "--db", str(self.root / "missing.sqlite")])
        self.assertEqual(rc, 0)
        self.assertIn("state LOCATED", buf.getvalue())
        self.assertIn("only tracked shard fields", buf.getvalue())

    def test_query_is_read_only(self):
        before = {p: p.read_bytes() for p in self.map.rglob("*") if p.is_file()}
        mtime = self.db.stat().st_mtime_ns
        self.text("0xF42A0038")
        after = {p: p.read_bytes() for p in self.map.rglob("*") if p.is_file()}
        self.assertEqual(before, after)
        self.assertEqual(self.db.stat().st_mtime_ns, mtime)


class SourceFields(unittest.TestCase):
    """Ghidra / sweep / table-indirect origin of items and the per-source denominators."""

    def setUp(self):
        self.root = FIX / "source_fields"
        shutil.rmtree(self.root, ignore_errors=True)
        self.map = self.root / "map"
        self.db = make_db(self.root / "out" / "cpmap.sqlite")
        c = sqlite3.connect(self.db)
        # function 0xB5B522 (JPG page 0xF55A0000) is a synthetic sweep function; the page 0xF55A1000 is declared only
        c.execute("INSERT INTO sweep_functions VALUES (?,?,?,?,?,?,?,?)",
                  (0xB5B522, "thumb", 12, "medium", "prologue", "", 0, 1))
        c.execute("INSERT INTO sites VALUES (?,?,?,?,?,?,?,?,?,?)",
                  (0xB5B522, 0xB5B530, 0xF55A0000, 0xF55A0000, 0, "W", 4, "movw/movt", None, 0))
        blk, ev = dom.block_of_page(0xF55A1000)
        st, ref = dom.model_of_page(0xF55A1000)
        c.execute("INSERT INTO pages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (0xF55A1000, "JPG", blk, ",".join(ev), st, ref, 0, 0, 0, 0, 0, 0, 0, "table-indirect"))
        c.execute("INSERT INTO declared_pages VALUES (?,?,?,?)",
                  (0xF55A1000, "aic-port-table-display,jpeg-unit-table", "image-derived", "E9470,E9480"))
        c.commit()
        c.close()
        self.counts = sh.build_shards(self.db, self.map)

    def item(self, did, metric, key):
        for it in sh.load_shard(self.map / "shards" / dom.DOMAIN_BY_ID[did].filename)[sh.FIELD_OF[metric]]:
            if str(it[sh.KEY_OF[metric]]) == key:
                return it
        raise KeyError(key)

    def test_page_sources_confidence_and_declared_fields(self):
        self.assertEqual(self.item("VPH", "pages", "0xf42a0000")["source"], "ghidra")
        p = self.item("JPG", "pages", "0xf55a0000")
        self.assertEqual((p["source"], p["confidence"], p["sweep_sites"]), ("sweep", "medium", 1))
        d = self.item("JPG", "pages", "0xf55a1000")
        self.assertEqual(d["source"], "table-indirect")
        self.assertEqual(d["declared_by"], ["aic-port-table-display", "jpeg-unit-table"])
        self.assertEqual(d["declared_evidence"], ["E9470", "E9480"])
        self.assertNotIn("confidence", d)

    def test_declared_page_is_located_even_inside_a_seeded_range(self):
        self.assertEqual(self.item("JPG", "pages", "0xf55a1000")["state"], "LOCATED")
        self.assertEqual(self.item("JPG", "pages", "0xf55a1000")["evidence"], [sh.TOOL_EVIDENCE])
        self.assertEqual(self.item("JPG", "pages", "0xf55a0000")["state"], "CONTRACT")  # page with a site keeps its E9470 seed

    def test_function_and_register_sources(self):
        f = self.item("JPG", "functions", "0x00b5b522")
        self.assertEqual((f["source"], f["confidence"]), ("sweep", "medium"))
        self.assertEqual(self.item("VPH", "functions", "0x00bc72aa")["source"], "ghidra")
        self.assertEqual(self.item("JPG", "registers", "0xf55a0000")["source"], "sweep")
        self.assertEqual(self.item("VPH", "registers", "0xf42a0038")["source"], "ghidra")
        self.assertEqual(self.item("VPH", "intids", "intid:0x0a0")["source"], "table")
        self.assertEqual(self.item("VPH", "tasks", "task:0xb1")["source"], "table")
        self.assertEqual(self.item("VPH", "contracts", "dom-vph")["source"], "table")

    def test_denominators_json_splits_sources_and_the_dashboard_reports_them(self):
        den = json.loads((self.map / "denominators.json").read_text())
        self.assertEqual(den["sources"]["total"]["pages"], {"ghidra": 2, "sweep": 1, "table-indirect": 1})
        self.assertEqual(den["pages_count"], 4)
        self.assertEqual(sum(den["sources"]["total"]["pages"].values()), den["pages_count"])
        self.assertEqual(den["sources"]["by_domain"]["JPG"]["pages"], {"sweep": 1, "table-indirect": 1})
        self.assertIn("counts once", den["sources_rule"])
        s = dash.compute_summary(self.map)
        self.assertEqual(s["metrics"]["pages"]["sources"]["table-indirect"]["count"], 1)
        self.assertIn("table-indirect", dash.render_markdown(s))
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 0)

    def test_source_count_drift_fails_the_check(self):
        p = self.map / "shards" / "VPH.json"
        d = sh.load_shard(p)
        d["registers"][0]["source"] = "table"
        p.write_text(json.dumps(d), encoding="utf-8")
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 1)

    def test_sweep_item_without_confidence_is_invalid(self):
        it = dict(self.item("JPG", "functions", "0x00b5b522"))
        it.pop("confidence")
        self.assertTrue(any("confidence" in e for e in sh.item_errors("functions", it)))
        it["confidence"] = "medium"
        it["source"] = "bogus"
        self.assertTrue(any("source" in e for e in sh.item_errors("functions", it)))

    def test_rebuild_is_identical_and_keeps_research_on_sweep_items(self):
        sh.apply_updates(self.map, [{"metric": "functions", "key": "0xb5b522", "state": "DECODED",
                                     "evidence": ["E9470", "disasm:0x00b5b522"]}])
        sh.build_shards(self.db, self.map)
        f = self.item("JPG", "functions", "0x00b5b522")
        self.assertEqual((f["state"], f["source"], f["confidence"]), ("DECODED", "sweep", "medium"))
        before = {x.name: x.read_bytes() for x in (self.map / "shards").glob("*.json")}
        sh.build_shards(self.db, self.map)
        self.assertEqual(before, {x.name: x.read_bytes() for x in (self.map / "shards").glob("*.json")})

    def test_database_without_sweep_tables_falls_back_to_ghidra(self):
        c = sqlite3.connect(self.db)
        c.execute("DROP TABLE sweep_functions")
        c.execute("DROP TABLE declared_pages")
        c.commit()
        c.close()
        out = self.root / "map2"
        sh.build_shards(self.db, out)
        den = json.loads((out / "denominators.json").read_text())
        self.assertNotIn("sweep", den["sources"]["total"]["pages"])


class AuditRound(IndexerTestCase):
    """A recall-audit round adds items (source ``audit``) and keeps every researched mark of the existing ones."""

    AUDIT_FN = 0xB5C000

    def _add_audit_rows(self):
        c = sqlite3.connect(self.db)
        pg = 0xF4930000
        blk, ev = dom.block_of_page(pg)
        st, ref = dom.model_of_page(pg)
        c.execute("INSERT INTO pages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (pg, dom.domain_of_page(pg), blk, ",".join(ev), st, ref, 1, 1, 1, 0, 0, 1, 0, "movw/movt"))
        c.execute("INSERT INTO registers VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (0xF4930004, pg, dom.domain_of_page(pg), 1, 0, 0, 1, 0, "4", "movw/movt", ""))
        c.execute("INSERT INTO registers VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                  (0xF42A0044, 0xF42A0000, "VPH", 0, 1, 0, 1, 0, "4", "path-join", ""))
        c.execute("INSERT INTO functions VALUES (?,?,?,?,?,?,?,?,?)",
                  (self.AUDIT_FN, "thumb", 9, dom.domain_of_page(pg), "0xf4930000,0xf42a0000", 1, 1, 0, 0))
        c.execute("INSERT INTO function_extents VALUES (?,?,?,?,?)",
                  (self.AUDIT_FN, "thumb", 9, self.AUDIT_FN, self.AUDIT_FN + 0x20))
        c.executemany("INSERT INTO sites VALUES (?,?,?,?,?,?,?,?,?,?)", [
            (self.AUDIT_FN, self.AUDIT_FN + 8, 0xF4930004, pg, 4, "R", 4, "movw/movt", None, 0),
            (self.AUDIT_FN, self.AUDIT_FN + 14, 0xF42A0044, 0xF42A0000, 0x44, "W", 4, "path-join", None, 0)])
        c.execute("INSERT INTO audit_functions VALUES (?,?,?,?,?,?,?,?)",
                  (self.AUDIT_FN, "thumb", 9, "low", "audit-prologue", "", 0, 1))
        c.commit()
        c.close()

    def test_new_items_are_audit_and_existing_items_keep_every_mark(self):
        sh.apply_updates(self.map, [{"metric": "registers", "key": "0xf42a00a0", "state": "DECODED",
                                     "evidence": ["E9481", "disasm:0x00bc72d0"], "note": "VPH status read"}])
        sh.apply_updates(self.map, [{"metric": "registers", "key": "0xf42a00a0", "verifier": "PASS",
                                     "verifier_note": "checked"}], verifier=True)
        before = {(d, m): {str(i[k]): dict(i) for i in self.shard(d)[f]}
                  for d in dom.DOMAIN_IDS for m, f, k in sh.METRIC_FIELDS}
        shutil.copytree(self.map, self.root / "backup")
        self._add_audit_rows()
        counts = sh.build_shards(self.db, self.map, audit_round=1)
        rep = audit.check_preserved(self.root / "backup", self.map)
        self.assertEqual(rep["problems"], [], rep)
        self.assertEqual(rep["added_by_metric"], {"functions": 1, "pages": 1, "registers": 2})
        self.assertEqual((counts["pages"], counts["registers"], counts["functions"]), (4, 6, 3))
        new_pg = self.item("ISP" if dom.domain_of_page(0xF4930000) == "ISP" else dom.domain_of_page(0xF4930000),
                           "pages", "0xf4930000")
        self.assertEqual((new_pg["source"], new_pg["state"], new_pg["audit_round"]), ("audit", "LOCATED", 1))
        self.assertEqual(new_pg["audit_via"], "sweep")
        fn = self.item(dom.domain_of_page(0xF4930000), "functions", hex(self.AUDIT_FN).replace("0x", "0x00"))
        self.assertEqual((fn["source"], fn["audit_via"]), ("audit", "audit"))
        reg = self.item("VPH", "registers", "0xf42a0044")
        self.assertEqual((reg["source"], reg["state"]), ("audit", "LOCATED"))
        # every old item is unchanged in state, evidence, verifier, note and source
        for (d, m), items in before.items():
            k = sh.KEY_OF[m]
            now = {str(i[k]): i for i in self.shard(d)[sh.FIELD_OF[m]]}
            for key, old in items.items():
                for fld in ("state", "evidence", "verifier", "verifier_note", "note", "source"):
                    self.assertEqual(now[key].get(fld), old.get(fld), (d, m, key, fld))
        dn = json.loads((self.map / "denominators.json").read_text(encoding="utf-8"))
        self.assertEqual(dn["version"], 2)
        self.assertEqual(dn["audit"]["rounds"][0]["added"], {"contracts": 0, "pages": 1, "registers": 2, "functions": 1,
                                                             "intids": 0, "tasks": 0})
        self.assertEqual(dn["sources"]["total"]["registers"]["audit"], 2)
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 0)
        # a later normal rebuild keeps the label and the version
        sh.build_shards(self.db, self.map)
        self.assertEqual(self.item("VPH", "registers", "0xf42a0044")["source"], "audit")
        dn2 = json.loads((self.map / "denominators.json").read_text(encoding="utf-8"))
        self.assertEqual((dn2["version"], dn2["audit"]), (2, dn["audit"]))
        self.assertEqual(dash.main(["--map-dir", str(self.map), "--check"]), 0)
        # the preservation check rejects a changed mark of an old item and a researched new item
        sh.apply_updates(self.map, [{"metric": "registers", "key": "0xf42a0038", "state": "DECODED",
                                     "evidence": ["E9481"]}])
        self.assertTrue(audit.check_preserved(self.root / "backup", self.map)["problems"])

    def test_first_build_without_existing_shards_is_not_relabelled(self):
        shutil.rmtree(self.map)
        sh.build_shards(self.db, self.map, audit_round=1)
        self.assertNotIn("audit", {it.get("source") for d in dom.DOMAIN_IDS for it in self.shard(d)["registers"]})


if __name__ == "__main__":
    unittest.main()
