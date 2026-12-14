# ZX279133 Bootloader

[English](README.md) | [中文](README_zh.md)

Complete bootloader solution for the **ZTE (Sanechips) ZX279133** SoC
(a.k.a. "ZTE 133"). It assembles a single **2 MiB `bootloader.bin`** (the
SPI-NAND `boot` partition image) from a first-stage preloader, a U-Boot SPL,
an ARM Trusted Firmware BL31 (EL3 monitor), and U-Boot proper.

```
boot0  →  U-Boot SPL  →  BL31 (TF-A, EL3)  →  U-Boot proper (EL2)  →  kernel
```

---

## Repository layout

| Path | What it is |
|---|---|
| `boot0/` | Prebuilt first-stage preloader (`boot0.bin`) + its provenance README |
| `ZX279133-U-Boot/` | **Submodule** — U-Boot 2026.10 board layer (SPL + proper) |
| `ZX279133-TF-A/` | **Submodule** — ARM Trusted Firmware v2.16.0 + ZX279133 EL3 platform |
| `build.sh` | One-click build → `bootloader.bin` |
| `tools/assemble_image.py` | Stitches the components into the 2 MiB image |
| `tools/tftp_server_rfc7440.py` | TFTP server with RFC 7440 windowing (fast `tftpboot`) |
| `tools/xmodem_send.py` | Host-side XMODEM sender for the bootrom serial recovery |

---

## Boot chain & memory layout

- **DDR:** 512 MiB at `0x80000000`–`0xA0000000`.
- **boot0** (SoC bootrom loads it from NAND offset 0): initializes PLL / CRPM /
  DDR3, loads the window `[0x20000 … 0x180000]` to DDR `0x88000000` and jumps
  there.
- **U-Boot SPL** (runs at `0x88000000`): reads BL31 and U-Boot proper from fixed
  NAND offsets and loads them into DDR, then hands off to BL31.
- **BL31** (ARM Trusted Firmware, runs at **EL3**, loaded to `0x9ff70000`):
  minimal EL3 monitor providing **PSCI** (SMP `cpu_on`/`cpu_off`,
  `system_reset`/`system_off`) and **GICv3** initialization. Its DDR window is
  aligned with the Linux kernel's `secmon_reserved` (`buffer@9ff70000 +0x90000`).
- **U-Boot proper** (runs at **EL2**, loaded to `0x89000000`, a **PIE** image):
  the full command environment.

---

## `bootloader.bin` layout (2 MiB SPI-NAND `boot` partition)

| NAND offset | Component | Slot (max) | Typical size | Loaded to DDR |
|---|---|---|---|---|
| `0x00000` | boot0 (first stage) | 128 KiB (fixed) | 128 KiB | — (runs from NAND-mapped) |
| `0x20000` | U-Boot SPL | 88 KiB | ~85.6 KiB | `0x88000000` (runs in place) |
| `0x36000` | U-Boot proper | 1.63 MiB | ~670 KiB | `0x89000000` (PIE — see note) |
| `0x1d8000` | NAND environment | 32 KiB (fixed) | — | — (read/written by U-Boot) |
| `0x1e0000` | BL31 (TF-A) | 128 KiB | ~32 KiB | `0x9ff70000` (runs in place, EL3) |

> **U-Boot proper relocates itself.** `0x89000000` is only the temporary load
> address (16 MiB clear of the SPL at `0x88000000`). The proper is a PIE image:
> at runtime it relocates itself to the top of DDR (`relocaddr ≈ 0x9fe9e000`,
> board-verified via `bdinfo`), just below the BL31 window
> (`0x9ff70000`–`0xA0000000`). So the **end of DDR holds U-Boot proper + BL31**;
> after the kernel boots, BL31 is preserved (the kernel's `secmon_reserved`) and
> U-Boot's old space is freed for the kernel.

The SPL reads proper/BL31 at the fixed offsets `0x36000`/`0x1e0000`
(`arch/arm/mach-zx279133/spl.c`), so the layout and the SPL must stay in sync.

> **boot0 header patch:** the build rewrites one boot0 header word at `+0x14`
> (`0x0000a000` → `0x00180000`) so it matches the phase-2 window boot0 loads.
> With the stock value the bootrom rejects the image
> (`code size bigger than 102KB! stop`). See `boot0/README.md`.

---

## Build environment

Tested on:

- **OS:** Ubuntu 22.04 LTS (Jammy). Other distributions work if the toolchain
  matches.
- **Cross toolchain:** `aarch64-linux-gnu-gcc` —
  **GCC 11.4.0** (`Ubuntu 11.4.0-1ubuntu1~22.04.3`), the stock Ubuntu cross-GCC.
- **Other tools:** GNU Make 4.3, Python 3.10, `dtc` (DTC 1.6.1), git.

Install the prerequisites (Ubuntu/Debian):

```sh
sudo apt install gcc-aarch64-linux-gnu device-tree-compiler python3 make git u-boot-tools
```

> The TF-A `contrib/` submodules have been **removed** from the TF-A
> submodule (see `ZX279133-TF-A/contrib/README.md` for the reason and the
> upstream URLs) — this platform's build uses the host toolchain and the
> system `dtc` and references none of them. Recursive submodule updates are
> therefore safe (a no-op inside TF-A).

---

## Building

```sh
git submodule update --init      # NOT --recursive
./build.sh                       # produces ./bootloader.bin
```

`build.sh` builds BL31 (from `ZX279133-TF-A`), then U-Boot SPL + proper (from
`ZX279133-U-Boot`), then assembles `bootloader.bin`. Overrides:

```sh
CROSS_COMPILE=aarch64-linux-gnu- JOBS=12 CLEAN=1 ./build.sh out.bin
```

| Variable | Default | Meaning |
|---|---|---|
| `CROSS_COMPILE` | `aarch64-linux-gnu-` | cross toolchain prefix |
| `JOBS` | `nproc` | parallel jobs |
| `CLEAN=1` | off | force a clean rebuild of both trees |

> **Note:** U-Boot embeds the build timestamp, so the SHA-256 of `bootloader.bin`
> changes on every rebuild even from identical sources. This is normal.

---

## Flashing

### Writing `bootloader.bin` (the `boot` partition)

`bootloader.bin` is written to the SPI-NAND `boot` partition (offset `0x0`).
Methods:

1. **Hardware SPI-NAND programmer** (dev/factory): write the 2 MiB image to
   offset `0x0`.
2. **Bootrom serial recovery (XMODEM):** boot0 contains a recovery monitor
   that accepts a full 2 MiB image over the UART (XMODEM-CRC, 115200 8N1;
   host sender: `tools/xmodem_send.py`) and runs it straight from DDR — it
   does *not* write the image back to NAND. Board-verified 2026-12-14: the
   trigger is **not reachable on this board** — the boot-mode strap register
   (`0x10e10170`) is read-only from software, and an erased boot region makes
   boot0 hang silently instead of entering the monitor. The receiver protocol
   is decoded and the sender tool is unit-tested; kept for board revisions
   where the strap pins are accessible.
3. **From a working U-Boot** (self-flash): `tftpboot` the image then
   `mtd write boot <addr>` — the board runs from DDR, so rewriting the NAND
   `boot` partition is safe.

### Updating kernel / dtb / rootfs with U-Boot + TFTP

This step builds on the flashed bootloader — it applies once the board already
boots into U-Boot (it is the field/production update path, not an alternative
to writing `bootloader.bin`):

```sh
# 1. network: board IP + TFTP server IP, then pick the port that has link
ZX279133# setenv ipaddr 192.168.2.25
ZX279133# setenv serverip 192.168.2.1
ZX279133# autoport                       # selects the GE port with link up

# 2. load an image from the TFTP server into DDR
ZX279133# tftpboot 0x88000000 Image      # kernel (raw arm64 Image)

# 3. erase + write the target MTD partition
ZX279133# mtd erase kernel
ZX279133# mtd write kernel 0x88000000
```

`mtd` syntax: `mtd read|write|erase <name> <addr> [<off> [<size>]]`. Partition
names come from the default `mtdparts` (below). For large downloads, enable TFTP
windowing for ~5–6× throughput: `setenv tftpwindowsize 8` — this needs an
RFC 7440-capable server; `tools/tftp_server_rfc7440.py` (in this repo) is one.

---

## Default environment & MTD partitions

When the NAND environment is blank/invalid, U-Boot falls back to a **built-in
production default environment**:

| Variable | Value |
|---|---|
| `ethaddr` | `00:29:47:00:00:32` |
| `bootcmd` | `mtd read kernel 0x88000000; mtd read dtb 0x8A000000; booti 0x88000000 - 0x8A000000` |
| `bootargs` | `console=ttyAMA0,115200n8 root=/dev/mtdblock4 rootfstype=ubifs` |
| `bootdelay` | `1` |
| `ipaddr` / `serverip` | `192.168.1.1` / `192.168.1.2` |
| `mtdids` | `nand0=spi-nand0` |
| `mtdparts` | see below |

**MTD partition table** (SPI-NAND, 256 MiB):

| Partition | Offset | Size | Notes |
|---|---|---|---|
| `whole` | `0x00000000` | 256 MiB | entire chip |
| `boot` | `0x00000000` | 2 MiB | `bootloader.bin` |
| `kernel` | `0x00200000` | 32 MiB | raw arm64 `Image` |
| `dtb` | `0x02200000` | 1 MiB | board device tree |
| `root` | `0x02300000` | 221 MiB | UBIFS rootfs |

Notes:

- `root=/dev/mtdblock4` assumes the **kernel-side** partition table is ordered
  `whole=0, boot=1, kernel=2, dtb=3, root=4` (same as the U-Boot `mtdparts`).
  If the kernel DTB orders them differently, renumber the `root=` node.
- The NAND environment occupies a fixed **32 KiB slot** inside the `boot`
  partition (`0x1d8000`–`0x1e0000`, just before the BL31 slot). Flashing
  `bootloader.bin` leaves that slot erased, so a freshly flashed board
  automatically uses the **built-in production defaults** (no `env default -a -f`
  needed).

---

## U-Boot features

**Networking**

- 3× built-in **1000BASE-X GEPHY** (SGMII; user ports 2/3/4) on MDIO0.
- 1× external **2.5G WAN** (RTL8221B/8226, 2.5GBASE-X via the internal
  uni-serdes; user port 1) on MDIO1.
- `autoport` — auto-selects the GE port that has link.
- `tftpboot` (RFC 7440 windowing supported), `ping`, `dhcp`, `mii`, `mdio`.

**Boot / kernel**

- `booti` (raw arm64 `Image`), `bootm`, raw-initrd support.
- SPL loads BL31 + proper from SPI-NAND; BL31 provides PSCI SMP (dual-core).

**Storage**

- SPI-NAND controller (SFC) + SPI-NAND driver with a broad vendor chip table
  (the dev board carries a GigaDevice GD5F2GM7UE, 256 MiB).
- MTD (driver model): `mtd list/read/write/erase/dump`, `mtdparts`, `nand …`.

**Peripherals (driver model)**

| Function | Driver | Command |
|---|---|---|
| GPIO (5 banks × 16) | `zx_gpio` | `gpio` |
| Pin mux (70 pins) | `zx_pinctrl` | `pinmux` |
| Clocks (LSP0/LSP1 CRM) | `zx_clk` | `clk` |
| Resets | `zx_reset` | — |
| Watchdog (4× LSP1, passive) | `zx279133_wdt` | `wdt` |
| LEDs (12, board-VID matched) | `zx279133_leds` + gpio_led | `led` |
| I²C (2 buses) | `zx279133_i2c` | `i2c` |
| PWM (4 channels) | `pwm-zx279133` | `zx_pwm` |
| eFuse / OTP (0x80 B) | `zx279133_efuse` | `zx_efuse` |
| PVT monitor (temp/voltage) | `zx279133_pvt` | `zx_pvt` |
| 2.5G WAN diagnostics | — | `zx2500b` |

**Board / system**

- Board identification by **board-info VID** (six variants); the matching
  configuration is auto-selected.
- Console: `ttyAMA0`, **115200 8N1**, prompt **`ZX279133#`**.
- Production default environment (built-in, see above).

---

## Provenance & licenses

- **boot0** — the first-stage preloader, extracted (first 128 KiB) from the
  original vendor firmware (`svn308776`) of the board's SPI-NAND flash; see
  `boot0/README.md` for source + checksums.
- **ZX279133-TF-A** — ARM Trusted Firmware **v2.16.0** (BSD-3-Clause) with the
  ZX279133 EL3 platform added on top; the baseline commit is a byte-identical
  v2.16.0 snapshot (tag `v2.16.0`).
- **ZX279133-U-Boot** — U-Boot **2026.10** (GPL-2.0-or-later) with the ZX279133
  board layer; the baseline commit is an unmodified v2026.10 snapshot
  (tag `v2026.10-baseline`).

See each submodule's history for the full commit-level provenance.

The files of this repository itself (build scripts, tools, documentation) are
MIT-licensed — see `LICENSE`. The submodules retain their upstream licenses
(noticed above); `boot0/boot0.bin` is vendor firmware (see `boot0/README.md`).