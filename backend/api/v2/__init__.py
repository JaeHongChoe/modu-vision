"""The /api/v2 facade for the new web frontend. See docs/rebuild/api-v2.md for the contract."""
from backend.api.v2.errors import ApiV2Error, install_error_handlers
from backend.api.v2.routes import router
from backend.api.v2.scope import is_collection_path, path_project_id

__all__ = ["ApiV2Error", "install_error_handlers", "is_collection_path", "path_project_id", "router"]

from backend.api.v2.access import router as access_router
router.include_router(access_router)

from backend.api.v2.packages import router as package_router
router.include_router(package_router)
from backend.api.v2.inspection import router as inspection_router
router.include_router(inspection_router)

from backend.api.v2.prelabel import router as prelabel_router
router.include_router(prelabel_router)

from backend.api.v2.ocr_family import router as ocr_router
router.include_router(ocr_router)

from backend.api.v2.label_exchange import router as label_import_router
from backend.api.v2.label_export import router as label_export_router
router.include_router(label_import_router)
router.include_router(label_export_router)

from backend.api.v2.lifecycle import router as lifecycle_router
router.include_router(lifecycle_router)

from backend.api.v2.reports import router as report_router
router.include_router(report_router)

from backend.api.v2.line_inference import router as line_router
router.include_router(line_router)

from backend.api.v2.decision_records import router as decision_router
router.include_router(decision_router)

from backend.api.v2.ocr_learning import router as ocr_learning_router
router.include_router(ocr_learning_router)

from backend.api.v2.oriented_family import router as oriented_router
router.include_router(oriented_router)
from backend.api.v2.oriented_family import conversion_router
router.include_router(conversion_router)
from backend.api.v2.server_queue import router as queue_router
router.include_router(queue_router)

from backend.api.v2.synthetic_previews import router as synthetic_router
router.include_router(synthetic_router)

from backend.api.v2.enhancement import router as enhancement_router
from backend.api.v2 import enhancement_audit
router.include_router(enhancement_router)

from .sample_project import router as sample_router
router.include_router(sample_router)

from .review_queue import router as review_router
router.include_router(review_router)

from .field_learning import router as field_router
router.include_router(field_router)

from .drift import router as drift_router
router.include_router(drift_router)
from backend.api.v2.inspection_folders import router as inspection_folder_router
router.include_router(inspection_folder_router)

from backend.api.v2.home_summary import router as home_router
from backend.api.v2.region_drafts import router as draft_router
router.include_router(home_router)
router.include_router(draft_router)

from backend.api.v2.smartlabel import router as smartlabel_router
from backend.api.v2 import smartlabel_transfer
router.include_router(smartlabel_router)

from backend.api.v2.explanations import router as explanation_router
router.include_router(explanation_router)

from backend.api.v2.label_queue import router as label_queue_router
router.include_router(label_queue_router)
