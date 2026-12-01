# E9318 - Ghidra headless import verified for real (macOS and Linux container), AArch64 language pinned, JDK minimum read from Ghidra

Date: 2026-12-01. Scope: the RE toolset (`tools/research/ghidra_mcp.py` `headless-import`,
`tools/research/a6700_preflight.py` Java check, the Linux container lane). No camera, USB,
QEMU guest, `/dev/mem`, service mode, firmware write, shared MCP server or Ghidra project under
`~/ghidra-projects` was touched. The record covers offline Ghidra analysis of one small library
copy. The full test suite was not run; focused tests only.

Labels: **[O]** observed (a log line, an exit code, a file byte, a command result); **[I]**
inference from [O]; **[A]** assumption; **[U]** unknown.

## Summary

- **Real import works on macOS.** `headless-import --run` imported a copy of
  `libupdatertalk.so` into a new project under `artifacts/ghidra-headless-verify/`
  (`Import succeeded`, `Analysis succeeded`, exit 0) [O].
- **Real import works in the Linux container.** The same input, the same command shape, the
  container's Ghidra 12.2 and JDK 25.0.5, writing under `/out` (`Import succeeded`, exit 0) [O].
- **Two launcher bugs found by the real run and fixed.** (a) `analyzeHeadless` aborts with
  `Directory not found` unless the project directory already exists; the launcher now creates it
  before `--run`. (b) `analyzeHeadless` exits **0** when it refuses an import (a duplicate program
  name without `-overwrite`); the launcher now streams the output and returns 1 on
  `Import failed` / `Analysis failed` / `Abort due to error` markers [O].
- **`-overwrite` behaviour.** Without the flag a second import of the same name is refused
  (`Found conflicting program file in project`, `Import failed`). With the flag the old program is
  removed and re-imported (`Removed conflicting program file`, `Import succeeded`) [O].
- **Language pinned to `AARCH64:LE:64:v8A`.** The Ghidra language definitions show `v8A` is the
  generic ARMv8.5-A little-endian variant; `AppleSilicon` adds Apple AMX extensions and selects
  the Apple compiler spec (`AppleSilicon.ldefs`, `AARCH64_apple.cspec`). The import log reads
  `Using Language/Compiler: AARCH64:LE:64:v8A:default` on both hosts [O]. The `AppleSilicon`
  language was not itself imported (see Unverified) [U].
- **JDK minimum now comes from Ghidra.** `application.java.min=25` is read from
  `<ghidra_home>/Ghidra/application.properties` (fallback 21). The live macOS preflight reports
  PASS (`Ghidra JDK ... (java 27)`, `java_min 25`) [O].
- **Linux-only failures in the focused suite:** one, a mocked preflight test that assumed a macOS
  host, fixed by pinning the platform; one pre-existing failure in `tests/test_repository_layout.py`
  (`containers/` added to the repository root by commit `4c2a8422` but absent from the allowlist),
  fixed by allowing that top-level directory. Both were visible on Linux; the layout failure
  also reproduces on macOS [O].

## Inputs and identities

| Item | Value |
| --- | --- |
| Input | `artifacts/a6700-boot/analysis/usr_full/lib/libupdatertalk.so` (repository-untracked capture) |
| Input size / SHA-256 | 5896 bytes / `8f7f7b8a334277f49be200b69cba36a689690a00be238ed9394d0aa2d7c541e5` (`shasum -a 256`; `file`: ELF 64-bit LSB shared object, ARM aarch64, stripped) |
| Ghidra | 12.2 PUBLIC (macOS: Homebrew `ghidra`, `/opt/homebrew/opt/ghidra/libexec`; `application.version=12.2`) |
| JDK (macOS) | Homebrew `openjdk` 27.0.1 (`/opt/homebrew/opt/openjdk`), chosen by the newest-first Homebrew JDK search |
| Container | `bionz-re-tools:latest` (image id `add4d006c06c`), Ubuntu 24.04.5 aarch64, Ghidra 12.2 at `/opt/ghidra`, OpenJDK 25.0.5 (`/opt/java-25`) |
| Host | macOS (Darwin 27.2.0, arm64); Docker 29.8.2 |

## Commands and outcomes

Dry run first: `python3 -m tools.research.ghidra_mcp headless-import --file <input> --sha256
8f7f7b8a...541e5 --project-dir artifacts/ghidra-headless-verify/projects --project-name
libupdatertalk-aarch64` printed `JAVA_HOME=/opt/homebrew/opt/openjdk` and the analyzeHeadless argv
with `-processor AARCH64:LE:64:v8A` and no `-noanalysis` (input under 64 MiB). Then, with `--run`:

| Run | Log (under `artifacts/ghidra-headless-verify/logs/`) | Exit | Wall time | Result |
| --- | --- | ---: | ---: | --- |
| 1, before fix (project dir missing) | not kept (overwritten by run 1 retry) | 1 | 4.2 s | `ERROR Abort due to error: Directory not found: .../projects` [O] |
| 1, fresh import | `import-1-fresh.log` | 0 | 6.0 s | `Import succeeded`, `Analysis succeeded`; 2 decompile warnings on EXTERNAL blocks (`pcode error at 00112030/00112020`) [O] |
| 2, duplicate, pre-fix launcher | `import-2-duplicate-no-overwrite.log` | **0** | 4.1 s | `Found conflicting program file`, `Import failed` while the launcher exited 0 [O] |
| 3, duplicate, fixed launcher | `import-3-duplicate-fixed-launcher.log` | 1 | 4.5 s | same log, launcher message `analyzeHeadless logged a failure although it exited 0` [O] |
| 4, `--overwrite` | `import-4-overwrite.log` | 0 | 7.5 s | `Removed conflicting program file`, `Analysis succeeded`, `Save succeeded`, `Import succeeded` [O] |

Linux container (`containers/re-tools/run.sh -- bash -c ...`, command run from `/tmp/repo`, a
copy of the repository, with the same `ghidra_mcp headless-import` argv and `--project-dir
/out/linux-import/projects`; logs under `artifacts/container-out/linux-import/logs/`):

| Run | Exit | Wall time | Result |
| --- | ---: | ---: | --- |
| fresh | 0 | 9.5 s | `Import succeeded` [O] |
| duplicate | 1 | 5.6 s | `Found conflicting program file`, `Import failed`, launcher error [O] |
| `--overwrite` | 0 | 9.7 s | `Import succeeded` [O] |

`installed_jdks()` inside the container returned `/usr/lib/jvm/java-25-openjdk-arm64/bin/java`
and `java-1.25.0-openjdk-arm64`; `resolve_java` returned `/opt/java-25/bin/java` (`JAVA_HOME`);
`ghidra_java_min("/opt/ghidra")` returned 25 [O].

## Language decision

`Processors/AARCH64/data/languages/AARCH64.ldefs` defines `AARCH64:LE:64:v8A` ("Generic ARM64
v8.5-A LE instructions, LE data", `AARCH64.cspec`). `AppleSilicon.ldefs` defines
`AARCH64:LE:64:AppleSilicon` ("AppleSilicon ARM v8.5-A LE instructions, LE data, AMX
extensions", `AARCH64_apple.cspec`). The A6700 binaries are Linux AArch64 ELF (`file`
output above, `ld-linux-aarch64.so.1` interpreter on the executables), so the generic
`v8A` is the correct pin [I]. `DEFAULT_PROCESSOR` in `ghidra_mcp.py` is `AARCH64:LE:64:v8A`
with a comment giving this reason.

## Java minimum

`application.java.min=25` in `application.properties` (also `application.java.compiler=25`).
`ghidra_mcp.ghidra_java_min()` reads that key (CRLF and spacing tolerated, commented keys
ignored); the fallback 21 applies only when the file or key is absent. `a6700_preflight`
`check_java()` uses the resolved minimum for the status, the "newer JDK" search and the install
hint (`brew install openjdk@25`, `apt install openjdk-25-jdk`). `env --json` now reports
`java_min`. The `openjdk@25` Homebrew formula exists on this host (`/opt/homebrew/opt/openjdk@25`).

## Other fixes in the same change

- `tests/test_agents_md_archive_integrity.py` resolves `AGENTS.md` or `AGENTS.MD` (the tracked
  spelling) and fails when neither exists; it no longer skips. Verified on Linux (case-sensitive)
  and macOS.
- `tests/test_repository_layout.py`: `containers` added to `TOP_LEVEL_DIRECTORIES`.
- `tests/test_a6700_preflight_env.py`: the install-hint test pins `host_platform` so it does not
  depend on the host OS.

## Focused tests

- Container (Linux, Python 3.12.3, `/opt/re-venv` pinned requirements): `tests.test_ghidra_mcp_headless`,
  `test_a6700_preflight_env`, `test_a6700_preflight`, `test_host_check`, `test_host_env`,
  `test_a6700_disasm`, `test_a6700_ghidra_manifest`, `test_agents_md_archive_integrity`,
  `test_repository_layout`, `test_knowledge_map`: **191 tests, OK, 0 skipped** (final code). The copy included `artifacts/a6700-boot/
  analysis/usr_full/bin/im.elf` so the one `im.elf` cross-check ran instead of skipping [O].
  Before the `im.elf` copy the run had 1 skip; before the fixes it had 2 failures (see above).
- macOS (repository `venv/`, `-q`): the same ten modules, **191 tests, OK, no skips** [O].

## Failures and receipts kept

- The first real attempt aborted on the missing project directory; its log was overwritten by
  the retry. The abort line is quoted above [O].
- Run 2 is kept as the pre-fix exit-0 receipt for a refused import [O].
- Two decompile warnings (`pcode error ... EXTERNAL block`) appear in the fresh analysis; they are
  left as found and not interpreted here [U].

## Unverified

- **Windows:** not run. The new code paths (`run_headless` via `subprocess.Popen` with
  `encoding="utf-8"`, `analyzeHeadless.bat`, the `openjdk-`/`Microsoft` JDK hints, `mkdir` on a
  Windows path) are untested there. Only mocked tests cover them.
- **`AppleSilicon` as a comparison:** no import with `AARCH64:LE:64:AppleSilicon` was run; the
  decision rests on the language definitions and the binaries' Linux ABI.
- **Analysis quality:** the imported library was not decompiled or checked against any reference;
  the import itself is verified, not the analysis result.
- **Other Linux distributions and WSL:** only the Ubuntu 24.04 container image was run; no
  native Linux host, no WSL.

## Next boundary

Run the same two-step check (`--run`, then duplicate refusal) on one larger a6700 program (at or
above 64 MiB, which defaults to `-noanalysis`) before relying on the launcher for production
imports, and run the Windows `headless-import` path on a Windows host.
