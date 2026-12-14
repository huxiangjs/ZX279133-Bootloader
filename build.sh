#!/usr/bin/env bash
#
# ZX279133 one-click bootloader build.
#
# Builds the boot components from the in-tree submodules and assembles them
# into the single 2 MiB SPI-NAND `boot` partition image `bootloader.bin`:
#
#   bootloader.bin = boot0        (prebuilt blob,  boot0/boot0.bin)
#                  + U-Boot SPL   (built from the ZX279133-U-Boot submodule)
#                  + BL31         (built from the ZX279133-TF-A  submodule)
#                  + U-Boot proper(built from the ZX279133-U-Boot submodule)
#
# The exact NAND layout is documented in README.md and enforced by
# tools/assemble_image.py.
#
# Usage:
#   ./build.sh [output.bin]        (default: ./bootloader.bin)
#
# Environment overrides:
#   CROSS_COMPILE   cross toolchain prefix   (default: aarch64-linux-gnu-)
#   JOBS            parallel jobs            (default: nproc)
#   CLEAN=1         force a clean rebuild of both trees
#
# Prerequisites:
#   - an aarch64 cross GCC   (Ubuntu: sudo apt install gcc-aarch64-linux-gnu)
#   - GNU make, python3, dtc (device-tree-compiler package)
#   - submodules checked out:  git submodule update --init
#                             (do NOT pass --recursive — the TF-A contrib/
#                              submodules are not needed for this platform)
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="${1:-$HERE/bootloader.bin}"
CROSS_COMPILE="${CROSS_COMPILE:-aarch64-linux-gnu-}"
JOBS="${JOBS:-$(nproc)}"

TF="$HERE/ZX279133-TF-A"
UB="$HERE/ZX279133-U-Boot"

echo "==> ZX279133 bootloader build"
echo "    CROSS_COMPILE = $CROSS_COMPILE"
echo "    JOBS          = $JOBS"
echo "    output        = $OUT"

# ---- sanity checks ------------------------------------------------------
for tool in "${CROSS_COMPILE}gcc" python3 dtc make; do
    command -v "$tool" >/dev/null 2>&1 || {
        echo "ERROR: required tool '$tool' not found." >&2
        echo "       On Ubuntu: sudo apt install gcc-aarch64-linux-gnu \\" >&2
        echo "                  python3 dtc make" >&2
        exit 1; }
done

# The submodules must be checked out.  We check for a platform-specific path
# so an uninitialized (empty) submodule directory is caught with a clear hint.
[ -f "$TF/plat/zte/zx279133/platform.mk" ] || {
    echo "ERROR: submodule ZX279133-TF-A is not checked out." >&2
    echo "       Run: git submodule update --init    (NOT --recursive)" >&2
    exit 1; }
[ -f "$UB/arch/arm/mach-zx279133/Kconfig" ] || {
    echo "ERROR: submodule ZX279133-U-Boot is not checked out." >&2
    echo "       Run: git submodule update --init    (NOT --recursive)" >&2
    exit 1; }

# ---- build TF-A BL31 ----------------------------------------------------
echo "==> [1/3] Building TF-A BL31 (PLAT=zx279133)"
if [ "${CLEAN:-0}" = "1" ]; then
    rm -rf "$TF/build"
fi
make -C "$TF" CROSS_COMPILE="$CROSS_COMPILE" PLAT=zx279133 bl31 -j"$JOBS"
BL31="$TF/build/zx279133/release/bl31.bin"
[ -f "$BL31" ] || { echo "ERROR: $BL31 was not produced" >&2; exit 1; }

# ---- build U-Boot SPL + proper -----------------------------------------
echo "==> [2/3] Building U-Boot (zx279133_defconfig)"
if [ "${CLEAN:-0}" = "1" ]; then
    make -C "$UB" distclean >/dev/null 2>&1 || true
fi
make -C "$UB" CROSS_COMPILE="$CROSS_COMPILE" zx279133_defconfig
make -C "$UB" CROSS_COMPILE="$CROSS_COMPILE" -j"$JOBS"
SPL="$UB/spl/u-boot-spl.bin"
PROPER="$UB/u-boot.bin"
[ -f "$SPL" ]    || { echo "ERROR: $SPL was not produced" >&2; exit 1; }
[ -f "$PROPER" ] || { echo "ERROR: $PROPER was not produced" >&2; exit 1; }

# ---- assemble -----------------------------------------------------------
echo "==> [3/3] Assembling bootloader.bin"
python3 "$HERE/tools/assemble_image.py" "$OUT" \
    --spl "$SPL" --bl31 "$BL31" --proper "$PROPER"

echo "==> Done: $OUT"