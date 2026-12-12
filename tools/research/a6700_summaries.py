"""Render the generated ILCE-6700 summary regions from the evidence records and the map.

One ILCE-6700 result used to be hand-written in up to six places (architecture review P1).
This tool makes the evidence records (``docs/evidence/``: H1 title, ``**Date:**`` line) and
the map sources (``docs/map/sources/qemu-a6700.toml`` and ``a6700-cp.toml``: claims and
frontier items) the only hand-written inputs for these regions:

* ``docs/a6700-cp/FINDINGS.md``: ``a6700-update`` (current batch and frontier) and
  ``a6700-index`` (section (g), records from ``index_from`` on);
* ``AGENTS.md``: ``a6700-checkpoint`` (the section 3 checkpoint line);
* ``docs/CURRENT_STATE.md``: ``a6700-current`` (the latest co-sim paragraph).

Each region sits between ``<!-- generated:NAME -->`` and ``<!-- /generated:NAME -->``. Text
outside the markers stays hand-written and is never touched. The few hand-chosen parameters
(first record of the current batch, the frontier ids to show, fixed checkpoint wording) live
in ``docs/a6700-cp/summary.toml``.

Usage::

    python -m tools.research.a6700_summaries --check   # default, exit 1 on drift (CI)
    python -m tools.research.a6700_summaries --write   # rewrite the regions in place
    python -m tools.research.a6700_summaries --stdout  # print the rendered regions
"""
from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG_REL = "docs/a6700-cp/summary.toml"
FRONTIER_TABLE_DIR = "docs/a6700-cp/frontier"
EVIDENCE_REL = "docs/evidence"
MAP_SOURCES = ("docs/map/sources/qemu-a6700.toml", "docs/map/sources/a6700-cp.toml")
FIRST_A6700_RECORD = 9201
WITHDRAWN = ("retracted", "refuted")

# Legacy four-digit ids and seven-digit lane ids (tools/research/record_ids.py).
_EID = re.compile(r"^E([1-9]\d{6}|\d{4})(?!\d)")
_RECORD_FILE = re.compile(r"^([1-9]\d{6}|\d{4})-a6700-.*\.md$")
_TITLE = re.compile(r"^#\s+E(?:[1-9]\d{6}|\d{4})\s*[-:–—]\s*(.+?)\s*$")
_DATE = re.compile(r"\*\*Date:\*\*\s*(\d{4}-\d{2}-\d{2})")


class RegionError(ValueError):
    """A generated region's markers are missing, duplicated or out of order."""


def _markers(name: str) -> tuple[str, str]:
    return f"<!-- generated:{name} -->", f"<!-- /generated:{name} -->"


def find_region(text: str, name: str) -> tuple[int, int]:
    """Return (start, end) offsets of the body between the markers of region ``name``."""
    begin, end = _markers(name)
    if text.count(begin) != 1 or text.count(end) != 1:
        raise RegionError(
            f"region {name!r}: expected exactly one {begin!r} and one {end!r} "
            f"(found {text.count(begin)} and {text.count(end)})"
        )
    start = text.index(begin) + len(begin)
    stop = text.index(end)
    if stop < start:
        raise RegionError(f"region {name!r}: end marker precedes begin marker")
    return start, stop


def replace_region(text: str, name: str, body: str) -> str:
    """Replace the body of region ``name``; everything outside the markers is kept byte for byte."""
    start, stop = find_region(text, name)
    return text[:start] + "\n" + body.strip("\n") + "\n" + text[stop:]


def region_body(text: str, name: str) -> str:
    start, stop = find_region(text, name)
    return text[start:stop].strip("\n")


@dataclass(frozen=True)
class Record:
    number: int
    rel: str  # path relative to docs/evidence
    title: str
    date: str

    @property
    def eid(self) -> str:
        return f"E{self.number}"


def load_records(root: Path) -> dict[int, Record]:
    """All ILCE-6700 evidence records (``NNNN-a6700-*.md``, NNNN >= 9201) by number."""
    records: dict[int, Record] = {}
    for path in sorted((root / EVIDENCE_REL).glob("*.md")):
        match = _RECORD_FILE.match(path.name)
        if not match or int(match.group(1)) < FIRST_A6700_RECORD:
            continue
        number = int(match.group(1))
        text = path.read_text(encoding="utf-8", errors="replace")
        title = ""
        for line in text.splitlines():
            if line.startswith("# "):
                found = _TITLE.match(line)
                title = found.group(1) if found else line[2:].strip()
                break
        date = _DATE.search(text[:4000])
        records.setdefault(number, Record(number, path.name, title, date.group(1) if date else ""))
    return records


def load_map(root: Path) -> tuple[list[dict], dict[str, dict]]:
    """Claims (list) and frontier items (by id) of the ILCE-6700 map areas."""
    claims: list[dict] = []
    frontier: dict[str, dict] = {}
    for rel in MAP_SOURCES:
        data = tomllib.loads((root / rel).read_text(encoding="utf-8"))
        claims.extend(data.get("claim", []))
        for item in data.get("frontier", []):
            frontier[item["id"]] = item
    return claims, frontier


def _eid_numbers(refs) -> set[int]:
    numbers = set()
    for ref in refs or []:
        match = _EID.match(str(ref))
        if match:
            numbers.add(int(match.group(1)))
    return numbers


def _claim_key(cid: str) -> tuple[int, str]:
    digits = re.sub(r"\D", "", cid)
    return (int(digits) if digits else 0, cid)


@dataclass(frozen=True)
class Context:
    config: dict
    records: dict[int, Record]
    claims: list[dict]
    frontier: dict[str, dict]
    tables: dict[str, dict] | None = None

    def batch(self) -> list[Record]:
        first = int(self.config["findings"]["update_from"].lstrip("E"))
        return [rec for num, rec in sorted(self.records.items()) if num >= first]

    def batch_claims(self) -> list[dict]:
        numbers = {rec.number for rec in self.batch()}
        return sorted((c for c in self.claims if _eid_numbers(c.get("evidence")) & numbers),
                      key=lambda c: _claim_key(c["id"]))

    def withdrawn(self) -> list[dict]:
        """Withdrawn claims tied to the batch: cited by a batch record or superseded by a batch claim."""
        batch_ids = {c["id"] for c in self.batch_claims()}
        numbers = {rec.number for rec in self.batch()}
        out = [c for c in self.claims if c.get("status") in WITHDRAWN
               and (c.get("superseded_by") in batch_ids or _eid_numbers(c.get("evidence")) & numbers)]
        return sorted(out, key=lambda c: _claim_key(c["id"]))

    def frontiers(self) -> list[dict]:
        ids = self.config["findings"]["frontiers"]
        missing = [fid for fid in ids if fid not in self.frontier]
        if missing:
            raise KeyError(f"{CONFIG_REL}: frontier ids not in the map: {missing}")
        return [self._with_table(self.frontier[fid]) for fid in ids]

    def _with_table(self, item: dict) -> dict:
        """F-144: the hypothesis table is the source of a frontier's status (and title, when set),
        so a status change touches only ``docs/a6700-cp/frontier/<id>.toml``."""
        fr = (self.tables or {}).get(item["id"], {}).get("frontier", {})
        out = dict(item)
        if fr.get("status"):
            out["state"] = fr["status"]
        if fr.get("title"):
            out["title"] = fr["title"]
        return out


def _link(rec: Record, prefix: str) -> str:
    return f"[{rec.eid}]({prefix}{rec.rel})"


def _range(items: list[str]) -> str:
    if not items:
        return "none"
    return items[0] if len(items) == 1 else f"{items[0]}-{items[-1]}"


def _withdrawn_text(ctx: Context) -> str:
    parts = []
    for claim in ctx.withdrawn():
        text = f"{claim['id']} {claim['status']}"
        if claim.get("superseded_by"):
            text += f" (superseded by {claim['superseded_by']})"
        parts.append(text)
    return "; ".join(parts)


def render_update(ctx: Context) -> str:
    batch = ctx.batch()
    if not batch:
        raise ValueError(f"{CONFIG_REL}: no ILCE-6700 record at or after update_from")
    dates = sorted(rec.date for rec in batch if rec.date)
    claim_ids = [c["id"] for c in ctx.batch_claims()]
    head = f"{batch[0].eid}-{batch[-1].eid}; map claims {_range(claim_ids)}"
    withdrawn = _withdrawn_text(ctx)
    if withdrawn:
        head += f"; {withdrawn}"
    lines = [
        "<!-- Rendered by `python -m tools.research.a6700_summaries --write` from the records and the map;"
        " edit the sources, not this block. -->",
        f"**Update {dates[-1] if dates else 'undated'} ({head}), current frontier:**",
        "",
    ]
    for item in ctx.frontiers():
        table = (ctx.tables or {}).get(item["id"])
        if table is not None:
            lines += render_frontier_table(item, table)
            continue
        lines.append(f"- **{item['id']} ({item['state']}):** {item['title']}")
        if item.get("next"):
            lines.append(f"  **Next:** {item['next']}")
    lines += ["", "Records in this batch (titles from the records):", ""]
    lines += [f"- {_link(rec, '../evidence/')} {rec.title}" for rec in batch]
    return "\n".join(lines)


def render_frontier_table(item: dict, table: dict) -> list[str]:
    """Frontier paragraph from its hypothesis table (``docs/a6700-cp/frontier/<id>.toml``, Rec 5)."""
    fr = table.get("frontier", {})
    rows = table.get("hypothesis", [])
    lines = [f"- **{item['id']} ({item['state']}):** {fr.get('statement') or item['title']} "
             f"Facts: {', '.join(fr.get('facts', [])) or 'none'}. Hypotheses "
             f"([table](frontier/{item['id']}.toml), updated {fr.get('updated', 'undated')}):"]
    for row in rows:
        text = f"  - **{row['id']} ({row.get('status', '?')}):** {row.get('statement', '').strip()}"
        disc = row.get("discriminator")
        if row.get("status") == "open" and isinstance(disc, dict):
            text += f" *Discriminator ({disc.get('kind')}):* {str(disc.get('text', '')).strip()}"
        lines.append(text)
    return lines


def load_tables(root: Path, ids) -> dict[str, dict]:
    out = {}
    for fid in ids:
        path = root / FRONTIER_TABLE_DIR / f"{fid}.toml"
        if path.is_file():
            out[fid] = tomllib.loads(path.read_text(encoding="utf-8"))
    return out


def render_index(ctx: Context) -> str:
    first = int(ctx.config["findings"]["index_from"].lstrip("E"))
    rows = [f"- {_link(rec, '../evidence/')} {rec.title}"
            for num, rec in sorted(ctx.records.items()) if num >= first]
    return "\n".join(rows)


def _sentence(text: str) -> str:
    """F-082: a frontier title joined into running text ends its own sentence."""
    text = text.strip()
    return text if not text or text[-1] in ".!?" else text + "."


def render_checkpoint(ctx: Context) -> str:
    batch = ctx.batch()
    last = max(ctx.records)
    cfg = ctx.config["agents"]
    frontier = " ".join(f"{item['id']}: {_sentence(item['title'])}" for item in ctx.frontiers())
    return cfg["template"].format(first=f"E{FIRST_A6700_RECORD}", last=f"E{last}",
                                  frontier=frontier, batch_first=batch[0].eid).strip()


def render_current(ctx: Context) -> str:
    batch = ctx.batch()
    dates = sorted(rec.date for rec in batch if rec.date)
    frontier = " ".join(f"**{item['id']} ({item['state']}):** {_sentence(item['title'])}"
                        for item in ctx.frontiers())
    links = ", ".join(_link(rec, "evidence/") for rec in batch)
    withdrawn = _withdrawn_text(ctx)
    text = (f"**Latest ({batch[0].eid}-{batch[-1].eid}, {dates[-1] if dates else 'undated'}; rendered from the "
            f"records and the map by `tools.research.a6700_summaries`):** {frontier} Records: {links}.")
    if withdrawn:
        text += f" Withdrawn claims: {withdrawn}."
    text += " Full batch summary and next steps: [a6700-cp/FINDINGS.md](a6700-cp/FINDINGS.md)."
    return text


# (file, region, renderer)
REGIONS = (
    ("docs/a6700-cp/FINDINGS.md", "a6700-update", render_update),
    ("docs/a6700-cp/FINDINGS.md", "a6700-index", render_index),
    ("AGENTS.md", "a6700-checkpoint", render_checkpoint),
    ("docs/CURRENT_STATE.md", "a6700-current", render_current),
)


def _agents_path(root: Path) -> Path:
    for name in ("AGENTS.md", "AGENTS.MD"):
        if (root / name).is_file():
            return root / name
    return root / "AGENTS.md"


def build_context(root: Path) -> Context:
    config = tomllib.loads((root / CONFIG_REL).read_text(encoding="utf-8"))
    claims, frontier = load_map(root)
    tables = load_tables(root, config.get("findings", {}).get("frontiers", []))
    return Context(config, load_records(root), claims, frontier, tables)


def render_all(root: Path) -> dict[Path, str]:
    """Rendered full text of every target file (only the regions differ from disk)."""
    ctx = build_context(root)
    out: dict[Path, str] = {}
    for rel, name, renderer in REGIONS:
        path = _agents_path(root) if rel == "AGENTS.md" else root / rel
        text = out.get(path)
        if text is None:
            text = path.read_text(encoding="utf-8")
        out[path] = replace_region(text, name, renderer(ctx))
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="exit 1 if a region is stale (default)")
    mode.add_argument("--write", action="store_true", help="rewrite the regions in place")
    mode.add_argument("--stdout", action="store_true", help="print the rendered regions")
    parser.add_argument("--root", type=Path, default=ROOT, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        rendered = render_all(root)
    except (RegionError, KeyError, ValueError, OSError) as exc:
        print(f"a6700_summaries: {exc}", file=sys.stderr)
        return 2
    if args.stdout:
        ctx = build_context(root)
        for rel, name, renderer in REGIONS:
            print(f"===== {rel} :: {name}\n{renderer(ctx)}\n")
        return 0
    stale = []
    for path, text in rendered.items():
        current = path.read_text(encoding="utf-8")
        if current != text:
            stale.append(path)
            if args.write:
                path.write_bytes(text.encode("utf-8"))
                print(f"wrote {path.relative_to(root).as_posix()}")
    if args.write:
        if not stale:
            print("generated ILCE-6700 regions are current")
        return 0
    if stale:
        for path in stale:
            print(f"stale generated region in {path.relative_to(root).as_posix()}", file=sys.stderr)
        print("run: python -m tools.research.a6700_summaries --write", file=sys.stderr)
        return 1
    print(f"generated ILCE-6700 regions are current ({len(REGIONS)} regions, {len(rendered)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
