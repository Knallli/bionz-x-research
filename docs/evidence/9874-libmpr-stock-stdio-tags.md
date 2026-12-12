# E9874 — Original media diagnostics through stock libc stdout

2026-12-11. The stock ILCE-6400 v2.00 updater `libmpr.so` is 12,740,352 bytes with SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. This replay uses the original E2749 linked image at `0x02000000`, its pinned libc and the E9826 helper template. The harness allocates a guarded guest buffer and calls the original libc `setvbuf` on its own `stdout` object. The three diagnostics use the existing original `printf`, `puts` and character-output functions. All seven cases compare the complete configured buffer, its guards and the file object's write cursor. The replays substituted zero calls. A service call would stop the replay.

| Tag | Original source ELF VA | Verified diagnostic scope |
| --- | --- | --- |
| `CS_Queue` | `0x2cd794` | Original dump entry `0x2cd74c` returns after reporting queue fields and each record as indexed hexadecimal bytes. Cases cover unequal read/write indices, equal empty indices and equal full indices with width zero. The source object and record array remain intact. |
| `UTIMER` | `0x51b2da` | Original entry `0x51b2b8` returns from the wrong-source path after recording the header, message pointer and exact 24-byte diagnostic dump. Both supplied headers differ from the original expected constant at `0x51b350`. The accepted-source path at `0x51b2fa` stays unvisited. |
| `MXFW_TEST` | `0x611aa2`, `0x611aac`, `0x611ab2`, `0x611abe`, `0x611af2` | The original test entry `0x611a9c` prints its headings, error constants, status constants and the next-stage heading in 17 original literal-load steps. The replay stops at `0x611b1e` before the first status operation. |

Source tuples agree with the original Thumb loads, their relocations and the E2742 verified references. Fixtures supply queue records, diagnostic message bytes and the output buffer. The original guest `FILE` tracks all output. Draining the stream to a device, the accepted timer callback and filesystem test operations remain open. The [compact ledger](../libmpr-map/stdio-tag-contracts.jsonl) stores addresses, lengths and digests, with SHA-256 `3a8caf30f0d26b449c63e9793507bcbf84eabd6c6cd6d82c5879809ef645c878`. Both traversal orders reproduced all seven cases with Unicorn 2.1.4 and Capstone 5.0.9.

```sh
python -m tools.research.knowledge_map query libmpr.tag-strings
python -m tools.research.libmpr_stdio_tag_contracts verify
python -m tools.research.libmpr_stdio_tag_contracts verify --reverse
```
