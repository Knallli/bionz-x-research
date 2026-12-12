# E2924 - Verify MXF image dimensions and clip format conversions

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2E.

MXF resolution IDs 14, 15 and 16 produce 4096x2160, 3840x2160 and 2048x1080. Outside IDs 2 through 16 the converter writes zero dimensions. The separate clip format IDs 13 and 14 share content code 0x20000 and codec 14 but yield depth codes 1 and 2.

Each routine takes the selector in r1 and destination in r2. Resolution stores width at +0 and height at +2 as halfwords. Clip format 5 yields content 0, depth 0 and codec 254. The aspect converter defaults to 10 for unsigned selectors above 8.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN21mxfIfo_CommonSequence20CnvResolutionMBtoMPRE17MBP_SCIMAGESIZE_tPN12CodecTypeDef10ResolutionE` | 0x008b7530 | 240 |
| `_ZN21mxfIfo_CommonSequence21CnvContentTypeMBtoMPRE18MBP_SCCLIPFORMAT_tPN11pub_EntryId11ContentTypeE` | 0x008b7ce8 | 136 |
| `_ZN21mxfIfo_CommonSequence21CnvAspectRatioMBtoMPRE19MBP_SCASPECTRATIO_tPN7pub_Ifo19PropertyAspectRatioE` | 0x008b7888 | 100 |
| `_ZN21mxfIfo_CommonSequence20CnvVideoDepthMBtoMPRE18MBP_SCCLIPFORMAT_tPN8PubCodec13VideoBitDepthE` | 0x008b812c | 72 |
| `_ZN21mxfIfo_CommonSequence20CnvVideoCodecMBtoMPRE18MBP_SCCLIPFORMAT_tPN8PubCodec10VideoCodecE` | 0x008b7e70 | 104 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8b7530 8b7ce8 8b7888 8b812c 8b7e70`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

With the diagnostic flag at logger +8 cleared, all 1,295 original-code calls returned with balanced stacks and intact adjacent guards. No calls were stubbed. These MXF selectors establish neither an MP4 box offset nor a high-resolution 3:2 recording mode.

## Original-code replay

Save the script below as `artifacts/analysis/e2924.py` and run `python artifacts/analysis/e2924.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

u.mem_write(word(0x8ae50c),pack("<I",logger))
u.mem_write(logger+8,bytes(1))
def convert(entry,selector):
    u.mem_write(output-1,b"X"*6)
    for reg,value in [(UC_ARM_REG_R0,base+100),(UC_ARM_REG_R1,selector),(UC_ARM_REG_R2,output),
                      (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(entry|1,done,count=3000)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    assert u.mem_read(output-1,1)==u.mem_read(output+4,1)==b"X"
    return word(output)
sizes = [(0,0),(0,0),(1920,1080),(1440,1080),(1280,720),(720,480),(720,576),(1600,1200),(1280,1024),(1280,768),(1024,768),(640,480),(720,512),(720,608),(4096,2160),(3840,2160),(2048,1080)]
tables = [
 (0x8b7530,[width + (height<<16) for width,height in sizes],0),
 (0x8b7ce8,[4194304,524288,8192,262144,32768,0,16384,1024,4096,4096,2048,65536,65536,131072,131072],0),
 (0x8b7888,[0,3,4,5,6,7,8,1,9],10),
 (0x8b812c,[0,0,0,0,0,0,0,1,1,1,1,1,0,1,2],0),
 (0x8b7e70,[8,5,7,10,5,254,8,9,12,12,6,13,13,14,14],254),
]
for entry,values,fallback in tables:
    for selector in [*range(256),256,0x80000000,0xffffffff]:
        assert convert(entry,selector)==(values[selector] if selector<len(values) else fallback)
print("1295 MXF conversions passed")
```
