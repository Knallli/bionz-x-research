"""Run the ILCE-6700 behaviour test subset (architecture review P5).

The subset is every ``tests/test_a6700_*.py``, ``tests/test_cp_*.py`` and
``tests/test_frontier_check.py``. By default the doc and source-text pin tests
(``@doc_pin``, ``tests/doc_pins.py``) inside it are skipped, so an unrelated Markdown or
source edit cannot turn the loop red. Pins that protect a safety note or a hash are not
tagged and always run.

Usage (repository root)::

    python -m tools.research.a6700_tests               # behaviour subset, pins skipped
    python -m tools.research.a6700_tests --with-pins   # also run the tagged pins (CI, before doc commits)
    python -m tools.research.a6700_tests --list        # print the matched test files

Extra arguments are not forwarded; for one file use ``python -m unittest tests.<module>``.
Exit code is 0 when all tests pass (skips allowed), 1 otherwise.
"""
from __future__ import annotations

import argparse
import os
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TESTS = ROOT / "tests"
PATTERNS = ("test_a6700_*.py", "test_cp_*.py", "test_frontier_check.py")


def test_files() -> list[Path]:
    return sorted({p for pattern in PATTERNS for p in TESTS.glob(pattern)})


class _ProgressResult(unittest.TextTestResult):
    """Print one stderr progress line per test module so long runs are not silent."""

    _module: str | None = None

    def startTest(self, test):
        module = type(test).__module__
        if module != self._module:
            self._module = module
            print(f"a6700_tests: {module} ({self.testsRun} tests so far)", file=sys.stderr, flush=True)
        super().startTest(test)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--with-pins", action="store_true", help="also run the @doc_pin tests (sets PRISM_DOC_TESTS=1)")
    ap.add_argument("--list", action="store_true", help="print the matched test files and exit")
    args = ap.parse_args(argv)
    files = test_files()
    if args.list:
        print("\n".join(p.relative_to(ROOT).as_posix() for p in files))
        return 0
    if args.with_pins:
        os.environ["PRISM_DOC_TESTS"] = "1"
    for path in (str(TESTS), str(ROOT)):
        if path not in sys.path:
            sys.path.insert(0, path)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.loadTestsFromName(p.stem) for p in files)
    start = time.monotonic()
    result = unittest.TextTestRunner(verbosity=0, resultclass=_ProgressResult).run(suite)
    print(f"a6700_tests: {len(files)} files, {result.testsRun} tests, {len(result.skipped)} skipped, "
          f"{time.monotonic() - start:.1f} s, pins {'on' if args.with_pins else 'skipped'}")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
