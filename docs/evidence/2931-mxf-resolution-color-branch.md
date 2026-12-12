# E2931 - Verify the 3840x2160 color branch and MXF flag widths

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2E.

For MXF clip format 10 the resolution-aware converter keeps content 0x800 and changes color code 1 to 2 only for 3840x2160. The converter without resolution gives code 1. The resolution-aware path also changes format 14 from color 3 to 4 while retaining content 0x20000.

Both overloads take format in r1 and FramePerSec in r2. At 0x8b7620 the content pointer is in r3 and the color pointer at entry SP. At 0x8b76e4 r3 instead holds width in its low half and height in its high half. Entry SP and SP+4 carry the two output pointers. The halfword comparisons at 0x8b7744 and 0x8b7750 test 3840 and 2160. Neither one-pixel near miss, reversed axes, 4096x2160 nor 3840x2560 took the special path.

Format 4 yields color 2 for rate codes 2 and 4 and zero otherwise. Format 1 uses that rule only in the resolution-aware overload. With the same input flag in r1, ProtectInfo writes a word equal to the zero test through r2 while OnOff writes a single byte equal to the nonzero test.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN21mxfIfo_CommonSequence24CnvConentAndColorMBtoMPRE18MBP_SCCLIPFORMAT_tN8PubCodec11FramePerSecEPN11pub_EntryId11ContentTypeEPNS1_11ColorFormatE` | 0x008b7620 | 196 |
| `_ZN21mxfIfo_CommonSequence24CnvConentAndColorMBtoMPRE18MBP_SCCLIPFORMAT_tN8PubCodec11FramePerSecEN12CodecTypeDef10ResolutionEPN11pub_EntryId11ContentTypeEPNS1_11ColorFormatE` | 0x008b76e4 | 244 |
| `_ZN21mxfIfo_CommonSequence21CnvProtectInfoMBtoMPRE12MBP_SCFLAG_tPN7pub_Ifo11ProtectInfoE` | 0x008b78ec | 52 |
| `_ZN21mxfIfo_CommonSequence15CnvOnOffMBtoMPRE12MBP_SCFLAG_tPb` | 0x008b7ed8 | 52 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 8b7620 8b76e4 8b78ec 8b7ed8`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass completed 1,440 format/rate/size cases and 518 flag calls using original code and zero stubs. The logger enable byte was cleared. The 3840x2560 fixture tests a 3:2 input only. Color code meanings, actual encoder acceptance and MP4 sample-entry writes remain unverified.

## Original-code replay

Save the script below as `artifacts/analysis/e2931.py` and run `python artifacts/analysis/e2931.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

from unicorn.arm_const import UC_ARM_REG_R3
def pair(fmt,rate,size=None):
    u.mem_write(output-1,b"X"*14)
    u.mem_write(stack,pack("<I",output+8))
    if size is not None:
        u.mem_write(stack,pack('<II',output,output+8))
    for reg,value in [(UC_ARM_REG_R0,base+100),(UC_ARM_REG_R1,fmt),(UC_ARM_REG_R2,rate),
                      (UC_ARM_REG_R3,output if size is None else size),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(0x8b7621 if size is None else 0x8b76e5,done,count=3000)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    assert u.mem_read(output-1,1)==u.mem_read(output+12,1)==b"X"
    assert u.mem_read(output+4,4)==b"XXXX"
    return word(output),word(output+8)

plain=[(0,1),(0,1),(8192,1),(0,1),(32768,0),(0,1),(16384,2),(1024,1),
       (4096,1),(4096,3),(2048,1),(65536,1),(65536,1),(131072,1),(131072,3)]
extended=plain.copy()
extended[0],extended[1],extended[3],extended[14]=(4194304,2),(524288,0),(262144,1),(131072,4)
sizes=[None,(0,0),(3840,2160),(3839,2160),(3840,2159),(4096,2160),(3840,2560),(2160,3840)]
for fmt in [*range(16),0x80000000,0xffffffff]:
    for rate in [*range(8),255,0xffffffff]:
        for size in sizes:
            table=plain if size is None else extended
            content,color=table[fmt] if fmt<15 else (0,1)
            if fmt==4 or (fmt==1 and size is not None):
                color=2 if rate in (2,4) else 0
            if fmt==10 and size==(3840,2160):
                color=2
            packed=None if size is None else size[0]+(size[1]<<16)
            assert pair(fmt,rate,packed)==(content,color),(fmt,rate,size)
for i in [*range(256),256,0x80000000,0xffffffff]:
    assert convert(0x8b78ec,i)==int(i==0)
    assert convert(0x8b7ed8,i)==0x58585800+int(i!=0)
print("1440 content/color calls and 518 flag calls passed")
```
