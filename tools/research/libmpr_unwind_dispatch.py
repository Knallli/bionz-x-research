"""Verify stock libmpr compact unwind selection and original libgcc frame restoration."""
from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from struct import pack, pack_into, unpack_from

from tools.research import cpmap_shards
from tools.research import libmpr_avc_entry_producer as original
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_image as elf
from tools.research import libmpr_mp4_writers as execution
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9849"
LEDGER = scope.MAP / "unwind-dispatch-contracts.jsonl"
LEDGER_SHA256 = "3a67596714fe0095412c9f1d351f34f905439ef6a5bc5a961751c5adb05b7da9"
PR0, PR1 = 0x6C00, 0x6BFC
FIND = 0x645C
AFTER_LIBC_IT = 0xC8A2E
AFTER_POP_IT = (0x6CB4, 0x6CC0, 0x6CCC, 0x6CD8, 0x6CE4, 0x6CF0, 0x6CFC, 0x6D08,
                0x6D14, 0x6D20, 0x6D2C, 0x6D38, 0x6D44, 0x6D50, 0x6D5C, 0x6D68)
IT_MASK = 0x0600FC00
PERSONALITIES = {"__aeabi_unwind_cpp_pr0": 45, "__aeabi_unwind_cpp_pr1": 24}
PROVIDERS = {
    "libc.so.6": "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb",
    "libgcc_s.so.1": "8bd5d5090857668a81b23077a662a7749279ff1c729fb205b9c886d2178a51a9",
    "libpthread.so.0": "938387093567f5721bdeafa5bf68275d3a8705c8c6536745358e229af27fcab8",
    "ld-linux.so.3": "7c215cee6c4175079d69cb1433c6be90189e793f6e44f068ed6ac97621dd7a2c",
}


def prel31(word: int) -> int:
    return (word & 0x3FFFFFFF) - (word & 0x40000000)


def index_rows(raw: bytes) -> list[tuple[int, str, int]]:
    sections = elf.parse_sections(raw)
    indices, entries = (sections[name] for name in (".ARM.exidx", ".ARM.extab"))
    rows = []
    for i in range(0, indices.size, 8):
        entry_rva = indices.addr + i
        prefix, word = unpack_from("<II", raw, indices.offset + i)
        fn = entry_rva + prel31(prefix)
        descriptor = entry_rva + 4
        if word == 1:
            rows.append((fn, "cantunwind", descriptor))
        elif word >> 24 == 0x80:
            rows.append((fn, "pr0", descriptor))
        else:
            descriptor += prel31(word)
            if not entries.addr <= descriptor <= entries.addr + entries.size - 4:
                raise ValueError("The original extab descriptor is outside the pinned section")
            record, = unpack_from("<I", raw, entries.offset + descriptor - entries.addr)
            if record >> 24 == 0x81:
                kind = "pr1"
            elif record >> 31 == 0 and descriptor + prel31(record) == 0x1924C4:
                kind = "generic"
            else:
                raise ValueError("The original unwind index uses an unverified encoding")
            rows.append((fn, kind, descriptor))
    counts = dict(Counter(kind for _, kind, _ in rows))
    if counts != {"pr0": 23211, "pr1": 12274, "generic": 1356, "cantunwind": 1}:
        raise ValueError("The original compact unwind census differs")
    return rows


def loaded_namespace(machine: original.SeededMachine) -> tuple[int, int, int]:
    modules = machine.image.by_name
    for name, digest in PROVIDERS.items():
        if sha256(Path(modules[name].path).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Original unwind provider {name} has a different identity")
    pthread = modules["libpthread.so.0"].base
    rtld_global = modules["ld-linux.so.3"].base + 0x20048
    libgcc = modules["libgcc_s.so.1"].base
    caller = scope.epp.Elf(Path(machine.image.target.path))
    dynsyms = {row["name"]: row for row in caller.dynsym if row["name"] in PERSONALITIES}
    relocations = {index for _, index, _ in caller.rel_dyn + caller.rel_plt}
    if dynsyms.keys() != PERSONALITIES.keys() or any(
        row["index"] != PERSONALITIES[name] or row["shndx"] != "SHN_UNDEF" or row["index"] in relocations
        for name, row in dynsyms.items()
    ):
        raise ValueError("The libmpr compact personality declarations differ")
    machine.uc.mem_map(ob.TLS_LOW - 0x1000, 0x1000)
    machine.put(ob.TLS_LOW - 0x4C0 + 0x68, 1234)
    lock = pthread + 0x409E + machine.word(pthread + 0x4180)
    unlock = pthread + 0x40A0 + machine.word(pthread + 0x4184)
    if (lock, unlock) != (pthread + 0x6BA5, pthread + 0x7DE9):
        raise ValueError("The original pthread initialization installs different loader lock callbacks")
    machine.put(rtld_global + 0x7D0, lock, unlock)
    machine.put(rtld_global + 0x4D0, 1)
    link_map = machine.reserve(0x280)
    name = machine.reserve(0x20)
    machine.uc.mem_write(name, b"libmpr.so\0")
    machine.put(link_map, machine.base, name, 0, 0, 0)
    machine.put(link_map + 0x150, machine.base + machine.word(machine.base + 0x1C))
    machine.uc.mem_write(link_map + 0x158, machine.read(machine.base + 0x2C, 2))
    machine.put(rtld_global, link_map, 1)
    for symbol, slot, target in (("__aeabi_unwind_cpp_pr0", 0x10464, PR0), ("__aeabi_unwind_cpp_pr1", 0x10474, PR1)):
        relocation = machine.image.places[libgcc + slot]
        if (machine.word(libgcc + slot) != libgcc + target + 1 or relocation["symbol"] != symbol
                or relocation["type"] != 21 or relocation["provider"] != "libgcc_s.so.1" or not relocation["applied"]):
            raise ValueError("The stock libgcc personality slot differs")
    return libgcc, lock - 1, unlock - 1


def run(tree: Path, base: int, reverse: bool) -> dict:
    machine = original.SeededMachine(tree, base)
    rows = index_rows(machine.image.target.data)
    libgcc, lock, unlock = loaded_namespace(machine)
    if sha256(machine.read(machine.libc.base + 0xC8A20, 14)).hexdigest() != (
        "137e1b77faf9ce4a7d1dfa441037dc7c86bfeb9c6925a2be18de9a8ab26bb424"
    ):
        raise ValueError("The original libc Thumb IT block differs")
    points = {machine.libc.base + AFTER_LIBC_IT: ["libc", AFTER_LIBC_IT]}
    points.update({libgcc + rva: ["libgcc", rva] for rva in AFTER_POP_IT})
    repairs = []
    visited = []
    required_providers = [machine.libc.base + 0xC8AB4, lock, unlock]

    def observe(cpu, pc, _width, _user):
        point = points.get(pc)
        if point and (flags := cpu.reg_read(machine.arm.UC_ARM_REG_CPSR)) & IT_MASK:
            cpu.reg_write(machine.arm.UC_ARM_REG_CPSR, flags & ~IT_MASK)
            repairs.append(point)
        if pc in required_providers:
            visited.append(pc)

    machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, observe)
    ucb = machine.reserve(0x100)
    context = machine.reserve(0x260)
    stack = machine.reserve(0x20)
    initial = bytearray(0x260)
    values = tuple(0x41720000 + i * 4 for i in range(8))
    machine.put(stack, *values)
    pack_into("<16I", initial, 4, *(0x83500000 + 4 * index for index in range(16)))
    pack_into("<I", initial, 0x20, stack)
    pack_into("<I", initial, 0x38, stack)
    pc_probes = (0, 0x1935DC, 0x1935DE, 0x193578, 0x19357A, 0x194830, 0x95DD5C)
    starts = [item[0] for item in rows]
    result = {}
    for pc in reversed(pc_probes) if reverse else pc_probes:
        repairs.clear()
        visited.clear()
        machine.uc.mem_write(ucb, bytes(0x100))
        code = machine.call_absolute(libgcc + FIND, (ucb, machine.base + pc + 2))
        index = bisect_right(starts, pc) - 1
        owner, kind, descriptor = rows[index] if index >= 0 else (None, "missing", 0)
        expected = {"missing": 9, "cantunwind": 5}.get(kind, 0)
        target = {"pr0": libgcc + PR0 + 1, "pr1": libgcc + PR1 + 1, "generic": machine.base + 0x1924C4}.get(kind, 0)
        words = tuple(machine.word(ucb + offset) for offset in (0x10, 0x48, 0x4C, 0x50))
        expected_words = (target, machine.base + owner if owner is not None else 0,
                          machine.base + descriptor if target else 0, int(kind == "pr0"))
        if code != expected or words != expected_words or visited != required_providers:
            raise ValueError(f"The original exidx lookup differs for {pc:#x}: {code}, {words}")
        lookup = {"input": pc, "source": kind, "function": owner, "descriptor": descriptor if target else None,
                  "status": code, "lookup_it_repairs": list(repairs)}
        if kind in ("pr0", "pr1"):
            repairs.clear()
            start = bytearray(initial)
            pack_into("<I", start, 0x40, machine.base + pc + 2)
            machine.uc.mem_write(context, bytes(start))
            result_status = machine.call_absolute(target, (1, ucb, context))
            pack_into("<I", start, 0x20 if kind == "pr0" else 0x10, values[0])
            pack_into("<III", start, 0x38, stack + 8, values[1], values[1])
            if result_status != 8 or machine.read(context, len(start)) != start or machine.read(stack, 0x20) != pack("<8I", *values):
                raise ValueError(f"The original {kind} frame restoration differs")
            lookup.update({"unwind_status": result_status, "pop_it_repairs": list(repairs), "sp_advance": 8,
                           "restored_lr_pc": values[1]})
        result[pc] = lookup
    return {"counts": dict(Counter(row[1] for row in rows)), "cases": [result[pc] for pc in pc_probes]}


def checked_ledger(path: Path) -> bytes:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError("The original unwind ledger SHA-256 differs")
    return raw


def promotion_symbols(path: Path = LEDGER) -> set[str]:
    ledger = json.loads(checked_ledger(path))
    completed = {row["source"] for row in ledger["cases"] if row.get("unwind_status") == 8}
    if ledger["evidence"] != EVIDENCE or completed != {"pr0", "pr1"}:
        raise ValueError("The original compact unwind cohort differs")
    return set(PERSONALITIES)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite {args.ledger}")
    if args.command == "verify":
        expected = checked_ledger(args.ledger)
    bases = execution.BASES
    traversal = reversed(bases) if args.reverse else bases
    observed = [run(args.tree, base, args.reverse) for base in traversal]
    if observed[0] != observed[1]:
        raise ValueError("The original unwind receipts differ by linked layout")
    record = {"evidence": EVIDENCE, "schema": "libmpr-stock-unwind-dispatch-v1", "providers": PROVIDERS,
              "base_layouts": bases, **observed[0]}
    encoded = receipts.encode(record) + b"\n"
    if args.command == "verify" and encoded != expected:
        raise ValueError("The original stock unwind receipts differ from the ledger")
    if args.command == "record":
        cpmap_shards.atomic_write(args.ledger, encoded.decode("ascii"))
    print(f"{EVIDENCE}: exact original unwind dispatch and frame restoration, sha256 {sha256(encoded).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
