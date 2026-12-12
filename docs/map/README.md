# Knowledge map

The evidence log (`docs/evidence/`) is ordered by time. Most questions are
about a subject: "what do we know about `0x602b253c`?", "is the E0379 conclusion still
valid?", "what must not be done before the next camera run?". The knowledge map answers
those questions by subject, with a status and evidence links on every claim.

The map summarises. Evidence records stay authoritative. Follow the links before acting
on a claim.

## Areas

Every evidence record belongs to at least one area. `check` fails on any
unassigned record. Each page ends with a record index extracted from the files themselves.

| Area | Page |
| --- | --- |
| L3 user space: original im.elf under InterpreterProbe | [l3-userspace.md](l3-userspace.md) |
| L2 full-system kernel boot (UnicornMachine) | [l2-kernel-boot.md](l2-kernel-boot.md) |
| QEMU sony-a6400 machine | [qemu-a6400.md](qemu-a6400.md) |
| QEMU sony-a6700 machine (CXD90057) | [qemu-a6700.md](qemu-a6700.md) |
| QEMU sony-a7c machine (ILCE-7C) | [qemu-a7c.md](qemu-a7c.md) |
| ILCE-6000 (CXD90014) sony-a6000 emulator | [a6000-emulator.md](a6000-emulator.md) |
| USB composite UVC/PTP on the physical camera (before EP0 runs) | [usb-composite.md](usb-composite.md) |
| USB / DWC3 EP0 control path (Track B UVC/PTP) | [usb-ep0.md](usb-ep0.md) |
| USB stack inside the emulators | [usb-emulated.md](usb-emulated.md) |
| Native USB debugger, monitor and diagnostic storage | [native-debugger.md](native-debugger.md) |
| Live hardware observations and peripheral contracts | [hardware-live.md](hardware-live.md) |
| Storage, SD card and backup service | [storage-sd-backup.md](storage-sd-backup.md) |
| Menu model and touch UI | [menu-touch-ui.md](menu-touch-ui.md) |
| Mod Loader and firmware mods | [mods.md](mods.md) |
| Imaging pipeline: color, RAW, RCRAW and recording paths | [imaging-pipeline.md](imaging-pipeline.md) |
| Wi-Fi and remote control | [wifi-and-remote.md](wifi-and-remote.md) |
| CXD90045 multi-device platform | [platform-multidevice.md](platform-multidevice.md) |
| ILCE-6400A qualification and firmware acquisition | [a6400a-acquisition.md](a6400a-acquisition.md) |
| Captured firmware dump sets and cross-body partition identity | [firmware-dumps.md](firmware-dumps.md) |
| BIONZ XR (CXD90057) ILCE-6700 offline firmware | [bionz-xr.md](bionz-xr.md) |
| ILCE-6700 shared Ghidra projects and program manifest | [ghidra-a6700.md](ghidra-a6700.md) |
| VCD codec CPU: IMOLA codec firmware (MIPS32LE) | [vcdcodec.md](vcdcodec.md) |
| SPICA and CCNR imaging/display blocks | [spica.md](spica.md) |
| DMM pools and the IDT_CAM/DMM coupling | [dmm-idt.md](dmm-idt.md) |
| libmpr.so: the ILCE-6400 2.00 media-processing library | [libmpr.md](libmpr.md) |
| libObj.so: the ILCE-6400 2.00 controller/UI/encoder bridge | [libobj.md](libobj.md) |
| cpapp-b.bin: ILCE-6700 CP static census | [a6700-cp.md](a6700-cp.md) |
| av-cam.bin: ILCE-6400 2.00 and ILCE-7M3 4.04 ORIL RTOS maps | [avcam.md](avcam.md) |
| .uxc / .uxd UI scene and resource containers (`#uxcscn`) | [uxcscn.md](uxcscn.md) |
| viewUnified2.so: ILCE-6400 2.00 UI/aspect/playback library | [viewunified2.md](viewunified2.md) |
| DFE output path (`Ofmt` / `Mwrap` / `RdcW0` / `IIF` / `MIF`) | [dfeout.md](dfeout.md) |

## Use

```powershell
.\venv\Scripts\python.exe -m tools.research.knowledge_map query 0x602b253c
.\venv\Scripts\python.exe -m tools.research.knowledge_map query E0379
.\venv\Scripts\python.exe -m tools.research.knowledge_map query ep0state
```

`query` matches entity ids, names, aliases, and addresses, claim text, and E-IDs. An E-ID
query also shows whether the claims that cite that record are still current. Read the
area page for the whole picture. `index.json` is the same data for tools.

## Layout

- `sources/<area>.toml`: the hand-curated source of truth.
- `<area>.md` and `index.json`: generated. Do not edit them by hand.

Each source has these tables:

| Table | Holds |
| --- | --- |
| `meta` | area, title, scope, target, evidence span, review date, what is not covered, and `records` (ranges such as `E0001-E0055`, single records such as `E0386:runb16`, path globs such as `cross_model/*`, and `-` exclusions) |
| `entity` | a subject: `problem`, `device`, `function`, `field`, `module`, `source`, `usb-identity`, `host`, `process`, `address`, `tool` |
| `claim` | one statement about one or more entities, with `status` and `evidence` |
| `frontier` | the open edge of the work: state, candidate, next step, hypotheses, what to read in the result |
| `hazard` | something that crashed, rebooted, or wasted a run, and the rule that prevents it |
| `drift` | a document whose stated status no longer matches the evidence |

Claim statuses:

| Status | Meaning |
| --- | --- |
| `verified-physical` | observed on the camera or host during a recorded run |
| `verified-offline` | disassembly, Unicorn execution, or static proof |
| `inference` | argued from evidence, not observed directly |
| `open` | stated hypothesis under test |
| `refuted` | tested and shown false |
| `retracted` | withdrawn after a later record corrected it |

## Coverage and the status dashboard

[`inventories.toml`](inventories.toml) lists firmware inventories: kernel functions and
DWC3 functions from a captured `/proc/kallsyms`, loaded modules, firmware ELF files,
`im.elf` static plugins, device nodes, and flash partitions. An entity joins an inventory
through `inventory = ["kernel.text:<symbol>", ...]`. Each named item is graded by the
strongest current claim about the entity: `verified` (a verified claim), `boundary` (an
open frontier item), or `decoded` (inference only).

`docs/images/research-status.svg`, shown in the README "Live Status Telemetry" section, is
rendered from this coverage by `python -m tools.research.render_research_status --write`.
It shows how much of each inventory the map describes. It is not a firmware compatibility
figure, and unmapped items are only not yet summarised.

The kallsyms and ELF sources are local and not tracked in Git. Their totals are recorded in
`inventories.toml` and re-verified, together with the source SHA-256 and every symbol that
an entity names, whenever the source file is present.

## Delivery claims

The map says what is known about a binary. It does not say that a backlog unlock was
reached. [coverage.toml](coverage.toml) is the delivery ledger: one row per Tier 1
outcome in [docs/mass_research_backlog.md](../mass_research_backlog.md), with a verdict of
`delivered`, `partial`, `untouched` or `blocked`, the evidence records and map claims or
frontiers that support it, and its remaining gap. "Mapped", "covered" and "spot-checked"
are not delivery. The rules and a worked example are in [CLAIM_DISCIPLINE.md](CLAIM_DISCIPLINE.md);
`python -m tools.research.claim_coverage --check` validates the ledger and fails a row
that claims more than its evidence, claims or gap allow.

## Deep curation

Most claims outside the pilot were written from titles, lead paragraphs and consolidated
documents. [CURATION_PLAN.md](CURATION_PLAN.md) is the long-term plan for contributors to read
every record in full and verify it claim by claim. Progress is tracked per area in
`meta.deep_reviewed` and shown by `python -m tools.research.knowledge_map todo`.
Pass an area name, such as `todo l3-userspace`, to limit the report to that area.
The [historical overview](OVERVIEW.md) preserves an earlier curation snapshot.

## Ids

New evidence records and claims use lane ids. Run

```powershell
.\venv\Scripts\python.exe -m tools.research.knowledge_map next-ids --area libmpr
```

It prints the next evidence id (for example `E2300001`, file
`docs/evidence/2300001-<slug>.md`) and the next claim id (`C2300001`). The id is `E` or `C`
plus seven digits: the two-digit lane of the map area, then a five-digit sequence. Every map
area has its own lane in [`id-lanes.toml`](id-lanes.toml), so two people who work in
different areas, in different checkouts, cannot get the same id. Nobody registers anything:
the lane comes from the area. A new map area adds one `[[lane]]` row with the lowest free
number.

Four-digit ids (`E0468`, `C9383`) are the legacy form. Every legacy id that existed when the
lanes were introduced stays valid in every tool and is never renamed. `id-lanes.toml`
freezes that set: the legacy record numbers in use (`legacy_records`), the numbers that
already named more than one record (`legacy_shared_records`) and each area's highest numeric
claim (`legacy_claim_max`). `check` refuses:

- a legacy record number that is not in `legacy_records` (a new record with an old-style id);
- a legacy number that names a second record, unless `legacy_shared_records` lists it;
- a numeric legacy claim above its area's `legacy_claim_max`;
- a lane id that names two records, sits in another area's lane or uses an unknown lane.

Claim ids with an area prefix of their own (`MPR108`, `UXC12`) are not affected.

A branch or fork that still carries new four-digit ids converts them with one command:

```powershell
.\venv\Scripts\python.exe -m tools.research.knowledge_map renumber --base upstream/main
.\venv\Scripts\python.exe -m tools.research.knowledge_map build
```

`renumber` renames each such record to the next lane id of its area and rewrites the
citations (`--dry-run` prints the plan). Where the old number also names a record on the base
branch, only the area's own map source is rewritten and the other citations are listed for
review. `check --base <ref>` reports ids that the branch adds and the base already uses.

Two people working in the same map area in separate checkouts can still take the same lane
id. `check` then fails on the merged tree (a lane id never names two records), and
`renumber --base` fixes the newer one.

## Maintenance rules

1. When a new evidence record changes what is known, update the area source in the same
   change, then run `build`.
2. Do not edit a claim in place when it turns out to be wrong. Add the new claim, set the
   old one to `retracted` or `refuted`, and point `superseded_by` at the new one.
3. Cite E-IDs. Where two legacy records share a number, qualify the reference with a
   filename fragment, such as `E0386:retraction` or `E0386:runb16`. Lane ids never need one.
4. `python -m tools.research.knowledge_map check` (also run by
   `tests/test_knowledge_map.py` in the guardrail job) fails on unknown or ambiguous
   evidence, dangling entity links, broken supersession chains, entities with no claim,
   and generated files that are out of date.
