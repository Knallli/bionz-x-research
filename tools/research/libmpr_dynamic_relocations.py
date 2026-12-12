#!/usr/bin/env python3
"""Replay stock libmpr.so dynamic relocations and late lazy dependencies."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import struct

from tools.research import elf_plt_providers as plt
from tools.research import libmpr_binding_contracts as lazy
from tools.research import libmpr_binding_replay as stock
from tools.research import libmpr_process_scope as scope
from tools.research.cpmap_shards import atomic_write

EVIDENCE = "E9806"
LEDGER = scope.MAP / "dynamic-relocation-contracts.jsonl"
LEDGER_SHA256 = "e3296d8ba755d35d1bb85dc2d480ab77d900e8232aff18e8ba57ea602fa09116"
LATE_SLOTS = (47, 106, 230, 336)
REL_ENTRY = 0x8628
RELCOUNT_FIELD = 0xBC
MPROTECT_PC = 0x10F3C
TEXT_SIZE = 0xC00000
IMAGE_RANGE = 0xD00000
LD = plt.LDBASE
LIB = plt.LBASE


class RelocationProbe(stock._Probe):
    """Keep the original loader's process-scope setup and serve its text protection pair."""

    def interrupt(self, cpu, number, user):
        arm = self.a
        args = tuple(self.reg(reg) for reg in (arm.UC_ARM_REG_PC, arm.UC_ARM_REG_R7,
                                              arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2))
        protections = getattr(self, "protections", None)
        if (number == 2 and protections is not None and len(protections) < 2
                and args == (LD + MPROTECT_PC, 125, LIB, TEXT_SIZE, 3 if not protections else 5)):
            cpu.mem_protect(*args[2:])
            protections.append(args[4])
            cpu.reg_write(arm.UC_ARM_REG_R0, 0)
            return
        super().interrupt(cpu, number, user)

    def observe_targets(self, cpu, _kind, address, size, value, _user):
        if LIB <= address < LIB + IMAGE_RANGE:
            pc = cpu.reg_read(self.a.UC_ARM_REG_PC) - LD
            self.target_writes.append((pc, address - LIB, size, value))

    def page_size(self):
        rtld_ro = LD + self.loader.defined()["_rtld_global_ro"]["value"]
        self.words(rtld_ro + 0x10, stock.PAGE)

    def stage_original_rel(self):
        req_map = self.maps["libmpr.so"]
        # The PLT stage has separate coverage. Supply the entire stock DT_REL table here.
        self.words(req_map + 0x7C, 0)
        phdr_count = self.lib.e.header["e_phnum"]
        phdr_offset = self.lib.e.header["e_phoff"]
        phdr_size = self.lib.e.header["e_phentsize"]
        stock.require(phdr_size == 32, "Unexpected ELF32 program header size")
        phdr_bytes = self.lib.raw[phdr_offset:phdr_offset + phdr_count * phdr_size]
        phdr = self.reserve(len(phdr_bytes))
        self.engine.mem_write(phdr, phdr_bytes)
        self.words(req_map + 0x150, phdr)
        self.words(req_map + 0x158, phdr_count)
        for field, number, tag in (
            (0x78, 22, "DT_TEXTREL"), (0x64, 17, "DT_REL"), (0x68, 18, "DT_RELSZ"),
            (RELCOUNT_FIELD, 0x6FFF_FFFA, "DT_RELCOUNT"),
        ):
            pointer = self.reserve(8)
            self.words(req_map + field, pointer)
            self.words(pointer, number, self.lib.tags[tag] + (LIB if tag == "DT_REL" else 0))
        self.page_size()
        state = self.engine.mem_read(req_map + 0x194, 1)[0]
        self.engine.mem_write(req_map + 0x194, bytes([state & ~4]))
        return req_map

    def expected_data_providers(self, source: dict[int, dict]) -> dict[int, tuple]:
        result = {}
        for index, row in source.items():
            if not row["rel_dyn"]:
                continue
            provider = row.get("data_prov", row["prov"])
            request = self.requests.get(self.lib.versym[index] & 0x7FFF)
            matched = None
            for labels in self.scope_labels:
                matched = scope.lookup(row["sym"], request, [(n, self.elfs[n]) for n in labels],
                                       self.tables, False)
                if matched:
                    break
            stock.require(provider == (matched[1] if matched else None),
                          f"Data lookup differs from E2752 for dynsym {index}")
            symbol = matched[2] if matched else None
            stock.require(symbol is not None or row["bind"] == "WEAK", "Unexpected absent strong data symbol")
            value = self.bases[provider] + symbol["value"] if symbol else 0
            result[index] = (provider, symbol, value)
        return result

    def replay_rel(self, source: dict[int, dict]) -> tuple[dict, list[dict]]:
        req_map = self.stage_original_rel()
        self.target_writes = []
        self.protections = []
        self.engine.hook_add(self.u.UC_HOOK_MEM_WRITE, self.observe_targets)
        before = {offset: self.read_word(LIB + offset) for offset, _, _ in self.lib.rel_dyn}
        error = self.call(LD + REL_ENTRY, (req_map, self.read_word(req_map + 0x1CC), 0, 0), 10_000_000)
        end = self.reg(self.a.UC_ARM_REG_PC)
        stock.require(not error and end == plt.RT and self.protections == [3, 5]
                      and self.actual_interrupt is None and not self.stderr,
                      f"DT_REL did not return normally at {end:#x}")
        stock.require(len(self.target_writes) == len(self.lib.rel_dyn), "Wrong DT_REL write count")
        actual = {offset: (pc, width, value) for pc, offset, width, value in self.target_writes}
        stock.require(len(actual) == len(self.target_writes), "Duplicate DT_REL write")
        providers = self.expected_data_providers(source)
        relative = hashlib.sha256()
        store_sites = Counter()
        rows = []
        for position, (offset, index, kind) in enumerate(self.lib.rel_dyn):
            pc, width, value = actual[offset]
            store_sites[pc] += 1
            addend = before[offset]
            if kind == 23 and index == 0:
                expected = LIB + addend
                relative.update(struct.pack("<III", offset, value, pc))
            else:
                stock.require(kind in (2, 21), f"Unexpected DT_REL kind {kind}")
                provider, symbol, address = providers[index]
                expected = address + addend if kind == 2 else address
                rows.append({"record": "data", "rel_va": self.lib.tags["DT_REL"] + 8 * position,
                             "offset": offset, "dynsym": index, "type": kind, "provider": provider,
                             "provider_dynsym": symbol["index"] if symbol else None,
                             "addend": addend, "result": value, "store_pc": pc})
            stock.require(width == 4 and value == expected & 0xFFFFFFFF == self.read_word(LIB + offset),
                          f"DT_REL result differs at {offset:#x}")
        stock.require(len(rows) == 1309 and len(actual) == 167961, "Unexpected original relocation census")
        return {"instructions": self.instructions, "text_protections": self.protections,
                "store_sites": dict(sorted(store_sites.items())),
                "relative_writes": len(actual) - len(rows), "relative_sha256": relative.hexdigest()}, rows

    def stage_namespace(self):
        names = list(dict.fromkeys(self.scope_labels[0] + self.scope_labels[1]))
        for index, name in enumerate(names):
            current = self.maps[name]
            previous = self.maps[names[index - 1]] if index else 0
            following = self.maps[names[index + 1]] if index + 1 < len(names) else 0
            self.words(current + 0xC, following, previous)
            self.words(current + 0x248, index + 1, 0)
        global_state = LD + self.loader.defined()["_rtld_global"]["value"]
        self.words(global_state, self.maps[names[0]], len(names))
        self.page_size()

    def dependencies(self, req_map: int) -> list[int]:
        deps = self.read_word(req_map + 0x1F4)
        if deps == 0:
            return []
        count = self.read_word(deps)
        stock.require(count <= 4, "Unexpected recorded late dependency count")
        return [self.read_word(deps + 4 + 4 * index) for index in range(count)]

    def replay_late_slot(self, slot: int, row: dict) -> dict:
        req_map = self.maps["libmpr.so"]
        previous = self.dependencies(req_map)
        offset, index, kind = self.lib.rel_plt[slot]
        stock.require(index == row["dynsym"] and kind == plt.R_ARM_JUMP_SLOT,
                      f"Unexpected late relocation at slot {slot}")
        initial = self.read_word(LIB + offset)
        stock.require(initial == LIB + scope.word(self.lib, offset), "Late slot does not start lazy")
        version = self.requests.get(self.lib.versym[index] & 0x7FFF)
        provider, definition = self.resolve(row["sym"], version)
        stock.require(provider == row["prov"] and definition is not None, "Unexpected late provider")
        map_ptr = self.maps[provider]
        expected = self.bases[provider] + definition["value"]
        sym_ptr = self.bases[provider] + self.elfs[provider].tags["DT_SYMTAB"] + 16 * definition["index"]
        saved = [0x51000000 + 4 * index for index in range(len(self.callee_saved))]
        for reg, value in zip(self.callee_saved, saved):
            self.engine.reg_write(reg, value)
        error = self.call(LD + plt.LD_FIXUP, (req_map, slot * 8), 50000)
        pc = self.reg(self.a.UC_ARM_REG_PC)
        current = self.dependencies(req_map)
        desired = previous if map_ptr in previous else [*previous, map_ptr]
        stock.require(not error and pc == plt.RT and current == desired
                      and self.actual_interrupt is None and not self.stderr
                      and self.actual_lookup == row["sym"] and self.lookup_request_map == req_map
                      and self.mrc_count == 1
                      and self.actual_version == (version["name"] if version else None)
                      and self.lookup_return == (map_ptr, sym_ptr)
                      and self.got_writes == [(LD + stock.GOT_STORE, LIB + offset, 4, expected)]
                      and self.reg(self.a.UC_ARM_REG_R0) == self.read_word(LIB + offset) == expected
                      and self.reg(self.a.UC_ARM_REG_SP) == plt.STACK - 0x100
                      and [self.reg(reg) for reg in self.callee_saved] == saved
                      and set(self.kuser_calls) <= {0xFFFF0FA0, 0xFFFF0FC0},
                      f"Late slot {slot} failed at {pc:#x}")
        return {"record": "lazy-dependency", "slot": slot, "dynsym": index, "provider": provider,
                "provider_dynsym": definition["index"], "offset": offset, "before": initial,
                "result": expected, "dependency_counts": [len(previous), len(current)],
                "instructions": self.instructions, "kuser_calls": self.kuser_calls}


def build(tree: Path, reverse: bool = False) -> list[dict]:
    _, *rows = lazy.pinned_rows(scope.LEDGER, lazy.SCOPE_LEDGER_SHA256)
    source = {row["dynsym"]: row for row in rows}
    data = RelocationProbe(tree)
    totals, data_rows = data.replay_rel(source)
    late = RelocationProbe(tree)
    late.stage_namespace()
    slots = LATE_SLOTS[::-1] if reverse else LATE_SLOTS
    records = []
    for slot in slots:
        late.restore_slot_state()
        records.append(late.replay_late_slot(slot, source[late.lib.rel_plt[slot][1]]))
    # Separate warm control. Three symbols share libmprctrl.so and add one dependency.
    late.restore_slot_state()
    warm = [late.replay_late_slot(slot, source[late.lib.rel_plt[slot][1]]) for slot in LATE_SLOTS]
    stock.require([record["dependency_counts"] for record in warm] == [[0, 1], [1, 1], [1, 1], [1, 2]],
                  "Unexpected warm late dependency growth")
    header = {"record": "header", "schema": "libmpr-dynamic-relocation-v1", "evidence": EVIDENCE,
              "e2752_sha256": lazy.SCOPE_LEDGER_SHA256, "e9803_sha256": lazy.LEDGER_SHA256,
              "scope_manifest_sha256": stock.MANIFEST_SHA256, "relative_and_data": totals,
              "warm_late_dependency_counts": [record["dependency_counts"] for record in warm]}
    return [header, *data_rows, *sorted(records, key=lambda row: row["slot"])]


def verify_weak_init(tree: Path) -> None:
    from tools.research import libmpr_abi_replay as abi

    name = "__gmon_start__"
    offset = 0xC09048
    _, *rows = lazy.pinned_rows(scope.LEDGER, lazy.SCOPE_LEDGER_SHA256)
    source = {row["dynsym"]: row for row in rows}
    request, = (row for row in rows if row["sym"] == name)
    stock.require(request["bind"] == "WEAK" and request["prov"] is None,
                  "Expected an unresolved weak hook in the original scope")
    probe = RelocationProbe(tree)
    _, data = probe.replay_rel(source)
    result, = (row for row in data if row["dynsym"] == request["dynsym"])
    stock.require((result["offset"], result["type"], result["result"]) == (offset, 21, 0)
                  and probe.read_word(LIB + offset) == 0,
                  "The original loader did not clear the weak hook slot")

    image = abi.load_lib(probe.lib.path)
    veneer = 0x1920F4
    calls = abi.import_call_sites(image, name)
    refs = abi.import_reference_audit(image, name)
    stock.require(calls == [{"site": 0x19356A, "target": veneer, "kind": "b.w", "import": name}]
                  and refs == {"other_branch_encodings": [], "non_jump_slot_relocations": [hex(offset)],
                               "words_equal_to_plt": []},
                  "Weak hook reference coverage differs from the original audit")

    addresses = []

    def observe(_cpu, pc, _width, _data):
        addresses.append(pc - LIB)

    probe.engine.hook_add(probe.u.UC_HOOK_CODE, observe, begin=LIB, end=LIB + 0x200000)
    entry = probe.lib.tags["DT_INIT"]
    stock.require(entry == 0x1919B9, "Unexpected original DT_INIT")
    shared = [0x1919B8, 0x1919BA, 0x193560, 0x193562, 0x193564, 0x193566, 0x193568]
    original_return = shared + [0x19356E, 0x1919BE, 0x1919C0]
    error = probe.call(LIB + (entry & ~1), (), 200)
    stock.require(not error and probe.reg(probe.a.UC_ARM_REG_PC) == plt.RT and addresses == original_return,
                  "Unresolved weak hook did not follow the original return path")

    # Explicit counterfactual input. Stop before entry to the hook veneer.
    probe.words(LIB + offset, 0x51000000)
    addresses.clear()
    error = probe.call(LIB + (entry & ~1), (), 200, end=LIB + veneer)
    stock.require(not error and probe.reg(probe.a.UC_ARM_REG_PC) == LIB + veneer
                  and addresses == shared + [0x19356A],
                  "Nonzero control did not reach the original Thumb veneer")
    probe.words(LIB + offset, result["result"])
    addresses.clear()
    error = probe.call(LIB + (entry & ~1), (), 200)
    stock.require(not error and probe.reg(probe.a.UC_ARM_REG_PC) == plt.RT and addresses == original_return,
                  "Restored weak hook state did not reproduce the original return")


def promotion_symbols(path: Path) -> set[str]:
    header, *rows = lazy.pinned_rows(path, LEDGER_SHA256)
    if header["evidence"] != EVIDENCE or header["schema"] != "libmpr-dynamic-relocation-v1":
        raise SystemExit("Incorrect E9806 dynamic relocation confirmation")
    _, *source = lazy.pinned_rows(scope.LEDGER, lazy.SCOPE_LEDGER_SHA256)
    _, *old_slots = lazy.pinned_rows(lazy.LEDGER, lazy.LEDGER_SHA256)
    lazy_complete = {row["dynsym"] for row in old_slots}
    data = {row["dynsym"] for row in rows if row["record"] == "data"}
    late = {row["dynsym"] for row in rows if row["record"] == "lazy-dependency"}
    admitted = {row["sym"] for row in source if row["dynsym"] in late or (
        row["dynsym"] in data and (row["slot"] is None or row["dynsym"] in lazy_complete))}
    if len(admitted) != 22 or len(data) != 19 or len(late) != 4:
        raise SystemExit("Unexpected E9806 import cohort")
    return admitted


def apply(path: Path = LEDGER, shard_dir: Path = scope.SHARDS) -> int:
    outstanding = promotion_symbols(path)
    updates = {}
    promoted = 0
    for shard_path in sorted(shard_dir.glob("M*.json")):
        shard = json.loads(shard_path.read_bytes())
        changed = False
        for item in shard["imports"]:
            if item["symbol"] not in outstanding:
                continue
            outstanding.remove(item["symbol"])
            if item["state"] == "SPEC_READY" and EVIDENCE in item["evidence"]:
                continue
            if item["state"] not in ("LOCATED", "DECOMPILED") or not item["evidence"]:
                raise SystemExit(f"Unexpected prior grade for {item['symbol']}")
            item["state"] = "SPEC_READY"
            item["evidence"].append(EVIDENCE)
            promoted += 1
            changed = True
        if changed:
            updates[shard_path] = json.dumps(shard, indent=2) + "\n"
    if outstanding:
        raise SystemExit(f"Original relocation receipts missing from shards: {sorted(outstanding)}")
    for shard_path, output in updates.items():
        atomic_write(shard_path, output)
    return promoted


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "verify-weak-init", "apply"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--out", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true", help="reverse the independently reset late-binding cases")
    args = parser.parse_args(argv)
    if args.command == "apply":
        print(f"Dynamic relocation grades promoted: {apply(args.out)}")
        return 0
    if args.command == "verify-weak-init":
        verify_weak_init(args.tree)
        print("Verified original DT_INIT with the unresolved weak hook and a nonzero control")
        return 0
    result = build(args.tree, reverse=args.reverse)
    output = lazy.ledger_text(result)
    if args.command == "build":
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(output)
    elif output != args.out.read_text(encoding="utf-8"):
        raise SystemExit("Dynamic relocation receipts differ from the ledger")
    print(f"Verified {len(result) - 5} external data relocations and four late bindings")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
