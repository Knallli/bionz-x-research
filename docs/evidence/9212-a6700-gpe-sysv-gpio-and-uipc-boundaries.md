# E9212 ILCE-6700 GPE S-FIFO, SYSV line 69, GPIO/FUSB polling and the UIPC 0x86F transport boundary

**Superseded in part (E9448):** the key-table record layout of section 7 is retracted. `input.ko` reads the records from blob offset 0x18 (`0x7429C` in `Backup.bin`, not `0x742B0`): `+0x04` source (1 ADC, 2 GPIO, 4 FRONT, 7 VGRIP), `+0x08` ADC index or GPIO port, `+0x0C` GPIO pin, `+0x10` active level, `+0x14`/`+0x18` band, `+0x24` key code. The bands themselves are unchanged (ADC unit 0 port 0).

Date: 2026-11-28. Static analysis and emulator contracts only; no camera, no `/dev/mem`, no
physical SD or USB access. Supersedes the unverified working notes `verify-intid69.md`,
`verify-queue86f.md`, `cross-body-inspiration.md` and the model notes under the git-ignored
`artifacts/a6700-boot/analysis/` directory. All QEMU claims below are contracts derived from
guest code unless a receipt is named; none is a hardware measurement.

## 1. Scope and result

The seven hand-off reports left three conflicts open: whether INTID 69 has one or two sources,
whether the post-`GpeInit` wait is the S-FIFO SP sync or UIPC queue `0x86F`, and whether the
`0xF102E010` polling is an unknown SoC block. This record resolves them:

1. **INTID 69 has exactly one source**: the SYSV status/enable pair at `0xF3402000 +0x00/+0x08`.
   `0xF3410000` does not exist in the a6700 firmware or device tree; INTID 70 is a separate SYSV
   line at `+0x34`.
2. **The S-FIFO SP sync is the upstream GPE/display wait**, not queue `0x86F`: after the PE-unit
   sync completed, `cglInitSPCRegsMC` queued exactly five S-FIFO words and parked in
   `IntrWaitBitCore(0, 0x10000000)`. The model never set status bit 28.
3. **Queue `0x86F` is independent**: `0x92B4086F` is a public-dispatch UIPC id used only by
   `libObj.so`; `A=320` counts outstanding 0x5E0-byte allocations, not queued messages. The
   intended consumer is the PCIe peer; the local `pciedma.ko`/`pci_ep_zq.ko` transport is missing
   and its IRQs are zero.
4. **`0xF102E010` is GPIO port 17 RDATA**, read by the FUSB/OTG VBUS path through
   `gpio_get_data_bit(17, 12/11)`. It starts at 0.758 s, before LIRO, and is a normal timer-paced
   status poll, not a readiness wait or an unknown block.
5. **The a6700 key table is legible**: BK4 unit `0x01120000` contains the ADC ladder records;
   the first five bands match the a7c port-F ladder and prove a 10-bit scale. `0x3FF` is therefore
   a derived released value, not an a6400 copy.

## 2. Inputs and identities

| Input | SHA-256 |
| --- | --- |
| `artifacts/a6700-boot/vmlinux.bin` | `bf878384f09ac2fc7ca5cd673e7ededb803a214f3fb410e19102ce575d6b16da` |
| `artifacts/a6700-boot/av-cam.bin` | `d31bdf03e736da47a1195170e8a72a00a3559ee594ac99799e070d5fa30080ad` |
| `artifacts/a6700-boot/cxd90057.dtb` | `c5735ad9c6da8c48fb24eeee0bb743d07c486a47d5db19bef13b5eaea24ad280` |
| `analysis/usr_full/kmod/liro.ko` | `b4bd80cc614751e0092ee19e89cb90632db580bc01f23f1a1df23544e9b10186` |
| `analysis/usr_full/lib/libgpe.so` | `f2d0ab0b6c2c2b07805f53d24ff2cdffc375dd5c773454586aaefb8e6f8db141` |
| `analysis/usr_full/lib/libObj.so` | `a8103e850d638df2939536fb1a2fcc041320920aa3c024f7db48bc4b5b07b8a9` |
| `analysis/usr_full/kmod/osal_uipc.ko` | `efae90e636878d50598146d84b40377ef6c01338e6ad2d08254ab672d8ce881b` |
| `analysis/usr_full/kmod/pcie-if.ko` | `26f376a9025f0b56b5ede7ebabdbf5dd8a5235d6627abe2abfd1430e2af578bc` |
| `artifacts/a6700-boot/run/fat/Backup.bin` | BK4 preset used for the key-table decode |
| `analysis/run-post-gpe-2/` receipts | `cmd_USTAT.txt`, `cmd_INT1/2.txt`, `cmd_TW.txt`, `cmd_STK.txt` |
| `analysis/run-hwt-clean-1/summary.txt` | 5 S-FIFO words, 2 `0xdecaface` |
| QEMU machine | `emulators/qemu-a6700/hw/arm/sony-a6700.c` at integration base `2dd26d4` |

Ghidra headless MCP 7.1.0 (`a6700-headless`) was used read-only: `/av-cam-a6700-v2.elf`
(base `0xffffffc001000000`), `/liro.ko`, `/libgpe.so` (base `0x100000`) and `/vmlinux.bin`
(linear file-offset image base `0xffffff8008080000`). No program was renamed, imported or saved.

### 2.1 Working receipts and what is git-ignored

The repository's `/artifacts` tree is git-ignored (`.gitignore` line 19), as are the proprietary
binary formats (`*.bin`, `*.img`, `*.raw`, `*.ko`, `*.so`, `*.elf`). That is appropriate for the
camera-derived images, QEMU overlays, large logs, Ghidra tooling and local build trees, but it also
means the working notes and raw receipts for this record are not in a fresh clone. They are not
"irrelevant": they are the provenance behind the tracked claims. The small notes were copied into
the main checkout's `artifacts/a6700-boot/analysis/` and are hash-pinned here; the multi-hundred-MB
logs and raw overlays remain local only.

| Local receipt (git-ignored) | SHA-256 |
| --- | --- |
| `artifacts/a6700-boot/analysis/verify-intid69.md` | `50afa320ab542ff4d48e7bec69d72f100773825911affa50039561ee8f3a7f3b` |
| `artifacts/a6700-boot/analysis/verify-queue86f.md` | `61800c0991424f1228209df79dbb3e548950c36113fb02f4a5afc395892fb5a9` |
| `artifacts/a6700-boot/analysis/cross-body-inspiration.md` | `d4ff1af4d5cd225f4eb5082ec0dcbfe74e1efb85e2bec411951997fe7456da3b` |
| `artifacts/a6700-boot/analysis/sfifo-implementation.md` | `3cf3464f07b21188d3e0658f1125a3baf3e43502c2aa3a63e6ea4115ef7b7fba` |
| `artifacts/a6700-boot/analysis/sysv-clock-implementation.md` | `9b268cbc59dc74a4702b46bb4d1864152e4fd04022002de73547d858bdf7ce54` |
| `artifacts/a6700-boot/analysis/adc-reset-implementation.md` | `eb1cb3b1e13420d5b577ed8dce4e57b244d4a569f3a2f00363a2b43b79ae8aa9` |
| `artifacts/a6700-boot/analysis/gpio-model-implementation.md` | `aa65606d7584f968f3afa965c90619aa90113ac9784355393692baa66a0bad96` |
| `artifacts/a6700-boot/analysis/crypt-emmc-implementation.md` | `0acc7dfe794e10956660124de8a361fbe3deb7f190b1276e0e524d6d7e32033e` |
| `artifacts/a6700-boot/analysis/crypt-gated-3-results.json` | `66ccc572d45e945fdc80bcb8ca20a16209fbb4dea071017b3f3ae93cbef6c32f` |
| `artifacts/a6700-boot/analysis/crypt-default-3-results.json` | `65fac0621fa6d3d4db4737929a1cf04f1d77fddee58be7ecd71e40dfe1588e53` |
| `artifacts/a6700-boot/analysis/crypt-final-2-summary.txt` | `798ace1ffd6c1ef317a32f9e02163de8061fd412021b2e2574ac5ead29d82bd2` |
| `artifacts/a6700-boot/analysis/sfifo-runtime.md` | `536cf1135a9e4c25ac8046d2f441d459c9b4d0d04b2fd375ae26ea069460f91f` |
| `artifacts/a6700-boot/analysis/sysv-adc-gpio-runtime.md` | `91f13e2d7d6267c2c49f8b4453ca792d1c8b096e4ea9c42208e362f7bea9c261` |
| `artifacts/a6700-boot/analysis/sysv-enable-static.md` | `6a47c147985e2c363510d6a89aa4601c4cb38a0545191dc990598c7190d608a9` |
| `artifacts/a6700-boot/analysis/sysv-model-review.md` | `e2cda6c6d022177e4163e531225511cba5b1f8de1166129108ce20c06d03850a` |

The raw `emmc-full.img`, `av-cam.bin`, `vmlinux.bin`, `initrd.img`, `cxd90057.dtb`, QEMU overlays
and `unimp.log`/`uart0.log` receipts are not listed because they are large or camera-derived; their
identities are pinned in the input table above and in the cited receipts. A fresh clone can read the
tracked record and reproduce the static checks from the published hashes, but not the local camera
images.

## 3. INTID 69 and the SYSV block (one source)

[O] liro `ena_int` (`0x1019a8`) writes `0xFFFFFFFFF13A1108` for INTNO 69 and `dis_int`
(`0x1019d0`) writes `0xFFFFFFFFF13A1188`: GICD_ISENABLER2/ICENABLER2 bit 5. INTNO is therefore
the GIC INTID, not a Linux virq.

[O] The a6700 DTB has no SPI 37 node and no `0xF34xxxxx` node; the line is enabled and acked by
firmware. Av-cam's 58-entry handler table at `0xffffffc001bd8e08` maps 69 to
`0xffffffc0011b6280` and 70 to `0xffffffc0011b4d8c`.

[O] Handler `0xffffffc0011b6280` first call writes `+0x2000 <- 0x100`, clears/enables PIC 0x20,
reads `+0x2008`, sets bit 8, logs `ENA_CAMV_INT`, then calls **`dis_int(0x45)`**. Task 2
`0xffffffc0011b5b60` calls `clr_pic(0x45)` then **`ena_int(0x45)`**; it is the line enabler.
The earlier display report's "handler calls `ena_int`" was a thunk-label error.

[O] The accessor `FUN_129d9ec` computes `offset - 0x0CC00000`; `+0x2000` therefore reads
`0xFFFFFFFFF3402000`, not `0xF3410000`. The av-cam register table at `0xffffffc0013868e8` lists
`0xF3402000/0x26c`; it has no `0xF3410000` entry. The only `0xF3410000` values in the tree are
64-bit user VAs in `appFw.so`. INTID 70 is a second SYSV line at `+0x34`, not a second device.

SYSV register contract read by the guest:

| Offset | Contract |
| --- | --- |
| `+0x000` | bit 8 status, W1C |
| `+0x008` | bit 8 source IRQ enable |
| `+0x010` | state bits 0..1 |
| `+0x028` | flags; bit 0 field parity |
| `+0x03c` | signed 21-bit period, unit unknown |
| `+0x070` | bit 31 start/toggle; plain storage in the initial model |
| `+0x084` | write 1 start strobe |
| `+0x094` | 16-bit phase/line |
| `+0x108/+0x10c` | 64-bit free-running counter, low 24 bits used |
| `+0x110` | frame parameter storage |

[O] `FUN_12a28ac` reads `+0x2108`, `+0x2094`, `+0x2108` again, `+0x2028` and `+0x2010 & 3`.
[O] All 11 literal `+0x2108/+0x210c` sites in av-cam read the counter; none writes it.
[I] The counter free-runs after the generator starts; the exact start condition
(`+0x84`, `+0x70` bit 31 or `+0x110`) is not proven.
[A] The a6700 frame rate and the unit of `+0x3c` are unknown; the a6400 33,367 us VPH value is not
used.

## 4. 0xF102E010 is GPIO port 17 RDATA

[O] The Sony GPL tree defines `CXD900XX_GPIO(x) = 0xF101D000 + 0x1000*x`, `GPIO_INT = 17`, and
`GPIO_RDATA = 0x10`; port 17 is therefore `0xF102E000`, and `0xF102E010` is its RDATA.

[O] The vmlinux FUSB VBUS readers at `0xffffff80082d2908` and `0x82d2950` call
`gpio_get_data_bit` with `w0=0x11`, `w1=0xc`/`0xb` (port 17, bits 12/11). The helper at
`0x8277598` loads the per-port base from the table at `0x862b600`, adds `+0x10`, reads the word
and extracts the bit. The first read is at guest 0.758478 s, before the shell and before LIRO
(9.58 s), and the reads continue at roughly 276/s because QEMU returns 0 (`FUSB_VBUS_OFF`).

[O] The GPL platform table registers the same page twice: `gpio_p17` and FUSB `usbgpio`
(`FUSB_CH0_IO_BASE = 0xF102E000`). The FUSB `gpioint` block is port 19 at `0xF1030000`,
outside a 19-page GPIO model (`0xF101D000..0xF102FFFF`). The FUSB driver reads port 17 through
the GPIO API, not through a separate register file; its OTG registers are the DWC3 block.

[O] The 92,458 reads in `run-mmio-hist-1` and the 493 reads in the shorter E9210 run are the same
GPIO port-17 RDATA poll. The source is the built-in FUSB/OTG path, not `input.ko`, not av-cam and
not `usb_portMonitor.ko` (which blocks in `osal_rcv_msg_tmo`). QEMU returning 0 is a correct
"no cable" state; the GPL `udif_usb_otg.c` returns the raw pin and defines `FUSB_VBUS_ON 1`.

## 5. UIPC queue 0x86F is a public-dispatch transport, not a local queue

[O] The OOM line is `oom triggered by qid:0x92b4086f`; the printed row is
`86F 0 0 0 0 1 320 1 0`. The full id is assembled only in `libObj.so` (17 sites), all
`osal_valloc_msg_wait(0x92B4086F, ..., 0x5E0, 1)` sends.

[O] `osal_snd_msg` checks bit 31 and bits 28..30: a public id is passed to the registered public
callback and is never linked into the queue at `q+0x10`. `pcie-if.ko` registers that callback;
the local reply path is the separate queue `0xA18279` (row `279`, `S=1`). `M=0` is therefore
expected, and `A=320` is 320 outstanding allocations (`320 x 0x600 = 491,520 B`) charged to the
queue.

[O] GMSGQ columns decoded from `msgq_dump`/`osal_stat_msgq` (`osal_uipc.ko` `0x5090`/`0x4d08`):
`M` linked pending, `C` receivers/callbacks, `S` sync callback, `B` broadcast, `L` log enabled,
`A` outstanding allocations, `F` sticky allocation-failure flag, `W` sticky wait-for-memory flag.
`F=1` means an allocation failed; it does not mean the queue is full.

[O/I] `pciedma.ko` and `pci_ep_zq.ko` are missing and the PCIe DMA/endpoint IRQs are zero; the
cross-chip transport never completes, so the 320 messages are never freed. The OOM occurs on the
321st allocation at guest 334.98 s and blocks `gps_main_thread` (tid 677) in
`osal_valloc_msg_wait -> vpool_alloc`. This is independent of the GPE/display path.

## 6. S-FIFO SP sync is the upstream GPE wait

[O] `cglWriteSPCReg1MC` (`0x10ec34`) writes `0xb000 | reg<<16 | (count-1)`, the data words and
the optional `0xdecaface` terminator, then `cglWaitIntrOnMC(0x10000000)`, writes S-FIFO `0xd000`
and waits in `IntrWaitBitCore` on OSAL queue `0x820888`.

[O] `IntrWaitBitCore` (`0x115558`) receives on `0x820888` (or `0x820886` for mask `0x800`);
av-cam's GPE0 handler `0xffffffc0012eb988` reads `0xF3090014`, posts `enable & status` and
W1C-acks `+0x10`. The waited bit is **GPE0 core-0 status bit 28 (`0x10000000`)**, not a
`0xF3402000` bit.

[O] In `run-hwt-clean-1` the guest queued exactly five S-FIFO words and two `0xdecaface`
terminators. That matches one `cglWriteSPCReg1MC` (header, value, terminator, `0xd000`,
terminator). It runs after `cglInitPERegsMC` returns, i.e. after the PE-unit sync, and the guest
then parks in `IntrWaitBitCore(0, 0x10000000)`. The PE completion was consumed (`0x888` row
`C=1, M=0, A=0`), and `liro-54` fired once and stayed at 1.

[I] The hardware raises bit 28 when it consumes the S-FIFO `0xd000` sync. The opt-in model sets
that bit after the drain, raises the GPE line only when enabled, and does not execute the SP
register payloads.

## 7. Input key table: BK4 0x01120000 is legible

[O] `Backup.bin` is a valid BK4 preset (`819` subsystems, `37169` properties, data offset
`0x37B60`, data size `0xABEE5`). Subsystem `0x112` has eight properties; unit `0x01120000` is
4632 B at file offset `0x74284`, with a 0x2C-byte `BIN!` header and 64-byte records from
`0x742B0`.

[O] Record fields: `+0x00` band low, `+0x04` band high, `+0x08` debounce ms (10), `+0x0C` = 2,
`+0x10` key code, `+0x14` key value, `+0x2C` reference count. The first five records are:

| Low | High | Key | Value | a7c port `f-0` line |
| --- | --- | --- | --- | --- |
| `0x000` | `0x05B` | `0x1AC` | 1 | `0/ 5b ... key: 1ac-1` |
| `0x05C` | `0x111` | `0x003` | 1 | `5c/111 ... key: 3-1` |
| `0x112` | `0x1B7` | `0x015` | 1 | `112/1b7 ... key: 15-1` |
| `0x1B8` | `0x257` | `0x030` | 1 | `1b8/257 ... key: 30-1` |
| `0x258` | `0x304` | `0x1AF` | 1 | `258/304 ... key: 1af-1` |

[O] The sixth record is `0/0` with key `0x66` and value 1. The top band `0x304` and the
unscaled thresholds prove a **10-bit** ADC; released is above `0x304`, so `0x3FF` is a derived
full-scale released value. It is not an a6400 copy.

[I] Threshold and key bytes being identical to the a7c port-F ladder is strong evidence for the
schema; it is not proof that every a6700 port uses the same table. The record has no port field
and only the first five records are decoded; GPIO pins, polarity and the FRONT/VGRIP entries
remain open. The next observer-free check is the guest's own `cat /proc/udm/input table` and
`get` after `input.ko` loads.

## 8. Opt-in models and default invariants

All models are default-off; `-machine sony-a6700` without the new options retains the previous
read-zero catch-all behavior and the existing `gpe-execute`/`hwtimer-irq`/`adc-complete` options.

| Model | Option | Local commit | Contract |
| --- | --- | --- | --- |
| GPE S-FIFO | `sfifo-complete=on` | `d35a86e`, `c1ad4f7` | Parse `0xb000`/count/data/terminator/`0xd000`; set status bit 28 for core 0 after drain; no SP payload execution |
| SYSV | `sysv-clock=on` | `434aae9`, `64a6e4d`, `c8bafe2` | `0xF3402000` register file, 64-bit counter, phase, status/enable bit 8, level GIC input 37; source enable resets to `0x100` (run-derived); tick default 16,666,667 ns is `[A]`, not a verified rate |
| ADC | `adc-complete=on`, `adc-released=<u16>` | `6f03f42` | Result registers `+0x14+4*port` latch `0x3FF` on START for enabled ports; 16-bit access; IRQ 264/265 unchanged |
| GPIO | `gpio-model=on`, `gpio-reset-high=...` | `6f03f42` | 19 ports, DIR/SET/CLR/RDATA/INEN/FUNC/WDATA, qdev inputs, port-17 IRQs, FUSB alias documented; all-low is an explicit active-low hazard |

The S-FIFO model does not execute SP register writes, the SYSV model does not model the
`0xF3400000` clock/reset block, INTID 70, display scanout or a frame rate, and the GPIO model does
not invent a key polarity.

### 8.1 crypt-eMMC write order (separate branch)

[O] QEMU 10.0.0 runs the card-bound ADMA data phase inside the SDHCI command-register write:
`sdhci_send_command -> sdhci_data_transfer -> sdhci_do_adma`, and the write branch reads the
descriptor source with `dma_memory_read` before `sdbus_write_data`. The previous a6700 window at
`0xF8000000` was plain RAM, so `emmc.ko`'s command-before-DMA330 order sent the previous
transfer's bytes to the card.

[O] The opt-in `crypt-window-wait=on` model (local branch `fix/a6700-crypt-emmc-write-order`,
commits `620aa18`/`5ae796f`/`e1d3b4c` in the integration branch based on `2dd26d4`) replaces the window with a
64 MiB tracking region, arms on CTRL `+0x0` bit 0 with bit 5 selecting the write direction, and
gates card-bound SDHCI ADMA descriptors until the DMA330 or PIO producer has filled the requested
range. A 10 ms virtual-time bound ends an unfilled transfer with an ADMA error; the default
machine keeps the RAM window and no callbacks. The SDHCI hook is a Python patch applied by
`install_machine.sh`.

[O] Receipts: `run-crypt-fix-final-2` (observer-free 200 s boot, pre-refactor binary) leaves four
differing sectors; `nflasha3 0x2C00000` and `nflasha8 0x1D800000` are byte-identical to the base
sector with byte `0x25` OR `0x01`, not 512 zero bytes. `crypt-gated-3` (final binary) writes
`EMMC-CRYPT-FIX-...` to `/system` and `EMMC-CRYPT-SET-...` to `/setting`, drops caches, and reads
the exact strings back (MD5 `71fbc720...` and `7b39fe6b...`); the strings sit in the file data
clusters. The `crypt-default-3` control still zeroes both boot sectors, returns garbage for both
files, and places the `/setting` string in an unrelated FAT-area sector. The final binary's
observer-free `run-crypt-fix-final-3` was stopped by its 200 s wall bound at guest 14.44 s while
the copied QEMU tree was still printing GIC/PL330 debug instrumentation; it is not counted as a
completed full-boot check. The interactive final-binary probe and the pre-refactor full boot are
the receipts above.

[I] The gate assumes the producer writes its range in ascending order; `filled` is a high-water
mark, not a bitmap. Only the ADMA path is gated; SDMA/PIO are not. The window VMState carries the
full 64 MiB buffer, and cross-version migration of the callback pointers is not claimed.

## 9. Runtime verification

The model runs are observer-free, fresh-qcow2 and marker-driven; every run stopped on its expected
marker or QEMU exit, not on a fixed long wall. Receipts are under the git-ignored
`artifacts/a6700-boot/analysis/run-*` directories; `sfifo-runtime.md` and
`sysv-adc-gpio-runtime.md` are the working receipts. Acceptance criteria and results:

- **S-FIFO: PASS (`run-sfifo-1`).** At guest 9.6 s the model logged 7 `sfifo SP reg` sequences,
  8 `core 0 SP-sync complete, status |= 0x10000000`, 9 `irq core0=1`, 37 queued words and 15
  terminators. The first sequence is `SP reg 0x1`, data `0x1fff1fff`, terminator,
  `+0xc <- 0x10000000`, `0xd000`, terminator, sync completion; the later registers are
  `0x3,0x4,0x5,0x6,0x7,0x7`. This corrects the earlier review hint: the first register is
  `0x1`, matching the static table; `0x6` was a later sequence. The guest leaves the first
  `IntrWaitBitCore(0, 0x10000000)` wait. The historical default `run-hwt-clean-1` has 5 queued
  words, 2 `decaface` and no `SP-sync complete`/status bit 28.
- **SYSV: PASS after the reset-enable fix.** The unmodified combined run and the
  `+0x000/+0x008` diagnostic showed zero guest writes to both registers through guest 14.48 s,
  so the source enable was the blocker. Presetting the model's `enable` to `0x100` at reset
  (commit `c8bafe2`, run `run-sfifo-sysv-fix-1`) produces exactly one `liro-69` interrupt
  (`69: 0 0 1 0` on CPU2) at both the 9.63 s and 14.43 s reads, with no storm. The guest then
  writes `+0x000 = 0x100` (W1C ack) and `+0x008 = 0x100` exactly once each; handler
  `0xffffffc0011b6280` ends with `dis_int(0x45)`, which explains the stable count. The UART
  `INT_SYSV_TOP/BTM` log is still not observed (its log path is not characterised), but the GIC
  count and the guest's own ack prove delivery. The reset-enable value is a run-derived contract,
  not a hardware measurement; it stays a documented `[I/A]`.
  A 200 us per-tick pulse variant (a6400 VPH precedent) was tested and **reverted**: it lost the
  one-shot bootstrap (`liro-69` 0 at guest 22.99 s, zero `+0x000/+0x008` writes). The held level is
  therefore the only verified variant; a longer held-level run (`run-sfifo-sysv-held-1`) kept
  `liro-69` at 1 through guest uptime 27.90 s with no storm. A later GIC re-enable without the
  handler's `dis_int(0x45)` could still storm beyond that window and remains an open limit.
- **ADC: PASS (`run-adc-1`).** All 24 ports (unit 0/1, ports 0..11) read `03FF`; `unimp.log` has
  15,792 `a6700-pbl-adc ... result -> 0x03ff` lines, 1,318 starts and **zero** `0x0000`
  results. `/proc/udm/input` prints `*** ADC UIPC data ***` with `Ch0/Ch1 Port 0..11 03FF`;
  the correct mode syntax is `echo adc > /proc/udm/input` followed by `cat /proc/udm/input`
  (the proc read takes no argument). No `input:key table size check error` or
  `kbd: osal_send_sync_msg` errors.
- **GPIO: PASS (`run-gpio-1`, `run-gpio-2`).** Default reset: `a6700-gpio17: first RDATA ->
  0x00000000`, port 18 same. With `gpio-reset-high=17.11:17.12`: port 17 first RDATA
  `0x00001800`, port 18 still 0. Both runs have 0 `a6700-soc` accesses at `0x102e010`/
  `0x101d...`, exactly one first-RDATA line per port, and the unchanged FUSB boundary
  `dwc3 f10c0000.usb: failed to initialize core: -19`; the guest reaches `/ #`.
- **Defaults: option off.** SYSV has 0 `a6700-sysv` lines; ADC has 0 `a6700-pbl-adc` lines;
  GPIO has 0 `a6700-gpio` lines and 126 old `a6700-soc ... offset 0x102e010` catch-all reads.
  The historical S-FIFO default is `run-hwt-clean-1` as above. No new default run was fabricated.

Every log produced for these checks is <=3.7 MB; no QEMU process was left running.

A combined build with all five options (`gpe-execute,hwtimer-irq,sfifo-complete,sysv-clock,
adc-complete,gpio-model,crypt-window-wait`) compiles and boots to `/ #` at guest 5.382499 s
(`run-integration-smoke-1`, binary `370bdca5fed14a116654472844a0d4a191a3b564a5301510f0a7fb514e6ca982`);
it is a wiring smoke, not a replacement for the per-model receipts above.

The same set also builds from a **pristine QEMU 10.0.0 tarball** after the portable build-script
fixes (no GNU `sed`/`nproc`, `--disable-pvg` for the macOS 27 SDK) and boots to `/ #` at guest
5.382499 s (`run-integration-fresh-1`, binary
`1445db50dd9e1b8a8a0e68c81f0c0efe25f4f5d3ae3345c1e3223e8769e146fc`). This validates the
`install_machine.sh`/SDHCI patch chain on a clean tree, not just the pre-patched build tree.

## 10. Assumptions, failures and limits

- The SYSV tick default is an explicit placeholder; the a6700 frame rate, the `+0x3c` unit and
  the counter start condition are unknown.
- The SYSV `+0x008` source enable is reset to `0x100` because the guest writes neither `+0x000`
  nor `+0x008` before the first interrupt; this is a **run-derived contract**, not a hardware
  measurement. With it, one `liro-69` arrives, the guest acks `+0x000=0x100` and writes
  `+0x008=0x100`, and handler `0x1b6280` disables the line, so the count stays 1; no storm was
  observed through guest uptime 27.90 s. The held level can storm if a later re-enable is not
  followed by the handler's `dis_int(0x45)`; that was not observed but is not ruled out. A 200 us pulse
  variant lost the one-shot bootstrap and was reverted. The UART `INT_SYSV_TOP/BTM` log path is
  still uncharacterised, and the tick rate, `+0x3C` unit and real start condition remain unknown.
- The S-FIFO model acknowledges the sync but does not execute the SP payload; it is a completion
  contract, not an SPC model.
- The GPIO all-low default is hazardous for active-low keys; `reset-high` is an operator input,
  not a decoded key table.
- The UIPC 0x86F finding depends on the current `pci-if.ko`/`libObj.so` identities and on the
  missing PCIe modules; a future transport model can change the allocation behavior.
- The key-table decode covers the first five records only; the port/class and GPIO/FRONT entries
  are not claimed.

## 11. Repeatability

```sh
# S-FIFO: observer-free a6700_run, stop on the first completion + next reg marker
python -m tools.research.a6700_run artifacts/a6700-boot/analysis/run-sfifo-1 \
  --machine-opts gpe-execute=on,hwtimer-irq=on,sfifo-complete=on --unimp

# SYSV/ADC/GPIO: marker-driven serial shell, <=90 s hard bound
python artifacts/a6700-boot/analysis/post_gpe_min.py artifacts/a6700-boot/analysis/run-sfifo-sysv-1 \
  --opts gpe-execute=on,hwtimer-irq=on,sfifo-complete=on,sysv-clock=on --plan sysv --wall 90
python artifacts/a6700-boot/analysis/post_gpe_min.py artifacts/a6700-boot/analysis/run-adc-1 \
  --opts gpe-execute=on,hwtimer-irq=on,adc-complete=on --plan adc --wall 90
python artifacts/a6700-boot/analysis/post_gpe_min.py artifacts/a6700-boot/analysis/run-gpio-1 \
  --opts gpe-execute=on,hwtimer-irq=on,gpio-model=on --plan gpio --wall 90
```

The default control is the same command without the new option; for S-FIFO the historical
`run-hwt-clean-1` default receipt is used (the branch only changes the opt-in path). Guest
commands use the observer-free serial socket shape; no gdbstub or single-step. The full offline
suite is `python -m unittest discover -s tests -q` from the repository root. The recorded run on
2026-11-28 with Python 3.15.2 on macOS was **2899 run, 367 skipped, OK** on the `2dd26d4`
integration base; this is the current recorded count, not the older 2875/2879 snapshots.
