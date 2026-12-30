# A40 AP SABIN vector units

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 1. Added 2026-12-24 (E6700065).

## Identity

- Side: AP.
- Units 0xF3070000, 0xF3080000, 0xF3170000, 0xF3180000 (av-cam unit table); INTID 0x2A + 3 x unit + channel [O].

## Status and options

- **model**: `apsabin`, default on; `=off` leaves the pages to the AP catch-all.

## Sources audited

- av-cam driver job start, interrupt table and handler (dh-playback notes Parts 8, 9) [O]. Not all av-cam paths checked.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Job SA_FILL_0x01 (black fill), run bit +0x04, channel status/pending/enable | runs eb-5, eb-7 | VGA-cache resize | yes | [O] job, [I] block layout, [A] timing 1 GB/s |
| Audio job from the unit's local window: ends on channels 0 and 2, writes nothing | run int-start-7 | encoder start | yes | [O], [A] timing 20 us |
| Sound program `PR_LPCME` (command level): shared-memory parameters, PCM / ES / AAUG rings, STOP with end flag | runs int-lpcm-6 to int-lpcm-19 | movie sound | yes | [O code], [I] byte order; output silent |
| Other SABIN programs | none run | - | no | [U]; reported, not completed |

## Code

- hw/arm/sony-a6700.c (`a6700_apsabin_*`, `a6700_create_apsabin`).

## Open

- No reset handler (E6700066 L3).
- Other programs [U].
- Sound is all zero (owner decision on an audible signal or microphone model).

## Records

- E6700065, E6700066 (check and review), E6700073
