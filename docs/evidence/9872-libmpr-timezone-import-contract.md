# E9872: Original timezone symbol lookup and data writer

The ILCE-6400 v2.00 updater `libmpr.so` (12,740,352 bytes, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`) declares `__timezone` as undefined data at dynamic symbol index 51. The original version request is `GLIBC_2.4`. Its dynamic and PLT relocation tables contain zero references to that symbol index.

The E9803 original loader fixture invokes the updater loader's actual `_dl_lookup_symbol_x` with that symbol, caller map, version request and lookup scope. After 2,243 original instructions, the provider map and returned symbol pointer identify updater `libc.so.6` dynamic symbol 1667. Its four-byte object is at provider-relative `0xf78fc`. The two libc aliases `__timezone` and `timezone` name the same address.

The original libc POSIX timezone parser at provider-relative `0x6ecbc` runs with E9864 original loader TLS and linked providers. Its instruction at `0x6ebf8` stores a four-byte signed seconds-west value to the resolved object. Four supplied POSIX settings check UTC, positive and negative offsets, and an explicit daylight-saving rule. The original parser preserves each source buffer, writes the expected seconds west (0, 18000, -9000, 18000) and updates the observed daylight flag and both abbreviation pointers. The harness observes the native stores and invokes no substituted calls or syscalls. It repeats one setting after the intervening updates to check the original state transition. The two provider bases are `0x10000000` and `0x14000000`.

```sh
python -m tools.research.knowledge_map query __timezone
python -m tools.research.libmpr_timezone_contract verify
python -m tools.research.libmpr_timezone_contract verify --reverse
```

Both replay orders produce the same [proof ledger](../libmpr-map/timezone-import-contract.jsonl), SHA-256 `e0a218adf3183204d3f525ee770693354844381e06383259a3cb0f70cbeda942`. The declared data import's provider identity, layout and original writer reach SPEC_READY. A preliminary public `tzset` probe reached the original timezone-file open syscall and stopped there. That filesystem path and any hypothetical `libmpr.so` read of the declared object remain outside this proof.
