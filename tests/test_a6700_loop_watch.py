"""loop_watch plugin plumbing (E9501): spec validation, -plugin argument, runner command lines, summary."""
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700_cp_run as cp
from tools.research import a6700_run as r
from tools.research import a6700_runctl_run as rcr


class LoopWatchSpecTests(unittest.TestCase):
    def test_empty_spec_means_plugin_defaults(self):
        self.assertEqual(rcr.parse_loop_watch_spec(""), [])
        self.assertEqual(rcr.parse_loop_watch_spec(None), [])

    def test_valid_spec_keeps_order_and_colon_lists(self):
        toks = rcr.parse_loop_watch_spec("w=50M,k=8,allow=0xffffff8000558488:0xbd7c3c,action=stop")
        self.assertEqual(toks, ["w=50M", "k=8", "allow=0xffffff8000558488:0xbd7c3c", "action=stop"])

    def test_runner_owns_out_and_unknown_keys_are_refused(self):
        with self.assertRaises(SystemExit):
            rcr.parse_loop_watch_spec("out=/tmp/x")
        with self.assertRaises(SystemExit):
            rcr.parse_loop_watch_spec("bogus=1")
        with self.assertRaises(SystemExit):
            rcr.parse_loop_watch_spec("w")

    def test_ff_spec_needs_ram_ranges_and_checks_values(self):
        toks = rcr.parse_loop_watch_spec("action=ff,ram=ffffff8008000000-ffffff8009000000:"
                                         "0xffffffc000000000-0xffffffc100000000,stores=fixpoint,"
                                         "mmio=0xf5500000,ffset=16,skiplog=100")
        self.assertEqual(toks[0], "action=ff")
        self.assertEqual(len(toks), 6)
        for bad in ("action=ff",                                   # ram= is required
                    "action=ff,ram=ffff-1000",                     # hi <= lo
                    "action=ff,ram=xyz-ffff",                      # not hex
                    "action=ff,ram=1000-2000,mmio=0xf5500004",     # mmio page not 4 KiB aligned
                    "action=ff,ram=1000-2000,stores=some",         # unknown store rule
                    "action=skip",                                 # unknown action
                    "ram=1000-2000",                               # ff-only key without action=ff
                    "action=stop,stores=fixpoint"):
            with self.assertRaises(SystemExit, msg=bad):
                rcr.parse_loop_watch_spec(bad)

    def test_plugin_arg_and_comma_refusal(self):
        arg = rcr.loop_watch_plugin_arg(Path("/p/libloop_watch.so"), ["w=1M"], Path("/run/loop_watch.log"))
        self.assertEqual(arg, "/p/libloop_watch.so,w=1M,out=/run/loop_watch.log")
        with self.assertRaises(ValueError):
            rcr.loop_watch_plugin_arg(Path("/p,q/lib.so"), [], Path("/o"))


class LoopWatchCommandTests(unittest.TestCase):
    def test_ap_command_is_unchanged_by_default_and_adds_one_plugin_when_asked(self):
        base = r.build_qemu_cmd(Path("/x"), Path("/x/emmc.qcow2"), "a=on", False, False)
        self.assertNotIn("-plugin", base)
        on = r.build_qemu_cmd(Path("/x"), Path("/x/emmc.qcow2"), "a=on", False, False,
                              loop_watch=(Path("/p/libloop_watch.so"), ["w=10M"]))
        self.assertEqual(on[on.index("-plugin") + 1], "/p/libloop_watch.so,w=10M,out=/x/loop_watch.log")
        self.assertEqual([a for a in on if a not in ("-plugin", on[on.index("-plugin") + 1])], base)

    def test_loop_watch_follows_the_gate_plugin(self):
        cmd = r.build_qemu_cmd(Path("/x"), Path("/x/emmc.qcow2"), "a=on", False, False,
                               pc_gates=(Path("/p/lib.so"), Path("/g/gates.txt")),
                               loop_watch=(Path("/p/libloop_watch.so"), []))
        plugins = [cmd[i + 1] for i, a in enumerate(cmd) if a == "-plugin"]
        self.assertEqual(len(plugins), 2)
        self.assertTrue(plugins[0].startswith("/p/lib.so,gates="))
        self.assertEqual(plugins[1], "/p/libloop_watch.so,out=/x/loop_watch.log")

    def test_cp_command_default_off_and_opt_in(self):
        base = cp.build_cmd(Path("/x.bin"), "on")
        self.assertNotIn("-plugin", base)
        on = cp.build_cmd(Path("/x.bin"), "on", loop_watch=(Path("/p/libloop_watch.so"), ["k=4"]),
                          loop_watch_out=Path("/run/loop_watch.log"))
        self.assertEqual(on[on.index("-plugin") + 1], "/p/libloop_watch.so,k=4,out=/run/loop_watch.log")


class LoopWatchSummaryTests(unittest.TestCase):
    def test_summary_block_has_plugin_hash_args_and_report(self):
        with tempfile.TemporaryDirectory() as d:
            plugin = Path(d) / "libloop_watch.so"
            plugin.write_bytes(b"x")
            log = Path(d) / "loop_watch.log"
            log.write_text("START w=1\nSPIN id=1 vcpu=0 icount=5\nLEAVE id=1 vcpu=0\n"
                           "SUMMARY windows=3 reported=1 total_icount=9\n")
            b = rcr.loop_watch_summary(plugin, ["w=1"], log)
            self.assertEqual(b["plugin_sha256"], rcr.sha256_file(plugin))
            self.assertEqual(b["args"], ["w=1"])
            self.assertEqual(b["summary"]["reported"], "1")
            self.assertEqual(len(b["lines"]), 2)
            self.assertTrue(rcr.loop_watch_summary(plugin, [], Path(d) / "none")["log_missing"])

    def test_ff_lines_are_counted_and_ff_reports_kept_apart(self):
        with tempfile.TemporaryDirectory() as d:
            plugin = Path(d) / "libloop_watch.so"
            plugin.write_bytes(b"x")
            log = Path(d) / "loop_watch.log"
            log.write_text("START action=ff\nSPIN id=1 vcpu=0\nFFSET id=1 vcpu=0 head=0x10\n"
                           "FFREAD id=1 vcpu=0 rs=1 loads=0x20/8 stores=none\n"
                           + "FF id=1 vcpu=0 seq=1 skipped=47\n" * 3
                           + "FFREFUSE id=1 vcpu=0 reason=store\nLEAVE id=1 vcpu=0\n"
                           "FFSUM id=1 vcpu=0 skips=3\nSUMMARY windows=2 ff_skips=3\n")
            b = rcr.loop_watch_summary(plugin, ["action=ff"], log)
            self.assertEqual(b["ff_skip_lines"], 3)
            self.assertEqual([l.split()[0] for l in b["ff"]], ["FFSET", "FFREFUSE", "FFSUM"])
            self.assertEqual(len(b["ff_reads"]), 1)
            self.assertEqual([l.split()[0] for l in b["lines"]], ["SPIN", "LEAVE"])
            self.assertEqual(b["summary"]["ff_skips"], "3")


if __name__ == "__main__":
    unittest.main()
