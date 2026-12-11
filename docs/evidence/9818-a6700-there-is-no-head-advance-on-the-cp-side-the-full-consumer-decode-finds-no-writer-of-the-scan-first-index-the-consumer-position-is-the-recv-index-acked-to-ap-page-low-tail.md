# E9818 — there is NO head-advance on the CP side: the full consumer decode finds no writer of the scan's first index; the consumer position is the recv-index acked to the AP-page LOW tail; fire2's slot f(28) WAS DMAC-echoed to the AP page but the wake chain never fired on it

Date: 2026-12-11. Round E9818, continuing the stand-in line of E9813/E9814/E9815/E9816/
E9817. Tools: static typed decode only this round (`a6700_disasm disasm --cp --space
ghidra`, `a6700_refs who`, `a6700_ram` rung read) plus a re-analysis of the E9817 run
receipt (`gate-standin-e9817-wake-c1` stderr/gates). No new run (the rung-save run is
E9819). No camera, no host `/dev/mem`.

## Question

E9817 [I]: a second wake via ring injection is invisible to the guest because consumption
does not advance the HIGH head word +0x2000 and the scan stays pinned at n = head+1.
E9818's row (NEXT_SESSION item 9): NAME the head-advance mechanism — who writes
[0x03F82000], and what does the repeat protocol really use?

## Findings [O] — the static pass (one static pass = one record)

Full-function decode of the CP receive thread `0x55F42C..~0x560160` (1300-instruction
dump `artifacts/a6700-boot/analysis/notes/e9818/recv_thread_full.txt`) plus every helper,
scan wrapper and the second consumer:

1. **No head store anywhere in the consumer.** No `movw #0x2000` in the function; every
   absolute-address store enumerated: the thread state word `0x019CA550` (writes of 1 at
   0x55F7F6/0x55F948/0x55FA42/0x55FA68/0x55FC00), the per-slot result stamp at slot+0x14
   (LE32 of the post result — success path 0x55FAC2..0x55FAD2 writes 0, fail path
   0x55F8DC..0x55F8EC writes the code), stack buffers and message descriptors. The only
   ring words written: the recv-index ack bytes at [ctx+0x28]+0x3CE4..0x3CE7
   (0x55F5A0..0x55F5B6). **Never [base+0] = [0x03F82000].**
2. **Helpers clean:** `0xBD2E8C` (constant select + tail call 0xC12D18), `0xBD2288` /
   `0xBD22F0` (lock `0x019CA564` via 0xBD2E5E, body, unlock via 0xBD2E64; 0xBD22F0 also
   0xBD21A8 + 0xBD2CFA(0x019CA558)) — no ring-word stores.
3. **Scan wrappers are read-only:** `0xBD2620(idx, mode_flag, out)` and `0xBD265C(out,
   idx, mode_flag)` pick the table (mode 0 -> `0x016ADE20`, else `0x016ADED0`), compute
   ring_state = idx*0x58 + table + 0x2c, call the scan, return the slot pointer — the
   E9814-noted extra scan callers (sites 0xBD264A/0xBD2690).
4. **Second ring consumer named:** fn `0x55EF6C` (b.w 0x55F140 in fn `0x55F07C`, b.w
   0x55E8A2 in fn `0x55E86C`) polls ring idx0/mode0 via `0xBD2160` -> 0xBD2172 ->
   b.w `0xBD2620`, reads the slot bytes (same assembly shape as the receive thread),
   dispatches via `0x61B660`, touches `0x00E7CC80/88/90` — **no head store, no
   RXPOST-gated post**.
5. **Loop structure:** scan#1 (0x55F558) -> slot? -> ack+post -> scan#2 (0x55FC6C, via
   0x55FC18 cbz when [0x019CA554]==0) -> slot? -> `bne 0x55F57C` (re-consume) -> else
   empty path 0x55FC86 -> osal wait key `0x8F00013A` (0x55F91E/0x55FBD6) -> wake ->
   write 1 to 0x019CA550 -> loop.
6. **Record layout (rung `e9772c-e36004` read):** mode-0 record `0x016ADE20` idx0:
   +0x30 = **0x03F82000** (the scan base IS the HIGH head word), +0x50 = **0x03F83CE8**
   (flag-word pointer), +0x38/+0x44 = 0x4C. Mode-1 record base = 0x03FA2000, window idle
   (0/0). Rung: HIGH head/tail 26/26, recv-index 26, const 1, flag 0; LOW head/tail
   54/54.

## Findings [O] — the E9817 receipt re-analysis: the reply frame

`gate-standin-e9817-wake-c1/cp/stderr.log` lines 32-65 name the **CP->AP reply
mechanism**, one cycle per processed slot, both cycles after fire2's injection lines:

1. **body fetch (DMAC bank B):** `peer shadow 0x1e000 -> local 0x01e07a00 / 0x01e07880
   len 0x14` (pcs 0xBD2F5E/0xBD2F66/0xBD2F94; the stand-in body sits at shadow off
   0x1e000 = the slot operand's PA 0x03F9E000 relative to the ring base).
2. **echo frame (DMAC bank A pc 0xBD2F44 + link WRITE):** entry 0 = the slot itself
   (f(27) `0x03f82c60` -> shadow 0xc60; f(28) `0x03f82c80` -> shadow 0xc80), entry 1 =
   the recv-index (+0x3CE4 -> shadow 0x4), entry 2 = the HIGH const (+0x3CE0 -> shadow
   0x1ce8); the link WRITE frame delivers the 3 parts to the **AP page**: `0x403f80c60 /
   0x403f80004 / 0x403f81ce8` (frame #3244) and `0x403f80c80 / ...` (#3245).
3. **CP->AP BELL:** "gpio18 latch write ... -> 0xc4; doorbell P18.3 -> BELL ch 0 -> peer
   (sent 1694)".

The CP therefore acks its consumption position to the **AP-page LOW tail (+0x4)**.
**Fire2's slot f(28) WAS DMAC-processed** (echo frame #3245) — the ring machinery saw the
new slot — but the wake message chain never fired on it (WAKE_SLOT/WAKE_ENTRY/DISPATCH/
DISP_T0 stayed 1). RXPOST#2 (icount 143917, epoch 36004) is BEFORE fire2 (guest ~16002 ms
vs 17000 ms; epoch scale 2.25/ms anchored by fire1 at epoch 36004 = guest 16000 ms), so
RXPOST#2 is not f(28)'s post.

AP side (`ap/model.log`): the AP-page ring bookkeeping is ACTIVE during the run —
"ch 0 mode 0 PA 0x403f80000 flag=1 head=54 tail=47 (change 1400) epoch=37755",
"ch 0 mode 0 head=54 tail=60 ... epoch=36190", "ch 1 mode 0 PA 0x403fc0000 flag=0
head=3 tail=3 epoch=36070". The AP-side head=54 family matches the CP-page LOW head/tail
(54/54) — a distinct index set from the HIGH window (26 family). The three "refused"
lines are 2 unmodelled requests + 1 config note; **no protected-word refusal** — neither
side ever attempted a CP-page +0x2000 write.

## Inference [I]

**There is no head-advance on the CP side.** No decoded CP ring path — the receive thread
(full function), the three helpers, the two scan wrappers, the second consumer family —
writes the scan's first index word [0x03F82000]. E9240's [U] "no write found in any
decoded CP path" is strengthened from one scan to five functions plus helpers. The
consumer's true position tracker is the recv-index (+0x3CE4), acked per entry to the AP
page LOW tail (+0x4) via DMAC bank A + link WRITE + BELL. A repeat ring injection is
invisible to the MESSAGE CHAIN because the scan is pinned at f([0x03F82000]+1) — while
the DMAC echo path DID process f(28). The repeat stand-in must therefore either write the
scan's first index itself (head = n-1 after the tail advance — a producer-side emulation
of a writer that no decoded CP path performs) or E9819 must first name the real writer of
the rung value 26. F31-H28 stays open; E9817's first-hop result stands.

## Limits / [U] (candidates all named)

- (a) The writer of head=26 at rung time: the value tracked tail=26 during boot, so a
  boot-time writer exists. Candidates: the ring init/registration (whoever writes
  record+0x30), the doorbell ISR (INTID 290 / CP_LINK_SPI_CH0), the DMAC-done ISR
  (INTID 403, the pc-0x560D74 family). Fire1's doorbell did NOT write head (E9817's
  warning read 26 at fire2), so the boot writer is not the plain doorbell path.
- (b) RXPOST#2 identity — the stale re-post hypothesis (the scan re-finds f(27) because
  the first index never moves) is the strongest candidate, unproven.
- (c) The echo-frame <-> consumption correspondence (two DMAC cycles after fire2 for two
  slots, without two gated posts).
- (d) The LOW-vs-HIGH-vs-AP-page index-set relations (the 54 family vs the 26 family).
- This round ran no new guest code; the E9817 run belongs to the stand-in lineage
  (playbook §2c item 4). Static decodes are typed (`a6700_disasm --space ghidra`), not
  linear sweeps (F-214).

## Repeatability

- Static: `a6700_disasm disasm --cp --space ghidra --addr 0x55F42C --count 1300
  artifacts/a6700-boot/cp-fw/cpapp-b.bin` (dump kept); `a6700_refs who 0xBD2620/0xBD2160/
  0x55EF6C/0x55F07C`; `a6700_ram --rung e9772c-e36004 --cp 0x016ADE20/0x016ADF00/
  0x03F82000/0x03F83CE0/0x03FA2000`.
- Receipt re-analysis: `/home/simon/a6700-runs/gate-standin-e9817-wake-c1/`
  (cp/stderr.log lines 19-65, cp/pc_gates.log, .gate.json, ap/model.log).
- Notes: `artifacts/a6700-boot/analysis/notes/e9818/notes.md` (+ `recv_thread_full.txt`,
  `consumer2.txt`).

## Next (E9819)

Name the head=26 writer and settle the repeat protocol: (a) static — decode the three
candidates: the ring init/registration (construction sites of the tables
0x016ADE20/0x016ADED0 and the record+0x30 writer), the doorbell ISR for INTID 290, the
DMAC-done ISR (INTID 403 / fn around 0x560D74); (b) run — the same stand-in binary with
gates on SCAN 0xBD25AE, the DMAC issue pcs 0xBD2F44/0xBD2F5E and the second consumer
0x55EF6C, and **a rung save** (`a6700_gate_run --save-tag/--save-from` at epoch ~40000,
after both fires), then `a6700_ram` readback of ALL ring words (CP HIGH
head/tail/const/recv/flag, slots f(27)/f(28), LOW head/tail, record words, AP-page
equivalents) to settle [U] (b), (c), (d) at one epoch.
> **CORRECTION (E9819, in place; this record is not rewritten).** The headline claim
> "there is NO head-advance on the CP side" is REFUTED by direct watch evidence from run
> `gate-standin-e9819-wake-c1`: the head word `0x3F82000` IS written — `W1 0x3f82000 =
> 0x1b (27) pc 0xbd259c` and a second advance to `0x1c (28) pc 0xbd259c` — by the
> consumption helper **`0xBD24F2`** (reached via wrapper `0xBD24EC`, which forces the
> advance argument to 1), called from the receive thread's post-success path at
> **`0x55FAD8`** (right after the per-slot result stamp `slot+0x14`) and from fn
> `0x5607E8` at `0x560848`. The advance computes `head := (head+1) mod 62` (magic
> `0x84210843`) and stores it byte-wise at `0xBD259C..0xBD25A6`, gated by `cbz r6`.
> Root cause of this record's error: E9814 labelled the ring helper family at
> `0xBD25AE`, which is the GETTER (function B: byte reads of head/tail, slot math); the
> head-advance helper occupies `0xBD24F2..0xBD25AD` — a separate function that E9818's
> sweep never entered because it started at `0xBD25AE`. The receive-thread conclusion
> (no ring-word store inside fn `0x55F42C` itself) remains true — the store is in the
> callee — and the recv-index-ack conclusions (`+0x3CE4` acked to the AP-page LOW tail)
> remain true. The boot value head=26 is now explained: 26 boot consumptions through
> `0xBD24F2` (head 0 -> 26), not a mirror and not an unnamed writer. Claim C9428 is
> superseded in part; see claim C9429 (E9819).
