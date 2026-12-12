# E9815 - Original tagged snprintf handoffs and output bytes

2026-12-11. Fifteen original tagged format uses in the ILCE-6400 v2.00 updater reach the original `snprintf` PLT entry. The stock libc produces the expected bounded buffer bytes on all 45 formatter cases. These proofs establish the tagged format and buffer output contract.

## Inputs and proof

- Updater `libmpr.so` SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`, 12,740,352 bytes.
- Stock `libc-2.11.2.so` SHA-256 `bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb`. E9802/E2749 linked layout SHA-256 `ac5c0ea1f1bb1764bb265ccda3a3e76f95a39f0d47a73f188d671c7383414a71`.
- E2742 xref ledger SHA-256 `edf7dbe837fecc68edee1f540a416093dd241831723c1f283721edc0c9b894d5`. Local runs use Python 3.15.2, Capstone 5.0.7 and Unicorn 2.1.4.

A rechecked Thumb literal load and register flow place the original tagged format pointer in r2. Each original source case starts at that literal load and executes the original Thumb `BLX` to ELF VA `0x192be0`. The verifier checks the argument before and after the instruction, ARM state at the PLT entry and the exact Thumb return address. A separate bounded output call uses that same original `BLX` with explicit variadic inputs, capacity and destination. The linked resolver and the original PLT route the call to the original `snprintf` provider at Thumb libc VA `0x3b339`. The verifier observes provider entry and the actual return to the original caller instruction. It checks preserved registers and stack pointer.

An independent restricted format oracle uses the witnessed conversion grammar and ILP32 AAPCS word layout. The cases use a fitting buffer, a nine-byte buffer with alternate values, and zero capacity. A fitting buffer writes the full formatted length and terminating byte, a nine-byte buffer permits at most eight output bytes and a terminator, and a zero-capacity invocation writes zero bytes. All three return the full untruncated length of the selected inputs. The comparison covers the whole prefilled 512-byte region including both guards. Aggregate writes including terminators were 782, 135 and zero bytes respectively. Any unsupported conversion, guest fault or mismatching guard rejects the proof.

The output concerns the controlled formatter and its observed source pointer. Delivery through another call, the full enclosing function and runtime reachability remain open. No original format text is included in the hash ledger. Fourteen `LOCATED` M9R tags and one `DECOMPILED` M2B tag advance to `SPEC_READY`.

## Reproduce

```sh
python -m tools.research.knowledge_map query snprintf
python -m tools.research.libmpr_diagnostic_formats
python -m tools.research.libmpr_diagnostic_formats --reverse
```

Both traversal orders reproduce the [format receipt ledger](../libmpr-map/diagnostic-format-contracts.jsonl), SHA-256 `faffd1c7a8548eaa6ccbf5913f56be61b1bc2e0776e531fa984e8b97f04961e0`.
