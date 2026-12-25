"""pytest plug-in: on Linux, a file somebody in this process has open can be neither renamed, replaced nor removed."""
import os
from pathlib import Path

_replace, _unlink = os.replace, os.unlink


def _refuse(*paths):
    names = {os.path.realpath(p) for p in paths}
    for fd in os.listdir("/proc/self/fd"):
        try:
            if os.readlink(f"/proc/self/fd/{fd}") in names:
                error = PermissionError(13, "open elsewhere", str(paths[0]))
                error.winerror = 32
                raise error
        except FileNotFoundError:
            pass


def replace(source, target, **kw):
    _refuse(source, target)
    return _replace(source, target, **kw)


def unlink(path, **kw):
    _refuse(path)
    return _unlink(path, **kw)


os.replace, os.unlink = replace, unlink


def _path_unlink(self, missing_ok=False):
    try:
        unlink(self)
    except FileNotFoundError:
        if not missing_ok:
            raise


Path.unlink = _path_unlink
