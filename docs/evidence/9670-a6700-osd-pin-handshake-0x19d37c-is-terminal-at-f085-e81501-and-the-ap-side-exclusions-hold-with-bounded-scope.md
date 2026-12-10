# E9670 — The VDFDisp OsdPinHandshake14 (0x19D37C) is terminal (state 0xD) at rung f085-e81501 and its only post with target id 0x9080003B is case 6 (sub 0); the AP-side exclusions (no AP/CP circular wait, +0x3AC0 table unread, 0x3ED0/0x3E6C are .dynstr offsets, SendASync/SendSync idle) hold with bounded scope

- **Frontier ids:** F31 (row F31-H8). Continues E9663, E9667 and E9668.
- **Source notes:** `artifacts/a6700-boot/analysis/notes/e9709` (R4) and `e9714`, `e9715`, `e9716`, `e9710` with run `e9710-g1` (R5). Working ids of a smaller local model; not material evidence.
- **Date:** 2026-12-10. **Scope:** offline: host disassembly of `cpapp-b.bin`, a rung read with `a6700_ram`, a byte scan of `cpapp-b.bin` and `dataflowInfraFramework.so`, the stored gate log of `e9710-g1`. No simulator run, no camera, USB, SD or `/dev/mem`.
- **Labels:** [O] observed, [O-neg] observed negative, [I] inference, [A] assumption, [U] unknown.
- **Identities:** `cpapp-b.bin` sha256 `61b7fe5c0ce227ea865d799b81fe77ae359b7c5dcd39d13c9c2241d9cad23559`; `usr_full/lib/dataflowInfraFramework.so` (306,496 bytes); rung `f085-e81501`.

## 1. Verdict

| # | Claim of the notes | Verdict |
|---|---|---|
| R4a | At rung `f085-e81501` the VDFDisp object `0x01FEA460` has `[+0x1104] = 0xD`, `[+0x10F8] = 2`, `[+0x10FC] = 7`, `[+0x1100] = 0x11`, `[+0x1108] = [+0x110C] = 3` | **CONFIRMED** [O] (`a6700_ram --rung f085-e81501 --cp 0x01FEB550 --len 0x20 --words`: `0x01FEB564 = 0xD`, `0x01FEB558 = 2`, `0x01FEB55C = 7`, `0x01FEB560 = 0x11`, `0x01FEB568/6C = 3`) |
| R4b | The only arm that sends with target id `0x9080003B` is case 6 (record `{0x1000, sub 0, len 0x18, ver 2, w 1, w 3}`) | **CONFIRMED** [O] for the arms that call `0x19C1B4` directly: in `0x19D3DE..0x19D88E` the only `mov r1, sl` before a `bl 0x19C1B4` is `0x19D66C` (case 6); `sl` is `0x9080003B` from the preload (`movw sl,#0x3b` `0x19D3A2`, `movt sl,#0x9080` `0x19D3B4`) and is overwritten (`0x19D464`, `0x19D5D6`) only on other arms. Limits: the four `0x66E878` bulk posts (cases 2, 5, 8, 11) are not decoded here; and E9663 shows `0x19C1B4` routes every record to module queue `0x90BF0274`, so `0x9080003B` is the logged target id, not a queue the handshake posts to directly |
| R4c | No arm builds a `0x102` sub type, so the F31-H8 kind-7 message does not come from this handshake | **CONFIRMED** [I] (the notes' per-arm table shows header subs 0 and 1 only, not re-decoded arm by arm here; the `0x102` builders are at `0x67887E` and `0x678A12`, E9665) |
| R5a | No AP/CP circular wait: the AP OSD cycle completes (11 `updateOsdTrans` cycles consumed, E9649) and the AP waits only on its own queue, the `0x7001`/`0x2001` reply and DMA done | **WEAKENED** to [I]: the CP-side facts are [O] from earlier records; the AP wait list is a static read of `av-cam.bin` that this check did not redo, and the driver of the 5.6 s resend is [U] |
| R5b | The `appFw.so` table of subcodes `0xF01C..0xF021` at `+0x3AC0` has no readers | **WEAKENED** to [O-neg, scoped]: six census methods in the notes found no reader (not re-run here); computed access by registers is the known blind spot of the offset index |
| R5c | `0x3ED0` and `0x3E6C` are `.dynstr` offsets, not message ids | **CONFIRMED** [O]: `.dynsym` entries 43 and 599 of `dataflowInfraFramework.so` have `st_name = 0x3ED0` (`..SetEntry_OsdNotifyOutput..`) and `0x3E6C` (`..GetEntry_OsdNotifyOutput..`); `cpapp-b.bin` holds neither as a dword (0 and 0) |
| R5d | `DataflowInfraSender::SendASync` / `SendSync` had 0 hits in `e9710-g1` | **CONFIRMED** [O-neg], caveat kept: `E9710_SENDASYNC` 0, `E9710_SENDSYNC` 0, `sig_miss=0`, `base=-` (the library mapping was never shown), control `E9710_CTL_MEMCPY` 696; CP `E9710_MATCHER` 14,384 hits and `E9710_CTL_POST` 899. A zero with no resolved base does not prove the library was mapped |

## 2. Facts [O]

- Jump table `tbh` at `0x19D3BE` (state `r5 = [obj+0x1104]`, `cmp r5,#0xd` / `bhi` `0x19D428`): 14 targets; case 13 is the epilogue (state stays `0xD`).
- Case 6 send: `mov r1, sl` `0x19D66C`, `add r2, sp,#0x34` `0x19D670`, `bl 0x19C1B4` `0x19D674`, `movs r0,#7` / `str.w r0,[fp]` `0x19D678..0x19D67E`.

## 3. Assumptions, failures, repeatability

- [A] One rung sample of a completed sequence cannot show whether case 6 ran or when; the handshake could have finished at any epoch before 81501.
- [U] Whether queue `0x928D0783` and registry key `0x90BF0274` are the same endpoint; who writes the peer replies of types `0x8000`/`0x8001`.
- Repeat: `a6700_disasm disasm cp --addr 0x19D3DE --len 0x4B0 | grep -E "sl|19c1b4|66e878"`; `a6700_ram --rung f085-e81501 --store <store> --cp 0x01FEB550 --len 0x20 --words`; the `.dynsym` read (index `0x3630 + i*0x18`, `.dynstr` `0xE3A0`).

## 4. Next boundary

The handshake is not the stall point; the producer of the per-frame `0x102` event and the per-pin gate state are (E9671).

## 5. Provenance

Map claims C9333 to C9335 (`docs/map/sources/qemu-a6700.toml`); frontier row F31-H8.
