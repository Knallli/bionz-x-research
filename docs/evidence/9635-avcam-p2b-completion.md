# E9635 — P2B completion: state-step handler replayed, VDF entry replayed

- **Date:** 2026-12-12
- **Target:** ILCE-6400 `av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`, base `0x635c6000` (same image as E9631–E9634).
- **Method:** Unicorn 2.1.4 original-code replay (`artifacts/analysis/ycpin/replay_p2b_rest.py`) of `0x6369ffcc` under three branch scenarios and of VDF entry `0x6371483c` with external callees stubbed/recorded; Capstone disassembly from E9631. Read-only.
- **Labels:** [C] observed. [I] inference.

## Observed

### State-step handler `0x6369ffcc` replayed — advance triggers exact [C]

Fake ctx (r4): `[+0x04]`→state-byte struct, `[+0x10]` channel dummy, `[+0x24c]` sentinel `0x77`, bytes `[+0x35a]`/`[+0x36a]` scenario-set. Fake params (r5): distinct words at +0/+4/+8/+0xC/+0x14/+0x1C/+0x24, flag byte `[+0x10]`, byte `[+0x20]=3`. Stubbed: logger context `0x639d3d68`→dummy, state getter `0x63c15e4a`→identity-on-byte (caller passes the state value in r0), logger `0x63d5ad58` (records field id from `[sp+0xc]`), query `0x63c57f20`→0, start helpers `0x6367900c`→`0xAA`, `0x63c57f40`→0, `0x6369f5a4`→`0xBB`, start pair `0x63678e50`/`0x63678dd8`→0, tail `0x6369f788`→0.

| Scenario | `[+0x24c]` after | Log fields | Recorded calls |
|---|---|---|---|
| A: `[+0x36a]=1`, `[+0x35a]=0`, params flag 0 | **8** | 0x419–0x423 + **0x439** | query, `0x63678dd8`, tail `0x6369f788` |
| B: `[+0x36a]=0`, `[+0x35a]=0x0F`, params flag 1 | **9** | 0x419–0x423 + **0x440** | query, start-actions `0x6367900c`/`0x63c57f40`/`0x6369f5a4`, `0x63678e50`, tail |
| C: both gating bytes 0, params flag 0 | unchanged (`0x77`) | 0x419–0x423 only | query, `0x63678dd8`, tail |

This pins the firmware-side advance trigger for the P2B question: the handler always runs its start/tail calls, but the state-field write happens **iff** `[ctx+0x36a]==1` (→8, log 0x439) or `[ctx+0x35a]==0x0F` (→9, log 0x440). Writers of those two gating bytes (producer ISR chain) remain outside this slice.

### VDF entry `0x6371483c` replayed [C]

With all external callees stubbed (prm_gen `0x63714040` and validator `0x63713aa8` returning a mapped dummy page with `[+0x118]=4`, getter `0x63709498`→dummy, `0x63c9de82`→1, others→0), the entry runs to completion returning `0x5` on the fake input (`{1920,1080,0,…}`). Recorded external calls on this path: `prm_gen(0x74000000, 0x72000000, 0x74000000, 0x74000000)` then `0x63ca91fc`. No encoder state field, pin payload, or MMIO was touched by the sampled path. Branches through the validator/dispatch stubs were not all exercised (stub returns steer the path), so this is supporting evidence for the E9631 display-side classification, not a full contract replay.

## Assumptions

- Logger/context/query stubs return canned values; the state getter stub is identity-on-byte (caller passes the state value in r0 per E9631 disassembly).
- VDF replay stubs steer control flow; recorded args are for the stubbed-return path only.

## Still open

- Writers of `[ctx+0x36a]` / `[ctx+0x35a]` (producer ISR chain) and of the ApiYcPin reply byte 1 (peer identity) — E9631.
- Whether state values 8/9 here are the QEMU `ENC_WAIT_ENCODE` exit states (needs paired QEMU run).
- VDF validator/dispatch branches beyond the stubbed path.

## Shard update

`yc-pin` → `SPEC_READY` (original-code replay of all three branch scenarios); `yc-pin.vdf-update` remains `DECOMPILED`; E9635 added to both items.
