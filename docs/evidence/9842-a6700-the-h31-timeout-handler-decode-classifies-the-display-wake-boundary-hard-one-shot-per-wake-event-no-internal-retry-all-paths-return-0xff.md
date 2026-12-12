# 9842 — The H31 timeout-handler decode classifies the display wake boundary HARD: one shot per wake event, no internal retry, every path returns 0xFF

- **Date / round:** 2026-12-11, E9842 (after E9841 `473c035db`).
- **Claim:** C9448. **Frontier:** F31-H31 (CP SIO, INVENTORY C13). No run this round:
  the discriminator is static (project tools `a6700_disasm`, `a6700_refs`; Ghidra-vaddr
  discipline F-238). Receipts = the tool invocations cited per item + the E9822 receipt.
- **Question (NEXT_SESSION E9842, documented in E9841):** after the id-4 display request's
  synchronous SIO send returns BY TIMEOUT (~5000 epochs, status non-zero; E9821/E9822),
  does the display service retry/fall back (SOFT boundary) or hard-block (HARD boundary)?

## 1. Findings (every item [O] unless marked [U])

1. **`Sio_Packet_Send_Wait 0x57A42C` is the DEBUG wrapper (dead path, E9841):** sync send
   `bl 0xBCEFBB` to 0x740017 at 0x57A476, then a wait loop (0x57A4B4..0x57A4F4) comparing
   elapsed (helper 0xBD16E0) against **0x4C4B40 = 5,000,000**, waiting for the completion
   flag **[0x11A8004] == channel byte**; on timeout (0x57A4F6) it logs 'ch%d timeout'
   (string 0x57A560) and **always returns 0** (`movs r0, #0` at 0x57A518, common epilogue)
   - the timeout is LOGGED, not propagated. Never runs in co-sim (dead table 0x11A7EC8).
2. **The production id-4 path sends DIRECTLY:** `Display_Id4_SioRequest_Handler 0x731D52`
   calls `bl 0xBCEFBB` at **0x731EEA** (lr 0x731EEF = E9822's "id-4 0x731EEF x1"), not via
   0x57A42C. E9821's statement confirmed.
3. **The post-send branches (the decisive code):**
   - Send returns 0 (`cbz r0, 0x731F2E` at 0x731EEE) -> success path.
   - **Send FAILURE (non-zero, e.g. status 3):** builds {0xE, 2, 0, 0, status32}, posts via
     **0x72FCC8(0x10, buf)** (0x731F1E), frees via 0x55928C, `b 0x731E2E` -> **epilogue,
     returns 0xFF. NO retry, NO re-send.**
   - **Success with status byte [ctx+1] != 0:** builds {0x0F, 0x02, 0, 0, status8}
     (= 0x20F as 32-bit LE - E9821's "report 0x20F"), posts via 0x72FCC8(0x10, buf)
     (0x731F52), frees, writes DDB [0x16EFDDB]=2 (0x731F62), returns 0xFF.
   - **Clean success (status 0, `cbz r0, 0x731F5A`):** frees + DDB=2 + returns 0xFF; the
     wake on clean success comes from the completion-callback path (wake slot 0x731F68 ->
     0x73218C), NOT from this handler's return.
4. **Single epilogue at 0x731E2E** (`movs r0, #0xff; add sp, #8; pop.w {r8,sb,sl};
   pop {r4,r5,r6,r7,pc}`; prologue at 0x731D52 matches): **every decoded path returns
   0xFF**; the return value does not distinguish outcomes.
5. **0x72FCC8 = bounded error-post FIFO:** dest 0x10, validated (dest>>4 <= 0x18), table
   **0xD30F4C** (stride 12 -> 0xD3100C), count byte, bound count+2 <= 0x14 (20). Ledger
   (E9820) already characterizes it ("error paths post (0x1E/0x1F, 2, code) via
   0x72FCC8(0x10,...)"). **Consumer: `reads --offset 0xD30F4C --width 4` = 0 sites**;
   owner fn 0xD30950 indirect (pointer word 0xD2FA88, 0 direct calls) [U].
6. **Receipt backs the no-retry reading:** E9822 gate-e9822-xfer-cold "id-4 0x731EEF x1"
   over 12000 epochs - ONE id-4 send (each send blocks ~5000 epochs; a retry loop would
   produce several).
7. **Wake slot 0x731F68** (ledger entry): `bl 0x73218C` (wake producer) + sets
   [0x16EFDCC+0xF]=3 + references 0x1A17841 - the completion-driven wake, reached via
   callback 0x731C3C/0x731C3D, **requires the SIO peer response** (never comes in co-sim).

## 2. Verdict: HARD boundary

The id-4 display-request path is **one-shot per wake event with no internal retry**: a send
failure posts an error message (type 0xE) to the bounded FIFO and returns 0xFF; recovery
needs a NEW wake event, which needs either (a) an SIO peer response (completion callback ->
wake slot 0x731F68 -> 0x73218C -> B6) - absent, no model, owner-gated - or (b) a UI post to
0x902804B7 (H25 - never comes, E9791/H28+H31). The receipt (id-4 send x1) confirms no retry
loop fires. The error FIFO consumer is [U] (0 read sites) but cannot structurally create a
wake event (a wake needs the 0x73218C producer whose non-boot callers are H28/H31-blocked).
**HARD boundary - the display wake cannot recover in co-sim; H31's soft/hard sub-question
is decided (hard); the row's owner gate (E9823/E9824: SIO peer modeling) is untouched and
the row stays open.**

## 3. Reproducibility

Windows, repo root, venv python: `a6700_disasm disasm cp --addr 0x57A42C` (and 0x57A4B4,
0x731EC0, 0x731E2E, 0x731F3A, 0x731D52, 0x72FCC8), `strings-at cp --addr 0x57A524/0x57A548/
0x57A560`, `a6700_refs who 0x731D52 / 0xD30F4C`, `a6700_refs reads --offset 0xD30F4C
--width 4`. Notes: `notes/e9842/notes.md` (§0 three sentences, §2.1 items 1-7, §2.2 verdict).