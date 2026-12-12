"""Reproduce E9805's immutable-table export contracts."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import random
import re

from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB
from unicorn import UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_MEM_READ
from tools.research import elf_linked_specs as linked
from tools.research import elf_leaf_specs as specs
from tools.research import libmpr_image

MASK = 0xFFFFFFFF
INPUT_REGS = ("r0", "r1")
# This template implements an unsigned bounds check, a PC-relative table
# pointer load, one scaled word selection, and a distinct default word load.
NAMES = ("cmp", "push", "add", "itet", "ldrls", "ldrhi", "ldrls.w", "pop")


@dataclass(frozen=True)
class Selection:
    input_reg: str
    minimum: int
    count: int
    table_literal: int
    default_literal: int
    own_halfwords: tuple[int, ...]
    own_instruction_starts: tuple[int, ...]

    def addresses(self, image: linked.LinkedImage, key: int) -> tuple[int, ...]:
        index = (key - self.minimum) & MASK
        if index < self.count:
            return self.table_literal, image.word(self.table_literal) + 4 * index
        return (self.default_literal,)


def selection(image: linked.LinkedImage, row: dict) -> Selection | None:
    va = image.target.base + row["va"]
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    decoded = list(md.disasm(image.read(va, min(row["size"], 28)), va))
    if not decoded:
        return None
    minimum = 0
    code = decoded
    if decoded[0].mnemonic == "subs" and decoded[0].op_str == "r0, #1":
        code = decoded[1:]
        minimum = 1
    body = code[:len(NAMES)]
    if tuple(item.mnemonic for item in body) != NAMES:
        return None
    match = re.fullmatch(r"(r[01]), #([0-9xa-f]+)", body[0].op_str)
    if not match:
        return None
    reg, bound = match.groups()
    if minimum and reg != "r0":
        return None
    count = int(bound, 0) + 1
    if not count <= 256:
        return None
    if tuple(item.op_str for item in body[1:4]) != ("{r7, lr}", "r7, sp, #0", "ls"):
        return None
    if body[6].op_str != f"r0, [r3, {reg}, lsl #2]" or body[7].op_str != "{r7, pc}":
        return None

    literals = []
    for insn, dest in zip(body[4:6], ("r3", "r0"), strict=True):
        match = re.fullmatch(rf"{dest}, \[pc, #([0-9xa-f]+)\]", insn.op_str)
        if not match:
            return None
        literals.append(((insn.address + 4) & ~3) + int(match[1], 0))
    table, default = literals
    ro = libmpr_image.parse_sections(image.target.data)[".rodata"]
    ro_low = image.target.base + ro.addr
    ro_high = ro_low + ro.size
    table_place = image.word(table)
    record = image.places.get(table, {})
    if not (record.get("type") == linked.R_ARM_RELATIVE and record.get("applied")
            and ro_low <= table_place <= ro_high - 4 * count):
        return None
    end = body[-1].address + body[-1].size
    if image.relocated(va, end - va):
        raise ValueError(f"{row['va']:#x} contains relocated executable instructions")
    own = tuple(range(row["va"], end - image.target.base, 2))
    starts = tuple(item.address - image.target.base for item in decoded[:len(body) + minimum])
    return Selection(reg, minimum, count, table, default, own, starts)


class TableMachine(linked.Machine):
    def __init__(self, image: linked.LinkedImage) -> None:
        super().__init__(image)
        self.arguments = []
        self.accesses = []
        self.uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.on_data)

    def _prepare(self, _profile: str) -> list[int]:
        return self.arguments

    def on_data(self, uc, access, address, size, value, _user):
        self._clear_itstate()
        if access == UC_MEM_READ:
            value = int.from_bytes(uc.mem_read(address, size), "little")
        self.accesses.append(("R" if access == UC_MEM_READ else "W", address, size, value))

    def observe(self, row: dict, plan: Selection, key: int, sentinels: list[int],
                expected: int, sources: tuple[int, ...]) -> dict:
        self.accesses.clear()
        self.arguments = sentinels + [0] * 16
        self.arguments[INPUT_REGS.index(plan.input_reg)] = key
        entry = self.image.target.base + row["va"]
        run = self.run(entry, entry + row["size"], "table-domain")
        if run["outcome"] != "return":
            raise ValueError(
                f"VM stopped at {run['at']}: {run['outcome']} {run.get('detail')}"
            )
        actual = int(run["r0_r1"][0], 16)
        actual_r1 = int(run["r0_r1"][1], 16)
        actual_r2 = self.uc.reg_read(self.arm.UC_ARM_REG_R2)
        actual_r3 = self.uc.reg_read(self.arm.UC_ARM_REG_R3)
        expected_r3 = self.image.word(plan.table_literal) if len(sources) == 2 else self.arguments[3]
        if (actual != expected or actual_r1 != self.arguments[1]
                or actual_r2 != self.arguments[2] or actual_r3 != expected_r3):
            raise ValueError(f"result mismatch at {row['va']:#x} with {key:#x}: {actual:#x} != {expected:#x}")
        sp = linked.STACK_LOW + linked.STACK_SIZE - 0x1000
        stack_words = [(sp - 8, linked.MARKERS["r7"]), (sp - 4, linked.SENTINEL | 1)]
        wanted = ([("W", address, 4, value) for address, value in stack_words]
                  + [("R", address, 4, self.image.word(address)) for address in sources]
                  + [("R", address, 4, value) for address, value in stack_words])
        if self.accesses != wanted:
            raise ValueError(f"register/stack-only trace differs at {row['va']:#x} for {key:#x}")
        if run["instructions"] != len(run["own"]):
            raise ValueError(f"unexpected out-of-row instruction or back edge at {row['va']:#x}")
        return run


def table_manifest(image: linked.LinkedImage, final_words: list[int]) -> list[dict]:
    ro = libmpr_image.parse_sections(image.target.data)[".rodata"]
    low = image.target.base + ro.addr
    high = low + ro.size
    types = set()
    normalized = []
    for place in final_words:
        value = image.word(place)
        record = image.places.get(place)
        if record:
            pointed = image.region(value)
            if not (record.get("applied") and record.get("type") == linked.R_ARM_RELATIVE
                    and pointed and pointed.module == image.target.soname
                    and low <= value < high):
                raise ValueError(f"unrecognised pointer table cell {place:#x}")
            data = image.read(value, min(256, high - value))
            end = data.find(b"\0")
            if end < 0:
                raise ValueError(f"table target {value:#x} has no bounded terminator")
            digest = hashlib.sha256(data[:end + 1]).hexdigest()
            normalized.append({"string_va": value - image.target.base, "string_sha256": digest})
            types.add("string")
        else:
            if image.relocated(place, 4):
                raise ValueError(f"partially relocated integer {place:#x}")
            normalized.append({"value": value})
            types.add("integer")
    if len(types) != 1:
        raise ValueError("heterogeneous table cells")
    return normalized


def replay_table(machine: TableMachine, row: dict, *, reverse: bool = False,
                 negative_control: bool = False) -> dict:
    image = machine.image
    base = image.target.base
    plan = selection(image, row)
    if plan is None:
        raise ValueError(f"{row['va']:#x} no longer matches the complete table template")
    table = image.word(plan.table_literal)
    locations = [table + 4 * index for index in range(plan.count)] + [plan.default_literal]
    manifest = table_manifest(image, locations)

    rng = random.Random(row["va"])
    boundaries = {
        0, (plan.minimum - 1) & MASK, plan.minimum + plan.count,
        plan.minimum + plan.count + 1, 0x80000000, 0x7FFFFFFF, 0xFFFF, MASK,
    }
    keys = sorted(set(range(plan.minimum, plan.minimum + plan.count)) | boundaries
                  | {rng.getrandbits(32) for _ in range(16)})
    receipts = {}
    covered = set()
    for key in reversed(keys) if reverse else keys:
        sources = plan.addresses(image, key)
        expected = image.word(sources[-1])
        sentinels = [0x50000000 + (key & 0xFFFF), 0xFEDCBA98,
                     key ^ 0xA1234A55, key ^ 0x50123450]
        if negative_control:
            try:
                machine.observe(row, plan, key, sentinels, expected ^ 1, sources)
            except ValueError as error:
                if "result mismatch" not in str(error):
                    raise
            else:
                raise ValueError("incorrect independent oracle did not fail")
            negative_control = False
        run = machine.observe(row, plan, key, sentinels, expected, sources)
        covered.update(pc - base for pc in run["own"])
        index = (key - plan.minimum) & MASK
        receipts[str(key)] = [run["trace_sha256"], min(index, plan.count)]

    if covered != set(plan.own_instruction_starts):
        raise ValueError(f"coverage differs from the decoded body at {row['va']:#x}")
    return {
        "contract": {
            "input": plan.input_reg,
            "first_key": plan.minimum,
            "legal_key_count": plan.count,
            "in_range_rule": "r0 = immutable table[key - first_key]",
            "out_of_range_rule": "r0 = default",
            "table_pointer_literal_va": plan.table_literal - base,
            "table_va": table - base,
            "default_literal_va": plan.default_literal - base,
            "table_and_default": manifest,
        },
        "own_halfwords": list(plan.own_halfwords),
        "code_coverage": sorted(covered),
        "body_sha256": hashlib.sha256(
            image.read(base + row["va"], 2 * len(plan.own_halfwords))
        ).hexdigest(),
        "run": {
            "count": len(keys),
            "vector_sha256": hashlib.sha256(
                json.dumps(receipts, sort_keys=True).encode()
            ).hexdigest(),
            "linked_set_sha256": image.set_sha256,
        },
    }
