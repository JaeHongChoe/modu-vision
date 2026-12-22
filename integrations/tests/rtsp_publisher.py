"""Publish an RTSP stream made from the repository's sample photos, each frame stamped with its index.

The index is drawn as 24 black or white blocks along the top edge (20 bits of index, 4 bits of
check), large enough to survive H.264 and JPEG compression. The moment each frame is handed
to the encoder is appended to a log as "index monotonic-seconds", so a test can tell when a
delivered frame was made. CLOCK_MONOTONIC is shared by every process on the host.

usage: python rtsp_publisher.py FFMPEG URL h264|mjpeg FPS LOG
The ffmpeg encoder is restarted whenever it exits (for example when the RTSP server restarts).
"""
from pathlib import Path
import subprocess
import sys
import time

import numpy as np
from PIL import Image

WIDTH, HEIGHT, BLOCK, BITS = 640, 480, 20, 24
PHOTOS = Path(__file__).resolve().parents[2] / "backend" / "api" / "v2" / "sample_photos"


def stamp(image, index):
    value = (index & 0xFFFFF) << 4 | (index % 13)
    out = image.copy()
    out[:BLOCK + 4] = 128
    for bit in range(BITS):
        on = (value >> (BITS - 1 - bit)) & 1
        out[2:2 + BLOCK, bit * BLOCK + 2:(bit + 1) * BLOCK + 2] = 255 if on else 0
    return out


def read_stamp(rgb):
    """Index from a decoded frame (HxWx3 uint8), or None when the check bits disagree."""
    grey = np.asarray(rgb, dtype=np.float64).mean(axis=2)
    value = 0
    for bit in range(BITS):
        x = bit * BLOCK + 2 + BLOCK // 2
        cell = grey[2 + BLOCK // 2 - 4:2 + BLOCK // 2 + 4, x - 4:x + 4]
        value = value << 1 | int(cell.mean() > 128)
    index, check = value >> 4, value & 0xF
    return index if index % 13 == check else None


def photos():
    files = sorted(PHOTOS.glob("*/*.png"))
    return [np.asarray(Image.open(f).convert("RGB").resize((WIDTH, HEIGHT))) for f in files]


def encoder(ffmpeg, url, codec, fps):
    # RTP carries JPEG with the standard Huffman tables and two quantization tables (RFC 2435).
    video = (["-c:v", "libopenh264", "-b:v", "3M", "-g", str(fps), "-pix_fmt", "yuv420p"] if codec == "h264"
             else ["-c:v", "mjpeg", "-q:v", "3", "-huffman", "default", "-force_duplicated_matrix", "1",
                   "-pix_fmt", "yuvj420p"])
    return subprocess.Popen([ffmpeg, "-hide_banner", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                             "-s", f"{WIDTH}x{HEIGHT}", "-r", str(fps), "-i", "pipe:0", *video,
                             "-f", "rtsp", "-rtsp_transport", "tcp", url], stdin=subprocess.PIPE)


def main():
    ffmpeg, url, codec, fps, log = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), Path(sys.argv[5])
    images = photos()
    index = 0
    process = encoder(ffmpeg, url, codec, fps)
    period = 1 / fps
    next_at = time.monotonic()
    with log.open("a", encoding="utf-8") as handle:
        while True:
            if process.poll() is not None:
                time.sleep(.3)
                process = encoder(ffmpeg, url, codec, fps)
            frame = stamp(images[index % len(images)], index)
            now = time.monotonic()
            try:
                process.stdin.write(frame.tobytes())
                process.stdin.flush()
            except (BrokenPipeError, OSError):
                process.kill()
                continue
            handle.write(f"{index} {now:.6f}\n")
            handle.flush()
            index += 1
            next_at += period
            time.sleep(max(0.0, next_at - time.monotonic()))
            if next_at < time.monotonic() - 1:
                next_at = time.monotonic()


if __name__ == "__main__":
    main()
