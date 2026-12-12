# E9867 — Survey of the sibling simulators and the Sony GPL kernel as model references for the CP/AP devices: what matches the a6700 contracts, what does not exist anywhere locally (doorbell stage, MTG `0x9A0`, VPH scan-out ports), and the ranked port list

**Date:** 2026-12-12 · **Round:** E9867 · **Type:** static survey (read-only; no runs, builds or tracked edits) · **Repo:** research

## Question

SOLVER_PLAYBOOK section 3a asks for a cross-check against the other simulators and the vendor kernel before a model is written. For the three models of E9865/E9866 (SIO, event-router/VPH timers, doorbell) and for the unmodelled registers of run `e9866-m2-vph-timing-130k`: which contract already exists elsewhere, what agrees with the a6700 firmware, and which sibling files can be ported?

## Inputs and tools (identity)

- Emulators checkout `qemu-a6400/qemu-overlay/hw/misc/` (`cxd90014_sio.c`, `cxd90014_evsel.c`, `cxd90014_vph.c`, `cxd90014_gpio.c`, `cxd90014_adc.c`, `cxd90014_sa.c`, `cxd90045_tpu.c`, `cxd4115_timer.c` and others), `qemu-a7c` and `qemu-a7rm3a` overlays and docs, `src/a6400/devices/cxd90045_peripherals.py` (E0526/E0527), the Sony GPL kernel `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel`, upstream QEMU 10.0.0 `hw/ssi`, `docs/RELATED_REPOSITORIES.md`, `bionz-x-research/Sony-PMCA-RE`. Notes: `notes/e9867/other-simulators-survey.md`, `port-list.md`, `unmodelled_cp.txt`, `unmodelled_ap.txt` (git-ignored).
- Every sibling contract is that project's own reverse engineering (a5000 lineage, `Oein/a5000-emulator` headers cited), so it is a lead, not vendor truth (AGENTS section 5). Only the Sony GPL tree is vendor code. The a5000 `RE_*.md` documents named in the model headers are not available locally.

## Observations: what matches

- [O] SIO: `cxd90014_sio.c` is register-compatible with the a6700 CP block on every offset decoded so far: +0x00 bit 29 start/done, bit 25 error, bits 31/30 clear-IRQ / clear-error strobes (value masked `0x1FFFFFFF`, so not stored), +0x04 mode, +0x0C = (len-1)<<24, +0x10 = `0x01000000` enable, +0x100 shared window. It differs in base `0xF2405000`, stride 0x200 (a6700: 0x1000), channel count (5; a7c 6) and IRQ numbers (201+ch), and it completes instantly, ignoring the divisor words. The Sony GPL platform table gives the AP side the same base and stride (`SIO_IO_BASE(ch) = 0xF1005000 + 0x1000*ch`, 3 channels, IRQ 261+ch); the CP uses INTID 444+ch. No SIO register or bit names exist in the GPL tree [O-neg] (the udif sio driver is proprietary). a7c bring-up: with a shared TX/RX buffer and no peer the CPU read its own request back (error 9); answering zeros was accepted, which supports 0x00 over an echo as the idle level [I], not proof.
- [O] Event router: `cxd90014_evsel.c` has the identical register map and semantics to the a6700 CP event-router unit (+0x04/+0x08/+0x10 status/clear/enable, +0x20+4k counter latched at the event, +0x40+4k source, +0x60+4n mode, +0xF4/+0xF8/+0xFC, +0x110+8k arm, +0x114+8k compare against the counter, counter +0xE0): the same Sony IP. It fires a past target at once; the firmware note for unit 0 says a passed value waits for the 32-bit wrap ([U] which is right). The Sony GPL `drivers/misc/hwtimer.c` and `cxd_timer.h` independently show compare-against-free-running-counter semantics at about 1 MHz for the CPU-side timer IP (offsets differ), so they support the semantics, not the register map. The "1 MHz" of the a5000 model is an [?] derived from the same 0x104A step, so it is one shared inference, not two.
- [O] GPIO: `cxd90014_gpio.c` equals the Sony GPL `gpio-sn.h` register layout (same IP; a6700 stride 0x1000 against 0x100); the model pulses on every pin edge, an a5000 convention [A], not a hardware contract. GPL `gpio.c`: port 17 pins map to IRQ 88+bit, so P17.4 = INTID 92 (matches); the GPIO block has no interrupt mode/edge/polarity register, so the trigger type is a GIC setting.
- [O] Other compatible blocks (offset-by-offset table in `port-list.md` section 3): ADC (`cxd90014_adc.c`; the a6700 CP and AP firmware writes and the AP `a6700-pbl-adc` model agree), TPU counter at +0x14 (`cxd90045_tpu.c`; same family with differences), IDT SA (`cxd90014_sa.c`, skeleton; seven interrupt banks and +0x00C command are a6700-specific), PBL timer (`cxd4115_timer.c`; the GPL header `cxd_timer.h` disagrees with the sibling comment on bit meanings and is authoritative).

## Observations: what does not exist locally

- [O-neg] Any AP/CP mailbox, bell or doorbell model in any other machine; any GPL doorbell helper or GPIO toggle-to-pulse stage (the GPL `pciedma` DMAWR/DMARD doorbells are the DesignWare eDMA ones, unrelated). Pure wiring of a CP toggle into a rising-edge GIC input would give one edge per two toggles, so "one toggle -> one edge" (E9864) needs an edge-to-pulse stage that no document confirms.
- [O-neg] MTG `0x9A0` / VPH_PNL clock source (54 MHz is [I], E9648): no hit in `drivers/udif`, `drivers/misc`, the DTs. `cxd90014_vph.c` (VPH at `0xF3440000`, SYSV `0xF3402000`) matches only the status offset +0xA0 (never raised in that model); its AIF DMA channels and SYSV counter are absent from the a6700 `0xF42A0000` list: similar family, different instance/generation, no source for +0xA4/+0xA8 or the scan-out ports.
- [O-neg] Lens/Bonobo (`cxd90045_lens.c` is UART1/PL080, not SIO), audio (`cxd90045_audio.c`), I2C (`cxd90045_i2c.c` is a different IP; QEMU 10.0 has no DesignWare I2C), JPEG encoder register contract, camera front-end models (a6400 addresses): not portable now.
- [O-neg] Sony-PMCA-RE and `docs/RELATED_REPOSITORIES.md` contain no SIO/VPH/event-router/doorbell register material.

## Corrections the survey made to the E9865/E9866 models

(SIO) bits 31/30 should be write-only strobes, bit 25 cleared by a bit-30 write, idle default 0x00 (applied in E9865, commit `116a8ea`). (Event router) the compare/latch model is the a5000 contract verbatim (applied in E9866).

## Ranked port list (<= 10; `notes/e9867/port-list.md` section 6)

| # | Item | Source | Prio | Default |
|---|---|---|---|---|
| 1 | SIO strobe/error/idle semantics | `cxd90014_sio.c` | P0 | opt-in until the blocker clears |
| 2 | CP PBL ADC `0xF1040000/0xF1041000` | AP a6700 ADC + `cxd90014_adc.c` | P0 | default on (`cp-adc`) |
| 3 | PBL TPU counters `0xF100F000/0xF1010000` | `cxd90045_tpu.c` | P0 | default on (`cp-tpu`) |
| 4 | IDT SA `0xF3590000` | `cxd90014_sa.c` | P0 | opt-in (`cp-idt-sa`) |
| 5 | Generic register storage for the F48A/F4810 pages | `cxd90045_camcore.c` (pattern) | P1 | default on |
| 6 | Event router unit 1 | `cxd90014_evsel.c` | P2 | default on (the note calls it `cp-evr1`; built as `cp-evsel-u1`) |
| 7 | AP SIO ch0..2 as a shared device | `cxd90014_sio.c` | P2 | default on |
| 8 | JPEG encoder/ARW | `cxd90045_jpeg.c` | P2 | opt-in |
| 9 | Lens/Bonobo peer | `cxd90045_lens.c` (protocol only) | P2 | opt-in |
| 10 | DesignWare I2C | none | P2 | default on |

Option rule used: a hardware model with a firmware- or sibling-derived contract is default on with `=off`; anything that fabricates peer data or replies is opt-in. Items 2 to 6 were built in E9870.

## Unmodelled registers in the survey run (CP, `e9866-m2-vph-timing-130k`, 176 registers)

Largest groups by 4 KiB page: `0xF5412000` +0x010 R22056; `0xF4810000` 13 registers (R9160 at +0x180, config writes through byte-copy helpers `0xBEF612/0xBEF618`, no static decode); `0xF48A1000` R5517; `0xF48AB000` R5514; `0xF100F000` and `0xF1010000` +0x014 R4600 each (`pbl_tpu_get_data`, zero measurement); `0xF3590000` +0x084 R2756; `0xF1250000` +0x0C0 R2755; `0xF128C000` R1838; `0xF48A2000` 133 write-only config registers. Event-router unit 2 is modelled (+0x110 W38559, +0x114 W19280). The global control page `0xF4930000` +0xE4..+0xEC is not touched. AP: the only undecoded source is `a6700-pcie-phy` +0x270 (about 54000 writes, 80000 reads, a PCIe PHY model gap).

## Assumptions

- [A] "Same IP" is judged by offsets and bit positions, not names. [A] The port-list stride/INTID guesses (for example the TPU one-channel-per-0x1000 layout) are [A] until a firmware path reaches the other registers.

## Failures and gaps

- Not available locally: SIO bit definitions of the `0xF1005000` block, ack self-clear, bits per word, idle MISO level, MTG VPH_PNL clock and register, VPH `0xF42A0000` scan-out ports, any bell stage, the a5000 `RE_*.md` documents and the upstream CXD90057 material (not checked out).
- No run; the port list is a plan, not an observation.

## Repeatability

Static reads of the named files; re-reading the same paths reproduces the table.

## Next boundary

Build items 1 to 6 (E9870). Remaining open and not portable: doorbell stage (F31-H7 stays open), MTG/VPH scan-out ports, Bonobo peer.
