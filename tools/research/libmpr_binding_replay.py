"""Replay original libmpr lazy resolution against the pinned E2752 lookup scope."""
from __future__ import annotations

from itertools import groupby
import hashlib
import json
from pathlib import Path
import struct

from tools.research import elf_plt_providers as ep
from tools.research import libmpr_process_scope as ps

EVIDENCE = "E9803"
SCHEMA = "libmpr-lazy-binding-v1"
SCOPE_SHA256 = "8b935b779ffe63675f507888a5395c18b624b87dd5082170257fd207f6237e7b"
MANIFEST_SHA256 = "49580858b322e4afd686f97afbc593c3898a976d76908f4dc3e04cf9f6974d28"
CERROR_LOOKUP_SHA256 = "ef3fc9d571809883b3fce976b129d175185191671e44a49b4a1894a90e4fbda1"
CERROR_UNDEFINED_PREFIX_SHA256 = "a09ef5b405d414e77a5734b4d1b7cc1c8f2b03e1653a5cbae3355a9f1b6f65a3"
CERROR_VERSION_SHA256 = "0a06392ad8fc0538652e024dd3794d3f14ca7b2568ce926551d061b8f141095c"
VERSION_CONTROL_STDERR_SHA256 = "ec4dcf46d0069365fe68add98f450219390bb9b8f2eccf93eb259a2d9297a5cb"
KERNEL_PATH = "nflasha3_unpacked/vmlinux.bin"
ARGV0 = "/usr/bin/im.elf"
SYSCALL_RESUME = 0x10B16
SETUP_HASH = 0x809C
SIGNAL_CERROR = 0xAE30
LOOKUP_RETURN = 0xA784
GOT_STORE = 0xA7AE
PAGE = 0x1000
KERNEL_SHA256 = "12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707"
EXCLUDED = {47: "late-dependency", 106: "late-dependency", 148: "weak-miss",
            230: "late-dependency", 336: "late-dependency"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def align(value, size=PAGE):
    return (value + size - 1) & -size


class _Probe:
    def __init__(self, tree: Path):
        import unicorn as u
        from unicorn import arm_const as a
        from src.a6400.execution.guest_kuser import extract_kuser_template

        self.u, self.a = u, a
        self.callee_saved = (a.UC_ARM_REG_R4, a.UC_ARM_REG_R5, a.UC_ARM_REG_R6, a.UC_ARM_REG_R7,
                             a.UC_ARM_REG_R8, a.UC_ARM_REG_R9, a.UC_ARM_REG_R10, a.UC_ARM_REG_R11)
        loaded = ps.load_inputs(tree)
        index, _ = ep.library_index(tree)
        global_, local = ps.scopes(loaded, index)
        self.elfs = dict(local[::-1] + global_[::-1])
        self.scope_labels = [[key for key, _ in scope] for scope in (global_, local)]
        self.tables = {name: (ps.definitions_by_name(elf), ps.defined_versions(elf))
                       for name, elf in self.elfs.items()}
        self.loader = loaded["ld"]
        self.lib = loaded["libmpr"]
        self.requests = ps.requested_versions(self.lib)
        self.manifest = [{"label": name, "path": elf.path.relative_to(tree).as_posix(),
                          "size": len(elf.raw), "sha256": digest(elf.raw)}
                         for name, elf in sorted(self.elfs.items())]
        encoded_manifest = json.dumps(self.manifest, sort_keys=True, separators=(",", ":")).encode("ascii")
        require(digest(encoded_manifest) == MANIFEST_SHA256, "Unexpected ELF in the pinned lookup scope")
        self.engine = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_ARM)
        self.engine.ctl_set_cpu_model(a.UC_CPU_ARM_CORTEX_A9)
        self.page_permissions = {}
        self.bases = {"im.elf": 0, "ld-linux.so.3": ep.LDBASE, "libmpr.so": ep.LBASE}
        p = ep.PROV_PAGE
        for name, elf in self.elfs.items():
            if name in self.bases:
                continue
            self.bases[name] = p
            p += align(max(end - p for _, end, _ in ep._mapped_segments(elf, p))) + PAGE
        self.arena = ep.LM
        self.map(ep.LM, ep.LM + 0x100000)
        self.map(ep.STACK - 0x10000, ep.STACK)
        self.map(ep.RT, ep.RT + PAGE, u.UC_PROT_READ | u.UC_PROT_EXEC)
        self.map(ep.TP - PAGE, ep.TP + PAGE)
        self.map(0xFFFF0000, 0xFFFF1000, u.UC_PROT_READ | u.UC_PROT_EXEC)
        template = extract_kuser_template(tree / KERNEL_PATH, KERNEL_SHA256)
        self.kuser_digest = digest(template)
        require(template[0x40:0x48] == struct.pack("<II", 0xF57FF05F, 0xE12FFF1E),
                "Unexpected original kuser barrier")
        self.engine.mem_write(0xFFFF0F60, template)
        self.words(0xFFFF0FF0, ep.TP)
        for name, elf in self.elfs.items():
            self.map_elf(elf, self.bases[name])
        self.relocate_loader()
        self.initialize_fatal_path()
        self.maps = {name: self.reserve(0x280) for name in self.elfs}
        for name, elf in self.elfs.items():
            self.link_map(name, elf)
            self.call(ep.LDBASE + SETUP_HASH, (self.maps[name],), 1000)
            if self.reg(a.UC_ARM_REG_PC) != ep.RT or not self.read_word(self.maps[name] + 0x178):
                raise RuntimeError(f"original setup_hash failed for {name}")
        scopes = []
        for labels in self.scope_labels:
            lst = self.reserve(4 * len(labels))
            self.words(lst, *[self.maps[n] for n in labels])
            record = self.reserve(8)
            self.words(record, lst, len(labels))
            scopes.append(record)
        scope = self.reserve(12)
        self.words(scope, *scopes, 0)
        self.scopes = scopes
        lib_map = self.maps["libmpr.so"]
        self.words(lib_map + 0x1CC, scope)
        deps = [lib_map] + [self.maps[n] for n in ep.closure(index, self.lib)]
        initfini = self.reserve((len(deps) + 1) * 4)
        self.words(initfini, *deps, 0)
        self.words(lib_map + 0x1F0, initfini)
        for off, _, _ in self.lib.rel_plt:
            self.words(ep.LBASE + off, ep.LBASE + ps.word(self.lib, off))
        self.dirtied = {}
        self.initial_context = self.engine.context_save()
        self.engine.hook_add(u.UC_HOOK_CODE, self.observe)
        self.engine.hook_add(u.UC_HOOK_INTR, self.interrupt)
        self.engine.hook_add(u.UC_HOOK_MEM_WRITE, self.observe_write)

    def map(self, lo, hi, prot=None):
        if prot is None:
            prot = self.u.UC_PROT_READ | self.u.UC_PROT_WRITE
        unmapped = [addr for addr in range(lo & -PAGE, align(hi), PAGE) if addr not in self.page_permissions]
        for _, group in groupby(enumerate(unmapped), key=lambda item: item[1] - PAGE * item[0]):
            run = [addr for _, addr in group]
            self.engine.mem_map(run[0], PAGE * len(run), prot)
            self.page_permissions.update((page, prot) for page in run)

    def map_elf(self, elf, base):
        for seg in elf.e.iter_segments():
            if seg["p_type"] != "PT_LOAD":
                continue
            start = base + seg["p_vaddr"]
            prot = sum(uc_flag for elf_flag, uc_flag in ((4, self.u.UC_PROT_READ),
                       (2, self.u.UC_PROT_WRITE), (1, self.u.UC_PROT_EXEC)) if seg["p_flags"] & elf_flag)
            self.map(start, start + seg["p_memsz"], prot)
            self.engine.mem_write(start, seg.data())

    def reserve(self, size):
        chosen = self.arena
        self.arena += align(size, 8)
        if self.arena > ep.LM + 0x100000:
            raise RuntimeError("metadata area exhausted")
        return chosen

    def words(self, at, *values):
        self.engine.mem_write(at, struct.pack(f"<{len(values)}I", *values))

    def read_word(self, at):
        return struct.unpack("<I", self.engine.mem_read(at, 4))[0]

    def string(self, value):
        data = value.encode("ascii") + b"\0"
        at = self.reserve(len(data))
        self.engine.mem_write(at, data)
        return at

    def read_string(self, address):
        chars = bytearray()
        while len(chars) < 512:
            c = self.engine.mem_read(address + len(chars), 1)[0]
            if not c:
                return chars.decode("ascii", errors="replace")
            chars.append(c)
        raise ValueError(f"unterminated string at {address:#x}")

    def reg(self, name):
        return self.engine.reg_read(name)

    def relocate_loader(self):
        symbols = {v["index"]: v for v in self.loader.dynsym}
        for rva, ix, kind in self.loader.rel_dyn + self.loader.rel_plt:
            addr = ep.LDBASE + rva
            if kind == 23 and ix == 0:
                value = ep.LDBASE + self.read_word(addr)
            elif kind in (21, 22) and symbols[ix]["shndx"] != "SHN_UNDEF":
                value = ep.LDBASE + symbols[ix]["value"]
            else:
                raise RuntimeError((rva, ix, kind))
            self.words(addr, value)

    def initialize_fatal_path(self):
        # Reconstitute the process's initial ARM TLS data. The startup scope orders
        # libstdc++ before libc. ARM TLS_DTV_AT_TP reserves the two-word TCB first.
        tls_offset = 8
        for name in self.scope_labels[0]:
            elf = self.elfs[name]
            for segment in elf.e.iter_segments():
                if segment["p_type"] != "PT_TLS":
                    continue
                tls_offset = align(tls_offset, segment["p_align"])
                self.engine.mem_write(ep.TP + tls_offset, segment.data())
                if name == "libc.so.6":
                    raw = ps.word(elf, 0xF6038)
                    require((0xF6038, 0, 19) in elf.rel_dyn and raw == 0x3C,
                            "Unexpected libc TLS relocation")
                    self.words(self.bases[name] + 0xF6038, tls_offset + raw)
                tls_offset += segment["p_memsz"]
        # dl_main's original startup stores (process_envvars is the next call).
        self.call(ep.LDBASE + 0x1660, (0, 0, 0), 100, end=ep.LDBASE + 0x16AA)
        require(self.reg(self.a.UC_ARM_REG_PC) == ep.LDBASE + 0x16AA, "Original dl_main setup failed")
        rtld_global = ep.LDBASE + self.loader.defined()["_rtld_global"]["value"]
        require(self.read_word(rtld_global + 0x4FC) != 0, "Initial loader TSD callback is missing")
        # The NPTL initializer uses these data and PLT relocations to install the
        # real libc TLS callback and pthread loader lock callbacks.
        pthread = self.elfs["libpthread.so.0"]
        pthread_base = self.bases["libpthread.so.0"]
        libc = self.elfs["libc.so.6"]
        catch_tsd = self.bases["libc.so.6"] + libc.defined()["__libc_dl_error_tsd"]["value"]
        symbols = {sym["index"]: sym["name"] for sym in pthread.dynsym}
        for off, index, kind in pthread.rel_dyn + pthread.rel_plt:
            if symbols.get(index) == "__libc_dl_error_tsd" and kind in (21, 22):
                self.words(pthread_base + off, catch_tsd)
            elif symbols.get(index) == "_rtld_global" and kind == 21:
                self.words(pthread_base + off, rtld_global)
        self.engine.reg_write(self.a.UC_ARM_REG_R4, pthread_base + pthread.sections[".got"]["sh_addr"])
        self.call(pthread_base + 0x4082, (), 100, end=pthread_base + 0x40BC)
        require(self.reg(self.a.UC_ARM_REG_PC) == pthread_base + 0x40BC, "Original NPTL setup failed")
        require(self.read_word(rtld_global + 0x4FC) == catch_tsd, "Original NPTL callback did not install")
        argv_symbol = self.loader.defined()["_dl_argv"]["value"]
        argv = self.reserve(8)
        self.words(argv, self.string(ARGV0), 0)
        self.words(ep.LDBASE + argv_symbol, argv)

    def link_map(self, name, elf):
        base = self.bases[name]
        at = self.maps[name]
        name_ptr = self.string(name)
        self.words(at, base, name_ptr, base + elf.sections[".dynamic"]["sh_addr"], 0, 0, at)
        dynfields = {0x30: ("DT_HASH", 4), 0x34: ("DT_STRTAB", 5),
                     0x38: ("DT_SYMTAB", 6), 0x7C: ("DT_JMPREL", 23),
                     0xE4: ("DT_VERSYM", 0x6fff_fff0), 0x14C: ("DT_GNU_HASH", 0x6fff_fef5)}
        for field, (tag, number) in dynfields.items():
            val = elf.tags.get(tag)
            if val is not None:
                dyn = self.reserve(8)
                self.words(dyn, number, base + val)
                self.words(at + field, dyn)
        # Populate exact ELF version records without predicting any lookup outcome.
        versions = ps.defined_versions(elf)
        requests = ps.requested_versions(elf)
        count = max(versions.keys(), default=0) + 1
        table = self.reserve(count * 16)
        for i, (h, v) in versions.items():
            request = requests.get(i)
            hidden = 0x8000 if request and request["hidden"] else 0
            filename = self.string(request["file"]) if request else 0
            self.words(table + i * 16, self.string(v), h, hidden, filename)
        self.words(at + 0x170, table, count)
        if "DT_VERSYM" in elf.tags:
            self.words(at + 0x1A4, base + elf.tags["DT_VERSYM"])
        kind = 0 if name == "im.elf" else 1 if name in self.scope_labels[0] else 2
        self.words(at + 0x194, kind | 0x14)
        self.words(at + 0x204, elf.tags.get("DT_FLAGS_1", 0))

    def observe(self, uc, pc, _size, _user):
        self.instructions += 1
        if pc in (0xFFFF0F60, 0xFFFF0FA0, 0xFFFF0FC0, 0xFFFF0FE0):
            self.kuser_calls.append(pc)
        if pc == ep.LDBASE + ep.LD_MRC:
            self.mrc_count += 1
        elif pc == ep.LDBASE + ep.LD_LOOKUP:
            self.actual_lookup = self.read_string(self.reg(self.a.UC_ARM_REG_R0))
            versions = self.read_word(self.reg(self.a.UC_ARM_REG_SP))
            self.actual_version = self.read_string(self.read_word(versions)) if versions else None
            self.lookup_request_map = self.reg(self.a.UC_ARM_REG_R1)
        elif pc == ep.LDBASE + LOOKUP_RETURN:
            self.lookup_return = (self.reg(self.a.UC_ARM_REG_R0), self.read_word(self.reg(self.a.UC_ARM_REG_SP) + 0x14))
        elif pc == ep.LDBASE + SIGNAL_CERROR:
            regs = (self.a.UC_ARM_REG_R1, self.a.UC_ARM_REG_R2, self.a.UC_ARM_REG_R3)
            self.actual_error = tuple(self.read_string(self.reg(reg)) for reg in regs)
            self.cerror_return = (self.reg(self.a.UC_ARM_REG_LR) & ~1) - ep.LDBASE

    def observe_write(self, uc, _kind, address, size, value, _user):
        for page in range(address & -PAGE, align(address + size), PAGE):
            if page in self.page_permissions and page not in self.dirtied:
                self.dirtied[page] = bytes(uc.mem_read(page, PAGE))
        got = ep.LBASE + self.lib.tags["DT_PLTGOT"]
        if address < got + 12 + 4 * len(self.lib.rel_plt) and address + size > got:
            self.got_writes.append((self.reg(self.a.UC_ARM_REG_PC), address, size, value))

    def interrupt(self, uc, interrupt, _user):
        registers = (self.a.UC_ARM_REG_PC, self.a.UC_ARM_REG_R7, self.a.UC_ARM_REG_R0, self.a.UC_ARM_REG_R1,
                     self.a.UC_ARM_REG_R2, self.a.UC_ARM_REG_R3)
        self.actual_interrupt = [interrupt, *map(self.reg, registers)]
        pc, syscall, fd, vector, count = self.actual_interrupt[1:6]
        if (interrupt == 2 and pc == ep.LDBASE + SYSCALL_RESUME and syscall == 146 and fd == 2 and 0 < count <= 64
                and len(self.stderr) == 0 and ep.STACK - 0x10000 <= vector <= ep.STACK - 8 * count):
            # Only bounded guest stderr. Consume the guest iovec in memory, without
            # dispatching actual host syscalls. Original ARM execution then resumes.
            payload = bytearray()
            for i in range(count):
                at, size = struct.unpack('<II', self.engine.mem_read(vector + i * 8, 8))
                pages = range(at & -PAGE, align(at + size), PAGE)
                if len(payload) + size > 4096 or (size and any(
                        not self.page_permissions.get(p, 0) & self.u.UC_PROT_READ for p in pages)):
                    raise ValueError(f"Invalid guest writev iovec at {pc:#x}")
                if size:
                    payload.extend(self.engine.mem_read(at, size))
            self.stderr.extend(payload)
            self.writev_size = len(payload)
            self.writev_call = self.actual_interrupt[:]
            uc.reg_write(self.a.UC_ARM_REG_R0, len(payload))
            return
        uc.emu_stop()

    def call(self, entry, args, max_insns, end=ep.RT):
        self.actual_lookup = None
        self.actual_version = None
        self.actual_error = None
        self.cerror_return = None
        self.actual_interrupt = None
        self.lookup_request_map = None
        self.lookup_return = None
        self.instructions = 0
        self.mrc_count = 0
        self.got_writes = []
        self.kuser_calls = []
        self.stderr = bytearray()
        self.writev_size = 0
        self.writev_call = None
        registers = (self.a.UC_ARM_REG_R0, self.a.UC_ARM_REG_R1, self.a.UC_ARM_REG_R2, self.a.UC_ARM_REG_R3)
        for reg, value in zip(registers, args):
            self.engine.reg_write(reg, value)
        self.engine.reg_write(self.a.UC_ARM_REG_CPSR, 0x10)
        self.engine.reg_write(self.a.UC_ARM_REG_C13_C0_3, ep.TP)
        self.engine.reg_write(self.a.UC_ARM_REG_SP, ep.STACK - 0x100)
        self.engine.reg_write(self.a.UC_ARM_REG_LR, ep.RT | 1)
        try:
            self.engine.emu_start(entry | 1, end, count=max_insns)
        except self.u.UcError as e:
            return str(e)
        return None

    def resolve(self, symbol, request):
        for labels in self.scope_labels:
            matched = ps.lookup(symbol, request, [(n, self.elfs[n]) for n in labels], self.tables, True)
            if matched:
                _, provider, definition = matched
                return provider, definition
        return None, None

    def set_search_scope(self, i, labels):
        self.restore_slot_state()
        require(len(labels) == len(self.scope_labels[i]), "Control changes scope size")
        lst = self.read_word(self.scopes[i])
        self.words(lst, *[self.maps[n] for n in labels])
        self.scope_labels[i] = labels

    def substitute_version(self, index, filename, version):
        self.restore_slot_state()
        require(self.requests[index]["file"] == filename, "Unexpected original requested version file")
        require(any(name == version for _, name in ps.defined_versions(self.elfs[filename]).values()),
                "Requested control version is absent from the ELF version definitions")
        version_table = self.read_word(self.maps["libmpr.so"] + 0x170)
        at = version_table + index * 16
        original = (at, self.read_word(at), self.read_word(at + 4), self.requests[index])
        self.requests[index] = dict(self.requests[index], name=version, hash=ps.elf_hash(version))
        self.words(at, self.string(version), ps.elf_hash(version))
        return original

    def restore_version(self, index, original):
        self.restore_slot_state()
        at, name_ptr, version_hash, request = original
        self.words(at, name_ptr, version_hash)
        self.requests[index] = request

    def restore_slot_state(self):
        for address, saved in self.dirtied.items():
            self.engine.mem_write(address, saved)
        self.dirtied.clear()
        self.engine.context_restore(self.initial_context)

    def run_slot(self, slot, row, check_e2752=True, reject_version=False):
        self.restore_slot_state()
        off, symbol_index, kind = self.lib.rel_plt[slot]
        require(symbol_index == row["dynsym"] and kind == ep.R_ARM_JUMP_SLOT and int(row["slot"], 16) == off,
                f"Slot {slot}: unexpected original relocation")
        initial = ep.LBASE + ps.word(self.lib, off)
        require(self.read_word(ep.LBASE + off) == initial, f"Slot {slot}: lazy GOT word was not restored")
        version_idx = self.lib.versym[symbol_index] & 0x7fff
        request = self.requests.get(version_idx)
        provider, definition = self.resolve(row["sym"], request)
        if check_e2752 and provider != row["prov"]:
            raise ValueError(f"Slot {slot}: version-aware reference lookup differs from E2752")
        expected_saved = [0x51000000 + 4 * i for i in range(len(self.callee_saved))]
        for reg, value in zip(self.callee_saved, expected_saved):
            self.engine.reg_write(reg, value)
        error = self.call(ep.LDBASE + ep.LD_FIXUP, (self.maps["libmpr.so"], slot*8), 50000)
        pc = self.reg(self.a.UC_ARM_REG_PC)
        result = self.reg(self.a.UC_ARM_REG_R0)
        got = self.read_word(ep.LBASE + off)
        actual = self.actual_lookup
        version = request["name"] if request else None
        context_ok = (not error and actual == row["sym"] and self.actual_version == version
                      and self.lookup_request_map == self.maps["libmpr.so"] and self.mrc_count == 1
                      and self.kuser_calls in ([], [0xFFFF0FA0]))
        want = None
        if definition:
            require(definition["type"] in (0, 1, 2, 5), f"Slot {slot}: unsupported provider symbol type")
            want = self.bases[provider] + definition["value"]
            sym = self.bases[provider] + self.elfs[provider].tags["DT_SYMTAB"] + 16 * definition["index"]
            ok = (context_ok and pc == ep.RT and self.actual_interrupt is None and not self.stderr
                  and self.reg(self.a.UC_ARM_REG_SP) == ep.STACK - 0x100
                  and [self.reg(reg) for reg in self.callee_saved] == expected_saved
                  and got == want == result and self.lookup_return == (self.maps[provider], sym)
                  and self.got_writes == [(ep.LDBASE + GOT_STORE, ep.LBASE + off, 4, want)])
        else:
            ok = context_ok and self.verify_fatal(row, initial, got, reject_version)
        require(ok, f"Slot {slot}: replay failed at {pc:#x}, GOT {got:#x}, instructions {self.instructions}")
        return {
            "slot": slot, "dynsym": symbol_index, "rel_plt_va": self.lib.tags["DT_JMPREL"] + 8 * slot,
            "got_rva": off, "version_index": version_idx, "provider": provider,
            "provider_dynsym": definition["index"] if definition else None,
            "provider_st_value": definition["value"] if definition else None,
            "got_before": initial, "got_after": got, "result": result if definition else None,
            "store_pc": GOT_STORE if definition else None,
            "terminal_status": None if definition else result,
            "cerror_call_pc": self.cerror_return - 4 if self.cerror_return else None,
            "writev_pc": self.writev_call[1] - ep.LDBASE - 2 if self.writev_call else None,
            "exit_pc": self.actual_interrupt[1] - ep.LDBASE - 2 if self.actual_interrupt else None,
            "stderr_size": self.writev_size, "stderr_sha256": digest(self.stderr) if self.stderr else None,
            "instructions": self.instructions, "kuser_barriers": len(self.kuser_calls),
        }

    def verify_fatal(self, row, initial, got, reject_version):
        if (row["bind"] != "GLOBAL" or not self.actual_error or got != initial or self.got_writes
                or self.lookup_return is not None or not self.actual_interrupt or not self.writev_call
                or self.actual_interrupt[:4] != [2, ep.LDBASE + SYSCALL_RESUME, 248, 127]):
            return False
        obj, category, detail = self.actual_error
        if obj != "libmpr.so":
            return False
        if reject_version:
            detail_ok = (self.cerror_return == 0x7770 and digest(category.encode("ascii")) == CERROR_VERSION_SHA256
                         and digest(self.stderr) == VERSION_CONTROL_STDERR_SHA256)
        else:
            prefix, separator, symbol = detail.rpartition(row["sym"])
            detail_ok = (self.cerror_return == 0x7E4A and symbol == "" and bool(separator)
                         and digest(category.encode("ascii")) == CERROR_LOOKUP_SHA256
                         and digest(prefix.encode("ascii")) == CERROR_UNDEFINED_PREFIX_SHA256)
        expected = (": ".join((ARGV0, category, obj, detail)) + "\n").encode("ascii")
        return detail_ok and self.stderr == expected and self.writev_size == len(expected)


def build(tree: Path, reverse: bool = False) -> list[dict]:
    """Return the canonical 566 verified lazy slot outcomes and their input manifest."""
    ledger = ps.LEDGER.read_text(encoding="utf-8")
    require(ps.sha256_text(ledger) == SCOPE_SHA256, "Unexpected E2752 scope ledger digest")
    source_header, *source_rows = map(json.loads, ledger.splitlines())
    by_index = {row["dynsym"]: row for row in source_rows}
    probe = _Probe(tree)
    require(probe.scope_labels == [source_header["global_scope"], source_header["local_scope"]],
            "Original scope order disagrees with E2752")
    slots = [slot for slot in range(len(probe.lib.rel_plt)) if slot not in EXCLUDED]
    require(len(slots) == 566, "Unexpected lazy binding slot count")
    rows = [probe.run_slot(slot, by_index[probe.lib.rel_plt[slot][1]])
            for slot in (reversed(slots) if reverse else slots)]
    require(sum(row["provider"] is not None for row in rows) == 279, "Unexpected bound provider count")
    require(sum(row["kuser_barriers"] for row in rows) == 88, "Unexpected original kuser barrier count")
    controls = _controls(probe, source_rows)
    return [{
        "record": "header", "schema": SCHEMA, "evidence": EVIDENCE,
        "inputs": probe.manifest, "scope": probe.scope_labels, "bases": probe.bases, "controls": controls,
        "kernel": {"path": KERNEL_PATH, "sha256": KERNEL_SHA256, "kuser_sha256": probe.kuser_digest},
        "e2752_sha256": SCOPE_SHA256,
        "excluded": [{"slot": slot, "reason": why} for slot, why in EXCLUDED.items()],
    }, *sorted(rows, key=lambda row: row["slot"])]


def _controls(probe: _Probe, rows: list[dict]) -> dict:
    by_name = {row["sym"]: row for row in rows}
    slots = {idx: i for i, (_, idx, _) in enumerate(probe.lib.rel_plt)}
    version_row = by_name["pclose"]
    version_slot = slots[version_row["dynsym"]]
    baseline = probe.run_slot(version_slot, version_row)
    version_idx = baseline["version_index"]
    original_version = probe.substitute_version(version_idx, "libc.so.6", "GLIBC_2.11")
    wrong_version = probe.run_slot(version_slot, version_row, check_e2752=False, reject_version=True)
    probe.restore_version(version_idx, original_version)
    restored = probe.run_slot(version_slot, version_row)
    require(restored == baseline and wrong_version["terminal_status"] == 127,
            "Requested-version control did not discriminate or restore the original binding")
    scope_row = by_name["lseek"]
    scope_slot = slots[scope_row["dynsym"]]
    baseline_scope = probe.run_slot(scope_slot, scope_row)
    labels = probe.scope_labels[0][:]
    alternate_order = labels[:]
    one, two = (labels.index(name) for name in ("libpthread.so.0", "libc.so.6"))
    alternate_order[one], alternate_order[two] = labels[two], labels[one]
    probe.set_search_scope(0, alternate_order)
    alternate_provider = probe.run_slot(scope_slot, scope_row, check_e2752=False)
    probe.set_search_scope(0, labels)
    restored_scope = probe.run_slot(scope_slot, scope_row)
    require(restored_scope == baseline_scope and baseline_scope["provider"] == "libpthread.so.0"
            and alternate_provider["provider"] == "libc.so.6", "Search-order control did not discriminate providers")
    return {
        "version": {"slot": version_slot, "original": "GLIBC_2.4", "substitute": "GLIBC_2.11",
                    "original_receipt": baseline, "substituted_receipt": wrong_version, "restored": True},
        "scope_order": {"slot": scope_slot, "swapped_startup_positions": [one, two],
                        "original_receipt": baseline_scope, "swapped_receipt": alternate_provider,
                        "restored": True},
    }
