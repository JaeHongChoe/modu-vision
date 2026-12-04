# Pilot model-family matrix

Status: source contract review, 2026-11-14. **Current candidate packaged execution, physical target qualification, human usability and customer quality are pending for every family.** The catalog sets `quality_approved=False` throughout.

## Shared execution boundaries

The [catalog](../backend/engine/model_catalog.py) is authoritative for prerequisites, detected devices, missing dependencies and stages. Selection does not execute work. CPU/MPS/CUDA availability depends on the actual runtime. Missing dependencies or compatible weights block execution; capability presence is not readiness. DINOv3/YOLO defaults require genuine compatible weights; offline checkpoints require their hashes, with no silent random-weight substitution.

The [folder/JSON CLI and authenticated REST](training-engine-cli-rest.md) expose preparation, training, durable status, evaluation and output artifacts. The [recipe matrix](../backend/engine/execution_recipe.py) declares training, evaluation, prediction and flow for the four listed families. Capture live capabilities for the exact route: catalog architectures and automatic runner search options differ. `remote_training` derives from the loaded runner registry, not the historical definition tuple's boolean; it does not qualify a remote connection/device.

External-label preparation requires explicit nonempty train/val/test partitions; identical bytes cannot cross partitions. Photos alone do not supply truth. The [fixed input-rule editor](training-input-preparation.md) currently supports classification/segmentation; other families retain native preparation paths.

| Catalog family / choices | Purpose and output | Required input and truth | Execution caveats | Current verification |
| --- | --- | --- | --- | --- |
| `classification`: DINOv3 S/B, ResNet18, ConvNeXt tiny, EfficientNet B0 | Image class | Class folders or actual `label`, independent splits | `timm`; automatic runner lists DINOv3 S/B. Forward benchmark excludes pipeline time. | Source contract reviewed; current execution pending. |
| `segmentation`: DINOv3 S/B, U-Net | Pixel classes/region mask | Pixel masks or LabelMe polygons, classes, independent splits | `timm`; automatic runner lists DINOv3 S/B. Check transformed mask alignment; ROI exterior is outside inspection scope. | Source contract reviewed; current execution pending. |
| `detection`: YOLO26n/s, Faster R-CNN | Object boxes, classes, counts | Bboxes or LabelMe/COCO detection truth, independent splits | `ultralytics`; automatic runner lists YOLO26n/s. Imported unlabeled photos need labels, not re-import. Forward benchmark excludes pipeline time. | Source contract reviewed; current execution pending. |
| `anomaly`: PaDiM, PatchCore, DINOv3 synthetic defect | Image anomaly score and anomaly map | Normal-only training; independent normal/defect evaluation truth; masks for area evaluation | PaDiM/PatchCore statistically refit. DINO synthetic initializes weights and needs `timm`, `safetensors`, `huggingface_hub`; real NG is evaluation-only and patch scores are not pixel truth. AUROC requires both normal and defect heldout truth. | Source contract reviewed; method-specific execution pending. |

## Evidence required to update a cell

Retain commit/artifact hash, live capability response, environment/dependencies/device, immutable data/label/split identities, architecture/method and exact route/parameters, job ID and terminal result, model/evaluation hashes, errors and saved-flow records. Record each skipped stage and reason. Source tests, synthetic execution, package smoke, human study and customer evaluation need distinct scope/outcome records.

Sources: [catalog](../backend/engine/model_catalog.py), [recipe stages/adapters](../backend/engine/execution_recipe.py), [core runner controls](../backend/engine/automated_trials.py), [training/label contract](training-engine-cli-rest.md), [input preparation](training-input-preparation.md). See [pilot protocol](pilot-playbook.md) and [blank human record](pilot-session-template.md).
