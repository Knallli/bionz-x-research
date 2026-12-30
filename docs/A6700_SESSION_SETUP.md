# ILCE-6700 (`sony-a6700`) session setup

Start-of-session checklist for work on the ILCE-6700 QEMU machine and its Ghidra project.
It covers environment checks, the shared Ghidra MCP server, probe conventions, where the
current state lives, and how parallel agents divide the work. Research results belong in
evidence records and the [qemu-a6700 map page](map/qemu-a6700.md), not here.
Every tool and its invocation: [A6700_TOOLS.md](A6700_TOOLS.md).

## 0. Repository layout (split of 2026-12-09)

**Emulators commit hashes.** The unpublished `emulators` commits were rewritten once before publication (2026-12-24:
camera-unique values were replaced by synthetic ones). Commits cited in the docs use the new hashes; binary names, build ids
and run receipts from before the rewrite still carry the old ones.

The organisation split the former single repository into sibling repositories
([AlphaPrism-dev/workspace](https://github.com/AlphaPrism-dev/workspace) lists them in `repos.lock`;
no Git submodules). For ILCE-6700 work two of them matter:

| Repository | Owns | ILCE-6700 content |
| --- | --- | --- |
| [`AlphaPrism-dev/emulators`](https://github.com/AlphaPrism-dev/emulators) | QEMU machines, overlays, patches, plugins | `emulators/qemu-a6700/` (machine and CP sources, `patch_*.py`, `install_machine.sh`, `build_qemu.sh`, `tools/` plugins and panel, its `AGENTS.md`) |
| [`AlphaPrism-dev/prism-research`](https://github.com/AlphaPrism-dev/prism-research) (this repository) | reverse engineering, evidence, maps, research tools | `tools/research/a6700_*`, `tests/test_a6700_*`, `docs/a6700-cp/`, `docs/A6700_*.md`, `docs/evidence/`, `docs/map/`, the git-ignored `artifacts/a6700-boot/` |

The extraction kept the history and the `emulators/<machine>` prefix, so every
`emulators/qemu-a6700/...` path in an evidence record or map claim is still valid: read it relative to
the emulators checkout. The other split repositories (`prism-loader`, `prism-mods`, `devices`,
`prism-manager`, `look-lab`, `website`) hold no ILCE-6700 simulator code.

**Checkout.** Use the workspace layout on every host that builds or runs QEMU (WSL sees the same
folders under `/mnt/c`):

```text
AlphaPrism/                  # git clone https://github.com/AlphaPrism-dev/workspace.git AlphaPrism
  emulators/                 # git clone https://github.com/AlphaPrism-dev/emulators.git
  prism-research/            # this repository: a clone, or a link to an existing checkout
```

`workspace/bootstrap` creates it; `-LinkLocalResearch <existing checkout>` links an existing
checkout (Windows: directory junction) so its `venv/`, `artifacts/` and Syncthing folder stay where
they are.

**How the two sides find each other.** Nothing is copied between the repositories.

- Research side: `project_paths.emulators_location()` returns the emulator trees. Order: the host
  config key `emulators` (`ALPHAPRISM_EMULATORS`, or pinned in
  `artifacts/.host-state/<platform>/hostconfig.json`; a wrong value is an error), then a sibling
  clone `../emulators`, then the pre-split `emulators/` directory of this checkout. A linked
  checkout resolves to its real path, where no sibling exists, so pin the key there:
  `"emulators": "<path of the emulators checkout>"` (Windows and WSL each have their own file).
  Tests and `a6700_preflight` use the resolver; the preflight row `emulator sources` names the copy
  in use and warns when the pre-split copy is used or differs from the checkout.
- Emulator side: `build_qemu.sh` (plugin output) and `tools/a6700_panel.py` need the research
  checkout for `artifacts/` and `tools/research/`. Order: `PRISM_RESEARCH_ROOT`, the checkout that
  contains the emulator directory (pre-split), then a sibling named `prism-research` or
  `bionz-x-research`. No match is an error.

**Keeping the boundary.** While upstream `prism-research` still tracks `emulators/`, its
`emulators/qemu-a6700/` is a frozen pre-split copy that nothing builds or tests once the emulators
checkout is found. To hide that copy in a full checkout, use the following command. It replaces
existing sparse-checkout rules, so preserve any custom patterns first.

```sh
git sparse-checkout set --no-cone '/*' '!/emulators/qemu-a6700/'
# Undo with git sparse-checkout disable
```

After that a tool that finds no emulators checkout fails on the missing path instead of silently
using old sources. Do not commit emulator code to this repository, and do not commit decompiled
output, firmware-derived data or evidence records to the emulators repository.

**Where a change goes.**

| Change | Repository |
| --- | --- |
| Machine model, device window, opt-in or default-on property, QEMU core patch, TCG plugin, panel | `emulators` |
| Runner, gate, snapshot ladder, analysis tool, hermetic test | `prism-research` |
| Evidence record, map claim, FINDINGS, INVENTORY, handoff | `prism-research` |

A change that spans both (for example a new machine property plus its runner option, test and
record) is two commits and two linked pull requests. Merge order: `emulators` first, then
`prism-research`, whose record cites the emulators commit that carries the code. Build identity is
unchanged: a run is a receipt for the QEMU binary it names, and `qemu binary vs sources` in the
preflight compares that binary with the sources of the copy in use.

**Tests.** A test that needs only the emulator directory (patch scripts on synthetic QEMU files,
source-contract checks, the panel) lives in the emulators repository under
`emulators/qemu-a6700/tests/` (`python -m unittest discover -s emulators/qemu-a6700/tests`). A test
that needs the research tools stays in `tests/` here. The few that compare research tables or
runners with the machine sources (`test_a6700_default_on`, `test_a6700_mtg_status`,
`test_a6700_vph_sync`, the window-coverage case of `test_cpmap_domains`) read them through the
resolver and skip when only the frozen pre-split copy is available, so run this suite in the
workspace layout after an emulator change and before either pull request. Decompiled output and raw
evidence never go to the emulators repository.

**Reproducing from inputs.** Inputs, their identities and the one bootstrap command:
[REPRODUCE_A6700.md](REPRODUCE_A6700.md). `scripts/bootstrap` ends with
`python -m tools.research.a6700_setup` (flags: `--list`, `--only <steps>`, `--skip <steps>`,
`--verify`; env `BOOTSTRAP_SKIP_SETUP`, `BOOTSTRAP_SETUP_ARGS`), which runs each tool's
`ensure_ready()` in dependency order. `python -m tools.research.a6700_inputs [--verify]` checks the
inputs against `tools/research/a6700_inputs.toml`.

## 1. Checklist

Commands below use the macOS/Linux interpreter path `venv/bin/python`. On the Windows host use
`venv\Scripts\python.exe` (Git Bash: `venv/Scripts/python.exe`); WSL-side tools (QEMU runs,
`a6700_gate_run`) use the WSL venv. See the Windows box in section 2.8.
Repository-wide text searches use the ripgrep `Grep` tool with a `path` or `glob` that skips
`artifacts/`, `venv/` and `.git/`; a Bash `grep -r` from the root walks the multi-GB artifacts
tree and runs past the tool timeout (F-109).

1. Run the read-only preflight from the repository root:

   ```sh
   venv/bin/python -m tools.research.a6700_preflight          # --json for a machine-readable copy
   ```

   It prints a PASS/WARN/FAIL table and exits 1 on any FAIL. It checks the QEMU binary
   (`QBIN`) and whether `sony-a6700*.c` changed after it was built, the eMMC base and
   `Backup.bin` selected by `A6700_EMMC` / `A6700_BACKUP`, the other boot inputs, running
   `qemu-system-aarch64` processes (pid, elapsed time, run directory, gdb port, HMP/serial
   sockets), gdb ports 1234-1240, which project each Ghidra port 8089-8092 serves, free disk,
   the Python interpreter and modules, Java, and the newest analysis reports. Host RAM is not
   checked: it is never a reason to skip or limit a run. It starts, stops and modifies nothing.
   Ports are tested by a local bind, never a connect: opening a QEMU gdbstub connection
   pauses that guest.
2. A running QEMU in the table belongs to someone until shown otherwise. Kill a QEMU only
   if your own session started it. If an orphan blocks you, report its pid and run
   directory to the session owner instead.
3. Read the map first: `venv/bin/python -m tools.research.knowledge_map query <term>` (`--short`
   prints only headers, frontier State and record ids; `--limit N` caps the matches) and
   [map/qemu-a6700.md](map/qemu-a6700.md), then the newest handoff and reports (section 4).
4. Check the Ghidra MCP server state before planning static work:
   `python -m tools.research.ghidra_mcp status --all`, then `start --all` if a server is down
   (section 2).
5. Changing the machine? Build your own QEMU tree, never the shared one (two `ninja` runs in
   one build directory corrupt it, and installing your sources overwrites another agent's):

   ```sh
   sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/q11.1.4/qemu-11.1.4 ~/qemu-a6700-build/<id>
   QBIN=~/qemu-a6700-build/<id>/qemu-11.1.4/build/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_run ...
   ```
   `build_qemu.sh` finds the F-060 base tree itself (`A6700_BASE_TREE`, else `<build root>/{q11.1.4/,}qemu-11.1.4`)
   and lists the trees it sees when the path argument is wrong (F-193).
   Reuse one working tree for every experiment (section 3.2.1): a new private tree is a 1.4 GB clone, and
   `a6700_store_gc --trees` deletes the old ones.

   **WSL host (2026-12-09, F-060, F-085):** the canonical base tree is
   `~/qemu-a6700-build/q11.1.4/qemu-11.1.4`. Since F-085 it holds the E9613 core patches
   (`patch_rr_cursor.py`, `patch_plugin_vcpu_index.py`: `accel/tcg/plugin-gen.c`,
   `tcg-accel-ops-rr.c`), so its core files equal the `f142` and `e9644` trees and the build-tree guard
   is quiet for HEAD builds; the two original files are kept in `~/qemu-a6700-build/q11.1.4-core-backup-f085`.
   Clone from that tree. `~/qemu-a6700-build/src/qemu-11.1.4` has different core files and builds from it do
   not match. Old rungs stay pinned with their old binaries (e9590: `mtgst-e9607eq-fed95516`, f142:
   `f142-2c928aee`); a rung saved by an older binary loads under a newer one through the rung's recorded
   rebind or machine identity (`<rung>/layout-rebind.json`, section 3.2 "Rung identity"; the
   `A6700_REBIND_QEMU` environment variable is deprecated). The HEAD binary of 2026-12-09 is
   `bins/f085-head-a87ceb01` (emulators `083356d`, tree `f085/qemu-11.1.4`); presets `f085-head` (its own
   rungs, `f085-e*`) and `f142-on-f085` (rungs f142-e80000/e79000).
   A load refused for `ap_identity_sha256` now also lists the differing AP identity keys (recorded ->
   current, from `<rung>/ap/<tag>.manifest.json`) and, when a `backing/*` key differs, the hint
   `set A6700_EMMC=<recorded backing/path>` (F-175; diagnostic only, acceptance is unchanged).
   `a6700_gate_run --budget` is absolute guest seconds and must exceed the rung epoch / 1000.

   The first call clones the source tree (copy-on-write on APFS, no `build/`), installs the
   repository's machine sources into the clone and builds it; later calls rebuild
   incrementally. The script prints the `QBIN` to use.

   **`a6700-build` (single build, E6700037; `emulators/qemu-a6700/a6700-build [--commit REV]`).** Output: `<build root>/bins/<C12>-<sha8>/` (`qemu-system-aarch64`, `build.json`, `machine-identity.json`, `plugins/`); the build root is `A6700_QEMU_BUILD`. The tree is built at one fixed path, `<build root>/src/q11.1.4-work`, so the compile commands and the ccache keys are the same for every commit; at the end it is renamed to `<build root>/src/q11.1.4-<C12>`. One build at a time: the lock is the directory `<build root>/src/.a6700-build.lock`, and a second build exits 2 (remove the lock only when no build runs). The compiler cache is on by default: `cc`, `clang`, `c++` and `clang++` go through `ccache` (wrappers in `<build root>/ccache-bin`, cache in `<build root>/ccache`, compiler check by content; never the home directory). `A6700_CCACHE=0` turns it off; `A6700_CCACHE_DIR` moves the cache. Measured on the owner's host: a cold build takes 227 s, warm builds take 82 to 108 s at 99.4 % cache hits. The same sources give the same binary (sha256), also after a commit that changes only `*.md` or `tests/`, so the boot checkpoints (section 3.11) stay valid.

The repository `venv/` exists on the macOS checkout (Homebrew Python 3.15.2, unicorn 2.1.4,
capstone 5.0.9, pyelftools); the preflight reports the interpreter it ran under. `capstone`
is needed by several disassembly helpers; a WARN for it is expected in any interpreter that
lacks it. Bare Homebrew `python3` (3.15.2) lacks `unicorn`, `capstone` and `pyelftools`, so
test modules that import them fail under it. Agents run focused modules only
(`venv/bin/python -m unittest discover -s tests -p 'test_a6700_*.py' -q`) during work. Nobody
runs the full suite (about 4 min) unless it is absolutely necessary, for example a change to
shared infrastructure that many modules import; then say why in the report. New tests only where real logic could regress; wording, labels and
doc changes get a manual check, not a test (keeps the suite lean).

## 2. Ghidra MCP

Three shared headless GhidraMCP 7.1.0 servers run, one project each; a fourth is started on
demand. The table is `A6700_SERVERS` in `tools/research/ghidra_mcp.py`, the single source the
preflight, `a6700_env`, the manifest, the strmap builder and the MCP client config read.

| Port | Project (`~/ghidra-projects/`) | Programs | MCP server (Claude Code tool prefix) |
| --- | --- | --- | --- |
| 8089 | `a6700-headless.gpr` | 147: `/cp/cpapp-b.bin`, `im.elf`, kernel, 120 `.ko`, libraries | `ghidra` (`mcp__ghidra__*`) |
| 8090 | `a6700-appfw-full.gpr` | `/appFw.so`, fully analysed | `ghidra-appfw` (`mcp__ghidra-appfw__*`) |
| 8091 | `a6700-cp.gpr` | `/cpapp-b.bin` | `ghidra-cp` (`mcp__ghidra-cp__*`) |
| 8092 | `a6700-cp-loader.gpr` | AArch64 loaders (section 2.7), on demand | none; use HTTP |

```sh
venv/bin/python -m tools.research.ghidra_mcp status --all     # which project each port serves
venv/bin/python -m tools.research.ghidra_mcp start --all      # start the missing shared servers
venv/bin/python -m tools.research.ghidra_mcp start --port 8092  # a registry port picks its project
venv/bin/python -m tools.research.ghidra_mcp stop --port 8090   # only a server this host started
```

Pid and log files live in `artifacts/.host-state/<platform>/` (never synced). Each server also
listens on a unix socket `$TMPDIR/ghidra-mcp-$USER/ghidra-<pid>.sock`. Do not start a second
server against the same project; it is locked by the running one. Never stop a server other
agents are using.

**Read-only guard (F-118).** The GhidraMCP server opens programs read-write and serves save and edit
tools, so `ghidra_mcp start` runs each shared port behind `tools/research/ghidra_guard.py`: Java
listens on `port + 1000` (127.0.0.1) and the guard on the public port forwards only the paths the
server's `/mcp/schema` marks `read_only`, plus `open_program`, `close_program` and `switch_program`, and the pure lookups `get_function_containing` and
`get_function_by_address` (F-148: some schemas leave them unmarked).
`save_program`, `save_all_programs`, every edit tool and `exit_ghidra` return HTTP 403 with a
message. `open_program` may still report `read_only: false`; nothing can be written through the
guard. `status --all` prints `guard on` or `guard OFF` per port; a server started before the guard
existed shows `guard OFF` until it is restarted at a time no one else uses it. The unix socket of
the Java process is not guarded; the pinned bridges use TCP only. `--writable` is refused on 8089-8092
and is meant for a private server on another port. Annotations go to the derived projects
(`tools.research.annotations`), never to the shared ones. `start --port <shared port> --allow-scripts`
enables `run_script_inline` and `run_ghidra_script` on that server and forwards them through the
guard (off by default; restart the server to switch). It is for query scripts (batch xrefs, listings,
bulk name lookups): the save and edit tools stay refused, but a script that edits changes the program
in the server's memory until the restart, and a script that saves would change the project, so a
script on a shared port never edits and never saves. On 8089 the `ghidra` MCP tool list has no
`get_xrefs_to`; call the HTTP endpoint (section 2.4 examples) or use `get_functions fields=callers`.

**Ghidra fallback chain and MCP envelope (F-226).** Many CP functions (vtable-only methods, for example
`0xBF2EF2`) have no Ghidra function entry: `disassemble_function` and `force_decompile` answer 404 and that is
not a negative result. Fall back in this order: `force_decompile` -> `disassemble_bytes` (a range) ->
`a6700_disasm disasm cp --addr A --count N` (CP VAs need `--cp` or `--space ghidra`; the default file space
mis-decodes them). `get_functions` needs `program` when several programs are open. The MCP wrapper returns
`{content:[{type:"text", text:"<json>"}]}`: parse `JSON.parse(r.content[0].text)` (for example `.decompiled`);
slicing the object as a string shows `[object Object]`.

### 2.1 Calling it

`venv/bin/python -m tools.research.mcp_config write` generates `.mcp.json` (device-local) with
one stdio bridge per shared port, each pinned by `GHIDRA_MCP_URL`, `GHIDRA_MCP_PIN_URL=1` and
`GHIDRA_MCP_PROJECT`. A pinned bridge never follows socket discovery to another instance, so
nobody needs `connect_instance`, which re-points every agent that shares the bridge; never call
it. In Claude Code the tools are deferred: load them with ToolSearch (for example
`select:mcp__ghidra-cp__list_open_programs` or the query `+ghidra-cp decompile`; tools of an
unloaded group appear after `load_tool_group`, section 2.2). In a Code Mode
harness (Codex) call them inside `execute` and discover them with `search`:

```js
const r = await search({ query: "decompile function", namespace: "ghidra" });
const p = await tools.ghidra.list_open_programs();
```

When more than one program is open, pass `program=` on every call; omitting it is an error.
Useful entry points: `list_instances`, `list_open_programs`, `list_project_files({folder:"/"})`,
`open_program`, `analysis_status`, `search_tools`, `check_tools`.

### 2.2 Tool groups

Only `function`, `listing` and `program` load by default. Load the others you need before
calling their tools:

```js
await tools.ghidra.list_tool_groups();
for (const g of ["xref", "symbol", "analysis", "datatype", "comment"])
  await tools.ghidra.load_tool_group({ group: g });
```

Available groups: `analysis`, `comment`, `datatype`, `decompile-tree`, `documentation`,
`emulation`, `function`, `getter`, `headless`, `listing`, `malware`, `program`, `project`,
`server`, `symbol`, `utility`, `xref`. Loading is server-wide, so another agent may already
have loaded them; `check_tools` tells you whether a tool is callable now.

### 2.3 Address conventions

| Program | Ghidra image base | Ghidra address |
| --- | --- | --- |
| `.so` / `.ko` (from `artifacts/a6700-boot/analysis/usr_full/`) | `0x100000` | ELF VA + `0x100000` |
| `im.elf` | `0x400000` | ELF VA (linked at `0x400000`) |
| `vmlinux.bin` | `0x0` | raw image offset; only ksymtab symbols are named |
| `vmlinux-kallsyms.elf` | `0xffffff8008080000` | kernel virtual address (matches `/proc/kallsyms`) |

Convert before comparing with `objdump`, gdb, guest `/proc/<pid>/maps` or report addresses,
and state which convention an address uses in every record. The canonical table, per-program
slides and drift check are in [A6700_ADDRESS_MAP.md](A6700_ADDRESS_MAP.md).

**Tool defaults differ (F-046):** Ghidra, the strmaps and `a6700_refs` print Ghidra addresses;
`a6700_disasm` prints addresses in its `--space` (default `vaddr` = ELF VA for an ELF, so
appFw.so sites are Ghidra - `0x100000`). The `xrefs` header names the space; add
`--print-space ghidra` to get a Ghidra column per site (for example `xrefs appFw.so 0x34bca4c
--space vaddr --print-space ghidra` prints `ghidra 0x03593dec  vaddr 0x03493dec`).
An `xrefs` call with no `--space` that finds nothing says so when the address may be a Ghidra address (F-188:
`a6700_strmap callers` prints Ghidra addresses, so `xrefs appFw.so 0x35D2190` reads another function; add
`--space ghidra`).
For an AArch64 ELF, calls into the PLT print the import (`bl #0x28a0  ; <osal_lock@plt>`), named
from `.rela.plt` through each `adrp x16 / ldr x17 / br x17` stub (F-101).

**Program identity (F-020):** the shared Ghidra projects were imported on another host, so
`executable_path` names that host's checkout. Never fix it in Ghidra (projects are read-only).
Compare by SHA-256 instead: the program option `Program Information` / `Executable SHA256`
(read-only `get_program_options`) against the local file. `a6700_string_index build` does this
and records `executable_identity` in the strmap meta: `same file`, `same file (sha matches) at
another host's path`, or `different file (sha differs)` (also printed as a warning).

### 2.4 Programs and analysis state (2026-11-29)

The 2026-11-29 audit recorded 144 programs in the project; section 2.6 records 135 for the
shared server on the same date. The two counts are not reconciled, so re-count with the MCP
before quoting either. The named programs include `im.elf`, `bootin.elf`, `sen.elf`, `ulogio.elf`,
`vmlinux.bin`, `vmlinux-kallsyms.elf`, both `av-cam-a6700*.elf`, the standalone CP image
`/cp/cpapp-b.bin` (section 2.7), the libraries `appFw.so`,
`AdjChkConfig.so`, `libObj.so`, `libgpe.so`, `libIMDB.so`, `libmpr.so`, `libosal_uipc.so`,
and all 120 kernel modules from `usr_full/kmod`. Most other `/usr/lib` libraries are
**not** imported; check `list_project_files` before assuming one is missing from the
firmware.

Known analysis gaps (details and workarounds in section 2.6):

- `/appFw.so` (89 MB) is not auto-analysed in the shared project: about 1,948 functions.
  Use the fully analysed copy in `a6700-appfw-full.gpr`, or create the function at the
  address and cross-check callers with `llvm-objdump`.
- `vmlinux.bin` is a raw image with only ksymtab symbols; use `/vmlinux-kallsyms.elf`.

Do not run full auto-analysis of large programs (`appFw.so`, `vmlinux.bin`,
`av-cam*.elf`) in the shared instance: it blocks every other agent for a long time and
competes for the 4 GiB heap. Analyse a bounded address range, or use a separate project
(for example `~/ghidra-projects/a6700-appfw-full.gpr`) agreed with the session owner.

### 2.5 Importing a binary

Import from the extracted tree, not from `/tmp` copies, so the source path stays
stable:

```js
await tools.ghidra.import_file({
  file_path: "<repo>/artifacts/a6700-boot/analysis/usr_full/lib/<name>.so",  // absolute path
});
```

Keep the `0x100000` base for `.so`/`.ko` so addresses match the other programs. Check the
file was not already imported, and import only what your task needs.

### 2.6 Ghidra tooling status

Audited 2026-11-29 (GhidraMCP 7.1.0, Ghidra via Homebrew).

| Item | State | Use |
| --- | --- | --- |
| Shared server | `ghidra_mcp`, `-Xmx4g`, TCP 8089 + unix socket, project `a6700-headless` (147 programs in the 2026-12-01 manifest, section 2.9) | All agents; never restart it while others work |
| Tool groups | only `function`, `listing`, `program` load at server start | Load `xref`, `analysis`, `datatype`, `symbol`, `comment` first (section 2.2) |
| `/appFw.so` (shared) | not analysed, ~1,948 functions | Bounded work only; never `reanalyze` here (~29 min in the shared heap) |
| `~/ghidra-projects/a6700-appfw-full.gpr` | `/appFw.so` fully analysed: 93,477 functions, 469,560 symbols | Open it in a **second** server (below) for appFw xrefs/decompiles |
| `/vmlinux-kallsyms.elf` | ELF rebuilt by `vmlinux-to-elf` from `vmlinux.bin` (kernel `4.9.337-scel+`, base `0xffffff8008080000`): 41,265 kallsyms symbols, not auto-analysed | Use instead of `/vmlinux.bin` for kernel names; source and listing in `artifacts/a6700-boot/analysis/vmlinux-kallsyms.{elf,txt}` |
| Kernel modules | all 120 `usr_full/kmod/*.ko` imported and analysed (`compass.ko` is a 2 KiB stub with 0 functions) | Base `0x100000`; `.text` usually starts a little above the base (e.g. `dmm.ko` `.text` = `0x100028`) |
| Userland | `bootin.elf`, `sen.elf`, `ulogio.elf`, `AdjChkConfig.so` analysed; `libmpr.so` imported without analysis | Import other `/usr/lib` files on demand (section 2.5) |
| `/im.elf` | imported from a `/private/tmp` copy | Hash-check it against `usr_full/bin/im.elf` before citing; re-import from `usr_full` if they differ |

**The fully analysed appFw (8090).** Use the `ghidra-appfw` MCP server or plain HTTP. If it
is down, `ghidra_mcp start --port 8090` starts it with its registry project, program and 5 GiB
heap (log/pid in `artifacts/.host-state/<platform>/ghidra-mcp-8090.{log,pid}`):

```sh
curl -s http://127.0.0.1:8090/get_metadata        # function_count 93,477
curl -s 'http://127.0.0.1:8090/force_decompile?address=0x35c0a18'
curl -s 'http://127.0.0.1:8090/get_xrefs_to?address=0x35c0b6c'
curl -s 'http://127.0.0.1:8090/get_functions?function=0x35c0b6c'
```

Addresses in that server are appFw ELF VA + `0x100000` (for example the frame-loop setup
`0x190c144` is `0x1a0c144`, and `0x35c0a18` is the sync helper `0x34c0a18`). Never stop a
server by pattern (`pkill -f GhidraMCPHeadlessServer` matches all of them); use
`ghidra_mcp stop --port <port>`, and only for a server nobody else is using.

**Other host tools.** Run `bash scripts/bootstrap.sh` (macOS/Linux) or
`scripts/bootstrap.ps1` (Windows) once per device: it creates the repository `venv/`,
installs `requirements-tools.txt` and pins the host paths (see
[HOST_SWITCHING.md](HOST_SWITCHING.md)). `python -m tools.research.host_check` prints the
resolved interpreter and tool roots. The QEMU build venv
(`~/qemu-a6700-build/venv` on the reference host) has unicorn 2.1.4 and pyelftools. Its
capstone reports `capstone.__version__` 5.0.7, but pip metadata for capstone is 5.0.9 in both
this venv and `./venv`, matching the repository pin (`pyproject.toml`, `requirements.txt`).
So the 5.0.7 value is the binding's attribute, not a version drift. `vmlinux-to-elf` lives in its own venv under
`artifacts/tools/vmlinux-to-elf-venv`. `llvm-objdump`/`llvm-nm`/`llvm-readelf` are in
`/opt/homebrew/opt/llvm/bin` (not on `PATH`); `dtc` and `lldb` are available; there is no
`aarch64-linux-gnu-objdump` and no gdb, so use `tools/research/gdb_rsp.py` for the gdbstub.

### 2.7 CP firmware (`cpapp-b.bin`) and the swarm

The standalone CP image is imported in the shared project as `/cp/cpapp-b.bin`
(17,892,024 B, `ARM:LE:32:v7`, image base `0x00108000`, 48,731 functions, 179,263 symbols).
The image is flat ARM32 with a Thumb-2 body; **Ghidra address = file offset + `0x108000` =
runtime VA**, so the evidence and the QEMU guest use the same numbers as Ghidra.

Query it over plain HTTP on the shared server; this does not move the bridge's global
instance and is safe for parallel workers:

```sh
P='program=/cp/cpapp-b.bin'
curl -s "http://127.0.0.1:8089/get_metadata?$P"
curl -s "http://127.0.0.1:8089/get_functions?$P&function=0xC00FA8"
curl -s "http://127.0.0.1:8089/get_xrefs_to?$P&address=0x019D8070"
curl -s "http://127.0.0.1:8089/get_function_call_graph?$P&function=0xC00FA8&depth=2"
curl -s "http://127.0.0.1:8089/search_strings?$P&query=dmm_module"
```

Rules for the shared CP program:

- Read-only by default. Do not run program-wide auto-analysis, do not call
  `disassemble_bytes` on a Thumb range (E9217 records one such call at
  `0xC01B80..0xC01BE3` that put ARM instructions into Thumb code), and do not close a
  program another worker opened.
- `function=0x...` must be a real function entry. For an interior address use
  `get_xrefs_to`/`get_xrefs_from`, or disassemble the bytes with `capstone` (the QEMU build
  venv has 5.0.7).
- For byte-level strings, references, callers, jump tables and MMIO offsets, use
  `a6700_refs` (section 2.11), the one static-query entry point: `find REGEX` (strings and
  their references), `who` / `who --data` (callers, xrefs), `strings`, `switch`, `check`,
  `mmio`, `mmio --census` (F-030). `cp_image_index` remains only as the raw scanner behind
  `find` and `mmio --census`.
- The E9217 entry points are listed below; add a row only with a new evidence receipt.

| Address | Role in E9217 | Used by |
| --- | --- | --- |
| `0x00BFFA2E` | builds the `0x022A32E0` tables, calls the parser, loops over `0x50` records | `INIT1` |
| `0x00C00FA8` | unit-config parser: `0x50` blocks + `0x14` records via `GetConfigData` | `FUN_00BFFA2E` |
| `0x00591F04` | `dmm_module_GetConfigData`: resource id -> 64-bit address -> window map -> copy | parser thunk |
| `0x00BCCEDA` | 24-bit resource-id lookup (type 8), returns the two words of the entry | `GetConfigData` |
| `0x00CD0960` | four 8-word window records (segments `0x5`, `0x8`, `0xFE000000`, `0xFE800000`) | `GetConfigData` |
| `0x00C02BEE` | installs the device-registry table; writer of `0x019D8070` at `+0x76` | after a successful parse |
| `0x00C02C6E` | reads the installed registry (`ldr r0,[0x019D8070]`) | `INIT1` |
| `0x00C01540` | OSAL queue request `0x8F0139`/`0x8F013A` in the same init path | `INIT1` |

`DmmCfg.bin` in the same directory is the matching stream, not just a look-alike: it has a
`0x50` block, eleven `0x14` records, a `-1` terminator at file `0x12C`, a sentinel `0x50`
block at `0x140`, then the second table. `venv/bin/python -m tools.research.cp_unit_config check
artifacts/a6700-boot/cp-fw/DmmCfg.bin` validates the whole stream (E9218). The stock loader's
placement at `0x09A08E00` and its choice of the map-B record are still open (F14).

**AArch64 loader project.** The skipped loader stage is AArch64, not ARM. A separate
project holds the three raw AArch64 images imported with `AARCH64:LE:64:v8A` (not the ARM
language):

| Project | Program | Ghidra base | Functions |
| --- | --- | --- | ---: |
| `~/ghidra-projects/a6700-cp-loader.gpr` | `/loader_spi.bin` | `0x0` (file offset) | 156 |
| `~/ghidra-projects/a6700-cp-loader.gpr` | `/mini_ldr.bin` | `0x0` (file offset) | 83 |
| `~/ghidra-projects/a6700-cp-loader.gpr` | `/DGU.bin_` | `0x0` (file offset; runtime base `0xFE040800`) | 33 |

It is served on `http://127.0.0.1:8092` by
`python -m tools.research.ghidra_mcp start --port 8092 --project
~/ghidra-projects/a6700-cp-loader.gpr --program loader_spi.bin`; pass
`program=/mini_ldr.bin` or `program=/DGU.bin_` on a call to switch. `MIS.bin` is a data
container (`MIS_HEAD`), not code, and is not imported. If you create another raw import,
use `-processor AARCH64:LE:64:v8A -loader BinaryLoader`; never import these files as
`ARM:LE:32:*`.

### 2.8 Host notes: macOS, Linux and Windows

**macOS (Homebrew).** Checked 2026-12-01 on this checkout. The paths are the Homebrew defaults in
[HOST_SWITCHING.md](HOST_SWITCHING.md).

- **Ghidra:** Homebrew `ghidra` 12.2 (`/opt/homebrew/opt/ghidra` links to
  `Cellar/ghidra/12.2`); `GHIDRA_HOME` is `/opt/homebrew/opt/ghidra/libexec`. Ghidra 12.2
  declares `application.java.min=25`.
- **analyzeHeadless:** `/opt/homebrew/opt/ghidra/libexec/support/analyzeHeadless`. It is not
  on `PATH`; call it by full path.
- **Java:** the system `java` is OpenJDK 17.0.21 and is too old. The launcher takes the newest
  Homebrew JDK first (`/opt/homebrew/opt/openjdk`, 27.0.1 on 2026-12-01), which satisfies the
  minimum. The minimum is read from `<ghidra_home>/Ghidra/application.properties`
  (`application.java.min=25` for Ghidra 12.2). To pin another JDK, set `A6400_GHIDRA_MCP_JAVA`;
  Homebrew `openjdk@25` also works.
- **Processor:** import Ghidra programs for the A6700 Linux AArch64 binaries with
  `AARCH64:LE:64:v8A` (generic ARMv8.5-A). Not `AARCH64:LE:64:AppleSilicon`, which adds Apple AMX
  extensions and the Apple compiler spec. This is the default of `headless-import` (E9318).
- **Headless import:** `ghidra_mcp headless-import --run` was verified on a copied library
  (E9318): it creates the project directory, refuses a duplicate program name unless
  `--overwrite` is given, and returns 1 on `Import failed` even though analyzeHeadless exits 0.
- **LLVM:** `llvm-objdump`, `llvm-nm` and `llvm-readelf` are in `/opt/homebrew/opt/llvm/bin`
  (not on `PATH`).
- **gdb:** not installed. Use `tools/research/gdb_rsp.py` for the QEMU gdbstub.
- **Not used for A6700:** REA and `tools.research.rea_wsl_batch` (dropped), and the
  `symbol_index` Tier-2 daemon (Linux/WSL paths, a6400 bodies). Use the Ghidra servers, the
  strmaps and `a6700_disasm` (section 2.10) instead.
- **Ghidra jar output:** no `buildGhidraJar` target exists in the working tree (searched
  2026-12-01). An uncommitted `.gitignore` entry describes `/ghidra.jar` as build output copied
  to the repository root; no tool in the tree writes it. The MCP jar builds to
  `artifacts/tools/ghidra-mcp/src/target/GhidraMCP-7.1.0.jar`. Keep build output out of the
  repository root.

**Linux (native, no WSL).** `bash scripts/bootstrap.sh` creates `venv/` and pins the defaults
from `project_paths` (`~/ghidra_12.2_PUBLIC`, `~/sony-a6400-qemu-11.1.3`). Ghidra 12.2 declares
`application.java.min=25`: install a full JDK 25 (for example the `openjdk-25-jdk` package) and
set `JAVA_HOME`. The launcher tries `A6400_GHIDRA_MCP_JAVA`, `JAVA_HOME`, `JAVA`, `java` on
`PATH`, then the newest JDK under `/usr/lib/jvm`. `host_check` and `a6700_preflight` list
processes with `ps` (install procps if it is missing). `analyzeHeadless` is
`<ghidra_home>/support/analyzeHeadless`.

**Windows (native, PowerShell).** Run `scripts\bootstrap.ps1`; the interpreter is
`venv\Scripts\python.exe`. Windows has no default `GHIDRA_HOME`, so set it to the Ghidra folder
(the launcher calls `support\analyzeHeadless.bat`). Java comes from `JAVA_HOME`, or from a JDK
under `%ProgramFiles%\Java`, `Eclipse Adoptium` or `Microsoft` as a fallback. `ghidra_mcp stop`
terminates the process without a graceful shutdown; liveness uses `tasklist` and process
listing uses PowerShell CIM.

**Windows + WSL split (checked 2026-12-02, [E9478](evidence/9478-a6700-windows-wsl-host-bring-up-cross-host-cold-boot-identity.md)).** Ghidra and the MCP servers run Windows-native. The QEMU build and all a6700 runners run in WSL, with `A6400_VENV` and `A6400_QEMU_BUILD` exported in `~/.profile`. Ladder and pair rungs are per binary and shared through Syncthing, so on a second host create host-suffixed ladders (for example `ap-boot-winwsl`) instead of rebuilding the shared ones. A cold G7 run on the WSL-built binary matched the macOS identity (E9478).

> **Windows host shell and paths (F-007, F-009, F-010, F-033).** Agent sessions on the Windows
> checkout hit these on the first calls:
>
> - **Emulators checkout path:** the machine tree is `emulators/emulators/qemu-a6700/` inside the
>   `emulators` checkout (the repository keeps the `emulators/<machine>` prefix), so its
>   `AGENTS.md`, `hw/arm/` sources and `tools/pc_gate_trace.c` are one folder deeper than a brief
>   that says `emulators/qemu-a6700/` suggests.
> - **Git Bash is not WSL:** the Bash tool runs Git Bash, where `/mnt/c/...` does not exist
>   (`/c/...` does). Run QEMU, runners and run-log checks with
>   `wsl -d Debian -e bash -lc '...'` and absolute `/mnt/c/...` (or `~/...`) paths. Inside that
>   single-quoted script, a `$VAR` set by the outer shell is empty; define it inside the quotes
>   (`L=...; ls -la "$L"`). An empty variable silently turns `ls $L` into a listing of the current
>   directory, which reads as "0 hits".
> - **Path rewriting (F-170):** Git Bash rewrites POSIX-looking arguments (`/mnt/c/...`, `/home/...`)
>   into Windows paths before `wsl.exe` sees them. Set `MSYS_NO_PATHCONV=1` for any `wsl` call that
>   passes such a path (`MSYS_NO_PATHCONV=1 wsl -d Debian -e bash -lc '...'`), or put the commands in a
>   script file and pass only its path.
> - **Python:** `python3` on Windows is the Microsoft Store stub; use `venv\Scripts\python.exe`
>   (`venv/Scripts/python.exe` from Git Bash).
> - **Commit messages:** in PowerShell, `git commit -F -` with a piped here-string treats `-` as a
>   file name. Write the message to a file and use `git commit -F <file>`.
> - **Ghidra servers:** run `python -m tools.research.ghidra_mcp status --all` before static work;
>   if a server (8089, 8090, 8091) is down, `python -m tools.research.ghidra_mcp start --all`.

**Windows host agent shell rules (moved verbatim from `docs/a6700-cp/AGENTS.md` on 2026-12-14; they
apply only on the Windows host, never on macOS or Linux).** `python -m tools.research.a6700_env` prints
which host, shell and run store apply. Where these rules and the box above differ (`wsl -e bash -lc`),
these newer rules win.

- Write every script with the Write tool into the scratchpad or the notes `scripts/` folder and
  run it as a file. Never `python -` with a heredoc, never a bare `cat > file` (both hang or open
  the REPL on this shell).
- Use `.\venv\Scripts\python.exe` (Git Bash: `./venv/Scripts/python.exe`); bare `python3` is the
  Microsoft Store alias (exit 49), so text edits use the Edit tool or the venv Python. Hidden
  dotfiles (`.stignore`) cannot be opened with `'w'` on Windows (PermissionError): use the Edit tool
  or `open(..., 'r+')` plus `truncate()` (F-154).
- WSL, one tool call: `tools/native/a6700-wsl/target/release/a6700-wsl.exe <tool> <args>` runs
  `python -m tools.research.<tool>` in the WSL venv from the repository root, converts Windows path
  arguments and needs no script file (F-209). For anything else: run `wsl.exe bash /mnt/c/.../script.sh` from PowerShell, not `wsl.exe bash -lc "..."`
  (variables come out empty; Git Bash rewrites `/mnt` paths). Pass run directories as absolute
  WSL paths; do not use `$NAME` in scripts (WSL presets it to the host name).
- From a Git-Bash agent shell (which cannot switch to PowerShell) prefix the call with
  `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'`, e.g. `MSYS_NO_PATHCONV=1 MSYS2_ARG_CONV_EXCL='*'
  wsl.exe bash /mnt/c/.../script.sh`; without it `/mnt/c/...` becomes `C:/Program Files/Git/mnt/...`
  (F-157). `wsl.exe -e ls ~/a6700-runs` (no shell) prints nothing because `~` is not expanded: use
  `wsl.exe -e bash -c '...'` or a script (F-153).
- Background launches: put the launch in a script file, run it with `bash script`, and use
  `run_in_background` for the whole call; never `&` after an `&&` chain, and `chmod +x` on
  `/mnt/c` does not work.
- Interpreter and store per shell (F-228): `python -m tools.research.a6700_env` prints the interpreter, the shell
  kind (Windows or WSL) and the run-store root to use. The Windows venv python run from WSL interop resolves
  paths Windows-side and fails with "QEMU binary not found"; in WSL use the WSL venv python (the `python` field of
  any `*.runspec.json`). `a6700_ram --store` takes the TARGET root of a symlinked store (the tool appends
  `cosim` itself).

**macOS agent shell.** `venv/bin/python`; BSD `sed` (no `sed -i` edits: use the Edit tool or
Write); working directories, build trees and run stores stay inside the checkout on the external volume
(`artifacts/toolchains/`, `project_paths` defaults; nothing under `~`).

### 2.9 Ghidra program manifest

`python -m tools.research.a6700_ghidra_manifest` lists every program on the running shared
servers (8089 `a6700-headless`, 8090 `a6700-appfw-full`, 8091 `a6700-cp`) by project and folder.
It writes a new file to `artifacts/a6700-boot/analysis/ghidra-manifest/<UTC timestamp>.json`
and never overwrites one. It calls three read-only endpoints (`get_project_info`,
`list_open_programs`, `list_project_files`) and never `get_metadata`, which opens a program on
first use. Language and image base appear only for programs already open; every other program
gets null metadata and `needs_open: true`. Each row also says whether a strmap exists for the program
under `artifacts/a6700-boot/analysis/strmap/`, matched by the project and path in the strmap's meta
(`match: "meta"`) or, for older files without meta, by bare name (`match: "name"`). Each row also
carries an `analysis` record: the live `function_count` when the program is open, the state a strmap
recorded at build time when it is closed, and `unknown` otherwise (the manifest never opens a program).

Strmaps for the shared programs are built by `python -m tools.research.a6700_string_index build --port
<8089|8090|8091> --program <path>` (E9319): `ghidra__<project>__<path>.sqlite` with defined strings,
function starts and Ghidra references, read through GET endpoints under a change-token guard, with the
program's identity and input SHA-256 in `meta`. A closed program is opened with analysis off only
with `--open`, and it is closed with `save=false` only when this tool opened it; `--analyze` runs
auto-analysis only on such a copy. `python -m tools.research.a6700_dump_index build` indexes the
`cp-f382/ghidra` decompile dumps by address and records which strmaps start a function there.

Options: `--stdout` prints the JSON, `--port` overrides the servers, and `--offline <manifest>`
rebuilds from the saved `raw` listings with no network. With no server answering it exits 2 and
writes nothing; a server that answers with an error or is missing is recorded as such and the
exit code is 1. The 2026-12-01 run reported 147 files on `a6700-headless` and walked 147 (143 in
the root, one in each of `/cp`, `/e9301-cortex`, `/e9308-thumb`, `/e9309-thumb`). The 144 and 135
figures in sections 2.4 and 2.6 are 2026-11-29 numbers that this listing does not reproduce.

### 2.10 Strmap-first workflow

The strmaps (SQLite string-to-function maps under `artifacts/a6700-boot/analysis/strmap/`) answer
string and reference questions in milliseconds without a Ghidra server. Use them first for
string lookups and sender hunting; use Ghidra for decompiles and renames.

**The SQLite files are local-only.** `artifacts/` is gitignored, so a checkout has no strmaps
until they are rebuilt on that machine. Only the builders and this query tool are tracked. Rebuild
per machine with the recipe below; never copy the `.sqlite` files between hosts as evidence.

| Question | Use | Why |
| --- | --- | --- |
| Which programs contain this string, and which functions reference it? | `a6700_strmap search` | Indexed string table and refs, every hit labelled by program identity |
| What strings does this function reference? | `a6700_strmap func` | Reads `refs` by function start; no server call |
| Which functions reference the string at this address? | `a6700_strmap refs` | Reverse lookup, same tables |
| What is the decompile of this function? | Ghidra MCP `decompile` on the program's port | Only Ghidra decompiles |
| Who calls this function, or what does it call (BL/B, depth N)? | `a6700_strmap callers` / `callees` | Reads the call-graph side-car next to the strmap (section 2.10 below); each hit has a disasm command |
| What is at this file or Ghidra address? | `a6700_disasm disasm` (`--arch arm` for `/cp/cpapp-b.bin`, which is ARM code with some Thumb functions mixed in; `--arch thumb` only for the `/e9309-thumb/` copy; `arm64` for AppFw) | Byte-level, read-only; the ARM/Thumb mode per function must come from Ghidra |

Query (run from the repository root; `venv/bin/python` on macOS and Linux, `venv\Scripts\python.exe`
on Windows):

```sh
venv/bin/python -m tools.research.a6700_strmap programs                     # identities, counts, warnings
venv/bin/python -m tools.research.a6700_strmap search "CamCore: Spinlock end ERROR" --limit 10
venv/bin/python -m tools.research.a6700_strmap search "^dmm_module_" --regex --program a6700-cp:/cpapp-b.bin
venv/bin/python -m tools.research.a6700_strmap func FUN_00264530 --program a6700-cp:/cpapp-b.bin
venv/bin/python -m tools.research.a6700_strmap refs 0x2645f4 --program a6700-cp:/cpapp-b.bin
venv/bin/python -m tools.research.a6700_strmap export --json "Sugilite" > hits.json   # for agents
venv/bin/python -m tools.research.a6700_strmap callers FUN_036015a4 --program a6700-appfw-full:/appFw.so --depth 3
venv/bin/python -m tools.research.a6700_strmap callees FUN_03599144 --program a6700-appfw-full:/appFw.so --compact
```

**Call graph (`callers` / `callees`).** The strmap stores function starts and string references only.
A call graph is a side-car `<strmap>.calls.sqlite` next to each `ghidra__*.sqlite` (`tools.research.a6700_calls`,
local-only like the strmaps). The strmap is never rewritten; a strmap without a side-car still answers its
string queries and `callers`/`callees` say `no call graph in this strmap, rebuild or use a6700_disasm xrefs`.
A side-car is refused when its recorded strmap build time differs from the strmap (rebuild it).

- `callers <name|0xstart>`: every direct call (`bl`, `blx imm`, and for the Ghidra method also
  computed refs) whose target is the function, with the caller, the site, the placement in Ghidra and
  file-offset space, a runnable `a6700_disasm disasm` command at the site, and the number of indirect
  sites in the program.
- `callees <name|0xstart>`: the same edges from the function's side, with the callee name and whether the
  target is a function start.
- `--depth N` (1 to 5, default 1) walks breadth-first, `--limit` (default 60) bounds the edges, `--compact`
  prints one line per edge. Without `--program`, every strmap with a side-car that has the name answers.

Methods (recorded in each side-car's `meta`, `method_source`):

| Program | Method | Rows (this machine) | Check against Ghidra bodies (200 seeded functions, seed 1) |
| --- | --- | --- | --- |
| `a6700-appfw-full:/appFw.so` (AArch64) | `capstone` offline linear sweep of the executable sections; caller = nearest preceding start in the section | 1,139,043 `call`, 181,628 `branch`, 27,077 indirect sites; 44.6 s; 0 undecodable steps | 0 Ghidra call sites to starts missing; 162 attributed sites that Ghidra's body does not own (attribution limit) |
| `a6700-headless:/cp/cpapp-b.bin` (ARM image, mixed ARM and Thumb) | `ghidra-xrefs`: batched read-only `get_xrefs_to` on every function start | 211,750 edges (`call`, `branch`, `data`); 12.0 s; 27,518 references with no containing function | 0 missing; 39 attributed sites Ghidra's body does not own |

The CP image cannot be swept offline: its function starts mix 4-byte ARM and 2-byte Thumb code, so one
Capstone mode gives 0 of 20 functions agreeing with Ghidra (a failed first attempt, not kept). Rebuild the
side-cars with the builders below; the sweep needs the image bytes (`--binary`, SHA-256 checked against the
strmap), the Ghidra method needs the program open on its port (`build-ghidra` never opens programs).

```sh
venv/bin/python -m tools.research.a6700_calls build --strmap artifacts/a6700-boot/analysis/strmap/ghidra__a6700-appfw-full__appFw.so.sqlite --binary artifacts/a6700-boot/analysis/usr_full/lib/appFw.so --arch arm64
venv/bin/python -m tools.research.a6700_calls build-ghidra --strmap artifacts/a6700-boot/analysis/strmap/ghidra__a6700-headless__cp__cpapp-b.bin.sqlite --port 8089 --program /cp/cpapp-b.bin
venv/bin/python -m tools.research.a6700_calls summary --strmap <strmap>          # counts, method, limits
venv/bin/python -m tools.research.a6700_calls sample --strmap <strmap> --port 8090 --program /appFw.so --n 200 --seed 1
```

Add `--replace` to rebuild a side-car (the builders refuse to overwrite one; the strmap is never touched).
`sample` compares a seeded random set of functions with Ghidra's `disassemble_function` bodies, counting
only Ghidra call sites before the next start (the side-car's own attribution rule).

**Data references and vtables (ELF strmaps, E9335).** `build` on an ELF also reads `.rela.dyn` (offline,
no decoding) and adds two tables: `relocs` (every `R_AARCH64_RELATIVE` and `ABS64` slot, with the target
or the imported symbol) and `vtables` (address point, typeinfo, class name, entry count). A relocated
pointer to a function start is a `data-ref` edge in `calls` (caller NULL, mnemonic `R_AARCH64_RELATIVE`).
`callers` prints such a hit as `via pointer table slot 0x...` with the table (`vtable of <class>` or
`pointer run`), its index and the neighbours within six slots, with names and imports. A Ghidra CP side-car
has no relocation table; its `data` edges are unchanged.

- `sample-data --strmap <strmap> --port 8090 --program /appFw.so --n 100 --seed 1 --extra 0x3548814 --extra 0x354d984`:
  compares data-ref slots with Ghidra `DATA` xrefs (read-only GET) on a sample plus the extras.
- Rebuild appFw (E9335, 31 s): `build --strmap <appFw strmap> --binary artifacts/firmware/a6700-2.00/rootfs15/lib/appFw.so --arch arm64 --replace`
  (the SHA-256 must equal the strmap's; the rootfs copy and `artifacts/a6700-boot/analysis/usr_full/lib/appFw.so` share it).
- Limits: ADRP+ADD address computations are not data-ref edges (Ghidra `get_xrefs_to` still shows them, e.g.
  a constructor storing a vptr); a vtable run stops at a data pointer, a typeinfo vptr or a gap (a pure-virtual
  import is kept as an entry); typeinfo detection needs a `_ZTVN10__cxxabiv1*` vptr and a printable name.

**Sender-hunting with the call graph (string to function to callers to disasm).**
1. `a6700_strmap search "<text>" --program <label>` gives the string, and `a6700_strmap refs 0x<string>` the
   function that references it.
2. `a6700_strmap callers FUN_<function> --program <label> --depth 3 --compact` walks up the callers. Each
   hit prints its `disasm:` command; run it to see the call site and the argument setup.
3. At each caller, `a6700_strmap callees FUN_<caller> --program <label> --compact` shows the sibling calls
   that build the message.
4. If `callers` returns nothing, do not conclude there is no caller (H24). Query Ghidra
   `get_xrefs_to <start>` on the program's port: a `DATA` reference is a pointer-table entry (a dispatch
   table), which no direct-call graph can show.

Worked example (appFw, `callers --depth 3`; agrees with the F12 records E9327 and E9328):
`FUN_036015a4` (0x4084 sender) <- `FUN_03599144` (site 0x359916c) <- `FUN_03548814` (site 0x3548834) and
`FUN_0358f2e8` (site 0x358f300) <- `FUN_0358f30c` (site 0x358f454). `FUN_0360151c` (0x40fb sender) <-
`FUN_03599184` (site 0x35991ac) <- `FUN_0354d984` (site 0x354d9a0). `FUN_03548814` and `FUN_0354d984` have no
direct caller: Ghidra's only reference to each is a `DATA` reference (0x4f3d770 and 0x4f3e670, function-pointer
tables), so the walk ends there by design.

Limits of the call graph: indirect calls (`blr`, `br`, `blx reg`, `bx` other than `lr`, `tbb`/`tbh`) and
function pointers (vtables, dispatch tables, literal-pool or ADRP+ADD addresses taken as data) are not edges;
the Capstone method attributes a site to the nearest preceding start, which can be wrong at a body boundary
Ghidra drew differently; the Ghidra method records only edges whose target is a function start and does not
enumerate indirect sites; conditional branches are not edges. Zero edges is not proof of no call (H24).

Add `--compact` (before or after the subcommand) for one line per hit. Every hit names its program
by label (`<project>:<program path>` for Ghidra strmaps, `legacy:<input path>` for the older
`string_xref_index` files), prints where the address sits in Ghidra, file-offset and ELF-VA space when
`a6700_address_map` has the program for the same project and image base or the same executable bytes,
and gives one runnable `a6700_disasm` command at the referencing function. A bare name that matches
more than one strmap (the three `cpapp-b.bin` copies, or `appFw.so` in Ghidra and legacy form) is
refused with the list of labels; pass the full label. The tool opens every file read-only and writes
nothing. A missing strmap directory exits 2 and prints the rebuild pointer.

Limits: a zero-reference string is not proof of no reference (H24). A Ghidra strmap stores the
function starts Ghidra reported, so a function that Ghidra did not create is absent. The legacy
`string_xref_index` files are ELF-VA only and do not record a project. The address map is applied
by identity (same project and base, or same bytes), never by name alone.

**Sender-hunting recipe (immediate-to-function).** Use it when a value written by a caller, such as a
`movw`/`movs` immediate, is the only handle.

1. Byte-scan the executable for the immediate encoding. The scan is an operator step and is not part
   of the strmap tools; record each match as a file offset.
2. Convert each offset to Ghidra space: `venv/bin/python -m tools.research.a6700_address_map convert
   --program cpapp-b.bin --from file-offset --value 0x<offset>`.
3. Disassemble around it: `venv/bin/python -m tools.research.a6700_disasm disasm
   artifacts/a6700-boot/cp-fw/cpapp-b.bin --space ghidra --arch arm --addr 0x<ghidra> --count 16` (a Thumb function needs `--arch thumb`; check its mode in Ghidra first).
4. Name the containing function and the strings it references: `a6700_strmap func 0x<function start>
   --program a6700-cp:/cpapp-b.bin`. Use `search` for the strings you already know.
5. Find the callers with `a6700_strmap callers FUN_<start> --program <label> --depth 3 --compact`. It
   reads the call-graph side-car (below). If the answer is zero edges, check Ghidra `get_xrefs_to` on the
   function start for `DATA` references: a function reached only through a pointer table has no direct
   caller in any call graph (see the worked example below).

**Rebuild all strmaps on this machine.** Do this only with the shared servers running and after
coordinating with other agents (section 5). The Ghidra builder never overwrites a file; it refuses.
The legacy builder replaces its own outputs.

```sh
venv/bin/python -m tools.research.ghidra_mcp start --all                    # shared servers 8089/8090/8091
venv/bin/python -m tools.research.a6700_ghidra_manifest --stdout             # list the programs (writes nothing)
# one build per program, read-only GETs; --open only for a closed program (analysis off):
venv/bin/python -m tools.research.a6700_string_index build --port 8089 --program /cp/cpapp-b.bin
venv/bin/python -m tools.research.a6700_string_index build --port 8091 --program /cpapp-b.bin
venv/bin/python -m tools.research.a6700_string_index build --port 8090 --program /appFw.so
venv/bin/python -m tools.research.a6700_string_index summary
# legacy string_xref_index strmaps for the usr_full modules (no project; ELF VA):
venv/bin/python -m tools.research.string_xref_index build --root artifacts/a6700-boot/analysis/usr_full \
    --out artifacts/a6700-boot/analysis/strmap
venv/bin/python -m tools.research.a6700_strmap programs                     # verify: identities and warnings
```

Use the manifest's program list for the full set; the 8089 headless project holds about 147 files,
most of them kernel modules. `--analyze` is for a raw copy this tool opened and is never used on a
program another agent has analysed. The dump index (`a6700_dump_index build`) reads the strmaps, so
rebuild it after them.

### 2.11 CP reference index (`a6700_refs`, P-002)

"Who calls or references this CP address" is one call, not a scanner per question:

```sh
cargo build --release --manifest-path tools/native/a6700-index/Cargo.toml   # once per host
python -m tools.research.a6700_refs who 0x6BB232          # snaps to fn 0x6BB1FC, warns mid-instruction
python -m tools.research.a6700_refs tree 0xB818B2 --depth 4
python -m tools.research.a6700_refs vtable 0xD050AC [--disasm 8]  # slots, entry records, code
python -m tools.research.a6700_refs writes --offset 0x5C --base-from  # who stores into +0x5C
python -m tools.research.a6700_refs writes --offset 0x5C --via-slot 0xB0 --value 3  # + setters
python -m tools.research.a6700_refs reads --offset 0x5C [--in FUNC] [--width 2]
python -m tools.research.a6700_refs writes --offset 0x5C --base-field 8 [--summary]  # base from [rX,#8]; counts per fn
python -m tools.research.a6700_refs chain 0x6BB232 0x1C9C48 --depth 5 [--disasm 20]  # check + callers + vtable slots
python -m tools.research.a6700_refs vcalls --offset 0x64 --class DevCmdSetLineOut [--local]
python -m tools.research.a6700_refs switch 0x1BC13A [--case 0x19]  # TBB/TBH: base = insn + 4
python -m tools.research.a6700_refs strings 0x591F04      # strings of a function (LDR, MOVW/MOVT, ADR)
python -m tools.research.a6700_refs check 0x6BB230 0x6CEF27  # entry, instruction start or mid-insn
python -m tools.research.a6700_refs mmio 0xD4E3EC         # offsets R/W through a base or base table
python -m tools.research.a6700_refs mmio --census --prefix 0xF541 --pages
python -m tools.research.a6700_refs find 'dmm_module'     # strings by regex and their references
python -m tools.research.a6700_refs build                 # rebuild and print row counts and timing
```

- Friction batch B (F-182, F-195, F-212, F-225): `who` and `strings` take several addresses in
  one call (`who 0x4CAB38 0x4CDF60`; the index needs no Ghidra function, so handler entries that
  Ghidra lacks still answer; a single address keeps the old JSON shape, several give
  `{"multi": [...]}`). A pointer word inside a run of consecutive code pointers that is not a
  vtable prints `code-pointer table BASE slot N of M`. `writes --json` always carries the base
  and value provenance (`base_src`, `value_src`) and a numeric `value` for constants. `--built`
  stops after `--budget SECONDS` (default 120, 0 = unlimited), prints a progress line to stderr
  every 500 candidates and says `partial` in the result (`built_progress`) when it was cut.
- `a6700_disasm disasm --cp` now defaults to `--resync` (undecodable units become `.data` rows);
  `--no-resync` restores the stop (F-186).
- `annotations add ... label --data` accepts data tables and RAM objects whose address the code
  index calls `undecodable`, `mid-instruction` or `outside-image` (F-189); a note is printed.
- **`a6700-xref` (F-214, F-215, F-229; Rust crate, no Python wrapper).** Who references an address
  without a linear sweep, so data blocks cannot desynchronise it. Build:
  `cargo build --release --manifest-path tools/native/a6700-xref/Cargo.toml`; test with
  `cargo test --manifest-path ...`. Inputs: a flat image file and its load base.
  `a6700-xref thumb --image <cpapp-b.bin> --base 0x108000 --addr 0x11C6BD0 [--span 0x20]` lists
  aligned words (struct holders with neighbouring words), `ldr rt,[pc]` literals, `adr.w` and
  `movw`+`movt` pairs whose value is in `[addr, addr+span)`. `a6700-xref a64 --image <av-cam.bin>
  --base <ORIL base> --addr A` lists `bl`/`b`, `adr`, `adrp`+`add`, `adrp`+`ldr/str`, `ldr xt,=lit`
  and 8-byte words (arm64 LIRO images). Hits are independent decodes and may fall in data; the
  raw encoding site is printed. It is a static census: "who touched this RAM word at run time"
  stays with `a6700_trace` and rung reads (F-229).
- **Register-built field accesses (F-198).** `a6700-xref field --image <cpapp-b.bin> --base 0x108000 --offset 0x64
  [--window 12]` (Rust, same crate as above) lists Thumb `movw`/`movs rX,#OFF` followed by `ldr/str{b,h} rt,[rB,rX]` (no
  shift) and `add{w} rD,rN,#K` followed by `[rD,#OFF-K]`, within the window and with no branch or call in between, over the
  whole image in milliseconds. `a6700_refs writes/reads` now runs it by default whenever the binary is built (build line above;
  `A6700_XREF_BIN` overrides the path): each hit is confirmed by a Capstone decode from the builder (same function, no branch,
  the register not rewritten) and printed in the "register-built [I]" list, so `strb r,[base,rOff]` stores show up without
  `--built` (about 0.5 s for `writes --offset 0x64 --width 1` on `cpapp-b.bin`). `--no-built` skips the pass; without the
  binary `--built` keeps the slow Python pass and its `--budget`. Leads only [I]: no data flow past the window.
- `writes`/`reads` at offset 0 print which `[rN]` forms are indexed (F-096): immediate forms with
  offset 0, stm/ldm register 0 and post-indexed `[rN],#imm` (form `post`); register-offset and
  helper stores (memset, setters) are not, so 0 sites is not a negative. A recorded window answers
  the dynamic side exactly: `a6700_trace who-wrote` (one hop) and `slice` (full chain), section 3.2.
- `switch` takes the TBB/TBH address (any other address lists every table of its function);
  the index also records each case target as a `tbb-case`/`tbh-case` reference, so `who` on a
  case target names the table. `check` strips the Thumb bit and is the gate and note check of
  F-008. `mmio` is a linear decode per site that materializes the value (unconditional `b`
  followed, conditional branches not); a base passed to an accessor is listed, not traced.

Sibling query tools (same conventions, `--json`):

```sh
# guest RAM of a saved pair rung, offline (no QEMU): CP addresses are identity-mapped PAs,
# AP addresses are PAs (RAM at 0x4_0000_0000); first read per rung indexes the vmstate (~10 s)
python3 -m tools.research.a6700_ram --rung e9590 --cp 0x1705D04 --len 0x20 --words   # WSL
python -m tools.research.a6700_ram --store '\\wsl.localhost\Debian\home\<user>\a6700-xfs\store' \
    --rung e9590 --cp 0x1239438 --ptrs                    # Windows: the symlink target
# F-141: CP MMIO words of a plain-storage register window (cp-regs section) at the rung, no run;
# stored values only (a model that derives a bit on read is not applied)
python3 -m tools.research.a6700_ram --rung e9590 --cp 0xF5411400 --len 0x10 --words --mmio
# raw bytes of one range to a file (up to 0x4000000 bytes; refused when a page is not in the stream),
# e.g. a 640x480 RGBA8888 OSD buffer for a6700_fbdump
python3 -m tools.research.a6700_ram --rung e9883c-e60000 --ap 0x438FB4100 --len 0x12C000 --out osdA.bin
python -m tools.research.evidence_digest E9572..E9625 [--sections title,result,corrections,next]
python -m tools.research.a6700_dump_summary artifacts/dumps/<state-2> artifacts/dumps/<state-3>
```

- Addresses are Ghidra addresses (file offset + `0x108000`), the `a6700_disasm --space ghidra`
  convention; the default image is `cpapp-b.bin` from `a6700_address_map`. Other flat images take
  `--image PATH --base 0x...`. Every command takes `--json`.
- The first query builds a git-ignored index in `artifacts/.cache/a6700_refs/`, keyed by the image
  sha256 (native: about 0.2 s; pure-Python fallback when the binary is not built: about 7 s; both
  write identical bytes). Later queries take about 0.1 s including interpreter start.
- The binary is per host: Windows builds `target/release/a6700-index.exe`, WSL builds
  `target/release/a6700-index` in the same crate (or set `A6700_INDEX_BIN`). `--engine python`
  forces the fallback.
- Indexed: Thumb-2 BL/BLX/B.W and A32 BL/BLX immediates, MOVW+MOVT pairs (same register, 24 bytes),
  LDR literals, aligned in-image pointer words, vtable candidates (runs of Thumb code pointers) with
  Itanium RTTI names, and `ldr rV,[rObj]; ldr rF,[rV,#off]; blx rF` virtual calls. Constructors are
  found through the group start (`vtable - 8`), which is what the CP constructors load.
- Boundary-aware (F-035): candidates come from a raw pattern scan, then a sweep by Thumb
  instruction length from `push {..,lr}` anchors (skipping forward LDR-literal pools, inline ADR
  strings and TBB/TBH tables) gives every call, MOVW/MOVT, LDR-literal and vcall site a `conf`:
  `decoded`, `mid-instruction` (for example the second halfword of a real BL that also matches
  the BL pattern), `in-literal-pool/table` or `unanchored`. Only `decoded` calls that also pass a
  Capstone decode from the snapped entry are listed and walked by `tree`; the others are counted
  as hidden, and `--all` lists them with their label. Entry candidates come only from decoded
  records and from RTTI vtable slots, so snapping no longer lands on a misdecoded BL target or
  on a pointer run without RTTI (often instruction bytes). A literal pool crossed while snapping
  is reported as a note (the address may belong to a prologue-less function after it).
- `writes`/`reads --offset OFF` (F-027) answer "who stores into / loads from field +OFF" from the
  index's FACC rows (every immediate-offset `str/ldr` b/h/sb/sh, `.w`, `[rN,#imm]!`, both words
  of `strd/ldrd`, register i of `stm/ldm ia` at 4*i; sp-based accesses are not indexed). Each
  site passes a Capstone decode from its function entry. `--base-from` shows how the base and
  the stored value were loaded within the basic block (`[r8+0x8]` = loaded from `[r8,#8]`,
  `arg r0`, `rN` live into the block); `--value V` keeps stores of constant V; `--via-slot
  SLOT` adds the `vcalls` setter sites through that vtable slot with their `r1`. About 0.2 s,
  2.5 s with `--base-from` over the whole image.
- `vtable --disasm N` replaces `notes/e9636/scripts/vt_slots.py`: each slot says whether the
  index has a call or prologue record at the target, else `no function record` (vtable-only
  method; Ghidra usually has no function there either, F-038), and lists N instructions.
- `--json` and `--all` work before or after the subcommand. An address outside the image (CP RAM)
  is reported as such, with the pointer to a `deref=` gate run (section 3.2).
- `vcalls` groups sites by function and describes each object pointer (`arg r0`, constant,
  `[X+0xI]` load, `ret(fn 0x...)`); narrow with `--in-function ADDR`, `--obj KIND|SUBSTRING` and,
  with `--class`, `--narrow` (object returned by a function that materializes the vtable, or
  `this` of a method of the class). Objects from arguments, globals or base-class fields cannot
  be typed statically; the output says so. Gate the method entry instead. Each site also prints
  `r1` at the `blx` (the tag argument; constant or its source); `--arg1 N` keeps the sites whose
  `r1` is that constant.
- "No references" means no direct, tail, constant or table reference; other register-indirect
  calls are not indexed. Confirm leads in Ghidra.

### 2.12 Annotation ledger and derived Ghidra projects (Rec 3)

The shared projects (8089-8092) stay read-only for agents. What the research establishes about
a program (function names and entries, structs with typed fields, vtable slot names and
prototypes, labels, comments) goes into a tracked text ledger, and a script applies it to a
**separate, git-ignored derived project**. Nobody saves in a shared project.

**The loop (Ghidra learns with the research).**

1. Confirm a name, struct field or slot (with an evidence id).
2. `python -m tools.research.annotations add cp function --addr 0x1F8884 --name NS::Cls::m --evidence E9641`
   (kinds `function`, `label`, `comment`, `slot --vtable A --offset O`, `field --struct S --type T`;
   target `ap:<program>` for the AP ledger; `--replace` renames the entry at `--addr`). It
   inserts the entry, runs the full `check` (a rejected entry restores the file) and applies
   the ledger.
3. Apply: **live** when the derived server on 8093 serves the latest cp project. The 8093
   port is a read-only guard (F-118), so agents cannot edit through it. The apply talks to its
   127.0.0.1 backend, which alone runs scripts: `ApplyAnnotations.java apply` and then a save.
   With no server it runs a **headless incremental apply** on the project. Neither re-imports
   nor re-analyses. The apply is idempotent and removes what was deleted from the ledger:
   function names fall back to `FUN_`, and labels, comments, structs and vtable structs are
   removed.
4. The next agent reads typed C on 8093. `annotations drift [cp]` lists every ledger name,
   label, struct field, slot or comment that differs in the derived project (exit 1 on drift).
   Agents do not commit; the coordinator commits the ledger.

Only a change of the **base** triggers a full rebuild (`derived_ghidra ensure`, about 10 min):
the image, the `a6700_refs` entries and RTTI anchors, `ApplyAnnotations.java` or the Ghidra
version. A ledger change alone goes through step 3. Measured 2026-12-09 on cp:

| Path | Time |
| --- | --- |
| live `annotations add` | 4.0 s end to end: 0.6 s validation, 0.8 s ledger planning, 0.3 to 0.4 s script apply, 0.03 s save, the rest server script dispatch |
| live `annotations apply` | 3.9 to 5.3 s |
| live `drift` | 0.17 s |
| headless incremental apply | 13.0 s (script 1.1 s; JVM and project open dominate) |
| headless `drift` | 10.7 s |
| full rebuild | 1,185 s |

- Ledgers: [cp.toml](map/annotations/cp.toml) (CP image, one program) and
  [ap.toml](map/annotations/ap.toml) (AP side, **multi-program**: one `[program.<name>]` table
  per binary, `libosal_uipc` and `osal_uipc`; names, structs and checks are per program;
  addressed as `ap:<name>`). `annotations apply ap` (or `apply ap:<name>`, and `add ap:<name>`)
  applies headless onto the derived project that holds the binary (`annotations.AP_DERIVED`:
  `osal_uipc.ko` in kmods; `libosal_uipc.so` is imported once into appfw, about 25 s, then
  10 to 12 s per apply). `add --no-apply` writes and validates the ledger only. Addresses are Ghidra addresses without the Thumb bit; for the AP
  ELF files Ghidra addresses at image base 0x100000 (the header of ap.toml gives the layout).
  Every entry cites `E####`, `C####` (active claim) or `note:E####` (record pending: a warning,
  an error with `--strict`).
- Check (CI, under 1 s): `python -m tools.research.annotations check`. Schema, name
  collisions, struct layouts, type references, evidence ids. With the image present: CP
  addresses against the `a6700_refs` index and vtable slot words; ELF programs, every address
  in an allocated section (functions in an executable one) and every function named like an
  ELF symbol at that symbol's Ghidra address (`annotations.elf_layout`: ET_DYN = base + VA;
  ET_REL = allocated sections placed in index order from the base, each aligned).
- `annotations export cp` or `export ap` or `export ap:osal_uipc` prints JSON.
- Ledger names in the tools (from the same export): `a6700_refs who|tree|check|chain`
  (`0x1F8884 <VDF::DevPanelCmdOutv::execute>`), `a6700_gate_hits` (CP `pc`/`lr`; AP
  `pc`/`x30` through their `<module>+0x<off>` mapping) and `a6700_trace` (CP code addresses;
  `ledger_names` in `--json`). `--no-ledger-names` turns it off.

**Inputs and setup.**

| Need | Where | If missing |
| --- | --- | --- |
| Ghidra 12.x + JDK 21+ | `GHIDRA_HOME`, `JAVA_HOME` (or the host config written by `scripts/bootstrap.sh` / `.ps1`) | the command names the variable |
| `cpapp-b.bin`, `appFw.so`, `usr_full/kmod/*.ko`, `vmlinux-kallsyms.elf` | paths and SHA-256 in `tools/research/a6700_inputs.toml` (git-ignored firmware data: Syncthing, or extraction per section 0) | the command names the exact path and expected hash |

```sh
python -m tools.research.derived_ghidra ensure            # cp, appfw, kmods, kallsyms + strmaps + refs index
python -m tools.research.derived_ghidra ensure --targets cp --dry-run
python -m tools.research.derived_ghidra status
python -m tools.research.ghidra_mcp start --port 8093     # serves derived:cp (the latest build) by default
python -m tools.research.annotations apply|drift [cp]     # apply: --headless to skip the server
```

`ensure` is idempotent: it skips each target whose key is already built. For `appfw`,
`kmods` and `kallsyms` the key covers the input hashes, the generic recipe version
(`GENERIC_RECIPE`) and the Ghidra version. For `cp` the key covers the base (above); with the
same base and a changed ledger it runs the incremental apply. Callable:
`tools.research.derived_ghidra.ensure_ready(targets, strmaps=True, dry_run=False)`; it raises
`SetupError` with the exact fix. Each project lives under
`artifacts/ghidra-derived/<target>-<key>/` with `build.json`, and the pointer is
`artifacts/ghidra-derived/<target>.latest.json`.

- `cp`: raw import at `0x108000` (`ARM:LE:32:v7`, compiler marked gcc). Pre-script (input
  `base.json`): about 51,000 Thumb entries from `a6700_refs` (RTTI vtable slot targets and
  prologue-sweep entries, F-038), then the **RTTI pre-step**:
  - It labels the three `__cxxabiv1` special vtables and their typeinfos, every class
    typeinfo (`_ZTI`), its name string (`_ZTS`) and the primary vtable (`_ZTV`), with
    mangled names demangled into class namespaces.
  - It types the typeinfo words and the vtable headers.
  - It splits the RTTI data ranges into non-executable blocks. Ranges merge only across gaps
    without a code entry, and a range containing one is dropped. Ghidra's GCC recoverer skips
    every typeinfo inside the execute set, and a raw import is one executable block. That was
    why the first build recovered 0 classes.

  Then auto-analysis, `RecoverClassesFromRTTIScript`, and the ledger `post` (ledger names are
  set `USER_DEFINED` last and win over class-recovery names). The build runs from a script
  snapshot in `<project>/scripts/`, because an edit of the tracked script during a build broke
  the post phase. `apply-receipt.json` records seed, RTTI and apply counts.
- `appfw` (ELF, image base `0x100000`), `kmods` (all `.ko` in folder `/kmod`, base
  `0x100000`), `kallsyms` (headless heap 8 GB: the 2 GB default ran out of memory in constant
  propagation): import and auto-analysis. RTTI recovery on appFw is opt-in (`--appfw-rtti`).
- Strmaps of `/cpapp-b.bin`, `/appFw.so`, `/vmlinux-kallsyms.elf`: served on 8093 for the
  duration of `a6700_string_index build`, output in `artifacts/ghidra-derived/strmap/`.
- `a6700_refs` index of the CP image.

**Builds (2026-12-09, Windows host, Ghidra 12.2, several builds in parallel).**

| Target | Time | Result |
| --- | --- | --- |
| `cp` | 1,185 s (pre 202 s) | 69,781 functions; RTTI pre-step: 2,635 typeinfos, 2,205 vtables, 208 non-executable ranges; class recovery 2,621 classes, 2,035 vftables, 632 class data-type folders (the first build: 0); ledger apply 0 failures; strmap 39,202 strings |
| `appfw` | 1,682 s | strmap built; `--appfw-rtti` not run |
| `kmods` | 265 s | 120 modules |
| `kallsyms` | 253 s (8 GB heap; 2 GB ran out of memory) | strmap 57,684 strings in 25 s |

A rerun of `ensure` reports every target "up to date" in about 1 s.

**Serving to agents.** `ghidra_mcp start --all` also starts 8093 on the latest derived cp;
`ghidra_mcp start --port 8093` alone does the same (`--project derived:<target>` for
appfw, kmods or kallsyms). `ghidra_mcp status --all` and `a6700_preflight` print the 8093
state, and `STALE` with the refresh command (`ghidra_mcp stop --port 8093`, then `start
--port 8093`) when a full rebuild produced a newer project. A live apply needs no restart.
Point an MCP bridge at it with `GHIDRA_MCP_URL=http://127.0.0.1:8093` and `GHIDRA_MCP_PIN_URL=1`.

**Cross-binary matching (Gap 6, BSim).** One H2 BSim database built from derived projects only
(`artifacts/ghidra-derived/bsim/a6700.mv.db`, template `medium_nosize`, so ARM32 and AArch64
programs share it):

```sh
python -m tools.research.derived_ghidra bsim add cp|appfw|kmods|kallsyms   # idempotent per build key
python -m tools.research.derived_ghidra bsim query cp 0x1F8884 [--similarity 0.7] [--max 10] [--json]
python -m tools.research.derived_ghidra bsim query kmods 0x103F40 --program kmod/osal_uipc.ko
```

`add` needs the project closed. Stop 8093 first when it serves that project; `query` runs live
through 8093 when it serves the cp project, else headless read-only. Measured 2026-12-09:
`bsim add` kmods 314 s (119 modules), appfw 237 s, cp 188 s (121 executables).
`bsim query cp 0x1F8884` finds `VDF::DevPanelCmdOutv::execute` itself (similarity 0.993,
significance 224), live in 2.8 s or headless in 13 s. `bsim query kmods 0x103F40 --program
kmod/osal_uipc.ko` finds `__osal_snd_sync_msg` (1.0).
With only ILCE-6700 2.00 present a query finds the function itself (similarity 1.0) and
same-image near-duplicates. It returns cross-binary leads as soon as a sibling image (ILCE-7M4,
ILME-FX30, ILCE-7CM2) or a second a6700 firmware version is added. Add the image's path and
SHA-256 to `tools/research/a6700_inputs.toml` with a target, then run `ensure` and `bsim add`. Supplying the
firmware is the owner's step. Matches are leads [I] until confirmed in the a6700 image (AGENTS
section 5). FunctionID suits exact library matches, not matching across builds.

**Sony GPL source and the link driver.** The GPL kernel for this body and version is at
`artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel` (archive `linux-kernel.tar.gz` beside
it). It contains **no osal_uipc source**: the AP-CP link module is proprietary and exists only
as a binary (`artifacts/a6700-boot/analysis/usr_full/kmod/osal_uipc.ko`, in the derived `kmods`
project and in `ap.toml`). The GPL tree covers `drivers/udif` and the char-device and ioctl
plumbing (E9642 used `drivers/udif/cdev.c:94-100`), plus mailbox and PCIe code.

### 2.13 What the CP is waiting for (`a6700_cp_waits`, Rec 2)

Offline report from a pair rung (no QEMU run, nothing written): every CP RTOS task with its state
and the object it waits on, the OSAL message queue a sleeping task waits in, the static signal
sites with a constant id, and the interrupts the GIC has enabled at the rung.

```sh
python3 -m tools.research.a6700_cp_waits --setup --rung e9590   # prepare and check the inputs
python3 -m tools.research.a6700_cp_waits --rung e9590 [--all] [--json]
python3 -m tools.research.a6700_cp_waits --rung e9590 --runnable   # only runnable and running tasks
python3 -m tools.research.a6700_cp_waits --rung e9590 --coverage cov.json   # {"functions": [...], "irqs": [...]}
python3 -m tools.research.a6700_cp_waits --rung e9590 --run RUN  # via tools.research.a6700_trace.coverage(run), when present
```

**Inputs and setup.** One command prepares and checks everything:
`python3 -m tools.research.a6700_cp_waits --setup --rung <rung>` (callable as
`a6700_cp_waits.ensure_ready(store, rung)`). It needs:
- the repository requirements (`capstone` among them) in the interpreter you use:
  `python3 -m pip install -r requirements.txt` in your venv (WSL/Linux included). In WSL run the
  tool with the checkout's WSL venv (`venv/bin/python`, activated or by path), not the system
  `python3`, which has no Capstone (F-117);
  `--no-signals` runs without Capstone and without the signal sites;
- `cpapp-b.bin` at the path `a6700_address_map` names (extracted from the ILCE-6700 firmware
  dump, section 2.7); the `a6700_refs` index is built from it on first use;
- the co-sim store with the pinned rung under `cosim/<rung>/`: `project_paths.a6700_store()` =
  `A6700_STORE`, then the host config key `a6700_store`, then `~/a6700-store`; `--store` overrides.
  The first read of a rung builds the `a6700_ram` page index (about 10 s, cached).
Every missing input stops the tool with a message naming it and where it goes.

- Layout: `tools/research/a6700_cp_rtos.toml` (TCB, state codes, object tables, OSAL queues,
  INTNO table), each field with its evidence ([O] code address or record, [I]).
- The kernel is TOPPERS/FMP3-like. State `0x0A` (sleep) is mostly `osal_rcv_msg_tmo`
  (0x559334): the report names the OSAL queue from the waiter record on the task's stack.
- Signal sites are calls of the releasing service with a constant `r0` (Thumb callers only);
  OSAL senders compute the queue id, so OSAL queues usually show none; use a trace for those.
- The GIC bits (enabled, pending, active, level) are the state at the rung, read from the
  snapshot's `arm_gic` section; "never raised" needs a joined trace: `--run RUN` joins
  `a6700_trace.coverage(RUN)` (blocks that ran, INTIDs acknowledged), and
  `a6700_trace irqs --enabled-never-raised --run RUN` reads this same GIC state of the run's rung.
- Stack return candidates are a heuristic [I].

### 2.14 Symbolic reachability for one function (`a6700_symreach`, Gap 8)

Lead generator, never evidence: every output line is `[I]` and the report starts with the stamp
`A6700-SYMREACH-LEAD`. `knowledge_map check` and `claim_coverage --check` refuse a record that carries the
stamp (`probe_fence.LEAD_STAMP`), and `--out` refuses `docs/evidence`. The tool loads CP memory from a
pinned rung (offline, through `a6700_ram`) or only the flat image, marks fields or registers symbolic,
explores the function with angr and prints, per distinct input condition, the constraints and one
example value. Use it to choose which trace query, probe run or camera read to make. Frontier tables
may name it as discriminator kind `symbolic` (`frontier_check` requires `tool = "a6700_symreach"`).

```sh
python -m tools.research.a6700_symreach --check          # angr, CP image, rung: what is missing and the fix
python -m tools.research.a6700_symreach --setup          # pip install the pinned angr into this interpreter
python3 -m tools.research.a6700_symreach --rung p003-e35000 --entry 0x1F8884 --target 0x1F8A16 \
    --reg r2=0x1234F28 --sym-reg r0 --sym-reg r1 --skip-call 0x1F889A=0x1234E18 \
    --sym '[r2+4]+0x30:4' --sym '[r2+8]+0x5C:4' --sym '0x1234E18:4' [--json] [--out lead.json]
```

- Addresses are CP Ghidra addresses (file offset + 0x108000; Thumb unless `--arm`). `--sym ADDR:LEN`
  takes an expression of numbers, `--reg` registers, `+`/`-` and `[x]` (word at x in the source).
- Calls are followed to `--call-depth` (default 1). A call with a symbolic target, a target outside
  the image, a deeper call, or `--skip-call SITE[=VALUE]` returns a fresh symbol `ret_<return addr>`
  (or VALUE); each is listed as a stub. Pages the source lacks stay unconstrained and are listed.
- Constraints such as `reg_r0 + 4 == 4` come from angr concretizing a symbolic pointer; they are
  artefacts of the model, not conditions. Errored states (symbolic loads that could not be
  concretized) are listed, not hidden. Bounds: `--max-steps` (400), `--max-paths` (8).
- Validation (2026-12-09, rung `p003-e35000`, about 15 s in WSL): for DevPanel execute 0x1F8884 the
  tool finds the tag-2 walk 0x1F8A16 under three input conditions: readiness `[[fb+8]+0x5C] == 0`
  (via 0x1F8916 and 0x1F8922), owner mismatch (`E+0` low 24 bits nonzero while readiness != 0, via
  0x1F8922), and a new lead: flag `[[fb+4]+0x30] == 0xFFFFFFFF` with matching owner (the +1 at
  0x1F893A wraps to 0). The first two match E9636 by hand.
- `--args-from RUN LABEL [--args-hit N]` (F-123) takes r0..r3 of hit N (default 1) of a CP gate from
  the run's `cp/pc_gates.log` as `--reg` values (the gate needs `regs=r0,r1,r2,r3`; RUN is a path,
  `<prefix>-<name>` or a name under `A6700_RUNS`). Registers named by `--sym-reg` stay symbolic and an
  explicit `--reg` wins. The values used are printed to stderr.
- angr 10 API (F-122): `claripy` is `angr.claripy`, AST objects have no `leaf_asts()`, and
  `state.inspect.<var>` is `state.inspect.attrs.<var>`; the tool's `_claripy`/`_attrs` shims cover
  this. Keep the pin in `requirements-tools.txt` and upgrade angr only together with
  `tests/test_a6700_symreach.py`.
- Python, not Rust: angr orchestration with no hot path of its own.

**Inputs and setup.** `python -m tools.research.a6700_symreach --setup` (callable as
`a6700_symreach.ensure_ready(install=True, store, rung)`) installs `angr` at the version pinned in
`requirements-tools.txt` (`angr==10.0.8`; installs cleanly with Python 3.14 on Windows and in the WSL
venv). It needs:
- `angr` in the interpreter that runs it (Windows venv or WSL venv);
- `cpapp-b.bin` at the path `a6700_address_map` names (section 2.7), or `--image FILE --base ADDR`;
- for `--rung`: the co-sim store from `project_paths.a6700_store()` (`A6700_STORE`, host config
  `a6700_store`, `~/a6700-store`) or `--store`. Run rung reads inside WSL, where the store lives; from
  Windows pass the store target as `//wsl.localhost/<distro>/...` (a Git Bash `/home/...` rewrite is
  mapped back, see below).
Each missing input stops the tool with the command that fixes it.

**One-line WSL calls from Windows (Rust, F-209).** Build `tools/native/a6700-wsl` (`cargo build --release
--manifest-path tools/native/a6700-wsl/Cargo.toml`), then from the repository root:
`a6700-wsl a6700_ram --rung e9590 --words ...`, `a6700-wsl a6700_trace who-wrote ...`. The tool runs
inside WSL with the repository as cwd (so the default store `~/a6700-store` applies), converts
`C:\...` and `\\wsl.localhost\...` arguments, and picks the WSL Python from `--python`,
`$A6700_WSL_PYTHON`, `~/venvs/bionz-x/bin/python`, `<repo>/venv-wsl/bin/python`, else `python3`.
`--distro D` or `$A6700_WSL_DISTRO` selects the distro; `--print` shows the command.
`a6700_refs` needs capstone: use the Windows venv for it (it needs no WSL data).

**WSL paths from Git Bash (F-099).** `project_paths.normalize_wsl_path` accepts `\\wsl.localhost\<distro>\...`,
`//wsl.localhost/<distro>/...`, `wsl$`, and the Git Bash rewrite `<drive>:/.../Git/home/...`, which it maps
back to `\\wsl.localhost\<distro>\home\...` (distro: `A6700_WSL_DISTRO`, `WSL_DISTRO_NAME`, else the default
from `wsl.exe -l -q`). `a6700_gate_hits`, `a6700_trace`, `a6700_ram --store` and `a6700_symreach --store`
use it.

### 2.15 Whole-tree binary searches on the AP side (`a6700_binsearch`, F-120, F-121, F-129)

The Grep tool misses names inside binaries and a whole-tree `grep -a` over `usr_full/` (about
50,000 files) runs past the 120 s foreground limit. Use:

```sh
python -m tools.research.a6700_binsearch importers osal_reg_sync_msg_queue_cb   # dynsym importers/exporters, ~10 s
python -m tools.research.a6700_binsearch qid 0x003E014D [--window 8] [--json]    # literal, movz/movk pairs, lone low half
```

- `qid` reports three kinds of sites per AArch64 ELF: the little-endian literal, a `movz`/`movk`
  pair that builds the id in one register (low half `hw=0`, high half `hw=1`, within `--window`
  instructions) and a lone low half (weak candidates). Ids built from tables, arithmetic or run-time
  values are not found; a zero result is not proof that no receiver exists (F-121). A brief for an
  AP receiver question names the registration request codes (`0x80000008` and its sub-flag) and the
  object key, and asks for both halves of the qid.
- `consts VALUE` finds the code that builds a constant (F-129): AArch64 `movz`/`movk` chains (every
  non-zero half in one register within `--window` instructions), Thumb-2 and A32 pairs (low half by
  `movw`, Thumb `movs #imm8`, Thumb `mov.w #modified-imm` or A32 `mov #rotated-imm8`; high half by
  `movt`; F-163), and the literal. `--file X` scans one ELF or raw image (`--base`, `--arch a64|thumb|arm|arm+thumb`);
  `--cp` is `cpapp-b.bin` at `0x108000`, ARM and Thumb. Results list `matches` (all halves) and
  `partial` (one half). Thumb is decoded at every halfword, so confirm a hit with `a6700_disasm`.
  For Thumb and A32 every partial carries `companion` (the nearest `movt` on the same register in the
  window) and `implied` (the full constant that pair builds); the text output prints
  `companion 0x... implies 0x01A61BC0 != queried 0x019C1BC0 (cannot form it)`, or "no MOVT on this
  register in the window" (F-159). A64 partials have no `implied` key. A MOVT of the high half whose
  low half no move builds in the window is also a partial (`"anchor": "high"`, text `(MOVT)`): the
  census to use when the low half is loaded or computed. The scan reads raw encodings, so data blocks
  cannot hide a site (a Capstone sweep census can). Text mode only counts the partials per file; add
  `--partial` to list them (25 per file; `--json` has all). `--within LO:HI[,LO:HI...]` keeps only sites
  inside those address ranges (a function's bounds), so a common small immediate does not flood (F-179).
  Cost (F-216, F-212): `--cp` or `--file` answers in seconds. The whole-tree scan (native engine) lists
  the tree, opens each file once and scans on all cores (`--jobs N` limits the threads; progress lines go
  to stderr every 5 s): about 1 s with a warm file cache and tens of seconds cold on the 50k-file
  `usr_full` tree (it was I/O bound: two opens per file in series, plus a third Python pass for the
  skip count, which the engine now reports itself). `--engine python` is the slow reference (minutes;
  background it). The tree mode skips non-ELF images, so `cpapp-b.bin`/`av-cam.bin` need `--cp` or
  `--file PATH --arch ...`; a positional path or a raw file without `--arch` fails at once with that spelling.
  Example: `a6700_binsearch consts 0x19DA1B8 --cp`.
- **Raw image helpers (Rust only, F-205).** Build: `cargo build --release --manifest-path
  tools/native/a6700-binsearch/Cargo.toml`; run the binary directly (no Python wrapper):
  `a6700-binsearch ptr FILE VALUE... [--base B] [--json]` lists every little-endian 64-bit
  occurrence (any alignment) with file offset and VA; `a6700-binsearch table FILE --off O --size S
  --count N [--base B] [--json]` dumps fixed-size records as 32-bit words.
- **Raw-image dump, table, string and signature helper (Rust only, F-187, F-199, F-221).** Inputs and
  setup: `cpapp-b.bin` under `artifacts/a6700-boot/cp-fw/` (or `A6700_CP_IMAGE`; base `0x108000`),
  `cargo` for `cargo build --release --manifest-path tools/native/a6700-cpdump/Cargo.toml`; tests:
  `cargo test` in the crate. Run the binary directly; addresses are Ghidra addresses, hex.
  `a6700-cpdump words LO HI [--cols 4]` word dump of a literal cluster, with string peeks for words that
  point at a printable string; `rows ADDR --stride B --count N` table rows; `find VALUE [--range LO:HI]`
  aligned words equal to VALUE (rows holding a pointer); `ptrs LO HI [--range LO:HI]` aligned words in
  [LO,HI); `strings SUBSTR [--refs]` strings containing SUBSTR (+ words that point at them);
  `sig ADDR... [--name N] [--mod M] [--file ELF] [--delta D] [--elf-va]` shortest byte window (4..32 bytes,
  walking forward up to 256 bytes) that is unique in the file, printed as a `rel` gate line. ADDR is a Ghidra
  address; for an ELF `--file` the tool maps it to the ELF VA by the ELF type (the table of
  [A6700_ADDRESS_MAP.md](A6700_ADDRESS_MAP.md): `.so` +0x100000, `ET_EXEC` such as `im.elf` +0), no `--delta`
  needed (`--elf-va`: ADDR is already an ELF VA; `--delta` overrides). A `.ko` (ET_REL) has no ELF VAs and is
  refused with the pointer to `a6700-ap-tasks --gate`. One call from the launcher (F-187):
  `a6700_gate_run --signature LIB GHIDRA_ADDR NAME [--sig-mod MOD]` runs `a6700-cpdump sig` and prints the gate line
  (needs the built `a6700-cpdump`; `--rel-gate` stays the fixed-length variant). The `a6700_trace`
  address-range filter and the register-name views of F-192 (`--cp-view evr|mtg`) are not part of it.
- **Typed C from the Ghidra servers (Rust only, F-200).** `cargo build --release --manifest-path
  tools/native/a6700-decomp/Cargo.toml`; `a6700-decomp ADDR... [--out DIR] [--ports 8093,8091,8089,8090]
  [--program P] [--print]` asks `force_decompile` of each running server in turn (derived project
  first; port 8089 needs `--program`) and writes one `<addr>_<name>.c` per function, or says what each
  server answered. It never starts or changes a server (`ghidra_mcp status --all`).
- **Link log filter (Rust only, F-205).** `cargo build --release --manifest-path
  tools/native/a6700-linklog/Cargo.toml`; `a6700-linklog RUN_DIR_OR_FILE... [--queue 0x80C2019F]
  [--len 0x10] [--epoch A..B] [--ext out,log,txt]` prints the log lines naming a queue id (whole hex
  token) and/or a length, with the epoch of the line (`~N` = carried from an earlier line). The match is
  format-agnostic over the model log shapes. The kernel-callers part (every OSAL send/receive of each
  `.ko` with its constant queue id) is not built; it belongs to the F-201 queue-id tool.
- Engines: the Rust crate `tools/native/a6700-binsearch` (built on first use; `--engine auto`, the
  default) and the pure-Python reference (`--engine python`), which give the same JSON
  (`tests/test_a6700_rootfs_index.py` compares them).
- Wall times on usr_full (Windows host, warm file cache; 2026-12-09):

  | Query | old Python | Python engine | Rust engine |
  |---|---|---|---|
  | `qid 0x003E014D` | 16.2 s | 16.9 s | 5.6 s |
  | `importers u_osal_reg_sync_msg_queue_cb` | 14.7 s | 12.0 s | 6.1 s |
  | `consts 0x19DA1B8 --cp` | - | 2.2 s | 0.29 s |
  | `consts 0x003E014D` (tree) | - | 21.4 s | 5.9 s |

  A cold first read of the tree took 282 s (old `qid`). The outputs of all engines were identical.
- Inputs and setup: the module tree `artifacts/a6700-boot/analysis/usr_full` (or `--root`),
  `cargo` for the native engine (without it the Python engine runs) and `pyelftools` from
  `requirements.txt`. A missing tree stops with a message naming it.

**Kernel modules in `a6700_disasm` (F-129).** For an ET_REL `.ko` the relocations against `.text` are
applied to the listing: a `bl` prints its callee (`bl #0x3c  ; <vpool_alloc>`), with `target` set for a
callee in the module's own `.text`, and other relocations print as `; R_AARCH64_ADR_PREL_PG_HI21
.rodata+0x20` (JSON key `reloc`). `cp` as the file (or `--cp`) is `cpapp-b.bin` with `--base 0x108000
--space ghidra`; `disasm` without `--arch` takes the mode of the 1 KiB block at the address (most of
the image is Thumb, A32 regions such as `0x5D5C00..0x610800` decode as `arm`; a stderr note names
the choice), `xrefs` scans Thumb unless `--arch arm`.

**`a6700_disasm` raw-blob addresses, `scan-offset`, `strings-at` (F-156, F-158).** On a raw blob
`--base` alone leaves the default space `file`, so `--addr` is a file offset. An `--addr` past the end
of the file is refused before decoding and one at or above `--base` prints a warning with the file
offset used; both name `--cp` (Ghidra VA) and `--space vaddr` as the fix. `--space` given explicitly
is trusted. `scan-offset FILE --imm 0x11c [--cp] [--arch ...] [--no-names] [--json]` is a linear sweep
over the executable ranges listing every load or store whose memory operand has that displacement
(struct field offset), with `fn 0x... <ledger name>` from the `a6700_refs` index and the annotation
ledger when known; PC-relative literal loads are skipped and counted; a Thumb/A32 mixed blob is swept
in one mode (`--arch`). `strings-at FILE ADDR... [--words N] [--max-len N]` (the addresses may also
follow `--addrs`) prints the NUL-terminated string and optional 32-bit words at addresses of the
chosen space. `disasm --resync` (F-165, F-166) shows each undecodable unit as a `.data` row and goes on instead
of stopping (data blocks, literal pools; `data_rows` in the JSON); a region that mixes A32 and Thumb
still needs one call per `--arch`. With `--cp` the mode note is followed by a warning when under 60 % of
the block decodes in the picked mode (data, literal pool or the other mode). They replace the E9650
`scan_0x11c.py`, `peek_data.py` and `peek_strings.py` scripts.

**Rootfs code index (`a6700_rootfs_index`).** `a6700_trace modules` matched executed AP blocks
against the whole rootfs, read in full on each build (minutes over `/mnt/c`). The index
(`python -m tools.research.a6700_rootfs_index build`, also built on first use) keeps the executable
segments and their 8-byte keys under `artifacts/.host-state/a6700-rootfs-index/<rootfs>/` (local, not
synced; rebuilt when the rootfs file list, sizes or mtimes change), and a query hashes only the
executed blocks. `A6700_ROOTFS_INDEX` moves the index root. Only occurrences whose ELF VA has the
block VA modulo 4 count toward the 64-hit cap.

**Disassembly exports (F-119).** Ad-hoc listings under `appfw-work/.../dis/` are not authoritative:
they can be partial and their kernel-module addresses can sit at the ELF `.text` file offset instead
of Ghidra's load address (0x28 apart for `osal_uipc.ko`). Read instructions from Ghidra
(`disassemble_bytes` / `disassemble_function`) or `a6700_refs` instead. When a jump table points at
code with no Ghidra function, add `[[program.<module>.function]]` entries for the targets to the
annotation ledger (section 2.12) so the derived project gets them; the shared projects stay read-only.

## 3. Probe conventions

### 3.0 Run controller mode (default; acceptance E9399, snapshots E9396, rules in `docs/a6700-cp/FINDINGS.md` section (e))

The former run-termination plan file was removed by the owner after implementation. Its phases are now documented by
[E9399](evidence/9399-a6700-runctl-p0-p2-acceptance-determinism-and-plugin-icount-fix.md) (P0-P2 acceptance),
[E9396](evidence/9396-a6700-ap-savevm-loadvm-identity-snapshot-ladder-and-auto-start.md) (P4 snapshots, implementation log in
its section 9), [E9393](evidence/9393-a6700-m1-lockstep-boundary-overshoot-idle-warp-and-lost-wakeup-stall.md) (P3 lockstep
boundary) and [FINDINGS.md section (e)](a6700-cp/FINDINGS.md#e-tooling-and-process-rules-in-force).

`a6700_run` and `a6700_cp_run` end a run on a guest-time event decided inside QEMU
(`hw/arm/a6700-runctl.h`), not on host time. The runner passes `runctl=on,...`, always opens QMP
(reads of `runctl-verdict` only, never HMP sampling), waits on the QMP `STOP` event or the process
exit, resolves the verdict (`tools/research/a6700_verdict.py`), writes `summary.json` v2 and ends
QEMU (QMP `quit`, then the process tree). The process exit code is the verdict code.

| Verdict | Exit | Meaning |
|---|---|---|
| `reached` | 0 | a `--until` target event fired (PC gate, `content-frame`, `uart-stop`, ...) |
| `idle` | 10 | all vCPUs idle in WFI, no progress event, under the instruction threshold for `--idle` guest s |
| `budget` | 11 | `--budget` guest s used up (WFE/busy-poll spins end here, with `hot_pcs`) |
| `fault` | 20 | a `--fault-on`/`stop=fault` gate or `--fail-on-uart` marker fired |
| `refused` | 30 | the model refused an access (CP `cp-unmapped`, `ospi-refuse`) |
| `guard` | 40 | host guard (`--max-wall`, log cap): an invalid run, never a guest result |
| `error` | 2 | tool or QEMU failure, or QEMU exited without a verdict |

Flags (both runners): `--budget GUEST_S`, `--idle GUEST_S` (machine default 5, 0 = off),
`--idle-max-insns N` (default 50M per window, tuning value), `--until EVENT[,EVENT]` (repeatable),
`--fault-on GATE[,GATE]`, `--gates FILE` (= `--pc-gates`; a gate named in `--until` gets
`stop=target`, one in `--fault-on` gets `stop=fault`, written to `<rundir>/gates.effective.txt`;
`stop=` tokens already in the file also work, and `stop=target` gate names are added to the
controller's `until` list automatically), `--pc-gate-plugin PATH`, `--stop-on-uart TEXT` /
`--fail-on-uart TEXT` (literal text matched by the in-machine UART tee, `.` is literal, regex syntax is
refused; `uart-stop` is added to the until list). `--max-wall`/`--timeout` is only the host guard
(runctl default: AP 1800 s, CP 600 s; legacy: 120 s / 20 s). The CP runs under `-icount
shift=1,sleep=off` by default (`--no-icount` opts out). `--legacy` restores v1 exactly (host-time monitor,
`--stall-after`, `--stall-kill`, CP HMP stalled sampler, exit code 0); `--stall-after`, `--stall-kill`,
`--hmp-sample`, `--dump-klog` and `--snapshot-at/--load-snapshot` are refused in runctl mode. `--qmp`,
`--cp-link`, `--timebase-quantum-ns`, and the snapshot flags imply `--legacy` (the link harness owns
QMP; harness integration is P3) unless `--runctl` forces the controller.

`summary.json` v2 keeps every v1 key (`verdict` now holds the v2 name in runctl mode, `exit_status`,
`verdict_reason`) and adds `schema_version`, `mode` (`runctl`|`legacy`), `run_verdict`
(`name`, `exit_code`, `event {name, kind, guest_ns, icount, vcpu, pc}`, `end_guest_ns`, `wait_pcs`,
`hot_pcs`), `runctl` (events, idle windows) and `runctl_config`; with `--gates` the `pc_gates` block
records the plugin path and SHA-256. Repeatability is judged on verdict name, event name, `guest_ns`
and `icount` (`a6700_verdict.same_result`). Plugins are built per QEMU build:
`build_qemu.sh` writes `artifacts/a6700-boot/plugins/<build-id>/` (the private dir name, or `shared`)
and the runners look next to the build of `QBIN`. Example:

```
QBIN=~/qemu-a6700-build/rc3/qemu-10.0.0/build/qemu-system-aarch64 \
  venv/bin/python -m tools.research.a6700_cp_run <new-rundir> --idle 5 --budget 120 ...   # exit 10 on idle
```

### 3.1 Early-exit gates for `a6700_run` (legacy mode, `--legacy`)

Do not give a QEMU run a large timeout as its end condition. In `--legacy` mode `a6700_run` ends at
a host-time gate (superseded by 3.0; `stall`/`head-freeze` are never a stop claim) and
records the verdict as `verdict` and `verdict_reason` in `summary.json` and `summary.txt`:

| Flag | Verdict | Meaning |
|---|---|---|
| `--stop-on-uart REGEX` | `success-marker` | a matching `uart0.log` line ends the run |
| `--fail-on-uart REGEX` | `fail-marker` | repeatable; a matching line ends the run (no default patterns) |
| `--stall-after S` | `stall` | no new uart bytes for S seconds (off by default) |
| `--stall-kill` | `head-freeze` | a gate-table milestone missed its guest-time deadline |
| `--max-wall S` | `max-wall` | backstop, default 120 s (`--timeout` is the old name) |
| (log size) | `log-cap` | `uart0.log`, `run.out` or the CP `stderr.log` above 256 MiB (override: env `A6700_LOG_CAP_BYTES`, bytes) |
| (QEMU exits) | `exited` | QEMU stopped on its own; the status is in the reason |

The gates read only `uart0.log`, `run.out` and the process state, so they are observer-free.
QEMU's process tree is terminated (TERM, then KILL after 5 s). Use a gate and a small
`--max-wall` in place of a large `--timeout`. Example:

```
python -m tools.research.a6700_run <new-rundir> --machine-opts ... \
  --stop-on-uart '<success regex>' --fail-on-uart 'Kernel panic|Oops:' --stall-after 120 --max-wall 300
```

The stall window must match the phase. On the E9334 configuration, `--stall-after 20` stopped at
guest t=15.44 s (20.2 s wall with no bytes, `e9343-stall-gate-01`). The same configuration with
`--stall-after 120` ran on to `[UDTR_MEDIA] end` (454 lines) and then stopped 120 s later
(`e9343-stall-gate-02`). Use 120 s or more for kernel boots and treat 20-30 s as too short.

- **Observer-free first (E9211).** A claim that execution stops or blocks at a point
  needs one run without gdbstub or single-stepping, made with
  `venv/bin/python -m tools.research.a6700_run <new-rundir> --machine-opts ...`, before it is
  recorded. gdb probes perturb the guest. `artifacts/a6700-boot/analysis/hwtimer_probe.py`
  is untrusted for stop claims; use `tools/research/gdb_rsp.py`.
- **gdb only on a free port.** Do not hardcode `-s` or port 1234; an orphaned QEMU keeps the
  port busy and the next probe fails with "Address already in use". Use:

  ```python
  from tools.research.a6700_preflight import free_gdb_port, gdb_args
  from tools.research.gdb_rsp import Rsp
  port = free_gdb_port()
  cmd += gdb_args(port) + ["-S"]          # -gdb tcp:127.0.0.1:<port>
  rsp = Rsp.connect("127.0.0.1", port)
  ```

  If QEMU still reports the port in use (race with another agent), treat the start as
  failed and pick again; do not connect to a port you did not open.
- **New run directory per probe**, with a fresh qcow2 overlay on the raw eMMC base. Never
  boot the base image or reuse an overlay. `a6700_run` enforces both; ad-hoc scripts must
  do the same (`a6700_run.make_overlay_cmd`, `a6700_run.build_qemu_cmd`).
- **Always kill your own QEMU in `finally`.** Start it with `a6700_run._detach_kwargs()` and
  end it with `a6700_run.terminate_tree(proc)` (TERM, then KILL; `taskkill /T` on Windows);
  never kill by name or by pattern. Stop a runner (`a6700_run`, `a6700_cp_run`) with SIGTERM,
  not SIGKILL: QEMU sits in its own process group, and only a TERMed runner stops it.
- Keep a hard wall timeout, record the exact command, QEMU SHA-256 and machine options
  (`a6700_run` writes `summary.json`), and preserve failed runs.
- Delete logs above 50 MB unless needed (`a6700_run` does this unless `--keep-big-logs`).
- **Event-driven, not sleep-driven.** The idle guest uses only a few percent of host CPU,
  so fixed waits waste time. Trigger on a UART marker, a breakpoint hit, or host-side
  quiescence of the QEMU process, never on a guessed duration.
- **Guest reads that are not safe** (observed 2026-11-29, `run-dmm-state-*`):
  - `cat /proc/osal/minfo` oopses the guest kernel in `vpool_dump` [osal_uipc]; never read it.
  - `/proc/udm/dmm_global_que` dequeues and frees a pending message when read; never
    read it. Do not write `/proc/udm/dmm_log`. `dmm_local_que`, `dmm_timer`, `dmm_units`,
    `dmm_info` and `dmm_log` (read) are safe.
  - Guest `/tmp` writes (vfat on `nflasha10`) did not reach the overlay; return data
    over the console, not through guest files.
- **Drain every console socket you open.** A driver that connects to the `-chardev socket`
  console and only `sendall()`s (reading `uart0.log` instead) freezes the whole machine
  after 8,192 bytes of guest output: the macOS AF_UNIX receive buffer
  (`net.local.stream.recvspace`) fills, and QEMU's `qemu_chr_fe_write_all` retries
  `EAGAIN` with `g_usleep(100)` on the vCPU thread while holding the main lock
  (`uart-wedge.md`, 3/3 reproduced; a draining client ran 600 commands / 4.9 MB without a
  wedge). This is a probe bug, not a PL011 model bug. Start a drain thread right after
  `connect()`:

  ```python
  threading.Thread(target=lambda s: [None for _ in iter(lambda: s.recv(65536), b"")],
                   args=(sock,), daemon=True).start()
  ```

  `a6700_run` uses `-serial file:` and cannot hit this buffer limit; note that one ad-hoc
  `-serial file:` boot (`run-appfw-stopdump-2`) stalled at ~5.4 s guest time with an
  idle vCPU polling in `emmc.ko`, which is not yet explained. Earlier conclusions that blamed the
  guest console, the uipc table lock or "output after ~50 s" for a stall
  (`run-dmm-state-1/-3`, `uipc-dump-stall.md`) are superseded by this cause.
- **gdb single-stepping** over frequently hit breakpoints starved eMMC interrupts until
  `va_emmc_reset` panicked (`run-dmm-bp-3`). Prefer one stop with memory reads over many
  step-over breakpoints. `run-dmm-bp-2` (gdbstub, stop at 2,972 bytes, ~100 % CPU) is a
  separate, unreproduced event.
- **Do not drive the CP-ready line (GPIO P17.4) before pcie-if registers INTID 92**
  (about 4.59 s): the guest reboots at ~4.7 s and `-no-reboot` ends QEMU. The
  `cp-stub=on` handshake windows therefore start at 5.05 s.
- **Do not sample that early window with the QEMU monitor** (`stop` + `xp` at guest
  ~4.5 s also ends the run, independent of the stub).
- A shell client must keep the *connected* socket from a successful `connect()`; keeping a
  failed `socket()` object and sending on it gives `ENOTCONN`.

### 3.2 Gated co-sim runs from a pair rung (`a6700_gate_run`, P-001)

**Run policy (owner, 2026-12-09):** no verification runs. Start a simulator run only to find
the next blockage, and use as few as possible. Answer everything else from existing run data and
static analysis, put all gates for a question into one run, and start from the nearest rung. A
gate-plugin run without gdb is already observer-free (E9211). Reports list every run with the
reason it was needed. Use the window trace (`--trace`, below) before a writer chase.

One command replaces the per-run launcher copy (`notes/e9626/launch_g*.sh`), the monitor loop and
the hand count of gate hits. Run it on the WSL side from the repository root.
**Epoch unit (F-021):** one epoch = 1 ms of guest time (the launcher runs the lockstep with
`--quantum-us 1000`; `guest_ns = epoch * 1e6`, so `--epoch 60000` is guest 60 s).

```bash
python -m tools.research.a6700_gate_run --rung e9590 --preset e9590 \
  --gates-cp artifacts/a6700-boot/gates/e9630_cp_gates.txt \
  --gates-ap artifacts/a6700-boot/gates/e9616_ap_gates.txt \
  --epoch 60000 --name my-run --prefix e9630          # run dir ~/a6700-runs/e9630-my-run
python -m tools.research.a6700_gate_run ... --dry-run  # validate gates; print command, the whole run spec and the rung load decision
#   (F-162: also refuses a rung whose recorded CP machine options or pinned eMMC image this run lacks, with the exact --cp-opt / A6700_EMMC fix)
python -m tools.research.a6700_gate_run --summarize ~/a6700-runs/e9630-g6   # table of an old run
python -m tools.research.a6700_gate_run --list-presets
```

Rules from the friction log:

- **Deref base (F-004).** A `deref=` copied from another gate reads the register at *this* address;
  check in the listing which register holds the object there before reusing it. The loader rules
  are checked before launch, and a plugin load error is printed in the early-death reason.
- **Loop heads (F-005).** A gate on a loop top sees only the iterations that run; gate each record at
  a fixed offset from the base on the first iteration, and read a zero-hit WARN as "check the
  address", not "not reached".
- **Per-hit cap (F-072).** Per-hit `REGS` lines stop at `max=` (default 64); the summary prints
  `WARN ... logged N of M hits` when the cap cut them, and `--values` sees only the logged hits.
- **New opt-in model option (F-137).** `--preset e9590-head --cp-opt NAME=on` (or `--ap-opt`) loads a
  rung through its recorded rebind: the declared tokens are waived there; no hand-copied rebind lists.
- **Pinned tree (F-069).** While other agents edit the shared checkout, run from a pinned tree
  (`git worktree add <dir> <rev>` or `git archive <rev>` with `artifacts/` linked), never from the
  working tree with foreign uncommitted edits.
- **A/B base (F-076).** Build an A/B base binary from the tree recorded for the base run
  (`bins/<id>/tree.json` or the preset `tree`), not from emulators HEAD.
- **Loop watch (F-075).** `--loop-watch [SPEC]` and `--loop-watch-plugin` are observer options and
  are not part of the pair identity, so a rung loads with them.
- **Other checkouts (F-068).** Runner paths compare checkout-relative (from `artifacts/`,
  `qemu-a6700/` or `tools/`), file hashes stay strict, so `select_rung` finds rungs saved from another
  checkout; default-on option drift is waived through the rung's `layout-rebind.json`.

- `--gates-cp` and `--gates-ap` may each be given alone (F-100); the other side then runs without the
  gate plugin. Gate files are checked against the `pc_gate_trace` loader rules (8 tokens and 8 `regs=`
  per line, `deref=`/`deref2=` syntax and 1..64 byte lengths, `rel` signatures, `after=`
  targets) before anything starts; each problem is printed as `file:line`.
- `--preset` selects the QEMU binary, its plugin pin and the control gate (`PRESETS` in the
  module; add a row instead of copying a launcher). A preset carries no rebind: how a rung loads under
  that binary is read from the rung (below). Host paths come from `A6700_PAIR_ROOT`,
  `A6700_EMMC`, `A6700_QEMU_BUILD` or `QBIN`, `A6700_RUNS`, `A6400_VENV`, else the defaults
  of the other a6700 tools; a missing one is a named error.
- The tool waits and prints the verdict: `reached` (exit 0), `refused` (30, identity diff
  printed), `crashed` (20), `unreached` (50) or `hung` (40: no epoch progress for
  `--hung-after` s, default 300; only the processes it started are killed).
- The run directory is exactly `<prefix>-<name>` (the launcher builds `$RUNPFX-$NAME` once). A
  `--name` that already starts with `<prefix>-` has the repeated prefix dropped with a notice
  (F-052: `--prefix e9636 --name e9636-g1` gives `e9636-g1`). `--summarize` takes any existing
  directory path, including older `P-P-N` ones. `--dry-run` prints only validation, the run
  directory, command and environment, and ends with `dry run: nothing launched` (F-051).
- Per gate label: hits, approximate first/last epoch (plugin icount scaled onto the timebase),
  last `deref` bytes; zero-hit labels are folded into one line plus an F-005 warning. The
  full summary is written to `<runs>/<prefix>-<name>.gate.json`.
- Machine options go in `--cp-opt NAME=VALUE` / `--ap-opt NAME=VALUE` (repeatable), never a hand-built
  `CP_MORE`: the tool builds the runner tokens and the rebind declaration, prints every env key it passes
  (empty ones flagged), and exits 60 (`option-missing`) right after launch when a requested option is not
  on the started QEMU command line (F-061).
- **Plan-time option preflight (F-224).** Before any launch the plan refuses a machine-option set the
  machine would refuse at startup: mutually exclusive options (`cp-front-key`, `cp-peer`, `cp-link`
  pairwise; `=off` values do not count) and options that are not a property of the pinned QEMU binary
  (a string scan of the binary; `--sd-card` adds `cp-front-media`, and the message names it as the source).
  The check makes no claim for a binary that does not look like the a6700 build.
- **`--qemu-arg SIDE:TOKEN` (F-217).** One raw QEMU argument word for the `cp` or `ap` QEMU per use, in
  order (`--qemu-arg cp:-drive --qemu-arg cp:if=sd,index=1,file=PATH`). Appended to the side's runner
  word list as `--qemu-arg=TOKEN`; CP words are also declared in the rebind. `-machine`/`-M` are refused:
  machine options stay on `--cp-opt`/`--ap-opt`.
- **`--send SIDE:ADDR` and `--module-gate` (F-211).** `--send ap:ADDR` (repeatable, single lowercase hex
  token) adds `send=ADDR` to the trace plugin of that side (`sends.bin`; needs `--trace`/`--watch` on that
  side). `--module-gate FILE.ko SYMBOL[+OFF] --rung R` prints the `K_<MODULE>_<SYMBOL> abs 0x...` gate line of a
  kernel-module symbol on that rung (runs `a6700-ap-tasks --modules --gate`, build it on this side first;
  [I]) and exits; use the address in an AP gate file or with `--send ap:ADDR`.
- **`--find-option NAME` (F-220).** Lists the presets that pass the machine option and the CP option string
  each produces, plus the launcher lines that name it.
- **`--watch` and gate-file forms (F-219).** `--watch cp:ADDR+LEN:r|w|rw`: ADDR hex (0x optional), LEN decimal
  or `0x`-hex (a bare hex LEN such as `1D0` is rejected). Gate-file addresses are one lowercase hex token.
- Write gate files only with `--new-gates PATH` (stdin, refuses an existing file) or under
  `set -o noclobber` (F-062).
- **`rel` gate line (F-104):** `--rel-gate LIB ELFVA NAME [--sig-len 16]` prints `NAME rel ELFVA SIG
  # LIB file offset 0x...` with the file bytes at ELFVA (PT_LOAD mapping), validated with the gate-file
  rules; it warns when the signature occurs more than once in LIB and refuses one that runs past the end of
  the PT_LOAD segment holding ELFVA. Pipe the lines into `--new-gates`. When the signature is not unique
  even at `--sig-len 32` (shared prologues), gate a unique call site instead (the `bl` into the function,
  from `a6700_disasm xrefs` or `a6700_strmap callers`) and record that the entry is gated through it (F-049).
- **Module of a `rel` gate (F-088):** `mod=NAME` (a rootfs basename such as `libosal_uipc.so`, or a
  rootfs path) on a `rel` line makes `a6700_gate_run` check before launch that the signature is at ELFVA
  of that file in the AP rootfs (`artifacts/a6700-boot/analysis/usr_full`, or `A6700_ROOTFS`); a
  mismatch or an ambiguous name refuses the run. A `pc_gate_trace` build that knows the key (marker
  `a6700-pc-gate-mod-key-v1`, emulators after the F-088 change) gets the file unchanged and ends that
  gate's `HIT` and `GATE` lines with `mod=NAME`; an older build, which AP rungs may pin, gets
  `<run>.ap_gates.txt` (or `.cp_gates.txt`) without the key, and the summary keeps the caller's file and
  hash. Return addresses (`x30`) are named by `a6700_gate_hits` through `<run>/ap/maps.txt`, written by
  `a6700_trace modules --write-maps` from a `--trace ap` run (see the window trace below).
- **Early stop (P-003):** `--until-hit L1,L2 [--until-control LABEL]` ends the run at the next epoch
  boundary once every label and the positive control have hit: verdict `answered` (exit 0), stop epoch
  and reason in the summary and in `harness.json` (`ended_by: stop-request`). The run is an exact prefix
  of the full run (`p003a-until1`: 6771 sample rows byte-identical to the full runs). A zero-hit row of
  an answered run only covers epochs up to the stop.
- **AP processes, threads and VMAs of a rung (F-171):** `tools/native/a6700-ap-tasks` (Rust, build like the
  index: `cargo build --release --manifest-path tools/native/a6700-ap-tasks/Cargo.toml`; `target/` is git-ignored,
  so rebuild after every pull that touches `src/` (F-223: a stale binary lacks newer options such as `--modules`); run from the
  repository root in WSL): `a6700-ap-tasks --rung R --store ~/a6700-store [--pid N] [--threads]
  [--show-offsets] [--json] [--kallsyms FILE] [--raw FILE --raw-base PA]`. Lists tasks with state, syscall
  hint (futex address) and kernel frames; `--pid` adds that process's VMA table. It reads through
  `a6700_ram --ap --serve` (no second snapshot reader) and stops with exit 2 when an offset check fails;
  offset derivation in the crate README. `--read-user PID:VA:LEN` hex-dumps guest user memory (LEN <= 4096,
  page-table walk of the leader's `mm->pgd`); `--threads --uipc-queues` prints the 16 bytes and `q=` (first u32) at arg2
  of threads whose last syscall is ioctl 0xffffffff80000007 / 0x80000001.
- **Gate hit sequences (Rust only, F-205).** `a6700-gatelog diff RUN_A RUN_B [--side ap|cp]
  [--regs x0,x30] [--context N]` compares the HIT sequence (label plus the chosen registers) of two
  runs and prints the first divergence; `a6700-gatelog any-reg RUN VALUE [--side ap|cp]` lists every
  hit, of any label, whose logged registers hold VALUE. RUN is a run directory or a log file.
- **CP ring-scan diagnostic (F-232, default off).** No plugin or machine change: the existing
  `pc_gate_trace` `regs`/`deref`/`deref2` gates already express it. Pass the preset
  `tools/research/gate_presets/cp_ring_scan.gates.txt` as `--gates-cp` (alone, or merged into your CP gate
  file). It gates the ring scan `0xBD25AE` (`r0` = ring_state; `deref=r0+0x4:4` is the runtime ring base,
  `deref2=+0x0:8` the index pair `[base+0]`/`[base+4]`) and `0xBD2616` (`str r2,[r1]`, the slot address the
  firmware stored). Log-only, so a run without the file is unchanged. Decode with
  `a6700-gatelog ring RUN [--side cp]`: per scan it prints base, A, B, empty/ready, `scatter(A+1)`
  (`slot = base + (((t<<2 & 0x07FFFFE0) | (t & 7)) << 5)`, `t = A+1`; the `movt r4,#0x7ff` at `0xBD2604`
  makes the mask `0x07FFFFE0`, not the `0x7FFE0` of the E9813 text) and the logged slot, and flags a
  mismatch. Hits past the gate's `max=` carry no values.
- **One label's hits (F-093, F-092):** `python -m tools.research.a6700_gate_hits RUN LABEL
  [--comp ap|cp] [--deref] [--group-by REG] [--maps FILE]` prints the count, first/last icount and
  ~epoch, an epoch histogram and the distinct values per register. The log (plain or `.gz`) is
  streamed by the native `tools/native/a6700-gatelog` (build it like the index; about 8x faster
  than the Python fallback on a 26 MB `.gz` CP log). AP `pc` is shown as `base+offset` of the
  gate's module; `x30` is `unmapped` unless a `/proc/<pid>/maps` text is given (`--maps` or
  `ap/maps.txt`), because the plugin logs only the gate module's base. RUN may be
  `//wsl.localhost/<distro>/home/...` or `\\wsl.localhost\<distro>\...` (F-099); under Git Bash a bare
  `/home/...` (rewritten by MSYS to `<Git>/home/...`) is mapped back to the UNC form (section 2.14).
- **Positive control (F-041):** every gated run gets the preset's control gate (e9590: CP
  `ctl_cp_sys_ev_notify abs 1e396c`; a CP file that already gates that address keeps its own label),
  written to `<runs>/<prefix>-<name>.cp_gates.txt`; the summary warns when the control has zero hits.
  `--no-control` leaves it out.
- **Status and wait (F-002, F-025):** `--status RUN` prints one line (`running at epoch X (rate, time
  left)`, `hung`, `reached`, `answered` or `ended`); `--wait RUN [--wait-max SECONDS]` blocks until the
  run ends and prints its summary, or returns after at most SECONDS (default 100, below the 120 s
  foreground tool limit; F-102) with exit 3, the status line and the re-poll command. `--timeout` is the
  old name of `--wait-max`. RUN is a directory, `<prefix>-<name>` or `<name>`.
  Start the run itself with `run_in_background`, then use these instead of `sleep` or tail loops.
- **Link line epochs (F-103):** the bridge `harness.log` line `bridge ap->cp: WRITE (...)` ends with
  `epoch=N` (the epoch at receipt) and each `harness.json` bridge decision has `epoch`; binaries built
  from emulators `5b5f827` on also end the AP `link route bank A`, `cp-dmatx route bank A` and
  `AP request #N published` lines with `epoch=N`. `a6700_cosim_rowcheck` prints the epoch per row.
- **Epoch rate:** the summary and `.gate.json` (`epoch_rate_ms`) give ms per epoch at the start,
  middle and end (about 5 to 6 ms on an idle host; a rising end value is a harness regression).
- **Early death (2026-12-09):** a started QEMU, runner or harness that dies while the launcher still runs
  (and no verdict was written) is `crashed` within about 15 s, with the runner exit status and the last
  stderr lines; the `--hung-after` watchdog no longer has to expire. A start that failed with ENOMEM
  (9p `/mnt/c` reads under memory fragmentation, dmesg `p9_tag_alloc`) is retried once after 10 s before
  any epoch ran; the failed attempt is kept as `*.start1` and listed in `start_attempts`. The harness
  verdict reason names the QEMU load error (`qemu_cause`, F-070).
- **Detached start (F-073):** `--detach` starts the run in its own session, waits until the launcher pid
  is recorded, prints pid and console path and returns (exit 2 with the console tail if the start
  fails). Use it from a `wsl ... bash -lc` that returns at once; follow with `--status`/`--wait`.
- **Rolling saves (F-067):** `--save-tag TAG --save-from EPOCH [--save-every N --save-keep K]` map onto
  the harness `--pair-save`, `--snapshot-at-epoch`, `--pair-save-every`, `--pair-keep` (`--save-every`
  needs `--save-keep`).
- **Delivery barrier (2026-12-09):** at every lockstep boundary the harness reads both machines'
  `cp-link-status` with the boundary sample and sends `cont` only when each machine has applied every
  frame the bridge wrote to it (`rx_seq`, no partial frame) and the bridge has read every frame it sent
  (`tx_seq`); bytes left in a machine's own outbound queue end the run. The old sync (two `query-status`
  round trips) was not a delivery proof and diverged under parallel load. `harness.json`
  `timebase.barrier_polls` counts boundaries by polls needed.
- **One-command boundary sample (E9880):** binaries from emulators `d39046a` on have the read-only
  machine property `timebase-boundary` (run state, `vclock-ns`, icount and `cp-link-status` as one
  JSON object). The harness probes it at the first boundary, checks that reading against the four
  commands (`query-status`, `qom-get vclock-ns`, `query-replay`, `qom-get cp-link-status`) and then
  sends one QMP command per poll instead of four; an older binary keeps the four commands. A QMP
  command costs 0.26 to 0.5 ms per machine on the WSL host, so a poll drops from about 1.8 ms to
  about 0.7 ms. `harness.json` `timebase.boundary_sample` names the path (`timebase-boundary` or
  `four-commands`); `A6700_TB_BOUNDARY_PROP=0` forces the four commands (the A/B control).
- **Doorbell counters (F-149):** an AP machine started with `cp-link` prints one line at exit,
  `a6700-cp-counters: pulses .. raises .. latched .. reraised .. latch_clear .. bell_in .. bell_out ..
  bell_out_dropped ..` (log only, emulators commit named F-149). The `bell pulse` and `doorbell P17.4
  raised` lines in `ap/model.log` are throttled (n <= 50 or <= 32, then every 100th) and are not event
  counts. `a6700_gate_run --summarize RUN` and the run report print the line as `doorbell counters`
  (JSON key `doorbell_counters`); `pulses` counts this process only, the others include the restored
  snapshot. A run killed before a clean exit, or on an older binary, has no line.
- **Machine barrier (P-003b, opt-in):** `--machine-barrier` (spec key `machine_barrier = true`) lets
  both machines pass boundaries without link frames on their own (emulators `60d1eab`); the harness
  handles only held boundaries (frames, runctl stops, the `--epoch` stop) and merges the skipped rows
  from `barrier-{ap,cp}.log`, so `timebase-samples.jsonl` is the same stream. Receipt: harness.json
  `timebase.machine_barrier`, `.gate.json` `machine_barrier_stats`. Refused with `--save-tag`, link-*
  targets and binaries without the property (F-094: `--dry-run` and the launch scan the chosen binary,
  `--like` ones included, and name the preset binary when that one has it); `--until-hit` stops at the next held boundary. Rung e9590
  to 46000 (`mb-*`): byte-identical gated and ungated, also 4 in parallel; 76.7 s -> 38.6 s ungated,
  83.2 s -> 43.3 s gated. Not the default yet. **Not sample-neutral once link frames flow (F-152):**
  `e9646-l1` (no barrier) and `e9646-l2` (barrier) from one rung have identical AP and CP samples up
  to epoch 33300 and identical AP samples throughout, but the CP icount differs from 33301 (69,500 vs
  86,507 instructions in that epoch), where the first AP<->CP frames cross: the frames are delivered
  at different boundaries (the harness log shows the first DOORBELL one epoch apart). Samples agree
  only in a window without link traffic. A/B pairs must use the same mode; `--summarize` and the run
  report print `timebase mode: machine barrier ON/off`.
- **Binary and long waits (F-090, F-091):** `--list-presets` and `--dry-run` print the binary path and
  sha256; a `--qbin`/`QBIN` binary that differs from the preset's is a warning; `--like RUN` takes the
  binary, preset and machine options of an earlier run. Start long runs with `--detach`, then
  repeated `--wait RUN` calls (each returns within `--wait-max`, default 100 s), or `--wait RUN
  --wait-max 540` under a Bash timeout of 600000 ms (one progress line per minute), or a Monitor on
  `<run>.gate.json`. `.gate.json` and harness.json carry `layout_rebind` (None = exact identity).
- **Run request (P-004):** `--spec run.toml` with `rung`, `preset`, `qbin`, `[gates] cp/ap` (relative
  to the spec), `cp_opts`, `ap_opts`, `epoch`, `until_hit`, `until_control`, `control`, `name`,
  `prefix`, `budget`, `machine_barrier`, `strict_identity`; command-line flags win. It is what the
  caller asks for; the effective configuration is the run spec below.
- **Run spec and launcher (P-004 R2).** `a6700_gate_run` writes the effective configuration of the run to
  `<runs>/<prefix>-<name>.runspec.json` (schema `a6700-run-spec` v1, created once, never overwritten) and
  starts `python -m tools.research.a6700_runspec launch SPEC NAME BUDGET --load-pair ...`; the launcher
  (a Python port of the old `a6700_cosim.sh`) builds the harness command from the spec and the harness
  verifies it (`a6700_link_harness --run-spec FILE` refuses to start when its QEMU binary or its
  rebind/strict environment differs from the spec; `harness.json` `run_spec` holds path, sha256, strict
  flag and rebind). Fields: `qbin`, `python`, `runs`, `prefix`, `pair_root`, `emmc`,
  `inputs.{cp_backup,nor_image,idt_preload}`, `gates.{plugin,cp,ap}`, `cp_more`, `ap_more`,
  `ap_standins`, `rebind.{qemu_sha256,dropped_ap_opts,dropped_cp_args,added_cp_args,added_ap_opts}`
  (explicit declarations only), `strict_identity`. Unknown keys and wrong types refuse. `--dry-run`
  prints every field (F-061; `--cp-opt`/`--ap-opt` end up in `cp_more`/`ap_standins` and
  `rebind.added_*`), the preset binary check, and the **rung load decision**: accepted or refused, the
  route (`exact-binary`, `verified-binary`, `machine-identity`, `layout-compare`, `declared-binary`,
  `declared-in-spec`), both binary hashes and the machine identity. The decision covers binary and layout
  identity; every other pair identity key (runner arguments, inputs, RTC) is still compared by the harness
  at load time. `python -m tools.research.a6700_runspec show SPEC` prints a spec.
- **CP Backup history (F-197).** The `e9772-head` preset uses `ms-lg` (see below). E9768 used the overlay
  `Backup-caminit-overlay-6c7b-mapB-g29a-tp-lif-l5-ld-6cB-ms.bin` (`ms`, sha256 `e6229f49...40aa1d1c9`; the six
  capcon mode-sequencer items added to map A, E9768), declared in the run spec as `inputs.cp_backup` and shown in
  the dry run as `CP Backup: ms sha256 ...`. `--cp-backup NAME|FILE` selects another one. `6cB` is an earlier
  default (sha256 `a8736fb2...`), kept for the old rungs (`e9590`, `f085-*`, `f142-*`, `e9768-e*`), which were
  saved with it; with the default those rungs are refused by name with a message that points at `--cp-backup 6cB`
  (history) or the current lineage. A named Backup that exists must match its pin; a missing one is a launch
  error that prints the rebuild command. The deprecated `CP_BACKUP` variable still overrides, with a notice.
  The `a6700_setup` step `cp-backup` (run by bootstrap) verifies the pin and rebuilds `ms` from the pinned `6cB`
  file with `a6700_cp_backup_overlay make-mapb --base <...-6cB.bin> --ids 300a5,300a6,300a7,300a8,30101,3015e
  --grow-block0` (reproduces the pin byte for byte); `6cB` itself comes from `repin-mapb` (E9513). The Backup bytes
  are proprietary and never committed.
- **Earlier F31 preset `e9768k-head` (E9768).** binary `bins/camv-d6ea5f05` (emulators `0724702`), options
  `cp-vph-pnl-frame=on` and `cp-camv-sync=on` added automatically (an explicit `--cp-opt` of the same name wins),
  Backup `ms`. A finding run from the pinned rung is
  `python -m tools.research.a6700_gate_run --preset e9768k-head --rung e9768k-e34002 --name <n> --gates-cp <file>`
  (rungs `e9768k-e33001` before the 0x3003 request, `e9768k-e34002` after it). The older rungs and presets
  (`e9590`, `f085-head`, ...) stay as history: load them with `--cp-backup 6cB`.
- **F31 presets `e9770r-head`, `e9771-head` and `e9772-head` (newest last).** `e9770r-head` = binary
  `bins/mtgref-d9570cc1` (emulators `d27de0c`) with `cp-vph-pnl-frame=on`, `cp-camv-sync=on`, `cp-mtg-ref-tick=on`,
  for rung `e9770r-e35000`. `e9771-head` = binary `bins/camvirq-f078a560` (emulators `8198e43`), where these three
  and the AP model `sysv-camv-irq` are defaults, for rungs `e9771r-e36000` / `e9771r-e37000` (E9771):
  `python -m tools.research.a6700_gate_run --preset e9771-head --rung e9771r-e37000 --name <n> --gates-cp <file>`.
  A rung saved before a default-on option existed loads under the new binary only with the rung's binary declared
  (`A6700_REBIND_QEMU=<rung qemu sha256>` in the environment; the report then says `ACCEPTED via declared-in-spec`).
  `e9772-head` = binary `bins/lensdet-1521a1ee` (emulators `e072020`, `cp-lens-detect-open` default on) with the
  named CP Backup `ms-lg` (`ms` plus the map-B lens GPIO items `0xF90AA0`, `0xF90AA3..0xF90AAF`, E9772; pinned in
  `a6700_runspec.BACKUPS`; selectable with `--cp-backup ms-lg`; the default is now `ms-lg-ring`, the slot-ring layout
  of `ms-lg`, since the coordinator decision of 2026-12-12 (E9872, preset `e9871-head`), so `ms` and `ms-lg` rungs
  (e9768k-*, e9770r-*, e9771r-*, e9772c-*) need their preset or `--cp-backup ms` / `ms-lg`), for the cold lineage `e9772c-e34002` / `e9772c-e36004`:
  `python -m tools.research.a6700_gate_run --preset e9772-head --rung e9772c-e34002 --name <n> --gates-cp <file>`.
- **Value chain walk (Rust, F-207).** `a6700-trace chain <run>/cp/trace 0xADDR --rung e9772c-e34002 --symbols cp-symbols.nm [--depth 8]`
  (from the repository root; `--ap` for AP RAM, `--raw FILE --raw-base PA` for a flat image; `--symbols` is an nm-style
  `ADDR T NAME` file, optional). Per hop: the word's content from the rung (the read-only `a6700_ram --serve` helper),
  first and last writer pc with function, store count and the distinct watched writers; if the last writer is a copy routine
  (`--copy NAMES`, default the memcpy family, or `--copy-pc`) and `insn.bin` has its call, destination, source and length are
  `r0..r2` at its entry and the next hop is `src + (ADDR - dst)`. It ends, with the reason printed, at an `mmio.bin` address,
  a writer named `Backup` / `rcv_msg` (or pc `0xBCCE8C`; `--stop-fn`, `--stop-pc`), a writer that computes the value (then use
  `a6700_trace slice`), a missing table, or the depth. At a `Backup` / `rcv_msg` stop it prints `r0..r3` at the last entry
  of the stop function before the writer's icount (the Backup item id or receive queue id is one of them; which one follows
  from the callee's signature, [I]); that needs `insn.bin` (`--trace-insn`), else the line says so.
  **Getter hop (F-207):** with `--code FILE --code-base HEX` (a flat Thumb image such as `cpapp-b.bin`, base `0x108000`) and
  `--symbols`, a last writer that is not a copy routine is decoded back from its store (at most 10 instructions, through
  plain `mov`s). When the stored register came from `bl G` and `G` is `movw`/`movt`/`bx lr` or `ldr r0,[pc]`/`bx lr` returning
  the stored value, the walk continues at that object address [I]; otherwise the line says why not. Run on the real rung
  `e9772c-e34002` and trace `e9772-c1/cp/trace` (store pc `0x6b11f6` after `bl 0x6b98fc`: object `0x10C3AB0`, then its vtable
  word `0xD04838`); the constructed-table tests stay in `cargo test`. A writer pc that no decode from the function start or a
  resync within 40 bytes reaches is reported as such, not guessed.
- **Layout check before a model build (Rust, F-206).** `a6700-layout-src check-source [--tree <emulators>/qemu-a6700] [--base REV]`
  compares the working tree with REV (default HEAD) for the machine sources `build_info.py` hashes and reports changed or
  removed `struct`/`union` definitions (rung identity), changed `DEFINE_PROP_*` entries (qdev field list) and changed `VMSTATE_*`
  entries (only valid inside a subsection with `.needed`). Exit 0 = neutral, 1 = layout-changing, 2 = usage. Run it before
  `build_qemu.sh`; the rule is in `emulators/qemu-a6700/AGENTS.md`. The tree defaults to `$A6700_EMULATORS_TREE`.
- **AP trace by kernel module and `av-cam.bin` (Rust, F-204, F-208).** `a6700-trace cov-modules <run>/ap/trace maps.txt`
  prints blocks, bytes and executions per module; `a6700-trace cov-diff <run_a>/ap/trace <run_b>/ap/trace maps.txt [LIMIT]`
  lists the blocks only in one run, grouped by module, from `cov.bin` alone (no `lastw.bin` / `sends.bin`). `maps.txt` is the file
  `a6700-ap-tasks --modules --write-maps` writes. Blocks in no listed range are counted as `(unmapped)`, so an AP trace that
  did not record kernel code shows empty module rows instead of a wrong attribution. `a6700-trace writers DIR LO HI [BEFORE_IC]`
  groups every watched store in the range by (pc, size, address) with counts and first/last value, next to the `lastw` row.
  [I] until run on a real AP trace: tested on constructed tables only.
- **Trace queries added for the friction batch C (F-190, F-198, F-199, F-201, F-204, F-208, F-213, F-218).**
  - *Address ranges (F-190, F-199).* `a6700_trace mmio --addr LO-HI` (or `--range LO-HI`; for `watch`, `--range N` stays the watch
    range index) keeps the registers in the range; `who-wrote LO-HI` takes a hex range as well as `ADDR+LEN`. A `watch` on a run
    without `watch.bin` now says that the file exists only when the run started with `a6700_gate_run --watch SIDE:ADDR+LEN:r|w|rw`.
  - *Value and icount filters (F-213).* `a6700_trace who-wrote ADDR[+LEN] --value V[,V...]` keeps the `lastw` rows whose last value
    is V and the `watch` stores of value V (watch keeps every store, `lastw` only the last). `a6700_trace sends --ic LO..HI`
    (plugin icounts; also `a6700-trace sends|senders|qid ... ic=LO..HI`) keeps the send records inside the window (the retry
    window). Edge coverage: `edges.bin` holds INDIRECT branches only (`blx rM`, `bx rM`, `ldr pc`, `tbb/tbh`, AArch64 `blr/br`);
    a direct `bl` to a helper never appears in `callers`. For direct callers use `a6700_refs who`; to learn whether a helper ran,
    `a6700_trace never-ran`; extending the plugin to direct `bl` targets was not done.
  - *Distinct writers (F-208, F-198).* The plugin option `writers=on` writes `writers.bin` (kind `writers`, version 2, 48-byte
    records: word address, pc, last value, first ic, last ic, count u32, size u8, byte offset u8, pad) with up to 8 distinct writers
    per last-writer word (`writers_cap=N` words, default 2000000; overflow is counted in `meta.json` `lastw.writers_overflow`).
    `lastw.bin` is unchanged (so old readers and old runs keep working; `writers.bin` is optional everywhere). Enable it for a
    gate run with `A6700_TRACE_WRITERS=1` in the environment of `a6700_gate_run`. `a6700-trace writers DIR LO HI` and
    `a6700_trace who-wrote` print the rows that overlap the asked bytes, so a byte field (`strb`) is told from its neighbours;
    `who-wrote` also warns when the single last store of a word does not cover the asked byte. The refs-index half of F-198 (a
    `movw #imm` plus register-offset `strb`) is not part of `a6700-trace`; it stays with `a6700_refs`.
  - *AP last-writer table (F-204).* `lastw=` is a virtual range sized for CP DRAM; for the AP the plugin option
    `lastw_phys=LO-HI` keys the table by the physical RAM address of each access (`qemu_plugin_hwaddr_phys_addr`), which covers
    kernel, module and `av-cam.bin` stores. Set `A6700_TRACE_AP_LASTW_PHYS=LO-HI` (hex) for `a6700_gate_run --trace ap`; the
    AP trace then also records memory callbacks (cost: every AP RAM access). `lastw.bin` `addr` is then PHYSICAL (`meta.json`
    `lastw.phys` is true); `a6700_trace diff --side ap` and `who-wrote --side ap` work with it. `sends.bin` on the AP needs
    `a6700_gate_run --send ap:ADDR` (F-211) with the kernel VAs from `a6700-ap-tasks --modules --gate`. [A] the physical
    address of RAM is `mr->addr + offset` of the RAM block (QEMU 11.1 plugin API); the plugin compiles, an AP recording
    with it has not been run.
  - *Who sends on queue X (F-218).* `a6700-trace senders <run>/cp/trace [--queue 0xID] [--ic LO..HI] [--symbols NM] [--limit N]`
    groups `sends.bin` by CALLER FUNCTION (the return address mapped through an nm-style symbol file): sends, return sites,
    ids and send entries per function. Without `--symbols` the rows are keyed by return address.
  - *Queue id owner (F-201, F-205).* `a6700-trace qid [ID...] [--kernel-callers] [--rung R [--store DIR] [--python CMD] |
    --waits-json FILE] [--no-auto] [--root DIR] [--repo DIR] [--thumb FILE[@BASE]]... [--a64 FILE[@BASE]]... [--symbols NM]
    [--cp DIR] [--ap DIR] [--ic LO..HI] [--limit N]` decodes the id (bit 31 / bits 30..28: peer processor or local, [I]
    from the `osal_snd_msg` decompile, E9770) and scans for the construction site (Thumb-2 `movw`/`movt`, AArch64
    `movz`/`movk`, raw pattern search so the linear-sweep desync of F-214 cannot hide a hit). **The image set is
    automatic**: every AArch64 ELF of `artifacts/a6700-boot/analysis/usr_full` (user space, libraries, the 120 kernel
    modules), `vmlinux.bin`, `av-cam.bin` (flat, `0xffffffc001000000`) and the CP image (`cpapp-b.bin`, Thumb-2 at
    `0x108000`, or `A6700_CP_IMAGE`); a missing input stops the tool with its path (E9771: an id built only in an image
    that was not searched is invisible). `--root` changes the rootfs tree, `--thumb`/`--a64` add images, `--no-auto`
    turns the automatic set off. Sites in ELF files print `ELF VA`, in kernel modules `section+off in function+off`.
    A cold run over the whole set reads about 700 MB of rootfs (about 1 minute over `/mnt/c`, several seconds warm).
    **Waiting task (F-201):** `--rung R` runs `python -m tools.research.a6700_cp_waits --rung R --all --no-signals
    --json` from the repository root (use `--python` for the interpreter that has the rung store, e.g. the WSL venv;
    `--waits-json FILE` takes a saved report) and joins the CP OSAL queue at index `id & 0xFFFF` to its waiting
    tasks (task id, entry, name, state, saved pc, return candidates) [O, rung RAM]. The AP side has no queue
    directory decoder: AP waiters are not joined (the CP match is a lead, not proof which processor owns the id).
    **Kernel callers (F-205):** `--kernel-callers` lists every OSAL send (`osal_snd_msg`, `osal_snd_sync_msg`,
    `osal_snd_sync_direct`), receive (`osal_rcv_msg_tmo`) and register (`osal_reg_msg_queue_cb`,
    `osal_reg_sync_msg_queue_cb`) call of each kernel module in the set with its constant queue id (x0), from the
    `R_AARCH64_CALL26` relocations plus a backward `movz`/`movk` scan in the enclosing function; with ids, only the
    calls with those ids. Sites whose x0 is loaded, computed or passed in print `not constant` with the reason. [I]:
    static, ignores conditional-branch joins; modules have no local symbols, so many sites show "(no symbol)" and a
    bounded prologue guess. Tested on constructed instruction bytes and on the real `codec_drv.ko`/`dmm.ko`.
- **Kernel module gates without hand work (Rust, F-203).** In WSL from the repository root:
  `a6700-ap-tasks --rung R --modules --gate path/osal_uipc.ko osal_snd_msg --gate path/osal_uipc.ko osal_rcv_msg_tmo+0x10
  --write-maps RUN/ap/maps.txt --avcam artifacts/a6700-boot/av-cam.bin` prints the loaded modules (name, core base, size; the
  `core_layout` offset in `struct module` is located and checked, not assumed), one `LABEL abs 0xADDR` gate line per
  `--gate` (the section layout of the `.ko` is recomputed like `layout_sections` and must match the loaded size, else
  no line is printed) and writes a maps file that `a6700_gate_hits` reads, so kernel and `av-cam.bin` `x30` / `pc`
  values show as `module+0xOFF`. [I] until run against a real rung: tested on constructed memory and a constructed `.ko` only.
- **Kernel-side AP gates (E9771).** `artifacts/a6700-boot/gates/e9771_apk_gates.txt` gates the `osal_uipc.ko` entry
  points (`osal_snd_msg`, `osal_snd_sync_msg`, `osal_rcv_msg_tmo`, `osal_set_msg_src`, the register calls) as `abs`
  gates at module base `0xffffff80005c9000` + `.text` offset. `a6700_gate_hits RUN <label> --comp ap --group-by x0`
  then lists the queue ids, and `x30` names the caller: `0xffffff80........` is a kernel module, `0xffffffc001......`
  is `av-cam.bin` (file offset = address - `0xffffffc001000000`; disassemble with `a6700_disasm disasm
  artifacts/a6700-boot/av-cam.bin --base 0xffffffc001000000 --space vaddr --addr <address>`; `xrefs` also takes
  `--space vaddr` with that base since F-202).
- **Deprecated for one release (P-004 R2):** the environment contract of `a6700_cosim.sh` (`QBIN`,
  `A6700_PY`, `CP_MORE`, `AP_MORE`, `AP_STANDINS`, `GATES` with `A6700_GATE_PLUGIN`/`CP_GATES`/
  `AP_GATES`, `LEGACY_RUNG_QEMU`, `A6700_REBIND_*`, `CP_BACKUP`, `NOR_IMAGE`, `IDT_PRELOAD`). The script is
  now a ten-line wrapper over `a6700_runspec from-env`, and `a6700_gate_run` still reads these variables
  from the caller's environment into the run spec; both print a DEPRECATED note. Use `--preset`,
  `--cp-opt`/`--ap-opt`, `--spec` and the rung record instead. `LEGACY_RUNG_QEMU` now takes the dropped
  lists from the rung's `layout-rebind.json` (a rung without one needs explicit `A6700_REBIND_DROPPED_*`).
  `a6700_gate_run` keeps no `.env` file any more (`--like` still reads one from an old run). The host
  path variables of `a6700_gate_run` itself (`A6700_PAIR_ROOT`, `A6700_EMMC`, `A6700_QEMU_BUILD`/`QBIN`,
  `A6700_RUNS`, `A6400_VENV`) are not deprecated.
- **Rung identity (P-004 R3, E3).** Two identities, both checked fail-closed at load:
  1. *Binary hash* (sha256 of `qemu-system-aarch64`, in every rung manifest): the exact-binary route.
  2. *Machine identity* (`python -m tools.research.a6700_layout identity RUNG [--qbin Q]`): one sha256
     over everything `compare_layout` is strict about (machine, core QEMU tree hash, struct-definition
     hashes of the machine sources, a6700-snap blobs, vmstate sections, qdev vmsds, non-diagnostic option
     values), per machine and combined. The machine source revision enters only as those struct hashes;
     `emulators_commit` and the binary hash are reported as information (a commit that changes no layout
     must not invalidate a rung). Equal identity implies an empty layout comparison, so it is the fast
     accept; an unequal one falls through to the full comparison, which tolerates only new structs and new
     inert options and refuses on any other drift.

  `<rung>/layout-rebind.json` (the sidecar; schema `a6700-rung-layout-rebind` v1, outside git like the
  rung store) records, once: the rung's binary hash, the dropped default tokens (`dropped_ap_opts`,
  `dropped_cp_args`), the dump arguments, the layout and `machine_identity` of the verifying binary,
  and `declared_binaries` (a binary without a layout descriptor, named by hash, with the run that showed
  it loads the rung). Load order for a binary that is not the rung's own: declared binary, verifying
  binary, equal machine identity, accepted layout comparison; anything else refuses with the reasons.
  Commands: `a6700_layout bind RUNG --run RUN` (RUN loaded the rung, no failures), `bind RUNG --run RUN
  --saved-by-run` (RUN saved the rung; its binary is the identity and the run's harness failures do not
  matter because the run is used only to identify the binary), `declare RUNG --run RUN --reason TEXT`,
  `identity RUNG --stamp [--qbin Q]` (adds `machine_identity` to an older record from its recorded
  layout, and `rung_machine_identity` from Q), `check RUNG --qbin Q [--strict-identity]`. New rungs get
  their sidecar automatically (F-161): at the end of a saving run the harness calls
  `a6700_layout.bind_saved_rungs` for every rung the run saved, in saved-by mode. It writes nothing,
  and prints `layout sidecar none: rung T - run is not clean: ...`, when the harness verdict is not
  `pass` or a failure row remains; it keeps an existing record and reports a `bind` refusal as
  `refused`. The rows land in `harness.json` (`layout_sidecar`) and in the `a6700_gate_run` report.
  `bind --saved-by-run` stays for older rungs. A rung without a sidecar loads only under its own
  binary.
- **Lockstep boundary contract (F-160, F-161).** A machine stops at a boundary `epoch * quantum` on
  the first instruction end at or after it, because QEMU rounds the icount deadline up
  (`icount_round`). With `-icount shift=1` an instruction is 2 ns, so a machine whose virtual clock has
  an odd ns offset stops 1 ns late (offset 0 or 1 ns, never early). The offset becomes odd when an idle
  `sleep=off` warp lands on a timer deadline of an odd ns count: the 54 MHz VPH/MTG period of
  900900 clocks is 16683333 ns (it was 33366666 ns at 27 MHz). The harness therefore checks, per
  boundary and machine, `0 <= vclock - epoch*quantum <= 2**shift - 1` (`a6700_timebase.boundary_error`),
  not `skew == 0`; an early stop or a miss of 2 ns or more is still a failure. A pair save stays
  refused at a boundary that is not exactly on the clock (`a6700-timebase` `pre_save`), so a save that
  lands on an odd-offset boundary fails closed and the next one is used. Receipts written before the
  change keep their `(expected 0)` rows; `a6700_timebase.recheck_run RUN` re-judges the sample stream
  and `a6700_layout bind` / the sidecar writer treat those rows as superseded only when every sample
  passes the contract.
- **Parallel virtual time (plan AF, E6700039).** The round-robin icount used to share one clock between the
  vCPUs, so virtual time was the sum of their instructions (CP memcfg loop: 3.86 ms of guest time per MiB against
  under 1 ms of CPU time on the camera). With machine property `parallel-time` (default on, `=off` is the upstream
  shared clock) each vCPU keeps its own clock in a round. A round opens after the deadlines have run and lasts
  `pt_target = min(next deadline, PT_ROUND_NS)` with PT_ROUND_NS = 10 us of guest time (10000 ns in icount units,
  `icount_round`). A vCPU runs until its share is used up or it halts; a halted vCPU woken by another vCPU runs
  again from the waker's time; an early exit keeps the same vCPU as the pass cursor; a stop breaks the pass at the
  cursor and the round resumes there. The round closes at `qemu_icount = pt_base + max(pt_local)`. A timer armed
  inside a round fires at the next round open (lateness at most one round); lockstep boundaries are deadlines, so
  a round ends on them. Guest-time gates and rungs move with this timebase: rebuild them, or load them with
  `A6700_REBIND_QEMU` as in E9551. The round state is the vmstate subsection `a6700-tcg-rr-pt`, written only while
  a round is open.
- **Harness verdict in the gate report (F-160).** `run_verdict` (reached, idle, fault: the guest
  outcome) and the receipt `verdict` (pass/fail: the harness's own checks) are different fields. The
  report line reads `reached (HARNESS VERDICT FAIL, N failures)` with the first three failure rows when
  the receipt failed; `.gate.json` carries `harness_receipt_verdict`, `harness_failure_count`,
  `harness_failures`.
- **`--strict-identity` (E3, evidence runs).** `a6700_gate_run --strict-identity` (spec key
  `strict_identity`, `A6700_STRICT_BINARY=1`) turns the whole second identity off: only the exact rung
  binary loads; declared binaries, machine identity and layout comparison refuse. The flag is recorded
  in the run spec and the receipt.
- **Option groups and `models=` (P-004 E1).** Every machine property carries its group as the first
  token of its description; `emulators/qemu-a6700/a6700_options.json` lists them (AP and CP, 116
  booleans): **model** (49: 25 AP, 24 CP; verified hardware models, default on, `name=off` is the
  control), **stand-in** (60: 54 AP, 6 CP; host-made replies, probes, boot-mode alternatives,
  input-bound devices; opt-in, always listed explicitly), **diagnostic** (log-only; never part of the
  machine identity or of a rebind token list), plus `param` and `harness` values. The source of truth is
  the tag plus `tests/test_a6700_default_on.py`; nothing was reclassified. Both machines accept
  `models=verified` (default, same as no `models=`) and `models=none` (every `[model]` boolean the
  command line did not set is switched off: the flag-off control of all models at once). An explicit
  `name=on/off` always wins, in any order, so every old command and rung stays valid. Each machine
  prints one line at machine-init-done, after the defaults resolved:
  `a6700-options: {"schema":"a6700-effective-options","version":1,"machine":...,"models":...,
  "model_on":[],"model_off":[],"stand_in_on":[],"stand_in_off":[],"diagnostic_on":[],"harness_set":[],
  "params":{}}` (AP in `model.log`, CP in `stderr.log`). The harness copies it into `harness.json`:
  `ap.effective_options`, `cp.effective_options` and `effective_options.{ap,cp}`
  (`a6700_layout.parse_effective_options`). `cp-vph-pnl-frame` is tagged `[model]` but default off until
  verified (E9644); it is the one `[model]` option `models=verified` does not enable.
- **Snapshot subsections (P-004 E2).** State that exists only with an opt-in or stand-in option goes into
  its own conditionally registered blob or a vmstate subsection with a `needed` callback, never into a
  whole-struct section (F-054). The layout descriptor reports `needed` for every vmsd and subsection.
  `compare_layout` compares everything outside the subsections strictly, refuses a removed or changed
  subsection, and accepts a new subsection only when it has a `needed` callback; the machine identity
  ignores the flag. `a6700_layout check-build QBIN` (run by `build_qemu.sh`) checks the binary against
  every pinned rung that has a `layout-rebind.json` (`e9590`, `f085-e81501`, `f142-e80000`,
  `f142-e79000`, plus any other tag of `cosim/PINNED` that has one) and reports the rest as not
  checkable (saved before the layout descriptor). `A6700_LAYOUT_STRICT=1` makes a drift fail the build.

```toml
name = "q1"
rung = "e9590"
preset = "e9590"
epoch = 60000
until_hit = ["K_SyS_read"]
[gates]
cp = "../artifacts/a6700-boot/gates/e9637_cp_gates.txt"
ap = "../artifacts/a6700-boot/gates/e9637_ap_gates.txt"
```

### 3.2.1 Storage retention (`a6700_store_gc`, automatic before every run)

Inputs and setup: none beyond the store (`~/a6700-store/cosim`, `~/a6700-runs`, `~/qemu-a6700-build` in WSL;
`A6700_STORE`, `A6700_PAIR_ROOT`, `A6700_RUNS`, `A6700_QEMU_BUILD` override). Python reason: filesystem policy glue
called by the Python harness.

Where rungs go. `project_paths.a6700_pair_root()` resolves `A6700_PAIR_ROOT`, else `<store>/cosim` when that
directory exists (a cold run without `--like` included), else the checkout's `artifacts/a6700-boot/snapshots/cosim`.
Saving a rung under the checkout on a Windows drive (native or `/mnt/<letter>/`) is refused with one message
(`a6700_link_harness --pair-save`, `finalize_rung`); `A6700_ALLOW_REPO_RUNGS=1` overrides it on purpose.

```sh
venv/bin/python -m tools.research.a6700_store_gc            # dry run, all defaults, sizes are APPARENT
venv/bin/python -m tools.research.a6700_store_gc --apply    # delete; prints the real free-space delta per filesystem
venv/bin/python -m tools.research.a6700_store_gc --trees    # also the private QEMU build trees (add --apply)
```

Defaults and rules (dry run unless `--apply`; every decision is printed):

| Object | Rule | Never deleted |
|---|---|---|
| Run directory | big files (`*.qcow2`, `*.bin` of 1 MiB or more: overlays, `lastw.bin`, `irq.bin`, `sends.bin`) of all but the newest `--keep-run-disks 10` runs | every small file (run spec, logs, gate logs, summaries, receipts); runs that saved a rung named in `PINNED` or in a preset, or that `PINNED`/a preset names; runs with a file written in the last 30 minutes. Pinned runs take no slot |
| Pair rung | per family (tag without `-e<epoch>`) the newest `--keep-rungs 3`; the whole family of the newest rung | tags in `<root>/PINNED` or `--pin`; rungs named by a preset of `a6700_gate_run.PRESETS` (tag or `<family>-e..`); rungs another kept rung's `layout-rebind.json` / `pair.manifest.json` names; rungs written in the last 30 minutes or saved by a live run |
| Build tree | everything not listed here | `bins/`, base trees (`src`, `q<ver>`), the newest tree by mtime, the tree named by the newest frozen binary's `tree.json` and by presets of that binary, trees named in `docs/a6700-cp/NEXT_SESSION.md`, `--keep-tree`, trees built in the last 30 minutes |

`a6700_gate_run` calls `store_gc.auto_retention` before it starts or detaches a run. It acts when the filesystem of
the run or rung root, or the host drive under the WSL disk (`/mnt/c`; `A6700_HOST_FREE_PATH` overrides), has less
than `A6700_FREE_GB` free (default 100). It applies the run and rung rules (never the tree rule), prints one line
(`store retention ...: removed N run files and M rungs ...; store free X -> Y GB (+Z GB real)`) and never fails the
run (`A6700_AUTO_GC=0` disables it). When the host drive is still below the threshold it adds the hint
`compact the WSL disk: scripts/compact_wsl_disk.ps1`.

Apparent versus real. The run root and the store are one xfs reflink image: a copy-on-write rung counts fully in a
dry run but frees only its own blocks. Read the real gain from the `--apply` free-space delta, not from the dry run.
The image (`/var/lib/a6700-store.xfs`) is mounted with `discard`, so deletes punch holes in it at once. The WSL root
(`ext4`, also `discard`) holds the build trees. `ext4.vhdx` returns space by itself when it is a sparse VHD
(`wsl --manage <distro> --set-sparse true`, distro stopped; the NTFS attribute `SparseFile` on `ext4.vhdx` shows it);
otherwise run `scripts/compact_wsl_disk.ps1` from an elevated PowerShell (it refuses while `qemu-system` runs in WSL
unless `-Force`, shuts WSL down, compacts with `Optimize-VHD` or `diskpart` `compact vdisk`, prints the size before
and after).

Build trees. A frozen binary under `bins/` does not read its build tree: it is a single executable, its probe and
trace plugins are prebuilt under `artifacts/a6700-boot/plugins/<tag>`. Deleting a tree costs rebuild time only
(a clone of `q11.1.4` is a plain 1.4 GB copy on ext4, and its first build is a full build) and one convenience: a probe or trace plugin *rebuild*
for a binary whose `tree.json` names a deleted tree falls back to any kept tree with the same `qemu-plugin.h`
SHA-256 (the manifest records it); binaries frozen before `tree.json` need `A6700_QEMU_TREE=<tree>` for that.
Reuse trees: keep one long-lived incremental tree and rebuild it per experiment

```sh
A6700_BIN_ID=<id> sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/q11.1.4/qemu-11.1.4 ~/qemu-a6700-build/<working-tree>
```

with the same `<working-tree>` directory every time (`ninja` rebuilds only what changed and `A6700_BIN_ID` freezes each
result under `bins/`). Clone a new tree only for a reason that needs a second binary tree at the same time (parallel
agents building concurrently, an older machine base); name it after the owner and delete it when done.

By hand: `du -sh ~/a6700-xfs/* ~/qemu-a6700-build/bins ~/qemu-a6700-build`, then the dry run above; `--pin <tag>` or a
line in `PINNED` protects a rung; `df /mnt/c` shows the host drive.

### 3.3 Fenced what-if forks (`a6700_gate_run --probe-poke`, RE pipeline review Recommendation 4)

**Purpose.** A probe tests whether a hypothesis is *sufficient* and shows the next blocker. Example: "if
`[[fb+4]+0x30]` is 0 at the next execute, is the parked `0x0119` request released, and what blocks next?".
The run writes guest state, so **a probe result is never a fidelity result, never a model, never a rung
and never evidence of firmware behaviour.** The only claim it can back is "forcing X is / is not
sufficient for Y". A record that reports a probe result carries this sentence (`probe_fence.RECORD_SENTENCE`):

> A6700-PROBE-RUN: [A] probe diagnostic. The run forced guest state with the probe_poke plugin; it shows
> only whether the forcing is sufficient and what blocks next. It is not a hardware model, not a fidelity
> result and not evidence of firmware behaviour.

**Inputs and setup.**

| Input | Where it comes from | When it is missing |
|---|---|---|
| plugin source | emulators `emulators/qemu-a6700/tools/probe_poke.c`, found through `project_paths.emulators_location()` (sibling clone or `ALPHAPRISM_EMULATORS`) | named error: clone the emulators repo or set `ALPHAPRISM_EMULATORS` |
| QEMU 11.1 source tree (plugin API 7, write calls) | `A6700_QEMU_TREE`, else the `tree.json` manifest beside `QBIN` (written when `build_qemu.sh` freezes a binary with `A6700_BIN_ID=<id>`: tree relative to the build root, emulators commit, plugin API version, `qemu-plugin.h` SHA-256), else the tree that holds `QBIN` (`<tree>/build/...`); older bins without the manifest still need `A6700_QEMU_TREE` | named error with the `build_qemu.sh` command |
| plugin binary | built on first use by `bash emulators/qemu-a6700/build_plugin.sh TREE probe_poke OUT` into `artifacts/a6700-boot/plugins/probe-<tree id>/` (`build_qemu.sh` also builds it with every tree); `A6700_PROBE_PLUGIN` overrides | build failure is printed with the exact command |
| pair rung | `A6700_PAIR_ROOT` as for every gated run | named error |

`a6700_probe_poke.ensure_ready(environ, qbin=, pair_root=, rung=)` does these checks and the build and
returns the plugin path; a bootstrap can call it alone.

**Poke file** (one poke per line, `#` comment):

```
side=cp at=LABEL|0xVA hit=N mem=ADDR:LEN=HEX [ptr=4|8] [name=NAME]
side=ap at=LABEL|0xVA hit=N reg=REGNAME=HEXVALUE        [name=NAME]
```

`at=LABEL` is an `abs` gate of that side's gate file; `hit=N` acts at the Nth execution of that PC, once.
`ADDR` is `0xVA` or `REG[+-OFF]` plus pointer steps `@[+-]OFF` (`ptr=` bytes each), e.g.
`mem=r4+0x4@+0x30:4=00000000 ptr=4` writes 4 zero bytes at `[[r4+4]+0x30]`. HEX is little-endian. The CP
AArch32 register view is read-only (`patch_gdb_aa32_view.py` refuses writes and the plugin API has no other
write path for it), so `side=cp ... reg=` is refused when the poke file is parsed; use `mem=` on the CP.

```bash
python -m tools.research.a6700_gate_run --rung e9590 --preset e9590-head --machine-barrier \
  --gates-cp my_gates.txt --probe-poke my_pokes.txt --epoch 33100 --name probe-ready-clear
```

**Fences (enforced in code, tests in `tests/test_a6700_probe_poke.py`):**

- `--name` must start with `probe-`; the plugin itself refuses to load unless `run=` is a probe run name
  and `out=` lies in that run (QEMU then does not start).
- `--save-tag/--save-from/--save-every/--save-keep` are refused; the harness refuses `--pair-save` when a
  runner loads the probe plugin, and `a6700_cosim_snapshot.finalize_rung` refuses a probe run directory.
- The probe plugin is loaded only through `--probe-poke`: a `CP_MORE`/`AP_MORE` naming it without
  `--probe-poke` is refused, and `a6700_run`/`a6700_cp_run` refuse it outside a `probe-*` run directory.
- Receipts: `<run>.PROBE` beside and `<run>/PROBE` inside the run directory, the per-side
  `<run>.{cp,ap}.pokes.log` (`POKE ... pc icount old new readback ok`), and `.gate.json` with
  `"probe": true`, the poke file SHA-256, the plugin SHA-256 and every poke with its approximate epoch.
  Runner `summary.json` gets `"probe": true` (`a6700_verdict.summary_v2`).
- Refusals downstream: `a6700_verdict.same_result`, `a6700_layout bind`, pair rung saves;
  `claim_coverage --check` rule R10 refuses a coverage row whose evidence record carries the
  `A6700-PROBE-RUN` stamp; `knowledge_map check` flags a claim citing such a record unless the claim reads
  "forcing ... is (not) sufficient ...".
- Opt-in only: no preset, spec default or runner default loads the plugin. A probe run may load a rung
  (the plugin acts after the load point; `runner_identity_args` drops only the probe plugin tokens).

#### Window trace: record once, query offline (`--trace`, `a6700_trace`, Rec 1, gap 7, F-107)

**Rule: use the trace before a writer chase.** For "who writes / reads this field", "who calls this
vtable slot", "did X ever run" or "where did this value come from", start one `--trace` run (or query
an existing one) instead of a static `writes --offset` search followed by PC gates per candidate.
`who-wrote` is one hop; `slice` is the full chain.

```bash
python -m tools.research.a6700_gate_run --rung e9590 --preset e9590-head --machine-barrier --epoch 33100 \
  --name w1 --prefix e9641 --trace cp [--watch cp:1705D04+8:rw] \
  [--trace-insn cp:1E396C+0x80 --window 32950..33050]     # combinable with --gates-cp/--gates-ap
python -m tools.research.a6700_trace who-wrote 0x1705D04+8 --run e9641-w1 [--at EPOCH]   # one hop
python -m tools.research.a6700_trace who-wrote 0x1705D04 0x1705D10+8 --run e9641-w1   # F-128: several targets
python -m tools.research.a6700_trace who-wrote --value 36 [--pc 0x52C000-0x52D000] --run e9641-w1  # last value
python -m tools.research.a6700_trace insn --pc 0x1E396C [--limit 20] --run e9641-w1   # raw --trace-insn records
python -m tools.research.a6700_trace slice r0 --at 0x1E396C --run e9641-w1                # full chain
python -m tools.research.a6700_trace callers 0x1E396C --run e9641-w1      # observed indirect edges
python -m tools.research.a6700_trace never-ran 0x754CAA 0x75D890-0x75D900 [--file fns.txt] --run e9641-w1
# a hit lists the translated blocks behind it (F-191): "block start here xN" = runs that entered AT the address;
# "inside block VA+SIZE xN" = a block that only contains it (the address ran only when that block ran from its start)
python -m tools.research.a6700_trace read-never-written --top 50 --run e9641-w1
python -m tools.research.a6700_trace irqs --enabled-never-raised --run e9641-w1 [--rung R] [--window-only]
python -m tools.research.a6700_trace watch --limit 100 --run e9641-w1
python -m tools.research.a6700_trace mmio [--unmodelled] --run e9641-w1
python -m tools.research.a6700_trace diff e9641-w1 e9641-w2 [--limit 50] [--ignore-proc]   # two runs
python -m tools.research.a6700_trace modules --side ap --run e9650-a1 [--write-maps]       # AP processes
python -m tools.research.a6700_trace never-ran --side ap --module appFw.so 0x6458 --run e9650-a1
python -m tools.research.a6700_trace sends [--queue 3E] --run e9641-w1                    # F-117
```

- `--trace [cp|ap|both]` (default cp) loads the log-only `window_trace` plugin (emulators
  `emulators/qemu-a6700/tools/window_trace.c`) through `CP_MORE`/`AP_MORE`; output in
  `<run>/<side>/trace/` (`meta.json` plus binary tables), sizes and sha256 in the `.gate.json` `trace`
  block. Recorded: coverage per translated block (count, first/last icount), indirect edges (`blx`/`bx
  rM`, `mov pc`, `ldr pc`, `tbb/tbh`; AP `blr/br`), a last-writer table of CP DRAM `0x0..0x10000000`
  per 4-byte word (last pc, value, size, icount; first pc and icount; store count), words read before
  any store, every I/O address (counts, first/last pc, last values, device name), interrupt entries
  (discontinuity callback), GICv2 acknowledges (`GICC_IAR` reads), EOIs and `GICD_IS/ICENABLER`
  writes. AP: coverage and edges only (`mem=off`) unless a `--watch ap:...` needs memory callbacks;
  AP addresses are virtual and shared between processes.
- `--watch SIDE:ADDR+LEN:r|w|rw` (repeatable, LEN decimal or 0x-hex) logs every access with pc,
  value, size and icount (cap 1,000,000 per range, drops counted in `meta.json`).
- `--trace-insn cp:LO-HI|cp:FUNC[+LEN]` (LEN default 0x400) with `--window EPOCH_A..EPOCH_B`:
  every executed instruction in the range and guest-time window with r0..r15 and CPSR before it and
  its memory accesses (cap 200,000 records, 288 bytes each). `slice REG|ADDR --at PC|ic:N` walks
  back through it: register def/use from Capstone (cached as `insn.decode.txt`), memory from the
  recorded addresses, to an origin: `constant`, `device` (an I/O read), `memory-before-window` (no
  traced store; the tool says whether the CPU stored the word elsewhere in the run, else it came from
  rung RAM, DMA or a link frame), `untraced` (the value changed in code outside the range) or
  `window-start`. Flags and coprocessor registers are not followed.
- Icounts are the plugin's own counts, shown as `~epoch` (scaled onto `timebase-samples.jsonl` like
  gate hits). `who-wrote --at EPOCH` says whether the table's last writer is before EPOCH; if the
  word was also stored after it, watch the word or slice. A trace shows what ran in the simulator,
  not what would run on a camera. **`--at` limitation:** the table keeps only the first and the
  last store per word, so `--at` cannot name the writer of a word that was stored both before and
  after EPOCH, and EPOCH maps to an icount only approximately (block granular, scaled), so a store
  within about one epoch of EPOCH can land on either side. Acknowledges stand in for "raised".
- **`irqs --enabled-never-raised`** lists every INTID enabled at the window start or by a
  `GICD_ISENABLER` write in the window that has no acknowledge in the window. The window-start state is
  the GIC distributor of the run's rung (`rung` in its `.gate.json`, or `--rung`), read through
  `a6700_cp_waits.read_gic` (its `ensure_ready` checks the store and rung; `--store` as there). Without
  the rung the query refuses; `--window-only` gives the window enables alone.
- **Periodic dumps (killed runs):** `--trace-dump-every N` (default: `--save-every` when given, else
  100 epochs; 0 = only at exit) makes the plugin also write the sorted tables every N epochs of guest
  time to `<trace>/dumps/eEPOCH/` (written as `eEPOCH.tmp/`, renamed when complete; the newest two kept;
  `streams.txt` holds the irq/watch/insn stream counts at the dump, the streams stay in the top
  directory). Every table file is written to `NAME.tmp` and renamed. A reader of a run whose plugin did
  not exit takes the newest complete dump and says so. Dumps need the a6700 icount patch
  (`qemu_plugin_icount_slice`); without it `meta.json` `dump.state` says they are off.
- **`diff RUN_A RUN_B`** (native and Python engines, same JSON): blocks, indirect edges and last-written
  words only in one run, and words whose last writer pc or value differs, for example with and without
  `--cp-opt cp-evr-diag-pulse=15`. AP process keys can differ between runs for processes created in
  the window: `--ignore-proc` merges them.
- **AP processes (format version 2):** every AP record of a user address carries `proc`, the process
  key (TTBR0_EL1 without ASID and CnP bits). The plugin reads the source register of every
  `msr TTBR0_EL1/TTBR1_EL1/CONTEXTIDR_EL1` and TTBR0_EL1 at every exception taken from user code (read
  only); `meta.json` `procs` lists the keys with their ASIDs and CONTEXTIDR values; kernel records have
  proc 0, user records before the first switch proc 1. `modules` maps each process's executed blocks to
  rootfs files by their first 16 code bytes (page-aligned load bias; cached in `<trace>/modules.json`),
  and `--write-maps` writes `<run>/ap/maps.txt`, which `a6700_gate_hits` reads to name `x30` (F-092; run
  the gate run with `--trace ap`). Queries take `--proc KEY` and `--module NAME` (never-ran and callers
  targets are then ELF VAs in NAME, per process that maps it). Readers also read version 1 tables
  (proc 0) and refuse any other version. The AP runner loads the plugin only through
  `a6700_run.py --trace-plugin LIB,ARGS` (window_trace only; dropped from the pair identity).
- **Send log (F-117):** on the CP the plugin logs every call of the signal entries in
  `a6700_cp_rtos.toml` (`[osal] snd`: `osal_snd_msg`, `osal_snd_sync_direct`; `set_flg`, the state
  0x2A signal; `wup_tsk`/`iwup_tsk`, the state 0x0A signals) with r0 (queue, flag or task id), r1, the
  return address, icount and guest time (`sends.bin`, 48 bytes, cap 2,000,000). `sends [--queue ID]`
  groups them per entry and id with their callers (ID matches r0 or r0 & 0xFFFF). `a6700_cp_waits
  --run RUN` joins them: each waiting OSAL queue, object and sleeping task gets a `traced` line naming
  the callers that signalled it in the window (or "no call with this id").
- **Smoke run `e9643-trace-smoke-v3`** (rung e9590 to 33100, `--trace both --trace-dump-every 50`,
  `--machine-barrier`): reached; `timebase-samples.jsonl` byte-identical over the 200 epochs to
  `gate-mb-head2`; 3 dumps written, 2 kept per side; 1238 CP send records; 5.97 ms per epoch with both
  sides traced.
- **Log-only (E9211):** the plugin never writes guest memory or registers and has no run control,
  so a `--trace` run without gdb is observer-free and the plugin is dropped from the pair identity
  (`a6700_cosim_snapshot.drop_trace_plugin`). Keep it that way: any write or run-control call would
  make every traced run a probe. Acceptance (`e9641-trace-smoke-1`, rung e9590 to 33100 with
  `--trace cp`, a watch and an instruction trace): `timebase-samples.jsonl` byte-identical to the
  untraced `gate-mb-*` runs over the same 200 epochs.
- **Overhead and size (one short measurement, no A/B):** 5.8 ms per epoch against 3.3 ms untraced
  with `--machine-barrier` (`gate-mb-head2`), about 1.75x on a 200-epoch window that includes the
  translation warm-up; 2.8 MB of tables for 200 epochs (lastw 1.9 MB for 35,095 words, coverage
  0.4 MB, 25.5 MB plugin shadow memory). The last-writer and coverage tables grow with distinct
  addresses, not with time; watch, IRQ and instruction records are capped.

**Inputs and setup.** Needs: the emulators checkout (sibling clone or `ALPHAPRISM_EMULATORS`), a
QEMU 11.1 tree from `emulators/qemu-a6700/build_qemu.sh` (for `qemu-plugin.h`; or
`A6700_PLUGIN_INCLUDE`), the preset QEMU binary and a pair rung (`A6700_PAIR_ROOT`, see above),
Rust (`cargo`, optional: pure-Python fallback) and Capstone in the venv (for `slice`). One command,
on the WSL/Linux side, builds what is missing (`a6700_trace.ensure_ready()`): the Rust reader if
missing or stale, and the plugin into `artifacts/a6700-boot/plugins/trace-<source sha12>/`
(content-addressed, never overwrites another build; `A6700_TRACE_PLUGIN` overrides):

```bash
python -m tools.research.a6700_trace setup
```

`build_qemu.sh` also builds `libwindow_trace.so` next to every new `libpc_gate_trace.so`.

### 3.4 CP mask-ROM boot and EXBL inputs (E6700002, opt-in)

Boot-mode alternative for CP-only runs; the co-sim default (fixture stage preload) is unchanged.

Inputs and setup: the A7IV Cetus ROM from DavidBuchanan314/ILCE-7M4-RE `38edb6da`, kept git-ignored in
`artifacts/upstream/ilce-7m4-re-38edb6da/bootrom/` (clone the repo at that commit and copy it there); the update
`artifacts/firmware/a6700-2.00/firmware.tar`; the CP folder `artifacts/a6700-boot/cp-fw/`.

```sh
venv/bin/python -m tools.research.a6700_cp_backup_overlay make-ldrbkup \
  --firmware-tar artifacts/firmware/a6700-2.00/firmware.tar --out artifacts/a6700-boot/analysis/cp-exbl/LdrBkup.bin
tools/native/a6700-cp-exbl/target/release/a6700-cp-exbl nor --firmware-tar artifacts/firmware/a6700-2.00/firmware.tar \
  --fw artifacts/a6700-boot/cp-fw --ldrbkup artifacts/a6700-boot/analysis/cp-exbl/LdrBkup.bin \
  --out artifacts/a6700-boot/analysis/cp-exbl/cp-nor.bin
venv/bin/python -m tools.research.a6700_cp_run <rundir> --loader-exec --cp-ospi-flash <abs cp-nor.bin> --cp-ospi-nor \
  --cp-bootrom <abs Cetus ROM> ...
```

- `--cp-bootrom` needs `--loader-exec`; `--cp-ospi-nor` needs `--cp-ospi-flash` and excludes `adam-stub`. Paths
  must be absolute (QEMU runs in the run directory) and comma-free.
- The ROM reaches `NOR Loader Ver.00.68` and stops in the loader (table A "SPI 1st" waits for the AP; table B
  faults in "PCIe 1st"); the CP's real boot source is the AP over SPI [I], which is not modelled.
  *Qualified 2026-12-13 (E6700006):* table B (selected by LdrBkup `0x51005C == 2` or CP BOOTMODE bit 2) is the path
  after a ROM-monitor push, so an EXBL NOR boot with the stock bank (`0x51005C` = 2) is not a camera path [I]; table A
  (NOR cold boot) runs "SPI 1st", the slave side of the AP loader's GPIO REQ/ACK handshake. The a6700 CP is [I] pushed
  by the AP through the ROM monitor (Backup `0x4B0003` = 2 `MP_EMMC_CP_NONE`, E6700007); the AP SPI0 master is not modelled.
- `a6700-cp-exbl stage --skip-ddr-training` builds an eSRAM stage for `--preload 0xFE040000`;
  `A6700_CP_STAGE=exbl` makes `a6700_link_harness` use it instead of the fixture preloads.
- `ap-bootrom=FILE` (AP machine, [param]) maps a 48 KiB Mira ROM at `0xFFFF0000`; `tools/native/a6700-emmc`
  derives the eMMC key fingerprint from it and `crypt-emmc.ko` (no key bytes are printed).

### 3.5 Live camera reads (`a6700_jiritsu_dump`, E9201, E9324, E9566, E6700009)

Camera access needs an owner go-ahead per run and a battery power cycle before it (map hazard H27: one helper launch
per boot; cleanup is confirmed only by the next run's pre-upload check). Step-by-step guide:
[A6700_DUMPING_GUIDE.md](A6700_DUMPING_GUIDE.md).

| Flag | Effect |
|---|---|
| `--dry-run` | Print every Jiritsu exchange and shell job (run.sh, info, pre-checks, chunk reads, exec, stop) and exit; no USB, nothing written. `--output-dir`, `--loader` and `--pmca-source` are optional with it. |
| `--boot` | Read only the eMMC boot areas `nflashaB0`/`nflashaB1` (4 MiB each, not in `partinf.conf`) with read-only `dd`; fails closed unless `/proc/partitions`, sysfs size and the `/dev` node (252:126/127) match; writes `boot_precheck.txt`; excludes `--partitions`, `--max-chunks`, `--diagnose*`, `--state`. |
| `--boot-passes N` | With `--boot`: reads per area (1 to 3, default 2) into `<name>.bin`, `<name>.pass2.bin`, ...; disagreement exits 1. |
| `--exec CMD` | Extra read-only command in the same session (repeatable, max 32); only `busybox cat/ls/sha1sum/md5sum/dmesg/uname/id` of allowlisted `/proc` files, `/sys` and `/dev/nflashaB0|B1`, plus one bounded `dd if=/dev/nflashaB[01] ... 2>/dev/null \| busybox sha1sum` form (`validate_exec_command`); anything else is refused before USB. Output in `exec/NN.txt`. |
| `--macos-detach-msc` | macOS only: detach the mass-storage driver from `054C:0E76` interface 0 (libusb capture, re-enumerates the device). Needs root and no mounted camera volume; refused otherwise. |

**Wi-Fi diagnostic shell (plan PI-W).** Launches a small RAM-only daemon on the camera through the
same authenticated USB session, then talks to it over the camera's Wi-Fi LAN socket. Full documentation:
[A6700_DUMPING_GUIDE.md](A6700_DUMPING_GUIDE.md) section 7. No evidence record exists yet.

| Flag | Effect |
|---|---|
| `--wifi-shell-launch` | Uploads `a6700_wifi_shelld` (default `artifacts/a6700-wifi-shell/build/a6700_wifi_shelld`, built with `tools/native_camera/build_a6700_wifi_shelld.sh`; a ≤ 64 KiB AArch64 ELF) into a fresh `/tmp_wbshd/a6700-wshd-<32 hex>` tmpfs directory, verifies the camera-side SHA-1, and starts it. Needs `--confirm-wifi-shell`; mutually exclusive with `--partitions`, `--boot`, `--exec`, `--state`, `--diagnose*`. Reads no partition; the helper files are removed as usual. |
| `--wifi-shell-daemon PATH` / `--wifi-shell-port N` / `--wifi-shell-idle S` / `--wifi-shell-lifetime S` | Daemon binary; LAN port (default 4641); idle exit (default 900 s); hard lifetime (default 7200 s, range 300..86400). |
| `--wshd-host ADDR` | Client mode: connect to a running daemon and perform exactly one of `--wshd-status`, `--wshd-cmd LINE` (repeatable), `--wshd-input MODE`, `--wshd-watch INTERVAL COUNT MODE`, `--wshd-shutdown`. Auth is HMAC-SHA256 over the daemon's challenge with the token in `.secrets/camera_a6700_shell.env` (0600, git-ignored; created at first launch, never printed). |
| `--owner-override` | Client only: skip the host-side command guard (`wshd_guard` refuses `/dev/mem`, `nflasha23`, `dd` with `of=`, mount/umount, flash tools, power control, writes onto protected mounts, recursive rm outside the shell's own directory). The one-line ASCII hygiene check still applies. |

Client sessions append one JSON line per request to `<output-dir>/wshd_session.jsonl` (never the token).
The daemon is RAM-only under 200 KiB, removes its directory on idle/lifetime expiry or `--wshd-shutdown`, and a power
cycle wipes everything; `--wshd-input adc|front` **writes** `/proc/udm/input` (the client restores `table` before quitting).
Operational notes from 2026-12-13 (SOURCE ONLY, see `docs/A6700_DUMPING_GUIDE.md` 7.2, 7.3 and 7.5): the macOS launch needs `sudo`,
`--macos-detach-msc` and the camera volumes (`PMHOME`, `Untitled`) unmounted; the daemon keeps answering until the camera restarts;
a long `--wshd-cmd` line can reset the connection (use an `ftpget` script); busybox has no `find` applet; the PCIe address of CP DRAM
equals the CP address (no `+0x108000`); reading GPIO ports 9, 14, 15 and 16 raises SIGBUS.

`--boot` and `--exec`-only runs also record `uptime.start/end/monotonic` in `report.json` (non-monotonic exits 1).
libusb is found through `PRISM_LIBUSB`, then `libusb-package`, then the system search (Homebrew `libusb` on macOS).
First `--boot` run: `artifacts/dumps/a6700-live-2026-12-13-boot` from macOS (E6700009).

Sections 3.6 to 3.10 describe the ILCE-7M4-RE port streams of 2026-12-13. Their machine options come from the
`ilce7m4re/{spi,boot,webui}` branches; until the merge into the `emulators` checkout lands (integration pending on
2026-12-13) only builds of those worktrees accept them, and the web-UI tests need the merged `a6700_panel.py`.
*Update 2026-12-13 (sections 3.6 to 3.8):* merged into the emulators working tree (uncommitted then; committed as emulators `c8fc8df`, so any HEAD build accepts the options),
`ilce7m4re-audit-20261213/merge_report.md`: build `$A6700_QEMU_BUILD/merged/qemu-11.1.4/build/qemu-system-aarch64`
(sha256 `513cd932…95de2`, plugins `artifacts/a6700-boot/plugins/merged/`), all stream controls reproduced (mg-ctl
145,058,138; mg-fix 11,356,163,527; mg-cpctl; mg-wu; mg-spi2; mg-rom11; mg-xts2). Sections 3.9 and 3.10 (branches
`ilce7m4re/{mira,darwin}`): integration pending (MERGE2).
*Update 2026-12-13 (sections 3.9 and 3.10):* merged into the emulators working tree (uncommitted then; committed as emulators `c8fc8df`, so any HEAD build accepts the options), `ilce7m4re-audit-20261213/merge2_report.md`, build `254fe841…3ada` (plugins `artifacts/a6700-boot/plugins/merged2/`); runs m2-ctl 145,058,138; m2-rom11 = mg-rom11; m2-w-raw; m2-c-plain/m2-c-raw; m2-dw; m2-dw-raw (encrypted boot0 + SPAcc + Darwin reach Wake DDR).

### 3.6 AP<->CP SPI0 link harness (`a6700_spi0_link`, E6700003, opt-in)

The host plays the AP SPI0 master against a CP-only run. Machine options (CP): `cp-spi0-slave=on` (slave PL022 in
place of QEMU's `pl022`; needs `--loader-exec`), `cp-spi0-link=<chardev>`, `cp-spi0-req`/`cp-spi0-ack` (GPIO pins,
default 17.8 / 18.1). AP side (not used by any emulated guest yet): `spi0-link=<chardev>`, `spi0-req`/`spi0-ack`.
Snapshots are blocked while a link is attached.

Inputs and setup: the A7IV Cetus ROM (section 3.4), a NOR image from `a6700-cp-exbl nor` (section 3.4), the live
`artifacts/firmware/a6700-2.00-decrypted/cp-data-live/nor_ldr.img` (E6700007) and `artifacts/a6700-boot/cp-fw/loader_spi.bin`.
Socket paths must fit `sun_path` (104 bytes on macOS); keep them under `tmp/`.

```sh
S=$PWD/tmp/spi/s.sock
venv/bin/python -m tools.research.a6700_cp_run <rundir> --loader --loader-exec --cp-dma330 --rr-slice-ns 1000000 \
  --cp-ospi-flash <abs nor image> --cp-ospi-nor --cp-bootrom <abs Cetus ROM> \
  --qemu-arg=-chardev --qemu-arg=socket,id=spi0,path=$S,server=on,wait=off \
  --qemu-arg=-machine --qemu-arg=cp-spi0-slave=on,cp-spi0-link=spi0 --budget 400 &
venv/bin/python -m tools.research.a6700_spi0_link listen $S --seconds 120          # watch the loader's SPI programming
venv/bin/python -m tools.research.a6700_spi0_link monitor $S --boot status         # CP reset into the ROM monitor, STATUS
venv/bin/python -m tools.research.a6700_spi0_link monitor $S --boot spicom-boot <nor_ldr.img> <loader_spi.bin>
venv/bin/python -m tools.research.a6700_spi0_link handshake $S --cmd 1 --payload <file under artifacts/>
```

- `monitor` ops: `status`, `read ADDR LEN`, `write ADDR FILE`, `entry ADDR`, `hash ADDR FILE`, `spicom-boot` (the a6700
  updater sequence: CP reset, STATUS, DOWNLOAD `nor_ldr.img` at `0xFE040000`, DOWNLOAD the loader at `--entry`
  (default `0xFE049000`), ENTRY). `--boot` first sends the AP SCU frames `CP_RESET <- 0`, `CP_BOOTMODE <- 1`,
  `CP_RESET <- 1`.
- `handshake` (`loader_nor` table A `SPI 1st`) has no default payload: command 1's 0xC0 bytes hold AP runtime state [U];
  a payload file with the wrong length or non-zero always-zero fields is refused.
- Every command prints one JSON receipt line; exit 0 ok, 1 protocol failure or timeout, 2 usage/connection error.
- Current stop of the pushed path: fail-closed `UNMAPPED read 0xF13B8003` (the eFuse block, DGU), E6700003.

### 3.7 AP ROM boot and eMMC boot partitions (`a6700-ap-boot`, E6700004, opt-in)

Machine options (AP): `ap-rom-boot=on` (every CPU starts at RVBAR `0xFFFF0000`; needs `ap-bootrom=FILE`; refuses
`-kernel/-initrd/-dtb`), `emmc-boot-size=4194304` (QEMU eMMC layout boot0 | boot1 | user in one drive),
`emmc-rom-warm=on` (card parked in Standby with PARTITION_CONFIG `0x09`, so the ROM takes its warm read path; needs
both options above), `ap-bootmode=<word>` (SCU `+0xF10` reset word), `spacc-id=on` (SPAcc ID/CONFIG words [W]),
`usb-phy-cr=on` (USB3 PHY CR storage), `crypt-emmc-xts=on` (AES-XTS on the crypt window; needs `crypt-window-wait=on`).

Inputs and setup: build the tool with `cargo build --release` in `tools/native/a6700-ap-boot` (tests: `cargo test`).
The a6700 boot0/boot1 are the read-only capture `artifacts/dumps/a6700-live-2026-12-13-boot/` (E6700009); the Mira ROM
is the A7IV one in `artifacts/upstream/ilce-7m4-re-38edb6da/bootrom/` [W].

```sh
tools/native/a6700-emmc/target/release/a6700-emmc boot0 --mira <Mira ROM> --image <nflashaB0.bin> --out <esram.bin>
tools/native/a6700-ap-boot/target/release/a6700-ap-boot show <nflashaB0.bin>
tools/native/a6700-ap-boot/target/release/a6700-ap-boot plain-exbl --boot0 <nflashaB0.bin> --esram <esram.bin> --out <boot0-plain.bin>
tools/native/a6700-ap-boot/target/release/a6700-ap-boot compose --boot0 <boot0-plain.bin> --boot1 <nflashaB1.bin> \
  --user <user-area.bin> --out-dir <drive dir>        # writes <drive dir>/emmc.vmdk, prints the overlay command
qemu-img create -f qcow2 -b <drive dir>/emmc.vmdk -F vmdk <rundir>/emmc.qcow2
$QBIN -M sony-a6700,ap-rom-boot=on,ap-bootrom=<Mira ROM>,emmc-boot-size=4194304,emmc-rom-warm=on,spacc-id=on \
  -smp 4 -m 4G -display none -no-reboot -rtc base=2026-01-01T00:00:00,clock=vm \
  -drive if=sd,format=qcow2,file=<rundir>/emmc.qcow2 -icount shift=1,sleep=off -d unimp,guest_errors -D <rundir>/unimp.log
```

- `a6700_run` cannot launch this mode (it always passes `-kernel`/`-dtb`); the E6700004 runs used the scratch launcher
  `tmp/boot-stream/scripts/romrun.py` (bounded wall time, one HMP read after the window, SIGTERM).
- Always run through a fresh qcow2 overlay: the VMDK extents point at the live dump, which must never be written.
- `plain-exbl` output is a constructed fixture [A]. The raw boot0 stops in the ROM (SPAcc probe on the warm path, eMMC
  boot operation on the cold path); the plain boot0 reaches eMMC Loader Ver.00.76 and stops with -305 at
  `DwnCom:InitCom` (Darwin on AP SIO ch0 not modelled), E6700004.
- *Update 2026-12-13:* the raw boot0 now boots with `spacc-engine` (warm) or `emmc-boot-op` (cold), section 3.9
  (E6700010); with the Darwin peer of section 3.10 the loader passes `DwnCom:InitCom` and stops in "Wake DDR"
  (E6700011).

### 3.8 Per-run web UI and live keys (`a6700_webui_hook`, E6700008)

Every `a6700_run`, `a6700_cp_run` and `a6700_link_harness` run starts a loopback panel
(`emulators/qemu-a6700/tools/a6700_panel.py --run <rundir>`, found through `ALPHAPRISM_EMULATORS`) before QEMU and stops
it after `summary.json`. It tails only the files the runner writes, so the run stays observer-free; it is not an
evidence source.

- **Open the UI:** the runner prints `a6700-webui: http://127.0.0.1:<port>/ (run <rundir>)` on stderr; the same URL is in
  `<rundir>/webui.json` (`{url, pid, port}`). A co-sim serves both sides from `<harness-dir>/webui.json`.
- **Opt out:** `a6700_run --no-webui`, `a6700_cp_run --no-webui`, `a6700_link_harness --no-webui` (also for its AP/CP
  runners), or `A6700_WEBUI=0` in the environment.
- **Keep it after the run:** `A6700_WEBUI_LINGER=S` keeps the server S seconds after the run ends (default 0).
- **Camera control:** `a6700_run --webui-control` adds a unix-socket chardev and the opt-in machine property
  `ap-keys-live` (do not pass `ap-keys-live` in `--machine-opts`). Keys pressed in the UI go through the `ap-keys`
  parser at the next whole guest ms (at least 10 ms ahead); applied keys are written to `<rundir>/keys.live.jsonl`.
  It blocks snapshots and is refused together with `--no-webui`/`A6700_WEBUI=0`. Co-sim:
  `a6700_link_harness --ap-extra "--webui-control"`.

**Owner defaults (2026-12-13).** `a6700_run` turns the scanout tap (`--scanout`) and web-UI camera control
(`--webui-control`) on by default. They stay off in co-sim AP children (`--cp-link`) and in runs that save or load a snapshot (`--snapshot-on`,
`--snapshot-at`, `--load-snapshot`, `--require-snapshot`, `--from-rung`), when `--machine-opts` sets
`display-scanout`/`scanout-*`/`ap-keys-live`, and with `--no-scanout`, `--no-webui-control`, `--no-webui` or
`A6700_WEBUI=0`.

- **Replay:** turn the live keys into an `ap-keys` schedule and run it as a normal input:

```sh
python3 <emulators>/emulators/qemu-a6700/tools/a6700_panel.py --export-keys <rundir>/keys.live.jsonl \
  > artifacts/a6700-boot/keys/<name>.txt
venv/bin/python -m tools.research.a6700_run <new rundir> ... --machine-opts "<opts>,ap-keys=artifacts/a6700-boot/keys/<name>.txt"
```

  E6700008 (`wu-r1` live, `wu-r2` replay): identical gate log, draw log and stop.

### 3.9 ROM UART boot mode, SPAcc job engine, eMMC boot operation (E6700010, opt-in)

Machine options (AP, all default off; they extend section 3.7):

- `spacc-engine=on` [stand-in]: SPAcc DDT jobs of the ROM's boot0 decrypt as AES-256-XTS (key and tweak only from the
  guest-written context page; any other job shape refuses and stops the run; key fingerprints only). Needs `spacc-id=on`.
  With `emmc-rom-warm=on` the raw (encrypted) boot0 now boots on the warm path.
- `emmc-boot-op=on` [stand-in]: the ROM's cold path, CMD0 `0xFFFFFFFA` streams the boot partition selected by
  EXT_CSD[179] through the SDHCI SDMA. Needs `ap-rom-boot` and `emmc-boot-size`; excludes `emmc-rom-warm`.
- `emmc-rom-sleep=on` [stand-in]: with `emmc-rom-warm`, the card goes into real Sleep (CMD5) instead of Standby.
- `ap-uart-boot=<chardev id>` [harness]: the mask ROM's UART boot line (SCU BOOTMODE bit 0), speaking the upstream
  RP2040 bridge protocol, so upstream `push_payload.py` runs unchanged against a `-chardev pty`. Needs `ap-rom-boot`
  and `ap-bootmode=0x18` (bits 3 and 4 set, bit 0 clear).
- Also new: `spi0-link` with `scu-decode=off` is refused at init.

`emmc-boot-op` and `emmc-rom-sleep` need the core patch `emulators/qemu-a6700/patch_sd_boot_op.py` (run by
`install_machine.sh` on 11.1 trees; card/SDHCI properties `a6700-boot-op`, `a6700-sleep-fix`, default false). With it the
F-060 check reports 8 differing core files instead of 6, and the build's core identity differs from earlier builds.

Push venv (pyserial 3.5, tqdm 4.67.1), kept in the workspace:

```sh
python3 -m venv artifacts/toolchains/push-venv
artifacts/toolchains/push-venv/bin/pip install pyserial==3.5 tqdm==4.67.1
```

ROM runs use `tmp/boot-stream/scripts/romrun.py` as in section 3.7, for example (raw drive, warm path, SPAcc):

```sh
venv/bin/python -I tmp/boot-stream/scripts/romrun.py $QBIN <rundir> <boot-inputs>/drive-a6700-raw/emmc.vmdk \
  "ap-rom-boot=on,emmc-rom-warm=on,ap-bootrom=<Mira ROM>,emmc-boot-size=4194304,spacc-id=on,spacc-engine=on,log-level=full" 120 4
# cold path: replace emmc-rom-warm=on with emmc-boot-op=on
```

UART boot (scratch launcher `tmp/mira/scripts/ubrun.py`: QEMU with `-chardev pty,id=ub0`, HMP `info chardev` for the pty
name, then `push_payload.py` from the push venv, then one HMP read and SIGTERM):

```sh
venv/bin/python -I tmp/mira/scripts/ubrun.py $QBIN <rundir> <boot-inputs>/drive-a6700-plain/emmc.vmdk <fastboot.bin> \
  artifacts/toolchains/push-venv/bin/python \
  "ap-rom-boot=on,ap-bootrom=<Mira ROM>,ap-bootmode=0x18,ap-uart-boot=ub0,emmc-boot-size=4194304,log-level=full" 20
# the push it runs: push-venv/bin/python -I push_payload.py -p /dev/ttysNNN -u 0x2CF25621 --no-forward <fastboot.bin>
```

- `fastboot.bin` is the upstream `payloads/fastboot`, built on macOS with Homebrew clang + rust-lld at `-Os` (plan_mira
  steps F2/F3; `-O2` overflows ESRAM). A trailing `fb` argument adds `dwc3-gadget=on` and the DWC3 host socket
  `<rundir>/usb.sock` (`tmp/mira/scripts/fb_mon.py <socket>` talks to it); that session got no reply (E6700010).
- One 526-byte record takes about 3.6 s wall on the E6700010 host; pyserial's 5 s read timeout leaves little margin on
  slower hosts. Record start times are host-scheduled; bit timing inside a record is virtual time.

### 3.10 AP<->Darwin SIO link and the Darwin machine (E6700011, opt-in)

Two QEMU processes: the Darwin sub-MCU runs the unmodified `darwin_core.bin` on its own machine
`sony-a6700-darwin` (Cortex-M3), and the AP links to it over a socket chardev. Options:

| Option | Machine | Group | Effect |
|---|---|---|---|
| `darwin-link=<chardev id>` | `sony-a6700` | harness | creates the AP SIO ch0 model `a6700-sio` at `0xF1005000` (SPI 0xE5) as link master; unset = the catch-all as before |
| `darwin-image=<file>` | `sony-a6700-darwin` | param | `darwin_core.bin` (required) |
| `darwin-link=<chardev id>` | `sony-a6700-darwin` | harness | slave end of the link (socket server); empty = Darwin alone |
| `board-power-on=on\|off` | `sony-a6700-darwin` | model | physical board inputs of the last real boot (plan T.1): power switch ON, battery/adapter ADC, pin levels; default on; `off` = the values before T.1 (P5B high, battery 0x800, ladder 0xE00) |
| `darwin-adc=U.C:V/...` | `sony-a6700-darwin` | param | ADC inputs [A], overriding the board inputs per channel; a conversion without a value refuses |
| `darwin-pins=PXY:L/...` | `sony-a6700-darwin` | param | input pin levels, overriding the board inputs per pin (P5B:1 = XPWR_OFF high [I]) |
| `darwin-mfs-fm3=on\|off` | `sony-a6700-darwin` | model | MFS5 CSIO slave per FM3 CM (plan X.1: UPCL, REC/ORE, FIFO2 overrun, FRIIE idle detection); default on; `off` = the pre-X.1 slave with the ORE lock; plan Y.2: `off` (or `sio-xfer-time=off`) applies each SIO frame in one step at its stamp instead of character by character |
| `darwin-exti-fm3=on\|off` | `sony-a6700-darwin` | model | EXTI per FM3 MP ch.8 with the EPFR pin routing and the IRQ batch block (plan X.2); default on; `off` = EXTI registers stored only |
| `base-timer=on\|off` | `sony-a6700-darwin` | model | Darwin Base Timer block 0x40025000 (plan AQ, E6700050): 14 channels, reload-timer, PPG and PWM modes, NVIC lines 28..31, 39, 40, 46; default on; `off` = the stored block (pre-AQ) |
| `board-pin=PXY=L/...` | `sony-a6700-darwin` | harness | runtime pad levels at run time (plan X.2.3, e.g. `P2A=1` = power switch released [I]); the EXTI sees them through the routing |
| `darwin-battery-sim=on\|off` | `sony-a6700-darwin` | stand-in | simulated power pack on MFS2, not an NP-FZ100, without authentication support; the firmware does not certify it and asks the user (section 3.11); default on; `off` = no pack |

Board inputs (plan T.1, default on; the machine's defaults, the launcher passes none): pins P2A 0 (power switch ON [I]),
P2B 1, P30 1, P33 0, P32 1, P3F 1, P3D 1, P3E 0, P62 1, P0D 1 (power-source wait enable [I]), P63 1 (no AC adapter [I]),
P59 1, P5D 0, P5B 1; ADC unit 0 ch 0 (battery) 0xB00 [A], unit 0 ch 1 (adapter) 0x000 [A], unit 0 ch 2/3 0x800 [A],
unit 1 ch 4 (power-switch ladder) 0xE00 [A]. Levels are backup-derived [O]; pin meanings other than P2A/P63/P0D are [U].
Open items: [X1-darwin.md](a6700-cp/models/X1-darwin.md).

Run values of E6700011 before T.1 (`board-power-on=off`) [A]: `darwin-adc=0.0:0x800/0.1:0x800/0.2:0x800/0.3:0x800/1.4:0xE00,darwin-pins=P5B:1` (`/`
separates entries because `-M` splits on `,`). `darwin_core.bin` is the `firmware.tar` member `0640_darwin/`, copy in
`artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/docs-work/0640_darwin/` (sha256 `e4b4b5f1…ad27`).
Start Darwin first; the AP connects as client:

```sh
D=artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/docs-work/0640_darwin/darwin_core.bin
$QBIN -M sony-a6700-darwin,darwin-image=$D,darwin-link=dw \
  -icount shift=5,sleep=off -display none -nodefaults -no-reboot -chardev socket,id=dw,path=$RUN/dw.sock,server=on,wait=off &
$QBIN -M sony-a6700,ap-rom-boot=on,emmc-rom-warm=on,ap-bootrom=<Mira ROM>,emmc-boot-size=4194304,spacc-id=on,log-level=full,darwin-link=dw \
  -chardev socket,id=dw,path=$RUN/dw.sock ...   # rest as section 3.7
```

Scratch launcher (both processes, bounded wall, one HMP read per side, SIGTERM):

```sh
venv/bin/python -I tmp/darwin-stream/scripts/dwrun.py darwin $QBIN <rundir> "darwin-image=$D,<run values>" 120
venv/bin/python -I tmp/darwin-stream/scripts/dwrun.py pair $QBIN <rundir> "darwin-image=$D,<run values>" 180 \
  <boot-inputs>/drive-a6700-plain/emmc.vmdk "ap-rom-boot=on,emmc-rom-warm=on,ap-bootrom=<Mira ROM>,emmc-boot-size=4194304,spacc-id=on,log-level=full" 4
```

- Darwin alone arms its SIO slave once (`armed #1` at icount 64807) and waits; any unmodelled access is a REFUSE line and
  stops that run, and the AP then sees a closed link (BUSY stays set).
- The AP START write blocks with AP time frozen until Darwin answers, so the AP side stays instruction-deterministic; Darwin
  runs free, so its frame counter bytes depend on host timing.
- A paired ROM boot polls the DDR PHY millions of times: a 180 s window writes about 3 GB of `unimp.log`; gzip it after
  the run. Current stop: "Wake DDR", `0xF105E400`/`0xF105F400` (E6700011).

### 3.11 ROM-only power-on (`a6700 power-on`, E6700020-E6700059)

The power-on launcher boots the simulator the way the camera boots: zero flags is the ROM path, nothing preloaded:

```sh
venv/bin/python -m tools.research.a6700 power-on                       # run dir artifacts/a6700-runs/p-<time>
venv/bin/python -m tools.research.a6700 power-on --run-dir <fresh dir> --budget 3 --set ap:<option>=off
```

`--budget` is AP guest seconds before the stop (default 120; the milestone used 3), `--max-wall` the host backstop in
seconds (default 1800), `--set {ap,cp,dw}:OPT=VAL` one machine option (repeatable; the `=off` control). The order is
`darwin->ap+cp`: Darwin runs alone until its power word `0x200026D4` reaches 1 (Seton, [A] stand-in for the supply enable);
AP and CP then start at Darwin's nominal gate boundary. The start line ends with `order=darwin->ap+cp`, and
`summary.json` `power_on.order` repeats it.

Scripted keys: `--keys FILE` with one `<AP guest ms> <key> press|release` or `<AP guest ms> <key> tap <hold_ms>` per line
(`#` comments; key names as on the web panel, listed in `--help`). Events are applied at lockstep boundaries, the answers
go to `<run>/keys.script.jsonl`, and the web panel (any number of `keys.sock` clients) works beside the script. Panel
pictures are written only with the web UI on (the default). Routes: control wheel (incl. DISP = `up`) and C1 are AP
ADC/GPIO inputs as on the camera (E6700017); MENU and PLAY are Darwin pins; `shutter-half` and `af-on` drive the shared
Darwin pin and their own CP pin together ([I]); Fn, MOVIE, C2, C3, S2, eye, mode dial, lever and hinge are CP pins or
ADC codes.

**Start the simulator.** From the repository root, with the current emulators build:

```sh
python -m tools.research.a6700 power-on                                   # web panel on; URL on stderr and in <run>/webui.json
python -m tools.research.a6700_sd_fixture --out <card.img>                # synthetic card, once
python -m tools.research.a6700 power-on --sd-card <card.img>              # card in the slot
python -m tools.research.a6700 power-on --keys <keys.txt> --budget 30     # scripted keys
python -m tools.research.a6700 power-on --storage-from <earlier run>      # keep the internal storage
python -m tools.research.a6700 power-on --boot real                       # no checkpoint; needed for claims about the boot
python -m tools.research.a6700 power-on --scene webcam                    # macOS: the webcam is the sensor scene (ROM boot)
```

**Start-up questions.** The launcher presses no key; answer them on the web panel or with a key script. Since emulators
d907b36 (Darwin reads its I2C parts correctly) the battery question is on the panel from about 2.3 s, over the
video-format (NTSC) notice: "operation and safety of this battery cannot be guaranteed, continue?" (shown in the camera's
language). The simulated pack (`darwin-battery-sim`, default on) is not an NP-FZ100 and the camera does not certify it.
Cancel (Abbrechen) is preselected and switches the camera off, so ENTER alone powers off: UP selects OK, then ENTER.

```
# <AP guest ms> <key> tap <hold_ms>: the standard start keys
3000 up tap 100
4000 enter tap 100
```

The shooting screen is up by about 4.1 s (run po-17, 2026-12-24). The older script (ENTER at 5.0 s, then UP, ENTER)
switches the camera off on such a binary.

After OK the shooting screen and menu respond (one 22 s run); the screen shows a battery icon (no percentage, reason unknown).
With `--set dw:darwin-battery-sim=off` no pack answers and the camera blocks with "Inkompatible Batterie".

**Power switch and storage.** `<ms> power off` / `<ms> power on` in a key script (or the same line on `keys.sock`) sets
the switch (Darwin P2A; default on); the web panel's ON/OFF ring sends the same. The run ends with `stop.reason`
"powered-off" when Darwin cuts the supply (rail pin P68), about 4.8 s of guest time after the switch: from the shooting
screen (run po-16), the menu (po-17) and with the play key's "no memory card" message on the panel (po-18). Answer the
battery question before switching off. A second start with `--storage-from` such a run kept a changed shutter speed
(po-17, po-18). The AP's XPWR_OFF line is
wired: the AP clears GPIO 18.6 (kernel `pm.poff=18,6`) at the end of its suspend path, and the level reaches Darwin P5B
over the SIO link (link version 5). The CP's XPOWEROFF (P1.3) reaches the AP's C2M_OFF input (`cp-off-net`, default on). `--storage-from RUN` continues on the internal storage of an earlier
run: the new overlay is backed by `RUN/emmc.qcow2`, RUN is only read and must be kept (an eMMC input override is
refused with it). The battery question is asked again on the second start.

Dials and touch (CP option `cp-input`, default on, `=off`): `<ms> dial-front +1`, `<ms> dial-rear -1`, `<ms> wheel -2`
(detents, one every 40 ms; positive = clockwise [A]) and `<ms> touch X Y tap|press|move|release [hold_ms]` in 720x480
panel coordinates; the panel's buttons and picture clicks use the same socket. Rear dial and control wheel step as on the
camera. One front-dial detent is one count of the FG ring (21 per revolution), sends the camera's value 1028 and moves
the exposure time one step (emulators 59bbdd4 or later). Hinge changes reach the AP as keys 0x71C3/0x71BC/0x71C5 and
reverse or blank the panel (E6700055). The first touch is read since the model pulses INT after the driver releases the panel's
reset (P11.13; emulators 282d668 or later); what a tap on the shooting screen should change is [U]. S2 reaches the AP as key
0xA7 inside S1; with a card the capture sequence runs to the raw frame
(E6700058) and ends in the camera error screen (E6700062). `<ms> eye press|release` answers the eye proximity
sensor (i2c0 0x38) as well as its interrupt pin, and the panel switches to the viewfinder layout.

Boundary channel and run speed (E6700043): `--boundary-channel ctl` (default) drives the lockstep over each machine's
`timebase-ctl` channel (emulators `hw/arm/a6700-tbctl.h`): the launcher listens on `<run>/ctl.sock`, sets
`timebase-ctl=connect:<run>/ctl.sock` on every machine over QMP while they are paused, and then sends the boundary
sample, the epoch/vclock/state read, `spi0-apply`, the quantum set and `cont` on that socket; each request runs the
function the QMP command runs, so the guest sees the same sequence. QMP keeps setup, the stop collection and `quit`.
`--boundary-channel qmp` is the `=off` control (everything over QMP); a binary without the property falls back to QMP
and says so, any other channel failure refuses the run. The stderr line `a6700 power-on: boundary channel ctl|qmp` and
`summary.json` `boundary_channel` (`mode`, `socket` or `reason`) record it. Receipts: `sp-q45` (qmp) and `sp-c45` (ctl)
are identical in every deterministic field, log and dump; the 0.46 s ROM power-on takes about 25 s instead of 255 s.
The AP's `-d unimp` log keeps the first 64 `pl330-reg: exec` lines per (pc, opcode) and ends with
`a6700-log: summary site=pl330-exec total=N shown=M suppressed=K` in `ap.log`; `--set ap:log-level=full` writes every
exec line (a full run then writes about 8.5 M lines and 320 MB again). 

Boot checkpoint (`--boot auto|resume|real`, `tools/research/a6700_boot_ckpt.py`, emulators `hw/arm/a6700-ckpt.c`): with `auto`
(default) a real power-on whose budget passes 6.0 s of AP guest time stores its state there once (about 2 s, 1.2 GB on
disk, `artifacts/a6700-boot-ckpt/<key>/`, git-ignored: it holds guest RAM and must never be committed; the twelve last used
stay, `A6700_BOOT_CKPT_DIR` moves it). A later power-on with the same key continues from it and is at the shooting screen
in a few seconds. It is the simulator's own ROM boot, not another way of booting: icounts, registers, logs and pictures
after it are those of the uninterrupted run, and the run directory starts with the stored boot's logs, pictures, and
eMMC and card overlays.
- Which way was used is on stderr at the start, on stdout at the end (`boot: REAL ...` with the reason, or
  `boot: RESUMED from checkpoint KEY at guest T s`) and in `summary.json` `boot`.
- Key: SHA-256 of the binary, the three argv without the run directory (so every `--set` and default), the content of every
  file an option names (a patched ROM edited in place is another key), the input hashes, the content of the `--sd-card`
  image and of every file behind `--storage-from` (hashed once per path, size, mtime and inode), the key script up to 6.0 s, the
  boundary channel, the launcher sources and the host. Any difference is another key, so a real boot. The machines check once
  more: a fresh process must equal the stored boot after machine init word by word. If not, or if a file of the checkpoint is
  missing or cannot be copied, the launcher deletes the checkpoint, says so, boots from ROM and stores a new one.
- Storing a checkpoint also removes the `.tmp-*` and `.del-*` directories that killed runs left beside the checkpoints.
- `--window-trace` also continues from a checkpoint and records only what follows; the start says so (`the trace starts at
  guest time T`) and `summary.json` has it in `window_trace.from_ap_ns` (0: from power-on). `--boot real` records the boot
  too. A trace with a time window that begins before 6.0 s (`insn_from_ns=`, `insn_to_ns=`) boots for real by itself. A traced
  boot stores no checkpoint: with a new binary, make one run without the trace first.
- Card and storage: a run writes only its own overlays (copies of the stored ones); the card image, the earlier run and the
  checkpoint are only read.
- Always real: `--boot real` and a budget under 6 s. Nothing is stored when a
  key came from the web UI before 6.0 s. macOS hosts only; elsewhere the machine refuses and the boot is real.
- To reach the shooting screen the key script must answer the first dialog, with the standard start keys above; without them
  the checkpoint holds that dialog.
- A change of the boot itself needs no option: another binary or option is another key. A claim about the boot needs a
  real one (`--boot real`).

Window trace (plan PO.0, opt-in; off unless given, and the argv is then unchanged): `--window-trace ARGS` loads the
log-only `libwindow_trace` plugin on all three machines with the plugin arguments ARGS (`-plugin <lib>,ARGS` appended to
each argv); `--window-trace-{ap,cp,dw} ARGS` gives one machine its own ARGS and replaces `--window-trace` for it; the
launcher adds `side=ap`, `side=cp` or `side=darwin` per machine unless ARGS names a `side=`. The library is `--window-trace-lib PATH`,
else the file `python -m tools.research.a6700_trace setup` builds (`A6700_TRACE_PLUGIN` overrides it). Each machine writes
`<run>/window-trace/<machine>/` unless its ARGS has `out=` (then that path is used; two machines may not share one).
`summary.json` `window_trace` records the library, its SHA-256 and the `-plugin` value per machine.
The recorded window is analysed with `tools/native/a6700-poll-oracle/target/release/a6700-poll-oracle explain <run>/<machine>/ [--pc STALL_PC] [--json OUT]`
(build: `cargo build --release` in that crate; details in its README).

ROM-path options (all default on, `=off` restores the earlier behaviour; the machine is `sony-a6700` unless noted):

| Option | Machine | Group (manifest) | Effect |
| --- | --- | --- | --- |
| `pcie-phy-sram-ready` | `sony-a6700` | stand-in | PHY `+0x200AC` bit 2 (SRAM init done) from SCU DATA `0x310`; `=off` spins the loader at step 6 (E6700021) |
| `pcie-ob-aperture` | `sony-a6700` | model | outbound window `0xD8000000..0xDFFFFFFF` follows the enabled iATU regions; needs `pcie-ep` and `pcie-iatu-unrolled` (E6700021) |
| `ap-dram-lo-alias` | `sony-a6700` | model | CPU-only low alias of DRAM for the cores; the DMA and SPACC views unchanged; `=off` aborts cores 1-3 at `0x800B0` (E6700024) |
| `darwin-mfs3-i2c` | `sony-a6700-darwin` | model | Darwin MFS3 I2C master (the Darwin power-on code drives it) (E6700023) |
| `darwin-i2c-0x6b` | `sony-a6700-darwin` | stand-in [A] | 0x6B device ACKs writes; `=off` NACKs like an absent device (E6700023) |
| `gpio-rom-reset` | `sony-a6700` | model | ROM-path GPIO: pad input levels keep the observed level only for pins that were inputs live, the six [A] pads and P18.8 (`[I]`) read 0; the loader-programmed DIR/INEN/func/out start at reset; `=off` keeps the seeded state, under which the loader skips the CP push (E6700027) |
| `spi0-boundary-apply` | `sony-a6700` and `sony-a6700-cp` (must match) | model | SPI0 words leave only at the paused timebase boundaries and the launcher's `spi0-apply` step; `=off` restores on-arrival delivery (E6700028) |
| `pcie-prsnt-net` | `sony-a6700` and `sony-a6700-cp` | model [A] | PRSNT board net (plan R.1, non-inverted with a board pull-down): the CP's P0.21 net is its WDATA level while DIR is set and 0 otherwise (not the idle-1 drive line); it reaches the AP's P17.7 without an inverter, so the AP reads 0 until the CP drives P0.21 high after its Init-Dev success; needs `spi0-boundary-apply`; `=off` keeps today's pad input (plan Q.1, net contract R.1) |
| `cp-pcie-b-alias` | `sony-a6700-cp` | model [I] | CP RAM below 4 GiB aliased at `0xB_0000_0000` + base (lowest priority; MMIO stays unmapped [U]); `=off` keeps the external abort (plan Q.2) |
| `pcie-mem-link` | `sony-a6700` and `sony-a6700-cp` (must match) | model | AP->CP PCIe memory link on the SPI0 chardev (MEM_WR, MEM_RD, MEM_RD_RESP); needs `pcie-ob-aperture` on the AP and `cp-pcie-b-alias` on the CP; `=off` keeps MEM accesses unsupported requests (plan Q.3) |
| `pciedma-dw` | `sony-a6700` (needs `pcie-ep` and `pciedma`) | model | DW eDMA v0 register model of the AP PCIe eDMA: 8 write and 8 read channels, single-block (LLE=0) and linked-list (LLE=1) dispatch, back-pressure while the posted-store queue is full; the GPL slot commands are unchanged; `=off` gives the old model, where 0x008 reads 0 (E6700037) |
| `pcie-mem-cp-map` | `sony-a6700` (needs `pcie-mem-link`) | model | identity CP map on the MEM route: bus 0x8_ goes to CP PA = bus & 0xFFFFFFFF, as 0xB_ already does; `=off` keeps the 0xB-only route (E6700037) |
| `cp-gpioint` | `sony-a6700-cp` | model | FUSB GPIO-interrupt block at 0xF1030000 (GPIO port 19; no interrupt output modelled); `=off` leaves the page unmapped, as before (E6700037) |
| `sio-boundary-apply` | `sony-a6700` and `sony-a6700-darwin` (must match) | model | AP<->Darwin SIO link stamped (plan U.1): the START sends `{seq, u64 guest ns, u32 T ns, n bytes}` (HELLO version 3, plan Y.1: T is the frame duration, 0 = one frame); Darwin answers from its paused TX FIFO without popping, keeps the answer with the seq, and applies the frame at its stamp plus `sio-vclock-offset-ns` (a mismatch between answer and applied bytes stops the run as `sio-stale-answer`); both ends cut their stop 250 us after each frame (plan U.1.2); needs `darwin-link` and `timebase-quantum-ns`; `=off` keeps the on-arrival exchange (HELLO version 1; the peers must agree) |
| `sio-xfer-time` | `sony-a6700` | model | plan Y.1: the AP's START holds BUSY (bit 29) for T = 8 * n * 2 * (div + 1) / 47 MHz (div = +0x14 bits 31:24; a zero +0x14 word takes the 100 us fallback, logged once), then sets the done latch and the IRQ; the answer is still taken at the START; T travels in the stamped XFER and Darwin applies the frame per character (plan Y.2); a write during the frame stops the VM (`sio-abort-mid-frame`); a frame with T at or past the 250 us cut stops the run (`sio-frame-past-cut`); needs `darwin-link` and `sio-boundary-apply`; `=off`: T = 0, BUSY clears at the START (plan U behaviour) |
| `sio-vclock-offset-ns` | `sony-a6700-darwin` | harness | Darwin's virtual clock minus the AP's at the same instant; the launcher sets it while Darwin is paused, from the phase-1 gate (`darwin_ns_at_ap_power_on`, 112000000 ns on the power-on run); needed before the first stamped XFER, never inferred (plan U.2) |
| `ddrc-cmd` | `sony-a6700` (AP DDRC only) | model [O]/[I]/[A] | command-driven DDRC (plan R.2, R2): a WRMODE EXEC (`+0x2C4` bit 25) completes after T_MRW = 10 ns of virtual time [O LPDDR4 tMRW] and then sets INTSTAT `+0x44C` bit 26 until INTACK `+0x454` (write-1-to-clear); LPCMD `+0x248` ENTER with SREF (command 0x31 with MCKG, [O] regs-ddrc.h) sets both CS of the channel to SREF and latches INTSTAT bit 5 at once until INTACK (bit 5 cleared by write-1); LPSTATE_CS0/CS1 (`+0x270` bits 30:24, `+0x274` bits 6:0) are read-only: 0 before START, IDLE 0x40 after START [I], SREF 0x44 after ENTER+SREF [A; real value [U]]; other LP commands (EXIT, DPD, unknown) are logged once and leave the state (not modelled); the AP PHY `+0x050` write that only clears bit 4 does not re-run the trigger rule (plan R2.2); register names from the GPL `regs-ddrc.h` [O]; replaces the forced INTSTAT bits 26 and 5; saved in the top-level `a6700-ddrc-cmd` section (version 2, minimum 1) only when non-reset; `=off` keeps the forced bits, plain storage and the PHY trigger rule (plan R.2, R2); plan W.1: INTACK bit 4 is write-1-to-clear of the group-C latch (DDRC `+0x44C` bit 4; the AP training path acks with 0x10 after each poll) and PHY `+0x9F0` bit 4 (sticky, set by a write of 1 to `+0x054` bit 0) and bit 5 (1 while `+0x050[29:28]` = 3) [I]; the SREF tail rule is per PHY (E6700035) |
| `cp-ddrc-cmd` | `sony-a6700-cp` (CP DDRC and PHY) | model [O]/[I]/[A] | plan W.1: the same DDRC command model as the AP `ddrc-cmd` (WRMODE completion after T_MRW, INTACK, LPCMD ENTER+SREF, LPSTATE, INTACK bit 4 ack) on the CP DDRC `0xF105A000`, its PHY `+0x9F0` status and the SREF tail rule; the CP state is saved as its own blob `a6700-cp-ddrc-cmd` only when on; needs `cp-ddr-phy=on` (a defaulted option is inert with one log line, an explicit `=on` refuses); `=off` keeps the DDRC as plain storage with the latches (E6700035, model A19 and C33) |
| `cp-tlb-retention` | `sony-a6700-cp` | model [A] | CP cores keep each stage-1 translation made with the MMU on until a TLBI covers it (per regime, VA and ASID; IS and OS variants reach every CP core; a vCPU reset clears them); SCTLR/TTBR/TCR writes do not remove them; not evicted [A]; the first use of an entry logs its divergence from the current tables; AArch32 walks are not retained; `=off` restores QEMU's TLB behaviour (plan V, `patch_cp_tlb_retention.py`) |

The default-on tests (`tests/test_a6700_default_on.py`) classify the AP options of this table (`gpio-rom-reset` and
`spi0-boundary-apply` included); the Darwin options are not in that test (it reads the AP and CP sources only).

Summary fields the launcher writes (names as in `tools/research/a6700.py`):

- `timebase`: `drift_policy` (`adaptive`, or `fixed-fallback` with `drift_note` when a binary has no SPI0/SIO counters),
  `q_min_ns` (1 ms), `q_max_ns` (20 ms, below the CP's 33.3 ms tick), `quantum_ns` and `quantum_ns_at_stop`, `epochs_by_quantum_ns` (keys are the
  quantum in ns as strings), `lockstep_members` (`dw`, `cp`, `ap`),
  `frame_counts_at_stop` (per member `{"spi0": {"tx", "rx"}, "sio": {"tx", "rx"}}`), `boundaries`, `max_skew_ns`, `epoch`.
  The counters are frame counts: `spi0` is the AP-CP link, `sio` the AP-Darwin link (E6700022).
- SPI0 boundary apply (plan P): the AP and CP machines carry the default-on option `spi0-boundary-apply`
  (`=off` restores on-arrival delivery). With it on, SPI0 words leave only at the boundary stop and at the end of the
  launcher's `spi0-apply` step, and every boundary drains the link before the quantum is set: the launcher writes
  `spi0-apply` to each end with queued frames until the counters agree (`tx == peer rx + peer queued`, no queue left),
  with a host-time limit of 10 s. The AP and CP boundary samples then carry `queued` and `pending` in their `spi0` pair.
  The option must be the same on `ap` and `cp` (a mismatch is refused before the run). A binary without `queued` keeps
  today's behaviour; the first boundary prints `a6700 power-on: spi0 policy ...` (the start line is printed before any
  boundary, so it cannot carry the policy). `timebase` adds `spi0_policy` (`boundary-apply` or `on-arrival`), `q_spi_ns`
  (1000 ns for the epoch after a boundary at which SPI0 counters moved; SIO traffic gives 1 ms; a quiet stretch doubles
  from the current quantum up to 20 ms), `apply_iterations_total` and `apply_iterations_max_per_boundary` (passes that wrote an `spi0-apply`), and
  `drain_host_s_max` (the slowest boundary's drain, host seconds). `delivery` is `boundary-apply (SPI0), stamped
  boundary-apply (SIO)` when the SIO policy is `boundary-apply` (plan U), else `boundary-apply (SPI0), on-arrival (SIO)`. The run ends with a `wall:` line (host seconds, boundaries, `spi0_policy`,
  `apply_iterations_total`); the same host seconds are `wall_host_s` at the top level of `summary.json`.
- Staggered epochs (plan Q.4, AP<->CP PCIe memory link; trigger plan R.1): from the first boundary at which the CP's boundary
  JSON reports `"prsnt": 1` (CP drives P0.21 high: endpoint ready; `0` while pulled down), and only when both ends carry the
  `pcie_mem` counters, every epoch runs in this order:
  (a) the AP runs to the boundary, each of its SIO cut stops followed by Darwin to the same stop (plan U.2), then Darwin
  runs to the boundary; (b) the AP's posted writes drain at the CP (the
  AP's `wr_tx` equals the CP's `wr_rx`; host-time limit 10 s, stop reason `link-drain-timeout`); (c) the CP continues and
  is waited for; (d) the SPI0 apply and the quantum decision as above. The AP's MEM loads are answered by the paused CP
  during (a). Before the switch the AP and CP run together and Darwin follows the AP to the boundary (plan U.2: Darwin
  never runs while the AP runs), and a binary without `prsnt` or `pcie_mem` (or with
  `pcie-mem-link=off`) never staggers. The switch prints `a6700 power-on: staggered epochs from boundary N` on stderr.
  `timebase` adds `stagger` (`from_epoch`: the AP's epoch at the switch; `epochs`: staggered epochs since then; both
  `null` and `0` when the run stayed parallel) and `pcie_mem`: `prsnt` and `mem_window` at the stop, the `ap` counters
  (`wr_tx`, `rd`), the `cp` counters (`wr_rx`, `wr_applied`, `wr_pending`, `rd`) and `drain_host_s_max`. The wall line is
  unchanged.
- Stamped SIO link (plan U, `sio-boundary-apply` on the AP and Darwin; `sio_policy` `boundary-apply` when both boundary
  samples carry `queued` and `applied` in their `sio` pair): the launcher sets Darwin's `sio-vclock-offset-ns` to the
  phase-1 offset while Darwin is paused, then every epoch runs the AP first; each AP SIO cut stop (one per frame, 250 us
  after its stamp) is followed by a pre-drain (every AP XFER received by Darwin: `ap.tx == dw.rx`, host-time limit 10 s,
  `link-drain-timeout`), Darwin's run to that stop, a post-drain (`dw.due == 0`: no frame event due before Darwin's clock is unfired) and a check that the epochs and clocks
  agree within the icount grain (`skew`). Darwin never runs while the AP runs. At the full boundary the SIO queue is
  drained again. The quantum: SPI0 traffic gives `Q_SPI_NS`; SIO traffic within 5 ms of guest time gives `Q_SIO_NS`
  (250 us, fixed, no doubling); otherwise the quantum doubles up to 20 ms. `timebase.sio` carries `policy`, `cut_ns`,
  `recent_ns`, `cut_stops`, `counters_at_stop`, `drain_host_s_max`, `stale_answer_stops` (expected 0) and `invariant`
  (the epoch holds one frame; a boundary falls between Darwin's re-arm and the next frame; a violation is
  `sio-stale-answer`). Darwin's own fail-stops are named in `dw.log` (`REFUSE sio-stale-answer`,
  `sio-pending-at-answer`, `sio-unstaggered`, `sio-offset-unset`) and end the run with that `stop.reason`. The option must
  be the same on `ap` and `dw` (refused before the run). Plan Y: a frame is applied in its character events (`dw.queued` stays 1 until the last one; the drains test `dw.due`, the events due before Darwin's clock, so a frame in flight across a full boundary passes the boundary drain and keeps its later stamps; `due` is in the boundary JSON `sio` pair); AP BUSY lasts T (about 174 us for a 128-byte frame with div 3), inside the epoch because T is below the 250 us cut. With `sio-boundary-apply=off` there are no cut stops and no
  `sio_policy` `boundary-apply`: the epoch order (Darwin after the AP) is unchanged, the quantum is the plan P policy
  (SIO traffic gives 1 ms, a quiet stretch doubles), and the answer is delivered on arrival (plan U `=off` control).
- `power_on`: `order`, `gate` (`darwin power state 0x200026D4 >= 1 (Seton) [A]`), `darwin_ns_at_ap_power_on`,
  `darwin_epochs_phase1`, `gate_window_ns` (`[T_d - Q_PRE, T_d]`), `quantum_ns`, `power_gate` (`{state, seton}`),
  `darwin_vclock_ns`, `mfs5_first_enable` (the Darwin line at the first MFS5 slave enable) and `i2c_lines` (the 0x6B and
  addressed-device lines of `dw.log`).
- `loader`: `ring_at` (`0xFE20C000`), `ring_header` (ten words from `0xFE20C000`; `[+8]` = 1 is a suppressed ring),
  `log_lines`, `steps` (`step`, `fn`, `flags`, `name`), `failure`, `table_at`, `table_stop`.
- `stop`: `reason` and `detail`, `history`, `ap_guest_ns`, `vclock_ns`, `icount`. The reasons the power-on loop sets:
  `budget`, `signal`, `wall`, `skew`, `status`, `machine`, `sio-timeout` (the AP SIO link gave no answer within its host
  budget, or the peer closed; E6700022), `darwin-power-gate-timeout` (Darwin reached `PRE_MAX_NS` = 10 s guest time without
  Seton), `darwin-power-gate-unavailable` (the Darwin boundary JSON has no `power_gate`: an older binary, stopped at once)
  and `link-drain-timeout` (the SPI0 apply loop did not drain the link within 10 s host time at one boundary, or the
  staggered PCIe drain did not bring the AP's posted writes to the CP in that time; fail-stop).
  `pcie-mem-timeout` (the AP's PCIe MEM load got no CP answer within 10 s host time) and `pcie-mem-unstaggered` (a MEM
  access while the link was not staggered; fail-closed guard) are read from the AP log: a line starting `pcie-mem:` that
  names `TIMEOUT` or `UNSTAGGERED` overrides the reason, except `sio-timeout`. Plan Q does not fix the emulator's exact
  text, so this token match is the launcher's contract for those lines until the emulator's text is confirmed.

- `kernel_log` (plan M): the camera kernel's klog ring, read at the stop from AP DRAM `0x400040000` (128 KiB,
  `pmemsave`; the kernel's own init line names it). Fields: `status` (`ok` or `empty`), `reason` when empty (`no-dump`,
  `bad-dump`, `all-zero`, `no-klog-magic`, `no-text`), `header`, `lines`, `last_timestamp_s`, `tail` (last 20 lines),
  `wrapped`, `length_field`, `text_to_first_nul`. Files: `ap-klog.bin` (raw ring), `ap-klog.txt` (decoded text). End of
  run line: `kernel log: N lines, last <line>` or `kernel log: empty (<reason>)`. The camera kernel has no UART console
  (`klog0` and `ttynull0`), so an empty `ap-uart0.log` is expected.

The launcher passes `ap-bootmode=0x131` (plan O): the live post-boot SCU `+0xF10` read `0x171` (E6700012) with bit 6
cleared [A], because the CP sits in its ROM monitor at loader time and the loader's DOWNLOAD gate `0xFE062068` (the only
reader of bit 6) needs 0; bit 6 rising when the CP leaves the monitor is not modelled.

The start line token for the order is `order=darwin->ap+cp`. Milestone run and its receipts: E6700025 (run `m2-dram`,
build `6ed46cfb03b2-78eb5963`); its open items are frontier F32 (`frontier/F32.toml`). The CP push and its stop
follow in E6700027 (plans N and O: the GPIO seed fix and bootmode `0x131`), E6700028 (plan P: SPI0 boundary apply,
receipts `s-det1`..`s-det3`, `r-rep1`..`r-rep3`) and E6700029 (the next stop: the CP MINI Loader's `2ND!` abort, run
`t-cpexc`). The kernel log readout of plan M is E6700026.

Memory card image: `a6700 power-on --sd-card IMAGE` attaches a qcow2 overlay of the raw image (`<run>/sd.qcow2`, backing
file the original, which is never written) to the AP as IF_SD index 1 and sets `darwin-pins=P3E:0` on Darwin: P3E low is
"card in the SD slot" [I], which the CP firmware passes on as rm2 port_state 1 in its front-media notice to the AP. Without
the option the slot is empty (the Darwin default is P3E high, so the CP sends rm2 = 0; an explicit `--set dw:darwin-pins=...`
wins over the option). `a6700_run` and `a6700_gate_run --sd-card IMAGE` take a raw image (`A6700_SD`), attach a qcow2 overlay of it as
IF_SD index 1 (the original is never written) and the default-on `sd-slot`/`sd-card-detect` models follow it. The image is a
sparse MBR + one FAT32 SDHC partition above 2 GiB (QEMU wants a power-of-two size [A]); build it with
`python -m tools.research.a6700_sd_fixture` (4 GiB, two synthetic JPEGs) or `qemu_media.create_sdhc_fat32_image`. The
firmware accepted that layout and created PRIVATE/DATABASE and M4ROOT itself (E9462); a blank image, a smaller size and the
camera's own format step are [U]. The AP learns of a card through the CP's front-media notice (not the SD word alone;
`artifacts/a6700-work/cg-media.md`).

## 4. Where the current state lives

Tracked:

- Evidence records from `E9200` on in [evidence/](evidence/) and the
  [qemu-a6700 map page](map/qemu-a6700.md).
- The CP contracts and handoff live in [a6700-cp/README.md](a6700-cp/README.md) and
  [a6700-cp/NEXT_SESSION.md](a6700-cp/NEXT_SESSION.md).
- [emulators/qemu-a6700/README.md](https://github.com/AlphaPrism-dev/emulators/blob/main/emulators/qemu-a6700/README.md)
  in the emulators checkout (section 0): machine build and device-model options.

Generated summaries: the a6700 update and index blocks of
[a6700-cp/FINDINGS.md](a6700-cp/FINDINGS.md), the AGENTS.md checkpoint line and the
[CURRENT_STATE.md](CURRENT_STATE.md) a6700 paragraph sit between `<!-- generated:... -->`
markers and are rendered from the evidence records (title, date) and the map sources (claims,
frontier items). Do not edit them by hand; edit the record or `docs/map/sources/*.toml`, then
run `python -m tools.research.a6700_summaries --write` (CI runs `--check`). The few hand-set
parameters (first record of the current batch, frontier ids, checkpoint wording) are in
[a6700-cp/summary.toml](a6700-cp/summary.toml).

Two record tiers:

- **Full evidence record** (`docs/evidence/NNNN-a6700-*.md`, full template): any run or
  static result that adds or changes a map claim, a frontier state, a contract or an opt-in.
- **Run note** ([a6700-cp/RUN_NOTES.md](a6700-cp/RUN_NOTES.md), one paragraph: question, gate
  file sha256, rung and binary, verdict with positive control, receipt path, next): a gated
  run that only narrows an open question. A run note has no `E` number and **cannot back a
  claim** ([CLAIM_DISCIPLINE.md](map/CLAIM_DISCIPLINE.md#run-notes)); if it matters later,
  write a full record citing its receipt.

Test loop: the default `python -m unittest discover -s tests -q` skips doc and source-text
pin tests (`@doc_pin`, `tests/doc_pins.py`). Before committing doc changes, and in CI, run
them with `PRISM_DOC_TESTS=1` (PowerShell: `$env:PRISM_DOC_TESTS = "1"`).

a6700 behaviour subset: `python -m tools.research.a6700_tests` runs `tests/test_a6700_*.py`,
`tests/test_cp_*.py` and `tests/test_frontier_check.py` with the pins skipped (`--with-pins`
runs them too, `--list` prints the files). Only pins on emulator-source text are tagged in
that subset; pins that protect a safety property (for example the loader source in
`test_a6700_jiritsu_dump.py`) or a policy classification stay untagged and always run.

Git-ignored (local only, under `artifacts/a6700-boot/analysis/`; the preflight lists the
newest five):

| Report | Subject |
| --- | --- |
| `HANDOFF-2026-11-29.md` | latest session handoff: current GUI gate and next boundary |
| `HANDOFF-2026-11-28-final.md` | previous session handoff |
| `../notes/a6700-live-partition-recapture-handoff.md` | live partition recapture procedure (firmware capture only) |
| `appfw-gui-gate.md` | why no frame commit reaches GPE queue `0x80820884` |
| `appfw-personality-gate.md` | `cho` selects `AdjChkConfig`, not `AppConfig` |
| `appfw-uxengine-init.md` | UxEngine initialization and the origin of the first draw |
| `waitgraph-6190.md` | which task waits on which UIPC queue |
| `stock-boot-unmodelled-survey.md` | unmodelled accesses, kernel messages and waits in the stock boot |
| `display-output-path.md` | where GPE pixels land and how to see them |
| `gpe-draw-contract-verify.md` | GPE/CMF draw contract against `libObj`/`libgpe` |
| `uipc-dump-stall.md` | a full `/proc/osal/uipc` dump can stall the guest |
| `mttcg.md` | MTTCG speed experiment and its guest crash |
| `a6700-power-micro.md` | power/sub-micro link and WBI2 frames |
| `hwtimer-irq-model.md` | `a6700_run` command shape (section 4) and the hwtimer model |
| `dmm-61003c-server.md` | DMM manager `memmgr` on `0x61003C`: dispatch, defer and reply rules |
| `appfw-post-dmm-gates.md` | ordered AppConfig gates from the DMM allocator to `drawFramebuffer` |
| `cp-producer-survey.md` | CP ("CETUS") link: pcie-if rings, doorbells, missing handshake |

These reports are working notes. When one becomes a conclusion that later work depends on,
summarise it into a tracked evidence record or the map in the same change, with the input
identities and the exact command, and cite the report path as provenance. A conclusion
that exists only in a git-ignored file does not survive a fresh checkout.

## 5. Parallel agents

- **One QEMU-owning agent per gdb port**, and one per run directory. Agents that only
  read logs or run Ghidra do not start QEMU. Each agent that changes the machine builds in
  its own tree (checklist step 5).
- **File ownership per agent.** The session owner assigns files; an agent edits only
  its own. Shared runners (`tools/research/a6700_run.py`, `tools/research/gdb_rsp.py`),
  `emulators/` and the a6700 model sources change only through their owner; other
  agents propose diffs.
- The Ghidra server is shared: no project-wide re-analysis, no closing programs another
  agent opened, and no renames or retypes without the owner's agreement. Prefer
  read-only queries.
- Each agent reports its run directories, pids it started and stopped, and new reports, so
  the owner can update the tracked docs.
- **Gated runs use `python -m tools.research.a6700_gate_run`** (section 3.2) by default; copy
  a launcher only for a configuration the tool cannot express, and record why.
- **Friction log (self-learning workflow).** Whenever something in the workflow costs time
  that better tooling or process would have saved (a refused run, a missing helper, a
  misleading doc, a brief that lacked context, repeated manual steps), the agent adds an
  occurrence to [a6700-cp/DEV_FRICTION.md](a6700-cp/DEV_FRICTION.md) and lists it in its
  report. Agents also record **turn sinks**: repeated multi-step tool sequences that one
  tool could do in a single call, and existing tools whose interface forces extra turns.
  Agents check for an existing shared tool before writing their own helper; any helper
  they still write is saved under `notes/<E-id>/scripts/` and recorded as an `ad-hoc-tool`
  entry, so recurring helpers become shared tools.
  Minimal fixes (doc lines, messages, small flags) are done right away; major changes
  become a proposal at 3 occurrences and go to an implementer at 5 (see the promotion rule in that file).

- **Briefs are posed against the frontier's hypothesis table** (`docs/a6700-cp/frontier/<F-id>.toml`,
  checked by `python -m tools.research.frontier_check`; RE pipeline review recommendation 5). The
  coordinator owns the table, picks the next task by cheapest discriminator first, and each brief
  names the row ids it should support, refute or split. A record that confirms or refutes a row
  updates its status and evidence in the same change; a refuted row keeps its line.
- **Annotations go into the ledger (Rec 3).** A research task that decodes a function, object
  or vtable ends its report with ledger entries for `docs/map/annotations/<program>.toml`
  (function names and entries, struct fields with offsets and types, vtable slot names with
  `impl`, labels, comments; each with its `E`/`C`/`note:` id), not prose only, and runs
  `python -m tools.research.annotations check` on them. Agents still do not commit and never
  save in a Ghidra project; the coordinator merges the entries and commits.
- **Wide questions before backward chases.** A brief first asks what is waiting (`a6700_cp_waits`),
  what never ran and which enabled interrupts never fired (`a6700-trace never-ran`,
  `irqs --enabled-never-raised`), and answers writer questions from a recorded window
  (`a6700-trace who-wrote`). A static writer chase (`a6700_refs writes`) only confirms a named
  candidate. Sufficiency is tested in a fenced probe-poke fork, never by a
  machine default. The agent runs a simulator probe itself: no per-probe owner yes is needed
  (owner decision 2026-12-11; a fork from a snapshot rung, QEMU only, a lead and never evidence).
  A probe never touches the real camera (no USB, no `/dev/mem`, no reads); camera access keeps
  the rules of the root `AGENTS.md` and needs the owner's explicit per-incident go-ahead.
- **Typed output.** Raw Thumb-2 vtable or C++ object code is read through typed decompiler
  output and the annotation ledger.
- **Census frozen.** The CP map census and its maturity percentage are not a goal; decode device
  pages on demand, when a waits report or trace names them.
- **Real camera: one justified question.** When the table shows that the open rows can only be
  split by ground truth, the coordinator writes one request: what is read, through which verified
  read-only path, and what each outcome means for which rows. The owner decides under AGENTS
  section 2; no brief asks for camera access otherwise.


**Naming (one number per task).** Name gate files, run names and notes after the task's own
E-id: gate files `gates/eNNNN_{cp,ap}[_gK]_gates.txt`, runs `eNNNN-gK`, notes `notes/eNNNN/`.
Do not start a separate counter for gate sets or runs; mismatched numbers (run `e9633-g1`
belonging to record E9637) made cross-reading error-prone.
The coordinator allocates the E-id before the brief with `python -m tools.research.knowledge_map
next-ids`: a lane id `E67NNNNN` (names `e67NNNNN...`), one past the highest lane number used anywhere
(`docs/evidence/`, `artifacts/a6700-boot/gates/`, `artifacts/a6700-boot/analysis/notes/` and the WSL
run directory `~/a6700-runs/`). Do not continue the four-digit numbers (`E9884`): `knowledge_map
check` refuses a new one ([docs/map/README.md](map/README.md#ids)). Names of existing runs, gates
and notes (`e9883-*`) stay as they are. Implementer and test runs use their own prefixes
(`det-*`, `mb-*`, `lay-*`, `p003*`), never a bare E-id (F-089).

### 5.1 Agent rules moved from `emulators/qemu-a6700/AGENTS.md` (full text; the AGENTS file links here)

These rules apply exactly as written; the AGENTS file keeps a one-line pointer to each.

- **Spin detector (`loop_watch`, E9501):** `--loop-watch [SPEC]` on `a6700_run` and `a6700_cp_run` (co-sim: pass it with
  `--ap-extra`/`--cp-extra`) loads the opt-in plugin `libloop_watch.so` from `plugins/<build-id>/`. It counts instructions per
  translation block with inline operations and, every `w` instructions of a vCPU (default 50M), checks whether the `k` (8)
  busiest blocks hold `cover` % (80) of the window; consecutive such windows are one spin episode. Report:
  `<rundir>/loop_watch.log` (`SPIN` with block PCs and exec counts, registers for AArch64 vCPUs, `LEAVE` with duration,
  `SUMMARY`) and a `loop_watch` block (plugin SHA-256, args, report lines) in `summary.json`. SPEC is comma separated
  `key=value`: `w`, `k`, `cover`, `allow=PC:PC` (known loops, hex, counted but not reported), `max`, `action=report|stop`
  (`stop` ends the run as a runctl `fault` event `loop_watch` after `stop_after` windows), `mem=N` (last N distinct load
  addresses of the loop, costs one TB-cache flush per new episode) and `regs=on|off`. Default off; it never writes guest state.
  Resolution of start and end is one window; AArch32 (CP) vCPUs report cpsr only, their x registers are stale (E9495). Example:
  `--loop-watch w=20M,mem=16,allow=0xffffff8000558488`.
  **Exact skip (`action=ff`, E9505):** skips whole iterations of a reported loop out of the current `-icount` slice, only
  when proven at run time: the iterations stay in one slice and in the armed block set, use no refused instruction class,
  touch only RAM inside `ram=lo-hi:...` (required, VA hex) or load from `mmio=page:...` (time-stable pages, none by
  default), show equal registers across an iteration and, with `stores=fixpoint`, the same (kind, va, size, value) access
  list twice (`stores=none`, the default, refuses any store), with no exit pending. DMA into `ram=` is not visible to the
  plugin: name DMA-free ranges only. Other keys: `ffset` (max set blocks, 32), `skiplog`; `max` defaults to 256. The
  log adds `FF` (one line per skip: id, vcpu, guest ns before/after, units, unit, read set, rule), `FFSET`, `FFREAD`,
  `FFREFUSE` (with the failed condition) and `FFSUM`; `summary.json` counts them. Needs `patch_plugin_icount_ff.py`
  (`qemu_plugin_icount_ff` + `qemu_plugin_icount_slice`). AP reference: `action=ff,stores=fixpoint,ram=ffffff8000000000-ffffff8009000000`.
- **Lockstep co-sim snapshots (E9413):** lockstep co-sims (`a6700_link_harness --timebase lockstep`) start from the latest
  matching pair rung (auto). Save one pair rung per QEMU build with `--pair-save TAG --snapshot-on link-first-ap-publish`,
  end runs with `--stop-at-epoch X`, and check identity with
  `python -m tools.research.a6700_cosim_snapshot compare COLD LOADED`.
  **Resume exactness (E9613):** a rung saved by a binary with `patch_rr_cursor.py` carries the round-robin cursor and the
  vCPU exit flags; with `patch_plugin_vcpu_index.py` the plugin `vcpu=` label is the executing vCPU. Only such rungs resume
  to the uninterrupted run's gate stream (name, pc, vcpu, icount); older rungs and older logs with `vcpu=` are not comparable.
  The binary's TB stream was compared with the plugin label fixed, the round-robin schedule traced, the cursor restored: evidence
  in the E9613 notes (git-ignored artifacts).
- **Frontier rungs (E9517, opt-in):** a co-sim that stalls at an unknown point leaves its last pre-stall state as a rung if it saves
  rolling pair rungs: `--pair-save TAG --snapshot-at-epoch N --pair-save-every E --pair-keep K` saves `TAG-e<epoch>` every `E` epochs
  and writes rungs for the newest `K` (default 2); with `--load-pair` the first save must be after the loaded epoch. The newest rung
  before the stall is the frontier rung; the next run loads it (`--load-pair TAG-e<epoch> --stop-at-epoch X`) and carries the gates for
  the next question, and the log up to the blocker must match the run that saved it (that check is the rung's verification). Identity
  pins: QEMU sha256, quantum, RTC base, AP/CP runner arguments and input hashes; gates, `--pc-gate-plugin` and the AP plugin/gate-list
  identity are ignored (log-only observers), a different plugin *build* is still refused by the AP snapshot layer. A rung is invalid
  after any binary, option, input or Backup-overlay change; rebuild it then. Choose the first save **well before** the suspected
  event: plugin icounts run ahead of the machine icount under `-icount` (E9517: rung `e9517hdmi` was saved after the event it was meant
  to precede), so pick epochs from harness/bridge logs (request numbers, `bridge ap->cp` lines), not from plugin icounts. Rungs are
  large (about 1.7 GB each with the eMMC overlay): delete superseded ones. CP registers in gates: `regs=r0,...,r15,aa32_cpsr` need a
  binary with `patch_gdb_aa32_view.py` (`bins/aa32v-07a4879c` and later); `x0..x30`/`sp`/`pc` log `stale(aa32)` for CP vCPUs.
- **Tree layout (E9460):** `q11.1.4` is G14's tree (AP-only probe) and `q11.1.4b` is M6a's (co-sim). Both are rebuilt
  incrementally only (rerun `sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-11.1.4 ~/qemu-a6700-build/q11.1.4[b]`);
  a new tree is a full build and needs a reason in the record. 10.0.0 trees are frozen (reproducing records before E9460).
  Freeze each new binary as `bins/<id>-<sha8>/` with its plugins in `artifacts/a6700-boot/plugins/<id>-<sha8>/`:
  `A6700_BIN_ID=<id> sh emulators/qemu-a6700/build_qemu.sh <tree> [<dir>]` does both and writes `bins/<id>-<sha8>/tree.json`
  (F-113), from which the probe and trace plugin builds find their tree. Build a single plugin only with
  `bash emulators/qemu-a6700/build_plugin.sh TREE NAME OUT` (the one plugin build entry point; `build_qemu.sh`,
  `a6700_probe_poke.ensure_ready` and `a6700_trace.ensure_ready` all call it).
- **Deterministic cold boots (E9463):** binaries carrying `patch_icount_det.py` (default from `det-b69f3fc7` on) give
  identical cold and loaded runs; a mismatch there is a finding. The runners pin `-rtc base=2026-01-01T00:00:00,clock=vm`
  (`--rtc-base`), and the RTC base is part of every AP snapshot and pair identity (older rungs refuse). Rebuild ladders after
  any binary change. Binaries without `patch_rr_rcu_det.py` (E9498; first in `e9498-rcudet-cc372390`) still take a second
  cold trajectory when the RCU thread's force kick lands in the first round-robin slice (E9493); with it, a cold-run
  mismatch is a finding there too.
- **Non-canonical ladder check (E9431):** a ladder build can be non-canonical. After each `a6700_snapshot_ladder build`,
  confirm the `boot-uart` icount (`a6700_snapshot_ladder status`) matches the head for the build's options in
  [NEXT_SESSION "Regression heads"](a6700-cp/NEXT_SESSION.md#regression-heads-the-one-place-for-these-numbers)
  (145,058,138 was the head before the 2026-12-14 default-on models).
- **Minimum runs and detached runs:** one run per question, no routine repeats or controls. Start runs detached
  (`nohup ... &`) with `--max-wall S` as the backstop, stop them with SIGTERM, and verify with `ps` afterwards.
- **Sockets and logs:** macOS limits AF_UNIX paths to about 104 bytes, so use short run-directory names (`a6700_run` puts
  `hmp.sock` in the run directory with HMP). A console socket must be drained from `connect()`; a send-only client wedges the
  guest after 8,192 bytes of output (setup section 3); prefer `-serial file:`. Logs stay bounded (`a6700_run` deletes logs above
  50 MB unless `--keep-big-logs`); keep about 6 GiB free (`df -h`; the ladder refuses to build below `min_free_gib`).
- **Gdb:** single-stepping over hot breakpoints starves eMMC interrupts; prefer one stop plus reads.
- **Ghidra ports:** 8089 `a6700-headless` (147 programs incl. `/cp/cpapp-b.bin`, base `0x108000`), 8090 `a6700-appfw-full`
  (`/appFw.so`), 8091 `a6700-cp` (`/cpapp-b.bin`), 8092 loaders (on demand). MCP servers `ghidra`, `ghidra-appfw`,
  `ghidra-cp` (pinned one per port; load via ToolSearch `+ghidra`); never `connect_instance`. `ghidra_mcp status --all`
  shows what serves where.
- **Hardware waits: emulate the device (full rule, AGENTS section 9):**
  - When the guest blocks on a hardware device (a register poll, an interrupt that never arrives, a status bit that stays
    clear), the goal is a device model, not a documented stall. Decode the driver that polls or waits, then model the
    register behaviour that driver expects.
  - Model as a register-level QEMU device driven by the decoded driver code: the register offsets, reset values and status
    transitions it reads and writes. Cite the driver address.
  - Sensor and lens cannot exist in the emulator. Back them with a host-side source (a host webcam or test-image feed).
    Displays use the standard QEMU display output.
  - Every device model is fail-closed and labelled [O], [I] or [A]. Default state: `emulators/qemu-a6700/AGENTS.md`
    section 10 (ILCE-6700: default-on with an `=off` control, which reproduces the earlier head as the regression
    control; this line said "opt-in, default off" before the owner decisions of 2026-12-08 and 2026-12-13).
  - No canned replies for reply-required rows, and no fabricated status. The model derives each reply from the decoded driver
    contract; if it cannot, it refuses and stops.
  - A software wait (mutex, user-process reply, timed sleep) is not a device wait. Record it as such and keep it out of
    device-model scope unless a device is named.
