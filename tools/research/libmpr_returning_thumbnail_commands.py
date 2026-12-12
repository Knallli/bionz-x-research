"""Verify native thumbnail command count, decimal parsing, and exact global output bounds."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json

from tools.research import libmpr_object_family_contracts as monitor

COUNT_TIME = 0x883674
REGION_ID = 0x8836CC
COMMANDS = {COUNT_TIME: (88, 0xCF05E0, 13, 0xB328BF), REGION_ID: (64, 0xCF0914, 1, 0xB32917)}
SAMPLES = (b"0", b"1", b"17suffix", b"99999", b"01", b"", b"-29", b"+999", b"4294967296", b"4294967295",
           b"4294967297", b" \t19", b"01204", b"x297", b"100")


def scenarios():
    for argc in (*range(18), 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF):
        for offset in range(0, len(SAMPLES), 2):
            yield argc, SAMPLES[offset:] + SAMPLES[:offset]


def replay(machine, va, reverse):
    size, symbol, words, usage = COMMANDS[va]
    original = machine.decoder.decode(va, va + size, True)
    if not original.insns or {ins.operands[0][1] for ins in original.insns.values() if ins.mnemonic == "bl"} != {0x725F3A, 0x874968}:
        raise ValueError(f"{va:#x}: unexpected original calls")
    machine.bounds = (machine.base + va, machine.base + va + size)
    found = []
    machine.own.clear()
    cases = list(scenarios())
    target = machine.base + symbol
    input_addrs = tuple(monitor.ARG_ONE + i * 0x18 for i in range(len(SAMPLES)))
    machine.uc.mem_write(monitor.ARGV, monitor.diag.packed(input_addrs[0], *input_addrs, 0))
    for enabled in ((1, 0) if reverse else (0, 1)):
        machine.gate("monitor", enabled)
        for number, (argc, inputs) in enumerate(reversed(cases) if reverse else cases):
            for pointer, text in zip(input_addrs, inputs, strict=True):
                machine.uc.mem_write(pointer, text + b"\x00")
            start = list(range(0x1616A5, 0x1616A5 + words + 2))
            option = ((argc - 2) & 0xFFFFFFFF) <= 12
            data = list(start)
            if option:
                count = min(argc - 1, words)
                data[1:1 + count] = [monitor.number(text, 10) for text in inputs[:count]]
            before = monitor.diag.packed(*start)
            changed = monitor.diag.packed(*data)
            machine.fixture(target - 4, before)
            report = b""
            if enabled and not option:
                prefix = b"[" + machine.rom_text(monitor.MONITOR_TAG) + b"]"
                report = b"".join(prefix + machine.rom_text(label) + b"\r\n" for label in (usage, 0xB328F9))
            case = monitor.Case("numeric-argv", (argc, monitor.ARGV), (), ((target - 4, changed),), report, int(option))
            position = (monitor.diag.CAPACITY - 5) if argc & 1 else 19
            if number == 0:
                try:
                    machine.verify_case(va, replace(case, returned=int(not option)), position)
                except monitor.OracleMismatch:
                    pass
                else:
                    raise ValueError("An incorrect independent numeric command return passed")
            observed = machine.verify_case(va, case, position)
            found.append([enabled, argc, sha256(repr(inputs).encode()).hexdigest(), *observed[1:]])
    if machine.own != set(original.insns):
        raise ValueError(f"{va:#x}: original instruction coverage differs")
    return {"va": va, "cases": len(found), "owned_instructions": len(machine.own),
            "results_sha256": sha256(json.dumps(sorted(found)).encode()).hexdigest()}
