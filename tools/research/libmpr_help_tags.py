#!/usr/bin/env python3
"""Verify the read-only help lookup of ILCE-6400 diagnostic descriptor tags (E9801)."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from tools.research import elf_tag_tables as tables
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_abi_replay as abi
from tools.research import libmpr_tag_consumers as tags

EVIDENCE = "E9801"
LEDGER = "diagnostic-help-tags.jsonl"
DISPATCH = {0x7CCD18: 0, 0x7CA370: 0}
LOOKUP = 0x7CA34C
LOOKUP_HIT = 0x7CA362


def build(tree: Path) -> list[dict]:
    rel_path, expected_sha = tags.FILES["libmpr"]
    lib = abi.load_lib(tree / rel_path)
    if hashlib.sha256(lib.data).hexdigest() != expected_sha:
        raise SystemExit("The input is not the pinned ILCE-6400 updater libmpr.so")
    records = tables.read_ledger("libmpr")
    image = xref.Image(lib.data)
    context = xref.build_context(image)
    decoder = xref.FlowDecoder(image)
    layout = tables.Tables(image, context.boundaries)
    strings = xref.collect_tag_strings(lib.data, image.sections)
    verified = {}
    for row in records:
        if row["record"] != "table" or row["layout"] != "records":
            continue
        for ref in row["code_refs"]:
            found = tags.witness(decoder, context, [ref["site"], ref["kind"], ref["site"], None,
                                 row["start"], ref["function"]], DISPATCH, allow_tail=True)
            if found is not None:
                verified[row["start"]] = (row, found)
                break

    machine = abi.Machine(lib)
    machine.add_internal_stop(LOOKUP_HIT, "read-only-lookup-hit")
    invalid_name = machine.put(b"\x01\x00")
    rows = []
    for entry in records:
        if entry["record"] != "tag" or entry["domain"] != "M9R":
            continue
        for use in entry["words"]:
            if use["table"] not in verified:
                continue
            table, flow = verified[use["table"]]
            start, slot = int(table["start"], 16), int(use["word"], 16)
            actual = layout.containing(slot)
            expected = ("records", start, int(table["end"], 16), table["entries"])
            if actual != expected or (slot - start) % 12 != 8:
                raise SystemExit(f"Incorrect descriptor layout for {slot:#x}")
            descriptor = slot - 8
            help_text = machine.r32(slot)
            if entry["tag"] not in strings.suffix_tags(help_text):
                raise SystemExit(f"Incorrect help tag in descriptor at {descriptor:#x}")
            result = machine.call(LOOKUP, (machine.r32(descriptor), start), limit=30000)
            if (result["stop"] != "internal-stop-stop:read-only-lookup-hit" or result["fault"]
                    or result["constructed"] or len(result["events"]) != 1
                    or machine.reg(5) != descriptor or machine.reg(0) != help_text):
                raise SystemExit(f"Original lookup disagrees for descriptor {descriptor:#x}")
            rows.append({"tag": entry["tag"], "table": table["start"],
                         "descriptor": tags.hexva(descriptor), "help_slot": tags.hexva(slot),
                         "help_va": tags.hexva(help_text), "loader": flow["function"],
                         "table_load": flow["load"], "dispatcher_site": flow["call"]})
            break

    for start in verified:
        result = machine.call(LOOKUP, (invalid_name, int(start, 16)), limit=30000)
        if result["stop"] != "returned" or result["fault"] or result["events"] or machine.reg(0) != 0:
            raise SystemExit(f"Unknown-name control disagrees for table {start}")
    header = {"schema": "libmpr-diagnostic-help-tags-v1", "evidence": EVIDENCE,
              "image_sha256": expected_sha, "table_ledger_sha256": tables.LEDGER_SHA256["libmpr"],
              "rows": len(rows), "tables": len(verified), "lookup": tags.hexva(LOOKUP)}
    return [header, *rows]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify"))
    parser.add_argument("--tree", type=Path, default=tags.DEV)
    parser.add_argument("--out", type=Path, default=tags.MAP / LEDGER)
    args = parser.parse_args(argv)
    rows = build(args.tree)
    output = "".join(json.dumps(row, sort_keys=True) + "\n" for row in rows)
    if args.command == "build":
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(output)
    elif args.out.read_text(encoding="utf-8") != output:
        raise SystemExit("Reproduced help lookups differ from the ledger")
    print(f"{args.command}: {rows[0]['rows']} name hits and {rows[0]['tables']} unknown-name controls")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
