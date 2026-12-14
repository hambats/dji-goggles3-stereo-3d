#!/usr/bin/env python3
"""
g3jps.py - reference sender for the DJI Goggles 3 stereoscopic 3D display.

Takes a side-by-side (SBS) stereo JPEG - left eye in the left half, right eye in
the right half - tags it as a stereo pair (injects the `_JPSJPS_` APP3 segment),
wraps it in the `G3VF` transport record, and streams it over TCP to a receiver
that implements the contract in docs/STEREO-3D-REFERENCE.md (e.g. `g3view --listen`
reached through `adb forward tcp:PORT tcp:PORT`).

Pure Python 3 standard library. No dependencies.

Accepted SBS sizes (see the reference):
  2560x720   native per-eye, copied 1:1 (sharpest)
  1920x1080  half-width, each half scaled to 1280x720

Examples:
  # loop a stereo JPEG at the 3D panel rate until Ctrl-C (panels return to 2D on exit)
  python3 g3jps.py --host 127.0.0.1 --port 5800 --loop stereo.jpg

  # send a single stereo frame
  python3 g3jps.py --port 5800 stereo.jpg

  # send an ordinary (untagged) 2D JPEG, e.g. to force the goggles back to 2D
  python3 g3jps.py --port 5800 --no-tag plain.jpg
"""

import argparse
import socket
import struct
import sys
import time

G3VF_MAGIC = b"G3VF"
FMT_JPEG = 0x4745504A  # "JPEG"

# A conventional JPS APP3 segment. The receiver only requires the leading
# `_JPSJPS_` tag at offset 6; the trailing block follows the .JPS stereo-JPEG
# convention (block length 4, type=stereoscopic, layout=side-by-side L|R) so the
# tagged file is also a valid stereo JPEG for ordinary viewers.
_JPS_PAYLOAD = b"_JPSJPS_" + bytes([0x00, 0x04, 0x01, 0x02])
# APP3 segment length field covers the 2 length bytes + payload (big-endian).
_JPS_APP3 = b"\xFF\xE3" + struct.pack(">H", 2 + len(_JPS_PAYLOAD)) + _JPS_PAYLOAD


def already_tagged(jpg: bytes) -> bool:
    return (len(jpg) > 16 and jpg[0] == 0xFF and jpg[1] == 0xD8
            and jpg[2] == 0xFF and jpg[3] == 0xE3 and jpg[6:14] == b"_JPSJPS_")


def tag_stereo(jpg: bytes) -> bytes:
    """Insert the JPS APP3 segment right after SOI, unless already present."""
    if jpg[:2] != b"\xFF\xD8":
        raise ValueError("not a JPEG (no FF D8 start-of-image marker)")
    if already_tagged(jpg):
        return jpg
    return jpg[:2] + _JPS_APP3 + jpg[2:]


def jpeg_dimensions(jpg: bytes):
    """Return (width, height) by walking JPEG markers to the SOF. Stdlib only."""
    i = 2  # skip SOI
    n = len(jpg)
    while i + 9 < n:
        if jpg[i] != 0xFF:
            i += 1
            continue
        marker = jpg[i + 1]
        # standalone markers with no length: RSTn, SOI, EOI, TEM, fill
        if marker in (0x01, 0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        seg_len = struct.unpack(">H", jpg[i + 2:i + 4])[0]
        # SOF0..SOF15 carry dimensions, except DHT(C4) DAC(CC) and SOF defined
        # markers C8 (JPG). Frame markers: C0-C3, C5-C7, C9-CB, CD-CF.
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                      0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height = struct.unpack(">H", jpg[i + 5:i + 7])[0]
            width = struct.unpack(">H", jpg[i + 7:i + 9])[0]
            return width, height
        i += 2 + seg_len
    raise ValueError("could not find a start-of-frame marker in the JPEG")


def g3vf_record(payload: bytes, width: int, height: int, fmt: int = FMT_JPEG) -> bytes:
    # magic(4) + width(u16) + height(u16) + fmt(u32) + bytes(u32), little-endian
    header = G3VF_MAGIC + struct.pack("<HHII", width, height, fmt, len(payload))
    return header + payload


def main() -> int:
    ap = argparse.ArgumentParser(description="DJI Goggles 3 stereo 3D reference sender")
    ap.add_argument("jpeg", help="side-by-side stereo JPEG (2560x720 or 1920x1080)")
    ap.add_argument("--host", default="127.0.0.1", help="receiver host (default 127.0.0.1)")
    ap.add_argument("--port", type=int, default=5800, help="receiver TCP port (default 5800)")
    ap.add_argument("--loop", action="store_true", help="resend the frame continuously until Ctrl-C")
    ap.add_argument("--fps", type=float, default=59.912382,
                    help="pacing when looping (default 59.912382, the 3D panel rate)")
    ap.add_argument("--no-tag", action="store_true",
                    help="send as an ordinary 2D JPEG (do not add the stereo tag)")
    args = ap.parse_args()

    try:
        with open(args.jpeg, "rb") as f:
            jpg = f.read()
    except OSError as e:
        print(f"error: cannot read {args.jpeg}: {e}", file=sys.stderr)
        return 1

    try:
        width, height = jpeg_dimensions(jpg)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    if not args.no_tag:
        if (width, height) not in ((2560, 720), (1920, 1080)):
            print(f"warning: {width}x{height} is not a documented SBS size "
                  f"(2560x720 or 1920x1080); the receiver may show it as flat 2D.",
                  file=sys.stderr)
        try:
            jpg = tag_stereo(jpg)
        except ValueError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1

    record = g3vf_record(jpg, width, height)
    mode = "2D (untagged)" if args.no_tag else "stereo pair"
    print(f"{args.jpeg}: {width}x{height} {mode}, {len(record)} bytes/frame "
          f"-> {args.host}:{args.port}")

    try:
        with socket.create_connection((args.host, args.port), timeout=10) as s:
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            if not args.loop:
                s.sendall(record)
                print("sent 1 frame.")
                return 0
            period = 1.0 / args.fps if args.fps > 0 else 0.0
            next_t = time.monotonic()
            frames = 0
            try:
                while True:
                    s.sendall(record)
                    frames += 1
                    next_t += period
                    dt = next_t - time.monotonic()
                    if dt > 0:
                        time.sleep(dt)
                    elif dt < -period:
                        next_t = time.monotonic()  # fell behind; resync
            except KeyboardInterrupt:
                print(f"\nstopped after {frames} frames. Closing the stream returns "
                      f"the goggles to 2D.")
                return 0
    except OSError as e:
        print(f"error: connection to {args.host}:{args.port} failed: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
