#!/usr/bin/env python3
"""Minimal TFTP server with RFC 7440 windowsize support (for download demo).

Handshake (matches U-Boot net/tftp.c):
  RRQ(opts: blksize/timeout/tsize/windowsize) -> OACK(blksize, windowsize)
  -> client ACK 0 -> server sends DATA in windows of `windowsize` blocks,
  waiting for the ACK of the last block of each window.  A final block
  shorter than blksize signals EOF.

Usage:
  sudo python3 tftp_server_rfc7440.py [root_dir]

  Listens on UDP :69 (needs root).  root_dir defaults to the directory
  this script lives in — unpack a release zip and run the script from
  that directory and the files next to it (e.g. bootloader.bin) are
  served directly, no setup needed.  Pass a different directory as
  argv[1] to override.

Design notes (hard-won, 2026-12-09 debugging session — read before
reverting anything):
  * Each RRQ is served in its own daemon thread.  The original
    single-threaded loop blocked up to RETRY_MAX*1.5s (~60s) per stalled
    transfer and stopped answering new RRQs while stuck — subsequent
    tests then showed "0 blocks received" board-side stalls that were
    pure server artifacts, and overlapping transfers produced phantom
    "port mismatch" tcpdump readings.  ALWAYS restart the server fresh
    before each board test; never trust a server that logged a
    "give up waiting ACK" within the last minute.
  * Timestamps are elapsed-seconds-since-start (monotonic), NOT wall
    clock: the old wall-clock % 100000 wrapped every ~27.7h and made
    log lines look non-monotonic (misattributed restarts).
  * RRQ parsing assumes the U-Boot/RFC layout filename\\0 mode\\0 opts...:
    options are paired starting at parts[2], so a hand-rolled client that
    omits the mode field gets its options silently misparsed (fell into
    this during the 2026-12-09 smoke test — OACK came back 512/win1).
  * Success marker: a "DONE <file>: ... (server side)" line with small
    dt and no preceding "give up" lines; board-side marker is
    "Bytes transferred = <size>".  One board tftp command can be
    re-delivered by the serial line producing several transfers — the
    first usually succeeds, later ones in the same boot can fail
    (fabric state — this NPPT fabric is one-port-per-boot).
"""
import socket, struct, os, sys, time, threading

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = sys.argv[1] if len(sys.argv) > 1 else SCRIPT_DIR
PORT = 69
BLKSIZE_MAX = 1468          # U-Boot CONFIG_TFTP_BLOCKSIZE ceiling
WINDOW_MAX = 64
RETRY_MAX = 40

_T0 = time.monotonic()


def log(msg):
    sys.stdout.write("%8.3f %s\n" % (time.monotonic() - _T0, msg))
    sys.stdout.flush()


def parse_rrq(data):
    if struct.unpack('>H', data[:2])[0] != 1:
        return None
    parts = data[2:].split(b'\0')
    filename = parts[0].decode('latin-1')
    opts = {}
    i = 2
    while i + 1 < len(parts):
        opts[parts[i].decode('latin-1').lower()] = parts[i + 1].decode('latin-1')
        i += 2
    return filename, opts


def make_oack(blksize, window):
    p = struct.pack('>H', 6)
    p += b'blksize\0' + str(blksize).encode() + b'\0'
    p += b'windowsize\0' + str(window).encode() + b'\0'
    return p


def recv_ack(tid, timeout):
    tid.settimeout(timeout)
    try:
        data, _ = tid.recvfrom(2048)
    except socket.timeout:
        return None
    if len(data) < 4:
        return None
    op = struct.unpack('>H', data[:2])[0]
    if op == 4:
        return struct.unpack('>H', data[2:4])[0]
    if op == 5:
        return -1
    return None


def handle(data, addr, listen):
    parsed = parse_rrq(data)
    if not parsed:
        return
    filename, opts = parsed
    path = os.path.join(ROOT, filename)
    if not os.path.isfile(path):
        listen.sendto(struct.pack('>HH', 5, 1) + b'File not found\0', addr)
        log("RRQ %s: not found" % filename)
        return
    fsize = os.path.getsize(path)
    blk = int(opts.get('blksize', '512'))
    blk = max(8, min(blk, BLKSIZE_MAX))
    win = int(opts.get('windowsize', '1'))
    win = max(1, min(win, WINDOW_MAX))

    tid = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    tid.bind(('', 0))
    tid.sendto(make_oack(blk, win), addr)

    total = (fsize + blk - 1) // blk
    if fsize % blk == 0:
        total += 1                      # final empty block signals EOF
    with open(path, 'rb') as f:
        # wait for ACK 0 (U-Boot confirms the OACK); proceed on timeout too
        recv_ack(tid, 2.0)
        t0 = time.time()
        b = 1
        sent = 0
        while b <= total:
            wend = min(b + win - 1, total)
            payload_last = b''
            for x in range(b, wend + 1):
                f.seek((x - 1) * blk)
                pay = f.read(blk)
                tid.sendto(struct.pack('>HH', 3, x & 0xffff) + pay, addr)
                sent += 1
                if x == wend:
                    payload_last = pay
            b = wend + 1
            retries = 0
            while retries < RETRY_MAX:
                ack = recv_ack(tid, 1.5)
                if ack == (wend & 0xffff):
                    break
                if ack is not None and ack > (wend & 0xffff) and wend < 0x10000:
                    break
                if ack is None:
                    retries += 1
                    tid.sendto(struct.pack('>HH', 3, wend & 0xffff) + payload_last, addr)
                # ack < wend (dup/old): keep waiting
            else:
                log("give up waiting ACK %d" % wend)
                break
        dt = time.time() - t0
        rate = (sent * blk) / dt / 1e6 if dt > 0 else 0
        log("DONE %s: %d bytes, %d blocks, win=%d blk=%d, %.2fs, %.2f MB/s (server side)"
            % (filename, fsize, total, win, blk, dt, rate))
    tid.close()


def _worker(data, addr, srv):
    try:
        handle(data, addr, srv)
    except Exception as e:
        log("ERROR: %r" % (e,))


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(('0.0.0.0', PORT))
    log("TFTP(RFC7440) server listening on :%d root=%s (threaded)" % (PORT, ROOT))
    while True:
        data, addr = srv.recvfrom(2048)
        # Each transfer in its own thread: a stalled transfer (waiting for
        # ACKs) must not block the listen loop, or subsequent RRQs go
        # unanswered and look like board-side stalls.
        threading.Thread(target=_worker, args=(data, addr, srv),
                         daemon=True).start()


if __name__ == '__main__':
    main()