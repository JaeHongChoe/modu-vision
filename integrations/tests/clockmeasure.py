"""TEMPORARY: how often the camera clock check starts over at a steady rate of parts, and for how many parts.

One process plays the camera: it stamps a small packet and sends it over loopback. Another reads it as the
collector's camera worker does (a 5 ms poll, the arrival time taken after the read) and asks collector.Clock.
The packets are small: the figures are those of the scheduler, not of a camera network.

    clockmeasure.py <seconds>
"""
import multiprocessing
import socket
import statistics
import struct
import sys
import time

INTERVALS = (.2, 1, 3, 5, 10)


def camera(port, interval, seconds):
    out, until = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), time.monotonic() + seconds
    n = 0
    while time.monotonic() < until:
        out.sendto(struct.pack("<qd", n, time.monotonic()), ("127.0.0.1", port))
        n += 1
        time.sleep(interval)


def collect(interval, seconds, results):
    from collector import Clock
    from sources import Frame
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("127.0.0.1", 0))
    sock.settimeout(.005)
    sender = multiprocessing.Process(target=camera, args=(sock.getsockname()[1], interval, seconds), daemon=True)
    sender.start()
    clock, lags, first, back, runs, run = Clock(), [], None, 0, [], 0
    until = time.monotonic() + seconds + 1
    while time.monotonic() < until:
        try:
            data = sock.recv(64)
        except TimeoutError:
            continue
        arrived = time.monotonic()
        _, made = struct.unpack("<qd", data)
        before = clock.trusted()
        clock.captured(Frame(arrived=arrived, jpeg=b"", pixel_format="JPEG", device_seconds=made))
        lags.append(arrived - made)
        if clock.trusted():
            if first is None:
                first = len(lags)
            elif run:
                runs.append(run)
            run = 0
        else:
            back += before
            run += first is not None
    if run:
        runs.append(run)
    lags.sort()
    results.put((interval, f"interval={interval} parts={len(lags)} first_judged_part={first} taken_back={back} "
                 f"parts_rechecked_each_time={runs} lag_ms median={statistics.median(lags) * 1000:.1f} "
                 f"p99={lags[int(.99 * (len(lags) - 1))] * 1000:.1f} max={lags[-1] * 1000:.1f}"))


if __name__ == "__main__":
    seconds, results = float(sys.argv[1]), multiprocessing.Queue()
    workers = [multiprocessing.Process(target=collect, args=(interval, seconds, results)) for interval in INTERVALS]
    for worker in workers:
        worker.start()
    for _, line in sorted(results.get(timeout=seconds + 120) for _ in workers):
        print("CLOCK", line, flush=True)
