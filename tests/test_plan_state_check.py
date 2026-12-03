"""Unit tests for the fail-closed orchestration plan pre-check."""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.research import plan_state_check


def checkpoint(cp_id: str, status: str = "PENDING", depends_on=None, **overrides):
    """Build one checkpoint with all required keys present and unfilled."""
    base = {
        "id": cp_id,
        "title": f"title {cp_id}",
        "owner": "implementer",
        "status": status,
        "depends_on": list(depends_on or []),
        "verification": ["python -m unittest"],
        "gate": "verdict: pass",
        "verdict": None,
        "child_session": None,
        "provenance": None,
        "evidence": None,
    }
    base.update(overrides)
    return base


def done_checkpoint(cp_id: str, depends_on=None, **overrides):
    """Build a DONE checkpoint carrying every provenance field."""
    base = checkpoint(
        cp_id,
        status="DONE",
        depends_on=depends_on,
        verdict="verdict: pass",
        child_session=f"ses_{cp_id.lower()}_child",
        provenance="provenance: agent=implementer model=test/model",
        evidence="receipt recorded",
    )
    base.update(overrides)
    return base


def plan(checkpoints=None):
    """Build a structurally complete plan document."""
    return {
        "schema": "orchestration-plan/v2",
        "task": "test task",
        "branch": "test/branch",
        "checkpoints": checkpoints if checkpoints is not None else [done_checkpoint("CP-0")],
    }


class PlanStateCheckTest(unittest.TestCase):
    def run_argv(self, *args):
        """Run ``main`` with ``args`` and return (code, stdout, stderr)."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = plan_state_check.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def run_main(self, payload, *args):
        """Write ``payload`` to a temp plan and return (code, stdout, stderr)."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan-state.json"
            if isinstance(payload, str):
                path.write_text(payload, encoding="utf-8")
            else:
                path.write_text(json.dumps(payload), encoding="utf-8")
            return self.run_argv("--path", str(path), *args)

    def test_clean_plan_passes(self) -> None:
        code, out, err = self.run_main(plan([
            done_checkpoint("CP-0"),
            checkpoint("CP-1", depends_on=["CP-0"]),
        ]))
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "OK 2 checkpoints")

    def test_duplicate_id_fails(self) -> None:
        code, out, _ = self.run_main(plan([
            checkpoint("CP-0"),
            checkpoint("CP-0"),
        ]))
        self.assertEqual(code, 1)
        self.assertIn("duplicate id", out)

    def test_id_pattern_fails(self) -> None:
        code, out, _ = self.run_main(plan([checkpoint("CP-x")]))
        self.assertEqual(code, 1)
        self.assertIn("id does not match", out)

    def test_newline_in_id_stays_on_one_line(self) -> None:
        code, out, _ = self.run_main(plan([checkpoint("CP-0\n")]))
        self.assertEqual(code, 1)
        self.assertEqual(len(out.splitlines()), 1)
        self.assertIn("id does not match", out)

    def test_unknown_dependency_fails(self) -> None:
        code, out, _ = self.run_main(plan([checkpoint("CP-0", depends_on=["CP-9"])]))
        self.assertEqual(code, 1)
        self.assertIn("unknown checkpoint", out)

    def test_dependency_cycle_fails(self) -> None:
        code, out, _ = self.run_main(plan([
            checkpoint("CP-0", depends_on=["CP-1"]),
            checkpoint("CP-1", depends_on=["CP-0"]),
        ]))
        self.assertEqual(code, 1)
        self.assertIn("dependency cycle", out)

    def test_self_cycle_fails(self) -> None:
        code, out, _ = self.run_main(plan([checkpoint("CP-0", depends_on=["CP-0"])]))
        self.assertEqual(code, 1)
        self.assertIn("dependency cycle: CP-0 -> CP-0", out)

    def test_bad_status_fails(self) -> None:
        code, out, _ = self.run_main(plan([checkpoint("CP-0", status="DONEISH")]))
        self.assertEqual(code, 1)
        self.assertIn("invalid status", out)

    def test_missing_required_key_fails(self) -> None:
        broken = checkpoint("CP-0")
        del broken["evidence"]
        code, out, _ = self.run_main(plan([broken]))
        self.assertEqual(code, 1)
        self.assertIn("missing checkpoint key 'evidence'", out)

    def test_missing_top_level_keys_fail(self) -> None:
        for key in ("schema", "task", "branch"):
            with self.subTest(key=key):
                payload = plan()
                del payload[key]
                code, out, _ = self.run_main(payload)
                self.assertEqual(code, 1)
                self.assertIn(f"missing top-level key '{key}'", out)

    def test_checkpoints_not_a_list_fails(self) -> None:
        payload = plan()
        payload["checkpoints"] = {"id": "CP-0"}
        code, out, _ = self.run_main(payload)
        self.assertEqual(code, 1)
        self.assertIn("checkpoints must be a non-empty list", out)

    def test_checkpoints_empty_fails(self) -> None:
        code, out, _ = self.run_main(plan([]))
        self.assertEqual(code, 1)
        self.assertIn("checkpoints must be a non-empty list", out)

    def test_checkpoint_entry_not_an_object_fails(self) -> None:
        code, out, _ = self.run_main(plan([checkpoint("CP-0"), "not a checkpoint"]))
        self.assertEqual(code, 1)
        self.assertIn("checkpoint #1 is not a JSON object", out)

    def test_done_with_null_verdict_fails(self) -> None:
        code, out, _ = self.run_main(plan([done_checkpoint("CP-0", verdict=None)]))
        self.assertEqual(code, 1)
        self.assertIn("passing verdict", out)

    def test_done_rejects_embedded_or_trailing_verdict_text(self) -> None:
        for verdict in ("not verdict: pass at all", "verdict: pass pending re-review"):
            with self.subTest(verdict=verdict):
                code, out, _ = self.run_main(
                    plan([done_checkpoint("CP-0", verdict=verdict)]))
                self.assertEqual(code, 1)
                self.assertIn("passing verdict", out)

    def test_done_accepts_exact_pass_token(self) -> None:
        code, out, err = self.run_main(plan([done_checkpoint("CP-0", verdict="PASS")]))
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "OK 1 checkpoints")

    def test_done_accepts_multiline_verdict_line(self) -> None:
        verdict = "review notes\nverdict: pass\n"
        code, out, err = self.run_main(plan([done_checkpoint("CP-0", verdict=verdict)]))
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "OK 1 checkpoints")

    def test_done_with_failing_dependency_fails(self) -> None:
        code, out, _ = self.run_main(plan([
            checkpoint("CP-0", status="PENDING"),
            done_checkpoint("CP-1", depends_on=["CP-0"]),
        ]))
        self.assertEqual(code, 1)
        self.assertIn("non-DONE checkpoint CP-0", out)

    def test_done_with_null_child_session_fails(self) -> None:
        code, out, _ = self.run_main(plan([done_checkpoint("CP-0", child_session=None)]))
        self.assertEqual(code, 1)
        self.assertIn("child_session", out)

    def test_done_with_null_provenance_fails(self) -> None:
        code, out, _ = self.run_main(plan([done_checkpoint("CP-0", provenance=None)]))
        self.assertEqual(code, 1)
        self.assertIn("provenance", out)

    def test_done_with_null_evidence_fails(self) -> None:
        code, out, _ = self.run_main(plan([done_checkpoint("CP-0", evidence=None)]))
        self.assertEqual(code, 1)
        self.assertIn("requires evidence", out)

    def test_malformed_json_exits_two(self) -> None:
        code, _, err = self.run_main("{not json")
        self.assertEqual(code, 2)
        self.assertIn("cannot read or parse", err)

    def test_unreadable_path_exits_two(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            code, _, err = self.run_argv("--path", tmp)
        self.assertEqual(code, 2)
        self.assertIn("cannot read or parse", err)

    def test_strict_blockers_fails_without_blocker(self) -> None:
        code, out, _ = self.run_main(
            plan([checkpoint("CP-0", status="BLOCKED")]),
            "--strict-blockers",
        )
        self.assertEqual(code, 1)
        self.assertIn("blocker object", out)

    def test_strict_blockers_fails_on_empty_container_fields(self) -> None:
        cases = (
            ("missing", []),
            ("probe", {}),
        )
        for field, value in cases:
            with self.subTest(field=field):
                blocker = {
                    "missing": "artifact",
                    "probe": "run it",
                    "why_offline_fails": "no offline path",
                }
                blocker[field] = value
                blocked = checkpoint("CP-0", status="BLOCKED", blocker=blocker)
                code, out, _ = self.run_main(plan([blocked]), "--strict-blockers")
                self.assertEqual(code, 1)
                self.assertIn(field, out)

    def test_strict_blockers_fails_on_partial_blocker(self) -> None:
        blocked = checkpoint(
            "CP-0",
            status="BLOCKED",
            blocker={"missing": "artifact", "probe": "run it", "why_offline_fails": ""},
        )
        code, out, _ = self.run_main(plan([blocked]), "--strict-blockers")
        self.assertEqual(code, 1)
        self.assertIn("why_offline_fails", out)

    def test_strict_blockers_passes_with_complete_blocker(self) -> None:
        blocked = checkpoint(
            "CP-0",
            status="BLOCKED",
            blocker={
                "missing": "unrecorded PA",
                "probe": "qmp pmemsave on packaged firmware",
                "why_offline_fails": "no local image carries the value",
            },
        )
        code, out, err = self.run_main(plan([blocked]), "--strict-blockers")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "OK 1 checkpoints")

    def test_repo_requires_branch_head(self) -> None:
        with mock.patch.object(plan_state_check, "_git_head", return_value="b" * 40):
            code, out, _ = self.run_main(plan(), "--repo", ".")
        self.assertEqual(code, 1)
        self.assertIn("branch_head is required with --repo", out)

    def test_repo_head_mismatch_fails(self) -> None:
        payload = plan()
        payload["branch_head"] = "a" * 40
        with mock.patch.object(plan_state_check, "_git_head", return_value="b" * 40):
            code, out, _ = self.run_main(payload, "--repo", ".")
        self.assertEqual(code, 1)
        self.assertIn("does not match HEAD", out)
        self.assertIn("b" * 40, out)

    def test_repo_head_match_passes(self) -> None:
        payload = plan()
        payload["branch_head"] = "c" * 40
        with mock.patch.object(plan_state_check, "_git_head", return_value="c" * 40):
            code, out, err = self.run_main(payload, "--repo", ".")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "OK 1 checkpoints")

    def test_repo_git_failure_fails_closed(self) -> None:
        payload = plan()
        payload["branch_head"] = "c" * 40
        with mock.patch.object(
                plan_state_check, "_git_head", side_effect=RuntimeError("boom")):
            code, out, _ = self.run_main(payload, "--repo", ".")
        self.assertEqual(code, 1)
        self.assertIn("git rev-parse HEAD failed: boom", out)

    def test_repo_check_runs_after_structural_failure(self) -> None:
        payload = plan([])
        payload["branch_head"] = "c" * 40
        with mock.patch.object(plan_state_check, "_git_head", return_value="d" * 40):
            code, out, _ = self.run_main(payload, "--repo", ".")
        self.assertEqual(code, 1)
        self.assertIn("checkpoints must be a non-empty list", out)
        self.assertIn("does not match HEAD", out)

    def test_falsy_scalars_rejected_for_blocker_and_done_fields(self) -> None:
        falsy_values = (None, False, True, 0, 0.0, "", "   ", [], {})
        for field in ("missing", "probe", "why_offline_fails"):
            for value in falsy_values:
                with self.subTest(kind="blocker", field=field, value=value):
                    blocker = {
                        "missing": "artifact",
                        "probe": "run it",
                        "why_offline_fails": "no offline path",
                    }
                    blocker[field] = value
                    blocked = checkpoint("CP-0", status="BLOCKED", blocker=blocker)
                    code, out, _ = self.run_main(plan([blocked]), "--strict-blockers")
                    self.assertEqual(code, 1)
                    self.assertIn(field, out)

        for field in ("child_session", "provenance", "evidence"):
            for value in falsy_values:
                with self.subTest(kind="done", field=field, value=value):
                    cp = done_checkpoint("CP-0", **{field: value})
                    code, out, _ = self.run_main(plan([cp]))
                    self.assertEqual(code, 1)
                    self.assertIn("CP-0", out)

    def test_non_pass_advancement_fails(self) -> None:
        payload = plan([
            checkpoint(
                "CP-0",
                status="PENDING",
                verdict="verdict: changes-required",
                commit="a" * 40,
            ),
        ])
        payload["branch_head"] = "b" * 40
        code, out, _ = self.run_main(payload)
        self.assertEqual(code, 1)
        self.assertIn("advanced past non-pass verdict", out)

    def test_declared_files_out_of_scope_fails(self) -> None:
        payload = plan([
            done_checkpoint("CP-0", files=["tools/research/plan_state_check.py"]),
        ])
        payload["branch_head"] = "c" * 40
        payload["diff_base"] = "b" * 40
        with (
            mock.patch.object(plan_state_check, "_git_head", return_value="c" * 40),
            mock.patch.object(
                plan_state_check,
                "_git_changed_files",
                return_value=["tools/research/plan_state_check.py", "unrelated/secret.py"],
            ),
        ):
            code, out, _ = self.run_main(payload, "--repo", ".")
        self.assertEqual(code, 1)
        self.assertIn("outside declared checkpoint files: unrelated/secret.py", out)

    def test_declared_files_dir_prefix_passes(self) -> None:
        payload = plan([
            done_checkpoint("CP-0", files=["tools/research/"]),
        ])
        payload["branch_head"] = "c" * 40
        payload["diff_base"] = "b" * 40
        with (
            mock.patch.object(plan_state_check, "_git_head", return_value="c" * 40),
            mock.patch.object(
                plan_state_check,
                "_git_changed_files",
                return_value=["tools/research/plan_state_check.py", ".opencode/plan-state.json"],
            ),
        ):
            code, out, err = self.run_main(payload, "--repo", ".")
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "OK 1 checkpoints")

    def test_default_path_is_used(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plan-state.json"
            path.write_text(json.dumps(plan()), encoding="utf-8")
            with mock.patch.object(plan_state_check, "DEFAULT_PLAN_PATH", path):
                code, out, err = self.run_argv()
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "OK 1 checkpoints")


if __name__ == "__main__":
    unittest.main()
