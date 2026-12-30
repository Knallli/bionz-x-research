"""Real-QEMU receipts for the CamCore frame events (cp-camcore-events), driven over qtest (no guest code).

With the sensor awake (register 0x019E = 1, sent as a P2S frame), the link start word 0xF34906D0 set, a lane
enabled (0xF3490670, cleared through +0x674 by the stop) and the MTG CAM0_1 camera V running, each frame sets CLV PIG start/end (0xF3Cn0068 bits 26/27, INTID 0x34) and CamLV PIG
start/end (0xF3580794 bits 28/29, INTID 0x6A) where enabled, and at the frame end clears GO of the on-chip ports
(format bit 11 or 12) and of a DRAM write port after writing the test-pattern scene into its buffer.
Without the sensor or with the option off nothing happens. The line levels are read in the GIC pending registers.

Run deliberately: A6700_QEMU_TESTS=1, QBIN pointing at a binary with cp-camcore-events.
"""

import os
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp
from tests.test_a6700_cpjpeg_qtest import Qtest

LINK, P2S, MTG = 0xF3490000, 0xF4800000, 0xF5410000
CLV = (0xF3C10000, 0xF3C20000, 0xF3C30000)
PIG, PIG_EN = 0xF3580794, 0xF3580798
PEND_34 = (0xF13A1204, 1 << (0x34 - 32))
PEND_6A = (0xF13A120C, 1 << (0x6A - 96))
LINK_PORT, IIB_PORT, SMALL_PORT = 0xF3C22200, 0xF3C11400, 0xF3C32480
FRAME_NS = 40_000_000


@unittest.skipUnless(os.environ.get("A6700_QEMU_TESTS") == "1",
                     "real-QEMU receipts; set A6700_QEMU_TESTS=1 to run")
class CpCamcoreEventsQtest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.err = Path(self.tmp.name) / "stderr.log"

    def q(self, extra=""):
        q = Qtest(cp.QBIN, f"sony-a6700-cp,cp-image={cp.DEFAULT_IMAGE}{extra}", self.err)
        self.addCleanup(q.close)
        return q

    def step(self, q, ns):
        q.assertok(q.cmd(f"clock_step {ns}"))

    def wake_sensor(self, q):
        q.w32(P2S + 0x300, 1)
        q.w32(P2S + 0x340, 0x01810481)          # {81 04 81 01}
        q.w32(P2S + 0x344, 0x0000019E)          # {9E 01 00}
        q.w32(P2S + 0x800, 0)
        self.step(q, 1_000_000)

    def arm(self, q):
        for base in CLV:
            q.w32(base + 0x70, 0x0C000000)
        q.w32(PIG_EN, 0x30000000)
        q.w32(LINK_PORT, 0x1803)
        q.w32(IIB_PORT, 0x50803)
        for head in (CLV[0], CLV[2]):
            q.w32(head + 0x400, 1)              # head run
        q.w32(MTG + 0x888, 0x80000000 | 900899)  # CAM0_1 on, 33.4 ms

    def start_link(self, q):
        q.w32(LINK + 0x670, 1)                  # lane enable set (0x38DDB8), then Link::start
        q.w32(LINK + 0x6D0, 1)

    def test_camera_v_toggles_the_field_bit(self):
        q = self.q()
        q.w32(MTG + 0x888, 0x80000000 | 900899)  # CAM0_1 on: 900,900 counts of 54 MHz, 16.68 ms
        seen = []
        for ns in (16_700_000, 16_700_000, 16_700_000):  # one camera V each
            self.step(q, ns)
            seen.append(q.r32(MTG + 0x800) >> 14 & 1)
        self.assertEqual(seen, [1, 0, 1])

    def test_link_stop_ends_events(self):
        q = self.q()
        self.wake_sensor(q)
        self.start_link(q)
        self.arm(q)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(PIG), 0x30000000)
        q.w32(LINK + 0x674, 1)                  # lane enable clear (0x96FFA0), then Link::stop
        q.w32(LINK + 0x6D0, 1)
        q.w32(PIG, 0x30000000)
        for base in CLV:
            q.w32(base + 0x68, 0x0C000000)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(PIG), 0)
        for base in CLV:
            self.assertEqual(q.r32(base + 0x68), 0)

    def test_port_of_stopped_stage_keeps_go(self):
        q = self.q()
        self.wake_sensor(q)
        self.start_link(q)
        self.arm(q)
        q.w32(CLV[0] + 0x400, 0)                # L0 head not running
        q.w32(CLV[1] + 0x70, 0)                 # L1 frame events off
        q.w32(0xF3C11480, 0x11803)
        q.w32(0xF3C32200, 0x21803)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(0xF3C11480) & 1, 1)
        self.assertEqual(q.r32(LINK_PORT) & 1, 1)
        self.assertEqual(q.r32(0xF3C32200) & 1, 0)      # L2 is started

    def dram_port(self, q, port, lb, lines, lo, hi=0x3FE):
        q.w32(port + 0x18, hi)                          # space 3 = eSRAM
        q.w32(port + 0x20, lo)
        q.w32(port + 0x24, lb)
        q.w32(port + 0x2C, lines - 1)
        q.w32(port, 3)

    def run_frames(self, q):
        self.wake_sensor(q)
        self.start_link(q)
        self.arm(q)
        self.step(q, 2 * FRAME_NS)

    def test_dram_port_gets_the_scene_then_ends(self):
        q = self.q(",cp-loader=on")                             # maps the eSRAM windows
        lo, lb, lines = 0x8F0000, 256, 170
        self.dram_port(q, SMALL_PORT, lb, lines, lo)
        self.run_frames(q)
        self.assertEqual(q.r32(SMALL_PORT) & 1, 0)
        pic = q.read(0xFE000000 + lo, lb * lines)

        def at(x, y):
            return pic[y * lb + x]

        # 8 bars, each 32 pixels wide: white, yellow, cyan, green, magenta, red, blue, black
        for k, luma in enumerate((255, 237, 201, 182, 73, 54, 18, 0)):
            self.assertAlmostEqual(at(32 * k + 16, 60), luma, delta=1, msg=f"bar {k}")
        for x, luma in ((4, 4), (128, 128), (251, 250)):        # grey ramp in the lower third
            self.assertAlmostEqual(at(x, 150), luma, delta=2, msg=f"ramp {x}")
        for x, y in ((0, 150), (255, 150), (128, 169)):         # the white frame
            self.assertEqual(at(x, y), 255, msg=f"frame {x},{y}")
        self.assertEqual(at(5, 16), 0)                          # the corner mark on the white bar
        self.assertEqual(at(12, 16), 255)                       # and not mirrored

    def test_display_strips_form_one_picture(self):
        q = self.q(",cp-loader=on")
        lo, lines = 0x800000, 682
        for port, off in ((0xF3C91380, 0), (0xF3D91380, 512)):  # DSTLV0/1 W ports: 512 bytes at pitch 1024
            q.w32(port + 0x18, 0x3FE)
            q.w32(port + 0x20, lo + off)
            q.w32(port + 0x24, 512)
            q.w32(port + 0x28, 512)
            q.w32(port + 0x2C, lines - 1)
            q.w32(port, 3)
        q.w32(0xF3C32300 + 0x18, 0x3FE)                         # ch44, a DRAM read port
        q.w32(0xF3C32300 + 0x20, lo)
        q.w32(0xF3C32300 + 0x24, 256)
        q.w32(0xF3C32300, 3)
        self.run_frames(q)
        for port in (0xF3C91380, 0xF3D91380, 0xF3C32300):
            self.assertEqual(q.r32(port) & 1, 0, hex(port))
        row = q.read(0xFE000000 + lo + 200 * 1024, 1024)
        # 8 bars over both strips, as (Y0, Cb, Cr) 4-bit codes of a pixel pair: (Y0 << 4 | Cb), (Y1 << 4 | Cr)
        bars = ((15, 8, 8), (14, 1, 9), (12, 10, 1), (11, 3, 2), (4, 13, 14), (3, 6, 15), (1, 15, 7), (0, 8, 8))
        for k, bar in enumerate(bars):
            first, second = row[128 * k + 64], row[128 * k + 65]
            self.assertEqual((first >> 4, first & 15, second & 15), bar, f"bar {k}")

    def test_port_of_stopped_stage_writes_nothing(self):
        q = self.q(",cp-loader=on")
        q.w32(0xFE8F0000, 0x5A5A5A5A)
        self.dram_port(q, SMALL_PORT, 256, 170, 0x8F0000)
        self.wake_sensor(q)
        self.start_link(q)
        self.arm(q)
        q.w32(CLV[2] + 0x400, 0)                        # L2 head not running
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(SMALL_PORT) & 1, 1)
        self.assertEqual(q.r32(0xFE8F0000), 0x5A5A5A5A)

    def test_dram_port_outside_ram_keeps_go(self):
        q = self.q(",cp-loader=on")
        q.w32(0xFE8F0000, 0x5A5A5A5A)
        self.dram_port(q, SMALL_PORT, 256, 170, 0xF00000)       # past the mapped eSRAM
        self.run_frames(q)
        self.assertEqual(q.r32(SMALL_PORT) & 1, 1)
        self.assertEqual(q.r32(0xFE8F0000), 0x5A5A5A5A)
        self.assertIn("keeps GO: address is not backed by memory", self.err.read_text())

    def test_frame_events_and_clear(self):
        q = self.q()
        self.wake_sensor(q)
        self.start_link(q)
        self.arm(q)
        self.step(q, 2 * FRAME_NS)
        for base in CLV:
            self.assertEqual(q.r32(base + 0x68), 0x0C000000)
        self.assertEqual(q.r32(PIG), 0x30000000)
        self.assertEqual(q.r32(LINK_PORT) & 1, 0)
        self.assertEqual(q.r32(IIB_PORT) & 1, 0)        # on-chip buffer: no memory to write
        for reg, bit in (PEND_34, PEND_6A):
            self.assertEqual(q.r32(reg) & bit, bit)
        q.w32(MTG + 0x888, 0)
        for base in CLV:
            q.w32(base + 0x68, 0x0C000000)
            self.assertEqual(q.r32(base + 0x68), 0)
        q.w32(PIG, 0x30000000)
        self.assertEqual(q.r32(PIG), 0)
        for reg, bit in (PEND_34, PEND_6A):
            self.assertEqual(q.r32(reg) & bit, 0)

    def test_dstlv_port_ends_raise_the_job_interrupt(self):
        q = self.q(",cp-loader=on")
        stat, enable = 0xF3C91000, 0xF3C91008
        pend = (0xF13A1208, 1 << (0x42 - 64))
        q.w32(enable, 0xF00F)
        q.w32(0xF3C91200, 0x1803)                       # R0, line link
        self.dram_port(q, 0xF3C91380, 512, 4, 0x800000)         # W0
        self.run_frames(q)
        self.assertEqual(q.r32(stat), 0x1001)           # nibble 0 (R0) and nibble 3 (W0)
        self.assertEqual(q.r32(pend[0]) & pend[1], pend[1])
        q.w32(stat, 0x000F)                             # write 1 to clear, W0 still pending
        self.assertEqual(q.r32(stat), 0x1000)
        self.assertEqual(q.r32(pend[0]) & pend[1], pend[1])
        q.w32(stat, 0xF000)
        self.assertEqual(q.r32(pend[0]) & pend[1], 0)

    def test_load_requests_are_taken(self):
        q = self.q()
        # CamHead L0, CamNrs L2, CamCas, IIF units 0 and 3, FopdTrig, ZpdPre: the next start refuses while 1
        for load in (0xF3C10410, 0xF3C30410, 0xF3C20610, 0xF3481C10, 0xF3481F10, 0xF358051C, 0xF5800C10):
            q.w32(load, 1)
            self.assertEqual(q.r32(load) & 1, 0, hex(load))

    def test_disabled_bits_raise_nothing(self):
        q = self.q()
        self.wake_sensor(q)
        q.w32(LINK + 0x6D0, 1)
        q.w32(MTG + 0x888, 0x80000000 | 900899)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(CLV[0] + 0x68), 0)
        self.assertEqual(q.r32(PIG), 0)

    def test_sensor_asleep_or_link_down(self):
        q = self.q()
        self.arm(q)
        q.w32(LINK + 0x6D0, 1)
        self.step(q, 2 * FRAME_NS)                      # sensor asleep
        self.assertEqual(q.r32(CLV[0] + 0x68), 0)
        q.w32(LINK + 0x6D0, 0)
        self.wake_sensor(q)
        self.step(q, 2 * FRAME_NS)                      # link not started
        self.assertEqual(q.r32(PIG), 0)
        self.assertEqual(q.r32(LINK_PORT) & 1, 1)

    def test_off_is_plain_storage(self):
        q = self.q(",cp-camcore-events=off")
        self.wake_sensor(q)
        q.w32(LINK + 0x6D0, 1)
        self.arm(q)
        self.step(q, 2 * FRAME_NS)
        self.assertEqual(q.r32(CLV[0] + 0x68), 0)
        self.assertEqual(q.r32(LINK_PORT) & 1, 1)
        q.w32(CLV[0] + 0x68, 5)
        self.assertEqual(q.r32(CLV[0] + 0x68), 5)


if __name__ == "__main__":
    unittest.main()
