"""Verify E9874 original libmpr diagnostics through buffered stock libc stdout."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import libmpr_avc_entry_producer as original
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_media_state_output_contracts as media
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research.libmpr_request_storage_contracts import DiagnosticSources

EVIDENCE = "E9874"
LEDGER = scope.MAP / "stdio-tag-contracts.jsonl"
LEDGER_SHA256 = "3a8caf30f0d26b449c63e9793507bcbf84eabd6c6cd6d82c5879809ef645c878"
BASE = 0x02000000
GUARD = b"\xA5" * 16
QUEUE = 0x2CD74C
QUEUE_HEADERS = (0x2CD752, 0x2CD75E, 0x2CD766, 0x2CD76E, 0x2CD77C, 0x2CD784, 0x2CD78A)
QUEUE_LABEL, QUEUE_BYTE = 0x2CD794, 0x2CD7A2
TIMER = 0x51B2B8
TIMER_WRONG_SOURCE = 0x51B2CE
TIMER_REPORT, TIMER_BYTE, TIMER_END = (0x51B2DA, 0x51B2E8, 0x51B2F2)
MUX_TEST, MUX_BOUNDARY = 0x611A9C, 0x611B1E
MUX_PREAMBLE = (
    (0x611AA2, None), (0x611AAC, None), (0x611AB2, None), (0x611AB8, None), (0x611ABE, None),
    (0x611AC6, 0), (0x611ACE, 0x80000001), (0x611AD6, 0x80000002), (0x611ADE, 0xC7000001),
    (0x611AE6, 0xC7000002), (0x611AEC, None), (0x611AF2, None), (0x611AFA, 4), (0x611B02, 8),
    (0x611B0A, 16), (0x611B10, None), (0x611B18, 1),
)


def original_string(sources, load):
    return sources.string(sources.source_pointer(load, load))


def stdout_fixture(tree, capacity):
    machine = original.SeededMachine(tree, BASE)
    libc = machine.libc
    stream = libc.base + libc.defined["_IO_2_1_stdout_"].value
    stream_cell = libc.base + libc.defined["stdout"].value
    setvbuf = libc.base + libc.defined["setvbuf"].value
    buffer = machine.reserve(capacity + 2 * len(GUARD)) + len(GUARD)
    machine.uc.mem_write(buffer - len(GUARD), GUARD + b"\xA7" * capacity + GUARD)
    proofs.require(machine.word(stream_cell) == stream, "Original stdout object identity differs")
    proofs.require(machine.call_absolute(setvbuf, (stream, buffer, 0, capacity)) == 0
                   and machine.word(stream + 0x1C) == buffer and machine.word(stream + 0x20) == buffer + capacity,
                   "Original setvbuf did not install the declared stdout range")
    return machine, stream, buffer


def stdout_bytes(machine, stream, buffer, capacity, expected):
    tail = capacity - len(expected)
    proofs.require(tail > 0 and machine.word(stream + 0x10) == buffer
                   and machine.word(stream + 0x14) == buffer + len(expected), "Original stdout write position differs")
    proofs.require(machine.read(buffer - len(GUARD), capacity + 2 * len(GUARD)) ==
                   GUARD + expected + b"\xA7" * tail + GUARD, "Original stdout bytes or guards differ")
    return {"stdout_size": len(expected), "stdout_sha256": sha256(expected).hexdigest(), "capacity": capacity}


def queue_dump(tree, sources, reverse):
    cases = {}
    variants = ((3, 2, 1, 1, 0, 0x400), (4, 3, 0, 1, 1, 0x600), (0, 3, 1, 1, 1, 0x400))
    for size, limit, full, read, write, capacity in media.ordered(variants, reverse):
        machine, stream, buffer = stdout_fixture(tree, capacity)
        content, record = machine.reserve(0x20), machine.reserve(0x20)
        payload = bytes((0xE2 + i * 7) & 0xFF for i in range(size * limit))
        storage = payload.ljust(0x20, b"\xA6")
        fields = ring.packed(0, content, size, limit, full, read, write).ljust(0x20, b"\xB4")
        machine.uc.mem_write(content, storage)
        machine.uc.mem_write(record, fields)
        count = (write + limit - read) % limit or full * limit
        values = (content, size, limit, full, count, read, write)
        expected = b"".join(original_string(sources, load).replace(b"%ld", b"%d") % value
                            for load, value in zip(QUEUE_HEADERS, values, strict=True))
        label = original_string(sources, QUEUE_LABEL).replace(b"%04ld", b"%04d")
        byte = original_string(sources, QUEUE_BYTE)
        for item in range(limit):
            record_bytes = payload[item * size:(item + 1) * size]
            expected += label % item + b"".join(byte % value for value in record_bytes) + b"\n"
        machine.call_absolute(BASE + QUEUE, (record,))
        proofs.require(machine.trace.count(0x191C9C) == 7 + limit * (size + 1)
                       and machine.trace.count(0x192050) == limit, "Original queue output call count differs")
        proofs.require(machine.read(content, len(storage)) == storage and machine.read(record, len(fields)) == fields,
                       "Original queue diagnostic changed its inputs")
        case = stdout_bytes(machine, stream, buffer, capacity, expected)
        case.update(width=size, record_count=limit, queue_count=count)
        cases[f"queue-{size}-{limit}-{full}"] = case
    return cases


def wrong_timer_message(tree, sources, reverse):
    cases = {}
    required = int.from_bytes(sources.original.read(0x51B350, 4), "little")
    variants = ((0x654321, bytes(range(24)), 0x400), (0xFFFFFFFF, bytes(range(255, 231, -1)), 0x600))
    for header, payload, capacity in media.ordered(variants, reverse):
        machine, stream, buffer = stdout_fixture(tree, capacity)
        record = machine.reserve(0x20)
        fields = ring.packed(header) + payload + GUARD[:4]
        message = record + 4
        machine.uc.mem_write(record, fields)
        proofs.require(header != required, "The timer case must select the wrong-source diagnostic")
        expected = original_string(sources, TIMER_WRONG_SOURCE) % header
        expected += original_string(sources, TIMER_REPORT).replace(b"%p", b"0x%x") % message
        expected += b"".join(original_string(sources, TIMER_BYTE) % value for value in payload)
        expected += original_string(sources, TIMER_END) + b"\n"
        machine.call_absolute(BASE + TIMER, (message,))
        proofs.require(machine.trace.count(0x191C9C) == 26 and machine.trace.count(0x1920B8) == 1
                       and 0x51B2FA not in machine.trace and machine.read(record, len(fields)) == fields,
                       "Original timer diagnostic path or input differs")
        case = stdout_bytes(machine, stream, buffer, capacity, expected)
        case.update(source_header=header, required_header=required, message_sha256=sha256(payload).hexdigest())
        cases[f"timer-{header}"] = case
    return cases


def mux_preamble(tree, sources, reverse):
    cases = {}
    loads = [load for load, _ in MUX_PREAMBLE]
    legal_loads = set(loads)
    expected = b"".join(original_string(sources, load) + b"\n" if value is None
                        else original_string(sources, load) % value for load, value in MUX_PREAMBLE)
    for capacity in media.ordered((0x400, 0x700), reverse):
        machine, stream, buffer = stdout_fixture(tree, capacity)
        case = {}

        def observe(cpu, _address, _width, _data):
            case.update(stdout_bytes(machine, stream, buffer, capacity, expected))
            machine.stop_reason = "original-mux-test-boundary"
            cpu.emu_stop()

        boundary = BASE + MUX_BOUNDARY
        handle = machine.uc.hook_add(machine.unicorn.UC_HOOK_CODE, observe, begin=boundary, end=boundary)
        machine.trace.clear()
        try:
            status = machine.run_profile(MUX_TEST, "args-zero")
        finally:
            machine.uc.hook_del(handle)
        proofs.require(status == "original-mux-test-boundary" and machine.trace[-1] == MUX_BOUNDARY
                       and [pc for pc in machine.trace if pc in legal_loads] == loads,
                       "Original mux test preamble or boundary differs")
        case["boundary"] = MUX_BOUNDARY
        cases[f"mux-{capacity}"] = case
    return cases


def build(tree, reverse):
    source = DiagnosticSources(tree)
    sites = {
        "CS_Queue": ((QUEUE, QUEUE_LABEL),), "UTIMER": ((TIMER, TIMER_REPORT),),
        "MXFW_TEST": tuple((MUX_TEST, load) for load in (0x611AA2, 0x611AAC, 0x611AB2, 0x611ABE, 0x611AF2)),
    }
    index = {tag: tuple((load, source.source_tag(tag, owner, load) - source.base) for owner, load in entries)
             for tag, entries in sites.items()}
    groups = (queue_dump, wrong_timer_message, mux_preamble)
    cases = {}
    for group in media.ordered(groups, reverse):
        cases.update(group(tree, source, reverse))
    return {"schema": "libmpr-stdio-tags-v1", "evidence": EVIDENCE, "image_sha256": proofs.IMAGE_SHA256,
            "kernel_helper_sha256": original.TEMPLATE_SHA256, "sites": index, "cases": cases, "substituted_calls": 0}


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
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9874 proof ledger")
    result = build(args.tree, args.reverse)
    payload = proofs.serialize(result)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        proofs.require(payload == stored, "Original E9874 tag results differ")
    print(f"{EVIDENCE}: {len(result['sites'])} original tags, {len(result['cases'])} exact cases, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
