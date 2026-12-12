#!/usr/bin/env python3
"""E2756: [TAG] strings reached through code-loaded data tables (libmpr.so, libObj.so).

E2742 (``elf_tag_xrefs``) raises a ``[TAG]`` item to LOCATED when one of its strings
has a verified code reference: an instruction pattern that forms the string's
address, re-checked by flow-following decoding. It left 108 libmpr.so and 28
libObj.so tags UNMAPPED. Most libmpr ones (102, reason ``data_reference_only``)
are reached only through relocated pointer words in data: the help and name
strings of command tables and arrays of string pointers.

This tool adds one step to E2742's rule. A tag is LOCATED when one of its pointer
words lies inside a data table whose **first address** has a verified code
reference, found and verified by E2742's own scanner and verifier
(``scan_candidates`` / ``verify``) unchanged, with the table start as the target.
A table is recognised only in one of two exact layouts:

* ``records``: consecutive 12-byte records ``{string*, handler, string* or 0}``.
  Both string words are relocated pointers to NUL-terminated printable text in
  ``.rodata``; the handler is a relocated odd (Thumb) pointer into ``.text`` (what
  E2742 calls a ``code_pointer`` function start). The table runs
  from the first such record (walking back) to a terminating record of three
  unrelocated zero words, which must exist within 1,024 records. The tag's word
  must be the record's first or third word.
* ``pointers``: a run of consecutive relocated string pointers (as above). A run is
  split at every address that a relocated literal word in ``.text`` points to, since
  such an address may start a separate object; the tag's word belongs to the part
  that holds it.

Commands: ``build`` (write the ledger), ``verify`` (rebuild and compare),
``apply`` (UNMAPPED -> LOCATED, evidence ``E2756``), ``check``. Offline only.
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter, defaultdict
import hashlib
import json
import re
import sys
from pathlib import Path

from tools.research import elf_tag_xrefs as x

ROOT = Path(__file__).resolve().parents[2]
DEV = ROOT / "firmware/extracted_a6400/firmware.tar_unpacked/0700_part_image/dev"
SCHEMA = "elf-tag-tables-v1"
EVIDENCE = "E2756"
LEDGER = "tag-tables.jsonl"
MAX_RECORDS = 1024
RULE = ("A tag becomes LOCATED when one of its relocated pointer words lies in a 'records' "
        "or 'pointers' data table whose first address has a verified code reference "
        "(E2742's scanner and verifier, target = table start). Only UNMAPPED items change, "
        "and nothing is raised above LOCATED.")
LIBRARIES = {
    # key: (map dir, image file, SHA-256 of E2742's committed ledger with LF line ends)
    "libmpr": ("docs/libmpr-map", "nflasha15_unpacked/lib/libmpr.so",
               "edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5"),
    "libobj": ("docs/libobj-map", "nflasha15_unpacked/lib/libObj.so",
               "ccebfd889f739a04ad2f45d6bac0db4f5eb5463453a5317010a6213a9618ff2a"),
}
LEDGER_SHA256 = {"libmpr": "5cbaa32fc9f80935b60a175221d24a494ca9cab6e126ac836b805574139f9065",
                 "libobj": "f21013ffcfd06f4f151452171979efa0de3e9dcd9d3e42ef8eef4d8d65a33166"}


def lf_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def hx(v: int) -> str:
    return f"0x{v:08x}"


class Tables:
    """The two table layouts over one image (load base 0)."""

    def __init__(self, image: x.Image, boundaries: list[int]) -> None:
        self.image = image
        ro = image.sections[".rodata"]
        text = image.sections[".text"]
        self.ro = (ro.addr, ro.addr + ro.size)
        self.text = (text.addr, text.addr + text.size)
        self.starts = set(boundaries)
        self.object_starts = sorted({rv[1] for off in image.relocs
                                     if text.addr <= off < text.addr + text.size
                                     and (rv := image.relocated_value(off)) is not None})

    def string_ptr(self, a: int) -> bool:
        rv = self.image.relocated_value(a)
        if rv is None or not (self.ro[0] <= rv[1] < self.ro[1]):
            return False
        off = self.image.file_offset(rv[1])
        data = self.image.data
        nul = data.find(b"\x00", off) if off is not None else -1
        return nul >= 0 and all(32 <= b < 127 or b in (9, 10, 13) for b in data[off:nul])

    def code_ptr(self, a: int) -> bool:
        rv = self.image.relocated_value(a)
        return rv is not None and rv[1] & 1 == 1 and self.text[0] <= rv[1] < self.text[1]

    def null_word(self, a: int) -> bool:
        return self.image.read_word(a) == 0 and a not in self.image.relocs

    def record(self, p: int) -> bool:
        return (self.string_ptr(p) and self.code_ptr(p + 4)
                and (self.string_ptr(p + 8) or self.null_word(p + 8)))

    def terminator(self, p: int) -> bool:
        return all(self.null_word(p + 4 * i) for i in range(3))

    def containing(self, a: int) -> tuple[str, int, int, int] | None:
        """``(layout, start, end, entries)`` of the table holding word ``a``, or None."""
        for p in (a, a - 8):
            if not self.record(p):
                continue
            s = p
            while self.record(s - 12):
                s -= 12
            e = p
            for _ in range(MAX_RECORDS):
                if self.terminator(e):
                    return "records", s, e + 12, (e - s) // 12
                if not self.record(e):
                    return None
                e += 12
            return None
        if self.string_ptr(a):
            s = a
            while self.string_ptr(s - 4):
                s -= 4
            e = a
            while self.string_ptr(e):
                e += 4
            i = bisect.bisect_right(self.object_starts, a) - 1
            if i >= 0 and self.object_starts[i] > s:
                s = self.object_starts[i]
            if i + 1 < len(self.object_starts) and self.object_starts[i + 1] < e:
                e = self.object_starts[i + 1]
            return "pointers", s, e, (e - s) // 4
        return None


class _Starts:
    """``elf_tag_xrefs.scan_candidates`` hook: 'tagged' addresses are the table starts."""

    def __init__(self, starts: set[int]) -> None:
        self.starts = starts

    def suffix_tags(self, v: int) -> set[str]:
        return {"table"} if v in self.starts else set()


def build(library: str, tree: Path = DEV) -> dict:
    map_rel, image_rel, e2742_pin = LIBRARIES[library]
    map_dir = ROOT / map_rel
    e2742_path = map_dir / "tag-xrefs.jsonl"
    if lf_sha256(e2742_path) != e2742_pin:
        raise SystemExit(f"{e2742_path}: not the pinned E2742 ledger")
    e2742 = [json.loads(line) for line in e2742_path.read_text(encoding="utf-8").splitlines() if line]
    data = (Path(tree) / image_rel).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    denom, shards = x.load_map(map_dir)
    if denom.get("image_sha256") != sha or e2742[0]["image_sha256"] != sha:
        raise SystemExit(f"{image_rel}: SHA-256 {sha} does not match the map and E2742")
    image = x.Image(data)
    tags = x.collect_tag_strings(data, image.sections)
    items = {it["tag"]: (sh["domain"], it) for _p, sh in shards for it in sh.get("tags", [])}

    # Pointer words, re-derived with E2742's scan and cross-checked against its ledger.
    words: dict[str, list[tuple[int, str, int]]] = defaultdict(list)
    for d in x.scan_data_refs(image, tags):
        if d["kind"].endswith("_text") or d["kind"] == "absolute_word":
            continue
        for t in tags.suffix_tags(d["target"]):
            words[t].append((int(d["addr"], 16), d["kind"], d["target"]))
    ledger_refs = {r["tag"]: sorted(int(d["addr"], 16) for d in r["data_refs"]
                                    if d["kind"] != "absolute_word")
                   for r in e2742[1:]}
    # Rebuild the historical cohort from its pinned predecessor, even after
    # the current shards acquire later evidence for some of the same tags.
    examined = sorted(row["tag"] for row in e2742[1:] if row["state"] == "UNMAPPED")
    for t in examined:
        if sorted(a for a, _k, _v in words.get(t, [])) != ledger_refs.get(t, []):
            raise SystemExit(f"{t}: pointer words differ from E2742's ledger")

    ctx = x.build_context(image)
    layouts = Tables(image, ctx.boundaries)
    table_of: dict[int, tuple] = {}
    for t in examined:
        for a, _k, _v in words.get(t, []):
            table_of[a] = layouts.containing(a)
    starts = {tb[1] for tb in table_of.values() if tb}
    dec = x.FlowDecoder(image)
    refs: dict[int, list[dict]] = defaultdict(list)
    rejected: Counter = Counter()
    for c in x.scan_candidates(image, _Starts(starts), ctx.boundaries):
        rec = x.verify(dec, ctx, c)
        if rec["verified"]:
            refs[c.target].append(x._compact_site(rec))
        else:
            rejected[rec["reason"]] += 1

    tables = {}
    for tb in sorted({tb for tb in table_of.values() if tb}, key=lambda t: t[1]):
        layout, s, e, n = tb
        tables[s] = {"record": "table", "start": hx(s), "end": hx(e), "layout": layout,
                     "entries": n, "code_refs": sorted(refs.get(s, []), key=lambda r: r["site"])}
    rows, counts = [], Counter()
    for t in examined:
        dom, _ = items[t]
        hits = []
        for a, kind, _v in sorted(words.get(t, [])):
            tb = table_of.get(a)
            hits.append({"word": hx(a), "kind": kind,
                         "table": hx(tb[1]) if tb else None,
                         "loaded": bool(tb and refs.get(tb[1]))})
        located = any(h["loaded"] for h in hits)
        reason = None if located else ("table_not_loaded" if any(h["table"] for h in hits)
                                       else "no_table" if hits else "no_pointer_word")
        counts["newly_located" if located else f"unmapped_{reason}"] += 1
        rows.append({"record": "tag", "tag": t, "domain": dom, "prior_state": "UNMAPPED",
                     "state": "LOCATED" if located else "UNMAPPED", "reason": reason,
                     "words": hits})
    used = {h["table"] for r in rows for h in r["words"] if h["loaded"]}
    header = {
        "record": "header", "schema": SCHEMA, "evidence": EVIDENCE, "library": library,
        "image": Path(image_rel).name, "image_sha256": sha, "e2742_ledger_sha256": e2742_pin,
        "rule": RULE, "tables_found": len(tables),
        "tables_loaded": sum(1 for s in tables if tables[s]["code_refs"]),
        "tables_used": len(used),
        "layouts_used": dict(Counter(tables[int(s, 16)]["layout"] for s in used)),
        "candidates_rejected": dict(sorted(rejected.items())),
        "examined": len(examined), "counts": dict(sorted(counts.items())),
    }
    return {"header": header, "tables": [tables[s] for s in sorted(tables)], "tags": rows}


def ledger_text(result: dict) -> str:
    lines = [result["header"]] + result["tables"] + result["tags"]
    return "".join(json.dumps(r, sort_keys=True, separators=(",", ":")) + "\n" for r in lines)


def read_ledger(library: str, pin: bool = True) -> list[dict]:
    path = ROOT / LIBRARIES[library][0] / LEDGER
    if pin and lf_sha256(path) != LEDGER_SHA256[library]:
        raise SystemExit(f"{path}: SHA-256 {lf_sha256(path)} is not the E2756 pin")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


_ENTRY = (r'("tag": {tag},(?:\s+"(?:occurrences|sample_vaddr)": [^,\n]+,)*)(\s+)'
          r'"state": "UNMAPPED",(\s+)"evidence": \[\]')


def apply(library: str, rows: list[dict], map_dir: Path | None = None) -> Counter:
    map_dir = Path(map_dir or ROOT / LIBRARIES[library][0])
    raise_ = {r["tag"] for r in rows if r["record"] == "tag" and r["state"] == "LOCATED"}
    moved: Counter = Counter()
    for path in sorted((map_dir / "shards").glob("*.json")):
        raw = path.read_bytes()
        crlf = b"\r\n" in raw
        text = raw.decode("utf-8").replace("\r\n", "\n")
        data = json.loads(text)
        for it in data.get("tags", []):
            if it["tag"] not in raise_ or it["state"] != "UNMAPPED":
                continue
            pat = re.compile(_ENTRY.format(tag=re.escape(json.dumps(it["tag"]))))
            hits = pat.findall(text)
            if len(hits) != 1:
                raise SystemExit(f"{path.name}: {len(hits)} text matches for tag {it['tag']}")
            gap = hits[0][2]
            text = pat.sub(lambda m: (f'{m.group(1)}{m.group(2)}"state": "LOCATED",{m.group(3)}'
                                      f'"evidence": [{gap}  "{EVIDENCE}"{gap}]'), text, count=1)
            it["state"], it["evidence"] = "LOCATED", [EVIDENCE]
            moved[data["domain"]] += 1
        if moved[data["domain"]]:
            if json.loads(text) != data:
                raise SystemExit(f"{path.name}: text edit does not match the expected data")
            path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    return moved


def check(library: str, rows: list[dict], map_dir: Path | None = None) -> dict:
    map_dir = Path(map_dir or ROOT / LIBRARIES[library][0])
    want = {r["tag"]: r["state"] for r in rows if r["record"] == "tag"}
    _denom, shards = x.load_map(map_dir)
    tagged = Counter()
    for _p, sh in shards:
        for it in sh.get("tags", []):
            cites = EVIDENCE in it.get("evidence", [])
            if it["tag"] in want:
                if want[it["tag"]] == "LOCATED" and (it["state"] == "UNMAPPED" or not cites):
                    raise SystemExit(f"{it['tag']}: expected located citing {EVIDENCE}, found {it['state']} {it.get('evidence')}")
                if want[it["tag"]] == "UNMAPPED" and cites:
                    raise SystemExit(f"{it['tag']}: expected no {EVIDENCE} citation, found {it['state']}")
            elif cites:
                raise SystemExit(f"{it['tag']}: cites {EVIDENCE} but is not in the ledger")
            if cites:
                tagged[sh["domain"]] += 1
    return {"located_by_e2756": sum(tagged.values()), "by_shard": dict(sorted(tagged.items()))}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("command", choices=("build", "verify", "apply", "check"))
    ap.add_argument("library", choices=sorted(LIBRARIES))
    ap.add_argument("--tree", type=Path, default=DEV)
    a = ap.parse_args(argv)
    path = ROOT / LIBRARIES[a.library][0] / LEDGER
    if a.command in ("build", "verify"):
        result = build(a.library, a.tree)
        print(json.dumps(result["header"]["counts"], sort_keys=True))
        text = ledger_text(result)
        if a.command == "build":
            path.write_text(text, encoding="utf-8", newline="\n")
            print(f"wrote {path} sha256 {hashlib.sha256(text.encode()).hexdigest()}")
            return 0
        same = text == path.read_text(encoding="utf-8").replace("\r\n", "\n")
        print("verify: ledger reproduced" if same else "verify: ledger DIFFERS")
        return 0 if same else 1
    rows = read_ledger(a.library)
    if a.command == "apply":
        print(json.dumps(dict(sorted(apply(a.library, rows).items()))))
    else:
        print(json.dumps(check(a.library, rows), indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
