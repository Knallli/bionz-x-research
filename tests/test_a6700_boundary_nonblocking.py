"""M1: the lockstep boundary never waits on a timeout (no QEMU, socket pairs only).

Covers the non-blocking link intake (``FrameReader`` and ``BridgeSession._drain_links``) and the
QMP client pieces the boundary relies on (pipelined batch, fire-and-forget ``cont``, a STOP that
is already buffered behind a reply).
"""

import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tools.research import a6700_link as link
from tools.research import a6700_link_harness as harness
from tools.research import a6700_timebase as tb
from tests.test_a6700_timebase import FakeMachine


POSIX_SOCKETS = hasattr(socket, "AF_UNIX") and hasattr(socket, "MSG_DONTWAIT")
needs_posix_sockets = unittest.skipUnless(
    POSIX_SOCKETS,
    "needs AF_UNIX sockets and MSG_DONTWAIT; the a6700 runners run under WSL on Windows",
)


def _doorbell_bytes(sequence: int) -> bytes:
    return link.encode_frame(link.Doorbell(0, link.DoorbellKind.EDGE, 1), sequence)


@needs_posix_sockets
class FrameReaderTests(unittest.TestCase):
    def setUp(self):
        self.a, self.b = socket.socketpair()
        self.reader = harness.FrameReader(self.a)
        self.reader.streaming = True

    def tearDown(self):
        self.a.close()
        self.b.close()

    def test_empty_socket_is_eagain_not_a_wait(self):
        start = time.monotonic()
        self.assertEqual(self.reader.fill(), 0)
        self.assertFalse(self.reader.next_frame())
        self.assertLess(time.monotonic() - start, 0.5)
        self.assertFalse(self.reader.eof)

    def test_a_blocking_socket_with_a_timeout_set_is_still_polled_without_waiting(self):
        self.a.settimeout(None)  # the harness resets the handshake timeout to this
        start = time.monotonic()
        self.reader.fill()
        self.assertLess(time.monotonic() - start, 0.5)

    def test_partial_frame_waits_in_the_buffer_until_the_rest_arrives(self):
        frame = _doorbell_bytes(1)
        self.b.sendall(frame[:10])  # not even a whole header
        self.reader.fill()
        self.assertFalse(self.reader.next_frame())
        self.b.sendall(frame[10:link.HEADER_SIZE + 1])  # header and one payload byte
        self.reader.fill()
        self.assertFalse(self.reader.next_frame())
        self.assertGreater(self.reader.partial, 0)
        self.b.sendall(frame[link.HEADER_SIZE + 1:])
        self.reader.fill()
        self.assertTrue(self.reader.next_frame())
        self.assertEqual(self.reader.partial, 0)

    def test_two_frames_in_one_read_come_out_one_at_a_time(self):
        self.b.sendall(_doorbell_bytes(1) + _doorbell_bytes(2))
        self.reader.fill()
        self.assertTrue(self.reader.next_frame())
        self.assertEqual(len(self.reader.staged), len(_doorbell_bytes(1)))
        self.assertTrue(self.reader.next_frame())
        self.assertFalse(self.reader.next_frame())

    def test_an_absurd_payload_length_is_staged_as_a_header_for_the_peer_to_refuse(self):
        header = link._HEADER.pack(link.MAGIC, link.VERSION, int(link.FrameType.DOORBELL), 0,
                                   link.HEADER_SIZE, 1, link.MAX_PAYLOAD + 1)
        self.b.sendall(header)
        self.reader.fill()
        self.assertTrue(self.reader.next_frame())
        self.assertEqual(len(self.reader.staged), link.HEADER_SIZE)

    def test_eof_is_reported_and_a_partial_frame_stays_visible(self):
        self.b.sendall(_doorbell_bytes(1)[:12])
        self.b.close()
        self.reader.fill()
        self.assertTrue(self.reader.eof)
        self.assertEqual(self.reader.partial, 12)


@needs_posix_sockets
class BridgeDrainTests(unittest.TestCase):
    """A real BridgeSession over socket pairs, lockstep, handshake done by two peers."""

    def setUp(self):
        self.ap_bridge, self.ap_remote = socket.socketpair()
        self.cp_bridge, self.cp_remote = socket.socketpair()
        self.ap_machine = link.Peer(self.ap_remote, link.Role.AP, name="ap-machine")
        self.cp_machine = link.Peer(self.cp_remote, link.Role.CP, name="cp-machine")
        self.ap_machine.send_hello()
        self.cp_machine.send_hello()
        clock = tb.LockstepClock(FakeMachine(1000, 1), FakeMachine(1000, 1), 1000)
        self.bridge = harness.BridgeSession(self.ap_bridge, self.cp_bridge,
                                            time.monotonic() + 30, lambda m: None, clock)
        self.assertTrue(self.bridge._handshake())
        self.ap_machine.recv_hello()
        self.cp_machine.recv_hello()
        self.bridge._socks = {self.ap_bridge: ("ap", self.bridge.ap),
                              self.cp_bridge: ("cp", self.bridge.cp)}

    def tearDown(self):
        for s in (self.ap_bridge, self.cp_bridge, self.ap_remote, self.cp_remote):
            s.close()

    def test_drain_returns_at_eagain_with_a_partial_frame_and_finishes_it_later(self):
        frame = _doorbell_bytes(1)
        self.ap_remote.sendall(frame[:18])
        start = time.monotonic()
        self.assertEqual(self.bridge._drain_links(), 0)  # nothing complete: not a wait
        self.assertLess(time.monotonic() - start, 0.5)
        self.assertEqual(self.bridge.partial_max, 18)
        self.ap_remote.sendall(frame[18:])
        self.assertEqual(self.bridge._drain_links(), 1)  # held for the CP, not yet delivered
        self.assertEqual(self.bridge.deferred["cp"].held, 1)

    def test_drain_takes_every_complete_frame_of_both_machines(self):
        self.ap_remote.sendall(_doorbell_bytes(1) + _doorbell_bytes(2))
        self.cp_remote.sendall(_doorbell_bytes(1))
        self.assertEqual(self.bridge._drain_links(), 3)
        self.assertEqual(self.bridge.deferred["cp"].held, 2)
        self.assertEqual(self.bridge.deferred["ap"].held, 1)
        self.assertEqual(self.bridge._flush_held(), 3)

    def test_a_machine_exit_at_a_frame_boundary_ends_the_boundary_cleanly(self):
        self.cp_remote.close()
        with self.assertRaises(tb.TimebaseError):
            self.bridge._drain_links()
        self.assertIn("QEMU exit", self.bridge.summary["closed_by"]["cp"])

    def test_a_machine_exit_inside_a_frame_is_an_error_not_a_hang(self):
        self.ap_remote.sendall(_doorbell_bytes(1)[:9])
        self.ap_remote.close()
        with self.assertRaises(tb.TimebaseError):
            self.bridge._drain_links()
        self.assertIn("inside a frame", self.bridge.summary["error"])


class QmpFixture:
    """A scripted QMP server on a unix socket: one reply packet per request line."""

    def __init__(self, script):
        self.dir = tempfile.mkdtemp(prefix="qn")
        self.path = Path(self.dir) / "q.sock"
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(str(self.path))
        self.srv.listen(1)
        self.script = script
        self.release = threading.Event()
        self.requests = []
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def serve(self):
        conn, _ = self.srv.accept()
        f = conn.makefile("rwb")
        f.write(b'{"QMP": {"version": {}}}\n')
        f.flush()
        f.readline()  # qmp_capabilities
        f.write(b'{"return": {}}\n')
        f.flush()
        for packet in self.script:
            line = f.readline()
            self.requests.append(json.loads(line))
            f.write(packet)
            f.flush()
        self.release.wait(10)  # keep the connection open: EOF would be a QEMU exit
        conn.close()

    def client(self):
        q = tb.QmpClient(self.path, "fx")
        q.connect(time.monotonic() + 5)
        return q

    def close(self):
        self.release.set()
        self.thread.join(2)
        self.srv.close()


def _line(obj) -> bytes:
    return (json.dumps(obj) + "\n").encode()


@needs_posix_sockets
class QmpBoundaryTests(unittest.TestCase):
    def test_pipelined_batch_reads_every_reply_even_when_one_is_an_error(self):
        fx = QmpFixture([_line({"return": {"status": "paused"}}),
                         _line({"error": {"desc": "no icount"}}),
                         _line({"return": 7}), _line({"return": {"after": 1}})])
        q = fx.client()
        q.send_requests([("a", None), ("b", None), ("c", None)])
        out = q.gather(3)
        self.assertEqual(out[0], {"status": "paused"})
        self.assertIsInstance(out[1], tb.TimebaseError)
        self.assertEqual(out[2], 7)
        self.assertEqual(q.command("next"), {"after": 1})  # the stream is still in sync
        fx.close()

    def test_fire_and_forget_reply_is_discarded_and_errors_are_kept(self):
        fx = QmpFixture([_line({"error": {"desc": "cont failed"}}), _line({"return": 5})])
        q = fx.client()
        q.send_requests([("cont", None)], expect_reply=False)
        self.assertEqual(q.pending_replies, 1)
        self.assertEqual(q.command("query"), 5)  # reads past the pending reply
        self.assertEqual(q.pending_replies, 0)
        self.assertEqual(len(q.deferred_errors), 1)
        fx.close()

    def test_a_stop_buffered_behind_a_reply_is_seen_without_a_readable_socket(self):
        fx = QmpFixture([_line({"return": {}}) + _line({"event": "STOP"})])
        q = fx.client()
        self.assertEqual(q.command("cont"), {})
        time.sleep(0.2)  # the STOP packet is in the OS buffer or already in ``q.buf``
        q.pump()
        self.assertEqual(q.take_events("STOP"), 1)
        fx.close()

    def test_poll_marks_a_machine_paused_from_a_buffered_stop(self):
        fx = QmpFixture([_line({"return": {}}) + _line({"event": "STOP"})])
        q = fx.client()
        other = FakeMachine(0, 0)
        clock = tb.LockstepClock(q, other, 1000)
        q.command("anything")
        time.sleep(0.2)
        clock.poll()
        self.assertTrue(clock.paused["ap"])
        fx.close()


class ScriptedMachine:
    """A QMP server that behaves like a lockstep machine: it stops at every quantum on ``cont``.

    ``mid_stop`` = the step (1-based) at which the machine stops *inside* the quantum with a final
    runctl verdict (``verdict``), like a runctl stop; every other step stops at ``step * quantum``.
    ``begin()`` starts the first quantum (after the harness connected).
    """

    def __init__(self, quantum=1000, mid_stop=None, verdict=None, delay=0.01):
        self.dir = tempfile.mkdtemp(prefix="sm")
        self.path = Path(self.dir) / "q.sock"
        self.srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.srv.bind(str(self.path))
        self.srv.listen(1)
        self.q, self.delay, self.mid_stop = quantum, delay, mid_stop
        self.verdict = json.dumps(verdict) if verdict else None
        self.v, self.step, self.paused, self.final = 0, 0, False, False
        self.cmds = []
        self.conn = None
        self.lock = threading.Lock()
        self.thread = threading.Thread(target=self.serve, daemon=True)
        self.thread.start()

    def _send(self, obj):
        self.conn.sendall(json.dumps(obj).encode() + b"\n")

    def begin(self):
        threading.Timer(self.delay, self._quantum).start()

    def _quantum(self):
        with self.lock:
            if self.conn is None:
                return
            self.step += 1
            if self.mid_stop == self.step:
                self.v, self.final = (self.step - 1) * self.q + self.q // 2, True
            else:
                self.v = self.step * self.q
            self.paused = True
            try:
                self._send({"event": "STOP"})
            except OSError:
                pass

    def serve(self):
        conn, _ = self.srv.accept()
        self.conn = conn
        conn.sendall(b'{"QMP": {"version": {}}}\n')
        f = conn.makefile("rb")
        for line in f:
            req = json.loads(line)
            name, args = req["execute"], req.get("arguments") or {}
            self.cmds.append(name)
            with self.lock:
                if name == "query-status":
                    ret = {"status": "paused" if self.paused else "running"}
                elif name == "qom-get" and args.get("property") == "vclock-ns":
                    ret = self.v
                elif name == "qom-get":  # runctl-verdict
                    ret = self.verdict if (self.final and self.verdict) else '{"verdict":"running"}'
                elif name == "query-replay":
                    ret = {"icount": self.v // 2}
                else:
                    ret = {}
                self._send({"return": ret})
            if name == "cont":
                self.paused = False
                self.begin()
            if name == "quit":
                break
        conn.close()

    def close(self):
        self.srv.close()


FAULT_AT_2500 = {"verdict": "fault", "end_guest_ns": 2500, "end_icount": 1250,
                 "event": {"name": "cp_fault", "kind": "fault", "guest_ns": 2500, "icount": 1250,
                           "vcpu": 0, "pc": "0x44c536"}}


@needs_posix_sockets
class RunctlRelayTests(unittest.TestCase):
    """P3: the relay reads runctl-verdict on STOP, a mid-quantum stop is not an epoch."""

    def run_cosim(self, ap_kw, cp_kw=None, targets=()):
        ap, cp = ScriptedMachine(**ap_kw), ScriptedMachine(**(cp_kw or {}))
        self.addCleanup(ap.close)
        self.addCleanup(cp.close)
        socks = [socket.socketpair(), socket.socketpair()]
        (ap_bridge, ap_remote), (cp_bridge, cp_remote) = socks
        self.addCleanup(lambda: [x.close() for pair in socks for x in pair])
        link.Peer(ap_remote, link.Role.AP, name="ap").send_hello()
        link.Peer(cp_remote, link.Role.CP, name="cp").send_hello()
        clock = tb.LockstepClock(tb.QmpClient(ap.path, "ap"), tb.QmpClient(cp.path, "cp"), 1000)
        clock.read_verdicts = True
        clock.connect(time.monotonic() + 5)
        cross = harness.CrossEvents(targets)
        bridge = harness.BridgeSession(ap_bridge, cp_bridge, time.monotonic() + 20,
                                       lambda m: None, clock, cross)
        self.assertTrue(bridge._handshake())
        ap.begin()
        cp.begin()
        bridge._relay()
        clock.quit_all()
        for m in (ap, cp):
            m.thread.join(2)
        return clock, bridge, ap, cp

    def test_a_runctl_stop_mid_quantum_is_not_counted_as_an_epoch(self):
        clock, bridge, ap, cp = self.run_cosim({"mid_stop": 3, "verdict": FAULT_AT_2500})
        self.assertEqual(clock.epochs, 2)  # boundaries 1000 and 2000 only
        self.assertEqual(clock.terminal["machine"], "ap")
        self.assertEqual(clock.terminal["verdict"]["verdict"], "fault")
        self.assertTrue(clock.terminal["mid_quantum"])
        self.assertEqual(clock.mid_quantum_stops, 1)
        self.assertEqual(bridge.summary["closed_by"]["runctl"], "terminal runctl verdict")
        self.assertEqual(clock.errors, [])
        self.assertEqual(ap.cmds.count("cont"), 2)  # never resumed after the verdict
        self.assertIn("quit", ap.cmds)
        self.assertIn("quit", cp.cmds)

    def test_two_runs_end_with_the_same_verdict_event_and_epoch(self):
        def key():
            clock, bridge, _, _ = self.run_cosim({"mid_stop": 3, "verdict": FAULT_AT_2500})
            t = clock.terminal
            return (t["machine"], t["verdict"]["verdict"], t["verdict"]["event"]["name"],
                    t["verdict"]["event"]["guest_ns"], t["epoch"], clock.skew.summary()["trace_sha256"])
        self.assertEqual(key(), key())

    def test_first_terminal_verdict_is_the_earlier_guest_event(self):
        both = {"verdict": "reached", "end_guest_ns": 2100, "end_icount": 1,
                "event": {"name": "ap_g", "kind": "target", "guest_ns": 2100, "icount": 1,
                          "vcpu": 0, "pc": "0x1"}}
        clock, _, _, _ = self.run_cosim({"mid_stop": 3, "verdict": FAULT_AT_2500},
                                        {"mid_stop": 3, "verdict": both})
        self.assertEqual(clock.terminal["machine"], "cp")  # event at 2100 ns precedes 2500 ns
        self.assertEqual(set(clock.terminal["all"]), {"ap", "cp"})


class CrossEventBoundaryTests(unittest.TestCase):
    def test_a_cross_target_ends_the_run_at_its_epoch_without_resuming(self):
        ap, cp = FakeMachine(1000, 1), FakeMachine(1000, 1)
        clock = tb.LockstepClock(ap, cp, 1000)
        clock.paused = {"ap": True, "cp": True}
        a, b = socket.socketpair()
        c, d = socket.socketpair()
        self.addCleanup(lambda: [x.close() for x in (a, b, c, d)])
        bridge = harness.BridgeSession(a, c, time.monotonic() + 5, lambda m: None, clock,
                                       harness.CrossEvents(["link-first-ap-publish"]))
        bridge.router.counters["writes"]["ap->cp"] = 1
        bridge._socks = {}
        self.assertTrue(clock.advance(lambda: 0, lambda: 0, bridge._cross_stop))
        self.assertEqual(clock.epochs, 1)
        self.assertNotIn("cont", ap.cmds)
        hit = bridge.cross.target_hit
        self.assertEqual((hit["name"], hit["epoch"], hit["guest_ns"]),
                         ("link-first-ap-publish", 1, 1000))


if __name__ == "__main__":
    unittest.main()
