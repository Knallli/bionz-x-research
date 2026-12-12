# Unnumbered notes

Dated investigation notes and status summaries that are not numbered evidence records but
carry findings worth keeping. Each note is listed in a knowledge-map area, so it shows up in
that area's record index. A numbered record supersedes a note on the same subject.

| Note | Area |
| :--- | :--- |
| [2026-11-06 motion sensor findings](2026-11-06-motion-sensor-findings.md) | [hardware-live](../../map/hardware-live.md) |
| [2026-11-21 L3 OSD progress](2026-11-21-l3-osd-progress.md) | [l3-userspace](../../map/l3-userspace.md) |
| [a6100 Picture Profiles status](a6100-picture-profiles.md) | [platform-multidevice](../../map/platform-multidevice.md) |
| [ILCE-6400 FW 2.00 (8.2.5.7) macOS patch notes](ilce6400-fw200-8257-macos-patch-notes.md) | [platform-multidevice](../../map/platform-multidevice.md) |
| [ILCE-7RM3A QEMU boot profile](ilce-7rm3a-qemu.md) | [platform-multidevice](../../map/platform-multidevice.md) |
| [a6400 menu inventory](a6400-menu-inventory.md) | [menu-touch-ui](../../map/menu-touch-ui.md) |
| [2026-12-08 multi-body LIRO CC & zero-touch learnings](2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md) | [platform-multidevice](../../map/platform-multidevice.md) |

## Scope corrections

Both [live view](../../../tools/research/ptp_liveview_client.py) and the
[RAM utility](../../../tools/native_camera/mlv2/flash_ram_fast.py) list these PC Remote IDs.
Use them for the three bodies in the [multi-body notes](2026-12-08-multibody-liro-cc-and-zerotouch-learnings.md).

| Body | PC Remote | Evidence |
| --- | --- | --- |
| ILCE-6400 | `054C:0CAA` | [E0207 enumeration](../0207-first-physical-composite-pcremote-enumeration.md). The `0C37` in section 4.1 is incorrect. |
| ILCE-7C | `054C:0D2B` | [2.03 capture](../0888-ilce-7c-203-automated-filmsims-verification.md) and both 2.00 reports. Those report `0D2A` ([external](../external-ilce7c-usb-ids/README.md)) and `0D28` ([December report](ilce-7c-fw200-usb-and-sd-ground-truth.md)) for MTP. |
| ILCE-7M3 | `054C:0C34` | Sections 3.3 and 4.1 agree with an independent [Linux USB enumeration](https://github.com/gphoto/libgphoto2/issues/514). That report identifies the mode without specifying firmware. |

The [ZV-E10 native color reference](zve10-color-pipeline/zve10-native-color-porting-reference.md)
covers v0.3.3. The [four-stage note](zve10-color-pipeline/zve10-four-stage-color-pipeline.md)
still names v0.3.2 and gives `0x63B01280` for the generator.
[E0902](../0902-zve10-chroma-grid-entry-and-tables.md) confirms the grid entry at
`0x63AFF280` on 2.02. Which modes use the conversion remains open.
