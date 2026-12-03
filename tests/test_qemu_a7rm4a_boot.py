"""ILCE-7RM4A 1.13 first boot on sony-a7rm4a: the four opt-in contracts it needs (E0812).

Each register below is one this body's own firmware polls; the exit condition was read from
its own images, never copied from another body:

* kernel ``vmlinux.bin`` 8d028964..., CRCDC update at 0x6011FA94: writes 1 to 0xF2A31000+0x30,
  then polls bit 0 until it clears;
* kernel ``pcie_ctl_init`` 0x60122E90 stores DBI 0xF0140000 / 0xF0180000 and ctrl = DBI +
  0x20000; ``pcie_ctl_start`` 0x60122B24 tests ctrl bit 30 at 0x60122BB4, else BUG at pcie_ctl.c:428;
* ``av-cam.bin`` 44e0c17b..., pollingWait_Denali_0E8 0x637A3328 reads 0xFC01C0E8 directly
  (masks 0x8 and 0x10000), pollingWait_DdyPhy_F20 0x637A3368 waits for bit 0 clear, and
  pollingWait_Denali_060 0x637A33A8 waits for (value & 0x3F0000) == 0x240000 after the
  command 0x066 (0x637A40A8) or 0x330000 after 0x16E (0x637A4096).

The default machine must still leave every one of them unanswered (no silent success).
"""

from __future__ import annotations

import subprocess
import unittest

from tests import test_qemu_liveview
from tests.test_qemu_emmc import NATIVE_AVAILABLE, QEMU

CRCDC_CTRL = 0xF2A31000 + 0x30
PCIE_CTRL = (0xF0140000 + 0x20000, 0xF0180000 + 0x20000)
PCIE_LINK_UP = 1 << 30
DENALI_INT_STATUS = 0xFC01C0E8
DENALI_0E8_MASKS = (0x8, 0x10000)
DDYPHY_F20 = 0xFC02CF20
DENALI_LP = 0xFC01C060
LP_STATE_MASK = 0x003F0000
LP_COMMANDS = {0x066: 0x240000, 0x16E: 0x330000}
BOOT = "sony-a7rm4a,crcdc-model=on,pcie-linkup=on,dfe-ddr-ready=on,dfe-ddr-lp=on"


@unittest.skipUnless(NATIVE_AVAILABLE, "Optional WSL/Linux sony-a6400 QEMU build absent")
class QemuA7rm4aBootContractTests(unittest.TestCase):
    start_qtest = test_qemu_liveview.QemuLiveViewPipelineTests.start_qtest
    _stop_proc = test_qemu_liveview.QemuLiveViewPipelineTests._stop_proc
    qtest = test_qemu_liveview.QemuLiveViewPipelineTests.qtest

    def session(self, machine):
        proc, _ = self.start_qtest(machine)
        pending = [b""]
        return lambda text: self.qtest(proc, pending, text)

    def test_the_boot_options_answer_every_poll(self) -> None:
        q = self.session(BOOT)
        q(f"writel {CRCDC_CTRL:#x} 1")
        self.assertEqual(q(f"readl {CRCDC_CTRL:#x}") & 1, 0)
        for ctrl in PCIE_CTRL:
            self.assertTrue(q(f"readl {ctrl:#x}") & PCIE_LINK_UP, hex(ctrl))
        status = q(f"readl {DENALI_INT_STATUS:#x}")
        for mask in DENALI_0E8_MASKS:
            self.assertTrue(status & mask, hex(mask))
        q(f"writel {DDYPHY_F20:#x} 1")
        self.assertEqual(q(f"readl {DDYPHY_F20:#x}") & 1, 0)
        for command, state in LP_COMMANDS.items():
            q(f"writel {DENALI_LP:#x} {command:#x}")
            self.assertEqual(q(f"readl {DENALI_LP:#x}") & LP_STATE_MASK, state)

    def test_the_default_machine_leaves_every_poll_unanswered(self) -> None:
        q = self.session("sony-a7rm4a")
        q(f"writel {CRCDC_CTRL:#x} 1")
        self.assertEqual(q(f"readl {CRCDC_CTRL:#x}") & 1, 1)
        for ctrl in PCIE_CTRL:
            self.assertFalse(q(f"readl {ctrl:#x}") & PCIE_LINK_UP, hex(ctrl))
        status = q(f"readl {DENALI_INT_STATUS:#x}")
        for mask in DENALI_0E8_MASKS:
            self.assertFalse(status & mask, hex(mask))
        q(f"writel {DDYPHY_F20:#x} 1")
        self.assertEqual(q(f"readl {DDYPHY_F20:#x}") & 1, 1)
        for command in LP_COMMANDS:
            q(f"writel {DENALI_LP:#x} {command:#x}")
            self.assertEqual(q(f"readl {DENALI_LP:#x}") & LP_STATE_MASK, 0)

    def test_the_body_reports_its_own_profile(self) -> None:
        result = subprocess.run(
            [str(QEMU), "-M", "help"], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0)
        line = next(l for l in result.stdout.splitlines() if l.startswith("sony-a7rm4a "))
        self.assertIn("ILCE-7RM4A", line)


if __name__ == "__main__":
    unittest.main()
