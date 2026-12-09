# Native (Rust) tools: agent rules

This file applies under `tools/native/` and adds to `tools/AGENTS.md`.

- **Crate layout.** Each tool is one crate, `tools/native/<name>/`, with a `Cargo.toml` and a
  `Cargo.lock`. Commit the lock file. Use stable Rust, no nightly features, and keep dependencies
  few and pinned.
- **Python side.** The Python CLI in `tools/research/` finds the binary, runs `cargo build
  --release` on first use or when the sources are newer than the binary, then calls it.
- **Fallback.** A pure-Python fallback must give the same output on the same input. If the two
  outputs could drift, add a fixture test that compares them.
- **Windows and WSL.** Both build into the same `target/` folder. Windows produces `.exe` files
  and Linux produces binaries without an extension, so both can exist side by side. Rebuild on the
  side that will run the tool, because a binary from the other side does not work.
- **On-disk formats.** Index and trace files carry a magic value and a version, for example
  `A6IDX005`. When the format changes, bump the version, and make both the native reader and the
  Python reader refuse a version they do not know.
- **Logging plugins.** Plugins that feed these readers only log. A plugin that writes guest
  state belongs to the probe tooling, which has its own fences.
