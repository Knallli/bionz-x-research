#!/usr/bin/env python3
"""Verify E9825 original libmpr request and storage diagnostic output."""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
from pathlib import Path

from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_residual_table_contracts as proofs

EVIDENCE = "E9825"
SCHEMA = "libmpr-request-storage-output-v1"
LEDGER = proofs.tags.MAP / "request-storage-output-contracts.json"
LEDGER_SHA256 = "f328a33125e7217508e94b014e44c70412396d71276a8d27331ac9ddf18f2566"
REQUEST_OBJECT = ring.ARENA + 0x500
REQUEST_OBJECT_SIZE = 0x120
REQUEST_CASES = {
    'WRU_REQ': (0x5E8D64, 0x5E8D20, 0x6C, 0x5E8D32, 0x5E8D34, 0x5E8D42),
    'RAT_REQ': (0x5E8DC0, 0x5E8D7C, 0x88, 0x5E8D8E, 0x5E8D90, 0x5E8D9E),
    'PSEUDO_LAST': (0x5E8DDC, 0x5E8DDC, None, 0x5E8DEE, 0x5E8DF0, 0x5E8DFE),
}
FIRST_ENUM = (0x5F000C, 0x5F0010, 0x5F0014, 0x5F0018, 0x5F001C)
SECOND_ENUM = (0x5F004E, 0x5F0052, 0x5F0056, 0x5F005A, 0x5F005E, 0x5F0062)
FUNCTION = (0x5F0CC0, 0x5F0CE8, 0x5F0CEA, 0x5F0D06)

ARGV = ring.ARENA + 0x500
USAGE_CASES = {
    0x881BCC: (0x881BD2, 0x881BD6, 2, 0x880DB8, 0x880E00, ('currentname', 'newname')),
    0x881900: (0x881906, 0x88190A, 1, 0x880CB0, 0x880CF4, ('pathname',)),
}

MODE_ENTRY = 0x3AC804
MODE_INFO = 0x71CF68
MODE_OBJECT = ring.ARENA + 0x500
MODE_TAGS = {'0.READ_ONLY': 0x3AC81E, '1.READ_WRITE': 0x3AC822}


class DiagnosticSources(proofs.TableReplay):
    """Pinned original literal loads and their E2742 tag witnesses."""

    def __init__(self, tree: Path) -> None:
        super().__init__(tree)
        self.boundaries = xref.build_context(self.original).boundaries
        self.decoder = xref.FlowDecoder(self.original)

    def source_pointer(self, owner: int, load: int) -> int:
        extent = self.boundaries[bisect.bisect_right(self.boundaries, load)]
        instruction = self.decoder.decode(owner, extent, True).insns[load]
        operand = instruction.operands[1]
        proofs.require(instruction.insn_id == self.decoder.A.ARM_INS_LDR and operand[:3] == ("mem", 15, -1),
                       f"{load:#x}: source instruction is not an original relocated literal load")
        return self.relocated(((load + 4) & ~3) + operand[3])

    def source_tag(self, tag: str, owner: int, load: int) -> int:
        pointer = self.source_pointer(owner, load)
        proofs.require(tag in self.strings.suffix_tags(pointer - self.base)
                       and any((int(row[0], 16), int(row[4], 16), int(row[5], 16)) == (load, pointer - self.base, owner)
                               for row in self.sources[tag]["code_refs"]), f"{tag}: E2742 source differs")
        return pointer


def replay_requests(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)

    def prefix(kind, mode):
        a = FIRST_ENUM[min(kind, len(FIRST_ENUM) - 1)]
        b = SECOND_ENUM[min(mode, len(SECOND_ENUM) - 1)]
        return b'[P]' + m.string(m.source_pointer(0x5EFFFC, a)) + m.string(m.source_pointer(0x5F003C, b))

    table = m.relocated(0x5F0238)
    proofs.require(all(m.relocated(slot) == table for slot in (0x5F026C, 0x5F02B8, 0x5F03B8, 0x5F0B94))
                   and all(m.word(table - m.base + step) == 0 for step in (0, 4, 8, 12)),
                   'original context table or initially unfilled entries differ')
    m.fixture(table, ring.packed(ring.CONTEXT, 0, ring.CONTEXT, ring.CONTEXT))
    proofs.require(tuple(0x5F0008 + 2 * a for a in m.original.read(0x5F0008, 4)) == FIRST_ENUM[:-1]
                   and tuple(0x5F0048 + 2 * a for a in m.original.read(0x5F0048, 5)) == SECOND_ENUM[:-1],
                   'original enum jump tables differ')

    def enabled(flag):
        m.uc.mem_write(ring.CONTEXT, m.context[:8] + bytes((flag, 0, 0, 0)))

    status_cases = {}
    for tag in reversed(sorted(REQUEST_CASES)) if reverse else sorted(REQUEST_CASES):
        entry, body, offset, load, call, separator = REQUEST_CASES[tag]
        source = m.source_tag(tag, body, load)
        proofs.require(m.source_tag('State', body, load) == source, 'State and request tags do not share the original source')
        before, after = 17, 146
        expected = prefix(0, 0) + m.string(source) + str(before).encode() + m.string(m.source_pointer(body, separator)) + str(after).encode() + b'\r\n'
        seen = []

        def observe(cpu, _address, _size, _data):
            seen.append((m.reg(1), cpu.reg_read(m.arm.UC_ARM_REG_LR) - m.base))

        armed = [('normal', 0, True, before), ('wrap', proofs.WRAP, True, before), ('output-disabled', 0, False, before)]
        if offset is not None:
            armed.append(('unchanged-state', 0, True, after))
        result = {}
        with m.observe([m.code(0x5E8A4A, observe)]):
            for name, start, flag, prior in reversed(armed) if reverse else armed:
                enabled(flag)
                seen.clear()
                if offset is None:
                    args = (REQUEST_OBJECT, prior, after)
                    initial = b'\xA5' * (REQUEST_OBJECT_SIZE + 16)
                    wanted = initial
                else:
                    contents = bytearray(b'\xA5' * (REQUEST_OBJECT_SIZE + 16))
                    contents[offset + 8:offset + 12] = ring.packed(prior)
                    initial = bytes(contents)
                    contents[offset + 8:offset + 12] = ring.packed(after)
                    wanted = bytes(contents)
                    args = (REQUEST_OBJECT, after)
                m.uc.mem_write(REQUEST_OBJECT - 8, initial)
                calls = [(source, (call + 4) | 1), (m.source_pointer(body, separator), (call + 20) | 1)] if name != 'unchanged-state' else []
                output = expected if flag and calls else b''
                result[name] = m.run(entry, args, start, output, budget=200_000)
                proofs.require(seen == calls and m.uc.mem_read(REQUEST_OBJECT - 8, len(wanted)) == wanted,
                               f'{name} {tag}: original handoff or changed field differs {seen}')
                result[name].update(prior=prior, request=after, observed_source=bool(seen))
        status_cases[tag] = {'entry': hex(entry), 'body': hex(body), 'source': hex(source - m.base), 'cases': result}

    enum_cases = {}
    owner = 0x5EFFFC
    by_index = {1: 'WRU', 2: 'RAT'}
    selected = {i: m.source_tag(tag, owner, FIRST_ENUM[i]) for i, tag in by_index.items()}
    seen = []

    def transfer(_cpu, _site, _size, _data):
        seen.append((m.reg(0), m.reg(1)))

    modes = [('wru', 1, 0, True), ('wru-wrap', 1, proofs.WRAP, True), ('rat', 2, 0, True),
             ('rat-wrap', 2, proofs.WRAP, True), ('alternate-0', 0, 0, True),
             ('alternate-3', 3, 0, True), ('out-of-range', 0xFFFFFFFF, 0, True),
             ('output-disabled', 2, 0, False)]
    with m.observe([m.code(0x5F001E, transfer)]):
        for name, kind, start, flag in reversed(modes) if reverse else modes:
            enabled(flag)
            seen.clear()
            output = prefix(kind, 1) if flag else b''
            enum_cases[name] = m.run(0x5F0084, (ring.CONTEXT, kind, 1), start, output)
            va = selected[kind] if kind in selected else m.source_pointer(owner, FIRST_ENUM[min(kind, 4)])
            proofs.require(seen == [(ring.CONTEXT, va)], f'{name}: original category selection differs')
            emitted = by_index.get(kind) if flag else None
            proofs.require({tag for tag in by_index.values() if b'[' + tag.encode() + b']' in output}
                           == ({emitted} if emitted else set()), f'{name}: original category tag differs')
            enum_cases[name].update(kind=kind, source=hex(va - m.base), tag=emitted)

    function_cases = {}
    owner, load, call, error_label = FUNCTION
    source = m.source_tag('Function', owner, load)
    seen.clear()

    def function_tag(_cpu, _site, _size, _data):
        seen.append(m.reg(3))

    modes = [('normal', 0, True, 0xFFFFFFFF), ('wrap', proofs.WRAP, True, 0xFFFFFFFF),
             ('error-code', 0, True, 59), ('output-disabled', 0, False, 0xFFFFFFFF)]
    with m.observe([m.code(call, function_tag)]):
        for name, start, flag, reason in reversed(modes) if reverse else modes:
            enabled(flag)
            seen.clear()
            output = prefix(2, 1) + m.string(source) + proofs.LABEL
            if reason != 0xFFFFFFFF:
                output += m.string(m.source_pointer(owner, error_label)) + str(reason).encode()
            output += b'\r\n'
            function_cases[name] = m.run(owner, (2, 1, proofs.DATA, reason), start, output if flag else b'')
            proofs.require(seen == ([source] if flag else []), f'{name}: original function gate or label differs')
            function_cases[name].update(reason=reason, label_source=hex(source - m.base))
    return {'image_sha256': proofs.IMAGE_SHA256, 'linked_set_sha256': proofs.LINKED_SHA256,
            'xref_sha256': proofs.tags.XREF_SHA256, 'context_table': hex(table - m.base),
            'status_cases': status_cases, 'enum_cases': enum_cases, 'function_cases': function_cases,
            'tags': sorted((*REQUEST_CASES.keys(), 'State', *by_index.values(), 'Function'))}


def replay_usage(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    cases = {}
    for entry, (load, call, cutoff, backend, gate, tags) in reversed(tuple(USAGE_CASES.items())) if reverse else USAGE_CASES.items():
        source = m.source_tag(tags[0], entry, load)
        for tag in tags[1:]:
            proofs.require(m.source_tag(tag, entry, load) == source, f"{tag}: original usage label differs")
        backend_gate = m.relocated(gate)
        seen, validation, error = [], [], []

        def usage(cpu, _address, _size, _data):
            seen.append((m.reg(0), cpu.reg_read(m.arm.UC_ARM_REG_LR) - m.base))

        def rejected(_cpu, _address, _size, _data):
            validation.append(m.reg(0))

        def fail(_cpu, _address, _size, _data):
            error.append(m.reg(0))

        def block(cpu, _address, _size, _data):
            m.stop_reason = 'unexpected-storage-backend-lookup'
            cpu.emu_stop()

        options = [('usage', 0, False, (0, 0, 0)), ('wrap', proofs.WRAP, False, (0, 0, 0)),
                   ('missing-first', 0, True, (proofs.DATA, 0, 0))]
        if cutoff == 2:
            options.append(('missing-second', 0, True, (proofs.DATA, proofs.DATA, 0)))
        result = {}
        hooks = [m.code(0x8814A4, usage), m.code(backend, rejected), m.code(0x8816BC, fail), m.code(0x880B74, block)]
        with m.observe(hooks):
            for name, start, run_backend, argv in reversed(options) if reverse else options:
                m.fixture(backend_gate, b'\0')
                sentinel = b'\xA5' * 8
                guest_argv = sentinel + ring.packed(*argv) + sentinel
                m.uc.mem_write(ARGV - 8, guest_argv)
                seen.clear()
                validation.clear()
                error.clear()
                output = m.literal(0x8814C0) + m.string(source) + m.literal(0x8814C4)
                if run_backend:
                    output += m.literal(0x8816F0)
                output += m.literal(0x8814F4)
                count = cutoff + int(run_backend)
                result[name] = m.run(entry, (count, ARGV), start, output, return_value=0)
                proofs.require(seen == [(source, (call + 4) | 1)] and validation == ([argv[1]] if run_backend else [])
                               and error == ([5] if run_backend else [])
                               and m.uc.mem_read(ARGV - 8, len(guest_argv)) == guest_argv,
                               f'{name}: original diagnostic or guarded input differs')
                for tag in tags:
                    proofs.require(b'[' + tag.encode() + b']' in output, f'{tag}: bytes absent from expected output')
                result[name].update(argc=count, backend_validated=run_backend, error=error[0] if error else None)
        cases[hex(entry)] = {'source': hex(source - m.base), 'tags': list(tags), 'cases': result}
    return {'image_sha256': proofs.IMAGE_SHA256, 'linked_set_sha256': proofs.LINKED_SHA256,
            'xref_sha256': proofs.tags.XREF_SHA256, 'commands': cases}


def replay_storage_mode(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)

    def text(owner, load):
        return m.string(m.source_pointer(owner, load))

    va = {tag: m.source_tag(tag, MODE_ENTRY, site) for tag, site in MODE_TAGS.items()}
    seen = []

    def transfer(_cpu, _site, _size, _data):
        seen.append(m.reg(0))

    def dec(value):
        return str(value).encode()

    def expected(fields):
        media, medium, identifier, config, slots, limit, mode, a, b, c, d, e = fields
        info = lambda site: text(MODE_INFO, site)
        initial = m.literal(0x3AA518) + text(MODE_ENTRY, 0x3AC808)
        media_name = (0x71CF8E, 0x71CF96, 0x71CF98)[min(media, 2)]
        medium_name = (0x71CFBA, 0x71CFC2, 0x71CFCA, 0x71CFCC)[min(medium, 3)]
        config_name = (0x71D002, 0x71D00A, 0x71D00C)[min(config, 2)]
        result = initial + info(0x71CF72) + info(0x71CF78) + dec(media) + info(0x71CF84) + info(media_name)
        result += info(0x71CF9E) + info(0x71CFA4) + dec(medium) + info(0x71CFB0) + info(medium_name)
        result += info(0x71CFD2) + info(0x71CFD8) + f'{identifier:08X}'.encode() + info(0x71CFE6)
        result += info(0x71CFEC) + dec(config) + info(0x71CFF8) + info(config_name) + info(0x71D012)
        result += info(0x71D018) + dec(slots) + info(0x71D024) + info(0x71D02A) + dec(limit) + info(0x71D036)
        result += m.string(va['1.READ_WRITE' if mode else '0.READ_ONLY']) + b'\r\n'
        result += b''.join(text(MODE_ENTRY, site) + dec(number) for site, number in zip(
            (0x3AC82C, 0x3AC838, 0x3AC844, 0x3AC850, 0x3AC85C), (a, b, c, d, e), strict=True))
        return result + text(MODE_ENTRY, 0x3AC868)

    gate = m.relocated(0x3AC878)
    proofs.require(all(m.relocated(slot) == gate for slot in (0x39B424, 0x39B4B0, 0x39B5A4)),
                   'original shared storage information gate differs')
    cases = [('read-only', 0, 0, True), ('read-only-wrap', 0, proofs.WRAP, True),
             ('read-write', 1, 0, True), ('read-write-wrap', 1, proofs.WRAP, True),
             ('noncanonical-write', 0xFFFFFFFF, 0, True), ('disabled', 1, 0, False)]
    result = {}
    with m.observe([m.code(0x3AC824, transfer)]):
        for name, mode, start, enabled in reversed(cases) if reverse else cases:
            fields = (1, 2, 0x1234ABCD, 1, 17, 256, mode, 11, 12, 13, 14, 15)
            guard = b'\xA5' * 8
            record = guard + ring.packed(*fields) + guard
            m.uc.mem_write(MODE_OBJECT - 8, record)
            m.fixture(gate, bytes((enabled,)))
            seen.clear()
            output = expected(fields) if enabled else b''
            result[name] = m.run(MODE_ENTRY, (0, MODE_OBJECT), start, output, budget=200_000)
            tag = '1.READ_WRITE' if mode else '0.READ_ONLY'
            proofs.require(seen == [va[tag]] and m.uc.mem_read(MODE_OBJECT - 8, len(record)) == record,
                           f'{name}: original choice or guarded record differs')
            result[name].update(fields=list(fields), selected=tag, emitted=tag if enabled else None)
    return {'image_sha256': proofs.IMAGE_SHA256, 'linked_set_sha256': proofs.LINKED_SHA256,
            'xref_sha256': proofs.tags.XREF_SHA256, 'entry': hex(MODE_ENTRY), 'cases': result,
            'tags': {tag: [hex(MODE_TAGS[tag]), hex(ptr - m.base)] for tag, ptr in va.items()}}



def build(tree: Path, reverse: bool = False) -> dict:
    paths = (("requests", replay_requests), ("usage", replay_usage), ("storage_mode", replay_storage_mode))
    groups = {name: replay(tree, reverse) for name, replay in (reversed(paths) if reverse else paths)}
    return {"schema": SCHEMA, "evidence": EVIDENCE, **groups}


def cohort(data: dict) -> set[str]:
    usage_tags = {tag for command in data["usage"]["commands"].values() for tag in command["tags"]}
    return set(data["requests"]["tags"]) | usage_tags | set(data["storage_mode"]["tags"])


def checked_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    proofs.require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9825 ledger SHA-256 differs")
    data = json.loads(raw)
    expected = set(REQUEST_CASES) | {"Function", "RAT", "State", "WRU"} | set(MODE_TAGS)
    expected.update(tag for source in USAGE_CASES.values() for tag in source[-1])
    proofs.require(data["schema"] == SCHEMA and data["evidence"] == EVIDENCE and cohort(data) == expected,
                   "E9825 ledger cohort or schema differs")
    return data, raw


def plan(data: dict, directory: Path) -> dict:
    tags = cohort(data)
    seen, moves = set(), []
    for path in sorted(directory.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        proofs.require(shard["image_sha256"] == proofs.IMAGE_SHA256, f"{path.name}: wrong image")
        for item in shard["tags"]:
            tag = item["tag"]
            if tag not in tags:
                continue
            proofs.require(tag not in seen and shard["domain"] == "M9R", f"{tag}: unexpected shard ownership")
            seen.add(tag)
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            proofs.require(item["state"] == "LOCATED" and EVIDENCE not in item["evidence"], f"{tag}: unexpected prior grade")
            moves.append({"tag": tag, "prior": item["state"], "shard": shard["domain"]})
    proofs.require(seen == tags, f"missing E9825 shard tags: {sorted(tags - seen)}")
    return {"evidence": EVIDENCE, "moves": moves}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "plan"))
    parser.add_argument("--tree", type=Path, default=proofs.tags.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--shards", type=Path, default=proofs.tags.MAP / "shards")
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    data, raw = checked_ledger(args.ledger)
    if args.command == "plan":
        print(json.dumps(plan(data, args.shards), indent=2))
    else:
        observed = build(args.tree, args.reverse)
        proofs.require(proofs.serialize(observed) == raw, "original E9825 outputs differ from the ledger")
        requests = data["requests"]
        cases = sum(len(row["cases"]) for row in requests["status_cases"].values())
        cases += len(requests["enum_cases"]) + len(requests["function_cases"])
        cases += sum(len(row["cases"]) for row in data["usage"]["commands"].values())
        cases += len(data["storage_mode"]["cases"])
        print(f"Verified {len(cohort(data))} original camera diagnostic tags across {cases} output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
