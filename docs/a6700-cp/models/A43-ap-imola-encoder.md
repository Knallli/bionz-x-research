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

## Code

- hw/misc/a6700-imola.c.

## Contract

- Command channels: free buffers (`0x13`), channel ids (`0x0f`), events per mailbox, ring wrap: modelled yes; E6700073, [O code].
- Picture commands `0x1e` / `0x1f` / `0x21`, H.264 and HEVC stream, `nal_info`, reorder: modelled yes (stand-in stream); runs int-movthm-11, int-movpic-3, int-crash-2, [I] fields, [A] values.
- Reading the input picture (HEVC only, one sample per 32x32 block): modelled yes; run int-movpic-3, address relation [O], transport over the memory link [A] (E6700073 section 3.4).
- Decoder commands `0x28`..`0x2f`: modelled no; -, [U].
- Driver commands are answered with their events [O driver code]; the firmware is not executed.
- The stream has the firmware's size, profile, level and rate; H.264 and an all-zero input buffer give grey. HEVC pictures are in reorder order with decode time two frames early (E6700073).

## Open

- A second open after exit (core held) is on an unlanded branch [I].
- Picture times come from the exact frame rate; the writer cuts the sound at them (E6700073 section 3.7).
- H.264 content is grey. Playback of a clip needs a decoder (owner decision).

## Records

- E6700070, E6700073
