#!/usr/bin/env python3
"""Shard schema, atomic I/O, seeding and merge rules for the CP static census map.

Shards (``docs/a6700-cp/cp-map/shards/<DOMAIN>.json``) hold IDs, addresses, counts, matched
keywords, states and evidence only: no firmware bytes and no string text. Every writer in
this package writes a temporary file in the target directory and renames it
(``os.replace``), so a shard is never left half-written.

Item states (maturity weight in parentheses):

* ``UNMAPPED`` (0.00)  - no evidence;
* ``LOCATED``  (0.25)  - static lead found by the tool (evidence ``tool:cpmap_scan``);
* ``DECODED``  (0.60)  - semantics read from the code with cited evidence (an E-id or a
  ``disasm:``/``ghidra:`` address);
* ``CONTRACT`` (1.00)  - register-level behaviour written, with a model status
  (``modelled`` | ``opt-in`` | ``unmodelled-with-spec``). Sub-state ``needs-runtime``
  (``runtime``) requires a complete probe spec (page, register, expected behaviour, CP code
  address) and counts 0.80 until a probe decides it;
* ``RESIDUE``  (1.00)  - classified as not a research target (``not-device-access``,
  ``misdecode`` or ``dead-code``); counts as done only with ``reason`` and evidence.

A ``verifier`` mark (``PASS`` | ``FAIL`` | ``unverified``) is independent of the state and is
set only by a verifier run (``merge --verifier``), never by a worker.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sqlite3

try:
    from tools.research import cpmap_domains as domains
except ImportError:  # pragma: no cover
    import cpmap_domains as domains  # type: ignore

SCHEMA = "cpmap-shard-v1"
DENOM_SCHEMA = "cpmap-denominators-v1"
WORKER_SCHEMA = "cpmap-worker-v1"
TOOL_EVIDENCE = "tool:cpmap_scan"

# metric -> (shard list field, item key field)
METRIC_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("contracts", "contracts", "id"),
    ("pages", "pages", "page"),
    ("registers", "registers", "address"),
    ("functions", "functions", "va"),
    ("intids", "intids", "key"),
    ("tasks", "tasks", "key"),
)
METRICS = tuple(m for m, _, _ in METRIC_FIELDS)
FIELD_OF = {m: f for m, f, _ in METRIC_FIELDS}
KEY_OF = {m: k for m, _, k in METRIC_FIELDS}

# Weights of the overall maturity (sum 1.0). Registers are register addresses (one item per
# distinct 4-byte-aligned device address with a site) -- finer than pages, coarser than sites.
WEIGHTS: tuple[tuple[str, float], ...] = (
    ("contracts", 0.20), ("pages", 0.15), ("registers", 0.30),
    ("functions", 0.15), ("intids", 0.10), ("tasks", 0.10),
)
LABELS = {
    "contracts": "Research contracts",
    "pages": "Target device pages",
    "registers": "Register addresses",
    "functions": "Accessor functions",
    "intids": "INTIDs",
    "tasks": "RTOS tasks",
}
STATES = ("UNMAPPED", "LOCATED", "DECODED", "CONTRACT", "RESIDUE")
MATURITY = {"UNMAPPED": 0.0, "LOCATED": 0.25, "DECODED": 0.6, "CONTRACT": 1.0, "RESIDUE": 1.0}
NEEDS_RUNTIME = "needs-runtime"
NEEDS_RUNTIME_MATURITY = 0.8
RESIDUE_REASONS = ("not-device-access", "misdecode", "dead-code")
VERIFIER_MARKS = ("PASS", "FAIL", "unverified")
CONTRACT_MODELS = ("modelled", "opt-in", "unmodelled-with-spec")
PROBE_FIELDS = ("page", "register", "expected", "cp_code")
# Fields a researcher/worker may change; everything else is tool data refreshed on rebuild.
CARRY_FIELDS = ("state", "evidence", "verifier", "verifier_note", "note", "reason", "runtime",
                "probe", "model_contract")
# Origin of an item's extent/lead: ``ghidra`` (a site in a Ghidra function), ``sweep`` (only sites in
# synthetic functions of the off-function prologue sweep), ``table-indirect`` (a declared page with no
# constant-visible site), ``table`` (INTNO/task table records and the curated contracts).
# ``audit``: the item was first added by a recall audit round (``audit_round``); ``audit_via`` says how the
# extent tools see it (``ghidra`` | ``sweep`` | ``audit`` | ``table-indirect``). It counts once, like every item.
SOURCES = ("ghidra", "sweep", "table-indirect", "table", "audit")
AUDIT_METRICS = ("pages", "registers", "functions")
AUDIT_FIELDS = ("audit_via", "audit_round")
CONFIDENCE = ("low", "medium", "high")

_EVIDENCE_RE = re.compile(r"^(E\d{3,5}(:[A-Za-z0-9_.-]+)?|doc:\S+|disasm:0x[0-9A-Fa-f]+|ghidra:0x[0-9A-Fa-f]+|tool:[a-z_]+)$")


class ShardError(RuntimeError):
    """A shard or update violates the schema."""


def maturity_of(item: dict) -> float:
    if item.get("state") == "CONTRACT" and item.get("runtime") == NEEDS_RUNTIME:
        return NEEDS_RUNTIME_MATURITY
    return MATURITY[item["state"]]


def item_errors(metric: str, item: dict) -> list[str]:
    """Return every schema violation of one item (empty = valid)."""
    key = item.get(KEY_OF[metric])
    errs: list[str] = []
    where = f"{metric} {key!r}"
    st = item.get("state")
    if key is None:
        return [f"{metric}: item without key"]
    if st not in STATES:
        return [f"{where}: invalid state {st!r}"]
    ev = item.get("evidence") or []
    if not isinstance(ev, list) or any(not isinstance(e, str) or not _EVIDENCE_RE.match(e) for e in ev):
        errs.append(f"{where}: malformed evidence {ev!r}")
    if st != "UNMAPPED" and not ev:
        errs.append(f"{where}: {st} without evidence")
    if st in ("DECODED", "CONTRACT") and ev and all(e.startswith("tool:") for e in ev):
        errs.append(f"{where}: {st} needs evidence beyond the scan tool")
    if st == "RESIDUE":
        if item.get("reason") not in RESIDUE_REASONS:
            errs.append(f"{where}: RESIDUE without a valid reason")
        if not ev:
            errs.append(f"{where}: RESIDUE without evidence")
    elif item.get("reason"):
        errs.append(f"{where}: reason on a non-RESIDUE item")
    if st == "CONTRACT" and item.get("model_contract") not in CONTRACT_MODELS:
        errs.append(f"{where}: CONTRACT without model status {CONTRACT_MODELS}")
    rt = item.get("runtime")
    if rt:
        if st != "CONTRACT" or rt != NEEDS_RUNTIME:
            errs.append(f"{where}: runtime {rt!r} only valid on a CONTRACT as {NEEDS_RUNTIME!r}")
        probe = item.get("probe")
        if not isinstance(probe, dict) or any(not probe.get(f) for f in PROBE_FIELDS):
            errs.append(f"{where}: needs-runtime without a complete probe spec {PROBE_FIELDS}")
    elif item.get("probe"):
        errs.append(f"{where}: probe on an item that is not needs-runtime")
    if item.get("source", "ghidra") not in SOURCES:
        errs.append(f"{where}: invalid source {item.get('source')!r}")
    if item.get("source") == "sweep" and item.get("confidence") not in CONFIDENCE:
        errs.append(f"{where}: sweep item without a confidence flag {CONFIDENCE}")
    if item.get("verifier", "unverified") not in VERIFIER_MARKS:
        errs.append(f"{where}: invalid verifier mark {item.get('verifier')!r}")
    return errs


# --------------------------------------------------------------------------- I/O


def dump_shard(d: dict) -> str:
    """Stable JSON text: header keys one per line, list items one per line."""
    lines = ["{"]
    keys = list(d)
    for n, k in enumerate(keys):
        v = d[k]
        comma = "," if n + 1 < len(keys) else ""
        if isinstance(v, list):
            lines.append(f"{json.dumps(k)}: [")
            for i, it in enumerate(v):
                lines.append(json.dumps(it, sort_keys=True, separators=(", ", ": ")) + ("," if i + 1 < len(v) else ""))
            lines.append(f"]{comma}")
        else:
            lines.append(f"{json.dumps(k)}: {json.dumps(v, sort_keys=True)}{comma}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def atomic_write(path: Path, text: str) -> None:
    """Write ``text`` to ``path`` through a temp file in the same directory and ``os.replace``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp{os.getpid()}")
    try:
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


def write_shard(path: Path, d: dict) -> None:
    atomic_write(path, dump_shard(d))


def load_shard(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _hx(v: int) -> str:
    return f"0x{v:08x}"


def _split(text: str) -> list[str]:
    return [t for t in text.split(",") if t] if text else []


# --------------------------------------------------------------------------- build


def _legacy_intid_seeds(legacy_dir: Path | None) -> dict[int, dict]:
    p = legacy_dir / "B.json" if legacy_dir else None
    if not p or not p.exists():
        return {}
    return {i["intid"]: i for i in json.loads(p.read_text(encoding="utf-8")).get("intids", [])}


def _legacy_task_seeds(legacy_dir: Path | None) -> dict[int, dict]:
    p = legacy_dir / "C.json" if legacy_dir else None
    if not p or not p.exists():
        return {}
    return {t["id"]: t for t in json.loads(p.read_text(encoding="utf-8")).get("tasks", [])}


def _initial(metric: str, item: dict, seed: dict | None) -> dict:
    """Apply the seeded state to a new item; the tool-found default is LOCATED."""
    state, evidence = "LOCATED", [TOOL_EVIDENCE]
    extra: dict = {}
    if seed:
        state = seed["state"]
        evidence = [TOOL_EVIDENCE] + [e for e in seed.get("evidence", []) if e != TOOL_EVIDENCE]
        for k in ("verifier", "verifier_note", "note", "model_contract"):
            if seed.get(k):
                extra[k] = seed[k]
    item["state"] = state
    item["evidence"] = evidence
    item.update(extra)
    return item


def _sweep_maps(conn: sqlite3.Connection) -> tuple[dict[int, str], dict[int, tuple[int, str]],
                                                   dict[int, tuple[int, str]], dict[int, dict]]:
    """Sweep functions and, per page and per register, the number of sweep sites and best confidence.

    Functions of the recall audit (table ``audit_functions``, ``source = audit`` sites) are counted with the
    synthetic functions: an item whose only sites lie in them reports ``sweep`` here and is labelled ``audit``
    by the build when it is new (see :func:`build_shards`)."""
    try:
        sweep_fn = {r[0]: r[1] for r in conn.execute("SELECT va, confidence FROM sweep_functions")}
        try:
            sweep_fn.update({r[0]: r[1] for r in conn.execute("SELECT va, confidence FROM audit_functions")})
        except sqlite3.OperationalError:
            pass
        declared = {r[0]: {"entries": _split(r[1]), "statuses": _split(r[2]), "evidence": _split(r[3])}
                    for r in conn.execute("SELECT page, entries, statuses, evidence FROM declared_pages")}
    except sqlite3.OperationalError:  # database from before the sweep tables
        return {}, {}, {}, {}
    best_rank = {c: i for i, c in enumerate(CONFIDENCE)}
    page_sw: dict[int, tuple[int, str]] = {}
    reg_sw: dict[int, tuple[int, str]] = {}
    for fva, page, addr in conn.execute("SELECT function_va, page, address FROM sites"):
        conf = sweep_fn.get(fva)
        if conf is None:
            continue
        for d, key in ((page_sw, page), (reg_sw, addr)):
            n, c = d.get(key, (0, "low"))
            d[key] = (n + 1, conf if best_rank[conf] > best_rank[c] else c)
    return sweep_fn, page_sw, reg_sw, declared


def _origin_fields(source_sites: tuple[int, str] | None, total_sites: int, declared: dict | None) -> dict:
    """``source``/``sweep_sites``/``confidence``/``declared_by`` of a page or register item."""
    out: dict = {}
    sw_n, conf = source_sites if source_sites else (0, "")
    if total_sites - sw_n > 0:
        out["source"] = "ghidra"
    elif sw_n > 0:
        out["source"] = "sweep"
    else:
        out["source"] = "table-indirect"
    if sw_n:
        out["sweep_sites"] = sw_n
        out["confidence"] = conf
    if declared:
        out["declared_by"] = declared["entries"]
        out["declared_status"] = declared["statuses"]
        out["declared_evidence"] = declared["evidence"]
    return out


SOURCES_RULE = ("Every item counts once in its metric denominator and in the overall percentage, whatever its source; "
                "the per-source counts below split the same totals (ghidra + sweep + table-indirect + table = denominator).")


def source_counts(shard_by_domain: dict[str, dict]) -> dict:
    """Per metric (and per domain) count of items by source; items without ``source`` are ``ghidra``."""
    total = {m: {} for m in METRICS}
    per_dom = {}
    for did, sh in shard_by_domain.items():
        per_dom[did] = {m: {} for m in METRICS}
        for m, f, _k in METRIC_FIELDS:
            for it in sh.get(f, []):
                src = it.get("source", "ghidra")
                total[m][src] = total[m].get(src, 0) + 1
                per_dom[did][m][src] = per_dom[did][m].get(src, 0) + 1
    return {"total": {m: dict(sorted(v.items())) for m, v in total.items()},
            "by_domain": {d: {m: dict(sorted(v.items())) for m, v in mm.items()} for d, mm in per_dom.items()}}


def build_shards(db: Path, out_dir: Path, legacy_dir: Path | None = None,
                 allow_drop: bool = False, audit_round: int | None = None) -> dict[str, int]:
    """Emit shards and ``denominators.json`` from the index database, merging by key.

    ``audit_round`` (a recall-audit round number) labels every page, register and function whose key is not in
    the existing shards with ``source = audit``, ``audit_via`` (the source the extent tools report) and
    ``audit_round``; the label is carried by later builds. Existing items keep their state, evidence, verifier
    mark and note exactly (merge by key), and the denominators file gets a ``version`` bump with an ``audit``
    record (counts before and after)."""
    conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        meta = dict(conn.execute("SELECT key, value FROM meta").fetchall())
        pages = conn.execute("SELECT * FROM pages ORDER BY page").fetchall()
        regs = conn.execute("SELECT * FROM registers ORDER BY address").fetchall()
        funcs = conn.execute("SELECT * FROM functions ORDER BY va").fetchall()
        intids = conn.execute("SELECT * FROM intids ORDER BY intid").fetchall()
        tasks = conn.execute("SELECT * FROM tasks ORDER BY id").fetchall()
        located_domains = {r[0] for r in conn.execute("SELECT DISTINCT domain FROM pages")}
        n_polls = conn.execute("SELECT COUNT(*) FROM polls").fetchone()[0]
        n_bases_table = conn.execute("SELECT COUNT(*) FROM sites WHERE origin='via-pointer-table'").fetchone()[0]
        sweep_fn, page_sw, reg_sw, declared = _sweep_maps(conn)
        try:
            audit_fn = {r[0] for r in conn.execute("SELECT va FROM audit_functions")}
        except sqlite3.OperationalError:
            audit_fn = set()
    finally:
        conn.close()
    sha = meta["image_sha256"]

    shard_dir = out_dir / "shards"
    shard_dir.mkdir(parents=True, exist_ok=True)
    existing: dict[str, dict[str, dict[str, dict]]] = {}
    old_denominators: dict = {}
    try:
        old_denominators = json.loads((out_dir / "denominators.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    for d in domains.DOMAINS:
        p = shard_dir / d.filename
        prev = load_shard(p) if p.exists() else None
        if prev and prev.get("image_sha256") != sha:
            prev = None
        existing[d.id] = {m: {str(it[k]): it for it in (prev or {}).get(f, []) if k in it}
                          for m, f, k in METRIC_FIELDS}

    by_domain: dict[str, dict] = {
        d.id: {"schema": SCHEMA, "domain": d.id, "phase": d.phase, "milestone": d.milestone,
               "title": d.title, "description": d.description, "image_sha256": sha,
               **{f: [] for _, f, _ in METRIC_FIELDS}}
        for d in domains.DOMAINS
    }
    seen_keys: dict[str, set[str]] = {m: set() for m in METRICS}
    had_existing = any(per[m] for per in existing.values() for m in METRICS)
    before_counts = {m: sum(len(per[m]) for per in existing.values()) for m in METRICS}

    def add(dom: str, metric: str, item: dict, seed: dict | None = None, unmapped: bool = False) -> None:
        key = str(item[KEY_OF[metric]])
        # A key may move between domains when the classification changes: look it up everywhere.
        prev = None
        for did in existing:
            prev = existing[did][metric].get(key)
            if prev:
                break
        if prev:
            item["state"] = prev.get("state", "UNMAPPED")
            item["evidence"] = list(prev.get("evidence", []))
            for k in CARRY_FIELDS:
                if k not in ("state", "evidence") and k in prev:
                    item[k] = prev[k]
            if prev.get("source") == "audit" and metric in AUDIT_METRICS:
                item["source"] = "audit"
                for k in AUDIT_FIELDS:
                    if k in prev:
                        item[k] = prev[k]
        elif unmapped:
            item["state"], item["evidence"] = "UNMAPPED", []
        else:
            _initial(metric, item, seed)
            if audit_round and had_existing and metric in AUDIT_METRICS:
                item["audit_via"] = ("audit" if metric == "functions" and int(key, 16) in audit_fn
                                     else item.get("source", "ghidra"))
                item["source"] = "audit"
                item["audit_round"] = audit_round
        seen_keys[metric].add(key)
        by_domain[dom][FIELD_OF[metric]].append(item)

    # contracts: UNMAPPED unless the tool output already answers part of the question
    tool_answered = {"x-intno-sources", "x-task-wake-graph", "x-isr-footprints", "x-model-gaps"}
    if n_polls:
        tool_answered.add("x-poll-loops")
    if n_bases_table:
        tool_answered.add("x-pointer-table-bases")
    for cid, dom, desc in domains.CONTRACTS:
        item = {"id": cid, "description": desc, "source": "table"}
        seed = domains.SEED_CONTRACTS.get(cid)
        if seed:
            sd = {"state": seed[0], "evidence": list(seed[1]), "note": seed[2]}
            if seed[0] == "CONTRACT":
                sd["model_contract"] = "opt-in"
            add(dom, "contracts", item, sd)
        elif cid in tool_answered or (cid.startswith("dom-") and dom in located_domains):
            add(dom, "contracts", item, None)
        else:
            add(dom, "contracts", item, None, unmapped=True)

    for r in pages:
        seed = None
        s = domains.seed_page_state(r["page"])
        if s:
            seed = {"state": s[0], "evidence": list(s[1])}
            if s[0] == "CONTRACT":
                seed["model_contract"] = "opt-in"
        add(r["domain"], "pages", {
            "page": _hx(r["page"]), "block": r["block"], "model": r["model_status"],
            "model_ref": r["model_ref"], "registers": r["registers"], "sites": r["sites"],
            "reads": r["reads"], "writes": r["writes"], "rmw": r["rmw"], "functions": r["functions"],
            "polls": r["polls"], "origins": _split(r["origins"]), "block_evidence": _split(r["block_evidence"]),
            **_origin_fields(page_sw.get(r["page"]), r["sites"], declared.get(r["page"])),
        }, None if (r["sites"] == 0) else seed)
    for r in regs:
        add(r["domain"], "registers", {
            "address": _hx(r["address"]), "page": _hx(r["page"]), "offset": f"0x{r['address'] & 0xFFF:03x}",
            "reads": r["reads"], "writes": r["writes"], "rmw": r["rmw"], "functions": r["functions"],
            "polled": bool(r["polled"]), "widths": _split(r["widths"]), "origins": _split(r["origins"]),
            "constant_values": _split(r["constant_values"]),
            **_origin_fields(reg_sw.get(r["address"]), r["reads"] + r["writes"] - r["rmw"], None),
        })
    for r in funcs:
        add(r["domain"], "functions", {
            "va": _hx(r["va"]), "mode": r["mode"], "instructions": r["instructions"],
            "pages": _split(r["pages"]), "reads": r["reads"], "writes": r["writes"], "rmw": r["rmw"],
            "polls": r["polls"],
            **({"source": "sweep", "confidence": sweep_fn[r["va"]]} if r["va"] in sweep_fn else {"source": "ghidra"}),
        })
    leg_i = _legacy_intid_seeds(legacy_dir)
    for r in intids:
        old = leg_i.get(r["intid"])
        seed = None
        verifier = None
        if old is not None:
            old_handler = int(old["handler"], 16) if old.get("handler") else 0
            match = old_handler == r["handler"] and (old["mode"] == r["mode"] or not old_handler)
            verifier = ("PASS", "table fields (handler, mode) recomputed from the image equal the legacy E9510 shard") if match \
                else ("FAIL", "handler/mode differ from the legacy E9510 shard")
            ev = [e for e in old.get("evidence", []) if re.match(r"^E\d{3,5}$", e)]
            seed = {"state": "DECODED" if ev else "LOCATED", "evidence": ev}
            seed["verifier"], seed["verifier_note"] = verifier
        add(r["domain"], "intids", {
            "key": f"intid:0x{r['intid']:03x}", "intid": r["intid"], "slot": r["slot"],
            "record": _hx(r["record"]), "handler": _hx(r["handler"]), "mode": r["mode"],
            "name_ptr": _hx(r["name_ptr"]), "name_keyword": r["name_keyword"],
            "footprint_pages": _split(r["footprint_pages"]), "handler_function": r["handler_function"],
            "model": (old or {}).get("model", "unknown"), "source": "table",
        }, seed)
    leg_t = _legacy_task_seeds(legacy_dir)
    for r in tasks:
        old = leg_t.get(r["id"])
        seed = None
        if old is not None:
            match = (int(old["entry"], 16) == r["entry"] and old["prio"] == r["prio"]
                     and int(old["stack_addr"], 16) == r["stack_addr"] and int(old["stack_size"], 16) == r["stack_size"])
            ev = [e for e in old.get("evidence", []) if re.match(r"^E\d{3,5}$", e)]
            seed = {"state": "DECODED" if ev else "LOCATED", "evidence": ev,
                    "verifier": "PASS" if match else "FAIL",
                    "verifier_note": ("record words recomputed from the image equal the legacy E9510 shard" if match
                                      else "record words differ from the legacy E9510 shard")}
        add(r["domain"], "tasks", {
            "key": f"task:0x{r['id']:02x}", "id": r["id"], "record": _hx(r["record"]), "entry": _hx(r["entry"]),
            "mode": r["mode"], "prio": r["prio"], "stack_size": f"0x{r['stack_size']:x}",
            "stack_addr": _hx(r["stack_addr"]), "footprint_pages": _split(r["footprint_pages"]),
            "source": "table",
        }, seed)

    # an old item that carries research and vanished must not be dropped silently
    lost = []
    for did, per in existing.items():
        for metric, items in per.items():
            for key, it in items.items():
                if key not in seen_keys[metric] and it.get("state") not in ("UNMAPPED", "LOCATED"):
                    lost.append(f"{metric} {key} ({it['state']})")
    if lost and not allow_drop:
        raise ShardError("rebuild would drop researched items (use --allow-drop): " + ", ".join(sorted(lost)[:20]))

    counts = {m: sum(len(by_domain[d.id][f]) for d in domains.DOMAINS) for m, f, _ in METRIC_FIELDS}
    denominators = {
        "schema": DENOM_SCHEMA, "image_sha256": sha, "image_bytes": int(meta["image_bytes"]),
        "image_base": meta.get("image_base"),
        "weights": {m: w for m, w in WEIGHTS},
        **{f"{m}_count": n for m, n in counts.items()},
        "domains": {d.id: {"filename": d.filename,
                           **{m: len(by_domain[d.id][f]) for m, f, _ in METRIC_FIELDS}}
                    for d in domains.DOMAINS},
        "sources": source_counts({d.id: by_domain[d.id] for d in domains.DOMAINS}),
        "sources_rule": SOURCES_RULE,
    }
    if old_denominators.get("version") is not None:
        denominators["version"] = old_denominators["version"]
    if old_denominators.get("audit") is not None:
        denominators["audit"] = old_denominators["audit"]
    if audit_round and had_existing:
        added = {m: counts[m] - before_counts[m] for m in METRICS}
        denominators["version"] = int(old_denominators.get("version", 1)) + 1
        rounds = list((old_denominators.get("audit") or {}).get("rounds", []))
        rounds = [r for r in rounds if r.get("round") != audit_round]
        rounds.append({"round": audit_round, "previous_counts": before_counts, "added": added,
                       "rule": "new pages, registers and functions carry source=audit (state LOCATED); existing items "
                               "keep state, evidence, verifier mark and note; contracts, INTIDs and tasks are unchanged"})
        denominators["audit"] = {"rounds": sorted(rounds, key=lambda r: r["round"])}
    for d in domains.DOMAINS:
        for m, f, k in METRIC_FIELDS:
            by_domain[d.id][f].sort(key=lambda it: str(it[k]))
        for m, f, _ in METRIC_FIELDS:
            for it in by_domain[d.id][f]:
                errs = item_errors(m, it)
                if errs:
                    raise ShardError("; ".join(errs))
    # write all temp files first via write_shard (each atomic); denominators last
    for d in domains.DOMAINS:
        write_shard(shard_dir / d.filename, by_domain[d.id])
    atomic_write(out_dir / "denominators.json", json.dumps(denominators, indent=2, sort_keys=True) + "\n")
    return counts


# --------------------------------------------------------------------------- merge


def load_all(map_dir: Path) -> dict[str, dict]:
    shard_dir = map_dir / "shards"
    out = {}
    for d in domains.DOMAINS:
        p = shard_dir / d.filename
        if not p.exists():
            raise ShardError(f"missing shard {p}")
        out[d.id] = load_shard(p)
    return out


def find_item(shards: dict[str, dict], metric: str, key: str) -> tuple[str, dict] | None:
    f, k = FIELD_OF[metric], KEY_OF[metric]
    for did, s in shards.items():
        for it in s.get(f, []):
            if str(it.get(k)) == key:
                return did, it
    return None


def normalize_key(metric: str, key: str) -> str:
    key = key.strip()
    if metric in ("pages", "registers", "functions"):
        return f"0x{int(key, 16) & 0xFFFFFFFF:08x}"
    if metric == "intids":
        v = key.split(":")[-1]
        return f"intid:0x{int(v, 0):03x}"
    if metric == "tasks":
        v = key.split(":")[-1]
        return f"task:0x{int(v, 0):02x}"
    return key


WORKER_FIELDS = ("metric", "key", "state", "evidence", "note", "reason", "runtime", "probe", "model_contract")
VERIFIER_FIELDS = ("metric", "key", "verifier", "verifier_note")


def apply_updates(map_dir: Path, updates: list[dict], *, verifier: bool = False,
                  allow_demote: bool = False, dry_run: bool = False) -> dict:
    """Validate and apply worker (or verifier) updates; refuse everything on any error.

    Worker updates may not set ``verifier``; verifier updates may set only the verifier
    mark and note. A promotion needs evidence (the item schema is re-validated), a demotion
    needs ``allow_demote``. Nothing is written when any update fails.
    """
    shards = load_all(map_dir)
    errors: list[str] = []
    touched: set[str] = set()
    applied = []
    allowed = VERIFIER_FIELDS if verifier else WORKER_FIELDS
    for n, u in enumerate(updates):
        tag = f"update[{n}]"
        extra = sorted(set(u) - set(allowed))
        if extra:
            errors.append(f"{tag}: field(s) not allowed here: {extra}")
            continue
        metric = u.get("metric")
        if metric not in METRICS:
            errors.append(f"{tag}: unknown metric {metric!r}")
            continue
        try:
            key = normalize_key(metric, str(u.get("key")))
        except (ValueError, TypeError):
            errors.append(f"{tag}: malformed key {u.get('key')!r}")
            continue
        hit = find_item(shards, metric, key)
        if hit is None:
            errors.append(f"{tag}: {metric} key {key} is not in the denominator")
            continue
        did, it = hit
        new = dict(it)
        if verifier:
            new["verifier"] = u.get("verifier")
            if u.get("verifier_note"):
                new["verifier_note"] = u["verifier_note"]
        else:
            if "state" in u:
                old_rank = STATES.index(it["state"])
                if STATES.index(u["state"]) < old_rank and not allow_demote and u["state"] != "UNMAPPED":
                    errors.append(f"{tag}: demotion {it['state']} -> {u['state']} needs --allow-demote")
                    continue
                new["state"] = u["state"]
            if "evidence" in u:
                merged = list(it.get("evidence", []))
                for e in u["evidence"]:
                    if e not in merged:
                        merged.append(e)
                new["evidence"] = merged
            for k in ("note", "reason", "runtime", "probe", "model_contract"):
                if k in u:
                    if u[k] in (None, "", {}):
                        new.pop(k, None)
                    else:
                        new[k] = u[k]
            if new.get("state") not in ("RESIDUE",):
                new.pop("reason", None) if "reason" not in u else None
            if new.get("state") != "CONTRACT":
                for k in ("runtime", "probe") :
                    if k not in u:
                        new.pop(k, None)
        errs = item_errors(metric, new)
        if errs:
            errors.extend(f"{tag}: {e}" for e in errs)
            continue
        it.clear()
        it.update(new)
        touched.add(did)
        applied.append({"metric": metric, "key": key, "domain": did, "state": new["state"],
                        "verifier": new.get("verifier", "unverified")})
    if errors:
        raise ShardError("merge refused, nothing written:\n  " + "\n  ".join(errors))
    if not dry_run:
        for did in sorted(touched):
            write_shard(map_dir / "shards" / domains.DOMAIN_BY_ID[did].filename, shards[did])
    return {"applied": applied, "shards_written": [] if dry_run else sorted(touched)}
