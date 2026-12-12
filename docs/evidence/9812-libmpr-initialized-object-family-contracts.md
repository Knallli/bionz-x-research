# E9812 - Original MXF converter and command-monitor object contracts

2026-12-11. The ILCE-6400 updater 2.00 `libmpr.so` image under test is 12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The verification uses Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4. The SQLite map carries the same image identity. E2741's hash-checked linked provider set reproduces at library bases `0x02000000` and `0x06000000`, with digests `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` and `84b5eb48b995c2f3e327e90a67ecb3f782b0097540d06d9431634036d0da474c`.

## Original runtime state

- E9802's bounded diagnostic ring uses original constructor `0x007ccf68` for both descriptors in declared guest memory. The test probes both ring gates and places output near the end of the ring on alternating cases. It compares all ring bytes, both cursor pairs and the untouched sibling ring. The ring is a caller-owned fixture and no IPC logging consumer is required by these paths.
- The MXF context is constructed by `0x008add98`, which calls the base constructor at `0x007cb0a4` and replaces the vptr at `0x008adda6` with `0x00b45038`. The original factory at `0x008ae148` publishes that class at `0x00cf1084` in store `0x008ae168`, with its tag operand `0x00b4506b` and gate 0 on the allocation path. The probe uses caller-owned storage and the corresponding result pointer in that one slot, keeping allocation and process startup outside this contract. The original constructor runs separately at each gate value.
- The complete original `.init_array` entry `0x00894778` returns and writes the monitor state through `0x008748c8`. The pointer at `.init_array` VA `0x00c083b0` is checked against the exact entry. The witnessed monitor object at `0x00cef49c` has vptr `0x00b2e070`, tag operand `0x00b3c05b` and gate 1. Its copied state comes from its original stores, and the original `0x007cb0b8` field setter switches the gate for repeated controls.
- The allocator-independent NPTL table installer `libc.so.6+0xaac68` returns and copies all `0xd4` bytes from `libpthread.so.0+0x17e1c` to `libc.so.6+0xf9298`. It sets the activation word at `libc.so.6+0xf9294` to 1. The source and arguments come from the original caller around `libpthread.so.0+0x410c`. E9804's original stock-kernel high-vector template is loaded from SHA-256 `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707`; the template digest is `f9e6a6128970c915c1b372dbeb16ebed77e032b9be042e21f1540c466d5f4297`. Only its original barrier and compare/exchange bodies are admitted. The legacy hand-built helper encodings never execute.
- Cold and warm `_IO_flush_all` controls on empty original stream buffers both return 0. The warm control calls `libc+0x5698a` -> `libpthread+0xa98c` and `libc+0x56966` -> `libpthread+0xa9f0` once each, in order. The cold control reaches neither indirect call. All these returned values and stores are produced by original code.

## Evidence and bounds

| Cohort | Distinct export names and rows | Positive cases per load base |
| --- | ---: | ---: |
| `mxfIfo_CommonSequence` typed metadata | 17 | 1,398 |
| `MprIfMcmd` diagnostic monitor and local configuration | 13 | 288 |
| Total | 30 | 1,686 |

Every case must return within 50,000 original instructions and preserve SP and r4–r11. The verifier compares typed fields and exact original ring output against an independent oracle. Observed instruction starts must match the bounded recursive Capstone decode of the whole callable extent in each gate mode. Inputs select all entries of the bounded TBB tables and exercise their default and boundary cases. At each base, 60 extra controls rerun one valid input per export and gate against a deliberately incorrect ring oracle, which must reject each result. A development run that stopped at the original memory barrier before the stock template was installed is preserved as `record-stopped-at-kuser.log` in the local staging directory.

MXF outputs include 32-bit type, format, codec and aspect values, one-byte flags, a pair of 16-bit pixel dimensions, and configured quality overrides for frame rate and frame size. The multi-input vectors include both content/color overloads and all rec-quality override branches. Guard bytes around the externally supplied field buffers remain unchanged. Monitor controls cover exhaustive enum table selects and defaults, case-insensitive diagnostic flags, decimal width/height/path-length prefixes, a hexadecimal handle parser and its empty-token sentinel, and two version/memory-print entries. The command settings are guest memory writes. Under the disabled monitor, its gate suppresses output from the gated entries; the unconditional memory diagnostic still emits its fixed record.

The 30 ELF symbols have unique addresses and exact indexed function sizes. Each contains no other index start, and no earlier export extent crosses into one. Of those, 13 are M1B, 1 is M2D, and 16 are M2E. The 30 exports and corresponding function rows advance from DECOMPILED to SPEC_READY, adding 0.08905078 weighted percentage points. The M1B update applies the exact 13-row delta to its historical aggregate.

The verified calls stay within the declared process and diagnostic-ring fixture and return without syscall, device or allocator service. The monitor initializer is a single returning `.init_array` entry. The NPTL control executes the original table-copy routine and its warm callbacks with an empty TLS/cleanup area. Full process startup, the MMgr/media factory and physical behavior remain open. The 218 export addresses sharing the cold scanner's first indirect-call site are a separate cohort measured by static scanning. The present ledger grades 30 verified export contracts.

## Reproduce

From the repository root with the E9812 verifier installed, use the existing pinned local input tree and index.

```bash
python -m tools.research.libmpr_object_family_contracts verify
python -m tools.research.libmpr_object_family_contracts verify --reverse-bases
python -m unittest tests.test_libmpr_object_replay tests.test_elf_linked_specs tests.test_libmpr_phase0 -q
```

The [original object family ledger](../libmpr-map/object-family-contracts.jsonl) has SHA-256 `41533259494dcfcb56d62cfca2ac465ba388b7b8a497a8518b0c1689235006ea`. Both execution orders reproduced these exact bytes and all 24 focused tests passed. The verifier rejected an edited row count by the ledger hash check, before execution. The ledger contains image-relative addresses, export names, counts and normalized body/result hashes. Diagnostic bytes are computed locally using the pinned image and never emitted. Unsupported helpers, unknown imports, supervisor calls, memory faults, and limit exits fail the experiment.
