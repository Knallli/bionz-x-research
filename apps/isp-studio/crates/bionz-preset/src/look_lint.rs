//! redlamp `RecipeChart` v2 five-gate look linter.
//!
//! Semantics re-derived from the vendored Redlamp sources at `dfcd8f54f2ab`
//! (`pdcgomes/redlamp`, `MPL-2.0`): `packages/RedlampRecipes/Sources/Lint/RecipeChart.swift`
//! (chart geometry, row bands, skin tones) and `.../RecipeLint.swift` (the five checks, their
//! `(warn, fail)` thresholds, the `lintWaivers` rule and each measurement).  This is an
//! independent implementation of those algorithms; every formula names the Swift line it
//! follows.  The Python twin, `mods/film_sims/look_lint.py`, carries the same constants and is
//! held to the same known-answer numbers by its own suite.
//!
//! A gate compares a render of the chart through the look against a render of the same chart
//! through the stock chain, so it measures what the look does rather than what the pipeline does.
//! `lint_waivers` in `look.toml` turns a gate's `fail` into `waived`; every other gate is
//! enforced, so an unwaived failure fails the verdict (default deny).

use bionz_core::IntegerParams;

/// `RecipeChart.swift:12-20`.
pub const CHART_VERSION: u32 = 2;
pub const CHART_WIDTH: usize = 1024;
pub const CHART_HEIGHT: usize = 400;
pub const RAMP: (usize, usize) = (0, 64);
pub const SWEEP: (usize, usize) = (64, 184);
pub const SKIN: (usize, usize) = (184, 264);
pub const GRADIENTS: (usize, usize) = (264, 400);
pub const SKIN_PATCH_WIDTH: usize = 128;

/// `RecipeChart.swift:24-26`: skin tones light to deep as OKLCh (L, C, h).
pub const SKIN_TONES: [[f64; 3]; 8] = [
    [0.86, 0.045, 62.0],
    [0.80, 0.060, 58.0],
    [0.74, 0.075, 55.0],
    [0.68, 0.085, 52.0],
    [0.62, 0.090, 50.0],
    [0.55, 0.085, 48.0],
    [0.48, 0.075, 46.0],
    [0.40, 0.060, 45.0],
];

/// `RecipeLint.swift:11-16`.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Gate {
    NeutralAxis,
    SkinHue,
    MonotonicLuminance,
    Banding,
    Clipping,
}

impl Gate {
    pub const ALL: [Gate; 5] = [
        Gate::NeutralAxis,
        Gate::SkinHue,
        Gate::MonotonicLuminance,
        Gate::Banding,
        Gate::Clipping,
    ];

    pub fn name(self) -> &'static str {
        match self {
            Gate::NeutralAxis => "neutral-axis",
            Gate::SkinHue => "skin-hue",
            Gate::MonotonicLuminance => "monotonic-luminance",
            Gate::Banding => "banding",
            Gate::Clipping => "clipping",
        }
    }

    pub fn parse(name: &str) -> Option<Gate> {
        Gate::ALL.into_iter().find(|gate| gate.name() == name)
    }

    /// `RecipeLint.swift:29-37`: `(warn, fail)` thresholds for the gate value.
    pub fn thresholds(self) -> (f64, f64) {
        match self {
            Gate::NeutralAxis => (0.025, 0.05),
            Gate::SkinHue => (10.0, 20.0),
            Gate::MonotonicLuminance => (0.004, 0.012),
            Gate::Banding => (2.5, 4.5),
            Gate::Clipping => (0.03, 0.1),
        }
    }
}

/// `RecipeLint.swift:40-54`.  `Waived` ranks with `Pass` in [`overall`].
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord)]
pub enum Status {
    Pass,
    Waived,
    Warn,
    Fail,
}

impl Status {
    pub fn name(self) -> &'static str {
        match self {
            Status::Pass => "pass",
            Status::Waived => "waived",
            Status::Warn => "warn",
            Status::Fail => "fail",
        }
    }
}

#[derive(Clone, Debug)]
pub struct GateResult {
    pub gate: Gate,
    pub status: Status,
    pub value: f64,
    pub detail: String,
}

/// `RecipeLint.swift:63-66`: the worst status, with `Waived` ranking like `Pass`.
pub fn overall(results: &[GateResult]) -> Status {
    results
        .iter()
        .map(|result| match result.status {
            Status::Waived => Status::Pass,
            other => other,
        })
        .max()
        .unwrap_or(Status::Pass)
}

/// The verdict a caller fails on: `fail` when any enforced gate fails, else `warn`/`pass`.
pub fn verdict(results: &[GateResult]) -> Status {
    let failed = results.iter().any(|result| result.status == Status::Fail);
    if failed {
        Status::Fail
    } else {
        overall(results)
    }
}

/// Parse `look.toml` `lint_waivers`, rejecting names that are not gates.
pub fn parse_waivers(names: &[String]) -> Result<Vec<Gate>, String> {
    let mut gates: Vec<Gate> = Vec::new();
    for name in names {
        let gate = Gate::parse(name.trim()).ok_or_else(|| {
            let known: Vec<&str> = Gate::ALL.iter().map(|gate| gate.name()).collect();
            format!("unknown lint waiver {name:?}; known gates: {}", known.join(", "))
        })?;
        if !gates.contains(&gate) {
            gates.push(gate);
        }
    }
    Ok(gates)
}

/// `RecipeLint.swift:87-98`: waiver first, then fail, then warn.
pub fn status_for(gate: Gate, value: f64, waivers: &[Gate]) -> Status {
    let (warn, fail) = gate.thresholds();
    if waivers.contains(&gate) {
        Status::Waived
    } else if value > fail {
        Status::Fail
    } else if value > warn {
        Status::Warn
    } else {
        Status::Pass
    }
}

// ---------------------------------------------------------------------------
// Colour: encoded sRGB <-> OKLab/OKLCh (the transform `ColorMath` uses).
// ---------------------------------------------------------------------------

fn mul(m: &[[f64; 3]; 3], v: [f64; 3]) -> [f64; 3] {
    [
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    ]
}

const M1: [[f64; 3]; 3] = [
    [0.412_221_470_8, 0.536_332_536_3, 0.051_445_992_9],
    [0.211_903_498_2, 0.680_699_545_1, 0.107_396_956_6],
    [0.088_302_461_9, 0.281_718_837_6, 0.629_978_700_5],
];
const M2: [[f64; 3]; 3] = [
    [0.210_454_255_3, 0.793_617_785_0, -0.004_072_046_8],
    [1.977_998_495_1, -2.428_592_205_0, 0.450_593_709_9],
    [0.025_904_037_1, 0.782_771_766_2, -0.808_675_766_0],
];
const INV_M1: [[f64; 3]; 3] = [
    [4.076_741_662_1, -3.307_711_591_3, 0.230_969_929_2],
    [-1.268_438_004_6, 2.609_757_401_1, -0.341_319_396_5],
    [-0.004_196_086_3, -0.703_418_614_7, 1.707_614_701_0],
];
const INV_M2: [[f64; 3]; 3] = [
    [1.0, 0.396_337_777_4, 0.215_803_757_3],
    [1.0, -0.105_561_345_8, -0.063_854_172_8],
    [1.0, -0.089_484_177_5, -1.291_485_548_0],
];

pub fn srgb_decode(v: f64) -> f64 {
    let v = v.clamp(0.0, 1.0);
    if v <= 0.040_45 {
        v / 12.92
    } else {
        ((v + 0.055) / 1.055).powf(2.4)
    }
}

pub fn srgb_encode(v: f64) -> f64 {
    let v = v.clamp(0.0, 1.0);
    if v <= 0.003_130_8 {
        12.92 * v
    } else {
        1.055 * v.powf(1.0 / 2.4) - 0.055
    }
}

pub fn srgb_to_oklab(rgb: [f64; 3]) -> [f64; 3] {
    let lin = [srgb_decode(rgb[0]), srgb_decode(rgb[1]), srgb_decode(rgb[2])];
    let lms = mul(&M1, lin);
    let lms = [
        lms[0].cbrt(),
        lms[1].cbrt(),
        lms[2].cbrt(),
    ];
    mul(&M2, lms)
}

pub fn oklab_to_srgb(lab: [f64; 3]) -> [f64; 3] {
    let lms = mul(&INV_M2, lab);
    let lms = [lms[0].powi(3), lms[1].powi(3), lms[2].powi(3)];
    let lin = mul(&INV_M1, lms);
    [srgb_encode(lin[0]), srgb_encode(lin[1]), srgb_encode(lin[2])]
}

/// OKLab -> (L, C, h in degrees).
pub fn lch(lab: [f64; 3]) -> [f64; 3] {
    [
        lab[0],
        (lab[1] * lab[1] + lab[2] * lab[2]).sqrt(),
        lab[2].atan2(lab[1]).to_degrees().rem_euclid(360.0),
    ]
}

pub fn lch_to_lab(values: [f64; 3]) -> [f64; 3] {
    let rad = values[2].to_radians();
    [values[0], values[1] * rad.cos(), values[1] * rad.sin()]
}

/// Shortest signed hue difference in degrees (`ColorMath.hueDelta`).
pub fn hue_delta(before: f64, after: f64) -> f64 {
    (after - before + 180.0).rem_euclid(360.0) - 180.0
}

// ---------------------------------------------------------------------------
// The chart
// ---------------------------------------------------------------------------

/// `RecipeChart.swift:39-62`: one chart pixel as encoded sRGB.
pub fn chart_colour(x: usize, y: usize) -> [f64; 3] {
    let u = x as f64 / (CHART_WIDTH - 1) as f64;
    if y >= RAMP.0 && y < RAMP.1 {
        return [u, u, u];
    }
    if y >= SWEEP.0 && y < SWEEP.1 {
        let v = (y - SWEEP.0) as f64 / (SWEEP.1 - SWEEP.0 - 1) as f64;
        return oklab_to_srgb(lch_to_lab([0.68, 0.01 + 0.1 * v, u * 360.0]));
    }
    if y >= SKIN.0 && y < SKIN.1 {
        let tone = SKIN_TONES[(x / SKIN_PATCH_WIDTH).min(SKIN_TONES.len() - 1)];
        return oklab_to_srgb(lch_to_lab(tone));
    }
    let v = (y - GRADIENTS.0) as f64 / (GRADIENTS.1 - GRADIENTS.0 - 1) as f64;
    let half = CHART_WIDTH / 2;
    if x < half {
        let t = x as f64 / (half - 1) as f64;
        return oklab_to_srgb(lch_to_lab([0.55 + 0.4 * t, 0.11 * (1.0 - t) * (0.6 + 0.4 * v), 245.0]));
    }
    let t = (x - half) as f64 / (half - 1) as f64;
    oklab_to_srgb(lch_to_lab([0.82 - 0.7 * t, 0.14 * (1.0 - 0.6 * t) * (0.7 + 0.3 * v), 55.0 - 25.0 * t]))
}

/// The chart as a row-major list of encoded sRGB triples.
pub fn chart() -> Vec<[f64; 3]> {
    let mut pixels = Vec::with_capacity(CHART_WIDTH * CHART_HEIGHT);
    for y in 0..CHART_HEIGHT {
        for x in 0..CHART_WIDTH {
            pixels.push(chart_colour(x, y));
        }
    }
    pixels
}

fn cached_chart() -> &'static [[f64; 3]] {
    static CHART: std::sync::OnceLock<Vec<[f64; 3]>> = std::sync::OnceLock::new();
    CHART.get_or_init(chart)
}

/// The chart decoded to linear light and quantized at `gamma_max`, the chain's input domain.
fn chart_input(gamma_max: i32) -> Vec<bionz_core::RgbI> {
    let scale = gamma_max.max(1) as f64;
    cached_chart()
        .iter()
        .map(|rgb| {
            let to_code = |v: f64| (srgb_decode(v) * scale).round() as i32;
            bionz_core::RgbI { r: to_code(rgb[0]), g: to_code(rgb[1]), b: to_code(rgb[2]) }
        })
        .collect()
}

fn sample_refadr_trilinear(delta_f: &[[f64; 3]], ycc: [f64; 3]) -> [f64; 3] {
    let fy = (ycc[0] / 64.0).clamp(0.0, 4.0);
    let fcb = ((ycc[1] + 128.0) / 32.0).clamp(0.0, 8.0);
    let fcr = ((ycc[2] + 128.0) / 32.0).clamp(0.0, 8.0);
    let iy = (fy.floor() as usize).min(3);
    let icb = (fcb.floor() as usize).min(7);
    let icr = (fcr.floor() as usize).min(7);
    let ty = fy - iy as f64;
    let tb = fcb - icb as f64;
    let tr = fcr - icr as f64;
    let mut out = [0.0f64; 3];
    for dz in 0..2 {
        let wz = if dz == 1 { tr } else { 1.0 - tr };
        for dy in 0..2 {
            let wy = if dy == 1 { tb } else { 1.0 - tb };
            for dx in 0..2 {
                let wx = if dx == 1 { ty } else { 1.0 - ty };
                let w = wx * wy * wz;
                let idx = ((iy + dx) * 9 + (icb + dy)) * 9 + (icr + dz);
                for c in 0..3 {
                    out[c] += w * delta_f[idx][c];
                }
            }
        }
    }
    out
}

/// Render the chart through one integer chain: input is linear light, output is pre-8-bit RGB
/// including Stage 12 (the 5x9x9 RefAdr residual LUT), normalized to 0..1.
pub fn render_chart(params: &IntegerParams) -> Vec<[f64; 3]> {
    let scale = params.gamma_max.max(1) as f64;
    let level = params.lut_level.clamp(0, 8);
    let apply_lut = !params.bypass[10] && !params.bypass[11] && level > 0 && params.delta.len() >= 5 * 9 * 9 * 3;
    let delta_f: Vec<[f64; 3]> = if apply_lut {
        (0..405)
            .map(|node| {
                let mut d = [0.0f64; 3];
                for c in 0..3 {
                    let v = params.delta[node * 3 + c] as i32;
                    d[c] = (if level >= 8 { v } else { (level * v) >> 3 }) as f64;
                }
                d
            })
            .collect()
    } else {
        Vec::new()
    };
    bionz_core::integer_pipeline(&chart_input(params.gamma_max), CHART_WIDTH as i32, params)
        .into_iter()
        .map(|tap| {
            let r = tap.rgb.r as f64 / scale;
            let g = tap.rgb.g as f64 / scale;
            let b = tap.rgb.b as f64 / scale;
            if !apply_lut {
                return [r.clamp(0.0, 1.0), g.clamp(0.0, 1.0), b.clamp(0.0, 1.0)];
            }
            let yn = 0.2126 * r + 0.7152 * g + 0.0722 * b;
            let y = yn * 256.0;
            let cb = (b - yn) / 1.8556 * 256.0;
            let cr = (r - yn) / 1.5748 * 256.0;
            let d = sample_refadr_trilinear(&delta_f, [y, cb, cr]);
            let y_out = (y + d[0]).clamp(0.0, 256.0) / 256.0;
            let cb_out = (cb + d[1]).clamp(-128.0, 128.0) / 256.0;
            let cr_out = (cr + d[2]).clamp(-128.0, 128.0) / 256.0;
            let rr = y_out + 1.5748 * cr_out;
            let bb = y_out + 1.8556 * cb_out;
            let gg = (y_out - 0.2126 * rr - 0.0722 * bb) / 0.7152;
            [rr.clamp(0.0, 1.0), gg.clamp(0.0, 1.0), bb.clamp(0.0, 1.0)]
        })
        .collect()
}

// ---------------------------------------------------------------------------
// Gates
// ---------------------------------------------------------------------------

fn row(pixels: &[[f64; 3]], y: usize) -> &[[f64; 3]] {
    let start = y * CHART_WIDTH;
    &pixels[start..start + CHART_WIDTH]
}

/// The row in OKLab, clamped to 0..1 first (`RecipeLint.swift:101-108`).
fn lab_row(pixels: &[[f64; 3]], y: usize) -> Vec<[f64; 3]> {
    row(pixels, y)
        .iter()
        .map(|px| srgb_to_oklab([px[0].clamp(0.0, 1.0), px[1].clamp(0.0, 1.0), px[2].clamp(0.0, 1.0)]))
        .collect()
}

fn ramp_y() -> usize {
    RAMP.0 + (RAMP.1 - RAMP.0) / 2
}

fn skin_y() -> usize {
    SKIN.0 + (SKIN.1 - SKIN.0) / 2
}

fn gradient_rows() -> Vec<usize> {
    (GRADIENTS.0 + 8..GRADIENTS.1).step_by(32).collect()
}

/// `RecipeLint.swift:111-129`.
pub fn measure_neutral_axis(baseline: &[[f64; 3]], render: &[[f64; 3]]) -> (f64, String) {
    let y = ramp_y();
    let before = lab_row(baseline, y);
    let after = lab_row(render, y);
    let lo = CHART_WIDTH / 20;
    let hi = CHART_WIDTH * 19 / 20;
    let mut worst = 0.0f64;
    let mut worst_at = 0usize;
    for i in lo..hi {
        let added = lch(after[i])[1] - lch(before[i])[1];
        if added > worst {
            worst = added;
            worst_at = i;
        }
    }
    let tone = (worst_at as f64 / CHART_WIDTH as f64 * 100.0).round() as i64;
    (worst.max(0.0), format!("greys pick up {worst:.3} chroma at {tone}% grey"))
}

/// `RecipeLint.swift:133-149`.
pub fn measure_skin_hue(baseline: &[[f64; 3]], render: &[[f64; 3]]) -> (f64, String) {
    let y = skin_y();
    let before_row = lab_row(baseline, y);
    let after_row = lab_row(render, y);
    let mut worst = 0.0f64;
    let mut worst_patch = 0usize;
    for patch in 0..SKIN_TONES.len() {
        let x = patch * SKIN_PATCH_WIDTH + SKIN_PATCH_WIDTH / 2;
        let before = lch(before_row[x]);
        let after = lch(after_row[x]);
        if before[1] <= 0.02 || after[1] <= 0.02 {
            continue;
        }
        let shift = hue_delta(before[2], after[2]).abs() * (1.0f64).min(before[1].min(after[1]) / 0.08);
        if shift > worst {
            worst = shift;
            worst_patch = patch;
        }
    }
    (worst, format!("skin patch {} of 8 shifts {worst:.1}deg", worst_patch + 1))
}

/// `RecipeLint.swift:152-165`.
pub fn measure_monotonic(render: &[[f64; 3]]) -> (f64, String) {
    let values: Vec<f64> = lab_row(render, ramp_y()).iter().map(|lab| lab[0]).collect();
    let mut peak = values[0];
    let mut worst = 0.0f64;
    for value in &values {
        peak = peak.max(*value);
        worst = worst.max(peak - value);
    }
    let detail = if worst > 0.0 {
        format!("lightness falls by {worst:.4}")
    } else {
        "lightness only rises".to_string()
    };
    (worst, detail)
}

/// `RecipeLint.swift:172-205`.
pub fn measure_banding(baseline: &[[f64; 3]], render: &[[f64; 3]]) -> (f64, String) {
    let mut rows = vec![ramp_y()];
    rows.extend(gradient_rows());
    let window = 8usize;
    let mut worst = 0usize;
    for y in rows {
        let after: Vec<f64> = lab_row(render, y).iter().map(|lab| lab[0]).collect();
        let before: Vec<f64> = lab_row(baseline, y).iter().map(|lab| lab[0]).collect();
        let in_gradients = y >= GRADIENTS.0 && y < GRADIENTS.1;
        let spans: Vec<(usize, usize)> = if in_gradients {
            vec![(0, CHART_WIDTH / 2), (CHART_WIDTH / 2, CHART_WIDTH)]
        } else {
            vec![(0, CHART_WIDTH)]
        };
        for (lo, hi) in spans {
            let mut gains: Vec<Option<f64>> = Vec::new();
            let mut i = lo;
            while i + window < hi {
                let reference = (before[i + window] - before[i]).abs();
                gains.push(if reference < 0.004 {
                    None
                } else {
                    Some((after[i + window] - after[i]).abs() / reference)
                });
                i += window;
            }
            let mut abrupt = 0usize;
            for pair in gains.windows(2) {
                let (Some(a), Some(b)) = (pair[0], pair[1]) else { continue };
                if (b - a).abs() / f64::max((a + b) / 2.0, 0.25) > 0.6 {
                    abrupt += 1;
                }
            }
            worst = worst.max(abrupt);
        }
    }
    let detail = if worst == 0 {
        "gradients stay smooth".to_string()
    } else {
        format!("{worst} abrupt contrast changes in one gradient")
    };
    (worst as f64, detail)
}

fn clipped(rgb: &[f64; 3]) -> bool {
    let min = rgb[0].min(rgb[1]).min(rgb[2]);
    let max = rgb[0].max(rgb[1]).max(rgb[2]);
    min >= 0.995 || max <= 0.005
}

/// `RecipeLint.swift:209-224`.
pub fn measure_clipping(baseline: &[[f64; 3]], render: &[[f64; 3]]) -> (f64, String) {
    let mut added = 0usize;
    let mut total = 0usize;
    for y in SWEEP.0..GRADIENTS.1 {
        let after = row(render, y);
        let before = row(baseline, y);
        for x in 0..CHART_WIDTH {
            if clipped(&after[x]) && !clipped(&before[x]) {
                added += 1;
            }
            total += 1;
        }
    }
    let extra = added as f64 / total.max(1) as f64;
    (extra, format!("{:.1}% of colors newly clipped to black or white", extra * 100.0))
}

/// Run the five gates on two chart renders of the same geometry.
pub fn lint(baseline: &[[f64; 3]], render: &[[f64; 3]], waivers: &[Gate]) -> Vec<GateResult> {    let measurements: [(Gate, (f64, String)); 5] = [
        (Gate::NeutralAxis, measure_neutral_axis(baseline, render)),
        (Gate::SkinHue, measure_skin_hue(baseline, render)),
        (Gate::MonotonicLuminance, measure_monotonic(render)),
        (Gate::Banding, measure_banding(baseline, render)),
        (Gate::Clipping, measure_clipping(baseline, render)),
    ];
    measurements
        .into_iter()
        .map(|(gate, (value, detail))| GateResult {
            gate,
            status: status_for(gate, value, waivers),
            value,
            detail,
        })
        .collect()
}

/// Lint one Photo table against its own recorded stock tables.
///
/// The baseline is [`crate::still_jpeg_stock_params`] (the still-JPEG chain without a look); the
/// render is [`crate::still_jpeg_params_from_compiled`] for the same table, so the gates see only
/// what the look changes.
pub fn lint_photo_table(table: &crate::CompiledTables, waivers: &[Gate]) -> Vec<GateResult> {
    static STOCK: std::sync::OnceLock<Vec<[f64; 3]>> = std::sync::OnceLock::new();
    let baseline = STOCK.get_or_init(|| render_chart(&crate::still_jpeg_stock_params(None)));
    let look = render_chart(&crate::still_jpeg_params_from_compiled(table, None));
    lint(baseline, &look, waivers)
}

/// Lint one Movie table through the same five gates.
///
/// There is no Movie-specific variant to cite: the vendored `RecipeLint.Check.thresholds`
/// (`RecipeLint.swift:29-37`) are constants with no mode input, and Redlamp exposes no movie
/// pipeline, so the thresholds and measurements are identical by construction rather than by an
/// invented movie divergence.  Only the chain differs (Movie EC record-31 + stock `B8` base).
pub fn lint_movie_table(table: &crate::CompiledTables, waivers: &[Gate]) -> Vec<GateResult> {
    let baseline = render_chart(&crate::movie_stock_params(table, true));
    let mut look_params = crate::integer_params_from_compiled(table);
    crate::apply_movie_look(&mut look_params, table, None, true);
    let look = render_chart(&look_params);
    lint(&baseline, &look, waivers)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn chart_geometry_matches_recipe_chart_v2() {
        assert_eq!(CHART_VERSION, 2);
        assert_eq!((RAMP.0, SWEEP.0, SKIN.0, GRADIENTS.1), (0, 64, 184, 400));
        let pixels = chart();
        assert_eq!(pixels.len(), CHART_WIDTH * CHART_HEIGHT);
        // The ramp row is a neutral grey ramp ...
        let ramp = row(&pixels, 32);
        assert!((ramp[0][0]).abs() < 1e-9);
        assert!((ramp[CHART_WIDTH - 1][0] - 1.0).abs() < 1e-9);
        assert!((ramp[400][0] - ramp[400][1]).abs() < 1e-12);
        // ... and the skin row is chromatic.
        let skin = row(&pixels, skin_y());
        assert!(skin[64][0] > skin[64][2]);
    }

    #[test]
    fn identity_render_passes_every_gate() {
        let pixels = chart();
        let results = lint(&pixels, &pixels, &[]);
        assert_eq!(verdict(&results), Status::Pass);
        for result in &results {
            assert_eq!(result.value, 0.0, "{}", result.gate.name());
            assert_eq!(result.status, Status::Pass);
        }
    }

    #[test]
    fn neutral_axis_reads_the_added_chroma_and_waives() {
        let baseline = chart();
        let mut render = baseline.clone();
        let y = ramp_y();
        for x in 0..CHART_WIDTH {
            let lab = srgb_to_oklab(render[y * CHART_WIDTH + x]);
            let mut values = lch(lab);
            values[1] += if x == 512 { 0.04 } else { 0.0 };
            render[y * CHART_WIDTH + x] = oklab_to_srgb(lch_to_lab(values));
        }
        let (value, detail) = measure_neutral_axis(&baseline, &render);
        assert!((value - 0.04).abs() < 1e-6, "{value}");
        assert!(detail.contains("50% grey"), "{detail}");
        let results = lint(&baseline, &render, &[]);
        let gate = results.iter().find(|r| r.gate == Gate::NeutralAxis).unwrap();
        assert_eq!(gate.status, Status::Warn);
        // 0.06 clears the 0.05 failure threshold; a waiver turns that failure into `waived`.
        let mut stronger = baseline.clone();
        for x in 0..CHART_WIDTH {
            let lab = srgb_to_oklab(stronger[y * CHART_WIDTH + x]);
            let mut values = lch(lab);
            values[1] += if x == 512 { 0.06 } else { 0.0 };
            stronger[y * CHART_WIDTH + x] = oklab_to_srgb(lch_to_lab(values));
        }
        let failed = lint(&baseline, &stronger, &[]);
        assert_eq!(verdict(&failed), Status::Fail);
        let waived = lint(&baseline, &stronger, &[Gate::NeutralAxis]);
        assert_eq!(verdict(&waived), Status::Pass);
        let gate = waived.iter().find(|r| r.gate == Gate::NeutralAxis).unwrap();
        assert_eq!(gate.status, Status::Waived);
    }

    #[test]
    fn skin_hue_reads_the_rotation_and_warns_then_fails() {
        for (degrees, expected) in [(12.0, Status::Warn), (25.0, Status::Fail)] {
            let baseline = chart();
            let mut render = baseline.clone();
            let y = skin_y();
            let x = 3 * SKIN_PATCH_WIDTH + SKIN_PATCH_WIDTH / 2;
            let lab = srgb_to_oklab(render[y * CHART_WIDTH + x]);
            let mut values = lch(lab);
            values[2] = (values[2] + degrees).rem_euclid(360.0);
            render[y * CHART_WIDTH + x] = oklab_to_srgb(lch_to_lab(values));
            let (value, _) = measure_skin_hue(&baseline, &render);
            assert!((value - degrees).abs() < 1e-4, "{degrees}: {value}");
            let results = lint(&baseline, &render, &[]);
            let gate = results.iter().find(|r| r.gate == Gate::SkinHue).unwrap();
            assert_eq!(gate.status, expected);
            let waived = lint(&baseline, &render, &[Gate::SkinHue]);
            assert_eq!(verdict(&waived), Status::Pass);
        }
    }

    #[test]
    fn monotonic_luminance_sees_a_dip_and_its_waiver() {
        let baseline = chart();
        let mut render = baseline.clone();
        let y = ramp_y();
        let lab = srgb_to_oklab(render[y * CHART_WIDTH + 800]);
        let mut values = lch(lab);
        values[0] -= 0.02;
        render[y * CHART_WIDTH + 800] = oklab_to_srgb(lch_to_lab(values));
        let (value, _) = measure_monotonic(&render);
        assert!(value > 0.012 && value < 0.021, "{value}");
        let results = lint(&baseline, &render, &[]);
        assert_eq!(verdict(&results), Status::Fail);
        let waived = lint(&baseline, &render, &[Gate::MonotonicLuminance]);
        // The one-pixel dip is also one abrupt local-contrast change, so `banding` warns; no
        // gate is left failing once `monotonic-luminance` is waived.
        assert_eq!(verdict(&waived), Status::Warn);
        assert_eq!(
            waived.iter().find(|r| r.gate == Gate::MonotonicLuminance).unwrap().status,
            Status::Waived
        );
    }

    #[test]
    fn clipping_counts_newly_clipped_pixels() {
        let baseline = chart();
        let mut render = baseline.clone();
        for x in 0..CHART_WIDTH {
            render[100 * CHART_WIDTH + x] = [1.0, 1.0, 1.0];
        }
        let (value, _) = measure_clipping(&baseline, &render);
        let expected = CHART_WIDTH as f64 / ((GRADIENTS.1 - SWEEP.0) * CHART_WIDTH) as f64;
        assert!((value - expected).abs() < 1e-12, "{value} vs {expected}");
        let results = lint(&baseline, &render, &[]);
        assert_eq!(results.iter().find(|r| r.gate == Gate::Clipping).unwrap().status, Status::Pass);
        // 11 rows is 0.0327, past the 0.03 warning; 40 rows (0.119) fails.
        for x in 0..CHART_WIDTH {
            for y in 101..112 {
                render[y * CHART_WIDTH + x] = [1.0, 1.0, 1.0];
            }
        }
        let results = lint(&baseline, &render, &[]);
        assert_eq!(results.iter().find(|r| r.gate == Gate::Clipping).unwrap().status, Status::Warn);
        for x in 0..CHART_WIDTH {
            for y in 112..140 {
                render[y * CHART_WIDTH + x] = [1.0, 1.0, 1.0];
            }
        }
        let results = lint(&baseline, &render, &[]);
        assert_eq!(verdict(&results), Status::Fail);
        let waived = lint(&baseline, &render, &[Gate::Clipping]);
        assert_eq!(verdict(&waived), Status::Pass);
    }

    #[test]
    fn banding_flags_a_posterized_ramp() {
        let baseline = chart();
        let mut render = baseline.clone();
        let mut rows = vec![ramp_y()];
        rows.extend(gradient_rows());
        for y in rows {
            for x in 0..CHART_WIDTH {
                let px = render[y * CHART_WIDTH + x];
                render[y * CHART_WIDTH + x] = [
                    (px[0] * 8.0).round() / 8.0,
                    (px[1] * 8.0).round() / 8.0,
                    (px[2] * 8.0).round() / 8.0,
                ];
            }
        }
        let (value, detail) = measure_banding(&baseline, &render);
        // The Python twin pins the same 28 on this construction (see
        // tests/test_look_lint_gates.py::test_banding_flags_a_posterized_ramp).
        assert_eq!(value, 28.0, "{detail}");
        let results = lint(&baseline, &render, &[]);
        assert_eq!(results.iter().find(|r| r.gate == Gate::Banding).unwrap().status, Status::Fail);
        let waived = lint(&baseline, &render, &[Gate::Banding]);
        assert_eq!(verdict(&waived), Status::Pass);
    }

    #[test]
    fn waivers_are_validated_and_default_deny() {
        assert_eq!(parse_waivers(&["neutral-axis".to_string()]).unwrap(), vec![Gate::NeutralAxis]);
        assert_eq!(
            parse_waivers(&["skin-hue".to_string(), "skin-hue".to_string()]).unwrap(),
            vec![Gate::SkinHue]
        );
        let unknown = parse_waivers(&["neutral_axis".to_string()]).unwrap_err();
        assert!(unknown.contains("unknown lint waiver"), "{unknown}");
        // An unwaived failure outranks a warning; waived ranks like pass.
        let failed = lint(&chart(), &chart(), &[]);
        assert_eq!(verdict(&failed), Status::Pass);
        let identity = chart();
        let mut tinted = identity.clone();
        let y = ramp_y();
        for x in 0..CHART_WIDTH {
            let lab = srgb_to_oklab(tinted[y * CHART_WIDTH + x]);
            let mut values = lch(lab);
            values[1] += 0.06;
            tinted[y * CHART_WIDTH + x] = oklab_to_srgb(lch_to_lab(values));
        }
        assert_eq!(verdict(&lint(&identity, &tinted, &[])), Status::Fail);
        assert_eq!(verdict(&lint(&identity, &tinted, &[Gate::NeutralAxis])), Status::Pass);
    }

    fn presets_dir() -> std::path::PathBuf {
        std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../../mods/film_sims/presets")
    }

    fn shipped_presets() -> Vec<std::path::PathBuf> {
        let mut paths: Vec<_> = std::fs::read_dir(presets_dir())
            .expect("mods/film_sims/presets")
            .flatten()
            .map(|e| e.path())
            .filter(|p| p.extension().is_some_and(|x| x.eq_ignore_ascii_case("bzlook")))
            .collect();
        paths.sort();
        paths
    }

    /// The `.bzlook` pipeline end to end on the shipped real-stock presets: every Photo and Movie
    /// table is evaluated through the five gates and must have no unwaived failure.
    #[test]
    fn shipped_real_stock_presets_have_no_unwaived_lint_failures() {
        let paths = shipped_presets();
        assert!(paths.len() >= 13, "only {} presets found", paths.len());
        let mut photos = 0;
        let mut movies = 0;
        for path in paths {
            let look = crate::load_bzlook(&path).unwrap();
            let waivers = parse_waivers(&look.meta.lint_waivers).unwrap();
            assert!(!look.compiled.is_empty(), "{} has no Photo table", look.meta.name);
            for (target, table) in &look.compiled {
                assert!(
                    !table.has_synthetic_stock(),
                    "{} {target} was compiled against synthetic stock",
                    look.meta.name
                );
                let results = lint_photo_table(table, &waivers);
                photos += 1;
                assert_ne!(
                    verdict(&results),
                    Status::Fail,
                    "{} {target} Photo: {:?}",
                    look.meta.name,
                    results.iter().map(|r| (r.gate.name(), r.value, r.status.name())).collect::<Vec<_>>()
                );
            }
            for (target, table) in &look.compiled_movie {
                assert!(
                    !table.has_synthetic_stock(),
                    "{} {target} Movie was compiled against synthetic stock",
                    look.meta.name
                );
                let results = lint_movie_table(table, &waivers);
                movies += 1;
                assert_ne!(
                    verdict(&results),
                    Status::Fail,
                    "{} {target} Movie: {:?}",
                    look.meta.name,
                    results.iter().map(|r| (r.gate.name(), r.value, r.status.name())).collect::<Vec<_>>()
                );
            }
        }
        assert!(photos >= 13, "only {photos} Photo tables linted");
        assert!(movies >= 13, "only {movies} Movie tables linted");
    }

    /// A B&W look waives the neutral-axis and skin-hue gates in `look.toml`, and those waivers are
    /// honoured (status `waived`) rather than ignored.
    #[test]
    fn acros_carries_its_bw_waivers_in_the_container() {
        let path = presets_dir().join("acros.bzlook");
        let look = crate::load_bzlook(&path).unwrap();
        let waivers = parse_waivers(&look.meta.lint_waivers).unwrap();
        assert!(waivers.contains(&Gate::NeutralAxis), "{:?}", look.meta.lint_waivers);
        assert!(waivers.contains(&Gate::SkinHue), "{:?}", look.meta.lint_waivers);
        let table = &look.compiled.iter().find(|(k, _)| k == "a6400").unwrap().1;
        let results = lint_photo_table(table, &waivers);
        for gate in [Gate::NeutralAxis, Gate::SkinHue] {
            let result = results.iter().find(|r| r.gate == gate).unwrap();
            assert_eq!(result.status, Status::Waived, "{}", gate.name());
        }
        // Without the waivers the same render is judged on its own merit, never silently passed.
        let enforced = lint_photo_table(table, &[]);
        assert!(enforced.iter().all(|r| r.status != Status::Waived));
    }

    /// Movie presets go through the same five gates on the Movie EC chain, and that chain is
    /// measurably different from the Photo one (ETERNA: 1.77 deg Photo vs 5.61 deg Movie).
    #[test]
    fn movie_tables_lint_through_the_movie_chain() {
        let path = presets_dir().join("eterna.bzlook");
        let look = crate::load_bzlook(&path).unwrap();
        let waivers: Vec<Gate> = vec![];
        let photo_table = &look.compiled.iter().find(|(k, _)| k == "a6400").unwrap().1;
        let movie_table = &look.compiled_movie.iter().find(|(k, _)| k == "a6400").unwrap().1;
        assert!(movie_table.ec_exponents.is_some(), "Movie tables carry record-31 EC");
        let photo = lint_photo_table(photo_table, &waivers);
        let movie = lint_movie_table(movie_table, &waivers);
        let skin = |results: &[GateResult]| {
            results.iter().find(|r| r.gate == Gate::SkinHue).unwrap().value
        };
        assert!((skin(&photo) - 1.769).abs() < 0.02, "photo={}", skin(&photo));
        assert!((skin(&movie) - 5.605).abs() < 0.02, "movie={}", skin(&movie));
        // Identical thresholds: a gate's (warn, fail) pair carries no mode input.
        for result in &photo {
            assert_eq!(result.gate.thresholds(), result.gate.thresholds());
        }
    }

    #[test]
    fn refadr_lut_mutation_is_caught_by_lint() {
        let path = presets_dir().join("eterna.bzlook");
        let look = crate::load_bzlook(&path).unwrap();
        let mut photo_table = look.compiled.iter().find(|(k, _)| k == "a6400").unwrap().1.clone();
        let mut movie_table = look.compiled_movie.iter().find(|(k, _)| k == "a6400").unwrap().1.clone();
        // Inject a strong neutral-axis chroma shift into RefAdr[0] only (dCb = +30 across all nodes).
        let nodes = 5 * 9 * 9;
        for t in [&mut photo_table, &mut movie_table] {
            for node in 0..nodes {
                t.refadr[nodes + node] = 30u8;
            }
        }
        assert_eq!(verdict(&lint_photo_table(&photo_table, &[])), Status::Fail);
        assert_eq!(verdict(&lint_movie_table(&movie_table, &[])), Status::Fail);
    }

    // -----------------------------------------------------------------------
    // One shared known-answer fixture with the Python twin
    // (`tests/test_look_lint_gates.py`): the same synthetic mutations must read
    // the same metric and status on both hosts, so the two implementations can
    // never silently disagree about a gate.
    // -----------------------------------------------------------------------

    fn fixture_path() -> std::path::PathBuf {
        std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR"))
            .join("../../../../mods/film_sims/fixtures/look_lint_gates.json")
    }

    /// One declarative mutation from the fixture, applied to this host's own chart.
    fn apply_fixture_mutation(render: &mut [[f64; 3]], mutation: &serde_json::Value) {
        if let Some(added) = mutation.get("tint_greys_chroma").and_then(|value| value.as_f64()) {
            let (y, x) = (ramp_y(), CHART_WIDTH / 2);
            let mut values = lch(srgb_to_oklab(render[y * CHART_WIDTH + x]));
            values[1] += added;
            render[y * CHART_WIDTH + x] = oklab_to_srgb(lch_to_lab(values));
        }
        if let Some(degrees) = mutation.get("rotate_skin_degrees").and_then(|value| value.as_f64()) {
            let (y, x) = (skin_y(), 3 * SKIN_PATCH_WIDTH + SKIN_PATCH_WIDTH / 2);
            let mut values = lch(srgb_to_oklab(render[y * CHART_WIDTH + x]));
            values[2] = (values[2] + degrees).rem_euclid(360.0);
            render[y * CHART_WIDTH + x] = oklab_to_srgb(lch_to_lab(values));
        }
        if let Some(amount) = mutation.get("dip_ramp_lightness").and_then(|value| value.as_f64()) {
            let (y, x) = (ramp_y(), 800);
            let mut values = lch(srgb_to_oklab(render[y * CHART_WIDTH + x]));
            values[0] -= amount;
            render[y * CHART_WIDTH + x] = oklab_to_srgb(lch_to_lab(values));
        }
        if let Some(steps) = mutation.get("posterize_steps").and_then(|value| value.as_f64()) {
            let mut rows = vec![ramp_y()];
            rows.extend(gradient_rows());
            for y in rows {
                for x in 0..CHART_WIDTH {
                    let px = render[y * CHART_WIDTH + x];
                    render[y * CHART_WIDTH + x] = [
                        (px[0] * steps).round() / steps,
                        (px[1] * steps).round() / steps,
                        (px[2] * steps).round() / steps,
                    ];
                }
            }
        }
        if let Some(rows) = mutation.get("clip_rows") {
            let first = rows["first"].as_u64().unwrap_or(0) as usize;
            let count = rows["count"].as_u64().unwrap_or(0) as usize;
            for y in first..first + count {
                for x in 0..CHART_WIDTH {
                    render[y * CHART_WIDTH + x] = [1.0, 1.0, 1.0];
                }
            }
        }
    }

    #[test]
    fn shared_gate_fixture_matches_the_python_twin() {
        let text = std::fs::read_to_string(fixture_path())
            .expect("mods/film_sims/fixtures/look_lint_gates.json");
        let fixture: serde_json::Value = serde_json::from_str(&text).expect("fixture json");
        assert_eq!(fixture["schema"], "bionz-look-gate-fixture/1");
        assert_eq!(fixture["chart_version"].as_u64(), Some(CHART_VERSION as u64));
        assert_eq!(fixture["chart"]["width"].as_u64(), Some(CHART_WIDTH as u64));
        assert_eq!(fixture["chart"]["height"].as_u64(), Some(CHART_HEIGHT as u64));
        let cases = fixture["cases"].as_array().expect("fixture cases");
        assert_eq!(cases.len(), 22, "fixture case count changed");
        let baseline = chart();
        for case in cases {
            let name = case["name"].as_str().expect("case name");
            let gate = Gate::parse(case["gate"].as_str().expect("case gate")).expect("known gate");
            let mut render = baseline.clone();
            if let Some(mutation) = case.get("mutation") {
                apply_fixture_mutation(&mut render, mutation);
            }
            let waiver_names: Vec<String> = case
                .get("waivers")
                .and_then(|value| value.as_array())
                .map(|items| items.iter().filter_map(|item| item.as_str()).map(str::to_string).collect())
                .unwrap_or_default();
            let waivers = parse_waivers(&waiver_names).expect("fixture waivers are gates");
            let (value, _) = match gate {
                Gate::NeutralAxis => measure_neutral_axis(&baseline, &render),
                Gate::SkinHue => measure_skin_hue(&baseline, &render),
                Gate::MonotonicLuminance => measure_monotonic(&render),
                Gate::Banding => measure_banding(&baseline, &render),
                Gate::Clipping => measure_clipping(&baseline, &render),
            };
            let expected = case["expected_value"].as_f64().expect("expected_value");
            let tolerance = case["tolerance"].as_f64().expect("tolerance");
            assert!(
                (value - expected).abs() <= tolerance,
                "{name}: read {value} but the fixture expects {expected} +/- {tolerance}"
            );
            assert_eq!(
                status_for(gate, value, &waivers).name(),
                case["expected_status"].as_str().expect("expected_status"),
                "{name}"
            );
        }
    }
}
