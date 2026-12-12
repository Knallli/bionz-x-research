# ILCE-6700 CP simulator reports

These technical contracts and working guides for the standalone `sony-a6700-cp`
machine and the AP-CP link are numbered evidence records **E9230–E9304** under
[`../evidence/`](../evidence/); the run receipts are E9218–E9229 and the boot
lines cited inside E9245–E9297. The table below indexes the reports.

Static census of the CP firmware (`cpapp-b.bin`, 13 domain shards, `cpmap_query`):
[A6700_CP_RESEARCH_MAP.md](../A6700_CP_RESEARCH_MAP.md) and [cp-map/README.md](cp-map/README.md).

## Reading earlier CP records

These qualifications apply to the dated records, with no new guest or camera run.

- [O] [E9219](../evidence/9219-a6700-cp-device-decode-and-backup-placement.md) used the wrong channel stride.
  [E9220](../evidence/9220-a6700-cp-next-device-boundary.md) puts channel 1 at `0xf1041000` (4 KiB stride).
- [O] For [E9259](../evidence/9259-a6700-pcie-aspm-l0.md), use [E9285](../evidence/9285-a6700-kernel-aspm-decode.md).
  The ASPM bit is at PHY `+0x20264`. The LTSSM state is at `+0x20268`.
- [O] Two quoted Thumb instructions disagree with their annotations.
  In [E9262](../evidence/9262-a6700-cp-f340-block.md), `fa f7 94 fc` at `0x773540` gives `bl 0x76de6c`.
  The adjacent call at `0x77354e` targets `0x76de6e`.
  In [E9272](../evidence/9272-a6700-ghidra-crosscheck.md), `c4 f8 14 b0` at `0x5401d0` gives
  `str.w r11, [r4, #0x14]`. [U] Agreement with the original [CP image](../evidence/9325-a6700-ghidra-cpapp-b-copies-analysis.md)
  remains unverified for both transcriptions.
- [O] For [E9358](../evidence/9358-a6700-cp-store-loop-window-overrun-and-idle.md), [E9297](../evidence/9297-a6700-caminit-fault.md)
  gives window lengths `0x7e000000` for row 0 and `0x80000000` for row 1.

## Reports

| Report | Subject |
| --- | --- |
| [9230-a6700-cp-loader-stage.md](../evidence/9230-a6700-cp-loader-stage.md) | loader containers, bases, boot sequence, MIS/PHY/cpImg |
| [9231-a6700-cp-resource-contract.md](../evidence/9231-a6700-cp-resource-contract.md) | resource ids, BK4 maps, window resolver, `GetConfigData` |
| [9232-a6700-cp-unit-config.md](../evidence/9232-a6700-cp-unit-config.md) | `0x50`/`0x14` unit-config stream and parser |
| [9233-a6700-cp-backup-generation.md](../evidence/9233-a6700-cp-backup-generation.md) | BK4 block 0/1, placement manifest, `cp_volume.py` |
| [9234-a6700-cp-stream-link.md](../evidence/9234-a6700-cp-stream-link.md) | stream-link `0xF483–0xF485`, `0xF493`, `0xF480`, ADC |
| [9235-a6700-cp-adc.md](../evidence/9235-a6700-cp-adc.md) | `pbl_adc` completion, timer IRQ, ADC cells |
| [9236-a6700-cp-pl330.md](../evidence/9236-a6700-cp-pl330.md) | PL330/DMA330 `0xF1056000`/`0xF1057000` init |
| [9237-a6700-cp-display-audio.md](../evidence/9237-a6700-cp-display-audio.md) | AIF/AIC port network, `0xF3480000` group |
| [9238-a6700-cp-wait-map.md](../evidence/9238-a6700-cp-wait-map.md) | CP waits, queues, INTIDs, producers |
| [9239-a6700-cp-dmac.md](../evidence/9239-a6700-cp-dmac.md) | CP DMAC `0xF6780000`, banks, slots, completion |
| [9240-a6700-cp-ap-link.md](../evidence/9240-a6700-cp-ap-link.md) | CP-side ring/doorbell/DMAC AP-link contract |
| [9241-a6700-cp-link-ap.md](../evidence/9241-a6700-cp-link-ap.md) | AP-side `cp-link` chardev endpoint |
| [9242-a6700-link-protocol.md](../evidence/9242-a6700-link-protocol.md) | typed frame codec and Peer state machine |
| [9243-a6700-link-harness.md](../evidence/9243-a6700-link-harness.md) | co-sim harness, validation gates, receipts |
| [9244-a6700-cp-loader-exec.md](../evidence/9244-a6700-cp-loader-exec.md) | AArch64 EL3 loader mode, multi-core release, eret |
| [9245-a6700-cp-port17-window.md](../evidence/9245-a6700-cp-port17-window.md) | AIF/AIC port 17 `0xF3511000`, `cp-aif-window2`, stop move to `0xF3C11008` |
| [9246-a6700-cp-dmac-model.md](../evidence/9246-a6700-cp-dmac-model.md) | `cp-dmac-model` at `0xF6780000`, INTID 403, `PCIDMA_INIT` tail |
| [9247-a6700-cp-f348-group.md](../evidence/9247-a6700-cp-f348-group.md) | CamCore IIF/SGC `0xF3480000`, access census, `cp-f348-window` proposal |
| [9248-a6700-cp-icdt-reply.md](../evidence/9248-a6700-cp-icdt-reply.md) | opt-in icdt `0x2a` resolve reply, head advance to ADF `0x016a` |
| [9249-a6700-pciedma-cp-transfer.md](../evidence/9249-a6700-pciedma-cp-transfer.md) | AP interchip transfer contract, queue 5, `cp-dmatx` proposal |
| [9250-a6700-adf-016a.md](../evidence/9250-a6700-adf-016a.md) | ADF `0x016a` panel/EVF query decode (its refusal verdict is retracted by C72) |
| [9251-a6700-adf-async-completions.md](../evidence/9251-a6700-adf-async-completions.md) | `0x0118`→`0x1118`, `0x0148`→`0x1148`, `0x032b`, `0x014e`, `cp-adf-async` rows |
| [9252-a6700-panel-evf-geometry.md](../evidence/9252-a6700-panel-evf-geometry.md) | panel/EVF geometry provenance, opt-in `cp-adf-016a-reply` with documented values |
| [9253-a6700-scanout-stage1.md](../evidence/9253-a6700-scanout-stage1.md) | stage-1 `display-scanout` tap design on the GPE draw destination |
| [9254-a6700-cp-link-transport.md](../evidence/9254-a6700-cp-link-transport.md) | CP-side `cp-link` typed transport, BELL → INTID 290/289 |
| [9255-a6700-link-both-sides.md](../evidence/9255-a6700-link-both-sides.md) | harness `--side both` bridge, space/PA routing table, 6.02 GiB refusal |
| [9256-a6700-dmatx-queue5.md](../evidence/9256-a6700-dmatx-queue5.md) | `cp-dmatx` queue-5 route, extent `0x200000` [A], first ASPM crash (later explained by E9259/E9285) |
| [9257-a6700-cp-aif-family.md](../evidence/9257-a6700-cp-aif-family.md) | `cp-aif-family` nine one-page stop moves, final `0xF3480010` |
| [9258-a6700-cp-f348-window.md](../evidence/9258-a6700-cp-f348-window.md) | `cp-f348-window` four CamCore sub-pages, stop at `0xF5800818` |
| [9259-a6700-pcie-aspm-l0.md](../evidence/9259-a6700-pcie-aspm-l0.md) | PCIe endpoint capability and L0 model; the queue-5 copy it reports; PHY offset corrected by E9285 and E9293 |
| [9260-a6700-cp-f580-block.md](../evidence/9260-a6700-cp-f580-block.md) | `0xF5800000` ZPD CamCore block decode, `cp-zpd-window` proposal |
| [9261-a6700-cp-zpd-window.md](../evidence/9261-a6700-cp-zpd-window.md) | `cp-zpd-window` one page, `+0x904` read-0/discard, stop at `0xF34000A0` |
| [9262-a6700-cp-f340-block.md](../evidence/9262-a6700-cp-f340-block.md) | `0xF3400000` CamTdl control page decode and census |
| [9263-a6700-cp-camtdl-window.md](../evidence/9263-a6700-cp-camtdl-window.md) | `cp-camtdl-window` one page, stop at `0xF3A2E804` |
| [9264-a6700-cp-f3a2e800-block.md](../evidence/9264-a6700-cp-f3a2e800-block.md) | `0xF3A2E000` TDL::TdlAif group page decode and census |
| [9265-a6700-cp-tdlaif-window.md](../evidence/9265-a6700-cp-tdlaif-window.md) | `cp-tdlaif-window` one page, stop at `0xF382E008` |
| [9266-a6700-cp-f382e000-block.md](../evidence/9266-a6700-cp-f382e000-block.md) | `0xF382E000` CAMTDL0 AIC port page decode and census |
| [9267-a6700-adf-async-0118.md](../evidence/9267-a6700-adf-async-0118.md) | `cp-adf-async` answers `0x0118` with `0x1118`; head freezes at `0x90030001` |
| [9268-a6700-cp-camtdl0-port-family.md](../evidence/9268-a6700-cp-camtdl0-port-family.md) | CAMTDL0 AIC family: five pages, eleven rows, aliasing bound |
| [9269-a6700-cp-camtdl0-port-window.md](../evidence/9269-a6700-cp-camtdl0-port-window.md) | counted `cp-camtdl-ports=N`, the N=1 stop at `0xF3A2F804` |
| [9270-a6700-imaging-90030001.md](../evidence/9270-a6700-imaging-90030001.md) | `0x90030001` imaging `TYPE_PARAM_SET` decode, ack-only contract |
| [9271-a6700-display-scanout.md](../evidence/9271-a6700-display-scanout.md) | `display-scanout` tap fires once at draw #1, all-zero window, viewer check |
| [9272-a6700-ghidra-crosscheck.md](../evidence/9272-a6700-ghidra-crosscheck.md) | read-only Ghidra cross-check: resolved, corrected and open questions of E9247–E9264 |
| [9273-a6700-adf-rows-0159-013d-014c.md](../evidence/9273-a6700-adf-rows-0159-013d-014c.md) | `0x0159` send-only, `0x013d`/`0x014c` status-only waits, `0x40af` is imaging |
| [9274-a6700-img-set-ack.md](../evidence/9274-a6700-img-set-ack.md) | `cp-img-set-ack` acks IMG-0/2/3; head 4 → 8 |
| [9275-a6700-adf-status-reply.md](../evidence/9275-a6700-adf-status-reply.md) | `cp-adf-status-reply` rows ST1–ST3; gate correction to E9273 §10.2 |
| [9276-a6700-adf-row-011a.md](../evidence/9276-a6700-adf-row-011a.md) | `0x011a` brightness row: status-only wait, five callers behind `0x013d` |
| [9277-a6700-cp-tdlaif1-block.md](../evidence/9277-a6700-cp-tdlaif1-block.md) | group-1 TDL::TdlAif page `0xF3A2F000`, pair contract `cp-tdlaif-ports=N` |
| [9278-a6700-cp-aif-alias-coupling.md](../evidence/9278-a6700-cp-aif-alias-coupling.md) | AIF/CAMTDL0 aliased views, model coupling. Its working-tree SHA `3a3d291e…` is historical (see audit note in NEXT_SESSION) |
| [9279-a6700-cp-tdlaif2-block.md](../evidence/9279-a6700-cp-tdlaif2-block.md) | group-2 TDL::TdlAif page `0xF3A58000`, pair-2 alias bound, next stop `0xF40A0804` |
| [9280-a6700-cp-boot-window-roadmap.md](../evidence/9280-a6700-cp-boot-window-roadmap.md) | roadmap of the remaining windows W1–W25 from `0xF3A2F804` |
| [9281-a6700-cp-tdlaif-family.md](../evidence/9281-a6700-cp-tdlaif-family.md) | counted `cp-tdlaif-ports=N`, pair alias for groups 0..2, stop at `0xF382F008` |
| [9282-a6700-fbdump-hmp-path.md](../evidence/9282-a6700-fbdump-hmp-path.md) | `a6700_fbdump capture` HMP path defect fixed; unit-verified, not a live capture |
| [9283-a6700-dwc3-integration-assessment.md](../evidence/9283-a6700-dwc3-integration-assessment.md) | DWC3 integration plan (gap item 3.1), contracts M1–M14 |
| [9284-a6700-removable-sd-assessment.md](../evidence/9284-a6700-removable-sd-assessment.md) | removable SD slot `/nondev/rm2` plan (gap item 3.2) |
| [9285-a6700-kernel-aspm-decode.md](../evidence/9285-a6700-kernel-aspm-decode.md) | kernel `aspmd` L0 wait decode; corrects E9259's PHY offset |
| [9286-a6700-ap-vfx-mix-pages.md](../evidence/9286-a6700-ap-vfx-mix-pages.md) | OSD mix does not read `0xF280C000`/`0xF30A1000`; blocker is VFX completion |
| [9287-a6700-upm-queued-rows.md](../evidence/9287-a6700-upm-queued-rows.md) | queued upm/updater rows behind `0x011a`; corrections to E9276 |
| [9288-a6700-adf-status-011a.md](../evidence/9288-a6700-adf-status-011a.md) | ST4 `0x011a` answered; head 18 → 22, freezes at `0x0429` |
| [9289-a6700-rm2-and-cid-decode.md](../evidence/9289-a6700-rm2-and-cid-decode.md) | `/nondev/rm2` name lookup and eMMC CID decode (CID is a stand-in [A]); corrected by E9294 |
| [9290-a6700-vfx-completion-source.md](../evidence/9290-a6700-vfx-completion-source.md) | VFX completion source: comp-count gate, DMA-port GO protocol; TB-trace inconclusive |
| [9291-a6700-cp-f341-block.md](../evidence/9291-a6700-cp-f341-block.md) | `0xF3410000` is the CamCore RdcL0 group (not an AIF control block); `cp-rdcl0-groups` proposal |
| [9292-a6700-adf-rows-0429-0500-0147.md](../evidence/9292-a6700-adf-rows-0429-0500-0147.md) | ST5 `0x0429`, ST6 `0x0500` (ACK-only), ST7 `0x0147` (ACK + status 0); contract, not implemented |
| [9293-a6700-aspm-offset-fix.md](../evidence/9293-a6700-aspm-offset-fix.md) | ASPM bit-5 word moved to PHY+0x20264; L0 gate still passes (`run-cp-aspm-offset1`) |
| [9294-a6700-getdevicepath-server.md](../evidence/9294-a6700-getdevicepath-server.md) | `GetDevicePath` server chain: rm2 mechanism closed, binding open; corrects E9289 (id at `M+0x18`) |
| [9295-a6700-cp-dmac-link-wiring.md](../evidence/9295-a6700-cp-dmac-link-wiring.md) | DMAC-to-link wiring fix; first CP bank-A publish (10 WRITE frames) |
| [9296-a6700-dwc3-m0-m1.md](../evidence/9296-a6700-dwc3-m0-m1.md) | DWC3 port M0 (opt-in) and M1 probe: identity passes, `setup_cxd_uphy` -110 |
| [9297-a6700-caminit-fault.md](../evidence/9297-a6700-caminit-fault.md) | CAM_INIT NULL store: BK4 sentinel `0x00FA006C`; config-blob fix class |
| [9298-a6700-adf-st567.md](../evidence/9298-a6700-adf-st567.md) | ST5 `0x0429`, ST6 `0x0500`, ST7 `0x0147` answered; head 22 → 25, stop `0x909C015B` `0x0101` |
| [9299-a6700-cp-rdcl0-groups.md](../evidence/9299-a6700-cp-rdcl0-groups.md) | counted `cp-rdcl0-groups=N`; measured stop `0xF3820158` @ PC `0x0076C0EC` |
| [9300-a6700-caminit-overlay.md](../evidence/9300-a6700-caminit-overlay.md) | item `0x6C` overlay passes both gates; abort moves to sentinel `0x00FA007B` |
| [9301-a6700-bk4-item-7b-consumer.md](../evidence/9301-a6700-bk4-item-7b-consumer.md) | `0x7B` consumer `idt_top_check_sa_version`; five store-trace producers; Ghidra loss/restore |
| [9302-a6700-adf-svc-909c015b.md](../evidence/9302-a6700-adf-svc-909c015b.md) | `0x909C015B` `0x0101` status reply; head 25 → 26, stop `0x909A015A` `0x0109` |
| [9303-a6700-adf-svc-909a015a.md](../evidence/9303-a6700-adf-svc-909a015a.md) | `0x909A015A` `0x0109` status reply; head 26 → 29, stop `0x92840747` `0x0161` |
| [9304-a6700-adf-svc-92840747.md](../evidence/9304-a6700-adf-svc-92840747.md) | `0x92840747` `0x0161` status reply; head 29 → 30, blocked on `0x90040193` |
| [NEXT_SESSION.md](NEXT_SESSION.md) | current branch/state, frontiers, next tasks, audit notes |

Build and probe commands live in the reports; the session workflow, Ghidra
address conventions and fail-closed rules are in
[`../A6700_SESSION_SETUP.md`](../A6700_SESSION_SETUP.md). The address conversion
table is [`../A6700_ADDRESS_MAP.md`](../A6700_ADDRESS_MAP.md).
