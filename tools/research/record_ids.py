"""Evidence and claim id forms: legacy four-digit ids and lane ids.

Two checkouts that each take "the next free number" pick the same number, because the next
free number is read from one checkout. A lane id removes that for work in different map
areas: every map area owns a two-digit lane, and the lane is part of the id.

* legacy: ``E0468`` / ``C9383`` and the file ``0468-<slug>.md``. Every id that existed at the
  cut-over stays valid and is never renamed.
* lane: ``E`` or ``C`` plus seven digits ``LLNNNNN``: lane ``LL`` (10..99) and a sequence
  ``NNNNN`` (00001..99999), for example ``E6700001`` and the file ``6700001-<slug>.md``.

A lane id is a plain number of at least 1000000, so it never equals a legacy number and every
place that compares or sorts ids keeps working.

The registry ``docs/map/id-lanes.toml`` names the lane of every map area and freezes the
legacy ids that existed at the cut-over. ``knowledge_map check`` enforces the rules below,
``knowledge_map next-ids`` allocates and ``knowledge_map renumber`` converts fresh legacy
ids. Standard library only; other tools share these definitions.
"""
from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

#: Digits of an id inside a larger pattern: seven (lane) is tried before four (legacy).
NUM = r"(?:[1-9]\d{6}|\d{4})"

#: A record file name. Legacy names may carry a letter suffix (``0407b1-...``); a lane name is
#: exactly seven digits and a hyphen. Group 1 is the lane number, group 2 the legacy number.
RECORD_FILE_RE = re.compile(r"^(?:([1-9]\d{6})(?=-)|(\d{4})[a-z0-9]*)-.+\.md$")
CLAIM_NUMBER_RE = re.compile(r"^C(\d+)$")
LANE_CLAIM_RE = re.compile(r"^C([1-9]\d{6})$")

LANE_MIN, LANE_MAX = 10, 99
SEQ_SPAN = 100000            # sequences 00001..99999 per lane
LANE_FLOOR = LANE_MIN * SEQ_SPAN

REGISTRY_REL = Path("docs") / "map" / "id-lanes.toml"


def file_key(name: str) -> str | None:
    """The digit string of an evidence file name (``0468`` or ``6700001``), or None."""
    match = RECORD_FILE_RE.match(name)
    return (match.group(1) or match.group(2)) if match else None


def file_number(name: str) -> int | None:
    key = file_key(name)
    return int(key) if key else None


def is_lane_number(number: int) -> bool:
    return number >= LANE_FLOOR


def lane_of(number: int) -> int | None:
    """The lane of a lane number, None for a legacy number."""
    return number // SEQ_SPAN if is_lane_number(number) else None


def lane_number(lane: int, seq: int) -> int:
    return lane * SEQ_SPAN + seq


def format_eid(number: int) -> str:
    """``E0468`` for a legacy number, ``E6700001`` for a lane number."""
    return f"E{number:04d}"


def next_in_lane(lane: int, used_numbers) -> int | None:
    """The next free number in ``lane`` given every number in use, None when the lane is full."""
    top = max((n for n in used_numbers if lane_of(n) == lane), default=lane_number(lane, 0))
    return None if top % SEQ_SPAN >= SEQ_SPAN - 1 else top + 1


# ------------------------------------------------------------------ number sets

def parse_number_set(text: str) -> set[int] | None:
    """``"0001-0904 2787 2790-2808"`` to a set of ints; None when malformed."""
    out: set[int] = set()
    for part in text.split():
        match = re.fullmatch(r"(\d{4})(?:-(\d{4}))?", part)
        if not match:
            return None
        low = int(match.group(1))
        high = int(match.group(2) or match.group(1))
        if high < low:
            return None
        out.update(range(low, high + 1))
    return out


def format_number_set(numbers) -> str:
    """The compact range form of ``parse_number_set``."""
    parts: list[str] = []
    run: list[int] = []
    for n in sorted(set(numbers)) + [None]:
        if run and n is not None and n == run[-1] + 1:
            run.append(n)
            continue
        if run:
            parts.append(f"{run[0]:04d}" if len(run) == 1 else f"{run[0]:04d}-{run[-1]:04d}")
        run = [n] if n is not None else []
    return " ".join(parts)


# ------------------------------------------------------------------ registry

@dataclass(frozen=True)
class Lane:
    id: int
    area: str
    #: Highest numeric legacy claim id (``C<n>``) the area had at the cut-over.
    legacy_claim_max: int = 0


@dataclass
class Registry:
    lanes: dict[int, Lane] = field(default_factory=dict)
    #: Legacy record numbers that existed at the cut-over. None: no registry, nothing enforced.
    legacy_records: frozenset[int] | None = None
    #: Legacy numbers that named more than one record at the cut-over (frozen debt).
    legacy_shared_records: frozenset[str] = frozenset()
    problems: list[str] = field(default_factory=list)

    def lanes_of(self, area: str) -> list[Lane]:
        return sorted((lane for lane in self.lanes.values() if lane.area == area),
                      key=lambda lane: lane.id)

    def legacy_claim_max(self, area: str) -> int | None:
        lanes = self.lanes_of(area)
        return max(lane.legacy_claim_max for lane in lanes) if lanes else None


def parse_registry(text: str, name: str = REGISTRY_REL.as_posix()) -> Registry:
    """Parse the registry text; malformed content is reported in ``problems``."""
    registry = Registry()
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        registry.problems.append(f"{name}: {exc}")
        return registry
    records = data.get("legacy_records", "")
    parsed = parse_number_set(records) if isinstance(records, str) else None
    if parsed is None:
        registry.problems.append(f"{name}: legacy_records must be space-separated four-digit "
                                 "numbers or ranges (0001-0904)")
        parsed = set()
    registry.legacy_records = frozenset(parsed)
    shared = data.get("legacy_shared_records", "")
    if not isinstance(shared, str) or any(not re.fullmatch(r"\d{4}", s) for s in shared.split()):
        registry.problems.append(f"{name}: legacy_shared_records must be space-separated "
                                 "four-digit numbers")
    else:
        registry.legacy_shared_records = frozenset(shared.split())
    rows = data.get("lane", [])
    for row in rows if isinstance(rows, list) else []:
        lane_id = row.get("id") if isinstance(row, dict) else None
        if not isinstance(lane_id, int) or isinstance(lane_id, bool) \
                or not LANE_MIN <= lane_id <= LANE_MAX:
            registry.problems.append(f"{name}: lane id {lane_id!r} is not an integer in "
                                     f"{LANE_MIN}..{LANE_MAX}")
            continue
        if lane_id in registry.lanes:
            registry.problems.append(f"{name}: lane {lane_id} is registered twice; "
                                     "the newer row takes another free number")
            continue
        area = row.get("area")
        if not isinstance(area, str) or not area:
            registry.problems.append(f"{name}: lane {lane_id} needs an area (a map source name)")
            continue
        claim_max = row.get("legacy_claim_max", 0)
        if not isinstance(claim_max, int) or isinstance(claim_max, bool) \
                or not 0 <= claim_max < LANE_FLOOR:
            registry.problems.append(f"{name}: lane {lane_id}: legacy_claim_max must be a "
                                     "legacy claim number (0 when the area has none)")
            claim_max = 0
        registry.lanes[lane_id] = Lane(lane_id, area, claim_max)
    return registry


def load_registry(root: Path) -> Registry:
    """The registry of a checkout. Without the file there are no lanes and nothing is enforced."""
    path = root / REGISTRY_REL
    if not path.is_file():
        return Registry()
    return parse_registry(path.read_text(encoding="utf-8"))


# --------------------------------------------------------------------- rules

def shared_legacy_numbers(names) -> dict[str, list[str]]:
    """Legacy numbers carried by more than one record file: {number: sorted file names}."""
    by_number: dict[str, list[str]] = {}
    for name in names:
        match = RECORD_FILE_RE.match(name)
        if match and match.group(2):
            by_number.setdefault(match.group(2), []).append(name)
    return {key: sorted(files) for key, files in sorted(by_number.items()) if len(files) > 1}


def fresh_legacy_records(registry: Registry, names) -> list[str]:
    """Legacy record files whose number did not exist at the cut-over."""
    if registry.legacy_records is None:
        return []
    out = []
    for name in sorted(set(names)):
        match = RECORD_FILE_RE.match(name)
        if match and match.group(2) and int(match.group(2)) not in registry.legacy_records:
            out.append(name)
    return out


def fresh_legacy_claims(registry: Registry, area: str, claims) -> list[str]:
    """Numeric legacy claim ids of ``area`` above its cut-over mark."""
    mark = registry.legacy_claim_max(area)
    if mark is None:
        return []
    out = []
    for cid in claims:
        match = CLAIM_NUMBER_RE.match(str(cid))
        if match and not LANE_CLAIM_RE.match(str(cid)) and int(match.group(1)) > mark:
            out.append(str(cid))
    return out


def id_problems(registry: Registry, record_names, area_records: dict[str, list[str]],
                area_claims: dict[str, list[str]]) -> list[str]:
    """Every violation of the id rules in one checkout.

    ``record_names``: top-level evidence file names. ``area_records``: area name to the record
    file names it lists. ``area_claims``: area name to its claim ids. A checkout without a
    registry has no rules.
    """
    if registry.legacy_records is None and not registry.problems:
        return []
    problems = list(registry.problems)
    lanes = registry.lanes
    names = sorted(set(record_names))
    hint = "`python -m tools.research.knowledge_map renumber` converts it"

    # 0. Every map area has a lane, and a lane names a real area.
    for area in sorted(area_claims):
        if not registry.lanes_of(area):
            problems.append(f"map area {area} has no id lane: add a [[lane]] row with a free "
                            f"number to {REGISTRY_REL.as_posix()}")
    for lane in sorted(lanes.values(), key=lambda lane: lane.id):
        if lane.area not in area_claims:
            problems.append(f"{REGISTRY_REL.as_posix()}: lane {lane.id} names area "
                            f"{lane.area}, which has no map source")

    # 1. A lane id names exactly one record, and that record is listed by its lane's area.
    by_lane_number: dict[str, list[str]] = {}
    for name in names:
        match = RECORD_FILE_RE.match(name)
        if match and match.group(1):
            by_lane_number.setdefault(match.group(1), []).append(name)
    for key, files in sorted(by_lane_number.items()):
        number = int(key)
        lane = lanes.get(lane_of(number))
        if lane is None:
            problems.append(f"record {files[0]}: lane {lane_of(number)} is not registered in "
                            f"{REGISTRY_REL.as_posix()}")
        elif not any(f in area_records.get(lane.area, []) for f in files):
            problems.append(f"record {files[0]}: lane {lane.id} belongs to map area {lane.area}, "
                            "which does not list this record")
        if number % SEQ_SPAN == 0:
            problems.append(f"record {files[0]}: sequence 00000 is not used; start at 00001")
        if len(files) > 1:
            problems.append(f"lane id E{key} names more than one record ({', '.join(files)}); "
                            f"a lane id is never shared ({hint})")

    # 2. A legacy record number must have existed at the cut-over.
    for name in fresh_legacy_records(registry, names):
        problems.append(f"record {name}: E{file_key(name)} is a new legacy id; new records take "
                        f"a lane id from `knowledge_map next-ids` ({hint})")

    # 3. A legacy number may be shared only where the frozen baseline says so.
    for key, files in shared_legacy_numbers(names).items():
        if key not in registry.legacy_shared_records:
            problems.append(f"legacy id E{key} names more than one record ({', '.join(files)}); "
                            f"only one of them existed at the cut-over ({hint})")

    # 4. Claims: a lane claim sits in its lane's area; a numeric legacy claim is not new.
    for area, claims in sorted(area_claims.items()):
        for cid in claims:
            match = LANE_CLAIM_RE.match(str(cid))
            if not match:
                continue
            lane = lanes.get(lane_of(int(match.group(1))))
            if lane is None:
                problems.append(f"{area}.toml: claim {cid}: lane {lane_of(int(match.group(1)))} "
                                f"is not registered in {REGISTRY_REL.as_posix()}")
            elif lane.area != area:
                problems.append(f"{area}.toml: claim {cid} uses lane {lane.id}, which belongs to "
                                f"map area {lane.area}")
        for cid in fresh_legacy_claims(registry, area, claims):
            problems.append(f"{area}.toml: claim {cid} is a new legacy id (the area's cut-over "
                            f"mark is C{registry.legacy_claim_max(area)}); new claims take a "
                            f"lane id from `knowledge_map next-ids` ({hint})")
    return problems


def base_clashes(local_records, base_records, local_claims: dict[str, list[str]],
                 base_claims: dict[str, list[str]], excused=frozenset()) -> list[str]:
    """Ids this checkout adds that another ref already uses for something else.

    ``*_records``: top-level evidence file names. ``*_claims``: area name to claim ids. A record
    clashes when its number exists on the base under another file name and the file itself is
    not on the base; a claim clashes when the base defines the id in another area only.
    ``excused``: legacy numbers already accepted as shared (the frozen baseline).
    """
    problems: list[str] = []
    base_names = set(base_records)
    base_by_key: dict[str, list[str]] = {}
    for name in sorted(base_names):
        key = file_key(name)
        if key:
            base_by_key.setdefault(key, []).append(name)
    for name in sorted(set(local_records) - base_names):
        key = file_key(name)
        if key and key in base_by_key and key not in excused:
            problems.append(f"record {name}: E{key} is already used on the base by "
                            f"{', '.join(base_by_key[key])}")
    base_owner: dict[str, set[str]] = {}
    for area, claims in base_claims.items():
        for cid in claims:
            base_owner.setdefault(str(cid), set()).add(area)
    for area, claims in sorted(local_claims.items()):
        known = set(map(str, base_claims.get(area, [])))
        for cid in claims:
            cid = str(cid)
            if cid not in known and cid in base_owner:
                problems.append(f"{area}.toml: claim {cid} is already used on the base in "
                                f"{', '.join(sorted(base_owner[cid]))}.toml")
    return problems
