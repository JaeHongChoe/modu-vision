"""Synthetic JPEG only. Time the complete decode call, including JPEG decompression."""
from statistics import median
from time import perf_counter

from part_code import decode
from test_part_code import photo


def measure():
    for size in ((960, 540), (1920, 1080)):
        for kind in ("DataMatrix", "QRCode", "Code128", "blank"):
            jpeg = photo(size=size) if kind == "blank" else photo("P-1234", kind=kind, size=size)
            expected = (None, "code_unreadable") if kind == "blank" else ("P-1234", None)
            assert decode(jpeg) == expected
            samples = []
            for _ in range(100):
                start = perf_counter()
                result = decode(jpeg)
                samples.append((perf_counter() - start) * 1000)
                assert result == expected
            print(size, kind, f"n=100 median={median(samples):.2f} ms p95={sorted(samples)[94]:.2f} ms")


if __name__ == "__main__":
    measure()
