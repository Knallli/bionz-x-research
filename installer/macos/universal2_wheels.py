"""Make every native module in the packaging venv universal2 (x86_64 + arm64) for PyInstaller.

PyInstaller builds a universal2 app only when every Mach-O file it collects has both slices.
pip installs the wheel for the running CPU when a project publishes one, so for each installed
distribution that holds a single-slice Mach-O file this script

1. installs the same version's universal2 wheel, if the project publishes one, or else
2. downloads the same version's wheel for the missing CPU and adds that slice to each file with
   lipo (what delocate-merge does; libusb-package and PyYAML publish x86_64 and arm64 wheels only),

then checks the whole venv again.

    .venv-packager/bin/python installer/macos/universal2_wheels.py

scripts/build_mod_manager_exe.sh --universal2 runs it after installing requirements-gui.txt.
Exit status 1 lists whatever is still single-slice.
"""

from __future__ import annotations

import importlib.metadata as metadata
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

CPUS = ("x86_64", "arm64")
# pip expands each tag to every older macOS version, so a wheel matches when it runs on macOS 11,
# the app's minimum (LSMinimumSystemVersion).
UNIVERSAL2_PLATFORM = "macosx_11_0_universal2"
CPU_PLATFORM = {"x86_64": "macosx_11_0_x86_64", "arm64": "macosx_11_0_arm64"}
MACHO_MAGIC = {
    b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe",  # one CPU
    b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca",  # fat (lipo -archs confirms)
}


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def archs(path: Path) -> set[str] | None:
    """CPU slices of a Mach-O file, or None for any other file."""
    try:
        with path.open("rb") as handle:
            if handle.read(4) not in MACHO_MAGIC:
                return None
    except OSError:
        return None
    result = subprocess.run(["lipo", "-archs", str(path)], capture_output=True, text=True)
    if result.returncode != 0:
        return None  # a Java class file shares the fat magic
    return set(result.stdout.split())


def single_slice_files(dist: metadata.Distribution) -> list[tuple[str, Path, set[str]]]:
    """(path inside the wheel, installed path, slices) of each Mach-O file missing a CPU."""
    found = []
    for entry in dist.files or ():
        path = Path(dist.locate_file(entry))
        slices = archs(path)
        if slices is not None and not set(CPUS) <= slices:
            found.append((entry.as_posix(), path, slices))
    return found


def scan() -> dict[str, tuple[metadata.Distribution, list[tuple[str, Path, set[str]]]]]:
    thin = {}
    for dist in metadata.distributions():
        files = single_slice_files(dist)
        if files:
            thin[canonical(dist.metadata["Name"])] = (dist, files)
    return thin


def pip(*args: str) -> int:
    command = [sys.executable, "-m", "pip", "--disable-pip-version-check", *args]
    print("+", " ".join(command), flush=True)
    return subprocess.run(command).returncode


def download(requirement: str, platform: str, dest: Path) -> Path | None:
    """The wheel pip picks for PLATFORM, or None when the project publishes none."""
    dest.mkdir(parents=True, exist_ok=True)
    code = pip("download", "--quiet", "--no-deps", "--only-binary=:all:", "--platform", platform,
               "--dest", str(dest), requirement)
    wheels = sorted(dest.glob("*.whl"))
    return wheels[0] if code == 0 and wheels else None


def add_missing_slices(requirement: str, files: list[tuple[str, Path, set[str]]], work: Path) -> bool:
    """Fuse each single-slice file with the same file from the missing CPU's wheel."""
    wheels: dict[str, Path | None] = {}
    for inner, path, slices in files:
        for cpu in CPUS:
            if cpu in slices:
                continue
            if cpu not in wheels:
                wheels[cpu] = download(requirement, CPU_PLATFORM[cpu], work / cpu)
            wheel = wheels[cpu]
            if wheel is None:
                print(f"  no {cpu} wheel of {requirement}", file=sys.stderr)
                return False
            with zipfile.ZipFile(wheel) as archive:
                try:
                    data = archive.read(inner)
                except KeyError:
                    print(f"  {wheel.name} has no {inner}", file=sys.stderr)
                    return False
            other = work / f"{cpu}-{path.name}"
            other.write_bytes(data)
            if archs(other) != {cpu}:
                print(f"  {inner} in {wheel.name} is not an {cpu} Mach-O file", file=sys.stderr)
                return False
            fused = path.with_name(path.name + ".universal2")
            subprocess.run(["lipo", "-create", str(path), str(other), "-output", str(fused)], check=True)
            os.chmod(fused, path.stat().st_mode & 0o7777)
            os.replace(fused, path)
            slices = slices | {cpu}
            print(f"  {inner}: added the {cpu} slice from {wheel.name}", flush=True)
    return True


def main() -> int:
    if sys.platform != "darwin":
        print("error: run this on macOS", file=sys.stderr)
        return 2
    for _key, (dist, files) in sorted(scan().items()):
        requirement = f"{dist.metadata['Name']}=={dist.version}"
        print(f"{requirement}: single-slice {', '.join(path.name for _inner, path, _s in files)}", flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            wheel = download(requirement, UNIVERSAL2_PLATFORM, Path(tmp) / "universal2")
            if wheel is not None:
                ok = pip("install", "--quiet", "--no-deps", "--force-reinstall", str(wheel)) == 0
            else:
                print("  no universal2 wheel; adding the missing slices from the per-CPU wheels", flush=True)
                ok = add_missing_slices(requirement, files, Path(tmp))
        if not ok:
            print(f"warning: could not make {requirement} universal2", file=sys.stderr)
    left = scan()
    if left:
        print("error: these files still have only one CPU slice, so a universal2 build would fail:", file=sys.stderr)
        for _key, (dist, files) in sorted(left.items()):
            for _inner, path, slices in files:
                print(f"  {dist.metadata['Name']} {dist.version}: {path} ({' '.join(sorted(slices))})", file=sys.stderr)
        return 1
    print("Every native module in the venv has x86_64 and arm64 slices.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
