"""Heuristic string / xref / MMIO-literal index for a flat ARM32 firmware image.

For the a6700 CP image use ``python -m tools.research.a6700_refs`` instead (F-030): ``find``
(strings by regex with references), ``who --data`` (xref), ``who`` (callers), ``mmio --census``
(this module's mmio query) and ``strings``/``mmio``/``switch``/``check``. This module stays as
the raw scanner behind ``find`` and ``mmio`` (it also scans A32 encodings) and for other images.

  python -m tools.research.cp_image_index <image> --base 0x108000 query strings <regex>
  python -m tools.research.cp_image_index <image> --base 0x108000 query xref <VA|regex>
  python -m tools.research.cp_image_index <image> --base 0x108000 query mmio [--prefix 0xF1] [--pages]
  python -m tools.research.cp_image_index <image> --base 0x108000 query callers <VA>

Everything here is pattern matching on raw encodings, not a disassembly: ARM is scanned on
4-byte and Thumb(-2) on 2-byte boundaries, so data that looks like code yields false
references.  ARM references are only recognised in unconditional (cond=AL) form.  Recognised reference forms (both modes): movw+movt pair (movt within a few
instructions, same register), pc-relative ldr whose literal word is the value, and
adr / add|sub Rd,pc,#imm.  Function starts are the nearest preceding push/stmdb-with-LR
prologue and are labelled "heuristic": leaf functions without such a prologue are
attributed to the previous function (the distance is printed).
"""
from __future__ import annotations

import argparse
import bisect
import re
import sys
from pathlib import Path
from typing import NamedTuple

MMIO_LO, MMIO_HI = 0xF0000000, 0xF3FFFFFF
_STR_RE = re.compile(rb"[\x20-\x7e\t\r\n]{4,}(?=\x00)")


class Ref(NamedTuple):
    addr: int  # VA of the referencing instruction
    mode: str  # "arm" or "thumb"
    kind: str  # movw/movt, ldr, adr
    value: int
    pool: int | None  # literal word VA for ldr, else None


class Image:
    def __init__(self, data: bytes, base: int) -> None:
        self.data = data[: len(data) & ~3]
        self.base = base
        self._refs: list[Ref] | None = None
        self._by_value: dict[int, list[Ref]] | None = None
        self._calls: dict[int, list[Ref]] | None = None

    @classmethod
    def load(cls, path: Path, base: int) -> "Image":
        return cls(Path(path).read_bytes(), base)

    def word(self, va: int) -> int | None:
        off = va - self.base
        if off < 0 or off & 3 or off + 4 > len(self.data):
            return None
        return int.from_bytes(self.data[off:off + 4], "little")

    def strings(self, pattern: str | None = None) -> list[tuple[int, str]]:
        rx = re.compile(pattern) if pattern else None
        out = []
        for m in _STR_RE.finditer(self.data):
            text = m.group().decode("ascii")
            if rx is None or rx.search(text):
                out.append((self.base + m.start(), text))
        return out

    # ---- reference scan -------------------------------------------------
    def _scan_arm(self, refs: list[Ref]) -> None:
        words = memoryview(self.data).cast("I")
        n, base = len(words), self.base
        for i in range(n):
            w = words[i]
            if w >> 28 != 0xE:  # only unconditional forms: conditional ones are mostly Thumb code misread as ARM
                continue
            a = base + 4 * i
            if w & 0x0F7F0000 == 0x051F0000:  # ldr Rt,[pc,#+-imm12]
                t = a + 8 + (w & 0xFFF if w & 0x00800000 else -(w & 0xFFF))
                v = self.word(t)
                if v is not None:
                    refs.append(Ref(a, "arm", "ldr", v, t))
            elif w & 0x0FFF0000 in (0x028F0000, 0x024F0000):  # add/sub Rd,pc,#imm (adr)
                rot = ((w >> 8) & 0xF) * 2
                imm = ((w & 0xFF) >> rot | (w & 0xFF) << (32 - rot)) & 0xFFFFFFFF if rot else w & 0xFF
                refs.append(Ref(a, "arm", "adr", (a + 8 + (imm if w & 0x0FFF0000 == 0x028F0000 else -imm)) & 0xFFFFFFFF, None))
            elif w & 0x0FF00000 == 0x03000000:  # movw
                rd, lo = (w >> 12) & 0xF, ((w >> 4) & 0xF000) | (w & 0xFFF)
                for j in range(i + 1, min(i + 7, n)):
                    w2 = words[j]
                    if w2 & 0x0FF00000 == 0x03400000 and (w2 >> 12) & 0xF == rd:
                        hi = ((w2 >> 4) & 0xF000) | (w2 & 0xFFF)
                        refs.append(Ref(a, "arm", "movw/movt", hi << 16 | lo, None))
                        break
                    if w2 & 0x0FF00000 == 0x03000000 and (w2 >> 12) & 0xF == rd:
                        break

    def _scan_thumb(self, refs: list[Ref]) -> None:
        hw = memoryview(self.data).cast("H")
        n, base = len(hw), self.base
        for i in range(n):
            h = hw[i]
            t = h >> 11
            if t == 9 or t == 20:  # 16-bit ldr literal / adr
                a = base + 2 * i
                p = ((a + 4) & ~3) + (h & 0xFF) * 4
                if t == 9:
                    v = self.word(p)
                    if v is not None:
                        refs.append(Ref(a, "thumb", "ldr", v, p))
                else:
                    refs.append(Ref(a, "thumb", "adr", p, None))
            elif t >= 30 and i + 1 < n:  # 32-bit encodings
                h2 = hw[i + 1]
                a = base + 2 * i
                if h & 0xFF7F == 0xF85F:  # ldr.w Rt,[pc,#+-imm12]
                    p = ((a + 4) & ~3) + (h2 & 0xFFF if h & 0x80 else -(h2 & 0xFFF))
                    v = self.word(p)
                    if v is not None:
                        refs.append(Ref(a, "thumb", "ldr", v, p))
                elif h & 0xFBFF in (0xF20F, 0xF2AF) and not h2 & 0x8000:  # addw/subw Rd,pc,#imm12
                    imm = ((h >> 10) & 1) << 11 | ((h2 >> 12) & 7) << 8 | (h2 & 0xFF)
                    p = ((a + 4) & ~3) + (imm if h & 0xFBFF == 0xF20F else -imm)
                    refs.append(Ref(a, "thumb", "adr", p & 0xFFFFFFFF, None))
                elif h & 0xFBF0 == 0xF240 and not h2 & 0x8000:  # movw
                    rd = (h2 >> 8) & 0xF
                    lo = (h & 0xF) << 12 | ((h >> 10) & 1) << 11 | ((h2 >> 12) & 7) << 8 | (h2 & 0xFF)
                    for j in range(i + 2, min(i + 14, n - 1)):
                        g, g2 = hw[j], hw[j + 1]
                        if g & 0xFBF0 == 0xF2C0 and not g2 & 0x8000 and (g2 >> 8) & 0xF == rd:
                            hi = (g & 0xF) << 12 | ((g >> 10) & 1) << 11 | ((g2 >> 12) & 7) << 8 | (g2 & 0xFF)
                            refs.append(Ref(a, "thumb", "movw/movt", hi << 16 | lo, None))
                            break

    def refs(self) -> list[Ref]:
        if self._refs is None:
            refs: list[Ref] = []
            self._scan_arm(refs)
            self._scan_thumb(refs)
            self._refs = refs
        return self._refs

    def by_value(self) -> dict[int, list[Ref]]:
        if self._by_value is None:
            d: dict[int, list[Ref]] = {}
            for r in self.refs():
                d.setdefault(r.value, []).append(r)
            self._by_value = d
        return self._by_value

    def xrefs(self, va: int, span: int = 0) -> list[Ref]:
        """References whose value is in [va, va+span] (span>0 also catches pointers into a string)."""
        d = self.by_value()
        if span == 0:
            return sorted(d.get(va, []))
        return sorted(r for v in range(va, va + span + 1) for r in d.get(v, []))

    def callers(self, target: int) -> list[Ref]:
        """Direct bl/blx/b(.w) sites to `target` (ARM bl/b/blx-imm, Thumb-2 bl/blx/b.w); kind = bl or b."""
        if self._calls is None:
            calls: dict[int, list[Ref]] = {}
            words, hw, base = memoryview(self.data).cast("I"), memoryview(self.data).cast("H"), self.base
            for i, w in enumerate(words):
                top = w >> 24
                if top & 0xE != 0xA:  # b/bl (any cond) or blx imm (0xFA/0xFB)
                    continue
                a = base + 4 * i
                imm = (w & 0xFFFFFF) - (1 << 24 if w & 0x800000 else 0)
                t = (a + 8 + imm * 4 + (2 if top == 0xFB else 0)) & 0xFFFFFFFF
                calls.setdefault(t, []).append(Ref(a, "arm", "bl" if top & 1 or top == 0xFA else "b", t, None))
            for i in range(len(hw) - 1):
                h, h2 = hw[i], hw[i + 1]
                if h >> 11 != 0x1E or not h2 & 0x8000:
                    continue
                s_, j1, j2 = (h >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
                imm = ((s_ << 23) | ((~(j1 ^ s_) & 1) << 22) | ((~(j2 ^ s_) & 1) << 21)
                       | ((h & 0x3FF) << 11) | (h2 & 0x7FF))
                imm -= 1 << 24 if s_ else 0
                a = base + 2 * i
                if h2 & 0xD000 == 0xD000:  # bl
                    t, kind = a + 4 + imm * 2, "bl"
                elif h2 & 0xD000 == 0xC000 and not h2 & 1:  # blx
                    t, kind = ((a + 4) & ~3) + imm * 2, "bl"
                elif h2 & 0xD000 == 0x9000:  # b.w
                    t, kind = a + 4 + imm * 2, "b"
                else:
                    continue
                calls.setdefault(t & 0xFFFFFFFF, []).append(Ref(a, "thumb", kind, t & 0xFFFFFFFF, None))
            self._calls = calls
        return sorted(self._calls.get(target & ~1, []))

    # ---- function start (heuristic) --------------------------------------
    def func_start(self, addr: int, mode: str, limit: int = 0x10000) -> tuple[int, int] | None:
        """Nearest preceding push-with-LR prologue as (start, distance); heuristic."""
        off = addr - self.base
        if mode == "arm":
            for o in range(off & ~3, max(off - limit, -1), -4):
                w = int.from_bytes(self.data[o:o + 4], "little")
                if (w >> 16 == 0xE92D and w & 0x4000) or w == 0xE52DE004:
                    return self.base + o, off - o
        else:
            for o in range(off & ~1, max(off - limit, -1), -2):
                h = int.from_bytes(self.data[o:o + 2], "little")
                h2 = int.from_bytes(self.data[o + 2:o + 4], "little")
                if h & 0xFF00 == 0xB500 or (h == 0xE92D and h2 & 0x4000) or (h == 0xF84D and h2 == 0xED04):
                    return self.base + o, off - o
        return None


def _fmt_func(img: Image, r: Ref) -> str:
    f = img.func_start(r.addr, r.mode)
    return "func~?" if f is None else f"func~{f[0]:#x}{'T' if r.mode == 'thumb' else 'A'}(+{f[1]:#x}, heuristic)"


def _fmt_ref(img: Image, r: Ref) -> str:
    pool = f" pool={r.pool:#x}" if r.pool is not None else ""
    return f"  {r.addr:#010x} {r.mode:5} {r.kind:9}{pool} {_fmt_func(img, r)}"


def cmd_strings(img: Image, args: argparse.Namespace) -> None:
    for va, text in img.strings(args.regex):
        print(f"{va:#010x} {text!r}")


def cmd_xref(img: Image, args: argparse.Namespace) -> None:
    try:
        targets = [(int(args.target, 0), "", 0)]
    except ValueError:
        targets = [(va, t, len(t)) for va, t in img.strings(args.target)]
    for va, text, span in targets:
        refs = img.xrefs(va, span)
        if refs or not text:
            print(f"{va:#010x} {text!r} ({len(refs)} refs)")
            for r in refs:
                print(_fmt_ref(img, r))


def cmd_callers(img: Image, args: argparse.Namespace) -> None:
    va = int(args.target, 0)
    rs = img.callers(va)
    print(f"{va:#010x} ({len(rs)} direct bl/blx/b sites)")
    for r in rs:
        print(f"  {r.addr:#010x} {r.mode:5} {r.kind:2} {_fmt_func(img, r)}")


def cmd_mmio(img: Image, args: argparse.Namespace) -> None:
    lo, hi = MMIO_LO, MMIO_HI
    if args.prefix:
        digits = len(args.prefix.lower().removeprefix("0x"))
        lo = int(args.prefix, 16) << (32 - 4 * digits)
        hi = lo | ((1 << (32 - 4 * digits)) - 1)
    groups: dict[int, list[Ref]] = {}
    for v, rs in img.by_value().items():
        if lo <= v <= hi:
            groups.setdefault(v >> 12 if args.pages else v, []).extend(rs)
    for key in sorted(groups):
        rs = sorted(groups[key])
        funcs = {(f[0] if (f := img.func_start(r.addr, r.mode)) else None) for r in rs}
        label = f"page {key << 12:#010x}" if args.pages else f"{key:#010x}"
        print(f"{label}: {len(rs)} refs, {len(funcs)} functions (heuristic)")
        if not args.pages:
            for r in rs:
                print(_fmt_ref(img, r))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("image", type=Path)
    ap.add_argument("--base", type=lambda s: int(s, 0), required=True)
    sub = ap.add_subparsers(dest="cmd", required=True).add_parser("query").add_subparsers(dest="what", required=True)
    sub.add_parser("strings").add_argument("regex")
    sub.add_parser("xref").add_argument("target", help="VA (0x...) or string regex")
    sub.add_parser("callers").add_argument("target", help="function VA (0x...)")
    m = sub.add_parser("mmio")
    m.add_argument("--prefix")
    m.add_argument("--pages", action="store_true", help="group by 4 KiB page, counts only")
    args = ap.parse_args(argv)
    img = Image.load(args.image, args.base)
    {"strings": cmd_strings, "xref": cmd_xref, "mmio": cmd_mmio, "callers": cmd_callers}[args.what](img, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
