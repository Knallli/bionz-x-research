#!/usr/bin/env python3
"""E0885: Unicorn object-buffer concrete replay and Capstone static disassembly for libmpr.so.

Selects the exact 27,141 remaining UNMAPPED M9R internal ``.ARM.exidx`` rows of
``libmpr.so`` (disjoint from E2745, E2751, E2753, and all named exports):

* **Pass 1 (Unicorn Object-Buffer Concrete Replay -> DECOMPILED 0.60):**
  Runs each row in a fresh-state Unicorn ARM/Thumb engine mapped from
  ``LinkedImage`` (``libmpr.so`` + full ``DT_NEEDED`` closure at ``RUN_BASE``),
  resetting any modified writable pages cleanly between runs. Provides 4 constructed
  RW object-buffer profiles (``r0..r3 -> 0x08000000..0x08030000``, 0/1-level/
  self-pointing scratch pages), ARM ``TPIDRURO = 0x08068000``, and Linux ARM
  ``__kuser_memory_barrier`` / ``__kuser_cmpxchg`` / ``__kuser_get_tls`` at
  ``0xFFFF0FA0..0xFFFF0FE0``. ZERO synthesized returns for ``libmpr.so`` code.
  Every row returning cleanly to sentinel with ``SP`` and ``r4-r11`` restored on
  at least 2 profiles is graded ``D`` (``DECOMPILED``).

* **Pass 2 (Capstone ``.ARM.exidx`` Static Disassembly -> LOCATED 0.25):**
  For every remaining row of the 27,141, disassembles its ``.ARM.exidx`` extent
  (``va..next_va``) in Capstone (Thumb-2, falling back to ARM if entry is ARM),
  recording exact byte size, decoded instruction count, ``BL``/PLT callees,
  return/branch status, and truncated ``body_sha256`` -> graded ``L`` (``LOCATED``).

Commands::

    python -m tools.research.libmpr_object_replay run TREE --db DB [--jobs N] [--limit N] [--out RECEIPT]
    python -m tools.research.libmpr_object_replay apply --db DB
    python -m tools.research.libmpr_object_replay verify --db DB
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
from pathlib import Path
import struct

try:  # imported as tools.research.libmpr_object_replay
    from tools.research import elf_leaf_specs as specs
    from tools.research import elf_linked_specs as linked
    from tools.research import thumb_leaf_replay as replay
except ImportError:  # imported with tools/research on sys.path
    import elf_leaf_specs as specs  # type: ignore
    import elf_linked_specs as linked  # type: ignore
    import thumb_leaf_replay as replay  # type: ignore

EVIDENCE = "E0885"
LIBRARY = "libmpr"
SHARD = "M9R"
EXPECTED_REMAINING = 27141
INDEX_NAME = "linked-internal-object-index.json"
PART_PREFIX = "linked-internal-object"
MAX_PART_BYTES = 1_400_000
RUN_BUDGET = 50_000
CLEAN_RUNS = 2

ARENA_LOW = 0x08000000
OBJ_SIZE = 0x10000
NUM_OBJS = 4
SCRATCH_LOW = 0x08040000
SCRATCH_SIZE = 0x10000
STACK_LOW = 0x08050000
STACK_SIZE = 0x10000
STACK_INIT = STACK_LOW + STACK_SIZE - 0x2000
TLS_LOW = 0x08068000
TLS_SIZE = 0x1000
KUSER_PAGE = 0xFFFF0000
SENTINEL = 0xF0000000

PROFILES = ("args-zero", "this-obj-zero", "obj-zero", "obj-self")

MARKERS = {
    "r4": 0x14141414, "r5": 0x15151515, "r6": 0x16161616, "r7": 0x17171717,
    "r8": 0x18181818, "r9": 0x19191919, "r10": 0x1A1A1A1A, "r11": 0x1B1B1B1B,
}

COLUMNS = (
    "va", "state", "size", "insns", "mode",
    "callees", "ret_status", "body_sha256", "outcomes",
)

# Pre-encoded ARMv7 Linux __kuser_* helpers (little-endian).
_KUSER_MB = struct.pack("<II", 0xF57FF05F, 0xE12FFF1E)  # dmb sy; bx lr
_KUSER_CMPXCHG = struct.pack(
    "<IIIIII",
    0xE5923000,  # ldr r3, [r2]
    0xE0433000,  # sub r3, r3, r0
    0xE3530000,  # cmp r3, #0
    0x05821000,  # streq r1, [r2]
    0xE2730000,  # rsbs r0, r3, #0
    0xE12FFF1E,  # bx lr
)
_KUSER_GET_TLS = struct.pack("<II", 0xEE1D0F70, 0xE12FFF1E)  # mrc p15, 0, r0, c13, c0, 3; bx lr


def select_remaining_m9r(map_dir: Path, database: Path) -> list[int]:
    """Return sorted VAs of the exact 27,141 remaining UNMAPPED M9R internal rows."""
    table = specs.function_rows(database)
    unnamed_m9r = {va for va, (name, dom) in table.items() if name is None and dom == SHARD}
    e2745 = {int(r["va"], 16) for r in specs.internal_rows_of(map_dir)}
    idx = json.loads((map_dir / specs.LINKED_INTERNAL_INDEX).read_text(encoding="utf-8"))
    e2751: set[int] = set()
    for part in idx["parts"]:
        for line in (map_dir / part["file"]).read_text(encoding="utf-8").splitlines():
            if line.strip():
                e2751.add(int(json.loads(line)[0], 16))
    e2753 = {
        int(json.loads(line)[0], 16)
        for line in (map_dir / specs.TAIL_WITNESS_LEDGER).read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    if (e2745 & e2751) or (e2745 & e2753) or (e2751 & e2753):
        raise SystemExit("existing internal ledgers are not disjoint")
    remaining = sorted(unnamed_m9r - e2745 - e2751 - e2753)
    if len(remaining) != EXPECTED_REMAINING:
        raise SystemExit(
            f"expected {EXPECTED_REMAINING} remaining UNMAPPED M9R rows, got {len(remaining)}"
        )
    return remaining


class ObjectMachine:
    """Fresh-state Unicorn ARM/Thumb engine for object-buffer concrete replay."""

    def __init__(self, image: linked.LinkedImage) -> None:
        import unicorn
        from unicorn import arm_const

        self.unicorn = unicorn
        self.arm = arm_const
        self.image = image
        uc = unicorn.Uc(unicorn.UC_ARCH_ARM, unicorn.UC_MODE_THUMB)

        perms: dict[int, int] = {}
        for region in image.regions:
            prot = unicorn.UC_PROT_READ
            if region.flags & specs.PF_W:
                prot |= unicorn.UC_PROT_WRITE
            if region.flags & specs.PF_X:
                prot |= unicorn.UC_PROT_EXEC
            for page in range(region.low >> 12, (region.high + 0xFFF) >> 12):
                perms[page] = perms.get(page, 0) | prot
        pages = sorted(perms)
        start = 0
        while start < len(pages):
            stop = start
            while (
                stop + 1 < len(pages)
                and pages[stop + 1] == pages[stop] + 1
                and perms[pages[stop + 1]] == perms[pages[start]]
            ):
                stop += 1
            uc.mem_map(pages[start] << 12, (stop - start + 1) << 12, perms[pages[start]])
            start = stop + 1
        for page in pages:
            uc.mem_write(page << 12, bytes(image.mem.get(page, bytes(4096))))

        # Constructed RW arena: 4 object buffers + 1-level scratch + stack + TLS.
        uc.mem_map(ARENA_LOW, NUM_OBJS * OBJ_SIZE + SCRATCH_SIZE + STACK_SIZE,
                   unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
        uc.mem_map(TLS_LOW, TLS_SIZE, unicorn.UC_PROT_READ | unicorn.UC_PROT_WRITE)
        uc.mem_map(SENTINEL, 0x1000, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
        uc.mem_map(KUSER_PAGE, 0x1000, unicorn.UC_PROT_READ | unicorn.UC_PROT_EXEC)
        uc.mem_write(KUSER_PAGE + 0x0FA0, _KUSER_MB)
        uc.mem_write(KUSER_PAGE + 0x0FC0, _KUSER_CMPXCHG)
        uc.mem_write(KUSER_PAGE + 0x0FE0, _KUSER_GET_TLS)

        # Enable VFP/NEON (CPACR cp10/cp11 + FPEXC.EN) and set TPIDRURO.
        uc.reg_write(
            arm_const.UC_ARM_REG_C1_C0_2,
            uc.reg_read(arm_const.UC_ARM_REG_C1_C0_2) | (0xF << 20),
        )
        uc.reg_write(arm_const.UC_ARM_REG_FPEXC, 0x40000000)
        uc.reg_write(arm_const.UC_ARM_REG_C13_C0_3, TLS_LOW)
        self.cpsr0 = (
            (uc.reg_read(arm_const.UC_ARM_REG_CPSR) & ~0xFF0FFC00 & ~replay.ITSTATE_MASK)
            | 0x20
        )
        self.uc = uc
        self.pages = set(pages)
        self.dirty: set[int] = set()
        self.stop_reason: str | None = None

        # Precompute profile blobs for fast mem_write.
        zero_objs = bytes(NUM_OBJS * OBJ_SIZE)
        ptr1_objs = struct.pack("<I", SCRATCH_LOW) * (NUM_OBJS * OBJ_SIZE // 4)
        self_objs = b"".join(
            struct.pack("<I", ARENA_LOW + 4 * i) for i in range(NUM_OBJS * OBJ_SIZE // 4)
        )
        self._blobs = {
            "args-zero": zero_objs,
            "this-obj-zero": zero_objs,
            "obj-zero": zero_objs,
            "obj-self": self_objs,
        }
        self._zero_scratch = bytes(SCRATCH_SIZE)
        self._zero_stack = bytes(STACK_SIZE)
        self._zero_tls = bytes(TLS_SIZE)
        self._stack_ptr_args = struct.pack("<I", SCRATCH_LOW) * 16
        self._stack_zero_args = bytes(64)

        uc.hook_add(unicorn.UC_HOOK_MEM_WRITE, self._on_write)
        uc.hook_add(unicorn.UC_HOOK_MEM_INVALID, self._on_invalid)
        uc.hook_add(unicorn.UC_HOOK_INTR, self._on_intr)

    def _clear_itstate(self) -> None:
        cpsr = self.uc.reg_read(self.arm.UC_ARM_REG_CPSR)
        if cpsr & replay.ITSTATE_MASK:
            self.uc.reg_write(self.arm.UC_ARM_REG_CPSR, cpsr & ~replay.ITSTATE_MASK)

    def _on_write(self, _uc, _access, address, size, _value, _user) -> None:
        self._clear_itstate()
        page = address >> 12
        if page in self.pages:
            self.dirty.add(page)
            end_page = (address + size - 1) >> 12
            if end_page != page and end_page in self.pages:
                self.dirty.add(end_page)

    def _on_invalid(self, _uc, _access, address, _size, _value, _user) -> bool:
        if linked.UNBOUND_BASE <= address < linked.UNBOUND_BASE + 0x10000:
            self.stop_reason = "U"
        else:
            self.stop_reason = "F"
        self.uc.emu_stop()
        return False

    def _on_intr(self, _uc, intno, _user) -> None:
        self.stop_reason = "S" if intno == 2 else "F"
        self.uc.emu_stop()

    def run_profile(self, va: int, profile: str, *, args: tuple[int, ...] | None = None,
                    stack_args: tuple[int, ...] = (),
                    saved_inputs: dict[str, int] | None = None) -> str:
        uc, arm = self.uc, self.arm
        uc.mem_write(ARENA_LOW, self._blobs[profile])
        uc.mem_write(SCRATCH_LOW, self._zero_scratch)
        uc.mem_write(STACK_LOW, self._zero_stack)
        uc.mem_write(TLS_LOW, self._zero_tls)

        if profile == "args-zero":
            regs = (0, 0, 0, 0)
            uc.mem_write(STACK_INIT, self._stack_zero_args)
        elif profile == "this-obj-zero":
            regs = (ARENA_LOW, 0, 0, 0)
            uc.mem_write(STACK_INIT, self._stack_zero_args)
        else:
            regs = (
                ARENA_LOW,
                ARENA_LOW + OBJ_SIZE,
                ARENA_LOW + 2 * OBJ_SIZE,
                ARENA_LOW + 3 * OBJ_SIZE,
            )
            uc.mem_write(STACK_INIT, self._stack_ptr_args)

        if args is not None:
            if len(args) > 4 or len(stack_args) > 16:
                raise ValueError("Explicit fixture arguments exceed the AAPCS input area")
            regs = args + (0,) * (4 - len(args))
            if stack_args:
                uc.mem_write(STACK_INIT, struct.pack(f"<{len(stack_args)}I", *stack_args))
        uc.reg_write(arm.UC_ARM_REG_R0, regs[0])
        uc.reg_write(arm.UC_ARM_REG_R1, regs[1])
        uc.reg_write(arm.UC_ARM_REG_R2, regs[2])
        uc.reg_write(arm.UC_ARM_REG_R3, regs[3])
        if saved_inputs and not MARKERS.keys() >= saved_inputs.keys():
            raise ValueError("Explicit live-in values must name callee-saved registers")
        saved = MARKERS | (saved_inputs or {})
        for name, value in saved.items():
            uc.reg_write(getattr(arm, f"UC_ARM_REG_{name.upper()}"), value)
        uc.reg_write(arm.UC_ARM_REG_R12, 0)
        uc.reg_write(arm.UC_ARM_REG_SP, STACK_INIT)
        uc.reg_write(arm.UC_ARM_REG_LR, SENTINEL | 1)
        uc.reg_write(arm.UC_ARM_REG_CPSR, self.cpsr0)
        uc.reg_write(arm.UC_ARM_REG_C13_C0_3, TLS_LOW)
        uc.reg_write(arm.UC_ARM_REG_FPSCR, 0)

        self.dirty.clear()
        self.stop_reason = None
        run_addr = self.image.target.base + va
        error = False
        try:
            uc.emu_start(run_addr | 1, SENTINEL, count=RUN_BUDGET)
        except self.unicorn.UcError:
            error = True

        pc = uc.reg_read(arm.UC_ARM_REG_PC)
        if pc == SENTINEL and self.stop_reason is None and not error:
            preserved = uc.reg_read(arm.UC_ARM_REG_SP) == STACK_INIT and all(
                uc.reg_read(getattr(arm, f"UC_ARM_REG_{name.upper()}")) == value
                for name, value in saved.items()
            )
            code = "R" if preserved else "V"
        elif self.stop_reason is not None:
            code = self.stop_reason
        elif error:
            code = "F"
        else:
            code = "B"

        for page in self.dirty:
            uc.mem_write(page << 12, bytes(self.image.mem.get(page, bytes(4096))))
        self.dirty.clear()
        return code


def disassemble_extent(image_base0: linked.LinkedImage, va: int, size: int,
                       thumb_md, arm_md) -> tuple[int, str, list[str], str, str]:
    """Pass 2: Capstone static disassembly of ``va..va+size`` (Thumb-2, fallback ARM)."""
    from capstone import arm as cs_arm

    raw = image_base0.read(va, size)
    body_sha16 = hashlib.sha256(raw).hexdigest()[:16]

    def _scan(md) -> tuple[list, int]:
        insns = list(md.disasm(raw, va))
        covered = sum(i.size for i in insns)
        return insns, covered

    insns, covered = _scan(thumb_md)
    mode = "T"
    if not insns or (covered < size and len(insns) <= 1 and size >= 4):
        arm_insns, arm_covered = _scan(arm_md)
        if arm_covered > covered:
            insns, covered, mode = arm_insns, arm_covered, "A"

    callees: list[str] = []
    seen_callees: set[str] = set()
    has_ret = False
    has_tail = False
    for ins in insns:
        name = ins.insn_name()
        if name in ("bl", "blx"):
            imm = next(
                (op.imm & 0xFFFFFFFF for op in ins.operands if op.type == cs_arm.ARM_OP_IMM),
                None,
            )
            if imm is not None:
                c = f"{imm:#010x}"
                if c not in seen_callees:
                    seen_callees.add(c)
                    callees.append(c)
        elif name == "bx" and ins.op_str.strip() == "lr":
            has_ret = True
        elif name == "pop" and "pc" in ins.op_str:
            has_ret = True
        elif name in ("ldm", "ldmia", "ldmfd") and "pc" in ins.op_str:
            has_ret = True
        elif name in ("b", "b.w"):
            imm = next(
                (op.imm & 0xFFFFFFFF for op in ins.operands if op.type == cs_arm.ARM_OP_IMM),
                None,
            )
            if imm is not None and not (va <= imm < va + size):
                has_tail = True

    if has_ret:
        ret_status = "ret"
    elif has_tail:
        ret_status = "tail"
    elif covered == size and insns:
        ret_status = "noreturn"
    else:
        ret_status = "partial"
    return len(insns), mode, callees, ret_status, body_sha16


_WORKER: dict = {}


def _init_worker(tree: str, database: str) -> None:
    from capstone import CS_ARCH_ARM, CS_MODE_ARM, CS_MODE_THUMB, Cs

    tree_path = Path(tree)
    base0_img = linked.LinkedImage(tree_path, linked.TARGETS[LIBRARY], target_base=0)
    run_img = linked.LinkedImage(tree_path, linked.TARGETS[LIBRARY], target_base=linked.RUN_BASE)
    index = specs.RowIndex(specs.LIBRARIES[LIBRARY], base0_img.target.data, Path(database))
    machine = ObjectMachine(run_img)
    thumb_md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    thumb_md.detail = True
    arm_md = Cs(CS_ARCH_ARM, CS_MODE_ARM)
    arm_md.detail = True
    _WORKER["base0"] = base0_img
    _WORKER["index"] = index
    _WORKER["machine"] = machine
    _WORKER["thumb_md"] = thumb_md
    _WORKER["arm_md"] = arm_md


def _process_batch(vas: list[int]) -> list[list]:
    base0 = _WORKER["base0"]
    index = _WORKER["index"]
    machine: ObjectMachine = _WORKER["machine"]
    thumb_md = _WORKER["thumb_md"]
    arm_md = _WORKER["arm_md"]
    out: list[list] = []
    for va in vas:
        size = index.extent(va)
        outcomes = "".join(machine.run_profile(va, prof) for prof in PROFILES)
        state = "D" if outcomes.count("R") >= CLEAN_RUNS else "L"
        insn_count, mode, callees, ret_status, body_sha16 = disassemble_extent(
            base0, va, size, thumb_md, arm_md
        )
        out.append([
            f"{va:#010x}",
            state,
            size,
            insn_count,
            mode,
            callees,
            ret_status,
            body_sha16,
            outcomes,
        ])
    return out


def write_ledger(map_dir: Path, rows: list[list], base0_img: linked.LinkedImage,
                 run_img: linked.LinkedImage) -> dict:
    """Write ``linked-internal-object-*.jsonl`` (< 1.5 MiB each) and index JSON."""
    for old in map_dir.glob(f"{PART_PREFIX}-*.jsonl"):
        old.unlink()

    parts: list[dict] = []
    chunk: list[bytes] = []
    chunk_rows: list[list] = []
    chunk_bytes = 0
    part_idx = 1

    def _flush() -> None:
        nonlocal chunk, chunk_rows, chunk_bytes, part_idx
        if not chunk:
            return
        name = f"{PART_PREFIX}-{part_idx:02d}.jsonl"
        payload = b"".join(chunk)
        (map_dir / name).write_bytes(payload)
        parts.append({
            "file": name,
            "shard": SHARD,
            "rows": len(chunk_rows),
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "first": chunk_rows[0][0],
            "last": chunk_rows[-1][0],
        })
        part_idx += 1
        chunk = []
        chunk_rows = []
        chunk_bytes = 0

    for row in rows:
        encoded = (json.dumps(row, separators=(",", ":")) + "\n").encode("utf-8")
        if chunk and chunk_bytes + len(encoded) > MAX_PART_BYTES:
            _flush()
        chunk.append(encoded)
        chunk_rows.append(row)
        chunk_bytes += len(encoded)
    _flush()

    n_d = sum(1 for r in rows if r[1] == "D")
    n_l = sum(1 for r in rows if r[1] == "L")
    index_doc = {
        "evidence": EVIDENCE,
        "library": LIBRARY,
        "shard": SHARD,
        "image_sha256": specs.LIBRARIES[LIBRARY].image_sha256,
        "linked_set_sha256": base0_img.set_sha256,
        "run_linked_set_sha256": run_img.set_sha256,
        "rows": len(rows),
        "totals": {"DECOMPILED": n_d, "LOCATED": n_l},
        "profiles": list(PROFILES),
        "columns": list(COLUMNS),
        "parts": parts,
    }
    index_bytes = (json.dumps(index_doc, indent=1) + "\n").encode("utf-8")
    index_path = map_dir / INDEX_NAME
    index_path.write_bytes(index_bytes)
    index_sha256 = hashlib.sha256(index_bytes).hexdigest()
    return {"index_sha256": index_sha256, "index": index_doc}


def run_all(tree: Path, database: Path, map_dir: Path, jobs: int = 4,
            limit: int | None = None, write: bool = True) -> dict:
    """Run Pass 1 + Pass 2 across the 27,141 remaining UNMAPPED M9R rows."""
    remaining = select_remaining_m9r(map_dir, database)
    if limit is not None:
        remaining = remaining[:limit]

    base0_img = linked.LinkedImage(tree, linked.TARGETS[LIBRARY], target_base=0)
    run_img = linked.LinkedImage(tree, linked.TARGETS[LIBRARY], target_base=linked.RUN_BASE)

    batch_size = max(1, (len(remaining) + jobs * 8 - 1) // (jobs * 8))
    batches = [remaining[i:i + batch_size] for i in range(0, len(remaining), batch_size)]

    rows: list[list] = []
    if jobs <= 1:
        _init_worker(str(tree), str(database))
        for b in batches:
            rows.extend(_process_batch(b))
    else:
        with ProcessPoolExecutor(
            max_workers=jobs,
            initializer=_init_worker,
            initargs=(str(tree), str(database)),
        ) as pool:
            for res in pool.map(_process_batch, batches):
                rows.extend(res)

    rows.sort(key=lambda r: int(r[0], 16))
    state_counts = Counter(r[1] for r in rows)
    mode_counts = Counter(r[4] for r in rows)
    ret_counts = Counter(r[6] for r in rows)

    summary: dict = {
        "evidence": EVIDENCE,
        "rows_processed": len(rows),
        "DECOMPILED": state_counts["D"],
        "LOCATED": state_counts["L"],
        "modes": dict(mode_counts),
        "ret_status": dict(ret_counts),
        "linked_set_sha256": base0_img.set_sha256,
        "run_linked_set_sha256": run_img.set_sha256,
    }
    if write and limit is None:
        written = write_ledger(map_dir, rows, base0_img, run_img)
        summary["index_sha256"] = written["index_sha256"]
        summary["parts"] = written["index"]["parts"]
    return summary


def read_ledger(map_dir: Path) -> tuple[dict, list[list]]:
    """Load and SHA-256-verify ``linked-internal-object-index.json`` and its parts."""
    specs.object_replay_rows(map_dir)
    index_doc = json.loads((map_dir / INDEX_NAME).read_text(encoding="utf-8"))
    rows: list[list] = []
    for part in index_doc["parts"]:
        for text in (map_dir / part["file"]).read_text(encoding="utf-8").splitlines():
            if text.strip():
                rows.append(json.loads(text))
    return index_doc, rows


def earlier_decompiled_overlays(map_dir: Path, historical: list[list]) -> dict[str, set[str]]:
    """Read the active pre-E9844 promotions without changing their evidence custody."""
    from tools.research import libmpr_m9r_arm_mode as arm_mode
    from tools.research import libmpr_m9r_guarded_tables as guarded_tables
    from tools.research import libmpr_m9r_vtable_entries as vtable_entries
    from tools.research import libmpr_m9r_entry_chains as entry_chains
    from tools.research import libmpr_m9r_pcode as bounded
    from tools.research import libmpr_m9r_pcode_continuation as continuation
    from tools.research import libmpr_m9r_unwind_entries as unwind_entries

    primary = bounded.graded_addresses(map_dir, historical)
    additional = continuation.graded_addresses(map_dir, historical, primary)
    unwind = unwind_entries.graded_addresses(map_dir, historical)
    chains = entry_chains.graded_addresses(map_dir, historical)
    alternate_mode = arm_mode.graded_addresses(map_dir, historical)
    tables = guarded_tables.graded_addresses(map_dir, historical)
    typed = vtable_entries.graded_addresses(map_dir, historical)
    overlays = {"E9651": primary, "E9807": additional, "E9823": unwind, "E9827": chains,
                "E9828": alternate_mode, "E9833": tables, "E9835": typed}
    if len(set().union(*overlays.values())) != sum(map(len, overlays.values())):
        raise ValueError("Two original M9R decompilation cohorts overlap")
    return overlays


def decompiled_overlay_count(map_dir: Path, historical: list[list],
                             later: dict[str, set[str]] | None = None) -> int:
    """Count identity-pinned promotions and ownership withdrawals against E0885."""
    from tools.research import libmpr_m9r_alternate_flow as alternate_flow
    from tools.research import libmpr_m9r_guarded_tables as tables
    from tools.research import libmpr_m9r_vtable_entries as typed

    earlier = earlier_decompiled_overlays(map_dir, historical)
    prior = set().union(*earlier.values())
    original_located = alternate_flow.pre_promotion_population(map_dir, historical, earlier)
    amendment = alternate_flow.read_update(map_dir, historical, earlier, original_located)
    available = original_located - amendment.promoted - amendment.owners
    later_count = 0
    if later:
        available -= (tables.withdrawn_addresses(map_dir, "E9827") | tables.withdrawn_addresses(map_dir, "E9828")
                      | typed.withdrawn_addresses(map_dir, "E9827"))
    for evidence, candidates in (later or {}).items():
        if evidence in earlier or evidence == alternate_flow.EVIDENCE or not candidates <= available:
            raise ValueError(f"{evidence}: M9R overlay overlaps an earlier grade or ownership audit")
        available -= candidates
        later_count += len(candidates)
    return len(prior) + amendment.net + later_count


def has_current_m9r_amendment(map_dir: Path, historical: list[list], functions: dict) -> bool:
    """Let earlier apply commands recognize a verified, already-amended shard."""
    from tools.research import libmpr_m9r_alternate_flow as alternate_flow
    from tools.research import libmpr_m9r_contracts as proofs

    if not alternate_flow.has_update(map_dir) or functions["unmapped"]:
        return False
    expected = sum(row[1] == "L" for row in historical) - decompiled_overlay_count(map_dir, historical)
    located = expected - proofs.promotion_counts(map_dir, historical)["L"]
    return (functions["located"] == located
            and functions["decompiled"] == functions["total"] - located - functions["spec_ready"])


def apply(map_dir: Path, database: Path) -> dict[str, dict]:
    """Count E0885 graded rows out of ``unmapped`` into ``decompiled`` / ``located``."""
    from tools.research import libmpr_m9r_contracts

    table = specs.function_rows(database)
    unnamed = Counter(domain for name, domain in table.values() if name is None)
    e2745 = Counter(record["shard"] for record in specs.internal_rows_of(map_dir))
    e2751 = specs.linked_internal_rows(map_dir)
    e2753 = specs.tail_witness_rows(map_dir)
    index_doc, rows = read_ledger(map_dir)
    n_d = sum(1 for r in rows if r[1] == "D")
    n_l = sum(1 for r in rows if r[1] == "L")
    if n_d + n_l != len(rows) or len(rows) != index_doc["rows"]:
        raise SystemExit("object replay ledger row count mismatch")
    before = unnamed[SHARD] - e2745[SHARD] - e2751[SHARD] - e2753[SHARD]
    if before != len(rows):
        raise SystemExit(f"{SHARD}: expected {before} remaining unmapped rows, ledger has {len(rows)}")
    shard_path = map_dir / "shards" / f"{SHARD}_residue.json"
    shard = json.loads(shard_path.read_text(encoding="utf-8"))
    block = shard["functions"]
    pcode_rows = decompiled_overlay_count(map_dir, rows)
    proven = libmpr_m9r_contracts.promotion_counts(map_dir, rows)
    if (block["unmapped"] == 0 and block["located"] >= n_l - pcode_rows - proven["L"]
            and block["decompiled"] >= n_d + pcode_rows - proven["D"]):
        return {SHARD: {"decompiled": 0, "located": 0}}
    if block["unmapped"] != before:
        raise SystemExit(f"{SHARD}: unmapped {block['unmapped']}, expected {before}")
    block["unmapped"] -= len(rows)
    block["decompiled"] += n_d
    block["located"] += n_l
    shard_path.write_text(json.dumps(shard, indent=2) + "\n", encoding="utf-8")
    return {SHARD: {"decompiled": n_d, "located": n_l}}


def verify(map_dir: Path, database: Path) -> dict:
    """Verify E0885 ledger hashes, ascending VAs, disjointness, and shard totals."""
    from tools.research import libmpr_m9r_contracts
    from tools.research import libmpr_xavc_record_callback as callback

    index_doc, rows = read_ledger(map_dir)
    vas = [int(r[0], 16) for r in rows]
    if vas != sorted(set(vas)):
        raise SystemExit("object replay VAs are not strictly ascending")
    expected = set(select_remaining_m9r(map_dir, database))
    if set(vas) != expected:
        raise SystemExit("object replay VAs do not match exact remaining UNMAPPED M9R set")
    for part in index_doc["parts"]:
        size = (map_dir / part["file"]).stat().st_size
        if size >= 2 * 1024 * 1024:
            raise SystemExit(f"{part['file']}: size {size} >= 2 MiB")
    shard_path = map_dir / "shards" / f"{SHARD}_residue.json"
    shard = json.loads(shard_path.read_text(encoding="utf-8"))
    if shard["functions"]["unmapped"] != 0:
        raise SystemExit(f"{SHARD}: unmapped {shard['functions']['unmapped']} != 0")
    pcode_rows = decompiled_overlay_count(map_dir, rows)
    proven = libmpr_m9r_contracts.promotion_counts(map_dir, rows)
    remaining = index_doc["totals"]["LOCATED"] - pcode_rows - proven["L"]
    if pcode_rows and shard["functions"]["located"] != remaining:
        raise SystemExit(f"{SHARD}: located count does not account for the bounded decompilation overlay")
    if (map_dir / callback.FUNCTION_GRADE).exists() and not callback.grade_is_applied(map_dir, rows, shard["functions"]):
        raise SystemExit(f"{SHARD}: counts do not account for the pinned E9843 callback grade")
    return {"rows": len(rows), "totals": index_doc["totals"]}


def verify_and_promote_tags(
    tree: Path,
    database: Path,
    map_dir: Path,
    promote: bool = True,
) -> dict:
    """Verify the 6 DECOMPILED Thumb-1 LDR tags and 102 LOCATED .rel.dyn tags."""
    import bisect
    import re
    import sqlite3
    from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

    try:
        from tools.research import libmpr_image as limg
    except ImportError:
        import libmpr_image as limg  # type: ignore

    img = linked.LinkedImage(tree, linked.TARGETS[LIBRARY], target_base=0)
    data = img.target.data
    row_index = specs.RowIndex(specs.LIBRARIES[LIBRARY], data, database)
    secs = limg.parse_sections(data)
    md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
    md.detail = True

    def sec_of(va: int) -> str:
        for s in secs.values():
            if s.addr <= va < s.addr + s.size:
                return s.name
        return "?"

    def func_of(va: int) -> str | None:
        pos = bisect.bisect_right(row_index.starts, va) - 1
        if pos >= 0:
            fva = row_index.starts[pos]
            if fva <= va < fva + row_index.extent(fva):
                return f"{fva:#010x}"
        return None

    rel_sec = secs[".rel.dyn"]
    rel_bytes = data[rel_sec.offset:rel_sec.offset + rel_sec.size]
    rel_targets: dict[int, list[int]] = {}
    for off in range(0, len(rel_bytes), 8):
        r_offset, r_info = struct.unpack_from("<II", rel_bytes, off)
        if (r_info & 0xFF) == specs.R_ARM_RELATIVE:
            val = struct.unpack_from("<I", img.read(r_offset, 4))[0]
            rel_targets.setdefault(val, []).append(r_offset)

    conn = sqlite3.connect(f"file:{Path(database).resolve()}?mode=ro", uri=True)
    strings = conn.execute("SELECT vaddr, text FROM strings").fetchall()
    conn.close()

    tag_re = re.compile(r"\[([A-Za-z0-9_.\-]+)\]")
    tag_vas: dict[str, list[tuple[int, str]]] = {}
    for sva, stext in strings:
        for m in tag_re.finditer(stext):
            tag_vas.setdefault(m.group(1), []).append((sva, stext))
    # Also index exact word occurrences for tags like nMarkingSetMaxCount where E0882
    # matched a non-bracketed log string in .rel.dyn alongside a bracketed one.
    str_by_token: dict[str, list[tuple[int, str]]] = {}
    for sva, stext in strings:
        if sva in rel_targets:
            for tok in re.findall(r"[A-Za-z0-9_.\-]+", stext):
                str_by_token.setdefault(tok, []).append((sva, stext))

    records: list[dict] = []
    promoted_ldr = 0
    promoted_rel = 0
    for shard_path in sorted((map_dir / "shards").glob("*.json")):
        shard = json.loads(shard_path.read_text(encoding="utf-8"))
        changed = False
        for t in shard.get("tags", []):
            if t["state"] == "SPEC_READY":
                continue
            ev = t["evidence"][0]
            tag_name = t["tag"]
            if ev.startswith("E0882:thumb-ldr@"):
                site = int(ev.split("@")[1], 16)
                ins = next(md.disasm(img.read(site, 2), site), None)
                if not ins or ins.insn_name() != "ldr":
                    raise SystemExit(f"{tag_name}: {ev} is not Thumb LDR")
                pool = ((site + 4) & ~3) + ins.operands[1].mem.disp
                ptr = struct.unpack_from("<I", img.read(pool, 4))[0]
                text = img.read(ptr, 512).split(b"\x00", 1)[0].decode("latin1", "replace")
                if f"[{tag_name}]" not in text:
                    raise SystemExit(f"{tag_name}: LDR target {ptr:#010x} lacks [{tag_name}]")
                records.append({
                    "tag": tag_name,
                    "shard": shard["domain"],
                    "kind": "thumb-ldr",
                    "site": f"{site:#010x}",
                    "pool": f"{pool:#010x}",
                    "func": func_of(site),
                    "string_va": f"{ptr:#010x}",
                })
                if promote:
                    t["state"] = "SPEC_READY"
                    if EVIDENCE not in t["evidence"]:
                        t["evidence"].append(EVIDENCE)
                    changed = True
                promoted_ldr += 1
            elif ev == "E0882:rel-relative":
                cands = tag_vas.get(tag_name, [])
                hits: list[dict] = []
                for sva, _stext in cands:
                    for slot in rel_targets.get(sva, []):
                        hits.append({
                            "r_offset": f"{slot:#010x}",
                            "section": sec_of(slot),
                            "func": func_of(slot),
                            "string_va": f"{sva:#010x}",
                        })
                if not hits:
                    for sva, _stext in str_by_token.get(tag_name, []):
                        for slot in rel_targets.get(sva, []):
                            hits.append({
                                "r_offset": f"{slot:#010x}",
                                "section": sec_of(slot),
                                "func": func_of(slot),
                                "string_va": f"{sva:#010x}",
                            })
                if not hits:
                    raise SystemExit(f"{tag_name}: no R_ARM_RELATIVE slot found")
                records.append({
                    "tag": tag_name,
                    "shard": shard["domain"],
                    "kind": "rel-relative",
                    "slots": hits[:8],
                    "slot_count": len(hits),
                })
                if promote:
                    t["state"] = "SPEC_READY"
                    if EVIDENCE not in t["evidence"]:
                        t["evidence"].append(EVIDENCE)
                    changed = True
                promoted_rel += 1
        if changed:
            shard_path.write_text(json.dumps(shard, indent=2) + "\n", encoding="utf-8")

    return {
        "promoted_ldr": promoted_ldr,
        "promoted_rel": promoted_rel,
        "total_promoted": promoted_ldr + promoted_rel,
        "records": records,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_run = sub.add_parser("run")
    p_run.add_argument("tree", type=Path)
    p_run.add_argument("--db", type=Path, required=True)
    p_run.add_argument("--map", type=Path, default=specs.LIBRARIES[LIBRARY].map_dir)
    p_run.add_argument("--jobs", type=int, default=4)
    p_run.add_argument("--limit", type=int, default=None)
    p_run.add_argument("--no-write", action="store_true")
    p_run.add_argument("--out", type=Path, default=None)
    for cmd in ("apply", "verify"):
        p = sub.add_parser(cmd)
        p.add_argument("--db", type=Path, required=True)
        p.add_argument("--map", type=Path, default=specs.LIBRARIES[LIBRARY].map_dir)
    p_tags = sub.add_parser("verify-tags")
    p_tags.add_argument("tree", type=Path)
    p_tags.add_argument("--db", type=Path, required=True)
    p_tags.add_argument("--map", type=Path, default=specs.LIBRARIES[LIBRARY].map_dir)
    p_tags.add_argument("--no-promote", action="store_true")
    p_tags.add_argument("--out", type=Path, default=None)

    args = parser.parse_args(argv)
    if args.command == "run":
        result = run_all(
            args.tree, args.db, args.map,
            jobs=args.jobs, limit=args.limit, write=not args.no_write,
        )
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(result, indent=2))
    elif args.command == "apply":
        print(json.dumps(apply(args.map, args.db), indent=2))
    elif args.command == "verify":
        print(json.dumps(verify(args.map, args.db), indent=2))
    elif args.command == "verify-tags":
        result = verify_and_promote_tags(
            args.tree, args.db, args.map, promote=not args.no_promote
        )
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in result.items() if k != "records"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
