# C43 CP audio DMA (`cp-audio`)

Status: model
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 2. Added 2026-12-30 (E6700073).

## Identity

- Side: CP (Cetus, AArch32).
- Block: audio capture DMA and frame counter.
- Base / IRQ: `0xF48A1000` (ports), format register `0xF48A0C20`, frame counter `0xF48ABE14` [O].
- Clocks, resets and nets: [U].

## Status and options

- **model**, default on.
- The `=off` control is the option `cp-audio`; it is in the manifest of emulators `a6700-int`, not yet of `main`.

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700-cp.c (`cp-audio`).

## Contract

- Capture ring with write pointer computed on read, byte rate from the format register: modelled yes (silence, 48 kHz); run int-aud-4, [O] driver, [A] silence.
- Frame counter following the receive tick: modelled yes; E6700073, [I].

## Open

- No microphone signal (owner decision).

## Records

- E6700073
