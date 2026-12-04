# SDK and automation integration

Use a saved, checksum-verified full flow package with its exact graph and model
files. A package execution result is distinct from model quality approval or
permission to activate an industrial service.

## Python flow execution

```python
from backend.engine.flow_package_runtime import Executor

executor = Executor('/absolute/package', device='cpu', deadline_ms=30000,
                    cpu_threads=1)
result = executor.execute({'image_path': '/absolute/image.png',
                           'image_id': 'inspection-001'})
```

Import from the delivered package's root. For multiple images, call the same
executor sequentially with each explicit image path and identity; the deadline
applies to each call, including its child initialization. Do not interpret an
exception, timeout or cancelled result as an OK inspection.

## CLI and authenticated services

A delivered inspection package can run without the desktop UI:

```sh
python /absolute/package/run_flow.py --verify-only
python /absolute/package/run_flow.py --image /absolute/image.png --deadline-ms 30000 --output result.json
```

For a sequential batch, supply an explicit JSON manifest:

```json
{"schema":"FlowBatchInput/v1","images":[
  {"image_id":"part-001","image_path":"images/001.png"},
  {"image_id":"part-002","image_path":"images/002.png"}
]}
```

```sh
python /absolute/package/run_flow.py --batch /absolute/batch.json --deadline-ms 30000 --output batch-result.json
```

Paths resolve relative to the input manifest, or may be absolute. Require unique
nonempty image IDs, one to 1000 inputs and a manifest no larger than one MiB.
An optional `sha256` pins each expected input to 64 lowercase hexadecimal
characters. Unknown fields and duplicate keys/IDs fail before execution.
`FlowBatchResult/v1` retains input/package manifest hashes, per-image hashes,
ordered full graph results and summary counts. A missing, unreadable or changed
image becomes REVIEW/error; other inputs continue. A result whose image bytes
change during execution is discarded. Keep inputs stable for the entire batch.
Each image has its own deadline. Exit0 means no execution error or timeout;
exit2 indicates an image error, and exit3 indicates timeout/cancellation when
there is no image error. Inspect each verdict, including REVIEW, before use.
Ctrl+C aborts the batch and reaps its owned active inference process; an
interrupted batch has no completed batch receipt. Re-export older packages to
deliver this command.

The desktop backend's authenticated training CLI/REST engine is documented in
[training-engine-cli-rest.md](training-engine-cli-rest.md), including explicit
source/output paths, background status, cancellation and verified downloads.
Shared-server requests retain project roles; a local CLI does not bypass them.
Use each service's generated OpenAPI schemas for the exact deployed version.
