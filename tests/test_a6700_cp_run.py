"""Tests for the CP runner tools/research/a6700_cp_run.py (parser, options, real runs)."""

import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from cp_qemu_stub import write_qemu_stub
from tools.research import a6700_cp_run as cp

LINE = ("a6700-cp: UNMAPPED write addr=0xf1000004 size=4 val=0x1 pc=0x00108abc\n")


class ParserTests(unittest.TestCase):
    def test_parses_first_unmapped_line(self) -> None:
        self.assertEqual(cp.parse_stop("noise\n" + LINE + LINE.replace("write", "read")),
                         {"kind": "write", "addr": "0xf1000004", "size": 4, "pc": "0x00108abc"})

    def test_no_stop(self) -> None:
        self.assertIsNone(cp.parse_stop("a6700-cp: something else\n"))

    def test_command_has_no_gdbstub(self) -> None:
        image = Path("/x.bin")
        cmd = cp.build_cmd(image, "on")
        # Host paths are spelled by the host: "/x.bin" is not a Windows path.
        self.assertIn(f"sony-a6700-cp,cp-image={image},mmio-stop=on,cp-cores=4", cmd)
        self.assertFalse({"-s", "-S", "-gdb"} & set(cmd))

    def test_loader_and_preload_options(self) -> None:
        preload = ((0xFE040800, Path("/fw/DGU.bin")),
                   (0xFE080000, Path("/fw/MIS.bin")))
        cmd = cp.build_cmd(Path("/x.bin"), "on", loader=True, preload=preload)
        opts = cmd[cmd.index("-M") + 1]
        self.assertIn(",cp-loader=on", opts)
        self.assertIn(f",cp-preload=0xfe040800={preload[0][1]};"
                      f"0xfe080000={preload[1][1]}", opts)
        self.assertNotIn("cp-loader", cp.build_cmd(Path("/x.bin"), "on")[cmd.index("-M") + 1])

    def test_loader_exec_option_keeps_cores_and_adds_loader(self) -> None:
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True)
        opts = cmd[cmd.index("-M") + 1]
        self.assertIn("cp-cores=4", opts)
        self.assertIn(",cp-loader=on,cp-loader-exec=on", opts)
        self.assertEqual(cmd[cmd.index("-smp") + 1], "4")
        # A single-core loader run stays selectable; the loader then releases nobody.
        one = cp.build_cmd(Path("/x.bin"), "on", 1, loader_exec=True)
        self.assertIn("cp-cores=1", one[one.index("-M") + 1])
        self.assertEqual(one[one.index("-smp") + 1], "1")
        # The default a15 command carries neither flag.
        base = cp.build_cmd(Path("/x.bin"), "on")[cmd.index("-M") + 1]
        self.assertNotIn("cp-loader-exec", base)
        self.assertIn("cp-cores=4", base)
        self.assertEqual(cp.build_cmd(Path("/x.bin"), "on")[cmd.index("-smp") + 1], "4")

    def test_pcie_ep_respond_option(self) -> None:
        base = cp.build_cmd(Path("/x.bin"), "on")
        self.assertNotIn("cp-pcie-ep", base[base.index("-M") + 1])
        cmd = cp.build_cmd(Path("/x.bin"), "on", 1, loader_exec=True,
                           pcie_ep_respond=True)
        opts = cmd[cmd.index("-M") + 1]
        self.assertIn(",cp-loader-exec=on,cp-pcie-ep=respond", opts)

    def test_cp_timer_irq_option(self) -> None:
        # The PBL timer compare-match IRQ is opt-in and adds exactly one machine
        # option; the default command must stay byte-identical to earlier receipts.
        base = cp.build_cmd(Path("/x.bin"), "on")[cp.build_cmd(Path("/x.bin"), "on").index("-M") + 1]
        self.assertNotIn("cp-timer-irq", base)
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True)
        opts = cmd[cmd.index("-M") + 1]
        self.assertTrue(opts.endswith(",cp-loader-exec=on,cp-timer-irq=on"), opts)

    def test_cp_dma_window_option(self) -> None:
        # The two PL330 controller pages are opt-in; the default command and the
        # timer-only command must not carry the switch.
        base = cp.build_cmd(Path("/x.bin"), "on")[cp.build_cmd(Path("/x.bin"), "on").index("-M") + 1]
        self.assertNotIn("cp-dma-window", base)
        with_timer = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True)
        self.assertNotIn("cp-dma-window", with_timer[with_timer.index("-M") + 1])
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True,
                           dma_window=True)
        opts = cmd[cmd.index("-M") + 1]
        self.assertTrue(opts.endswith(",cp-timer-irq=on,cp-dma-window=on"), opts)

    def test_cp_aif_window_option(self) -> None:
        # The single AIF/AIC port register page is opt-in and appended last; the
        # default command and the timer+DMA command must not carry the switch.
        base = cp.build_cmd(Path("/x.bin"), "on")[cp.build_cmd(Path("/x.bin"), "on").index("-M") + 1]
        self.assertNotIn("cp-aif-window", base)
        with_dma = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True,
                                dma_window=True)
        self.assertNotIn("cp-aif-window", with_dma[with_dma.index("-M") + 1])
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True,
                           dma_window=True, aif_window=True)
        opts = cmd[cmd.index("-M") + 1]
        self.assertTrue(opts.endswith(",cp-dma-window=on,cp-aif-window=on"), opts)

    def test_cp_aif_window2_option(self) -> None:
        # The CAM1 port register page is a second, independent opt-in appended
        # after --cp-aif-window; the default command and the window-one command
        # must not carry the switch.
        base = cp.build_cmd(Path("/x.bin"), "on")[cp.build_cmd(Path("/x.bin"), "on").index("-M") + 1]
        self.assertNotIn("cp-aif-window2", base)
        with_one = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True,
                                timer_irq=True, dma_window=True, aif_window=True)
        self.assertNotIn("cp-aif-window2", with_one[with_one.index("-M") + 1])
        cmd = cp.build_cmd(Path("/x.bin"), "on", 4, loader_exec=True, timer_irq=True,
                           dma_window=True, aif_window=True, aif_window2=True)
        opts = cmd[cmd.index("-M") + 1]
        self.assertTrue(opts.endswith(",cp-aif-window=on,cp-aif-window2=on"), opts)

    @unittest.skipUnless(cp.DEFAULT_IMAGE.is_file(), "cpapp-b.bin absent")
    def test_pcie_ep_respond_requires_loader_exec(self) -> None:
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit) as e:
            cp.main([str(Path(d) / "run"), "--pcie-ep-respond",
                     "--tomco", "none", "--backup", "none"])
        self.assertIn("--pcie-ep-respond needs --loader-exec", str(e.exception))

    def test_parse_preload_and_dump_mem(self) -> None:
        self.assertEqual(cp.parse_preload(["0x1000=a.bin"]), ((0x1000, Path("a.bin").resolve()),))
        with self.assertRaises(SystemExit):
            cp.parse_preload(["nope"])
        with self.assertRaises(SystemExit):
            cp.parse_preload(["0x1000=a,b.bin"])
        self.assertEqual(cp.parse_dump_mem(["0x19d8070:4:registry"]),
                         (("registry", 0x19D8070, 4),))
        with self.assertRaises(SystemExit):
            cp.parse_dump_mem(["0x10:4:../bad"])

    def test_extra_dump_windows(self) -> None:
        extra = (("registry", 0x019D8070, 4),)
        self.assertEqual(cp.dump_commands(extra)[-1],
                         "pmemsave 0x19d8070 4 registry.bin")


class DumpTests(unittest.TestCase):
    def test_commands(self) -> None:
        self.assertEqual(cp.dump_commands(), [
            "pmemsave 0xc0000 131072 boottime.bin",
            "pmemsave 0xe0000 131072 klog.bin"])

    def test_strings(self) -> None:
        data = b"\x00ab\x00hello world\x01\x02short\x00sixsix\xff"
        self.assertEqual(cp.extract_strings(data), ["hello world", "sixsix"])

    def test_trace_args_only_when_requested(self) -> None:
        log = Path("/r/q.log")
        base = cp.build_cmd(Path("/x"), "on")
        self.assertNotIn("-d", base)
        cmd = cp.build_cmd(Path("/x"), "on", 4, None, None, None, log)
        self.assertEqual(cmd[cmd.index("-d") + 1], "int,guest_errors,cpu_reset")
        self.assertEqual(cmd[cmd.index("-D") + 1], str(log))

    def test_monitor_only_with_dump(self) -> None:
        self.assertIn("none", cp.build_cmd(Path("/x"), "on")[-1])
        self.assertIn("unix:h,server,nowait",
                      cp.build_cmd(Path("/x"), "on", 4, Path("/r/h"))[-1])


class SampleTests(unittest.TestCase):
    def test_parse_pcs(self) -> None:
        text = ("(qemu) x\x1b[K\r\nCPU#0\r\nR12=00000001 R13=01af1fa0 R14=00602480 R15=005f7b1c\r\n"
                "PSR=1\r\nCPU#1\r\nR12=0 R14=00000001 R15=005e94f8\r\n")
        self.assertEqual(cp.parse_pcs(text), {0: "005f7b1c", 1: "005e94f8"})
        self.assertEqual(cp.parse_pcs("CPU#0\r\nR15=0060"), {})


class StallTests(unittest.TestCase):
    A = {"0": "001521fc", "1": "0062556c", "2": "0062556c", "3": "0062556c"}
    B = dict(A, **{"0": "005e94f8"})

    def test_stalled_needs_three_identical_samples(self) -> None:
        self.assertFalse(cp.stalled([self.A, self.A]))
        self.assertFalse(cp.stalled([self.B, self.A, self.A]))
        self.assertTrue(cp.stalled([self.B, self.A, self.A, self.A]))
        self.assertFalse(cp.stalled([self.A, self.A, self.B]))

    def test_parse_regs_has_lr(self) -> None:
        text = "CPU#0\r\nR12=1 R13=2 R14=00625b9c R15=001521fc\r\nPSR=1\r\n"
        self.assertEqual(cp.parse_regs(text), {0: {"pc": "001521fc", "lr": "00625b9c"}})

    def test_default_timeout_is_short_and_sampling_on(self) -> None:
        import io
        import contextlib
        seen = []
        orig = cp.run
        cp.run = lambda a: seen.append(vars(a)) or {
            "exit_status": 0, "verdict": "exited", "stop": None}
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                cp.main(["x"])
                cp.main(["x", "--loader-exec"])
        finally:
            cp.run = orig
        default, exec_mode = seen
        self.assertEqual(default["timeout"], 20)
        self.assertTrue(default["hmp_sample"])
        self.assertEqual(default["sample_interval"], 3)
        self.assertFalse(default["loader_exec"])
        self.assertTrue(exec_mode["loader_exec"])


class CliRefusalTests(unittest.TestCase):
    def test_refuses_existing_rundir(self) -> None:
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit) as e:
            cp.main([d])
        self.assertIn("refusing", str(e.exception))

    def test_refuses_missing_image(self) -> None:
        with tempfile.TemporaryDirectory() as d, self.assertRaises(SystemExit) as e:
            cp.main([str(Path(d) / "run"), "--image", str(Path(d) / "none.bin")])
        self.assertIn("image not found", str(e.exception))

    def test_rejects_bad_mmio_stop(self) -> None:
        with self.assertRaises(SystemExit):
            cp.main(["x", "--mmio-stop", "maybe"])


class SummaryFieldTests(unittest.TestCase):
    def test_cp_aif_window2_summary_field(self) -> None:
        # run() records the effective window switches in summary.json; a stub
        # QEMU binary is enough because the field is written by run() itself
        # and needs no guest execution.
        import contextlib
        import io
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
                             "--no-hmp-sample", "--cp-aif-window2"])
            finally:
                cp.QBIN = orig
            data = json.loads((run / "summary.json").read_text())
        self.assertTrue(data["cp_aif_window2"])
        self.assertFalse(data["cp_aif_window"])
        self.assertFalse(data["cp_dma_window"])
        opts = data["command"][data["command"].index("-M") + 1]
        self.assertIn(",cp-aif-window2=on", opts)
        self.assertNotIn("cp-aif-window=on", opts)


class RealMachineTests(unittest.TestCase):
    def test_loader_exec_contract_is_refused_at_init(self) -> None:
        # cp-loader-exec=on without the loader windows, or with more than one
        # core, must refuse before any guest instruction runs.
        img = str(cp.DEFAULT_IMAGE)
        for opts, smp, msg in (
            ("cp-cores=1,cp-loader-exec=on", "1", "requires cp-loader=on"),
            ("cp-cores=4,cp-loader-exec=on", "4", "requires cp-loader=on"),
            ("cp-cores=1,cp-pcie-ep=respond", "1",
             "cp-pcie-ep=respond requires cp-loader-exec=on"),
        ):
            p = subprocess.run(
                [str(cp.QBIN), "-M", f"sony-a6700-cp,cp-image={img},{opts}",
                 "-smp", smp, "-display", "none", "-serial", "null",
                 "-monitor", "none", "-no-reboot"],
                capture_output=True, text=True, timeout=60)
            self.assertNotEqual(p.returncode, 0, opts)
            self.assertIn(msg, p.stderr, opts)

    def test_real_run_reaches_idle_without_unmapped_or_crash(self) -> None:
        # Observed with 4 cores, GICv2 and the reused a6700-timer: no unmapped access
        # is left in the first 20 s; all cores sit in the OS idle loop (wfi at
        # 0x005e94f4) with no interrupt source (cp-run-004).  Pins "no crash, no
        # UNMAPPED, killed by the timeout"; tighten when the next stop is modelled.
        with tempfile.TemporaryDirectory() as d:
            run = Path(d) / "run"
            s = cp.run(cp.argparse.Namespace(rundir=str(run), image=str(cp.DEFAULT_IMAGE),
                                             timeout=20, mmio_stop="on", cores=4,
                                             dump_klog=False, hmp_sample=False, sample_interval=3, tomco="none", trace_int=False, backup="none"))
            err = (run / "stderr.log").read_text(errors="replace")
            self.assertEqual(json.loads((run / "summary.json").read_text())["cores"], 4)
        self.assertIsNone(s["stop"])
        self.assertTrue(str(s["exit_status"]).startswith("timeout"), s["exit_status"])
        self.assertNotIn("Assertion", err)
        self.assertNotIn("UNMAPPED", err)

    def test_real_run_with_tomco_ends_stalled_in_exception_monitor(self) -> None:
        # Observed (cp-run-016..018): with tomco.txt, the I2C register files and the
        # PL011, core 0 takes a data abort (DFSR 0x7, DFAR 0x10: NULL table pointer
        # at 0x019CA368 read by the Thumb lookup at 0xBCD5B4) and sits in the UART
        # getc poll at 0x1521fc while cores 1-3 park in wfe at 0x62556c.  The runner
        # reports verdict "stalled" (3 identical PC samples).  45 s wall bound: under
        # host load the guest needs longer than 20 s to reach the monitor.
        if not cp.DEFAULT_TOMCO.is_file():
            self.skipTest("tomco.txt absent")
        with tempfile.TemporaryDirectory() as d:
            s = cp.run(cp.argparse.Namespace(rundir=str(Path(d) / "run"),
                                             image=str(cp.DEFAULT_IMAGE), timeout=45,
                                             mmio_stop="on", cores=4, dump_klog=False,
                                             hmp_sample=True, sample_interval=3,
                                             tomco=str(cp.DEFAULT_TOMCO), trace_int=False,
                                             backup="none"))
        self.assertEqual(s["verdict"], "stalled")
        self.assertEqual(s["stop"]["kind"], "stalled")
        self.assertEqual(s["stop"]["pcs"]["0"], "001521fc")

    def test_real_run_with_backup_reaches_init1_device_scan_abort(self) -> None:
        # Observed (cp-run-025/027 with the SCU PLL, clock and pipeline stubs): with
        # tomco.txt and Backup.bin the 14 user init routines all run (boottime log),
        # then task INIT1 takes a data abort (DFSR 0x7, DFAR 0x0) at 0xC0135E in the
        # device-registry lookup while 0x019D8070 is still 0 (FUN_00bffa2e returned
        # nonzero) and parks in the exception monitor at 0x001521FC.  The BK4
        # NULL-table abort seen without Backup.bin is gone.  45 s wall bound.
        if not (cp.DEFAULT_TOMCO.is_file() and cp.DEFAULT_BACKUP.is_file()):
            self.skipTest("tomco.txt or Backup.bin absent")
        with tempfile.TemporaryDirectory() as d:
            s = cp.run(cp.argparse.Namespace(rundir=str(Path(d) / "run"),
                                             image=str(cp.DEFAULT_IMAGE), timeout=45,
                                             mmio_stop="on", cores=4, dump_klog=False,
                                             hmp_sample=True, sample_interval=3,
                                             tomco=str(cp.DEFAULT_TOMCO), trace_int=False,
                                             backup=str(cp.DEFAULT_BACKUP)))
            err = (Path(d) / "run" / "stderr.log").read_text(errors="replace")
        self.assertTrue(s["pc_samples"])
        self.assertEqual(s["verdict"], "stalled")
        self.assertEqual(s["stop"]["pcs"]["0"], "001521fc")
        self.assertNotIn("UNMAPPED", err)
        self.assertEqual(s["backup_sha256"][:8], "63a1f044")


if __name__ == "__main__":
    unittest.main()
