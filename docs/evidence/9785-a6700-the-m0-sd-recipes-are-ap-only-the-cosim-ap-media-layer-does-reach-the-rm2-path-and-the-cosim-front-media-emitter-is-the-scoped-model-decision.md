# E9785 — the M0 SD recipes are AP-only, the co-sim AP media layer does reach the rm2 path, and the co-sim front-media emitter is the scoped model decision

- Date: 2026-12-11
- Round: E9785 (F31-H23: why the co-sim chain stays dark after SD activation)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H23 (open, progressed)
- Labels: [O] observed, [I] inference
- Inputs: run receipt `e9783-c2` (`~/a6700-runs/e9783-c2`), M0 recipes
  `artifacts/a6700-boot/g30-opts.txt`/`g35-opts.txt`, emulators checkout read-only
  (`hw/arm/sony-a6700.c`). No new run this round.

## 1. Findings

### 1.1 [O] The M0 SD recipes never ran in co-sim

`g30-opts.txt` and `g35-opts.txt` (the E9453/E9461/E9462 M0 contracts that made the SD
path work - card recognised, 85 shots in E9462) both carry `cp-stub=on, cp-peer=on,
cp-peer-stage=3`: **AP-only lookahead mode**. The `cp-front-media` stand-in has only
ever been exercised there. The co-sim preset (`e9772-head`, real CP machine) has no
equivalent activation, which is why c1/c2 stayed dark at the CP landing.

### 1.2 [O] The co-sim AP media layer does reach the rm2 path

Run `e9783-c2` AP uart: `[UDTR_MEDIA] udtr_get_media_path ... Media
DevicePath=[/nondev/rm2]` four times (mediaID 0x1000, t~15/30/31 s),
`[MMC][HW] MIRA ES version is 0` at 5.2 s, and the app stack reaches
`rep_boot -> rep_shooting`. The AP user-space media layer runs and resolves the SD root
with the SD options on.

### 1.3 [O] The card-detect read counters are invisible by default

The `0xF1388F44` read-count and SDHCI-IRQ logs in the machine model are
`qemu_log_mask(LOG_UNIMP, ...)`, which is off without `-d unimp`. The absence of
read lines in `model.log`/`run.out` is therefore NOT evidence that the kernel never
read the detect word. (The startup banner is an unconditional `error_printf` and does
appear.) Any future run that must answer "did the kernel poll card detect" needs the
counters logged unconditionally (emulators change) or a gate on the kernel read path.

### 1.4 [O] Emitter architecture and the scoped co-sim model decision

`front_media_ms`/`front_media_sent` live in `A6700CpStub`; the emitter runs inside
`a6700_cp_peer_page` <- `a6700_cp_peer_poll` <- `a6700_cp_stub_tick`, i.e. only in stub
mode. The co-sim transport is the PCIe-DMA peer path (shadow pages, routes A1/A2/B1).
The scoped model decision for the next round (emulators checkout, opt-in, default
off): a one-shot virtual timer when `cp-front-media > 0` and co-sim is active
(cp-peer off) that publishes the same 7-byte front-media notify the way a real CP post
would (ring entry into the shadow + the existing bell path), reusing the E9453
content contract `{02 00 00 02 00 02 00}`. This models the CP-originated hardware
notify; it is not an AP-issued command.

## 2. Conclusion

- [I] F31-H23's dark chain in co-sim is fully explained: the only SD activation the
  lineage ever had is the AP-only stand-in; the co-sim machine has no front-media
  source, and the CP-side hardware sensor path (E9784 [U1]) is still unmapped. The
  next round's model decision (co-sim emitter, section 1.4) plus the E9784 furniture
  give the two candidate routes to exercise the chain.