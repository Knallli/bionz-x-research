# Tracked `libmpr.so` Mapping Shards

This directory holds the Git-tracked domain shards (`shards/M*.json`) and lightweight
`denominators.json` (IDs, counts, and metadata only—no proprietary firmware bytes)
for the ILCE-6400 `libmpr.so` deep-analysis effort.

- **Validate locally:** `python -m tools.research.libmpr_dashboard --check --out docs/libmpr-map`
- **Render SVG locally:** `python -m tools.research.render_libmpr_status --write`
- **Automated Discord/SVG refresh:** `.github/workflows/update-libmpr-discord-status.yml`
  validates shards, publishes `libmpr-status.svg` to `status-assets`, and updates Discord
  on matching pushes to `main`, including shard and denominator changes.

**Replaying E9850.** Use the map from `7772c5761` for the recorded 28 exports
and 7,814 cases per layout. With the later E2928 FlashLib grades, the verifier
rejects the prior state at `0x34b38c`. Keep the current grades intact.

**E9632 address convention.** The handler word `0x25b755` is at file offset
`0xc12fe8`, corresponding to ELF VA `0xc1afe8` in the packaged library.
