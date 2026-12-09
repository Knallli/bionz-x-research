"""Verify AGENTS.md stays concise and no historical evidence/hashes were lost."""
import re
import unittest
from pathlib import Path
from tests.doc_pins import doc_pin  # doc/source-text pins run with PRISM_DOC_TESTS=1

ROOT = Path(__file__).resolve().parents[1]
# The tracked file is AGENTS.MD; accept either casing so case-sensitive filesystems
# (Linux, containers) and case-insensitive ones (macOS, Windows) check the same file.
AGENTS_CANDIDATES = ("AGENTS.md", "AGENTS.MD")
ARCHIVE_MD = ROOT / "docs" / "archives" / "agent-notes-2026-11-13-e0210-to-e0476.md"

EVIDENCE_RE = re.compile(r"\bE0\d{3}\b")
SHA256_RE = re.compile(r"\b[0-9a-f]{64}\b")


def agents_md_path() -> Path | None:
    """The first existing candidate spelling, or None (the test then fails, never skips)."""
    for name in AGENTS_CANDIDATES:
        if (ROOT / name).is_file():
            return ROOT / name
    return None


class TestAgentsMdArchiveIntegrity(unittest.TestCase):
    def setUp(self):
        self.agents_md = agents_md_path()
        self.assertIsNotNone(self.agents_md, f"neither {' nor '.join(AGENTS_CANDIDATES)} exists in {ROOT}")

    def test_agents_md_is_concise(self):
        size = self.agents_md.stat().st_size
        self.assertLess(size, 12_288, f"{self.agents_md.name} grew too large ({size} bytes); keep historical logs in docs/archives/")

    @doc_pin
    def test_archive_exists_and_preserves_all_historical_records(self):
        self.assertTrue(ARCHIVE_MD.is_file(), f"missing archive {ARCHIVE_MD}")
        archive_text = ARCHIVE_MD.read_text(encoding="utf-8")
        agents_text = self.agents_md.read_text(encoding="utf-8")
        combined = agents_text + "\n" + archive_text

        # Every key milestone E-ID from the pre-reorg AGENTS.md must remain present
        # across AGENTS.md + archive.
        for eid in (
            "E0210", "E0219", "E0222", "E0226", "E0227", "E0234",
            "E0297", "E0298", "E0300", "E0301", "E0302", "E0304",
            "E0305", "E0306", "E0307", "E0308", "E0309", "E0310",
            "E0311", "E0312", "E0313", "E0314", "E0320", "E0340",
            "E0414", "E0415", "E0416", "E0425", "E0448", "E0454",
            "E0456", "E0458", "E0465", "E0467", "E0468", "E0471",
            "E0476",
        ):
            self.assertIn(eid, combined, f"lost evidence reference {eid}")

        # Critical safety notes must remain in the agents file itself.
        self.assertIn("E0454", agents_text)
        self.assertIn("E0297", agents_text)
        self.assertIn("A:/dev/mmca", agents_text)
        self.assertIn("B:/dev/nflasha23", agents_text)
        self.assertGreater(len(EVIDENCE_RE.findall(archive_text)), 50)
        self.assertGreaterEqual(len(SHA256_RE.findall(combined)), 1)


if __name__ == "__main__":
    unittest.main()
