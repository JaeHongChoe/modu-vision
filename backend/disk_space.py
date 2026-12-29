"""How much of the data disk the server keeps free. Below it, photos, training and sign-in are refused."""
import shutil


def capacity(path):
    total, _, free = shutil.disk_usage(path)
    # Leave space for SQLite and logs even on small volumes; cap the proportional reserve.
    minimum = min(5 * 1024**3, max(256 * 1024**2, total // 50))
    return total, free, minimum
