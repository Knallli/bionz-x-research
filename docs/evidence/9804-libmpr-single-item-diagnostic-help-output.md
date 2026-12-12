# E9804 - Original single-item diagnostic help output

2026-12-11. The ILCE-6400 2.00 updater's original diagnostic dispatcher consumes a two-entry argument vector, looks up the requested name and emits its help field into an original ring. The replay verifies this input-to-output contract for the 88 E9801 tagged help records across 30 tables.

## Inputs and fixture

| Input | Identity |
| --- | --- |
| ILCE-6400 2.00 `libmpr.so` | 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E9801 descriptor ledger | SHA-256 `222f0f21be3234d5173828517cd1b024ec0d0453da0ee3dd6e65cc78a8135b38` |
| E9802 linked set | Base `0x02000000`, SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Tools | Python 3.15.2, Capstone 5.0.9, Unicorn 2.1.4 |

The fixture uses the original table and help pointers witnessed in E9801. The input vector holds the original option pointer from literal `0x7ca454`, one request name and a null terminator. The read position, write position and two ring buffers start in the E9802 constructed empty state. The original ring constructors supply their descriptors. Each call is bounded to 50,000 instructions. The replay stops at unsupported imports, kernel helpers, invalid memory or command-handler dispatch. There are zero serviced calls or substituted results in the admitted runs.

## Observed contract

1. Original entry `0x7ccd18` tail-transfers to `0x7ca370`. The two-argument option selects the lookup path at `0x7ca3ac`. At `0x7ca3b0` it calls the original lookup at `0x7ca34c` with `argv[1]` and the descriptor table.
2. The lookup walks 12-byte records with a name pointer at `+0`, a handler pointer at `+4` and a help pointer at `+8`. The original comparison at `0x725e7a` decides the match. On a hit, the replay verifies the exact descriptor address still in `r5` and the relocated help pointer in `r0` at return instruction `0x7ca362` and then lets the return execute.
3. The dispatcher sends the help pointer through original `0x1938ba` at `0x7ca3b8`. The output is the original help bytes between two CRLF sequences, emitted through `0x7cbf38` into the guest output ring. The dispatcher restores the callee-saved registers and SP and returns `1`. Every output byte and both ring descriptors' pointed-to index words are compared against the independent layout and byte oracle.

Each help row passes at ring start zero and at the final byte of the ring, exercising wraparound. One absent-name control per table takes the same single-item path, reaches no matching lookup return, leaves the help payload empty and writes the two CRLFs. All 176 positive runs and 30 missing-name controls return to the sentinel. The handler transfer at `0x7ca43e` is never reached. Other option modes and diagnostic command behavior remain open.

## Reproduce

```bash
python -m tools.research.knowledge_map query E9801
python -m tools.research.libmpr_help_output build --out artifacts/analysis/libmpr-goal80/help-output-first.jsonl
python -m tools.research.libmpr_help_output verify
python -m tools.research.libmpr_help_output apply
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

The [address and hash receipt ledger](../libmpr-map/diagnostic-help-output.jsonl) is pinned at SHA-256 `1fedc095349f67666128f4d63a1c60c750af37219375efa05506b146df9726f9`. All 88 scoped help uses reach `SPEC_READY`, moving weighted maturity from 71.43% to 71.96%. Reapplying moves zero rows.
