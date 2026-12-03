# E9275 - BM-3.5 host emission: multi-look movie header, runtime `cc_out` from the CC dispatcher, and a derived 8.2.5.7 Movie variant

- **ID:** E9275
- **Date:** 2026-11-30
- **Claim:**
  1. **The movie pack no longer requires a `cc_out` address.** `bionz_preset::movie_addresses` now requires `record31_ec_pa`, `color_b8_pa`, `movie_cc_pa`, `movie_cc_dispatch_va` and a verified 12-byte `movie_cc_dispatch_orig_bytes`, and it drops `cc_out_pa` from the requirement list (the profile keeps it as the superseded field); the refusal names the new set and never the old one.
  2. **The runtime-resolution anchor is the CC dispatcher entry.** The emitted header carries
     `MOVIE_CC_DISPATCH_VA 0x63d8fec6`, `MOVIE_CC_CTX_OFF 0x0c`, the 12 stock bytes
     `70b505460c4644f5a4fa2846` and the resume `0x63d8fed2`. At the dispatcher entry `r1 + 0x0c` is the
     active `cc_out` (E9252 gate `ldr.w r9,[r1,#0xc]`; E9256 probe `deref=r1+12:4`, 6,307 hits, two
     alternating pointers), so the movie code resolves the double buffer per call instead of carrying a
     constant (E9256).
  3. **The movie header is multi-look (D1 + D3), like the photo picker.** `MOVIE_LOOK_CAP 20`,
     `MOVIE_N_SLOTS = looks + 1` (slot 0 = Stock/Off), `MOVIE_NAMES[21][16]`, `MOVIE_LUT_IDX[21]`,
     `MOVIE_EC[20][96]`, `COLOR_B8[20][9]`, one stock EC/B8 set from slot 0. Mixed stock sets are
     refused; unused slots are zero and `MOVIE_LUT_IDX` is `-1`.
  4. **`a6400_8257` gains a Movie variant without editing a `.bzlook`.** `movie_variant_for` returns the
     stored `compiled/<target>_movie.bin` when present; otherwise, for `a6400_8257` only, it derives the
     variant from a stored Movie variant after checking that the donor is the S-Log3 Movie stock:
     `stock_ec == stock_a6400_8257::RECORD31_EC_SLOG3`, stock A0/A1/B2 are the identity matrix and
     `ec_exponents == Some(EC_RECORD31_EXPONENTS)`. The look's fitted EC/FC/A0/A1/B2/RefAdr tables and
     the S-Log3 stock set are target-portable (the Movie chain is S-Log3-based, E0686/E0687 + E9252);
     only the `av-cam.bin` digest changes. `bake_camera_b8` then adds the verified 8.2.5.7 B8 matrix.
  5. **`pack --mode movie` emits for `a6400_8257`.** It accepts 1..=20 `.bzlook` presets, resolves one
     Movie variant per look, checks the stock, bakes B8, checks the av-cam digest and writes the
     multi-look header. A 2-look smoke run (`classic-chrome`, `velvia`) wrote 7,380 B and the header
     passed `clang -fsyntax-only -x c`. Refusals preserved: no look, more than 20, missing movie
     addresses/prologue, a missing Movie variant, mixed stock, synthetic stock, foreign av-cam digest.
- **Status:** host-side emission done; **the `MovieFilmSims.mod` container is not emitted yet.** The
  shared Live Picker source (`mods/film_sims/live_picker/film_sim_live_template.c`) has no movie payload
  branch, so the movie ARM template is a separate build of that source (outside the crate-only scope of
  this round). The emitted header is the mod's payload/hook contract; the on-guest build and the QEMU
  verification remain gated. No camera, USB or SD access.
- **Firmware hash / configuration:**
  - `emulators/qemu-a6400/data/av-cam.bin`, `16,674,456 B`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`.
  - Dispatcher bytes read at VA `0x63D8FEC6` (ORIL offset `0x7C9EC6`): `70b5 0546 0c46 44f5a4fa 2846 2146`
    (`push {r4,r5,r6,lr}`, `mov r5,r1`, `mov r4,r1`, `bl`, `mov r0,r5`, `mov r1,r4`); the 12-byte patch
    ends at the boundary before `mov r1,r4`, so the resume is `0x63D8FED2`.
  - Presets: the shipped `mods/film_sims/presets/*.bzlook` (12 looks; each carries `a6400` and `a6100`
    Photo + Movie variants, no `a6400_8257` variant). The Movie variant is the Photo table plus a BZX2
    `EC_EXP` tail; its stock tables are the S-Log3 record-31 EC, S-Log3 FC and identity A0/A1/B2.
- **Source / receipts:**
  - `apps/isp-studio/crates/bionz-preset/src/lib.rs`: `MOVIE_CC_CTX_OFF`, `MOVIE_CC_HOOK_PATCH`,
    `MovieAddresses` (with `dispatch_va`/`dispatch_orig`), `movie_addresses`, `movie_variant_for`,
    `movie_header_text` (multi-look + hook record), `emit_movie_header`.
  - `apps/isp-studio/crates/bionz-preset/src/lib.rs` tests: `a6400_8257_movie_variant_derives_from_the_slog3_stock`,
    `movie_variant_derivation_refuses_a_non_slog3_donor`, `movie_header_refuses_mixed_stock_and_too_many_looks`.
  - `apps/isp-studio/crates/bionz-target/src/lib.rs` + `profiles/a6400_8257.toml`: `movie_cc_dispatch_va`,
    `movie_cc_dispatch_orig_bytes`.
  - `apps/isp-studio/crates/bionz-cli/src/main.rs`: `pack_movie` multi-look and the updated tests
    `movie_header_carries_the_multi_look_shape_and_runtime_cc_out_hook`,
    `movie_header_refuses_a_table_without_the_b8_matrix`,
    `movie_addresses_drop_cc_out_and_require_the_dispatcher`,
    `pack_movie_emits_the_multi_look_header_and_refuses_the_rest`.
  - `python3 -m tools.research.knowledge_map build` / `check`; `docs/map/sources/imaging-pipeline.toml`
    claim `C115`.
- **Method:**
  1. Read the dispatcher bytes from the packaged `av-cam.bin` at ORIL offset `0x7C9EC6` and decode the
     Thumb instruction boundaries; the 12-byte hook window ends before `mov r1,r4`.
  2. Derive the `a6400_8257` Movie variant from a stored Movie variant after checking the S-Log3 stock
     set against `stock_a6400_8257::RECORD31_EC_SLOG3`, the identity matrices and the record-31 knots.
  3. Emit the multi-look header, then syntax-check it with `clang -fsyntax-only`.
  4. Run the preset, target, CLI and app suites and the whole workspace; no QEMU run.
- **Observation:**
  - `cargo test --workspace` (workspace `apps/isp-studio`, `--quiet`): 118 tests pass across 9 suites
    (31 app, 28 preset, 23 core, 11 gpu, 9 CLI, 9 fit, 2 + 2 + 3 aux); no failures.
    Correction (2026-11-30, review): the counts above are as measured; only the labels were permuted
    in the first version of this line (it read "31 CLI, 23 fit, 11 app + core, 9 + 9 aux"). CLI is 9,
    fit is 9 and gpu is 11, which the per-suite `test result` lines in the run confirm.
  - `cargo run -p bionz-cli -- pack --target a6400_8257 --mode movie --output /tmp/bm35-movie.h
    classic-chrome.bzlook velvia.bzlook`: `wrote ... (mode movie, 2 look(s))`, 7,380 B,
    `#define MOVIE_N_LOOKS 2u`, `MOVIE_N_SLOTS 3u`, names `Stock (Off)/Classic Chrome/Velvia`,
    `MOVIE_CC_HOOK_ORIG[12] = {0x70,0xb5,0x05,0x46,0x0c,0x46,0x44,0xf5,0xa4,0xfa,0x28,0x46}` and no
    `CC_OUT_PA`.
  - `clang -fsyntax-only -x c /tmp/bm35-movie.h`: exit 0.
  - The derived `a6400_8257` Movie table reuses `classic-chrome`'s `a6400` Movie sim EC/FC/RefAdr, has
    `stock_ec == RECORD31_EC_SLOG3`, `stock_a0/a1/b2 == identity`, `ec_exponents == EC_RECORD31_EXPONENTS`,
    the 8.2.5.7 av-cam digest, and the baked B8 `[1181,-188,31,51,1024,-51,118,-356,1263]`.
- **Conclusion and its limits:**
  - The host contract BM-3.5 needed is in place: no constant `cc_out`, a multi-look header, and an
    `a6400_8257` Movie variant that passes the existing fail-closed checks.
  - The variant derivation is a portability claim, not a new fit: it is valid only while the Movie stock
    is the shared S-Log3 set, which the code checks; the `av-cam.bin` digest is set only after that check.
  - The 12-byte dispatcher hook is mechanically recordable, but the trampoline must not byte-replay the
    prologue: the `bl` at +6 is PC-relative, so the movie build has to reproduce the frame setup and call
    that callee by absolute address before resuming at +12. That is a build-time constraint; nothing here
    proves the handler runs in the guest.
  - The per-look CC tuning value is still not carried by the tables (the header has the `MOVIE_CC_PA`
    address only), so the movie look's tuning-word write remains BM-3.2 work.
  - `cc_out_pa` stays `0` in `a6400_8257.toml`; it is simply no longer a pack requirement.
- **Next experiment:**
  1. Build the movie ARM template from the shared Live Picker source (a movie payload branch: the
     dispatcher hook record above, `cc_out = *(r1 + 0x0c)`, Record-31 EC / B8 / movie CC writes) and
     commit it next to `film_sim_live_template.mod`/`.json`.
  2. Gate the emitted `MovieFilmSims.mod` in QEMU: load it, confirm the dispatcher hook installs at
     `0x63D8FEC6`, that `cc_out` resolves to the two E9256 pointers, and that the look writes land on the
     resolved record before the encoder consumes them.
  3. Then canary the per-look CC tuning word (BM-3.2) and the live `Level`/`ConvSD` check (BM-3.3).

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
