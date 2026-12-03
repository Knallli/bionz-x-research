"""Deterministic, fail-closed pre-check for ``.opencode/plan-state.json``.

The orchestration auditor keeps only judgement calls; this module performs the
mechanical half. It validates plan structure, checkpoint identities, dependency
graph, DONE provenance, and (opt-in) blocking-claim and git-HEAD consistency.
No network, camera, or host state is touched, and importing the module has no
side effects.

Exit codes: 0 when every enabled check passes, 1 on any violation, and 2 when
the plan file cannot be read or parsed as JSON.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from project_paths import PROJECT_ROOT

DEFAULT_PLAN_PATH = PROJECT_ROOT / ".opencode" / "plan-state.json"

ID_RE = re.compile(r"^CP-[0-9]+$")
PASS_VERDICT_RE = re.compile(r"^\s*verdict:\s*pass\s*$", re.MULTILINE)
VALID_STATUSES = ("PENDING", "DONE", "BLOCKED")
REQUIRED_TOP_KEYS = ("schema", "task", "branch", "checkpoints")
REQUIRED_CHECKPOINT_KEYS = (
    "id",
    "title",
    "owner",
    "status",
    "depends_on",
    "verification",
    "gate",
    "verdict",
    "child_session",
    "provenance",
    "evidence",
)
BLOCKER_FIELDS = ("missing", "probe", "why_offline_fails")


@dataclass(frozen=True)
class Violation:
    """One failed check, tied to a checkpoint id or the whole plan."""

    checkpoint: Optional[str]
    reason: str

    def render(self) -> str:
        """Render exactly one line, escaping any line break in either field."""
        line = f"FAIL {self.checkpoint or '-'}: {self.reason}"
        return line.replace("\r", "\\r").replace("\n", "\\n")


def _label(checkpoint: Mapping[str, Any]) -> Optional[str]:
    """Return the checkpoint id for messages only when it is a usable string."""
    value = checkpoint.get("id")
    return value if isinstance(value, str) and value else None


def _is_passing_verdict(verdict: Any) -> bool:
    """Accept a ``verdict: pass`` line or the exact token ``PASS``."""
    if not isinstance(verdict, str):
        return False
    return bool(PASS_VERDICT_RE.search(verdict)) or verdict.strip() == "PASS"


def _is_non_empty(value: Any) -> bool:
    """Reject ``None``, booleans, zero numbers, blank strings, and empty containers."""
    if value is None or isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, (str, bytes)):
        return len(value.strip()) > 0
    if isinstance(value, (list, tuple, dict, set, frozenset)):
        return len(value) > 0
    return True


def _find_cycle(graph: Mapping[str, Sequence[str]]) -> Optional[List[str]]:
    """Return one dependency cycle as a node path, or ``None`` when acyclic."""
    state: Dict[str, int] = {}
    stack: List[str] = []

    def visit(node: str) -> Optional[List[str]]:
        state[node] = 1
        stack.append(node)
        for dependency in graph.get(node, ()):
            dependency_state = state.get(dependency)
            if dependency_state == 1:
                start = stack.index(dependency)
                return stack[start:] + [dependency]
            if dependency_state is None:
                found = visit(dependency)
                if found is not None:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for node in graph:
        if node not in state:
            found = visit(node)
            if found is not None:
                return found
    return None


def _check_git_head(
    document: Mapping[str, Any],
    repo: Path,
    git_head: Optional[Any],
    fail: Any,
) -> None:
    """Compare ``branch_head`` with the repository HEAD, failing closed."""
    branch_head = document.get("branch_head")
    if not isinstance(branch_head, str) or not branch_head.strip():
        fail(None, "branch_head is required with --repo")
        return
    head_fn = _git_head if git_head is None else git_head
    try:
        actual = head_fn(Path(repo))
    except Exception as error:  # fail closed on any git failure
        fail(None, f"git rev-parse HEAD failed: {error}")
        return
    if branch_head.strip() != str(actual).strip():
        fail(None, f"branch_head {branch_head!r} does not match HEAD {actual!r}")


def _check_non_pass_advancement(
    entries: Sequence[Mapping[str, Any]],
    document: Mapping[str, Any],
    fail: Any,
) -> None:
    """Fail if HEAD/branch_head advanced past a checkpoint with a non-pass verdict."""
    branch_head = document.get("branch_head")
    head_str = branch_head.strip() if isinstance(branch_head, str) else ""
    for checkpoint in entries:
        verdict = checkpoint.get("verdict")
        if not _is_non_empty(verdict) or _is_passing_verdict(verdict):
            continue
        label = _label(checkpoint)
        commit = checkpoint.get("commit")
        if isinstance(commit, str) and commit.strip() and head_str and commit.strip() != head_str:
            fail(label, f"branch_head {head_str!r} advanced past non-pass verdict at {commit.strip()!r}")


def _matches_declared_path(path: str, declared: Sequence[str]) -> bool:
    """Return True when ``path`` is covered by ``declared`` (exact or dir prefix) or ``.opencode/``."""
    if path.startswith(".opencode/"):
        return True
    for entry in declared:
        if entry.endswith("/") and path.startswith(entry):
            return True
        if path == entry:
            return True
    return False


def _check_declared_files(
    entries: Sequence[Mapping[str, Any]],
    document: Mapping[str, Any],
    repo: Path,
    git_changed_files: Optional[Any],
    fail: Any,
) -> None:
    """Fail when git diff from ``diff_base..HEAD`` touches files outside declared ``files``."""
    diff_base = document.get("diff_base")
    if not isinstance(diff_base, str) or not diff_base.strip():
        return
    declared: List[str] = []
    for checkpoint in entries:
        files = checkpoint.get("files")
        if isinstance(files, list):
            declared.extend(item for item in files if isinstance(item, str) and item.strip())
    changed_fn = _git_changed_files if git_changed_files is None else git_changed_files
    try:
        changed = changed_fn(Path(repo), diff_base.strip())
    except Exception as error:
        fail(None, f"git diff --name-only failed: {error}")
        return
    for path in changed:
        if not _matches_declared_path(path, declared):
            fail(None, f"changed file outside declared checkpoint files: {path}")


def validate_plan(
    plan: Any,
    *,
    strict_blockers: bool = False,
    repo: Optional[Path] = None,
    git_head: Optional[Any] = None,
    git_changed_files: Optional[Any] = None,
) -> List[Violation]:
    """Validate ``plan`` and return every violation in deterministic order."""
    violations: List[Violation] = []

    def fail(checkpoint: Optional[str], reason: str) -> None:
        violations.append(Violation(checkpoint, reason))

    if isinstance(plan, dict):
        document: Mapping[str, Any] = plan
        for key in REQUIRED_TOP_KEYS:
            if key not in document:
                fail(None, f"missing top-level key {key!r}")
    else:
        document = {}
        fail(None, "top level is not a JSON object")

    checkpoints = document.get("checkpoints")
    entries: List[Mapping[str, Any]] = []
    if not isinstance(checkpoints, list) or not checkpoints:
        fail(None, "checkpoints must be a non-empty list")
    else:
        for index, checkpoint in enumerate(checkpoints):
            if not isinstance(checkpoint, dict):
                fail(None, f"checkpoint #{index} is not a JSON object")
                continue
            entries.append(checkpoint)

    declared_ids: List[str] = []
    for checkpoint in entries:
        checkpoint_id = checkpoint.get("id")
        if not isinstance(checkpoint_id, str):
            fail(None, "checkpoint has no string id")
            continue
        if not ID_RE.fullmatch(checkpoint_id):
            fail(checkpoint_id, "id does not match ^CP-[0-9]+$")
            continue
        declared_ids.append(checkpoint_id)

    known_ids = set(declared_ids)
    seen_ids: Dict[str, int] = {}
    for checkpoint_id in declared_ids:
        seen_ids[checkpoint_id] = seen_ids.get(checkpoint_id, 0) + 1
    for checkpoint_id, count in seen_ids.items():
        if count > 1:
            fail(checkpoint_id, f"duplicate id ({count} occurrences)")

    status_by_id: Dict[str, str] = {}
    graph: Dict[str, Sequence[str]] = {}
    for checkpoint in entries:
        label = _label(checkpoint)

        for key in REQUIRED_CHECKPOINT_KEYS:
            if key not in checkpoint:
                fail(label, f"missing checkpoint key {key!r}")

        status = checkpoint.get("status")
        if status not in VALID_STATUSES:
            fail(label, f"invalid status {status!r}")
        elif label is not None:
            status_by_id[label] = status

        depends_on = checkpoint.get("depends_on")
        if not isinstance(depends_on, list) or not all(
                isinstance(dependency, str) for dependency in depends_on):
            fail(label, "depends_on must be a list of strings")
            depends_on = []
        if label is not None:
            graph[label] = depends_on

        for dependency in depends_on:
            if dependency not in known_ids:
                fail(label, f"depends_on references unknown checkpoint {dependency!r}")

    for checkpoint in entries:
        if checkpoint.get("status") != "DONE":
            continue
        label = _label(checkpoint)
        depends_on = checkpoint.get("depends_on")
        if not isinstance(depends_on, list):
            depends_on = []
        for dependency in depends_on:
            if not isinstance(dependency, str):
                continue
            if dependency in status_by_id and status_by_id[dependency] != "DONE":
                fail(label, f"DONE depends on non-DONE checkpoint {dependency}")
        if not _is_passing_verdict(checkpoint.get("verdict")):
            fail(label, "DONE requires a passing verdict (verdict: pass or PASS)")
        if not _is_non_empty(checkpoint.get("child_session")):
            fail(label, "DONE requires a child_session")
        if not _is_non_empty(checkpoint.get("provenance")):
            fail(label, "DONE requires a provenance line")
        if not _is_non_empty(checkpoint.get("evidence")):
            fail(label, "DONE requires evidence")

    cycle = _find_cycle(graph)
    if cycle is not None:
        fail(cycle[0], "dependency cycle: " + " -> ".join(cycle))

    if strict_blockers:
        for checkpoint in entries:
            if checkpoint.get("status") != "BLOCKED":
                continue
            label = _label(checkpoint)
            blocker = checkpoint.get("blocker")
            if not isinstance(blocker, dict):
                fail(label, "BLOCKED requires a blocker object")
                continue
            missing_fields = [
                field for field in BLOCKER_FIELDS
                if not _is_non_empty(blocker.get(field))
            ]
            if missing_fields:
                fail(label, "blocker missing: " + ", ".join(missing_fields))

    _check_non_pass_advancement(entries, document, fail)

    if repo is not None:
        _check_git_head(document, repo, git_head, fail)
        _check_declared_files(entries, document, repo, git_changed_files, fail)

    return violations


def _git_head(repo: Path) -> str:
    """Return the resolved HEAD commit for ``repo`` using git."""
    result = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _git_changed_files(repo: Path, diff_base: str) -> List[str]:
    """Return files changed in ``diff_base..HEAD`` for ``repo``."""
    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", f"{diff_base}..HEAD"],
        check=True,
        capture_output=True,
        text=True,
    )
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _load_plan(path: Path) -> Any:
    """Read and parse ``path``; ``OSError``/``ValueError`` reach the caller."""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Deterministic, fail-closed pre-check for .opencode/plan-state.json",
    )
    parser.add_argument("--path", type=Path, default=DEFAULT_PLAN_PATH,
                        help="Plan file to validate (default: .opencode/plan-state.json)")
    parser.add_argument("--strict-blockers", action="store_true",
                        help="Require a blocker object on every BLOCKED checkpoint")
    parser.add_argument("--repo", type=Path, default=None,
                        help="Repository whose git HEAD must match branch_head")
    args = parser.parse_args(argv)

    try:
        plan = _load_plan(args.path)
    except (OSError, ValueError) as error:
        print(f"FAIL -: cannot read or parse {args.path}: {error}", file=sys.stderr)
        return 2

    violations = validate_plan(
        plan,
        strict_blockers=args.strict_blockers,
        repo=args.repo,
    )
    if violations:
        for violation in violations:
            print(violation.render())
        return 1

    checkpoints = plan.get("checkpoints") if isinstance(plan, dict) else []
    count = len(checkpoints) if isinstance(checkpoints, list) else 0
    print(f"OK {count} checkpoints")
    return 0


if __name__ == "__main__":
    sys.exit(main())
