"""The webcam as the sensor scene of ``a6700 power-on --scene webcam``: build and run the emulators helper.

The helper (emulators/qemu-a6700/scene-webcam.swift) writes the pictures the CP machine reads through its
``cp-scene-file`` property. Python: launcher process orchestration only.
"""

from __future__ import annotations

import hashlib
import platform
import plistlib
import subprocess
import time
from pathlib import Path

from project_paths import PROJECT_ROOT

SOURCE = "scene-webcam.swift"
BUILD_REL = Path("artifacts") / "a6700-scene-webcam"
#: The first start waits for the answer to the macOS camera dialog.
FIRST_PICTURE_S = 60.0


class SceneError(RuntimeError):
    """No webcam pictures; the message says why."""


def build(emu: Path) -> Path:
    """Compile the helper once per source text. Everything stays in artifacts/, the module cache too."""
    if platform.system() != "Darwin":
        raise SceneError("--scene webcam needs macOS")
    source = emu / SOURCE
    out = PROJECT_ROOT / BUILD_REL
    binary = out / f"scene-webcam-{hashlib.sha256(source.read_bytes()).hexdigest()[:12]}"
    if binary.is_file():
        return binary
    out.mkdir(parents=True, exist_ok=True)
    plist = out / "Info.plist"       # macOS asks for camera access only with a usage text in the program
    plist.write_bytes(plistlib.dumps({"CFBundleIdentifier": "a6700.scene-webcam", "CFBundleName": "scene-webcam",
                                      "NSCameraUsageDescription": "The webcam is the scene of the simulated camera."}))
    partial = binary.with_suffix(".part")
    proc = subprocess.run(["xcrun", "swiftc", "-O", "-suppress-warnings", "-module-cache-path", str(out / "modules"),
                           str(source), "-o", str(partial), "-Xlinker", "-sectcreate", "-Xlinker", "__TEXT",
                           "-Xlinker", "__info_plist", "-Xlinker", str(plist)], capture_output=True, text=True)
    if proc.returncode != 0:
        raise SceneError(f"{SOURCE} does not compile:\n{proc.stderr[-2000:]}")
    partial.rename(binary)
    return binary


def start(binary: Path, scene: Path, wait_s: float = FIRST_PICTURE_S) -> subprocess.Popen:
    """Start the helper and wait for its first picture. Its own session: Ctrl-C stops the run, stop() the camera."""
    proc = subprocess.Popen([str(binary), str(scene)], start_new_session=True)
    end = time.monotonic() + wait_s
    try:
        while time.monotonic() < end:
            if proc.poll() is not None:
                why = {2: "macOS denies camera access (System Settings > Privacy & Security > Camera: allow the "
                          "terminal program)", 3: "there is no webcam"}.get(proc.returncode, "see the message above")
                raise SceneError(f"the webcam helper stopped (status {proc.returncode}): {why}")
            if scene.is_file():
                with scene.open("rb") as f:
                    head = f.read(32)
                if len(head) == 32 and int.from_bytes(head[24:32], "little"):
                    return proc
            time.sleep(0.1)
        raise SceneError(f"no picture from the webcam within {wait_s:.0f} s (camera dialog unanswered?)")
    except BaseException:
        stop(proc, scene)
        raise


def stop(proc: subprocess.Popen, scene: Path) -> None:
    """Stop the helper and remove its picture file (it holds camera pictures)."""
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    scene.unlink(missing_ok=True)
