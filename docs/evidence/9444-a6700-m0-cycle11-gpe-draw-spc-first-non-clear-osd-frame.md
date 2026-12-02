# E9444 - ILCE-6700 M0 cycle 11: opt-in `gpe-draw-spc` (decoded libgpe SPC sprites and CME start) executes the frame loop's GPE commands; the AP scanout shows the first non-clear content frame, the shooting-screen OSD ("NO CARD RAW H-X.FINE 26M 4:2:2", AF ON, MECH, the left icon column)

**Superseded in part (E9445):**
- The [A] blend factor codes are retracted: the encoders show 4/5 = source alpha and 8/9 = the constants `0x772`/`0x773`. The dark 600x416 panel was an artifact of the wrong codes.
- "PE[0]=0 async draws need a callback interrupt" is retracted: PE[0] = 0 draws have no callback and arm no interrupt.

Date: 2026-12-02. Scope: one cycle (C change, one incremental build, one ladder, ONE run, not repeated: owner run-minimization order). LOOKAHEAD PROBE: the zero-sync CP stand-ins (E9429) are still on, so this frame is not a fidelity claim for the CP contract. Follows E9443.

## 1. Static decode (libgpe.so, rootfs15 `/lib`, disassembly addresses) [O unless marked]

- `cslSetCmSprite` `0x141d0` serialises the 64-byte sprite slots into the CMF command buffer. Words per sprite: type `0xE` and `0xB` `2 * ((h0 & 7) + 1)`, `0x9` and `0x1` 4, `0x0` 1. Each sprite is followed by `0xDECAFACE` (argument 3 = 1).
- `cslMakeSPCRegSetSprite` `0x14880`: `0xB000 | (n - 1)`, then `{reg << 16, value}` pairs. These are SPC registers, separate from the PE registers of `0xE000` sprites. `FillRectSPC` `0xb5d8` and `BitBlitSPC` `0xb96c` write reg 3 = `x0 | y0 << 16` and reg 4 = `x1 | y1 << 16` (the clip window); BitBlitSPC also writes reg 1 = the texture wrap masks. E9443's 41 "sprite type 0xb at word 6" are these commands (`E 0x20`, `E 0x21`, then `B 3` at word 6).
- `cslMakeFillRect` `0x14e18` builds the type-9 fill sprite: `0x9000 | flags`, x, y, w-1, h-1, colour low, colour high; flags `& 0xE0` = `0x60` for an RGBA4444 colour, 0 for 32 bit.
- `cslMakeSimpleSprite` `0x1432c` builds the type-1 texture sprite: `0x1000 | flags`, 0, x, y, w-1, h-1, u, v. The texture comes from `PE[0x462]` (source origin address), `PE[0x463]` (stride in pixels) and `PE[0x464]` (format code); `BitBlitSPC` writes these at `0xbaa0..0xbaf0`. Destination: `PE[0x20]` is the address; `PE[0x21]` = stride << 16 | format code. Format codes come from the table at `0x15a20`: format 0 `0x14`, 1 `0x00`, 2 `0x21`, 3 `0x1a`, 4 `0x03`.
- CME path (`FillRect` `0xc0c8`, `BitBlit` `0xce1c`): `PE[0xB00] <- 1` (`0xc434`) starts the draw. `PE[0]` is the PE sync request: 1 when there is no callback, 0 for an async draw. In the async case the completion arrives through `DrawCompRequestInterrupt` `0xe230` and `CMF::SetCallback`. The E9213 model's "PE[0] = start strobe" was therefore wrong for async draws (E9443: 13) and for `mpgpe::Flush` sync-only commands [I].
- Blend registers: `PE[0x760]` holds the mode (0 none, 1, 3), `PE[0x770]` the factor bytes (`0x09080901` per-pixel, `0x05040501` constant), `PE[0x774]` the constant alpha. The factor byte order `{src alpha, dst alpha, src colour, dst colour}` and the codes 0 zero, 1 one, 4 const, 5 1-const, 8 srcA, 9 1-srcA are **[A]**: they make both library values non-premultiplied source-over.

## 2. Change (default off)

`sony-a6700.c`: the machine property **`gpe-draw-spc`** (requires `gpe-draw`, else exit). It is a new parser for the CMF command words, selected only with the flag:

- `0xE` sprites set PE registers. `0xB` sprites set SPC registers (index < 16).
- `0x9` fills and `0x1` texture sprites run on RGBA4444 (code `0x14`) and 0xRRGGBBAA (code `0x00`) surfaces, clipped to the SPC window, with the blend above.
- Type-0 NOPs are skipped. The CME register set runs on `PE[0xB00]`. `PE[0]` = 1 gives the completion bit; `PE[0]` = 0 runs the draw and logs "async ... no completion".
- Anything else refuses the whole command with no completion, plus a bounded word dump (24 dumps, 64 words).

`a6700_gpe_draw_execute` gains a `complete` argument; the default path passes true and is unchanged. Binary `bins/g24-05768c7b` (SHA-256 `05768c7bab04d0eabf03f48cdbc3a94a1345c50311b4e3636f3d2b0fef338f17`), options `g24-opts.txt` = `g23-opts.txt` + `gpe-draw-spc=on`, ladder `ap-g24`. Focused tests (`test_a6700_run`, `test_a6700_runctl_run`): 60 OK.

## 3. Run `zs11-r1` [O]

- Verdict `budget` at guest 207.42 s (wall 76.2 s), no failure marker. LDEC 25 jobs done, 0 PL330 faults. `G8_redraw` 21, `G8d_drawFramebuffer` 21, `L6` 262, `PPO_ret` 1, `MODEL_SYS_ERR` 0.
- GPE: 115 doorbells. 86 accepted draws: 2 full-surface clears (`fill16 0xe1`, all zero) and 84 `blit16-spc` texture sprites with blend mode 1. The textures are RGBA4444 icons and text atlases at 0x10xxxxxx (the LDEC outputs; for example job 24's 505,856-byte image at `0x10544400` is the source of the 600x416 blit). 16 async commands ran without completion.
- Refused:
  - 16 x `fill op 0xe3 with blend/alpha 0xB01=0x3`;
  - 4 x `0xB01=0x1` (CME constant-alpha fills);
  - 4 x `texture format or stride not modelled` at word 63. The texture format code is `0x21` (mpgpe format 2, 8 bit), with `PE[0x740] = 0xe` and `PE[0x741] = 0xddddddff`: likely an 8-bit alpha or glyph texture tinted by a constant colour [I].
- **Scanout: 81 of 86 draw snapshots are non-zero; 50 distinct window hashes** [O]. Draw #46 (sha256 `69869c04e2a2...`, 21,515 non-zero pixels) shows the shooting-screen OSD:
  - top row "NO CARD  RAW  H-X.FINE  26M  4:2:2";
  - the iAuto/camera and (C) icons, the frame and focus-area icons and the left guide bar;
  - "AF ON" and "MECH" on the right;
  - two mode icons at the bottom.

  Draws #23 and #47 are a 600x416 blit at 20,4 (texture `0x10544400`, blend `1/0x05040501`, constant alpha register not written in that command). They cover the screen with an opaque dark panel. That panel's pixels depend on the [A] blend semantics and are not claimed [U].
- All distinct PNGs copied to the session scratchpad `g14/` (`e9444-zs11-r1-*`).

## 4. Findings

- The first non-clear content frame on the A6700 AP scanout [O]. It is drawn by unmodified appFw/libgpe GPE commands executed by the decoded opt-in model, from LDEC-decoded firmware assets. The CP replies are E9429 zero-sync stand-ins and the blend byte order is [A], so this is a lookahead result, not a fidelity claim.
- E9213's GPE model was wrong on two points [I]: `PE[0]` is the sync request, not the draw start (`PE[0xB00]` is), and the frame loop's UI draws use the SPC sprite path, not CME register sets.

## 5. Limits and next boundary

- Not modelled:
  - texture format `0x21` with the constant colour `0x740`/`0x741`;
  - CME blend fills `0xE3` / `0xB01` 1 and 3;
  - the async-draw completion interrupt (callbacks never fire) [O-neg for completion];
  - the panel blend (mode 1 with `0x05040501`).
- The draw tap snapshots DRAM windows. It is not a display-controller scanout, so which buffer the panel shows is [U].
- Next: decode the `0x21` texture path (likely the text glyphs) and the blend mode/constant registers `0x740`/`0x741`/`0x774`, and the async completion bit for `CMF::DoCallback`.

## 6. Commands

```text
sh emulators/qemu-a6700/build_qemu.sh ~/qemu-a6700-build/qemu-10.0.0 ~/qemu-a6700-build/rc3
QBIN=~/qemu-a6700-build/bins/g24-05768c7b/qemu-system-aarch64 venv/bin/python -m tools.research.a6700_snapshot_ladder --ladder artifacts/a6700-boot/ladder-g24.toml build
QBIN=... venv/bin/python -m tools.research.a6700_run artifacts/a6700-boot/zs11-r1 --runctl --snapshot-dir artifacts/a6700-boot/snapshots/ap-g24 --load-snapshot first-screen-G7b --machine-opts "$(cat artifacts/a6700-boot/g24-opts.txt)" --gates artifacts/a6700-boot/gates/e9429_gates.txt --scanout --scanout-png --budget 180 --log-level summary --unimp --keep-big-logs --max-wall 3600 --fail-on-uart "Assertion" --fail-on-uart "SEQUENCE FATAL ERROR" --fail-on-uart "ALFReD dump" --fail-on-uart "IGNORE: ch="
python -m tools.research.a6700_fbdump convert <raw> --format rgba4444 --width 640 --height 480 --stride 640 --out <png>
```

Observer-free (plugin gates and logs only); not repeated (owner run-minimization order). Ladder and run overlays deleted after use (disk; receipts kept).
