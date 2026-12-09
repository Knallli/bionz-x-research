# E9645 - fenced probes: forcing the DevPanel readiness word is sufficient for the parked entry to be released but not for a reply, and forcing the owner word as well is sufficient for the AP to leave its wait

- **Superseded in part by:** none. Companion of E9643 (the wide static and gate results). This record holds the probe runs that E9643 does not use.
- **Date:** 2026-12-09. **Scope:** two probe runs, `probe-e9643-rdy2` and `probe-e9643-own`, from rung `e9590` with the input-15 stand-in; one probe run `probe-e9643-rdy` that was refused at rung load. No camera, USB, SD, `/dev/mem`, firmware write, Ghidra save or tracked-file edit beyond this record, the map and the ledger.

A6700-PROBE-RUN: [A] probe diagnostic. The run forced guest state with the probe_poke plugin; it shows only whether the forcing is sufficient and what blocks next. It is not a hardware model, not a fidelity result and not evidence of firmware behaviour.

- **Labels:** [O] observed in the receipts; [I] inference; [A] the forced state itself.
- **Stop claims:** none. Log-only probe runs (poke plugin, no gdb, no single-step), so observer-free under E9211 as to the claims stated below.
- **Related:** E9643 (wide results; the static decodes these probes test), E9635 and E9636 (the release walk and the flag), E9639 (readiness writers), E9642 (the AP-local key).
- **Identities:** the probe runs use the E9643 common set (`--rung e9590 --preset e9590-head --machine-barrier`, the same gate file and watches) with the stand-in (`cp-evr-diag-pulse=15`, 1 ms). Pokes are in the working folder `artifacts/a6700-boot/analysis/notes/e9643/probe/` (untracked): `devpanel_ready_clear` at 0x12146B4 set to 0 at OUTV hit 80 (about epoch 32940); `devpanel_owner_1` at 0x121465C set to 1 at DPEXEC hit 1 (about epoch 32941). Launchers `scripts/launch_probe.sh` (working folder). Wall 26.5 s (rdy2) and 34.6 s (own).

## 0. Answers, in sufficiency form

1. [A] Forcing the DevPanel readiness word to 0 at about epoch 32940 is sufficient for the parked 0x0119 entry to be released: in `probe-e9643-rdy2` the tag-2 release walk runs on the DevPanel subsystem 0x1239438 at 32941 and the DevPanel execute runs once, releasing the entry (match +0xA = 1, +0xC = 2, +0xE = 0x10, +0xD = 1, then cleared).
2. [A] Forcing the same readiness word to 0 is not sufficient for a reply to the AP: in `probe-e9643-rdy2` no reply reaches the AP to epoch 40000. The AP request sequence is the same as in `e9643-sa` (17 requests to epoch 36000, 21 to epoch 40000).
3. [A] Forcing the readiness word to 0 at about 32940 and the owner word to 1 at about 32941 is sufficient for the AP to leave its wait: in `probe-e9643-own` the AP sends 338 requests to epoch 40000 (21 in `probe-e9643-rdy2`), with DevPanel traffic (0x92840747) and other request classes continuing to the end.
4. The run `probe-e9643-rdy` was refused at rung load (the AP gates changed the AP plugin identity; exit 40, 0 epochs; F-127). It has no result. Its receipt is kept.

## 1. Run details

- **`probe-e9643-rdy2`.** The poke at about 32940 is applied. The second tag-2 walk (third hit) runs at 32941 on 0x1239438, ZERO runs 3 times, and the DevPanel execute runs once. In the coverage of 0x6C746A the request defers (branch 0x6C754A to 0x6C7624, request `[inner+0x10]` greater than owner S+4 = 0). Coverage file `cov_probe-e9643-rdy2.json` in the working folder.
- **`probe-e9643-own`.** Both pokes are applied (32940 and 32941). Tag-2 walks 4, ZERO 4, DevPanel execute 1. The AP leaves its wait: 338 requests to epoch 40000. A second DevPanel dispatch at about 32995 parks again (SINK 6: 2 entries on the DevPanel record 0x123D788, 4 on VdfDisplay 0x12016E0 with record 0x1205890). No further tag-2 walk runs. [I] The stand-in keeps the counter constant, so the owner-versus-request test does not change after the forced owner word.

## 2. Reading

- [I] The two forced words are the inputs of the owner-versus-request test in SetPanelReverse (0x6C746A) and of the flag zero at 0x1F8922 (E9643 section 3). The probes show what the forcing does and does not release. They do not show which branch the real firmware takes with the real counter.
- [I] A forced reset releases the entry without a reply. The reply needs the owner condition as well, which in the real co-sim is the unmodelled channel-2 counter (E9643 section 6).
- This record is not firmware-behaviour evidence. Its results back only the sufficiency claims of the map (C9282 to C9284).

## 3. Corrections

- None to earlier records. The working note's wording "release plus a latched sequence at least the request is sufficient to complete 0x0119 and move the AP forward" is restated above as item 3 of section 0, limited to "the AP leaves its wait" (the run does not show a reply to the 0x0119 request).

## 4. Next boundary

- A default-off model of the channel-2 counter (E9643 section 6) is the next step that could test the owner condition without forcing it. A probe that forces the owner word is not a model.
