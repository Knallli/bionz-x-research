# E9360 - F12: standalone CP (E9358 flags) accepts an injected 0x033f ADF row over the link; the ADF handler `0x66a68a` is not reached in 150 s, no reply

Date: 2026-12-02. Scope: frontier F12 after E9356 and E9358. Goal: inject the head-28 row `0x92840747 len 8 cmd 0x033f` (`0d 20 3f 03 08 00 01 80`) into the standalone CP machine, read the CP reply and the CP RAM at `0x01A1463F`, and see whether the CP ADF service answers.

Decision: no opt-in and no change to the AP machine. The link path to the CP works (the CP takes the WRITE and the BELL), but the CP never reaches the handler, so no reply bytes and no RAM value were observed. The CP ADF consumer is the open point.

Labels: **[O]** observed; **[I]** inference; **[A]** assumption; **[U]** unknown; **[O-neg]** negative observation.

## 1. Inputs and tools

* CP image `artifacts/a6700-boot/cp-fw/cpapp-b.bin` (SHA-256 `61b7fe5c...23559`, E9348) [O].
* Runner `tools/research/a6700_cp_run.py` at HEAD `39d41813` (E9358), flags of E9358 section 4: the harness CP set (`_cp_runner_command`) plus `--cp-ospi-model --cp-ospi-flash artifacts/tests/a6700-nor-image/nor_flash.bin --cp-dram-window --cp-pc-sample --mmio-trace --mmio-stop off` [O].
* QEMU binary: `~/qemu-a6700-build/f25/qemu-10.0.0/build/qemu-system-aarch64` (the E9358 build, via `QBIN`) [O].
* Peer: `tools.research.a6700_link.Peer` in the AP role, handshake through `a6700_link_harness.connect_bounded`. Scratch driver (not committed): `f12_inject.py` in the session scratchpad.

## 2. Method

* The CP runner started with `--cp-link <socket>`. The harness path connects a reference AP-role peer and sends the HELLO.
* Injection, as the AP's bank-A publish of E9242 section 3.9 (one `WRITE`, three parts, then a `BELL`): (a) the 8 payload bytes at CP ring PA `0x03F9F000`; (b) a 32-byte `RingDescriptor(payload 0x03F9F000, len 8, dst 0x92840747, src 0x81CF61CD, status 1, waiter 0)` at PA `0x03F80020` (slot 0); (c) tail `1` at `0x03F80004`; (d) flag `1` at `0x03F81CE8`; then `BELL ch 0`.

## 3. Runs

| run dir (`artifacts/a6700-boot/`) | injection | wall | outcome |
| --- | --- | --- | --- |
| `f12-cp-idle1` | none, 30 s | 35 s | handshake ok, 0 CP frames |
| `f12-cp-inj033f` | payload `0x03F9F000` written to CP pool (space 2) | 90 s | refused: `WRITE space 2 is neither CP_RING nor the AP peer page` |
| `f12-cp-inj033f2` | payload in ring page, descriptor at `0x03F80000` | 90 s | refused: `PA 0x3f80000 len 32 ... the LOW head word (guest-owned)` |
| `f12-cp-inj033f3` | descriptor at `0x03F80020` | 90 s | accepted; CP logs WRITE #1 (4 parts) and `BELL ch 0 -> INTID 290`; no reply, no handler sample |
| `f12-cp-inj-early` | as `033f3`, injected right after the handshake | 150 s | accepted (same log); no reply; 0 samples in `0x0066A6xx` |

## 4. Findings

1. [O] The CP accepts the link WRITE and BELL for the ring layout above, and the line is wired (`INTID 290`, ch 0, edge). The CP-side reading of the descriptor is not logged, so it is not shown that the descriptor was consumed [U].
2. [O] After the handshake the CP runs PC activity with no UART milestone. Four CPUs: CPU 0, 1, 3 spin on a flag at `0x0062556C` (`[r6]=0x200001D3`), and CPU 2 polls `0x001521FC` with intermittent `0x005FB4xx` work and `0x00625Bxx`. This is not the idle `wfi` state of E9358 (`0x005E94F8`). It starts at about 7.5 s guest (sample n=15), so the earlier idle claim does not hold with this flag set [O].
3. [O-neg] No CP sample is in `0x0066A6xx` (the handler `0x66a68a` range) in any run, and the peer receives no `WRITE` from the CP (no reply) in 150 s.
4. [O] The MMIO trace at about 1.08 s guest shows CP writes to unmapped `0xF3A2F8xx` (`UNMAPPED write`), an unmodelled device window. This is a candidate for the CP's blocked boot, not verified [I].
5. [O] The CP DMAC model refuses several writes to the bank-A registers (`cp-dmac: refused write of unmodelled word`), so the CP's own ring consumer may not run as the link model expects [I].

## 5. Next boundary

1. Confirm the CP consumer of INTID 290: enable state and ISR entry (GIC `ISENABLER` for INTID 290 and the handler address), with `cp-pc-sample` at the ISR, one observer-free run.
2. Find why CPU 2 is in the `0x001521FC` poll: the memory address `[r1+r0]` and the device that owns it (`0xF3A2F8xx` is the first unmapped access).
3. Only after the row reaches `0x66A68A`: observe the reply and `0x01A1463F` (one labelled observer `xp` read), then build the AP-side opt-in.

## 6. Limits

* [A] Ring slot and tail and flag layout as E9241 (slot 0 at base + 0x20, tail at +4, flag at +0x1CE8).
* [O] No CP RAM was read. No opt-in or AP-side change was made, and no flag-off/flag-on pair exists for this row.
* Runs are not committed as receipts (`artifacts/` is ignored); the driver is a scratch file.
