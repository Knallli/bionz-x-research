"""Verify original diagnostic configuration commands and complete byte side effects."""
from __future__ import annotations

from dataclasses import replace
from hashlib import sha256
import json

from tools.research import libmpr_object_family_contracts as monitor

DISABLE = 0x884158
ILLEGAL = 0x884080
COMMANDS = {
    0x883DC0: (140, 0xCEF344, 0xB32E73, 0xB32E99, 0xB32E99),
    0x883E4C: (140, 0xCEF2F0, 0xB32EB4, 0xB32ED6, 0xB32ED6),
    0x883ED8: (140, 0xCEF2DC, 0xB32EF3, 0xB32F17, 0xB32F17),
    0x883F64: (140, 0xCEF2DD, 0xB32F2C, 0xB32EDF, 0xB32EDF),
    0x883FF0: (144, 0xCEF308, 0xB32F4F, 0xB32F74, 0xB32F83),
    ILLEGAL: (216, 0xCEF2D4, 0xB32FCF, 0xB33027, 0xB3303C),
    DISABLE: (144, 0xCEF360, 0xB33052, 0xB3307C, 0xB3308C),
    0x8841E8: (144, 0xCEF310, 0xB330A2, 0xB330CC, 0xB330DC),
}
ENABLE_TEXT, DISABLE_TEXT = 0x9A3E87, 0xA117E5
ON_LABEL, OFF_LABEL = 0xB41DAA, 0xA32413


def examples(machine, va):
    enable = machine.rom_text(ENABLE_TEXT)
    disable = machine.rom_text(DISABLE_TEXT)
    basic = ((0, b"ARG", None), (1, enable, None), (0xFFFFFFFF, disable, None),
            (0x80000000, enable, None), (2, enable, 1), (2, enable.swapcase(), 1),
            (2, disable, 0), (2, disable.swapcase(), 0), (3, enable, 1),
            (0x7FFFFFFF, disable, 0), (2, b"", -1), (2, enable + b"!", -1),
            (2, disable[1:], -1), (2, b" unrelated", -1))
    if va == ILLEGAL:
        return basic + ((2, machine.rom_text(0xB32F93), 2), (3, machine.rom_text(0xB32FB2), 3))
    return basic


def verify_command(machine, va, reverse):
    size, slot, invalid, accepted, usage = COMMANDS[va]
    cfg = machine.decoder.decode(va, va + size, True)
    if not cfg.insns or {ins.operands[0][1] for ins in cfg.insns.values() if ins.mnemonic == "bl"} != {0x725E7A, 0x874968, 0x7CB218}:
        raise ValueError(f"{va:#x}: original command or exact direct calls differ")
    machine.bounds = (machine.base + va, machine.base + va + size)
    machine.own.clear()
    address = machine.base + slot
    original_field = bytes(machine.image.read(address, 1))
    cases = examples(machine, va)
    results = []
    for enabled in ((1, 0) if reverse else (0, 1)):
        machine.gate("monitor", enabled)
        for before in ((1, 0) if reverse else (0, 1)):
            for number, (argc, name, mode) in enumerate(reversed(cases) if reverse else cases):
                machine.fixture(address, bytes((before,)))
                machine.argv(name)
                next_flag = before if mode in (None, -1) else int(mode == 1)
                status = int(mode != -1)
                leading = usage if mode is None else invalid if mode == -1 else accepted
                report = b""
                if enabled:
                    prefixed = b"[" + machine.rom_text(monitor.MONITOR_TAG) + b"]"
                    report = prefixed + machine.rom_text(leading)
                    if mode in (2, 3):
                        query_literal = 0xB32F98 if mode == 2 else 0xB32FB6
                        report = prefixed + machine.rom_text(query_literal) + b"\r\n" + report
                    if status:
                        report += machine.rom_text(ON_LABEL if next_flag else OFF_LABEL)
                    else:
                        report += b"\r\n"
                        if va == ILLEGAL:
                            report += prefixed + machine.rom_text(0xB32FFA) + b"\r\n"
                interval = bytes(machine.uc.mem_read(address - 1, 3))
                saved = interval[:1] + bytes((next_flag,)) + interval[2:]
                key = f"monitor={enabled}/flag={before}/argc={argc}/mode={mode}"
                command = monitor.Case(key, (argc, monitor.ARGV), (), ((address - 1, saved),), report, status)
                position = (monitor.diag.CAPACITY - 9) if (argc & 1) else 13
                if number == 0:
                    try:
                        machine.verify_case(va, replace(command, returned=status ^ 1), position)
                    except monitor.OracleMismatch:
                        pass
                    else:
                        raise ValueError("An incorrect independent command status passed")
                observed = machine.verify_case(va, command, position)
                results.append([enabled, before, argc, sha256(name).hexdigest(), *observed[1:]])
    if machine.own != set(cfg.insns):
        raise ValueError(f"{va:#x}: owned original instruction set differs")
    machine.fixture(address, original_field)
    return {"va": va, "flag_slot": slot, "cases": len(results), "owned_instructions": len(machine.own),
            "results_sha256": sha256(json.dumps(sorted(results)).encode()).hexdigest()}
