# E0820 — ILCE-7RM4A 1.13 in QEMU `sony-a7rm4a`: a full shutter press writes a well-formed `DCIM/100MSDCF/DSC00001.JPG` (9504x6336 MPO with 1616x1080 preview and EXIF thumbnail) to the card, once the ZMA1 JPEG options, the PRC model, a 9504-pixel `tanz_sort` bound and an opt-in CAIF capture-sync fix are in place

Date: 2026-12-02. Offline only: QEMU on a Linux host, boot inputs built from the public 1.13
updater (E0812). The updater was read as data and never executed. No camera, physical SD card or
USB device was involved. Continues
[E0819](0819-ilce-7rm4a-still-capture-chain-completes-write-not-issued.md), whose capture chain
completed but wrote no file, and updates C818.

Labels: [C] confirmed by a run receipt, disassembly or test, [I] inference, [A] assumption.

## 0. Short answer

1. **[C] The stock firmware writes the picture.** With the E0819 recipe plus `ZMA1_STARTUP=1
   ZMA1_JPEG_FILL=1 ZMA1_JPEG_DECODE=1 CLKRST_MODEL=1`, the `tanz_sort` bound raised to 16384 and
   `CAIF_CAPTURE_SYNC=1`, a full press ends with `DCIM/100MSDCF/DSC00001.JPG` on the card about
   6 min (wall) after the press. **With the frame-length fix of item 6, 12/12 runs write
   the file** (p1–p6 with a hard-coded test edit, f1–f6 with the final build; sec. 3). The previous build wrote it in 7/8 runs (c48–c55); the eighth (c53) received
   every capture frame and then the guest kernel Oopsed. Item 6 and sec. 5 give the cause.
2. **[C] The file is well formed.** Baseline JPEG, SOF0 9504x6336, 4:2:2 (sampling 21/11/11),
   MPF with a second 1616x1080 frame, EXIF thumbnail 160x120; all three decode. EXIF written by
   the firmware: `SONY` / `ILCE-7RM4A`, Software `ILCE-7RM4A v35.35`, ExposureTime 30 s, ISO
   12800. **The pixels are the model's synthetic colour bars**, not sensor data: QEMU does not
   develop the RAW. Headers, EXIF, MPO container, file numbering and the FAT write are the
   firmware's.
3. **[C] Why E0819 wrote nothing — two missing completions, not the file writer:**
   - the JPEG coprocessor (ZMA1) was not started; with the a6400 ZMA1 options it encodes all 198
     tanzaku strips (64 + 196 x 48 + 32 = 9504 px) and the 1616x1080 screennail. This body's
     `sabin/sa_zima_startup_zma0/1.bin` are byte-identical to the a6400's;
   - the screennail one-pass then waits `WaitCallbackPrc` for the PRC block (`0xF3040000`, IRQ
     73) and logs `[SDF] WaitCallbackPrc Err 0x400` / `ModuleOnePassScnEncode::Main Err 0x400` /
     `SDF_INTRA_ERR_TIMEOUT`. The existing PRC model (`clkrst-model=on`, E0786) ends it; no code
     change was needed.
4. **[C] `tanz_sort` refused the full frame.** `cxd90014_sa.c` accepted at most 8192 px for the
   assembled width; 9504 was refused silently (runs c31, c32: two `tanz_sort` calls, no output).
   A separate full-frame bound of 16384 (baseline JPEG allows 65535) keeps the 8192 bound for
   single encode/decode ops.
5. **[C] About half the presses stalled before the capture started, from two CAIF timing races in
   the sub-micro link model** (sec. 4). `caif-capture-sync=on` (opt-in, default off, so every
   earlier record keeps its timing) removes them in the runs below.
6. **[C] The c53 kernel Oops came from the model's CAIF frame lengths.**
   av-cam receives each CAIF body at offset 8 of an `osal_uipc` message that it allocates with
   exactly the length in the frame header. For a length L with L mod 32 in 13..20 the write
   runs L mod 32 − 12 bytes past the pool block.
   - The model's `(3,0)` CAP_START (20 B) and `(3,12)` EBC (14 B) are in that window. They
     overrun by 8 and 2 zero bytes into the next block's free-list link.
   - The free list is then cut short or pointed into a block in use, and allocations on the
     CAIF message queue fail. The `osal_uipc` OOM dumper then runs; walking the corrupted
     tables, it Oopsed in c53, w1 and w2.
   - `caif-capture-sync=on` now sends both frames as 24 B. In 12/12 runs the pool stays
     intact, with no OOM dump and no Oops (sec. 5).
   - The real frame lengths are not known.

## 1. Inputs, build and tools

| item | value |
| --- | --- |
| repository | `main` `cb779d1b` + this change (`cxd90014_sa.c`, `sony_a6400.c`, `run.sh`) |
| `qemu-system-arm` | final build (f1–f6): `0b8013af2434b35b…`, 103,715,392 B; c48–c55: `0b6b3b2adff34a7e…`, 103,715,640 B (QEMU 11.1.3 + overlay) |
| boot inputs, `idt_cam.bin`, sub-micro frames, blank card | as E0819 |
| IIF1 model | `-global cxd90045-campig.iif1-model=on` (now on `main`, #1096) |
| JPEG check | local `verify_jpg.py` (`fc25e72b50470145…`): converts the qcow2 overlay, extracts `DCIM` with mtools, walks the markers, decodes main image, MPF frames and EXIF thumbnail with Pillow |

Run plan as E0819 (boot to `DMP_2D_Initialize`, 80 s, dismiss the version notice, insert the card,
70 s, half press, full press), then screendumps every 120 s for 20 min, `sysrq w` and the LOGB
`pmemsave`. `-icount shift=0,sleep=on` throughout. Cards are checked only after QEMU has exited:
a qcow2 read while QEMU runs can look unwritten.

Full recipe (`emulators/qemu-a6400/run.sh` variables):

```
CRCDC_MODEL PCIE_LINKUP DFE_DDR_READY DFE_DDR_LP PCIE_ROOTPORT REAR_CONTROLS (E0816)
PCIE_CARD_READER=1 PCIE_CARD_READER_DEVICE=0x8750+0x8751 IDT_CAM=<idt_cam.bin>
LIVEVIEW_SOURCE=bars EVSEL_LATE_US=500
STILL_CAPTURE=1 FE_DMAC_POLL=1 QEMU_EXTRA_ADD="-global cxd90045-campig.iif1-model=on"   (E0819)
ZMA1_STARTUP=1 ZMA1_JPEG_FILL=1 ZMA1_JPEG_DECODE=1 CLKRST_MODEL=1 CAIF_CAPTURE_SYNC=1      (this record)
```

`ZMA1_JPEG_FILL` and `ZMA1_JPEG_DECODE` were taken over from the a6400 F01 recipe and not tested
one by one on this body.

## 2. The JPEG path on this body [C]

- Main image: 198 tanzaku encodes (ZMA op `0x1900`); `tanz_ready` (`0x1800`) resets the
  accumulated width per pass, so the summed width (9504) is reliable; `tanz_sort` (`0x1A00`)
  assembles the entropy-coded segment of the whole frame.
- Screennail: ZMA op `0x1600`, 1616x1080, sourced from SRAM `0xFF040000`/`0xFF050000` through a
  VFX1 one-pass; the wait (`0x63CBF9AA`) is `twai_flg([obj+0x9c], 0xC000, 20 s)`, bit `0x4000`
  = OK. Its callback is chosen by `0x636D2954` and starts the PRC through `WrapPrcStart`
  `0x636EE3B8` → `0x6379A7BC`; the PRC ISR `0x6379A884` reads `0xF3040004` (bit 1 end, bit 2
  error).
- Thumbnail: op `0x1600`, 160x120.
- The CCNR first pass loses one strip in some runs (ZMA1 restarted with the command already in
  the mailbox) and the firmware retries after its 20 s timeout and then succeeds (`jpeg_encode ok`
  395 instead of 200 in the log); the file is the same size and structure. Not fixed here.
- `[SDF]`/`[jpg]` messages come from a second logger at `0x63C663D0` (r0 = format string).

## 3. Runs with the full recipe [C]

| runs | CAIF model | JPG on card | stall |
| --- | --- | --- | --- |
| c35–c39 | default | 3/5 (c36, c38, c39) | c35 type A at (3,12), c37 type B at (3,10) |
| c40–c43 | EBC gap only (first draft) | 1/2 judged (c42); c43 stopped early | c40 type B at (3,0), c41 type B at (3,5) |
| c44–c47 | gap + heartbeat suppression (second draft) | 2/4 (c45, c47) | c44 type A at (3,2), c46 type B at (3,5) |
| c48–c55 | `caif-capture-sync=on` (this change) | **7/8** (all but c53) | none; c53: guest kernel Oops after the capture frames |
| p1–p6 | as c48–c55, plus `(3,0)` and `(3,12)` sent as 24 B (hard-coded test edit, sec. 5) | **6/6** | none |
| f1–f6 | final build: as p1–p6, through `caif_capture_frame_len()` | **6/6** | none |

Runs c40–c55 ran four at a time (c48–c51 next to the two still-running c45 and c47, six runs
in all), a heavier host load than c35–c39. p1–p6 and f1–f6 ran six at a time; in each six,
two ran under the `fbwatch` TCG plugin (sec. 5).

Previous build (c48–c55), files on the card (checked after QEMU exited):

| run | `DSC00001.JPG` | SHA-256 | recovery edges |
| --- | --- | --- | --- |
| c48 | 1,540,673 B | `49b03841d0d7f897…` | — |
| c49 | 1,540,673 B | `c8f02094a17f878b…` | — |
| c50 | 1,589,825 B | `4767a65c8b43d151…` | 1 SM_REQ re-edge, before `(3,3)` |
| c51 | 1,589,825 B | `7beed4c2eede4583…` | — |
| c52 | 1,540,673 B | `6da246474415f7f6…` | — |
| c53 | none | — | — |
| c54 | 1,540,673 B | `5ba031d2bd585a10…` | — |
| c55 | 1,540,673 B | `cb176627f6a30b08…` | — |

All seven: SOF0 9504x6336, MPF frames 9504x6336 + 1616x1080, EXIF thumbnail 160x120, `SONY
ILCE-7RM4A`, `v35.35`, 30 s, ISO 12800. The 1,589,825 B files are the runs where the CCNR
first pass lost a strip and was retried (sec. 2). c45 and c47 (second draft) also wrote valid
files (1,589,825 B and 1,540,673 B).

c53: all six capture frames arrive and the capture starts (`0xF290E00C` strobe). Then the guest
kernel stops with `Unable to handle kernel NULL pointer dereference at virtual address 00000100`
in `osal_lock+0x6c` ← `get_bsem` (`osal_uipc`), process `uipc_dumper`, and enters the
exception monitor; the screen stays black. Its backtrace runs through `__k_uipc_proc_read` ←
`uipc_oom_thread`. It is not a CAIF stall; sec. 5 gives the cause.

Final build and the p1–p6 test build, files on the card:

| run | `DSC00001.JPG` | SHA-256 | pool at the end (free) |
| --- | --- | --- | --- |
| p1 | 1,540,673 B | `7f4c94fdcff8d4c8…` | 311,808 B |
| p2 | 1,540,673 B | `0914a95a87be3b17…` | 311,808 B |
| p3 | 1,540,673 B | `ac07f9fca9ac2ad1…` | 312,320 B |
| p4 | 1,540,673 B | `d16547be2e63ce67…` | 312,320 B |
| p5 | 1,540,673 B | `1026672ff3ba1414…` | 312,288 B |
| p6 | 1,540,673 B | `96137bfbf61cad11…` | 312,288 B |
| f1 | 1,540,673 B | `9fd7c2d7abf7a680…` | 311,040 B |
| f2 | 1,540,673 B | `82e39f897d0278a3…` | 311,936 B |
| f3 | 1,540,673 B | `0ed0224e14b414b8…` | 312,288 B |
| f4 | 1,540,673 B | `43f3e5649fde8a80…` | 312,320 B |
| f5 | 1,540,673 B | `11e4eb51a3e35bd0…` | 312,320 B |
| f6 | 1,540,673 B | `8fd70e7834f5a5c2…` | 312,288 B |

All twelve: SOF0 9504x6336, MPF frames 9504x6336 + 1616x1080, EXIF thumbnail 160x120, `SONY
ILCE-7RM4A`, `v35.35`, 30 s, ISO 12800. These runs did not keep the QEMU `LOG_UNIMP` log, so
their recovery edges were not counted.

## 4. The two CAIF races [C]

After the press the sub-micro model sends av-cam the capture frames `(3,0)` CAP_START, `(3,2)`
parameters, `(3,10)` ack, `(3,3)` START_END, `(3,5)` CAP_DATA (1544 B) and `(3,12)` EBC (14 B).
Each one raises SM_REQ (P2.5), strobes P0.8 (IRQ 129) every 10 ms until av-cam reads the 8-byte
header on SIO ch3, then av-cam reads the body. In every stalled run one frame is lost, at a
different place each time (`(3,0)`, `(3,2)`, `(3,5)`, `(3,10)`, `(3,12)`), and the capture
never starts (no `0xF290E00C` strobe, no CamCore start).

- **Type A — header taken, body never read.** av-cam takes the header and then makes no ch3
  transfer at all (no slot exchanges either); the model had cancelled its strobe timer at the
  header. In good runs the body follows the header at once, from the same strobe IRQ: the GPIO
  model holds a pin IRQ for 50 us (E0527) and the ISR re-enters while it is high. [I] When the
  guest needs longer than that, the edge is gone and nothing else wakes the link.
- **Type B — header never taken.** The strobe keeps ticking (about 15,000 ticks in c37/c46) and
  av-cam answers each one with a slot-A exchange (`21`/`61` frames) instead of reading the
  header. The cause on the guest side is not identified.
- Both get worse with TCG-plugin probes and host load (E0819 c24–c28, c33, c34) — they depend on
  guest latency, which `-icount sleep=on` does not fix in wall-clock terms.

`caif-capture-sync=on` (`CAIF_CAPTURE_SYNC=1`):

1. after the header, re-strobe every 1 ms until the body read starts (log `body re-strobe`);
2. while a header waits, drop SM_REQ for one strobe in eight (log `header wait, SM_REQ re-edge`);
3. send `(3,12)` EBC 500 us after `(3,5)` CAP_DATA instead of 2 ms;
4. keep the 50 ms sub-micro heartbeat from toggling the shared strobe or SM_REQ while CAIF is
   busy, also when one of its 1 ms pulses was in flight;
5. send `(3,0)` and `(3,12)` as 24 B instead of 20 B and 14 B (sec. 5; added after c55).

In c48–c55 no frame was lost. The SM_REQ re-edge fired once (c50, while `(3,3)` waited: av-cam
took the header right after it, two strobes later); the body re-strobe never fired, so type A's
recovery is untested in practice. Items 3 and 4 alone did not remove the stalls (c44–c47, 2/4); they are
kept because they were in every passing run of the final build, not because each was shown
necessary.

## 5. The c53 Oops: the CAIF receive overruns an `osal_uipc` pool block

### 5.1 What the crash is [C]

`osal_uipc.ko` (from `/usr/kmod`, with symbols) keeps its message pool in one 1 MiB arena
(PA `0x09800000`, kernel VA `0x69800000`, the same in every run). The arena holds:

- per-queue realtime pools;
- the `fblock` pool of 32-byte blocks for messages of at most 20 B;
- the normal `vblock` pool.

When an allocation fails, `uipc_oom()` wakes `uipc_oom_thread`. That thread writes
`/tmp/uipc_stat_kernel.txt` ("oom triggered by qid:…") and copies `/proc/osal/uipc` into it.
While copying it walks the semaphore table (`bsem_dump` → `get_bsem` → `osal_lock`). Table
nodes and semaphore objects come from the same `fblock` pool, are zeroed on allocation and
never freed. So the `0x100` that c53's `osal_lock` dereferenced is a foreign write into a table
node.

### 5.2 Ruled out [C]

- **QEMU device DMA.** A local hook on `address_space_write` / `address_space_map` (`physmem.c`)
  logged every device write overlapping the arena. Checked first with a qtest positive control,
  it logged **0** writes in d1 and d2. A model writing through a host RAM pointer would not
  show there; 5.3 catches the writer directly, and it is guest CPU code.
- **SMP.** `-smp 1` could not be tested. With one CPU the boot did not reach
  `DMP_2D_Initialize` (s1, s2). After 11 min s1 had reached kernel time 0.49 s and had printed
  nothing for 6 min. With four CPUs the boot gets there in about 25 s. The mechanism below
  does not depend on the number of CPUs and needs no race.

### 5.3 The mechanism [C]

`fbwatch` is a local TCG plugin; it is not part of this change. It mirrors the `fblock`
allocator from three points in the module (text base `0x5F045000`):

- `alloc_fblock`'s return;
- `free_fblock`;
- the pool init.

It reports:

- every CPU store into a block on the free list;
- every allocation of a block that is in use;
- every failed allocation.

It also probes av-cam's SIO read at `0x63AA23C8` (called from `0x63AA2776` for SIO ch3) and the
size passed to `osal_valloc` (`0x2958`).

- **av-cam.** Each CAIF frame is received into a message allocated with **exactly the header
  length** (`req = len` in every probe). The body is written from **message + 8**; message
  + 0..7 holds av-cam's own words, e.g. `0x642B5201`.
- **`osal_uipc`.** Both allocation paths return **block + 12** (`add r0, r0, #0xc` at `0x2A8C`).
  A length of at most 20 B gets a 32-byte `fblock`; a longer one gets a
  `(len + 0x2B) & ~0x1F` `vblock`. 8 + L bytes therefore fit only when L mod 32 is not in
  13..20.
- **The model's frames.** The model announces `(3,0)` 20 B, `(3,2)` 96 B, `(3,10)` 10 B, `(3,3)`
  10 B, `(3,5)` 1544 B and `(3,12)` 14 B. Only `(3,0)` and `(3,12)` are in the window. w3–w5
  logged them overrunning by 8 and 2 bytes (`blk_off=20 room=12`), every time.
- **w1.** The 2 zero bytes of `(3,12)` landed in the free-list link of the next,
  free block (stores from `0x63AA18F2`/`0x63AA18F8`, offsets 0 and 1). With its low half
  zeroed, the link pointed to `0x69890000`:
  1. block `0x69890000`, which was in use, was handed out again;
  2. the allocations after it failed (at least 2,994 by the end of the run; the plugin stops
     reporting after 3,000 events);
  3. the OOM dumper started and Oopsed in `__k_is_user_cb` ← `free_cb`.
- **w2.** The same start (the `(3,12)` bytes in a free block's link, then a block in use handed
  out again) ended in the same Oops as c53 (`osal_lock+0x6c` ← `get_bsem`,
  address `0x100`).

### 5.4 Runs before and after the fix [C]

All of these runs used `caif-capture-sync=on`.

| runs | frame lengths | pool at the end | OOM dump (`qid`) | Oops | JPG |
| --- | --- | --- | --- | --- | --- |
| o1 | 20 / 14 B | intact (free 311,680 B) | no | no | yes |
| u3, u4, o2, d2 | 20 / 14 B | free list cut to 160 / 5,280 / 4,576 / 5,440 B | yes (`0x1502C7`) | no | u4, o2, d2 yes; u3 no |
| d1 | 20 / 14 B | — | — | `Oops - bad syscall`, PC `0x6988FFCC` = `fblock` block `0x6988FFC0` + 12 | no |
| w1, w2 | 20 / 14 B | — | yes (`0x1502C7`) | yes (5.3) | no |
| c53 | 20 / 14 B | — | dumper running | yes | no |
| p1–p6 | 24 / 24 B | intact (free 311,808–312,320 B) | no | no | 6/6 |
| f1–f6 | 24 / 24 B | intact (free 311,040–312,320 B) | no | no | 6/6 |

Notes on the table:

- `0x1502C7` is the queue the CAIF messages are allocated on: it is word +8 of their blocks in
  the w5 dumps.
- `fbwatch` ran in p1, p2, f1 and f2. It saw no overrun, no reuse of a block in use and no
  failed allocation. By the allocator code the 24 B frames get a 64-byte `vblock`, which
  `fbwatch` does not watch.
- o1 shows that an overrun does not always do harm: the neighbouring block can be in use, and
  then only its first bytes are zeroed.

### 5.5 What is inferred [I]

- **Real hardware.** A real sub-micro presumably never sends a small CAIF frame of 13–20 B;
  otherwise the camera would corrupt this pool on every shot. So the model's 20 B and 14 B are
  probably wrong. The real lengths, and what av-cam reads from bytes 12–23 of these bodies,
  were not traced. The body stays zero-filled, as before.
- **c53 itself** was not instrumented. Its Oops matches w2's exactly and runs from the OOM
  dumper.
- **ILCE-6400.** The ILCE-6400 recipe uses the same CAIF model and the same lengths (E0715).
  The `osal_uipc` Oopses E0789 attributes to SMP include `__k_is_user_cb` ← `free_cb` and
  `Oops - bad syscall`, both seen here before the fix. Whether they have the same cause was not
  tested: the frame-length change applies only with `caif-capture-sync=on`.

## 6. Limits and open items

- The image content is synthetic; the RAW development path is not modelled.
- Item 2's recovery is empirical: what av-cam waits for in type B was not traced (the Ghidra
  server was unavailable in this session).
- 30 s / ISO 12800 still come from the AE reading no light (E0819); other exposures untested.
- The CCNR strip-loss retry (sec. 2) costs 20 s of guest time in some runs.
- The 24 B frame length is a choice that avoids the overrun, not the camera's value (5.5).
- One host, no camera comparison. The SHA-256 of the file differs between runs (the bars source
  is time-dependent; [I] not checked).

## 7. Next experiment

Trace the type-B wait in av-cam's sub-micro receive path (IRQ 129 handler and its SM_REQ read) to
replace the SM_REQ re-edge with the real handshake, and test a second press (`DSC00002.JPG`) and
RAW+JPEG. Run the ILCE-6400 F01 capture with `caif-capture-sync=on` to see whether the E0789
`osal_uipc` Oopses go away.
