"""One disk for tests. Only a test launcher adds this directory to PYTHONPATH."""
from collections import namedtuple
import os
import shutil

_GIB = 1024**3
_Usage = namedtuple("usage", "total used free")
_DISK = _Usage(1000 * _GIB, 400 * _GIB, 600 * _GIB)


def disk_usage(path):
    # Preserve errors for missing or inaccessible paths, and support open directory descriptors.
    os.stat(path)
    return _DISK


def install():
    """For test servers with their own startup hooks or their own sitecustomize."""
    shutil.disk_usage = disk_usage


if __name__ == "sitecustomize":
    install()
