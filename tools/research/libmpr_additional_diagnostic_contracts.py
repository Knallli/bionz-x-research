#!/usr/bin/env python3
"""Verify the additional E9810 libmpr diagnostic ring output contracts."""
from __future__ import annotations

import argparse
import bisect
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_tag_consumers as tags

EVIDENCE = "E9810"
SCHEMA = "libmpr-additional-diagnostic-contracts-v1"
LEDGER = tags.MAP / "additional-diagnostic-output-contracts.jsonl"
LEDGER_SHA256 = "81f25735cb41c6fc586b0415fac50394ab1448c851fdd184df172f1def735fe1"
SOURCE = tags.MAP / "tag-xrefs.jsonl"
IMAGE_SHA256 = tags.FILES["libmpr"][1]
HANDOFF_KEYS = ("argument", "call", "consumer", "function", "literal", "load", "string")
EXPECTED_ROWS = 57

EXTRA = {
    0x4B5DC8: 1, 0x5B1462: 0, 0x8F8FC0: 0, 0x8F8D74: 0,
    0x5C9BB8: 0, 0x70B624: 0, 0x42A248: 0, 0x39C404: 0,
}
CONSUMERS = tags.CONSUMERS | tags.LINKED_CONSUMERS | EXTRA
WRAPPER_GATES = {
    0x39C404: 0x39B404, 0x70B624: 0x70B648, 0x42A248: 0x42A26C,
}
FIELD_WRAPPERS = {0x70B624: 0x70B5F8, 0x42A248: 0x42A21C}
CONTEXT_POINTERS = {0x8F8FC0: 0x8F8FD4, 0x8F8D74: 0x8F8D88}
EMPTY_TEST = {0x1938BA, 0x5B1462}
EMPTY_INPUT = ring.ARENA + 0x40
FILL = bytes([0xA5])


class AdditionalRing(ring.DiagnosticRing):
    """Run original additional wrappers with explicitly configured diagnostic inputs."""

    def text_at_literal(self, address: int) -> bytes:
        return self.string(self.word(address))

    def additional_case(self, entry: int, pointer: int, start: int,
                        enabled: bool, alternate: bool) -> bytes:
        context = self.context[:8] + bytes((enabled, 0, 0, 0))
        self.uc.mem_write(ring.CONTEXT, context)
        self.uc.mem_write(ring.SHARED, ring.packed(0, 0, start, start))
        self.uc.mem_write(ring.SHARED + 0x10, FILL * 0x400)
        self.uc.mem_write(ring.BUFFER, FILL * ring.CAPACITY)

        payload = self.string(pointer)
        args = (pointer, 0, 0, 0)
        stack = ()
        if entry in WRAPPER_GATES:
            self.fixture(self.word(WRAPPER_GATES[entry]), bytes((enabled,)))
            if entry in FIELD_WRAPPERS and alternate:
                first = FIELD_WRAPPERS[entry]
                field = ring.ARENA + 0x70
                args = (pointer, 1, field, 0)
                stack = (1, 1)
                payload = (self.text_at_literal(first) + payload + self.text_at_literal(first + 4)
                           + self.string(field) + self.text_at_literal(first + 8) + b"\r\n")
        elif entry == 0x4B5DC8:
            args = (ring.CONTEXT, pointer, int(alternate), int(alternate))
            payload = (self.text_at_literal(0x4B5DFC) + payload)
            if alternate:
                payload = b"[P]" + payload + b"\r\n"
        elif entry == 0x5B1462:
            # This wrapper forces the stream gate on. An empty input is its negative control.
            enabled = True
            payload += b"\r\n"
        elif entry == 0x5C9BB8:
            self.fixture(self.word(0x5C9BDC), context)
            payload = self.text_at_literal(0x5C9BE0) + payload + self.text_at_literal(0x5C9BE4)
        elif entry in CONTEXT_POINTERS:
            self.fixture(self.word(CONTEXT_POINTERS[entry]), ring.packed(ring.CONTEXT))
            if entry == 0x8F8D74:
                payload += b"\r\n"
        else:
            raise ValueError(f"{entry:#x}: unfamiliar additional diagnostic consumer")

        expected = payload if enabled else b""
        result = self.run_profile(entry, "args-zero", args=args, stack_args=stack)
        target = bytearray(FILL * ring.CAPACITY)
        for offset, byte in enumerate(expected):
            target[(start + offset) % ring.CAPACITY] = byte
        indices = ring.packed(0, 0, start, (start + len(expected)) % ring.CAPACITY)
        if (result != "R" or self.uc.mem_read(ring.BUFFER, ring.CAPACITY) != target
                or self.uc.mem_read(ring.SHARED + 0x10, 0x400) != FILL * 0x400
                or self.uc.mem_read(ring.SHARED, 16) != indices):
            raise ValueError(f"{entry:#x}: original additional ring output disagrees ({result})")
        return expected

    def output_case(self, entry: int, pointer: int, start: int, *,
                    enabled: bool, alternate: bool) -> dict:
        if entry in EXTRA:
            output = self.additional_case(entry, pointer, start, enabled, alternate)
        else:
            expected = self.expected(entry, self.string(pointer), alternate)
            if expected is None:
                raise ValueError(f"{entry:#x}: unsupported diagnostic format")
            output = expected[0] if enabled else b""
            if not self.ring_case(entry, pointer, start, int(enabled), output, expected[1]):
                raise ValueError(f"{entry:#x}: original known ring output disagrees")
        return {"bytes": len(output), "sha256": hashlib.sha256(output).hexdigest()}


def checked_inputs(tree: Path) -> tuple[bytes, dict[str, dict]]:
    raw = (tree / tags.FILES["libmpr"][0]).read_bytes()
    if hashlib.sha256(raw).hexdigest() != IMAGE_SHA256:
        raise ValueError("the stock ILCE-6400 libmpr image differs")
    source = SOURCE.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(source).hexdigest() != tags.XREF_SHA256:
        raise ValueError("the E2742 tag cross-reference ledger differs")
    header, *rows = [json.loads(line) for line in source.splitlines()]
    result = {row["tag"]: row for row in rows}
    if (header["code_ref_columns"] != list(xref.CODE_REF_COLUMNS)
            or header["image_sha256"] != IMAGE_SHA256 or len(result) != len(rows)):
        raise ValueError("incorrect E2742 cross-reference ledger schema")
    return raw, result


def checked_handoff(row: dict, decoder: xref.FlowDecoder,
                    context: xref.Context, source: dict, *,
                    consumers: dict[int, int] = CONSUMERS, allow_blx: bool = False) -> str:
    fields = {key: row[key] for key in HANDOFF_KEYS}
    matches = [
        ref for ref in source["code_refs"]
        if (ref[0], ref[4], ref[5]) == (row["load"], row["string"], row["function"])
        and tags.witness(decoder, context, ref, consumers, cross_calls=True,
                         allow_tail=True, allow_blx=allow_blx) == fields
    ]
    if len(matches) != 1:
        raise ValueError(f"{row['tag']}: expected exactly one original argument handoff")
    load, call, function = (int(row[key], 16) for key in ("load", "call", "function"))
    extent = context.boundaries[bisect.bisect_right(context.boundaries, load)]
    transfer = decoder.decode(function, extent, True).insns[call]
    instructions = {decoder.A.ARM_INS_BL: "bl", decoder.A.ARM_INS_B: "tail-b"}
    if allow_blx:
        instructions[decoder.A.ARM_INS_BLX] = "blx"
    if transfer.insn_id not in instructions:
        raise ValueError(f"{row['tag']}: unexpected transfer instruction")
    return instructions[transfer.insn_id]


def replay_handoff(machine: AdditionalRing, row: dict, live_ins: dict[str, int],
                   transfer: str) -> dict:
    load, call, target, string = (int(row[key], 16) for key in
                                  ("load", "call", "consumer", "string"))
    source_pc, target_pc, expected = (machine.base + value for value in (call, target, string))
    reg = getattr(machine.arm, f"UC_ARM_REG_R{row['argument']}")
    call_seen = False
    matches_at_source = False
    source_lr = 0

    def call_site(cpu, _pc, _size, _data):
        nonlocal call_seen, matches_at_source, source_lr
        call_seen = True
        matches_at_source = cpu.reg_read(reg) == expected
        source_lr = cpu.reg_read(machine.arm.UC_ARM_REG_LR)

    def consumer_entry(cpu, _pc, _size, _data):
        if call_seen:
            thumb = bool(cpu.reg_read(machine.arm.UC_ARM_REG_CPSR) & 0x20)
            link = cpu.reg_read(machine.arm.UC_ARM_REG_LR)
            expected_lr = ((source_pc + 4) | 1) if transfer in ("bl", "blx") else source_lr
            link_matches = link == expected_lr
            if matches_at_source and thumb == (transfer != "blx") and link_matches and cpu.reg_read(reg) == expected:
                machine.stop_reason = "original diagnostic consumer entered"
            else:
                machine.stop_reason = "consumer argument, state, or precise return address differs"
            cpu.emu_stop()

    flags = machine.unicorn.UC_HOOK_CODE
    source_hook = machine.uc.hook_add(flags, call_site, begin=source_pc, end=source_pc)
    target_hook = machine.uc.hook_add(flags, consumer_entry, begin=target_pc, end=target_pc)
    try:
        # Keep the prototype's candidate order, including its labelled frame fixtures.
        profiles = [(name, {}) for name in ("args-zero", "obj-zero", "obj-self")]
        if live_ins:
            profiles.extend((name, live_ins) for name in ("args-zero", "obj-zero"))
        for profile, saved in profiles:
            call_seen = False
            matches_at_source = False
            machine.uc.mem_write(ring.SOURCE_ARENA, bytes(ring.SOURCE_SIZE))
            result = machine.run_profile(load, profile, saved_inputs=saved)
            if result == "original diagnostic consumer entered":
                return {"profile": profile, **({"saved_inputs": saved} if saved else {})}
    finally:
        machine.uc.hook_del(source_hook)
        machine.uc.hook_del(target_hook)
    raise ValueError(f"{row['tag']}: exact original source transfer could not be replayed")


def prove(tree: Path, input_rows: list[dict], *, reverse: bool = False) -> tuple[dict, list[dict]]:
    raw, sources = checked_inputs(tree)
    image = xref.Image(raw)
    context = xref.build_context(image)
    decoder = xref.FlowDecoder(image)
    strings = xref.collect_tag_strings(raw, image.sections)
    machine = AdditionalRing(tree)
    results = []
    for row in reversed(input_rows) if reverse else input_rows:
        tag, entry = row["tag"], int(row["consumer"], 16)
        string = int(row["string"], 16)
        if tag not in strings.suffix_tags(string):
            raise ValueError(f"{tag}: tag differs at original string address {string:#x}")
        transfer = checked_handoff(row, decoder, context, sources[tag])
        pointer = machine.base + string
        if entry in EMPTY_TEST:
            machine.uc.mem_write(EMPTY_INPUT, bytes(1))
        control = "empty-input" if entry in EMPTY_TEST else "disabled"
        outputs = {
            "normal": machine.output_case(entry, pointer, 0, enabled=True, alternate=False),
            "wrapped": machine.output_case(entry, pointer, ring.CAPACITY - 2,
                                           enabled=True, alternate=True),
            "control": machine.output_case(
                entry, EMPTY_INPUT if control == "empty-input" else pointer, 0,
                enabled=control == "empty-input",
                alternate=entry in EXTRA and control == "disabled",
            ),
        }
        if not outputs["normal"]["bytes"] or outputs["wrapped"]["bytes"] <= 2:
            raise ValueError(f"{tag}: no original output or no wraparound witness")
        empty_result = 2 if entry == 0x5B1462 else 0
        if outputs["control"]["bytes"] != empty_result:
            raise ValueError(f"{tag}: unexpected negative-control output length")
        live_ins = ring.source_live_ins(decoder, context, row, machine.base)
        source = replay_handoff(machine, row, live_ins, transfer)
        results.append({
            **{key: row[key] for key in (*HANDOFF_KEYS, "tag", "prior", "domain")},
            "transfer": transfer, "source_replay": source, "control_kind": control, **outputs,
        })
    return {
        "schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": IMAGE_SHA256,
        "xref_sha256": tags.XREF_SHA256, "linked_set_sha256": machine.image.set_sha256,
        "rows": len(results),
    }, sorted(results, key=lambda row: row["tag"])


def ledger_text(header: dict, rows: list[dict]) -> str:
    return "".join(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n"
                   for row in [header, *rows])


def pinned_ledger(path: Path) -> tuple[dict, list[dict], bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(raw).hexdigest() != LEDGER_SHA256:
        raise ValueError("the E9810 diagnostic output ledger differs")
    header, *rows = [json.loads(line) for line in raw.splitlines()]
    if (header["evidence"], header["schema"], header["image_sha256"], header["xref_sha256"]) != (
        EVIDENCE, SCHEMA, IMAGE_SHA256, tags.XREF_SHA256,
    ):
        raise ValueError("incorrect E9810 ledger schema or source identities")
    if header["rows"] != EXPECTED_ROWS or len(rows) != EXPECTED_ROWS:
        raise ValueError("incorrect E9810 cohort size")
    if sorted({row["tag"] for row in rows}) != [row["tag"] for row in rows]:
        raise ValueError("E9810 tags must be unique and sorted")
    return header, rows, raw


def plan(path: Path, shard_dir: Path, preview_dir: Path | None = None) -> dict:
    _, rows, _ = pinned_ledger(path)
    candidates = {row["tag"]: row for row in rows}
    seen = set()
    proposed = {}
    movements = {}
    for shard_path in sorted(shard_dir.glob("M*.json")):
        shard = json.loads(shard_path.read_bytes())
        if shard["image_sha256"] != IMAGE_SHA256:
            raise ValueError(f"{shard_path.name}: wrong shard image")
        domain = shard["domain"]
        promoted = []
        for item in shard["tags"]:
            tag = item["tag"]
            row = candidates.get(tag)
            if row is None:
                continue
            if tag in seen:
                raise ValueError(f"{tag}: E9810 tag belongs to more than one shard row")
            seen.add(tag)
            if row["domain"] != domain:
                raise ValueError(f"{item['tag']}: incorrect owning shard")
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            if (item["state"] != row["prior"] or item["state"] not in ("LOCATED", "DECOMPILED")
                    or not item["evidence"] or EVIDENCE in item["evidence"]):
                raise ValueError(f"{item['tag']}: unexpected tag grade or evidence")
            item["state"] = "SPEC_READY"
            item["evidence"].append(EVIDENCE)
            promoted.append({"tag": item["tag"], "prior": row["prior"]})
        if promoted:
            movements[domain] = promoted
        proposed[shard_path.name] = shard
    missing = candidates.keys() - seen
    if missing:
        raise ValueError(f"E9810 tags missing from the shards: {sorted(missing)}")
    if preview_dir is not None:
        preview_dir.mkdir()
        for name, shard in proposed.items():
            (preview_dir / name).write_text(
                json.dumps(shard, indent=2) + "\n", encoding="utf-8", newline="\n"
            )
    return {
        "evidence": EVIDENCE,
        "promotions": sum(len(values) for values in movements.values()),
        "from": dict(Counter(item["prior"] for items in movements.values() for item in items)),
        "shards": dict(sorted(movements.items())),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "plan"))
    parser.add_argument("--tree", type=Path, default=tags.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--shards", type=Path, default=tags.MAP / "shards")
    parser.add_argument("--preview-dir", type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "plan":
        print(json.dumps(plan(args.ledger, args.shards, args.preview_dir), indent=2))
    else:
        _, rows, raw = pinned_ledger(args.ledger)
        header, verified = prove(args.tree, rows, reverse=args.reverse)
        if ledger_text(header, verified).encode() != raw:
            raise SystemExit("original diagnostic replays differ from E9810")
        print(f"Verified {len(verified)} original handoffs and {3 * len(verified)} output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
