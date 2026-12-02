"""Tests for the shared runctl driver tools/research/a6700_runctl_run.py (no QEMU, no guest)."""
import json
import os
import re
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tools.research import a6700_runctl_run as rcr


class FakeProc:
    """Popen stand-in: running until ``finish`` is called."""

    def __init__(self):
        self.returncode = None
        self.pid = 0

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        t0 = time.time()
        while self.returncode is None and time.time() - t0 < (timeout or 0):
            time.sleep(0.01)
        return self.returncode

    def finish(self, rc=0):
        self.returncode = rc


class FakeQmp(threading.Thread):
    """One-client QMP server: serves ``qom-get runctl-verdict`` and ``quit``."""

    def __init__(self, path, proc, verdict_json, stop_after=None):
        super().__init__(daemon=True)
        self.path, self.proc, self.verdict_json = str(path), proc, verdict_json
        self.stop_after = stop_after  # seconds until the STOP event (None: never)
        self.commands = []
        self.srv = socket.socket(socket.AF_UNIX)
        self.srv.bind(self.path)
        self.srv.listen(1)

    def run(self):
        conn, _ = self.srv.accept()
        try:
            self._serve(conn)
        finally:
            conn.close()
            self.srv.close()

    def _serve(self, conn):
        conn.sendall(b'{"QMP":{"version":{}}}\n')
        t0, sent = time.time(), False
        conn.settimeout(0.05)
        buf = b""
        while True:
            if self.stop_after is not None and not sent and time.time() - t0 >= self.stop_after:
                conn.sendall(b'{"event":"STOP"}\n')
                sent = True
            try:
                data = conn.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            if not data:
                return
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                req = json.loads(line)
                self.commands.append(req["execute"])
                if req["execute"] == "qom-get":
                    ret = self.verdict_json if (sent or self.stop_after is None) else '{"verdict":"running"}'
                    conn.sendall(json.dumps({"return": ret}).encode() + b"\n")
                else:
                    conn.sendall(b'{"return":{}}\n')
                if req["execute"] == "quit":
                    self.proc.finish(0)
                    return


VERDICT = json.dumps({"verdict": "reached", "end_guest_ns": 123, "end_icount": 61,
                      "event": {"name": "G7", "kind": "target", "guest_ns": 120, "icount": 60,
                                "vcpu": 1, "pc": "0x0000000000001234"},
                      "wait_pcs": [], "hot_pcs": []})


@unittest.skipUnless(hasattr(socket, "AF_UNIX"), "needs AF_UNIX sockets; the a6700 runners run under WSL on Windows")
class DriveTests(unittest.TestCase):
    def run_drive(self, verdict_json, stop_after, guard=20.0, proc_exit_after=None):
        d = tempfile.mkdtemp(prefix="rcq")
        sock = Path(d) / "q.sock"
        proc = FakeProc()
        srv = FakeQmp(sock, proc, verdict_json, stop_after)
        srv.start()
        if proc_exit_after is not None:
            threading.Timer(proc_exit_after, proc.finish, args=(3,)).start()
        out = rcr.drive(proc, sock, Path(d) / "runctl.jsonl", guard, time.time(),
                        lambda p: None)
        return out, srv, proc

    def test_stop_event_with_final_verdict_ends_the_run_and_quits(self):
        out, srv, proc = self.run_drive(VERDICT, stop_after=0.3)
        self.assertEqual(out.ended_by, "qmp-stop")
        self.assertEqual(out.verdict["name"], "reached")
        self.assertEqual(out.verdict["exit_code"], 0)
        self.assertEqual(out.verdict["event"]["name"], "G7")
        self.assertEqual(out.verdict["event"]["icount"], 60)
        self.assertIn("quit", srv.commands)
        self.assertEqual(rcr.summary_fields(out)["verdict"], "reached")

    def test_verdict_already_final_at_connect(self):
        out, srv, _ = self.run_drive(VERDICT, stop_after=None)
        self.assertEqual(out.ended_by, "qmp-stop")
        self.assertEqual(out.verdict["name"], "reached")

    def test_guard_is_not_a_guest_result(self):
        out, _, proc = self.run_drive('{"verdict":"running"}', stop_after=None, guard=1.0)
        self.assertEqual(out.ended_by, "guard")
        self.assertEqual(out.verdict["name"], "guard")
        self.assertEqual(out.verdict["exit_code"], 40)
        self.assertEqual(out.verdict["source"], "legacy")
        self.assertIsNone(out.verdict["event"])

    def test_exit_without_verdict_is_an_error(self):
        d = tempfile.mkdtemp(prefix="rcq")
        proc = FakeProc()
        threading.Timer(0.2, proc.finish, args=(3,)).start()
        out = rcr.drive(proc, Path(d) / "none.sock", Path(d) / "runctl.jsonl", 20.0, time.time(),
                        lambda p: None)
        self.assertEqual(out.verdict["name"], "error")
        self.assertEqual(out.verdict["exit_code"], 2)
        self.assertIn("without a runctl verdict", out.reason)

    def test_shutdown_mode_reads_the_verdict_file(self):
        d = tempfile.mkdtemp(prefix="rcq")
        (Path(d) / "runctl.jsonl").write_text(VERDICT + "\n")
        proc = FakeProc()
        threading.Timer(0.2, proc.finish, args=(0,)).start()
        out = rcr.drive(proc, Path(d) / "none.sock", Path(d) / "runctl.jsonl", 20.0, time.time(),
                        lambda p: None)
        self.assertEqual(out.verdict["name"], "reached")
        self.assertEqual(out.ended_by, "process-exit")

    def test_log_cap_is_a_guard(self):
        d = Path(tempfile.mkdtemp(prefix="rcq"))
        big = d / "uart0.log"
        big.write_text("x" * 100)
        proc = FakeProc()
        out = rcr.drive(proc, d / "none.sock", d / "runctl.jsonl", 20.0, time.time(),
                        lambda p: None, size_paths=[big], log_cap=10)
        self.assertEqual(out.verdict["name"], "guard")
        self.assertIn("uart0.log", out.reason)


class WaitExternalTests(unittest.TestCase):
    """--qmp-external: the runner never touches QMP; it waits for the exit and reads the JSONL."""

    def wait(self, jsonl_text, rc):
        d = Path(tempfile.mkdtemp(prefix="rcq"))
        if jsonl_text:
            (d / "runctl.jsonl").write_text(jsonl_text)
        proc = FakeProc()
        threading.Timer(0.1, proc.finish, args=(rc,)).start()
        return rcr.wait_external(proc, d / "runctl.jsonl", 20.0, time.time(), lambda p: None)

    def test_verdict_comes_from_the_jsonl_after_the_quit(self):
        out = self.wait(VERDICT + "\n", 0)
        self.assertEqual((out.verdict["name"], out.verdict["exit_code"], out.ended_by),
                         ("reached", 0, "process-exit"))

    def test_the_peer_of_a_terminal_machine_is_peer_stop_not_an_error(self):
        out = self.wait("", 0)
        self.assertEqual((out.verdict["name"], out.verdict["exit_code"]), ("peer-stop", 0))
        self.assertEqual(self.wait("", 3).verdict["name"], "error")

    def test_guard_is_still_a_guard(self):
        d = Path(tempfile.mkdtemp(prefix="rcq"))
        out = rcr.wait_external(FakeProc(), d / "j", 0.6, time.time(), lambda p: None)
        self.assertEqual((out.verdict["name"], out.verdict["exit_code"]), ("guard", 40))


class HelperTests(unittest.TestCase):
    def test_machine_opts_double_commas_and_convert_seconds(self):
        o = rcr.runctl_machine_opts(out=Path("/r/runctl.jsonl"), budget_s=1.5, idle_s=2,
                                    idle_max_insns=0, until=["G7", "uart-stop", "G7"],
                                    uart_stop=["boot ok, done"], uart_fail=["panic", "oops"])
        self.assertTrue(o.startswith(",runctl=on,"))
        self.assertIn(",runctl-budget-ns=1500000000", o)
        self.assertIn(",runctl-idle-ns=2000000000", o)
        self.assertIn(",runctl-idle-max-insns=0", o)
        self.assertIn(",runctl-until=G7,,uart-stop", o)
        self.assertIn(",runctl-uart-stop=boot ok,, done", o)
        self.assertIn(",runctl-uart-fail=panic;oops", o)
        self.assertIn(",runctl-stop=pause", o)
        bare = rcr.runctl_machine_opts(out=Path("/r/j"))
        self.assertNotIn("budget", bare)
        self.assertNotIn("until", bare)
        with self.assertRaises(SystemExit):
            rcr.runctl_machine_opts(out=Path("/r,x/j"))

    def test_literal_marker(self):
        self.assertEqual(rcr.literal_marker(re.compile("appFw ready."), "--stop-on-uart"), "appFw ready.")
        for bad in ("a|b", "x.*y", "(z)", "a;b"):
            with self.assertRaises(SystemExit):
                rcr.literal_marker(re.compile(re.escape(bad) if bad == "a;b" else bad), "--stop-on-uart")

    def test_split_names(self):
        self.assertEqual(rcr.split_names(["a,b", "c", " d "]), ["a", "b", "c", "d"])
        self.assertEqual(rcr.split_names(None), [])

    def test_effective_gates_adds_stop_tokens(self):
        with tempfile.TemporaryDirectory() as d:
            src, dst = Path(d) / "g.txt", Path(d) / "eff.txt"
            src.write_text("# comment\n"
                           "G1 rel 1a2b3c deadbeef00112233\n"
                           "G7 rel 1a2b3d deadbeef00112233 # note\n"
                           "cp_fault abs 44c536\n"
                           "cp_halt abs 62556c stop=fault\n")
            kinds = rcr.effective_gates(src, dst, until=["G7"], fault_on=["cp_fault"])
            self.assertEqual(kinds, {"G1": None, "G7": "target", "cp_fault": "fault", "cp_halt": "fault"})
            text = dst.read_text().splitlines()
            self.assertIn("G7 rel 1a2b3d deadbeef00112233 stop=target", text)
            self.assertIn("cp_fault abs 44c536 stop=fault", text)
            self.assertIn("G1 rel 1a2b3c deadbeef00112233", text)
            self.assertEqual(text[0], "# comment")
            with self.assertRaises(SystemExit):  # conflicting token
                rcr.effective_gates(src, dst, until=["cp_halt"])
            with self.assertRaises(SystemExit):  # unknown fault gate
                rcr.effective_gates(src, dst, fault_on=["nope"])

    def test_build_id_and_plugin_lookup(self):
        home = Path("/h/qemu-a6700-build")
        self.assertEqual(rcr.build_id_of(home / "rc3/qemu-10.0.0/build/qemu-system-aarch64"), "rc3")
        self.assertEqual(rcr.build_id_of(home / "q11.1.4/qemu-11.1.4/build/qemu-system-aarch64"), "q11.1.4")
        self.assertEqual(rcr.build_id_of(home / "qemu-10.0.0/build/qemu-system-aarch64"), "shared")
        self.assertEqual(rcr.build_id_of(Path("/x/qemu-system-aarch64")), "shared")
        q_bins = home / "bins/snap-4c61eada/qemu-system-aarch64"
        self.assertEqual(rcr.build_id_of(q_bins), "snap-4c61eada")
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fname = rcr.plugin_filename()
            (root / fname).write_text("flat")
            # a bins copy never resolves to the flat plugin; the missing per-id path is returned
            self.assertEqual(rcr.find_gate_plugin(root, q_bins), root / "snap-4c61eada" / fname)
            (root / "snap-4c61eada").mkdir()
            (root / "snap-4c61eada" / fname).write_text("p")
            self.assertEqual(rcr.find_gate_plugin(root, q_bins), root / "snap-4c61eada" / fname)
            (root / fname).unlink()
            (root / "rc3").mkdir()
            (root / "rc3" / fname).write_text("p")
            (root / fname).write_text("flat")
            q_rc3 = home / "rc3/qemu-10.0.0/build/qemu-system-aarch64"
            q_shared = home / "qemu-10.0.0/build/qemu-system-aarch64"
            self.assertEqual(rcr.find_gate_plugin(root, q_rc3), root / "rc3" / fname)
            self.assertEqual(rcr.find_gate_plugin(root, q_shared), root / fname)  # flat legacy
            # a private build never falls back to another build's or the flat plugin
            q_rc4 = home / "rc4/qemu-10.0.0/build/qemu-system-aarch64"
            self.assertEqual(rcr.find_gate_plugin(root, q_rc4), root / "rc4" / fname)

    def test_qmp_socket_path_short_and_explicit(self):
        self.assertEqual(rcr.qmp_socket_path(Path("/r"), "/e/q"), Path("/e/q"))
        self.assertEqual(rcr.qmp_socket_path(Path("/r")), Path("/r/qmp.sock"))
        long_dir = Path("/" + "d" * 120)
        p = rcr.qmp_socket_path(long_dir)
        self.assertLess(len(str(p)), rcr.SUN_PATH_MAX)
        os.rmdir(p.parent)


if __name__ == "__main__":
    unittest.main()
