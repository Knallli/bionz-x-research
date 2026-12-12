---
name: cpmap-slice-run
description: End-to-end run of one ILCE-6700 CP static census slice (cpapp-b.bin) - query the map first, take one small slice of one domain shard through cpmap_indexer slice/merge, verify it independently, and ship only the shard, SVG and evidence changes. Use when asked to research or promote items of docs/a6700-cp/cp-map/shards/.
---

# CP census slice run

Repository-authored workflow skill for the ILCE-6700 CP mass research
(`docs/A6700_CP_RESEARCH_MAP.md`, `docs/a6700-cp/cp-map/`). Counterpart of
[`avcam-slice-run`](../avcam-slice-run/SKILL.md). The CP image is
`artifacts/a6700-boot/cp-fw/cpapp-b.bin` (git-ignored, SHA-256 `61b7fe5c...3559`); never commit it, any
firmware byte, string text or disassembly listing.

## Rules

- **Static only.** No emulator run, no camera or USB access, no Ghidra server stop or restart. Ghidra MCP reads
  (`ghidra-cp`) are allowed. A co-sim stop or gdb-perturbed run never promotes an item; a claim that execution
  stops at a point needs one observer-free run (`tools.research.a6700_run`, E9211) and is not made here.
- **Map first.** Run `python -m tools.research.knowledge_map query <address|symbol|E-id|term>`, read the matching
  `docs/map/` page, then the hub's "For development agents" and "Resume here" sections. Never act on a claim the map
  marks retracted or refuted.
- **Mine existing data before any new run** (owner rule: as few emulator runs as possible).
- English only. Cite evidence ids, never paste proprietary data.

## Procedure

1. **Query before reading evidence:**

   ```sh
   python -m tools.research.cpmap_query <cp-address | page:0xF42A0000 | intid:0xA0 | task:0xE5 | fn:0x00BC7524 | domain id>
   ```

   Each answer prints the item state and the verifier mark (`PASS` / `FAIL` / `unverified`). Rely on `PASS`.

2. **Pick one small slice of one domain shard** (3-40 items of one metric; P0/P1 first, see
   `docs/a6700-cp/cp-map/sim-priority.json`):

   ```sh
   python -m tools.research.cpmap_indexer slice --domain VPH --state UNMAPPED,LOCATED --metric registers --limit 40
   ```

3. **Research the slice** with the `ghidra-cp` MCP server and `tools.research.a6700_disasm` (read-only). Write a
   worker file (`cpmap-worker-v1`, format in `docs/a6700-cp/cp-map/README.md`) with exact addresses, evidence ids and a
   short note. `DECODED` needs evidence beyond the tool (`E####`, `disasm:0x...`, `ghidra:0x...`); `CONTRACT` also needs
   `model_contract`; `needs-runtime` needs a complete `probe`.

4. **Merge, then verify independently** (a different worker or verifier run; only `--verifier` can set the mark):

   ```sh
   python -m tools.research.cpmap_indexer merge worker-VPH-1.json --dry-run
   python -m tools.research.cpmap_indexer merge worker-VPH-1.json
   python -m tools.research.cpmap_indexer merge verifier-VPH-1.json --verifier
   ```

   Never edit another worker's shard by hand or change `denominators.json` outside a recorded audit round.

5. **Verify everything passes:**

   ```sh
   python -m tools.research.cpmap_dashboard --check --out docs/a6700-cp/cp-map
   python -m tools.research.render_cpmap_status --write
   python -m tools.research.render_cpmap_status --check
   python -m unittest tests.test_cpmap_status_svg -q
   python -m tools.research.knowledge_map build
   python -m tools.research.knowledge_map check
   python -m tools.research.ci_check --summary
   ```

6. **Record and ship.** Use an available evidence ID under `docs/evidence/`. Record input identities,
   commands, [O]/[I]/[U] labels, failures and the next boundary. Add static census claims to
   `docs/map/sources/a6700-cp.toml` and QEMU execution claims to `docs/map/sources/qemu-a6700.toml`.
   Update the hub and rerun the map build and check. Report the slice, verifier result and new
   percentage in the PR. Changes to files shared with other projects
   (`README.md`, `docs/INDEX.md`, `.github/workflows/`, `AGENTS.md`) go in a separate pull request.
