"""Compact digest of a range of evidence records (F-032).

Reading E9572..E9625 in full is about 500 KB; this prints one short block per record: the
title, the result (or answer, verdict, summary), the corrections, and the next boundary, each
cut to a few lines. Sections are found by their heading text, so records of any template work;
a record without a matching heading prints "-" for it (the record is still listed).

Usage, from the repository root:

    python -m tools.research.evidence_digest E9572..E9625
    python -m tools.research.evidence_digest E9625 E9630..E9632 --sections title,result,next
    python -m tools.research.evidence_digest 9600..9610 --max-lines 3 --json

Sections: title, result, corrections, next, open, failures. ``--max-lines`` bounds each section
(default 4 lines of at most ``--width`` characters); ``--full`` prints the matched sections whole.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import textwrap
from pathlib import Path
from typing import Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
EVIDENCE_DIR = REPO_ROOT / "docs" / "evidence"
DEFAULT_SECTIONS = ("title", "result", "corrections", "next")

# Heading patterns per section (case-insensitive, matched against the heading text without
# its number). The first matching heading wins.
SECTION_PATTERNS = {
    "result": r"\b(result|answer|verdict|summary|in short|conclusion)",
    "corrections": r"\bcorrection",
    "next": r"\bnext (boundary|step)",
    "open": r"\bopen question|\bnot established|\bundetermined",
    "failures": r"\bfailure",
}
# Header bullets (``- **Corrections in this record:** ...``) that stand in for a section.
BULLET_PATTERNS = {
    "corrections": r"^\s*[-*]\s+\*\*(corrections?|supersedes|superseded)[^*]*\*\*:?\s*(.*)",
    "result": r"^\s*[-*]\s+\*\*(result|verdict|answer)[^*]*\*\*:?\s*(.*)",
}
_HEAD = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
_NUM = re.compile(r"^[0-9][0-9.]*\s*")


class DigestError(ValueError):
    """A refused range or record; the message says why."""


def parse_ids(specs: Sequence[str]) -> list[int]:
    """``E9572..E9625``, ``9600-9610``, ``E9625`` -> sorted record numbers."""
    out: set[int] = set()
    for spec in specs:
        for part in spec.split(","):
            part = part.strip()
            if not part:
                continue
            m = re.fullmatch(r"[Ee]?(\d+)\s*(?:\.\.|-|:)\s*[Ee]?(\d+)", part)
            if m:
                lo, hi = int(m.group(1)), int(m.group(2))
                if hi < lo:
                    raise DigestError(f"{part}: empty range")
                if hi - lo > 2000:
                    raise DigestError(f"{part}: more than 2000 records")
                out.update(range(lo, hi + 1))
                continue
            m = re.fullmatch(r"[Ee]?(\d+)", part)
            if not m:
                raise DigestError(f"{part}: not a record id or range (E9572..E9625)")
            out.add(int(m.group(1)))
    return sorted(out)


def record_files(num: int, root: Path = EVIDENCE_DIR) -> list[Path]:
    """Top-level record files for ``num`` (``9625-*.md`` or ``0095-*.md``)."""
    return sorted(root.glob(f"{num:04d}-*.md"))


def split_sections(text: str) -> tuple[str, list[str], list[tuple[str, list[str]]]]:
    """(title, header lines before the first ``##``, [(heading, body lines)])."""
    title = ""
    header: list[str] = []
    sections: list[tuple[str, list[str]]] = []
    cur: list[str] | None = None
    level = 0
    for line in text.splitlines():
        m = _HEAD.match(line)
        if m and not title and len(m.group(1)) == 1:
            title = m.group(2)
            continue
        if m and len(m.group(1)) >= 2:
            lv = len(m.group(1))
            if cur is None or lv <= level or not sections:
                level = lv
                cur = []
                sections.append((m.group(2), cur))
                continue
        if cur is None:
            header.append(line)
        else:
            cur.append(line)
    return title, header, sections


def _heading_key(heading: str) -> str:
    return _NUM.sub("", heading.lstrip("#").strip()).lower()


def extract(text: str, wanted: Sequence[str]) -> dict:
    title, header, sections = split_sections(text)
    out: dict = {}
    for key in wanted:
        if key == "title":
            out["title"] = title
            continue
        pat = SECTION_PATTERNS.get(key)
        if pat is None:
            raise DigestError(f"unknown section {key!r} (choose from title, "
                              f"{', '.join(SECTION_PATTERNS)})")
        body = None
        for heading, lines in sections:
            if re.search(pat, _heading_key(heading)):
                body = {"heading": heading, "lines": [ln for ln in lines if ln.strip()]}
                break
        if body is None and key in BULLET_PATTERNS:
            for ln in header:
                m = re.match(BULLET_PATTERNS[key], ln, re.I)
                if m:
                    body = {"heading": "(header)", "lines": [m.group(2)]}
                    break
        if body is None and key == "result":
            # Records without a result heading: the first paragraph of the first section.
            for heading, lines in sections[:1]:
                para = []
                for ln in lines:
                    if not ln.strip():
                        if para:
                            break
                        continue
                    para.append(ln)
                if para:
                    body = {"heading": f"{heading} (first paragraph)", "lines": para}
        out[key] = body
    return out


def _squash(lines: list[str], max_lines: int, width: int, full: bool) -> list[str]:
    if full:
        return lines
    text = " ".join(ln.strip() for ln in lines)
    wrapped = textwrap.wrap(text, width) or [""]
    if len(wrapped) > max_lines:
        wrapped = wrapped[:max_lines]
        wrapped[-1] = wrapped[-1][: max(0, width - 4)] + " ..."
    return wrapped


def digest(ids: Sequence[int], wanted: Sequence[str], root: Path = EVIDENCE_DIR) -> list[dict]:
    out = []
    for num in ids:
        files = record_files(num, root)
        if not files:
            out.append({"id": num, "missing": True})
            continue
        for f in files:
            rec = {"id": num, "file": f.name, "bytes": f.stat().st_size}
            rec.update(extract(f.read_text(encoding="utf-8", errors="replace"), wanted))
            out.append(rec)
    return out


def format_digest(recs: list[dict], wanted: Sequence[str], max_lines: int, width: int,
                  full: bool) -> str:
    lines: list[str] = []
    missing = [r["id"] for r in recs if r.get("missing")]
    for r in recs:
        if r.get("missing"):
            continue
        title = r.get("title") or "(no title)"
        if "title" in wanted:
            lines.append(f"== E{r['id']} ({r['bytes'] // 1024} KB) {title}"[: width * 2])
        else:
            lines.append(f"== E{r['id']} {r['file']}")
        for key in wanted:
            if key == "title":
                continue
            body = r.get(key)
            if body is None:
                lines.append(f"  {key}: -")
                continue
            sq = _squash(body["lines"], max_lines, width, full)
            lines.append(f"  {key}: {sq[0]}")
            lines.extend(f"    {s}" for s in sq[1:])
    if missing:
        lines.append(f"(no record file for: {', '.join(f'E{m}' for m in missing)})")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="evidence_digest", description=__doc__.split("\n\n")[0])
    ap.add_argument("ids", nargs="+", help="E9572..E9625, E9625, 9600-9610 (comma lists too)")
    ap.add_argument("--sections", default=",".join(DEFAULT_SECTIONS),
                    help="comma list: title,result,corrections,next,open,failures")
    ap.add_argument("--max-lines", type=int, default=4)
    ap.add_argument("--width", type=int, default=110)
    ap.add_argument("--full", action="store_true", help="print matched sections whole")
    ap.add_argument("--root", type=Path, default=EVIDENCE_DIR, help=argparse.SUPPRESS)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        wanted = [s.strip() for s in args.sections.split(",") if s.strip()]
        recs = digest(parse_ids(args.ids), wanted, args.root)
    except DigestError as exc:
        print(f"evidence_digest: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(recs, indent=1))
    else:
        print(format_digest(recs, wanted, args.max_lines, args.width, args.full))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
