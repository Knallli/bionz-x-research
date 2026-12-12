# E2921 - Cross-check video and still aspect IDs against encoder geometry

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M9R.

The same numeric ID 1 denotes a 3-to-2 ratio in the still monitor lookup and 16-to-9 in both video monitor lookups. Video IDs 0 and 3 correspond to 4-to-3 and 15-to-9. Neither video lookup returned a numeric 3-to-2 pair. The codec aspect helper at 0x87f5d8 produced 2 for ID 0, 3 for ID 1 and zero for all other tested inputs. Reusing the still ID in the video path would therefore select the video mapping for 16-to-9.

The resolution monitor exposes thirteen dimension pairs. GetPictureSize at 0x87f6ac matches ten and rejects three despite their monitor entries. Those are ID 4 (4096 by 2160), ID 10 (720 by 512) and ID 11 (720 by 608). In all three cases the size outputs retained their initial values. The 720 by 480 grid at ID 5 alone does not establish display aspect.

The table lookups use four-byte pointer entries with literals at entry +20 and fallback at +24. CnvVideoAspect uses a separate branch chain with literal words beginning at 0x876dc8. Its special selector 255 has a distinct branch. The replay compares pointers and extracts numeric tuples locally without publishing firmware strings.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZNK10MprMonCtrl13CnvResolutionEN3MPR11VResolutionE` | 0x00875448 | 28 |
| `_ZNK10MprMonCtrl14CnvAspectRatioEN3MPR7VAspectE` | 0x00875464 | 28 |
| `_ZNK10MprMonCtrl14CnvVideoAspectEN3MPR7VAspectE` | 0x00876d94 | 76 |
| `_ZNK10MprMonCtrl14CnvStillAspectEN3MPR7SAspectE` | 0x00875480 | 28 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 875448 875464 876d94 875480`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The four monitor exports ran from entry through return with zero stubbed calls on 259 selectors each. The same run exercised the original encoder helpers with logging disabled. These observations identify the two enum namespaces. Sensor readout, pixel aspect and the final MP4 display transform remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2921.py` and run `python artifacts/analysis/e2921.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
import re
def call(entry, first, second, third=0):
    for reg,value in [(UC_ARM_REG_R0,first),(UC_ARM_REG_R1,second),(UC_ARM_REG_R2,third),
                      (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(entry|1,done,count=1000)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    return u.reg_read(UC_ARM_REG_R0)

def numbers(pointer):
    local = bytes(u.mem_read(pointer,64)).split(bytes(1),1)[0]
    return tuple(map(int,re.findall(rb"[0-9]+",local)))

dimensions = [(1280,720),(1440,1080),(1920,1080),(3840,2160),(4096,2160),
              (720,480),(720,576),(640,480),(800,480),(640,360),(720,512),
              (720,608),(480,270)]
video = {0:(4,3),1:(16,9),3:(15,9)}
still = {1:(3,2),2:(16,9),3:(1,1)}
for index in [*range(256),256,0x80000000,0xffffffff]:
    for entry,count in [(0x875448,13),(0x875464,4),(0x875480,4)]:
        expected = word(word(entry+20)+index*4) if index<count else word(entry+24)
        assert call(entry,0,index)==expected
    selector = {0:0,1:5,2:1,3:2,255:3}.get(index,4)
    aspect = call(0x876d94,0,index)
    assert aspect==word(0x876dc8+selector*4)
    assert numbers(aspect)==video.get(index,())
    assert numbers(call(0x875464,0,index))==video.get(index,())
    assert numbers(call(0x875480,0,index))==still.get(index,())
    if index<13:
        pair = numbers(call(0x875448,0,index))
        assert pair==dimensions[index]
        u.mem_write(output,b"X"*4)
        valid = call(0x87f6ac,index,output,output+2)
        assert valid==int(index not in (4,10,11))
        if valid:
            assert unpack("<HH",u.mem_read(output,4))==pair
        else:
            assert bytes(u.mem_read(output,4))==b"XXXX"
    assert call(0x87f5d8,index,output)==1
    assert u.mem_read(output,1)[0]=={0:2,1:3}.get(index,0)
print("259 selectors and 13 resolution comparisons passed")
```
