# E9650 - M9R diagnostic tag arguments in the ILCE-6400 updater

2026-12-11. The ILCE-6400 2.00 updater `libmpr.so` passes 371 distinct M9R tags to nine specific diagnostic consumers. Each grade covers the decoded use of that tag on one path. It leaves the tagged subsystem and runtime logging configuration open.

## Inputs and run

| Input | Identity |
| --- | --- |
| `nflasha15_unpacked/lib/libmpr.so` | 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`, extracted from `Update_ILCE6400V200.exe` (SHA-256 `ea460cbec5f8b62119630f0a653eeca4f4ffad887670e60c0fd9c0345e6b30a`) |
| E2742 `tag-xrefs.jsonl` | LF SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| Baseline | `b2f05303f8e47cf377480076286fa75de2b742a8` |
| Toolchain | Python 3.15.2, Capstone 5.0.9, Unicorn 2.1.4, pyelftools 0.33 |

```bash
python -m tools.research.knowledge_map query E2742
python -m tools.research.knowledge_map query E0886
python -m tools.research.libmpr_tag_consumers build --out artifacts/analysis/libmpr-goal60/diagnostic-tag-consumers.jsonl
python -m tools.research.libmpr_tag_consumers verify
python -m tools.research.libmpr_tag_consumers replay
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
python -m tools.research.render_libmpr_status --check
```

The tool checks the original tag suffix at the resolved address, rechecks the relocated literal `LDR` from the E2742 function entry, and propagates the exact pointer through unconditional register copies. It stops on branches, unsupported system instructions, a depleted register set, the first call, or the 48-byte limit. A `BL` qualifies only when it passes the pointer in the consumer's decoded argument register. This proves an explicit handoff on the verified load's fallthrough path, with successful instruction fetches and data accesses as preconditions. For example, `0x64ab54` loads the pointer `0xa945b5` from `0x64abc4` into `r0`, then `0x64ab56` calls `0x638324` with that register intact.

## Consumer decode

| Entry | Pointer | Original instruction behavior | Selected tags |
| --- | --- | --- | ---: |
| `0x1938ba` | `r0` | Sets `r1 = 1`, tail-calls `0x7cce48` at `0x1938c4`. | 65 |
| `0x339c3c` | `r0` | Saves `r0-r3`, checks the byte returned by `0x339880`, and reloads the first argument into `r1` at `0x339c50` for the formatter `0x3399cc`. The formatter copies it to `r4`, reads bytes at `0x339a6e`, and branches on the percent byte at `0x3399dc`. | 27 |
| `0x33fc0c` | `r0` | Saves `r0-r3`, checks the byte returned by `0x33f5ac`, and reloads the first argument into `r1` at `0x33fc20` for `0x33f9e4`. The formatter copies it to `r5`, reads bytes at `0x33fbe8`, and branches on the percent byte at `0x33f9fc`. | 27 |
| `0x34e80e` | `r0` | Normalizes nonzero `r1` to `1` under `IT NE`; tail-calls `0x7cce48` at `0x34e81c`. | 55 |
| `0x4ead1c` | `r0` | Normalizes nonzero `r1` to `1`; tail-calls `0x7cce48` at `0x4ead2a`. | 18 |
| `0x638324` | `r0` | Moves text to `r1`, loads the context pointer through the relocated literal at `0x638338` and slot `0xca67bc`, and tail-calls `0x7cb218` at `0x638332`. | 48 |
| `0x6cda8c` | `r0` | Moves text to `r1`, loads the context address `0xca6a10` from `0x6cda9c`, and tail-calls `0x7cb230`. That wrapper calls `0x7cb218` and then branches to the line-ending path `0x7cb0f4`. | 19 |
| `0x7cb218` | `r1` | Saves the text across a call to `0x7cb0c0`, which reads the context byte at `+8` at `0x7cb0c4`. Passes the saved pointer and byte as `r0` and `r1` to `0x7cce48` at `0x7cb22c`. | 38 |
| `0x7cce48` | `r0` | `CBZ r1` skips the string path and returns zero. The nonzero path tail-calls `0x7cbf38`, which walks a NUL-terminated string via `LDRB r4,[r5],#1` at `0x7cbf4e`. Its routing check at `0x7cbf54` selects either `0x7cbe90` or `putchar`. | 74 |

The [address ledger](../libmpr-map/diagnostic-tag-consumers.jsonl) records one verified handoff per tag with its enclosing entry, load, literal slot, string VA, call, consumer and argument register. The recorded IDs are the tags already in the shard. The ledger contains no firmware string bodies. Its SHA-256 is `b481bb657dfdc134f0027e0bcc63293ff1f35733fca8234a413885e8cddfdd37`.

## Replay and grading

The replay runs each wrapper with two different single-byte NUL-terminated test inputs and sets only the necessary diagnostic enable byte or context pointer. The observed sink register and pointer match in all 18 cases. Execution stops immediately after the first original byte load, before output; the replay supplies zero import responses or synthesized returns. An exploratory run through `0x874968` faulted in its diagnostic prefix path at `0x7ccfd2` with uninitialized state. That wrapper is outside the ledger. Runtime context construction, caller reachability on the camera, and later output are outside these results.

Only the 371 corresponding M9R tags move from `LOCATED` to `DECOMPILED`. This raises weighted dashboard maturity from 52.71% to 54.66%. The original fixed denominators, function counts, import grades, and backlog verdicts stay as recorded.
