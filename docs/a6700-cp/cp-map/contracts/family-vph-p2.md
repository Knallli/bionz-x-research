# CP family VPH-P2: polls, self-tests and model rules for the VPH-domain pages, cp-pipe, cp-hs and DCVP

Round 4, worker `c4h-vph`. Static analysis only (no emulator, camera or USB). Image `cpapp-b.bin` (VA = file offset + `0x108000`, ARM/Thumb mixed). Labels: **[O]** observed in disassembly or census; **[I]** inference; **[U]** unknown; **[A]** assumption a model must record; **[O-neg]** negative observation with the scan that supports it.

Companions: `f42a0000-vph-unit.md` (VPH unit core, sync INTIDs `0xC5`/`0xC6`, flag word `0x48`), E9480 (VPH/VFXMIX contract), E9481 (VPH task register contract), E9510 (cp-pipe and cp-hs census), E9523 (VPH has no model timer chain).

**Status: partial, not promoted to CONTRACT.** The poll and wait analysis (section e) and the HS trigger rule (section g.1) are complete for every poll the census flags in this family. The full register tables (c) and access sequences (d) are not complete for the large pages (`f42a6000`, `f42a7000`, `f42ae000`, `f5410000`, `f5411000`, `f4808000`): see section (h) for what is missing.

## (a) Identity and scope

| Page | Domain | Census (registers / sites / functions / polls) | Model status (section b) | Reach [I static] |
| --- | --- | --- | --- | --- |
| `0xF42A1000` | VPH | 4 / 5 / 1 / 0 | unmapped | task `0xB1` depth 4 |
| `0xF42A2000`, `0xF42A3000`, `0xF42A5000` | VPH | 1 / 1 / 1 / 0 each (single logger reads, `+0x004`, `+0x218`) | unmapped | not reached (`0xF42A5000`) or task `0xB1` depth 4 |
| `0xF42A4000`, `0xF42A8000`..`0xF42AD000` | VPH | 0 sites, table-indirect only (LOCATED) | unmapped | not reached |
| `0xF42A6000` | VPH | 320 / 1585 / 797 / 0 | unmapped | task `0xB1` depth 4 |
| `0xF42A7000` | VPH | 150 / 704 / 364 / 0 | unmapped | task `0xB1` depth 4 |
| `0xF42AE000` | VPH | 101 / 539 / 305 / 0 | unmapped | task `0xB1` depth 4 |
| `0xF4C06000`, `0xF4C30000`..`0xF4C33000`, `0xF4C46000`, `0xF4C48000`, `0xF54C1000` | DPLMON/DPLEXT/DCVP | 0 sites (LOCATED, table-indirect) | unmapped | not reached |
| `0xF4C49000` | DPLEXT | 13 / 36 / 8 / 0 (via pointer table) | unmapped | not reached |
| `0xF54C0000` | VPH (G11 DCVP) | 30 / 32 / 4 / 0 | unmapped | not reached |
| `0xF5410000` | PIPE (cp-pipe) | 342 / 2425 / 818 / 8 flagged, see (e) | mapped, plain storage | ISR `0xC5`, `0xC6`, `0xCA`, `0xCD` and tasks `0x33`, `0x34` at depth 2, early boot yes |
| `0xF5411000` | PIPE (cp-pipe) | 123 / 344 / 159 / 4 flagged, see (e) | mapped, plain storage | same closure as `0xF5410000` |
| `0xF4808000` | STOR (HS block) | 119 / 861 / 11 / 1 flagged, see (e) | mapped, plain storage | task `0x9A` depth 4 (census); caller of the trigger `0x00856F62` not reached from any static root |

Census numbers are from `cpmap_query page:0x...` (state DECODED/LOCATED as shown there). `0xF54C0000` is the G11 DCVP block of E9480 section 3 (port blocks `0xF54C1200/1280`).

**Brief claims checked:**
- **[O-neg]** The brief names `0x007945C0` as the `0xF54C0000` poll function. Its first 60 instructions and the next 45 contain **no loop**: it tests bit 0 of `+0x004` (`0x0079460A` branch), bit 1 of `+0x01C` (`0x00794612`), writes `+0x004` and `+0x010`, and calls AIC port helpers with the G11 indices (`0xDB`, `0xDC`, E9480 section 3). Its tail is an indirect `blx` (`0x00794660`). Census `0 poll candidates` is correct for this block.
- **[O]** The census flags `+0x808` and `+0xAF0` as polls in `0x00529E3C`. Both flagged instructions are **stores**: `0x00529F40` (`str r0,[r5]`, F5410808 := 0) and `0x00529F3C` (`str.w r0,[r1,r9]`, target F5410000 + a table-derived word, value 0). Neither is a load, so both are false poll candidates. The `+0xAF0` label is not established.

## (b) Current model status (QEMU, read-only)

- **[O]** `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c:4313`: `cp_create_regs(sysmem, "cp-pipe", 0xF5410000, 0x2000, false)`: plain storage over `0xF5410000..0xF5411FFF`. The comment states "no pipeline runs and no status bit is produced here". `0xF5412000` is not covered (E9510).
- **[O]** `sony-a6700-cp.c:4505`: `cp_create_regs(sysmem, "cp-hs", 0xF4800000, 0x10000, false)`: plain storage over `0xF4800000..0xF480FFFF`, so `0xF4808000` is covered.
- **[O-neg]** No region exists for `0xF42A....`, `0xF4C0....`, `0xF4C4....`, `0xF54C....`, `0xF5540000..` (grep of the model file). First touch of any of these stops with `cp.unmapped` (fail-closed).
- **[O]** No note under `artifacts/a6700-boot/analysis/notes` mentions `0xA46F66`, `0xF48081E0`, `0xF5410400` or `0xF5411404` (narrow `grep -rl`, 2026-12-03). No run has reached these polls.

**Consequence for the simulator:** on plain storage the cp-pipe self-tests in section (e) return a mismatch flag (boolean `r4`), and the cp-hs trigger in section (e) never completes (infinite loop, section g.1). Both are silent in the current model.

## (c) Register notes (polled, self-tested and trigger registers)

Offsets are from the page base. Access: R read, W write, RMW read-modify-write.

| Register | Access in this family | What the code tests, sets or clears | Accessor (VA of the deciding instruction) | Label |
| --- | --- | --- | --- | --- |
| `0xF5410000` `+0x000` bit 0 | RMW, pulse | `bfi` writes bit 0 from a table byte, then `0x00B7EE4A` sets bit 0, delays, clears bit 0 (`dsb` after each), then bit 0 is read back | `0x00B6E8CE`: store `0x00B6E900`, pulse call `0x00B6E904`, readback `0x00B6E908` | [O] |
| `0xF5410400` (`+0x400`) | W, R | writes a table entry W(i), readback compared with an expected entry E(i) | `0x00529884`: store `0x005298B4`, readback `0x005298C2`, compare `0x005298C4` | [O] access, [U] meaning |
| `0xF5410404` (`+0x404`) | W, R | writes W(i) from the same table, readback compared with the zero-filled table at `0x00529950` | `0x005298F4`: store `0x00529924`, readback `0x00529932`, compare `0x00529934` | [O] access, [U] meaning |
| `0xF5410408` (`+0x408`) | W, R | two self-tests with swapped tables: `0x00B6DD64` writes table A and compares table B; `0x00B6DDC2` writes table B and compares table A | stores `0x00B6DD98`, `0x00B6DDF6`; readbacks `0x00B6DDA6`, `0x00B6DE04` | [O] access, [U] meaning |
| `0xF5411400` (`+0x400`) | RMW (indirect), R | `0x00B8481C` (called from `0x00B7AEC4` at `0x00B7AEE8`) reads the register, sets bits 25:16 when arg == 1 (`orr` at `0x00B84842`, `orreq` at `0x00B8484C`) and clears them otherwise (`bfc` at `0x00B84846`), then stores at `0x00B84850`. The caller reads it back at `0x00B7AEF0` and compares with table word 1 (`0x00B7AEF6`). | `0x00B84850` (store), `0x00B7AEF0` (readback) | [O] access, [U] meaning |
| `0xF5411404` (`+0x404`) | RMW (OR-merge), R | `0x00B848C4` stores old OR arg (arg = word 0 of the table entry; `old` loaded at `0x00B848E0`, `orr.w` at `0x00B848EC`) to `0xF5411404` (`0x00B848F0`); `0x00B7AF7E` reads it back (`0x00B7AFAA`) and compares with word 1 | `0x00B848E0` (load), `0x00B848F0` (store), `0x00B7AFAA` (readback) | [O] |
| `0xF5411408` (`+0x408`) | R then W=0 | per iteration: read the register (`0x00B7AFF8`), then write 0 (`0x00B7B004`); compare an OR accumulator of `1<<i` with the value read | `0x00B7AFCA`: read `0x00B7AFF8`, clear `0x00B7B004`, compare `0x00B7B016` loop | [O] access, [U] meaning |
| `0xF4808000` `+0x1E0` | W then R (trigger) | guest writes 1 (`0x00A46F64`); spins while the **whole word** reads 1 (`0x00A46F66..0x00A46F6A`). No counter, no timeout | `0x00A46F5A`, caller `0x00856F74` (inside `0x00856F62`) | [O] |
| `0xF4808000` `+0x1E4` | R | bits 10 and 14 are copied into output bytes 0 and 1 of the record | `0x00A46F6C`, `0x00A46F74` | [O] |
| `0xF48080E4` (`+0x0E4`) | R | bits 10 and 14 copied into output bytes 2 and 3 | `0x00A46F7C`, `0x00A46F8E` | [O] |
| `0xF48080E8`, `0xF48080EC` | R, value discarded | loaded into `r3` and overwritten before use in this record copy | `0x00A46F80`, `0x00A46F84` | [O] (dead read here) |
| `0xF4808000` `+0x1E8`, `+0x1EC` | R | combined as one 32-bit record word: `+0x1E8` (low) plus `+0x1EC << 16` | `0x00A46FA0`, `0x00A46FA2`, `0x00A46FA8` | [O] |
| `0xF4808000` `+0x1F0`, `+0x1F4` | R | combined as the second record word, same form | `0x00A46FAA`, `0x00A46FAC`, `0x00A46FAE` | [O] |
| `0xF54C0000` `+0x004` | R, W | bit 0 tested (`0x007945D6`); written 1 (`0x0079463E`) and 0 (`0x00794664`) | `0x007945C0` | [O] |
| `0xF54C0000` `+0x010` | W | written 1 (`0x007945F8`) in the init path | `0x007945C0` | [O] |
| `0xF54C0000` `+0x01C` | R | bit 1 tested (`0x00794612`) when `+0x004` bit 0 is set | `0x0079460E` | [O] |

Table and expected-value facts used above (constants in the image; values are not reproduced here): the expected entries of the `+0x400` and `+0x404` self-tests and the table written by the `+0x408` self-tests **differ from one another in every position the code compares**, so a plain readback of the written value fails them (section e). The `+0x000` pulse test expects 0 and passes on plain storage because the pulse clears bit 0.

## (d) Access sequences and reach

- **[O] cp-pipe self-tests:** the code is in two groups. Group A (`0x00B6E8CE`, `0x00529884`, `0x005298F4`, `0x00B6DD64`, `0x00B6DDC2`) runs bounded write-and-compare sequences on `+0x000`, `+0x400`, `+0x404`, `+0x408`. Group B (`0x00B7AEC4`, `0x00B7AF7E`, `0x00B7AFCA`, on `0xF5411000`) runs bounded write-and-compare and read-clear sequences on the upper page. `0x00B7AEC4` writes `F5411400` indirectly through `0x00B8481C` (read-modify-write); `0x00B7AF7E` OR-merges `F5411404` through `0x00B848C4`. Both groups call logging helpers: `0x00B7ED80` builds a trace record before each access and stores to `0x016ABC08..` and through a stack-supplied pointer; `0x00B7EB14`, `0x00B7EB58`, `0x00B7EB8A`, `0x00B7EAD0` and `0x00B84900` log and touch the returned pointer, which is not established as MMIO [U]. `0x00B8481C` and `0x00B848C4` access their registers by literal address, not through a returned pointer.
- **[O]** None of the poll functions has a direct `bl`/`b` caller in the image (`a6700_disasm xrefs`, full image). They are reached through pointer tables, so the consumer of their return value is **[U]**.
- **[O] Reach:** cp-pipe reach is "early boot yes" (census, depth 2) through ISR `0xC5`, `0xC6`, `0xCA`, `0xCD` and tasks `0x33`, `0x34`. The VPH-unit sync ISRs `0xC5` and `0xC6` are the ones in `f42a0000-vph-unit.md`. `0xCA`/`0xCD` and tasks `0x33`/`0x34` are not decoded here.
- **[O]** The HS trigger `0x00A46F5A` is called only from `0x00856F62` (one direct caller at `0x00856F74`). That function is gated by a pointer at object `+0x1C` (`0x00856F6C`). It is not reached from a static root (census), so it is not expected in a boot path that the census can see.

## (e) Polls and waits (every flagged poll and every counted check in this family)

Exit condition and bound are read from the instructions. All loops are counted (`cmp rN, #K; bne`). No hardware spin is in the image **except** the HS trigger.

| Site (function, load VA) | Register | Loop bound | Exit / result | Value sequence a model must return | Plain storage gives | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| `0x00B6E8CE`, loads `0x00B6E908` (`0x00B6E900` is a store, census false positive for the load) | `0xF5410000` `+0x000` bit 0 | 2 (`cmp r6,#2`, `0x00B6E91E`) | returns flag `r4` (bit 0 set on mismatch) | bit 0 after the pulse = 0 for both entries | 0 (pulse clears bit 0) | **bounded, passes** |
| `0x00529884`, load `0x005298C2` | `0xF5410400` | 5 (`cmp r6,#5`, `0x005298D2`) | flag `r4` | readback equal to the expected entry at each step | mismatch at all 5 steps → flag 1 | **bounded, fails on plain storage** [O] |
| `0x005298F4`, load `0x00529932` | `0xF5410404` | 5 | flag `r4` | readback equal to zero-filled entry | mismatch at 2 of 5 steps (entries 3 and 4) → flag 1 | **bounded, fails on plain storage** [O] |
| `0x00B6DD64`, load `0x00B6DDA6` | `0xF5410408` | 5 (`0x00B6DDB6`) | flag `r4` | readback equal to table B entry | mismatch at all 5 → flag 1 | **bounded, fails on plain storage** [O] |
| `0x00B6DDC2`, load `0x00B6DE04` | `0xF5410408` | 5 (`0x00B6DE14`) | flag `r4` | readback equal to table A entry | mismatch at all 5 → flag 1 | **bounded, fails on plain storage** [O] |
| `0x00B7AEC4`, load `0x00B7AEF0` | `0xF5411400` | 2 (`cmp r6,#2`, `0x00B7AF06`) | returns flag | step k: after `0x00B8481C` with table word 0 of entry k (read-modify-write, row above), the value must equal table word 1 of entry k (full 32-bit compare, `0x00B7AEF6`) | depends on the initial value and the table words; not evaluated in this round | **bounded; plain-storage verdict [U]** |
| `0x00B7AF7E`, load `0x00B7AFAA` | `0xF5411404` | 4 (`cmp r6,#3`, `0x00B7AFBE`) | returns flag | step k: after the OR-merge old OR word 0 of entry k (`0x00B848C4`), the value must equal table word 1 of entry k (`0x00B7AFB0`); the OR accumulates over the four steps | depends on the initial value and the table words; not evaluated in this round | **bounded; plain-storage verdict [U]** |
| `0x00B7AFCA`, load `0x00B7AFF8` (`0x00B7B004` is a store) | `0xF5411408` | 10 (`cmp r5,#0xA`, `0x00B7B014`) | returns flag | read before each clear equals the OR of `1<<j` for j <= i (thermometer `2^(i+1)-1`) | the value read after the previous clear is 0, so step 1 fails | **bounded; fails on plain storage** [O]/[U] |
| `0x00529E3C`, census sites `0x00529F40` (store) and `0x00529F3C` (store) | `+0x808` (F5410808); `0x00529F3C` targets `F5410000 + a table-derived word` (data-dependent) | loop back-edge `blt` at `0x00529F42` (to `0x00529E7A`); count not re-derived here | returns flag, or -1 when a lookup helper fails (`0x00529F66`) | none: the flagged instructions are **stores**, not loads | n/a | **false positive** [O] |
| `0x00A46F5A`, load `0x00A46F66` (census: 1 poll candidate) | `0xF48081E0` | **none** (`beq 0x00A46F66`, `0x00A46F6A`; no counter, no timeout) | exits only when the whole word is not 1 | after the guest store of 1, the next read must return a value other than 1 | the word stays 1 → **infinite loop** | **unbounded, see g.1** [O] |

Census candidates with no loop: `0xF5410000` `+0x808` and `+0xAF0` (stores, above). The census candidate list for `0xF5411000` also flagged `+0x408` load `0x00B7B004` (a store, same as above).

Waits that are not polls: none in this family's code paths (the VPH wait on flag `0x48` is in `f42a0000-vph-unit.md`).

## (f) IRQ sources

- **[O]** No INTID is raised by any poll in this family. The cp-pipe reach uses INTIDs `0xC5`, `0xC6` (VPH sync, see `f42a0000-vph-unit.md`), `0xCA` and `0xCD` (not decoded here).
- **[O]** The HS trigger has no interrupt: completion is the register's own value (`+0x1E0 != 1`).
- **[O]** The DCVP path (`0x007945C0`) has no wait and no interrupt in the code shown.

## (g) Minimal MODEL SPEC (opt-in, default off, fail-closed)

1. **HS trigger `0xF48081E0` (required, to avoid a silent hang).** Rule: the guest store of 1 to `+0x1E0` starts one operation. The model completes it immediately (no timing), and the **next and every later read** of `+0x1E0` returns 0 (self-clear). This is the only value the loop needs: `cmp r2,#1` at `0x00A46F68` must fail. [A] The self-clear is an assumption; the code only requires the word to be different from 1. Record it in the model. Default (no opt-in): keep plain storage, but **stop the run** with a message when the same read has returned 1 for N reads (N = 1000 as a model-side bound), so the hang is visible. Do not add a silent 0.
2. **HS record (`+0x1E4`, `+0x0E4`, `+0x1E8`, `+0x1EC`, `+0x1F0`, `+0x1F4`).** Plain storage is sufficient for reads; the record content is not decoded (unmodelled meaning).
3. **cp-pipe self-tests (`0xF5410400`, `0xF5410404`, `0xF5410408`, `0xF5411400`, `0xF5411404`, `0xF5411408`).** Plain storage fails the counted functions at `0x00529884`, `0x005298F4`, `0x00B6DD64`, `0x00B6DDC2` and `0x00B7AFCA` (section e). The `0x00B7AEC4` and `0x00B7AF7E` verdicts depend on the initial values of `F5411400`/`F5411404` and on the table words; they are [U] because the store is a read-modify-write or an OR-merge, not a plain store. Do **not** make them pass by a host shortcut (that would replace firmware behaviour with a host decision). Keep plain storage, and record the flag values in the run log. A model that reproduces the real results needs the runtime probe P2 below first.
4. **cp-pipe `+0x000` pulse (`0xF5410000`).** Plain storage is correct: the pulse sets and clears bit 0 in software, and the readback is 0 for both entries.
5. **DCVP `0xF54C0000` (`+0x004`, `+0x010`, `+0x01C`).** Plain storage with bit 1 of `+0x01C` returning the value last written by the guest. [A] This only applies once the page is mapped; it is not mapped now.
6. **Not modelled:** the logging helpers (`0x00B7ED80` and the wrappers), the AIC port protocol of the G11 indices (`0xDB`, `0xDC`, E9480), VFXMIX, the DPL readers and the VPH register file.

## (h) Open questions and needs-runtime probes

- **[U] Consumer of the self-test flags.** No direct callers exist (section d). The pointer tables that reach `0x00529884`, `0x005298F4`, `0x00B6DD64`, `0x00B6DDC2`, `0x00B7AEC4`, `0x00B7AF7E`, `0x00B7AFCA` must be traced (static, `cpmap_query fn:` on the table entries) before saying whether a flag stops boot.
- **[U] Meaning of the table constants.** The expected entries are not the written entries; whether the real register computes them (a status or a mirror) is unknown.
- **Probe P1 (needs-runtime, HS):** page `0xF4808000`, register `+0x1E0`; expected: after the store of 1 at `0x00A46F64`, the next read returns the value the real device produces (0 expected); CP code `0x00A46F66`. Run only if the trigger path is reached; a plain-storage run is expected to stop at this loop without a trap.
- **Probe P2 (needs-runtime, cp-pipe):** page `0xF5410000`, register `+0x400`; expected: readback after the store at `0x005298B4` equals the expected entry at `0x005298C4` (compare `r0`/`r1` values at that VA for each of the 5 steps); CP code `0x00529884`. This tells whether the real device mirrors the written value or computes another.
- **Probe P3 (needs-runtime, cp-pipe upper):** page `0xF5411000`, register `+0x400` (F5411400); expected: the value read at `0x00B7AEF0` after the read-modify-write in `0x00B8481C`, with bits 25:16 set for arg == 1 and cleared for arg != 1. CP code `0x00B7AEC4`.
- **Gap G1:** full register tables (c) for `0xF42A6000` (320 registers), `0xF42A7000` (150), `0xF42AE000` (101), `0xF5410000` (342), `0xF5411000` (123) and `0xF4808000` (119) are not decoded here; the worker file decodes only the registers in this document. Their census states stay as they are.
- **Gap G2:** `0x00B84900` (logging-touch helper) is not decided: the pointer it touches is not established as MMIO. `0x00B8481C` and `0x00B848C4` are decided: they write `F5411400` and `F5411404` by literal address (section c). Their callee `0x00B7ED80` is not traced for writes to those registers (assumption [A]).
- **Gap G3:** VPH and DCVP pages `0xF42A4000..0xF42AD000`, `0xF4C06000..0xF4C49000` and `0xF54C1000` have no direct device access in the census (table-indirect); their contracts need the pointer-table dispatch, not this pass.
- **Gap G4:** the INTIDs `0xCA` and `0xCD` and the tasks `0x33`, `0x34` that reach cp-pipe are not identified here.

## Evidence used

- Disassembly (`tools.research.a6700_disasm disasm --base 0x108000 --arch thumb|arm --space vaddr`), VAs as cited in each row.
- `tools.research.cpmap_query page:0x...` for the seven page groups (census counts, poll candidates, reach).
- `tools.research.cpmap_indexer slice` for the LOCATED keys in the worker file.
- Table reads from the image (plain byte and word reads at VA offsets; values not reproduced here).
- E9480 (sections 3, 6), E9481, E9510, E9523, `sony-a6700-cp.c:4313` and `:4505`.
- Narrow `grep -rl` of `artifacts/a6700-boot/analysis/notes` for the poll addresses: no match.
- R4 retry (verifier v13): `artifacts/analysis/cpmap/workers/r4/retry-stor-vph.json`; disassembly windows in `artifacts/analysis/cpmap/workers/r4/retry-scratch/`.
