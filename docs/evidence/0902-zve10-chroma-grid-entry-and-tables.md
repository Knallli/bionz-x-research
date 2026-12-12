# E0902 — ZV-E10 chroma grid entry and lookup tables

2026-12-12. Verified offline. Three Thumb calls from the ZV-E10 2.02 grid path
target file offset `0x539280`, VA `0x63AFF280` at base `0x635C6000`. This agrees
with the [native reference](notes/zve10-color-pipeline/zve10-native-color-porting-reference.md).
The [four-stage note](notes/zve10-color-pipeline/zve10-four-stage-color-pipeline.md)
gives `0x63B01280`. That address is `0x2000` later, at an `mla` instruction in
the linear decode from file offset `0x53AAA4`.

The target reads bytes at offsets 405 and 810 from the same pointer and calls
the expansion and compression readers twice each. Both axes, the 405-entry
permutation and both lookup tables match the ILCE-6400 2.00 updater byte for
byte. The axes and permutation also match the [published grid](https://github.com/dino2048/ZV-E10-Custom-LUT/blob/9397e5cc0566b61746b0b45426c4b52c4471143a/training/data/grid_tables.json).

## Reproduce

Set `ZVE` and `A6400` to the respective unpacked `av-cam.bin` files. The check
uses Python 3.15, Capstone 5.0.7 and Unicorn 2.1.4. All offsets are file offsets.
Only the two table readers execute. Map the image read-only and executable,
pass a signed value in `r0` and require a return within 48 instructions.

```sh
python3 -c '
import hashlib, struct, sys
from pathlib import Path
import capstone as c
import unicorn as u
from unicorn import arm_const as a
z, m = [Path(p).read_bytes() for p in sys.argv[1:]]
assert hashlib.sha256(z).hexdigest() == "bc6cba98c1ce5ef9c7692b9701ed855c25958d285a646ef90dc3fdf398f5c4fa"
assert hashlib.sha256(m).hexdigest() == "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
base = 0x635c6000
thumb = c.Cs(c.CS_ARCH_ARM, c.CS_MODE_THUMB)
def decode(start, end):
    return {pc-base: (op, args) for pc, _, op, args in thumb.disasm_lite(z[start:end], base+start)}
code = decode(0x539918, 0x539c98) | decode(0x539280, 0x5398e0) | decode(0x82275e, 0x822762)
for target, sites in [(0x539918, [0x82275e]), (0x539280, [0x539a14, 0x539a7e, 0x539aaa]),
                      (0x538dd0, [0x539600, 0x53960a]), (0x538d94, [0x539650, 0x539674])]:
    for site in sites:
        assert code[site] == ("bl", "#" + hex(base+target))
for site, off in [(0x5394e4, 405), (0x5394e8, 810)]:
    op, args = code[site]
    assert op == "ldrb.w" and args.endswith("[r5, #" + hex(off) + "]")
assert decode(0x53aaa4, 0x53b7a8)[0x53b280][0] == "mla"
for i, j, size in [(0x90f828, 0x8a3562, 28), (0x90f4fe, 0x8a3238, 810),
                   (0x90f844, 0x8a357e, 258), (0xa17921, 0x9a5df7, 513)]:
    assert z[i:i+size] == m[j:j+size]
assert sorted(struct.unpack_from("<405H", z, 0x90f4fe)) == list(range(405))
for image, expand, compress in [(z, 0x538dd0, 0x538d94), (m, 0x50a49c, 0x50a460)]:
    vm = u.Uc(u.UC_ARCH_ARM, u.UC_MODE_THUMB)
    vm.mem_map(base, (len(image)+4095) & ~4095, u.UC_PROT_READ | u.UC_PROT_EXEC)
    vm.mem_write(base, image)
    stop = base + 0x200
    for entry, n, fmt, off in [(expand, 128, "<129H", 0x90f844), (compress, 512, "<513B", 0xa17921)]:
        table = struct.unpack_from(fmt, z, off)
        for x in range(-n-1, n+2):
            for r in range(13):
                vm.reg_write(a.UC_ARM_REG_R0+r, 0)
            vm.reg_write(a.UC_ARM_REG_R0, x & 0xffffffff)
            vm.reg_write(a.UC_ARM_REG_LR, stop | 1)
            vm.emu_start((base+entry) | 1, stop, count=48)
            assert vm.reg_read(a.UC_ARM_REG_PC) == stop
            expected = (-1 if x < 0 else 1) * table[min(abs(x), n)]
            assert vm.reg_read(a.UC_ARM_REG_R0) == expected & 0xffffffff
        print(hex(entry), 2*n+3, "passed")
' "$ZVE" "$A6400"
```

Both builds passed 259 expansion and 1,027 compression cases, including
one value beyond each endpoint. No unexpected stops or mismatches occurred.
The direct calls locate the generator. Which modes select the branch called
`ConvSD == 1` and its effect on recorded pixels remain open. No camera was used.
