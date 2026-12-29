"""Which gate kept automatic pass closed in the finished walks of the recheck-burden study, and how far each was from opening.

  python scripts/research/gate_open/gates.py WALKS-DIR        reads the stored summaries only; runs nothing
"""
import json
import sys
from pathlib import Path

ZERO_MISS, STORED = 97, 30
print("unit|variant|test defects|test defects at the pass line|test defects called good|stored gate|confirmed defect photos|"
      "units before exclusions|field evidence defects|field missed|field needed|field gate|other hold|would open")
for path in sorted(Path(sys.argv[1]).glob("*.json")):
    if path.name.endswith("-rows.json"):
        continue
    r = json.loads(path.read_text(encoding="utf-8"))
    # Without a confirmed batch only the stored evaluation can be read.
    e = r.get("evidence") or dict(stored=r["forecast"]["stored"], held=True)
    s, f = e.get("stored") or {}, e.get("field") or {}
    stem = path.stem.removeprefix(r["unit"] + "-")
    print(r["unit"], stem, s.get("defects"), s.get("missed"), s.get("misclassifiedDefects"), "open" if s.get("met") else "closed",
          e.get("confirmedDefectPhotos"), e.get("defectUnits"), f.get("confirmed"), f.get("missed"), f.get("needed"),
          "open" if f.get("met") else "closed", e.get("holdReason"), "held" if e.get("held") else "open", sep="|")
