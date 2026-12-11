# E9812 — F31-H30 answered: the QID-0x13A responder is cpapp's own live OSAL sync service (87 handler calls, all 8 region lookups succeed), and the slot-1 receiver is proven dead in this firmware generation (no constructor + zero firings in the boot window)

Date: 2026-12-12. Round E9812, row **F31-H30** (`docs/a6700-cp/frontier/F31.toml`),
static first then ONE cold boot-window run. No camera, no host `/dev/mem`, Ghidra MCP
read-only. Log-only gate run (no pokes, no probe fence needed).

## Question (as opened by E9811)

Name (a) the responder that services the vcom region lookup on QID `0x13A` (the handle
`0x8F013A` whose sync service answered `set_vcom_ptr 0x2343E8`'s boot lookup with the
region base) and (b) any code that constructs the vtable `0xD324B0` object or calls its
slot-1 receiver `0x730BBA` — or prove their absence over the image.

## Static findings [O]

1. **Radix arithmetic corrected.** `FUN_00BCF53A` indexes FOUR levels: L1 = `qid>>9`,
   L2 = `(qid>>6)&7`, L3 = `(qid>>3)&7`, final = `qid&7` (E9811 used three and read the
   wrong entry). Correct chain at rung `e9772c-e36004`:
   `[0x11DF8D0] = 0x01CF7AC0` -> L2 `[+4*4] = 0x01CF7B00` -> L3 `[+7*4] = 0x01CF7B40`
   -> final `[+2*4] = 0x01CF7B48` -> **entry `0x01CF7B80`**: registered (+0xC = msg
   buffer `0x01C35F40`, +0x14 = state `0x01D00340`, +0x1C = lock). The E9811 "service
   live at boot, unserviceable at 36004" reading was this wrong entry and is superseded.
2. **Responder chain named.** State `0x01D00340` = {+0x8 = `0x00BCF7D5` (generic OSAL
   sync dispatcher), +0xC = `0x100`, +0x10 = `0x5A`, +0x14 = `0x0055B189` (channel
   handler), +0x18 = `0x008F013A` (self handle)}. `0xBCF7D4`: lock(entry+0x1C), call
   `[state+0x14](msg+0x18, handle)`, unlock. **Channel handler = `0x55B188`** (no Ghidra
   function; decoded via `a6700_disasm`): dispatches on the payload halfword — ops
   ≤ `0x8011` go to a 9/0xA/0xB check; ops `0x8012..0x801C` a tbb switch over the
   `0x19CA488..0x19CA49C` table; the 9/0xA path tails into `0x522298`.
3. **No other writer of the region pointer.** All 10 materialization sites of
   `0x16EF8D0` are accounted: `set_vcom_ptr` writes (0x23448C region, 0x234508 fallback-1,
   0x2346B4 copy) and seven READS in the display module (0x731680, 0x7317F2, 0x731BDA,
   0x731E96, 0x73207E, 0x7321F2, 0x732266 — all reads through the pointer).
4. **The whole vtable farm is unconstructed.** `0x73061E` (slot 0 of class `0xD324B0`)
   is slot 0 of EIGHTEEN vtables `0xD32210..0xD324C0`; `binsearch consts` builds none of
   `0xD324B0`/`0xD32210` and no image data word references any of them (limits:
   runtime-computed table copies not excluded).

## Run — `gate-e9812-responder` (COLD, log-only) [O]

Cold boot because the decisive window precedes every pinned rung (reason recorded in
`--cold`). Preset `e9772-head`, epoch 40000, gate file
`artifacts/a6700-boot/gates/e9812_responder_gates.txt`. Receipts under
`/home/simon/a6700-runs/gate-e9812-responder` (verdict `peer-stop` at 309.1 s wall =
the designed stop at epoch 40000, not a failure; `EXIT total_icount=2940179211`,
gates=9 reached=5; image `61b7fe5c…`, qemu `1521a1ee…`, backup ms-lg `942a3723…`).

- `VCOMINIT 0x2343E8`: **1** — `set_vcom_ptr` runs exactly once (icount 169.05M).
- `LOOKUP 0x730CD2`: **8** — the eight region lookups of the decompile.
- `LKSUCC 0x730D3E`: **8** — **all 8 lookups succeeded**.
- `FALLBACK1/2 0x234514/0x23452C`: **0/0** — the fallback never ran, so `[0x16EF8D0]`
  receives the base-path value (rung-consistent `0x051CC5A0`; the static "op 0xB is a
  no-op" reading of `0x55B188` is superseded by the receipt).
- `RESPOND 0x55B188`: **87** — the sync handler is alive across the whole window
  (icount 158.0M..1807.5M, vcpu 0..2). The channel is cpapp's general OSAL sync service,
  not an external peer's mailbox.
- `SLOT1 0x730BBA`: **0**; `WAKESLOT 0x731F68`: **0** — neither the receiver slot nor
  the wake slot ever fires in the boot window.
- `CONTROL 0x1E396C`: 7134 — the machine is live to icount 2.94e9.

## Answer

(a) **Responder named**: the QID-`0x13A` responder is cpapp's own OSAL sync-service code
(entry `0x01CF7B80` → dispatcher `0xBCF7D4` → handler `0x55B188`), alive and servicing;
all eight `set_vcom_ptr` region lookups succeed and the region base lands in `cp.dram`.
`tomco.txt` is the CP sub-core configuration (memcfg `0x24800000@0x1B800000`, tmon,
boottime), not an external sub-micro image.

(b) **Receiver proven dead**: the vtable `0xD324B0` object has no constructor in the
image (the whole 18-vtable farm does not), and slot-1 `0x730BBA` never fires across the
boot window. **The daemon wake does not repeat per frame in this firmware generation**;
E9485's per-received-frame [I] is refuted (E9485 left uncorrected per the evidence
rules; this record supersedes it).

## Consequences

- F31-H30 → `resolved`. F31-H28's model decision now has a concrete contract: the sync
  service is up; making `Display_Info_Msg_Send` repeat is a NEW producer decision on the
  CP side, not a peer repair. The remaining stand-in path stays playbook §2c item 4
  (item-1 probe already tried and written, E9804).
- The frame-path wake chain bottoms out at: boot post (done, E9807/E9810) + a producer
  that does not exist in this generation. Advancing the co-sim draw needs either the
  opt-in stand-in delivery or an owner decision to model a new producer.