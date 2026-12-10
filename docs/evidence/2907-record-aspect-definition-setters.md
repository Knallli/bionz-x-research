# E2907 - Verify recording aspect and definition setters

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M1B.

FeaIf forwards the record pointer and count to FeaCore through its core pointer at +4. With the core gate clear, core state 3 or 4 and target state 1 or 5, SetRecAspect accepts unsigned values 0, 1, 3 and 5. SetRecDefinition accepts 0 through 12 inclusive. Each eight-byte input record holds a target index at +0 and value at +4. The accepted word is stored at core + target*0x108 + 0x1664 (aspect) or +0x1668 (definition).

For a valid core state, a set gate returns zero without a write. With the gate clear, a null input or count outside 1..4 returns 5. Invalid core or target state returns 10. Invalid values return 5. Earlier records in the same batch stay applied if a later record fails. The target state word is at core + target*0x108 + 0x1728 (helper 0x537bd0).

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore12SetRecAspectEPN5MprIf12VAspectParamEm` | 0x00530924 | 140 |
| `_ZN7FeaCore16SetRecDefinitionEPN5MprIf16VResolutionParamEm` | 0x005309b0 | 132 |
| `_ZN5FeaIf12SetRecAspectEPN5MprIf12VAspectParamEm` | 0x00549fd8 | 172 |
| `_ZN5FeaIf16SetRecDefinitionEPN5MprIf16VResolutionParamEm` | 0x0054a084 | 172 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 530924 5309b0 549fd8 54a084`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay uses synthetic in-range target indices, synthetic state, disabled FeaIf logging and original Thumb code through return with zero stubbed calls. The two core setters are SPEC_READY for this contract. The interface wrappers retain DECOMPILED status because the logging path was only inspected statically. Numeric aspect and definition IDs, their corresponding pixel dimensions, and propagation to encoder and MP4 headers remain to be linked.

## Original-code replay

Save the script below as `artifacts/analysis/e2907.py` and run `python artifacts/analysis/e2907.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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
core, interface, source = base, base+0x3000, base+0x3100
stack, done = base+0x7000, base+0x7200

def word(address):
    return unpack("<I", u.mem_read(address, 4))[0]

def put(address, value):
    u.mem_write(address, pack("<I", value))

put(interface+4, core)
runs = 0
for entry, offset, allowed, log_literal in [
    (0x549fd8, 0x1664, {0,1,3,5}, 0x54a070),
    (0x54a084, 0x1668, set(range(13)), 0x54a11c),
]:
    u.mem_write(word(log_literal), bytes(1))
    gate = word(0x5309ac if offset == 0x1664 else 0x530a30)
    def check(records, state=3, target_state=1, bypass=0, null=False):
        global runs
        put(core+0x2bc, state)
        u.mem_write(gate, bytes([bypass]))
        size = 0x108 * 4
        expected = bytearray([0xcd] * size)
        for index in range(4):
            pos = 0x1728 - 0x1660 + index*0x108
            expected[pos:pos+4] = pack("<I", target_state)
        u.mem_write(core+0x1660, bytes(expected))
        for i, (index, value) in enumerate(records):
            u.mem_write(source+8*i, pack("<II", index, value))
        result = 0
        if state not in (3,4):
            result = 10
        elif not bypass:
            if null or not 1 <= len(records) <= 4:
                result = 5
            elif target_state not in (1,5):
                result = 10
            else:
                for index, value in records:
                    if value not in allowed:
                        result = 5
                        break
                    pos = offset-0x1660 + index*0x108
                    expected[pos:pos+4] = pack("<I", value)
        for reg, value in [(UC_ARM_REG_R0,interface),(UC_ARM_REG_R1,0 if null else source),
                           (UC_ARM_REG_R2,len(records)),(UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
            u.reg_write(reg, value)
        u.emu_start(entry|1, done, count=1000)
        assert u.reg_read(UC_ARM_REG_PC) == done and u.reg_read(UC_ARM_REG_SP) == stack
        assert u.reg_read(UC_ARM_REG_R0) == result
        assert bytes(u.mem_read(core+0x1660, size)) == expected
        runs += 1

    for value in [*range(16), 0xffffffff]:
        for state, target in [(3,1),(4,5)]:
            check([(2,value)],state,target)
    check([(0,1),(3,3),(1,0),(2,5)])
    check([(1,1),(2,0xffffffff)])
    check([(2,0)],target_state=0)
    check([(2,0)],state=2)
    check([(2,0)],state=5,bypass=1)
    check([],bypass=1,null=True)
    check([(0,1)],null=True)
    check([])
    check([(0,0)]*5)
print(runs, "recording setter cases passed")
```
