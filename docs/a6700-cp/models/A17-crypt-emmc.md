# A17 crypt-emmc

Status: stub
Audit: not audited

Index: [INVENTORY.md](../INVENTORY.md), section 1. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: AP (CXD90057).
- Block: crypt-emmc.
- Base / IRQ (as recorded): regs `0xF10E0000`, PIO window `0xF8000000`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **stub** pass-through (plaintext image) with the window-wait model; AES-256-XTS is an opt-in stand-in for the ROM boot: STATUS bit 1 idle/ready, bit 18 output empty per read (the decrypted output drains), key words redacted from the logs (E6700020)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `crypt-window-wait`; opt-in `crypt-emmc-xts`

## Sources audited

- None (not audited).

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |

## Code

- hw/arm/sony-a6700.c (AP machine); function names not recorded in the old row (file level).

## Open

- The PIO window at `0xF8000000` is seen only by the eMMC SDHCI and DMA330 #1; DMA330 #0, SD, LDEC and WLAN see DRAM there (E6700073).

## Records

- E9202, E6700004, E6700020, E6700073
