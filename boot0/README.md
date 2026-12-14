# boot0.bin — ZX279133 first-stage preloader

`boot0.bin` is the **first-stage preloader (boot0)** of the ZX279133
(ZTE 133): the SoC bootrom loads it from the `boot` partition of the
SPI-NAND, it performs the PLL / CRPM / DDR3 initialization (printing
`enter bootloader...`), then jumps to the next stage at **file offset 0x20000**
(the U-Boot SPL).

## Provenance

- **Source:** the original vendor firmware (`svn308776`),
  extracted from the board's SPI-NAND flash — the first-stage / `boot` region.
- **What was taken:** the **first 128 KiB** of that firmware (file offset
  `0x00000`–`0x1FFFF`) — the first-stage preloader itself.

## boot0.bin checksums

- **Size:** 131072 bytes (128 KiB = 0x20000)
- **MD5:** `bd4b3ae60cb49d9df8b9e5a26f2d414e`
- **SHA256:** `d4d7a4bf90fc26cc61c76000bb272fac3113c14525ab7119c3d10fbd477231f4`

## Position within the 2 MiB boot image

boot0 is the first region of the assembled `bootloader.bin` (2 MiB, the whole
`boot` partition). Full layout (see the top-level README):

```
[0x00000 – 0x1FFFF]    boot0.bin       (this file — first-stage preloader)
[0x20000 – 0x35FFF]    U-Boot SPL      (phase 2; boot0 loads it to 0x88000000)
[0x36000 – 0x1D7FFF]   U-Boot proper   (SPL loads it to 0x89000000; PIE image)
[0x1D8000 – 0x1DFFFF]  NAND environment (32 KiB fixed slot, left erased)
[0x1E0000 – 0x1FFFFF]  BL31            (EL3 monitor; SPL loads it to 0x9ff70000)
```

The build script patches one boot0 header field: the size word at `+0x14` (which
the bootrom acts on) is rewritten `0x0000a000` → `0x00180000` so it matches the
phase-2 window boot0 actually loads. With the stock `0xa000` the bootrom rejects
the image with `code size bigger than 102KB! stop` and never jumps.