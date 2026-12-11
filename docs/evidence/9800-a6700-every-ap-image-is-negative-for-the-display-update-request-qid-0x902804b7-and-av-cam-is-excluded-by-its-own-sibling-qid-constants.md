# E9800 — every AP image is negative for the display update-request qid; av-cam is excluded by its own sibling-qid constants; the wake source is scoped outside the scanned AP set

- Date: 2026-12-11
- Round: E9800 (follow-through of the E9791 wake boundary: who feeds CP queue `0x902804B7`)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H24 (opened, open)
- Labels: [O] observed, [I] inference, [U] unknown
- Inputs: `a6700_binsearch qid` over the whole AP user-space tree (`usr_full`);
  repeat over `lib` with `--window 32`; `a6700_binsearch consts` over
  `av-cam.bin` (a64, base `0xffffffc001000000`), `vmlinux.bin` (a64, same
  base) and `--cp`; `a6700_disasm disasm/xrefs` on av-cam and cpapp-b.bin;
  ad-hoc word dumper `notes/e9800/scripts/e9800_literal_table.py`
  (DEV_FRICTION entry same hour). No new run; the E9791 statics stand.

## 1. [O] The full AP-image sweep is negative

- `qid 0x902804B7` over the whole `usr_full` tree: **0 literals, 0 movz/movk
  pairs**; only lone low-half candidates (appFw.so 22, libInfraBluetooth.so 1,
  libInfraCCPF.so 3, libInfraMediaCommon.so 1, libInfraOptionInstall.so 1,
  libInfraRemote.so 1, libssl.so.3 1). Repeat over `lib` with `--window 32`:
  still **0 pairs** — the appFw.so candidates are lone `movz #0x4B7`.
- `consts 0x902804B7` / `0x002804B7` / `0x2804B7` over `av-cam.bin`: **0
  sites**; over `vmlinux.bin`: **0 construction sites** (one data literal
  `0x4B7` at file offset `0x569BF4`, no code builder).
- CP re-check: `0x902804B7` is constructed only by the receiver itself
  (`0x731968 + 0x731970`; E9791 stands). The CP `0x4B7` literal cluster at
  `0xCD1C30..0xCD2CB8` is a sorted ID data table
  (`0x100, 0x10C, 0x119, 0x4B7, 0x663, 0x848, 0x9DA, 0xBB7, 0xD57, 0xF20, ...`
  interleaved with ID-string words), not a queue-registration table.

## 2. [O] av-cam is excluded: it builds sibling CP qids as constants

E9791 left the AP side unsearched ("the IPC/UI layer feeds it"). This round
av-cam.bin — the image that talks to the CP board family — demonstrably
constructs the sibling CP relay qids of the same `0x9028____` family:
`0x902808AD` at `0xFFFFFFC0012FB2CC+D0`, `0x2FB300+304`, `0x2FB334+338` (the
E9780 Front/CA key relay `0x2FB2B0`) and `0x902808C1` at `0xFFFFFFC0012F9B94+98`
(the E9780 sub-command sender family `0x2F9B78`). The constant-construction
pattern for CP-bound qids exists in this very image, and `0x902804B7` is not
among it. [I] av-cam.bin is not the producer of the display update-request
queue.

## 3. [O] The av-cam 0x4B7 key sites post AP-local report records

Both av-cam `0x4B7` sites pack through the shared message packer
`0xFFFFFFC001033980` (599 xref call sites; w0..w7 -> 16-byte stack record) and
post via `0xFFFFFFC001033818`, which builds the literal qid **`0x008F013A`**,
allocates through `0x102F028(0x8F013A, buf, 0x30, 0)`, writes the header
`{2, 0x283, type, 0x10}`, takes service `0x910042` via `0x102EFC4`, copies the
16-byte record and releases through `0x102F0A0`:

- `0xFFFFFFC001033D40` (single caller wrapper `0x1033CCC` <- `0x1031B90`):
  queries `0x1036818` / `0x10371E0` / `0x102F078(0x2A, 0x283, out)`, posts key
  family **0x4A7 / 0x4A8 / 0x4B7**, shape `{0x40|0x80, 0, 0x8000, 0x34, 6,
  payload}`.
- `0xFFFFFFC00121A190` (single caller `0x21A090`): posts key family
  **0x2A6 / 0x2AA / ... / 0x4B7**, shape `{0x68, 2, 3, 3, obj, string-ptr}`,
  repeated block pattern.

These are AP-side report/telemetry IDs on queue `0x8F013A` (the AP-local
counterpart family of the CP board queue, E9776) — not the display
update-request path.

## 4. [O] The CP wake producer's callers are service-vtable entries

`Display_Info_Msg_Send 0x73218C`'s caller `0x730BBA` is a bare service entry
(no message args): `bl 0x73218C; bl 0x73225C` (CA task). Its neighbours are
CA-command senders (`movw r0,#0x10F; bl 0x72FCC8` family). [I] Display
operations reach the CP through the service dispatch as commands; the external
stimulus enters via the command router, not via a direct AP queue send.

## 5. Verdict: the producer is scoped outside the scanned AP set

- [O] No AP image constructs `0x902804B7`; av-cam is excluded by its own
  sibling-qid constants.
- [I] Ranked candidates: (1) **sub-micro** — the L3 lineage names sub-micro
  `ObjPower` (`0x0059000E`) as an external producer class feeding the AP UI
  (docs/architecture/l3-userspace-and-ipc.md); no sub-micro firmware is a
  repository input, and the E9791 "AP-issued display commands" reading is
  weakened by this sweep; (2) an AP user-space service with a run-time-built
  qid (would need an AP osal send-waist run gate); (3) a CP-internal relay from
  another received command family (section 4 shape).
- Next boundary (F31-H24 discriminator): name the CP-side dispatch that
  invokes the display-service vtable entries (router/service id of the
  `0x730BBA` family; `CA_Service_Vtable_Build 0xAF7E88` / the 0x47->0x49 router
  is the family precedent), check its registrations for an AP-side command
  family, then choose between a run gate and the sub-micro boundary.

## 6. Repeatability

- Statics only; project tools (`a6700_binsearch qid/consts`, `a6700_disasm
  disasm/xrefs`) plus one 20-line word dumper (DEV_FRICTION). Every address in
  this record was read this round; the av-cam VA space is
  `0xffffffc001000000 + file offset`.