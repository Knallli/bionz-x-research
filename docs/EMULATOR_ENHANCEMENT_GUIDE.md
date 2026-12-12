# Sony ILCE-6400 Emulator Enhancement Guide and Workflow

Start with the knowledge map, existing captures and firmware evidence. The physical capture
sequence in section 3 is historical. Service-mode entry and persistent changes require explicit
scope under [AGENTS.MD](../AGENTS.MD#2-standing-authorizations-and-hardware-safety-boundaries).

---

## 1. Workflow Architecture (Flowchart)

```mermaid
flowchart TD
    A["Emulator executes original firmware (im.elf)"] --> B{"Emulator stops at unknown function / syscall / ioctl"}
    
    B --> C["1. Check existing capture<br/>(research/reports/a6400_hw_dump.txt & docs/evidence/)"]
    
    C --> D{"Does the data already exist in telemetry?"}
    
    D -- "YES" --> E["Directly implement the exact contract in src/a6400/"]
    
    D -- "NO" --> F["Record the missing observation and check the authorized scope"]
    F -- "Evidence available" --> E
    
    E --> N["3. Write regression test (tests/test_...)"]
    N --> O["Verify test suite (python -m unittest discover tests)"]
    O --> P["Emulator execution advances to the next boundary!"]
    P --> A
```

---

## 2. Phase 1: Checking Existing Captures (Ground Truth Baseline)

Before running a new capture on the camera, always check already-extracted data first. The file `research/reports/a6400_hw_dump.txt` contains **88,415 bytes (1,562 lines)** of clean data extracted directly from a physical Sony ILCE-6400:

### Available data in the existing dump:
1. **Device registry (`/proc/devices` and `/dev`):**
   * Shows exact **major and minor** numbers for all Sony proprietary drivers:
     * `/dev/dmpgles2`: Character major **248**, minor **29** (Sugilite GPU)
     * `/dev/hdmi`: Character major **248**, minor **25** (HDMI controller)
     * `/dev/hdmi_external_tx`: Character major **248**, minor **26**
     * `/dev/hdmi_input`: Character major **248**, minor **30**
     * `/dev/gpio`: Character major **240**, minor **0** (GPIO bus)
     * `/dev/stream`: Character major **249**, minor **7** (VRAM / OSD buffers)
     * `/dev/mmca1`: Block major **250**, minor **11** (SD card)
     * `/dev/usb/otgcore`: Character major **242**, minor **2**
     * `/dev/usb/event`: Character major **242**, minor **0**
2. **Physical memory layout (`/proc/iomem` and `/proc/cmdline`):**
   * Exact architecture: Quad-Core Cortex-A5 (CXD90045) with **1.25 GB physical RAM**:
     * Bank 0: `0x00000000 - 0x3fffffff` (1 GB)
     * Bank 1: `0x80000000 - 0x8fffffff` (256 MB)
   * Reserved uncached CMA ranges:
     * `0x14000000` (704 MB CMA)
     * `0x80e00000` (242 MB CMA)
3. **Loaded kernel modules (`/proc/modules` / `lsmod`):**
   * Complete list of active modules: `devno`, `mmc_drv`, `mcmn_drv`, `usbg_buspower`, `usb_darwin`, `hdmi`, etc.
4. **Main process address space (`/proc/149/maps` for `im.elf`):**
   * Exact location of all shared libraries in memory (`libObj.so` at VA `0x05d18000`).
   * Primary Sugilite VRAM stream at VA `0x08a5f000 - 0x0aa5f000` (physical PA `0x202e0000`, exactly 32 MiB).
   * OSD buffers at PA `0x23a80000` and `0x23b16000` (RGBA4444 format).
5. **Kernel dmesg log:**
   * Complete hardware bring-up sequence, clock initialization, sensors, and buses.

---

## 3. Historical capture procedure

The following example changes USB mode and preload settings. It is outside routine
read-only work. See the [current workflow](LIVE_CAMERA_EMULATOR_WORKFLOW.md).

### Step 2.1: Preparing the diagnostic probe
Create a targeted script under `tools/` (or a temporary C program compiled using `tools/build.sh` into an ARM binary).

*Example template for an `autoexec.sh` probe:*
```sh
#!/bin/sh
export PATH=/usr/bin:/bin:/sbin:/usr/sbin:/tmp

OUT="/tmp/diag_result.txt"
echo "=== TARGETED DIAGNOSTIC CAPTURE ===" > "$OUT"

# 1. Example: Reading specific ioctl or sysfs parameters
# cat /sys/class/... >> "$OUT" 2>&1

# 2. Example: Reading thread or process state
# cat /proc/$(pidof im.elf)/status >> "$OUT" 2>&1

# 3. Example: Executing a targeted ARM test binary
# /tmp/my_probe >> "$OUT" 2>&1

sync
rm -f /tmp/autoexec.lock
```

### Step 2.2: Deploying the probe to the camera over USB
Run the deployment script via the `Sony-PMCA-RE` Senser protocol:
```powershell
python tools/deploy_autoexec.py
```
* **What happens:** The script automatically detects the camera in Mass Storage mode, sends the Sony Vendor command to switch to Senser mode, writes the probe into flash memory (`/tmp/autoexec.sh`), sets `/etc/ld.so.preload` to `/tmp/autoexec_hook.so`, and removes the lock file.

### Step 2.3: Execution on the camera (5 seconds)
1. Unplug the USB cable or power off the camera.
2. Power on the camera for 5 seconds.
3. During Linux boot, `autoexec_hook.so` intercepts initialization and runs `autoexec.sh` in the background.
4. Results are written immediately to `/tmp/diag_result.txt` (or a binary dump).
5. Power off the camera and reconnect it via USB cable to the PC in Mass Storage mode.

### Step 2.4: Fast retrieval of results to the PC
Run the patched fast reader to pull the file without stalling:
```powershell
python tools/fast_read_dump.py
```
* **Result:** The file is saved immediately to the host PC in the `reports/` directory.

### Step 2.5: Restoring the camera to a clean state (Safety Standard)
After the data has been retrieved, restore the camera's flash memory to a clean standby state:
```powershell
python tools/restore_clean_camera.py
```
* Temporary binary modules, dumps, and logs are deleted, and `autoexec.sh` is reset to a neutral state.

---

## 4. Phase 3: Implementation and Verification in the Emulator

Once we have authentic data from physical hardware, we move to the emulator code:

### 4.1. Where to implement the contract
* **New virtual device / character driver:**
  * Add under `src/a6400/execution/` (e.g., `guest_hdmi.py`, `guest_gpio.py`, `guest_stream.py`).
  * Wire registration in `GuestKernel` with the exact `major` and `minor` numbers from `/proc/devices`.
* **System call / ioctl:**
  * Implement inside the corresponding `ioctl` handler in the driver.
  * Use exact binary structures (`ctypes` or `struct.unpack`) according to the ARM EABI standard.
* **Memory maps and VRAM:**
  * Configure exact physical and virtual addresses in `GuestMemory` and `GuestStream`.

### 4.2. Integrity rule (Zero Guesswork)
* **Forbidden:** Inventing behavior, guessing return codes, or inserting generic "dummy" responses unless confirmed by telemetry or firmware disassembly.
* **Mandatory:** Back every decision with a reference to a line in `research/reports/a6400_hw_dump.txt` or a corresponding Evidence document.

### 4.3. Testing and verification
Every new contract must have a corresponding unit test in `tests/`.

Run the full test suite:
```powershell
python -m unittest discover tests
```
* All 506+ tests must pass without errors (`OK`).

### 4.4. Documenting progress
1. Create a new record in `docs/evidence/` (e.g., `0075-...md`) describing:
   * What the obstacle / unknown function was.
   * How the data was read from real hardware.
   * What was implemented in the emulator.
   * To what instruction count emulator execution advanced.
2. Update `AGENTS.md` with the latest milestone.

---

## 5. Completed example — `/dev/hdmi`

[E0075](evidence/0075-hdmi-contract-and-pipe-subsystem-boundary.md) records the move from 85,766,715 instructions at the HDMI open
to 86,810,403 at the `pipe` boundary with `--hdmi-device driver-bound`.
`src/a6400/execution/guest_hdmi.py` models device 248:25.
`tests/test_guest_hdmi.py` covers open, close, status, controls and error paths.
