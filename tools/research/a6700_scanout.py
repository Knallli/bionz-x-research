"""Summarise the display-scanout tap output of one a6700 run (M0, E9392).

The machine property `display-scanout=on` (E9271, per-draw log E9392) writes, under
`scanout-dir`:

  * `draws.jsonl`: one line per accepted GPE draw (draw count, window SHA-256, `clear`,
    `changed`, `uniform`, `all_zero`, `nonzero_pixels`);
  * `surfN-cNNNN-drawNNNN-WxH-FMT.{raw,json}`: whole-window snapshots (at most
    `scanout-max-frames`).

This module only reads those files. It defines the M0 end condition:

  content draw [I]: a draw that is not a whole-window fill (`clear` false) and leaves a
  window that is not a uniform fill (`uniform` false, so at least two pixel values).

That is a measurement rule on guest DRAM bytes, not a compatibility claim; an all-zero or
uniform window is a fill or untouched DRAM (map H15).

Usage: python -m tools.research.a6700_scanout <scanout-dir> [--png]
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from tools.research.log_store import log_exists, read_log_text

LOG_NAME = "draws.jsonl"


def read_draws(scanout_dir: Path) -> list[dict]:
    path = Path(scanout_dir) / LOG_NAME
    if not log_exists(path):
        return []
    rows = []
    for line in read_log_text(path).splitlines():
        line = line.strip()
        if line:
            rows.append(json.loads(line))
    return rows


def is_content(row: dict) -> bool:
    return not row["clear"] and not row["uniform"]


def summarize(scanout_dir: Path) -> dict:
    """Counters and the first non-clear / first content draw of a run."""
    rows = read_draws(scanout_dir)
    first_non_clear = next((r for r in rows if not r["clear"]), None)
    first_content = next((r for r in rows if is_content(r)), None)
    last = rows[-1] if rows else None
    return {
        "draws_logged": len(rows),
        "clear_draws": sum(1 for r in rows if r["clear"]),
        "non_clear_draws": sum(1 for r in rows if not r["clear"]),
        "changed_draws": sum(1 for r in rows if r["changed"]),
        "distinct_window_hashes": len({r["sha256"] for r in rows}),
        "content_frame_reached": first_content is not None,
        "first_non_clear_draw": first_non_clear,
        "first_content_draw": first_content,
        "last_draw": last,
    }


def _snapshot_for(scanout_dir: Path, row: dict) -> tuple[Path, dict] | None:
    """The snapshot receipt written for this draw, if the frame limit allowed one."""
    for receipt in sorted(Path(scanout_dir).glob("surf*.json")):
        meta = json.loads(receipt.read_text())
        if (meta.get("draw_count") == row["draw_count"] and meta.get("gpe") == row["gpe"]
                and meta.get("raw_sha256") == row["sha256"]):
            return receipt.with_name(meta["raw_file"]), meta
    return None


def write_pngs(scanout_dir: Path, summary: dict) -> list[str]:
    """PNG for the first draw, the first content draw and the last draw that has a snapshot."""
    from tools.research import a6700_fbdump as fb

    out = []
    for key in ("first_non_clear_draw", "first_content_draw", "last_draw"):
        row = summary.get(key)
        found = _snapshot_for(scanout_dir, row) if row else None
        if not found:
            continue
        raw_path, meta = found
        png = raw_path.with_suffix(".png")
        if png.exists() or str(png) in out:
            continue
        fb.convert_raw(raw_path.read_bytes(), meta["format"], meta["width"], meta["height"],
                       meta["stride_px"], png)
        out.append(str(png))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scanout_dir")
    ap.add_argument("--png", action="store_true",
                    help="convert the first non-clear, first content and last snapshots to PNG")
    args = ap.parse_args(argv)
    summary = summarize(Path(args.scanout_dir))
    if args.png:
        summary["png"] = write_pngs(Path(args.scanout_dir), summary)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
