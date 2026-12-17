# research/pretrain

Continued pretraining of a DINOv2 (or ConvNeXt) backbone on industrial inspection images:
tar shards, a source-mixing sampler with group caps, DINO/iBOT and record-label objectives,
a resumable `torchrun` engine, an evaluation harness that always compares with the starting
backbone, and export with a model card. Design, preregistered rules and measurements:
[docs/research/pretraining-pipeline.md](../../docs/research/pretraining-pipeline.md).

```sh
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # research-only environment
.venv/bin/python -m pytest                                          # unit tests (CPU)
PYTHON=.venv/bin/python bash scripts/smoke_cpu.sh /tmp/pretrain-smoke
```
