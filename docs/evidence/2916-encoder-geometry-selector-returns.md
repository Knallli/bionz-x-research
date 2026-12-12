# E2916 - Verify encoder geometry and selector returns through diagnostics

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2D.

MprLibCore::GetPictureSize returns zero and preserves both output halfwords for resolution IDs 4, 10, 11 and unsigned values above 12. Of the ten successful sizes, only ID 5 (720 by 480) has a 3:2 stored pixel grid. ID 3 gives 3840 by 2160. GetPictureAspectForCodecDrv returns one and maps aspect inputs 0, 1, 3 and 5 to bytes 2, 3, 0 and 0 respectively. The last two IDs are indistinguishable at this output.

GetPictureTypeForCodecDrv maps scan inputs 0 through 3 to 0, 1, 3 and 2 and returns one. Larger unsigned inputs write a zero byte and return zero. GetPictureQualityForCodecDrv returns one even for IDs above 14, writing 0xff. Thus the size and scan failures differ in whether they modify output. The replay checks the full successful lookup tables below and all neighboring sentinel bytes.

This extends E2882 through the scan diagnostics and checks the size table from E9570 through the common error block at 0x87f732. Both diagnostics read the same logger pointer via literals at 0x87f640 and 0x87f754.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN10MprLibCore14GetPictureSizeEN3MPR11VResolutionEPtS2_` | 0x0087f6ac | 180 |
| `_ZN10MprLibCore27GetPictureAspectForCodecDrvEN3MPR7VAspectEPh` | 0x0087f5d8 | 28 |
| `_ZN10MprLibCore25GetPictureTypeForCodecDrvEN3MPR8ScanModeEPh` | 0x0087f5f4 | 88 |
| `_ZN10MprLibCore28GetPictureQualityForCodecDrvEN3MPR8VQualityEPh` | 0x0087f64c | 96 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 87f6ac 87f5d8 87f5f4 87f64c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

```python
from pathlib import Path
import sys, sqlite3
from elftools.elf.elffile import ELFFile
from capstone import Cs,CS_ARCH_ARM,CS_MODE_THUMB
from hashlib import sha256
db=sqlite3.connect('file:artifacts/analysis/libmpr-map/libmpr_map.sqlite?mode=ro',uri=True)
path=next(Path('firmware').rglob('0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so'))
assert sha256(path.read_bytes()).hexdigest()=='40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12'
with path.open('rb') as f:
 e=ELFFile(f)
 for arg in sys.argv[1:]:
  a=int(arg,16)
  sym,n=db.execute('select symbol,size from exports where vaddr=?',(a,)).fetchone()
  print(hex(a),n,sym)
  f.seek(next(e.address_offsets(a)))
  for i in Cs(CS_ARCH_ARM,CS_MODE_THUMB).disasm(f.read(n),a): print(hex(i.address),i.mnemonic,i.op_str)
```

All 1,040 original-code calls ran from entry to return with zero stubbed calls. A synthetic logger has its enable byte clear at +8. Inputs span 0 through 255 and four wider values. These isolated calls test the helper contracts under that logging configuration. Pixel aspect, actual sensor readout, propagation from FeaCore and the final MP4 display dimensions remain open. The size table supplies no high-resolution 3:2 pair.

## Original-code replay

Save the script below as `artifacts/analysis/e2916.py` and run `python artifacts/analysis/e2916.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

```python
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack
from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC

u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
def image(suffix, digest, base):
    path = next(Path("firmware").rglob(suffix))
    assert sha256(path.read_bytes()).hexdigest() == digest
    with path.open("rb") as stream:
        for seg in ELFFile(stream).iter_segments():
            if seg["p_type"] == "PT_LOAD":
                addr = base + seg["p_vaddr"]
                start = addr & ~4095
                end = (addr + seg["p_memsz"] + 4095) & ~4095
                u.mem_map(start, end - start)
                u.mem_write(addr, seg.data())

image("nflasha15_unpacked/lib/libmpr.so", "40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12", 0)
from unicorn.arm_const import UC_ARM_REG_R2

base = 0x3000000
u.mem_map(base,0x8000)
logger, output, stack, done = [base+i for i in (0,0x400,0x6000,0x7000)]
def word(address):
    return unpack("<I",u.mem_read(address,4))[0]

assert word(0x87f640) == word(0x87f754)
u.mem_write(word(0x87f640),pack("<I",logger))
u.mem_write(logger+8,bytes(1))
sizes = {
    0:(1280,720), 1:(1440,1080), 2:(1920,1080), 3:(3840,2160),
    5:(720,480), 6:(720,576), 7:(640,480), 8:(800,480),
    9:(640,360), 12:(480,270),
}
quality = [2,1,0,3,4,5,6,7,8,0x20,0x33,0x32,0x31,0x30,0x34]
scan = [0,1,3,2]
runs = 0

def check(entry, selector, result, data):
    global runs
    initial = bytes(range(0xa0,0xb0))
    expected = bytearray(initial)
    if isinstance(data,tuple):
        expected[4:6] = pack("<H",data[0])
        expected[8:10] = pack("<H",data[1])
    elif data is not None:
        expected[4] = data
    u.mem_write(output,initial)
    for reg,value in [(UC_ARM_REG_R0,selector),(UC_ARM_REG_R1,output+4),
                      (UC_ARM_REG_R2,output+8),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(entry|1,done,count=1000)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    assert u.reg_read(UC_ARM_REG_R0)==result, (entry,selector)
    assert bytes(u.mem_read(output,16))==expected, (entry,selector)
    runs += 1

for value in [*range(256),256,0x10000,0x80000000,0xffffffff]:
    check(0x87f6ac,value,int(value in sizes),sizes.get(value))
    check(0x87f5d8,value,1,{0:2,1:3}.get(value,0))
    check(0x87f5f4,value,int(value<4),scan[value] if value<4 else 0)
    check(0x87f64c,value,1,quality[value] if value<15 else 0xff)
print(runs,"codec selector cases passed")
```
