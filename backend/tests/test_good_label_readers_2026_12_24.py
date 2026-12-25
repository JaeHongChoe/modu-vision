"""Every place that asks which label is good, with its answer to one question: can it take a photo as good while a miss
stands on it? A new caller fails here until somebody has answered for it (R145)."""
from backend.tests.test_stored_misses_2026_12_24 import callers

NAMES = {"normal_names", "project_normal_classes", "normal_label"}

CALLERS = {
    "asks the record of misses, or its photos carry the mark of the record": """
        api/v2/automatic_training.py:candidates
        api/v2/enhancement_audit.py:cohort
        api/v2/inspection_region.py:evaluation_answers
        api/v2/label_requests.py:_changes_between
        api/v2/label_requests.py:is_good
        api/v2/missed_evidence.py:_found
        api/v2/missed_evidence.py:keep_misses
        api/v2/missed_evidence.py:mistake_kinds
        api/v2/missed_evidence.py:shows_defect
        api/v2/missed_evidence.py:trainable
        api/v2/routes.py:_reevaluate
        api/v2/routes.py:_rename_label
        api/v2/routes.py:_training_request
        api/v2/routing_forecast.py:labelled_defects
        api/v2/synthetic_previews.py:_normal_classes
        api/v2/training_options.py:classification_comparison
        api/v2/training_options.py:compare""",
    "reads the good classes of a model for its answers, not the label of a photo": """
        api/v2/acceleration.py:_normal
        api/v2/calibration.py:proposal
        api/v2/inspection.py:_classification_roles
        api/v2/inspection.py:policy_view
        api/v2/inspection_region.py:check_approval
        api/v2/label_queue.py:Model
        api/v2/packages.py:metadata
        api/v2/routes.py:_field_policy
        api/v2/routes.py:_predict_model
        api/v2/training_options.py:_model_good_classes""",
    "reads the rows of an evaluation stored with a model by class name, not the photos of today": """
        api/v2/classification_assessment.py:read
        api/v2/designation.py:_preview_photo_counts
        api/v2/designation.py:classification_training
        api/v2/designation.py:summarize
        api/v2/evaluation_charts.py:_classification
        api/v2/routes.py:_validation_policy""",
    "reads or keeps the name of the good label, no photo": """
        api/v2/inspection_region.py:_normal_changed
        api/v2/label_names.py:good_aliases
        api/v2/label_names.py:keep_aliases
        api/v2/label_names.py:names_of
        api/v2/label_names.py:of_others
        api/v2/label_names.py:others
        api/v2/label_names.py:present
        api/v2/label_names.py:theirs
        api/v2/missed_evidence.py:_good_names
        api/v2/missed_evidence.py:require_all_read
        api/v2/report_tables.py:model_rows
        api/v2/routes.py:_delete_label
        api/v2/routes.py:_patch_project
        api/v2/routes.py:_project_view
        api/v2/routes.py:_roles
        api/v2/store.py:normal_names
        api/v2/store.py:rename_label
        api/v2/verdict.py:project_normal_classes
        assistant/write_preview.py:_label_change""",
}


def test_every_reader_of_the_good_label_has_an_answer_for_a_missed_defect():
    found = callers(lambda call, path: getattr(call, "id", getattr(call, "attr", None)) in NAMES)
    assert found == {name for names in CALLERS.values() for name in names.split()}
