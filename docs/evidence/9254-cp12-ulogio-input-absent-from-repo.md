# E9254 — CP-12: the Appframework gate needs `ulogio.bin`; **superseded** — the native a6400 file already ships in the repo

- **ID:** E9254
- **Date:** 2026-11-29
- **Claim:** The file that gates the app UI (`/setting/ulogio.bin`, SHA-256 `5def1fa87d8d19e895f848572d995e377099e865ddcde37cb22d12f885eceb7e`) is **not present in this repository and not derivable from what is present**. A repo-wide name search finds only `ulogio.elf`, `osal_ulogio.ko` and `libosal_ulogio.so`; a digest scan of every file under `firmware/` and `artifacts/` (16,659 files ≤ 4 MiB, plus every 4–40 MiB file) finds no match; the only downloaded updaters are the a6400 package (`Update_ILCE6400V200.exe`, which does not carry the file) and the ZV-1 package (`Update_DSCZV1V201.exe`, whose extracted `0800_appli/setting/` holds only `kemco.txt`, `DmmConfig.bin` and `facedmy.bin`, though its initrd references the name). The documented source is the **ZV-E10 v2.03** public updater, which is not in this checkout; obtaining it is a user input decision, not emulator work.
- **Correction (supersedes the conclusion below):** the native a6400 `/setting/ulogio.bin` is already in this checkout as
  [`artifacts/tests/ulogio-a6400-wbi.bin`](../../artifacts/tests/ulogio-a6400-wbi.bin) (`3,772 B`, SHA-256
  `a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44`, header `LGNM181H_Dslr-Diadem`; E0043/E0678).
  E0785/E0786/E0789 prove it boots Live View, MENU and all four media flows on the packaged 8.2.5.7 QEMU machine, so no ZV-E10
  file is needed. The original search missed it because it looked only for the literal name `ulogio.bin` and for the digest
  `5def1fa8…` (the ZV-E10 build), while this copy is named `ulogio-a6400-wbi.bin` and has a different digest; the map's
  `ulogio` query returned only C02/C21 because no claim text named the native file. A `qemu-a6400` claim now links it.
- **Status:** Blocked on one external input; no QEMU run was justified this round because the gate cannot pass without the file. No camera, USB or SD access; nothing written inside `emulators/qemu-a6400/data/`. Emulator only.
- **Firmware hash / configuration:**
  - `firmware/downloads/Update_ILCE6400V200.exe`, `309,402,832 B`, SHA-256 `e890924556a64e5d…` (a6400 8.2.5.7 package; **no** `ulogio.bin`).
  - `firmware/downloads/Update_DSCZV1V201.exe`, `334,818,672 B`, SHA-256 `9dbebee7cb57feec…` (ZV-1 v2.01 package; 7-Zip lists `Update_DSCZV1V201/FirmwareData_DSCZV1V201.dat` plus two updater binaries, no setting tree).
  - `firmware/extracted_zv1/firmware.tar_unpacked/0800_appli/setting/` = `appfw_infra`, `DmmConfig.bin`, `facedmy.bin`, `kemco.txt`; `tar -tf firmware/extracted_zv1/firmware.tar | grep -i ulogio` → no entry, while `firmware.tar`, `firmware.fdat` and the unpacked `initrd.img` contain the string `ulogio.bin` (the guest's expected path, not the file).
  - Expected file: ZV-E10 `0800_appli/setting/ulogio.bin`, `5def1fa87d8d19e895f848572d995e377099e865ddcde37cb22d12f885eceb7e` (E0665, E0525).
- **Source:**
  - Provenance: [E0665](../0665-qemu-boots-from-the-public-updater.md) line 46–47 ("`ulogio.bin` is required. The a6400 updater does not carry it…"), line 75 (the digest), line 80 (the `ULOGIO=` recipe) and rows `pku`/`pkn` (module 1 `0x0118` with the file, `0x0100` and a black console without it); [E0525](../0525-qemu-a6400-ulogio-queue-unblocks-appframework.md) lines 19–26 (`insmod /usr/kmod/osal_ulogio.ko ulogio_initfile=/setting/ulogio.bin` fails with `error(1)`; the file comes "from the ZV-E10 v2.03 package"; queue `0x13A` starves without it). Repo instruction: do not download proprietary firmware on the agent's own authority.
  - Searches run this round (read-only): `find . -iname "*ulogio*"`; `find firmware artifacts -type f -size -4M -print0 | xargs -0 shasum -a 256 | grep ^5def1fa8`; the same for 4–40 MiB files; `/opt/homebrew/bin/7zz l firmware/downloads/Update_DSCZV1V201.exe`; `tar -tf firmware/extracted_zv1/firmware.tar | grep -i ulogio`; `ls firmware/extracted_zv1/firmware.tar_unpacked/0800_appli/setting/`.
  - No receipts directory is created this round (`artifacts/tests/qemu-cp12/` is not created); the commands above are reproducible against the hashed inputs.
- **Method:** name search, digest scan over the two input trees, updater listing, tar listing, and a read of the two records that establish the file's role and origin.
- **Observation:**
  - No file with digest `5def1fa8…` exists under `firmware/` or `artifacts/` (the 16,659-file small scan and the large-file scan both returned nothing).
  - The ZV-1 package (the only other updater on disk) has no setting `ulogio.bin`; its guest image merely references the path.
  - `ulogio.elf`, `osal_ulogio.ko` and `libosal_ulogio.so` are present, but E0525 shows the module takes the missing file as `ulogio_initfile` — the `.bin` is a configuration the module loads, not a wrapper of the ELF, and no packaging step in the repository turns the ELF/kernel module into it.
- **Conclusion and its limits:**
  - The Appframework/event-hub gate is an **input gap**, exactly as E9253 concluded, and it cannot be closed from inside this repository.
  - No attempt to synthesize, guess or partially reproduce the file was made: its content is a vendor configuration with a pinned digest, and a substitute would invalidate the gate.
- **Next experiment — what the user must supply:**
  - File: `0800_appli/setting/ulogio.bin` from Sony's **ZV-E10 v2.03** public updater (the DSC-ZV-E10 package, not the ZV-1 package already on disk), SHA-256 `5def1fa87d8d19e895f848572d995e377099e865ddcde37cb22d12f885eceb7e`.
  - Destination: anywhere outside `emulators/qemu-a6400/data/`, for example `artifacts/tests/qemu-cp12/ulogio.bin`; `run.sh` copies it onto the run's private `/setting` overlay (`ULOGIO=` path), it never modifies `data/` or the eMMC image.
  - The one command that consumes it (E0665 recipe plus CP-11's fixed-address options):
    ```
    ULOGIO=$PWD/artifacts/tests/qemu-cp12/ulogio.bin \
    SUBMICRO_FRAMES=emulators/qemu-a6400/data/submicro-frames-powered.bin \
    SUBMICRO_FRAMES_SHA=7dfdd07a5b9292ec20187c934663f39bc470718372d33a4d9e2a7872fbc664c2 \
    EVSEL_LATE_US=500 CAMPIG_ENABLE_READBACK=1 SGC1_EVENT_A=1 EXTRA=norandmaps \
    RUN_DIR=$PWD/artifacts/tests/qemu-cp12/run1 \
    SERIAL=unix:$PWD/artifacts/tests/qemu-cp12/run1/serial.sock,server=on,wait=off \
    bash emulators/qemu-a6400/run.sh
    ```
  - Gate to check first: `xp /1hx 0x04353570` → `0x0118`, no `ulogiod init failed`, `[VPH]` YUV layer on, at least one `push` hit at `0x05E16598`. Only then the BM-2.2 slice (menu keys, raw `r1+4` ids, power-off, flush ordering) and the dependent BM-2.3/2.4, BM-7.4, BM-3.2/3.3 work.

provenance: agent=implementer model=opencode-go/deepseek-v4.1-flash#default
