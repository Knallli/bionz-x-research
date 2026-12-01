"""Tests for the CP-side typed link transport (E9254) and its runner plumbing.

Offline only: the frame shapes are checked against ``tools/research/a6700_link.py``
(the shared codec the C endpoint mirrors) and the runner command/summary.  No QEMU and no camera are touched.
"""

import contextlib
import io
import json
import socket
import stat
import tempfile
import unittest
from pathlib import Path

try:  # discover -s tests puts tests/ on sys.path; `-m unittest tests.<module>` does not
    from cp_qemu_stub import write_qemu_stub
except ImportError:
    from tests.cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_run as cp
from tools.research import a6700_link as link


#: The four parts of the good-path WRITE the E9254 peer sends (run 151): the
#: AP bank-A publish shape (slot 32 B, tail 4 B, flag 4 B) plus the LOW flag,
#: which the guest's own window memset does not clear.
SLOT0_PA = 0x03F82020
HIGH_TAIL_PA = 0x03F82004
HIGH_FLAG_PA = 0x03F83CE8
LOW_FLAG_PA = 0x03F81CE8
PATTERN = bytes(range(0x10, 0x30))


class FrameShapeTests(unittest.TestCase):
    """The codec the C endpoint mirrors, checked without QEMU."""

    def test_wire_constants(self) -> None:
        self.assertEqual(link.MAGIC, 0x4C41)
        self.assertEqual(link.VERSION, 1)
        self.assertEqual(link.HEADER_SIZE, 16)
        self.assertEqual(link.MAX_PAYLOAD, 0x1000)
        self.assertEqual(link.MIN_PAYLOAD, 64)
        self.assertEqual(int(link.FrameType.HELLO), 0x01)
        self.assertEqual(int(link.FrameType.ACK), 0x02)
        self.assertEqual(int(link.FrameType.NACK), 0x03)
        self.assertEqual(int(link.FrameType.ERROR), 0x04)
        self.assertEqual(int(link.FrameType.BELL), 0x20)
        self.assertEqual(int(link.FrameType.WRITE), 0x30)
        self.assertEqual(int(link.FrameType.READ_REQ), 0x31)
        self.assertEqual(int(link.FrameType.READ_RESP), 0x32)

    def test_role_cp_hello_is_two_and_little_endian(self) -> None:
        hello = link.Hello(link.Role.CP, link.MAX_PAYLOAD)
        self.assertEqual(int(link.Role.CP), 2)
        self.assertEqual(int(link.Role.AP), 1)
        self.assertEqual(hello.to_bytes(), bytes.fromhex("0200000000100000"))
        self.assertEqual(link.Hello.from_bytes(hello.to_bytes()).role, link.Role.CP)
        # The peer's HELLO (role AP) is what the CP endpoint accepts.
        self.assertEqual(link.Hello(link.Role.AP, 4096).to_bytes(),
                         bytes.fromhex("0100000000100000"))

    def test_spaces_and_ring_page_addresses(self) -> None:
        self.assertEqual(int(link.Space.CP_RING), 0)
        self.assertEqual(int(link.Space.AP), 1)
        self.assertEqual(int(link.Space.CP_POOL), 2)
        self.assertEqual(link.ring_page(link.Side.CP, 0, 0), 0x03F80000)
        self.assertEqual(link.ring_page(link.Side.CP, 1, 1), 0x03FE0000)
        self.assertEqual(link.ring_page(link.Side.AP, 0, 0), 0x403F80000)

    def test_protected_words_never_collide_with_a_slot(self) -> None:
        # Slot 61 ends at 0x1CDF and the const word starts at 0x1CE0, so the
        # six CP-owned words (two heads, two consts, two indices) are outside
        # every slot range.
        self.assertEqual(link.ring_slot_offset(0), 0x20)
        self.assertEqual(link.ring_slot_offset(61), 0x1CC0)
        for off in (0x0000, 0x1CE0, 0x1CE4, 0x2000, 0x3CE0, 0x3CE4):
            self.assertIsNone(link.ring_slot_index(off), hex(off))
        slot_ends = [(link.ring_slot_offset(i), link.ring_slot_offset(i) + 32)
                     for i in range(link.RING_SLOT_COUNT)]
        for off in (0x0000, 0x1CE0, 0x1CE4, 0x2000, 0x3CE0, 0x3CE4):
            for start, end in slot_ends:
                self.assertFalse(start < off + 4 and off < end,
                                 f"protected {off:#x} overlaps slot {start:#x}")

    def test_golden_four_part_cp_ring_write(self) -> None:
        # Byte-identical to the WRITE the E9254 peer sent in run 151 and the CP
        # endpoint applied (`WRITE #1 space CP_RING parts 4`).
        parts = [(SLOT0_PA, PATTERN), (HIGH_TAIL_PA, b"\x01\x00\x00\x00"),
                 (HIGH_FLAG_PA, b"\x01\x00\x00\x00"),
                 (LOW_FLAG_PA, b"\x01\x00\x00\x00")]
        body = link.Write(link.Space.CP_RING,
                          tuple(link.WritePart(pa, data) for pa, data in parts))
        self.assertEqual(len(body.to_bytes()), 8 + 4 * 16 + 32 + 12)
        self.assertEqual(body.to_bytes().hex(),
                         "0004000000000000"
                         "2020f803000000002000000000000000"
                         "0420f803000000000400000000000000"
                         "e83cf803000000000400000000000000"
                         "e81cf803000000000400000000000000"
                         "101112131415161718191a1b1c1d1e1f"
                         "202122232425262728292a2b2c2d2e2f"
                         "010000000100000001000000")
        self.assertEqual(link.Write.from_bytes(body.to_bytes()).space,
                         link.Space.CP_RING)

    def test_read_req_and_resp_layouts(self) -> None:
        req = link.ReadReq(1, link.Space.CP_RING, SLOT0_PA, 32)
        self.assertEqual(len(req.to_bytes()), 24)
        self.assertEqual(req.to_bytes()[:8].hex(), "0100000000000000")
        resp = link.ReadResp(1, 0, PATTERN)
        self.assertEqual(resp.to_bytes()[:8].hex(), "0100000000002000")
        self.assertEqual(link.ReadResp.from_bytes(resp.to_bytes()).data, PATTERN)

    def test_bell_is_the_stage1_doorbell_body(self) -> None:
        bell = link.Doorbell(0, link.DoorbellKind.EDGE, 1)
        self.assertEqual(bell.to_bytes(), bytes.fromhex("00010100"))
        self.assertEqual(link.BELL(1, link.DoorbellKind.EDGE, 1).to_bytes(),
                         bytes.fromhex("01010100"))
        # Only ch 0/1, kind edge/level and level 0/1 are accepted bodies.
        for bad in ((2, 1, 1), (0, 3, 1), (0, 1, 2)):
            with self.assertRaises(ValueError):
                link.Doorbell(*bad)

    def test_max_payload_matches_the_cp_send_core_bound(self) -> None:
        # [O] 0x5591AE cmp.w sb,#0x1000 (E9240 3.2): no body is larger.
        with self.assertRaises(ValueError):
            link.WritePart(0x03F82020, b"\x00" * (link.MAX_PAYLOAD + 1))


class RunnerPlumbingTests(unittest.TestCase):
    def test_default_command_is_unchanged(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on")
        self.assertEqual(cmd[-2:], ["-monitor", "none"])
        self.assertNotIn("-chardev", cmd)
        self.assertNotIn("cp-link", cmd[cmd.index("-M") + 1])

    def test_cp_link_adds_one_server_chardev_and_the_property(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, dmac_model=True,
                           cp_link="/tmp/a6700-cp-link.sock")
        self.assertEqual(cmd[-2:],
                         ["-chardev",
                          "socket,id=chl_2,path=/tmp/a6700-cp-link.sock,"
                          "server=on,wait=off,telnet=off"])
        self.assertTrue(cmd[cmd.index("-M") + 1].endswith(
            ",cp-dmac-model=on,cp-link=chl_2"), cmd[cmd.index("-M") + 1])

    def test_cp_link_refuses_a_second_property_and_bad_paths(self) -> None:
        with self.assertRaises(SystemExit):
            cp.append_cp_link("sony-a6700-cp,cp-image=/x,cp-link=other",
                              "/tmp/a.sock")
        with self.assertRaises(SystemExit):
            cp.append_cp_link("sony-a6700-cp", "/tmp/a,b.sock")

    def test_summary_field_and_command(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            stub = write_qemu_stub(Path(d))
            img = Path(d) / "img.bin"
            img.write_bytes(b"\x00" * 16)
            run = Path(d) / "run"
            orig = cp.QBIN
            cp.QBIN = stub
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    cp.main([str(run), "--image", str(img), "--tomco", "none",
                             "--backup", "none", "--timeout", "2",
                             "--no-hmp-sample", "--cp-dmac-model",
                             "--cp-link", str(Path(d) / "link.sock")])
            finally:
                cp.QBIN = orig
            data = json.loads((run / "summary.json").read_text())
        self.assertEqual(data["cp_link"], str(Path(d) / "link.sock"))
        self.assertEqual(data["cp_link_chardev"], "chl_2")
        cmd = data["command"]
        self.assertEqual(cmd[cmd.index("-chardev") + 1],
                         "socket,id=chl_2,path=" + str(Path(d) / "link.sock") +
                         ",server=on,wait=off,telnet=off")

    def test_stale_non_socket_path_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            stub = write_qemu_stub(Path(d))
            img = Path(d) / "img.bin"
            img.write_bytes(b"\x00" * 16)
            stale = Path(d) / "stale.sock"
            stale.write_text("not a socket")
            orig = cp.QBIN
            cp.QBIN = stub
            try:
                with self.assertRaises(SystemExit) as e:
                    cp.main([str(Path(d) / "run"), "--image", str(img),
                             "--tomco", "none", "--backup", "none",
                             "--no-hmp-sample", "--cp-link", str(stale)])
            finally:
                cp.QBIN = orig
            self.assertIn("refuses to remove a non-socket", str(e.exception))
            self.assertTrue(stale.is_file())

    @unittest.skipUnless(hasattr(socket, "AF_UNIX"),
                         "AF_UNIX sockets are unavailable")
    def test_stale_socket_is_removed_before_the_run(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            stub = write_qemu_stub(Path(d))
            img = Path(d) / "img.bin"
            img.write_bytes(b"\x00" * 16)
            sock_path = Path(d) / "link.sock"
            srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            srv.bind(str(sock_path))
            srv.close()
            self.assertTrue(stat.S_ISSOCK(sock_path.stat().st_mode))
            orig = cp.QBIN
            cp.QBIN = stub
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    cp.main([str(Path(d) / "run"), "--image", str(img),
                             "--tomco", "none", "--backup", "none",
                             "--timeout", "2", "--no-hmp-sample",
                             "--cp-link", str(sock_path)])
            finally:
                cp.QBIN = orig
            # The stub QEMU never binds it, so a successful run leaves no entry.
            self.assertFalse(sock_path.exists())


if __name__ == "__main__":
    unittest.main()
