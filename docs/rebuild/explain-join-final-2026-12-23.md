# Report: the joined verdict branch after its repair round, merged into `rc-explain-1` (2026-12-23)

Merged head: `3b8020416`, in `78214d6cd` (a merge commit, parents `78da99754` and `3b8020416`). This continues `explain-join-2026-12-23.md`.

## 1. Conflicts

### `backend/api/v2/inspection.py`

| Hunk | This branch | The join | Kept | Rule |
| --- | --- | --- | --- | --- |
| photo list, `inspection_results.page` | `withhold(...)` after `current_verdicts(..., reader=...)` | `current_verdicts(..., asked_for=awaitingSecond)`; the reader argument is gone | the join's call, then `withhold` | the current verdict is the same for every reader; the map of a waiting photo stays hidden from a possible second person |
| publication, `sorted_copy` | a third reason to compare the passes again: the model files moved while the copy was made | the whole block is new: the list is stored first, check and rename are one step in both files, a stopped publication is compared with what is there | the join's block, with `or planned.stops.model_files_moved()` in its condition | the join's block stays and this branch's change goes into it |

Without the third reason a pass could be published after the model files changed: nothing in the settings or the ledger says so before the next photo. The copy test asks both cases, `rejected_elsewhere` and `other_model_files`.

### `backend/api/v2/pass_stops.py`

| Hunk | This branch | The join | Kept | Rule |
| --- | --- | --- | --- | --- |
| imports | `model_binding` | `record_recovery` | both | - |

The rest was merged by git and read again. `CONDITIONS` is `not_repeated`, `second_person`, `inspection_there`, `ledger_agrees`, `unlinked_reject`, `basis`, `settings`, `inspection_region`, `model_files`, `change_watch`, `line`, `stored_evaluation` and what follows it: the three new conditions of the join stand before `basis`, and `model_files` stands where the join's comment had reserved its place. `basis` still carries `modelFingerprint`.

### The others

| File | Kept |
| --- | --- |
| `alert_retries.py` | both kinds, `model_files_changed` and `passes_changed` |
| `inspection_counts.py` | the join's number of held photos (`held = ...`) and this branch's one view of the states (`_create_status_view`, which knows a closed record). The join had not changed the text of the view |
| `operations_status.py` | the imports of both |
| `backend/main.py` | this branch's `readable`, with the join's rule in it: when the settings that say who may read cannot be read, the request goes on to `access.enforce`, which answers with the reason. For an incomplete project (`labelsets.json` is missing) the same doubt answers 404, so nobody learns of it who is not known to work there |
| `test_one_verdict_at_every_exit.py` | the imports of both |
| `administrator.md` | item 2 from this branch (`.batch.ready`), item 3 from the join (copies follow the verdict) |
| `OperationOverview.tsx` | both notices |
| `apiTypes.ts`, `generated.ts` | the joined side, then made again |

## 2. Changed after the merge

In commits of their own (`2554a76f7`, `cfb5ee967`, and `17755daee` with `7a0add184` for point 4), so that the merge can be read alone.

1. **An undone re-check is said by the server.** The screens knew a decision that was taken back from the number of its records. That was safe while a hidden opinion came with the reason `operator_decision`. The join gives the second person an ordinary re-check with the model's reason, so a pass that was taken back and given again would have read `사람의 확정을 되돌린 사진이므로 다시 판정합니다.` for them, which is wrong. The photo now has `undoneToRecheck: true`, set in `attach_undo_records`, before the first opinion is taken out of the answer. The screens use only this field. The sentence and who sees it are as before.
2. **One damaged inspection stops no map.** `explanation_access._waiting_in` raised when the file of another inspection with the same picture could not be read, and the request answered 500. Now all photos of that picture count as waiting (no map), the inspection is named in the operations status, and everything else answers.
3. `where-the-model-looked.md` said that the second person judges without seeing the first verdict. It no longer does. It says that a missing map lets that person guess that somebody decided first.

4. **The server's own rounds find the model files.** The rounds over copies and notices know a project by its folder alone (`carried.follow_up`, `notice_follow.follow`). `model_files` looked for the models in `project["models_dir"]`, found nothing there and stopped every pass of a model in those rounds: the copies would have left the pass folder and the receivers would have been told of a re-check. In the same rounds `evaluation_orientation` could not find the model's folder either and asked nothing about its validation scores. `pass_stops.Stops` now completes the folder. The upgrade count has a name for the new condition (`model-files-2026-12`), and `pass_stop` asks its record with `.get`. `rc-perf-1` found the same fault; the text here is its text, so the two merges do not differ in it.
   A second name also needed a rule for a new ledger: it was opened later than the first, so a pass that was rejected in between was told as changed by the upgrade (`test_webhook_retry_after_reject` failed on it). One comparison covers everything a version ships, so the other names are closed when the tables are made.

**A limit that stays.** A photo that waits for its second person has no map button for them, and an ordinary re-check has one. The join takes the sign of a first opinion out of the answer; the hidden map is an earlier decision that was not reopened here. The manual says so.

## 3. Rules for every branch

| Rule | State |
| --- | --- |
| A test of a decision sends what the screen sends | done: no test this branch added sends `override=True` |
| One record that raises is held and named | point 2 above. `migrate_all` runs this branch's two steps of a start (`model_binding.upgrade`, `evaluation_orientation.check_project`) for each project inside its own guard and names the project in the log. After a failure of the first, the model's passes are held as `model_files_unconfirmed` until its files are recorded; after a failure of the second, the evaluation does not stand |
| Stored evidence read by index | none is left on a path every inspection takes. The map reads `mapModel` and `pixels` after it asked for them with `.get`; a missing one gives no map |
| A shown verdict asks `pass_stops` | this branch adds no reader of its own: list, one photo and files go through `current_verdicts` |

Tests: `backend/tests/test_one_record_stops_no_map_2026_12_23.py` (six keys of the evidence, the damaged inspection, a real start with two projects for each of the two steps).

## 4. Notes addressed to this branch

Line numbers are those of the coordinator's list of 2026-12-23.

| Line | State |
| --- | --- |
| 24, branch names without the account prefix | done; searched again |
| 42, one model fingerprint | done: `_digest` is `model_files.file_digest` |
| 42, one source for the hidden reader | left for the merge turn, with `rc-guard-1` |
| 57, `test_dispute_new_decision_and_agreement` opens the photo | not applicable at this head: it sends `visibleMs` and passes unchanged |
| 87, 755, `_digest()` | done in the round before |
| 310, `save_good_label` in two test files | left for the merge turn: the helper comes with `ds-simple-1` |
| 439, one value for every reader | not applicable: no test here expects another verdict or number for an inspector than for a manager. The tests that expect the first person's name and opinion to be absent stay |
| 781, publication and photo list | done, section 1 |
| 964, 999, 1112, 1113 | done, section 3 |
| 1014, 1015, the start grows with the evaluation photos | not applicable: decided that this turn needs no fix; `fx-evalinput-1` follows |
| 1018, `test_held_out_replay_fallback.py` | looked at, section 6 |
| 1132, `다시 평가` as a remedy | section 5 |
| 829, 861 (`comparison_stands` in `designation.py`), 140, 142, 312, 328 to 330, 339, 609, 618, 653, 728, 768, 771, 780, 788 to 790, 817, 846, 884, 899, 905, 917, 947, 1042, 1077 | not applicable: addressed to the trunk builder or to another author, or a record of what was decided |

## 5. Sentences that advise `다시 평가`

`다시 평가` renews no stored figure of a model. None of these sentences was changed.

| Sentence | Where | What it promises |
| --- | --- | --- |
| `평가한 뒤에 모델 파일이 바뀌어 표시할 수 없습니다. 다시 평가하면 볼 수 있습니다.` | map, its manual | the map only. It is true: a later complete evaluation with the present files and the same answer opens the map |
| `평가할 때의 모델 파일 기록이 없어 표시할 수 없습니다. 다시 평가하면 볼 수 있습니다.` | map, its manual | the same |
| `… 이 평가는 검사 성능을 나타내지 않으므로, 다시 평가하고 새 수치가 부족하면 다시 학습하십시오.` and the one for photos that could not be read | result screen, `quality.md` | new figures in the list of repeated evaluations. The stored ones stay |
| `결과 확인에서 다시 평가하십시오.`, ` 다시 평가하십시오.` | designation dialog, model report | the same |
| `다시 평가 필요`, `다시 평가가 필요한 모델입니다`, `다시 평가가 필요해 기준별 수치를 표시하지 않습니다.` | in place of a figure | nothing beyond the notice |

These appear after an upgrade, for a model whose evaluation read photos in another orientation. The manual already says beside them that a repeated evaluation does not open automatic pass and that the stored figures stay. The short forms in the dialog and in the report do not say it.

## 6. Tests

No assertion was weakened, and no expected verdict changed.

| Test | Change | Why |
| --- | --- | --- |
| `test_crosscheck_explain_round3…::test_pending_without_indexed_pixels_after_rebuild` (R6) | the strict mark is removed | the join closes it: `record_recovery.picture_of` finds the picture of a decided photo again from the kept photo |
| `test_one_verdict_at_every_exit.py`, state `no model files kept` | the state calls `followed(case)`; the expected answer is as before | the state writes the inspection file by hand. The join holds a record that disagrees with its ledger, and its own hand-made states do the same |
| the same file, new test | the server's own round finds the model files by the project's folder | section 2, point 4 |
| `test_notice_follow_2026_12_23.py` | a row for `model_files` | its table wants a row for every condition |
| `test_copy_folders_follow_2026_12_23.py`, `another_operating_model` | the stand-in model has a file | a designation names the files it accepts, and answers 409 for a model without any |
| `test_recheck_reasons_2026_12_23.py`, `domain/inspection.test.ts` | read `undoneToRecheck` | section 2, point 1 |
| `test_one_record_stops_no_map_2026_12_23.py` | new | section 2, point 2 |

Marks left in this branch's own tests, all strict: R11, R12 and R17 (outside this release, an earlier local start), R14 (known limit), X2 (left open by decision), and in the withheld security files SB-fx-verdictout-1-2 (a task on the trunk). None was relabelled.

**`test_held_out_replay_fallback.py`**: its nine cases fail on this branch alone. The fixture stores an evaluation without `readUpright=True`, so the evaluation counts as read in an unknown orientation. The product is right, and the assertions were not touched. The fixture's correction belongs to `fx-evalinput-1` (`40c52ce8d`) and comes with its merge; until then the nine fail on a trunk that has this branch.

## 7. Results

Files are in `/tmp/rc-explain-1/` on the development server. The end of each name is the commit it ran on.

### On the final code, `7a0add184`

| Lane | What | Result | Where |
| --- | --- | --- | --- |
| server | `test_notice_follow` | 138 passed | `notice-7a0add184.txt` |
| server | `test_copy_folders_follow` | 166 passed | `copies-7a0add184.txt` |
| server | `test_waiting_pass_outputs`, `test_alert_mail`, `test_operations_stage2`, `test_model_binding` | 156 passed | `outputs-7a0add184.txt` |
| server | `test_one_record_stops_no_map`, `test_recheck_reasons`, `test_notice_fields`, `test_quiet_ledger`, `test_settled_agreement`, `test_crosscheck_join_recheck` | 71 passed, 1 expected failure (JR13, a mark of the join) | `maps-7a0add184.txt` |
| server | four withheld security files, `test_model_bundle` | 32 passed, 1 expected failure | `withheld-7a0add184.txt` |
| server | this branch's own files on the map | 98 passed, 5 expected failures | `explain-7a0add184.txt` |
| hosted | 24 files that use the server's rounds, `pass_stops.Stops` or the model files | 581 passed, 14 expected failures, 3 skipped | run 51347936922 |
| hosted, team | `recheck-reasons`, `second-check`, `waiting-pass`, `line-review`, `review-claude-guard` | 7 passed | run 51345131273 |
| hosted, http | `review-state`, `apply`, `viewer`, `line-review`, `line` | 14 passed | run 51350429519 |
| hosted, browser | the whole suite | 502 passed, 1 failed, 53 skipped | run 51346572491 |

The one browser failure is `training-state.spec.ts:158`, on the list of known failures.

### On earlier heads of this merge

| Head | Lane | What | Result | Where |
| --- | --- | --- | --- | --- |
| `17755daee` | server | `test_one_verdict_at_every_exit.py` | 191 passed, 30 expected failures | `exits-17755daee.txt` |
| `17755daee` | server | `test_notice_follow`; `test_copy_folders_follow` | 138 passed; 166 passed | `notice-`, `copies-17755daee.txt` |
| `17755daee` | server | `test_model_binding`, `test_waiting_pass_outputs`, `test_one_project_stops_no_start`, `test_crosscheck_paths` | 94 passed, 1 failed: `test_webhook_retry_after_reject`, corrected in `7a0add184` | `binding-17755daee.txt` |
| `0df330995` | hosted, http | `review-state`, `apply`, `viewer`, `line-review`, `line`, `explanation`, `operation-samples`, `evaluation-charts`, `evaluation-figures`, `oriented` | 37 passed | run 51335202309 |
| `0df330995` | server | model files at the exits; explain round 3 | 5 passed, 1 expected failure; 28 passed, 4 expected failures | `modelfiles-`, `round3-0df330995.txt` |
| `0df330995` | hosted | 21 files that read the resolved code, `test_held_out_replay_fallback` | 390 passed, 9 failed (section 6), 3 skipped | run 51326838804 |
| `cfb5ee967` | hosted | the second half of the touched files | 1,610 passed, 7 failed, 42 expected failures, 16 skipped | run 51316292130 |
| `2554a76f7` | hosted | 43 files | 1,091 passed, 9 expected failures, 3 skipped | run 51308192390 |
| `2554a76f7` | server | `web/`: types, lint, unit tests. No file of `web/` changed after it | clean; 2,086 passed in 215 files | `web-2554a76f7.txt` |
| `2554a76f7` | server | exits; explain; new tests; withheld files | 1 failed; 1 failed (the mark of R6); 40 passed; 32 passed, 1 expected failure | `exits-`, `explain-`, `new-`, `withheld-2554a76f7.txt` |

The seven failures of run 51316292130 were `no model files kept`, R6, the missing row for `model_files`, and four cases of `another_operating_model`. All are corrected as section 6 says and pass in the runs above.

All cases that were expected to pass after the merge passed: `waiting-pass.spec.ts`, `review-state.spec.ts`, `apply.spec.ts`, the 20 MP case of `viewer.spec.ts`, `line-review.spec.ts` and `line.spec.ts`. `oriented.spec.ts` passed too.

### Not run

- The exits table was not repeated after `7a0add184`, which changes only which names of an upgrade are open in a new ledger. The other five http specs (`explanation`, `operation-samples`, `evaluation-charts`, `evaluation-figures`, `oriented`) were not repeated after `0df330995`.
- The whole suites, the Windows and the line-PC lanes: not ordered for this turn.
- Nothing with a GPU or with pretrained files.

## 8. What follows

- The join's next head is not in here. Its points (projects that cannot be read in the project list, a deleted inspection's reject, unreadable texts) come with it.
- `rc-perf-1` carries two further corrections that this branch does not have: a start whose step for one model raises goes on, and a stop records every photo but the one that raises. They stay with that branch.

## 9. First pass of the merge with the batch, 2026-12-25

- Merge commit `68d7bb429`, parents `f0b61726e` (this branch) and `d70dc04fe` (the batch, which was still its tip).
- Head of the code: `97758d819`. After the merge came, one commit for each point:

| Commit | What | Section |
| --- | --- | --- |
| `2229118a2` | a waiting line record is known by its picture | 9.4 |
| `fd8ad997d`, `a09b9d7bc`, `76159827b` | preparations of three test files, no assertion changed | 9.6 |
| `fb4961cda` | R193 | 10.1 |
| `f3a8c176c` | S396 | 10.3 |
| `5886a7fd5`, `0094a4be0`, `b5e12f67e`, `eb5eadeb6` | R196 | 10.2 |
| `b05997bf3` | R223 | 10.4 |
| `e21effcad` | R225 | 10.5 |
| `8add1bbb8` | one line of the designation dialog moved, for the style test | 9.7 |
| `20177a24d`, `97758d819` | two browser tests and one fixture | 9.7 |

- The batch's text is the frame. For every file, the difference between the batch and the merged tree was compared line by line with this branch's own change (its difference to the join `81e258836` merged with the older performance work `f72d24697`). What is left over is named in 9.2 and 9.3.

### 9.1 The 22 conflict files

| File | What stayed |
| --- | --- |
| `decision_reasons.py`, `operations_status.py`, `pass_stops.py` | the batch's file, unchanged. The names of this branch in the imports and the one reason it had moved are in it |
| `inspection.py` | the batch asks the passes of a copy again at every publication, so this branch's third reason (`model_files_moved`) is gone, with its text. The other pieces are listed in 9.2 |
| `inspection_region.py` | the batch's file, with `hidden` and its rule; this branch's `using` and the line in `for_prediction` that reads it |
| `line_inference.py` | the batch's `evaluate` with `said` and `_rejected`; this branch's `photoPixels`, taken once also for a photo that could not be compared |
| `model_binding.py` | the batch's file; one name of this branch, `EVALUATED` |
| `training_options.py` | both imports; this branch's three questions to `evaluation_orientation` and `bound` |
| `test_one_verdict_at_every_exit.py`, `test_operating_model.py`, `test_operations_stage2.py`, `test_crosscheck_perf_round2_2026_12_22.py` | the batch's text in every conflict. In the exits test nothing of this branch is left to add: its four rows, its case of the copy and its test of the server's own round stand in the batch already, each once |
| `test_carried_decisions.py`, `test_crosscheck_paths.py` | the batch's lines; this branch's import of `MESSAGES`, and its switched-off loop |
| `administrator.md`, `crosscheck-perf-round2-2026-12-22.md` | the batch's text |
| `limits.md` | the batch's items 1 to 7. This branch's item 3 is the same sentence |
| `api-v2.md` | the batch's paragraphs on `pass_stop` and on packages; this branch's two parts after them (the upright evaluation; the map and the content of a photo) |
| `assistant-coverage.md`, `apiTypes.ts`, `generated.ts` | made again by their generators on the development server. The coverage list came out as the batch has it |
| `open_gate_fixture.py` | the batch's lines, with its assertion that the model is designated. This branch's `save_scores` (the scores say that they were read upright), its `controls` and its choice "do not hold" for the change watch stay around them |

### 9.2 This branch's own changes

Taken from its own commits; each was found in the merged tree.

| Change | Where |
| --- | --- |
| No map for whoever may be the second person, at any address; a map asked for with a file afresh is noted | `explanation_access.py`, `access.py`, `approval_revision.py`, `routes.predict`, `inspection.inspection_results` |
| An inspection that is damaged or does not open waits: no map of its picture | `explanation_access._waiting_in` |
| `_inspection_source` with `reader` and the import of `field_evidence` | `explanations.py` |
| A map only from the recorded files, over the recorded photo, for the stored answer | `explanations.py`, `class_activation.py`, `linear_head_map.py`, `getitune_runtime.py`, `model_files.py`, `inspection.work` (`mapModel`, `photoContent`), `routes._evaluate`, `_reevaluate` |
| Photo addresses that carry the content | `image_cache.py`, `inspection.inspection_image`, `photo_pixels.py`, `photo_tiles.py`; `ReviewMode.tsx`, `ReviewView.tsx`, `pixels.ts` |
| One region for the verdict and for its picture | `inspection_region.using`, `routes.predict` |
| Photos read upright in training and evaluation; an evaluation that was not is no evidence | `evaluation_orientation.py` and where it is asked: `designation.py`, `routing_forecast.py`, `evaluation_charts.py`, `report_tables.py`, `training_options.py`, `routes.py`, `drift_reference.py`, `classification_assessment.py`, `runtime.py` of the assistant; `dataset_loaders.py`, `frozen_features.py`, `routes_evaluation.py` |
| Turned photos are left out of a label export of positions, and named | `label_export.py`, `LabelExchange.tsx` |
| A read request writes nothing; an incomplete project is listed and says what is missing | `read_requests.py`, `routes_project.py`, `project_labelsets.py`, `paging.py`, `main.py`, `team_server.py`, `ProjectRoute.tsx` |
| A re-check says why it is one | `inspection.attach_undo_records`, `review_queue.py`, `inspection.ts`, `CarryPanel.tsx`, `TodayQueue.tsx`, `messages.inspect.ts`, `ReviewMode.tsx` |
| The map in the screens: off at first, an outline, one photo at a time | `HeatmapOverlay.tsx`, `explanation.ts`, `ReviewMode.tsx`, `ReviewView.tsx` |
| The notice of an evaluation that has to be repeated | `EvaluationOrientationNotice.tsx`, `ApplyBar.tsx`, `DecisionStrip.tsx`, `DesignateDialog.tsx`, `ResultScreen.tsx`, `RoutingForecast.tsx`, `ThresholdPreview.tsx` |

**Not brought, because the batch has it in its own form:** everything of the model identity, the acceleration, the watched folder and the session reuse; `model_files_moved`; the sentences of `api-v2.md` and `waiting-pass-outputs-2026-12-22.md` on them.

**Not brought, by ruling g (S231):** the line under a decided photo. This branch said `합격으로 판정함 · …` for a pass that waits; the line reads as in the batch now, `확정함: 재검 · …`, until the branch for the second check brings its own. Two other texts for a pass that waits are not that line and stay: the sentence above the photo's reason (`한 사람이 합격으로 판정했습니다. …`) and the end of the state line (`다른 사람도 합격으로 판정하면 합격이 되고, …`).

### 9.3 A test that lost lines

`web/e2e-team/recheck-reasons.spec.ts`, the step `다시 말한 합격`: two assertions on that line are gone with it (`합격으로 판정함` is shown, `확정함` is not), and the same text among the hidden ones. No other expectation changed for the merge, on either side. The preparations of three test files did (9.6).

### 9.4 After the merge: `2229118a2`

The batch stores a timeout, and later what the model said late, without the picture of the photo. When such a record waited for its second person it was known by its file alone, so the same picture in another file still got its map. `explanation_access._waiting_lines` now takes the picture from the ledger's index of people's words (`mes.line_words`) when the record names none. Test: `test_a_waiting_line_record_that_was_answered_before_the_judgement_is_known_by_its_picture`.

The merge commit had added the picture to one of these ways in `line_inference.py`; the index covers all of them, so that line is the batch's again.

### 9.5 What git does not mark

- `pass_stops.py` had `_model_files` twice after git's own merge, and the older one of this branch stood second and would have won. Gone: the file is the batch's.
- The `ast` walk over the 259 python files that differ from the join: no name twice in a module or class and no key twice in a table that the batch does not have as well (there is none at all).
- `decision_reasons.MESSAGES`, `WAYS_OUT`, `NOT_ASKED` and `pass_stops.CONDITIONS` are the batch's, word for word.
- git offered a kept resolution for `inspection.py` and `training_options.py`. Both were thrown away and the conflicts resolved again.

### 9.6 A test of the batch that failed on the merged tree

`test_one_verdict_at_every_exit.py::test_the_servers_own_round_finds_the_evaluation_and_the_training_photos_by_the_folder` failed on `68d7bb429` (three of three) and passes on `d70dc04fe` (two of two). It writes the evaluation of a whole-photo classification model by hand and expects a pass. This branch lets no such evaluation support a pass unless it says that it read the photos upright (`evaluation_orientation.READ`), so the photo was held.

The coordinator decided: the preparation writes what a real evaluation writes, and no assertion changes. Done in `fd8ad997d`.

- **Who writes the record.** `routes.py:2645` (`_evaluate`; `_record_results` copies it into `frozenResults`) and `routes.py:3807` (a re-evaluation).
- **When 2645 writes false.** Only for a model of the earlier engine (`classifier()` finds no file) whose result is one that an earlier version kept without `read_upright`. A result made afresh has it (`routes_evaluation.py:1296`). A whole-photo classifier trained by this version always gets true.
- **What the failure showed, kept as a test.** `test_a_stored_evaluation_without_the_record_of_upright_reading_lets_nothing_pass`: the same evaluation gives a pass with the record, a re-check without it and a pass again with it. It is a case of its own because the older test gives the server's round an anomaly project, and there the record is not asked. In the older test the record matters when the photo is inspected.

The other evaluations written by hand in the four test files the batch changed, found by reading:

| Place | Evaluation | Does the missing record matter? |
| --- | --- | --- |
| `test_one_verdict_at_every_exit.py:1249` | classification, had no record | yes: expected a pass and failed. It has the record now |
| `test_operating_model.py:751`, `:1456` | the server's own evaluation of a trained model; only its cells are changed | no: the tests expect counts and the warning about missed defects, not a held pass |
| `test_operating_model.py:897` (for classification), `:1505` | classification | no: they have the record |
| `test_operating_model.py:1170` | classification, emptied to `{}` | no: it expects a held pass, for the empty evaluation. `evaluation_orientation` skips an empty one and reads `resultSummary` behind it, which has the record, so the record is not a second cause |
| `test_operating_model.py:953`, `:1222` | segmentation, detection | no: the record is asked for classification only |
| `test_review_astra_walk_2026_12_19.py:109`, `:136` | parts of a state for the approval revision | no: neither a pass nor a held pass is expected |
| `test_crosscheck_review_guard_2026_12_20.py:232` | classification, no record | no: it expects that a reason is asked for when a missed defect is relabelled. `routes.missed_corrections` reads the mistakes only |

None of them expects a held pass or a re-check that the missing record could give instead of the named cause, so no other preparation was changed and no cause had to be taken away on the server.

**Two more preparations, found by the hosted runs.** `test_evaluation_orientation_2026_12_22.py` (`a09b9d7bc`): the case of the line uses the fixture `line_passes`, and the case of the exits hands the condition `line` a record that names its model, as every record of the ledger does. `test_held_out_replay_fallback.py` (`76159827b`): its evaluations carry the record of upright reading; nine cases had stopped at that instead of at the damaged record they are about. No assertion changed in either.

**Marks.** No mark was set or taken off by this branch.

### 9.7 Runs

Server = the development server (its result files are kept there under the name of this branch). Hosted = the hosted test machine. Known failures are those of the coordinator's list.

**On the last code.** `97758d819` differs from `e21effcad` in one line of the designation dialog (moved, the same behaviour) and in two browser tests with their fixture; no file of `backend/` changed after `e21effcad`.

| Head | Lane | What | Result | Run |
| --- | --- | --- | --- | --- |
| `e21effcad` | server | `test_one_verdict_at_every_exit.py`, whole | 222 passed, 29 expected failures | `exits-e21effcad.txt` |
| `e21effcad` | server | withheld files and `test_model_bundle_2026_12_22.py` | 38 passed, 2 expected failures | `withheld-` |
| `e21effcad` | server | evaluation files, upright reading, reasons, later results, may inspect | 191 passed | `rec-` |
| `e21effcad` | server | maps, access to them, operating model, operations stage 2 | 213 passed | `maps-` |
| `20177a24d` | hosted | backend list, first half, 76 files | 3,273 passed, 13 expected failures, 45 skipped | 51707690711 |
| `20177a24d` | hosted | backend list, second half, 77 files | 1,757 passed, 1 failed (known: `test_team_relocation`), 7 expected failures, 18 skipped | 51713682276 |
| `20177a24d` | hosted | real trainings on a CPU engine: classification, detection, segmentation; patches skipped (needs weights) | 3 passed, 1 skipped | 51705615875 |
| `e21effcad` | hosted, http | 33 specs | 163 passed, 4 failed (below), 1 skipped | 51695602054 |
| `20177a24d` | server, http | `evaluation-figures`, `result-fixes`, `crosscheck-drift`, `criterion-change` | 47 passed, 1 failed (below) | - |
| `97758d819` | server, http | the two tests with changed answers, both sizes, five times | 20 passed | - |
| `97758d819` | hosted | web: types, lint, unit tests, build | success | 51730563707 |
| `97758d819` | hosted | whole browser suite on the stand-in server | 572 passed, 2 failed (both known: `training-state.spec.ts:182`, `result-fixes.spec.ts:108`), 53 skipped | 51725492778 |
| `97758d819` | hosted, http | `journey`, `result-fixes`, `evaluation-figures`, `operation`, `patch` | 53 passed, 1 skipped | 51726308419 |
| `97758d819` | hosted | the assistant's specs | 46 passed | 51731017408 |
| `97758d819` | hosted | three team specs: `line-resume`, `recheck-reasons`; `rehearsal` needs its own installation and was skipped | 3 passed, 1 skipped | 51733841001 |

**The four failures of the http run on `e21effcad`.**

- `evaluation-figures.spec.ts`, segmentation, light and dark: the prepared model with a missed defect had found none of its one defect, so R225 refuses its designation, which is right. The preparation has four defects and misses one now (`20177a24d`). No assertion changed.
- `result-fixes.spec.ts`, 1920: a fault of my own test. It changed an answer for a page that had been left. Repaired in two steps (`20177a24d`, `97758d819`), because after the first one it still failed once at the end of the test.
- `journey.spec.ts`, the first one: a forced press on `빠르게` did not take. This branch does not change `TrainScreen.tsx`. On the server the press took four times out of four. The first of those runs passed whole; the other three stopped one line later, because the test expects a server that has never trained and I had repeated it in one server. It passed in the hosted run on `97758d819`. I take it for a press on a page that was still moving; that is not proven.

**On earlier heads of this pass.**

| Head | Lane | What | Result | Run |
| --- | --- | --- | --- | --- |
| `68d7bb429` | hosted | web: types, lint, unit tests, build | success | 51624329800 |
| `68d7bb429` | server | exits table | 220 passed, 1 failed (9.6), 29 expected failures | - |
| `68d7bb429` | server | withheld and bundle; explanations, map, operating model, stage 2 | 38 passed, 2 expected failures; 212 passed | - |
| `2229118a2` | hosted | 64 files | 1,900 passed, 3 expected failures, 17 skipped | 51624856051 |
| `2229118a2` | hosted | 63 files | 3,012 passed, 3 failed (preparations, `a09b9d7bc`), 13 expected failures, 32 skipped | 51631112870 |
| `fd8ad997d` | hosted | 7 team specs; the assistant's specs; 19 http specs | 17, 46 and 92 passed | 51635554753, 51637301492, 51638883045 |
| `fb4961cda` | hosted | backend list | 2,965 passed, 10 failed (9 preparations, `76159827b`; 1 known), 20 expected failures, 51 skipped | 51648014069 |
| `f3a8c176c` | hosted | whole browser suite on the stand-in server | 572 passed, 2 failed (both known: `training-state.spec.ts:182`, `result-fixes.spec.ts:108`), 53 skipped | 51658576042 |
| a draft of C | hosted | backend list, 137 files | 4,801 passed, 6 failed (5 preparations; 1 known), 20 expected failures, 59 skipped | 51660758772 |
| a draft of C | hosted | real trainings | 2 passed, 1 failed (the fault of B, repaired in `eb5eadeb6`), 1 skipped | 51673202154 |
| `eb5eadeb6` | server | real trainings: segmentation 1, patches 3, anomaly, detection and classification 7 | all passed | - |
| `b05997bf3` | server | the four groups of the first rows above | 222, 38, 161 and 213 passed | - |

The known backend failure is the round trip of `test_team_relocation`.

**A lane that can hide an empty process.** `mvg pytest` divides its files over three processes. One of my lists named two files in one word; that process ended with code 4 and ran nothing, and the summary did not say so (run 51676740220: 3,416 passed, two of three processes). That run is not counted here. For the two runs of the backend list above I read the exit code of each process.

### 9.8 For the examiner

Read first: `explanation_access._waiting_lines` (9.4); `line_inference.evaluate`, where `photoPixels` stands beside `linePixels`; `inspection.sorted_copy`, where this branch's third reason is gone; `inspection_region.for_prediction`; `open_gate_fixture.py`.

**The pieces, in the order in which I would read them after that.** `model_binding.evaluation_files` and who asks it (10.2); `designation.known_misses` and `later_results.py` (10.1, 10.4); `localization_gate.inspection_refusal` and its two readers in `designation.py` and `home_summary.py` (10.5).

**Not done or not checked.**

- The look at the three changed pages at both sizes (ruling h) is not in this pass. The dialog, the result page and the operation page were looked at only where 10.2, 10.3 and 10.5 say so.
- Not run: the whole backend suite, the whole http and team folders, the line-PC and Windows lanes, anything with a GPU or pretrained files.
- A reject that was recovered from a process that ended names its picture only through the ledger's index (9.4). I read this path and did not test it in this pass. The examiner ran it and found that the picture was missing there; repaired and tested in 11.2.
- Nothing of the branches that come next was run together with this one. For the label branch there is a reading and a trial merge (10.4).

**For the coordinator to decide.** The intake API still takes photos for a model that may not inspect; a weak model that already operates stays (both 10.5).

## 10. After the walk and the group review

### 10.1 R193: every known miss asks for a reason (`fb4961cda`)

**The walker's state on this tree.** It was reproduced on `68d7bb429` plus tests, before any change: a model with no stored miss and two under today's labels. The preview carried `regionEvaluation.missed: 2`, the warning was empty and no reason was asked. The merged tree had the defect as well.

`designation.known_misses` is the one answer now. It reads every record of the candidate in the preview, at any depth, and the figures of the model list. Its result is `candidateMisses` in the preview: the dialog takes its numbers from it, and the server takes the warning from it.

| Miss the dialog can show | Where it is read from | Asked before | Asked now by |
| --- | --- | --- | --- |
| Stored validation or test, today's good label | `candidate` | yes | `known_misses` |
| Test photos | `candidateTest` | yes | `known_misses` |
| Line photos, also those that were held | `candidateField.missed`, `heldMissed` | yes | `known_misses` |
| The same photos under the label roles of the training | `candidateTraining.evaluation` | yes | `known_misses` |
| Validation of the search, misses and defects classified as good | `candidateTraining.validationMissed`, `validationMisclassifiedDefects` | yes | `known_misses` |
| The newest evaluation under today's labels and region | `passCriterion.regionEvaluation.missed` | **no** | `known_misses` |
| The evaluation behind the pass rule | `passCriterion.facts` | **no** (same evaluation as `candidate`) | `known_misses` |
| The figures of the model list, which the dialog falls back to | `training_options.listed_metrics` | **no** | `known_misses` |

- `test_designation_reasons_2026_12_25.py` walks every field of `DesignationPreview` whose name says that it counts a miss. It fails for a new one that the function does not know.
- The figures of an evaluation that does not stand (`evaluation_not_upright`) are not given. The reason is required there in any case.
- `training_options.listed_metrics` was moved out of the model list without a change, so that both read the same figures.
- A required reason has at least two readable characters (`designation.reason_given`). Blanks, fillers and control characters do not count. In the dialog the confirming button is off until then, with the sentence `지정 사유를 두 글자 이상 적으십시오.` beside it.
- **Expectations changed in the same commit:** `web/e2e/result-decision.spec.ts` (two places), `web/e2e-http/operation.spec.ts` (two) and `patch.spec.ts` (one). They pressed the button to get the sentence; the button is off now and the sentence is there from the start. No expectation of a backend test changed.

### 10.2 R196: an evaluation counts only for the files it measured

Four commits: B `5886a7fd5` (the record of a training), A `0094a4be0` (models of an earlier version), C `b5e12f67e` (the designation, the result page, the tests' preparations), and `eb5eadeb6`, a repair of B that only real trainings showed (below).

**One question.** `model_binding.evaluation_files(project, model_id, entry, present)` answers whether the stored evaluation was made with the files that the model has now: yes, no, or not known, with the origin of the record.

| Asked by | What hangs on it |
| --- | --- |
| The comparison table, `training_options._score` | Figures are compared only for a record that measured them (`evaluation`) |
| The designation, `_preview` and `designate`, the first one too | Warning, required reason, and the sentence about whose evaluation is shown |
| The facts of a pass, `designation.stored_pass_facts`, beside `stands` | No facts unless the answer is yes |

**States.** The answers are the same with the release locks closed and open; the tests run both.

| Record of the shown evaluation | The dialog says | The designation asks | Counts for a pass |
| --- | --- | --- | --- |
| Names the present files (`evaluation` or `training`) | nothing | nothing more | yes |
| Names other files | `다른 모델 파일의 평가입니다`, with both steps: evaluate again to see figures, train again for a pass | a reason (`evaluation_other_files`) | no |
| None, or one that names no file | `모델 파일 기록이 없는 평가입니다`, with the same two steps | a reason (`evaluation_files_unrecorded`) | no |
| Either of the two rows above, then a complete evaluation of the present files | one quiet sentence with its date | nothing more | no: only the training's own evaluation opens a pass |
| Noted at the first start of this version (`upgrade`) and unchanged since | one sentence: the evaluation cannot be proved to be of these files, and when they were noted | nothing more | as before this version; see R207 |

- A partial evaluation, or one of files that changed again afterwards, leaves the warning.
- Another warning, such as a known miss, keeps its place; the sentence about the files stands beside it.
- An operating model whose files changed keeps `model_files_changed`, and the stop of the binding stands.
- Files that change between the preview and the designation give 409 `designation_changed`.

**Origins.**

| Origin | Who writes it | When | What it proves |
| --- | --- | --- | --- |
| `evaluation` | The engine that evaluates | Beside the evaluation; it reads the files before and after | The evaluation measured these files. A change during the evaluation leaves a record that names no file |
| `training` | The server, `note_training` | In the step that takes the training into the model's record, under the same lock, before a designation or another evaluation is possible | These were the files at that step. It holds the end of the training and the time of the note; a change between the two is not seen |
| `upgrade` | The server, `note_earlier` | Once, at the first start of this version for the data of a project | Nothing about the evaluation. It finds every change after that. For the operating model it holds the files of its designation |

**Per task.** A few lines were enough for each, so all of them write it at their own evaluation now. `training` is left for an engine that wrote no record.

| Task | Where the engine writes it |
| --- | --- |
| Whole-photo classification | `modelFiles` in the evaluation (as before) |
| Classification by the earlier engine | Not by itself. Its evaluation rests on the `training` record while the files are still the ones noted there, before and after the evaluation; otherwise there is no record |
| Patch classification, anomaly, segmentation, detection | `evaluation-files.json` beside the evaluation |

**Conditions of A.** The marker `evaluationFilesNotedAt` lies in the project's own data, so it travels with a restored copy. A second start writes nothing. A note that was taken away is not written again. A record that exists is never written over. The four "model from before" cases keep their expectation. `PassFacts.files` hands the origin to whoever asks for the facts, and nothing hangs on it. **R207** (an `upgrade` record opens no automatic pass once that lock opens) is not built here.

**Preparations.** Fourteen tests or shared test helpers that write an evaluation by hand (eleven at first, three found by the runs) got the record from `backend/tests/evaluation_record.py`, and five fixtures of `web/e2e-http` got it too. No assertion was changed.

**What only real trainings showed.** The first form of B was wrong, and all tests with hand-written models passed on it.

- The end of a training writes its origin into `model_meta.json`. For segmentation, anomaly and patches that came after the evaluation, so the record never matched: every such model would have asked for a reason and given no facts. No wrong pass was possible. The origin is written before the evaluation now.
- The training process reported its end before that write. A server that noted the files in between had a record of files that were about to change. The write comes before the report now.
- Five tests with real engines (segmentation, detection, patches, anomaly, classification) now expect that the record names the files that the finished model keeps.
- A temporary probe over 55 test files listed the tests that lost facts only because their hand-written evaluation had no record. Those are the preparations above. What it still lists are cases of this rule itself and cases that change the model files on purpose. The probe is not in the tree.

**The look** (1366x768 and 1920x1080).

- Only the new warning: the red box, the reason field and both buttons are in view at once. The confirming button is off until a reason is given.
- A model from before: one grey sentence above the verdict, the button is on.
- After an evaluation of the present files: a quiet sentence with the date, no warning.
- The longest dialog with this note added: the buttons and the sentence beside them stay whole in the row at both sizes.
- The result page: other files: a yellow notice with the button `현재 이름표로 다시 평가`; noted at the first start or evaluated again: one grey line. Clear space to the heading at both sizes.

**Found and left.**

- The first start of this version takes as long as reading every finished model once.
- A model whose files cannot be read at that start stays without a record, and so without facts, until it is trained again.
- The model report, the forecast, the charts and the "current" column of the dialog also show stored figures. They do not carry the sentence.
- `patch-results.json` is not part of the identity of the model files; that was so before.

### 10.3 S396: the dialog at 1366x768

The batch already kept the row of buttons in place (`4c7f3a6ed`, later than the tree of the walk). The look on this tree, with the longest dialog there is, still found two things at 1366x768: the content ended evenly above the row, so nothing showed that it goes on, and the reason field was out of view while the sentence asked for it.

- The row has a line above it. The sentence beside the buttons is a control that moves to the field.
- At 1366x768: title, both models and the table are in view at first, then the workload and the first notes. The buttons and the sentence are whole in the row. After a press on the sentence the warning, the field, its hint and the buttons are in view together.
- At 1920x1080 everything down to the reason field is in view at once; only the folded details lie below.
- `result-fixes.spec.ts` opens this dialog at both sizes, also with the details unfolded and scrolled to the end, and expects both buttons and the sentence whole in view.
- The content was put together from a real answer of the server with every note added that can stand beside the others. No single model of the test data has them all.

### 10.4 R223: a miss of a later evaluation or of a stored comparison (`b05997bf3`)

`known_misses` had read the evaluation of the training and the newest evaluation for the present region only. An older evaluation with a miss, and every stored comparison, were not asked about.

`later_results.misses` (a new file) reads them all; `known_misses` finds its answer in the preview as `candidateLaterResults`.

| Stored result | Read before | Read now |
| --- | --- | --- |
| Evaluation of the training | yes | yes (`candidate`, `candidateTest`, `candidateTraining`, as in 10.1) |
| Each later evaluation (`evaluations`) | the newest for the present region | every one for the present region |
| Each stored comparison (`comparisonScores`) | no | every one for the present region |

- **Today's labels.** Each photo is asked again: a photo that a person has corrected to good is no miss; one that was corrected to a defect is one if the model called it good. Another normal class does not take a recorded miss away.
- **Today's region.** A result of another region is not counted.
- **What cannot be asked again** (the photo is gone or replaced, it has no label now, the input record cannot be read, an old result has totals only) counts as it was recorded.
- **The dialog** says it in one line under the figures: `새 운영 모델 · 다시 평가한 기록(…)에서 놓친 불량 2장 · 모델 비교 기록에서 놓친 불량 1장. 현재 이름표로 센 수입니다.` Of each kind it names the result with the most misses. The warning, the required reason and the refusal are those of 10.1.
- **An evaluation of other model files (10.2) counts here as well.** Its miss asks for a reason; it never opens anything.
- **Expectation changed:** `test_the_walk_finds_every_record_of_a_miss` lists the records of the preview; the two new ones are added.
- **Preparation changed:** the frozen photos of `model_from_before` have their name now, as real ones have; a comparison reads it.
- A region setting that cannot be read is no reason to leave a miss out: the miss counts.

**How this meets R222 (the label branch, `96871077b`).** Read there: section 20, point 2 of its report, `missed_evidence.py` and its `designation.py`. Checked with a trial merge that touched no tree; nothing of it was run. My commit was finished before I read it, and its shape fits: `candidateMisses` can be null and the dialog then shows no count, so nothing was changed.

My lines in `designation.py`: the field `candidateLaterResults` of `DesignationPreview`; the docstring of `known_misses`; in `_preview`, the two lines after `records = dict(…)`; the import of `later_results`.

| Place | Whoever merges second | git marks it |
| --- | --- | --- |
| `facts_for` | both branches return five values, and the last one means something else: `again` here, `unread` there. It needs six | yes |
| Unknown figures | `unread` comes from `missed_evidence.unreadable` and from nowhere else. For such a candidate `later_results.misses` and `_listed_metrics` are not asked, and `candidateMisses` is null. It must not be three zeros, because that reads as "nothing missed" | **no** |
| Order of the warnings | `results_unreadable` last in the code, so that it goes before all others, also before `missed_defects` and the four about files and upright reading | yes, in part |
| `later_results.misses(project, state, …)` | give it `missed_evidence.overlay(project, state)`. Here a photo whose label is good today is no miss any more. There a miss stands until two people have settled it. With the plain state, one person's correction would take the miss out of the choice | **no** |
| `stored_pass_facts` (two places) | `keep_misses` first; `of_these_files` only on a result, because `keep_misses` can answer None | yes |
| `DesignateDialog.tsx` | the refusal of R225 stands before `unreadWarning`; `unread` goes to the cells as there | yes, in part |

`later_results` has no word of its own for "unknown". A stored result that is no readable record (for example `comparisonScores` that is not a table) is passed over there; after the merge `unreadable` names it before it is asked. A test for the merge: a later evaluation with one miss, the photo then relabelled as good by one person, and the choice still asks for a reason.

### 10.5 R225: a model that may not inspect does not become the operating model (`e21effcad`)

**Two things differ from the handoff.**

1. **The server refuses no start of an inspection.** Only the two start screens of the web do (folder inspection and live inspection). `localization_gate` held the 10 % rule alone, and used it to hold the automatic pass. The intake API, the line and the assistant take photos for a weak model. This commit does not change that.
2. **The measured model does not fall under the 10 % rule.** It found 21 of 51 marked defects (41 %). It fell under another rule of the result page: it located a defect in 16 of 43 defect photos (37 %), and 70 % is asked. That rule was written twice, in the web and in the home summary. A designation that asked for `insufficient_localization` alone would still have accepted the measured model.

**One answer:** `localization_gate.inspection_refusal(task, result)`, with three reasons: `few_located` (10 % of the marked defects or fewer), `few_photos` (less than 70 % of the defect photos), `box_limit` (not measured). The sentence is there as well. A test compares it with the web's text.

| Who asks | Before | Now |
| --- | --- | --- |
| Result page, both start screens | the web computed the 70 % itself and read the 10 % from the reason of the held pass | the server's answer (`inspectionRefusal`) |
| Next step on the home page | its own copy of the rules | the same function (`recorded_refusal`, saved files only) |
| Designation, and the return to an earlier model | did not ask | 409 `model_may_not_inspect` with the sentence of the result page |
| Designation dialog | the warning on misses, with a field for the reason | the reason of the refusal; field and button are off |
| Model list, comparison table | `운영 모델로 지정…` | `지정 제한 확인…` |
| Operation page without an operating model | "check the result, then designate" | when no model may inspect: "운영 모델로 지정할 수 있는 모델이 없습니다" |

Reading the 10 % from the reason of the held pass had a gap: an overdue sample, an unknown input or a return of the model replaces that reason, and the start screen then no longer knew that the model was weak. The answer does not depend on it now.

**Uses of the operating model that are not an inspection.** I looked at every reader: pre-drawn boxes and the order of labelling (they take the latest model when none operates), the comparison on line photos (its baseline), the reference of the drift watch, the measurement of acceleration, reports, trends, retention of models. None needs a weak model to be designated, so I did not stop to ask.

**What stays, for a decision:**

- A weak model that already operates stays. Its designation is not withdrawn at the start of this version, although a model without an approved pretrained file is (`undesignate_unapproved`). All its pass candidates go to a person. (This was not true for a model that became weak because the threshold was raised; see 11.1.)
- Nobody can go back to a weak model that an earlier version accepted.
- The intake API still takes a weak model.
- A model that was trained with the pretrained file switched off can still start a trial under `few_photos`, as before. Its designation is refused by `pretrained_required`.
- The model list reads saved files only. For a review threshold at which nothing was evaluated it says nothing, and the dialog decides.
- The stand-in server of the web gives no answer; only then does the web decide as before.

**My lines in `designation.py`:** the class `InspectionRefusal`, `DesignationPreview.inspectionRefusal`, the function `inspection_refusal`, `NOT_DESIGNATED`, the last argument in `_preview`, and three lines in `designate` after `pretrained_required`.

**Tests:** `test_may_inspect_2026_12_25.py`: the measured numbers for detection and for segmentation, both limits, the return, the box limit, the order of the refusals, the threshold of the list, the sentence. Web: `denseReading.test.ts`, `result-fixes.spec.ts` (both sizes, with the answer of the real server).

**An assertion that changed, in the same commit:** `web/e2e/result-decision.spec.ts`, the case `dense-poor`. It opened the folded part of the result page and designated the model that "may not inspect". It now asserts that the button is not there.

**The look** (1366x768 and 1920x1080). The result page has no button for the designation; one bold sentence says why, with `놓친 불량과 비슷한 사진 더하기` as the next step. The dialog says the refusal in the red band; the field and the button are off, and everything is in view at both sizes. Sentences about a hold of the automatic pass are not shown beside a refusal. The operation page says that no model can be designated and leads to the results.

## 11. After the examiner's delta on `ac3a2ede7`

### 11.1 R289: a refused model gets no pass on its own word (`c4a72be7f`)

**The rule.** `localization_gate.policy` takes the evaluation at the threshold in force and asks `inspection_refusal`. A refusal gives the existing reason `insufficient_localization`. Field evidence, a manager's exception and the starting mode do not clear that reason (`field_evidence.permission`). There is no new reason and no new sentence. The change of the threshold is accepted as before.

| Case | Before | Now |
| --- | --- | --- |
| Refused at the threshold in force, enough field evidence | passed in the folder, live, on an opened line and in the single photo test | re-check at every door |
| Good at the raised threshold, enough field evidence | passed | passes (the control in the test) |
| Segmentation at a raised threshold | every matched area counted as found, whatever its confidence | only areas at or above the threshold count (`located_at`) |
| Settings kept by a live inspection of an earlier version, or by a record | the old answer stood | asked again where they decide about a pass (`with_refusal`) |
| Single photo test | the gate only | also the criterion of the stored evaluation and the inspection region, with the hold in `reason` |

**No saved evaluation at the threshold in force.** The run gave this:

- The gate made the evaluation at the first question and kept it, before this change as well.
- When it could not be made (the photos of the evaluation are gone), the photos went to a person. But the page of the project and the list of all projects failed with an error. They open now, and the reason is `insufficient_localization`: "검증에서 불량 위치를 찾는 성능을 충분히 확인하지 못해 자동 합격을 보류했습니다."
- The result page still answers 502 in that case, as before. It has no figures to show.
- So no new reason, sentence or evaluation step was needed.

**What comes with it.**

- An operating detection model with a changed threshold is evaluated once more after the update. The record that the earlier version kept does not say how many photos were located. This happens at the first page or photo that asks, and that one waits for it.
- For a segmentation, `validationRecall` in the result page counts at the threshold in force too, so the figure and the refusal agree. The class table and the marks in the photos below stay as the training measured them.
- A photo that the model would pass now gets `trial_run` in the single photo test when the model is not the operating one, as in a folder inspection.
- One name differs: where the gate holds a detection, the single photo test says `unverified_empty_detection` and a folder inspection says `pass_candidate_held`. Both are re-checks, and the page shows the same sentence for both.
- Reading a text and restoring a picture pass no part, so the single photo test is unchanged there.

**An assertion that changed:** none. `test_field_evidence.py` hands the gate an evaluation where it handed counts.

### 11.2 R290: a kept reject knows its picture (`9921aa0e8`, repaired in `a616fe895`)

`keep_reject` keeps the picture's identity with the reject, by `inspection_evidence.pixel_identity`, the function that gives it everywhere else. `_recovered` hands it on to the ledger's index.

**The run** (`test_a_reject_of_a_process_that_ended_before_the_comparison_is_known_by_its_picture`): the reject is recovered from a process that ended before the comparison, a first person passes it, and the second check is pending. A possible second person gets no map from the same file, and none from another file of that picture. The first person keeps the map.

**The cost for one rejected part: 0 ms more.** The comparison with earlier photos reads the picture of every line photo once. That one reading stands before the model now, its result is kept with the reject, and the comparison uses it again (a test counts one reading). The reading itself takes about 35 ms for a JPEG of 5 megapixels, and between 7 ms (JPEG of 1280x960) and 264 ms (PNG of 12 megapixels). These are medians of 15 readings on the development server.

**A fault of my own on the way.** My first version (`9921aa0e8`) read the picture between the model's reject and the first write of it. A process that ended during that reading lost the reject, and the resend got a pass. `test_retry_after_process_exit[after-ng-82]` found it on the hosted lane. In `a616fe895` nothing stands between the reject and its write any more.

### 11.3 P3: the note of the first start

R196 A stands as built, and nothing changes here. The premise "nothing opens in this release" is held by the locks series, which this head does not contain: the release gate requires its locks in force on the released head, and R207 (an evaluation with the origin `upgrade` opens no automatic pass until a new training) is built there, in `stored_pass_facts`.

### 11.4 R292: kept comparison answers and the model files (`1bca87bd7`)

The key of a kept answer names the model files now. After the files changed, a new comparison judges the photos again. Two things belong to it:

- A comparison no longer repeats the training's evaluation when that is known to have measured other files.
- What the earlier files missed is still told at the designation. That is on the side of asking.

Answers that an earlier version kept have no such part, so the first comparison after the update judges the photos again. Where the files cannot be named, the key does not say so, as before.

### 11.5 S482: the closed reason field (`f305b6554`)

A field that takes no input has a grey ground, a lighter border and no handle to resize. The rule is for every closed text field (`.input:disabled`), not for this dialog alone. Looked at in the dialog of a refused model at 1366x768 and 1920x1080: the field is told apart from an open one, and the whole dialog is in view.

### 11.6 Runs

Nothing ran on the Mac. The product code of the end is `a616fe895`. Only the reading of the picture in `line_inference.evaluate` differs between `f305b6554` and it.

| Commit | Where | What | Result | Run |
| --- | --- | --- | --- | --- |
| `a616fe895` | hosted | 61 backend files that read the line, its answers or the evidence function | 2,171 passed, 20 expected failures, 4 skipped | 51761693002 |
| `a616fe895` | hosted | 17 files of `web/e2e-http` (threshold, single photo, line, designation, operation, journey) | 94 passed, 1 skipped (needs `anomalib`) | 51771216130 |
| `a616fe895` | hosted | 6 files of `web/e2e` (result page, comparison, application, pre-labelling) | 34 passed, 1 failed (known: `result-fixes.spec.ts:108`, as in both whole runs of 9.7), 1 skipped | 51774372418 |
| `a616fe895` | server | `test_one_verdict_at_every_exit` | 222 passed, 29 expected failures | |
| `a616fe895` | server | the withheld line file, `test_model_bundle` | 2 passed and 1 expected failure, 20 passed | |
| `f305b6554` | hosted | types, lint, unit tests, build of the web | passed | 51748901927 |
| `f305b6554` | hosted | backend list, first half, 54 files | 1,446 passed, 1 failed (the lost reject of 11.2), 31 expected failures, 29 skipped | 51750841120 |
| `f305b6554` | hosted | backend list, second half, 54 files | 1,629 passed, 1 failed (`test_team_relocation`, below), 24 skipped | 51755075779 |
| `f305b6554` | server | the examiner's `test_ex_weak.py`, and `line_record` of `test_ex_doors.py` | 25 passed, 10 passed | |
| `f305b6554` | server | withheld files of the first group | 18 passed, 2 expected failures | |
| `f305b6554` | server | the closed reason field, both sizes | 2 passed | |
| `c4a72be7f` | server | `test_operating_model` with `test_model_bundle`; evaluation files, orientation, designation reasons, later results | 112 passed, 161 passed | |

The lost reject is repaired: `test_retry_after_process_exit` passes on `a616fe895`, on the server and on the hosted lane.

`test_team_relocation.py::test_installation_round_trip` is not from this branch. This head holds the change that shows it and not the repair. With the repair of the restore (`5997f9026` and `775563168`, both in the batch) laid on top for one run on the server, the file passes (2 passed). With `775563168` alone it still fails.

### 11.7 Not done

- The second pass waits for the head of the batch: the merge, the look at the three changed pages at both sizes (ruling h), the sentence for R282 in `limits.md` and the sentence for the update notes.
- Small points 2 and 5 of the examiner went to the late additions (R291).
- Not run: the whole backend suite, the whole http and team folders, the line-PC and Windows lanes, anything with a GPU or trained weights. In the new tests only the output of the network is a stand-in.
