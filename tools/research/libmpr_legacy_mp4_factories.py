"""Verify original legacy MP4 sequence factories with stock loader and Backup replay."""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from struct import pack, pack_into

from src.a6400.execution.guest_kuser import extract_kuser_template
from tools.research import cpmap_shards
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_avc_entry_producer as allocator
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_m9r_alternate_flow as alt
from tools.research import libmpr_object_replay as history
from tools.research import libmpr_original_backup as backup
from tools.research import libmpr_original_loader_tls as loader
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_original_logger_kernel as stock
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9864"
SCHEMA = "libmpr-legacy-mp4-factories-v1"
LEDGER = scope.MAP / "legacy-mp4-factory-contracts.jsonl"
LEDGER_SHA256 = "3798bca752b756ef76f9f8d30557dd1cd2b7ba01a640f0513c73835de16ed128"
DATABASE = scope.ROOT / "artifacts/analysis/libmpr-map/libmpr_map.sqlite"
HEAP, HEAP_SIZE = 0x55000000, 0x80000
TLS = 0x55100000
CONSOLE_CONTEXTS = (0xCED78C, 0xCEDAB4)
OUT = orig.USER_DATA + 0x600
CANARY = 0xBD791C75
BACKUP_KEYS = (0x003C038C, 0x003C03E1, 0x003C036F, 0x003C0370, 0x003C0371, 0x003C0389, 0x003C03E1, 0x003C04CA, 0x003C04C9)


@dataclass(frozen=True)
class SequenceFactory:
    name: str
    entry: int
    size: int
    constructor: int
    constructor_size: int
    base_return: int
    constructor_return: int
    rejection_literal: int
    object_size: int
    primary: int
    secondary: int
    gps: int


FALLBACK = SequenceFactory("fallback", 0x84D024, 0x4C, 0x850598, 0x20, 0x8505A2, 0x84D04A, 0x84D06C,
                           0x248, 0xB256D8, 0xB2593C, 0x84FA01)
AVI = SequenceFactory("avi", 0x84CFD0, 0x54, 0x83F540, 0x58, 0x83F554, 0x84CFFE, 0x84D020,
                      0x270, 0xB21B30, 0xB21D94, 0x83D6BD)
FACTORIES = (FALLBACK, AVI)


def require(value: object, message: str) -> None:
    if not value:
        raise ValueError(message)


class FactoryBridge(backup.BackupBridge):
    """Use the original Backup queue with the exact legacy factory read sequence."""

    def __init__(self, tree: Path, preset: Path, provider_base: int, tls: dict, factory: SequenceFactory) -> None:
        super().__init__(tree, preset, provider_base=provider_base)
        self.factory = factory
        self.tls_places: dict[int, int] = {}
        self.allocations: list[int] = []
        self.backup_calls: list[tuple[int, int]] = []
        self.backup_reads: list[dict] = []
        self.events: list[dict] = []
        self.before_constructor = None
        self.after_constructor = None
        self.constructor_result = None
        self.initialize_allocator(tree, tls)
        self.initialize_console()

    def initialize_allocator(self, tree: Path, result: dict) -> None:
        user = self.user
        user.mem_map(HEAP, HEAP_SIZE, stock.RW)
        user.mem_map(TLS, 0x1000, stock.RW)
        user.reg_write(orig.arm.UC_ARM_REG_C13_C0_3, TLS)
        static = result["tls_initialization"]["modules"]
        words = result["relocations"]["after"]
        for va in loader.TLS_SLOTS:
            record = self.image.places[self.libc + va]
            require(record["type"] == 19 and record["symbol"] is None, "The original libc local TLS symbol differs")
            value = words[va]
            self.tls_places[self.libc + va] = value
            self.put(self.libc + va, value)
        libc, cxx = static["libc.so.6"], static["libstdc++.so.6"]
        first, second = words[0xF46D4], words[0xF46D8]
        require(receipts.digest(pack("<II", first, second) + bytes(libc["size"] - 8)) == libc["sha256"]
                and receipts.digest(bytes(cxx["size"])) == cxx["sha256"], "The original loader TLS image differs")
        self.put(TLS + libc["offset"], self.libc + first, self.libc + second)
        dtv = TLS + 0x200
        self.put(TLS, dtv, 0)
        self.put(dtv - 8, 3, 0, 0, 0, TLS + cxx["offset"], 1, TLS + libc["offset"], 1)

        template = extract_kuser_template(tree / "nflasha3_unpacked/vmlinux.bin", allocator.KERNEL)
        require(receipts.digest(template) == allocator.TEMPLATE_SHA256, "The exact original kuser template differs")
        user.mem_map(0xFFFF0000, 0x10000, stock.RX)
        user.mem_write(allocator.KUSER, template)
        self.put(0xFFFF0FF0, TLS)
        arena = self.libc + 0xF7230
        self.call(self.libc + 0x57B59, arena, svc_limit=0)
        require(self.words(arena + 0x30, 3)[::2] == [arena + 0x30] * 2, "The original malloc arena initializer differs")
        self.put(self.libc + 0xF646C, 0)
        self.put(TLS + words[0xF6034], arena)
        self.put(arena + 0x30, HEAP)
        self.put(arena + 0x444, HEAP_SIZE, HEAP_SIZE)
        self.put(HEAP, 0, HEAP_SIZE | 1)

    def initialize_console(self) -> None:
        prefix = orig.USER_DATA + 0x80
        self.user.mem_write(prefix, b"E9864\0")
        for index, slot in enumerate(CONSOLE_CONTEXTS):
            context = orig.USER_DATA + 0x100 + 0x20 * index
            self.call(self.mpr + 0x7CB0A5, context, prefix, 0, svc_limit=0)
            require(self.words(context + 4, 2) == [prefix, 0], "The original disabled text console constructor differs")
            self.put(self.mpr + slot, context)

    def _on_unapplied(self, cpu, access, address, size, value, user) -> None:
        if size == 4 and address in self.tls_places:
            require(self.words(address, 1) == [self.tls_places[address]], "An original loader-installed TLS slot changed")
            return
        return super()._on_unapplied(cpu, access, address, size, value, user)

    def _on_code(self, cpu, address, width, user) -> None:
        if 0xFFFF0FA0 <= address < 0xFFFF0FE0:
            self.trace[address] += 1
            return
        if address == self.libc + 0x5B3C8:
            self.allocations.append(self._registers()[0])
        if address == self.backup + backup.BACKUP_READ:
            self.backup_calls.append(tuple(self._registers()[:2]))
        if address == self.mpr + self.factory.base_return:
            receiver = cpu.reg_read(orig.arm.UC_ARM_REG_R4)
            require(orig.in_range(receiver, self.factory.object_size, HEAP, HEAP_SIZE), "The constructor receiver escaped the backed arena")
            self.before_constructor = bytes(cpu.mem_read(receiver, self.factory.object_size))
        if address == self.mpr + self.factory.constructor_return:
            receiver = cpu.reg_read(orig.arm.UC_ARM_REG_R0)
            require(orig.in_range(receiver, self.factory.object_size, HEAP, HEAP_SIZE), "The original constructor returned a foreign object")
            self.constructor_result = receiver
            self.after_constructor = bytes(cpu.mem_read(receiver, self.factory.object_size))
        return super()._on_code(cpu, address, width, user)

    def _service_ioctl(self, event: dict) -> int:
        if event["syscall"] != orig.IOCTL_SYSCALL:
            raise stock.ReplayBoundary(event | {"reason": "undeclared original legacy MP4 syscall"})
        _, command, _, _ = event["r0_r3"]
        if command == stock.ALLOC:
            if self.syscalls:
                require(len(self.syscalls) == 3 and self.message is None, "A previous original Backup message remains owned")
                self.syscalls.clear()
            index = len(self.backup_reads)
            require(index < len(BACKUP_KEYS) and len(self.backup_calls) == index + 1, "An additional original Backup read was attempted")
            key, destination = self.backup_calls[-1]
            expected = self.preset.read_unit(key) if key == BACKUP_KEYS[index] else b""
            if not (0 < len(expected) <= 4 and orig.in_range(destination - 8, 16 + len(expected), orig.USER_STACK, orig.USER_STACK_SIZE)):
                raise stock.ReplayBoundary(event | {"reason": "undeclared original factory Backup key or extent", "key": key, "output": destination})
            self.key, self.output = key, destination
        if command == backup.SYNC_MSG and self.output is not None:
            expected = self.preset.read_unit(self.key)
            before = bytes(self.user.mem_read(self.output - 8, 16 + len(expected)))
            result = super()._service_ioctl(event)
            observed = bytes(self.user.mem_read(self.output - 8, len(before)))
            require(observed == before[:8] + expected + before[8 + len(expected):]
                    and self.words(self.message + 4, 1) == [len(expected)], "The original factory Backup output or caller frame differs")
            self.backup_reads.append({"key": self.key, "bytes": len(expected), "sha256": receipts.digest(expected)})
        else:
            result = super()._service_ioctl(event)
        self.events.append(self.syscalls[-1])
        return result

    def args(self) -> tuple[int, ...]:
        provider, config, context, secondary = (orig.USER_DATA + offset for offset in (0x300, 0x200, 0x400, 0x500))
        if self.factory == AVI:
            self.put(self.stack_top, OUT)
            return provider, context, config, secondary
        return context, config, secondary, OUT

    def construct(self) -> tuple[int, dict]:
        """Return the live original receiver and its independently verified result."""
        self.put(orig.USER_DATA + 0x200, 0x100, 0)
        self.put(OUT - 4, CANARY, 0, CANARY)
        args = self.args()
        result = self.call(self.mpr + self.factory.entry + 1, *args, svc_limit=27, instruction_limit=90_000)
        sequence, = self.words(OUT, 1)
        require(result["r0"] == 0 and self.message is None and len(self.events) == 27 and sequence == self.constructor_result
                and self.words(OUT - 4, 3) == [CANARY, sequence, CANARY], "The original factory return, pool lifetime or guarded output differs")
        require([row["key"] for row in self.backup_reads] == list(BACKUP_KEYS), "The original factory Backup order differs")
        require(self.before_constructor is not None and self.after_constructor is not None, "The original constructor handoff was not observed")
        expected = bytearray(self.before_constructor)
        pack_into("<II", expected, 0, self.mpr + self.factory.primary, self.mpr + self.factory.secondary)
        fields = {0: self.factory.primary, 4: self.factory.secondary}
        if self.factory == AVI:
            pack_into("<I", expected, 0x244, args[0])
            expected[0x252:0x255] = bytes(3)
            expected[0x258:0x26C] = bytes(0x14)
            config = self.words(args[2], 1)[0]
            pack_into("<I", expected, 0x26C, config)
            fields.update({0x244: args[0], 0x252: 0, 0x253: 0, 0x254: 0, **dict.fromkeys(range(0x258, 0x26C, 4), 0), 0x26C: config})
        require(self.after_constructor == expected and bytes(self.user.mem_read(sequence, self.factory.object_size)) == expected,
                "The original derived constructor emitted different fields or changed unlisted bytes")
        bundle = self.words(sequence + 8, 1)[0]
        require(orig.in_range(bundle, 20, HEAP, HEAP_SIZE), "The original child bundle is outside the backed arena")
        children = self.words(bundle, 5)
        require(len(set(children)) == 5 and all(orig.in_range(child, 4, HEAP, HEAP_SIZE) for child in children),
                "The original five child records differ")
        require(self.words(self.mpr + self.factory.primary + 0x64, 1) == [self.mpr + self.factory.gps],
                "The original typed sequence GPS method differs")
        return sequence, {
            "result": result["r0"], "instructions": result["instructions"], "object_size": self.factory.object_size,
            "object_offset": sequence - HEAP, "vtable": self.factory.primary,
            "secondary_vtable": self.factory.secondary, "gps_slot": self.factory.gps,
            "backup_reads": list(self.backup_reads), "allocation_requests": list(self.allocations),
            "children": [child - HEAP for child in children],
            "factory_pcs": self.owned(self.factory.entry, self.factory.size),
            "constructor_pcs": self.owned(self.factory.constructor, self.factory.constructor_size),
            "derived_fields": sorted(fields.items()),
        }

    def owned(self, entry: int, size: int) -> list[int]:
        return [pc - self.mpr for pc in sorted(self.trace) if self.mpr + entry <= pc < self.mpr + entry + size]

    def occupied_rejection(self, sequence: int) -> dict:
        backup_before = len(self.backup_calls)
        allocations_before = len(self.allocations)
        status = self.words(self.mpr + self.factory.rejection_literal, 1)[0]
        run = self.call(self.mpr + self.factory.entry + 1, *self.args(), svc_limit=0)
        require(run["r0"] == status == 0xB0100004 and self.words(OUT - 4, 3) == [CANARY, sequence, CANARY]
                and len(self.backup_calls) == backup_before and len(self.allocations) == allocations_before,
                "The original occupied factory destination guard differs")
        return {"result": status, "instructions": run["instructions"], "factory_pcs": self.owned(self.factory.entry, self.factory.size)}


def scoped_function(code: xref.Image, entry: int, size: int, observed: list[int]) -> dict:
    decoded = xref.FlowDecoder(code).decode(entry, entry + size, True)
    require(not decoded.unresolved_tables and decoded.insns and set(observed) <= set(decoded.insns),
            f"Original {entry:#x} returning CFG does not contain its observed instruction sites")
    require(set(observed) == set(decoded.insns), f"Original {entry:#x} returning CFG has unobserved sites")
    return {"entry": entry, "size": size, "body_sha256": receipts.digest(code.read(entry, size)), "observed": sorted(observed)}


def build(tree: Path, preset: Path, reverse: bool) -> dict:
    tls = loader.replay_layout(tree, reverse)
    results = []
    functions = {}
    for base in sorted(orig.LINKED_SETS_BY_PROVIDER_BASE, reverse=reverse):
        rows = []
        for factory in reversed(FACTORIES) if reverse else FACTORIES:
            machine = FactoryBridge(tree, preset, base, tls, factory)
            raw = machine.image.by_name["libmpr.so"].data
            image = xref.Image(raw)
            sequence, ready = machine.construct()
            refused = machine.occupied_rejection(sequence)
            sites = sorted(set(ready["factory_pcs"]) | set(refused["factory_pcs"]))
            ledger_rows = (scoped_function(image, factory.entry, factory.size, sites),
                           scoped_function(image, factory.constructor, factory.constructor_size, ready["constructor_pcs"]))
            for row in ledger_rows:
                if row["entry"] in functions:
                    require(functions[row["entry"]] == row, "Original factory function coverage differs by layout")
                functions[row["entry"]] = row
            rows.append({"entry": factory.entry, "mode": factory.name, "success": ready, "occupied": refused})
        results.append(sorted(rows, key=lambda row: row["entry"]))
    require(results[0] == results[1], "Original legacy MP4 factory outcomes differ by linked layout")
    return {"schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": receipts.digest(raw), "tls": tls,
            "provider_bases": sorted(orig.LINKED_SETS_BY_PROVIDER_BASE), "rows": results[0],
            "function_candidates": [functions[va] for va in sorted(functions)]}


def plan(data: dict, map_dir: Path, database: Path) -> dict:
    _, historical = history.read_ledger(map_dir)
    by_va = {int(row[0], 16): row for row in historical}
    overlay = history.earlier_decompiled_overlays(map_dir, historical)
    amendments = alt.read_update(map_dir, historical, overlay, alt.pre_promotion_population(map_dir, historical, overlay))
    candidates = []
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        require(dict(db.execute("SELECT key,value FROM meta"))["image_sha256"] == data["image_sha256"], "The exact map database image differs")
        for item in data["function_candidates"]:
            va = item["entry"]
            source = by_va[va]
            slot = f"{va:#010x}"
            require(db.execute("SELECT name,domain FROM functions WHERE vaddr=?", (va,)).fetchone() == (None, "M9R")
                    and source[1] == "L" and source[2] == item["size"] and item["body_sha256"].startswith(source[7])
                    and [evidence for evidence, members in overlay.items() if slot in members] == ["E9651"]
                    and slot not in (amendments.promoted | amendments.withdrawn | amendments.owners),
                    "The exact original factory function ownership differs")
            candidates.append(slot)
    return {"evidence": EVIDENCE, "domain": "M9R", "prior": "DECOMPILED", "prior_evidence": "E9651",
            "proposed": "SPEC_READY", "functions": candidates}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify", "plan"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--preset", type=Path)
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--map-dir", type=Path, default=scope.MAP)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "record":
        require(not args.ledger.exists(), f"Refusing to overwrite {args.ledger}")
    else:
        pinned = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        require(receipts.digest(pinned) == LEDGER_SHA256, "The pinned E9864 ledger differs")
        if args.command == "plan":
            print(json.dumps(plan(json.loads(pinned), args.map_dir, args.db), indent=2))
            return 0
    preset = args.preset or args.tree.parents[1] / backup.PRESET_REL
    result = receipts.encode(build(args.tree, preset, args.reverse)) + b"\n"
    if args.command == "record":
        cpmap_shards.atomic_write(args.ledger, result.decode("ascii"))
    else:
        require(result == pinned, "The original legacy factory replay differs from the ledger")
    print(f"{EVIDENCE}: exact TLS initialization and two original factory returns and controls, SHA-256 {sha256(result).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
