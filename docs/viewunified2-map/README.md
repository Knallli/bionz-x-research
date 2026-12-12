# Tracked `viewUnified2.so` Mapping Shards

This directory holds the Git-tracked domain shards (`shards/V*.json`) and lightweight
`denominators.json` (IDs, counts, and metadata only—no proprietary firmware bytes)
for the ILCE-6400 `viewUnified2.so` deep-analysis effort.

- **Validate locally:** `python -m tools.research.viewunified2_dashboard --check --out docs/viewunified2-map`
- **Render SVG locally:** `python -m tools.research.render_viewunified2_status --write`
- **Automated Discord/SVG refresh:** `.github/workflows/update-viewunified2-discord-status.yml`
  validates shards, publishes `viewunified2-status.svg` to `status-assets`, and updates Discord
  on matching pushes to `main`, including shard and denominator changes.

**E9401 export counts.** The title reports 1,941 promotions and the domain
table sums to 1,882. Comparing the shards by symbol at `8b2ba3139` gives
1,947 previously unmapped exports and one further upgrade. Use the
[dashboard](viewunified2_progress.md) for current totals.
