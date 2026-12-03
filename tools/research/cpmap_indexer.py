#!/usr/bin/env python3
"""Build, slice and merge the ILCE-6700 CP static census map (``cpapp-b.bin``).

Subcommands::

    build  <image> --out artifacts/analysis/cpmap --map-out docs/a6700-cp/cp-map
    slice  --domain VPH --state UNMAPPED,LOCATED [--metric registers] --limit 40
    promote <key> --metric registers --state DECODED --evidence E9481,disasm:0x00bc72aa --note ...
    merge  <worker.json> [--verifier] [--allow-demote] [--dry-run]

``build`` reads the pinned image, the Ghidra function export (``cpmap_ghidra``) and
optionally the ``a6700_calls`` side-car, runs :mod:`cpmap_scan`, writes the generated data
under ``--out`` (git-ignored: SQLite database, site ledger, report) and the tracked domain
shards, ``denominators.json`` and the progress files under ``--map-out`` (addresses, counts
and states only). Rebuilding keeps the state/evidence of every item whose key is unchanged;
an item with research that would vanish stops the build.

``slice`` lists open items of one domain as JSON so a supervisor can brief workers.
Workers write only their own notes file; ``merge`` validates it against the schema, refuses
a promotion without evidence, and writes the affected shards atomically.

Usage from the repository root::

    python -m tools.research.cpmap_ghidra export artifacts/a6700-boot/cp-fw/cpapp-b.bin \\
        --out artifacts/analysis/cpmap
    python -m tools.research.cpmap_indexer build artifacts/a6700-boot/cp-fw/cpapp-b.bin \\
        --out artifacts/analysis/cpmap --map-out docs/a6700-cp/cp-map
"""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

try:
    from tools.research import cpmap_dashboard as dashboard
    from tools.research import cpmap_domains as domains
    from tools.research import cpmap_ghidra as ghidra
    from tools.research import cpmap_scan as scan
    from tools.research import cpmap_shards as shards
except ImportError:  # pragma: no cover
    import cpmap_dashboard as dashboard  # type: ignore
    import cpmap_domains as domains  # type: ignore
    import cpmap_ghidra as ghidra  # type: ignore
    import cpmap_scan as scan  # type: ignore
    import cpmap_shards as shards  # type: ignore

DEFAULT_CALLS = Path("artifacts/a6700-boot/analysis/strmap/ghidra__a6700-headless__cp__cpapp-b.bin.calls.sqlite")
DEFAULT_STRMAP = Path("artifacts/a6700-boot/analysis/strmap/ghidra__a6700-cp__cpapp-b.bin.sqlite")
DB_NAME = "cpmap.sqlite"

SCHEMA_SQL = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE pages (page INTEGER PRIMARY KEY, domain TEXT NOT NULL, block TEXT NOT NULL,
                    block_evidence TEXT NOT NULL, model_status TEXT NOT NULL, model_ref TEXT NOT NULL,
                    registers INTEGER NOT NULL, sites INTEGER NOT NULL, reads INTEGER NOT NULL,
                    writes INTEGER NOT NULL, rmw INTEGER NOT NULL, functions INTEGER NOT NULL,
                    polls INTEGER NOT NULL, origins TEXT NOT NULL);
CREATE TABLE sites (function_va INTEGER NOT NULL, site_va INTEGER NOT NULL, address INTEGER NOT NULL,
                    page INTEGER NOT NULL, offset INTEGER NOT NULL, kind TEXT NOT NULL,
                    width INTEGER NOT NULL, origin TEXT NOT NULL, value INTEGER, conditional INTEGER NOT NULL);
CREATE TABLE registers (address INTEGER PRIMARY KEY, page INTEGER NOT NULL, domain TEXT NOT NULL,
                        reads INTEGER NOT NULL, writes INTEGER NOT NULL, rmw INTEGER NOT NULL,
                        functions INTEGER NOT NULL, polled INTEGER NOT NULL, widths TEXT NOT NULL,
                        origins TEXT NOT NULL, constant_values TEXT NOT NULL);
CREATE TABLE functions (va INTEGER PRIMARY KEY, mode TEXT NOT NULL, instructions INTEGER NOT NULL,
                        domain TEXT NOT NULL, pages TEXT NOT NULL, reads INTEGER NOT NULL,
                        writes INTEGER NOT NULL, rmw INTEGER NOT NULL, polls INTEGER NOT NULL);
CREATE TABLE function_extents (va INTEGER PRIMARY KEY, mode TEXT NOT NULL, instructions INTEGER NOT NULL,
                               first INTEGER, last INTEGER);
CREATE TABLE polls (function_va INTEGER NOT NULL, site_va INTEGER NOT NULL, address INTEGER NOT NULL,
                    branch_va INTEGER NOT NULL, test TEXT NOT NULL);
CREATE TABLE lead_bases (function_va INTEGER NOT NULL, site_va INTEGER NOT NULL, address INTEGER NOT NULL,
                         page INTEGER NOT NULL, origin TEXT NOT NULL);
CREATE TABLE intids (intid INTEGER PRIMARY KEY, slot INTEGER NOT NULL, record INTEGER NOT NULL,
                     handler INTEGER NOT NULL, mode TEXT NOT NULL, name_ptr INTEGER NOT NULL,
                     name_keyword TEXT NOT NULL, domain TEXT NOT NULL, footprint_pages TEXT NOT NULL,
                     handler_function INTEGER NOT NULL, word0 INTEGER NOT NULL, flags TEXT NOT NULL);
CREATE TABLE tasks (id INTEGER PRIMARY KEY, record INTEGER NOT NULL, entry INTEGER NOT NULL,
                    mode TEXT NOT NULL, prio INTEGER NOT NULL, stack_size INTEGER NOT NULL,
                    stack_addr INTEGER NOT NULL, domain TEXT NOT NULL, footprint_pages TEXT NOT NULL,
                    words TEXT NOT NULL);
CREATE TABLE contracts (id TEXT PRIMARY KEY, domain TEXT NOT NULL, description TEXT NOT NULL);
CREATE TABLE sweep_functions (va INTEGER PRIMARY KEY, mode TEXT NOT NULL, instructions INTEGER NOT NULL,
                              confidence TEXT NOT NULL, entry TEXT NOT NULL, flags TEXT NOT NULL,
                              incoming INTEGER NOT NULL, epilogue_match INTEGER NOT NULL);
CREATE TABLE audit_functions (va INTEGER PRIMARY KEY, mode TEXT NOT NULL, instructions INTEGER NOT NULL,
                              confidence TEXT NOT NULL, entry TEXT NOT NULL, flags TEXT NOT NULL,
                              incoming INTEGER NOT NULL, epilogue_match INTEGER NOT NULL);
CREATE TABLE declared_pages (page INTEGER PRIMARY KEY, entries TEXT NOT NULL, statuses TEXT NOT NULL,
                             evidence TEXT NOT NULL);
CREATE INDEX sites_addr ON sites(address);
CREATE INDEX sites_page ON sites(page);
CREATE INDEX sites_fn ON sites(function_va);
CREATE INDEX polls_addr ON polls(address);
"""

# INTID name keyword -> domain (the matched token is stored, never the name text).
_INTID_RULES: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(p, re.I), d) for p, d in (
        (r"jpeg|jpg", "JPG"), (r"gpe|cgl", "GPE"), (r"vph|vfx|ntscv|palv|dpl|vdf|vsync", "VPH"),
        (r"hwtimer|timer|wdt|watchdog", "TMR"), (r"pcie|pci|dmac|link", "LINK"),
        (r"aif|aic|tdl|dma|camtdl", "AIF"), (r"scu|clk|clock|reset|gic", "SCU"),
        (r"sdio|sdhc|mmc|emmc|ospi|spi|\bhs\b|adam", "STOR"), (r"isp|iif|sgc|zpd|cam|sensor|dfe|slvs", "ISP"),
        (r"uart|i2c|ssi|gpio|adc|sio|\bpio\b|keyboard|key", "PERI"),
    ))


class IndexError_(RuntimeError):
    """Inputs do not match."""


def _hx(v: int) -> str:
    return f"0x{v:08x}"


def _cstring(data: bytes, va: int, limit: int = 96) -> bytes:
    off = va - scan.IMAGE_BASE
    if not (0 <= off < len(data)):
        return b""
    end = data.find(b"\0", off, off + limit)
    return data[off:end if end >= 0 else off + limit]


def _majority(pages: list[int]) -> str:
    cnt: Counter = Counter(domains.domain_of_page(p) for p in pages)
    if not cnt:
        return domains.RESIDUE_DOMAIN
    order = list(domains.DOMAIN_IDS)
    return max(cnt, key=lambda d: (cnt[d], -order.index(d)))


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def build_index(image_path: Path, functions_path: Path, out_dir: Path,
                calls_path: Path | None = None, strmap_path: Path | None = None,
                audit_functions_path: Path | None = None) -> Path:
    data = image_path.read_bytes()
    sha = scan.check_identity(data)
    header, funcs = ghidra.load(functions_path)
    if header["image_sha256"] != sha:
        raise IndexError_("function export does not belong to this image")
    if header["functions"] != len(funcs):
        raise IndexError_(f"function export incomplete: {len(funcs)} of {header['functions']} functions")
    funcs.sort(key=lambda f: f["va"])
    ghidra_starts = {f["va"] for f in funcs}
    res, synth, sweep_stats = scan.scan_with_sweep(data, funcs)
    if ghidra_starts & {f["va"] for f in synth}:  # pragma: no cover - the sweep never starts inside an extent
        raise IndexError_("a sweep function starts at a Ghidra function entry")
    audit_funcs: list[dict] = []
    if audit_functions_path is not None and audit_functions_path.exists():
        # functions of the recall audit (cpmap_audit functions): outside every Ghidra and sweep extent, same engine
        audit_funcs = [json.loads(x) for x in audit_functions_path.read_text(encoding="utf-8").splitlines() if x]
        clash = {f["va"] for f in audit_funcs} & (ghidra_starts | {f["va"] for f in synth})
        if clash:  # pragma: no cover - the audit works on the gaps of the sweep
            raise IndexError_("an audit function starts at another function entry")
        extra = scan.scan_functions(data, audit_funcs, scan.IMAGE_BASE)
        res.sites = sorted(res.sites + extra.sites, key=lambda s: (s.function_va, s.site_va, s.address, s.kind))
        res.polls = sorted(res.polls + extra.polls, key=lambda p: (p.function_va, p.site_va, p.address))
        res.bases = sorted(res.bases + extra.bases)
        res.stats.lead_bases = len(res.bases)
        res.stats.instructions += extra.stats.instructions
    declared = domains.resolve_table_indirect(data, scan.IMAGE_BASE)
    funcs = sorted(funcs + synth + audit_funcs, key=lambda f: f["va"])  # Ghidra, sweep and audit functions, never merged
    starts = [f["va"] for f in funcs]
    fn_by_va = {f["va"]: f for f in funcs}

    sites = res.sites
    # ---- per page / register / function aggregates
    reg_acc: dict[int, dict] = {}
    page_acc: dict[int, dict] = {}
    fn_acc: dict[int, dict] = {}
    poll_addrs = {p.address for p in res.polls}
    poll_by_page: Counter = Counter(domains.page_of(p.address) for p in res.polls)
    poll_by_fn: Counter = Counter(p.function_va for p in res.polls)
    for s in sites:
        r = reg_acc.setdefault(s.address, {"r": 0, "w": 0, "rmw": 0, "fns": set(), "widths": set(),
                                           "origins": set(), "values": set()})
        r["r"] += s.kind in ("R", "RMW") and 1 or 0
        r["w"] += s.kind in ("W", "RMW") and 1 or 0
        r["rmw"] += s.kind == "RMW"
        r["fns"].add(s.function_va)
        r["widths"].add(s.width)
        r["origins"].add(s.origin)
        if s.value is not None:
            r["values"].add(s.value)
        pg = page_acc.setdefault(s.page, {"regs": set(), "sites": 0, "r": 0, "w": 0, "rmw": 0,
                                          "fns": set(), "origins": set()})
        pg["regs"].add(s.address)
        pg["sites"] += 1
        pg["r"] += s.kind in ("R", "RMW") and 1 or 0
        pg["w"] += s.kind in ("W", "RMW") and 1 or 0
        pg["rmw"] += s.kind == "RMW"
        pg["fns"].add(s.function_va)
        pg["origins"].add(s.origin)
        fa = fn_acc.setdefault(s.function_va, {"pages": set(), "r": 0, "w": 0, "rmw": 0})
        fa["pages"].add(s.page)
        fa["r"] += s.kind in ("R", "RMW") and 1 or 0
        fa["w"] += s.kind in ("W", "RMW") and 1 or 0
        fa["rmw"] += s.kind == "RMW"

    # ---- function-level footprint helpers (depth 0 and, with the side-car, depth 1)
    calls_conn = None
    if calls_path and calls_path.exists():
        calls_conn = sqlite3.connect(f"file:{calls_path}?mode=ro", uri=True)
        cmeta = dict(calls_conn.execute("SELECT key, value FROM meta").fetchall())
        if cmeta.get("executable_sha256") != sha:
            raise IndexError_("call side-car does not belong to this image")

    last_of = {f["va"]: (f["ins"][-1] + 4 if f["ins"] else f["va"] + 4) for f in funcs}

    def containing(va: int) -> int | None:
        """Function whose Ghidra extent holds ``va`` (an entry itself or inside the listed range)."""
        k = bisect_right(starts, va) - 1
        if k < 0:
            return None
        s0 = starts[k]
        return s0 if va < last_of[s0] or va == s0 else None

    def footprint(va: int) -> tuple[set[int], int]:
        f0 = containing(va)
        pages: set[int] = set()
        if f0 is None:
            return pages, 0
        pages |= fn_acc.get(f0, {}).get("pages", set())
        if calls_conn is not None:
            k = bisect_right(starts, f0)
            hi = starts[k] if k < len(starts) else scan.IMAGE_BASE + scan.IMAGE_BYTES
            for (callee,) in calls_conn.execute(
                    "SELECT DISTINCT callee_va FROM calls WHERE site_va >= ? AND site_va < ? AND callee_is_start = 1"
                    " AND kind IN ('call','branch')", (f0, hi)):
                pages |= fn_acc.get(callee, {}).get("pages", set())
        return pages, f0

    page_rows = []
    declared_by_page = {d.page: d for d in declared}
    for page in sorted(set(page_acc) | set(declared_by_page)):
        pg = page_acc.get(page)
        block, bev = domains.block_of_page(page)
        status, ref = domains.model_of_page(page)
        if pg is None:  # declared (table-indirect) page without a constant-visible site
            page_rows.append((page, domains.domain_of_page(page), block, ",".join(bev), status, ref,
                              0, 0, 0, 0, 0, 0, 0, "table-indirect"))
            continue
        page_rows.append((page, domains.domain_of_page(page), block, ",".join(bev), status, ref,
                          len(pg["regs"]), pg["sites"], pg["r"], pg["w"], pg["rmw"], len(pg["fns"]),
                          poll_by_page.get(page, 0), ",".join(sorted(pg["origins"]))))
    reg_rows = [(a, domains.page_of(a), domains.domain_of_page(domains.page_of(a)), r["r"], r["w"], r["rmw"],
                 len(r["fns"]), int(a in poll_addrs), ",".join(str(w) for w in sorted(r["widths"])),
                 ",".join(sorted(r["origins"])), ",".join(_hx(v) for v in sorted(r["values"])[:16]))
                for a, r in sorted(reg_acc.items())]
    fn_rows = []
    for va, fa in sorted(fn_acc.items()):
        rec = fn_by_va.get(va, {})
        fn_rows.append((va, rec.get("mode", "?"), rec.get("n", 0), _majority(sorted(fa["pages"])),
                        ",".join(_hx(p) for p in sorted(fa["pages"])), fa["r"], fa["w"], fa["rmw"],
                        poll_by_fn.get(va, 0)))
    extent_rows = [(f["va"], f["mode"], f["n"], f["ins"][0] if f["ins"] else None,
                    f["ins"][-1] if f["ins"] else None) for f in funcs]

    intid_rows = []
    for sl in scan.read_intno_table(data):
        name = _cstring(data, sl.name_ptr).decode("ascii", "replace")
        kw, dom = "", None
        for pat, d in _INTID_RULES:
            m = pat.search(name)
            if m:
                kw, dom = m.group(0).lower(), d
                break
        pages_, fva = footprint(sl.handler) if sl.handler else (set(), 0)
        if dom is None:
            dom = _majority(sorted(pages_)) if pages_ else domains.RESIDUE_DOMAIN
        intid_rows.append((sl.intid, sl.slot, sl.va, sl.handler, sl.mode, sl.name_ptr, kw, dom,
                           ",".join(_hx(p) for p in sorted(pages_)), fva, sl.word0,
                           ",".join(_hx(x) for x in sl.flags)))
    task_rows = []
    for t in scan.read_task_table(data):
        pages_, _ = footprint(t.entry)
        task_rows.append((t.task_id, t.rec, t.entry, t.mode, t.prio, t.stack_size, t.stack_addr,
                          _majority(sorted(pages_)) if pages_ else domains.RESIDUE_DOMAIN,
                          ",".join(_hx(p) for p in sorted(pages_)), ",".join(_hx(w) for w in t.words)))
    if calls_conn is not None:
        calls_conn.close()

    # ---- cross-check of the function list against the strmap taken from the same program
    xcheck = {}
    if strmap_path and strmap_path.exists():
        sc = sqlite3.connect(f"file:{strmap_path}?mode=ro", uri=True)
        try:
            smeta = dict(sc.execute("SELECT key, value FROM meta").fetchall())
            sm = {r[0] & 0xFFFFFFFF for r in sc.execute("SELECT start FROM functions")}
        finally:
            sc.close()
        ours = set(starts)
        xcheck = {"strmap_functions": len(sm), "export_functions": len(ours),
                  "only_in_export": len(ours - sm), "only_in_strmap": len(sm - ours),
                  "strmap_sha256": smeta.get("executable_sha256")}

    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = out_dir / DB_NAME
    tmp = db_path.with_name(DB_NAME + ".tmp")
    if tmp.exists():
        tmp.unlink()
    conn = sqlite3.connect(tmp)
    try:
        conn.executescript(SCHEMA_SQL)
        meta = [
            ("schema", "cpmap-v1"), ("image_sha256", sha), ("image_bytes", str(len(data))),
            ("image_base", _hx(scan.IMAGE_BASE)), ("functions_export_schema", header["schema"]),
            ("functions_export_sha256", _sha256_file(functions_path)),
            ("ghidra_program", json.dumps(header["ghidra"], sort_keys=True)),
            ("calls_sidecar_sha256", _sha256_file(calls_path) if calls_path and calls_path.exists() else "none"),
            ("windows", json.dumps([[w.name, _hx(w.start), _hx(w.end)] for w in domains.DEVICE_WINDOWS])),
            ("xcheck_strmap", json.dumps(xcheck, sort_keys=True)),
            ("sweep_stats", json.dumps(sweep_stats.__dict__, sort_keys=True)),
            ("table_indirect", json.dumps([{"id": e.id, "kind": e.kind, "status": e.status,
                                            "evidence": list(e.evidence), "rule": e.rule}
                                           for e in domains.TABLE_INDIRECT], sort_keys=True)),
        ]
        conn.executemany("INSERT INTO meta VALUES (?, ?)", meta)
        conn.executemany("INSERT INTO pages VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", page_rows)
        conn.executemany("INSERT INTO sites VALUES (?,?,?,?,?,?,?,?,?,?)", [
            (s.function_va, s.site_va, s.address, s.page, s.offset, s.kind, s.width, s.origin, s.value,
             int(s.conditional)) for s in sites])
        conn.executemany("INSERT INTO registers VALUES (?,?,?,?,?,?,?,?,?,?,?)", reg_rows)
        conn.executemany("INSERT INTO functions VALUES (?,?,?,?,?,?,?,?,?)", fn_rows)
        conn.executemany("INSERT INTO function_extents VALUES (?,?,?,?,?)", extent_rows)
        conn.executemany("INSERT INTO polls VALUES (?,?,?,?,?)", [
            (p.function_va, p.site_va, p.address, p.branch_va, p.test) for p in res.polls])
        conn.executemany("INSERT INTO lead_bases VALUES (?,?,?,?,?)", [
            (f, s, a, domains.page_of(a), o) for f, s, a, o in res.bases])
        conn.executemany("INSERT INTO intids VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", intid_rows)
        conn.executemany("INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?)", task_rows)
        conn.executemany("INSERT INTO contracts VALUES (?,?,?)", domains.CONTRACTS)
        conn.executemany("INSERT INTO sweep_functions VALUES (?,?,?,?,?,?,?,?)", [
            (f["va"], f["mode"], f["n"], f["confidence"], f["entry"], ",".join(f["flags"]),
             int(f["incoming"]), int(f["epilogue_match"])) for f in synth])
        conn.executemany("INSERT INTO audit_functions VALUES (?,?,?,?,?,?,?,?)", [
            (f["va"], f["mode"], f["n"], f["confidence"], f["entry"], ",".join(f["flags"]),
             int(f["incoming"]), int(f["epilogue_match"])) for f in audit_funcs])
        conn.executemany("INSERT INTO declared_pages VALUES (?,?,?,?)", [
            (d.page, ",".join(d.entries), ",".join(d.statuses), ",".join(d.evidence)) for d in declared])
        conn.commit()
    finally:
        conn.close()
    os.replace(tmp, db_path)

    shards.atomic_write(out_dir / "access-sites.jsonl", "".join(
        json.dumps({"address": _hx(s.address), "kind": s.kind, "width": s.width, "origin": s.origin,
                    "value": _hx(s.value) if s.value is not None else None, "conditional": s.conditional,
                    "function": _hx(s.function_va), "site": _hx(s.site_va)}, sort_keys=True) + "\n"
        for s in sorted(sites, key=lambda x: (x.address, x.site_va, x.kind))))
    st = res.stats
    by_domain_pages = Counter(r[1] for r in page_rows)
    by_domain_sites: Counter = Counter()
    by_domain_fns: Counter = Counter(r[3] for r in fn_rows)
    for s in sites:
        by_domain_sites[domains.domain_of_page(s.page)] += 1
    report = {
        "image_sha256": sha, "image_bytes": len(data),
        "sweep": {**sweep_stats.__dict__, "functions": len(synth),
                  "by_confidence": dict(sorted(Counter(f["confidence"] for f in synth).items())),
                  "by_entry": dict(sorted(Counter(f["entry"] for f in synth).items())),
                  "sites": sum(1 for s in sites if s.source == "sweep"),
                  "accessor_functions": sum(1 for r in fn_rows if r[0] in {f["va"] for f in synth})},
        "declared_pages": len(declared),
        "declared_pages_without_site": sum(1 for d in declared if d.page not in page_acc),
        "sites_by_source": dict(sorted(Counter(s.source for s in sites).items())),
        "functions": st.functions, "functions_arm": st.functions_arm, "functions_thumb": st.functions_thumb,
        "functions_ambiguous_skipped": st.functions_ambiguous_skipped, "functions_empty": st.functions_empty,
        "instructions": st.instructions, "decode_fallbacks": st.decode_fallbacks, "undecodable": st.undecodable,
        "sites": len(sites), "sites_by_kind": dict(sorted(Counter(s.kind for s in sites).items())),
        "sites_by_origin": dict(sorted(Counter(s.origin for s in sites).items())),
        "pages": len(page_rows), "registers": len(reg_rows), "accessor_functions": len(fn_rows),
        "polls": len(res.polls), "lead_bases": len(res.bases),
        "intids": len(intid_rows), "tasks": len(task_rows),
        "pages_by_domain": dict(sorted(by_domain_pages.items())),
        "sites_by_domain": dict(sorted(by_domain_sites.items())),
        "functions_by_domain": dict(sorted(by_domain_fns.items())),
        "model_status_pages": dict(sorted(Counter(r[4] for r in page_rows).items())),
        "xcheck_strmap": xcheck,
    }
    shards.atomic_write(out_dir / "cpmap_index_report.json", json.dumps(report, indent=2, sort_keys=True) + "\n")
    return db_path


# --------------------------------------------------------------------------- legacy comparison


def compare_legacy(db_path: Path, legacy_dir: Path, image_path: Path | None = None) -> dict:
    """Compare the tool output with the superseded Haiku M1-M7 page leads (E9510).

    ``strong`` legacy pages are those whose constant is built by a movw/movt pair and that the
    verifier did not fail. Nothing from the legacy shards is promoted by this comparison. With the
    image (default ``artifacts/a6700-boot/cp-fw/cpapp-b.bin``) every strong page that is still missing
    gets a reason: where its legacy sites lie (Ghidra function, sweep function, data region, gap code
    that the sweep did not accept, with the rejection reason).
    """
    try:
        from tools.research import cpmap_sweep as sweep_mod
    except ImportError:  # pragma: no cover
        import cpmap_sweep as sweep_mod  # type: ignore
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    new_pages = {r[0]: r for r in conn.execute("SELECT page, domain, sites FROM pages")}
    new_sites = {(r[0], r[1]) for r in conn.execute("SELECT function_va, site_va FROM sites")}
    new_polls = {(r[0], r[1]) for r in conn.execute("SELECT function_va, site_va FROM polls")}
    try:
        sweep_fn = {r[0] for r in conn.execute("SELECT va FROM sweep_functions")}
        declared_pages = {r[0] for r in conn.execute("SELECT page FROM declared_pages")}
    except sqlite3.OperationalError:
        sweep_fn, declared_pages = set(), set()
    site_fns: dict[int, set[int]] = {}
    for fn_va, page in conn.execute("SELECT function_va, page FROM sites"):
        site_fns.setdefault(page, set()).add(fn_va)
    lead_pages = {r[0] for r in conn.execute("SELECT DISTINCT page FROM lead_bases")}
    sweep_ranges = [(r[0], r[1]) for r in conn.execute(
        "SELECT e.first, e.last FROM function_extents e JOIN sweep_functions s ON s.va = e.va"
        " WHERE e.first IS NOT NULL")] if sweep_fn else []
    conn.close()
    listed: set[int] = set()
    fpath = db_path.parent / ghidra.FILENAME
    ghidra_funcs: list[dict] = []
    if fpath.exists():
        ghidra_funcs = ghidra.load(fpath)[1]
        for rec in ghidra_funcs:
            listed.update(rec["ins"])
    legacy_pages: dict[int, dict] = {}
    legacy_polls = []
    for name in ("M1", "M2", "M3", "M4", "M5", "M6", "M7"):
        p = legacy_dir / f"{name}.json"
        if not p.exists():
            continue
        d = json.loads(p.read_text(encoding="utf-8"))
        for pg in d["pages"]:
            legacy_pages[int(pg["page"], 16)] = pg
        for pg in d["pages"]:
            for pl in pg.get("poll_loops", []):
                legacy_polls.append(pl)
        for pl in d.get("poll_loops", []):
            legacy_polls.append(pl)
    strong = {a: p for a, p in legacy_pages.items()
              if p.get("support") == "movw-movt" and p.get("verify") != "FAIL"}
    failed = {a for a, p in legacy_pages.items() if p.get("verify") == "FAIL"}
    in_new = {a for a in legacy_pages if a in new_pages}
    seen_poll = 0
    for pl in legacy_polls:
        try:
            key = (int(str(pl["fn"]), 16), int(str(pl["site"]), 16))
        except (KeyError, ValueError):
            continue
        if key in new_polls or key in new_sites:
            seen_poll += 1
    sites_total = sites_listed = 0
    strong_orphan_pages = []
    for a, pg in strong.items():
        site_list = [int(str(ac["site"]), 16) for f in pg.get("functions", []) for ac in f.get("acc", []) if "site" in ac]
        sites_total += len(site_list)
        n_listed = sum(1 for x in site_list if x in listed)
        sites_listed += n_listed
        if site_list and n_listed == 0 and a not in new_pages:
            strong_orphan_pages.append(hex(a))

    def found_by(a: int) -> str:
        fns = site_fns.get(a, set())
        if any(f not in sweep_fn for f in fns):
            return "ghidra"
        if fns:
            return "sweep"
        return "table-indirect" if a in declared_pages else "none"

    found = {hex(a): found_by(a) for a in sorted(strong) if a in new_pages}
    detail: dict[str, dict] = {}
    image_path = image_path or Path("artifacts/a6700-boot/cp-fw/cpapp-b.bin")
    missing = sorted(a for a in strong if a not in new_pages)
    if missing and image_path.exists() and ghidra_funcs:
        data = image_path.read_bytes()
        scan.check_identity(data)
        base = scan.IMAGE_BASE
        ext = sweep_mod.extent_mask(ghidra_funcs, len(data), base, data)
        dmask = sweep_mod.data_mask(data, base)

        def in_sweep(site: int) -> bool:
            return any(lo <= site <= hi for lo, hi in sweep_ranges)

        for a in missing:
            cats: Counter = Counter()
            for f in strong[a].get("functions", []):
                fva = int(str(f["fn"]), 16)
                mode = f.get("mode", "thumb")
                for ac in f.get("acc", []):
                    if "site" not in ac:
                        continue
                    site = int(str(ac["site"]), 16)
                    off = site - base
                    if not (0 <= off < len(data)):
                        cats["outside-image"] += 1
                    elif ext[off]:
                        cats["site-in-ghidra-function"] += 1
                    elif in_sweep(site):
                        cats["site-in-sweep-function"] += 1
                    elif dmask[off]:
                        cats["site-in-data-region"] += 1
                    else:
                        cats["gap-code:" + sweep_mod.diagnose(data, base, ext, dmask, fva, mode)] += 1
            if cats.get("site-in-ghidra-function") or cats.get("site-in-sweep-function"):
                why = ("computed-base: the base register is not constant-visible (argument or object field)"
                       + ("; the page is a lead base passed to a callee" if a in lead_pages else ""))
            elif cats and all(k in ("site-in-data-region", "outside-image") for k in cats):
                why = "data-not-code: every legacy site lies in a data region or outside the image"
            else:
                why = "gap-code-not-accepted: " + ", ".join(sorted(k for k in cats if k.startswith("gap-code")))
            detail[hex(a)] = {"reason": why, "legacy_sites": dict(sorted(cats.items()))}
    return {
        "legacy_strong_sites": sites_total,
        "legacy_strong_sites_in_ghidra_instruction_lists": sites_listed,
        "strong_pages_missing_whose_every_legacy_site_is_outside_ghidra_functions": len(strong_orphan_pages),
        "legacy_confirmed_pages": len(legacy_pages),
        "legacy_strong_pages": len(strong),
        "strong_in_new_output": sorted(hex(a) for a in strong if a in new_pages),
        "strong_found_by": found,
        "strong_found_by_counts": dict(sorted(Counter(found.values()).items())),
        "strong_recall": f"{len(found)}/{len(strong)}",
        "strong_missing_from_new_output": sorted(hex(a) for a in strong if a not in new_pages),
        "strong_missing_detail": detail,
        "legacy_failed_pages": len(failed),
        "legacy_failed_pages_in_new_output": sorted(hex(a) for a in failed if a in new_pages),
        "legacy_pages_in_new_output": len(in_new),
        "new_pages": len(new_pages),
        "new_pages_not_in_legacy_confirmed": len([a for a in new_pages if a not in legacy_pages]),
        "legacy_poll_loops": len(legacy_polls),
        "legacy_poll_loops_matching_a_new_site_or_poll": seen_poll,
        "new_poll_candidates": len(new_polls),
    }


# --------------------------------------------------------------------------- slice


def slice_items(map_dir: Path, domain: str | None, states: set[str], metric: str | None,
                limit: int, offset: int = 0) -> list[dict]:
    allshards = shards.load_all(map_dir)
    out = []
    for did, s in allshards.items():
        if domain and did != domain:
            continue
        for m, f, k in shards.METRIC_FIELDS:
            if metric and m != metric:
                continue
            for it in s.get(f, []):
                if it["state"] in states:
                    out.append({"metric": m, "domain": did, "key": str(it[k]), "state": it["state"],
                                "verifier": it.get("verifier", "unverified"), "data": {
                                    kk: vv for kk, vv in it.items()
                                    if kk not in shards.CARRY_FIELDS and kk not in (k,)}})

    def weight(e: dict) -> tuple:
        d = e["data"]
        return (-(d.get("sites") or d.get("reads", 0) + d.get("writes", 0) if isinstance(d.get("reads", 0), int) else 0),
                shards.METRICS.index(e["metric"]), e["key"])

    out.sort(key=weight)
    return out[offset:offset + limit]


# --------------------------------------------------------------------------- cli


def apply_declared(db: Path, declared: Path, out: Path) -> dict:
    """Copy ``db`` to ``out`` and add the registers/functions of a declared-items file (items that code read by
    workers proves but the literal census misses). Rows get zero access counts and origin ``declared``."""
    import shutil
    doc = json.loads(declared.read_text(encoding="utf-8"))
    shutil.copyfile(db, out)
    conn = sqlite3.connect(out)
    added = {"registers": 0, "functions": 0}
    try:
        for it in doc.get("registers", []):
            addr = int(it["key"], 16)
            row = conn.execute("SELECT domain FROM pages WHERE page=?", (addr & ~0xFFF,)).fetchone()
            if row is None:
                raise IndexError_(f"declared register {it['key']} is on no census page")
            if conn.execute("SELECT 1 FROM registers WHERE address=?", (addr,)).fetchone():
                continue
            conn.execute("INSERT INTO registers VALUES (?,?,?,0,0,0,0,0,'','declared','')", (addr, addr & ~0xFFF, row[0]))
            added["registers"] += 1
        for it in doc.get("functions", []):
            va = int(it["key"], 16)
            if conn.execute("SELECT 1 FROM functions WHERE va=?", (va,)).fetchone():
                continue
            conn.execute("INSERT INTO functions VALUES (?,?,0,?,'',0,0,0,0)", (va, it.get("mode", "thumb"), it["domain"]))
            added["functions"] += 1
        conn.commit()
    finally:
        conn.close()
    return added


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build, slice and merge the CP static census map.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("image")
    b.add_argument("--functions", help="cpmap_ghidra export (default: <out>/ghidra_functions.jsonl)")
    b.add_argument("--out", required=True, help="artifact directory (git-ignored)")
    b.add_argument("--map-out", default="docs/a6700-cp/cp-map", help="tracked shard directory")
    b.add_argument("--calls", default=str(DEFAULT_CALLS), help="a6700_calls side-car (optional)")
    b.add_argument("--strmap", default=str(DEFAULT_STRMAP), help="strmap for the function-list cross-check (optional)")
    b.add_argument("--legacy-dir", help="legacy E9510 shards for seeding (default: <map-out>/shards/legacy)")
    b.add_argument("--allow-drop", action="store_true")
    b.add_argument("--audit-functions", help="functions of the recall audit (cpmap_audit functions)")
    b.add_argument("--audit-round", type=int, help="label items new to the shards as source=audit of this round")
    b.add_argument("--index-only", action="store_true", help="build the database and ledger, do not touch the shards")
    b.add_argument("--shards-from", help="build the shards from this existing database instead of building one")
    b.add_argument("--no-cache", action="store_true",
                   help="ignore the scan/sweep result cache in artifacts/cache/cpmap (always recompute)")
    b.add_argument("--workers", type=int, help="scan worker processes (default: CPU count; 1 = single process)")
    dc = sub.add_parser("declare")
    dc.add_argument("--db", default="artifacts/analysis/cpmap/cpmap.sqlite")
    dc.add_argument("--declared", default="docs/a6700-cp/cp-map/declared-items.json")
    dc.add_argument("--out", default="artifacts/analysis/cpmap/cpmap-declared.sqlite")
    lc = sub.add_parser("compare-legacy")
    lc.add_argument("--db", default="artifacts/analysis/cpmap/cpmap.sqlite")
    lc.add_argument("--legacy-dir", default="docs/a6700-cp/cp-map/shards/legacy")
    lc.add_argument("--image", default="artifacts/a6700-boot/cp-fw/cpapp-b.bin")
    lc.add_argument("--out")
    s = sub.add_parser("slice")
    s.add_argument("--map-dir", default="docs/a6700-cp/cp-map")
    s.add_argument("--domain")
    s.add_argument("--metric", choices=shards.METRICS)
    s.add_argument("--state", default="UNMAPPED,LOCATED")
    s.add_argument("--limit", type=int, default=40)
    s.add_argument("--offset", type=int, default=0)
    pr = sub.add_parser("promote")
    pr.add_argument("key")
    pr.add_argument("--map-dir", default="docs/a6700-cp/cp-map")
    pr.add_argument("--metric", required=True, choices=shards.METRICS)
    pr.add_argument("--state", required=True, choices=shards.STATES)
    pr.add_argument("--evidence", default="")
    pr.add_argument("--note")
    pr.add_argument("--reason")
    pr.add_argument("--model-contract")
    pr.add_argument("--allow-demote", action="store_true")
    mg = sub.add_parser("merge")
    mg.add_argument("worker")
    mg.add_argument("--map-dir", default="docs/a6700-cp/cp-map")
    mg.add_argument("--verifier", action="store_true", help="the file carries verifier marks, not research")
    mg.add_argument("--allow-demote", action="store_true")
    mg.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "build":
        if args.no_cache:
            os.environ["CPMAP_NO_CACHE"] = "1"
        if args.workers:
            os.environ["CPMAP_WORKERS"] = str(args.workers)
        out = Path(args.out)
        map_out = Path(args.map_out)
        fpath = Path(args.functions) if args.functions else out / ghidra.FILENAME
        legacy = Path(args.legacy_dir) if args.legacy_dir else map_out / "shards" / "legacy"
        if args.shards_from:
            db = Path(args.shards_from)
        else:
            db = build_index(Path(args.image), fpath, out, Path(args.calls) if args.calls else None,
                             Path(args.strmap) if args.strmap else None,
                             Path(args.audit_functions) if args.audit_functions else None)
            if args.index_only:
                print(f"cpmap index built (shards untouched): {db}")
                return 0
        counts = shards.build_shards(db, map_out, legacy, allow_drop=args.allow_drop, audit_round=args.audit_round)
        summary = dashboard.write(map_out)
        print(f"cpmap index built: {counts}, overall maturity {summary['overall_pct']:.2f} %")
        return 0
    if args.cmd == "declare":
        print(json.dumps(apply_declared(Path(args.db), Path(args.declared), Path(args.out))))
        return 0
    if args.cmd == "compare-legacy":
        r = compare_legacy(Path(args.db), Path(args.legacy_dir), Path(args.image))
        text = json.dumps(r, indent=1, sort_keys=True) + "\n"
        if args.out:
            shards.atomic_write(Path(args.out), text)
        print(text, end="")
        return 0
    if args.cmd == "slice":
        items = slice_items(Path(args.map_dir), args.domain, set(args.state.split(",")), args.metric,
                            args.limit, args.offset)
        print(json.dumps({"domain": args.domain, "metric": args.metric, "states": args.state,
                          "count": len(items), "items": items}, indent=1, sort_keys=True))
        return 0
    if args.cmd == "promote":
        update = {"metric": args.metric, "key": args.key, "state": args.state,
                  "evidence": [e for e in args.evidence.split(",") if e]}
        for k, v in (("note", args.note), ("reason", args.reason), ("model_contract", args.model_contract)):
            if v:
                update[k] = v
        try:
            r = shards.apply_updates(Path(args.map_dir), [update], allow_demote=args.allow_demote)
        except shards.ShardError as e:
            print(e, file=sys.stderr)
            return 2
        dashboard.write(Path(args.map_dir))
        print(json.dumps(r))
        return 0
    if args.cmd == "merge":
        doc = json.loads(Path(args.worker).read_text(encoding="utf-8"))
        if doc.get("schema") != shards.WORKER_SCHEMA or not isinstance(doc.get("updates"), list):
            print(f"worker file must be schema {shards.WORKER_SCHEMA!r} with an updates list", file=sys.stderr)
            return 2
        try:
            r = shards.apply_updates(Path(args.map_dir), doc["updates"], verifier=args.verifier,
                                     allow_demote=args.allow_demote, dry_run=args.dry_run)
        except shards.ShardError as e:
            print(e, file=sys.stderr)
            return 2
        if not args.dry_run:
            dashboard.write(Path(args.map_dir))
        print(json.dumps(r))
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
