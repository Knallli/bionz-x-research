# E9814 — the CP ring scan 0xBD25AE is confirmed on the receive path, but its base is the runtime pointer [r4+0x30] and the E9240 HIGH-window tail is a distinct index set from the words at page+0x0/+0x4

Date: 2026-12-11. Round E9814, a static single pass refining E9813 (the `standin-wake-cmd`
stand-in, playbook §2c item 4, ran negative in E9813). No run, no camera, no host
`/dev/mem`, Ghidra MCP read-only. Tools: `a6700_refs`, `a6700_disasm`, `a6700_ram` (rung
read), all project tools.

## Question (as opened by E9813)

E9813 root-caused the negative stand-in run to the CP ring scan `FUN_00BD25AE` being
index-driven and assumed the scan base was `0x3F80000` with an "index pair at
0x3F80000/0x3F80004". This round (a) confirms the scan is on the receive path, (b) pins
the scan's real base, and (c) records the ring index protocol so the stand-in fix can be
directed.

## Findings [O]

1. **The scan is the receive-thread slot finder.** `a6700_refs who 0xBD25AE`: direct calls
   from `0x55F558` and `0x55FC6C`, both inside fn `0x55F42C` (the CP receive thread), plus
   helpers `0xBD264A` (in `0xBD2620`) and `0xBD2690` (in `0xBD265C`). E9813's premise that
   the scan is on the receive path holds.
2. **The scan is a read-only getter.** `a6700_disasm` (thumb): `base = [ring_state+4]`;
   `A = LE32[base+0..3]`, `B = LE32[base+4..7]` (clean little-endian); `A==B` -> `*out = 0`
   (empty); else `*out = base + ((r4|r3)<<5)` with `r4 = 0x7FFE0 & ((A+1)<<2)`,
   `r3 = (A+1)&7`. The scan never stores to base+0/base+4.
3. **The scan base is a runtime pointer, not 0x3F80000.** Receive-thread entry `0x55F42C`:
   `mov r4, r0` (r4 = the thread context arg); `0x55F442: add.w sb, r4, #0x2c` ->
   `sb = r4+0x2c`; at the call `0x55F554: mov r0, sb`, so `ring_state = r4+0x2c` and
   `base = [ring_state+4] = [r4+0x30]`. Helper `0xBD2620` builds the same shape:
   `ring_state = idx*0x58 + table(0x016adED0/0x016adE20) + 0x2c`, base at record +0x30.
   E9813's scatter match against the emulator AP-write log (slot `0x3f83860` = scatter(115)
   with base `0x3F80000`) measured the AP's WRITE positions, not the scan's read base — the
   two were conflated; E9813's "base 0x3F80000" was an unverified assumption.
4. **Live rung ring state — distinct index sets.** `a6700_ram` rung `e9772c-e36004`, CP
   page `0x3F80000`: `[0x3F80000] = 0x36 (54)`, `[0x3F80004] = 0x36 (54)` (the words at
   page+0x0/+0x4); HIGH head `+0x2000 = 26`, HIGH tail `+0x2004 = 26`; HIGH const
   `+0x3CE0 = 1`, HIGH receive index `+0x3CE4 = 26`, HIGH flag `+0x3CE8 = 0`. The
   page+0x0/+0x4 pair (54/54) is DISTINCT from the E9240 HIGH-window tail (+0x2004 = 26)
   and receive index (+0x3CE4 = 26): multiple index sets coexist on one page.
5. **E9240 §5.4 is the authoritative ring protocol.** CP page for `idx = 2*ch+mode` is
   `0x03F80000 + idx<<17`, AP page `0x403F80000 + idx<<17`. The AP->CP request path (HIGH
   window): AP writes tail `+0x2004`, slot `+0x2020 + off(tail)`, publishes flag `+0x3CE8 =
   1`, then doorbell; the CP consumer/receive index is at `+0x3CE4` (per ack,
   `0x55F5AA..0x55F5B6`). Indices are mod 62, little-endian; a jumping tail is refused, not
   wrapped. Protected words (emulator `cp_link_protected`): LOW head 0x0000, LOW const
   0x1CE0, LOW send index 0x1CE4, HIGH head 0x2000, HIGH const 0x3CE0, HIGH receive index
   0x3CE4 — an AP CP_RING write may not touch them.

## Inference [I]

The AP->CP ring is tail-driven (E9240). The E9813 stand-in wrote a slot at a fixed PA
without writing the tail (+0x2004) or publishing the flag (+0x3CE8), so the CP consumer read
the slot at the current tail position and missed it. A working stand-in must drive the real
discovery mechanism — tail + flag + slot at the tail's scatter position — not a fixed PA.

## Limits and next step [U]

- The scan base `[r4+0x30]` is a runtime pointer; its value and the relation between the
  scan's index pair (`[base+0]/[base+4]`) and the E9240 HIGH tail (+0x2004) are not yet
  resolved: which page/window the receive context r4 binds, and whether the scan or a
  direct HIGH-tail read discovers the inbound request slot.
- Next: locate the receive context r4 on the rung (thread-creation arg / ring control table
  `0x016adED0`), read `[r4+0x30]`, confirm the bound page/window; then revise
  `standin-wake-cmd` to write the tail (+0x2004), the slot at the tail's scatter position,
  and the flag (+0x3CE8) — or record the boundary that the ring index protocol is the model
  gap. The wake delivery to `0x902804B7` stays the single open link; fabricating the wake
  message stays rejected (E9791).

## Repeatability

- `a6700_refs who 0xBD25AE` (cpapp-b.bin default image).
- `a6700_disasm disasm --cp --space ghidra --addr 0xBD25AE --count 70` and
  `--addr 0x55F42C --count 40` / `--addr 0x55F530 --count 44` on
  `artifacts/a6700-boot/cp-fw/cpapp-b.bin`.
- `a6700_ram --rung e9772c-e36004 --cp 0x3F80000/0x3F82000/0x3F83CE0 --len 16 --words`
  (store `\\wsl.localhost\Debian\home\simon\a6700-xfs\store`).
- E9240 §5.4: `docs/evidence/9240-a6700-cp-ap-link.md` lines 623-667.