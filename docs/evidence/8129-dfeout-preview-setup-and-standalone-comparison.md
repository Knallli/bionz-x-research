# E8129. DFE setup and start by drive ID, with a ranked standalone comparison

A valid acquired channel makes the ILCE-6400 parameter API play the mode scripts. For 19 default drive IDs, native parameter setup emitted 168–797 writes between acquisition and start. A separate resource 0x2f case emitted 256 setup writes before arming the RdcW0 AIF writer. A previous zero-write experiment entered parameter setup with no resource acquired under the supplied ID. Its result applies to that input.

## Reproduction and limits

```sh
python -m unittest -v tests.test_dfeout_preview_driver_sequence
```

All three tests passed against the actual firmware. The original Cortex-A9 code ran under Unicorn 2.1.4 with VFP enabled. The warm four-binary harness, cold log setup and local image identities are described in [E8128](8128-dfeout-iif-controller-and-mif-selection.md). The target image is `av-cam.bin`, 16,674,456 bytes, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`. The LIRO allocation call resolves to the same updater's original kernel allocation routine at `0x601b0a54`, loaded from SHA-256 `12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707`. Each trace uses one 24-byte allocation from a pre-populated slab. All three measured API calls return with zero synthesized service calls or unresolved kernel imports. The model supplies initial zero MMIO storage, one thread and an available slab. Camera timing, task scheduling and incoming pixels are outside this model.

The [drive manifest](manifests/8129-dfeout-driver-sequences.csv) covers every default resource selection from [E8110](8110-dfeout-o2e-resources-and-default-start-order.md). Every row records counts and a digest over all three ordered lists. Each stage starts with its uint32 little-endian event count followed by (store PC, device address, uint32 value) triples in the same encoding. The 20 rows contain 791 acquire writes, 9,274 setup writes and 123 start writes. To inspect any row as ordered individual writes, pass its three IDs to the replay function. For example, the following prints the three lists for the non-default resource.

```sh
python -c 'from tests.test_dfeout_preview_driver_sequence import banks, replay; banks.DriverBanks.setUpClass(); stages, _ = replay(0x13, 0, 0x2f); print([[(hex(pc),hex(a),hex(v)) for pc,a,v in stage] for stage in stages])'
```

## From mode selection to the writer

1. Original public lookup `0x638a7c94` converts arguments 1..0xcf to internal drive IDs. Applying default-resource lookup `0x637898ac` to those values yields all 19 IDs; two public IDs alias drive 0x17, and two alias drive 0x18. The manifest takes the first public ID for each internal drive.
2. Acquire `0x63cd64b6(resource, &channel)` returns channel 1 in each clean replay. Every tested resource writes zero to `0xfc0a13dc`. Each default resource starts Mwrap at `0xfc0a7000 = 1`. Resource 0x2f leaves that address alone.
3. `0x63d1fc34(channel, param, sync)` tail-calls `0x63d1fff2`. These replays put the public mode in the word at sync +0, set its two bytes +4/+5 to 1, and zero the parameter structure. The mode routine `0x6377d57c` reaches the genuine header lookup `0x637899bc` twice, each time with the converted internal drive. The script player `0x63789740` is entered 4–9 times for the default resources (two for 0x2f). Counts include null script pointers. The complete setup includes driver method writes outside the script player.
4. Start `0x63d1fc4e(channel, flags, 0)`, with first flag byte 1, emits 3–8 writes. For drive 0 / resource 0x39 it writes `0xfc0982a0 = 0`, `0xfc098280 = 3`, `0xfc099110 = 1`, then starts OfSgc0, Img0 and both Ifmt0 units in order. With resource 0x2f the three starts are `0xfc0a9200 = 1`, `0xfc0a1310 = 1`, `0xfc0a1210 = 1`. All 19 default cases leave the RdcW0 AIF start address untouched.

The instruction at `0x6391e850` calls the parameter API. The same indexed slow-motion manager method, vtable slot `0x644fe1fc`, has a start call at `0x6391e956`. At the latter call the code supplies a previously saved channel and zeroes both flag words. The method has conditional paths, including a branch at `0x6391e76c` straight to start preparation, so it cannot establish that the camera always supplies these test arguments or executes both calls in one invocation. Live-view callers also exist at `0x638cba58/7e` and `0x638d4734`. The new trace covers the driver APIs, and a complete event-to-writer trace for each live mode remains open.

## Stock-ordered checklist for the standalone RdcW0 probe

The comparison pins the tracked ZV-E10 source `research/zve10/research/device/zve10_ram_boot/senser_bayer_runner.c` at commit `5ae6d6d4f468875e598796f68b51dc36ea7b4b4c`, file SHA-256 `75b761b7f7dbde97dfe23dc0c08a8f16c0f350ba2905d68312192abc66cc9e6c`. Its table header hashes to `15b268bd6461ab53b60b2490d90cf2b674dada8b252cd83e56bcdb7ee0c3aaa9`. The test reads the C source for `run_rdcw0` up to its first polling loop and expands the 86 selected rows of its 145-row mode-5 table. This gives 118 explicit register writes. The ILCE-6400 comparison is public 0x13 / drive 0 / resource 0x2f on zero initial MMIO, 284 writes. Positions below are one-based; different bodies and initialization conditions prevent interchangeability.

| Stock position | Address and value | Position and state in the standalone register sequence |
| --- | --- | --- |
| 1–15 | Fifteen crossbar writes, including `0xfc0a0154 = 0x40000000` at 2 and `0xfc0a0180 = 0x10000` at 12 | Positions 4 and 5 reproduce these two words. The runner first writes the top enables at 1–3, then routes. It has no write to `0xfc0a0150`. |
| 16–22 | Top enable 2; IFMT enable; `0xfc0a13dc = 0` at 18; `0xfc0a1210 = 0` at 19; then top enables 0x80/0x8000 | The dedicated probe has no BOF clear or corresponding zero at `0xfc0a1210`. Its first write to the latter is the final start. |
| 23–25 | `0xfc0a9000 = 4, 2`, then `0xfc0a8700 = 0x100` | Same values at 107–108 and 100. Their relative order is reversed. |
| 26–281 | Native parameter writes. `0xfc0a1354 = 0x05f40b13` at 81; `0xfc0a13d0 = 0` at 108 | The runner writes `0x01fb0497` then `0x01fb0263` to the first word. It ultimately leaves `0x08c00000` in the second. These differences depend on mode and configuration. |
| 282–284 | `0xfc0a9200 = 1`, then `0xfc0a1310 = 1` and `0xfc0a1210 = 1` | Same writer-before-formatter order at 116–118. The writer command differs (3). |

The standalone file has other entry points, including a different full sensor-start experiment. This table is an audit of the dedicated RdcW0 entry and its source-visible register writes. It cannot determine which difference caused a physical stall. Existing stock/standalone observations concern different mode and hardware conditions. Those limits leave the full preview chain, the camera-selected runtime flags and the hardware-necessary subset of differences at DECOMPILED.
