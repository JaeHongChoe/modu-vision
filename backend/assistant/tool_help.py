"""English provider instructions, grouped by the user's current task."""

AREAS = {
    "projects": {
        "v2_capabilities": "Check whether the server offers a bundled practice project.",
        "list_projects": "List projects accessible in this run and return their IDs and task types.",
        "create_project": ("Create a project with the user's name and requested task. Leave unspecified choices at "
                           "their defaults, including viewer access and direction display off. Only propose a "
                           "non-default setting if the user explicitly named that value. Ask if unsure."),
        "get_project": "Get project readiness, photo counts, and the latest model and job IDs.",
        "patch_project": ("Change only the requested project settings after approval. Omit unrequested options. "
                          "A rename alone never enables direction display. A value that makes a pass easier "
                          "is never saved here (a looser reviewThreshold, a higher missRateTarget, a lower targetReviewShare "
                          "or fieldAuditPercent, a longer fieldPendingHours, another normalLabel once one is set or a model "
                          "is trained): a person sets it on its own page, and calling this ends the run with a link. Values that are stored "
                          "already are left out of the change; when none is left, the run ends and nothing is saved."),
        "delete_project": "Delete this project and its contents after approval by a user with project management permission.",
        "home_summary": "List accessible projects with their next action and pending review counts. The numbers of a project in uncounted or stoppedProjects, and of the placesWithoutNumbers, are not known now (not_complete: a part is missing): say so, never zero or nothing to review.",
    },
    "photos": {
        "reserve_import": "Reserve an import job and return its ID for a subsequent upload.",
        "import_photos": "Import user-selected local photos from a server upload handle and return the job result.",
        "list_photos": "Page through photo IDs, label aliases, review state, and split membership.",
        "photo_counts": "Count project photos by label and split.",
        "photo_thumbnail": "Get a server-only handle for a photo thumbnail.",
        "photo_preview": "Get a server-only handle for a larger photo preview.",
        "detection_original": "Get a server-only handle for the original photo.",
        "verify_photos": "Check indexed originals for missing or changed files and report counts.",
        "reindex_photos": "Rebuild the photo index after administrator approval and return the changes.",
        "bulk_move": "Assign selected photo IDs to a different classification label. Give no reason. A photo that a model wrongly called good is not made good here: the run ends with a link to the page. Give every photo's current revision in revisions (read the photo list first); a stale or missing revision is refused.",
        "patch_photo": "Change a photo's class, split, or grouping metadata. Give no reason. A photo that a model wrongly called good is not made good here: the run ends with a link to the page. A class change names the photo's current revision (read the photo first); a stale or missing revision is refused.",
        "delete_photo": "Delete one project photo and its labels after approval.",
        "delete_photos": "Delete the specified photo IDs and their labels after approval.",
        "create_label": "Create a label in the current project and return the updated label list.",
        "rename_label": "Rename a label and update its references after approval.",
        "delete_label": "Remove an unused label after approval.",
        "photo_search": "Find photos by name, tags, LOT, camera, date, missing fields, import job, or snapshot. Set withIds for IDs and selectionRevision. Use that revision with the same filter for bulk changes.",
        "photo_facets": "Count photos per tag, LOT, camera, missing capture field, import job, and snapshot.",
        "photo_selection_summary": "Summarize the tags and capture fields of selected photo IDs or of a photo filter.",
        "apply_photo_info": "Add or remove tags and set or clear LOT, camera, and capture time for selected photo IDs or a filter with its selectionRevision from photo_search.",
        "list_snapshots": "List named data snapshots with photo and label counts.",
        "create_snapshot": "Record a named snapshot of photos, labels, splits, tags, and capture fields.",
        "snapshot_detail": "Compare a snapshot with the current photos and return added, removed, and changed counts.",
        "delete_snapshot": "Delete a snapshot record after approval; photos and labels are unchanged.",
        "export_snapshot": "Prepare an authenticated CSV download of a snapshot's photo list.",
        "assignable_people": "List the people who can label this project, for assigning photos (team installations only).",
        "assign_photos": "Assign selected photo IDs or a filter with its selectionRevision from photo_search to one labeller, or clear the assignment. To undo an unchanged batch on explicit request, send only its returned undoRevision. Never simulate undo with separate assignments.",
        "exclude_photos": "Exclude photos by ID or by a filter with its selectionRevision from photo_search. This does not delete the files. Use restore_photos to bring them back.",
        "restore_photos": "Put excluded photo IDs back with the same label, split, annotation, and tags.",
        "excluded_photos": "Page through excluded photos with their label, exclusion time, and who excluded them.",
        "excluded_thumbnail": "Get a server-only handle for an excluded photo's thumbnail.",
        "purge_excluded": "Permanently delete excluded photo IDs and their files after approval.",
    },
    "annotations": {
        "put_annotation": "Save the specified detection boxes and review state for a photo.",
        "get_mask": "Read the mask metadata for a photo while keeping mask pixels on the server.",
        "mask_labelme": "Prepare an authenticated LabelMe download for a confirmed mask.",
        "mask_overlay": "Get a server-only handle for a segmentation overlay.",
        "converted_labels": "Preview oriented boxes derived from a photo's existing geometry.",
        "get_prelabel_calibration": "Get a detector's validation calibration and false-box budgets.",
        "start_prelabel": "Calibrate on validation photos when budget is omitted, or generate proposed boxes at the chosen false-box budget.",
        "get_prelabel_photo": "Get a photo's box proposals, version, revision, and human review history.",
        "review_prelabel": "Record the human-selected box review action for a proposal and photo revision after approval.",
        "create_smart_proposal": "Generate an unconfirmed mask from pixel point or box prompts for a photo.",
        "get_smart_proposal": "Get metadata for an unconfirmed mask without transferring mask pixels.",
        "propagate_smart_prompt": "Draft a mask for a target photo using confirmed seed photo IDs.",
        "start_embeddings": "Submit a smart-label feature job for the project after approval. Check embedding_status before reporting completion.",
        "embedding_status": "Get the state and photo counts of a smart-label feature job.",
        "cancel_embeddings": "Request cancellation of the specified running smart-label feature job after approval. Check embedding_status before reporting it stopped.",
        "generate_synthetic_preview": "Generate a local synthetic defect preview from an eligible training photo.",
        "synthetic_asset": "Get a server-only handle for a synthetic preview image or mask.",
    },
    "training": {
        "training_catalogue": "List training recipes, supported options and defaults for the current task.",
        "training_estimate": "Estimate default recipe training duration in seconds.",
        "training_history": "List the project's past trainings and automatic searches with time, kind, result, duration, who started them and a failure cause.",
        "training_curves": "Read the recorded loss and validation scores per epoch of one training run; a search returns one curve per candidate.",
        "model_timing": "Read a model's measured per-photo processing time with the device, photo size and photo count it was measured on.",
        "measure_model_timing": "Measure a model's per-photo processing time on this server now after approval and keep the record with the model.",
        "candidate_training_estimate": "Estimate duration in seconds for a specified set of training options.",
        "training_preflight": "Estimate memory in bytes and check whether a proposed training job fits.",
        "start_training": "Start and track a model training job after approval, using the selected recipe and limits.",
        "get_job": "Get the state and progress of an import, training, search, or prelabel job.",
        "cancel_job": "Request cancellation of the specified background job after approval.",
        "project_models": "List completed model IDs, types, and recorded quality metrics.",
        "search_models": "Train at most the approved candidate count and rank models by validation evidence.",
        "compare_models": (
            "After approval compare the models on their frozen test photos, or validation photos only if no test set exists. "
            "This can evaluate previously unopened test photos. For validation-only requests use project_models instead. "
            "State label mismatches and rank only when rankingAllowed is true. For classifiers give each "
            "model's defects and misclassifiedDefects (불량을 양품으로 오분류) first, then missed "
            "(저장한 판정 기준에서 놓친 불량, pass candidates before any hold). A positive first count "
            "and zero missed means those errors go to review. Unknown is not zero."
        ),
        "activate_model": "Never designates by itself: a person designates the operating model on the model page. Calling it ends the run with a link to that page. Do not promise a designation or an approval for it.",
        "designations": "List who designated which operating model, when, why, and with what validation counts.",
        "designation_preview": "Show what designating a model changes and its validation counts next to the current model's.",
        "describe_model": "Change a model's display name or memo.",
        "delete_model": ("Delete a model's files after administrator approval. A model in operation is not deleted: "
                         "calling this for it ends the run with a link."),
        "model_results": (
            "Open results only when requested. This can run a candidate's first test evaluation. "
            "Use project_models for recorded metrics or validation-only questions. Identify legacy records. Give the split and "
            "evaluationFacts.defects. If available, report evaluationFacts.misclassifiedDefects "
            "(불량을 양품으로 오분류) first, then evaluationFacts.missed (저장한 판정 기준에서 놓친 불량, "
            "pass candidates before any hold). If the first is positive and the second zero, explain "
            "that the criterion routes those errors to review. Missed locations and overcalls are separate. "
            "Unknown is not zero. Use mistakeCount for all mistakes. The list contains at most 100 examples."
        ),
        "evaluation_charts": "Read the model's validation score distribution with missed defects, over-rejections and review counts at each threshold, and the photo IDs behind each confusion cell.",
        "routing_forecast": "Read how many photos per day the current setting sends to a person. With notShown, this version does not open automatic pass: say only that, never what is missing or when. Otherwise also report the evidence automatic pass still needs and the fastest way to get it.",
        "calibration_preview": "Read the day-one calibration of the operating model: confirmed field photos, current and fitted reject and pass cut-offs, and what changes on the same photos. Applying it needs a person on the screen.",
        "reject_safety": "Read which models have automatic rejection stopped, by calibration or because sampled rejects were overturned too often.",
        "model_photo": "Get a server-only handle for a photo preserved with the selected model.",
        "model_evaluations": "List explicit evaluations of the original test cohort against subsequently confirmed labels.",
        "missed_evaluation_photos": "List photo IDs from one saved evaluation. Use metric=missed for missed defects or metric=wrong for classification errors. Page by offset in groups of at most 100 and report the recorded total.",
        "reevaluate": "After approval, record a separate evaluation using current labels on the original test cohort. Report coverage and partial status.",
        "anomaly_heatmap": "Get a server-only handle for a saved anomaly heatmap.",
        "anomaly_auto_ok": "Withdraw the automatic-pass exception after approval (enabled=false). An exception is never allowed: enabled=true ends the run. Do not promise it.",
    },
    "inspection": {
        "predict": "Inspect one attached photo with a model and return its verdict and evidence summary.",
        "crop": "Align a single confidently detected part and return a local PNG handle.",
        "inspection_folders": "List aliases for registered inspection input and output folders.",
        "inspect_uploaded": "Run a batch inspection over the user's attached photos after approval.",
        "inspect_folder": "Start a one-off inspection of a registered input folder after approval.",
        "start_watch": "Start continuous inspection of a registered input folder with a frozen model and policy after approval.",
        "watch_control": "Pause or resume a specified watch inspection after approval.",
        "list_inspections": "List inspection runs and their current states.",
        "inspection_status": "Get counts, progress, and the state of a single inspection run. reviewCount already contains "
                             "unconfirmedPassCount, the passes that wait for a second person; never add secondChecks to it. "
                             "A person who decides photos and manages nothing does not receive those two fields.",
        "list_pass_copies": "List pass copies that need a person, and copies that wait to be moved to the folder of their verdict; page with offset.",
        "operations_status": "Show operating-model mismatches and latest photo arrivals for watches and line keys.",
        "acceleration_status": "Show the accelerated runtimes this server can measure. None gives a verdict.",
        "acceleration_check": "Read one measurement of an accelerated runtime (speed and differing answers).",
        "cancel_inspection": "Request cancellation of a specified inspection run after approval.",
        "inspection_results": "Page through inspection photo IDs, verdicts, and evidence reason codes. verdict is the "
                              "current one; recordedVerdict is what was said at the time of a pass that is a "
                              "re-check now (reasonCode says why). Never report recordedVerdict as the verdict. "
                              "passHoldReason: this model never gives a pass by itself, whatever evidence is collected. "
                              "Say its reasonMessage, and do not say that passes open later.",
        "inspection_image": "Get a server-only handle for an inspected photo and optional overlay.",
        "review_region": "Use the requested photo's regionDecisions index and evidenceHash to record the human's explicit region decision after approval. A confirmed region is that person's defect opinion on the photo, so a passed photo waits for a check; dismissing a region does not decide the photo. Where this would let another photo or line record count as passed, the run ends with a link instead: a person does it on the page. Say so and do not try another tool for it.",
        "review_inspection": "Record the human's explicit reject, or the class in a sorting project, after approval. Use the photo's decisionRevision and the run's policyRevision together. A pass (OK) is never recorded here: a person confirms it on the review screen, looking at the photo, and calling this with OK ends the run with a link to the photo. Do not promise a pass. A photo that could not be processed is closed there too, with a reason the person types: leave closureReason out.",
        "undo_inspection": "Revert a specified inspection photo's human decision after approval. Use its decisionRevision and the run's policyRevision together. It takes back only what the user said: their decision, their agreement as the second person (the first decision stays and waits for a second person again; the result has tookBack \"agreement\") or their own opinion in a disagreement (tookBack \"opinion\"). On someone else's decision it is recorded as a disagreement, not an undo, and the photo waits for review; say so. records (undo or disagreement) is what the request is to record. Leave it out: the approved card's word is sent. Where this would let another photo or line record count as passed, the run ends with a link instead: a person does it on the page. Say so and do not try another tool for it.",
        "copy_inspection": "Copy inspected photos by verdict to the approved registered output folder.",
        "operation_day": "Read today's inspection date on the server and its inclusive start and exclusive end in UTC.",
        "decision_summary": "Count production verdicts and direct confirmations. For today use start and end from operation_day. Trials are separate.",
        "decisions": (
            "Read decision records including trials, or prepare an authenticated CSV or JSONL download. "
            "These are paged files. The user must click to download each page. "
            "Do not claim a file was saved, read or delivered. verdict is the current one; recordedVerdict is what was "
            "said at the time of a pass that is a re-check now. Never report recordedVerdict as the verdict."
        ),
    },
    "exports": {
        "label_import_folders": ("Check one level of each registered input folder for subfolders that could be classes. "
                                 "A null subfolders count means the folder cannot be read now."),
        "import_labels_folder": "First preview the folder, then apply with that token and identical options in this run. Both steps require approval.",
        "import_labels": "Preview only. Use reviewed=false unless the user confirms review. Report unmatched, empty, clipped and dropped counts.",
        "import_staged_labels": "Apply after human approval using this run's preview token and identical options. Preview again after any change.",
        "export_labels": "Prepare a label archive in the specified format for authenticated download.",
        "inspection_csv": "Prepare a run's results CSV for authenticated download.",
        "download_model_package": "Prepare the specified model's portable package for authenticated download.",
        "create_model_report": "Queue a report for a model and return the report job ID.",
        "create_inspection_report": "Queue a report for a completed inspection and return the report job ID.",
        "report_status": "Read a report job's state before downloading its HTML or XLSX file.",
        "download_report": "Prepare the selected report format for authenticated download.",
    },
    "ocr": {
        "create_reader": "Create an OCR reader with reference regions and format rules after approval.",
        "propose": "Find candidate OCR region coordinates in a reference photo.",
        "transcript": "Get revision and review metadata for an OCR transcription while keeping its text local.",
        "accept": "Accept the operator-reviewed OCR transcription revision after approval.",
        "fine_tune": "Start OCR fine tuning on accepted transcripts after approval.",
        "get_region_draft": "Read the current user's OCR region draft metadata.",
        "put_region_draft": "Save the current user's OCR region draft at the specified revision.",
        "delete_region_draft": "Delete the current user's OCR region draft at the approved revision.",
    },
    "enhancement": {
        "enhancement_catalogue": "List enhancement methods and supported numeric settings.",
        "get_recipe": "Read the project's current enhancement recipe.",
        "set_recipe": "Set the enhancement recipe used by subsequent training jobs.",
        "preview_enhancement": "Compute an enhancement preview and return numeric quality metrics.",
        "paired_training": "Train a restoration model on selected original photo pairs after approval.",
        "audit_enhancement": "Compare the same model with and without enhancement on fixed cohorts after approval.",
    },
    "review": {
        "review_queue": "List personal review items, optionally by kind. Use summary for the first available item and full counts per group. A visible focus ID selects its group representative. Always match the returned ID before acting. Only managers and administrators can include other claims or restrict the list to claimed items. The numbers of a project in unavailable are not known now, and the photos in leftOut wait outside every list and count: say so, never zero or nothing to review.",
        "get_field_settings": "Read the audit sample floor and the good-only model starting mode.",
        "field_settings": "After manager approval, raise the sample floor or shorten its deadline. A lower floor or a longer deadline makes a pass easier: a person sets it on the settings page, and calling this then ends the run with a link.",
        "confirm_line": "Record the human reviewer's explicit line reject, or revert their verdict, at the specified revision after approval. A pass (OK) is never recorded here: a person confirms it on the line review screen, and calling this with OK ends the run with a link to the record. Do not promise a pass. Where this would let another photo or line record count as passed, the run ends with a link instead: a person does it on the page. Say so and do not try another tool for it.",
        "get_review_settings": "Read whether the two-person check is on (secondCheckPercent 100: every person's pass waits for a second person who agrees) or off (0).",
        "review_settings": "After approval, turn the two-person check on (secondCheckPercent 100; no other value than 0 or 100 is accepted), hide the first person's opinion (secondCheckBlind true) or end passes by checking the part itself (partCheckAllowed false). The other direction of each makes a pass easier: a person sets it on the settings page, and calling this then ends the run with a link.",
        "flag_expert": "Never recorded here: the person types the question for the expert beside the photo. Calling this with the photoId ends the run with a link to the photo. Do not promise a request.",
        "disagreements": "List second-review disagreements and their item IDs.",
        "review_action": "After approval, claim, release or take over an item. An expert question is never ended here: a person types the answer on the page, so resolve makes no card and shows the person the way to the question on Today. A second person’s agree, disagree or decide is refused here: it is given on the two-person check screen, looking at the photo. Give no note: a person writes one on the page. For releases use expectedClaim \"mine\". For a manager's approved handoff or release of someone else's claim send the displayed claimedBy and claimedAt together in expectedClaim. Never act as a second person for the first reviewer.",
        "ask_label_confirmation": "Never recorded here: the person types the reason on the page, for a different person who confirms the label change or not. Calling this ends the run with a link to the page, or says why these photos cannot be asked about. For boxes and masks propose no_defect or revise. Do not promise a request.",
        "list_label_requests": "List label confirmation requests with their state: open, confirmed, kept, withdrawn or outdated. Only a person can confirm one, on screen.",
        "label_queue": "Rank photos for labelling given a model and optional comparison model.",
        "label_quality": "Summarise blind second-label agreement per defect class, rejection reasons and each labeller's workload.",
        "defect_book": "Read the project's defect definitions, criteria and reference photo list per class.",
        "result_heatmap": "Read whether a map of where a classification model looked is available for one validation or test photo, or the plain reason it is not. The map shows where the model looked, not where a defect is.",
    },
    "field": {
        "drift_report": "Read the project's field drift summary by server calendar day and its thresholds.",
        "drift_watch_status": (
            "Read the operating model's drift watch: state, measurement gaps, pending alerts, the measures "
            "against the designation reference, window size and the hold history. Only a manager releases a hold, on screen."
        ),
        "line_response": (
            "Read how the line requests of a period were answered. judged is a verdict in time; late is a verdict after "
            "the deadline and is not judged. Times cover these two only; busy, timed-out, repeated, over-limit and failed "
            "requests are separate counts of the same requests and are never fast inspections. A null time means too few "
            "samples. incomplete lists the parts of the period in which requests may be missing, and why. If it is not "
            "empty, requests is null: the counts are only what was recorded, so give no total and no rate, never say that "
            "all were judged in time, and name the parts. assumedSeconds applies only to the withoutDeadline requests. Requests are "
            "not parts."
        ),
        "drift_earlier_passes": (
            "While automatic pass is held, count and list the passes given before the hold that a person should check again, "
            "newest first. Only a manager sends them back, on screen."
        ),
        "operation_trends": (
            "Read production counts and rates by installation server calendar day and for the entire period, excluding trials. "
            "No figures while preparing. If partial, only report known failures and pending counts as minima. "
            "Yield excludes pending photos. "
            "Review rate includes every initially routed photo. A null rate is unmeasured. "
            "Pareto lists the top 20 defect aliases (one photo may count in several). "
            "Hold compares confirmed outcomes for would-pass photos. Never infer safety from zero misses."
        ),
        "search_decisions": "Find decision records by part number, photo name, defect type or verdict, newest first. "
                            "verdict is the current one; recordedVerdict is history.",
        "drift_thresholds": "Read drift_report first. After approval, send thresholds.revision and only the changed alert limits. Only lower limits are saved here: a person raises them on the drift page, and calling this with a higher one ends the run with a link.",
        "send_candidate": "Send the photo for one field decision ID into the project's candidate queue after approval. Give the decisionRevision read with that decision.",
        "field_summary": "Read the counts of field candidates and whether retraining is suggested.",
        "freeze_holdout": "Freeze the specified field decision IDs as a holdout after approval. Give decisionRevisions: the revision read with each decision, by its ID.",
        "compare_field": "Compare a candidate model to the active model on the frozen field holdout after approval.",
    },
    "administration": {
        "project_access": "List project role assignments by user ID and preview the IDs that would lose access.",
        "set_access": ("Change only explicitly requested project access using the exact losingAccess IDs from "
                       "project_access. The user must name the sharing scope and any new team default role."),
        "assign_role": ("Set or clear a project role after approval using a user ID from project_access. "
                        "The user must specify both the account and the role or removal. Ask if unsure. The project's owner "
                        "gets no individual role: calling this for the owner ends the run with a link."),
        "configure": "Replace or clear a configured webhook URL after approval. First-time signing key setup takes place in the admin screen.",
        "get_gpu_settings": "Read the server GPU allowlist and concurrency limits.",
        "set_gpu_settings": "Change the server GPU allowlist and concurrency limits after administrator approval.",
        "server_gpus": "List GPU inventory, available memory in bytes, and current use.",
        "server_queue": "List the server's active jobs and their states.",
        "project_disk_usage": "Get the project's disk usage in bytes by storage category.",
        "server_disk_usage": "Get the server's disk usage in bytes.",
        "artifact_audit": "Read the project's artifact lifecycle audit.",
        "retention_settings": "Read the project's automatic retention settings.",
        "set_retention": "Change the project's automatic retention policy after administrator approval.",
        "inspection_archive_status": "Read whether an inspection is archived.",
        "archive_inspection": "Archive or restore a completed inspection after administrator approval.",
        "delete_inspection": "Delete a previously archived inspection after administrator approval. Where this would let another photo or line record count as passed, the run ends with a link instead: a person does it on the page. Say so and do not try another tool for it.",
        "list_inference_keys": "List line key records without reading secret key values.",
        "revoke_inference_key": "Revoke a line key after approval by a user with project management permission. Use the full public key ID, never the secret.",
        "webhook_state": "Read webhook configuration and delivery status without exposing destinations or secrets.",
        "alert_mail_state": "Read the project's e-mail alert recipients, relay summary and recent delivery attempts without secrets.",
        "inspection_region": "Read the project's inspection region, exclusion areas, change history and whether the operating model was evaluated with it. While region.masked is true, no photo passes automatically: every pass candidate goes to a person.",
        "alert_mail_failures": "List e-mail alerts that failed all attempts for the project.",
        "list_registered_folders": "List administrator-visible folder registration IDs without exposing filesystem paths.",
    },
}

HELP = {name: description for area in AREAS.values() for name, description in area.items()}
TOOL_AREA = {name: area for area, tools in AREAS.items() for name in tools}

PARAMETER_HELP = {
    "project_id": "Current project's ID from get_project or create_project.",
    "model_id": "Saved model ID from project_models or a completed job.",
    "evaluation_id": "Evaluation ID from model_evaluations for the same model.",
    "photo_id": "Project photo ID from list_photos.",
    "job_id": "Job ID returned at submission.",
    "jid": "Run or job ID returned at submission.",
    "pid": "Inspection photo row ID from inspection_results.",
    "after": "Paging cursor copied from the preceding response.",
    "limit": "Maximum number of returned items.",
    "maxRuns": "Maximum number of candidate trainings, from 2 to 4.",
    "epochs": "Number of training epochs.",
    "inputSize": "Model input edge length in pixels.",
    "patchSize": "Patch edge length in original image pixels.",
    "stride": "Patch spacing in original image pixels.",
    "quietSeconds": "Seconds a file must be unchanged before inspection.",
    "reviewThreshold": "Confidence threshold on a 0 to 1 scale, or null for the default.",
    "box": "Box coordinates in pixels of the reference image, ordered as left, top, right and bottom.",
    "pattern": "Full-string format pattern, with @ for a letter and # for a digit.",
    "length": "Required number of characters.",
    "copyTo": "Registered output folder alias from inspection_folders.",
    "options": "Preview format and reviewed settings for the uploaded label exchange.",
}

PROVIDER_NAMES = {
    "accept": "accept_ocr_transcript",
    "transcript": "get_ocr_transcript_status",
    "propose": "find_ocr_regions",
    "create_reader": "create_ocr_reader",
    "fine_tune": "fine_tune_ocr_reader",
    "crop": "align_part_crop",
    "converted_labels": "preview_oriented_boxes",
    "get_recipe": "get_enhancement_recipe",
    "set_recipe": "set_enhancement_recipe",
}
ROUTE_NAMES = {alias: name for name, alias in PROVIDER_NAMES.items()}


def provider_schema(value, field=None):
    if isinstance(value, list):
        return [provider_schema(item) for item in value]
    if not isinstance(value, dict):
        return value
    schema = {}
    for key, item in value.items():
        if key == "properties":
            schema[key] = {name: provider_schema(spec, name) for name, spec in item.items()}
        elif key not in {"title", "examples"}:
            schema[key] = provider_schema(item)
    if field in PARAMETER_HELP:
        schema.setdefault("description", PARAMETER_HELP[field])
    return schema
