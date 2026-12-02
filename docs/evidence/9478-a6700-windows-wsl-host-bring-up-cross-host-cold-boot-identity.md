# E9478 - ILCE-6700 Windows/WSL host bring-up: QEMU 11.1.4 built in WSL reproduces the E9463 cold G7 identity

Date: 2026-12-02. Scope: bring a second host (Windows 11 with WSL2) into the ILCE-6700 (`sony-a6700`) environment, build QEMU 11.1.4 there from the pinned source, and check that a cold AP boot to G7 gives the same identity as the E9463 cold run on the macOS arm64 host. Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown.

## 1. Answer

1. **[O] The WSL-built QEMU reproduces the E9463 cold G7 identity.** Binary `wsl-det-5a2f33eb` (built on Linux x86_64 from the same QEMU source pin, at repository HEAD `7359bc97`) reached `G7_open_screen_i` on a cold boot at guest **26,920,034,784 ns**, icount **13,149,742,544**, vcpu 0, pc `0x7f532930c8`. This equals the E9463 cold and loaded value on `det-b69f3fc7` (macOS arm64).
2. **[I] The icount determinism fixed in E9463 (`patch_icount_det`) holds across host OS and architecture for this trajectory** (macOS arm64 to Linux x86_64). This is one cold run to one target. Other trajectories and co-sim runs are [U].
3. **[O] The shared `ap-boot` ladder was deliberately not rebuilt.** `a6700_snapshot_ladder status` reports it stale for the new binary. Rebuilding it in place would invalidate the macOS host's rungs, so the WSL host uses its own host-suffixed ladders (section 5).
4. **[I] The stale report is a tooling artefact, not a content change.** The rung identity compares a backing-image `mtime_ns`. The NTFS timestamp granularity is 100 ns, so the same bytes read back with a different `mtime_ns` (1795888555759658405 on the macOS side, 1795888555759658400 here). Every rung therefore looks stale across macOS and Windows hosts even when the bytes match. This is a candidate tooling follow-up (section 6).

## 2. Inputs and identities

| Item | Value |
| --- | --- |
| Host | Windows 11 Pro with WSL2 Debian 13.6; 16 CPUs, 15 GiB RAM in WSL |
| Build dependencies | All Debian packages required by `emulators/qemu-a6700/build_qemu.sh` were already installed [O] |
| QEMU source | `qemu-11.1.4.tar.xz` from download.qemu.org, SHA-256 `2ec793f6eb71425797906837e05f7539df2ba580810d5bcfcbb06f2dc9b07458` (matches the pin in `build_qemu.sh`) [O] |
| Source tree | `~/qemu-a6700-build/src/qemu-11.1.4` (new tree on a new host; full build, not incremental) [O] |
| Repository HEAD | `7359bc97` on branch `feat/a6700-tooling-crossplatform` [O] |
| Build output | `~/qemu-a6700-build/q11.1.4` |
| Binary | `qemu-system-aarch64`, SHA-256 `5a2f33ebf7413c385ea6f7f000121bde480d5ba4dbf62f4ca62bdb9d96ea0a60`; `strings` contains `A6700_ICOUNT_MAINLOOP_WARP` (so `patch_icount_det` is present) [O] |
| Plugin | `libpc_gate_trace.so`, SHA-256 `8d64b391186fee19dbe8367e0dfb833fc1c8a1bd8fc3494dbc65adf7df3f4b39`; the build emitted one `-Wformat-truncation` warning at `pc_gate_trace.c:588-589` and nothing else [O] |
| Frozen binary | `~/qemu-a6700-build/bins/wsl-det-5a2f33eb/` (read-only); `~/qemu-a6700-build/bins/current` -> `wsl-det-5a2f33eb` on this host [O] |
| Plugin copy | `artifacts/a6700-boot/plugins/wsl-det-5a2f33eb/` [O] |
| Reference (E9463) | `det-b69f3fc7`, SHA-256 `b69f3fc78ebf72ed84ca722e875e9222f0d8288732efeab29e0b9413db8b39c3`, macOS arm64 [O, E9463] |
| Machine options / gates | `artifacts/a6700-boot/h28-base-opts.txt`, `artifacts/a6700-boot/gates/e9401_appfw_gates.txt` (same inputs as E9463) |
| Python (WSL) | venv `~/venvs/bionz-x`, Python 3.13.5, with `requirements-tools.txt`; `A6400_VENV` points at it [O] |
| Python (Windows) | repository `venv`, Python 3.14.7 [O] |
| Ghidra (Windows) | Ghidra 12.2, `ghidra_12.2_PUBLIC_20261016.zip`, SHA-256 `2c2cd776db3c1f6a097ba418922378ac3649cadd5e844a6f5f088ae628a7be67`; under the owner's tools folder [O] |
| JDK (Windows) | Temurin JDK 27.0.1.0.2+1, Windows zip, SHA-256 `5fac419f00d2256941a6b1253a827bb8b904da215a1ec0667035e5592811c1dc`; `GHIDRA_HOME` and `JAVA_HOME` set as user environment variables [O] |
| MCP bridge | installed with `uv tool install artifacts/tools/ghidra-mcp/src` [O] |
| Ghidra projects | copied from the macOS host through a separate Syncthing folder (section 4) [O] |
| Cold run directory | `~/a6700-runs/winsmoke-c1` [O] |

## 3. Commands

```sh
# 1. QEMU build in WSL, full build at repository HEAD 7359bc97
PLUGIN_OUT=$HOME/qemu-a6700-build/plugins-out sh emulators/qemu-a6700/build_qemu.sh \
  ~/qemu-a6700-build/src/qemu-11.1.4 ~/qemu-a6700-build/q11.1.4

# 2. Cold AP boot to G7 with the WSL binary (observer-free: runctl, no gdb, no HMP)
$A6400_VENV/bin/python -m tools.research.a6700_run ~/a6700-runs/winsmoke-c1 --runctl --cold \
  "Windows/WSL host bring-up: identity check of wsl-det-5a2f33eb against E9463" \
  --machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)" \
  --gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt \
  --until G7_open_screen_i --budget 60 --max-wall 1800

# 3. Windows side (PowerShell): shared Ghidra servers and program walk
python -m tools.research.ghidra_mcp start --all      # 8089 / 8090 / 8091: all ok
python -m tools.research.a6700_ghidra_manifest       # 152 programs walked on 3 of 3 servers
```

Syncthing preparation, before any of the above, was done as HOST_SWITCHING section 7 prescribes:

```sh
# on the Windows checkout, after `git fsck --connectivity-only` passed
git config core.autocrlf false
git config core.fileMode false
git checkout --force -- .
# then remove the *.sync-conflict-* duplicates after comparing them (see section 4)
```

## 4. Results [O]

| Run | Start | Result | Wall |
| --- | --- | --- | --- |
| build | full, new tree | binary and plugin built as in section 2 | not recorded |
| `winsmoke-c1` | cold (`--cold` with reason) | `reached` G7 at guest 26,920,034,784 ns, icount 13,149,742,544, vcpu 0, pc `0x7f532930c8` | 133.2 s |
| E9463 `c1` (reference) | cold, macOS arm64 | identical guest_ns, icount, vcpu and pc | 51.9 s |

Preparation facts [O]:

- **Syncthing conflicts.** 164 `*.sync-conflict-*` files were present before the bring-up. 82 were worktree copies identical to their originals after removing CRLF. The rest were stale copies inside `.git`. The duplicates were removed after `git fsck --connectivity-only` passed.
- **Line endings.** The Sony-PMCA-RE checkout had `core.autocrlf=true` and 158 files that differed from the index only in CRLF. It was normalised with `core.autocrlf=false` and `git checkout --force -- .`, as HOST_SWITCHING section 7 prescribes.
- **Ghidra.** Program walk: 152 programs on 3 of 3 servers.

## 5. Shared ladder and host-suffixed ladders [O, I]

- **[O]** The shared `ap-boot` ladder lives in Syncthing-shared `artifacts/`. `a6700_snapshot_ladder status` reports it stale for `wsl-det-5a2f33eb`. The cause is the binary and plugin SHA mismatch, plus the backing-image `mtime_ns` difference (1795888555759658405 on macOS, 1795888555759658400 here).
- **[O]** The ladder was **not** rebuilt in place. Rebuilding it would replace rungs the macOS host still loads.
- **[I]** Ladders and pair rungs are per binary. On a second host the correct approach is a host-suffixed ladder (for example `ap-boot-winwsl`), built from the local binary, not a rebuild of the shared one.

## 6. Failures and limits

- **[O] Stale report, identical content [I].** `status` reports every rung stale across macOS and Windows even when the bytes match, because the identity includes `mtime_ns`. This was not fixed here. Candidate follow-up: compare content hashes or a timestamp at the second granularity for rung identity, under a new record.
- **[O] One build warning.** `-Wformat-truncation` at `pc_gate_trace.c:588-589` in the plugin. It was not changed.
- **[U] One trajectory.** The identity was checked for one cold run to one target (G7) on the AP-only machine. Repeatability at other events, the CP-only runner, and co-sims were not run on this host.
- **[U] Loaded-run identity on this host.** No loaded run from a WSL-local ladder was made, so cold-versus-loaded equality is not checked on this host.
- **[U] Timing.** The 133.2 s wall time is not a performance measurement. It is not comparable to the macOS wall time (51.9 s, E9463), because the hosts differ and host load was not controlled on either.

## 7. Next boundary

1. Build a WSL-local ladder (`ap-boot-winwsl`, host-suffixed) from `wsl-det-5a2f33eb` and check one loaded run from it against the cold identity above [U until run].
2. Decide on the rung identity change (section 6) in a separate record, since it changes what every host's rungs match.
3. Co-sim: the pair rung identity on this host is [U]; run it only after the AP ladder check.
