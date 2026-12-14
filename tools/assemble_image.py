#!/usr/bin/env python3
"""Assemble the ZX279133 2 MiB SPI-NAND `boot` partition image.

This is the final assembly step of `build.sh`: it stitches the four boot
components into the single 2 MiB `bootloader.bin` that the SoC bootrom loads
from the `boot` partition.

Layout (BL31 chain — see README.md / arch/arm/mach-zx279133/spl.c):

  [0x00000 - 0x1FFFF]  boot0 first-stage preloader (boot0/boot0.bin).
                       The first 128 KiB of the original vendor firmware
                       (svn308776), extracted from the board's SPI-NAND
                       flash — see boot0/README.md.  It loads the window
                       [0x20000 .. 0x180000] to DDR 0x88000000 and jumps
                       there; that window is the U-Boot SPL (phase-2 slot).
                       HEADER PATCH: the boot0 header size field at +0x14
                       (a value the bootrom acts on) is rewritten
                       0x0000a000 -> 0x00180000 so it matches the 0x180000
                       window boot0 actually loads.  With the stock 0xa000
                       the bootrom rejects the phase-2 image with
                       "code size bigger than 102KB! stop" and never jumps.
  [0x20000 - 0x36000]   U-Boot SPL (ZX279133-U-Boot/spl/u-boot-spl.bin),
                        linked at SPL_TEXT_BASE 0x88000000, run there by boot0.
                        88 KiB slot.
  [0x36000 - 0x1bffff]  U-Boot proper (ZX279133-U-Boot/u-boot.bin), loaded by
                        the SPL to DDR 0x89000000 (CONFIG_SYS_LOAD_ADDR).  The
                        proper is a PIE image: 0x89000000 is only a temporary
                        landing spot (clear of the SPL at 0x88000000); the
                        proper relocates itself to the top of DDR at runtime
                        (~0x9fe9e000, just below the BL31 window).  ~670 KiB;
                        the rest of the 1.63 MiB slot is zero pad.
  [0x1c0000 - 0x1d7fff] NAND environment — a fixed 32 KiB slot
                        (CONFIG_ENV_OFFSET=0x1c0000 / CONFIG_ENV_SIZE=0x8000 in
                        the U-Boot defconfig).  The slot is ERASE-BLOCK ALIGNED
                        (erasesize 0x20000): U-Boot saveenv erases ENV_RANGE
                        (0x8000) starting at 0x1c0000 — nand_erase_opts()
                        rejects any non-block-aligned offset ("Attempt to erase
                        non block-aligned data"), which is why the env cannot
                        sit at 0x1d8000 (the old value; 0x1d8000 % 0x20000 =
                        0x18000).  Left erased (zero) here, so a freshly
                        flashed board falls back to the built-in default
                        environment; U-Boot saveenv writes it at runtime.  The
                        erase reaches 0x1c0000 + 0x20000 = 0x1e0000, exactly
                        up to the BL31 slot start — no overlap.
  [0x1e0000 - 0x1fffff] BL31 (ZX279133-TF-A/build/zx279133/release/bl31.bin),
                        loaded by the SPL to DDR 0x9ff70000 (the top 576 KiB
                        slot, preserved across kernel boot).  128 KiB slot.

The SPL reads proper/BL31 at the fixed NAND offsets 0x36000/0x1e0000
(arch/arm/mach-zx279133/spl.c: SPL_NAND_OFF_PROPER / SPL_NAND_OFF_BL31) — keep
the two in sync.  The slots are sized so everything fits in the 2 MiB boot
partition: SPL <= 0x16000 (88 KiB), proper <= 0x18a000 (1.54 MiB), env = 0x8000
(32 KiB), BL31 <= 0x20000 (128 KiB).

Usage: assemble_image.py <output.bin> [--spl SPL.bin] [--bl31 BL31.bin]
                         [--proper PROPER.bin]

With no --spl/--bl31/--proper the in-tree submodule build outputs are used.
Every region is verified programmatically before writing; the sha256 of the
result is printed at the end.
"""
import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

BOOT0 = os.path.join(ROOT, "boot0", "boot0.bin")
SPL_DEFAULT = os.path.join(ROOT, "ZX279133-U-Boot", "spl", "u-boot-spl.bin")
BL31_DEFAULT = os.path.join(
    ROOT, "ZX279133-TF-A", "build", "zx279133", "release", "bl31.bin")
PROPER_DEFAULT = os.path.join(ROOT, "ZX279133-U-Boot", "u-boot.bin")

STAGE1 = 0x20000          # boot0 size / SPL NAND offset
PROPER_OFF = 0x36000      # SPL slot end (SPL <= 0x16000 = 88 KiB)
ERASESIZE = 0x20000       # SPI-NAND erase block size (GD5F2GM7UE)
ENV_OFF = 0x1c0000        # proper slot end (proper <= 0x18a000); env slot start
BL31_OFF = 0x1e0000       # env erase end (0x1c0000 + 0x20000); BL31 slot start
IMGSZ = 0x200000          # 2 MiB boot partition

assert ENV_OFF % ERASESIZE == 0, \
    "ENV_OFF must be erase-block aligned (saveenv erases a full block)"
assert BL31_OFF >= ENV_OFF + ERASESIZE, \
    "BL31 slot must start at or after the env erase end"

# boot0 header size field the bootrom acts on.  Stock 0x0000a000 makes the
# bootrom reject the phase-2 image ("code size bigger than 102KB! stop");
# 0x180000 matches the window boot0 loads ([0x20000 .. 0x180000] -> 0x88000000).
BOOT0_SIZE_OFF = 0x14
BOOT0_SIZE_VAL = 0x180000


def main():
    argv = sys.argv[1:]
    positional = []
    spl_path = bl31_path = proper_path = None
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--spl" and i + 1 < len(argv):
            spl_path = argv[i + 1]; i += 2
        elif a == "--bl31" and i + 1 < len(argv):
            bl31_path = argv[i + 1]; i += 2
        elif a == "--proper" and i + 1 < len(argv):
            proper_path = argv[i + 1]; i += 2
        elif a.startswith("--"):
            i += 1                       # unknown flag: skip
        else:
            positional.append(a); i += 1

    if len(positional) != 1:
        print("usage: assemble_image.py <output.bin> [--spl SPL.bin] "
              "[--bl31 BL31.bin] [--proper PROPER.bin]", file=sys.stderr)
        return 2
    out = positional[0]

    spl_path = spl_path or SPL_DEFAULT
    bl31_path = bl31_path or BL31_DEFAULT
    proper_path = proper_path or PROPER_DEFAULT

    boot0 = open(BOOT0, "rb").read()
    if len(boot0) != STAGE1:
        print(f"boot0.bin is {len(boot0)} bytes, expected {STAGE1}",
              file=sys.stderr)
        return 1

    # Rewrite the boot0 header size field the bootrom acts on (stock 0xa000 ->
    # 0x180000) so it matches the phase-2 window boot0 loads; otherwise the
    # bootrom prints "code size bigger than 102KB! stop" and never jumps.
    stock = struct.unpack_from("<I", boot0, BOOT0_SIZE_OFF)[0]
    b0 = bytearray(boot0)
    struct.pack_into("<I", b0, BOOT0_SIZE_OFF, BOOT0_SIZE_VAL)
    boot0 = bytes(b0)
    print(f"boot0 header +0x{BOOT0_SIZE_OFF:x}: "
          f"0x{stock:08x} -> 0x{BOOT0_SIZE_VAL:08x}")

    spl = open(spl_path, "rb").read()
    bl31 = open(bl31_path, "rb").read()
    proper = open(proper_path, "rb").read()

    if STAGE1 + len(spl) > PROPER_OFF:
        print(f"SPL ({len(spl)}) overflows its slot "
              f"(0x{STAGE1:x}..0x{PROPER_OFF:x})", file=sys.stderr)
        return 1
    if PROPER_OFF + len(proper) > ENV_OFF:
        print(f"proper ({len(proper)}) at 0x{PROPER_OFF:x} overflows its slot "
              f"(0x{PROPER_OFF:x}..0x{ENV_OFF:x} — the 32 KiB NAND env slot "
              f"starts at 0x{ENV_OFF:x})", file=sys.stderr)
        return 1
    if BL31_OFF + len(bl31) > IMGSZ:
        print(f"BL31 ({len(bl31)}) at 0x{BL31_OFF:x} overflows its slot "
              f"(0x{BL31_OFF:x}..0x{IMGSZ:x})", file=sys.stderr)
        return 1

    image = bytearray(IMGSZ)
    image[0:STAGE1] = boot0
    image[STAGE1:STAGE1 + len(spl)] = spl
    image[PROPER_OFF:PROPER_OFF + len(proper)] = proper
    image[BL31_OFF:BL31_OFF + len(bl31)] = bl31

    print(f"wrote {out}: {len(image)} bytes "
          f"(stage1={STAGE1} + spl={len(spl)} + proper={len(proper)} "
          f"+ bl31={len(bl31)} + pad)")
    print(f"  spl    @ 0x{STAGE1:06x} (DDR 0x88000000, SPL_TEXT_BASE, run by boot0)")
    print(f"  proper @ 0x{PROPER_OFF:06x} (DDR 0x89000000 load addr; PIE, relocates to top of DDR)")
    print(f"  env    @ 0x{ENV_OFF:06x} (32 KiB NAND env slot, left erased)")
    print(f"  bl31   @ 0x{BL31_OFF:06x} (DDR 0x9ff70000, loaded by SPL)")

    # Programmatic verification before writing.
    img = bytes(image)
    assert img[0:STAGE1] == boot0, "first stage (boot0) mismatch"
    assert img[STAGE1:STAGE1 + len(spl)] == spl, "SPL mismatch"
    assert img[PROPER_OFF:PROPER_OFF + len(proper)] == proper, "proper mismatch"
    assert img[BL31_OFF:BL31_OFF + len(bl31)] == bl31, "BL31 mismatch"
    assert img[ENV_OFF:BL31_OFF] == b"\x00" * (BL31_OFF - ENV_OFF), \
        "NAND env slot must stay erased (zero) in a fresh image"

    with open(out, "wb") as f:
        f.write(img)

    print("sha256:", hashlib.sha256(img).hexdigest())
    return 0


if __name__ == "__main__":
    sys.exit(main())