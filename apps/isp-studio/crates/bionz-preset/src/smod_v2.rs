//! Pure-Rust `SMOD v2` packer for Film Simulation mods.
//!
//! Two ARM Thumb payloads are compiled once, during development, and committed under `assets/`:
//!
//! * `film_sim_template.blob` (`mods/film_sims/template/build_template_wsl.sh`) - the single-look
//!   lifecycle. Every target address and table lives in one `struct sim_payload`, so
//!   [`emit_smod_v2`] clones it, writes the selected preset and returns a `.mod`.
//! * `film_sim_live_template.mod` (`mods/film_sims/live_picker/build_live_template_wsl.sh`) - the
//!   Live Picker skeleton: `event_push` hook, 48-byte bss and the RLC1 relocation table are already
//!   packed. [`emit_live_smod_v2`] clones it and rewrites only the name, the `struct live_payload`
//!   (up to [`LIVE_MAX_LOOKS`] looks) and the code checksum.
//!
//! Both are written to `<SD>:\mods\` and loaded by Mod Loader v2. No compiler, WSL or Python is
//! involved at run time.

use std::collections::BTreeMap;
use std::sync::OnceLock;

use serde::Deserialize;

use crate::{err, known_target, CompiledTables, Result, TargetAddrs};

pub const SMOD_MAGIC: u32 = 0x444F_4D53; // "SMOD"
pub const SMOD_VERSION: u32 = 2;
/// Command item: pressing the menu entry runs the mod and closes the menu (no ON/OFF switch value).
pub const FLAG_ACTION: u32 = 16;
/// The file carries an RLC1 relocation table after the code (Mod Loader v2 fixes the literals).
pub const FLAG_RELOC: u32 = 4;
/// `SMOD v2` header: magic, version, flags, 32-byte name, then six words.
pub const HEADER_LEN: usize = 68;
/// `SMOD v2` hook entry size.
pub const HOOK_LEN: usize = 40;
/// `SMOD v2` rejects names longer than 31 ASCII bytes.
const MAX_NAME: usize = 31;
/// Multi-target descriptor table (`TGT1`) flag bit in `SMOD v2`.
pub const FLAG_TARGETS: u32 = 64;
const TARGET_MAGIC: u32 = 0x3154_4754; // "TGT1"
const LVT1_MAGIC: u32 = 0x4C56_5431;   // "LVT1"
const REF_LIBOBJ_BASE: u32 = 0x05D1_8000;
const LIVE_TARGET_IDX_BSS_OFF: u32 = 48;
/// Looks the Live Picker payload can carry (slot 0 is "Stock (Off)"). Twenty looks are 40,999
/// payload bytes, far inside the Mod Loader v2 1 MiB mod cap (`mlv2/core.c`,
/// `code_size + bss_size <= 1024 * 1024`).
pub const LIVE_MAX_LOOKS: usize = 20;
/// Mod Loader v2 menu entry name for the Live Picker.
pub const LIVE_MOD_NAME: &str = "Film Simulations";
/// Mod Loader v2 file name for the Live Picker.
pub const LIVE_MOD_FILENAME: &str = "FilmSimulations.mod";
/// Fixed log path of the Live Picker (`film_sim_live.c` keeps the same one).
const LIVE_LOG_PATH: &str = "/tmp_bt/mods/film_sim_live.log";

const TEMPLATE_BIN: &[u8] = include_bytes!("../assets/film_sim_template.blob");
const TEMPLATE_JSON: &str = include_str!("../assets/film_sim_template.json");
const LIVE_TEMPLATE_MOD: &[u8] = include_bytes!("../assets/film_sim_live_template.mod");
const LIVE_TEMPLATE_JSON: &str = include_str!("../assets/film_sim_live_template.json");

/// FNV-1a 32-bit, identical to `tools/research/pack_mod.py` and the loader's checksum.
pub fn fnv1a_32(data: &[u8]) -> u32 {
    let mut hash = 0x811C_9DC5u32;
    for byte in data {
        hash = (hash ^ *byte as u32).wrapping_mul(0x0100_0193);
    }
    hash
}

#[derive(Deserialize)]
struct TemplateRecord {
    schema: String,
    code_len: usize,
    code_fnv1a_32: String,
    on_off: String,
    off_off: String,
    payload: TemplatePayloadRecord,
}

#[derive(Deserialize)]
struct TemplatePayloadRecord {
    #[allow(dead_code)]
    magic: String,
    offset: usize,
    size: usize,
    fields: BTreeMap<String, usize>,
}

/// Layout of the embedded template, validated against the blob it describes.
#[derive(Clone, Debug)]
pub struct TemplateLayout {
    pub code_len: usize,
    pub code_fnv1a_32: u32,
    pub on_off: u32,
    pub off_off: u32,
    pub payload_offset: usize,
    pub payload_size: usize,
    fields: BTreeMap<String, usize>,
}

impl TemplateLayout {
    /// Offset of a payload field inside the payload, checked to lie inside it.
    pub fn field(&self, name: &str) -> Result<usize> {
        let offset = *self.fields.get(name).ok_or_else(|| err(format!("template payload has no {name} field")))?;
        if offset >= self.payload_size {
            return Err(err(format!("template payload field {name} at {offset} is outside {} bytes", self.payload_size)));
        }
        Ok(offset)
    }

    /// Absolute offset of a payload field inside the code blob.
    pub fn code_field(&self, name: &str) -> Result<usize> {
        Ok(self.payload_offset + self.field(name)?)
    }

    /// Absolute offset of an optional payload field inside the code blob.
    pub fn optional_code_field(&self, name: &str) -> Option<usize> {
        let offset = *self.fields.get(name)?;
        if offset >= self.payload_size {
            return None;
        }
        Some(self.payload_offset + offset)
    }
}

fn parse_hex(text: &str) -> Result<u32> {
    u32::from_str_radix(text.trim_start_matches("0x"), 16).map_err(|e| err(format!("not a hex word: {text:?} ({e})")))
}

fn load_layout() -> std::result::Result<TemplateLayout, String> {
    let record: TemplateRecord = serde_json::from_str(TEMPLATE_JSON).map_err(|e| format!("template record: {e}"))?;
    if record.schema != "bionz-film-sim-template/1" {
        return Err(format!("unknown template record schema {:?}", record.schema));
    }
    if record.code_len != TEMPLATE_BIN.len() {
        return Err(format!("template record says {} code bytes, blob has {}", record.code_len, TEMPLATE_BIN.len()));
    }
    let checksum = parse_hex(&record.code_fnv1a_32).map_err(|e| e.to_string())?;
    if fnv1a_32(TEMPLATE_BIN) != checksum {
        return Err("template blob does not match its recorded FNV-1a checksum".into());
    }
    let payload = &record.payload;
    if payload.offset + payload.size > TEMPLATE_BIN.len() {
        return Err("template payload runs past the code blob".into());
    }
    let magic = parse_hex(&payload.magic).map_err(|e| e.to_string())?;
    let at = payload.offset;
    if TEMPLATE_BIN[at..at + 4] != magic.to_le_bytes() {
        return Err("SIM_PAYLOAD_MAGIC is not at the recorded payload offset".into());
    }
    let on_off = parse_hex(&record.on_off).map_err(|e| e.to_string())?;
    let off_off = parse_hex(&record.off_off).map_err(|e| e.to_string())?;
    for (label, entry) in [("on_off", on_off), ("off_off", off_off)] {
        if entry & 1 == 0 || entry as usize >= TEMPLATE_BIN.len() {
            return Err(format!("template {label} {entry:#x} is not a Thumb entry inside the code"));
        }
    }
    let layout = TemplateLayout {
        code_len: record.code_len,
        code_fnv1a_32: checksum,
        on_off,
        off_off,
        payload_offset: payload.offset,
        payload_size: payload.size,
        fields: payload.fields.clone(),
    };
    // Every field the packer writes must be declared, and the writable arrays must be the sizes the
    // compiled tables have.
    for (name, size) in [
        ("ec_stock", 96 * 4),
        ("ec_sim", 96 * 4),
        ("fc_stock", 96 * 2),
        ("fc_sim", 96 * 2),
        ("a0_stock", 9 * 2),
        ("a0_sim", 9 * 2),
        ("a1_stock", 9 * 2),
        ("a1_sim", 9 * 2),
        ("b2_stock", 9 * 2),
        ("b2_sim", 9 * 2),
        ("refadr_sim", 1215),
    ] {
        let start = *layout.fields.get(name).ok_or_else(|| format!("template payload has no {name} field"))?;
        let end = layout.fields.values().filter(|v| **v > start).min().copied().unwrap_or(layout.payload_size);
        if end - start < size {
            return Err(format!("template payload field {name} is {} bytes, need {size}", end - start));
        }
    }
    for name in ["ec_gamma_pa", "fc_gamma_pa", "color_a0_pa", "color_a1_pa", "color_b2_pa", "cc_tuning_pa", "refadr0_pa", "mod_tag", "mod_log_path"] {
        if !layout.fields.contains_key(name) {
            return Err(format!("template payload has no {name} field"));
        }
    }
    Ok(layout)
}

/// The embedded template layout, validated once per process.
pub fn template_layout() -> Result<&'static TemplateLayout> {
    static LAYOUT: OnceLock<std::result::Result<TemplateLayout, String>> = OnceLock::new();
    match LAYOUT.get_or_init(load_layout) {
        Ok(layout) => Ok(layout),
        Err(message) => Err(err(message.clone())),
    }
}

/// The raw template blob (the code the packer clones).
pub fn template_code() -> &'static [u8] {
    TEMPLATE_BIN
}

fn put_u32(bytes: &mut [u8], at: usize, value: u32) {
    bytes[at..at + 4].copy_from_slice(&value.to_le_bytes());
}

fn put_bytes(bytes: &mut [u8], at: usize, width: usize, value: &[u8]) -> Result<()> {
    if value.len() > width {
        return Err(err(format!("{} bytes do not fit a {width}-byte field", value.len())));
    }
    bytes[at..at + width].fill(0);
    bytes[at..at + value.len()].copy_from_slice(value);
    Ok(())
}

fn check_table(name: &str, len: usize, want: usize) -> Result<()> {
    if len != want {
        return Err(err(format!("{name} has {len} entries, the SMOD v2 payload needs {want}")));
    }
    Ok(())
}

/// `ILCE-6400`/`ILCE-6100` `.mod` bytes for one preset and one body.
///
/// The template's `sim_life` refuses to run from the payload of another preset: it only swaps a table
/// whose current content equals either the stock or the simulated values it carries, so a stale
/// payload cannot be applied twice or restore a foreign table.
///
/// Refuses presets whose stock tables are synthetic (the mod writes `*_STOCK` back when it turns off,
/// and the color matrices persist across power cycles) and Movie/Arrivederci presets that carry a
/// Color Mode base matrix the Film Sims payload cannot express.
pub fn emit_smod_v2(name: &str, target: &str, table: &CompiledTables) -> Result<Vec<u8>> {
    let layout = template_layout()?;
    let profile = known_target(target).ok_or_else(|| err(format!("unknown target {target}: expected a6400, a6100, or a6400_8257")))?;
    profile.require_known()?;
    if table.has_synthetic_stock() {
        return Err(err(format!(
            "{name}: the {target} stock tables are synthetic (no av-cam.bin hash). A .mod restores them on the \
             camera when it turns off; compile the preset against the real stock tables first."
        )));
    }
    if table.base_matrix.is_some() {
        return Err(err(format!(
            "{name} writes a Color Mode base matrix (EC record 31 / B8). The Film Sims payload targets the A0/A1/B2 \
             matrices; build that look with mods/arri_isp/arrivederci instead."
        )));
    }
    check_table("ec", table.ec.len(), 96)?;
    check_table("fc", table.fc.len(), 96)?;
    check_table("a0", table.a0.len(), 9)?;
    check_table("a1", table.a1.len(), 9)?;
    check_table("b2", table.b2.len(), 9)?;
    check_table("refadr", table.refadr.len(), 1215)?;
    if name.trim().is_empty() {
        return Err(err("the preset needs a name for the Mod Loader menu entry"));
    }
    if !name.is_ascii() {
        return Err(err(format!("{name}: the .mod name must be ASCII for the camera menu")));
    }
    let tag = crate::slug(name);
    if tag.len() > 31 {
        return Err(err(format!("{name}: the log tag {tag:?} exceeds 31 bytes")));
    }
    let log_path = format!("/tmp_bt/mods/{tag}.log");
    if log_path.len() > 63 {
        return Err(err(format!("{name}: the log path {log_path:?} exceeds 63 bytes")));
    }

    let mut code = TEMPLATE_BIN.to_vec();
    let at = |field: &str| layout.code_field(field);
    put_u32(&mut code, at("ec_gamma_pa")?, profile.ec_gamma_pa);
    put_u32(&mut code, at("fc_gamma_pa")?, profile.fc_gamma_pa);
    put_u32(&mut code, at("color_a0_pa")?, profile.color_a0_pa);
    put_u32(&mut code, at("color_a1_pa")?, profile.color_a1_pa);
    put_u32(&mut code, at("color_b2_pa")?, profile.color_b2_pa);
    put_u32(&mut code, at("cc_tuning_pa")?, profile.cc_tuning_pa);
    put_u32(&mut code, at("refadr0_pa")?, profile.refadr0_pa);
    if let Some(off) = layout.optional_code_field("oril_b8") {
        put_u32(&mut code, off, profile.oril_b8);
    }
    if let Some(off) = layout.optional_code_field("oril_bc") {
        put_u32(&mut code, off, profile.oril_bc);
    }
    put_bytes(&mut code, at("mod_tag")?, 32, tag.as_bytes())?;
    put_bytes(&mut code, at("mod_log_path")?, 64, log_path.as_bytes())?;
    write_u32s(&mut code, at("ec_stock")?, &table.stock_ec);
    write_u32s(&mut code, at("ec_sim")?, &table.ec);
    write_u16s(&mut code, at("fc_stock")?, &table.stock_fc);
    write_u16s(&mut code, at("fc_sim")?, &table.fc);
    write_i16s(&mut code, at("a0_stock")?, &table.stock_a0);
    write_i16s(&mut code, at("a0_sim")?, &table.a0);
    write_i16s(&mut code, at("a1_stock")?, &table.stock_a1);
    write_i16s(&mut code, at("a1_sim")?, &table.a1);
    write_i16s(&mut code, at("b2_stock")?, &table.stock_b2);
    write_i16s(&mut code, at("b2_sim")?, &table.b2);
    put_bytes(&mut code, at("refadr_sim")?, 1215, &table.refadr)?;

    let mut menu_name = [0u8; 32];
    let ascii = &name.as_bytes()[..name.len().min(MAX_NAME)];
    menu_name[..ascii.len()].copy_from_slice(ascii);

    let mut out = Vec::with_capacity(HEADER_LEN + code.len());
    out.extend(SMOD_MAGIC.to_le_bytes());
    out.extend(SMOD_VERSION.to_le_bytes());
    out.extend(FLAG_ACTION.to_le_bytes());
    out.extend(menu_name);
    out.extend((code.len() as u32).to_le_bytes());
    out.extend(fnv1a_32(&code).to_le_bytes());
    out.extend(0u32.to_le_bytes()); // bss_size: the template uses no writable state
    out.extend(layout.on_off.to_le_bytes());
    out.extend(layout.off_off.to_le_bytes());
    out.extend(0u32.to_le_bytes()); // no hooks: the loader calls the lifecycle entries
    out.extend(code);
    Ok(out)
}

fn write_u32s(bytes: &mut [u8], at: usize, values: &[u32]) {
    for (index, value) in values.iter().enumerate() {
        put_u32(bytes, at + index * 4, *value);
    }
}

fn write_u16s(bytes: &mut [u8], at: usize, values: &[u16]) {
    for (index, value) in values.iter().enumerate() {
        bytes[at + index * 2..at + index * 2 + 2].copy_from_slice(&value.to_le_bytes());
    }
}

fn write_i16s(bytes: &mut [u8], at: usize, values: &[i16]) {
    for (index, value) in values.iter().enumerate() {
        bytes[at + index * 2..at + index * 2 + 2].copy_from_slice(&value.to_le_bytes());
    }
}

// --------------------------------------------------------------------------------------------------
// Live Picker (`FilmSimulations.mod`)

#[derive(Deserialize)]
struct LiveTemplateRecord {
    schema: String,
    mod_bytes: usize,
    name: String,
    smod_flags: u32,
    hook_count: u32,
    bss_size: u32,
    on_off: String,
    off_off: String,
    code_offset: usize,
    code_len: usize,
    code_fnv1a_32: String,
    event_push_offset: String,
    resume_event_push_offset: String,
    payload: TemplatePayloadRecord,
}

/// Offset of the single hook record (target VA, prologue, trampoline) after the SMOD v2 header.
const LIVE_HOOK_OFFSET: usize = HEADER_LEN;
/// Prologue bytes inside a hook record: `u32 target, u8 len, u8 fixup, u8[2] pad, u8[16] orig`.
const HOOK_ORIG_AT: usize = 8;

/// Layout of the committed Live Picker skeleton, validated against the bytes it describes.
#[derive(Clone, Debug)]
pub struct LiveTemplateLayout {
    pub mod_bytes: usize,
    pub name: String,
    pub smod_flags: u32,
    pub hook_count: u32,
    pub bss_size: u32,
    pub on_off: u32,
    pub off_off: u32,
    pub code_offset: usize,
    pub code_len: usize,
    pub code_fnv1a_32: u32,
    pub payload_offset: usize,
    pub payload_size: usize,
    /// `EventManager::push` VA the skeleton's hook record was built for.
    pub hook_target_va: u32,
    /// The 12 prologue bytes the hook replaces.
    pub hook_orig_bytes: [u8; 12],
    /// Code offsets the RLC1 table relocates (one word: the trampoline resume address).
    pub reloc_words: Vec<u32>,
    pub event_push_offset: u32,
    pub resume_event_push_offset: usize,
    fields: BTreeMap<String, usize>,
}

impl LiveTemplateLayout {
    /// Absolute offset of a payload field inside the skeleton.
    pub fn code_field(&self, name: &str) -> Result<usize> {
        let offset = *self.fields.get(name).ok_or_else(|| err(format!("live payload has no {name} field")))?;
        if offset >= self.payload_size {
            return Err(err(format!("live payload field {name} at {offset} is outside {} bytes", self.payload_size)));
        }
        Ok(self.code_offset + self.payload_offset + offset)
    }

    /// Absolute offset of an optional payload field, `None` when the skeleton predates it.
    pub fn optional_code_field(&self, name: &str) -> Option<usize> {
        let offset = *self.fields.get(name)?;
        if offset >= self.payload_size {
            return None;
        }
        Some(self.code_offset + self.payload_offset + offset)
    }
}

fn load_live_layout() -> std::result::Result<LiveTemplateLayout, String> {
    let record: LiveTemplateRecord = serde_json::from_str(LIVE_TEMPLATE_JSON).map_err(|e| format!("live template record: {e}"))?;
    if record.schema != "bionz-live-picker-template/1" {
        return Err(format!("unknown live template schema {:?}", record.schema));
    }
    if record.mod_bytes != LIVE_TEMPLATE_MOD.len() {
        return Err(format!("live skeleton record says {} bytes, asset has {}", record.mod_bytes, LIVE_TEMPLATE_MOD.len()));
    }
    if record.smod_flags & FLAG_ACTION == 0 || record.smod_flags & FLAG_RELOC == 0 {
        return Err("the live skeleton must carry FLAG_ACTION and FLAG_RELOC".into());
    }
    if record.hook_count != 1 {
        return Err("the live skeleton must carry exactly one hook".into());
    }
    let code_end = record.code_offset + record.code_len;
    if code_end > LIVE_TEMPLATE_MOD.len() {
        return Err("the live skeleton's code runs past the file".into());
    }
    let code = &LIVE_TEMPLATE_MOD[record.code_offset..code_end];
    let checksum = parse_hex(&record.code_fnv1a_32).map_err(|e| e.to_string())?;
    if fnv1a_32(code) != checksum {
        return Err("the live skeleton's code does not match its recorded FNV-1a checksum".into());
    }
    // The relocation table sits after the code and must stay untouched by the packer.
    let trailer = &LIVE_TEMPLATE_MOD[code_end..];
    if trailer.len() < 12 {
        return Err("the live skeleton has no RLC1 relocation table".into());
    }
    let reloc_magic = u32::from_le_bytes(trailer[0..4].try_into().unwrap());
    if reloc_magic != 0x3143_4C52 {
        return Err("the live skeleton's relocation table magic is not RLC1".into());
    }
    let payload = &record.payload;
    if payload.offset + payload.size > record.code_len {
        return Err("the live payload runs past the code".into());
    }
    let magic = parse_hex(&payload.magic).map_err(|e| e.to_string())?;
    let at = record.code_offset + payload.offset;
    if LIVE_TEMPLATE_MOD[at..at + 4] != magic.to_le_bytes() {
        return Err("LIVE_PAYLOAD_MAGIC is not at the recorded offset".into());
    }
    let on_off = parse_hex(&record.on_off).map_err(|e| e.to_string())?;
    let off_off = parse_hex(&record.off_off).map_err(|e| e.to_string())?;
    if on_off & 1 == 0 || on_off as usize >= record.code_len {
        return Err(format!("live lifecycle entry {on_off:#x} is not a Thumb offset inside the code"));
    }
    let hook_target_va = u32::from_le_bytes(
        LIVE_TEMPLATE_MOD[LIVE_HOOK_OFFSET..LIVE_HOOK_OFFSET + 4].try_into().unwrap(),
    );
    let hook_orig_bytes: [u8; 12] = LIVE_TEMPLATE_MOD
        [LIVE_HOOK_OFFSET + HOOK_ORIG_AT..LIVE_HOOK_OFFSET + HOOK_ORIG_AT + 12]
        .try_into()
        .unwrap();
    let (nlib, nrel) = (
        u16::from_le_bytes(trailer[4..6].try_into().unwrap()) as usize,
        u16::from_le_bytes(trailer[6..8].try_into().unwrap()) as usize,
    );
    let reloc_at = 8 + nlib * 32;
    if nrel == 0 || trailer.len() < reloc_at + nrel * 4 + 4 {
        return Err("the live skeleton's relocation table is truncated".into());
    }
    let reloc_words = (0..nrel)
        .map(|i| u32::from_le_bytes(trailer[reloc_at + i * 4..reloc_at + i * 4 + 4].try_into().unwrap()))
        .collect::<Vec<u32>>();
    let event_push_offset = parse_hex(&record.event_push_offset).map_err(|e| e.to_string())?;
    let resume_event_push_offset = parse_hex(&record.resume_event_push_offset).map_err(|e| e.to_string())? as usize;
    let layout = LiveTemplateLayout {
        mod_bytes: record.mod_bytes,
        name: record.name,
        smod_flags: record.smod_flags,
        hook_count: record.hook_count,
        bss_size: record.bss_size,
        on_off,
        off_off,
        code_offset: record.code_offset,
        code_len: record.code_len,
        code_fnv1a_32: checksum,
        payload_offset: payload.offset,
        payload_size: payload.size,
        hook_target_va,
        hook_orig_bytes,
        reloc_words,
        event_push_offset,
        resume_event_push_offset,
        fields: payload.fields.clone(),
    };
    for name in [
        "ec_gamma_pa", "fc_gamma_pa", "color_a0_pa", "color_a1_pa", "color_b2_pa", "cc_tuning_pa", "refadr0_pa",
        "n_presets", "n_looks", "log_path", "names", "lut_idx",
        "ec_stock", "fc_stock", "a0_stock", "a1_stock", "b2_stock",
        "ec", "fc", "a0", "a1", "b2", "refadr",
        "oril_b8", "oril_bc", "osd_a_pa", "osd_b_pa",
    ] {
        if !layout.fields.contains_key(name) {
            return Err(format!("live payload has no {name} field"));
        }
    }
    Ok(layout)
}

/// The embedded Live Picker skeleton layout, validated once per process.
pub fn live_template_layout() -> Result<&'static LiveTemplateLayout> {
    static LAYOUT: OnceLock<std::result::Result<LiveTemplateLayout, String>> = OnceLock::new();
    match LAYOUT.get_or_init(load_live_layout) {
        Ok(layout) => Ok(layout),
        Err(message) => Err(err(message.clone())),
    }
}

/// The committed Live Picker skeleton (the bytes the packer clones).
pub fn live_template_mod() -> &'static [u8] {
    LIVE_TEMPLATE_MOD
}

/// Why a look cannot go into the Live Picker, or `None` when it can.
///
/// Shared by the app's library filter and `bionz-cli live-mod` so a folder export skips the same looks
/// in both places instead of failing the whole file.
pub fn live_picker_skip_reason(name: &str, table: &CompiledTables) -> Option<&'static str> {
    if table.base_matrix.is_some() {
        Some("Color Mode base matrix")
    } else if table.has_synthetic_stock() {
        Some("synthetic stock")
    } else if name.trim().is_empty() || !name.is_ascii() || name.len() > MAX_NAME {
        Some("name is not menu-safe ASCII")
    } else {
        None
    }
}

fn decode_hex_bytes(text: &str, len: usize) -> Result<Vec<u8>> {
    if text.len() != len * 2 {
        return Err(err(format!("{text:?} is {} hex characters, need {}", text.len(), len * 2)));
    }
    (0..len)
        .map(|i| u8::from_str_radix(&text[i * 2..i * 2 + 2], 16).map_err(|e| err(format!("{text:?}: {e}"))))
        .collect()
}

fn hex_string(bytes: &[u8]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

/// Absolute offset of a payload field the skeleton must declare.
fn at_optional(layout: &LiveTemplateLayout, field: &str) -> Result<usize> {
    layout.optional_code_field(field).ok_or_else(|| {
        err(format!(
            "the committed live skeleton payload has no {field}. Rebuild it with \
             mods/film_sims/live_picker/build_live_template_wsl.sh (or build_live_template_macos.sh) and commit \
             the .mod and .json assets."
        ))
    })
}

/// Point the skeleton's `event_push` hook and its trampoline resume address at the target build.
///
/// The committed skeleton carries the 8.2.6.0 `libObj.so` `EventManager::push` target, prologue and
/// resume address. Another build is accepted only when the profile carries the same 12 prologue
/// bytes at its own VA plus its own resume address; otherwise the packer refuses rather than ship a
/// mod whose hook would jump into the middle of a different function.
fn apply_target_hook(out: &mut [u8], layout: &LiveTemplateLayout, profile: &TargetAddrs) -> Result<()> {
    if profile.event_push_va == 0 {
        return Err(err(format!("{}: the target profile carries no EventManager::push VA", profile.key)));
    }
    if profile.event_push_orig_bytes.is_empty() {
        return Err(err(format!(
            "{}: the target profile carries no 12-byte EventManager::push prologue. The committed live skeleton's \
             hook replaces {} bytes at {:#x}; capture the target's libObj.so, verify the prologue, and set \
             event_push_orig_bytes and event_push_resume_va in the profile.",
            profile.key,
            hex_string(&layout.hook_orig_bytes),
            layout.hook_target_va
        )));
    }
    let want = decode_hex_bytes(profile.event_push_orig_bytes, 12)?;
    if want != layout.hook_orig_bytes {
        return Err(err(format!(
            "{}: the profile's EventManager::push prologue {} differs from the committed skeleton's {}; rebuild \
             mods/film_sims/live_picker with this target's hook.",
            profile.key,
            profile.event_push_orig_bytes,
            hex_string(&layout.hook_orig_bytes)
        )));
    }
    if profile.event_push_resume_va == 0 {
        return Err(err(format!(
            "{}: the target profile carries no EventManager::push resume address",
            profile.key
        )));
    }
    if layout.reloc_words.len() != 1 {
        return Err(err(format!(
            "the live skeleton relocates {} words; expected exactly one (the trampoline resume address)",
            layout.reloc_words.len()
        )));
    }
    let (tmpl, fix) = thumb_abs_template(profile.event_push_va, layout.event_push_offset, 12)?;
    put_u32(out, LIVE_HOOK_OFFSET, profile.event_push_va);
    out[LIVE_HOOK_OFFSET + 5] = fix;
    out[LIVE_HOOK_OFFSET + 24..LIVE_HOOK_OFFSET + 40].copy_from_slice(&tmpl);
    let reloc_off = (layout.reloc_words[0] & 0x00FF_FFFF) as usize;
    let resume_at = layout.code_offset + reloc_off;
    if resume_at + 4 > layout.code_offset + layout.code_len {
        return Err(err("the live skeleton's relocated resume word is outside the code"));
    }
    put_u32(out, resume_at, profile.event_push_resume_va);
    Ok(())
}

fn check_consistent_stock(looks: &[(String, CompiledTables)], context: &str) -> Result<()> {
    let stock = &looks[0].1;
    for (name, table) in looks.iter().skip(1) {
        if table.stock_ec != stock.stock_ec
            || table.stock_fc != stock.stock_fc
            || table.stock_a0 != stock.stock_a0
            || table.stock_a1 != stock.stock_a1
            || table.stock_b2 != stock.stock_b2
        {
            return Err(err(format!(
                "{name}: its stock tables differ from {}'s{context}",
                looks[0].0
            )));
        }
    }
    Ok(())
}

/// Default `FilmPost` `cfg[4]` for Fujifilm recipes: Halation Off (4), 100% mix (0),
/// Grain Off (0), High JPEG quality (0). Matches `frs_default_cfg` in `fuji_recipe_state.h`.
pub const DEFAULT_FILM_POST_CFG: [u8; 4] = [4, 0, 0, 0];

/// Parse optional `[film_post]` fields (`halation`, `halation_mix`, `grain`, `quality`) from a
/// recipe TOML string into a bounded 4-byte `FilmPost` config (`fuji_recipe_state.h` `FRS_*`).
pub fn film_post_cfg_for_recipe(recipe_toml: &str) -> [u8; 4] {
    let mut cfg = DEFAULT_FILM_POST_CFG;
    let mut in_section = false;
    for raw in recipe_toml.lines() {
        let line = raw.split('#').next().unwrap_or("").trim();
        if line.is_empty() {
            continue;
        }
        if line.starts_with('[') && line.ends_with(']') {
            in_section = line == "[film_post]";
            continue;
        }
        if !in_section {
            continue;
        }
        let Some((k, v)) = line.split_once('=') else { continue };
        let key = k.trim();
        let val = v.trim();
        let Ok(n) = val.parse::<u8>() else { continue };
        match key {
            "halation" if n <= 4 => cfg[0] = n,
            "halation_mix" if n <= 3 => cfg[1] = n,
            "grain" if n <= 4 => cfg[2] = n,
            "quality" if n <= 4 => cfg[3] = n,
            _ => {}
        }
    }
    cfg
}

fn write_live_film_post_cfgs(
    buf: &mut [u8],
    cfg_off: usize,
    cfgs: Option<&[[u8; 4]]>,
    n_looks: usize,
) -> Result<()> {
    let total_bytes = (LIVE_MAX_LOOKS + 1) * 4;
    if cfg_off + total_bytes > buf.len() {
        return Err(err("film_post_cfg exceeds live template buffer"));
    }
    buf[cfg_off..cfg_off + total_bytes].fill(0);
    buf[cfg_off..cfg_off + 4].copy_from_slice(&DEFAULT_FILM_POST_CFG);
    for slot in 1..=n_looks {
        let val = cfgs
            .and_then(|list| list.get(slot - 1))
            .copied()
            .unwrap_or(DEFAULT_FILM_POST_CFG);
        let at = cfg_off + slot * 4;
        buf[at..at + 4].copy_from_slice(&val);
    }
    Ok(())
}

fn write_live_names_and_lut_idx(
    buf: &mut [u8],
    names_off: usize,
    lut_idx_off: usize,
    looks: &[(String, CompiledTables)],
) -> Result<()> {
    // Slot 0 is "Stock (Off)"; slots 1.. are the looks in library order.
    for slot in 0..=looks.len() {
        let text = if slot == 0 { "Stock (Off)" } else { looks[slot - 1].0.as_str() };
        let text: String = text.chars().take(15).collect();
        put_bytes(buf, names_off + slot * 16, 16, text.as_bytes())?;
    }
    // Slot 0 is Stock (no RefAdr); the rest index `looks`. LIVE_MAX_SLOTS bytes are reserved.
    buf[lut_idx_off..lut_idx_off + LIVE_MAX_LOOKS + 1].fill(0);
    buf[lut_idx_off] = 0xFF; // -1: Stock, no RefAdr
    for slot in 1..=looks.len() {
        buf[lut_idx_off + slot] = (slot - 1) as u8;
    }
    Ok(())
}

fn write_inline_bank0(
    buf: &mut [u8],
    looks: &[(String, CompiledTables)],
    field_off: impl Fn(&str) -> Result<usize>,
) -> Result<()> {
    let stock = &looks[0].1;
    write_u32s(buf, field_off("ec_stock")?, &stock.stock_ec);
    write_u16s(buf, field_off("fc_stock")?, &stock.stock_fc);
    write_i16s(buf, field_off("a0_stock")?, &stock.stock_a0);
    write_i16s(buf, field_off("a1_stock")?, &stock.stock_a1);
    write_i16s(buf, field_off("b2_stock")?, &stock.stock_b2);
    let ec = field_off("ec")?;
    let fc = field_off("fc")?;
    let a0 = field_off("a0")?;
    let a1 = field_off("a1")?;
    let b2 = field_off("b2")?;
    let refadr = field_off("refadr")?;
    for (slot, (_, table)) in looks.iter().enumerate() {
        write_u32s(buf, ec + slot * 96 * 4, &table.ec);
        write_u16s(buf, fc + slot * 96 * 2, &table.fc);
        write_i16s(buf, a0 + slot * 9 * 2, &table.a0);
        write_i16s(buf, a1 + slot * 9 * 2, &table.a1);
        write_i16s(buf, b2 + slot * 9 * 2, &table.b2);
        put_bytes(buf, refadr + slot * 1215, 1215, &table.refadr)?;
    }
    Ok(())
}

/// `ILCE-6400`/`ILCE-6100` `FilmSimulations.mod` bytes carrying `looks` (1..=20).
///
/// The looks keep their library order: slot 0 of the picker is always "Stock (Off)", slots 1.. are
/// `looks`. Every look needs a table for the same body and the same stock tables, because the picker
/// writes one stock set when it returns to Off.
pub fn emit_live_smod_v2(target: &str, looks: &[(String, CompiledTables)]) -> Result<Vec<u8>> {
    emit_live_smod_v2_with_cfgs(target, looks, None)
}

/// Like [`emit_live_smod_v2`], optionally populating per-look `FilmPost` `cfg[4]` entries
/// (`cfgs.len() == looks.len()`, placed at `LP->film_post_cfg[1..=looks.len()]`).
pub fn emit_live_smod_v2_with_cfgs(
    target: &str,
    looks: &[(String, CompiledTables)],
    cfgs: Option<&[[u8; 4]]>,
) -> Result<Vec<u8>> {
    if let Some(c) = cfgs {
        if c.len() != looks.len() {
            return Err(err(format!(
                "film_post_cfg count {} does not match look count {}",
                c.len(),
                looks.len()
            )));
        }
    }
    let layout = live_template_layout()?;
    let profile = known_target(target).ok_or_else(|| err(format!("unknown target {target}: expected a6400, a6100, or a6400_8257")))?;
    if looks.is_empty() {
        return Err(err("the Live Picker needs at least one look"));
    }
    if looks.len() > LIVE_MAX_LOOKS {
        return Err(err(format!("the Live Picker carries at most {LIVE_MAX_LOOKS} looks, got {}", looks.len())));
    }
    for (name, table) in looks {
        if table.has_synthetic_stock() {
            return Err(err(format!(
                "{name}: the {target} stock tables are synthetic (no av-cam.bin hash). The picker writes them back when it \
                 returns to Off; compile the preset against the real stock tables first."
            )));
        }
        if table.base_matrix.is_some() {
            return Err(err(format!(
                "{name} writes a Color Mode base matrix (EC record 31 / B8). The Live Picker payload targets the A0/A1/B2 \
                 matrices; build that look with mods/arri_isp/arrivederci instead."
            )));
        }
        if !name.is_ascii() {
            return Err(err(format!("{name}: the picker shows ASCII names only")));
        }
        check_table("ec", table.ec.len(), 96)?;
        check_table("fc", table.fc.len(), 96)?;
        check_table("a0", table.a0.len(), 9)?;
        check_table("a1", table.a1.len(), 9)?;
        check_table("b2", table.b2.len(), 9)?;
        check_table("refadr", table.refadr.len(), 1215)?;
        if name.trim().is_empty() {
            return Err(err("every look needs a name for the picker banner"));
        }
    }
    check_consistent_stock(
        looks,
        ". The picker stores one stock set; export presets compiled against the same av-cam.bin.",
    )?;
    if LIVE_LOG_PATH.len() > 63 {
        return Err(err("the Live Picker log path exceeds 63 bytes"));
    }

    let mut out = LIVE_TEMPLATE_MOD.to_vec();
    let mut menu_name = [0u8; 32];
    let ascii = &layout.name.as_bytes()[..layout.name.len().min(MAX_NAME)];
    menu_name[..ascii.len()].copy_from_slice(ascii);
    out[12..44].copy_from_slice(&menu_name);

    // The hook, the payload identity and the ISP addresses all come from the target profile: a
    // `.mod` for another build must never keep the 8.2.6.0 hook bytes or a zero address.
    apply_target_hook(&mut out, layout, &profile)?;
    for (field, value) in [
        ("oril_b8", profile.oril_b8),
        ("oril_bc", profile.oril_bc),
        ("osd_a_pa", profile.osd_a_pa),
        ("osd_b_pa", profile.osd_b_pa),
    ] {
        put_u32(&mut out, at_optional(layout, field)?, value);
    }
    profile.require_known()?;

    let at = |field: &str| layout.code_field(field);
    put_u32(&mut out, at("ec_gamma_pa")?, profile.ec_gamma_pa);
    put_u32(&mut out, at("fc_gamma_pa")?, profile.fc_gamma_pa);
    put_u32(&mut out, at("color_a0_pa")?, profile.color_a0_pa);
    put_u32(&mut out, at("color_a1_pa")?, profile.color_a1_pa);
    put_u32(&mut out, at("color_b2_pa")?, profile.color_b2_pa);
    put_u32(&mut out, at("cc_tuning_pa")?, profile.cc_tuning_pa);
    put_u32(&mut out, at("refadr0_pa")?, profile.refadr0_pa);
    put_u32(&mut out, at("n_presets")?, looks.len() as u32 + 1);
    put_u32(&mut out, at("n_looks")?, looks.len() as u32);
    put_bytes(&mut out, at("log_path")?, 64, LIVE_LOG_PATH.as_bytes())?;

    write_live_names_and_lut_idx(&mut out, at("names")?, at("lut_idx")?, looks)?;
    write_inline_bank0(&mut out, looks, at)?;
    if let Some(cfg_off) = layout.optional_code_field("film_post_cfg") {
        write_live_film_post_cfgs(&mut out, cfg_off, cfgs, looks.len())?;
    }

    let checksum = fnv1a_32(&out[layout.code_offset..layout.code_offset + layout.code_len]);
    out[48..52].copy_from_slice(&checksum.to_le_bytes());
    Ok(out)
}

/// One camera/firmware target's compiled look list for [`emit_universal_live_smod_v2`].
pub struct UniversalTargetLooks<'a> {
    pub target: &'a str,
    pub looks: Vec<(String, CompiledTables)>,
}

fn thumb_abs_template(lib_off: u32, entry_off: u32, length: usize) -> Result<([u8; 16], u8)> {
    let mut tmpl = [0u8; 16];
    let fix: u8;
    if lib_off % 4 == 0 {
        tmpl[..8].copy_from_slice(&[0xdf, 0xf8, 0x04, 0xf0, 0x00, 0xbf, 0x00, 0xbf]);
        tmpl[8..12].copy_from_slice(&entry_off.to_le_bytes());
        fix = 8;
    } else if lib_off % 4 == 2 {
        tmpl[..6].copy_from_slice(&[0x00, 0xbf, 0xdf, 0xf8, 0x00, 0xf0]);
        tmpl[6..10].copy_from_slice(&entry_off.to_le_bytes());
        fix = 6;
    } else {
        return Err(err("hook offset must be halfword aligned"));
    }
    if length < 10 || length > 16 {
        return Err(err(format!("invalid hook length {length}")));
    }
    Ok((tmpl, fix))
}

fn write_bank_tables(buf: &mut [u8], base: usize, looks: &[(String, CompiledTables)]) -> Result<()> {
    let stock = &looks[0].1;
    let mut off = base;
    write_u32s(buf, off, &stock.stock_ec);
    off += 96 * 4;
    write_u16s(buf, off, &stock.stock_fc);
    off += 96 * 2;
    write_i16s(buf, off, &stock.stock_a0);
    off += 9 * 2;
    write_i16s(buf, off, &stock.stock_a1);
    off += 9 * 2;
    write_i16s(buf, off, &stock.stock_b2);
    off += 9 * 2;
    // Align to 4 for uint32_t ec[20][96]
    off = (off + 3) & !3;
    for (slot, (_, t)) in looks.iter().enumerate() {
        write_u32s(buf, off + slot * 96 * 4, &t.ec);
    }
    off += LIVE_MAX_LOOKS * 96 * 4;
    for (slot, (_, t)) in looks.iter().enumerate() {
        write_u16s(buf, off + slot * 96 * 2, &t.fc);
    }
    off += LIVE_MAX_LOOKS * 96 * 2;
    for (slot, (_, t)) in looks.iter().enumerate() {
        write_i16s(buf, off + slot * 9 * 2, &t.a0);
    }
    off += LIVE_MAX_LOOKS * 9 * 2;
    for (slot, (_, t)) in looks.iter().enumerate() {
        write_i16s(buf, off + slot * 9 * 2, &t.a1);
    }
    off += LIVE_MAX_LOOKS * 9 * 2;
    for (slot, (_, t)) in looks.iter().enumerate() {
        write_i16s(buf, off + slot * 9 * 2, &t.b2);
    }
    off += LIVE_MAX_LOOKS * 9 * 2;
    for (slot, (_, t)) in looks.iter().enumerate() {
        put_bytes(buf, off + slot * 1215, 1215, &t.refadr)?;
    }
    Ok(())
}

/// Emit one universal `FilmSimulations.mod` carrying `LVT1` + `TGT1` for multiple camera targets.
pub fn emit_universal_live_smod_v2(targets: &[UniversalTargetLooks<'_>]) -> Result<Vec<u8>> {
    emit_universal_live_smod_v2_with_cfgs(targets, None)
}

/// Like [`emit_universal_live_smod_v2`], optionally populating per-look `FilmPost` `cfg[4]` entries.
pub fn emit_universal_live_smod_v2_with_cfgs(
    targets: &[UniversalTargetLooks<'_>],
    cfgs: Option<&[[u8; 4]]>,
) -> Result<Vec<u8>> {
    if targets.is_empty() || targets.len() > 16 {
        return Err(err(format!("universal live mod supports 1..16 targets, got {}", targets.len())));
    }
    let layout = live_template_layout()?;
    if LIVE_LOG_PATH.len() > 63 {
        return Err(err("the Live Picker log path exceeds 63 bytes"));
    }

    let first_looks = &targets[0].looks;
    if let Some(c) = cfgs {
        if c.len() != first_looks.len() {
            return Err(err(format!(
                "film_post_cfg count {} does not match look count {}",
                c.len(),
                first_looks.len()
            )));
        }
    }
    if first_looks.is_empty() || first_looks.len() > LIVE_MAX_LOOKS {
        return Err(err(format!("Live Picker takes 1..={LIVE_MAX_LOOKS} looks, got {}", first_looks.len())));
    }

    let mut profiles = Vec::with_capacity(targets.len());
    let mut bank_indices = Vec::with_capacity(targets.len());
    let mut banks: Vec<&Vec<(String, CompiledTables)>> = Vec::new();
    let mut seen_oril: Vec<(u32, u32)> = Vec::with_capacity(targets.len());

    for t in targets {
        let profile = known_target(t.target).ok_or_else(|| err(format!("unknown target {:?}", t.target)))?;
        profile.require_known()?;
        if profile.oril_b8 == 0 && profile.oril_bc == 0 {
            return Err(err(format!("target {:?} has (0, 0) ORIL signature", t.target)));
        }
        if seen_oril.contains(&(profile.oril_b8, profile.oril_bc)) {
            return Err(err(format!(
                "target {:?} duplicates ORIL signature ({:#010x}, {:#010x})",
                t.target, profile.oril_b8, profile.oril_bc
            )));
        }
        seen_oril.push((profile.oril_b8, profile.oril_bc));
        if profile.event_push_orig_bytes.is_empty() {
            return Err(err(format!("target {:?} has no 12-byte EventManager::push prologue", t.target)));
        }
        let orig_bytes = decode_hex_bytes(profile.event_push_orig_bytes, 12)?;
        if orig_bytes != layout.hook_orig_bytes {
            return Err(err(format!("target {:?} prologue differs from committed skeleton", t.target)));
        }
        if profile.event_push_va < REF_LIBOBJ_BASE || profile.event_push_resume_va < REF_LIBOBJ_BASE {
            return Err(err(format!("target {:?} EventManager::push VA below REF_LIBOBJ_BASE", t.target)));
        }
        if t.looks.len() != first_looks.len() {
            return Err(err(format!("target {:?} look count differs from {}", t.target, targets[0].target)));
        }
        for (idx, (name, table)) in t.looks.iter().enumerate() {
            if name != &first_looks[idx].0 {
                return Err(err(format!("target {:?} look[{idx}] name differs from {}", t.target, targets[0].target)));
            }
            if let Some(reason) = live_picker_skip_reason(name, table) {
                return Err(err(format!("{name}: {reason}")));
            }
        }
        check_consistent_stock(&t.looks, &format!(" within target {:?}", t.target))?;
        let bank_idx = banks
            .iter()
            .position(|b| {
                b.iter().zip(t.looks.iter()).all(|((_, a), (_, c))| {
                    a.stock_ec == c.stock_ec && a.stock_fc == c.stock_fc
                        && a.stock_a0 == c.stock_a0 && a.stock_a1 == c.stock_a1
                        && a.stock_b2 == c.stock_b2 && a.ec == c.ec && a.fc == c.fc
                        && a.a0 == c.a0 && a.a1 == c.a1 && a.b2 == c.b2 && a.refadr == c.refadr
                })
            })
            .unwrap_or_else(|| {
                banks.push(&t.looks);
                banks.len() - 1
            });
        if banks.len() > 4 {
            return Err(err("universal live mod supports at most 4 distinct sensor banks"));
        }
        profiles.push(profile);
        bank_indices.push(bank_idx as u32);
    }

    // Start from the skeleton's .text slice only (no header hook record, no RLC1 trailer).
    let mut code = LIVE_TEMPLATE_MOD[layout.code_offset..layout.code_offset + layout.code_len].to_vec();
    let payload_off = layout.payload_offset;
    let pf = |field: &str| -> Result<usize> {
        let off = layout.code_field(field)?;
        Ok(off - layout.code_offset)
    };

    put_u32(&mut code, pf("n_presets")?, first_looks.len() as u32 + 1);
    put_u32(&mut code, pf("n_looks")?, first_looks.len() as u32);
    put_bytes(&mut code, pf("log_path")?, 64, LIVE_LOG_PATH.as_bytes())?;

    write_live_names_and_lut_idx(&mut code, pf("names")?, pf("lut_idx")?, first_looks)?;

    // Bank 0 into inline LVL1 arrays; any extra distinct sensor banks appended to code.
    let bank0 = banks[0];
    write_inline_bank0(&mut code, bank0, pf)?;

    // Extra banks (bank_idx >= 1), 4-byte aligned, sized as struct live_sensor_bank.
    let stock_aligned = (96 * 4 + 96 * 2 + 27 * 2 + 3) & !3;
    let bank_byte_size = (stock_aligned + LIVE_MAX_LOOKS * (96 * 4 + 96 * 2 + 27 * 2 + 1215) + 3) & !3;
    let mut bank_offs = [0u32; 4];
    for (bi, bank) in banks.iter().enumerate().skip(1) {
        while code.len() % 4 != 0 {
            code.push(0);
        }
        let start = code.len();
        code.resize(start + bank_byte_size, 0);
        write_bank_tables(&mut code, start, bank)?;
        bank_offs[bi] = (start - payload_off) as u32;
    }
    while code.len() % 4 != 0 {
        code.push(0);
    }
    if code.len() + layout.bss_size as usize > 1024 * 1024 {
        return Err(err("universal live mod exceeds 1 MiB MLV2 cap"));
    }
    if let Some(bss_rel_at) = layout.optional_code_field("bss_rel_off") {
        let bss_rel = (code.len() - payload_off) as u32;
        put_u32(&mut code, bss_rel_at - layout.code_offset, bss_rel);
    }
    if let Some(cfg_at) = layout.optional_code_field("film_post_cfg") {
        write_live_film_post_cfgs(&mut code, cfg_at - layout.code_offset, cfgs, first_looks.len())?;
    }

    // Populate LVT1 tail inside live_payload.
    put_u32(&mut code, pf("tgt_magic")?, LVT1_MAGIC);
    put_u32(&mut code, pf("n_targets")?, profiles.len() as u32);
    put_u32(&mut code, pf("n_banks")?, banks.len() as u32);
    let boff = pf("bank_off")?;
    for i in 0..4 {
        put_u32(&mut code, boff + i * 4, bank_offs[i]);
    }
    let tbase = pf("targets")?;
    for (ti, p) in profiles.iter().enumerate() {
        let row = tbase + ti * 48;
        for (j, w) in [
            p.oril_b8, p.oril_bc, p.ec_gamma_pa, p.fc_gamma_pa,
            p.color_a0_pa, p.color_a1_pa, p.color_b2_pa, p.cc_tuning_pa,
            p.refadr0_pa, p.osd_a_pa, p.osd_b_pa, bank_indices[ti],
        ].iter().enumerate() {
            put_u32(&mut code, row + j * 4, *w);
        }
    }

    // Build 68-byte SMOD v2 header (hook_count = 0, FLAG_ACTION | FLAG_TARGETS).
    let mut out = Vec::with_capacity(HEADER_LEN + code.len() + 512);
    out.extend_from_slice(&SMOD_MAGIC.to_le_bytes());
    out.extend_from_slice(&SMOD_VERSION.to_le_bytes());
    out.extend_from_slice(&(FLAG_ACTION | FLAG_TARGETS).to_le_bytes());
    let mut menu_name = [0u8; 32];
    let ascii = &layout.name.as_bytes()[..layout.name.len().min(MAX_NAME)];
    menu_name[..ascii.len()].copy_from_slice(ascii);
    out.extend_from_slice(&menu_name);
    out.extend_from_slice(&(code.len() as u32).to_le_bytes());
    out.extend_from_slice(&fnv1a_32(&code).to_le_bytes());
    out.extend_from_slice(&layout.bss_size.to_le_bytes());
    out.extend_from_slice(&layout.on_off.to_le_bytes());
    out.extend_from_slice(&layout.off_off.to_le_bytes());
    out.extend_from_slice(&0u32.to_le_bytes()); // hook_count = 0
    out.extend_from_slice(&code);

    // Build TGT1 trailer.
    let mut tgt = Vec::new();
    tgt.extend_from_slice(&TARGET_MAGIC.to_le_bytes());
    tgt.extend_from_slice(&(profiles.len() as u16).to_le_bytes());
    tgt.extend_from_slice(&0u16.to_le_bytes());
    tgt.extend_from_slice(&LIVE_TARGET_IDX_BSS_OFF.to_le_bytes());
    tgt.extend_from_slice(&0u32.to_le_bytes());
    let mut lib_name = [0u8; 24];
    lib_name[..9].copy_from_slice(b"libObj.so");
    for p in &profiles {
        let lib_off = p.event_push_va - REF_LIBOBJ_BASE;
        let resume_off = p.event_push_resume_va - REF_LIBOBJ_BASE;
        let (tmpl, fix) = thumb_abs_template(lib_off, layout.event_push_offset, 12)?;
        tgt.extend_from_slice(&p.oril_b8.to_le_bytes());
        tgt.extend_from_slice(&p.oril_bc.to_le_bytes());
        tgt.push(1); // hook_count
        tgt.push(1); // patch_count
        tgt.extend_from_slice(&0u16.to_le_bytes());
        // SmodTargetHook (64 B)
        tgt.extend_from_slice(&lib_name);
        tgt.extend_from_slice(&lib_off.to_le_bytes());
        tgt.push(12);
        tgt.push(fix);
        tgt.extend_from_slice(&0u16.to_le_bytes());
        tgt.extend_from_slice(&layout.hook_orig_bytes);
        tgt.extend_from_slice(&[0u8; 4]);
        tgt.extend_from_slice(&tmpl);
        // SmodTargetWord (32 B): patch live_resume_event_push
        tgt.extend_from_slice(&(layout.resume_event_push_offset as u32).to_le_bytes());
        tgt.extend_from_slice(&lib_name);
        tgt.extend_from_slice(&resume_off.to_le_bytes());
    }
    tgt.extend_from_slice(&fnv1a_32(&tgt).to_le_bytes());
    out.extend_from_slice(&tgt);
    Ok(out)
}

/// The `.mod` file name Mod Loader v2 accepts: `CamelCaseLook.mod` (ASCII, at most 47 characters).
pub fn mod_filename(name: &str) -> String {
    let mut out = String::new();
    let mut start = true;
    for ch in name.chars() {
        if ch.is_ascii_alphanumeric() {
            if start {
                out.push(ch.to_ascii_uppercase());
                start = false;
            } else {
                out.push(ch);
            }
        } else {
            start = true;
        }
    }
    if out.is_empty() {
        out.push_str("CustomSim");
    }
    out.truncate(43);
    format!("{out}.mod")
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::load_bzlook;
    use std::path::PathBuf;
    fn preset(name: &str) -> crate::Bzlook {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../../mods/film_sims/presets");
        load_bzlook(&root.join(format!("{name}.bzlook"))).unwrap()
    }

    fn table_of(name: &str, target: &str) -> CompiledTables {
        preset(name).compiled.iter().find(|(k, _)| k == target).unwrap().1.clone()
    }

    fn header(blob: &[u8]) -> (u32, u32, u32, [u8; 32], u32, u32, u32, u32, u32, u32) {
        let name: [u8; 32] = blob[12..44].try_into().unwrap();
        (
            u32::from_le_bytes(blob[0..4].try_into().unwrap()),
            u32::from_le_bytes(blob[4..8].try_into().unwrap()),
            u32::from_le_bytes(blob[8..12].try_into().unwrap()),
            name,
            u32::from_le_bytes(blob[44..48].try_into().unwrap()),
            u32::from_le_bytes(blob[48..52].try_into().unwrap()),
            u32::from_le_bytes(blob[52..56].try_into().unwrap()),
            u32::from_le_bytes(blob[56..60].try_into().unwrap()),
            u32::from_le_bytes(blob[60..64].try_into().unwrap()),
            u32::from_le_bytes(blob[64..68].try_into().unwrap()),
        )
    }

    fn payload_u32(blob: &[u8], field: &str) -> u32 {
        let layout = template_layout().unwrap();
        let at = HEADER_LEN + layout.code_field(field).unwrap();
        u32::from_le_bytes(blob[at..at + 4].try_into().unwrap())
    }

    #[test]
    fn template_layout_matches_the_blob() {
        let layout = template_layout().unwrap();
        assert_eq!(layout.code_len, template_code().len());
        assert_eq!(fnv1a_32(template_code()), layout.code_fnv1a_32);
        assert_eq!(layout.on_off & 1, 1, "sim_life must be a Thumb entry");
        assert_eq!(layout.payload_size, 2612, "payload is the documented SimPayload");
        let magic = &template_code()[layout.payload_offset..layout.payload_offset + 4];
        assert_eq!(magic, &0x4B4C_5A42u32.to_le_bytes());
    }

    #[test]
    fn emitted_mod_has_a_valid_smod_v2_header_and_code_checksum() {
        let table = table_of("classic-chrome", "a6400");
        let blob = emit_smod_v2("Classic Chrome", "a6400", &table).unwrap();
        let (magic, version, flags, name, code_len, checksum, bss, on_off, off_off, hooks) = header(&blob);
        assert_eq!(magic, SMOD_MAGIC);
        assert_eq!(version, 2);
        assert_eq!(flags, FLAG_ACTION);
        assert_eq!(&name[..14], b"Classic Chrome");
        assert_eq!(code_len as usize, template_code().len());
        assert_eq!(bss, 0);
        assert_eq!(hooks, 0);
        assert_eq!(off_off, on_off);
        assert_eq!(on_off & 1, 1);
        assert!(on_off < code_len);
        let code = &blob[HEADER_LEN..];
        assert_eq!(code.len(), code_len as usize);
        assert_eq!(fnv1a_32(code), checksum);
        assert_eq!(blob.len(), HEADER_LEN + code_len as usize);
    }

    #[test]
    fn both_targets_carry_their_own_physical_addresses() {
        let table = table_of("classic-chrome", "a6400");
        for target in ["a6400", "a6100"] {
            let blob = emit_smod_v2("Classic Chrome", target, &table).unwrap();
            let profile = known_target(target).unwrap();
            assert_eq!(payload_u32(&blob, "ec_gamma_pa"), profile.ec_gamma_pa, "{target} EC");
            assert_eq!(payload_u32(&blob, "fc_gamma_pa"), profile.fc_gamma_pa, "{target} FC");
            assert_eq!(payload_u32(&blob, "color_a0_pa"), profile.color_a0_pa, "{target} A0");
            assert_eq!(payload_u32(&blob, "color_a1_pa"), profile.color_a1_pa, "{target} A1");
            assert_eq!(payload_u32(&blob, "color_b2_pa"), profile.color_b2_pa, "{target} B2");
            assert_eq!(payload_u32(&blob, "cc_tuning_pa"), profile.cc_tuning_pa, "{target} CC");
            assert_eq!(payload_u32(&blob, "refadr0_pa"), profile.refadr0_pa, "{target} RefAdr");
        }
        assert_ne!(known_target("a6400").unwrap().ec_gamma_pa, known_target("a6100").unwrap().ec_gamma_pa);
    }

    #[test]
    fn tables_and_tag_land_in_the_payload() {
        let table = table_of("gold-200", "a6400");
        let blob = emit_smod_v2("Gold 200", "a6400", &table).unwrap();
        let layout = template_layout().unwrap();
        let code = &blob[HEADER_LEN..];
        let read = |field: &str| layout.code_field(field).unwrap();
        let ec_stock = read("ec_stock");
        for (index, value) in table.stock_ec.iter().enumerate() {
            let at = ec_stock + index * 4;
            assert_eq!(u32::from_le_bytes(code[at..at + 4].try_into().unwrap()), *value);
        }
        let ec_sim = read("ec_sim");
        for (index, value) in table.ec.iter().enumerate() {
            let at = ec_sim + index * 4;
            assert_eq!(u32::from_le_bytes(code[at..at + 4].try_into().unwrap()), *value);
        }
        let a0 = read("a0_sim");
        for (index, value) in table.a0.iter().enumerate() {
            let at = a0 + index * 2;
            assert_eq!(i16::from_le_bytes(code[at..at + 2].try_into().unwrap()), *value);
        }
        let refadr = read("refadr_sim");
        assert_eq!(&code[refadr..refadr + 1215], &table.refadr[..]);
        let tag = read("mod_tag");
        assert_eq!(&code[tag..tag + 5], b"gold_");
        let log = read("mod_log_path");
        assert_eq!(&code[log..log + 23], b"/tmp_bt/mods/gold_200.l");
        assert!(fnv1a_32(template_code()) != fnv1a_32(&blob[HEADER_LEN..]), "patched code must not keep the template checksum");
    }

    #[test]
    fn synthetic_stock_is_refused() {
        let mut table = table_of("classic-chrome", "a6400");
        table.flags |= 1;
        table.avcam_sha256 = [0u8; 32];
        assert!(table.has_synthetic_stock());
        let message = emit_smod_v2("Classic Chrome", "a6400", &table).unwrap_err().to_string();
        assert!(message.contains("synthetic"), "{message}");
    }

    #[test]
    fn base_matrix_and_unknown_targets_are_refused() {
        let mut table = table_of("classic-chrome", "a6400");
        table.base_matrix = Some([1024, 0, 0, 0, 1024, 0, 0, 0, 1024].to_vec());
        assert!(emit_smod_v2("Classic Chrome", "a6400", &table).unwrap_err().to_string().contains("base matrix"));
        table.base_matrix = None;
        assert!(emit_smod_v2("Classic Chrome", "a7s", &table).is_err());
        assert!(emit_smod_v2("", "a6400", &table).is_err());
        assert!(emit_smod_v2("Clássico", "a6400", &table).is_err(), "non-ASCII names are refused");
    }

    #[test]
    fn every_shipped_preset_emits_a_mod_for_both_bodies() {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../../mods/film_sims/presets");
        let mut count = 0;
        for entry in std::fs::read_dir(&root).unwrap().flatten() {
            let path = entry.path();
            if !path.extension().is_some_and(|e| e.eq_ignore_ascii_case("bzlook")) {
                continue;
            }
            let look = load_bzlook(&path).unwrap();
            for (target, table) in &look.compiled {
                let blob = emit_smod_v2(&look.meta.name, target, table).unwrap_or_else(|e| panic!("{}: {e}", look.meta.name));
                let (magic, version, ..) = header(&blob);
                assert_eq!((magic, version), (SMOD_MAGIC, 2));
                assert_eq!(payload_u32(&blob, "ec_gamma_pa"), known_target(target).unwrap().ec_gamma_pa);
                count += 1;
            }
        }
        assert_eq!(count, 26, "13 presets x 2 bodies");
    }

    #[test]
    fn mod_filename_is_loader_safe() {
        assert_eq!(mod_filename("Classic Chrome"), "ClassicChrome.mod");
        assert_eq!(mod_filename("ACROS B&W"), "ACROSBW.mod");
        assert_eq!(mod_filename("Eterna Bleach Bypass"), "EternaBleachBypass.mod");
        assert_eq!(mod_filename("Portra 400"), "Portra400.mod");
        assert_eq!(mod_filename("***"), "CustomSim.mod");
        for name in ["Classic Chrome", "Eterna Bleach Bypass", "Vision3 800T"] {
            let file = mod_filename(name);
            assert!(file.len() <= 47 && file.ends_with(".mod"));
            assert!(file.chars().next().unwrap().is_ascii_alphanumeric());
            assert!(file.chars().all(|c| c.is_ascii_alphanumeric() || c == '.' || c == '_' || c == '-'));
        }
    }

    // ----------------------------------------------------------------------------------------------
    // Live Picker

    fn shipped_looks(target: &str) -> Vec<(String, CompiledTables)> {
        let root = PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("../../../../mods/film_sims/presets");
        let mut paths: Vec<PathBuf> = std::fs::read_dir(&root)
            .unwrap()
            .flatten()
            .map(|e| e.path())
            .filter(|p| p.extension().is_some_and(|e| e.eq_ignore_ascii_case("bzlook")))
            .collect();
        paths.sort();
        paths
            .iter()
            .map(|path| {
                let look = load_bzlook(path).unwrap();
                let table = look.compiled.iter().find(|(k, _)| k == target).expect("table").1.clone();
                (look.meta.name.clone(), table)
            })
            .collect()
    }

    fn live_u32(blob: &[u8], field: &str) -> u32 {
        let layout = live_template_layout().unwrap();
        let at = layout.code_field(field).unwrap();
        u32::from_le_bytes(blob[at..at + 4].try_into().unwrap())
    }

    fn live_bytes<'a>(blob: &'a [u8], field: &str, width: usize) -> &'a [u8] {
        let layout = live_template_layout().unwrap();
        let at = layout.code_field(field).unwrap();
        &blob[at..at + width]
    }

    #[test]
    fn live_template_keeps_its_hook_bss_and_relocation_table() {
        let layout = live_template_layout().unwrap();
        let blob = live_template_mod();
        assert_eq!(layout.mod_bytes, blob.len());
        assert_eq!(layout.hook_count, 1);
        assert_eq!(layout.bss_size, 56);
        assert_eq!(layout.smod_flags, FLAG_ACTION | FLAG_RELOC);
        assert_eq!(layout.off_off, 0, "the picker only runs on ON");
        assert_eq!(layout.on_off & 1, 1);
        let code = &blob[layout.code_offset..layout.code_offset + layout.code_len];
        assert_eq!(fnv1a_32(code), layout.code_fnv1a_32);
        // RLC1: the trampoline's resume address in libObj, and nothing else.
        let trailer = &blob[layout.code_offset + layout.code_len..];
        assert_eq!(&trailer[0..4], b"RLC1");
        let (nlib, nrel) = (u16::from_le_bytes(trailer[4..6].try_into().unwrap()), u16::from_le_bytes(trailer[6..8].try_into().unwrap()));
        assert_eq!((nlib, nrel), (1, 1));
        let table_len = 8 + nlib as usize * 32 + nrel as usize * 4;
        let expected = u32::from_le_bytes(trailer[table_len..table_len + 4].try_into().unwrap());
        assert_eq!(fnv1a_32(&trailer[..table_len]), expected);
        assert_eq!(trailer.len(), table_len + 4, "no submenu table in the Live Picker");
    }

    #[test]
    fn live_picker_mod_carries_every_look_for_both_bodies() {
        for target in ["a6400", "a6100"] {
            let looks = shipped_looks(target);
            assert_eq!(looks.len(), 13);
            let blob = emit_live_smod_v2(target, &looks).unwrap();
            let layout = live_template_layout().unwrap();
            let (magic, version, flags, name, code_len, checksum, bss, on_off, off_off, hooks) = header(&blob);
            assert_eq!((magic, version), (SMOD_MAGIC, 2));
            assert_eq!(flags, FLAG_ACTION | FLAG_RELOC);
            assert_eq!(&name[..16], b"Film Simulations");
            assert_eq!(code_len as usize, layout.code_len);
            assert_eq!(bss, 56);
            assert_eq!(hooks, 1);
            assert_eq!((on_off, off_off), (layout.on_off, 0));
            assert_eq!(blob.len(), layout.mod_bytes);
            assert_eq!(fnv1a_32(&blob[layout.code_offset..layout.code_offset + layout.code_len]), checksum);

            let profile = known_target(target).unwrap();
            assert_eq!(live_u32(&blob, "ec_gamma_pa"), profile.ec_gamma_pa);
            assert_eq!(live_u32(&blob, "fc_gamma_pa"), profile.fc_gamma_pa);
            assert_eq!(live_u32(&blob, "color_a0_pa"), profile.color_a0_pa);
            assert_eq!(live_u32(&blob, "color_a1_pa"), profile.color_a1_pa);
            assert_eq!(live_u32(&blob, "color_b2_pa"), profile.color_b2_pa);
            assert_eq!(live_u32(&blob, "cc_tuning_pa"), profile.cc_tuning_pa);
            assert_eq!(live_u32(&blob, "refadr0_pa"), profile.refadr0_pa);
            assert_eq!(live_u32(&blob, "n_presets"), 14);
            assert_eq!(live_u32(&blob, "n_looks"), 13);

            let names = live_bytes(&blob, "names", 16 * (LIVE_MAX_LOOKS + 1));
            assert_eq!(&names[..16], b"Stock (Off)\0\0\0\0\0");
            for (index, (look, _)) in looks.iter().enumerate() {
                let slot = &names[(index + 1) * 16..(index + 2) * 16];
                let text = std::str::from_utf8(&slot[..15]).unwrap().trim_end_matches('\0');
                assert_eq!(text, &look.chars().take(15).collect::<String>()[..], "slot {} name", index + 1);
            }
            let lut = live_bytes(&blob, "lut_idx", LIVE_MAX_LOOKS + 1);
            assert_eq!(lut[0], 0xFF, "Stock has no RefAdr");
            for index in 1..=12usize {
                assert_eq!(lut[index], (index - 1) as u8);
            }
            let stock = &looks[0].1;
            assert_eq!(live_bytes(&blob, "ec_stock", 384), pack_u32_bytes(&stock.stock_ec).as_slice());
            let ec_at = live_template_layout().unwrap().code_field("ec").unwrap();
            for (index, (name, table)) in looks.iter().enumerate() {
                assert_eq!(&blob[ec_at + index * 384..ec_at + index * 384 + 384], pack_u32_bytes(&table.ec).as_slice(), "{name} EC");
            }
            let refadr_at = live_template_layout().unwrap().code_field("refadr").unwrap();
            for (index, (name, table)) in looks.iter().enumerate() {
                assert_eq!(&blob[refadr_at + index * 1215..refadr_at + index * 1215 + 1215], &table.refadr[..], "{name} RefAdr");
            }
            assert!(fnv1a_32(live_template_mod()) != checksum, "the payload was written");
        }
    }

    fn pack_u32_bytes(values: &[u32]) -> Vec<u8> {
        values.iter().flat_map(|v| v.to_le_bytes()).collect()
    }

    #[test]
    fn live_picker_refuses_what_it_cannot_carry() {
        let looks = shipped_looks("a6400");
        assert!(emit_live_smod_v2("a6400", &[]).unwrap_err().to_string().contains("at least one look"));
        let too_many: Vec<(String, CompiledTables)> =
            (0..LIVE_MAX_LOOKS + 1).map(|i| (format!("Look {i}"), looks[0].1.clone())).collect();
        assert!(emit_live_smod_v2("a6400", &too_many).unwrap_err().to_string().contains("at most 20"));
        assert!(emit_live_smod_v2("a7s", &looks).is_err());

        let mut synthetic = looks.clone();
        synthetic[0].1.flags |= 1;
        synthetic[0].1.avcam_sha256 = [0u8; 32];
        assert!(emit_live_smod_v2("a6400", &synthetic).unwrap_err().to_string().contains("synthetic"));

        let mut movie = looks.clone();
        movie[0].1.base_matrix = Some(vec![1024, 0, 0, 0, 1024, 0, 0, 0, 1024]);
        assert!(emit_live_smod_v2("a6400", &movie).unwrap_err().to_string().contains("base matrix"));

        let mut mixed = looks.clone();
        mixed[1].1.stock_a0 = vec![1; 9];
        assert!(emit_live_smod_v2("a6400", &mixed).unwrap_err().to_string().contains("stock tables differ"));

        // Twenty looks are accepted: the payload has exactly twenty look slots plus Stock.
        let twenty: Vec<(String, CompiledTables)> =
            (0..LIVE_MAX_LOOKS).map(|i| (format!("Look {i}"), looks[0].1.clone())).collect();
        let blob = emit_live_smod_v2("a6400", &twenty).unwrap();
        assert_eq!(live_u32(&blob, "n_presets"), LIVE_MAX_LOOKS as u32 + 1);
        assert_eq!(live_u32(&blob, "n_looks"), LIVE_MAX_LOOKS as u32);
        assert_eq!(blob.len(), live_template_layout().unwrap().mod_bytes);
        // Every look slot is written: the last one's EC table is in the payload, not past its end.
        let ec_at = live_template_layout().unwrap().code_field("ec").unwrap();
        let last = ec_at + (LIVE_MAX_LOOKS - 1) * 96 * 4;
        assert_eq!(&blob[last..last + 384], pack_u32_bytes(&looks[0].1.ec).as_slice());
    }

    #[test]
    fn live_hook_and_resume_come_from_the_target_profile() {
        let layout = live_template_layout().unwrap();
        assert_eq!(layout.hook_target_va, 0x0655_A528, "the committed skeleton carries the 8.2.6.0 hook");
        assert_eq!(
            layout.hook_orig_bytes,
            [0x2d, 0xe9, 0xf0, 0x41, 0x84, 0xb0, 0x04, 0x46, 0x02, 0xaf, 0x08, 0x46]
        );
        assert_eq!(layout.reloc_words.len(), 1, "one relocated word: the trampoline resume address");
        let stock_resume = layout.code_offset + layout.reloc_words[0] as usize;
        assert_eq!(
            u32::from_le_bytes(live_template_mod()[stock_resume..stock_resume + 4].try_into().unwrap()),
            0x0655_A535,
            "the committed skeleton resumes the 8.2.6.0 EventManager::push"
        );

        // A profile that records the same prologue at another VA moves the hook and its resume word.
        let mut moved = known_target("a6400").unwrap();
        moved.key = "moved";
        moved.event_push_va = 0x0655_A59A;
        moved.event_push_resume_va = 0x0655_A5A7;
        let mut out = live_template_mod().to_vec();
        apply_target_hook(&mut out, layout, &moved).unwrap();
        assert_eq!(u32::from_le_bytes(out[HEADER_LEN..HEADER_LEN + 4].try_into().unwrap()), 0x0655_A59A);
        assert_eq!(out[HEADER_LEN + 5], 6, "2-mod-4 target VA must use fix=6 (nop; ldr.w pc)");
        assert_eq!(&out[HEADER_LEN + 24..HEADER_LEN + 30], &[0x00, 0xbf, 0xdf, 0xf8, 0x00, 0xf0]);
        let resume = layout.code_offset + (layout.reloc_words[0] & 0x00FF_FFFF) as usize;
        assert_eq!(u32::from_le_bytes(out[resume..resume + 4].try_into().unwrap()), 0x0655_A5A7);

        // No captured prologue, then a prologue that does not match the skeleton: both refused.
        let mut unknown = known_target("a6400").unwrap();
        unknown.key = "unknown";
        unknown.event_push_va = 0x0655_A598;
        unknown.event_push_orig_bytes = "";
        let message = apply_target_hook(&mut out, layout, &unknown).unwrap_err().to_string();
        assert!(message.contains("no 12-byte EventManager::push prologue"), "{message}");
        unknown.event_push_orig_bytes = "ffffffffffffffffffffffff";
        let message = apply_target_hook(&mut out, layout, &unknown).unwrap_err().to_string();
        assert!(message.contains("differs from the committed skeleton"), "{message}");

        // The packaged 8.2.5.7 body carries the same 12 prologue bytes at its own VA, read from the
        // extracted 8.2.5.7 libObj.so: the hook and the resume word move.
        let eight257 = known_target("a6400_8257").unwrap();
        let mut out = live_template_mod().to_vec();
        apply_target_hook(&mut out, layout, &eight257).unwrap();
        assert_eq!(u32::from_le_bytes(out[HEADER_LEN..HEADER_LEN + 4].try_into().unwrap()), 0x0655_A598);
        assert_eq!(u32::from_le_bytes(out[resume..resume + 4].try_into().unwrap()), 0x0655_A5A5);
    }

    #[test]
    fn a6400_8257_packs_with_its_own_addresses_and_hook() {
        let profile = known_target("a6400_8257").unwrap();
        assert!(profile.addresses_known);
        assert_eq!(profile.ec_gamma_pa, 0x03E3_E6CC);
        assert_eq!(profile.fc_gamma_pa, 0x03E7_84F0);
        assert_eq!(profile.color_a0_pa, 0x0442_D968);
        assert_eq!(profile.color_a1_pa, 0x0442_D97A);
        assert_eq!(profile.color_b2_pa, 0x0442_E88C);
        assert_eq!(profile.refadr0_pa, 0x0449_0025);
        assert_eq!(profile.cc_tuning_pa, 0x0442_D8C2);
        assert_eq!(profile.oril_b8, 0x644D_3380);
        assert_eq!(profile.oril_bc, 0x000C_EE64);
        assert_eq!(profile.event_push_orig_bytes, "2de9f04184b0044602af0846");
        assert_eq!(profile.event_push_resume_va, 0x0655_A5A5);
        assert_eq!(profile.avcam_sha256_bytes().unwrap()[..4], [0x90, 0xd5, 0x15, 0xcf]);

        let looks = shipped_looks("a6400");
        let blob = emit_live_smod_v2("a6400_8257", &looks).unwrap();
        assert_eq!(live_u32(&blob, "ec_gamma_pa"), 0x03E3_E6CC);
        assert_eq!(live_u32(&blob, "color_a0_pa"), 0x0442_D968);
        assert_eq!(live_u32(&blob, "color_a1_pa"), 0x0442_D97A);
        assert_eq!(live_u32(&blob, "color_b2_pa"), 0x0442_E88C);
        assert_eq!(live_u32(&blob, "cc_tuning_pa"), 0x0442_D8C2);
        assert_eq!(live_u32(&blob, "refadr0_pa"), 0x0449_0025);
        assert_eq!(live_u32(&blob, "oril_b8"), 0x644D_3380);
        assert_eq!(live_u32(&blob, "oril_bc"), 0x000C_EE64);
        assert_eq!(u32::from_le_bytes(blob[HEADER_LEN..HEADER_LEN + 4].try_into().unwrap()), 0x0655_A598);
        let layout = live_template_layout().unwrap();
        let resume = layout.code_offset + layout.reloc_words[0] as usize;
        assert_eq!(u32::from_le_bytes(blob[resume..resume + 4].try_into().unwrap()), 0x0655_A5A5);
        assert_eq!(live_u32(&blob, "n_presets"), looks.len() as u32 + 1);
        assert_eq!(fnv1a_32(&blob[layout.code_offset..layout.code_offset + layout.code_len]),
                   u32::from_le_bytes(blob[48..52].try_into().unwrap()));
        // The matrix emitter now carries the same tables.
        let data = crate::emit_film_sim_data("Look", "a6400_8257", &table_of("classic-chrome", "a6400")).unwrap();
        assert!(data.contains("COLOR_A0_PA 0x0442d968u"), "{data}");
        assert!(data.contains("COLOR_B2_PA 0x0442e88cu"), "{data}");
    }

    #[test]
    fn an_unverified_address_still_refuses_the_pack() {
        let mut profile = known_target("a6400_8257").unwrap();
        profile.color_a1_pa = 0;
        let message = profile.require_known().unwrap_err().to_string();
        assert!(message.contains("no verified color_a1_pa"), "{message}");
        // The stock A0/A1/B2/B8 values the emitter writes are the live-verified E0505 set.
        assert_eq!(crate::stock_a6400_8257::STOCK_A0[..3], [1241, -205, -12]);
        assert_eq!(crate::stock_a6400_8257::STOCK_A1_PA, 0x0442_D97A);
        assert_eq!(crate::stock_a6400_8257::STOCK_B8[..3], [1181, -188, 31]);
        assert_eq!(crate::stock_a6400_8257::STOCK_B8_PA, 0x0442_E8F8);
    }

    #[test]
    fn universal_live_mod_packs_shared_and_multi_sensor_banks() {
        let looks = shipped_looks("a6400");
        let u = [
            UniversalTargetLooks { target: "a6400", looks: looks.clone() },
            UniversalTargetLooks { target: "a6400_8257", looks: looks.clone() },
        ];
        let blob = emit_universal_live_smod_v2(&u).unwrap();
        let (magic, ver, flags, _, code_size, checksum, bss_size, _, _, hook_count) = header(&blob);
        assert_eq!(magic, SMOD_MAGIC);
        assert_eq!(ver, SMOD_VERSION);
        assert_eq!(flags, FLAG_ACTION | FLAG_TARGETS);
        assert_eq!(bss_size, 56);
        assert_eq!(hook_count, 0);

        let layout = live_template_layout().unwrap();
        assert_eq!(code_size as usize, layout.code_len);
        let code = &blob[HEADER_LEN..HEADER_LEN + code_size as usize];
        assert_eq!(fnv1a_32(code), checksum);

        let payload_start = HEADER_LEN + layout.payload_offset;
        let read_u32 = |off: usize| u32::from_le_bytes(blob[off..off + 4].try_into().unwrap());
        let field = |name: &str| layout.code_field(name).unwrap() - layout.code_offset + HEADER_LEN;
        assert_eq!(read_u32(field("tgt_magic")), LVT1_MAGIC);
        assert_eq!(read_u32(field("n_targets")), 2);
        assert_eq!(read_u32(field("n_banks")), 1);
        assert_eq!(read_u32(field("bss_rel_off")), code_size - layout.payload_offset as u32);
        let targets_base = field("targets");
        // Target 0 = a6400 (0x644F1000, ec_gamma_pa 0x03E55330, bank 0)
        assert_eq!(read_u32(targets_base), 0x644F_1000);
        assert_eq!(read_u32(targets_base + 8), 0x03E5_5330);
        assert_eq!(read_u32(targets_base + 44), 0);
        // Target 1 = a6400_8257 (0x644D3380, ec_gamma_pa 0x03E3E6CC, bank 0)
        assert_eq!(read_u32(targets_base + 48), 0x644D_3380);
        assert_eq!(read_u32(targets_base + 48 + 8), 0x03E3_E6CC);
        assert_eq!(read_u32(targets_base + 48 + 44), 0);

        // TGT1 trailer verification
        let tgt = &blob[HEADER_LEN + code_size as usize..];
        assert_eq!(u32::from_le_bytes(tgt[0..4].try_into().unwrap()), TARGET_MAGIC);
        assert_eq!(u16::from_le_bytes(tgt[4..6].try_into().unwrap()), 2);
        assert_eq!(u32::from_le_bytes(tgt[8..12].try_into().unwrap()), 48);
        let tgt_fnv = u32::from_le_bytes(tgt[tgt.len() - 4..].try_into().unwrap());
        assert_eq!(fnv1a_32(&tgt[..tgt.len() - 4]), tgt_fnv);

        // Multi-sensor bank test: differing stock matrix creates bank 1 of 37,532 B
        let mut alt_looks = looks.clone();
        for (_, t) in &mut alt_looks {
            t.stock_a0[0] += 1;
        }
        let u2 = [
            UniversalTargetLooks { target: "a6400", looks },
            UniversalTargetLooks { target: "a6400_8257", looks: alt_looks },
        ];
        let blob2 = emit_universal_live_smod_v2(&u2).unwrap();
        let (_, _, _, _, code_size2, _, _, _, _, _) = header(&blob2);
        assert_eq!((code_size2 - code_size) as usize, 37_532);
        assert_eq!(
            u32::from_le_bytes(blob2[field("n_banks")..field("n_banks") + 4].try_into().unwrap()),
            2
        );
        assert_eq!(
            u32::from_le_bytes(blob2[field("bss_rel_off")..field("bss_rel_off") + 4].try_into().unwrap()),
            code_size2 - layout.payload_offset as u32
        );
        let bank1_off = u32::from_le_bytes(blob2[field("bank_off") + 4..field("bank_off") + 8].try_into().unwrap()) as usize;
        assert_ne!(bank1_off, 0);
        assert_eq!(
            u32::from_le_bytes(blob2[payload_start + targets_base - HEADER_LEN - layout.payload_offset + 48 + 44..payload_start + targets_base - HEADER_LEN - layout.payload_offset + 48 + 48].try_into().unwrap()),
            1
        );

        // Refuses target without ORIL signature
        let bad = [UniversalTargetLooks { target: "a6100", looks: shipped_looks("a6400") }];
        assert!(emit_universal_live_smod_v2(&bad).is_err());

        // Refuses duplicate ORIL target
        let dup = [
            UniversalTargetLooks { target: "a6400", looks: shipped_looks("a6400") },
            UniversalTargetLooks { target: "a6400", looks: shipped_looks("a6400") },
        ];
        assert!(emit_universal_live_smod_v2(&dup).unwrap_err().to_string().contains("duplicates ORIL"));
    }

    #[test]
    fn mod_filename_enforces_47_char_limit() {
        let long_name = "Very Long Film Simulation Name That Exceeds Forty Seven Characters Easily";
        let filename = mod_filename(long_name);
        assert!(filename.ends_with(".mod"));
        assert!(filename.len() <= 47, "len was {}: {filename}", filename.len());
    }

    #[test]
    fn film_post_cfg_for_recipe_defaults_and_parses_section() {
        assert_eq!(film_post_cfg_for_recipe("name = \"Classic Chrome\"\n"), [4, 0, 0, 0]);
        let custom = "[film_post]\nhalation = 2\nhalation_mix = 1\ngrain = 3\nquality = 1\n";
        assert_eq!(film_post_cfg_for_recipe(custom), [2, 1, 3, 1]);
        let out_of_range = "[film_post]\nhalation = 99\ngrain = 5\n";
        assert_eq!(film_post_cfg_for_recipe(out_of_range), [4, 0, 0, 0]);

        let layout = live_template_layout().unwrap();
        let looks = shipped_looks("a6400");
        let mut cfgs = vec![[4, 0, 0, 0]; looks.len()];
        cfgs[0] = [4, 0, 1, 0];
        let single = emit_live_smod_v2_with_cfgs("a6400", &looks, Some(&cfgs)).unwrap();
        let cfg_off = layout.code_field("film_post_cfg").unwrap();
        assert_eq!(&single[cfg_off..cfg_off + 4], &[4, 0, 0, 0]);
        assert_eq!(&single[cfg_off + 4..cfg_off + 8], &[4, 0, 1, 0]);

        let univ = emit_universal_live_smod_v2_with_cfgs(
            &[
                UniversalTargetLooks { target: "a6400", looks: looks.clone() },
                UniversalTargetLooks { target: "a6400_8257", looks },
            ],
            Some(&cfgs),
        ).unwrap();
        let univ_cfg_off = HEADER_LEN + (cfg_off - layout.code_offset);
        assert_eq!(&univ[univ_cfg_off..univ_cfg_off + 4], &[4, 0, 0, 0]);
        assert_eq!(&univ[univ_cfg_off + 4..univ_cfg_off + 8], &[4, 0, 1, 0]);
    }
}
