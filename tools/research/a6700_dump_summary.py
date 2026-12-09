"""Self-describing summary of an a6700 owner state dump (F-018, F-019).

A state dump from ``a6700_jiritsu_dump --state`` (``artifacts/dumps/<name>/``: ``report.json``,
``info.txt``, ``state/*.txt``) does not say what kind of capture it is. This prints, as counts
and labels only (no raw file content):

* boot type: ``warm`` (dmesg has a WARMBOOT line), ``cold`` (the ring starts at 0 s with the
  kernel banner) or ``unknown`` (ring tail), plus UDIF resume and LIRO line counts;
* uptime window from the report (``uptime_start``/``uptime_end``);
* processes: user-space ones (non-empty cmdline) and kernel ones, threads per process;
* thread ticks per process: threads that ran (utime+stime > 0), total ticks, top threads;
* IRQ deltas between ``interrupts_1`` and ``interrupts_2`` with rates over the query gap;
* with a second dump: GPIO RDATA bit changes between the two (``udm_gpio``).

Usage, from the repository root:

    python -m tools.research.a6700_dump_summary artifacts/dumps/a6700-live-2026-12-06-state-3
    python -m tools.research.a6700_dump_summary DUMP_A DUMP_B [--top 8] [--json]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Sequence

_DMESG_TS = re.compile(r"^\[\s*(\d+\.\d+)\]\s?(.*)$")
_TASK = re.compile(r"^(\d+) \((.*)\) (.*)$")
_GPIO = re.compile(r"^(\d+)RDATA\s*:\s*(0x[0-9a-fA-F]+)")


class DumpError(ValueError):
    """A refused dump directory; the message says why."""


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None


def boot_type(dmesg: str | None) -> dict:
    if dmesg is None:
        return {"type": "unknown", "reason": "no dmesg.txt"}
    stamps = []
    warm = None
    cold = False
    udif = liro = 0
    for line in dmesg.splitlines():
        m = _DMESG_TS.match(line)
        if not m:
            continue
        ts, text = float(m.group(1)), m.group(2)
        stamps.append(ts)
        if text.strip() == "WARMBOOT" and warm is None:
            warm = ts
        if text.startswith("Booting Linux") and ts < 1.0:
            cold = True
        if "UDIF" in text and "resume" in text:
            udif += 1
        if "LIRO" in text:
            liro += 1
    out = {"first_ts": stamps[0] if stamps else None, "last_ts": stamps[-1] if stamps else None,
           "lines": len(stamps), "udif_resume_lines": udif, "liro_lines": liro}
    if warm is not None:
        out.update(type="warm", warmboot_ts=warm)
    elif cold:
        out.update(type="cold")
    else:
        out.update(type="unknown", reason="ring tail: no WARMBOOT line and no banner at 0 s")
    return out


def parse_tasks(text: str) -> list[dict]:
    """``/proc/<pid>/task/*/stat`` lines -> thread rows (comm, state, utime, stime)."""
    rows = []
    for line in text.splitlines():
        m = _TASK.match(line.strip())
        if not m:
            continue
        rest = m.group(3).split()
        try:
            rows.append({"tid": int(m.group(1)), "comm": m.group(2), "state": rest[0],
                         "utime": int(rest[11]), "stime": int(rest[12])})
        except (IndexError, ValueError):
            continue
    return rows


def parse_interrupts(text: str) -> dict[str, tuple[int, str]]:
    """``/proc/interrupts`` -> {irq: (count summed over CPUs, label)}."""
    out = {}
    for line in text.splitlines():
        m = re.match(r"^\s*(\S+):\s+(.*)$", line)
        if not m:
            continue
        toks = m.group(2).split()
        nums = []
        for t in toks:
            if not t.isdigit():
                break
            nums.append(int(t))
        if nums:
            out[m.group(1)] = (sum(nums), " ".join(toks[len(nums):]))
    return out


def irq_deltas(a: str, b: str, seconds: float | None) -> list[dict]:
    ia, ib = parse_interrupts(a), parse_interrupts(b)
    rows = []
    for k, (cnt, label) in ib.items():
        if k not in ia:
            continue
        d = cnt - ia[k][0]
        if d:
            rows.append({"irq": k, "delta": d, "label": label,
                         "rate": round(d / seconds, 1) if seconds else None})
    rows.sort(key=lambda r: -r["delta"])
    return rows


def parse_gpio(text: str) -> dict[int, int]:
    return {int(m.group(1)): int(m.group(2), 16)
            for m in (_GPIO.match(ln.strip()) for ln in text.splitlines()) if m}


def _query_times(report: dict) -> dict[str, datetime]:
    out = {}
    for q in (report.get("state") or {}).get("queries", []):
        try:
            out[q["name"]] = datetime.fromisoformat(q["t"])
        except (KeyError, ValueError, TypeError):
            continue
    return out


def summarize(dump: Path, top: int = 8) -> dict:
    state = dump / "state"
    if not state.is_dir():
        raise DumpError(f"{dump}: no state/ directory (not an a6700_jiritsu_dump --state dump)")
    try:
        report = json.loads((dump / "report.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        report = {}
    st = report.get("state") or {}
    res: dict = {"dump": dump.name, "boot": boot_type(_read(state / "dmesg.txt"))}
    up = st.get("uptime") or {}
    if not up:
        info = _read(dump / "info.txt")
        m = re.match(r"^(\d+\.\d+)", info or "")
        if m:
            up = {"uptime_start": float(m.group(1))}
    res["uptime"] = up
    procs = []
    for f in sorted(state.glob("pid_*.txt")):
        m = re.fullmatch(r"pid_(\d+)\.txt", f.name)
        if not m:
            continue
        pid = int(m.group(1))
        text = _read(f) or ""
        head = text.split("Name:", 1)[0].strip()
        name = re.search(r"Name:\s*(\S+)", text)
        tasks = parse_tasks(_read(state / f"pid_{pid}_tasks.txt") or "")
        ran = [t for t in tasks if t["utime"] + t["stime"] > 0]
        procs.append({"pid": pid, "name": name.group(1) if name else "?",
                      "user": bool(head), "threads": len(tasks), "ran": len(ran),
                      "ticks": sum(t["utime"] + t["stime"] for t in tasks),
                      "top": [{"comm": t["comm"], "ticks": t["utime"] + t["stime"],
                               "state": t["state"]}
                              for t in sorted(ran, key=lambda t: -(t["utime"] + t["stime"]))[:top]]})
    user = [p for p in procs if p["user"]]
    res["processes"] = {"files": len(procs), "user": len(user),
                        "kernel": len(procs) - len(user),
                        "user_threads": sum(p["threads"] for p in user)}
    res["user_processes"] = user
    times = _query_times(report)
    gap = None
    if "interrupts_1" in times and "interrupts_2" in times:
        gap = (times["interrupts_2"] - times["interrupts_1"]).total_seconds()
    i1, i2 = _read(state / "interrupts_1.txt"), _read(state / "interrupts_2.txt")
    res["irq_gap_s"] = gap
    res["irq_deltas"] = irq_deltas(i1, i2, gap) if i1 and i2 else None
    g = _read(state / "udm_gpio.txt")
    res["gpio_rdata"] = parse_gpio(g) if g else None
    return res


def gpio_changes(a: dict[int, int] | None, b: dict[int, int] | None) -> list[dict]:
    if not a or not b:
        return []
    out = []
    for port in sorted(set(a) & set(b)):
        x = a[port] ^ b[port]
        if x:
            bits = [i for i in range(32) if x >> i & 1]
            out.append({"port": port, "bits": bits,
                        "set": [i for i in bits if b[port] >> i & 1],
                        "cleared": [i for i in bits if not b[port] >> i & 1]})
    return out


def format_summary(s: dict, top: int) -> list[str]:
    b = s["boot"]
    lines = [f"== {s['dump']}"]
    bt = b["type"]
    extra = f" (WARMBOOT at {b['warmboot_ts']} s)" if bt == "warm" else \
        f" ({b.get('reason')})" if bt == "unknown" else ""
    lines.append(f"  boot: {bt}{extra}; dmesg {b.get('lines', 0)} lines "
                 f"(first {b.get('first_ts')} s, last {b.get('last_ts')} s), UDIF resume {b.get('udif_resume_lines', 0)}, "
                 f"LIRO {b.get('liro_lines', 0)}")
    up = s["uptime"]
    if up.get("uptime_end") is not None:
        lines.append(f"  uptime window: {up['uptime_start']} .. {up['uptime_end']} s "
                     f"({up['uptime_end'] - up['uptime_start']:.2f} s)")
    elif up.get("uptime_start") is not None:
        lines.append(f"  uptime at start: {up['uptime_start']} s")
    p = s["processes"]
    lines.append(f"  processes: {p['files']} pid files, {p['user']} user space "
                 f"({p['user_threads']} threads), {p['kernel']} kernel")
    if not p["user"]:
        lines.append("  NOTE: no user-space process: kernel-only capture")
    for u in sorted(s["user_processes"], key=lambda u: -u["ticks"]):
        lines.append(f"    pid {u['pid']:<5} {u['name']:<18} threads {u['threads']:<4} ran "
                     f"{u['ran']:<4} ticks {u['ticks']}")
        if u["threads"] > 1:
            for t in u["top"][:top]:
                lines.append(f"        {t['comm']:<18} {t['ticks']:>7} ticks [{t['state']}]")
    if s["irq_deltas"] is None:
        lines.append("  irq: no interrupts_1/_2 pair")
    else:
        gap = f"{s['irq_gap_s']:.2f} s" if s["irq_gap_s"] else "unknown gap"
        lines.append(f"  irq deltas over {gap}: {len(s['irq_deltas'])} lines changed")
        for r in s["irq_deltas"][:max(top, 12)]:
            rate = f"{r['rate']:>9}/s" if r["rate"] is not None else ""
            lines.append(f"    {r['irq']:>6} {r['delta']:>8} {rate}  {r['label'][:60]}")
    return lines


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="a6700_dump_summary", description=__doc__.split("\n\n")[0])
    ap.add_argument("dumps", nargs="+", type=Path, help="one or two dump directories")
    ap.add_argument("--top", type=int, default=8, help="threads listed per process")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if len(args.dumps) > 2:
        print("a6700_dump_summary: at most two dumps", file=sys.stderr)
        return 2
    try:
        sums = [summarize(d, args.top) for d in args.dumps]
    except DumpError as exc:
        print(f"a6700_dump_summary: {exc}", file=sys.stderr)
        return 2
    changes = gpio_changes(sums[0]["gpio_rdata"], sums[1]["gpio_rdata"]) if len(sums) == 2 else None
    if args.json:
        print(json.dumps({"dumps": sums, "gpio_rdata_changes": changes}, indent=1))
        return 0
    for s in sums:
        print("\n".join(format_summary(s, args.top)))
    if changes is not None:
        print(f"== GPIO RDATA changes {sums[0]['dump']} -> {sums[1]['dump']}: "
              f"{len(changes)} port(s)")
        for c in changes:
            print(f"  port {c['port']:02d}: bits {c['bits']} set {c['set']} cleared {c['cleared']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
