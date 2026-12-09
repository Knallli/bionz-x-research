"""Annotation ledger: tracked names, functions, structs and vtable slots for Ghidra (Rec 3).

The ledger is the text source of truth for what the research has established about a
program (``docs/map/annotations/<program>.toml``). Agents stay read-only on the shared
Ghidra projects; ``build`` applies the ledger to a fresh, separate, git-ignored derived
project instead. Python is used because ledger handling is not a hot path (one TOML parse
and one index lookup per address); the Ghidra side is a Java GhidraScript.

Commands (from the repository root)::

    python -m tools.research.annotations check [--strict] [--require-image]
    python -m tools.research.annotations export cp [--out FILE]   # JSON (Ghidra input, tools)
    python -m tools.research.annotations build cp [--run] [--no-index-entries]
    python -m tools.research.annotations status

``check`` validates the schema, name collisions, struct layouts, type references and every
evidence reference (``E####`` must be a record in ``docs/evidence``; ``C####`` an active
claim in ``docs/map/sources``; ``note:E####`` an untracked research note whose record is
still pending, which is a warning, an error with ``--strict``). When the program image is
present it also checks addresses with the ``a6700_refs`` index: function entries must be
function entries or instruction starts, labels and comments must not be mid-instruction,
and each vtable slot's ``impl`` must equal the word in the image. Without the image those
checks are skipped and reported (CI).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from project_paths import PROJECT_ROOT

LEDGER_DIR_REL = Path("docs") / "map" / "annotations"
EVIDENCE_DIR_REL = Path("docs") / "evidence"
SOURCES_DIR_REL = Path("docs") / "map" / "sources"
NOTES_DIR_REL = Path("artifacts") / "a6700-boot" / "analysis" / "notes"
DERIVED_DIR_REL = Path("artifacts") / "ghidra-derived"     # git-ignored (/artifacts)
SCRIPT_DIR_REL = Path("tools") / "research" / "ghidra"
SCRIPT_NAME = "ApplyAnnotations.java"
SCHEMA = 1

EVIDENCE_RE = re.compile(r"^E(\d{4})$")
CLAIM_RE = re.compile(r"^C(\d{4})$")
NOTE_RE = re.compile(r"^note:E(\d{4})$")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(::[A-Za-z_~][A-Za-z0-9_]*)*$")
TYPE_RE = re.compile(r"^(?P<base>[A-Za-z_][A-Za-z0-9_]*)\s*(?P<ptr>\**)\s*(\[(?P<n>0x[0-9A-Fa-f]+|\d+)\])?$")
PROTO_RE = re.compile(r"^(?P<ret>[^()]+?)\s*\((?P<args>[^()]*)\)$")

PRIMS = {"void": 0, "u8": 1, "i8": 1, "bool": 1, "char": 1, "u16": 2, "i16": 2,
         "u32": 4, "i32": 4, "u64": 8, "i64": 8}
ARCH_PTR = {"arm32": 4, "aarch64": 8}
INACTIVE_CLAIMS = ("refuted", "retracted")

KEYS = {
    "top": {"schema", "program", "image", "image_sha256", "base", "language", "arch",
            "description", "function", "struct", "vtable", "label", "comment"},
    "function": {"addr", "name", "create", "thumb", "prototype", "comment", "evidence"},
    "struct": {"name", "size", "comment", "evidence", "field"},
    "field": {"offset", "name", "type", "comment", "evidence"},
    "vtable": {"addr", "class", "struct", "slots", "comment", "evidence", "slot"},
    "slot": {"offset", "name", "impl", "prototype", "comment", "evidence"},
    "label": {"addr", "name", "data", "comment", "evidence"},
    "comment": {"addr", "text", "kind", "evidence"},
}


class LedgerError(ValueError):
    pass


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ evidence catalog

def evidence_ids(root: Path) -> set[str]:
    out = set()
    for path in (root / EVIDENCE_DIR_REL).glob("*.md"):
        m = re.match(r"^(\d{4})[a-z0-9]*-", path.name)
        if m:
            out.add(f"E{m.group(1)}")
    return out


def claim_statuses(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for path in sorted((root / SOURCES_DIR_REL).glob("*.toml")):
        with path.open("rb") as handle:
            data = tomllib.load(handle)
        for claim in data.get("claim", []):
            if isinstance(claim, dict) and "id" in claim:
                out[str(claim["id"])] = str(claim.get("status", ""))
    return out


@dataclass
class Catalog:
    evidence: set[str]
    claims: dict[str, str]
    notes_root: Path | None   # None when the untracked notes tree is absent (CI)

    @classmethod
    def load(cls, root: Path) -> "Catalog":
        notes = root / NOTES_DIR_REL
        return cls(evidence_ids(root), claim_statuses(root), notes if notes.is_dir() else None)


def check_refs(owner: str, refs, cat: Catalog, rep: Report) -> None:
    if not isinstance(refs, list) or not refs:
        rep.errors.append(f"{owner}: needs a non-empty evidence list")
        return
    for ref in refs:
        if not isinstance(ref, str):
            rep.errors.append(f"{owner}: evidence {ref!r} is not a string")
        elif EVIDENCE_RE.match(ref):
            if ref not in cat.evidence:
                rep.errors.append(f"{owner}: {ref} has no record in docs/evidence "
                                  f"(cite note:{ref} while the record is pending)")
        elif CLAIM_RE.match(ref):
            status = cat.claims.get(ref)
            if status is None:
                rep.errors.append(f"{owner}: claim {ref} not found in docs/map/sources")
            elif status in INACTIVE_CLAIMS:
                rep.errors.append(f"{owner}: claim {ref} is {status}; do not cite it")
        elif m := NOTE_RE.match(ref):
            eid = f"E{m.group(1)}"
            if eid in cat.evidence:
                rep.warnings.append(f"{owner}: {ref} now has a record; cite {eid}")
            elif cat.notes_root is not None and not (cat.notes_root / f"e{m.group(1)}").is_dir():
                rep.errors.append(f"{owner}: {ref}: no note directory "
                                  f"{(NOTES_DIR_REL / ('e' + m.group(1))).as_posix()}")
            else:
                rep.warnings.append(f"{ref} is a note without an evidence record (record pending)")
        else:
            rep.errors.append(f"{owner}: malformed evidence reference {ref!r} "
                              "(E####, C#### or note:E####)")


# ------------------------------------------------------------------ types

def parse_type(text: str) -> dict:
    """``u32``, ``VDF_Foo *``, ``u8[0x10]`` -> {base, ptr, count}."""
    m = TYPE_RE.match(str(text).strip())
    if not m:
        raise LedgerError(f"bad type {text!r}")
    n = m.group("n")
    return {"base": m.group("base"), "ptr": len(m.group("ptr")),
            "count": int(n, 0) if n else 0}


def type_size(t: dict, structs: dict[str, int | None], ptr: int) -> int | None:
    if t["ptr"]:
        size = ptr
    elif t["base"] in PRIMS:
        size = PRIMS[t["base"]]
    else:
        size = structs.get(t["base"])
    if size is None:
        return None
    return size * t["count"] if t["count"] else size


def parse_prototype(text: str) -> dict:
    """``u32 name(VDF_Foo * this, u32 v)`` -> {ret, params[{name, type}]} (name ignored)."""
    m = PROTO_RE.match(str(text).strip())
    if not m:
        raise LedgerError(f"bad prototype {text!r}")
    head = m.group("ret").strip().rsplit(None, 1)
    if len(head) != 2:
        raise LedgerError(f"prototype {text!r} needs a return type and a name")
    ret = head[0] + ("*" * (len(head[1]) - len(head[1].lstrip("*"))))
    params = []
    args = m.group("args").strip()
    if args and args != "void":
        for i, part in enumerate(args.split(",")):
            part = part.strip()
            pm = re.match(r"^(.*?)([A-Za-z_][A-Za-z0-9_]*)$", part)
            if not pm or not pm.group(1).strip():
                raise LedgerError(f"prototype {text!r}: parameter {i} needs a type and a name")
            params.append({"name": pm.group(2), "type": parse_type(pm.group(1).strip())})
    return {"ret": parse_type(ret), "params": params}


# ------------------------------------------------------------------ ledger

def ledger_path(root: Path, program: str) -> Path:
    return root / LEDGER_DIR_REL / f"{program}.toml"


def ledger_programs(root: Path) -> list[str]:
    return sorted(p.stem for p in (root / LEDGER_DIR_REL).glob("*.toml"))


def load_ledger(path: Path) -> dict:
    with path.open("rb") as handle:
        return tomllib.load(handle)


def _int(owner: str, value, rep: Report) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        rep.errors.append(f"{owner}: expected a non-negative integer, got {value!r}")
        return None
    return value


def validate(data: dict, cat: Catalog, name: str = "ledger") -> Report:
    """Schema, references, names and layouts; no image access."""
    rep = Report()
    for key in sorted(set(data) - KEYS["top"]):
        rep.errors.append(f"{name}: unknown top-level key {key!r}")
    if data.get("schema") != SCHEMA:
        rep.errors.append(f"{name}: schema must be {SCHEMA}")
    for key in ("program", "image", "base", "language", "arch"):
        if key not in data:
            rep.errors.append(f"{name}: missing {key!r}")
    arch = data.get("arch", "arm32")
    if arch not in ARCH_PTR:
        rep.errors.append(f"{name}: arch must be one of {sorted(ARCH_PTR)}")
        arch = "arm32"
    ptr = ARCH_PTR[arch]

    def keys(kind: str, owner: str, entry) -> bool:
        if not isinstance(entry, dict):
            rep.errors.append(f"{owner}: not a table")
            return False
        for key in sorted(set(entry) - KEYS[kind]):
            rep.errors.append(f"{owner}: unknown key {key!r}")
        return True

    def name_ok(owner: str, value) -> None:
        if not isinstance(value, str) or not NAME_RE.match(value):
            rep.errors.append(f"{owner}: bad name {value!r} (identifier, '::' namespaces)")

    # structs first: their names are the type namespace
    structs: dict[str, int | None] = {}
    for i, st in enumerate(data.get("struct", [])):
        owner = f"{name} struct[{i}]"
        if not keys("struct", owner, st):
            continue
        sname = st.get("name")
        if not isinstance(sname, str) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", sname):
            rep.errors.append(f"{owner}: bad struct name {sname!r}")
            continue
        if sname in structs or sname in PRIMS:
            rep.errors.append(f"{owner}: duplicate or reserved struct name {sname!r}")
        structs[sname] = st.get("size")
    vt_structs = {}
    for i, vt in enumerate(data.get("vtable", [])):
        if isinstance(vt, dict) and isinstance(vt.get("class"), str):
            vname = str(vt.get("struct") or vt["class"].replace("::", "_") + "_vtbl")
            if vname in structs or vname in vt_structs:
                rep.errors.append(f"{name} vtable[{i}]: struct name {vname!r} collides")
            vt_structs[vname] = (vt.get("slots") or 0) * ptr or None
    known = {**structs, **vt_structs}

    def type_ok(owner: str, text) -> dict | None:
        try:
            t = parse_type(text)
        except LedgerError as exc:
            rep.errors.append(f"{owner}: {exc}")
            return None
        if t["base"] not in PRIMS and t["base"] not in known:
            rep.errors.append(f"{owner}: unknown type {t['base']!r}")
            return None
        if t["base"] == "void" and not t["ptr"]:
            rep.errors.append(f"{owner}: void needs a pointer")
        return t

    def proto_ok(owner: str, text) -> None:
        try:
            p = parse_prototype(text)
        except LedgerError as exc:
            rep.errors.append(f"{owner}: {exc}")
            return
        for t in [p["ret"]] + [q["type"] for q in p["params"]]:
            if t["base"] not in PRIMS and t["base"] not in known:
                rep.errors.append(f"{owner}: unknown type {t['base']!r} in prototype")

    for i, st in enumerate(data.get("struct", [])):
        owner = f"{name} struct {st.get('name', i) if isinstance(st, dict) else i}"
        if not isinstance(st, dict):
            continue
        check_refs(owner, st.get("evidence"), cat, rep)
        size = st.get("size")
        if size is not None:
            _int(owner + " size", size, rep)
        spans, names = [], set()
        for j, fl in enumerate(st.get("field", [])):
            fowner = f"{owner} field[{j}]"
            if not keys("field", fowner, fl):
                continue
            off = _int(fowner + " offset", fl.get("offset"), rep)
            fname = fl.get("name")
            if not isinstance(fname, str) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", fname):
                rep.errors.append(f"{fowner}: bad field name {fname!r}")
            elif fname in names:
                rep.errors.append(f"{fowner}: duplicate field name {fname!r}")
            names.add(fname)
            t = type_ok(fowner, fl.get("type"))
            if "evidence" in fl:
                check_refs(fowner, fl["evidence"], cat, rep)
            if off is None or t is None:
                continue
            fsize = type_size(t, known, ptr)
            if fsize is None:
                rep.errors.append(f"{fowner}: size of {fl.get('type')!r} unknown (give the struct a size)")
                continue
            if t["ptr"] == 0 and fsize and off % min(fsize, ptr):
                rep.warnings.append(f"{fowner}: offset {off:#x} is not aligned for {fl.get('type')}")
            if size is not None and isinstance(size, int) and off + fsize > size:
                rep.errors.append(f"{fowner}: {off:#x}+{fsize:#x} exceeds struct size {size:#x}")
            spans.append((off, off + fsize, fname))
        spans.sort()
        for a, b in zip(spans, spans[1:]):
            if b[0] < a[1]:
                rep.errors.append(f"{owner}: fields {a[2]} and {b[2]} overlap at {b[0]:#x}")

    names_at: dict[int, str] = {}
    addr_of: dict[str, int] = {}

    def claim_name(owner: str, addr: int, nm: str) -> None:
        if addr in names_at and names_at[addr] != nm:
            rep.errors.append(f"{owner}: {addr:#x} already named {names_at[addr]!r}")
        if nm in addr_of and addr_of[nm] != addr:
            rep.errors.append(f"{owner}: name {nm!r} already used at {addr_of[nm]:#x}")
        names_at.setdefault(addr, nm)
        addr_of.setdefault(nm, addr)

    for i, fn in enumerate(data.get("function", [])):
        owner = f"{name} function[{i}]"
        if not keys("function", owner, fn):
            continue
        addr = _int(owner + " addr", fn.get("addr"), rep)
        name_ok(owner, fn.get("name"))
        check_refs(f"{owner} {fn.get('name')}", fn.get("evidence"), cat, rep)
        if "prototype" in fn:
            proto_ok(owner, fn["prototype"])
        if addr is not None and isinstance(fn.get("name"), str):
            if addr & 1:
                rep.errors.append(f"{owner}: addr {addr:#x} has the Thumb bit; use thumb = true")
            claim_name(owner, addr, fn["name"])

    for i, vt in enumerate(data.get("vtable", [])):
        owner = f"{name} vtable[{i}]"
        if not keys("vtable", owner, vt):
            continue
        _int(owner + " addr", vt.get("addr"), rep)
        name_ok(owner, vt.get("class"))
        if "struct" in vt and not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", str(vt["struct"])):
            rep.errors.append(f"{owner}: bad struct name {vt['struct']!r}")
        if "slots" in vt:
            _int(owner + " slots", vt["slots"], rep)
        check_refs(owner, vt.get("evidence"), cat, rep)
        seen: set[int] = set()
        for j, sl in enumerate(vt.get("slot", [])):
            sowner = f"{owner} slot[{j}]"
            if not keys("slot", sowner, sl):
                continue
            off = _int(sowner + " offset", sl.get("offset"), rep)
            if off is not None:
                if off % ptr:
                    rep.errors.append(f"{sowner}: offset {off:#x} not a multiple of {ptr}")
                if off in seen:
                    rep.errors.append(f"{sowner}: duplicate offset {off:#x}")
                seen.add(off)
                if vt.get("slots") and off >= vt["slots"] * ptr:
                    rep.errors.append(f"{sowner}: offset {off:#x} beyond {vt['slots']} slots")
            if not isinstance(sl.get("name"), str) or not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", sl["name"]):
                rep.errors.append(f"{sowner}: bad slot name {sl.get('name')!r}")
            if "evidence" in sl:
                check_refs(sowner, sl["evidence"], cat, rep)
            if "prototype" in sl:
                proto_ok(sowner, sl["prototype"])
            impl = sl.get("impl")
            if impl is not None and _int(sowner + " impl", impl, rep) is not None \
                    and isinstance(vt.get("class"), str) and isinstance(sl.get("name"), str):
                if impl & 1:
                    rep.errors.append(f"{sowner}: impl {impl:#x} has the Thumb bit")
                claim_name(sowner, impl, f"{vt['class']}::{sl['name']}")

    for i, lb in enumerate(data.get("label", [])):
        owner = f"{name} label[{i}]"
        if not keys("label", owner, lb):
            continue
        addr = _int(owner + " addr", lb.get("addr"), rep)
        name_ok(owner, lb.get("name"))
        check_refs(owner, lb.get("evidence"), cat, rep)
        if addr is not None and isinstance(lb.get("name"), str):
            claim_name(owner, addr, lb["name"])

    for i, cm in enumerate(data.get("comment", [])):
        owner = f"{name} comment[{i}]"
        if not keys("comment", owner, cm):
            continue
        _int(owner + " addr", cm.get("addr"), rep)
        if not isinstance(cm.get("text"), str) or not cm["text"].strip():
            rep.errors.append(f"{owner}: empty text")
        if cm.get("kind", "pre") not in ("pre", "eol", "plate", "post"):
            rep.errors.append(f"{owner}: kind must be pre, eol, plate or post")
        check_refs(owner, cm.get("evidence"), cat, rep)
    return rep


# ------------------------------------------------------------------ image checks

def resolve_image_path(root: Path, data: dict) -> Path:
    return root / Path(data["image"])


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def image_checks(data: dict, image: Path, rep: Report, name: str) -> None:
    """Address checks against the a6700_refs index (flat ARM32/Thumb images only)."""
    if data.get("image_sha256") and sha256_file(image) != data["image_sha256"]:
        rep.errors.append(f"{name}: {image.name} sha256 differs from image_sha256")
        return
    if data.get("arch") != "arm32":
        rep.notes.append(f"{name}: address checks are implemented for flat arm32 images only")
        return
    from tools.research import a6700_refs as refs   # lazy: capstone and the index
    path, _ = refs.ensure_index(image, data["base"])
    ix = refs.Index.load(path, image)
    checks = {}

    def status(addr: int) -> str:
        if addr not in checks:
            checks[addr] = refs.cmd_check(ix, [addr])["checks"][0]["status"]
        return checks[addr]

    for fn in data.get("function", []):
        st = status(fn["addr"])
        if st not in ("function-entry", "instruction-start"):
            rep.errors.append(f"{name} function {fn['name']} {fn['addr']:#x}: {st}")
    for vt in data.get("vtable", []):
        found = ix.vtable_at(vt["addr"])
        if not found or found["base"] != vt["addr"]:
            rep.errors.append(f"{name} vtable {vt['class']} {vt['addr']:#x}: not a vtable start in the index")
        else:
            if vt.get("slots") and found["count"] != vt["slots"]:
                rep.errors.append(f"{name} vtable {vt['class']}: {vt['slots']} slots, index has {found['count']}")
            if found["class"] and found["class"] != vt["class"]:
                rep.errors.append(f"{name} vtable {vt['addr']:#x}: class {vt['class']!r}, RTTI says {found['class']!r}")
        for sl in vt.get("slot", []):
            word = ix.word(vt["addr"] + sl["offset"])
            if "impl" in sl and (word is None or word & ~1 != sl["impl"]):
                rep.errors.append(f"{name} vtable {vt['class']} +{sl['offset']:#x}: impl "
                                  f"{sl['impl']:#x}, image word {word if word is None else hex(word)}")
    for kind in ("label", "comment"):
        for ent in data.get(kind, []):
            st = status(ent["addr"])
            ok = ("function-entry", "instruction-start", "in-data") if kind == "comment" or ent.get("data") \
                else ("function-entry", "instruction-start")
            if st not in ok:
                rep.errors.append(f"{name} {kind} {ent.get('name', '')} {ent['addr']:#x}: {st}")


def check(root: Path, programs: list[str] | None = None, *, require_image: bool = False) -> Report:
    cat = Catalog.load(root)
    total = Report()
    if cat.notes_root is None:
        total.notes.append("notes tree absent: note:E#### references are not resolved")
    for program in programs or ledger_programs(root):
        path = ledger_path(root, program)
        try:
            data = load_ledger(path)
        except (OSError, tomllib.TOMLDecodeError) as exc:
            total.errors.append(f"{program}: {exc}")
            continue
        rep = validate(data, cat, program)
        if not rep.errors:
            image = resolve_image_path(root, data)
            if image.is_file():
                image_checks(data, image, rep, program)
            elif require_image:
                rep.errors.append(f"{program}: image {data['image']} not present")
            else:
                rep.notes.append(f"{program}: image not present; address checks skipped")
        for k in ("errors", "warnings", "notes"):
            getattr(total, k).extend(getattr(rep, k))
    return total


# ------------------------------------------------------------------ export / build

def export(data: dict, *, index_entries: list[int] | None = None) -> dict:
    """The validated ledger as plain JSON for the Ghidra script and other tools."""
    ptr = ARCH_PTR[data.get("arch", "arm32")]
    out = {"schema": SCHEMA, "program": data["program"], "image": data["image"],
           "image_sha256": data.get("image_sha256", ""), "base": data["base"],
           "language": data["language"], "arch": data.get("arch", "arm32"), "pointer_size": ptr,
           "functions": [], "structs": [], "vtables": [], "labels": [], "comments": []}
    sizes = {st["name"]: st.get("size") for st in data.get("struct", [])}
    for vt in data.get("vtable", []):
        sizes[vt.get("struct") or vt["class"].replace("::", "_") + "_vtbl"] = vt.get("slots", 0) * ptr
    for st in data.get("struct", []):
        size = st.get("size")
        if size is None:
            size = max((f["offset"] + (type_size(parse_type(f["type"]), sizes, ptr) or 0)
                        for f in st.get("field", [])), default=0)
        out["structs"].append({"name": st["name"], "size": size,
                               "comment": st.get("comment", ""),
                               "fields": [{"offset": f["offset"], "name": f["name"],
                                           "type": parse_type(f["type"]),
                                           "comment": f.get("comment", "")}
                                          for f in st.get("field", [])]})
    for fn in data.get("function", []):
        out["functions"].append({"addr": fn["addr"], "name": fn["name"],
                                 "create": bool(fn.get("create", True)),
                                 "thumb": bool(fn.get("thumb", data.get("arch") == "arm32")),
                                 "prototype": parse_prototype(fn["prototype"]) if fn.get("prototype") else None,
                                 "comment": fn.get("comment", ""),
                                 "evidence": fn["evidence"]})
    for vt in data.get("vtable", []):
        sname = vt.get("struct") or vt["class"].replace("::", "_") + "_vtbl"
        out["vtables"].append({"addr": vt["addr"], "class": vt["class"], "struct": sname,
                               "slots": vt.get("slots", 0), "comment": vt.get("comment", ""),
                               "evidence": vt["evidence"],
                               "slot": [{"offset": s["offset"], "name": s["name"],
                                         "impl": s.get("impl"),
                                         "prototype": parse_prototype(s["prototype"]) if s.get("prototype") else None,
                                         "comment": s.get("comment", "")}
                                        for s in vt.get("slot", [])]})
    for lb in data.get("label", []):
        out["labels"].append({"addr": lb["addr"], "name": lb["name"], "data": bool(lb.get("data")),
                              "comment": lb.get("comment", "")})
    for cm in data.get("comment", []):
        out["comments"].append({"addr": cm["addr"], "text": cm["text"],
                                "kind": cm.get("kind", "pre"), "evidence": cm["evidence"]})
    out["index_entries"] = index_entries or []
    return out


def index_entry_points(image: Path, base: int) -> list[int]:
    """Thumb function entries from the a6700_refs index: RTTI vtable slot targets and
    prologue-sweep entries (both are Thumb by construction)."""
    from tools.research import a6700_refs as refs
    path, _ = refs.ensure_index(image, base)
    ix = refs.Index.load(path, image)
    t = ix.t["ENTR"]
    keep = refs.F_VSLOT | refs.F_PROLOGUE
    return sorted(int(t.cols[0][i]) for i in range(t.rows) if t.cols[1][i] & keep)


def ledger_hash(exported: dict, image_sha: str) -> str:
    blob = json.dumps(exported, sort_keys=True).encode() + image_sha.encode()
    return hashlib.sha256(blob).hexdigest()[:12]


def latest_pointer(root: Path, program: str) -> Path:
    return root / DERIVED_DIR_REL / f"{program}.latest.json"


def read_latest(root: Path, program: str) -> dict | None:
    try:
        return json.loads(latest_pointer(root, program).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


RTTI_SCRIPT = "RecoverClassesFromRTTIScript.java"   # shipped with Ghidra (Decompiler feature)


def plan_build(root: Path, program: str, config: dict, **kwargs):
    """plan_build_any, refusing a project directory that already exists."""
    argv, env, record = plan_build_any(root, program, config, **kwargs)
    if Path(record["project_dir"]).exists():
        raise LedgerError(f"derived project already exists: {record['project_dir']} "
                          "(same ledger and image; derived_ghidra ensure handles reruns)")
    return argv, env, record


def plan_build_any(root: Path, program: str, config: dict, *, index_entries: bool = True,
                   max_cpu: int = 0, rtti: bool = True) -> tuple[list[str], dict, dict]:
    """analyzeHeadless argv, environment and the build record; writes nothing."""
    from tools.research import ghidra_mcp
    data = load_ledger(ledger_path(root, program))
    rep = validate(data, Catalog.load(root), program)
    if rep.errors:
        raise LedgerError("ledger does not validate; run annotations check")
    image = resolve_image_path(root, data)
    if not image.is_file():
        raise LedgerError(f"image not present: {data['image']}")
    image_sha = sha256_file(image)
    if data.get("image_sha256") and image_sha != data["image_sha256"]:
        raise LedgerError("image sha256 differs from the ledger")
    entries = index_entry_points(image, data["base"]) if index_entries and data["arch"] == "arm32" else []
    exported = export(data, index_entries=entries)
    digest = ledger_hash(exported, image_sha)
    name = f"{program}-annot-{digest}"
    project_dir = (root / DERIVED_DIR_REL / name).resolve()
    reason = ghidra_mcp.check_project_dir(root, project_dir)
    if reason:
        raise LedgerError(reason)
    analyze = ghidra_mcp.resolve_analyze_headless(config)
    java = ghidra_mcp.resolve_java(config, "")
    if not java:
        raise LedgerError("no Java found")
    ledger_json = project_dir / "ledger.json"
    receipt = project_dir / "apply-receipt.json"
    script_dir = (root / SCRIPT_DIR_REL).resolve()
    argv = [str(analyze), str(project_dir), name, "-import", str(image),
            "-loader", "BinaryLoader", "-loader-baseAddr", hex(data["base"]),
            "-processor", data["language"], "-scriptPath", str(script_dir),
            "-preScript", SCRIPT_NAME, "pre", str(ledger_json), str(receipt)]
    if max_cpu:
        argv += ["-max-cpu", str(max_cpu)]
    if rtti:
        argv += ["-postScript", RTTI_SCRIPT]          # before the ledger: ledger names win
    argv += ["-postScript", SCRIPT_NAME, "post", str(ledger_json), str(receipt)]
    env = dict(os.environ)
    env["JAVA_HOME"] = str(Path(java).parent.parent)
    record = {"program": program, "project_dir": str(project_dir), "project_name": name,
              "gpr": str(project_dir / f"{name}.gpr"), "ledger_hash": digest,
              "image": data["image"], "image_sha256": image_sha,
              "functions": len(exported["functions"]), "index_entries": len(entries),
              "structs": len(exported["structs"]), "vtables": len(exported["vtables"]),
              "rtti_recovery": rtti, "ledger_json": str(ledger_json), "receipt": str(receipt), "_export": exported}
    return argv, env, record


def build(args) -> int:
    from project_paths import host_config
    from tools.research import ghidra_mcp
    root = PROJECT_ROOT
    try:
        argv, env, record = plan_build(root, args.program, host_config(),
                                       index_entries=not args.no_index_entries, max_cpu=args.max_cpu,
                                       rtti=not args.no_rtti)
    except (LedgerError, ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    exported = record.pop("_export")
    print(f"derived project {record['project_name']}: {record['functions']} ledger functions, "
          f"{record['index_entries']} index entries, {record['structs']} structs, "
          f"{record['vtables']} vtables")
    print(ghidra_mcp.display_command(argv))
    if not args.run:
        print("dry-run: nothing executed; add --run to build")
        return 0
    project_dir = Path(record["project_dir"])
    project_dir.mkdir(parents=True)
    Path(record["ledger_json"]).write_text(json.dumps(exported, indent=1), encoding="utf-8")
    t0 = time.monotonic()
    code = ghidra_mcp.run_headless(argv, env)
    record["seconds"] = round(time.monotonic() - t0, 1)
    record["exit"] = code
    record["built_utc"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    try:
        record["apply"] = json.loads(Path(record["receipt"]).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        record["apply"] = None
    (project_dir / "build.json").write_text(json.dumps(record, indent=1), encoding="utf-8")
    if code == 0 and record["apply"] and record["apply"].get("status") == "ok":
        latest_pointer(root, args.program).write_text(json.dumps(record, indent=1), encoding="utf-8")
        print(f"ok in {record['seconds']} s; pointer {latest_pointer(root, args.program)}")
        return 0
    print(f"error: build failed (exit {code}); see {project_dir / 'build.json'}", file=sys.stderr)
    return 1


def status_lines(root: Path) -> list[str]:
    lines = []
    for program in ledger_programs(root):
        rec = read_latest(root, program)
        if rec is None:
            lines.append(f"derived {program}: none built (annotations build {program} --run)")
            continue
        data = load_ledger(ledger_path(root, program))
        entries = len(index_entry_points(resolve_image_path(root, data), data["base"])) \
            if rec.get("index_entries") and resolve_image_path(root, data).is_file() else 0
        try:
            current = ledger_hash(export(data, index_entries=entries), rec["image_sha256"])
        except (LedgerError, KeyError):
            current = "?"
        fresh = "current" if current == rec["ledger_hash"] else f"STALE (ledger now {current})"
        lines.append(f"derived {program}: {rec['project_name']} built {rec.get('built_utc')} "
                     f"in {rec.get('seconds')} s, {fresh}")
    return lines


# ------------------------------------------------------------------ CLI

def _print_report(rep: Report, strict: bool, elapsed: float) -> int:
    for line in rep.errors:
        print(f"error: {line}")
    counts: dict[str, int] = {}
    for line in rep.warnings:
        counts[line] = counts.get(line, 0) + 1
    for line, n in counts.items():
        print(f"{'error' if strict else 'warning'}: {line}" + (f" [{n} entries]" if n > 1 else ""))
    for line in rep.notes:
        print(f"note: {line}")
    bad = len(rep.errors) + (len(rep.warnings) if strict else 0)
    print(f"annotations: {len(rep.errors)} errors, {len(rep.warnings)} warnings ({elapsed:.2f} s)")
    return 1 if bad else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="validate the ledgers (CI)")
    p.add_argument("programs", nargs="*")
    p.add_argument("--strict", action="store_true", help="warnings (note-only evidence) fail")
    p.add_argument("--require-image", action="store_true", help="fail when an image is absent")
    p = sub.add_parser("export", help="ledger as JSON")
    p.add_argument("program")
    p.add_argument("--out", type=Path)
    p = sub.add_parser("build", help="fresh derived Ghidra project from image + ledger")
    p.add_argument("program")
    p.add_argument("--run", action="store_true", help="execute (default: dry run)")
    p.add_argument("--no-index-entries", action="store_true",
                   help="do not seed a6700_refs vtable-slot and prologue entries")
    p.add_argument("--max-cpu", type=int, default=0)
    p.add_argument("--no-rtti", action="store_true",
                   help="skip Ghidra's RecoverClassesFromRTTIScript (run before the ledger)")
    sub.add_parser("status", help="derived projects and whether they match the ledger")
    args = parser.parse_args(argv)
    t0 = time.perf_counter()
    if args.cmd == "check":
        rep = check(PROJECT_ROOT, args.programs or None, require_image=args.require_image)
        return _print_report(rep, args.strict, time.perf_counter() - t0)
    if args.cmd == "export":
        data = load_ledger(ledger_path(PROJECT_ROOT, args.program))
        rep = validate(data, Catalog.load(PROJECT_ROOT), args.program)
        if rep.errors:
            return _print_report(rep, False, time.perf_counter() - t0)
        text = json.dumps(export(data), indent=1)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        else:
            print(text)
        return 0
    if args.cmd == "build":
        return build(args)
    for line in status_lines(PROJECT_ROOT):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
