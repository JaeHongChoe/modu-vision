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

from .designation import router as designation_router
router.include_router(designation_router)

from .drift import router as drift_router
router.include_router(drift_router)
from backend.api.v2.inspection_folders import router as inspection_folder_router
router.include_router(inspection_folder_router)
from backend.api.v2.copy_records import router as copy_record_router
router.include_router(copy_record_router)

from backend.api.v2.home_summary import router as home_router
from backend.api.v2.region_drafts import router as draft_router
router.include_router(home_router)
from backend.api.v2.training_history import router as training_history_router
router.include_router(training_history_router)
router.include_router(draft_router)

from backend.api.v2.smartlabel import router as smartlabel_router
from backend.api.v2 import smartlabel_transfer
router.include_router(smartlabel_router)

from backend.api.v2.explanations import router as explanation_router, inspection_router as inspection_explanation_router
router.include_router(explanation_router)
router.include_router(inspection_explanation_router)

from backend.api.v2.label_queue import router as label_queue_router
router.include_router(label_queue_router)

from .operations_status import router as operations_status_router
router.include_router(operations_status_router)
from .operation_trends import router as operation_trends_router
router.include_router(operation_trends_router)
from .routing_forecast import router as routing_forecast_router
router.include_router(routing_forecast_router)
from .calibration import router as calibration_router; router.include_router(calibration_router)


from .evaluation_charts import router as evaluation_charts_router
router.include_router(evaluation_charts_router)

from .alert_mail import router as alert_mail_router; router.include_router(alert_mail_router)


from .photo_tiles import router as photo_tiles_router; router.include_router(photo_tiles_router)


from backend.api.v2.photo_tags import router as photo_tags_router
router.include_router(photo_tags_router)
from backend.api.v2.photo_work import router as photo_work_router
router.include_router(photo_work_router)


from . import defect_book, label_quality
router.include_router(label_quality.router); router.include_router(defect_book.router)


from .acceleration import router as acceleration_router
router.include_router(acceleration_router)


from .training_curves import router as training_curves_router
router.include_router(training_curves_router)

from .model_timing import router as model_timing_router
router.include_router(model_timing_router)
from .server_clock import router as server_clock_router; router.include_router(server_clock_router)

from .server_setup import router as server_setup_router
router.include_router(server_setup_router)
from .server_certificate import router as server_certificate_router; router.include_router(server_certificate_router)
from .server_care import router as server_care_router
router.include_router(server_care_router)
from .upgrade_comparisons import router as upgrade_comparisons_router
router.include_router(upgrade_comparisons_router)

from .photo_pixels import router as photo_pixels_router; router.include_router(photo_pixels_router)
from .anomaly_flagged import router as anomaly_flagged_router; router.include_router(anomaly_flagged_router)

from .label_drafts import router as label_drafts_router; router.include_router(label_drafts_router)

from .label_requests import router as label_requests_router; router.include_router(label_requests_router)
from .label_undo import router as label_undo_router; router.include_router(label_undo_router)

from .inspection_region import router as inspection_region_router; router.include_router(inspection_region_router)

from .line_response import router as line_response_router; router.include_router(line_response_router)
from .line_originals import router as line_originals_router; router.include_router(line_originals_router)
from .evaluation_sheets import router as evaluation_sheets_router; router.include_router(evaluation_sheets_router)

from .unseen_comparison import router as unseen_router
router.include_router(unseen_router)
