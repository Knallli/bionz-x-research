#!/usr/bin/env python3
"""Fail-closed checker for the per-frontier hypothesis tables (stdlib only).

Each ``docs/a6700-cp/frontier/<F-id>.toml`` holds one ``[frontier]`` table and one
``[[hypothesis]]`` row per candidate explanation of that frontier (review
recommendation 5, ``notes/perf/re_pipeline_review.md``). This tool checks the
rows mechanically:

- ids are unique and start with the frontier id (``F29-H3``);
- status is one of ``open``, ``supported``, ``refuted``, ``superseded``, ``not-reached``
  (the code was never reached in any run: needs a ``reason`` and ``evidence_against`` with the
  zero-hit runs) or ``implausible`` (an inference [I] against the row, e.g. a time-scale
  argument: needs a ``reason`` and ``evidence_against``) (F-132);
- an optional frontier ``status`` is ``open`` or ``resolved``; a resolved frontier names its
  ``resolved_by`` references (they must resolve) and a ``resolution`` sentence;
- every evidence reference resolves: ``E1234`` to ``docs/evidence/1234-*.md``,
  ``C1234`` to a ``[[claim]]`` id in ``docs/map/sources/*.toml``, and
  ``note:E1234`` (a git-ignored research note) to
  ``artifacts/a6700-boot/analysis/notes/e1234/`` when that folder tree exists
  (on a checkout without the notes only the format is checked);
- an open row has a discriminator with a known kind and a text;
- a supported row has evidence for it, a refuted row evidence against it, and a
  superseded row a ``superseded_by`` id that exists in the same table;
- a ``camera`` discriminator states ``needs_go_ahead = true`` (AGENTS section 2).

Usage (repository root)::

    python -m tools.research.frontier_check [--dir DIR]

Prints one ``FAIL <file> <row>: <reason>`` line per violation and a summary,
exits 0 when clean, 1 on any violation, 2 when a table cannot be parsed.
No network, no subprocess, no writes.
"""
from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FRONTIER_DIR = ROOT / "docs" / "a6700-cp" / "frontier"
EVIDENCE_DIR = ROOT / "docs" / "evidence"
SOURCES_DIR = ROOT / "docs" / "map" / "sources"
NOTES_DIR = ROOT / "artifacts" / "a6700-boot" / "analysis" / "notes"

STATUSES = ("open", "supported", "refuted", "superseded", "not-reached", "implausible")
# Optional [frontier] status: "resolved" means the blocker named in the statement is met
# (resolved_by lists the evidence or claims that show it; resolution says for which blocker).
FRONTIER_STATUSES = ("open", "resolved")
DISCRIMINATOR_KINDS = ("static", "symbolic", "trace-query", "probe-run", "camera")
# Legacy four-digit ids and seven-digit lane ids (tools/research/record_ids.py).
REF_RE = re.compile(r"^(note:)?([EC])([1-9]\d{6}|\d{4})$")


@dataclass
class Resolver:
    """Resolve evidence references against the repository (or a fixture tree)."""

    evidence_dir: Path = EVIDENCE_DIR
    sources_dir: Path = SOURCES_DIR
    notes_dir: Path = NOTES_DIR
    _claims: set[str] | None = field(default=None, repr=False)

    def claims(self) -> set[str]:
        if self._claims is None:
            ids: set[str] = set()
            for path in sorted(self.sources_dir.glob("*.toml")):
                data = tomllib.loads(path.read_text(encoding="utf-8"))
                ids.update(str(c.get("id")) for c in data.get("claim", []) if isinstance(c, dict))
            self._claims = ids
        return self._claims

    def problem(self, ref: object) -> str | None:
        """Return why ``ref`` does not resolve, or None."""
        if not isinstance(ref, str):
            return f"evidence reference {ref!r} is not a string"
        match = REF_RE.match(ref)
        if match is None:
            return f"evidence reference {ref!r} is not E1234, C1234 or note:E1234"
        note, kind, number = match.groups()
        if note:
            if kind != "E":
                return f"{ref!r}: note: references take an E-id"
            if self.notes_dir.is_dir() and not (self.notes_dir / f"e{number}").is_dir():
                return f"{ref!r}: no notes folder e{number}"
            return None
        if kind == "E":
            if not any(self.evidence_dir.glob(f"{number}-*.md")):
                return f"{ref!r}: no evidence record docs/evidence/{number}-*.md (use note:{ref} for an unpublished note)"
            return None
        if ref not in self.claims():
            return f"{ref!r}: no map claim with that id"
        return None


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def validate(table: dict, name: str, resolver: Resolver) -> list[str]:
    """Return ``FAIL`` lines for one parsed frontier table."""
    problems: list[str] = []

    def fail(row: str, reason: str) -> None:
        problems.append(f"FAIL {name} {row}: {reason}")

    frontier = table.get("frontier")
    if not isinstance(frontier, dict) or not isinstance(frontier.get("id"), str):
        fail("-", "missing [frontier] table with an id")
        return problems
    fid = frontier["id"]
    if not frontier.get("statement"):
        fail(fid, "frontier has no statement")
    for ref in _as_list(frontier.get("facts")):
        why = resolver.problem(ref)
        if why:
            fail(fid, why)
    status = frontier.get("status")
    if status is not None:
        if status not in FRONTIER_STATUSES:
            fail(fid, f"frontier status {status!r} not in {FRONTIER_STATUSES}")
        elif status == "resolved":
            by = _as_list(frontier.get("resolved_by"))
            if not by:
                fail(fid, "resolved frontier needs resolved_by (evidence or claim ids)")
            for ref in by:
                why = resolver.problem(ref)
                if why:
                    fail(fid, why)
            if not frontier.get("resolution"):
                fail(fid, "resolved frontier needs a resolution sentence naming the blocker it meets")
    rows = table.get("hypothesis")
    if not isinstance(rows, list) or not rows:
        fail(fid, "no [[hypothesis]] rows")
        return problems

    ids = [r.get("id") for r in rows if isinstance(r, dict)]
    seen: set[str] = set()
    for row in rows:
        rid = row.get("id") if isinstance(row, dict) else None
        if not isinstance(rid, str) or not re.fullmatch(rf"{re.escape(fid)}-H\d+", rid):
            fail(str(rid), f"id must look like {fid}-H<n>")
            continue
        if rid in seen:
            fail(rid, "duplicate id")
        seen.add(rid)
        if not row.get("statement"):
            fail(rid, "no statement")
        status = row.get("status")
        if status not in STATUSES:
            fail(rid, f"status {status!r} not in {STATUSES} (a decided, answered row is 'supported'; "
                      "'resolved' is a frontier status, not a row status)")
        refs_for = _as_list(row.get("evidence_for"))
        refs_against = _as_list(row.get("evidence_against"))
        for ref in refs_for + refs_against:
            why = resolver.problem(ref)
            if why:
                fail(rid, why)
        if status == "supported" and not refs_for:
            fail(rid, "supported row needs evidence_for")
        if status == "refuted" and not refs_against:
            fail(rid, "refuted row needs evidence_against, and every cited E-id needs docs/evidence/<id>-*.md: "
                      "write the evidence record first, then cite it")
        if status in ("not-reached", "implausible"):
            if not refs_against:
                fail(rid, f"{status} row needs evidence_against")
            if not row.get("reason"):
                fail(rid, f"{status} row needs a reason sentence")
        if status == "superseded":
            target = row.get("superseded_by")
            if target not in ids or target == rid:
                fail(rid, f"superseded_by {target!r} is not another row of this table")
        disc = row.get("discriminator")
        if status == "open" and not isinstance(disc, dict):
            fail(rid, "open row needs a [hypothesis.discriminator] table")
        if isinstance(disc, dict):
            if disc.get("kind") not in DISCRIMINATOR_KINDS:
                fail(rid, f"discriminator kind {disc.get('kind')!r} not in {DISCRIMINATOR_KINDS}")
            if not disc.get("text"):
                fail(rid, "discriminator has no text")
            if disc.get("kind") == "camera" and disc.get("needs_go_ahead") is not True:
                fail(rid, "camera discriminator must set needs_go_ahead = true")
            if disc.get("kind") == "symbolic" and "a6700_symreach" not in str(disc.get("tool", "")):
                fail(rid, "symbolic discriminator must name tool a6700_symreach (its output is an [I] lead, "
                          "so the row also needs a trace-query, probe-run or camera confirmation)")
    return problems


def check_dir(directory: Path, resolver: Resolver | None = None) -> tuple[list[str], int]:
    """Validate every table in ``directory``; return (problems, row count)."""
    resolver = resolver or Resolver()
    problems: list[str] = []
    count = 0
    for path in sorted(directory.glob("*.toml")):
        table = tomllib.loads(path.read_text(encoding="utf-8"))
        count += len(_as_list(table.get("hypothesis")))
        problems += validate(table, path.name, resolver)
    return problems, count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--dir", type=Path, default=FRONTIER_DIR)
    args = parser.parse_args(argv)
    try:
        problems, count = check_dir(args.dir)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    for line in problems:
        print(line)
    print(f"frontier_check: {count} hypotheses, {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
