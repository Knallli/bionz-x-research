"""Verify the stock ILCE-6400 MEDIAPRO property and material serializers."""
from __future__ import annotations

import argparse
from pathlib import Path
import struct
from xml.etree import ElementTree

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from capstone.arm_const import ARM_INS_BL, ARM_OP_IMM

from tools.research import cpmap_shards
from tools.research import libmpr_avc_entry_producer as original
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9842"
SCHEMA = "libmpr-media-profile-output-v1"
LEDGER = scope.MAP / "media-profile-output-contracts.jsonl"
LEDGER_SHA256 = "4a1ed35521e3f69a00dd9165f99f8ebf54755fff2573d3b1c7ab581afbdfda29"
LAYOUTS = (0x02000000, 0x06000000)
PROPERTIES, MATERIAL = 0x90A6A0, 0x90A9E0
APPEND, RESET = 0x908358, 0x90834C
CALLERS = ((0x90750A, PROPERTIES), (0x907B44, MATERIAL))
GUARD = b"\xBD" * 8
FILL = b"\xC7"
OUTPUT_EXTENT = 0x1000
PROFILE_SIZE = 0x3F0
CHILD_SIZE = 0x200


def require(condition, detail):
    if not condition:
        raise ValueError(detail)


class FieldRecord:
    """Guarded caller record with the original optional-field layouts."""

    def __init__(self, machine, size):
        self.machine = machine
        self.address = machine.reserve(size + 2 * len(GUARD)) + len(GUARD)
        self.data = bytearray(size)

    def write(self, offset, *values):
        struct.pack_into(f"<{len(values)}I", self.data, offset, *values)

    def blob(self, offset, value, state=1):
        self.write(offset, state)
        self.data[offset + 4:offset + 4 + len(value)] = value

    def string(self, offset, value, state=1):
        data = value.encode("ascii")
        self.write(offset, state, len(data))
        self.data[offset + 8:offset + 8 + len(data)] = data

    def date(self, offset, year, month, day, hour, minute, second, zone=None, state=1):
        self.write(offset, state, 0, int(zone is not None), year)
        tz = (0, 0, 0) if zone is None else (int(zone[0] == "-"), *zone[1:])
        self.data[offset + 16:offset + 24] = bytes((month, day, hour, minute, second, *tz))
        suffix = "Z" if zone is None else f"{zone[0]}{zone[1]:02d}:{zone[2]:02d}"
        return f"{year:04d}-{month:02d}-{day:02d}T{hour:02d}:{minute:02d}:{second:02d}{suffix}"

    def upload(self):
        self.machine.uc.mem_write(self.address - len(GUARD), GUARD + bytes(self.data) + GUARD)

    def check(self):
        require(self.machine.read(self.address - len(GUARD), len(self.data) + 2 * len(GUARD))
                == GUARD + bytes(self.data) + GUARD, "Original profile writer changed its supplied records or guards")


def attributes(values):
    return "".join(f' {name}="{value}"' for name, value in values.items())


def child_element(name, fields):
    return f"<{name}{attributes(fields)}/>"


XML_DECLARATION = '<?xml version="1.0" encoding="UTF-8"?>\n'


def make_properties(machine, mode):
    record = FieldRecord(machine, PROFILE_SIZE)
    root, system, attached = {}, {}, {}
    if mode != "empty":
        namespace = "urn:fixture:mediaprofile"
        record.string(0, namespace)
        root["xmlns"] = namespace
        zone = None if mode == "local" else ("-", 5, 30) if mode == "western" else ("+", 9, 0)
        root["createdAt"] = record.date(0x6C, 2026, 12, 11, 14, 25, 37, zone)
        record.string(0xD8, "2.10")
        root["version"] = "2.10"
        if mode == "local":
            record.string(0x84, "fixture-base")
            root["baseUri"] = "fixture-base"
        else:
            record.string(0x84, "ignored-base", state=2)
        system_id = bytes.fromhex("0123456789ABCDEF") if mode != "western" else bytes(range(248, 256))
        record.blob(0xE8, system_id)
        record.string(0xF4, "fixture-system")
        record.string(0x13C, "1.20")
        system = {"systemId": system_id.hex().upper(), "systemKind": "fixture-system", "masterVersion": "1.20"}
        if mode != "western":
            media_id = bytes(range(16))
            record.blob(0x184, media_id)
            record.string(0x198, "fixture-media-kind")
            record.string(0x1E4, "fixture-volume")
            attached = {"mediaId": media_id.hex().upper(), "mediaKind": "fixture-media-kind", "mediaName": "fixture-volume"}
    lines = [XML_DECLARATION.rstrip("\n"), f"<MediaProfile{attributes(root)}>", "\t<Properties>"]
    for tag, values in (("System", system), ("Attached", attached)):
        if values:
            lines.append("\t\t" + child_element(tag, values))
    lines.extend(("\t</Properties>", "</MediaProfile>", ""))
    return [record], "\n".join(lines).encode(), root, [("System", system), ("Attached", attached)]


MATERIAL_TEXT = (
    (0x000, "uri", "fixture-clip-a.MP4"), (0x06C, "title", "Fixture recording"), (0x0B4, "type", "fixture-type"),
    (0x108, "videoType", "fixture-video"), (0x154, "videoAvgRate", "60000000"),
    (0x170, "audioType", "fixture-audio"), (0x19C, "audioAvgRate", "1536000"),
    (0x1B8, "fps", "59.94p"), (0x1EC, "aspectRatio", "16:9"), (0x234, "status", "ok"),
)
MATERIAL_NUMBERS = ((0x1D4, "dur", 13579), (0x1DC, "ch", 2), (0x1E4, "videoCh", 3), (0x208, "offset", 41))
MATERIAL_FIELDS = ("uri", "title", "type", "fileSize", "date", "videoType", "videoAvgRate", "audioType", "audioAvgRate", "fps",
                   "dur", "ch", "videoCh", "aspectRatio", "offset", "umid", "status")
CHILD_LISTS = ((0x244, "Component"), (0x3D4, "Proxy"), (0x3E0, "RelevantInfo"))


def make_material(machine, mode):
    record = FieldRecord(machine, PROFILE_SIZE)
    records, values, children = [record], {}, []
    if mode != "empty":
        for offset, key, value in MATERIAL_TEXT:
            state = 2 if mode == "variant" and key in ("title", "videoAvgRate", "audioAvgRate") else 1
            if mode == "variant":
                value = {"uri": "fixture-clip-b.MP4", "fps": "25p", "aspectRatio": "4:3", "status": "ready"}.get(key, value)
            record.string(offset, value, state=state)
            if state == 1:
                values[key] = value
        for offset, key, number in MATERIAL_NUMBERS:
            if mode == "variant":
                number = {"dur": 0x80000000, "ch": 99, "videoCh": 1, "offset": 0xFFFFFFFF}[key]
            record.write(offset, 1, number)
            values[key] = str(number)
        file_size = 0x176543210 if mode != "variant" else 0x2FEDCBA98
        record.write(0xE0, 1, 0, file_size & 0xFFFFFFFF, file_size >> 32)
        values["fileSize"] = str(file_size)
        zone = None if mode != "variant" else ("+", 9, 30)
        values["date"] = record.date(0xF0, 2026, 12, 11, 14, 25, 37, zone)
        umid = bytes(range(32)) if mode != "variant" else bytes(range(255, 223, -1))
        record.blob(0x210, umid)
        values["umid"] = umid.hex().upper()
        for offset, tag in CHILD_LISTS:
            count = (2 if tag == "Component" else 1) if mode != "variant" else int(tag == "RelevantInfo")
            if count:
                pointers = []
                for i in range(count):
                    child = FieldRecord(machine, CHILD_SIZE)
                    suffix = f"{tag.lower()}-{i}"
                    fields = {"uri": f"./fixture-{suffix}.XML", "type": f"fixture-{suffix}"}
                    child.string(0xA8, fields["uri"])
                    child.string(0xFC, fields["type"])
                    children.append((tag, fields))
                    records.append(child)
                    pointers.append(child.address)
                record.write(offset, count, *pointers)
    attrs = {key: values[key] for key in MATERIAL_FIELDS if key in values}
    lines = ["", f"\t\t<Material{attributes(attrs)}>"]
    lines.extend("\t\t\t" + child_element(tag, fields) for tag, fields in children)
    lines.append("\t\t</Material>")
    return records, "\n".join(lines).encode(), attrs, children


def body_element(entry, output):
    if entry == PROPERTIES:
        return ElementTree.fromstring(output)
    return ElementTree.fromstring(b"<Contents>" + output + b"</Contents>")[0]


def plain_tag(element):
    return element.tag.rsplit("}", 1)[-1]


def semantic_verify(entry, output, attrs, children):
    element = body_element(entry, output)
    expected = dict(attrs)
    if entry == PROPERTIES:
        namespace = expected.pop("xmlns", None)
        if namespace is not None:
            require(element.tag == f"{{{namespace}}}MediaProfile", "Original profile namespace differs")
        require(plain_tag(element) == "MediaProfile" and len(element) == 1 and plain_tag(element[0]) == "Properties",
                "Original properties document topology differs")
        nested = element[0]
    else:
        require(plain_tag(element) == "Material", "Original material element differs")
        nested = element
    require(element.attrib == expected and [(plain_tag(node), node.attrib) for node in nested]
            == [(tag, fields) for tag, fields in children if fields], "Original typed profile fields differ")


def source_identity(machine):
    decoder = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    decoder.detail = True
    for caller, entry in CALLERS:
        instruction, = decoder.disasm(machine.read(machine.base + caller, 4), machine.base + caller)
        require(instruction.id == ARM_INS_BL and len(instruction.operands) == 1
                and instruction.operands[0].type == ARM_OP_IMM
                and instruction.operands[0].imm == machine.base + entry, "Original MEDIAPRO file-facing call differs")


def run_case(tree, base, entry, mode, capacity, initial_position):
    m = original.SeededMachine(tree, base)
    source_identity(m)
    records, output, attrs, children = (make_properties if entry == PROPERTIES else make_material)(m, mode)
    for record in records:
        record.upload()
    context = FieldRecord(m, 0x100)
    context.upload()
    sink = FieldRecord(m, 0x10)
    buffer = m.reserve(OUTPUT_EXTENT + 2 * len(GUARD)) + len(GUARD)
    total_capacity = {"ample": OUTPUT_EXTENT, "exact": len(output) + initial_position, "empty": 0,
                      "short": 40 if entry == PROPERTIES else 19}[capacity]
    m.uc.mem_write(buffer - len(GUARD), GUARD + FILL * OUTPUT_EXTENT + GUARD)
    sink.write(0, total_capacity, buffer, initial_position, 0)
    sink.upload()
    checked_output = output
    if capacity == "empty":
        checked_output = b""
    elif capacity == "short":
        checked_output = XML_DECLARATION.encode() if entry == PROPERTIES else b'\n\t\t<Material uri="'
    expected_result = 13 if capacity in ("empty", "short") else 0
    calls = []
    cursor = initial_position

    def entered(cpu, _address, _width, _data):
        arm = m.arm
        dest = cpu.reg_read(arm.UC_ARM_REG_R0)
        source = cpu.reg_read(arm.UC_ARM_REG_R1)
        length = cpu.reg_read(arm.UC_ARM_REG_R2)
        require(dest == sink.address and 0 <= length <= OUTPUT_EXTENT, "Original append request outside the profile fixture")
        position, failed = m.word(dest + 8), m.word(dest + 0xC)
        fragment = m.read(source, length) if not failed and length <= total_capacity - position else None
        calls.append((position, failed, length, fragment))

    args = (context.address, sink.address, records[0].address)
    watcher = m.uc.hook_add(m.unicorn.UC_HOOK_CODE, entered, begin=m.base + APPEND, end=m.base + APPEND)
    try:
        result = m.call(entry, args)
    finally:
        m.uc.hook_del(watcher)
    require(result == expected_result, "Original profile output status differs")
    overflow, copies = False, 0
    for offset, failed, length, fragment in calls:
        require(offset == cursor and bool(failed) == overflow, "Original append cursor or error latch diverged")
        if overflow:
            continue
        if length > total_capacity - cursor:
            overflow = True
            continue
        require(fragment == output[cursor - initial_position:cursor - initial_position + length],
                "Original append source bytes differ from the field oracle")
        cursor += length
        copies += 1
    require(cursor == initial_position + len(checked_output) and copies == m.trace.count(0x908372),
            "Original append length or copy call count diverged")
    sink.write(8, cursor, int(bool(expected_result)))
    sink.check()
    outcome = FILL * initial_position + checked_output
    require(m.read(buffer - len(GUARD), OUTPUT_EXTENT + 2 * len(GUARD))
            == GUARD + outcome.ljust(OUTPUT_EXTENT, FILL) + GUARD, "Original profile output bytes or guards differ")
    for record in (context, *records):
        record.check()
    if result == 0:
        semantic_verify(entry, checked_output, attrs, children)
    if capacity == "short":
        m.put(sink.address, OUTPUT_EXTENT)
        require(m.call(entry, args) == 13 and m.word(sink.address + 8) == cursor
                and m.read(buffer, len(outcome)) == outcome, "Original overflow state was not sticky")
        m.call(RESET, (sink.address,))
        require(m.word(sink.address + 8) == 0 and m.word(sink.address + 0xC) == 0, "Original output reset differs")
        require(m.call(entry, args) == 0 and m.word(sink.address + 8) == len(output)
                and m.read(buffer - len(GUARD), OUTPUT_EXTENT + 2 * len(GUARD))
                == GUARD + output.ljust(OUTPUT_EXTENT, FILL) + GUARD, "Original writer did not recover after reset")
        for record in (context, *records):
            record.check()
    return {"entry": hex(entry), "mode": mode, "capacity": total_capacity, "start": initial_position, "status": result,
            "bytes": len(checked_output), "sha256": receipts.digest(checked_output), "append_calls": len(calls), "copies": copies,
            "fields": len(attrs), "children": [tag for tag, fields in children if fields],
            "reset_recovery": capacity == "short"}


CASES = (
    (PROPERTIES, "empty", "ample", 0), (PROPERTIES, "local", "ample", 0),
    (PROPERTIES, "western", "ample", 0), (PROPERTIES, "eastern", "ample", 0),
    (PROPERTIES, "local", "exact", 13), (PROPERTIES, "local", "empty", 0), (PROPERTIES, "local", "short", 0),
    (MATERIAL, "empty", "ample", 0), (MATERIAL, "full", "ample", 0), (MATERIAL, "variant", "ample", 0),
    (MATERIAL, "full", "exact", 13), (MATERIAL, "full", "empty", 0), (MATERIAL, "full", "short", 0),
)


def build(tree: Path, reverse: bool) -> bytes:
    rows = None
    for base in reversed(LAYOUTS) if reverse else LAYOUTS:
        indices = reversed(range(len(CASES))) if reverse else range(len(CASES))
        observed = {idx: run_case(tree, base, *CASES[idx]) for idx in indices}
        require(rows is None or rows == observed, "Original MEDIAPRO outcomes differ across ELF layouts")
        rows = observed
    record = {"evidence": EVIDENCE, "schema": SCHEMA, "image_sha256": original.IMAGE_SHA256, "layouts": LAYOUTS,
              "file_facing_calls": CALLERS, "cases": [rows[index] for index in range(len(CASES))]}
    return receipts.encode(record) + b"\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite an existing receipt at {args.ledger}")
    if args.command == "verify":
        expected = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        require(receipts.digest(expected) == LEDGER_SHA256, "E9842 ledger SHA-256 differs")
    observed = build(args.tree, args.reverse)
    if args.command == "verify":
        require(observed == expected, "Original MEDIAPRO output differs from the ledger")
    else:
        cpmap_shards.atomic_write(args.ledger, observed.decode("ascii"))
    print(f"Verified {len(CASES)} exact original MEDIAPRO cases across {len(LAYOUTS)} layouts, sha256 {receipts.digest(observed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
