# Claim discipline for backlog outcomes

[`docs/evidence/`](../evidence/) records what was observed. [`docs/map/`](README.md) records
what is known about a binary. [`docs/mass_research_backlog.md`](../mass_research_backlog.md)
lists the Tier 1 unlocks still outstanding. None of those three is a delivery claim. Delivery
is a fourth, smaller thing: [`coverage.toml`](coverage.toml), read and enforced by
[`tools/research/claim_coverage.py`](../../tools/research/claim_coverage.py).

## The rule

An outcome counts as delivered only when all three hold:

1. `docs/map/coverage.toml` carries the outcome's row with `verdict = "delivered"`.
2. That row cites at least one evidence record under `docs/evidence/` that states the outcome
   was reached (a resolving `E0815` or `E0815:slug` id).
3. That row cites at least one claim or frontier id that resolves in
   `docs/map/sources/<area>.toml`, and quotes no remaining gap.

The map's own vocabulary is not delivery. "Mapped", "covered" and "spot-checked" say what is
known about a binary; they do not say a backlog unlock was reached. A claim may be
`verified-offline` while the row stays `untouched`. Coverage percentages describe how much of
an inventory the map summarises and never set an outcome's status.

## Run notes

A run note ([`docs/a6700-cp/RUN_NOTES.md`](../a6700-cp/RUN_NOTES.md)) records a run that only
narrows an open question. It is not an evidence record: it has no `E` number, lives outside
`docs/evidence/`, and cannot back a claim of any status, a frontier state or a coverage row.
A conclusion drawn from a run note becomes citable only through a full evidence record that
names the note's receipt.

## Reporting

- Every status report or handoff that mentions a backlog outcome gives its ledger verdict and
  its gap, not a percentage of shards.
- Untouched outcomes stay untouched until an evidence record says otherwise. A neighbouring
  area improving does not move a row.
- A partial row names its gap in one sentence: what is missing.
- A delivered row has an empty gap. A leftover "but ..." means the row is partial.

Distribution at the time of writing: delivered=0, partial=6, untouched=8, blocked=0 (14
outcomes). The checker's own summary line is the source of these numbers; quote it, do not
recount by hand.

## Adding or changing a row

Rows are fixed to `U-01`..`U-14`, in section 2.1 backlog order; the checker rejects added,
missing or reordered ids. To change a row:

1. Record the observation in a new `docs/evidence/NNNN-*.md`, and update the area source and
   run `build` if that changes a claim.
2. Edit the row's `verdict`, `evidence`, `claims`, `frontiers` and `gap`. Cite only ids the
   checker can resolve.
3. Update `[summary]`; R9 recomputes the counts and fails on a mismatch.
4. Run `python3 -m tools.research.claim_coverage --check` and keep the output with the change.

What the checker rejects:

| Rule | Rejects |
| --- | --- |
| R1 | wrong schema, missing keys or wrong types, ids other than `U-01`..`U-14` in order, `map_area` that is not a `[meta] area` |
| R2 | a scope label absent from the section 2.1 table, a row in an area outside `scope` |
| R3 | a `backlog_phrase` that is not verbatim in the backlog file (whitespace-normalised), a scope area with no row |
| R4 | a verdict outside `delivered`, `partial`, `untouched`, `blocked` |
| R5 | a delivered row with no resolving evidence, no resolving claim/frontier, or a non-empty gap |
| R6 | a partial row with no resolving evidence or an empty gap |
| R7 | an untouched or blocked row with an empty gap |
| R8 | a claim or frontier id that does not resolve in the row's own `map_area` |
| R9 | a `[summary]` count that differs from the rows (including a prose "eight delivered") |

Any evidence id that does not resolve to a `docs/evidence/<number>-*.md` file also fails.

## Worked example

Suppose a new record, say `E0901`, demonstrates the tkhd width/height store at clip close,
closing the U-13 gap. The change is the row plus the summary:

```toml
[[outcome]]
id = "U-13"
verdict = "delivered"
evidence = ["E0795:a6400-libmpr", "E0803", "E0813:a6400", "E0814", "E0901"]
claims = ["MPR11", "MPR12", "MPR17"]
frontiers = ["F02"]
gap = ""
```

with `[summary] delivered = 1`, `partial = 5`. The checker rejects the tempting shortcuts:

- `verdict = "delivered"` while the old gap text remains:
  `FAIL U-13: R5: delivered requires an empty gap`.
- citing a claim from another area:
  `FAIL U-13: R8: claim id VCD01 does not resolve in area libmpr`.
- forgetting the summary: `FAIL -: R9: summary.delivered=0 but rows compute 1`.

A claim in an area page, a spot check, or a shard percentage never becomes a delivery without
that row.
