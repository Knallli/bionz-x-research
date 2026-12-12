# Tracked `libObj.so` Mapping Shards

This directory holds the Git-tracked domain shards (`shards/O*.json`) and lightweight
`denominators.json` (IDs, counts, and metadata only—no proprietary firmware bytes)
for the ILCE-6400 `libObj.so` deep-analysis effort.

- **Validate locally:** `python -m tools.research.libobj_dashboard --check --out docs/libobj-map`
- **Render SVG locally:** `python -m tools.research.render_libobj_status --write`
- **Automated Discord/SVG refresh:** `.github/workflows/update-libobj-discord-status.yml`
  validates shards, publishes `libobj-status.svg` to `status-assets`, and updates Discord
  on matching pushes to `main`, including shard and denominator changes.

**E8590 address convention.** The eight command-table row addresses are
file offsets. In the packaged library the corresponding ELF VAs are
`0x8000` higher. For example, the `SndCnvInfo` row at file offset
`0x01353584` maps to VA `0x0135b584`.
