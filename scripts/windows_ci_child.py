"""Windows child-process ownership for the CI test runner."""
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
from backend.engine.process_isolation import session_isolation


class OwnedWindowsChild:
    """Popen's retained process HANDLE plus kill-on-close job owns descendants."""
    def __init__(self,command,*,cwd,env,log_path):
        if os.name!='nt': raise OSError('Owned CI child requires Windows')
        self.api=ctypes.WinDLL('kernel32',use_last_error=True)
        class Basic(ctypes.Structure):
            _fields_=[('per_process_time',ctypes.c_int64),('per_job_time',ctypes.c_int64),('flags',wintypes.DWORD),
                      ('min_working_set',ctypes.c_size_t),('max_working_set',ctypes.c_size_t),('active_process_limit',wintypes.DWORD),
                      ('affinity',ctypes.c_size_t),('priority',wintypes.DWORD),('scheduling',wintypes.DWORD)]
        class IO(ctypes.Structure):
            _fields_=[(name,ctypes.c_uint64) for name in ('read_ops','write_ops','other_ops','read_bytes','write_bytes','other_bytes')]
        class Extended(ctypes.Structure):
            _fields_=[('basic',Basic),('io',IO),('process_memory',ctypes.c_size_t),('job_memory',ctypes.c_size_t),
                      ('peak_process_memory',ctypes.c_size_t),('peak_job_memory',ctypes.c_size_t)]
        self.api.CreateJobObjectW.argtypes=[ctypes.c_void_p,wintypes.LPCWSTR]
        self.api.CreateJobObjectW.restype=wintypes.HANDLE
        self.api.SetInformationJobObject.argtypes=[wintypes.HANDLE,ctypes.c_int,ctypes.c_void_p,wintypes.DWORD]
        self.api.SetInformationJobObject.restype=wintypes.BOOL
        self.api.AssignProcessToJobObject.argtypes=[wintypes.HANDLE,wintypes.HANDLE]
        self.api.AssignProcessToJobObject.restype=wintypes.BOOL
        self.api.TerminateJobObject.argtypes=[wintypes.HANDLE,wintypes.UINT]
        self.api.TerminateJobObject.restype=wintypes.BOOL
        self.api.CloseHandle.argtypes=[wintypes.HANDLE]
        self.api.CloseHandle.restype=wintypes.BOOL
        self.api.CreateEventW.argtypes=[ctypes.c_void_p,wintypes.BOOL,wintypes.BOOL,wintypes.LPCWSTR]
        self.api.CreateEventW.restype=wintypes.HANDLE
        self.api.SetEvent.argtypes=[wintypes.HANDLE]
        self.api.SetEvent.restype=wintypes.BOOL
        self.job=self.api.CreateJobObjectW(None,None)
        if not self.job: raise ctypes.WinError(ctypes.get_last_error())
        value=Extended()
        value.basic.flags=0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        self.process=None
        gate=None
        try:
            if not self.api.SetInformationJobObject(self.job,9,ctypes.byref(value),ctypes.sizeof(value)):
                raise ctypes.WinError(ctypes.get_last_error())
            if Path(log_path).is_symlink(): raise ValueError('CI log is linked')
            gate=self.api.CreateEventW(None,True,False,None)
            if not gate:raise ctypes.WinError(ctypes.get_last_error())
            os.set_handle_inheritable(int(gate),True)
            startupinfo=subprocess.STARTUPINFO()
            startupinfo.lpAttributeList={'handle_list':[int(gate)]}
            child_env=dict(env,MODU_CI_START_HANDLE=str(int(gate)))
            with Path(log_path).open('ab') as log:
                self.process=subprocess.Popen(command,cwd=cwd,env=child_env,stdin=subprocess.DEVNULL,stdout=log,stderr=subprocess.STDOUT,
                    startupinfo=startupinfo,close_fds=True,**session_isolation())
            # The child waits on the inherited event before package/device load,
            # closing the process creation -> job assignment descendant race.
            if not self.api.AssignProcessToJobObject(self.job,int(self.process._handle)):
                self.process.kill()
                self.process.wait(timeout=10)
                raise ctypes.WinError(ctypes.get_last_error())
            if not self.api.SetEvent(gate):
                self.terminate_owned()
                raise ctypes.WinError(ctypes.get_last_error())
        except Exception:
            self.close()
            raise
        finally:
            if gate:self.api.CloseHandle(gate)

    def poll(self): return self.process.poll()
    def terminate_owned(self):
        if not self.api.TerminateJobObject(self.job,1): raise ctypes.WinError(ctypes.get_last_error())
        self.process.wait(timeout=10)
    def close(self):
        if self.job:
            self.api.CloseHandle(self.job)
            self.job=None
