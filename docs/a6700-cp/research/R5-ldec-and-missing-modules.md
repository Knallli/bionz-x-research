# R5: the 9 "missing" modules and the LDEC contract on the ILCE-6700 AP (2026-12-02)

Scope: static, read-only. No QEMU, no build, no C edits, no camera. Questions: (1) are the 9 modules named by `insmod_drv2`
but absent from the 120 captured `.ko` files built in, elsewhere, or truly absent; (2) the LDEC (`ldec.ko`, `0xF1055000`, INTID 224)
contract on the A6700 versus the A6400 contract in this repository, and the minimal opt-in QEMU device; (3) does M0 (first content
frame) need LDEC.

Labels: **[O]** observed in a file I read or a tool output, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative
observation. "Offline replay" means a host-side run of repository code over a captured file, not a camera or QEMU run.

## 0. Inputs

| Input | Identity / path |
| --- | --- |
| Stock script | `artifacts/firmware/a6700-2.00/rootfs7/sbin/initrc/insmod_drv2` (39 `insmod` lines; the 9 names are `pciedma`, `pci_ep_zq`, `nfc`, `grm_gles`, `accel`, `mag`, `emg`, `sata_drv`, `msen_drv`) |
| GPL tree | `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel` (`arch/arm64/configs/cxd90057_set_defconfig`, `drivers/misc/pciedma/`, `drivers/udif/mach-cxd900xx/platform.c`) |
| A6700 kernel | `artifacts/firmware/a6700-2.00/kernel/vmlinux.bin` (arm64 `Image`), `artifacts/a6700-boot/analysis/vmlinux-kallsyms.txt` (41,265 symbols), `vmlinux-ksymtab-symbols.txt` (6,024 exports) |
| A6700 `ldec.ko` | `artifacts/a6700-boot/analysis/usr_full/kmod/ldec.ko`, SHA-256 `7663d3437220722858edfe024e75928648e40cd9345b0d6ee5ff3bf359c62f7e` (E9321 inventory, `kmod-inventory-final.md`); also in Ghidra `a6700-headless:/ldec.ko` (strmap) |
| A6700 user side | `artifacts/firmware/a6700-2.00/rootfs15/lib/libObj.so` (the `Lz77Decoder` code), `.../usr_full/share/app/image_0{0,1,2}_32_IPSX.uxc` (27/25/9 MB atlases), `image.uxb` |
| A6400 references | `emulators/a6000/qemu-overlay/hw/misc/cxd90014_ldec.c` (register map, from voxivoid/a6000-qemu), `src/a6400/devices/cxd90045_peripherals.py` (`CxdLdec`, `ldec_lz77_decode`), `src/a6400/execution/interpreter_probe.py` (`_ldec_decompress`), `emulators/qemu-a6400/qemu-overlay/hw/arm/sony_a6400.c` and `emulators/qemu-a7c/.../sony_a7c.c` (`cxd90045_ldec_*`), E0657 (the `ldec.ko` job-layout verification for the A6400 build) |

Tooling used: `a6700_strmap` (search/func), `a6700_disasm` (libObj), `knowledge_map query ldec`, and a Capstone + pyelftools
script (scratchpad, not committed) that disassembles `ldec.ko` with `.rela.text` relocations applied. The A6400 `ldec.ko` binary is
not present in `artifacts/` on this host, so the A6400 side is compared from the repository models and E0657, not from a second
disassembly [U for a byte-level diff].

## 1. The 9 modules: verdict

Method (3 independent approaches): (a) GPL Kconfig/defconfig, (b) kernel image symbols and strings, (c) search of the extracted rootfs,
captured `usr_full` tree and all load scripts for each name and for importers of any symbol it would export.

| Module | Verdict | Evidence |
| --- | --- | --- |
| `pciedma` | **Built into vmlinux** [O] | `drivers/misc/pciedma/Kconfig`: `config PCIEDMA bool` (not tristate), `default y`; defconfig `CONFIG_PCIEDMA=y`, `CONFIG_PCIEDMA_IRQ_THREAD=y`, `CONFIG_PCIEDMA_ER3425265=y` (lines 1191-1193); `drivers/misc/Makefile:63` `obj-$(CONFIG_ARCH_CXD900XX) += pciedma/`. Kernel image strings: `pciedma.warn_thr`, `pciedma.tmo`, `pciedma.prio`, `drivers/misc/pciedma/pcie_dma.c`, `cdev.c`, `aspmctrl.c`, `PCIeDMAC`. kallsyms: `pcidma_intr0`, `pcidma_stop`, `pcidma_suspend`, `pcidma_resume`, `pcidma_latency_mon_init`, data `pcie_dmacs`. ksymtab exports `pcidma_transfer_async`, `pcidma_connect`, `pcie_aspm_ctrl_{lock,trylock,unlock}`. Importers: `pcie-if.ko` (`pcidma_transfer_async`), `pci_ep_cp.ko` (`pcidma_connect`). The `insmod /usr/kmod/pciedma.ko` line fails with file-not-found and is harmless. This is why E9411 sees a BUG at `pcie_dma.c:341` in emulation. |
| `pci_ep_zq` | **Truly absent** [O-neg] | No GPL source (`grep -r pci_ep_zq` over the whole tree: no hit; no `zq` node in `arch/arm64/boot/dts/cxd/`). No `zq` string or symbol in `vmlinux.bin` or its kallsyms/ksymtab. No captured module imports a symbol that only it could export (`pcie-if.ko` imports only `pcidma_transfer_async`; `pci_ep_cp.ko` imports `pcidma_connect`; `pcieatu.ko` has no dependencies). No file of that name anywhere under `artifacts/` (only the script line names it). Absent from this firmware package, not from the kernel. |
| `nfc` | **Truly absent** [O-neg] | `# CONFIG_NFC is not set`; no file; the only `nfc` string hits in `usr_full/bin` are `wpa_supplicant` and `udtrbody.bin` (Wi-Fi / unrelated). |
| `grm_gles` | **Truly absent** [O-neg] | No file, no string in `usr_full/{kmod,bin}`, no symbol in the kernel. (Its sibling `grm_ma.ko` is captured and loads.) |
| `accel`, `mag`, `emg` | **Truly absent** [O-neg] | No file, no kernel symbol of that name. `emg_intr` in kallsyms (`ffffff8008320918`) sits between `wdt_timeout_set` and `wdt_exit`: it is the built-in watchdog "emergency" interrupt of `wdt.c`, not `emg.ko`. `compass.ko` is captured. |
| `sata_drv`, `msen_drv` | **Truly absent** [O-neg] | No file, no kernel symbol. `ms_drv.ko` and `mmc_drv.ko` are captured. |

Counts: **1 built in, 8 truly absent**; the "9 absent" of R4 is wrong by exactly `pciedma`. The map claim C19 already says "pciedma is built in";
R4 contradicted the map and is corrected in its addendum. The map claim C25 (queue 0x86F, "because pciedma.ko/pci_ep_zq.ko are missing")
and frontier F07 are stale on the `pciedma.ko` part: `pciedma` runs from the kernel; only `pci_ep_zq` is truly absent [I].

Does any absence affect emulation?

- **`pciedma`: no effect**, the engine is in the kernel and is already modelled (`pciedma=on`, E9249/E9396).
- **`nfc`, `grm_gles`, `accel`, `mag`, `emg`, `sata_drv`, `msen_drv`: no effect on boot or M0** [I]. Their `insmod` lines fail
  with file-not-found by 5.29 s and init continues (C19 [O]); a stock camera ships them for hardware or feature variants that this
  image does not carry. `grm_gles` is the only one that touches the display path by name, but the observed draw path already works
  through `grm_ma.ko`, `liro.ko` and `libgpe.so` (E9206/E9207/E9404) and no `grm_gles` string exists in the captured binaries [I].
- **`pci_ep_zq`: unknown function, no known consumer** [U]. The name suggests a second PCIe endpoint personality next to `pci_ep_cp`
  (the "CP" endpoint); with no module, no symbol users and no kernel string, nothing in the captured firmware can call it. Stock
  hardware loads whatever that package contains; this firmware package does not carry it. Cheapest way to settle it: none needed for
  M0. If a future record needs it, the question is whether `pcie_i`'s second endpoint (ZQ) has a driver in a different firmware
  update package; check other captured firmware tarballs for the file.
- `insmod` failure order matters only for timing: C19 shows 9 failures between 4.22 s and 5.29 s [O]; the emulator already reproduces it.

## 2. LDEC contract on the A6700

### 2.1 Who opens `/dev/ldec`

- **[O]** `libObj.so` (`rootfs15/lib/libObj.so`) is the only binary with the string `/dev/ldec` among `appFw.so` and `libObj.so`
  (`appFw.so` has `/dev/stream` once, no `/dev/ldec`; `libObj.so` has `/dev/ldec` three times, the open path and two log strings).
  The consumer is the method at libObj VA `0x173ccc` (strmap name `sub_173ccc`), the 4th virtual slot of the class
  **`ux::core::Lz77Decoder`** (RTTI string `N2ux4core11Lz77DecoderE`, base `ux::core::DecoderBase`; vtable at `0x2ba6d0`: slot 3 =
  `0x173ccc`; `0x173c90`/`0x173ca4` are the dtors). Its log strings: `Lz77Decoder::decodeImpl() src %p,%d dst 0x%x,%d recs %d id 0x%x`,
  `Failed open /dev/ldec <UX_LOG_NOTIFY>`, `Succeed! Decode LZ77 format <UX_LOG_DEBUG>`. The same string exists in the A6000 note
  ("libObj sub_5334CC Decode LZ77 format") and the A6400 `libObj`; the consumer is a **shared UI-engine library** (`libObj`), not
  an appFw/av-cam/im function [O for the string and class, I for "same on A6400"].
- **[O] Per-decode flow in `decodeImpl`** (disassembled `0x173ccc..0x173f70`): `open("/dev/ldec", 2)` (O_RDWR) at `0x173d0c`;
  validate the texture format `[this+0x18]` against mask `0x182` (formats 1, 7, 8; else error string at `0x238d83`); compute the output
  size from `[this+0x1c]` (width, rounded up to 16) and `[this+0x1e]` (height) and the bit depth of the format (helper `0x14e928`) divided
  by 8; pages = `(size + 0xfff) >> 12`; build the 0x20-byte job on the stack (section 2.3), call `ioctl(fd, 1, &job)` through the
  wrapper at `0x5e4a0`, then `close(fd)` (`0x5f3e0`) and log. `decodeImpl` is reached through the vtable only: a BL/B scan of the whole
  file finds no direct call [O-neg; indirect calls are invisible to the scan, H24].
- **[I] Opened per image, not once**: the open/close pair is inside the decode method, so one open per decoded image (the A6400 count
  of 62 is for a whole UI boot).
- **[I] Data source**: the `.uxc` atlases under `/usr/share/app` (`uxd` container; the three `image_0N_32_IPSX.uxc` files are
  27 MB, 25 MB and 9 MB). Offline replay: the A6400 decoder `ldec_lz77_decode` decodes full 4,096-byte blocks at six consecutive
  chunk starts in `image_02_32_IPSX.uxc` (`0xf7cc`, `0xfb43`, `0x1013c`, `0x104a7`, `0x10a9c`, `0x10e50`; the first two are 0x377 apart).
  So the stream format is the Sony LZ77 of the A6400/A6000 (chunk `0xF0` compressed, `0x0F` stored, 16-entry length table, distance 0
  = end), i.e. **identical [I-strong]**. The container header (`uxd`, version 7) and the 5-byte-stride table before the first chunk
  are not decoded here [U].

### 2.2 The `ldec.ko` driver (A6700), decoded

Module facts [O]: `vermagic=4.9.337-scel+ ... aarch64`; device table `udif_ldec` (name `ldec`, version `1.0`); source paths
`.../Etools-LDEC_191H/driver/hw_ldec.c` and `ldec_debug.c`; undefined symbols include `dma330_mem_transfer_async`, `get_user_pages`,
`arch_va_to_phys`, `arch_p32_to_p64`, `__udif_cache_ctrl`, `__udif_request_irq`/`__udif_enable_irq`, `udif_cdev_register`,
`udif_create_proc`. Platform data (GPL `platform.c:131-143`): `LDEC_IO_BASE 0xF1055000`, size `0x1000`, `LDEC_IRQ = IRQ_LDEC = 224`
(`irqs.h:98`), i.e. GIC SPI 192. `hw_ldec_resource_init` only initialises a mutex and clears state; probe only requests the IRQ
(`hw_ldec_request_irq`). **No register is touched at module load** [O], so the module loading (E9202) does not exercise the window.

Register programming, from the disassembly [O]:

| Offset | `hw_ldec_set(pages, dst_phys)` at `0xf70` | Other users |
| --- | --- | --- |
| `+0x04` | write 1 (hold), then final write 0 (start) | `hw_ldec_process`: write 1 after the IRQ; `hw_ldec_stop`: write 1 after abort |
| `+0x30` | write `0x7B` | `hw_ldec_process`: write back the status read from `+0x34` (acknowledge) |
| `+0x2C` | write `4` | |
| `+0x28` | write `0x7B` | |
| `+0x00` | write 0 | |
| `+0x0C` | write `pages` (output size in 4 KiB pages) | |
| `+0x10` | write `dst_phys` (32-bit output physical address) | |
| `+0x24` | | `hw_ldec_stop`: write 1 (abort) |
| `+0x34` | | `hw_ldec_process` (IRQ handler `0xda8`): read status: `1` -> state 0 (success), `4` -> state -5 (EIO), anything else -> state -13 (EACCES) |

After the set call the driver enables IRQ 224 once, sets the job state to `-0x10` (pending) and clears the hold bit. The ISR sets the
state, writes `+0x04 = 1`, and `wake_up_process` the waiter (`callback_func` at `0x680` does the same for each DMA completion).
`hw_ldec_wait` (`0x1098`) sleeps up to `0x1770` (6,000) jiffies for the state to leave `-0x10`.

**Comparison with the A6400/A6000 model** (`cxd90014_ldec.c` header comment, programmed from the A6000 `boss_hw_ldec_set/_process/_stop`;
E0657 for the A6400 job layout): the **register map, the sequence, the status values (1 done, 4 error), the acknowledge-by-`+0x30` rule
and the `0x7B/4/0x7B` constants are identical** [O on both sides]. The renamed functions (`boss_hw_ldec_*` vs `hw_ldec_*`) show the same
driver family. The differences are only these:

| Item | A6400 (CXD90045) | A6700 (CXD90057) |
| --- | --- | --- |
| Register base | `0xF2903000` | `0xF1055000` (4 KiB) |
| IRQ | 171 (INTID) | 224 (INTID, SPI 192) |
| Input data path | XDMAC pushes the stream into window `0xF0020000..0xF002FFFF` (64 KiB, wraps) | **DMA330 (PL330)** mem-to-mem (`dma330_mem_transfer_async`, 1 page per request, completion callback) into window `0xFC000000` (64 KiB, wraps at `0x10000`) [I for the window role, see 2.3] |
| ioctl job | 7 x u32 (32-bit user space): src, src_len, dst, dst_len, pages, channel, flags | `0x20` bytes (64-bit user space), same field order, see 2.3 |
| Stream format | Sony LZ77 | Sony LZ77, same decoder replays on A6700 atlas chunks (2.1) [I-strong] |

### 2.3 Data path and ioctl details (A6700)

ioctl `0x870` (UDIF cdev ioctl handler; `x1` = request block `{u32 cmd; u64 user_arg}`, `cmd == 1` else -EINVAL) copies a 0x20-byte job
from the user [O]:

| Job offset | Field | Use |
| --- | --- | --- |
| `+0x00` u64 | source user VA (compressed stream) | `get_user_pages` over `ceil((VA & 0xfff + srclen)/4096)` pages |
| `+0x08` u32 | source length | |
| `+0x0C` u32 | destination physical address | `arch_p32_to_p64`; also `hw_ldec_set(+0x10)` |
| `+0x10` u32 | destination length | cache ctrl length |
| `+0x14` u32 | pages (records) | `hw_ldec_set(+0x0C)` |
| `+0x18` u32 | DMA channel (must be `<= 0xF`) | passed to the DMA330 request; libObj uses 8 |
| `+0x1C` u8 | `xsrcflush` | zero: driver cache-flushes the source |
| `+0x1D` u8 | `xdstflush` | zero: driver invalidates the destination (libObj sets 1) |

These names match the `ldec %d` proc dump strings (`srclen, dst_phys, dstlen, records, ch, xsrcflush, xdstflush`). libObj fills
`ch = 8`, `xsrcflush = 0`, `xdstflush = 1` at `0x173e4c..0x173e78` [O].

Driver flow [O, `0x870..0xd34` and `0x88..0x1fc`]: `hw_ldec_lock(1)` -> `hw_ldec_set(pages, dst_phys)` (the engine starts and waits for
input) -> for each source page: an element `{len, src_phys, dst = 0xFC000000 + window_offset}` (the constant is `mov w26, #-0x4000000` at
`0xa28`, stored at `[sp+0x70]`; offsets advance by the transferred length and fall back to the start at `0x10000`) is handed to
`dma330_mem_transfer_async`, then the thread sleeps up to `0x3e8` jiffies until `callback_func` sets the completion flag (timeout ->
-110) -> `hw_ldec_wait()` for the LDEC IRQ -> cache-invalidate the destination unless `xdstflush` -> unlock. The user pages are released
afterwards (`0x798`).

**[I]** The `0xFC000000` window is the LDEC input FIFO, the A6700 counterpart of the A6400 `0xF0020000` window. The element layout
`{len, src, dst}` and the use of a fixed device address as DMA destination are read from the stack setup, not from `dma330.ko`;
the PL330 logging patch in our QEMU already prints the program of each DMA330 transfer, so the first ioctl will confirm src/dst/len
without any code change.

## 3. Timing: does M0 need LDEC?

- **[O]** The only decoder of `/dev/ldec` in the captured user space is `Lz77Decoder::decodeImpl` in `libObj`; the `.uxc` atlases
  are the A6700 UI art (`image_00/01/02_32_IPSX.uxc`, 61 MB in total). The boot screen is `scr0039_boot` (E9401/E9415: `scr0039_boot_presenter`
  with `i_caution_resource_getter`, 42 sub-presenters, `view::create_screen` `FUN_01a453d4`, redraw `FUN_01a0bb94`).
- **[O]** The one observed draw is a 640x480 `fill16` clear (E9402/E9404); `ResourceManager::processCommands` ran and did not block
  (E9404 order `processCommands` -> `isFrameDelay` -> `updateFrame` -> `notifyDraw` -> `drawFramebuffer`); the first content frame did
  not happen because the frame loop stops in event dispatch while a CP row (`0x033f`/`0x0142`, E9414/E9404) is unanswered.
- **[U]** Whether any image decode was requested before the stall: libObj's decode log is `UX_LOG_DEBUG` and the decode method is
  reached through the vtable. No gate was ever placed on `0x173ccc`, and `a6700-soc` window accesses are only logged with the QEMU
  `unimp` log, which the run directories do not record (`model.log` of the latest run has no `f1055` line; this proves nothing about
  guest behaviour).
- **[I] Verdict for M0.** LDEC is **not the current blocker**: the observed stop is a CP reply (E9404, E9415). It **will be needed for
  the first content frame that draws icons or logos**: every raster widget image goes through the `.uxc` atlases and
  `Lz77Decoder` (that is the only path in libObj that creates texture data from the `uxd` container) [I], the A6400 UI boot decodes
  62 atlases before its first (still transparent) frame, and a log-only zero window gives the engine no status: `hw_ldec_wait` would
  time out after 6,000 jiffies and `decodeImpl` would return an error, so the widget stays empty (a model-dependent, non-fatal stop
  that looks like "frame with no art"). If the A6700 boot screen's first content frame is only text/clear colour, M0 does not need
  it; this cannot be decided without the measurement below.
- **Cheapest [O] measurement (not run here; one observer-free run, E9415 gate style):** a `rel` PC gate on the first instructions of
  `Lz77Decoder::decodeImpl` (module-relative `0x173ccc`, bytes `ff 43 02 d1 21 06 00 b0 21 84 35 91 fd 7b 01 a9`) in a run that
  reaches the redraw, with `-d unimp` enabled for the `a6700-soc` window (or the scanout `draws.jsonl`). Zero hits before the stall =
  boot screen does not use LDEC at M0; hits = it does, and the device below is on the M0 path.

## 4. Minimal opt-in QEMU device contract (`ldec=on`, default off)

All register facts below are [O] from the disassembly (2.2); the input window role and the DMA element are [I]; the completion rule
and the output size rule are [A] from the A6000/A6400 model (the hardware end condition is unknown there too).

- **Device.** `a6700-ldec`, a sysbus device with: register block `0xF1055000` (`0x1000`, 32-bit registers `r[0x40]`), IRQ -> GIC SPI 192
  (INTID 224, level), input window `0xFC000000` (`0x10000`) mapped into the system address space so the PL330 `dma-view-all` alias
  reaches it (same container as the eMMC and DMA330, E9202 4d). Both regions get priority above the `a6700-soc` catch-all; with the
  property off the old log-only behaviour and boot head are unchanged (regression control).
- **Registers.** `+0x04` bit 0 = hold: write 1 resets `status` (`+0x34`) to 0 and stops the job; write 0 after a hold starts a job (clear the
  input buffer, `running = 1`). `+0x0C` pages, `+0x10` destination, `+0x24` bit 0 abort, `+0x28/+0x2C/+0x30` plain storage, except that
  a write to `+0x30` is the acknowledge: deassert the IRQ. `+0x34` is read-only status. Any other offset: read the stored value (zero) and
  log it.
- **Input window.** Accept 1, 2, 4 and 8-byte writes (PL330 bursts); keep a running stream position per job; the window offset must equal
  `position mod 0x10000`, otherwise refuse (log with guest PC and stop, per the root fail-closed rule) rather than reorder. Reads of
  the window: refuse.
- **Decode.** Reuse the A6400 `cxd90045_ldec_lz77_decode` (E0657-verified, `sony_a6400.c`; identical in `sony_a7c.c`) or the equivalent
  `lz77_stream` of `cxd90014_ldec.c` (it also reports "chunk incomplete" without failing, which is the right behaviour for a
  streamed input). Do not copy the Python `inflate_block`.
- **Completion** (assumption carried from the A6000 model): when whole chunks have been decoded and the output length is more than
  `(pages - 1) * 4096` and at most `pages * 4096`, write the output once to the 32-bit destination **through the DMA view** (not
  `sysmem` directly: the driver programs the low 32 bits of a DRAM address, like the SDHCI/DMA330 descriptors, so the device needs the
  `a6700.dma-view` alias at 0 with `dram_lo`), set `+0x34 = 1`, raise the IRQ. Malformed stream: do not fabricate `+0x34 = 4`; log
  and stop (the guest would otherwise see a fabricated EIO). 
- **Receipts.** `model.log` lines per job: pages, destination, input length, decoded length, SHA-256 of the output and the first
  PL330 program of the job (confirms the `{len, src, dst}` assumption).
- **Out of scope.** Cache maintenance (no effect in QEMU), `+0x00` semantics, abort mid-DMA, concurrent jobs (the driver serialises
  with `hw_ldec_lock`).

## 5. Implementation plan (10 lines)

1. Port `cxd90014_ldec.c` to `emulators/qemu-a6700/hw/misc/a6700-ldec.c` against the QEMU 10 headers (`hw/sysbus.h`), replacing its decoder with the A6400 `cxd90045_ldec_lz77_decode`; license header and provenance as in the A6000 overlay.
2. Add the machine property `ldec=on|off` (default off) in `sony-a6700.c` and `install_machine.sh`/`build_qemu.sh` file lists (orchestrator-owned files: propose the diff).
3. Map regs at `0xF1055000`, wire the IRQ to GIC INTID 224, map the 64 KiB input window at `0xFC000000` in `sysmem` (priority above `a6700-soc`).
4. Window write handler: sizes 1..8, strict `position mod 0x10000` check, refuse + stop with PC otherwise; hold/start via `+0x04`, ack via `+0x30`.
5. Completion rule from section 4; write the output through the `a6700.dma-view` alias; set `+0x34 = 1` and raise the IRQ; no fabricated error status.
6. `model.log` receipt per job (pages, dst, in/out length, SHA-256); first-job PL330 program logged to confirm `{len, src, dst}`.
7. Before building: run the section 3 measurement (gate `Lz77Decoder::decodeImpl` + `unimp`) to decide whether the device is on the M0 path; keep it off the critical path until the CP stall (E9404/E9415) is solved, because the stall is upstream of any decode.
8. One observer-free run from the ladder rung with `ldec=on` and the gate; expected next-row record: first `decodeImpl` hit, then a PL330 program with `dst = 0xFC000000`, then the model.log job line, then `hw_ldec_wait` returning 0.
9. Focused test only if it is meaningful: a decode of the six `image_02` chunks above against the device's decoder (no Python twin of C logic; compare the C decoder output to the repository Python reference on a fixture under `artifacts/tests/`).
10. Record as an E-record (new contract + build + run): inputs with SHA-256 (`ldec.ko` `7663d343...`, `libObj.so`, the atlas), the machine option, the control run with `ldec=off`.

## 6. Search log

- Modules: (1) GPL Kconfig/defconfig/Makefile; (2) vmlinux strings, kallsyms, ksymtab, module import lists; (3) whole-tree and
  `usr_full` greps for each name. Not done: no per-module `.ko` disassembly for the 8 absent ones (there is nothing to disassemble).
- LDEC: (1) `ldec.ko` disassembly with relocations (all functions except the proc dump), (2) A6000/A6400 model sources and E0657,
  (3) libObj disassembly and RTTI vtable resolution, (4) offline decode of atlas chunks with the A6400 decoder.
- Not done (static-only scope): no run with a gate on `0x173ccc`, no `dma330.ko` decode of `dma330_mem_transfer_async`
  (the element layout and the `0xFC000000` window role stay [I]), no byte-level diff against the A6400 `ldec.ko` (not present on
  this host), no decode of the `uxd` container header, no check that every `.uxc` payload is LZ77 (only six chunks of one file).
