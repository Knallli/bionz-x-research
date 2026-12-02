import json
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_verdict as v

EVENT = {"name": "content-frame", "kind": "target", "guest_ns": 123, "icount": 456, "vcpu": 0,
         "pc": "0x0000000000401000"}


class VerdictTests(unittest.TestCase):
    def test_exit_codes(self):
        self.assertEqual([v.exit_code(n) for n in ("reached", "idle", "budget", "fault", "refused",
                                                  "guard", "error")], [0, 10, 11, 20, 30, 40, 2])
        self.assertEqual(v.exit_code("legacy-stall"), 40)
        self.assertEqual(v.exit_code("nonsense"), 2)

    def test_qom_json(self):
        self.assertFalse(v.parse_qom_json('{"verdict":"running"}')["final"])
        self.assertFalse(v.parse_qom_json('{"verdict":"off"}')["final"])
        r = v.parse_qom_json(json.dumps({"verdict": "reached", "event": EVENT, "end_guest_ns": 130}))
        self.assertTrue(r["final"])
        self.assertEqual(r["event"]["pc_int"], 0x401000)
        self.assertEqual(v.parse_qom_json("not json")["verdict"], "error")

    def test_jsonl_reader_drops_truncated_tail(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "rc.jsonl"
            p.write_text(json.dumps(EVENT) + "\n" + json.dumps({"window": 0, "polls": 500}) + "\n"
                         '{"verdict":"idle","even')
            r = v.read_runctl_jsonl(p)
            self.assertEqual(len(r["events"]), 1)
            self.assertEqual(len(r["windows"]), 1)
            self.assertIsNone(r["verdict"])
            self.assertTrue(r["truncated"])
            p.write_text(json.dumps({"verdict": "budget", "event": EVENT}) + "\n")
            self.assertEqual(v.read_runctl_jsonl(p)["verdict"]["verdict"], "budget")
        self.assertTrue(v.read_runctl_jsonl("/nonexistent/rc.jsonl")["missing"])

    def test_legacy_never_becomes_a_guest_verdict(self):
        legacy = v.resolve(None, "stall")
        self.assertEqual((legacy["name"], legacy["source"], legacy["event"]), ("legacy-stall", "legacy", None))
        self.assertEqual(v.resolve(None, "max-wall")["name"], "guard")
        self.assertEqual(v.resolve(None, "exited", 3)["name"], "error")
        ctl = v.resolve(v.parse_qom_json({"verdict": "fault", "event": EVENT}), "stall")
        self.assertEqual((ctl["name"], ctl["exit_code"], ctl["source"]), ("fault", 20, "controller"))
        running = v.resolve(v.parse_qom_json('{"verdict":"running"}'), "max-wall")
        self.assertEqual(running["source"], "legacy")

    def test_summary_v2_keeps_v1_fields(self):
        v1 = {"exit_status": "stall at 3 s wall: x", "verdict": "stall", "verdict_reason": "x",
              "returncode": -15, "wall_seconds": 3.0}
        out = v.summary_v2(v1, v.resolve(None, "stall"), {"events": [EVENT], "windows": []})
        for k, val in v1.items():
            self.assertEqual(out[k], val)
        self.assertEqual(out["schema_version"], 2)
        self.assertEqual(out["run_verdict"]["name"], "legacy-stall")
        self.assertEqual(len(out["runctl"]["events"]), 1)
        self.assertEqual(v1["verdict"], "stall")  # input untouched

    def test_same_result(self):
        a = {"name": "reached", "event": dict(EVENT)}
        b = {"name": "reached", "event": dict(EVENT)}
        self.assertTrue(v.same_result(a, b))
        b["event"]["icount"] = 457
        self.assertFalse(v.same_result(a, b))
        self.assertTrue(v.same_result(a, b, fields=("name", "guest_ns")))


if __name__ == "__main__":
    unittest.main()
