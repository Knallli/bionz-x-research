"""Tests for the E0885 object-buffer concrete replay and Capstone disassembly ledger."""
from __future__ import annotations

from contextlib import closing
from copy import deepcopy
import json
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.research import elf_leaf_specs as specs  # noqa: E402
from tools.research import elf_linked_specs as linked  # noqa: E402
from tools.research import libmpr_ifo_accessor_contracts as ifo  # noqa: E402
from tools.research import libmpr_m9r_pcode as pcode  # noqa: E402
from tools.research import libmpr_m9r_pcode_continuation as continuation  # noqa: E402
from tools.research import libmpr_m9r_unwind_entries as unwind_entries  # noqa: E402
from tools.research import libmpr_m9r_entry_chains as entry_chains  # noqa: E402
from tools.research import libmpr_m9r_arm_mode as arm_mode  # noqa: E402
from tools.research import libmpr_m9r_guarded_tables as guarded_tables  # noqa: E402
from tools.research import libmpr_m9r_vtable_entries as vtable_entries  # noqa: E402
from tools.research import libmpr_m9r_alternate_flow as alternate_flow  # noqa: E402
from tools.research import libmpr_m9r_contracts as contracts  # noqa: E402
from tools.research import libmpr_object_replay as obj  # noqa: E402
from tools.research import libmpr_xavc_record_callback as callback  # noqa: E402

MAP_DIR = ROOT / "docs" / "libmpr-map"


class ObjectReplayLedgerTests(unittest.TestCase):
    def test_pinned_index_and_parts_and_sizes(self) -> None:
        counts = specs.object_replay_rows(MAP_DIR)
        self.assertEqual(dict(counts), {"M9R": 27141})
        index_doc, rows = obj.read_ledger(MAP_DIR)
        self.assertEqual(index_doc["evidence"], "E0885")
        self.assertEqual(index_doc["library"], "libmpr")
        self.assertEqual(len(rows), 27141)
        for part in index_doc["parts"]:
            size = (MAP_DIR / part["file"]).stat().st_size
            self.assertLess(size, 2 * 1024 * 1024)
            self.assertLess(size, 1_500_000)

    def test_ascending_vas_valid_states_and_disjointness(self) -> None:
        _index, rows = obj.read_ledger(MAP_DIR)
        vas = [int(r[0], 16) for r in rows]
        self.assertEqual(vas, sorted(vas))
        self.assertEqual(len(set(vas)), len(vas))

        for row in rows:
            self.assertIn(row[1], ("D", "L"))
            self.assertIn(row[4], ("T", "A"))
            self.assertEqual(len(row[8]), 4)
            if row[1] == "D":
                self.assertGreaterEqual(row[8].count("R"), obj.CLEAN_RUNS)
            else:
                self.assertLess(row[8].count("R"), obj.CLEAN_RUNS)

        va_set = set(vas)
        e2745 = {int(r["va"], 16) for r in specs.internal_rows_of(MAP_DIR)}
        e2751_idx = json.loads((MAP_DIR / specs.LINKED_INTERNAL_INDEX).read_text(encoding="utf-8"))
        e2751 = {
            int(json.loads(line)[0], 16)
            for p in e2751_idx["parts"]
            for line in (MAP_DIR / p["file"]).read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
        e2753 = {
            int(json.loads(line)[0], 16)
            for line in (MAP_DIR / specs.TAIL_WITNESS_LEDGER).read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
        self.assertEqual(va_set & e2745, set())
        self.assertEqual(va_set & e2751, set())
        self.assertEqual(va_set & e2753, set())

    def test_check_internal_shards_agrees(self) -> None:
        index_doc, lines = linked.read_internal_ledger(MAP_DIR)
        linked.check_internal_shards(MAP_DIR, index_doc, lines)
        shard = json.loads((MAP_DIR / "shards" / "M9R_residue.json").read_text(encoding="utf-8"))
        self.assertEqual(shard["functions"]["unmapped"], 0)
        obj_idx, historical_rows = obj.read_ledger(MAP_DIR)
        promoted = pcode.graded_addresses(MAP_DIR, historical_rows)
        additional = continuation.graded_addresses(MAP_DIR, historical_rows, promoted)
        self.assertEqual(len(additional), 1066)
        self.assertFalse(promoted & additional)
        unwind = unwind_entries.graded_addresses(MAP_DIR, historical_rows)
        self.assertEqual(len(unwind), 1156)
        self.assertFalse(unwind & (promoted | additional))
        chains = entry_chains.graded_addresses(MAP_DIR, historical_rows)
        self.assertEqual(len(chains), 962)
        self.assertEqual(len(entry_chains.recorded_addresses(MAP_DIR, historical_rows)), 964)
        self.assertFalse(chains & (promoted | additional | unwind))
        alternate_mode = arm_mode.graded_addresses(MAP_DIR, historical_rows)
        self.assertEqual(len(alternate_mode), 120)
        self.assertEqual(len(arm_mode.recorded_addresses(MAP_DIR, historical_rows)), 134)
        self.assertFalse(alternate_mode & (promoted | additional | unwind | chains))
        tables = guarded_tables.graded_addresses(MAP_DIR, historical_rows)
        self.assertEqual(len(tables), 600)
        self.assertFalse(tables & (promoted | additional | unwind | chains | alternate_mode))
        typed = vtable_entries.graded_addresses(MAP_DIR, historical_rows)
        self.assertEqual(len(typed), 101)
        self.assertFalse(typed & (promoted | additional | unwind | chains | alternate_mode | tables))
        total = obj.decompiled_overlay_count(MAP_DIR, historical_rows)
        proven = contracts.promotion_counts(MAP_DIR, historical_rows)
        self.assertEqual(sum(proven.values()), 241)
        self.assertEqual(
            shard["functions"]["located"],
            obj_idx["totals"]["LOCATED"] - total - proven["L"],
        )
        self.assertGreaterEqual(shard["functions"]["decompiled"],
                                obj_idx["totals"]["DECOMPILED"] + total - proven["D"])

    def test_tampered_index_or_part_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_map = Path(tmp)
            shutil.copy(MAP_DIR / obj.INDEX_NAME, tmp_map / obj.INDEX_NAME)
            index_doc = json.loads((tmp_map / obj.INDEX_NAME).read_text(encoding="utf-8"))
            for part in index_doc["parts"]:
                shutil.copy(MAP_DIR / part["file"], tmp_map / part["file"])
            # Tamper part 1
            p1 = tmp_map / index_doc["parts"][0]["file"]
            p1.write_bytes(p1.read_bytes() + b"\n")
            with self.assertRaises(SystemExit):
                specs.object_replay_rows(tmp_map)
            # Tamper index
            (tmp_map / obj.INDEX_NAME).write_text(
                json.dumps({**index_doc, "rows": 0}) + "\n", encoding="utf-8"
            )
            with self.assertRaises(SystemExit):
                specs.object_replay_rows(tmp_map)

    def test_exact_alternate_flow_net_and_future_ownership_boundaries(self) -> None:
        _, historical = obj.read_ledger(MAP_DIR)
        earlier = obj.earlier_decompiled_overlays(MAP_DIR, historical)
        located = alternate_flow.pre_promotion_population(MAP_DIR, historical, earlier)
        update = alternate_flow.read_update(MAP_DIR, historical, earlier, located)
        self.assertEqual((len(update.promoted), len(update.owners), len(update.withdrawn), update.net),
                         (336, 45, 40, 296))
        self.assertEqual(obj.decompiled_overlay_count(MAP_DIR, historical),
                         sum(map(len, earlier.values())) + update.net)
        self.assertEqual(len(update.withdrawn & earlier["E9651"]), 5)
        self.assertEqual(len(update.withdrawn & earlier["E9823"]), 5)
        prior_split = guarded_tables.withdrawn_addresses(MAP_DIR, "E9828")
        disallowed = [min(update.promoted), min(update.owners - update.withdrawn),
                      min(update.withdrawn), min(prior_split)]
        for address in disallowed:
            with self.subTest(address=address), self.assertRaises(ValueError):
                obj.decompiled_overlay_count(MAP_DIR, historical, {"E9999": {address}})

    def test_alternate_flow_reapplies_idempotently_without_earlier_recredit(self) -> None:
        # Use a private copy so a regression cannot write to the real shard.
        with tempfile.TemporaryDirectory() as tmp:
            temp_map = Path(tmp) / "libmpr-map"
            shutil.copytree(MAP_DIR, temp_map)
            shard_path = temp_map / "shards" / pcode.SHARD
            applied = json.loads(shard_path.read_bytes())
            baseline = deepcopy(applied)
            for accessor in ifo.ACCESSORS:
                self.assertEqual(baseline["functions"]["states"].pop(f"{accessor.constructor:#010x}"), ifo.PROMOTED)
            # Reconstruct the historical pre-E9844 aggregate independently of
            # any replay cohorts added to the live shard after the callback.
            baseline["functions"].update(located=3_618, decompiled=30_014,
                                         spec_ready=baseline["functions"]["total"] - 3_618 - 30_014)
            shard_path.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(alternate_flow.apply(temp_map), 296)
            self.assertEqual(callback.apply_grade(temp_map), 1)
            historical = json.loads(shard_path.read_bytes())
            self.assertEqual(historical["functions"]["located"], 3_322)
            self.assertEqual(historical["functions"]["decompiled"], 30_309)
            for module in (pcode, continuation, unwind_entries, entry_chains, arm_mode,
                           guarded_tables, vtable_entries, alternate_flow, contracts):
                with self.subTest(module=module.__name__):
                    self.assertEqual(module.apply(temp_map), 0)
            self.assertEqual(callback.apply_grade(temp_map), 0)
            self.assertEqual(json.loads(shard_path.read_bytes()), historical)

            # M2E is already applied in this copy. Complete only the missing M9R side.
            database = Path(tmp) / "ifo.sqlite"
            with closing(sqlite3.connect(database)) as db, db:
                db.execute("CREATE TABLE meta (key, value)")
                db.execute("INSERT INTO meta VALUES (?, ?)", ("image_sha256", ifo.IMAGE))
                db.execute("CREATE TABLE exports (symbol, vaddr, size, domain)")
                db.execute("CREATE TABLE functions (vaddr, name, domain)")
                for accessor in ifo.ACCESSORS:
                    db.execute("INSERT INTO exports VALUES (?, ?, ?, ?)",
                               (accessor.symbol, accessor.update, ifo.UPDATE_SIZE, "M2E"))
                    db.execute("INSERT INTO functions VALUES (?, ?, ?)", (accessor.update, accessor.symbol, "M2E"))
                    db.execute("INSERT INTO functions VALUES (?, ?, ?)", (accessor.constructor, None, "M9R"))
            result = ifo.apply_grade(database, temp_map / "shards")
            self.assertEqual(result["export_promotions"], [])
            self.assertEqual(list(result["function_promotions"]), ["M9R"])
            self.assertEqual(ifo.apply_grade(database, temp_map / "shards")["function_promotions"], {})
            self.assertEqual(callback.apply_grade(temp_map), 0)
            self.assertEqual(json.loads(shard_path.read_bytes())["functions"]["decompiled"], 30_307)
            shard_path.write_text(json.dumps(applied, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(ifo.apply_grade(database, temp_map / "shards")["function_promotions"], {})
            self.assertEqual(callback.apply_grade(temp_map), 0)
            self.assertEqual(json.loads(shard_path.read_bytes()), applied)


if __name__ == "__main__":
    unittest.main()
