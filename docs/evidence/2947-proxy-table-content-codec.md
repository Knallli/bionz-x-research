# E2947 - Trace proxy encoder table selection and content codec overrides

2026-12-11. ILCE-6400 2.00 updater libmpr.so, M9R.

MovieEncoderMgr InitTable passes table ID 27 for codec 6 with proxy selector 2, and 6 with the four other tested proxy values. For codec 19 the corresponding table IDs are 29 and 28. The chosen ID is passed to vtable slot +0xc on the object at manager +4.

MRecFltMgr_bni SetStopParam calls 0x3e2f20 with the word at +0x80 as receiver, the word at +4 in r1, its Boolean in r2, proxy selector in r3 and the original stop-line pointer at outgoing SP. In FeaCore GetVideoCodec a mode query supplies a byte. Modes 0 and 1 select codec 2 and 9 respectively if either bit in mask 0x200100 is set. Both modes produce 255 when neither bit is set. Tested modes 2 and 255 pass the incoming codec through.

| ELF export | Virtual address | Bytes |
| --- | --- | ---: |
| `_ZN15MovieEncoderMgr9InitTableEN11RecorderDef9CodecTypeEN3MPR12ProxyRecTypeE` | 0x003e24c8 | 48 |
| `_ZN14MRecFltMgr_bni12SetStopParamEbN3MPR12ProxyRecTypeEPN11RecorderDef11RecStopLineE` | 0x003e46cc | 52 |
| `_ZNK7FeaCore13GetVideoCodecEN3MPR6VCodecENS0_11ContentTypeE` | 0x00536494 | 88 |

## Reproduction

Run `python -m tools.research.knowledge_map query <address>` for each address above. From the repository root, save the reader below to `artifacts/analysis/shard_read.py` and run `python artifacts/analysis/shard_read.py 3e24c8 3e46cc 536494`. It verifies the image digest, looks up export bounds in the local SQLite index, and disassembles the corresponding ELF bytes in Thumb mode. Embedded literal pools may appear as instructions in linear output. The findings follow reachable instructions only.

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

Each pass checks 45 table selections, ten stop parameter dispatches and 140 codec selections. Diagnostic calls at 0x1938ba and 0x7cb218 are skipped. The table and stop tests stop before dispatch. The codec test supplies the mode byte and resumes after 0x5364ac. The encoder implementation and MP4 box writes remain open.

## Original-code replay

Save the script below as `artifacts/analysis/e2947.py` and run `python artifacts/analysis/e2947.py`. Two runs gave the same outputs, using Unicorn 2.1.4 and pyelftools 0.33.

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

obj,child,vt=base,base+0x1000,base+0x2000
def put(address,value):
    u.mem_write(address,pack("<I",value))
def start(codec,proxy,last=0):
    for reg,v in zip((UC_ARM_REG_R0,UC_ARM_REG_R1,UC_ARM_REG_R2,UC_ARM_REG_R3,
                      UC_ARM_REG_SP,UC_ARM_REG_LR),(obj,codec,proxy,last,stack,done|1)):
        u.reg_write(reg,v)
def skip_log(engine,address,size,data):
    engine.reg_write(UC_ARM_REG_PC,engine.reg_read(UC_ARM_REG_LR))
for log in (0x1938ba,0x7cb218):
    u.hook_add(UC_HOOK_CODE,skip_log,begin=log,end=log)
put(obj+4,child)
put(child,vt)
put(vt+12,0x4001001)
put(obj+0x80,0xabcd)
for proxy in (0,1,2,3,255):
    for codec,expected in [(1,1),(2,0),(3,2),(5,4),(6,27 if proxy==2 else 6),
                           (7,7),(8,8),(19,29 if proxy==2 else 28),(22,38)]:
        start(codec,proxy)
        step(0x3e24c8,0x3e24ee)
        assert regs()[0:2]==[child,expected] and regs()[3]==0x4001001
    for flag in (0,1):
        start(flag,proxy,output)
        step(0x3e46cc,0x3e46f2)
        assert regs()==[0xabcd,child,flag,proxy]
        assert word(u.reg_read(UC_ARM_REG_SP))==output
for mode in (0,1,2,255):
    for codec in (0,1,6,9,255):
        for content in (0,0x80,0x100,0x200,0x200000,0x200100,0xffffffff):
            start(codec,content)
            step(0x536494,0x5364ac)
            assert regs()[1]==1 and u.mem_read(regs()[2],1)==bytes(1)
            u.mem_write(regs()[2],bytes([mode]))
            step(0x5364b0,done)
            expected=codec if mode>1 else ((2 if mode==0 else 9) if content&0x200100 else 255)
            assert regs()[0]==expected and u.reg_read(UC_ARM_REG_SP)==stack
print("45 table selections, 10 stop parameter calls, 140 codec selection cases passed")
```
