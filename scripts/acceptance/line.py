import json
import sys
from pathlib import Path

from modu_line import Client

root, url, image = sys.argv[1:]
client = Client(url, sys.stdin.read().strip(), certificate=str(Path(root) / "tls/server.crt"),
                timeout=8, retries=1)
first = client.inspect_file(Path(image), request_id="acceptance-01")
repeated = client.inspect_file(Path(image), request_id="acceptance-01")
assert first.decision_id and first.decision_id == repeated.decision_id
print(json.dumps({"verdict": first.verdict, "decisionId": first.decision_id,
                  "repeatedDecisionId": repeated.decision_id}))
