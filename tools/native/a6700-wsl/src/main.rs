//! a6700-wsl: run one `python -m tools.research.<tool> ARGS...` call inside WSL (F-209).
//!
//! Usage: a6700-wsl [--distro D] [--python WSL_PATH] [--repo PATH] [--print] TOOL ARGS...
//!
//! * The repository root is the current directory (or `--repo`), converted to its WSL path
//!   (`C:\x\y` -> `/mnt/c/x/y`, `\\wsl.localhost\<distro>\home\u` -> `/home/u`).
//! * Arguments that look like Windows paths (`C:\...`, `C:/...`, `\\wsl.localhost\...`) are
//!   converted the same way; everything else is passed through untouched. No shell is involved
//!   on the Windows side, so no quoting rules apply and no script file is needed.
//! * The WSL Python is `--python`, else `$A6700_WSL_PYTHON`, else the first existing of
//!   `$HOME/venvs/bionz-x/bin/python`, `<repo>/venv-wsl/bin/python`, else `python3`.
//! * Inside WSL the tool finds its own default store (`~/a6700-store`), so `--store` is not needed.
//! * `--print` shows the command that would run and exits.

use std::env;
use std::process::{Command, ExitCode};

/// WSL path of a Windows path, or None when `s` is not a Windows-style absolute path.
pub fn to_wsl_path(s: &str) -> Option<String> {
    let t = s.replace('\\', "/");
    let b = t.as_bytes();
    if b.len() >= 3 && b[1] == b':' && b[2] == b'/' && b[0].is_ascii_alphabetic() {
        return Some(format!("/mnt/{}/{}", (b[0] as char).to_ascii_lowercase(), t[3..].trim_end_matches('/')));
    }
    for pre in ["//wsl.localhost/", "//wsl$/"] {
        if let Some(rest) = t.strip_prefix(pre) {
            let after = rest.split_once('/').map_or("", |(_, p)| p);
            return Some(format!("/{}", after.trim_end_matches('/')));
        }
    }
    None
}

/// Convert whole arguments and `--opt=VALUE` values that are Windows paths.
pub fn translate_arg(a: &str) -> String {
    if let Some(p) = to_wsl_path(a) {
        return p;
    }
    if let Some((k, v)) = a.split_once('=') {
        if k.starts_with("--") {
            if let Some(p) = to_wsl_path(v) {
                return format!("{k}={p}");
            }
        }
    }
    a.to_string()
}

const RESOLVE: &str = r#"py="$A6700_PY"
[ -z "$py" ] && py="$A6700_WSL_PYTHON"
if [ -z "$py" ]; then
  for c in "$HOME/venvs/bionz-x/bin/python" "$PWD/venv-wsl/bin/python"; do
    [ -x "$c" ] && py="$c" && break
  done
fi
[ -z "$py" ] && py=python3
tool="$1"; shift
exec "$py" -m "tools.research.$tool" "$@""#;

pub fn build(distro: Option<&str>, python: Option<&str>, repo: &str, tool: &str, args: &[String]) -> Vec<String> {
    let mut v: Vec<String> = Vec::new();
    if let Some(d) = distro {
        v.extend(["-d".into(), d.into()]);
    }
    v.extend(["--cd".into(), repo.into()]);
    v.extend(["-e".into(), "env".into()]);
    if let Some(p) = python {
        v.push(format!("A6700_PY={p}"));
    }
    v.extend(["bash".into(), "-c".into(), RESOLVE.into(), "a6700-wsl".into(), tool.into()]);
    v.extend(args.iter().map(|a| translate_arg(a)));
    v
}

fn main() -> ExitCode {
    let mut a: Vec<String> = env::args().skip(1).collect();
    let (mut distro, mut python, mut repo, mut print) = (env::var("A6700_WSL_DISTRO").ok(), None, None, false);
    while let Some(first) = a.first().cloned() {
        match first.as_str() {
            "--distro" | "--python" | "--repo" => {
                if a.len() < 2 {
                    eprintln!("a6700-wsl: {first} needs a value");
                    return ExitCode::from(2);
                }
                let v = a[1].clone();
                match first.as_str() {
                    "--distro" => distro = Some(v),
                    "--python" => python = Some(v),
                    _ => repo = Some(v),
                }
                a.drain(..2);
            }
            "--print" => { print = true; a.remove(0); }
            "-h" | "--help" => { println!("usage: a6700-wsl [--distro D] [--python WSL_PATH] [--repo PATH] [--print] TOOL ARGS..."); return ExitCode::SUCCESS; }
            _ => break,
        }
    }
    if a.is_empty() {
        eprintln!("usage: a6700-wsl [--distro D] [--python WSL_PATH] [--repo PATH] [--print] TOOL ARGS...");
        return ExitCode::from(2);
    }
    let repo_src = repo.unwrap_or_else(|| env::current_dir().map(|p| p.display().to_string()).unwrap_or_default());
    let repo_wsl = to_wsl_path(&repo_src).unwrap_or(repo_src);
    let cmd = build(distro.as_deref(), python.as_deref(), &repo_wsl, &a[0], &a[1..]);
    if print {
        println!("wsl.exe {}", cmd.iter().map(|s| if s.contains(' ') || s.contains('\n') { format!("{s:?}") } else { s.clone() }).collect::<Vec<_>>().join(" "));
        return ExitCode::SUCCESS;
    }
    match Command::new("wsl.exe").args(&cmd).status() {
        Ok(s) => ExitCode::from(s.code().unwrap_or(1).clamp(0, 255) as u8),
        Err(e) => { eprintln!("a6700-wsl: cannot run wsl.exe: {e}"); ExitCode::from(2) }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn converts_drive_and_unc_paths() {
        assert_eq!(to_wsl_path(r"C:\Users\x\repo\"), Some("/mnt/c/Users/x/repo".into()));
        assert_eq!(to_wsl_path("d:/a/b"), Some("/mnt/d/a/b".into()));
        assert_eq!(to_wsl_path(r"\\wsl.localhost\Debian\home\u\runs"), Some("/home/u/runs".into()));
        assert_eq!(to_wsl_path("/home/u"), None);
        assert_eq!(to_wsl_path("0x1000"), None);
    }

    #[test]
    fn translates_option_values_only_when_paths() {
        assert_eq!(translate_arg(r"--store=C:\s"), "--store=/mnt/c/s");
        assert_eq!(translate_arg("--rung=e9590"), "--rung=e9590");
        assert_eq!(translate_arg("who-wrote"), "who-wrote");
    }

    #[test]
    fn command_has_no_shell_on_the_windows_side() {
        let v = build(Some("Debian"), None, "/mnt/c/r", "a6700_ram", &["--rung".into(), "e1".into()]);
        assert_eq!(&v[..4], ["-d", "Debian", "--cd", "/mnt/c/r"]);
        assert_eq!(v[v.len() - 3..], ["a6700_ram", "--rung", "e1"]);
    }
}
