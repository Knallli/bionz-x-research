# ILCE-6700 (`sony-a6700`) tool index

Every first-party tool used for the ILCE-6700 simulator and its reverse-engineering work. Each row
gives the purpose (from the module docstring or `--help`) and the module invocation.

Conventions:

- Run every command from the repository root. On macOS and Linux the interpreter is
  `venv/bin/python`; on Windows it is `.\venv\Scripts\python.exe`. Examples below use the macOS/Linux
  form.
- `python -m tools.research.<tool>` is the only supported form for `tools/research/` modules.
- Module-level labels: **CLI** has an argparse `--help`; **library** has no command-line interface
  (import it or read its docstring); **observer** perturbs a running guest and must not be used for a
  stop or idle claim (see the observer-free rule in `emulators/qemu-a6700/AGENTS.md`).
- Inputs and outputs live in git-ignored directories. No tool here requires a specific artifact path
  to be present in the repository; pass paths on the command line or use `a6700_env` to see what is
  configured.

## Run and gates

| Tool | Invocation | Purpose |
| --- | --- | --- |
| a6700_preflight | `venv/bin/python -m tools.research.a6700_preflight [--json]` | CLI. Read-only start-of-session checks: QEMU binary and whether the machine sources are newer, boot inputs, running QEMU processes, gdb ports, the project each Ghidra port serves, disk, Python, Java. Starts and changes nothing. |
| build_qemu.sh | `sh emulators/qemu-a6700/build_qemu.sh <qemu-10.0.0 tree> [<private dir>]` | Script. Installs the machine into a QEMU 10.0.0 tree and builds `qemu-system-aarch64`. With a private dir (one per agent) it clones the tree there and builds the clone; run the result with `QBIN=`. |
| a6700_env | `venv/bin/python -m tools.research.a6700_env [--json] [--write-config]` | CLI. ILCE-6700 environment readiness and pinning for the whole toolchain. `--write-config` writes configuration; read `--help` first. |
| a6700_run | `venv/bin/python -m tools.research.a6700_run [--stop-on-uart REGEX] [--fail-on-uart REGEX] [--stall-after S] [--max-wall S]` | CLI. Single runner for the `sony-a6700` QEMU machine. Use it for the observer-free run that any stop claim requires. The verdict is `verdict` in `summary.json`; SIGTERM stops its QEMU too (SIGKILL would orphan it). |
| a6700_cp_run | `venv/bin/python -m tools.research.a6700_cp_run <rundir> [--max-wall S] [--stop-on-uart REGEX] [--fail-on-uart REGEX]... [--stall-after S] [--no-hmp-sample] ...` | CLI. Runner for the ILCE-6700 co-processor machine (`sony-a6700-cp`). The gates are the `a6700_run` ones (`StopRules`, reading `cp-uart.log`); `--timeout` is the old name of `--max-wall`. `cp-uart.log` has been empty in every receipt, so UART gates do not fire yet. |
| a6700_gates | `tools.research.a6700_gates` (import) | Library. Gate-progress watchdog for the boot chain; it has no argparse `--help`. Read the module docstring. |

## Static reverse engineering

| Tool | Invocation | Purpose |
| --- | --- | --- |
| a6700_address_map | `venv/bin/python -m tools.research.a6700_address_map {list,convert,check} ...` | CLI. The tool for address conversion: canonical ELF VA, file offset and Ghidra address translation. Convert with it; do not convert by hand. |
| a6700_strmap | `venv/bin/python -m tools.research.a6700_strmap {search,func,refs,programs,callers,callees,export} ...` | CLI. Read-only query of the A6700 string maps, including callers and vtable resolution. Start here for static questions. |
| a6700_calls | `venv/bin/python -m tools.research.a6700_calls {build,build-ghidra,summary,sample,sample-data} ...` | CLI. Direct call-graph sidecars for the strmaps, built offline with Capstone. |
| a6700_disasm | `venv/bin/python -m tools.research.a6700_disasm {disasm,xrefs} ...` | CLI. Read-only Capstone disassembly and direct-reference scan. Unmapped addresses exit 2 with the reason. |
| a6700_string_index | `venv/bin/python -m tools.research.a6700_string_index {build,summary} ...` | CLI. Builds the Ghidra-sourced string-to-function strmap for the shared A6700 Ghidra projects. |
| a6700_dump_index | `venv/bin/python -m tools.research.a6700_dump_index {build,lookup} ...` | CLI. Address-to-decompile-dump index for the A6700 `.c` dumps. |
| a6700_ghidra_manifest | `venv/bin/python -m tools.research.a6700_ghidra_manifest [--port P] [--offline MANIFEST] [--stdout]` | CLI. Read-only manifest of the programs in the shared Ghidra MCP projects. |
| ghidra_mcp | `venv/bin/python -m tools.research.ghidra_mcp {env,command,start,stop,status,headless-import} ...` | CLI. Cross-platform launcher for the headless GhidraMCP servers. `status --all` shows which project each port 8089-8092 serves; `start --all` starts the missing shared ones; `--port` alone picks the registry project. |
| mcp_config | `venv/bin/python -m tools.research.mcp_config {show,write}` | CLI. Generates the device-local `.mcp.json` (one pinned Ghidra bridge per shared port, on every OS). |
| cp_image_index | `venv/bin/python -m tools.research.cp_image_index <image> --base 0x108000 query ...` | CLI. Raw byte-pattern scan of the flat CP image: strings, xrefs, callers, MMIO (heuristic). |
| cp_unit_config | `venv/bin/python -m tools.research.cp_unit_config {build,dump,check} ...` | CLI. CP unit-config record contract (`DmmCfg.bin`): builder, parser model and validator. |
| string_xref_index | `venv/bin/python -m tools.research.string_xref_index {build,query,summary} ...` | CLI. Legacy per-module string-to-function index for the AArch64 `usr_full` modules (ELF VA). |
| symbol_index | `venv/bin/python -m tools.research.symbol_index {build,lookup,callers,callees,symbolize,daemon,decompile} ...` | CLI. Tier-1 SQLite symbol index with a Tier-2 persistent headless Ghidra daemon. Shared with the other camera workstreams. |

## Runtime and QEMU

| Tool | Invocation | Purpose |
| --- | --- | --- |
| gdb_rsp | `venv/bin/python -m tools.research.gdb_rsp` | Library. Minimal GDB Remote Serial Protocol client for QEMU gdbstub probes. **Observer**: a connection pauses the guest. Use it for stop evidence only as a labelled observer. |
| qemu_hmp_regs | `venv/bin/python -m tools.research.qemu_hmp_regs` | Library. Parses QEMU human-monitor register and memory dumps. **Observer**: HMP sampling perturbs the run. |
| a6700_fbdump | `venv/bin/python -m tools.research.a6700_fbdump {convert,capture,list-presets} ...` | CLI. Framebuffer-to-PNG tool for the `sony-a6700` QEMU machine (stage-0 display output). |
| qemu_snapshot | `venv/bin/python -m tools.research.qemu_snapshot {create,resume,save-live,load-live} ...` | CLI. Snapshot creation and instant-resume helper. Its docstring describes the sony-a6400 workflow; check the module before using it for `sony-a6700`. |
| qemu_tcg_trace | `venv/bin/python -m tools.research.qemu_tcg_trace {build,run,symbolize} ...` | CLI. Builds, launches and symbolizes targeted QEMU TCG trace runs. **Observer**. Documented for sony-a6400. |
| warm.py | `venv/bin/python emulators/qemu-a6400/tools/warm.py {start,status,save,load,put,sh,lcd,press,stop}` | Script (not a `-m` module). Warm-guest test runner for the sony-a6400 mod-dev panel. Listed for completeness; it is not an A6700 entry point. |
| hwtimer_probe | not a repository module; lives in the git-ignored analysis tree | Hardware-timer probe script. **Untrusted for stop claims** (AGENTS.md section 1). Do not cite it as evidence of a stop or idle state. |

## CP link and device models

| Tool | Invocation | Purpose |
| --- | --- | --- |
| a6700_link | `venv/bin/python -m tools.research.a6700_link` | Library. Transport-agnostic AP to CP link protocol for the simulator. |
| a6700_link_harness | `venv/bin/python -m tools.research.a6700_link_harness <dir> [--side {ap,cp,both}] [--peer {fake,protocol}] [--ap-extra ARGS] [--cp-extra ARGS] [--dry-run] ...` | CLI. Repeatable host harness for the typed AP to CP socket link. `--ap-extra`/`--cp-extra` pass runner gates (`--stall-after`, `--stop-on-uart`, ...). |
| a6700_cp_dmac | `venv/bin/python -m tools.research.a6700_cp_dmac` | Library. Fail-closed reference model of the CP-side PCIe DMAC (`0xF6780000`). |
| a6700_cp_backup_overlay | `venv/bin/python -m tools.research.a6700_cp_backup_overlay {make,check} ...` | CLI. Derived CP config-blob inputs for the CAM_INIT Backup overlay. |
| a6700_nor_image | `venv/bin/python -m tools.research.a6700_nor_image {build,check} ...` | CLI. Constructed NOR flash image for the CP OctalSPI model: lays the update package's NOR loader pformat members at their sector offsets over 0xFF fill, hash-checked, with a manifest (E9357). Input for `a6700_cp_run --cp-ospi-flash`. |
| a6700_jiritsu_dump | `venv/bin/python -m tools.research.a6700_jiritsu_dump --output-dir DIR --loader FILE --pmca-source FILE [--partitions ...]` | CLI. Jiritsu RAM-chunk partition acquisition (CXD90057). Read `--help` and the safety rules in `emulators/qemu-a6700/AGENTS.md` before any run. |

## Knowledge map

| Tool | Invocation | Purpose |
| --- | --- | --- |
| knowledge_map | `venv/bin/python -m tools.research.knowledge_map {build,check,query,todo} ...` | CLI. Subject-indexed summaries of evidence records. Run `query <term>` before reading records; run `build` and `check` after editing a map source. |

## Other QEMU tools in the repository

These modules use the `qemu_` prefix but target other machines (sony-a6400, ILCE-6100, CXD90045 USB and
UVC work) or are generic. Check each module's docstring before use for `sony-a6700`.

| Tool | Invocation | Purpose |
| --- | --- | --- |
| qemu_boot_inputs | `venv/bin/python -m tools.research.qemu_boot_inputs` | Prepares reproducible QEMU inputs from a declared, read-only sony-a6400 capture. |
| qemu_boot_inputs_17part | `venv/bin/python -m tools.research.qemu_boot_inputs_17part` | Prepares QEMU boot inputs from a 17-partition CXD90045 dump. |
| qemu_boot_inputs_a6100 | `venv/bin/python -m tools.research.qemu_boot_inputs_a6100` | Prepares QEMU boot inputs from a read-only ILCE-6100 partition dump. |
| qemu_boot_probe | `venv/bin/python -m tools.research.qemu_boot_probe` | Bounded Linux QEMU boot observation with serial receipts and QMP snapshots. |
| qemu_codec_report | `venv/bin/python -m tools.research.qemu_codec_report` | Reads the IMOLA codec-limits report and checks a clip against it. |
| qemu_debugger_adapter | `venv/bin/python -m tools.research.qemu_debugger_adapter` | Unix-socket adapter for the CXD90045 DWC3 model, used by the camera debugger. |
| qemu_dwc3_composite_check | `venv/bin/python -m tools.research.qemu_dwc3_composite_check` | Native qtest proof of the opt-in composite DWC3 endpoint contract. |
| qemu_dwc3_profile_check | `venv/bin/python -m tools.research.qemu_dwc3_profile_check` | Isolated DWC3 relink and native qtest; leaves the upstream build unchanged. |
| qemu_ep0_contract_check | `venv/bin/python -m tools.research.qemu_ep0_contract_check` | Native qtest of strict EP0 ownership, status ZLP, NRDY and explicit boundaries. |
| qemu_ep0_host | `venv/bin/python -m tools.research.qemu_ep0_host` | Bounded virtual-host control transfers; invents no device replies. |
| qemu_headless_receipt | `venv/bin/python -m tools.research.qemu_headless_receipt` | Headless QEMU runner wrapper with QMP screendump and MMIO receipts. |
| qemu_media | `venv/bin/python -m tools.research.qemu_media` | Uses a declared raw SD image and verifies offline playback or JPEG output. |
| qemu_mods_uvc_e2e | `venv/bin/python -m tools.research.qemu_mods_uvc_e2e` | End-to-end QEMU test for the USB streaming test triggered from the MODS tab. |
| qemu_packaged_inputs | `venv/bin/python -m tools.research.qemu_packaged_inputs` | Builds QEMU boot inputs for sony-a6400 from the public updater alone. |
| qemu_ptp_device_info | `venv/bin/python -m tools.research.qemu_ptp_device_info` | Verifies one read-only PTP exchange over QEMU's virtual host socket. |
| qemu_unicorn_map_audit | `venv/bin/python -m tools.research.qemu_unicorn_map_audit` | Audits memory-map and peripheral parity between the sony-a6400 QEMU machine and the Unicorn machine. |
| qemu_unicorn_oracle | `venv/bin/python -m tools.research.qemu_unicorn_oracle` | Parses QEMU TCG oracle traces, synthesizes MMIO contracts and runs Unicorn micro-replays. |
| qemu_usb_connections | `venv/bin/python -m tools.research.qemu_usb_connections` | Virtual-USB host drivers and validators for CXD90045 connection modes. |
| qemu_usb_host_probe | `venv/bin/python -m tools.research.qemu_usb_host_probe` | Bounded virtual-USB-host observation of the sony-a6400 DWC3 gadget model. |
| qemu_usb_service_replay | `venv/bin/python -m tools.research.qemu_usb_service_replay` | Runs the QEMU-only USB service stimulus through the guarded mod loader. |
| qemu_uvc_smoke | `venv/bin/python -m tools.research.qemu_uvc_smoke` | Offline QEMU UVC smoke test using captured firmware and the standalone UVC module. |
| qemu_wbi_media_flows | `venv/bin/python -m tools.research.qemu_wbi_media_flows` | Headless QEMU WBI playback, format, still-capture and movie-recording runner. |
| qemu_zve10_menu | `venv/bin/python -m tools.research.qemu_zve10_menu` | Adapted ZV-E10 menu experiment on the upstream sony-a6400 board. |
