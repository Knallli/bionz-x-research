"""Opt-in marker for documentation and source-text pin tests (architecture review P5).

A *doc pin* asserts on the text of a tracked Markdown file or of a source file (a sentence,
a link, a hash, a wiring string) rather than on behaviour. Doc pins are kept and run in CI,
in ``tools.research.ci_check`` and before commits that touch docs, but they are skipped in
the default focused loop so that an unrelated doc edit does not turn that loop red.

Run them with::

    $env:PRISM_DOC_TESTS = "1"; .\\venv\\Scripts\\python.exe -m unittest discover -s tests -q   # PowerShell
    PRISM_DOC_TESTS=1 python3 -m unittest discover -s tests -q                                 # POSIX

Mark a test method (or a whole TestCase class) with ``@doc_pin``. Do not use it to hide a
behaviour test; the assertions of a marked test are unchanged.
"""
import functools
import os
import unittest

DOC_TESTS_ENV = "PRISM_DOC_TESTS"


def doc_tests_enabled() -> bool:
    return os.environ.get(DOC_TESTS_ENV) == "1"


def doc_pin(test):
    """Skip ``test`` at run time unless PRISM_DOC_TESTS=1 (read per call, so a runner may set it late)."""
    if isinstance(test, type):
        for name, attr in list(vars(test).items()):
            if name.startswith("test") and callable(attr):
                setattr(test, name, doc_pin(attr))
        return test

    @functools.wraps(test)
    def wrapper(*args, **kwargs):
        if not doc_tests_enabled():
            raise unittest.SkipTest(f"doc/source-text pin; set {DOC_TESTS_ENV}=1 to run (CI does)")
        return test(*args, **kwargs)

    wrapper.doc_pin = True
    return wrapper
