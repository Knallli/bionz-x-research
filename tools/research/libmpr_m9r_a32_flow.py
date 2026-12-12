"""Conservative alternate-mode control for exact Thumb unwind frame candidates."""
from __future__ import annotations

from bisect import bisect_right
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import struct

from capstone import CsError

from tools.research import elf_leaf_specs as specs
from tools.research import elf_linked_specs as linked
from tools.research import elf_tag_xrefs as xref
from tools.research import libmpr_m9r_alternate_flow as evidence
from tools.research import libmpr_m9r_arm_mode as arm_mode
from tools.research import libmpr_m9r_entry_chains as direct
from tools.research import libmpr_m9r_pcode as bounded
from tools.research import libmpr_object_replay as history
from tools.research import libmpr_process_scope as scope

ARM_WORD_LIMIT = 128
ARM_STATE_LIMIT = 2_048
OFFINDEX_SHA = {
    "E9833": "e79719f750654a31f768af7f6896c601be678376053883b0783624e89dc886f7",
    "E9835": "a769ef249696749c1d789f245d02923e0cba06c60130ad793d358accc696f11e",
}


class ModeRefusal(ValueError):
    """The alternate instruction mode was not ruled out."""


class Alternate:
    """Over-approximate reachable A32 states until every path reaches an invalid word."""

    def __init__(self, original):
        self.control = arm_mode.ArmPrefix(original)
        self.image = original
        arm = self.control.encodings
        names = (
            "ADC", "ADD", "AND", "ASR", "BIC", "CLZ", "CMN", "CMP", "EOR", "LSL", "LSR", "MLA", "MLS",
            "MOV", "MOVT", "MOVW", "MUL", "MVN", "NOP", "ORR", "ROR", "RRX", "RSB", "RSC", "SBC",
            "SBFX", "SMULL", "SUB", "SXTAB", "SXTAH", "SXTB", "SXTH", "TEQ", "TST", "UBFX", "UMLAL",
            "UMULL", "UXTAB", "UXTAH", "UXTB", "UXTH",
            "LDM", "LDMDA", "LDMDB", "LDMIB", "LDR", "LDRB", "LDRBT", "LDRD", "LDRH", "LDRSB", "LDRSH",
            "LDRT", "POP", "PUSH", "STM", "STMDA", "STMDB", "STMIB", "STR", "STRB", "STRBT", "STRD", "STRH", "STRT",
        )
        self.operations = {getattr(arm, 'ARM_INS_' + name) for name in names}
        self.multiple = {getattr(arm, 'ARM_INS_' + name) for name in (
            'LDM','LDMDA','LDMDB','LDMIB','POP','PUSH','STM','STMDA','STMDB','STMIB')}
        self.multiple_loads = {getattr(arm, 'ARM_INS_' + name) for name in ('LDM','LDMDA','LDMDB','LDMIB','POP')}
        self.single_stores = {getattr(arm, 'ARM_INS_' + name) for name in ('STR','STRB','STRBT','STRD','STRH','STRT')}
        self.comparisons = {arm.ARM_INS_CMN,arm.ARM_INS_CMP,arm.ARM_INS_TEQ,arm.ARM_INS_TST}

    @lru_cache(maxsize=32_768)
    def instruction(self, pc):
        if any(place in self.image.relocs for place in range(pc-3,pc+4)):
            return 15, 'relocated-alternate-word', 0
        raw = self.image.read(pc, 4)
        word, = struct.unpack('<I', raw)
        condition = word >> 28
        insn = next(self.control.decoder.disasm(raw, pc, count=1), None)
        if insn is None:
            return condition, 'invalid', 0
        arm = self.control.encodings
        if insn.id == arm.ARM_INS_B and condition != 15 and (word >> 24) & 0xF == 0xA:
            offset = word & 0xFFFFFF
            offset = offset - 0x1000000 if offset & 0x800000 else offset
            target = (pc + 8 + 4 * offset) & 0xFFFFFFFF
            if len(insn.operands) == 1 and insn.operands[0].type == arm.ARM_OP_IMM and insn.operands[0].imm & 0xFFFFFFFF == target:
                return condition, 'branch', target
        if condition == 15 or insn.id not in self.operations or getattr(insn, 'usermode', False):
            return condition, 'outside-operation-set', 0
        try:
            _reads, writes = insn.regs_access()
        except CsError:
            return condition, 'unknown-register-effects', 0
        first = insn.operands[0] if insn.operands else None
        pc_first = first is not None and first.type == arm.ARM_OP_REG and first.reg == arm.ARM_REG_PC
        if (arm.ARM_REG_PC in writes or arm.ARM_REG_SPSR in writes
                or pc_first and insn.id not in self.comparisons and insn.id not in self.single_stores
                or insn.id in self.multiple_loads and word & 0x8000
                or insn.id in self.multiple and word >> 16 & 15 == 15):
            return condition, 'opaque-control', 0
        raw_data_s = word & 0x0C100000 == 0x00100000
        if insn.update_flags or arm.ARM_REG_CPSR in writes or raw_data_s or insn.id in self.comparisons:
            return condition, 'unknown-nzcv', pc + 4
        return condition, 'fall', pc + 4

    def no_normal_path(self, start, end):
        pending = set()
        complete = set()
        invalid = set()
        integer = set()
        writes_flags = set()
        branches = set()
        conditional_skips = set()

        def visit(pc, flags):
            state = pc, flags
            if state in complete:
                return
            if not start <= pc <= end - 4:
                raise ModeRefusal('path-exits-indexed-extent')
            if pc >= start + 4 * ARM_WORD_LIMIT or len(pending) + len(complete) >= ARM_STATE_LIMIT:
                raise ModeRefusal('alternate-budget')
            if state in pending:
                raise ModeRefusal('alternate-cycle')
            pending.add(state)
            condition, kind, operand = self.instruction(pc)
            if not arm_mode.condition_passes(condition, flags):
                conditional_skips.add(pc)
                visit(pc + 4, flags)
            elif kind == 'invalid':
                if not self.control.refuses(pc, flags):
                    raise ModeRefusal('alternate-decoder-disagrees')
                invalid.add(state)
            elif kind == 'fall':
                integer.add(pc)
                visit(pc + 4, flags)
            elif kind == 'unknown-nzcv':
                writes_flags.add(pc)
                for possible_flags in range(16):
                    visit(pc + 4, possible_flags)
            elif kind == 'branch':
                branches.add((pc, operand))
                visit(operand, flags)
            else:
                raise ModeRefusal(kind)
            pending.remove(state)
            complete.add(state)

        for flags in range(16):
            visit(start, flags)
        return {'invalid':sorted(invalid), 'visited':len(complete), 'fallthrough':sorted(integer),
                'flag_writes':sorted(writes_flags), 'branches':sorted(branches), 'skips':sorted(conditional_skips)}


def known_entries(e9833: Path, e9835: Path) -> set[int]:
    extras = set()
    for source, path in (("E9833", e9833), ("E9835", e9835)):
        raw = evidence.pin(path, OFFINDEX_SHA[source])
        extras.update(row["interior_entry"] for row in map(json.loads, raw.splitlines()))
    return extras


def mode_census(original, image, index, remaining, offindex):
    alternate = Alternate(image)
    ownership = set()
    for entry in offindex:
        owner = index.starts[bisect_right(index.starts, entry) - 1]
        if owner < entry < owner + index.extent(owner):
            ownership.add(owner)
    counts = Counter()
    results = []
    for va, thumb in arm_mode.thumb_frames(image, remaining):
        counts["exact-thumb-frame"] += 1
        if va in ownership:
            counts["prior-interior-entry"] += 1
            continue
        end = va + index.extent(va)
        try:
            witness = alternate.no_normal_path(va, end)
        except ModeRefusal as stop:
            counts[f"alternate-{stop}"] += 1
            continue
        counts["alternate-all-invalid"] += 1
        try:
            raw = linked.decode_row(original, va, end)
        except linked.leaf.Reject as stop:
            counts[stop.reason] += 1
            continue
        body = b"".join(image.read(pc, size) for pc, size in sorted(raw["insns"].items()))
        raw.update(va=va, size=end - va, witness=["exact-thumb-frame-a32-may-flow", thumb, witness],
                   body_sha256=bounded.sha256(body))
        results.append(raw)
        counts["complete-original"] += 1
    return counts, results


def follow(decoder, index, roots, old_offindex, partition=None):
    known = dict(roots)
    pending = set(roots)
    fixed = set(partition or ())
    while pending:
        bounds = partition or sorted({*index.starts, *known, *old_offindex, index.text_high})
        incoming = {}
        for start in sorted(pending):
            if len(decoder._cache) > 1024:
                decoder._cache.clear()
            end = bounds[bisect_right(bounds, start)]
            for dest, site, kind in direct.source_edges(decoder, start, end):
                if not index.text_low <= dest < index.text_high or dest & 1 or dest in known or dest in old_offindex:
                    continue
                if partition is not None and dest not in fixed:
                    continue
                if any(place in decoder.image.relocs for place in range(site - 3, site + 4)):
                    continue
                incoming.setdefault(dest, [kind, start, site])
        known.update(incoming)
        pending = set(incoming)
    return known


def direct_census(original, image, index, remaining, offindex, mode_cfg, mode_pcode):
    _, _, cfg_sha, pcode_sha, count = evidence.RECEIPTS["alternate"]
    evidence.pin(mode_pcode, pcode_sha)
    _, accepted = bounded.records(mode_cfg, mode_pcode, cfg_sha)
    if len(accepted) != count:
        raise ValueError("The complete alternate-mode source roots differ")
    roots = {int(row[0], 16): ["ehabi-alternate-proof", row[1], row[2]] for row in accepted}
    decoder = xref.FlowDecoder(image)
    discovered = follow(decoder, index, roots, offindex)
    partition = sorted({*index.starts, *discovered, *offindex, index.text_high})
    complete = follow(decoder, index, roots, offindex, partition)

    def ancestry(address):
        path = []
        while address not in roots:
            kind, caller, site = complete[address]
            path.append([address, kind, caller, site])
            address = caller
        return [[address, *roots[address]], *reversed(path)]

    counts = Counter({"exact-roots": len(roots), "entries-total": len(complete)})
    interior = []
    for address in sorted(complete.keys() - index.rows.keys()):
        owner = index.starts[bisect_right(index.starts, address) - 1]
        end = owner + index.extent(owner)
        if not owner < address < end:
            continue
        interior.append({"owner": owner, "end": end, "interior_entry": address, "ancestry": ancestry(address)})
        counts["new-interior-entry"] += 1
        if owner in roots:
            counts["newly-split-root"] += 1
        elif owner not in remaining:
            counts["prior-grade-audit"] += 1
    split = {row["owner"] for row in interior}
    rejected = {}
    results = []
    for address in sorted(remaining.intersection(complete).difference(roots)):
        proof = ancestry(address)
        if proof[0][0] in split:
            rejected[address] = "split-proof-root"
            continue
        extent = index.extent(address)
        end = address + extent
        if partition[bisect_right(partition, address)] != end:
            rejected[address] = "split-extent"
            continue
        try:
            raw = linked.decode_row(original, address, end)
        except linked.leaf.Reject as stop:
            rejected[address] = stop.reason
            continue
        body = b"".join(image.read(pc, size) for pc, size in sorted(raw["insns"].items()))
        raw.update(va=address, size=extent, witness=proof, body_sha256=bounded.sha256(body))
        results.append(raw)
    counts.update(rejected.values())
    counts["complete-original"] = len(results)
    return results, {"counts": counts, "ownership": interior, "rejected": rejected}


def arguments(actions) -> None:
    for name in ("census", "direct-census"):
        scan = actions.add_parser(name)
        scan.add_argument("--tree", type=Path, default=scope.DEV)
        scan.add_argument("--db", type=Path, default=direct.DATABASE)
        scan.add_argument("--e9833-offindex", type=Path, required=True)
        scan.add_argument("--e9835-offindex", type=Path, required=True)
        scan.add_argument("--cfg-out", type=Path, required=True)
        if name == "direct-census":
            scan.add_argument("--alternate-cfg", type=Path, required=True)
            scan.add_argument("--alternate-pcode", type=Path, required=True)
            scan.add_argument("--ancestry-out", type=Path, required=True)


def run(args) -> None:
    original = linked.LinkedImage(args.tree, linked.TARGETS["libmpr"])
    if original.target.sha256 != bounded.IMAGE_SHA256:
        raise ValueError("The original libmpr image identity differs")
    image = xref.Image(original.target.data)
    index = specs.RowIndex(direct.LIBRARY, original.target.data, args.db)
    _, historical = history.read_ledger(bounded.MAP)
    earlier = history.earlier_decompiled_overlays(bounded.MAP, historical)
    remaining = {int(address, 16) for address in evidence.pre_promotion_population(bounded.MAP, historical, earlier)}
    if bounded.sha256(bounded.line(sorted(remaining)).encode()) != evidence.POPULATION_SHA:
        raise ValueError("The original E9844 holdout population differs")
    offindex = known_entries(args.e9833_offindex, args.e9835_offindex)
    if args.action == "census":
        counts, results = mode_census(original, image, index, remaining, offindex)
        expected = evidence.RECEIPTS["alternate"][2]
        ancestry = None
    else:
        results, ancestry = direct_census(original, image, index, remaining, offindex,
                                         args.alternate_cfg, args.alternate_pcode)
        counts = ancestry["counts"]
        expected = evidence.RECEIPTS["direct"][2]
    cfg = "".join(map(bounded.line, results)).encode()
    if bounded.sha256(cfg) != expected:
        raise ValueError("The original CFG differs from the E9844 evidence")
    if ancestry is not None:
        ancestry_raw = bounded.line(ancestry).encode()
        if bounded.sha256(ancestry_raw) != evidence.ANCESTRY_SHA:
            raise ValueError("The original direct ancestry differs from the E9844 evidence")
        if args.ancestry_out.exists():
            raise FileExistsError(args.ancestry_out)
    with args.cfg_out.open("xb") as stream:
        stream.write(cfg)
    if ancestry is not None:
        with args.ancestry_out.open("xb") as stream:
            stream.write(ancestry_raw)
    print(bounded.line(counts), end="")
