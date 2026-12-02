"""Build the E9453 ILCE-6700 SD card fixture (host-generated, synthetic content only).

A sparse 4 GiB MBR + FAT32 SDHC image (tools.research.qemu_media.create_sdhc_fat32_image) with
DCIM/100MSDCF/DSC00001.JPG and DSC00002.JPG.  The JPEGs are generated test patterns (colour bars,
a frame number and a grid), baseline, 4:2:2, with a minimal EXIF block (DateTimeOriginal and
image size only; no maker, no camera identity).  No camera data and no photograph is used.

The image is deterministic; its SHA-256 is pinned below and checked after every build.

Usage (from the repository root):
    python -m tools.research.a6700_sd_fixture [--out PATH]
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
from pathlib import Path

from tools.research.qemu_media import create_sdhc_fat32_image

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts" / "tests" / "a6700-sd-fixture" / "card-4g.img"
IMAGE_SHA256 = "e7929fc45472152685705c533544ba4edae304c7201a526ec02fea4029997f33"  # E9453
SIZE = (1920, 1280)  # 3:2, like the body's stills [A]


def make_jpeg(number: int, size: tuple[int, int] = SIZE) -> bytes:
    """One synthetic test-pattern JPEG: eight colour bars, a grid and a large frame number."""
    from PIL import Image, ImageDraw, ImageFont

    w, h = size
    img = Image.new("RGB", size, (0, 0, 0))
    draw = ImageDraw.Draw(img)
    bars = [(255, 255, 255), (255, 255, 0), (0, 255, 255), (0, 255, 0),
            (255, 0, 255), (255, 0, 0), (0, 0, 255), (16, 16, 16)]
    if number % 2 == 0:
        bars = bars[::-1]
    bw = w // len(bars)
    for i, c in enumerate(bars):
        draw.rectangle([i * bw, 0, (i + 1) * bw - 1, h * 2 // 3], fill=c)
    for x in range(0, w, w // 16):
        draw.line([x, h * 2 // 3, x, h], fill=(128, 128, 128), width=3)
    for y in range(h * 2 // 3, h, h // 12):
        draw.line([0, y, w, y], fill=(128, 128, 128), width=3)
    try:
        font = ImageFont.load_default(size=h // 4)
    except TypeError:  # older Pillow
        font = ImageFont.load_default()
    draw.text((w // 2, h * 5 // 6), f"{number}", fill=(255, 255, 255), font=font, anchor="mm")

    exif = Image.Exif()
    exif[0x0110] = "TEST PATTERN"            # Model: a label, not a camera identity
    exif[0x0132] = f"2026:12:02 12:00:0{number}"
    ifd = exif.get_ifd(0x8769)
    ifd[0x9003] = f"2026:12:02 12:00:0{number}"  # DateTimeOriginal
    ifd[0xA002] = w
    ifd[0xA003] = h
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=90, subsampling=1, optimize=False, progressive=False,
             exif=exif.tobytes())
    return buf.getvalue()


def build(path: Path) -> dict:
    files = {f"DCIM/100MSDCF/DSC0000{n}.JPG": make_jpeg(n) for n in (1, 2)}
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    info = create_sdhc_fat32_image(path, size_gib=4, files=files)
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 24), b""):
            h.update(chunk)
    return {"image": str(path), "sha256": h.hexdigest(), "build": info,
            "jpegs": {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args(argv)
    res = build(args.out)
    print(f"wrote {res['image']} sha256 {res['sha256']}")
    for k, v in res["jpegs"].items():
        print(f"  {k} sha256 {v}")
    if IMAGE_SHA256 is not None and res["sha256"] != IMAGE_SHA256:
        print(f"image sha256 != pinned {IMAGE_SHA256}", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
