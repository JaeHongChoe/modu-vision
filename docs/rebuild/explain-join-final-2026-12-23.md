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
