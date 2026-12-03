# E9284 — QM-1 headless packaged runner and QM-3 PP8/PP9 bridged-LUT capture flow

- **ID:** E9284
- **Date:** 2026-11-30
- **Claim:**
  1. **QM-1 runner.** `tools/research/qemu_packaged_runner.py` is a parameterized headless runner
     for the packaged ILCE-6400 2.00 inputs. `--packaged` fixes `emulators/qemu-a6400/data`
     (`manifest.json` required) and refuses **every writable destination** inside that directory
     (`--out-dir`, `--snapshot-out`, `--snapshot-overlay` and `--sd-image`, which the guest writes
     in capture mode). A supplied `--sd-image` is validated as a regular file first: symlinks are
     resolved and a block/character device, FIFO, directory or missing path is refused **before any
     digest or open**. The data directory is fingerprinted with a **recursive SHA-256 of every
     regular file** (symlinks are skipped — see limits) before and after the run (9 files,
     2,173,560,643 B, 1.104-1.193 s per pass; receipt fields `algorithm: sha256`,
     `depth: recursive`, `files`, `bytes`, `sha256`), and `data_dir_unchanged` is computed over
     that whole-tree digest. The runner keeps `NFC_RFDET_IDLE=1` on by default,
     runs observer-free (no gdbstub, no TCG plugin) and writes `analysis.json` (`receipt.json` is
     the same document), `serial.log`, `driver.log` and, in capture mode, `polls.json`,
     `export_before/`, `export_after/`. It supports `--savevm TAG [--snapshot-out PATH]` and
     `--loadvm TAG --snapshot-overlay PATH` on the run qcow2, `--mode boot|capture`, `--mod PATH`
     (MLV2 fw200 staging plus the auto-on MENU sequence) and a guest-time shutter trigger
     (`--shutter-uptime MIN:MAX`). Twenty offline unit tests cover the preset, every output-path
     guard (including nested snapshot paths and the SD image), the pre-digest SD validation
     (device/directory/missing refusals), the recursive fingerprint and the main-core measurement.
     The `savevm` HMP call returned an **empty reply with no error text**, which on its own is weak
     evidence; the independent positives are the 186,253,312-byte qcow2, the successful
     `-loadvm ready` resume, zero boot banners and a responsive shell at guest uptime `9.80` s
     (boot mode attaches no SD, because a writable raw blockdev blocks snapshots). `info snapshots`
     (listing the tag and its device state) is the stronger future receipt and was not taken.
  2. **QM-3 bridge artifacts.** A real stock look in the Fujifilm LUT convention was built
     (F-Log2 C / F-Gamut C -> Rec.709 through the clean-room PROVIA recipe; 33^3, 970,468 B) and
     bridged with M1's CLI (`python -m lut_cli --fuji-bridge both --fuji-ev both`, commit
     `ba71ce39`+): four S-Log3 cubes named PP8 = S-Gamut3.Cine and PP9 = S-Gamut3 at 0 EV and
     -1 EV (0.5 exposure factor), each with a `.report.json` carrying the detected space, the
     stage matrices and the E0682 scene-referred note. The input is a clean-room stock look, not
     an official Fujifilm LUT.
  3. **QM-3 capture flow.** The QM-4-style capture ran with the FilmPost auto-on mod
     (`FilmPost_ilce6400_8257_auto.mod`, `e0b8d481…8c25`, flags `0x2C`) through MLV2 fw200 on the
     stable guest (`3c9bff6e…a55b`, `NFC_RFDET_IDLE=1`, `EXTRA=norandmaps`). The shutter is
     triggered on guest `/proc/uptime` inside `19.6-21.2 s` (the E9238 capture-valid window)
     instead of a fixed wall settle. Per run the record carries dispatch (`fp_jpg` written; v1
     builds emit no entry marker, E9238), `fp_jpg` core size, the reference cores (mod 584,455 B /
     stock 620,589 B) and a decode of the exported JPEG.
     **Two of the seven uptime-triggered runs completed the mod encode (2/7 successful
     dispatches)**: PP8-ev0 (`calib3-uptime`, shutter 20.386 s, `fp_jpg` at 63.70 s guest) and
     PP9-ev-1 (`pp9-ev-1-run2`, shutter 21.069 s, `fp_jpg` at 64.07 s guest). Both wrote a
     6000x4000 JPEG whose main core is exactly **584,455 B** (DQT 100,352 / EOI 684,805), decoded
     from the exported card, with no fault; the comparison says `matches_mod_core: true`,
     `matches_stock_core: false`. The remaining **five** registered runs are recorded attempts:
     three clean no-dispatch (PP8-ev0 x2 and PP9-ev0 x1) and two UTIMER monitor faults at
     21.832 s (PP8-ev-1) and 21.969 s (PP9-ev-1); no `nfc_rsrc_event_` or `liro-kliro` fault
     appears in the QM-3 set. All seven runs share the same `NFC_RFDET_IDLE=1` environment, the
     same mod and a shutter band of ~1.4 s, so those constants **cannot exclude runner/QMP-input/
     ptrace perturbation** as the cause of the post-shutter UTIMER2/3 faults; causal attribution
     requires a varying arm (for example a run with the input loop or the ptrace read disabled).
  4. **Boundary.** The FilmPost mod applies its own texture look; it does not consume the bridged
     `.cube`s. The PP8/PP9 and EV labels identify the host bridge artifacts associated with the
     run; no in-guest Picture Profile switch is claimed (the emulator has no PP input surface).
     What is proven is that the mod-enabled capture completes without the nfc/fp fault classes for
     these runs, and that the on-disk core is the mod's 584,455-byte output where `fp_jpg` fired.
  5. **QM-2 not attempted.** The power-off/backup ordering (`backup_suspend`, BM-2.2/QM-2) remains
     open upstream; E9279 bounded it as an environment boundary (zero flush hits with a proven-live
     observer). No QM-2 work or claim is made in this round.
- **Status:** QM-1 delivered; QM-3 receipts delivered — **2/7 successful dispatches** on the
  uptime-triggered flow (PP8 and PP9 each have one clean mod-encode capture with the 584,455 B
  core; the other five runs are three clean no-dispatch and two UTIMER monitor faults, preserved
  and not chased); QM-2 open upstream (not attempted).
- **Firmware hash / configuration:** packaged `emulators/qemu-a6400/data` with `manifest.json`.
  The fingerprint attribution has three separate parts that must not be conflated:
  (i) **the recorded runs are pre-hardening** (runner as committed in `395ca6dc`). Its
  `fingerprint_tree` walked only the **direct children** of the data dir and recorded
  `mtime_ns`/`size` with no content digest, while the receipt field says `data_dir_depth: 2` — the
  label was wrong for those receipts (`smoke-boot/analysis.json:8,46`,
  `snapshot-save/analysis.json:8,53`). Those receipts carry no `algorithm`/`files`/`bytes`/`sha256`
  fields. Their `data_dir_unchanged: true` is a **metadata-level result only**: a same-size,
  mtime-preserving content change would not have been detected.
  (ii) the recursive SHA-256 tree fingerprint is **post-hardening** (`ea4b8dc7`) and therefore
  **postdates every recorded boot**; it describes the runner's current code, not the code that
  produced the recorded receipts.
  (iii) `a71badf7a96a68b22d3e55a07f28292ec11cb5d0a21b15ca9dda11a4e82e4325` (9 files,
  2,173,560,643 B, 1.104-1.193 s per pass) is a **standalone post-hardening measurement** of the
  packaged tree (`fingerprint_cost_remediation.log:1-2`), not a before/after pair taken around a
  boot. **No content-level before/after comparison exists for the recorded runs.**
  `av-cam.bin` `90d515cf…`;
  `qemu-system-arm`
  `3c9bff6e3e96e3c526b5c85398c40760e5ca17f6ff83d2efe669328fa2daa55b`; native ulogio `a7b1aa19…`;
  MLV2 build `artifacts/tests/mlv2-fw200-build-1`; mod `e0b8d481…8c25`. `libmpr.so` live base
  `0x06d00000` in every capture receipt.
- **Source / receipts (git-ignored `artifacts/tests/qemu-cp42/`):** `make_bridge_input.py`,
  `bridge-input/flog2c-provia.cube`, `bridged/*.cube` + `*.report.json`, `matrix.sh`,
  `summarize.py`, `summary.md`/`summary.json`, plus per-run directories (`analysis.json`,
  `serial.log`, `driver.log`, `polls.json`, `export_before/`, `export_after/`) for
  `pp8-ev0-run1`, `pp8-ev-1-run1`, `pp8-ev0-run2`, `pp9-ev0-run1`, `pp9-ev-1-run1`,
  `pp9-ev-1-run2`, `calib3-uptime` (the uptime-trigger PP8-ev0 success), `smoke-boot`,
  `smoke-stock-capture`, `snapshot-save`/`snapshot-resume`, and the preserved fixed-settle
  attempts in `attempt-nomaps/` and `attempt-maps-settle34/`. Round receipts (strike 1):
  `diff-remediation.patch`, `run_log.md`, `ci_check_summary_remediation.log`,
  `knowledge_map_check_remediation.log`, `tests_remediation.log`. Round receipts (pass 3):
  `diff-remediation2.patch`, `cross_suite_remediation.log`, `ci_check_tests_remediation.log`,
  `env_classification_remediation2.log`, `tests_final_remediation2.log`,
  `ci_check_summary_remediation2.log`, `knowledge_map_check_remediation2.log`;
  `full_suite_remediation.log` and `fingerprint_cost_remediation.log` are cited above.
- **Method:** runner `python -m tools.research.qemu_packaged_runner --packaged --mode capture
  --mod … --shutter-uptime 19.6:21.2 --polls 90 --poll-s 2.0 --variant <pp8|pp9>-ev<0|-1>
  --lut <bridged cube>`; bridge `python -m lut_cli --fuji-bridge both --fuji-ev both`.
- **Observation:**

| run | label | gamut | EV | dispatch (fp_jpg) | pre-shutter s | shutter s | fp_jpg s | JPEG | core bytes | vs ref | decode (export) | fault |
|---|---|---|---:|---:|---:|---:|---|---|---:|---|---|---|
| calib3-uptime | calib3-pp8-ev0 | PP8 | 0 | 1 | 19.68 | 20.38622 | 63.70 101.80 | DCIM/100MSDCF/DSC00001.JPG | 584455 | mod 584,455 | decoded | none |
| pp8-ev-1-run1 | pp8-ev-1 | PP8 | -1 | 0 | 19.83 | 20.796035 | - | found 0 | None | other | no | monitor UTIMER3 @ 21.832111 |
| pp8-ev0-run1 | pp8-ev0 | PP8 | 0 | 0 | 19.64 | 20.486339 | - | found 0 | None | other | no | none |
| pp8-ev0-run2 | pp8-ev0 | PP8 | 0 | 0 | 19.82 | 20.611398 | - | found 0 | None | other | no | none |
| pp9-ev-1-run1 | pp9-ev-1 | PP9 | -1 | 0 | 19.65 | 20.659623 | - | found 0 | None | other | no | monitor UTIMER2 @ 21.96937 |
| pp9-ev-1-run2 | pp9-ev-1 | PP9 | -1 | 1 | 19.69 | 21.069438 | 64.07 104.23 | DCIM/100MSDCF/DSC00001.JPG | 584455 | mod 584,455 | decoded | none |
| pp9-ev0-run1 | pp9-ev0 | PP9 | 0 | 0 | 19.62 | 20.343886 | - | found 0 | None | other | no | none |

  - The `decode (export)` column is a Pillow decode of the JPEG exported from the card directory
    after the run; it is **NOT a fresh-restart reopen** — no card reload or savevm replay was
    performed.
  - Successful captures: `calib3-uptime` `DSC00001.JPG` `b1110470…f614af`, PP9 run2
    `DSC00001.JPG` `8e9314fb…ed1d1`, both 6000x4000, 819,200 B, main core 584,455 B.
  - Fixed-settle attempts (preserved): `attempt-nomaps/` (6 runs at settle 34, shutters
    18.148-19.214 s) and `attempt-maps-settle34/` (1 run, shutter 18.968 s) all ended without a
    capture; `calib-settle36` (shutter 22.299 s) and `calib-settle35` (19.913 s) and
    `calib2-settle35` (18.121 s, fault 20.723 s) straddled the window. The guest-time trigger
    is the fix.
- **Review chain:** strike 1 (reviewer `ses_dd00f1f9bfferyhsdV9HJXuSTL`) returned
  `changes-required` with four blocking findings and three wording folds; all seven are applied
  in this record and the committed code: (1) every writable output path is guarded against the
  data directory, (2) the SD image is validated before any digest, (3) the fingerprint is a
  recursive SHA-256 with honest scope metadata instead of a depth-2 whole-directory claim,
  (4) the matrix is 7 runs / 2 PASS / 3 clean no-dispatch / 2 UTIMER with **2/7** stated
  explicitly, (5) the constant-environment caveat for the UTIMER2/3 faults, (6) the savevm
  wording no longer rests on the empty HMP reply, (7) the reopen column is labelled as a decode
  of the export. No QEMU boot was re-run for the remediation; the descriptive receipts stand.
- **Conclusion and its limits:**
  - The runner is reusable and its packaged boot/capture receipt is complete (`smoke-boot`:
    liveview at 3.4 s guest, 393,818-byte serial, pre-hardening metadata fingerprint reported
    unchanged (see limits); `snapshot-save` / `snapshot-resume` exercise the savevm/loadvm path,
    with the empty HMP reply noted above as weak and the qcow2 size, `-loadvm` success, zero
    banners and the 9.80 s shell as the independent positives).
  - **2/7 successful dispatches** on the uptime-triggered flow. PP8 and PP9 each flow through the
    mod-enabled capture at least once without the nfc/fp fault classes, and the core size matches
    the mod reference (584,455 B) and not the stock core (620,589 B).
  - The three no-dispatch runs and the two UTIMER faults are recorded in the same table, not
    chased. Because environment, mod and shutter band were held constant, the runner/input/ptrace
    perturbation hypothesis for the UTIMER2/3 faults is not excluded; a varying arm is required
    before any causal claim. The ~50% dispatch mode (E9241/E9242) remains a separate open item.
  - The bridged LUTs are host artifacts and the in-guest gamut is not asserted.
  - The JPEG column is a decode of the exported file, **not a fresh-restart reopen**.
  - The runner's guarantees are host-side: refusing outputs inside the packaged inputs, refusing
    to hash a device node, and a content fingerprint of the inputs. They are not proof that the
    guest cannot write elsewhere, and the emulated boot is not camera behaviour.
  - **Fingerprint limits (no content-level before/after for the recorded runs).** See the
    firmware/configuration entry: the recorded receipts (`395ca6dc`) hold a direct-children
    `mtime_ns`/`size` comparison labelled `data_dir_depth: 2`
    (`smoke-boot/analysis.json:8,46`; `snapshot-save/analysis.json:8,53`), so
    `data_dir_unchanged: true` in them is a metadata-level result; the recursive SHA-256
    (`ea4b8dc7`) is newer than every recorded boot, and its `a71badf7…4325` value
    (`fingerprint_cost_remediation.log:1-2`) is a standalone measurement, not a run bracket.
  - **Symlink residual (disclosed, not guarded).** `fingerprint_tree` skips symlinks
    (`tools/research/qemu_packaged_runner.py:129-131`), so a change that only replaced a regular
    file with a symlink, or retargeted one, would escape the whole-tree digest. The
    manifest-controlled packaged tree held **9 regular files and no symlinks** at measurement
    (9 files, 2,173,560,643 B; `fingerprint_cost_remediation.log:1-2`), so nothing was skipped for
    these receipts; the gap is a residual for future trees, not a silent omission in the recorded
    numbers, and it is not fixed here.
  - **Full suite does not pass.** `full_suite_remediation.log:838-840` records "Ran 3980, FAILED
    (29 failures / 6 errors / 251 skipped)". **No full-suite pass is claimed and no clean baseline
    is proven.** All 35 are scoped below; every bare `:NNN` line number in this bullet is in
    `full_suite_remediation.log`. The same 35 test ids (set-equal, same counts) also fail
    on the M2 clean-HEAD control (`artifacts/tests/m2-look-lint/full-suite-numpy.log:588-590`
    for the preset count, `:815-817` for 3958 tests / 29 / 6 / 251), so the set predates this
    round.
    - **18 host-build failures.** The installed macOS build
      `~/sony-a6400-qemu-11.1.3/build/qemu-system-arm` (2026-11-29 23:28) does not carry the
      models under test — this is the Sony build, not a vanilla QEMU, and no `qemu-system-arm` is
      on `PATH` on this host (build identity and token checks:
      `env_classification_remediation2.log`). 9 `test_qemu_a6000_machine` (`:616`, `:627`, `:636`,
      `:645`, `:656`, `:665`, `:674`, `:685`, `:694`): the binary's `-M help` lists eight `sony-*`
      machines and **not** `sony-a6000` (`:642`; "unsupported machine type" at `:622`, `:651`,
      `:662`, `:671`, `:680`). 1 `test_qemu_dwc3_composite` (`:703`): "qtest socket did not
      appear"; the installed binary has no `strict-composite` token. 5 `test_qemu_sdio_card`
      (`:733`, `:748`, `:764`, `:779`, `:794`) and 3 `test_qemu_sdio_warm` (`:810`, `:819`, `:828`):
      the mmc1 SDHCI model does not answer — qtest exits on the first `0xf0301029` write and
      `PRESENT_STATE` reads 0; the installed binary has no `sdio-wifi` token.
    - **6 errors.** 3 from the git-ignored `artifacts/inventory/{elf-inventory,baseline}.json`
      (`:393` for `elf-inventory.json`; `:444` and `:462` for `baseline.json`); 1
      `_tkinter` `ModuleNotFoundError` on Homebrew Python 3.15 (`:410`, **not** PyQt6); 1 gcc
      TCG-plugin link failure (`:430`, undefined plugin symbols in `tcg_trace-f395c3.o`); 1 WSL
      Ghidra path `/home/administrator` on macOS (`:480`).
    - **5** `test_skip_cleanly_when_firmware_absent` (`:505`, `:514`, `:523`, `:532`, `:541`):
      `AssertionError: SkipTest not raised` — the firmware **is** present. Under
      `unittest discover -s tests` the module imports top-level, so the mock target
      `tests.test_avcam_…` (e.g. `tests/test_avcam_s1a_clock_reset_mmio_complete.py:167`) patches a
      second module instance and the real lookup returns
      `firmware/extracted_a6400/firmware.tar_unpacked`; the same test passes when imported as
      `tests.test_…` (host-only check, `env_classification_remediation2.log`). A
      test-expectation/firmware-presence interaction, not a code regression.
    - **5** `test_look_lab_*` (`:550`, `:565`, `:579`, `:593`, `:607`): `13 != 12`, because the
      shipped preset set includes `vision3-800t`; the identical failure is on the M2 clean-HEAD
      control (`m2-look-lint/full-suite-numpy.log:588-590`).
    - **1** `test_qemu_moddev.test_icon_blob_needs_data_symbol` (`:717`): the icon-blob report came
      back empty (`[] != [105600135, 105600195]`); **cause UNCONFIRMED from the log.**
    - **None of the 35 is in a changed module** (runner/media/status_data and their tests absent
      from the failure list).
- **Next experiment:** wire the bridged ISP tables into a live look mod (studio_core / bionz-cli)
  so the PP8/PP9 gamut is carried by the guest table rather than the run label; add a
  fresh-restart reopen of the captured card (the current column is a decode of the export); add a
  perturbation-varying arm (e.g. no QMP input loop or no ptrace read) to test the UTIMER
  attribution; and quantify the dispatch rate on the uptime-triggered flow (record, do not chase).
  Before any of those is cited as evidence, the next live use must exercise the recursive
  before/after fingerprint in an actual boot/capture run and retain the new-schema
  `analysis.json` (`algorithm`, `depth`, `files`, `bytes`, `sha256`).

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
