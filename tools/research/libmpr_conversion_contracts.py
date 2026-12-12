"""Verify stock MprCnv conversions and their diagnostic-ring outputs."""
from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
import json
from pathlib import Path
import struct

from tools.research import cpmap_shards
from tools.research import elf_leaf_specs as specs
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9832"
LEDGER = scope.MAP / "conversion-output-contracts.jsonl"
LEDGER_SHA256 = "f2626f761e6ce704a7b78556114fc8fc4e73568c0052e47bfcb1b20c25682711"
SHARDS = {"M2E": "M2E_ifo_metadata_chapters.json", "M9R": "M9R_residue.json"}
BASES = (0x02000000, 0x06000000)
DESTINATION = ring.SOURCE_ARENA + 0x100
SOURCE = ring.SOURCE_ARENA + 0x200
MARK = 0xA7A7A7A7
GUARD = b"\xA7" * 4
RING_FILL = b"\xC7"
ENUMS = {
    0x873B70: (1, MARK, 0x873B8C), 0x873DC8: (1, MARK, 0x873DE4),
    0x8738F0: (11, 11, 0x87394C), 0x873B90: (11, 11, 0x873BEC),
    0x873950: (3, 0, 0x873984), 0x873BF0: (3, 0, 0x873C24),
}
RESUME = {
    0x8737F8: (0x873844, 0x873848, 0x87384C, 0x873850, 0x873854, 0x873858),
    0x87385C: (0x8738B4, 0x8738B8, 0x8738BC, 0x8738C0, 0x8738C4, 0x8738C8),
}
ENTRY_ID_FORWARD = 0x873470
ENTRY_ID_REVERSE = 0x8734CC
PLAY_METADATA = 0x873DE8
ENTRIES = ENUMS.keys() | RESUME.keys() | {ENTRY_ID_FORWARD, ENTRY_ID_REVERSE, PLAY_METADATA}


@dataclass(frozen=True)
class Input:
    source: tuple[int, ...]
    result: tuple[int, ...]
    output: bytes = b""
    registers: tuple[int, int] = (DESTINATION, SOURCE)


def diagnostic(machine: ring.DiagnosticRing, literal: int) -> bytes:
    return machine.string(machine.word(literal))


def entry_id(machine: ring.DiagnosticRing, forward: bool) -> Iterator[Input]:
    reverse_categories = {0: 0, 1: 1, 2: 2, 4: 3}
    forward_categories = (0, 1, 2, 4)
    selectors = (0, 1, 2, 0xFFFFFFFF)
    categories = (0, 1, 2, 3, 4, 0xFFFFFFFF) if forward else (0, 1, 2, 3, 4, 5, 0xFFFFFFFF)
    for selector in selectors:
        for category in categories:
            serial = 0xAD21AB56 ^ selector
            media = 0x3241FE78 ^ category
            projected_selector = selector if selector <= 1 else 0
            if forward:
                output = diagnostic(machine, 0x8734C4) if selector > 1 else b""
                if category > 3:
                    output += diagnostic(machine, 0x8734C8)
                projected = forward_categories[category] if category < 4 else 0
                yield Input((selector, category, serial, media),
                            (projected_selector, projected, 0, 0, serial, media), output)
            else:
                for variant in (0, 1, 2):
                    output = diagnostic(machine, 0x87352C) if variant == 1 else b""
                    if selector > 1:
                        output += diagnostic(machine, 0x873530)
                    if category not in reverse_categories:
                        output += diagnostic(machine, 0x873534)
                    yield Input((selector, category, 0x89, variant, serial, media),
                                (projected_selector, reverse_categories.get(category, 0), serial, media), output)


def playback_metadata() -> Iterator[Input]:
    group = 0x4FFC00
    bits = tuple(1 << position for position in range(32))
    inputs = (0, *bits, 0xFFFFFFFF, 0x55555555, group, *(group ^ bit for bit in bits if group & bit))
    for present in (0, 1, 0xAB):
        for flags in inputs:
            projected = flags & 0xFFFBF
            if flags & group == group:
                projected |= group
            yield Input((0xAAAAAA00 | present, flags), (present, projected if present else 0))
    yield Input((), (MARK, MARK), registers=(0, 0))


def inputs(machine: ring.DiagnosticRing, va: int) -> Iterator[Input]:
    if va in ENUMS:
        maximum, fallback, literal = ENUMS[va]
        for selector in (*range(maximum + 2), 255, 0x80000000, 0xFFFFFFFF):
            if selector <= maximum:
                yield Input((selector,), (selector,))
            else:
                yield Input((selector,), (fallback,), diagnostic(machine, literal))
    elif va in (ENTRY_ID_FORWARD, ENTRY_ID_REVERSE):
        yield from entry_id(machine, va == ENTRY_ID_FORWARD)
    elif va in RESUME:
        a, b, c, d, e, f = (diagnostic(machine, literal) for literal in RESUME[va])
        output = a + b + c + b"64" + d + e + b"60" + f + a
        sample = tuple((0x91317A94 + number * 0x1234567) & 0xFFFFFFFF for number in range(16))
        for data in (tuple(range(16)), sample):
            yield Input(data, (*data[:15], 0 if va == 0x87385C else MARK), output)
    else:
        yield from playback_metadata()


def replay_case(machine: ring.DiagnosticRing, va: int, vector: Input, start: int,
                trace: Counter[int]) -> dict:
    put, read = machine.uc.mem_write, machine.uc.mem_read
    destination = struct.pack(f"<{len(vector.result)}I", *vector.result)
    source = struct.pack(f"<{len(vector.source)}I", *vector.source)
    put(DESTINATION - 4, GUARD * (len(vector.result) + 2))
    put(SOURCE - 4, GUARD + source + GUARD)
    put(ring.SHARED, ring.packed(0, 0, start, start))
    put(ring.SHARED + 0x10, RING_FILL * 0x400)
    put(ring.BUFFER, RING_FILL * ring.CAPACITY)
    trace.clear()
    status = machine.run_profile(va, "args-zero", args=vector.registers)
    if status != "R":
        raise ValueError(f"{va:#x}: the original converter stopped with {status}")
    expected_ring = bytearray(RING_FILL * ring.CAPACITY)
    for offset, byte in enumerate(vector.output):
        expected_ring[(start + offset) % ring.CAPACITY] = byte
    expected_indices = ring.packed(0, 0, start, (start + len(vector.output)) % ring.CAPACITY)
    if (read(DESTINATION - 4, len(destination) + 8) != GUARD + destination + GUARD
            or read(SOURCE - 4, len(source) + 8) != GUARD + source + GUARD):
        raise ValueError(f"{va:#x}: original typed result, source or guard differs")
    if (read(ring.SHARED, 16) != expected_indices or read(ring.BUFFER, ring.CAPACITY) != expected_ring
            or read(ring.SHARED + 0x10, 0x400) != RING_FILL * 0x400):
        raise ValueError(f"{va:#x}: original diagnostic ring or guard differs")
    return {"input": vector.source, "null_destination": vector.registers[0] == 0,
            "position": start, "destination_sha256": receipts.digest(destination),
            "output_bytes": len(vector.output), "output_sha256": receipts.digest(vector.output),
            "instruction_count": sum(trace.values())}


def layout(tree: Path, database: Path, base: int) -> tuple[str, list[dict]]:
    machine = ring.DiagnosticRing(tree, target_base=base)
    image = xref.Image(machine.image.target.data)
    index = receipts.index_rows(image, database, ENTRIES, symbol_prefix="_ZN6MprCnv")
    decoder = xref.FlowDecoder(image)
    trace = Counter()

    def observe(_cpu, pc, _width, _data):
        trace[pc - base] += 1

    machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, observe)
    rows = []
    for va, (size, symbol, domain) in index.items():
        flow = decoder.decode(va, va + size, True)
        seen = set()
        cases = []
        for vector in inputs(machine, va):
            positions = (17, ring.CAPACITY - 3) if vector.output else (17,)
            for start in positions:
                cases.append(replay_case(machine, va, vector, start, trace))
                seen.update(pc for pc in trace if va <= pc < va + size)
        if flow.unresolved_tables or seen != flow.insns.keys():
            raise ValueError(f"{va:#x}: the original converter CFG differs from covered instructions")
        body = b"".join(image.read(pc, insn.size) for pc, insn in sorted(flow.insns.items()))
        rows.append({"va": va, "size": size, "symbol": symbol, "function_shard": domain,
                     "instructions": len(seen), "body_sha256": receipts.digest(body), "cases": len(cases),
                     "results_sha256": receipts.digest(receipts.encode(cases))})
    return machine.image.set_sha256, rows


def build(tree: Path, database: Path, reverse: bool) -> bytes:
    runs = {}
    rows = None
    for base in reversed(BASES) if reverse else BASES:
        digest, result = layout(tree, database, base)
        if rows is not None and result != rows:
            raise ValueError("The original converter outcomes changed at the other layout")
        rows = result
        runs[str(base)] = digest
    header = {"evidence": EVIDENCE, "schema": "libmpr-conversion-contracts-v1",
              "image_sha256": specs.LIBRARIES["libmpr"].image_sha256, "linked_runs": runs,
              "rows": len(rows), "cases_per_layout": sum(row["cases"] for row in rows)}
    return b"\n".join(receipts.encode(row) for row in [header, *rows]) + b"\n"


def read_ledger(path: Path) -> bytes:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if receipts.digest(raw) != LEDGER_SHA256:
        raise ValueError(f"Unexpected {EVIDENCE} ledger SHA-256")
    return raw


def function_counts(map_dir: Path) -> Counter[str]:
    path = map_dir / LEDGER.name
    if not path.exists():
        return Counter()
    _, *rows = [json.loads(line) for line in read_ledger(path).splitlines()]
    return Counter(row["function_shard"] for row in rows)


def apply(ledger: Path, directory: Path) -> int:
    header, *rows = [json.loads(line) for line in read_ledger(ledger).splitlines()]
    pending = {}
    changed = 0
    for domain, filename in SHARDS.items():
        path = directory / filename
        shard = json.loads(path.read_bytes())
        if shard["domain"] != domain or shard["image_sha256"] != header["image_sha256"]:
            raise ValueError(f"The {domain} shard identity differs")
        entries = [row for row in rows if row["function_shard"] == domain]
        exports = {item["symbol"]: item for item in shard["exports"]}
        additions = 0
        for row in entries:
            item = exports[row["symbol"]]
            if int(item["vaddr"], 16) != row["va"] or item["size"] != row["size"]:
                raise ValueError(f"The {row['symbol']} identity differs")
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            if item["state"] != "DECOMPILED" or EVIDENCE in item["evidence"]:
                raise ValueError(f"The {row['symbol']} prior grade differs")
            item["state"] = "SPEC_READY"
            item["evidence"].append(EVIDENCE)
            additions += 1
        if not additions:
            continue
        functions = shard["functions"]
        if additions != len(entries) or functions["decompiled"] < additions:
            raise ValueError(f"The {domain} bounded export and function rows must advance together")
        functions["decompiled"] -= additions
        functions["spec_ready"] += additions
        pending[path] = json.dumps(shard, indent=2) + "\n"
        changed += additions
    for path, content in pending.items():
        cpmap_shards.atomic_write(path, content)
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify", "apply"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=receipts.DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--shards", type=Path, default=scope.MAP / "shards")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "apply":
        print(f"{EVIDENCE}: {apply(args.ledger, args.shards)} export and complete function rows updated")
        return 0
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite an existing receipt at {args.ledger}")
    if args.command == "verify":
        expected = read_ledger(args.ledger)
    observed = build(args.tree, args.db, args.reverse)
    if args.command == "verify":
        if observed != expected:
            raise ValueError("The original converter replay differs from the ledger")
    else:
        cpmap_shards.atomic_write(args.ledger, observed.decode("ascii"))
    print(f"{EVIDENCE}: {len(ENTRIES)} exact original export contracts, sha256 {receipts.digest(observed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
