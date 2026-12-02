"""E9500: the co-sim teardown after the verdict (QMP quit confirmation, SIGTERM-first cleanup).

Constructed fakes only: socket pairs stand in for the QMP sockets of the two machines and a
sleeping child for a runner.  No QEMU is started.
"""

import json
import os
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from tools.research import a6700_link_harness as harness
from tools.research import a6700_timebase as tb

PROCESS_GROUPS = hasattr(os, "killpg")


class FakeQmpPeer(threading.Thread):
    """The machine side of a QMP socket: counts ``quit`` commands, closes on the Nth."""

    def __init__(self, sock, close_on_quit):
        super().__init__(daemon=True)
        self.sock = sock
        self.close_on_quit = close_on_quit   # None: never close (a machine that stays up)
        self.quits = 0

    def run(self):
        f = self.sock.makefile("rb")
        try:
            for line in f:
                req = json.loads(line)
                if req.get("execute") != "quit":
                    continue
                self.quits += 1
                if self.close_on_quit is not None and self.quits >= self.close_on_quit:
                    break
        finally:
            f.close()
            if self.close_on_quit is not None and self.quits >= self.close_on_quit:
                self.sock.close()


class QuitConfirmationTests(unittest.TestCase):
    def _clock(self, ap_close, cp_close):
        peers, clients = {}, {}
        for name, close in (("ap", ap_close), ("cp", cp_close)):
            ours, theirs = socket.socketpair()
            self.addCleanup(ours.close)
            self.addCleanup(theirs.close)
            client = tb.QmpClient("unused", name)
            client.sock = ours
            clients[name] = client
            peers[name] = FakeQmpPeer(theirs, close)
            peers[name].start()
        clock = tb.LockstepClock(clients["ap"], clients["cp"], 1000)
        return clock, peers

    def test_both_machines_that_close_are_reported_closed(self):
        clock, peers = self._clock(1, 1)
        clock.quit_all()
        self.assertEqual(clock.await_quit(5.0), {"ap": "closed", "cp": "closed"})
        self.assertEqual((peers["ap"].quits, peers["cp"].quits), (1, 1))
        self.assertEqual(clock.summary("lockstep")["quit_outcomes"],
                         {"ap": "closed", "cp": "closed"})

    def test_a_dropped_quit_is_sent_again_and_reported(self):
        # The machine drops the first quit (QEMU does when the socket closes first) and
        # exits on the second.
        clock, peers = self._clock(1, 2)
        clock.quit_all()
        out = clock.await_quit(0.3)
        self.assertEqual(out, {"ap": "closed", "cp": "closed-after-resend"})
        self.assertEqual(peers["cp"].quits, 2)

    def test_a_machine_that_never_closes_is_reported_still_running(self):
        clock, peers = self._clock(1, None)
        clock.quit_all()
        out = clock.await_quit(0.2)
        self.assertEqual(out["ap"], "closed")
        self.assertEqual(out["cp"], "still-running")
        self.assertEqual(peers["cp"].quits, 2)   # one resend, no more

    def test_wait_closed_on_a_closed_client_is_true(self):
        client = tb.QmpClient("unused", "x")
        self.assertTrue(client.wait_closed(0.1))


class ProcessCleanupTests(unittest.TestCase):
    @unittest.skipUnless(PROCESS_GROUPS, "requires POSIX process groups")
    def test_cleanup_is_sigterm_first_and_the_receipt_names_the_signal(self):
        with tempfile.TemporaryDirectory() as d:
            procs = harness.ProcessSet()
            procs.spawn("runner", [sys.executable, "-c", "import time; time.sleep(30)"],
                        Path(d) / "runner.out")
            rows = procs.kill_all()
        self.assertEqual(rows[0]["signals"], ["SIGTERM"])
        self.assertTrue(rows[0]["killed"])

    @unittest.skipUnless(PROCESS_GROUPS, "requires POSIX process groups")
    def test_an_exited_child_gets_no_signal(self):
        with tempfile.TemporaryDirectory() as d:
            procs = harness.ProcessSet()
            proc = procs.spawn("runner", [sys.executable, "-c", "pass"], Path(d) / "runner.out")
            proc.wait(10)
            rows = procs.kill_all()
        self.assertEqual(rows[0]["signals"], [])
        self.assertFalse(rows[0]["killed"])


if __name__ == "__main__":
    unittest.main()
