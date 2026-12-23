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
