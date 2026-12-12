#!/usr/bin/env python3
"""Verify four complete original descriptor and drive-number functions."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import pack

from tools.research import elf_entry_witness_located as entries
from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import libmpr_m9r_alternate_flow as flow
from tools.research.libmpr_mp4_writers import require
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_wfs_accessor_boundary as wfs

EVIDENCE = "E9860"
LEDGER = scope.MAP / "wfs-returning-neighbors.json"
LEDGER_SHA256 = "412f6a3ea3e9e36d533d152bf0d72f2be888571b1f12cb40e0134ce3d366cf21"
POINTER_GETTER = 0x492A14
DESCRIPTOR_WRAPPER = 0x49E0B8
DRIVE_NUMBER = 0x7C76C8
DRIVE_SELECTOR = 0x7C76F8
FALLBACK_LITERAL = 0x492A28
FALLBACK_VALUE = 0xB1565D
DRIVE_TABLE_LITERAL = 0x7C76DC
DRIVE_TABLE = 0xB13174
ROWS = {
    # Index bounds may include original literals and unowned post-return padding.
    POINTER_GETTER: (60, 8, "bl 0x00493676"),
    DESCRIPTOR_WRAPPER: (22, 9, "bl 0x0037dd1c"),
    DRIVE_NUMBER: (48, 8, "bl 0x007c956e"),
    DRIVE_SELECTOR: (44, 16, "bl 0x007c7786"),
}
OMITTED = {DRIVE_SELECTOR: {0x7C770E, 0x7C7710}}


def static_rows(image: linked.LinkedImage, database: Path, map_dir: Path) -> dict:
    index = specs.RowIndex(specs.LIBRARIES["libmpr"], image.target.data, database)
    abi = specs.ElfImage(image.target.data)
    abi.place_set = set(abi.relative_places)
    _, historical = ob.read_ledger(map_dir)
    history = {int(row[0], 16): row for row in historical}
    sources = ob.earlier_decompiled_overlays(map_dir, historical)
    proven = {int(address, 16) for address in flow.proven_addresses(map_dir, historical)}
    linked_index, linked_rows = linked.read_internal_ledger(map_dir)
    require(linked_index["evidence"] == "E2751", "The earlier linked internal index differs")
    linked_owner_rows = {int(row[0], 16): row for row in linked_rows
                         if int(row[0], 16) in (POINTER_GETTER, DRIVE_NUMBER)}
    result = {}
    for start, (size, count, witness) in ROWS.items():
        require(index.internal(start) and index.domain(start) == "M9R" and index.extent(start) == size
                and start not in proven, "A distinct indexed M9R function differs")
        entries.check_witness(image, abi, start, witness)
        cfg = linked.decode_row(image, start, start + size)
        insns = cfg["insns"]
        addresses = sorted(insns)
        body = b"".join(image.read(pc, insns[pc]) for pc in addresses)
        digest = sha256(body).hexdigest()
        require(len(addresses) == count and not cfg["indirect_calls"] and not cfg["tails"],
                "Unexpected original operation count or call shape")
        if start in (POINTER_GETTER, DRIVE_NUMBER):
            prior = linked_owner_rows[start]
            require(prior[1:4] == ["D", witness, count] and prior[6] == digest,
                    "The earlier linked internal ownership digest differs")
            source = "E2751"
        elif start == DESCRIPTOR_WRAPPER:
            require(f"{start:#010x}" in sources["E9651"] and history[start][2:4] == [size, count]
                    and digest.startswith(history[start][7]), "The E9651 wrapper index or prior differs")
            source = "E9651"
        else:
            raw_digest = sha256(image.read(start, size)).hexdigest()
            require(history[start][1:3] == ["D", size] and raw_digest.startswith(history[start][7]),
                    "The E0885 selector index or prior differs")
            source = "E0885"
        result[start] = {"entry_rva": start, "indexed_size": size, "prior": "DECOMPILED",
                         "prior_evidence": source, "witness": witness, "body_sha256": digest,
                         "body_bytes": len(body), "own_sites": addresses,
                         "direct_targets": sorted(cfg["calls"].values()),
                         "unreachable_predicated_sites": sorted(OMITTED.get(start, ()))}
    return result


def trace(m, start, known):
    own = [pc for pc in m.trace if pc in known[start]["own_sites"]]
    return {"own_sites": own, "trace_sha256": sha256(pack(f"<{len(m.trace)}I", *m.trace)).hexdigest(),
            "instructions": len(m.trace)}


def pointer_value(m, variant):
    return {"null": 0, "mapped": m.base + FALLBACK_VALUE, "unmapped": 0x0BAD0000,
            "high": 0xFFFFFFFF, "one": 1}[variant]


def pointer_row(m, known, variant, wrapper):
    word = pointer_value(m, variant)
    source = m.reserve(0x160)
    m.put(source + 0x144, word)
    expected = word or m.base + FALLBACK_VALUE
    captured = []
    output = None
    if wrapper:
        start = DESCRIPTOR_WRAPPER
        owner = m.reserve(0x10)
        m.put(owner + 4, source)
        output = wfs.guest_data(m, b"\xA7" * 60) + 8
        def see_input(cpu, _pc, _size, _user):
            captured.append((cpu.reg_read(m.arm.UC_ARM_REG_R0), cpu.reg_read(m.arm.UC_ARM_REG_R1)))
        hook = m.uc.hook_add(m.unicorn.UC_HOOK_CODE, see_input,
                             begin=m.base + wfs.DESCRIPTOR, end=m.base + wfs.DESCRIPTOR)
        try:
            status = m.call(start, (owner, output))
        finally:
            m.uc.hook_del(hook)
        require(status == 0 and m.trace[-1] == 0x49E0CC and captured == [(expected, output)]
                and m.trace.count(POINTER_GETTER) == 1 and m.trace.count(wfs.DESCRIPTOR) == 1
                and m.read(output - 8, 60) == b"\xA7" * 8 + bytes(27) + b"\xA7" + bytes(16) + b"\xA7" * 8
                and m.word(owner + 4) == source, "Original descriptor wrapper projection differs")
    else:
        start = POINTER_GETTER
        require(m.call(start, (source,)) == expected and m.trace[-1] == 0x492A24,
                "Original source pointer selection differs")
    require(m.word(source + 0x144) == word, "Original pointer data changed")
    result = {"variant": variant, "receiver_field_zero": word == 0, "literal_rva": FALLBACK_LITERAL,
              "fallback_value_rva": FALLBACK_VALUE,
              "selected": "original-literal" if word == 0 else "exact-input"} | trace(m, start, known)
    if output is not None:
        result |= {"return_status": 0, "output_extent": 44, "unchanged_offset": 0x1B,
                   "output_sha256": sha256(m.read(output, 44)).hexdigest()}
    return result


def drive_number_row(m, known, input_code):
    status = m.call(DRIVE_NUMBER, (0x0BAD0000, input_code))
    expected = input_code if input_code <= 4 else 0
    require(status == expected and m.trace[-1] == 0x7C76D8, "Original drive-number result differs")
    return {"input_code": input_code, "return_status": status} | trace(m, DRIVE_NUMBER, known)


def drive_selector_row(m, known, variant):
    captured = []
    def see_code(cpu, _pc, _size, _user):
        fp = cpu.reg_read(m.arm.UC_ARM_REG_R7)
        captured.append(m.word(fp + 0x20))
    hook = m.uc.hook_add(m.unicorn.UC_HOOK_CODE, see_code, begin=m.base + 0x7C7706, end=m.base + 0x7C7706)
    try:
        status = m.call(DRIVE_SELECTOR, (0x0BAD0000, pointer_value(m, variant)))
    finally:
        m.uc.hook_del(hook)
    require(status == 0 and captured == [0] and m.trace[-1] == 0x7C771C
            and m.trace.count(wfs.DESCRIPTOR) == 1 and not OMITTED[DRIVE_SELECTOR].intersection(m.trace)
            and m.trace.count(0x7C7714) == 1, "Original selector fallback or descriptor word differs")
    return {"variant": variant, "descriptor_drive_code": 0, "unsigned_index_after_subtract": 0xFFFFFFFF,
            "return_status": status} | trace(m, DRIVE_SELECTOR, known)


def replay_layout(m, known, reverse):
    variants = ("null", "mapped", "unmapped", "high", "one")
    codes = (0, 1, 2, 3, 4, 5, 6, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
    ordered_variants = tuple(reversed(variants)) if reverse else variants
    ordered_codes = tuple(reversed(codes)) if reverse else codes
    require(m.word(m.base + FALLBACK_LITERAL) == m.base + FALLBACK_VALUE
            and m.word(m.base + DRIVE_TABLE_LITERAL) == m.base + DRIVE_TABLE
            and m.read(m.base + DRIVE_TABLE, 20) == pack("<5I", 0, 1, 2, 3, 4),
            "Original linked fallback pointer or drive-number table differs")
    results = {
        POINTER_GETTER: [pointer_row(m, known, variant, False) for variant in ordered_variants],
        DESCRIPTOR_WRAPPER: [pointer_row(m, known, variant, True) for variant in ordered_variants],
        DRIVE_NUMBER: [drive_number_row(m, known, code) for code in ordered_codes],
        DRIVE_SELECTOR: [drive_selector_row(m, known, variant) for variant in ordered_variants],
    }
    for start, cases in results.items():
        visited = {pc for case in cases for pc in case["own_sites"]}
        require(visited == set(known[start]["own_sites"]) - OMITTED.get(start, set()),
                "Original case coverage or proven unsupported predicate differs")
    return {f"{start:#010x}": sorted(rows, key=lambda row: row.get("variant", row.get("input_code")))
            for start, rows in sorted(results.items())}


def build(tree: Path, database: Path, map_dir: Path, reverse: bool) -> dict:
    require(sha256((map_dir / wfs.LEDGER.name).read_bytes()).hexdigest() == wfs.LEDGER_SHA256,
            "The complete E9857 descriptor provider identity differs")
    target = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    known = static_rows(target, database, map_dir)
    results = {}
    for base in reversed(wfs.BASES) if reverse else wfs.BASES:
        machine = wfs.Machine(tree, base)
        results[f"{base:#010x}"] = replay_layout(machine, known, reverse)
    require(results[f"{wfs.BASES[0]:#010x}"] == results[f"{wfs.BASES[1]:#010x}"],
            "Original replay changed when relocated")
    return {"schema": "libmpr-wfs-returning-neighbors-v1", "evidence": EVIDENCE,
            "image_sha256": target.target.sha256, "e9857_ledger_sha256": wfs.LEDGER_SHA256,
            "substituted_calls": 0, "host_file_operations_serviced": 0,
            "functions": list(known.values()), "layouts": results}


def grade_plan(tree: Path, database: Path, ledger: Path, map_dir: Path = scope.MAP) -> dict:
    raw = ledger.read_bytes()
    require(sha256(raw).hexdigest() == LEDGER_SHA256, "The original E9860 replay ledger differs")
    receipts = json.loads(raw)
    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    rows = static_rows(image, database, map_dir)
    require(receipts["image_sha256"] == image.target.sha256 and receipts["evidence"] == EVIDENCE
            and receipts["substituted_calls"] == receipts["host_file_operations_serviced"] == 0
            and receipts["functions"] == list(rows.values()),
            "The original linked ownership, replay identity or scope differs")
    for base in wfs.BASES:
        layout = receipts["layouts"][f"{base:#010x}"]
        require(set(layout) == {f"{entry:#010x}" for entry in ROWS} and
                all({pc for case in layout[f"{entry:#010x}"] for pc in case["own_sites"]} ==
                    (set(row["own_sites"]) - OMITTED.get(entry, set())) for entry, row in rows.items()),
                "The proved original instruction coverage differs")
    shard = json.loads((map_dir / "shards/M9R_residue.json").read_bytes())
    counts = shard["functions"]
    require(shard["image_sha256"] == image.target.sha256 and
            sum(counts[grade] for grade in ("unmapped", "located", "decompiled", "spec_ready")) == counts["total"],
            "M9R shard identity or counts differ")
    marker = {"state": "SPEC_READY", "evidence": [EVIDENCE]}
    markers = {f"{entry:#010x}": marker for entry in ROWS}
    known = [counts["states"].get(address) for address in markers]
    applied = known == [marker] * len(markers)
    require(applied or known == [None] * len(markers), "A function grade marker conflicts")
    move = 0 if applied else len(markers)
    return {"evidence": EVIDENCE, "shard": "M9R", "already_applied": applied, "states": markers,
            "before": {key: counts[key] for key in ("decompiled", "spec_ready")},
            "after": {"decompiled": counts["decompiled"] - move, "spec_ready": counts["spec_ready"] + move}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "plan"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=wfs.DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if args.command == "plan":
        print(json.dumps(grade_plan(args.tree, args.db, args.ledger), indent=2, sort_keys=True))
        return
    rendered = (json.dumps(build(args.tree, args.db, scope.MAP, args.reverse), indent=2, sort_keys=True) + "\n").encode()
    if args.command == "build":
        args.ledger.write_bytes(rendered)
    else:
        require(sha256(rendered).hexdigest() == LEDGER_SHA256 and args.ledger.read_bytes() == rendered,
                "The E9860 rebuilt neighbor ledger differs")
    print(f"{EVIDENCE} {args.command.upper()} {sha256(rendered).hexdigest()}")


if __name__ == "__main__":
    main()
