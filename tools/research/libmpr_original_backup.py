"""Verify the stock ILCE-6400 read-only Backup UIPC path against its packaged BK4."""
from __future__ import annotations

import argparse
from hashlib import sha256
from pathlib import Path
from struct import pack

from src.a6400.execution.backup_service import BK4PresetState, DEFAULT_PRESET_SHA256
from tools.research import cpmap_shards
from tools.research import libmpr_iflog_contracts as receipts
from tools.research import libmpr_original_logger as orig
from tools.research import libmpr_original_logger_kernel as stock
from tools.research import libmpr_process_scope as scope

EVIDENCE = "E9858"
SCHEMA = "libmpr-original-backup-read-v1"
LEDGER = scope.MAP / "original-backup-read-contract.jsonl"
LEDGER_SHA256 = "1d4e9149bdf7cc6b3af2bd74e7dd2d90fe4489d82cb9ecf98e1c8c5f6049c8ba"
BACKUP_SHA256 = "63c69e991a8da77e301a7090c8ba6e4dcced43921e88415e3591cf0e96dbb2c6"
LIBBACKUP_SHA256 = "ab3ad7b492a1654bfa3f1468106785f933539fffcbe709f808af8dc2c59bbc15"
PRESET_REL = Path("0110_backup/SYSASTRA-DSLR/DX2/CX62600_UC2.bin")
PRESET = 0x62500000
MODULE_BASE = 0x60700000
OUTPUT = orig.USER_DATA + 0x100
QUEUE = 0x003E014D
SYNC_MSG = 0x80000005
COMMANDS = (stock.ALLOC, SYNC_MSG, stock.FREE)
OPERATIONS = (0x003C038C, 0x003C036C, 0x003CFFFF, 0x003C038C)
FACTORY_KEY = OPERATIONS[0]
BACKUP_READ = 0x1204
GUARD = b"\xD3" * 8
FILL = b"\xA7" * 16
LOCK_SYMBOLS = {"__rt_mutex_init", "__rt_rwsem_init", "rt_down_read", "rt_up_read", "memcmp"}
EXPECTED_BINDINGS = ((0x9F44, "osal_valloc_msg_wait", 0x3FED), (0x9F60, "osal_snd_sync_msg", 0x3EC9),
                     (0x9F64, "osal_free_msg", 0x4089))


def require(value, message):
    if not value:
        raise ValueError(message)


class BackupBridge(orig.LoggerBridge):
    """Use a separate read-only policy for the stock Backup provider and queue."""

    def __init__(self, tree: Path, preset_path: Path, *, provider_base: int) -> None:
        super().__init__(tree, provider_base=provider_base)
        library = self.image.by_name["libbackup.so"]
        require(sha256(library.data).hexdigest() == LIBBACKUP_SHA256, "The exact original libbackup.so differs")
        self.backup = library.base
        for va, symbol, entry in EXPECTED_BINDINGS:
            record = self.image.places[self.backup + va]
            require((record["symbol"], record["provider"], record["value"]) == (symbol, "libosal_uipc.so", self.osal + entry),
                    "The original libbackup OSAL binding differs")
        preset = preset_path.read_bytes()
        require(sha256(preset).hexdigest() == DEFAULT_PRESET_SHA256, "The exact original packaged BK4 preset differs")
        self.preset = BK4PresetState(preset, DEFAULT_PRESET_SHA256)
        self.initialized = self.initialize_backup(preset)
        self.message = None
        self.last_allocation = None
        self.key = None
        self.output = None

    def initialize_backup(self, data: bytes) -> dict:
        kernel = self.kernel
        exact = {symbol["name"]: symbol["address"] for symbol in stock.decode(kernel.image)["symbols"]
                 if symbol["name"] in LOCK_SYMBOLS}
        require(exact.keys() == LOCK_SYMBOLS, "The original kernel Backup lock symbols differ")
        kernel.symbols.update(exact)
        module = kernel.load_module("backup.ko", MODULE_BASE, expected_sha256=BACKUP_SHA256)
        kernel.cpu.mem_map(PRESET, (len(data) + 0xFFF) & ~0xFFF, stock.UC_PROT_READ)
        kernel.cpu.mem_write(PRESET, data)
        init = module["backup_init"]
        stop = "before Backup device registration"
        locks = kernel.execute(init, bracket=(init + 0x5C, stop), expected_stop=stop, budget=10_000)
        require(locks["known_paths"].get("__rt_mutex_init") == locks["known_paths"].get("__rt_rwsem_init") == 256,
                "The original module did not initialize all 256 locks")
        preset = kernel.execute(module["Data_init"], PRESET, budget=1000)
        require(preset["r0"] == 0, "The original Backup parser rejected the preset")
        route = module["backup_osal_init"]
        stop = "original Backup sync registration returned"
        registered = kernel.execute(route, bracket=(route + 0x24, stop), expected_stop=stop, budget=2000)
        require(registered["r0"] == 0 and registered["stop"]["r0_r3"][3] == QUEUE
                and registered["known_paths"].get("reg_sync_msg_queue_cb") == 1,
                "The original Backup sync queue registration failed")
        return {
            "locks": locks["instructions"], "lock_pairs": 256, "data_init": preset["instructions"],
            "registration": registered["instructions"], "queue": QUEUE,
            "callback": module["func_cb_sync"] - module["Backup_read"] + 0xEC8,
            "dispatcher": module["backup_osal_call_func"] - module["Backup_read"] + 0xEC8,
        }

    def _service_ioctl(self, event: dict) -> int:
        fd, command, argument, _ = event["r0_r3"]
        if (event["interrupt"], event["syscall"], event["svc_pc"], event["cpsr"] & 0x3F, fd) != (
            2, orig.IOCTL_SYSCALL, self.libc + orig.SVC_RVA, 0x10, orig.USER_FD,
        ):
            raise stock.ReplayBoundary(event | {"reason": "undeclared Backup SVC"})
        if (bytes(self.user.mem_read(event["svc_pc"], 4)) != pack("<I", 0xEF000000)
                or not orig.in_range(argument, 8, orig.USER_STACK, orig.USER_STACK_SIZE)):
            raise stock.ReplayBoundary(event | {"reason": "undeclared Backup ioctl argument range"})
        queue, content = self.words(argument, 2)
        event.update(queue=queue, command=command, content=content)
        call_index = len(self.syscalls)
        if queue != QUEUE or call_index >= len(COMMANDS) or COMMANDS[call_index] != command:
            raise stock.ReplayBoundary(event | {"reason": "undeclared Backup queue or ioctl order"})
        message = self.message
        if command == stock.ALLOC:
            if message is not None or not orig.in_range(content, 12, orig.USER_STACK, orig.USER_STACK_SIZE):
                raise stock.ReplayBoundary(event | {"reason": "undeclared Backup allocation extent or lifetime"})
            out, size, flags = self.words(content, 3)
            if (size, flags) != (64, 1) or not orig.in_range(out, 4, orig.USER_STACK, orig.USER_STACK_SIZE):
                raise stock.ReplayBoundary(event | {"reason": "undeclared Backup allocation format"})
            event.update(size=size, flags=flags)
        elif command == SYNC_MSG:
            if (message is None or not orig.in_range(content, 12, orig.USER_STACK, orig.USER_STACK_SIZE)
                    or self.words(content, 3) != [message, 0, 0]):
                raise stock.ReplayBoundary(event | {"reason": "undeclared Backup sync ioctl arguments"})
            request = self.words(message, 8)
            if request != [3, 0, 2, QUEUE, 0, 0, self.key, self.output]:
                raise stock.ReplayBoundary(event | {"reason": "undeclared original Backup read message", "words": request})
            event["request_words"] = request
        elif message != content:
            raise stock.ReplayBoundary(event | {"reason": "undeclared Backup free or ownership"})
        try:
            result = self.kernel.ioctl(command, argument)
        except stock.ReplayBoundary as error:
            raise stock.ReplayBoundary(event | {"kernel_boundary": error.receipt}) from error
        if result["r0"] != 0:
            raise stock.ReplayBoundary(event | {"reason": "unexpected original Backup ioctl status", "kernel": result})
        event["kernel"] = result
        if command == stock.ALLOC:
            allocated = self.words(out, 1)[0]
            if not orig.in_range(allocated - 12, 76, stock.USER_POOL, stock.POOL_SIZE):
                raise stock.ReplayBoundary(event | {"reason": "original Backup allocator returned foreign memory"})
            self.message = self.last_allocation = allocated
        elif command == SYNC_MSG:
            event["reply_words"] = self.words(message, 8)
        else:
            self.message = None
        self.syscalls.append(event)
        return result["r0"]

    def read(self, key: int) -> dict:
        require(key in OPERATIONS and self.message is None, "Undeclared Backup key or outstanding message")
        self.key, self.output = key, OUTPUT
        self.syscalls.clear()
        self.user.mem_write(OUTPUT - len(GUARD), GUARD + FILL + GUARD)
        sites = tuple(self.osal + (entry & ~1) for _, _, entry in EXPECTED_BINDINGS)
        result = self.call(self.backup + BACKUP_READ + 1, key, OUTPUT, svc_limit=3, trace_sites=sites)
        present = self.preset.search_id(key) is not None
        expected = self.preset.read_unit(key) if present else b""
        code = len(expected) if present else 0xFFFFFFFF
        guarded = bytes(self.user.mem_read(OUTPUT - len(GUARD), len(FILL) + 2 * len(GUARD)))
        require(len(expected) <= len(FILL) and guarded == GUARD + expected + FILL[len(expected):] + GUARD,
                "The original Backup user output or guards differ")
        require(result["r0"] == code and self.message is None and len(self.syscalls) == 3,
                "The original Backup_read result or pool lifetime differs")
        require(tuple(call["pc"] for call in result["trace_sites"]) == sites, "The original Backup OSAL entries differ")
        allocate, sync, free = self.syscalls
        for row, name in ((allocate, "vpool_alloc"), (sync, "func_cb_sync"), (sync, "backup_osal_call_func"),
                          (sync, "Backup_read"), (sync, "Data_SearchId"), (free, "vpool_free")):
            require(row["kernel"]["known_paths"].get(name) == 1, "The original Backup callback or pool path differs")
        require(sync["reply_words"] == [3, code, 2, QUEUE, 0, 0, key, OUTPUT], "The original Backup reply words differ")
        return {"key": key, "status": result["r0"], "output_size": len(expected), "output_sha256": receipts.digest(expected),
                "descriptor_present": present, "allocation_offset": self.last_allocation - stock.USER_POOL,
                "user_instructions": result["instructions"],
                "kernel_instructions": [event["kernel"]["instructions"] for event in self.syscalls],
                "kernel_paths": [event["kernel"]["known_paths"] for event in self.syscalls]}


def build(tree: Path, preset_path: Path, reverse: bool) -> dict:
    layouts = []
    for base in sorted(orig.LINKED_SETS_BY_PROVIDER_BASE, reverse=reverse):
        bridge = BackupBridge(tree, preset_path, provider_base=base)
        order = reversed(OPERATIONS) if reverse else OPERATIONS
        cases = [bridge.read(key) for key in order]
        require(len({case["allocation_offset"] for case in cases}) == 1,
                "The original Backup allocator did not recycle the returned block")
        require(bridge.preset.read_unit(OPERATIONS[0]) != bridge.preset.read_unit(OPERATIONS[1]),
                "The independent original positive control bytes are identical")
        layouts.append({"setup": bridge.initialized, "cases": sorted(cases, key=lambda row: row["key"])})
    require(layouts[0] == layouts[1], "The original Backup results differ by linked layout")
    return {"schema": SCHEMA, "evidence": EVIDENCE, "preset_sha256": DEFAULT_PRESET_SHA256,
            "backup_module_sha256": BACKUP_SHA256, "backup_library_sha256": LIBBACKUP_SHA256,
            "provider_bases": sorted(orig.LINKED_SETS_BY_PROVIDER_BASE), "commands": COMMANDS, **layouts[0]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("record", "verify"))
    parser.add_argument("--tree", type=Path, default=scope.DEV)
    parser.add_argument("--preset", type=Path)
    parser.add_argument("--ledger", type=Path, default=LEDGER)
    parser.add_argument("--reverse", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "record":
        require(not args.ledger.exists(), f"Refusing to overwrite {args.ledger}")
    else:
        pinned = args.ledger.read_bytes().replace(b"\r\n", b"\n")
        require(receipts.digest(pinned) == LEDGER_SHA256, "The pinned E9858 ledger differs")
    preset_path = args.preset or args.tree.parents[1] / PRESET_REL
    result = receipts.encode(build(args.tree, preset_path, args.reverse)) + b"\n"
    if args.command == "record":
        cpmap_shards.atomic_write(args.ledger, result.decode("ascii"))
    else:
        require(result == pinned, "The original Backup replay differs from the ledger")
    print(f"{EVIDENCE}: exact Backup read, missing-key and reuse controls passed in both layouts, SHA-256 {receipts.digest(result)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
