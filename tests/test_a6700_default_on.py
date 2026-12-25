"""E9605 policy pins (owner decision 2026-12-08): hardware models default ON, stand-ins opt-in.
Owner decision 2026-12-13: every option the frontier runs used explicitly is default-on too (stand-ins included), inert without prerequisite.

No QEMU, camera, USB or SD.  Parses the C sources of both ILCE-6700 machines:
 - every bool property of ``sony-a6700`` / ``sony-a6700-cp`` must be classified here, so a new
   property forces a decision (hardware model = default on, anything else = default off);
 - the hardware models are set true in ``instance_init``, the stand-ins/probes/debug/alternatives are not;
 - a defaulted option with an absent prerequisite is dropped (inert), an explicit one is not;
 - the recorded rebind of a pre-flip rung (``A6700_REBIND_DROPPED_*``) only waives tokens the rung recorded.
"""

import os
import re
import unittest
from pathlib import Path
from unittest import mock

from tools.research import a6700_cosim_snapshot as cs
from tools.research import a6700_snapshot as snaps

from project_paths import emulator_dir, emulators_location

if emulators_location()[1] == "in-tree":
    # The pre-split emulators/ copy in this repository is frozen; this module checks the current sources.
    raise unittest.SkipTest("needs a checkout of AlphaPrism-dev/emulators (docs/A6700_SESSION_SETUP.md section 0)")

ROOT = Path(__file__).resolve().parents[1]
AP = (emulator_dir("qemu-a6700") / "hw/arm/sony-a6700.c").read_text(encoding="utf-8")
CP = (emulator_dir("qemu-a6700") / "hw/arm/sony-a6700-cp.c").read_text(encoding="utf-8")

# --- classification -----------------------------------------------------------------------------
AP_HW_ON = {
    "parallel-time",   # plan AF: per-vCPU clocks in a round-robin round (patch_rr_parallel_time.py), =off upstream
    "gpe-execute","sfifo-complete", "gpe-draw", "gpe-draw-spc", "hwtimer-irq", "adc-complete", "sysv-clock",
    "gpio-model", "ldec", "crypt-window-wait", "pl330-dmaend-flush", "pcie-ep", "pciedma",
    "pciedma-irq-mask", "pciedma-strict", "cp-link-bell", "cp-link-pull", "cp-link-pull-defer", "cp-link-pull-slots",
    "cp-link-defer-all", "cp-link-bell-latch", "cp-link-bell-pulse", "cp-link-bell-ch1-pin",
    "cp-link-bell-line",    # E9864
    "cp-link-icdt-dma", "cp-link-serve-pull", "cp-link-serve-pull-split",
    "gpio-key-idle-high",
    "scu-decode", "tca", "xreset-req",    # E6700002: SCU per-offset decode, TCA ACK block, XRESET_REQ
    "scu-cmd",    # upm.ko's clock change command in the SCU
    "timer-count-reset", "usbphy-sram-bypass",    # E6700005: =off controls of two E6700002 AP changes
    "sysv-camv-irq",    # E9771: camera V line of the SYSV block on INTID 32
    "sysv-field-irq",    # INTID 69 as one edge per field, so that the AP returns movie frames
    "imola",             # AP video encoder core, command-level model
    # 2026-12-13 backlog session (AP items): default-on hardware models, =off controls
    "scu-seed", "scu-size-2k",          # AP-02: live SCU words + 2 KiB SCU window
    "pl330-abort-line",                 # AP-04: dedicated PL330 abort lines INTID 144/177
    "gic-live-targets",                 # AP-05: per-INTID SPI targets from live ITARGETSR
    "pcie-phy-size-256k",               # AP-15: live 0x40000 pcie_i PHY window (same base decode)
    "i2c-designware",                   # AP-09: two DW_apb_i2c masters at 0xF1012000/0xF1013000
    "ddr-phy",                          # 2026-12-14: DDRC latches, DDR PHY 0xF105E000 and eFuse 0xF13B8000
    "ap-dram-lo-alias",                 # plan L: AP cores see DRAM at its 32-bit bus address (CPU view only)
    "ddrc-cmd",                         # plan R.2: command-driven AP DDRC (WRMODE, INTSTAT, LPSTATE); no prerequisite
    "sd-slot",                          # E9453: removable SD controller always present, slot empty without a card image
    "apsabin", "aprc",                  # E6700065: AP SABIN vector units and rc resize engines
    "apjpeg",                           # AP JPEG units 0xF3020000.. (the cp-jpeg device on the AP bus)
}
# AP models held in file-scope switches (rung layout): property -> declaration
AP_HW_ON_FILE_SCOPE = {
    "bt-hci": "static bool a6700_bt_hci = true;",        # BCM4339 Bluetooth on uart3
    "bcm-wlan": "static bool a6700_bcm_wlan = true;",    # the chip's Wi-Fi half on MMC2
    "cp-off-net": "static bool a6700_cp_off_net = true;",  # CP XPOWEROFF (P1.3) on AP P1.3 (C2M_OFF)
}
# CP property name -> state field
CP_HW_ON = {
    "cp-timer-irq": "timer_irq", "cp-dma-window": "dma_window", "cp-aif-window": "aif_window",
    "cp-aif-window2": "aif_window2", "cp-vph-window": "vph_window", "cp-f348-window": "f348_window",
    "cp-sgc-irq": "sgc_irq",
    "cp-zpd-window": "zpd_window", "cp-camtdl-window": "camtdl_window",
    "cp-camv-dmy": "camv_dmy",    # CDC dummy live view V to unit-0 input 25, inert without cp-camv-sync
    "cp-hs-latch": "gap_hs_latch", "cp-prc-ports": "gap_prc_ports", "cp-scu-cmd": "gap_scu_cmd",
    "cp-adc-irq": "gap_adc_irq", "cp-ospi-model": "ospi_model", "cp-jpeg": "cp_jpeg", "cp-sacore": "cp_sacore", "cp-audio": "cp_audio",
    "cp-mtg-recv-tick": "mtg_recv_tick", "cp-vph-sync": "vph_sync", "cp-dram-window": "cp_dram_ext",
    "cp-dmac-model": "dmac_model", "cp-link-bell-out": "cp_link_bell_out",
    "cp-link-peer-pull": "cp_link_peer_pull", "cp-link-peer-pull-split": "cp_link_peer_pull_split",
    "cp-link-dram-write": "cp_link_dram_write", "cp-mtg-status": "mtg_status",
    # owner decision 2026-12-10: models are integrated default on from one firmware-derived contract
    "cp-vph-pnl-frame": "vph_pnl_frame",    # E9644
    "cp-vph-line-frame": "vph_line_frame",  # E9797
    "cp-camv-sync": "camv_sync",            # E9767
    "cp-mtg-ref-tick": "mtg_ref_tick",      # E9770
    "cp-vph-ext-window": "cp_vph_ext_window",  # E9863
    "cp-vph-u2-compare": "vph_u2_compare",     # E9866
    "cp-vph-sync-frame": "vph_sync_frame",     # E9866
    "cp-vfxmix": "vfxmix",                     # VFXMIX units 0xF554-0xF556
    "cp-panel": "cp_panel",                    # panel picture of the latched VPH OSD port R5
    "cp-adc": "cp_adc",                        # E9870
    "cp-tpu": "cp_tpu",                        # E9870
    "cp-disp-latch": "cp_disp_latch",          # E9882
    "cp-vout-ready": "cp_vout_ready",          # E9883
    "cp-reg-store": "cp_reg_store",            # E9870
    "cp-gpioint": "cp_gpioint",                # plan AB: FUSB GPIO-interrupt block 0xF1030000
    "cp-evsel-u1": "cp_evsel_u1",              # E9870
    # 2026-12-13 backlog session (CP items): live MMU window attributes
    "cp-live-windows": "cp_live_windows",      # CP-02: 0xC0000000..0xD3FFFFFF live windows
    "cp-memcfg4-device": "cp_memcfg4_device",  # CP-03: memcfg4 is Device live, not RAM
    # plan AI: pl330 pair default on; cp-dma-window is its =off fallback
    "cp-dma330": "dma330",
}
# Default-on CP models kept in a file-scope variable (layout-neutral): property name -> its initialiser.
CP_HW_ON_FILE_SCOPE = {
    "cp-input": "static bool cp_input = true;",                          # da-dials: dials and touch panel
    "cp-lens-detect-open": "static bool cp_lens_detect_open = true;",   # E9772
    "cp-lens": "static bool cp_lens = true;",                            # generic lens
    "cp-lens-mf": "static bool cp_lens_mf = true;",                      # its AF/MF switch at MF
    "cp-fopd-events": "static bool cp_fopd_events = true;",              # AF detection events per frame
    "cp-aspi": "static bool cp_aspi = true;",                            # CP SPI link to Adam
    "cp-dgain": "static bool cp_dgain = true;",                          # the body's digital gain on pictures and OPD
    "cp-opd": "static bool cp_opd = true;",                                # OPD exposure zones and picture brightness
    "cp-frc-2mhz": "static bool cp_frc_2mhz = true;",                    # FRC counters at 2 MHz (cn-bonobo)
    "cp-uart": "static bool cp_uart_pl011 = true;",                     # E6700002
    "cp-scu-straps": "static bool cp_scu_straps = true;",               # E6700005
    "cp-ddr-phy": "static bool cp_ddr_phy = true;",                     # 2026-12-14 DDR PHY/eFuse/DDRC
    "cp-ddrc-cmd": "static bool cp_ddrc_cmd = true;",                   # plan W.1: CP DDRC command model, needs cp-ddr-phy
    "parallel-time": "static bool cp_parallel_time = true;",   # plan AF: per-vCPU clocks in a round-robin round
    "cp-reset-hold": "static bool cp_reset_hold = true;",               # E6700003 CP_RESET holds the cores only
    "spi0-boundary-apply": "static bool cp_spi0_boundary_apply = true;",  # plan P.1, inert without cp-spi0-link
    "cp-sio-link": "static bool cp_sio_link = true;",             # plan AR: CP SIO ch5 to Darwin, inert without its socket or cp-sio-xfer
    "pcie-prsnt-net": "static bool cp_pcie_prsnt_net = true;",    # plan Q.1, inert without cp-spi0-link
    "pcie-mem-link": "static bool cp_pcie_mem_link = true;",      # plan Q.3, inert without the link or cp-pcie-b-alias
    "cp-pcie-b-alias": "static bool cp_pcie_b_alias = true;",     # plan Q.2: CPU-only view with the 0xB_ RAM alias
    "cp-tlb-retention": "static bool cp_tlb_retention = true;",   # plan V: retained stage-1 translations, AArch64 walks only
    "cp-camcore": "static bool cp_camcore = true;",                 # plan AG: CamCore register space, 64 pages + L2 +0x810
    "cp-slvsec": "static bool cp_slvsec = true;",                   # SLVS-EC M-PHY 0xF1248000 + link 0xF3490000 (C28)
    "cp-camcore-events": "static bool cp_camcore_events = true;",   # sensor frame events: CLV/CamLV PIG start and end
    "cp-panel-video": "static bool cp_panel_video = true;",         # VPH R4 video plane in the panel picture
    "cp-panel-dcs": "static bool cp_panel_dcs = true;",             # rear panel DCS address mode / display off
    "cp-imager-p2s": "static bool cp_imager_p2s = true;",           # sensor control channel P2S in cp-hs (INTID 36)
    "cp-isp": "static bool cp_isp = true;",                          # ISP register space F4n00000 + resizer/F348 pages, storage only
    "cp-stp": "static bool cp_stp = true;",                        # plan AJ: STP block, seven 0x2000 windows at 0xF4030000 + n*0x100000
    "cp-hdmitx": "static bool cp_hdmitx = true;",                   # plan AL (E6700047): HDMI TX window 0xF1280000..0xF129FFFF, replaces 0xF128C000 of cp-reg-store
    "cp-cec": "static bool cp_cec = true;",                         # HDMI CEC controller 0xF4810000, status write 1 to clear
    "adam": "static bool cp_adam_model = true;",                    # plan AI: real Adam cores, needs cp-ospi-model and -icount
}
# Everything else stays opt-in.  Reason classes: stand-in (host-made reply or input), probe, debug,
# alternative (mutually exclusive or boot mode), input-bound (needs a host file/drive), harness-managed.
AP_OPT_IN = {
    "emmc-live-regs": "stand-in",  # plan C: live Samsung eMMC CID/CSD/EXT_CSD, launcher-passed, default off
    "cp-front-key": "stand-in", "cp-img-set-dispres0": "stand-in", "cp-adf-st5-freq10": "stand-in",
    "cp-adf-so10": "stand-in", "cp-adf-so10-vdf": "probe", "cp-adf-svc0165-zero": "probe",
    "cp-seq-probe-ackall": "probe", "cp-seq-probe-zero-sync": "probe", "cp-hdmi-probe-zero": "probe",
    "cp-adf-probe-0329-zero": "probe", "cp-adf-probe-0327-zero": "probe", "cp-adf-svc033f": "stand-in",
    "cp-adf-vdf020b": "stand-in",
    "ap-send-trace": "debug",
    "dwc3-gadget": "alternative",
    "cp-link-snap": "harness-managed",
    "ap-rom-boot": "alternative",    # E6700004 boot mode: cores reset into ap-bootrom
    "emmc-rom-warm": "stand-in", "crypt-emmc-xts": "stand-in", "spacc-id": "stand-in",
    "spacc-engine": "stand-in", "emmc-boot-op": "stand-in", "emmc-rom-sleep": "stand-in",  # E6700010
    "usb-phy-cr": "stand-in",        # E6700004
    "spi0-apply": "harness-managed",  # plan P.1 trigger (QMP qom-set while paused), not an option
}
# Owner decision 2026-12-13: the frontier options are default-on as well (stand-ins included); each is dropped
# (inert) by a6700_defon_resolve when its prerequisite is absent and it was not set explicitly.
AP_FRONTIER_ON = {
    "pciedma-dw": "pciedma_dw", "pcie-mem-cp-map": "pcie_mem_cp_map",    # plan AA (DEFON2 bits 51, 52)
    "cp-stub": "cp_stub", "cp-peer": "cp_peer", "display-scanout": "display_scanout",
    "pcie-rtsta-w1c": "pcie_rtsta_w1c", "pcie-link-gen3": "pcie_link_gen3", "cp-opt-reply": "cp_opt_reply",
    "cp-capid-reply": "cp_capid_reply", "cp-capidtbl-reply": "cp_capidtbl_reply", "cp-seq-reply": "cp_seq_reply",
    "cp-dmm-reply": "cp_dmm_reply", "cp-osd-reply": "cp_osd_reply", "cp-icdt-reply": "cp_icdt_reply",
    "cp-adf-016a-reply": "cp_adf016a_reply", "cp-dmatx": "cp_dmatx", "cp-adf-async": "cp_adf_async",
    "cp-img-set-ack": "cp_img_set_ack", "cp-adf-status-reply": "cp_adf_status_reply", "cp-adf-st5": "cp_adf_st5",
    "cp-adf-st6": "cp_adf_st6", "cp-adf-st7": "cp_adf_st7", "cp-adf-svc909c": "cp_adf_svc909c",
    "cp-adf-svc909a": "cp_adf_svc909a", "cp-adf-svc9284": "cp_adf_svc9284", "cp-adf-svc9004": "cp_adf_svc9004",
    "cp-adf-img401c": "cp_adf_img401c", "cp-adf-img404e": "cp_adf_img404e", "cp-adf-img4043": "cp_adf_img4043",
    "cp-adf-img4070": "cp_adf_img4070", "cp-adf-img4028": "cp_adf_img4028", "cp-adf-img409c": "cp_adf_img409c",
    "cp-adf-svc9004-4037": "cp_adf_svc9004_4037", "cp-adf-img4022": "cp_adf_img4022",
    "cp-adf-img4023": "cp_adf_img4023", "cp-adf-img4084": "cp_adf_img4084", "cp-adf-img40fb": "cp_adf_img40fb",
    "cp-adf-svc909a-0127": "cp_adf_svc909a_0127", "cp-adf-svc0330": "cp_adf_svc0330",
    "cp-vdf-timecode": "cp_vdf_timecode",
    # 2026-12-13 backlog session: DEFON2-tracked default-on models (bit in the 38..42 group)
    "gpio-absent-fault": "gpio_absent_fault",        # AP-03, drops with gpio-model=off
    "pcie-iatu-unrolled": "pcie_iatu_unrolled",     # AP-01, drops with pcie-ep=off
    "pcie-rc-caps-live": "pcie_rc_caps_live",       # AP-07, drops with pcie-ep=off
    "pcie-ep-caps-live": "pcie_ep_caps_live",       # AP-08, drops with pcie-ep=off
    "gpio-seed-live": "gpio_seed_live",             # AP-13, drops with gpio-model=off
    "pcie-phy-sram-ready": "pcie_phy_sram_ready",   # plan E stand-in: PHY +0x200AC SRAM init, drops with pcie-ep=off
    "pcie-ob-aperture": "pcie_ob_aperture",         # plan I: outbound window 0xD8000000, drops with pcie-ep or pcie-iatu-unrolled off
    "gpio-rom-reset": "gpio_rom_reset",             # plan N: ROM-path GPIO reset and pad levels, drops with gpio-seed-live off
    "spi0-boundary-apply": "spi0_boundary_apply",   # plan P.1: paused-time SPI0 link, drops without spi0-link or timebase-quantum-ns
    "pcie-prsnt-net": "pcie_prsnt_net",             # plan Q.1 (net contract R.1): CP PRSNT net on P17.7, drops without spi0-boundary-apply or gpio-model
    "pcie-mem-link": "pcie_mem_link",               # plan Q.3: AP -> CP MEM link, drops without spi0-boundary-apply or pcie-ob-aperture
    "sio-boundary-apply": "sio_boundary_apply",     # plan U.1: stamped AP<->Darwin SIO link, drops without darwin-link or timebase-quantum-ns
    "sio-xfer-time": "sio_xfer_time",               # plan Y.1: AP SIO BUSY for the frame time, drops without darwin-link or sio-boundary-apply
    "ap-ccg-hpi": "ap_ccg_hpi",                     # plan AE: CCG HPI target at i2c0 0x08, drops without i2c-designware
    "sd-card-detect": "sd_card_detect",             # E9453: SCU media word follows the slot, drops without sd-slot
}
CP_FRONTIER_ON = {"cp-sio-window": "cp_sio_window", "cp-sio-xfer": "cp_sio_xfer",
                  "cp-sio-peer-bonobo": "cp_sio_peer_bonobo"}
# scanout-console was already default on before E9605 (a viewer option of display-scanout, which is off)
AP_UNCHANGED_ON = {"scanout-console"}
CP_OPT_IN = {
    "cp-loader": "alternative", "cp-loader-exec": "alternative", "mmio-stop": "alternative",
    "mmio-trace": "debug", "adam-stub": "alternative",
    "cp-idt-sa": "stand-in",        # E9870 IDT SA null-SA job completion (fabricates a completion, unconfirmed IRQ)
    "cp-ospi-flash": "input-bound", "cp-pc-sample": "debug", "cp-link-snap": "harness-managed", "standin-wake-rewind": "stand-in",
    "cp-ospi-nor": "alternative",   # E6700002 NOR boot mode for the mask ROM (needs cp-ospi-flash, excludes adam-stub)
    "cp-spi0-slave": "alternative",  # E6700003 boot-mode alternative: slave-capable SPI0 (needs cp-loader-exec)
    "spi0-apply": "harness-managed",  # plan P.1 trigger (QMP qom-set while paused), not an option
}
# properties registered with the add_bool helper of a macro or through a non-bool type are out of scope
AP_MODEL_DEFAULT_OFF_MUST_STAY = {"cp-front-key", "ap-send-trace",
                                  "cp-link-snap", "dwc3-gadget"}


def _registered_bools(src: str) -> set:
    return set(re.findall(r'object_class_property_add_bool\(oc,\s*"([^"]+)"', src))


def _init_body(src: str, name: str) -> str:
    start = src.index(f"static void {name}(Object *obj)")
    return src[start:src.index("\n}\n", start)]


class ClassificationTests(unittest.TestCase):
    def test_every_ap_bool_property_is_classified(self):
        known = AP_HW_ON | set(AP_HW_ON_FILE_SCOPE) | set(AP_OPT_IN) | AP_UNCHANGED_ON | set(AP_FRONTIER_ON)
        self.assertEqual(sorted(_registered_bools(AP) - known), [], "unclassified AP property")
        self.assertEqual(sorted(known - _registered_bools(AP)), [], "classified but not registered")

    def test_every_cp_bool_property_is_classified(self):
        known = set(CP_HW_ON) | set(CP_OPT_IN) | set(CP_HW_ON_FILE_SCOPE) | set(CP_FRONTIER_ON)
        cp_props = _registered_bools(CP)
        # CP_GAP_PROP and the timebase/runctl helpers register through macros or other files
        cp_props |= set(re.findall(r'object_class_property_add_bool\(oc, "([^"]+)", cp_get_gap', CP))
        macro_props = {"runctl", "uart-tap"}
        unclassified = {p for p in cp_props - known if not p.startswith(("runctl", "timebase", "uart"))}
        self.assertEqual(sorted(unclassified - macro_props), [], "unclassified CP property")

    def test_hardware_models_default_on_in_ap(self):
        body = _init_body(AP, "sony_a6700_instance_init")
        for prop in sorted(AP_HW_ON):
            field = prop.replace("-", "_")
            with self.subTest(prop):
                self.assertRegex(body, rf"s->{field} = true;")
        for prop, declaration in AP_HW_ON_FILE_SCOPE.items():
            with self.subTest(prop):
                self.assertIn(declaration, AP)

    def test_stand_ins_probes_and_debug_stay_off_in_ap(self):
        body = _init_body(AP, "sony_a6700_instance_init")
        for prop in sorted(AP_OPT_IN):
            field = prop.replace("-", "_")
            with self.subTest(prop):
                self.assertNotRegex(body, rf"s->{field} = true;")
        for prop in AP_MODEL_DEFAULT_OFF_MUST_STAY:
            self.assertIn(prop, AP_OPT_IN)

    def test_frontier_options_default_on_and_resolvable_in_ap(self):
        body = _init_body(AP, "sony_a6700_instance_init")
        resolve = AP[AP.index("static void a6700_defon_resolve("):AP.index("#undef A6700_DEFON_DROP")]
        for prop, field in sorted(AP_FRONTIER_ON.items()):
            with self.subTest(prop):
                self.assertRegex(body, rf"s->{field} = true;")
                self.assertIn(f', {field}, A6700_DEFON2_', resolve)
                self.assertIn(f'"{prop}");', resolve)
        self.assertEqual(AP.count("defon2_explicit |= A6700_DEFON2_"), len(AP_FRONTIER_ON))
        self.assertIn("#define A6700_CP_PEER_STAGE_DEFAULT 3", AP)

    def test_frontier_options_default_on_in_cp(self):
        body = _init_body(CP, "sony_a6700_cp_instance_init")
        for prop, field in sorted(CP_FRONTIER_ON.items()):
            with self.subTest(prop):
                self.assertRegex(body, rf"\)->{field} = true;")
        self.assertIn('CP_DEFON2_DROP(!s->cp_sio_window, cp_sio_xfer', CP)
        self.assertIn('CP_DEFON2_DROP(!s->cp_sio_xfer, cp_sio_peer_bonobo', CP)

    def test_hardware_models_default_on_in_cp(self):
        body = _init_body(CP, "sony_a6700_cp_instance_init")
        for prop, field in sorted(CP_HW_ON.items()):
            with self.subTest(prop):
                self.assertRegex(body, rf"\)->{field} = true;")
        for prop, init in sorted(CP_HW_ON_FILE_SCOPE.items()):
            with self.subTest(prop):
                self.assertIn(init, CP)
        self.assertIn('->cp_gpe = g_strdup("sync");', body)
        self.assertIn("->aif_family = 9;", body)
        self.assertIn("->tdlaif_ports = 3;", body)
        self.assertIn("->camtdl_ports = 5;", body)

    def test_cp_opt_ins_stay_off(self):
        body = _init_body(CP, "sony_a6700_cp_instance_init")
        fields = {"cp-loader": "loader", "cp-loader-exec": "loader_exec", "mmio-trace": "mmio_trace",
                  "cp-ospi-flash": "ospi_flash", "cp-pc-sample": "pc_sample"}
        for prop, field in fields.items():
            with self.subTest(prop):
                self.assertNotRegex(body, rf"\)->{field} = true;")
        self.assertIn("->mmio_stop = true;", body)       # the fail-closed guard is untouched
        self.assertNotRegex(body, r"\)->(adam_stub|pcie_ep|rdcl0_groups) = (true|[1-9])")


class DependencyTests(unittest.TestCase):
    def test_defaulted_options_with_absent_prerequisites_stay_inert(self):
        self.assertIn("static void a6700_defon_resolve(", AP)
        self.assertIn("static void cp_defon_resolve(", CP)
        # resolve runs before the first existing prerequisite check of each machine
        self.assertLess(AP.index("    a6700_defon_resolve(ms);"),
                        AP.index('error_report("cp-peer requires cp-stub=on'))
        self.assertIn("cp_defon_resolve(SONY_A6700_CP_MACHINE(machine));", CP)
        for bit in ("A6700_DEFON_PCIEDMA", "A6700_DEFON_ICDT_DMA", "A6700_DEFON_SERVE_PULL_SPLIT",
                    "A6700_DEFON_GPE_DRAW_SPC"):
            self.assertIn(f"defon_explicit |= {bit};", AP)
        for bit in ("CP_DEFON_VPH_SYNC", "CP_DEFON_PEER_PULL", "CP_DEFON_DRAM_WRITE"):
            self.assertIn(f"defon_explicit |= {bit};", CP)

    def test_explicit_on_without_prerequisite_still_errors(self):
        for msg in ("cp-link-bell-latch requires cp-link", "cp-link-icdt-dma requires cp-link and pciedma=on",
                    "pciedma requires pcie-ep=on", "cp-link-serve-pull=on requires cp-link with pcie-ep=on",
                    "pciedma-strict=on requires pciedma-irq-mask=on"):
            self.assertIn(msg, AP)
        for msg in ("cp-vph-sync needs cp-vph-window=on", "cp-link-peer-pull=on needs cp-link",
                    "cp-link-dram-write=on needs cp-link"):
            self.assertIn(msg, CP)

    def test_resolve_only_drops_non_explicit_options(self):
        for macro_src, cond in ((AP, "!(ms->defon_explicit & (bit))"), (CP, "!(s->defon_explicit & (bit))")):
            self.assertIn(cond, macro_src)


class RecordedRebindTests(unittest.TestCase):
    OLD = "a" * 64
    NEW = "b" * 64

    def _rec_cur(self, rec_opts, cur_opts, rec_cp=(), cur_cp=()):
        q = 1000
        rec = cs.pair_identity(qemu_sha256=self.OLD, quantum_ns=q,
                               ap_runner=["--machine-opts", ",".join(rec_opts)], cp_runner=list(rec_cp),
                               ap_identity={"q": self.OLD})
        cur = cs.pair_identity(qemu_sha256=self.NEW, quantum_ns=q,
                               ap_runner=["--machine-opts", ",".join(cur_opts)], cp_runner=list(cur_cp),
                               ap_identity={"q": self.NEW})
        return rec, cur

    def _diff(self, env, rec, cur):
        with mock.patch.dict(os.environ, env, clear=False):
            return cs.identity_diff(rec, cur)

    def test_dropped_defaulted_tokens_are_waived_only_when_recorded(self):
        rec, cur = self._rec_cur(["a=on", "x=on", "y=on"], ["a=on"], ["--k", "--m", "--n"], ["--k"])
        env = {"A6700_REBIND_QEMU": self.OLD, "A6700_REBIND_CP_ARGS": "",
               "A6700_REBIND_DROPPED_OPTS": "x=on,y=on", "A6700_REBIND_DROPPED_CP_ARGS": "--m --n"}
        self.assertEqual(self._diff(env, rec, cur), [])
        # nothing declared, no rebind, a token the rung never recorded, or a changed quantum: refused
        self.assertTrue(self._diff(dict(env, A6700_REBIND_DROPPED_OPTS=""), rec, cur))
        self.assertTrue(self._diff(dict(env, A6700_REBIND_DROPPED_CP_ARGS=""), rec, cur))
        self.assertTrue(self._diff(dict(env, A6700_REBIND_QEMU=""), rec, cur))
        self.assertTrue(self._diff(dict(env, A6700_REBIND_DROPPED_OPTS="z=on"), rec, cur))
        self.assertTrue(self._diff(env, rec, dict(cur, quantum_ns=2000)))

    def test_snapshot_identity_waives_recorded_only_machine_opts(self):
        base = {"machine": "sony-a6700", "icount": "x", "rtc": "r", "backing": {}, "inputs": {},
                "generated": {}}
        rec = dict(base, machine_opts=["a=on", "x=on"], qemu={"sha256": self.OLD})
        cur = dict(base, machine_opts=["a=on"], qemu={"sha256": self.NEW})
        env = {"A6700_REBIND_QEMU": self.OLD, "A6700_REBIND_DROPPED_OPTS": "x=on",
               "A6700_REBIND_AP_OPTS": ""}
        with mock.patch.dict(os.environ, env, clear=False):
            self.assertEqual(snaps.compare_identity(rec, cur), [])
        with mock.patch.dict(os.environ, dict(env, A6700_REBIND_DROPPED_OPTS=""), clear=False):
            self.assertTrue(snaps.compare_identity(rec, cur))


class DarwinBoardTests(unittest.TestCase):
    """plan T.1: board-power-on is a hardware model of the Darwin machine, default on (=off is the control)."""

    def test_board_power_on_is_registered_and_default_on(self):
        src = (emulator_dir("qemu-a6700") / "hw/arm/sony-a6700-darwin.c").read_text(encoding="utf-8")
        self.assertIn('object_class_property_add_bool(oc, "board-power-on"', src)
        self.assertIn("static bool dw_board_power_on = true;", src)
        self.assertIn('"board-power-on",\n                                          "[model] ', src)

    def test_mfs_and_exti_models_are_registered_and_default_on(self):
        # plan X.1 / X.2: the MFS5 CSIO slave and the EXTI routing are hardware models, default on (=off control)
        src = (emulator_dir("qemu-a6700") / "hw/arm/sony-a6700-darwin.c").read_text(encoding="utf-8")
        self.assertIn('object_class_property_add_bool(oc, "darwin-mfs-fm3"', src)
        self.assertIn("static bool dw_mfs_fm3 = true;", src)
        self.assertIn('"darwin-mfs-fm3",\n                                          "[model] ', src)
        self.assertIn('object_class_property_add_bool(oc, "darwin-exti-fm3"', src)
        self.assertIn("static bool dw_batsim_on = true;", src)              # darwin-battery-sim, stand-in
        self.assertIn("static bool dw_exti_fm3 = true;", src)
        self.assertIn('"darwin-exti-fm3",\n                                          "[model] ', src)

    def test_base_timer_model_is_registered_and_default_on(self):
        # plan AQ: the Base Timer block 0x40025000 is a hardware model of the Darwin machine, default on (=off: stored only)
        src = (emulator_dir("qemu-a6700") / "hw/arm/sony-a6700-darwin.c").read_text(encoding="utf-8")
        self.assertIn('object_class_property_add_bool(oc, "base-timer"', src)
        self.assertIn("static bool dw_base_timer = true;", src)
        self.assertIn('"base-timer",\n                                          "[model] ', src)

    def test_board_pin_is_a_harness_input_and_not_defaulted(self):
        # plan X.2.3: a runtime pad level set by the runner, not a model default
        src = (emulator_dir("qemu-a6700") / "hw/arm/sony-a6700-darwin.c").read_text(encoding="utf-8")
        self.assertIn('object_class_property_add_str(oc, "board-pin"', src)
        self.assertIn('"board-pin",\n                                          "[harness] ', src)


if __name__ == "__main__":
    unittest.main()
