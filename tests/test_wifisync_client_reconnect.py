"""The reference client keeps working across camera restarts and dropouts.

A stub HTTP server plays the camera. Three cases:

* power cycle: /tmp_bt is a tmpfs, so a battery pull or crash restart loses
  /tmp_bt/wifisync/state.txt (on ILCE-6400 8.2.6.0 a power-switch OFF is a
  suspend to RAM and keeps it, E0895 in #1387; other bodies not checked), so seq numbers start again
  at 1, below the watermark the client saved. The client
  must still fetch the new photo (it asked for seqs above its own watermark
  and got none);
* saved but not acknowledged: the connection dropped between the download
  and the ack. The photo is still listed; the client must acknowledge it
  from the size and CRC it saved, or the camera's watermark stays below it;
* --watch with no camera at first (out of Wi-Fi range, asleep): the client
  must keep retrying, not exit, and sync once the camera answers.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.research.wifisync_client import WifiSyncClient  # noqa: E402

DATA = bytes((i * 29 + 5) & 0xFF for i in range(30000))
CRC = format(zlib.crc32(DATA) & 0xFFFFFFFF, "08x")


def make_handler(acked: list[int]):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send_json(self, obj: dict) -> None:
            body = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            # After a power cycle: one photo, seq 1, nothing acknowledged yet.
            done = 1 in acked
            if self.path.startswith("/status"):
                self.send_json(
                    {
                        "camera_id": "a6400test",
                        "queue_head": 1,
                        "ack": 1 if done else 0,
                        "queue_len": 0 if done else 1,
                    }
                )
            elif self.path.startswith("/manifest"):
                since = int(self.path.split("since=")[1])
                files = (
                    []
                    if done or since >= 1
                    else [
                        {
                            "seq_id": 1,
                            "name": "DSC00042.JPG",
                            "ext": "JPG",
                            "size": len(DATA),
                            "mtime": 0,
                            "crc32": CRC,
                            "folder": "100MSDCF",
                        }
                    ]
                )
                self.send_json({"since": since, "head": 1, "files": files})
            elif self.path.startswith("/file/1"):
                self.send_response(200)
                self.send_header("Content-Length", str(len(DATA)))
                self.send_header("X-File-Size", str(len(DATA)))
                self.send_header("X-CRC32", CRC)
                self.end_headers()
                self.wfile.write(DATA)
            elif self.path.startswith("/events"):
                time.sleep(0.2)
                self.send_json({"head": 1, "since": 0, "pending": 0, "woke": False})
            else:
                self.send_error(404)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n))
            seq = int(self.path.rsplit("/", 1)[1])
            if body.get("size") == len(DATA) and body.get("crc32") == CRC:
                acked.append(seq)
                self.send_json({"ok": True, "ack": seq})
            else:
                self.send_error(409)

    return Handler


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Camera:
    def __init__(self, port: int = 0) -> None:
        self.acked: list[int] = []
        self.srv = HTTPServer(("127.0.0.1", port), make_handler(self.acked))
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.srv.shutdown()
        self.srv.server_close()


def saved_state(tmp: Path, ack: int, files: dict) -> Path:
    path = tmp / "state.json"
    path.write_text(
        json.dumps({"cameras": {"a6400test": {"ack": ack, "files": files}}})
    )
    return path


class ReconnectTest(unittest.TestCase):
    def test_power_cycle_restarts_seq_numbers(self) -> None:
        cam = Camera()
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                # Before the power cycle the client acknowledged up to seq 57.
                client = WifiSyncClient(
                    "127.0.0.1",
                    cam.port,
                    tmp / "out",
                    saved_state(tmp, 57, {}),
                    timeout=5,
                )
                client.sync_once(verbose=False)
                self.assertEqual((tmp / "out" / "DSC00042.JPG").read_bytes(), DATA)
                self.assertEqual(cam.acked, [1])
        finally:
            cam.close()

    def test_saved_but_not_acknowledged_is_acknowledged(self) -> None:
        cam = Camera()
        try:
            with tempfile.TemporaryDirectory() as td:
                tmp = Path(td)
                rec = {
                    "saved": "DSC00042.JPG",
                    "size": len(DATA),
                    "crc32": CRC,
                    "sha256": None,
                    "timestamp": 0,
                }
                client = WifiSyncClient(
                    "127.0.0.1",
                    cam.port,
                    tmp / "out",
                    saved_state(tmp, 0, {"100MSDCF/DSC00042.JPG": rec}),
                    timeout=5,
                )
                client.sync_once(verbose=False)
                self.assertEqual(cam.acked, [1])
                self.assertFalse(
                    (tmp / "out" / "DSC00042.JPG").exists(), "not downloaded again"
                )
        finally:
            cam.close()

    def test_watch_waits_for_the_camera(self) -> None:
        port = free_port()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "tools.research.wifisync_client",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    str(port),
                    "--out",
                    str(tmp / "out"),
                    "--state",
                    str(tmp / "state.json"),
                    "--watch",
                    "--timeout",
                    "3",
                ],
                cwd=ROOT,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            )
            cam = None
            try:
                time.sleep(3.0)
                self.assertIsNone(
                    proc.poll(), "--watch exited while the camera was away"
                )
                cam = Camera(port)
                end = time.time() + 15
                while time.time() < end and not cam.acked:
                    time.sleep(0.2)
                self.assertEqual(cam.acked, [1])
                self.assertEqual((tmp / "out" / "DSC00042.JPG").read_bytes(), DATA)
            finally:
                proc.kill()
                proc.communicate(timeout=10)
                if cam:
                    cam.close()


if __name__ == "__main__":
    unittest.main()
