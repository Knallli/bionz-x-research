# E9801 - M9R diagnostic help descriptor tag lookups

2026-12-11. The ILCE-6400 2.00 updater `libmpr.so` (12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`) uses 88 previously `LOCATED` M9R tokens in the help field of fixed diagnostic descriptors. These are option or help-text tokens within the existing tag inventory. The original read-only lookup returns the exact relocated string pointer for each tested name. The experiment excludes the dispatch path and does not execute any command handler.

## Descriptor and lookup

[E2756](2756-libmpr-libobj-tag-strings-in-code-loaded-tables.md) supplies the pinned descriptor layouts and literal sites. This pass rechecks the layouts against the ELF, verifies that each of 30 descriptor-table addresses reaches `r0` at `BL` or a direct tail branch to `0x7ccd18`, and checks the `+8` string slot against the original tag suffix. For example, the table at `0xc1ebd4` is loaded at `0x49e864` and passed at `0x49e86e`. None of its text bodies are retained here.

| Address | Observed behavior in original Thumb code |
| --- | --- |
| `0x7ccd18` / `0x7ccd20` | Descriptor dispatcher entry and tail transfer to `0x7ca370`. |
| `0x7ca3ac` / `0x7ca3b0` | The single-item help path loads a requested name from `[argv + 4]` and calls the read-only lookup with that name and the table pointer. |
| `0x7ca34c` | Takes the name pointer in `r0` and the table in `r1`. Walks 12-byte descriptors, compares their name at `+0` via `0x725e7a`, and stops at a null name. |
| `0x7ca360` | On a match, loads the help pointer at descriptor `+8`. The tested row VA is still in `r5` at the return instruction `0x7ca362`. |
| `0x7ca36c` | Returns zero when lookup reaches a null name with no match. |

For each selected record, Unicorn runs original code from `0x7ca34c` with the record's existing name VA. The hook at `0x7ca362` checks both the exact matched descriptor address in `r5` and its string pointer in `r0`. A second test per table uses an invalid name containing a single nonprintable byte and verifies a normal zero return with no matching-path stop. The descriptor verification permits printable names only, so the invalid byte cannot identify an existing table row. All 88 positive lookups and 30 missing-name controls pass with no served imports or synthesized results.

## Verify and grade

```bash
python -m tools.research.knowledge_map query E2756
python -m tools.research.libmpr_help_tags build --out artifacts/analysis/libmpr-goal60/diagnostic-help-tags.jsonl
python -m tools.research.libmpr_help_tags verify
python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map
```

[The ledger](../libmpr-map/diagnostic-help-tags.jsonl) is SHA-256 `222f0f21be3234d5173828517cd1b024ec0d0453da0ee3dd6e65cc78a8135b38`. It records the already indexed tag, table and descriptor locations, help pointer, load site and dispatch transfer. The 88 rows move to `DECOMPILED` for this proved use. The weighted dashboard rises from 59.61% to 60.07% with the same denominators. None of these grades establishes the behavior of a diagnostic command.
