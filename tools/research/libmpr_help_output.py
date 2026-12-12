#!/usr/bin/env python3
"""Verify original single-item diagnostic help from the dispatcher to the ring."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_help_tags as help_tags
from tools.research.cpmap_shards import atomic_write

EVIDENCE = "E9804"
SOURCE_SHA256 = "222f0f21be3234d5173828517cd1b024ec0d0453da0ee3dd6e65cc78a8135b38"
LEDGER = help_tags.tags.MAP / "diagnostic-help-output.jsonl"
LEDGER_SHA256 = "1fedc095349f67666128f4d63a1c60c750af37219375efa05506b146df9726f9"
SHARD = help_tags.tags.MAP / "shards" / help_tags.tags.SHARD
DISPATCH = 0x7CCD18
HELP_BRANCH = 0x7CA3AC
HELP_MATCH = 0x7CA362
HANDLER_CALL = 0x7CA43E
ARGV = ring.SOURCE_ARENA
UNKNOWN_NAME = ARGV + 0x100


def build(tree: Path) -> list[dict]:
    source = (help_tags.tags.MAP / help_tags.LEDGER).read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(source).hexdigest() != SOURCE_SHA256:
        raise SystemExit("The original help descriptor ledger changed")
    header, *descriptors = map(json.loads, source.splitlines())
    if len(descriptors) != 88 or header["evidence"] != help_tags.EVIDENCE:
        raise SystemExit("Unexpected E9801 help descriptor population")
    machine = ring.DiagnosticRing(tree)
    newline = machine.string(machine.word(0x7CCE04))
    if newline != b"\r\n":
        raise SystemExit("Unexpected help line terminator")
    option = machine.word(0x7CA454)
    machine.uc.mem_write(UNKNOWN_NAME, b"\x01\x00")
    contents = b"\xa5" * ring.CAPACITY
    status_contents = b"\xa5" * 0x400
    seen = []

    def observe(uc, address, _size, _user):
        relative = address - machine.base
        if relative == HANDLER_CALL:
            machine.stop_reason = "unexpected-handler"
            uc.emu_stop()
        else:
            seen.append((relative, uc.reg_read(machine.arm.UC_ARM_REG_R5),
                         uc.reg_read(machine.arm.UC_ARM_REG_R0)))

    for relative in (HELP_BRANCH, HELP_MATCH, HANDLER_CALL):
        entry = machine.base + relative
        machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, observe, begin=entry, end=entry)

    def run(table: int, name: int, match: tuple[int, int] | None, start: int, output: bytes):
        machine.uc.mem_write(ARGV, ring.packed(option, name, 0))
        machine.uc.mem_write(ring.SHARED, ring.packed(0, 0, start, start))
        machine.uc.mem_write(ring.SHARED + 0x10, status_contents)
        machine.uc.mem_write(ring.BUFFER, contents)
        seen.clear()
        result = machine.run_profile(DISPATCH, "args-zero", args=(table, 2, ARGV))
        expected = bytearray(contents)
        for offset, byte in enumerate(output):
            expected[(start + offset) % ring.CAPACITY] = byte
        if (result != "R" or machine.uc.reg_read(machine.arm.UC_ARM_REG_R0) != 1
                or [row[0] for row in seen] != ([HELP_BRANCH, HELP_MATCH] if match else [HELP_BRANCH])
                or (match and seen[-1][1:] != match)
                or machine.uc.mem_read(ring.SHARED, 16) != ring.packed(
                    0, 0, start, (start + len(output)) % ring.CAPACITY)
                or machine.uc.mem_read(ring.BUFFER, ring.CAPACITY) != expected
                or machine.uc.mem_read(ring.SHARED + 0x10, 0x400) != status_contents):
            raise SystemExit(f"Unexpected help dispatch outcome for table {table - machine.base:#x}")
        return hashlib.sha256(output).hexdigest()

    rows = []
    controls = {}
    for row in descriptors:
        table, descriptor, pointer = (machine.base + int(row[key], 16)
                                      for key in ("table", "descriptor", "help_va"))
        name = machine.word(descriptor - machine.base)
        output = newline + machine.string(pointer) + newline
        receipt = run(table, name, (descriptor, pointer), 0, output)
        run(table, name, (descriptor, pointer), ring.CAPACITY - 1, output)
        if table not in controls:
            controls[table] = run(table, UNKNOWN_NAME, None, 0, newline * 2)
        rows.append({**row, "output_bytes": len(output), "output_sha256": receipt})
    return [{"schema": "libmpr-diagnostic-help-output-v1", "evidence": EVIDENCE,
             "image_sha256": header["image_sha256"], "linked_set_sha256": machine.image.set_sha256,
             "source_sha256": SOURCE_SHA256, "rows": len(rows),
             "unknown_name_controls": {hex(va - machine.base): sha for va, sha in controls.items()}}, *rows]


def apply(path: Path = LEDGER) -> int:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != LEDGER_SHA256:
        raise SystemExit("The help output ledger differs from E9804")
    header, *rows = map(json.loads, raw.splitlines())
    outstanding = {row["tag"] for row in rows}
    if len(outstanding) != header["rows"] or header["evidence"] != EVIDENCE:
        raise SystemExit("Unexpected help output contract ledger")
    shard = json.loads(SHARD.read_bytes())
    changed = 0
    for item in shard["tags"]:
        if item["tag"] not in outstanding:
            continue
        outstanding.remove(item["tag"])
        if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
            continue
        if item["state"] != "DECOMPILED" or help_tags.EVIDENCE not in item["evidence"]:
            raise SystemExit(f"Incorrect source grade for {item['tag']}")
        item["state"] = "SPEC_READY"
        item["evidence"].append(EVIDENCE)
        changed += 1
    if outstanding:
        raise SystemExit("Replayed help tags are missing from M9R")
    if changed:
        atomic_write(SHARD, json.dumps(shard, indent=2) + "\n")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "apply"))
    parser.add_argument("--tree", type=Path, default=help_tags.tags.DEV)
    parser.add_argument("--out", type=Path, default=LEDGER)
    args = parser.parse_args(argv)
    if args.command == "apply":
        print(f"M9R diagnostic help tags promoted: {apply(args.out)}")
        return 0
    rows = build(args.tree)
    text = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    if args.command == "build":
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(text)
    elif args.out.read_text(encoding="utf-8") != text:
        raise SystemExit("Reproduced help output does not match the evidence ledger")
    print(f"Verified {len(rows) - 1} original diagnostic help output contracts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
