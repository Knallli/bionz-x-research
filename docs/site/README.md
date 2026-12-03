# GitHub Pages Contributor Portal

Source templates and curated contributor metadata for the project's two-page static GitHub Pages portal.

## Pages & Architecture

- `index.html`: landing page (<= 350 visible words) written for photographers first and developers second: what the mods can do for a camera (split into "working on a real camera" and "next up"), why they are reversible, and how developers can help.
- `lab.html`: tabbed Research Lab dashboard containing live frontiers, binary decompilation shards, interactive system architecture, knowledge map & safety hazards, mapped cameras, and setup recipes.
- `contributor_tracks.json`: curated home features (`home_milestones`; `state` is `camera` only when the linked mod README records a run on a physical body, otherwise `testing` or `emulator`), 4 contributor paths, engineering tracks, interactive architecture layers, and onboarding recipes (all referenced paths are validated fail-closed).
- `styles.css`, `app.js`: shared zero-dependency static frontend hydrated by `site-data.json`. Light and dark themes share one token set in `:root` (system preference by default, manual toggle stored in `localStorage` as `bx-theme`); components and generated SVG use token-backed classes, never hard-coded colors.
- `tools/research/build_pages_site.py`: standard-library Python generator that compiles live metrics from `a6400_status_data.py`, `knowledge_map`, all five binary shard dashboards, and `src/a6400/targets/`.

Generated artifacts are **not** committed to `main`. GitHub Actions (`.github/workflows/deploy-pages.yml`) builds and publishes `_site/` automatically on every push to `main`.

## Local Preview

```powershell
.\venv\Scripts\python.exe -m tools.research.build_pages_site --serve --port 8080
```

Then open `http://127.0.0.1:8080/` (or `http://127.0.0.1:8080/lab.html`) in your browser. To run the offline integrity check without writing files:

```powershell
.\venv\Scripts\python.exe -m tools.research.build_pages_site --check
```
