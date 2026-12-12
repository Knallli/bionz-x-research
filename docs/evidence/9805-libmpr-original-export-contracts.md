# E9805 - Original export contracts in ILCE-6400 2.00 libmpr.so

2026-12-11. Offline. Scope is the 2,461 export rows graded DECOMPILED at baseline
`74da7fa20` (2,447 functions by virtual address). The firmware is the packaged
updater image `nflasha15_unpacked/lib/libmpr.so` (12,740,352 bytes, SHA-256
`40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`).
The Phase 0 SQLite index and export identifiers were checked against this
image and baseline shard ownership. No camera, raw storage, network, or firmware mutation was used.

The audited contract ledger covers 72 distinct export names at 68 distinct
function addresses. Four same-address C1/C2 constructor pairs contribute two
export names each and one function address each. The 68 existing function
rows belong to M1A 17, M1B 1, M1C 1, M2D 1, M2E 3, M2F 7, and M9R 38.
No own-body halfword overlaps a prior SPEC_READY body or another new row.
The weighted maturity delta if both map dimensions are advanced is 0.21244
percentage points at the unchanged denominators. The exact alias-aware promotion plan preserves the original shard denominators.

## Primary sources and independent execution

- [E2743](2743-libmpr-libobj-exported-leaf-function-contracts.md)
  establishes the export symbol, Thumb entry, and symbolic/Unicorn criteria.
- [E2745](2745-libmpr-libobj-internal-leaf-and-call-dag-function-contracts.md)
  establishes bounded original internal callee replay.
- [E2749](2749-libmpr-libobj-linked-export-replay.md)
  establishes the pinned 17-file linked set. Every dependency was checked
  against its SHA-256 and all 586 bindings were cross-checked against the
  existing DT_NEEDED closure provider map. The target was relocated at
  `0x02000000` and `0x06000000`, with page zero unmapped. Closure
  identity is recorded per layout in each receipt.
- [E0886](0886-tier1-strict-bar-grade-recalibration.md)
  distinguishes complete replayable contracts from locations, xrefs and
  partial runs. This cohort requires complete return and oracle agreement.

The symbolic adapter in `tools/research/libmpr_export_contracts.py` uses the existing symbolic trace tree
and separately runs the original instructions in Unicorn 2.1.4. This proves
47 unique entry addresses at both layouts over 793 paths per layout,
18,013 inputs per layout and 201,318 compared memory accesses per layout.
It compares GPRs, SP, LR, defined flag bits, return mode/site and every
runtime caller/stack memory access, and requires full instruction and
feasible-path coverage. It expands the path bound to 160 and keeps a whole
contract even when its rendered form exceeds the historical 480-character
presentation limit. It includes local call DAGs without PLT dependencies.
When an instruction loads an applied aligned `R_ARM_RELATIVE` literal
pointing into the same read-only libmpr mapping, both layouts must prove the
same normalized place and pointer VAs. The symbolic fixture generator may
supply caller-owned data only. Ordinary reads or writes anchored to a fixed
image address are refused, leaving those rows to an independent original-data
oracle.

Five of the closed entry addresses execute real internal callees. For example,
the MMgr WFS and DFS complete/base constructors at `0x7ca174` and
`0x7c3a30` both call `MMgrFileAccessCtrl` at `0x7c68d8`. All three
constructor addresses have C1/C2 aliases. C++ object allocation and
destruction are outside these caller-supplied object-memory contracts.
The `FileAccCache_SetLogMprFileIfInfo` row at `0x24e70c` executes the
original short local helper at `0x1ca4a6` and returns under the trace-tree
oracle. PubUtil contracts include GPS and camera-info field copies in both
directions. The caller-owned buffers must satisfy AAPCS and the existing
memory-access and private stack-frame assumptions. There are no synthetic
callee responses.

The independent `tools/research/libmpr_export_tables.py` oracle proves 21 bounded enum lookup
functions identified by their complete Thumb compare/IT/table-selection/return
shape. Its Python rule is an unsigned bounds check followed by a word at the
indexed immutable table cell, or the default. The oracle reads original
relocated entries to calculate the output and Unicorn separately executes the
original function in the complete linked image. It checks every argument-to-cell
mapping (408 entries, plus out-of-range controls, 871 total inputs per
layout), every touched stack and data word, instruction coverage, return
value, applicable caller registers and AAPCS-preserved state. The deliberately
wrong oracle output was rejected. Forward and reversed row, base and vector
traversals produced byte-identical receipts.

Representative entries are `FlashLib::GetErrorString` `0x34b4a0` (keys
1 through 85), `FlashLib::GetIdString` `0x34c698` (0 through 131),
`DubbingBase::ConvErrorCodeFromMprErrCd` `0x378314` (0 through 78, numeric
result), and `MprMonCtrl::CnvAudioCodec` `0x875338` (0 through 4,
string pointer result). Integer values and normalized address/sha256 pairs
for string results are in the ledger. Firmware code and string bodies are
absent from the ledger.

The exploratory symbolic receipts preserve branch budget, external provider and
fixed-image-address refusals. Of the 115 addresses
submitted to the final symbolic pass, 47 pass, 26 require an image-data
oracle (21 covered separately), 20 hit step limits, 10 hit path limits,
5 have an out-of-contract relocation, 3 have a missing path witness,
3 hit an unsupported indirect call, and 1 hits an event limit.
Functions requiring an unproved start-time state, mutable global table, OS
reply, callback, or syscall remain open.

## Shared OSAL frontier

[The E2747 map entry](../map/libmpr.md) and its
[primary record](2747-libmpr-osal-uipc-feacore-lifecycle-wfs-fileif-abi.md)
describe the original ABI and constructed test limitations. A new complete
first-blocker census reran the original symbolic exploration over 1,292
DECOMPILED export names with an E2749 `osal_valloc_msg_wait` first stop.
The observer captured the original symbolic call stack and allocation
arguments without substituting a function, call or response. The results are
exactly two converging paths.

| Export names | Return address of the allocating call | Queue | Meaning established |
| ---: | --- | --- | --- |
| 1,180 | `libmpr.so+0x6cecb0` | `0x008f013a` | Common diagnostic logger at `0x6cec64`, rather than the API's request or application outcome. |
| 112 | `libbackup.so+0xf8c` | `0x003e014d` | Original libbackup dispatch at `0xf64` allocates a 0x40-byte message and packs the request words when allocation succeeds. The exact requested operation and its result remain per caller. |

The provider in the verified im.elf scope is the original
`libosal_uipc.so` (SHA-256 `b6ded35add9582413b401cf4db78ec2c9a201b632e78c2731d6bbb379249b3eb`).
[E2753](2753-libmpr-tail-branch-entry-witnesses.md) had
already bound that provider for 40 stops. All 40 then reached SVC in its
original code. E2747 identifies `/dev/uipc` ioctls for allocation
`0x8000000a`, send, wait, free and synchronous direct messages, plus the
original provider for the synchronous timer call used by the logger. The
identity-matched updater contains `osal_uipc.ko`
(`3743275bc964a2804b80cde4f589f60876b795fbeeccd3cbf2c18a0da2dc8567`),
`osal_ulogio.ko`
(`9645f7bfc8148a5fcf52829dd3161fcbf95c58b246691e5d24ec5e302237c074`),
and `utimer.ko`
(`10bf86d6b707dfaf5bc36b11cad2030d7f8e0fcc6603cddc4061c3b3dde29436`).
E0525 observes original log queue backpressure when its consumer is absent.
E6005 replays original `backup.ko` in a different av-cam workload.
The recorded frontend lifecycle then takes UPM/API locks, stages a process-local
FeaCore ring request, and reaches a handler with a function-specific input and
result. An authentic logger or Backup round trip can remove a shared first
stop. It cannot certify 1,292 exported API contracts on its own.

The existing guest allocator can reproduce the observed message header
geometry. Its synthetic kernel-queue responses are insufficient as an oracle
for these exports. A complete contract requires the real receiver or an
identity-matched independently verified device ABI, the called handler
behavior and its original normal and error paths. No UIPC rows were promoted.

## Reproduce

Run from the repository root with Python 3.15.2, Capstone 5.0.7 and Unicorn
2.1.4. The default database is the existing image-matched index at
`artifacts/analysis/libmpr-map/libmpr_map.sqlite`. If needed, build the index
with `tools.research.libmpr_indexer build <pinned libmpr.so> --out <new directory>`
and pass its database using `--db`.

```sh
py=/Users/teurus/projects/bionz-x-research/.venv/bin/python
"$py" -m tools.research.libmpr_export_contracts verify
"$py" -m tools.research.libmpr_export_contracts verify --reverse
"$py" -m tools.research.libmpr_export_contracts plan
"$py" -m unittest -q tests.test_elf_leaf_specs tests.test_thumb_leaf_contract tests.test_libmpr_phase0
```

The pinned [export contract ledger](../libmpr-map/export-contracts.jsonl) is
`2e17a171276ff4be2380703e5d0dd3f97f57d0918954275e3181c97aa0ecc186`
(SHA-256 of LF text). A replay verifies both linked image layouts, original
instruction and caller/stack memory receipts, and own-body halfword
ownership. The indexed lookup cases reverse their key traversal under
`--reverse`. The two invocations also reverse address and load-base order.
Both compare to the same pinned ledger. The full symbolic records are
regenerated in memory.

The plan reports a 72-name, 68-function delta before grading and a zero
delta against the proposed shard copies. It can write non-mutating
copies using `--preview-dir <new directory>`.

| Function shard | Export names | Function rows |
| --- | ---: | ---: |
| M1A | 20 | 17 |
| M1B | 1 | 1 |
| M1C | 2 | 1 |
| M2D | 1 | 1 |
| M2E | 3 | 3 |
| M2F | 7 | 7 |
| M9R | 38 | 38 |
| Total | 72 | 68 |

The unchanged full experimental ledger has SHA-256
`5404e880d1863d29c2ddc65f8b5c2728806960b9b3b2525726e335f3e9919385`.
The original OSAL census receipt has SHA-256
`a573d8235a024b5048ae7c86fff645a76f90a4ae19817eb298c3c5ed3c6dc4bf`.
Both are in the ignored local analysis directory
`artifacts/analysis/libmpr-goal80/exports`. The OSAL census is exploration
evidence and is outside the export promotion ledger.
