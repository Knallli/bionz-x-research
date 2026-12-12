# ISP look presets (JSON) for `mods/a6000/look/ispctl.py`
Every key is optional; only present groups are frozen and written.

```text
{ "name": "...",
  "gamma":      {"look": "slog2|slog3|logc3|arri709|rec709|identity|gamma", "grey_x": 76, "range": "legal|full", "g": 2.2}   // or {"file": "path/to/96xu32.bin"}
  "matrix":     "stock|identity|awg3|rec2020|p3|slg3"  |  {"mode": "sat", "value": 0.8} | {"mode":"custom","matrix":[[0.75,0.25,0],[0,1,0],[0,0,1]]},
  "saturation": 0.0..2.0 (scale on the camera's stock chroma gains; 0 = mono)  |  [g0, g1, g2, g3]  (absolute, stock ~93,99,79,90),
  "sharpness":  0..15 (stock Standard ~12),
  "wb":         {"r_scale": 1.0, "b_scale": 1.0}   // tint relative to stock R/B gains (stock = values at first apply)
}
```

The sketch above shows alternatives. See [warm_pop.json](warm_pop.json) for a complete preset.
The first apply with all setters original captures `.state_stock.json`. White balance stays frozen
while the preset is active. Use normalized coefficients for `custom`. The converter multiplies by
1024 and corrects each row sum. Custom and identity matrices bypass stock matrix multiplication.
See [register evidence](../../../../docs/a6000/ISP_REGISTER_MAP.md).
