"""Whole-tree searches over the ILCE-6700 AP module tree (F-120, F-121).

    python -m tools.research.a6700_binsearch importers u_osal_reg_sync_msg_queue_cb [--root DIR]
    python -m tools.research.a6700_binsearch qid 0x003E014D [--root DIR] [--window 8]

``importers`` lists every ELF file under ``--root`` (default: ``usr_full``, see
``a6700_address_map.USR_FULL``) whose dynamic symbol table imports (undefined) or exports the symbol.
Files are pre-filtered by the ELF magic and a byte search for the name, so only candidates are parsed;
the Grep tool and a whole-tree ``grep -a`` miss names in binaries or run past the foreground limit.

``qid`` finds a 32-bit queue id in AArch64 ELF code three ways: the little-endian literal anywhere in the
file, a ``movz``/``movk`` pair that builds it in one register (low half ``hw=0``, high half ``hw=1``,
within ``--window`` instructions), and a lone ``movz``/``movk`` of the low half (listed separately as
weaker candidates). Ids built from tables or at run time are not found; the report says so.

Inputs and setup: the extracted module tree under ``artifacts/a6700-boot/analysis/usr_full`` (created by
the ILCE-6700 rootfs extraction, docs/A6700_SESSION_SETUP.md) or ``--root``; ``pyelftools`` from
``requirements.txt``. Stays in Python: one pass over files with a byte pre-filter; no index to keep.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import struct
import sys
from pathlib import Path
from typing import Iterator, List, Optional

from project_paths import PROJECT_ROOT

DEFAULT_ROOT = PROJECT_ROOT / "artifacts" / "a6700-boot" / "analysis" / "usr_full"
ELF_MAGIC = b"\x7fELF"


class BinsearchError(Exception):
    pass


def elf_files(root: Path) -> Iterator[Path]:
    if not root.is_dir():
        raise BinsearchError(f"module tree {root} missing: extract the ILCE-6700 rootfs into it "
                             "(docs/A6700_SESSION_SETUP.md) or pass --root")
    for dirpath, _dirs, files in os.walk(root):
        for name in files:
            path = Path(dirpath) / name
            if path.is_symlink():
                continue
            try:
                with open(path, "rb") as fh:
                    if fh.read(4) != ELF_MAGIC:
                        continue
            except OSError:
                continue
            yield path


def dynsym_role(data: bytes, symbol: str) -> Optional[str]:
    """``import`` / ``export`` when the ELF's .dynsym holds ``symbol``, else None."""
    from io import BytesIO

    from elftools.common.exceptions import ELFError
    from elftools.elf.elffile import ELFFile
    try:
        elf = ELFFile(BytesIO(data))
        sec = elf.get_section_by_name(".dynsym") or elf.get_section_by_name(".symtab")
        if sec is None:
            return None
        for sym in sec.iter_symbols():
            if sym.name == symbol:
                return "import" if sym["st_shndx"] == "SHN_UNDEF" else "export"
    except (ELFError, struct.error, ValueError):
        return None
    return None


def importers(symbol: str, root: Path) -> List[dict]:
    needle = symbol.encode()
    out = []
    for path in elf_files(root):
        data = path.read_bytes()
        if needle not in data:
            continue
        role = dynsym_role(data, symbol)
        out.append({"file": path.relative_to(root).as_posix(), "role": role or "string only"})
    return sorted(out, key=lambda r: (r["role"] != "import", r["file"]))


def _movw(word: int):
    """(kind, hw, imm16, rd) for an AArch64 MOVZ/MOVK (32- or 64-bit), else None."""
    op = word & 0x7F800000
    if op == 0x52800000:
        kind = "movz"
    elif op == 0x72800000:
        kind = "movk"
    else:
        return None
    return kind, (word >> 21) & 3, (word >> 5) & 0xFFFF, word & 31


def exec_ranges(data: bytes) -> List[tuple]:
    """(file offset, size, vaddr) of executable sections; the whole file when the ELF does not parse."""
    from io import BytesIO

    from elftools.common.exceptions import ELFError
    from elftools.elf.elffile import ELFFile
    try:
        elf = ELFFile(BytesIO(data))
        if elf["e_machine"] != "EM_AARCH64":
            return []
        return [(s["sh_offset"], s["sh_size"], s["sh_addr"]) for s in elf.iter_sections()
                if s["sh_flags"] & 0x4 and s["sh_type"] == "SHT_PROGBITS"]
    except (ELFError, struct.error, ValueError):
        return []


def scan_qid(data: bytes, qid: int, window: int = 8) -> dict:
    lo, hi = qid & 0xFFFF, (qid >> 16) & 0xFFFF
    lit = struct.pack("<I", qid)
    literals, start = [], 0
    while (i := data.find(lit, start)) >= 0:
        literals.append(i)
        start = i + 1
    pairs, lone = [], []
    for off, size, vaddr in exec_ranges(data):
        words = struct.unpack_from(f"<{size // 4}I", data, off)
        decoded = [_movw(w) for w in words]
        for i, d in enumerate(decoded):
            if not d or d[1] != 0 or d[2] != lo:
                continue
            rd = d[3]
            hit = None
            for j in range(max(0, i - window), min(len(decoded), i + window + 1)):
                e = decoded[j]
                if j != i and e and e[0] == "movk" and e[1] == 1 and e[2] == hi and e[3] == rd:
                    hit = j
                    break
            site = vaddr + 4 * i
            if hit is not None:
                pairs.append({"va": f"0x{site:X}", "high_va": f"0x{vaddr + 4 * hit:X}", "reg": rd})
            elif lo:
                lone.append({"va": f"0x{site:X}", "reg": rd})
    return {"literal_offsets": [f"0x{x:X}" for x in literals], "movz_movk_pairs": pairs, "low_half_only": lone}


def low_half_regex(lo: int) -> "re.Pattern[bytes]":
    """Byte pattern of every MOVZ/MOVK (w or x, any Rd, hw=0) whose imm16 is ``lo``: a C-speed pre-filter."""
    words = {struct.pack("<I", base | (lo << 5) | rd)
             for base in (0x52800000, 0x72800000, 0xD2800000, 0xF2800000) for rd in range(32)}
    return re.compile(b"|".join(re.escape(w) for w in sorted(words)))


def qid_search(qid: int, root: Path, window: int = 8) -> List[dict]:
    lit = struct.pack("<I", qid)
    low = low_half_regex(qid & 0xFFFF)
    out = []
    for path in elf_files(root):
        data = path.read_bytes()
        if lit not in data and not low.search(data):
            continue
        res = scan_qid(data, qid, window)
        if res["literal_offsets"] or res["movz_movk_pairs"] or res["low_half_only"]:
            out.append({"file": path.relative_to(root).as_posix(), **res})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("importers", help="ELF files whose dynsym imports or exports SYMBOL")
    p.add_argument("symbol")
    q = sub.add_parser("qid", help="literal and movz/movk sites of a 32-bit queue id")
    q.add_argument("qid", type=lambda s: int(s, 0))
    q.add_argument("--window", type=int, default=8)
    for x in (p, q):
        x.add_argument("--root", type=Path, default=DEFAULT_ROOT)
        x.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "importers":
            rows = importers(args.symbol, args.root)
            if args.json:
                print(json.dumps(rows, indent=1))
            else:
                for r in rows:
                    print(f"{r['role']:<12} {r['file']}")
                print(f"{sum(r['role'] == 'import' for r in rows)} importer(s), "
                      f"{sum(r['role'] == 'export' for r in rows)} exporter(s) of {args.symbol}")
        else:
            rows = qid_search(args.qid, args.root, args.window)
            if args.json:
                print(json.dumps(rows, indent=1))
            else:
                for r in rows:
                    print(f"{r['file']}: literal {len(r['literal_offsets'])}, movz/movk pairs "
                          f"{[p['va'] for p in r['movz_movk_pairs']]}, low half only {len(r['low_half_only'])}")
                print(f"{len(rows)} file(s). Not searched: ids built from tables, arithmetic or run-time "
                      "values (F-121); a lone low half is a weak candidate only.")
    except BinsearchError as exc:
        print(f"a6700_binsearch: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
