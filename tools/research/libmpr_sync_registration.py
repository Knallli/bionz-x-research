#!/usr/bin/env python3
"""Verify eight E9863 original synchronous callback registration and clear bodies."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import struct

from tools.research import cpmap_shards
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_iflog_contracts as indexed
from tools.research import libmpr_iflog_oracles as scalar
from tools.research import libmpr_iflog_sequence_oracles as oracle
from tools.research import libmpr_logger_application_mixed as mixed
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9863"
LEDGER = scope.MAP / "sync-registration-contracts.jsonl"
LEDGER_SHA256 = "5960efd233c7508be4cae3bd7a6b98a78b42f677db6e28f1880d5a48968a96a3"
SHARD = scope.MAP / "shards/M1B_mprif_feacore_api.json"

SET_COM = 0x8949A8
SET_API = 0x8A1494
SET_FEA = 0x54B7EC
SET_MPR = 0x87D340
CLEAR_COM = 0x89496C
CLEAR_API = 0x89D400
CLEAR_FEA = 0x54B850
CLEAR_MPR = 0x87D404
EXTENTS = {SET_API: 0x8A14C0, SET_FEA: 0x54B850, SET_MPR: 0x87D404,
           CLEAR_API: 0x89D428, CLEAR_FEA: 0x54B878, CLEAR_MPR: 0x87D44C}
CELLS = (0xC2BB68, 0xCEEFF8, 0xCEEFF0, 0xC9E8CC)
SELECTORS = (0, 1, 2, 3, 4, 0x12340003, 0xFFFFFFFF)
CALLBACK = 0x51E349
DISPATCHER = 0x87FE7D
MON_SLOT = 0xCEF000
TRACE = 0xCEF2DD
STOCK_EMPTY = (4, 0, 0, 0)
ARG_VECTOR = mixed.PARAMS


def native(bridge, rva):
    return bridge.mpr + rva


def words(bridge, *vas):
    return tuple(int.from_bytes(bridge.raw.read(va, 4), 'little') for va in vas)


def describe_fields(bridge):
    if words(bridge, 0x87D400, 0x87D3F0, 0x87D3F4, 0x35949C) != CELLS:
        raise ValueError('Original registration cells differ')
    if words(bridge, 0x87D3F8, 0x54B84C) != (DISPATCHER, CALLBACK):
        raise ValueError('Original callback identities differ')
    if tuple(bridge.words(native(bridge, cell), 1)[0] for cell in CELLS) != STOCK_EMPTY:
        raise ValueError('The linked registration has a different cold state')
    bridge.put(native(bridge, MON_SLOT), native(bridge, mixed.CTX))


def labels(bridge, va, count):
    return tuple(map(bridge.text, words(bridge, *range(va, va + 4*count, 4))))


def expected_text(bridge, va, selector, trace, callback, context, predecessor, status):
    body = b''
    previous_selector, _cb, _ctx, _service = predecessor
    setter = va in {SET_API, SET_FEA, SET_MPR}
    skip_mpr = setter and va != SET_MPR and selector not in (0, 3)
    prefix = b'[' + bridge.text(0xB3C05B) + b']'
    if trace and va in {SET_API, SET_FEA}:
        head, field, newline = labels(bridge, 0x54B840, 3)
        body += prefix + head + b'\r\n' + field + str(selector).encode('ascii') + newline
    if trace and va in {CLEAR_API, CLEAR_FEA}:
        body += prefix + bridge.text(0xA3D229) + b'\r\n'
    if skip_mpr:
        return body
    if setter:
        first, second, third, newline = labels(bridge, 0x87D3E0, 4)
        body += first + str(previous_selector).encode('ascii') + second
        body += f'{callback & 0xFFFF:04X}'.encode('ascii') + third + f'{context:08X}'.encode('ascii') + newline
        if status == 10:
            body += bridge.text(0xB2F8F1) + newline
    else:
        body += bridge.text(0xB2F910) + bridge.text(0xA0F19B)
    return body


def cases(bridge, va):
    callback = native(bridge, CALLBACK)
    service = native(bridge, DISPATCHER)
    pre= (STOCK_EMPTY, (0, callback, mixed.CORE, service), (0, callback, 0, 0), (3, 0, mixed.CORE, 0))
    if va in {SET_API, SET_FEA}:
        for selector in SELECTORS:
            for previous in pre:
                for context in (0, mixed.CORE):
                    result = 5 if selector not in {0, 3} or not context else 10 if previous[1] and previous[2] else 0
                    yield selector, callback, context, previous, result
    elif va == SET_MPR:
        for selector in (0, 3, 4, 0xFFFFFFFF):
            for cb in (0, callback):
                for context in (0, mixed.CORE):
                    for previous in pre:
                        result = 5 if not cb or not context else 10 if previous[1] and previous[2] else 0
                        yield selector, cb, context, previous, result
    else:
        for previous in pre:
            yield 0, callback, mixed.CORE, previous, 0


def examine(bridge, va, reverse):
    decoder = xref.FlowDecoder(bridge.raw)
    original = decoder.decode(va, EXTENTS[va], True)
    code = set(original.insns)
    receipts = []
    coverage = set()
    cases_to_run = tuple(cases(bridge, va))
    for enabled in ((1, 0) if reverse else (0, 1)):
        bridge.text_gate(enabled)
        for selector, cb, context, predecessor, result in reversed(cases_to_run) if reverse else cases_to_run:
            bridge.user.mem_write(mixed.OBJECT, mixed.MARKER * 0x6800)
            bridge.put(mixed.OBJECT, mixed.FEA)
            bridge.put(mixed.FEA + 4, context)
            bridge.put(mixed.FEA + 0x94, native(bridge, mixed.CTX))
            guard = bridge.user.mem_read(mixed.OBJECT, 0x6800)
            for cell, before in zip(CELLS, predecessor, strict=True):
                bridge.put(native(bridge, cell), before)
            trace = (selector ^ enabled ^ predecessor[0]) & 1
            bridge.user.mem_write(native(bridge, TRACE), bytes((trace,)))
            if va == SET_API:
                queue = (scalar.record_words(*scalar.header(0x2000004B, 0, True), selector), scalar.record_words(0xE2, 0x404B, result))
                args = (mixed.OBJECT, selector, 0, 0)
            elif va == CLEAR_API:
                queue = (scalar.record_words(0xE2, 0x304C), scalar.record_words(0xE2, 0x404C, result))
                args = (mixed.OBJECT, 0, 0, 0)
            else:
                queue = ()
                args = ((mixed.FEA, selector, 0, 0) if va in {SET_FEA, CLEAR_FEA} else (selector, cb, context, 0))
            cursor = mixed.CAP-7 if selector & 1 else 19
            bridge.put(mixed.SHARED, 0, 0, cursor, cursor)
            bridge.user.mem_write(mixed.SHARED + 0x10, mixed.MARKER * mixed.CONTROL_CAP)
            bridge.user.mem_write(mixed.BUFFER, mixed.MARKER * mixed.CAP)
            reached, receipt = bridge.run(va, EXTENTS[va]-va, oracle.Input(args, queue, result=result), bool(enabled), selector & 1)
            observed = tuple(bridge.words(native(bridge, cell), 1)[0] for cell in CELLS)
            if va in {CLEAR_API, CLEAR_FEA, CLEAR_MPR}:
                expected = STOCK_EMPTY
            elif result == 0:
                expected = (selector, cb, context, native(bridge, DISPATCHER))
            else:
                expected = predecessor
            if observed != expected or bridge.user.mem_read(mixed.OBJECT, 0x6800) != guard:
                raise ValueError(f'{va:#x}: original state mismatch {observed} versus {expected}')
            text = expected_text(bridge, va, selector, trace, cb, context, predecessor, result) if enabled else b''
            bridge.text_check(text, cursor)
            coverage.update(reached)
            receipts.append((enabled, selector, cb, context, predecessor, result, observed, receipt, sha256(text).hexdigest()))
    if coverage != code:
        raise ValueError(f'{va:#x}: owned coverage differs at {[hex(pc) for pc in sorted(code-coverage)]}')
    return {'va': va, 'size': EXTENTS[va]-va, 'instructions': len(coverage), 'cases': len(receipts),
            'sha256': sha256(json.dumps(sorted(receipts, key=repr), sort_keys=True).encode()).hexdigest()}


def command_cases(bridge, va):
    callback = native(bridge, CALLBACK)
    service = native(bridge, DISPATCHER)
    registered = (0, callback, mixed.CORE, service)
    for ready in (0, mixed.OBJECT):
        for before in (STOCK_EMPTY, registered):
            for trace in (0, 1):
                if va == CLEAR_COM:
                    yield ready, before, trace, 0, 0, 0
                    continue
                for argc, argument, selector in ((0, 0, 0), (1, 0, 0), (3, 0, 0),
                                                 (2, 0xB3C7A3, 0), (2, 0xB3C7B0, 1),
                                                 (2, 0xB3C7BD, 2), (2, 0xB3C7CA, 3), (2, 0xB3C787, None)):
                    yield ready, before, trace, argc, argument, selector


def examine_command(bridge, va, reverse):
    end = {SET_COM: 0x894A60, CLEAR_COM: 0x8949A8}[va]
    own = set(xref.FlowDecoder(bridge.raw).decode(va, end, True).insns)
    # The original clear provider puts zero in r0 on every returning path.
    if va == CLEAR_COM:
        own -= {0x894992, 0x894994}
    coverage = set()
    receipts = []
    candidates = tuple(command_cases(bridge, va))
    callback = native(bridge, CALLBACK)
    dispatcher = native(bridge, DISPATCHER)
    prefix = b'[' + bridge.text(0xB3C05B) + b']'
    errors = {5: words(bridge, 0x875964)[0], 10: words(bridge, 0x875978)[0]}
    for mode in ((1, 0) if reverse else (0, 1)):
        bridge.text_gate(mode)
        for ready, before, trace, argc, argument, selector in reversed(candidates) if reverse else candidates:
            bridge.user.mem_write(mixed.OBJECT, mixed.MARKER * 0x6800)
            bridge.put(mixed.OBJECT, mixed.FEA)
            bridge.put(mixed.FEA + 4, mixed.CORE)
            bridge.put(mixed.FEA + 0x94, native(bridge, mixed.CTX))
            bridge.put(ARG_VECTOR, native(bridge, 0xB3C787), native(bridge, argument) if argument else 0)
            guard = bridge.user.mem_read(mixed.OBJECT, 0x6800)
            for cell, state in zip(CELLS, before, strict=True):
                bridge.put(native(bridge, cell), state)
            bridge.put(native(bridge, 0xCEF4A8), ready)
            bridge.user.mem_write(native(bridge, TRACE), bytes((trace,)))
            queue = ()
            text = b''
            after = before
            if not ready:
                text = prefix + bridge.text(0xA1BD69) + bridge.text(0xB2BA6F) + b'\r\n'
            elif va == CLEAR_COM:
                after = STOCK_EMPTY
                queue = (scalar.record_words(0xE2, 0x304C), scalar.record_words(0xE2, 0x404C, 0))
                text = prefix + bridge.text(0xB3C787) + b'\r\n'
                text += expected_text(bridge, CLEAR_API, 0, trace, callback, mixed.CORE, before, 0)
            elif selector is None:
                text = prefix + bridge.text(0xB3C7D7) + b'\r\n'
            else:
                status = 5 if selector not in (0, 3) else 10 if before[1] and before[2] else 0
                if status == 0:
                    after = (selector, callback, mixed.CORE, dispatcher)
                queue = (scalar.record_words(*scalar.header(0x2000004B, 0, True), selector), scalar.record_words(0xE2, 0x404B, status))
                text = prefix + bridge.text(0xB3C834) + b'\r\n'
                text += bridge.text(0xB3C84E) + f'{selector:08X}'.encode('ascii') + b'\r\n'
                text += expected_text(bridge, SET_API, selector, trace, callback, mixed.CORE, before, status)
                if status:
                    text += prefix + bridge.text(0xA1BD69) + bridge.text(errors[status]) + b'\r\n'
            cursor = mixed.CAP-7 if argc & 1 else 19
            bridge.put(mixed.SHARED, 0, 0, cursor, cursor)
            bridge.user.mem_write(mixed.SHARED + 0x10, mixed.MARKER * mixed.CONTROL_CAP)
            bridge.user.mem_write(mixed.BUFFER, mixed.MARKER * mixed.CAP)
            reached, receipt = bridge.run(va, end-va, oracle.Input((argc, ARG_VECTOR, 0, 0), queue, result=1), bool(mode), argc & 1)
            observed = tuple(bridge.words(native(bridge, cell), 1)[0] for cell in CELLS)
            if observed != after or bridge.user.mem_read(mixed.OBJECT, 0x6800) != guard:
                raise ValueError(f'{va:#x}: original command state mismatch {observed} versus {after}')
            try:
                bridge.text_check(text if mode else b'', cursor)
            except ValueError as error:
                raise ValueError(f'{va:#x}/{mode}/{ready:#x}/{trace}/{argc}/{argument:#x}/{before}: {error}') from error
            coverage.update(reached)
            receipts.append((mode, ready, before, trace, argc, argument, selector, observed, receipt, sha256(text if mode else b'').hexdigest()))
    if coverage != own:
        raise ValueError(f'{va:#x}: original command coverage differs at {[hex(pc) for pc in sorted(own-coverage)]}')
    return {'va': va, 'size': end-va, 'instructions': len(coverage), 'cases': len(receipts),
            'sha256': sha256(json.dumps(sorted(receipts, key=repr), sort_keys=True).encode()).hexdigest()}


EXPORTS = {SET_COM, CLEAR_COM, SET_API, CLEAR_API, SET_FEA}
ORIGINS = {CLEAR_FEA: "bounded-pcode-M9R-02.jsonl",
           SET_MPR: "bounded-pcode-entry-chains.jsonl", CLEAR_MPR: "bounded-pcode-entry-chains.jsonl"}
COMMAND_CELLS = {SET_COM: 0xB3DB8C, CLEAR_COM: 0xB3DB98}


def grade_origins(raw, database: Path) -> dict:
    exports = indexed.index_rows(raw, database, EXPORTS, symbol_prefix=("_ZN5MprIf", "_ZN9MprIfMcmd", "_ZN5FeaIf"))
    published = {int(row["vaddr"], 16): row for row in cpmap_shards.load_shard(SHARD)["exports"]}
    claims = {}
    for va, (size, symbol, domain) in exports.items():
        entry = published[va]
        if (domain != "M1B" or entry["symbol"] != symbol or entry["size"] != size
                or (entry["state"] != "DECOMPILED" and not (entry["state"] == "SPEC_READY" and EVIDENCE in entry["evidence"]))):
            raise ValueError(f"{va:#x}: exact M1B export origin differs")
        if va in COMMAND_CELLS and raw.relocated_value(COMMAND_CELLS[va]) != ("rel_relative", va | 1):
            raise ValueError(f"{va:#x}: original monitor command registration differs")
        claims[va] = {"domain": domain, "symbol": symbol, "size": size, "command_cell": COMMAND_CELLS.get(va)}
    with sqlite3.connect(f"{database.resolve().as_uri()}?mode=ro", uri=True) as db:
        for va, source in ORIGINS.items():
            original = db.execute("SELECT name, domain FROM functions WHERE vaddr=?", (va,)).fetchone()
            following = db.execute("SELECT MIN(vaddr) FROM functions WHERE vaddr > ?", (va,)).fetchone()[0]
            source_rows = map(json.loads, (scope.MAP / source).read_bytes().splitlines())
            source_addresses = {int(row[0], 16) for row in source_rows if isinstance(row, list)}
            if original != (None, "M9R") or following != EXTENTS[va] or va not in source_addresses:
                raise ValueError(f"{va:#x}: M9R indexed extent or previous p-code grade differs")
            claims[va] = {"domain": "M9R", "prior_decompiled_ledger": source, "size": following - va}
    return claims


def build(tree: Path, database: Path, reverse: bool = False) -> bytes:
    proofs = {}
    original = None
    provider_bases = indexed.PROVIDER_BASES
    for provider in reversed(provider_bases) if reverse else provider_bases:
        bridge = mixed.Mixer(tree, provider)
        describe_fields(bridge)
        original = bridge.raw
        rows = [examine(bridge, va, reverse) for va in sorted(EXTENTS, reverse=reverse)]
        rows.extend(examine_command(bridge, va, reverse) for va in sorted(COMMAND_CELLS, reverse=reverse))
        proofs[bridge.mpr] = {row["va"]: row for row in rows}
    left, right = indexed.EXPECTED_MPR_BASES
    if original is None or set(proofs) != {left, right} or proofs[left].keys() != proofs[right].keys():
        raise ValueError("The original registration census differs between linkage layouts")
    origins = grade_origins(original, database)
    code = xref.FlowDecoder(original)
    header = {"kind": "meta", "schema": "libmpr-sync-registration-v1", "evidence": EVIDENCE,
              "layouts": (left, right), "cases_per_layout": 520}
    rows = [header]
    for va in sorted(origins):
        a, b = proofs[left][va], proofs[right][va]
        fields = {key: value for key, value in a.items() if key != "sha256"}
        if fields != {key: value for key, value in b.items() if key != "sha256"} or fields["size"] != origins[va]["size"]:
            raise ValueError(f"{va:#x}: original receipt fields differ by linkage layout")
        flow = code.decode(va, va + fields["size"], True)
        body = b"".join(original.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
        rows.append({"kind": "function", **fields, **origins[va], "body_sha256": sha256(body).hexdigest(),
                     "receipt_sha256_by_layout": [a["sha256"], b["sha256"]],
                     "infeasible_error_display": [0x894992, 0x894994] if va == CLEAR_COM else []})
    if len(rows) != 9 or sum(row["cases"] for row in rows[1:]) != header["cases_per_layout"]:
        raise ValueError("The fixed original registration scope differs")
    return b"".join(json.dumps(row, ensure_ascii=True, separators=(",", ":"), sort_keys=True).encode("ascii") + b"\n"
                    for row in rows)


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
            raise SystemExit("The E9863 original synchronous registration ledger differs")
    print(f"E9863 verified 8 original registration and clear bodies at both layouts, SHA-256 {sha256(actual).hexdigest()}")


if __name__ == "__main__":
    main()
