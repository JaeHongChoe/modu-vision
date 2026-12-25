# Report: a pass that waits leaves nowhere as a pass (branch `fx-verdictout-1`, 2026-12-23)

**Final head of the code: `c5cbb08de`.** Later commits are documents only. Section 8 says what ran on it, and what did not.

Base: `fx-verdict-6` at `9e123be01`. The outputs table is `waiting-pass-outputs-2026-12-22.md`; it also lists the points left open. Test names without a file are in `backend/tests/test_one_verdict_at_every_exit.py`.

## 1. Items and commits

| Item | Commit | Tests |
| --- | --- | --- |
| R5-9 notices | `bf4708a3b`, `ad4237d52`, `9d28c993a` | `test_waiting_pass_outputs_2026_12_22.py`; `test_a_notice_waits_while_its_pass_cannot_be_compared_with_the_project` |
| R5-3 search, hold comparison, drift | `bc3e3e9d9`, `6267dbd9c`, `a8446e4bd` | `test_waiting_pass_outputs_2026_12_22.py`; `test_v2_operation_trends.py::test_a_waiting_pass_leaves_the_passed_only_when_it_was_counted_there` |
| R5-4, R5-16 evaluation list, label export | `05531ee82` | `test_waiting_pass_outputs_2026_12_22.py` |
| R5-5 assistant | `2b297ea6f`, `9d558e8d1` | `test_assistant_decision_preview.py`, `RunTimeline.test.ts` |
| R5-13 inspection table | `d4a2b5d2c` | `web/e2e-team/waiting-pass.spec.ts` |
| One folder decision for copies | `7ca42b625` | `test_the_folder_of_a_copy_is_one_decision_that_takes_further_conditions` |
| One list of stops at every exit (V8) | `7c077b0a6`, `8ad150a32`, `b4b57cf65`, `59674d8dc` | `test_a_named_condition_reaches_every_exit_of_an_inspected_photo`, `..._of_a_line_pass`, `test_every_way_out_has_a_row`, `test_every_condition_is_asked_of_every_kind_of_pass_or_says_why_not` |
| Opinions, disputes, agreements, region answers (V1 to V5) | `ed5946357`, `c227d0cf3`, `fcba1f4fc`, `98d97d333`, `d811aaad2`, `3946c3954` | `test_opinions_2026_12_22.py`, `test_verdict_enumeration.py` |
| Notice fields (V6) | `25940e5e3` | `test_notice_fields_2026_12_23.py` |
| Line passes drawn for a second person (V10) | `d332c2563` | its scenario was removed by C3 in the join; `test_crosscheck_paths.py::test_the_list_of_one_persons_line_passes_follows_the_present_setting` |
| Refusal text (V11) | `ea4ad1fc1` | web unit tests |
| Correcting one's own reject on a repeat; damaged record; preview | `2fdcb69fe` | `test_carried_decisions.py::test_a_reject_given_by_mistake_on_a_repeat_is_corrected_with_one_answer` |
| SC-fx-verdictout-1-1 comparison off the event loop | `88f74f950` | `test_review_security_third_c_fx_verdictout_1_2026_12_23.py` |

Not done here: V7 (publishing a live copy holds the project lock and the ledger write lock) keeps its strict mark for the trunk. In the candidate the name was chosen outside any lock and only the project lock was held around the rename, for automatic and repeated passes, since `35a772bff`. Both locks around choosing the name and moving the file are held since `ad4237d52`. V9 was in `c6b7214b4`; V12 needs nothing.

## 2. Functions

`decision_records.show_verdict`; `pass_stops.Stops(project, state, ledger).reason(record)` and `.photo(...)`; `copy_verdict.copy_verdict(label, item, facts, now) -> (label, reason)`; `opinions.reading(record, state)` with `standing_opinions`, `defect_opinion_stands`, `undisputed_defect_stands(record, state) -> bool`, `undisputed_good_stands`; `verdicts.capture_unproven(item) -> bool`; `carried.ready`, `require_ready`, `compare`; `operation_trends.held_as(row)`; `decision_records.CannotTell` with the held reason `project_unreadable`. API field: `handoutStop {code, message}`.

The comparison of a project (`carried.compare`) runs on one thread per project. A request waits at most `START_WAIT_SECONDS` (3 s) from its start on a worker thread (`access.enforce`), never on the event loop, and is then refused with 503 `upgrade_check_running`. After a failure the next try is `RETRY_SECONDS` (5 s) later; until then the answer is 503 `upgrade_check_failed`.

## 3. Undo as an exit

After the join no undo brings a pass back (C2), the model's or a person's. What stands after an undo:

| Record | What stands | Reason | What had been said |
| --- | --- | --- | --- |
| Photo, a reject still stands | reject | - | - |
| Photo, a pass would stand again (a decision, an agreed decision, a settlement, a region taken back) | re-check | `decision_undone` | `recordedVerdict` |
| Line record first answered with a reject | reject | the first answer's | history |
| Line record otherwise | re-check | `REVIEW` | `recordedVerdict` |

Tests: `test_an_undo_brings_no_pass_back` (8 changes of the project in between), `test_an_undo_brings_no_pass_of_a_line_record_back`, `test_the_undo_of_a_settlement_brings_back_the_reject_never_a_pass`, and two rows of `STATES`. The approval card says the same before the undo (`test_the_approval_card_says_what_the_server_does`).

One difference between a line record and a photo is left as the cut has it: a line pass that waits for its second person, changed to a reject by the same person and then undone, waits for the second person again, and that person's good makes it a pass. On a photo the pass has to be stated again.

## 4. What the cut changes at the exits

- **C1, no carried pass.** `pass_stops.CONDITIONS` starts with `not_repeated` (`carried_pass_ended`); every other entry asks only of the model's own and a person's own pass, and `NOT_ASKED` says so. After the comparison of the first start the record itself says re-check with the same reason.
- **C2.** Section 3.
- **C3, off or every pass.** `second_person` asks `decision_records.needs_second_check`; the present setting alone decides (rows "waits for its second person" and "the second check turned on and off again"). A file in the pass folder of a per-verdict copy moves to the re-check folder when the check is turned on (`test_round6_cut_2026_12_23.py::test_exported_pass_file_is_counted_and_moved_to_recheck[raise]`).
- **C4.** This branch stores and shows no statement that the second person is blind.
- A model's pass is a re-check while a person's word on the same picture elsewhere was taken back and not given again (row "the model's pass, a person's word on the same picture taken back", `conflicting_decisions`).

No call to `restore_held` is left. `supported`, `after_undo`, `adopt_lines` and `list_single_line_passes` still exist in the cut.

## 5. The join with the finished cut

Joined with `6b866d3bd` in `6fcee57b0` and with its follow-up `141e49779` in `eb22b4286`. `carried.VERSION` was 6 there (5 in the cut) and is 8 now, after the merges, so the first start runs both steps once: every record is derived from its history again, and every pass taken over from another record becomes a re-check.

| Conflict | Kept | Rule that decides |
| --- | --- | --- |
| `verdicts.py` | the cut's rule 6 in place of rules 6 to 8 here; rules 9 to 13 of this branch | C2. A region taken back is an undo, so no pass returns. A settlement as good whose reject is withdrawn afterwards waits for a stated pass |
| `carried.py` | both: the cut ends carried passes, this branch's index rows, line words and waiting for the comparison | C1; a confirmed region goes before a re-check word in the index because a reject outweighs it |
| `inspection.py`, `decision_reasons.py`, `inspection_contract.py` | both; the live copy asks the verdict under both locks | the check and the publication of a pass are one step (C5) |
| `team_upgrade_precheck.py` | the cut | C3: no share, no history of shares |
| `pass_stops.py`, `inspection_evidence.py`, `decision_preview.py` (no text conflict) | `not_repeated` added; `hold_answer`, `word_against` and the call to `restore_held` removed | C1, C2 |
| `test_carried_decisions.py` | the original's own pass goes back to a person after a reject elsewhere (this branch); later inspections wait and name no earlier pass (cut) | the stricter of the two for each photo |
| `test_review_verdict_fourth_2026_12_19.py`, `..._fourth_fixes_2026_12_20.py`, `test_crosscheck_verdict_round5_2026_12_22.py` | the cut | C2 |
| `test_verdict_enumeration.py` | the cut's model without a restored pass, this branch's region action and stated second opinion | C1, C2, rule 13 |
| `administrator.md`, `inspector.md`, `line-connection.md` | both, the undo and settlement sentences by the cut | C1, C2 |
| `inspection.copy_watch_results` (follow-up) | this branch: every folder, not only 합격, is chosen in the same step as the file becomes visible; from the cut: the caller's own writes are committed before that step | C5; the wider lock is the stricter one |
| `test_crosscheck_paths.py` (follow-up) | both assert the same outcome; the reject arrives while the bytes are written | C5 |
| `web/src/domain/inspection.ts`, `generated.ts` | both; the types are generated again | - |

The three merges after it:

| Merge | Conflict | Kept | Rule that decides |
| --- | --- | --- | --- |
| `fx-carried-1` `c2b3d3403` | `test_one_verdict_at_every_exit.py::WAYS_OUT` | the rows of this branch, which are the same rows | none needed |
| `fx-copies-1` `698297244` | `live_copies.py`; the two sections of `crosscheck-join-2026-12-23.md` | the merged branch's file; both sections | the folder of a copy follows the current verdict, and that branch is its owner (J7, J8) |
| `fx-verdict-6` `3bceb371d` | `inspection.py`, the row of a photo | both: `shown_photo` of this branch, and in it the merged branch's reading of the check at this moment (`checks_now`), so every caller of the row has it | J1: an answer reads the setting inside the change it answers |
| the same | `test_round6_cut_2026_12_23.py`, a pass undone after a reject | the same expectation on both sides, 재검 | the undo rule, section 10 |

Added in the join: the ledger names what sent a photo back (`reasons` holds the code after `changed_evidence`, `reasonDetails` shows only that sentence); `recordedVerdict` is also given for a pass that was taken back or that an undo does not bring back (`saidPass` in the evidence of a photo, `pass_stops.ended` for the ledger), never to a person who has to decide without knowing it; the report names the reason of a photo sent back to a person.

Two defects of the join, found by its runs and fixed in `839bfa712`: the decision list, the search and the exports answered 500 when a person had said good on a line photo not proven to show its part (`pass_stops.ended` was asked after the history had been changed for the reader), and one unreadable ledger record made the start comparison fail, which refused the whole project (`carried.index_gaps`).

An observation about the cut, left as it is: a line pass that waits for its second person, changed to a reject by the same person and taken back, waits again, and a second person's good makes it a pass. For a photo the pass has to be stated again.

**Rows of the exits table that wait for the locks series:** for every state with a stop, the five columns `summary_count`, `day_count`, `search_filter`, `pass_filter` and `to_confirm` (strict, `open, locks series:`). Rows for fx-linehard-1: `line_answer`, `line_resend`.

**The capture of 25 photos with 4 passes waiting for a second person:** on the joined head the 4 are in the card and the tab 재검, so the cards give 0 + 3 + 22 = 25, and the tab, the report and the CSV say 22 (`test_the_cards_the_tabs_and_the_files_of_one_inspection_add_up`, six photos, passes). Left for D3: the row still reads "합격으로 확정 · 두 사람 확인 대기" beside the 재검 badge.

For the other branches:

- fx-linehard-1: the first line answer and the resend call `Stops(project, state, ledger).reason(record)`; the two rows `line_answer` and `line_resend` are strict expected failures until then. The answer of a line decision or of its undo (`line_inference.confirm_line`, `settle_line`) still gives the stored word: a pass held by a stop answers 합격 while every list gives 재검. It should put the answer through `pass_stops.current`. A person's own line pass against a later reject elsewhere is also its part.
- rc-perf-1: `model_files` is one entry in `CONDITIONS`; it needs `modelFingerprint` in `basis` and in the line record.
- rc-drift-1: `field_reviews.py` copies `afterRevision` and `afterRegion` into its `secondOpinion` and uses `opinions.with_agreements`; its miss rule belongs in `operation_trends.held_as`; the renamed drift functions are read in `pass_stops._change_watch` and `_line`. Line records keep no hold state from their arrival, so only the present hold is read.
- ft-regionalign-1: a region hidden since the verdict becomes a condition at the join.
- ft-lineorig-1, vw-screens-1: `project_removal._open_work` reads `secondCheckPercent` itself.
- rc-line-1: two strict expected failures about the evidence counts of first-rejected line records.
- Everyone: an alert kind names its fields in `notice_body.ALERTS`; a stop that leaves a kind of pass out gives the reason in `NOT_ASKED`.

Changed parts of `verdicts.py` for the settlement branch: `fold` (settlements, undo, entries without an actor), `two_people`, `objects`, `undo_action`, `unsettled`, `photo`, `line`, `line_events`. Changed parts of `carried.py`: `index_rows`, `line_word`, `supported`, `original_changed`, `_queue_unsupported`, `_queue_passes`, `store_line`, `return_to_review`, `_scan`, `_records`, `_reread`, `_recheck`, `_relines`, `_reline`, `single_line_passes`, `checking`, `ready`, `compare`, `require_ready`, `ensure`.

## 6. What changes in stored records at the first start

Every photo and line record is derived again from its history.

- To reject: line records whose first answer was a reject and that were shown as a pass or a re-check; records whose reject was replaced or undone by an entry without an actor (reject or re-check).
- To re-check: passes one manager alone settled as good against a counting reject; passes resting on a good that was given before the reject; earlier versions' undo by another person over a pass, followed by one good; photos repeating a reject that one other person passed; a person's pass with a later defect on the same picture (a line word gets a new place in the order, so one extra return is possible); line records without a first answer (also marked and left out of the evidence); a person's good on a record whose photo is not proven to show the part; passes with a region confirmed as a defect.
- Region answers get their place (`regionHistory`). The stored data has no order for old agreements and region answers: an old agreement is read against the good, an old region answer is frozen in its stored place and marked unknown. New ones store `afterRevision` and `afterRegion`.

Trends follow the saved records; no stored count has to be filled again.

For the update notes: a pass that rested on a good given before the defect opinion goes back to a person. In the enumeration 2,610 of 29,007 line sequences and 3,281 of 53,897 photo sequences change, all towards re-check or reject. Of 3,737 real sequences, 0 count as favourable with an open dispute, compared against a second, independent reading (the reviewer had counted 32).

## 7. Existing tests whose expectation changed

| Test | Before | Now |
| --- | --- | --- |
| `test_verdict_settlement_2026_12_20.py::test_a_photo_disagreement_waits_until_a_manager_settles_it_with_a_reason` | pass | re-check `settlement_open`; pass after the author's undo |
| same file, `test_a_line_disagreement_waits_in_review_until_a_manager_settles_it` | pass | the same; `settlement` in the answer |
| `test_crosscheck_verdict_round5_2026_12_22.py::test_disabled_reviewer_reject_manager_settlement_and_undo` | one pass | no pass, `settlement_open` |
| `test_review_verdict_fixes_2026_12_18.py::test_an_undo_never_turns_another_persons_reject_into_the_models_pass` | pass after two goods | waits for a further person's good |
| same file, `test_an_index_that_disagrees_with_an_inspection_holds_the_photo_and_is_read_again` | not read | read once before the next request |
| same file, `test_a_reject_made_while_a_backup_runs_still_holds_after_the_restore[copy]` | re-check | the reject is repeated |
| `test_crosscheck_paths.py::test_disagreement_with_a_reject_does_not_restore_the_models_automatic_pass` | pass | re-check until a third person's good |
| same file, `test_a_line_reject_takes_effect_at_once_and_a_disagreement_waits_for_a_person` | settled pass | re-check; pass after the member's undo |
| `test_carried_decisions.py::test_conflicting_decisions_return_copies_and_name_the_reject` | the original keeps its person's pass | the original goes back to a person as well (`conflicting_decisions`) |
| same file, `test_upgrade_returns_stale_stored_copies_once_and_reports_the_count` | 1 before the check | 0 before the check |
| `test_decision_summary.py::test_summary_counts_current_direct_decisions_and_frozen_categories` | 3 passed, 2 waiting | 2 passed, 3 waiting |
| `test_crosscheck_resultcounts_2026_12_22.py::test_blind_repeat` | expected failure | passes, mark removed |
| same file, `test_disagreement_and_settlement` | a good settles it | a manager settles it |
| `test_operations_stage2.py::test_quality_webhook_alerts_keep_their_body_and_delivery_id_on_retry` | any body | the fields of the kind |
| `test_verdict_enumeration.py` | a settlement by one manager as good passed | it does not; the oracle follows |

Changed in the join:

| Test | Before | Now | Rule |
| --- | --- | --- | --- |
| `test_one_verdict_at_every_exit.py`, a person's pass and a confirmed region taken back | pass | re-check `decision_undone` | C2, 13 |
| same file, the undo cases (8 for a photo, 2 for a line record) | the repeated pass stood again or was stopped | no pass, whatever changed | C2 |
| same file, `NOT_ASKED`, the repeated case of the named condition | each condition asked of a repeated pass | `not_repeated` alone | C1 |
| same file, `test_a_region_taken_back_does_not_bring_a_pass_over_a_reject_of_the_same_picture` | `conflicting_decisions` | `decision_undone` | C2 |
| `test_carried_decisions.py::test_conflicting_decisions_return_copies_and_name_the_reject` | a fourth inspection waits | it repeats the reject | C1: the third photo never held a carried pass, so only the reject stands |
| same file, `test_a_reject_given_by_mistake_on_a_repeat_is_corrected_with_one_answer` | revisions of a repeat | revisions of a first answer | C1 |
| `test_verdict_settlement_2026_12_20.py`, photo and line | pass after the reject's author takes it back | re-check; a pass after it is stated again | C2 |
| `test_waiting_pass_outputs_2026_12_22.py`, the two approval cards of an undo | the pass returns or waits | re-check | C2 |
| `test_verdict_enumeration.py::test_a_repeated_reject_is_the_word_of_the_person_who_gave_it`, settled as good and then withdrawn by its author | pass | re-check; a pass after it is stated again | C2 |
| `test_crosscheck_verdict_round6_2026_12_22.py::test_undo_to_folder_settlement` (R6-20) | the manager's settlement alone was a pass before the undo | no pass before or after the undo | rule 2: a settlement as good is one good opinion and lifts no reject alone |
| same file, `test_settlement_and_dispute_same_revision` | a pass when the settlement was saved first | no pass either way | rule 2, as above |
| same file, `test_concurrent_settings_and_decision` | no pass, whichever setting was saved last | the photo follows the setting that was saved last (the test failed at random before) | C3 |
| same file, `test_blind_review_count` (R6-14) | strict expected failure | passes, mark removed | the waiting pass counts as a re-check, so both first answers give the same count |
| same file, `test_watch_does_not_offer_even_a_transient_pass` (R6-25) | the decision was saved while the name was chosen | it is saved while the bytes are written | C5: the name is chosen inside the step in which no decision can be saved |
| `test_crosscheck_paths.py::test_a_line_reject_takes_effect_at_once_and_a_disagreement_waits_for_a_person` | pass after the member's undo | re-check; a pass after it is stated again and confirmed by the second person | C2 |
| `test_crosscheck_paths.py::test_real_model_passes_nothing_by_itself_and_repeats_only_a_standing_decision`, detection and segmentation | the next inspection repeats a person's pass on identical evidence | it waits for a person | C1 |
| `test_inspection_runs.py::test_grouped_rejection_returns_every_copy_before_the_next_stale_pass_can_commit` | a pass saved after the reject of the same picture reads pass | re-check `conflicting_decisions`, the pass in `recordedVerdict` | the ruling: a pass that may not leave reads re-check at every exit |
| same file, `test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic` | the answer gives the pass | re-check: this fragment of a project has no settings to read; the record keeps the pass | the same; what cannot be read lets nothing out |
| `test_review_verdict_fixes_2026_12_18.py::test_the_upgrade_follows_withdraws_or_marks_unverified_each_line_pass_of_an_earlier_version` | the list says pass before the start converts the record | re-check, the pass in `recordedVerdict` | the ruling, with C1's `not_repeated` |
| `test_crosscheck_paths.py`, the list of one person's line passes (V10) | a drawn pass stayed listed with the share at 0 | nothing listed while the check is off, all while it is on | C3 |

Changed after the reviewer's check of the join:

| Test | Before | Now | Rule |
| --- | --- | --- | --- |
| `test_opinions_2026_12_22.py`, `test_verdict_enumeration.py`, `test_undo_recorded_as_disagreement.py` | a person's statement before the one they took back counted again | it is history; they state it again | undo rule of 2026-12-23 |
| `test_crosscheck_verdict_second_2026_12_19.py` (approval card of an undo), `test_crosscheck_paths.py::test_an_undo_never_...`, `test_crosscheck_verdict_round5_2026_12_22.py::test_disabled_reviewer_reject_manager_settlement_and_undo`, `test_waiting_pass_outputs_2026_12_22.py`, round 6 `line_to_folder[undone]` | the earlier good returned or waited | re-check until it is stated again | the same |
| `test_crosscheck_review_guard_2026_12_20.py`, `test_review_pace_2026_12_20.py`, `test_verdict_merge_2026_12_22.py` | another verdict, lower counts or 403 for the person who can decide second | the verdict and counts of everybody; only what was said and the sign of the waiting check are absent | reader's role |
| `test_crosscheck_resultcounts_2026_12_22.py::test_blind_repeat[NG]`, `::test_blind_archived_summary` (C10), `::test_blind_field_miss` (C8, skipped here) | the second person must not see that a reject exists | the reject counts as a reject for everybody; the marks of C8 and C10 are removed | reader's role |
| `test_crosscheck_verdict_round6_2026_12_22.py`: `test_blind_review_count` (R6-14), `test_queue_order_claims_and_history_under_both_first_votes`, `test_other_undo_names_the_blind_decision[NG]`, `test_line_undo_names_the_blind_decision[NG]`, and one line of preparation in the two C4 cases R6-22 and R6-30, whose marks and assertions stay | the second person sees no reject | they see 불합격 without the name, time or history | reader's role |
| `test_crosscheck_resultcounts_2026_12_22.py::test_raise_during_read` (C6) | strict expected failure | passes, mark removed, assertion untouched | ruling on the three older tests |
| `test_inspection_carry.py::test_running_inspection_uses_new_target_on_next_photo` | the first photo reads pass after the target was changed | re-check `pass_rule_changed`, the pass in `recordedVerdict` | the ruling |
| same file, `test_worker_carry_block_and_resolution` | a photo that waits shows the model's pass; a pass over a standing reject of the same picture is a pass | re-check in both, the pass in `recordedVerdict` and `당시 판정` | the ruling, `rejected_elsewhere` |
| `test_operations_stage2.py`, `test_alert_mail.py`, the lists of alert types | without `passes_changed` | with it | correction notices |
| `test_notice_follow_2026_12_23.py::test_another_receiver_was_told_nothing`, now `test_another_address_is_told_what_became_of_the_passes` | nothing was told after a change of the address | the re-check goes to the address of now | N1 |
| `web/e2e/line.spec.ts`, the test of `결정 기록` | the cell of a held pass reads 합격, with a sentence that it does not leave | 재검, with `당시 판정 합격` and the reason once each, in the list and in the dialog; the screen was right since `0923b99a9` | the ruling |
| `web/e2e-team/waiting-pass.spec.ts` | a second person's reject elsewhere gives the reason `conflicting_decisions` in `reasonCode` | in `returnedFor`; the photo is returned (`changed_evidence`) | names of the code |
| `web/e2e-team/review-claude-guard.spec.ts` | trained up to three times until the model rejected a photo | takes the first photo when the model rejects none; the reject it is about is a person's | a small model is not the same every time |
| `test_one_verdict_at_every_exit.py::WAYS_OUT` | `report_tables.make_inspection` | `report_tables._standing`, and three functions of the notices | names of the code |

Changed after the three merges and by the ruling "one label, one value":

| Test | Before | Now | Rule |
| --- | --- | --- | --- |
| `test_round6_cut_2026_12_23.py`, a pass taken back after another person's reject | the earlier pass stands | re-check | undo rule, section 10 |
| `test_verdict_enumeration.py`, the two tests on the real stack | the person who can decide second sees no verdict | they see the current verdict without name and time | reader's role, section 12 |
| `test_crosscheck_review_guard_2026_12_20.py`, the counts of an inspection | the inspector gets `secondChecks` | the field is absent for an inspector, whether or not the first opinion is hidden | section 17 |
| `test_notice_follow_2026_12_23.py::test_the_warning_counts_the_passes_of_the_model_that_rested_on_one_persons_catches`, the last line | reads `recordedVerdict` from the row of the photo | reads it from the decision record | the test writes the model's part into the ledger only |
| `test_verdict_enumeration.py`, the photo the model passed, on the real stack | a pass that waits is asked of somebody as a second check | a pass that a manager settled is asked of everybody whose own good does not stand on it, as a re-check | J5 (`9b39f43d5`) |
| `web/src/domain/inspection.test.ts` | the re-check number of a manager is without the waiting passes | the whole number, the waiting part apart | section 17 |
| `web/e2e-team/waiting-pass.spec.ts` | `verdict` of an agreed photo is `OK`; a stored different opinion reads as a confirmed reject with an undo | the person's `decision` is `OK`, because `verdict` is the model's own word and that varies; neither the sentence nor the button is there | section 17 |
| `web/e2e-team/second-check.spec.ts` | the inspector reads the number of second checks in `지금 할 일` and on the result screen | the inspector reads the re-check number and no word of the second check there; the failure of the list and its retry are checked with the manager | section 17 |
| the same file, a reject that waits for its second person | an item among the re-checks of `오늘` | the list `불합격 두 번째 확인` of its own | section 19, point 5 |
| `web/e2e-http/apply.spec.ts`, the header of the result file | `검사 구분` follows the verdict | `당시 판정` stands before it, and `지금 합격으로 내보내지 않는 이유` is the last column | section 9 |
| `web/e2e-http/apply.spec.ts` and `review-state.spec.ts`, the button of a region | `영역 1 확인` | `영역 1 불량 확인` | the button says what it stores |
| `test_notice_follow_2026_12_23.py`, the numbers of the follow-up message | `ended` and `standing` are the notices sent | they are the records that changed; `notices` is the number told | section 11 |

Only the setup changed in `test_inspection_carry.py::test_held_model_carries_identical_decision_without_new_evidence`: it waits for the copies to rest before its last read. The product shows nobody two numbers that disagree: the record and the numbers of the field evidence are saved in one transaction (`decision_records.save` with `field_evidence.refresh`), and `return_to_review` is one transaction too. The test read twice, once before and once after the return.

Only the setup changed in `test_inspection_carry.py::test_review_can_confirm_or_overturn_an_automatic_detection_reject` (its project had no model in the catalogue, which reads as settings that are lost), in `field_numbers` of the same file (two reads in one snapshot) and in `test_crosscheck_followup_2026_12_19.py::test_a_long_check_at_start_...` (the second project is made before the wait is shortened to 0.2 s, which a busy disk exceeds).

`test_crosscheck_paths.py` lines 1264 to 1269 assert that a resend after the check was switched on is answered with the earlier pass. They stay as they are and change with the line-contract build (R14).

Only the setup changed in `test_v2_operation_trends.py::test_trends_days_pareto_and_hold`, `test_waiting_pass_outputs_2026_12_22.py::test_webhook_retry_after_reject` and `::test_the_folder_of_a_copy_is_one_decision_that_takes_further_conditions`, and in `test_nothing_reads_a_line_record_before_it_is_compared[the check failed]`, which waits for the next try. Web: the settlement case of `e2e/adopt.spec.ts`, `reviewOpinion.test.ts`, `RunTimeline.test.ts`, `inspection.test.ts`.

## 8. What was run

**On the final head `c5cbb08de`**, all on the development server without a GPU:

| What | Result |
| --- | --- |
| `test_one_verdict_at_every_exit.py`, whole, in two parts | 177 passed, 27 expected failures |
| `test_notice_follow_2026_12_23.py` | 129 passed |
| `test_copy_folders_follow_2026_12_23.py` | 82 passed |
| `test_record_recovery_2026_12_23.py` | 47 passed |
| `test_crosscheck_paths.py`, with its real-model cases | 40 passed |
| `test_inspection_runs.py` | 37 passed |
| `test_round6_cut_2026_12_23.py` | 9 passed |
| `test_quiet_ledger_2026_12_23.py`, `test_interrupted_copies_2026_12_23.py` | 7 and 7 passed |
| `test_check_and_publication_2026_12_23.py` | 4 passed |
| `test_crosscheck_join_2026_12_23.py` | 29 passed, 2 expected failures (J6, J6b) |
| `test_label_quality.py` | 15 passed |
| the two security files of this branch, which the hosted lane leaves out | 5 passed; 1 passed and 1 expected failure |
| the three fault tests, in their present limits | 1 passed each: import 356 s, label 746 s, exclude 932 s |
| statements of an import and an exclusion, counted twice against `b7b1ccc33` | 172 = 172 and 331 = 331, both times |

**Not finished on the final head by me:** web (types, lint, unit tests, build), the browser specs of `web/e2e`, `web/e2e-team` and `web/e2e-http`, and the rest of the three backend lists below. My hosted chain was stopped before its first step ended (run 51247699298, cancelled, no result). The whole set runs for this head as run 51261894121, started and read by the coordinator; its result was not there when this was written.

**On earlier heads of the same day.** What changed in the product after `67e888fac` is the order of `/review/disagreements` and one condition at the start of a project without a ledger (`live_copies.settle`); after `369be2611` also everything in section 19.

| Lane | Head | What | Result |
| --- | --- | --- | --- |
| `mvg` 51241062683 | `67e888fac` | web | passed |
| `mvg` 51242130026 | `67e888fac` | `web/e2e-http`: `apply`, `review-state`, `line-review` | 8 passed, 3 failed; section 21 |
| `mvg` 51236208389 | `369be2611` | team browser: `waiting-pass`, `second-check`, `line-review`, `review-claude-guard` | 6 passed. `second-check.spec.ts` was changed after it and has not run since |
| `mvg` 51237645990 | `369be2611` | all of `web/e2e` | 496 passed, 1 failed, 53 skipped: `training-state.spec.ts:158`, which fails on other branches too |
| `mvr` | `382c92515` | `test_assistant_project_removal.py`, `test_second_opinion_in_review_2026_12_23.py`, `test_review_guard_carry_2026_12_22.py`, `test_crosscheck_join_2026_12_23.py` | 14, 11 and 10 passed; 29 passed and 2 expected failures |
| `mvr` | `67e888fac` | `test_review_claims.py`, `test_label_quality.py`, `test_crosscheck_review_guard_2026_12_20.py`, `test_verdict_settlement_2026_12_20.py`, `test_alert_mail.py` | 10, 15, 23, 7 and 50 passed |
| `mvr` | `369be2611` | list C below | every file passed |
| `mvr` | `fa1b6a7b5`, `dbc26b8e0` | the enumeration, once after the three merges | 164 of 164; one test was corrected between the two, section 7 |

`verdicts.py`, `opinions.py` and the fold did not change after the enumeration.

**The three backend lists**, meant to run with one process on one machine. Whatever fails in the coordinator's run with three processes and is named here is run once more alone. The two enumeration parts on the real stack take about 11 minutes each.

- A: `acceptance_clock` `acceptance_secrets` `api_v2` `api_v2_lifecycle` `api_v2_reports` `assistant_collection_pages` `assistant_decision_preview` `assistant_product_journeys` `assistant_reading_preview` `assistant_task_preview` `assistant_trends` `carried_decisions` `crosscheck_allowed_folders_2026_12_20` `crosscheck_drift_2026_12_20` `crosscheck_existing_verdictout_2026_12_22` `crosscheck_fixes` `crosscheck_join_2026_12_23` `crosscheck_paths` `crosscheck_resultcounts_2026_12_22` `crosscheck_verdict` `crosscheck_verdict_round6_2026_12_22` `decision_store_creation` `drift_hold_paths` `factory_webhook` `hold_reasons_across_paths` `inspection_runs` `label_quality` `legacy_model_inputs` `line_inference` `line_prerequisites_2026_12_22` `model_comparisons` `notice_follow_2026_12_23` `operating_model` `operations_criterion` `opinions_2026_12_22` `project_roles` `review_claims` `review_pace_2026_12_20` `review_security_fixes_2026_12_17` `review_verdict_fixes_2026_12_18` `review_verdict_fourth_fixes_2026_12_20` `round6_cut_2026_12_23` `service_e05` `team_restore_decisions` `v2_drift` `v2_photo_organize` `verdict_legacy_upgrade` `verdict_round5_fixes_2026_12_22` `waiting_pass_outputs_2026_12_22`
- B: `acceptance_outbound` `alert_mail` `api_v2_audit_contract` `api_v2_report_cover` `api_v2_upload_controls` `assistant_comparison_preview` `assistant_operation_preview` `assistant_project_removal` `assistant_settings_preview` `assistant_tool_disclosure` `camera_preview_upgrade` `check_and_publication_2026_12_23` `crosscheck_astra_fix_2026_12_20` `crosscheck_existing_verdict_2026_12_22` `crosscheck_explain_2026_12_20` `crosscheck_followup_2026_12_19` `crosscheck_mutation_2026_12_17` `crosscheck_perf_2026_12_20` `crosscheck_review_guard_2026_12_20` `crosscheck_verdict_round5_2026_12_22` `crosscheck_verdict_second_2026_12_19` `decision_summary` `drift_watch` `field_evidence` `inspection_carry` `interrupted_copies_2026_12_23` `legacy_decision_projection` `line_commissioning` `line_key_review` `member_allowances` `notice_fields_2026_12_23` `one_verdict_at_every_exit` `operation_download_capability_scope` `operations_stage2` `project_decision_access` `review_astra_walk_2026_12_19` `review_guard_carry_2026_12_22` `review_realdata_fixes_2026_12_18` `review_upgrade` `review_verdict_fourth_2026_12_19` `review_verdict_third_2026_12_19` `second_check_draw_2026_12_22` `team_operational_storage` `undo_recorded_as_disagreement` `v2_operation_trends` `verdict_enumeration` `verdict_merge_2026_12_22` `verdict_settlement_2026_12_20`
- C: `acceptance_backup` `acceptance_inspection_policy` `acceptance_kill_operation` `acceptance_load` `acceptance_object_ids` `api_v2_detection` `api_v2_home_operations` `api_v2_patchcore` `api_v2_segmentation` `assistant_subscription_sandbox` `audit_decision_threshold` `calibration_evidence` `copy_folders_follow_2026_12_23` `data_workbench_readonly_storage` `day_one_calibration` `day_one_routing` `home_retrain` `inspection_history` `inspection_ledger_contention` `inspection_region` `join_fixes_2026_12_23` `ocr_family` `patch_classification` `photo_input_safety` `polish_safety` `product_data_workbench` `quality_review_share` `quiet_ledger_2026_12_23` `record_recovery_2026_12_23` `registered_folder_intake` `review_confirm_binding_2026_12_19` `second_opinion_in_review_2026_12_23` `server_setup` `service_s6_07` `team_relocation` `v2_evaluation_charts` `v2_field_learning` `v2_hardening_contract` `v2_label_import_matching` `v2_training_failures` `watch_intake`

**Not part of my runs:** the 500 backend test files outside the lists, the line PC on Windows, anything on a GPU.

## 9. One current verdict at every exit

Built in `0923b99a9` and `0f4cdd432`. A pass that `pass_stops` does not let out reads 재검 with the reason of its condition at every exit that shows one verdict. `pass_stops.current(word, held)` is the one function; `pass_stops.put(row, held, keys)` writes it into a row. What was said at the time is `recordedVerdict` in JSON and JSONL and `당시 판정` as a column and on the screens.

| Part | State | Functions |
| --- | --- | --- |
| (a) the table for signature, its processing state, the cover | built; the state is `합격 보류 · 재검 필요` | `report_tables.py`, `report_cover.py` |
| (a) a report already issued | same bytes as issued; `issuedAt`, `X-Issued-At`, the moment in the file name and on the screen | `reports.py` |
| (b) list, search rows, photos, rows, CSV, JSONL | built | `decision_records.decision_response`, `inspection.current_verdicts` |
| (b) a copy for a project that cannot be read | 재검 | `copy_verdict.copy_verdict` |
| (c) the assistant, its approval card | built | `runtime.standing_verdicts`, `decision_preview.py` |
| (c) the answer to a change of a photo or region | built | `inspection.change_decision`, `review_region` |
| (c) the answer to a change of a line record | open, `line_inference.py` | `confirm_line`, `settle_line` |
| (d) counts, filters, trends, drift, review queue | not built before group 1: one SQL condition after the last merge of the locks series | strict expected failures `open, locks series:` |

For a photo both `verdict` and a person's `decision` become `REVIEW`; `decision` stays null when nobody answered. A person can confirm such a pass directly, without marking it as a change of the model's answer. A pass that waits for its second person reads the same and has `secondCheck: "pending"` in place of `handoutStop`. `humanVerdict`, `modelVerdict` and `overrideHistory` stay as they are: each names whose answer it is.

**(d): decided.** Not built for this release as a table. While automatic pass is closed, every stored pass without a person's confirmation is held, so counts, filters and the list of what to confirm follow with one SQL condition after the last merge of the locks series (section 3.3 of the lock design). The table `current_holds(id, code)` with a stamp over the settings the conditions read and the highest reject number is a precondition of opening automatic pass; `Stops.reason` took 0.39 s for 20,000 records of one model on a workstation (records already read, no picture opened).

**Expectations that changed in `test_one_verdict_at_every_exit.py`.**

- `STATES`: every state with a stop gives `(재검, 재검, reason)` where it gave `(합격, 재검, reason)`; unreadable settings give `(재검, none sent, reason)`.
- `HISTORY` is now `SHOWN`, with new columns for JSONL, photo rows and the assistant's photos and records; each also checks `recordedVerdict` or `당시 판정`.
- `COUNTS` is apart from it: five counts and filters, strict expected failures for the states that stop a pass.
- Settings that cannot be read, settings from before the pass, the named condition, and the undo cases: the lists give 재검 with the reason.
- New: the answer to a change, the approval card, an issued report, the direct confirmation of a held pass.

**The list of the review.** `review_counts.py` does not exist at `59674d8dc` or here. `report_files.py:36-57` writes the evaluation file of a model report, which holds no verdict of an inspected photo. The other places were as described.

## 10. An undo leaves its author no earlier statement

Commit `8860755ba`. What a person said on a photo or a line record before the action they took back is history. There is no undo of an undo: pressed again, the button finds no action of the person that stands. The readers of the history through `opinions.read` and `opinions.reading`:

| Reader | What changes |
| --- | --- |
| `verdicts.fold`, rule 12 (`opinions.defects_that_count`) | the author's earlier good no longer lifts a reject of someone else, and their earlier reject no longer holds the photo |
| `verdicts.unsettled` (may a manager settle) | no disagreement is left when its one side was taken back with everything before it |
| the settlement shown with a photo (`inspection.attach_settlements`) and with a line item (`review_queue`) | the same reading, so the button and the server agree |
| agreement of the second person (`opinions.with_agreements`) | an agreement with a statement that is history is none; the photo waits again after the pass is stated again |
| lists of what to confirm, counts, trends | the photo is a re-check until a new statement; no number is added for the earlier one |
| `defect_counts` of the settlement author's sheet | not on this branch; after that merge it reads the same function |

## 11. Correction notices

`backend/api/v2/notice_follow.py`. The last notice a receiver holds says the current verdict. The three bounds:

1. **Stored first, sent after.** What has to be compared is stored in the same step as the change: a person's word on a picture notes that picture by a trigger in the same transaction (`notice_look`), and a changed setting is its own note, because the ledger keeps the settings up to which every record was compared (`notice_place`). The notice rows themselves are not written inside the request of the change: catalogue and ledger are two files, and comparing 5,000 records would hold the project's lock. They are queued by the sender in steps of 200, each stored together with how far it came, and transported outside every lock. The tests stop the sender before it looked, after it queued, during the transport and after it sent, for every condition.
2. **Many at once.** Measured on a workstation with a receiver that answers at once:

| | 1 pass | 5,000 passes |
| --- | --- | --- |
| notices to the machine receiver | 1 | 5,000, one for each record |
| messages to people | 1 mail | 1 mail with the number and the 20 newest, and the link to the whole list |
| the request that changes the setting | 0.03 s | 0.02 to 0.04 s |
| counting them for the warning | 0.004 s | 0.16 s |
| longest hold of the project's lock by one step | 0.01 s | 0.03 to 0.04 s, 26 steps |
| all notices queued after | 0.02 s | 0.6 to 0.9 s |

   A receiver gets the corrections one at a time: 200 took 5.5 to 7.6 s, so 5,000 take about three minutes with a receiver that answers at once, and longer with a slower one. New verdicts take turns with them (`_next_notice`), so neither holds the other back for longer than one notice. Among the corrections the one due longest goes first. The transport has no batches; none were added.
3. **The upgrade.** `notice_follow.first_start(directory, change)` compares every record once at the first start of a version and tells each receiver one `passes_changed` with `ended`, `standing` and the address of the list. The manager sees the number and the list under operation. It works without a receiver as well. For the locks series: add the name of the change to `notice_follow.CHANGES`; nothing else is needed. Until the count is done, rejects are sent and no other notice of a record still to be compared.

The warning before the setting is changed says its numbers in both directions (`second_check_raise.preview`, `92fc06b2b`):

| Direction | Fields | What the dialog says |
| --- | --- | --- |
| on | `waiting`, `fallen`, together `ended` | the passes that become a re-check: those that wait for their second person, and those of the model that fall because the gate closes |
| on | `passFolder` | the files of these passes in the pass folders, which move to the re-check folder |
| off | `standing` | the records that are a pass again |
| off | `passFolder` | the files that move back to the pass folder |
| both | `notices` | the notices that go out |

After the change the follow-up message says the same numbers as the dialog before it: `ended` and `standing` are all records that changed, `notices` is how many of them a receiver had been told and is corrected now. For a change of another setting than the second check nobody counted the records before, so `notices` is null and the text speaks of the records a receiver had been told a pass of (`합격으로 통보한 기록`). The number of a change is kept with its name, `setting-<time>-<percent before>`, so a restart counts it the same (`test_one_change_has_one_number`, `test_a_change_of_another_setting_counts_what_was_told_and_says_so`). A project without a receiver still gets no such message.

The numbers are counted with the evidence as the setting would leave it. `copies` and `lineAnswers` are always 0: no pass is carried. Tests: `test_notice_follow_2026_12_23.py`, `test_copy_folders_follow_2026_12_23.py` (the files leave the pass folder and come back), `messages.second.test.ts`.

**The model's passes that fall with the setting.** With the check on, a catch that one person confirmed is no evidence until its second person agrees; too few of them close the automatic pass, and what the model passed under it is a re-check. `expected()` had asked only the passes that wait for their own second person. It asks now with the evidence as the setting would leave it (`field_reviews.supposed`, counted in a transaction that is taken back) about the passes of the model as well and about passes of the same picture (`test_the_warning_counts_the_passes_of_the_model_that_rested_on_one_persons_catches`). Switching the check off goes the other way by the same rule: the catches count again, the gate opens, the pass is one again and its notice is sent; the dialog says that number too. The follow-up compared the passes with the evidence of before when it looked between the two commits of the change; it waits for the count now (`test_the_setting_is_followed_only_when_the_evidence_is_counted_with_it`).

**A change of the notice address (N1).** What was told stays noted, and whoever is the receiver now is told what became of it. The queue is not forwarded, as before; a correction that waited there is found again by the round and written anew. A refused notice (any answer outside 200 to 299, so 4xx too) stays in the queue and is tried again after 2 s, then after twice as long each time, at most every hour, without an end. It does not keep the others waiting: a correction that was never tried goes before every one that is tried again, and new verdicts take turns with both (`test_notices_that_are_refused_do_not_keep_the_others_waiting`).

**While a record or its project cannot be read (Q1).** The correction is delayed and not lost: `_passes` and `_differing` give no answer, nothing is written, and the round compares the record again when it can be read. This is so for a pass that ended by a setting or a model. A reject or a re-check that is in the record itself needs no project and leaves at once also then, for example after a reject of the same picture (`test_a_correction_waits_while_the_project_cannot_be_read_and_is_not_lost`; for a pass still in the queue `test_a_notice_waits_while_its_pass_cannot_be_compared_with_the_project`). Nobody is told by mail, after any time. A notice that is already in the queue is counted as `heldNotices` under operation and in the administrator's summary. A correction that could not be queued yet is counted nowhere. Both are for the line-contract build.

Limits. What was told is known only where a notice address exists; a project with mail alone gets no message about a change of the setting. A pass sent before this version kept its notes can get one 재검 the receiver does not need. Naming another operating model corrects every automatic pass that was told. A pass of one person on the line with the check on is J6 and gets no notice before R14.

## 12. The reader's role

The current verdict and every count are the same for every reader. Kept from a person who can still decide second on a record: the first person's name, opinion, time, reasons and history, `recordedVerdict` and `당시 판정`, and the sign that a second person is awaited (`secondCheck`, the reason `second_check_pending`, the number of unconfirmed passes, the column `두 사람 확인`). A viewer, the first person, a manager and an administrator see all of it.

| Place | Before | Now |
| --- | --- | --- |
| home summary, trends, drift, field summary, calibration, reject safety, freeze, copy | 403 for the second person | open, the same numbers |
| inspection counts, photo list and its filters, CSV, search | verdict and number of a waiting photo differed | the same |
| list of records, JSON, CSV, JSONL | the same | the same, without what was said |
| reports for signature (made and downloaded) | 403 `blind_second_check` while a check is open | unchanged: a report names who said what |
| review queue asked for one project: kind `second`, list `awaitingSecond` | a person's own work | unchanged, for `rc-guard-1` |
| `오늘`, `secondChecks`, `unconfirmedPassCount` | a person's own work, with the sign of the second check | section 17 |
| approval cards of the assistant | verdict differed | the same verdict, without what was said |

The help of the setting `앞선 판정을 가리고 확인` ended with "다른 화면에서는 첫 판정을 짐작할 수 있으므로 첫 판정을 모르는 확인을 보장하지는 않습니다." It now says: "두 번째로 확인할 수 있는 사람에게는 검사 결과와 판정 기록에서도 먼저 확인한 사람의 이름, 의견, 시각, 이력을 표시하지 않습니다. 현재 판정과 건수는 모든 사람에게 같습니다. 불합격은 바로 불합격으로, 합격은 두 번째 확인을 마칠 때까지 재검으로 표시하므로 첫 판정을 알 수 있습니다."

## 13. The findings J1 to J14 of the reviewer's check of the join

| Finding | State | Commit | Test (`test_crosscheck_join_2026_12_23.py` unless named) |
| --- | --- | --- | --- |
| J3 | closed, mark removed, assertion untouched | `0df736e21` | `test_raise_before_claim`; `test_check_and_publication_2026_12_23.py` |
| J7 | closed by the merge of `fx-copies-1` (`7e89825d5`) | see section "사본 폴더" of `crosscheck-join-2026-12-23.md` | `test_copy_folders_follow_2026_12_23.py` |
| J8 | closed | `6c5c3898b`, then `fx-copies-1` | `test_restart_between_rename_and_receipt`; `test_interrupted_copies_2026_12_23.py`, `test_copy_folders_follow_2026_12_23.py` |
| J12 | closed | `3b861dce8` | `test_reject_before_report_issue`; `test_check_and_publication_2026_12_23.py` |
| J13 | closed | `0df736e21` | `test_undo_before_transport`; `test_check_and_publication_2026_12_23.py` |
| J6, J6b | open, line-contract build R14 | mark names it | `test_line_single_good_after_raise`, `test_line_wait_after_switch_off` |
| J1 | closed by the merge of `fx-verdict-6` | `edd22e0e5` | `test_switch_before_first_decision`; `test_join_fixes_2026_12_23.py` |
| J2 | closed by the same merge | `118fc10ac` | `test_absent_second_verdict`; `test_opinions_2026_12_22.py` |
| J5 | closed by the same merge | `9b39f43d5`, `285f64f28`, `3fe815be9` | `test_one_good_in_settlement`; `test_join_fixes_2026_12_23.py` |
| J4, J9, J10, J11, J14 | closed by the merge of `fx-carried-1` (`f359e583b`) | the five commits are named in `crosscheck-join-2026-12-23.md` | `test_record_recovery_2026_12_23.py` |

The case of a stale repeat and its copy shows rule C1: the first start ends the carried pass and moves its copy to the re-check folder with the reason `carried_pass_ended`.

One defect found on the way: the first look at a newly trained model through the assistant failed, because the preview reads the ledger without the right to write and the field evidence registered its unit there (`test_assistant_product_journeys.py::test_draft_boxes_wait_for_human_then_train`; passes at `9e123be01`, failed here until `6aeba70e0`).

A second one, found by the exits table: with a lost catalogue, a pass in the queue made the sender raise `KeyError: 'task'` in `decision_records._settings`; a project dictionary with a task would have left empty settings behind there. It reads them through `_manifest` now, and the notice is held (`bc985a14e`, row `every_way_out`).

## 14. Tests other branches asked about

| Test | Cause | Closed by |
| --- | --- | --- |
| `test_overlapping_review_commits...[False]`, `[True]` | the test: the first opening of the catalogue fell between the two threads | `64400bd89`, the catalogue is opened before the barrier |
| `test_grouped_rejection...` | the test: the same | `64400bd89` |
| `test_the_upgrade_follows...` | the test | `b8455eb20` |
| `test_raise_during_read` | the product was right, the mark was left | `c71b0a261`, mark removed |
| three of `test_inspection_carry.py` | the tests: expectations from before the ruling | `ea299c781`, section 7 |
| `test_concurrent_settings_and_decision` | the test expected a pass in one order of the two writers | `2729db7f5`; the project lock decides the order and both orders are asserted; 8 of 8 runs |
| `test_settlement_and_dispute_same_revision` | the same | `2729db7f5`; 8 of 8 runs |

No step holds a run or the ledger and then waits for the project lock: the project lock is taken first, then the run and the ledger, then the catalogue. This was read in the code, not provoked in a test.

## 15. The screen walk of group 1

The walk was made at `23ca2eaa8`. Points 2 to 4 of what it asks of this head:

**The places where the role changed a verdict or a number (its section 4).**

- The assistant's answer: it reads the same requests as the screens, so every reader gets the same words and numbers (`test_a_reject_is_a_reject_and_a_waiting_pass_a_re_check_for_every_reader`, rows `assistant, photos` and `assistant, records`).
- `지금 할 일`: at `e3d81ffb6` a manager and a viewer read 8 and the inspectors 17 at the same moment. Section 17 says what each role reads now.
- What was refused: nothing the operation shows is refused to any reader (`test_no_reader_is_refused_what_the_operation_shows`). Two things stay closed. The report for signature is refused to a person who can still decide second, with the reason, because it names who said what and cannot be redacted once issued; a viewer can make it now. The copy by verdict needs the right to operate, which inspectors and viewers do not have; it has nothing to do with the second check.

**A decision in the ordinary review (its J9).** It was still refused here with `already_decided`. `a50035c11` records it as that person's second opinion, exactly as from the list: the same word agrees, another one is a difference of opinion (`review_queue.second_in_review`; `test_second_opinion_in_review_2026_12_23.py`, which compares both ways for the four pairs of words; browser: the last step of `waiting-pass.spec.ts`). Two people cannot be the same person, a claim of a colleague is kept, and a decision on an older revision or policy is refused. The assistant's card for such a photo is the card of any re-check. The test found one more sign of the first opinion: the photo's reason read "작업자가 확인한 판정을 적용했습니다." and the record's reason was empty. Both give the reason from before anybody decided.

**The dialog of the setting (its J2).** It gives the number of notices in both directions, says so when there is none, and says what stays true: "라인 장비가 이미 받은 답은 바뀌지 않으며, 다음 공정으로 넘어간 부품은 통보로 되돌아오지 않습니다." (`messages.second.test.ts`).

## 16. A call with nothing to store

Built in `d68397f26` and `92fc06b2b`.

1. **No ledger without something to write.** The five loops (verdict notices, alert mail, live copies, drift watch, the comparison of the start) and every reader of the ledger (`decision_records.reading`) go on when a project has none. The comparison of a project without an inspection and without a ledger writes nothing down; the ledger that is made later is marked as made by this version in the step that creates it (`carried.born`), so it is not compared for nothing.
2. **No schema statement on a ledger this process has made sure of.** An opening compares the device, the file number and SQLite's own count of table changes (`pragma schema_version`) with what it saw when it last made sure (`decision_records._shape`). Equal: no schema statement and no write lock. Different, for example after a restore put another file there: the tables are made sure of again. The memory is written only outside a transaction, so tables that are rolled back are not remembered.
3. **The loops look before they lock.** `_anything_due` for the notices and the mail, `alert_mail.changed` and `_stopped` for the queue of alerts, and the drift watch works on a copy of its state and stores only what differs.

Tests: `test_quiet_ledger_2026_12_23.py`. The fault tests and their limits are unchanged.

## 17. One label, one value

The number under the plain label `재검` is the number of photos whose current verdict is 재검, for every reader, on the cards, the tabs, the search, `지금 할 일` and in `/home`. Its two parts, the photos that need a first decision and the passes that wait for their second person, go to a manager, an administrator and a viewer. An inspector gets them nowhere, also when the project does not hide the first opinion.

**Where "7 and 1" came from.** `오늘` groups its list by kind. At that step of the walk the list of both inspectors had 7 photos of the kind `재검` and 1 of the kind `다시 확인`; the 9 waiting passes were a third kind, `두 사람 확인`, in the list of the second inspector only. `지금 할 일` said 17 (8 + 9) to the inspectors and took the 9 out for a manager and a viewer.

| Reader at that step | `오늘` | `지금 할 일` |
| --- | --- | --- |
| manager, administrator | 재검 7, 다시 확인 1, 두 사람 확인 9 passes and 3 rejects | 재검 17, of these 8 need a first decision and 9 wait for their second person |
| first inspector, who passed the 9 | 재검 7, 다시 확인 1 | 재검 17 |
| second inspector | 재검 16, 다시 확인 1, 불합격 두 번째 확인 3 | 재검 17 |
| viewer | no list of work | 재검 17, of these 8 and 9 |

These rows are derived from the rule and from `test_every_page_says_one_re_check_number_and_the_parts_only_to_who_does_not_decide` and `test_today_holds_what_the_person_can_decide`, which build a shift of 17 photos of the same kinds. The 3 rejects of that step are 불합격 for everybody and are in no number under the label `재검` (section 19, point 5). I did not repeat the walk itself.

**What changed.**

| Place | Before | Now |
| --- | --- | --- |
| `/home`: `awaitingReviewCount`, `reviewCount`, `trialReviewCount`, and `reviewCount` of `latestRun` and `reviewRun` | without the waiting passes for a manager, with them for the others | with them for every reader. **These fields changed their meaning for a manager.** |
| `/home`: `reviewRunId`, `reviewRun` | the newest inspection with a re-check | an inspection with photos that need a first decision goes first, the same for every reader |
| inspection counts: `unconfirmedPassCount`, `secondChecks` | absent only for a person from whom the first opinion is hidden | absent for every inspector; present and equal for manager, administrator and viewer (`access.enforce` sets `tell_waiting`) |
| `오늘` | a waiting pass is an item `두 사람 확인` | for an inspector from whom the first opinion is hidden it is an item `재검` like any other, without name, opinion, time or source. Taking it takes the second check itself, so two people cannot take it under two names |
| the overview | one number, reduced for a manager | the whole number, and under it the two parts for those who get them; the button opens an inspection with first decisions; when all wait, there is no button for a first decision |
| the lead of an inspection and the start of the one-by-one review | the number of first decisions under the label `재검` | `재검 17장 가운데 첫 판정이 필요한 8장` where the two differ |
| the sentence after a press in the one-by-one review, and the name of its undo | what the person pressed, for example "불합격으로 확정해 서버에 기록했습니다" for a second opinion that differs | what the server stored, in both directions (section 19, point 1) |

For `rc-astra-1` and the assistant: `awaitingReviewCount` includes the waiting passes for everybody; `unconfirmedPassCount` is a part of it and is missing for an inspector. Nobody subtracts it or adds it. `tool_help.py` says so; `runtime.py` passes both fields on unchanged.

Not changed: the answer of the review queue of one project (`/projects/{id}/review`), which is the turn of `rc-guard-1`; its `blind_reader` stays the one source. The report for signature stays refused to a person who can still decide second.

Three limits. A photo that a manager settled as good and that waits for another person's good is in `오늘` as a re-check for everybody who can give it, also for another manager, while the overview counts it with the photos that wait for their second person; when only such photos are left, the overview has no button for them and `오늘` has. The one-by-one review shows the server's number of re-checks until all pages of the list are loaded, so for a moment `남은 재검` can be higher than the person's own list. The evidence card of the pass rule still names how many catches wait for a second person; that is evidence and not the number of waiting photos.

## 18. Exits owned elsewhere

`field_learning.record()` asks no stop for an inspected photo. A model's pass that reads 재검 can therefore become (1) a label candidate `양품` through `send_candidate` and (2) a frozen good truth of the evaluation through `freeze_holdout`. Neither has a row in the exits table yet. Owner: `ft-lineorig-1`. Nothing of it was changed here.

## 19. The five points of the repeated walk

Built in `67e888fac`; the order of the list in point 2 in `382c92515`.

| Point | Now | Test |
| --- | --- | --- |
| 1. The sentence after a press and the name of its undo | they say what the server answered: decided, waits for a second person, a different opinion, or still a re-check (`storedAs` in `useDecisions.ts`) | one unit test for each direction; `second-check.spec.ts` |
| 2. `판정이 갈린 사진` and `/review/disagreements` | every photo and line record with differing opinions, also when the difference came from the ordinary review; a settled one leaves. Sorted by when somebody differed. Deleted inspections and sorting runs are left out | `test_every_photo_on_which_opinions_differ_is_in_the_list` |
| 3. One change, one number | the dialog before and the message after say the number of records that changed, and the notices sent beside it | section 11 |
| 4. A claim | ends when the decision it was taken for is stored, also a settlement; an undo does not end one. A claim of a line record is ended by `line_inference.py` as before, and not by a settlement | `test_a_claim_ends_when_the_decision_it_was_taken_for_is_stored` |
| 5. A photo that is 불합격 for everybody | is in no number under `재검`. For a person who can confirm it, `오늘` has a list of its own, `불합격 두 번째 확인`; a waiting pass is in the one re-check list without a sign that somebody was first | `test_a_reject_to_confirm_is_a_list_of_its_own_and_no_re_check` |

Seen on the walk and not changed here, for the screens: `오늘` does not say that opinions differ and opens the first photo of the group; a disputed photo has no reason of its own; the reason of a pass held by the setting does not name the setting; the button on a disputed photo still says `합격으로 확정`. The walk also named R3: a person cannot take their own pass back in the one-by-one review and has only `다른 의견`. It has no owner yet.

## 20. What the counts, the filters and the list of what to confirm follow today

**Places and columns.** The strict columns are `COUNTS` in the exits table.

| Place | Column |
| --- | --- |
| the counts of an inspection | `summary_count` |
| the verdict tabs and their filter | `pass_filter` |
| the verdict filter of the record search | `search_filter` |
| the trends | `day_count` |
| the list of what to confirm (`/review` of one project) | `to_confirm` |
| today's inspections (`/decision-summary`, `/operation-day`) | none |
| `지금 할 일` (`/home`) | none |
| `오늘` (`/review?summary=true&includeOtherProjects=true`) | none |
| the list of inspections with its counts | none |
| the totals the assistant gets (`inspection_status`, `operation_trends`, `operation_day`, `drift_report`) | none; its rows have `assistant_photos` and `assistant_records` |
| the change watch | none |

The places without a column read the same stored words as the ones with a column. `/home`, `오늘` and today's inspections were measured with the table below. The list of inspections, the assistant's totals and the change watch were not measured for a stop.

**Conditions that can stop a pass a person confirmed.** The sentence that every stored pass without a person's confirmation is held covers the passes of the model alone. It does not cover these. Measured on the development server at `382c92515`, one inspected photo that a person passed for each row; the lists, photo rows and files said 재검 in all of them.

| Entry of `CONDITIONS` | Counts, tabs, filters | List of what to confirm, `오늘`, `지금 할 일` |
| --- | --- | --- |
| `second_person` | follow: 재검 everywhere | in the list of the other person and in `오늘` |
| `rejected_elsewhere`, the reject came after the pass | follow: the reject sends the photo back in the record itself | in all three |
| `rejected_elsewhere`, the person passed the photo again knowing the reject | do not follow: 합격 | **in none** |
| `rejected_elsewhere`, the photo kept no identity of its picture | do not follow: 합격 | in none |
| `unlinked_reject` | do not follow: 합격 | in none; the project names the record that cannot be linked |
| `inspection_there` | do not follow: 합격, as long as the inspection answers at all. When the file is there and only the photo is missing, the comparison of the start stores 재검 and everything follows | in none |
| `ledger_agrees`, the ledger says 재검 and the inspection 합격 | in parts: the trends, today's inspections and the search say 재검; the counts of the inspection and its tabs 합격. The next start stores the return and all follow | in the list and in `오늘` as `blocked`; `지금 할 일` says 0 |
| `not_repeated` (it repeats a person's pass from an earlier inspection) | do not follow until the comparison of the first start stores 재검, then all do | in none until then |

`Stops.unread` is no entry of the list and stops a person's pass as well: while the settings cannot be read the lists say 재검 and every count 합격. No other entry is asked of a person's own pass on a photo: `NOT_ASKED` gives the reason for each. For a line record it is only `unlinked_reject`, and `not_repeated` for one that repeats.

So one SQL condition on "no person confirmed it" is not enough for (d). A person's pass needs three facts beside it: a standing reject of the same picture, a row in `unlinked_words`, and a row in `unread_runs` or a difference between the inspection and the ledger. The last two are tables or rows of the ledger already. The state that matters most to people is the third row: such a photo reads 재검 on every list and nobody has it as work. The rows of the exits table for a person's pass cover `unlinked_reject`, the second and the third case of `rejected_elsewhere` and `not_repeated` with strict marks. A person's pass under `inspection_there` and `ledger_agrees` has no state in the table yet.

## 21. Failures reported for `eb22b4286`, and what the last runs found

| Reported | State |
| --- | --- |
| 7. `apply.spec.ts`, the header of the result file | the product was right, the test was old. My first correction at `67e888fac` missed the last column and failed again; corrected in `c5cbb08de`. **Not run since**: it is in run 51261894121 |
| 8. `apply.spec.ts`, `영역 분할`, the button `영역 1 확인` | passes at `67e888fac` (run 51242130026); the test and what it uses were not touched after it |
| 9. `test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic[False]` and `[True]` | pass at `c5cbb08de` |
| the two cases of `review-state.spec.ts` | the whole file passes at `67e888fac` |

Two more were found by these runs and corrected in `c5cbb08de`:

- **A defect of this branch.** `test_crosscheck_paths.py::test_a_copy_whose_folder_cannot_be_reached_waits_and_leaves_when_it_can` failed every time from `92fc06b2b` on and passes at `41cd014ec` and at `3bceb371d`. Since `d68397f26` a project without a ledger is not given one at its start, so the mark "compare the whole list of copies once" was left behind and was used by the first retry, long after. That comparison wrote its own reason and `server` over the reason and the person of a move that was still waiting. The file moved to the right folder in every case. The mark is set only when there is a ledger. The earlier full runs of this file were before `92fc06b2b`; I had not repeated it at the later heads.
- **A test setup.** `line-review.spec.ts`, two cases: their project had line records and no model in its catalogue, which reads as settings that are lost, so a confirmed pass reads 재검. The fixture names the model now. **Not run since**: it is in run 51261894121.

One thing of the same kind is left for the owner of `live_copies.py`: at a real restart while an output folder cannot be reached, the comparison of the whole list still writes its reason and `server` over a move that is waiting. The file goes to the right folder; the list of moved files then does not name the person whose decision moved it.

**Tests that were to be closed or explained.** The twelve and the eleven named after the merges pass at the heads where they last ran (section 8). `test_no_project_removal_after_a_concurrent_change[waiting-photo]` passes too. `test_every_way_out_has_a_row` passes: `report_tables._standing`, `decision_records._still_newest`, `notice_follow._differing` and `notice_follow.expected` have their rows.

**Marks left** (`count-marks.py` at `c5cbb08de`: 28 `xfail`, 11 `skip`, 6 calls):

| File | Marks | Waits for |
| --- | --- | --- |
| `test_one_verdict_at_every_exit.py` | 27 cases: the counts of each state with a stop and the five columns one by one; two about `field_evidence`; `line_answer`, `line_resend` | the locks series (d); rc-line-1; fx-linehard-1 |
| `test_crosscheck_join_2026_12_23.py` | J6, J6b | the line-contract build R14 |
| `test_crosscheck_verdict_round6_2026_12_22.py` | the four `Part B (C4):` cases | they stay as they are |
| `test_crosscheck_resultcounts_2026_12_22.py` | C9 and C13; ten more are skipped with one unmarked test, because `pass_progress` and `review_counts` are not here | the branch that brings those modules |
| `test_review_security_third_fx_verdictout_1_2026_12_22.py` | V7 | the trunk, after group 3 |

**Lines of the walk that are left:** the group of (d) (section 20), the four of the screen list and R3 (section 19), and the texts and explanations that belong to au-copy-1 and rc-explain-1. F1 is gone. The comparison of the walk was not run by me on this head.

**Copies of a pass.** For a pass the rule of rc-admin-1 stands (it is not copied a second time) and comes with the merge of that branch; for 재검 and 불합격 the rule here stands. Nothing was changed for it here, and no test fixes the second copy of a pass.
