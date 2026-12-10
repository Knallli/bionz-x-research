#!/usr/bin/env python3
"""Deterministic Phase-0 scanner and shard-map builder for #uxcscn.

Scans all 228 `.uxc` / `.uxd` containers in ILCE-6400 `nflasha15_unpacked/share/app/`
using the exact outer-header and `r0 = file + 8` offset-table rules verified in
`libObj.so` (`0x0079d4b4..0x0079de00`, E0513 / E0857), combines them with pinned
`libObj.so` and `viewUnified2.so` parser/layouter anchors, and partitions every
tracked object into 7 shards.

Usage::

    python -m tools.research.uxcscn_indexer build \
        --app-dir /path/to/nflasha15_unpacked/share/app \
        --out docs/uxcscn-map
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import struct
import sys

SCHEMA_VERSION = 1
MATURITY = {"UNMAPPED": 0.0, "LOCATED": 0.25, "DECOMPILED": 0.6, "SPEC_READY": 1.0}

DEFAULT_APP_DIR = Path(
    "firmware/extracted_a6400/"
    "firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/share/app"
)

LIBOBJ_SHA256 = "60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1"
VIEWUNIFIED2_SHA256 = "1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2"

SHARDS = (
    {
        "id": "X1A_container_header_parser",
        "title": "Container header/offset-table parser & WidgetLayouter anchors",
        "phase": 1,
        "summary": (
            "libObj.so `.uxc`/`.uxd` container parser (`0x0079d4b4..0x0079de00`), "
            "ResourceManager database/prefetch wrappers, WidgetLayouter open/switch/"
            "register entry points, and ViewSettingMenu layout-binding anchors."
        ),
        "questions": [
            "What do `u8[1]` (`0x0079d4de`) and `u8[0] >> 7` (`0x0079d4b4`) gate during ResourceManager prefetch and lookup?",
            "Which concrete `LayoutConverter` subclasses bind `viewRootPowerSw.uxc` and `viewSettingMenu.uxc` via `LayoutGroupManager::open()`?",
        ],
        "deliverable": "Verified binary parser contract and concrete LayoutConverter/WidgetLayouter binding table.",
    },
    {
        "id": "X1B_string_color_tables",
        "title": "String, color, font-language, and style resource tables",
        "phase": 1,
        "summary": (
            "All 34 `string_*.uxc` UTF-8 localization tables (`0x1e` namespace), "
            "`color_cmn.uxc` (`0x3a` RGBA8888), `lang_cmn.uxc` (`0x36` font names), "
            "and `style_cmn.uxc` (`0x26` text/widget styles)."
        ),
        "questions": [
            "What are the remaining fields of the 36-byte `style_cmn.uxc` records beyond `res_id`, `0x08`, and foreground RGBA8888?",
            "Why does `string_canadianfrench.uxc` use `table_mode=0` while the other 33 `string_*.uxc` files use `table_mode=3`?",
        ],
        "deliverable": "Complete record schemas for `0x1e`, `0x3a`, `0x36`, and `0x26` resource tables.",
    },
    {
        "id": "X1C_image_icon_atlases",
        "title": "`uxd\\x07` image and icon atlases",
        "phase": 1,
        "summary": (
            "All 8 `uxd\\x07` (`0x07647875`) image/icon atlas containers (`0x1a` namespace) "
            "carrying 20-byte image descriptors and `/dev/ldec`-decompressed UI assets."
        ),
        "questions": [
            "How are `flags` (`0xe0000000` / `0xe8000000` / `0x80000000`) and `/dev/ldec` LZ77 vs raw pixel payloads dispatched inside `ResourceManager`?",
            "Which pixel formats (RGBA4444, indexed LUT, alpha-only) map to each `flags` value?",
        ],
        "deliverable": "Verified `uxd\\x07` 20-byte descriptor + pixel/LZ77 payload decoder.",
    },
    {
        "id": "X2A_root_power_boot_scenes",
        "title": "Root, power, boot, salvage, and master scene templates",
        "phase": 2,
        "summary": (
            "`viewRootPowerSw.uxc`, `master_*.uxc` templates, boot/initial-setting/power-off/"
            "battery/salvage/update/certification/calibration/clock scenes (`0x7e` namespace)."
        ),
        "questions": [
            "What opcodes/tags populate the variable-length bytecode stream following the 64-byte scene header in `viewRootPowerSw.uxc`?",
            "How do `master_camera.uxc`, `master_browser.uxc`, `master_network.uxc`, and `master_other.uxc` supply inherited templates to child views?",
        ],
        "deliverable": "Decoded 64-byte scene header + tag/bytecode schema for root and master templates.",
    },
    {
        "id": "X2B_menu_fn_caution_layouts",
        "title": "Menu, Fn, QuickNavi, Caution, Help, and dialog layouts",
        "phase": 2,
        "summary": (
            "`LayoutMaster_Menu.uxc`, `viewBaseMenu.uxc`, `viewGlobalMenu.uxc`, `viewSettingMenu.uxc`, "
            "`viewFnMenu.uxc`, `viewQuickNavi.uxc`, `viewCaution.uxc`, `viewRichHelpGuide.uxc`, "
            "keyboard, confirm dialogs, and menu-reset/save scenes."
        ),
        "questions": [
            "How do `LayoutMaster_Menu.uxc` and `viewSettingMenu.uxc` bind `PAS_MenuListTab` (`0xa056f604`) and `PAS_MenuListCategorizedItem` (`0xdabd8bcb`)?",
            "How are `CautionConfig.so` caution IDs mapped into `viewCaution.uxc` and `viewRichHelpGuide.uxc`?",
        ],
        "deliverable": "Widget-binding map for Menu/Fn/Caution/Help `.uxc` layouts.",
    },
    {
        "id": "X2C_shooting_rec_playback_scenes",
        "title": "Shooting, movie recording, focus, exposure, playback, and transfer scenes",
        "phase": 2,
        "summary": (
            "`viewmovierecpatch.uxc`, `IRShooting.uxc`, live-view shooting/focus/exposure/ISO/WB/"
            "drive/picture-profile scenes, single/index/movie/panorama playback, delete/protect/"
            "rating/DPOF, and USB/FTP/TV transfer scenes."
        ),
        "questions": [
            "Which entries in `viewmovierecpatch.uxc` (34 valid of 109 slots) patch `master_camera.uxc` during movie recording?",
            "How do `viewSinglePb.uxc` / `viewMoviePb.uxc` / `viewIndexPb.uxc` reference `image_*` and `string_*` resources?",
        ],
        "deliverable": "Classified scene-entry inventory for shooting, movie, playback, and transfer views.",
    },
    {
        "id": "X9R_residue",
        "title": "Residue: remaining specialized and connectivity scenes",
        "phase": 2,
        "summary": (
            "Specialized `0x7e` `.uxc` scenes not yet assigned to core boot, menu, or shooting/playback "
            "flows (e.g., remote camera control, Wi-Fi/BT/LAN setup, GPS/EPO, timecode, motion/waterproof)."
        ),
        "questions": [
            "Which residue `.uxc` scenes are active on ILCE-6400 vs shared CXD90045 platform leftovers?",
        ],
        "deliverable": "Each residue `.uxc` scene either assigned to a consumer shard or documented as inactive.",
    },
)

X2A_NAMES = {
    "viewRootPowerSw.uxc",
    "master_browser.uxc",
    "master_camera.uxc",
    "master_network.uxc",
    "master_other.uxc",
    "viewSnapShotBoot.uxc",
    "viewInitialSetting.uxc",
    "viewAutoPowerOff.uxc",
    "viewBatteryAuthentication.uxc",
    "viewSalvageRestore.uxc",
    "viewUserUpdate.uxc",
    "viewUpdateRootCertificate.uxc",
    "viewVersionNumber.uxc",
    "viewCertificationLogo.uxc",
    "viewDummyBlack.uxc",
    "viewCalibration.uxc",
    "viewCleaningMode.uxc",
    "viewAreaSet.uxc",
    "viewDateSet.uxc",
    "viewNtscPalSEL_D.uxc",
    "viewRecovery.uxc",
    "viewAutoRepair.uxc",
    "viewManualRepair.uxc",
    "viewManualRepairForPlay.uxc",
}

X2B_NAMES = {
    "LayoutMaster_Menu.uxc",
    "viewBaseMenu.uxc",
    "viewGlobalMenu.uxc",
    "viewSettingMenu.uxc",
    "viewFnMenu.uxc",
    "viewQuickNavi.uxc",
    "viewCaution.uxc",
    "viewRichHelpGuide.uxc",
    "viewCommonDedicatedScreenBase.uxc",
    "viewCommonDedicatedScreenFunc.uxc",
    "viewExecuteConfirmDlg.uxc",
    "viewGenKeyboard.uxc",
    "viewKeyboard.uxc",
    "viewModeDialGuide.uxc",
    "viewSettingReset.uxc",
    "viewSettingSave.uxc",
    "viewSettingSaveRemote.uxc",
    "viewRecCustomReset.uxc",
    "viewRecallShootSet.uxc",
    "viewCopyrightInformation.uxc",
    "viewEditPrefixFileName.uxc",
}

X2C_PREFIXES = (
    "IRShooting",
    "viewIR",
    "viewmovierecpatch",
    "viewMovie",
    "viewStlrec",
    "viewCommonShootingSetting",
    "viewShootingInfoDisp",
    "viewFocus",
    "viewAf",
    "viewRegisteredAfFrame",
    "viewresetRegisteredAfFrame",
    "viewExposure",
    "viewShutterSpeed",
    "viewISO",
    "viewIso",
    "viewWhiteBalance",
    "viewCustomWB",
    "viewCreativeStyle",
    "viewPicture",
    "viewSLog",
    "viewDgtlZoom",
    "viewZoom",
    "viewCustomZebra",
    "viewFaceDetection",
    "viewIndividualRecognition",
    "viewObject",
    "viewSmileShutter",
    "viewSelfTimer",
    "viewRecDriveMode",
    "viewContPriorityExpMode",
    "viewContPbGroup",
    "viewIntervalSetting",
    "viewPanorama",
    "viewPhotoCapture",
    "viewAutoDualRec",
    "viewAutoSelection",
    "viewBeautyEffect",
    "viewScnSelection",
    "viewFlashLevel",
    "viewFinderFrameRate",
    "viewEvf",
    "viewLcdBrightness",
    "viewMonitorBrightness",
    "viewAudioRecLevel",
    "viewVolume",
    "viewSinglePb",
    "viewIndexPb",
    "view3DPb",
    "viewDemoMoviePb",
    "viewPlayingMedia",
    "viewAutoPlay",
    "viewNoImage",
    "viewImageRotate",
    "viewDelete",
    "viewProtect",
    "viewRating",
    "viewDpof",
    "viewFormat",
    "viewCreateFolder",
    "viewSelectFolder",
    "viewSelectContentType",
    "viewSelectTransferType",
    "viewGroupSelection",
    "viewMedia",
    "viewViewOnTV",
    "viewUsb",
    "viewFtp",
    "viewSend",
    "viewTriDial",
    "viewLensRing",
    "viewManualControlDial",
)

# Conservative grading overrides backed by cited evidence records.
# Header-parsed-only `.uxc` files stay UNMAPPED.
CONTAINER_OVERRIDES: dict[str, tuple[str, list[str], str]] = {
    "string_english.uxc": (
        "DECOMPILED",
        ["E0513", "E0857", "map:uxcscn#UXC03"],
        "Mode-3 offset table and (u32 res_id, UTF-8 NUL-terminated string) schema verified against CautionConfig.so.",
    ),
    "color_cmn.uxc": (
        "DECOMPILED",
        ["E0857", "map:uxcscn#UXC04"],
        "8-byte (u32 res_id 0x3a094000|idx, u32 rgba8888) record structure decoded.",
    ),
    "lang_cmn.uxc": (
        "DECOMPILED",
        ["E0857", "map:uxcscn#UXC04"],
        "(u32 res_id 0x36066000|idx, NUL-terminated ASCII font name) record structure decoded.",
    ),
    "style_cmn.uxc": (
        "LOCATED",
        ["E0857", "map:uxcscn#UXC04"],
        "36-byte style records with 0x2607a000|idx and RGBA8888 color located; remaining style fields unverified.",
    ),
    "viewRootPowerSw.uxc": (
        "DECOMPILED",
        ["E0657", "E0857", "map:uxcscn#UXC05"],
        "64-byte scene record header + variable-length bytecode payload decoded; loaded by DefRootView in E0657.",
    ),
    "LayoutMaster_Menu.uxc": (
        "DECOMPILED",
        ["E0511", "E0857", "map:uxcscn#UXC05"],
        "64-byte scene header, 640x480 bounds, and PAS_MenuListTab/PAS_MenuListCategorizedItem IDs decoded.",
    ),
    "viewSettingMenu.uxc": (
        "LOCATED",
        ["E0511", "E0857"],
        "Main ViewSettingMenu layout (id=0x004c, root 0x7e098000, PAS_MenuListTab 0xa056f604).",
    ),
    "viewBaseMenu.uxc": (
        "LOCATED",
        ["E0511", "E0857"],
        "Base menu layout (id=0x008d, root 0x7e11a000) located.",
    ),
    "viewGlobalMenu.uxc": (
        "LOCATED",
        ["E0511", "E0857"],
        "Global menu layout (id=0x008e, root 0x7e11c000) located.",
    ),
    "viewFnMenu.uxc": (
        "LOCATED",
        ["E0511", "E0857"],
        "Fn menu layout (id=0x003c, root 0x7e078000) located.",
    ),
    "master_camera.uxc": (
        "LOCATED",
        ["E0511", "E0857"],
        "Master camera layout (id=0x004e) located.",
    ),
    "viewmovierecpatch.uxc": (
        "LOCATED",
        ["E0857", "map:uxcscn#UXC05"],
        "34/109 valid 0x7e03a0xx scene entries with 64-byte scene record headers verified.",
    ),
}

ANCHORS = (
    {
        "id": "uxc.libobj.offset_table_parser",
        "shard": "X1A_container_header_parser",
        "address": "0x0079d4b4",
        "kind": "function_range",
        "title": "libObj.so .uxc/.uxd inner header and offset-table parser (0x0079d4b4..0x0079d5c2)",
        "state": "DECOMPILED",
        "evidence": ["E0513", "E0857", "map:uxcscn#UXC02"],
        "goal": "Verify u8[1] and bit7 flag consumers in callers.",
        "note": "Decodes header_size, table_mode (0/1/3), data_offset, entry_count, and entry pointer.",
    },
    {
        "id": "uxc.libobj.magic_branch",
        "shard": "X1A_container_header_parser",
        "address": "0x0079dd38",
        "kind": "branch",
        "title": "libObj.so 'c' (0x63) vs 'd' (0x64) magic validation branch",
        "state": "DECOMPILED",
        "evidence": ["E0513", "E0857", "map:uxcscn#UXC02"],
        "goal": "Trace caller-side resource type registration.",
        "note": "Dispatches 0x0079dc40 ('uxc\\x07') vs 0x0079dc9c ('uxd\\x07') then sets r6 = r0 + 8.",
    },
    {
        "id": "uxc.libobj.resmgr_set_database",
        "shard": "X1A_container_header_parser",
        "address": "0x005ea0dc",
        "kind": "export",
        "title": "ux::resmgr::ResourceManager::setDatabase",
        "state": "LOCATED",
        "evidence": ["E0513"],
        "goal": "Decompile database mount/registration wrapper into 0x0079ec10+.",
        "note": "",
    },
    {
        "id": "uxc.libobj.resmgr_sync_prefetch",
        "shard": "X1A_container_header_parser",
        "address": "0x005ea334",
        "kind": "export",
        "title": "ux::resmgr::ResourceManager::syncPrefetchTextImage",
        "state": "LOCATED",
        "evidence": ["E0513"],
        "goal": "Decompile synchronous text/image prefetch path into 0x007a1a68+.",
        "note": "",
    },
    {
        "id": "uxc.libobj.layouter_open",
        "shard": "X1A_container_header_parser",
        "address": "0x005c753c",
        "kind": "function",
        "title": "ux::wgtlay::LayoutGroupManager::open()",
        "state": "DECOMPILED",
        "evidence": ["E8534"],
        "goal": "Verify Layout/LayoutGroup virtual slots beyond +0x18/+0x20/+0x2c.",
        "note": "Called by WidgetLayouter::openFirst/openLast/openBefore/openAfter.",
    },
    {
        "id": "uxc.libobj.layouter_switch",
        "shard": "X1A_container_header_parser",
        "address": "0x005c73a8",
        "kind": "function",
        "title": "ux::wgtlay::LayoutGroupManager::switchLayout()",
        "state": "DECOMPILED",
        "evidence": ["E8534"],
        "goal": "Verify closing/opening trigger and status code 0x25..0x29 contracts.",
        "note": "Called by WidgetLayouter::switchFirst/switchLast/switchBefore/switchAfter.",
    },
    {
        "id": "uxc.libobj.layouter_open_layout",
        "shard": "X1A_container_header_parser",
        "address": "0x005c7230",
        "kind": "function",
        "title": "ux::wgtlay::LayoutGroupManager::openLayout()",
        "state": "DECOMPILED",
        "evidence": ["E8534"],
        "goal": "Map LayoutGroup map lookup and converter ID verification.",
        "note": "",
    },
    {
        "id": "uxc.libobj.layout_converter_get_widget",
        "shard": "X1A_container_header_parser",
        "address": "0x005c8f20",
        "kind": "export",
        "title": "ux::wgtlay::LayoutConverter::getWidget",
        "state": "DECOMPILED",
        "evidence": ["E8536"],
        "goal": "Identify concrete LayoutConverter subclasses for .uxc scenes.",
        "note": "",
    },
    {
        "id": "uxc.libobj.widget_layouter_sys_init",
        "shard": "X1A_container_header_parser",
        "address": "0x005cb700",
        "kind": "export",
        "title": "ux::wgtlay::WidgetLayouter::sys_initialize",
        "state": "DECOMPILED",
        "evidence": ["E8536"],
        "goal": "Map static widget/animation class registrations.",
        "note": "",
    },
    {
        "id": "uxc.viewunified2.view_setting_menu_instance",
        "shard": "X1A_container_header_parser",
        "address": "0x00205574",
        "kind": "function",
        "title": "ViewSettingMenuToInstance",
        "state": "LOCATED",
        "evidence": ["E0511"],
        "goal": "Decompile ViewSettingMenu lifecycle and layout factory binding.",
        "note": "",
    },
    {
        "id": "uxc.viewunified2.view_setting_menu_layout_info",
        "shard": "X1A_container_header_parser",
        "address": "0x00210976",
        "kind": "callsite",
        "title": "ViewBase::setLayoutManagementInformation(0xaadca2c7, factory_fn)",
        "state": "LOCATED",
        "evidence": ["E0511"],
        "goal": "Decode factory_fn binding 0xaadca2c7 to viewSettingMenu.uxc.",
        "note": "",
    },
    {
        "id": "uxc.viewunified2.view_setting_menu_action1",
        "shard": "X1A_container_header_parser",
        "address": "0x002127e8",
        "kind": "function",
        "title": "ViewSettingMenu Action1 widget dispatch (0xa056f604 / 0xdabd8bcb)",
        "state": "LOCATED",
        "evidence": ["E0511"],
        "goal": "Decompile state 1..4 widget transitions.",
        "note": "",
    },
)


def parse_container(path: Path) -> dict:
    """Parse the 8-byte outer header and `r0 = file + 8` inner offset table."""
    data = path.read_bytes()
    if len(data) < 16:
        raise ValueError(f"{path.name}: file too small ({len(data)} B)")
    magic_bytes = data[:4]
    if magic_bytes not in (b"uxc\x07", b"uxd\x07"):
        raise ValueError(f"{path.name}: unexpected magic {magic_bytes!r}")
    magic = "uxc\\x07" if magic_bytes == b"uxc\x07" else "uxd\\x07"
    r0 = data[8:]
    header_size = r0[0] & 0x7C
    table_mode = r0[0] & 0x03
    u16_2 = struct.unpack_from("<H", r0, 2)[0]
    w1 = struct.unpack_from("<I", r0, 4)[0]
    data_offset = (w1 >> 11) & 0x7FFC
    entry_count = w1 & 0x1FFF
    thresh = struct.unpack_from("<H", r0, 8)[0] if table_mode == 3 else None

    table_off = 8 + header_size
    data_base = table_off + data_offset
    if data_base > len(data):
        raise ValueError(f"{path.name}: data_base 0x{data_base:x} > size {len(data)}")

    valid_entries = 0
    first_res_id = None
    for idx in range(entry_count):
        if table_mode == 0:
            v = struct.unpack_from("<H", data, table_off + idx * 2)[0]
            off = None if v == 0xFFFF else (v << 2)
        elif table_mode == 1:
            off = struct.unpack_from("<I", data, table_off + idx * 4)[0]
        elif table_mode == 3:
            pos = table_off + (
                idx * 2 if idx <= thresh else (thresh + 2 * (idx - thresh)) * 2
            )
            v = struct.unpack_from("<H", data, pos)[0]
            if v == 0xFFFF:
                off = None
            elif v & 0x8000:
                lo = struct.unpack_from("<H", data, pos + 2)[0]
                off = (((v & 0x7FFF) << 16) | lo) << 2
            else:
                off = v << 2
        else:
            raise ValueError(f"{path.name}: unsupported table_mode {table_mode}")
        if off is not None:
            abs_off = data_base + off
            if abs_off + 4 > len(data):
                raise ValueError(f"{path.name}: entry {idx} OOB at 0x{abs_off:x}")
            valid_entries += 1
            if first_res_id is None:
                first_res_id = struct.unpack_from("<I", data, abs_off)[0]

    return {
        "name": path.name,
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "magic": magic,
        "r0_byte0": f"0x{r0[0]:02x}",
        "header_size": header_size,
        "table_mode": table_mode,
        "resource_file_id": f"0x{u16_2:04x}",
        "data_offset": f"0x{data_offset:x}",
        "entry_count": entry_count,
        "valid_entries": valid_entries,
        "first_res_id": f"0x{first_res_id:08x}" if first_res_id is not None else None,
    }


def classify_shard(meta: dict) -> str:
    name = meta["name"]
    if meta["magic"] == "uxd\\x07":
        return "X1C_image_icon_atlases"
    if name.startswith("string_") or name in ("color_cmn.uxc", "lang_cmn.uxc", "style_cmn.uxc"):
        return "X1B_string_color_tables"
    if name in X2A_NAMES:
        return "X2A_root_power_boot_scenes"
    if name in X2B_NAMES:
        return "X2B_menu_fn_caution_layouts"
    if any(name.startswith(prefix) for prefix in X2C_PREFIXES):
        return "X2C_shooting_rec_playback_scenes"
    return "X9R_residue"


def build_container_item(meta: dict) -> dict:
    name = meta["name"]
    if name in CONTAINER_OVERRIDES:
        state, evidence, note = CONTAINER_OVERRIDES[name]
    elif meta["magic"] == "uxd\\x07":
        state = "LOCATED"
        evidence = ["E0857", "map:uxcscn#UXC04", "index:uxcscn_map"]
        note = "20-byte uxd\\x07 image descriptor header decoded; pixel/LZ77 payload pending."
    elif name.startswith("string_"):
        state = "LOCATED"
        evidence = ["E0513", "E0857", "index:uxcscn_map"]
        note = "String table header and offset table verified; UTF-8 records match string_english.uxc."
    else:
        state = "UNMAPPED"
        evidence = ["E0857", "index:uxcscn_map"]
        note = "Outer header and offset table parsed; internal scene/widget payload unverified."

    return {
        "name": name,
        "size": meta["size"],
        "sha256": meta["sha256"],
        "magic": meta["magic"],
        "table_mode": meta["table_mode"],
        "resource_file_id": meta["resource_file_id"],
        "entry_count": meta["entry_count"],
        "valid_entries": meta["valid_entries"],
        "first_res_id": meta["first_res_id"],
        "state": state,
        "evidence": evidence,
        "note": note,
    }


def build_map(app_dir: Path, out_dir: Path) -> dict:
    app_dir = Path(app_dir)
    out_dir = Path(out_dir)
    if not app_dir.is_dir():
        raise FileNotFoundError(f"app_dir not found: {app_dir}")

    uxc_files = sorted(app_dir.glob("*.uxc"))
    if not uxc_files:
        raise ValueError(f"no .uxc files found in {app_dir}")

    parsed = [parse_container(p) for p in uxc_files]
    by_shard_containers: dict[str, list[dict]] = {s["id"]: [] for s in SHARDS}
    for meta in parsed:
        shard_id = classify_shard(meta)
        by_shard_containers[shard_id].append(build_container_item(meta))

    by_shard_anchors: dict[str, list[dict]] = {s["id"]: [] for s in SHARDS}
    for anchor in ANCHORS:
        entry = {k: v for k, v in anchor.items() if k != "shard"}
        by_shard_anchors[anchor["shard"]].append(entry)

    uxc_count = sum(1 for m in parsed if m["magic"] == "uxc\\x07")
    uxd_count = sum(1 for m in parsed if m["magic"] == "uxd\\x07")
    denominators = {
        "schema_version": SCHEMA_VERSION,
        "meta": {
            "corpus": "ILCE-6400 2.00 nflasha15_unpacked/share/app",
            "container_count": len(parsed),
            "uxc_magic_count": uxc_count,
            "uxd_magic_count": uxd_count,
            "libobj_sha256": LIBOBJ_SHA256,
            "viewunified2_sha256": VIEWUNIFIED2_SHA256,
        },
        "shards": [s["id"] for s in SHARDS],
        "containers": [m["name"] for m in parsed],
        "anchors": [a["id"] for a in ANCHORS],
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    shards_dir = out_dir / "shards"
    shards_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "denominators.json").write_text(
        json.dumps(denominators, indent=2) + "\n", encoding="utf-8"
    )

    for shard_meta in SHARDS:
        sid = shard_meta["id"]
        containers = by_shard_containers[sid]
        anchors = by_shard_anchors[sid]
        shard_payload = {
            "schema_version": SCHEMA_VERSION,
            "shard": sid,
            "title": shard_meta["title"],
            "phase": shard_meta["phase"],
            "summary": shard_meta["summary"],
            "owner": "unassigned",
            "status": "UNMAPPED",
            "questions": shard_meta["questions"],
            "deliverable": shard_meta["deliverable"],
            "scope": {
                "containers": len(containers),
                "anchors": len(anchors),
            },
            "items": {
                "containers": containers,
                "anchors": anchors,
            },
            "notes": [],
        }
        (shards_dir / f"{sid}.json").write_text(
            json.dumps(shard_payload, indent=2) + "\n", encoding="utf-8"
        )

    return denominators


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="Scan .uxc/.uxd containers and write denominators + shards")
    b.add_argument("--app-dir", type=Path, default=DEFAULT_APP_DIR)
    b.add_argument("--out", type=Path, default=Path("docs/uxcscn-map"))
    args = parser.parse_args(argv)
    try:
        denom = build_map(args.app_dir, args.out)
    except (OSError, ValueError) as exc:
        print(f"uxcscn_indexer: {exc}", file=sys.stderr)
        return 1
    meta = denom["meta"]
    print(
        f"uxcscn_indexer: wrote {len(denom['shards'])} shards covering "
        f"{meta['container_count']} containers ({meta['uxc_magic_count']} uxc, "
        f"{meta['uxd_magic_count']} uxd) and {len(denom['anchors'])} anchors to {args.out}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
