#!/usr/bin/env python3
"""Fail-closed checker for the claim-coverage ledger (stdlib only).

``docs/map/coverage.toml`` ties each Tier 1 backlog unlock outcome to the map
claims, map frontiers and evidence records that actually support it. This tool
validates that tie mechanically, so a prose status claim ("eight delivered")
cannot pass while the rows say otherwise.

Commands (run from the repository root)::

    python3 -m tools.research.claim_coverage --check
    python3 -m tools.research.claim_coverage --self-test

``--check`` (also the default with no arguments) prints one
``FAIL <id or ->: <reason>`` line per violation, then the ledger summary line,
and exits 0 when clean, 1 on any violation, 2 when an input cannot be read.
``--self-test`` mutates an in-memory copy of the real ledger once per rule and
exits 0 only when the clean ledger passes and every mutation trips its rule.

No network, no subprocess, no writes.
"""
from __future__ import annotations

import argparse
import re
import tomllib
from pathlib import Path

from tools.research.probe_fence import LEAD_STAMP, PROBE_STAMP

ROOT = Path(__file__).resolve().parents[2]
LEDGER_PATH = ROOT / "docs" / "map" / "coverage.toml"
SOURCES_DIR = ROOT / "docs" / "map" / "sources"
EVIDENCE_DIR = ROOT / "docs" / "evidence"

SCHEMA = "claim-coverage/1"
VERDICTS = ("delivered", "partial", "untouched", "blocked")
OUTCOME_KEYS = (
    "id",
    "map_area",
    "backlog_area",
    "backlog_phrase",
    "verdict",
    "evidence",
    "claims",
    "frontiers",
    "gap",
)
ID_RE = re.compile(r"^U-[0-9]{2}$")
# Legacy four-digit ids and seven-digit lane ids (tools/research/record_ids.py).
EVIDENCE_RE = re.compile(r"^E([1-9][0-9]{6}|[0-9]{4})(?::[A-Za-z0-9._-]+)?$")
SECTION_21_RE = re.compile(r"(?ms)^###\s+2\.1\b.*?(?=^###\s|\Z)")
EXPECTED_OUTCOME_IDS = tuple(f"U-{index:02d}" for index in range(1, 15))


def _display_path(path: Path) -> str:
    """Render a path relative to the repository when possible."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def _ws(text: str) -> str:
    """Collapse all whitespace, so a phrase may span a wrapped line."""
    return re.sub(r"\s+", " ", text).strip()


def _plain_markdown(text: str) -> str:
    """Drop emphasis and code spans so table labels compare by text."""
    return re.sub(r"[*`_]", "", text)


def _string_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _as_string_list(value) -> list[str]:
    """Return a safe list for downstream checks after R1 reports bad types."""
    return list(value) if _string_list(value) else []


def _ids(source: dict, table: str) -> set[str]:
    items = source.get(table)
    found: set[str] = set()
    if isinstance(items, list):
        for item in items:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                found.add(item["id"])
    return found


def load_areas(sources_dir: Path = SOURCES_DIR) -> dict[str, dict]:
    """Load every ``[meta] area`` source and the claim/frontier ids per area."""
    areas: dict[str, dict] = {}
    for path in sorted(sources_dir.glob("*.toml")):
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        meta = data.get("meta")
        if not isinstance(meta, dict):
            continue
        area = meta.get("area")
        if not isinstance(area, str) or not area:
            continue
        areas[area] = {
            "path": path,
            "claims": _ids(data, "claim"),
            "frontiers": _ids(data, "frontier"),
        }
    return areas


def evidence_resolves(evidence_id: str, evidence_dir: Path = EVIDENCE_DIR) -> bool:
    """Resolve ``E0815`` or ``E0815:slug`` to ``docs/evidence/0815-*.md``."""
    match = EVIDENCE_RE.match(evidence_id)
    if match is None:
        return False
    return any(evidence_dir.glob(f"{match.group(1)}-*.md"))


def evidence_is_probe(evidence_id: str, evidence_dir: Path = EVIDENCE_DIR) -> bool:
    """R10 (Rec 4): whether the record carries the probe stamp (a forced what-if run)."""
    match = EVIDENCE_RE.match(evidence_id)
    if match is None:
        return False
    for path in evidence_dir.glob(f"{match.group(1)}-*.md"):
        try:
            if PROBE_STAMP in path.read_text(encoding="utf-8", errors="replace"):
                return True
        except OSError:
            continue
    return False


def evidence_is_lead(evidence_id: str, evidence_dir: Path = EVIDENCE_DIR) -> bool:
    """Gap 8: whether the record carries the a6700_symreach lead stamp."""
    match = EVIDENCE_RE.match(evidence_id)
    if match is None:
        return False
    for path in evidence_dir.glob(f"{match.group(1)}-*.md"):
        try:
            if LEAD_STAMP in path.read_text(encoding="utf-8", errors="replace"):
                return True
        except OSError:
            continue
    return False


def validate(
    ledger: dict,
    backlog_text: str,
    areas: dict[str, dict],
    evidence_dir: Path = EVIDENCE_DIR,
) -> tuple[list[tuple[str, str]], list[dict], dict[str, int]]:
    """Return (violations, outcomes, computed counts) for one ledger."""
    violations: list[tuple[str, str]] = []

    def fail(outcome_id: str, reason: str) -> None:
        violations.append((outcome_id, reason))

    if not isinstance(ledger, dict):
        fail("-", "R1: the ledger is not a TOML table")
        return violations, [], {verdict: 0 for verdict in VERDICTS}

    if ledger.get("schema") != SCHEMA:
        fail("-", f"R1: schema must be {SCHEMA!r}, got {ledger.get('schema')!r}")

    backlog = ledger.get("backlog")
    if not isinstance(backlog, str) or not backlog:
        fail("-", "R1: backlog must be a non-empty path string")

    scope = ledger.get("scope")
    if not _string_list(scope) or not scope:
        fail("-", "R1: scope must be a non-empty array of channel labels")
        scope = scope if _string_list(scope) else []

    summary = ledger.get("summary")
    summary_ok = isinstance(summary, dict) and all(
        isinstance(summary.get(key), int) and not isinstance(summary.get(key), bool)
        for key in VERDICTS
    )
    if not summary_ok:
        fail("-", "R1: [summary] must hold integer delivered/partial/untouched/blocked")

    raw_outcomes = ledger.get("outcome")
    if not isinstance(raw_outcomes, list):
        fail("-", "R1: [[outcome]] must be an array of tables")
        raw_outcomes = []
    if not raw_outcomes:
        fail("-", "R1: at least one [[outcome]] is required")

    outcomes: list[dict] = []
    seen_ids: set[str] = set()
    for index, row in enumerate(raw_outcomes):
        if not isinstance(row, dict):
            fail("-", f"R1: outcome #{index + 1} is not a table")
            continue
        outcomes.append(row)

        row_id = row.get("id")
        label = row_id if isinstance(row_id, str) and row_id else "-"
        missing = [key for key in OUTCOME_KEYS if key not in row]
        if missing:
            fail(label, f"R1: outcome #{index + 1} is missing {', '.join(missing)}")

        if not isinstance(row_id, str) or ID_RE.match(row_id) is None:
            fail(label, f"R1: id {row_id!r} does not match ^U-[0-9]{{2}}$")
        elif row_id in seen_ids:
            fail(row_id, f"R1: duplicate outcome id {row_id}")
        else:
            seen_ids.add(row_id)

        for key in ("evidence", "claims", "frontiers"):
            if not _string_list(row.get(key)):
                fail(label, f"R1: {key} must be an array of strings")
        if not isinstance(row.get("gap"), str):
            fail(label, "R1: gap must be a string")

        area = row.get("map_area")
        if not isinstance(area, str) or area not in areas:
            fail(label, f"R1: map_area {area!r} is not a [meta] area in docs/map/sources")

    # R1 -- the ledger must cover exactly U-01..U-14, in backlog order.
    actual_ids = [
        row.get("id") if isinstance(row, dict) else None for row in raw_outcomes
    ]
    if actual_ids != list(EXPECTED_OUTCOME_IDS):
        fail(
            "-",
            "R1: outcome ids must be exactly U-01..U-14 in order, got "
            f"{actual_ids!r}",
        )

    # R2 -- scope labels live in the section 2.1 table; rows stay in scope.
    section = SECTION_21_RE.search(backlog_text)
    if section is None:
        fail("-", "R2: section 2.1 table not found in the backlog file")
    else:
        table_text = _plain_markdown(section.group(0))
        for label in scope:
            if label not in table_text:
                fail("-", f"R2: scope label {label} does not occur in the section 2.1 table")
    for row in outcomes:
        label = row.get("id") if isinstance(row.get("id"), str) else "-"
        area = row.get("backlog_area")
        if area not in scope:
            fail(label, f"R2: backlog_area {area!r} is not in scope")

    # R3 -- phrases are verbatim (whitespace-normalised); every area has a row.
    normal_backlog = _ws(backlog_text)
    covered_areas: set[str] = set()
    for row in outcomes:
        label = row.get("id") if isinstance(row.get("id"), str) else "-"
        phrase = row.get("backlog_phrase")
        if not isinstance(phrase, str) or _ws(phrase) not in normal_backlog:
            fail(label, f"R3: backlog_phrase {phrase!r} does not occur in the backlog file")
        area = row.get("backlog_area")
        if isinstance(area, str):
            covered_areas.add(area)
    for label in scope:
        if label not in covered_areas:
            fail("-", f"R3: scope area {label} has no outcome")

    # R4 -- closed verdict vocabulary.
    for row in outcomes:
        label = row.get("id") if isinstance(row.get("id"), str) else "-"
        verdict = row.get("verdict")
        if not isinstance(verdict, str) or verdict not in VERDICTS:
            fail(label, f"R4: verdict {verdict!r} is not one of {', '.join(VERDICTS)}")

    # R8 -- claims/frontiers resolve inside the row's own area (per-area ids).
    for row in outcomes:
        label = row.get("id") if isinstance(row.get("id"), str) else "-"
        area = row.get("map_area")
        info = areas.get(area) if isinstance(area, str) else None
        if info is None:
            continue
        for claim_id in _as_string_list(row.get("claims")):
            if claim_id not in info["claims"]:
                fail(label, f"R8: claim id {claim_id} does not resolve in area {area}")
        for frontier_id in _as_string_list(row.get("frontiers")):
            if frontier_id not in info["frontiers"]:
                fail(label, f"R8: frontier id {frontier_id} does not resolve in area {area}")

    # R5, R6, R7 -- each verdict's evidence/gap contract.
    for row in outcomes:
        label = row.get("id") if isinstance(row.get("id"), str) else "-"
        verdict = row.get("verdict")
        if not isinstance(verdict, str) or verdict not in VERDICTS:
            continue
        evidence = _as_string_list(row.get("evidence"))
        gap = row.get("gap") if isinstance(row.get("gap"), str) else ""
        resolved = [
            item
            for item in evidence
            if evidence_resolves(item, evidence_dir)
        ]
        rule = {"delivered": "R5", "partial": "R6", "untouched": "R7", "blocked": "R7"}[verdict]
        for item in evidence:
            if not evidence_resolves(item, evidence_dir):
                fail(label, f"{rule}: evidence id {item!r} does not resolve")
            elif evidence_is_lead(item, evidence_dir):
                fail(label, f"R10: evidence id {item!r} is a symbolic lead ({LEAD_STAMP}); leads are [I], never "
                            "evidence (Gap 8)")
            elif evidence_is_probe(item, evidence_dir):
                fail(label, f"R10: evidence id {item!r} reports a probe run ({PROBE_STAMP}); a forced "
                            "run is never delivery evidence (Rec 4)")

        if verdict == "delivered":
            if not resolved:
                fail(label, "R5: delivered requires at least one resolving evidence id")
            area = row.get("map_area")
            info = areas.get(area) if isinstance(area, str) else None
            has_ref = False
            if info is not None:
                has_ref = any(
                    claim_id in info["claims"]
                    for claim_id in _as_string_list(row.get("claims"))
                ) or any(
                    frontier_id in info["frontiers"]
                    for frontier_id in _as_string_list(row.get("frontiers"))
                )
            if not has_ref:
                fail(label, "R5: delivered requires a resolving claim or frontier id")
            if gap.strip():
                fail(label, "R5: delivered requires an empty gap")
        elif verdict == "partial":
            if not resolved:
                fail(label, "R6: partial requires at least one resolving evidence id")
            if not gap.strip():
                fail(label, "R6: partial requires a non-empty gap")
        else:
            if not gap.strip():
                fail(label, f"{rule}: {verdict} requires a non-empty gap")

    # R9 -- the summary is computed, never asserted.
    counts = {verdict: 0 for verdict in VERDICTS}
    for row in outcomes:
        verdict = row.get("verdict")
        if isinstance(verdict, str) and verdict in counts:
            counts[verdict] += 1
    if summary_ok:
        for verdict in VERDICTS:
            if summary.get(verdict) != counts[verdict]:
                fail(
                    "-",
                    f"R9: summary.{verdict}={summary.get(verdict)} but rows compute {counts[verdict]}",
                )

    return violations, outcomes, counts


def _read_inputs() -> tuple[dict, str, dict[str, dict]]:
    """Read the ledger, backlog and map sources; raise on unreadable input."""
    ledger = tomllib.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    backlog = ledger.get("backlog") if isinstance(ledger, dict) else None
    backlog_text = ""
    if isinstance(backlog, str) and backlog:
        backlog_text = (ROOT / backlog).read_text(encoding="utf-8")
    return ledger, backlog_text, load_areas()


def _print_violations(violations: list[tuple[str, str]]) -> None:
    for outcome_id, reason in violations:
        safe_reason = reason.replace("\r", "\\r").replace("\n", "\\n")
        print(f"FAIL {outcome_id}: {safe_reason}")


def run_check(ledger: dict, backlog_text: str, areas: dict[str, dict]) -> int:
    violations, outcomes, counts = validate(ledger, backlog_text, areas)
    _print_violations(violations)
    print(
        "OK {} outcomes (delivered={} partial={} untouched={} blocked={})".format(
            len(outcomes),
            counts["delivered"],
            counts["partial"],
            counts["untouched"],
            counts["blocked"],
        )
    )
    return 1 if violations else 0


def _first_verdict(ledger: dict, verdict: str) -> dict | None:
    for row in ledger.get("outcome") or []:
        if isinstance(row, dict) and row.get("verdict") == verdict:
            return row
    return None


def _first_with_claims(ledger: dict) -> dict | None:
    for row in ledger.get("outcome") or []:
        if isinstance(row, dict) and row.get("claims"):
            return row
    return None


def _mutate_r1(ledger: dict) -> None:
    ledger["schema"] = "claim-coverage/0"


def _mutate_r1_drop(ledger: dict) -> None:
    rows = ledger.get("outcome") or []
    before = len(rows)
    rows[:] = [row for row in rows if row.get("id") != "U-14"]
    if len(rows) != before - 1:
        raise LookupError("no U-14 row to delete")
    ledger["summary"]["untouched"] -= 1


def _mutate_r1_reorder(ledger: dict) -> None:
    rows = ledger.get("outcome") or []
    if len(rows) < 2:
        raise LookupError("no rows to reorder")
    rows[-2], rows[-1] = rows[-1], rows[-2]


def _mutate_r1_claim_type(ledger: dict) -> None:
    row = (ledger.get("outcome") or [])[0]
    row["claims"] = 1


def _mutate_r2(ledger: dict) -> None:
    ledger["scope"].append("#not-a-backlog-channel")


def _mutate_r3(ledger: dict) -> None:
    row = (ledger.get("outcome") or [])[0]
    row["backlog_phrase"] = "this phrase is absent from the backlog file"


def _mutate_r4(ledger: dict) -> None:
    row = (ledger.get("outcome") or [])[0]
    row["verdict"] = "shipped"


def _mutate_r4_type(ledger: dict) -> None:
    row = (ledger.get("outcome") or [])[0]
    row["verdict"] = []


def _mutate_r5(ledger: dict) -> None:
    row = _first_verdict(ledger, "partial")
    if row is None:
        raise LookupError("no partial row to promote")
    row["verdict"] = "delivered"
    row["gap"] = ""
    row["claims"] = []
    row["frontiers"] = []


def _mutate_r6(ledger: dict) -> None:
    row = _first_verdict(ledger, "partial")
    if row is None:
        raise LookupError("no partial row to strip")
    row["evidence"] = []


def _mutate_r7(ledger: dict) -> None:
    row = _first_verdict(ledger, "untouched") or _first_verdict(ledger, "blocked")
    if row is None:      # the ledger has no untouched row left: demote a partial row
        row = _first_verdict(ledger, "partial")
        if row is None:
            raise LookupError("no row to demote to untouched")
        row["verdict"] = "untouched"
    row["gap"] = ""


def _mutate_r8(ledger: dict) -> None:
    row = _first_with_claims(ledger)
    if row is None:
        raise LookupError("no row carries a claim id")
    # A real id that exists in a different area: proves per-area resolution.
    foreign = "MPR01" if row.get("map_area") != "libmpr" else "VCD01"
    row["claims"] = [foreign]


def _mutate_r9(ledger: dict) -> None:
    ledger["summary"]["delivered"] = 8


#: Evidence id of the constructed stamped record the R10 mutations cite (written to a temporary
#: evidence directory, never to docs/evidence).
STAMPED_ID = "E9999"


def _mutate_r10(ledger: dict) -> None:
    row = _first_verdict(ledger, "partial")
    if row is None:
        raise LookupError("no partial row to cite a stamped record")
    row["evidence"] = [STAMPED_ID]


#: R10 mutations: (rule, description, mutation, stamp written into the constructed record).
STAMP_MUTATIONS = (
    ("R10", "evidence record carries the probe stamp", _mutate_r10, PROBE_STAMP),
    ("R10", "evidence record carries the symreach lead stamp", _mutate_r10, LEAD_STAMP),
)


MUTATIONS = (
    ("R1", "schema version changed", _mutate_r1),
    ("R1", "U-14 deleted and summary updated", _mutate_r1_drop),
    ("R1", "last two outcome ids reordered", _mutate_r1_reorder),
    ("R1", "claims field is a scalar", _mutate_r1_claim_type),
    ("R2", "scope label absent from the section 2.1 table", _mutate_r2),
    ("R3", "backlog phrase no longer verbatim", _mutate_r3),
    ("R4", "verdict outside the closed vocabulary", _mutate_r4),
    ("R4", "verdict field is an array", _mutate_r4_type),
    ("R5", "delivered row with no claim or frontier", _mutate_r5),
    ("R6", "partial row with no evidence", _mutate_r6),
    ("R7", "untouched row with no gap", _mutate_r7),
    ("R8", "claim id from another map area", _mutate_r8),
    ("R9", "summary claims eight delivered", _mutate_r9),
)


def run_self_test(ledger_text: str, areas: dict[str, dict]) -> int:
    """Prove each rule trips on a mutated copy and the clean copy passes."""
    clean = tomllib.loads(ledger_text)
    backlog = clean.get("backlog")
    backlog_text = (ROOT / backlog).read_text(encoding="utf-8") if backlog else ""

    clean_violations, _, _ = validate(clean, backlog_text, areas)
    clean_ok = not clean_violations
    print(f"{'PASS' if clean_ok else 'FAIL'} clean ledger validates")

    passed = 0
    for rule, description, mutate in MUTATIONS:
        candidate = tomllib.loads(ledger_text)
        try:
            mutate(candidate)
            violations, _, _ = validate(candidate, backlog_text, areas)
            tripped = any(reason.startswith(f"{rule}:") for _, reason in violations)
        except Exception:  # noqa: BLE001 - a broken mutation is a failed mutation
            tripped = False
        if tripped:
            passed += 1
        print(f"{'PASS' if tripped else 'FAIL'} {rule} {description}")

    import tempfile
    for rule, description, mutate, stamp in STAMP_MUTATIONS:
        candidate = tomllib.loads(ledger_text)
        try:
            mutate(candidate)
            with tempfile.TemporaryDirectory() as tmp:
                number = STAMPED_ID[1:]
                (Path(tmp) / f"{number}-self-test.md").write_text(
                    f"# E{number} self-test record\n\n{stamp}\n", encoding="utf-8")
                violations, _, _ = validate(candidate, backlog_text, areas, evidence_dir=Path(tmp))
            tripped = any(reason.startswith(f"{rule}:") and repr(STAMPED_ID) in reason
                          for _, reason in violations)
        except Exception:  # noqa: BLE001 - a broken mutation is a failed mutation
            tripped = False
        if tripped:
            passed += 1
        print(f"{'PASS' if tripped else 'FAIL'} {rule} {description}")

    total = len(MUTATIONS) + len(STAMP_MUTATIONS)
    all_ok = clean_ok and passed == total
    print(f"{'OK' if all_ok else 'FAIL'} {passed}/{total} mutations trip; clean ledger {'passes' if clean_ok else 'fails'}")
    return 0 if all_ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m tools.research.claim_coverage",
        description="Fail-closed checker for docs/map/coverage.toml.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="validate the ledger (default)")
    mode.add_argument(
        "--self-test", action="store_true", help="run the per-rule mutation harness"
    )
    args = parser.parse_args(argv)

    try:
        ledger_text = LEDGER_PATH.read_text(encoding="utf-8")
        ledger = tomllib.loads(ledger_text)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"FAIL -: cannot read {_display_path(LEDGER_PATH)}: {exc}")
        return 2

    try:
        _, backlog_text, areas = _read_inputs()
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"FAIL -: cannot read ledger input: {exc}")
        return 2

    if args.self_test:
        return run_self_test(ledger_text, areas)
    return run_check(ledger, backlog_text, areas)


if __name__ == "__main__":
    raise SystemExit(main())
