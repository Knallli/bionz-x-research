"""Replay original libmpr media-parameter contracts with guarded typed inputs."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from struct import pack, pack_into, unpack_from

from tools.research import libmpr_diagnostic_contracts as diag
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_ifo_accessor_contracts as ifo
from tools.research import libmpr_mp4_writers as writers
from tools.research import libmpr_object_family_contracts as mxf
from tools.research import libmpr_object_replay as runner
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9870"
SCHEMA = "libmpr-media-parameter-contracts-v1"
LEDGER = scope.MAP / "media-parameter-contracts.jsonl"
LEDGER_SHA256 = "9f4ef1799f7bd3d5e9dd1d2eca56a2529a353fb5b800a346492c7e9c851c9c1c"
ARENA = diag.SOURCE_ARENA
SOURCE, OUT, AUX = (ARENA + offset for offset in (0x100, 0x600, 0x900))
IFO_UPDATES = (0x7AF810, 0x7B9CA4, 0x7B6D3A, 0x7BD9D4)
GPS_FORWARD, GPS_REVERSE = 0x722820, 0x7229A0
CODEC, SCAN, DIMENSIONS = 0x87F474, 0x87F5F4, 0x87F6AC
DEVICE, MARK, NAME = 0x8B7C40, 0x8B7F0C, 0x8B7FBC
QUALITY_CODE, QUALITY_DOWN, PLAY_OUTPUT = 0x4CD29C, 0x4CD2D4, 0x3C645C
SHOW_OPEN, SHOW_START = 0x87F8B8, 0x87FBD0
GPS_BYTES = 0xA0
GPS_FIXED = (
    (0, 0, 1), (0xD, 1, 4), (1, 5, 1), (0x18, 0xC, 12),
    (2, 0x18, 1), (0x28, 0x20, 12), (3, 0x2C, 1), (0x38, 0x34, 4),
    (4, 0x38, 1), (0x3C, 0x3A, 4), (5, 0x3E, 1), (0x40, 0x40, 12),
    (6, 0x4C, 1), (7, 0x54, 1), (8, 0x5C, 1), (0x54, 0x5E, 4),
    (9, 0x62, 1), (0x5C, 0x68, 4), (0xA, 0x6C, 1), (0x64, 0x74, 4),
    (0xB, 0x78, 1), (0x6C, 0x80, 4), (0xC, 0x84, 1), (0x70, 0x85, 9),
)
GPS_ENUMS = (
    (0x14, 8, 1), (0x24, 0x1C, 1), (0x34, 0x30, 1),
    (0x4C, 0x50, 1), (0x50, 0x58, 1), (0x58, 0x64, 2),
    (0x60, 0x70, 1), (0x68, 0x7C, 1),
)
CODEC_VALUES = {
    6: (0x20, 2), 8: (0x20, 1), 0x10: (0x10, 3), 0x20: (0x10, 3),
    0x40: (0x30, 0x44), 0x80: (0x40, 4), 0x100: (0x20, 5), 0x200: (0x20, 0x44),
    0x400: (0x20, 9), 0x800: (0x20, 6), 0x1000: (0x20, 12), 0x2000: (0x20, 7),
    0x4000: (0x20, 8), 0x8000: (0x40, 11), 0x10000: (0x20, 13), 0x20000: (0x20, 14),
    0x40000: (0x20, 10), 0x80000: (0x40, 4), 0x100000: (0x20, 0x30),
    0x200000: (0x20, 5), 0x400000: (0x20, 16),
}
DIMENSION_VALUES = {
    0: (1280, 720), 1: (1440, 1080), 2: (1920, 1080), 3: (3840, 2160),
    5: (720, 480), 6: (720, 576), 7: (640, 480), 8: (800, 480),
    9: (640, 360), 12: (480, 270),
}
OPEN_FORMAT = (
    0x87FA68, 0x87FA6C, 0x87FA70, 0x87FA6C, 0x87FA68, 0x87FA6C,
    0x87FA74, (0, "I", "d"), 0x87FA78, (4, "I", "d"),
    0x87FA7C, (8, "I", "d"), 0x87FA80, (0xC, "I", "d"),
    0x87FA6C, 0x87FA84, 0x87FA6C, 0x87FA88,
    0x87FA8C, (0x28, "I", "08X"), 0x87FA90, (0x2C, "I", "08X"),
    0x87FA94, (0x20, "I", "08X"), 0x87FA98, (0x24, "H", "d"),
    0x87FA6C, 0x87FA84, 0x87FA6C, 0x87FA9C,
    0x87FAA0, (0x38, "I", "08X"), 0x87FA90, (0x3C, "I", "08X"),
    0x87FAA4, (0x30, "I", "08X"), 0x87FA98, (0x34, "H", "d"),
    0x87FA6C, 0x87FA84, 0x87FA6C,
    0x87FAA8, (0x48, "I", "08X"), 0x87FAAC, (0x40, "I", "08X"),
    0x87FA6C, 0x87FA68, 0x87FA6C, 0x87FA68, 0x87FA6C,
)
START_FORMAT = (
    0x87FCC4, 0x87FCC8, 0x87FCCC, 0x87FCC8, 0x87FCC4, 0x87FCC8,
    0x87FCD0, (0, "I", "d"), 0x87FCD4, (4, "I", "d"),
    0x87FCD8, (8, "I", "08X"), 0x87FCDC, (0xC, "I", "08X"),
    0x87FCE0, (0x10, "I", "08X"), 0x87FCE4, (0x14, "I", "08X"),
    0x87FCE8, (0x18, "I", "08X"), 0x87FCEC, (0x1C, "I", "08X"),
    0x87FCC8, 0x87FCC4, 0x87FCC8, 0x87FCC4, 0x87FCC8,
)
WIDE_KEYS = (0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
CONVERSIONS = {
    CODEC: (CODEC_VALUES, 4, (0, 0), 0x87F5CC),
    SCAN: ({0: (0,), 1: (1,), 2: (3,), 3: (2,)}, 1, (0,), 0x87F640),
    DIMENSIONS: (DIMENSION_VALUES, 2, (None, None), 0x87F754),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("ascii")


def digest(value):
    return sha256(value).hexdigest()


def patterned(length, seed):
    return bytes((seed + 37 * index) % 256 for index in range(length))


def sorted_cases(values, reverse):
    return reversed(values) if reverse else values


class Replay(mxf.Machine):
    """Use stock logging providers and refuse any kernel helper entry."""

    def stop_at_helper(self, cpu, pc, width, data):
        diag.DiagnosticRing.stop_at_helper(self, cpu, pc, width, data)

    def literal_text(self, va):
        return self.rom_text(self.word(va) - self.base)

    def read(self, address, width):
        return bytes(self.uc.mem_read(address, width))

    def reset_ring(self, cursor):
        self.uc.mem_write(diag.SHARED, diag.packed(0, 0, cursor, cursor))
        self.uc.mem_write(diag.SHARED + 0x10, b"\xA5" * 0x400)
        self.uc.mem_write(diag.BUFFER, b"\xA5" * diag.CAPACITY)

    def verify_ring(self, cursor, text, label):
        want = bytearray(b"\xA5" * diag.CAPACITY)
        for offset, byte in enumerate(text):
            want[(cursor + offset) % diag.CAPACITY] = byte
        head = diag.packed(0, 0, cursor, (cursor + len(text)) % diag.CAPACITY)
        require(self.uc.mem_read(diag.SHARED, 16) == head
                and self.uc.mem_read(diag.SHARED + 0x10, 0x400) == b"\xA5" * 0x400
                and self.uc.mem_read(diag.BUFFER, diag.CAPACITY) == want,
                f"{label}: diagnostic ring or cursor differs: {bytes(self.uc.mem_read(diag.SHARED, 16)).hex()}, {head.hex()}")

    def verify_case(self, va, key, inputs, before, outputs, *, returned=None, text=b"", budget=500_000):
        for address, data in before.items():
            ifo.upload(self, address, data)
        cursor = diag.CAPACITY - 3 if key % 2 else 23
        self.reset_ring(cursor)
        label = f"{va:#x}/{key:#x}"
        old_budget = runner.RUN_BUDGET
        try:
            runner.RUN_BUDGET = budget
            result, _writes = self.invoke(self.base + va, inputs)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from exc
        finally:
            runner.RUN_BUDGET = old_budget
        require(returned is None or returned == result, f"{label}: return {result:#x} != {returned!r}")
        for address, expected in (before | outputs).items():
            require(ifo.guarded(self, address, expected), f"{label}: field or guard differs at {address:#x}")
        self.verify_ring(cursor, text, label)
        return [key, returned, [digest(data) for data in outputs.values()], digest(text)]

    def gps_cases(self, va, reverse):
        forward = va == GPS_FORWARD
        result = []
        values = (0, 1, 2, 3, 0x80000000, 0xFFFFFFFF)
        for i in sorted_cases(tuple(range(12)), reverse):
            source = bytearray(patterned(GPS_BYTES, 0x31 + i))
            initial = patterned(GPS_BYTES, 0xB7 + i)
            expected = bytearray(initial)
            for column, (pub, mpr, largest) in enumerate(GPS_ENUMS):
                src, dst = (pub, mpr) if forward else (mpr, pub)
                value = values[(i + column) % len(values)]
                pack_into("<I", source, src, value)
                if value <= largest:
                    pack_into("<I", expected, dst, value)
            for pub, mpr, width in GPS_FIXED:
                src, dst = (pub, mpr) if forward else (mpr, pub)
                expected[dst:dst + width] = source[src:src + width]
            result.append(self.verify_case(va, i, (SOURCE, OUT), {SOURCE: source, OUT: initial},
                                           {OUT: expected}, returned=0))
        return result

    def encoder_cases(self, va, reverse):
        values, size, fallback, literal = CONVERSIONS[va]
        context = self.word(literal)
        require(context == self.base + 0xCEF000, f"{va:#x}: encoder diagnostic slot differs")
        self.fixture(context, diag.packed(diag.CONTEXT))
        begin, end = (self.rom_text(self.word(literal + offset) - self.base) for offset in (4, 8))
        keys = sorted(set(range(18)) | set(WIDE_KEYS) |
                      {key + delta for key in values for delta in (-1, 0, 1) if key + delta >= 0})
        reports = []
        for enabled, key in sorted_cases(tuple(product((0, 1), keys)), reverse):
            self.uc.mem_write(diag.CONTEXT, self.context[:8] + diag.packed(enabled))
            outputs = values.get(key, fallback)
            layout = (OUT, AUX)[:len(outputs)]
            initial = patterned(8, 0xA7)
            expected = {address: (initial if value is None else value.to_bytes(size, "little") + initial[size:])
                        for address, value in zip(layout, outputs, strict=True)}
            text = begin + f"{key:08X}".encode("ascii") + end if key not in values and enabled else b""
            reports.append(self.verify_case(va, (enabled << 32) | key, (key, *layout),
                                             dict.fromkeys(layout, initial), expected,
                                             returned=int(key in values), text=text))
        return reports

    def mxf_cases(self, va, reverse):
        reports = []
        for enabled in sorted_cases((0, 1), reverse):
            self.gate("mxf", enabled)
            if va == DEVICE:
                reports.extend(self.device_cases(enabled, reverse))
            else:
                reports.extend(self.copy_cases(va, enabled, reverse))
        return reports

    def device_cases(self, enabled, reverse):
        lengths = ((31, 31, 63), (32, 31, 63), (31, 32, 63), (31, 31, 64),
                   (0, 0, 0), (-1, -2, -3), (-0x80000000, 0x7FFFFFFF, 1))
        labels = (0x8B7CD8, 0x8B7CDC, 0x8B7CE0)
        reports = []
        for i, sizes in sorted_cases(tuple(enumerate(lengths)), reverse):
            source = bytearray(patterned(0x340, i))
            for offset, size in zip((0x2A4, 0x2C8, 0x2EC), sizes, strict=True):
                pack_into("<i", source, offset, size)
            ok = all(size <= limit for size, limit in zip(sizes, (31, 31, 63), strict=True))
            expected = (source[0x2A8:0x2C7] + b"\0" + source[0x2CC:0x2EB] + b"\0"
                        + source[0x2F0:0x32F] + b"\0") if ok else bytes(128)
            records = tuple((self.word(literal) - self.base, 0x1CB1 + index, size & 0xFFFFFFFF)
                            for index, (literal, size) in enumerate(zip(labels, sizes, strict=True)))
            records += ((self.word(0x8B7CE4) - self.base, 0x1CB5, int(ok)),)
            text = self.mxf_text(records) if enabled else b""
            reports.append(self.verify_case(DEVICE, enabled * 16 + i, (0, SOURCE, AUX, OUT),
                                             {SOURCE: source, AUX: b"\xAA", OUT: b"\xAB" * 128},
                                             {AUX: bytes((ok,)), OUT: expected}, text=text))
        return reports

    def text_record(self, payload, line):
        return (b"[" + self.rom_text(mxf.MXF_TAG) + b"]"
                + self.literal_text(0x8ADE60) + str(line).encode("ascii")
                + self.literal_text(0x8ADE64) + payload + b"\r\n")

    def copy_cases(self, va, enabled, reverse):
        reports = []
        length = 128 if va == NAME else 66
        for i in sorted_cases((0, 1, 2), reverse):
            payload = patterned(length, i + 1)
            if va == NAME:
                payload = payload[:length - 1] + b"\0"
                c_string = payload.split(b"\0", 1)[0]
                text = (self.text_record(self.literal_text(0x8B7FF0), 0x1D67)
                        + self.text_record(c_string, 0x1D68) + self.text_record(c_string, 0x1D69))
            else:
                values = (int.from_bytes(payload[offset:offset + 2], "little") for offset in range(0, length, 2))
                chunks = b"".join(f"{word:04X}".encode() + self.literal_text(0x8B7F70) for word in values)
                text = (self.text_record(self.literal_text(0x8B7F6C), 0x1D40) + chunks + b"\r\n"
                        + self.text_record(self.literal_text(0x8B7F74), 0x1D47) + chunks + b"\r\n")
            reports.append(self.verify_case(va, enabled * 16 + i, (0, SOURCE, OUT),
                                             {SOURCE: payload, OUT: b"\xAB" * length}, {OUT: payload},
                                             text=text if enabled else b""))
        return reports

    def quality_cases(self, va, reverse):
        code = va == QUALITY_CODE
        slot, line = (0x4CD2C8, 0x236) if code else (0x4CD2FC, 0x248)
        context = self.word(slot)
        reports = []
        for enabled, key in sorted_cases(tuple(product((0, 1), (*range(6), *WIDE_KEYS))), reverse):
            self.fixture(context, self.context[:8] + diag.packed(enabled))
            log = key not in ({0, 1, 2} if code else {1, 2})
            expected = 0x12 - key if code and key <= 2 else 0x12 if code else int(key == 2)
            text = (b"[P] " + self.literal_text(slot + 4) + b" "
                    + self.literal_text(0x4CECB4) + self.literal_text(slot + 8)
                    + self.literal_text(0x4CECB8) + str(line).encode("ascii") + b"\r\n")
            reports.append(self.verify_case(va, (enabled << 32) | key, (0, key), {}, {},
                                             returned=expected, text=text if enabled and log else b""))
        return reports

    def encoder_display_cases(self, va, reverse):
        layout, literal = (OPEN_FORMAT, 0x87FA64) if va == SHOW_OPEN else (START_FORMAT, 0x87FCC0)
        context = self.word(literal)
        require(context == self.base + 0xCEF000, f"{va:#x}: encoder diagnostic slot differs")
        self.fixture(context, diag.packed(diag.CONTEXT))
        reports = []
        for enabled, index in sorted_cases(tuple(product((0, 1), range(6))), reverse):
            self.uc.mem_write(diag.CONTEXT, self.context[:8] + diag.packed(enabled))
            image = patterned(0x50, index * 39)
            parts = []
            for view in layout:
                if isinstance(view, int):
                    parts.append(self.literal_text(view))
                else:
                    offset, width, formatter = view
                    word, = unpack_from("<" + width, image, offset)
                    parts.append(format(word, formatter).encode("ascii"))
            reports.append(self.verify_case(va, enabled * 16 + index, (SOURCE,), {SOURCE: image}, {},
                                             text=b"".join(parts) if enabled else b""))
        return reports

    def playback_cases(self, va, reverse):
        gate = self.word(0x39B424)
        require(gate == self.word(0x39B4B0), "Playback output projection gates differ")
        reports = []
        for enabled, key in sorted_cases(tuple(product((0, 1), (*range(6), *WIDE_KEYS))), reverse):
            self.fixture(gate, bytes((enabled,)))
            text = (self.literal_text(0x3C56E0) + self.literal_text(0x3C6484)
                    + str(key).encode("ascii") + self.literal_text(0x3C6488))
            reports.append(self.verify_case(va, (enabled << 32) | key, (0, key), {}, {},
                                             returned=int(key == 1), text=text if enabled else b""))
        return reports


def ifo_cases(machine, va, reverse):
    resolve = machine.image.places[machine.base + ifo.STRNCAT_GOT]
    require(resolve.get("symbol") == "strncat" and resolve.get("provider") == "libc.so.6",
            "Original IFO text provider differs")
    provider = (resolve["value"] & ~1) - machine.libc.base
    require(provider == 0x5E380, "Original strncat entry differs")
    owner, source = machine.reserve(0xC0) + 8, machine.reserve(0xC0) + 8
    reports = []
    own = set()
    for system, index in sorted_cases(tuple(product(ifo.SYSTEMS, range(len(ifo.INPUTS)))), reverse):
        ifo.upload(machine, owner, ifo.FILL)
        _expected, report = ifo.run_update(machine, va, owner, source, ifo.FILL, system, index, provider)
        own.update(pc for pc in machine.trace if va <= pc < va + ifo.UPDATE_SIZE)
        reports.append([system, index, report["owner_bytes_sha256"], report["instruction_count"]])
    for system_and_text in ifo.LIFECYCLES:
        previous = ifo.FILL
        ifo.upload(machine, owner, previous)
        for system, index in system_and_text:
            previous, report = ifo.run_update(machine, va, owner, source, previous, system, index, provider)
            reports.append([system, index, report["owner_bytes_sha256"], report["instruction_count"]])
    return own, reports


def build(tree: Path, database: Path, reverse: bool = False) -> dict:
    families = {**dict.fromkeys(IFO_UPDATES, "ifo"), GPS_FORWARD: "gps", GPS_REVERSE: "gps",
                **dict.fromkeys(CONVERSIONS, "encoder"),
                **dict.fromkeys((DEVICE, MARK, NAME), "mxf"),
                QUALITY_CODE: "quality", QUALITY_DOWN: "quality", PLAY_OUTPUT: "playback",
                SHOW_OPEN: "encoder_display", SHOW_START: "encoder_display"}
    layouts = []
    for base in sorted_cases(writers.BASES, reverse):
        replay = Replay(tree, base)
        ifo_machine = writers.Machine(tree, base)
        index = receipts.index_rows(replay.raw_elf, database, set(families), symbol_prefix="_Z")
        rows = []
        for va in sorted(families, reverse=reverse):
            size, symbol, domain = index[va]
            family = families[va]
            flow = replay.decoder.decode(va, va + size, True)
            require(not flow.unresolved_tables, f"{va:#x}: unresolved jump table")
            if family == "ifo":
                owned, reports = ifo_cases(ifo_machine, va, reverse)
            else:
                replay.own.clear()
                replay.bounds = base + va, base + va + size
                reports = getattr(replay, family + "_cases")(va, reverse)
                owned = replay.own
            missing = set(flow.insns) - owned
            stray = owned - set(flow.insns)
            require(not (missing or stray),
                    f"{va:#x}: incomplete owned CFG ({list(map(hex, sorted(missing)))} missing, "
                    f"{list(map(hex, sorted(stray)))} stray)")
            body = b"".join(replay.raw_elf.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
            rows.append({"va": va, "size": size, "symbol": symbol, "domain": domain, "family": family,
                         "body_sha256": digest(body), "owned_instructions": len(owned), "cases": len(reports),
                         "results_sha256": digest(encode(sorted(reports)))})
        layouts.append(sorted(rows, key=lambda row: row["va"]))
    require(layouts[0] == layouts[1], "Original typed results differ between ELF layouts")
    return {"schema": SCHEMA, "evidence": EVIDENCE, "image_sha256": ifo.IMAGE,
            "load_bases": writers.BASES, "substituted_calls": 0, "rows": layouts[0]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--database", type=Path, default=receipts.DATABASE)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "build" and args.out is None:
        parser.error("build requires an explicit --out path")
    result = build(args.tree, args.database, args.reverse)
    header = {key: value for key, value in result.items() if key != "rows"}
    raw = b"".join(encode(item) + b"\n" for item in (header, *result["rows"]))
    if args.command == "build":
        args.out.write_bytes(raw)
    else:
        expected = (args.out or LEDGER).read_bytes().replace(b"\r\n", b"\n")
        require(digest(expected) == LEDGER_SHA256 and expected == raw, "Original media contract ledger differs")
    print(f"{EVIDENCE}: {len(result['rows'])} exact media export/function pairs, {digest(raw)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
