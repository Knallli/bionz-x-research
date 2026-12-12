# E9862 — Original media error and status tag contracts

2026-12-11. The pinned 12,740,352-byte ILCE-6400 v2.00 updater `libmpr.so` has SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Its original linked logger and guarded caller snippets verify 15 existing diagnostic tag rows in 44 cases. The scope covers the exact original selection or output of each tag.

| Tag | Original source load at ELF VA | Verified original use |
| --- | ---: | --- |
| BbCtrl | `0x34f94a` | Region-info diagnostic through the relocated context gate. |
| CS_FLSH | `0x32d2d4`, `0x32d2dc`, `0x32d2e4`, `0x32d2e8` | Original four-entry TBB selects a distinct pointer at receiver +`0x11e8` for each input 0–3. |
| DFA | `0x33f1b0` | Original formatted error under its enable byte. |
| Disc | `0x39279c` | The original receiver word at +`0x24` gates the output. |
| EXISTS | `0x61a6a4` | The copyright-valid report uses its independently relocated prefix and byte gate. |
| EXT_MS | `0x737a96` | Original device value `0x30000` and adjacent alternate `0x40000` select distinct output through the same writer. |
| FILE_NOT_FOUND | `0x5bbb2c` | Original caller and context print line 1505. |
| META | `0x580286` | Original caller and context print line 950. |
| MprLib | `0x87aeda` | The original report uses the guarded receiver's context pointer and its enable byte. |
| NBL | `0x34e77e` | Original NBL flush diagnostic through its byte gate. |
| RSM | `0x700e5e` | Original RSM save diagnostic through its byte gate. |
| ThreadPlot | `0x8e8654` | Original error-path message through the common renderer. |
| ThreadProt | `0x8e86c6` | Original driver-open error message through the same renderer. |
| WRITE | `0x6208b4` | The original GPS-related report delegates line 4881. |
| msec | `0x69a840` | Original dubbing-time field heading under its context pointer. |

The verifier resolves each original relocation and checks the case-sensitive tag against its original Thumb owner and target. It compares exact original ring bytes, cursors, guards, branch alternatives and the flash output pointer stores. It uses E2749's linked run layout, Unicorn 2.1.4 and Capstone 5.0.7. Forward and reverse traversal reproduce the complete [ledger](../libmpr-map/media-error-tag-contracts.jsonl), SHA-256 `fdaae3f513322ce926f94d283eb3dc644261a24f815bed910b0de6d42b56a1f0`.

The declared register, context and receiver fixtures select bounded caller paths. They execute the original formatters and caller effects with zero substituted calls. Native device errors, storage side effects and operations outside the original diagnostic slices remain open.

```sh
python -m tools.research.libmpr_media_error_tags verify
python -m tools.research.libmpr_media_error_tags verify --reverse
```
