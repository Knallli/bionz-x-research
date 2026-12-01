# Container workflow (optional Linux RE tools lane)

## Purpose

`containers/re-tools/` is an optional, native-architecture Linux image for the
offline RE tooling that is awkward to install per host: Ghidra 12.2 headless
(with JDK 25), gdb-multiarch, binutils-multiarch, llvm-objdump, binwalk and
unblob, plus the repo's pinned Python packages (`requirements.txt`) and
`tools/research/` CLIs. It behaves the same on Linux, macOS (OrbStack or Docker
Desktop) and Windows (Docker Desktop or WSL).

It is not a replacement for the native lanes. QEMU guests, USB work and anything
that needs the host kernel stay native.

## When to use the container

| Task | Lane |
| --- | --- |
| `a6700_disasm`, `a6700_address_map` (offline Capstone/ELF reads) | container or native |
| Ghidra headless import dry-runs and analysis of copies under `/out` | container |
| gdb-multiarch, binwalk, unblob on copies of firmware | container |
| QEMU guests (`qemu_snapshot`, `tcg_trace`, `a6700_run`) | native |
| Camera, USB, `/dev/mem`, service-mode, SD writes | native only, per `AGENTS.md` |

## Architecture and performance

- The image is built for the host architecture. There is no `--platform` flag,
  no Rosetta and no QEMU user emulation. On Apple Silicon this is arm64; on
  x86_64 Linux or Windows hosts it is amd64.
- Emulated amd64 containers (for example through Rosetta) are much slower for
  Ghidra analysis and Java startup, so do not force a platform.
- Ghidra's release archive ships the native decompiler only for `linux_x86_64`.
  On arm64 the image builds `decompile` and `sleigh` from the shipped C++
  sources with `make` (see the Dockerfile). On x86_64 the shipped binaries are
  used and nothing is rebuilt.
- Pip wheels for capstone, unicorn, pillow, pyelftools and unblob are available
  for aarch64, so nothing else is compiled from source.

## Build and run

The repository is passed as a named build context, so only `requirements.txt`
is copied into the image. The repo itself is never sent to the daemon.

Linux, macOS (OrbStack or Docker Desktop), WSL:

```sh
containers/re-tools/run.sh --build                       # build bionz-re-tools
containers/re-tools/run.sh -- bash /work/containers/re-tools/smoke.sh
containers/re-tools/run.sh                               # interactive bash
containers/re-tools/run.sh --input ~/fw/cpapp-b.bin -- ls -l /in
```

Windows (PowerShell, Docker Desktop):

```powershell
containers\re-tools\run.ps1 -Build
containers\re-tools\run.ps1 bash /work/containers/re-tools/smoke.sh
containers\re-tools\run.ps1 -Input C:\fw\cpapp-b.bin ls -l /in
```

Manual equivalent (the wrappers use the same flags):

```sh
docker build --build-context repo=/path/to/bionz-x-research -t bionz-re-tools containers/re-tools
```

OrbStack provides a `docker` CLI, so the same commands work with OrbStack.
`run.sh` honours `DOCKER=<cli>` and `run.ps1` takes `-Docker <cli>` if the CLI
has a different name.

`smoke.sh` prints tool versions, runs `a6700_disasm --help`, decodes a two-
instruction AArch64 raw fixture (`mov x0, #0; ret`) and runs the Ghidra
headless-import dry-run. It creates no Ghidra project and never passes `--run`.

A real import has been run in this image (E9318, 2026-12-01): `headless-import --run` on a
copy of a 5.9 KB AArch64 shared library, with `--project-dir /out/...`, imported and analysed
with the image's Ghidra 12.2 and OpenJDK 25, a duplicate name was refused (exit 1), and
`--overwrite` replaced it. The same run also executed the RE test modules for `ghidra_mcp`,
preflight, host check, `a6700_disasm`, the Ghidra manifest and the layout and knowledge-map checks (191 tests, OK,
none skipped) on a writable copy of the repository. Repeat the test run by copying the repo into
the container (the `/work` mount is read-only and the tests write under `artifacts/tests/`):
`tar --exclude=./artifacts --exclude=./venv -cf - . | tar -C /tmp/repo -xf -`, copy
`artifacts/a6700-boot/analysis/usr_full/bin/im.elf` into the same path (otherwise one test skips),
then `/opt/re-venv/bin/python -m unittest <modules>` from `/tmp/repo`.

## Mount policy

| Mount | Mode | Default |
| --- | --- | --- |
| repo at `/work` | read-only | always |
| `--out` (default `<repo>/artifacts/container-out`) at `/out` | read-write | always |
| each `--input FILE` at `/in/<name>` | read-only | never added by default |

- Inputs must be passed explicitly. Paths containing `:` or `,` are refused.
- Nothing is mounted from `/dev`, `/proc`, `/sys`, the USB bus or any device.
- The container runs as the host UID:GID on Linux and macOS (`run.sh` passes
  `--user`), so files written to `/out` belong to you. On Windows the image's
  non-root user `re` (UID 1000) writes through Docker Desktop's file sharing.
- `HOME` is `/tmp` (Ghidra writes its preferences there, not into the repo).

## Safety rules

- No USB, no camera, no `/dev/mem`, no `/dev/stream`.
- Never `--privileged`, never `--device`, never host networking, never a Docker
  socket mount. `run.sh` adds only `no-new-privileges`.
- Do not run QEMU guests in the container. QEMU stays native, and the image's
  memory is shared with the Docker VM, which is tight.
- Repo mounts are read-only. Write outputs only under `/out`. Do not write into
  the repo from the container.
- Firmware inputs are copies or read-only mounts. Hashes stay in the tools
  (`ghidra_mcp headless-import --sha256`), as in native use.

## Network and MCP access

Use TCP loopback only. Do not use Unix sockets on bind mounts: macOS limits
`AF_UNIX` path length, and sockets on bind mounts do not work reliably across
Docker Desktop, OrbStack and WSL.

To reach a container-side MCP server from the host, bind it inside the
container to `0.0.0.0` and publish it to host loopback only, for example
`-p 127.0.0.1:8089:8089`. Add that flag to the `docker run` command yourself;
the wrappers publish no ports by default.

## Known limits

- The arm64 decompiler is built with the Makefile, not Gradle `buildNatives`.
  It runs under the smoke checks, but it is not byte-identical to Ghidra's own
  native build. Treat it as a development build.
- `binwalk` is the PyPI 2.x line (`2.1.0`), not the Rust 3.x release.
- The image is about 3.2 GB (full Ghidra distribution and JDK 25). The build
  stage is discarded, so no compilers remain in the runtime image.
- Large Ghidra imports need `GHIDRA_HEADLESS_MAXMEM` set and enough memory
  allocated to the Docker VM (OrbStack or Docker Desktop settings).
- The base is `ubuntu:24.04` pinned by index digest. Updating the pins is a
  deliberate change: the Ghidra hash, the unblob/binwalk versions and the base
  digest all live in the Dockerfile `ARG`s. The build fails if the Ghidra
  SHA-256 is empty.
- `run.sh` is tested on macOS (Apple Silicon, OrbStack, `/bin/bash` 3.2). Not
  yet tested: Docker Desktop, WSL, x86_64 hosts, and `run.ps1` (no PowerShell
  was available on the test host).
