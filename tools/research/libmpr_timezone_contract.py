"""Verify the declared timezone import and its original libc data writer."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import elf_plt_providers as plt
from tools.research import libmpr_binding_replay as stock
from tools.research import libmpr_legacy_mp4_factories as media
from tools.research import libmpr_original_backup as backup
from tools.research import libmpr_original_loader_tls as loader
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9872"
LEDGER = scope.MAP / "timezone-import-contract.jsonl"
LEDGER_SHA256 = "e0a218adf3183204d3f525ee770693354844381e06383259a3cb0f70cbeda942"
SYMBOL = "__timezone"
PARSER = 0x6ECBD
VARIANTS = ((b"UTC0", 0, 0, (b"UTC", b"UTC")),
            (b"AAA5", 18000, 0, (b"AAA", b"AAA")),
            (b"BBB-2:30", -9000, 0, (b"BBB", b"BBB")),
            (b"AAA5BBB4,M3.2.0,M11.1.0", 18000, 1, (b"AAA", b"BBB")))


def original_lookup(tree):
    p = stock._Probe(tree)
    symbol, = (row for row in p.lib.dynsym if row["name"] == SYMBOL)
    index = symbol["index"]
    require = media.require
    require(index == 51 and symbol["shndx"] == "SHN_UNDEF" and symbol["type"] == 1
            and all(symbol_id != index for _, symbol_id, _ in p.lib.rel_plt + p.lib.rel_dyn),
            "The original declared data import or relocation roster differs")
    ver_index = p.lib.versym[index] & 0x7FFF
    request = p.requests[ver_index]
    reference = p.reserve(4)
    p.words(reference, plt.LBASE + p.lib.tags["DT_SYMTAB"] + index * 16)
    reference_map = p.maps["libmpr.so"]
    version = p.read_word(reference_map + 0x170) + ver_index * 16
    p.words(plt.STACK - 0x100, version, 0, 0, 0)
    provider, definition = p.resolve(SYMBOL, request)
    error = p.call(plt.LDBASE + plt.LD_LOOKUP,
                   (p.string(SYMBOL), reference_map, reference, p.read_word(reference_map + 0x1CC)), 50000)
    require(not error and p.reg(p.a.UC_ARM_REG_PC) == plt.RT and p.actual_interrupt is None
            and not p.got_writes and provider == "libc.so.6" and definition["size"] == 4
            and request["name"] == p.actual_version == "GLIBC_2.4" and p.actual_lookup == SYMBOL
            and p.lookup_request_map == reference_map and p.reg(p.a.UC_ARM_REG_R0) == p.maps[provider]
            and p.read_word(reference) == p.bases[provider] + p.elfs[provider].tags["DT_SYMTAB"] + definition["index"] * 16,
            "The original dynamic loader did not resolve the exact timezone data declaration")
    return {"undefined_dynsym": index, "version": request["name"], "relocations": 0, "provider": provider,
            "provider_index": definition["index"], "provider_object_rva": definition["value"],
            "object_bytes": definition["size"], "loader_instructions": p.instructions}


def declarations(machine):
    names = {SYMBOL, "daylight", "tzname", "timezone"}
    return {entry.name: (entry.value, entry.size)
            for entry in machine.image.by_name["libc.so.6"].symbols
            if entry.name in names and entry.shndx != "SHN_UNDEF"}


def original_writer(tree, preset, origin, tls, lookup, reverse):
    from unicorn import UC_HOOK_MEM_WRITE

    require = media.require
    machine = media.FactoryBridge(tree, preset, origin, tls, media.FALLBACK)
    defs = declarations(machine)
    offset = lookup["provider_object_rva"]
    require(defs[SYMBOL] == defs["timezone"] == (offset, 4), "The two original timezone data aliases differ")
    addresses = {name: machine.libc + va for name, (va, _) in defs.items()}
    cursor = orig.USER_DATA + 0x800
    rows = {}
    cases = VARIANTS[::-1] + (VARIANTS[-1],) if reverse else VARIANTS + (VARIANTS[0],)
    # Keep one original stateful sequence per direction and one fresh,
    # deterministic receipt for each locale specification.
    for text, seconds, daylight, names in cases:
        source = text + b"\0"
        machine.user.mem_write(cursor, source)
        writes = []

        def watch(cpu, _access, at, width, value, _context):
            if at == addresses[SYMBOL]:
                writes.append((cpu.reg_read(orig.arm.UC_ARM_REG_PC) - machine.libc, width, value))

        hook = machine.user.hook_add(UC_HOOK_MEM_WRITE, watch)
        try:
            machine.call(machine.libc + PARSER, cursor, svc_limit=0, instruction_limit=60000)
        finally:
            machine.user.hook_del(hook)
        aliases = machine.words(addresses["tzname"], 2)
        expected = seconds & 0xFFFFFFFF
        observed_names = tuple(bytes(machine.user.mem_read(ptr, 16)).split(b"\0", 1)[0] for ptr in aliases)
        require(machine.words(addresses[SYMBOL], 1) == [expected] and machine.words(addresses["daylight"], 1) == [daylight]
                and observed_names == names and bytes(machine.user.mem_read(cursor, len(source))) == source
                and any(width == 4 and value == expected for _, width, value in writes),
                "The original timezone parser or its exact four-byte write differs")
        rows[text.decode("ascii")] = {"seconds_west": seconds, "daylight": daylight,
                                      "tzname": [name.decode("ascii") for name in observed_names],
                                      "writer_sites": sorted({pc for pc, _, _ in writes})}
    return rows


def build(tree, preset, reverse):
    lookup = original_lookup(tree)
    tls = loader.replay_layout(tree, reverse)
    bases = sorted(orig.LINKED_SETS_BY_PROVIDER_BASE)
    order = reversed(bases) if reverse else bases
    layouts = [original_writer(tree, preset, base, tls, lookup, reverse) for base in order]
    media.require(layouts[0] == layouts[1], "The original timezone results differ by layout")
    return {"schema": "libmpr-timezone-import-contract-v1", "evidence": EVIDENCE,
            "lookup": lookup, "provider_bases": bases, "parser_rva": PARSER & ~1,
            "cases": layouts[0], "substituted_calls": 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--preset", type=Path)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "record":
        media.require(not args.ledger.exists(), f"Refusing to overwrite {args.ledger}")
    else:
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        media.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9872 ledger")
    result = build(args.tree, args.preset or args.tree.parents[1] / backup.PRESET_REL, args.reverse)
    payload = (json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        media.require(payload == stored, "Original E9872 timezone results differ")
    print(f"{EVIDENCE}: exact lookup and {len(result['cases'])} original timezone cases per layout, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
