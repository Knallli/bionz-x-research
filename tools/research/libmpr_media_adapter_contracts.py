"""Verify returning stock metadata and media configuration contracts."""
from __future__ import annotations

import argparse
from hashlib import sha256
from itertools import product
from pathlib import Path
from struct import pack_into, unpack

from tools.research import libmpr_diagnostic_contracts as diag
from tools.research import libmpr_dubbing_filter_config as config
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_ifo_accessor_contracts as ifo
from tools.research import libmpr_media_parameter_contracts as prior
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9876"
LEDGER = scope.MAP / "media-adapter-contracts.jsonl"
LEDGER_SHA256 = "2078e1c40d9a1eaa1c5b03cc2eafdd20ca49ed61e503ec789c1d4614f67b6b62"
OWNER = 0x08400000 + 0x100
DATA = prior.SOURCE
RESULT = prior.OUT
AUX = prior.AUX
DEFINITION_SELECTORS = {0x385744: 0x9BD0B4, 0x3E4658: 0x9D9C88}
META_START = 0x5BE930
META_SPEEDS = (100, 0, 500, 1500, 2400, 6000, -500, -1500, -2400, -6000, 100, 100,
               -100, -100, 100, -100, 100, -100, -500, 0, 0, 0, 100)
TIME_OUTPUT = 0x3D4AA0
TIME_LABELS = (0x3D4B08, 0x3D4B0C, 0x3D4B0C, 0x3D4B10, 0x3D4B14, 0x3D4B14, 0x3D4B18, 0x3D4B1C)
STILL_CAM, STILL_GPS, STILL_EXIF = 0x5390B0, 0x539128, 0x539190
STILL_FIELDS = {
    STILL_CAM: (0x1140, 0x114C, 0x138),
    STILL_GPS: (0x1284, 0x1288, 0x90),
    STILL_EXIF: (0x1320, 0x1324, 0x10),
}
CHAPTER_TYPE = 0x4CBDD4
HIGHLIGHT_GET = 0x4BC68C
HIGHLIGHT_SET = 0x4BC63C
REMCAP = 0x77E8B4
FAMILIES = {
    **dict.fromkeys(DEFINITION_SELECTORS, "dubbing_filter"),
    META_START: "metadata", TIME_OUTPUT: "time",
    **dict.fromkeys(STILL_FIELDS, "still"),
    CHAPTER_TYPE: "chapter", HIGHLIGHT_GET: "highlight", HIGHLIGHT_SET: "highlight",
    REMCAP: "remcap",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


class Replay(prior.Replay):
    def __init__(self, tree, base):
        super().__init__(tree, base)
        self.uc.mem_map(OWNER & ~0xFFF, 0x61000, self.unicorn.UC_PROT_READ | self.unicorn.UC_PROT_WRITE)

    def verify_case(self, va, key, inputs, before, outputs, *, returned=None, text=b"", stack=()):
        for address, data in before.items():
            ifo.upload(self, address, data)
        cursor = diag.CAPACITY - 2 if key % 2 else 29
        self.reset_ring(cursor)
        label = f"{va:#x}/{key:#x}"
        try:
            result, _writes = self.invoke(self.base + va, inputs, stack)
        except ValueError as exc:
            raise ValueError(f"{label}: {exc}") from exc
        require(returned is None or result == returned, f"{label}: original return {result:#x} differs")
        for address, expected in (before | outputs).items():
            require(ifo.guarded(self, address, expected), f"{label}: field or guard differs at {address:#x}")
        self.verify_ring(cursor, text, label)
        return [key, returned, [prior.digest(v) for v in outputs.values()], prior.digest(text)]

    def set_context(self, enabled):
        self.uc.mem_write(diag.CONTEXT, self.context[:8] + diag.packed(enabled))

    def dubbing_filter_cases(self, va, reverse):
        table_at = self.word(0x3760E4)
        table = self.read(table_at, 720)
        require(table_at == self.base + 0xC1C84C and prior.digest(table) == config.TABLE_SHA256,
                "The E9846 original definition table differs")
        selectors = self.word(va + 52)
        require(selectors == self.base + DEFINITION_SELECTORS[va]
                and unpack("<6I", self.read(selectors, 24)) == config.DEVICE_TO_GROUP,
                "The original device-selector table differs")
        rates = ((0, 0, 0), (0x4FFFFF, 1, 0x1234), (0x623456, 0x100, 0xDEADBEEF),
                 (0xFFFFFFFF, 0x80, 0x12345678))
        fixtures = product(range(6), (*range(8), 0xFFFFFFFF), rates)
        reports = []
        for i, (definition, device, (rate, enabled, secondary)) in prior.sorted_cases(tuple(enumerate(fixtures)), reverse):
            group = config.DEVICE_TO_GROUP[device - 1] if 1 <= device <= 6 else 2
            expected, result = config.project(table, definition, group, rate, enabled, secondary)
            reports.append(self.verify_case(va, i, (0, definition, device, rate), {RESULT: b"\xA7" * 36},
                                             {RESULT: expected}, returned=result, stack=(enabled, secondary, RESULT)))
        require(self.read(table_at, len(table)) == table, "The original projection changed its definition table")
        return reports

    def metadata_cases(self, va, reverse):
        reports = []
        keys = tuple(product((*range(len(META_SPEEDS) + 1), *prior.WIDE_KEYS), (0, 1, 255)))
        for i, (speed, enabled) in prior.sorted_cases(tuple(enumerate(keys)), reverse):
            source = bytearray(b"\xCD" * 0x5FEB0)
            fields = (0x80000000 | i, 0x7FFFFFFF - i, 0x1234 * i, 2 * i)
            pack_into("<5I", source, 0x5FE9C, fields[1], fields[2], fields[0], 0xEF, fields[3])
            initial = prior.patterned(0x140, i)
            expected = bytearray(initial)
            rate = (META_SPEEDS[speed] if speed < len(META_SPEEDS) else 100) or 100
            values = (
                1, fields[0], fields[1], fields[2], 0, int(bool(enabled)), rate & 0xFFFFFFFF,
                1, fields[3], 0, 0, 0, 0, 1, 0xC0, 0xE0, 0, 0, 0, 0x36FC90, 0, 0,
            )
            pack_into("<22I", expected, 0xDC, *values)
            reports.append(self.verify_case(va, i, (OWNER, RESULT, speed, enabled),
                                             {OWNER: source, RESULT: initial}, {RESULT: expected}))
        return reports

    def time_cases(self, va, reverse):
        reports = []
        gate = self.word(0x39B424)
        require(gate == self.word(0x39B4B0), "Original date-report renderer gates differ")
        for enabled, i in prior.sorted_cases(tuple(product((0, 1), range(6))), reverse):
            self.fixture(gate, bytes((enabled,)))
            source = prior.patterned(0x10, i * 57)
            zone, year = unpack("<hh", source[:4])
            numerics = (year, *source[4:9], zone)
            text = b"".join(self.literal_text(literal) + str(value & 0xFFFFFFFF).encode("ascii")
                            for literal, value in zip(TIME_LABELS[:-1], numerics, strict=True)) + self.literal_text(TIME_LABELS[-1])
            reports.append(self.verify_case(va, enabled * 16 + i, (DATA,), {DATA: source}, {},
                                             text=text if enabled else b""))
        return reports

    def still_cases(self, va, reverse):
        valid, payload, width = STILL_FIELDS[va]
        states = ("inactive", "other-type", "null", "zero-pointer", "zero-size", "clear", "copy", "guard")
        reports = []
        for i, state in prior.sorted_cases(tuple(enumerate(states)), reverse):
            owner = bytearray(b"\xA7" * 0x1B00)
            pack_into("<I", owner, 4, diag.CONTEXT)
            for slot in range(4):
                owner[0x163C + 0x108 * slot] = 0
            slot = i % 4
            if state != "inactive":
                owner[0x163C + 0x108 * slot] = 1
                pack_into("<I", owner, 0x1640 + 0x108 * slot, 6 if state == "other-type" else 1)
            use = 0 if state == "clear" else 1
            pointer = 0 if state == "null" else DATA
            source = bytearray(prior.patterned(width, i))
            if va == STILL_EXIF:
                pack_into("<IIII", source, 0, 0 if state == "zero-pointer" else AUX,
                          0 if state == "zero-size" else 0x20, 0xBAD01010, 0xCB579999)
            self.fixture(self.base + 0xCEF360, bytes((int(state == "guard"),)))
            expected = bytearray(owner)
            if state in ("inactive", "other-type"):
                returned = 10
            elif state == "null" or va == STILL_EXIF and state in ("zero-pointer", "zero-size"):
                returned = 5
            else:
                returned = 0
                if state != "guard" or va == STILL_CAM:
                    for offset in (0, 0x258):
                        expected[valid + offset] = use
                        expected[payload + offset:payload + offset + width] = source if use else bytes(width)
            self.set_context(i % 2)
            text = b"[P]" + self.literal_text(0x539228) + b"\r\n" if va == STILL_EXIF and i % 2 else b""
            reports.append(self.verify_case(va, i, (OWNER, use, pointer), {OWNER: owner, DATA: source},
                                             {OWNER: expected}, returned=returned, text=text))
        return reports

    def chapter_cases(self, va, reverse):
        context = self.word(0x4CBE10)
        require(context == self.base + 0xCA2DF4, "Original chapter diagnostic context differs")
        reports = []
        cases = tuple(product((0, 1), ((0, 0), (1, 0xFFFFFFFF), (1, 0), (3, 1), (3, 2))))
        for i, (enabled, (count, index)) in prior.sorted_cases(tuple(enumerate(cases)), reverse):
            owner = bytearray(prior.patterned(0xA0, i))
            pack_into("<III", owner, 0x6C, DATA, DATA + 0x100, DATA + 0x200)
            pack_into("<II", owner, 0x80, count, index)
            raw = {}
            for j in range(3):
                child = bytearray(prior.patterned(0xA0, i + j))
                pack_into("<I", child, 0x94, 0x100 << j)
                raw[DATA + 0x100 * j] = child
            self.fixture(context, self.context[:8] + diag.packed(enabled))
            success = bool(count) and index != 0xFFFFFFFF
            text = (b"[P] " + self.literal_text(0x4CBE18) + b" "
                    + self.literal_text(0x4CECB4) + self.literal_text(0x4CBE14)
                    + self.literal_text(0x4CECB8) + b"1986\r\n")
            reports.append(self.verify_case(va, i, (OWNER, RESULT),
                                             {OWNER: owner, RESULT: b"\x77" * 4} | raw,
                                             {RESULT: diag.packed((0x100 << index) if success else 0)},
                                             returned=0 if success else 0x1A, text=text if enabled else b""))
        return reports

    def highlight_cases(self, va, reverse):
        reports = []
        for enabled, index in prior.sorted_cases(tuple(product((0, 1), (0, 1, 2, 255))), reverse):
            key = enabled * 256 + index
            self.set_context(enabled)
            left, right = (prior.patterned(10, i) for i in (0x40 + index, 0x41 + index))
            theme = 0xC0135E12 ^ index
            data = bytearray(prior.patterned(0x50, index))
            pack_into("<I", data, 0x2C, diag.CONTEXT)
            pack_into("<I", data, 0x30, diag.CONTEXT + 0x40)
            data[0x3C] = int(index % 2 == 0)
            self.uc.mem_write(diag.CONTEXT + 0x40, self.context[:8] + diag.packed(0))
            site = 0x4BC688 if va == HIGHLIGHT_SET else 0x4BC6D4
            text = b"[P]" + self.literal_text(0x4B5DC4) + self.literal_text(site) + b"\r\n"
            if va == HIGHLIGHT_SET:
                expected = bytearray(data)
                expected[0xC:0x20] = left + right
                pack_into("<IB", expected, 0x20, theme, index)
                reports.append(self.verify_case(va, key, (OWNER, DATA, DATA + 0x40, theme),
                                                 {OWNER: data, DATA: left, DATA + 0x40: right},
                                                 {OWNER: expected}, returned=0, stack=(index,),
                                                 text=text if enabled else b""))
            else:
                data[0xC:0x20] = left + right
                pack_into("<IB", data, 0x20, theme, index)
                reports.append(self.verify_case(va, key, (OWNER, DATA, DATA + 0x40, RESULT),
                                                 {OWNER: data, DATA: bytes(10), DATA + 0x40: bytes(10),
                                                  RESULT: bytes(4), AUX: bytes(1)},
                                                 {DATA: left, DATA + 0x40: right, RESULT: diag.packed(theme), AUX: bytes((index,))},
                                                 returned=0, stack=(AUX,), text=text if enabled else b""))
        return reports

    def remcap_cases(self, va, reverse):
        reports = []
        mask, defaults = 0x4FFC00, 0x27FC00
        discrete = {1 << n for n in range(10, 19)}
        keys = sorted({0, mask, defaults, *prior.WIDE_KEYS, *discrete,
                       *(word - 1 for word in discrete), *(word | 0x80000001 for word in discrete),
                       *(word << 1 for word in discrete)})
        prefix = b"P" + self.literal_text(0x7871A0)
        invalid_text, selected_text = (
            prefix + self.literal_text(literal).replace(b"%08x", b"8x")
            for literal in (0x77E92C, 0x77E934)
        )
        for i, (enabled, flags) in prior.sorted_cases(tuple(enumerate(product((0, 1), keys))), reverse):
            for literal in (0x77E924, 0x77E930):
                self.fixture(self.word(literal), bytes((enabled,)))
            selected = flags & mask
            valid = selected in discrete
            result = selected if valid else defaults
            text = selected_text if valid else invalid_text + selected_text
            owner = prior.patterned(12, i) + diag.packed(diag.CONTEXT) + prior.patterned(16, 2 * i)
            reports.append(self.verify_case(va, i, (OWNER, flags), {OWNER: owner}, {},
                                             returned=result, text=text if enabled else b""))
        return reports


def build(tree: Path, database: Path, reverse: bool = False) -> bytes:
    layouts = []
    for base in prior.sorted_cases(prior.writers.BASES, reverse):
        machine = Replay(tree, base)
        index = receipts.index_rows(machine.raw_elf, database, set(FAMILIES), symbol_prefix="_Z")
        rows = []
        for va in sorted(FAMILIES, reverse=reverse):
            size, symbol, domain = index[va]
            family = FAMILIES[va]
            observed = set()
            machine.own = observed
            machine.bounds = base + va, base + va + size
            reports = getattr(machine, family + "_cases")(va, reverse)
            flow = machine.decoder.decode(va, va + size, True)
            require(not flow.unresolved_tables and observed == set(flow.insns),
                    f"{va:#x}: missing {sorted(map(hex, set(flow.insns) - observed))}, "
                    f"unexpected {sorted(map(hex, observed - set(flow.insns)))}")
            body = b"".join(machine.raw_elf.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
            rows.append({"va": va, "size": size, "symbol": symbol, "domain": domain, "family": family,
                         "body_sha256": sha256(body).hexdigest(), "owned_instructions": len(observed),
                         "cases": len(reports), "results_sha256": prior.digest(prior.encode(sorted(reports)))})
        layouts.append(sorted(rows, key=lambda row: row["va"]))
    require(layouts[0] == layouts[1], "Original typed results differ between ELF layouts")
    header = {"schema": "libmpr-media-adapter-contracts-v1", "evidence": EVIDENCE,
              "image_sha256": ifo.IMAGE, "load_bases": prior.writers.BASES, "substituted_calls": 0}
    return b"".join(prior.encode(item) + b"\n" for item in (header, *layouts[0]))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--database", type=Path, default=receipts.DATABASE)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if (args.command == "build") != (args.out is not None):
        parser.error("--out is required only for build")
    raw = build(args.tree, args.database, args.reverse)
    if args.command == "build":
        with args.out.open("xb") as stream:
            stream.write(raw)
    else:
        expected = LEDGER.read_bytes().replace(b"\r\n", b"\n")
        require(prior.digest(expected) == LEDGER_SHA256 and expected == raw, "The pinned E9876 ledger differs")
    print(f"{EVIDENCE}: {len(raw.splitlines()) - 1} exact media export/function pairs, {prior.digest(raw)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
