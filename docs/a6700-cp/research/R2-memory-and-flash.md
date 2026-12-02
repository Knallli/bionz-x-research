# R2: ILCE-6700 memory and flash identification (SY-1131 Micron packages)

Date: 2026-12-02. Scope: web plus local research only (no QEMU, no builds, no camera access, no code edits). Tags: **[W]** web lookup today, **[L]** read from the local GPL tree or repository records, **[P]** photo observation (from `PUBLIC_SOURCES_SURVEY.md` section 7), **[I]** inference. Everything here is a public-source lead, not a verified hardware contract.

## 1. Decode table (question 1)

The Micron FBGA decoder needs no browser. The page at `https://www.micron.com/support/tools-and-utilities/fbga` loads its results from a public JSON endpoint, named in the page source as `data-apiresource=".../fbga-parts-decoder/_jcr_content.products.json/getpartbyfbgacode/-/-/-/en_US/-/partNumber/fbgaCode"` [W]. Calling it with the code in the last path slot (and `-` in the `partNumber` slot) returns the part number. Reproduce:

```
B=https://www.micron.com/content/micron/us/en/sales-support/design-tools/fbga-parts-decoder/_jcr_content.products.json/getpartbyfbgacode/-/-/-/en_US/-
curl -sL -A 'Mozilla/5.0' "$B/-/D9XFN"
curl -sL -A 'Mozilla/5.0' "$B/-/D8CZK"
```

Responses (2026-12-02):

| Package marking (survey section 7) | FBGA code | Micron decoder result | Micron part name field | Decoded type | Density / organisation | Speed grade | Package |
|---|---|---|---|---|---|---|---|
| `CA29` / `3NB17` / **`D9XFN`** / `C01A13041` | D9XFN | `MT53E256M64D4NZ-053 WT:B` (sub-category `obsolete-lpddr4`) | "LPDDR4 16G X64 WFBGA" | LPDDR4X (the `MT53E` family is Micron's 1.1 V I/O LPDDR4X line; Micron's own field says "LPDDR4") | 16 Gbit = **2 GiB**, 256M x 64, 4 dies (`D4`, [I] from Micron naming: 4 x 4 Gb x16) | `-053` = 3733 Mbps (DigiKey lists 1.866 GHz clock) | `NZ` WFBGA, 376-ball 14x14 mm (DigiKey listing for this part) |
| `DA19` / `3OB77` (or `30B77`) / **`D8CZK`** / `?3A03021` | D8CZK | `MT53E512M64D2NZ-46 WT:B` (sub-category `lpddr4`) | "LPDDR4 32G X64 WFBGA" | LPDDR4X | 32 Gbit = **4 GiB**, 512M x 64, 2 dies (`D2`, [I]: 2 x 16 Gb x32) | `-46` = 4266 Mbps (2.133 GHz) | `NZ` WFBGA, same package code as D9XFN, so 376-ball 14x14 mm ([I]; the decoder page does not state ball count) |

Notes:
- Both are plain LPDDR4X DRAM. Neither is an e.MMC, UFS or MCP part, so neither contains NAND. [W]
- The DigiKey listing for `MT53E256M64D4NZ-053 WT:B` (https://www.digikey.co.uk/en/products/detail/micron-technology-inc/MT53E256M64D4NZ-053-WT-B/10321286) gives 16 Gbit, 376-WFBGA 14x14, 1.1 V, -30 to 85 C, obsolete, with `MT53E512M64D2NZ-46 WT:B` as the substitute. That substitute is exactly the D8CZK decode, a consistency check between the two decoder answers. [W]
- Micron product pages (`.../part-detail/mt53e256m64d4nz-053-wt-b`) are rendered by JavaScript behind a login banner, so datasheet fields beyond the decoder/DigiKey data were not read. Die counts and the 376-ball count for D8CZK are therefore [I], from the part-number grammar and the matching `NZ` code.
- Third-party lists were not needed. A general web search for the two codes returned only generic decoder instructions (including the Digi-Key forum post and a cnx-software article), no quoted decode.
- Browser-only fallback (not required): open https://www.micron.com/support/fbga, type `D9XFN`, press Search, then `D8CZK`.

## 2. Fit against the AP memory map and the CP model (question 2)

AP side [L]:
- `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/arch/arm64/boot/dts/cxd/cxd90057-memmap.dtsi` declares `memory@400000000` with `reg = <0x4 0x00000000 0x2 0x00000000>`, i.e. **8 GiB at PA 0x4_0000_0000**. No `cxd90057_set*.dts` or `cxd90057.dtsi` overrides it, and there is no bank split.
- The camera's real kernel parameters (`/setting/kemco.txt`, E9202 section 4a) say `mem=4G`. So the running AP uses **4 GiB**, and the machine already boots with `-m 4G` (E9202). The dtsi's 8 GiB is the SoC-family maximum, not the a6700 population.

CP side [L]:
- `emulators/qemu-a6700/hw/arm/sony-a6700-cp.c` backs `cp.dram` as one block `[0, 0x10000000)` (256 MiB) and then maps `cp.memcfg2` `[0x1B800000, 0x40000000)`, `cp.memcfg3` `[0x80000000, 0xC0000000)` and `cp.memcfg4` `[0xD4000000, +0xC000000)`. E9358 records that whether the real CP has RAM over `[0x10000000, 0x80000000)` is undecided.
- The 256 MiB figure is therefore not the size of the CP's DRAM. It is the contiguous block that the `tomco` memcfg0/memcfg1 attribute windows sit in. The `memcfg` windows 0..3 taken together cover `[0, 0x40000000)` (1 GiB) plus `[0x80000000, 0xC0000000)` (1 GiB) = **2 GiB**, which equals D9XFN (2 GiB) exactly. This is a coincidence-level match [I] (the windows are attribute windows, not a RAM list), but nothing contradicts it.

Fit:

| Package | Size | Best match | Confidence |
|---|---|---|---|
| D8CZK (`DA19 3OB77`) | 4 GiB | AP DRAM: `mem=4G` at 0x4_0000_0000 [L] | medium. Size match is exact, but the dtsi 8 GiB is not matched by either package, and the photo cannot say which package sits on which die |
| D9XFN (`CA29 3NB17`) | 2 GiB | CP DRAM: memcfg windows sum to 2 GiB [I] | low to medium |

Answers:
- One DRAM per processor: yes, this is the simplest reading. 2 + 4 GiB = 6 GiB total on the board, against the dtsi's 8 GiB maximum for the AP alone, so no single package matches the dtsi value and the dtsi should not be used to size the AP DRAM for this body. [I]
- The AP does **not** have DRAM+NAND in one MCP. Both Micron codes decode to LPDDR4X DRAM with no flash. [W]
- 376-ball 14x14 mm WFBGA is the standard stacked (PoP) LPDDR4/4X memory footprint [I, from general package knowledge, not read from a datasheet today]. That matches the survey's PoP statement from OpenMemories. If so, each Micron package is the top of a PoP stack over its own logic die. This would support a second Sony LSI (the CP) under the second package, but the photos cannot show it.
- Which Micron package is on the AP and which on the CP is not determined by the markings. The size-based assignment above is an inference only.

Impact on the model (no change made here; for the owner and orchestrator):
- The 4 GiB AP RAM is consistent with the current `-m 4G`.
- The 256 MiB CP block is only a subset. The opt-in `cp-dram-window=on` (E9358) is a more faithful extent. If the CP DRAM is 2 GiB, it can in principle back `[0, 0x40000000)` plus `[0x80000000, 0xC0000000)` and nothing else. This is a hypothesis to test against the CP's window table, not a measured fact.

## 3. Where the main flash lives (question 3)

Findings [L]:
- The AP boot log reports the card through `emmc.ko`, which drives an `arasan,sdhci` controller (`emmc0` node in `cxd90057.dtsi`, model base `0xF10D6000`, E9202 table). `crypt-emmc.ko` sits in front of it.
- `partinf.conf` (`artifacts/firmware/a6700-complete/partinf.conf`) carves one linear sector space into `nflasha1..30`: `nflasha1` at sector 0x80 through `nflasha22/23` ending near sector 0x36E000 (about 1.7 GiB), then `nflasha30` (22 MB). So `/dev/nflasha*` are partitions of **one eMMC device behind the AP's SDHCI controller**, not separate chips and not a flash on the CP.
- `nflasha8` ("CP Data") holds the CP firmware (`cpapp-b.bin`) on the AP's eMMC. The CP application is therefore loaded by the AP side, over the PCIe/pciedma path. The CP may still carry its own boot flash: `sony-a6700-cp.c` places `loader_spi.bin` at `0xFE049000`, which suggests an SPI boot source for the CP loader ([I], from the model's comment only).
- The firmware's refresh context stores a real eMMC CID (E9289 section 3.3): MID `0x15`, CBX 1 (BGA), PNM `"4FTE4R"`, PRV 1, PSN `0x4653C025`, MDT `0x4C`. MID `0x15` is the JEDEC ID for Samsung [I, JEDEC table, not verified locally]. The PNM `4FTE4R` has the shape of Samsung's 4 GB eMMC `KLM4G1FETE-B041` (a 153-ball FBGA, 4 GB, eMMC 5.1 part per distributor listings [W]). I found no source that prints the CID name `4FTE4R` for that part number, so this is **unconfirmed** [I].
- The `eMMC: 4096MiB` line in the QEMU log comes from our own 4 GiB image (E9202 section 4b, E9209), so it is not evidence of the real capacity. The used partition span (about 1.7 GiB plus 22 MB) fits a 4 GB device.

Conclusion: the main flash is a **separate e.MMC package**, not inside either Micron package and not in an MCP with the AP's DRAM. By elimination on the board photos, the large unmarked side-A package is the leading candidate (a 153-ball eMMC would be about 11.5 x 13 mm; the photo estimate was "15 mm class"). This is unverified: no marking on that package was legible.

## 4. Confidence summary

| Claim | Confidence |
|---|---|
| D9XFN = `MT53E256M64D4NZ-053 WT:B`, LPDDR4X 16 Gbit x64 (2 GiB) | high (Micron's own decoder, cross-checked with DigiKey) |
| D8CZK = `MT53E512M64D2NZ-46 WT:B`, LPDDR4X 32 Gbit x64 (4 GiB) | high (Micron decoder, matches DigiKey substitute) |
| Neither package contains NAND | high |
| Die counts, 376-ball count for D8CZK, PoP role | medium to low (naming-grammar inference) |
| D8CZK is the AP's DRAM (4 GiB = `mem=4G`) | medium |
| D9XFN is the CP's DRAM (2 GiB = memcfg window sum) | low to medium |
| dtsi 8 GiB is a family maximum, not this body's population | medium |
| Main flash is one eMMC behind the AP SDHCI, split by `partinf.conf` | high |
| That eMMC is a Samsung 4 GB part (`KLM4G1FETE-B041`) | low (MID and PNM shape only) |
| Large unmarked side-A package is that eMMC | low |
| CP has its own SPI boot flash | very low (one comment in the model source) |

## 5. Suggested next steps (not done; none needs camera access)

1. Next photo request: raking-light close-ups of the large blank side-A package, to read an eMMC marking (`KLM...`) and confirm or refute section 3.
2. Compare the CP address windows in the CP window table (E9358 window row 1) with a 2 GiB DRAM hypothesis before enlarging `cp.dram`; keep it opt-in.
3. If a service manual or a teardown with the board under the Micron packages appears, check for a second Sony LSI to settle which package is on the CP.
