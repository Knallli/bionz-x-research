#!/usr/bin/env python3
"""Per-row check of an ILCE-6700 two-machine co-sim run (log-only, offline).

Reads the receipts that `tools.research.a6700_link_harness --side both` leaves
in its run directory (harness.json, ap/model.log, cp/stderr.log) and reports,
for every AP ring row that was written, which of these stages the logs show:

  written   the AP's bank-A publish reached the link (one WRITE frame per row)
  bell      an AP->CP BELL frame was forwarded before the next row
  fetched   the CP sent a READ_REQ (the harness refuses it, E9254 section 2)
  handler   the CP ran inside the expected handler of that row (run level:
            cp-pc-sample / mmio-trace PCs inside the handler range; the logs
            have no per-row PC timeline, so this is "reached in the run")
  reply     a CP->AP WRITE frame followed the row
  head      the CP->AP WRITE that followed updated the AP LOW-ring head word

Nothing here starts QEMU or changes a run.  Row identity (dst, len, src, ring
idx) needs `ap-send-trace=on` in the AP machine options; without it the rows are
listed by publish order and the identity columns read "n/o" (not observable).

Labels: every cell is [O] observed in a log, "no" is [O-neg] (absent from the
log), "n/o" is [U] (the run did not record it).  The expected-handler table is
decoded from firmware (see EXPECTED) and is the reference a co-sim run is
checked against; ranges are conservative [A].
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from tools.research.log_store import log_exists, read_log_text

# (dst, cmd) -> expected CP behaviour.  cmd None = any.  [O] unless labelled.
# handler = (entry, length) in CP image VAs (Ghidra a6700-cp, E9347/E9356/E9352).
EXPECTED: dict[tuple[int, int | None], dict] = {
    (0x92840747, 0x0330): dict(
        name="adf_set_volume (reply-required)", handler=(0x653988, 0x200),
        reply="12 bytes 04 20 11 83 0c 00 01 00 00 00 00 00 to the row src",
        effect="volume function FUN_00176240 writes out+4; reply does not depend on it"),
    (0x92840747, 0x033F): dict(
        name="SYS_GET_SYSTEM_SOUND_ADDRESS (reply-required)", handler=(0x66A68A, 0x100),
        reply="0x18-byte body: u64 payload read from CP RAM 0x01A1463F, u32 status 0 at +8",
        effect="read only; key 0x00FA01A0 -> index 0x12 -> pointer 0x01A1463F"),
    (0x92840747, 0x0161): dict(
        name="status row (reply-required)", handler=None,
        reply="12 bytes, u32 status 0 at +8 [A mapper A]", effect="[U]"),
    (0x92840747, 0x0142): dict(
        name="send-only (send_no_wait_with_main_thread_i)", handler=None,
        reply="none (AP never receives)", effect="CP-side setting [U]"),
    (0x92840747, 0x015A): dict(
        name="send-only (send_no_wait_with_main_thread_i)", handler=None,
        reply="none", effect="CP-side setting [U]"),
    (0x92840747, 0x0160): dict(
        name="send-only (send_no_wait_with_main_thread_i)", handler=None,
        reply="none", effect="CP-side setting [U]"),
    (0x92840747, 0x0145): dict(
        name="send-only (send_no_wait_i), len 24", handler=None,
        reply="none", effect="[U]"),
    (0x92840747, 0x011B): dict(
        name="send-only (send_no_wait_i), arg 1..16", handler=None,
        reply="none", effect="[U]"),
    (0x9059000E, 0x0205): dict(
        name="vdf set_timecode (reply-required, no timeout)", handler=(0x6B8DE2, 0x100),
        reply="id 0x1205, 12-byte body, status 0, in a 0x24-byte dataflow message",
        effect="Execute 0x6B8E48 forwards to another task (0x6B8E70), result discarded"),
    (0x9059000E, 0x020B): dict(
        name="vdf cmd 0x020b (send-only SendAsync, no ReceiveASync)", handler=None,
        reply="none awaited by the AP", effect="[U]"),
    (0x92B4086F, None): dict(
        name="1504-byte stream into local CP queue 0x92B4086F", handler=(0x558AC4, 0x1A0),
        reply="none (fire and forget)",
        effect="CP link RX must enqueue with osal_snd_msg 0x558AC4 (local queue; "
               "0x5D8-byte record, tag 0x238F as built by 0xBE534C); the consumer "
               "task of the queue is [U]"),
}

LINK_ISR = (0xBD2330, 0x20)   # INTID 290 ch 0 consumer handler (E9361)

SENDTRACE = re.compile(
    r"a6700-sendtrace: #(\d+) t=(\d+) ns idx (\d+): dst=0x([0-9a-f]+) len=(\d+) "
    r"src=0x([0-9a-f]+) payload_pa=0x([0-9a-f]+)")
SLOT = re.compile(r"A1 AP send -> CP ring HIGH window page (\d+) slot (\d+)(?: epoch=(\d+))?")
PCSAMPLE = re.compile(r"PC-SAMPLE n=\d+ t_ns=\d+ cpu=\d+ pc=0x([0-9a-f]+)")
MMIOPC = re.compile(r"MMIO-TRACE .* pc=0x([0-9a-f]+)")
APWRITE = re.compile(r"a6700-cp-link: WRITE #(\d+) space AP parts \d+:(.*)")
PART = re.compile(r"\[PA 0x([0-9a-f]+) len (\d+)\]")
AP_LOW_HEAD_PAGES = (0x403F80000, 0x403F81000)  # LOW window page of the AP ring (E9361)


@dataclass
class Row:
    n: int
    slot: int | None = None
    epoch: int | None = None   # F-103: bridge receipt epoch (harness decision), else the route line
    ident: dict | None = None
    bell: int = 0
    fetched: int = 0
    reply_writes: int = 0
    head_updates: int = 0
    handler: str = "n/o"
    expected: dict | None = None


@dataclass
class Report:
    rows: list[Row] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    handler_hits: dict[str, int] = field(default_factory=dict)


def _lines(path: Path) -> list[str]:
    return read_log_text(path).splitlines() if log_exists(path) else []


def _expected_for(ident: dict | None) -> dict | None:
    if not ident:
        return None
    dst = ident["dst"]
    cmd = None
    if dst == 0x92840747 and ident["len"] >= 4:
        cmd = ident.get("cmd")
    if dst == 0x9059000E and ident["len"] >= 0x1C:
        cmd = ident.get("cmd")
    return EXPECTED.get((dst, cmd)) or EXPECTED.get((dst, None))


def build_report(run_dir: Path, ident_log: Path | None = None) -> Report:
    rep = Report()
    harness = run_dir / "harness.json"
    if not harness.is_file():
        rep.notes.append(f"no harness.json in {run_dir}: nothing to correlate")
        return rep
    h = json.loads(harness.read_text())
    bridge = h.get("bridge") or {}
    decisions = bridge.get("decisions") or []
    counters = bridge.get("counters") or {}
    if len(decisions) < sum((counters.get("writes") or {}).values()) + \
            sum((counters.get("bells") or {}).values()):
        rep.notes.append("harness decision log is capped: later frames are not listed")
    ap_lines = _lines(run_dir / "ap" / "model.log")
    if ident_log is not None:
        # identity only, taken from another AP log of the same boot (order pairing)
        slots_src = ap_lines
        ap_lines = _lines(ident_log)
        rep.notes.append(f"row identity read from {ident_log} (a different run; "
                         "paired by publish order only)")
    cp_lines = _lines(run_dir / "cp" / "stderr.log")

    slot_matches = [m for ln in (slots_src if ident_log else ap_lines) if (m := SLOT.search(ln))]
    slots = [int(m.group(2)) for m in slot_matches]
    slot_epochs = [int(m.group(3)) if m.group(3) else None for m in slot_matches]
    traces = []
    for ln in ap_lines:
        m = SENDTRACE.search(ln)
        if m:
            traces.append(dict(idx=int(m.group(3)), dst=int(m.group(4), 16),
                               len=int(m.group(5)), src=int(m.group(6), 16),
                               pa=int(m.group(7), 16)))
    if traces and slots and len(traces) != len(slots):
        rep.notes.append(f"ap-send-trace lists {len(traces)} sends but the link route "
                         f"{len(slots)}: identity pairing is by order and may be off "
                         "(the trace caps at 512 sends)")
    if not traces:
        rep.notes.append("ap-send-trace was off in this run: row identity is n/o")

    # cmd of ADF/VDF rows is not in the sendtrace header line; the first payload
    # line follows it ("payload[N]: .."), parse w0 high half as cmd for 0x92840747.
    pay = {}
    for i, ln in enumerate(ap_lines):
        m = SENDTRACE.search(ln)
        if m and i + 1 < len(ap_lines):
            pm = re.search(r"payload\[\d+\]: ((?:[0-9a-f]{2} ?)+)", ap_lines[i + 1])
            if pm:
                pay[int(m.group(1))] = bytes.fromhex(pm.group(1).replace(" ", ""))
    for t_no, b in pay.items():
        t = traces[t_no - 1] if 0 < t_no <= len(traces) else None
        if t and len(b) >= 4:
            if t["dst"] == 0x92840747:
                t["cmd"] = int.from_bytes(b[2:4], "little")
            elif t["dst"] == 0x9059000E and len(b) >= 28:
                t["cmd"] = int.from_bytes(b[26:28], "little")

    ap_write_parts = []
    for ln in (slots_src if ident_log else ap_lines):
        m = APWRITE.search(ln)
        if m:
            ap_write_parts.append([int(p, 16) for p, _ in PART.findall(m.group(2))])

    # walk the harness timeline
    cur: Row | None = None
    cp_writes_seen = 0
    for d in decisions:
        kind, src, action = d.get("kind"), d.get("source"), d.get("action")
        if src == "ap" and kind == "WRITE" and "bank-A" in (d.get("reason") or ""):
            n = len(rep.rows)
            row = Row(n=n, slot=slots[n] if n < len(slots) else None,
                      ident=traces[n] if n < len(traces) else None,
                      epoch=d.get("epoch", slot_epochs[n] if n < len(slot_epochs) else None))
            row.expected = _expected_for(row.ident)
            rep.rows.append(row)
            cur = row
        elif cur is not None and src == "ap" and kind == "BELL" and action == "forward":
            cur.bell += 1
        elif cur is not None and src == "cp" and kind == "READ_REQ":
            cur.fetched += 1
        elif cur is not None and src == "cp" and kind == "WRITE":
            cur.reply_writes += 1
            if cp_writes_seen < len(ap_write_parts) and any(
                    base <= pa < base + 0x1000 and (pa & 0xFFF) in (0x004, 0xCE4)
                    for pa in ap_write_parts[cp_writes_seen] for base in AP_LOW_HEAD_PAGES):
                cur.head_updates += 1
            cp_writes_seen += 1

    # handler reach (run level): PCs from pc-sample and mmio-trace
    pcs = [int(m.group(1), 16) for ln in cp_lines if (m := PCSAMPLE.search(ln) or MMIOPC.search(ln))]
    spans = {f"{v['name']} @0x{v['handler'][0]:X}": v["handler"]
             for v in EXPECTED.values() if v["handler"]}
    spans[f"link ISR @0x{LINK_ISR[0]:X}"] = LINK_ISR
    for name, (start, length) in spans.items():
        rep.handler_hits[name] = sum(start <= pc < start + length for pc in pcs)
    for row in rep.rows:
        if row.expected and row.expected["handler"]:
            s, ln_ = row.expected["handler"]
            hits = sum(s <= pc < s + ln_ for pc in pcs)
            row.handler = f"yes({hits})" if hits else "no"
        elif row.expected:
            row.handler = "[U] handler undecoded"
    rep.notes.append(f"{len(pcs)} CP PCs from pc-sample/mmio-trace; sampling is coarse, "
                     "'no' means not sampled, not 'never ran'")
    rep.notes.append(f"harness counters: bells {counters.get('bells')}, "
                     f"writes {counters.get('writes')}, reads {counters.get('reads')}")
    return rep


def render(rep: Report) -> str:
    out = ["row slot  dst         len   src         bell fetch reply head handler  expected"]
    for r in rep.rows:
        i = r.ident
        ident = (f"0x{i['dst']:08x} {i['len']:<5} 0x{i['src']:08x}" if i
                 else "n/o         n/o   n/o       ")
        if i and "cmd" in i:
            ident += f" cmd 0x{i['cmd']:04x}"
        out.append(f"{r.n:<3} {str(r.slot) if r.slot is not None else 'n/o':<4} {ident} "
                   f"{('yes' if r.bell else 'no'):<4} {('yes' if r.fetched else 'no'):<5} "
                   f"{('yes' if r.reply_writes else 'no'):<5} "
                   f"{('yes' if r.head_updates else 'no'):<4} {r.handler:<8} "
                   f"{r.expected['name'] if r.expected else 'n/o'}"
                   + (f"  epoch {r.epoch}" if r.epoch is not None else ""))
    out.append("")
    out.append("handler samples in the run: " + "; ".join(
        f"{k}: {v}" for k, v in rep.handler_hits.items()))
    out.extend("note: " + n for n in rep.notes)
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run_dir", type=Path, help="two-machine harness run directory")
    ap.add_argument("--ident-log", type=Path, default=None,
                    help="AP model.log with ap-send-trace lines from another run of "
                         "the same boot (offline validation only)")
    ap.add_argument("--json", action="store_true", help="print JSON instead of a table")
    a = ap.parse_args(argv)
    rep = build_report(a.run_dir, a.ident_log)
    if a.json:
        print(json.dumps(dict(rows=[r.__dict__ for r in rep.rows], notes=rep.notes,
                              handler_hits=rep.handler_hits), indent=1, default=str))
    else:
        print(render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
