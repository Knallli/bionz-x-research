#!/usr/bin/env python3
"""Verify E9873 original initialized last-resumed and last-focused media queries."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

from tools.research import cpmap_shards
from tools.research import elf_leaf_specs as specs
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as indexed
from tools.research import libmpr_iflog_oracles as scalar
from tools.research import libmpr_iflog_sequence_contracts as sequence
from tools.research import libmpr_iflog_sequence_oracles as oracle
from tools.research import libmpr_legacy_mp4_factories as factory
from tools.research import libmpr_object_family_contracts as thread
from tools.research import libmpr_original_loader_tls as loader
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9873"
LEDGER = scope.MAP / "synchronous-media-query-contracts.jsonl"
LEDGER_SHA256 = "2b617d918482978ac48cce77b69bd4f608571e483faf386ccdaff193cdaf661f"
SHARD = scope.MAP / "shards/M1B_mprif_feacore_api.json"
LIBOBJ_SHA256 = specs.LIBRARIES["libobj"].image_sha256
CALLERS = {0x89CA0C: (0x814F72, 0x1031D4, 0x136C39C), 0x89CA3C: (0x8146CE, 0x104458, 0x136C97C)}

ROOTS = {0x89CA0C: (0x8E8D88, 0x549BEC, 0x8E8D4C, 0x8EB764, 0xBB4, 0x00, 0x1000004A),
         0x89CA3C: (0x8E8E14, 0x549C72, 0x8E8DD8, 0x8EACF8, 0xBB8, 0x5C, 0x1000004B)}
TYPED = (1, 2, 4, 8, 16, 0, 0x80, 0x100, 0x200, 0x200000, 0x400)
HISTORY_CELL = 0xCF75FC
ARENA = 0x56000000
OBJECT = ARENA + 0x100
MEDIA = ARENA + 0x1000
LOCK = ARENA + 0x2800
OUTPUT = ARENA + 0x2900


class Bridge(sequence.SequenceBridge):
    def __init__(self, tree, provider, tls):
        super().__init__(tree, provider)
        self.tls_places = {}
        factory.FactoryBridge.initialize_allocator(self, tree, tls)
        self.user.mem_map(factory.TLS - 0x1000, 0x1000, orig.RW)
        self.user.mem_map(ARENA, 0x3000, orig.RW)
        libc = self.image.by_name['libc.so.6']
        pthread = self.image.by_name['libpthread.so.0']
        destination = libc.base + thread.PTHREAD_CALLBACKS
        ready = libc.base + thread.PTHREAD_ACTIVE
        original = pthread.base + thread.NPTL_TABLE
        table = self.image.read(original, thread.NPTL_TABLE_BYTES)
        self.call(libc.base + 0xAAC69, pthread.base + 0x1A1EC, pthread.base + 0x46F1, original, svc_limit=0)
        if self.user.mem_read(destination, len(table)) != table or self.words(ready, 1) != [1]:
            raise ValueError('The installed original NPTL table differs')
        if self.words(self.mpr + HISTORY_CELL, 1) != [0]:
            raise ValueError('Cold original history allocation differs')
        self.call(self.mpr + 0x8E8D21, svc_limit=0)
        self.history, = self.words(self.mpr + HISTORY_CELL, 1)
        self.history_lock, = self.words(self.history + 0xB8, 1)
        if not (factory.HEAP <= self.history < factory.HEAP + factory.HEAP_SIZE
                and factory.HEAP <= self.history_lock < factory.HEAP + factory.HEAP_SIZE
                and self.user.mem_read(self.history, 0xB8) == bytes(0xB8)):
            raise ValueError('The native history factory or initialized owned state differs')
        self.call(self.mpr + 0x8E8D21, svc_limit=0)
        if self.words(self.mpr + HISTORY_CELL, 1) != [self.history]:
            raise ValueError('The already initialized history factory changed ownership')
        self.call(self.mpr + 0x720F95, LOCK, 0, svc_limit=0)

    def _on_unapplied(self, cpu, access, address, size, value, user):
        if size == 4 and address in self.tls_places:
            if self.words(address, 1) != [self.tls_places[address]]:
                raise ValueError('An original-loader reconciled TLS word changed')
            return
        return super()._on_unapplied(cpu, access, address, size, value, user)

    def _on_code(self, cpu, address, width, user):
        if 0xFFFF0FA0 <= address < 0xFFFF0FE0 and width == 4 and address % 4 == 0:
            self.trace[address] += 1
            return
        return super()._on_code(cpu, address, width, user)


def replay(bridge: Bridge, database: Path, reverse: bool):
    raw = xref.Image(bridge.image.by_name['libmpr.so'].data)
    code = xref.FlowDecoder(raw)
    entries = indexed.index_rows(raw, database, set(ROOTS), symbol_prefix='_ZN5MprIf')
    libobj = bridge.image.by_name["libObj.so"]
    if sha256(libobj.data).hexdigest() != LIBOBJ_SHA256:
        raise ValueError("The original native caller image differs")
    states = {int(row["vaddr"], 16): row for row in cpmap_shards.load_shard(SHARD)["exports"]}
    for va in sorted(ROOTS, reverse=reverse):
        setter, fea, snapshot, getter, kind_field, which, api = ROOTS[va]
        if int.from_bytes(raw.read(va + 44, 4), 'little') != api:
            raise ValueError('The stock synchronous API identifier differs')
        size, symbol, shard = entries[va]
        state = states[va]
        if (state["symbol"] != symbol or state["size"] != size or shard != "M1B"
                or (state["state"] != "DECOMPILED" and not (state["state"] == "SPEC_READY" and EVIDENCE in state["evidence"]))):
            raise ValueError(f"{va:#x}: exact synchronous export grade origin differs")
        caller, plt, slot = CALLERS[va]
        absolute = libobj.base + slot
        binding = bridge.image.places[absolute]
        if (bridge.image.plt_entry(libobj.base + plt) != absolute
                or binding.get("symbol") != symbol or binding.get("value") != (bridge.mpr + va) | 1):
            raise ValueError(f"{va:#x}: native caller does not bind to the exact synchronous query")
        caller_code = xref.FlowDecoder(xref.Image(libobj.data)).decode(caller, caller + 0x70, True)
        branch = caller_code.insns[caller]
        if branch.mnemonic != "blx" or branch.op_str != f"#{plt:#x}":
            raise ValueError(f"{va:#x}: native caller's exact original call instruction differs")
        cases = tuple(enumerate((0, *range(1,11), 0x20, 0xFFFFFFFF)))
        rows = []
        own = set()
        bridge.put(OBJECT, 0)
        records = (scalar.record_words(*scalar.header(api, 0, True)), scalar.record_words(0xE1, 0x4000 | api & 255, 0))
        for mode in ((1, 0) if reverse else (0, 1)):
            if bridge.words(bridge.history + which, 1) != [0]:
                raise ValueError('The authentic empty history changed before the query')
            bridge.user.mem_write(OUTPUT - 8, b'\xD7' * 24)
            visible, receipt = bridge.run(va, size, oracle.Input((OBJECT, OUTPUT, OUTPUT+4, 0), records), bool(mode), 0)
            if bridge.user.mem_read(OUTPUT - 8, 24) != b'\xD7' * 8 + bytes(8) + b'\xD7' * 8:
                raise ValueError('The original empty query did not return two guarded zero outputs')
            own.update(visible)
            rows.append([mode, 0, None, 0, receipt])
        for mode in ((1, 0) if reverse else (0, 1)):
            for i, kind in reversed(cases) if reverse else cases:
                bridge.user.mem_write(MEDIA, b'\xD7' * 0xC00)
                bridge.put(MEDIA + kind_field, kind)
                bridge.put(MEDIA + 0xBBC, 0x12130000 + 0x1234*i)
                bridge.put(MEDIA + 0xBC0, MEDIA)
                bridge.put(MEDIA + 0xBCC, LOCK)
                bridge.user.mem_write(MEDIA + 0xBD0, bytes(1))
                index = (i if i < 13 else 0)
                bridge.call(bridge.mpr + setter | 1, index, MEDIA, svc_limit=0)
                if bridge.words(bridge.history + which, 1) != [MEDIA]:
                    raise ValueError('Original producer did not publish the named media')
                typed = TYPED[kind] if kind < len(TYPED) else 0
                baseline = bytearray(b'\xD7' * 24)
                bridge.user.mem_write(OUTPUT - 8, bytes(baseline))
                baseline[8:16] = (0x12130000 + 0x1234*i).to_bytes(4, 'little') + typed.to_bytes(4, 'little')
                before_history = bridge.user.mem_read(bridge.history, 0xBC)
                bridge.call(bridge.mpr + setter | 1, 22, MEDIA, svc_limit=0)
                if bridge.user.mem_read(bridge.history, 0xBC) != before_history:
                    raise ValueError('Out-of-range native registration changed history')
                visible, receipt = bridge.run(va, size, oracle.Input((OBJECT, OUTPUT, OUTPUT+4, 0), records), bool(mode), i & 1)
                if (bridge.user.mem_read(OUTPUT - 8, 24) != baseline or bridge.words(bridge.history + which, 1) != [MEDIA]
                        or tuple(bridge.trace[bridge.mpr + entry] for entry in (fea, snapshot, getter)) != (1, 1, 1)):
                    raise ValueError('Original synchronous media reply, guards or provider route differ')
                own.update(visible)
                rows.append([mode, i, kind, typed, receipt])
        if own != set(code.decode(va, va+size, True).insns):
            raise ValueError('Complete original synchronous export coverage differs')
        flow = code.decode(va, va + size, True)
        original_body = b"".join(raw.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
        yield {"va": va, "name": symbol, "shard": shard, "size": size, "cases": len(rows),
               "instructions": len(own), "body_sha256": sha256(original_body).hexdigest(),
               "native_caller": caller, "caller_got": slot,
               "receipt_sha256": sha256(json.dumps(sorted(rows, key=repr), sort_keys=True).encode()).hexdigest()}



def build(tree: Path, database: Path, reverse: bool = False) -> bytes:
    tls = loader.replay_layout(tree, reverse)
    results = {}
    providers = reversed(indexed.PROVIDER_BASES) if reverse else indexed.PROVIDER_BASES
    for provider in providers:
        bridge = Bridge(tree, provider, tls)
        results[bridge.mpr] = sorted(replay(bridge, database, reverse), key=lambda row: row["va"])
    layout = indexed.EXPECTED_MPR_BASES
    if set(results) != set(layout) or results[layout[0]] != results[layout[1]]:
        raise ValueError("Original media query receipts disagree between linkage layouts")
    rows = results[layout[0]]
    if len(rows) != 2 or any(row["cases"] != 28 for row in rows):
        raise ValueError("The fixed original initialized media query census differs")
    metadata = {"kind": "meta", "evidence": EVIDENCE, "schema": "libmpr-synchronous-media-query-v1",
                "libobj_sha256": LIBOBJ_SHA256, "layouts": layout, "cases_per_layout": 56,
                "linked_sets": [orig.LINKED_SETS_BY_PROVIDER_BASE[base] for base in indexed.PROVIDER_BASES]}
    lines = [metadata, *({"kind": "function", **row} for row in rows)]
    return b"".join(json.dumps(line, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii") + b"\n"
                    for line in lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("verify", "build"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--db", type=Path, default=indexed.DATABASE)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if (args.action == "build") != (args.out is not None):
        parser.error("--out is required only for build")
    actual = build(args.tree, args.db, args.reverse)
    if args.action == "build":
        with args.out.open("xb") as stream:
            stream.write(actual)
    else:
        expected = LEDGER.read_bytes()
        if sha256(expected).hexdigest() != LEDGER_SHA256 or expected != actual:
            raise SystemExit("The E9873 original synchronous query ledger differs")
    print(f"E9873 verified 2 original synchronous media queries at both layouts, SHA-256 {sha256(actual).hexdigest()}")


if __name__ == "__main__":
    main()
