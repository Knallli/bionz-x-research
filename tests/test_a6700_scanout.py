import json
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_scanout as s


def row(n, clear, uniform, sha, changed=True):
    return {"seq": n, "gpe": 0, "draw_count": n + 1, "clear": clear, "uniform": uniform,
            "all_zero": uniform, "changed": changed, "sha256": sha, "nonzero_pixels": 0}


class ScanoutSummaryTests(unittest.TestCase):
    def write(self, d, rows):
        (Path(d) / s.LOG_NAME).write_text("".join(json.dumps(r) + "\n" for r in rows))

    def test_clear_only_is_not_content(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, [row(0, True, True, "a"), row(1, True, True, "a", False)])
            r = s.summarize(Path(d))
            self.assertEqual((r["draws_logged"], r["non_clear_draws"]), (2, 0))
            self.assertFalse(r["content_frame_reached"])

    def test_uniform_partial_fill_is_not_content_but_nonuniform_blit_is(self):
        with tempfile.TemporaryDirectory() as d:
            self.write(d, [row(0, True, True, "a"), row(1, False, True, "a", False),
                           row(2, False, False, "b")])
            r = s.summarize(Path(d))
            self.assertEqual(r["non_clear_draws"], 2)
            self.assertEqual(r["first_non_clear_draw"]["seq"], 1)
            self.assertEqual(r["first_content_draw"]["draw_count"], 3)
            self.assertEqual(r["distinct_window_hashes"], 2)

    def test_missing_log_is_empty_not_success(self):
        with tempfile.TemporaryDirectory() as d:
            r = s.summarize(Path(d))
            self.assertEqual(r["draws_logged"], 0)
            self.assertFalse(r["content_frame_reached"])


if __name__ == "__main__":
    unittest.main()
