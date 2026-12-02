# E9464 - ILCE-6700 M0 playback (b)/(c): the AP reads and parses the JPEG, the decode is done by the CP's hardware JPEG codec under CP software (SDF `ModuleDecodeJpeg` -> `dgi_jpeg` -> `ddl_jpeg` -> units at `0xF55A0000..0xF55E0000`); path decision = co-sim (M6) hard boundary for AP-only; the panel image is av-cam `vdt_flow_osd_mix` of the OSD with a YC plane

Date: 2026-12-02. Scope: static decodes on both chips, one build (`g41`, QEMU 11.1.4), one ladder (`ap-g41`), runs `pb1-r1` (refused), `pb1-r2`, `pb2-r1`. Follows E9462. No change to any machine model in this cycle.
Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown, **[O-neg]** negative observation.

## 1. Build, ladder and runs [O]

- **Build `g41`:** `bins/g41-c9229116`, SHA-256 `c922911605373dc6c0b629ae6a5e21bee35183f9a8acad43a61d6be45dc3790b`, QEMU 11.1.4, incremental in `~/qemu-a6700-build/q11.1.4`. Same sources as `g40` (E9462) plus `patch_icount_det.py` (E9463). It was built because the `ap-g40` snapshots lack `-rtc` in their identity (E9463) and are refused.
- **Ladder `ap-g41`:** `boot-uart` icount **145,058,138** (= E9431 canonical); `appfw-G1` 23,122,218,688 ns / 11,325,707,790; `first-screen-G7b` 27,126,301,524 ns / 13,249,541,479. Options `g40-opts.txt` (E9462).
- **`pb1-r1`:** refused at snapshot load (the `ap-g40` identity has no `-rtc`). No guest execution.
- **`pb1-r2`** (load `first-screen-G7b`, `--gates e9464_nav3_pb_gates.txt`, 24 stillplay/`MprIf` entries): verdict `budget` at guest 67.13 s, icount 20,739,077,326. Same screens as `sd16-r1` (E9462).
- **`pb2-r1`** (same load, `--gates e9464_nav3_rd_gates.txt`: the `_read_data` return points): verdict `budget` at guest 67.13 s, icount 20,739,077,326 (identical to `pb1-r2`). PLAY at guest 56.0 s.
  - Gates hit once each, in order: `mpr::stillplay::_play` (`0xb2d9c`), `_read_data` (`0xb46a4`), `Fsys_SuspendAsyncRequests` return 0, DMM size `0x1e8`, DMM alloc non-zero, the file read return 0, `stillutil::creater` `0x111cf10`, `libstill::ana_if` 0, `libstill::get` 0, `Fsys_ResumeAsyncRequests`.
  - **`RD_end_event_b4898` is not hit [O-neg]:** within the 11 s after PLAY, `_read_data` does not reach its `SetIssueEvent(0x100F, evtReadStillImageFinishedParam)` path. After `libstill::get` the function continues with `_calc_image_area`, `Fsys_Stat`, DMM copies and a second read; the exact wait is [U].
- **Orchestrator stop order and retraction:** the stop order arrived after `pb2-r1` had finished. No run was killed, so the one allowed rerun ("orchestrator stop order retracted") was not needed and not used.

## 2. Correction to E9462 [O]

- E9462 section 3/4 and claim C2002 name AP rows `0x92B4086F` (1504 B, w0 `0x2300`) and `0x9088076B` (488 B, w0 `0xF`) as "playback rows to the CP". They are **periodic**: in `pb2-r1`, `0x92B4086F` arrives 29 times before PLAY and 11 after; `0x9088076B` 54 times before and 1 after.
- So they are not the playback request. Superseded in E9462 (section 3/4 note), FINDINGS (c)/(f) and C2002.
- The rows new after PLAY are only the ADF mode switch (`0x92840747` cmds `0x0118`, `0x0119`, `0x011a`, `0x013d`), img-set (`0x90030001` PIDs `0x40b8`, `0x402a`, `0x40af`), `0x9092083f` cmds `0x254`/`0x255`, and `0x92a208fc` (w1 3/4). Each is served by an existing stand-in or acked.

## 3. AP side of the playback contract

- **[O static] Read and parse on the AP:** libmpr `mpr::stillplay::_play` -> async `_read_data`.
  - It reads the JPEG from the card into DMM memory and parses it with `stillutil::creater` / `libstill::ana_if` / `libstill::get`. `libjpeg::get` (libmpr) is the container parser.
  - It then sets the decode parameters (`_set_raw_main_decode_param(evtReadStillImageFinishedParam*, still::get_if_t*)`) and issues event `0x100F` to appFw.
- **[O-neg static] No AP JPEG decoder:**
  - No AP library exports a JPEG decompressor (`jpeg_start_decompress`, `jpeg_read_header`, `tjDecompress`: no match in `usr_full/lib/*.so`).
  - No AP kernel module is a JPEG codec. `codec_drv.ko` is audio [I] (E9461 notes).
  - The GPL dts has no JPEG node [O-neg, E9461 survey].
- **[O static] Hand-off to the CP:** `libInfraAvbbc.so` carries `InfraStillDecoder` (`ExecuteCommand`, `CancelSeqStillDecLoop`), `InfraDecoderSeqConnectPin_Multi` and the AVBBC message manager.
  - [I] The still decode is an AVBBC request from the AP to the CP's SDF decode modules (section 4).
  - Its queue id, frame layout and completion are [U]. No such row appears in `pb2-r1` because the AP has not left `_read_data` (section 1).

## 4. CP side (cpapp-b.bin, Ghidra base `0x00108000`) [O static]

- **Service layer:** SDF `ApiDecodeJpegBase`/`ApiDecodeJpegRss`, `ModuleDecodeJpeg`, `ModuleDecodeJpegRss`, `ModuleDecodeJpegSimple`, `WrapJpegAnalyzeStream`, `WrapJpegDecode`. Also `InfraBB::Function::SetDecodePbStart` and `[SDF_ERR] SetDecodeOutYcParam`: the output is a **YC** image.
- **Driver (`dgi_jpeg_*`, `src/dgi_jpeg_decode.c`):** `dgi_jpeg_decode` `0x00527134`; header analysis `FUN_00526514` (`dgis_jpeg_decode_analyze_header`).
  - The header analysis is **CP software** and strict:
    - SOF0 only (other SOFn -> error `0x502`);
    - the 16-byte SOF0 body must equal the template at `0x00CADF20`, with component sampling `0x21` (4:2:2) or `0x22` (4:2:0);
    - DHT must define exactly tables 0, 1, 0x10, 0x11 (standard sizes `0x1D`/`0xB3`);
    - DQT: 1..2 tables, with cross-checks;
    - the SOS body must equal the 12-byte template at `0x00CADF40`;
    - the stream must end with EOI.
  - Outputs: width/height at `+0x18`/`+0x14`, the 4:2:2/4:2:0 flag at `+0x20`, the DQT pointers, and the scan data start at `+0x30`/`+0x34`.
- **Task:** `tsk_jpeg` entry `0x005287B4` (task table word at `0x00E8FBB4`), message queue `0x00640100`. `tsk_jpeg_proc_int`/`tsk_jpeg_proc_reset`. The decode interrupt path is `0x0052747C`, which logs "[JPEG]DEC INT[%d(0x%08x)AIF[0x%02x]".
- **Hardware codec (`ddl_jpeg_*` at `0x00B58000..0x00B60000`):**
  - **Unit base table** at `0x00522234` (`FUN_00522228(id)`): **`0xF55A0000`, `0xF55B0000`, `0xF55C0000`, `0xF55D0000`, `0xF55E0000`**, five units [O] ("FW: JPEG%d(%x)").
  - Register accesses are byte-assembled 32-bit read/modify/writes on the unit base.
  - Decode programming, `FUN_00B5BA44` (offsets [O], semantics [I] from the argument names):
    - `+0x18` = table base (`0x011FF000`); `+0x00` = mode (`param[0]`; 3 selects a 16-line MCU height, else 8).
    - Channel registers at `+0x7C`, `+0x81`, `+0x90`, `+0xA1`, `+0xB0`, `+0x400`, `+0x491`, `+0x871`.
    - DMA address slots at `+0x1218` + n: n=0 is the bitstream (`param+8`), n=1 is the output (`param+0x28`).
    - Canvas at `+0x12A4`/`+0x12A8`/`+0x12AC`/`+0x12AD` (from `[JPEG]CANVAS[%d,%d]TARGET[%d,%d]ACCESS[%d,%d]rate[%d]MCU[%d]`).
    - Q-table words from `+0x2430`; `+0x2450` = `param[2]`.
    - Control at `+0x1001`/`+0x1008`/`+0x1011`/`+0x1201`/`+0x1214`.
  - **Start** (`FUN_00B5B8D4`): `+0x08 |= 1`, mirrored to `0x019C2004`, then DSB.
  - Per-unit enable at **`0xF300B000` + id*16** bit 0 (`FUN_00B594B8`, `FUN_00B59AB2`).
  - **Interrupt status decode** (`FUN_00B5BCF6`): table at `0x00E71544`, 11 {code, mask} pairs:

    | code | mask |
    | --- | --- |
    | 0xA | 0x1000000 |
    | 1 | 0x1 |
    | 2 | 0x10000 |
    | 3 | 0x4 |
    | 4 | 0x10 |
    | 5 | 0x20 |
    | 6 | 0x40 |
    | 7 | 0x20000 |
    | 8 | 0x40000 |
    | 9 | 0x80000 |
    | 0xD | 0x100000 |

  - The GIC INTID is [U].
- **Data movement:** AIF DMAC ports `JPEG_R4`, `JPEG_W0..W4` ("FW: JPEG_R4 AIF DMAC" ...), plus `jpeg_common_conv_addr_phys2aif` / `phys2vanc`.
  - The codec reads the bitstream and writes YC through AIF ports into CP-visible memory.
  - How the YC reaches the panel is section 6.
- **CP machine model:** none of `0xF55A0000..0xF55EFFFF` or `0xF300B000` is mapped in `sony-a6700-cp.c` [O static, grep]. Only `cp-clk 0xF5400000` and `cp-pipe 0xF5410000` exist near them.

## 5. Path decision [I]

- The decoded pixels can only come from the **CP hardware JPEG codec, programmed by CP software** (SDF -> `dgi_jpeg` -> `ddl_jpeg`). The AP has neither a hardware nor a software decoder.
- So this is the brief's "CP hardware codec" case, and the codec is driven by CP code.
  - In AP-only mode the stub would have to emulate the CP software (SDF module, header checks, driver sequencing, AIF DMA), which the fidelity rule forbids.
  - **This is the hard boundary for AP-only (b)/(c).**
- The device model is not implemented in this cycle, for two reasons:
  - The register semantics beyond the offsets in section 4 are [U]: the bit meanings of `+0x7C..+0x871`, the output format/stride, AIF port binding and the IRQ number.
  - It is not verifiable now: the co-sim AP is still before G2 (E9446, E9453), so no co-sim run reaches playback.
  - A model written now would be unverified guesswork. It belongs after M6, when the real CP runs the SDF decode path.
- **M6 contract to implement then:**
  1. Map five codec units (`0xF55A0000 + n*0x10000`, 64 KiB [A]) and the enable page `0xF300B000`.
  2. On `+0x08` bit 0, decode the baseline bitstream read from DMA slot 0, with the Huffman/Q tables the firmware programmed (`+0x18`, `+0x2430..`). A host JPEG library is acceptable as the entropy and IDCT engine only if it is fed exclusively from guest-programmed registers and guest memory.
  3. Write the YC planes to DMA slot 1 with the canvas from `+0x12A4..`.
  4. Raise status mask `0x1` (code 1 [I]: done), then the IRQ.
  5. Verify against `tsk_jpeg_proc_int` and `[JPEG]DEC INT` in one co-sim run (slot 4).
- **Fixture implication [O static]:** the CP rejects non-SOF0 and non-standard Huffman tables.
  - `a6700_sd_fixture.py` writes PIL baseline JPEGs: SOF0, standard tables, 4:2:0 sampling `0x22` at default quality [I from PIL defaults].
  - Whether the 16-byte SOF template at `0x00CADF20` also fixes the image size is [U]. If it does, the fixture needs Sony's dimensions.

## 6. Video plane [O static, I composition]

- `av-cam.bin` (AP, loaded by `liro.ko`) carries `vdt::vdt_flow_osd_mix` / `vdt_flow_osd_mix_i`, with delegates for `vdt_flow_yc_t`, `vdt_flow_osd_t` and `vdt_flow_vfx_comp_t`. It also carries `vdt_flow_vfx_comp` (in/out modules), `ddl_VfxSimpleTransferStart`, and `osdTrans::ModuleInterChipDataTransfer` / `OsdDataManager` / `OsdTransferMsgCtrl`.
- cpapp-b.bin carries the CP half: `CpApp::OsdTransferIf` (`lock`, `setData(u64)`, `unlock`), `CpApp::AppUpdateIf::updateOsdTrans`, `osdTrans::DoubleMemorySpaceManager`, and the CP VFX driver (`ddl_VfxSetAicParam`, `ddl_VfxSetMlutPre`).
- [I] The presented panel image is the vdt OSD mix: the RGBA4444 OSD plane (the GPE output that the scanout tap shows, E9445) blended by VFX composition over a YC video plane. In playback the YC plane is the CP codec's output (section 4).
- [U] Which chip runs the final mix stage and its register block. The scanout tap shows only the OSD buffer, so even a correct decode would not appear in the current frames without that mix model.
- **Superseded in part by E9480 (2026-12-02):** the YC + OSD composition and the panel scanout are on the CP (VDF -> VPH at `0xF42A0000`, mixer VFXMIX at `0xF5540000 + n*0x10000`), not in av-cam `vdt_flow_osd_mix`; the [I] above that names the vdt OSD mix as the presented panel image is withdrawn.

## 7. Findings

- (b)/(c) cannot pass AP-only within the fidelity rule. The JPEG pixels are produced by the CP hardware codec under CP software control, and the panel image needs the vdt/VFX OSD+YC mix. **Hard boundary: M6 co-sim + CP JPEG device model (section 5 contract).**
- The AP part of playback works up to the parsed JPEG (`libstill::get` = 0). The wait after it, before event `0x100F`, is [U]. It is inside `_read_data`, without any new AP->CP row [O].

## 8. Limits

- Register semantics in section 4 are offsets from code [O] plus names [I]; nothing was executed on the CP.
- The AVBBC still-decode message (queue, layout, completion) is not decoded [U].
- One observer-free run per gate set; the `RD_end_event` non-hit is an [O-neg] over the 11 s after PLAY only.

## 9. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-11.1.4 ~/qemu-a6700-build/q11.1.4    # g41
venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g41.toml build
A6700_SD=... A6700_BACKUP=artifacts/a6700-boot/keys/Backup-keys-overlay-e9451.bin \
  venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/pb2-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g41 \
  --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g40-opts.txt)" \
  --gates artifacts/a6700-boot/gates/e9464_nav3_rd_gates.txt --scanout --budget 40 --log-level summary --unimp
venv/bin/python -m tools.research.a6700_disasm disasm artifacts/a6700-boot/cp-fw/cpapp-b.bin --base 0x108000 --space vaddr --arch thumb --addr 0xb5ba44
# Ghidra MCP ghidra-cp: force_decompile 0x00526514, 0x00b5b8d4, 0x00b5ba44; search_strings "jpeg", "osdTrans|VFX_"
```
