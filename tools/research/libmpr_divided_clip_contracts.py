"""Verify E9880 stock divided-clip request publication and rejection paths."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
from struct import unpack

from tools.research import cpmap_shards
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_diagnostic_contracts as ring
from tools.research import libmpr_iflog_contracts as index
from tools.research import libmpr_legacy_mp4_factories as allocator
from tools.research import libmpr_media_state_output_contracts as media
from tools.research import libmpr_original_loader_tls as loader
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_residual_table_contracts as proofs
from tools.research import libmpr_synchronous_media_queries as history

EVIDENCE = "E9880"
LEDGER = scope.MAP / "divided-clip-contracts.jsonl"
LEDGER_SHA256 = "0c74cdc970de6ede2cd636cc40875de5e9e64bb41e6e93163302f7d0e11acd34"
MANAGER, INTERFACE = (0x76AB68, 0x7A6B84)
ENTRIES = {MANAGER: 0x13C, INTERFACE: 0x8C}
REQUEST = 0x23000088
WIRE_SIZE = 0x80
QUEUE_CTOR, QUEUE_PUSH, QUEUE_POP = (0x7214A8, 0x721514, 0x721788)
RECEIVER_STATE = 0x5D000000
OWNER, WRAPPER, QUEUE = (RECEIVER_STATE + offset for offset in (0x100, 0x400, 0x2000))
LOG_INFO, CONSOLE, REGISTRY_LOCK = (RECEIVER_STATE + offset for offset in (0x3000, 0x3100, 0x3400))
ENTRY_OUTPUT, POP_WORDS, POP_DATA = (RECEIVER_STATE + offset for offset in (0x3600, 0x3800, 0x3900))
TEXT_RING = RECEIVER_STATE + 0x4000
TEXT_CONTEXTS = (0xCEDAA4, 0xCEDAA8, 0xCEDAB0, 0xCED790, 0xC36D00)
MARKER = b"\xD7"
DIAG_START = (268501168, 50332497, 920592349)
DIAG_SUCCESS = (268501168, 67109713, 938287083)
DIAG_FAILURE = (268566704, 340224, 1104609312)
DIAG_TRAILER = (268566704, 340224, 1102512127)
DIAG_REJECTION = {
    "undersized": ((268501168, 117441361, 988618731), DIAG_SUCCESS),
    "busy": ((268501168, 117441361, 987701213), (268501168, 67109713, 937369565)),
}


def expected_diagnostics(mode):
    if mode == "ready":
        rows = (DIAG_START, DIAG_SUCCESS)
    else:
        middle, end = DIAG_REJECTION[mode]
        rows = (DIAG_START, middle, DIAG_FAILURE, end, DIAG_TRAILER)
    return tuple(ring.packed(*row) for row in rows)


def initialize_text_ring(bridge):
    for index, (offset, capacity) in enumerate(((0x100, 0x400), (0x800, 0x800))):
        cursors = TEXT_RING + index * 8
        descriptor = TEXT_RING + 0x20 + index * 0x10
        start = TEXT_RING + offset
        bridge.put(bridge.stack_top, capacity)
        bridge.call(bridge.mpr + 0x7CCF69, descriptor, cursors, cursors + 4, start, svc_limit=0)
        proofs.require(bridge.words(descriptor, 4) == [cursors, cursors + 4, start, capacity],
                       "The original text ring descriptor differs")
    for index, slot in enumerate(TEXT_CONTEXTS):
        context = TEXT_RING + 0x40 + index * 0x10
        bridge.call(bridge.mpr + 0x7CB0A5, context, orig.USER_DATA + 0x80, 0, svc_limit=0)
        bridge.put(bridge.mpr + slot, context)
    mode, = bridge.words(bridge.mpr + 0x7CBD7C, 1)
    bridge.user.mem_write(mode, bytes(1))
    bridge.put(bridge.mpr + 0xCEC3C4, TEXT_RING, TEXT_RING + 0x20, TEXT_RING + 0x30)
    bridge.put(bridge.mpr + 0xCEC910, 0xFFFFFFFF)


def initialized(tree, provider, tls, capacity, busy):
    bridge = history.Bridge(tree, provider, tls)
    bridge.kernel.put(bridge.gate, 0)
    bridge.user.mem_map(RECEIVER_STATE, 0x5000, orig.RW)
    initialize_text_ring(bridge)
    bridge.put(OWNER + 4, LOG_INFO)
    bridge.put(OWNER + 0xC, CONSOLE)
    bridge.put(OWNER + 0xB0C, QUEUE)
    bridge.put(WRAPPER + 0x2C, OWNER)
    bridge.put(OWNER + 0x144, int(busy))
    bridge.put(bridge.mpr + 0xCE9E44, 1)
    bridge.put(bridge.mpr + 0xCE9E48, REGISTRY_LOCK)
    bridge.call(bridge.mpr + 0x7CB0A5, CONSOLE, LOG_INFO, 0, svc_limit=0)
    for address in (OWNER + 0x124, OWNER + 0x150, OWNER + 0x218, REGISTRY_LOCK):
        bridge.call(bridge.mpr + 0x720F95, address, 0, svc_limit=0)
    pthread = bridge.image.by_name["libpthread.so.0"]
    for name, address in (("pthread_mutex_init", OWNER + 0x27C), ("pthread_cond_init", OWNER + 0x298)):
        run = bridge.call(pthread.base + pthread.defined[name].value, address, 0, svc_limit=0)
        proofs.require(run["r0"] == 0, f"The original {name} failed")
    run = bridge.call(bridge.mpr + QUEUE_CTOR + 1, QUEUE, 4, capacity, svc_limit=0)
    fields = bridge.words(QUEUE, 6)
    storage = fields[-1]
    proofs.require(run["r0"] == QUEUE and fields[1:5] == [4, capacity, 0, 0]
                   and allocator.HEAP <= storage < allocator.HEAP + allocator.HEAP_SIZE - 4 * (capacity + 12),
                   "Original message queue allocation or fields differ")
    return bridge, storage


def constructed_payload(variant):
    condition = ring.packed(*([0] * 21 if not variant else [1, 0, 1] + [0] * 18))
    entry = ring.packed(*([0] * 6 if not variant else [1, 0, 7, 0, 1, 0]))
    arguments = ring.packed(variant, 1 + variant, 24 + variant, ENTRY_OUTPUT, 0x28 + variant)
    return condition + entry + arguments


def populated_queue(bridge, storage, capacity):
    length = 4 * (capacity + 12)
    adjacent = (bytes(bridge.user.mem_read(storage - 8, 8)), bytes(bridge.user.mem_read(storage + length, 8)))
    bridge.user.mem_write(storage, MARKER * length)
    return adjacent


def verify_payload(bridge, storage, payload, capacity, accepted, adjacent):
    length = 4 * (capacity + 12)
    record = ring.packed(REQUEST, 0, WIRE_SIZE) + payload if accepted else b""
    proofs.require(bytes(bridge.user.mem_read(storage - 8, length + 16)) ==
                   adjacent[0] + record + MARKER * (length - len(record)) + adjacent[1],
                   "Original request queue wire image or adjacent guards differ")
    proofs.require(bridge.words(QUEUE + 0xC, 2) == [0, int(accepted)], "Original sender queue indices differ")
    if not accepted:
        return
    bridge.user.mem_write(POP_WORDS - 8, MARKER * 28)
    bridge.user.mem_write(POP_DATA - 8, MARKER * (WIRE_SIZE + 16))
    bridge.put(bridge.stack_top, POP_WORDS + 8, 0)
    result = bridge.call(bridge.mpr + QUEUE_POP + 1, QUEUE, POP_WORDS, POP_WORDS + 4, POP_DATA, svc_limit=0)
    proofs.require(result["r0"] == 0 and bridge.words(QUEUE + 0xC, 2) == [1, 0]
                   and bytes(bridge.user.mem_read(POP_WORDS - 8, 28)) == MARKER * 8 + record[:12] + MARKER * 8
                   and bytes(bridge.user.mem_read(POP_DATA - 8, WIRE_SIZE + 16)) == MARKER * 8 + payload + MARKER * 8,
                   "Original dequeue record, copied payload or indices differ")


def replay(tree, provider, tls, entry, mode, variant):
    capacity = WIRE_SIZE - 1 if mode == "undersized" else WIRE_SIZE
    bridge, storage = initialized(tree, provider, tls, capacity, mode == "busy")
    payload = constructed_payload(variant)
    adjacent = populated_queue(bridge, storage, capacity)
    bridge.payloads = expected_diagnostics(mode)
    bridge.user.mem_write(ENTRY_OUTPUT - 8, MARKER * 40)
    bridge.user.mem_write(bridge.stack_top, payload[12:] + MARKER * 8)
    runner = bridge.call(bridge.mpr + entry + 1, OWNER if entry == MANAGER else WRAPPER,
                         *unpack("<III", payload[:12]), svc_limit=20, instruction_limit=16000)
    if bridge.queued_message is not None:
        bridge.drain()
    accepted = mode == "ready"
    result = 0 if accepted else (0x31000005 if entry == MANAGER else 9)
    command_count = len(bridge.payloads)
    proofs.require(runner["r0"] == result and len(bridge.outputs) == command_count
                   and not any(event["kernel"]["r0"] for event in bridge.syscalls)
                   and [event["command"] for event in bridge.syscalls] == [orig.ALLOC, orig.SYNC_DIRECT, orig.SEND] * command_count
                   and bridge.queued_message is None and bridge.active_message is None,
                   "Original sender result or logger ownership differs")
    hit = bridge.trace
    proofs.require(hit[bridge.mpr + MANAGER] == 1 and hit[bridge.mpr + 0x785664] == int(entry == INTERFACE)
                   and hit[bridge.mpr + QUEUE_PUSH] == int(mode != "busy")
                   and hit[bridge.mpr + 0x782806] == int(mode != "busy")
                   and hit[bridge.mpr + 0x782842] == int(accepted), "Original manager, admission or notification path differs")
    stack_expected = payload[12:] + MARKER * 8
    if entry == INTERFACE:
        source, = bridge.words(bridge.mpr + 0x7A6C08, 1)
        stack_expected = ring.packed(source, 0x9FC, 0) + stack_expected[12:]
    stack_after = bytes(bridge.user.mem_read(bridge.stack_top, len(stack_expected)))
    proofs.require(stack_after == stack_expected,
                   f"{entry:#x}/{mode}: original producer changed stack offsets "
                   f"{[i for i, (a, b) in enumerate(zip(stack_expected, stack_after, strict=True)) if a != b]}")
    proofs.require(bytes(bridge.user.mem_read(ENTRY_OUTPUT - 8, 40)) == MARKER * 40,
                   f"{entry:#x}/{mode}: original producer changed the guarded asynchronous output")
    proofs.require(bridge.words(OWNER + 0x144, 1) == [1] and bridge.words(bridge.mpr + 0xCE9E44, 1) == [2],
                   "Original admission flag or service reference differs")
    manager_code = {pc - bridge.mpr for pc in hit if bridge.mpr + MANAGER <= pc < bridge.mpr + MANAGER + ENTRIES[MANAGER]}
    iface_code = {pc - bridge.mpr for pc in hit if bridge.mpr + INTERFACE <= pc < bridge.mpr + INTERFACE + ENTRIES[INTERFACE]}
    code = {MANAGER: manager_code, INTERFACE: iface_code}
    verify_payload(bridge, storage, payload, capacity, accepted, adjacent)
    report = {"mode": mode, "argument_variant": variant, "status": result, "queue_slot_bytes": capacity,
              "request_header": [REQUEST, 0, WIRE_SIZE] if accepted else [],
              "payload_sha256": sha256(payload).hexdigest() if accepted else None,
              "signal_calls": int(accepted), "diagnostic_messages": command_count}
    return bridge.image.by_name["libmpr.so"].data, code, report


def build(tree, reverse):
    tls = loader.replay_layout(tree, reverse)
    all_layouts = []
    for provider in media.ordered(index.PROVIDER_BASES, reverse):
        cases = {}
        union = {entry: set() for entry in ENTRIES}
        variants = (("ready", 0), ("ready", 1), ("undersized", 1), ("busy", 1))
        for entry in media.ordered(tuple(ENTRIES), reverse):
            for mode, variant in media.ordered(variants, reverse):
                raw, code, result = replay(tree, provider, tls, entry, mode, variant)
                cases[f"{entry:x}-{mode}-{variant}"] = result
                for address, pcs in code.items():
                    union[address].update(pcs)
        image = xref.Image(raw)
        decoder = xref.FlowDecoder(image)
        entries = index.index_rows(image, index.DATABASE, set(ENTRIES), symbol_prefix=("_ZN7AviMMgr", "_ZN9AviMMgrIf"))
        coverage = {}
        for entry, size in ENTRIES.items():
            decoded = decoder.decode(entry, entry + size, True).insns
            proofs.require(union[entry] == set(decoded), f"Original {entry:#x} executable instruction ownership differs")
            size_index, name, shard = entries[entry]
            proofs.require(size_index == size and shard == "M2B", "Original divided-clip export identity differs")
            coverage[f"{entry:x}"] = {"instructions": len(decoded), "size": size, "name": name}
        all_layouts.append((cases, coverage))
    proofs.require(all_layouts[0] == all_layouts[1], "Original divided-clip linkage layouts disagree")
    cases, coverage = all_layouts[0]
    return {"schema": "libmpr-divided-clip-transport-v1", "evidence": EVIDENCE, "image_sha256": proofs.IMAGE_SHA256,
            "cases": cases, "exports": coverage, "substituted_calls": 0}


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
        proofs.require(sha256(stored).hexdigest() == LEDGER_SHA256, "Unexpected E9880 proof ledger")
    result = build(args.tree, args.reverse)
    payload = proofs.serialize(result)
    if args.action == "record":
        cpmap_shards.atomic_write(args.ledger, payload.decode("ascii"))
    else:
        proofs.require(payload == stored, "Original divided-clip request behavior differs")
    print(f"{EVIDENCE}: {len(result['cases'])} exact cases at two layouts, SHA-256 {sha256(payload).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
