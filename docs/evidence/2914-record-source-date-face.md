# E2914 - Verify recording source, date code and face detection records

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaCore::SetRecSource consumes 80-byte records. It writes selector 0 or 1 from +4 to +0x166c before validating the count at +8. Counts 0 through 8 go to +0x1670. The loop at 0x530aa2 copies that many words from +12 to +0x1674, rejecting signed values above 11. A count of 9 leaves the selector written. A rejected list item leaves the count and preceding items written. The byte at +44 goes to +0x1694 and controls whether 32 bytes at +0x1695 are copied from +45 or cleared. Destination offsets are relative to core + 0x108 times the target index from input +0.

SetRecDateCode consumes eight bytes per target. The word at +4 maps 0 to 255 and 1 through 4 to themselves at +0x16b8. Larger unsigned values return 5. SetRecFaceDetectionParam consumes 12 bytes per target. It transfers a byte at +4 and halfwords at +6 and +8 to +0x16c4, +0x16c6 and +0x16c8. The gap at +0x16c5 keeps its prior value.

All three setters accept core state 3 or 4 and target state 1 or 5. With bypass clear, a null record pointer or batch count outside 1 through 4 returns 5. Invalid states return 10. A set bypass byte in a valid core state returns zero without modifying target fields.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore12SetRecSourceEPN5MprIf14RecSourceParamEm` | 0x00530a34 | 248 |
| `_ZN7FeaCore14SetRecDateCodeEPN5MprIf13DateCodeParamEm` | 0x00530b2c | 244 |
| `_ZN7FeaCore24SetRecFaceDetectionParamEPN5MprIf15FaceDetectParamEm` | 0x00530cd8 | 128 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 530a34 530b2c 530cd8`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay uses synthetic in-range targets and original code from entry through return with zero stubbed calls. It binds memcpy and memset to the updater libc. The signed comparison accepts 0xffffffff in the source list. The meaning of that value, the source-to-sensor mapping, and whether these fields influence MP4 dimensions remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2914.py` and run `python artifacts/analysis/e2914.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
source, stack, done = [core+i for i in (0x3000,0x7000,0x7200)]
rec, date, face = 0x530a34, 0x530b2c, 0x530cd8
def word(address):
    return unpack("<I", u.mem_read(address,4))[0]

gate = word(0x530b28)
assert gate == word(0x530c1c) == word(0x530d54)
put(0xc08de8,0x205fa10)  # updater libc memset

runs = 0
def check(entry, records, result, writes=(), state=3, target=1, bypass=0, null=False):
    global runs
    put(core+0x2bc,state)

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

def source_record(index, selector, count, items, flag):
    fields = pack("<III",index,selector,count)
    values = b"".join(pack("<I",v) for v in items)
    return fields + values.ljust(32,b"X") + bytes([flag]) + bytes(range(1,33)) + bytes(3)

def source_writes(index, record, count):
    data = record[45:77] if record[44] else bytes(32)
    return [(index,0x166c,record[4:12+4*count]), (index,0x1694,record[44:45]+data)]

for count in range(9):
    for flag in (0,1,127):
        record = source_record(2,count%2,count,[0xffffffff,11,2,3,4,5,6,7],flag)
        check(rec,[record],0,source_writes(2,record,count))
check(rec,[source_record(0,2,0,[],1)],5)
check(rec,[source_record(0,1,9,[],1)],5,[(0,0x166c,pack("<I",1))])
bad = source_record(3,0,3,[11,12,1],1)
check(rec,[bad],5,[(3,0x166c,bad[4:16])])
batch = [source_record(i,1,i,[1,2,3],i) for i in range(4)]
check(rec,batch,0,[w for i,r in enumerate(batch) for w in source_writes(i,r,i)],state=4,target=5)
for value in (0,1,2,3,4,5,0xffffffff):
    item = pack("<II",1,value)
    if value<=4:
        check(date,[item],0,[(1,0x16b8,pack("<I",value or 255))])
    else:
        check(date,[item],5)
faces = [pack("<IBBHHH",i,35+i,0x55,123+i,456+i,0xaaaa) for i in range(4)]
writes = []
for i,item in enumerate(faces):
    writes.extend([(i,0x16c4,item[4:5]),(i,0x16c6,item[6:10])])
check(face,faces,0,writes,state=4,target=5)
for entry,record in [(rec,batch[0]),(face,faces[0]),(date,pack("<II",0,1))]:
    check(entry,[],5)
    check(entry,[record]*5,5)
    check(entry,[record],5,null=True)
    check(entry,[record],10,state=2)
    check(entry,[record],10,target=0)
    check(entry,[record],0,bypass=1)
print(runs,"recording parameter cases passed")
```
