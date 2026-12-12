#!/usr/bin/env python3
"""Verify sequential typed diagnostics in the original userspace and recorder."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct

from tools.research import cpmap_shards
from tools.research import elf_leaf_specs as specs
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as prior
from tools.research import libmpr_iflog_sequence_oracles as oracle
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_original_logger_kernel as kernel
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9824"
LEDGER = scope.MAP / "iflog-sequence-contracts.jsonl"
LEDGER_SHA256 = "f820de425080fc5609eb5e7262e4b907dd8475848b3674061f0f4c29b81003d6"
SHARD = scope.MAP / "shards/M1A_elf_abi_osal_log.json"
COUNTER = 0x101
TIMESTAMP = kernel.COUNTER_OFFSET + COUNTER
GUARD = b"\xD7" * 8
RECORD_STRIDE = 0x100


class SequenceBridge(orig.LoggerBridge):
    """Schedule the original listener between sends into the single-message fixture."""

    def __init__(self, tree: Path, provider_base: int) -> None:
        super().__init__(tree, counter=COUNTER, provider_base=provider_base)
        self.gate, = self.kernel.words(self.kernel.ulog["ulogio_api_handler"] + prior.RECORDER_FLAG_LITERAL, 1)
        self.table, = self.words(self.mpr + 0x799AE4, 1)
        if self.table != self.mpr + oracle.MEDIA_TABLE_RVA or self.words(self.table, 5) != [0] * 5:
            raise ValueError("The original initialized five-word media lookup differs")
        self.payloads: tuple[bytes, ...] = ()
        self.outputs: list[bytes] = []
        self.worker_steps: list[int] = []
        self.blocks: list[int] = []
        self.enabled = False

    def _check_request(self, event: dict) -> int | None:
        destination = super()._check_request(event)
        if event["command"] == orig.ALLOC and self.queued_message is not None:
            self.drain()
        return destination

    def drain(self) -> None:
        index = len(self.outputs)
        if index >= len(self.payloads):
            raise ValueError("The original caller published an extra message")
        data = self.payloads[index]
        block = prior.compare_payload(self, data)
        if index == 0:
            wrong = data[:-1] + bytes((data[-1] ^ 1,))
            try:
                prior.compare_payload(self, wrong)
            except prior.OracleMismatch:
                pass
            else:
                raise ValueError("A wrong queue payload passed the oracle")
        self.blocks.append(block)
        if self.enabled:
            result = self.consume(data)
            record = result["record"]
            steps = result["worker"]["instructions"]
            if record != struct.pack("<IHHQ", 12, kernel.LOG_ID, 0, TIMESTAMP) + data:
                raise prior.OracleMismatch("The original record envelope or body differs")
        else:
            record = b""
            steps = prior.disabled_drain(self)["instructions"]
        self.outputs.append(record)
        self.worker_steps.append(steps)

    def run(self, va: int, size: int, vector: oracle.Input, enabled: bool, index: int) -> tuple[set[int], dict]:
        if self.active_message is not None or self.queued_message is not None:
            raise ValueError("The previous original run left outstanding ownership")
        self.payloads = tuple(struct.pack("<6H", *words) for words in vector.sequences)
        self.outputs.clear()
        self.worker_steps.clear()
        self.blocks.clear()
        self.syscalls.clear()
        self.enabled = enabled
        guest = self.kernel
        guest.set_counter(COUNTER)
        guest.put(self.gate, int(enabled))
        start = guest.ring_start
        offset = kernel.RING_SIZE - 3 if index % 2 else 17
        cursor = start + offset
        guest.put(guest.ring, 0, start, kernel.RING_SIZE, kernel.RING_SIZE - 1, cursor, cursor, cursor, 0, 0)
        guest.cpu.mem_write(start, prior.RING_MARKER)
        before = guest.read(guest.ring, 36)
        self.put(self.table, *vector.table)
        frame = (*vector.stack, *([prior.FRAME_SENTINEL] * (4 - len(vector.stack))))
        self.put(self.stack_top, *frame)
        records = [data + GUARD for data in vector.records]
        for number, data in enumerate(records):
            self.user.mem_write(orig.USER_DATA + number * RECORD_STRIDE, data)

        count = len(vector.sequences)
        run = self.call((self.mpr + va) | 1, *vector.registers, svc_limit=3 * count)
        if self.queued_message is not None:
            self.drain()
        if (len(self.outputs) != count or self.active_message is not None or self.queued_message is not None
                or len(set(self.blocks)) != min(1, count) or run["r0"] != vector.result):
            raise ValueError("Original result, message count or reuse differs")
        if ([event["command"] for event in self.syscalls] != [orig.ALLOC, orig.SYNC_DIRECT, orig.SEND] * count
                or any(event["kernel"]["r0"] for event in self.syscalls)
                or self.trace[self.mpr + orig.LOGGER_VA] != count):
            raise ValueError("The original allocate, timestamp, send cycle differs")
        clock = {"address": kernel.COUNTER_ADDRESS, "width": 4, "value": COUNTER, "pc": 0x6012571C}
        if (guest.clock_reads != [clock] * count
                or any(event["result_words"][5:] != [0, TIMESTAMP, 0] for event in self.syscalls[1::3])):
            raise ValueError("The original clock read and timer reply differ")
        for number, expected in enumerate(records):
            if self.user.mem_read(orig.USER_DATA + number * RECORD_STRIDE, len(expected)) != expected:
                raise ValueError("A structured input or its guard differs")
        if va == oracle.CALLBACK:
            frame = (oracle.media_id(vector.table, vector.stack[0]), *frame[1:])
        if self.words(self.stack_top, 4) != list(frame) or self.words(self.table, 5) != list(vector.table):
            raise ValueError("Original caller stack projection or media table guard differs")

        expected_ring = bytearray(prior.RING_MARKER)
        for position, byte in enumerate(b"".join(self.outputs)):
            expected_ring[(offset + position) % kernel.RING_SIZE] = byte
        after = (offset + prior.RECORD_SIZE * count * enabled) % kernel.RING_SIZE
        if (guest.read(start, kernel.RING_SIZE) != expected_ring
                or guest.words(guest.ring + prior.CURSOR_OFFSET, 1) != [start + after]
                or guest.words(guest.ring + prior.COUNT_OFFSET, 1) != [count * enabled]
                or ((not enabled or not count) and guest.read(guest.ring, 36) != before)):
            raise prior.OracleMismatch("Original ring image, cursor, count or guard differs")
        seen = {pc - self.mpr for pc in self.trace if self.mpr + va <= pc < self.mpr + va + size}
        receipt = {
            "arguments": [vector.registers, vector.stack, vector.table],
            "input_records_sha256": [prior.digest(record) for record in vector.records],
            "r0": run["r0"], "output_records": count, "cursor": [offset, after],
            "queue_sha256": prior.digest(b"".join(self.payloads)),
            "ring_sha256": prior.digest(expected_ring), "timestamp": TIMESTAMP,
            "writer_instructions": run["instructions"], "listener_instructions": list(self.worker_steps),
            "ioctl_instructions": [event["kernel"]["instructions"] for event in self.syscalls],
        }
        return seen, receipt


def trace_export(bridge: SequenceBridge, decoder: xref.FlowDecoder,
                 va: int, size: int, symbol: str, domain: str) -> dict:
    flow = decoder.decode(va, va + size, True)
    if flow.unresolved_tables or not flow.insns:
        raise ValueError(f"{va:#x}: missing exact bounded control flow")
    own = set(flow.insns)
    modes = {}
    for enabled in (False, True):
        executed = set()
        receipts = []
        for index, vector in enumerate(oracle.cases(va)):
            try:
                seen, receipt = bridge.run(va, size, vector, enabled, index)
            except (ValueError, kernel.ReplayBoundary) as error:
                raise ValueError(f"{va:#x}/{int(enabled)}/{index}: {error}") from error
            executed.update(seen)
            receipts.append(receipt)
        if executed != own or not receipts:
            raise ValueError(f"{va:#x}/{int(enabled)}: original own CFG differs "
                             f"(missing={sorted(own - executed)}, stray={sorted(executed - own)})")
        modes[str(int(enabled))] = {"cases": len(receipts), "results_sha256": prior.digest(prior.encode(receipts)),
                                    "messages": sum(row["output_records"] for row in receipts)}
    body = b"".join(decoder.image.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
    return {"va": va, "size": size, "symbol": symbol, "function_shard": domain, "instructions": len(own),
            "body_sha256": prior.digest(body), "recorder_modes": modes}


def build(tree: Path, database: Path, reverse_bases: bool = False) -> bytes:
    runs = {}
    rows = None
    bases = tuple(zip(prior.PROVIDER_BASES, prior.EXPECTED_MPR_BASES, strict=True))
    for provider_base, mpr_base in reversed(bases) if reverse_bases else bases:
        bridge = SequenceBridge(tree, provider_base)
        if bridge.mpr != mpr_base:
            raise ValueError("The pinned original libmpr provider base differs")
        image = xref.Image(bridge.image.by_name["libmpr.so"].data)
        decoder = xref.FlowDecoder(image)
        ownership = prior.index_rows(image, database, oracle.ENTRIES)
        observed = [trace_export(bridge, decoder, va, *values) for va, values in ownership.items()]
        if rows is not None and observed != rows:
            raise ValueError("The normalized original outcomes changed on rebasing")
        rows = observed
        runs[str(provider_base)] = {"libmpr_base": mpr_base, "linked_set_sha256": bridge.image.set_sha256}
    header = {"schema": "libmpr-iflog-sequence-contracts-v1", "evidence": EVIDENCE,
              "image_sha256": specs.LIBRARIES["libmpr"].image_sha256,
              "rows": len(rows), "linked_runs": runs, "kernel_input_sha256": kernel.PINS}
    return b"\n".join(prior.encode(row) for row in [header, *rows]) + b"\n"


def read_ledger(path: Path) -> bytes:
    raw = path.read_bytes().replace(b"\r\n", b"\n")
    if prior.digest(raw) != LEDGER_SHA256:
        raise ValueError(f"Unexpected {EVIDENCE} ledger SHA-256")
    return raw


def apply(ledger: Path, shard: Path) -> int:
    header, *rows = (json.loads(line) for line in read_ledger(ledger).splitlines())
    payload = json.loads(shard.read_bytes())
    domain = payload["domain"]
    if domain != "M1A" or payload["image_sha256"] != header["image_sha256"]:
        raise ValueError("The recorder shard or image identity differs")
    items = {item["symbol"]: item for item in payload["exports"]}
    changed = 0
    for row in rows:
        item = items[row["symbol"]]
        if (row["function_shard"] != domain or int(item["vaddr"], 16) != row["va"]
                or item["size"] != row["size"]):
            raise ValueError(f"{row['symbol']}: the exact export row differs")
        if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
            continue
        if item["state"] != "DECOMPILED" or EVIDENCE in item["evidence"]:
            raise ValueError(f"{row['symbol']}: the prior maturity differs")
        item["state"] = "SPEC_READY"
        item["evidence"].append(EVIDENCE)
        changed += 1
    if not changed:
        return 0
    functions = payload["functions"]
    if changed != len(rows) or functions["decompiled"] < changed:
        raise ValueError("The complete recorder function batch must advance together")
    functions["decompiled"] -= changed
    functions["spec_ready"] += changed
    cpmap_shards.atomic_write(shard, json.dumps(payload, indent=2) + "\n")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("verify", "record", "apply"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=prior.DATABASE)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--shard", type=Path, default=SHARD)
    parser.add_argument("--reverse-bases", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "apply":
        count = apply(args.ledger, args.shard)
        print(f"{EVIDENCE}: {count} export and complete function rows updated")
        return 0
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite an existing receipt at {args.ledger}")
    if args.command == "verify":
        expected = read_ledger(args.ledger)
    observed = build(args.tree, args.db, reverse_bases=args.reverse_bases)
    if args.command == "verify":
        if observed != expected:
            raise ValueError(f"The original replay did not reproduce the {EVIDENCE} ledger")
    else:
        cpmap_shards.atomic_write(args.ledger, observed.decode("ascii"))
    print(f"{EVIDENCE}: {len(oracle.ENTRIES)} exact original export contracts, sha256 {prior.digest(observed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
