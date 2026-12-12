"""Shared run-controller driver for the ILCE-6700 runners (RUN_TERMINATION_PLAN.md, section 3.4, P1/P2/P3a).

``a6700_run`` (AP) and ``a6700_cp_run`` (CP) use this module in their default *runctl* mode: the
machine's run controller (``hw/arm/a6700-runctl.h``) decides in guest time when the run ends, and the
runner only

* turns the flags into machine properties (:func:`runctl_machine_opts`) and PC-gate plugin stop tokens
  (:func:`effective_gates`);
* waits on the QMP ``STOP`` event or the process exit (:func:`drive`), never on log polling or HMP
  sampling, and reads ``runctl-verdict`` over QMP (a read; nothing is written to the guest);
* resolves the verdict with :mod:`a6700_verdict` and ends QEMU after the verdict (QMP ``quit``, then
  the process tree).

Wall time is only the host *guard*: a guard stop is verdict ``guard`` (exit 40), never a guest result.
"""
from __future__ import annotations

import hashlib
import os
import re
import select
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Iterable

from tools.research import a6700_verdict as verdicts
from tools.research.a6700_timebase import QmpClient, QmpClosed, TimebaseError

#: Host guard defaults in runctl mode (seconds of wall time).  Safety nets only.
RUNCTL_GUARD_AP_S = 1800.0
RUNCTL_GUARD_CP_S = 600.0
#: Wake-up period of the wait loop.  The loop blocks in select() on the QMP socket; this only bounds
#: how late the guard, the log-size cap and a vanished process are noticed.
WAKE_S = 0.5
#: Size of any watched log above which the run is stopped as a guard (host protection).  E9861
#: raised 64 -> 256 MiB: the CP stderr is bounded normal model trace (~251 KB/s guest; E9860,
#: F-245) and 64 MiB ended every legitimate long run at ~267 s guest.  Override:
#: A6700_LOG_CAP_BYTES (bytes).
LOG_CAP_BYTES = int(os.environ.get("A6700_LOG_CAP_BYTES", 256 * 1024 * 1024))
#: macOS sun_path is 104 bytes; stay below it.
SUN_PATH_MAX = 100

#: Plugin gate-file stop tokens.
STOP_TARGET, STOP_FAULT = "target", "fault"


def sha256_file(path: Path | str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --- plugin location -------------------------------------------------------------------------

def build_id_of(qbin: Path | str) -> str:
    """Build id of a QEMU binary: the private dir name (``~/qemu-a6700-build/<id>/qemu-<version>/build/...``,
    for example ``qemu-10.0.0`` or ``qemu-11.1.4``), else ``shared`` (``build_qemu.sh`` writes plugins to
    ``plugins/<build-id>/``)."""
    parts = Path(qbin).parts
    # frozen copy ``~/qemu-a6700-build/bins/<id>/qemu-system-aarch64``: plugins/<id>/ beside it
    # (the plugin built against that binary's source tree is placed there; no fallback, fail closed)
    if len(parts) >= 4 and parts[-3] == "bins" and parts[-4] == "qemu-a6700-build":
        return parts[-2]
    if len(parts) >= 4 and parts[-2] == "build" and re.fullmatch(r"qemu-\d+\.\d+\.\d+", parts[-3]):
        owner = parts[-4]
        if owner != "qemu-a6700-build" and len(parts) >= 5 and parts[-5] == "qemu-a6700-build":
            return owner
    return "shared"


def plugin_filename(name: str = "pc_gate_trace") -> str:
    import sys
    return f"lib{name}.dylib" if sys.platform == "darwin" else f"lib{name}.so"


def find_gate_plugin(plugins_root: Path, qbin: Path | str, name: str = "pc_gate_trace") -> Path:
    """Plugin built together with ``qbin``: ``plugins/<build-id>/lib<name>`` first, for the shared build
    the historical flat ``plugins/lib<name>``.  The first candidate is returned when none exists, so
    the caller's "plugin missing" message names the expected per-build path."""
    fname = plugin_filename(name)
    bid = build_id_of(qbin)
    per_build = plugins_root / bid / fname
    if per_build.is_file():
        return per_build
    flat = plugins_root / fname
    if bid == "shared" and flat.is_file():
        return flat
    return per_build


# --- loop_watch plugin (E9501) -----------------------------------------------------------------

LOOP_WATCH_KEYS = frozenset({"w", "k", "cover", "allow", "max", "action", "stop_after", "mem",
                             "resets", "regs", "stores", "ram", "mmio", "ffset", "skiplog"})
LOOP_WATCH_FF_KEYS = frozenset({"stores", "ram", "mmio", "ffset", "skiplog"})   # action=ff only (E9505)
LOOP_WATCH_REPORT_LINES = 40     # SPIN/POLL/LEAVE/EVENT lines kept in summary.json
LOOP_WATCH_FF_LINES = 80         # FFSET/FFREAD/FFREFUSE/FFSUM lines kept in summary.json (FF lines are counted)
_HEX = r"(?:0x)?[0-9a-fA-F]+"
_RANGE_RE = re.compile(rf"^{_HEX}-{_HEX}$")


def parse_loop_watch_spec(spec: str | None) -> list[str]:
    """Validate a ``--loop-watch`` SPEC (comma separated ``key=value``, empty = plugin defaults).

    ``out=`` is owned by the runner (``<rundir>/loop_watch.log``); a PC list uses ``:`` as separator
    because ``,`` splits QEMU plugin arguments.  Keys are those of emulators/qemu-a6700/tools/loop_watch.c.
    """
    tokens = [t.strip() for t in (spec or "").split(",") if t.strip()]
    for tok in tokens:
        key, eq, value = tok.partition("=")
        if not eq or not value:
            raise SystemExit(f"--loop-watch: expected key=value, got {tok!r}")
        if key == "out":
            raise SystemExit("--loop-watch: out= is set by the runner (<rundir>/loop_watch.log)")
        if key not in LOOP_WATCH_KEYS:
            raise SystemExit(f"--loop-watch: unknown key {key!r} (known: {', '.join(sorted(LOOP_WATCH_KEYS))})")
    values = dict(t.partition("=")[::2] for t in tokens)
    action = values.get("action", "report")
    if action not in ("report", "stop", "ff"):
        raise SystemExit(f"--loop-watch: action must be report, stop or ff, got {action!r}")
    if values.get("stores", "none") not in ("none", "fixpoint"):
        raise SystemExit("--loop-watch: stores must be none or fixpoint")
    if action != "ff":
        extra = sorted(LOOP_WATCH_FF_KEYS & set(values))
        if extra:
            raise SystemExit(f"--loop-watch: {', '.join(extra)} apply to action=ff only")
    else:
        ranges = [r for r in values.get("ram", "").split(":") if r]
        if not ranges:
            raise SystemExit("--loop-watch: action=ff needs ram=<lo-hi:...> (hex virtual ranges every "
                             "access of a skipped loop must lie in, E9505)")
        for r in ranges:
            lo, _, hi = r.partition("-")
            if not _RANGE_RE.match(r) or int(hi, 16) <= int(lo, 16):
                raise SystemExit(f"--loop-watch: bad ram range {r!r} (hex lo-hi with hi > lo)")
        for page in (p for p in values.get("mmio", "").split(":") if p):
            if not re.fullmatch(_HEX, page) or int(page, 16) & 0xFFF:
                raise SystemExit(f"--loop-watch: bad mmio page {page!r} (hex, 4 KiB aligned)")
    return tokens


def loop_watch_plugin_arg(plugin: Path, tokens: Iterable[str], out: Path) -> str:
    """Value of ``-plugin`` for loop_watch: ``<plugin>,<key=value>...,out=<out>`` (POSIX separators)."""
    for part in (plugin, out):
        if "," in str(part):
            raise ValueError(f"a comma in the plugin path would split the -plugin option: {part}")
    return ",".join([Path(plugin).as_posix(), *tokens, f"out={Path(out).as_posix()}"])


def loop_watch_summary(plugin: Path, tokens: Iterable[str], out: Path) -> dict:
    """The ``loop_watch`` block of summary.json: plugin identity, arguments and the parsed report."""
    block: dict = {"plugin": str(plugin), "plugin_sha256": sha256_file(plugin), "args": list(tokens),
                   "log": str(out), "summary": {}, "lines": []}
    try:
        text = Path(out).read_text(errors="replace")
    except OSError:
        block["log_missing"] = True
        return block
    for line in text.splitlines():
        head, _, rest = line.partition(" ")
        if head == "FF":                                    # one per skip (E9505): counted, not kept
            block["ff_skip_lines"] = block.get("ff_skip_lines", 0) + 1
            continue
        if head in ("FFSET", "FFREAD", "FFREFUSE", "FFSUM"):
            key, cap = ("ff_reads", 20) if head == "FFREAD" else ("ff", LOOP_WATCH_FF_LINES)
            kept = block.setdefault(key, [])
            if len(kept) < cap:
                kept.append(line)
            continue
        if head == "SUMMARY":
            block["summary"] = {k: v for k, _, v in (f.partition("=") for f in rest.split())}
        elif head in ("SPIN", "POLL", "LEAVE", "EVENT", "REFUSE") and                 len(block["lines"]) < LOOP_WATCH_REPORT_LINES:
            block["lines"].append(line)
    return block


# --- gate file -------------------------------------------------------------------------------

def effective_gates(src: Path, dst: Path, until: Iterable[str] = (),
                    fault_on: Iterable[str] = ()) -> dict[str, str | None]:
    """Write ``dst``: ``src`` with ``stop=`` tokens added from ``--until`` / ``--fault-on`` gate names.

    A gate named in ``fault_on`` gets ``stop=fault``, one named in ``until`` gets ``stop=target``; a
    gate that already carries a token keeps it (a conflicting request is refused).  Returns
    ``{gate: 'target'|'fault'|None}``.  Every ``fault_on`` name must be a gate of the file.
    """
    until, fault_on = set(until), set(fault_on)
    out: list[str] = []
    kinds: dict[str, str | None] = {}
    for raw in src.read_text().splitlines():
        body = raw.split("#", 1)[0].strip()
        if not body:
            out.append(raw)
            continue
        tokens = body.split()
        name = tokens[0]
        existing = next((t[5:] for t in tokens[3:] if t.startswith("stop=")), None)
        wanted = STOP_FAULT if name in fault_on else STOP_TARGET if name in until else None
        if wanted and existing and existing != wanted:
            raise SystemExit(f"gate {name} has stop={existing} in {src} but the flags ask for stop={wanted}")
        if wanted and not existing:
            out.append(body + f" stop={wanted}")
            existing = wanted
        else:
            out.append(raw)
        kinds[name] = existing
    missing = sorted(fault_on - set(kinds))
    if missing:
        raise SystemExit(f"--fault-on names not in the gate file {src}: {', '.join(missing)}")
    dst.write_text("\n".join(out) + "\n")
    return kinds


# --- machine properties ----------------------------------------------------------------------

def literal_marker(pattern: re.Pattern, flag: str) -> str:
    """A UART marker for the machine's exact-substring detector.

    The in-machine tee matches literal text, not regexes; a pattern with regex syntax needs
    ``--legacy`` (host-side log tail).  ``;`` separates markers and is refused.
    """
    text = pattern.pattern
    if any(c in text for c in "^$*+?{}[]\\|()"):  # '.' is taken literally
        raise SystemExit(f"{flag} {text!r} uses regex syntax; runctl mode matches literal text only "
                         "(use plain text, or --legacy for the host-side regex)")
    if ";" in text:
        raise SystemExit(f"{flag} marker must not contain ';': {text!r}")
    return text


def _opt(value: str) -> str:
    """Escape a machine property value for the -M option string (',' is doubled)."""
    return value.replace(",", ",,")


def runctl_machine_opts(*, out: Path, budget_s: float | None = None, idle_s: float | None = None,
                        idle_max_insns: int | None = None, until: Iterable[str] = (),
                        uart_stop: Iterable[str] = (), uart_fail: Iterable[str] = (),
                        stop: str = "pause") -> str:
    """The ``,runctl=on,...`` suffix for the machine option string (no leading comma issues: always ``,``)."""
    if "," in str(out):
        raise SystemExit(f"runctl-out path must not contain ',': {out}")
    parts = ["runctl=on", f"runctl-out={out}", f"runctl-stop={stop}"]
    if budget_s is not None:
        parts.append(f"runctl-budget-ns={int(round(budget_s * 1e9))}")
    if idle_s is not None:
        parts.append(f"runctl-idle-ns={int(round(idle_s * 1e9))}")
    if idle_max_insns is not None:
        parts.append(f"runctl-idle-max-insns={int(idle_max_insns)}")
    until = [u for u in dict.fromkeys(until) if u]
    if until:
        parts.append("runctl-until=" + _opt(",".join(until)))
    if uart_stop:
        parts.append("runctl-uart-stop=" + _opt(";".join(uart_stop)))
    if uart_fail:
        parts.append("runctl-uart-fail=" + _opt(";".join(uart_fail)))
    return "," + ",".join(parts)


def split_names(values: Iterable[str] | None) -> list[str]:
    """``--until a,b --until c`` -> ``[a, b, c]``."""
    out: list[str] = []
    for v in values or ():
        out += [p.strip() for p in str(v).split(",") if p.strip()]
    return out


def qmp_socket_path(rundir: Path, explicit: str | None = None) -> Path:
    """QMP socket: the explicit one, else ``<rundir>/qmp.sock`` (a short temp path if too long)."""
    if explicit:
        return Path(explicit)
    p = rundir / "qmp.sock"
    if len(str(p)) < SUN_PATH_MAX:
        return p
    return Path(tempfile.mkdtemp(prefix="a6700q-")) / "q.sock"


# --- the wait loop ---------------------------------------------------------------------------

@dataclass
class Outcome:
    verdict: dict                      # a6700_verdict.resolve() result
    reason: str
    wall_seconds: float
    ended_by: str                      # qmp-stop | process-exit | guard
    runctl: dict = field(default_factory=dict)   # read_runctl_jsonl()
    qmp_error: str | None = None
    connect_wall_s: float | None = None   # QEMU start -> QMP accepted (includes -loadvm, P4)


def describe(verdict: dict, wall: float) -> str:
    ev = verdict.get("event") or {}
    if ev.get("name"):
        return (f"event {ev['name']} ({ev.get('kind')}) at guest {ev.get('guest_ns')} ns, "
                f"icount {ev.get('icount')}, vcpu {ev.get('vcpu')}, pc {ev.get('pc')}")
    return f"{verdict['name']} at guest {verdict.get('end_guest_ns')} ns, icount {verdict.get('end_icount')}"


def drive(proc, qmp_path: Path, jsonl_path: Path, guard_s: float, t0: float,
          terminate: Callable, size_paths: Iterable[Path] = (), log_cap: int = LOG_CAP_BYTES,
          clock: Callable[[], float] = time.time, on_final: Callable | None = None,
          cont_on_connect: bool = False) -> Outcome:
    """Wait for the run controller's verdict (QMP ``STOP`` event or process exit) and end QEMU.

    ``on_final(qmp, verdict)`` (P4 snapshots) runs once with the VM paused at a controller verdict,
    before QEMU is told to quit; it must not raise.  ``cont_on_connect`` sends ``cont`` once after
    the connect (QEMU was started with ``-S``, e.g. ``-loadvm`` runs).

    Reads only: ``qom-get`` of ``runctl-verdict``, then ``quit``.  No HMP, no gdb, no log parsing for
    the verdict.  ``terminate(proc)`` is the runner's process-tree stop.
    """
    qmp = QmpClient(qmp_path, "runctl")
    connected = False
    final: dict | None = None
    qmp_error: str | None = None
    v1, reason, ended_by = None, "", "process-exit"
    connect_wall: float | None = None
    size_paths = list(size_paths)

    def read_verdict() -> dict | None:
        try:
            raw = qmp.command("qom-get", {"path": "/machine", "property": "runctl-verdict"},
                              timeout_s=10.0)
        except TimebaseError as exc:
            nonlocal qmp_error
            qmp_error = str(exc)
            return None
        parsed = verdicts.parse_qom_json(raw)
        return parsed if parsed.get("final") else None

    try:
        while True:
            if proc.poll() is not None:
                break
            now = clock()
            if now - t0 >= guard_s:
                v1, ended_by = "max-wall", "guard"
                reason = f"host guard: {guard_s:g} s of wall time (not a guest result)"
                break
            big = [(p.name, p.stat().st_size) for p in size_paths
                   if p.exists() and p.stat().st_size > log_cap]
            if big:
                v1, ended_by = "log-cap", "guard"
                reason = f"host guard: {big[0][0]} is {big[0][1]} bytes (cap {log_cap})"
                break
            if not connected:
                try:
                    qmp.connect(time.monotonic() + 0.3)
                except TimebaseError:
                    qmp.close()
                    continue
                connected = True
                if connect_wall is None:
                    connect_wall = round(clock() - t0, 2)
                if cont_on_connect:
                    try:
                        qmp.command("cont", timeout_s=30.0)
                    except TimebaseError as exc:
                        qmp_error = str(exc)
                # The STOP may have fired before the socket accepted: read the state once now.
                final = read_verdict()
                if final:
                    ended_by = "qmp-stop"
                    break
            ready, _, _ = select.select([qmp.sock], [], [], WAKE_S)
            if not ready:
                continue
            try:
                qmp.pump()
            except QmpClosed:
                connected = False
                qmp.close()
                try:
                    proc.wait(timeout=WAKE_S)  # QEMU closed QMP: it is exiting
                except Exception:
                    pass
                continue
            stops = [e for e in qmp.events if e.get("event") == "STOP"]
            qmp.events = [e for e in qmp.events if e.get("event") not in ("STOP", "RESUME")]
            if stops:
                final = read_verdict()
                if final:
                    ended_by = "qmp-stop"
                    break
    finally:
        if final and connected and on_final is not None:
            on_final(qmp, final)
        if final and connected:
            try:
                qmp.command("quit", timeout_s=2.0)
            except TimebaseError:
                pass
        qmp.close()
        terminate(proc)
    wall = round(clock() - t0, 1)
    runctl = verdicts.read_runctl_jsonl(jsonl_path)
    if final is None and ended_by == "process-exit":
        jv = runctl.get("verdict")
        if jv and jv.get("final"):
            final = jv  # runctl-stop=shutdown: the verdict file line outlives the process
    if final is not None:
        resolved = verdicts.resolve(final)
        reason = describe(resolved, wall)
    elif ended_by == "guard":
        resolved = verdicts.resolve(None, v1)
    else:
        rc = proc.returncode
        resolved = verdicts.resolve(None, "qemu-exited-without-verdict", rc)
        reason = f"QEMU exited with status {rc} without a runctl verdict"
    return Outcome(resolved, reason, wall, ended_by, runctl, qmp_error, connect_wall)


def wait_external(proc, jsonl_path: Path, guard_s: float, t0: float,
                  terminate: Callable, size_paths: Iterable[Path] = (),
                  log_cap: int = LOG_CAP_BYTES,
                  clock: Callable[[], float] = time.time) -> Outcome:
    """P3 runctl mode with the QMP socket owned by the link harness (``--qmp-external``).

    The runner does not touch QMP: the harness reads ``runctl-verdict`` on every STOP and sends
    QMP ``quit`` to both machines.  This only waits for the QEMU process to exit (the wait ends on
    the exit itself; ``WAKE_S`` only bounds how late the guard and the log cap are noticed), then
    reads the verdict from the ``runctl-out`` JSONL (the controller writes its final verdict line
    for ``runctl-stop=pause`` too).  An exit with status 0 and no verdict is the *other* machine's
    verdict ending the co-sim: ``peer-stop`` (exit 0), never a result of this machine.
    """
    import subprocess
    v1, reason, ended_by = None, "", "process-exit"
    size_paths = list(size_paths)
    try:
        while True:
            try:
                proc.wait(timeout=WAKE_S)
            except subprocess.TimeoutExpired:
                pass
            if proc.poll() is not None:
                break
            if clock() - t0 >= guard_s:
                v1, ended_by = "max-wall", "guard"
                reason = f"host guard: {guard_s:g} s of wall time (not a guest result)"
                break
            big = [(p.name, p.stat().st_size) for p in size_paths
                   if p.exists() and p.stat().st_size > log_cap]
            if big:
                v1, ended_by = "log-cap", "guard"
                reason = f"host guard: {big[0][0]} is {big[0][1]} bytes (cap {log_cap})"
                break
    finally:
        terminate(proc)
    wall = round(clock() - t0, 1)
    runctl = verdicts.read_runctl_jsonl(jsonl_path)
    final = runctl.get("verdict")
    if final and final.get("final"):
        resolved = verdicts.resolve(final)
        reason = describe(resolved, wall)
    elif ended_by == "guard":
        resolved = verdicts.resolve(None, v1)
    elif proc.returncode == 0:
        resolved = verdicts.resolve(None, "harness-quit", 0)
        reason = "QEMU quit on the harness's QMP request before this machine reached a verdict"
    else:
        resolved = verdicts.resolve(None, "qemu-exited-without-verdict", proc.returncode)
        reason = f"QEMU exited with status {proc.returncode} without a runctl verdict"
    return Outcome(resolved, reason, wall, ended_by, runctl, None)


def summary_fields(outcome: Outcome) -> dict:
    """v1-compatible keys derived from an outcome (the v1 ``verdict`` carries the v2 name here)."""
    v = outcome.verdict
    return {"verdict": v["name"], "verdict_reason": outcome.reason,
            "exit_status": f"{v['name']} at {outcome.wall_seconds} s wall: {outcome.reason}; "
                           "QEMU terminated"}
