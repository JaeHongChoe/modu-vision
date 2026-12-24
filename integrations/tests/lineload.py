"""TEMPORARY: keep the disk or the processors of a disposable runner busy."""
import multiprocessing
import os
import sys
import tempfile


def disk(n):
    block = os.urandom(8 << 20)
    with open(os.path.join(tempfile.gettempdir(), f"load-{n}"), "wb", buffering=0) as stream:
        while True:
            stream.seek(0)
            for _ in range(16):
                stream.write(block)
            os.fsync(stream.fileno())


def cpu(n):
    while True:
        sum(range(10 ** 6))


if __name__ == "__main__":
    count = 4 if sys.argv[1] == "disk" else 2 * os.cpu_count()
    workers = [multiprocessing.Process(target=globals()[sys.argv[1]], args=(n,), daemon=True) for n in range(count)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
