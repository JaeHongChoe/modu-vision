"""Private runtime state publication and owned process lifecycle control."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import tempfile
import threading

from backend.engine.file_replace import replace_file  # Windows: waits out a reader of the file
from backend.engine.process_isolation import session_isolation  # noqa: F401  (re-exported for existing callers)

_REGISTRY_LOCK=threading.Lock()
_THREAD_LOCKS={}
_LOCAL=threading.local()

@contextmanager
def runtime_state_lock(root, *, filename="runtime_lifecycle.lock"):
    """Reject concurrent mutations; nested calls on the owning thread reenter."""
    root=Path(root).resolve();path=root/filename;key=str(path)
    with _REGISTRY_LOCK:lock=_THREAD_LOCKS.setdefault(key,threading.RLock())
    if not lock.acquire(blocking=False):raise ValueError('This runtime already has a lifecycle operation')
    depths=getattr(_LOCAL,'depths',None)
    if depths is None:depths={};_LOCAL.depths=depths
    if key in depths:
        depths[key]+=1
        try:yield
        finally:depths[key]-=1;lock.release()
        return
    handle=None;held=False
    try:
        if path.is_symlink():raise ValueError('Runtime lifecycle lock is linked')
        flags=os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0)
        handle=os.fdopen(os.open(path,flags,0o600),'r+b')
        try:
            if os.name=='nt':
                import msvcrt
                if os.fstat(handle.fileno()).st_size==0:handle.write(b'0');handle.flush()
                handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:raise ValueError('This runtime already has a lifecycle operation') from exc
        held=True;depths[key]=1
        yield
    finally:
        depths.pop(key,None)
        if held:
            if os.name=='nt':
                handle.seek(0);msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)
            else:
                import fcntl
                fcntl.flock(handle.fileno(),fcntl.LOCK_UN)
        if handle is not None:handle.close()
        lock.release()


def private_json_bytes(value):
    """Exact bytes written by the private disk protocol, distinct from wire JSON."""
    return json.dumps(value,allow_nan=False).encode('utf-8')

def atomic_private_json(path,value):
    path=Path(path)
    if path.is_symlink():raise ValueError('Runtime state file is linked')
    descriptor,name=tempfile.mkstemp(prefix='.'+path.name+'-',suffix='.tmp',dir=path.parent)
    temporary=Path(name)
    try:
        with os.fdopen(descriptor,'w',encoding='utf-8') as writer:
            json.dump(value,writer,allow_nan=False);writer.flush();os.fsync(writer.fileno())
        temporary.chmod(0o600);replace_file(temporary,path)
    finally:temporary.unlink(missing_ok=True)


def command_sha256(arguments):
    return hashlib.sha256(json.dumps(arguments).encode()).hexdigest()
