# E2926 - Distinguish MXF frame rate selectors and recording mode outputs

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2E.

MXF FrameRate selector 71 and Fps selector 8 both produce FramePerSec code 1 with a cleared flag. FrameRate selector 8 instead gives code 0. Only selectors 2 and 3 set the FrameRate flag, versus 1 and 2 for Fps.

Both read r1 by value and write a word through r2 plus a byte through r3. The FrameRate comparison at 0x8b74c0 singles out 0x47. Fps subtracts 1 and checks the unsigned result against 7. Recording mode writes a word at r2+0 and clears the byte at +4. Audio codec writes only a word, mapping 0 and 1 to 17 and 18 with fallback 254.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN21mxfIfo_CommonSequence19CnvFrameRateMBtoMPRE17MBP_SCFRAMERATE_tPN8PubCodec11FramePerSecEPb` | 0x008b7498 | 152 |
| `_ZN21mxfIfo_CommonSequence13CnvFpsMBtoMPRE38MBP_CFINRTVIDEOFRAME_FORMAT_FPS_TYPE_tPN8PubCodec11FramePerSecEPb` | 0x008b7d70 | 136 |
| `_ZN21mxfIfo_CommonSequence17CnvRecModeMBtoMPRE18MBP_SCRECORDMODE_tPN7pub_Ifo17RecordingModeInfoE` | 0x008b8080 | 96 |
| `_ZN21mxfIfo_CommonSequence20CnvAudioCodecMBtoMPRE17MBP_SCAUDIOTYPE_tPN8PubCodec10AudioCodecE` | 0x008b7920 | 60 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8b7498 8b7d70 8b8080 8b7920`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Two passes of 1,036 complete calls each used the original logger with its enable byte cleared and no stubbed calls. The same numeric selector can describe different timing metadata depending on its source. Physical rates, MP4 timescales and supported capture geometries remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2926.py` and run `python artifacts/analysis/e2926.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

from unicorn.arm_const import UC_ARM_REG_R3
def convert(entry,selector):
    u.mem_write(output-1,b"X"*12)
    for reg,value in [(UC_ARM_REG_R0,base+100),(UC_ARM_REG_R1,selector),(UC_ARM_REG_R2,output),
                      (UC_ARM_REG_R3,output+8),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(entry|1,done,count=3000)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    assert u.mem_read(output-1,1)==b"X" and u.mem_read(output+5,3)==b"XXX" and u.mem_read(output+9,2)==b"XX"
    return word(output),u.mem_read(output+4,1)[0],u.mem_read(output+8,1)[0]
sc = {2:(5,1),3:(4,1),4:(5,0),5:(4,0),6:(3,0),7:(2,0),8:(0,0),71:(1,0)}
fps = {1:(4,1),2:(5,1),3:(0,0),4:(5,0),5:(2,0),6:(3,0),7:(4,0),8:(1,0)}
for i in [*range(256),256,0x80000000,0xffffffff]:
    for entry,table in [(0x8b7498,sc),(0x8b7d70,fps)]:
        code,flag=table.get(i,(255,0))
        assert convert(entry,i)==(code,88,flag)
    assert convert(0x8b8080,i)==({1:0,2:3,3:1,4:2}.get(i,5),0,88)
    assert convert(0x8b7920,i)==({0:17,1:18}.get(i,254),88,88)
print("1036 metadata conversions passed")
```
