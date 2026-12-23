"""Trial instrument, not product code: stands in for the POSIX calls the team server makes, on native Windows only.

It exists to answer "what fails next?" on a hosted Windows machine (docs/research/windows-server-feasibility-2026-12-23.md).
Parts are switched on by name in MV_TRIAL_SHIM (comma separated), so that each run shows which part the server needs:

  fcntl     a module with flock()/ioctl(); a lock on a folder is taken on a file in the temporary folder
  flags     os.O_DIRECTORY, O_NOFOLLOW, O_NONBLOCK, and os.open() of a folder; fsync() of a folder does nothing
  unix      the constant socket.AF_UNIX (bind then fails with OSError, which the product already accepts)
  dirfd     dir_fd=/folder descriptors for open, stat, mkdir, unlink, rename ..., os.fwalk, shutil.rmtree
  ids       os.geteuid()/getuid() return 0, the owner that os.stat() reports on Windows
  share     a new temporary file may be deleted while it is open (as on Linux)
  fsync     fsync() of a file that was opened for reading only: the same file is opened again for writing first

It is not a proposal for the product: it does not reproduce the protection against a folder that is swapped during use.
"""
import ctypes
import errno
import hashlib
import msvcrt
import os
import shutil
import stat
import sys
import tempfile
import threading
import types
from ctypes import wintypes

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateFileW.restype = wintypes.HANDLE
k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD,
                            wintypes.DWORD, wintypes.HANDLE]
k32.GetFinalPathNameByHandleW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD]
INVALID = wintypes.HANDLE(-1).value

DIRECTORY, NOFOLLOW, NONBLOCK, CLOEXEC = 0x100000, 0x200000, 0x400000, 0x800000
OURS = DIRECTORY | NOFOLLOW | NONBLOCK | CLOEXEC
real = types.SimpleNamespace(**{name: getattr(os, name) for name in (
    "open", "close", "fsync", "stat", "lstat", "mkdir", "unlink", "remove", "rmdir", "rename", "replace", "link",
    "access", "listdir", "scandir", "utime", "chmod", "readlink", "symlink")}, rmtree=shutil.rmtree,
    disk_usage=shutil.disk_usage)
folders = {}          # descriptor -> path at the time it was opened
held = {}             # descriptor of a locked folder -> descriptor of the lock file
guard = threading.RLock()
active = set()         # the parts in use


def path_of(fd):
    """Where the open folder is now, asked from its handle."""
    if fd in folders:
        text = ctypes.create_unicode_buffer(32768)
        if k32.GetFinalPathNameByHandleW(msvcrt.get_osfhandle(fd), text, 32768, 0):
            value = text.value
            return value[4:] if value.startswith("\\\\?\\") and not value.startswith("\\\\?\\UNC") else value
        return folders[fd]
    raise OSError(errno.ENOTDIR, "not a folder descriptor", str(fd))


def at(path, fd):
    if isinstance(path, int):
        return path_of(path) if path in folders else path
    if fd is None:
        return path
    path = os.fspath(path)
    return path if os.path.isabs(path) else os.path.join(path_of(fd), path)


def open_(path, flags, mode=0o777, *, dir_fd=None):
    place = at(path, dir_fd)
    if flags & NOFOLLOW and os.path.islink(place):
        raise OSError(errno.ELOOP, "link refused", str(place))
    if os.path.isdir(place) and not flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT):
        handle = k32.CreateFileW(os.path.abspath(place), 0x80, 7, None, 3, 0x02000000, None)
        if handle == INVALID:
            raise ctypes.WinError(ctypes.get_last_error())
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY)
        with guard:
            folders[fd] = os.path.abspath(place)
        return fd
    if flags & DIRECTORY:
        if not os.path.exists(place):
            raise FileNotFoundError(errno.ENOENT, "no such folder", str(place))
        raise NotADirectoryError(errno.ENOTDIR, "not a folder", str(place))
    if "share" in active and flags & os.O_CREAT and flags & os.O_EXCL and flags & os.O_RDWR:
        handle = k32.CreateFileW(os.path.abspath(place), 0xC0000000, 7, None, 1, 0x80, None)
        if handle == INVALID:
            raise ctypes.WinError(ctypes.get_last_error())
        return msvcrt.open_osfhandle(handle, os.O_RDWR | os.O_BINARY)
    # Without O_BINARY the C runtime changes line ends and stops at 0x1A.
    return real.open(place, flags & ~OURS | (0 if flags & 0x4000 else os.O_BINARY), mode)


def close_(fd):
    with guard:
        folders.pop(fd, None)
        lock = held.pop(fd, None)
    if lock is not None:
        real.close(lock)
    real.close(fd)


def fsync_(fd):
    if fd in folders and "flags" in active:
        return None
    try:
        return real.fsync(fd)
    except OSError as exc:
        if exc.errno != errno.EBADF or "fsync" not in active:
            raise
    text = ctypes.create_unicode_buffer(32768)
    if not k32.GetFinalPathNameByHandleW(msvcrt.get_osfhandle(fd), text, 32768, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    again = real.open(text.value, os.O_RDWR | os.O_BINARY)
    try:
        real.fsync(again)
    finally:
        real.close(again)


class Overlapped(ctypes.Structure):
    _fields_ = [("a", ctypes.c_void_p), ("b", ctypes.c_void_p), ("low", wintypes.DWORD), ("high", wintypes.DWORD),
                ("event", wintypes.HANDLE)]


k32.LockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                           ctypes.POINTER(Overlapped)]
k32.UnlockFileEx.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                             ctypes.POINTER(Overlapped)]


def make_fcntl():
    module = types.ModuleType("fcntl")
    module.LOCK_SH, module.LOCK_EX, module.LOCK_NB, module.LOCK_UN = 1, 2, 4, 8

    def flock(file, operation):
        fd = file if isinstance(file, int) else file.fileno()
        if fd in folders:
            if operation & 8:
                lock = held.pop(fd, None)
                if lock is not None:
                    real.close(lock)
                return
            name = hashlib.sha256(os.path.normcase(path_of(fd)).encode()).hexdigest()
            place = os.path.join(tempfile.gettempdir(), "mv-trial-locks")
            os.makedirs(place, exist_ok=True)
            lock = held.get(fd)
            if lock is None:
                lock = real.open(os.path.join(place, name), os.O_RDWR | os.O_CREAT | os.O_BINARY, 0o600)
                held[fd] = lock
            fd = lock
        handle = msvcrt.get_osfhandle(fd)
        # One byte far behind the end: a Windows lock refuses reads of the locked bytes.
        where = Overlapped(None, None, 0, 0x7FFFFFFF, None)
        if operation & 8:
            k32.UnlockFileEx(handle, 0, 1, 0, ctypes.byref(where))
            return
        wanted = (2 if operation & 2 else 0) | (1 if operation & 4 else 0)
        if not k32.LockFileEx(handle, wanted, 0, 1, 0, ctypes.byref(where)):
            code = ctypes.get_last_error()
            if code in (33, 997):
                raise BlockingIOError(errno.EAGAIN, "locked by another process")
            raise ctypes.WinError(code)

    def ioctl(*_):
        raise OSError(errno.ENOTTY, "no clone of file contents on this file system")

    module.flock, module.ioctl = flock, ioctl
    return module


def install(parts):
    active.update(parts)
    if "fsync" in parts:
        os.fsync = fsync_
    if "flags" in parts:
        os.O_DIRECTORY, os.O_NOFOLLOW, os.O_NONBLOCK, os.O_CLOEXEC = DIRECTORY, NOFOLLOW, NONBLOCK, CLOEXEC
        os.open, os.close, os.fsync = open_, close_, fsync_
    if "fcntl" in parts:
        sys.modules["fcntl"] = make_fcntl()
    if "unix" in parts:
        import socket
        if not hasattr(socket, "AF_UNIX"):
            socket.AF_UNIX = 1
    if "ids" in parts:
        os.geteuid = os.getuid = lambda: 0
    if "dirfd" in parts:
        install_dirfd()


def install_dirfd():
    def one(name, follow=False):
        original = getattr(real, name)

        def call(path, *args, dir_fd=None, **kw):
            kw.pop("effective_ids", None)
            if name == "access":
                kw.pop("follow_symlinks", None)
            return original(at(path, dir_fd), *args, **kw)
        call.__name__ = name
        setattr(os, name, call)
        os.supports_dir_fd.add(call)
        return call

    for name in ("stat", "lstat", "mkdir", "unlink", "remove", "rmdir", "access", "utime", "chmod", "readlink"):
        one(name)

    def two(name):
        original = getattr(real, name)

        def call(source, target, *args, src_dir_fd=None, dst_dir_fd=None, **kw):
            return original(at(source, src_dir_fd), at(target, dst_dir_fd), *args, **kw)
        call.__name__ = name
        setattr(os, name, call)
        os.supports_dir_fd.add(call)

    for name in ("rename", "replace", "link"):
        two(name)

    def listing(name):
        original = getattr(real, name)

        def call(path=".", *args):
            return original(at(path, None), *args)
        setattr(os, name, call)
        os.supports_fd.add(call)

    listing("listdir")
    listing("scandir")
    os.supports_dir_fd.add(os.open)
    os.supports_fd.add(os.stat)
    os.supports_follow_symlinks.update({os.stat, os.access, os.link})
    os.supports_effective_ids.add(os.access)
    os.fchmod = lambda fd, mode: None

    def fwalk(top=".", topdown=True, onerror=None, *, follow_symlinks=False, dir_fd=None):
        try:
            fd = os.open(top, os.O_RDONLY | DIRECTORY | (0 if follow_symlinks else NOFOLLOW), dir_fd=dir_fd)
        except OSError as exc:
            if onerror:
                onerror(exc)
            return
        try:
            names, dirs, files = os.listdir(fd), [], []
            for name in names:
                try:
                    folder = stat.S_ISDIR(os.stat(name, dir_fd=fd, follow_symlinks=follow_symlinks).st_mode)
                except OSError:
                    continue
                (dirs if folder else files).append(name)
            if topdown:
                yield top, dirs, files, fd
            for name in dirs:
                for here, *rest in fwalk(name, topdown, onerror, follow_symlinks=follow_symlinks, dir_fd=fd):
                    yield os.path.join(top, here), *rest
            if not topdown:
                yield top, dirs, files, fd
        finally:
            os.close(fd)

    os.fwalk = fwalk

    def rmtree(path, *args, dir_fd=None, **kw):
        return real.rmtree(at(path, dir_fd), *args, **kw)

    rmtree.avoids_symlink_attacks = True
    shutil.rmtree = rmtree
    shutil.disk_usage = lambda path: real.disk_usage(at(path, None))
