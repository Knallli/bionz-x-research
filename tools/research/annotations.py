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

# Legacy four-digit ids and seven-digit lane ids (tools/research/record_ids.py).
EVIDENCE_RE = re.compile(r"^E([1-9]\d{6}|\d{4})$")
CLAIM_RE = re.compile(r"^C([1-9]\d{6}|\d{4})$")
NOTE_RE = re.compile(r"^note:E([1-9]\d{6}|\d{4})$")
NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(::[A-Za-z_~][A-Za-z0-9_]*)*$")
TYPE_RE = re.compile(r"^(?P<base>[A-Za-z_][A-Za-z0-9_]*)\s*(?P<ptr>\**)\s*(\[(?P<n>0x[0-9A-Fa-f]+|\d+)\])?$")
PROTO_RE = re.compile(r"^(?P<ret>[^()]+?)\s*\((?P<args>[^()]*)\)$")

PRIMS = {"void": 0, "u8": 1, "i8": 1, "bool": 1, "char": 1, "u16": 2, "i16": 2,
         "u32": 4, "i32": 4, "u64": 8, "i64": 8}
# C and Ghidra spellings accepted for the ledger primitives (F-138).
TYPE_ALIASES = {"uint": "u32", "int": "i32", "unsigned": "u32", "undefined4": "u32",
                "uint32_t": "u32", "int32_t": "i32", "s32": "i32", "uchar": "u8",
                "undefined1": "u8", "byte": "u8", "uint8_t": "u8", "int8_t": "i8", "s8": "i8",
                "ushort": "u16", "short": "i16", "undefined2": "u16", "uint16_t": "u16",
                "int16_t": "i16", "s16": "i16", "ulonglong": "u64", "longlong": "i64",
                "undefined8": "u64", "uint64_t": "u64", "int64_t": "i64", "s64": "i64",
                "undefined": "u8"}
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
    # multi-program ledger: top level {schema, description, program = {<name> = {...}}}
    "multi": {"schema", "description", "program"},
}
PROGRAM_KEY_RE = re.compile(r"^[a-z0-9_]+$")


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
        m = re.match(r"^(?:([1-9]\d{6})(?=-)|(\d{4})[a-z0-9]*)-", path.name)
        if m:
            out.add(f"E{m.group(1) or m.group(2)}")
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
    base = m.group("base")
    return {"base": TYPE_ALIASES.get(base, base), "ptr": len(m.group("ptr")),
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


def is_multi(data: dict) -> bool:
    """A multi-program ledger has ``[program.<name>]`` tables, one per program."""
    return isinstance(data.get("program"), dict)


def programs_in(data: dict, ledger: str) -> list[tuple[str, dict]]:
    """[(qualified name, single-program dict)]: ``cp`` for a single-program ledger,
    ``ap:<name>`` for each ``[program.<name>]`` table of a multi-program one."""
    if not is_multi(data):
        return [(ledger, data)]
    out = []
    for key, table in data["program"].items():
        if isinstance(table, dict):
            out.append((f"{ledger}:{key}", dict(table, schema=data.get("schema"), program=key)))
    return out


def _int(owner: str, value, rep: Report) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        rep.errors.append(f"{owner}: expected a non-negative integer, got {value!r}")
        return None
    return value


def validate(data: dict, cat: Catalog, name: str = "ledger") -> Report:
    """Schema, references, names and layouts; no image access. A multi-program ledger is
    validated per program table (names and structs are per program)."""
    if is_multi(data):
        rep = Report()
        for key in sorted(set(data) - KEYS["multi"]):
            rep.errors.append(f"{name}: unknown top-level key {key!r} (multi-program ledger)")
        if data.get("schema") != SCHEMA:
            rep.errors.append(f"{name}: schema must be {SCHEMA}")
        if not data["program"]:
            rep.errors.append(f"{name}: no [program.<name>] table")
        images: dict[str, str] = {}
        for key, table in data["program"].items():
            if not PROGRAM_KEY_RE.match(key) or not isinstance(table, dict):
                rep.errors.append(f"{name}: bad program table {key!r} (lowercase key, a table)")
                continue
            if "program" in table or "schema" in table:
                rep.errors.append(f"{name}:{key}: 'program' and 'schema' belong at the top level")
                continue
            if isinstance(table.get("image"), str):
                if table["image"] in images:
                    rep.errors.append(f"{name}:{key}: image also used by {images[table['image']]}")
                images[table["image"]] = key
            sub = validate(dict(table, schema=data.get("schema"), program=key), cat, f"{name}:{key}")
            for k in ("errors", "warnings", "notes"):
                getattr(rep, k).extend(getattr(sub, k))
        return rep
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
            rep.errors.append(f"{owner}: unknown type {t['base']!r} (primitives: "
                              f"{', '.join(PRIMS)}; C aliases such as uint/int map to them; "
                              "or a struct/vtable struct of this program)")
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
    if image.read_bytes()[:4] == b"\x7fELF":
        elf_checks(data, image.read_bytes(), rep, name)
        return
    if data.get("arch") != "arm32":
        rep.notes.append(f"{name}: address checks are implemented for flat arm32 and ELF images only")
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
            if kind == "label" and ent.get("data") and st in ("undecodable", "mid-instruction",
                                                                "outside-image"):
                # F-189: a data label names a table or RAM object; the code check does not apply.
                rep.notes.append(f"{name} label {ent.get('name', '')} {ent['addr']:#x}: data label "
                                 f"accepted without a code check (index status {st})")
                continue
            if st not in ok:
                hint = ("; for a data table or RAM object use `add ... label --data`"
                        if kind == "label" and not ent.get("data") else "")
                rep.errors.append(f"{name} {kind} {ent.get('name', '')} {ent['addr']:#x}: {st}{hint}")


# ---- ELF images (AArch64 shared objects and kernel modules)

def _elf_sections(blob: bytes) -> tuple[int, list[dict]]:
    """(e_type, sections) of an ELF64 little-endian file; section dicts carry name, type,
    flags, addr, offset, size, align, link and the raw index."""
    import struct
    if blob[:4] != b"\x7fELF" or blob[4] != 2 or blob[5] != 1:
        raise LedgerError("only ELF64 little-endian images are supported")
    e_type = struct.unpack_from("<H", blob, 16)[0]
    shoff, = struct.unpack_from("<Q", blob, 0x28)
    shentsize, shnum, shstrndx = struct.unpack_from("<HHH", blob, 0x3A)
    secs = []
    for i in range(shnum):
        nm, typ, flags, addr, off, size, link, _info, align, _es = struct.unpack_from(
            "<IIQQQQIIQQ", blob, shoff + i * shentsize)
        secs.append({"index": i, "name_off": nm, "type": typ, "flags": flags, "addr": addr,
                     "offset": off, "size": size, "link": link, "align": align})
    strtab = secs[shstrndx]
    for sec in secs:
        start = strtab["offset"] + sec["name_off"]
        sec["name"] = blob[start:blob.index(b"\0", start)].decode("ascii", "replace")
    return e_type, secs


def _elf_symbols(blob: bytes, secs: list[dict]) -> list[tuple[str, int, int, int]]:
    """(name, value, section index, type) of .symtab, or .dynsym when stripped."""
    import struct
    table = next((s for s in secs if s["type"] == 2), None) or next((s for s in secs if s["type"] == 11), None)
    if table is None:
        return []
    names = secs[table["link"]]
    out = []
    for k in range(table["size"] // 24):
        nm, info, _other, shndx, value, _size = struct.unpack_from("<IBBHQQ", blob, table["offset"] + 24 * k)
        start = names["offset"] + nm
        out.append((blob[start:blob.index(b"\0", start)].decode("ascii", "replace"), value, shndx, info & 0xF))
    return out


def elf_layout(blob: bytes, base: int) -> tuple[list[tuple[int, int, str, bool]], dict[int, int]]:
    """Ghidra addresses of the allocated sections: ([(start, end, name, exec)], {index: start}).

    ET_DYN/ET_EXEC: section address + ``base`` (Ghidra's -loader-imagebase rebases a PIC
    object whose lowest address is 0). ET_REL (kernel module): Ghidra places the SHF_ALLOC
    sections in index order from ``base``, each aligned to its sh_addralign."""
    e_type, secs = _elf_sections(blob)
    spans, starts = [], {}
    cursor = base
    for sec in secs:
        if not sec["flags"] & 0x2 or sec["size"] == 0:          # SHF_ALLOC
            continue
        if e_type == 1:
            align = max(sec["align"], 1)
            cursor = (cursor + align - 1) // align * align
            start = cursor
            cursor += sec["size"]
        else:
            start = base + sec["addr"]
        starts[sec["index"]] = start
        spans.append((start, start + sec["size"], sec["name"], bool(sec["flags"] & 0x4)))
    return spans, starts


def elf_checks(data: dict, blob: bytes, rep: Report, name: str) -> None:
    """Every ledger address lies in an allocated section of the ELF (functions in an
    executable one), and a ledger function whose name is an ELF symbol sits at that
    symbol's Ghidra address (section layout of ``elf_layout``)."""
    try:
        spans, starts = elf_layout(blob, data["base"])
        e_type, secs = _elf_sections(blob)
        symbols = _elf_symbols(blob, secs)
    except (LedgerError, ValueError, IndexError) as exc:
        rep.errors.append(f"{name}: ELF image not readable: {exc}")
        return
    at: dict[str, int] = {}
    for sname, value, shndx, styp in symbols:
        if styp == 2 and shndx in starts:                        # STT_FUNC in a placed section
            at.setdefault(sname, starts[shndx] + value if e_type == 1 else data["base"] + value)

    def section(addr: int):
        return next((s for s in spans if s[0] <= addr < s[1]), None)

    for fn in data.get("function", []):
        sec = section(fn["addr"])
        if sec is None or not sec[3]:
            rep.errors.append(f"{name} function {fn['name']} {fn['addr']:#x}: "
                              f"{'not in an executable section' if sec else 'outside every section'}")
        short = fn["name"].rsplit("::", 1)[-1]
        if short in at and at[short] != fn["addr"]:
            rep.errors.append(f"{name} function {fn['name']} {fn['addr']:#x}: the ELF symbol "
                              f"{short} is at {at[short]:#x}")
    for kind in ("label", "comment"):
        for ent in data.get(kind, []):
            if section(ent["addr"]) is None:
                rep.errors.append(f"{name} {kind} {ent.get('name', '')} {ent['addr']:#x}: outside every section")
    for vt in data.get("vtable", []):
        if section(vt["addr"]) is None:
            rep.errors.append(f"{name} vtable {vt['class']} {vt['addr']:#x}: outside every section")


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
            for qname, pdata in programs_in(data, program):
                image = resolve_image_path(root, pdata)
                if image.is_file():
                    image_checks(pdata, image, rep, qname)
                elif require_image:
                    rep.errors.append(f"{qname}: image {pdata['image']} not present")
                else:
                    rep.notes.append(f"{qname}: image not present; address checks skipped")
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


def export_ledger(data: dict, ledger: str) -> dict:
    """``export`` for a single-program ledger; for a multi-program ledger
    {"schema", "ledger", "programs": [export(program) with "name" = "<ledger>:<key>"]}."""
    if not is_multi(data):
        return export(data)
    return {"schema": SCHEMA, "ledger": ledger,
            "programs": [dict(export(p), name=q) for q, p in programs_in(data, ledger)]}


def ledger_names(root: Path = PROJECT_ROOT) -> dict[str, dict[int, str]]:
    """{qualified program: {addr: ledger name}} over every ledger that validates, from the
    same export as ``annotations export`` (functions, vtable slot impls, vtables, labels).
    Programs are ``cp`` or ``ap:<key>``; a ledger with errors is left out."""
    cat = Catalog.load(root)
    out: dict[str, dict[int, str]] = {}
    for ledger in ledger_programs(root):
        try:
            data = load_ledger(ledger_path(root, ledger))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        if validate(data, cat, ledger).errors:
            continue
        for qname, pdata in programs_in(data, ledger):
            ex = export(pdata)
            names = out.setdefault(qname, {})
            for vt in ex["vtables"]:
                names.setdefault(vt["addr"], f"{vt['class']}::vtable")
                for sl in vt["slot"]:
                    if sl["impl"] is not None:
                        names.setdefault(sl["impl"], f"{vt['class']}::{sl['name']}")
            for fn in ex["functions"]:
                names[fn["addr"]] = fn["name"]
            for lb in ex["labels"]:
                names.setdefault(lb["addr"], lb["name"])
    return out


def name_lookup(program: str = "cp", root: Path = PROJECT_ROOT):
    """A callable addr -> ledger name or None for one program (Thumb bit ignored); cached."""
    names = _NAME_CACHE.get((root, program))
    if names is None:
        names = ledger_names(root).get(program, {})
        _NAME_CACHE[(root, program)] = names
    return lambda addr: names.get(addr & ~1) if addr is not None else None


_NAME_CACHE: dict = {}


def module_name_lookup(root: Path = PROJECT_ROOT):
    """A callable (module file name, offset) -> ledger name or None, for AP run addresses
    mapped as ``<module>+0x<off>`` (``a6700_gate_hits``, ``a6700_trace``). The ledger
    program whose image has that file name supplies the name at ``base + offset`` (shared
    objects: the offset is the ELF VA)."""
    by_module: dict[str, tuple[int, dict[int, str]]] = {}
    names = ledger_names(root)
    for ledger in ledger_programs(root):
        try:
            data = load_ledger(ledger_path(root, ledger))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        for qname, pdata in programs_in(data, ledger):
            if qname in names and isinstance(pdata.get("image"), str):
                by_module[Path(pdata["image"]).name] = (int(pdata.get("base", 0)), names[qname])

    def lookup(module: str, offset: int) -> str | None:
        hit = by_module.get(Path(module).name)
        return hit[1].get((hit[0] + offset) & ~1) if hit else None
    return lookup


def index_entry_points(image: Path, base: int) -> list[int]:
    """Thumb function entries from the a6700_refs index: RTTI vtable slot targets and
    prologue-sweep entries (both are Thumb by construction)."""
    from tools.research import a6700_refs as refs
    path, _ = refs.ensure_index(image, base)
    ix = refs.Index.load(path, image)
    t = ix.t["ENTR"]
    keep = refs.F_VSLOT | refs.F_PROLOGUE
    return sorted(int(t.cols[0][i]) for i in range(t.rows) if t.cols[1][i] & keep)


SPECIAL_RTTI = {"N10__cxxabiv117__class_type_infoE": "class",
                "N10__cxxabiv120__si_class_type_infoE": "si",
                "N10__cxxabiv121__vmi_class_type_infoE": "vmi"}


def rtti_anchors(ix, *, max_bases: int = 64, gap: int = 256, code_entries=None) -> dict:
    """Itanium RTTI anchors for RecoverClassesFromRTTIScript on a raw import.

    ``ix`` is an ``a6700_refs.Index`` (or anything with ``vtables()``, ``word()`` and
    ``name_at()``). The three ``__cxxabiv1`` special vtables are found by their RTTI names;
    a class typeinfo is an object whose first word is a special vtable address point. Base
    typeinfos of ``si``/``vmi`` objects are followed. Returns {"specials": [...],
    "typeinfos": [{addr, raw, kind, words}], "vtables": [{addr, raw}]}; vtable ``addr`` is the
    symbol address (offset-to-top word, address point - 8), one per typeinfo (the lowest).
    The Ghidra side demangles ``_ZTI``/``_ZTV`` + raw (templates included)."""
    specials, point_kind = [], {}
    for vt in ix.vtables():
        kind = SPECIAL_RTTI.get(vt.get("rtti") or "")
        if kind:
            specials.append({"kind": kind, "raw": vt["rtti"], "vtable": vt["base"] - 8,
                             "point": vt["base"], "typeinfo": vt["typeinfo"]})
            point_kind[vt["base"]] = kind
    typeinfos: dict[int, dict] = {}

    def add(t: int) -> bool:
        if t in typeinfos:
            return True
        kind = point_kind.get(ix.word(t) or -1)
        name_ptr = ix.word(t + 4)
        raw = ix.name_at(name_ptr) if kind and name_ptr is not None else None
        if raw is None:
            return False
        words = 2 if kind == "class" else 3
        bases: list[int] = []
        if kind == "si":
            bases = [ix.word(t + 8) or 0]
        elif kind == "vmi":
            n = ix.word(t + 12) or 0
            if not 0 < n <= max_bases:
                return False
            words = 4 + 2 * n
            bases = [ix.word(t + 16 + 8 * i) or 0 for i in range(n)]
        typeinfos[t] = {"addr": t, "raw": raw, "kind": kind, "words": words,
                        "name_addr": name_ptr}
        for b in bases:
            add(b)
        return True

    vtables: dict[int, dict] = {}
    for vt in ix.vtables():
        t = vt.get("typeinfo")
        if not t or vt["base"] in point_kind or not add(t):
            continue
        if t not in vtables or vt["base"] - 8 < vtables[t]["addr"]:
            vtables[t] = {"addr": vt["base"] - 8, "raw": typeinfos[t]["raw"]}
    for sp in specials:
        if sp["typeinfo"]:
            sp["typeinfo_raw"] = ix.name_at(ix.word(sp["typeinfo"] + 4) or 0)
    # Data ranges for a non-executable split: RecoverClassesFromRTTIScript skips every typeinfo
    # inside the execute set, and a raw import is one executable block.
    spans = []
    for t in typeinfos.values():
        spans += [(t["addr"], t["addr"] + 4 * t["words"]),
                  (t["name_addr"], t["name_addr"] + len(t["raw"]) + 1)]
    for vt in ix.vtables():
        if vt.get("typeinfo") in typeinfos or vt["base"] in point_kind:
            spans.append((vt["base"] - 8, vt["base"] + 4 * vt["count"]))
    for sp in specials:
        if sp["typeinfo"]:
            spans.append((sp["typeinfo"], sp["typeinfo"] + 12))
    code = sorted(code_entries) if code_entries is not None else _entries(ix)
    return {"specials": specials, "typeinfos": sorted(typeinfos.values(), key=lambda r: r["addr"]),
            "vtables": sorted(vtables.values(), key=lambda r: r["addr"]),
            "data_ranges": merge_ranges(spans, code, gap)}


def _entries(ix) -> list[int]:
    t = getattr(ix, "t", {}).get("ENTR") if hasattr(ix, "t") else None
    return sorted(int(t.cols[0][i]) for i in range(t.rows)) if t is not None else []


def merge_ranges(spans, code: list[int], gap: int) -> list[list[int]]:
    """Merge [lo, hi) spans whose gap is at most ``gap`` bytes and holds no code entry;
    a span that contains a code entry is dropped (never mark code non-executable)."""
    import bisect
    out: list[list[int]] = []

    def has_code(lo: int, hi: int) -> bool:
        i = bisect.bisect_left(code, lo)
        return i < len(code) and code[i] < hi

    for lo, hi in sorted(spans):
        if has_code(lo, hi):
            continue
        if out and lo <= out[-1][1] + gap and not has_code(out[-1][1], lo):
            out[-1][1] = max(out[-1][1], hi)
        else:
            out.append([lo, hi])
    return out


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


def _ghidra_version(config: dict) -> str:
    props = Path(config.get("ghidra_home") or ".") / "Ghidra" / "application.properties"
    try:
        for line in props.read_text(encoding="utf-8").splitlines():
            if line.startswith("application.version="):
                return line.split("=", 1)[1].strip()
    except OSError:
        pass
    return "unknown"


def base_export(exported: dict) -> dict:
    """The ledger-independent part of an export (index entries, RTTI anchors, program
    identity): the input of the pre-script. Its hash keys the derived base project, so a
    ledger edit never forces a re-import or re-analysis."""
    out = {k: v for k, v in exported.items()
           if k not in ("functions", "structs", "vtables", "labels", "comments")}
    out.update(functions=[], structs=[], vtables=[], labels=[], comments=[])
    return out


def base_key(base: dict, image_sha: str, rtti: bool, ghidra: str, root: Path = PROJECT_ROOT) -> str:
    script = (root / SCRIPT_DIR_REL / SCRIPT_NAME).read_bytes()
    blob = json.dumps({"base": base, "image": image_sha, "rtti": rtti, "ghidra": ghidra,
                       "recipe": BASE_RECIPE}, sort_keys=True).encode()
    return hashlib.sha256(blob + hashlib.sha256(script).digest()).hexdigest()[:12]


BASE_RECIPE = 2   # bump when the import/pre/analysis argv of plan_build_any changes


def plan_build_any(root: Path, program: str, config: dict, *, index_entries: bool = True,
                   max_cpu: int = 0, rtti: bool = True) -> tuple[list[str], dict, dict]:
    """analyzeHeadless argv (full build), environment and the build record; writes nothing.

    The project is keyed by the base (image, index entries, RTTI anchors, ApplyAnnotations
    script, Ghidra version); the ledger is applied on top (``post``) and can be re-applied
    in seconds with ``plan_apply`` when only the ledger changed."""
    from tools.research import ghidra_mcp
    data = load_ledger(ledger_path(root, program))
    if is_multi(data):
        raise LedgerError(f"{program} is a multi-program ledger; derived builds apply "
                          "single-program ledgers (cp) only")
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
    if rtti and index_entries and data["arch"] == "arm32":
        from tools.research import a6700_refs as refs
        ix = refs.Index.load(refs.ensure_index(image, data["base"])[0], image)
        exported["rtti"] = rtti_anchors(ix)
    base = base_export(exported)
    digest = ledger_hash(exported, image_sha)
    bkey = base_key(base, image_sha, rtti, _ghidra_version(config), root)
    name = f"{program}-annot-{bkey}"
    project_dir = (root / DERIVED_DIR_REL / name).resolve()
    reason = ghidra_mcp.check_project_dir(root, project_dir)
    if reason:
        raise LedgerError(reason)
    analyze = ghidra_mcp.resolve_analyze_headless(config)
    java = ghidra_mcp.resolve_java(config, "")
    if not java:
        raise LedgerError("no Java found")
    base_json = project_dir / "base.json"
    ledger_json = project_dir / "ledger.json"
    applied_json = project_dir / "applied.json"
    receipt = project_dir / "apply-receipt.json"
    # A snapshot of the script for this build: the pre and post phases compile it separately,
    # and an edit of the tracked script during a 10-minute build broke the post phase.
    script_dir = project_dir / "scripts"
    argv = [str(analyze), str(project_dir), name, "-import", str(image),
            "-loader", "BinaryLoader", "-loader-baseAddr", hex(data["base"]),
            "-processor", data["language"], "-scriptPath", str(script_dir),
            "-preScript", SCRIPT_NAME, "pre", str(base_json), str(receipt)]
    if max_cpu:
        argv += ["-max-cpu", str(max_cpu)]
    if rtti:
        argv += ["-postScript", RTTI_SCRIPT]          # before the ledger: ledger names win
    argv += ["-postScript", SCRIPT_NAME, "post", str(ledger_json), str(receipt)]
    env = dict(os.environ)
    env["JAVA_HOME"] = str(Path(java).parent.parent)
    record = {"program": program, "project_dir": str(project_dir), "project_name": name,
              "gpr": str(project_dir / f"{name}.gpr"), "ledger_hash": digest, "base_key": bkey,
              "image": data["image"], "image_sha256": image_sha, "program_name": image.name,
              "functions": len(exported["functions"]), "index_entries": len(entries),
              "structs": len(exported["structs"]), "vtables": len(exported["vtables"]),
              "rtti_recovery": rtti, "rtti_anchors": {k: len(v) for k, v in exported.get("rtti", {}).items()},
              "script_dir": str(script_dir), "base_json": str(base_json), "ledger_json": str(ledger_json),
              "applied_json": str(applied_json), "receipt": str(receipt),
              "_export": exported, "_base": base}
    return argv, env, record


def plan_apply(record: dict, config: dict) -> list[str]:
    """analyzeHeadless argv that re-applies ``ledger.json`` onto an existing derived project
    (no import, no analysis): the ``apply`` phase removes what ``applied.json`` (the ledger
    applied last) has and the new ledger lacks, then applies the new ledger."""
    from tools.research import ghidra_mcp
    analyze = ghidra_mcp.resolve_analyze_headless(config)
    return [str(analyze), record["project_dir"], record["project_name"],
            "-process", record["program_name"], "-noanalysis",
            "-scriptPath", str((PROJECT_ROOT / SCRIPT_DIR_REL).resolve()),
            "-postScript", SCRIPT_NAME, "apply", record["ledger_json"], record["receipt"],
            record["applied_json"]]


def write_inputs(record: dict, exported: dict, base: dict | None = None) -> None:
    """ledger.json (and base.json for a full build) of a planned build or apply."""
    if base is not None:
        Path(record["base_json"]).write_text(json.dumps(base, indent=1), encoding="utf-8")
        scripts = Path(record["script_dir"])
        scripts.mkdir(parents=True, exist_ok=True)
        (scripts / SCRIPT_NAME).write_bytes((PROJECT_ROOT / SCRIPT_DIR_REL / SCRIPT_NAME).read_bytes())
    Path(record["ledger_json"]).write_text(json.dumps(exported, indent=1), encoding="utf-8")


# ------------------------------------------------------------------ the loop: apply, drift, add
#
# confirm -> `annotations add` (validated ledger entry) -> applied LIVE on the derived server
# (port 8093; its 127.0.0.1 backend runs ApplyAnnotations "apply" and saves) or, with no server,
# by a headless incremental apply -> the next agent reads typed C on 8093. A full rebuild runs
# only when the base (image, index entries, RTTI anchors, script, Ghidra version) changes.

LIVE_TIMEOUT = 300


def project_locked(project_dir: Path) -> bool:
    """True when a running Ghidra holds the derived project's lock. A lock file left by a
    killed server is stale: it is removed (derived output only) and False returned. On
    Windows removal fails while the owning JVM has the file open; on POSIX the JVM's fcntl
    lock is tested first."""
    for lock in Path(project_dir).glob("*.lock"):
        companion = lock.with_name(lock.name + "~")
        if os.name != "nt":
            import fcntl
            try:
                with lock.open("a") as handle:
                    fcntl.lockf(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.lockf(handle, fcntl.LOCK_UN)
            except OSError:
                return True
        try:
            lock.unlink()
            companion.unlink(missing_ok=True)
        except OSError:
            return True
    return False


def _backend() -> str:
    from tools.research import ghidra_mcp
    return f"http://127.0.0.1:{ghidra_mcp.guard_backend_port(ghidra_mcp.DERIVED_PORT)}"


def served_latest(root: Path, program: str) -> dict | None:
    """The latest derived record when the derived server serves exactly that project."""
    from tools.research import ghidra_mcp
    latest = read_latest(root, program)
    info = ghidra_mcp.instance_info(ghidra_mcp.DERIVED_PORT)
    if latest and info and info.get("project") == latest["project_name"]:
        return latest
    return None


def _http(method: str, path: str, body: dict | None = None, timeout: float = LIVE_TIMEOUT) -> dict:
    import urllib.request
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(_backend() + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read().decode("utf-8", errors="replace")
    try:
        return json.loads(text)
    except ValueError:
        return {"text": text}


def run_live(record: dict, phase: str, args: list[str], save: bool) -> dict:
    """Run ApplyAnnotations <phase> in the derived server's backend; save when asked."""
    script = str((PROJECT_ROOT / SCRIPT_DIR_REL / SCRIPT_NAME).resolve())
    if any(" " in a for a in [script] + args):
        raise LedgerError("live apply needs paths without spaces (the server splits script args)")
    res = _http("POST", f"/run_ghidra_script?program={record['program_name']}",
                {"script_name": script, "args": " ".join([phase] + args),
                 "timeout_seconds": LIVE_TIMEOUT, "capture_output": True})
    if save:
        res["save"] = _http("GET", f"/save_program?program={record['program_name']}")
    return res


def _receipt(path: str) -> dict | None:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def apply_ledger(root: Path, program: str, config: dict, *, live: bool = True, log=print) -> dict:
    """Re-apply the ledger onto the latest derived project (live when served, else headless).

    Returns {"mode", "seconds", "receipt", "record"}; raises LedgerError when the base is stale
    (then `derived_ghidra ensure` rebuilds)."""
    from tools.research import ghidra_mcp
    latest = read_latest(root, program)
    _argv, _env, record = plan_build_any(root, program, config,
                                         rtti=(latest or {}).get("rtti_recovery", True))
    exported = record.pop("_export")
    record.pop("_base")
    if latest is None or latest.get("base_key") != record["base_key"] or not Path(latest["gpr"]).is_file():
        raise LedgerError(f"derived {program} base is missing or stale: "
                          "python -m tools.research.derived_ghidra ensure (full build)")
    record = dict(latest, ledger_hash=record["ledger_hash"], functions=record["functions"],
                  structs=record["structs"], vtables=record["vtables"])
    write_inputs(record, exported)
    t0 = time.monotonic()
    served = served_latest(root, program) if live else None
    if served:
        out = run_live(record, "apply", [record["ledger_json"], record["receipt"], record["applied_json"]], True)
        mode = "live"
    else:
        if project_locked(Path(record["project_dir"])):
            raise LedgerError(f"{record['project_dir']} is locked by a Ghidra that is not the derived "
                              f"server on {ghidra_mcp.DERIVED_PORT}; stop it and re-run")
        env = dict(os.environ)
        java = ghidra_mcp.resolve_java(config, "")
        if java:
            env["JAVA_HOME"] = str(Path(java).parent.parent)
        code = ghidra_mcp.run_headless(plan_apply(record, config), env, echo=False)
        out = {"exit": code}
        mode = "headless"
    seconds = round(time.monotonic() - t0, 2)
    receipt = _receipt(record["receipt"])
    if not receipt or receipt.get("status") != "ok" or receipt.get("failures"):
        raise LedgerError(f"{mode} apply failed ({out}); receipt {record['receipt']}")
    Path(record["applied_json"]).write_text(json.dumps(exported, indent=1), encoding="utf-8")
    record.update(applied_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), apply=receipt,
                  apply_mode=mode, apply_seconds=seconds)
    latest_pointer(root, program).write_text(json.dumps(record, indent=1), encoding="utf-8")
    log(f"{program}: ledger applied {mode} in {seconds} s onto {record['project_name']}")
    return {"mode": mode, "seconds": seconds, "receipt": receipt, "record": record}


# AP ledger programs and the derived project that holds them (derived_ghidra targets).
# A program the target build did not import (libosal_uipc.so is not an appfw input) is
# imported once into that project (ELF loader, same image base) and recorded in its pointer.
# ``appfw`` is the target's own import (appFw.so), so it is processed in place (F-183).
AP_DERIVED = {"libosal_uipc": "appfw", "osal_uipc": "kmods", "appfw": "appfw"}


def plan_ap_apply(root: Path, target: str, record: dict, data: dict, config: dict,
                  *, imported: bool) -> tuple[list[str], dict]:
    """analyzeHeadless argv applying one AP program's ledger onto a derived target project:
    ``-process`` (recursive) when the program is in the project, else ``-import`` (with
    analysis, then the apply). Returns (argv, file paths)."""
    from tools.research import ghidra_mcp
    key = target.partition(":")[2]
    project_dir = Path(record["project_dir"])
    files = {k: str(project_dir / f"ap-{key}.{k}.json") for k in ("ledger", "receipt", "applied")}
    image = resolve_image_path(root, data)
    argv = [str(ghidra_mcp.resolve_analyze_headless(config)), str(project_dir), record["project_name"]]
    if imported:
        argv += ["-process", image.name, "-recursive", "-noanalysis"]
    else:
        argv += ["-import", str(image), "-loader", "ElfLoader",
                 "-loader-imagebase", f"{data['base']:x}"]
    argv += ["-scriptPath", str((PROJECT_ROOT / SCRIPT_DIR_REL).resolve()),
             "-postScript", SCRIPT_NAME, "apply", files["ledger"], files["receipt"], files["applied"]]
    return argv, files


def apply_ap(root: Path, target: str, config: dict, *, log=print) -> dict:
    """Apply one ``ap:<program>`` ledger program onto its derived target project (headless;
    the derived server on 8093 serves cp only). Raises LedgerError when the target project
    is missing or locked."""
    from tools.research import derived_ghidra, ghidra_mcp
    key = target.partition(":")[2]
    if key not in AP_DERIVED:
        raise LedgerError(f"{target} has no derived project mapping (AP_DERIVED)")
    data = dict(programs_in(load_ledger(ledger_path(root, "ap")), "ap")).get(target)
    if data is None:
        raise LedgerError(f"no program {target}")
    tname = AP_DERIVED[key]
    record = derived_ghidra.read_pointer(root, tname)
    if not record or not Path(record.get("gpr", "")).is_file():
        raise LedgerError(f"derived {tname} project missing: python -m tools.research.derived_ghidra "
                          f"ensure --targets {tname}")
    if project_locked(Path(record["project_dir"])):
        raise LedgerError(f"{record['project_dir']} is locked by a running Ghidra; stop it and re-run")
    image = resolve_image_path(root, data)
    imported = key != "libosal_uipc" or key in record.get("ap_imported", [])
    argv, files = plan_ap_apply(root, target, record, data, config, imported=imported)
    exported = export(data)
    Path(files["ledger"]).write_text(json.dumps(exported, indent=1), encoding="utf-8")
    Path(files["receipt"]).unlink(missing_ok=True)
    env = dict(os.environ)
    java = ghidra_mcp.resolve_java(config, "")
    if java:
        env["JAVA_HOME"] = str(Path(java).parent.parent)
    t0 = time.monotonic()
    code = ghidra_mcp.run_headless(argv, env, echo=False)
    seconds = round(time.monotonic() - t0, 2)
    receipt = _receipt(files["receipt"])
    if not receipt or receipt.get("status") != "ok" or receipt.get("failures"):
        raise LedgerError(f"{target} apply onto {record['project_name']} failed (exit {code}); "
                          f"receipt {files['receipt']}")
    Path(files["applied"]).write_text(json.dumps(exported, indent=1), encoding="utf-8")
    if not imported:
        record.setdefault("ap_imported", []).append(key)
    record.setdefault("ap_applied", {})[key] = {
        "image": image.name, "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "seconds": seconds, "functions": len(exported["functions"])}
    derived_ghidra.pointer(root, tname).write_text(json.dumps(record, indent=1), encoding="utf-8")
    log(f"{target}: ledger applied headless in {seconds} s onto {record['project_name']}")
    return {"seconds": seconds, "receipt": receipt, "record": record}


def drift(root: Path, program: str, config: dict) -> dict:
    """Ledger entries whose name, struct field, slot, label or comment differs in the latest
    derived project (live through the server, else a read-only headless run)."""
    from tools.research import ghidra_mcp
    latest = read_latest(root, program)
    if latest is None:
        raise LedgerError(f"no derived {program} project: derived_ghidra ensure")
    data = load_ledger(ledger_path(root, program))
    exported = export(data)
    project_dir = Path(latest["project_dir"])
    ledger_json = project_dir / "drift-ledger.json"
    report = project_dir / "drift-report.json"
    ledger_json.write_text(json.dumps(exported, indent=1), encoding="utf-8")
    report.unlink(missing_ok=True)
    t0 = time.monotonic()
    if served_latest(root, program):
        run_live(latest, "drift", [str(ledger_json), str(report)], False)
        mode = "live"
    else:
        analyze = ghidra_mcp.resolve_analyze_headless(config)
        argv = [str(analyze), latest["project_dir"], latest["project_name"], "-process",
                latest.get("program_name", Path(latest["image"]).name), "-noanalysis", "-readOnly",
                "-scriptPath", str((root / SCRIPT_DIR_REL).resolve()),
                "-postScript", SCRIPT_NAME, "drift", str(ledger_json), str(report)]
        env = dict(os.environ)
        java = ghidra_mcp.resolve_java(config, "")
        if java:
            env["JAVA_HOME"] = str(Path(java).parent.parent)
        ghidra_mcp.run_headless(argv, env, echo=False)
        mode = "headless"
    rec = _receipt(str(report))
    if rec is None:
        raise LedgerError(f"drift produced no report ({report})")
    return {"mode": mode, "seconds": round(time.monotonic() - t0, 2), "drift": rec.get("drift", []),
            "project": latest["project_name"]}


# ---- `annotations add`: one validated entry into the ledger text

def _toml_value(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return f"0x{v:X}" if v >= 10 else str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_toml_value(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)


def _table_text(header: str, fields: dict) -> str:
    body = "".join(f"{k} = {_toml_value(v)}\n" for k, v in fields.items() if v not in (None, ""))
    return f"\n[[{header}]]\n{body}"


def _block_end(lines: list[str], header: str, sub: str, key: str, value) -> int:
    """Line index after the ``[[header]]`` block whose own ``key`` equals ``value`` (its
    ``[[sub]]`` children included, trailing blank lines excluded), or -1."""
    for i, ln in enumerate(lines):
        if ln.strip() != f"[[{header}]]":
            continue
        own = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("[")), len(lines))
        hit = False
        for ln2 in lines[i + 1:own]:
            m = re.match(rf"^{key}\s*=\s*([^#]+)", ln2)
            if m:
                raw = m.group(1).strip().strip('"')
                try:
                    hit = int(raw, 0) == value if isinstance(value, int) else raw == value
                except ValueError:
                    hit = False
        if not hit:
            continue
        j = own
        while j < len(lines) and (not lines[j].startswith("[") or lines[j].strip() == f"[[{sub}]]"):
            j += 1
        while j > i + 1 and not lines[j - 1].strip():
            j -= 1
        return j
    return -1


def add_entry(root: Path, target: str, kind: str, fields: dict, *, replace: bool = False) -> Path:
    """Insert one entry (function, label, comment, slot, field) into the ledger text and
    validate the whole ledger (with image checks when the image is present). On an error
    the file is restored and LedgerError lists the errors."""
    ledger, _, key = target.partition(":")
    path = ledger_path(root, ledger)
    original = path.read_text(encoding="utf-8")
    prefix = f"program.{key}." if key else ""
    lines = original.splitlines()
    if kind in ("function", "label", "comment"):
        data = load_ledger(path)
        pdata = dict(programs_in(data, ledger)).get(target)
        if pdata is None:
            raise LedgerError(f"no program {target}")
        clash = [e for e in pdata.get(kind, []) if kind != "comment" and e.get("addr") == fields["addr"]]
        if kind != "comment" and not clash:
            # F-134: a name at this address under the other kind or as a vtable slot impl
            other = [f"{k} {e.get('name')}" for k in ("function", "label") if k != kind
                     for e in pdata.get(k, []) if e.get("addr") == fields["addr"]]
            other += [f"slot impl {s.get('name')} (vtable {vt['addr']:#x}+{s['offset']:#x})"
                      for vt in pdata.get("vtable", []) for s in vt.get("slot", [])
                      if s.get("impl") == fields["addr"]]
            if other:
                print(f"note: {target} already names {fields['addr']:#x}: {'; '.join(other)}")
        if clash and not replace:
            raise LedgerError(f"{target} already has a {kind} at {fields['addr']:#x} "
                              f"({clash[0].get('name')}); pass --replace to rename it")
        if clash:
            end = _block_end(lines, prefix + kind, "\0", "addr", fields["addr"])
            start = max(i for i in range(end) if lines[i].strip() == f"[[{prefix + kind}]]")
            del lines[start:end]
            while start < len(lines) and start > 0 and not lines[start - 1].strip() and not lines[start].strip():
                del lines[start]
        text = "\n".join(lines).rstrip("\n") + "\n" + _table_text(prefix + kind, fields)
    elif kind == "slot":
        vt = fields.pop("vtable")
        end = _block_end(lines, prefix + "vtable", prefix + "vtable.slot", "addr", vt)
        if end < 0:
            raise LedgerError(f"no [[vtable]] with addr {vt:#x} in {target}; add the vtable by hand first")
        lines[end:end] = _table_text(prefix + "vtable.slot", fields).rstrip("\n").split("\n")
        text = "\n".join(lines) + "\n"
    elif kind == "field":
        st = fields.pop("struct")
        end = _block_end(lines, prefix + "struct", prefix + "struct.field", "name", st)
        if end < 0:
            raise LedgerError(f"no [[struct]] named {st} in {target}; add the struct by hand first")
        lines[end:end] = _table_text(prefix + "struct.field", fields).rstrip("\n").split("\n")
        text = "\n".join(lines) + "\n"
    else:
        raise LedgerError(f"unknown kind {kind}")
    path.write_text(text, encoding="utf-8", newline="\n")
    try:
        rep = check(root, [ledger])
    except Exception:
        path.write_text(original, encoding="utf-8", newline="\n")
        raise
    if rep.errors:
        path.write_text(original, encoding="utf-8", newline="\n")
        raise LedgerError("entry rejected, ledger restored:\n  " + "\n  ".join(rep.errors))
    return path


def add_fields(args) -> dict:
    ev = [e.strip() for e in args.evidence.split(",") if e.strip()]
    if args.kind in ("function", "label"):
        if args.addr is None or not args.name:
            raise LedgerError(f"{args.kind} needs --addr and --name")
        f = {"addr": args.addr, "name": args.name}
        if args.kind == "function" and args.prototype:
            f["prototype"] = args.prototype
        if args.kind == "label" and args.data:
            f["data"] = True
        return dict(f, comment=args.comment, evidence=ev)
    if args.kind == "comment":
        if args.addr is None or not args.comment:
            raise LedgerError("comment needs --addr and --comment")
        return {"addr": args.addr, "text": args.comment, "kind": args.comment_kind, "evidence": ev}
    if args.kind == "slot":
        if args.vtable is None or args.offset is None or not args.name:
            raise LedgerError("slot needs --vtable, --offset and --name")
        return {"vtable": args.vtable, "offset": args.offset, "name": args.name, "impl": args.impl,
                "prototype": args.prototype, "comment": args.comment, "evidence": ev}
    if not args.struct or args.offset is None or not args.name or not args.type:
        raise LedgerError("field needs --struct, --offset, --name and --type")
    return {"struct": args.struct, "offset": args.offset, "name": args.name, "type": args.type,
            "comment": args.comment, "evidence": ev}


def loop_command(args) -> int:
    from project_paths import host_config
    try:
        if args.cmd == "add":
            t0 = time.monotonic()
            path = add_entry(PROJECT_ROOT, args.target, args.kind, add_fields(args), replace=args.replace)
            print(f"added {args.kind} to {path.relative_to(PROJECT_ROOT).as_posix()} "
                  f"(validated in {time.monotonic() - t0:.2f} s)")
            ledger = args.target.partition(":")[0]
            if args.no_apply:
                return 0
            if is_multi(load_ledger(path)):
                if args.target.partition(":")[2] not in AP_DERIVED:
                    print(f"note: {args.target} has no derived project; ledger only")
                    return 0
                apply_ap(PROJECT_ROOT, args.target, host_config())
                print(f"total {time.monotonic() - t0:.2f} s")
                return 0
            if read_latest(PROJECT_ROOT, ledger) is None:
                print("note: no derived project yet; derived_ghidra ensure builds and applies it")
                return 0
            res = apply_ledger(PROJECT_ROOT, ledger, host_config())
            print(f"total {time.monotonic() - t0:.2f} s")
            return 0 if res else 1
        if args.cmd == "apply" and args.program.partition(":")[0] == "ap":
            targets = [args.program] if ":" in args.program else [f"ap:{k}" for k in AP_DERIVED]
            for t in targets:
                apply_ap(PROJECT_ROOT, t, host_config())
            return 0
        if args.cmd == "apply":
            apply_ledger(PROJECT_ROOT, args.program, host_config(), live=not args.headless)
            return 0
        res = drift(PROJECT_ROOT, args.program, host_config())
        for d in res["drift"]:
            print(f"drift {d['what']}: {d['detail']}")
        print(f"{len(res['drift'])} differences ({res['mode']}, {res['seconds']} s, {res['project']})")
        return 1 if res["drift"] else 0
    except (LedgerError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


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
    base = record.pop("_base")
    print(f"derived project {record['project_name']}: {record['functions']} ledger functions, "
          f"{record['index_entries']} index entries, {record['structs']} structs, "
          f"{record['vtables']} vtables")
    print(ghidra_mcp.display_command(argv))
    if not args.run:
        print("dry-run: nothing executed; add --run to build")
        return 0
    project_dir = Path(record["project_dir"])
    project_dir.mkdir(parents=True)
    write_inputs(record, exported, base)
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
        Path(record["applied_json"]).write_text(json.dumps(exported, indent=1), encoding="utf-8")
        latest_pointer(root, args.program).write_text(json.dumps(record, indent=1), encoding="utf-8")
        print(f"ok in {record['seconds']} s; pointer {latest_pointer(root, args.program)}")
        return 0
    print(f"error: build failed (exit {code}); see {project_dir / 'build.json'}", file=sys.stderr)
    return 1


def status_lines(root: Path) -> list[str]:
    lines = []
    for program in ledger_programs(root):
        if is_multi(load_ledger(ledger_path(root, program))):
            lines.append(f"ledger {program}: multi-program (check and export only)")
            continue
        rec = read_latest(root, program)
        if rec is None:
            lines.append(f"derived {program}: none built (annotations build {program} --run)")
            continue
        try:
            from project_paths import host_config
            current = plan_build_any(root, program, host_config(),
                                     index_entries=bool(rec.get("index_entries")),
                                     rtti=rec.get("rtti_recovery", True))[2]["ledger_hash"]
        except (LedgerError, ValueError, OSError):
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
    p = sub.add_parser("export", help="ledger as JSON (<ledger> or <ledger>:<program>)")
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
    p = sub.add_parser("apply", help="re-apply the ledger onto the latest derived project "
                       "(live on the 8093 server, else headless; seconds, no re-analysis); "
                       "ap or ap:<program> applies onto the derived appfw/kmods projects")
    p.add_argument("program", nargs="?", default="cp")
    p.add_argument("--headless", action="store_true", help="never use the live server")
    p = sub.add_parser("drift", help="ledger entries that differ in the latest derived project")
    p.add_argument("program", nargs="?", default="cp")
    p = sub.add_parser("add", help="add one validated entry to a ledger and apply it")
    p.add_argument("target", help="ledger or ledger:program (cp, ap:osal_uipc)")
    p.add_argument("kind", choices=("function", "label", "comment", "slot", "field"))
    p.add_argument("--addr", type=lambda v: int(v, 0), help="function/label/comment address")
    p.add_argument("--name")
    p.add_argument("--evidence", required=True, help="comma-separated E####, C#### or note:E####")
    p.add_argument("--prototype")
    p.add_argument("--comment", help="entry comment (comment kind: the text)")
    p.add_argument("--kind", dest="comment_kind", choices=("pre", "eol", "plate", "post"))
    p.add_argument("--data", action="store_true", help="label: a data label")
    p.add_argument("--vtable", type=lambda v: int(v, 0), help="slot: the vtable addr")
    p.add_argument("--impl", type=lambda v: int(v, 0), help="slot: implementation address")
    p.add_argument("--struct", help="field: the struct name")
    p.add_argument("--offset", type=lambda v: int(v, 0), help="slot/field offset")
    p.add_argument("--type", help="field type (u32, Foo *, u8[0x10])")
    p.add_argument("--replace", action="store_true", help="replace the entry at --addr")
    p.add_argument("--no-apply", action="store_true", help="only write and validate the ledger")
    args = parser.parse_args(argv)
    t0 = time.perf_counter()
    if args.cmd == "check":
        rep = check(PROJECT_ROOT, args.programs or None, require_image=args.require_image)
        return _print_report(rep, args.strict, time.perf_counter() - t0)
    if args.cmd == "export":
        ledger, _, key = args.program.partition(":")
        data = load_ledger(ledger_path(PROJECT_ROOT, ledger))
        rep = validate(data, Catalog.load(PROJECT_ROOT), ledger)
        if rep.errors:
            return _print_report(rep, False, time.perf_counter() - t0)
        if key:
            match = [p for q, p in programs_in(data, ledger) if q == args.program]
            if not match:
                print(f"error: no program {args.program}", file=sys.stderr)
                return 2
            text = json.dumps(export(match[0]), indent=1)
        else:
            text = json.dumps(export_ledger(data, ledger), indent=1)
        if args.out:
            args.out.write_text(text, encoding="utf-8")
        else:
            print(text)
        return 0
    if args.cmd == "build":
        return build(args)
    if args.cmd in ("apply", "drift", "add"):
        try:
            return loop_command(args)
        except ModuleNotFoundError as exc:  # F-178: capstone/elftools live in the repository venv only
            if exc.name not in ("capstone", "elftools"):
                raise
            print(f"annotations: {exc} in {sys.executable}; use the repository venv "
                  "(./venv/Scripts/python.exe on Windows, the WSL venv python in WSL)", file=sys.stderr)
            return 2
    for line in status_lines(PROJECT_ROOT):
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
