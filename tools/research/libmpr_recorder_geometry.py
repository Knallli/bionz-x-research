"""Verify the original recorder's separate coded and display geometry fields."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import pack_into, unpack_from

from tools.research import cpmap_shards
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_mp4_writers as execution
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9845"
TRACE_SHA256 = "a4408ad5ff06537ff52c89eab98d61151f89a57bf35f0926c84ec7140c107028"
CLIP_SHA256 = "20d6bb3975d9db0b646b7c0000b1c8a0fa5b2255c60a66045b2ed796c2875991"
LEDGER = scope.MAP / "recorder-geometry-contracts.jsonl"
LEDGER_SHA256 = "d036f52ba13ca64a7603d0018904bd8ece2f518685628a162f2dce637df17e59"
SLICES = ((0x7D92C2, 0x7D92DC), (0x7D9346, 0x7D935A), (0x7D9818, 0x7D985A))
GUARD = b"\xBD" * 8


def projection(machine: execution.Machine, width: int, height: int) -> dict:
    arm = machine.arm
    cpu = machine.uc
    size = 0x2500
    start = machine.reserve(size + 2 * len(GUARD))
    obj = start + len(GUARD)
    frame = machine.reserve(0x60)
    source = bytearray(size)
    pack_into("<I", source, 0x1C, 0x12345678)
    pack_into("<HH", source, 0x64, width, height)
    pack_into("<I", source, 0x90, 60000)
    pack_into("<I", source, 0x22E8, 1)
    cpu.mem_write(start, GUARD + source + GUARD)
    machine.put(frame + 0x24, obj + 0x2310)
    frame_initial = bytearray(machine.read(frame, 0x60))
    cpu.reg_write(arm.UC_ARM_REG_R8, 0xA7A7A7A7)
    trace = []
    for first, last in SLICES:
        cpu.reg_write(arm.UC_ARM_REG_CPSR, machine.cpsr0)
        cpu.reg_write(arm.UC_ARM_REG_R4, obj)
        cpu.reg_write(arm.UC_ARM_REG_R7, frame)
        cpu.reg_write(arm.UC_ARM_REG_R5, 0)
        machine.trace.clear()
        cpu.emu_start((machine.base + first) | 1, machine.base + last, count=100)
        if cpu.reg_read(arm.UC_ARM_REG_PC) != machine.base + last:
            raise ValueError(f"Original geometry range {first:#x} did not reach its declared end")
        trace.append(list(machine.trace))
    display_width = 1920 if width == 1440 else width
    pack_into("<I", frame_initial, 0x30, height)
    pack_into("<HH", source, 0x2308, width, height)
    pack_into("<IHHHHIH2xI", source, 0x2350, 1, display_width, 0, height, 0, 60000, 0x55C4, 1)
    if machine.read(start, size + 2 * len(GUARD)) != GUARD + source + GUARD:
        raise ValueError("An original geometry result or record guard differs")
    if machine.read(frame, 0x60) != frame_initial or cpu.reg_read(arm.UC_ARM_REG_R8) != display_width << 16:
        raise ValueError("The original height spill or display register differs")
    expected_args = (0x12345678, obj + 0x2310, obj + 0x20)
    if expected_args != tuple(cpu.reg_read(register) for register in (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2)):
        raise ValueError("The original track-call arguments differ")
    return {"input": [width, height], "coded": [width, height], "display": [display_width, height], "trace": trace}


def replay(tree: Path, reverse: bool) -> dict:
    cases = [(1440, 1080), (1920, 1080), (1620, 1080), (3240, 2160), (0x8001, 0x9123), (0, 0)]
    bases = execution.BASES
    traversal = reversed(bases) if reverse else bases
    results = []
    for base in traversal:
        outputs = {index: projection(execution.Machine(tree, base), *cases[index])
                   for index in (reversed(range(len(cases))) if reverse else range(len(cases)))}
        results.append([outputs[index] for index in range(len(cases))])
    if results[0] != results[1]:
        raise ValueError("The original geometry projection changed between layouts")
    return {"evidence": EVIDENCE, "schema": "libmpr-recorder-geometry-v1", "cases": results[0],
            "trace_sha256": TRACE_SHA256, "clip_sha256": CLIP_SHA256}


def verify_trace(trace: Path, clip: Path) -> None:
    trace_bytes = trace.read_bytes()
    if sha256(trace_bytes).hexdigest() != TRACE_SHA256 or sha256(clip.read_bytes()).hexdigest() != CLIP_SHA256:
        raise ValueError("The stock geometry observation differs from its pinned inputs")
    hits = {}
    for line in trace_bytes.splitlines():
        event = json.loads(line)
        if event["type"] == "probe_hit":
            hits.setdefault(event["id"], []).append(event)
    order = ("track_init", "track_read_geometry", "track_write_coded", "track_write_display", "track_call",
             "sps_caller_selection", "sps_wrapper", "sps_recorder", "sample_setup", "sample_add", "sample_config", "sps_list_add")
    if any(len(hits.get(probe, ())) != 1 for probe in order):
        raise ValueError("A stock geometry handoff is absent or has unexpected repetition")
    regs = {probe: {reg: int(value, 16) for reg, value in hits[probe][0]["regs"].items()} for probe in order}
    obj = regs["track_init"]["r0"]
    if any(regs[probe]["r4"] != obj for probe in order[1:5]) or regs["sps_recorder"]["r0"] != obj or regs["sample_setup"]["r0"] != obj:
        raise ValueError("The track and AVC setup did not read the same stock recorder object")
    if any(regs[probe]["r0"] != regs["track_call"]["r0"] for probe in order[9:]):
        raise ValueError("The track and AVC observations disagree on the native MP4 handle")
    for probe, address, offset, fmt, expected in (
        ("track_init", obj + 0x60, 4, "<HH", (1920, 1080)),
        ("sample_setup", obj + 0x60, 4, "<HH", (1920, 1080)),
        ("track_call", regs["track_call"]["r1"] + 0x40, 4, "<HHHH", (1920, 0, 1080, 0)),
        ("sample_add", regs["sample_add"]["r2"], 8, "<HH", (1920, 1080)),
    ):
        capture = next(value for value in hits[probe][0]["deref"] if int(value["addr"], 16) == address)
        if unpack_from(fmt, bytes.fromhex(capture["hex"]), offset) != expected:
            raise ValueError(f"{probe} did not capture stock 1920x1080")
    base = 0x06D00000
    for probe, return_rva in (("sps_wrapper", 0x921499), ("sps_recorder", 0x7E3A7F), ("sample_setup", 0x7DAE5F)):
        if regs[probe]["lr"] != base + return_rva:
            raise ValueError(f"{probe} did not originate from the verified original caller")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--trace", type=Path)
    parser.add_argument("--clip", type=Path)
    args = parser.parse_args(argv)
    if (args.trace is None) != (args.clip is None):
        parser.error("--trace and --clip must be supplied together")
    if args.trace is not None:
        verify_trace(args.trace, args.clip)
    if args.command == "record" and args.ledger.exists():
        raise ValueError(f"Refusing to overwrite {args.ledger}")
    if args.command == "verify":
        expected = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        if sha256(expected).hexdigest() != LEDGER_SHA256:
            raise ValueError("The original geometry ledger SHA-256 differs")
    result = replay(args.tree, args.reverse)
    actual = receipts.encode(result) + b"\n"
    if args.command == "verify" and actual != expected:
        raise ValueError("The original geometry projection differs from the ledger")
    if args.command == "record":
        cpmap_shards.atomic_write(args.ledger, actual.decode("ascii"))
    print(f"{EVIDENCE}: {len(result['cases'])} exact cases per layout, sha256 {sha256(actual).hexdigest()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
