"""Verify E9877 original metadata assertion selection and diagnostic formatting."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import libmpr_avc_entry_producer as original
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_media_state_output_contracts as media
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_original_loader_tls as loader
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9877"
LEDGER = scope.MAP / "metadata-assertion-tag.jsonl"
LEDGER_SHA256 = "9fa48f995554931218a8a51bb270b57b28285b814b8ab92ebe56a70b33738da9"
BASE = 0x02000000
TAG = "17"
ASSERT_PLT = 0x191EB0
ASSERT_RESULT = 0x1F9F0
ASSERT_FORMAT = 0xDBBF8
ASSERT_SEPARATOR = 0xE1848
REALLOC_BOOTSTRAP_START, REALLOC_BOOTSTRAP_BOUNDARY = 0x5BC3C, 0x5BC58
SITES = (
    (0x5594E0, 0x559512, (0x559516, 0x55951C, 0x55951E), 0x248, 0x10, 0x559524),
    (0x559540, 0x559566, (0x55956A, 0x559570, 0x559572), 0x25B, 1, 0x559578),
    (0x559674, 0x5596A6, (0x5596AA, 0x5596B0, 0x5596B2), 0x2B9, 0x10, 0x5596B8),
)


def register(machine, number):
    return machine.uc.reg_read(getattr(machine.arm, f"UC_ARM_REG_R{number}"))


def run_to(machine, entry, boundary, observer, args=(), witnessed=()):
    def stop(cpu, _address, _width, _data):
        observer()
        machine.stop_reason = "original-assertion-boundary"
        cpu.emu_stop()

    hook = machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, stop, begin=boundary, end=boundary)
    handles = [hook]
    for address, callback in witnessed:
        handles.append(machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, callback, begin=address, end=address))
    machine.trace.clear()
    try:
        status = machine.run_profile(entry - machine.base, "args-zero", args=args)
    finally:
        for handle in handles:
            machine.uc.hook_del(handle)
    actual = machine.uc.reg_read(machine.arm.UC_ARM_REG_PC)
    proofs.require(status == "original-assertion-boundary" and actual == boundary,
                   f"{entry:#x}: expected original boundary {boundary:#x}, reached {actual:#x} ({status})")


def prepare_hooks(machine):
    base = machine.libc_base
    fields = tuple(base + machine.libc.defined[name].value for name in ("__malloc_hook", "__realloc_hook"))
    proofs.require(machine.word(fields[1]) == base + REALLOC_BOOTSTRAP_START + 1,
                   "Original realloc bootstrap pointer differs")
    cleared = []

    def observe():
        proofs.require((register(machine, 0), register(machine, 3)) == fields,
                       "Original realloc bootstrap hook stores differ")
        cleared.extend(machine.word(field) for field in fields)
        proofs.require(cleared == [0, 0], "Original realloc bootstrap did not clear both hooks")

    run_to(machine, base + REALLOC_BOOTSTRAP_START, base + REALLOC_BOOTSTRAP_BOUNDARY, observe)
    for field, value in zip(fields, cleared, strict=True):
        machine.put(field, value)


def cases_for_site(tree, source, tls, site):
    owner, entry, loads, line, valid, next_store = site
    machine = original.SeededMachine(tree, BASE)
    runs = {}
    base = machine.libc_base
    expr, file, function = (source.source_pointer(load, load) - source.base for load in loads)
    proofs.require(source.source_tag(TAG, owner, loads[2]) - source.base == function,
                   "Original assertion signature tag differs")
    format_bytes = machine.read(base + ASSERT_FORMAT, 80).split(b"\0", 1)[0]
    separator = machine.read(base + ASSERT_SEPARATOR, 3)
    proofs.require(separator == b": \0", "Original assertion separator differs")
    prefix = b"guest-replay"
    program = machine.reserve(0x20)
    machine.uc.mem_write(program, prefix + b"\0")
    expected = format_bytes % (
        prefix, separator[:-1], source.string(source.base + file), line,
        source.string(source.base + function), separator[:-1], source.string(source.base + expr),
    )
    asprintf = base + (machine.libc.defined["__asprintf"].value & ~1)
    relocations = tls["relocations"]["after"]
    initialized = tls["tls_initialization"]["modules"]["libc.so.6"]
    original_words = (relocations[0xF46D4], relocations[0xF46D8])
    template = ring.packed(*original_words) + bytes(initialized["size"] - 8)
    proofs.require(sha256(template).hexdigest() == initialized["sha256"], "Original libc TLS template differs")
    prepare_hooks(machine)
    for slot in loader.TLS_SLOTS:
        proofs.require(machine.image.places[base + slot]["type"] == 19, "Original libc TLS relocation type differs")
        machine.put(base + slot, relocations[slot])

    def initialize_tls(*_):
        machine.put(ob.TLS_LOW + initialized["offset"], *(base + relative for relative in original_words))
        machine.put(ob.TLS_LOW + relocations[0xF6034], machine.arena)

    pointers = tuple(BASE + relative for relative in (expr, file, function))
    seen = []

    def assert_handoff(*_):
        seen.append(tuple(register(machine, index) for index in range(4)))

    def formatter_handoff(cpu, _address, _width, _data):
        sp = cpu.reg_read(machine.arm.UC_ARM_REG_SP)
        proofs.require(tuple(register(machine, reg) for reg in (1, 2, 3)) ==
                       (base + ASSERT_FORMAT, program, base + ASSERT_SEPARATOR),
                       "Original libc assertion formatter register arguments differ")
        stack = tuple(machine.word(sp + offset) for offset in range(0, 20, 4))
        proofs.require(stack == (pointers[1], line, pointers[2], base + ASSERT_SEPARATOR, pointers[0]),
                       "Original libc assertion formatter stack arguments differ")

    def formatted():
        sp = machine.uc.reg_read(machine.arm.UC_ARM_REG_SP)
        payload = machine.word(sp + 0x1C)
        proofs.require(original.HEAP <= payload < original.HEAP + original.HEAP_SIZE - len(expected)
                       and register(machine, 0) == len(expected)
                       and machine.read(payload, len(expected) + 1) == expected + b"\0",
                       "Original assertion length or NUL-terminated buffer differs")
        runs["mismatch"] = {"size": len(expected), "sha256": sha256(expected).hexdigest(),
                            "program_line": line, "input_size": valid + 1, "boundary_libc_rva": ASSERT_RESULT}

    def accepted():
        proofs.require(not seen, "Accepted metadata size unexpectedly reached assertion")
        runs["accepted"] = {"input_size": valid, "boundary": next_store, "assert_calls": 0}

    machine.put(base + machine.libc.defined["__progname"].value, program)
    witnesses = ((BASE + entry, initialize_tls), (BASE + ASSERT_PLT, assert_handoff), (asprintf, formatter_handoff))
    run_to(machine, BASE + entry, base + ASSERT_RESULT, formatted, (0, 0, 0, valid + 1), witnesses)
    proofs.require(seen == [(pointers[0], pointers[1], line, pointers[2])], "Original assertion handoff differs")
    seen.clear()
    run_to(machine, BASE + entry, BASE + next_store, accepted, (0, 0, 0, valid),
           ((BASE + ASSERT_PLT, assert_handoff),))
    return runs


def build(tree, reverse):
    source = DiagnosticSources(tree)
    tls = loader.replay_layout(tree, reverse)
    sites = {}
    for site in media.ordered(SITES, reverse):
        sites[f"{site[0]:x}"] = cases_for_site(tree, source, tls, site)
    return {"schema": "libmpr-metadata-assertion-tag-v1", "evidence": EVIDENCE,
            "tag": TAG, "cases": sites, "image_sha256": proofs.IMAGE_SHA256, "substituted_calls": 0}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.action == "record":
        proofs.require(not args.ledger.exists(), f"Refusing to overwrite {args.ledger}")
    else:
        stored = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9877 proof ledger")
    result = build(args.tree, args.reverse)
    payload = proofs.serialize(result)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        proofs.require(payload == stored, "Original E9877 assertion diagnostics differ")
    print(f"{EVIDENCE}: {sum(len(row) for row in result['cases'].values())} exact cases, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
