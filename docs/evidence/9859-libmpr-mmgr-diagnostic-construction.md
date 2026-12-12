# E9859 — Original MMgr diagnostic constructor and label selection

2026-12-11. The original C1 and C2 aliases of `MMgr_Mcmd::MMgr_Mcmd(MMgr::MMgrType, MPR::DeviceType, unsigned long)` share all 232 bytes at updater ELF VA `0x786a14`. The library is the pinned 12,740,352-byte ILCE-6400 v2.00 updater with SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The shared body SHA-256 is `3f161fde559a402c41dde9cda66428fb22816decef019a5e88fd617301d5d46c`. Both aliases and their single indexed M9R function row advance to SPEC_READY.

The original constructor writes vtable `0xaf6628` at object +0 and selects an original diagnostic label pointer at +4. It installs relocated Thumb callback `0x78696d` into five consecutive words at each of `0xcea7a4` and `0xcea764`, and into the single word at `0xcea058`. The constructor never calls that callback. The verifier checks the complete eight-byte receiver, all eleven global writes, adjacent guards and the original return.

Selector 1 has a special device-7 branch. Selector 2 tests the unsigned range of device minus 2 and uses the original eight-entry TBB table at `0x786a60`. Its device-3 branch distinguishes proxy 1 from all other values. Selectors 3, 5 and 6 have separate direct labels and remaining selectors use the original fallback. The covered output tags and exact relocations are:

| Tags | Original load VA | Original literal slot | Original target |
| --- | ---: | ---: | ---: |
| DISCMMGR, ExtDVD | `0x786a4a` | `0x786ac4` | `0xaf680e` |
| DSCMP4MMGR | `0x786a8e` | `0x786aec` | `0xaf6897` |
| MMGRCTRL | `0x786a9e` | `0x786af4` | `0xaf68ae` |
| UNKOWN | `0x786aa4` | `0x786af8` | `0xaf68b9` |

These are complete original constructor store contracts. Log output and later media operations through an MMgr instance remain outside the scope. Independent original-reference validation checks the indexed function owner, original relocation and case-sensitive tag at each original selected pointer. Five exact tag rows advance to SPEC_READY.

Unicorn 2.1.4 and Capstone 5.0.7 verify 432 cases at each linked layout, `0x02000000` and `0x06000000`. The two traversal orders cover all 70 owned instructions, including both returns, with no replaced callees. The [compact ledger](../libmpr-map/mmgr-diagnostic-construction.jsonl) is SHA-256 `f8f5fcda7ac9e8796f6267f8ef9f20d21213258e45060a07dbb8837650753380`.

```sh
python -m tools.research.libmpr_mmgr_diagnostic_construction verify
python -m tools.research.libmpr_mmgr_diagnostic_construction verify --reverse
```
