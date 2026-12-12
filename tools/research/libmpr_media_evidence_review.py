"""Reconcile retained media receipts with their exact original ELF function rows."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
from struct import pack

from project_paths import PROJECT_ROOT
from tools.research import elf_tag_xrefs as elf

EVIDENCE = "E9889"
MAP = PROJECT_ROOT / "docs/libmpr-map"
LEDGER = MAP / "media-evidence-accounting.json"
DATABASE = PROJECT_ROOT / "artifacts/analysis/libmpr-map/libmpr_map.sqlite"
IMAGE_SHA256 = "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12"
PROOFS = {
    "media-profile-output-contracts.jsonl": "4a1ed35521e3f69a00dd9165f99f8ebf54755fff2573d3b1c7ab581afbdfda29",
    "wfs-accessor-boundary.json": "aa409df05c27163b0ae727e2f08652c01c31809ea09cff90a2445e2e29711610",
    "mp4-writer-contracts.json": "a76b6304d778cba23b200f006b31c1d81a37fab27707ecd25e46afc1f5b19063",
    "linked-internal-M9R-02.jsonl": "6cb9ef326556c7e1cb70833d1af2d426354457b0c885bead77094f6a9febfd1e",
    "linked-internal-object-02.jsonl": "7bbc9bfb296056fa0fb576b0db86e42c051fb6bbdf8c03034586a209b1a19df8",
    "bounded-pcode-M9R-04.jsonl": "78f0560f4a856990663e7113adcde3883d2f29f97ff92dc53f3e91815bd90137",
    "bounded-pcode-unwind-entries.jsonl": "b2ec1ebc287af395fbe8a8cec26c0fc43f2a61c8f280a72bb6bd772f63d754bd",
}
LAYOUTS = (0x02000000, 0x06000000)
PATH, APPEND, PROPERTIES, MATERIAL = 0x7C7928, 0x908358, 0x90A6A0, 0x90A9E0
VISUAL = 0x86F1EC
# Exact rooted two-way transfers, with the original taken target listed first.
BRANCHES = {
    PATH: {0x7C793A: (0x7C798C, 0x7C793C), 0x7C793C: (0x7C798C, 0x7C793E), 0x7C7966: (0x7C798C, 0x7C7968)},
    VISUAL: {},
    APPEND: {0x908362: (0x908382, 0x908364), 0x90836C: (0x90837E, 0x90836E)},
    PROPERTIES: {0x90A706: (0x90A73A, 0x90A708), 0x90A742: (0x90A776, 0x90A744), 0x90A7A4: (0x90A7B6, 0x90A7A6)},
    MATERIAL: {0x90AA76: (0x90AA2C, 0x90AA78), 0x90AACA: (0x90AA80, 0x90AACC),
               0x90AB1C: (0x90AAD2, 0x90AB1E), 0x90AB3C: (0x90AB4E, 0x90AB3E)},
}
ENTRIES = {
    PATH: (0x7C7D9C, 124, 45, "E0885", "linked-internal-object-02.jsonl", "E9857"),
    VISUAL: (0x86F43C, 134, 47, "E9823", "bounded-pcode-unwind-entries.jsonl", "E9816"),
    APPEND: (0x907982, 44, 21, "E2751", "linked-internal-M9R-02.jsonl", "E9842"),
    PROPERTIES: (0x90750A, 288, 108, "E2751", "linked-internal-M9R-02.jsonl", "E9842"),
    MATERIAL: (0x907B44, 376, 134, "E9651", "bounded-pcode-M9R-04.jsonl", "E9842"),
}


def require(value, message):
    if not value:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def read(name):
    return (MAP / name).read_bytes().replace(b"\r\n", b"\n")


def proof_sources():
    results = {}
    for name, checksum in PROOFS.items():
        data = read(name)
        require(digest(data) == checksum, f"The retained {name} changed")
        if name.endswith(".json") or name == "media-profile-output-contracts.jsonl":
            results[name] = json.loads(data)
        else:
            results[name] = {row[0]: row for line in data.splitlines() if isinstance(row := json.loads(line), list)}
    return results


def recorded_profile_branches(receipt):
    require(tuple(receipt["layouts"]) == LAYOUTS and receipt["evidence"] == "E9842"
            and receipt["image_sha256"] == IMAGE_SHA256, "The retained profile execution identity differs")
    branches = {}
    for va, names in ((PROPERTIES, ("System", "Attached")),
                      (MATERIAL, ("Component", "Proxy", "RelevantInfo"))):
        cases = [row for row in receipt["cases"] if int(row["entry"], 16) == va]
        good = [row for row in cases if row["status"] == 0]
        short = [row for row in cases if row["status"] == 13]
        require(all(row["copies"] == row["append_calls"] > 0 for row in good)
                and any(0 < row["copies"] < row["append_calls"] - 1 and row["reset_recovery"] for row in short)
                and any(row["copies"] == 0 and row["append_calls"] > 1 for row in short),
                f"The retained copy, overflow and latch cases differ for {va:#x}")
        witnesses = {}
        for branch, name in zip(BRANCHES[va], (*names, "status"), strict=True):
            if name == "status":
                taken, fall = good, short
            else:
                present = [row for row in good if name in row["children"]]
                absent = [row for row in good if name not in row["children"]]
                taken, fall = (absent, present) if va == PROPERTIES else (present, absent)
            require(taken and fall, f"Both original {name} outcomes are required for {va:#x}")
            witnesses[f"{branch:#x}"] = [[row["mode"], row["status"]] for row in (taken[0], fall[0])]
        branches[va] = witnesses
    branches[APPEND] = {"0x908362": ["latched after overflow", "first append"],
                        "0x90836c": ["first overflow", "successful original copy"]}
    return branches


def recorded_path_branches(receipt, flow):
    require(tuple(row["base"] for row in receipt["layouts"]) == LAYOUTS and receipt["evidence"] == "E9857"
            and receipt["image_sha256"] == IMAGE_SHA256 and receipt["substituted_calls"] == 0
            and receipt["host_file_operations_serviced"] == 0, "The retained path execution identity differs")
    for layout in receipt["layouts"]:
        cases = {row["variant"]: row for row in layout["cases"] if row["case"] == "path-builder"}
        require(set(cases) == {"exact", "short", "null-path", "null-output", "second-source"},
                "The retained path case roster differs")
        require(all(row["return_rva"] == 0x7C7994 for row in cases.values())
                and cases["exact"]["return_status"] == cases["second-source"]["return_status"] == 0
                and cases["short"]["return_status"] == 0x31000001
                and cases["exact"]["output_capacity"] == cases["short"]["output_capacity"] + 1
                and cases["short"]["prefix_rva"] == cases["exact"]["prefix_rva"] != 0,
                "The retained path size, selection and return cases differ")
        for name, compares in (("null-output", (0x7C793A,)), ("null-path", (0x7C793A, 0x7C793C))):
            seen = [pc for pc in sorted(flow.insns) if pc < 0x7C793A]
            seen.extend(compares)
            seen.extend(pc for pc in sorted(flow.insns) if pc >= 0x7C798C)
            row = cases[name]
            require(len(seen) == row["instructions"] and digest(pack(f"<{len(seen)}I", *seen)) == row["trace_sha256"],
                    "The original recorded null path no longer matches the static path")
    return {"0x7c793a": ["null-output", "exact"], "0x7c793c": ["null-path", "exact"],
            "0x7c7966": ["short", "exact"]}


def recorded_visual_cases(receipt):
    require(receipt["evidence"] == "E9816" and receipt["image_sha256"] == IMAGE_SHA256
            and sorted(map(int, receipt["layouts"])) == list(LAYOUTS), "The recorded visual writer identity differs")
    expected = [(2, 1, 86), (3, 1, 102), (3, 2, 188), (3, 1, 117), (3, 1, 129), (3, 1, 140)]
    for layout in receipt["layouts"].values():
        require([(row["mode"], len(row["dimensions"]), row["bytes"]) for row in layout["stsd"][2:]] == expected,
                "The retained visual rows differ from the original guarded writer cases")
    return list(range(2, 8))


def require_new_owners():
    prior_specs = set()
    for name in ("internal-leaf-functions.jsonl", "linked-internal-spec-ready.jsonl", "original-m9r-contracts.jsonl"):
        for line in read(name).splitlines():
            record = json.loads(line)
            if "va" in record:
                value = record["va"]
                prior_specs.add(int(value, 16) if isinstance(value, str) else value)
    partials = {row["owner"] for name, key in (("alternate-flow-earlier-ownership.json", "owners"),
                                              ("guarded-table-earlier-ownership.json", "overlaps"))
                for row in json.loads(read(name))[key]}
    require(not ENTRIES.keys() & (prior_specs | partials), "An earlier proof or split already owns a row")
    functions = json.loads(read("shards/M9R_residue.json"))["functions"]["states"]
    for address in ENTRIES:
        state = functions.get(f"{address:#010x}")
        require(state in (None, {"state": "SPEC_READY", "evidence": [EVIDENCE]}),
                f"The exact state is already owned at {address:#x}")


def build(image_path: Path, database: Path):
    contents = image_path.read_bytes()
    require(len(contents) == 12_740_352 and digest(contents) == IMAGE_SHA256, "The updater image identity differs")
    sources = proof_sources()
    require_new_owners()
    branch_witnesses = recorded_profile_branches(sources["media-profile-output-contracts.jsonl"])
    image = elf.Image(contents)
    decoder = elf.FlowDecoder(image)
    rows = []
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        require(db.execute("select value from meta where key='image_sha256'").fetchone() == (IMAGE_SHA256,),
                "The SQLite function index belongs to a different image")
        for va, (caller, size, count, grade, old_ledger, evidence) in sorted(ENTRIES.items()):
            key = f"{va:#010x}"
            end, = db.execute("select min(vaddr) from functions where vaddr > ?", (va,)).fetchone()
            require(end == va + size and db.execute("select domain,name from functions where vaddr=?", (va,)).fetchone()
                    == ("M9R", None), f"The exact indexed function extent differs at {key}")
            prior = sources[old_ledger][key]
            require(grade in ("E9651", "E9823") or prior[1] == "D",
                    f"The recorded previous grade differs at {key}")
            witness = decoder.decode(caller, caller + 4, True).insns[caller]
            require(witness.mnemonic == "bl" and witness.operands == (("imm", va),),
                    f"The original direct Thumb caller differs at {key}")
            flow = decoder.decode(va, end, True)
            branches = {pc: ins.succs for pc, ins in flow.insns.items() if len(ins.succs) > 1}
            terminals = [ins for ins in flow.insns.values() if not ins.succs]
            if va == VISUAL:
                require([(ins.addr, ins.mnemonic, ins.operands) for ins in terminals]
                        == [(0x86F26E, "b.w", (("imm", 0x85CD60),))], "The original direct visual tail differs")
            else:
                require(all(ins.mnemonic.startswith("pop") and 15 in ins.writes for ins in terminals),
                        f"Unexpected owned return at {key}")
            require(len(flow.insns) == count and not flow.unresolved_tables and branches == BRANCHES[va]
                    and all(ins.mnemonic != "it" for ins in flow.insns.values()),
                    f"Unexpected owned instruction set, branches or returns at {key}")
            extra = {}
            if va == PATH:
                branch_witnesses[va] = recorded_path_branches(sources["wfs-accessor-boundary.json"], flow)
            if va == VISUAL:
                branch_witnesses[va] = {}
                extra["retained_visual_case_indices"] = recorded_visual_cases(sources["mp4-writer-contracts.json"])
                extra["original_tail"] = "0x0085cd60"
            require(set(branch_witnesses[va]) == {f"{pc:#x}" for pc in branches},
                    f"Retained observations do not cover the expected branches at {key}")
            raw = b"".join(image.read(pc, ins.size) for pc, ins in sorted(flow.insns.items()))
            if grade == "E0885":
                require(digest(image.read(va, size))[:16] == prior[7], f"The previous E0885 extent differs at {key}")
            else:
                require(digest(raw) == prior[6 if grade == "E2751" else 1],
                        f"The previous owned-instruction digest differs at {key}")
            rows.append({"va": key, "size": size, "entry_witness": f"bl {caller:#010x}", "prior_evidence": grade,
                         "recorded_evidence": evidence, "owned_instructions": count, "owned_sha256": digest(raw),
                         "branch_witnesses": branch_witnesses[va], **extra})
    return {"evidence": EVIDENCE, "image_sha256": IMAGE_SHA256, "retained_sources": PROOFS,
            "new_firmware_executions": 0, "functions": rows}


def check_avc_count(image_path: Path, database: Path) -> None:
    address, end = 0x859060, 0x85906C
    contents = image_path.read_bytes()
    require(len(contents) == 12_740_352 and digest(contents) == IMAGE_SHA256, "The updater image identity differs")
    old_index = read("linked-internal-object-03.jsonl")
    require(digest(old_index) == "49bb8a36a9fbe03dff86e2d4f1968b2f6f4a868008fa2ff22dda1e15bcf92024",
            "The retained DECOMPILED index changed")
    prior, = (row for line in old_index.splitlines() if isinstance(row := json.loads(line), list)
              and row[0] == "0x00859060")
    require(prior == ["0x00859060", "D", 12, 6, "T", [], "ret", "891bac7f1306e6b3", "FFRR"],
            "The exact old row differs")
    with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True) as db:
        require(db.execute("select value from meta where key='image_sha256'").fetchone() == (IMAGE_SHA256,)
                and db.execute("select domain,name from functions where vaddr=?", (address,)).fetchone() == ("M9R", None)
                and db.execute("select min(vaddr) from functions where vaddr > ?", (address,)).fetchone() == (end,),
                "The SQLite row or extent differs")
    states = json.loads(read("shards/M9R_residue.json"))["functions"]["states"]
    require(states.get("0x00859060") in (None, {"state": "SPEC_READY", "evidence": ["E9890"]}),
            "A different evidence record already owns the row")
    image = elf.Image(contents)
    decoder = elf.FlowDecoder(image)
    flow = decoder.decode(address, end, True)
    require(digest(image.read(address, end - address)) == "891bac7f1306e6b34dd4817c32bb6e18a47c71b582a4fb24ecd84312bb8cef1e"
            and len(flow.insns) == 6 and not flow.unresolved_tables and all(len(ins.succs) <= 1 for ins in flow.insns.values()),
            "The branchless count body differs")
    for pc in (0x85B44C, 0x85B47C):
        insn = decoder.decode(pc, pc + 4, True).insns[pc]
        require((insn.mnemonic, insn.operands) == ("bl", (("imm", address),)), "The sizing call site differs")
    receipt = read("avc-entry-producer-contracts.json")
    require(digest(receipt) == "30a791a39a52b6f712b3a6a0e0e61b142b77afc2fb2a0a36a99ffcfe54a6bc94",
            "The retained sizing receipt changed")
    layouts = json.loads(receipt)
    require(tuple(int(base, 16) for base in layouts) == LAYOUTS, "The original linked layouts differ")
    for layout in layouts.values():
        stages = [row["stages"] for row in layout["samples"]]
        require([(row["size"]["instructions"], len(row["appends"])) for row in stages]
                == [(126, 0), (382, 2), (638, 4), (510, 3)], "The archived size and traversal cases differ")
    print("E9890: one exact original AVC parameter-count proof")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path, help="Local pinned libmpr.so input for static decoding")
    parser.add_argument("--db", type=Path, default=DATABASE)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Compare with the published accounting ledger")
    mode.add_argument("--check-avc-count", action="store_true", help="Verify the separately retained E9890 AVC count proof")
    args = parser.parse_args(argv)
    if args.check_avc_count:
        check_avc_count(args.image, args.db)
        return 0
    result = json.dumps(build(args.image, args.db), indent=2, sort_keys=True) + "\n"
    if args.check:
        require(read(LEDGER.name) == result.encode("ascii"), "The published audit ledger differs")
        print(f"{EVIDENCE}: exact accounting for {len(ENTRIES)} retained function proofs")
    else:
        print(result, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
