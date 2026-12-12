# E2922 - Verify MP4 proxy classification and substream parameter gates

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaCore::IsMainContentInMP4ProxyRec returns one exactly when the word at entry SP +0x28 equals 1 and r1 equals 0x800, 0x2000 or 0x4000. The checks use equality. The combined value 0x6000 returns zero. This identifies a main versus proxy decision point for tracing dual-stream recording.

SetSubStreamRecInfo uses 40-byte records. The byte at +4 goes to core + target*0x108 + 0x1700 before validation. Zero skips the remaining fields. With the byte set, input words at +8, +20, +24, +28, +32 and +36 have unsigned maxima 25, 11, 4, 2, 5 and 3 respectively. The mask 0xcff also excludes 8 and 9 at +20. A rejected field returns 5 with the flag already stored. Success writes eight consecutive words at +0x1704 in input order +32, +36, +8, +12, +16, +20, +24, +28. SetCacheRecParam takes eight-byte records and copies only the low byte at +4 to +0x1724. Both setters take the target index from +0.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore26IsMainContentInMP4ProxyRecEN5MprIf13EnterRecParamE` | 0x0051c318 | 56 |
| `_ZN7FeaCore19SetSubStreamRecInfoEPN5MprIf17SubStreamRecParamEm` | 0x00530f98 | 240 |
| `_ZN7FeaCore16SetCacheRecParamEPN5MprIf13CacheRecParamEm` | 0x00531088 | 124 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 51c318 530f98 531088`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

All three exports ran through return on original Thumb code with zero stubbed calls. Synthetic records exercise individual field bounds, disabled records, state failures and bypass behavior. The interpretation of each substream field, final stream dimensions and MP4 track routing remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2922.py` and run `python artifacts/analysis/e2922.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
def put(addr,value):
    u.mem_write(addr,pack("<I",value))
core = 0x3000000
u.mem_map(core, 0x8000)
source, stack, done = [core+i for i in (0x3000,0x7000,0x7200)]
sub, cache = 0x530f98, 0x531088
def word(address):
    return unpack("<I", u.mem_read(address,4))[0]

gate = word(0x531084)
assert gate == word(0x531100)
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

for index,limit in [(2,25),(5,11),(6,4),(7,2),(8,5),(9,3)]:
    for value in [*range(limit+2),0xffffffff]:
        fields = [2,1,13,0x12345678,0xabcdef01,5,3,1,4,2]
        fields[index] = value
        valid = value<=limit and not (index==5 and value in (8,9))
        writes = [(2,0x1700,bytes([1]))]
        if valid:
            writes.append((2,0x1704,pack("<8I",*fields[8:],*fields[2:8])))
        check(sub,[pack("<10I",*fields)],0 if valid else 5,writes)
disabled = pack("<II",1,0)+bytes([255])*32
check(sub,[disabled],0,[(1,0x1700,bytes(1))])
cache_records = [pack("<II",i,0xdeadbe10+i) for i in range(4)]
check(cache,cache_records,0,[(i,0x1724,bytes([16+i])) for i in range(4)],state=4,target=5)
for entry,record in [(sub,disabled),(cache,cache_records[0])]:
    check(entry,[],5)
    check(entry,[record]*5,5)
    check(entry,[record],5,null=True)
    check(entry,[record],10,state=2)
    check(entry,[record],10,target=0)
    check(entry,[record],0,bypass=1)

for kind in (0,0x800,0x801,0x1000,0x2000,0x4000,0x6000,0xffffffff):
    for mode in (0,1,2,0xffffffff):
        put(stack+0x28,mode)
        u.reg_write(UC_ARM_REG_R1,kind)
        u.reg_write(UC_ARM_REG_SP,stack)
        u.reg_write(UC_ARM_REG_LR,done|1)
        u.emu_start(0x51c319,done,count=60)
        assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
        assert u.reg_read(UC_ARM_REG_R0)==int(mode==1 and kind in (0x800,0x2000,0x4000))
        runs += 1
print(runs,"proxy, substream and cache cases passed")
```
