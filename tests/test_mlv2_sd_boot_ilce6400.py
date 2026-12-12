"""Tests for ILCE-6400 FW 2.00 (8.2.6.0) standalone SD-card auto-boot and installer."""
from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile
import unittest
from unittest import mock

from project_paths import PROJECT_ROOT
from tools.research import a6400_sd_boot_install as inst6400
from tools.research import package_mlv2_sd

MLV2 = PROJECT_ROOT / "tools" / "native_camera" / "mlv2"
WORKER = MLV2 / "sd_boot_ilce6400.sh"


def _make_fw200_sd_build(
    build_dir: Path,
    *,
    shim_addr: int = 0x05662800,
    include_usb_mod: bool = False,
    include_arrivederci: bool = False,
) -> dict[str, object]:
    (build_dir / "companion").mkdir(parents=True, exist_ok=True)
    (build_dir / "card").mkdir(parents=True, exist_ok=True)
    (build_dir / "build.json").write_text(
        json.dumps({"shim": {"addr": hex(shim_addr)}, "core": {"sha256": "0" * 64}}),
        encoding="utf-8",
    )
    buf = io.BytesIO()
    members = {
        "guard": b"\x7fELFGUARD_FW200",
        "mlv2.req": b"ML2QREQ",
        "core.bin": b"MLCRCORE",
        "MenuTouchFull.mod": b"SMODMTF",
        "ModsTabIcon.rle": b"RLEICON",
    }
    if include_usb_mod:
        members["UsbStreamingTest.mod"] = b"SMODUSB"
    if include_arrivederci:
        members["Arrivederci.mod"] = b"SMODARRI"
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for name, data in members.items():
            ti = tarfile.TarInfo(name)
            ti.size = len(data)
            ti.mode = 0o600
            tf.addfile(ti, io.BytesIO(data))
    tar_bytes = buf.getvalue()
    tar_sha = inst6400.sha256_bytes(tar_bytes)
    (build_dir / "card" / "MLV2.TAR").write_bytes(tar_bytes)
    (build_dir / "companion" / inst6400.HOOK_NAME).write_bytes(b"\x7fELF\x01\x01\x01" + b"\x00" * 57 + b"HOOKSO")
    (build_dir / "companion" / inst6400.READER_NAME).write_bytes(b"\x7fELF\x01\x01\x01" + b"\x00" * 57 + b"CARDREAD")
    (build_dir / "companion" / inst6400.SCRIPT_NAME).write_bytes(
        f"#!/bin/sh\nset -- {tar_sha}\necho ok\n".encode("ascii")
    )
    return {"tar_bytes": tar_bytes, "tar_sha": tar_sha}


class SdBootIlce6400WorkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.text = WORKER.read_text(encoding="ascii")

    @unittest.skipUnless(os.name != "nt" and shutil.which("sh"), "no POSIX sh on this host")
    def test_posix_syntax(self) -> None:
        subprocess.run(["sh", "-n", str(WORKER)], check=True)

    def test_dynamic_pid_and_guards(self) -> None:
        self.assertIn("find_im_pid()", self.text)
        self.assertNotIn("/proc/149", self.text)
        self.assertIn("timeout 1", self.text)
        self.assertIn("timeout -t 8", self.text)
        self.assertIn("mount -t tmpfs -o size=4096k tmpfs /tmp_bt", self.text)
        self.assertIn("MLV2_SD_INSTALLED", self.text)
        self.assertIn("MLV2_SD_PACKAGE_UNAVAILABLE", self.text)
        self.assertIn("MLV2_SD_REACTIVATED", self.text)

    def test_hook_and_build_wiring(self) -> None:
        hook = (MLV2 / "sd_boot_hook.c").read_text(encoding="ascii")
        self.assertIn("MLV2_TARGET_ILCE6400_STANDALONE", hook)
        self.assertIn('#define DISABLE_FLAG    "/setting/disable_sd_boot"', hook)
        build = (MLV2 / "build_wsl.sh").read_text(encoding="ascii")
        self.assertIn("MLV2_TARGET_ILCE6400_STANDALONE=1", build)

    def test_package_ilce6400_uses_standalone_worker_and_excludes_arrivederci(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bdir = Path(tmp)
            for name, data in (("mlv2_guard_arm", b"G"), ("mlv2.req", b"R"), ("core.bin", b"C")):
                (bdir / name).write_bytes(data)
            res = package_mlv2_sd.build_mlv2_sd_package(bdir, target="ilce_6400")
            self.assertIn("MenuTouchFull.mod", res["members"])
            self.assertIn("ModsTabIcon.rle", res["members"])
            self.assertNotIn("Arrivederci.mod", res["members"])
            self.assertNotIn("UsbStreamingTest.mod", res["members"])
            script = (bdir / "companion/mlv2_sd_boot.sh").read_text(encoding="ascii")
            payload = (bdir / "card/MLV2.TAR").read_bytes()
            self.assertEqual(script.splitlines()[1], f"set -- {hashlib.sha1(payload).hexdigest()}")
            self.assertIn("ILCE-6400 FW 2.00 (8.2.6.0) standalone SD worker", script)
            self.assertIn("find_im_pid()", script)


class Ilce6400InstallerTests(unittest.TestCase):
    def test_validate_sd_build_and_closed_default_entry(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            good = tdir / "fw200-good"
            _make_fw200_sd_build(good)
            info = inst6400.validate_sd_build(good)
            self.assertEqual(info["shim_addr"], "0x5662800")

            bad_shim = tdir / "fw200-bad-shim"
            _make_fw200_sd_build(bad_shim, shim_addr=0x05D76800)
            with self.assertRaisesRegex(ValueError, "0x5662800"):
                inst6400.validate_sd_build(bad_shim)

            arr = tdir / "fw200-arr"
            _make_fw200_sd_build(arr, include_arrivederci=True)
            with self.assertRaisesRegex(ValueError, "Arrivederci.mod"):
                inst6400.validate_sd_build(arr)
            info_arr = inst6400.validate_sd_build(arr, allow_arrivederci=True)
            self.assertIn("Arrivederci.mod", info_arr["tar_members"])

            for mode in ("install", "uninstall", "full-install", "full-uninstall"):
                self.assertEqual(inst6400.main(["--mode", mode, "--build", str(good)]), 2)

    @unittest.skipUnless(os.name != "nt" and shutil.which("sh") and shutil.which("sha256sum"), "requires POSIX sh and sha256sum")
    def test_worker_install_and_full_uninstall_overlay_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            bdir = tdir / "build"
            _make_fw200_sd_build(bdir)
            info = inst6400.validate_sd_build(bdir)

            setting = tdir / "setting"
            etc = tdir / "etc"
            stage = tdir / "stage"
            setting.mkdir()
            etc.mkdir()
            stage.mkdir()
            (setting / "Backup.bin").write_bytes(b"BACKUP")
            (setting / "disable_sd_boot").write_bytes(b"1")
            (etc / "toprc").write_bytes(b"TOPRC")
            (etc / "ld.so.preload").write_text("/setting/other_lib.so\n", encoding="ascii")

            nonce = "a" * 32
            companions = info["companions"]
            for key, st_name in (
                ("hook", f"sdboot_{nonce}_hook"),
                ("sh", f"sdboot_{nonce}_sh"),
                ("read", f"sdboot_{nonce}_read"),
            ):
                (stage / st_name).write_bytes(Path(str(companions[key]["path"])).read_bytes())

            inst_sh = inst6400.build_worker_script(mode="install", nonce=nonce, companions=companions)
            uninst_sh = inst6400.build_worker_script(mode="uninstall", nonce=nonce)

            done_file = stage / f"sdboot_{nonce}.done"
            out_log = stage / "out.txt"
            env = dict(
                os.environ,
                MLV2_TEST_SETTING_ROOT=str(setting),
                MLV2_TEST_ETC_ROOT=str(etc),
                MLV2_TEST_STAGE_DIR=str(stage),
                MLV2_TEST_DONE_FILE=str(done_file),
                MLV2_TEST_OUT_LOG=str(out_log),
                MLV2_TEST_SKIP_MOUNT_CHECK="1",
            )
            subprocess.run(["sh", "-c", inst_sh.decode("ascii")], env=env, check=True)
            self.assertEqual(done_file.read_text(encoding="ascii").strip(), f"__A6400_SDBOOT_DONE__:{nonce}:INSTALLED")
            self.assertFalse((setting / "disable_sd_boot").exists())
            self.assertEqual(
                (etc / "ld.so.preload").read_text(encoding="ascii"),
                f"/setting/other_lib.so\n{inst6400.PRELOAD_ENTRY}\n",
            )

            subprocess.run(["sh", "-c", uninst_sh.decode("ascii")], env=env, check=True)
            self.assertEqual(done_file.read_text(encoding="ascii").strip(), f"__A6400_SDBOOT_DONE__:{nonce}:UNINSTALLED")
            self.assertEqual((etc / "ld.so.preload").read_text(encoding="ascii"), "/setting/other_lib.so\n")
            self.assertFalse((setting / inst6400.HOOK_NAME).exists())
            self.assertFalse((setting / inst6400.SCRIPT_NAME).exists())
            self.assertFalse((setting / inst6400.READER_NAME).exists())


if __name__ == "__main__":
    unittest.main()
