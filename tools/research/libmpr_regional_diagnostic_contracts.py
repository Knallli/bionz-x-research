#!/usr/bin/env python3
"""Verify E9834 original libmpr regional and dubbing diagnostic output."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_media_output_contracts import verify_call
from tools.research.libmpr_media_state_output_contracts import GUARD, RECORD, ordered, run_slice, text, thumb_lr
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9834"
SCHEMA = "libmpr-regional-diagnostic-output-v1"
LEDGER = proofs.tags.MAP / "regional-diagnostic-output-contracts.json"
LEDGER_SHA256 = "84a1a3e5cf278183110a1b334392b936b85da853a49cfd340a7cb2dd62a50673"
COMMAND = 0x886B80
COMMAND_WRITER = 0x874968
COMMAND_ERROR_WRITER = 0x876C50
BLOCK = 0x347D2C
BLOCK_WRITER = 0x33F67C
BLOCK_TAG = "mb_BadBlockEmergence"
POST = 0x378330
POST_TAG = "DubbinbListPostProcess"
POST_FIELDS = ((0x37836C, 0x37836E, 0x7CB2E8), (0x378378, 0x37837A, 0x7CB290),
               (0x378382, 0x378384, 0x7CB2BE), (0x37838C, 0x37838E, 0x7CB2BE),
               (0x378396, 0x378398, 0x7CB2BE))
COUNT_WRITER = 0x6384AC
COUNT_SOURCES = ((0x62D764, 0x62D772, 0x62D774, 0x62D7C0, 0x62D7C2),
                 (0x62DA4C, 0x62DA5A, 0x62DA5C, 0x62DAA8, 0x62DAAA))


def set_context(m, address, enabled):
    m.fixture(address, m.context[:8] + bytes((enabled, 0, 0, 0)))


def replay_command(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    head = m.source_pointer(COMMAND, 0x886F26)
    body = m.source_tag("bDifference", COMMAND, 0x886F2E)
    proofs.require(m.source_tag("vQuality", COMMAND, 0x886F2E) == body, "dubbing help tags differ in source identity")
    root = m.source_pointer(COMMAND, 0x886B86)
    log = m.source_pointer(COMMAND, 0x886F22)
    proofs.require(all(log == m.source_pointer(COMMAND, site) for site in (0x886B90, 0x886F2C)),
                   "dubbing help and missing-root paths use different original contexts")
    verify_call(m, COMMAND, 0x886F28, COMMAND_WRITER)
    verify_call(m, COMMAND, 0x88704E, COMMAND_WRITER)
    verify_call(m, COMMAND, 0x886B92, COMMAND_ERROR_WRITER)
    normal = b"[P]" + m.string(head) + b"\r\n" + b"[P]" + m.string(body) + b"\r\n"
    absent = b"[P]" + text(m, 0x874990, 0x87499C) + text(m, COMMAND_ERROR_WRITER, 0x876C56) + b"\r\n"
    calls = []

    def called(cpu, site, _size, _data):
        calls.append((site - m.base, m.reg(0), m.reg(1), m.reg(2), thumb_lr(m, cpu)))

    roots = [("argc-13", 13, True, True, 0), ("argc-15-wrap", 15, True, True, proofs.WRAP),
             ("argc-zero", 0, True, True, 0), ("disabled", 13, True, False, 0),
             ("missing-root", 13, False, True, 0), ("missing-root-disabled", 13, False, False, 0)]
    cases = {}
    initial = GUARD + bytes(0x38) + GUARD
    for name, argc, present, enabled, start in ordered(roots, reverse):
        m.uc.mem_write(RECORD - len(GUARD), initial)
        m.fixture(root, ring.packed(RECORD if present else 0))
        set_context(m, log, enabled)
        calls.clear()
        hooks = [m.code(site, called) for site in (COMMAND_WRITER, COMMAND_ERROR_WRITER)]
        with m.observe(hooks):
            cases[name] = m.run(COMMAND, (argc, RECORD), start, (normal if present else absent) if enabled else b"", return_value=1)
        picked = [call for call in calls if call[0] == COMMAND_WRITER]
        expected = [(COMMAND_WRITER, log, head, 1, 0x886F2D), (COMMAND_WRITER, log, body, 1, 0x887053)] if present else []
        errors = [(arg, lr) for site, arg, _, _, lr in calls if site == COMMAND_ERROR_WRITER]
        proofs.require(picked == expected and errors == ([] if present else [(log, 0x886B97)])
                       and m.uc.mem_read(RECORD - len(GUARD), len(initial)) == initial,
                       f"{name}: original dubbing command path or guarded data differs")
        cases[name].update(argc=argc, context=enabled, manager_present=present)
    return {"entry": hex(COMMAND), "usage_source": hex(body - m.base), "cases": cases,
            "tags": ["bDifference", "vQuality"]}


def replay_blocks(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    scratch = m.source_pointer(BLOCK_WRITER, 0x33F694)
    proofs.require(scratch == m.source_pointer(0x33F540, 0x33F546), "block diagnostic formatter/output storage differs")
    gate = m.source_pointer(0x33F570, 0x33F570)
    adjacent_gate = m.source_pointer(0x33F590, 0x33F590)
    proofs.require(adjacent_gate == scratch + 0x201, "secondary logger gate no longer neighbors the format buffer")
    cache = m.source_pointer(0x33E300, 0x33E336)
    lookup_format = m.source_pointer(0x33E300, 0x33E308)
    failed_format = m.source_tag(BLOCK_TAG, BLOCK, 0x347D92)
    marked_format = m.source_tag(BLOCK_TAG, BLOCK, 0x347DC2)
    verify_call(m, BLOCK, 0x347D96, BLOCK_WRITER)
    verify_call(m, BLOCK, 0x347DC4, BLOCK_WRITER)
    verify_call(m, BLOCK, 0x347DB6, 0x33E300)
    libc = m.image.by_name["libc.so.6"]
    provider, = {libc.base + symbol.value for symbol in libc.symbols if symbol.name == "vsnprintf" and symbol.value}
    mapped_got = m.image.plt_slots[m.base + 0x192210]
    proofs.require(m.word(mapped_got - m.base) == provider, "original diagnostic PLT is not pinned libc vsnprintf")
    base_scratch = GUARD + b"\x3D" * 0x200 + GUARD[:1] + b"\0" + GUARD[2:]
    reads, writer_arguments, contents = [], [], []

    def linkage(cpu, _site, _size, _data):
        variadic = int.from_bytes(cpu.mem_read(m.reg(3), 4), "little")
        writer_arguments.append((m.reg(0), m.reg(1), m.reg(2), variadic, thumb_lr(m, cpu)))

    def formatted(cpu, _site, _size, _data):
        contents.append((m.reg(0), bytes(cpu.mem_read(scratch - len(GUARD), len(base_scratch)))))

    def observed_cache(_cpu, _access, address, size, _value, _data):
        reads.append((m.pc(), address - cache, size))

    def one_conversion(pointer, token, block):
        literal = m.string(pointer)
        proofs.require(literal.count(b"%") == 1 and literal.count(token) == 1,
                       "original block diagnostic conversion differs")
        return literal.replace(token, str(block).encode())

    modes = [("prior-error", False, 37, 1, True, 0), ("prior-error-wrap", False, 104, 0x59, True, proofs.WRAP),
             ("prior-success", False, 37, 0, True, 0), ("prior-error-disabled", False, 37, 1, False, 0),
             ("cached-marked", True, 37, 1, True, 0), ("cached-marked-wrap", True, 104, 3, True, proofs.WRAP),
             ("cached-unmarked", True, 37, 0, True, 0), ("cached-marked-disabled", True, 37, 1, False, 0)]
    results = {}
    for name, cached, block, status, enabled, start in ordered(modes, reverse):
        m.fixture(gate, bytes((enabled,)))
        m.fixture(cache + block, bytes((status,)))
        m.fixture(scratch - len(GUARD), base_scratch)
        initial = GUARD + b"\x44" * 8 + GUARD
        m.uc.mem_write(RECORD - len(GUARD), initial)
        reads.clear()
        writer_arguments.clear()
        contents.clear()
        messages = []
        if cached and enabled:
            messages.append((lookup_format, one_conversion(lookup_format, b"%d", block), block))
        if status and enabled:
            messages.append((marked_format, m.string(marked_format), None) if cached else
                            (failed_format, one_conversion(failed_format, b"%u", block), block))
        expected = b"".join(message + b"\r\n" for _, message, _ in messages)
        data = bytearray(base_scratch)
        snapshots = []
        for _, message, _ in messages:
            data[len(GUARD):len(GUARD) + len(message) + 1] = message + b"\0"
            snapshots.append((len(message), bytes(data)))
        if cached:
            entry, end = 0x347DB2, 0x347DC8 if status else 0x347DDC
            wanted = initial[:len(GUARD) + 7] + bytes((status,)) + GUARD
            args = ()
        else:
            entry, end = 0x347D8E, 0x347D9A if status else 0x347DB2
            wanted = initial
            args = (status,)
        hook_provider = (m.unicorn.UC_HOOK_CODE, linkage, provider & ~1, provider & ~1)
        hooks = (m.code(0x33F69C, formatted), m.memory(cache + block, 1, observed_cache, relative=False), hook_provider)
        results[name] = run_slice(m, entry, end, {"r4": block, "r7": RECORD}, start, expected, hooks, args=args)
        proofs.require(len(writer_arguments) == len(messages), f"{name}: original vsnprintf call count differs")
        for (dst, cap, fmt, arg, lr), (pointer, _, number) in zip(writer_arguments, messages, strict=True):
            proofs.require((dst, cap, fmt, lr) == (scratch, 0x200, pointer, 0x33F69D)
                           and (number is None or arg == number), f"{name}: original variadic handoff differs")
        expected_reads = [(pc, block, 1) for pc in (0x33E338, 0x33E344)] if cached else []
        proofs.require(contents == snapshots and reads == expected_reads
                       and m.uc.mem_read(RECORD - len(GUARD), len(wanted)) == wanted,
                       f"{name}: original scratch output, cache read or guarded local result differs")
        results[name].update(block=block, status=status, cached=cached, gate=enabled, stop=hex(end))
    return {"cases": results, "tags": [BLOCK_TAG]}


def replay_postprocess(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    sources = [m.source_pointer(POST, load) for load, _, _ in POST_FIELDS]
    proofs.require(m.source_tag(POST_TAG, POST, 0x37836C) == sources[0], "original postprocess source differs")
    final = m.source_tag(POST_TAG, POST, 0x3783AC)
    for _, call, writer in POST_FIELDS:
        verify_call(m, POST, call, writer)
    verify_call(m, POST, 0x3783B2, 0x7CB2E8)
    calls = []

    def called(cpu, site, _size, _data):
        calls.append((site - m.base, m.reg(0), m.reg(1), m.reg(2), m.reg(3), thumb_lr(m, cpu)))

    modes = [("pre-dispatch", False, 0x1234, 23, 26, 1, True, 0),
             ("pre-dispatch-wrap", False, 0x89ABCDEF, 179, 441, 0, True, proofs.WRAP),
             ("pre-dispatch-disabled", False, 0x1234, 23, 26, 1, False, 0),
             ("post-dispatch", True, 17, 0, 0, 0, True, 0),
             ("post-dispatch-wrap", True, 103, 0, 0, 0, True, proofs.WRAP),
             ("post-dispatch-disabled", True, 17, 0, 0, 0, False, 0)]
    results = {}
    obj = GUARD + ring.packed(0, 0, 0, ring.CONTEXT) + GUARD
    hooks = tuple(m.code(site, called) for site in (0x7CB2E8, 0x7CB290, 0x7CB2BE))
    for name, after, identifier, kind, count, flag, enabled, start in ordered(modes, reverse):
        m.uc.mem_write(RECORD - len(GUARD), obj)
        m.uc.mem_write(ring.CONTEXT, m.context[:8] + bytes((enabled, 0, 0, 0)))
        calls.clear()
        if after:
            entry, end = 0x3783AC, 0x3783B6
            saved, args = {"r4": RECORD}, (identifier,)
            outputs = [(final, b"")]
            expected_calls = [(0x7CB2E8, ring.CONTEXT, final, 0x3783B7)]
        else:
            entry, end = 0x37836A, 0x37839C
            saved = {"r4": RECORD, "r5": identifier, "r6": count, "r8": kind, "r9": flag}
            args = ()
            outputs = list(zip(sources, (b"", f"{identifier:08X}".encode(), str(kind).encode(), str(count).encode(),
                                        str(flag).encode()), strict=True))
            expected_calls = [(writer, ring.CONTEXT, source, (call + 4) | 1)
                              for source, (_, call, writer) in zip(sources, POST_FIELDS, strict=True)]
        expected = b"".join(b"[P]" + m.string(source) + rendered + b"\r\n" for source, rendered in outputs)
        results[name] = run_slice(m, entry, end, saved, start, expected if enabled else b"", hooks, args=args)
        proofs.require([(site, ctx, source, lr) for site, ctx, source, _, _, lr in calls] == expected_calls,
                       f"{name}: original post-process writer handoffs differ")
        if after:
            proofs.require(m.reg(5) == identifier, f"{name}: original post-dispatch result preservation differs")
        else:
            numbers = [(r2, r3) for _, _, _, r2, r3, _ in calls[1:]]
            proofs.require(numbers[0] == (8, identifier) and [r2 for r2, _ in numbers[1:]] == [kind, count, flag],
                           f"{name}: original pre-dispatch numerical arguments differ")
        proofs.require(m.uc.mem_read(RECORD - len(GUARD), len(obj)) == obj,
                       f"{name}: original post-process guarded input differs")
        results[name].update(after_dispatch=after, fields=[identifier, kind, count, flag], gate=enabled)
    return {"owner": hex(POST), "cases": results, "tags": [POST_TAG]}


def replay_count(tree: Path, reverse: bool) -> dict:
    m = DiagnosticSources(tree)
    logs = m.source_pointer(COUNT_WRITER, COUNT_WRITER)
    proofs.require(logs == m.source_pointer(0x6383A0, 0x6383A0), "count help and invalid reports use different contexts")
    m.fixture(logs, ring.packed(ring.CONTEXT))
    calls = []

    def called(cpu, _site, _size, _data):
        calls.append((m.reg(0), thumb_lr(m, cpu)))

    cases = [("usage", 1, True, 0), ("usage-wrap", 0, True, proofs.WRAP), ("usage-disabled", 1, False, 0),
             ("argc-two", 2, True, 0), ("invalid-token", 3, True, 0)]
    argv = GUARD + ring.packed(RECORD + 0x20, RECORD + 0x28, RECORD + 0x30) + GUARD
    inputs = (b"cmd\0", b"31\0", b"declared-invalid\0")
    results = {}
    for owner, load, call, error_load, error_call in ordered(COUNT_SOURCES, reverse):
        source = m.source_tag("DUBCNT", owner, load)
        error = m.source_pointer(owner, error_load)
        verify_call(m, owner, call, COUNT_WRITER)
        verify_call(m, owner, error_call, COUNT_WRITER)
        outcome = {}
        for name, argc, enabled, start in ordered(cases, reverse):
            m.uc.mem_write(RECORD - len(GUARD), argv)
            m.uc.mem_write(ring.CONTEXT, m.context[:8] + bytes((enabled, 0, 0, 0)))
            for i, token in enumerate(inputs):
                m.uc.mem_write(RECORD + 0x20 + 8 * i, token)
            calls.clear()
            hooks = (m.code(COUNT_WRITER, called),)
            if argc < 3:
                output = b"[P]" + m.string(source) + b"\r\n" if argc < 2 and enabled else b""
                outcome[name] = run_slice(m, owner, call + 4, {}, start, output, hooks, args=(argc, RECORD))
                expected_calls = [(source, (call + 4) | 1)] if argc < 2 else []
            else:
                output = b"\r\n[P]" + m.string(error) + b"\r\n"
                with m.observe(hooks):
                    outcome[name] = m.run(owner, (argc, RECORD), start, output, return_value=0)
                expected_calls = [(error, (error_call + 4) | 1)]
            proofs.require(calls == expected_calls and m.uc.mem_read(RECORD - len(GUARD), len(argv)) == argv
                           and all(m.uc.mem_read(RECORD + 0x20 + 8 * i, len(token)) == token for i, token in enumerate(inputs)),
                           f"{name}: original count diagnostic handoff or guarded argv differs")
            outcome[name].update(argc=argc, gate=enabled)
        results[hex(owner)] = {"source": hex(source - m.base), "cases": outcome}
    return {"sources": results, "tags": ["DUBCNT"]}


REPLAY_GROUPS = (("command", replay_command), ("blocks", replay_blocks), ("postprocess", replay_postprocess),
                 ("count", replay_count))
TAG_DOMAINS = {"bDifference": "M2D", BLOCK_TAG: "M2D", "vQuality": "M9R", POST_TAG: "M9R", "DUBCNT": "M9R"}


def build(tree: Path, reverse: bool = False) -> dict:
    groups = {name: replay(tree, reverse) for name, replay in ordered(REPLAY_GROUPS, reverse)}
    return {"schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": proofs.IMAGE_SHA256,
            "linked_set_sha256": proofs.LINKED_SHA256, "xref_sha256": proofs.tags.XREF_SHA256, **groups}


def checked_ledger(path: Path) -> tuple[dict, bytes]:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    proofs.require(hashlib.sha256(raw).hexdigest() == LEDGER_SHA256, "E9834 ledger SHA-256 differs")
    data = json.loads(raw)
    seen = {tag for name, _ in REPLAY_GROUPS for tag in data[name]["tags"]}
    proofs.require(data["schema"] == SCHEMA and data["evidence"] == EVIDENCE and seen == TAG_DOMAINS.keys(),
                   "E9834 ledger cohort or schema differs")
    return data, raw


def plan(directory: Path) -> dict:
    seen, moves = set(), []
    for path in sorted(directory.glob("M*.json")):
        shard = json.loads(path.read_bytes())
        proofs.require(shard["image_sha256"] == proofs.IMAGE_SHA256, f"{path.name}: wrong image")
        for item in shard["tags"]:
            tag = item["tag"]
            if tag not in TAG_DOMAINS:
                continue
            proofs.require(tag not in seen and shard["domain"] == TAG_DOMAINS[tag], f"{tag}: unexpected shard ownership")
            seen.add(tag)
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            proofs.require(item["state"] == "LOCATED" and EVIDENCE not in item["evidence"], f"{tag}: unexpected prior grade")
            moves.append({"tag": tag, "prior": "LOCATED", "shard": shard["domain"]})
    proofs.require(seen == TAG_DOMAINS.keys(), f"missing E9834 shard tags: {sorted(TAG_DOMAINS.keys() - seen)}")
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
        print(json.dumps(plan(args.shards), indent=2))
    else:
        observed = build(args.tree, args.reverse)
        proofs.require(proofs.serialize(observed) == raw, "original E9834 diagnostics differ from the ledger")
        cases = sum(len(data[key]["cases"]) for key in ("command", "blocks", "postprocess"))
        cases += sum(len(source["cases"]) for source in data["count"]["sources"].values())
        print(f"Verified {len(TAG_DOMAINS)} original regional diagnostic tags across {cases} output cases")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
