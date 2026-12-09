"""Layout identity of ILCE-6700 rungs: option groups, layout descriptors, recorded rung rebinds.

Three parts, all fail-closed (P-004, F-054 follow-up):

1. **Option groups.**  ``emulators/qemu-a6700/a6700_options.json`` (generated from the group tag in
   each property description) sorts every machine option into ``model``, ``stand-in``,
   ``diagnostic``, ``param`` or ``harness``.  A *diagnostic* option that the loading run adds and the
   rung never recorded is not part of rung identity (:func:`waive_added_diagnostic_opts`,
   :func:`waive_added_diagnostic_args`).  A diagnostic the rung recorded stays strict, and every
   other group stays strict.

2. **Layout descriptor.**  A binary built at or after this change writes its snapshot layout when
   ``A6700_LAYOUT_DUMP`` names a file (``hw/arm/a6700-layout.h``): the a6700-snap blob sizes, keep
   ranges, buffer sizes and timers, every vmstate section's field list, every machine option's
   effective value and group, and the build info (struct-definition hashes of the machine sources,
   core QEMU tree hash).  :func:`compare_layout` lists every difference.

3. **Recorded rung rebind** (``<rung>/layout-rebind.json``, written once by ``bind`` from a run that
   loaded the rung).  It names the binary the rung was saved with, the explicit tokens that are
   defaults of the newer binaries (the former ``A6700_REBIND_DROPPED_*`` preset lists), the dump
   arguments and the layout of the binary that verified the load.  A later binary whose hash
   differs from the rung's is accepted without ``A6700_REBIND_QEMU`` when its layout (taken with
   the same dump arguments) matches the recorded one (:func:`rung_rebind`).  Anything missing,
   unreadable or different refuses.

4. **Machine identity** (E3, :func:`machine_identity`).  One SHA-256 over everything
   :func:`compare_layout` is strict about (machine, core tree hash, struct-definition hashes of the
   machine sources, snapshot blobs, vmstate sections, qdev vmsds, non-diagnostic option values),
   per machine and combined.  Equal identity implies an empty :func:`compare_layout`, so the
   recorded identity is a fast accept; a different identity falls through to the full comparison
   (which still tolerates new structs and new inert options) and refuses on any drift.  The machine
   source revision enters as those struct-definition hashes, never as a commit id (a commit that
   changes no layout must not invalidate a rung); ``emulators_commit`` and the binary hash are
   reported as information.  ``--strict-identity`` / ``A6700_STRICT_BINARY=1`` turns all of it off.
5. **Declared binaries** (``declared_binaries`` in the record): a binary that cannot dump a layout
   (built before the descriptor) but is named by hash as loading this rung, with the run that
   showed it (``declare``).  This replaces the ``A6700_REBIND_*`` environment lists of the presets.

CLI::

    python -m tools.research.a6700_layout dump QBIN --rung DIR [--side ap|cp]
    python -m tools.research.a6700_layout bind RUNG_DIR --run RUN_DIR [--saved-by-run]
    python -m tools.research.a6700_layout declare RUNG_DIR --run RUN_DIR --reason TEXT
    python -m tools.research.a6700_layout identity RUNG_DIR [--qbin QBIN] [--stamp]
    python -m tools.research.a6700_layout record-bin BINS_DIR/qemu-system-aarch64     # build_qemu.sh
    python -m tools.research.a6700_layout check RUNG_DIR [--qbin QBIN]
    python -m tools.research.a6700_layout check-build QBIN        # build_qemu.sh, pinned rungs

Standard library only (build_qemu.sh runs it with the system python3).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

ROOT = Path(__file__).resolve().parents[2]
RECORD = "layout-rebind.json"
SCHEMA = "a6700-rung-layout-rebind"
SCHEMA_VERSION = 1
OPTIONS_MANIFEST = "a6700_options.json"
DUMP_ENV = "A6700_LAYOUT_DUMP"
#: ``A6700_STRICT_BINARY=1``: evidence-run mode, the layout identity is off and only the exact rung
#: binary (or an explicit ``A6700_REBIND_QEMU``) loads a rung.
STRICT_ENV = "A6700_STRICT_BINARY"
#: Rungs whose recorded layout a new build is checked against (build_qemu.sh, check-build).
PINNED_ENV = "A6700_LAYOUT_PIN"
DEFAULT_PINNED = ("e9590", "f085-e81501", "f142-e80000", "f142-e79000")
#: Option values that leave a new option inert (a new option must have one of these to be accepted).
INERT_VALUES = frozenset({"false", "off", "0", "", "none", None})


def _inert(value):
    """True when *value* leaves a new option inert.  QEMU prints strings quoted (``'""'``) and
    integers with their hex form (``'0 (0x0)'``); both are normalised before the check."""
    if value is None:
        return True
    v = str(value).strip()
    if " (0x" in v:
        v = v.split(" (0x", 1)[0]
    if len(v) >= 2 and v[0] == v[-1] == '"':
        v = v[1:-1]
    return v.lower() in INERT_VALUES
CACHE_DIR = Path(os.environ.get("A6700_LAYOUT_CACHE") or Path.home() / ".cache" / "a6700-layout")


class LayoutError(RuntimeError):
    """A layout dump or record that cannot be used (always a refusal)."""


# --- option groups -----------------------------------------------------------------------------

def _options_manifest_path() -> Optional[Path]:
    try:
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        from project_paths import emulator_dir
        path = emulator_dir("qemu-a6700") / OPTIONS_MANIFEST
    except Exception:   # noqa: BLE001 - no checkout: no manifest, nothing is waived
        return None
    return path if path.is_file() else None


def option_groups(path: Optional[Path] = None) -> dict:
    """{option name: group} over both machines.  A name with different groups on the two machines
    gets the strict one (anything but ``diagnostic``).  Missing manifest: {} (nothing waived)."""
    path = path or _options_manifest_path()
    if path is None:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    out: dict = {}
    for opts in (data.get("machines") or {}).values():
        for name, spec in opts.items():
            group = spec.get("group")
            if name in out and out[name] != group:
                out[name] = "stand-in" if "diagnostic" in (out[name], group) else out[name]
            else:
                out[name] = group
    return out


def diagnostic_names(groups: Optional[dict] = None) -> set:
    groups = option_groups() if groups is None else groups
    return {n for n, g in groups.items() if g == "diagnostic"}


def _opt_name(token: str) -> str:
    return str(token).split("=", 1)[0]


def waive_added_diagnostic_opts(recorded: Iterable[str], current: Iterable[str], *,
                                diag: Optional[set] = None) -> tuple:
    """(current tokens without the added diagnostics, waived tokens).  A token is waived only when its
    option is in the diagnostic group and the recorded side has no token of that option."""
    diag = diagnostic_names() if diag is None else diag
    rec_names = {_opt_name(t) for t in recorded}
    current = list(current)
    waived = [t for t in current if _opt_name(t) in diag and _opt_name(t) not in rec_names]
    return [t for t in current if t not in waived], waived


def _arg_option_names(args: list) -> set:
    names: set = set()
    for i, a in enumerate(args):
        if a == "--machine-opts" and i + 1 < len(args):
            names |= {_opt_name(t) for t in args[i + 1].split(",") if t}
        elif a.startswith("--qemu-arg=") and "=" in a[len("--qemu-arg="):]:
            names.add(_opt_name(a[len("--qemu-arg="):]))
    return names


def waive_added_diagnostic_args(recorded: list, current: list, *, diag: Optional[set] = None) -> tuple:
    """Runner arguments: (current without added diagnostic options, waived).  Handles the
    ``--machine-opts a=1,b=2`` value and ``--qemu-arg=-machine --qemu-arg=NAME=V`` pairs."""
    diag = diagnostic_names() if diag is None else diag
    rec_names = _arg_option_names(list(recorded or []))
    out: list = []
    waived: list = []
    cur = list(current or [])
    i = 0
    while i < len(cur):
        a = cur[i]
        if a == "--machine-opts" and i + 1 < len(cur):
            toks = [t for t in cur[i + 1].split(",") if t]
            keep, w = waive_added_diagnostic_opts([], toks, diag=diag - rec_names)
            waived += w
            out += [a, ",".join(keep)]
            i += 2
            continue
        if (a == "--qemu-arg=-machine" and i + 1 < len(cur) and cur[i + 1].startswith("--qemu-arg=")):
            opt = cur[i + 1][len("--qemu-arg="):]
            if "=" in opt and _opt_name(opt) in diag and _opt_name(opt) not in rec_names:
                waived.append(opt)
                i += 2
                continue
        out.append(a)
        i += 1
    return out, waived


# --- layout descriptor -------------------------------------------------------------------------

def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _has_dump_support(qbin) -> bool:
    """Static scan for the environment variable name only a binary with the layout descriptor reads (a
    binary without it starts the machine and waits for the dump timeout)."""
    marker = DUMP_ENV.encode()
    try:
        with open(qbin, "rb") as fh:
            tail = b""
            while True:
                chunk = fh.read(1 << 22)
                if not chunk:
                    return False
                if marker in tail + chunk:
                    return True
                tail = chunk[-len(marker):]
    except OSError:
        return False


def dump_layout(qbin, args: list, *, timeout: float = 120.0, cache: bool = True,
                qbin_sha: Optional[str] = None) -> dict:
    """The layout descriptor of ``qbin`` started with ``args`` (``{sock}`` becomes a private socket
    path).  Cached per (binary hash, args).  Raises :class:`LayoutError`."""
    qbin = Path(qbin)
    if not qbin.is_file():
        raise LayoutError(f"no QEMU binary {qbin}")
    sha = qbin_sha or sha256_file(qbin)
    key = hashlib.sha256(json.dumps([sha, list(args)]).encode()).hexdigest()[:24]
    cpath = CACHE_DIR / f"{sha[:16]}-{key}.json"
    if cache and cpath.is_file():
        try:
            return json.loads(cpath.read_text(encoding="utf-8"))
        except ValueError:
            pass
    if not _has_dump_support(qbin):
        raise LayoutError(f"layout dump of {qbin} failed: the binary has no {DUMP_ENV} support (built before "
                          "the layout descriptor; it would only run until the timeout)")
    with tempfile.TemporaryDirectory(prefix="a6700-layout-") as tmp:
        out = Path(tmp) / "layout.json"
        argv = [str(qbin)] + [str(a).replace("{sock}", str(Path(tmp) / "l.sock")) for a in args]
        env = dict(os.environ, **{DUMP_ENV: str(out)})
        try:
            proc = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=timeout,
                                  stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise LayoutError(f"layout dump of {qbin} failed: {exc}") from exc
        if proc.returncode != 0 or not out.is_file():
            tail = " | ".join((proc.stderr or "").strip().splitlines()[-4:])
            raise LayoutError(f"layout dump of {qbin} failed (exit {proc.returncode}; a binary "
                              f"built before the layout descriptor cannot dump): {tail}")
        try:
            desc = json.loads(out.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise LayoutError(f"unreadable layout descriptor from {qbin}: {exc}") from exc
    if cache:
        try:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmpc = cpath.with_suffix(".tmp")
            tmpc.write_text(json.dumps(desc, sort_keys=True), encoding="utf-8")
            tmpc.replace(cpath)
        except OSError:
            pass
    return desc


def _keyed(rows: list, key) -> dict:
    out: dict = {}
    for r in rows or []:
        k = key(r)
        out[k] = r if k not in out else out[k]   # duplicates are compared by the count check
    return out


def _vm_core(v: dict, path: str, subs: dict) -> dict:
    """A vmsd without its ``needed`` flag and without subsections at every depth.  The subsections go
    into ``subs`` as ``{path: (core, needed)}`` (E2: a rung saved without an option has no such
    subsection in its stream, so only the part outside the subsections decides whether it loads)."""
    out = {k: val for k, val in v.items() if k not in ("needed", "subsections", "fields")}
    fields = []
    for f in v.get("fields") or []:
        f2 = dict(f)
        if isinstance(f.get("vmsd"), dict):
            f2["vmsd"] = _vm_core(f["vmsd"], f"{path}/{f.get('name')}", subs)
        fields.append(f2)
    out["fields"] = fields
    for sub in v.get("subsections") or []:
        sp = f"{path}//{sub.get('name')}"
        subs[sp] = (_vm_core(sub, sp, subs), bool(sub.get("needed")))
    return out


def _row_core(row: dict, subs: dict) -> dict:
    """A ``vmsd``/``qdev`` descriptor row with its vmsd reduced to the part outside the subsections."""
    out = dict(row)
    if isinstance(row.get("vmsd"), dict):
        out["vmsd"] = _vm_core(row["vmsd"], "", subs)
    return out


def _subsection_diff(label: str, recorded: dict, current: dict) -> list:
    """Differences of the subsections of one section: a recorded one must remain unchanged; a new one
    must carry a ``needed`` callback (so a stream saved without its option stays loadable)."""
    out = []
    for path in sorted(set(recorded) | set(current)):
        r, c = recorded.get(path), current.get(path)
        name = path.rsplit("//", 1)[-1]
        if c is None:
            out.append(f"{label}: subsection {name} removed")
        elif r is None:
            if not c[1]:
                out.append(f"{label}: subsection {name} added without a needed callback")
        elif json.dumps(r[0], sort_keys=True) != json.dumps(c[0], sort_keys=True):
            out.append(f"{label}: subsection {name} layout changed")
    return out


def _strip_needed(v):
    """The same structure without the ``needed`` flags (identity does not depend on how a subsection
    is gated, only on the layout; a new subsection still changes it and falls to the full comparison)."""
    if isinstance(v, dict):
        return {k: _strip_needed(x) for k, x in v.items() if k != "needed"}
    if isinstance(v, list):
        return [_strip_needed(x) for x in v]
    return v


def compare_layout(recorded: dict, current: dict) -> list:
    """Every difference between a recorded and a current layout descriptor (empty = same layout).

    Strict: build info present on both sides, core tree hash, every recorded struct hash, every
    blob (size, keeps, buffers, timers), every vmstate section and qdev vmsd, every recorded
    non-diagnostic option value.  Allowed: new structs, and new options whose value is inert
    (off/0/empty) or that are diagnostic.
    """
    out: list = []
    if not isinstance(recorded, dict) or not isinstance(current, dict):
        return ["layout descriptor missing"]
    for side, d in (("recorded", recorded), ("current", current)):
        if d.get("schema") != "a6700-snap-layout":
            out.append(f"{side} descriptor has schema {d.get('schema')!r}")
        if d.get("incomplete") is not False:
            out.append(f"{side} descriptor is incomplete (section table overflow)")
        if not d.get("build"):
            out.append(f"{side} binary has no build info (not built by build_qemu.sh)")
    if out:
        return out
    if recorded.get("machine") != current.get("machine"):
        out.append(f"machine {recorded.get('machine')!r} -> {current.get('machine')!r}")
    rb, cb = recorded["build"], current["build"]
    if rb.get("core_tree_sha256") != cb.get("core_tree_sha256"):
        out.append(f"core QEMU tree {str(rb.get('core_tree_sha256'))[:16]} -> "
                   f"{str(cb.get('core_tree_sha256'))[:16]} (other base tree or patch level, F-060)")
    rs, cs = rb.get("structs") or {}, cb.get("structs") or {}
    for name in sorted(rs):
        if name not in cs:
            out.append(f"struct {name}: removed")
        elif rs[name] != cs[name]:
            out.append(f"struct {name}: definition changed")
    if not rs:
        out.append("recorded build info has no struct hashes")

    def blob_key(r):
        return (r.get("name"), r.get("instance"))
    rbl, cbl = _keyed(recorded.get("blobs"), blob_key), _keyed(current.get("blobs"), blob_key)
    if len(recorded.get("blobs") or []) != len(current.get("blobs") or []):
        out.append(f"blob count {len(recorded.get('blobs') or [])} -> {len(current.get('blobs') or [])}")
    for k in sorted(set(rbl) | set(cbl), key=str):
        r, c = rbl.get(k), cbl.get(k)
        if r is None or c is None:
            out.append(f"blob {k[0]}/{k[1]}: {'added' if r is None else 'removed'}")
            continue
        for f in ("size", "keep", "bufs", "timers"):
            if r.get(f) != c.get(f):
                out.append(f"blob {k[0]}/{k[1]}: {f} {r.get(f)} -> {c.get(f)}")

    def vm_key(r):
        return ((r.get("vmsd") or {}).get("name"), r.get("instance"))
    for label, rows_r, rows_c, key in (
            ("vmstate section", recorded.get("vmsd"), current.get("vmsd"), vm_key),
            ("qdev", recorded.get("qdev"), current.get("qdev"), lambda r: (r.get("path"), r.get("type")))):
        kr, kc = _keyed(rows_r, key), _keyed(rows_c, key)
        if len(rows_r or []) != len(rows_c or []):
            out.append(f"{label} count {len(rows_r or [])} -> {len(rows_c or [])}")
        for k in sorted(set(kr) | set(kc), key=str):
            r, c = kr.get(k), kc.get(k)
            if r is None or c is None:
                out.append(f"{label} {k[0]}: {'added' if r is None else 'removed'}")
                continue
            sub_r: dict = {}
            sub_c: dict = {}
            core_r, core_c = _row_core(r, sub_r), _row_core(c, sub_c)
            if json.dumps(core_r, sort_keys=True) != json.dumps(core_c, sort_keys=True):
                out.append(f"{label} {k[0]}: field list changed outside the subsections")
            out.extend(_subsection_diff(f"{label} {k[0]}", sub_r, sub_c))

    ro = {o["name"]: o for o in recorded.get("options") or []}
    co = {o["name"]: o for o in current.get("options") or []}
    for name in sorted(set(ro) | set(co)):
        r, c = ro.get(name), co.get(name)
        group = (c or r or {}).get("group")
        if group == "diagnostic" and (r is None or r.get("group") == "diagnostic"):
            continue
        if r is None:
            if not _inert(c.get("value")):
                out.append(f"option {name}: new, value {c.get('value')!r} is not inert")
        elif c is None:
            out.append(f"option {name}: removed")
        elif r.get("value") != c.get("value"):
            out.append(f"option {name}: effective value {r.get('value')!r} -> {c.get('value')!r}")
        elif r.get("group") != c.get("group"):
            out.append(f"option {name}: group {r.get('group')!r} -> {c.get('group')!r}")
    return out


# --- effective option line (E1) -----------------------------------------------------------------

EFFECTIVE_SCHEMA = "a6700-effective-options"
EFFECTIVE_PREFIX = "a6700-options: "


def parse_effective_options(text: str) -> Optional[dict]:
    """The last ``a6700-options: {...}`` line of a machine log (the effective option set the machine
    printed once at start: ``models`` profile, ``model_on/off``, ``stand_in_on/off``, ``diagnostic_on``,
    ``harness_set``, ``params``), or None when the log has none (a binary built before E1)."""
    found = None
    for line in (text or "").splitlines():
        i = line.find(EFFECTIVE_PREFIX)
        if i < 0:
            continue
        try:
            doc = json.loads(line[i + len(EFFECTIVE_PREFIX):])
        except ValueError:
            continue
        if isinstance(doc, dict) and doc.get("schema") == EFFECTIVE_SCHEMA:
            found = doc
    return found


# --- machine identity (E3) ------------------------------------------------------------------

IDENTITY_SCHEMA = "a6700-machine-identity"
IDENTITY_VERSION = 1


def _canon(rows) -> list:
    return sorted((json.dumps(r, sort_keys=True, separators=(",", ":")) for r in rows or []))


def side_identity(desc: dict) -> str:
    """SHA-256 of one machine's layout projection: exactly the items :func:`compare_layout` is strict
    about.  Raises :class:`LayoutError` for a descriptor without build info or an incomplete one."""
    if not isinstance(desc, dict) or desc.get("schema") != "a6700-snap-layout":
        raise LayoutError("layout descriptor missing")
    if desc.get("incomplete") is not False or not desc.get("build"):
        raise LayoutError("layout descriptor is incomplete or has no build info")
    b = desc["build"]
    proj = {"machine": desc.get("machine"), "core_tree_sha256": b.get("core_tree_sha256"),
            "structs": b.get("structs") or {}, "blobs": _canon(desc.get("blobs")),
            "vmsd": _canon(_strip_needed(desc.get("vmsd"))), "qdev": _canon(_strip_needed(desc.get("qdev"))),
            "options": _canon({"name": o.get("name"), "value": o.get("value"), "group": o.get("group")}
                              for o in desc.get("options") or [] if o.get("group") != "diagnostic")}
    return hashlib.sha256(json.dumps(proj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def machine_identity(layouts: dict) -> dict:
    """The machine identity of ``{"ap": descriptor, "cp": descriptor}``: per-side hashes, the combined
    hash and the informational source revision (not part of the hash)."""
    sides = {side: side_identity(layouts[side]) for side in ("ap", "cp")}
    combined = hashlib.sha256(json.dumps(sides, sort_keys=True).encode()).hexdigest()
    b = layouts["ap"]["build"]
    return {"schema": IDENTITY_SCHEMA, "version": IDENTITY_VERSION, "sha256": combined, "sides": sides,
            "source": {"emulators_commit": b.get("emulators_commit"),
                       "core_tree_sha256": b.get("core_tree_sha256"),
                       "struct_hashes_sha256": hashlib.sha256(json.dumps(
                           {s: layouts[s]["build"].get("structs") or {} for s in ("ap", "cp")},
                           sort_keys=True).encode()).hexdigest()}}


def recorded_identity_ok(rec: dict) -> Optional[str]:
    """The record's combined machine identity when it is present and equals the identity recomputed
    from the record's own layout (a stale or edited identity is ignored, so the full comparison runs)."""
    mi = rec.get("machine_identity")
    if not isinstance(mi, dict) or mi.get("schema") != IDENTITY_SCHEMA:
        return None
    try:
        again = machine_identity(rec["layout"])["sha256"]
    except (LayoutError, KeyError, TypeError):
        return None
    return again if mi.get("sha256") == again else None


# --- dump arguments from a run receipt ---------------------------------------------------------

#: QEMU options of a run command that are run plumbing (logs, sockets, plugin, load) and are left
#: out of the dump, with their value.
_DROP = frozenset({"-loadvm", "-plugin", "-qmp", "-serial", "-monitor", "-drive", "-device",
                   "-D", "-d", "-gdb", "-pidfile"})
_DROP_FLAGS = frozenset({"-S", "-s", "-no-reboot", "-daemonize"})
#: Machine option prefixes that only name run outputs or budgets (harness group).
_DROP_MOPTS = ("runctl-out=", "runctl-budget-ns=", "runctl-idle-ns=", "runctl-until=",
               "runctl-uart-stop=", "runctl-uart-fail=")


def dump_args_from_command(cmd: list) -> list:
    """QEMU arguments for a layout dump from a run's recorded QEMU command (``summary.json``):
    the machine (with run-output options removed), -smp, -m, -icount, -rtc, -display, -kernel/-dtb
    and a private socket for each link chardev.  Input files the machine reads at init
    (``-kernel``, ``-M ...,cp-image=``) are kept; the run's drives, loader devices, logs and plugin
    are dropped, so sections that exist only with a drive (eMMC handoff) are not compared."""
    args = list(cmd[1:])
    out: list = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in _DROP_FLAGS:
            i += 1
            continue
        if a in _DROP:
            i += 2
            continue
        if a in ("-M", "-machine") and i + 1 < len(args):
            toks = [t for t in args[i + 1].split(",") if not t.startswith(_DROP_MOPTS)]
            out += ["-M", ",".join(toks)]
            i += 2
            continue
        if a == "-chardev" and i + 1 < len(args):
            spec = args[i + 1].split(",")
            cid = next((t for t in spec if t.startswith("id=")), None)
            if cid is None:
                raise LayoutError(f"chardev without id: {args[i + 1]}")
            out += ["-chardev", f"socket,{cid},path={{sock}}.{cid[3:]},server=on,wait=off"]
            i += 2
            continue
        out.append(a)
        i += 1
    out += ["-serial", "null", "-monitor", "none", "-S"]
    return out


# --- recorded rung rebind ----------------------------------------------------------------------

@dataclass
class RungRebind:
    """A rung's recorded rebind, accepted for the current binary."""
    rung: str
    rung_qemu_sha256: str
    current_qemu_sha256: str
    dropped_ap_opts: list = field(default_factory=list)
    dropped_cp_args: list = field(default_factory=list)
    reason: str = ""
    record: str = ""
    via: str = ""                    # verified-binary | machine-identity | layout-compare | declared-binary
    machine_identity: Optional[str] = None   # combined identity of the current binary (information)

    def receipt(self) -> dict:
        return {"rung": self.rung, "rung_qemu_sha256": self.rung_qemu_sha256,
                "current_qemu_sha256": self.current_qemu_sha256, "reason": self.reason,
                "record": self.record, "dropped_ap_opts": list(self.dropped_ap_opts),
                "dropped_cp_args": list(self.dropped_cp_args), "via": self.via,
                "machine_identity": self.machine_identity}


def read_record(rung_dir) -> Optional[dict]:
    path = Path(rung_dir) / RECORD
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise LayoutError(f"unreadable {path}: {exc}") from exc
    if data.get("schema") != SCHEMA or data.get("schema_version") != SCHEMA_VERSION:
        raise LayoutError(f"{path}: unsupported schema {data.get('schema')!r}")
    return data


def strict_identity() -> bool:
    return os.environ.get(STRICT_ENV) == "1"


def declared_entry(rec: dict, qbin_sha: str) -> Optional[dict]:
    for e in rec.get("declared_binaries") or []:
        if isinstance(e, dict) and e.get("qemu_sha256") == qbin_sha:
            return e
    return None


def rung_rebind(rung_dir, rung_qemu_sha: str, qbin, *, qbin_sha: Optional[str] = None,
                dump=None, strict: Optional[bool] = None) -> tuple:
    """(RungRebind or None, reasons).  Accepts the current binary for a rung saved with another one
    only through the rung's recorded rebind: the record must name the rung's binary, and the current
    binary must be (in this order) a declared binary, the verifying binary, or dump a layout with the
    recorded machine identity, or failing that a layout :func:`compare_layout` accepts, for both
    machines.  Every missing piece is a reason and no rebind (strict identity).  ``strict`` (default:
    ``A6700_STRICT_BINARY=1``, the CLI's ``--strict-identity``) accepts nothing but the exact binary."""
    rung_dir = Path(rung_dir)
    dump = dump or dump_layout
    if strict if strict is not None else strict_identity():
        return None, [f"strict identity ({STRICT_ENV}=1 / --strict-identity): the binary hash is strict"]
    try:
        rec = read_record(rung_dir)
    except LayoutError as exc:
        return None, [str(exc)]
    if rec is None:
        return None, [f"no {RECORD} in {rung_dir}"]
    if rec.get("rung_qemu_sha256") != rung_qemu_sha:
        return None, [f"{RECORD} names rung binary {str(rec.get('rung_qemu_sha256'))[:16]}, the rung "
                      f"was saved with {str(rung_qemu_sha)[:16]}"]
    if not qbin or not Path(qbin).is_file():
        return None, [f"current QEMU binary {qbin!r} not found (set QBIN)"]
    cur_sha = sha256_file(qbin)
    if qbin_sha and cur_sha != qbin_sha:
        return None, [f"QBIN {qbin} has sha256 {cur_sha[:16]}, the run identity names {qbin_sha[:16]}"]
    common = dict(rung=rec.get("tag") or rung_dir.name, rung_qemu_sha256=rung_qemu_sha,
                  current_qemu_sha256=cur_sha, dropped_ap_opts=list(rec.get("dropped_ap_opts") or []),
                  dropped_cp_args=list(rec.get("dropped_cp_args") or []), record=str(rung_dir / RECORD))
    declared = declared_entry(rec, cur_sha)
    if declared is not None:
        return RungRebind(via="declared-binary",
                          reason=f"binary {cur_sha[:16]} is declared in {RECORD} as loading this rung "
                                 f"({declared.get('run')}: {declared.get('reason')})", **common), []
    verified = (rec.get("verified_by") or {}).get("qemu_sha256")
    rec_id = (rec.get("machine_identity") or {}).get("sha256")
    if cur_sha == verified:
        return RungRebind(via="verified-binary", machine_identity=rec_id,
                          reason=f"binary {cur_sha[:16]} verified this rung's load "
                                 f"({(rec.get('verified_by') or {}).get('run')})", **common), []
    curs: dict = {}
    for side in ("ap", "cp"):
        try:
            curs[side] = dump(qbin, rec["dump_args"][side], qbin_sha=cur_sha)
        except (LayoutError, KeyError) as exc:
            return None, [f"{side}: {exc}"]
    try:
        cur_id = machine_identity(curs)["sha256"]
    except LayoutError:
        cur_id = None
    want = recorded_identity_ok(rec)
    if cur_id is not None and want is not None and cur_id == want:
        return RungRebind(via="machine-identity", machine_identity=cur_id,
                          reason=f"machine identity {cur_id[:16]} of binary {cur_sha[:16]} equals the "
                                 f"identity recorded for this rung (binary hash is information; verified "
                                 f"by {str(verified)[:16]})", **common), []
    reasons: list = []
    for side in ("ap", "cp"):
        reasons += [f"{side}: {p}" for p in compare_layout((rec.get("layout") or {}).get(side), curs[side])]
    if reasons:
        return None, reasons
    return RungRebind(via="layout-compare", machine_identity=cur_id,
                      reason=f"layout comparison: binary {cur_sha[:16]} has the snapshot layout, struct "
                             f"definitions, core tree and option values recorded for this rung "
                             f"(verified by {str(verified)[:16]})", **common), []


# --- bind (write the record from a run that loaded the rung) --------------------------------------

def _run_rebind_env(run_dir: Path) -> dict:
    gate = run_dir.parent / f"{run_dir.name}.gate.json"
    if gate.is_file():
        try:
            return dict(json.loads(gate.read_text(encoding="utf-8")).get("rebind_env") or {})
        except ValueError:
            return {}
    return {}


def _unsuperseded_failures(run_dir: Path, receipt: dict) -> list:
    """The harness failures left after the legacy ``(expected 0)`` time base rows that the current
    boundary contract clears (F-160, F-161) are taken out."""
    from tools.research import a6700_timebase
    fails = [f for f in receipt.get("failures") or [] if isinstance(f, str)]
    gone = set(a6700_timebase.superseded_failures(run_dir, fails))
    return [f for f in fails if f not in gone]


def _run_machines(run_dir: Path, *, allow_failures: bool = False) -> tuple:
    """(harness receipt, {side: summary}, binary path, binary sha) of a run; both machines must have
    run one binary that still exists unchanged.  ``allow_failures`` is for a run that is used only as
    the identity of the binary that saved a rung (its layout), never as proof that a load worked."""
    receipt = json.loads((run_dir / "harness.json").read_text(encoding="utf-8"))
    if receipt.get("failures") and not allow_failures:
        left = _unsuperseded_failures(run_dir, receipt)
        if left:
            raise LayoutError(f"{run_dir}: the run has failures {left[:3]}")
    sides = {side: json.loads((run_dir / side / "summary.json").read_text(encoding="utf-8"))
             for side in ("ap", "cp")}
    shas = {s["qemu_sha256"] for s in sides.values()}
    if len(shas) != 1:
        raise LayoutError(f"{run_dir}: AP and CP ran different binaries {sorted(shas)}")
    qsha = shas.pop()
    qbin = Path(sides["ap"]["command"][0])
    if not qbin.is_file() or sha256_file(qbin) != qsha:
        raise LayoutError(f"{qbin} is gone or changed since the run (sha {qsha[:16]})")
    return receipt, sides, qbin, qsha


def _write_record(rung_dir: Path, rec: dict, force: bool) -> None:
    out = rung_dir / RECORD
    if out.exists() and not force:
        raise LayoutError(f"{out} exists (pass --force to replace it)")
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    tmp.replace(out)


def bind(rung_dir, run_dir, *, dump=dump_layout, force: bool = False, saved_by: bool = False) -> dict:
    """Write ``<rung>/layout-rebind.json`` from a run that loaded the rung (reached, no failures), or
    with ``saved_by`` from the run that saved it (the rung's own binary; no rebind delta)."""
    rung_dir, run_dir = Path(rung_dir), Path(run_dir)
    from tools.research import probe_fence
    try:
        probe_fence.refuse_probe(run_dir, "layout bind")
    except probe_fence.ProbeFenceError as exc:
        raise LayoutError(str(exc)) from None
    pair = json.loads((rung_dir / "pair.manifest.json").read_text(encoding="utf-8"))
    tag = pair["tag"]
    rung_sha = pair["identity"]["qemu_sha256"]
    receipt, sides, qbin, qsha = _run_machines(run_dir, allow_failures=saved_by)
    env: dict = {}
    if saved_by:
        hdir = ((pair.get("options") or {}).get("harness_dir") or "").replace("\\", "/").rstrip("/")
        if hdir.rsplit("/", 1)[-1] != run_dir.name:
            raise LayoutError(f"{run_dir}: rung {tag} was saved by {hdir!r}, not by this run")
        if qsha != rung_sha:
            raise LayoutError(f"{run_dir}: binary {qsha[:16]} is not the rung's {rung_sha[:16]}")
    else:
        if receipt.get("start") != f"pair:{tag}":
            raise LayoutError(f"{run_dir}: start {receipt.get('start')!r}, not a load of rung {tag}")
        env = _run_rebind_env(run_dir)
        env_rung = env.get("A6700_REBIND_QEMU") or env.get("LEGACY_RUNG_QEMU")
        if qsha != rung_sha and env_rung != rung_sha and not (receipt.get("layout_rebind") or {}):
            raise LayoutError(f"{run_dir}: binary {qsha[:16]} is not the rung's {rung_sha[:16]} and the run "
                              "has no recorded rebind naming it")
        if env.get("A6700_REBIND_CP_ARGS") or env.get("A6700_REBIND_AP_OPTS"):
            raise LayoutError(f"{run_dir}: the run added options through A6700_REBIND_CP_ARGS/_AP_OPTS; bind "
                              "from a run with the rung's own option set")
    dropped_ap = [t for t in (env.get("A6700_REBIND_DROPPED_OPTS") or "").split(",") if t.strip()]
    dropped_cp = (env.get("A6700_REBIND_DROPPED_CP_ARGS") or "").split()
    dump_args = {side: dump_args_from_command(sides[side]["command"]) for side in ("ap", "cp")}
    layout = {side: dump(qbin, dump_args[side], qbin_sha=qsha) for side in ("ap", "cp")}
    for side in ("ap", "cp"):
        if not layout[side].get("build") or layout[side].get("incomplete") is not False:
            raise LayoutError(f"{side}: the verifying binary's descriptor has no build info or is "
                              "incomplete; rebuild with build_qemu.sh")
    rec = {"schema": SCHEMA, "schema_version": SCHEMA_VERSION, "tag": tag,
           "rung_qemu_sha256": rung_sha, "dropped_ap_opts": dropped_ap, "dropped_cp_args": dropped_cp,
           "dump_args": dump_args, "layout": layout, "machine_identity": machine_identity(layout),
           "verified_by": {"qemu_sha256": qsha, "qbin": str(qbin), "run": str(run_dir),
                           "receipt": str(run_dir / "harness.json"),
                           "mode": "saved-by" if saved_by else "loaded-by",
                           "run_failures": len(receipt.get("failures") or []),
                           "epochs": receipt.get("epochs") or receipt.get("verdict")},
           "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _write_record(rung_dir, rec, force)
    return rec


def sidecar_blockers(receipt: dict, run_dir=None) -> list:
    """Why a saving run's rungs get no layout sidecar (empty = the run is clean): the harness's own
    verdict must be ``pass`` with no failure rows (F-160, F-161)."""
    out = []
    fails = ([f for f in receipt.get("failures") or [] if isinstance(f, str)] if run_dir is None
             else _unsuperseded_failures(Path(run_dir), receipt))
    if receipt.get("verdict") != "pass" and (run_dir is None or not receipt.get("failures") or fails):
        out.append(f"harness verdict {receipt.get('verdict')!r}, not 'pass'")
    if fails:
        out.append(f"{len(fails)} harness failure(s), first: {fails[0][:160]}")
    return out


def bind_saved_rungs(run_dir, *, dump=dump_layout) -> list:
    """Write ``layout-rebind.json`` (saved-by mode) next to every rung the run saved (F-161: what
    ``bind --saved-by-run`` did by hand).  Nothing is written when the run is not clean
    (:func:`sidecar_blockers`), when a record exists already (kept) or when ``bind`` refuses; each
    rung gets one ``{tag, rung, status, reason}`` row (``written``, ``kept``, ``none`` or ``refused``)."""
    run_dir = Path(run_dir)
    receipt = json.loads((run_dir / "harness.json").read_text(encoding="utf-8"))
    snap = receipt.get("pair_snapshot") or {}
    rungs = list(snap.get("rungs") or ([{"tag": (snap.get("saved") or {}).get("tag"), "rung": snap["rung"]}]
                                       if snap.get("rung") else []))
    blockers = sidecar_blockers(receipt, run_dir)
    rows = []
    for item in rungs:
        row = {"tag": item.get("tag"), "rung": item["rung"], "status": "refused", "reason": ""}
        rows.append(row)
        if blockers:
            row["status"] = "none"
            row["reason"] = "run is not clean: " + "; ".join(blockers)
        elif (Path(item["rung"]) / RECORD).exists():
            row["status"], row["reason"] = "kept", f"{RECORD} exists already"
        else:
            try:
                bind(item["rung"], run_dir, dump=dump, saved_by=True)
                row["status"] = "written"
            except (LayoutError, OSError, ValueError, KeyError) as exc:
                row["reason"] = str(exc)[:400]
    return rows


def declare_binary(rung_dir, run_dir, reason: str) -> dict:
    """Append a ``declared_binaries`` entry to an existing record: the binary of ``run_dir`` (which must
    have loaded the rung, reached, no failures) loads this rung with the record's dropped lists.  For a
    binary that cannot dump a layout; the hash is exact, so this is the old ``A6700_REBIND_QEMU``
    declaration recorded once."""
    rung_dir, run_dir = Path(rung_dir), Path(run_dir)
    from tools.research import probe_fence
    try:
        probe_fence.refuse_probe(run_dir, "layout declare")
    except probe_fence.ProbeFenceError as exc:
        raise LayoutError(str(exc)) from None
    rec = read_record(rung_dir)
    if rec is None:
        raise LayoutError(f"no {RECORD} in {rung_dir}; run bind first")
    receipt, _sides, qbin, qsha = _run_machines(run_dir)
    if receipt.get("start") != f"pair:{rec['tag']}":
        raise LayoutError(f"{run_dir}: start {receipt.get('start')!r}, not a load of rung {rec['tag']}")
    if not reason.strip():
        raise LayoutError("declare needs a --reason")
    if declared_entry(rec, qsha) is None:
        rec.setdefault("declared_binaries", []).append(
            {"qemu_sha256": qsha, "qbin": str(qbin), "run": str(run_dir), "reason": reason})
    _write_record(rung_dir, rec, True)
    return rec


def stamp_identity(rung_dir, *, dump=dump_layout, qbin=None) -> dict:
    """Add ``machine_identity`` to an existing record from its recorded layout (no QEMU), and, when
    ``qbin`` is given, ``rung_machine_identity``: the identity of that binary (the rung's own) taken
    with the record's dump arguments."""
    rung_dir = Path(rung_dir)
    rec = read_record(rung_dir)
    if rec is None:
        raise LayoutError(f"no {RECORD} in {rung_dir}")
    rec["machine_identity"] = machine_identity(rec["layout"])
    if qbin:
        layouts = {side: dump(qbin, rec["dump_args"][side]) for side in ("ap", "cp")}
        own = machine_identity(layouts)
        own["qemu_sha256"] = sha256_file(qbin)
        rec["rung_machine_identity"] = own
    _write_record(rung_dir, rec, True)
    return rec


# --- CLI ---------------------------------------------------------------------------------------

def _pair_roots() -> list:
    from project_paths import a6700_store
    roots = [os.environ.get("A6700_PAIR_ROOT"), str(a6700_store() / "cosim"),
             str(ROOT / "artifacts" / "a6700-boot" / "snapshots" / "cosim")]
    return [Path(r).expanduser() for r in roots if r]


def _find_rung(tag: str) -> Optional[Path]:
    for root in _pair_roots():
        if (root / tag / RECORD).is_file():
            return root / tag
    return None


def pinned_tags() -> list:
    """The rungs a new binary is checked against: ``A6700_LAYOUT_PIN`` (comma list) when set, else
    :data:`DEFAULT_PINNED` plus every tag of the store's ``cosim/PINNED`` file (E2: all pinned rungs;
    one without a layout record cannot be checked and is reported, not failed)."""
    env = os.environ.get(PINNED_ENV)
    if env:
        return [t for t in env.split(",") if t]
    tags = list(DEFAULT_PINNED)
    for root in _pair_roots():
        try:
            lines = (root / "PINNED").read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            tag = line.split("#", 1)[0].strip()
            if tag and tag not in tags:
                tags.append(tag)
        break
    return tags


def check_build(qbin) -> int:
    rc = 0
    unchecked = []
    for tag in pinned_tags():
        rung = _find_rung(tag)
        if rung is None:
            unchecked.append(tag)
            continue
        rec = read_record(rung)
        bound, reasons = rung_rebind(rung, rec["rung_qemu_sha256"], qbin)
        if bound:
            print(f"a6700-layout: {qbin} can load rung {tag}: {bound.reason}")
        else:
            rc = 1
            print(f"a6700-layout: LAYOUT DRIFT: {qbin} cannot load pinned rung {tag} through the layout "
                  "identity:")
            for r in reasons[:30]:
                print(f"  - {r}")
    if unchecked:
        print(f"a6700-layout: {len(unchecked)} pinned rung(s) have no {RECORD} (saved before the layout "
              f"descriptor; only their own binary or a declared binary loads them, not checkable here): "
              f"{', '.join(unchecked)}")
    return rc


BIN_IDENTITY = "machine-identity.json"


def record_bin(qbin, *, dump=None) -> dict:
    """Write ``<dir of QBIN>/machine-identity.json`` (a frozen ``bins/<id>/``): the binary hash and, for
    every pinned rung that has a record, the machine identity of QBIN taken with the record's dump
    arguments (or the reason it could not be taken).  Written once; an existing file is kept."""
    dump = dump or dump_layout
    qbin = Path(qbin)
    out_path = qbin.parent / BIN_IDENTITY
    sha = sha256_file(qbin)
    rungs: dict = {}
    commit = None
    for tag in pinned_tags():
        rung = _find_rung(tag)
        if rung is None:
            if tag in DEFAULT_PINNED or os.environ.get(PINNED_ENV):
                rungs[tag] = {"error": f"no {RECORD} for pinned rung {tag}"}
            continue   # a PINNED-file rung saved before the layout descriptor: nothing to record
        rec = read_record(rung)
        try:
            layouts = {side: dump(qbin, rec["dump_args"][side], qbin_sha=sha) for side in ("ap", "cp")}
            mi = machine_identity(layouts)
            commit = commit or mi["source"]["emulators_commit"]
            rungs[tag] = {"machine_identity": mi["sha256"], "sides": mi["sides"],
                          "equals_rung_record": mi["sha256"] == (rec.get("machine_identity") or {}).get("sha256")}
        except (LayoutError, KeyError) as exc:
            rungs[tag] = {"error": str(exc)[:300]}
    doc = {"schema": "a6700-bin-machine-identity", "schema_version": 1, "qemu_sha256": sha,
           "emulators_commit": commit, "pinned_rungs": rungs,
           "created_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    if not out_path.exists():
        tmp = out_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
        tmp.replace(out_path)
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dump", help="print the layout descriptor of QBIN with a rung's dump arguments")
    d.add_argument("qbin")
    d.add_argument("--rung", required=True)
    d.add_argument("--side", choices=("ap", "cp"), default="ap")
    b = sub.add_parser("bind", help="record a rung's layout rebind from a run that loaded it")
    b.add_argument("rung")
    b.add_argument("--run", required=True)
    b.add_argument("--force", action="store_true")
    b.add_argument("--saved-by-run", action="store_true",
                   help="RUN saved the rung (its own binary, no rebind delta) instead of loading it")
    dc = sub.add_parser("declare", help="record that the binary of RUN (which loaded the rung) loads it "
                                        "(a binary without a layout descriptor)")
    dc.add_argument("rung")
    dc.add_argument("--run", required=True)
    dc.add_argument("--reason", required=True)
    ident = sub.add_parser("identity", help="print the machine identity of a rung's record (and of QBIN)")
    ident.add_argument("rung")
    ident.add_argument("--qbin", default=None, help="also dump QBIN with the record's dump arguments")
    ident.add_argument("--stamp", action="store_true",
                       help="write machine_identity (and, with --qbin, rung_machine_identity) into the record")
    c = sub.add_parser("check", help="would QBIN load the rung through the layout identity?")
    c.add_argument("rung")
    c.add_argument("--qbin", default=os.environ.get("QBIN"))
    c.add_argument("--strict-identity", action="store_true", help="only the exact rung binary loads")
    cb = sub.add_parser("check-build", help="check QBIN against the pinned rungs (build_qemu.sh)")
    cb.add_argument("qbin")
    rb = sub.add_parser("record-bin", help="write machine-identity.json beside a frozen binary (build_qemu.sh)")
    rb.add_argument("qbin")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "dump":
            rec = read_record(args.rung)
            if rec is None:
                raise LayoutError(f"no {RECORD} in {args.rung}")
            print(json.dumps(dump_layout(args.qbin, rec["dump_args"][args.side], cache=False), indent=1))
            return 0
        if args.cmd == "bind":
            rec = bind(args.rung, args.run, force=args.force, saved_by=args.saved_by_run)
            print(f"wrote {Path(args.rung) / RECORD}: rung {rec['tag']} binary "
                  f"{rec['rung_qemu_sha256'][:16]}, verified by {rec['verified_by']['qemu_sha256'][:16]} "
                  f"({rec['verified_by']['run']}); dropped AP {len(rec['dropped_ap_opts'])} / CP "
                  f"{len(rec['dropped_cp_args'])} tokens")
            return 0
        if args.cmd == "check":
            rec = read_record(args.rung)
            if rec is None:
                raise LayoutError(f"no {RECORD} in {args.rung}")
            bound, reasons = rung_rebind(args.rung, rec["rung_qemu_sha256"], args.qbin,
                                         strict=True if args.strict_identity else None)
            print(f"{bound.via}: {bound.reason}" if bound else "REFUSED:\n  - " + "\n  - ".join(reasons))
            return 0 if bound else 1
        if args.cmd == "declare":
            rec = declare_binary(args.rung, args.run, args.reason)
            print(f"declared in {Path(args.rung) / RECORD}: {len(rec['declared_binaries'])} binary(ies)")
            return 0
        if args.cmd == "identity":
            rec = stamp_identity(args.rung, qbin=args.qbin) if args.stamp else read_record(args.rung)
            if rec is None:
                raise LayoutError(f"no {RECORD} in {args.rung}")
            out = {"rung": rec["tag"], "rung_qemu_sha256": rec["rung_qemu_sha256"],
                   "verified_by_qemu_sha256": (rec.get("verified_by") or {}).get("qemu_sha256"),
                   "machine_identity": machine_identity(rec["layout"]),
                   "rung_machine_identity": rec.get("rung_machine_identity")}
            if args.qbin and not args.stamp:
                out["qbin_machine_identity"] = machine_identity(
                    {side: dump_layout(args.qbin, rec["dump_args"][side]) for side in ("ap", "cp")})
            print(json.dumps(out, indent=1))
            return 0
        if args.cmd == "record-bin":
            doc = record_bin(args.qbin)
            print(f"a6700-layout: {Path(args.qbin).parent / BIN_IDENTITY}: " + ", ".join(
                f"{t}: {(r.get('machine_identity') or 'no (' + str(r.get('error'))[:60] + ')')[:16]}"
                for t, r in doc["pinned_rungs"].items()))
            return 0
        return check_build(args.qbin)
    except (LayoutError, OSError, KeyError, ValueError) as exc:
        print(f"a6700-layout: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
