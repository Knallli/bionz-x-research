"""Run verdicts for the ILCE-6700 QEMU runners (RUN_TERMINATION_PLAN.md, section 2 and 3.4).

A run ends when the guest reaches a declared condition, decided inside QEMU by the run
controller (``hw/arm/a6700-runctl.h``).  This module holds what the host tools share:

* the verdict names and their exit codes;
* ``summary.json`` v2: every v1 field is kept (``exit_status``, ``verdict``, ``verdict_reason``,
  the fields the link harness reads), and a ``run_verdict`` block is added;
* readers for the controller's JSONL file (``runctl-out``) and for the QOM JSON strings
  (``runctl-verdict``, ``runctl-event``) read over QMP.

Labels: the verdict is a guest-time fact only for the controller verdicts.  ``legacy-stall``
(the old host-time stall sampler or ``--stall-after``) and ``guard`` (host wall time, log cap)
are never a guest result.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 2

#: verdict name -> process exit code (plan section 2).
EXIT_CODES: dict[str, int] = {
    "reached": 0,
    "idle": 10,
    "budget": 11,
    "fault": 20,
    "refused": 30,
    "guard": 40,
    "error": 2,
    # Old host-time stall gates: deprecated, never a stop claim.  Treated like a guard.
    "legacy-stall": 40,
    # P3: a machine whose co-sim was ended by the link harness (QMP quit) after the *other*
    # machine's verdict.  Not a result of this machine; the harness verdict is the result.
    "peer-stop": 0,
}

#: Verdicts produced by the in-machine controller (a guest-time fact).
CONTROLLER_VERDICTS = ("reached", "idle", "budget", "fault", "refused")

#: v1 monitor verdicts of a6700_run / a6700_cp_run that are host-time observations.
_V1_LEGACY_STALL = {"stall", "head-freeze"}
_V1_GUARD = {"max-wall", "log-cap", "timeout"}
_V1_PASS = {"success-marker"}
_V1_FAIL = {"fail-marker"}
_V1_PEER = {"harness-quit"}

EVENT_KINDS = ("progress", "target", "fault", "refused")


def exit_code(verdict: str) -> int:
    """Exit code of a verdict name; unknown names are an error (2)."""
    return EXIT_CODES.get(verdict, EXIT_CODES["error"])


def normalize_event(event: Any) -> dict | None:
    """Return ``{name, kind, guest_ns, icount, vcpu, pc}`` from a runctl event, or None.

    ``pc`` is kept as the controller's hex string and also returned as ``pc_int``.
    """
    if not isinstance(event, dict) or "name" not in event:
        return None
    out = {
        "name": str(event["name"]),
        "kind": event.get("kind", "progress"),
        "guest_ns": event.get("guest_ns"),
        "icount": event.get("icount"),
        "vcpu": event.get("vcpu"),
        "pc": event.get("pc"),
    }
    try:
        out["pc_int"] = int(str(event.get("pc")), 0)
    except (TypeError, ValueError):
        out["pc_int"] = None
    return out


def parse_qom_json(text: Any) -> dict:
    """Parse a ``runctl-verdict`` / ``runctl-event`` QOM string (or an already parsed dict).

    The machine reports ``{"verdict":"off"}`` when runctl is not enabled and
    ``{"verdict":"running"}`` until the first terminal event.  ``final`` is true only for a
    controller verdict.
    """
    if isinstance(text, dict):
        data = text
    else:
        try:
            data = json.loads(text) if text else {}
        except (TypeError, ValueError):
            return {"verdict": "error", "final": False, "error": f"unparsable runctl JSON: {text!r:.120}"}
    if not isinstance(data, dict):
        return {"verdict": "error", "final": False, "error": "runctl JSON is not an object"}
    verdict = data.get("verdict")
    out = dict(data)
    out["final"] = verdict in CONTROLLER_VERDICTS
    if "event" in data:
        out["event"] = normalize_event(data["event"])
    return out


def read_runctl_jsonl(path: Path | str) -> dict:
    """Read a ``runctl-out`` file: ``{events, windows, verdict, truncated}``.

    ``events`` are the recorded events (non-progress ones always, progress ones throttled by the
    machine), ``windows`` the per-idle-window stats (for threshold calibration) and ``verdict`` the
    final verdict line, or None while the run has not ended.  A last line cut off by a killed
    QEMU is dropped and reported as ``truncated``.
    """
    events: list[dict] = []
    windows: list[dict] = []
    verdict: dict | None = None
    truncated = False
    p = Path(path)
    if not p.is_file():
        return {"events": events, "windows": windows, "verdict": None, "truncated": False,
                "missing": True}
    lines = p.read_text(errors="replace").splitlines()
    for i, line in enumerate(lines):
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            if i == len(lines) - 1:
                truncated = True
            continue
        if not isinstance(obj, dict):
            continue
        if "verdict" in obj:
            verdict = parse_qom_json(obj)
        elif "window" in obj:
            windows.append(obj)
        elif "name" in obj:
            ev = normalize_event(obj)
            if ev:
                events.append(ev)
    return {"events": events, "windows": windows, "verdict": verdict, "truncated": truncated,
            "missing": False}


def classify_v1(v1_verdict: str | None, returncode: int | None = None) -> str:
    """Map a v1 monitor verdict to a v2 name.

    ``exited`` with return code 0 is not a guest verdict; a non-zero code is ``error``.
    ``stall`` and ``head-freeze`` are the deprecated host-time gates (``legacy-stall``); a wall
    or log cap is a ``guard``.  A UART success marker is ``reached``, a fail marker ``fault``.
    """
    if v1_verdict in _V1_LEGACY_STALL:
        return "legacy-stall"
    if v1_verdict in _V1_GUARD:
        return "guard"
    if v1_verdict in _V1_PASS:
        return "reached"
    if v1_verdict in _V1_FAIL:
        return "fault"
    if v1_verdict in _V1_PEER:
        return "peer-stop"
    if v1_verdict == "exited":
        return "error" if returncode not in (0, None) else "guard"
    return "error"


def resolve(controller: dict | None, v1_verdict: str | None = None,
            returncode: int | None = None) -> dict:
    """Pick the final verdict: the controller's wins, otherwise the classified v1 one.

    Returns ``{"name", "exit_code", "source", "event", "end_guest_ns", ...}``.  ``source`` is
    ``controller`` or ``legacy``; a legacy result never carries a guest event.
    """
    if controller and controller.get("final"):
        out = {"name": controller["verdict"], "source": "controller",
               "event": controller.get("event"),
               "end_guest_ns": controller.get("end_guest_ns"),
               "end_icount": controller.get("end_icount"),
               "wait_pcs": controller.get("wait_pcs", []),
               "hot_pcs": controller.get("hot_pcs", [])}
    else:
        out = {"name": classify_v1(v1_verdict, returncode), "source": "legacy", "event": None,
               "end_guest_ns": None, "end_icount": None, "wait_pcs": [], "hot_pcs": []}
    out["exit_code"] = exit_code(out["name"])
    return out


def summary_v2(summary: dict, verdict: dict, runctl: dict | None = None) -> dict:
    """Return ``summary`` extended to schema v2; every v1 key is kept unchanged.

    ``verdict`` is the result of :func:`resolve`.  The v1 ``verdict``/``verdict_reason``/
    ``exit_status`` keep their meaning (the link harness and old tests read them); the v2 verdict
    sits in ``run_verdict``.  ``runctl`` (from :func:`read_runctl_jsonl`) adds the event list
    and window stats under ``runctl``.
    """
    out = dict(summary)
    out["schema_version"] = SCHEMA_VERSION
    out["run_verdict"] = {
        "name": verdict["name"], "exit_code": verdict["exit_code"], "source": verdict["source"],
        "event": verdict.get("event"), "end_guest_ns": verdict.get("end_guest_ns"),
        "end_icount": verdict.get("end_icount"), "wait_pcs": verdict.get("wait_pcs", []),
        "hot_pcs": verdict.get("hot_pcs", []),
    }
    from tools.research import probe_fence
    if probe_fence.summary_is_probe(summary):
        # Rec 4: a probe run (probe_poke plugin) is a hypothesis test; same_result refuses it.
        out["probe"] = True
        out["run_verdict"]["probe"] = True
        out["probe_stamp"] = probe_fence.PROBE_STAMP
    if runctl is not None:
        out["runctl"] = {"events": runctl.get("events", []), "windows": runctl.get("windows", []),
                         "truncated": runctl.get("truncated", False)}
    return out


def same_result(a: dict, b: dict, fields: Iterable[str] = ("name", "event_name", "guest_ns",
                                                           "icount")) -> bool:
    """Repeatability check of two ``run_verdict`` blocks (plan section 2 acceptance).

    A probe block (``"probe": true``, Rec 4) is refused: a forced run is not a repeatability result."""
    if (a or {}).get("probe") or (b or {}).get("probe"):
        from tools.research import probe_fence
        raise probe_fence.ProbeFenceError("same_result: a probe run verdict is never a repeatability or "
                                          "fidelity result (Rec 4)")

    def key(v: dict) -> tuple:
        ev = v.get("event") or {}
        vals = {"name": v.get("name"), "event_name": ev.get("name"),
                "guest_ns": ev.get("guest_ns"), "icount": ev.get("icount")}
        return tuple(vals[f] for f in fields)

    return key(a) == key(b)
