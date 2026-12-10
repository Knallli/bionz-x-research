"""Find av-cam code that addresses a data range, and any store that lands in it (E2781).

Runs the Thumb-2 dataflow of :mod:`tools.research.dmm_unit_consumers` over
every code function in ``avcam_map.sqlite`` and reports, for a VA range
``[lo, hi)``:

* every function in which a register holds a constant address within
  ``slack`` bytes of the range (a *reference*);
* every store through such a register: a plain store is reported when
  ``base + displacement`` lands in the range; an indexed store or ``stm``
  through such a base is always reported as a possible writer.

One extension to the analyzer is applied here, not in the shared module:
``add rX, pc`` folds a constant ``rX`` into ``rX + address + 4`` (av-cam's
usual way to form a data address). Read-only; the output is a JSON receipt.

Limits: addresses that reach code through memory or arguments, rather than
being formed from constants in the same function, are not seen.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from tools.research import dmm_unit_consumers as duc

STORES = ("str", "strh", "strb", "strd", "stm", "stmia", "stmdb", "stmea", "stmfd")


class TableProbe(duc.Analyzer):
    """Analyzer that records references to, and stores into, one VA range."""

    def __init__(self, image: bytes, base: int, lo: int, hi: int, slack: int):
        super().__init__(image, base)
        self.lo, self.hi, self.slack = lo, hi, slack
        self.refs: list[int] = []
        self.stores: list[tuple] = []

    def _near(self, value) -> bool:
        return bool(value) and value[0] == "c" and any(
            self.lo - self.slack <= x < self.hi + self.slack for x in value[1])

    def step(self, insn, state, events, va, end):
        hit = [r for r, v in enumerate(state) if self._near(v)]
        if hit:
            self.refs.append(insn.address)
            name = insn.mnemonic.split(".")[0]
            if name in STORES:
                arm = self.cs.arm
                for op in insn.operands:
                    if op.type == arm.ARM_OP_MEM and self.reg(insn, op.mem.base) in hit:
                        bases = state[self.reg(insn, op.mem.base)][1]
                        if op.mem.index:
                            self.stores.append(("indexed", insn.address, insn.mnemonic, insn.op_str))
                        elif any(self.lo <= (c + op.mem.disp) & duc.WORD < self.hi for c in bases):
                            self.stores.append(("direct", insn.address, insn.mnemonic, insn.op_str))
                if name.startswith("stm") and self.reg(insn, insn.operands[0].reg) in hit:
                    self.stores.append(("stm", insn.address, insn.mnemonic, insn.op_str))
        folded = None
        if insn.mnemonic.split(".")[0] in ("add", "adds") and insn.op_str.endswith(", pc") \
                and insn.op_str.count(",") == 1:
            rd = self.reg(insn, insn.operands[0].reg)
            value = state[rd]
            if value and value[0] == "c":
                folded = (rd, ("c", frozenset((x + insn.address + 4) & duc.WORD for x in value[1])))
        out = super().step(insn, state, events, va, end)
        if folded:
            state[folded[0]] = folded[1]
        return out

    def probe(self, va: int, size: int) -> dict:
        self.refs, self.stores = [], []
        self.analyze(va, size)
        return {"refs": sorted(set(self.refs)), "stores": sorted(set(self.stores))}


def _work(args):
    image_path, chunk, lo, hi, slack = args
    probe = TableProbe(Path(image_path).read_bytes(), duc.ORIL_BASE, lo, hi, slack)
    out, errors = {}, []
    for va, size in chunk:
        try:
            result = probe.probe(va, size)
        except Exception as error:  # counted and reported
            errors.append((va, repr(error)))
            continue
        if result["refs"]:
            out[va] = result
    return out, errors


def scan(avcam: Path, db: Path, lo: int, hi: int, slack: int, workers: int) -> dict:
    image = avcam.read_bytes()
    digest = hashlib.sha256(image).hexdigest()
    if digest != duc.AVCAM_SHA256:
        raise SystemExit(f"identity mismatch: av-cam.bin sha256 {digest}")
    connection = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    functions = connection.execute(
        "select va, size from function where region = 'code' order by va").fetchall()
    chunks = [functions[i::workers * 8] for i in range(workers * 8)]
    found, errors = {}, []
    with ProcessPoolExecutor(workers) as pool:
        for part, errs in pool.map(_work, [(str(avcam), c, lo, hi, slack) for c in chunks]):
            found.update(part)
            errors.extend(errs)
    return {
        "input": {"avcam_sha256": digest, "functions": len(functions),
                  "range": [hex(lo), hex(hi)], "slack": hex(slack)},
        "analysis_errors": len(errors),
        "referencing_functions": {hex(va): {"refs": [hex(a) for a in r["refs"]],
                                            "stores": [list(s[:2]) + list(s[2:]) for s in r["stores"]]}
                                  for va, r in sorted(found.items())},
        "possible_writers": sorted(hex(va) for va, r in found.items() if r["stores"]),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--avcam", type=Path, required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--lo", type=lambda s: int(s, 0), required=True)
    parser.add_argument("--hi", type=lambda s: int(s, 0), required=True)
    parser.add_argument("--slack", type=lambda s: int(s, 0), default=0x400)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = scan(args.avcam, args.db, args.lo, args.hi, args.slack, args.workers)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(f"functions={report['input']['functions']} errors={report['analysis_errors']} "
          f"referencing={len(report['referencing_functions'])} "
          f"possible_writers={len(report['possible_writers'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
