"""Original ILCE-6400 UIPC, counter and logger kernel replay for E9809."""
from __future__ import annotations

from collections import Counter
from ctypes import addressof, create_string_buffer
import hashlib
from io import BytesIO
from pathlib import Path
import struct

from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection
from unicorn import (
    UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_INVALID, UC_HOOK_MEM_READ,
    UC_MODE_ARM, UC_PROT_EXEC, UC_PROT_READ, UC_PROT_WRITE, Uc, UcError,
)
from unicorn import arm_const as arm

from tools.research.avcam_linked_v2_specs import LinkedHarnessV2
from tools.research.decode_kernel_kallsyms import decode

KERNEL_RVA = Path("nflasha3_unpacked/vmlinux.bin")
KMOD_RVA = Path("nflasha15_unpacked/kmod")
PINS = {
    "vmlinux.bin": "12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707",
    "osal_uipc.ko": "3743275bc964a2804b80cde4f589f60876b795fbeeccd3cbf2c18a0da2dc8567",
    "osal_ulogio.ko": "9645f7bfc8148a5fcf52829dd3161fcbf95c58b246691e5d24ec5e302237c074",
    "utimer.ko": "10bf86d6b707dfaf5bc36b11cad2030d7f8e0fcc6603cddc4061c3b3dde29436",
}

KERNEL_BASE = 0x60108000
UIPC_BASE = 0x60600000
ULOG_BASE = 0x60620000
TIMER_BASE = 0x60680000
UNRESOLVED_BASE = 0x60640000
RETURN = 0x60641000
POOL = 0x62000000
USER_POOL = 0x50000000
POOL_SIZE = 0x100000
FALLBACK_POOL = 0x62100000
FIXTURE = 0x62200000
STACK = 0x62300000
SP = STACK + 0x1E00
UDIF_FILE = FIXTURE + 0x1000
UDIF_IOCTL = FIXTURE + 0x1800
QUEUE = 0x008F013A
LOG_ID = 0x3C
TIMER_QUEUE = 0x00910042
COUNTER_ADDRESS = 0xF240350C
CLOCK_PAGE = 0xF2403000
COUNTER_OFFSET = 0x1234
RING_SIZE = 0x400

ALLOC = 0x8000000A
SEND = 0x80000004
FREE = 0x8000000B
SYNC_DIRECT = 0x80000006
ARG_REGS = (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1, arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)
PRIMITIVES = {
    "memcpy", "memset", "__memzero", "__aeabi_uidiv", "_find_first_zero_bit_le",
    "__copy_from_user", "__copy_to_user", "hwtimer_read_clock_cpu",
}
RW = UC_PROT_READ | UC_PROT_WRITE
RX = UC_PROT_READ | UC_PROT_EXEC


class ReplayBoundary(RuntimeError):
    """The first unsafe or unsupported guest operation, with its receipt."""

    def __init__(self, receipt: dict):
        self.receipt = receipt
        super().__init__(str(receipt))


def checked_input(path: Path, expected_sha256: str | None = None) -> bytes:
    raw = path.read_bytes()
    expected = PINS[path.name] if expected_sha256 is None else expected_sha256
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError(f"{path.name}: input SHA-256 differs from its pinned identity")
    return raw


class KernelLogger:
    """Bounded original module execution in one declared guest namespace."""

    def __init__(self, tree: Path) -> None:
        self.tree = tree
        self.image = checked_input(tree / KERNEL_RVA)
        self.cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        self.cpu.reg_write(arm.UC_ARM_REG_CPSR, 0x13)
        self.cpu.mem_map(KERNEL_BASE, (len(self.image) + 0xFFF) & ~0xFFF, RX)
        self.cpu.mem_write(KERNEL_BASE, self.image)
        self.cpu.mem_map(RETURN, 0x1000, RX)
        self.pool_pages = create_string_buffer(POOL_SIZE)
        for va in (POOL, USER_POOL):
            self.cpu.mem_map_ptr(va, POOL_SIZE, RW, addressof(self.pool_pages))
        self.cpu.mem_map(FALLBACK_POOL, 0x20000, RW)
        self.cpu.mem_map(FIXTURE, 0x10000, RW)
        self.cpu.mem_map(STACK, 0x2000, RW)

        self.original = {
            sym["name"]: sym["address"] for sym in decode(self.image)["symbols"]
            if sym["name"] in PRIMITIVES
        }
        if self.original.keys() != PRIMITIVES:
            raise ValueError("the stock kernel primitive set differs")
        self.symbols = dict(self.original)
        self.external_symbols: dict[str, int] = {}
        self.unresolved: dict[int, str] = {}
        self.code_ranges = [(KERNEL_BASE, KERNEL_BASE + len(self.image))]
        self.uipc = self.load_module("osal_uipc.ko", UIPC_BASE)
        self.ulog = self.load_module("osal_ulogio.ko", ULOG_BASE)
        self.timer: dict | None = None
        self.clock_reads: list[dict] = []
        self.hits: Counter = Counter()
        self.stop: dict | None = None
        self.bracket: tuple[int, str] | None = None
        self.cpu.hook_add(UC_HOOK_CODE, self._on_code)
        self.cpu.hook_add(UC_HOOK_MEM_INVALID, self._on_fault)

        self.pool_init = self._initialize_pool()
        self._fixture_client()
        self.ring, self.ring_start = self._fixture_recorder()

    def load_module(self, name: str, base: int, *, expected_sha256: str | None = None) -> dict[str, int]:
        raw = checked_input(self.tree / KMOD_RVA / name, expected_sha256)
        elf = ELFFile(BytesIO(raw))
        allocated = {
            index for index, section in enumerate(elf.iter_sections())
            if section["sh_flags"] & 2
        }
        for section in elf.iter_sections():
            if isinstance(section, RelocationSection) and section["sh_info"] in allocated:
                if any(rel["r_info_type"] not in (2, 28) for rel in section.iter_relocations()):
                    raise ValueError(f"{name}: unsupported loaded ARM relocation")
        self.cpu.mem_map(base, 0x20000, RW | UC_PROT_EXEC)
        result, starts, _ = LinkedHarnessV2._load_ko(
            self.cpu, raw, base, UNRESOLVED_BASE, self.external_symbols,
            self.unresolved, self.symbols,
        )
        self.symbols.update(result)
        for index, start in starts.items():
            section = elf.get_section(index)
            if section["sh_flags"] & 4 and section["sh_size"]:
                self.code_ranges.append((start, start + section["sh_size"]))
        if any(start + elf.get_section(index)["sh_size"] > base + 0x20000
               for index, start in starts.items()):
            raise ValueError(f"{name}: allocated sections escape the module window")
        if any(addr >= RETURN for addr in self.unresolved):
            raise ValueError("unresolved imports escape the reserved trap page")
        return result

    def _on_code(self, cpu, address, _size, _):
        if self.bracket is not None and address == self.bracket[0]:
            self.stop = self._boundary(self.bracket[1], address)
            cpu.emu_stop()
        elif not self.executable(address):
            self.stop = self._boundary("execution outside original kernel code", address)
            cpu.emu_stop()
        else:
            self.hits[address] += 1

    def _on_fault(self, cpu, access, address, size, _value, _):
        target = cpu.reg_read(arm.UC_ARM_REG_PC)
        reason = self.unresolved.get(address, "unmapped or protected kernel access")
        self.stop = self._boundary(reason, target) | {
            "access": access, "address": address, "size": size
        }
        return False

    def executable(self, address: int) -> bool:
        return any(low <= address < high for low, high in self.code_ranges)

    def _boundary(self, reason: str, pc: int) -> dict:
        return {
            "reason": reason, "pc": pc,
            "r0_r3": [self.cpu.reg_read(reg) for reg in ARG_REGS],
        }

    def read(self, address: int, size: int) -> bytes:
        return bytes(self.cpu.mem_read(address, size))

    def words(self, address: int, count: int) -> list[int]:
        return list(struct.unpack(f"<{count}I", self.read(address, 4 * count)))

    def put(self, address: int, *values: int) -> None:
        self.cpu.mem_write(address, struct.pack(f"<{len(values)}I", *values))

    def execute(self, entry: int, *args: int, registers: dict | None = None,
                bracket: tuple[int, str] | None = None, expected_stop: str | None = None,
                budget: int = 2_000) -> dict:
        if not self.executable(entry):
            raise ValueError(f"kernel entry {entry:#x} is outside original code")
        if len(args) > len(ARG_REGS):
            raise ValueError("kernel call only accepts four register arguments")
        self.cpu.reg_write(arm.UC_ARM_REG_CPSR, 0x13)
        self.cpu.reg_write(arm.UC_ARM_REG_SP, SP)
        self.cpu.reg_write(arm.UC_ARM_REG_LR, RETURN)
        for index, reg in enumerate(ARG_REGS):
            self.cpu.reg_write(reg, args[index] if index < len(args) else 0)
        for reg, value in (registers or {}).items():
            self.cpu.reg_write(reg, value)
        self.hits.clear()
        self.stop = None
        self.bracket = bracket
        try:
            self.cpu.emu_start(entry, RETURN, count=budget)
        except UcError as error:
            if self.stop is None:
                raise ReplayBoundary(
                    self._boundary(str(error), self.cpu.reg_read(arm.UC_ARM_REG_PC))
                ) from error
        finally:
            self.bracket = None
        pc = self.cpu.reg_read(arm.UC_ARM_REG_PC)
        if expected_stop is not None:
            if self.stop is None or self.stop["reason"] != expected_stop:
                raise ReplayBoundary(self.stop or self._boundary("missing expected kernel boundary", pc))
        else:
            if self.stop is not None or pc != RETURN:
                raise ReplayBoundary(self.stop or self._boundary("kernel instruction budget", pc))
            if self.cpu.reg_read(arm.UC_ARM_REG_SP) != SP or self.words(STACK + 4, 1) != [0]:
                raise ReplayBoundary(self._boundary("kernel stack or preemption depth imbalance", pc))
        names = {address: name for name, address in self.symbols.items()}
        return {
            "entry": entry, "r0": self.cpu.reg_read(arm.UC_ARM_REG_R0), "stop": self.stop,
            "instructions": sum(self.hits.values()),
            "known_paths": {names[pc]: hits for pc, hits in sorted(self.hits.items()) if pc in names},
        }

    def _initialize_pool(self) -> dict:
        # Resume at the original post-allocation slice. The backing arena is input.
        init = self.uipc["k_uipc_init"]
        global_slot = self.words(init + 0x2260 - 0x207C, 1)[0]
        primary = self.execute(
            init + 0x20CC - 0x207C, POOL,
            registers={arm.UC_ARM_REG_R4: global_slot, arm.UC_ARM_REG_R5: 0},
            expected_stop="udif_cdev_register", budget=200_000,
        )
        if self.words(POOL, 5) != [POOL_SIZE, 0x20000, 0x40000, 0x8000, 4]:
            raise ValueError("original UIPC pool header differs")
        fallback = self.execute(self.uipc["osal_alloc_init.clone.2"], FALLBACK_POOL)
        return {"primary": primary, "fallback": fallback}

    def _fixture_client(self) -> None:
        client, task = FIXTURE + 0x1400, FIXTURE + 0x1600
        self.put(UDIF_FILE + 4, UDIF_FILE + 8)
        self.put(UDIF_FILE + 8, client)
        self.put(client + 0x10, 0xA1234, USER_POOL)
        self.put(STACK + 8, 0x60000000, task)
        self.put(task + 0xCC, 0xA1234)

    def _fixture_recorder(self) -> tuple[int, int]:
        # One enabled type-2 recording channel with the original lookup geometry.
        enabled = self.words(self.ulog["ulogio_api_handler"] + 0x0904 - 0x0790, 1)[0]
        lookup = self.ulog["ulogio_lbm_lookup_table_find"]
        global_table = self.words(lookup + 0x19D8 - 0x194C, 1)[0]
        table, descriptor = FIXTURE + 0x100, FIXTURE + 0x300
        ring, start = FIXTURE + 0x400, FIXTURE + 0x800
        self.put(enabled, 1)
        self.put(global_table, 4, table, 0, 0)
        self.put(table + (LOG_ID & 3) * 8, LOG_ID, descriptor)
        self.cpu.mem_write(descriptor + 0xE, struct.pack("<h", 1))
        self.put(descriptor + 0x18, ring)
        self.put(ring, 0, start, RING_SIZE, RING_SIZE - 1, start, start, start, 0, 0)
        return ring, start

    def ioctl(self, command: int, user_argument: int) -> dict:
        self.put(UDIF_IOCTL, command, user_argument)
        return self.execute(self.uipc["__k_uipc_cdev_ioctl"], UDIF_FILE, UDIF_IOCTL)

    def consume(self) -> dict:
        worker = self.ulog["__ulogio_listener_thread_entry"]
        result = self.execute(
            worker, QUEUE, bracket=(worker + 0x0F78 - 0x0F40, "worker iteration complete"),
            expected_stop="worker iteration complete",
        )
        for name in ("osal_rcv_msg_tmo", "ulogio_lbm_record", "osal_free_msg", "vpool_free"):
            if result["known_paths"].get(name) != 1:
                raise ValueError(f"original logger worker did not execute {name} once")
        return result

    def register_timer(self) -> dict:
        if self.timer is not None:
            raise ValueError("the timer fixture is already initialized")
        platform = struct.unpack_from("<I", self.image, 0x603C9354 - KERNEL_BASE)[0]
        descriptor = struct.unpack_from("<I", self.image, platform + 0x14 - KERNEL_BASE)[0]
        page = struct.unpack_from("<I", self.image, descriptor + 0x10 - KERNEL_BASE)[0]
        if (platform, descriptor, page) != (0x604D9084, 0x604D932C, 0xF2403500):
            raise ValueError("the pinned hwtimer0 platform descriptor differs")
        self.cpu.mem_protect(0x604BE000, 0x1000, RW)
        probe = self.execute(
            0x6012534C, registers={arm.UC_ARM_REG_R4: 0, arm.UC_ARM_REG_R5: platform},
            bracket=(0x601253A0, "clock descriptor initialized"),
            expected_stop="clock descriptor initialized",
        )
        if self.words(0x604BE020, 1) != [page]:
            raise ValueError("original hwtimer descriptor was not initialized")
        self.cpu.mem_map(CLOCK_PAGE, 0x1000, UC_PROT_READ)
        self.cpu.hook_add(UC_HOOK_MEM_READ, self._on_clock_read,
                          begin=CLOCK_PAGE, end=CLOCK_PAGE + 0xFFF)

        timer = self.load_module("utimer.ko", TIMER_BASE)
        base = timer["utimer_get_syscnt"] - 0x144C
        if (timer["utimer_kif_counter"], self.original["hwtimer_read_clock_cpu"]) != (
            base + 0x1970, 0x601256EC,
        ):
            raise ValueError("original timer entry differs")
        registration = self.execute(timer["utimer_open_interface"])
        if registration["r0"] != 0:
            raise ValueError("original timer registration refused")
        state = self.words(base + 0x14B0, 1)[0]
        self.put(state, 1, 0, COUNTER_OFFSET, 0, 0)
        self.timer = {"probe": probe, "registration": registration, "state": state,
                      "handler": timer["utimer_kif_counter"]}
        return self.timer

    def set_counter(self, count: int) -> None:
        if self.timer is None or not 0 <= count <= 0xFFFFFFFF:
            raise ValueError("timer fixture or word is invalid")
        self.put(COUNTER_ADDRESS, count)
        self.clock_reads.clear()

    def _on_clock_read(self, cpu, _access, address, size, _value, _):
        if (address, size) != (COUNTER_ADDRESS, 4):
            self.stop = self._boundary("undeclared timer register", cpu.reg_read(arm.UC_ARM_REG_PC))
            cpu.emu_stop()
            return
        self.clock_reads.append({
            "address": address, "width": size, "value": self.words(address, 1)[0],
            "pc": cpu.reg_read(arm.UC_ARM_REG_PC),
        })

    def timer_hits(self) -> dict:
        if self.timer is None:
            return {}
        return {
            "utimer_kif_counter": self.hits[self.timer["handler"]],
            "hwtimer_read_clock_cpu": self.hits[self.original["hwtimer_read_clock_cpu"]],
        }
