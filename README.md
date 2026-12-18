# ZX279133 Bootloader

[English](README.md) | [中文](README_zh.md)

[![Build](https://github.com/huxiangjs/ZX279133-Bootloader/actions/workflows/build.yml/badge.svg)](https://github.com/huxiangjs/ZX279133-Bootloader/actions/workflows/build.yml)

Complete bootloader solution for the **ZTE (Sanechips) ZX279133** SoC
(a.k.a. "ZTE 133"). It assembles a single **2 MiB `bootloader.bin`** (the
SPI-NAND `boot` partition image) from a first-stage preloader, a U-Boot SPL,
an ARM Trusted Firmware BL31 (EL3 monitor), and U-Boot proper.

```
boot0  →  U-Boot SPL  →  BL31 (TF-A, EL3)  →  U-Boot proper (EL2)  →  kernel
```

---

## Quick start: prebuilt releases

Most people don't need to build anything: grab `bootloader-<commit-hash>.zip`
from the [Releases page](https://github.com/huxiangjs/ZX279133-Bootloader/releases).
It contains:

| File | What it is |
|---|---|
| `bootloader.bin` | the 2 MiB SPI-NAND `boot` partition image — flash it as described in the Flashing section below |
| `tftp_server_rfc7440.py` | a minimal TFTP server (RFC 7440 windowing) to fetch the image to the board with `tftpboot` |
| `requirements.txt` | dependency list — intentionally empty: the TFTP server is pure Python 3 standard library (`pip install -r requirements.txt` is a no-op, kept for uniformity) |

After downloading, you only ever need one of two flashing paths — both are
written out step by step in the **Flashing** section below:

- **First flash** — the board still runs vendor firmware (or an older copy of
  our bootloader): the image is fetched over **TFTP** from its U-Boot serial
  console. This needs a USB-TTL serial adapter wired to the board's console
  header, shown here:

  ![Board serial console header JM01 (left); the adjacent JM02 carries FS0](images/Serial_Port.png)

  *The board's debug headers: **JM01** (left) is the serial console; the
  adjacent **JM02** (right) carries the FS0 boot-mode pin — it is not the
  console. Wiring, port choice and the complete command sequence are in the
  Flashing section.*

- **Every update after that** — our U-Boot is installed: **hold the reset key
  while powering on the board**, it serves a web updater at
  `http://192.168.1.1/` by itself, and you upload from a browser on the same
  network segment. No serial cable, no host tools.

Building from source is only needed if you want to *modify* the bootloader
(see the Building section).

---

## Flashing the bootloader

`bootloader.bin` is always written to the SPI-NAND **`boot` partition**
(offset `0x0`). Which method applies depends on what the board already runs:

| Situation | Method |
|---|---|
| Board on vendor firmware, or an older copy of our bootloader (serial console available) | **First flash: TFTP** from its U-Boot console |
| Our U-Boot installed, no serial cable wanted | **Web recovery**: hold the reset key at power-on, upload from a browser |
| Updating `kernel` / `dtb` / rootfs | **Web recovery** (any partition), or **serial + TFTP** |
| Completely blank SPI-NAND | hardware SPI-NAND programmer only (write the 2 MiB image to offset `0x0`) |

### Before you start: console, ports, power

**Serial console.** The console header is **JM01** (left in the Quick start
photo); the adjacent **JM02** carries the FS0 boot-mode pin — it is not the
console, leave it alone. Wire a **3.3 V USB-TTL adapter**: adapter RX → board
TX, adapter TX → board RX, GND ↔ GND; **leave VCC unconnected** (the board has
its own 12 V supply). Terminal settings: **115200 8N1**. The prompt is
`ZX279133#` with our bootloader, `=>` with the vendor U-Boot.

**Ethernet ports.** Port map:

| User port | PHY | Speed |
|---|---|---|
| port 1 | external RTL8221B/8226 (**WAN**) | 2.5G |
| ports 2 / 3 / 4 | built-in GEPHY | 1000M |

**Which port to plug into:** the vendor U-Boot brings up only its external
2.5G PHY, so the **first flash must use port 1 (WAN)**. Our U-Boot brings up
all four ports and `autoport` picks whichever has link (the 2.5G WAN is
included as a fallback) — for updates, any port works.

**Power / reset.** 12 V adapter. The reset key doubles as the web-recovery
trigger: held at power-on, the board enters the web updater instead of
booting.

### First flash: TFTP from the existing U-Boot

Precondition: the board boots into *some* U-Boot (vendor or ours). A fully
blank board needs the hardware programmer (table above).

1. **Wire it up.** Serial adapter to the console header, Ethernet cable to
   **port 1 (WAN)** — the vendor U-Boot only answers there — then power on and
   press any key during the countdown to stop autoboot.
2. **Static IP on the PC.** Set a static IPv4 address on the PC's Ethernet
   interface: address **`192.168.1.2`**, mask **`255.255.255.0`** (gateway and
   DNS may stay empty). Ubuntu: Settings → Network → Wired → IPv4 → Manual;
   Windows: network adapter properties → IPv4. (If the PC is *already* on a
   192.168.1.x network through another interface — e.g. Wi-Fi — pick a
   different segment, e.g. 192.168.2.x, and use it consistently on both
   sides.)
3. **Start the TFTP server.** In the unzipped release directory (the one that
   holds `bootloader.bin`):

   ```sh
   sudo python3 tftp_server_rfc7440.py
   ```

   It serves its own directory (zero setup), listens on UDP 69 and needs root.
   If a firewall prompts, allow it (or allow UDP 69).
4. **Fetch and write on the board console** (vendor prompt `=>` shown; with
   our U-Boot the prompt is `ZX279133#`):

   ```
   => setenv ipaddr 192.168.1.1        # board, same segment as the PC
   => setenv serverip 192.168.1.2      # the PC running the TFTP server
   => ping 192.168.1.2                 # optional sanity check
   => tftpboot 0x88000000 bootloader.bin
   => mtd erase boot
   => mtd write boot 0x88000000
   => reset
   ```

   The board runs from DDR after relocation, so rewriting the `boot` partition
   it booted from is safe. `0x88000000` is a standard free DDR scratch
   address.
5. **Verify.** After the reset you should see our banner (`U-Boot 2026.10-…`,
   ending at the `ZX279133#` prompt). The 32 KiB NAND environment slot inside
   the `boot` partition is erased by the write, so the board automatically uses
   the built-in production defaults — nothing to configure. If the `kernel`
   partition is empty or invalid, the boot flow then drops into web recovery
   (`http://192.168.1.1/`) — that is the normal next step: flash
   kernel/dtb/rootfs through it (next subsection).

### Update via web recovery (no serial cable)

Precondition: our U-Boot is installed (vendor firmware has neither the web
recovery nor the reset-key logic).

1. **PC on the same segment**: static `192.168.1.2 / 255.255.255.0` as above;
   Ethernet cable into **any** board port.
2. **Hold the reset key while powering on** (keep holding ~2 s). The board
   boots into recovery mode and serves `http://192.168.1.1/`.
3. **Upload from a browser.** Open `http://192.168.1.1/`, pick the partition
   row (for the bootloader: `boot`), choose the file — the **full erase**
   checkbox switches on automatically once a file is picked (required when
   re-flashing a UBI partition; see the Web firmware updater section) — and
   upload. Progress is real board-side receive+flash progress; the board
   resets exactly once after the last selected partition.
4. **kernel / dtb / rootfs** go through the same page (their own rows; several
   partitions can be selected in one run).

A board whose kernel boot *fails* also lands in web recovery by itself (the
boot command's `|| autoport; httpd` tail), so a bricked kernel is recoverable
without touching the reset key.

### Update kernel / dtb / rootfs via serial + TFTP

The console path — same TFTP server as above; for the browser alternative see
the web recovery subsection:

```
ZX279133# setenv ipaddr 192.168.2.25    # debug segment; keep 192.168.1.x if you prefer
ZX279133# setenv serverip 192.168.2.1
ZX279133# autoport                      # selects the port that has link up

ZX279133# tftpboot 0x88000000 Image     # kernel (raw arm64 Image)
ZX279133# mtd erase kernel              # erase first: clean 0xFF tail
ZX279133# mtd write kernel 0x88000000
```

`mtd` syntax: `mtd read|write|erase <name> <addr> [<off> [<size>]]`. Partition
names come from the default `mtdparts` (table in the next-next section). Always
**erase before writing** so the partition tail stays `0xFF` — that matters for
UBI partitions, where stale leftover blocks break the new image's attach. For
large downloads, enable TFTP windowing for ~5–6× throughput:
`setenv tftpwindowsize 8` — this needs an RFC 7440-capable server;
`tftp_server_rfc7440.py` (in this repo / in the release zip) is one.

### Blank boards and the XMODEM footnote

- **Hardware SPI-NAND programmer** (dev/factory): write the 2 MiB image to
  offset `0x0`.
- **Bootrom serial recovery (XMODEM):** boot0 contains a recovery monitor that
  accepts a full 2 MiB image over the UART (XMODEM-CRC, 115200 8N1; host
  sender: `tools/xmodem_send.py`) and runs it straight from DDR — it does *not*
  write the image back to NAND. Board-verified 2026-12-14: the trigger is
  **not reachable on this board** — the boot-mode strap register (`0x10e10170`)
  is read-only from software, and an erased boot region makes boot0 hang
  silently instead of entering the monitor. The receiver protocol is decoded
  and the sender tool is unit-tested; kept for board revisions where the strap
  pins are accessible.

---

## Web firmware updater (`httpd`)

Reference for the browser-based flashing introduced above. U-Boot proper
carries a minimal HTTP server (`httpd` command, TCP 80) serving a
self-contained web UI:

- Open `http://<board-ip>/` — with the production default environment the
  board is `192.168.1.1`, so a host on that segment opens
  `http://192.168.1.1/`.
- The UI lists every MTD partition (`whole`, `boot`, `kernel`, `dtb`, `ubi`)
  with a file picker; `whole`/`boot` carry DANGER badges and a confirm step.
- A × button beside each file picker removes that partition's chosen file
  again (it is disabled while nothing is chosen, or during a flash run).
- **Full erase (auto-on with a file):** every partition row has a *full erase*
  checkbox that switches on automatically once you pick its file (it starts
  unchecked, so the page never looks like it will wipe every partition up
  front). With it on the **whole** partition is erased — the blocks past the
  uploaded file's end too — not just the blocks the file covers. This is what
  a re-flashed UBI partition needs: leftover old blocks (with their stale
  image_seq counters) break the attach of the newly flashed image. Switch it
  off to erase only the file's blocks (the rest of the partition keeps its
  old data — faster, but leaves a UBI partition unbootable).
- **Multi-partition flashing:** every selected partition is flashed in turn
  and the board resets exactly once after the last one; a failed partition
  aborts the run without resetting, so the board stays on its old image.
- The MAC address (`ethaddr`) can be changed in the UI — applied with
  `saveenv` + reset ("apply MAC only" needs no file).
- Upload progress is real board-side receive+flash progress (the UI polls
  `/api/state`); the file body is streamed into the partition with
  erase-block staging — no large RAM window.

**Entering the web updater:**

| How | When |
|---|---|
| `autoport; httpd` at the `ZX279133#` prompt | manual, from a working U-Boot |
| **Reset key held** at power-on/reset | boot runs `keystate` → `recoverycmd` (`autoport; httpd`) — the recovery web updater |
| **Kernel boot failure** (bad/absent kernel or dtb) | `normalcmd`'s `\|\| autoport; httpd` tail — auto-recovery |

The recovery decision tree lives entirely in the default environment
(`bootcmd`/`keystate`/`recoverycmd`/`normalcmd` — see the table below). The
server handles one connection at a time: while an upload runs, a second
connection is served as a read-only progress probe. Ctrl+C at the serial
console aborts the server and drops to the prompt.

---

## Default environment & MTD partitions

When the NAND environment is blank/invalid, U-Boot falls back to a **built-in
production default environment**:

| Variable | Value |
|---|---|
| `ethaddr` / `eth1addr` / `eth2addr` / `eth3addr` | `00:29:47:00:00:32` / `…:33` / `…:34` / `…:35` — one MAC per port, assigned by eth device seq (eth0 = port 4, eth1 = WAN, eth2 = port 2, eth3 = port 3) |
| `bootcmd` | `if run keystate; then run recoverycmd; else run normalcmd; fi` |
| `keystate` | `gpio input 0 0` — reset key (gpio0.0); its exit status is the pin value: 0 = held, 1 = idle |
| `recoverycmd` | `echo "reset key held: web recovery mode"; autoport; httpd` |
| `normalcmd` | `mtd read kernel 0x88000000; mtd read dtb 0x8A000000; booti 0x88000000 - 0x8A000000 \|\| autoport; httpd` |
| `bootargs` | `console=ttyAMA0,115200n8 rw root=ubi0:rootfs rootfstype=ubifs ubi.mtd=ubi` |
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
| `ubi` | `0x02300000` | 221 MiB | UBIFS rootfs (UBI volume `rootfs`, dynamic; attached by `ubi.mtd=ubi`) |

Notes:

- The root is the **UBI volume** `ubi0:rootfs`, not an mtdblock node: the
  kernel attaches the `ubi` partition by **name** (`ubi.mtd=ubi`, automatic
  UBI attach in a late initcall) and mounts the `rootfs` volume directly
  (read-write, persisted).  The partition must keep the name `ubi` — the
  `ubi.mtd=` parameter references it by name.
- The NAND environment occupies a fixed **32 KiB slot** inside the `boot`
  partition (`0x1c0000`–`0x1e0000`, just before the BL31 slot). The slot is
  **erase-block aligned** (0x20000): `saveenv` erases one full block from
  `0x1c0000`, and `nand_erase_opts()` rejects any non-block-aligned offset —
  the old `0x1d8000` value failed saveenv with "Attempt to erase non
  block-aligned data" (board-measured). Flashing
  `bootloader.bin` leaves that slot erased, so a freshly flashed board
  automatically uses the **built-in production defaults** (no `env default -a -f`
  needed).
- The boot decision tree is **pure env logic** (no code): reset key **held** at
  power-on → `recoverycmd` (web recovery: `autoport` + `httpd`, see the
  flashing section); idle → `normalcmd`, whose `|| autoport; httpd` tail also
  catches **kernel boot failure** (`booti` returns non-zero on a bad/absent
  image). Ctrl+C on the recovery `httpd` ends the boot flow at the prompt.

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
| `0x36000` | U-Boot proper | 1.54 MiB | ~670 KiB | `0x89000000` (PIE — see note) |
| `0x1c0000` | NAND environment | 32 KiB (fixed, erase-block aligned) | — | — (read/written by U-Boot) |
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

## Building

### Build environment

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

### Build steps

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
| `images/` | README images (serial console header photo) |

---

## U-Boot features

**Networking**

- 3× built-in **1000BASE-X GEPHY** (SGMII; user ports 2/3/4) on MDIO0.
- 1× external **2.5G WAN** (RTL8221B/8226, 2.5GBASE-X via the internal
  uni-serdes; user port 1) on MDIO1.
- `autoport` — auto-selects the port that has link (GE first, 2.5G WAN as
  fallback).
- `tftpboot` (RFC 7440 windowing supported), `ping`, `dhcp`, `mii`, `mdio`.
- `httpd` — minimal HTTP server + built-in web UI for browser-based firmware
  updates (see the Flashing section).

**Boot / kernel**

- `booti` (raw arm64 `Image`), `bootm`, raw-initrd support.
- SPL loads BL31 + proper from SPI-NAND; BL31 provides PSCI SMP (dual-core).
- Reset-key + boot-failure **web recovery** — a pure-env boot decision tree
  (`bootcmd`/`keystate`/`recoverycmd`/`normalcmd`; see the environment table).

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