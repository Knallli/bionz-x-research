# A43 AP video encoder core (Imola)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Added 2026-12-25 (E6700070).

## Identity

- Side: AP (CXD90057).
- Block: video encoder core, command-level model.
- Base / IRQ: `0xF3800000`, mailbox `0xF3804000`, INTID 41 [O].
- Clocks, resets and nets: [U].

## Status and options

- **model**, default on. The firmware is not executed.
- Options (`=off` controls): `imola`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Command channels: free buffers (`0x13`), channel ids (`0x0f`), events per mailbox, ring wrap | E6700073 | movie entry, recording | yes | [O code] |
| Picture commands `0x1e` / `0x1f` / `0x21`, H.264 and HEVC stream, `nal_info`, reorder | run int-movthm-11 | recording | yes (grey stand-in) | [I] fields, [A] values |
| Reading the input picture | - | recording content | no | [U] |
| Decoder commands `0x28`..`0x2f` | - | clip playback | no | [U] |

## Code

- hw/misc/a6700-imola.c.

## Contract

- Driver commands are answered with their events [O driver code]; the firmware is not executed.
- The stream is constant grey in the firmware's size, profile, level and rate; HEVC pictures are in reorder order with decode time two frames early (E6700073).

## Open

- A second open after exit (core held) is on an unlanded branch [I].
- The input picture is not read: clips are grey. Playback of a clip needs a decoder (owner decision).

## Records

- E6700070, E6700073
