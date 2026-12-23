import os

if os.name == "nt":
    # The inspection server and its fixtures run on Linux.
    collect_ignore = ["test_replay.py", "test_soak.py"]
else:
    from backend.conftest import *  # isolate backend stores for the HTTP integration test
