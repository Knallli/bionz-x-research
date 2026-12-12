"""Knowledge map: subject-indexed summaries of evidence records (stdlib only).

Hand-curated sources live in ``docs/map/sources/<area>.toml``. Each source
declares entities (functions, addresses, devices, modules, problems), claims
about them with an explicit status and evidence references, the current
frontier, hazards, and known documentation drift. This tool validates the
sources against ``docs/evidence/`` and renders:

* ``docs/map/<area>.md``  - one readable page per area;
* ``docs/map/index.json`` - a lookup index (entity, address, evidence ID).

Commands (run from the repository root)::

    python -m tools.research.knowledge_map build      # write generated files
    python -m tools.research.knowledge_map check      # validate, fail on drift
    python -m tools.research.knowledge_map query 0x602b253c
    python -m tools.research.knowledge_map query E0379

The map summarises; evidence records stay authoritative. Retracted and
refuted claims are kept and rendered so they are not re-derived.
"""
from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import os
import posixpath
import re
import sys
import tomllib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from project_paths import PROJECT_ROOT, long_path
from tools.research import probe_fence
from tools.research import record_ids

MAP_DIR_REL = Path("docs") / "map"
SOURCES_DIR_REL = MAP_DIR_REL / "sources"
EVIDENCE_DIR_REL = Path("docs") / "evidence"
INDEX_NAME = "index.json"
SCHEMA_VERSION = 1

ENTITY_KINDS = frozenset({
    "problem", "device", "function", "field", "module", "source",
    "usb-identity", "host", "process", "address", "tool",
})
ACTIVE_STATUSES = ("verified-physical", "verified-offline", "inference", "open")
INACTIVE_STATUSES = ("refuted", "retracted")
CLAIM_STATUSES = frozenset(ACTIVE_STATUSES + INACTIVE_STATUSES)
FRONTIER_STATES = frozenset({
    "blocked-on-user-go", "open", "in-progress", "not-started", "done",
    # F-143: resolved for the blocker named in the frontier, with other rows still open.
    "resolved",
})
STATUS_LABEL = {
    "verified-physical": "PHYSICAL",
    "verified-offline": "OFFLINE",
    "inference": "INFERENCE",
    "open": "OPEN",
    "refuted": "REFUTED",
    "retracted": "RETRACTED",
}

# Legacy four-digit ids and seven-digit lane ids (tools/research/record_ids.py) are both valid.
EVIDENCE_FILE_RE = record_ids.RECORD_FILE_RE  # group 1: lane number, group 2: legacy number
EVIDENCE_REF_RE = re.compile(rf"^E({record_ids.NUM})(?::([a-z0-9-]+))?$")
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class MapError(ValueError):
    """Raised when sources are invalid; carries every problem found."""

    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class Area:
    name: str
    source: Path
    data: dict


# ----------------------------------------------------------------- evidence

def evidence_catalog(evidence_dir: Path) -> dict[str, list[str]]:
    """Map ``E0386`` to every evidence filename that carries that number."""
    catalog: dict[str, list[str]] = {}
    for path in sorted(evidence_dir.glob("*.md")):
        key = record_ids.file_key(path.name)
        if key:
            catalog.setdefault(f"E{key}", []).append(path.name)
    for path in sorted(evidence_dir.glob("*/**/*")):
        if "__pycache__" in path.parts or not long_path(path).is_file():
            continue
        rel = path.relative_to(evidence_dir).as_posix()
        catalog[f"doc:{rel}"] = [rel]
    return catalog


def evidence_label(ref: str) -> str:
    """Short link label: the E-ID, or the file stem of a ``doc:`` record."""
    if ref.startswith("doc:"):
        return Path(ref[4:]).stem
    return ref.split(":", 1)[0]


def resolve_evidence(ref: str, catalog: dict[str, list[str]]) -> str:
    """Resolve ``E0468``, ``E0386:retraction`` or ``doc:<path>`` to exactly one file."""
    if ref.startswith("doc:"):
        if ref not in catalog:
            raise LookupError(f"evidence {ref!r} has no record in docs/evidence")
        return catalog[ref][0]
    match = EVIDENCE_REF_RE.match(ref)
    if not match:
        raise LookupError(f"malformed evidence reference {ref!r}")
    eid = f"E{match.group(1)}"
    qualifier = match.group(2)
    names = catalog.get(eid, [])
    if qualifier:
        names = [n for n in names if qualifier in n[4:]]
    if not names:
        raise LookupError(f"evidence {ref!r} has no record in docs/evidence")
    if len(names) > 1:
        raise LookupError(
            f"evidence {ref!r} is ambiguous ({', '.join(names)}); add a ':fragment' qualifier")
    return names[0]


# ------------------------------------------------------------------ records
#
# Every file under docs/evidence/ (except the directory README) must belong to at
# least one area through that area's `records` list. Markdown files are records;
# other files (TSV/JSON/PNG receipts) are attachments. The record index on each area
# page is extracted from the files themselves, so it never paraphrases or drops them.

RECORD_RANGE_RE = re.compile(rf"^E({record_ids.NUM})-E({record_ids.NUM})$")
DATE_RE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
CORRECTION_RE = re.compile(r"\b(retract\w*|supersed\w*|withdrawn|correct(?:ion|ed|s)\b|refuted)", re.IGNORECASE)
RECORD_ID_RE = re.compile(r"^(?:([1-9]\d{6})(?=-)|(\d{4}))")
LOCAL_LINK_RE = re.compile(r"\]\((?!https?:|/|\.\./|#|mailto:)([^)\s]+)\)")
# Any relative link target in a note, including the `../` ones LOCAL_LINK_RE skips.
NOTE_LINK_RE = re.compile(r"\]\((?!https?:|/|#|mailto:)([^)\s]+)\)")
# A Markdown code span: a backtick run closed by an equal-length run.
BACKTICK_RUN_RE = re.compile(r"`+")
CODE_SPAN_RE = re.compile(r"(`+)(?:(?!\1).)+?\1", re.DOTALL)
# Characters the note extractor treats as heading/emphasis/list decoration at the edges.
NOTE_STRIP_CHARS = "#*->` \t"
# A wrapped note continues while it does not end a sentence or a closed construct.
NOTE_TERMINAL = ".;:!?)\"'"
# A line that opens a new Markdown block is never a continuation of a note.
NOTE_BLOCK_RE = re.compile(r"^\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s|\||>|```|---)")
# Cap for one rendered correction-notes cell.
NOTE_LIMIT = 220
# UTF-8 punctuation that some records store double-encoded (shown only in extracted titles).
MOJIBAKE = {"â€”": "—", "â€“": "–", "â†’": "→"}

# --- frozen debt baselines -------------------------------------------------
#
# The map grew with per-area claim numbering: `C01` is the first claim of *every*
# area, so one id names many different statements. Claims are referenced inside
# their own area only (`superseded_by` and `entities` never cross), so this is
# debt, not breakage: renaming 1600 references would be a separate mechanical
# change. `check` fails only on a reuse that is *not* listed here, so a new
# collision cannot be introduced, and a deliberate fix can only shrink the list.
#
# `shared_claim_ids` maps "sorted area names" -> space-separated claim ids reused
# by exactly that set of areas. Regenerate it with `python -m
# tools.research.knowledge_map debt` after a rename; never widen it by hand.
SHARED_CLAIM_IDS: dict[str, str] = {
    "a6000-emulator,a6400a-acquisition,bionz-xr,firmware-dumps,ghidra-a6700,hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,menu-touch-ui,mods,native-debugger,platform-multidevice,qemu-a6400,qemu-a6700,storage-sd-backup,usb-composite,usb-emulated,usb-ep0,wifi-and-remote":
        "C01 C02 C03 C04 C05",
    "a6000-emulator,a6400a-acquisition,firmware-dumps,ghidra-a6700,hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,menu-touch-ui,mods,native-debugger,platform-multidevice,qemu-a6400,qemu-a6700,storage-sd-backup,usb-composite,usb-emulated,usb-ep0,wifi-and-remote":
        "C06 C07 C08 C09",
    "a6000-emulator,a6400a-acquisition,firmware-dumps,ghidra-a6700,hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,menu-touch-ui,mods,native-debugger,platform-multidevice,qemu-a6400,qemu-a6700,usb-composite,usb-emulated,usb-ep0,wifi-and-remote":
        "C10 C11",
    "a6000-emulator,firmware-dumps,ghidra-a6700,hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,menu-touch-ui,mods,native-debugger,platform-multidevice,qemu-a6400,qemu-a6700,usb-composite,usb-emulated,usb-ep0":
        "C12",
    "a6000-emulator,hardware-live,l2-kernel-boot,l3-userspace,platform-multidevice,qemu-a6400,usb-composite,usb-emulated,usb-ep0,wifi-and-remote":
        "R01",
    "firmware-dumps,ghidra-a6700,hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,menu-touch-ui,mods,native-debugger,platform-multidevice,qemu-a6400,qemu-a6700,usb-composite,usb-emulated,usb-ep0":
        "C13",
    "ghidra-a6700,hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,menu-touch-ui,mods,platform-multidevice,qemu-a6400,qemu-a6700,usb-composite,usb-emulated,usb-ep0":
        "C14",
    "ghidra-a6700,hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,menu-touch-ui,mods,platform-multidevice,qemu-a6400,qemu-a6700,usb-composite,usb-ep0":
        "C15 C16 C17 C18 C19 C20 C21",
    "ghidra-a6700,hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,menu-touch-ui,mods,qemu-a6400,qemu-a6700,usb-composite,usb-ep0":
        "C22 C23 C24 C25 C26",
    "hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,menu-touch-ui,mods,qemu-a6400,qemu-a6700,usb-composite,usb-ep0":
        "C27 C28 C29",
    "hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,mods,qemu-a6400,qemu-a6700,usb-composite,usb-ep0":
        "C30 C31 C32 C33 C34",
    "hardware-live,imaging-pipeline,l2-kernel-boot,l3-userspace,mods,qemu-a6400,qemu-a6700,usb-ep0":
        "C35 C36 C37 C38 C39 C40 C41 C43 C44 C45 C46 C47",
    "hardware-live,imaging-pipeline,l3-userspace,mods,qemu-a6400,qemu-a6700":
        "C49 C50 C51",
    "hardware-live,imaging-pipeline,l3-userspace,mods,qemu-a6400,qemu-a6700,usb-ep0":
        "C48",
    "hardware-live,imaging-pipeline,l3-userspace,qemu-a6400,qemu-a6700":
        "C52 C53 C54 C55 C56 C57 C58 C59 C60 C61 C62 C63 C65 C66",
    "hardware-live,l3-userspace,qemu-a6400,qemu-a6700":
        "C64",
    "imaging-pipeline,l2-kernel-boot,l3-userspace,mods,qemu-a6400,qemu-a6700,usb-ep0":
        "C42",
    "imaging-pipeline,l3-userspace":
        "C0812 C0812-2",
    "imaging-pipeline,l3-userspace,qemu-a6400,qemu-a6700":
        "C67 C68",
    "imaging-pipeline,qemu-a6400":
        "C141 C142 C144 C145 C146 C147 C150 C152 C153 C154 C155 C157 C161 C167 C168 C169 C175 C182 C183 C184 C186 C189 C190 C191 C192 C193 C195 C199 C201 C205 C207 C211 C214 C217 C219 C220 C221 C225 C227 C228 C231 C232 C233 C236 C238 C239 C242 C243 C244 C245 C246 C248 C249 C252 C253 C254 C255 C256 C258 C259 C260 C262 C263 C264 C265 C266 C267 C269 C270 C271 C272 C273 C274 C275 C276 C277 C278 C279 C280 C281 C282 C283 C284 C285 C286 C287 C288 C289 C290 C291 C292 C293 C295 C296 C298 C299 C300 C301 C302 C303 C304 C305 C307 C308 C309 C310 C311 C312 C313 C314 C315 C316 C317 C318 C319 C320 C321 C322 C323 C324 C325 C326 C327 C328 C329 C330 C331 C332 C333 C334 C335 C336 C337 C339 C340 C341 C342 C343 C345 C346 C348 C350 C351 C352 C353 C354 C355 C356 C363 C364 C366 C367 C368 C369 C370 C371 C372 C374 C375 C377 C378 C380 C381 C382 C383 C384 C386 C387 C388 C389 C390 C391 C392 C393 C394 C396 C397 C399 C400 C401 C408 C409 C412 C413 C414 C416 C417 C418 C419 C420 C421 C422 C423 C424 C425 C426 C427 C428 C429 C430 C431 C432 C433 C434 C435 C436 C437 C438 C439 C440 C441 C442 C443 C444 C445 C446 C447 C448 C449 C450 C451 C452 C453 C454 C455 C457 C458 C459 C460 C461 C462 C463 C464 C465 C466 C468 C469 C470 C471 C472 C473 C474 C476 C477 C478 C481 C482 C484 C485 C486 C487 C489 C490 C491 C492 C493 C495 C2591 C2592 C2593 C2594 C2595 C2596 C2597 C2598 C2599 C2600 C2601 C2602 C2603 C2604 C2606 C2607 C2608 C2609 C2610 C2611 C2612 C2613 C2614 C2615 C2616 C2617 C2618 C2619 C2620 C2622 C2623 C2628 C2629 C2630 C2633 C2634 C2635 C2636 C2637 C2639 C2640 C2641 C2642 C2643 C2645 C2646 C2647 C2648 C2649 C2650 C2651 C2654 C2655 C2656 C2657 C2658 C2659 C2660 C2661 C2662 C2663 C2664 C2665 C2666 C2667 C2668 C2669 C7939 C7940 C7941 C7943",
    "imaging-pipeline,qemu-a6400,qemu-a6700":
        "C69 C70 C71 C72 C73 C74 C75 C76 C77 C78 C79 C80 C81 C82 C83 C84 C85 C86 C87 C88 C89 C90 C91 C92 C93 C94 C95 C96 C97 C98 C99 C100 C101 C102 C103 C104 C105 C106 C107 C108 C109 C110 C111 C113 C114 C115 C116 C117 C118 C119 C120 C121 C122 C123 C124 C126 C127 C130 C131 C132 C135 C136 C138 C139",
    "imaging-pipeline,qemu-a6700":
        "C995",
    "l2-kernel-boot,l3-userspace,qemu-a6400,usb-composite,usb-emulated,usb-ep0":
        "R02",
    "l2-kernel-boot,l3-userspace,qemu-a6400,usb-ep0":
        "R03 R04 R05",
    "l2-kernel-boot,qemu-a6400,usb-ep0":
        "R06",
    "l2-kernel-boot,usb-ep0":
        "R07 R08 R09 R10",
    "l3-userspace,qemu-a6700":
        "C8543 C8544 C8545 C8546 C8547 C8548 C8549 C8550 C8551 C8552",
    "mods,platform-multidevice":
        "C9106",
    "mods,qemu-a6700":
        "C997 C998",
    "qemu-a6400,qemu-a6700":
        "C112 C125 C128 C129 C133 C134 C137 C977 C978 C979 C980 C981 C982 C983 C984 C1201 C1202 C1203 C1204 C1205 C1211 C1212 C8862 C8863 C8864 C8865 C8866 C8867 C8868",
}

# Rendered rows whose source text already carries an odd number of backticks before this
# check existed. Measured empty at TOOL-1 (2026-12-04) after the C8529 source repair: the
# note extraction, truncation and the span-aware claim text now balance, and fenced code
# blocks are skipped by the check itself rather than frozen here. A new odd row fails.
ODD_BACKTICK_BASELINE: dict[str, list[int]] = {}


def evidence_files(evidence_dir: Path) -> list[str]:
    """Every evidence file as a path relative to docs/evidence (README excluded)."""
    # os.walk yields files directly; no per-file stat or Path arithmetic (called once per area).
    found: list[str] = []
    for root, dirs, names in os.walk(evidence_dir):
        dirs[:] = [name for name in dirs if name != "__pycache__"]
        prefix = Path(root).relative_to(evidence_dir).as_posix()
        prefix = "" if prefix == "." else prefix + "/"
        found.extend(prefix + name for name in names)
    return sorted(name for name in found if name != "README.md")


def _file_number(rel: str) -> int | None:
    if "/" in rel:
        return None
    match = RECORD_ID_RE.match(rel)
    return int(match.group(1) or match.group(2)) if match else None


def expand_records(entries, files: list[str], catalog: dict[str, list[str]]) -> tuple[set[str], list[str]]:
    """Expand ``records`` entries to files; return (files, problems).

    Entry forms: ``E0001-E0055`` (every file numbered in the range), ``E0386:runb16`` or
    ``E0468`` (one record, via resolve_evidence), ``path/glob*`` (files under
    docs/evidence), and any of those prefixed with ``-`` to exclude.
    """
    import fnmatch

    chosen: set[str] = set()
    problems: list[str] = []
    for raw in _as_list(entries):
        entry = str(raw)
        exclude = entry.startswith("-")
        body = entry[1:] if exclude else entry
        span = RECORD_RANGE_RE.match(body)
        if span:
            low, high = int(span.group(1)), int(span.group(2))
            if record_ids.lane_of(low) != record_ids.lane_of(high):
                problems.append(f"records entry {entry!r}: a range stays inside the legacy ids "
                                "or inside one lane")
                continue
            found = {f for f in files if (n := _file_number(f)) is not None and low <= n <= high
                     and f.endswith(".md")}
        elif body.startswith("E"):
            try:
                found = {resolve_evidence(body, catalog)}
            except LookupError as exc:
                problems.append(f"records entry {entry!r}: {exc}")
                continue
        else:
            found = {f for f in files if fnmatch.fnmatchcase(f, body)}
        if not found:
            problems.append(f"records entry {entry!r} matches no evidence file")
        if exclude:
            chosen -= found
        else:
            chosen |= found
    return chosen, problems


def _read_text(path: Path) -> str:
    raw = long_path(path).read_bytes()  # F-003: records may exceed MAX_PATH
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


@dataclass(frozen=True)
class RecordInfo:
    file: str
    label: str
    title: str
    date: str
    corrections: tuple[str, ...]


def record_info(evidence_dir: Path, rel: str) -> RecordInfo:
    """Title, date and correction notes extracted verbatim from one evidence file."""
    if not rel.endswith(".md"):
        return _record_info_from_text(rel, "")
    return _record_info_from_text(rel, _read_text(evidence_dir / rel))


def _decode(raw: bytes) -> str:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _open_spans(text: str) -> list[str]:
    """Backtick runs that are still open as code-span delimiters in ``text``.

    Mirrors CommonMark: a run of backticks closes the nearest open run of the same
    length. Used to keep extraction and truncation from splitting a span.
    """
    open_runs: list[str] = []
    for run in BACKTICK_RUN_RE.findall(text):
        if open_runs and len(run) == len(open_runs[-1]):
            open_runs.pop()
        else:
            open_runs.append(run)
    return open_runs


def _strip_note_markup(text: str) -> str:
    """Strip heading/emphasis/list decoration at the edges without touching code spans.

    The old extractor ran ``str.strip('#*->` ')`` over the whole line, so a note that
    started with a code span lost its leading delimiter and left an odd backtick behind.
    The verified shape is ``docs/evidence/0387-own-code-and-uvc-descriptor-audit.md``,
    whose raw line starts ``` `vmlinux`/DWC3 disassembly... ``` and used to render as
    ``` vmlinux`/DWC3 disassembly... ``` (one open run); the span-aware strip keeps the
    opener and closes the span. Of the 342 correction notes the old pipeline extracted
    as damaged, 54 lost a delimiter this way; the remaining 288 were cut mid-span by the
    220-character cap, which ``_truncate_note`` now closes. Only text outside the
    outermost spans is stripped; spans pass through verbatim.
    """
    spans = list(CODE_SPAN_RE.finditer(text))
    if not spans:
        return text.strip(NOTE_STRIP_CHARS)
    first, last = spans[0].start(), spans[-1].end()
    return (text[:first].lstrip(NOTE_STRIP_CHARS) + text[first:last]
            + text[last:].rstrip(NOTE_STRIP_CHARS))


def _note_lines(lines: list[str], start: int) -> tuple[str, int]:
    """One correction line plus its wrapped continuations, joined; returns (note, last index).

    Wrapped prose used to lose everything after the first physical line. A line joins
    while the note so far has not ended a sentence and the next line is not blank and
    does not open a new Markdown block; at most four lines are joined.
    """
    parts = [_strip_note_markup(lines[start])]
    index = start
    while index + 1 < len(lines) and len(parts) < 4:
        following = lines[index + 1]
        tail = following.strip()
        if not tail or NOTE_BLOCK_RE.match(following):
            break
        if parts[-1].rstrip().endswith(tuple(NOTE_TERMINAL)):
            break
        index += 1
        parts.append(_strip_note_markup(following))
    return _one_line(" ".join(parts)), index


def _truncate_note(text: str, limit: int = NOTE_LIMIT) -> str:
    """Cut at the cap without leaving a code span open; ``…`` marks the cut.

    A cut that lands inside a span either closes the span (when its opening delimiter
    is the innermost one) or drops the empty opener, so a rendered cell never carries
    an odd backtick. Text at or below the cap is returned unchanged.
    """
    if len(text) <= limit:
        return text
    cut = limit
    while 0 < cut < len(text) and text[cut - 1] == "`" and text[cut] == "`":
        cut -= 1  # never split a backtick run
    head = text[:cut].rstrip()
    for _attempt in range(4):
        open_runs = _open_spans(head)
        if not open_runs:
            break
        opener = open_runs[-1]
        if head.endswith(opener):
            head = head[:-len(opener)].rstrip()  # the span had no content before the cut
        else:
            head += opener  # close the open span at the cut
    else:  # pathological nesting: keep only the text before the first delimiter
        head = head.split("`", 1)[0].rstrip()
    return head + "…"


def _rebase_note_links(note: str, rel: str) -> str:
    """Point every relative link in a note at the evidence file's real location.

    A record's links are written relative to that record's own directory. The rendered
    page lives in ``docs/map/``, so a note link must become ``../evidence/<record dir>/<target>``.
    The old extractor only rebased plain same-directory targets and left ``../`` links alone,
    which happened to be invisible because a wrapped note kept just its first physical line.
    Joining wrapped lines (``_note_lines``) surfaces them, so normalise all of them here:
    resolve against the record directory, then make the path relative to ``docs/evidence``.
    """
    record_dir = Path(rel).parent.as_posix()
    record_dir = "" if record_dir == "." else record_dir + "/"
    prefix = "../evidence/"

    def fix(match: re.Match) -> str:
        target = match.group(1)
        if target.startswith("/"):
            return match.group(0)  # already repository-absolute
        path_part, separator, fragment = target.partition("#")
        if not path_part:
            return match.group(0)  # a bare fragment stays on this page
        resolved = posixpath.normpath(record_dir + path_part)
        if resolved == ".." or resolved.startswith("../"):
            # The target escapes docs/evidence. Keep the author's spelling: guessing would
            # invent a path the record never wrote.
            return match.group(0)
        if resolved.startswith("evidence/"):
            # The author already wrote the path against docs/ (a `../evidence/...` link),
            # so the render only needs one `../` to reach docs/.
            return f"](../{resolved}{separator}{fragment})"
        return f"]({prefix}{resolved}{separator}{fragment})"

    return NOTE_LINK_RE.sub(fix, note)


def _record_info_from_text(rel: str, text: str) -> RecordInfo:
    number = _file_number(rel)
    label = record_ids.format_eid(number) if number is not None else Path(rel).name
    if not rel.endswith(".md"):
        return RecordInfo(rel, label, "attachment", "", ())
    lines = text.splitlines()
    title = next((line.lstrip("#").strip() for line in lines if line.startswith("#")), rel)
    for broken, fixed in MOJIBAKE.items():
        title = title.replace(broken, fixed)
    title = re.sub(r"^(?:E|Evidence(?: Record)?\s*)?0*\d{1,4}[a-z0-9]*\s*[:\-—–�]+\s*", "", title)
    date = next((m.group(1) for line in lines[:15] if (m := DATE_RE.search(line))), "")
    if not date:
        found = DATE_RE.search(rel)
        date = found.group(1) if found else ""
    notes = []
    index = 1
    while index < len(lines) and len(notes) < 2:
        line = lines[index]
        if CORRECTION_RE.search(line):
            note, index = _note_lines(lines, index)
            notes.append(_rebase_note_links(note, rel))
        index += 1
    return RecordInfo(rel, label, _one_line(title), date, tuple(notes))


CACHE_REL = Path("artifacts") / "cache" / "knowledge-map" / "record-info.json"
USE_CACHE = True  # cleared by --no-cache


def _cache_version() -> str:
    """Identity of the extraction code: any edit to it or its patterns invalidates the cache."""
    parts = (inspect.getsource(_record_info_from_text), inspect.getsource(_decode),
             inspect.getsource(_strip_note_markup), inspect.getsource(_note_lines),
             inspect.getsource(_truncate_note), inspect.getsource(_rebase_note_links),
             DATE_RE.pattern, CORRECTION_RE.pattern, LOCAL_LINK_RE.pattern, NOTE_LINK_RE.pattern,
             CODE_SPAN_RE.pattern, BACKTICK_RUN_RE.pattern, NOTE_BLOCK_RE.pattern,
             NOTE_STRIP_CHARS, NOTE_TERMINAL, str(NOTE_LIMIT), repr(sorted(MOJIBAKE.items())))
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def record_infos(evidence_dir: Path, rels, cache_path: Path | None = None) -> dict[str, RecordInfo]:
    """``record_info`` for each distinct file once, on a small thread pool.

    A record listed under several areas used to be read once per area. Extraction is cached per
    file under ``artifacts/cache/knowledge-map/`` (git-ignored), keyed by the SHA-256 of the file
    bytes plus a hash of the extraction code; every file is still read and hashed on each run, so
    an edited record can never be served from a stale entry. ``--no-cache`` bypasses it.
    """
    ordered = sorted(set(rels))
    version = _cache_version()
    path = cache_path if cache_path is not None else evidence_dir.parents[1] / CACHE_REL
    stored: dict = {}
    if USE_CACHE:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("version") == version:
                stored = data.get("records", {})
        except (OSError, ValueError, AttributeError):
            stored = {}

    def one(rel: str):
        if not rel.endswith(".md"):
            return rel, None, record_info(evidence_dir, rel)
        raw = (evidence_dir / rel).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        hit = stored.get(rel) if USE_CACHE else None
        if isinstance(hit, dict) and hit.get("sha256") == digest:
            return rel, digest, RecordInfo(rel, hit["label"], hit["title"], hit["date"],
                                           tuple(hit["corrections"]))
        return rel, digest, _record_info_from_text(rel, _decode(raw))

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(one, ordered))
    infos = {rel: info for rel, _digest, info in results}
    if USE_CACHE:
        fresh = {rel: {"sha256": digest, "label": info.label, "title": info.title, "date": info.date,
                       "corrections": list(info.corrections)}
                 for rel, digest, info in results if digest is not None}
        if fresh != stored:
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
                tmp.write_text(json.dumps({"version": version, "records": fresh}, sort_keys=True),
                               encoding="utf-8")
                os.replace(tmp, path)
            except OSError:
                pass  # the cache is an optimisation only
    return infos


def unassigned_records(root: Path, areas: list["Area"]) -> list[str]:
    evidence_dir = root / EVIDENCE_DIR_REL
    files = evidence_files(evidence_dir)
    catalog = evidence_catalog(evidence_dir)
    assigned: set[str] = set()
    for area in areas:
        chosen, _ = expand_records(area.data.get("meta", {}).get("records"), files, catalog)
        assigned |= chosen
    return [f for f in files if f not in assigned]


# ------------------------------------------------------------------ loading

TOML_CACHE_REL = Path("artifacts") / "cache" / "knowledge-map" / "sources.json"


def _json_roundtrips(data) -> bool:
    try:
        return json.loads(json.dumps(data)) == data
    except (TypeError, ValueError):
        return False


def load_areas(sources_dir: Path) -> list[Area]:
    """Parse every map source. Parsed TOML is cached as JSON keyed by the SHA-256 of the file.

    Only the real ``docs/map/sources`` directory uses the cache, which lives under git-ignored
    ``artifacts/``. A file whose parsed value does not survive a JSON round trip unchanged (for
    example one holding TOML dates) is parsed on every run. ``--no-cache`` bypasses the cache.
    """
    paths = sorted(sources_dir.glob("*.toml"))
    cache_path = None
    if USE_CACHE and sources_dir.parts[-3:] == SOURCES_DIR_REL.parts:
        cache_path = sources_dir.parents[2] / TOML_CACHE_REL
    stored: dict = {}
    if cache_path is not None:
        try:
            loaded = json.loads(cache_path.read_text(encoding="utf-8"))
            if loaded.get("tomllib") == sys.version:
                stored = loaded.get("files", {})
        except (OSError, ValueError, AttributeError):
            stored = {}
    areas, fresh = [], {}
    for path in paths:
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        hit = stored.get(path.name)
        if isinstance(hit, dict) and hit.get("sha256") == digest:
            data = hit["data"]
        else:
            data = tomllib.loads(raw.decode("utf-8"))
        if cache_path is not None and _json_roundtrips(data):
            fresh[path.name] = {"sha256": digest, "data": data}
        areas.append(Area(name=path.stem, source=path, data=data))
    if cache_path is not None and fresh != stored:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = cache_path.with_name(f"{cache_path.name}.{os.getpid()}.tmp")
            tmp.write_text(json.dumps({"tomllib": sys.version, "files": fresh}), encoding="utf-8")
            os.replace(tmp, cache_path)
        except OSError:
            pass  # the cache is an optimisation only
    return areas


def _as_list(value) -> list:
    return list(value) if isinstance(value, list) else []


_PROBE_CACHE: dict[str, bool] = {}
_LEAD_CACHE: dict[str, bool] = {}


def lead_record(ref: str, catalog: dict[str, list[str]], root: Path) -> bool:
    """Gap 8: whether an evidence reference resolves to a record stamped as an a6700_symreach lead."""
    probe_record(ref, catalog, root)
    try:
        rel = resolve_evidence(ref, catalog)
    except LookupError:
        return False
    return _LEAD_CACHE.get(str(root / EVIDENCE_DIR_REL / rel), False)


def probe_record(ref: str, catalog: dict[str, list[str]], root: Path) -> bool:
    """Rec 4: whether an evidence reference resolves to a record stamped as a probe run."""
    try:
        rel = resolve_evidence(ref, catalog)
    except LookupError:
        return False
    path = root / EVIDENCE_DIR_REL / rel
    key = str(path)
    if key not in _PROBE_CACHE:
        try:
            text = long_path(path).read_text(encoding="utf-8", errors="replace")
            _PROBE_CACHE[key] = probe_fence.text_is_probe(text)
            _LEAD_CACHE[key] = probe_fence.text_is_lead(text)
        except OSError:
            _PROBE_CACHE[key] = False
    return _PROBE_CACHE[key]


def validate_area(area: Area, catalog: dict[str, list[str]], root: Path) -> list[str]:
    problems: list[str] = []
    where = area.source.name
    data = area.data
    meta = data.get("meta", {})
    for key in ("area", "title", "scope", "evidence_span", "reviewed"):
        if not isinstance(meta.get(key), str) or not meta.get(key).strip():
            problems.append(f"{where}: meta.{key} is required")
    if meta.get("area") and meta.get("area") != area.name:
        problems.append(f"{where}: meta.area {meta.get('area')!r} must equal the file stem")

    entities = {e.get("id"): e for e in _as_list(data.get("entity"))}
    claims = {c.get("id"): c for c in _as_list(data.get("claim"))}
    seen: set[str] = set()
    for table in ("entity", "claim", "frontier", "hazard"):
        for item in _as_list(data.get(table)):
            item_id = item.get("id")
            if not isinstance(item_id, str) or not ID_RE.match(item_id):
                problems.append(f"{where}: {table} has invalid id {item_id!r}")
                continue
            if item_id in seen:
                problems.append(f"{where}: duplicate id {item_id!r}")
            seen.add(item_id)

    def check_evidence(owner: str, refs, required: bool = True) -> None:
        refs = _as_list(refs)
        if required and not refs:
            problems.append(f"{where}: {owner} cites no evidence (the field is 'evidence', not 'records')")
        for ref in refs:
            try:
                resolve_evidence(ref, catalog)
            except LookupError as exc:
                problems.append(f"{where}: {owner}: {exc}")

    def check_entities(owner: str, refs) -> None:
        for ref in _as_list(refs):
            if ref not in entities:
                problems.append(f"{where}: {owner} references unknown entity {ref!r}")

    for eid, entity in entities.items():
        if entity.get("kind") not in ENTITY_KINDS:
            problems.append(f"{where}: entity {eid} has unknown kind {entity.get('kind')!r}")
        for key in ("name", "summary"):
            if not isinstance(entity.get(key), str) or not entity.get(key).strip():
                problems.append(f"{where}: entity {eid} needs {key}")
        check_entities(f"entity {eid}.related", entity.get("related"))

    for cid, claim in claims.items():
        status = claim.get("status")
        if status not in CLAIM_STATUSES:
            problems.append(f"{where}: claim {cid} has unknown status {status!r} (valid: {', '.join(sorted(CLAIM_STATUSES))})")
        if not isinstance(claim.get("text"), str) or not claim.get("text").strip():
            problems.append(f"{where}: claim {cid} needs text")
        if not _as_list(claim.get("entities")):
            problems.append(f"{where}: claim {cid} names no entity (claim fields: entities, status, text, evidence)")
        check_entities(f"claim {cid}", claim.get("entities"))
        check_evidence(f"claim {cid}", claim.get("evidence"))
        for ref in _as_list(claim.get("evidence")):
            if lead_record(ref, catalog, root):
                problems.append(f"{where}: claim {cid} cites {ref}, a symbolic lead ({probe_fence.LEAD_STAMP}); "
                                "leads are [I] and back no claim (Gap 8)")
            if probe_record(ref, catalog, root) and not probe_fence.claim_allowed(claim.get("text") or ""):
                problems.append(
                    f"{where}: claim {cid} cites {ref}, a probe-run record ({probe_fence.PROBE_STAMP}); a "
                    "probe may back only 'forcing X is / is not sufficient for Y' (Rec 4)")
        successor = claim.get("superseded_by")
        if successor:
            if status in ACTIVE_STATUSES:
                problems.append(
                    f"{where}: claim {cid} is {status} but has superseded_by; mark it retracted or refuted")
            target = claims.get(successor)
            if target is None:
                problems.append(f"{where}: claim {cid} superseded_by unknown claim {successor!r}")
            elif target.get("status") not in ACTIVE_STATUSES:
                problems.append(
                    f"{where}: claim {cid} superseded_by {successor}, which is itself inactive")

    for entity_id in entities:
        if not any(entity_id in _as_list(c.get("entities")) for c in claims.values()) \
                and not any(entity_id in _as_list(f.get("entities"))
                            for f in _as_list(data.get("frontier"))):
            problems.append(f"{where}: entity {entity_id} has no claim or frontier item")

    for item in _as_list(data.get("frontier")):
        fid = item.get("id")
        if item.get("state") not in FRONTIER_STATES:
            problems.append(f"{where}: frontier {fid} has unknown state {item.get('state')!r}")
        for key in ("title", "next"):
            if not isinstance(item.get(key), str) or not item.get(key).strip():
                problems.append(f"{where}: frontier {fid} needs {key}")
        check_entities(f"frontier {fid}", item.get("entities"))
        check_evidence(f"frontier {fid}", item.get("evidence"))

    for item in _as_list(data.get("hazard")):
        hid = item.get("id")
        for key in ("title", "effect", "rule"):
            if not isinstance(item.get(key), str) or not item.get(key).strip():
                problems.append(f"{where}: hazard {hid} needs {key}")
        check_evidence(f"hazard {hid}", item.get("evidence"))

    for item in _as_list(data.get("drift")):
        doc = item.get("doc", "")
        if not doc or not long_path(root / doc).is_file():
            problems.append(f"{where}: drift entry names missing document {doc!r}")

    evidence_dir = root / EVIDENCE_DIR_REL
    files = evidence_files(evidence_dir)
    chosen, record_problems = expand_records(data.get("meta", {}).get("records"), files, catalog)
    problems.extend(f"{where}: {problem}" for problem in record_problems)
    deep, deep_problems = expand_records(data.get("meta", {}).get("deep_reviewed"), files, catalog)
    problems.extend(f"{where}: deep_reviewed {problem}" for problem in deep_problems)
    problems.extend(f"{where}: deep_reviewed names {rel}, which is not in this area's records"
                    for rel in sorted(deep - chosen))
    return problems


def cross_area_claim_problems(areas: list[Area], baseline: dict[str, str] | None = None) -> list[str]:
    """Reject a claim id reused across areas unless the frozen debt baseline lists it.

    ``validate_area`` only sees one area, so the same claim id could otherwise label two
    unrelated statements in two pages (``query C495`` then answers twice). Reuse that
    predates this check is frozen in ``SHARED_CLAIM_IDS``; a new one names both files.
    Entities, frontier items and hazards are not checked: the rendered pages anchor them
    per area and no field cross-references them between areas, so reuse is not ambiguous
    there today (see the baseline note).
    """
    frozen = SHARED_CLAIM_IDS if baseline is None else baseline
    owners: dict[str, list[str]] = {}
    for area in areas:
        for claim in _as_list(area.data.get("claim")):
            cid = claim.get("id")
            if isinstance(cid, str) and ID_RE.match(cid):
                owners.setdefault(cid, []).append(area.source.stem)
    # The baseline is keyed by the exact set of areas, so a *new* area joining an already
    # shared id is a new collision too: the id alone must never excuse it.
    known = {cid: set(key.split(",")) for key, ids in frozen.items() for cid in ids.split()}
    problems: list[str] = []
    for cid, files in sorted(owners.items()):
        if len(files) < 2:
            continue
        if known.get(cid) == set(files):
            continue
        named = ", ".join(f"{name}.toml" for name in sorted(files))
        problems.append(f"claim {cid} is defined in more than one area: {named}")
    return problems


def odd_backtick_problems(rendered: list[tuple[str, str]], baseline: dict | None = None) -> list[str]:
    """Flag rendered rows that leave a backtick run open (a Markdown code span split in two).

    Extraction keeps note text verbatim, so an unbalanced run would silently italicise or
    swallow the rest of the page. ``check`` fails on such a row unless it is frozen in
    ``ODD_BACKTICK_BASELINE`` as a hand-authored source defect awaiting repair. Fenced
    code blocks are skipped: their own delimiter lines are legitimately unbalanced.
    """
    frozen = ODD_BACKTICK_BASELINE if baseline is None else baseline
    known = {(path, line) for path, lines in frozen.items() for line in lines}
    problems: list[str] = []
    for path, text in rendered:
        fenced = False
        for number, line in enumerate(text.splitlines(), 1):
            if line.lstrip().startswith("```"):
                fenced = not fenced
                continue
            if fenced or not _open_spans(line) or (path, number) in known:
                continue
            problems.append(f"{path}:{number}: odd backtick run (code span left open)")
    return problems


# ---------------------------------------------------------------- rendering

def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _cell(text: str) -> str:
    return _one_line(text).replace("|", r"\|")


def _evidence_links(refs, catalog: dict[str, list[str]]) -> str:
    links = []
    for ref in _as_list(refs):
        name = resolve_evidence(ref, catalog)
        label = evidence_label(ref)
        links.append(f"[{label}](../evidence/{name})")
    return ", ".join(links)


def _anchor(item_id: str) -> str:
    return re.sub(r"[^a-z0-9-]", "-", item_id.lower())


def render_area(area: Area, catalog: dict[str, list[str]], records: list[RecordInfo] | None = None,
                deep: set[str] | None = None) -> str:
    data = area.data
    meta = data["meta"]
    entities = _as_list(data.get("entity"))
    claims = _as_list(data.get("claim"))
    claim_by_id = {c["id"]: c for c in claims}
    out: list[str] = []
    add = out.append

    add(f"# Knowledge map: {meta['title']}")
    add("")
    add(f"<!-- Generated by `python -m tools.research.knowledge_map build` from "
        f"`{SOURCES_DIR_REL.as_posix()}/{area.source.name}`. Do not edit by hand. -->")
    add("")
    add(f"- **Scope:** {_one_line(meta['scope'])}")
    if meta.get("body"):
        add(f"- **Target:** {_one_line(meta['body'])}")
    add(f"- **Evidence span:** {meta['evidence_span']}; last reviewed {meta['reviewed']}.")
    if records:
        md_records = [info for info in records if info.file.endswith(".md")]
        done = sum(1 for info in md_records if info.file in (deep or set()))
        add(f"- **Deep review:** {done} of {len(md_records)} records read in full and checked claim by "
            "claim ([curation plan](CURATION_PLAN.md)); the rest are curated from titles, lead "
            "paragraphs and consolidated documents.")
    if meta.get("not_covered"):
        add(f"- **Not covered here:** {_one_line(meta['not_covered'])}")
    add("- **Status legend:** PHYSICAL = observed on the camera/host; OFFLINE = disassembly, "
        "Unicorn or static proof; INFERENCE = argued from evidence, not observed directly; "
        "RETRACTED/REFUTED = do not rely on, kept to prevent re-derivation.")
    add("")
    add("The evidence records are authoritative; follow the links before acting on a claim.")
    add("")

    frontier = _as_list(data.get("frontier"))
    if frontier:
        add("## Frontier")
        add("")
        for item in frontier:
            add(f"### <a id=\"{_anchor(item['id'])}\"></a>{item['id']} - {item['title']}")
            add("")
            add(f"- **State:** `{item['state']}`")
            if item.get("candidate"):
                add(f"- **Candidate:** {_one_line(item['candidate'])}")
            if item.get("verified"):
                add(f"- **Verified so far:** {_one_line(item['verified'])}")
            if item.get("preflight"):
                add(f"- **Preflight:** {_one_line(item['preflight'])}")
            add(f"- **Next:** {_one_line(item['next'])}")
            if item.get("read_in_result"):
                add(f"- **Read in the result:** {_one_line(item['read_in_result'])}")
            for hypothesis in _as_list(item.get("hypotheses")):
                add(f"- {_one_line(hypothesis)}")
            add(f"- **Evidence:** {_evidence_links(item.get('evidence'), catalog)}")
            add("")

    hazards = _as_list(data.get("hazard"))
    if hazards:
        add("## Hazards (read before any camera run)")
        add("")
        add("| ID | Hazard | Effect | Rule | Evidence |")
        add("| --- | --- | --- | --- | --- |")
        for item in hazards:
            add(f"| <a id=\"{_anchor(item['id'])}\"></a>{item['id']} | {_cell(item['title'])} | "
                f"{_cell(item['effect'])} | {_cell(item['rule'])} | "
                f"{_evidence_links(item.get('evidence'), catalog)} |")
        add("")

    addressed = [e for e in entities if e.get("address")]
    if addressed:
        add("## Address lookup")
        add("")
        add("| Address | Entity |")
        add("| --- | --- |")
        for entity in sorted(addressed, key=lambda e: str(e["address"])):
            add(f"| `{entity['address']}` | [{entity['name']}](#{_anchor(entity['id'])}) |")
        add("")

    add("## Entities")
    add("")
    for entity in entities:
        eid = entity["id"]
        add(f"### <a id=\"{_anchor(eid)}\"></a>{entity['name']}")
        add("")
        facts = [f"`{eid}`", entity["kind"]]
        if entity.get("address"):
            facts.append(f"address `{entity['address']}`")
        if entity.get("inventory"):
            facts.append("inventory " + ", ".join(f"`{ref}`" for ref in entity["inventory"]))
        add(" | ".join(facts))
        add("")
        add(_one_line(entity["summary"]))
        add("")
        if entity.get("aliases"):
            add("Aliases: " + ", ".join(f"`{a}`" for a in entity["aliases"]))
            add("")
        mine = [c for c in claims if eid in _as_list(c.get("entities"))]
        active = [c for c in mine if c.get("status") in ACTIVE_STATUSES]
        inactive = [c for c in mine if c.get("status") in INACTIVE_STATUSES]
        if active:
            add("Current knowledge:")
            add("")
            for claim in active:
                line = (f"- **{claim['id']}** `{STATUS_LABEL[claim['status']]}` "
                        f"{_one_line(claim['text'])} ({_evidence_links(claim['evidence'], catalog)})")
                if claim.get("note"):
                    line += f" *Note: {_one_line(claim['note'])}*"
                add(line)
            add("")
        if inactive:
            add("Do not rely on:")
            add("")
            for claim in inactive:
                line = (f"- ~~{_one_line(claim['text'])}~~ **{claim['id']}** "
                        f"`{STATUS_LABEL[claim['status']]}` ({_evidence_links(claim['evidence'], catalog)})")
                successor = claim.get("superseded_by")
                if successor:
                    line += f"; see {successor}: {_one_line(claim_by_id[successor]['text'])}"
                if claim.get("note"):
                    line += f" *Note: {_one_line(claim['note'])}*"
                add(line)
            add("")
        related = [r for r in _as_list(entity.get("related"))]
        if related:
            names = {e["id"]: e["name"] for e in entities}
            add("Related: " + ", ".join(f"[{names[r]}](#{_anchor(r)})" for r in related))
            add("")

    if records:
        add(f"## Record index ({len(records)} files)")
        add("")
        add("Extracted from the files themselves: title, first date, and up to two lines that "
            "mention a correction, retraction or supersession. Every file under `docs/evidence/` "
            "belongs to at least one area.")
        add("")
        add("| Record | Date | Title | Deep | Correction notes |")
        add("| --- | --- | --- | --- | --- |")
        for info in records:
            notes = " / ".join(_truncate_note(_cell(note)) for note in info.corrections)
            mark = "yes" if info.file in (deep or set()) else ""
            add(f"| [{info.label}](../evidence/{info.file}) | {info.date} | {_cell(info.title)} | {mark} | {notes} |")
        add("")

    drift = _as_list(data.get("drift"))
    if drift:
        add("## Documentation drift")
        add("")
        add("| Document | Section | Says | Current |")
        add("| --- | --- | --- | --- |")
        for item in drift:
            doc_link = f"[{item['doc']}](../../{item['doc']})"
            add(f"| {doc_link} | {_cell(item.get('section', ''))} | "
                f"{_cell(item.get('observed', ''))} | {_cell(item.get('current', ''))} |")
        add("")
    return "\n".join(out).rstrip() + "\n"


def build_index(areas: list[Area], catalog: dict[str, list[str]],
                records_by_area: dict[str, list[str]] | None = None) -> dict:
    index: dict = {"schema": SCHEMA_VERSION, "areas": {}, "entities": {},
                   "addresses": {}, "evidence": {}}
    for area in areas:
        data = area.data
        meta = data["meta"]
        index["areas"][area.name] = {
            "title": meta["title"],
            "doc": f"{MAP_DIR_REL.as_posix()}/{area.name}.md",
            "reviewed": meta["reviewed"],
            "evidence_span": meta["evidence_span"],
        }
        claims = _as_list(data.get("claim"))
        for entity in _as_list(data.get("entity")):
            eid = entity["id"]
            mine = [c for c in claims if eid in _as_list(c.get("entities"))]
            index["entities"][eid] = {
                "area": area.name,
                "name": entity["name"],
                "kind": entity["kind"],
                "address": entity.get("address"),
                "aliases": _as_list(entity.get("aliases")),
                "anchor": f"{area.name}.md#{_anchor(eid)}",
                "active_claims": [c["id"] for c in mine if c.get("status") in ACTIVE_STATUSES],
                "inactive_claims": [c["id"] for c in mine if c.get("status") in INACTIVE_STATUSES],
            }
            if entity.get("address"):
                index["addresses"][str(entity["address"])] = eid
        for table, kind in (("claim", "claim"), ("frontier", "frontier"), ("hazard", "hazard")):
            for item in _as_list(data.get(table)):
                for ref in _as_list(item.get("evidence")):
                    eid = evidence_label(ref)
                    entry = {"area": area.name, "kind": kind, "id": item["id"],
                             "file": resolve_evidence(ref, catalog)}
                    if kind == "claim":
                        entry["status"] = item.get("status")
                    index["evidence"].setdefault(eid, []).append(entry)
    index["addresses"] = dict(sorted(index["addresses"].items()))
    index["evidence"] = dict(sorted(index["evidence"].items()))
    if records_by_area is not None:
        owners: dict[str, list[str]] = {}
        for area_name, files in records_by_area.items():
            for rel in files:
                owners.setdefault(rel, []).append(area_name)
        index["records"] = {rel: sorted(names) for rel, names in sorted(owners.items())}
    return index


def area_deep_reviewed(root: Path, areas: list[Area]) -> dict[str, set[str]]:
    """Records each area marks as deep-reviewed (see docs/map/CURATION_PLAN.md)."""
    evidence_dir = root / EVIDENCE_DIR_REL
    files = evidence_files(evidence_dir)
    catalog = evidence_catalog(evidence_dir)
    return {area.name: expand_records(area.data.get("meta", {}).get("deep_reviewed"), files, catalog)[0]
            for area in areas}


def area_records(root: Path, areas: list[Area]) -> dict[str, list[str]]:
    """Sorted evidence files per area, from each area's ``records`` list."""
    evidence_dir = root / EVIDENCE_DIR_REL
    files = evidence_files(evidence_dir)
    catalog = evidence_catalog(evidence_dir)
    return {area.name: sorted(expand_records(area.data.get("meta", {}).get("records"), files, catalog)[0]) for area in areas}


def generate(root: Path = PROJECT_ROOT) -> dict[Path, str]:
    """Validate every source and return {absolute output path: text}."""
    evidence_dir = root / EVIDENCE_DIR_REL
    catalog = evidence_catalog(evidence_dir)
    areas = load_areas(root / SOURCES_DIR_REL)
    problems: list[str] = []
    for area in areas:
        problems.extend(validate_area(area, catalog, root))
    problems.extend(cross_area_claim_problems(areas))
    problems.extend(id_rule_problems(root, areas))
    problems.extend(coverage_problems(root, areas, load_inventories(root)))
    problems.extend(f"evidence file {rel} belongs to no map area (add it to a `records` list)"
                    for rel in unassigned_records(root, areas))
    if problems:
        raise MapError(problems)
    per_area = area_records(root, areas)
    deep_by_area = area_deep_reviewed(root, areas)
    infos = record_infos(evidence_dir, {rel for rels in per_area.values() for rel in rels})
    outputs = {
        root / MAP_DIR_REL / f"{area.name}.md": render_area(
            area, catalog, [infos[rel] for rel in per_area[area.name]],
            deep_by_area[area.name])
        for area in areas
    }
    outputs[root / MAP_DIR_REL / INDEX_NAME] = (
        json.dumps(build_index(areas, catalog, per_area), indent=2, sort_keys=False) + "\n")
    # Last gate: a rendered row must not leave a Markdown code span open.
    lint = odd_backtick_problems(
        [(path.relative_to(root).as_posix(), text)
         for path, text in outputs.items() if path.suffix == ".md"])
    if lint:
        raise MapError(lint)
    return outputs


def _area_claim_ids(areas: list[Area]) -> dict[str, list[str]]:
    return {area.name: [str(c.get("id")) for c in _as_list(area.data.get("claim"))
                        if isinstance(c.get("id"), str)] for area in areas}


def id_rule_problems(root: Path, areas: list[Area]) -> list[str]:
    """Lane and legacy id rules (tools/research/record_ids.py) for this checkout."""
    evidence_dir = root / EVIDENCE_DIR_REL
    names = [f for f in evidence_files(evidence_dir) if "/" not in f] if evidence_dir.is_dir() else []
    return record_ids.id_problems(record_ids.load_registry(root), names,
                                  area_records(root, areas), _area_claim_ids(areas))


def _git_lines(root: Path, *args: str) -> list[str]:
    import subprocess
    done = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode != 0:
        raise MapError([f"git {' '.join(args)}: {done.stderr.strip() or 'failed'}"])
    return done.stdout.splitlines()


def base_ref_problems(base: str, root: Path = PROJECT_ROOT) -> list[str]:
    """Record and claim ids this checkout adds that ``base`` (a git ref) already uses.

    Run it before a pull request (``check --base upstream/main``): two checkouts that both
    took the next legacy number are caught here, before the merge.
    """
    base_records = _git_lines(root, "ls-tree", "--name-only", f"{base}:{EVIDENCE_DIR_REL.as_posix()}")
    base_claims: dict[str, list[str]] = {}
    for name in _git_lines(root, "ls-tree", "--name-only", f"{base}:{SOURCES_DIR_REL.as_posix()}"):
        if name.endswith(".toml"):
            text = "\n".join(_git_lines(root, "show", f"{base}:{SOURCES_DIR_REL.as_posix()}/{name}"))
            base_claims[name[:-5]] = [f"C{n}" for n in CLAIM_ID_RE.findall(text)]
    evidence_dir = root / EVIDENCE_DIR_REL
    local_records = [f for f in evidence_files(evidence_dir) if "/" not in f]
    areas = load_areas(root / SOURCES_DIR_REL)
    return record_ids.base_clashes(local_records, base_records, _area_claim_ids(areas), base_claims,
                                   record_ids.load_registry(root).legacy_shared_records)


def stale_outputs(root: Path = PROJECT_ROOT) -> list[Path]:
    stale = []
    for path, text in generate(root).items():
        current = path.read_text(encoding="utf-8") if path.is_file() else None
        if current != text:
            stale.append(path)
    return stale


# -------------------------------------------------------------------- query

CPMAP_SHARDS_REL = Path("docs") / "a6700-cp" / "cp-map" / "shards"
ADDR_FIELDS = ("entry", "record", "stack_addr", "addr", "address", "base", "key")


def address_hits(value: int, root: Path = PROJECT_ROOT, limit: int = 20) -> list[str]:
    """F-043: cp-map shard records and annotation ledger names that carry ``value`` (an
    address term) in an address field (``entry``, ``record``, ``stack_addr``, ``key``, ...)."""
    def as_int(text) -> int | None:
        m = re.search(r"0x([0-9a-fA-F]+)$", str(text))
        return int(m.group(1), 16) if m else None

    lines: list[str] = []

    def walk(node, shard: str) -> None:
        if len(lines) >= limit:
            return
        if isinstance(node, dict):
            fields = [k for k in ADDR_FIELDS if k in node and as_int(node[k]) == value]
            if fields:
                label = node.get("key") or node.get("id") or node.get("description", "")[:60]
                lines.append(f"[cp-map {shard}] {label}: " + ", ".join(
                    f"{k}={node[k]}" for k in ADDR_FIELDS if k in node))
            for v in node.values():
                if isinstance(v, (dict, list)):
                    walk(v, shard)
        elif isinstance(node, list):
            for v in node:
                walk(v, shard)

    for path in sorted((root / CPMAP_SHARDS_REL).glob("*.json")):
        try:
            walk(json.loads(path.read_text(encoding="utf-8")), path.stem)
        except (OSError, ValueError):
            continue
    try:
        from tools.research import annotations
        for program, names in annotations.ledger_names(root).items():
            for addr in (value, value & ~1):
                if addr in names:
                    lines.append(f"[ledger {program}] {addr:#x} {names[addr]}")
                    break
    except Exception:   # a ledger error is reported by `annotations check`, not here
        pass
    return lines[:limit]


def query(term: str, root: Path = PROJECT_ROOT, *, short: bool = False, limit: int | None = None) -> str:
    """Return a plain-text answer for an entity, alias, address, word, or E-ID.

    ``short`` (F-098) prints per match only its header, the frontier ``State`` and record ids;
    ``limit`` keeps the first N matches and says how many were left out."""
    catalog = evidence_catalog(root / EVIDENCE_DIR_REL)
    areas = load_areas(root / SOURCES_DIR_REL)
    needle = term.strip().lower()
    blocks: list[list[str]] = []
    eid_match = re.fullmatch(rf"e({record_ids.NUM})", needle)
    for area in areas:
        data = area.data
        claims = _as_list(data.get("claim"))
        claim_by_id = {c["id"]: c for c in claims}
        for entity in _as_list(data.get("entity")):
            haystack = [entity["id"], entity["name"], str(entity.get("address", ""))]
            haystack += _as_list(entity.get("aliases"))
            if not any(needle in str(h).lower() for h in haystack):
                continue
            block = [f"[{area.name}] {entity['name']} ({entity['id']}, {entity['kind']}"
                     + (f", {entity['address']}" if entity.get("address") else "") + ")"]
            linked = [c for c in claims if entity["id"] in _as_list(c.get("entities"))]
            if short:
                if linked:
                    block.append("  claims: " + ", ".join(
                        f"{c['id']} {STATUS_LABEL.get(c.get('status'), '?')}" for c in linked))
            else:
                block.append(f"  {_one_line(entity['summary'])}")
                block += [_claim_line(c, claim_by_id) for c in linked]
                block.append("")
            blocks.append(block)
        for table in ("claim", "frontier", "hazard"):
            for item in _as_list(data.get(table)):
                refs = [evidence_label(r).lower() for r in _as_list(item.get("evidence"))]
                text_fields = " ".join(str(item.get(k, "")) for k in
                                       ("text", "title", "effect", "rule", "next", "note"))
                hit = (eid_match and needle in refs) or (not eid_match and needle in text_fields.lower())
                if not hit:
                    continue
                if table == "claim" and short:
                    block = [f"[{area.name}] {item['id']} {STATUS_LABEL.get(item.get('status'), '?')} "
                             f"[{', '.join(_as_list(item.get('evidence')))}]"]
                elif table == "claim":
                    block = [f"[{area.name}] " + _claim_line(item, claim_by_id).lstrip()]
                else:
                    block = [f"[{area.name}] {table} {item['id']}: {_one_line(item['title'])}"]
                    if short:
                        if item.get("state"):
                            block.append(f"  State: {_one_line(str(item['state']))}")
                    else:
                        detail = item.get("next") or item.get("rule")
                        if detail:
                            block.append(f"  {_one_line(detail)}")
                blocks.append(block)
    omitted = 0
    if limit is not None and len(blocks) > limit:
        omitted = len(blocks) - limit
        blocks = blocks[:limit]
    lines = [line for block in blocks for line in block]
    if omitted:
        lines.append(f"... {omitted} more match(es) left out (--limit {limit})")
    if eid_match:
        files = catalog.get(f"E{eid_match.group(1)}", [])
        lines.append("Evidence files: " + (", ".join(files) if files else "none"))
    if re.fullmatch(r"0x[0-9a-f]+", needle):
        extra = address_hits(int(needle, 16), root)
        if extra:
            lines += extra + ["(details: python -m tools.research.cpmap_query; a6700_refs who <addr>)"]
    if not lines:
        return f"No map entry for {term!r}. Areas mapped: {', '.join(a.name for a in areas)}.\n"
    return "\n".join(lines).rstrip() + "\n"


def _claim_line(claim: dict, claim_by_id: dict) -> str:
    label = STATUS_LABEL.get(claim.get("status"), "?")
    refs = ", ".join(_as_list(claim.get("evidence")))
    line = f"  {claim['id']} {label}: {_one_line(claim['text'])} [{refs}]"
    successor = claim.get("superseded_by")
    if successor and successor in claim_by_id:
        line += f" -> superseded by {successor}"
    return line


# ----------------------------------------------------------------- coverage

INVENTORY_KINDS = frozenset({"kallsyms", "json", "status"})
DEPTH_VERIFIED = "verified"
DEPTH_DECODED = "decoded"
DEPTH_BOUNDARY = "boundary"
DEPTH_ORDER = (DEPTH_VERIFIED, DEPTH_BOUNDARY, DEPTH_DECODED)


@dataclass(frozen=True)
class InventoryCoverage:
    id: str
    title: str
    unit: str
    total: int
    verified: int
    decoded: int
    boundary: int
    source: str

    @property
    def mapped(self) -> int:
        return self.verified + self.decoded + self.boundary


@dataclass(frozen=True)
class FrontierItem:
    area: str
    id: str
    title: str
    state: str


@dataclass(frozen=True)
class AreaSummary:
    name: str
    title: str
    entities: int
    active_claims: int
    inactive_claims: int
    hazards: int
    evidence_records: int
    evidence_span: str
    reviewed: str
    records: int = 0
    deep_reviewed: int = 0


@dataclass(frozen=True)
class MapCoverage:
    areas: tuple[AreaSummary, ...]
    inventories: tuple[InventoryCoverage, ...]
    frontier: tuple[FrontierItem, ...]
    evidence_cited: int
    evidence_total: int
    evidence_indexed: int = 0
    evidence_deep: int = 0

    @property
    def entities(self) -> int:
        return sum(a.entities for a in self.areas)

    @property
    def active_claims(self) -> int:
        return sum(a.active_claims for a in self.areas)

    @property
    def inactive_claims(self) -> int:
        return sum(a.inactive_claims for a in self.areas)

    @property
    def hazards(self) -> int:
        return sum(a.hazards for a in self.areas)


def load_inventories(root: Path) -> list[dict]:
    path = root / MAP_DIR_REL / "inventories.toml"
    if not path.is_file():
        return []
    with path.open("rb") as handle:
        return list(tomllib.load(handle).get("inventory", []))


def _kallsyms_members(path: Path, scope: str, match: str) -> set[str]:
    members: set[str] = set()
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        fields = line.split()
        if len(fields) < 3 or fields[1] not in ("t", "T"):
            continue
        if scope == "vmlinux" and len(fields) == 3:
            if match in fields[2]:
                members.add(fields[2])
        elif scope == "modules" and len(fields) == 4:
            members.add(fields[3].strip("[]"))
    return members


def _status_total(category: str) -> int | None:
    from tools.research.a6400_status_data import status_categories

    found = status_categories().get(category)
    return None if found is None else found.total


def inventory_totals(root: Path, inventories: list[dict]) -> tuple[dict[str, int], dict[str, set[str] | None], list[str]]:
    """Return totals, locally known member sets (None = source absent), and problems."""
    import hashlib

    totals: dict[str, int] = {}
    members: dict[str, set[str] | None] = {}
    problems: list[str] = []
    catalog = evidence_catalog(root / EVIDENCE_DIR_REL)
    for item in inventories:
        iid = item.get("id")
        kind = item.get("kind")
        where = f"inventories.toml: {iid}"
        if not isinstance(iid, str) or not ID_RE.match(iid):
            problems.append(f"inventories.toml: invalid id {iid!r}")
            continue
        if kind not in INVENTORY_KINDS:
            problems.append(f"{where}: unknown kind {kind!r}")
            continue
        for key in ("title", "unit"):
            if not isinstance(item.get(key), str) or not item.get(key):
                problems.append(f"{where}: needs {key}")
        if item.get("evidence"):
            try:
                resolve_evidence(item["evidence"], catalog)
            except LookupError as exc:
                problems.append(f"{where}: {exc}")
        members[iid] = None
        if kind == "status":
            total = _status_total(item.get("category", ""))
            if total is None:
                problems.append(f"{where}: unknown status category {item.get('category')!r}")
                continue
            totals[iid] = total
            continue
        total = item.get("total")
        if not isinstance(total, int) or total <= 0:
            problems.append(f"{where}: needs a positive integer total")
            continue
        totals[iid] = total
        source = root / item.get("source", "")
        if not item.get("source") or not source.is_file():
            continue  # untracked source: keep the recorded total
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if digest != item.get("source_sha256"):
            problems.append(f"{where}: {item['source']} SHA-256 is {digest}, not the recorded value")
            continue
        if kind == "kallsyms":
            found = _kallsyms_members(source, item.get("scope", ""), item.get("match", ""))
            members[iid] = found
            if len(found) != total:
                problems.append(f"{where}: source counts {len(found)}, recorded total is {total}")
        else:
            document = json.loads(source.read_text(encoding="utf-8"))
            if item.get("list"):
                entries = document.get(item["list"], [])
                field = item.get("member_field", "path")
                # Members are matched by path suffix, e.g. "nflasha15_unpacked/bin/im.elf".
                members[iid] = {str(entry.get(field, "")) for entry in entries}
                value = len(entries)
            else:
                value = document.get(item.get("key", ""))
            if value != total:
                problems.append(f"{where}: {item['source']} counts {value!r}, recorded total is {total}")
    return totals, members, problems


def _entity_depth(entity_id: str, data: dict) -> str:
    statuses = {c.get("status") for c in _as_list(data.get("claim"))
                if entity_id in _as_list(c.get("entities"))}
    if statuses & {"verified-physical", "verified-offline"}:
        return DEPTH_VERIFIED
    if any(entity_id in _as_list(f.get("entities")) and f.get("state") != "done"
           for f in _as_list(data.get("frontier"))):
        return DEPTH_BOUNDARY
    return DEPTH_DECODED


def coverage_problems(root: Path, areas: list[Area], inventories: list[dict]) -> list[str]:
    _totals, members, problems = inventory_totals(root, inventories)
    known = {item.get("id") for item in inventories}
    for area in areas:
        for entity in _as_list(area.data.get("entity")):
            for ref in _as_list(entity.get("inventory")):
                iid, _, member = str(ref).partition(":")
                owner = f"{area.source.name}: entity {entity.get('id')}"
                if iid not in known or not member:
                    problems.append(f"{owner}: invalid inventory reference {ref!r}")
                elif members.get(iid) is not None and member not in members[iid] and not any(
                        full.endswith("/" + member) for full in members[iid]):
                    problems.append(f"{owner}: {member!r} is not a member of inventory {iid}")
    return problems


def compute_coverage(root: Path = PROJECT_ROOT) -> MapCoverage:
    """Join mapped entities with firmware inventories (raises MapError on bad input)."""
    catalog = evidence_catalog(root / EVIDENCE_DIR_REL)
    areas = load_areas(root / SOURCES_DIR_REL)
    inventories = load_inventories(root)
    problems = coverage_problems(root, areas, inventories)
    for area in areas:
        problems.extend(validate_area(area, catalog, root))
    if problems:
        raise MapError(problems)
    totals, _members, _ = inventory_totals(root, inventories)

    per_area = area_records(root, areas)
    deep_by_area = area_deep_reviewed(root, areas)
    best: dict[str, dict[str, str]] = {item["id"]: {} for item in inventories}
    rank = {depth: index for index, depth in enumerate(DEPTH_ORDER)}
    summaries = []
    frontier = []
    cited: set[str] = set()
    for area in areas:
        data = area.data
        claims = _as_list(data.get("claim"))
        area_files: set[str] = set()
        for table in ("claim", "frontier", "hazard"):
            for item in _as_list(data.get(table)):
                for ref in _as_list(item.get("evidence")):
                    area_files.add(resolve_evidence(ref, catalog))
        cited |= area_files
        for entity in _as_list(data.get("entity")):
            depth = _entity_depth(entity["id"], data)
            for ref in _as_list(entity.get("inventory")):
                iid, _, member = str(ref).partition(":")
                current = best[iid].get(member)
                if current is None or rank[depth] < rank[current]:
                    best[iid][member] = depth
        summaries.append(AreaSummary(
            name=area.name,
            title=data["meta"]["title"],
            entities=len(_as_list(data.get("entity"))),
            active_claims=sum(1 for c in claims if c.get("status") in ACTIVE_STATUSES),
            inactive_claims=sum(1 for c in claims if c.get("status") in INACTIVE_STATUSES),
            hazards=len(_as_list(data.get("hazard"))),
            evidence_records=sum(1 for name in area_files if name.endswith(".md")),
            evidence_span=data["meta"]["evidence_span"],
            reviewed=data["meta"]["reviewed"],
            records=sum(1 for rel in per_area[area.name] if rel.endswith(".md")),
            deep_reviewed=sum(1 for rel in deep_by_area[area.name] if rel.endswith(".md")),
        ))
        frontier.extend(FrontierItem(area.name, f["id"], f["title"], f["state"])
                        for f in _as_list(data.get("frontier")))

    rows = []
    for item in inventories:
        depths = list(best[item["id"]].values())
        source = item.get("evidence") or f"status:{item.get('category')}"
        rows.append(InventoryCoverage(
            id=item["id"], title=item["title"], unit=item["unit"], total=totals[item["id"]],
            verified=depths.count(DEPTH_VERIFIED), decoded=depths.count(DEPTH_DECODED),
            boundary=depths.count(DEPTH_BOUNDARY), source=source,
        ))
    evidence_total = len({name for names in catalog.values() for name in names if name.endswith(".md")})
    indexed = {rel for files in per_area.values() for rel in files if rel.endswith(".md")}
    cited = {name for name in cited if name.endswith(".md")}
    deep_all = {rel for files in deep_by_area.values() for rel in files if rel.endswith(".md")}
    return MapCoverage(tuple(summaries), tuple(rows), tuple(frontier), len(cited), evidence_total,
                       len(indexed), len(deep_all))


def todo(area_name: str | None = None, root: Path = PROJECT_ROOT) -> str:
    """Records not yet deep-reviewed, per area, with sizes (oldest first)."""
    evidence_dir = root / EVIDENCE_DIR_REL
    areas = load_areas(root / SOURCES_DIR_REL)
    names = [area.name for area in areas]
    if area_name and area_name not in names:
        return f"Unknown area {area_name!r}. Areas: {', '.join(names)}." + "\n"
    per_area = area_records(root, areas)
    deep = area_deep_reviewed(root, areas)
    lines = []
    infos = record_infos(evidence_dir, {
        rel for area in areas if not area_name or area.name == area_name
        for rel in per_area[area.name] if rel.endswith(".md") and rel not in deep[area.name]})
    for area in areas:
        if area_name and area.name != area_name:
            continue
        records = [rel for rel in per_area[area.name] if rel.endswith(".md")]
        waiting = [rel for rel in records if rel not in deep[area.name]]
        kib = sum((evidence_dir / rel).stat().st_size for rel in waiting) / 1024
        lines.append(f"[{area.name}] {len(records) - len(waiting)}/{len(records)} deep-reviewed; "
                     f"{len(waiting)} waiting ({kib:.0f} KiB)")
        for rel in waiting:
            info = infos[rel]
            size = (evidence_dir / rel).stat().st_size / 1024
            lines.append(f"  {info.label:8} {size:6.1f} KiB  {info.title[:90]}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------- IDs

CLAIM_ID_RE = re.compile(r'^id = "C(\d+)"', re.M)


def shared_claim_ids(areas: list["Area"]) -> dict[str, list[str]]:
    """Measured cross-area claim reuse: {claim id: sorted area file stems}, repeats only.

    The single source of truth for ``SHARED_CLAIM_IDS``; ``debt`` prints it and can rewrite
    the frozen baseline from it, so the baseline is data-derived and never hand-edited.
    """
    owners: dict[str, set[str]] = {}
    for area in areas:
        for claim in _as_list(area.data.get("claim")):
            cid = claim.get("id")
            if isinstance(cid, str) and ID_RE.match(cid):
                owners.setdefault(cid, set()).add(area.source.stem)
    return {cid: sorted(names) for cid, names in sorted(owners.items()) if len(names) > 1}


def baseline_from_shared(shared: dict[str, list[str]]) -> dict[str, str]:
    """Group measured reuse into the frozen {sorted area names: space-separated ids} form."""
    grouped: dict[str, list[str]] = {}
    for cid, names in shared.items():
        grouped.setdefault(",".join(sorted(names)), []).append(cid)
    return {key: " ".join(sorted(ids, key=lambda i: (len(i), i)))
            for key, ids in sorted(grouped.items())}


def render_baseline_constant(frozen: dict[str, str]) -> str:
    """The ``SHARED_CLAIM_IDS = {...}`` literal, so ``debt --write`` edits real code."""
    lines = ["SHARED_CLAIM_IDS: dict[str, str] = {"]
    for key, ids in frozen.items():
        lines.append(f'    "{key}":')
        lines.append(f'        "{ids}",')
    lines.append("}")
    return "\n".join(lines)


def replace_baseline_constant(source: str, frozen: dict[str, str]) -> str:
    """Swap only the ``SHARED_CLAIM_IDS`` literal in ``source``, leaving the rest untouched."""
    match = re.search(r"SHARED_CLAIM_IDS: dict\[str, str\] = \{.*?\n\}", source, re.DOTALL)
    if match is None:
        raise MapError(["SHARED_CLAIM_IDS literal not found in the module source"])
    return source[:match.start()] + render_baseline_constant(frozen) + source[match.end():]


def debt_report(areas: list["Area"]) -> str:
    """Measured cross-area claim-ID reuse, annotated against the frozen baseline."""
    shared = shared_claim_ids(areas)
    frozen = baseline_from_shared(shared)
    known = {cid for ids in SHARED_CLAIM_IDS.values() for cid in ids.split()}
    lines = [f"cross-area shared claim ids: {len(shared)} "
             f"(frozen baseline: {len(known)})"]
    new = sorted(cid for cid in shared if cid not in known)
    stale = sorted(cid for cid in known if cid not in shared)
    for cid in new:
        lines.append(f"  NEW    {cid}: {', '.join(shared[cid])}")
    for cid in stale:
        lines.append(f"  GONE   {cid}: recorded in the baseline, no longer shared")
    if not new and not stale:
        lines.append("baseline matches the measured sources")
    return "\n".join(lines) + "\n"


def shared_record_report(root: Path = PROJECT_ROOT) -> tuple[str, str]:
    """(report, baseline value) for legacy numbers that name more than one record."""
    evidence_dir = root / EVIDENCE_DIR_REL
    names = [f for f in evidence_files(evidence_dir) if "/" not in f] if evidence_dir.is_dir() else []
    shared = record_ids.shared_legacy_numbers(names)
    known = record_ids.load_registry(root).legacy_shared_records
    lines = [f"legacy record numbers naming more than one record: {len(shared)} "
             f"(frozen baseline: {len(known)})"]
    for key in sorted(set(shared) - known):
        lines.append(f"  NEW    E{key}: {', '.join(shared[key])}")
    for key in sorted(known - set(shared)):
        lines.append(f"  GONE   E{key}: recorded in the baseline, no longer shared")
    if set(shared) == set(known):
        lines.append("baseline matches the evidence directory")
    return "\n".join(lines) + "\n", " ".join(sorted(shared))


def write_shared_record_baseline(root: Path, value: str) -> None:
    """Rewrite ``legacy_shared_records`` in the lane registry, leaving the rest untouched."""
    path = root / record_ids.REGISTRY_REL
    text = path.read_text(encoding="utf-8")
    new, count = re.subn(r'(?m)^legacy_shared_records = "[^"]*"$',
                         f'legacy_shared_records = "{value}"', text)
    if count != 1:
        raise MapError([f"{record_ids.REGISTRY_REL.as_posix()}: legacy_shared_records line not found"])
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(new)


# F-135/F-145: every place an E-id or run name is used. Names only, never file contents, so a
# lookup stays fast. Runs live in WSL (``A6700_RUNS``, default ``~/a6700-runs``); a root that is
# not visible from this host is reported, not guessed.
NAME_EID_RE = re.compile(rf"(?<![A-Za-z0-9])[eE]({record_ids.NUM})(?!\d)")
NOTES_DIR_REL = Path("artifacts") / "a6700-boot" / "analysis" / "notes"
GATES_DIR_REL = Path("artifacts") / "a6700-boot" / "gates"


def runs_root() -> Path:
    return Path(os.path.expanduser(os.environ.get("A6700_RUNS") or "~/a6700-runs"))


def id_places(root: Path = PROJECT_ROOT) -> dict[str, Path]:
    return {"docs/evidence": root / EVIDENCE_DIR_REL, "gates": root / GATES_DIR_REL,
            "notes": root / NOTES_DIR_REL, "runs": runs_root()}


def used_eids(root: Path = PROJECT_ROOT, series: int = 9) -> dict[str, list[int]]:
    """E-id numbers in ``series`` per place: record files, gate files, notes folders, run dirs."""
    out: dict[str, list[int]] = {}
    for label, base in id_places(root).items():
        nums: list[int] = []
        names = [f.name for f in base.iterdir()] if base.is_dir() else []
        for name in names:
            if label == "docs/evidence":
                key = record_ids.file_key(name)
                found = [key] if key else []
            else:
                found = NAME_EID_RE.findall(name)
            nums += [int(x) for x in found if int(x) // 1000 == series]
        out[label if base.is_dir() else f"{label} (not visible here: set A6700_RUNS)"
            if label == "runs" else label] = nums
    return out


def find_names(term: str, root: Path = PROJECT_ROOT, depth: int = 3) -> list[str]:
    """Paths whose name contains ``term`` (an E-id like E9644 also matches 9644), names only."""
    key = term.lower()
    keys = {key, key[1:]} if re.fullmatch(rf"e{record_ids.NUM}", key) else {key}
    places = dict(id_places(root))
    places["artifacts/a6700-boot"] = root / "artifacts" / "a6700-boot"
    hits: list[str] = []
    seen: set[str] = set()
    for label, base in places.items():
        if not base.is_dir():
            hits.append(f"[{label}] not visible on this host ({base.name})")
            continue
        stack = [(base, 0)]
        while stack:
            folder, level = stack.pop()
            try:
                entries = list(os.scandir(folder))
            except OSError:
                continue
            for entry in entries:
                if any(k in entry.name.lower() for k in keys):
                    path = Path(entry.path).as_posix()
                    if path not in seen:
                        seen.add(path)
                        hits.append(f"[{label}] {path}")
                if entry.is_dir(follow_symlinks=False) and level + 1 < depth:
                    stack.append((Path(entry.path), level + 1))
    return hits


def used_numbers(root: Path = PROJECT_ROOT) -> dict[str, list[int]]:
    """Every E-id number per place (records, gates, notes, runs), legacy and lane ids."""
    out: dict[str, list[int]] = {}
    for label, base in id_places(root).items():
        names = [f.name for f in base.iterdir()] if base.is_dir() else []
        nums: list[int] = []
        for name in names:
            if label == "docs/evidence":
                key = record_ids.file_key(name)
                nums += [int(key)] if key else []
            else:
                nums += [int(x) for x in NAME_EID_RE.findall(name)]
        out[label] = nums
    return out


def _source_claim_numbers(root: Path) -> list[int]:
    numbers: list[int] = []
    for source in sorted((root / SOURCES_DIR_REL).glob("*.toml")):
        numbers += [int(n) for n in CLAIM_ID_RE.findall(source.read_text(encoding="utf-8"))]
    return numbers


def allocate(area: str, root: Path = PROJECT_ROOT, taken=(), taken_claims=()) -> tuple[int, int, int]:
    """(lane, next evidence number, next claim number) for ``area``.

    The lane comes from the registry, so no contributor sets anything up. Evidence: one past
    the highest number of the lane in any place (records, gates, notes, runs). Claim: one past
    the highest lane claim in any map source. ``taken`` / ``taken_claims``: evidence and claim
    numbers already handed out by the caller.
    """
    registry = record_ids.load_registry(root)
    if registry.problems:
        raise MapError(registry.problems)
    lanes = registry.lanes_of(area)
    if not lanes:
        if not (root / SOURCES_DIR_REL / f"{area}.toml").is_file():
            raise MapError([f"no map source {(SOURCES_DIR_REL / (area + '.toml')).as_posix()}"])
        raise MapError([f"map area {area} has no id lane: add a [[lane]] row with a free number "
                        f"to {record_ids.REGISTRY_REL.as_posix()}"])
    used = [n for nums in used_numbers(root).values() for n in nums] + list(taken)
    claims = _source_claim_numbers(root) + list(taken_claims)
    for lane in lanes:
        evidence = record_ids.next_in_lane(lane.id, used)
        claim = record_ids.next_in_lane(lane.id, claims)
        if evidence is not None and claim is not None:
            return lane.id, evidence, claim
    raise MapError([f"every lane of map area {area} is full: add another [[lane]] row for it to "
                    f"{record_ids.REGISTRY_REL.as_posix()}"])


def next_ids(area: str, root: Path = PROJECT_ROOT) -> str:
    """Next free evidence and claim id for ``area``, in the area's lane.

    Reads the working tree, untracked files included. Another map area can never produce the
    same id. It reserves nothing inside one area: two agents asking at once get the same
    answer, and ``knowledge_map check`` refuses a lane id that names two records.
    """
    lane, evidence, claim = allocate(area, root)
    return (f"next evidence: {record_ids.format_eid(evidence)}  "
            f"(file docs/evidence/{evidence}-<slug>.md)\n"
            f"next claim:    C{claim}\n"
            f"lane {lane} of map area {area}; not a reservation inside the area: "
            "check again right before writing\n")


# ------------------------------------------------------------- cut-over data

def _top_level_records(root: Path) -> list[str]:
    evidence_dir = root / EVIDENCE_DIR_REL
    return [f for f in evidence_files(evidence_dir) if "/" not in f] if evidence_dir.is_dir() else []


def init_lanes(root: Path = PROJECT_ROOT, reset_claim_marks: bool = False) -> str:
    """Write the cut-over data of this checkout into the lane registry; return a summary.

    Freezes the legacy record numbers in use and the shared ones, and gives every map area
    without a lane the lowest free lane with the area's highest numeric claim as its mark.
    Existing lane rows keep their number; their claim mark changes only on request. This is
    the cut-over step and the step a fork runs once for records that predate its merge of the
    lane scheme. A later change of ``legacy_records`` in a pull request needs a reason.
    """
    path = root / record_ids.REGISTRY_REL
    registry = record_ids.load_registry(root)
    names = _top_level_records(root)
    legacy = sorted({int(m.group(2)) for n in names
                     if (m := record_ids.RECORD_FILE_RE.match(n)) and m.group(2)})
    shared = " ".join(sorted(record_ids.shared_legacy_numbers(names)))
    areas = load_areas(root / SOURCES_DIR_REL)
    rows = dict(registry.lanes)
    added = []
    for area in areas:
        claims = [int(m.group(1)) for c in _area_claim_ids([area])[area.name]
                  if (m := record_ids.CLAIM_NUMBER_RE.match(c)) and not record_ids.LANE_CLAIM_RE.match(c)]
        mark = max(claims, default=0)
        mine = [lane for lane in rows.values() if lane.area == area.name]
        if not mine:
            free = next(n for n in range(record_ids.LANE_MIN, record_ids.LANE_MAX + 1) if n not in rows)
            rows[free] = record_ids.Lane(free, area.name, mark)
            added.append(f"{free}={area.name}")
        elif reset_claim_marks:
            first = min(mine, key=lambda lane: lane.id)
            rows[first.id] = record_ids.Lane(first.id, area.name, mark)
    head = path.read_text(encoding="utf-8") if path.is_file() else ""
    comment = "".join(line + "\n" for line in head.splitlines() if line.startswith("#") or not line.strip())
    comment = re.sub(r"\n{3,}", "\n\n", comment).strip("\n")
    body = [comment, "", f'legacy_records = "{record_ids.format_number_set(legacy)}"',
            f'legacy_shared_records = "{shared}"', ""]
    for lane in sorted(rows.values(), key=lambda lane: lane.id):
        body += ["[[lane]]", f"id = {lane.id}", f'area = "{lane.area}"',
                 f"legacy_claim_max = {lane.legacy_claim_max}", ""]
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(body).lstrip("\n"))
    return (f"{record_ids.REGISTRY_REL.as_posix()}: {len(legacy)} legacy record numbers, "
            f"{len(shared.split())} shared, {len(rows)} lanes"
            + (f" (new: {', '.join(added)})" if added else "") + "\n")


# ------------------------------------------------------------------ renumber

RENUMBER_SUFFIXES = (".md", ".toml", ".MD")


def _text_files(root: Path) -> list[Path]:
    out = [p for p in (root / "README.md", root / "AGENTS.MD") if p.is_file()]
    for folder, dirs, names in os.walk(root / "docs"):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        out += [Path(folder) / n for n in names if n.endswith(RENUMBER_SUFFIXES)]
    return out


def _rewrite(path: Path, subs: list[tuple[re.Pattern, str]]) -> bool:
    try:
        raw = long_path(path).read_bytes()
        text = raw.decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    new = text
    for pattern, repl in subs:
        new = pattern.sub(repl, new)
    if new == text:
        return False
    long_path(path).write_bytes(new.encode("utf-8"))
    return True


def renumber(root: Path = PROJECT_ROOT, base: str | None = None, dry_run: bool = False,
             base_names=None) -> str:
    """Give every fresh legacy id of this checkout a lane id; return the report.

    Fresh records: legacy record files whose number did not exist at the cut-over, and with
    ``base`` also files that the git ref does not have while it uses their number for another
    record. Fresh claims: numeric legacy claims above their area's cut-over mark.

    A record file is renamed and its id rewritten in its own text. Citations (``E1234``,
    ``E1234:fragment`` and links to the file) are rewritten in the map source of its area and,
    when no other record carries the number, in every Markdown and TOML file under ``docs/``
    plus the root README and AGENTS file. When the number is shared the other files are only
    listed, because a citation there may mean the other record. Claims work the same way.
    Generated map pages are rebuilt afterwards with ``knowledge_map build``.
    ``base_names``: the record file names of the base, when the caller already has them.
    """
    registry = record_ids.load_registry(root)
    if registry.legacy_records is None:
        raise MapError([f"{record_ids.REGISTRY_REL.as_posix()} is missing: nothing to renumber against"])
    evidence_dir = root / EVIDENCE_DIR_REL
    names = _top_level_records(root)
    areas = load_areas(root / SOURCES_DIR_REL)
    per_area = area_records(root, areas)
    fresh = set(record_ids.fresh_legacy_records(registry, names))
    if base and base_names is None:
        base_names = _git_lines(root, "ls-tree", "--name-only", f"{base}:{EVIDENCE_DIR_REL.as_posix()}")
    if base_names is not None:
        on_base = set(base_names)
        base_keys = {record_ids.file_key(n) for n in on_base} - {None}
        for name in names:
            key = record_ids.file_key(name)
            if name not in on_base and key in base_keys and len(key) == 4 \
                    and key not in registry.legacy_shared_records:
                fresh.add(name)
    shared = record_ids.shared_legacy_numbers(names)
    shared_keys = set(shared)
    lines: list[str] = []
    problems: list[str] = []
    for key, files in shared.items():
        if key not in registry.legacy_shared_records and not fresh.intersection(files):
            problems.append(f"legacy id E{key} names more than one record ({', '.join(files)}): "
                            "pass --base REF (the branch you merge into) so the newer one is known")
    taken: list[int] = []
    taken_claims: list[int] = []
    docs = _text_files(root)
    owner_of: dict[str, str] = {}
    for name in sorted(fresh):
        key = record_ids.file_key(name)
        owners = [area.name for area in areas if name in per_area[area.name]
                  and any(str(e).lstrip("-").split(":")[0] == f"E{key}"
                          for e in _as_list(area.data.get("meta", {}).get("records")))]
        owners = owners or [area.name for area in areas if name in per_area[area.name]]
        if len(owners) != 1:
            problems.append(f"record {name}: listed by {len(owners)} map areas "
                            f"({', '.join(owners) or 'none'}); list it in exactly one first")
        else:
            owner_of[name] = owners[0]
    if problems:
        raise MapError(problems)   # nothing has been written yet
    for name in sorted(fresh):
        key = record_ids.file_key(name)
        owners = [owner_of[name]]
        _, number, _ = allocate(owners[0], root, taken)
        taken.append(number)
        new_name = f"{number}{name[len(key):]}" if name[len(key)] == "-" else f"{number}-{name.split('-', 1)[1]}"
        token = re.compile(rf"(?<![A-Za-z0-9])E{key}(?::([a-z0-9-]+))?(?![A-Za-z0-9])")
        bare = re.compile(rf"(?<![A-Za-z0-9])E{key}(?![:A-Za-z0-9])")

        def cite(match, name=name, key=key, number=number):
            # A qualified citation that names the other record of a shared number stays.
            qualifier = match.group(1)
            return match.group(0) if qualifier and qualifier not in name[len(key):] else f"E{number}"

        subs = [(re.compile(re.escape(name)), new_name), (token, cite)]
        link_only = subs[:1]
        source = root / SOURCES_DIR_REL / f"{owners[0]}.toml"
        wide = key not in shared_keys
        lines.append(f"E{key} -> E{number}  {name} -> {new_name}"
                     + ("" if wide else "  (number shared: citations outside "
                        f"{owners[0]}.toml are listed, not rewritten)"))
        if dry_run:
            continue
        _rewrite(evidence_dir / name, subs)
        os.replace(long_path(evidence_dir / name), long_path(evidence_dir / new_name))
        for path in docs:
            if path == evidence_dir / name:
                continue
            if wide or path == source:
                _rewrite(path, subs)
            elif record_ids.file_key(path.name) == key and path.parent == evidence_dir:
                continue   # the other record that carries this number
            elif _rewrite(path, link_only) or bare.search(_read_text(path)):
                lines.append(f"  review: {path.relative_to(root).as_posix()} cites E{key}")
    for area in areas:
        for cid in record_ids.fresh_legacy_claims(registry, area.name, _area_claim_ids([area])[area.name]):
            _, _, number = allocate(area.name, root, taken, taken_claims)
            taken_claims.append(number)
            token = re.compile(rf"(?<![A-Za-z0-9]){cid}(?![A-Za-z0-9])")
            elsewhere = [a.name for a in areas if a.name != area.name and cid in _area_claim_ids([a])[a.name]]
            lines.append(f"{cid} -> C{number}  ({area.name}.toml)"
                         + (f"  (id also in {', '.join(elsewhere)}.toml: other files are listed, "
                            "not rewritten)" if elsewhere else ""))
            if dry_run:
                continue
            for path in docs:
                if not elsewhere or path == area.source:
                    _rewrite(path, [(token, f"C{number}")])
                elif path.suffix != ".toml" or path.parent != area.source.parent:
                    if token.search(_read_text(path)):
                        lines.append(f"  review: {path.relative_to(root).as_posix()} cites {cid}")
    if not lines:
        return "no fresh legacy ids\n"
    tail = "dry run: nothing written\n" if dry_run else \
        "next: git add -A docs && python -m tools.research.knowledge_map build\n"
    return "\n".join(lines) + "\n" + tail


# ---------------------------------------------------------------------- CLI

def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build", help="validate sources and write docs/map outputs")
    ck = sub.add_parser("check", help="validate sources and fail if outputs are stale")
    ck.add_argument("--base", metavar="REF",
                    help="also fail if a record or claim id added here is already used on the "
                         "git ref REF (for example upstream/main) for something else")
    q = sub.add_parser("query", help="look up an entity, address, word, or E-ID")
    q.add_argument("term")
    q.add_argument("--short", action="store_true",
                   help="per match only the header, frontier State and record ids (F-098)")
    q.add_argument("--limit", type=int, metavar="N", help="print only the first N matches")
    t = sub.add_parser("todo", help="list records still waiting for a deep review")
    t.add_argument("area", nargs="?", help="limit to one area")
    parser.add_argument("--no-cache", action="store_true",
                        help="do not read or write artifacts/cache/knowledge-map (slower, always fresh)")
    n = sub.add_parser("next-ids", help="next free evidence and claim IDs (not a reservation)")
    n.add_argument("--area", default="qemu-a6700", help="map source area (default qemu-a6700)")
    n.add_argument("--series", type=int, help=argparse.SUPPRESS)  # legacy option, ignored
    rn = sub.add_parser("renumber", help="give every fresh legacy id (records and claims added "
                        "after the cut-over) a lane id and rewrite its citations")
    rn.add_argument("--base", metavar="REF",
                    help="also convert records this checkout adds whose number the git ref REF "
                         "already uses for another record")
    rn.add_argument("--dry-run", action="store_true", help="print the plan, write nothing")
    ln = sub.add_parser("lanes", help="list the id lanes; --init writes the cut-over data")
    ln.add_argument("--init", action="store_true",
                    help="freeze the legacy ids of this checkout and give every map area a lane")
    ln.add_argument("--reset-claim-marks", action="store_true",
                    help="with --init: also set each area's claim mark to its current highest")
    fd = sub.add_parser("find", help="paths whose name holds an E-id or run name (records, gates, "
                        "notes, runs, a6700-boot artifacts; names only, fast) (F-145)")
    fd.add_argument("term")
    fd.add_argument("--depth", type=int, default=3, help="folder depth per place (default 3)")
    d = sub.add_parser("debt", help="measure cross-area claim-ID reuse against the frozen baseline")
    d.add_argument("--write", action="store_true",
                   help="rewrite SHARED_CLAIM_IDS in this module and legacy_shared_records in "
                        "docs/map/id-lanes.toml from the measured sources (both may only shrink)")
    args = parser.parse_args(argv)
    global USE_CACHE
    USE_CACHE = not args.no_cache
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")  # titles may hold characters a legacy console lacks
    try:
        if args.command == "build":
            for path, text in generate().items():
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("w", encoding="utf-8", newline="\n") as handle:
                    handle.write(text)
                print(path.relative_to(PROJECT_ROOT).as_posix())
            return 0
        if args.command == "check":
            stale = stale_outputs()
            if stale:
                for path in stale:
                    print(f"stale: {path.relative_to(PROJECT_ROOT).as_posix()}", file=sys.stderr)
                print("run: python -m tools.research.knowledge_map build", file=sys.stderr)
                return 1
            if args.base:
                clashes = base_ref_problems(args.base)
                if clashes:
                    raise MapError(clashes)
            print("knowledge map OK")
            return 0
        if args.command == "todo":
            sys.stdout.write(todo(args.area))
            return 0
        if args.command == "next-ids":
            sys.stdout.write(next_ids(args.area))
            return 0
        if args.command == "renumber":
            sys.stdout.write(renumber(base=args.base, dry_run=args.dry_run))
            return 0
        if args.command == "lanes":
            if args.init:
                sys.stdout.write(init_lanes(reset_claim_marks=args.reset_claim_marks))
                return 0
            registry = record_ids.load_registry(PROJECT_ROOT)
            for lane in sorted(registry.lanes.values(), key=lambda lane: lane.id):
                print(f"{lane.id}  {lane.area}  (legacy claims up to C{lane.legacy_claim_max})")
            return 0
        if args.command == "find":
            hits = find_names(args.term, depth=args.depth)
            real = [h for h in hits if "not visible" not in h]
            print("\n".join(hits) if hits else "")
            if not real:
                print(f"not found: {args.term}")
            return 0 if real else 1
        if args.command == "debt":
            areas = load_areas(PROJECT_ROOT / SOURCES_DIR_REL)
            if args.write:
                frozen = baseline_from_shared(shared_claim_ids(areas))
                path = Path(__file__).resolve()
                path.write_text(replace_baseline_constant(path.read_text(encoding="utf-8"), frozen),
                                encoding="utf-8")
                print(f"rewrote SHARED_CLAIM_IDS in {path.name}: "
                      f"{sum(len(ids.split()) for ids in frozen.values())} ids, "
                      f"{len(frozen)} area sets")
            sys.stdout.write(debt_report(areas))
            report, value = shared_record_report()
            if args.write:
                write_shared_record_baseline(PROJECT_ROOT, value)
                report, _ = shared_record_report()
            sys.stdout.write(report)
            return 0
        sys.stdout.write(query(args.term, short=args.short, limit=args.limit))
        return 0
    except MapError as exc:
        for problem in exc.problems:
            print(f"error: {problem}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
