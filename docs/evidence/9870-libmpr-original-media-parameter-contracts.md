# E9870 - Original media parameter conversion, IFO updates and encoder diagnostics

2026-12-11. Seventeen original ILCE-6400 v2.00 Thumb-2 exports returned in two Unicorn load layouts at bases `0x02000000` and `0x06000000`. Each layout executed 522 fixtures across the same 995 owned instruction starts. The replay used hash-pinned linked providers and zero substituted calls. Independent typed predictions matched return values where the routine returns a value, complete output bytes, guards, preserved inputs and diagnostic-ring bytes. The two linked layouts and reverse traversal produced the same ledger.

## Original entries

| Shard | Original ELF entry | Contract |
| --- | --- | --- |
| M1A | `0x722820`, `0x7229a0` | `PubUtil::ConvertGpsInfoPub2Mpr` and `ConvertGpsInfoMpr2Pub` project 24 fixed byte ranges, including the nine-byte tail, and accept eight bounded enum fields. Out-of-range fields preserve the destination. Both return zero. |
| M2C | `0x7af810`, `0x7b9ca4` | `MMgrAvcHdIfoAcsr::UpdateParams` and `MMgrM2psIfoAcsr::UpdateParams` replace the text at object `+0x18`, write the System-1 flag at `+0x25`, and return the text pointer. |
| M2D | `0x87f474`, `0x87f5f4`, `0x87f6ac` | `MprLibCore::GetCodecInfoForCodecDrv`, `GetPictureTypeForCodecDrv` and `GetPictureSize` project exact content type, scan mode and resolution selectors. Unsupported codec and scan selectors clear the output. Unsupported resolution selectors preserve both dimensions. |
| M2D | `0x87f8b8`, `0x87fbd0` | `MprLibCore::ShowEncOpenParam` reads decimal words at `+0x0..0xc`, unsigned halfwords at `+0x24/+0x34`, and eight selected hexadecimal words at `+0x20/+0x28/+0x2c/+0x30/+0x38/+0x3c/+0x40/+0x48`. `ShowEncStartParam` reads decimal words at `+0x0/+0x4` and hexadecimal words at `+0x8..0x1c`. Both preserve the original parameter bytes. |
| M2E | `0x4cd29c`, `0x4cd2d4` | `DownConChpList::ChangePictureQualityCode` maps selectors `0,1,2` to `0x12,0x11,0x10`. `DownPictureQuality` returns 1 for selector 2 and zero for the other tested selectors. The two routines issue independent original diagnostics for their respective unsupported selectors. |
| M2E | `0x7b6d3a`, `0x7bd9d4` | `MMgrDvdIfoAcsr::UpdateParams` and `MMgrMxfIfoAcsr::UpdateParams` implement the same bounded text and System-1 flag behavior in separate original bodies. |
| M2E | `0x8b7c40`, `0x8b7f0c`, `0x8b7fbc` | `mxfIfo_CommonSequence::CnvDeviceInfoMBtoMPR` clears the 128-byte output and accepts signed lengths up to 31, 31 and 63, then copies the corresponding fixed-width fields and sets one validity byte. `CnvEssenceMarkMBtoMPR` copies 33 halfwords and `CnvObjectNameMBtoMPR` copies 128 bytes. Both copies execute their original diagnostics. |
| M2F | `0x3c645c` | `PlayMovieFtCtrlStill::ConvStillPlayOutputModeMprToCodec` returns 1 for selector 1 and zero for selector 0 and the tested out-of-range values. The enabled diagnostic renders the original selector as unsigned decimal. |

All four IFO entries exercised six systems by six synthetic source strings and two two-update sequences. The oracle predicts the first NUL, 12-byte cap, terminator, boolean flag, residual owner bytes and returned pointer. Each invocation visited the original `0x33f554 → 0x192274 → libc.so.6+0x5e380` path once. The GPS fixtures vary enum values across both supported and unsupported ranges and verify untouched destination bytes including padding. The encoder fixtures enumerate the original discrete selectors and include nearby invalid values and high unsigned boundaries. The MXF device cases use valid sizes, each first-failure position, zero and negative length fields. Diagnostic fixtures include enabled and disabled gates, normal and wrapped writes, exact cursor movement and untouched ring bytes.

## Inputs and reproduction

The original `libmpr.so` SHA-256 is `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. The verifier checks the original image, existing linked provider and kernel fixture identities, the read-only local SQLite index, and each dynamic symbol's exact VA, size and shard. The decoder owns the instruction starts reachable inside each entry. Instruction observations match that set, excluding literal pools and padding. The verifier refuses kernel helpers, invalid or unbound instructions, execution-limit exits and missing original returns.

Run from the repository root with the E9812 and E9851 original stock inputs and local index available.

```sh
python -m tools.research.libmpr_media_parameter_contracts build \
  --out artifacts/analysis/libmpr-goal80/e9870/media-parameter-contracts.jsonl
python -m tools.research.libmpr_media_parameter_contracts verify
python -m tools.research.libmpr_media_parameter_contracts verify --reverse
```

[The exact export/function ledger](../libmpr-map/media-parameter-contracts.jsonl) pins the raw-body and normalized result digests for every entry. Its SHA-256 is `9f4ef1799f7bd3d5e9dd1d2eca56a2529a353fb5b800a346492c7e9c851c9c1c`. Diagnostic literal text is read from the pinned image at runtime and the ledger contains only output digests.

The IFO cases use supplied writable owners and bounded terminated source buffers. The MXF fixtures use distinct writable output and readable input regions. The replay covers the named conversion, update and display functions. The MXF action converters' out-of-range paths stopped at the unbound original `osal_valloc_msg_wait` import in this fixture and remain open. Encoder open, encoder start, native arbitrary-aspect recording and file-facing IFO lifecycle contracts remain open.
