# E9863 - Original synchronous callback registration and clear

2026-12-11. The original ILCE-6400 v2.00 `libmpr.so` reproduces 520 guarded registration and clear cases at each linked layout. All eight returning bodies use original application instructions and the stock logger, timer and recorder listener. Five exact M1B export/function pairs and three complete M9R functions have new returning proof.

The 12,740,352-byte updater image is SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Linked `libmpr.so` bases are `0x10600000` and `0x14600000`. The verifier uses the E9854 monitor and typed binary-record fixtures with both recorder-gate values. It compares all four native registration cells, the full protected receiver and argument memory, exact output data, actual return status and all feasible original instructions. [E9809](9809-libmpr-original-logger-contract.md), [E9824](9824-libmpr-structured-recorder-sequences.md), [E9854](9854-libmpr-original-logger-application-contracts.md).

| Application entry | Complete original observations |
| --- | --- |
| MprIfMcmd `0x8949a8` and `0x89496c` | Original command-table cells `0xb3db8c` and `0xb3db98` relocate to these Thumb entries. Exact original token operands select the supplied registration type. An unavailable MprIf instance reaches the original diagnostic. The monitor handlers return 1, and render the original API status when applicable. |
| MprIf `0x8a1494` and `0x89d400` | Original inline registration and clear dispatch through FeaIf and return the actual provider status. The binary records encode entry and completion status from the same call. |
| FeaIf `0x54b7ec` and `0x54b850` | The setter admits selectors 0 and 3, uses original callback `0x51e349` and obtains its context from FeaIf `+4`. Other selectors return 5. The clear veneer calls the original MprLib clear provider. |
| MprLib `0x87d340` and `0x87d404` | The setter returns 5 if either supplied pointer is zero. It returns 10 when both previous pointers are present. Otherwise it writes the supplied selector, callback and context and installs original dispatcher `0x87fe7d`. Clear restores selector 4 and zeros all three pointers. |

The four cells are `0xc2bb68` for selector, `0xceeff8` for callback, `0xceeff0` for context, and `0xc9e8cc` for the worker dispatcher. The dispatcher cell is written by the original small stores at `0x359490` and `0x3594a0`. The clear provider returns zero on every original path, so the MprIfMcmd clear handler cannot take its conditional error display at `0x894992` and `0x894994`. Both original provider return values and the conditional guard were checked before excluding these two instructions from coverage.

The M1B grade set is `0x54b7ec`, `0x89496c`, `0x8949a8`, `0x89d400` and `0x8a1494`. The M9R grade origins are `bounded-pcode-M9R-02.jsonl` for `0x54b850` and `bounded-pcode-entry-chains.jsonl` for `0x87d340` and `0x87d404`. The original internal veneers `0x8803b4` and `0x8803c0` execute as part of the proof. The grade ledger identifies eight eligible indexed function starts.

The original asynchronous recorder path uses `0x87fe7c` to translate commands `0x1016` and `0x1017`, and `0x51b468` to complete the selected FeaCore reply. The stock recording route publishes the FeaIf consumer `0x553888`, which reaches `EventSwitcher::CallbackPoint` at `libmprctrl.so` `0x21672`. Its subscriber match uses the API word and an optional caller identity. E9866 observed a stock PreRecStart outward callback return with zero matching subscribers. That asynchronous behavior is distinct from the original returning registration/clear commands here and from the initialized synchronous media queries. [E9866](9866-libmpr-stock-feacore-outward-callback.md), [E9873](9873-libmpr-original-synchronous-media-queries.md).

```sh
python -m tools.research.libmpr_sync_registration verify
python -m tools.research.libmpr_sync_registration verify --reverse
```

The [pinned verifier ledger](../libmpr-map/sync-registration-contracts.jsonl) records exact function extents, command cells, grade origin ledgers and body/result hashes. Its SHA-256 is `5960efd233c7508be4cae3bd7a6b98a78b42f677db6e28f1880d5a48968a96a3`. Replay used Unicorn 2.1.4, Capstone 5.0.7 and pyelftools 0.33.
