# E9829 - Original libmpr multimedia diagnostic output

2026-12-11. The ILCE-6400 2.00 updater `libmpr.so` emits 20 previously LOCATED M9R tags through original media manager selection, supplied record diagnostics, still and movie decoder writers, and information-column writers. The verified path either returns from its original entry or completes all original diagnostic calls in the stated caller range.

## Replay environment

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

E9802 supplies the original context and diagnostic ring constructors. Original literal and call witnesses are decoded on the pinned library and matched against E2742. The byte oracle is derived from supplied guest state, the original literals and the decoded numerical formatting rules. The replay compares both complete ring buffers, their index words, the original outputs and the supplied input or caller-frame guards. Each run has a 50,000-instruction bound. Unsupported imports, kernel helpers, invalid memory and instruction limits stop the run. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md), [E9825](9825-libmpr-request-and-storage-diagnostic-output.md).

## Media manager and record information

| Entry | Original output | Controls |
| --- | --- | --- |
| `0x784238` | Original `TBB` at `0x784268` selects `DISC`, `CTRL` and `MMGR_ACSR` for 1, 3 and 4. The original source instructions at `0x784270`, `0x784278` and `0x78427c` pass the matching pointer at `0x784282`. The writer combines it with three supplied strings and two numeric words. The positive cases emit 58, 58 and 63 bytes at both ring positions. | Original category 2 chooses its alternate literal. The original unsigned range check selects the fallback for categories 0 and 5. The stream-disabled and zero-handle cases reach no tag handoff and emit no bytes. The fixed numeric fixture uses hexadecimal `0x1234abcd` and decimal 4711. |
| `0x507200` | Original `0x507208` loads the `MREC` category. The returning writer calls `0x5071e2` and renders two decimal values loaded from the guarded input's `+4` and `+8` words. The `(41, 207)` case emits 71 bytes at normal and wrapped starts. `(9, 65535)` emits 72 bytes. | Argument 1 set to 1 takes the original skip branch and emits zero bytes. |
| `0x507834` | Original `0x50783e` supplies the exact combined `RETC` and `GPSLog` pointer, followed by its supplied decimal value. Normal and wrapping cases with value 309 emit 42 bytes. A present container with a missing nested child and value 17 emits 41 bytes. | The original optional recorder routes at `0x4ffc30`, `0x4ff804` and `0x4ff6fc` are guarded and unvisited in all three cases. This contract ends at the original return from logging with the optional route unavailable. |

## Decoder and stage writers

Nine original `BL` paths emit eight distinct decoder tags in four adjacent wrapper families. Seven other original `BL` paths emit `HDAVC`, `MOVW` or `Out` through the two hexadecimal formatter variants. Every replay starts at the original relocated literal load, executes its original argument setup and `BL`, proves the exact argument and link address at the real writer, and returns to `BL + 4` with the call site's saved registers and SP preserved. The bounded caller ranges begin after earlier resource acquisition and end before the original caller resumes its multimedia work.

| Original wrappers | Verified output |
| --- | --- |
| `0x3a7308`, `0x3c3df4`, `0x3c56c4`, `0x3c82f0` | Original calls to `0x39b408` write the particular wrapper's linked prefix followed by the actual tag literal. The observed outputs contain `EFFECT-IF`, `MOVIE-DECODER`, `PRE-LOAD-STILL-READER`, `STILL-CP-READER`, `STILL-DECODER`, `STILL-PLAY-ETC`, `STILL-READER` and `THUMBNAIL-READER`. |
| `0x6053b8`, `0x6053e0` | Original calls to `0x7cce48` and `0x7ccec4` print the exact source literal and the supplied eight-digit hexadecimal value `0x1234abcd`. `0x6053e0` also emits the original line ending. The two `HDAVC` and `MOVW` source literals and five `Out` source literals execute. |

The 16 source ranges run with an ordinary output position, a position two bytes before the end of the ring, and their original stream gate cleared. The disabled controls emit zero bytes. Three caller ranges also exercise original frame stores. `0x3c839c` writes the supplied `r3` word to `+4`, `0x3c849a` writes word 2 and a shifted byte to `+0` and `+4`, and `0x602266` clears its four supplied frame words. All surrounding bytes agree with the guard oracle.

## Information columns

- The original range `0x431676..0x4316ce` reads the four supplied counter words `(17, 29, 300, 421)` and performs its original calls to `0x42e798` at `0x431690`, `0x4316a2`, `0x4316b4` and `0x4316ca`. The literal loads at `0x431680` and `0x4316ae` carry `CURRENT` and `TOTAL`. The verifier checks the writer's exact decimal values, indentation and line-ending arguments. The ordinary and wrap cases emit 92 bytes. The replay stops before original cleanup at `0x4316ce`.
- The original range `0x42f826..0x42f86c` unfolds three `GetComEntryId` fields and prints `(17, 29, 18)`. The first value is supplied in the declared caller frame. The output value 18 comes from the original increment and writeback between calls. The original calls at `0x42f834`, `0x42f854` and `0x42f868` receive their exact literals and distinct values. The ordinary and wrap cases emit 159 bytes, and the slice ends before the separate original `0x42f2a8` call.

Clearing the relocated gate used by `0x42e798` still reaches all seven original writer calls across the two ranges, preserves the observed count writeback and emits zero ring bytes.

## Boundaries and grade preview

The tag paths for `EF`, `Main` and `Proxy` at original `0x59ae74` remain open. Their source region follows earlier calls at `0x59aeca` and `0x59aee4` that acquire and check media state. The original replay here covers the declared diagnostic paths and supplied state. Media acquisition, decoder creation and later recorder behavior are outside those paths. The original structured recorder lifecycle has its own evidence. [E9824](9824-libmpr-structured-recorder-sequences.md).

Both traversal orders reproduce 72 cases, with 18 media manager and record cases, 48 decoder cases and six information-column cases. Exact results agree with the separately retained prototypes. All 20 M9R tags advance from LOCATED to SPEC_READY, adding 0.22545 weighted percentage points with the unchanged 998-tag denominator. The plan reads shards and prints candidate moves.

```sh
python -m tools.research.libmpr_media_output_contracts verify
python -m tools.research.libmpr_media_output_contracts verify --reverse
python -m tools.research.libmpr_media_output_contracts plan
```

[The pinned output ledger](../libmpr-map/media-diagnostic-output-contracts.json) has SHA-256 `cfd132576954fedcb2f019b288bdc7693374441701623ce2ad2335c033eb3902`. It supplies the exact source rows and output digest metadata without firmware string bodies.
