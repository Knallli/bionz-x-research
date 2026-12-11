# E9802 - the delivery mechanism is named and every 0x4B7 candidate is typed-decoded as a non-sender; the display update-request producer is proven absent from every repository input; F31-H24 records its boundary

- Date: 2026-12-11
- Round: E9802 (F31-H24: delivery mechanism + candidate elimination)
- Frontier: `docs/a6700-cp/frontier/F31.toml` row F31-H24 (decided, supported; boundary recorded)
- Labels: [O] observed, [I] inference, [U] unknown
- Inputs: `a6700_binsearch consts` on appFw.so (`0x4B7`, JSON site list), av-cam.bin (`0x8F013A`, `0x902804B7`), cpapp-b.bin (`0x4B7` contexts); `a6700_disasm disasm` on the appFw/av-cam/CP sites; Ghidra MCP read-only typed decode on appFw.so (FUN_02d0d4dc, FUN_036180d4, assert-string symbol recovery); `rg --binary` literal sweep over the fixtures/overlays/images; E9425/E9416/E9422 cited for the CP receive path. No new run.

## 1. [O] The delivery mechanism needs no CP-side registration (E9425, re-cited)

The CP receive thread `0x55F42C` decodes each 32-byte link slot (`len` u32 `+8`, `dst` u32 `+0xC`, `src` u32 `+0x10`), allocates a message in the queue named by `dst` (`0x559190`) and posts `osal_snd_msg(dst, buf)` (`0x558AC4`, mode 0). **The queue object is created lazily by `0xBCF53A`** - a `dst` with no service still succeeds. Delivery to `0x902804B7` therefore only requires an AP-side writer of the slot `dst` field; no CP queue registration exists or is needed, which is consistent with the receiver `0x731962` being the only constructor of the qid.

## 2. [O] Every lone 0x4B7 candidate is typed-decoded as a non-sender

- **appFw.so (22 lone `movz/mov w?, #0x4B7` sites, E9800's weak candidates):** the two clusters (`0x23554D0/E8/F0`, `0x2D34F84/9C/AC` - two copies of one function shape) pass `0x4B7` as a first argument into helpers whose Ghidra typed decode recovers the C++ assert strings: `FUN_02d0d4dc` belongs to `scr7251_0005_controller::open_screen(const ds_screen_id&, const ds_screen_id&, const ds_screen_id&)` (`cons/create_controller_prop.h`) - **`0x4B7` is a `ds_screen_id`, a display screen identifier, not a queue key**; the other callee is `infra_wrapper_mpr::detail::set_ftp_transfer_target(...)` (`infra_wrapper_mpr.cpp`, FTP still-rec transfer ids). The remaining sites are struct-field stores of the same id family (e.g. `0x177DC04`: `mov w0,#0x4b7; str w0,[x1]`).
- **cpapp-b.bin (2 lone sites):** `0x20F7BE` is an id switch (`0x45D`/`0x4B8`/`0x4B7` -> r0) feeding a lookup `0x6DE39A`; `0x2B0BC6` passes `0x4B7` with id `0xF429FE` into a logging/config call `0x2A6B48`. Neither creates a queue. The only construction of `0x902804B7` remains the receiver `0x731968/70` (E9791/E9801 stand).
- **Data blobs:** an `rg --binary` sweep for the LE literal `B7 04 28 90` over the SD fixture, cp-fw overlays, av-cam.bin and vmlinux.bin finds no hit; the control (`C1 08 28 90` = `0x902808C1`, known to exist only as code constants) is likewise absent as a data literal, so the method is consistent. No config blob carries the qid.

## 3. [O] av-cam's osal stubs are load-time-resolved imports

The av-cam stub family used by the post helper `0x33818` and the E9780 relay (`0x2F028`, `0x2EFC4`, `0x2F0A0`, ...) are **indirect tail-jumps through the LIRO import table**: `adrp x8, base; ldr x8,[x8,#0x20]; ldr x2,[x8,#off]; br x2` - the implementation is filled in by the loader at run time. The actual transport for av-cam queue ops therefore lives host-side (the AP host osal: appFw `osal_snd_msg` per E9416/E9422 -> pcie-if.ko slot writer -> link DMA -> CP receive thread). av-cam's "post to `0x8F013A`" and the relay posts to `0x902808C1..C4` ride the same host transport; the slot `dst` field is written host-side.

## 4. Verdict: F31-H24 boundary recorded (no value forced, no model)

- [O] Delivery mechanism named (section 1); every candidate construction of the sender side is typed-decoded and eliminated (section 2); the av-cam transport indirection is named (section 3).
- [O] No repository input - AP user-space tree, av-cam.bin, vmlinux.bin, cpapp-b.bin, config/fixture data - contains a constant, pair, typed-decoded or data-literal construction of a send to `0x902804B7`.
- [I] The producer is therefore outside the scanned inputs: (a) run-time construction inside the AP kernel UIPC/appFw osal routing (the kernel and the host osal have never been decoded in this chain; E9791 rejected message injection as unfaithful), (b) the sub-micro (separate MCU firmware, not a repository input; the L3 lineage names sub-micro `ObjPower 0x0059000E` as an external producer class), or (c) an AP UI component fed from run-time configuration.
- **Boundary recorded (row F31-H24 -> supported):** the CP-side command router is named end to end (E9801), the delivery mechanism is named (E9425, section 1), and the wake stimulus producer is proven absent from every repository input (E9800 + E9802). Advancing the daemon wake past this point needs one of: the sub-micro firmware (external input), an AP kernel UIPC / appFw osal routing decode (a new frontier of its own), or a camera observation (not under the standing authorization). Fabricating the wake message would be a stand-in without a contract and stays rejected (E9791).

## 5. Repeatability

- Statics only; project tools (`a6700_binsearch`, `a6700_disasm`), Ghidra MCP read-only typed decode, one `rg --binary` literal sweep. No ad-hoc helper script was needed this round.

## 6. Correction (E9820, in place): a CP-internal runtime producer of 0x902804B7 exists

E9820 (run `gate-standin-e9820-post-c1`, `a6700_trace sends`, claim C9430) records
`osal_snd_msg(0x902804b7) x1` at ic 109121 with caller context lr `0x58fff6` — inside the
Board daemon task region. Typed decode of `0x58FFA0..0x590040`: the daemon event loop calls
`bl 0x558AC4` at `0x58fff2` (r0 = fp+1, a **resolved queue handle**; r1 = [sp+8]) and on
success calls `Board_Event_Post(0, 1, 0x22, 0xAF, ...)` via `0xBF2A46`. `0x558AC4` is the
osal send helper this record already named (section 1: "post osal_snd_msg(dst, buf)
(0x558AC4, mode 0)").

- **Section 4 item 2 ([O]) stands:** no repository input contains a *constant, pair,
  typed-decoded or data-literal* construction of a send to `0x902804B7`. The daemon's send
  was missed by that sweep because the qid rides a **resolved queue handle**, not a literal
  at the send site — the handle is held in a daemon local, so no `movw/movt` or data literal
  for `0x902804B7` exists at the call.
- **Section 4 item 3 ([I]) is corrected in place:** "the producer is therefore outside the
  scanned inputs" is incomplete. A CP-internal runtime producer **does** exist inside
  cpapp-b.bin — the Board daemon event loop — posting event reports to `0x902804B7`. This
  send fired **once** in the window (event reporting, `Board_Event_Post` 0x22 family ids
  0xAE/0xAF), **not per-frame**; the per-frame display-update driver remains the vcom peer
  (E9808/E9816). The F31-H24 frame-path boundary is therefore **not overturned** (the
  frame-cadence producer is still the external vcom peer), but the strong claim "no sender
  exists in any scanned input" is corrected to "a CP-internal runtime event-reporting
  sender exists; the per-frame driver is still the vcom peer."
- [U] (E9820, open): whether the daemon B7 send is a frame driver or pure event reporting —
  a future static pass (xrefs of the daemon's B7 handle / the 0x559190 receive source) can
  settle it. It fired once, not per-frame, so the frame-path conclusion is unaffected.
