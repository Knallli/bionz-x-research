"""Offline checks for the ILCE-6400 OpenGate v3 test kit (tools/kits/opengate_a6400.py).

No camera, USB, Wi-Fi, SD card, or WSL. Device flows run against SimDriver (SimulatedCamera).
"""
import argparse
import contextlib
import hashlib
import io
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from tools.camera_debugger import ProtocolError
from tools.kits import opengate_a6400 as kit

ROOT = Path(__file__).resolve().parents[1]
CAPTURED_LIBMPR = ROOT / "artifacts" / "dumps" / "a6400-live-lib" / "libmpr.so"


class KitTestCase(unittest.TestCase):
    def setUp(self):
        self.spec = kit.load_mod_spec()
        self.identity = kit.load_identity()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.private = Path(tmp.name)
        self.cam = kit.SimDriver(self.spec, self.identity)

    def ready(self):
        report = kit.check(self.cam, self.spec, self.identity)
        kit.write_receipt(report, self.private)
        return report

    def apply(self, data=b"SMOD-test-v3", confirm=True):
        return kit.apply(self.cam, self.spec, self.identity, data, lambda _q: confirm, self.private)


class TestCycleBuildGate(unittest.TestCase):
    built_bytes = b"fresh OpenGate.mod"

    def setUp(self):
        scratch = ROOT / "artifacts" / "tests"
        scratch.mkdir(parents=True, exist_ok=True)
        workspace = tempfile.TemporaryDirectory(dir=scratch)
        self.addCleanup(workspace.cleanup)
        self.out_dir = Path(workspace.name) / "build"
        self.mod = self.out_dir / "OpenGate.mod"

    def simulate_build(self, cmd, **kwargs):
        self.out_dir.mkdir()
        self.mod.write_bytes(self.built_bytes)
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    def cycle(self, run):
        build_mod = kit.build_mod
        with (
            patch.object(kit, "next_build_dir", return_value=self.out_dir),
            patch.object(kit, "build_mod", side_effect=lambda out: build_mod(out, run=run)),
            patch.object(kit, "_connect") as connect,
            contextlib.redirect_stdout(io.StringIO()),
        ):
            try:
                kit._cycle(argparse.Namespace(build=True), kit.load_mod_spec(), kit.load_identity())
            finally:
                connect.assert_not_called()

    def test_build_verifies_the_fresh_module_for_the_build_target(self):
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append(cmd)
            if cmd[0] == "wsl.exe":
                return self.simulate_build(cmd, **kwargs)
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        mod, steps = kit.build_mod(self.out_dir, run=fake_run)
        self.assertEqual(mod, self.mod)
        digest = hashlib.sha256(self.built_bytes).hexdigest()
        self.assertEqual(steps["mod_sha256"], digest)
        target = "ilce_6400"
        rel_dir = self.out_dir.relative_to(ROOT).as_posix()
        self.assertEqual(calls[0][-3:], [rel_dir, "--target", target])
        self.assertEqual(calls[1], [
            sys.executable, "-m", "tests.test_opengate_v3", "verify-build", "--target", target,
            "--build-dir", rel_dir, "--mod-sha256", digest,
        ])

    def test_cycle_refuses_when_required_verification_cannot_run(self):
        def run(cmd, **kwargs):
            if cmd[0] == "wsl.exe":
                return self.simulate_build(cmd, **kwargs)
            return subprocess.run(cmd, **kwargs)

        with self.assertRaisesRegex(kit.KitError, "(?s)Unicorn gate failed.*skipped="):
            self.cycle(run)

    def test_cycle_refuses_if_verified_module_is_replaced(self):
        def run(cmd, **kwargs):
            if cmd[0] == "wsl.exe":
                return self.simulate_build(cmd, **kwargs)
            self.mod.write_bytes(b"replacement OpenGate.mod")
            return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

        with self.assertRaisesRegex(kit.KitError, "OpenGate.mod changed after the Unicorn gate"):
            self.cycle(run)


class TestModSpec(KitTestCase):
    def test_pinned_v3_spec_targets_libmpr_tkhd_serializer(self):
        self.assertEqual(self.spec.remote_mod, "/tmp_bt/mods/OpenGate.mod")
        self.assertEqual(self.spec.remote_log, "/tmp_bt/mods/opengate_v3.log")
        self.assertEqual(len(self.spec.hooks), 1)
        hook = self.spec.hooks[0]
        self.assertEqual(hook.name, "tkhd_ser_tramp")
        self.assertEqual(hook.lib, "/usr/lib/libmpr.so")
        self.assertEqual(hook.offset, 0x827B24)
        self.assertEqual(hook.ref_va, 0x0796BB24)
        self.assertEqual(hook.stock, bytes.fromhex("2de9f04fb7b004af4ff00008"))

    def test_parse_mod_spec_resolves_hook_va_variable(self):
        script = (
            'if [ "$TARGET" = "ilce_6400_8257" ]; then\n'
            '  HOOK_VA="0x0797afa4"\n'
            'elif [ "$TARGET" = "ilce_6400" ]; then\n'
            '  HOOK_VA="0x0796bb24"\n'
            'fi\n'
            '--hook "${HOOK_VA}:2de9f04fb7b004af4ff00008:tkhd_ser_tramp"\n'
        )
        layout = "07144000-07d32000 r-xp 00000000 fc:0f 22451      /usr/lib/libmpr.so\n"
        parsed = kit.parse_mod_spec(script, layout, target="ilce_6400")
        self.assertEqual(parsed.hooks[0].ref_va, 0x0796BB24)
        self.assertEqual(parsed.hooks[0].offset, 0x827B24)

    def test_parse_mod_spec_refuses_missing_hook(self):
        layout = "07144000-07d32000 r-xp 00000000 fc:0f 22451      /usr/lib/libmpr.so\n"
        with self.assertRaises(kit.KitError):
            kit.parse_mod_spec("# no hooks here\n", layout)

    @unittest.skipUnless(CAPTURED_LIBMPR.is_file(), "captured libmpr.so is local-only")
    def test_captured_camera_libmpr_holds_unique_tkhd_prologue_at_827b24(self):
        data = CAPTURED_LIBMPR.read_bytes()
        for hook in self.spec.hooks:
            self.assertEqual(data[hook.offset:hook.offset + len(hook.stock)], hook.stock, hook.name)
            self.assertEqual(kit.find_unique(data, hook.stock), [hook.offset], hook.name)
            local = kit.locate_hook_local(ROOT, self.identity, hook)
            self.assertEqual(local["found_offset"], f"0x{hook.offset:x}")
            self.assertEqual(local["shift"], "+0x0")


class TestLogParsing(KitTestCase):
    def test_clean_on_cfg_and_off(self):
        on = kit.parse_log_line("OGV3_ON w=000000b0 a=00000000 x=00000000 act=1")
        self.assertEqual(kit.classify_log(on, self.spec)[0], "APPLIED")
        cfg_on = kit.parse_log_line("OGV3_CFG tier=5k1 w=00000005 a=00000000 x=00000000 act=1")
        self.assertEqual(kit.classify_log(cfg_on, self.spec)[0], "APPLIED")
        cfg_off = kit.parse_log_line("OGV3_CFG tier=off w=00000005 a=00000000 x=00000000 act=0")
        self.assertEqual(kit.classify_log(cfg_off, self.spec)[0], "STOCK")
        off = kit.parse_log_line("OGV3_OFF w=000000b0 a=00000000 x=00000000 act=0")
        self.assertEqual(kit.classify_log(off, self.spec)[0], "STOCK")

    def test_any_mismatch_or_error_is_mixed(self):
        for line in (
            "OGV3_ON w=000000af a=00000000 x=00000001 act=0",
            "OGV3_ON err=oril_hdr",
            "OGV3_ON err=mismatch pa=03909e74 cur=0000beef",
            "OGV3_CFG err=open_devmem",
            "OGV3_ON w=000000b0 a=00000000 x=00000000 act=0",
            "OGV3_OFF w=000000b0 a=00000000 x=00000000 act=1",
        ):
            self.assertEqual(kit.classify_log(kit.parse_log_line(line), self.spec)[0], "MIXED", line)

    def test_no_line_is_none(self):
        self.assertEqual(kit.classify_log(kit.last_log_line("garbage\n"), self.spec)[0], "NONE")

    def test_describe_hook_k_4k_and_hd(self):
        h4k = kit.describe_hook_line("HOOK k act=1 w=0f000000 h_in=08700000 h_out=0a000000 r=00000000")
        self.assertIn("3840x2160 -> 3840x2560", h4k)
        hhd = kit.describe_hook_line("HOOK k act=1 w=07800000 h_in=04380000 h_out=05000000 r=00000000")
        self.assertIn("1920x1080 -> 1920x1280", hhd)


class TestRoPageTelemetry(KitTestCase):
    def test_parse_sensor_state_and_lost_camout_v(self):
        raw = struct.pack("<IIIB3x", 0x1F, 0x1F, 0x1F, 16).hex()
        state = kit.parse_ro_page_sensor_state(raw)
        self.assertEqual(state["drive_key"], "0x0000001F")
        self.assertEqual(state["drive_key_name"], "4K24p")
        self.assertEqual(state["mode_idx"], 16)
        self.assertEqual(state["mode_idx_name"], "4K24p")

        ok = kit.parse_ro_page_lost_camout_v("00\n")
        self.assertTrue(ok["ok"])
        bad = kit.parse_ro_page_lost_camout_v("01\n")
        self.assertFalse(bad["ok"])

    def test_ro_page_enforces_devmem_policy_go_gate(self):
        cam = kit.SimDriver(self.spec, self.identity, ro_page_present=True, drive_key=0x44, mode_idx=10)
        # Without go_pages, 0x044B0000 (ALLOWED) is read, 0x04200000 (GO) is skipped
        tel_default = kit.read_ro_page_telemetry(cam)
        self.assertTrue(tel_default["available"])
        self.assertTrue(tel_default["lost_camout_v"]["ok"])
        self.assertTrue(tel_default["sensor_state"]["skipped"])
        self.assertEqual(tel_default["sensor_state"]["policy"], "GO")

        # With explicit go_pages={0x04200000}, sensor_state is read and decoded
        tel_go = kit.read_ro_page_telemetry(cam, go_pages={kit.PA_SENSOR_STATE_PAGE})
        self.assertEqual(tel_go["sensor_state"]["drive_key"], "0x00000044")
        self.assertEqual(tel_go["sensor_state"]["mode_idx"], 10)

    def test_verify_flags_nonzero_lost_camout_v_as_mixed(self):
        cam = kit.SimDriver(self.spec, self.identity, ro_page_present=True, lost_camout_v=1)
        cam.toggle(True)
        report = kit.verify(cam, self.spec, self.identity, ro_page=True)
        self.assertEqual(report.verdict, "MIXED")
        self.assertTrue(any("Lost CAMOUT_V" in r for r in report.reasons), report.reasons)


class TestCheck(KitTestCase):
    def test_stock_camera_is_ready(self):
        self.assertEqual(self.ready().verdict, "READY (stock preflight)")

    def test_wrong_libmpr_sha256_is_not_ready(self):
        self.cam.lib_hashes[kit.LIBMPR_PATH] = "1" * 64
        report = kit.check(self.cam, self.spec, self.identity)
        self.assertEqual(report.verdict, "NOT READY")
        self.assertTrue(any("libmpr.so SHA-256" in r for r in report.reasons))

    def test_shifted_hook_bytes_are_not_ready_with_fix_hint(self):
        cam = kit.SimDriver(self.spec, self.identity, libmpr_shift=-0xF480)
        report = kit.check(cam, self.spec, self.identity)
        self.assertEqual(report.verdict, "NOT READY")
        self.assertTrue(any("hook tkhd_ser_tramp" in r for r in report.reasons))
        for hook in self.spec.hooks:
            fix = f'--hook "0x{hook.ref_va - 0xF480:08x}:{hook.stock.hex()}:{hook.name}"'
            self.assertTrue(any(fix in r for r in report.reasons), fix)

    def test_stale_legacy_mod_conflicts_are_not_ready(self):
        for legacy in ("/tmp_bt/mods/OpenGateA1.mod", "/tmp_bt/mods/OpenGateA2.mod"):
            cam = kit.SimDriver(self.spec, self.identity)
            cam.files[legacy] = b"legacy"
            report = kit.check(cam, self.spec, self.identity)
            self.assertEqual(report.verdict, "NOT READY")
            self.assertTrue(any(legacy in r for r in report.reasons), report.reasons)

    def test_missing_mod_loader_is_not_ready(self):
        self.cam.files.pop(self.identity["mod_loader"]["core"])
        self.assertEqual(kit.check(self.cam, self.spec, self.identity).verdict, "NOT READY")

    def test_check_is_read_only_and_never_touches_devmem(self):
        kit.check(self.cam, self.spec, self.identity)
        writes = [
            c
            for c in self.cam.commands
            if any(w in c.replace("2>/dev/null", "") for w in (">", "rm ", "echo -ne", "dd ", "/dev/mem", "ro_page"))
        ]
        self.assertEqual(writes, [])

    def test_tcp_debugger_without_mem_is_refused_with_a_remedy(self):
        cam = kit.SimDriver(self.spec, self.identity, transport="tcp", ops="info,read,exec,ps")
        with self.assertRaises(kit.KitError) as ctx:
            kit.check(cam, self.spec, self.identity)
        self.assertIn("tcp-debugd-build-8", str(ctx.exception))

    def test_logs_are_read_without_tail(self):
        kit.check(self.cam, self.spec, self.identity)
        self.assertFalse(any(c.startswith("tail ") for c in self.cam.commands))
        self.assertIn(f"read {kit.REMOTE_LOG}", self.cam.commands)


class TestApply(KitTestCase):
    def test_apply_without_a_check_is_refused_and_writes_nothing(self):
        with self.assertRaises(kit.KitError):
            self.apply()
        self.assertNotIn(kit.REMOTE_MOD, self.cam.files)

    def test_apply_after_a_not_ready_check_is_refused(self):
        self.cam.lib_hashes[kit.LIBMPR_PATH] = "2" * 64
        self.ready()
        with self.assertRaises(kit.KitError):
            self.apply()
        self.assertNotIn(kit.REMOTE_MOD, self.cam.files)

    def test_apply_after_restart_is_refused(self):
        self.ready()
        self.cam.uptime = 5.0
        with self.assertRaises(kit.KitError) as ctx:
            self.apply()
        self.assertIn("restarted", str(ctx.exception))

    def test_unconfirmed_apply_writes_nothing(self):
        self.ready()
        with self.assertRaises(kit.KitError):
            self.apply(confirm=False)
        self.assertNotIn(kit.REMOTE_MOD, self.cam.files)

    def test_ready_apply_stages_opengate_mod(self):
        self.ready()
        self.cam.files[kit.REMOTE_MOD] = b"previous mod"
        other_part = "/tmp_bt/mods/.OpenGate.mod.part"
        self.cam.files[other_part] = b"another upload"
        expected = {**self.cam.files, kit.REMOTE_MOD: b"SMOD-bytes-v3"}
        report = self.apply(b"SMOD-bytes-v3")
        self.assertEqual(report.verdict, "STAGED")
        self.assertTrue(report.facts["readback_verified"])
        self.assertEqual(self.cam.files, expected)

    def test_interrupted_staging_preserves_previous_mod(self):
        self.ready()
        self.cam.files[kit.REMOTE_MOD] = b"previous mod"
        before = self.cam.files.copy()

        def interrupted_push(path, data):
            self.cam.files[path] = data[:4]
            raise OSError("link dropped during upload")

        with patch.object(self.cam, "push", side_effect=interrupted_push):
            with self.assertRaisesRegex(OSError, "link dropped"):
                self.apply()

        self.assertEqual(self.cam.files, before)

    def test_corrupt_staging_preserves_previous_mod(self):
        self.ready()
        self.cam.files[kit.REMOTE_MOD] = b"previous mod"
        before = self.cam.files.copy()
        push = self.cam.push

        def corrupt_push(path, data):
            return push(path, b"!" + data[1:])

        with patch.object(self.cam, "push", side_effect=corrupt_push):
            with self.assertRaisesRegex(ProtocolError, "Upload hash mismatch"):
                self.apply()

        self.assertEqual(self.cam.files, before)


class TestVerifyAndPutback(KitTestCase):
    def staged(self):
        self.ready()
        kit.write_receipt(self.apply(b"SMOD-owned-v3"), self.private)

    def test_full_cycle(self):
        self.staged()
        self.cam.toggle(True)
        self.assertEqual(kit.verify(self.cam, self.spec, self.identity).verdict, "APPLIED")
        self.cam.configure(tier="5k1", active=True)
        self.assertEqual(kit.verify(self.cam, self.spec, self.identity).verdict, "APPLIED")
        self.cam.toggle(False)
        report = kit.putback(self.cam, self.spec, self.identity, self.private)
        self.assertEqual(report.verdict, "STOCK")
        self.assertTrue(report.facts["staged_mod_removed"])
        self.assertNotIn(kit.REMOTE_MOD, self.cam.files)

    def test_mismatched_on_is_mixed(self):
        self.staged()
        self.cam.toggle(True, mismatched=3)
        report = kit.verify(self.cam, self.spec, self.identity)
        self.assertEqual(report.verdict, "MIXED")
        self.assertTrue(any("OFF" in n for n in report.notes))
        self.assertIn("klog_tail", report.facts)

    def test_error_on_is_mixed(self):
        self.staged()
        self.cam.toggle(True, error="mismatch")
        report = kit.verify(self.cam, self.spec, self.identity)
        self.assertEqual(report.verdict, "MIXED")
        self.assertTrue(any("error=mismatch" in r for r in report.reasons), report.reasons)

    def test_on_without_hooks_is_mixed(self):
        self.staged()
        self.cam.toggle(True, hooks=False)
        report = kit.verify(self.cam, self.spec, self.identity)
        self.assertEqual(report.verdict, "MIXED")
        self.assertTrue(any("tkhd hook is not installed" in r for r in report.reasons))

    def test_hook_k_lines_after_recording_are_reported(self):
        self.staged()
        self.cam.toggle(True)
        self.cam.record_clip("4k")
        self.cam.record_clip("hd")
        report = kit.verify(self.cam, self.spec, self.identity)
        self.assertEqual(report.verdict, "APPLIED")
        self.assertTrue(any("3840x2160 -> 3840x2560" in n for n in report.notes), report.notes)
        self.assertTrue(any("1920x1080 -> 1920x1280" in n for n in report.notes), report.notes)

    def test_putback_while_on_keeps_the_mod(self):
        self.staged()
        self.cam.toggle(True)
        report = kit.putback(self.cam, self.spec, self.identity, self.private)
        self.assertNotEqual(report.verdict, "STOCK")
        self.assertIn(kit.REMOTE_MOD, self.cam.files)

    def test_putback_leaves_a_foreign_mod_file(self):
        self.cam.files[kit.REMOTE_MOD] = b"someone else's build"
        report = kit.putback(self.cam, self.spec, self.identity, self.private)
        self.assertEqual(report.verdict, "STOCK")
        self.assertIn(kit.REMOTE_MOD, self.cam.files)


class TestExportAndSelftest(KitTestCase):
    def test_export_zips_receipts_logs_and_optional_ro_page(self):
        cam = kit.SimDriver(self.spec, self.identity, ro_page_present=True)
        kit.write_receipt(kit.check(cam, self.spec, self.identity), self.private)
        out = kit.export(cam, self.private, ro_page=True, go_pages={kit.PA_SENSOR_STATE_PAGE})
        with zipfile.ZipFile(out) as zf:
            names = zf.namelist()
            ro_data = json.loads(zf.read("snapshot/ro_page_telemetry.json").decode("utf-8"))
        self.assertTrue(any(n.endswith("check.json") for n in names))
        self.assertIn("snapshot/opengate_v3.log", names)
        self.assertTrue(ro_data["lost_camout_v"]["ok"])
        self.assertEqual(ro_data["sensor_state"]["drive_key"], "0x0000001F")
        self.assertFalse(any("/setting" in c or "Backup" in c for c in cam.commands))

    def test_selftest_runs_full_lifecycle_and_negatives(self):
        steps = kit.selftest(self.spec, self.identity, self.private)
        self.assertEqual(steps[0], "check: READY (stock preflight)")
        self.assertEqual(steps[1], "apply: STAGED")
        self.assertIn("APPLIED", steps[2])
        self.assertTrue(steps[3].startswith("putback after OFF: STOCK"))
        self.assertEqual(steps[4], "verify after putback: STOCK")
        self.assertTrue(steps[5].startswith("export: opengate_a6400-logs-"))
        self.assertIn("MIXED", steps[6])
        self.assertIn("NOT READY", steps[7])
        self.assertIn("NOT READY", steps[8])
        self.assertIn("--hook", steps[9])
        self.assertIn("REFUSED", steps[10])


def make_smod(spec, code=b"\x00\xbf" * 64):
    """Minimal SMOD v2 with the spec's hooks (template = loader jump + fixup word), laid out like pack_mod_v2."""
    from tools.research.reload_mod import fnv1a_32

    hooks = b""
    for i, h in enumerate(spec.hooks):
        tmpl = kit.HOOK_JUMP_PREFIX + struct.pack("<I", 0x609 + 0x10 * i)
        hooks += struct.pack("<IBB2x", h.ref_va, len(h.stock), 8) + h.stock.ljust(16, b"\0") + tmpl.ljust(16, b"\0")
    name = b"OpenGate".ljust(32, b"\0")
    header = (
        struct.pack("<3I", 0x444F4D53, 2, 0)
        + name
        + struct.pack("<6I", len(code), fnv1a_32(code), 0, 0, 0, len(spec.hooks))
    )
    return header + hooks + code


class TestReload(KitTestCase):
    def enabled(self):
        self.ready()
        kit.write_receipt(self.apply(make_smod(self.spec, b"\x01\xbf" * 64)), self.private)
        self.cam.toggle(True)

    def run_reload(self, ok=True, data=None):
        data = data or make_smod(self.spec)
        return kit.reload(
            self.cam,
            self.spec,
            self.identity,
            data,
            lambda _q: True,
            timeout=5,
            wait=lambda _s: self.cam.core_consumes_reload(ok),
            say=lambda _m: None,
        )

    def test_reload_swaps_the_enabled_copy_and_checks_hooks_and_code(self):
        self.enabled()
        report = self.run_reload()
        self.assertEqual(report.verdict, "RELOADED", report.reasons)
        self.assertTrue(report.facts["hooks_point_to_new_copy"])
        self.assertTrue(report.facts["resident_code_matches_file"])
        self.assertNotIn(kit.RELOAD_REQ, self.cam.files)

    def test_refused_reload_reports_the_loader_log(self):
        self.enabled()
        report = self.run_reload(ok=False)
        self.assertEqual(report.verdict, "RELOAD REFUSED")
        self.assertTrue(any("refused" in line for line in report.facts["loader_log_tail"]))

    def test_reload_needs_an_enabled_mod(self):
        with self.assertRaises(kit.KitError):
            self.run_reload()
        self.assertNotIn(kit.RELOAD_REQ, self.cam.files)

    def test_reload_refuses_a_mod_with_other_hook_targets(self):
        self.enabled()
        data = bytearray(make_smod(self.spec))
        data[68:72] = (0x0797AFA4).to_bytes(4, "little")  # 8.2.5.7 retail VA instead of 8.2.6.0
        with self.assertRaises(kit.KitError):
            self.run_reload(data=bytes(data))


class TestWatch(KitTestCase):
    def test_watch_follows_toggle_and_logs_until_applied(self):
        self.ready()
        kit.write_receipt(self.apply(), self.private)
        said = []
        actions = iter([lambda: None, lambda: self.cam.toggle(True)])

        def wait(_s):
            next(actions, lambda: None)()

        result = kit.watch(
            lambda: contextlib.nullcontext(self.cam),
            self.spec,
            until="APPLIED",
            wait=wait,
            say=said.append,
            max_polls=10,
        )
        self.assertTrue(result["reached"])
        self.assertTrue(any("REACHED" in s for s in said))
        self.assertTrue(any("log=APPLIED hooks[tkhd_ser_tramp=hooked]" in s for s in said), said)

    def test_watch_reports_a_restart(self):
        said = []
        steps = iter([lambda: setattr(self.cam, "uptime", 3.0)])
        result = kit.watch(
            lambda: contextlib.nullcontext(self.cam),
            self.spec,
            wait=lambda _s: next(steps, lambda: None)(),
            say=said.append,
            max_polls=3,
        )
        self.assertEqual(result["restarts"], 1)
        self.assertTrue(any("RESTART" in s for s in said))


class TestIdentity(unittest.TestCase):
    def test_identity_pins_are_well_formed(self):
        identity = kit.load_identity()
        self.assertIn(kit.LIBMPR_PATH, identity["libraries"])
        for path, pin in identity["libraries"].items():
            self.assertTrue(path.startswith("/usr/lib/"))
            self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$")
            self.assertGreater(pin["bytes"], 0)
        self.assertFalse(identity["avcam"]["read_by_check"])


if __name__ == "__main__":
    unittest.main()
