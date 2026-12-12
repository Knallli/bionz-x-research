---
name: avcam-slice-run
description: End-to-end run of one av-cam.bin research slice — unpack the local Sony a6400 v2.00 installer, build the avcam map, reverse one small unmapped shard slice, update only that shard JSON, and ship it as a PR. Use when asked to pick and map an unmapped av-cam slice from docs/avcam-map/shards/.
---

# av-cam slice run

Keep Sony's a6400 2.00 updater (00016147) local. Set the installer path from the repository root.

```sh
mkdir -p firmware
installer="$PWD/firmware/Update_ILCE6400V200.exe"
```

If the file is missing, re-download it:

```sh
curl -fL -o "$installer" \
  "https://di.update.sony.net/IMT/Update_ILCE6400V200.exe"
```

## Procedure

1. Read `AGENTS.MD`, `docs/map/README.md` and `docs/AVCAM_RESEARCH_MAP.md`.
   Run `python3 -m tools.research.knowledge_map query <term>` before reading evidence.
   Keep the work in English and never commit firmware or local artifacts.

2. **Unpack the installer.** The unpacker takes exactly one positional
   argument (the installer path, or nothing — then it auto-detects a
   `.exe`/`.dat`/`.dmg` under `firmware/`); there is no `--out` flag. It needs
   the `fwtool.py` checkout at `fwtool.py/fwtool.py` (see `docs/TOOLCHAIN.md`)
   and `project_paths` on `PYTHONPATH`. Unpack locally under `firmware/` to
   extract `av-cam.bin`:

   ```sh
   sha256sum "$installer"
   PYTHONPATH=. python3 -m tools.research.unpack_firmware "$installer"
   ```

   Output lands in `firmware/extracted_Update_ILCE6400V200/` (derived from the
   installer filename); `av-cam.bin` is expected at
   `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha3_unpacked/av-cam.bin`
   per the path convention used across `tools/research/` (confirm with
   `find firmware/ -name av-cam.bin` before indexing). Check its SHA-256 against the updater image in `docs/AVCAM_RESEARCH_MAP.md`. Stop on a mismatch.

3. **Build the index:**

   ```sh
   PYTHONPATH=. python3 -m tools.research.avcam_indexer build <path-to-av-cam.bin> --out artifacts/analysis/avcam-map
   ```

4. **Pick one small unmapped slice** from a **single shard** in
   `docs/avcam-map/shards/` (e.g. 3–10 UNMAPPED commands, tags, MMIO pages, or
   ABI items). Reverse-engineer that slice with disassembly/Ghidra/xrefs.
   Note exact addresses and the `av-cam.bin` SHA-256. Update **only** those
   items in that shard JSON; keep `docs/avcam-map/denominators.json` untouched.

5. **Verify everything passes:**

   ```sh
   PYTHONPATH=. python3 -m tools.research.avcam_dashboard --check --out docs/avcam-map
   PYTHONPATH=. python3 -m tools.research.render_avcam_status --write
   PYTHONPATH=. python3 -m unittest tests.test_avcam_status_svg -q
   PYTHONPATH=. python3 -m tools.research.ci_check --summary
   ```

6. **Ship it.** For an authorized PR, use the research repository (`AlphaPrism-dev/prism-research`)
   and summarize the mapped items and their verification.
