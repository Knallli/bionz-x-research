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

    def __init__(self, vclock, icount, state="paused"):
        self.v, self.i, self.state = vclock, icount, state
        self.cmds, self.events, self.replies = [], [], []
        self.pending_replies = 0
        self.deferred_errors = []

    def status(self):
        return self.state

    def command(self, name, args=None):
        self.cmds.append(name)

    def send_requests(self, cmds, expect_reply=True):
        for name, args in cmds:
            self.cmds.append(name)
            if not expect_reply:
                self.pending_replies += 1
                continue
            if name == "query-status":
                self.replies.append({"status": self.state, "running": False})
            elif name == "qom-get":
                self.replies.append(self.v)
            elif name == "query-replay":
                self.replies.append({"icount": self.i})
            else:
                self.replies.append({})

    def gather(self, count, timeout_s=0):
        out, self.replies = self.replies[:count], self.replies[count:]
        return out

    def pump(self):
        pass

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
        self.assertEqual((ap.pending_replies, cp.pending_replies), (1, 1))  # cont: no wait
        self.assertFalse(any(clock.paused.values()))
        self.assertEqual(clock.summary("lockstep")["errors"], [])

    def test_nonzero_skew_is_an_error_not_hidden(self):
        clock, _, _ = self._clock(ap_v=1000, cp_v=1500)
        clock.advance(lambda: 0, lambda: 0)
        self.assertTrue(clock.summary("lockstep")["errors"])

    def test_one_instruction_overshoot_is_the_clock_arithmetic_not_an_error(self):
        # F-161: shift=1 -> 2 ns per instruction; an odd clock offset stops 1 ns after the boundary.
        self.assertEqual((tb.ICOUNT_SHIFT, tb.BOUNDARY_OVERSHOOT_NS), (1, 1))
        clock, _, _ = self._clock(ap_v=1000, cp_v=1001)
        clock.advance(lambda: 0, lambda: 0)
        self.assertEqual(clock.summary("lockstep")["errors"], [])
        self.assertEqual(clock.summary("lockstep")["skew_ns"]["min"], -1)

    def test_boundary_error_bounds(self):
        ok = tb.boundary_error
        self.assertIsNone(ok(80035, 1_000_000, 80035_000_000, 80035_000_000))
        self.assertIsNone(ok(80035, 1_000_000, 80035_000_001, 80035_000_001))
        self.assertIsNone(ok(80035, 1_000_000, 80035_000_000, 80035_000_001))
        self.assertIn("cp +2 ns", ok(80035, 1_000_000, 80035_000_000, 80035_000_002))   # more than one instruction
        self.assertIn("ap -1 ns", ok(80035, 1_000_000, 80034_999_999, 80035_000_000))   # early stop is never ok
        self.assertIn("ap -1 ns", ok(80035, 1_000_000, 80034_999_999, 80034_999_999))   # equal skew does not hide it

    def test_a_machine_that_is_not_paused_at_the_sample_is_an_error(self):
        clock, ap, _ = self._clock()
        ap.state = "running"
        clock.advance(lambda: 0, lambda: 0)
        self.assertTrue(any("ap is running" in e for e in clock.summary("lockstep")["errors"]))

    def test_boundary_work_is_accounted_per_phase(self):
        clock, _, _ = self._clock()
        clock.advance(lambda: 0, lambda: 0)
        wall = clock.summary("lockstep")["wall_s"]
        self.assertEqual(set(wall), {"run", "drain", "flush", "sync", "sample", "cont"})

    def test_ping_pong_is_bounded(self):
        clock, _, _ = self._clock()
        with self.assertRaises(tb.TimebaseError):
            clock.advance(lambda: 1, lambda: 1)


class VerdictMachine(FakeMachine):
    """FakeMachine that answers ``qom-get runctl-verdict`` and reports one STOP once."""

    def __init__(self, vclock, icount, verdict=None, stops=0):
        super().__init__(vclock, icount)
        self.verdict, self.stops = verdict, stops

    def send_requests(self, cmds, expect_reply=True):
        for name, args in cmds:
            if name == "qom-get" and (args or {}).get("property") == "runctl-verdict":
                self.cmds.append(name)
                self.replies.append(json.dumps(self.verdict) if self.verdict else '{"verdict":"running"}')
            else:
                super().send_requests([(name, args)], expect_reply)

    def take_events(self, name):
        n, self.stops = self.stops, 0
        return n


class ResolveStopsTest(unittest.TestCase):
    FINAL = {"verdict": "reached", "end_guest_ns": 1500, "end_icount": 750,
             "event": {"name": "G7", "kind": "target", "guest_ns": 1500, "icount": 750,
                       "vcpu": 0, "pc": "0x10"}}

    def _clock(self, ap, cp, read=True):
        clock = tb.LockstepClock(ap, cp, 1000)
        clock.read_verdicts = read
        return clock

    def test_a_running_verdict_is_a_boundary(self):
        clock = self._clock(VerdictMachine(1000, 1, stops=1), VerdictMachine(1000, 1, stops=1))
        clock.poll()
        self.assertTrue(clock.both_paused())
        self.assertIsNone(clock.resolve_stops())
        self.assertFalse(clock.unchecked)

    def test_a_final_verdict_off_the_quantum_grid_is_mid_quantum_and_resume_is_not_sent(self):
        ap, cp = VerdictMachine(1500, 1, self.FINAL, stops=1), VerdictMachine(2000, 1, stops=1)
        clock = self._clock(ap, cp)
        clock.poll()
        term = clock.resolve_stops()
        self.assertEqual((term["machine"], term["mid_quantum"], clock.epochs), ("ap", True, 0))
        clock.quit_all()
        self.assertEqual((ap.cmds[-1], cp.cmds[-1]), ("quit", "quit"))
        self.assertNotIn("cont", ap.cmds + cp.cmds)

    def test_verdicts_are_not_read_without_runctl(self):
        ap, cp = VerdictMachine(1000, 1, self.FINAL, stops=1), VerdictMachine(1000, 1, stops=1)
        clock = self._clock(ap, cp, read=False)
        clock.poll()
        self.assertIsNone(clock.resolve_stops())
        self.assertNotIn("qom-get", ap.cmds)


class QmpClientTest(unittest.TestCase):
    @unittest.skipUnless(hasattr(socket, "AF_UNIX"), "needs AF_UNIX sockets; the a6700 runners run under WSL on Windows")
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

    def test_runctl_flags_reach_both_runners_and_cross_events_stay_in_the_harness(self):
        plan = self._plan(timebase="lockstep", runctl=True, budget_s=2, until=["G7,link-first-cp-read-req"],
                          cp_until=["cpg"], fault_on=["gx"])
        for side in (plan.ap, plan.cp):
            self.assertIn("--qmp-external", side.runner_command)
            self.assertIn("--budget", side.runner_command)
        self.assertEqual(plan.ap.runner_command[plan.ap.runner_command.index("--until") + 1], "G7")
        self.assertEqual(plan.cp.runner_command[plan.cp.runner_command.index("--until") + 1], "G7,cpg")
        self.assertEqual(plan.runctl["cross_targets"], ["link-first-cp-read-req"])
        # v1 (--legacy) and host mode: no runctl flags at all
        self.assertNotIn("--qmp-external", self._plan(timebase="lockstep").ap.runner_command)
        self.assertNotIn("--qmp-external", self._plan(runctl=True).ap.runner_command)

    def test_event_flags_without_runctl_mode_or_with_an_unknown_link_event_are_refused(self):
        with self.assertRaises(harness.HarnessError):
            self._plan(runctl=True, budget_s=1)  # host mode: no QMP
        with self.assertRaises(harness.HarnessError):
            self._plan(timebase="lockstep", runctl=True, until=["link-nope"])

    def test_lockstep_needs_both_sides(self):
        with self.assertRaises(harness.HarnessError):
            self._plan(side="cp", timebase="lockstep")


if __name__ == "__main__":
    unittest.main()


class DeliveryBarrierTests(unittest.TestCase):
    """2026-12-09: no ``cont`` before every released frame is acknowledged by its receiver."""

    @staticmethod
    def _st(rx, tx, **kw):
        return dict({"link": True, "failed": False, "rx_seq": rx, "tx_seq": tx, "rx_len": 0,
                     "txq_len": 0}, **kw)

    def test_lag_reasons(self):
        exp = {"ap": {"rx_seq": 5, "tx_seq": 3}, "cp": {"rx_seq": 2, "tx_seq": 2}}
        self.assertEqual(tb.delivery_lag({"ap": self._st(5, 3), "cp": self._st(2, 2)}, exp), [])
        lag = tb.delivery_lag({"ap": self._st(4, 3), "cp": self._st(2, 3)}, exp)
        self.assertEqual(len(lag), 2)
        self.assertTrue(tb.delivery_lag({"ap": self._st(5, 3, rx_len=16), "cp": self._st(2, 2)}, exp))
        # F-142: a machine-side outbound backlog is lag (the machine drains it while paused
        # from its POLLOUT watch), even when the sequence numbers already agree.
        lag = tb.delivery_lag({"ap": self._st(5, 3, txq_len=8), "cp": self._st(2, 2)}, exp)
        self.assertEqual(len(lag), 1)
        self.assertIn("8 outbound link bytes", lag[0])
        with self.assertRaises(tb.TimebaseError):
            tb.delivery_lag({"ap": self._st(5, 3, failed=True), "cp": self._st(2, 2)}, exp)

    def test_cont_only_after_ack(self):
        log = []

        class Client:
            def __init__(self, name):
                self.name = name

            def send_requests(self, cmds, expect_reply=True):
                log.extend((self.name, c[0]) for c in cmds)

        clock = tb.LockstepClock(Client("ap"), Client("cp"), 1000)
        sent = {"cp": 0}
        applied = {"cp": 0}
        clock.delivery = lambda: {"ap": {"rx_seq": 0, "tx_seq": 0},
                                  "cp": {"rx_seq": sent["cp"], "tx_seq": 0}}
        pending = [1]                      # one frame held at this boundary

        def drain():
            return pending[0]

        def flush():
            sent["cp"] += pending[0]
            pending[0] = 0
            return 1

        sample = {"ap": [{"status": "paused"}, 1000, {"icount": 1}],
                  "cp": [{"status": "paused"}, 1000, {"icount": 1}]}

        def read_boundary():
            log.append(("both", "status"))
            st = {"ap": self._st(0, 0), "cp": self._st(applied["cp"], 0)}
            if len([x for x in log if x == ("both", "status")]) >= 3:
                applied["cp"] = sent["cp"]      # the receiver applies it on the 3rd poll
            return {k: list(v) for k, v in sample.items()}, st

        clock._read_boundary = read_boundary
        self.assertFalse(clock.advance(drain, flush))
        polls = [i for i, x in enumerate(log) if x == ("both", "status")]
        conts = [i for i, x in enumerate(log) if x[1] == "cont"]
        self.assertEqual(len(polls), 4)        # lag, lag, lag (applied after), clean
        self.assertTrue(conts and min(conts) > max(polls))
        self.assertEqual(clock.barrier_polls, {4: 1})
        self.assertEqual(clock.epochs, 1)


class MachineBarrierTest(unittest.TestCase):
    """P-003b --machine-barrier: skipped-boundary rows merge in epoch order; refusals."""

    def _setup(self, ap_rows, cp_rows, epochs=10):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        ap, cp = FakeMachine(13000, 130), FakeMachine(13000, 230)
        clock = tb.LockstepClock(ap, cp, 1000)
        clock.paused = {"ap": True, "cp": True}
        clock.epochs = epochs
        mb = tb.MachineBarrier(tmp.name, 50, "/tmp/x.sock")
        for name, rows in (("ap", ap_rows), ("cp", cp_rows)):
            Path(mb.log_path(name)).write_text("".join(f"{e} {ns} {ic}\n" for e, ns, ic in rows))
            mb.files[name] = open(mb.log_path(name), encoding="ascii")
            self.addCleanup(mb.files[name].close)
        mb.enabled = True
        clock.machine_barrier = mb
        return clock, mb

    def test_skipped_rows_merge_in_order_before_the_held_sample(self):
        clock, mb = self._setup([(11, 11000, 110), (12, 12000, 120), (13, 13000, 130)],
                                [(11, 11000, 210), (12, 12000, 220), (13, 13000, 230)])
        clock.advance(lambda: 0, lambda: 0)
        rows = [(r["epoch"], r["ap_icount"], r["cp_icount"]) for r in clock.skew.rows]
        self.assertEqual(rows, [(11, 110, 210), (12, 120, 220), (13, 130, 230)])
        self.assertEqual(clock.epochs, 13)
        self.assertEqual(clock.errors, [])
        self.assertEqual((mb.holds, mb.skipped, mb.row_mismatch), (1, 2, 0))

    def test_partial_line_waits_for_the_next_hold(self):
        clock, mb = self._setup([(11, 11000, 110), (12, 12000, 120), (13, 13000, 130)],
                                [(11, 11000, 210), (12, 12000, 220), (13, 13000, 230)])
        with open(mb.log_path("ap"), "a") as f:
            f.write("14 14")             # half-written row of a later boundary is not read yet
        clock.advance(lambda: 0, lambda: 0)
        self.assertEqual(mb.buf["ap"], "14 14")

    def test_held_row_differing_from_the_qmp_sample_is_an_error(self):
        clock, mb = self._setup([(11, 11000, 110), (12, 12000, 999)],
                                [(11, 11000, 210), (12, 12000, 220)])
        clock.ap.v, clock.cp.v = 12000, 12000
        clock.ap.i, clock.cp.i = 120, 220
        clock.advance(lambda: 0, lambda: 0)
        self.assertEqual(mb.row_mismatch, 1)
        self.assertTrue(any("barrier log row" in e for e in clock.errors))

    def test_missing_or_unequal_rows_refuse(self):
        clock, _ = self._setup([(11, 11000, 110), (13, 13000, 130)],
                               [(11, 11000, 210), (13, 13000, 230)])
        with self.assertRaisesRegex(tb.TimebaseError, "skipped epoch 12"):
            clock.advance(lambda: 0, lambda: 0)
        clock, _ = self._setup([(11, 11000, 110), (12, 12000, 120)], [(11, 11000, 210)])
        with self.assertRaisesRegex(tb.TimebaseError, "held epoch differs"):
            clock.advance(lambda: 0, lambda: 0)

    def test_binary_without_the_properties_fails_fast(self):
        class Old(FakeMachine):
            def gather(self, count, timeout_s=0):
                self.replies = self.replies[count:]
                return [tb.TimebaseError("Property 'timebase-barrier-stats' not found")] * count
        clock = tb.LockstepClock(Old(0, 0), Old(0, 0), 1000)
        clock.machine_barrier = tb.MachineBarrier(tempfile.gettempdir(), 50, "/tmp/x.sock")
        with self.assertRaisesRegex(tb.TimebaseError, "predates emulators 60d1eab"):
            clock.cont_all()
        self.assertNotIn("cont", clock.ap.cmds)


class MachineBarrierPlanTest(unittest.TestCase):
    def _plan(self, **kw):
        base = dict(side="both", dry_run=True, timebase="lockstep", runctl=True,
                    stop_epoch=46000, machine_barrier=True)
        base.update(kw)
        return harness.build_plan(Path(tempfile.mkdtemp(prefix="mb")) / "h", **base)

    def test_accepted_with_stop_epoch(self):
        self.assertTrue(self._plan().machine_barrier)

    def test_refusals(self):
        for kw in (dict(stop_epoch=None),
                   dict(pair_save={"tag": "t", "at_epoch": 40000}),
                   dict(until=("link-first-ap-publish",))):
            with self.assertRaises(harness.HarnessError, msg=kw):
                self._plan(**kw)


class BoundaryPropTest(unittest.TestCase):
    """E9880: the boundary sample as one ``timebase-boundary`` qom-get, with a checked fallback."""

    class Machine(FakeMachine):
        has_prop = True
        prop_icount_delta = 0

        def send_requests(self, cmds, expect_reply=True):
            link = {"link": True, "failed": False, "rx_seq": 0, "tx_seq": 0, "rx_len": 0, "txq_len": 0}
            for name, args in cmds:
                self.cmds.append((name, (args or {}).get("property")))
                prop = (args or {}).get("property")
                if name == "query-status":
                    self.replies.append({"status": self.state, "running": False})
                elif name == "query-replay":
                    self.replies.append({"icount": self.i})
                elif prop == "vclock-ns":
                    self.replies.append(self.v)
                elif prop == "cp-link-status":
                    self.replies.append(json.dumps(link))
                elif prop == "timebase-boundary" and self.has_prop:
                    self.replies.append(json.dumps({"status": self.state, "vclock_ns": self.v,
                                                    "icount": self.i + self.prop_icount_delta,
                                                    "link": link}))
                else:
                    self.replies.append(tb.TimebaseError("no such property"))

    def _clock(self, **kw):
        ap, cp = self.Machine(1000, 500), self.Machine(1000, 300)
        for k, v in kw.items():
            setattr(cp, k, v)
        return tb.LockstepClock(ap, cp, 1000), ap, cp

    def test_one_command_per_poll_after_a_checked_first_reading(self):
        clock, ap, _ = self._clock()
        got, status = clock._read_boundary()
        self.assertTrue(clock.boundary_prop)
        self.assertEqual(got["cp"], [{"status": "paused"}, 1000, {"icount": 300}])
        self.assertTrue(status["ap"]["link"])
        ap.cmds.clear()
        got2, _ = clock._read_boundary()
        self.assertEqual(ap.cmds, [("qom-get", "timebase-boundary")])
        self.assertEqual(got2, got)
        self.assertEqual(clock.summary("lockstep")["boundary_sample"], "timebase-boundary")

    def test_old_binary_keeps_the_four_commands(self):
        clock, _, cp = self._clock(has_prop=False)
        got, status = clock._read_boundary()
        self.assertIs(clock.boundary_prop, False)
        self.assertEqual(got["cp"], [{"status": "paused", "running": False}, 1000, {"icount": 300}])
        cp.cmds.clear()
        clock._read_boundary()
        self.assertEqual(len(cp.cmds), 4)

    def test_a_property_that_differs_from_the_commands_fails_the_run(self):
        clock, _, _ = self._clock(prop_icount_delta=1)
        with self.assertRaises(tb.TimebaseError):
            clock._read_boundary()
