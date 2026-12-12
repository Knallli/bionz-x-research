"""Verify the original shared MMgr_Mcmd diagnostic constructor."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import product
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_media_state_output_contracts as replay
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research import libmpr_returning_enums as exact
from tools.research import libmpr_xavc_manager_contracts as manager

EVIDENCE = "E9859"
LEDGER = scope.MAP / "mmgr-diagnostic-construction.jsonl"
LEDGER_SHA256 = "f8f5fcda7ac9e8796f6267f8ef9f20d21213258e45060a07dbb8837650753380"
ENTRY = 0x786A14
SIZE = 232
ALIASES = ("_ZN9MMgr_McmdC1EN4MMgr8MMgrTypeEN3MPR10DeviceTypeEm",
           "_ZN9MMgr_McmdC2EN4MMgr8MMgrTypeEN3MPR10DeviceTypeEm")
OBJECT = ring.ARENA + 0x200
GUARD = b"\xa7" * 24
GLOBALS = (0xCEA7A4, 0xCEA764, 0xCEA058)
CALLBACK = 0x78696D
VTABLE = 0xAF6628
DEFAULT_LITERAL = 0x786AE8
TABLE_TARGETS = (0x786A68, 0x786A6C, 0x786A76, 0x786A86, 0x786A7A, 0x786A86, 0x786A7E, 0x786A82)
VARIANTS = {2: 0x786ACC, 4: 0x786AD8, 6: 0x786ADC, 8: 0x786AE0, 9: 0x786AE4}
TAGS = {
    "DSCMP4MMGR": (0x786A8E, 0x786AEC), "DISCMMGR": (0x786A4A, 0x786AC4),
    "ExtDVD": (0x786A4A, 0x786AC4), "MMGRCTRL": (0x786A9E, 0x786AF4),
    "UNKOWN": (0x786AA4, 0x786AF8),
}


class Constructor(ring.DiagnosticRing):
    """Observe original instructions without changing their execution."""

    def __init__(self, tree, base):
        super().__init__(tree, target_base=base)
        proofs.require(self.image.set_sha256 == manager.LINKED_SETS[base], "The linked updater layout differs")


def oracle(kind, device, proxy):
    if kind == 1:
        return 0x786AC4 if device == 7 else 0x786AC8
    if kind == 2:
        if device == 3:
            return 0x786AD0 if proxy == 1 else 0x786AD4
        return VARIANTS.get(device, DEFAULT_LITERAL)
    return {3: 0x786AF4, 5: 0x786AEC, 6: 0x786AF0}.get(kind, 0x786AF8)


def verify_image(machine):
    original = xref.Image(machine.image.target.data)
    proofs.require(machine.image.target.sha256 == proofs.IMAGE_SHA256, "The original library differs")
    proofs.require(tuple(0x786A60 + byte * 2 for byte in original.read(0x786A60, 8)) == TABLE_TARGETS,
                   "The original MMgr selector table differs")
    names = {sym.name for sym in machine.image.target.symbols
             if (sym.value & ~1) == ENTRY and sym.size == SIZE}
    proofs.require(names == set(ALIASES), "The shared original aliases or indexed extent differ")
    values = {}
    for slot in range(0x786AAC, ENTRY + SIZE, 4):
        target = machine.word(slot)
        proofs.require(original.relocated_value(slot) == ("rel_relative", target - machine.base),
                       f"Original relocation differs at {slot:#x}")
        values[slot] = target - machine.base
    proofs.require(tuple(values[slot] for slot in range(0x786AAC, 0x786AC0, 4)) ==
                   (VTABLE, GLOBALS[0], GLOBALS[1], CALLBACK, GLOBALS[2]), "The original write targets differ")
    context = xref.build_context(original)
    decoder = xref.FlowDecoder(original)
    tags = xref.collect_tag_strings(original.data, original.sections)
    sources = {}
    for name, (pc, slot) in TAGS.items():
        target = values[slot]
        site = xref.verify(decoder, context, xref.Candidate("thumb_ldr_literal_reloc", pc, pc, 3, target))
        proofs.require(site["verified"] and int(site["function"], 16) == ENTRY and name in tags.suffix_tags(target),
                       f"The original {name} assignment differs")
        sources[name] = (pc, slot, target)
    return original, values, sources


def replay_layout(tree, base, reverse):
    from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

    machine = Constructor(tree, base)
    original, values, sources = verify_image(machine)
    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    expected_body = {ins.address for start, end in ((ENTRY, 0x786A60), (0x786A68, 0x786AAA))
                     for ins in decoder.disasm(original.read(start, end - start), start)}
    seen = set()
    base_cases = (0, 1, 2, 3, 4, 5, 6, 7, 0xFFFFFFFF)
    device_cases = (*range(11), 0xFFFFFFFF)
    variants = tuple(product(base_cases, device_cases, (0, 1, 2, 0xFFFFFFFF)))
    rows = {}
    for kind, device, proxy in replay.ordered(variants, reverse):
        executed = []
        written = []

        def observer(cpu, address, _size, _data):
            executed.append(address - base)
            if address - base in (0x786AA2, 0x786AA8):
                written.append(tuple(bytes(cpu.mem_read(base + rva - 4, size + 8))
                                     for rva, size in zip(GLOBALS, (20, 20, 4), strict=True)))

        hook = machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, observer, begin=base + ENTRY, end=base + 0x786AAA)
        for address, size in zip(GLOBALS, (20, 20, 4), strict=True):
            machine.fixture(base + address - 4, b"\x71" * (size + 8))
        machine.uc.mem_write(OBJECT - len(GUARD), GUARD + bytes(8) + GUARD)
        try:
            stop = machine.run_profile(ENTRY, "args-zero", args=(OBJECT, kind, device, proxy))
        finally:
            machine.uc.hook_del(hook)
        selected = oracle(kind, device, proxy)
        proofs.require(stop == "R" and machine.uc.mem_read(OBJECT - len(GUARD), 2 * len(GUARD) + 8)
                       == GUARD + ring.packed(base + VTABLE, base + values[selected]) + GUARD,
                       f"The original constructor output differs for {(kind, device, proxy)}")
        proofs.require(machine.uc.reg_read(machine.arm.UC_ARM_REG_R0) == OBJECT, "Constructor receiver was not preserved")
        global_contents = tuple(b"\x71" * 4 + ring.packed(*([base + CALLBACK] * words)) + b"\x71" * 4
                                for words in (5, 5, 1))
        proofs.require(written == [global_contents], "Original global initialization or adjacent guards differ")
        seen.update(executed)
        rows[f"{kind}-{device}-{proxy}"] = {"pointer_rva": values[selected], "exit": executed[-1]}
    proofs.require(seen == expected_body, f"Original instruction coverage differs: {sorted(seen ^ expected_body)}")
    return {"body_sha256": sha256(original.read(ENTRY, SIZE)).hexdigest(), "aliases": ALIASES, "entry": ENTRY,
            "size": SIZE, "owned_instructions": len(seen), "table_targets": TABLE_TARGETS,
            "global_rvas": GLOBALS, "sources": sources, "cases": rows, "substituted_calls": 0}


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
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9859 proof ledger")
    order = replay.ordered(exact.BASES, args.reverse)
    first, second = (replay_layout(args.tree, base, args.reverse) for base in order)
    proofs.require(first == second, "The original diagnostic constructor differs by layout")
    result = {"evidence": EVIDENCE, "schema": "libmpr-mmgr-diagnostic-construction-v1",
              "image_sha256": proofs.IMAGE_SHA256, "layouts": exact.BASES, **first}
    payload = proofs.serialize(result)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        proofs.require(payload == stored, "Original E9859 diagnostic selection differs")
    print(f"{EVIDENCE}: {len(first['cases'])} exact cases per layout, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
