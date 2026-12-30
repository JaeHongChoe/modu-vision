# The line path joined with the verdict outputs (2026-12-23)

Joined head `eb22b4286` merged into the line branch at `f7884be6d`: merge commit `b99a11fe9` (a real merge, no rebase).
Product code did not change after `ef8222b29`; every later commit changes tests, a browser fixture or documents only.
The rules named here (C1 to C5, "one current verdict", R3) are those of `verdictout-report-2026-12-23.md`, sections 2, 4, 5
and 9, and of the design record `line-concurrency-design-2026-12-22.md`, section 11.

## 1. Conflicts

| File | Chosen | Rule |
|---|---|---|
| `calibration.py`, `field_evidence.py`, `review_queue.py`, imports of `decision_records.py` | both sides | no contradiction |
| `carried.py` (`line_word`) | joined question; a good on an unproven photo says nothing against the picture | R1 |
| `decision_reasons.py`, `operations_status.py`, `SourceDecisionChanged` | both lists of codes; `capture_unproven` once | one reason code per fact |
| `operation_trends.py` | joined side | one place for "capture not proven" |
| `decision_records.py` | joined notices and history; the line's shape `for_line` last | R3 |
| `line_inference.py` | the line's exit; `restore_held` and the private stop questions removed | C1, C2, one current verdict |
| `pass_stops.py` | line conditions as entries of `CONDITIONS`; any exception is "cannot tell" | one list for every exit; the stricter outcome |
| `verdicts.py` | joined rules; the line's duplicates removed | one rule in one place |
| `LineReview.tsx`, `DecisionsPanel.tsx`, `messages.*.ts` | both outcomes; the joined words for a good opinion | one vocabulary |
| `administrator.md`, `line-connection.md`, `api-v2.md` | joined rules with the line's own sections | C1, C2, C3, one current verdict |
| generated types | made again from the merged tree | |
| tests | see section 3 | |

## 2. Conditions of the line in `pass_stops.CONDITIONS`

`capture`, `refused`, `line_basis`, `line`, `change_watch`, `being_written`, `rejected_elsewhere`. The last one is asked of a person's
pass on a line record too, so a later reject of the same picture elsewhere holds it. `Condition.to_line` marks what is asked of a person's
pass only when the line itself asks again; the refusal is kept (`refused`), and from then on every exit says re-check until a person decides anew.
`line_answer` and `line_resend` lost their marks; new rows: `line_decision`, `stands_now`, `automatic_pass_stop`.

Defects found by the join and closed:

- The drift report ended with an error on a line's reject with an unproven photo that no person had looked at (`KeyError: 'humanVerdict'`,
  `drift.day_rows`; the joined head has the same line). `067514eed`, test `test_unproven_side_values_2026_12_22.py::test_such_a_record_adds_to_no_count_of_passes_or_good_parts`.
- The line manual spoke of photos drawn for the second check and of a dispute that ends with the next decision. `caf0112fb` (C3 and the settlement rule).

## 3. Tests whose expectation changed

| Test | New expectation | Rule |
|---|---|---|
| `test_line_pass_stop_2026_12_22.py` (rows of a stopped pass) | 재검 with `recordedVerdict`; a reading error is `pass_unconfirmed` | one current verdict |
| `test_crosscheck_existing_linehard_2026_12_22.py::test_listing_and_export_after_criterion_hold` | 재검 | one current verdict |
| `test_crosscheck_linehard_2026_12_22.py::test_repeated_assignment[timeout]` | stored word unchanged, the lists read 재검 | one current verdict |
| `test_drift_hold_paths.py::test_the_hold_stops_a_line_pass_and_its_release_leaves_the_record` | the pass from before the hold reads 재검, `recordedVerdict` 합격 | one current verdict; a hold since the arrival counts after its release |
| `test_waiting_pass_outputs_2026_12_22.py::test_a_line_pass_is_not_notified_while_a_resend_of_it_is_refused` | 200 with 재검, was 409 | a resend is always answered |
| `test_line_capture_2026_12_22.py::test_a_pass_a_person_gave_the_same_picture_is_no_way_around_it`, `test_line_pass_not_released_2026_12_22.py::test_a_photo_people_passed_in_an_inspection_is_no_pass_on_the_line` | no pass is repeated, whatever is released | C1 |
| `test_line_answers_2026_12_22.py::test_a_line_is_told_what_was_decided_and_nothing_about_who_did` | 재검 `settlement_open` while the defect opinion stands | settlement rule 2 |
| `test_unproven_side_values_2026_12_22.py::test_such_a_record_adds_to_no_count_of_passes_or_good_parts[NG-*]` | the record stays 불합격; a good on a part rejected first is counted nowhere | first answer reject |
| `test_notice_fields_2026_12_23.py::test_a_decision_notice_says_what_was_decided_and_not_by_whom` | the notice of a line record has no person's word and no history; the old expectation stays for an inspected photo | R3 |
| `test_crosscheck_paths.py::test_line_resend_answers_the_current_decision_after_a_person_rejected_it` | `changedAt` is empty for a line | R3 |
| `test_verdict_merge_2026_12_22.py::test_a_line_part_is_not_passed_on_a_persons_pass_of_identical_pixels_from_another_photo[NG]` | the reject names its inspection (`decisionSourceRun`), not the decision | R3 |
| `test_assistant_decision_preview.py::test_line_approval_includes_undo_effect_but_not_operator_identity` | a record that was never scored cannot be decided | rule of the confirmation route |
| `test_one_verdict_at_every_exit.py` (`_notice_rows`) | no history in a line's notice | R3 |

Set-up only, assertion unchanged: tests that need a pass carried by an earlier release use `test_carried_decisions.as_an_earlier_release_answered`;
`test_crosscheck_perf_2026_12_20.py::test_overlapping_line_photo_retains_busy_hold` reads the score from the ledger (no answer has it);
`test_verdict_enumeration.py::test_real_stack_every_sequence_on_a_line_record` gives its records a line key and keeps the evidence gate open;
`web/e2e-http/line_review_fixture.py` gives its project the model that judged the photos.

## 4. Strict marks

Removed: `AT_ITS_TURN` (`line_answer`, `line_resend`); X21; L7 and L20 of `test_crosscheck_linehard_2026_12_22.py`; the 34 marks of
`test_line_first_reject_2026_12_22.py`; the mark for `rc-line-1` on the count `[field evidence]`.

Left:

| Mark | Reason |
|---|---|
| L1, L2, L4, L6, L9, L10, L18 (`test_crosscheck_linehard_2026_12_22.py`) | only a released line pass shows them; closed in what ships (`PASS_RELEASED = False`) |
| X19 (`test_crosscheck_line_server_2026_12_22.py::test_new_exposure_same_code`) | needs the identity of a part, not in this round |
| `test_review_security_third_fx_linehard_1_2026_12_22.py`, item 3 | line pass, next release |
| `STILL_OPEN` in `test_one_verdict_at_every_exit.py` | locks series |
| `field_evidence.summarize counts a confirmed reject of the line as caught` | `rc-line-1` |
| "Part B (C4):", `test_crosscheck_resultcounts_2026_12_22.py`, `SB-fx-verdictout-1-2` | marks of the joined branch |

## 5. Failures that come with the joined head

Each of 1 to 11 was run at `eb22b4286` itself and fails there too. None of them is in code of the line path.

1. `backend/tests/test_inspection_runs.py::test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic[False]` and
2. `[True]`: `inspection.py:1981 stopped_passes` reads the catalogue inside the commit step; `threading.BrokenBarrierError`.
3. `backend/tests/test_inspection_runs.py::test_grouped_rejection_returns_every_copy_before_the_next_stale_pass_can_commit`: `['NG', 'REVIEW', 'NG', 'OK'] == ['NG', 'OK', 'NG', 'OK']`.
4. `backend/tests/test_inspection_carry.py::test_worker_carry_block_and_resolution`: `'REVIEW' == 'OK'` (line 200).
5. `backend/tests/test_inspection_carry.py::test_running_inspection_uses_new_target_on_next_photo`: `'REVIEW' == 'OK'` (line 502).
6. `backend/tests/test_inspection_carry.py::test_review_can_confirm_or_overturn_an_automatic_detection_reject`: `'REVIEW' == 'OK'` (line 554).
7. `backend/tests/test_crosscheck_paths.py::test_upgrade_that_returns_a_stale_repeat_takes_its_copy_out_of_the_pass_folder_once`: the copy never reaches the pass folder; time limit in `until`.
8. `backend/tests/test_crosscheck_paths.py::test_real_model_passes_nothing_by_itself_and_repeats_only_a_standing_decision[detection-boxes-True]` and `[segmentation-masks-True]`: `None == 'OK'` (C1).
9. `backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_raise_during_read`: `[XPASS(strict)] C6`.
10. `backend/tests/test_crosscheck_verdict_round6_2026_12_22.py::test_concurrent_settings_and_decision`: `assert not 1` when the setting 0 is saved last (6 of 8 repeats at the joined head, 4 of 8 here).
11. `backend/tests/test_crosscheck_verdict_round6_2026_12_22.py::test_settlement_and_dispute_same_revision`: `assert False == True` when the second good opinion is saved first (6 of 8 repeats at the joined head).

Not run at `eb22b4286` by me; a later commit of the joined branch corrects each of them:

12. `backend/tests/test_review_verdict_fixes_2026_12_18.py::test_the_upgrade_follows_withdraws_or_marks_unverified_each_line_pass_of_an_earlier_version`: `'재검' == '합격'` (`b8455eb20`).
13. `web/e2e-http/review-state.spec.ts`: "같은 사진 두 장을 키보드로 연달아 확정하면…" (line 627, `[1, 1, 2]`) and "원래 검사에서 판정이 바뀌거나…" (line 781, `'OK'`): a carried pass, C1 (`e5d2b5a8b`).
14. `web/e2e-team/waiting-pass.spec.ts:158`: expects a waiting pass after an undo, C2 (`13590558e`).
15. `web/e2e-team/review-claude-guard.spec.ts:100`: no reject among the photos, all `pass_candidate_held`; it failed the same way before the join.

## 6. Runs

The whole backend suite was not run (coordinator's rule).

| Lane | Head | What | Result |
|---|---|---|---|
| `mvg` 51188968961 | `ef8222b29` | 27 files of the line and verdict rules | 785 passed, 6 failed, 35 expected failures |
| `mvg` 51198434173 | `5446c2a58` | 37 further files | 2081 passed, 8 failed |
| `mvr` | `5446c2a58` | 37 further files | 941 passed, 8 failed, 12 skipped, 3 expected failures |
| `mvr` | `ef8222b29` | 11 of the 27 files | 390 passed, 5 failed, 25 expected failures |
| `mvr` | `e182c23fd` | the changed files and both security files | 292 passed, 2 failed, 15 expected failures |
| `mvr` | `e182c23fd` | `test_review_security_third_c_fx_verdictout_1_2026_12_23.py` | 5 passed |
| `mvr` | `fa91a2e02` (same content) | `test_verdict_merge_2026_12_22.py` | 7 passed |
| `mvr` | `2db357447` | enumeration of line records on the real stack | 1 passed |
| `mvr` | `c0b177683` | `line-review`, `line-confirm-click` in the browser | 6 passed |
| `mvg` web 51208738007 | `e182c23fd` | types, lint, unit tests, build | success |
| `mvg` line 51211171581 | `fa91a2e02` | `integrations/tests` on Linux | 558 passed, 45 skipped |
| `mvg` team 51216975021 | `c0b177683` | 6 specs | 17 passed, 2 failed (14, 15) |
| `mvg` http 51218493285 | `c0b177683` | 5 specs | 25 passed, 2 failed (13) |

Every failure of these runs is listed in section 5 or was a test of section 3 that was corrected afterwards and passes since.

## 7. Known consequences

- A good on a part the line was told to reject is an opinion. The random sample of rejects therefore no longer learns from line rejects that the
  model rejects good parts, and automatic reject is not suspended by them. More good parts may be scrapped unnoticed; no defective part passes.
- When the second check is switched on, catches confirmed by one person wait for their second and open no gate, so earlier passes of the model read as 재검.
- The later rule that the last notice a receiver holds equals the current verdict meets `decision_records.for_line` and the notices of `line_answers`.

# Second merge: the joined branch at `d5f283f2a`

`git merge d5f283f2a`, merge commit `2eca57625` (parents `1c0d1fdbf`, `d5f283f2a`; no rebase). Sections 1 to 7 above describe the
first merge and stay as they were, except that section 9 names what was missing from section 4.

## 8. Conflicts, hunk by hunk

| File, hunk | The line path | The joined branch | Kept | Rule |
|---|---|---|---|---|
| `decision_records.py`, import | `verdicts` | `record_recovery` | both | no contradiction |
| `decision_records.py`, `SourceDecisionChanged.reason` | `not_delivered` | `record_damaged` | both codes | one reason code per fact |
| `decision_records.py`, `decision_response` | the hidden record also loses `changedAfterFirstReply` | the block is new: only what was said is hidden, the current verdict and the reason from before stay | the joined block; `changedAfterFirstReply` added to the fields it removes (it tells that somebody changed the answer) | section 12, the reader's role |
| `decision_records.py`, `_deliver_one` | a line's notice has the shape `for_line` | `return True`; the last look moved into `_still_newest` | the joined flow with `for_line` in front of `notice_body.decision` | R3; section 11 |
| `drift_watch.py`, `tick` | a hold is announced before its first wait (`line_stops.writing`) | a look that changes nothing opens no transaction (`_take_up`) | the joined look first, then the announced step | the stricter outcome; section 16 |
| `drift_watch.py`, functions | `_reaches_hold` | `_take_up` | both | no contradiction |
| `field_evidence.py`, `apply` | a look never registers a unit; its number is only computed | a look registers a unit, but not a preview of the assistant | the line path: no look registers, so a preview does not either | only a transaction that records a decision may write what later draws rest on |
| `inspection.py`, before `change_decision` | the decorator that announces a reject | the new function `shown_photo` at the same place | both; the decorator stays on `change_decision` | no contradiction |
| `operations_status.py`, import and `WithdrawnLinePass.reason` | `line_flights`; `not_delivered` | `notice_follow`; `record_damaged` | both | no contradiction |
| `pass_stops.py`, `CONDITIONS` | `capture`, `refused`, `line_basis` | `inspection_there`, `ledger_agrees`, `unlinked_reject` | all six; `line_basis` moved behind `inspection_region` | the more specific reason is named first (coordinator, 11:41) |
| `review_queue.py`, import | `line_stops` | `live_copies` | both | no contradiction |
| `test_one_verdict_at_every_exit.py`, `ON_PHOTOS`, `ON_THE_LINE` | `line_decision` | `followed_copy` | both | every way out has a row |
| `line_review_fixture.py` | the model is added when it is missing | the model is added always, with the reason | the joined comment, the condition of the line path | the same fix twice |
| `line-connection.md`, 6.4 | the line's answers to a resend | an upgrade is told with one number | the line's text with the joined sentence | section 11 |
| generated types | | | made again on the server with both generators | |

`line_inference.py` had no conflict: the joined branch did not touch it.

**Merged without a conflict, and changed by hand.** `review_queue.second_in_review` is new in the joined branch: the second person's
decision in the ordinary review. It takes the project's lock itself, before it reaches the functions that announce a reject to the line
answers. A second person's reject that waited there was unseen by a line answer recorded before it. It is announced now for the whole call,
like the other three ways (`line_stops.announces`; test `test_line_join_2026_12_23.py`, which holds the lock and looks).
`line-connection.md` 6.4 said that an undo brings back any earlier reject; since section 10 of the joined report it is another person's only.

**The correction notices and the line.** `notice_follow` asks `pass_stops.Stops.reason` for the verdict of now, and for a line record that would
be told as a pass also what the record answers now (`decision_records._answered`). It does not ask the stops that only a line's own request
asks (`line_basis`, `change_watch`, `being_written` for a person's pass; `line_inference._pass_refused`): a notice can say 합격 of a person's
pass that the line itself would be refused, and says 재검 from that refusal on. The line's entries are in the same list, so each of
them sends its one correction, in the line's shape. The table of `test_notice_follow_2026_12_23.py` has a row for each of the four.

## 9. Tests whose expectation or set-up changed

Missing from section 3 (found by the examiner):

| Test | Change | Rule |
|---|---|---|
| `test_line_pass_stop_2026_12_22.py::test_a_listing_asks_again_for_another_input_and_after_a_change_of_the_evidence` | replaced by `..._asks_once_for_each_input_and_again_for_the_next_page`: only a new `Stops` asks again | each request, file and notice makes its own `Stops`; no cache lives longer |
| `test_line_answers_2026_12_22.py::test_a_line_is_told_what_was_decided_and_nothing_about_who_did` | the forbidden word is `"settlement"` in quotes | the reason code `settlement_open` contains the word and is allowed; the event of that name is not |
| `test_line_pass_not_released_2026_12_22.py::test_a_photo_people_passed_in_an_inspection_is_no_pass_on_the_line` | first merge: the reason was no longer pinned. Now pinned again: `source_decision_changed` for the repeated pass of an earlier version, `pass_candidate_held` for a new request, whose model now calls the photo good (automatic pass is not open for that model) | C1; section 6.4 of the line manual |
| `test_line_first_reject_2026_12_22.py` | `reject_sampled` is False in two places | set-up: a drawn reject is answered 재검, and the subject of the file is a first answer 불합격 |
| `test_unproven_side_values_2026_12_22.py::test_such_a_record_adds_to_no_count_of_passes_or_good_parts[NG-*]` | the control photo is another picture (a person's reject of the same picture holds it as a re-check). The early return is gone: a reject drawn for a person while automatic pass is held is passed by a person and must be seen by `trendPassed`, `failToPass` and `overturned` | a control that can fail |

At this merge:

| Test | Change | Rule |
|---|---|---|
| stand-ins of `stored_pass_facts` in five files of the line path | `split="test"` | set-up: later the condition opens only for test photos; those with a miss name it too, so that they prove the miss |
| `test_notice_follow_2026_12_23.py` | four rows: `capture`, `refused`, `line_basis`, `being_written` | every condition has a row |
| `test_line_join_2026_12_23.py` | new: order of the reasons; the announced second opinion | section 8 |
| `test_notice_follow_2026_12_23.py` | the numbers of the joined branch are unchanged; the record `line-pass` that the project of the line path starts with is taken out before they are counted (`without_the_line_record`) | set-up |
| `test_notice_follow_2026_12_23.py::test_the_setting_reaches_the_models_pass_of_a_line` | new: switching the second check on closes the gate a one-person catch had opened, so the model's pass of a line is told as 재검, and as 합격 again when it is switched off | the condition `line` asks the evidence of now |
| `test_line_answers_2026_12_22.py`, `sender.infer` | takes a file name, `part.png` when none is given | set-up |
| `test_crosscheck_line_server_2026_12_22.py::test_webhook_retry_after_reject` | the record gets its inspection's file, as the joined branch did in its own copy of the test | set-up: `inspection_there`, a pass is only sent while its inspection can be read |

## 10. Marks

Counted from the syntax tree (backend, integrations and web together; expected failures):

| Head | Expected failures | Skips |
|---|---|---|
| line path before (`1c0d1fdbf`) | 35 | 96 |
| joined branch (`d5f283f2a`) | 29 | 95 |
| merged | 34 | 96 |

The merge adds the nine marks of the line path to the joined 29 and removes three of `test_one_verdict_at_every_exit.py` (the counter says
four, because it also counts the decorator around a marked parameter).

| Mark | State | Reason |
|---|---|---|
| `AT_ITS_TURN` (the line's answer and the answer to a resend) and the row of the field evidence (`_evidence_counts`) | removed | they pass with the line path |
| L1, L2, L4, L6, L9, L10, L18 (`@unreleased`) | left | they describe a pass at the line; none is released (`PASS_RELEASED`) |
| X19 | left | needs the origin of the physical number, which comes with the pass of the line |
| SB-fx-linehard-1-3 | left | next release, with the pass of the line |
| `STILL_OPEN`, and the evidence that counts a confirmed reject as caught | left | the row of rc-line-1, not of this branch |
| J6, J6b | came with the joined branch, left | open there: a stored line pass follows the setting of two people only with the next contract of the line |
| the others | came with the joined branch, left | its report |

## 11. What ran

After the merge commit `2eca57625` only tests and this report changed, no product file. Each file counts once, with its last version.

| Lane | What | Result |
|---|---|---|
| development server, one process for each file, four at a time | 121 test files: the 72 that either side of the merge changed, the 49 others that name a resolved core file or read the settings preview | 4321 passed, 6 failed, 44 expected failures, 13 skipped |
| hosted, web (run 51283454716) | types, lint, unit tests, build | passed |
| hosted, line (run 51284196325) | `integrations/tests` | 558 passed, 45 skipped; all five cases of `test_soak.py` ran and passed |
| hosted, team (run 51288189378) | line-review, line-resume, second-check, waiting-pass, review-claude-guard, roles | 18 passed, 1 failed |
| hosted, http (run 51289403849) | line-review, line-confirm-click, line-keys, line, review-state, apply | 29 passed |
| hosted, browser (run 51294029165) | line, review-state | 18 passed |

The hosted run of the backend files (51270539495, at `2eca57625`) gave no result: the machine lost its connection after about 70 minutes. The
same files ran on the development server instead. Two of the 121 files had one case corrected after their full run and only that case
or the whole file was run again: `test_line_pass_not_released_2026_12_22.py` (26 cases, then the corrected one) and
`test_crosscheck_line_server_2026_12_22.py` (whole file).

**Failures, all of them inherited from the joined head** (the same six tests, with the same errors, fail in the run 51261894121 of `d5f283f2a`):

| Test | Error |
|---|---|
| `test_crosscheck_resultcounts_2026_12_22.py::test_blind_repeat` (OK, NG) | the summary has no `secondChecks` |
| `test_v2_photo_organize.py::test_today_reads_pending_work_without_initializing_unused_stores` | a store is not there: `(False, [])` for `(True, [])` |
| `test_review_realdata_fixes_2026_12_18.py::test_upgrade_recounts_stored_evidence_and_closes_a_gate_that_no_longer_holds` | 97 for 94 |
| `test_assistant_settings_preview.py::test_approval_binds_current_settings_and_effective_defaults[approved-review_settings]` | the request ends as failed |
| `test_crosscheck_verdict_round6_2026_12_22.py::test_read_across_raise_and_decision` | the awaited step is not reached in 30 seconds |
| `web/e2e-team/second-check.spec.ts`, the shortcut case (hosted team lane; named by the coordinator) | the closing sentence does not appear |

**Not run:** the rest of the backend suite and of the browser specs; the Windows line-PC job, whose files belong to another branch; training journeys.
The repaired head of the joined branch is not merged yet; the files it touches are run again then.

# Third merge: the joined branch's repair round at `3b8020416`

`git merge 3b8020416`, merge commit `d1e093fe4` (parents `ed705aec4`, `3b8020416`; no rebase). It holds the resolutions only. What the merge
made necessary is in `b151b6bb5`. The resolutions of section 8 are kept.

## 12. Conflicts, hunk by hunk

| File, hunk | The line path | The joined branch | Kept | Rule |
|---|---|---|---|---|
| `inspection.py`, before `change_decision` | the decorator that announces a reject | the new function `unmatched_pass` at the same place | the function first, then the decorator directly above `change_decision` | the announcement belongs to the function that stores the reject |
| `pass_stops.py`, `Stops.reason` and `_of_record` | `to_line` goes through `_of_record` into `_first` | `_of_record` is split: `_given` makes the pass, `_first` asks; new `rejected` | the joined split and `rejected`; `self._first(self._given(record), to_line)` | the joined block stays, the change of the line path goes into it |
| `pass_stops.py`, the pass of a line record | `self._first(Pass(...), to_line)` | `return Pass(...)` | the joined line; `to_line` is asked in `reason` | the same |
| `operations_status.py`, import | `line_flights`, `notice_follow` | `notice_follow`, `unstarted` | all three; both reason codes (`not_delivered`, `record_damaged`) are there | no contradiction |

A test fails without each of the two guards. Taken out in a copy of the tree on the server (`/tmp/fx-linehard-1/guards/`):

| Taken out | Fails |
|---|---|
| the decorator above `change_decision` | `test_line_prerequisites_2026_12_22.py::test_no_pass_while_a_hold_or_a_reject_waits_to_be_written[reject]`, `[both]` |
| `to_line` in `_first` | `test_one_verdict_at_every_exit.py::test_a_line_is_refused_a_persons_pass_after_a_change_and_then_every_exit_says_so` |
| the announcement in `carried.ensure` (section 14) | `test_line_join_2026_12_23.py::test_a_reject_that_the_comparison_writes_back_is_announced_before_it_waits`, `::test_a_comparison_that_fails_ends_its_announcement` |
| `legacyState` among the removed keys (section 13) | `test_line_join_2026_12_23.py::test_a_hidden_line_record_keeps_what_an_earlier_version_stored_to_itself` |

## 13. Merged without a conflict, looked at again

| Place | Found |
|---|---|
| `decision_records._deliver_one` | `for_line` stands in front of `notice_body.decision`; the round's `except (CannotTell, *ODD)` is before it |
| `decision_records.decision_response` | `changedAfterFirstReply` is among the removed keys. New: `legacyState` (what an earlier version had stored, with the names in its second check) is removed too; its last reader in the function is `pass_stops.ended`, before that block |
| `decision_records.dispatch` | `line_answers.recover` stands before `queue_alerts`, guarded for each project |
| `review_queue.py` | both announcements: `review_action`, `second_in_review` |
| `field_evidence.apply` | no `register`: a look shows the count and stores nothing |

**Two rules for every branch, asked of the code of the line path.**
- One record that raises holds itself: `line_answers.recover` read all rejects that a stopped process had left in one transaction. One that could
  not be read stopped the others in every round, and the alerts of the project with them. Now it stays where it is, is named in the log once, and
  its request gets no pass (`test_line_join_2026_12_23.py::test_one_kept_reject_that_cannot_be_read_holds_only_itself`).
- Stored evidence read by a key: `line_inference.evaluate` reads by index only what it has just made itself; the evidence of earlier inspections
  comes through `inspection_evidence.history`, which the round made strict. The line path shows a photo's verdict nowhere of its own; a line record's
  is asked of `pass_stops`.

No text of the line path advises 다시 평가 after an upgrade. At the start of a project the line path has no step of its own: `recover` runs in the
loop, guarded for each project.

## 14. Ways of the round that store a reject or end a pass and take the project lock

Paths are under `backend/api/v2/`.

| Place | Announced | Why, and the test |
|---|---|---|
| `carried.py` 1817, `ensure`: the comparison writes back a person's reject that the ledger lacks, and sets damaged records to 재검 | now, from before the wait for the lock to its release | `line_stops.writing` holds no lock while it waits, so the order of the locks is the same and there is no new wait. The two tests of section 12 |
| new ways into `ensure`: `compare_again` 1703 (after an upgrade step), `ledger_exchanged` 1688, `ask_again` 1695, `settings_back` 439, `begin_again` 451, the follow-up loop 2437, `inspection.start_project`, `unstarted.start_again` and `inspections_again` | by `ensure` | each of them ends in `ensure`, also the calls before `second_in_review` (`inspection.py` 2774), `change_decision` 2603 and `review_region` 2720 |
| `inspection.change_decision` 2597: the round lets everybody decide a pass whose record cannot be matched | was | the decorator covers the new way too |
| `review_queue.second_in_review` 888, rewritten in part | was | `test_a_second_persons_word_in_the_review_is_announced_before_it_waits` |
| `carried.py`, `flush` after the comparison (`return_to_review` 1435) | needs none | it follows a reject that is stored by then |
| `field_reviews.transaction` 182 | needs none | the count of evidence and the catalogue; the word itself comes through `review_action`, which is announced |
| `live_copies.py` 956, 1117, 1144; `second_check_raise.py` 143; `notice_follow.py` 254, 383, 459 | needs none | files and notices; no word of a person is stored |
| `unstarted.failed` and `pass_stops.settings_round`: a project that did not start, lost settings | needs none | they take no project lock: the passes end in the same moment, and the last look before an answer reads it (`Stops.unread`) |
| `inspection_counts._upgrade`: an upgrade step holds photos | needs none | takes no project lock and stores no person's word; the comparison after it is announced |

So row R22 of the line-contract build is done here.

## 15. Tests

No expectation of an existing test changed. One set-up: `test_copy_folders_follow_2026_12_23.py`, the line record of
`a_line_reject_after_the_inspection_was_deleted`, calls `record_line` with the four arguments that the line path requires (`region_revision`,
`wait_limit`, `deadline`, `answering`), as every other test does. New in `test_line_join_2026_12_23.py`: the four tests named in sections 12 and 13. They send what a
screen or a line sends; no `override`.

## 16. Marks

Counted from the syntax tree: `ed705aec4` 34 expected failures, `3b8020416` 30, merged 35. No mark was removed or relabelled. One came with the
joined branch and stays: JR13 (R16, a resend that waits for a report being written longer than its time), which its reason gives to the
line-contract build. The others are those of section 10.

## 17. The lines of the additions file that name this branch

| Line | State |
|---|---|
| 24 (branch names) | done: no file of this branch has the prefix |
| 27 (SB-3, a replaced key) | left: next release, with the pass of the line; the mark stays |
| 40 | done: the conditions of the line are entries of `pass_stops.CONDITIONS` |
| 83, 187, 481, 683, 688, 755, 777, 785, 806 | not of this branch: the turns of others; `automatic_pass_stop` asks `Stops(...).reason`, so an entry they add is asked by the first answer, the resend and every list |
| 95 (two restore identifiers) | not applicable yet: no notice of this tree carries a restore identifier; it goes with the change that adds it |
| 112 | done: the settlement side of `inspection.py` is the joined one; the test ran (section 18) |
| 153 (C5, C10) | done: `test_line_resend_c5_c10_2026_12_22.py` |
| 162 (R1 to R3) | done before; `LINE` stays closed |
| 163 | left for the merge turn: `record_line` against rc-line-1; `test_soak.py` ran |
| 165 (the reviewer's server cases) | of `test_crosscheck_line_server_2026_12_22.py` all pass but `test_new_exposure_same_code` (X19, marked); of `test_crosscheck_line_round_2026_12_23.py` all pass; the case of `test_soak.py` about the identity passes on the hosted Linux machine, so neither machine nor code fails |
| 176, 339, 544, 637, 947, 1168, 1169 | nothing to do here |
| 293, 385 | done: `line_answer` and `line_resend` have no mark any more |
| 425 | done: the notices of the line follow, with a row for each entry |
| 457 | done: `rejected_elsewhere` is asked of a person's line pass too |
| 470 | done: both cases of `test_soak.py` use a real record |
| 503, 508, 510, 512 | the tests named there ran (section 18) |
| 521, 523, 748 | done at the second merge (section 9) |
| 707 | done: `inspection_region` stands before `line_basis` |
| 957 (R15) | left: a row of the line-contract build |
| 1172, 1175, 1177 | done: sections 12 to 14 and 18; the two sentences of sections 8 and 10 are corrected |
| 1181 (R22) | done: section 14 |

## 18. What ran

| Lane | Tree | What | Result |
|---|---|---|---|
| development server, `/tmp/fx-linehard-1/all/` | `b151b6bb5` | 133 test files: those that either branch changed, and those that name a resolved core file | 4611 passed, 2 failed, 45 expected failures, 13 skipped |
| development server, `/tmp/fx-linehard-1/copies/` | with the set-up of section 15 | the two failed cases | 2 passed |
| development server, `/tmp/fx-linehard-1/guards/` | the content of `b151b6bb5`, before its commit | each guard taken out; `with-guards.log`: all in place | the named tests fail; 7 passed |
| hosted, line (51307119402) | `b151b6bb5` | `integrations/tests` with `test_soak.py` | 558 passed, 45 skipped |
| hosted, web (51311737978) | `305fa3150` | types, lint, unit tests, build | passed |
| hosted, team (51314597928) | `305fa3150` | line-review, line-resume, second-check, waiting-pass, review-claude-guard, roles | 19 passed |
| hosted, http (51316235730) | `305fa3150` | line-review, line-confirm-click, line-keys, line, review-state, apply, viewer, operation | 35 passed |
| hosted, browser (51323756845) | `305fa3150` | line, review-state | 18 passed |

Each folder on the server has one log for each file and `summary.txt`; `head.txt` names the commit. After `b151b6bb5` no product file changed.
The two failures were the old call of `record_line` (section 15). All seven failures of section 11 are gone, `web/e2e-team/second-check.spec.ts`
with them. `web/e2e-http/waiting-pass.spec.ts` does not exist in this tree; the file of that name is in `web/e2e-team` and ran.

**Not run:** the rest of the backend suite and of the browser specs (`oriented.spec.ts` too), the Windows line-PC job, training journeys.

## 19. After the check of the third merge: a kept reject that is damaged in another way

On `eb441d201`, without a merge.

- **`line_answers.recover`.** All five columns are read as bytes, and each row is decoded inside its own `try`. One byte that is not UTF-8 in the text now holds that row only. The same byte in the request key or the decision number holds the row in `recover` too, but does not end like a damaged text and has no test (section 20). The `except` also takes `sqlite3.ProgrammingError`, `sqlite3.InterfaceError` and `OverflowError` (a number too large for the database). A locked or full database still ends the round as before: that is no property of one row.
- **Valid JSON that is not an object** is treated like a text that cannot be read: held, not deleted, named once. One small reader (`_kept`) does this for `recover`, `take` and `found`. `take` had the gap: it deleted the reject and the record became 재검 `processing_failed`. The resend now gets 503 `decision_pending`, as for any other damage. No caller was changed.
- **What stays as it was:** such a request gets 503 each time, and only the log names the reject. No screen shows it.

**The same reading in other places of a start or a round (item 3).**

| Place | Whose | State |
| --- | --- | --- |
| `field_evidence.apply`, the count of the rules | this branch (`dc8d0fb43`) | It read the keys of all rules as text, for every photo's policy. One damaged key made the policy of the whole project unreadable. Repaired in the same way (keys as bytes), with a test |
| `line_answers.recover`, the first look at the numbers | this branch | Repaired with the function |
| `line_keys.input_sources` | older | Reads names and error texts of all line keys of a project as text, in every round (`operations_status.status`). One damaged text stops the alerts of that project. Repaired in section 20 |
| `drift.day_rows`, `drift_watch` (the rows of the ledger) | older | Read all records of a day or a model as text. `decision_records.dispatch` logs an error of `drift.queue_alerts` for each project and goes on. Not changed |

**Runs** on the development server, only `backend/tests/test_line_join_2026_12_23.py` (logs in `/tmp/fx-linehard-1/kept/`):

- With the repairs: 11 passed (`repaired-kept.log` 4, `repaired-rest.log` 7).
- With `line_answers.py` and `field_evidence.py` of `eb441d201`: the damages `byte`, `form` and `value` fail and `cut` passes, because the third merge had repaired it (`without-kept.log`); the test of the damaged rule key fails (`without-rule.log`).
- The test drives a real round of `decision_records.dispatch` with three kept rejects, the first one damaged. The two sound ones become records with one notice each, and the project's stopped-input alert is queued.
- No other test file ran for this change, also none of the other files that use `field_evidence.apply`.

## 20. A damaged name or error text of a line key

On `ceb9dcd3e`, without a merge. All in `backend/api/v2/line_keys.py`; the texts are read as bytes and decoded one by one.

| Reader | One byte that is not UTF-8 before | Now |
| --- | --- | --- |
| `input_sources` (alerts and `/operations-status`) | no alert of the project left, and the page failed | the line is listed as "이름을 읽을 수 없는 라인" with the start of its number, or with "저장된 오류 내용을 읽을 수 없습니다." as its error; the alerts leave, the other lines are unchanged |
| `list_keys` (the administrator's list) | the whole list failed, so the name could not be repaired there | the key is shown without a name, like an old key whose name cannot be shown; renaming it repairs it |
| `_review` (the check before a rename or a revocation) | failed | as in the list; the revision still differs from that of the sound name |
| `key_name` (each photo of the line, commissioning) | by reading: each photo of that line failed before it was judged | no name, as for a key without one |
| `set_error`, `resume`, `error_number`, `record_photo` | read no text in Python; they write over the damaged one | not changed |

The model number of a line's last photo and the name of the person who issued a key are read the same way; damaged bytes show as replacement characters.
A sound name gives the same text and the same revision as before. `readable_name` now also refuses the characters that stand for damaged bytes; such a name could never be stored.

**Correction to section 19.** A kept reject with a damaged request key or decision number is not answered like one with a damaged text: the photo is judged again, or the request ends in 500. These cases, a missing decision number, `finding_of` and their tests are conditions of the commit that opens the line (row R29 of the line-contract build). `drift.day_rows` and `drift_watch` wait for the pass after the merges.

**Runs** on the development server (logs in `/tmp/fx-linehard-1/keys/`):

- `backend/tests/test_operations_stage2.py`, the only test file changed: 65 passed, in three parts (`stage2-a.log` 18, `stage2-b.log` 33, `stage2-c.log` 14).
- With `line_keys.py` of `ceb9dcd3e`, both new cases (name and error text) fail (`without.log`).
- Not run: the other files that use `line_keys`, `test_line_key_review.py` among them. The case of a photo sent by a line with a damaged name is tested at `key_name`, not with a request.

## 21. Fourth merge: the final head of the joined verdict branch

`0ce1b9eca` merges `d07536ddf` into `5304ac1ff` and holds nothing but the merge. After it: `f7a5c75d9` and `0e58884b9` (tests), `7086e96cf` (line manual).

**Resolved by hand (unlike git's own merge)**

| File | What stands there now |
| --- | --- |
| `pass_stops.reason` | the join's question first (a damaged assignment is `UNMATCHED`), then `self._first(self._given(record), to_line)` |
| `pass_stops._rejected` | the line half passes `catalogue=stops.state` and `deleted=deleted`; both halves answer `word.get("reason") or verdicts.CONFLICT` |
| `line_answers.ABOUT_THE_PART` | also `deleted_inspection_reject`; git marks no conflict there |
| `decision_records.dispatch` | imports `line_answers`, `operations_status` and `unstarted`; `line_answers.recover` stands inside the join's `unstarted.logged` block, so a failure there is logged for that project and stops no other |
| `operations_status.py`, line 16 | the union, with `line_flights` and `unread_notices` |

Kept as they were: the decorator `line_stops.announces` directly above `change_decision`, and the announcement in `carried.ensure`.

**Hunks unlike both parents because git combined both sides**, read and not edited: in `backend/api/v2/` `calibration`, `carried`, `decision_reasons`,
`drift`, `drift_watch`, `field_evidence`, `inspection`, `operation_trends`, `review_queue`, `verdicts`; `test_crosscheck_paths.py`, `test_operations_stage2.py`;
`administrator.md`, `api-v2.md`; both generated type files (generated again on the server: equal to the merged text); `messages.line.ts`, `messages.operation.ts`.

**One sentence about point b no longer describes the final head.** Without `catalogue` a person's line pass is still held for a reject of a deleted
inspection. What fails without it is the end of that reject: the agreement of its author as the second person stands in the project's settings, and a line record
would be held on. The test covers that case.

**Tests.** New in `test_line_join_2026_12_23.py`: a person's pass of a line record is held at the list, the CSV and the resend, with the reason;
the reject ends when its author agrees as the second person; a refusal for this reason makes the model's own record a re-check;
a released pass is refused with 503 while the ledger is not compared, leaves no record, and the same request passes afterwards.
Each guard was taken out once (`catalogue`, the reason, the entry of `ABOUT_THE_PART`, `to_line`, `_require_for_pass`): the named test fails each time.

Set-up of four joined tests, no assertion changed: three cases of `test_deleted_reject_2026_12_23.py` need the pass path that this branch keeps closed
(`line_passes`) and, for two of them, a record that names its line key. Before that the case "a reject holds the pass" passed for the wrong reason: nothing
passed at all. `spoil` in `test_record_recovery_2026_12_23.py` also finds a name in the text that SQLite's `json_set` writes, which has no space.

**Open, for a decision (decided and built in section 22).** The author of a deleted inspection's reject passes the line record itself: the record stays a re-check, while the text shown says that
the pass needs this person to judge the picture as good again. The rule of the joined branch counts only a word in a later inspection. That stricter rule is kept,
and the line manual (6.4) says so. Either the author's word on a line record counts too, or line records get a text of their own.

**Seen, not changed**

- When a deleted inspection's reject stops the model's own pass, the line's answer names a general reason (`changed_evidence` or `conflicting_decisions`), not this one. The verdict is a re-check either way.
- The exits of the line do not ask `pass_stops.starting`. No pass leaves the line today (`PASS_RELEASED` is false); it is a condition of the commit that opens the line.
- By reading: a damaged fingerprint or line key of a kept reject (row R29) no longer ends in 500; the marked text is compared and the answer is a 409.

**Runs**

| Lane | Tree | What | Result |
|---|---|---|---|
| development server, `/tmp/fx-linehard-1/final-all/` | `f7a5c75d9` | 39 files: 34 of the line set of 133, and 5 more of this merge | 2879 passed, 44 expected failures, 4 failed (the set-up named above) |
| development server, `/tmp/fx-linehard-1/final-rest/` | `0e58884b9` | the other 99 files of the line set | 1873 passed, 4 expected failures, 13 skipped |
| development server, `/tmp/fx-linehard-1/final-fix/` | the content of `0e58884b9`, before its commit | the three changed test files, whole | 17, 15 and 57 passed; the four failed cases are among them |
| development server, `/tmp/fx-linehard-1/final-guards/`, `final-fix/guard-*.log` | the same product code | each guard taken out | the named tests fail |
| hosted, line (51376897548) | `f7a5c75d9` | `integrations/tests` | 558 passed, 45 skipped |
| hosted, web (51412319746) | `ea8b2f49b` | types, lint, unit tests, build | passed |

The set ran in two parts at two commits; between them only tests and one manual page changed. The part of 99 files was first given to the hosted lane
(51387378561): that machine was shut down after about 50 minutes and gave no result, so the part ran on the server.

**Not run:** the rest of the backend suite, the team, http and browser specs after this merge, the Windows line-PC job, training journeys. No page was opened.

## 22. A word on a line record ends its author's kept reject

Decided after section 21: the sentence the page shows is the rule. `a37be099e`, on `3268eb156`.

**Rule.** A reject of a deleted inspection stands until its author says something else of the same picture later, in an inspection or on a line
record. Nobody else's word ends it. Where the author rejects again, that reject is asked instead.

**Built**

| Place | What |
| --- | --- |
| `carried.deleted_reject`, new helper `_said_on_the_line` | the words on the line records of the picture are compared like those of later inspections. These end nothing: a record that cannot be read, a word without its time, a trial, and a good on a photo that nothing proves to be this part's (the manual: such an opinion is not used for other records) |
| `notice_follow._line_records`, called by `schema` and `_create` | two triggers: when a line record is written, its picture is noted in `notice_look` in the same transaction |
| `line-connection.md` 6.4, `administrator.md` (deleting an inspection) | both sentences name the line record |

**Why the triggers.** The kept reject is asked for every record of the picture, so a word on a line record also changes other records. A plain good
leaves `line_words.word` empty before and after, so nothing told the notices to look; only their slow round found it (50 told records every 2 seconds,
over an hour for 100,000). On the unsafe side: a line record that is later marked `capture=unproven` loses its word, the other photo is a re-check again,
and the receiver still held a pass. There are two triggers, not one, because `decision_records.save` replaces the row, which SQLite
reports as an insert, while the mark on a record that is no pass is an update in place.

**The pass folder** needs no change: the round of the loop (once a minute) compares every file whose record says pass. After the unproven mark the
copy of the other photo leaves at the next round, so within about a minute, longer when an output folder does not answer.

**Tests** in `test_line_join_2026_12_23.py`, all new; no expectation of an existing test changed:

| Case | Test |
| --- | --- |
| 1, check off: list, CSV and resend | `test_a_reject_of_a_deleted_inspection_ends_when_its_author_passes_the_line_record` |
| 1, check on | `test_its_authors_pass_of_a_line_record_is_the_first_word_while_two_people_are_asked` |
| 2: list, CSV and resend | `test_a_reject_of_a_deleted_inspection_holds_a_persons_pass_of_a_line_record` (section 21) |
| 3 | `test_its_authors_reject_of_a_line_record_is_asked_instead` |
| 4 | `test_its_authors_older_pass_of_a_line_record_ends_nothing`, `test_what_its_author_said_on_a_line_record_has_to_be_a_word_on_the_picture` |
| 5 | the case of section 21, unchanged |
| notices, both directions, slow round off, also with a ledger of before | `test_the_receiver_hears_what_a_word_on_a_line_record_changes_for_the_same_picture` |
| pass folder, both directions | `test_a_copy_follows_what_a_word_on_a_line_record_changes_for_the_same_picture` |

Taken out once each: the new reading (case 1 fails, both tests, and case 3), both triggers, and the insert trigger alone (the notice test fails).

**Merge points for the next head of the joined branch**

- `carried.deleted_reject`: one line, `words += _said_on_the_line(db, pixels, state or {})`, after the loop over the inspections and before the `return`; the helper stands above it.
- `notice_follow.schema`: `_line_records(db)` before the early `return`, and as the last line of `_create`.
- Run after that merge: `test_line_join_2026_12_23.py`, `test_deleted_reject_2026_12_23.py`, `test_notice_follow_2026_12_23.py`.

**Seen, not changed**

- When the author's older pass stands on a record that the model had passed, the resend names `conflicting_decisions` while the list names the kept reject. This is the row about the general reason.
- The lookup by picture reads all of `line_words` (its index covers only rows with a word): 0.03 seconds for a million line records, measured in memory, and only for a picture with a kept reject.
- A line record of an earlier version whose picture was never noted is not found by its picture: a good on it ends nothing.

**Runs at `a37be099e`.** After it only this report changed.

| Lane | Job | Passed | Failed | Errors | Expected failures | Skipped |
|---|---|---|---|---|---|---|
| hosted, whole backend set (51421446755) | shard 0 | 1234 | 0 | 0 | 0 | 20 |
| | shard 1 | 1142 | 1 | 0 | 5 | 17 |
| | shard 2 | 2512 | 0 | 0 | 2 | 2 |
| | shard 3 | 1352 | 0 | 0 | 1 | 7 |
| | shard 4 | 1539 | 1 | 0 | 27 | 24 |
| | shard 5 | 1564 | 1 | 0 | 0 | 8 |
| | shard 6 | 1301 | 0 | 0 | 1 | 13 |
| | shard 7 | 1214 | 0 | 0 | 9 | 33 |
| | all shards | 11858 | 3 | 0 | 45 | 124 |
| hosted, line PC on Windows (51421446755) | the job | no counts | stops in the install step | | | |
| hosted, team (51421370477) | all specs | 77 | 1 | 0 | 0 | 2 |
| hosted, browser (51424190529) | four parts | 496 | 1 | 0 | 0 | 53 |
| hosted, http (51427081449) | the whole folder, eight parts | 439 | 2 | 0 | 0 | 8 |
| development server, `/tmp/fx-linehard-1/author/` | 11 files: the changed test file, notices, copy folders, three of the line, `test_waiting_pass_outputs`, `test_carried_decisions`, and the three `test_review_security_third*` that no hosted machine gets | 493 | 0 | 0 | 2 | 0 |

| Failure | Known? |
|---|---|
| `test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair` | known hosted one |
| `test_acceptance_service_sandbox.py::test_a_service_started_with_the_rendered_sandbox_writes_its_data_folder_and_nothing_else` | known hosted one |
| `test_crosscheck_join_recheck_2_2026_12_23.py::test_older_ledger_rewritten_in_place` | **not in the list.** It is the marked limit J2-5; on the hosted machine the limit does not show, and the strict mark makes that a failure. The joined branch's own hosted run 51397482036 has the same. On the development server the limit shows at this head, three times of three. Why the machines differ was not looked into; the mark was not touched |
| the Windows job: `InvalidCastException` in `install.ps1`, called by `windows_services.ps1` line 20 | known until the turn that repairs it; run 51305773834 stops at the same place |
| `web/e2e-team/admin-setup.spec.ts`, the summary case | known hosted one (pretrained files switched off) |
| `web/e2e/training-state.spec.ts` 158 | known hosted one (font) |
| `web/e2e-http/journey.spec.ts`, the anomaly case | known hosted one (no anomaly engine) |
| `web/e2e-http/oriented.spec.ts` 243 | known as intermittent, a row of its own; not run again here |

**Not run at this head:** the hosted line and web lanes (they passed at section 21; since then only `carried.py`, `notice_follow.py`, one test file and two manual pages changed), training journeys. No page was opened.

## 23. Fifth merge: the repaired head of the joined verdict branch

Commit 81e258836 (not the tip of its branch) into `4130d690d`, one merge commit. No other round was in work.

**The rule of the earlier merges holds:** the block of the joined branch stays and the change of this branch goes into it. No block of this branch
stands in the place of one of the joined branch.

### Files with hunks unlike both parents

| File | What it holds now, and why |
| --- | --- |
| `calibration.py`, `_reject_counts` | the join's "waits" (`UNSUPPORTED_GOOD`) and this branch's fields for a photo that nothing proves; both conditions are asked |
| `carried.py`, imports, `deleted_reject` | the join's loop with `opinions.whole` and `unsupported`; after it one line, `words += _said_on_the_line(...)` |
| `carried.py`, `_said_on_the_line` | points 1 and 2, no conflict mark; below |
| `decision_records.save` | point 3: the join's two branches, both behind `evidence` |
| `decision_records._sample_shown`, new | point 4: the join's rule that a sample assignment without content, or one taken back, is shown as none. It stands directly before `_held_now` in the list and in the answer to a person's decision (`stands_now`), so both say the same. It takes the assignment as it was before anything is hidden: my first form, inside `_held_now`, read it afterwards and took a sound audit sample for a damaged one (found by `test_blind_export_waits_for_current_audit_and_its_second_reviewer`, repaired in `3effd8f29`) |
| `decision_records.for_line` | new, no conflict mark: an assignment that is no object is not sent to the line. The answer has a form, and a damaged value in it was an error 500 in the place of a re-check |
| `field_evidence._assignments` | point 5: `CAPTURE_FIELDS` and the join's `unsupportedGood`; the filter by `countable` stays in `assignments` |
| `field_evidence._model_passed` | the join reads `automaticPass` with a default (the first version did not write it); `passWithheld` beside it |
| `field_evidence.summarize`, `refresh` | the join's `config.get("goodOnly")` with `_model_passed` |
| `field_evidence._FLAGS` | `passWithheld`, the one key this branch adds to an assignment: absent or true/false, in Python and in the query |
| `review_queue._LINE_WAITS` | the join's one condition. This branch's `_LINE_OPEN` is gone as a name: the re-check that a person has passed (nothing proves its photo) is left out inside `_LINE_WAITS`. The join's second half, a stored pass whose history does not support the good, is as it was |
| `line_answers.py` | point 7: three calls with `decided=False`, no conflict mark |
| `docs/rebuild/api-v2.md` | this branch's paragraph; the join's two sentences about `act.sampleUnreadable` stand behind the sentence that says where the history is given, because the answer to a line has none here |
| `apiTypes.ts`, `generated.ts` | made by the generators on the development server |

### The points

| Point | What was done |
| --- | --- |
| 1 | `_people` gets one reading |
| 2 | `opinions.whole` reads the form of a photo's entry and refuses every sound line record that holds a decision. Asked, and decided: a line record speaks only when its history is a list and `history_entries.of_line(entry, place)` takes every entry; otherwise it ends nothing. `supports_good` is not asked: the question is whether the author has spoken, not whether the record is a pass. Added to the parametrized test: a good and then an entry that is no object, a number that is not its place, a history that is a text or an object (J6-6) |
| J6-8 | `of_line` takes the reject that an older recovery wrote (`_recovered`) also with odd values in other fields. It cannot count as a good here: the form asks for `decision` "NG" and an act that says "NG", so the only opinion it can give is a reject; and it asks for no author, and a word of nobody ends nothing |
| 3 | `save(evidence=False)` counts nothing and takes nothing out of the count: `test_nothing_is_counted_or_taken_out_of_the_count_without_evidence` |
| 4, 5 | in the table above |
| 6 | `test_the_reject_stands_again_when_its_author_takes_the_good_on_the_line_record_back`: the list, the CSV and the request sent again, for another line record and for an inspected photo. The reason they name is `conflicting_decisions`, because an undo leaves the picture waiting for a person and that is asked first; that the kept reject stands again is asked beside it |
| 7 | `test_what_the_program_writes_ends_no_wait_for_a_damaged_assignment`: the three writers, each after a person's decision |
| 8, R85 | The question stands in `line_inference._pass_refused`, directly after `current_answer`, for the first answer and for a request sent again. It is not inside `current_answer`, because the route also writes the refusal into the record and tells the receiver (`keep_refusal`). The strict mark of `test_a_line_request_sent_again_is_answered_what_the_ledger_shows` is gone and both cases pass. New: `test_a_first_answer_is_no_pass_while_a_reject_belongs_to_no_known_photo`, `test_a_request_sent_again_for_a_damaged_assignment_is_answered_a_re_check` (five forms, a pass of the model and of a person), `test_a_reject_nobody_can_link_to_its_photo_holds_the_line_at_every_exit` (the request sent again is one of the exits). While `PASS_RELEASED` is False the reason stays `line_pass_not_released` |
| R129 | On this branch the answer to a line never carries `changedAt` (`for_line`, no word about people), so the error of the joined branch does not come up; no code was needed. `test_a_request_sent_again_for_an_entry_whose_time_is_no_text_is_answered_a_re_check`, five values, each 200 and a re-check |
| Two triggers | `test_a_change_of_a_line_record_is_noted_once_and_only_when_it_is_written`: once for each decision, also where `save` takes the record out of the count (J3-14); none for a look at the record, for a request answered from it or for the record of a photo. A refusal that is written into the record is noted once, since it changes what the record says |
| Kept by hand | `pass_stops.reason` (the join's `complete` first, then `_first(..., to_line)`), `_rejected` with `catalogue` and `deleted`, `ABOUT_THE_PART` with `deleted_inspection_reject`, `dispatch` with `line_answers.recover` inside `unstarted.logged`, line 16 of `operations_status.py`: each looked at after the merge and as it was |
| Keys and kinds | history entries: this branch writes none that the lists do not have. Assignment: `passWithheld`, in `_FLAGS` and in the lists of the generated test. No new key inside `fieldAssignment.config` |
| Files under an inspection | this branch asks for none of its own |

### Tests whose set-up or expectation changed

| Test | What changed |
| --- | --- |
| `test_line_join_2026_12_23.py` | new cases and tests, named above; no expectation of an older case changed |
| `test_unmatched_records_2026_12_23.py`, `test_a_line_request_sent_again_is_answered_what_the_ledger_shows` | the strict mark of R85 is gone; no assertion changed |
| `test_crosscheck_line_server_2026_12_22.py`, `test_webhook_retry_after_reject` | preparation only: the pass it stores has the history every version writes. The join repaired its own copy of the test in the same way |
| `test_history_entries_2026_12_24.py` | `passWithheld` in the lists, and the function that writes it among the ways that are compared with them |
| `test_crosscheck_join_recheck_6_2026_12_24.py`, `test_the_later_recovery_preserves_a_known_line_reject` (J6-1) | stricter, the mark stays: it asks the ledger too, before the request is sent again. On this branch the request alone made the three cases pass, for another cause (`stop_unconfirmed`: a recovered record does not say what was read when its photo arrived), while the ledger still says pass after the second good. The defect is there until the join repairs it |

**Taken out once each**, on a copy: `of_line` (1 case fails: a good, then an entry that is no object; the other damaged histories end nothing also without it, because `verdicts.line_events` reads each entry by the same function), `decided=False` (3), `evidence` in `save` (1), the form of the assignment in `for_line` (4), the last look of `_pass_refused` (13, both cases of R85 among them), `passWithheld` in `_FLAGS` (2), the part of `_LINE_WAITS` for an unproven photo (3), `_sample_shown` in `stands_now` (1).

**Seen, not changed**

- A request that is sent again for a pass with a damaged assignment writes the refusal `record_unmatched` into the record (`keep_refusal`). The person who passed it can then give the same answer again, which row R81 describes as refused. Without a kept photo the assignment stays, so the record stays a re-check until row R88.
- After the author's undo the reason that is named is `conflicting_decisions` and not the kept reject: the row about the general reason.

**The manual** (`docs/manual/line-connection.md`, the reasons for a request sent again): two rows, `record_unmatched` and `unlinked_reject`. Since this
merge the last look of `_pass_refused` can name both to a line.

### The runs

| State | Where | What | Passed | Failed | Expected failures | Skipped |
| --- | --- | --- | --- | --- | --- | --- |
| `b793ee496` | hosted, chosen backend files (51521087649) | 11 files: notices, first-day routing, the five of the history entries, one verdict at every exit, paths, copy folders, the list of verdict readers | 815 | 0 | 26 | 3 |
| `b793ee496` | development server, `/tmp/fx-linehard-1/m2/` | 136 files: the line set without the hosted ones, the files the join changed, and the `test_review_security_third*` that no hosted machine gets | 4,271 | 6 | 42 | 15 |
| `3effd8f29` | development server, `/tmp/fx-linehard-1/m3/`, `m4/` | the files of those six again: operation trends, line server cross-check | 58 | 0 | 1 | 0 |
| `3effd8f29` | the same | J6-1, the stricter test, three cases | 0 | 0 | 3 | 0 |
| `3effd8f29` | the same | the change noted once, and the record taken out of the count | 2 | 0 | 0 | 0 |
| `3effd8f29` | hosted, web (51537819272) | type check, lint, unit tests, build | green | | | |
| `3effd8f29` | hosted, line on Linux (51538691171) | `integrations/tests` | 558 | 0 | 0 | 45 |
| `3effd8f29` | hosted, team (51545826426) | the whole folder | 77 | 1 | 0 | 2 |
| `3effd8f29` | hosted, browser (51548183455) | the whole folder, four parts | 496 | 1 | 0 | 53 |
| `3effd8f29` | hosted, http (51549116908) | the whole folder, eight parts | 439 | 2 | 0 | 8 |

The six failures at `b793ee496`: two of `test_v2_operation_trends.py` (a defect of my merge, repaired with `_sample_shown`), one preparation
(`test_webhook_retry_after_reject`) and the three cases of J6-1, which passed under a strict mark. The large set was not run a second time after the
repair, only the files of the six and the two tests above.

**J6-1 at this head:** all three cases fail as expected. The ledger is asked before the request is sent again, and it still says pass after the second good.
The mark stays until the head of the join that repairs it is named.

| Failure at `3effd8f29` | Known? |
| --- | --- |
| `web/e2e-team/admin-setup.spec.ts` 560, the summary case | known hosted one (pretrained files switched off) |
| `web/e2e/training-state.spec.ts` 158 | known hosted one (font) |
| `web/e2e-http/journey.spec.ts` 1447, the anomaly case | known hosted one (no anomaly engine) |
| `web/e2e-http/oriented.spec.ts` 243 | known as intermittent; not run again here |

The last two are repaired on the trunk commit `ebec419af`, which this head does not hold.

**The whole backend set** was started by the coordinator for `3effd8f29` (51538049485), and these are the coordinator's numbers: seven of eight backend parts and the
line lane, 11,123 passed, 2 failed, 41 expected failures, 158 skipped. The two are `test_tls_and_supplied_pair` (known hosted one) and
`test_never_accept_an_unseen_draft[before_dispatch]` (short digits found inside a random hex value). The fifth part lost its machine and was started
again; its result is not in this report.

**After the code head** only this report and the two rows of the manual changed. `integrations/tests/test_install.py` was run on the development server for
the manual (`/tmp/fx-linehard-1/t11-manual.txt`): 6 passed, 2 failed, 2 skipped. The test that reads the manual's tables passes. The two failures are
`test_examples_parse_and_validate`, because `pymodbus` is not in that environment; they do not read the manual, and the hosted line lane at `3effd8f29` had no
failure. The two skipped ones need the packages of the installation.

**Not run:** the Windows line job (left out on purpose, the known cast in `install.ps1`), the assistant lane, training journeys on the development server.
No page was opened.
