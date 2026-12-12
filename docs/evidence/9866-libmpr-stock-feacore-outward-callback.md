# E9866 — Stock FeaCore outward callback and subscriber selection

2026-12-11. The original FeaCore reply in E9861 reaches the native FeaIf callback and returns from the stock `libmprctrl.so` event switcher. Two additional headless ILCE-6400 v2.00 recordings show the original registration fields, unchanged API, payload pointer and size, and the difference between callback delivery and matching subscriber invocation.

The original libmpr image is the 12,740,352-byte updater build with SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`. Its QEMU base is `0x06d00000`. The process maps from a separate boot of the same pinned `avc-ready` snapshot show `/usr/lib/libmprctrl.so` executable at `0x06cb9000`, file offset zero and inode 14184. The original updater's libmprctrl SHA-256 is `c2a2512a8c4f59addb2fbd4c8f658fc74b62a3a7eed0e281ce09d03c20e1bdd9`. Both files and the snapshot remain local. The simulation uses the E9838 codec HLE and virtual card. The first observation stops at the original call and return sites. The second also observes the exact original selection path inside the mapped control library.

The original FeaCore at `0x51b468` dispatches via `0x51b5f4`. Its object stores the original inner callback at +`0x10`, r0 context at +`0x14` and fifth argument at +`0x18`. The Thumb callback at `0x553888` reads the outward triple through `0x51bb80`. It calls the original `EventSwitcher::CallbackPoint` at libmprctrl ELF VA `0x21672` and returns through original libmpr `0x5538aa` and `0x51b5f6`. The trace observes 29 full groups and compares the first up to 16 offered reply bytes at each dispatch, as well as the unchanged original pointer and size.

In the independently observed subscriber run, `EventSwitcher::CallbackPoint` locks its list, matches original 16-byte descriptors by API at +4 and optional caller identity at +0, and dispatches matching entries through `0x216c0`. The verifier checks the same payload pointer and selector at that boundary. Original EnterRec `0x4000000c` and Start `0x40000010` each take two matching descriptor calls. Original PreRecStart `0x40000098` enters and leaves the event switcher with no matching descriptors in this stock subscription set. The positive controls show the selected subscriber probe is active. The observed recording callbacks are asynchronous. A synchronous command waiter and original teardown remain open, so the two M1B ABI grades retain their current states.

The observer-free E9838 run already established that the standard Movie-button recording and file close complete without the observer. An earlier extended observation reached its event limit before the selected recording calls when a single additional address fired heavily during boot. The later observation removed that address, preserved the exact callback and subscriber probes, and completed the same recording. The [compact ledger](../libmpr-map/fea-stock-callback.json) has SHA-256 `08dac6fcce3971a1942a3aa34acd637f046b60652c207e08d6606551c76e399e`. Original traces and the map snapshot stay in the ignored `m1b` run directory.

```sh
run=artifacts/analysis/libmpr-goal80/m1b
python -m tools.research.libmpr_fea_stock_callback verify \
  "$run/stock-lifecycle-03/trace.jsonl" "$run/stock-lifecycle-05/trace.jsonl" \
  "$run/outward-provider-maps/process-maps.txt" \
  firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmprctrl.so
```
