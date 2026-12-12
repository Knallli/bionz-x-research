"""Read guest RAM of a saved a6700 co-sim rung offline (F-036, P-004 T3).

A pair rung (``~/a6700-store/cosim/<rung>/``) holds the CP and AP qcow2 files; each carries an
internal snapshot whose tag is the rung name (``pair.manifest.json``: ``tag``). The snapshot's
vmstate is a QEMU migration stream stored in the qcow2 "vm state" area. This tool reads the qcow2
cluster tables, walks the stream's RAM section (page records only, never device state), keeps
an index of where each guest page lives, and reads bytes from it. No QEMU process is started and
nothing is written to the qcow2 files.

Usage, from the repository root (run where the store is: WSL ``python3`` or the Windows venv
with ``--store \\\\wsl.localhost\\Debian\\home\\<user>\\a6700-xfs\\store``, the target of the
``~/a6700-store`` symlink, which does not resolve over the UNC path):

    python -m tools.research.a6700_ram --rung e9590 --cp 0x1705D04 --len 0x40 --words
    python -m tools.research.a6700_ram --rung e9590 --cp 0x1239438 --ptrs --len 0x20
    python -m tools.research.a6700_ram --rung e9590 --ap 0x400100000 --len 64
    python -m tools.research.a6700_ram --rung e9590 --cp --blocks       # RAM blocks of the stream
    ... --qcow2 PATH --tag TAG instead of --rung; --json

Addresses are guest physical addresses. CP code and data run identity-mapped (image VA = PA), so
CP addresses from ``a6700_refs`` and the notes work directly. AP addresses are physical (RAM at
``0x4_0000_0000``); kernel or user virtual addresses are not translated. ``--words`` prints
little-endian words, ``--ptrs`` adds the CP image label of each word that points into the image
(``cpapp-b.bin``: Thumb code or data). A page never written to the stream (an unmapped or
never-touched page) is reported as absent, not as zeros; a zero page record is real zeros.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import sys
import zlib
from array import array
from dataclasses import dataclass, field
from pathlib import Path
from typing import BinaryIO, Sequence

from project_paths import a6700_store, normalize_wsl_path

REPO_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = REPO_ROOT / "artifacts" / ".cache" / "a6700_ram"     # git-ignored (.cache/)
DEFAULT_STORE = a6700_store()   # A6700_STORE, host config key a6700_store, then ~/a6700-store
PAGE = 4096
QCOW_MAGIC = b"QFI\xfb"
QEVM_MAGIC = 0x5145564D

# Migration stream section types and RAM record flags (QEMU migration/savevm.c, ram.c).
SEC_START, SEC_PART, SEC_END, SEC_FULL, SEC_SUB, SEC_VMDESC, SEC_CONFIG = 1, 2, 3, 4, 5, 6, 7
SEC_EOF, SEC_FOOTER = 0, 0x7E
F_ZERO, F_MEM_SIZE, F_PAGE, F_EOS, F_CONTINUE = 0x02, 0x04, 0x08, 0x10, 0x20
F_XBZRLE, F_MULTIFD_FLUSH = 0x40, 0x200
FLAG_MASK = 0x3FF            # TARGET_PAGE_BITS_VARY minimum (10) on ARM

# Guest physical address -> RAM block, from the machine sources in the emulators checkout
# (qemu-a6700/hw/arm/sony-a6700-cp.c cp_ram[], cp_loader_ram[], cp.dram-window, cp.dram-alias;
# sony-a6700.c A6700_RAM_BASE). Order matters: the first match wins, as the higher-priority
# subregion does in QEMU (cp.dram-window sits at priority -1 under cp.memcfg2).
CP_MAP = (
    (0x00000000, 0x10000000, "cp.dram", 0),
    (0x1B800000, 0x24800000, "cp.memcfg2", 0),
    (0x10000000, 0x70000000, "cp.dram-window", 0),
    (0x80000000, 0x40000000, "cp.memcfg3", 0),
    (0xD4000000, 0x0C000000, "cp.memcfg4", 0),
    (0xFE000000, 0x00500000, "cp.loader0", 0),
    (0xFE800000, 0x00500000, "cp.loader1", 0),
    (0x800000000, 0x10000000, "cp.dram", 0),          # cp.dram-alias (loader-exec)
)
AP_RAM_BASE = 0x400000000


class RamError(ValueError):
    """A refused rung, address or stream; the message says why."""


# ---- qcow2 -----------------------------------------------------------------------

@dataclass
class Snapshot:
    name: str
    id: str
    l1_offset: int
    l1_size: int
    vm_state_size: int
    disk_size: int | None


class Qcow2:
    """Read-only qcow2 reader for the vmstate area of one internal snapshot."""

    def __init__(self, fh: BinaryIO) -> None:
        self.fh = fh
        head = self._pread(0, 104)
        if head[:4] != QCOW_MAGIC:
            raise RamError("not a qcow2 file")
        (self.version,) = struct.unpack_from(">I", head, 4)
        (self.cluster_bits,) = struct.unpack_from(">I", head, 20)
        (self.size,) = struct.unpack_from(">Q", head, 24)
        (crypt,) = struct.unpack_from(">I", head, 32)
        if crypt:
            raise RamError("encrypted qcow2 is not supported")
        nb, snap_off = struct.unpack_from(">IQ", head, 60)
        self.extended_l2 = False
        if self.version >= 3:
            (incompat,) = struct.unpack_from(">Q", head, 72)
            self.extended_l2 = bool(incompat & 0x10)
        self.cluster_size = 1 << self.cluster_bits
        self.l2_bits = self.cluster_bits - (4 if self.extended_l2 else 3)
        self.snapshots = self._read_snapshots(nb, snap_off)

    def _pread(self, off: int, n: int) -> bytes:
        self.fh.seek(off)
        return self.fh.read(n)

    def _read_snapshots(self, nb: int, off: int) -> list[Snapshot]:
        out = []
        for _ in range(nb):
            h = self._pread(off, 40)
            l1_off, l1_size, id_len, name_len, _ds, _dn, _clk, vms, extra = \
                struct.unpack(">QIHHIIQII", h)
            ex = self._pread(off + 40, extra)
            disk = None
            if extra >= 8:
                (big,) = struct.unpack_from(">Q", ex, 0)
                vms = big or vms
            if extra >= 16:
                (disk,) = struct.unpack_from(">Q", ex, 8)
            p = off + 40 + extra
            sid = self._pread(p, id_len).decode()
            name = self._pread(p + id_len, name_len).decode()
            off = (p + id_len + name_len + 7) & ~7
            out.append(Snapshot(name, sid, l1_off, l1_size, vms, disk))
        return out

    def snapshot(self, tag: str) -> Snapshot:
        hits = [s for s in self.snapshots if s.name == tag] or \
               [s for s in self.snapshots if s.id == tag]
        if not hits:
            names = ", ".join(s.name for s in self.snapshots[-8:])
            raise RamError(f"no snapshot {tag!r} (last tags: {names})")
        return hits[-1]

    def vmstate_reader(self, snap: Snapshot) -> "VmStateReader":
        disk = snap.disk_size if snap.disk_size is not None else self.size
        span = 1 << (self.cluster_bits + self.l2_bits)
        vm_off = ((disk + span - 1) // span) * span        # qcow2_vm_state_offset()
        l1 = self._pread(snap.l1_offset, 8 * snap.l1_size)
        if len(l1) != 8 * snap.l1_size:
            raise RamError("snapshot L1 table truncated")
        l1e = struct.unpack(f">{snap.l1_size}Q", l1)
        return VmStateReader(self, l1e, vm_off, snap.vm_state_size)

    def cluster(self, l1e: Sequence[int], guest: int) -> tuple[str, int]:
        """Host location of the cluster holding guest offset ``guest``: (kind, offset)."""
        idx1 = guest >> (self.cluster_bits + self.l2_bits)
        if idx1 >= len(l1e):
            return "zero", 0
        l2_off = l1e[idx1] & 0x00FFFFFFFFFFFE00
        if not l2_off:
            return "zero", 0
        idx2 = (guest >> self.cluster_bits) & ((1 << self.l2_bits) - 1)
        esz = 16 if self.extended_l2 else 8
        (ent,) = struct.unpack(">Q", self._pread(l2_off + esz * idx2, 8))
        if ent & (1 << 62):
            csize_shift = 62 - (self.cluster_bits - 8)
            off = ent & ((1 << csize_shift) - 1)
            nsec = ((ent >> csize_shift) & ((1 << (self.cluster_bits - 8)) - 1)) + 1
            return "compressed", off | (nsec << 56)
        if ent & 1 and self.version >= 3:
            return "zero", 0
        host = ent & 0x00FFFFFFFFFFFE00
        return ("data", host) if host else ("zero", 0)

    def read_compressed(self, packed: int) -> bytes:
        off = packed & ((1 << 56) - 1)
        nsec = packed >> 56
        raw = self._pread(off, nsec * 512 + 512)
        d = zlib.decompressobj(-12)
        return d.decompress(raw, self.cluster_size)


class VmStateReader:
    """Random and sequential reads of the vmstate byte stream of one snapshot."""

    def __init__(self, q: Qcow2, l1e: Sequence[int], vm_off: int, size: int) -> None:
        self.q, self.l1e, self.vm_off, self.size = q, l1e, vm_off, size
        self.pos = 0
        self._cache: dict[int, bytes] = {}

    def _cluster_bytes(self, ci: int) -> bytes:
        hit = self._cache.get(ci)
        if hit is not None:
            return hit
        cs = self.q.cluster_size
        kind, off = self.q.cluster(self.l1e, self.vm_off + ci * cs)
        if kind == "data":
            data = self.q._pread(off, cs)
        elif kind == "compressed":
            data = self.q.read_compressed(off)
        else:
            data = bytes(cs)
        if len(self._cache) > 64:
            self._cache.clear()
        self._cache[ci] = data
        return data

    def pread(self, pos: int, n: int) -> bytes:
        if pos < 0 or pos + n > self.size:
            raise RamError(f"vmstate read 0x{pos:x}+{n} beyond the stream (0x{self.size:x})")
        cs = self.q.cluster_size
        out = bytearray()
        while n:
            ci, co = divmod(pos, cs)
            chunk = self._cluster_bytes(ci)[co:co + n]
            out += chunk
            pos += len(chunk)
            n -= len(chunk)
        return bytes(out)

    def read(self, n: int) -> bytes:
        b = self.pread(self.pos, n)
        self.pos += n
        return b

    def u8(self) -> int:
        return self.read(1)[0]

    def be32(self) -> int:
        return struct.unpack(">I", self.read(4))[0]

    def be64(self) -> int:
        return struct.unpack(">Q", self.read(8))[0]


# ---- migration stream: RAM section only -------------------------------------------

@dataclass
class RamIndex:
    """Where each guest page of each RAM block lives in the vmstate stream: a stream
    position, or ``-1 - fill`` for a zero-page record."""
    page_size: int = PAGE
    blocks: dict[str, int] = field(default_factory=dict)            # name -> used length
    pages: dict[str, dict[int, int]] = field(default_factory=dict)  # name -> page -> loc

    def lookup(self, block: str, page: int) -> int | None:
        return self.pages[block].get(page)

    def to_bytes(self) -> bytes:
        head = {"page_size": self.page_size, "blocks": self.blocks, "counts": {}}
        body = bytearray()
        for b in self.blocks:
            items = sorted(self.pages.get(b, {}).items())
            head["counts"][b] = len(items)
            body += array("I", (k for k, _ in items)).tobytes()
            body += array("q", (v for _, v in items)).tobytes()
        h = json.dumps(head).encode()
        return CACHE_MAGIC + struct.pack("<I", len(h)) + h + bytes(body)

    @classmethod
    def from_bytes(cls, blob: bytes) -> "RamIndex":
        if blob[:8] != CACHE_MAGIC or sys.byteorder != "little":
            raise ValueError("not a RAM index")
        (hl,) = struct.unpack_from("<I", blob, 8)
        head = json.loads(blob[12:12 + hl])
        pos = 12 + hl
        ix = cls(head["page_size"], dict(head["blocks"]))
        for b in ix.blocks:
            n = head["counts"][b]
            keys = array("I")
            keys.frombytes(blob[pos:pos + 4 * n])
            pos += 4 * n
            locs = array("q")
            locs.frombytes(blob[pos:pos + 8 * n])
            pos += 8 * n
            ix.pages[b] = dict(zip(keys, locs))
        return ix


CACHE_MAGIC = b"A6RAM001"


def _skip_configuration(r: VmStateReader) -> None:
    """Skip the configuration section: machine name plus optional subsections."""
    n = r.be32()
    r.read(n)
    while r.pread(r.pos, 1)[0] == SEC_SUB:
        r.read(1)
        name = r.read(r.u8()).decode(errors="replace")
        r.be32()                                    # version
        if name == "configuration/capabilities":
            for _ in range(r.be32()):
                r.read(r.u8())
        elif name == "configuration/uuid":
            r.read(16)
        else:
            raise RamError(f"unknown configuration subsection {name!r}")


PAGE_SIZES = (4096, 1024)    # ARM TARGET_PAGE_BITS_VARY: 4 KiB, or 1 KiB for the CP machine


def parse_ram(r: VmStateReader, page_size: int | None = None) -> RamIndex:
    """Walk the stream header and the RAM section(s); stop at the first device section.
    The target page size is not in the stream; without ``page_size`` each candidate is
    tried and the first that walks the whole RAM section without a framing error wins."""
    if page_size is None:
        errors = []
        for ps in PAGE_SIZES:
            r.pos = 0
            try:
                return parse_ram(r, ps)
            except RamError as exc:
                errors.append(f"{ps}: {exc}")
        raise RamError("RAM section does not parse with any page size (" + "; ".join(errors) + ")")
    if r.be32() != QEVM_MAGIC:
        raise RamError("vmstate does not start with the QEVM magic")
    version = r.be32()
    if version != 3:
        raise RamError(f"migration stream version {version}, expected 3")
    ix = RamIndex(page_size)
    ram_id = None
    cur: str | None = None
    while True:
        st = r.u8()
        if st == SEC_CONFIG:
            _skip_configuration(r)
            continue
        if st in (SEC_START, SEC_FULL):
            sid = r.be32()
            name = r.read(r.u8()).decode(errors="replace")
            r.be32()                                # instance id
            r.be32()                                # version id
            if name != "ram":
                if ram_id is None:
                    raise RamError(f"section {name!r} before the RAM section; cannot skip it")
                return ix
            ram_id = sid
        elif st in (SEC_PART, SEC_END):
            sid = r.be32()
            if sid != ram_id:
                raise RamError(f"iterative section id {sid} is not RAM ({ram_id}); "
                               "cannot skip it")
        elif st == SEC_EOF:
            return ix
        else:
            raise RamError(f"unexpected section type 0x{st:x} at vmstate 0x{r.pos - 1:x}")
        cur = _ram_records(r, ix, page_size, cur)
        # Section footer (QEMU >= 2.6 with the default "send-section-footer"=on).
        if r.pread(r.pos, 1)[0] == SEC_FOOTER:
            r.read(1)
            if r.be32() != ram_id:
                raise RamError("section footer does not match the RAM section")


def _ram_records(r: VmStateReader, ix: RamIndex, page_size: int, cur: str | None) -> str | None:
    while True:
        hdr = r.be64()
        flags = hdr & FLAG_MASK
        addr = hdr & ~FLAG_MASK
        if flags & F_MEM_SIZE:
            total = addr
            while total > 0:
                name = r.read(r.u8()).decode()
                length = r.be64()
                ix.blocks[name] = length
                ix.pages.setdefault(name, {})
                total -= length
            continue
        if flags & F_EOS:
            return cur
        if flags & F_MULTIFD_FLUSH and not flags & (F_ZERO | F_PAGE):
            continue
        if flags & (F_ZERO | F_PAGE):
            if not flags & F_CONTINUE:
                cur = r.read(r.u8()).decode()
            if cur not in ix.pages:
                raise RamError(f"page record for unknown RAM block {cur!r}")
            if addr % page_size:
                raise RamError(f"page offset 0x{addr:x} not page aligned")
            if flags & F_ZERO:
                ix.pages[cur][addr // page_size] = -1 - r.u8()
            else:
                ix.pages[cur][addr // page_size] = r.pos
                r.pos += page_size
            continue
        raise RamError(f"unsupported RAM record flags 0x{flags:x} at vmstate 0x{r.pos - 8:x}")


# ---- address mapping ----------------------------------------------------------------

def map_address(machine: str, pa: int, blocks: dict[str, int]) -> tuple[str, int, int]:
    """Guest PA -> (block, offset, bytes left in the region)."""
    if machine == "cp":
        for base, size, name, boff in CP_MAP:
            if base <= pa < base + size and name in blocks:
                return name, boff + pa - base, base + size - pa
        raise RamError(f"CP 0x{pa:x} is not in a RAM block of this rung "
                       f"(blocks: {', '.join(sorted(blocks))})")
    main = ap_main_block(blocks)
    if AP_RAM_BASE <= pa < AP_RAM_BASE + blocks[main]:
        return main, pa - AP_RAM_BASE, AP_RAM_BASE + blocks[main] - pa
    raise RamError(f"AP 0x{pa:x} is outside main RAM 0x{AP_RAM_BASE:x}+0x{blocks[main]:x} "
                   "(physical addresses only; virtual addresses are not translated)")


def ap_main_block(blocks: dict[str, int]) -> str:
    return max(blocks, key=lambda b: blocks[b])


class RungRam:
    def __init__(self, reader: VmStateReader, ix: RamIndex, machine: str) -> None:
        self.r, self.ix, self.machine = reader, ix, machine

    def close(self) -> None:
        self.r.q.fh.close()

    def __enter__(self) -> "RungRam":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()

    def read(self, pa: int, n: int) -> tuple[bytes, list[tuple[int, int]]]:
        """Bytes at ``pa``; absent pages read as zero and are listed in the second value."""
        out = bytearray()
        absent: list[tuple[int, int]] = []
        while n > 0:
            block, off, left = map_address(self.machine, pa, self.ix.blocks)
            ps = self.ix.page_size
            page, po = divmod(off, ps)
            take = min(n, ps - po, left)
            loc = self.ix.lookup(block, page)
            if loc is None:
                absent.append((pa, take))
                out += bytes(take)
            elif loc < 0:
                out += bytes([-1 - loc]) * take
            else:
                out += self.r.pread(loc + po, take)
            pa += take
            n -= take
        return bytes(out), absent


#: F-141: plain-storage register windows of the CP machine (``cp_create_regs`` in the emulators'
#: sony-a6700-cp.c): one ``cp-regs`` section per window, instance = base >> 12, an a6700-snap blob
#: (be32 struct size, struct, be32 nbuf, be32 len, the register words little-endian, timers).
CP_REGS_SECTION = b"\x07cp-regs"


def cp_reg_windows(rr: "RungRam") -> list[tuple[int, int, int]]:
    """(base, size, stream offset of the words) of every ``cp-regs`` window in the rung's stream.
    The stored words are what the guest last wrote; a model that derives a value on read (for
    example a status bit) is not applied here."""
    reader = rr.r
    start = max((loc for pages in rr.ix.pages.values() for loc in pages.values() if loc >= 0), default=0)
    out = []
    step, pos = 0x100000, start
    seen = set()
    while pos < reader.size:
        chunk = reader.pread(pos, min(step + 64, reader.size - pos))
        i = chunk.find(CP_REGS_SECTION)
        while i >= 0:
            at = pos + i
            if at not in seen and at >= 5 and reader.pread(at - 5, 1)[0] == SEC_FULL:
                seen.add(at)
                inst, ver = struct.unpack(">II", reader.pread(at + len(CP_REGS_SECTION), 8))
                p = at + len(CP_REGS_SECTION) + 8
                ssize = struct.unpack(">I", reader.pread(p, 4))[0]
                p += 4 + ssize
                nbuf, blen = struct.unpack(">II", reader.pread(p, 8))
                if ver == 1 and nbuf == 1 and blen:
                    out.append((inst << 12, blen, p + 8))
            i = chunk.find(CP_REGS_SECTION, i + 1)
        pos += step
    return sorted(out)


def read_cp_regs(rr: "RungRam", addr: int, n: int) -> bytes:
    for base, size, off in cp_reg_windows(rr):
        if base <= addr and addr + n <= base + size:
            return rr.r.pread(off + addr - base, n)
    raise RamError(f"0x{addr:X}+0x{n:X} is not inside one saved cp-regs window (plain-storage register "
                   "pages only; device models with their own state are not covered)")


def _cache_key(path: Path, tag: str) -> str:
    st = path.stat()
    raw = f"{path.resolve()}|{tag}|{st.st_size}|{st.st_mtime_ns}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def open_rung_ram(qcow2: Path, tag: str, machine: str, cache_dir: Path | None = None,
                  rebuild: bool = False) -> tuple[RungRam, dict]:
    fh = qcow2.open("rb")
    try:
        q = Qcow2(fh)
        snap = q.snapshot(tag)
        reader = q.vmstate_reader(snap)
    except BaseException:
        fh.close()
        raise
    cache_dir = cache_dir or CACHE_DIR
    cpath = cache_dir / f"{_cache_key(qcow2, tag)}.idx"
    info = {"qcow2": str(qcow2), "tag": snap.name, "snapshot_id": snap.id,
            "vm_state_size": snap.vm_state_size, "index": str(cpath)}
    ix = None
    if cpath.is_file() and not rebuild:
        try:
            ix = RamIndex.from_bytes(cpath.read_bytes())
        except (OSError, ValueError, KeyError):
            ix = None
    if ix is None:
        try:
            ix = parse_ram(reader)
        except BaseException:
            fh.close()
            raise
        try:
            cache_dir.mkdir(parents=True, exist_ok=True)
            tmp = cpath.with_suffix(".tmp")
            tmp.write_bytes(ix.to_bytes())
            tmp.replace(cpath)
        except OSError:
            pass
        info["indexed"] = True
    info["page_size"] = ix.page_size
    return RungRam(reader, ix, machine), info


def rung_paths(store: Path, rung: str) -> tuple[dict[str, Path], str]:
    d = store / "cosim" / rung
    man = d / "pair.manifest.json"
    if not man.is_file():
        raise RamError(f"{d}: no pair.manifest.json (rungs: {store / 'cosim'}; over "
                       "\\\\wsl.localhost a symlinked store does not resolve: pass its target, "
                       "e.g. ~/a6700-xfs/store)")
    m = json.loads(man.read_text())
    tag = m.get("tag") or rung
    paths = {"cp": d / "cp" / "cp-snap.qcow2", "ap": d / "ap" / "emmc.qcow2"}
    return paths, tag


# ---- output ---------------------------------------------------------------------------

def _image_labeller():
    """Label for a word that points into the CP image: vtable (class, slot) or function
    (entry + offset), from the ``a6700_refs`` index; None when the index is unavailable."""
    try:
        from tools.research import a6700_refs as refs
        image, base = refs.resolve_image(None, None)
        path, _info = refs.ensure_index(image, base)
        ix = refs.Index.load(path, image)
    except Exception:  # noqa: BLE001 - labels are optional
        return None

    def label(v: int) -> str | None:
        a = v & ~1
        if not ix.in_image(a):
            return None
        vt = ix.vtable_at(a)
        if vt and vt["base"] - 8 <= a < vt["base"] + 4 * vt["count"]:
            cls = vt["class"] or "no RTTI"
            if a >= vt["base"]:
                return f"vtable 0x{vt['base']:X} slot {(a - vt['base']) // 4} ({cls})"
            return f"vtable group 0x{vt['base'] - 8:X} ({cls})"
        if v & 1:
            fn = ix.function_of(a, accept_self=True)
            if fn:
                return f"code fn 0x{fn['entry']:X}+0x{fn['distance']:X}"
            return "code (Thumb)"
        return "image data"
    return label


def format_dump(pa: int, data: bytes, mode: str, absent, label=None) -> list[str]:
    lines = []
    if mode in ("words", "ptrs"):
        for i in range(0, len(data) - len(data) % 4, 4):
            (w,) = struct.unpack_from("<I", data, i)
            s = f"0x{pa + i:08X}: 0x{w:08X}"
            if mode == "ptrs" and label:
                lab = label(w)
                if lab:
                    s += f"  -> {lab}"
            lines.append(s)
    else:
        for i in range(0, len(data), 16):
            chunk = data[i:i + 16]
            hx = " ".join(f"{b:02x}" for b in chunk)
            asc = "".join(chr(b) if 0x20 <= b < 0x7F else "." for b in chunk)
            lines.append(f"0x{pa + i:08X}: {hx:<47}  {asc}")
    for a, n in absent:
        lines.append(f"note: 0x{a:X}+0x{n:X} is not in the stream (page never saved); "
                     "printed as zeros")
    return lines


def _int(text: str) -> int:
    return int(text, 0)


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="a6700_ram", description=__doc__.split("\n\n")[0])
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--rung", help="pair rung name under <store>/cosim/")
    src.add_argument("--qcow2", type=Path, help="a qcow2 file (with --tag)")
    ap.add_argument("--tag", help="snapshot tag (default: the rung's tag)")
    ap.add_argument("--store", type=Path,
                    default=Path(os.environ.get("A6700_STORE", DEFAULT_STORE)))
    m = ap.add_mutually_exclusive_group(required=True)
    # F-233: repeatable - each --cp/--ap occurrence adds one range; repeating the
    # flag used to overwrite silently (argparse default) and lost every but the last range.
    m.add_argument("--cp", nargs="?", const=-1, type=_int, metavar="ADDR", action="append")
    m.add_argument("--ap", nargs="?", const=-1, type=_int, metavar="ADDR", action="append")
    ap.add_argument("--len", type=_int, default=0x40)
    fmt = ap.add_mutually_exclusive_group()
    fmt.add_argument("--words", action="store_true")
    fmt.add_argument("--ptrs", action="store_true")
    ap.add_argument("--mmio", action="store_true",
                    help="F-141: with --cp ADDR, read the saved words of a CP plain-storage register window "
                         "(cp-regs section; stored values, no read-side model derivation)")
    ap.add_argument("--blocks", action="store_true", help="list the stream's RAM blocks")
    ap.add_argument("--rebuild", action="store_true", help="re-walk the stream")
    ap.add_argument("--serve", action="store_true",
                    help="F-171: line protocol on stdin/stdout for native readers (a6700-ap-tasks): "
                         "prints READY, then answers each 'PAHEX LENHEX' line with 'OK hex', 'ABSENT' or 'ERR msg'")
    ap.add_argument("--cache-dir", type=Path, help=argparse.SUPPRESS)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--out", type=Path, metavar="FILE",
                    help="write the raw bytes of the one range to FILE (no dump on stdout); "
                         "refused when a page of the range is not in the stream")
    args = ap.parse_args(argv)
    if args.out and (args.blocks or args.serve or len((args.cp or args.ap) or []) != 1):
        ap.error("--out takes exactly one --cp/--ap range and excludes --blocks and --serve")
    machine = "cp" if args.cp is not None else "ap"
    addrs = (args.cp if machine == "cp" else args.ap) or []
    try:
        if args.rung:
            paths, tag = rung_paths(normalize_wsl_path(str(args.store)), args.rung)
            qcow2 = paths[machine]
            tag = args.tag or tag
        else:
            if not args.tag:
                raise RamError("--qcow2 needs --tag")
            qcow2, tag = args.qcow2, args.tag
        if args.serve and addrs and addrs[0] < 0:
            addrs[0] = 0
        if not args.blocks and (not addrs or any(a < 0 for a in addrs)):
            raise RamError(f"--{machine} needs an address (or pass --blocks)")
        if not 0 < args.len <= (0x4000000 if args.out else 0x100000):
            raise RamError("--len must be 1..0x100000 (1..0x4000000 with --out)")
        ram, info = open_rung_ram(qcow2, tag, machine, args.cache_dir, args.rebuild)
        with ram:
            if args.serve:
                return _serve(ram)
            if args.blocks:  # F-233: --blocks ignores the address; emit once
                return _emit(args, ram, info, machine, addrs[0] if addrs else 0, qcow2)
            rc = 0
            for addr in addrs:  # F-233: one block per range, all ranges read
                rc |= _emit(args, ram, info, machine, addr, qcow2)
            return rc
    except (RamError, OSError) as exc:
        print(f"a6700_ram: {exc}", file=sys.stderr)
        return 2


def _serve(ram: RungRam) -> int:
    """Read-only line server over ``ram.read`` (physical addresses); absent pages are reported, not zeroed."""
    print("READY", flush=True)
    for line in sys.stdin:
        try:
            pa, n = (int(x, 16) for x in line.split())
            if not 0 < n <= 0x100000:
                raise RamError("length must be 1..0x100000")
            data, absent = ram.read(pa, n)
            print("ABSENT" if absent else "OK " + data.hex(), flush=True)
        except (RamError, ValueError, OSError) as exc:
            print(f"ERR {exc}", flush=True)
    return 0


def _emit(args, ram: RungRam, info: dict, machine: str, addr: int, qcow2: Path) -> int:
    try:
        if args.blocks:
            res = {"source": info, "blocks": {b: {"length": n, "pages": len(ram.ix.pages[b])}
                                              for b, n in ram.ix.blocks.items()}}
            if args.json:
                print(json.dumps(res, indent=1))
            else:
                print(f"{qcow2} tag {info['tag']} (id {info['snapshot_id']})")
                for b, d in res["blocks"].items():
                    print(f"  {b:<24} 0x{d['length']:X} bytes, {d['pages']} pages saved")
            return 0
        if getattr(args, "mmio", False):
            if machine != "cp":
                raise RamError("--mmio is for --cp (the CP plain-storage register windows)")
            data, absent = read_cp_regs(ram, addr, args.len), []
        else:
            data, absent = ram.read(addr, args.len)
    except (RamError, OSError) as exc:
        print(f"a6700_ram: {exc}", file=sys.stderr)
        return 2
    if getattr(args, "out", None):
        if absent:
            print(f"a6700_ram: {len(absent)} page range(s) of 0x{addr:X}+0x{args.len:X} are not in "
                  f"the stream; {args.out} not written", file=sys.stderr)
            return 2
        args.out.write_bytes(data)
        print(f"{machine.upper()} 0x{addr:X}+0x{len(data):X} -> {args.out}")
        return 0
    if args.json:
        words = [struct.unpack_from("<I", data, i)[0] for i in range(0, len(data) & ~3, 4)]
        print(json.dumps({"source": info, "machine": machine, "addr": addr, "len": len(data),
                          "hex": data.hex(), "words": words,
                          "absent": [[a, n] for a, n in absent]}, indent=1))
        return 0
    mode = "ptrs" if args.ptrs else "words" if args.words else "hex"
    print(f"{machine.upper()} rung {args.rung or qcow2} tag {info['tag']}: "
          f"0x{addr:X}+0x{len(data):X}")
    label = _image_labeller() if mode == "ptrs" and machine == "cp" else None
    print("\n".join(format_dump(addr, data, mode, absent, label)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
