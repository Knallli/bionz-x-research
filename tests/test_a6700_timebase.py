"""Focused tests for the M1 co-sim time base (no QEMU)."""

import json
import socket
import tempfile
import threading
import unittest
from pathlib import Path

from tools.research import a6700_link_harness as harness
from tools.research import a6700_timebase as tb


class FakeMachine:
    """Stands in for QmpClient: a machine whose clock is frozen while paused."""

    def __init__(self, vclock, icount):
        self.v, self.i, self.cmds, self.events = vclock, icount, [], []

    def status(self):
        return "paused"

    def vclock_ns(self):
        return self.v

    def icount(self):
        return self.i

    def command(self, name, args=None):
        self.cmds.append(name)

    def take_events(self, name):
        return 0


class SkewRecorderTest(unittest.TestCase):
    def test_digest_is_run_comparable_and_sensitive(self):
        def build(last_icount):
            r = tb.SkewRecorder()
            r.add(1, 1000, 1000, 5, 7)
            r.add(2, 2000, 2000, 9, last_icount)
            return r.summary()
        self.assertEqual(build(11)["trace_sha256"], build(11)["trace_sha256"])
        self.assertNotEqual(build(11)["trace_sha256"], build(12)["trace_sha256"])

    def test_skew_extremes_and_bounded_trace(self):
        r = tb.SkewRecorder()
        for k in range(tb.TRACE_KEEP * 3):
            r.add(k, 100 * k + (k % 5), 100 * k)
        s = r.summary()
        self.assertEqual(s["skew_ns"]["min"], 0)
        self.assertEqual(s["skew_ns"]["max"], 4)
        self.assertLessEqual(len(s["trace"]), tb.TRACE_KEEP)
        self.assertEqual(s["trace"][-1]["epoch"], tb.TRACE_KEEP * 3 - 1)


class BoundaryTest(unittest.TestCase):
    def _clock(self, ap_v=1000, cp_v=1000):
        ap, cp = FakeMachine(ap_v, 10), FakeMachine(cp_v, 20)
        clock = tb.LockstepClock(ap, cp, 1000)
        clock.paused = {"ap": True, "cp": True}
        return clock, ap, cp

    def test_held_frames_settle_then_both_resume(self):
        clock, ap, cp = self._clock()
        held = [2, 1, 0]          # a released READ_REQ is answered, then nothing is left
        flushed = []
        clock.advance(lambda: held.pop(0), lambda: flushed.append(1) or 1)
        self.assertEqual(len(flushed), 2)
        self.assertEqual((ap.cmds[-1], cp.cmds[-1]), ("cont", "cont"))
        self.assertFalse(any(clock.paused.values()))
        self.assertEqual(clock.summary("lockstep")["errors"], [])

    def test_nonzero_skew_is_an_error_not_hidden(self):
        clock, _, _ = self._clock(ap_v=1000, cp_v=1500)
        clock.advance(lambda: 0, lambda: 0)
        self.assertTrue(clock.summary("lockstep")["errors"])

    def test_ping_pong_is_bounded(self):
        clock, _, _ = self._clock()
        with self.assertRaises(tb.TimebaseError):
            clock.advance(lambda: 1, lambda: 1)


class QmpClientTest(unittest.TestCase):
    def test_greeting_events_and_error(self):
        d = tempfile.mkdtemp(prefix="qm")
        path = Path(d) / "q.sock"
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(path))
        srv.listen(1)

        def serve():
            c, _ = srv.accept()
            f = c.makefile("rwb")
            f.write(b'{"QMP": {"version": {}}}\n'); f.flush()
            for replies in ([{"return": {}}], [{"event": "STOP"}, {"return": {"icount": 42}}],
                            [{"error": {"desc": "no"}}]):
                f.readline()
                for reply in replies:
                    f.write((json.dumps(reply) + "\n").encode())
                f.flush()
            c.close()

        th = threading.Thread(target=serve, daemon=True)
        th.start()
        import time
        q = tb.QmpClient(path)
        q.connect(time.monotonic() + 5)
        self.assertEqual(q.command("query-replay"), {"icount": 42})  # STOP queued meanwhile
        self.assertEqual(q.take_events("STOP"), 1)
        with self.assertRaises(tb.TimebaseError):
            q.command("bad")
        th.join(2)
        srv.close()


class PlanTest(unittest.TestCase):
    def _plan(self, **kw):
        d = Path(tempfile.mkdtemp(prefix="hp")) / "h"
        return harness.build_plan(d, side=kw.pop("side", "both"), dry_run=True, **kw)

    def test_default_is_unchanged_host_time(self):
        plan = self._plan()
        self.assertNotIn("--icount", plan.cp.runner_command)
        self.assertIsNone(plan.cp.qmp_path)

    def test_lockstep_wires_both_machines(self):
        plan = self._plan(timebase="lockstep", quantum_ns=500000)
        self.assertIn("--icount", plan.cp.runner_command)
        self.assertIn("--timebase-quantum-ns", plan.cp.runner_command)
        self.assertTrue(any("timebase-quantum-ns=500000" in a for a in plan.ap.runner_command))
        self.assertIn("-icount", plan.cp.qemu_command)
        self.assertTrue(plan.ap.qmp_path and plan.cp.qmp_path)

    def test_lockstep_needs_both_sides(self):
        with self.assertRaises(harness.HarnessError):
            self._plan(side="cp", timebase="lockstep")


if __name__ == "__main__":
    unittest.main()
