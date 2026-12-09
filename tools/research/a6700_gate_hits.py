"""Tabulate one gate label of a run's ``pc_gates.log`` (F-093, F-092).

Usage, from the repository root (WSL side for run directories):

    python -m tools.research.a6700_gate_hits RUN LABEL [--comp ap|cp] [--deref] [--group-by REG]
    python -m tools.research.a6700_gate_hits ~/a6700-runs/e9636-dp1 OSAL_SND_SYNC_6458 --group-by x30

RUN is a run directory (``<runs>/<prefix>-<name>``, with ``ap/`` and ``cp/``), a component
directory, or a ``pc_gates.log[.gz]`` file. Without ``--comp`` every component whose log has the
label is shown. Per label: hit count (the plugin's GATE line when present, else the HIT lines),
first/last icount and epoch (``a6700_gate_run.epoch_index``: plugin icount scaled onto the
timebase, approximate), an epoch histogram, and the distinct values of every REGS register.
``--deref`` adds the DEREF/DEREF2 data; ``--group-by REG`` prints the hit count per value of REG.

AP addresses (``pc``, ``x30``) are mapped to module + offset only through a module list: a
``maps`` file (``/proc/<pid>/maps`` format) passed with ``--maps`` or found as ``ap/maps.txt``.
The plugin logs only the base of the gate's own module (``base=``), so ``pc`` is always shown as
``base+offset``; ``x30`` without a module list is reported as ``unmapped`` (F-092).

The log is streamed once by the native tabulator ``tools/native/a6700-gatelog`` (Rust, std
only; ``.gz`` through ``gzip -dc``) when it is built, else by the equivalent pure-Python
``tabulate_lines`` (``--engine python`` forces it). Build once per host:

    cargo build --release --manifest-path tools/native/a6700-gatelog/Cargo.toml
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Iterable, Sequence

from tools.research import log_store
from project_paths import normalize_wsl_path

REPO_ROOT = Path(__file__).resolve().parents[2]
CRATE_DIR = REPO_ROOT / "tools" / "native" / "a6700-gatelog"
HIST_BINS = 64
TAGS = ("HIT", "REGS", "DEREF", "DEREF2", "GATE")
COMPONENTS = ("ap", "cp")
GATE_LOG = "pc_gates.log"
TOP = 12
_KEY = re.compile(r"^\w+$", re.ASCII)


class HitsError(ValueError):
    pass


def _kv(line: str) -> list[tuple[str, str]]:
    out = []
    for tok in line.split()[1:]:
        k, sep, v = tok.partition("=")
        if sep and k and _KEY.match(k):
            out.append((k, v))
    return out


def tabulate_lines(lines: Iterable[str], label: str) -> dict:
    """Pure-Python twin of the native tabulator; returns the same JSON object."""
    n = hit_lines = max_hits = 0
    icounts: list[int] = []
    values: dict[str, dict[str, int]] = {}
    gate = None
    exit_total = None

    def bump(k: str, v: str) -> None:
        d = values.setdefault(k, {})
        d[v] = d.get(v, 0) + 1

    for raw in lines:
        n += 1
        line = raw.rstrip("\r\n")
        tag = line.split(" ", 1)[0]
        if tag == "EXIT":
            for k, v in _kv(line):
                if k == "total_icount":
                    exit_total = int(v) if v.isdigit() else None
            continue
        if tag not in TAGS:
            continue
        pairs = _kv(line)
        if ("name", label) not in pairs:
            continue
        if tag == "HIT":
            hit_lines += 1
            for k, v in pairs:
                if k == "hits":
                    max_hits = max(max_hits, int(v) if v.isdigit() else 0)
                elif k == "icount" and v.isdigit():
                    icounts.append(int(v))
                elif k in ("pc", "base", "vcpu"):
                    bump(k, v)
        elif tag == "REGS":
            for k, v in pairs:
                if k not in ("name", "hit"):
                    bump(k, v)
        elif tag in ("DEREF", "DEREF2"):
            bump(tag.lower(), next((v for k, v in pairs if k == "data"), "-"))
        else:
            gate = dict(pairs)
    hist = None
    if icounts:
        lo, hi = min(icounts), max(icounts)
        bins = [0] * HIST_BINS
        for ic in icounts:
            bins[(ic - lo) * HIST_BINS // (hi - lo + 1)] += 1
        hist = {"lo": lo, "hi": hi, "bins": bins}
    return {"label": label, "lines": n, "hit_lines": hit_lines, "max_hits": max_hits,
            "first_icount": icounts[0] if icounts else None,
            "last_icount": icounts[-1] if icounts else None,
            "exit_total_icount": exit_total, "gate": gate, "hist": hist,
            "values": {k: dict(sorted(v.items())) for k, v in sorted(values.items())}}


def native_binary() -> Path | None:
    override = os.environ.get("A6700_GATELOG_BIN")
    if override:
        return Path(override) if Path(override).is_file() else None
    exe = "a6700-gatelog.exe" if os.name == "nt" else "a6700-gatelog"
    path = CRATE_DIR / "target" / "release" / exe
    return path if path.is_file() else None


def tabulate(log: Path, label: str, engine: str = "auto") -> tuple[dict, str]:
    binary = native_binary() if engine != "python" else None
    if engine == "native" and binary is None:
        raise HitsError("native tabulator not built: cargo build --release --manifest-path "
                        "tools/native/a6700-gatelog/Cargo.toml")
    if binary is not None and (log.suffix != ".gz" or shutil.which("gzip")):
        proc = subprocess.run([str(binary), label, str(log)], capture_output=True, text=True)
        if proc.returncode == 0:
            return json.loads(proc.stdout), "native"
        if engine == "native":
            raise HitsError(f"native tabulator failed: {proc.stderr.strip()}")
        print(f"a6700_gate_hits: native failed ({proc.stderr.strip()}), using Python",
              file=sys.stderr)
    return tabulate_lines(log_store.iter_log_lines(log), label), "python"


# ---- module maps (F-092) ---------------------------------------------------------------

def read_maps(path: Path) -> list[tuple[int, int, int, str]]:
    """(start, end, file offset, path) rows of a ``/proc/<pid>/maps`` text."""
    rows = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.split()
        if len(parts) < 6 or "-" not in parts[0]:
            continue
        a, b = parts[0].split("-")
        rows.append((int(a, 16), int(b, 16), int(parts[2], 16), parts[5]))
    return rows


def map_addr(maps: list, addr: int) -> str:
    for start, end, off, name in maps:
        if start <= addr < end:
            first = min(s for s, _e, _o, n in maps if n == name)
            return f"{Path(name).name}+0x{addr - first:X}"
    return "unmapped"


# ---- run layout -----------------------------------------------------------------------

def normalize_run_path(text: str, on_windows: bool | None = None) -> Path:
    """F-099: WSL UNC paths and Git Bash ``.../Git/home/...`` rewrites (shared helper in project_paths)."""
    return normalize_wsl_path(text, on_windows=on_windows)


def find_logs(run: Path, comp: str | None) -> list[tuple[str, Path]]:
    run = normalize_run_path(str(run))
    direct = log_store.resolve_log(run) if run.name.startswith(GATE_LOG) else None
    if direct is not None:
        return [(run.parent.name, direct)]
    if run.is_file():
        return [(run.parent.name, run)]
    out = []
    for c in ([comp] if comp else COMPONENTS):
        log = log_store.resolve_log(run / c / GATE_LOG)
        if log is not None:
            out.append((c, log))
    if not out:
        log = log_store.resolve_log(run / GATE_LOG)
        if log is not None:
            out.append((run.name, log))
    if not out:
        raise HitsError(f"{run}: no pc_gates.log[.gz] (looked in ap/, cp/ and the directory; resolved path "
                        f"{run.absolute()}; a /home/... path rewritten by Git Bash is mapped back to "
                        "//wsl.localhost/<distro>/...; set A6700_WSL_DISTRO if the distro is wrong)")
    return out


def epoch_hist(run_dir: Path, comp: str, res: dict) -> dict | None:
    """First/last epoch and (epoch_lo, epoch_hi, hits) rows from the icount histogram."""
    try:
        from tools.research.a6700_gate_run import epoch_index
    except Exception:                                     # noqa: BLE001  (optional context)
        return None
    at = epoch_index(run_dir, comp, res.get("exit_total_icount"))
    if at(res["first_icount"]) is None:
        return None
    h = res["hist"]
    rows: list[list[int]] = []
    span = h["hi"] - h["lo"] + 1
    for i, cnt in enumerate(h["bins"]):
        if not cnt:
            continue
        e0 = at(h["lo"] + span * i // HIST_BINS)
        e1 = at(h["lo"] + span * (i + 1) // HIST_BINS - 1)
        if rows and rows[-1][1] >= e0:
            rows[-1][1] = max(rows[-1][1], e1)
            rows[-1][2] += cnt
        else:
            rows.append([e0, e1, cnt])
    return {"first": at(res["first_icount"]), "last": at(res["last_icount"]), "rows": rows}


def run(run_path: Path, label: str, *, comp: str | None = None, engine: str = "auto",
        maps_path: Path | None = None, ledger_names: bool = True) -> list[dict]:
    out = []
    for c, log in find_logs(run_path, comp):
        t0 = time.perf_counter()
        res, used = tabulate(log, label, engine)
        res.update(component=c, log=str(log), engine=used,
                   seconds=round(time.perf_counter() - t0, 3))
        if not res["hit_lines"] and res["gate"] is None:
            out.append(res)
            continue
        run_dir = log.parent.parent
        if res["hist"]:
            res["epochs"] = epoch_hist(run_dir, c, res)
        mp = maps_path or next((p for p in (log.parent / "maps.txt",) if p.is_file()), None)
        maps = read_maps(mp) if mp else []
        res["maps"] = str(mp) if mp else None
        if c == "ap" or any(k.startswith("x") for k in res["values"]):
            mapped: dict = {}
            bases = list(res["values"].get("base", {}))
            for key in ("pc", "x30"):
                for v in res["values"].get(key, {}):
                    try:
                        a = int(v, 16)
                    except ValueError:
                        continue
                    if maps:
                        mapped[v] = map_addr(maps, a)
                    elif key == "pc" and len(bases) == 1 and bases[0].startswith("0x"):
                        mapped[v] = f"base+0x{a - int(bases[0], 16):X}"
                    else:
                        mapped[v] = "unmapped"
            res["mapped"] = mapped
        if ledger_names:
            res["names"] = name_values(res, c)
        out.append(res)
    return out


NAME_KEYS = ("pc", "lr", "r14", "x30")


def name_values(res: dict, comp: str) -> dict[str, str]:
    """{register value: ledger name} for the code-address registers (annotation ledger,
    ``annotations export``). CP values are Ghidra addresses of cpapp-b.bin; AP values are
    named through their ``<module>+0x<off>`` mapping."""
    from tools.research import annotations
    out: dict[str, str] = {}
    try:
        cp = annotations.name_lookup("cp")
        mod = annotations.module_name_lookup()
    except (OSError, ValueError) as exc:                  # a broken ledger never stops a tally
        print(f"a6700_gate_hits: ledger names off ({exc})", file=sys.stderr)
        return out
    mapped = res.get("mapped") or {}
    for key in NAME_KEYS:
        for v in res["values"].get(key, {}):
            name = None
            m = re.match(r"^(.+)\+0x([0-9A-Fa-f]+)$", mapped.get(v, ""))
            if m and not m.group(1).startswith("base"):
                name = mod(m.group(1), int(m.group(2), 16))
            elif comp == "cp":
                try:
                    name = cp(int(v, 16))
                except ValueError:
                    pass
            if name:
                out[v] = name
    return out


def format_result(results: list[dict], *, deref: bool, group_by: str | None,
                  top: int = TOP) -> str:
    lines = []
    if any(r["hit_lines"] or r["gate"] for r in results):
        results = [r for r in results if r["hit_lines"] or r["gate"]]
    for r in results:
        g = r["gate"]
        count = int(g["hits"]) if g and g.get("hits", "").isdigit() else r["hit_lines"]
        lines.append(f"{r['component']}: {r['label']}  hits {count}"
                     + (f" (GATE line; {r['hit_lines']} HIT lines printed)" if g else
                        " (HIT lines; no GATE line, lower bound)")
                     + f"  [{r['engine']}, {r['seconds']} s, {r['lines']} lines]")
        if not r["hit_lines"] and g is None:
            lines.append("  no lines for this label")
            continue
        ep = r.get("epochs")
        lines.append(f"  icount first {r['first_icount']} last {r['last_icount']}"
                     + (f"  ~epoch first {ep['first']} last {ep['last']}" if ep else
                        "  (no timebase: epochs unknown)"))
        if ep:
            lines.append("  ~epoch histogram: " + ", ".join(
                f"{a}{'' if a == b else '-' + str(b)}:{n}" for a, b, n in ep["rows"]))
        mapped = dict(r.get("mapped", {}))
        for v, name in r.get("names", {}).items():
            mapped[v] = f"{mapped[v]} <{name}>" if v in mapped else f"<{name}>"
        skip = {"deref", "deref2"} if not deref else set()
        for key, vals in r["values"].items():
            if key in skip:
                continue
            ranked = sorted(vals.items(), key=lambda kv: (-kv[1], kv[0]))
            more = f" (+{len(ranked) - top} more)" if len(ranked) > top else ""
            if group_by and key == group_by:
                lines.append(f"  group by {key}: {len(ranked)} distinct")
                for v, n in ranked:
                    lines.append(f"    {n:>8}  {v}" + (f"  {mapped[v]}" if v in mapped else ""))
                continue
            shown = ", ".join(f"{v}" + (f" [{mapped[v]}]" if v in mapped else "") + f" x{n}"
                              for v, n in ranked[:top])
            lines.append(f"  {key}: {len(ranked)} distinct: {shown}{more}")
        if group_by and group_by not in r["values"]:
            lines.append(f"  group by {group_by}: no such register in the REGS lines")
        if r.get("mapped") is not None and not r.get("maps"):
            lines.append("  module map: none in the run (pc shown as base+offset of the gate's "
                         "module; x30 unmapped, F-092)")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="a6700_gate_hits", description=__doc__.split("\n")[0])
    ap.add_argument("run", type=Path, help="run directory, component directory or log file")
    ap.add_argument("label")
    ap.add_argument("--comp", choices=COMPONENTS)
    ap.add_argument("--deref", action="store_true", help="show DEREF/DEREF2 data values")
    ap.add_argument("--group-by", metavar="REG", help="hit count per distinct value of REG")
    ap.add_argument("--maps", type=Path, help="/proc/<pid>/maps text for AP address mapping")
    ap.add_argument("--top", type=int, default=TOP)
    ap.add_argument("--engine", choices=("auto", "native", "python"), default="auto")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--no-ledger-names", action="store_true",
                    help="do not name pc/lr/x30 values from the annotation ledger")
    args = ap.parse_args(argv)
    try:
        res = run(args.run, args.label, comp=args.comp, engine=args.engine, maps_path=args.maps,
                  ledger_names=not args.no_ledger_names)
    except (HitsError, OSError) as exc:
        print(f"a6700_gate_hits: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(res, indent=1))
    else:
        print(format_result(res, deref=args.deref, group_by=args.group_by, top=args.top))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
