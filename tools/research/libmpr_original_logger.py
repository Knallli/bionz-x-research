#!/usr/bin/env python3
"""Replay and verify the E9809 stock libmpr diagnostic path offline."""
from __future__ import annotations

import argparse
from collections import Counter
from ctypes import addressof, create_string_buffer
import hashlib
from itertools import groupby
import json
from pathlib import Path
import struct

from unicorn import (
    UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_INTR, UC_HOOK_MEM_READ, UC_MODE_ARM,
    UC_PROT_EXEC, UC_PROT_READ, UC_PROT_WRITE, Uc, UcError,
)
from unicorn import arm_const as arm

from tools.research import elf_linked_specs as linked
from tools.research import libmpr_process_scope as scope
from tools.research.libmpr_original_logger_kernel import (
    ALLOC, COUNTER_ADDRESS, COUNTER_OFFSET, FREE, LOG_ID, PINS, POOL, POOL_SIZE,
    QUEUE, RING_SIZE, RW, SEND, SYNC_DIRECT, TIMER_QUEUE, USER_POOL, KernelLogger,
    ReplayBoundary,
)

EVIDENCE = "E9809"
SCHEMA = "libmpr-original-logger-v1"
LEDGER = scope.MAP / "original-logger-contract.json"
LEDGER_SHA256 = "247dc8d3b0d14cb4b4d7f8fdd8e5a06ea2f438311fe4f85b712e7022b3bdc30d"
LINKED_SET_SHA256 = "16c395a2049a9ffddfa2a45a0faf2cf9f105819f4b2b21887bd9c1528e7b0b37"
LINKED_SETS_BY_PROVIDER_BASE = {
    linked.PROVIDER_BASE: LINKED_SET_SHA256,
    0x14000000: "2b581bd72ff4b4909909741090147cc5715492879363c9c072e087b927c7ae60",
}
USER_STACK = 0x52000000
USER_STACK_SIZE = 0x10000
USER_RETURN = 0x53000000
USER_DATA = 0x54000000
USER_FD = 17
LOGGER_VA = 0x6CEC64
IOCTL_SYSCALL = 54
SVC_RVA = 0x9B078
REQUEST_SIZE = 0x2C
PAYLOAD = (0x1234, 0x2345, 0x3456, 0, 0, 0x69CF)
REGS = tuple(getattr(arm, f"UC_ARM_REG_R{index}") for index in range(13))
OSAL_ENTRIES = (
    "osal_valloc_msg_wait", "osal_snd_msg", "osal_snd_sync_direct", "osal_free_msg",
)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def in_range(address: int, size: int, start: int, extent: int) -> bool:
    return 0 <= size <= extent and start <= address <= start + extent - size


class LoggerBridge:
    """One explicit, bounded bridge for original callers of the diagnostic API.

    Use a fresh instance for independent cases. Trace sites select original
    user instruction accesses and record registers only. Unsupported routes
    raise ReplayBoundary with the guest boundary and do not resume the caller.
    """

    def __init__(self, tree: Path, *, counter: int | None = None,
                 provider_base: int = linked.PROVIDER_BASE) -> None:
        expected = LINKED_SETS_BY_PROVIDER_BASE.get(provider_base)
        if expected is None:
            raise ValueError("the original logger requires a pinned linked provider base")
        self.kernel = KernelLogger(tree)
        self.image = linked.LinkedImage(tree, "libObj.so", target_base=0x02000000, provider_base=provider_base)
        if self.image.set_sha256 != expected:
            raise ValueError("the E2749 libObj linked set differs")
        self.mpr = self.image.by_name["libmpr.so"].base
        self.osal = self.image.by_name["libosal_uipc.so"].base
        self.libc = self.image.by_name["libc.so.6"].base
        self._check_bindings()
        self.user = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.user.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        self._map_original_elf()

        self.user.mem_map_ptr(USER_POOL, POOL_SIZE, RW, addressof(self.kernel.pool_pages))
        self.user_pages = create_string_buffer(USER_STACK_SIZE + 0x1000)
        for cpu in (self.user, self.kernel.cpu):
            cpu.mem_map_ptr(USER_STACK, USER_STACK_SIZE, RW, addressof(self.user_pages))
            cpu.mem_map_ptr(USER_DATA, 0x1000, RW, addressof(self.user_pages) + USER_STACK_SIZE)
        self.user.mem_map(USER_RETURN, 0x1000, UC_PROT_READ | UC_PROT_EXEC)
        self.stack_top = USER_STACK + 0xF000
        self.put(self.osal + 0xEF80, USER_FD)
        if counter is not None:
            self.kernel.register_timer()
            self.kernel.set_counter(counter)

        self.trace: Counter = Counter()
        self.syscalls: list[dict] = []
        self.pending: dict | None = None
        self.trace_sites: frozenset[int] = frozenset()
        self.site_events: list[dict] = []
        self.active_message: int | None = None
        self.queued_message: int | None = None
        self.counter = counter
        self.user.hook_add(UC_HOOK_INTR, self._on_interrupt)
        self.user.hook_add(UC_HOOK_CODE, self._on_code)
        for address, record in self.image.places.items():
            if not record.get("applied"):
                self.user.hook_add(UC_HOOK_MEM_READ, self._on_unapplied,
                                   begin=address, end=address + 3)

    def _check_bindings(self) -> None:
        bindings = {
            record["symbol"]: record.get("provider")
            for address, record in self.image.places.items()
            if record["type"] == linked.R_ARM_JUMP_SLOT
            and self.image.module_of(address).soname == "libmpr.so"
        }
        if any(bindings.get(symbol) != "libosal_uipc.so" for symbol in OSAL_ENTRIES):
            raise ValueError("original libmpr OSAL bindings differ")
        got = self.image.places[self.osal + 0xE1CC]
        if (got.get("symbol"), got.get("provider"), got.get("value")) != (
            "ioctl", "libc.so.6", self.libc + 0x9B070,
        ):
            raise ValueError("original OSAL ioctl binding differs")
        uconf = self.image.places[self.osal + 0xE2B0]
        if (uconf.get("symbol"), uconf.get("value")) != ("uconf", self.osal + 0xEF80):
            raise ValueError("original OSAL client state binding differs")

    def _map_original_elf(self) -> None:
        permissions = {}
        for region in self.image.regions:
            prot = UC_PROT_READ
            if region.flags & 2:
                prot |= UC_PROT_WRITE
            if region.flags & 1:
                prot |= UC_PROT_EXEC
            for page in range(region.low >> 12, (region.high + 0xFFF) >> 12):
                permissions[page] = permissions.get(page, 0) | prot
        for (_constant, perm), group in groupby(
            enumerate(sorted(permissions)),
            lambda item: (item[1] - item[0], permissions[item[1]]),
        ):
            pages = [page for _, page in group]
            self.user.mem_map(pages[0] << 12, len(pages) << 12, perm)
        for page in permissions:
            self.user.mem_write(page << 12, bytes(self.image.mem.get(page, bytes(4096))))

    def _registers(self) -> list[int]:
        return [self.user.reg_read(reg) for reg in REGS[:4]]

    def _on_code(self, cpu, address, _size, _):
        if not self.image.executable(address):
            self.pending = {"reason": "execution outside original user code", "pc": address,
                            "r0_r3": self._registers()}
            cpu.emu_stop()
            return
        self.trace[address] += 1
        if address in self.trace_sites:
            if len(self.site_events) >= 128:
                self.pending = {"reason": "user trace budget", "pc": address,
                                "r0_r3": self._registers()}
                cpu.emu_stop()
                return
            self.site_events.append({"pc": address, "registers": self._registers()})

    def _on_unapplied(self, cpu, _access, address, size, _value, _):
        self.pending = {
            "reason": "unapplied user relocation", "pc": cpu.reg_read(arm.UC_ARM_REG_PC),
            "address": address, "size": size, "r0_r3": self._registers(),
        }
        cpu.emu_stop()

    def _on_interrupt(self, cpu, interrupt, _):
        pc = cpu.reg_read(arm.UC_ARM_REG_PC)
        self.pending = {
            "interrupt": interrupt, "svc_pc": pc - 4, "return_pc": pc,
            "cpsr": cpu.reg_read(arm.UC_ARM_REG_CPSR),
            "syscall": cpu.reg_read(arm.UC_ARM_REG_R7), "r0_r3": self._registers(),
        }
        cpu.emu_stop()

    def words(self, address: int, count: int) -> list[int]:
        return list(struct.unpack(f"<{count}I", self.user.mem_read(address, 4 * count)))

    def put(self, address: int, *values: int) -> None:
        self.user.mem_write(address, struct.pack(f"<{len(values)}I", *values))

    def provider(self, symbol: str) -> int:
        return self.osal + self.image.by_name["libosal_uipc.so"].defined[symbol].value

    def _service_ioctl(self, event: dict) -> int:
        fd, command, argument, _r3 = event["r0_r3"]
        if (event["interrupt"], event["syscall"], event["svc_pc"], event["cpsr"] & 0x3F, fd) != (
            2, IOCTL_SYSCALL, self.libc + SVC_RVA, 0x10, USER_FD,
        ):
            raise ReplayBoundary(event | {"reason": "undeclared guest SVC"})
        if (bytes(self.user.mem_read(event["svc_pc"], 4)) != struct.pack("<I", 0xEF000000)
                or not in_range(argument, 8, USER_STACK, USER_STACK_SIZE)):
            raise ReplayBoundary(event | {"reason": "undeclared ioctl argument memory"})

        queue, content = self.words(argument, 2)
        event.update(queue=queue, command=command, content=content)
        destination = self._check_request(event)
        try:
            run = self.kernel.ioctl(command, argument)
        except ReplayBoundary as failure:
            raise ReplayBoundary(event | {"kernel_boundary": failure.receipt}) from failure
        result = run["r0"]
        if result == 0:
            self._apply_result(event, destination)

        if command == SYNC_DIRECT:
            event["result_words"] = self.words(content, 8)
            event["timer_hits"] = self.kernel.timer_hits()
            if event["timer_hits"] != {"utimer_kif_counter": 1, "hwtimer_read_clock_cpu": 1}:
                raise ReplayBoundary(event | {"reason": "incorrect original timer traversal"})
        self.syscalls.append(event | {"kernel": run})
        return result

    def _check_request(self, event: dict) -> int | None:
        command, queue, content = (event[key] for key in ("command", "queue", "content"))
        if command == SYNC_DIRECT and queue == TIMER_QUEUE:
            if not in_range(content, 32, USER_STACK, USER_STACK_SIZE):
                raise ReplayBoundary(event | {"reason": "undeclared timer request range"})
            event["request_words"] = self.words(content, 8)
            if event["request_words"] != [32, 0, 0, 0, 0, 0, 0, 0]:
                raise ReplayBoundary(event | {"reason": "undeclared timer request format"})
            if self.kernel.timer is None:
                raise ReplayBoundary(event | {"reason": "original timer service not connected"})
            return None
        if queue != QUEUE or command not in (ALLOC, SEND, FREE):
            raise ReplayBoundary(event | {"reason": "undeclared ioctl operation"})
        if command == ALLOC:
            if not in_range(content, 12, USER_STACK, USER_STACK_SIZE):
                raise ReplayBoundary(event | {"reason": "undeclared allocation request range"})
            destination, size, flags = self.words(content, 3)
            if (size, flags) != (REQUEST_SIZE, 0) or self.active_message is not None:
                raise ReplayBoundary(event | {"reason": "undeclared allocation shape or ownership"})
            if (not in_range(destination, 4, USER_STACK, USER_STACK_SIZE)
                    and not in_range(destination, 4, USER_DATA, 0x1000)):
                raise ReplayBoundary(event | {"reason": "undeclared allocation output range"})
            return destination
        if self.active_message != content or self.queued_message is not None:
            raise ReplayBoundary(event | {"reason": "unknown or already transferred message"})
        return None

    def _apply_result(self, event: dict, destination: int | None) -> None:
        command = event["command"]
        if command == ALLOC:
            (address,) = self.words(destination, 1)
            if not in_range(address - 12, REQUEST_SIZE + 12, USER_POOL, POOL_SIZE):
                raise ReplayBoundary(event | {"reason": "original allocator returned a foreign address"})
            self.active_message = address
        elif command == SEND:
            self.queued_message, self.active_message = self.active_message, None
        elif command == FREE:
            self.active_message = None

    def call(self, entry: int, *args: int, trace_sites: tuple[int, ...] = (), svc_limit: int = 7,
             instruction_limit: int = 5_000) -> dict:
        if len(args) > 4 or not self.image.executable(entry & ~1):
            raise ValueError("original user entry or register arguments are invalid")
        if len(trace_sites) > 32 or any(not self.image.executable(pc) for pc in trace_sites):
            raise ValueError("trace sites must be confined to original executable code")
        if not 0 <= svc_limit <= 96:
            raise ValueError("the original logger requires a bounded SVC limit")
        if not 0 < instruction_limit <= 90_000:
            raise ValueError("the original caller requires a bounded user instruction limit")
        receipt_limit = max(32, svc_limit)
        if len(self.syscalls) >= receipt_limit:
            raise ReplayBoundary({"reason": "bridge syscall receipt budget"})
        self.trace_sites = frozenset(trace_sites)
        self.site_events = []
        self.trace.clear()
        for index, reg in enumerate(REGS):
            self.user.reg_write(reg, args[index] if index < len(args) else 0)
        self.user.reg_write(arm.UC_ARM_REG_CPSR, 0x10)
        self.user.reg_write(arm.UC_ARM_REG_SP, self.stack_top)
        self.user.reg_write(arm.UC_ARM_REG_LR, USER_RETURN)

        pc = entry
        for serviced in range(svc_limit + 1):
            self.pending = None
            try:
                self.user.emu_start(pc, USER_RETURN, count=instruction_limit)
            except UcError as error:
                raise ReplayBoundary({
                    "reason": str(error), "pc": self.user.reg_read(arm.UC_ARM_REG_PC),
                    "r0_r3": self._registers(),
                }) from error
            if self.pending is None:
                return self._finish_call(entry)
            if "reason" in self.pending:
                raise ReplayBoundary(self.pending)
            if serviced >= svc_limit:
                raise ReplayBoundary(self.pending | {"reason": "user SVC budget"})
            if len(self.syscalls) >= receipt_limit:
                raise ReplayBoundary(self.pending | {"reason": "bridge syscall receipt budget"})
            context = self.user.context_save()
            event = self.pending
            result = self._service_ioctl(event)
            self.user.context_restore(context)
            self.user.reg_write(arm.UC_ARM_REG_R0, result)
            pc = event["return_pc"]
        raise ReplayBoundary({"reason": "user SVC budget", "pc": pc, "r0_r3": self._registers()})

    def _finish_call(self, entry: int) -> dict:
        pc = self.user.reg_read(arm.UC_ARM_REG_PC)
        if pc != USER_RETURN:
            raise ReplayBoundary({"reason": "user instruction budget", "pc": pc,
                                  "r0_r3": self._registers()})
        if (self.user.reg_read(arm.UC_ARM_REG_SP) != self.stack_top
                or any(self.user.reg_read(reg) for reg in REGS[4:12])):
            raise ReplayBoundary({"reason": "user AAPCS state was not restored", "pc": pc,
                                  "r0_r3": self._registers()})
        observed = {self.provider(symbol) & ~1 for symbol in OSAL_ENTRIES}
        observed.update((entry & ~1, self.libc + SVC_RVA))
        return {
            "r0": self.user.reg_read(arm.UC_ARM_REG_R0),
            "instructions": sum(self.trace.values()),
            "known_entries": {self.image.where(pc): self.trace[pc] for pc in sorted(observed)
                              if self.trace[pc]},
            "trace_sites": self.site_events,
        }

    def consume(self, payload: bytes) -> dict:
        """Observe one original worker iteration and verify its ring projection."""
        user_address = self.queued_message
        if user_address is None:
            raise ValueError("no original ioctl has transferred a queued message")
        kernel_address = user_address - USER_POOL + POOL
        if (self.kernel.words(kernel_address - 4, 1) != [QUEUE]
                or self.kernel.words(kernel_address, 1) != [LOG_ID << 16 | 2]
                or self.kernel.words(kernel_address + 8, 1) != [len(payload)]
                or self.kernel.read(kernel_address + 0x18, len(payload)) != payload):
            raise ValueError("the original queued message differs from the declared input")

        cursor = self.kernel.words(self.kernel.ring + 0x14, 1)[0]
        before = self.kernel.words(self.kernel.ring + 0x1C, 1)[0]
        end = self.kernel.ring_start + RING_SIZE
        size = 16 + len(payload)
        if not in_range(cursor, 1, self.kernel.ring_start, RING_SIZE) or size >= RING_SIZE:
            raise ValueError("invalid expected recorder extent")
        worker = self.kernel.consume()
        self.queued_message = None
        first = min(size, end - cursor)
        record = self.kernel.read(cursor, first)
        if first < size:
            record += self.kernel.read(self.kernel.ring_start, size - first)
        next_cursor = self.kernel.ring_start + (cursor - self.kernel.ring_start + size) % RING_SIZE
        if (self.kernel.words(self.kernel.ring + 0x14, 1) != [next_cursor]
                or self.kernel.words(self.kernel.ring + 0x1C, 1) != [before + 1]):
            raise ValueError("original logger count or cursor differs")
        return {"worker": worker, "record": record, "user_va": user_address,
                "kernel_va": kernel_address}


def verify_return(run: dict) -> None:
    if run["r0"] != 0:
        raise ValueError(f"original firmware returned {run['r0']:#x}")


def recycle(bridge: LoggerBridge, expected_address: int) -> None:
    verify_return(bridge.call(bridge.provider("osal_valloc_msg_wait"),
                              QUEUE, USER_DATA, REQUEST_SIZE, 0))
    if bridge.words(USER_DATA, 1) != [expected_address]:
        raise ValueError("original allocation did not reuse the listener's freed block")
    verify_return(bridge.call(bridge.provider("osal_free_msg"), QUEUE, expected_address))


def original_sample(tree: Path, counter: int) -> dict:
    bridge = LoggerBridge(tree, counter=counter)
    result = bridge.call(bridge.mpr + LOGGER_VA + 1, 0, *PAYLOAD[:3])
    verify_return(result)
    if [event["command"] for event in bridge.syscalls] != [ALLOC, SYNC_DIRECT, SEND]:
        raise ValueError("original logger did not allocate, timestamp, and send in order")
    timer = bridge.syscalls[1]
    expected_time = COUNTER_OFFSET + counter
    if timer["result_words"][5:] != [0, expected_time & 0xFFFFFFFF, expected_time >> 32]:
        raise ValueError("original timer differs from the independent expected counter")
    reads = bridge.kernel.clock_reads
    if reads != [{"address": COUNTER_ADDRESS, "width": 4, "value": counter, "pc": 0x6012571C}]:
        raise ValueError("unexpected stock hwtimer read trace")
    payload = struct.pack("<6H", *PAYLOAD)
    result_ring = bridge.consume(payload)
    expected = struct.pack("<IHHQ", len(payload), LOG_ID, 0, expected_time) + payload
    if result_ring.pop("record") != expected:
        raise ValueError("the whole original output record differs")
    recycle(bridge, result_ring["user_va"])
    return {
        "counter": counter, "timestamp": expected_time, "record_sha256": sha256(expected),
        "record_bytes": len(expected), "user_va": result_ring["user_va"],
        "kernel_va": result_ring["kernel_va"], "logger_instructions": result["instructions"],
        "worker_instructions": result_ring["worker"]["instructions"],
        "ioctls": [{"command": item["command"], "queue": item["queue"],
                    "r0": item["kernel"]["r0"], "instructions": item["kernel"]["instructions"]}
                   for item in bridge.syscalls],
        "timer_read": reads[0],
    }


def timer_controls(tree: Path) -> list[dict]:
    bridge = LoggerBridge(tree, counter=0)
    cases = []
    for value, high in ((0x101, 0), (0x80000001, 0), (0x201, 1)):
        bridge.kernel.set_counter(value)
        bridge.put(USER_DATA, TIMER_QUEUE, USER_DATA + 0x40)
        bridge.put(USER_DATA + 0x40, 0x20, 0, 0, 0, 0, 0xFFFFFFFF, 0, 0)
        result = bridge.kernel.ioctl(SYNC_DIRECT, USER_DATA)
        verify_return(result)
        expected = COUNTER_OFFSET + value + (high << 32)
        if bridge.words(USER_DATA + 0x54, 3) != [0, expected & 0xFFFFFFFF, expected >> 32]:
            raise ValueError("original timer rollover response differs")
        if bridge.kernel.timer_hits() != {"utimer_kif_counter": 1, "hwtimer_read_clock_cpu": 1}:
            raise ValueError("original timer callback traversal differs")
        reads = bridge.kernel.clock_reads
        if reads != [{"address": COUNTER_ADDRESS, "width": 4, "value": value, "pc": 0x6012571C}]:
            raise ValueError("original timer controls read an unexpected clock source")
        cases.append({"counter": value, "timestamp": expected, "instructions": result["instructions"]})
    return cases


def disconnected_timer_control(tree: Path) -> dict:
    bridge = LoggerBridge(tree)
    try:
        bridge.call(bridge.mpr + LOGGER_VA + 1, 0, *PAYLOAD[:3])
    except ReplayBoundary as error:
        receipt = error.receipt
        if (receipt.get("reason") != "original timer service not connected"
                or [event["command"] for event in bridge.syscalls] != [ALLOC]
                or bridge.active_message is None or bridge.queued_message is not None):
            raise
        return {"queue": receipt["queue"], "command": receipt["command"],
                "request_words": receipt["request_words"]}
    raise ValueError("logger completed without the original timer")


def build(tree: Path) -> dict:
    cold = original_sample(tree, 0x101)
    if original_sample(tree, 0x101) != cold:
        raise ValueError("fresh cold logger receipts differ")
    return {
        "schema": SCHEMA, "evidence": EVIDENCE, "kernel_inputs": PINS,
        "linked_set_sha256": LINKED_SET_SHA256, "entry": LOGGER_VA, "log_id": LOG_ID,
        "samples": [cold, original_sample(tree, 0x201)],
        "timer_controls": timer_controls(tree),
        "disconnected_timer": disconnected_timer_control(tree),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    args = parser.parse_args(argv)
    if args.command == "build" and args.out is None:
        parser.error("build requires an explicit new --out path")
    if args.command == "verify":
        raw = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        if sha256(raw) != LEDGER_SHA256:
            raise SystemExit("original logger ledger SHA-256 differs from E9809")
    computed = json.dumps(build(args.tree), indent=2, sort_keys=True) + "\n"
    if args.command == "build":
        with args.out.open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(computed)
    elif computed.encode() != raw:
        raise SystemExit("original logger replay differs from the pinned ledger")
    print("Verified original libmpr log output, block reuse, clock rollover and timer stop")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
