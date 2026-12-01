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
              at every boundary by construction (and checked, not assumed).

Everything here is host tooling: no camera, no firmware write.  QMP is used only through
``qom-get``, ``query-replay``, ``query-status`` and ``cont`` on a Unix socket the harness
created.  [I] Reading ``vclock-ns`` does not perturb the guest; lockstep pauses it on purpose.
[U] No two-run comparison exists yet (needs a QEMU slot).
"""

from __future__ import annotations

import hashlib
import json
import select
import socket
import time
from typing import Callable, Optional

__all__ = [
    "ICOUNT_SPEC", "MODES", "DEFAULT_QUANTUM_NS", "MAX_BOUNDARY_ROUNDS",
    "TimebaseError", "QmpClosed", "QmpClient", "DeferredEndpoint", "SkewRecorder", "LockstepClock",
    "describe_mode",
]

#: The AP icount spec (a6700_run.build_qemu_cmd); the CP uses the same text so the
#: instruction-to-time mapping (2 ns per instruction) is identical on both machines.
ICOUNT_SPEC = "shift=1,sleep=off"

MODES = ("host", "icount", "lockstep")

#: Default barrier quantum: 1 ms of guest time.  A frame is delivered at the next boundary,
#: so a one-way link latency is 0..quantum and a READ_REQ/READ_RESP pair settles inside one
#: boundary (see ``LockstepClock.advance``).
DEFAULT_QUANTUM_NS = 1_000_000

#: A boundary re-delivers held frames until none is left (a READ_REQ released at a boundary
#: is answered while the machines are paused).  Bound so a ping-pong cannot hang the run.
MAX_BOUNDARY_ROUNDS = 64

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

    def pump(self) -> None:
        """Move every message already readable into ``events`` (no blocking)."""
        while self._recv_some(0.0):
            pass
        while (msg := self._pop_message()) is not None:
            if "event" in msg:
                self.events.append(msg)

    def command(self, name: str, args: Optional[dict] = None,
                deadline: Optional[float] = None, timeout_s: float = 10.0):
        """Run one command; events that arrive meanwhile are queued, errors raise."""
        end = deadline if deadline is not None else time.monotonic() + timeout_s
        req = {"execute": name}
        if args:
            req["arguments"] = args
        self.sock.sendall(json.dumps(req).encode() + b"\n")
        while True:
            msg = self._read_message(end)
            if "event" in msg:
                self.events.append(msg)
                continue
            if "error" in msg:
                raise TimebaseError(f"{self.name}: QMP {name} failed: {msg['error']}")
            if "return" in msg:
                return msg["return"]

    def take_events(self, name: str) -> int:
        """Drop and count queued events called ``name``."""
        hits = [e for e in self.events if e.get("event") == name]
        self.events = [e for e in self.events if e.get("event") != name]
        return len(hits)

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

    def add(self, epoch: int, ap_ns: int, cp_ns: int,
            ap_icount: Optional[int] = None, cp_icount: Optional[int] = None) -> dict:
        skew = ap_ns - cp_ns
        row = {"epoch": epoch, "ap_vclock_ns": ap_ns, "cp_vclock_ns": cp_ns,
               "skew_ns": skew, "ap_icount": ap_icount, "cp_icount": cp_icount}
        self._digest.update((json.dumps(row, sort_keys=True) + "\n").encode())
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


class LockstepClock:
    """Boundary driver for two QMP-attached machines (lockstep) or a sampler (icount)."""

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

    @property
    def clients(self) -> dict:
        return {"ap": self.ap, "cp": self.cp}

    def connect(self, deadline: float) -> None:
        for client in (self.ap, self.cp):
            client.connect(deadline)
        # A boundary may have passed before we connected (its STOP event is gone).
        for name, client in self.clients.items():
            self.paused[name] = client.status() == "paused"

    def close(self) -> None:
        self.ap.close()
        self.cp.close()

    def pump(self, name: str) -> None:
        client = self.clients[name]
        client.pump()
        if client.take_events("STOP"):
            self.paused[name] = True

    def both_paused(self) -> bool:
        for name, client in self.clients.items():  # STOP queued by an earlier command()
            if client.take_events("STOP"):
                self.paused[name] = True
        return self.lockstep and all(self.paused.values())

    def sample(self, epoch: Optional[int] = None) -> dict:
        """Read both clocks back to back (the machines are paused in lockstep)."""
        ap_ns, cp_ns = self.ap.vclock_ns(), self.cp.vclock_ns()
        ap_ic = cp_ic = None
        try:
            ap_ic, cp_ic = self.ap.icount(), self.cp.icount()
        except TimebaseError as exc:  # query-replay needs icount; keep the clocks anyway
            self.errors.append(str(exc))
        return self.skew.add(self.epochs if epoch is None else epoch, ap_ns, cp_ns,
                             ap_ic, cp_ic)

    def sample_if_due(self, every_s: float = 1.0) -> None:
        """icount mode: a skew sample at most every ``every_s`` host seconds (observer-light)."""
        now = time.monotonic()
        if now - self._last_sample >= every_s:
            self._last_sample = now
            self.sample()

    def advance(self, drain: Callable[[], int], flush: Callable[[], int]) -> None:
        """One epoch boundary: both machines are paused.

        ``drain()`` reads every link frame already in the sockets (the machines wrote them
        before their STOP) and returns how many frames are now held; ``flush()`` delivers
        the held frames and returns how many it delivered.  Repeat until nothing is held
        (a released READ_REQ is answered while paused), sync with a QMP round trip so each
        main loop has consumed what was written, sample the clocks, then ``cont`` both.
        """
        rounds = 0
        while True:
            held = drain()
            if not held:
                break
            rounds += 1
            if rounds > MAX_BOUNDARY_ROUNDS:
                raise TimebaseError(
                    f"boundary {self.epochs + 1}: link traffic did not settle in "
                    f"{MAX_BOUNDARY_ROUNDS} rounds")
            flush()
            for client in (self.ap, self.cp):  # main loop has consumed what we wrote
                client.status()
                client.status()
        self.rounds_max = max(self.rounds_max, rounds)
        self.epochs += 1
        row = self.sample(self.epochs)
        if row["skew_ns"] != 0:
            self.errors.append(f"epoch {self.epochs}: skew {row['skew_ns']} ns (expected 0)")
        for name, client in self.clients.items():
            self.paused[name] = False
            client.command("cont")

    def summary(self, mode: str) -> dict:
        out = {
            "mode": mode,
            "determinism": describe_mode(mode),
            "quantum_ns": self.quantum_ns if self.lockstep else None,
            "epochs": self.epochs,
            "boundary_rounds_max": self.rounds_max,
            "errors": list(self.errors),
        }
        out.update(self.skew.summary())
        return out

