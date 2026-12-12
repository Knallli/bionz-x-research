#!/usr/bin/env python3
"""Replay the stock AviMMgr, WFS path projection, and missing accessor boundaries."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from struct import pack

from tools.research import libmpr_avc_entry_producer as producer
from tools.research import libmpr_mp4_writers as w
from tools.research import libmpr_object_replay as ob
from tools.research import libmpr_process_scope as scope
from tools.research import libmpr_xavc_manager_contracts as native

EVIDENCE = "E9857"
LEDGER = scope.MAP / "wfs-accessor-boundary.json"
LEDGER_SHA256 = "aa409df05c27163b0ae727e2f08652c01c31809ea09cff90a2445e2e29711610"
DATABASE = scope.ROOT / "artifacts/analysis/libmpr-map/libmpr_map.sqlite"
WFS_VTABLE = 0xB14C88
DFS_VTABLE = 0xB12708
AVI_VTABLE = 0xAF3708
WFS_CTOR = 0x7CA174
WFS_SETTER = 0x7CA002
BASES = (0x02000000, 0x06000000)
PATH_SELECTOR = 0x7C77E4
ALLOW_PREFIX = 0xB14E20
PATH_SIZE = 0x200
SOURCE = b"ms:/fixture"
FILENAME = b"sample.dat"
DESCRIPTOR = 0x49E080
DESCRIPTOR_SIZE = 56
DESCRIPTOR_SHA256 = "fc2646021e3067c72c0d8a706a8cf298294337b835626ede39c5777fc1f1f03f"
DESCRIPTOR_WITNESS = "bl 0x0049e0c6"
DESCRIPTOR_SITES = 24


class Machine(native.Machine):
    """Observe the original failed load and stop without supplying an interface."""
    def _on_invalid(self, cpu, access, addr, size, value, user):
        self.fault = (self.reg("pc") - self.base, addr, size, access)
        return super()._on_invalid(cpu, access, addr, size, value, user)

    def reg(self, name):
        return self.uc.reg_read(getattr(self.arm, "UC_ARM_REG_" + name.upper()))

    def bounded(self, start, args, stack=(), *, saved=None, stop=None, invalid_read=None):
        w.require((stop is None) != (invalid_read is None), "Declare one terminal condition")
        self.trace.clear()
        self.stop_reason = None
        self.fault = None
        for index, value in enumerate(args + (0,) * (4 - len(args))):
            self.uc.reg_write(getattr(self.arm, f"UC_ARM_REG_R{index}"), value)
        for name, value in (ob.MARKERS | (saved or {})).items():
            self.uc.reg_write(getattr(self.arm, "UC_ARM_REG_" + name.upper()), value)
        self.put(ob.STACK_INIT, *(stack + (0,) * (8 - len(stack))))
        self.uc.reg_write(self.arm.UC_ARM_REG_SP, ob.STACK_INIT)
        self.uc.reg_write(self.arm.UC_ARM_REG_LR, ob.SENTINEL | 1)
        self.uc.reg_write(self.arm.UC_ARM_REG_CPSR, self.cpsr0)
        terminal = self.base + stop if stop is not None else ob.SENTINEL
        try:
            self.uc.emu_start((self.base + start) | 1, terminal, count=90000)
        except self.unicorn.UcError as error:
            if invalid_read is None or error.errno != self.unicorn.UC_ERR_READ_UNMAPPED:
                raise
        if invalid_read is None:
            w.require(self.stop_reason is None and self.fault is None and self.reg("pc") == terminal,
                      "The original instruction cut did not reach its declared terminal PC")
            return {"entry_rva": start, "stop_rva": stop, "last_instruction_rva": self.trace[-1]}
        fault_pc, addr = invalid_read
        w.require(self.stop_reason == "F" and self.trace[-1] == fault_pc
                  and self.reg("pc") == self.base + fault_pc
                  and self.fault == (fault_pc, addr, 4, self.unicorn.UC_MEM_READ_UNMAPPED),
                  "The original callback slot load did not stop at the exact missing data address")
        return {"entry_rva": start, "stop_rva": fault_pc, "attempted_address": addr, "access_width": 4}


def verify_trace(m, entries, absent=()):
    w.require(all(m.trace.count(entry) == count for entry, count in entries.items())
              and not set(absent).intersection(m.trace), "Unexpected original instruction path")
    return {"instructions": len(m.trace), "trace_sha256": sha256(pack(f"<{len(m.trace)}I", *m.trace)).hexdigest()}


def guest_data(m, data):
    pointer = m.reserve(len(data))
    m.uc.mem_write(pointer, data)
    return pointer


def guest_string(m, data):
    return guest_data(m, data + bytes(1))


def cstring(m, pointer, capacity):
    data, end, _ = m.read(pointer, capacity).partition(bytes(1))
    w.require(end, "Expected a bounded NUL-terminated string")
    return data


def logger(m):
    m.diagnostic_rings()
    log = m.reserve(12)
    m.call(0x7CB0A4, (log, guest_string(m, b"wfs-fixture"), 0))
    w.require(m.read(log + 8, 1) == bytes(1), "Original diagnostic context differs")
    return log


def original_wfs(m, log):
    command = m.reserve(4)
    selector = m.word(m.base + 0x7C6984)
    controller = m.call(0x7C68F4, (selector, log, command))
    w.require(m.word(controller) == m.base + WFS_VTABLE and m.word(controller + 0x14) == 0,
              "The original factory did not return its WFS controller")
    return controller


def accessor_context(m, log):
    # This is data for the caller-side requirements. Both interface cells are intentionally zero.
    accessor = m.reserve(0x70)
    m.put(accessor + 0x68, log)
    w.require(m.read(accessor, 8) == bytes(8), "A callback table was introduced into the constructed fixture")
    return accessor


def avi_setup(m, wfs):
    log = logger(m)
    m.uc.mem_map(ob.TLS_LOW - 0x1000, 0x1000, m.unicorn.UC_PROT_READ | m.unicorn.UC_PROT_WRITE)
    m.put(ob.TLS_LOW - 0x458, 1234)  # E9852 single-thread pthread fixture.
    owner = m.reserve(0xE40)
    slots = (0xB54, 0xBD8, 0xBE0)
    for offset in slots:
        m.put(owner + offset, 0x0BAD0100)
    w.require(m.call(0x766B64, (owner,)) == owner and m.word(owner) == m.base + AVI_VTABLE
              and all(m.word(owner + offset) == 0 for offset in slots) and m.trace[-1] == 0x766D58,
              "The complete original AviMMgr constructor differs")
    ctor = verify_trace(m, {0x766BCC: 1, 0x766C44: 1, 0x766C7A: 1})
    m.put(owner + 4, log)
    m.put(owner + 0xC, log)
    selector = m.word(m.base + 0x7C6984) if wfs else guest_string(m, b"/dev/mmca")
    tag = m.word(m.base + 0x76807C)  # Actual literal load at 0x767EE8.
    bound = m.bounded(0x767F5E, (), saved={"r4": owner, "r6": tag, "sb": selector}, stop=0x767FDA)
    controller = m.word(owner + 0xBE0)
    selected_vtable = WFS_VTABLE if wfs else DFS_VTABLE
    setter, offset, load, selected_ctor = ((WFS_SETTER, 0xBD8, 0x767FD2, WFS_CTOR) if wfs
                                           else (0x7C38C8, 0xB54, 0x767FC6, 0x7C3A30))
    w.require(controller == m.reg("r0") and m.word(controller) == m.base + selected_vtable
              and m.reg("r1") == 0 and m.reg("r3") == m.base + setter + 1,
              "The native setup did not save its selected controller and pass its owner pointer")
    if wfs:
        w.require(m.word(controller + 0x14) == 0, "The original WFS setter destination differs")
    return {"case": "avi-wfs" if wfs else "avi-dfs", "constructor_return_rva": 0x766D58,
            "constructor": ctor, "cleared_offsets": list(slots), "selected_owner_offset": offset,
            "controller_vtable_rva": selected_vtable, "owner_slot_value": 0, "setter_rva": setter,
            "binding": bound | verify_trace(m, {0x767F64: 1, 0x767F6A: 1, selected_ctor: 1,
                                                  load: 1, 0x767FD8: 1, setter: 1})}


def constructor_boundary(m):
    log = logger(m)
    body = m.reserve(0x70)
    state = bytes(range(8))
    args = (body, 0x1644, guest_data(m, state), log)
    result = m.bounded(0x7C728C, args, (0x2213,), invalid_read=(0x7C72E0, 0x80))
    w.require(m.read(body, 8) == bytes(8) and m.word(body + 8) != 0 and m.read(body + 0x58, 8) == state
              and m.word(body + 0x60) == args[1] and m.word(body + 0x68) == log
              and m.word(body + 0x6C) == 0x2213 and m.reg("r0") == 0 and m.reg("r2") == body
              and m.reg("r1") == m.base + 0x7C9ABD, "Accessor initializer footprint or callback argument differs")
    path = verify_trace(m, {0x704B6A: 1, 0x704B7A: 1, 0x7214A8: 1, 0x7C72CC: 1, 0x7C72D6: 1,
                            0x7C72E0: 1}, (0x7C72E4, 0x7C9ABC))
    return {"case": "accessor-constructor", "interface_cells": [0, 0], "callback_rva_thumb": 0x7C9ABD,
            "declared_queue_records": 32, "declared_queue_payload_bytes": 2048} | result | path


def initializer_controls(m):
    area = guest_data(m, pack("<2I", 0x41916223, 0x42671829))
    rows = []
    for entry, pointer in ((0x704B6A, area), (0x704B7A, area + 4)):
        w.require(m.call(entry, (pointer,)) == 0 and m.trace == list(range(entry, entry + 8, 2))
                  and m.read(area, 8) == pack("<2I", 0x41916223, 0x42671829),
                  "The original accessor base initializer touched interface cells")
        rows.append({"entry_rva": entry, "return_rva": m.trace[-1], "return_status": 0}
                    | verify_trace(m, {entry: 1}))
    return {"case": "accessor-base-initializers", "calls": rows}


def pending_sync(m, pending, attach):
    log = logger(m)
    controller = original_wfs(m, log)
    if attach:
        accessor = accessor_context(m, log)
        m.call(WFS_SETTER, (controller, accessor))
        w.require(m.word(controller + 0x14) == accessor, "The original accessor attachment differs")
    m.uc.mem_write(controller + 0x10, bytes((pending,)))
    source = guest_string(m, SOURCE)
    args = (controller, source)
    result = {"case": "sync", "attached": attach, "pending_before": pending}
    if not pending or not attach:
        status = m.call(0x7CA00C, args)
        w.require(status == (0 if attach else 0x31000003) and m.trace[-1] == 0x7CA046
                  and m.read(controller + 0x10, 1) == bytes((pending,)), "Original sync guard differs")
        return result | {"return_status": status, "return_rva": 0x7CA046, "pending_after": pending} | verify_trace(
            m, {}, (0x7CA040, 0x7C7CD4))
    boundary = m.bounded(0x7CA00C, args, invalid_read=(0x7C7CFE, 0x28))
    w.require(m.read(controller + 0x10, 1) == bytes(1) and m.reg("r0") == m.reg("r1") == 0
              and m.read(source, len(SOURCE) + 1) == SOURCE + bytes(1),
              "The original pending clear, drive-selector code or input differs")
    return result | {"pending_after": 0, "selector_code": 0} | boundary | verify_trace(
        m, {0x7CA03E: 1, 0x7CA040: 1, 0x7C7CD4: 1, 0x49E080: 2}, (0x7C7D00, 0x7CA044))


def native_prefix(m):
    allowed = cstring(m, m.base + ALLOW_PREFIX, 0x100)
    prefix_rva = m.word(m.base + PATH_SELECTOR) - m.base
    backend = cstring(m, m.base + prefix_rva, 0x10)
    return allowed, backend, prefix_rva


def delete_boundary(m, trigger, slash):
    log = logger(m)
    controller = original_wfs(m, log)
    accessor = accessor_context(m, log)
    m.call(WFS_SETTER, (controller, accessor))
    w.require(m.word(controller + 0x14) == accessor, "The original accessor attachment differs")
    allowed, backend, prefix_rva = native_prefix(m)
    path_input = allowed + b"/fixture" + (b"/" if slash else b"")
    src, path, tail = (guest_string(m, value) for value in (SOURCE, path_input, FILENAME))
    slot, pc = (0x24, 0x7C7DD8) if trigger == 1 else (0x20, 0x7C7DDC)
    before = 0 if trigger == 2 else 1
    m.uc.mem_write(controller + 0x10, bytes((before,)))
    result = m.bounded(0x7CA05C, (controller, src, path, tail), (trigger,), invalid_read=(pc, slot))
    want = backend + allowed + b"/fixture/" + FILENAME + bytes(1)
    output = m.read(m.reg("r7"), PATH_SIZE)
    w.require(output == want.ljust(PATH_SIZE, bytes(1)) and m.reg("r0") == 0
              and m.read(controller + 0x10, 1) == bytes((int(trigger == 2),))
              and all(m.read(addr, len(data) + 1) == data + bytes(1)
                      for addr, data in zip((src, path, tail), (SOURCE, path_input, FILENAME))),
              "The original delete request projection, pending update or input bytes differ")
    return {"case": "delete", "trigger": trigger, "terminal_slash_supplied": slash,
            "pending_before": before, "pending_after": int(trigger == 2), "provider_slot": slot,
            "prefix_rva": prefix_rva, "path_bytes": len(want), "path_sha256": sha256(want).hexdigest(),
            "buffer_sha256": sha256(output).hexdigest()} | result | verify_trace(
        m, {0x7CA118: 1, 0x7CA0DA: 1, 0x7C7928: 1, 0x49E080: 1, 0x7C7DB8: int(not slash), 0x7C7DC0: 1},
        (0x7C7DE0, 0x7CA0DE))


def path_builder(m, variant):
    log = logger(m)
    accessor = accessor_context(m, log)
    allowed, backend, prefix_rva = native_prefix(m)
    path_input = b"/fixture" if variant == "second-source" else allowed + b"/fixture"
    source_input = b"unused:/other" if variant == "second-source" else SOURCE
    src = guest_string(m, source_input)
    path = 0 if variant == "null-path" else guest_string(m, path_input)
    want = backend + path_input + bytes(1)
    size = len(want) - int(variant == "short")
    sentinel = b"\xA7" * PATH_SIZE
    output = guest_data(m, sentinel)
    args = (accessor, src, path, size)
    status = m.call(0x7C7928, args, (0 if variant == "null-output" else output,))
    actual = m.read(output, PATH_SIZE)
    expected = {"exact": want + sentinel[size:], "short": bytes(size) + sentinel[size:],
                "null-path": sentinel, "null-output": sentinel, "second-source": want + sentinel[size:]}[variant]
    success = variant in ("exact", "second-source")
    selected = int(success or variant == "short")
    w.require(status == (0 if success else 0x31000001) and m.trace[-1] == 0x7C7994 and actual == expected,
              "The original path builder status, buffer boundary or data differs")
    return {"case": "path-builder", "variant": variant, "output_capacity": size, "return_status": status,
            "return_rva": 0x7C7994, "prefix_rva": prefix_rva if selected else None,
            "buffer_sha256": sha256(actual).hexdigest()} | verify_trace(
        m, {0x7C7754: selected, 0x49E080: selected, 0x7C7974: int(success)})


def path_descriptor(m, source_case):
    sentinel = b"\xA7" * 60
    pointer = guest_data(m, sentinel)
    source = {"null": 0, "unmapped": 0x0BAD0000, "bytes": guest_string(m, SOURCE)}[source_case]
    status = m.call(0x49E080, (source, pointer + 8))
    w.require(status == 0 and m.trace[-1] == 0x49E0B6
              and m.read(pointer, len(sentinel)) == sentinel[:8] + bytes(27) + b"\xA7" + bytes(16) + sentinel[52:],
              "The original descriptor status or exact output clear differs")
    from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs

    body = m.image.read(m.base + DESCRIPTOR, DESCRIPTOR_SIZE)
    w.require(sha256(body).hexdigest() == DESCRIPTOR_SHA256, "The original descriptor body differs")
    own = sorted({entry for entry in m.trace if DESCRIPTOR <= entry < DESCRIPTOR + DESCRIPTOR_SIZE})
    original = list(Cs(CS_ARCH_ARM, CS_MODE_THUMB).disasm(body, DESCRIPTOR))
    w.require(len(original) == DESCRIPTOR_SITES and sum(ins.size for ins in original) == DESCRIPTOR_SIZE
              and own == [ins.address for ins in original] and m.trace.count(0x192E10) == 1
              and m.trace.count(0x193D88) == 1, "The descriptor original body or both linked copy calls differ")
    return {"case": "path-descriptor", "source": source_case, "cleared_bytes": 43, "output_extent": 44,
            "untouched_offset": 0x1B, "return_status": status,
            "return_rva": 0x49E0B6, "own_body_sites": own} | verify_trace(m, {0x49E0A2: 1})


def build(tree: Path, *, reverse: bool = False) -> dict:
    cases = [(avi_setup, (True,)), (avi_setup, (False,)), (constructor_boundary, ()), (initializer_controls, ()),
             (pending_sync, (1, True)), (pending_sync, (1, False)), (pending_sync, (0, True))]
    cases += [(delete_boundary, (trigger, slash)) for trigger in range(4) for slash in (False, True)]
    cases += [(path_builder, (variant,)) for variant in ("exact", "short", "null-path", "null-output", "second-source")]
    cases += [(path_descriptor, (source,)) for source in ("null", "unmapped", "bytes")]
    layouts = []
    for base in reversed(BASES) if reverse else BASES:
        rows = []
        for ordinal, (case, args) in reversed(list(enumerate(cases))) if reverse else enumerate(cases):
            machine = Machine(tree, base)
            rows.append({"case_index": ordinal} | case(machine, *args))
            set_sha256 = machine.image.set_sha256
            del machine
        layouts.append({"base": base, "linked_set_sha256": set_sha256,
                        "cases": sorted(rows, key=lambda row: row["case_index"])})
    ordered = sorted(layouts, key=lambda row: row["base"])
    w.require(ordered[0]["cases"] == ordered[1]["cases"], "Relocated layout changed original behavior")
    return {"schema": "libmpr-wfs-accessor-boundary-v1", "evidence": EVIDENCE,
            "image_sha256": producer.IMAGE_SHA256, "kuser_template_sha256": producer.TEMPLATE_SHA256,
            "substituted_calls": 0, "host_file_operations_serviced": 0, "layouts": ordered}


def grade_plan(tree: Path, database: Path, ledger: Path, map_dir: Path = scope.MAP) -> dict:
    """Validate the unique returning body and report its M9R grade change."""
    from tools.research import elf_entry_witness_located as entries
    from tools.research import elf_leaf_specs as specs
    from tools.research import elf_linked_specs as linked
    from tools.research import libmpr_m9r_alternate_flow as flow

    raw = ledger.read_bytes()
    w.require(sha256(raw).hexdigest() == LEDGER_SHA256, "The original WFS receipt differs")
    replay = json.loads(raw)
    image = linked.LinkedImage(tree, linked.TARGETS["libmpr"])
    w.require(replay["evidence"] == EVIDENCE and replay["image_sha256"] == image.target.sha256
              and replay["substituted_calls"] == replay["host_file_operations_serviced"] == 0,
              "The established replay identity or scope differs")
    library = specs.LIBRARIES["libmpr"]
    index = specs.RowIndex(library, image.target.data, database)
    address = f"{DESCRIPTOR:#010x}"
    w.require(index.internal(DESCRIPTOR) and index.domain(DESCRIPTOR) == "M9R"
              and index.extent(DESCRIPTOR) == DESCRIPTOR_SIZE, "Exact descriptor index ownership differs")
    abi = specs.ElfImage(image.target.data)
    abi.place_set = set(abi.relative_places)
    entries.check_witness(image, abi, DESCRIPTOR, DESCRIPTOR_WITNESS)
    code = linked.decode_row(image, DESCRIPTOR, DESCRIPTOR + DESCRIPTOR_SIZE)
    sites = sorted(code["insns"])
    body = b"".join(image.read(pc, code["insns"][pc]) for pc in sites)
    w.require(len(sites) == DESCRIPTOR_SITES and len(body) == DESCRIPTOR_SIZE
              and sha256(body).hexdigest() == DESCRIPTOR_SHA256, "Exact descriptor decode or body differs")
    w.require([layout["base"] for layout in replay["layouts"]] == list(BASES),
              "Original descriptor layout scope differs")
    for layout in replay["layouts"]:
        cases = [row for row in layout["cases"] if row["case"] == "path-descriptor"]
        w.require({row["source"] for row in cases} == {"null", "unmapped", "bytes"} and len(cases) == 3
                  and all(row["own_body_sites"] == sites and row["return_status"] == 0
                          and row["return_rva"] == 0x49E0B6 and row["output_extent"] == 44
                          and row["untouched_offset"] == 0x1B and row["cleared_bytes"] == 43 for row in cases),
                  "The descriptor case coverage or complete output differs")
    _, historical = ob.read_ledger(map_dir)
    prior, = (row for row in historical if row[0] == address)
    w.require(prior[1:4] == ["D", DESCRIPTOR_SIZE, DESCRIPTOR_SITES]
              and DESCRIPTOR_SHA256.startswith(prior[7]) and address not in flow.proven_addresses(map_dir, historical),
              "Earlier descriptor ownership or grade differs")
    shard = json.loads((map_dir / "shards/M9R_residue.json").read_bytes())
    counts = shard["functions"]
    w.require(shard["image_sha256"] == image.target.sha256 and
              sum(counts[grade] for grade in ("unmapped", "located", "decompiled", "spec_ready")) == counts["total"],
              "The M9R shard identity or counts differ")
    marker = {"state": "SPEC_READY", "evidence": [EVIDENCE]}
    current = counts["states"].get(address)
    w.require(current is None or current == marker, "The exact descriptor has a conflicting grade")
    applied = current == marker
    before = {grade: counts[grade] for grade in ("decompiled", "spec_ready")}
    after = {"decompiled": before["decompiled"] - int(not applied),
             "spec_ready": before["spec_ready"] + int(not applied)}
    return {"evidence": EVIDENCE, "shard": "M9R", "before": before, "after": after,
            "states": {address: marker}, "already_applied": applied,
            "body_sha256": DESCRIPTOR_SHA256, "prior": "DECOMPILED",
            "size": DESCRIPTOR_SIZE, "instruction_count": DESCRIPTOR_SITES,
            "witness": DESCRIPTOR_WITNESS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify", "plan"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--db", type=Path, default=DATABASE)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args()
    if args.command == "plan":
        print(json.dumps(grade_plan(args.tree, args.db, args.ledger), indent=2, sort_keys=True))
        return
    rendered = (json.dumps(build(args.tree, reverse=args.reverse), indent=2, sort_keys=True) + "\n").encode()
    if args.command == "build":
        args.ledger.write_bytes(rendered)
    else:
        w.require(sha256(rendered).hexdigest() == LEDGER_SHA256 and args.ledger.read_bytes() == rendered,
                  "The rebuilt WFS boundary ledger differs")
    print(f"{EVIDENCE} {args.command.upper()} {sha256(rendered).hexdigest()}")


if __name__ == "__main__":
    main()
