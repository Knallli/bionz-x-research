#!/usr/bin/env python3
"""Read-only query of the CP static census (tracked shards + generated SQLite database).

    python -m tools.research.cpmap_query 0xF42A0038        # register / page / function by address
    python -m tools.research.cpmap_query page:0xF42A0000
    python -m tools.research.cpmap_query intid:0xA0       # INTID (hex or decimal)
    python -m tools.research.cpmap_query task:0xE5        # RTOS task id
    python -m tools.research.cpmap_query fn:0x00BC72AA    # function (also FUN_00bc72aa)
    python -m tools.research.cpmap_query dom-vph          # contract id, or a domain id (VPH)

Every answer prints the item's state label (UNMAPPED/LOCATED/DECODED/CONTRACT/RESIDUE,
with ``needs-runtime`` where set) and the verifier mark (PASS/FAIL/unverified). The map is
static: ``LOCATED`` is a tool-found lead, never a runtime observation. The command writes
nothing. Without ``artifacts/analysis/cpmap/cpmap.sqlite`` only the shard fields are shown.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys

try:
    from tools.research import cpmap_domains as domains
    from tools.research import cpmap_shards as shards
except ImportError:  # pragma: no cover
    import cpmap_domains as domains  # type: ignore
    import cpmap_shards as shards  # type: ignore

DEFAULT_MAP = Path("docs/a6700-cp/cp-map")
DEFAULT_DB = Path("artifacts/analysis/cpmap/cpmap.sqlite")
LIST_LIMIT = 12


def label(item: dict | None) -> str:
    """State label with sub-state, e.g. ``CONTRACT (needs-runtime)``."""
    if item is None:
        return "not in the map"
    s = item["state"]
    if item.get("runtime"):
        s += f" ({item['runtime']})"
    if s == "RESIDUE":
        s += f" ({item.get('reason', '?')})"
    return s


def _hx(v: int) -> str:
    return f"0x{v:08x}"


class Index:
    def __init__(self, map_dir: Path, db_path: Path):
        self.items: dict[str, dict[str, tuple[str, dict]]] = {m: {} for m in shards.METRICS}
        for did, s in shards.load_all(map_dir).items():
            for m, f, k in shards.METRIC_FIELDS:
                for it in s.get(f, []):
                    self.items[m][str(it[k])] = (did, it)
        self.reach: dict = {}
        rp = map_dir / "reach-summary.json"
        if rp.exists():
            self.reach = json.loads(rp.read_text(encoding="utf-8")).get("pages", {})
        self.reach_db = None
        rdb = db_path.parent / "reach.sqlite"
        if rdb.exists():
            self.reach_db = sqlite3.connect(f"file:{rdb}?mode=ro", uri=True)
        self.db = None
        if db_path.exists():
            self.db = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            self.db.row_factory = sqlite3.Row

    def get(self, metric: str, key: str) -> tuple[str | None, dict | None]:
        v = self.items[metric].get(key)
        return (v[0], v[1]) if v else (None, None)

    def q(self, sql: str, args: tuple = ()) -> list[sqlite3.Row]:
        return self.db.execute(sql, args).fetchall() if self.db else []


def reach_page_line(ix: Index, page: int) -> list[str]:
    """[I] static call-graph reachability of a page (``cpmap_reach``); empty when not built."""
    r = ix.reach.get(_hx(page))
    if r is None:
        return []
    roots = ", ".join(r["roots"][:6]) + (f" (+{len(r['roots']) - 6})" if len(r["roots"]) > 6 else "")
    return [f"  reach [I static]: {r['reach']}; roots {roots or '-'}; min depth {r['min_depth']}; early boot "
            f"{r['early_boot']}; unresolved indirect in the root closure {r['unresolved_indirect']}"
            + ("" if r["reach"] == "reached" else " -> not reached statically (never 'unreachable')")]


def reach_fn_line(ix: Index, va: int) -> list[str]:
    if ix.reach_db is None:
        return []
    rows = ix.reach_db.execute("SELECT root, depth FROM fn_reach WHERE fn=? ORDER BY depth, root LIMIT 8", (va,)).fetchall()
    n = ix.reach_db.execute("SELECT unresolved, unknown_target FROM nodes WHERE va=?", (va,)).fetchone()
    own = f"; own unresolved indirect {n[0]}, unknown-target calls {n[1]}" if n else ""
    if not rows:
        return [f"  reach [I static]: not reached statically from any root{own}"]
    return ["  reach [I static]: " + ", ".join(f"{r[0]}@{r[1]}" for r in rows) + own]


def _head(kind: str, key: str, domain: str | None, item: dict | None) -> list[str]:
    ver = (item or {}).get("verifier", "unverified") if item else "unverified"
    lines = [f"[{kind} {key}] domain {domain or '-'}  state {label(item)}  verifier {ver}"]
    if item:
        if item.get("evidence"):
            lines.append(f"  evidence: {', '.join(item['evidence'])}")
        for k in ("note", "verifier_note", "model_contract"):
            if item.get(k):
                lines.append(f"  {k}: {item[k]}")
        if item.get("probe"):
            lines.append(f"  probe: {json.dumps(item['probe'], sort_keys=True)}")
    return lines


def _state_of(ix: Index, metric: str, key: str) -> str:
    _, it = ix.get(metric, key)
    return label(it) if it else "not in the map"


def describe_register(ix: Index, addr: int) -> list[str] | None:
    key = _hx(addr)
    did, it = ix.get("registers", key)
    rows = ix.q("SELECT * FROM registers WHERE address=?", (addr,))
    if it is None and not rows:
        return None
    out = _head("REGISTER", key, did, it)
    page = domains.page_of(addr)
    status, ref = domains.model_of_page(page)
    out.append(f"  page {_hx(page)} offset +0x{addr & 0xFFF:03x}; page state {_state_of(ix, 'pages', _hx(page))}; "
               f"model {status} ({ref})")
    if rows:
        r = rows[0]
        out.append(f"  sites: {r['reads']} read, {r['writes']} write, {r['rmw']} RMW; {r['functions']} accessor function(s); "
                   f"widths {r['widths']}; base origins {r['origins']}; polled {'yes' if r['polled'] else 'no'}")
        if r["constant_values"]:
            out.append(f"  stored constants: {r['constant_values']}")
        fns = ix.q("SELECT DISTINCT function_va FROM sites WHERE address=? ORDER BY function_va LIMIT ?",
                   (addr, LIST_LIMIT))
        for f in fns:
            ks = ix.q("SELECT site_va, kind, width, origin, value FROM sites WHERE address=? AND function_va=? "
                      "ORDER BY site_va LIMIT 4", (addr, f[0]))
            fm = ix.q("SELECT mode FROM function_extents WHERE va=?", (f[0],))
            mode = fm[0][0] if fm else "?"
            sites = ", ".join(f"{_hx(k['site_va'])} {k['kind']}{k['width']}"
                              + (f"={_hx(k['value'])}" if k["value"] is not None else "") for k in ks)
            out.append(f"  accessor {_hx(f[0])} ({mode}; fn state {_state_of(ix, 'functions', _hx(f[0]))}): {sites}")
        for p in ix.q("SELECT * FROM polls WHERE address=? ORDER BY function_va, site_va LIMIT ?", (addr, LIST_LIMIT)):
            out.append(f"  poll/wait candidate: fn {_hx(p['function_va'])} load {_hx(p['site_va'])} "
                       f"-> back-branch {_hx(p['branch_va'])} (test {p['test']})")
    return out


def describe_page(ix: Index, page: int) -> list[str] | None:
    key = _hx(page)
    did, it = ix.get("pages", key)
    rows = ix.q("SELECT * FROM pages WHERE page=?", (page,))
    block, bev = domains.block_of_page(page)
    status, ref = domains.model_of_page(page)
    if it is None and not rows:
        if domains.named_range_of(page) is None and not domains.in_device_window(page):
            return None
        out = [f"[PAGE {key}] domain {domains.domain_of_page(page)}  state not in the map  verifier unverified",
               f"  no static site reached this page; named range: {block}", f"  model {status} ({ref})"]
        return out
    out = _head("PAGE", key, did, it)
    out.append(f"  block: {block}  (range evidence: {', '.join(bev) or '-'})")
    out.append(f"  model: {status} ({ref})")
    if rows:
        r = rows[0]
        out.append(f"  {r['registers']} register(s), {r['sites']} site(s) ({r['reads']} read, {r['writes']} write, "
                   f"{r['rmw']} RMW) in {r['functions']} accessor function(s); {r['polls']} poll candidate(s); "
                   f"origins {r['origins']}")
        for g in ix.q("SELECT address, reads, writes, functions, polled FROM registers WHERE page=? "
                      "ORDER BY functions DESC, address LIMIT ?", (page, LIST_LIMIT)):
            out.append(f"  reg +0x{g['address'] & 0xFFF:03x} ({_state_of(ix, 'registers', _hx(g['address']))}): "
                       f"{g['reads']}R/{g['writes']}W in {g['functions']} fn{' [polled]' if g['polled'] else ''}")
        for f in ix.q("SELECT function_va, COUNT(*) n FROM sites WHERE page=? GROUP BY function_va "
                      "ORDER BY n DESC, function_va LIMIT ?", (page, LIST_LIMIT)):
            out.append(f"  accessor {_hx(f['function_va'])}: {f['n']} site(s)")
        for p in ix.q("SELECT * FROM polls WHERE address>=? AND address<? ORDER BY address, function_va LIMIT ?",
                      (page, page + 0x1000, LIST_LIMIT)):
            out.append(f"  poll/wait candidate: +0x{p['address'] & 0xFFF:03x} fn {_hx(p['function_va'])} "
                       f"load {_hx(p['site_va'])} (test {p['test']})")
        hp = f"%{_hx(page)}%"
        for i in ix.q("SELECT intid, handler, name_keyword FROM intids WHERE footprint_pages LIKE ? ORDER BY intid LIMIT ?",
                      (hp, LIST_LIMIT)):
            out.append(f"  touched by INTID 0x{i['intid']:03x} ({i['name_keyword'] or '-'}) handler {_hx(i['handler'])}")
        for t in ix.q("SELECT id, entry FROM tasks WHERE footprint_pages LIKE ? ORDER BY id LIMIT ?", (hp, LIST_LIMIT)):
            out.append(f"  touched by task 0x{t['id']:02x} entry {_hx(t['entry'])}")
        out += reach_page_line(ix, page)
    return out


def describe_function(ix: Index, va: int) -> list[str] | None:
    key = _hx(va)
    did, it = ix.get("functions", key)
    ext = ix.q("SELECT * FROM function_extents WHERE va=?", (va,))
    if it is None and not ext:
        return None
    out = _head("FUNCTION", key, did, it)
    if ext:
        e = ext[0]
        out.append(f"  Ghidra extent: mode {e['mode']}, {e['instructions']} instruction(s), "
                   f"{_hx(e['first']) if e['first'] is not None else '-'}..{_hx(e['last']) if e['last'] is not None else '-'}")
    if it:
        out.append(f"  {it['reads']} read / {it['writes']} write / {it['rmw']} RMW site(s); {it['polls']} poll candidate(s)")
        for p in it["pages"]:
            pg = int(p, 16)
            blk, _ = domains.block_of_page(pg)
            st, _ = domains.model_of_page(pg)
            out.append(f"  page {p} [{domains.domain_of_page(pg)}] {blk}; model {st}; page state "
                       f"{_state_of(ix, 'pages', p)}")
    for i in ix.q("SELECT intid FROM intids WHERE handler_function=? ORDER BY intid", (va,)):
        out.append(f"  is the handler function of INTID 0x{i['intid']:03x}")
    for t in ix.q("SELECT id FROM tasks WHERE entry=? ORDER BY id", (va,)):
        out.append(f"  is the entry of task 0x{t['id']:02x}")
    for p in ix.q("SELECT * FROM polls WHERE function_va=? ORDER BY site_va LIMIT ?", (va, LIST_LIMIT)):
        out.append(f"  poll/wait candidate: {_hx(p['address'])} load {_hx(p['site_va'])} -> branch {_hx(p['branch_va'])}")
    out += reach_fn_line(ix, va)
    return out


def describe_intid(ix: Index, n: int) -> list[str] | None:
    key = f"intid:0x{n:03x}"
    did, it = ix.get("intids", key)
    if it is None:
        return None
    out = _head("INTID", key, did, it)
    out.append(f"  slot {it['slot']} record {it['record']}; handler {it['handler']} ({it['mode']}); name pointer "
               f"{it['name_ptr']} (keyword '{it['name_keyword'] or '-'}'); model {it.get('model', 'unknown')}")
    out.append(f"  handler function {_hx(it['handler_function']) if it['handler_function'] else '-'} "
               f"(state {_state_of(ix, 'functions', _hx(it['handler_function']))})")
    for p in it["footprint_pages"]:
        pg = int(p, 16)
        st, _ = domains.model_of_page(pg)
        out.append(f"  footprint page {p} [{domains.domain_of_page(pg)}] model {st}; page state {_state_of(ix, 'pages', p)}")
    return out


def describe_task(ix: Index, n: int) -> list[str] | None:
    key = f"task:0x{n:02x}"
    did, it = ix.get("tasks", key)
    if it is None:
        return None
    out = _head("TASK", key, did, it)
    out.append(f"  record {it['record']}; entry {it['entry']} ({it['mode']}); priority {it['prio']}; "
               f"stack {it['stack_size']} @ {it['stack_addr']}")
    for p in it["footprint_pages"]:
        pg = int(p, 16)
        st, _ = domains.model_of_page(pg)
        out.append(f"  footprint page {p} [{domains.domain_of_page(pg)}] model {st}; page state {_state_of(ix, 'pages', p)}")
    return out


def describe_text(ix: Index, text: str) -> list[str] | None:
    if text in ix.items["contracts"]:
        did, it = ix.get("contracts", text)
        return _head("CONTRACT", text, did, it) + [f"  {it['description']}"]
    dom = text.upper()
    if dom in domains.DOMAIN_BY_ID:
        d = domains.DOMAIN_BY_ID[dom]
        out = [f"[DOMAIN {d.id}] {d.title}", f"  {d.description}"]
        for m in shards.METRICS:
            states: dict[str, int] = {}
            n = 0
            for did, it in ix.items[m].values():
                if did == d.id:
                    n += 1
                    states[label(it)] = states.get(label(it), 0) + 1
            out.append(f"  {m}: {n} " + ", ".join(f"{k} {v}" for k, v in sorted(states.items())))
        return out
    return None


def answer(ix: Index, arg: str) -> list[str]:
    a = arg.strip()
    out: list[str] = []
    m = re.fullmatch(r"(?i)(intid|int|irq):\s*(0x[0-9a-f]+|\d+)", a)
    if m:
        r = describe_intid(ix, int(m.group(2), 0))
        return r or [f"[INTID {a}] not in the INTNO table (194 INTIDs)"]
    m = re.fullmatch(r"(?i)task:\s*(0x[0-9a-f]+|\d+)", a)
    if m:
        r = describe_task(ix, int(m.group(1), 0))
        return r or [f"[TASK {a}] not a task id 1..280"]
    m = re.fullmatch(r"(?i)(page|pg):\s*(0x[0-9a-f]+)", a)
    if m:
        r = describe_page(ix, domains.page_of(int(m.group(2), 16)))
        return r or [f"[PAGE {a}] outside the declared device windows"]
    m = re.fullmatch(r"(?i)(fn|func|function|reg|register):\s*(0x[0-9a-f]+)", a) or \
        re.fullmatch(r"(?i)()fun_([0-9a-f]+)", a)
    if m:
        v = int(m.group(2), 16) if m.group(2).startswith("0x") else int(m.group(2), 16)
        kind = (m.group(1) or "fn").lower()
        r = describe_register(ix, v) if kind.startswith("reg") else describe_function(ix, v)
        return r or [f"[{kind.upper()} {a}] not in the map"]
    r = describe_text(ix, a)
    if r:
        return r
    if re.fullmatch(r"(?i)(0x)?[0-9a-f]+", a):
        v = int(a, 16)
        if v >= 0x1000:
            for fn in (describe_register, describe_function):
                r = fn(ix, v)
                if r:
                    out += r
            if v & 0xFFF == 0 or not out:
                r = describe_page(ix, domains.page_of(v))
                if r:
                    out += r
            return out or [f"[ADDRESS {a}] not in the map (no site, page or function)"]
        for fn in (describe_intid, describe_task):
            r = fn(ix, v)
            if r:
                out += r
        return out or [f"[{a}] not an INTID or task id"]
    return [f"cannot parse {a!r}: use an address, page:, intid:, task:, fn:, a contract id or a domain id"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Query the CP static census (read-only).")
    ap.add_argument("what", nargs="+", help="address | page:A | intid:N | task:N | fn:A | contract id | domain id")
    ap.add_argument("--map-dir", default=str(DEFAULT_MAP))
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--json", action="store_true", help="print the answer lines as a JSON list")
    args = ap.parse_args(argv)
    try:
        ix = Index(Path(args.map_dir), Path(args.db))
    except (shards.ShardError, OSError, json.JSONDecodeError) as e:
        print(f"cpmap_query: cannot read the map: {e}", file=sys.stderr)
        return 2
    lines: list[str] = []
    for w in args.what:
        lines += answer(ix, w)
    if ix.db is None:
        lines.append("note: artifacts/analysis/cpmap/cpmap.sqlite not found; only tracked shard fields are shown "
                     "(run cpmap_indexer build)")
    if args.json:
        print(json.dumps(lines, indent=1))
    else:
        print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
