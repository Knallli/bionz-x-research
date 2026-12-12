# E9825 - Original libmpr request and storage diagnostic output

2026-12-11. The ILCE-6400 2.00 updater `libmpr.so` emits twelve previously LOCATED M9R tags through original request-state diagnostics, original filename usage and invalid-argument diagnostics, and one table-driven storage information formatter. The replay verifies each complete returning path for its declared inputs. It uses the original linked providers and the existing diagnostic ring contract.

## Replay environment

| Input | Identity |
| --- | --- |
| `libmpr.so`, 12,740,352 bytes | SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| E2742 cross-reference ledger | SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5` |
| E2749 linked set, target base `0x02000000` | SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71` |
| Tools | Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 |

E9802 supplies the original context and ring constructors. Every original literal witness agrees with the linked relocation and E2742 source instruction. The byte oracle derives exact output from the decoded literals, documented fixtures, and original decimal and hexadecimal field rules. Each replay checks the original tag handoff, the complete diagnostic ring, the neighboring ring, both index pairs and caller memory guards where applicable. Execution returns with its AAPCS-preserved frame. The bounds are 50,000 instructions for the category, function and filename calls and up to 200,000 for the request setters and storage information. Unsupported imports, kernel helpers, invalid memory and instruction limits stop the run. [E2742](2742-libmpr-libobj-tag-string-xrefs.md), [E2749](2749-libmpr-libobj-linked-export-replay.md), [E9802](9802-libmpr-m9r-diagnostic-tag-output-contracts.md).

## Request diagnostics

The original relocated literal at `0x5f0238` points to the four-word context table at `0xca59c0`. Four other original wrappers resolve the same table. The image begins with all four words zero. The fixture supplies the originally constructed ring context at indices 0, 2 and 3. The original routines still choose the index and read the context's own stream gate. The supplied old and new values are 17 and 146.

| Scoped use | Original entry and behavior |
| --- | --- |
| `WRU_REQ`, `State` | `0x5e8d64` compares input with object word `+0x6c`, updates on change, and tail-branches to `0x5e8d20`. The tag reaches the original writer helper at call `0x5e8d34`. The guarded object and 43 exact output bytes agree on both positive offsets. |
| `RAT_REQ`, `State` | `0x5e8dc0` performs the matching operation at object word `+0x88`, then tail-branches to `0x5e8d7c`. The observed tag handoff is at `0x5e8d90`, with 43 exact output bytes. |
| `PSEUDO_LAST`, `State` | The direct original formatter `0x5e8ddc` receives old and new values and uses call `0x5e8df0` to pass the linked label. It returns after 47 exact output bytes. The separately located setter caller `0x5e8f0a` subsequently calls `0x5e8e9c`, which begins a separate event route. |
| `WRU`, `RAT` | `0x5f0084` reaches the original table branch at `0x5f0004`. Values 1 and 2 select the exact labels at `0x5f0010` and `0x5f0014`, followed by the second enum formatter `0x5f003c`. Each positive output is 15 bytes. Values 0, 3 and `0xffffffff` select other literals and emit none of these two tags. |
| `Function` | `0x5f0cc0` selects context 3, passes the original label at `0x5f0cea` and appends the constructed guest label. The normal route prints 43 bytes. Its distinct optional numeric value 59 adds the original error field for 47 bytes. |

The unchanged-state controls skip the original writers and preserve both guarded objects. The stream-disabled changed-state setters still update their exact object fields and emit zero bytes. The output-disabled enum and function controls also emit zero bytes. The two request cases that change object state only update the supplied guest object. The PSEUDO row verifies the complete formatter with supplied values and leaves the separate setter event path open.

## Filename usage and original validation

- Original command `0x881bcc` sends the literal containing `currentname` and `newname` to `0x8814a4` at `0x881bd6`. With two input argument slots, the path returns 0 after emitting 49 bytes. With three slots, one of the two supplied filename pointers is null. Original `0x880db8` returns status 5 before `0x880b74`. The original error writer `0x8816bc` handles the status and the command returns 0 after 72 bytes. Both null positions were verified separately.
- Original command `0x881900` passes the literal containing `pathname` at `0x88190a`. The one-slot usage path emits 31 bytes. With two slots and a null filename pointer, original validator `0x880cb0` returns status 5, and the original diagnostic path emits 54 bytes. Both return 0.

The original writer receives the exact tag-bearing argument and Thumb return address. The guarded guest argument vectors use the existing constructed label string for nonnull entries. The replay observes entry to the two original validation routines and stops on any visit to the shared storage lookup at `0x880b74`. That lookup is unvisited in all seven cases. These are usage and argument-rejection contracts. Valid file operations remain open.

## Storage information modes

Original `0x3ac804` receives twelve guarded little-endian words in `r1`. The fixture is `(1, 2, 0x1234abcd, 1, 17, 256, mode, 11, 12, 13, 14, 15)`. Original `0x71cf68` renders the original nested media and configuration fields. `0x3ac81e` selects `0.READ_ONLY` when word `+0x18` is zero. `0x3ac822` selects `1.READ_WRITE` for 1 and `0xffffffff`. The exact selected pointer reaches `0x3ac824` and then the original writer. The positive cases emit 404 or 405 bytes, with both ordinary and wrapping positions for the ordinary mode values. The control clears the shared original byte at `0xc9f1ac`, still reaches the exact selected literal handoff, and emits zero ring bytes.

## Boundaries and grade preview

`ThreadPlot` reaches its label only after an original file-control failure at `0x8e864c`. `ThreadProt` reaches its label only after an original open failure at `0x8e86bc`. Those two tags are outside this stock diagnostic-ring cohort. The earlier `17` table copy admission remains unsupported because the exact tag is beyond the copied range. [E9817](9817-libmpr-selector-and-copied-usage-contracts.md).

Both traversal orders reproduced all 36 exact cases, including 23 request cases, seven filename cases and six storage-mode cases. Output digests match independent prototype receipts. The twelve M9R tag uses advance from LOCATED to SPEC_READY, adding 0.13527 weighted percentage points with the 998-tag denominator. The plan reads shards and prints candidate moves.

```sh
python -m tools.research.libmpr_request_storage_contracts verify
python -m tools.research.libmpr_request_storage_contracts verify --reverse
python -m tools.research.libmpr_request_storage_contracts plan
```

[The pinned output ledger](../libmpr-map/request-storage-output-contracts.json) has SHA-256 `f328a33125e7217508e94b014e44c70412396d71276a8d27331ac9ddf18f2566` and records addresses, control inputs, lengths and digests without firmware string bodies.
