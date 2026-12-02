#!/usr/bin/env python3
"""Independent differential check of ``cpmap_fieldscan`` records with Unicorn (no firmware writes, no camera).

Every ``exact`` function record is executed from its entry on the pinned image with random arguments and
random device-register contents (device and RAM pages are mapped on demand and filled with seeded
pseudo-random bytes; image pages carry the image bytes). The observed device accesses are compared with
the record: access addresses and counts, constant values, kept/forced/variable bits of read-modify-write
stores (variable bits against the argument registers), field reads against the return value or the
out-parameter. The evaluator of :mod:`cpmap_fieldscan` is not used here; the execution semantics come from
Unicorn. Only functions whose records use no poll loop are run (a poll loop would need a device model).

    python -m tools.research.cpmap_fieldscan_verify --records artifacts/analysis/cpmap/fieldscan.jsonl
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import random
from pathlib import Path

from unicorn import (UC_ARCH_ARM, UC_HOOK_CODE, UC_HOOK_MEM_READ, UC_HOOK_MEM_UNMAPPED, UC_HOOK_MEM_WRITE,
                     UC_MODE_ARM, UC_MODE_THUMB, Uc, UcError)
from unicorn import arm_const as U

try:
    from tools.research import cpmap_domains as domains
    from tools.research import cpmap_scan as scan
except ImportError:  # pragma: no cover
    import cpmap_domains as domains  # type: ignore
    import cpmap_scan as scan  # type: ignore

MAGIC = 0x7FFF0000
STACK_TOP = 0x70020000
PAGE = 0x1000
TRIALS = 6
MAX_STEPS = 4000


def _page_bytes(addr: int, seed: int) -> bytes:
    rng = random.Random((addr << 8) ^ seed)
    return rng.randbytes(PAGE)


class Run:
    def __init__(self, data: bytes, rec: dict, trial: int):
        self.data = data
        self.trial = trial
        self.rec = rec
        self.mode = rec["mode"]
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB if self.mode == "thumb" else UC_MODE_ARM)
        self.events: list[tuple[str, int, int, int, int]] = []  # kind, address, size, value, pc
        self.fault: str | None = None
        self.mapped: set[int] = set()
        self.dev_pages: list[int] = []
        uc = self.uc
        uc.mem_map(MAGIC & ~0xFFF, PAGE)
        uc.mem_map(STACK_TOP - 0x20000, 0x20000)
        uc.hook_add(UC_HOOK_MEM_UNMAPPED, self._unmapped)
        uc.hook_add(UC_HOOK_MEM_READ, self._read)
        uc.hook_add(UC_HOOK_MEM_WRITE, self._write)
        uc.hook_add(UC_HOOK_CODE, self._code, begin=MAGIC, end=MAGIC + 4)

    def _unmapped(self, uc, access, address, size, value, _ud):
        page = address & ~(PAGE - 1)
        if page in self.mapped:
            return False
        in_image = scan.IMAGE_BASE <= page < scan.IMAGE_BASE + len(self.data)
        if access == 21 and not in_image:  # UC_MEM_FETCH_UNMAPPED outside the image
            self.fault = f"fetch@{address:#x}"
            return False
        try:
            uc.mem_map(page, PAGE)
        except UcError:
            return False
        self.mapped.add(page)
        if scan.IMAGE_BASE <= page < scan.IMAGE_BASE + len(self.data):
            off = page - scan.IMAGE_BASE
            uc.mem_write(page, self.data[off:off + PAGE].ljust(PAGE, b"\0"))
        else:
            uc.mem_write(page, _page_bytes(page, self.trial))
            if domains.in_device_window(page):
                self.dev_pages.append(page)
        return True

    def _read(self, uc, access, address, size, value, _ud):
        if domains.in_device_window(address):
            v = int.from_bytes(uc.mem_read(address, size), "little")
            self.events.append(("R", address, size, v, uc.reg_read(U.UC_ARM_REG_PC) & ~1))

    def _write(self, uc, access, address, size, value, _ud):
        if domains.in_device_window(address):
            self.events.append(("W", address, size, value & ((1 << (8 * size)) - 1), uc.reg_read(U.UC_ARM_REG_PC) & ~1))

    def _code(self, uc, address, size, _ud):
        uc.emu_stop()

    def execute(self, args: list[int]) -> bool:
        uc = self.uc
        for r, v in zip((U.UC_ARM_REG_R0, U.UC_ARM_REG_R1, U.UC_ARM_REG_R2, U.UC_ARM_REG_R3), args):
            uc.reg_write(r, v)
        uc.reg_write(U.UC_ARM_REG_SP, STACK_TOP - 0x100)
        uc.reg_write(U.UC_ARM_REG_LR, MAGIC | (1 if self.mode == "thumb" else 0))
        va = int(self.rec["va"], 16)
        try:
            uc.emu_start(va | (1 if self.mode == "thumb" else 0), 0, count=MAX_STEPS)
        except UcError as e:
            self.fault = self.fault or f"uc:{e}"
            return False
        self.ret = uc.reg_read(U.UC_ARM_REG_R0)
        pc = uc.reg_read(U.UC_ARM_REG_PC) & ~1
        if not (MAGIC <= pc < MAGIC + 4):
            self.fault = self.fault or f"stopped@{pc:#x}"
            return False
        return True


def _bits(mask: int):
    return [i for i in range(32) if mask >> i & 1]


def check_record(data: bytes, rec: dict, seed: int = 20261202, info: set | None = None) -> list[str]:
    """Return a list of mismatches (empty = all trials agree with the record)."""
    problems: list[str] = []
    info = info if info is not None else set()
    rng = random.Random(seed ^ int(rec["va"], 16))
    accs = rec["accesses"]
    for trial in range(TRIALS):
        run = Run(data, rec, trial)
        args = [rng.getrandbits(32) for _ in range(4)]
        out_ptr = None
        if any(a.get("stores_to") for a in accs):
            out_ptr = 0x60000000 + 0x1000 * (trial + 1)
            run.uc.mem_map(out_ptr & ~0xFFF, 0x2000)
            run.mapped |= {out_ptr & ~0xFFF, (out_ptr & ~0xFFF) + 0x1000}
            args[0] = out_ptr
        if not run.execute(args):
            return [f"trial {trial}: execution failed ({run.fault})"]
        claimed_addrs = {int(a["address"], 16) for a in accs}
        ev = [e for e in run.events if e[1] in claimed_addrs]
        extra = [e for e in run.events if e[1] not in claimed_addrs]
        if extra:
            info.add("dynamic-pointer-accesses")
        want_sites = Counter()
        for a in accs:
            for s in a["sites"]:
                want_sites[int(a["address"], 16)] += 1
        got = Counter(e[1] for e in ev)
        # every site executes exactly once (no loops); a readback site counts as a read of the address
        if sum(got.values()) != sum(want_sites.values()) or set(got) != set(want_sites):
            problems.append(f"trial {trial}: device access set differs (got {dict(got)} want {dict(want_sites)})")
            continue
        for a in accs:
            addr = int(a["address"], 16)
            site_pcs = {int(x, 16) for x in a["sites"]}
            mine = [e for e in ev if e[1] == addr and e[4] in site_pcs]
            writes = [(i, e) for i, e in enumerate(mine) if e[0] == "W"]
            t = a["template"]
            if t == "readback-check":
                t = a["write_template"]
            if t in ("const-write", "field-set", "field-clear", "field-replace", "read-modify-write", "reg-write"):
                if not writes:
                    problems.append(f"trial {trial}: {addr:#x} no write observed")
                    continue
                for i, w in writes:
                    olds = [e for e in mine[:i] if e[0] == "R"]
                    new = w[3]
                    wmask = (1 << (8 * w[2])) - 1
                    if t == "const-write":
                        if new != int(a["value"], 16) & wmask:
                            problems.append(f"trial {trial}: {addr:#x} const {new:#x} != {a['value']}")
                        continue
                    if "keep_mask" in a:
                        if not olds:
                            problems.append(f"trial {trial}: {addr:#x} rmw without a prior read")
                            continue
                        old = olds[-1][3]
                        km = int(a["keep_mask"], 16) & wmask
                        if (new ^ old) & km:
                            problems.append(f"trial {trial}: {addr:#x} kept bits changed ({old:#x}->{new:#x} keep {a['keep_mask']})")
                    cm = int(a.get("const_mask", "0x0"), 16) if "variable" in a else (int(a["mask"], 16) if "value" in a else 0)
                    cv = int(a.get("const_value", a.get("value", "0x0")), 16)
                    if t in ("field-set", "field-clear", "field-replace") and "value" in a:
                        cm, cv = int(a["mask"], 16), int(a["value"], 16)
                    if (new ^ cv) & cm & wmask:
                        problems.append(f"trial {trial}: {addr:#x} forced bits differ ({new:#x} const {cv:#x}/{cm:#x})")
                    for v in a.get("variable", []):
                        if not v["src"].startswith("arg"):
                            continue
                        argv = args[int(v["src"][3:])]
                        for k in range(v["dst_hi"] - v["dst_lo"] + 1):
                            if ((new >> (v["dst_lo"] + k)) & 1) != ((argv >> (v["src_lo"] + k)) & 1):
                                problems.append(f"trial {trial}: {addr:#x} variable bit {v['dst_lo'] + k} differs from {v['src']}")
                                break
            elif t == "field-read":
                reads = [e for e in mine if e[0] == "R"]
                if len(reads) != 1:
                    problems.append(f"trial {trial}: {addr:#x} field-read with {len(reads)} reads")
                    continue
                rv = reads[0][3]
                if "return_mask" in a:
                    s = a["return_shift"]
                    exp = ((rv >> s) if s >= 0 else (rv << -s)) & int(a["return_mask"], 16)
                    if (run.ret & int(a["return_mask"], 16)) != exp:
                        problems.append(f"trial {trial}: {addr:#x} return {run.ret:#x} != field {exp:#x}")
                for st in a.get("stores_to", []):
                    base_name, _, off = st["dest"].partition("+")
                    if not base_name.startswith("arg"):
                        continue
                    ptr = (args[int(base_name[3:])] + int(off, 16)) & 0xFFFFFFFF
                    w = st["width"]
                    got = int.from_bytes(run.uc.mem_read(ptr, w), "little")
                    s = st["store_shift"]
                    exp = ((rv >> s) if s >= 0 else (rv << -s)) & int(st["store_mask"], 16)
                    if (got & int(st["store_mask"], 16)) != exp:
                        problems.append(f"trial {trial}: {addr:#x} out-param {got:#x} != field {exp:#x}")
            else:
                problems.append(f"trial {trial}: {addr:#x} template {t} has no differential check")
        if problems:
            return problems
    return problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Differential Unicorn check of cpmap_fieldscan exact records.")
    ap.add_argument("--records", default="artifacts/analysis/cpmap/fieldscan.jsonl")
    ap.add_argument("--image", default="artifacts/a6700-boot/cp-fw/cpapp-b.bin")
    ap.add_argument("--only", help="comma-separated function VAs (default: every exact record)")
    ap.add_argument("--out", help="write the per-function verdicts as jsonl")
    args = ap.parse_args(argv)
    data = Path(args.image).read_bytes()
    scan.check_identity(data)
    recs = [json.loads(line) for line in Path(args.records).read_text(encoding="utf-8").splitlines()]
    only = set(args.only.split(",")) if args.only else None
    todo = [r for r in recs if r["confidence"] == "exact" and (only is None or r["va"] in only)]
    skipped = [r for r in todo if any(a["template"].startswith("poll") for a in r["accesses"])]
    todo = [r for r in todo if r not in skipped]
    ok = Counter()
    bad = Counter()
    verdicts = []
    for rec in todo:
        info: set = set()
        problems = check_record(data, rec, info=info)
        key = rec["template"]
        (bad if problems else ok)[key] += 1
        verdicts.append({"va": rec["va"], "source": rec["source"], "template": key, "problems": problems,
                         "info": sorted(info)})
    print(json.dumps({"checked": len(todo), "agree": sum(ok.values()), "disagree": sum(bad.values()),
                      "skipped_poll_loops": len(skipped), "agree_by_template": dict(sorted(ok.items())),
                      "disagree_by_template": dict(sorted(bad.items())),
                      "with_dynamic_pointer_accesses": sum(1 for v in verdicts if v["info"])}, indent=1))
    for v in verdicts:
        if v["problems"]:
            print(v["va"], v["source"], v["template"], v["problems"][:2])
    if args.out:
        Path(args.out).write_text("".join(json.dumps(v, sort_keys=True) + "\n" for v in verdicts), encoding="utf-8")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
