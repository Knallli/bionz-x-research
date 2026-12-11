//! `pi-ext-check EXTENSION_FILE [--pi-modules DIR]` (F-222).
//!
//! Validates an edited pi extension in a separate `node` process: it loads the file through `jiti`
//! (the loader pi uses for extensions) from the installed pi release and checks that the default
//! factory still exports. Nothing runs inside the host pi process and nothing is written to the
//! extension. Exit 0 = loaded and the default export is a function, 1 = load or export failure,
//! 2 = usage or setup error (missing input, with the fix in the message).
//!
//! Build: `cargo build --release --manifest-path tools/native/pi-ext-check/Cargo.toml`.
//! Tests: `cargo test --manifest-path tools/native/pi-ext-check/Cargo.toml`.
//! Inputs: `node` on PATH; the pi node_modules directory from `--pi-modules`, the environment variable
//! `PI_MODULES`, or the newest `~/.pi/agent/install/releases/<version>/node_modules`.
//! `@mariozechner/<pkg>` imports of a plugin are aliased to `@earendil-works/<pkg>` when the host ships
//! the renamed packages.

use std::path::{Path, PathBuf};
use std::process::{Command, ExitCode};

const RENAMED: [&str; 2] = ["pi-tui", "pi-coding-agent"];

/// Version components of a release directory name, for ordering (non-numeric parts sort as 0).
fn version_key(name: &str) -> Vec<u64> {
    name.split(|c: char| !c.is_ascii_alphanumeric()).map(|p| p.parse().unwrap_or(0)).collect()
}

/// The newest release directory name among `names` (by version), if any.
fn newest_release(names: &[String]) -> Option<String> {
    names.iter().max_by_key(|n| version_key(n)).cloned()
}

fn home() -> Option<PathBuf> {
    std::env::var_os("HOME").or_else(|| std::env::var_os("USERPROFILE")).map(PathBuf::from)
}

fn find_modules(explicit: Option<String>) -> Result<PathBuf, String> {
    let given = explicit.or_else(|| std::env::var("PI_MODULES").ok());
    if let Some(p) = given {
        let p = PathBuf::from(p);
        return if p.is_dir() { Ok(p) } else { Err(format!("pi node_modules directory {} does not exist", p.display())) };
    }
    let releases = home().ok_or("no HOME/USERPROFILE: pass --pi-modules DIR")?.join(".pi/agent/install/releases");
    let names: Vec<String> = std::fs::read_dir(&releases)
        .map_err(|e| format!("{}: {e}; pass --pi-modules DIR or set PI_MODULES to the pi node_modules directory", releases.display()))?
        .filter_map(|e| e.ok()).filter(|e| e.path().is_dir())
        .map(|e| e.file_name().to_string_lossy().into_owned()).collect();
    let newest = newest_release(&names).ok_or(format!("{}: no release directory", releases.display()))?;
    Ok(releases.join(newest).join("node_modules"))
}

/// JSON object mapping the plugin's peer package names to the host's renamed packages that exist.
fn alias_json(modules: &Path) -> String {
    let items: Vec<String> = RENAMED.iter()
        .filter(|p| modules.join("@earendil-works").join(p).is_dir())
        .map(|p| format!("\"@mariozechner/{p}\": \"{}\"",
                         modules.join("@earendil-works").join(p).to_string_lossy().replace('\\', "/")))
        .collect();
    format!("{{{}}}", items.join(", "))
}

/// The node module that does the load; modules dir, alias map and extension arrive as argv.
const SCRIPT: &str = r#"
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
const [modules, aliasJson, ext] = process.argv.slice(2);
const require = createRequire(pathToFileURL(modules.replace(/[\\/]*$/, "/")).href);
const { createJiti } = require("jiti");
const j = createJiti(pathToFileURL(ext).href, { alias: JSON.parse(aliasJson) });
try {
  const mod = await j.import(pathToFileURL(ext).href);
  const t = typeof mod.default;
  console.log("LOADED OK, default export:", t);
  process.exit(t === "function" ? 0 : 1);
} catch (e) {
  console.error("LOAD FAILED:", e && e.message ? e.message : e);
  process.exit(1);
}
"#;

fn run() -> Result<u8, String> {
    let mut args = std::env::args().skip(1);
    let (mut ext, mut modules) = (None::<String>, None::<String>);
    while let Some(a) = args.next() {
        match a.as_str() {
            "--pi-modules" => modules = Some(args.next().ok_or("--pi-modules needs a directory")?),
            "-h" | "--help" => { println!("usage: pi-ext-check EXTENSION_FILE [--pi-modules DIR]"); return Ok(0); }
            _ if ext.is_none() => ext = Some(a),
            _ => return Err(format!("unexpected argument {a}")),
        }
    }
    let ext = PathBuf::from(ext.ok_or("usage: pi-ext-check EXTENSION_FILE [--pi-modules DIR]")?);
    let ext = ext.canonicalize().map_err(|e| format!("{}: {e}", ext.display()))?;
    let modules = find_modules(modules)?;
    let dir = std::env::temp_dir().join(format!("pi-ext-check-{}", std::process::id()));
    std::fs::create_dir_all(&dir).map_err(|e| e.to_string())?;
    let script = dir.join("check.mjs");
    std::fs::write(&script, SCRIPT).map_err(|e| e.to_string())?;
    let out = Command::new("node").arg(&script).arg(&modules).arg(alias_json(&modules)).arg(&ext).status();
    let _ = std::fs::remove_dir_all(&dir);
    match out {
        Ok(s) => Ok(s.code().unwrap_or(1) as u8),
        Err(e) => Err(format!("cannot run node ({e}); install Node.js and put it on PATH")),
    }
}

fn main() -> ExitCode {
    match run() {
        Ok(c) => ExitCode::from(c),
        Err(e) => { eprintln!("pi-ext-check: {e}"); ExitCode::from(2) }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn newest_release_is_by_version_not_text() {
        let n = ["1.9.0", "1.10.2", "1.9.5"].map(String::from).to_vec();
        assert_eq!(newest_release(&n).as_deref(), Some("1.10.2"));
        assert_eq!(newest_release(&[]), None);
    }

    #[test]
    fn alias_lists_only_present_packages() {
        let d = std::env::temp_dir().join(format!("pi-ext-alias-{}", std::process::id()));
        std::fs::create_dir_all(d.join("@earendil-works/pi-tui")).unwrap();
        let j = alias_json(&d);
        assert!(j.contains("@mariozechner/pi-tui") && !j.contains("pi-coding-agent"));
        let _ = std::fs::remove_dir_all(&d);
    }
}
