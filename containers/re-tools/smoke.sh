#!/usr/bin/env bash
# Smoke test for the RE tools container. Run inside the image with the repo mounted at /work:
#   containers/re-tools/run.sh -- bash /work/containers/re-tools/smoke.sh
# Read-only: writes only a fixture and a dry-run plan under $RE_OUT/smoke (default /out/smoke).
# Never runs Ghidra analysis (no --run), never touches USB, /dev or a guest.
set -euo pipefail

cd /work
OUT="${RE_OUT:-/out}/smoke"
mkdir -p "$OUT"

echo "== versions"
echo "arch: $(uname -m)"
echo "python: $(python3 --version 2>&1)"
echo "java: $({ java -version 2>&1 || true; } | head -n 1)"
echo "ghidra home: ${GHIDRA_HOME}"
echo "gdb: $({ gdb-multiarch --version || true; } | head -n 1)"
echo "llvm-objdump: $({ llvm-objdump --version || true; } | grep -m 1 'version')"
echo "unblob: $({ unblob --version || true; } | head -n 1)"
echo "pip pins:"
grep -E '^(capstone|unicorn|pyelftools|pillow|unblob|binwalk)==' /opt/re-tools-pip-freeze.txt

echo "== native Ghidra decompiler and sleigh for this arch"
case "$(uname -m)" in
    aarch64) os=linux_arm_64; machine=b7 ;;   # ELF e_machine EM_AARCH64 = 0xb7
    x86_64) os=linux_x86_64; machine=3e ;;    # EM_X86_64 = 0x3e
    *) echo "FAIL: unsupported arch $(uname -m)" >&2; exit 1 ;;
esac
for tool in decompile sleigh; do
    binary="$GHIDRA_HOME/Ghidra/Features/Decompiler/os/$os/$tool"
    test -x "$binary" || { echo "FAIL: missing $binary" >&2; exit 1; }
    test "$(od -An -tx1 -j18 -N1 "$binary" | tr -d ' ')" = "$machine" \
        || { echo "FAIL: $binary is not built for $(uname -m)" >&2; exit 1; }
    echo "$binary"
done
echo "ok"

echo "== /work is read-only"
if touch /work/.re-tools-write-probe 2>/dev/null; then
    rm -f /work/.re-tools-write-probe
    echo "FAIL: /work is writable" >&2
    exit 1
fi
echo "ok"

echo "== a6700_disasm --help"
python3 -m tools.research.a6700_disasm --help >/dev/null
echo "ok"

echo "== a6700_disasm decode of constructed AArch64 raw fixture"
# mov x0, #0 (d2800000) ; ret (d65f03c0), little-endian
printf '\x00\x00\x80\xd2\xc0\x03\x5f\xd6' > "$OUT/tiny-arm64.bin"
decoded="$(python3 -m tools.research.a6700_disasm disasm "$OUT/tiny-arm64.bin" --addr 0 --count 2 --arch arm64)"
echo "$decoded"
echo "$decoded" | grep -q 'ret' || { echo "FAIL: expected ret in decode" >&2; exit 1; }
echo "ok"

echo "== ghidra headless-import dry-run (no --run)"
plan="$(python3 -m tools.research.ghidra_mcp headless-import --file "$OUT/tiny-arm64.bin" \
    --project-dir "$OUT/ghidra-project" --project-name smoke-tiny)"
echo "$plan"
echo "$plan" | grep -q 'analyzeHeadless' || { echo "FAIL: no analyzeHeadless in plan" >&2; exit 1; }
echo "$plan" | grep -q 'dry-run: nothing executed' || { echo "FAIL: not a dry-run" >&2; exit 1; }
test ! -e "$OUT/ghidra-project" || { echo "FAIL: dry-run created a project" >&2; exit 1; }
echo "ok"

echo "SMOKE OK"
