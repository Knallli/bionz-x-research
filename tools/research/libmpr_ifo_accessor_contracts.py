"""Verify distinct stock MP4 and XAVC IFO accessor constructors and updates."""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sqlite3
from struct import pack, pack_into

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from capstone.arm_const import ARM_OP_IMM

from tools.research import cpmap_shards
from tools.research import libmpr_export_contracts as exports
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_mp4_writers as replay
from tools.research import libmpr_object_replay as history
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9851"
SCHEMA = "libmpr-ifo-accessor-contracts-v1"
LEDGER = scope.MAP / "ifo-accessor-contracts.jsonl"
LEDGER_SHA256 = "20804aea00974dc01740766dce3df37e33d3d9f762f9bdc3715158d643f0f048"
IMAGE = "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"
STRNCAT_GOT = 0xC08A28
UPDATE_SIZE = 38
GUARD = b"\xD3" * 8
FILL = b"\xA7" * 0x60
INPUTS = (b"\0", b"PAL\0tail", b"NTSC720P60\0rec", b"0123456789ab\0", b"0123456789ABCDEFGHIJ\0", b"High\x80Ascii\xF0\0")
SYSTEMS = (0, 1, 2, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
LIFECYCLES = (((1, 4), (0, 1)), ((0, 1), (1, 4)))
LEGACY_CALLS = (
    (0x7BB7FC, 0x84913C), (0x7BCD0A, 0x84838C), (0x848406, 0x84D024),
    (0x848416, 0x84CFD0), (0x84CFFA, 0x83F540), (0x84D046, 0x850598), (0x83D6F6, 0x26DE3E),
)
LEGACY_DISPATCH = (
    (0xB21B30, 0xB1EF60, 0xB1EF6C, 0x83D6BC, "mp4Ifo_AVISequence"),
    (0xB256D8, 0xB2530C, 0xB252FA, 0x84FA00, "mp4Ifo_Sequence"),
)


@dataclass(frozen=True)
class Accessor:
    cpp_class: str
    update: int
    vtable: int
    constructor: int
    constructor_size: int
    constructor_instructions: int
    copy_size: int

    @property
    def symbol(self) -> str:
        return f"_ZN{len(self.cpp_class)}{self.cpp_class}12UpdateParamsEN3MPR8TvSystemEPc"


ACCESSORS = (
    Accessor("MMgrMp4IfoAcsr", 0x7BBA3C, 0xB10918, 0x7BBA64, 0x40, 23, 0x30),
    Accessor("MMgrXavcIfoAcsr", 0x7C1430, 0xB11D20, 0x7C1458, 0x48, 27, 0x28),
)
SHARDS = {"M2E": "M2E_ifo_metadata_chapters.json", "M9R": "M9R_residue.json"}
PRIOR_COUNTS = {"M2E": (120, 50), "M9R": (30_309, 1_217)}
PROMOTED = {"state": "SPEC_READY", "evidence": [EVIDENCE]}


def require(value, message):
    if not value:
        raise ValueError(message)


def upload(machine, address, data):
    machine.uc.mem_write(address - len(GUARD), GUARD + bytes(data) + GUARD)


def guarded(machine, address, data):
    return machine.read(address - len(GUARD), len(data) + 2 * len(GUARD)) == GUARD + bytes(data) + GUARD


def run_constructor(machine, accessor, owner, source, links, variant):
    config = bytes((0x40 + variant + index * 3) & 0xFF for index in range(0x40))
    upload(machine, source, config)
    upload(machine, owner, FILL)
    uses_xavc_layout = accessor.copy_size == 0x28
    expected = bytearray(FILL)
    pack_into("<6I", expected, 0, machine.base + accessor.vtable, links[3], links[0], links[1], links[2], 0)
    expected[0x18:0x18 + accessor.copy_size] = config[:accessor.copy_size]
    pack_into("<I", expected, 0x48, 0)
    if uses_xavc_layout:
        expected[0x40] = 0
        pack_into("<III", expected, 0x44, links[4], 0, 0)
    stack = tuple(links[2:5] if uses_xavc_layout else links[2:4])
    result = machine.call(accessor.constructor, (owner, links[0], source, links[1]), stack)
    require(result == owner and guarded(machine, owner, expected) and guarded(machine, source, config),
            "Original constructor fields, result or guards differ")
    require(machine.trace.count(0x7AF838) == machine.trace.count(0x193D88) == 1,
            "Original accessor constructor providers did not execute")
    normalized = bytearray(expected[4:])
    stable_links = [pointer - links[0] + 0x100 if pointer else 0 for pointer in links]
    pack_into("<4I", normalized, 0, stable_links[3], stable_links[0], stable_links[1], stable_links[2])
    if uses_xavc_layout:
        pack_into("<I", normalized, 0x40, stable_links[4])
    report = {"case": variant, "copied_bytes": accessor.copy_size, "context_links_supplied": bool(variant % 2),
              "instructions": len(machine.trace), "owner_fields_sha256": receipts.digest(normalized)}
    return bytes(expected), report


def run_update(machine, entry, owner, source, previous, system, index, libc_rva):
    text = INPUTS[index].ljust(64, b"\xE7")
    content = text.split(b"\0", 1)[0][:12] + b"\0"
    expected = bytearray(previous)
    expected[0x18:0x18 + len(content)] = content
    expected[0x25] = int(system == 1)
    upload(machine, source, text)
    result = machine.call(entry, (owner, system, source))
    require(result == owner + 0x18 and guarded(machine, owner, expected) and guarded(machine, source, text),
            "Original update result, owner bytes or guards differ")
    require(machine.trace.count(0x33F554) == machine.trace.count(0x192274) == machine.trace.count(0x2000000 + libc_rva) == 1,
            "The original strncat handoff or provider entry differs")
    report = {"system": system, "input_index": index, "copied_bytes": len(content) - 1,
              "system_flag": int(system == 1), "instruction_count": len(machine.trace),
              "owner_bytes_sha256": receipts.digest(expected[4:])}
    return bytes(expected), report


def verify_accessor(machine, accessor, reverse):
    base, entry = machine.base, accessor.update
    raw = machine.image.target.data
    decoded = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    linked = machine.image.places[base + STRNCAT_GOT]
    require(linked.get("symbol") == "strncat" and linked.get("provider") == "libc.so.6", "Original C provider differs")
    libc_rva = (linked["value"] & ~1) - machine.libc.base
    require(libc_rva == 0x5E380, "Original strncat entry differs")
    update_code = machine.read(base + entry, UPDATE_SIZE)
    update_instructions = list(decoded.disasm(update_code, entry))
    require(len(update_instructions) == 14 and sum(ins.size for ins in update_instructions) == UPDATE_SIZE,
            "Original update decode is incomplete")
    low, high = accessor.constructor, accessor.constructor + accessor.constructor_size
    ctor_code = machine.read(base + low, accessor.constructor_size)
    raw_ctor = raw[low:high]
    require(raw_ctor[:-4] == ctor_code[:-4] and raw_ctor[-4:] == pack("<I", accessor.vtable)
            and ctor_code[-4:] == pack("<I", base + accessor.vtable), "Original constructor relocation differs")
    ctor_instructions = set()
    for ins in decoded.disasm(ctor_code[:-4], low):
        ctor_instructions.add(ins.address)
        if ins.mnemonic.startswith("pop") and "pc" in ins.op_str:
            break
    require(len(ctor_instructions) == accessor.constructor_instructions, "Original constructor decode differs")

    owner = machine.reserve(len(FILL) + 2 * len(GUARD)) + len(GUARD)
    source = machine.reserve(0x40 + 2 * len(GUARD)) + len(GUARD)
    opaque = [machine.reserve(0x10) for _ in range(5)]
    ctor_cases = {}
    for variant in (reversed(range(4)) if reverse else range(4)):
        links = opaque if variant % 2 else [0] * len(opaque)
        record, case = run_constructor(machine, accessor, owner, source, links, variant)
        require({pc for pc in machine.trace if low <= pc < high} == ctor_instructions,
                "Original constructor body coverage differs")
        require(machine.word(owner) == base + accessor.vtable
                and machine.word(machine.word(owner) + 0x10) == base + entry + 1,
                "The constructed original receiver's update slot differs")
        ctor_cases[variant] = case
        if variant == 0:
            initial = record

    owned = set()
    update_cases = {}
    vectors = list(product(SYSTEMS, range(len(INPUTS))))
    for system, index in reversed(vectors) if reverse else vectors:
        upload(machine, owner, initial)
        _, report = run_update(machine, entry, owner, source, initial, system, index, libc_rva)
        owned.update(pc for pc in machine.trace if entry <= pc < entry + UPDATE_SIZE)
        update_cases[system, index] = report
    require(owned == {ins.address for ins in update_instructions}, "Original update body coverage differs")

    lifecycle_cases = {}
    orders = reversed(LIFECYCLES) if reverse else LIFECYCLES
    for order in orders:
        # Both updates run on the same live receiver. The second keeps the first update's tail bytes.
        previous, _ = run_constructor(machine, accessor, owner, source, [0] * len(opaque), 0)
        dispatch = (machine.word(machine.word(owner) + 0x10) & ~1) - base
        require(dispatch == entry, "Original receiver dispatched another updater")
        lifecycle_cases[order] = []
        for system, index in order:
            previous, case = run_update(machine, dispatch, owner, source, previous, system, index, libc_rva)
            lifecycle_cases[order].append(case)
    return {
        "symbol": accessor.symbol, "export": entry, "export_size": UPDATE_SIZE, "vtable": accessor.vtable,
        "body_sha256": receipts.digest(update_code), "libc_rva": libc_rva, "owned_instructions": sorted(owned),
        "constructor": {"entry": low, "size": accessor.constructor_size, "body_sha256": receipts.digest(raw_ctor),
                        "owned_instructions": sorted(ctor_instructions), "cases": [ctor_cases[i] for i in range(4)]},
        "updates": [update_cases[k] for k in sorted(update_cases)],
        "lifecycles": [lifecycle_cases[k] for k in LIFECYCLES],
    }


def legacy_selection(machine) -> dict:
    """Check the separate original legacy MP4 dispatch in the linked image."""
    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    decoder.detail = True
    base = machine.base
    for pc, target in LEGACY_CALLS:
        insn, = decoder.disasm(machine.read(base + pc, 4), pc, count=1)
        require(insn.mnemonic == "bl" and insn.operands[0].type == ARM_OP_IMM and insn.operands[0].imm == target,
                f"Original legacy MP4 handoff differs at {pc:#x}")
    for table, typeinfo, name, gps, cpp_class in LEGACY_DISPATCH:
        expected = f"{len(cpp_class)}{cpp_class}\0".encode("ascii")
        require(machine.word(base + table - 4) == base + typeinfo and machine.word(base + typeinfo + 4) == base + name
                and machine.read(base + name, len(expected)) == expected and machine.word(base + table + 0x64) == base + gps + 1,
                "Original legacy MP4 dynamic type or GPS provider slot differs")
    return {"direct_calls": LEGACY_CALLS, "gps_slot": 0x64,
            "typed_vtables": [list(values[:4]) for values in LEGACY_DISPATCH]}


def build(tree: Path, reverse: bool) -> dict:
    layouts = []
    legacy = []
    for base in reversed(replay.BASES) if reverse else replay.BASES:
        machine = replay.Machine(tree, base)
        require(receipts.digest(machine.image.target.data) == IMAGE, "Original libmpr image differs")
        family = reversed(ACCESSORS) if reverse else ACCESSORS
        layouts.append(sorted((verify_accessor(machine, row, reverse) for row in family), key=lambda row: row["export"]))
        legacy.append(legacy_selection(machine))
    require(layouts[0] == layouts[1] and legacy[0] == legacy[1], "Original IFO accessor outputs differ by ELF layout")
    return {"schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": IMAGE, "bases": replay.BASES,
            "rows": layouts[0], "legacy_selection": legacy[0]}


def load_ledger(path: Path) -> bytes:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    require(receipts.digest(raw) == LEDGER_SHA256, "The pinned E9851 ledger differs")
    return raw


def constructor_grades_applied(map_dir: Path, historical: list, functions: dict) -> bool:
    """Check the exact E9851 M9R constructor markers for earlier grade tools."""
    addresses = {f"{accessor.constructor:#010x}" for accessor in ACCESSORS}
    marked = {address: functions.get("states", {}).get(address) for address in addresses}
    if not any(value is not None for value in marked.values()):
        return False
    require(all(value == PROMOTED for value in marked.values()), "Unexpected E9851 constructor grade markers")
    pinned = json.loads(load_ledger(map_dir / LEDGER.name))
    indexed = {row[0]: row for row in historical if row[0] in addresses}
    for row in pinned["rows"]:
        constructor = row["constructor"]
        address = f"{constructor['entry']:#010x}"
        source = indexed[address]
        require(source[1] == "D" and source[2] == constructor["size"]
                and constructor["body_sha256"].startswith(source[7]), "Original E9851 constructor ownership differs")
    return (functions["spec_ready"] >= PRIOR_COUNTS["M9R"][1] + len(addresses)
            and sum(functions[key] for key in ("unmapped", "located", "decompiled", "spec_ready")) == functions["total"])


def grade_plan(data: dict, database: Path, shard_dir: Path) -> tuple[dict, dict]:
    wanted = {row["symbol"]: row for row in data["rows"]}
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        require(dict(db.execute("SELECT key, value FROM meta"))["image_sha256"] == IMAGE, "Map database identity differs")
        for row in wanted.values():
            va, symbol, size = row["export"], row["symbol"], row["export_size"]
            require(db.execute("SELECT vaddr,size,domain FROM exports WHERE symbol=?", (symbol,)).fetchone() == (va, size, "M2E")
                    and db.execute("SELECT name,domain FROM functions WHERE vaddr=?", (va,)).fetchone() == (symbol, "M2E")
                    and db.execute("SELECT name,domain FROM functions WHERE vaddr=?", (row["constructor"]["entry"],)).fetchone() == (None, "M9R"),
                    "Exact IFO export or function index ownership differs")
    linked_index = {int(row["va"], 16): row for row in map(json.loads, (shard_dir.parent / "linked-functions.jsonl").read_bytes().splitlines())}
    _, internal_rows = history.read_ledger(shard_dir.parent)
    internal_index = {int(row[0], 16): row for row in internal_rows}
    m2e, m9r = (json.loads((shard_dir / SHARDS[domain]).read_bytes()) for domain in SHARDS)
    require(m2e["image_sha256"] == m9r["image_sha256"] == IMAGE, "Original IFO shard identity differs")
    current = {item["symbol"]: item for item in m2e["exports"] if item["symbol"] in wanted}
    require(current.keys() == wanted.keys(), "An exact IFO export is absent")
    for symbol, row in wanted.items():
        linked, constructor = linked_index[row["export"]], internal_index[row["constructor"]["entry"]]
        require(linked["state"] == "DECOMPILED" and linked["index_size"] == row["export_size"]
                and linked["symbols"] == [symbol] and linked["shard"] == "M2E"
                and linked["body_sha256"] == row["body_sha256"] and constructor[1] == "D"
                and constructor[2] == row["constructor"]["size"] and row["constructor"]["body_sha256"].startswith(constructor[7]),
                "An exact original IFO indexed extent or prior grade differs")
        require(int(current[symbol]["vaddr"], 16) == row["export"]
                and current[symbol]["size"] == row["export_size"], "A live IFO export grade or address differs")
    count = len(wanted)
    functions = {}
    changes = {}
    promoted_exports = []
    for document, field in ((m2e, "export"), (m9r, "constructor")):
        domain, block = document["domain"], document["functions"]
        require(sum(block[key] for key in ("unmapped", "located", "decompiled", "spec_ready")) == block["total"],
                f"Invalid {domain} function grade totals")
        before = {key: block[key] for key in ("decompiled", "spec_ready")}
        offsets = [row[field] if field == "export" else row[field]["entry"] for row in wanted.values()]
        addresses = [f"{address:#010x}" for address in offsets]
        states = block["states"]
        marked = [states.get(address) for address in addresses]
        applied = marked == [PROMOTED] * count
        require(applied or marked == [None] * count, f"Unexpected {domain} E9851 function grade markers")
        if domain == "M2E":
            grades = {(item["state"], EVIDENCE in item["evidence"]) for item in current.values()}
            require(grades == ({("SPEC_READY", True)} if applied else {("DECOMPILED", False)}),
                    "The live IFO export grades disagree with their function grades")
        if applied:
            require(before["spec_ready"] >= PRIOR_COUNTS[domain][1] + count, f"Missing {domain} E9851 grade counts")
            continue
        require(tuple(before.values()) == PRIOR_COUNTS[domain], f"The exact {domain} pre-E9851 grade counts differ")
        after = {"decompiled": before["decompiled"] - count, "spec_ready": before["spec_ready"] + count}
        block.update(after)
        states.update({address: PROMOTED for address in addresses})
        if domain == "M2E":
            for item in current.values():
                item["state"] = "SPEC_READY"
                item["evidence"].append(EVIDENCE)
            promoted_exports = list(wanted)
        functions[domain] = {"vas": addresses, "before": before, "after": after}
        changes[SHARDS[domain]] = document
    return {"evidence": EVIDENCE, "export_promotions": promoted_exports, "function_promotions": functions}, changes


def plan(data: dict, database: Path, shard_dir: Path) -> dict:
    return grade_plan(data, database, shard_dir)[0]


def apply_grade(database: Path = exports.DATABASE, shard_dir: Path = scope.SHARDS) -> dict:
    data = json.loads(load_ledger(shard_dir.parent / LEDGER.name))
    report, changes = grade_plan(data, database, shard_dir)
    for filename, document in changes.items():
        cpmap_shards.atomic_write(shard_dir / filename, json.dumps(document, indent=2) + "\n")
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify", "plan", "apply-grade"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--db", type=Path, default=exports.DATABASE)
    parser.add_argument("--shards", type=Path, default=scope.SHARDS)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "apply-grade":
        print(json.dumps(apply_grade(args.db, args.shards), indent=2))
        return 0
    if args.command == "record":
        require(not args.ledger.exists(), f"Refusing to overwrite {args.ledger}")
    else:
        expected = load_ledger(args.ledger)
        if args.command == "plan":
            print(json.dumps(plan(json.loads(expected), args.db, args.shards), indent=2))
            return 0
    data = receipts.encode(build(args.tree, args.reverse)) + b"\n"
    if args.command == "record":
        cpmap_shards.atomic_write(args.ledger, data.decode("ascii"))
    else:
        require(data == expected, "The original IFO accessor replay differs from the ledger")
    print(f"{EVIDENCE}: 8 constructor cases, 72 update cases and 4 two-update lifecycles per layout, SHA-256 {sha256(data).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
