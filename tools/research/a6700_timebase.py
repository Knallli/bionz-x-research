"""AP/CP co-sim time base (milestone M1): QMP clock access, skew record, lockstep barrier.

The AP machine runs under ``-icount shift=1,sleep=off``; the CP machine used to run on host
time, so the two guest clocks were uncoupled.  This module gives the link harness three
declared time bases (``--timebase`` of ``a6700_link_harness``):

``host``      the historic default: the CP clock follows the host.  Nothing is coupled and the
              harness says so in ``harness.json`` (``determinism: none``).
``icount``    both machines run under the same ``-icount`` spec.  Each machine alone is then a
              deterministic function of its instruction stream, but the moment a link frame is
              applied still depends on host scheduling, and an idle machine warps ahead
              (``sleep=off``), so the skew is *measured* (QMP ``vclock-ns``), not bounded.
``lockstep``  icount plus a virtual-time barrier.  Both machines pause at every multiple of
              the quantum (the ``timebase-quantum-ns`` machine property, hw/arm/a6700-timebase.h);
              the harness holds every link frame during an epoch and releases it at the
              boundary while both machines are stopped, then resumes both with QMP ``cont``.
              Frame delivery is then a function of guest time only, and the AP/CP skew is zero
              at every boundary by construction up to the instruction granularity (F-161:
              each machine stops 0..2**shift-1 ns after the boundary; checked, not assumed).

Everything here is host tooling: no camera, no firmware write.  QMP is used only through
``qom-get``, ``query-replay``, ``query-status`` and ``cont`` on a Unix socket the harness
created, plus (E9413 pair snapshots, a6700_cosim_snapshot) ``human-monitor-command`` ``savevm`` /
``info snapshots`` while both machines are paused at a boundary.  [I] Reading ``vclock-ns`` does not perturb the guest; lockstep pauses it on purpose.
[U] No two-run comparison exists yet (needs a QEMU slot).
"""

from __future__ import annotations

import hashlib
import json
import os
import select
import socket
import time
from typing import Callable, Optional, Tuple

__all__ = [
    "ICOUNT_SPEC", "MODES", "DEFAULT_QUANTUM_NS", "MAX_BOUNDARY_ROUNDS",
    "ICOUNT_SHIFT", "BOUNDARY_OVERSHOOT_NS", "boundary_error", "recheck_run", "superseded_failures",
    "TimebaseError", "QmpClosed", "QmpClient", "DeferredEndpoint", "SkewRecorder", "LockstepClock",
    "describe_mode",
]

#: The AP icount spec (a6700_run.build_qemu_cmd); the CP uses the same text so the
#: instruction-to-time mapping (2 ns per instruction) is identical on both machines.
ICOUNT_SPEC = "shift=1,sleep=off"

MODES = ("host", "icount", "lockstep")

#: ``shift`` of :data:`ICOUNT_SPEC`: one guest instruction is ``2 ** ICOUNT_SHIFT`` virtual ns.
ICOUNT_SHIFT = int(ICOUNT_SPEC.split(",")[0].split("=")[1])

#: Largest overshoot of a boundary that the clock arithmetic allows (F-161).  The barrier timer
#: fires at ``epoch * quantum``; QEMU turns that deadline into an instruction budget rounded UP
#: (``icount_round``), so a machine whose virtual clock has an odd ns offset stops at the first
#: instruction end after the boundary: 0 .. ``2 ** shift - 1`` ns late, never earlier.  The offset
#: becomes odd when an idle ``sleep=off`` warp lands on a timer deadline that is an odd ns count
#: (a 54 MHz counter period such as 900900 clocks = 16683333 ns; at 27 MHz it was 33366666 ns).
BOUNDARY_OVERSHOOT_NS = (1 << ICOUNT_SHIFT) - 1

#: Default barrier quantum: 1 ms of guest time.  A frame is delivered at the next boundary,
#: so a one-way link latency is 0..quantum and a READ_REQ/READ_RESP pair settles inside one
#: boundary (see ``LockstepClock.advance``).
DEFAULT_QUANTUM_NS = 1_000_000

#: A boundary re-delivers held frames until none is left (a READ_REQ released at a boundary
#: is answered while the machines are paused).  Bound so a ping-pong cannot hang the run.
MAX_BOUNDARY_ROUNDS = 64

#: Delivery barrier (``LockstepClock.delivery``): how many link-status polls one boundary may take
#: before the harness gives up.  Each poll is one QMP round trip that ends on the machines' replies;
#: the bound only stops a machine that never applies a frame it was sent.
MAX_BARRIER_POLLS = 1000

#: The link endpoint counters of a machine (``hw/arm/sony-a6700*.c`` ``*_link_status_json``).
LINK_STATUS_CMD = ("qom-get", {"path": "/machine", "property": "cp-link-status"})
#: E9880: the whole boundary sample (run state, vclock-ns, icount, cp-link-status) as one read-only
#: JSON property, one QMP command instead of four (each command is a 0.26..0.5 ms round trip per
#: machine on the WSL host).  Machine binaries from emulators E9880 on have it; older ones answer
#: with an error and the four-command path stays in use.
BOUNDARY_CMD = ("qom-get", {"path": "/machine", "property": "timebase-boundary"})
#: ``A6700_TB_BOUNDARY_PROP=0`` keeps the four-command boundary sample (the A/B control).
BOUNDARY_PROP_ENV = "A6700_TB_BOUNDARY_PROP"

#: Upper bound for one QMP reply wait.  A reply is waited for with select() on the socket
#: (it wakes on the reply, not on a timer); this only bounds a machine that hangs.
GUARD_S = 60.0

#: After ``quit``, how long each machine gets to close its QMP socket (E9500) before ``quit``
#: is sent once more.
QUIT_WAIT_S = 10.0

#: A boundary that takes longer than this (host seconds of harness work) is logged.
SLOW_BOUNDARY_S = 0.05

#: Per-epoch trace cap kept in harness.json (first and last halves); the digest covers all.
TRACE_KEEP = 64


class TimebaseError(Exception):
    """A fail-closed time base refusal (QMP failure, barrier overrun, bad configuration)."""


def describe_mode(mode: str) -> str:
    """One-line honest statement of what a mode guarantees, recorded in harness.json."""
    return {
        "host": "none: the CP clock follows host time and the AP runs under icount [U]",
        "icount": "per-machine only: both under icount, link delivery still host-timed; "
                  "skew sampled, not bounded",
        "lockstep": "AP/CP skew 0 at every epoch boundary; link frames delivered at "
                    "boundaries only",
    }[mode]


class QmpClosed(TimebaseError):
    """The machine closed its QMP socket (QEMU exit); the relay treats it as the end."""


class QmpClient:
    """Minimal synchronous QMP client over an AF_UNIX socket (one per machine)."""

    def __init__(self, path, name: str = "qmp"):
        self.path = str(path)
        self.name = name
        self.sock: Optional[socket.socket] = None
        self.buf = b""
        self.events: list = []
        self.event_counts: dict = {}
        #: ``cont`` replies not read yet (the boundary does not wait for them).
        self.pending_replies = 0
        self.deferred_errors: list = []

    def connect(self, deadline: float, poll_s: float = 0.1) -> None:
        """Connect (QEMU creates the socket within seconds), read the greeting, negotiate."""
        last: Optional[Exception] = None
        while time.monotonic() < deadline:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                s.connect(self.path)
            except OSError as exc:
                s.close()
                last = exc
                time.sleep(poll_s)
                continue
            self.sock = s
            self.sock.setblocking(True)
            greeting = self._read_message(deadline)
            if "QMP" not in greeting:
                raise TimebaseError(f"{self.name}: no QMP greeting: {greeting!r}")
            self.command("qmp_capabilities", deadline=deadline)
            return
        raise TimebaseError(f"{self.name}: QMP socket {self.path} never accepted: {last}")

    def close(self) -> None:
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def wait_closed(self, timeout_s: float) -> bool:
        """Read until the machine closes the socket (QEMU exit); False on timeout (E9500).

        Messages that arrive meanwhile (replies, events) are absorbed and dropped.  A socket
        that is already closed on our side counts as closed.
        """
        if self.sock is None:
            return True
        end = time.monotonic() + timeout_s
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                return False
            try:
                if not self._recv_some(remaining):
                    return False
            except QmpClosed:
                return True
            except OSError:   # reset by the dying peer: the machine is gone
                return True
            while (msg := self._pop_message()) is not None:
                self._absorb(msg)

    def fileno(self) -> int:
        return self.sock.fileno()

    def _recv_some(self, timeout: float) -> bool:
        """Read what is available (at most one wait); False on timeout."""
        ready, _, _ = select.select([self.sock], [], [], max(0.0, timeout))
        if not ready:
            return False
        data = self.sock.recv(65536)
        if not data:
            raise QmpClosed(f"{self.name}: QMP socket closed by the machine")
        self.buf += data
        return True

    def _pop_message(self) -> Optional[dict]:
        if b"\n" not in self.buf:
            return None
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line) if line.strip() else self._pop_message()

    def _read_message(self, deadline: float) -> dict:
        while True:
            msg = self._pop_message()
            if msg is not None:
                return msg
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not self._recv_some(remaining):
                raise TimebaseError(f"{self.name}: QMP read timed out")

    #: Events that are only counted, never queued: one RESUME arrives per ``cont``.
    COUNT_ONLY_EVENTS = frozenset({"RESUME"})

    def _absorb(self, msg: dict) -> bool:
        """Queue an event, or discard the reply of a fire-and-forget command.

        True when the message was consumed here; False when it is a reply the caller wants.
        """
        if "event" in msg:
            if msg.get("event") in self.COUNT_ONLY_EVENTS:
                # Nothing takes these; storing one per cont made every later scan of the queue
                # grow with the run length (quadratic harness time, runtime analysis 2026-12-09).
                name = msg["event"]
                self.event_counts[name] = self.event_counts.get(name, 0) + 1
            else:
                self.events.append(msg)
            return True
        if self.pending_replies > 0 and ("return" in msg or "error" in msg):
            self.pending_replies -= 1
            if "error" in msg:
                self.deferred_errors.append(msg["error"])
            return True
        return False

    def pump(self) -> None:
        """Move every message already readable or buffered into ``events`` (no blocking)."""
        while self._recv_some(0.0):
            pass
        while (msg := self._pop_message()) is not None:
            self._absorb(msg)

    def _next_reply(self, end: float) -> dict:
        while True:
            msg = self._read_message(end)
            if not self._absorb(msg):
                return msg

    def send_requests(self, cmds, expect_reply: bool = True) -> None:
        """Write several commands in one packet (QMP answers them in order)."""
        payload = b""
        for name, args in cmds:
            req = {"execute": name}
            if args:
                req["arguments"] = args
            payload += json.dumps(req).encode() + b"\n"
        if not expect_reply:
            self.pending_replies += len(cmds)
        self.sock.sendall(payload)

    def gather(self, count: int, timeout_s: float = GUARD_S) -> list:
        """Read ``count`` replies; every reply is read even when one is an error.

        Returns the ``return`` values, with a ``TimebaseError`` object in place of an error
        reply, so a failed command cannot leave later replies unread (a desynchronised
        stream).  The wait ends on the replies themselves; ``timeout_s`` is only a guard.
        """
        end = time.monotonic() + timeout_s
        out: list = []
        for _ in range(count):
            msg = self._next_reply(end)
            if "error" in msg:
                out.append(TimebaseError(f"{self.name}: QMP command failed: {msg['error']}"))
            else:
                out.append(msg.get("return"))
        return out

    def batch(self, cmds) -> list:
        self.send_requests(cmds)
        return self.gather(len(cmds))

    def command(self, name: str, args: Optional[dict] = None,
                deadline: Optional[float] = None, timeout_s: float = GUARD_S):
        """Run one command; events that arrive meanwhile are queued, errors raise."""
        end = deadline if deadline is not None else time.monotonic() + timeout_s
        self.send_requests([(name, args)])
        msg = self._next_reply(end)
        if "error" in msg:
            raise TimebaseError(f"{self.name}: QMP {name} failed: {msg['error']}")
        return msg["return"]

    def take_events(self, name: str) -> int:
        """Drop and count queued events called ``name``."""
        keep = [e for e in self.events if e.get("event") != name]
        hits = len(self.events) - len(keep)
        self.event_counts[name] = self.event_counts.get(name, 0) + hits
        self.events = keep
        return hits

    # Typed reads used by the skew record.
    def vclock_ns(self) -> int:
        return int(self.command("qom-get", {"path": "/machine", "property": "vclock-ns"}))

    def epoch(self) -> int:
        return int(self.command("qom-get", {"path": "/machine",
                                            "property": "timebase-epoch"}))

    def icount(self) -> int:
        return int(self.command("query-replay")["icount"])

    def status(self) -> str:
        return self.command("query-status")["status"]


class DeferredEndpoint:
    """Wraps a link ``Peer`` so the bridge can hold frames until a boundary.

    Same four forwarding methods the ``BridgeRouter`` calls; ``flush`` replays them in
    arrival order.  Per target there is one source, so the replay order is deterministic.
    """

    def __init__(self, real, name: str):
        self.real = real
        self.name = name
        self.queue: list = []
        self.max_held = 0
        self.released = 0

    def _hold(self, method: str, *args) -> None:
        self.queue.append((method, args))
        self.max_held = max(self.max_held, len(self.queue))

    def write(self, *args):
        self._hold("write", *args)

    def read_req(self, *args):
        self._hold("read_req", *args)

    def read_resp(self, *args):
        self._hold("read_resp", *args)

    def doorbell(self, *args):
        self._hold("doorbell", *args)

    @property
    def held(self) -> int:
        return len(self.queue)

    def flush(self) -> int:
        queue, self.queue = self.queue, []
        for method, args in queue:
            getattr(self.real, method)(*args)
        self.released += len(queue)
        return len(queue)


def boundary_error(epoch: int, quantum_ns: int, ap_ns: int, cp_ns: int) -> Optional[str]:
    """Why a lockstep boundary sample breaks the clock contract (None = ok).

    Contract: each machine's ``vclock-ns`` is ``epoch * quantum_ns`` plus 0 .. ``BOUNDARY_OVERSHOOT_NS``
    (the instruction granularity, see there).  The AP/CP skew then lies within
    +-``BOUNDARY_OVERSHOOT_NS`` (1 ns for ``shift=1``); anything else, and any early stop, is an error.
    """
    due = epoch * quantum_ns
    late = {name: ns - due for name, ns in (("ap", ap_ns), ("cp", cp_ns))}
    bad = {n: v for n, v in late.items() if not 0 <= v <= BOUNDARY_OVERSHOOT_NS}
    if not bad:
        return None
    return (f"epoch {epoch}: boundary at {due} ns missed by "
            + ", ".join(f"{n} {v:+d} ns" for n, v in sorted(bad.items()))
            + f" (allowed 0..{BOUNDARY_OVERSHOOT_NS} ns, one instruction at shift={ICOUNT_SHIFT}); "
              f"skew {ap_ns - cp_ns} ns")


def recheck_run(run_dir) -> Optional[list]:
    """Re-judge a finished run's full sample stream under the current boundary contract (F-160).

    Returns the contract errors (``[]`` = clean), or None when the run has no ``timebase-samples.jsonl``
    or no recorded quantum.  Runs before F-161 demanded skew 0 and failed on a 1 ns overshoot; their
    receipts stay as written, this is how a later reader supersedes those rows with a reason.
    """
    from pathlib import Path
    run_dir = Path(run_dir)
    try:
        receipt = json.loads((run_dir / "harness.json").read_text(encoding="utf-8"))
        quantum = int((receipt.get("timebase") or {})["quantum_ns"])
        lines = (run_dir / "timebase-samples.jsonl").read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError, KeyError, TypeError):
        return None
    errors = []
    for line in lines:
        row = json.loads(line)
        err = boundary_error(row["epoch"], quantum, row["ap_vclock_ns"], row["cp_vclock_ns"])
        if err:
            errors.append(err)
    return errors


def superseded_failures(run_dir, failures: list) -> list:
    """The ``timebase: epoch N: skew ... (expected 0)`` rows of ``failures`` that the current contract
    clears (all of them, or none: one real contract error keeps every row)."""
    legacy = [f for f in failures if isinstance(f, str) and f.startswith("timebase: epoch ")
              and "(expected 0)" in f]
    if not legacy:
        return []
    return legacy if recheck_run(run_dir) == [] else []


class SkewRecorder:
    """AP/CP guest-time skew samples, bounded in the receipt, digested in full.

    A sample is ``(epoch, ap_vclock_ns, cp_vclock_ns, ap_icount, cp_icount)``; ``skew`` is
    ap - cp.  The digest is the SHA-256 of the whole sample stream, so two runs can be
    compared with one string; ``icount`` columns make it a repeatability check (identical
    instruction counts at identical virtual times).
    """

    def __init__(self) -> None:
        self.rows: list = []
        self._digest = hashlib.sha256()
        self.n = 0
        self.min_skew: Optional[int] = None
        self.max_skew: Optional[int] = None
        self.last: Optional[dict] = None
        self._abs_sum = 0
        #: Optional text sink: every sample as one JSON line (full stream for run comparison).
        self.sink = None

    def add(self, epoch: int, ap_ns: int, cp_ns: int,
            ap_icount: Optional[int] = None, cp_icount: Optional[int] = None) -> dict:
        skew = ap_ns - cp_ns
        row = {"epoch": epoch, "ap_vclock_ns": ap_ns, "cp_vclock_ns": cp_ns,
               "skew_ns": skew, "ap_icount": ap_icount, "cp_icount": cp_icount}
        line = json.dumps(row, sort_keys=True) + "\n"
        self._digest.update(line.encode())
        if self.sink is not None:
            self.sink.write(line)
        self.n += 1
        self._abs_sum += abs(skew)
        self.min_skew = skew if self.min_skew is None else min(self.min_skew, skew)
        self.max_skew = skew if self.max_skew is None else max(self.max_skew, skew)
        self.last = row
        if len(self.rows) < TRACE_KEEP:
            self.rows.append(row)
        else:
            self.rows = self.rows[:TRACE_KEEP // 2] + self.rows[TRACE_KEEP // 2 + 1:] + [row]
        return row

    def summary(self) -> dict:
        return {
            "samples": self.n,
            "skew_ns": {"min": self.min_skew, "max": self.max_skew,
                        "mean_abs": (self._abs_sum / self.n) if self.n else None,
                        "last": self.last["skew_ns"] if self.last else None},
            "last": self.last,
            "trace": list(self.rows),
            "trace_sha256": self._digest.hexdigest() if self.n else None,
        }


def delivery_lag(status: dict, expected: dict) -> list:
    """Why a boundary is not delivered yet ([] = delivered), from both machines' ``cp-link-status``.

    ``expected`` is the bridge's view per machine: ``rx_seq`` = frames the bridge has written to
    that machine (its next send sequence), ``tx_seq`` = frames the bridge has read from it (its
    next receive sequence).  Delivered means: the machine has applied every frame it was sent
    (``rx_seq`` equal, no partial frame in its receive buffer) and the bridge has read every frame
    the machine sent (``tx_seq`` equal).  A failed endpoint raises.  Bytes parked in the machine's
    own outbound queue (``txq_len``) are lag, not an error (F-142, emulators ``a6700_link_txq``
    POLLOUT watch): the machine drains that queue from a main-loop watch that runs while it is
    paused, as the bridge reads, so the boundary waits for it.  The frames were all sent inside
    the epoch (``tx_seq`` already counts them); only their bytes are still in transit.  A machine
    binary without the watch never drains it, and the poll bound then fails the boundary.
    """
    lag = []
    for name, exp in expected.items():
        st = status.get(name)
        if not isinstance(st, dict) or not st.get("link"):
            raise TimebaseError(f"{name}: no link endpoint status at a boundary: {st!r}")
        if st.get("failed"):
            raise TimebaseError(f"{name}: link endpoint failed: {st}")
        if st.get("txq_len"):
            lag.append(f"{name} has {st['txq_len']} outbound link bytes queued in the machine")
        if st.get("rx_seq") != exp["rx_seq"] or st.get("rx_len"):
            lag.append(f"{name} applied {st.get('rx_seq')} of {exp['rx_seq']} frames "
                       f"({st.get('rx_len')} bytes buffered)")
        if st.get("tx_seq") != exp["tx_seq"]:
            lag.append(f"{name} sent {st.get('tx_seq')} frames, bridge read {exp['tx_seq']}")
    return lag


#: QOM properties of the machine-side barrier (emulators 60d1eab, ``hw/arm/a6700-tbbarrier.h``).
BARRIER_PROPS = ("timebase-barrier", "timebase-barrier-log", "timebase-barrier-hold-epoch",
                 "timebase-barrier-stats")


class MachineBarrier:
    """Opt-in direct AP/CP epoch barrier (P-003b, ``--machine-barrier``).

    Both machines quiesce at every boundary and exchange one message over a private unix socket;
    boundaries with no link frame on either side and no hold resume without the harness.  Each
    machine logs ``<epoch> <vclock_ns> <icount>`` per boundary to ``barrier-{ap,cp}.log``.  At the
    next held boundary :meth:`merge` adds the skipped boundaries' rows to the skew record in epoch
    order (the stream equals the M1 path's), and :meth:`check_held` compares the held boundary's
    log row with the QMP sample.  ``hold_epoch`` (the stop epoch) always holds.
    """

    def __init__(self, rundir, hold_epoch: int, socket_path: str):
        if hold_epoch <= 0:
            raise TimebaseError("--machine-barrier needs a stop epoch (the hold epoch)")
        self.rundir = str(rundir)
        self.hold_epoch = hold_epoch
        self.socket_path = socket_path
        self.files: dict = {}
        self.buf = {"ap": "", "cp": ""}
        self.rows: dict = {"ap": {}, "cp": {}}
        self.held_row: Optional[tuple] = None
        self.holds = 0
        self.skipped = 0
        self.row_mismatch = 0
        self.enabled = False

    def log_path(self, name: str) -> str:
        return f"{self.rundir}/barrier-{name}.log"

    def enable(self, clock: "LockstepClock") -> None:
        """Both machines paused after the load: check the binary, then arm (CP listens first)."""
        got = clock._both([("qom-get", {"path": "/machine", "property": "timebase-barrier-stats"})])
        for name, (reply,) in got.items():
            if isinstance(reply, TimebaseError):
                raise TimebaseError(
                    f"{name}: --machine-barrier: the QEMU binary has no timebase-barrier properties "
                    f"(it predates emulators 60d1eab): {reply}")
        for name in ("cp", "ap"):
            client = clock.clients[name]
            spec = ("listen:" if name == "cp" else "connect:") + self.socket_path
            for prop, value in (("timebase-barrier-log", self.log_path(name)),
                                ("timebase-barrier-hold-epoch", self.hold_epoch),
                                ("timebase-barrier", spec)):
                try:
                    client.command("qom-set", {"path": "/machine", "property": prop, "value": value})
                except TimebaseError as exc:
                    raise TimebaseError(f"{name}: --machine-barrier: qom-set {prop}: {exc}") from exc
            self.files[name] = open(self.log_path(name), encoding="ascii")
        self.enabled = True
        clock._log(f"machine barrier on: socket {self.socket_path}, hold epoch {self.hold_epoch}")

    def _read(self, name: str) -> None:
        data = self.buf[name] + self.files[name].read()
        lines = data.split("\n")
        self.buf[name] = lines.pop()
        for line in lines:
            parts = line.split()
            if len(parts) != 3:
                raise TimebaseError(f"{name}: bad barrier log row {line!r}")
            epoch, ns, icount = (int(x) for x in parts)
            self.rows[name][epoch] = (ns, icount)

    def merge(self, clock: "LockstepClock") -> int:
        """At a held boundary (both paused): record the skipped boundaries, return the held epoch."""
        for name in ("ap", "cp"):
            self._read(name)
        ra, rc = self.rows["ap"], self.rows["cp"]
        held_ap = max(ra) if ra else None
        held_cp = max(rc) if rc else None
        if held_ap is None or held_ap != held_cp or held_ap <= clock.epochs:
            raise TimebaseError(f"machine barrier: held epoch differs or did not advance "
                                f"(ap {held_ap}, cp {held_cp}, harness at {clock.epochs})")
        held = held_ap
        for epoch in range(clock.epochs + 1, held):
            if epoch not in ra or epoch not in rc:
                raise TimebaseError(f"machine barrier: no log row for skipped epoch {epoch}")
            (ans, aic), (cns, cic) = ra.pop(epoch), rc.pop(epoch)
            row = clock.skew.add(epoch, ans, cns, aic, cic)
            err = boundary_error(epoch, clock.quantum_ns, ans, cns)
            if err:
                clock.errors.append(err)
            self.skipped += 1
        stale = [e for e in list(ra) + list(rc) if e < held]
        if stale:
            raise TimebaseError(f"machine barrier: log rows before the harness epoch: {sorted(stale)[:4]}")
        self.held_row = (ra.pop(held), rc.pop(held))
        clock.epochs = held - 1
        self.holds += 1
        return held

    def check_held(self, clock: "LockstepClock", row: dict) -> None:
        """The QMP sample of the held boundary must equal both machines' log rows."""
        if self.held_row is None:
            return
        (ap, cp), self.held_row = self.held_row, None
        if (row["ap_vclock_ns"], row["ap_icount"]) != ap or (row["cp_vclock_ns"], row["cp_icount"]) != cp:
            self.row_mismatch += 1
            clock.errors.append(f"epoch {row['epoch']}: barrier log row {ap}/{cp} differs from the "
                                f"QMP sample {row}")

    def close(self) -> None:
        for f in self.files.values():
            f.close()

    def summary(self) -> dict:
        return {"enabled": self.enabled, "hold_epoch": self.hold_epoch, "holds": self.holds,
                "skipped": self.skipped, "row_mismatch": self.row_mismatch,
                "logs": {n: self.log_path(n) for n in ("ap", "cp")}}


class LockstepClock:
    """Boundary driver for two QMP-attached machines (lockstep) or a sampler (icount)."""

    #: Set by :meth:`await_quit` (E9500): per machine, how the QMP socket ended after ``quit``.
    quit_outcomes: Optional[dict] = None

    def __init__(self, ap: QmpClient, cp: QmpClient, quantum_ns: int,
                 log: Callable[[str], None] = lambda message: None,
                 lockstep: bool = True):
        if lockstep and quantum_ns <= 0:
            raise TimebaseError("lockstep needs a positive quantum")
        self.ap, self.cp = ap, cp
        self.quantum_ns = quantum_ns
        self.lockstep = lockstep
        self._log = log
        self.paused = {"ap": False, "cp": False}
        self.epochs = 0
        self.skew = SkewRecorder()
        self.rounds_max = 0
        self.errors: list = []
        self._last_sample = 0.0
        # Wall-time accounting per boundary phase (perf_counter seconds), M1 throughput.
        self.wall = {"run": 0.0, "drain": 0.0, "flush": 0.0, "sync": 0.0, "sample": 0.0,
                     "cont": 0.0}
        self._t_cont: Optional[float] = None
        # P3 (RUN_TERMINATION_PLAN 3.4): with ``read_verdicts`` every QMP STOP is checked against
        # the machine's ``runctl-verdict`` before it counts as an epoch boundary.
        self.read_verdicts = False
        self.unchecked: set = set()     # machines with a STOP whose verdict was not read yet
        self.verdicts: dict = {}        # machine -> last parsed runctl-verdict (final ones only)
        self.terminal: Optional[dict] = None   # first terminal verdict of the co-sim
        self.mid_quantum_stops = 0      # terminal stops that were not an epoch boundary
        #: Delivery barrier: a callable giving the bridge's expected link counters per machine
        #: (see :func:`delivery_lag`).  Set by the link harness; None keeps the old sync (two
        #: ``query-status`` round trips after a release), which is not a delivery proof.
        self.delivery: Optional[Callable[[], dict]] = None
        #: boundaries by the number of link-status polls they needed (1 = delivered at once)
        self.barrier_polls: dict = {}
        #: Opt-in machine-side barrier (:class:`MachineBarrier`); armed by the first ``cont_all``.
        self.machine_barrier: Optional[MachineBarrier] = None
        #: E9880: None = not probed yet; True = both machines have ``timebase-boundary`` and its
        #: first reading equalled the four-command sample; False = four commands per poll.
        self.boundary_prop: Optional[bool] = (
            False if os.environ.get(BOUNDARY_PROP_ENV, "").strip().lower() in ("0", "off", "no", "false")
            else None)

    def _note_stop(self, name: str, count: int) -> None:
        if count:
            self.paused[name] = True
            if self.read_verdicts:
                self.unchecked.add(name)

    @property
    def clients(self) -> dict:
        return {"ap": self.ap, "cp": self.cp}

    def connect(self, deadline: float) -> None:
        for client in (self.ap, self.cp):
            client.connect(deadline)
        # A boundary may have passed before we connected (its STOP event is gone).  QMP runs
        # on the machine's main loop under the BQL, and a STOP event is queued in the same
        # BQL section that sets the paused state, so once this status reply is read the STOP
        # event of that pause (if our connection existed) is already in ``events``: drop it,
        # the status says "paused" and counts it.
        for name, client in self.clients.items():
            self.paused[name] = client.status() == "paused"
            if self.paused[name]:
                client.take_events("STOP")
                if self.read_verdicts:  # paused before we connected: runctl may have ended it
                    self.unchecked.add(name)

    def close(self) -> None:
        self.ap.close()
        self.cp.close()

    def pump(self, name: str) -> None:
        client = self.clients[name]
        client.pump()
        self._note_stop(name, client.take_events("STOP"))

    def poll(self) -> None:
        """Parse every QMP message already received (also bytes read into a buffer by an
        earlier command), non-blocking.  A STOP read while a command waited for its reply
        is not readable on the socket any more, so select() alone would never report it."""
        for name in self.clients:
            self.pump(name)

    def both_paused(self) -> bool:
        for name, client in self.clients.items():  # STOP queued by an earlier command()
            self._note_stop(name, client.take_events("STOP"))
        return self.lockstep and all(self.paused.values())

    def resolve_stops(self) -> Optional[dict]:
        """Read ``runctl-verdict`` of every machine whose STOP was not checked yet.

        Returns the co-sim's terminal verdict (``None`` while none).  In lockstep this is called
        at a boundary (both machines paused), so a runctl stop mid-quantum is found here and
        never counted as an epoch; in icount mode it is called after every STOP.  Both machines
        are asked in one pipelined round trip; when both are final the earlier guest-time event
        wins (ties: ``ap``), so the choice does not depend on which STOP arrived first.
        Record: ``{"machine", "verdict" (parsed qom JSON), "epoch", "boundary", "all"}``.
        """
        from tools.research import a6700_verdict as verdicts
        if not self.read_verdicts or self.terminal is not None:
            return self.terminal
        names = [n for n in ("ap", "cp") if n in self.unchecked]
        if not names:
            return None
        cmd = [("qom-get", {"path": "/machine", "property": "runctl-verdict"})]
        for n in names:
            self.clients[n].send_requests(cmd)
        found: dict = {}
        for n in names:
            reply = self.clients[n].gather(1)[0]
            if isinstance(reply, TimebaseError):
                raise reply
            parsed = verdicts.parse_qom_json(reply)
            if parsed.get("final"):
                found[n] = parsed
        self.unchecked.clear()
        if not found:
            return None
        self.verdicts.update(found)

        def key(item):
            machine, v = item
            ev = v.get("event") or {}
            ns = ev.get("guest_ns")
            return (ns if isinstance(ns, int) else v.get("end_guest_ns") or 0, machine)

        machine, verdict = min(found.items(), key=key)
        end_ns = verdict.get("end_guest_ns")
        mid_quantum = bool(self.lockstep and self.quantum_ns > 0 and isinstance(end_ns, int)
                           and end_ns % self.quantum_ns != 0)
        if mid_quantum:  # the STOP was runctl's, not a boundary: no epoch is counted for it
            self.mid_quantum_stops += 1
        self.terminal = {"machine": machine, "verdict": verdict, "epoch": self.epochs,
                         "all": dict(found), "mid_quantum": mid_quantum}
        self._log(f"runctl terminal verdict on {machine}: {verdict.get('verdict')} "
                  f"event {(verdict.get('event') or {}).get('name')} after {self.epochs} epochs")
        return self.terminal

    def quit_all(self) -> None:
        """QMP ``quit`` to both machines (no reply awaited): the co-sim is over.

        A machine that already exited is ignored.  Nothing is resumed (no ``cont``); the runners
        see the process exit and read the verdict from their runctl JSONL.
        """
        for client in (self.ap, self.cp):
            if getattr(client, "sock", True) is None:
                continue
            try:
                client.send_requests([("quit", None)], expect_reply=False)
            except OSError:
                pass

    def await_quit(self, timeout_s: float = QUIT_WAIT_S) -> dict:
        """Wait for both machines to close their QMP socket after :meth:`quit_all` (E9500).

        QEMU drops a QMP command that is still queued when the client closes the socket, so
        closing right after ``quit`` can lose it and leave the machine running.  This waits
        for the machine's own EOF; a machine that stays up gets ``quit`` once more.  Returns
        ``{name: "closed" | "closed-after-resend" | "still-running"}`` (also kept in
        ``quit_outcomes`` and the summary); it never raises.
        """
        out: dict = {}
        for name, client in self.clients.items():
            try:
                if client.wait_closed(timeout_s):
                    out[name] = "closed"
                    continue
                self._log(f"{name}: QMP not closed {timeout_s:.0f} s after quit; resending quit")
                client.send_requests([("quit", None)], expect_reply=False)
                out[name] = ("closed-after-resend" if client.wait_closed(timeout_s)
                             else "still-running")
            except (OSError, TimebaseError, ValueError) as exc:
                out[name] = f"still-running ({type(exc).__name__})"
        self.quit_outcomes = out
        return out

    def _both(self, cmds: list) -> dict:
        """Send ``cmds`` to both machines, then read both replies: one round trip in all."""
        for client in (self.ap, self.cp):
            client.send_requests(cmds)
        return {name: client.gather(len(cmds)) for name, client in self.clients.items()}

    SAMPLE_CMDS = [("query-status", None),
                   ("qom-get", {"path": "/machine", "property": "vclock-ns"}),
                   ("query-replay", None)]

    def sample(self, epoch: Optional[int] = None) -> dict:
        """Read both clocks and the run state in one pipelined round trip.

        The machines are paused in lockstep; a machine that is not paused here is an error
        (a boundary is only valid while both are stopped).
        """
        return self._add_sample(self._both(self.SAMPLE_CMDS), epoch)

    @staticmethod
    def _split_boundary(name: str, raw) -> Tuple[list, dict]:
        """``timebase-boundary`` JSON -> (the three sample replies in their QMP shape, link status)."""
        try:
            obj = json.loads(raw) if isinstance(raw, str) else raw
            replies = [{"status": obj["status"]}, int(obj["vclock_ns"]), {"icount": int(obj["icount"])}]
            link = obj["link"]
        except (TypeError, ValueError, KeyError) as exc:
            raise TimebaseError(f"{name}: timebase-boundary is not the expected JSON: {raw!r}") from exc
        return replies, link

    def _probe_boundary_prop(self) -> bool:
        """Once per run, both machines paused: read ``timebase-boundary`` and the four commands and
        compare them (run state, clock and icount by value, the link object by its fields).  An
        error reply means an older binary (four commands stay); a reading that differs from the
        four commands is a machine defect and fails the run."""
        new = self._both([BOUNDARY_CMD])
        if any(isinstance(replies[0], TimebaseError) for replies in new.values()):
            self._log("boundary sample: four QMP commands per poll (no timebase-boundary property "
                      "on this binary)")
            return False
        old = self._both(self.SAMPLE_CMDS + [LINK_STATUS_CMD])
        for name in self.clients:
            replies, link = self._split_boundary(name, new[name][0])
            ref = old[name]
            if any(isinstance(item, TimebaseError) for item in ref):
                raise TimebaseError(f"{name}: boundary sample commands failed in the property check: {ref}")
            ref_link = json.loads(ref[3]) if isinstance(ref[3], str) else ref[3]
            # The link counters may move between the two readings (a frame released just before
            # is applied by the paused machine's main loop), so the link object is compared by its
            # fields; run state, clock and icount cannot move while paused and must be equal.
            same = (replies[0]["status"] == ref[0].get("status") and replies[1] == int(ref[1])
                    and replies[2]["icount"] == int(ref[2]["icount"])
                    and isinstance(link, dict) and isinstance(ref_link, dict)
                    and set(link) == set(ref_link))
            if not same:
                raise TimebaseError(f"{name}: timebase-boundary {new[name][0]!r} differs from the "
                                    f"four-command sample {ref!r}")
        self._log("boundary sample: one QMP command per poll (timebase-boundary; first reading checked "
                  "against the four-command sample on both machines)")
        return True

    def _read_boundary(self) -> Tuple[dict, dict]:
        """One round trip: the sample commands plus ``cp-link-status`` of both machines (E9880: as
        the single ``timebase-boundary`` property where both machines have it)."""
        if self.boundary_prop is None:
            self.boundary_prop = self._probe_boundary_prop()
        if self.boundary_prop:
            got, status = {}, {}
            for name, replies in self._both([BOUNDARY_CMD]).items():
                if isinstance(replies[0], TimebaseError):
                    raise replies[0]
                got[name], status[name] = self._split_boundary(name, replies[0])
            return got, status
        got = self._both(self.SAMPLE_CMDS + [LINK_STATUS_CMD])
        status = {}
        for name, replies in got.items():
            raw = replies.pop()
            if isinstance(raw, TimebaseError):
                raise raw
            try:
                status[name] = json.loads(raw) if isinstance(raw, str) else raw
            except ValueError as exc:
                raise TimebaseError(f"{name}: cp-link-status is not JSON: {raw!r}") from exc
        return got, status

    def _add_sample(self, got: dict, epoch: Optional[int]) -> dict:
        values = {}
        for name, replies in got.items():
            status, clock, replay = replies
            for item in (status, clock):
                if isinstance(item, TimebaseError):
                    raise item
            if self.lockstep and status.get("status") != "paused":
                self.errors.append(f"epoch {self.epochs}: {name} is {status.get('status')} "
                                   "at a boundary sample")
            if isinstance(replay, TimebaseError):  # query-replay needs icount; keep the clocks
                self.errors.append(str(replay))
                replay = None
            values[name] = (int(clock), None if replay is None else int(replay["icount"]))
        return self.skew.add(self.epochs if epoch is None else epoch,
                             values["ap"][0], values["cp"][0], values["ap"][1], values["cp"][1])

    def sample_if_due(self, every_s: float = 1.0) -> None:
        """icount mode: a skew sample at most every ``every_s`` host seconds (observer-light)."""
        now = time.monotonic()
        if now - self._last_sample >= every_s:
            self._last_sample = now
            self.sample()

    def next_sample_in(self, every_s: float = 1.0) -> float:
        """Seconds until the next icount-mode sample is due (a select() timeout)."""
        return max(0.0, self._last_sample + every_s - time.monotonic())

    def resume_loaded(self, epoch: int) -> dict:
        """E9413: both machines were started from one pair snapshot (``-loadvm TAG -S``).

        They sit in ``prelaunch`` (or ``paused``) at the saved boundary.  Check that each
        restored ``timebase-epoch`` is ``epoch`` and its clock exactly ``epoch * quantum`` (the
        saved boundary, no warp), then continue the epoch count from there.  Nothing is resumed
        here; :meth:`cont_all` does that once the link endpoints are reconnected.
        """
        if not self.lockstep:
            raise TimebaseError("a pair snapshot is a lockstep feature")
        cmds = [("query-status", None),
                ("qom-get", {"path": "/machine", "property": "timebase-epoch"}),
                ("qom-get", {"path": "/machine", "property": "vclock-ns"})]
        got = self._both(cmds)
        out = {}
        for name, (status, ep, clock) in got.items():
            for item in (status, ep, clock):
                if isinstance(item, TimebaseError):
                    raise item
            if status.get("status") not in ("prelaunch", "paused"):
                raise TimebaseError(f"{name}: loaded machine is {status.get('status')}, not paused")
            if int(ep) != epoch or int(clock) != epoch * self.quantum_ns:
                raise TimebaseError(
                    f"{name}: restored epoch {ep} / clock {clock} ns is not the pair boundary "
                    f"{epoch} / {epoch * self.quantum_ns} ns")
            out[name] = {"status": status.get("status"), "epoch": int(ep), "vclock_ns": int(clock)}
            self.clients[name].take_events("STOP")
        self.epochs = epoch
        self.paused = {"ap": True, "cp": True}
        self.unchecked.clear()
        return out

    def cont_all(self) -> None:
        """Resume both machines (fire-and-forget ``cont``, as at a boundary)."""
        mb = self.machine_barrier
        if mb is not None and not mb.enabled:
            mb.enable(self)
        for name, client in self.clients.items():
            self.paused[name] = False
            client.send_requests([("cont", None)], expect_reply=False)
        self._t_cont = time.perf_counter()

    def advance(self, drain: Callable[[], int], flush: Callable[[], int],
                stop_check: Optional[Callable[[], bool]] = None,
                on_boundary: Optional[Callable[[int], None]] = None) -> bool:
        """One epoch boundary: both machines are paused.

        ``drain()`` reads every link frame already in the sockets (the machines wrote them
        before their STOP) without blocking and returns how many frames are now held;
        ``flush()`` delivers the held frames and returns how many it delivered.  Repeat
        until nothing is held (a released READ_REQ is answered while paused), sync with a
        QMP round trip so each main loop has consumed what we wrote, sample the clocks,
        then send ``cont`` to both without waiting for the replies (they are discarded when
        they arrive).  No step waits on a timer: each ends on data that is there or on a
        reply to a request already sent.

        ``stop_check`` (P3) runs after the boundary's sample, before ``cont``: a true result
        (a harness-level target such as a link event) ends the co-sim at this epoch without
        resuming either machine, and ``advance`` returns True.
        """
        pc = time.perf_counter
        t0 = pc()
        if self._t_cont is not None:
            self.wall["run"] += t0 - self._t_cont
        mb = self.machine_barrier
        if mb is not None and mb.enabled:
            mb.merge(self)   # skipped boundaries -> skew record; epochs = held - 1
        rounds = 0
        polls = 0
        got = None
        while True:
            t = pc()
            held = drain()
            self.wall["drain"] += pc() - t
            if held:
                rounds += 1
                if rounds > MAX_BOUNDARY_ROUNDS:
                    raise TimebaseError(
                        f"boundary {self.epochs + 1}: link traffic did not settle in "
                        f"{MAX_BOUNDARY_ROUNDS} rounds")
                t = pc()
                flush()
                self.wall["flush"] += pc() - t
            if self.delivery is None:
                if not held:
                    break
                t = pc()
                for _ in range(2):  # legacy sync: two main-loop turns, not a delivery proof
                    self._both([("query-status", None)])
                self.wall["sync"] += pc() - t
                continue
            # Delivery barrier: read both endpoints' link counters (with the boundary sample,
            # one round trip).  The boundary is done only when this pass released nothing and
            # every frame released so far is applied by its receiver and every frame a machine
            # sent is in the bridge; otherwise drain and poll again.  Nothing here waits on time.
            t = pc()
            got, status = self._read_boundary()
            lag = delivery_lag(status, self.delivery())
            self.wall["sync" if (held or lag) else "sample"] += pc() - t
            polls += 1
            if not held and not lag:
                break
            got = None
            if polls > MAX_BARRIER_POLLS:
                raise TimebaseError(f"boundary {self.epochs + 1}: link delivery not acknowledged "
                                    f"after {MAX_BARRIER_POLLS} polls: {lag}")
        self.rounds_max = max(self.rounds_max, rounds)
        if polls:
            self.barrier_polls[polls] = self.barrier_polls.get(polls, 0) + 1
        self.epochs += 1
        t = pc()
        row = self._add_sample(got, self.epochs) if got is not None else self.sample(self.epochs)
        self.wall["sample"] += pc() - t
        if mb is not None and mb.enabled:
            mb.check_held(self, row)
        err = boundary_error(self.epochs, self.quantum_ns, row["ap_vclock_ns"], row["cp_vclock_ns"])
        if err:
            self.errors.append(err)
        if on_boundary is not None:   # E9413: the pair snapshot runs here, both machines paused
            on_boundary(self.epochs)
        if stop_check is not None and stop_check():
            return True
        t = pc()
        for name, client in self.clients.items():
            self.paused[name] = False
            client.send_requests([("cont", None)], expect_reply=False)
        self._t_cont = pc()
        self.wall["cont"] += self._t_cont - t
        spent = self._t_cont - t0
        if self.epochs <= 4 or spent > SLOW_BOUNDARY_S or self.epochs % 1000 == 0:
            self._log(f"epoch {self.epochs} boundary: skew {row['skew_ns']} ns, "
                      f"rounds {rounds}, boundary work {spent * 1000:.1f} ms")
        return False

    def summary(self, mode: str) -> dict:
        out = {
            "mode": mode,
            "determinism": describe_mode(mode),
            "quantum_ns": self.quantum_ns if self.lockstep else None,
            "epochs": self.epochs,
            "boundary_rounds_max": self.rounds_max,
            "delivery_barrier": self.delivery is not None,
            "boundary_sample": ("timebase-boundary" if self.boundary_prop else "four-commands"),
            "barrier_polls": {str(k): v for k, v in sorted(self.barrier_polls.items())},
            "errors": list(self.errors) + [
                f"{n}: deferred QMP error {e}" for n, c in self.clients.items()
                for e in c.deferred_errors],
            "wall_s": {k: round(v, 4) for k, v in self.wall.items()},
            "qmp_deferred_errors": {"ap": list(self.ap.deferred_errors),
                                    "cp": list(self.cp.deferred_errors)},
        }
        if self.read_verdicts:
            out["runctl"] = {"verdicts_read": True, "mid_quantum_stops": self.mid_quantum_stops,
                             "terminal_machine": (self.terminal or {}).get("machine")}
        if self.machine_barrier is not None:
            out["machine_barrier"] = self.machine_barrier.summary()
        if self.quit_outcomes is not None:
            out["quit_outcomes"] = dict(self.quit_outcomes)
        out.update(self.skew.summary())
        return out

