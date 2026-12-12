#!/usr/bin/env python3
"""Domain definitions for the ILCE-6700 CP static census (``cpapp-b.bin``).

The CP firmware talks to the device space ``0xF0000000..0xFFFFFFFF`` (plus a few
declared windows below). This module groups the 4 KiB pages of that space into device
domains and records, per page, the research evidence and the model status of the
``sony-a6700-cp`` QEMU machine. Page attributions, names and evidence ids come from
the repository's evidence records (cited per range); they are leads for the research,
not promotions of any item's maturity.

Model status (``MODEL_WINDOWS``) is a *declared* table written from a read-only reading
of ``emulators/qemu-a6700/hw/arm/sony-a6700-cp.c`` and ``hw/misc/a6700-*.c``. It is
cross-checked by :func:`parse_cp_create_regs` (every literal ``cp_create_regs`` window in
the source must be covered by the table; see ``tests/test_cpmap_domains.py``). The
statuses are:

* ``mapped``   - a plain-storage page exists unconditionally; no behaviour is modelled;
* ``partial``  - modelled behaviour on an unconditional page (timer, SCU, GIC, GPIO);
* ``opt-in``   - only with a machine property (default off, the page stays fail-closed);
* ``unmapped`` - not covered by any window: the ``cp.unmapped`` catch-all stops at the
  first touch (fail-closed).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import struct

PAGE_SIZE = 0x1000


@dataclass(frozen=True)
class DomainDef:
    id: str
    phase: int
    milestone: str
    title: str
    filename: str
    description: str


DOMAINS: tuple[DomainDef, ...] = (
    DomainDef("VPH", 1, "P1", "VPH / VFXMIX / DPL display", "VPH.json",
              "Video plane hardware: VPH unit 0xF42A0000 and its sub-pages, VFXMIX units 0xF5540000+n*0x10000, "
              "DCVP and DPL display ports; frame-apply IRQs 0xA0/0xC5/0xC6 (E9480, E9481)."),
    DomainDef("JPG", 2, "P2", "JPEG codec", "JPG.json",
              "Hardware JPEG codec units 0xF55A0000+n*0x10000 (n=0..4), INTIDs 0x8E..0x92 and the "
              "per-AIF-port enable page 0xF300B000 (E9470)."),
    DomainDef("GPE", 2, "P2", "GPE (cpgpe / CGL)", "GPE.json",
              "CP GPE C-FIFO/S-FIFO units 0xF5500000 and 0xF5510000, sync status and INTIDs 0x7B..0x7E "
              "(E9495, E9502, E9503)."),
    DomainDef("PIPE", 1, "P1", "cp-pipe pipeline block", "PIPE.json",
              "Main pipeline register block 0xF5410000..0xF5412FFF (config words, count polls)."),
    DomainDef("ISP", 2, "P2", "ISP / imaging pipeline", "ISP.json",
              "Per-ISP indexed block 0xF4009000 (+idx<<20), F4xxxxxx imaging pages, CamCore IIF/SGC "
              "0xF3480000 group and the ZPD CamCore group 0xF5800000."),
    DomainDef("SCU", 1, "P1", "SCU, clock/reset & GIC", "SCU.json",
              "System control unit 0xF1388000 (wait-set polls), clock/reset controller 0xF5400000 and "
              "the GIC-400 distributor/CPU interface 0xF13A1000/0xF13A2000."),
    DomainDef("TMR", 2, "P2", "Timers & watchdog", "TMR.json",
              "HWTIMER channels 0xF1042000+ch*0x1000 (INTIDs 413..416 and further) and the watchdog "
              "0xF1052000."),
    DomainDef("LINK", 2, "P2", "Link, PCIe & DMAC", "LINK.json",
              "PCIe PHY 0xF11C0000, PCIe DMAC 0xF6780000, loader PCIe pages 0xF6400000/0xF6500000 and the "
              "PCIe endpoint mailbox word 0x00107F00 (E9239)."),
    DomainDef("AIF", 1, "P1", "AIF/AIC, TDL & DMA", "AIF.json",
              "AIF/AIC port pages and the CamTdl/TDL groups in 0xF2000000..0xF3FFFFFF (except the pages "
              "attributed elsewhere), G3_TDL 0xF40A0000, DMA330 0xF1056000+ (E9228..E9277)."),
    DomainDef("STOR", 1, "P1", "Storage: HS block, OSPI & Adam", "STOR.json",
              "HS block 0xF4800000..0xF49FFFFF (storage and stream-link instances), OSPI 0xF1054000 and "
              "the Adam slave window 0xD4000000.."),
    DomainDef("PERI", 2, "P2", "ADC, GPIO, SIO, UART, I2C, SSI", "PERI.json",
              "Low-speed peripherals 0xF1000000..0xF1041FFF: I2C 0xF1012000, SSI 0xF101C000, GPIO "
              "0xF101D000, ADC 0xF1040000/0xF1041000 and the unlisted SIO/UART pages."),
    DomainDef("LDR", 2, "P2", "Loader / mailbox RAM", "LDR.json",
              "Loader and mailbox RAM windows 0xFE000000..0xFEFFFFFF and the high mask-like constants "
              "0xFFFF0000..0xFFFFFFFF."),
    DomainDef("RES", 2, "none", "Residue: unattributed device pages", "RES.json",
              "Device pages reached by the scan that belong to no declared range; the bound is recorded "
              "in docs/a6700-cp/cp-map/README.md."),
)

DOMAIN_IDS = tuple(d.id for d in DOMAINS)
RESIDUE_DOMAIN = "RES"
DOMAIN_BY_ID = {d.id: d for d in DOMAINS}

# --------------------------------------------------------------------------- windows

# Device space and the declared extra windows (all pages in them are target pages).
@dataclass(frozen=True)
class AddressWindow:
    start: int
    end: int  # exclusive
    name: str
    source: str


DEVICE_WINDOWS: tuple[AddressWindow, ...] = (
    AddressWindow(0xF0000000, 0x100000000, "device-space",
                  "AGENTS.md / A6700 CP census: CP device registers 0xF0000000..0xFFFFFFFF"),
    AddressWindow(0xD4000000, 0xDC000000, "adam-window",
                  "sony-a6700-cp.c CP_ADAM_WIN_BASE/CP_ADAM_WIN_SIZE (E9428)"),
    AddressWindow(0x00107F00, 0x00107F04, "pcie-ep-mailbox",
                  "sony-a6700-cp.c CP_PCIE_EP_ADDR/CP_PCIE_EP_SIZE"),
)


def in_device_window(address: int) -> bool:
    return any(w.start <= address < w.end for w in DEVICE_WINDOWS)


def page_of(address: int) -> int:
    return address & ~(PAGE_SIZE - 1) & 0xFFFFFFFF


# --------------------------------------------------------------------------- named ranges


@dataclass(frozen=True)
class NamedRange:
    start: int
    end: int  # exclusive
    domain: str
    block: str
    evidence: tuple[str, ...]


# First match wins: narrow carve-outs precede their coarse parents.
NAMED_RANGES: tuple[NamedRange, ...] = (
    NamedRange(0xF42A0000, 0xF42B0000, "VPH", "VPH unit and sub-pages (status 0xA0/0xA4/0xA8, plane groups)", ("E9481", "E9480")),
    NamedRange(0xF5540000, 0xF5570000, "VPH", "VFXMIX units 0..2 (+n*0x10000)", ("E9480",)),
    NamedRange(0xF54C0000, 0xF54D0000, "VPH", "G11_DCVP display ports", ("E9480",)),
    NamedRange(0xF4C00000, 0xF4C50000, "VPH", "G12 DPLMON/DPLEXT display ports", ("E9480",)),
    NamedRange(0xF55A0000, 0xF55F0000, "JPG", "JPEG codec units 0..4 (+n*0x10000)", ("E9470",)),
    NamedRange(0xF300B000, 0xF300C000, "JPG", "JPEG per-AIF-port enable page (+id*16)", ("E9470",)),
    NamedRange(0xF5500000, 0xF5520000, "GPE", "CP GPE units 0/1 (C-FIFO count +0x0, status +0x14, W1C +0x10)", ("E9495", "E9502", "E9503")),
    NamedRange(0xF5410000, 0xF5413000, "PIPE", "cp-pipe pipeline block (F5410000/11000 modelled, F5412000 not)", ("E9510",)),
    NamedRange(0xF5400000, 0xF5410000, "SCU", "clock/reset controller (cp-clk)", ("E9510",)),
    NamedRange(0xF1388000, 0xF1390000, "SCU", "SCU (wait-set polls, RESET set/clear)", ("E9510",)),
    NamedRange(0xF13A0000, 0xF13B0000, "SCU", "GIC-400 distributor/CPU interface", ("E9510",)),
    NamedRange(0xF1042000, 0xF1052000, "TMR", "HWTIMER channels (+ch*0x1000)", ("E9224", "E9510")),
    NamedRange(0xF1052000, 0xF1053000, "TMR", "watchdog", ("E9510",)),
    NamedRange(0xF1054000, 0xF1055000, "STOR", "OSPI controller", ("E9351",)),
    NamedRange(0xF1056000, 0xF1060000, "AIF", "DMA330 pair and channel config pages", ("E9428",)),
    NamedRange(0xF11C0000, 0xF1200000, "LINK", "PCIe PHY", ("E9239",)),
    NamedRange(0xF1000000, 0xF1042000, "PERI", "low-speed peripherals (I2C, SSI, GPIO, ADC, SIO, UART)", ("E9510",)),
    NamedRange(0xF3480000, 0xF3490000, "ISP", "CamCore IIF/SGC group", ("E9247",)),
    NamedRange(0xF40A0000, 0xF40B0000, "AIF", "G3_TDL group page", ("E9268",)),
    NamedRange(0xF4000000, 0xF4800000, "ISP", "F4xxxxxx imaging pages (per-ISP family 0xF4009000 + idx<<20)", ("E9510",)),
    NamedRange(0xF4800000, 0xF4A00000, "STOR", "HS block / stream-link instances", ("E9510",)),
    NamedRange(0xF5800000, 0xF5810000, "ISP", "ZPD CamCore group", ("E9260",)),
    NamedRange(0xF2000000, 0xF4000000, "AIF", "AIF/AIC port pages, CamTdl and TDL groups", ("E9228", "E9237", "E9264")),
    NamedRange(0xF6000000, 0xF9000000, "LINK", "PCIe loader/DMAC pages (F6400000, F6500000, F6780000)", ("E9239",)),
    NamedRange(0xFE000000, 0xFF000000, "LDR", "loader / mailbox RAM windows", ("E9217",)),
    NamedRange(0xFFFF0000, 0x100000000, "LDR", "mask-like high constants (not device registers)", ("E9510",)),
    NamedRange(0xD4000000, 0xDC000000, "STOR", "Adam slave window", ("E9428",)),
    NamedRange(0x00107F00, 0x00107F04, "LINK", "PCIe endpoint mailbox word", ("E9239",)),
)


def named_range_of(address: int) -> NamedRange | None:
    for r in NAMED_RANGES:
        if r.start <= address < r.end:
            return r
    return None


def domain_of_page(page: int) -> str:
    r = named_range_of(page)
    return r.domain if r else RESIDUE_DOMAIN


def block_of_page(page: int) -> tuple[str, tuple[str, ...]]:
    r = named_range_of(page)
    if r is None:
        return "unattributed device page", ()
    return r.block, r.evidence


# --------------------------------------------------------------------------- model status


@dataclass(frozen=True)
class ModelWindow:
    start: int
    end: int  # exclusive
    status: str  # mapped | partial | opt-in
    name: str
    ref: str


_SRC = "sony-a6700-cp.c"
_B = 0x1000
# Declared from a read-only reading of sony-a6700-cp.c (line numbers are those of the
# 2026-12-02 working tree); a6700-cpgpe.c / a6700-cpjpeg.c for the GPE and JPEG devices.
MODEL_WINDOWS: tuple[ModelWindow, ...] = (
    ModelWindow(0xF13A1000, 0xF13A3000, "partial", "gic", f"{_SRC}:4168 GICv2 dist/cpu (default on)"),
    ModelWindow(0xF1042000, 0xF1052000, "partial", "hwtimer", f"{_SRC}:4184 timer ch0..15; IRQ with timer-irq=on (opt-in)"),
    ModelWindow(0xF1388000, 0xF1389000, "partial", "cp-scu", f"{_SRC}:4296 plain storage + PLL special case (cp_is_scu_pll)"),
    ModelWindow(0xF5400000, 0xF5410000, "mapped", "cp-clk", f"{_SRC}:4305 plain storage"),
    ModelWindow(0xF5410000, 0xF5412000, "mapped", "cp-pipe", f"{_SRC}:4313 plain storage (F5412000 not covered)"),
    ModelWindow(0xF1052000, 0xF1053000, "mapped", "cp-wdt", f"{_SRC}:4320 plain storage, expiry not modelled"),
    ModelWindow(0xF11C0000, 0xF1200000, "mapped", "cp-pcie-phy", f"{_SRC}:4334 plain storage"),
    ModelWindow(0xF6780000, 0xF6781000, "mapped", "cp-pcie-dmac", f"{_SRC}:4338 plain storage; opt-in cp-dmac-model replaces it"),
    ModelWindow(0xF1012000, 0xF1017000, "mapped", "cp-i2c", f"{_SRC}:4481 plain storage"),
    ModelWindow(0xF1040000, 0xF1042000, "mapped", "cp-adc0/1", f"{_SRC}:4498 plain storage"),
    ModelWindow(0xF4830000, 0xF4831000, "mapped", "cp-dev-f483", f"{_SRC}:4500 plain storage"),
    ModelWindow(0xF4840000, 0xF4841000, "mapped", "cp-dev-f484", f"{_SRC}:4501 plain storage"),
    ModelWindow(0xF4850000, 0xF4851000, "mapped", "cp-dev-f485", f"{_SRC}:4502 plain storage"),
    ModelWindow(0xF4930000, 0xF4931000, "mapped", "cp-dev-f493", f"{_SRC}:4503 plain storage"),
    ModelWindow(0xF35A1000, 0xF35A2000, "partial", "cp-prc-ports", f"{_SRC}:5395 plain storage + busy-bit clear of +0x204/+0x284 (E9599 cp-prc-ports, default on)"),
    ModelWindow(0xF1246000, 0xF1248000, "partial", "cp-vout1/2", f"{_SRC}:7740 plain storage + ready bit +0x010 bit 0 (E9883 cp-vout-ready, default on)"),
    ModelWindow(0xF100F000, 0xF1011000, "partial", "cp-tpu4/5", f"{_SRC}:7750 store-and-read-back TPU counters, no interrupt, no pulse source (E9870 cp-tpu)"),
    ModelWindow(0xF1005000, 0xF100B000, "partial", "cp-sio-window", f"{_SRC}:7890 SIO channel registers (plain storage; transfer and peer models are separate options)"),
    ModelWindow(0xF4800000, 0xF4810000, "mapped", "cp-hs", f"{_SRC}:4505 plain storage (cp-hs)"),
    ModelWindow(0xF101D000, 0xF101E000, "partial", "gpio", f"{_SRC}:4733 GPIO model"),
    ModelWindow(0xF1054000, 0xF1055000, "opt-in", "cp-ospi", f"{_SRC}:4352 ospi-model / ospi-flash (default off)"),
    ModelWindow(0xF1056000, 0xF1058000, "opt-in", "cp-dma330", f"{_SRC}:1926 dma330 (default off)"),
    ModelWindow(0xF1058000, 0xF105A000, "opt-in", "cp-dma330-chcfg", f"{_SRC}:1952 dma330 channel config"),
    ModelWindow(0xF55A0000, 0xF55F0000, "opt-in", "cp-jpeg", f"{_SRC}:4519 + a6700-cpjpeg.c (cp-jpeg, default off)"),
    ModelWindow(0xF300B000, 0xF300C000, "opt-in", "cp-jpeg-enable", f"{_SRC}:4522 (cp-jpeg)"),
    ModelWindow(0xF5500000, 0xF5520000, "opt-in", "cp-gpe", f"{_SRC}:4542 + a6700-cpgpe.c (cp-gpe=fifo|sync)"),
    ModelWindow(0xF3411000, 0xF3412000, "opt-in", "cp-aif-port0", f"{_SRC}:4582 aif-window"),
    ModelWindow(0xF3511000, 0xF3512000, "opt-in", "cp-aif-port17", f"{_SRC}:4592 aif-window2"),
    ModelWindow(0xF3C11000, 0xF3C12000, "opt-in", "cp-aif-family1", f"{_SRC}:226 aif-family"),
    ModelWindow(0xF3822000, 0xF3823000, "opt-in", "cp-aif-family2", f"{_SRC}:226 aif-family"),
    ModelWindow(0xF3922000, 0xF3923000, "opt-in", "cp-aif-family3", f"{_SRC}:226 aif-family"),
    ModelWindow(0xF3C22000, 0xF3C23000, "opt-in", "cp-aif-family4", f"{_SRC}:226 aif-family"),
    ModelWindow(0xF3832000, 0xF3833000, "opt-in", "cp-aif-family5", f"{_SRC}:226 aif-family"),
    ModelWindow(0xF3932000, 0xF3933000, "opt-in", "cp-aif-family6", f"{_SRC}:226 aif-family"),
    ModelWindow(0xF3C32000, 0xF3C33000, "opt-in", "cp-aif-family7", f"{_SRC}:226 aif-family"),
    ModelWindow(0xF3580000, 0xF3581000, "opt-in", "cp-aif-family8", f"{_SRC}:226 aif-family"),
    ModelWindow(0xF3582000, 0xF3583000, "opt-in", "cp-aif-family9", f"{_SRC}:226 aif-family"),
    ModelWindow(0xF3480000, 0xF3482000, "opt-in", "cp-f348-window", f"{_SRC}:272 f348-window pages 0..1"),
    ModelWindow(0xF3483000, 0xF3484000, "opt-in", "cp-f348-window", f"{_SRC}:272 f348-window page 2"),
    ModelWindow(0xF3485000, 0xF3486000, "opt-in", "cp-f348-window", f"{_SRC}:272 f348-window page 3"),
    ModelWindow(0xF5800000, 0xF5801000, "opt-in", "cp-zpd-window", f"{_SRC}:2063 zpd-window"),
    ModelWindow(0xF3400000, 0xF3401000, "opt-in", "cp-camtdl-window", f"{_SRC}:4640 camtdl-window"),
    ModelWindow(0xF3A2E000, 0xF3A30000, "opt-in", "cp-tdlaif-ports", f"{_SRC}:426 tdlaif-ports groups 0/1"),
    ModelWindow(0xF3A58000, 0xF3A59000, "opt-in", "cp-tdlaif-ports", f"{_SRC}:426 tdlaif-ports group 2"),
    ModelWindow(0xF382E000, 0xF3830000, "opt-in", "cp-camtdl-ports", f"{_SRC}:524 camtdl-ports (alias pages)"),
    ModelWindow(0xF3858000, 0xF3859000, "opt-in", "cp-camtdl-ports", f"{_SRC}:524 camtdl-ports"),
    ModelWindow(0xF40A0000, 0xF40A1000, "opt-in", "cp-camtdl-ports", f"{_SRC}:524 camtdl-ports"),
    ModelWindow(0xF3C80000, 0xF3C81000, "opt-in", "cp-camtdl-ports", f"{_SRC}:524 camtdl-ports"),
    ModelWindow(0xF3410000, 0xF3411000, "opt-in", "cp-rdcl0-group0", f"{_SRC}:4700 rdcl0-groups B"),
    ModelWindow(0xF3412000, 0xF3413000, "opt-in", "cp-rdcl0-group0-sub", f"{_SRC}:4702 rdcl0-groups B+0x2000"),
    ModelWindow(0xF3510000, 0xF3511000, "opt-in", "cp-rdcl0-group1", f"{_SRC}:4700 rdcl0-groups B"),
    ModelWindow(0xF3512000, 0xF3513000, "opt-in", "cp-rdcl0-group1-sub", f"{_SRC}:4702 rdcl0-groups B+0x2000"),
    ModelWindow(0xF6400000, 0xF6401000, "opt-in", "cp-loader-pcie0", f"{_SRC}:4715 loader-exec"),
    ModelWindow(0xF6500000, 0xF6501000, "opt-in", "cp-loader-pcie1", f"{_SRC}:4716 loader-exec"),
    ModelWindow(0xFE000000, 0xFE500000, "opt-in", "cp.loader0", f"{_SRC}:662 loader RAM window (loader)"),
    ModelWindow(0xFE800000, 0xFED00000, "opt-in", "cp.loader1", f"{_SRC}:663 loader RAM window (loader)"),
    ModelWindow(0xD4000000, 0xDC000000, "opt-in", "cp-adam-window", f"{_SRC}:1980 adam-stub window"),
    ModelWindow(0x00107F00, 0x00107F04, "opt-in", "cp-pcie-ep", f"{_SRC}:2127 pcie-ep"),
)


def model_of_page(page: int) -> tuple[str, str]:
    """Return ``(status, ref)`` of the model for a page (``unmapped`` when uncovered)."""
    for w in MODEL_WINDOWS:
        if w.start <= page < w.end:
            return w.status, f"{w.name}: {w.ref}"
    return "unmapped", f"{_SRC}: cp.unmapped catch-all (fail-closed at first touch)"


_CREATE_RE = re.compile(r'cp_create_regs\(\s*sysmem\s*,\s*"([^"]+)"\s*,\s*(0x[0-9A-Fa-f]+)(?:ULL)?\s*,\s*([^,]+),')


def parse_cp_create_regs(source: Path) -> list[tuple[str, int, int | None]]:
    """Literal ``cp_create_regs(sysmem, "name", 0xADDR, SIZE, ...)`` windows of the source.

    SIZE is returned when it is a plain hex literal or ``N * 0xH`` product, else None.
    """
    out = []
    text = source.read_text(encoding="utf-8", errors="replace")
    for m in _CREATE_RE.finditer(text):
        size = None
        s = m.group(3).strip()
        if re.fullmatch(r"0x[0-9A-Fa-f]+", s):
            size = int(s, 16)
        elif re.fullmatch(r"\d+\s*\*\s*0x[0-9A-Fa-f]+", s):
            a, b = re.split(r"\s*\*\s*", s)
            size = int(a) * int(b, 16)
        out.append((m.group(1), int(m.group(2), 16), size))
    return out


# --------------------------------------------------------------------------- table-indirect pages

# Pages whose base is not a constant in the code: it comes from a pointer table in the image, an
# index formula or a BSS table that a cited record documents. They are declared here, each with
# its derivation rule, evidence and status, and enter the page denominator with source
# ``table-indirect`` (``LOCATED``: a static lead, never a runtime observation). Nothing is
# invented: an ``image-table`` entry is *read from the image at build time* and must match its
# declared window (fail closed); a ``constants``/``formula`` entry cites the record that gives the
# values and, where the image can confirm it, ``verify_bytes`` (VA, hex) that must match the image.
KIND_TABLE, KIND_CONSTANTS, KIND_FORMULA = "image-table", "constants", "formula"
STATUS_IMAGE, STATUS_CITED, STATUS_INFERRED = "image-derived", "evidence-cited", "formula-inferred"


@dataclass(frozen=True)
class TableIndirect:
    id: str
    kind: str
    rule: str                      # derivation rule in words
    evidence: tuple[str, ...]      # E-ids (and disasm:/ghidra: ids) that document the table or formula
    status: str
    window: tuple[int, int]        # every derived base must lie in [lo, hi): fail closed otherwise
    page_offsets: tuple[int, ...] = (0,)   # page offsets added to the page of each derived base
    table_va: int = 0              # image-table: VA of record 0
    stride: int = 4                # image-table: bytes between records
    count: int = 0                 # image-table: number of records
    first_index: int = 0           # image-table: first record index read (table_va is record 0)
    word: int = 0                  # image-table: word of the record that holds the base
    skip_zero: bool = False        # image-table: ignore zero words (unused slots)
    constants: tuple[int, ...] = ()        # constants: the cited bases
    formula: tuple[int, int, int] = (0, 0, 0)  # formula: (base, step, count) -> base + i*step
    verify_bytes: tuple[tuple[int, str], ...] = ()  # (VA, hex bytes) the image must contain


TABLE_INDIRECT: tuple[TableIndirect, ...] = (
    TableIndirect(
        "jpeg-unit-table", KIND_TABLE,
        "5 unit bases from the image table 0x00522234 (FUN_00522228(id)); E9470 documents unit offsets "
        "+0x000..+0x2450, i.e. unit pages +0x0000, +0x1000, +0x2000",
        ("E9470",), STATUS_IMAGE, (0xF55A0000, 0xF55F0000), (0, 0x1000, 0x2000), 0x00522234, 4, 5),
    TableIndirect(
        "aic-port-table-display", KIND_TABLE,
        "port register blocks (word 0) of the AIC/AIF port table 0x010E3920 (stride 12) for the indices "
        "0xBE..0xE2 that E9480 section 3 names (VFXMIX0..2, JPG0..4, DCVP, DPLMON, DPLEXT); the page of each "
        "non-zero port block",
        ("E9480",), STATUS_IMAGE, (0xF4C00000, 0xF5800000), (0,), 0x010E3920, 12, 0xE2 - 0xBE + 1, 0xBE, 0, True),
    TableIndirect(
        "aic-port-table-vph", KIND_TABLE,
        "port register blocks (word 0) of the same table for the indices 0xE9..0xF0 (G13_VPH readers and "
        "writers, E9480 section 3, E9481 section on the AIC indices)",
        ("E9480", "E9481"), STATUS_IMAGE, (0xF42A0000, 0xF42B0000), (0,), 0x010E3920, 12, 0xF0 - 0xE9 + 1, 0xE9, 0, True),
    TableIndirect(
        "vfxmix-pointer-tables", KIND_TABLE,
        "six VFXMIX register pointer tables 0x011A1874/80/8C/98/A4/B0 (3 words each, one per instance: "
        "+0x1004, +0x107C, +0x1080, +0x10B8, +0x1100, +0x1118)",
        ("E9480",), STATUS_IMAGE, (0xF5540000, 0xF5570000), (0,), 0x011A1874, 4, 18),
    TableIndirect(
        "vfxmix-unit-formula", KIND_FORMULA,
        "VFXMIX unit n = 0..2 at 0xF5540000 + n*0x10000 (E9480 section 4: instances < 3); unit pages +0x0000 "
        "(ports +0x200/+0x280/+0x380) and +0x1000 (registers +0x1004..+0x1118)",
        ("E9480",), STATUS_INFERRED, (0xF5540000, 0xF5570000), (0, 0x1000), formula=(0xF5540000, 0x10000, 3)),
    TableIndirect(
        "dcd-unit-table", KIND_TABLE,
        "14 decompression-unit bases of the table 0x010E7AD8 (VPH R0..R10, DPLMON, DPLEXT; E9480 section 3)",
        ("E9480",), STATUS_IMAGE, (0xF42A0000, 0xF4C50000), (0,), 0x010E7AD8, 4, 14),
    TableIndirect(
        "gpe-base-table", KIND_CONSTANTS,
        "GPE unit bases stored by FUN_00BD7D4E into the BSS table 0x01A6A398 (stride 8): unit 0 = 0xF5500000, "
        "unit 1 = 0xF5510000; the table itself is runtime-written, the values are cited",
        ("E9495",), STATUS_CITED, (0xF5500000, 0xF5520000), (0,), constants=(0xF5500000, 0xF5510000)),
    TableIndirect(
        "isp-indexed-block", KIND_FORMULA,
        "per-ISP block 0xF4009000 + idx*0x100000, idx 0..6 (the accessor at 0x00B5BE3A checks `cmp r0,#7` and "
        "computes `add.w r0, r1, r0, lsl #20` on 0xF4009000)",
        ("E9510", "disasm:0x00b5be3a"), STATUS_INFERRED, (0xF4000000, 0xF4800000), (0,),
        formula=(0xF4009000, 0x100000, 7),
        verify_bytes=((0x00B5BE3A, "0728" "06d2" "49f20001" "cff20041" "01eb0050" "7047"),)),
)

class TableIndirectError(RuntimeError):
    """A declared table does not match the image (fail closed)."""


@dataclass(frozen=True)
class DeclaredPage:
    page: int
    entries: tuple[str, ...]      # TableIndirect ids that derive the page
    evidence: tuple[str, ...]
    statuses: tuple[str, ...]


def resolve_table_indirect(data: bytes, base: int = 0x108000,
                           entries: tuple[TableIndirect, ...] | None = None) -> list[DeclaredPage]:
    """Derive the declared pages from the image; raises :class:`TableIndirectError` on any mismatch.

    ``image-table`` entries read their words from ``data`` (VA = file offset + ``base``) and every
    non-skipped word must lie in the declared window; ``verify_bytes`` must equal the image.
    The result is sorted by page, so two builds are identical.
    """
    acc: dict[int, tuple[set[str], set[str], set[str]]] = {}

    def add_base(e: TableIndirect, b: int) -> None:
        if not (e.window[0] <= b < e.window[1]):
            raise TableIndirectError(f"{e.id}: base 0x{b:08X} is outside the declared window "
                                     f"0x{e.window[0]:08X}..0x{e.window[1]:08X}")
        for po in e.page_offsets:
            pg = page_of(b) + po
            ent, ev, st = acc.setdefault(pg, (set(), set(), set()))
            ent.add(e.id)
            ev.update(e.evidence)
            st.add(e.status)

    for e in entries if entries is not None else TABLE_INDIRECT:
        for va, hexb in e.verify_bytes:
            want = bytes.fromhex(hexb)
            have = data[va - base:va - base + len(want)]
            if have != want:
                raise TableIndirectError(f"{e.id}: image bytes at 0x{va:08X} differ from the declared instruction sequence")
        if e.kind == KIND_TABLE:
            for i in range(e.first_index, e.first_index + e.count):
                off = e.table_va + i * e.stride + 4 * e.word - base
                if off < 0 or off + 4 > len(data):
                    raise TableIndirectError(f"{e.id}: record {i} lies outside the image")
                w = struct.unpack_from("<I", data, off)[0]
                if w == 0 and e.skip_zero:
                    continue
                add_base(e, w)
        elif e.kind == KIND_CONSTANTS:
            for c in e.constants:
                add_base(e, c)
        elif e.kind == KIND_FORMULA:
            b0, step, n = e.formula
            for i in range(n):
                add_base(e, b0 + i * step)
        else:  # pragma: no cover
            raise TableIndirectError(f"{e.id}: unknown kind {e.kind}")
    return [DeclaredPage(p, tuple(sorted(ent)), tuple(sorted(ev)), tuple(sorted(st)))
            for p, (ent, ev, st) in sorted(acc.items())]


# --------------------------------------------------------------------------- contracts

# Curated research questions: the deliverables of the project. One per domain plus
# named cross-cutting contracts. Each is UNMAPPED until evidence answers it.
CONTRACTS: tuple[tuple[str, str, str], ...] = (
    ("dom-vph", "VPH", "VPH/VFXMIX/DPL register contract: first-touch order, frame-apply IRQ core, +0x38 status/clear, plane ports"),
    ("dom-jpg", "JPG", "JPEG codec register contract: decode programming, start, status/IRQ, output generator, model status"),
    ("dom-gpe", "GPE", "GPE C-FIFO/S-FIFO contract: free count, status +0x14, W1C +0x10/+0x104, sync IRQ, model status"),
    ("dom-pipe", "PIPE", "cp-pipe block contract: config words, +0x400/+0x404/+0x408 count polls, F5412000 page, model status"),
    ("dom-isp", "ISP", "ISP/imaging contract: per-ISP indexed block family, IIF/SGC, ZPD CamCore register groups"),
    ("dom-scu", "SCU", "SCU/clock/reset/GIC contract: wait-set bit 24 polls at +0x100/+0x104/+0x10C, RESET set/clear, clock enable switch tables"),
    ("dom-tmr", "TMR", "Timer/watchdog contract: HWTIMER channels, clear bits, watchdog key/expiry"),
    ("dom-link", "LINK", "Link/PCIe/DMAC contract: PHY status, DMAC descriptor protocol, loader PCIe pages, endpoint mailbox"),
    ("dom-aif", "AIF", "AIF/AIC/TDL/DMA contract: port register protocol, CamTdl groups, DMA330 channel config"),
    ("dom-stor", "STOR", "HS/OSPI/Adam contract: HS storage polls, stream-link instances, OSPI, Adam window"),
    ("dom-peri", "PERI", "ADC/GPIO/SIO/UART/I2C/SSI contract: status/IRQ, conversion, FIFO and transfer behaviour"),
    ("dom-ldr", "LDR", "Loader/mailbox RAM contract: windows, mailbox words and release protocol"),
    ("dom-res", "RES", "Residue classification: every unattributed page attributed to a block or retired with a reason"),
    ("x-intno-sources", "SCU", "Every INTID has a source block, status/enable/clear registers and a model status"),
    ("x-task-wake-graph", "SCU", "RTOS task table: entry, priority, wait objects, creator and boot-list reach per task"),
    ("x-poll-loops", "SCU", "Every static poll loop: page, register, mask, sense, function, and the model behaviour that ends it"),
    ("x-boot-reachability", "SCU", "Call-graph reach of device pages from boot lists, task entries and ISR handlers (measured order of next stops)"),
    ("x-indexed-families", "ISP", "Indexed register families (per-ISP stride, JPEG/VFXMIX unit stride, HWTIMER, I2C) and their index ranges"),
    ("x-pointer-table-bases", "AIF", "Device bases reached only through pointer tables (GPE 0x01A6A398, JPEG 0x00522234, AIC table 0x010E3920)"),
    ("x-address-window-maps", "LDR", "64-bit address window tables 0x00CD07E0 / 0x00CD0960 and AIF address translation"),
    ("x-isr-footprints", "SCU", "Per-ISR register footprint: status read, clear write and enable registers for each handler"),
    ("x-model-gaps", "RES", "Ranked list of unmapped/opt-in pages the co-sim CP can reach, with probe specs for runtime-only facts"),
)
CONTRACT_IDS = tuple(c[0] for c in CONTRACTS)
CONTRACT_BY_ID = {c[0]: c for c in CONTRACTS}

# Contracts and pages seeded above LOCATED because a cited evidence record gives
# register-level behaviour (state, evidence ids, model status note).
SEED_CONTRACTS: dict[str, tuple[str, tuple[str, ...], str]] = {
    "dom-vph": ("DECODED", ("E9480", "E9481"), "register contract decoded; several field meanings [U]; VPH model unmapped"),
    "dom-jpg": ("CONTRACT", ("E9470",), "opt-in model cp-jpeg implements the contract"),
    "dom-gpe": ("CONTRACT", ("E9495", "E9502", "E9503"), "opt-in model cp-gpe=fifo|sync implements the contract"),
}
SEED_PAGE_RANGES: tuple[tuple[int, int, str, tuple[str, ...]], ...] = (
    (0xF55A0000, 0xF55F0000, "CONTRACT", ("E9470",)),  # refined by seed_page_state
    (0xF5500000, 0xF5520000, "CONTRACT", ("E9495", "E9502", "E9503")),
    (0xF42A0000, 0xF42B0000, "DECODED", ("E9481", "E9480")),
    (0xF5540000, 0xF5570000, "DECODED", ("E9480",)),
)


def seed_page_state(page: int) -> tuple[str, tuple[str, ...]] | None:
    """Return the seeded ``(state, evidence)`` for a page, or None (LOCATED by the tool)."""
    if 0xF55A0000 <= page < 0xF55F0000:
        # E9470 documents per-unit offsets +0x000..+0x2450: pages +0x0000..+0x2000 of each unit.
        if (page & 0xFFFF) < 0x3000:
            return "CONTRACT", ("E9470",)
        return None
    for lo, hi, st, ev in SEED_PAGE_RANGES:
        if lo <= page < hi:
            return st, ev
    return None
