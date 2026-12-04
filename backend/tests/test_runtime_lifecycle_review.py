"""Independent lifecycle ownership regressions; launch boundaries are test owned."""
import subprocess
import sys


def test_runtime_state_claim_is_reentrant_and_excludes_a_separate_process(tmp_path):
    from backend.engine.runtime_process_control import runtime_state_lock
    script='from backend.engine.runtime_process_control import runtime_state_lock;import sys\ntry:\n with runtime_state_lock(sys.argv[1]): print("CLAIMED")\nexcept ValueError: print("BUSY")'
    with runtime_state_lock(tmp_path):
        with runtime_state_lock(tmp_path):
            child=subprocess.run([sys.executable,'-c',script,str(tmp_path)],capture_output=True,text=True,timeout=10)
            assert child.returncode==0 and child.stdout.strip()=='BUSY',child.stderr
    child=subprocess.run([sys.executable,'-c',script,str(tmp_path)],capture_output=True,text=True,timeout=10)
    assert child.returncode==0 and child.stdout.strip()=='CLAIMED',child.stderr
