"""Verify the stock ILCE-6400 in-memory clip XML writer and video fields."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import struct
from xml.etree import ElementTree

from tools.research import cpmap_shards
from tools.research import libmpr_avc_entry_producer as original
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9840"
LEDGER = scope.MAP / "nrt-xml-writer-contracts.jsonl"
LEDGER_SHA256 = "fcc2a926cbfc68c356f3586b9d380523731e6ff158008ab5922fc781bd2b6627"
WRITER = 0x90F848
LOG_POINTERS = (0x8F9090, 0x8F9B30, 0x8F8CCC, 0x8F8D00, 0x8F8D88)
ASPECT_TABLE_POINTER = 0x8FBD90
ASPECT_DEFAULT_POINTER = 0x8FBD94
LAYOUTS = (0x02000000, 0x06000000)
IDENTIFIER = b"fixture-clip-identifier"
KNOWN_RATIOS = ("4:3", "16:9", "256:135", "512:389")
PORT_LABEL_SHA256 = "5b196d41da99d8a63f73aa39ecf3b65ff89a57c19589e29b21e49d661ae68d87"
CODEC_LABEL_SHA256 = "3c9cbeec380ef539396f8c35dd585b76d27ff7598c8980eaaf8a70a6219a9760"
GUARD = b"\xBD" * 8


def elements(data: bytes) -> dict[str, dict[str, str]]:
    root = ElementTree.fromstring(data)
    result = {}
    for node in root.iter():
        name = node.tag.rsplit("}", 1)[-1]
        if name in result:
            raise ValueError(f"The original XML test fixture unexpectedly repeats {name}")
        result[name] = node.attrib
    return result


def terminated(machine: original.SeededMachine, address: int, maximum: int) -> str:
    raw = machine.read(address, maximum)
    value, zero, _ = raw.partition(b"\0")
    if not zero:
        raise ValueError("An original source literal lacks a bounded terminator")
    return value.decode("ascii")


def rate_string(rate: int, interlaced: int) -> str:
    integer, fraction = divmod(rate, 100)
    text = f"{integer}.{fraction:02d}" if fraction else str(integer)
    return text + ("i" if interlaced else "p")


def initial_record(machine: original.SeededMachine) -> tuple[int, int, int, int]:
    obj = machine.reserve(0xB0) + len(GUARD)
    ltc = machine.reserve(0x30) + len(GUARD)
    video = machine.reserve(0x30) + len(GUARD)
    identifier = machine.reserve(0x60)
    log_context = machine.reserve(0x10)
    log_prefix = machine.reserve(0x10)
    machine.uc.mem_write(log_prefix, b"XML\0")
    machine.call(0x7CB0A4, (log_context, log_prefix, 0))
    locations = {machine.word(machine.base + literal) for literal in LOG_POINTERS}
    for location in sorted(locations):
        region = machine.image.region(location, 4)
        if region is None or not region.flags & 2 or machine.word(location):
            raise ValueError("The original disabled logger context slot differs")
        machine.fixture(location - machine.base, log_context)
    for address, extent in ((obj, 0xA0), (ltc, 0x20), (video, 0x20)):
        machine.uc.mem_write(address - len(GUARD), GUARD + bytes(extent) + GUARD)
    machine.uc.mem_write(identifier, IDENTIFIER + b"\0")
    return obj, ltc, video, identifier


def run_case(machine: original.SeededMachine, ltc_present: bool,
             inputs: tuple[int, int, int, int, int, int, int] | None) -> dict:
    obj, ltc, video, identifier = initial_record(machine)
    if ltc_present:
        machine.put(obj + 0x14, ltc)
        machine.put(ltc + 4, 4701)
    if inputs is not None:
        width, height, aspect, capture, capture_type, rate, rate_type = inputs
        machine.put(obj + 0x1C, video)
        machine.put(video, 7, 16, capture, capture_type, rate, rate_type, width | (height << 16), aspect)
    ltc_before = machine.read(ltc - len(GUARD), 0x20 + 2 * len(GUARD))
    video_before = machine.read(video - len(GUARD), 0x20 + 2 * len(GUARD))
    before = machine.read(obj - len(GUARD), 0xA0 + 2 * len(GUARD))
    result = machine.call(WRITER, (obj, identifier))
    length = machine.word(obj + 0x4C)
    count = len(machine.trace)
    if (machine.read(ltc - len(GUARD), len(ltc_before)) != ltc_before
            or machine.read(video - len(GUARD), len(video_before)) != video_before
            or machine.read(identifier, len(IDENTIFIER) + 1) != IDENTIFIER + b"\0"):
        raise ValueError("The original clip writer changed a caller field or guard")
    if not ltc_present:
        if result or length or machine.read(obj - len(GUARD), len(before)) != before:
            raise ValueError("The original missing-LTC case changed the output record")
        return {"input": None, "result": 0, "instructions": count}
    if result != machine.word(obj + 0x88) or not original.HEAP <= result < original.HEAP + original.HEAP_SIZE:
        raise ValueError("The original clip writer did not return its allocated XML buffer")
    if not 0 < length < 0xF20 or machine.read(result + length, 1) != b"\0":
        raise ValueError("The original XML buffer length or terminator differs")
    after = bytearray(before)
    struct.pack_into("<I", after, len(GUARD) + 0x4C, length)
    struct.pack_into("<I", after, len(GUARD) + 0x88, result)
    if machine.read(obj - len(GUARD), len(before)) != after:
        raise ValueError("The original XML writer changed an unexpected object byte")
    payload = machine.read(result, length)
    output = elements(payload)
    if output.get("LtcChangeTable", {}).get("tcFps") != "4701":
        raise ValueError("Original LTC field differs from the supplied LTC rate word")
    expected_video = {}
    if inputs is not None:
        table = machine.word(machine.base + ASPECT_TABLE_POINTER)
        if aspect <= 4:
            pointer = machine.word(table + 4 * aspect)
        else:
            pointer = machine.word(machine.base + ASPECT_DEFAULT_POINTER)
        ratio = terminated(machine, pointer, 16)
        if aspect < len(KNOWN_RATIOS) and ratio != KNOWN_RATIOS[aspect]:
            raise ValueError("The indexed original aspect label differs")
        if ratio == "3:2":
            raise ValueError("The pinned original XML ratio table unexpectedly contains 3:2")
        port_table = machine.word(machine.base + 0x8FB5FC)
        codec_table = machine.word(machine.base + 0x8FB7F4)
        port = terminated(machine, machine.word(port_table + 7 * 4), 16)
        codec = terminated(machine, machine.word(codec_table + 16 * 4), 32)
        if receipts.digest(port.encode()) != PORT_LABEL_SHA256 or receipts.digest(codec.encode()) != CODEC_LABEL_SHA256:
            raise ValueError("The original XML port and codec table cells differ from the stock clip")
        expected_video = {
            "VideoFormat": {},
            "VideoRecPort": {"port": port},
            "VideoFrame": {"videoCodec": codec, "captureFps": rate_string(capture, capture_type),
                           "formatFps": rate_string(rate, rate_type)},
            "VideoLayout": {"pixel": str(width), "numOfVerticalLine": str(height), "aspectRatio": ratio},
        }
    actual_video = {name: fields for name, fields in output.items() if name.startswith("Video")}
    if actual_video != expected_video:
        raise ValueError("Original clip XML video fields differ from the typed oracle")
    return {"input": inputs, "xml_bytes": length, "xml_sha256": receipts.digest(payload),
            "video_sha256": receipts.digest(receipts.encode(actual_video)), "instructions": count}


def build(tree: Path, reverse: bool) -> bytes:
    cases = (
        (False, None), (True, None),
        (True, (1920, 1080, 1, 5994, 0, 5994, 0)),
        (True, (1620, 1080, 1, 2398, 0, 2400, 0)),
        (True, (3240, 2160, 1, 2997, 0, 5994, 1)),
        *((True, (0x8123, 0xABCD, selector, 6000, 1, 5000, 0)) for selector in (0, 2, 3, 4, 5, 0xFFFFFFFF)),
    )
    rows = None
    for base in reversed(LAYOUTS) if reverse else LAYOUTS:
        indices = reversed(range(len(cases))) if reverse else range(len(cases))
        observed = {index: run_case(original.SeededMachine(tree, base), *cases[index]) for index in indices}
        if rows is not None and observed != rows:
            raise ValueError("The stock clip XML replay outcomes changed at the other layout")
        rows = observed
    record = {"evidence": EVIDENCE, "schema": "libmpr-nrt-xml-writer-v1", "image_sha256": original.IMAGE_SHA256,
              "base_layouts": LAYOUTS, "cases": [rows[index] for index in range(len(cases))]}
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
        if receipts.digest(expected) != LEDGER_SHA256:
            raise ValueError(f"Unexpected {EVIDENCE} ledger SHA-256")
    observed = build(args.tree, args.reverse)
    if args.command == "verify":
        if observed != expected:
            raise ValueError("The original clip XML replay differs from the ledger")
    else:
        cpmap_shards.atomic_write(args.ledger, observed.decode("ascii"))
    print(f"{EVIDENCE}: exact original clip XML output, sha256 {receipts.digest(observed)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
