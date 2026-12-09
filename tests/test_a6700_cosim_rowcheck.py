"""Row pairing of the co-sim row checker on a constructed harness run directory."""
import json
import tempfile
import unittest
from pathlib import Path

from tools.research.a6700_cosim_rowcheck import build_report


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


class RowCheckTest(unittest.TestCase):
    def test_bell_and_reply_attach_to_the_preceding_row(self):
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            wr = {"source": "ap", "kind": "WRITE", "action": "forward",
                  "reason": "AP bank-A publish -> CP guest ring page"}
            decisions = [wr, {"source": "ap", "kind": "BELL", "action": "forward"},
                         {"source": "cp", "kind": "WRITE", "action": "forward"}, wr]
            _write(d / "harness.json", json.dumps({"bridge": {
                "decisions": decisions,
                "counters": {"writes": {"ap->cp": 2, "cp->ap": 1},
                             "bells": {"ap->cp": 1, "cp->ap": 0}, "reads": {}}}}))
            _write(d / "ap" / "model.log",
                   "a6700-pciedma: link route bank A q=0 cmd=0x300: A1 AP send -> CP ring "
                   "HIGH window page 0 slot 0\n"
                   "a6700-sendtrace: #1 t=1 ns idx 0: dst=0x92840747 len=8 src=0x81cf61cd "
                   "payload_pa=0x4081ff8c0\n"
                   "a6700-sendtrace:   payload[8]: 0d 20 3f 03 08 00 01 80\n"
                   "a6700-pciedma: link route bank A q=0 cmd=0x300: A1 AP send -> CP ring "
                   "HIGH window page 0 slot 1 epoch=60\n")
            _write(d / "cp" / "stderr.log", "")
            rep = build_report(d)
        self.assertEqual(len(rep.rows), 2)
        self.assertEqual((rep.rows[0].bell, rep.rows[0].reply_writes), (1, 1))
        self.assertEqual((rep.rows[1].bell, rep.rows[1].reply_writes), (0, 0))
        self.assertEqual(rep.rows[0].ident["cmd"], 0x033F)
        self.assertEqual((rep.rows[0].epoch, rep.rows[1].epoch), (None, 60))   # F-103
        self.assertIn("SYSTEM_SOUND", rep.rows[0].expected["name"])
        self.assertIsNone(rep.rows[1].ident)


if __name__ == "__main__":
    unittest.main()
