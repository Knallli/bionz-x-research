# Local-only preview images

The app draws a fallback when a preview photo is missing. Commit only README files
and ignore rules here. Keep third-party photos local to private preview builds.

- `<body>.png`: cut-out photo of another camera body, shown in the Home card
  and the device page instead of the painted camera. The name is the model
  code in lower case with "ILCE-" written "a": `a6400a.png`, `zv-e10.png`,
  `a6100.png`, `a7m3.png`... The ILCE-6400 photo is not here: it is a
  contributor's own photo, committed in `../cameras/a6400.png` and shipped
  with the app.
- `looks/<stockId>.jpg`: one reference photo per film stock, shown on the
  Looks cards and the editor swatches. Examples include `neutral`, `portra_400`,
  `portra_160`, `gold_200`, `ektar_100`, `vision3_250d`, `cinestill_800t`,
  `pro_400h`, `velvia_50`, `hp5_400`.

Drop the files in place and rebuild; no code change is needed.
