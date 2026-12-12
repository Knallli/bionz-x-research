"""Write the desktop-package icons (PNG, ICO, ICNS) for the Mod Manager and BIONZ Look Lab.

The Mod Manager had no icon, so this draws one from the app's own palette
(tools/mod_manager_ui/styles.css: --bg-canvas #0b0d12, --bg-surface #131720, --accent #ff6b1a,
--text-primary #f3f5f8): a camera body with an orange lens ring and an ON switch. BIONZ Look Lab
reuses the 256 px frame of apps/isp-studio/crates/bionz-app/assets/icon.ico unchanged.

The outputs are committed, so package builds need neither Pillow nor fonts. Re-run after a change:

    python installer/icons/make_icons.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOOK_LAB_ICO = ROOT / "apps" / "isp-studio" / "crates" / "bionz-app" / "assets" / "icon.ico"

BG_CANVAS = "#0b0d12"
BG_SURFACE = "#131720"
BG_ELEVATED = "#191f2b"
BORDER = "#2b3242"
TEXT = "#f3f5f8"
ACCENT = "#ff6b1a"

ICO_SIZES = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]


def draw_mod_manager(size: int = 1024) -> Image.Image:
    """Draw at 1024 px; callers downsample, which also anti-aliases the edges."""
    s = size / 1024
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    def box(x0: float, y0: float, x1: float, y1: float) -> tuple[int, int, int, int]:
        return (round(x0 * s), round(y0 * s), round(x1 * s), round(y1 * s))

    # Tile: dark rounded square with a grey rim, like the Look Lab icon.
    d.rounded_rectangle(box(48, 48, 976, 976), radius=round(210 * s), fill=BG_SURFACE,
                        outline=BORDER, width=round(30 * s))
    # Camera: viewfinder hump, then the body.
    d.rounded_rectangle(box(262, 250, 462, 360), radius=round(34 * s), fill=TEXT)
    d.rounded_rectangle(box(176, 316, 848, 748), radius=round(78 * s), fill=BG_ELEVATED,
                        outline=TEXT, width=round(38 * s))
    # Lens: orange ring, dark glass, small highlight.
    cx, cy, r = 512, 532, 156
    d.ellipse(box(cx - r, cy - r, cx + r, cy + r), fill=BG_CANVAS, outline=ACCENT, width=round(46 * s))
    d.ellipse(box(cx - 62, cy - 62, cx + 62, cy + 62), fill=BG_ELEVATED)
    d.ellipse(box(cx - 96, cy - 104, cx - 54, cy - 62), fill=TEXT)
    # ON switch (mods are switched on/off in the app), lower right over the body edge.
    d.rounded_rectangle(box(596, 690, 880, 838), radius=round(74 * s), fill=ACCENT,
                        outline=BG_SURFACE, width=round(22 * s))
    d.ellipse(box(738, 714, 856, 814), fill=TEXT)
    return img


def save_set(master: Image.Image, stem: str, png_size: int, *, ico: bool) -> None:
    png = master.resize((png_size, png_size), Image.LANCZOS) if master.width != png_size else master
    png.save(HERE / f"{stem}.png", optimize=True)
    if ico:
        master.save(HERE / f"{stem}.ico", sizes=[sz for sz in ICO_SIZES if sz[0] <= master.width])
    # ICNS: Pillow writes the standard sizes (16 to 512@2x) from the master.
    master.save(HERE / f"{stem}.icns")


def main() -> None:
    save_set(draw_mod_manager(1024), "bionzx-mod-manager", 512, ico=True)

    # Look Lab's Windows exe and installer use the original icon.ico; only PNG + ICNS are new.
    ico = Image.open(LOOK_LAB_ICO)
    largest = max(ico.info["sizes"])
    ico.size = largest
    save_set(ico.convert("RGBA"), "bionz-look-lab", largest[0], ico=False)

    for path in sorted(HERE.glob("*.*")):
        if path.suffix in {".png", ".ico", ".icns"}:
            print(f"{path.name:32} {path.stat().st_size:>8} B")


if __name__ == "__main__":
    main()
