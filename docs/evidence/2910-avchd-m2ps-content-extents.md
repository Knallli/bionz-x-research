# E2910 - Verify AVCHD and M2PS content extent requests

2026-12-09. ILCE-6400 2.00 updater libmpr.so, M2C.

The AVCHD and M2PS IFO accessors copy the same 16-byte input extent to the outgoing stack in GetContentExtentCount and GetContentExtent. Count clears a four-byte output and forwards its pointer at stack +16. GetContentExtent clears a 16-byte output; at stack +16, +20, +24 and +28 it passes the first unsigned-long argument, the caller's char pointer, the output extent pointer and output extent +8. The second unsigned-long argument does not appear in this outgoing stack layout.

Both formats preserve the entry-ID pointer and extent type in backend arguments r1 and r2. AVCHD obtains its backend from this+0x3c, checks the interface at this+0xc via vtable offset 0x170 and calls 0x687392 (count) or 0x6873ae (extent). M2PS uses this+0x44, vtable offset 0x178 and calls 0x6edfca or 0x6edfe6.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN16MMgrAvcHdIfoAcsr21GetContentExtentCountEPN11pub_EntryId7EntryIdEN3MPR20ContentExtentGetTypeEPNS3_6ExtentEPm` | 0x007b0450 | 196 |
| `_ZN16MMgrAvcHdIfoAcsr16GetContentExtentEPN11pub_EntryId7EntryIdEN3MPR20ContentExtentGetTypeEPNS3_6ExtentEmmPcS6_` | 0x007b0514 | 256 |
| `_ZN15MMgrM2psIfoAcsr21GetContentExtentCountEPN11pub_EntryId7EntryIdEN3MPR20ContentExtentGetTypeEPNS3_6ExtentEPm` | 0x007ba938 | 196 |
| `_ZN15MMgrM2psIfoAcsr16GetContentExtentEPN11pub_EntryId7EntryIdEN3MPR20ContentExtentGetTypeEPNS3_6ExtentEmmPcS6_` | 0x007ba9fc | 256 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 7b0450 7b0514 7ba938 7ba9fc`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

The replay begins at each exported entry with synthetic objects and distinct caller arguments. It stops before the virtual call, then resumes at the success block to measure the backend arguments. The gate implementation, backend output, storage units and recorded geometry remain open. All four exports retain DECOMPILED status. These layouts describe access to stored content and establish no 3:2 recording mode.

## Original-code replay

Save the script below as `artifacts/analysis/e2910.py` and run `python artifacts/analysis/e2910.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

from unicorn.arm_const import UC_ARM_REG_R3
base = 0x3000000
u.mem_map(base, 0x8000)
obj, interface, table, backend = base, base+0x100, base+0x400, base+0x800
entry_id, extent, output, buffer = [base+n for n in (0x900,0xa00,0xb00,0xc00)]
stack = base+0x6000
def put(address, value):
    u.mem_write(address, pack("<I", value))

for entry, gate, success, call, member, slot, count_only in [
    (0x7b0450,0x7b04a4,0x7b04be,0x7b04d8,0x3c,0x170,True),
    (0x7b0514,0x7b0590,0x7b05aa,0x7b05d2,0x3c,0x170,False),
    (0x7ba938,0x7ba98c,0x7ba9a6,0x7ba9c0,0x44,0x178,True),
    (0x7ba9fc,0x7baa78,0x7baa92,0x7baaba,0x44,0x178,False),
]:
    for seed in (1,57,133):
        target = 0x4000001+seed*2
        put(obj+0xc, interface)
        put(obj+member, backend)
        put(interface, table)
        put(table+slot, target)
        record = bytes(range(seed,seed+16))
        u.mem_write(extent, record)
        u.mem_write(output-1, bytes([0xcc])*18)
        size = 4 if count_only else 16
        args = [output] if count_only else [seed+5,seed+7,buffer,output]
        for index,value in enumerate(args):
            put(stack+4*index,value)
        regs = [UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3]
        for reg,value in zip(regs,[obj,entry_id,seed,extent]):
            u.reg_write(reg,value)
        u.reg_write(UC_ARM_REG_SP,stack)
        u.emu_start(entry|1,gate,count=70)
        assert u.reg_read(UC_ARM_REG_PC)==gate
        assert (u.reg_read(regs[0]),u.reg_read(regs[3]))==(interface,target)
        assert bytes(u.mem_read(output-1,18))==b"\xcc"+bytes(size)+b"\xcc"*(17-size)
        u.emu_start(success|1,call,count=50)
        assert u.reg_read(UC_ARM_REG_PC)==call
        assert [u.reg_read(r) for r in regs[:3]]==[backend,entry_id,seed]
        tail = [output] if count_only else [seed+5,buffer,output,output+8]
        expected = record+b"".join(pack("<I",value) for value in tail)
        assert bytes(u.mem_read(u.reg_read(UC_ARM_REG_SP),len(expected)))==expected
print("12 extent request cases passed")
```
