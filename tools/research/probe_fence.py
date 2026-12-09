"""Fence for ILCE-6700 probe runs (RE pipeline review, Recommendation 4).

A probe run (``a6700_gate_run --probe-poke``) loads the ``probe_poke`` TCG plugin, which writes guest
memory or a register once at a gate. It is a hypothesis test: "is forcing X sufficient for Y, and what
blocks next?". It is never a fidelity result, never a hardware model, never a rung and never evidence of
firmware behaviour. The tools that turn runs into rungs, layout records, verdict comparisons or claims call
this module and refuse (or flag) anything stamped as a probe.

Marks of a probe run (any one is enough):

* a ``PROBE`` file in the run directory or in any parent, or a ``<dir>.PROBE`` file beside it;
* a ``<dir>.gate.json`` beside it with ``"probe": true``;
* a directory name that starts with ``probe-`` or contains ``-probe-``;
* a command line or summary that names the ``probe_poke`` plugin.

Evidence records that report a probe result must contain ``PROBE_STAMP``; such a record may back only a
claim of the form "forcing X is / is not sufficient for Y" (``SUFFICIENCY_RE``) and never a delivery row.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Iterable, Optional

PROBE_STAMP = "A6700-PROBE-RUN"
PROBE_MARKER = "PROBE"
PLUGIN_STEM = "probe_poke"
NAME_RE = re.compile(r"(?:^|[-/\\])probe-")
#: The only claim form a probe record may back.
SUFFICIENCY_RE = re.compile(r"\bforcing\b.*\bis (?:not )?sufficient\b", re.IGNORECASE | re.DOTALL)
#: Fixed sentence for records that report a probe result (the record template).
RECORD_SENTENCE = (f"{PROBE_STAMP}: [A] probe diagnostic. The run forced guest state with the probe_poke "
                   "plugin; it shows only whether the forcing is sufficient and what blocks next. It is not "
                   "a hardware model, not a fidelity result and not evidence of firmware behaviour.")


class ProbeFenceError(Exception):
    """A probe run or receipt was offered where only non-probe data is allowed."""


def is_probe_name(name: str) -> bool:
    return bool(NAME_RE.search(name or ""))


def argv_is_probe(argv: Iterable[str]) -> bool:
    """Whether a command line (or token list) loads the probe plugin."""
    return any(PLUGIN_STEM in str(tok) for tok in argv or ())


def summary_is_probe(summary: Optional[dict]) -> bool:
    if not isinstance(summary, dict):
        return False
    if summary.get("probe") is True:
        return True
    try:
        text = json.dumps(summary, sort_keys=True, default=str)
    except (TypeError, ValueError):
        return False
    return PLUGIN_STEM in text or PROBE_STAMP in text


def probe_reason(path) -> Optional[str]:
    """The first probe mark found for ``path`` (a run directory, a file inside one, or a receipt), else None."""
    p = Path(path)
    for cur in [p, *p.parents]:
        if cur.name and is_probe_name(cur.name):
            return f"{cur.name}: probe run name"
        try:
            if (cur / PROBE_MARKER).is_file():
                return f"{cur / PROBE_MARKER}: PROBE marker"
            if cur.name:
                side = cur.with_name(cur.name + ".PROBE")
                if side.is_file():
                    return f"{side}: PROBE marker"
                gate = cur.with_name(cur.name + ".gate.json")
                if gate.is_file():
                    try:
                        if json.loads(gate.read_text(encoding="utf-8")).get("probe") is True:
                            return f"{gate}: probe receipt"
                    except (ValueError, OSError):
                        pass
        except OSError:
            continue
    if p.is_file() and p.suffix == ".json":
        try:
            if summary_is_probe(json.loads(p.read_text(encoding="utf-8"))):
                return f"{p}: probe receipt"
        except (ValueError, OSError):
            pass
    return None


def is_probe_run(path) -> bool:
    return probe_reason(path) is not None


def refuse_probe(path, use: str) -> None:
    """Raise ProbeFenceError when ``path`` belongs to a probe run."""
    why = probe_reason(path)
    if why:
        raise ProbeFenceError(f"{use}: refused, {why}. Probe runs are hypothesis tests, never evidence, rungs "
                              "or layout records (Recommendation 4).")


def text_is_probe(text: str) -> bool:
    return PROBE_STAMP in (text or "")


#: Gap 8: stamp of an a6700_symreach symbolic lead. A record carrying it backs no claim at all.
LEAD_STAMP = "A6700-SYMREACH-LEAD"


def text_is_lead(text: str) -> bool:
    return LEAD_STAMP in (text or "")


def claim_allowed(claim_text: str) -> bool:
    """A probe record may back only 'forcing X is / is not sufficient for Y'."""
    return bool(SUFFICIENCY_RE.search(claim_text or ""))
