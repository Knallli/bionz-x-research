#!/usr/bin/env python3
"""Build the contributor-focused static GitHub Pages portal.

Reads live repository truth (``a6400_status_data.py``, ``knowledge_map``,
all five deep-analysis binary shard dashboards, ``src/a6400/targets``, and
``docs/site/contributor_tracks.json``) using only the Python standard library,
validates all referenced files fail-closed, and emits a deterministic static
bundle (``index.html``, ``styles.css``, ``app.js``, ``site-data.json``,
``.nojekyll``).

Usage::

    python -m tools.research.build_pages_site --out artifacts/pages-site
    python -m tools.research.build_pages_site --check
    python -m tools.research.build_pages_site --serve --port 8080
"""
from __future__ import annotations

import argparse
import functools
import html
import http.server
import json
import os
import shutil
import socketserver
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from project_paths import PROJECT_ROOT
from src.a6400.targets import CXD90014_REGISTRY, list_profiles
from tools.research import (
    a6400_status_data,
    avcam_dashboard,
    dfeout_dashboard,
    knowledge_map,
    libmpr_dashboard,
    libobj_dashboard,
    viewunified2_dashboard,
)

DEFAULT_OUT_DIR = PROJECT_ROOT / "artifacts" / "pages-site"
SITE_SOURCE_DIR = PROJECT_ROOT / "docs" / "site"
DEFAULT_BASE_URL = "https://ivica00.github.io/bionz-x-research/"
DEFAULT_REPO_URL = "https://github.com/ivica00/bionz-x-research"

SHARD_METRIC_LABELS: dict[str, dict[str, str]] = {
    "avcam": {
        "abi": "ORIL ABI & Boot",
        "commands": "av_command_table",
        "tags": "[TAG] Subsystems",
        "functions": "Candidate Functions",
        "mmio": "MMIO 4 KiB Pages",
    },
    "dfeout": {
        "contracts": "DFE Contracts",
        "pages": "MMIO 4 KiB Pages",
        "registers": "DFE Registers",
        "functions": "Pipeline Functions",
        "strings": "Debug Strings",
    },
    "elf": {
        "abi": "ELF ABI & Init",
        "exports": "Exported C++ API",
        "tags": "[TAG] Subsystems",
        "functions": ".ARM.exidx Functions",
        "imports": "External UND Imports",
    },
}


def _git_short_sha(root: Path) -> str:
    try:
        proc = subprocess.run(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "local"


def _normalize_avcam_shard(root: Path) -> dict[str, Any]:
    map_dir = root / "docs" / "avcam-map"
    base = avcam_dashboard.load_denominators(map_dir)
    shards = avcam_dashboard.load_shards(map_dir)
    avcam_dashboard.validate(shards, base)
    res = avcam_dashboard.compute(shards)

    metrics: list[dict[str, Any]] = []
    for key, m in res["metrics"].items():
        metrics.append(
            {
                "id": key,
                "label": SHARD_METRIC_LABELS["avcam"].get(key, key),
                "weight_pct": round(m["weight"] * 100),
                "denominator": m["total"],
                "maturity_pct": round(m["score"] * 100.0, 2),
                "states": m["states"],
            }
        )

    domains: list[dict[str, Any]] = []
    for d in res["domains"]:
        fn_states = d.get("functions", {})
        fn_total = sum(fn_states.values())
        domains.append(
            {
                "id": d["domain"],
                "title": d["title"],
                "phase": d["phase"],
                "milestone": d["milestone"],
                "status": d.get("status", ""),
                "maturity_pct": round(d["maturity"] * 100.0, 2),
                "functions_total": fn_total,
                "function_states": fn_states,
                "summary_counts": {
                    "functions": fn_total,
                    "tags": sum(d.get("items", {}).get("tags", {}).values()),
                    "mmio": sum(d.get("items", {}).get("mmio", {}).values()),
                    "commands": sum(d.get("items", {}).get("commands", {}).values()),
                },
                "shard_path": f"docs/avcam-map/shards/{d['domain']}.json",
            }
        )

    return {
        "id": "avcam",
        "name": "av-cam.bin (ORIL)",
        "subtitle": "Camera RTOS firmware core (58,144 functions, 1,220 MMIO pages, 285 commands)",
        "research_map_doc": "docs/AVCAM_RESEARCH_MAP.md",
        "map_dir": "docs/avcam-map",
        "image_sha256": str(base["meta"].get("image_sha256", "")),
        "image_bytes": int(base["meta"].get("image_bytes", 0)),
        "overall_pct": round(res["overall"] * 100.0, 2),
        "metrics": metrics,
        "domains": domains,
    }


def _normalize_elf_or_dfe_shard(
    target_id: str,
    name: str,
    subtitle: str,
    research_map_doc: str,
    map_dir_rel: str,
    mod: Any,
    label_group: str,
    root: Path,
) -> dict[str, Any]:
    map_dir = root / map_dir_rel
    summary = mod.compute_summary(map_dir)
    labels = SHARD_METRIC_LABELS[label_group]

    metrics: list[dict[str, Any]] = []
    for key, m in summary["metrics"].items():
        metrics.append(
            {
                "id": key,
                "label": labels.get(key, key),
                "weight_pct": round(m["weight"] * 100),
                "denominator": m["denominator"],
                "maturity_pct": round(m["maturity_pct"], 2),
                "states": m.get("states", {}),
            }
        )

    shard_files = {p.stem.split("-")[0].lower(): p.name for p in sorted((map_dir / "shards").glob("*.json"))}
    domains: list[dict[str, Any]] = []
    for d in summary["domains"]:
        did = d["id"]
        shard_name = shard_files.get(did.lower(), f"{did.lower()}.json")
        # Find exact shard file matching domain id prefix if needed
        for p in sorted((map_dir / "shards").glob("*.json")):
            if p.name.lower().startswith(did.lower()):
                shard_name = p.name
                break
        counts = {
            k: v
            for k, v in d.items()
            if k not in ("id", "phase", "milestone", "title", "maturity_pct") and isinstance(v, int)
        }
        domains.append(
            {
                "id": did,
                "title": d["title"],
                "phase": d["phase"],
                "milestone": d["milestone"],
                "status": "",
                "maturity_pct": round(d["maturity_pct"], 2),
                "functions_total": int(d.get("functions", 0)),
                "function_states": {},
                "summary_counts": counts,
                "shard_path": f"{map_dir_rel}/shards/{shard_name}",
            }
        )

    return {
        "id": target_id,
        "name": name,
        "subtitle": subtitle,
        "research_map_doc": research_map_doc,
        "map_dir": map_dir_rel,
        "image_sha256": str(summary.get("image_sha256", "")),
        "image_bytes": int(summary.get("image_bytes", 0)),
        "overall_pct": round(summary["overall_pct"], 2),
        "metrics": metrics,
        "domains": domains,
    }


def _collect_shard_targets(root: Path) -> list[dict[str, Any]]:
    # Ordered with greenfield / low-mapped opportunities first to guide contributors.
    return [
        _normalize_elf_or_dfe_shard(
            target_id="viewunified2",
            name="viewUnified2.so",
            subtitle="Unified view & OSD layer (ELF32 ARM — 0.00% greenfield RE opportunity)",
            research_map_doc="docs/VIEWUNIFIED2_RESEARCH_MAP.md",
            map_dir_rel="docs/viewunified2-map",
            mod=viewunified2_dashboard,
            label_group="elf",
            root=root,
        ),
        _normalize_elf_or_dfe_shard(
            target_id="dfeout",
            name="DFE Output Path",
            subtitle="CXD90045 Formatter -> Mwrap -> RdcW0 Bayer/ISP output pipeline",
            research_map_doc="docs/DFEOUT_RESEARCH_MAP.md",
            map_dir_rel="docs/dfeout-map",
            mod=dfeout_dashboard,
            label_group="dfeout",
            root=root,
        ),
        _normalize_elf_or_dfe_shard(
            target_id="libmpr",
            name="libmpr.so",
            subtitle="Media, recording & Open Gate pipeline (ELF32 ARM)",
            research_map_doc="docs/LIBMPR_RESEARCH_MAP.md",
            map_dir_rel="docs/libmpr-map",
            mod=libmpr_dashboard,
            label_group="elf",
            root=root,
        ),
        _normalize_elf_or_dfe_shard(
            target_id="libobj",
            name="libObj.so",
            subtitle="Camera state machine, ObjPower & object model (ELF32 ARM)",
            research_map_doc="docs/LIBOBJ_RESEARCH_MAP.md",
            map_dir_rel="docs/libobj-map",
            mod=libobj_dashboard,
            label_group="elf",
            root=root,
        ),
        _normalize_avcam_shard(root),
    ]


def _collect_targets(root: Path, a6700_area_summary: dict[str, Any] | None) -> list[dict[str, Any]]:
    targets: list[dict[str, Any]] = []
    all_profiles = list(list_profiles()) + list(CXD90014_REGISTRY.list())
    for prof in all_profiles:
        d = prof.as_dict()
        usb = d.get("usb") or {}
        pids = usb.get("pids") or {}
        vid = usb.get("vid", "054C")
        if isinstance(pids, dict):
            usb_items = [
                f"{mode}: {vid}:{info.get('pid', '?') if isinstance(info, dict) else info}"
                for mode, info in list(pids.items())[:3]
            ]
        else:
            usb_items = [
                f"{p.get('mode', '?')}: {vid}:{p.get('pid', '?')}"
                for p in list(pids)[:3]
            ]
        usb_summary = ", ".join(usb_items)
        targets.append(
            {
                "target_id": d["target_id"],
                "model_name": d["model_name"],
                "soc": d["soc"],
                "soc_verified": bool(d["soc_verified"]),
                "status": d["status"],
                "firmware_version": d.get("firmware_version") or "unknown",
                "kernel_version": d.get("kernel_version") or "unknown",
                "usb_summary": usb_summary or "unmapped",
                "kallsyms_count": len(d.get("kallsyms") or {}),
                "modules_count": len(d.get("modules") or {}),
                "boundaries": list(d.get("boundaries") or [])[:4],
                "notes": d.get("notes") or "",
                "profile_source": "src/a6400/targets/catalog.py",
            }
        )

    # Include ILCE-6700 (CXD90057 BIONZ XR) & DSC-RX100M7 so the platform matrix is complete.
    a6700_records = a6700_area_summary["evidence_records"] if a6700_area_summary else 94
    targets.append(
        {
            "target_id": "ilce_6700",
            "model_name": "Sony ILCE-6700 (a6700)",
            "soc": "CXD90057",
            "soc_verified": True,
            "status": "research-qemu",
            "firmware_version": "research capture",
            "kernel_version": "AArch64 EL3/EL1 AP + AArch32 CP",
            "usb_summary": "DWC3 M0/M1 probed offline",
            "kallsyms_count": 0,
            "modules_count": 0,
            "boundaries": [
                f"AP+CP co-simulation active ({a6700_records} evidence records); CP-side typed link endpoint and visible UI frame remain open."
            ],
            "notes": "Dual-SoC BIONZ XR research machine under emulators/qemu-a6700/.",
            "profile_source": "docs/a6700-cp/README.md",
        }
    )
    targets.append(
        {
            "target_id": "dsc_rx100m7",
            "model_name": "Sony DSC-RX100M7",
            "soc": "CXD90045",
            "soc_verified": True,
            "status": "reference",
            "firmware_version": "1.00 (build 29110_03.2021050601)",
            "kernel_version": "BIONZ X Phase B menu core",
            "usb_summary": "unmapped",
            "kallsyms_count": 0,
            "modules_count": 0,
            "boundaries": [
                "Build CLI selects Phase B menu core; not registered in TargetProfile catalog yet."
            ],
            "notes": "Verified offline against owner release (docs/evidence/mods/rx100m7-phase-b-core.md).",
            "profile_source": "docs/evidence/mods/rx100m7-phase-b-core.md",
        }
    )
    return targets


# Home feature states, from strongest to weakest evidence. "camera" means the
# mod's README records a run on a physical body; the others never imply that.
FEATURE_STATES = {
    "camera": "Working on a real camera",
    "testing": "Early camera tests",
    "emulator": "Emulator only",
}


def _load_and_validate_tracks(root: Path) -> dict[str, Any]:
    tracks_path = SITE_SOURCE_DIR / "contributor_tracks.json"
    if not tracks_path.is_file():
        raise FileNotFoundError(f"Missing contributor catalog: {tracks_path}")
    payload = json.loads(tracks_path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 1:
        raise ValueError("contributor_tracks.json must have schema_version == 1")

    track_ids = set()
    for track in payload.get("tracks", []):
        track_ids.add(track.get("id"))
        for rel in track.get("files", []):
            if not (root / rel).exists():
                raise ValueError(f"Track {track.get('id')!r} references missing path: {rel}")

    for layer in payload.get("architecture_layers", []):
        for rel in layer.get("paths", []):
            if not (root / rel).exists():
                raise ValueError(f"Architecture layer {layer.get('id')!r} references missing path: {rel}")

    for ms in payload.get("home_milestones", []):
        if ms.get("state") not in FEATURE_STATES:
            raise ValueError(f"Home feature {ms.get('id')!r} has unknown state: {ms.get('state')!r}")
        proof = ms.get("proof", "")
        if not proof or not (root / proof).exists():
            raise ValueError(f"Home milestone {ms.get('id')!r} references missing proof path: {proof}")

    for path_item in payload.get("paths", []):
        start_doc = path_item.get("start_doc", "")
        if not start_doc or not (root / start_doc).exists():
            raise ValueError(f"Path {path_item.get('id')!r} references missing start_doc: {start_doc}")
        for tid in path_item.get("track_ids", []):
            if tid not in track_ids:
                raise ValueError(f"Path {path_item.get('id')!r} references unknown track_id: {tid}")

    return payload


def collect_site_data(
    root: Path = PROJECT_ROOT,
    repo_url: str = DEFAULT_REPO_URL,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Collect and validate all live repository data for the static portal."""
    snap = a6400_status_data.STATUS_SNAPSHOT
    cov = knowledge_map.compute_coverage()
    areas_raw = knowledge_map.load_areas(root / knowledge_map.SOURCES_DIR_REL)
    index_json = json.loads((root / "docs" / "map" / "index.json").read_text(encoding="utf-8"))
    tracks_cfg = _load_and_validate_tracks(root)

    areas_out: list[dict[str, Any]] = []
    area_by_name: dict[str, dict[str, Any]] = {}
    for a in cov.areas:
        item = {
            "name": a.name,
            "title": a.title,
            "doc": f"docs/map/{a.name}.md",
            "entities": a.entities,
            "active_claims": a.active_claims,
            "inactive_claims": a.inactive_claims,
            "hazards": a.hazards,
            "evidence_records": a.evidence_records,
            "reviewed": a.reviewed,
            "deep_reviewed": a.deep_reviewed,
        }
        areas_out.append(item)
        area_by_name[a.name] = item

    frontiers_out: list[dict[str, Any]] = []
    hazards_out: list[dict[str, Any]] = []
    inactive_claims_out: list[dict[str, Any]] = []

    for area in areas_raw:
        data = area.data
        for f in data.get("frontier", []):
            frontiers_out.append(
                {
                    "id": f.get("id", ""),
                    "area": area.name,
                    "area_title": area_by_name.get(area.name, {}).get("title", area.name),
                    "title": f.get("title", ""),
                    "state": f.get("state", "open"),
                    "entities": list(f.get("entities", [])),
                    "evidence": list(f.get("evidence", [])),
                    "next": f.get("next", ""),
                    "candidate": f.get("candidate", ""),
                }
            )
        for h in data.get("hazard", []):
            hazards_out.append(
                {
                    "id": h.get("id", ""),
                    "area": area.name,
                    "area_title": area_by_name.get(area.name, {}).get("title", area.name),
                    "title": h.get("title", ""),
                    "effect": h.get("effect", ""),
                    "rule": h.get("rule", ""),
                    "evidence": list(h.get("evidence", [])),
                }
            )
        for c in data.get("claim", []):
            status = c.get("status", "")
            if status in ("refuted", "retracted"):
                inactive_claims_out.append(
                    {
                        "id": c.get("id", ""),
                        "area": area.name,
                        "status": status,
                        "text": c.get("text", ""),
                        "superseded_by": c.get("superseded_by", ""),
                        "evidence": list(c.get("evidence", [])),
                    }
                )

    entities_out: list[dict[str, Any]] = []
    for eid, meta in sorted(index_json.get("entities", {}).items()):
        entities_out.append(
            {
                "id": eid,
                "name": meta.get("name", eid),
                "area": meta.get("area", ""),
                "kind": meta.get("kind", ""),
                "address": meta.get("address"),
                "aliases": list(meta.get("aliases") or [])[:6],
                "doc": f"docs/map/{meta.get('anchor', '')}",
                "active_count": len(meta.get("active_claims") or []),
                "inactive_count": len(meta.get("inactive_claims") or []),
            }
        )

    evidence_records_out: list[dict[str, Any]] = []
    for fname, rec_areas in sorted(index_json.get("records", {}).items()):
        eid_prefix = fname.split("-", 1)[0]
        eid_label = f"E{eid_prefix}" if eid_prefix.isdigit() else fname
        evidence_records_out.append(
            {
                "id": eid_label,
                "file": fname,
                "path": f"docs/evidence/{fname}",
                "areas": list(rec_areas),
            }
        )

    inventories_out = [
        {
            "id": inv.id,
            "title": inv.title,
            "unit": inv.unit,
            "total": inv.total,
            "verified": inv.verified,
            "decoded": inv.decoded,
            "boundary": inv.boundary,
            "source": inv.source,
        }
        for inv in cov.inventories
    ]

    frontier_counts: dict[str, int] = {}
    for f in frontiers_out:
        st = f["state"]
        frontier_counts[st] = frontier_counts.get(st, 0) + 1

    shard_targets = _collect_shard_targets(root)
    targets_out = _collect_targets(root, area_by_name.get("qemu-a6700"))

    history_out = [
        {
            "date": pt.date,
            "total": pt.total,
            "delta": pt.delta,
            "evidence_id": pt.evidence_id,
            "milestone": pt.milestone,
        }
        for pt in a6400_status_data.DAILY_TEST_HISTORY
    ]

    return {
        "schema_version": 1,
        "meta": {
            "repo_url": repo_url.rstrip("/"),
            "base_url": base_url,
            "git_sha": _git_short_sha(root),
            "as_of": snap.as_of,
            "headline": snap.headline,
            "latest": {
                "evidence_id": snap.latest.evidence_id,
                "path": snap.latest.path,
                "date": snap.latest.date,
                "title": snap.latest.title,
                "demonstrated": snap.latest.demonstrated,
                "boundary": snap.latest.boundary,
                "tier": snap.latest.tier,
            },
            "suite": {
                "test_count": snap.suite.test_count,
                "recorded_at": snap.suite.recorded_at,
                "evidence_id": snap.suite.evidence_id,
                "command": snap.suite.command,
            },
            "summary_counts": {
                "areas": len(areas_out),
                "entities": len(entities_out),
                "active_claims": cov.active_claims,
                "inactive_claims": cov.inactive_claims,
                "evidence_total": cov.evidence_total,
                "evidence_cited": cov.evidence_cited,
                "evidence_deep": cov.evidence_deep,
                "hazards": len(hazards_out),
                "frontiers_total": len(frontiers_out),
                "frontiers_by_state": frontier_counts,
                "open_frontiers": frontier_counts.get("open", 0)
                + frontier_counts.get("not-started", 0)
                + frontier_counts.get("in-progress", 0),
                "shard_targets": len(shard_targets),
                "shard_domains": sum(len(t["domains"]) for t in shard_targets),
                "cameras": len(targets_out),
            },
        },
        "tracks": tracks_cfg["tracks"],
        "architecture_layers": tracks_cfg["architecture_layers"],
        "onboarding_recipes": tracks_cfg["onboarding_recipes"],
        "home_milestones": tracks_cfg.get("home_milestones", []),
        "paths": tracks_cfg.get("paths", []),
        "shard_targets": shard_targets,
        "areas": areas_out,
        "frontiers": frontiers_out,
        "hazards": hazards_out,
        "inactive_claims": inactive_claims_out,
        "inventories": inventories_out,
        "entities": entities_out,
        "evidence_records": evidence_records_out,
        "targets": targets_out,
        "test_history": history_out,
    }


def _render_feature_card(ms: dict[str, Any], repo: str, show_state: bool) -> str:
    state = ms["state"]
    proof = html.escape(ms.get("proof", ""), quote=True)
    chip = f'<span class="feature-chip chip-{state}">{FEATURE_STATES[state]}</span>' if show_state else ""
    return (
        f'<li class="feature feature-{state}">'
        f'<h3>{html.escape(ms.get("label", ""))}</h3>'
        f'<p>{html.escape(ms.get("summary", ""))}</p>'
        f'<div class="feature-meta">'
        f'<span class="feature-bodies">{html.escape(ms.get("bodies", ""))}</span>'
        f"{chip}"
        f'<a class="proof" href="{repo}/blob/main/{proof}" target="_blank" rel="noopener">Details</a>'
        f"</div></li>"
    )


def _render_home_features(data: dict[str, Any]) -> str:
    """Render photographer-facing features, split by the strength of their evidence."""
    repo = html.escape(data["meta"]["repo_url"].rstrip("/"), quote=True)
    items = data.get("home_milestones", [])
    verified = [ms for ms in items if ms.get("state") == "camera"]
    pending = [ms for ms in items if ms.get("state") != "camera"]
    groups = []
    if verified:
        cards = "".join(_render_feature_card(ms, repo, show_state=False) for ms in verified)
        groups.append(
            '<div class="feature-group">'
            '<h3 class="feature-group-title"><i class="dot dot-camera"></i>Working on a real camera</h3>'
            f'<ul class="features">{cards}</ul></div>'
        )
    if pending:
        cards = "".join(_render_feature_card(ms, repo, show_state=True) for ms in pending)
        groups.append(
            '<div class="feature-group">'
            '<h3 class="feature-group-title"><i class="dot dot-next"></i>Next up</h3>'
            f'<ul class="features">{cards}</ul></div>'
        )
    return "\n          ".join(groups)


def _render_noscript_summary(data: dict[str, Any]) -> str:
    rows = []
    for t in data["shard_targets"]:
        rows.append(
            f"<li><strong>{html.escape(t['name'])}</strong>: "
            f"{t['overall_pct']:.2f}% across {len(t['domains'])} shards</li>"
        )
    return "<ul>" + "".join(rows) + "</ul>"


def render_html_template(template: str, data: dict[str, Any], template_name: str = "index.html") -> str:
    meta = data["meta"]
    counts = meta["summary_counts"]
    shard_by_id = {t["id"]: t for t in data["shard_targets"]}
    open_tasks = counts["open_frontiers"] + len(data.get("tracks", []))

    replacements = {
        "{{BASE_URL}}": html.escape(meta["base_url"], quote=True),
        "{{REPO_URL}}": html.escape(meta["repo_url"], quote=True),
        "{{GIT_SHA}}": html.escape(meta["git_sha"]),
        "{{AS_OF}}": html.escape(meta["as_of"]),
        "{{LATEST_EVIDENCE_ID}}": html.escape(meta["latest"]["evidence_id"]),
        "{{LATEST_EVIDENCE_TITLE}}": html.escape(meta["latest"]["title"]),
        "{{LATEST_EVIDENCE_PATH}}": html.escape(meta["latest"]["path"], quote=True),
        "{{TEST_COUNT}}": f"{meta['suite']['test_count']:,}",
        "{{TEST_DATE}}": html.escape(meta["suite"]["recorded_at"]),
        "{{EVIDENCE_TOTAL}}": f"{counts['evidence_total']:,}",
        "{{OPEN_FRONTIERS}}": str(counts["open_frontiers"]),
        "{{OPEN_TASKS}}": str(open_tasks),
        "{{FRONTIERS_TOTAL}}": str(counts["frontiers_total"]),
        "{{HAZARDS_TOTAL}}": str(counts["hazards"]),
        "{{AREAS_TOTAL}}": str(counts["areas"]),
        "{{ENTITIES_TOTAL}}": str(counts["entities"]),
        "{{CAMERAS_TOTAL}}": str(counts["cameras"]),
        "{{SHARD_DOMAINS_TOTAL}}": str(counts["shard_domains"]),
        "{{PCT_VIEWUNIFIED2}}": f"{shard_by_id['viewunified2']['overall_pct']:.2f}%",
        "{{PCT_DFEOUT}}": f"{shard_by_id['dfeout']['overall_pct']:.2f}%",
        "{{PCT_LIBMPR}}": f"{shard_by_id['libmpr']['overall_pct']:.2f}%",
        "{{PCT_LIBOBJ}}": f"{shard_by_id['libobj']['overall_pct']:.2f}%",
        "{{PCT_AVCAM}}": f"{shard_by_id['avcam']['overall_pct']:.2f}%",
        "{{HOME_FEATURES}}": _render_home_features(data),
        "{{FEATURES_ON_CAMERA}}": str(sum(1 for ms in data.get("home_milestones", []) if ms.get("state") == "camera")),
        "{{NOSCRIPT_SHARDS}}": _render_noscript_summary(data),
    }
    rendered = template
    for token, value in replacements.items():
        rendered = rendered.replace(token, value)

    if "{{" in rendered or "}}" in rendered:
        raise ValueError(f"Unresolved template placeholder found in rendered {template_name}")
    return rendered


def render_index_html(template: str, data: dict[str, Any]) -> str:
    return render_html_template(template, data, "index.html")


def _write_lf(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text.replace("\r\n", "\n"))


def build_site(
    out_dir: Path = DEFAULT_OUT_DIR,
    root: Path = PROJECT_ROOT,
    repo_url: str = DEFAULT_REPO_URL,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Generate the complete static site into ``out_dir`` and return ``site-data``."""
    data = collect_site_data(root=root, repo_url=repo_url, base_url=base_url)

    template_path = SITE_SOURCE_DIR / "index.html"
    lab_template_path = SITE_SOURCE_DIR / "lab.html"
    css_path = SITE_SOURCE_DIR / "styles.css"
    js_path = SITE_SOURCE_DIR / "app.js"
    for src in (template_path, lab_template_path, css_path, js_path):
        if not src.is_file():
            raise FileNotFoundError(f"Missing site source file: {src}")

    index_html = render_html_template(template_path.read_text(encoding="utf-8"), data, "index.html")
    lab_html = render_html_template(lab_template_path.read_text(encoding="utf-8"), data, "lab.html")
    site_json = json.dumps(data, indent=2, ensure_ascii=True) + "\n"

    out_dir.mkdir(parents=True, exist_ok=True)
    _write_lf(out_dir / "index.html", index_html)
    _write_lf(out_dir / "lab.html", lab_html)
    _write_lf(out_dir / "site-data.json", site_json)
    _write_lf(out_dir / "styles.css", css_path.read_text(encoding="utf-8"))
    _write_lf(out_dir / "app.js", js_path.read_text(encoding="utf-8"))
    _write_lf(out_dir / ".nojekyll", "")

    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the contributor-focused GitHub Pages static site.")
    parser.add_argument("--out", default=str(DEFAULT_OUT_DIR), help="Output directory for generated static files.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="Canonical GitHub Pages base URL.")
    parser.add_argument("--repo-url", default=DEFAULT_REPO_URL, help="GitHub repository base URL.")
    parser.add_argument("--check", action="store_true", help="Validate and build in a temporary directory without writing to --out.")
    parser.add_argument("--serve", action="store_true", help="Build to --out and serve locally over HTTP.")
    parser.add_argument("--port", type=int, default=8080, help="HTTP port for --serve (default: 8080).")
    args = parser.parse_args(argv)

    if args.check:
        with tempfile.TemporaryDirectory() as tmp:
            data = build_site(
                out_dir=Path(tmp),
                root=PROJECT_ROOT,
                repo_url=args.repo_url,
                base_url=args.base_url,
            )
            counts = data["meta"]["summary_counts"]
            print(
                f"OK: verified 2-page site build ({counts['areas']} areas, {counts['frontiers_total']} frontiers, "
                f"{counts['hazards']} hazards, {counts['shard_targets']} shard targets, "
                f"{counts['cameras']} cameras)"
            )
        return 0

    out_path = Path(args.out)
    data = build_site(
        out_dir=out_path,
        root=PROJECT_ROOT,
        repo_url=args.repo_url,
        base_url=args.base_url,
    )
    print(f"Built GitHub Pages site at {out_path} (latest {data['meta']['latest']['evidence_id']})")

    if args.serve:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(out_path))
        socketserver.TCPServer.allow_reuse_address = True
        with socketserver.TCPServer(("127.0.0.1", args.port), handler) as httpd:
            print(f"Serving at http://127.0.0.1:{args.port}/ (Ctrl+C to stop)")
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
