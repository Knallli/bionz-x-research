# E2942 - Trace still recording capacity updates across media handles

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M1B.

SetEvtStillRecRemainParam passes each record's complete 32-bit value to the primary media handle and then to the secondary handle when present. Either media call returning nonzero produces status 26 and stops the batch. Invalid core or target state returns 10.

MprIf diagnostics load two halfwords from each of the first two eight-byte records, then forward the original record pointer and count. FeaIf follows its core pointer at +4. For each validated target, FeaCore loads the primary and secondary handle words at core + 0x108 times target + 0x1648 and +0x164c. Calls at 0x530df0 and 0x530daa pass core +0x2b8's stored receiver in r0, the handle in r1 and record +4 in r2.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN7FeaCore25SetEvtStillRecRemainParamEPN5MprIf16EvtStillRecParamEm` | 0x00530d58 | 172 |
| `_ZN5FeaIf25SetEvtStillRecRemainParamEPN5MprIf16EvtStillRecParamEm` | 0x0054a4b8 | 160 |
| `_ZN5MprIf25SetEvtStillRecRemainParamEPNS_16EvtStillRecParamEm` | 0x008a50c4 | 76 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 530d58 54a4b8 8a50c4`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each replay covers 90 two-record cases with different media configurations, states and failure positions. The fixture skips the MprIf diagnostics, clears the FeaIf logging flag and supplies the media call return at each inspected dispatch. It checks the full-width arguments and the status returned through the public wrapper. The resulting capacity calculation and persistence on the SD card remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2942.py` and run `python artifacts/analysis/e2942.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

from unicorn.arm_const import UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R5



from unicorn import UC_HOOK_CODE
def step(a,b):
    hook=u.hook_add(UC_HOOK_CODE,lambda engine,*args:engine.emu_stop(),begin=b,end=b)
    u.emu_start(a|1,b,count=4000)
    u.hook_del(hook)
    assert u.reg_read(UC_ARM_REG_PC)==b
def regs():
    return [u.reg_read(r) for r in (UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3)]

core=base
interface,public,records=base+0x3000,base+0x3100,base+0x3200
def put(address,value):
    u.mem_write(address,pack("<I",value))
put(public,interface)
put(interface+4,core)
put(core+0x2b8,0x1234)
u.mem_write(word(0x54a544),bytes(1))
u.mem_write(word(0x530e00),bytes(1))
count=0
for state in (2,3,4):
    for targetstate in (0,1,5):
        for second in (0,44):
            for fail in (0,1,2,3,4):
                put(core+0x2bc,state)
                for index in (0,2):
                    put(core+0x108*index+0x1728,targetstate)
                    put(core+0x108*index+0x1648,index+10)
                    put(core+0x108*index+0x164c,second)
                u.mem_write(records,pack("<4I",2,0xaabb0001,0,0xccdd0002))
                for reg,v in [(UC_ARM_REG_R0,public),(UC_ARM_REG_R1,records),(UC_ARM_REG_R2,2),
                              (UC_ARM_REG_SP,stack),(UC_ARM_REG_LR,done|1)]:
                    u.reg_write(reg,v)
                step(0x8a50c4,0x8a50d8)
                assert regs()[1:]==[0,2,1]
                step(0x8a50dc,0x8a50e8)
                assert regs()[1:]==[1,0,2]
                position=0x8a50ec
                rc=10
                if state in (3,4) and targetstate in (1,5):
                    calls=[(0x530df0,12,0xaabb0001),(0x530df0,10,0xccdd0002)]
                    if second:
                        calls=[calls[0],(0x530daa,second,0xaabb0001),calls[1],(0x530daa,second,0xccdd0002)]
                    rc=0
                    for number,(site,handle,value) in enumerate(calls,1):
                        step(position,site)
                        assert regs()[:3]==[0x1234,handle,value]
                        u.reg_write(UC_ARM_REG_R0,int(number==fail))
                        position=site+4
                        if number==fail:
                            rc=26
                            break
                step(position,0x8a5104)
                assert regs()[1]==rc
                step(0x8a5108,done)
                assert regs()[0]==rc and u.reg_read(UC_ARM_REG_SP)==stack
                count+=1
print(count,"still recording capacity cases passed")
```
