#!/usr/bin/env python3
"""Verify configured MprIfLog operations through the original userspace and recorder."""
from __future__ import annotations

import argparse
from collections.abc import Set
import hashlib
import json
from pathlib import Path
import sqlite3
import struct

from tools.research import cpmap_shards
from tools.research import elf_leaf_specs as specs
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_oracles as oracle
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_original_logger_kernel as kernel
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9818"
SCHEMA = "libmpr-iflog-contracts-v1"
LEDGER = scope.MAP / "iflog-contracts.jsonl"
LEDGER_SHA256 = "b703d69b71a60eee92ccc6fa44b592bbca65edb1eea2ee2e3ead1628f9a45269"
DATABASE = scope.ROOT / "artifacts/analysis/libmpr-map/libmpr_map.sqlite"
PROVIDER_BASES = (0x10000000, 0x14000000)
EXPECTED_MPR_BASES = (0x10600000, 0x14600000)
RECORD_SIZE = 28
RING_MARKER = b"\xA5" * kernel.RING_SIZE
FRAME_SENTINEL = 0x52345689
RECORDER_ENTRY = 0x6CEC64
RECORDER_FLAG_LITERAL = 0x904 - 0x790
WAIT_LOOP_RESUME = 0xF78 - 0xF40
CURSOR_OFFSET = 0x14
COUNT_OFFSET = 0x1C


def digest(data: bytes | bytearray) -> str:
    return hashlib.sha256(data).hexdigest()


def encode(record: dict | list) -> bytes:
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


class OracleMismatch(ValueError):
    """The original queued or recorded bytes disagree with the typed oracle."""


def index_rows(image: xref.Image, database: Path,
               entries: Set[int] = oracle.ENTRIES, *,
               symbol_prefix: str | tuple[str, ...] = "_ZN8MprIfLog") -> dict[int, tuple[int, str, str]]:
    expected_image = specs.LIBRARIES["libmpr"].image_sha256
    if digest(image.data) != expected_image:
        raise ValueError("The original libmpr image identity differs")
    symbols = {entry.va: entry for entry in specs.exported_entries(image.data)}
    rows = {}
    uri = f"{database.resolve().as_uri()}?mode=ro"
    with sqlite3.connect(uri, uri=True) as db:
        if dict(db.execute("SELECT key, value FROM meta"))["image_sha256"] != expected_image:
            raise ValueError("The SQLite index has a different image identity")
        for va in sorted(entries):
            entry = symbols[va]
            symbol, = entry.symbols
            name, domain = db.execute("SELECT name, domain FROM functions WHERE vaddr = ?", (va,)).fetchone()
            indexed_size, export_domain = db.execute(
                "SELECT size, domain FROM exports WHERE symbol = ? AND vaddr = ?", (symbol, va)
            ).fetchone()
            later = db.execute(
                "SELECT COUNT(*) FROM functions WHERE vaddr > ? AND vaddr < ?", (va, va + entry.size)
            ).fetchone()[0]
            earlier = db.execute(
                "SELECT COUNT(*) FROM exports WHERE vaddr < ? AND vaddr + size > ?", (va, va)
            ).fetchone()[0]
            if (not entry.thumb or not symbol.startswith(symbol_prefix) or symbol != name
                    or indexed_size != entry.size or export_domain != domain or later or earlier):
                raise ValueError(f"{va:#x}: export identity or complete function ownership differs")
            rows[va] = (entry.size, symbol, domain)
    return rows


def disabled_drain(bridge: orig.LoggerBridge) -> dict:
    guest = bridge.kernel
    worker = guest.ulog["__ulogio_listener_thread_entry"]
    stop = "worker iteration complete"
    result = guest.execute(worker, orig.QUEUE,
                           bracket=(worker + WAIT_LOOP_RESUME, stop), expected_stop=stop)
    required = ("osal_rcv_msg_tmo", "ulogio_api_handler", "osal_free_msg", "vpool_free")
    if (any(result["known_paths"].get(name) != 1 for name in required)
            or "ulogio_lbm_record" in result["known_paths"]):
        raise ValueError("The original disabled listener did not drain and free without recording")
    bridge.queued_message = None
    return result


def compare_payload(bridge: orig.LoggerBridge, payload: bytes) -> int:
    address = bridge.queued_message
    if address is None:
        raise ValueError("No original send owns the expected message")
    if (bridge.words(address - 4, 1) != [orig.QUEUE]
            or bridge.words(address, 1) != [kernel.LOG_ID << 16 | 2]
            or bridge.words(address + 8, 1) != [len(payload)]
            or bytes(bridge.user.mem_read(address + 0x18, len(payload))) != payload):
        raise OracleMismatch("Original header or body differs from the typed payload oracle")
    return address


class Replay:
    """One bounded linked image, original initialized driver pool, and declared empty rings."""

    def __init__(self, tree: Path, provider_base: int, database: Path) -> None:
        self.bridge = orig.LoggerBridge(tree, counter=0x101, provider_base=provider_base)
        self.kernel = self.bridge.kernel
        module = self.bridge.image.by_name["libmpr.so"]
        self.image = xref.Image(module.data)
        self.decode = xref.FlowDecoder(self.image)
        self.rows = index_rows(self.image, database)
        self.logger = self.bridge.mpr + RECORDER_ENTRY
        self.gate = self.kernel.words(self.kernel.ulog["ulogio_api_handler"] + RECORDER_FLAG_LITERAL, 1)[0]
        self.serial = 0

    def case(self, va: int, size: int, vector: oracle.Input, enabled: int, index: int) -> tuple[set[int], dict]:
        bridge, guest = self.bridge, self.kernel
        if bridge.active_message is not None or bridge.queued_message is not None:
            raise ValueError("A previous case still owns an original allocator block")

        # Each operation has an empty caller-declared ring and separate stack inputs.
        # The original clock state and driver allocator stay live across cases.
        bridge.syscalls.clear()
        self.serial += 1
        counter = 0x101 + self.serial * 16
        guest.set_counter(counter)
        start = guest.ring_start
        offset = kernel.RING_SIZE - 3 if index % 2 else 17
        cursor = start + offset
        guest.put(guest.ring, 0, start, kernel.RING_SIZE, kernel.RING_SIZE - 1, cursor, cursor, cursor, 0, 0)
        guest.cpu.mem_write(start, RING_MARKER)
        before = guest.read(guest.ring, 36)
        frames = vector.stack + (FRAME_SENTINEL,) * (4 - len(vector.stack))
        bridge.put(bridge.stack_top, *frames)
        if vector.guest_words:
            bridge.put(orig.USER_DATA, *vector.guest_words, FRAME_SENTINEL)

        run = bridge.call((bridge.mpr + va) | 1, *vector.registers)
        seen = {pc - bridge.mpr for pc in bridge.trace if bridge.mpr + va <= pc < bridge.mpr + va + size}
        commands = [event["command"] for event in bridge.syscalls]
        if (commands != [orig.ALLOC, orig.SYNC_DIRECT, orig.SEND]
                or any(event["kernel"]["r0"] != 0 for event in bridge.syscalls)
                or bridge.trace[self.logger] != 1 or run["r0"] != 0):
            raise ValueError("Original logger did not allocate, timestamp, send and return exactly once")

        timestamp = kernel.COUNTER_OFFSET + counter
        clock = [{"address": kernel.COUNTER_ADDRESS, "width": 4, "value": counter, "pc": 0x6012571C}]
        if (guest.clock_reads != clock
                or bridge.syscalls[1]["result_words"][5:] != [0, timestamp, 0]):
            raise ValueError("Original timing path differs from the counter oracle")
        if vector.guest_words:
            expect = [*vector.guest_words, FRAME_SENTINEL]
            if bridge.words(orig.USER_DATA, len(expect)) != expect:
                raise ValueError("The original caller's structured input or guard changed")

        payload = struct.pack("<6H", *vector.words)
        queued = compare_payload(bridge, payload)
        if index == 0:
            try:
                compare_payload(bridge, payload[:-1] + bytes((payload[-1] ^ 1,)))
            except OracleMismatch:
                pass
            else:
                raise ValueError("A changed expected payload was accepted")
        expected_ring = bytearray(RING_MARKER)
        record = b""
        if enabled:
            result = bridge.consume(payload)
            worker = result["worker"]
            record = result["record"]
            expected = struct.pack("<IHHQ", len(payload), kernel.LOG_ID, 0, timestamp) + payload
            if record != expected or len(record) != RECORD_SIZE:
                raise OracleMismatch("The original output record differs from the independent expected record")
            for index, value in enumerate(expected):
                expected_ring[(offset + index) % kernel.RING_SIZE] = value
        else:
            worker = disabled_drain(bridge)
            if guest.read(guest.ring, 36) != before:
                raise ValueError("The disabled original recorder changed its header")
        if guest.read(start, kernel.RING_SIZE) != expected_ring:
            raise OracleMismatch("The original ring or its untouched bytes differ")

        cursor_after = guest.words(guest.ring + CURSOR_OFFSET, 1)[0] - start
        count = guest.words(guest.ring + COUNT_OFFSET, 1)[0]
        orig.recycle(bridge, queued)
        if bridge.active_message is not None or bridge.queued_message is not None:
            raise ValueError("Original consume and recycle left unexpected block ownership")
        return seen, {
            "arguments": [vector.registers, vector.stack, vector.guest_words],
            "payload_sha256": digest(payload),
            "record_sha256": digest(record),
            "record_bytes": len(record),
            "timestamp": timestamp,
            "r0": run["r0"],
            "cursor": [offset, cursor_after],
            "count": count,
            "writer_instructions": run["instructions"],
            "listener_instructions": worker["instructions"],
            "ioctl_instructions": [event["kernel"]["instructions"] for event in bridge.syscalls],
        }

    def export(self, va: int, size: int, symbol: str, domain: str) -> dict:
        flow = self.decode.decode(va, va + size, True)
        vectors = tuple(oracle.cases(self.image, va))
        if flow.unresolved_tables or not flow.insns or not vectors:
            raise ValueError(f"{va:#x}: incomplete own CFG or typed input coverage")
        own = set(flow.insns)
        modes = {}
        for enabled in (1, 0):
            self.kernel.put(self.gate, enabled)
            executed = set()
            receipts = []
            for index, vector in enumerate(vectors):
                try:
                    seen, result = self.case(va, size, vector, enabled, index)
                except (ValueError, kernel.ReplayBoundary) as error:
                    raise ValueError(f"{va:#x}/{enabled}/{index}: {error}") from error
                executed.update(seen)
                receipts.append(result)
            if own != executed:
                raise ValueError(f"{va:#x}/{enabled}: own CFG differs "
                                 f"(missing={sorted(own - executed)}, stray={sorted(executed - own)})")
            modes[str(enabled)] = {"cases": len(receipts), "results_sha256": digest(encode(receipts))}
        body = b"".join(self.image.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
        return {"va": va, "size": size, "symbol": symbol, "function_shard": domain,
                "instructions": len(own), "body_sha256": digest(body), "recorder_modes": modes}

    def run(self) -> list[dict]:
        return [self.export(va, *fields) for va, fields in self.rows.items()]


def build(tree: Path, database: Path, reverse_bases: bool = False) -> tuple[dict, list[dict]]:
    runs = {}
    rows = None
    bases = tuple(zip(PROVIDER_BASES, EXPECTED_MPR_BASES, strict=True))
    for provider_base, mpr_base in reversed(bases) if reverse_bases else bases:
        replay = Replay(tree, provider_base, database)
        if replay.bridge.mpr != mpr_base:
            raise ValueError("The pinned original libmpr provider base differs")
        observed = replay.run()
        if rows is not None and rows != observed:
            changed = [f"{old['va']:#x}" for old, new in zip(rows, observed, strict=True) if old != new]
            raise ValueError(f"The normalized original outcomes changed at {', '.join(changed)} on rebasing")
        rows = observed
        runs[str(provider_base)] = {"libmpr_base": mpr_base, "linked_set_sha256": replay.bridge.image.set_sha256}
    header = {"schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": specs.LIBRARIES["libmpr"].image_sha256,
              "rows": len(rows), "linked_runs": runs, "kernel_input_sha256": kernel.PINS}
    return header, rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "record"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse-bases", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite an existing receipt at {args.ledger}")
    if args.command == "verify":
        recorded = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        if digest(recorded) != LEDGER_SHA256:
            raise ValueError(f"Unexpected {EVIDENCE} ledger SHA-256")
    header, rows = build(args.tree, args.db, reverse_bases=args.reverse_bases)
    generated = b"\n".join(encode(record) for record in [header, *rows]) + b"\n"
    if args.command == "verify":
        if generated != recorded:
            raise ValueError(f"The original replay did not reproduce the {EVIDENCE} ledger")
    else:
        cpmap_shards.atomic_write(args.ledger, generated.decode("ascii"))
    per_mode = sum(row["recorder_modes"]["1"]["cases"] for row in rows)
    print(f"{EVIDENCE}: {len(rows)} exact exports, {per_mode} enabled and {per_mode} rejected recording cases per layout, "
          f"sha256 {digest(generated)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
