"""Verify new M9R Thumb entries through original guarded branch tables."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter, defaultdict
from heapq import heappop, heappush
import json
from pathlib import Path
import struct
import sys

from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research.cpmap_shards import atomic_write
from tools.research import libmpr_m9r_arm_mode as arm_mode
from tools.research import libmpr_m9r_entry_chains as direct
from tools.research import libmpr_m9r_pcode as bounded
from tools.research import libmpr_m9r_unwind_entries as unwind
from tools.research import libmpr_object_replay as history
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9833"
SCHEMA = "libmpr-m9r-guarded-tables-v1"
LEDGER = bounded.MAP / "bounded-pcode-guarded-tables.jsonl"
EARLIER_OWNERSHIP = "guarded-table-earlier-ownership.json"
EARLIER_OWNERSHIP_SHA256 = "fff313e291495b5d5fbeae858a15624353c09b3958cf9d8123102419caa0ed3f"
LEDGER_SHA256 = "4ae9e04a570675d272538864dd4d6aa947051da5b3c986cca2b721192f0735f4"
CFG_SHA256 = "a34a92cee58671b33d0672f1ff9e10439e6bab44040ba94577427b8dee4073b0"
PATHS_SHA256 = "fc005d5861a6a4cc5d74bfa731dd521421b199743fad6b13e919a757fd6b4afb"
PCODE_SHA256 = "0bd8843b876f27e8d3e75ea093989ec47aa971996ea1c8652dc6ba4b1c5d52de"
CONTROL_SHA256 = "70dd6630b993ad978d2cf885e90cdde3baed45f5464a0f8cd50a3ce8c423e6bd"
RESERVATIONS_SHA256 = "2f442019b86714e56b590857d0af92827d200df1276d253ba5ba6902c4d00a9a"
ROWS = 600
LIMIT = 128


def unconditional(ins, arm):
    return ins.cc in (arm.ARM_CC_AL, arm.ARM_CC_INVALID)


def raw_cmp(original: xref.Image, ins: xref.Insn) -> tuple[int, int] | None:
    code = original.read(ins.addr, ins.size)
    first, = struct.unpack_from("<H", code)
    if ins.size == 2 and first & 0xF800 == 0x2800:
        return (first >> 8) & 7, first & 0xFF
    if ins.size != 4 or first & 0xFBF0 != 0xF1B0:
        return None
    second, = struct.unpack_from("<H", code, 2)
    if second & 0xFF00 != 0x0F00 or first & 0x0400:
        return None
    return first & 15, second & 0xFF


def checked_table(decoder, flow, at, predecessors, predecessors_at_end):
    arm, ins = decoder.A, flow.insns[at]
    if not unconditional(ins, arm) or ins.size != 4:
        return None
    first, second = struct.unpack("<HH", decoder.image.read(at, 4))
    if first != 0xE8DF or second & 0xFFE0 != 0xF000 or second & 15 in (13, 15):
        return None
    width = 2 if second & 0x10 else 1
    index = second & 15
    op = arm.ARM_INS_TBH if width == 2 else arm.ARM_INS_TBB
    if ins.insn_id != op or not ins.operands or ins.operands[0][:3] != ("mem", 15, index):
        return None
    guard = predecessors_at_end.get(at)
    if guard is None or guard.insn_id != arm.ARM_INS_B or guard.cc != arm.ARM_CC_HI:
        return None
    compare = predecessors_at_end.get(guard.addr)
    if compare is None or compare.insn_id != arm.ARM_INS_CMP or not unconditional(compare, arm):
        return None
    if predecessors[at] != {guard.addr} or predecessors[guard.addr] != {compare.addr}:
        return None
    parsed = raw_cmp(decoder.image, compare)
    if parsed is None or parsed[0] != index or not 1 <= parsed[1] < LIMIT:
        return None
    if compare.operands != (("reg", index), ("imm", parsed[1])):
        return None
    check = direct.decode_transfer(decoder.image, guard.addr, guard.size)
    if check is None or guard.operands != (("imm", check[1]),):
        return None
    # The condition field itself must encode unsigned HI, not just a branch with
    # the expected displacement. The fall-through therefore bounds the index.
    guard_code = decoder.image.read(guard.addr, guard.size)
    if guard.size == 2:
        guard_word, = struct.unpack("<H", guard_code)
        if guard_word & 0xFF00 != 0xD800:
            return None
    else:
        guard_first, guard_second = struct.unpack("<HH", guard_code)
        if guard_first & 0x03C0 != 0x0200 or guard_second & 0xD000 != 0x8000:
            return None
    start = at + 4
    end = start + (parsed[1] + 1) * width
    if end > flow.end or start <= check[1] < end:
        return None
    if any(place in decoder.image.relocs for place in range(start - 3, end)):
        return None
    code = decoder.image.read(start, end - start)
    if len(code) != end - start:
        return None
    offsets = code if width == 1 else [offset for offset, in struct.iter_unpack("<H", code)]
    destinations = tuple(sorted({start + 2 * offset for offset in offsets}))
    if any(not end <= dest < flow.end for dest in destinations):
        return None
    return destinations, [at, compare.addr, guard.addr, start, end, width, parsed[1], check[1]]


def source_edges(decoder, start, end):
    flow = decoder.decode(start, end, True)
    arm = decoder.A
    preceding = defaultdict(set)
    preceding_end = {}
    for ins in flow.insns.values():
        preceding_end[ins.addr + ins.size] = ins
        for successor in ins.succs:
            preceding[successor].add(ins.addr)
    paths = [(0, start, ())]
    witnessed = set()
    occupied = set()
    edges = []
    accepted_tables = {}
    stopping = (arm.ARM_INS_UDF, arm.ARM_INS_BKPT, arm.ARM_INS_SVC, arm.ARM_INS_HVC, arm.ARM_INS_SMC)
    while paths:
        _, pc, table_path = heappop(paths)
        ins = flow.insns.get(pc)
        if ins is None or pc in witnessed:
            continue
        halfwords = set(range(pc, pc + ins.size, 2))
        if occupied.intersection(halfwords):
            return [], Counter({"source-overlap": 1})
        occupied.update(halfwords)
        following = ins.succs
        if ins.insn_id in stopping:
            following = ()
        elif ins.insn_id in (arm.ARM_INS_TBB, arm.ARM_INS_TBH):
            table = checked_table(decoder, flow, pc, preceding, preceding_end)
            if table is not None:
                successors, contract = table
                accepted_tables[pc] = (contract, successors)
                for target in successors:
                    next_path = table_path + (tuple(contract),)
                    heappush(paths, (len(next_path), target, next_path))
                witnessed.add(pc)
                continue
            following = (pc + ins.size,) if not unconditional(ins, arm) else ()
        elif ins.insn_id in (arm.ARM_INS_B, arm.ARM_INS_BL) and ins.operands and ins.operands[0][0] == "imm":
            target = ins.operands[0][1]
            kind = "call" if ins.insn_id == arm.ARM_INS_BL else "tail"
            if direct.decode_transfer(decoder.image, pc, ins.size) != (kind, target):
                raise ValueError(f"{pc:#x}: raw original branch and Capstone do not agree")
            if kind == "call" or not start <= target < end:
                edges.append((target, pc, kind, table_path, ()))
        witnessed.add(pc)
        for target in following:
            heappush(paths, (len(table_path), target, table_path))
    table_spans = []
    for contract, destinations in accepted_tables.values():
        low, high = contract[3:5]
        if (any(low <= address < high for address in occupied)
                or any(target not in witnessed for target in destinations)
                or any(low < prior_high and high > prior_low for prior_low, prior_high in table_spans)):
            return [], Counter({"table-data-overlap": 1})
        table_spans.append((low, high))
    return sorted(edges), Counter({"guarded-tables": len(accepted_tables)})


def closure(decoder, index, roots, remaining, fixed=None):
    known = dict(roots)
    pending = set(roots)
    allowed = set(fixed or ())
    summary = Counter()
    wave = 0
    while pending:
        wave += 1
        bounds = fixed or sorted({*index.starts, *known, index.text_high})
        incoming = {}
        for start in sorted(pending):
            if len(decoder._cache) > 1024:
                decoder._cache.clear()
            end = bounds[bisect_right(bounds, start)]
            edges, stats = source_edges(decoder, start, end)
            summary.update(stats)
            for dest, site, kind, tables, pointer in edges:
                if not index.text_low <= dest < index.text_high or dest & 1 or dest in known:
                    continue
                if fixed is not None and dest not in allowed:
                    continue
                incoming.setdefault(dest, [kind, start, site, tables, pointer])
        known.update(incoming)
        print(f"{'fixed' if fixed else 'discover'} {wave}: {len(pending)} sources, {len(incoming)} targets, "
              f"{len(remaining.intersection(incoming))} new remaining rows", file=sys.stderr, flush=True)
        pending = set(incoming)
    return known, summary


def remaining_rows(map_dir: Path, prior: list[list], reserved: dict) -> set[str]:
    held = direct.remaining_rows(map_dir, prior) - direct.recorded_addresses(map_dir, prior)
    return held.difference(f"{address:#010x}" for address in reserved["starts"])


def audit_earlier_ownership(index, proven: dict, roots: dict, prior: list[list]) -> bytes:
    direct_entries = {int(address, 16) for address in direct.recorded_addresses(bounded.MAP, prior)}
    arm_entries = {int(address, 16) for address in arm_mode.recorded_addresses(bounded.MAP, prior)}
    if direct_entries & arm_entries:
        raise ValueError("Earlier grades overlap before the ownership audit")
    assigned = dict.fromkeys(direct_entries, direct.EVIDENCE) | dict.fromkeys(arm_entries, arm_mode.EVIDENCE)
    off_index = set(proven) - index.rows.keys()
    overlaps = []
    for address in sorted(off_index):
        owner = index.starts[bisect_right(index.starts, address) - 1]
        if owner not in assigned or not owner < address < owner + index.extent(owner):
            continue
        path = []
        cursor = address
        while cursor not in roots:
            label, caller, pc, table_path, pointer = proven[cursor]
            path.append([cursor, label, caller, pc, table_path, pointer])
            cursor = caller
        path.append([cursor, *roots[cursor]])
        path.reverse()
        overlaps.append({"owner": owner, "end": owner + index.extent(owner), "interior_entry": address,
                         "witness": path, "table_ancestry": any(step[4] for step in path[1:]),
                         "previous_grade_evidence": assigned[owner]})
    counts = {"prior": len(assigned), "all-witnessed": len(proven), "nonindexed-witnesses": len(off_index),
              "overlaps": len(overlaps), "overlaps-with-table-ancestry": sum(row["table_ancestry"] for row in overlaps)}
    output = {"counts": counts, "overlaps": overlaps, "e9828_sha256": arm_mode.LEDGER_SHA256,
              "e9827_sha256": direct.LEDGER_SHA256}
    return bounded.line(output).encode("ascii")


def withdrawn_addresses(map_dir: Path, evidence: str) -> set[str]:
    path = map_dir / EARLIER_OWNERSHIP
    if not path.exists():
        return set()
    raw = bounded.read_lf(path)
    if bounded.sha256(raw) != EARLIER_OWNERSHIP_SHA256:
        raise ValueError("The original earlier-ownership audit receipt differs")
    audit = json.loads(raw)
    return {f"{row['owner']:#010x}" for row in audit["overlaps"] if row["previous_grade_evidence"] == evidence}


def census(tree: Path, database: Path, cfg: Path, paths: Path,
           reserved: dict, jobs: int = 6, ownership: Path | None = None,
           earlier_ownership: Path | None = None) -> dict:
    if any(output is not None and output.exists() for output in (cfg, paths, ownership, earlier_ownership)):
        raise ValueError("Choose new output paths for the original CFG and ancestry receipts")
    _, prior = history.read_ledger(bounded.MAP)
    remaining = {int(address, 16) for address in remaining_rows(bounded.MAP, prior, reserved)}
    linked_image = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    index = specs.RowIndex(direct.LIBRARY, linked_image.target.data, database)
    original = xref.Image(linked_image.target.data)
    decoder = xref.FlowDecoder(original)
    roots = direct.image_roots(linked_image, index, tree, database, prior, jobs)
    discovered, _ = closure(decoder, index, roots, remaining)
    partition = sorted({*index.starts, *discovered, index.text_high})
    proven, stats = closure(decoder, index, roots, remaining, partition)
    if earlier_ownership is not None:
        receipt = audit_earlier_ownership(index, proven, roots, prior)
        if bounded.sha256(receipt) != EARLIER_OWNERSHIP_SHA256:
            raise ValueError("The replayed earlier indexed ownership audit differs")
        with earlier_ownership.open("xb") as stream:
            stream.write(receipt)
    counts = Counter({"remaining": len(remaining), "all-witnessed": len(proven), "roots": len(roots)})
    witnesses = []
    ownership_refusals = []
    with cfg.open("x", encoding="utf-8", newline="\n") as stream:
        for address in sorted(remaining.intersection(proven).difference(roots)):
            path = []
            at = address
            while at not in roots:
                kind, source, site, tables, pointer = proven[at]
                path.append([at, kind, source, site, tables, pointer])
                at = source
            path.append([at, *roots[at]])
            path.reverse()
            if not any(step[4] for step in path[1:]):
                counts["only-direct"] += 1
                continue
            counts["mode-witnessed-table"] += 1
            extent = index.extent(address)
            interior = partition[bisect_right(partition, address)]
            if extent != interior - address:
                if interior in index.rows or interior not in proven:
                    raise ValueError(f"{address:#x}: refused extent has no verified non-indexed interior entry")
                ownership_refusals.append({"va": address, "end": address + extent,
                                           "interior_entry": interior, "proof": proven[interior]})
                counts["contained-reachable-entry"] += 1
                continue
            try:
                row = linked.decode_row(linked_image, address, address + extent)
            except linked.leaf.Reject as reject:
                counts[reject.reason] += 1
                continue
            body = b"".join(original.read(pc, length) for pc, length in sorted(row["insns"].items()))
            row.update(va=address, size=extent, witness=path, body_sha256=bounded.sha256(body))
            stream.write(bounded.line(row))
            witnesses.append({"va": address, "mechanism": "table", "path": path})
            counts["candidate-table"] += 1
    output = {"counts": counts, "sources": stats, "mode": "tables", "witnesses": witnesses}
    with paths.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(bounded.line(output))
    if bounded.sha256(bounded.read_lf(cfg)) != CFG_SHA256 or bounded.sha256(bounded.read_lf(paths)) != PATHS_SHA256:
        raise ValueError("The fixed original table census differs from the E9833 pins")
    if ownership is not None:
        with ownership.open("x", encoding="utf-8", newline="\n") as stream:
            for refused in ownership_refusals:
                stream.write(bounded.line(refused))
    return dict(counts)


def check_reservations(reserved: dict) -> None:
    raw = bounded.line(reserved).encode("utf-8")
    if bounded.sha256(raw) != RESERVATIONS_SHA256:
        raise ValueError("The prior ownership and A32 reservation addresses differ")


def read_ledger(path: Path) -> tuple[dict, list[list]]:
    raw = bounded.read_lf(path)
    if bounded.sha256(raw) != LEDGER_SHA256:
        raise ValueError("Unexpected E9833 guarded-table decompilation ledger")
    header, *rows = map(json.loads, raw.splitlines())
    if (header["evidence"] != EVIDENCE or header["schema"] != SCHEMA
            or header["image_sha256"] != direct.LIBRARY.image_sha256 or header["rows"] != ROWS):
        raise ValueError("Invalid E9833 guarded-table identity")
    check_reservations(header["reservations"])
    return header, rows


def graded_addresses(map_dir: Path, prior: list[list]) -> set[str]:
    path = map_dir / LEDGER.name
    if not path.exists():
        return set()
    header, rows = read_ledger(path)
    addresses = [row[0] for row in rows]
    if (len(addresses) != ROWS or addresses != sorted(set(addresses))
            or not remaining_rows(map_dir, prior, header["reservations"]).issuperset(addresses)):
        raise ValueError("Invalid E9833 original guarded-table grade membership")
    return set(addresses)


def apply(map_dir: Path = bounded.MAP) -> int:
    from tools.research import libmpr_m9r_vtable_entries as vtable_entries

    _, prior = history.read_ledger(map_dir)
    before = len(arm_mode.remaining_rows(map_dir, prior) - arm_mode.graded_addresses(map_dir, prior))
    moved = len(graded_addresses(map_dir, prior))
    typed = len(vtable_entries.graded_addresses(map_dir, prior))
    path = map_dir / "shards" / bounded.SHARD
    shard = json.loads(path.read_bytes())
    functions = shard["functions"]
    if history.has_current_m9r_amendment(map_dir, prior, functions):
        return 0
    withdrawn = len(withdrawn_addresses(map_dir, direct.EVIDENCE) | withdrawn_addresses(map_dir, arm_mode.EVIDENCE))
    if moved and withdrawn != 15:
        raise ValueError("The guarded-table overlay requires the complete earlier-ownership audit")
    if not functions["unmapped"] and functions["located"] in (before - moved, before - moved - typed):
        return 0
    if functions["unmapped"] or functions["located"] not in (before, before - withdrawn):
        raise ValueError("The M9R pre-promotion grades differ from the guarded-table census")
    advanced = functions["located"] - (before - moved)
    functions["located"] -= advanced
    functions["decompiled"] += advanced
    atomic_write(path, json.dumps(shard, indent=2) + "\n")
    return advanced


def verify_original_dispatch(tree: Path, paths: Path, ledger: Path) -> dict:
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
    import unicorn
    from unicorn import arm_const as arm

    _, rows = read_ledger(ledger)
    accepted = {int(row[0], 16) for row in rows}
    raw_paths = bounded.read_lf(paths)
    if bounded.sha256(raw_paths) != PATHS_SHA256:
        raise ValueError("The original guarded ancestry differs before replay")
    ancestry = json.loads(raw_paths)["witnesses"]
    tables = {tuple(table) for row in ancestry if row["va"] in accepted
              for step in row["path"][1:] for table in step[4]}
    if len(tables) != 113:
        raise ValueError("The original guarded-table cohort differs")
    raw = (tree / "nflasha15_unpacked/lib/libmpr.so").read_bytes()
    if bounded.sha256(raw) != direct.LIBRARY.image_sha256:
        raise ValueError("The original libmpr image differs")
    image = xref.Image(raw)
    text = image.sections[".text"]
    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    decoder.detail = True
    cpu = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)
    cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
    first = text.addr & ~0xFFF
    limit = (text.addr + text.size + 0xFFF) & ~0xFFF
    cpu.mem_map(first, limit - first, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
    cpu.mem_write(text.addr, image.read(text.addr, text.size))
    trace = []

    def observe(_cpu, pc, _width, _data):
        trace.append(pc)

    cpu.hook_add(unicorn.UC_HOOK_CODE, observe)
    counts = Counter()
    receipts = []
    for table, compare, guard, base, end, width, maximum, default in sorted(tables):
        instruction, = decoder.disasm(image.read(compare, guard - compare), compare)
        if instruction.mnemonic not in ("cmp", "cmp.w") or instruction.operands[1].imm != maximum:
            raise ValueError(f"{compare:#x}: original guard compare differs")
        register = instruction.reg_name(instruction.operands[0].reg).upper()
        selections = []
        for value in (*range(maximum + 1), maximum + 1, 0xFFFFFFFF):
            trace.clear()
            cpu.reg_write(arm.UC_ARM_REG_CPSR, 0x10)
            cpu.reg_write(getattr(arm, "UC_ARM_REG_" + register), value)
            if value <= maximum:
                cell = base + value * width
                if cell + width > end:
                    raise ValueError(f"{table:#x}: table cell exceeds the verified source boundary")
                target = base + 2 * int.from_bytes(image.read(cell, width), "little")
                expected_path = [compare, guard, table]
                counts["table"] += 1
            else:
                target = default
                expected_path = [compare, guard]
                counts["default"] += 1
            cpu.emu_start(compare | 1, target, count=3)
            if cpu.reg_read(arm.UC_ARM_REG_PC) != target or trace != expected_path:
                raise ValueError(f"{table:#x}/{value:#x}: original guarded dispatch differs")
            selections.append([value, target])
        receipts.append([table, compare, guard, width, maximum, default, selections])
    digest = bounded.sha256(json.dumps(receipts, separators=(",", ":")).encode("ascii"))
    if digest != CONTROL_SHA256:
        raise ValueError("The original guarded dispatch receipts differ")
    return dict(counts)


def write_compact(cfg: Path, paths: Path, pcode: Path, reserved: dict) -> bytes:
    check_reservations(reserved)
    if bounded.sha256(bounded.read_lf(pcode)) != PCODE_SHA256:
        raise ValueError("Unexpected original Ghidra high-p-code receipt")
    raw_paths = bounded.read_lf(paths)
    if bounded.sha256(raw_paths) != PATHS_SHA256:
        raise ValueError("Unexpected original Thumb guarded-table ancestry")
    outcomes, rows = bounded.records(cfg, pcode, CFG_SHA256)
    ancestry = json.loads(raw_paths)
    witnesses = {row["va"]: row["path"] for row in ancestry["witnesses"]}
    accepted = {row[0] for row in rows}
    _, prior = history.read_ledger(bounded.MAP)
    if len(accepted) != ROWS or not accepted <= remaining_rows(bounded.MAP, prior, reserved):
        raise ValueError("The accepted rows differ from the E9833-disjoint holdouts")
    tables = Counter()
    seen = set()
    for address in accepted:
        used = {tuple(table) for step in witnesses[int(address, 16)][1:] for table in step[4]}
        if not used:
            raise ValueError(f"{address}: no validated guarded table in the source path")
        seen.update(used)
    for table in seen:
        tables["TBB" if table[5] == 1 else "TBH"] += 1
    header = {"evidence": EVIDENCE, "schema": SCHEMA, "image_sha256": direct.LIBRARY.image_sha256,
              "cfg_sha256": CFG_SHA256, "paths_sha256": PATHS_SHA256, "pcode_sha256": PCODE_SHA256,
              "reservations": reserved, "rows": len(rows), "verdicts": outcomes,
              "census": ancestry["counts"], "tables": tables}
    records = [bounded.line(header)]
    for row in rows:
        digest = bounded.sha256(bounded.line(witnesses[int(row[0], 16)]).encode("utf-8"))
        records.append(bounded.line([*row, digest]))
    return "".join(records).encode("utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("apply")
    control = commands.add_parser("control")
    control.add_argument("--paths", type=Path, required=True)
    control.add_argument("--tree", type=Path, default=scope.DEV)
    control.add_argument("--ledger", type=Path, default=LEDGER)
    scan = commands.add_parser("census")
    scan.add_argument("--cfg", type=Path, required=True)
    scan.add_argument("--paths", type=Path, required=True)
    scan.add_argument("--ownership", type=Path)
    scan.add_argument("--earlier-ownership", type=Path)
    scan.add_argument("--ledger", type=Path, default=LEDGER)
    scan.add_argument("--database", type=Path, default=direct.DATABASE)
    scan.add_argument("--tree", type=Path, default=scope.DEV)
    scan.add_argument("--jobs", type=int, default=6)
    for action in ("record", "verify"):
        command = commands.add_parser(action)
        command.add_argument("--cfg", type=Path, required=True)
        command.add_argument("--pcode", type=Path, required=True)
        command.add_argument("--paths", type=Path, required=True)
        command.add_argument("--ledger", type=Path, default=LEDGER)
        if action == "record":
            command.add_argument("--reservations", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.command == "apply":
        print(f"{EVIDENCE}: net {apply()} additional DECOMPILED rows")
    elif args.command == "control":
        print(json.dumps(verify_original_dispatch(args.tree, args.paths, args.ledger), sort_keys=True))
    elif args.command == "census":
        header, _ = read_ledger(args.ledger)
        counts = census(args.tree, args.database, args.cfg, args.paths, header["reservations"],
                        args.jobs, args.ownership, args.earlier_ownership)
        print(json.dumps(counts, sort_keys=True))
    else:
        if args.command == "verify":
            header, _ = read_ledger(args.ledger)
            reserved = header["reservations"]
        else:
            reserved = json.loads(args.reservations.read_bytes())
        generated = write_compact(args.cfg, args.paths, args.pcode, reserved)
        if args.command == "verify":
            if bounded.sha256(generated) != LEDGER_SHA256 or bounded.read_lf(args.ledger) != generated:
                raise ValueError("The compact ledger differs from the original guarded-table proof")
        else:
            with args.ledger.open("xb") as stream:
                stream.write(generated)
        print(f"{EVIDENCE}: {ROWS} decompiled M9R rows, sha256 {bounded.sha256(generated)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
