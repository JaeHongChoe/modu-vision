"""Every place that asks which label is good, with its answer to one question: can it take a photo as good while a miss
stands on it? A new caller fails here until somebody has answered for it (R145)."""
import ast

from backend.tests.test_stored_misses_2026_12_24 import ROOT, callers

NAMES = {"normal_names", "project_normal_classes", "normal_label"}

CALLERS = {
    "asks the record of misses, or its photos carry the mark of the record": """
        api/v2/automatic_training.py:candidates
        api/v2/designation.py:_keep_misses_of
        api/v2/unseen_comparison.py:roles
        api/v2/enhancement_audit.py:cohort
        api/v2/evidence_units.py:_good
        api/v2/inspection_region.py:evaluation_answers
        api/v2/label_requests.py:_changes_between
        api/v2/label_requests.py:is_good
        api/v2/label_requests.py:keep_all_found_misses
        api/v2/label_requests.py:refuse_good_class
        api/v2/model_manifests.py:compare_later
        api/v2/missed_evidence.py:_found
        api/v2/missed_evidence.py:keep_misses
        api/v2/missed_evidence.py:mistake_kinds
        api/v2/missed_evidence.py:shows_defect
        api/v2/missed_evidence.py:trainable
        api/v2/splits.py:held_out_outlook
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
        api/v2/explanations.py:result_photos
        api/v2/inspection.py:crossed_good_classes
        api/v2/inspection.py:_classification_roles
        api/v2/inspection.py:policy_view
        api/v2/inspection_region.py:check_approval
        api/v2/label_queue.py:Model
        api/v2/packages.py:metadata
        api/v2/routes.py:_field_policy
        api/v2/routes.py:_predict_from
        api/v2/training_options.py:_model_good_classes""",
    "reads the rows of an evaluation stored with a model by class name, not the photos of today": """
        api/v2/input_index.py:_made
        api/v2/classification_assessment.py:read
        api/v2/designation.py:_preview_photo_counts
        api/v2/designation.py:classification_training
        api/v2/designation.py:summarize
        api/v2/evaluation_charts.py:_classification
        api/v2/routes.py:_validation_policy""",
    "reads or keeps the name of the good label, no photo": """
        api/v2/classification_gate.py:unlearned_defect
        api/v2/designation.py:_end_taken_names
        api/v2/field_learning.py:send_candidate
        api/v2/inspection_region.py:_normal_changed
        api/v2/pass_line.py:before_default
        api/v2/pass_line.py:before_training
        api/v2/label_names.py:apart
        api/v2/label_names.py:is_good
        api/v2/label_names.py:keep_aliases
        api/v2/label_names.py:names_of
        api/v2/label_names.py:of_others
        api/v2/label_names.py:others
        api/v2/label_names.py:present
        api/v2/label_names.py:theirs
        api/v2/label_names.py:unshared
        api/v2/later_results.py:_good_names
        api/v2/missed_evidence.py:_good_names
        api/v2/missed_evidence.py:keep_found
        api/v2/missed_evidence.py:require_all_read
        api/v2/model_use.py:listed
        api/v2/report_tables.py:model_rows
        api/v2/routes.py:_brief_roles
        api/v2/routes.py:_delete_label
        api/v2/routes.py:_patch_project
        api/v2/routes.py:_project_view
        api/v2/routes.py:_roles
        api/v2/label_pairing.py:_relabel
        api/v2/pass_holds.py:_make
        api/v2/pass_holds.py:_rename
        api/v2/missed_evidence.py:recorded_label
        api/v2/missed_evidence.py:names_in_use
        api/v2/search_jobs.py:_role_changed
        api/v2/store.py:leaves_good_role_behind
        api/v2/store.py:normal_names
        api/v2/store.py:rename_label
        api/v2/verdict.py:project_normal_classes
        assistant/api.py:install
        assistant/write_preview.py:_label_change""",
}


def test_every_reader_of_the_good_label_has_an_answer_for_a_missed_defect():
    found = callers(lambda call, path: getattr(call, "id", getattr(call, "attr", None)) in NAMES)
    assert found == {name for names in CALLERS.values() for name in names.split()}


def called(node):
    return getattr(node.func, "id", getattr(node.func, "attr", None)) if isinstance(node, ast.Call) else None


def given_settings_alone(function):
    """The readers in this function that are given the settings of a project as ``metadata`` returns them. They know no label
    that only photos have, and ``all_labels`` cannot read them: a search failed by that as soon as the good label had an
    earlier name. ``store.without_photos`` makes a state of them. A name that the function gives ``photos`` itself is one."""
    settings, whole = set(), set()
    for node in ast.walk(function):
        if isinstance(node, ast.Assign) and called(getattr(node.value, "value", node.value)) == "metadata":
            settings.update(ast.unparse(name) for target in node.targets for name in getattr(target, "elts", [target])[:1])
        elif called(node) == "update" and any(word.arg == "photos" for word in node.keywords):
            whole.add(ast.unparse(node.func.value))
    readers = NAMES | {"all_labels", "good_aliases", "names_of", "of_others", "present"}
    for node in ast.walk(function):
        if called(node) in readers:
            for value in node.args:
                if (called(getattr(value, "value", None)) == "metadata"
                        or ast.unparse(value) in settings - whole):
                    yield f"{called(node)}({ast.unparse(value)})"


def test_no_reader_of_the_good_label_is_given_the_settings_alone():
    functions = [(path, node) for path in ROOT.rglob("*.py") if "tests" not in path.parts
                 for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))]
    assert not [f"{path.relative_to(ROOT)}:{node.name}: {found}" for path, node in functions for found in given_settings_alone(node)]

    fell, = ast.parse("""def submit(project, db):
    meta, _ = photo_pages.metadata(db)
    return label_names.good_aliases(meta), store.normal_label(store.metadata(project)[0])""").body
    assert list(given_settings_alone(fell)) == ["good_aliases(meta)", "normal_label(store.metadata(project)[0])"]


def test_a_label_on_photos_alone_does_not_change_the_live_policy():
    from backend.api.v2 import inspection, store

    settings = dict(normal_label="OK", normal_aliases=["Fine"], labels=["OK"])
    current = store.without_photos(settings, {"labels": {"FINE": 3}})
    frozen = dict(normal_label="OK", normal_aliases=[], labels=["OK", "FINE"])
    recipe = dict(task="classification", classes=["OK", "Fine"], policyState=frozen)
    assert not inspection.crossed_good_classes(current, recipe)
    assert inspection.crossed_good_classes(store.without_photos(settings, {}), recipe)


def test_the_log_is_read_once_per_question_and_again_after_a_change(monkeypatch):
    from backend.api.v2 import label_names, store, verdict

    state = dict(photos={}, labels=["B"], normal_label="B", normal_aliases=["A"], labelRenames=[["A", "B"]])
    read, calls = label_names._history, []

    def counted(log):
        calls.append(tuple(map(tuple, log)))
        return read(log)

    monkeypatch.setattr(label_names, "_history", counted)
    with label_names.one_reading():
        assert store.normal_names(state) == ["B", "A"]
        assert verdict.project_normal_classes(["a"], dict(state, labelRenames=[["A", "B"]])) == {"a"}
        assert len(calls) == 1
        state["labelRenames"].append(["A", "C"])
        assert store.normal_names(state) == ["B"]
        assert len(calls) == 2
    with label_names.one_reading():
        assert store.normal_names(state) == ["B"]
        assert len(calls) == 3


def test_a_former_defect_spelling_is_not_the_good_class_in_a_live_or_frozen_policy():
    from backend.api.v2 import label_names, verdict

    live = dict(normal_label="Fine", labels=["Fine", "균열"], photos={}, labelRenames=[["FINE", "균열"]])
    frozen = dict(normal_label="Fine", labels=["Fine", "균열"], photos={}, namesOfOthers=["FINE"])
    assert label_names.of_others(live) == {"FINE"}
    for state in (live, frozen):
        assert verdict.project_normal_classes(["Fine", "FINE"], state) == {"Fine"}
