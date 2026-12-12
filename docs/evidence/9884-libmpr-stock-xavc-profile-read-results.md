# E9884 - Stock XAVC profile read results and EOF

2026-12-11. The original ILCE-6400 v2.00 updater `libmpr.so` is SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`, 12,740,352 bytes. An isolated headless stock run used the E9838 snapshot and a fresh virtual FAT32 card. The packaged codec model supplied the samples. The original software wrote the initial 406-byte `MEDIAPRO.XML` revision, reopened it twice in mode 3, and updated the profile during a completed recording.

The observer captured the original file-access call at `0x6c6322`, the native DFS transferred-count store at `0x49a824`, and the return to `0x6c6326`. Each receipt ties the original owner, lower filesystem context, nonzero handle, destination, and transferred-count pointer to the same call. It observes both 45,056-byte requests on each handle. The first request returns all 406 current file bytes and status zero. The second returns count zero and status `0x0ef00007` with the previous destination bytes preserved. The first mode-3 close reaches the same lower handle and returns zero with the native handle field cleared.

The second handle later reads 16, 29 and 123 bytes, with status zero and matching counts. Comparing complete returned bytes against the original write history finds unique spans at 389, 401 and 39 in the file version available at each read. These offsets are reconciled from the exact bytes. The E9847 file oracle independently reconstructs all five writes and verifies the final profile and linked CLIP file against the original FAT export. The second handle's close remains unobserved, and the M2E ABI grade stays DECOMPILED.

An earlier separate control populated a fresh virtual card from the E9847 FAT export. It reached three original seven-byte `STATUS.BIN` reads and closes before the expected live-view condition timed out. That control supplied no MEDIAPRO read or recording-completion evidence.

```sh
python -m tools.research.knowledge_map query libmpr.shard-map
python -m tools.research.libmpr_xavc_profile_reads verify \
  artifacts/analysis/libmpr-goal80/e9884/stock-fresh-profile
```

The [pinned receipt](../libmpr-map/xavc-profile-read-contract.json) is SHA-256 `2506d0a0dedab7516d59a81fd8fcb059bb326069379dc3dc2e34bd4f05618699`. The 546-event stock trace is SHA-256 `40fffbb9df1ce46682f24fccf720f1611e8b33b4fba5dad5ffa3f798d724aba4`. The ignored launch script `artifacts/analysis/libmpr-goal80/e9884/trace_existing_profile.py` adds these three observation sites to the E9847 isolated run recipe. It uses the pinned E9838 QEMU environment and the same original `avc-ready` snapshot, SHA-256 `5163ebf2377ab64ce44be5e2e3fffe0b4332738b8914ccd09616b98960a21889`.
