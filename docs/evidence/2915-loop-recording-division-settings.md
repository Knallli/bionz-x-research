# E2915 - Verify loop recording and automatic file division settings

2026-12-10. ILCE-6400 2.00 updater libmpr.so, M1B.

Four FeaCore setters consume eight-byte records with a target index at +0 and a value at +4. Relative to core + 0x108 times the target index, SetRecLoopRecMode stores a word at +0x16e8, SetRecLoopFragmentNumber at +0x16ec and SetRecAutoDivideTime at +0x16f0. SetRecLoopRecRestart stores only the byte at +4 to +0x16f4. The tested high-bit values survive at the respective widths.

Core state at +0x2bc must be 3 or 4. With the bypass byte clear, null input and counts outside 1 through 4 return 5. A target state other than 1 or 5 at +0x1728 per target returns 10. A valid first record remains written when the second target fails. Repeated targets retain the last successful value. With valid core state and bypass set, the call returns zero without changing target data.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore17SetRecLoopRecModeEPN5MprIf16LoopRecModeParamEm` | 0x005326c8 | 212 |
| `_ZN7FeaCore24SetRecLoopFragmentNumberEPN5MprIf23LoopFragmentNumberParamEm` | 0x0053279c | 220 |
| `_ZN7FeaCore20SetRecAutoDivideTimeEPN5MprIf19AutoDivideTimeParamEm` | 0x00532878 | 220 |
| `_ZN7FeaCore20SetRecLoopRecRestartEPN5MprIf19LoopRecRestartParamEm` | 0x00532954 | 220 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 5326c8 53279c 532878 532954`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The original Thumb code ran from each entry to return with zero stubbed calls. The synthetic core points at a logging object with its enable byte clear at +8. The replay uses target indices 0 through 3. These fields locate file division controls upstream of clip handling. The time unit, downstream split behavior, MP4 box updates and implications for 3:2 recording remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2915.py` and run `python artifacts/analysis/e2915.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
u.mem_map(base, 0x8000)
core, source = base, base+0x3100
stack, done = base+0x7000, base+0x7200

def word(address):
    return unpack("<I", u.mem_read(address, 4))[0]

def put(address, value):
    u.mem_write(address, pack("<I", value))

logger = base+0x4000
put(core+4,logger)
u.mem_write(logger+8,bytes(1))
gate = word(0x532788)
assert gate == word(0x532864) == word(0x532940) == word(0x532a1c)
runs = 0
for entry, offset, width in [
    (0x5326c8,0x16e8,4), (0x53279c,0x16ec,4),
    (0x532878,0x16f0,4), (0x532954,0x16f4,1),
]:
    def check(records, result, applied, state=3, bypass=0, null=False):
        global runs
        put(core+0x2bc,state)
        u.mem_write(gate,bytes([bypass]))
        expected = bytearray([0xcd]*0x500)
        for index,target_state in enumerate((1,5,1,0)):
            pos = 0x128+index*0x108
            expected[pos:pos+4] = pack("<I",target_state)
        u.mem_write(core+0x1600,bytes(expected))
        for i,(index,value) in enumerate(records):
            u.mem_write(source+8*i,pack("<II",index,value))
        for index,value in records[:applied]:
            pos = offset-0x1600+index*0x108
            expected[pos:pos+width] = pack("<I",value)[:width]
        for reg,value in [(UC_ARM_REG_R0,core),(UC_ARM_REG_R1,0 if null else source),
                          (UC_ARM_REG_R2,len(records)),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
            u.reg_write(reg,value)
        u.emu_start(entry|1,done,count=5000)
        assert u.reg_read(UC_ARM_REG_PC)==done and u.reg_read(UC_ARM_REG_SP)==stack
        assert u.reg_read(UC_ARM_REG_R0)==result
        assert bytes(u.mem_read(core+0x1600,len(expected)))==expected
        runs += 1

    for value in (0,1,255,256,0x12345678,0xffffffff):
        check([(0,value)],0,1)
        check([(1,value)],0,1,state=4)
    check([(2,1),(1,3),(0,4),(2,5)],0,4)
    check([(2,17),(3,18)],10,1)
    check([(3,1)],10,0)
    check([],5,0)
    check([(0,1)]*5,5,0)
    check([(0,1)],5,0,null=True)
    check([(1,1)],10,0,state=2)
    check([(0,1)],10,0,state=5,bypass=1)
    check([(0,1)],0,0,bypass=1)
print(runs,"loop recording cases passed")
```
