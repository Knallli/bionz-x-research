# E2913 - Verify recording scan, OU crank and xvYCC parameters

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaCore::SetRecTvScanMode accepts unsigned word pairs 0..9 and 0..3 at input offsets +4 and +8. It validates both before storing them at +0x16bc and +0x16c0. SetRecOUCrankInfo copies the byte at +4 and halfword at +6 to +0x16e5 and +0x16e6. SetRecXvYccInfo stores a flag at +0x16ca and copies ten bytes from the pointer at +8 to +0x16cb when that pointer is present and the helper at 0x27160c returns a value other than one. All destination offsets are relative to core + 0x108 times the input target index at +0.

Scan and xvYCC use 12-byte records. OU crank uses eight. A nonzero xvYCC flag requires a pointer even when the helper returns one. A helper result of one clears the destination flag and preserves the ten existing bytes. A zero input flag with a valid pointer still allows the copy on the other path. The helper reads the word addressed by the literal at 0x271618.

All three require core state 3 or 4 at +0x2bc. With bypass clear they accept counts 1..4 and target states 1 or 5 at +0x1728 per target. State errors return 10 and invalid parameters return 5. A later invalid scan record leaves earlier successful writes in place.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore16SetRecTvScanModeEPN5MprIf11TvScanParamEm` | 0x00530e8c | 140 |
| `_ZN7FeaCore17SetRecOUCrankInfoEPN5MprIf12OUCrankParamEm` | 0x00530f18 | 128 |
| `_ZN7FeaCore15SetRecXvYccInfoEPN5MprIf10XvYccParamEm` | 0x00530c20 | 184 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 530e8c 530f18 530c20`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay uses synthetic state and in-range indices. It runs all three exports from entry to return with zero stubbed calls, including the updater libc memcpy binding. These fields locate scan, timing and color inputs alongside per-target recording geometry. Physical scan rates, the meaning of the xvYCC mode word and the downstream MP4 representation remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2913.py` and run `python artifacts/analysis/e2913.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
core = 0x3000000
u.mem_map(core, 0x8000)
source, color, stack, done = [core+i for i in (0x3000,0x4000,0x7000,0x7200)]
scan, crank, xv = 0x530e8c, 0x530f18, 0x530c20
def word(address):
    return unpack("<I", u.mem_read(address,4))[0]

gate = word(0x530f14)
assert gate == word(0x530f94) == word(0x530cd4)
payload = bytes(range(1,11))
u.mem_write(color,payload)
runs = 0
def check(entry, records, result, writes=(), state=3, target=1, mode=0, bypass=0, null=False):
    global runs
    put(core+0x2bc,state)
    put(word(0x271618),mode)
    u.mem_write(gate,bytes([bypass]))
    expected = bytearray([0xcd]*0x2000)
    for index in range(4):
        pos = 0x1728+index*0x108
        expected[pos:pos+4] = pack("<I",target)
    u.mem_write(core+0x1600,bytes(expected[0x1600:]))
    for index,offset,data in writes:
        pos = offset+index*0x108
        expected[pos:pos+len(data)] = data
    if records:
        u.mem_write(source,b"".join(records))
    for reg,value in [(UC_ARM_REG_R0,core),(UC_ARM_REG_R1,0 if null else source),
                      (UC_ARM_REG_R2,len(records)),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
        u.reg_write(reg,value)
    u.emu_start(entry|1,done,count=2000)
    assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
    assert u.reg_read(UC_ARM_REG_R0)==result
    assert bytes(u.mem_read(core+0x1600,0xa00))==expected[0x1600:]
    runs += 1

for first in [*range(11),0xffffffff]:
    for second in [*range(5),0xffffffff]:
        record = pack("<III",2,first,second)
        if first<=9 and second<=3:
            check(scan,[record],0,[(2,0x16bc,record[4:])])
        else:
            check(scan,[record],5)
good = pack("<III",1,9,3)
check(scan,[good,pack("<III",2,1,4)],5,[(1,0x16bc,good[4:])])
cranks = [pack("<IBBH",i,11+i,0xaa,0x1234+i) for i in range(4)]
check(crank,cranks,0,[(i,0x16e5,r[4:5]+r[6:]) for i,r in enumerate(cranks)],state=4,target=5)
for mode in (0,1,2):
    for flag in (0,1,127):
        for pointer in (0,color):
            record = pack("<III",3,flag,pointer)
            if flag and not pointer:
                check(xv,[record],5,mode=mode)
            else:
                data = bytes([0 if mode==1 else flag])
                if mode!=1 and pointer:
                    data += payload
                check(xv,[record],0,[(3,0x16ca,data)],mode=mode)
for entry,record in [(scan,good),(crank,cranks[0]),(xv,pack("<III",0,1,color))]:
    check(entry,[],5)
    check(entry,[record]*5,5)
    check(entry,[record],5,null=True)
    check(entry,[record],10,state=2)
    check(entry,[record],10,target=0)
    check(entry,[record],0,bypass=1)
print(runs,"recording parameter cases passed")
```
