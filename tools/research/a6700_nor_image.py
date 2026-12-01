"""Constructed NOR flash image for the ILCE-6700 CP OctalSPI model (F25, E9356).

The owner's update package carries the NOR loader tar ``0750_nor_loader/loader_nor.tar`` with
``pformat_config.txt``. That file names each boot member and its start sector (512-byte units),
load address and size. This tool lays each member that has a declared source at its sector
offset in an erased (0xFF) image and writes a sha256 manifest.

Labels: the layout is [I] for the flash that the CP OctalSPI controller reads (the pformat names
the NOR loader; the device identity and its size are not declared). The member bytes are as
stored in the package or in the nflasha8 copies that the CP runner already loads (hash-checked
below). ``LdrBkup.bin`` has no declared source and stays erased (0xFF) [O-neg]. The image size
is the smallest power of two that holds every placed member [A].

Inputs are declared on the command line and checked against pinned SHA-256 values. The tool reads
the update tar and the cp-fw directory; it writes only ``--out-dir``. No camera, USB, SD or
service-mode access.

Commands:
  build  write ``nor_flash.bin`` and ``manifest.json`` under ``--out-dir``.
  check  re-hash ``nor_flash.bin`` and every placed member against a manifest.

    venv/bin/python -m tools.research.a6700_nor_image build
    venv/bin/python -m tools.research.a6700_nor_image check --manifest <dir>/manifest.json
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import tarfile
from dataclasses import dataclass
from pathlib import Path

from project_paths import PROJECT_ROOT

SECTOR = 512
FE04_BASE = 0xFE040000  # [O] pformat: load = 0xFE040000 + start * 512 for the FE04-window entries

DEFAULT_FIRMWARE_TAR = PROJECT_ROOT / "artifacts" / "firmware" / "a6700-2.00" / "firmware.tar"
DEFAULT_CP_FW = PROJECT_ROOT / "artifacts" / "a6700-boot" / "cp-fw"
DEFAULT_OUT = PROJECT_ROOT / "artifacts" / "tests" / "a6700-nor-image"

NOR_TAR_MEMBER = "0750_nor_loader/loader_nor.tar"
NOR_TAR_SHA256 = "1edaab7c63196e84a941f5f2ad9595705e20d3e934735d9bcb20279b57f86d8a"
PFORMAT_SHA256 = "21cd5b29dd165c322f5b00bb057802c377ff94af15f95881e150a32130302ece"
LOADER_NOR_SHA256 = "5887ce4e6ca5fe1acdf6b675457f70e9798c61686f1d62c95190158855c96b22"

# Declared file sources in cp-fw (byte-identical to nflasha8 FAT12 files, E9356 section 1).
# Key: pformat path. Value: (cp-fw file name, sha256).
CP_FW_SOURCES = {
    "DGU.bin": ("DGU.bin_", "39eeb6d572a060149194463507800ed66b866a20dceb8ed49b01a04eb6fb2ba7"),
    "MIS.bin": ("MIS.bin", "4cd3e9bc3a0a4aec4793bff77e7ca4dccdba8637212cd632cdc5ecbe550daf98"),
    "pcie_phy_fw.bin": ("pcie_phy_fw.bin",
                        "963669fdc92d57141fa41095ecd7c5a1b972162d2e699a702ebfc8b6c1ef64dc"),
    "cpapp-b.bin": ("cpapp-b.bin", "61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559"),
}
# Members taken from the NOR tar (the pformat path names them directly).
NOR_TAR_SOURCES = {"loader_nor.bin": "loader_nor.bin"}
UNSOURCED = {"LdrBkup.bin"}  # [O-neg] not in any input; left erased


@dataclass(frozen=True)
class Member:
    path: str
    load: int
    start: int
    sectors: int
    ldrinfo: int | None
    enc: int
    ddr: int

    @property
    def offset(self) -> int:
        return self.start * SECTOR


_PARAM_BLOCK = re.compile(r"file_param\s*\{([^}]*)\}", re.S)
_KEY_VALUE = re.compile(r"(\w+)\s*=\s*(\"[^\"]*\"|[^\s]+)")


def _int(text: str) -> int:
    return int(text, 0)


def parse_pformat(text: str) -> list[Member]:
    """Parse the file_param blocks of a pformat_config.txt (comments with '#' are ignored)."""
    members: list[Member] = []
    for block in _PARAM_BLOCK.finditer(_strip_comments(text)):
        fields = {k: v.strip('"') for k, v in _KEY_VALUE.findall(block.group(1))}
        if "path" not in fields or "load" not in fields or "start" not in fields:
            raise ValueError(f"file_param without path/load/start: {block.group(0)[:80]!r}")
        members.append(Member(
            path=fields["path"],
            load=_int(fields["load"]),
            start=_int(fields["start"]),
            sectors=_int(fields.get("size", "0")),
            ldrinfo=_int(fields["ldrinfo"]) if "ldrinfo" in fields else None,
            enc=_int(fields.get("enc", "0")),
            ddr=_int(fields.get("ddr", "0")),
        ))
    if not members:
        raise ValueError("no file_param blocks in pformat")
    return members


def _strip_comments(text: str) -> str:
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _power_of_two_at_least(value: int) -> int:
    size = 1
    while size < value:
        size <<= 1
    return size


def _read_nor_tar_members(firmware_tar: Path) -> dict[str, bytes]:
    """Return the NOR tar's pformat and loader bytes, read from the update tar without extracting."""
    with tarfile.open(firmware_tar, "r:") as outer:
        nor = outer.extractfile(NOR_TAR_MEMBER)
        if nor is None:
            raise FileNotFoundError(f"{NOR_TAR_MEMBER} missing in {firmware_tar}")
        nor_bytes = nor.read()
    if _sha256(nor_bytes) != NOR_TAR_SHA256:
        raise ValueError("NOR loader tar sha256 does not match the pinned value")
    out: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(nor_bytes), mode="r:") as inner:
        for member in inner.getmembers():
            if member.isfile():
                out[member.name] = inner.extractfile(member).read()
    return out


def _sources(firmware_tar: Path, cp_fw: Path) -> tuple[dict[str, bytes], bytes]:
    """Return {pformat path: bytes} for every sourced member, and the pformat text bytes."""
    nor = _read_nor_tar_members(firmware_tar)
    pformat = nor["pformat_config.txt"]
    if _sha256(pformat) != PFORMAT_SHA256:
        raise ValueError("pformat_config.txt sha256 does not match the pinned value")
    data: dict[str, bytes] = {}
    loader = nor[NOR_TAR_SOURCES["loader_nor.bin"]]
    if _sha256(loader) != LOADER_NOR_SHA256:
        raise ValueError("loader_nor.bin sha256 does not match the pinned value")
    data["loader_nor.bin"] = loader
    for pformat_path, (cp_name, sha) in CP_FW_SOURCES.items():
        blob = (cp_fw / cp_name).read_bytes()
        if _sha256(blob) != sha:
            raise ValueError(f"{cp_name} sha256 does not match the pinned value")
        data[pformat_path] = blob
    return data, pformat


def build_image(members: list[Member], data: dict[str, bytes]) -> tuple[bytes, list[dict]]:
    """Place each sourced member at its sector offset over 0xFF fill. Overlap is refused."""
    placed: list[dict] = []
    spans: list[tuple[int, int, str]] = []
    for m in members:
        blob = data.get(m.path)
        if blob is None:
            placed.append({"path": m.path, "offset": m.offset, "status": "unsourced",
                           "sectors": m.sectors, "load": m.load})
            continue
        end = m.offset + len(blob)
        if m.sectors and len(blob) > m.sectors * SECTOR:
            raise ValueError(f"{m.path} ({len(blob)} B) exceeds its {m.sectors} sectors")
        for s_off, s_end, s_name in spans:
            if m.offset < s_end and s_off < end:
                raise ValueError(f"{m.path} overlaps {s_name}")
        spans.append((m.offset, end, m.path))
        placed.append({"path": m.path, "offset": m.offset, "status": "placed",
                       "length": len(blob), "sha256": _sha256(blob), "sectors": m.sectors,
                       "load": m.load, "ldrinfo": m.ldrinfo, "enc": m.enc, "ddr": m.ddr})
    extent = max((end for _, end, _ in spans), default=0)
    size = _power_of_two_at_least(extent)
    image = bytearray(b"\xff" * size)
    for m in members:
        blob = data.get(m.path)
        if blob is not None:
            image[m.offset:m.offset + len(blob)] = blob
    return bytes(image), placed


def _fe04_check(members: list[Member]) -> list[str]:
    """[O] pformat consistency: FE04-window entries satisfy load = 0xFE040000 + start*512."""
    notes = []
    for m in members:
        if FE04_BASE <= m.load < FE04_BASE + 0x10000 and m.load != FE04_BASE + m.offset:
            notes.append(f"{m.path}: load {m.load:#x} != FE04 base + start*512")
    return notes


def cmd_build(args: argparse.Namespace) -> int:
    firmware_tar = Path(args.firmware_tar)
    cp_fw = Path(args.cp_fw)
    out = Path(args.out_dir)
    data, pformat = _sources(firmware_tar, cp_fw)
    members = parse_pformat(pformat.decode("ascii"))
    notes = _fe04_check(members)
    image, placed = build_image(members, data)
    out.mkdir(parents=True, exist_ok=True)
    (out / "nor_flash.bin").write_bytes(image)
    manifest = {
        "tool": "tools.research.a6700_nor_image",
        "layout_source": f"{NOR_TAR_MEMBER}:pformat_config.txt",
        "pformat_sha256": PFORMAT_SHA256,
        "loader_nor_sha256": LOADER_NOR_SHA256,
        "sector_bytes": SECTOR,
        "fill": "0xff",
        "image_bytes": len(image),
        "image_sha256": _sha256(image),
        "size_rule": "smallest power of two >= extent [A]",
        "unsourced": sorted(UNSOURCED),
        "fe04_notes": notes,
        "members": placed,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"image": str(out / "nor_flash.bin"), "bytes": len(image),
                      "sha256": manifest["image_sha256"], "placed": sum(
                          1 for p in placed if p["status"] == "placed")}))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    image = (manifest_path.parent / "nor_flash.bin").read_bytes()
    ok = _sha256(image) == manifest["image_sha256"] and len(image) == manifest["image_bytes"]
    for entry in manifest["members"]:
        if entry["status"] != "placed":
            continue
        window = image[entry["offset"]:entry["offset"] + entry["length"]]
        if _sha256(window) != entry["sha256"]:
            ok = False
            print(f"MISMATCH {entry['path']} at {entry['offset']:#x}", file=sys.stderr)
    print("OK" if ok else "FAIL")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="write nor_flash.bin and manifest.json")
    b.add_argument("--firmware-tar", default=str(DEFAULT_FIRMWARE_TAR))
    b.add_argument("--cp-fw", default=str(DEFAULT_CP_FW))
    b.add_argument("--out-dir", default=str(DEFAULT_OUT))
    b.set_defaults(func=cmd_build)
    c = sub.add_parser("check", help="re-hash an image and its members against a manifest")
    c.add_argument("--manifest", required=True)
    c.set_defaults(func=cmd_check)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
