"""Entry point of the separate supervised dense patch engine."""

import json
import os
from pathlib import Path
import sys
import threading

sys.path.insert(0, str(Path(__file__).resolve().parent))
if __name__ == "__main__":
    import stay_offline
    stay_offline.install()
from dense_patch_fit import fit

if __name__ == "__main__":
    if "--owned" in sys.argv:

        def owner():
            os.read(0, 1)
            os._exit(1)

        threading.Thread(target=owner, daemon=True).start()
    path = Path(sys.argv[1])
    fit(json.loads(path.read_text(encoding="utf-8")), path.parent)
