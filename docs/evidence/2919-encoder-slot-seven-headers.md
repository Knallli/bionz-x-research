# E2919 - Trace encoder request headers to the slot 7 buffer

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M2D.

The encoder request builder at 0x35aed4 selects 7 in the lookup at 0x715c88. Its table branch lands at 0x715d2c. With the ELF loaded at zero, the literal at 0x715d98 points to 0xce91a0. The lookup reads +0x24, +0x20 and +0x28 in that order. The word at 0xce91c0 becomes both header +0x20 and the returned payload destination. The word at 0xce91c4 goes to header +4.

For the tested single-record calls the header has operation u16 at +2, declared length u32 at +8, codec byte at +0x10, format byte at +0x14 and command 0x210 at +0x1c. Open, start, stop and close use operations 0, 1, 3 and 4 and declared lengths 92, 128, 16 and 0. Close still copies 16 bytes. Open and start retain the dimensions and aspect bytes in the buffer selected by the original lookup.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN10MprLibCore7EncOpenEPN5MprIf12EncOpenParamE` | 0x0087fab0 | 288 |
| `_ZN10MprLibCore8EncStartEPN5MprIf13EncStartParamE` | 0x0087fcf0 | 180 |
| `_ZN10MprLibCore7EncStopEPN5MprIf12EncStopParamE` | 0x0087f35c | 64 |
| `_ZN10MprLibCore8EncCloseEPN5MprIf13EncCloseParamE` | 0x0087f39c | 76 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 87fab0 87fcf0 87f35c 87f39c`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

This extends E2918 with two alternating synthetic table entries at the same slot. Each tuple gives entry, first pause, resume, request call, copy call, operation and copy length. The replay skips 0x253f74 and 0x372b84 and skips the diagnostic sequence from 0x35af1c to 0x35b0d4. It executes the original lookup, header writes, return and updater libc copy. The four exports remain DECOMPILED. Live slot initialization, delivery, receiver behavior and MP4 output remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2919.py` and run `python artifacts/analysis/e2919.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
image("nflasha7_unpacked/lib/libc-2.11.2.so", "bceb5cfb7769b54bf9c9d178b8a5f4579531c0f60e673cbcae872a8c7a3508fb", 0x2000000)
def put(addr, value):
    u.mem_write(addr, pack("<I", value))
from unicorn.arm_const import (
    UC_ARM_REG_R2, UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R7,
    UC_ARM_REG_R8, UC_ARM_REG_R9,
)
put(0xc08aac, 0x20601c0)  # updater libmpr memcpy GOT and relocated libc export
put(0xc08de8,0x205fa10)
base = 0x3000000
u.mem_map(base,0x8000)
logger, param, dest, stack = [base+i for i in (0,0x400,0x800,0x6000)]
def word(address):
    return unpack("<I",u.mem_read(address,4))[0]

put(word(0x87f640),logger)
put(word(0x35f560),0)
def window(entry,stop):
    u.emu_start(entry|1,stop,count=10000)
    assert u.reg_read(UC_ARM_REG_PC)==stop,hex(stop)

cases = [
    (0x87fab0,0x35f472,0x35f484,0x35f4b6,0x35f4c0,0,92),
    (0x87fcf0,0x35f056,0x35f068,0x35f09a,0x35f0a4,1,128),
    (0x87f35c,0x35ed32,0x35ed44,0x35ed76,0x35ed80,3,16),
    (0x87f39c,0x35eb24,0x35eb36,0x35eb66,0x35eb70,4,16),
]
for resolution,width,height in [(3,3840,2160),(5,720,480)]:
    for aspect in (0,1,3,5):
        for entry,first,resume,request,copy,op,length in cases:
            samples = []
            for fill in (0x55,0xaa):
                u.mem_write(stack-4096,bytes([fill])*4096)
                u.mem_write(param,bytes(128))
                if op==0:
                    u.mem_write(param+4,pack("<7I",6,resolution,0,0x34,2,aspect,0))
                elif op==1:
                    u.mem_write(param,pack("<7I",6,resolution,0x34,2,aspect,0,0))
                u.reg_write(UC_ARM_REG_R0,param)
                u.reg_write(UC_ARM_REG_SP,stack)
                window(entry,first)
                window(resume,request)
                regs = [UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3]
                assert [u.reg_read(r) for r in regs]==[0x210,op,32,2]
                assert word(u.reg_read(UC_ARM_REG_SP))==(0 if op==4 else length)
                header = word(u.reg_read(UC_ARM_REG_SP)+4)
                table = word(0x715d98)
                assert table == 0xce91a0
                dest = base + (0x800 if fill==0x55 else 0xa00)
                token = 0x12340000 + fill
                u.mem_write(table+0x20,pack("<III",dest,token,0x56780000+fill))
                u.mem_write(dest-1,b"X"*(length+2))
                window(request,0x35af1c)
                assert word(header+4)==token and word(header+0x20)==dest
                assert word(header+8)==(0 if op==4 else length)
                assert word(header+0x1c)==0x210
                assert unpack("<H",u.mem_read(header+2,2))[0]==op
                assert u.mem_read(header+0x10,1)[0]==32
                assert u.mem_read(header+0x14,1)[0]==2
                window(0x35b0d4,copy)
                assert u.reg_read(UC_ARM_REG_R0)==dest
                assert u.reg_read(UC_ARM_REG_R2)==length
                original = bytes(u.mem_read(u.reg_read(UC_ARM_REG_R1),length))
                window(copy,copy+4)
                assert bytes(u.mem_read(dest-1,length+2))==b"X"+original+b"X"
                if op in (0,1):
                    pos = 0x38 if op==0 else 0x14
                    assert unpack("<HH",original[pos:pos+4])==(width,height)
                    assert original[0x4b if op==0 else 0x1b]=={0:2,1:3}.get(aspect,0)
                samples.append(original)
            changed = [i for i in range(length) if samples[0][i]!=samples[1][i]]
            expected = {
                0:[22,23,30,31,38,39,51,55,64,65,66,67,70,71,86,87,90,91],
                1:[], 3:list(range(16)), 4:list(range(1,16)),
            }
            assert changed==expected[op]
            for sample,fill in zip(samples,(0x55,0xaa)):
                assert all(sample[i]==fill for i in changed)
                if op==4:
                    assert sample[0]==0
print("64 packet copies passed")
```
