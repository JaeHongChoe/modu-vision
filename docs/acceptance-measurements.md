# Reproducible acceptance measurements

## Scale controls

`scripts/acceptance/scale_and_soak.py` measures an owned 10k/100k metadata-only
SQLite fixture, actual separate large-image decode, host memory/disk, p95 search
and keyset paging. Its durable queue controls exercise duplicates, backpressure
and reopen with REVIEW results and no model execution. Metadata rows are not a
validated photographic dataset, and a short loop is not 72-hour operation.

## Exact CUDA resume

`scripts/acceptance/cuda_resume_control.py` measures a bounded real CUDA model
with optimizer, scheduler, AMP, early-stopping and Python/NumPy/Torch/CUDA RNG
restore. It compares the exact next loss and every state against uninterrupted
execution, and refuses changed recipe identity without altering the checkpoint.
Use an owned GPU reservation and frozen code. This is a component resume control;
it is not a completed Studio AutoDL search, DDP or model-quality evaluation.

## Opening stores from desktop releases

The Linux server opens a committed desktop store using its existing generation pointer. An unfinished cutover or an inconsistent application/database pointer stops startup. Restore a committed backup before restarting. Stop the server before upgrading it.

## Required detector objects and qualified measurement verdicts

Axis-aligned detector nodes may explicitly set `params.object_requirements` to
1–64 unique recorded foreground classes, each with integer `min_count` and an
optional `max_count` (0–1,000,000). They feed the decision directly through
unconditional result edges using `any_defect_is_ng`. Completed trained detector
boxes that pass confidence filtering are counted across the selected input ROIs.
Overlapping input ROIs can count one physical object more than once; these are
box counts, not a physical-object deduplication guarantee.

Missing/excess counts produce NG without fabricating an image region. Per-class
counts and bounds remain in `execution_steps[].count_rule_results`, including
zero. Missing vocabulary, unsupported routes and invalid bounds are refused.
Untrained output cannot satisfy the count rule, and incomplete execution retains
REVIEW (or the explicit conservative NG policy). The actual YOLO GUI training
scenario checks rule editing, stored draft/reopen and both count outcomes.

A physical-unit threshold without a recorded calibration reference and verified
acquisition cannot produce a qualified measurement verdict: the crop and default
flow outcome are REVIEW, and the viewer uses original pixel values with a clear
notice. Historical raw arithmetic remains preserved as evidence.

Selected ROI/model subgraphs are saved and remapped through the actual Chrome
and development Electron UI. Their boundary ports require explicit wiring;
insertion does not activate a saved execution version.
