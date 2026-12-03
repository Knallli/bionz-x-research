# ILCE-6400 (`CXD90045`) Video Quality Goals & Roadmap

## 1. Hardware Boundary Summary (`DEV -> RC0 -> IMOLA`)

Offline static analysis of `artifacts/hardware/av-cam-camera-original.bin` (`ORIL v4` @ `0x635c6000`) and live `ILCE-6400` hardware experiments (`C0060.MP4`–`C0065.MP4`) establish the exact bit-depth boundary of the `CXD90045` Movie YC pipeline:

- **`IMOLA` (`0xF3422000`) supports 10-bit 4:2:2 H.264:**
  - Verified live in `C0060.MP4` (`HdComp0.mod`): `High 4:2:2`, `Level 4.1`, `1920x1080`, `yuv422p10le`, `24000/1001`, 0 dropped frames, clean LiveView.
  - Verified live in `C0061.MP4`: `IMOLA InputFormat = 5` accepts real 10-bit packed 4:2:2 input (`2.5` B/px = `4800` B/line).
- **`DEV -> AIF -> RC0` is hardware 8-bit YC:**
  - `CamDev_HW1` (`0x6376e538`, 19 regs) and `CamDev_HW2` (`0x6376e7b0`, 38 regs) configure `0xF3000C04..0xF3000CF0`, `0xF3000D08..0xF3000DA0`, and `0xF3015018..0xF30150D8` for timing, HV-crop, and window dimensions only (no 10-bit YC output register).
  - `0x6376bddc` writes 3DLUT/Gamma/Shading table addresses (`0xF300C000`, `0xF300C9D0`, `0xF300D1C0`, `0xF3020F38`).
  - `YC: CalcDither` (`0x6399b850..0x6399b924`) computes a 16-byte (`4x4`) Bayer dither matrix to quantize `DEV` internal 10+ bit YC down to 8-bit (`DitherMode = 0` zeros the matrix, truncating to 8-bit).
  - `pbl_aif_set_func` (`0x639bfee8` -> `0x639be72c`) configures byte-stream DMA (`burst`, `loop`, `repeat`, `powersave`, `iib_en`, `iib_id`) with no pixel bit-depth packing.
  - `RC0` (`0xF3880000`) control bits `26, 24, 14, 12` (`C0062`–`C0065`) do not enable 10-bit output (bit 12 causes LiveView jitter and button lockup).
  - Comparison with `FX2` (`nflasha3`, BIONZ XR `CXD90060`): `FX2` shares `IMOLA` (`220_422_10BIT`, `INPUT_BUFFER_WIDTH`) and `pbl_aif_set_func`, but removes `DevYcSetter`, `CalcDither`, and `rcct_DistCorrectionV`.

> Note: True 11-bit `cRAW2` RAW video capture (`0xF3030000`) is explicitly deferred; this roadmap focuses on maximizing the visual quality of the `DEV -> RC0 -> IMOLA (10-bit 4:2:2)` H.264 pipeline.

---

## 2. Five-Pillar Quality Roadmap (8-bit `DEV -> RC0` into 10-bit 4:2:2 `IMOLA`)

### Pillar 1 — Bitrate Boost (`100–150M` 1080p, `150–200M` 4K) + `4K 24p/25p/30p` `High 4:2:2 10-bit` (Active Target)
- Upgrade `HdComp0.mod` beyond `1080p 50M` (`C0060.MP4`):
  - Raise `IMOLA` target/max bitrate in `1080p` (`100–150 Mbps`) and `4K` (`150–200 Mbps`) so fine `10->8` dither and micro-textures are preserved instead of being quantized into macroblocks/banding.
  - Enable `High 4:2:2` `10-bit` H.264 encoding on **4K 24p/25p/30p** (`IMX284` Mode 16 `6000x3376` 6K-oversampled readout, dramatically sharper and cleaner than 1080p Mode 12 `1996x1122`).

### Pillar 2 — Force `DEV` `10->8` Dithering Always ON (`YC: GetDitherMode` @ `0x63993938`)
- `YC: GetDitherMode` (`0x63993938`) disables dithering (`0`) for specific modes (`0x0002ff00` mask) and above an ISO threshold (`[r3 + 0x303]`).
- Forcing `DitherMode = 2` across Movie modes and ISOs preserves perceptually smooth tonal transitions when combined with high-bitrate 10-bit 4:2:2 H.264.

### Pillar 3 — Custom 10-bit `EC_GAMMA` (`PA 0x04427840`) & 3DLUT (`0xF300C000`) Inside `DEV`
- `DEV` performs 3DLUT and `EC_GAMMA` shaping in 10-bit prior to 8-bit quantization.
- Tuning the 10-bit curve/LUT in-camera reduces post-production stretching of the 8-bit `RC0` output, minimizing shadow/sky banding.

### Pillar 4 — Full-Range (`0–255`) Luma/Chroma + VUI `video_full_range_flag = 1`
- Legal range (`16–235`) discards ~14% of 8-bit luma code values (`220` vs `256` levels). Full-range signaling and output adds +16% tonal steps directly out of `DEV`.

### Pillar 5 — Movie Noise Reduction (`APL`) & Sharpening Tuning
- Softening aggressive temporal NR (`APL`) in Movie mode preserves organic sensor grain and `10->8` dither patterns.

---

## 3. Verified Progress (2026-12-01)

- **`C0066.MP4` (`1080p 24p` `High 4:2:2` `10-bit` @ `111.68 Mbps`):**
  - Verified clean LiveView, `1920x1080`, `yuv422p10le`, `bits_per_raw_sample=10`, `84` frames (`3.505 s`), `0` dropped frames (`unique packet durations: {'1001'}`), `50.34 MB`.
- **`C0067.MP4` (`XAVC S 4K 24p 100M` mode -> `6K`-oversampled `1080p 24p` `High 4:2:2` `10-bit` @ `147.21 Mbps`):**
  - Verified clean LiveView, `High 4:2:2`, `Level 5.1`, `yuv422p10le`, `96` frames (`4.005 s`), `0` dropped frames (`unique packet durations: {'1001'}`), `75.50 MB`, crisp 6K-oversampled detail (`hdiff=15.50`, `vdiff=15.94`).
- **4K Uncompressed Buffer Boundary (`0x2d7` / `0x2da` / `0x4ab`):**
  - `0x2d7` (`7.92 MB`) holds `1920x1080` uncompressed `UYVY`, which is why Sony's `0x639265b8` clamp caps `APL0`-bypassed `4K` at `1920x1080` (removing the clamp overflows `0x2d7` into 2x side-by-side + purple bottom 25%).
  - Neither `0x2da` (`flg=0x13`) nor `0x4ab` (`16.59 MB`, `flg=0x4`) is allocated in the active Movie DMM pool (both yield black LiveView), establishing `1920x1080` (`1080p` @ `112 Mbps` and `6K`-oversampled `1080p` @ `147 Mbps`) as the verified `High 4:2:2 10-bit` RAM-patch ceiling.

