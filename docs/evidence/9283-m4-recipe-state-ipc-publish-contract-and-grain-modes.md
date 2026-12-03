# E9283 — M4 checkpoint retrofit: 32-byte Fuji recipe IPC record, atomic publish contract and the five grain modes

- **ID:** E9283
- **Date:** 2026-12-01
- **Claim:**
  1. **Scope.** The M4 checkpoint is one host/Unicorn feature set for the ILCE-6400 8.2.5.7 mod
     path: the **32-byte** `fuji_recipe_state.bin` record (`FRC1` magic, `seq`, `slot_idx`,
     `film_post_cfg[4]`, three `int8` steps, `reserved[9]`, a 28-byte FNV-1a `check`;
     `_Static_assert(sizeof(struct frs_state) == FRS_SIZE)`), its atomic **publish/validate**
     contract, the **five** Fujifilm grain modes (`fuji_grain[4]` plus `frs_grain_index`), the
     **47-row** `+`/`-`/`.` glyph set, and the BM-7.2 host half (CC word write/re-read). Record
     layout: `fuji_recipe_state.h:7,81,120-132,134-181`; grain constants and mapping:
     `fuji_recipe_state.h:104-111,152-155`; the consumer table: `film_post_luts.h:39`; glyphs:
     `film_sim_live_template.c:485-489`; BM-7.2 host tests: `test_mod_v2_unicorn_m4.py:731-757`.
     Original round `25dd326b`; review remediation commit `bfc6e8a2`, **10 files** changed
     (`diff-remediation.patch`, ten `diff --git` headers; `remediation_claims_and_tests.log:24-34`).
  2. **Review chain.** Strike 1 (reviewer `ses_dd0402657ffeXv1LVvRmmjZTh5`) returned
     `changes-required` with **three blocking** findings: no `Follow | Manual` consumer mode
     (authority `MASTER_PLAN.md:201`), a producer that published the hardcoded default
     `{4,0,0,0}` on every preset apply, and `fsync`/`close` failures ignored before `rename`;
     plus one non-blocking TOCTOU note. Remediation fixes F1-F4 are mapped in
     `remediation_claims_and_tests.log:24-34`. Review pass 2
     (`ses_dcfe480aaffebJYJKHWYO8yU2p`) returned **verdict: pass** with **no blocking
     findings**.
  3. **D-008 resolution — consumer authority is Manual by DEFAULT and the producer publishes
     nothing.** `FP_FOLLOW_FILMSIM` defaults to `FP_CONSUMER_MANUAL`, is validated against the two
     legal values, and a Follow build additionally requires
     `-DFP_FOLLOW_ACK_STOCK_PRODUCER` (`film_post_mod.c:55-65`). The manual branch is compiled
     with the **sole** `frs_load` call site out of the code
     (`film_post_mod.c:1019-1036`; the call is `:1027`, inside
     `#if FP_FOLLOW_FILMSIM == FP_CONSUMER_FOLLOW`), so a shipped build never opens the state
     file. Follow exists only behind build-script defines (`build_macos.sh:66-71`,
     `build_wsl.sh:146-151`). On the producer side the picker payload has **no**
     grain/halation/`film_post_cfg` field (`film_sim_live_payload.h:23-57`), so publishing would
     fabricate a per-recipe configuration; the branch taken is **STOP publishing**
     (`LIVE_PUBLISH_FILM_POST_CFG 0`, `film_sim_live_template.c:395-409`;
     `remediation_claims_and_tests.log:4-12`). The runtime `frs_publish` callers are the
     compiled-out `publish_state` (`film_sim_live_template.c:411-420`, called at `:457`) and the
     test-only probe (`m4_probe.c:43-44`); no `{4,0,0,0}` publication path remains.
  4. **Contract.** `frs_publish` checks `write`, `fsync` and `close` together **before** the one
     `rename` (`fuji_recipe_state.h:288-298`; `rename` at `:295`), unlinks the temporary file on
     every failure path (`:291-293,296-298`) and returns `-1`. The temporary name is
     `<path>.tmp<pid>` (`:267-275`). The residual single-producer / `seq` race is documented and
     deliberately not "fixed": two simultaneous publishers can publish the same `seq` and the
     later `rename` wins (`fuji_recipe_state.h:47-53`). `seq` is a publication counter, not a
     capture counter; "stale" means a record that fails validation (unknown magic, `seq` 0,
     out-of-range field/step, non-zero reserved byte, checksum mismatch, short/absent file) —
     no compare-and-swap is invented (`remediation_claims_and_tests.log:62-65`).
  5. **Evidence hygiene (the reviewer's required content).** The test delta taken from the
     committed diff is **+9 / −5, net +4 (15 → 19 tests)**, counting **four** fault-injection
     cases (write, fsync, close, rename): `remediation_claims_and_tests.log:37-49` lists the nine
     additions and only **four** of the five removals — it omits
     `test_consumer_reads_the_producer_record` (`remediation_claims_and_tests.log:47-49`); the
     nine additions are the methods at `test_mod_v2_unicorn_m4.py:507-640`, and the omitted fifth
     removal appears in `diff-remediation.patch` plus the 15-test baseline
     (`verification.txt:6`). The asset pair is receipted separately
     (`asset_pair_hash_remediation.log`), with the disclosure that `mod_bytes`/`mod_sha256` are
     **not test-asserted**: the skeleton test compares `source_sha256` only
     (`test_mod_v2_unicorn_m4.py:498-501`). `ci_check` performs **no C compilation** — its six
     checks are `py_compile`, test discovery, binary/size guard, markdown links, status SVG sync
     and guardrail tests (`ci_check_remediation.log:2-7`) — so compile coverage comes from the
     Manual/Follow build-plus-Unicorn receipts (`filmpost_suite_remediation.log:2-15`); CI never
     tested the `#error` guards and must not be said to have.
  6. **Tests.** M4 suite **19/19**
     (`live_picker_m4_suite_remediation.log:25,27`); FilmPost suite **9/9** on **both** builds
     (`filmpost_suite_remediation.log:2-15` builds, `:30,32` result); the shared Live Picker
     suite **34/34** untouched (`shared_live_picker_suite_remediation.log:4,6`); `ci_check`
     **6/6** (`ci_check_remediation.log:20-21`); knowledge map **rc 0**
     (`knowledge_map_remediation.log:2-3`); pre-remediation baseline **15** tests
     (`verification.txt:6`). Detailed table under Observation.
  7. **Narrowed claim and boundaries.** The feature claim is deliberately narrowed (verbatim in
     the block below); the tracked `FilmPost*.mod` artifacts are **not** rebuilt, integrated
     reachability awaits a per-recipe producer config, no shipped record is read in normal
     operation, and no QEMU boot or camera work is part of this checkpoint.
- **Status:** **PASS (host-only).** The record, the publish/validate contract, the five grain
  modes and the glyph/BM-7.2 host checks are implemented and verified in Unicorn; review pass 2
  is `pass` with no blocking findings. No camera, USB, `/dev/mem`, QEMU boot or physical SD card
  was used. The original round and the remediation commit are named in the Claim; this record
  cites the remediation state (`bfc6e8a2`) as committed.
- **Firmware hash / configuration:** none consumed at run time — this is host/Unicorn work. The
  committed Live Picker asset pair is the configuration under test: `.mod` **42,112 B**, SHA-256
  `59ce56e7…4138a`; `.json` **1,690 B**, SHA-256 `a4662a04…65e7d7`; recorded
  `mod_bytes` 42,112 and `mod_sha256 59ce56e7…4138a`; recorded
  `source_sha256 888231e1…1214e` (`asset_pair_hash_remediation.log:3-7,11-13`). The FilmPost
  consumer is built from source by the tests; the tracked `FilmPost.mod` /
  `FilmPost_ilce6400a.mod` files are unmodified since `47f5c5a4` (2026-11-26), i.e. they
  predate the M4 round `25dd326b` and do not contain the Manual/Follow consumer.
- **Source / receipts:**
  - Changed by the remediation (10 files, `diff-remediation.patch`):
    `apps/isp-studio/crates/bionz-preset/assets/film_sim_live_template.{mod,json}`,
    `mods/film_sims/film_post_mod/{build_macos.sh,build_wsl.sh,film_post_mod.c,test_mod_v2_unicorn.py}`,
    `mods/film_sims/include/fuji_recipe_state.h`,
    `mods/film_sims/live_picker/{film_sim_live_template.c,m4_probe.c,test_mod_v2_unicorn_m4.py}`.
  - Round receipts under `artifacts/tests/m4-remains/`: `verification.txt` (pre-remediation
    baseline), `diff-remediation.patch`, `live_picker_m4_suite_remediation.log`,
    `filmpost_suite_remediation.log`, `shared_live_picker_suite_remediation.log`,
    `ci_check_remediation.log`, `knowledge_map_remediation.log`,
    `remediation_claims_and_tests.log`, `asset_pair_hash_remediation.log` (this fold).
  - This fold's diff: `artifacts/tests/m4-remains/diff-remediation2.patch`.
- **Method:** the M4 suite compiles a small probe (`m4_probe.c`) against the committed header and
  runs it under Unicorn with an emulated guest FS, so the publish contract is exercised through
  the real `frs_publish` code, including injected `write`/`fsync`/`close`/`rename` failures
  (`test_mod_v2_unicorn_m4.py:571-648`; syscall-failure cases at `:596-631`). The FilmPost suite
  builds the consumer twice (Manual default and Follow qualification via `--follow-filmsim`;
  `build_macos.sh:66-71`, `build_wsl.sh:146-151`) and runs its own Unicorn cases; the unittest
  module adds the consumer-mode matrix (`test_mod_v2_unicorn.py:827-860`). Test counts in this
  record were taken from the retained receipts, not from an intended post-round state (D-010).
- **Observation:**

  | Suite / check | Result | Receipt |
  | --- | --- | --- |
  | `live_picker/test_mod_v2_unicorn_m4.py` | 19 tests, OK (baseline 15) | `live_picker_m4_suite_remediation.log:25,27`; `verification.txt:6` |
  | FilmPost Manual build + Unicorn | PASS (5 cases, 22 log records) | `filmpost_suite_remediation.log:1-7` |
  | FilmPost Follow qualification build + Unicorn | PASS (5 cases, 23 log records) | `filmpost_suite_remediation.log:9-15` |
  | `film_post_mod/test_mod_v2_unicorn.py` | 9 tests, OK | `filmpost_suite_remediation.log:30,32` |
  | `live_picker/test_mod_v2_unicorn.py` (shared, untouched) | 34 tests, OK | `shared_live_picker_suite_remediation.log:4,6` |
  | `ci_check --summary` | PASS 6/6, rc 0, no C compilation | `ci_check_remediation.log:2-7,20-21` |
  | `knowledge_map check` | `knowledge map OK`, rc 0 | `knowledge_map_remediation.log:2-3` |
  | Asset pair on disk | `.mod` 42,112 B `59ce56e7…4138a`; `.json` 1,690 B `a4662a04…65e7d7`; git blob 42,112 B | `asset_pair_hash_remediation.log:3-7,9,11-13` |

  Test-delta accounting: nine added methods (`test_mod_v2_unicorn_m4.py:507,520,529,582-640`),
  five removed (four named in `remediation_claims_and_tests.log:47-49`, the fifth,
  `test_consumer_reads_the_producer_record`, shown by the committed diff `diff-remediation.patch`
  and the absence of that name in the file). The four fault-injection cases are the write, fsync,
  close and rename failures at `test_mod_v2_unicorn_m4.py:596-631`.
- **Review chain:** (1) Strike 1, reviewer `ses_dd0402657ffeXv1LVvRmmjZTh5`,
  `changes-required`: the three blocking findings and one non-blocking TOCTOU note listed in
  Claim 2. The three blocking findings are remediated in `bfc6e8a2` (F1 Manual default with the
  `#error` acknowledgement, F2 producer stops publishing, F3 checked `write`/`fsync`/`close`
  before `rename`); F4 adds the per-process temporary name and records the single-producer
  invariant explicitly (`remediation_claims_and_tests.log:24-34`). The TOCTOU note is disclosed
  as that documented residual (`fuji_recipe_state.h:47-53`), not claimed fixed.
  (2) Review pass 2, reviewer `ses_dcfe480aaffebJYJKHWYO8yU2p`: **verdict: pass**, **no blocking
  findings**. This record is the fold of that pass.
- **Conclusion and its limits:**
  - Narrowed feature claim, verbatim from `remediation_claims_and_tests.log:14-20`:

    > "The 32-byte fuji_recipe_state.bin record, its publish/validate contract and the five
    > Fujifilm grain modes (fuji_grain[4], frs_grain_index) are host-verifiable end to end in
    > Unicorn, but integrated reachability awaits a per-recipe producer config: the Live Picker
    > payload has no grain/halation field, so the producer publishes nothing
    > (film_sim_live_template.c, LIVE_PUBLISH_FILM_POST_CFG) and the FilmPost consumer defaults to
    > Manual (film_post_mod.c, FP_FOLLOW_FILMSIM). No shipped record is read in normal
    > operation."

  - **Tracked FilmPost artifacts are not rebuilt.** `FilmPost.mod` / `FilmPost_ilce6400a.mod`
    are unmodified since `47f5c5a4` (2026-11-26), so they do not carry this round's consumer.
    A FilmPost ring-3 build needs the WSL `arm-linux-gnueabi-gcc` toolchain; the tests compile a
    fresh consumer instead, which is what the 9/9 receipt covers
    (`filmpost_suite_remediation.log:2-15`).
  - **No integrated reachability.** Follow is a qualification build only; the shipped payload
    cannot express a per-recipe grain/halation/quality config
    (`film_sim_live_payload.h:23-57`), so the shipped picker publishes nothing and the shipped
    FilmPost build is Manual (`film_post_mod.c:1019-1036`). Enabling the path is one change:
    payload field + packer fill + `LIVE_PUBLISH_FILM_POST_CFG 1`
    (`film_sim_live_template.c:395-409`).
  - **No shipped record is read in normal operation.** The Manual path compiles the `frs_load`
    call site out entirely (`film_post_mod.c:1025-1036`), so the state file is not opened by a
    production build even when a valid record exists.
  - **Asset-pair disclosure.** `mod_bytes`/`mod_sha256` in the `.json` are metadata, not
    assertions: the skeleton test asserts `source_sha256` only
    (`test_mod_v2_unicorn_m4.py:498-501`), and the hashes above were measured on disk and against
    the git blob (`asset_pair_hash_remediation.log:3-7,9,11-13`).
  - **CI limitation.** `ci_check` compiles no C (`ci_check_remediation.log:2-7`); the `#error`
    guards and the Follow build were exercised by the build scripts and the Unicorn suites
    (`filmpost_suite_remediation.log:2-15`), not by CI.
  - **Residual concurrency and race.** The `.tmp<pid>` name removes temporary-name collisions
    only; the read-old-`seq`/`+1`/`rename` sequence is not atomic across simultaneous publishers
    (`fuji_recipe_state.h:47-53`). The design is one producer per boot (Photo/Movie mutually
    exclusive); no lock or CAS is claimed or invented.
  - **Host-only boundary.** Unicorn is not a camera, and the emulated guest FS is not the
    on-device `/tmp_bt` filesystem. The BM-7.2 half here is the host write/re-read check, not a
    live CC-word observation.
- **Next experiment:** add `film_post_cfg[LIVE_MAX_SLOTS][4]` to the Live Picker payload, fill it
  from the selected recipe in `bionz-preset`'s packer, flip `LIVE_PUBLISH_FILM_POST_CFG` to 1,
  and then rebuild the tracked FilmPost artifact on WSL so the consumer mode reaches a real mod
  file; add the SMNU item / Mods-menu wiring for `Follow FilmSim | Manual` (MASTER_PLAN §M4 item 4
  / §4.2 D1) and assert `mod_bytes`/`mod_sha256` in the skeleton test; give the mods suites a
  dedicated C-compile CI step, since `ci_check` has none.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
