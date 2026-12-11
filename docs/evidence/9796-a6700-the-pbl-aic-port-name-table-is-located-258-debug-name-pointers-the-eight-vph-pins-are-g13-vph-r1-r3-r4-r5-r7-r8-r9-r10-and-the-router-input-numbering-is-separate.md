# E9796 - the PBL AIC port-name table is located (258 debug-name pointers); the eight VPH pins are G13_VPH_R{1,3,4,5,7,8,9,10}, and the router input numbering is separate, so the input-15 source mux stays unknown

**Date:** 2026-12-11
**Frontier row:** F29-H5 (progressed; row stays OPEN)
**Kind:** static decode (byte/pointer walk of `cpapp-b.bin`, read-only; no capstone sweep, F-214 respected)
**Status of the model:** unchanged - the input-15 hardware model is decided (F31-H6/E9793, `cp-vph-pnl-frame`).

## Question

Row F29-H5 (open): the physical source of unit-2 router input 15 (sys-event 0,
the VPH_PNL frame sync). The hardware model is decided; the remaining unknown
(C9293) is "the physical PBL AIC port name behind input 15". The discriminator's
static step: "the reader of the PBL AIC port-name table at `0xFA53CC` (port
index map), then a match of the R-numbering against the emulator DevPanel unit-2
input map". E9779 had left "name-table reader not found; the `0xDE5xxx` literal
hits are an unanalysed data region, FP pattern". Camera access is unavailable;
the static route is taken with a fresh approach (byte/pointer decode of the
firmware image, not a constant sweep).

## Finding 1 - the AIC port-name tables are located [O]

The PBL AIC port names are real strings in `cpapp-b.bin` (17,892,024 bytes;
Ghidra VA = file offset + `0x108000`). A pointer table references them:

- **String table:** chip-wide debug port names of the form
  `PBL_AIC_PORT_<group>_<block>_<lvl>_<R/W><n>`, starting at VA `0xFA3B53`
  (`G0_CAM0_L1_R0`). Groups G0..G14+; blocks CAM, CAMTD, CLV, VPH, AUD,
  SRCD_EXT, ABB, CPU, DMAC0/1, PCIE0/1, ZDMA, TIM.
- **Pointer table:** VA `0x10E50D4 .. 0x10E54DC`, **258 flat 4-byte name
  pointers** in group order (first `G0_CAM0_L1_R0`, last `PBL_AIF_TIM_LOAD2`).
  The first pointer word is at file offset 16634068 (VA `0x10E50D4`). Confirmed
  by walking 258 consecutive valid name pointers until the value leaves the
  string VA range.
- **VPH pins [O]:** exactly **eight**, `G13_VPH_R1/R3/R4/R5/R7/R8/R9/R10` (no
  R2/R6), at table indices 233..240 (VA `0x10E5478..0x10E5494`). A separate
  `DCD_IP_VPH` set R0/R1/R4/R6/R7/R8/R9/R10 also exists as strings.

## Finding 2 - the router numbering is separate from the AIC index [O]+[I]

The unit-2 router record for input 15 (E9779/E9795) has header (A=0x16, B=0x4F):
group = A>>3 = **2**, channel = A&7 = 6, channel-select = B%32 = **15**, and
B = 2*32+15. So the router addresses input 15 as **(group 2, channel 15)**. The
AIC VPH pins are group **G13**, and the port table has **258 entries against
only 32 router inputs**. Therefore [I] the router (group, channel) numbering is
**not** the AIC port index: "input 15 <-> VPH_R pin" is not a lookup in this
table but a **hardware mux/routing configuration** (which VPH debug point feeds
the router input). This refines the discriminator premise - the "match of the
R-numbering against the input map" is a mux config, not a table read, which is
why E9779 found no name->input table reader: the mapping is hardware, not
tabular.

## Disposition

The row stays **OPEN**. The [U] is narrowed but not resolved: the physical
source is one of the eight `G13_VPH_R*` pins (or a `DCD_IP_VPH_R*` point), the
naming tables are located, and the link is a mux config; the mux/routing
configuration behind unit-2 input 15 is not in the port-name tables and was not
found. This is "pin naming, not gating for co-simulation" (the model already
supplies input 15 from the VPH_PNL tick, decided at F31-H6). The next static
step, if pursued, is the hardware routing/mux configuration of the unit-2 router
inputs (not the port-name tables), or a camera read of the live VPH register
owner (unavailable this session).

## Limits

- Static byte/pointer decode only; Ghidra VA convention (file offset + 0x108000).
  No run performed. No machine-code change.
- The pointer-table walk is [O]; the "router numbering is separate / the source
  is a mux config" reading is [I] (the router record arithmetic + the 258-vs-32
  entry mismatch + the G13-vs-group-2 mismatch).
- The exact VPH_R pin behind input 15 remains [U]; this record narrows it to the
  eight-name G13_VPH set and locates the tables, but does not resolve the mux.
