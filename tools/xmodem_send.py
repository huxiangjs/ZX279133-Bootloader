#!/usr/bin/env python3
"""XMODEM-CRC sender for the ZX279133 bootrom serial-recovery path.

The boot0 first stage contains a recovery monitor: when the NAND boot
fails (corrupted/erased boot region) or the boot-mode strap selects the
recovery mode, it receives a full image over the UART with XMODEM and
runs it straight from DDR — it does NOT write the image back to NAND.
On this (non-secure) board the monitor is fully automatic: no console
prompt, it just polls the line with 'C' until a packet arrives.

Receiver facts (decoded from boot0, RE §14.6):
  * polls with 'C' (0x43) — standard XMODEM "CRC mode" request;
  * accepts SOH (128 B, checksum) and STX (1024 B, CRC) packets;
  * block numbers wrap at 8 bits (accepts expected and expected-1);
  * per-byte wait ~2 s; corrupt packet -> NAK + retry;
  * EOT -> ACK + "OK", then it jumps into the received image
    (received at 0x87fe0000, jump target 0x88000000 = image + 0x20000,
    so the phase-2 part of the image lands exactly on the jump target).

Usage:
  sudo python3 xmodem_send.py bootloader.bin [--port /dev/ttyUSB0]
                                [--baud 115200] [--soh]

Send the FULL 2 MiB boot-partition image (boot0 + SPL + BL31 + proper).
The board must already be in the recovery monitor (console shows
"xmodem receive at 0x87fe0000" and 'C' polling on the line); this tool
syncs on the 'C' polls.  At 115200 8N1 a 2 MiB image takes ~3 minutes
with STX (1 KiB) packets.

Zero dependencies: raw termios + select (no pyserial).
"""
import argparse
import os
import select
import sys
import termios
import time

SOH = 0x01
STX = 0x02
EOT = 0x04
ACK = 0x06
NAK = 0x15
CAN = 0x18
CRC_MODE = ord('C')          # receiver's packet request byte

# XMODEM CRC-16 table (poly 0x1021, init 0x0000, MSB-first)
def _crc16_table():
    tbl = []
    for i in range(256):
        crc = i << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if (crc & 0x8000) else (crc << 1)
            crc &= 0xFFFF
        tbl.append(crc)
    return tbl

CRC_TABLE = _crc16_table()


def crc16(data):
    crc = 0
    for b in data:
        crc = ((crc << 8) & 0xFFFF) ^ CRC_TABLE[((crc >> 8) ^ b) & 0xFF]
    return crc


def open_serial(port, baud):
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
    attrs = termios.tcgetattr(fd)
    # Python's termios has no cfsetispeed/cfsetospeed — set the baud via
    # the cflag bit-OR (the board needs 115200 8N1, raw, no echo).
    baud_flag = getattr(termios, "B%d" % baud, None)
    if baud_flag is None:
        raise SystemExit("unsupported baud: %d" % baud)
    attrs[0] = 0                                  # iflag: none
    attrs[1] = 0                                  # oflag: none (raw)
    attrs[2] = (attrs[2] & ~termios.CBAUD) | baud_flag | termios.CREAD | termios.CLOCAL
    attrs[3] = (attrs[3] & ~(termios.CSIZEMASK | termios.PARENB | termios.CSTOPB)
                | termios.CS8)                    # 8N1
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    termios.tcflush(fd, termios.TCIOFLUSH)        # drop stale RX backlog
    return fd


def read_byte(fd, timeout):
    """Read one byte, or None on timeout."""
    r, _, _ = select.select([fd], [], [], timeout)
    if not r:
        return None
    data = os.read(fd, 1)
    return data[0] if data else None


def write_all(fd, buf):
    off = 0
    while off < len(buf):
        off += os.write(fd, buf[off:])


def make_packet(idx, blksize, payload):
    """XMODEM packet: SOH/STX + blk + ~blk + data + CRC16."""
    blk = (idx % 255) + 1
    start = STX if blksize == 1024 else SOH
    body = bytes([blk, (~blk) & 0xFF]) + payload
    c = crc16(body)
    return bytes([start]) + body + bytes([(c >> 8) & 0xFF, c & 0xFF])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", help="full boot image to send (e.g. bootloader.bin)")
    ap.add_argument("--port", default="/dev/ttyUSB0")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--soh", action="store_true",
                    help="use 128-byte SOH packets (default: 1024-byte STX)")
    ap.add_argument("--retries", type=int, default=8,
                    help="max resends per packet (default 8)")
    args = ap.parse_args()

    data = open(args.image, "rb").read()
    blksize = 128 if args.soh else 1024
    npkts = (len(data) + blksize - 1) // blksize
    print("image: %s (%d bytes) -> %d %s-byte packets on %s @ %d"
          % (args.image, len(data), npkts,
             "SOH" if args.soh else "STX", args.port, args.baud))

    fd = open_serial(args.port, args.baud)
    t_start = time.monotonic()
    sent = 0
    idx = 0
    try:
        # --- sync: wait for the receiver's 'C' poll -------------------
        print("waiting for XMODEM 'C' polls (board must be in the "
              "bootrom recovery monitor)...")
        synced = False
        t_sync = time.monotonic()
        while time.monotonic() - t_sync < 15.0:
            b = read_byte(fd, 1.0)
            if b == CRC_MODE:
                synced = True
                break
            if b is not None:
                print("  (line byte 0x%02x — ignored, waiting for 'C')" % b)
        if not synced:
            raise SystemExit("no 'C' polls within 15 s — is the board in "
                             "recovery? (expect 'xmodem receive at "
                             "0x87fe0000' on its console)")
        print("synced on 'C' — sending")

        # --- packet loop ----------------------------------------------
        while idx < npkts:
            off = idx * blksize
            payload = data[off:off + blksize]
            if len(payload) < blksize:
                payload += b"\x1a" * (blksize - len(payload))  # SUB pad
            pkt = make_packet(idx, blksize, payload)

            retries = 0
            while True:
                write_all(fd, pkt)
                # wait for ACK; consume stray 'C'/NAK re-polls
                t_pkt = time.monotonic()
                acked = False
                while time.monotonic() - t_pkt < 3.0:
                    b = read_byte(fd, 0.5)
                    if b == ACK:
                        acked = True
                        break
                    if b == NAK:
                        break            # corrupt -> resend below
                    if b == CAN:
                        raise SystemExit("receiver sent CAN — aborted")
                    # 'C' or anything else: keep waiting for the ACK
                if acked:
                    break
                retries += 1
                if retries > args.retries:
                    raise SystemExit("packet %d: no ACK after %d retries"
                                     % (idx + 1, retries))
                # resend: re-sync on a 'C' poll first if one shows up
                t_rs = time.monotonic()
                while time.monotonic() - t_rs < 3.0:
                    b = read_byte(fd, 0.5)
                    if b == CRC_MODE:
                        break

            sent += 1
            idx += 1
            if sent % max(1, npkts // 8) == 0 or sent == npkts:
                el = time.monotonic() - t_start
                print("  %4d/%d packets (%3d%%)  %.1fs  %.1f KiB/s"
                      % (sent, npkts, sent * 100 // npkts, el,
                         sent * blksize / el / 1024 if el > 0 else 0))

        # --- EOT -------------------------------------------------------
        for _ in range(4):
            write_all(fd, bytes([EOT]))
            t_eot = time.monotonic()
            got_ack = False
            while time.monotonic() - t_eot < 3.0:
                b = read_byte(fd, 0.5)
                if b == ACK:
                    got_ack = True
                    break
                if b == NAK:
                    break            # resend EOT
            if got_ack:
                break
        else:
            raise SystemExit("no ACK for EOT")

        el = time.monotonic() - t_start
        print("DONE: %d bytes in %d packets, %.1fs, %.1f KiB/s — the board "
              "should now print OK and boot the received image"
              % (sent * blksize, sent, el, sent * blksize / el / 1024))
        return 0
    finally:
        os.close(fd)


if __name__ == "__main__":
    sys.exit(main())