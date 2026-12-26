# Report: a pass that waits leaves nowhere as a pass (branch `fx-verdictout-1`, 2026-12-23)

**Head of the code: `db56dca0c`** (section 31). Section 30 ended at `453658868`, with the batch head `0d7cc6f5a`. Section 29 ended at `31e4b9dbb`, on the batch head `51d846fe4`. Section 28 ended at `eaf434a54`. Section 27 ended at `6435485c3`. The merge of the batch head `d70dc04fe` is `63c95293f` (section 26). Round 3d ended at `21c7fae65` (section 25). Round 3c is `5611de701` (section 24), on top of `81e258836` (section 23); section 22 is about `6d146b756` and section 8 about `c5cbb08de`.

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
| `test_round6_cut_2026_12_23.py:42`, a person's own reject, then good, then the undo of the good | 불합격, the person's own earlier reject stands again | re-check | the undo rule of 2026-12-23, 07:43 (section 10): one's own earlier word does not come back, only another person's reject stands |
| `web/e2e-http/review-state.spec.ts`, two tests, about 190 lines (`e5d2b5a8b`, `78216cb4b`) | `같은 사진 두 장을 키보드로 연달아 확정하면…`: the second key on a carried pass is refused with 409, the message appears, the card comes back, the summary counts four returned photos. `원래 검사에서 판정이 바뀌거나…`: the reasons of returned carried passes in the list and one by one, and judging them again | these steps are removed | C1: no pass is carried. The message `이어받은 판정이 바뀌어 기록하지 않았습니다` has no browser check left; `useDecisions.test.ts:104` holds the sentence |
| `test_crosscheck_paths.py`, the three cases with a real model | the carried copy is 합격; in my first correction 재검 or 불합격 | exactly the word and the reason the model gave in the first inspection; 재검 in the anomaly case | C1 (section 22, point 5) |
| `test_crosscheck_resultcounts_2026_12_22.py::test_blind_repeat` | the reader of the test gets `secondChecks` | an administrator reads the number; the reader's answer has no such field | section 17 |
| `test_v2_photo_organize.py::test_today_reads_pending_work_without_initializing_unused_stores` | the first reading makes a ledger | it makes none | a first reading with nothing to store makes no ledger (section 16) |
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
| on | `passFolder` | the files of these passes in the pass folders, which move to the re-check folder; no number when a folder does not answer (section 22, JR5 to JR7) |
| off | `standing` | the records that are a pass again |
| off | `passFolder` | the files that move back to the pass folder |
| both | `notices` | the notices that go out |

After the change the follow-up message says the same numbers as the dialog before it: `ended` and `standing` are all records that changed, `notices` is how many of them a receiver had been told and is corrected now. For a change of another setting than the second check nobody counted the records before, so `notices` is null and the text speaks of the records a receiver had been told a pass of (`합격으로 통보한 기록`). The number of a change is kept with its name, `setting-<time>-<percent before>`, so a restart counts it the same (`test_one_change_has_one_number`, `test_a_change_of_another_setting_counts_what_was_told_and_says_so`). A project without a receiver still gets no such message.

The numbers are counted with the evidence as the setting would leave it. `copies` and `lineAnswers` are always 0: no pass is carried. Tests: `test_notice_follow_2026_12_23.py`, `test_copy_folders_follow_2026_12_23.py` (the files leave the pass folder and come back), `messages.second.test.ts`.

**The model's passes that fall with the setting.** With the check on, a catch that one person confirmed is no evidence until its second person agrees; too few of them close the automatic pass, and what the model passed under it is a re-check. `expected()` had asked only the passes that wait for their own second person. It asks now with the evidence as the setting would leave it (`field_reviews.supposed`, counted in a transaction that is taken back) about the passes of the model as well and about passes of the same picture (`test_the_warning_counts_the_passes_of_the_model_that_rested_on_one_persons_catches`). Switching the check off goes the other way by the same rule: the catches count again, the gate opens, the pass is one again and its notice is sent; the dialog says that number too. The follow-up compared the passes with the evidence of before when it looked between the two commits of the change; it waits for the count now (`test_the_setting_is_followed_only_when_the_evidence_is_counted_with_it`).

**A change of the notice address (N1).** What was told stays noted, and whoever is the receiver now is told what became of it. The queue is not forwarded, as before; a correction that waited there is found again by the round and written anew. A refused notice (any answer outside 200 to 299, so 4xx too) stays in the queue and is tried again after 2 s, then after twice as long each time, at most every hour, without an end. It does not keep the others waiting: a correction that was never tried goes before every one that is tried again, and new verdicts take turns with both (`test_notices_that_are_refused_do_not_keep_the_others_waiting`).

**While a record or its project cannot be read (Q1).** From the second round in a row without the settings, and at a start at once, every pass that was told is corrected with one number (section 22, JR11). Before that the correction is delayed and not lost: `_passes` and `_differing` give no answer, nothing is written, and the round compares the record again when it can be read. This is so for a pass that ended by a setting or a model. A reject or a re-check that is in the record itself needs no project and leaves at once also then, for example after a reject of the same picture (`test_a_correction_waits_while_the_project_cannot_be_read_and_is_not_lost`; for a pass still in the queue `test_a_notice_waits_while_its_pass_cannot_be_compared_with_the_project`). Nobody is told by mail, after any time. A notice that is already in the queue is counted as `heldNotices` under operation and in the administrator's summary. A correction that could not be queued yet is counted nowhere. Both are for the line-contract build.

Limits. The addresses and what was told to them are in the ledger. After a lost ledger both are lost with it: a receiver keeps the pass it was told, and nobody says so. What was told is known only where a notice address exists; a project with mail alone gets no message about a change of the setting. A pass sent before this version kept its notes can get one 재검 the receiver does not need. Naming another operating model corrects every automatic pass that was told. A pass of one person on the line with the check on is J6 and gets no notice before R14.

## 12. The reader's role

The current verdict and every count are the same for every reader. Kept from a person who can still decide second on a record: the first person's name, opinion, time, reasons and history, `recordedVerdict` and `당시 판정`, and the sign that a second person is awaited (`secondCheck`, the reason `second_check_pending`, the number of unconfirmed passes, the column `두 사람 확인`). A viewer, the first person, a manager and an administrator see all of it. Once nobody is asked any more, for example after an undo that left nothing waiting, the ledger gives the earlier verdict to every reader (section 22, JR8).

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
| 2. `판정이 갈린 사진` and `/review/disagreements` | every photo and line record with differing opinions, also when the difference came from the ordinary review; a settled one leaves. Sorted by when somebody differed. Deleted inspections and sorting runs are left out. This held for one half of the list only; it holds for what was said in a second check since `110a80028` (section 22, point 10) | `test_every_photo_on_which_opinions_differ_is_in_the_list`, `test_what_was_said_in_the_second_check_leaves_the_list_of_differences_like_all_others`, `test_a_difference_of_a_deleted_inspection_leaves_the_list` |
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

One thing of the same kind was left here and is solved by point 7 of section 22: at a real restart while an output folder cannot be reached, the comparison of the whole list wrote its reason and `server` over a move that is waiting. The file went to the right folder; the list of moved files then did not name the person whose decision moved it.

**Tests that were to be closed or explained.** The twelve and the eleven named after the merges pass at the heads where they last ran (section 8). `test_no_project_removal_after_a_concurrent_change[waiting-photo]` passes too. `test_every_way_out_has_a_row` passes: `report_tables._standing`, `decision_records._still_newest`, `notice_follow._differing` and `notice_follow.expected` have their rows.

**Marks left** (`count-marks.py` at `c5cbb08de`: 28 `xfail`, 11 `skip`, 6 calls; one call is new, `test_record_recovery_2026_12_23.py:74`, which skips where SQLite is older than 3.42; section 22 adds the case JR13):

| File | Marks | Waits for |
| --- | --- | --- |
| `test_one_verdict_at_every_exit.py` | 27 cases: the counts of each state with a stop and the five columns one by one; two about `field_evidence`; `line_answer`, `line_resend` | the locks series (d); rc-line-1; fx-linehard-1 |
| `test_crosscheck_join_2026_12_23.py` | J6, J6b | the line-contract build R14 |
| `test_crosscheck_verdict_round6_2026_12_22.py` | the four `Part B (C4):` cases | they stay as they are |
| `test_crosscheck_resultcounts_2026_12_22.py` | C9 and C13; ten more are skipped with one unmarked test, because `pass_progress` and `review_counts` are not here | the branch that brings those modules |
| `test_review_security_third_fx_verdictout_1_2026_12_22.py` | V7 | the trunk, after group 3 |

**Lines of the walk that are left:** the group of (d) (section 20), the four of the screen list and R3 (section 19), and the texts and explanations that belong to au-copy-1 and rc-explain-1. F1 is gone. The comparison of the walk was not run by me on this head.

**Copies of a pass.** For a pass the rule of rc-admin-1 stands (it is not copied a second time) and comes with the merge of that branch; for 재검 and 불합격 the rule here stands. Nothing was changed for it here, and no test fixes the second copy of a pass.

## 22. The round after the examination of the join

The two repairs of the copies, points 3 to 13, the re-check JR1 to JR13, the error that stopped the server, six failures of the hosted run of `d5f283f2a`, R6-A1 to R6-B4 of the second examination, R7-1 to R7-3, eight cases of the hosted run of `553f8f880`, the points A to D and J2-1 to J2-12, a ledger row whose text is no UTF-8, one notice for one stopped project, notices and mails that cannot be read, and two tests that depended on timing. Test names without a file are in `test_copy_folders_follow_2026_12_23.py`; "re-check" is `test_crosscheck_join_recheck_2026_12_23.py`, merged with `0a60c1258` and unchanged in its assertions.

### Every point

Where a row does not say more, its tests ran again on the last head of the product. The numbers and the exact heads are under "What ran".

| Point | Commit | What holds now | Tests |
| --- | --- | --- | --- |
| 1, JR9 | `a1a36d852` | below | below; re-check `test_copy_after_receipt_goes_away` |
| 2 | `2f695459d` | below | below |
| 3 | `99f318881` | A pass file that was taken before a hold stays in the list. A later reject reports it with its name and place. While the project holds the pass it is looked for once, not in every round. What the first start of this version changes goes to a receiver under one number, and a file it finds missing is in the status without a message of its own | `test_a_pass_file_that_was_taken_before_a_hold_is_reported_at_a_later_reject`; `test_pass_files_that_were_taken_long_ago_are_told_in_the_status_and_not_one_by_one` |
| 4 | `0f0d7730d`, `96cbef941` | Each open publication and the comparison are carried out by themselves; what stays open is told as waiting. The operations status shows the other inspections too | `test_an_inspection_that_cannot_be_read_stops_no_other`, `test_a_stop_during_the_publication_of_a_copy` |
| 5 | `45b309050`, `553f8f880` | The next inspection says the same word for the same reason as the first. In the anomaly case that is 재검. The segmentation model rejects the photo by itself, so its word is 불합격 | `test_crosscheck_paths.py::test_real_model_passes_nothing_by_itself_and_repeats_only_a_standing_decision` |
| 6, JR12 | `066b2e2db`, `1bd9167ce` | A rename into the pass folder that lands late asks the verdict again in its own thread, under the locks, and takes the file out at once. No request waits longer for a folder than before | re-check `test_late_rename_after_a_reject`; `test_a_rename_into_the_pass_folder_that_takes_too_long_asks_again` |
| 7 | `ef42a914d` | A waiting move keeps its person, reason and time; the comparison changes only its target, and adds a row where none waits | `test_a_waiting_move_keeps_who_asked_for_it_and_why_and_when` |
| 8, JR10, JR11 | `34d60e73c` | below | re-check `test_missing_catalogue_after_restart`, `test_notice_after_restart_with_no_catalogue`; the tests below |
| 9 | `b77aa85fd`, `a11a59f7a` | A settled pass that waits for one more person is answered by the ordinary buttons, without `override`: 합격 adds that person's good, 불합격 is their reject. Not for the manager who settled, nor for anybody whose good stands. A second manager has the buttons | `test_join_fixes_2026_12_23.py::test_a_settled_pass_is_answered_from_the_review_screen` (inspector and second manager, both answers), `..._asks_nobody_with_the_check_off`; the enumeration sends what the screen sends; `web/e2e-team/waiting-pass.spec.ts` clicks it |
| 10 | `110a80028` | What was said in a second check leaves `판정이 갈린 사진` with the settlement or with its inspection, and stands in the one order of time | the two tests named in section 19, point 2 |
| 11 | `9a01b8560` | A damaged record is read past. While one is there, whoever may be the second person of a waiting pass gets 403 `decision_unreadable` with a sentence instead of an error; a manager gets the report. A start restores the row where its inspection still has it | `test_record_recovery_2026_12_23.py::test_a_damaged_record_never_opens_a_report_to_the_second_person` |
| 12 | `795bcaa64` | The two sentences say that every pass a person confirms waits for a second person. A third one spoke of a share on the page of label quality and was corrected | `messages.second.test.ts` and the web lane |
| 13 | this document | sections 7, 11, 12, 19 and 21 are corrected | |
| JR1, JR2 | `55dfdc616` | below | re-check `test_all_three_rows_absent`, `test_wrong_pixels_on_reject`; `test_ledger_follows_2026_12_23.py::test_the_start_reads_only_the_inspection_that_differs` |
| JR3, JR4 | `a5baf263f` | below | re-check `test_older_ledger_while_running`, `test_missing_file_while_running`; the other four tests of `test_ledger_follows_2026_12_23.py` |
| JR5, JR6, JR7 | `65308443e` | The dialog counts from the ledger, the list of copied files and the record of what was told, deleted inspections included. The folder itself is asked, so a file that was taken is not counted. When a folder does not answer, `passFolder` is empty and the dialog says that the number is not known | re-check `test_deleted_run_in_preview`, `test_no_file_left_to_move`, `test_deleted_run_notice_preview`; `test_the_dialog_does_not_know_the_number_while_the_folder_is_away` |
| JR8 | `af126dd62`, `49caa6d6d` | The ledger gives the earlier verdict to every reader when nobody is asked any more. The photo list and the CSV of an inspection followed with R6-B3 | re-check `test_closed_undo_history_for_inspector` |
| JR13 | `66b60ce2c` | **Open**: it belongs to the line-contract build, row R16. The line route is shut in the first candidate | its case keeps the strict mark, with R16 in the reason |
| F-1 | `b77aa85fd`, `a11a59f7a` | the same as point 9 | as point 9 |
| F-2 | `110a80028` | the same as point 10 | as point 10 |
| F-3 | `9a01b8560` | the same as point 11 | as point 11 |
| the stopper | `6a2aef2e5` | below | `test_settled_agreement_2026_12_23.py` |
| hosted 1 to 6 | in their table | below | in their table |
| R6-A1 | `f629af73e` | below | `test_a_picture_rejected_before_the_ledger_went_is_no_new_pass`, `test_a_watch_that_runs_while_the_ledger_goes_passes_no_rejected_picture`, `test_a_move_into_the_pass_folder_waits_for_the_comparison_with_the_new_ledger` |
| R6-A2 | `71e26d50c` | below | the seven tests in its part below |
| R6-A3 | `f7dfc0d7d` | A damaged settings file is treated like a missing one: from the second round, and at a start at once, the pass files leave and the corrections are sent. The comparison of that start is made without the settings and once more when they are read. A file that is only locked is tried again | `test_a_start_with_damaged_settings_takes_the_passes_out_at_once`; `test_notice_follow_2026_12_23.py::test_a_damaged_settings_file_ends_what_was_told_like_a_missing_one` |
| R6-A4 | `cdb123a84` | The comparison reads all its rows and asks afterwards, so a decision can be stored meanwhile | `test_a_decision_is_stored_while_the_files_are_compared` |
| R6-A5 | `600e440ea` | Settings that hold NaN or Infinity are not lost: SQLite says that such a text is no JSON, and the reader of the product decides | `test_settings_that_hold_a_number_sqlite_refuses_are_read` |
| R6-A6 | `486e7ba9d` | The test of J4 takes 503 with `records_differ` or `upgrade_check_running` and its sentence, or 409 `revision_conflict`, and nothing else | `test_record_recovery_2026_12_23.py::test_j4_a_file_put_back_while_the_server_runs_lets_nothing_out_and_takes_no_answer` |
| R6-B1 | `ef4eb1f09` | Only the test changed (hosted failure 6) | `web/e2e-team/second-check.spec.ts:412` |
| R6-B2 | `adabcf816` | What follows from an approved change is carried out without the check of the approval. No stored intent stays, nothing is logged as an error, and the copies move in the request | `test_what_follows_an_approved_change_of_the_check_is_carried_out_in_its_request` (on and off); `test_assistant_settings_preview.py` for the approval itself |
| R6-B3 | `49caa6d6d` | At the photo and in the CSV the earlier verdict is the same for every reader. It is left out only for a photo that waits for a second person who the reader may be. Both descriptions in the code say so | `test_join_fixes_2026_12_23.py::test_what_a_photo_had_been_is_the_same_for_every_reader_when_nobody_is_asked` |
| R6-B4 | this document | this section | |
| R7-1 | `449f4a8c8` | Evidence of a photo that lacks `pixels` reads as "not known". Evidence that cannot be interpreted holds its name, and its picture where that is known; it gives no pass and no dismissed region, stops no inspection, and the log names inspection and photo once | `test_unreadable_evidence_2026_12_23.py` |
| R7-2 | `f193c1987` | A pass whose record cannot be interpreted is 재검 at every exit, with the check on and off, and somebody is asked | `test_unmatched_records_2026_12_23.py`; `test_decision_summary.py`; `web/e2e-http/operation.spec.ts` |
| R7-3 | `3b8020416` | One project, or one inspection, that cannot be read stops no other, at a start and while the server runs; its passes are held and its pass files leave; the reason can be read | `test_one_project_stops_no_start_2026_12_23.py`; `StoppedNotice.test.tsx` |
| hosted case 5 | `43749f128` | An inspection whose photos an upgrade step holds is compared before the next request is answered | `test_legacy_model_inputs.py::test_upgrade_holds_old_model_even_after_the_bad_photo_was_excluded` |

### The error that stopped the server (`6a2aef2e5`)

Since J5 the outcome `agreed` has two origins: the stored answer of a second person, and the goods of two people behind a settled pass. The evidence took its time from the stored answer only. It takes it now from `decision_records.agreed_at`: for a settled pass the moment the second of the two people stated their own good.

- **Sequence 1.** `PUT /review/settings` answers 200, as do both lists of projects, the project and the settings. The photo reads what J5 says for the goods that stand: the manager and the second inspector are two people, so it is 합격.
- **Sequence 2.** After the settlement the photo reads 재검, because the reject ended the first person's earlier good and only the manager stands behind the pass. The first person's new good is stored (200) and the photo reads 합격: the manager and the first person both said good after the reject. The time of the evidence is that of the new good.
- **A restart** in that state and **the first start of this version** on such an installation come up and answer the same; `test_the_check_can_be_switched_on_over_a_settled_pass_of_two_people` is asked once for each beginning.
- **The correction** of a pass that was told is sent within one round of the sender.
- **One record that cannot be interpreted** holds its own pass as a re-check, is no evidence, is named in the log (each record once, at most 100 in one process) and stops nothing else. This is so for a damaged time, history or stored answer and for a row that is no JSON any more. `GET decision-summary` was an exception here until R7-2: it answers now, and what it still refuses is said there.
- **A request that answers an error has changed nothing**: the evidence is counted before the setting is stored. Copies that cannot follow at once do not make the request fail; the round carries them out.

Tests: `test_settled_agreement_2026_12_23.py`, 16 cases.

Every place that reads `reviewResults` by the key of an agreement, and what it does for a settled one, which has no such entry:

| Place | For the settled agreement |
| --- | --- |
| `field_reviews._check` | the fault; takes the time from `agreed_at` now |
| `field_reviews`, the answer to a new check (188) | reads the answer that was stored just before; a settlement does not come here |
| `decision_records.agreed_at` | asks for a settlement first, and reads the entry only otherwise |
| `decision_records`, the pace of the review (1456) | counts stored answers; a settlement is none and is counted as the decision it is |
| `review_claims.inspection_check_outcome` (182) | knows only the exact answer; it is asked after `settled_check` |
| `review_claims` (472), the version of the reports | counts entries; a settlement changes the record, which is counted there as well |
| `review_queue.entries` (339) | a settled pass is a kind of its own and is asked by `settled_check` (446) before |
| `review_queue`, the list of differences (749) | an entry leaves with the settlement (point 10) |
| `review_queue` (986 to 1007) | writes only |
| `opinions` (210, 284) | a missing entry adds no opinion; the goods of a settled pass are read from the history of the record |
| `access` (126), the photo of an inspection | looks for a stored different opinion only; nothing for a settled agreement |
| `report_tables` (567), the history of the second checks | one row for each stored answer. A settled agreement has no row there; it is in the history of the decision |
| `label_quality` (342, 488), `review_queue` (309) | labels only |
| `approval_revision` (61), `notice_follow` (52) | the name of the field, not its entries |

### Settings that cannot be read (point 8, JR10, JR11)

A file in the pass folder is a pass that stands, so it leaves when nothing can say that it does. One failed reading while the server runs moves nothing. From the second round in a row, and at a start at once, every file whose record says pass goes to 재검, without a warning for each file. The status of the copies says it once, with the time since when. Every pass that was told is corrected under one number. When the settings are read again, the next round compares every pass, returns those that stand, tells them again and ends the status. The mark of the comparison after a start stays until it has run once with settings that were read. Nothing goes into a pass folder meanwhile, by a watch, by a copy for a download or by a person's pass; a person's reject still moves its file at once.

Tests: `test_nothing_the_model_passed_goes_into_the_pass_folder_while_the_settings_cannot_be_read`, `test_a_persons_pass_waits_and_their_reject_is_moved_while_the_settings_cannot_be_read`, `test_the_pass_files_are_in_the_review_folder_from_the_second_round_without_settings`, `test_a_start_without_settings_takes_the_passes_out_at_once_and_compares_when_they_are_read`, `test_the_status_can_be_read_when_the_settings_are_really_lost`, `test_notice_follow_2026_12_23.py::test_lost_settings_end_what_was_told_with_one_number_until_they_are_read_again`, `PassCopyNotice.test.tsx`.

Limit: while the server runs, the round passed by a project whose `project.json` is missing or broken, because no project can be made of its folder. Closed with R7-4: from the second round on such a project counts as not started, and its files leave.

### The ledger and the inspections (JR1 to JR4)

**While the server runs.** A pass stands only while the ledger follows the file of its inspection. The file is opened and its change mark compared with the one the ledger noted, once for each inspection in one question. A file that cannot be read gives `UNAVAILABLE`, another mark `BEHIND`: 재검 in both cases on every list, photo and file (a sum and a filter go by the stored word until point (d)), and the comparison of the start is asked for, which reads the inspection again without a restart.

**How it stays quiet in ordinary work.** The two files are written in one transaction and read one after the other, so a decision between the two readings looks like a difference. A difference is therefore looked at again after 0.02 s and after 0.1 s; when many inspections differ, only the first waits. A file that is locked is being written by this server and is no difference. A connection that writes the inspection accepts the mark from before its own transaction. A comparison is asked for once for each difference, so one that stays does not start it again and again. The first opening of an inspection after an upgrade changes its mark only when it held a photo.

One expectation changed with it: `test_j4_a_file_put_back_while_the_server_runs_lets_nothing_out_and_takes_no_answer` wanted 503 for an answer sent then. The reading before it asks for the comparison now, so the answer may meet a photo that has already moved on: 409 `revision_conflict`. The test names both answers with their codes (R6-A6). Nothing is stored either way, and the reject stands without a restart now.

**At a start.** Every photo that people decided in an inspection must have its record in the ledger, and the index must name the same pixels as the ledger. An inspection that differs is read again, and only that one. No request is answered with a pass before the comparison is done (section 2).

**The ledger itself goes while the server runs (R6-A1).** The process notes for each ledger it has made sure of the file (device and file number), SQLite's own count of the changes of its tables, and the names of its tables and indexes. When the file is gone, when another one is in its place, or when that count differs, no pass of the project is answered, told or copied before the comparison of a start was made again; the loop asks for it when no request does. A photo a watch judges meanwhile goes to 재검. One difference is no exchange: the count grew and there are more names than before with none missing, which is a table that this version itself added later. A backup that is restored into the same file raises the count too, with the same names, and is seen by that. **The limit that stays:** an older ledger that is written over the file in place byte by byte, with the same file number and the same count, is not seen by this. What holds then: every inspection that was decided after that older ledger was made has another change mark than the ledger notes. As soon as its photos are read in a list, its pass is 재검 and the comparison runs, which finds its rejects too. Until something reads that inspection, or the server starts, a new pass of a picture that was rejected there can stand.

**The lock.** A change that needs a recount of the evidence is counted before it is stored (`field_reviews.transaction`). The write lock of the ledger is therefore held while the settings are written: another writer of the ledger, for example a line answer or a person's decision, waits for that write.

**Cost**, measured on the development server while other tests ran on it:

| | Without the new comparison | With it |
| --- | --- | --- |
| `/decisions?limit=500`, one record in each of 500 inspections, so 500 files are opened | 0.38 s | 0.56 s |
| `/decision-search?limit=200`, 200 inspections | 0.15 s | 0.24 s |
| The comparison of a start in which nothing differs, 100 inspections | 0.045 to 0.053 s | 0.056 to 0.067 s |

So a list costs about 0.4 ms more for each inspection it names. The comparison of a start with 500 inspections took 0.275 s (R6-A2 below); comparing the index with the ledger took 0.02 s with 500. An inspection that differs costs its reading again on top.

### Files that only a receipt knows (R6-A2)

An earlier version kept no list of the files it copied, and a lost ledger takes the list along. The round of the server compares the list, so it did not know a pass file that only the receipt in the inspection names. At a start such files are put into the list now, for both kinds of copy, and the comparison of that start and every round after it read them like all others.

- **When.** After the conversion of the settings, when they were read. While they cannot be read nothing is listed, no file whose record is a pass moves in an ordinary upgrade, and the mark of the start stays, so that the next round does it.
- **Only out of the pass folder.** A file goes into a pass folder, or between 불합격 and 재검, only after somebody acts on its photo in this version. No start and no round moves it for its receipt.
- **How the list tells an earlier version's file from one of this version.** A file of this version is in the list from the moment before it is visible, with its folder, and its receipt names the folder too. So a receipt without a row in the list is a file of an earlier version, or one whose list was lost. Of these only two kinds are listed: a receipt that names 합격, and one that names no folder. For the second the file is looked for once: in 합격 it is treated like the first; in another folder it stays there, its receipt gets the name of the folder, and it leaves the list again. A receipt that names 불합격 or 재검 is not listed. A stored move says where the file went after the receipt was written: an earlier version moved only to 재검, and a move of this version names its folder.
- **The notices.** What the first start changes goes to each receiver under the one number of the upgrade. A file that is not there any more is counted in the status of the copies, and nobody gets a message for each one.

| Test | Cases |
| --- | --- |
| `test_the_loop_takes_out_a_persons_pass_that_only_its_receipt_knew` | 4: after an upgrade and after a lost ledger, both kinds; the inspection file is lost |
| `test_the_loop_takes_out_a_pass_of_the_model_that_only_its_receipt_knew` | 8: the same four; a hold of the model, and a reject of the picture elsewhere |
| `test_a_reject_that_had_not_moved_its_file_takes_it_out_at_the_start` | 4 |
| `test_the_first_start_takes_out_a_pass_of_the_earlier_version_that_is_none_now` | 1 |
| `test_a_file_an_earlier_version_left_in_another_folder_stays_until_somebody_decides` | 6: the record is a pass or a reject; the receipt names the folder, names none, or is that of a copy for a download; then a decision in each direction |
| `test_a_first_start_that_cannot_read_the_settings_yet_moves_no_pass` | 2: both kinds |
| `test_pass_files_that_were_taken_long_ago_are_told_in_the_status_and_not_one_by_one` | 1 |

**Cost** of the list with many copies, on the development server while other tests ran on it (load 23 to 31):

| | Measured |
| --- | --- |
| A round of the loop with 10,000 files in the list | 1.18 to 1.40 s at load 29 (processor 1.11 to 1.18 s); 0.6 s in an earlier reading at a lower load |
| The first start without a list: 10,000 receipts are put into it | 3.4 to 3.8 s; the comparison of the copies after it 0.76 to 0.91 s |
| That whole first start | 27.7 to 30.4 s (processor 25 to 27 s), nearly all of it the reading of the 10,000 decided photos that every upgrade makes |
| An ordinary start with 10,000 files in the list | 1.45 s; nothing is left to list, which takes 0.011 s |
| An ordinary start with 500 inspections, files included | 1.12 to 1.18 s; the comparison of the inspections alone 0.275 s |
| The first start of this version with 500 inspections | 19.2 s (processor 4.7 s, the rest is the disk) |

### Evidence and records that cannot be interpreted (R7-1, R7-2)

**R7-1.** `inspection_evidence.interpreted` is the one place that reads stored evidence. What is missing or of another kind makes the photo wait for a person (`needsReview`), without a fingerprint, so nothing of it is copied. Every reader of `evidence.details`, and of the copy of it in the ledger, on a path that every inspection, every line answer or every page takes:

| Reader | For a record that lacks the key |
| --- | --- |
| `inspection_evidence.history` (every new inspection, every line answer) | was the fault. Reads `pixels` as not known; anything else holds the name, and the picture where it is known |
| `inspection_evidence.inherit` | gets only what `history` has interpreted |
| `inspection_evidence.read` and `stored`, used by `inspection`, `decision_records.derive`, `pass_stops`, `report_tables`, `review_claims`, `explanations`, `photo_tiles`, `decision_preview`, `field_learning`, `record_recovery` | the interpreted form. A missing `needsReview` makes it unreadable. A missing `sourceRun` does not: it counts as whole and is read by its name in three places, so a decision on such a photo ends in an error (500). No version wrote evidence without it; the repair is a row for later (R43) |
| `carried._scan` (a start, and an inspection that differs) | changed: reads every photo whose evidence is not whole, writes the hold, and lists it |
| `carried.source_facts`, `carried._original` | changed: an original that cannot be interpreted supports no repeat |
| `carried._records` and `record_recovery`, which read `pixels` in the ledger's copy | a missing key compares as "not known"; the record is derived again only when both sides know a picture and they differ |
| `live_copies.held_by_upgrade`, `preview_repair.receipts`, `inspection_counts._hold` | changed: read the interpreted form |
| SQL with `json_extract` (`PASS_FACTS`, the counts of `inspection_counts` and `review_queue`, `carried._records`) | a missing key is null, which is no pass and no hold; the photo is written once by the next comparison, and then these counts say 재검 |

**R7-2.** `decision_records.unmatched` is the one question: an entry of the history that cannot be read, or a second word that cannot be matched with the decision. `pass_stops` asks it as a condition of every pass. The reason is `record_unmatched`.

- **Who ends it, and how.** Anybody who may decide the photo, its first person too, by a new decision with the ordinary buttons (no `override`). The new record is written from the history of the inspection, which is readable. The odd entry is kept in the history and shown as `{"event": "unreadable"}`. When the record has more entries than the inspection, the first answer is refused with 503 `records_differ` while the inspection is compared again, and the next one is taken. With the check on, the new pass waits for its second person like any other. With the check off the photo stays 재검 until somebody decides, also after a restart.
- **`/decision-summary`.** Built: the day answers. The record is counted as waiting, never as passed, and its number is in `unreadable` (at most 100). The operation page says how many there are and links up to five of them. A record that gives no countable word at all (no source, no time, a line record with an odd history) is still refused with 409 `decision_summary_unavailable`; the message and `details.decisionId` name it.
- **Line records** with an odd entry are held by the line's own reading of the history (`verdicts.line`) and are listed after the next start.

Readers checked, each with the check on and off and after a restart: the photo rows of an inspection, the opened photo, `current_verdicts`, `change_decision`, the CSV, `/decisions`, `/decision-search`, `/decision-summary`, the outcomes of `review_claims`, the review list, the counts of today and of the first page, `operation_trends`, `report_tables`, and the notices and copies through `pass_stops`.

### A start that one project does not stop (R7-3)

The steps of a start that run for each project, in their order, and what each does when a project raises:

| Step | When one project raises |
| --- | --- |
| `search_jobs.recover` | logged, next project |
| `prelabel.recover` | logged, next project |
| `designation.migrate_all` | logged, next project; the project is read again by the next step |
| `inspection.recover_watches` (`start_project`: the project file, the settings, unfinished uploads, the inspections that resume) | the project is marked as not started, logged once with its name, and the next project starts. Its passes are held, its pass files leave the pass folder, and its receivers are told. At `d07536ddf` they were told only when the comparison of that start had been made; R7-4 repairs that |
| in it, `resume_inspections` | for each inspection: one that raises is named, and the others resume |
| in it, `carried.start_check` (own thread) | the project is marked as not started, as in the step above (since R7-4: at `d07536ddf` the error was only logged). The loop tries again, and no pass of the project is answered before it succeeds |
| `StartCheckFollowUp` (a comparison that takes longer than the start waits) | as `recover_watches` |
| `inspection_retention.start`, `decision_records.dispatch`, `carried.follow_up`, `duplicate_labels.start_filling` (threads) | each guards every project in each of its rounds: logged, next project |
| `recover_imports_at_startup` | guarded as a whole and not for each project: an error there is logged, unfinished imports stay unfinished, and the start goes on |

- **What can be read.** `operations-status` of the project answers with `stopped` (project, since when, reason, sentence), and `/home` with `stoppedProjects`. At `d07536ddf` that was not so for a project whose comparison fails, whose decision ledger is damaged or whose catalogue does not open: there `/home` answered an error to everybody (R7-4). A reader of whom nobody can say whether they work in the project gets the sentence without its name. Every other address of the project answers 503 with that sentence and `project_settings_unreadable` or `project_not_started`.
- **No restart is needed.** The loop starts the project as soon as it can be read, and compares it; its files go back where their passes stand.
- **While the server runs** the same holds from the first request that finds the settings unreadable.
- **An inspection whose file is damaged** stops only itself. (For a file that is there and does not open that holds since R7-4 only: until then its pass file stayed, and `/home` answered 500.) New inspections, the line and the other watches of the project go on: what that inspection holds against a picture or a name is read from the project's decision records, where every photo that is no pass holds (for a file that is there and does not open that is true since J3-13). None of its passes is repeated. When its file is back, it is compared and resumes without a restart.

### Expectations changed with R7-1 to R7-3, to accept or refuse

| Test | Before | Now | Rule |
| --- | --- | --- | --- |
| `test_copy_folders_follow_2026_12_23.py::test_an_inspection_that_cannot_be_read_stops_no_other[after the rename]` | the file of the damaged inspection stays in the pass folder and is told as waiting | it is in the re-check folder and nothing waits | ruling 8: a file leaves the pass folder when nothing can say that its pass stands |
| `test_settled_agreement_2026_12_23.py`, one record that cannot be interpreted | the sums of the day are refused | the day answers | R7-2 |
| `test_decision_summary.py`, three expected answers | no field `unreadable` | `unreadable: []` | R7-2: the day names the record |
| `web/e2e-http/operation.spec.ts`, the refused sum | the general sentence | the sentence of the server with the number of the record | R7-2: the refusal names the record |
| `test_copy_folders_follow_2026_12_23.py::test_a_copy_made_for_a_download_is_found_by_its_receipt` | `assert not` a row in `mes.copy_files` | `delete from mes.copy_files` | R6-A2: a start makes the list now, so the case has to take it away to have only the receipt |
| `test_verdict_legacy_upgrade.py`, `test_verdict_enumeration.py::test_real_stack_every_sequence_after_an_earlier_versions_history` | the state "as an earlier version left it" is made without `needsReview` | it is made with `needsReview: false`; the expected verdicts are the same | every version wrote that field; evidence without it cannot be interpreted (R7-1) |


### The two repairs of the copies

Both faults left a file in the pass folder for a part that is no pass. Neither copied a new pass.

**1. The server's own round compares the file of a person's pass as well (`a1a36d852`).** Something outside its record can end every pass. Three conditions do it without any action on the photo: `unlinked_reject`, `inspection_there`, and `rejected_elsewhere` by a line reject after the inspection of the pass was deleted. Only the passes of the model were marked for the round (`depends`), so the file of a person's pass stayed in 합격 until the next start. Every file whose record says pass is marked now. The comparison of the first start marks the files listed before; when the settings cannot be read at that moment, the comparison is kept for the first round that can read them.

| Test | Cases |
| --- | --- |
| `test_the_loop_takes_a_persons_pass_out_when_something_else_ends_it` | 6: the three conditions, a watch and a per-verdict copy. It calls the round and not the comparison |
| `test_the_copies_of_an_earlier_version_are_compared_like_the_others_after_the_first_start` | the settings can be read at the start, and not |
| `test_one_verdict_at_every_exit.py`, the column `followed_copy` | goes the way of the round when the record says pass. On the code before the repair four rows of a person's pass fail that way |

Cost, measured on the development server with 10,000 files of a person's passes from one inspection: 0.6 s for a round, nearly all of it processor time, and 0.8 s for the first start that marks them. An ordinary round only reads and holds no lock.

How long a file can stay: the round comes every 60 s and is looked for every 5 s, so about 65 s plus the round. A comparison takes at most a twentieth of the time; with 10,000 files that asks for 12 s between two of them and does not matter, and above about 50,000 files it would make the time between rounds longer than 60 s. An output folder that does not answer adds up to 20 s for each file in it, also for the projects behind it in the round. Moving many files at once was not measured.

**2. The inspection says by itself where the files of a per-verdict copy were put (`2f695459d`).** The receipt is written again in the transaction of the publication. It has a row for every file and not only for those in 합격, with the folder the file lies in, and it follows every later move, so a photo that was passed after the copy is known to lie in 합격. A publication that a stop interrupted gets its receipt at the next start. Where the list and a receipt name different folders, one of them is an older copy, and the file is looked for in all three; this holds for the receipt of a watch too.

| Test in `test_copy_folders_follow_2026_12_23.py` | Cases |
| --- | --- |
| `test_a_copy_made_for_a_download_is_found_by_its_receipt` | 4: the ledger is lost, an older one is put back; the photo is rejected, the pass is taken back |
| `test_a_file_that_was_moved_into_the_pass_folder_is_found_there` | 4: the same two, a watch and a per-verdict copy |
| `test_a_file_that_was_taken_from_the_pass_folder_is_told_after_the_ledger_was_lost` | 1: a person is told of the missing part |
| `test_a_publication_the_server_did_not_finish_gets_its_receipt_at_the_start` | 1 |

On the code before the repairs the 8 cases of the first repair fail, and 7 of the 10 cases of the second; the other three hold there already.

### The six failures of the hosted run of `d5f283f2a` (51261894121)

| Failure | Cause | Changed |
| --- | --- | --- |
| 1. `test_blind_repeat[OK]`, `[NG]` | the reader's role took `secondChecks` from the answer of that reader; the test had not followed | the test (`f48f2cf75`) |
| 2. `test_upgrade_recounts_stored_evidence_and_closes_a_gate_that_no_longer_holds` | The product counts again. A process that made sure of a ledger does not do it again while the tables are the same (section 16), and the test played the upgrade inside one process. A real upgrade is a new process, and there the evidence is counted and the gate closes | the test (`f48f2cf75`): it forgets what the process had made sure of, as a new one does |
| 3. `test_approval_binds_current_settings_and_effective_defaults[approved-review_settings]` | An approval compares every write of its request with the settings that were approved. The change of the second check was stored, and the second write, which ends its follow-up, found other settings: 412 `assistant_settings_changed` for a change that had been made. `6a2aef2e5` kept the answer right and only logged the error | the product (`adabcf816`, R6-B2) |
| 4. `test_read_across_raise_and_decision` | the test recognised the request it holds by an argument that is no longer passed; the function was entered, and the test did not see it | the test (`f48f2cf75`) |
| 5. `test_today_reads_pending_work_without_initializing_unused_stores` | a first reading with nothing to store makes no ledger any more (section 16) | the test (`f48f2cf75`) |
| 6. `second-check.spec.ts:412` | The walk over the rejects looks for its next photo in the list of today since `67e888fac`, by the same request as the start page. The test held that request back to see the start page while it loads, and so held back the walk itself. It failed again alone at `45b309050` (run 51274342802) | the test (`ef4eb1f09`): it holds back only what is asked after the return to the start page |

None of them came from the order of the tests or from the hosted machine: each fails alone as well (1 to 5 on the development server at `d5f283f2a`, 6 in the hosted run named above).

### The eight cases of the hosted run of `553f8f880` (51275293168)

Each was run alone at `3b8020416`, on the development server unless the row says otherwise.

| Case | Result alone | Cause and repair |
| --- | --- | --- |
| 1. `test_every_exit_says_the_same[no basis kept]` | 1 passed | mine: `a5baf263f` (JR3, JR4) holds a pass whose inspection file differs from the ledger, and the state is made by changing that file by hand. Repaired in the test by `83e9b8e1e`: the ledger follows the file as it is made |
| 2. the same, `[a person's pass, no identity of the picture, then rejected]` | 1 passed | as case 1 |
| 3. `test_every_count_and_filter_says_the_same[a person's pass, no identity of the picture, then rejected]` | 1 expected failure | as case 1. The case has carried the strict mark "the counts, filters and the queue read the stored word" since before this round. In the hosted run it failed for another reason than the mark says; now it fails again for the reason of the mark |
| 4. `test_every_way_out_has_a_row` | 1 passed | mine: two functions of the copies were new or renamed (`_compare`, `_record`). Repaired by `83e9b8e1e`, which puts them into the table |
| 5. `test_upgrade_holds_old_model_even_after_the_bad_photo_was_excluded[True]` | 2 passed (both parameters) | mine: `a5baf263f`. The upgrade step that runs when an inspection is opened wrote its hold into the inspection and left the ledger behind it, so the first person's pass was answered 재검 until the comparison ran. Repaired in the product by `43749f128`; the expectation is unchanged |
| 6. `web/e2e-http/oriented.spec.ts:243` | passed, with a GPU, at `3b8020416` (3.9 min) and at `d5f283f2a` (4.6 min) | not reproduced on the server on either head. The line compares the position of a count with the bottom of the zone names in the chart after a training. This round changed nothing in that page. I did not look for the property of the hosted machine that makes it fail |
| 7. `test_crosscheck_join_2026_12_23.py::test_raise_preview_after_a_move` | 1 passed | mine: `65308443e`; repaired by `65d19deb8` |
| 8. `web/e2e-team/second-check.spec.ts`, the keyboard case | passed in the hosted run 51361704216 (`6d146b756`) | the test held back a request that the walk itself needs since `67e888fac`; repaired in the test by `ef4eb1f09` |

No expectation of these eight was changed.

### Two cases of the hosted whole set of `3b8020416` (51305773834)

Each was run alone three times on the development server at `2de11d21c`, whose web code is that of the final head (output folder `two`). Neither test was changed.

- `web/e2e-http/photo-import-checks.spec.ts:121` (fails at line 186): 3 of 3 passed. Not mine as far as I can see: `553f8f880..3b8020416` changes nothing in the photo import; what it shares with that page is the check of the settings before every request (`access.enforce`). The test depends on timing at line 186: after the lost answer the page reads the job record and shows the notice only then, and the test waits the general 5 seconds for it. I did not see the trace of the hosted run, so that this limit was the cause there is an inference.
- `web/e2e-http/admin-setup.spec.ts:124` (fails at line 140): 3 of 3 passed. Not mine: that range changes nothing in the upload of pretrained files. The test depends on timing between lines 135 and 136: it presses 멈춤 as soon as the page shows `받음 (n%)`, and the page shows 0% before the first piece of 8 MiB is sent (`setupHttp.ts`, `uploadPretrained`, the first `onProgress`). When the press comes before the first piece is answered, the server holds 0 bytes, and line 140 asks for more than 0.

### The points of 19:36 and the GPT check of `3b8020416` (A to D, J2-1 to J2-12)

| Point | Commit | What holds now | Tests |
| --- | --- | --- | --- |
| A | `fc12293e8` | The first page keeps the notices of the projects that stopped, from every page of the answer. The client put the pages together and lost the field | `collectionPages.test.ts` (3); `web/e2e-http/today-single.spec.ts` (1). On the old code 3 of 3 and 1 of 1 fail |
| B | `5e7861b75` | A project that is not started is left out before the page is cut, so it takes the place of no other | `test_one_project_stops_no_start_2026_12_23.py::test_a_project_that_did_not_start_takes_no_other_off_the_first_page` (start, settings); on the old code the case of the start fails |
| C | `4cdfb55ba` | A project counts as started after the last step of its start. Until then no file of it goes into a pass folder and no receiver is told 합격, in any round | same file, `test_no_pass_leaves_in_any_round_before_the_last_step_of_the_start`; on the old code the file and the notice went back and forth in every round |
| D | `9d5495945` | What a loop meets again in every round is in the log once for each project and state, and again after it has worked: the change watch, the sender, the mail, the inspection input, the follow-up of decisions, the follow-up of the second check, the comparison and the queue of the copies | same file, `test_what_a_loop_meets_again_in_every_round_is_in_the_log_once` (settings that are no JSON, and an array): it counts the lines over at least 12 rounds, twice. It found the last four places |
| J2-1 | `9d5495945` | below | re-check 2 `test_deleted_inspection_with_a_reject`; `test_deleted_reject_2026_12_23.py` |
| J2-2 | `9d5495945` | A decision that stands and names nobody, or has no time or revision, is no pass, with the check on and off. It waits until a person states it again (`record_unmatched`) | re-check 2 `test_no_actor_in_the_last_opinion` |
| J2-3 | `9d5495945` | A claim without a time, or with one that cannot be read, goes back to be assigned again. The log names it once | re-check 2 `test_claim_with_no_time`, `test_one_odd_claim_during_first_start` |
| J2-4 | `9d5495945` | Settings that are JSON and no object are unreadable settings while the server runs too. `settings_kept` is the one answer for the copies and the notices | re-check 2 `test_live_settings_that_are_not_an_object`, `test_a_notice_when_settings_become_an_array` |
| J2-5 | `0284a34a0` | **Known limit**, below | its strict mark names the limit |
| J2-6 | `9d5495945` | A pass that was told and whose ledger row is gone is corrected to 재검. The receipt keeps its key at the second look | re-check 2 `test_correction_for_a_lost_record_before_restart` |
| J2-7 | `0284a34a0` | **Known limit**, below | its strict mark names the limit |
| J2-8 | `9d5495945` | A copy an earlier version left in 재검 stays there until its photo is judged in this version. A change of settings moves such a copy only out of a pass folder | re-check 2 `test_an_earlier_copy_with_unknown_folder_during_two_settings_changes` |
| J2-9 | `9d5495945` | `needsReview` counts only as true or false; a number makes the evidence unreadable, in Python and in SQL | re-check 2 `test_a_number_in_place_of_the_evidence_flag` |
| J2-10, J2-12 | `9d5495945` | A field assignment, or its key, of a wrong shape is no evidence of its record; the record reads unconfirmed, and lists, sums and the change of the settings answer | re-check 2 `test_change_the_setting_over_one_unknown_field_key`, `test_one_field_assignment_that_is_not_an_object`, `test_one_assignment_with_a_damaged_key`, `test_due_field_recount_with_an_unreadable_key` |
| J2-11 | `9d5495945` | A request that stores a verdict asks again when its writing connection is open, and answers 503 `upgrade_check_running` when the comparison is owed. The line does the same for a pass | re-check 2 `test_ledger_replaced_just_before_a_new_answer_is_saved`; `test_deleted_reject_2026_12_23.py::test_a_line_pass_is_not_stored_in_a_ledger_that_was_just_exchanged` |
| A ledger row whose text is no UTF-8 (21:17) | `58fa6c981` | below | `test_record_recovery_2026_12_23.py`, 9 cases named `…no_text…` |
| One stopped project, one notice (21:39) | `965de13f3`, `6d146b756` | below | `test_one_project_stops_no_start_2026_12_23.py::test_a_stopped_project_is_one_notice_for_every_reader_on_every_page`; `collectionPages.test.ts` |
| A told pass whose record cannot be read | `83aaaa34b` | below | `test_unread_notices_2026_12_23.py`: `test_a_told_pass_whose_record_is_damaged_…` (3), `…_is_no_text_…`, `test_a_note_of_what_was_told_…`, `test_a_change_of_the_setting_ends_…` |
| A queued notice or mail that cannot be read | `83aaaa34b` | below | same file: `test_a_damaged_notice_…` (7), `test_a_damaged_alert_…` (5), `test_a_damaged_mail_…` (4), `test_addresses_that_cannot_be_read_…`; `UpgradeNotices.test.tsx` |
| A copy test that depended on timing | `83aaaa34b` | below | `test_crosscheck_paths.py::test_a_region_decision_takes_an_earlier_versions_copy_of_a_rejected_photo_out_of_the_pass_folder` |
| A test of J2-1 that depended on timing (hosted run 51327362240) | `83aaaa34b` | below | `test_deleted_reject_2026_12_23.py::test_the_first_start_of_this_version_takes_back_a_pass_given_after_the_deletion` |

"Re-check 2" is `test_crosscheck_join_recheck_2_2026_12_23.py`, merged with `36dc66f14`. No assertion and no preparation of it was changed. Twelve marks are gone; the marks of J2-5 and J2-7 stay, and only their reason was changed: it names the known limit.

**A fault of my own in J2-2, found by the hosted run and repaired in `ea0554e4c`.** The query that finds a record nobody can read named a column of the outer query in the ORDER BY of a subquery. SQLite 3.54 of the development server allows that; SQLite 3.45 answers `no such column: body`. The review queue, the sums and the trends then failed with an error; no verdict was given wrongly. The hosted run of `0284a34a0` (51318841602) shows it. The entry is found by its key now. I reproduced the refusal and the repair on SQLite 3.45.3, and on 60,000 made-up histories the old and the new query give the same answer (SQLite 3.54.0). The error was never outside this branch.

**A second fault of my own in J2-2, repaired in `634673be7`.** An inspection that only sorts can have a category called OK. Such a record of an earlier version, whose history names nobody, was listed by the sums of the day as one nobody can read. A sorted photo is no good that somebody has to sign, so it is not listed any more (`test_decision_summary.py::test_summary_counts_current_direct_decisions_and_frozen_categories`, unchanged).

### A ledger row whose text is no UTF-8

**What the old code did** (`ea0554e4c`, folder `u8`, 8 of 8 cases fail): the start of the project ended with `Could not decode to UTF-8` in the first reading of the ledger, so the project did not start again until the row was gone, whether SQLite still called the row JSON or not. While the server ran, the pass of that photo was held, and the list of the decisions raised the same error for the whole project. So the project did stop. No verdict was given wrongly.

- **What holds now.** Every connection of the server that reads the ledger (the check before an upgrade, `team_upgrade_precheck.py`, reads it by itself and does not: it then reports 0 line passes; row R38) takes such a text as one that is no JSON (`record_recovery.as_text`), so its record is one that cannot be read, and no other row is touched. The start finds it although SQLite calls it valid JSON, keeps its bytes (a blob in `damaged_decisions`, which every later reading can take), and goes on as for any row that cannot be read: a re-check stands there, and the record is written again from its inspection when that shows the latest word. No rule of verdicts is new.
- **While the server runs.** Whoever meets such a row gets no pass from it, and the next request, or the follow-up loop, has the project compared again, which sets the row aside. Each such text asks for that once.
- **Its key or its time.** A key that is no UTF-8 is taken from the record. When the record is lost too, the row gets a key that begins with `unreadable-`, stands as a re-check a person can answer, and holds the passes of the project until then, like every record of which nothing is known. A time that is no UTF-8 is taken from the record or the trends.
- **Cost.** The start looks at each row once more: 73 ms for 50,000 rows on this work computer.
- **Not changed.** The answer kept for a request of the line (`line_requests`), when it is no UTF-8: the request that is sent again fails, as with any such text that is no JSON, and gives no pass; the code that reads it belongs to another build. The restore tool (`team_restore.py`) reads the ledger by itself, as text (`_decision_times`), so by the code it raises at such a row. I did not change it and did not run it with one: you decide.

### One stopped project is one notice

- **The cause** was as the walk read it, and there was a second one: a page that ends before the project's place had not read its settings, so it gave the general reason (`project_not_started`), and it did not know who works in the project either.
- **One reason.** `unstarted.listed` reads the settings of each project whose start raised, on every page of the answer. The reason is the exact one everywhere: `project_settings_unreadable` when the settings cannot be read, else `project_not_started`.
- **One notice.** Each notice has a `noticeKey`, and the screen keeps one for each key. The key is drawn at random (8 bytes) when the project is first told of after a start of the service, and is kept in memory only. It is made of nothing of the project, so it tells a reader only that two notices are about the same project, not which one. Number and name stay hidden from a reader of whom nobody can say whether they work there.
- **The test** has 106 projects and reads the answer in pages of 100 as an administrator, a manager, two inspectors and a viewer: two stopped (one on each page) give exactly two notices for each of the five; one stopped on the second page gives one, with lost settings and with a start that raises; none after they are back, and every project once.
- **While a project comes back** (`6d146b756`). The answer is read in pages. A stopped project that starts again between two of them moves the later ones on by one place, so one project came twice, on the screen until its next reading. The hosted run and the server run of `83aaaa34b` met it in this test. The screen counts each project once now (`collectionPages.test.ts`). In the opposite case, a project that stops between two pages, one project can be missing until the next reading; that is so for every list read in pages, and I did not change it.

### One damaged byte and the notices behind it

**A told pass whose record cannot be read** (`notice_follow.follow`, `decision_records._published`). Each told pass is compared on its own. A record that cannot be read as one, or of which a field is damaged so that nobody can say what it is, is no pass any more: its receiver is told 재검 (`record_damaged`) once, the log names the record once, and the others are compared as before. Before, such a record was passed over in silence, and a queued notice of it, a reject too, came back in every round without leaving. When the text is no UTF-8 the project is compared again, which sets the row aside; when the inspection still shows the pass, the receiver goes on holding 합격, because that is what stands. The same reading was at three more places in `notice_follow`, and they are repaired too: the warning before the two-person check is changed, the count that closes a change (one damaged record kept the change open, and nothing after it was compared), and the noted verdict itself (`notice_told`): when that is damaged, the verdict of now is told again.

**A queued notice that cannot be read** (`unread_notices.py`). It is taken out of the queue in the same transaction that looks for the next one, and the next one leaves in the same round. Its bytes stay in a table of their own under its delivery number, and the delivery record names it. What it was about is found from the text, when that part is whole, else from the note of what was told and from the revision number of the notice (two decisions of the same millisecond share one; then both are told again, which changes nothing for the receiver).
- The decision can be read in the ledger: its verdict of now is queued again under a new revision (`notice_rewritten`: `보내지 않음: 저장된 통보를 읽을 수 없어 현재 판정을 새 통보로 보냅니다`).
- It cannot, or the entry was an operating alert: the operation overview names it with number, channel, time and what is known (`읽을 수 없는 통보가 있어 보내지 못했습니다`, field `unreadNotices`), until a manager or administrator presses the same button that closes the notices of an upgrade. The bytes stay after that.
- A damaged notice that a newer one of the same decision had replaced is only taken out.
- An entry that names nothing and was numbered for no decision (an empty object) is sent as ever: an existing test asks for it, and my first form of the repair had set it aside (`6d146b756`).

**A queued mail that cannot be read.** The same: taken out, bytes kept, named in the mail's own delivery record and in the overview, and the next mail leaves in the same round. Mails are about no single decision. **The list of addresses** when it cannot be read: before, no mail of the project left, the delivery record said nothing of it, and the page of the mail settings answered with an error. Now the page answers and offers to save the addresses again, the delivery record says why, and an alert is kept and tried again as after any failure.

**Other readers of the four tables** (all that name `mes.outbox`, `mes.notice_told`, `mes.mail_outbox` or `mes.hook`):

| Reader | Read a damaged body the same way? |
| --- | --- |
| `readmit_alerts`, `alert_mail.readmit` (the hour's round, the end of the retry window) | Yes: one damaged alert ended every round of its queue. Repaired |
| `alert_retries` (held and waiting alerts, in the operation overview and the summary for administrators) | Yes: one damaged alert that had failed once, or that waited while the receiver is switched off, ended the whole overview with an error. Repaired: the kind is unknown |
| `configure` (another address for the receiver) | Yes: the address could not be saved. Repaired: such entries are set aside first; a decision is dropped as before, an alert is named |
| `_still_newest` (the last look before a notice leaves; it reads the ledger) | Yes: a reject whose ledger row was damaged raised before each sending. Repaired |
| `_claim`, `queue_state`, `held_notices`, `server_setup._unlisted_notices` | No: numbers only |
| The manual retry of an alert or a mail | No: it moves the body unread; the next round judges it |
| `mes.hook`: address and signing key | They are read as text and not taken apart. A damaged address is refused and a damaged key gives a signature the receiver refuses: both are failed deliveries in the record, tried again, and nothing leaves the queue |
| `drift`, `drift_watch`, `calibration`, `carried`, `live_copies`, `field_evidence`, `operations_status` | No: they only add entries, or ask whether there is a receiver |

**A limit.** A byte that turns one number into another valid one, in a notice or in a record, is seen by nobody: there is no checksum over them.

### Two tests that depended on timing

**The copy of a rejected photo in the pass folder** (`test_crosscheck_paths.py`, seen by the author of the deployment branch). The test looked too early; the product was right. It plays an earlier version, which left the copy of a reject in the pass folder, by switching off the move of this version while the reject is stored. The follow-up loop of the server found that copy by itself, as it should, and moved it to 불합격 before the test looked for it in 합격. In the product a reject notes the move in the transaction that stores it and makes it right after the commit, in the same request (`test_live_copy_leaves_the_pass_folder_in_the_same_operation_as_the_pass`); the loop is the second net for a folder that did not answer. So there is no time in which a photo that reads 불합격 stays in the pass folder unless the folder itself cannot be reached. The loop takes no part in that test now, so nothing is left to wait for, and the test still shows that the request alone moves the copy. With 12 seconds of pause in the preparation the earlier form fails with the reported assertion and the new form passes. No assertion was changed. The other tests that play the earlier version in this way hold the loop still already.

**The first start after the deletion of a reject.** On the busy hosted machine the notice of the pass was held for its five seconds, because the lock of the project was taken, and the test stopped sending before it left. It goes on sending now until the pass was told (at most 20 rounds of a second). No assertion was changed.

**One expectation changed with J2-2, to accept or refuse.** `test_settled_agreement_2026_12_23.py::test_one_record_that_cannot_be_interpreted_stops_nothing_else[settled-odd_actor]`: a settlement whose entry names nobody read 재검 with `pending`. It reads 재검 with `unmatched` now, because a good that nobody signed is no pass with the check on or off (`5dfb55610`).

**One preparation changed with J2-11, to accept or refuse.** `test_operations_stage2.py::test_line_publication_checks_the_current_stored_evaluation_minimum` calls the function that stores a line record and passes by the route, which compares the project first. A pass is refused there now while the comparison is owed (503), so the case makes the comparison before (`2de11d21c`). None of its assertions changed.

**A line of `line_inference.py`.** That file belongs to another build and was not changed. The question of J2-11 is therefore asked in `carried` where every line pass comes by: `line_pixels`, `store_line` and `settle_line`.

**C, what to know.** In the first start of this version the files that stand in the pass folder already stay there while the start is under way, and the receivers keep the passes they were told. When it fails, the files leave and the passes are corrected (the second for a start that fails before its comparison only since R7-4). When the comparison took longer than the start waits, it can be done while the inspections are still being resumed: from then on a request can copy a pass into 합격 and the line can be answered 합격, before the last step of the start. The comparison is made by then, so no pass that was withdrawn goes out. A start that neither ends nor fails has no limit of time (row R45): its receipts are not listed and its told passes are not corrected as long as it lasts, and requests get 503 with the progress.

**B, what I was asked to look at.** `summarize` answers None only by a race: `visible` has asked the same role with the same settings just before. The other users of `project_page`: `routes.list_projects` skips a project after the cut only by the same race, and lists the projects that are held; `lifecycle.server_original_transfers` skips nothing; `server_setup` counts missing folders as entries; three lists in `access` and the one in `review_queue` have no limit. So no other page loses a project. A comparison that fails made `/home` answer 503 for everybody, and not only while the server runs, as this text said: a restart did not end it. R7-4 leaves out that project. While a comparison is under way `/home` still answers 503 with its progress, for every project.

### A reject of an inspection that was deleted (J2-1)

A person's reject that nobody withdrew goes on stopping a pass of the same picture after its inspection was deleted. The later photo reads 재검 with the reason `deleted_inspection_reject`; there is no link, because the inspection is gone.

- **What ends it.** The person who gave the reject decides the same picture again in a later inspection, or agrees with a pass there as its second person. From then on the ordinary rules apply to the newer word. Nobody else's pass ends it. When they undo the newer word, the reject stands again. When that person is gone, the photo stays 재검 until it is rejected; a manager's settlement for that case is not built (a row for later, as you wrote).
- **Kept apart.** `carried.keep_words` writes what each person says about each known picture of the inspection into a table of its own (`deleted_words`), read from the ledger by the one reading of opinions (`opinions.reading`), at the deletion and at the first comparison of an inspection that was deleted before. Only `carried.deleted_reject` reads it, and only to stop a pass. No verdict of a deleted inspection, 합격 or 불합격, is repeated.
- **Which words count.** A reject its author took back, or one that two other people answered with good, holds nothing. A newer good counts also when its own inspection is deleted later: it had replaced the reject. A pass in a trial ends nothing. A reject whose record cannot be read, but which the index knows, holds and is nobody's.
- **A picture nobody knows.** A reject whose picture is lost holds every pass of the project as before, and archiving and deleting its inspection stays the way out (your answer of today). At the first start of this version an older deleted inspection whose record kept no picture adds no hold.
- **The line.** A new line pass, and one that is sent again, is held as well. The line names its general reason (`changed_evidence`, `conflicting_decisions`), because its code belongs to another build.

**For the update notes:** `이 버전을 처음 시작하면, 검사를 삭제하기 전에 사람이 불합격으로 판정한 사진과 같은 사진에 나중에 내린 합격이 재검으로 바뀝니다. 사본은 합격 폴더에서 나가고 수신 시스템에는 정정이 한 번 전송됩니다. 불합격을 판정한 사람이 그 사진을 다시 판정하면 끝납니다.`

**Expectations changed with J2-1: none.** Your message named two tests. `test_record_recovery_2026_12_23.py:425` stays by your answer. `test_carried_decisions.py:361` stays as well: it is about another picture with the same file name (pixels `e` and `d`), not about the same picture, and you asked to be told in that case. A name holds only while its inspection is there.

**The two things to look at.** The deletion is recorded with who and when: `delete_inspection` with the account, the time, the inspection and its model, in the access history of the project. The record does not say that the deletion ended a hold. **The confirmation before the deletion does not say it either**: `messages.lifecycle.ts`, `deleteRunBody`, speaks of the photos, the verdict files and the records that stay. The operation page names the deletion as one way out, without saying what it means for the part. The manual says both halves now (administrator, section 7, step 4).

### The two known limits

- **J2-5, an older ledger written over the file in place.** Sentences: administrator, "백업과 다른 경로·서버로 복구" (`프로젝트 폴더의 파일을 직접 바꾸지 마십시오.` and what follows), and `limits.md`, section 3, item 4. What an administrator does then: stop the service and start it again. **There is no command that makes a start read every inspection.** It is not needed for this case: each inspection carries a change mark, and a start reads again every one whose mark the ledger does not follow, which is every inspection that was decided after the older ledger was saved (`test_deleted_reject_2026_12_23.py::test_a_restart_compares_a_ledger_that_was_written_back_in_place`). Line answers have no second store: what the older ledger lacks of them is lost. You decide whether a command is wanted.
- **J2-7, a late move that can be seen until it is corrected.** The page on the copy folders did not say it. Added: administrator, "판정을 바꾼 뒤 서버가 하는 일", at `판정이 바뀌면 사본도 옮깁니다.`, and `limits.md`, section 3, item 5: a program that reads a copy folder follows the moves, and the notices carry the corrections.

### What ran

Everything below ran on `6d146b756`, the last change of the product and of the tests; the commit after it adds this section only. "Server" is the development server, without a GPU; the output of each file is there under `/tmp/fx-verdictout-1/`, in the folder named.

**Server: every test file that names what this round's last part touched** (73 files, 2,505 passed, 0 failed).

| File | Result | Folder |
| --- | --- | --- |
| `test_acceptance_admission` | 7 passed | `y3c` |
| `test_acceptance_clock` | 4 passed | `y3a` |
| `test_acceptance_outbound` | 20 passed | `y3b` |
| `test_alert_mail` | 50 passed | `y3c` |
| `test_api_v2` | 34 passed | `y3a` |
| `test_api_v2_home_operations` | 3 passed | `y3b` |
| `test_api_v2_lifecycle` | 12 passed | `y3c` |
| `test_api_v2_prelabel` | 10 passed | `y3a` |
| `test_assistant_decision_preview` | 33 passed | `y3b` |
| `test_assistant_operation_preview` | 37 passed | `y3c` |
| `test_assistant_product_journeys` | 22 passed | `y3a` |
| `test_assistant_project_removal` | 14 passed | `y3b` |
| `test_assistant_trends` | 5 passed | `y3c` |
| `test_calibration_evidence` | 77 passed | `y3a` |
| `test_camera_preview_upgrade` | 8 passed | `y3b` |
| `test_carried_decisions` | 9 passed | `y3c` |
| `test_check_and_publication_2026_12_23` | 4 passed | `y3a` |
| `test_copy_folders_follow_2026_12_23` | 166 passed | `y3a` |
| `test_crosscheck_drift_2026_12_20` | 39 passed | `y3b` |
| `test_crosscheck_existing_verdictout_2026_12_22` | 3 passed | `y3c` |
| `test_crosscheck_explain_2026_12_20` | 24 passed | `y3a` |
| `test_crosscheck_join_2026_12_23` | 29 passed, 2 expected failures | `y3b` |
| `test_crosscheck_join_recheck_2026_12_23` | 14 passed, 1 expected failure | `y3c` |
| `test_crosscheck_join_recheck_2_2026_12_23` | 28 passed, 2 expected failures | `y3a` |
| `test_crosscheck_mutation_2026_12_17` | 61 passed | `y3b` |
| `test_crosscheck_paths` | 37 passed, 3 deselected (without the three cases with a real model) | `y3c` |
| `test_crosscheck_review_guard_2026_12_20` | 23 passed | `y3a` |
| `test_crosscheck_verdict_round6_2026_12_22` | 57 passed, 4 expected failures | `y3b` |
| `test_day_one_calibration` | 54 passed | `y3b` |
| `test_day_one_routing` | 41 passed | `y3c` |
| `test_decision_store_creation` | 3 passed | `y3a` |
| `test_decision_summary` | 22 passed | `y3b` |
| `test_deleted_reject_2026_12_23` | 17 passed | `y3c` |
| `test_drift_hold_paths` | 4 passed | `y3a` |
| `test_drift_watch` | 26 passed | `y3b` |
| `test_evaluation_calibration_source` | 11 passed | `y3c` |
| `test_field_evidence` | 35 passed | `y3a` |
| `test_hold_reasons_across_paths` | 22 passed | `y3b` |
| `test_inspection_carry` | 36 passed | `y3c` |
| `test_inspection_runs` | 37 passed | `y3a` |
| `test_interrupted_copies_2026_12_23` | 7 passed | `y3b` |
| `test_join_fixes_2026_12_23` | 22 passed | `y3c` |
| `test_ledger_follows_2026_12_23` | 6 passed | `y3a` |
| `test_legacy_decision_projection` | 4 passed | `y3b` |
| `test_line_inference` | 14 passed | `y3c` |
| `test_normal_label_upgrade` | 10 passed | `y3a` |
| `test_notice_fields_2026_12_23` | 20 passed | `y3b` |
| `test_notice_follow_2026_12_23` | 133 passed | `y3a` |
| `test_one_project_stops_no_start_2026_12_23` | 18 passed | `y3c` |
| `test_one_verdict_at_every_exit` | 179 passed, 27 expected failures | `y3b` |
| `test_operating_model` | 92 passed | `y3a` |
| `test_operations_stage2` | 63 passed | `y3b` |
| `test_opinions_2026_12_22` | 163 passed | `y3a` |
| `test_quiet_ledger_2026_12_23` | 7 passed | `y3c` |
| `test_record_recovery_2026_12_23` | 57 passed | `y3b` |
| `test_review_claims` | 10 passed | `y3a` |
| `test_review_security_third_c_fx_verdictout_1_2026_12_23` | 5 passed | `y3b` |
| `test_review_security_third_fx_verdictout_1_2026_12_22` | 1 passed, 1 expected failure | `y3c` |
| `test_review_verdict_fixes_2026_12_18` | 38 passed | `y3a` |
| `test_second_opinion_in_review_2026_12_23` | 11 passed | `y3b` |
| `test_server_setup` | 56 passed | `y3c` |
| `test_settled_agreement_2026_12_23` | 16 passed | `y3a` |
| `test_team_assistant` | 46 passed, 1 skipped | `y3b` |
| `test_unmatched_records_2026_12_23` | 15 passed | `y3c` |
| `test_unread_notices_2026_12_23` | 23 passed | `y3a` |
| `test_unreadable_evidence_2026_12_23` | 39 passed | `y3c` |
| `test_v2_drift` | 5 passed | `y3b` |
| `test_v2_explanations` | 14 passed | `y3c` |
| `test_v2_model_kinds` | 23 passed | `y3a` |
| `test_v2_operation_trends` | 53 passed | `y3b` |
| `test_v2_oriented` | 21 passed, 1 skipped | `y3c` |
| `test_verdict_enumeration` | 164 passed | `y3c` |
| `test_waiting_pass_outputs_2026_12_22` | 32 passed | `y3a` |
| `test_crosscheck_paths`, the cases with a real model, on the CPU | 3 passed, 37 deselected | `y4` |

**Server, the web:** the generators, type check without a message and vitest 2,049 passed (206 files), at the tree of `6d146b756` (its web files are the same).

**Hosted, one after the other:**

| Lane and run | What | Result |
| --- | --- | --- |
| `pytest` 51350065717 | 58 test files, the first half (SQLite of the hosted machine) | 2,339 passed, 0 failed, 2 expected failures, 4 skipped |
| `web` 51356066478 | type check, lint, unit tests, build | passed |
| `http` 51356835585 | `operation.spec.ts`, `review-state.spec.ts` and the two specs of the 오늘 page, `today-single.spec.ts` and `today-aggregate.spec.ts` | 14 passed |
| `team` 51361704216 | `second-check.spec.ts`, `waiting-pass.spec.ts` | 4 passed |
| `pytest` 51362997255 | 57 test files, the second half | 1,327 passed, 0 failed, 2 expected failures, 21 skipped |

**Not run on this head:** the whole hosted set (you start it), the other browser specs, the cases with a real model on a GPU, and the Windows job.

**Old code.** The tests of the notices ran against the product of `965de13f3` (folder `u9`): 22 of 23 fail. The one that passes is the told pass whose text is no UTF-8, which `58fa6c981` had repaired already. The tests of a row that is no text ran against `ea0554e4c` (folder `u8`): 8 of 8 failed; a ninth case was added later. On `3b8020416` the tests of A fail (3 of 3 in vitest, 1 of 1 in the browser), the test of C fails, and of the two cases of B `[start]` fails and `[settings]` passes. The count of D was not run on the old code; it failed at four places while D was being written, and those were repaired. The test of one notice for one stopped project was not run on the old code: the walk had shown the three notices there.

**Runs of earlier heads that found something:** hosted 51318841602 (`0284a34a0`: the query of J2-2 on SQLite 3.45); hosted 51327362240 (`ea0554e4c`: 2,336 passed, 2 failed, both named above); hosted 51344241879 (2,337 passed, 2 failed) and the server run of the same files as below (folders `y1a`, `y1b`, `y1c`) at `83aaaa34b`: the same two failures in both, the empty notice and the project that came twice, repaired in `6d146b756`.

## 23. The round after the second look (R7-4, the rest of J2-1, J3-1 to J3-16)

On top of `d07536ddf`. Three things: what is lost or cannot be read of a deleted inspection's words, what keeps a project or an inspection from being read (R7-4), and the findings of the third re-check (`crosscheck-join-recheck-3-2026-12-23.md`) with J3-5b and J3-12 to J3-16, which came after it. Sentences of section 22 that said more than the code did are corrected there, in their places. New tests without a file are in `test_unreadable_files_2026_12_24.py`; "re-check 3" is `test_crosscheck_join_recheck_3_2026_12_23.py`, taken from the reviewer's commit with its assertions and preparations unchanged; ten of its eleven marks are gone.

### Every point

| Point | Commit | What holds now | Tests |
| --- | --- | --- | --- |
| J3-1 (J2-1) | `adb397f98` | What cannot be read never takes a reject away. A record speaks for its photo only when every entry of its history can be read; of any other the reject the index or the record knows stands as nobody's, and no good of it counts | re-check 3 `test_deleted_reject_with_one_unreadable_entry`; `test_deleted_reject_2026_12_23.py`: every wrong shape of an entry, a readable reject beside an odd entry, a later record with an odd entry, and the cases that must not change |
| J3-2 (J2-1) | `adb397f98` | `deleted_words` is a copy of what the ledger says. Every comparison finds a copy that is not what was written and reads it from the ledger again | re-check 3 `test_deleted_reject_after_loss_of_one_index_row`; same file, `test_a_kept_word_that_is_lost_comes_back_at_the_next_start`, `test_whatever_is_lost_of_the_kept_words_is_read_from_the_ledger_again` (all rows, one row, another word, the note of the inspection) |
| R7-4, 1 | `49ba3483c` | A project that is not started tells every receiver of a pass the correction, whatever stopped it and however early. What stands is told again when it starts | `test_a_receiver_hears_of_a_project_that_never_came_to_its_comparison` (no `project.json`, one without its keys, the unfinished uploads), `test_a_project_file_that_breaks_while_the_server_runs_stops_the_project` |
| R7-4, 2 | `49ba3483c` | An inspection file that is there and does not open is waited for one round of the loop (5 s). Then it is an inspection that cannot be read until it opens; the status names it, and its files leave | `test_an_inspection_file_that_does_not_open_is_waited_for_one_round` (no right to it, a folder in its place, a place nobody may enter), `test_a_file_that_opens_in_the_next_round_moves_nothing`, `test_what_is_waited_for_without_end` |
| R7-4, 3 | `49ba3483c` | A project whose comparison failed twice in a row, whose decision ledger is damaged or whose catalogue does not open is a project that is not started. `/home`, the project list and the operation status answer for every other one | `test_one_project_keeps_no_page_from_everybody` (ledger, inspection, catalogue; at a start and while the server runs; for a reader who works in it and one of whom nobody can say it), `test_a_comparison_that_fails_twice_while_the_server_runs_stops_the_project` |
| R7-4, the ledger is back | `49ba3483c` | The corrections leave before any new pass | `test_the_corrections_leave_before_any_new_pass_when_the_ledger_is_back`, `test_a_receiver_that_answers_nothing_does_not_keep_the_project_from_starting`; the list of an older ledger against the receipts: `test_an_older_ledger_that_names_another_folder_than_the_receipt_is_brought_together`; `test_a_file_that_cannot_be_moved_is_shown_as_lying_there` |
| J3-3 | `3760137f2` | The number of a decision is a positive whole number, in Python and in SQL. A text, true or 1.0 is none, and the pass is held (`record_unmatched`) | re-check 3 `test_a_revision_stored_as_text`; `test_unmatched_records_2026_12_23.py` |
| J3-4 | `3760137f2` | A blank author is the same everywhere: SQL takes away all that Python takes away (tabs, line ends, the wide space) | re-check 3 `test_different_representations_of_a_blank_actor` |
| J3-5 | `3760137f2` | A pass whose sample assignment lacks its key or its settings is held. Such a record is no evidence, and neither is one that lacks another field the count reads; no other record is stopped by it | re-check 3 `test_one_field_of_an_assignment_is_missing` |
| J3-5b | `c4f94912c` | `pending_run_review` and `pending_archives` read the assignment in one way and raise for no stored value. A photo that waits for a person and whose assignment does not say whether the evidence needs it counts as needed: the inspection cannot be deleted, and an archive does not hide it, until somebody has decided the photo | `test_unmatched_records_2026_12_23.py::test_a_waiting_photo_whose_assignment_says_nothing_keeps_its_inspection` (seven forms beside two sound records; both functions, the list, the deletion, and the end by a decision), `test_a_photo_after_one_whose_assignment_says_nothing_is_a_unit_of_its_own` |
| J3-6, J3-10 | `3760137f2` | A claim that does not say who took it and when (an empty object, an author that is a list or blank) holds nobody off: its item is assigned again | re-check 3 `test_empty_claim_can_be_taken_again`, `test_another_value_where_a_claim_names_the_owner` |
| J3-7 | `3760137f2` | A copy an earlier version left outside the pass folder stays in its folder, 불합격 as well as 재검, until its photo is judged in this version | re-check 3 `test_receipt_for_an_old_rejected_copy` |
| J3-8 | `3760137f2` | A receipt of a copy for a download that names no folder is unknown, and not 합격: the file only leaves the pass folder, and goes back only when it was found there | re-check 3 `test_unknown_location_of_an_old_download`; `test_copy_folders_follow_2026_12_23.py::test_a_file_an_earlier_version_left_in_another_folder_stays_until_somebody_decides` (a fourth receipt) |
| J3-9 | none | **Left**, for the small branch after the merge with R39 to R42: a project that stops between two pages of `/home` can hide another one until the next reading. The mark stays, with that reason | re-check 3 `test_home_when_a_project_stops_between_two_pages` |
| J3-11 | `3760137f2`, `4c582f642` | A person's pass whose record has no history names nobody and is held, with the check on and off, in the ledger, at the photo and in every count. A start writes a history that is missing or empty in the ledger again from the inspection, when the inspection's own record holds it; otherwise the photo waits for a person | re-check 3 `test_empty_history_of_a_persons_pass`; `test_unmatched_records_2026_12_23.py::test_a_history_only_the_ledger_lost_is_written_again_from_the_inspection` and `test_a_pass_whose_inspection_kept_no_history_either_waits_for_a_person` |
| J3-12 | `db7fc03fd`, `04303fae2` | A pass whose sample assignment cannot be read is a re-check until a person decides the photo again; that decision writes the assignment anew, and the two-person check of it runs and ends as always. A reject does not rest on the assignment and waits for nobody because of it. Details below | `test_unmatched_records_2026_12_23.py`: `test_a_pass_whose_assignment_cannot_be_read_ends_with_a_new_decision`, `test_a_reject_whose_assignment_cannot_be_read_waits_for_nobody_else`, `test_an_update_changes_no_record_an_earlier_version_wrote` |
| J3-13 | `d3d817f22` | An earlier inspection whose file is there and does not open is read from the ledger in a new inspection and on the line, like a damaged one: every photo of it that is no pass holds, and the operation status names it. A repeat that is to be taken back in it stays queued until it opens. An inspection that is truly gone is left out quietly, as before. Details below | `test_what_waits_in_an_inspection_that_does_not_open_is_held_in_a_new_one_and_on_the_line` (a closed folder, no right to read, a folder in the place of the file; each for a new inspection and an answer of the line), `test_a_return_waits_for_an_inspection_that_does_not_open` |
| J3-14 | `d3d817f22`, `97c416dad` | The re-check of J3-12 ends by a decision of a person on that photo. No start and no other writer of the record ends it, unless the whole assignment is there again (from the inspection, or in an older ledger). Details below | `test_unmatched_records_2026_12_23.py`: `test_only_a_person_ends_the_wait_for_an_assignment_that_cannot_be_read` (two forms; the record removed, its history emptied, an older ledger put back; the check on and off; a file in the folder and a receiver), `test_a_reject_never_waits_for_an_assignment_that_cannot_be_read`, `test_a_damaged_assignment_of_a_line_record_goes_with_a_persons_decision_only` |
| J3-15 | `d3d817f22` | The first page says that a project has to be restored only when it is held. A summary that cannot be read for another reason has its own reason (`project_summary_unavailable`), which says that it is tried again and names the log. Details below | `test_nobody_is_told_to_restore_a_project_that_only_could_not_be_summarized` (a busy catalogue, a full disk, an error outside the project, three faults of the program), `test_a_locked_inspection_file_is_no_damaged_project`, `test_the_loop_itself_names_an_inspection_whose_disk_answers_with_an_error`, `test_the_log_has_what_a_comparison_raised_after_the_start_stopped_waiting_for_it`; `web/e2e-http/today-single.spec.ts` |
| J3-16 | `732e7069c`, `1b0f8edce` | The test of J2-5 says one thing on every machine. Details below | re-check 2 `test_older_ledger_rewritten_in_place` and `test_older_ledger_rewritten_in_place_after_a_comparison_in_the_gap` (the limit, strict marks), `test_older_ledger_rewritten_in_place_while_the_server_opens_it` (noticed, an ordinary test) |

**The fourth cross-check** (`crosscheck-join-recheck-4-2026-12-24.md`; "re-check 4" is `test_crosscheck_join_recheck_4_2026_12_24.py`, the reviewer's file). Details in the parts below.

| Point | Commit | What holds now | Tests |
| --- | --- | --- | --- |
| J4-1, J4-11 | `e611d0dae`, `b541ddbc9` | A good that the ledger does not take ends nobody's reject and supports no settled pass | re-check 4 `test_deleted_reject_and_a_later_good_without_a_revision`, `test_good_counted_in_a_settlement_has_a_negative_revision`; `test_deleted_reject_2026_12_23.py` |
| J4-2 | `82a977109` | A mark `unreadable` in a stored history is no entry, in the counts as well | re-check 4 `test_a_marked_entry_beside_a_readable_decision` |
| J4-3 | `615d08278` | A held pass of an inspection that does not open holds its picture and its name | re-check 4 `test_what_the_ledger_holds_when_the_file_is_closed` |
| J4-4 | `6a1fff960` | An assignment that lacks what every version wrote is no evidence and gives no pass | re-check 4 `test_missing_value_used_by_the_sample`, `test_settings_of_a_sample_in_both_stores`; the generated test |
| J4-5 | `d20182f5b` | A blank name of a model names none | re-check 4 `test_config_holds_a_model_but_no_key_in_it_names_one`; the generated test |
| J4-6 | `b541ddbc9`, `7839debc0` | One reader for every entry | re-check 4 `test_white_space_and_revision`, `test_bad_time_with_no_clock_value`; the generated test |
| J4-7 | `108150a7e` | **Left**, a named limit: row R91 and `limits.md` | three cases with a strict mark that names R91 |
| J4-8 | `26350f0e4` | A claim whose end cannot be computed is no claim | re-check 4 `test_a_different_person_takes_a_released_claim` |
| J4-9 | `108150a7e` | **Left**: row R82 | one case with a strict mark that names R82 |
| J4-10 | `2941325b3` | No kind of entry is excused from its number, its author and its time | re-check 4 `test_decision_whose_event_is_missing` |
| J4-W | `4e6d60038` | An inspection that does not open keeps no list from anybody | `test_an_inspection_that_does_not_open_keeps_no_list_from_anybody`; re-check 4 `test_queue_when_the_directory_is_closed` |
| J4-A | `f0091274f` | A decided line record keeps what it can be decided on; its pass waits (row R88) | named in its part below |
| R85 | `f0091274f` | **Required at the merge of the branch for the line** | `test_a_line_request_sent_again_is_answered_what_the_ledger_shows`, strict mark |
| The one rule | `b541ddbc9`, `489d0cd61`, `1df7a6ad8`, `7839debc0` | `history_entries`, for an inspected photo and for a line record | the four files `test_history_entries*_2026_12_24.py` |

**R7-5: a person's pass stands only on a record whose supporting values are of the expected kind, and Python and SQL answer the same for each.** The question is asked at two places, in Python for one record (`decision_records.legible`, `field_evidence.complete`) and in SQL for the candidates of a count (`ILLEGIBLE`, `ODD_ASSIGNMENT`). Two tests of `test_unmatched_records_2026_12_23.py` hold them together:

- `test_every_reader_says_the_same_of_each_value_a_pass_rests_on` puts one table of damaged values (missing, null, another type, empty, the blank variants) into the history, the author, the number, the time, the assignment, its key and its settings. For each value, with the check on and off, it asks the Python rule, the query, the ledger, the photo, the filters of the photo list, the search, the count of the day, the trends and the count of the inspection. The answer is 재검 and 0 everywhere.
- `test_the_query_and_the_program_ask_the_same_of_a_record` gives both rules several hundred combinations.

They found two faults that the re-check does not name, repaired in `c85d4c61b`: the search answered 500 for everybody when one record on its page had no history or an assignment that is an empty text; and a person could not decide a photo again whose entry has a blank author or a time that is a number, because the inspection was taken for the older one of the two (503 `records_differ`).

**What every reader of a sample indexes.** `_COUNTED` stays what `summarize` reads of every record. The other readers were looked through for J3-5b. `countable` now also asks for the kind of those values (a known stream, a unit that is a text, and so on), and three places ask it: the count (`assignments`), the search for an earlier photo of the same part (`_matching_bundles`, which read `bundle`, `stream`, `seed` and `percent` of an earlier record, so that one damaged record stopped the next inspection of the same photo; that photo is a unit of its own now), and the writing of a decision (`decision_records.save`, where a person's decision on such a photo ended in an error). `newBundle` is asked with `.get`. `automaticPass` is not touched here: the other branch adds it to `_COUNTED`, and all three places follow it.

**Did an earlier version leave a real person's pass without a history?** Only the development code between `81c440d88` (2026-12-01, 19:35) and `5044365c3` (23:29 the same day), and that code had no decision ledger yet (`dafc9a5cd`, 2026-12-02). A normal installation has 0 such records, so nothing is said of them at the first start.

### A record whose sample assignment cannot be read (J3-12)

**The act that ends it** is the next decision a person gives on the photo; a settlement of the lead is written the same way. The record is written anew from the inspection then. When only the ledger was damaged, the photo stands with its whole assignment again, as a photo of the sample that a person decided. When the inspection has no whole assignment either, the record stands without one: it is no evidence. After that the two-person check of the new decision runs as always (waiting, then agreed), and the inspection can be archived and deleted. Nothing else ends it where the inspection has no whole assignment either (J3-14, below). Where only the ledger is damaged, a start that reads the inspection again for another cause writes the whole assignment back: everything is known again then, and the pass stands on it.

**What did not hold** was the reject: with the check on, a reject with such an assignment read as a second check that cannot be matched, for ever, also after the second person agreed. A person's reject rests on what people said, so `legible` and its query (`ILLEGIBLE`) no longer ask a reject for its assignment.

**Which of the two waits it is.** `decision_records.awaits_second(row, state)` says whether the word of a second person is missing; it is asked of what people said and never of the assignment. `decision_records.sample_unreadable(row)` says that the assignment is the cause. `needs_second_check` is still either of the two. The way that ft-regionalign-1 took in `confirmed_rows` is right: `needs_second_check` stays the question for leaving a record out. The other two, asked together, only say which photo it is and why. The readers here:

| Reader | A pass with such an assignment |
| --- | --- |
| The list of what to confirm | asked for as a photo to decide, with a sentence of its own for this cause; not among the second checks and not in their number |
| The day (`/decision-summary`) | counted as waiting, and named in `unreadable` |
| The log | names the record and says that it is the assignment |
| `secondChecksPending` of the evidence | not counted; the record is no evidence |
| `calibration.confirmed_rows`, `field_learning` | unconfirmed until the new decision (`needs_second_check`). `confirmed_rows` does not name the photo on this branch; the naming is in the branch above |

**`{}`, and an object with neither key nor settings.** `complete` holds for both questions now: `assigned` takes neither of them as an assignment. Every version since the first one that wrote assignments (`bb1ba3cd8`, 2026-12-03) wrote the key and the settings into each, a withdrawn one included, so only damage leaves these forms. An update therefore changes no record that `3b8020416` or an earlier version wrote: the test takes the names that version wrote (whole, withdrawn, and none) for a pass, a reject and a photo nobody decided, and compares verdict and counts before and after two starts.

**What the stricter rule must not show.** A photo drawn to be judged without the answer of the model stays blind when the rest of its assignment is damaged: the search, the reports, the table of an inspection and the heat map ask `field_evidence.audited`, which goes by the word `audit` alone (`test_a_blind_sample_stays_blind_when_the_rest_of_its_assignment_is_damaged`).

**A count that stayed.** Taking the record out of the evidence left the entry of its earlier second check behind: `secondChecksPending` stayed 1 after both people had agreed. `field_reviews.sync` and `decision_records.save` count the sample again now, and the two tests above ask for that number. Only a photo of which something was counted is counted again (`04303fae2`, `test_a_second_word_on_a_photo_that_is_in_no_sample_reads_no_other_record`).

### What ends that re-check, and what does not (J3-14)

`decision_records.save` took a damaged assignment away whenever it wrote a record of a decided photo. A start that wrote the record again for another cause (the record was gone, its history was empty, the ledger was an older one) therefore made the pass stand again, although nobody had looked at the photo. `save` takes nothing away now. A decision that a person gives on a photo whose assignment says nothing carries the mark `sampleUnreadable` in its action, in the inspection. `derive`, which writes the record from the inspection, leaves the assignment out only while the decision that stands carries that mark. So the end a person gave lasts through every later rewriting, and an undo of that decision brings the re-check back (`test_an_undo_of_the_decision_that_ended_the_wait_brings_it_back`). The mark is one of the fields of an action that the ledger and `record_recovery` keep (`ACT_FIELDS`); `/decisions` and the line answer give the history with its actions, so it can be read there (`api-v2.md` says what it means); the notices and the tables take a fixed list of fields, in which it is not.

| Caller of `save` | Who acts |
| --- | --- |
| `run_record` from `inspection.change_decision` (a decision, a settlement) | a person: the mark is written |
| `run_record` from `inspection.review_region` | a person, about one region and not about the photo: no mark |
| `run_record` from the judging of a photo and from the end of an inspection | the program |
| `run_record` from `carried.return_to_review` | the program |
| `carried.store_line`, called for a person's answer to a line record (`decided`) | a person: the act has the mark, and the assignment goes where the record can be decided without it (J4-3) |
| `carried.store_line` for a withdrawal, a settlement of the copies, an adoption; `_queue`, `end_carried_passes`, `without_photo`, `_reline`, `_records` | the program |
| `line_inference` (the answer of the model) | the program |

- An older ledger from before the damage has a whole assignment: the pass stands on it, since everything about it can be read (`test_an_older_ledger_with_the_whole_assignment_of_the_decision_stands`). If a start has to write the record from the damaged inspection later, the photo is a re-check again.
- **A line record** whose pass has a damaged assignment is shown as 재검 in the ledger, the exports and the reports (`record_unmatched`): `pass_stops.reason` asks every record for it, not only `unmatched`, which asks the records of inspections. The answer to a request that the line sends again is not asked for it and says 합격: row R85. The stored word stays 합격, so nobody is asked to decide it: row R81. A person's decision takes the assignment out of the record, which is the only one there is, unless nobody could decide the record without it (J4-3, below); an undo of it leaves no pass, because an undo never brings a pass back on a line record (`test_an_undo_on_a_line_record_whose_assignment_was_damaged_leaves_no_pass`). A line record without a kept photo whose assignment is no object at all cannot be decided, as before this round (404). Left as it is: `line_inference.py` is not touched here.
- **A reject whose assignment is whole in the ledger and damaged in the inspection** loses it at the next writing (row R78). `derive` reads the ledger record beside the inspection and could keep the whole one, but the ledger can be the older of the two, so it is not done here.

### The older ledger written into the same file (J2-5, J3-16)

**What decided it.** The test wrote the older ledger with `path.write_bytes`, which empties the file and writes afterwards. The loops of the notices open every ledger several times a second and do not take the project lock. Whoever opens the file in that gap reads a schema count of 0, takes it for another ledger (`decision_records.attach`), and has the project compared with its inspections again: the reject comes back, the copied part is a re-check, and the strict mark ends as an unexpected pass. When the bytes are back the count is the old one, so nothing in the test showed it. The cause was found by the author of the branch for the line and confirmed there by forcing the order (3 of 3 each way) and by counting the calls: hosted run 51434563422 had 7 in 366 rounds of the steps of the test, 44 in 13,605 plain writes and 0 in 14,315 writes that never empty the file; on the development server there was none. The old form of the test, with every opening of the ledger noted, showed it once by itself in 36 rounds on the hosted machines (run 51436828915, SQLite 3.45.1): the thread `InspectionWebhook` opened the file about 2 ms after the write began, asked for the comparison, and only that round ended in 재검; the other 35 showed the limit. The earlier unexpected passes kept no trace, so for them this is the cause that fits and not one that was seen.

**What the tests say now.** `test_older_ledger_rewritten_in_place` writes the bytes without emptying the file and while nobody has it open, and asserts plainly, twice, that nobody noticed; only its last comparison can be the expected failure. `test_older_ledger_rewritten_in_place_while_the_server_opens_it` empties the file, opens it once as the server does, puts the bytes back, and expects the re-check in the answer and in the folder and the reject of the first photo. It has no mark. `limits.md` (section 3, item 4) and the administrator's page say that the server may not notice; what to do stays: stop the service and start it again.

**A slow copy (row R79), part of the same limit.** An opening that finds the file empty creates the tables in it. When the comparison this asks for ends inside the gap of a slow copy, the project counts as compared, and the rest of the older ledger comes afterwards with the same file number and the same schema count (118 in both): that second exchange is not noticed. A scratch test on the development server ended with the part as a pass 2 of 2 times, although the first inspection holds a reject; when the comparison ended after the bytes were back, the part was a re-check (4 of 4). A start of the service compares it. No code was changed for it here (decided). `test_older_ledger_rewritten_in_place_after_a_comparison_in_the_gap` keeps the case with a strict mark; its order is forced by calls, without a wait and without another thread. Not followed: while the file was half written, an upload was answered with 503.

**The file change counter** (bytes 24 to 27 of the header) would tell the plain case of J2-5 from an ordinary change, but not this one: the last ledger the process saw is then the new one it created itself, whose counter is small, and the older ledger that follows has a higher one, which looks like ordinary growth.

### What cannot be read never takes a reject away

**What `opinions.reading` does with an entry it cannot read.** An object it does not know is an earlier version's action of nobody: an open dispute that never ends, and no opinion. A number raises. A text or an object in the place of the history is walked through as if each of its parts were such an action. An empty history says nothing. So a reject beside such an entry was lost for whoever asked only for opinions. The reading itself is not changed, since `/review` shows with it that something is there; its callers ask `opinions.whole` first where a reject or a pass depends on it.

| Caller that keeps or ends a hold or a pass | With an entry that cannot be read |
| --- | --- |
| `carried.words_of` (what a deleted inspection leaves) | **repaired**: the known reject stands as nobody's, no good counts, and what was kept before stays |
| `carried.deleted_reject` (does a later word end it) | **repaired**: a later record that is not whole ends nothing |
| `decision_records._settled`, `agreed_at` (the two goods behind a settled pass) | asked behind `legible`: the pass is held before |
| `verdicts._defects_that_count` | such an action holds |
| `review_queue.open_differences`, and the opinions in the list | display: the difference stays open |
| `review_claims._settled_outcomes`, `inspection` (the photo's own page, the settlement) | they read the inspection's file and not the ledger; an action there that cannot be read is an open dispute, which holds |
| `calibration`, `field_evidence.summarize` | they do not use opinions; a record that waits or is `unmatched` counts as a second check that is pending: no favorable evidence |

**The cost of a copy that is checked at every start.** Measured on the development server (load about 48) with 1,000 deleted inspections of 500 photos each, 500,000 records of about 2 KB:

| At every start | 25 decided photos in each | all 500 decided |
| --- | --- | --- |
| Reading all their records again and comparing them with the copy | 8 s | 21 s |
| **What is built**: a fingerprint of the copy, written with it, is compared with the copy as it lies there | 0.06 s | 1.4 s |
| For comparison, the pass over the whole ledger that every start makes already (`index_gaps`) | 2.6 s | 8.7 s |

8 to 21 s at each start is too much for a case that only damage makes, so the ledger is read again only for an inspection whose copy is not what was written: a row is gone, a row is another one, or the fingerprint is missing (as after an earlier version). That finds every loss in the copy. It does not find a copy that somebody changed together with its fingerprint.

### What keeps a project or an inspection from being read

**What `unstarted._PASSING` is for.** SQLite says with one kind of error that a file is well and cannot be used now, and that it cannot be used at all. `_PASSING` names the first: these are waited for without a limit, because they end by themselves and nothing is wrong with the record. After this round three words stay in it: `locked`, `busy` and `disk is full`. `unable to open`, `disk i/o`, `readonly` and `read-only` went to a list of their own (`_CLOSED`): one round of the loop. Everything else is damage and counts at once. The status shows since when a file is waited for.

**How a damaged ledger is seen.** Each round of the loop opens the ledger of each project. A ledger that opens and is damaged further inside is read whole (`quick_check`) when anything of the project met damage, at most once a minute. The pass files are then found by the receipts of the inspections. A file for which that is not possible (no receipt, or its folder does not answer) is shown in the status as lying there.

**What each reader does with an inspection that is there and does not open (J3-13).** `store.run_file` answers "not there" for it as well. Section 22 said that what a damaged inspection holds is read from the project's decision records; for this kind of file that is true only since J3-13. The readers of this round that ask `run_file`:

| Reader | What happens now, and why it is right |
| --- | --- |
| `inspection_evidence.history` | asks `unstarted.does_not_open`. With a reason the inspection is named and its photos are read from the ledger; without one it is gone and left out |
| `carried.return_to_review` | raises with a reason, so the return stays queued and is done when the file opens; without one the queue entry goes |
| `carried` (the marks, what an unknown reject is linked to) and `decision_records` (the state a record is written from) | the inspection counts as one that cannot be read: nothing is trusted, a known reject stays, the record is not made weaker |
| `pass_stops` (both places) | the pass is held with `record_unavailable`, and the first of them names the inspection |
| `inspection`, opening one (`file_error`) | 503 for this inspection alone |
| `inspection.resume_inspections` | it does not resume; the loop resumes it when it opens |
| `inspection`, the lists; `home_summary` | it is left out of the list and of the counts of `지금 할 일` (the sums of the day and the trends still count its machine passes: see J4-W below), and `stoppedProjects` and the operation status name it from the round of the loop that finds it |
| `second_check_raise`, `live_copies` | its copies go by the list in the ledger, whose passes are held: the files leave the pass folder and come back when it opens. Where a copy is moved, a file that is there and does not open raises until the loop has waited for it (`live_copies._damaged`). When the ledger cannot be read either, nobody knows its files, and the message of the project sends a person to the folder |
| `operations_status`, the watched folders; `carried.unlinked_rejects` | the inspection is left out of the watched folders, and a reject in it is shown as one that cannot be opened now; the status names the inspection |

That the loop finds such a file by itself, without a request, is shown by `test_an_inspection_file_that_does_not_open_is_waited_for_one_round`.

**A summary that cannot be read (J3-15).** "Restore a backup" over sound records loses what people decided, so it is said only of a project whose start raised, whose settings cannot be read or whose records are damaged (`unstarted.why`). Every other error while one project is summarized, a fault of the program included, leaves that project out of this one answer with its own sentence, and the log keeps the cause. One place is not so yet: a fault of the program inside `inspection.status` (a `TypeError` or `KeyError`) is still taken for an unreadable file of that inspection, and the notice asks for its restore (`home_summary.py`, row R82). `CHECK_RUNNING` is raised as before. While a page is read, `paging.py` binds the project of each turn, so that a later turn of a generator cannot name another project; that is a safeguard and has no test of its own.

**What a comparison raises after the start stopped waiting for it** (`carried.start_check`) is written to the log where it is left; before, it was kept in the thread and nobody read it.

**The limit of this one case.** The address of the receivers and what they were told are tables of that very ledger. While it cannot be read, **no correction can be sent**, and the passes told before stay with the receivers. The operation status of the project says so, and since when, and that a person has to tell the line; the manual says the same (administrator, "백업과 다른 경로·서버로 복구", and `limits.md`, section 3, item 6). A second store was ruled out for the first candidate.

**When the ledger is back,** the corrections leave before the project gives any new pass. The start waits for them for at most 60 s (`CORRECTION_SECONDS`), so that a receiver that does not answer does not hold the project: after that the project starts, and the corrections are tried again like every notice.

**A comparison that fails.** From the first time on `/home` leaves the project out and names it; the next try is 5 s later. At the second time in a row the project counts as not started: its files leave and its receivers are told. While a comparison is under way `/home` answers 503 with the progress, as before.

### What the ledger does not take as a decision takes no reject away (J4-1, with J4-2, J4-10 and J4-11 of the review)

A person rejects a picture, its inspection is deleted, and the same person passes the picture in a later inspection. That good ended the deleted reject also when the later record itself was a re-check, because the number of its entry was damaged: `opinions.whole` did not ask for the number, and nobody asked whether the ledger lets the record stand.

**The rule, in one place.** Every entry that a verdict rests on is taken by one function or by none: `history_entries.accepted` for an inspected photo, `history_entries.of_line` for a record of a production line. It is a closed list of what the versions of this program write, not a list of what is refused:

- a kind from the list, and an act that goes with it;
- a number that is a whole number of JSON and is **the place of the entry**. The product cannot write a number above the length of the history, nor one that is not the place: every version since the first (2026-12-01) numbers from 1 without a gap. That is proven by a test and not by reading: `test_no_path_that_writes_a_history_leaves_a_gap_in_its_numbers` goes through a decision, an undo, an opinion, a disagreement, a settlement, a carried copy that the server takes back, the recovery of a damaged record, an inspection older than its ledger (with odd entries in it), two histories that went on apart and a history cut short; `test_no_path_of_a_line_record_leaves_a_gap_in_its_numbers` does the same for a line record. Every path holds it, so no form is accepted by name;
- an author who is not blank and a time that parses, with its offset. Both can be null, and nothing else, in an entry that no good rests on: a start writes that where nobody could read who or when (`record_recovery`). A person's pass on a line record needs both as well, and so does the agreement with it (`verdicts.line`);
- what was decided, what stood before, and the fields that only some entries have: absent, or what the program writes there.

A settlement that somebody's defect opinion held at first is stored with no decision after it. It is signed all the same, since its act says what it was: it stands once that opinion no longer counts.

Forms of earlier versions that are taken by name: an entry without `act` (before 2026-12-19); an undo that is a disagreement, on a line record and on a photo (2026-12-19 to 2026-12-22, J5-9); and on a line record the reject of a recovery with its `event` (2026-12-23, J5-1).

`decision_records.legible` asks for the ledger's own verdict, `opinions.whole` for whoever lets a reject go for a word, `opinions` before it reads an entry as an action, and the queries ask the same function, registered in SQLite as `history_unread`, so SQL has no twin that could say something else. An entry that is not taken says nothing for passing: where it is a reject it stays one, otherwise it is a dispute. The other half of what a pass rests on, the sample assignment, has one rule as well: `field_evidence.complete`, with its query `ODD_ASSIGNMENT`; `countable` is the same rule.

| Point of the review | What it was | What holds now |
| --- | --- | --- |
| J4-2 | the query did not know the mark `unreadable`, so the count of the day and the totals had a pass that every other page showed as a re-check | such a mark is no kind of the list. **The product never stores it**: only what is shown has it (`shown_history`, `notice_body`) |
| J4-3 | of an inspection whose file does not open, the ledger's 합격 held no picture and no name, also where that pass itself was held | such a record holds its picture and its name like every re-check: it is skipped only where the ledger lets it stand (`decision_records.pass_held`). The stops of a whole project are not asked there, because the new photo is judged under the same stop |
| J4-4 | an assignment that lacked what every version writes was evidence and gave a pass | it is neither. The names of the streams that a version wrote are `audit`, `held` and `unsampled` (since 2026-12-03) and `rejected` (since 2026-12-12); all four are in `_STREAMS`, so none had to be kept readable |
| J4-5 | a blank name of a model was one | it names none |
| J4-6 | a blank author, or a time that is none, was a signature | the one reader refuses both |
| J4-8 | a claim whose end cannot be computed stopped the list of what to confirm | it is no claim, and another person can take the item |
| J4-10 | an entry without its kind was not asked for its number | the kind is needed |
| J4-11 | the second good behind a settled pass had no number and was counted | it is not counted |

**A record of a production line.** It is derived again whenever it is shown or answered (`verdicts.line`), and an entry that the reader does not take is there what an entry nobody could read was before: the record waits until a person decides it again. Two things differ from an inspected photo, both on purpose:

- A line record has no inspection it could be written again from, so the odd entry stays. **Changed in section 24:** a decision that came after it does not end the wait any more. The entry could have been a reject, so it is a word of nobody against passing, and only a settlement with two people's good behind it makes the record a pass.
- The counts of the day read the stored verdict of a line record. Every start derives it again, and a live record that is damaged is counted as it was until then; the list, the exports and the answer to the line hold it at once.

A request that is sent again for a line record whose last entry has a time that is no text is answered with an error and not with a verdict (`changedAt` of the answer has to be a text). No pass leaves, and `line_inference.py` is not touched here: for the branch for the line.

**What the query costs** on 100,000 records in memory, in seconds (reading the body once: 0.5 to 0.6):

| Records | Before | Now |
| --- | --- | --- |
| nobody said anything | 1.10 | 1.35 |
| one decision each | 3.05 | 2.19 |
| three entries each | 3.32 | 3.20 |

**The generated test, as it was at `35a2aed79`** (what it is now: the fifth cross-check, below). `test_history_entries_2026_12_24.py` with its parts `_b_` and `_c_` (one test in three files, so that they run side by side) takes every key of every entry in four stories (a settled pass, a reject its author changed, a repeat that the server took back, a decision that ends the reject of a deleted inspection) and every key that a version wrote into an assignment. Each gets thirteen values in turn: absent, null, an empty text, a blank, 0, -1, 1.0, true, "1", an empty list, an empty object, 2 to the 80th, and a text that is no time; with the two-person check on and off. For each case every page that says the verdict, and the reader in Python and in SQL, have to say the same, and 합격 only where the reader takes the record. A value that is taken on purpose stands in the test by name with its reason. `test_history_entries_line_2026_12_24.py` does it for a line record, with the list and what a request that is sent again is answered by (`carried.derive_line`).

**`opinions.whole` asks the same reader.** Its two callers are those that let a reject go for a word: `carried.deleted_reject` (does a later word end a deleted reject) and `carried.words_of` (what a deleted inspection leaves). Both ask `unsupported` beside it: `whole` says whether the words can be read, which a reject needs too; `unsupported` says whether a good may count.

**Every reader that lets a reject go for a later word.** The question for each: can a record that the ledger holds as 재검 for its history still end somebody's reject there?

| Reader | Before | Now |
| --- | --- | --- |
| `carried.deleted_reject`, a reject of a deleted inspection | yes: J4-1 | no: `whole` and `unsupported` |
| `carried.words_of`, the good of an inspection that is deleted too | yes: it was kept, and ended the reject afterwards | no: such a good is not kept. A reject of the same history that only this good took back is kept under its author's name, who can end it with a good that can be read |
| `carried._standing`, the opinions on the same picture in live inspections | no: a reject in one live inspection is ended by no word in another. Inside one inspection the word comes from the file of the inspection, where the number is the key of the row, and not from the ledger. So where a person rejects a photo and passes it again in one inspection, and only the ledger's copy of the good is damaged, that photo is a re-check and another inspection of the same picture stays a pass: the file still says who took the reject back. When that inspection is deleted, only the ledger is left, and the reject stands again (next test list) | the same |
| `carried._standing`, a reject that holds other pictures of the same file name until somebody decides exactly this picture | yes: the decision of a held record on this picture ended it | no: `_counts` asks `unsupported` of the record |
| `carried.standing`, the first check of a new photo, of a line answer and of an undo | through the two above | the same as those |
| The settlement: `decision_records._settled`, `agreed_at` | yes: J4-11 | no: `legible` is asked before, now of every entry |
| `pass_stops`, `rejected_elsewhere` | through `carried.standing` | the same. It gives no settings for a person's own pass (`state=None`), so that a pass that only waits for its second person says nothing against the part; `deleted_reject` gets the settings all the same (`catalogue`) |
| The copy folders: `live_copies.verdict_now` and the files taken back | through `pass_stops` | the same; the file of a pass that is held now leaves the pass folder in the next round, like every one that something outside its record ends |
| The line answer: `line_inference.contradicted`, `record_line` | through `carried.standing` | the same |
| The words of a line record: `carried.keep_line_word`, `verdicts.line` | no: a reject on a line record is ended only by an act on that same record, and `verdicts.line` derives both. No later line answer ends a deleted reject | the same |
| `verdicts._defects_that_count`, the answer of two others to a defect opinion | no: it reads the file of the inspection | the same |

Tests: `test_deleted_reject_2026_12_23.py`, from `test_a_good_without_its_number_ends_no_reject_also_below_a_later_decision` on (five kinds of damage in a middle entry, a good whose own inspection is deleted, a later reject without its number, a reject and the good in one inspection, the file name).

**What it costs people.** One entry that no version wrote, anywhere in a history, holds the pass until a person decides the photo again, also when it says nothing against the part. A start leaves such a record in the ledger as it is when the inspection says the same word with as many entries; the decision of a person writes it again.

### The fifth cross-check (J5-1 to J5-9)

The rulings are of 2026-12-24; the reviewer's report and tests are in `1dee2b33e`, as written.

| Point | What holds now | Test |
| --- | --- | --- |
| J5-1, the reject that a start writes into a damaged line record was read as an entry nobody can read, so the pass of one person ended it | `record_recovery.line_record` writes the reject in the form of a line entry: no `event`. The form that a start has written since 17fa023ab (2026-12-23) is taken by name (`history_entries._recovered`: the first entry, `event` `decision`, nobody's, a reject). It is a reject of nobody: the pass of one or more people over it is a different opinion, the picture stays held for every other part, and a manager's settlement ends it. Every start derives the records with that entry again (`carried.LINE_RECOVERED`), so a pass that an earlier head gave over one is a re-check from then on | `test_line_reject_written_by_recovery` (mark removed); `test_a_reject_that_a_start_wrote_is_a_reject_of_nobody_in_both_forms`, which asks after a plain start and after a comparison that derives every line record again; `test_a_pass_an_earlier_head_gave_over_such_a_reject_waits_from_the_next_start_on` |
| J5-2, the row of a later record is gone from the ledger | row R105 below | the two marks stay and name the row |
| J5-3, a stored row with `lastEntryOnly` | row R106 below | the mark stays and names the row |
| J5-4, keys of an assignment that only some versions write were not asked for their kind | `field_evidence.complete` and `ODD_ASSIGNMENT` ask each key that `summarize` and the recount read, or that the program shows: absent, or of the kind the program writes. An assignment that fails is none | `test_assignment_recount_on_a_change_of_settings` (mark removed); the assignment cases of the generated test, with `config.dense`, `config.driftHeld` and `config.goodOnly` |
| J5-5, J5-6, J5-7, the generated lists were shorter than what the product writes | Added: ten keys of the assignment and three of its settings, the line keys `visibleMs` and `restored`, the line kinds disagree and settle, the entries of the recovery, the older undo. `listed()` collects the keys and kinds that the writing paths of the numbering tests really leave in the ledger, and fails for one the generated lists do not have; the other way round, what is listed and not written by those paths is named with its reason. The assignment cases ask the sample recount as well, and so does every other case on a photo | `test_no_path_that_writes_a_history_leaves_a_gap_in_its_numbers`, `test_no_path_of_a_line_record_leaves_a_gap_in_its_numbers`, `test_the_list_of_the_assignment_holds_what_is_written` |
| J5-8, with the check off a good whose record nobody can read counted as a confirmed good | What the one reader does not take gives no favourable evidence; a reject still counts. The counts get the reader's own answer for the whole row: `history_entries.supports_good` in Python, and the same function registered for SQL (`good_unsupported`). There is no twin. The table below has every place | `test_what_a_recount_takes_for_a_confirmed_good` (mark removed); every case of the generated test |
| J5-9, an undo of another person's decision under its older name | `history_entries._undo_of_another` takes it by name: `event` `undo`, `act.kind` `disagree`, `via` `undo`, nothing standing after it, and the disputed decision in both places. It is read as a different opinion and takes nothing back | `test_photo_undo_as_a_disagreement_before_the_name_changed` (mark removed); the story `undone by another` for a photo and for a line record; `test_an_undo_of_another_person_in_its_old_form_takes_nothing_back` |

**What the writers wrote (J5-9).** `inspection.py` is the same on the three heads of 2026-12-20 to 2026-12-22 that still wrote this form. `via` was always written. The target was the number of the action, with one exception: where the disputed decision was a repeated one, which is no action of that photo, the target was empty, and the ledger leaves an empty value out. So an entry without a target is taken too, but only when it is not the first of its history. A line record had `event` `undo` with the same act; that form was taken already.

**A return without its reason.** It could be stored: between ed5946357 and c227d0cf3 (2026-12-22) the ledger did not keep the reason of a return, while the inspection always did. Such a photo is a re-check now, also where a person has passed it since, and a start leaves it so: a row with as many entries and the same word as its inspection is not written again. The next decision of a person writes the row from the inspection, with the reason, and the pass stands. It is not taken by name, on purpose: a return ends a repeated reject only when its reason says so, and a missing reason read as that would release a reject. Careful side, and only a ledger that ran one of the heads of those hours can have it. `test_a_return_of_the_afternoon_that_did_not_keep_its_reason` shows all three steps.

**What a recovery writes, and how each is read.**

| Entry | Where | Read as |
| --- | --- | --- |
| a reject without a person (`decision`, `decide`, NG) | a photo that the index holds as rejected and neither file says by whom | a reject of nobody: a pass over it waits for a settlement |
| the same without `event`, and in the older form with `event` `decision` | a line record | the same |
| a return by the server with the reason that the record fell behind (`undo`, `return`) | a photo whose inspection does not hold the last word, a good | the good is taken back; the photo waits |
| an entry nobody could read (`undo`, `legacy`) | an inspection that is older than the ledger | a wait that the next decision ends |
| the entries of the ledger that can be believed, as they were | the same | as they were |

Each is a story of its own in the generated tests (`recovered`, `behind`, `beyond`; for the line `recovered` and `recovered before`), and a path of the numbering tests, which ask the one reader for every entry.

**Sentences of this report that claimed more than the code does, corrected here.** The table of J4-W, third row: the trends and the day do **not** show a machine pass of a closed inspection as 재검, they count it as 합격; the row has the ledger and the search only, and a second row says so. The same table, first row: the numbers without that inspection are those of the list. The table of J3-13, the row of the lists and `home_summary`: the counts are those of `지금 할 일`. Section 22, "While the server runs": 재검 is what lists, photos and files say; a sum and a filter go by the stored word.

**Where a person's good is counted or sent (point 2 of the ruling).** The question for each: can a record that the ledger holds as a re-check because of its history count there as a confirmed good?

| Place | Before | Now |
| --- | --- | --- |
| `field_evidence._assignments`, `summarize` (the counts of a rule, `confirmedGood`) | yes, with the check off | no: the photo waits there like one nobody has looked at. This also makes the sentence about `summarize` above true for both settings |
| the stored count of a rule (`mes.field_summary`) | yes, until the next change of the rule | made again at each start for every rule that holds such a good (`recount_unsupported`) |
| `field_evidence.stop_notice` and `_deleted_review`, the audit photos that wait too long | the photo was not named as waiting | it is named |
| `field_evidence.confirmed`, `pending_run_review` | no for a photo: `needs_second_check` keeps the inspection back in both settings | no; a sampled reject that somebody called good waits as well |
| `field_evidence.refresh`, the notice of a miss | asks for a reject only | unchanged |
| `field_evidence.prior_field_inputs`, whether the unit of a photo was seen before | such a good marks the unit as used | unchanged: the careful side, a used unit gives no new evidence |
| `field_reviews._rebuild`, `_check` | with the check on it waits; with the check off there is no row, and the count above took it | the count above does not take it |
| `calibration.confirmed_rows` | no for a photo; **yes for a line record** | no for both |
| `calibration._reject_counts`, sampled rejects that turned out good | it counted as a reject that was wrong, which stops the automatic reject earlier | it waits, and is counted among the provisional ones |
| `calibration._conflict_details` | shows, counts nothing | unchanged |
| `field_learning`, photos that leave for training and for the frozen evaluation set | a new one no (`_unsettled`); a photo frozen earlier yes, with the check off | no in both settings (`_unsettled_truth`) |
| `drift.day_rows` | no (`pass_held`) | unchanged |
| the review list, for a line record that is stored as a pass | the record was a re-check on every page and nobody was asked for it | it is in the list. Until the next start derives it again, an OK of anybody gets 409 (`line_action`: the record is stored as that word already), and so does an undo. What ends the wait is a reject followed by an OK, or the next start, after which an OK is enough (row R81, for the branch for the line; `test_what_ends_the_wait_of_a_good_whose_history_cannot_be_read`) |

**What this does to the count of a rule.** The catches of a rule count in the order in which the photos came, up to the first one that waits for a person. That rule is older than this round; new is that a good which its own record does not support waits too. So where such a good stands near the beginning, nearly all catches behind it stop counting, and the automatic pass that rested on them closes: 0 instead of 94 in `test_upgrade_recounts_stored_evidence_and_closes_a_gate_that_no_longer_holds`, whose three goods had no history.

- **What an administrator is told.** At the first start after an update from the released version, which has no such recount yet: the notice of the operation overview that stored results were counted again and how many automatic passes were closed (`fieldEvidenceRecount`). At every start: the card of the pass criterion names the photo that is waited for (`waitingForReview`), and the photo is a re-check in the lists. **Limit:** a later start that closes one for this reason (`recount_unsupported`) gives no notice of its own; the card and the lists say it.
- **How it comes back.** One decision of a person on that photo. The catches behind it count again at once, up to the next photo that waits: `test_a_good_without_a_history_stops_the_count_at_its_photo_until_somebody_decides_it_again`.

One held reject still counts, in `confirmed_rows` towards the automatic reject: that is row R77.

**Found by the longer lists and repaired.** On a line record a settlement as good stands when two people outweigh the reject. The other person's good was counted there also when its entry did not say when it was given; for a photo it never was. `verdicts._signed` asks every good behind a settlement for its author and its time now.

**The generated tests as they are now.** Four files for a photo (`test_history_entries_2026_12_24.py` with its parts `_b_`, `_c_` and `_d_`), nine stories, 36 cases, which all walk through every key and every value, and one file for the line with nine stories. Two more values, `false` and a time that looks right and has no offset, so fifteen. What the pages have to say, the sums of the inspection, of the day, of the trends and of the search of the project among them, stands there by hand (`ALONE`, `PAGES`, `BESIDE`) and is no longer taken from the pages themselves. That showed one more sum of the known kind (**row S154**): where the pass of one inspection rests on the good of another whose record nobody can read (`another record`), the photo is 재검 in the list, the file and the ledger, and the sum of its inspection, the sums of the day and of the trends and the search still count it as a pass, by its stored word. The two cases of that story walk to the end and ask the ledger and the inspection. The sums and the search have two cases of their own, with the numbers of a correct product and a strict mark that names the row (`test_the_sums_say_what_the_list_says_of_a_pass_that_rests_on_another_record`). No pass leaves by it. The numbering tests ask the one reader for every record, a line record too (`of_line`); the skip for `source == "api"` is gone. The line cases ask the review list for every key of every entry, once with a value that is refused and once with one that is taken. For a line story that ends with a settlement, the history before the settlement is asked as well: no value of any key makes a pass of it.

### A decided line record that nobody could change (J4-A)

With J3-14 a person's decision took a damaged sample assignment out of the line record. For a record whose photo was not kept, the assignment was the only thing that said that people may decide it (`line_inference.confirmation_basis`): after the first decision every further one, the undo and the settlement got 404. `store_line` takes the assignment out only when the record keeps a basis without it now, and asks `confirmation_basis` for that. Otherwise the damaged assignment stays, the act carries its mark all the same, a reject counts, and **a pass on such a record stays a re-check until row R88 is done**. `test_an_undo_on_a_line_record_whose_assignment_was_damaged_leaves_no_pass`, `test_a_pass_on_a_line_record_whose_assignment_was_damaged_can_be_contradicted_and_settled`, `test_a_damaged_assignment_of_a_line_record_goes_with_a_persons_decision_only`.

### A line request that is sent again (row R85)

`line_inference.current_answer` does not ask `pass_stops`. So the line can be told 합격 while the ledger, the exports and the reports say 재검.

| What holds the pass | On a request that is sent again |
| --- | --- |
| A person's word on the same picture, in an inspection, a deleted one included, or on another line answer | asked by `current_answer`: 재검 |
| Another operating model, or the same one designated again; the good label; the pass criterion; the change watch; the stored evaluation and the inspection region | asked by the route: 409, and the line sends the photo under a new key |
| A pass that repeated another record's | the route answers 409 when the repeated decision no longer stands; the start of this version ends every such pass |
| A damaged sample assignment (`record_unmatched`) | **only `pass_stops` knows it: 합격** |
| A reject of which nobody can say the photo (`unlinked_reject`) | **only `pass_stops` knows it: 합격** |

The same holds **before the first answer**, because it goes through `current_answer` too: `record_line` asks the reasons of the first three rows in the transaction that stores the record, and nobody asks for the unlinked reject. A damaged assignment cannot be met there, the program has just written it. `test_a_line_request_sent_again_is_answered_what_the_ledger_shows` has both cases of the table with a strict mark for R85.

### An inspection that does not open keeps no list from anybody (J4-W)

`Path.is_file` raises for a file in a folder nobody may enter. The list of what to confirm asked it of each photo, so one closed folder answered 500 for the whole project. With no right to the file of the inspection, it answered 503. `store.file_there` answers without raising (`run_file` is the same question about the inspection's own file), and `os.path.islink` does for links.

**What the list does now.** An inspection whose file is there and cannot be read is named (`unstarted.inspection_unreadable`), its photos are left out of the list and of its numbers, and the list goes on with every other one.

| Page, while the file or the folder of one inspection is closed | Manager, administrator | Inspector | Viewer |
| --- | --- | --- | --- |
| The list of what to confirm and its summary, `오늘` | every item of the other inspections, the line and the photos; none of this one, and the numbers of this list are without it | the same, for what they may take | as before: what the role may read |
| `오늘`, the notice; the operation status | the project is named with the reason `inspections_unreadable`, from the round of the loop that finds it; the status has the number of the inspection | the same | the same |
| The ledger, the search | its records, every pass among them as 재검. The filter of the search goes by the stored word: a machine pass of this inspection is found under `합격`, and its row says 재검 | the same | the same |
| The trends (`/operation-trends`) and the day (`/decision-summary`, the card `오늘 검사`) | **they still count a machine pass of this inspection as 합격**, by its stored word, so these sums are larger than the passes the ledger shows. The notice on the same page names the inspection. That stays so until point (d) of the locks series, which is about every sum that counts a held pass by its stored word (row S154) | the same | the same |
| Opening the inspection, its photos and its report | 503 with the sentence to the administrator | the same | the same |

A photo that waits there is therefore in no list until the file opens. The notice is what says so.

**Every place of `backend/api/v2/` that asks for a file or a folder under the folder of an inspection.** The three states: a closed folder, no right to the file, a folder in the place of the file.

| Place | Before | Now, in all three states |
| --- | --- | --- |
| `review_queue`, the photo, the file of the inspection and the scores of earlier versions | 500; 503; the photos listed without a name for their inspection | named, left out |
| `lifecycle.references`, the inspections that keep a model from being deleted | 500; 503; left out, so the model could be deleted | named, and it keeps every model: nobody can say which one it used |
| `lifecycle.file_bytes`, the used space | 500; counted; counted | what may not be entered is not counted |
| `calibration`, the link from a confirmed photo to its inspection | 500; a link; no link | no link in the first and third state; a link in the second, which answers 503 when it is opened |
| `inspection.protect_deletion`, no project is deleted while an inspection runs | 500; asked; not asked, so a running one was missed | asked |
| `live_copies.to_move`, how many files a change of the check would move | left out; 503; left out | "cannot be told" (`passFolder` is empty), as for an output folder that does not answer |
| `decision_records.derive`, the photo of the inspection that is being written | not reached: its own file is open | `file_there` |
| `carried`, `decision_records`, `home_summary`, `inspection`, `inspection_evidence`, `live_copies`, `operations_status`, `pass_stops`, `second_check_raise`, through `run_file` | did not raise | the same (table above) |
| `project_removal._runs`, the review before a project is deleted | 422 `removal_unavailable` for a closed folder and for a folder in the place of the file; counted without the right to the file | the same: a project whose inspections cannot be counted is not deleted |
| `record_recovery.picture_of`, `lifecycle.remove_tree`, `unstarted`, `pass_stops.picture` | catch the error themselves | the same |
| `photo_tiles`, `explanations`, `inspection` (the export and the table of one inspection), `inspection_counts` | reached only for an inspection that was opened: 503 | the same |

Outside `backend/api/v2/`, `team_upgrade_precheck.py` and `compare_readings.py` ask `is_file` themselves and stop at a closed folder. They are commands of an administrator and are not changed (row R38 has the first).

`test_an_inspection_that_does_not_open_keeps_no_list_from_anybody` walks every address of a project that needs nothing but the project, with the queue in each of its kinds, the first page, the project list, another inspection and a model, as administrator, manager, inspector and viewer, in the three states: each answers what it answered before.

### Left, and where

| What | Where |
| --- | --- |
| Evidence that lacks only `sourceRun`; `inspection.resume_after` joins the comparisons without a limit | rows R43 and R44, after the merges |
| `team_upgrade_precheck.py` reads the ledger by itself | row R38, with the deployment branch |
| A start that neither ends nor fails has no limit of time | row R45 |
| J3-9, `/home` between two pages | the small branch after the merge, with R39 to R42; its test keeps the strict mark with that reason |
| A live inspection whose project settings cannot be read stops, says so, and waits until a person continues it, also when the settings are back | as before this round; its pages and the operation status show it |
| J2-5, an older ledger written into the same file while nobody reads it, and R79, the slow copy above | `limits.md`, section 3, item 4; their two tests keep the strict mark |
| R77, a reject whose assignment cannot be read counts in `confirmed_rows` towards the automatic reject. A record decided with the mark has no assignment at all, so skipping those that are not `complete` does not catch it: skip those whose standing act has `sampleUnreadable` as well. `calibration._reject_counts` reads the fields by SQL and does not ask either whether the assignment is whole | after the merges |
| R78, above | after the merges |
| R81, a line pass with a damaged assignment is held and nobody is asked: the queue takes line records by the stored word 재검 (`review_queue.py`), and this one is stored as 합격; the person who passed it gets 409 for the same answer (`line_inference.line_action`); an undo and then a pass ends it. Careful side, only after damage in the ledger. Closes it: ask for it in the queue, and allow the same answer when `sample_unreadable(item)` | the small branch after the merge |
| R85, a line request that is sent again, and the first answer, are not held for what `pass_stops` alone knows (table above). Closes it: `current_answer` asks `pass_stops.Stops(...).reason` for a pass and answers 재검 with the reason | **required** at the merge of this branch into the one for the line; the strict mark of the test goes with it |
| R88, a person's pass on a line record without a kept photo whose assignment is damaged stays a re-check. Closes it: `confirmation_basis` and `BASIS_SQL` accept a record that a person has decided, and `store_line` takes the assignment out there too | beside R81: the small branch after the merge of the branch for the line |
| R82 (J4-9), a fault of the program inside `inspection.status` still asks for a restore of one inspection. Closes it: mark the inspection only when the file itself fails (`damage(exc)`, or its reading does), otherwise the new reason | the first item of the small branch after the merge |
| R91 (J4-7), another program writes into the ledger while the server runs, and a reject that is lost that way is not missed until the next start. Closes it: the server notices such a write (for example by `PRAGMA data_version`) and compares before the next pass leaves. `limits.md`, section 3, item 4 | the small branch after the merge; the three cases keep the strict mark, which names the row |
| R105 (J5-2), the row of a later record is gone from the ledger while the index of the pictures still has it (`carried.standing`, the comparison by name): the pass of that later record ends the reject of a photo with the same name, though nobody can ask any more what the pass rested on. Only after damage in the ledger; the next comparison writes the row again from its inspection. Closes it: tell "there is no row" from "the row is a reject", and leave a later pass whose row is not found out of the comparison by name | the small branch after the merge; its two cases keep the strict mark, which names the row |
| R106 (J5-3), a stored row that carries the key `lastEntryOnly`, which no version writes, is read by its last entry alone in Python and as a whole in SQL (`history_entries.whole`, `decision_records`). Closes it: the mark is an argument of the one call that reads a last entry alone, and never a key of a row | the small branch after the merge; its case keeps the strict mark, which names the row |
| S154, a sum and the search count a pass that the list holds because it rests on the good of another inspection whose record nobody can read. Closes it: the sums ask what the lists ask (point (d)) | batch I; the two cases of `test_the_sums_say_what_the_list_says_of_a_pass_that_rests_on_another_record` (`test_history_entries_c_2026_12_24.py`) keep a strict mark, which names the row |
| R83, an older settlement over a damaged assignment: when the author of the defect opinion says good later, the settlement stands and has no mark, so the photo waits for one more decision. Careful side, very rare | the small branch after the merge |
| R84, `carried.store_line` has `decided=True` as its default, so a program caller that says nothing would end the wait of a damaged assignment. On this branch every such caller says `decided=False`; the three calls in `line_answers.py` of the branch for the line get it at its merge. After that the default becomes `decided=False`, the two calls of a person say `decided=True`, and one test asks that a caller who says nothing keeps the wait | the small branch after the merge |
| `calibration.confirmed_rows` on the branch for regions: `needs_second_check` stays the question for leaving a record out. `awaits_second` alone would let a damaged pass in as confirmed; it only names the photo, with `sample_unreadable` beside it | that branch's merge |
| A byte that turns a value into another valid one | as in section 22 |

### Expectations changed in this round, to accept or refuse

| Test | What changed | Why |
| --- | --- | --- |
| `test_crosscheck_join_recheck_5_2026_12_24.py` | the marks of J5-1 and J5-4 to J5-9 removed; the marks of J5-2 and J5-3 name rows R105 and R106. **One set-up changed**, in `test_line_kinds_the_generated_cases_reach`: it built the entries of each story with `line_action`, which writes no settlement and no recovery. The stories name their entries themselves now, and the generated test compares each history with them. No assertion changed | J5-7 |
| `test_field_evidence.py` (`inspect`, `confirm`), `test_day_one_calibration.py`, `test_day_one_routing.py`, `test_alert_mail.py`, `test_polish_safety.py` | preparation: a decision is written by one helper (`say`) with a whole entry, and a photo has a number. Four expected values follow that number instead of a name | J5-8: a good without a whole entry is no evidence |
| `test_day_one_calibration.py`, `test_ambiguous_duplicate_cannot_release_calibration[None]` | **expectation**: the confirmation without a time is the reject now, and the good has one. A good without a time is no confirmation, so that photo is counted as a conflict and not shown among the examples | J5-8 |
| `test_day_one_calibration.py`, `_reviewed_photo(source="api")` | preparation: a line record gets the entries of a line record | asked for with J5-8 |
| `test_crosscheck_join_recheck_4_2026_12_24.py`, `test_white_space_and_revision` | 2 to the 80th as the number of an entry is held with the check on and off; it was expected to be read with the check off. Its marks are gone where the case passes; the marks of J4-7 and J4-9 stay and name their rows | allowed beforehand: no version can write a number that is not the place of its entry |
| `test_acceptance_disk_faults.py`, `test_a_sqlite_io_error_on_a_full_volume_is_refused_with_the_free_space_message` | its last step expected that the error is raised while the volume has room; it expects 503 `record_file_unreadable` now | below |
| `test_waiting_pass_outputs_2026_12_22.py`, `test_webhook_retry_after_reject` | preparation: the two decisions of a person have the history every version writes; no assertion changed | below |
| `test_unmatched_records_2026_12_23.py` | preparation: the entries it writes are whole | the one reader |
| `test_settled_agreement_2026_12_23.py`, `test_one_record_that_cannot_be_interpreted_stops_nothing_else` | two cases, stricter: a settlement whose entry has no number was a pass with two people behind it, and one whose act says nothing waited for its second person; both are a re-check now, like the other damaged entries | J4-1 and J4-11 |
| `test_verdict_enumeration.py`, `test_decision_summary.py`, `test_opinions_2026_12_22.py`, `test_field_evidence.py`, `test_notice_follow_2026_12_23.py` (the assignment and the number of the photo), `test_review_verdict_fixes_2026_12_18.py`, and four preparations of browser journeys (`reentry`, `reject_stop`, `open_gate`, `calibration`) | preparation: times that parse in place of `t1` and `old1`, and entries with all that every version writes; no assertion changed | the one reader |
| `test_day_one_calibration.py`, `_reviewed_photo` | preparation: the third entry has the two before it | the number is the place |
| `test_v2_operation_trends.py`, `test_crosscheck_mutation_2026_12_17.py`, `test_alert_mail.py`, `test_hold_reasons_across_paths.py`, `test_crosscheck_drift_2026_12_20.py`, `test_drift_watch.py` | preparation: the assignments and the entries they write by hand have all that every version writes (`whole_records.drawn`); no assertion changed | J4-4 and the one reader |
| `test_one_project_stops_no_start_2026_12_23.py`, `Plant.folder` | the helper looks once more when a file is in none of the two folders | below |
| `test_notice_follow_2026_12_23.py`, `caught_by_one_person` | preparation: the assignment it writes has its `key` | every version writes one; without it the pass is held now (J3-5) |
| `test_copy_folders_follow_2026_12_23.py`, `test_a_file_an_earlier_version_left_in_another_folder_stays_until_somebody_decides` | a fourth receipt is added; the three are unchanged | J3-8 |
| `test_unmatched_records_2026_12_23.py`, `ODD` | six more forms; the expectations are unchanged | R7-5 |
| `test_round6_cut_2026_12_23.py`, `test_start_compares_ledger_and_index_in_one_pass_at_100000_person_decisions` | preparation: its 100,000 records have the history that every version writes | a start reads an inspection again when the ledger holds no history of its decision (J3-11) |
| `test_api_v2_report_cover.py`, `test_inspection_report_first_page_counts_corrections` | preparation: its two decided photos have the history that every version writes | a person's pass without one is a re-check (J3-11) |
| `test_crosscheck_mutation_2026_12_17.py`, `test_a_folder_pass_whose_score_cannot_count_as_field_evidence_is_held_under_a_field_rule` | preparation: the assignment it draws has a key and settings, and its open rule is open for the later question as well | a pass whose assignment has neither is a re-check (J3-5) |
| `test_one_verdict_at_every_exit.py`, `test_nothing_reads_a_line_record_before_it_is_compared[the check failed]` | the comparison it calls raises its error now; every expected answer is unchanged | R7-4: a project whose comparison fails did not start, so its start has to hear of it (`carried.start_check`) |
| `test_drift_watch.py`, `test_crosscheck_drift_2026_12_20.py`, `test_hold_reasons_across_paths.py`, `test_v2_operation_trends.py`, `test_alert_mail.py` | preparation: the assignments they write by hand have a key and settings | an assignment with neither is none (J3-12) |
| `test_v2_operation_trends.py`, `test_deleted_inspections_retain_totals_but_identify_unavailable_reviews_and_evidence` | preparation: the pass a person gives has the history that every version writes | a person's pass without one is a re-check (J3-11) |
| `test_copy_folders_follow_2026_12_23.py`, `ledger_goes` | the helper waits until nothing of the last decision is being written before it deletes the ledger | run 51417766036 met `disk I/O error` once: the file was deleted under an open write |
| `test_unreadable_files_2026_12_24.py`, `test_the_corrections_leave_before_any_new_pass_when_the_ledger_is_back` | counts the notices of decisions only | the same run took longer, and another kind of notice came between them, which carries no verdict |
| `test_crosscheck_mutation_2026_12_17.py`, `test_a_photo_the_model_was_trained_or_evaluated_on_is_not_a_calibration_confirmation` | preparation: the assignment that says `excluded` has a key and settings too | an assignment with neither is none (J3-12). What `confirmed_rows` should do with a damaged one is row R77 |
| `test_crosscheck_join_recheck_2_2026_12_23.py`, `test_older_ledger_rewritten_in_place` | preparation: the older ledger is written while nobody has the file open; the comparison at its end is unchanged. A second case, in which the server opens the emptied file, is an ordinary test | J3-16 |
| `test_unmatched_records_2026_12_23.py`, `test_a_photo_after_one_whose_assignment_says_nothing_is_a_unit_of_its_own` | its last line expected that `save` takes the assignment away; it stays now, and it is no evidence | J3-14 |
| `web/e2e-http/operation.spec.ts`, the wide photo | the word is 재검 with `low_confidence` where the confidence is below 60 %, else the kind the server names; it was any kind | the fourth of the failures below |
| `web/e2e-http/viewer.spec.ts`, the 20 MP photo | preparation: the upload after the training has a connection of its own, and 100 ms of rest after the photo is made; it asks for 202 where it asked for any success | the fifth of the failures below |
| `test_review_realdata_fixes_2026_12_18.py`, `test_upgrade_recounts_stored_evidence_and_closes_a_gate_that_no_longer_holds` | preparation: the three goods it writes into the records stand in their histories too; every expected number is unchanged | J5-8 |
| `web/e2e-http/today-single.spec.ts`, the stopped project on the first page | a second project with the new reason stands beside the first | J3-15 |
| `test_crosscheck_join_recheck_3_2026_12_23.py` | ten strict marks removed, the reason of the eleventh is longer; no assertion and no preparation changed | their cases pass |

### Five failures of hosted runs

- **`test_webhook_retry_after_reject`** (hosted 51451484841, and two runs of other branches): the preparation. It fails each time, also alone on the server. The test stores a person's pass without any history, so nobody signed it, and such a pass leaves as 재검 since J3-11 and J4-1. The preparation has whole entries now, and it passes.
- **`test_a_sqlite_io_error_on_a_full_volume_is_refused_with_the_free_space_message`** (the same run): the expectation. It fails each time, also alone on the server. Since `49ba3483c` (R7-4) an I/O error of SQLite is answered with 503 and the sentence on who has to do what, and is not raised as a fault of the server (`errors._disk_full`). The first half of the test, 507 while the volume is full, is unchanged.
- **`test_one_project_keeps_no_page_from_everybody[ledger-at a start]`** (hosted 51453198949): the test. Its helper listed the pass folder and then the other one, and a file moved between the two readings was in neither. It reads once more now. In the product the only reader outside the mover that lists the folders one after the other is `live_copies._all_there`, for the number of files a change of the check would move: it gives no verdict and moves nothing, and it looks once more now too.
- **`web/e2e-http/operation.spec.ts`, line 579** (the whole set 51482358338 on `35a2aed79`): the test. No rule holds the photo; the word is the model's own answer.
  - **By reading.** The project of this test sorts into kinds, and there no reject, stop or second check is asked (`pass_stops.Stops.photo` answers nothing for `sorting`). A sorted photo whose confidence is below 60 % is 재검 with the reason `low_confidence`. The page showed 재검 alone, without the mark 재검토 필요 of a hold, and with the buttons for the kinds, which a photo that could not be processed does not have.
  - **Measured on the server, on the CPU.** Eight models, each trained anew, judged the wide photo: seven gave 갑 with confidence 1 and one gave 갑 with 0.8775. Three of the eight, that one among them, had learned from the same 20 photos, so the confidence of this photo changes from training to training. A photo between the two kinds got 재검, `reason` `low_confidence`, `confidence` 0.5781, and the page showed the same text as in the failed run.
  - **Not seen:** a wide photo below 60 %, and the confidence of the photo of the failed run, which kept no trace. `low_confidence` for that very photo is a conclusion from the two points above.
  - **The test now** reads the photo's prediction, confidence, verdict and reason from the server and logs them. Below 60 % it asks for 재검 with `low_confidence` and no other reason, otherwise for the kind the server names, and then goes on the same way: the person's decision, the list and the history are the same for both. That was looked at with a photo that really waits. The later step, which shows the opposite prediction on an earlier photo, takes the verdict of that photo away as well, since it could be 재검 for the same reason.
  - **The closed photo** holds nothing in a project of good and defect either: it never had a picture, and `carried._identified` leaves it out of the rejects nobody can link. `test_a_photo_that_could_not_be_processed_and_was_closed_as_a_reject_holds_nothing_else` closes one and asks a fresh photo in the list, the file, the ledger, the search and the counts, as a pass of the model and of a person, after two starts. Its one limit stands there too: a fresh photo with the same file name is 재검, by the old rule on names.
- **`web/e2e-http/viewer.spec.ts`, line 202** (the same run, and the baseline run 51268912578 of the trunk): the test. The request is the upload of the 20 MP photo, the first one after the training. The test makes that photo in the same turn, and Node stands still for as long as it takes; the server closes a connection that rests for 5 seconds, and Node cannot notice before it sends the next request on it. The server was idle. Shown on the server: a stop of 7 seconds before such an upload gave `write EPIPE` in 2 of 4, and none of 4 with a rest of 100 ms after the stop. That was the easy case, and it does not explain the failed run by itself: the photo took 1.5 and 1.7 seconds on a hosted machine (run 51503684262) and 0.9 to 1.6 on the server, and stops of up to 4.5 seconds failed in none of 10 uploads, 5.2 seconds in 2 of 2 and 6.5 seconds in none of 2: above 5 seconds it can fail, and does not always. There is a second way, shown on the server by stopping the test's own server process: when the server itself stands still until 5 seconds after its last answer, it closes the connection although the next request already lies on it (6 seconds: 4 of 4 failed; 4 seconds: 0 of 2). A small hosted machine right after a training can stand still like that. Which of the two it was in the failed runs cannot be read from them; they logged neither time. The test sends this upload on a connection of its own now (`uploadAlone`), which neither can reach, and rests 100 ms after making the photo in the other case. Making the photo before the training would only move the failure to the request that starts the training.

**Two more of the whole set on `d8cb80538` (51499223492) that are not of this branch.** Both failed in that run only, and this branch changed neither test: `test_acceptance_kill_restore.py::test_power_cut_during_restore_leaves_the_previous_installation_usable` asked for 150 cuts and 146 fitted into the time on that machine, and in `test_flow_runtime_process.py::test_runtime_package_deadline_survives_reopen_and_cli` a subprocess ran out of its time. The reading is the coordinator's; neither was run again here.

### What ran in this round

Every result below is of a named state. The repaired head gets its own whole set after this round; it is not run here as a whole.

| State | Where | What | Result |
| --- | --- | --- | --- |
| `4c582f642` | hosted 51393447313, and server | unmatched records, re-check 2, unreadable files, copy folders | 8 failed (search, decision again, preparations), all repaired below; one error of a preparation in the copy folders (`an_inspection_that_cannot_be_read_stops_no_other[before the rename]`) did not come back in two later whole runs of that file |
| `c85d4c61b` | hosted 51397482036, 14 heavy files | 683 passed, 2 failed, 3 expected failures | the live inspection of `test_one_project_keeps_no_page_from_everybody` (test repaired in `b8c694b65`), and the known limit J2-5 that passed once |
| `c85d4c61b` to `deb88aeb8` | server, six lists of files, then a seventh on `deb88aeb8` | 1,722 passed, 3 failed, 13 skipped, 9 expected failures (two lists were cut by the time limit of 25 minutes); then 1,589 passed | the three are preparations named above, repaired and run again |
| `c4f94912c` | server | field evidence, inspections, deleted rejects, record recovery, carried decisions 189 passed; notice 133 passed; copy folders 168 passed; further lists 915 passed, 2 failed, 12 skipped, 3 expected failures (two of them cut by the time limit) | the two: a preparation (mutation test) and an expectation (`start_check`), both named above and repaired |
| `c4f94912c` | hosted 51408684626; `web` 51410929749; `http` 51411804596 | re-check 2, unreadable files, unmatched records 101 passed, 2 expected failures; type check, lint, unit tests and build passed; four journeys 14 passed | |
| `db7fc03fd` | hosted 51417766036, the 14 heavy files | 725 passed, 2 failed, 4 expected failures | both are the test helpers named above, repaired and run again (last rows) |
| `db7fc03fd` | server, the 42 other files that touch a sample assignment, in six lists | 1,129 passed, 1 failed | a preparation (trends), repaired, then 53 of 53; three of the six lists were cut by the time limit of 25 minutes on a busy disk, and the hosted run below has them whole |
| `04303fae2` | server | `test_unmatched_records_2026_12_23.py` 84 passed | |
| `5a97e14b9` | server | `test_unreadable_files_2026_12_24.py` 25 passed; the cases of a lost ledger in `test_copy_folders_follow_2026_12_23.py` 16 passed | |
| `04303fae2` | hosted 51427602855, the 42 files of the row above and six more | 1,843 passed, 1 failed, 16 skipped, 36 expected failures | a preparation (`test_a_photo_the_model_was_trained_or_evaluated_on_is_not_a_calibration_confirmation`), named above and repaired |
| the state of `d3d817f22` before its last change | server | `test_unreadable_files_2026_12_24.py` and `test_unmatched_records_2026_12_23.py`: 134 passed, 7 failed; home, one project stops no start, inspection runs, record recovery, deleted rejects, re-check 3: 198 passed, 1 expected failure | the seven are the seven forms of one test whose last line is named above; changed, and run again in the next row |
| `47e2d28bd` | server | the mutation tests and `test_unmatched_records_2026_12_23.py`: 157 passed, 7 failed | the same seven forms: the new last line asked for a count by a wrong name; changed in `97c416dad`, and 7 of 7 passed there |
| `732e7069c` | server | the whole of `test_crosscheck_join_recheck_2_2026_12_23.py`: 29 passed, 2 expected failures | |
| `1b0f8edce` | server | the three tests of the older ledger, three times: 1 passed and 2 expected failures each time | |
| the code of `47e2d28bd` | hosted 51438408729 (`web`: type check, lint, unit tests, build) | passed | |
| the notice of J3-15 | server | the journey in `web/e2e-http/today-single.spec.ts` passed; the first page was looked at with both notices at 1280 x 860 and 1920 x 1080: nothing is cut or covered, and the page reads its summary again every 15 seconds, as the sentence says | |

| `caea26208` | server | the three parts of the generated test, before the settlement that waited was accepted | 24 stories and 2 numbering tests passed, two of them after a repair of the test itself |
| the code of `489d0cd61` to `7839debc0` | server | files that touch line records and histories, in two lists cut by the time limit of 25 minutes | one failure was the product: a settlement held at first by a defect opinion was refused when it stood later. Repaired in `7839debc0`. The others were preparations named above |
| `77392a9c5` | hosted 51473765249, 37 files | 880 passed, 7 expected failures, 15 skipped | the generated test and the numbering tests are in it |
| the code of `77392a9c5` | server | `test_verdict_enumeration.py` and `test_decision_summary.py` | 186 passed |
| `35a2aed79` | hosted 51481531982, 29 files; `http` 51478619358 | 1,118 passed, 41 expected failures; 23 passed | the head the fifth cross-check read |
| `caea26208`, `08c11d1bb` | hosted 51463139243, 51470930709 | no result: the first was replaced after 50 minutes, the machine of the second was shut down after 15 | |

What ran on the last commit of this round, with three hosted runs of re-check 2 beside each other, is in the message that hands it over: its numbers cannot stand in the commit they are about.

## 24. The third round after the join (3c): records of earlier versions by name, the recovered line reject, one count of a rule

New commits on top of `81e258836`, which is unchanged. No generated file was edited by hand, and none of the six move functions of `live_copies.py` was touched. The marks of J6-2, J6-9, J6-10, S154, J6-3, R127, R128 and R129 stay.

| Item | Commit | What holds now | Tests |
| --- | --- | --- | --- |
| The corpus | `126741e2e` | `58511eb6c` taken unchanged. On that head: 62 passed, 28 expected failures | `test_earlier_records_2026_12_24.py` |
| R115 (F1) | `ca38f64a3` | An agreement stored without the second person's own verdict is one, in two exact forms | the corpus; `test_earlier_forms_2026_12_24.py` |
| R116 (F2) | `18d0e765f`, `a03a0ca72` | A different opinion that was kept beside the history alone is one: a re-check with the check on and off, and a manager is asked | the corpus; the same file |
| J6-1 | `e93276d28`, `3da79af0f`, `091f629dc` | A line reject that nobody has settled survives the loss of its record. No good of one person ends the wait for a line entry nobody can read | re-check 6; `test_history_entries_line_2026_12_24.py` |
| R124 (F4) | `039d7a761` | The time a photo arrived is taken from its whole assignment when the result has none | the corpus; `test_earlier_forms_2026_12_24.py` |
| R114 (F3) | `51f4b7730` | One person who undoes and decides again is no dispute | the corpus; the same file |
| R117, J21 | `b5977664a` | A start counts each rule once, at its end. A decision changes the count by what its record changes | `test_field_tally_2026_12_24.py` |
| J6-4, J6-5 | `b5977664a`, `5611de701` | An assignment nobody can read only takes away from its rule | re-check 6; the same file |
| J6-6 | `a285c2e80` | A line history that is no list is one entry nobody can read | re-check 6 |
| J6-7 | `2ad21ff59` | The list test also collects the keys in the settings of a sample | re-check 6; `test_history_entries_2026_12_24.py` |
| J6-8 | `04447374b` | The older recovery is read only with the keys and values it wrote | re-check 6 |
| 2a, 2b, R118 | `bcc32e92d` | Sentences in the rules, the manual and `limits.md` | |

All four marks of the corpus (F1 to F4) and the marks of J6-1, J6-4, J6-5, J6-6, J6-7 and J6-8 are gone, each in the commit of its repair. **`differences.json` was not changed.**

### The forms of earlier versions that are taken, by name

| Form | Keys and values, as the writer wrote them | Written by | Read as | Not taken |
| --- | --- | --- | --- | --- |
| A second person's answer on an inspected photo, 18 keys (`review_claims.EARLIER_ANSWERS`) | `id, kind, firstReviewer, decision, source, run, runDisplayName, photoId, photoName, defectScore, claimedBy, claimedAt, claimExpiresAt, item, action, note, who, at`, with `action` `agree` or `disagree` and `claimedBy` equal to `who` | from `8a602e10e` (2026-12-03, 08:32) to before `84af5fc5b` (2026-12-12) | `agree`: the person agrees with the decision the answer names. `disagree`: a different opinion about it, whose author did not say what the part is; it is entered in the history at the start, after everything said since | 17 keys without `defectScore` (`45779701d`, some hours of 2026-12-03) and the form without run and photo (`080b740aa`, 2026-12-02), neither ever published; one key more or fewer; any `verdict`, also an empty or a null one; an answer of somebody who did not hold the photo, from before the decision, about another decision, or of the first person |
| The same, 19 keys | the 18 and `reasons` | from `84af5fc5b` to before `5ec5896c2` (2026-12-20), the published version included | the same | the same |
| The time a photo arrived (`pass_stops.basis`) | `fieldAssignment.receivedAt`, a number, with `assignedAt` beside it | from `5c7b68e00` (2026-12-09) until the result itself kept the time (about 2026-12-19) | the time the photo arrived, only when the result has none, the assignment is whole and `0 < receivedAt <= assignedAt` | an assignment that is not whole, a text, true, not a number, a time after the draw; `createdAt` of the inspection |
| A plain decision as the last row of a history whose undo does not say what it took back (`plain`) | a row `decision` with 합격 or 불합격 behind an undo without a target; on a line record an entry without `event` that is not a second person's | the versions up to 2026-12-18 | the last word of its author: 불합격 stands, 합격 is a re-check that any reviewer decides again. It never helps to end somebody's defect opinion | a disagreement or an entry nobody can read in that place stays a dispute |
| The line reject of the older recovery (`history_entries._recovered`) | exactly `actor` null, `at` a time, `revision` 1, `event` `decision`, `decision` NG, `previous` null, `reason` null, `act` `{kind: decide, verdict: NG}` | `record_recovery.line_record` from `17fa023ab` (2026-12-23) to 2026-12-24 | the reject of nobody | another place in the history, one key more or fewer, another value: an entry nobody can read |

- **`receivedAt` is not always a measured arrival** (corrected in round 3d, S2 of section 25). Where a watch read a file only at a second attempt, and for an uploaded photo, the writer had no such time and stored the inspection's `createdAt`.
- **`createdAt` is not used for R124.** For an uploaded folder the inspection is made after the photos were received, and for a watch long before, so nothing shows that it is never later than the arrival. Where the writer gave the assignment the `createdAt` of a folder inspection as `receivedAt`, that value is taken: today's writer stores the same.
- **The set-up of one corpus test changed.** The four versions whose passes stand by the assignment are found from the records now, and a new test says that it is six versions that kept the time in the assignment alone, and each has such a pass. No assertion of the author was removed.
- The refused form (a return without its reason, 92 entries of `2026-12-22-photo-acts`) stays refused.
- `earlier-records-2026-12-24.md` is its author's document and describes the head before these repairs; it was not edited.

### A line reject that nobody settled (J6-1)

**The index remembers it.** `line_words` says `disputed` for a record that waits while somebody's word against passing stands that its author did not take back and nobody settled, and the trends keep the same in a column. When the row is lost, the start writes the reject back as nobody's, whichever of the two is left. The other way (a recovered line row never takes a good) was not needed. `carried.VERSION` is 9, so the first start after this update writes the word for every record.

**No way without a damaged row reaches that state.** A line record is written again only by `set_aside`, for a row that cannot be read, and the record, its word and its trend are written in one transaction of one file. A backup put back brings all three. An inspected photo has its history in its inspection too (`test_a_reject_beside_a_good_survives_the_recovery_of_a_photo`).

**The difference on purpose is gone, as you preferred.** I see no reason against it. An entry nobody can read is a word of nobody against passing. One person's good is a different opinion about it, and a settlement with two people's good ends it. The generated line test found one case the first commit had left open: a reject with a damaged key was still the word of the person it names, so that person could take it back alone. `3da79af0f` makes it nobody's as well. The author then needs a manager, which costs a step only where a record is damaged.

**The stricter form of the line branch is taken** (`8d335fffb`, seven lines of `test_the_later_recovery_preserves_a_known_line_reject`, as they are): the ledger is asked as well, before the request is sent again. All three cases pass on this head. After the recovery and one person's good both the ledger and the request sent again say 재검. No further repair was needed, so the line branch can drop its mark when it takes this head.

### One count at the end of a start, and what a decision changes (R117, J21)

`summarize(rows)` stays the definition of the count: a function of all records of a rule. `field_tally.py` keeps the same count by its parts: what the count reads of a record, the photos that make one unit (their bundle and the ones it is linked with, the same bytes, the same lot), what a unit counts for, and the sums. A decision changes its record, the unit of that record and the sums.

- **A start** sets a mark while it writes records (`together`). Each saved record leaves only a note in `field_behind`. At the end `finish` counts every rule once from its records, stores the sums where they differ, renews the conditions, and tells once what opened, closed or was missed. The notes are stored, so a start that is stopped is finished by the next one.
- **Nothing between needs the sums.** The stops of a pass, the state of a model, the draw of a new photo and the designation read them, and all of them wait until the project's start has ended.
- **Restore, import and recovery** end in the same start, so they count once as well.
- **The check:** the full count compares what the parts give with `summarize`. When they differ, the log says so, the parts are dropped, and every decision counts the whole rule again as before.
- **Where the whole rule is still counted:** a decision on a record whose assignment cannot be read, the switch of the two-person check, a new date of a model's return, a withdrawal. The cost of one decision grows with the size of its own unit, not with the rule.

**J6-4 and J6-5.** An assignment the reader does not take is read against its rule (`feared`): a confirmed miss counts, a good and an undecided photo wait, and what cannot be read of the draw is an audit whose time is over, so the rule is held. A record that names no rule is read by every rule of its model. The next decision of a person writes the assignment anew and ends it.

**Measured** on the development server, on the processor only, with a load of 17 to 25 from other work, so single times vary by a third. The records were written by the published version (`888996cf5`) through its own routes, with the field rule on and the two-person check at 100%: 1,709 records in 27 inspections. The larger folders hold the same records 2, 6 and 58 times, each copy with photos, inspections and units of its own (without the stored pictures of line records). A start is the time from the opening of the server until the comparison and the queued repeats are done; building the server itself (3 to 5 s) is not in it.

| Records of one rule | First start: `81e258836` | First start: now | of it, the count | Counts of the whole rule, before and now |
| --- | --- | --- | --- | --- |
| 1,709 | 60 s | 12 s | 0.2 s | 615, 1 |
| 3,418 | 202 s | 19 s | 0.4 s | 1,229, 1 |
| 10,254 | not run | 43 s | 1.0 s | -, 1 |
| 99,122 | not run | 380 s | 9.4 s | -, 1 |

What is left of the first start is the reading and writing of each inspection (1,566 of them in the last row, about 0.23 s each), which this item does not touch.

| Records of one rule | One confirmation of a photo: before | now | of it, the count: before | now | One confirmation of a line answer: before | now | An unchanged start: before | now | of it, the count now |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1,709 | 257 ms | 199 ms | 58 ms | 0.6 ms | 133 ms | 76 ms | 0.6 s | 0.8 s | 0.1 s |
| 3,418 | 344 ms | 217 ms | 121 ms | 0.7 ms | 220 ms | 74 ms | 0.7 s | 1.1 s | 0.3 s |
| 10,254 | not run | 200 ms | | 0.8 ms | not run | 83 ms | not run | 2.5 s | 1.2 s |
| 99,122 | not run | 208 ms | | 1.7 ms | not run | 82 ms | not run | 18 s | 12 s |

The confirmations are the median of 20 each, half 합격 and half 불합격. The slowest one of a photo at 99,122 records took 274 ms; one line answer of the 20 took 1.4 s, of which the count was 11 ms.

**The gate is met:** a confirmation at 99,122 records takes 208 ms (a photo) and 82 ms (a line answer), against 199 and 76 ms at 1,709. The smallest folder has 1,709 records and not 1,000.

**An unchanged start is slower than before on a large rule**, by the one full count that is also the check: 12 s at 99,122 records. Before, such a start counted only the rules that held a good without support.

**Seen beside it, not changed.** The first start queues the repeats whose original no longer stands, and they are returned one by one afterwards, each in a transaction of its own. In the largest folder the start that followed still had about 2,900 of them and needed 17 minutes until the last was returned. Each return now changes the count by its record (1 ms) where it counted the whole rule before. The queue itself is as it was.

**One large unit.** The cost of one decision that does depend on size is that of its own unit, for example one lot. Saving a decision in a lot of 100, 1,000, 10,000 and 50,000 photos takes 0.4, 0.8, 5.6 and 28 ms, and 0.35 ms beside each of them in a unit of its own.

### Smaller items

- **J6-6.** `overrideHistory` that is a number, a text or an object gives no support for a good and raises nowhere in the review list. A start makes it a list with that one entry, so a person can add theirs. Until that start a decision on such a record still answers 500: `line_inference.line_action` makes a list of it, and that file is not edited on this branch.
- **J6-7.** The test names the keys of `config` that it does not try, with the reason for each.
- **On the photo's page** the sentence for `pass_basis_unknown` says now that a person can judge the photo or inspect it again.

### Expectations that changed

- `test_history_entries_line_2026_12_24.py`: an odd entry before a person's last good waits (it stood before); the word on the picture is `disputed` where it was `reject` or `review`; after a reject or a start behind an unreadable entry one good is a disagreement and a manager settles it.
- Re-check 6: only marks were taken off, and `test_who_stands_behind_the_new_good_after_a_start` as you ruled.
- `test_earlier_records_2026_12_24.py`: four marks, and the set-up named above.
- `test_history_entries_line_2026_12_24.py`, the generated values: an entry whose `actor` or `at` is null is nobody's word, so the record waits (`88dd78c25`).
- `test_field_evidence.py::test_repeated_pending_photos_do_not_recount_the_whole_inspection`: a decision and a further photo count no rule again; only another date of a model's return does. The test watches the full count (`_count_again`) now.
- `test_verdict_enumeration.py`: on a line record whose first answer was a reject, a good that another person took back has the word `disputed` in the index where it was `review` (three cases). Both weigh the same on the same picture elsewhere; the new word is what a recovery of the record reads (J6-1).

### For the update notes

- `두 사람 확인을 켠 프로젝트에서 한 사람만 합격으로 판정한 사진은 다른 사람이 같은 판정을 내릴 때까지 재검입니다. 이전 버전에서 1~99%로 저장한 설정도 켜짐으로 읽습니다.`
- `이전 버전에서 두 번째 사람이 다른 의견을 남긴 사진은 재검이 됩니다. 앞선 판정이 불합격이어도 같으며, 프로젝트 담당자나 서버 관리자가 이견 정리로 확정합니다.`
- `다른 검사의 불합격을 이어받은 사진은 원래 검사에서 그 불합격을 되돌렸거나 합격으로 바꾸었으면 재검입니다. 이전 버전은 불합격으로 계속 표시했습니다.`
- `자기 판정을 되돌리면 그보다 앞서 내린 자기 판정도 효력이 없습니다. 이런 사진은 재검이므로 다시 판정하십시오.`
- `사진을 받은 시각이 기록에 없는 이전 검사에서 모델이 합격으로 판정한 사진은 재검입니다. 사람이 판정하거나 새로 검사하십시오.`
- `업데이트하기 전에 판정별 복사로 만든 파일은 옮기지 않습니다. 업데이트한 뒤 새 폴더에 다시 복사하고 이전 폴더는 출하 판단에 쓰지 마십시오.`
- `라인 기록의 판정 이력에 읽을 수 없는 항목이 있으면 한 사람의 합격으로 재검이 끝나지 않습니다. 이견 정리로 확정하십시오.`

### Runs

Lane, head and counts. Every failure was looked at; each is named here with the commit that ended it.

| Run | Head | What | Result |
| --- | --- | --- | --- |
| server | `126741e2e` | the corpus before any repair | 62 passed, 28 expected failures |
| server | `18d0e765f` | R115 and R116 | 299 passed, 20 expected failures, 1 failed: an error of a new test, corrected |
| hosted 51516167959 | `18d0e765f` | chosen files | 387 passed, 14 expected failures, 2 failed: corrected in the later commits |
| server | `51f4b7730` | R124 and R114 | 147 passed, 8 failed: errors of new tests, corrected in `efb098b39` |
| server | `b5977664a` | the count: nine files | 314 passed, 5 expected failures, 1 failed: the changed expectation of `test_field_evidence.py` |
| server | before `a03a0ca72` | opinions, agreements, re-check 5, the second cross-check | 214 passed, 3 expected failures, 1 failed: `test_failed_source_read_is_not_evidence_of_a_standing_pass`, ended by `a03a0ca72` |
| server | `88dd78c25` | the generated line test, whole, and the case of `test_field_evidence.py` | 27 passed |
| hosted 51519867121 | `b5977664a` | the list of the round, 45 files | 1,843 passed, 56 expected failures, 12 skipped, 22 failed |
| server | `b1fb51849` | the five cases that `5611de701` and `091f629dc` end, and the others of those two tests | 44 passed |
| server | `8d335fffb` | re-check 6, whole, with the stricter form | 20 passed, 5 expected failures |
| server | `a03a0ca72` | the files whose tests replace a function this round changed, and the one file the hosted lane leaves out | stopped by its time limit of 50 minutes at 364 of 443, none failed; the rest is in the last hosted run |
| hosted 51531954445 | `b1fb51849` | the list of the round and the files above, 51 files | no result: the hosted machine was shut down after 73 minutes; repeated in two parts, the next rows |
| hosted 51543878498 | `712d3536f` | part one, 26 files: the generated files, the corpus, the re-checks 1 to 6, `test_field_tally_2026_12_24.py`, `test_unsupported_good_2026_12_24.py` and others | 925 passed, 25 expected failures, 12 skipped, none failed |
| hosted 51553181289 | `712d3536f` | part two, 25 files: the enumeration, `test_one_verdict_at_every_exit.py`, `test_field_evidence.py`, `test_review_realdata_fixes_2026_12_18.py` and others | 1,103 passed, 31 expected failures, none failed |
| server | `712d3536f` | the one file the hosted lane leaves out | 5 passed |

The 22 of the hosted run 51519867121: 15 of the generated line test (its set-up and expectations, `3da79af0f` and `88dd78c25`), the case of `test_field_evidence.py` (`88dd78c25`), `test_failed_source_read_is_not_evidence_of_a_standing_pass` (`a03a0ca72`), three cases of the enumeration (`091f629dc`), and two of `test_every_value_in_the_assignment_reads_the_same_everywhere`. Those two were a fault of the new code: a look for the records of a name that is no rule's raised (`5611de701`). In the product the count only takes names of rules, so I found no way there without a caller like that test.

The two parts together are the list of the round and the files whose tests replace a function this round changed. After `712d3536f` only this report changed.

**Not run:** the whole backend suite, the browser journeys and the web checks. No file of `web/` changed in this round. The start of `81e258836` was not measured above 3,418 records.

**Clean-up.** Every process I started is stopped (this was not so when it was written: see section 25). The three copies of the tree on the development server and the measuring folder are deleted; the outputs of the runs are kept there under the project's temporary folder. Nothing ran on the Mac except git, small scripts and the two run tools. The copies on GitHub are the ones the hosted tool makes.

## 25. Round 3d: the trunk's prepared head with the line branch, and one definition of the count

`b532e7b50` merges `961fd1583` into `3dc735c86`; `8c2a463c5` corrects a comment. The repairs C1 to C3 came after it, each in its own commit (below).

### The regions of the merge

Three files had conflict marks, the ones you named. There was no fourth.

| Place | How it was resolved |
| --- | --- |
| `field_evidence.py`, imports | both: `field_tally` and `verdicts` |
| `field_evidence._model_passed` | kept as the line branch wrote it. `word()` asks it for `passMiss`, and `_announce` asks it for the notice of a miss (that is where the last condition of `refresh` is since round 3c) |
| `field_evidence.summarize` | mine; the line branch's two rules went into `word()` |
| `carried.py`, imports | both: `line_stops` and `opinions`. The two local imports of `opinions` (`deleted_reject`, `_said_on_the_line`) are gone |
| `carried.deleted_reject` | the line branch's meaning: the person's later word counts in an inspection or on a line record |
| `test_history_entries_2026_12_24.py` | the line branch's case of a withheld pass, read with `sample_keys` like the other two |
| re-check 6 | one copy of `test_the_later_recovery_preserves_a_known_line_reject`, as in `8d335fffb`, without a mark |

`passWithheld` came with the merge into `_FLAGS`, into the lists of the generated tests and into `stop_notice`. I added it to the list of keys that `test_a_record_that_loses_its_assignment_only_takes_away` damages. `carried.VERSION` stays 9. The three generators ran on the merged tree and changed nothing.

**Joined without a mark, and checked by reading:**

- **`register`.** The line branch took it out of `persist_policy`: only a decision may keep that a rule has opened, a recount may not. In my structure `_announce` registers. It runs for a decision (`refresh`), and at the end of a start for the records that the start wrote (`finish`), where the line branch registered through `refresh` as well. `recount_withdrawals`, `_policies` and the full counts of a start register nothing.
- **`decision_records.save(evidence=False)`.** The parts are not told of such a save. I read every caller, and every place that changes a stored record without `save`, for a change of something the count reads. `line_answers.finish` puts `automaticPass` in the place of `passWithheld`, which is the same fact for the count. `mark_unproven` and `withdraw` write `capture` directly only on a record that is no pass; a person's good stands on such a record only where the capture was unproven already. I found no such change that makes the parts more favourable than the records.
- **One such save can leave the parts too strict.** An answer that repeats a person's pass is confirmed with `evidence=False`, and the count goes on treating the record as one that waits until the next start. No pass is repeated in this version, so nothing reaches it. It is for whoever releases that path.

### The good of a record whose capture is not proven

`word()` has a fact of its own for it, `good`: a person's good that is favourable evidence. `summarize` and `field_tally._facts` read that, and neither compares `truth` with `OK` any more. `truth` stays what the person said, so the record is reviewed and does not wait, and a reject on it is a defect and a miss as before.

I did not set `truth` to nothing for such a record. It would then wait for a person who has already answered, and hold back every catch behind it. I did not leave the rule in `summarize` either: the parts would have counted a good that the definition does not.

### The readers of the word `disputed`

`line_word` gives it. The line branch added a case there: a good on an unproven capture is no word at all. A record with such a good has no objection left (`fold` makes it a dispute otherwise, without `humanVerdict`), so that case never hides a dispute.

| Reader | What it asks | A record in dispute | No word yet |
| --- | --- | --- | --- |
| `carried.standing` | any word; `reject` first, every other one is a conflict | conflict: the same picture is a re-check | not in the list; its picture is asked of the inspections alone |
| `carried.supported` | is there any word | a repeat does not stand | the same |
| `carried.keep_line_word`, `_follow_word` | is the word new or another one, and is there any | repeats of the picture are looked at and taken back | nothing is looked at |
| `carried._queue_passes`, and its query at a start | `reject` only at the merged head. Since C3 (below) `reject` or `disputed`, with the order number | a pass that a person gave before is sent back; one given after it is held at the exits by `standing` | not asked |
| `carried.deleted_reject`, `_said_on_the_line` | not the word: each person's own opinion, from the history (`opinions.reading`) | the author's own later word counts | the same, the history is read |
| `record_recovery.line_record` | `reject` or `disputed` | the reject of nobody is written back | the column `disputed` of the trends is asked |
| `record_recovery.answered`, `set_aside` | is there any word | known | unknown: listed with the rejects nobody can link, unless the trends say it is harmless |
| `notice_follow` (triggers) | any change of the row | looked at again | looked at with the first word |
| `review_queue._LINE_WAITS` | not the word: the stored verdict, and `humanVerdict` is not a good | waits: a dispute has no `humanVerdict` | the same |
| `line_inference._pass_refused`, `contradicted` | `standing`, without the record itself | a dispute on another record of the picture refuses the pass | the same as `standing` |
| `pass_stops` (`_rejected`, for a line too) | `standing`, without the record itself | re-check | the same as `standing` |
| `decision_records.for_line` | nothing of the word; the shape of what goes out | not told | the same |
| `line_answers.py` | nothing of the word | - | - |
| the trends' column `disputed` | read by `record_recovery` alone | 1 | 0 until the first start of this version writes every record (`VERSION` 9) |
| `test_one_verdict_at_every_exit.py` | the word of a record first answered with a reject | its table has no case with a good that another person took back; the enumeration has it | none |

No comparison with `review` alone is left in the program.

### New tests

In `test_field_tally_2026_12_24.py`, with line records made by the functions of the route (`line_answers.not_passed`, `line_inference.line_action`, `verdicts.line`). After every act what is stored is compared with `summarize`, and with numbers written in the test, because both now read the same definition:

- a withheld pass that a person rejects, drawn at random or not, beside the same record without such a pass, and the undo;
- a good on a photo nothing proves, in three streams, beside the same record with a proven capture, and the undo;
- both in one unit, in both orders, with an undo of each; no act counts the rule again;
- the random walk (12 cases of 160 steps) has such line records too, with two people.

### Marks

`count-marks.py`: the merged head against `961fd1583`, six marks fewer and none new, all in re-check 6: J6-1, J6-4, J6-5, J6-6, J6-7 and J6-8. The seven marks of `test_crosscheck_linehard_2026_12_22.py` stay. The final head gives the same against `961fd1583`; the marks that came with the cross-check of round 3c are off, each with its repair. Two of the three new states of the exits table are expected failures of the count (point (d)), under the mark the table already has. One assertion of the line branch's tests changed, by your ruling (below).

### Two faults of the merge, found by the line branch's own test

I ran `test_line_join_2026_12_23.py` for the first time with the final lists (hosted 51583336225). Two of its tests failed, both since `b532e7b50`.

- **My fault, repaired in the product: `4e77b513d`, `decision_records.py`, lines 226 and 240, in `save`.** `save(evidence=False)` says that nothing the evidence counts has changed. My merge had asked that question only after `field_checks` was cleaned, so a record without a usable assignment lost its wait for the second person there. The question is asked first now. `test_nothing_is_counted_or_taken_out_of_the_count_without_evidence` is unchanged and passes.
- **An expectation that J6-4 changes, by your ruling: line 495, in `test_a_change_of_a_line_record_is_noted_once_and_only_when_it_is_written`.** It is in the table of changed expectations below.

**Found with your question about the gate, and repaired: `26385b7e3`.** A person's word on a line record whose assignment names no rule counted *every rule of its model from the first record on*. The record keeps its assignment, so each further word did it again. Section 24 names this as a place where the whole rule is still counted; at 90,596 records it is far outside the gate of R117 (measured below). Now such an act changes the count of each of these rules by that one record (`field_evidence.only_record`), and a record that a rule loses is taken out of its count alone. A rule is still counted anew in one case: the model came back into service and the record is no longer one of the rule. New test: `test_a_record_that_names_no_rule_is_counted_by_what_it_changes_under_every_rule`, two rules, 120 acts on damaged, repaired and moved records, compared with the definition for both rules after every act.

**A fault of round 3c, repaired: `21c7fae65`.** The index `field_unnamed`, which round 3c added for J6-4, raised `malformed JSON` when a record of the ledger is no JSON. So a ledger of an earlier version with one damaged record could not have been opened by this version: the index is made at the first opening. `test_v2_operation_trends.py::test_existing_partial_facts_are_reconciled_without_reclassifying_valid_decisions` shows it. That test fails at `3dc735c86` and `b532e7b50` and passes at `961fd1583`; the file was in none of my lists of round 3c. The index asks first whether the record is JSON, and has a new name (`field_no_rule`) because a development ledger already holds the old one. New test: `test_a_record_that_is_no_json_stops_neither_the_opening_of_a_ledger_nor_a_count`.

### C1 to C3: the cross-check of round 3c

The reviewer's two files came in unchanged with `0bbea063e` (from `9e6ee0e73`). Each strict mark went with its repair.

**C1, `9574ffae7`. A different opinion on a photo of a trial inspection was not found.**

- *What was wrong.* The queue's row of a trial inspection has one key more, and the stored answer keeps the row. The exact forms of R115 did not know it.
- *The form, by name.* I ran the writers on the development server: `7da053371`, `89a3b7baf`, `b8037bad0`, `888996cf5` (the published one) and `ff57dbc35`, each with an operating and a trial inspection and with both answers.

| Form | Keys and values | Written by | Read as | Not taken |
| --- | --- | --- | --- | --- |
| A second person's answer on a photo of a trial inspection, 20 keys (`review_claims.EARLIER_TRIAL_ANSWER`) | the 19 of the form with `reasons`, and `trial` with the value true | from `89a3b7baf` (2026-12-14, 02:51) to before `5ec5896c2` (2026-12-20), the published version included. `7da053371`, the commit before the first, writes 19 keys for a trial inspection too | `disagree`: a different opinion, as in the forms of R116. `agree`: nothing, as before | another value or type of `trial`; `trial` without `reasons`, which no version wrote; an answer with `trial` about an inspection that is no trial one; one key more or fewer |

- *Compared, not assumed.* Whether the inspection is a trial one is asked of the ledger's record (`trial`) or of the inspection (`spec.trial`). `22fa2149d` (2026-12-08) introduced both in one commit, so they never differ.
- *One condition.* `review_claims.earlier_difference` is asked by `earlier_differences`, `opinions.different`, `_not_entered` and `enter_differences`. `earlier_differences` sees the answers alone and lists what may be one; whoever opens the record or the inspection compares it.
- *An agreement in this form proves nothing, as before.* With the check on, that trial photo's pass is 재검 as `unmatched` and waits for a person. With the check off nobody is asked for, and the first person's pass stands. The published version wrote an agreement about a trial photo on the same path as an ordinary one: one statement in `review_action` stores the row and the answer for both actions. So this asymmetry is only on our side; the pass that takes rules out reads it again.
- *A sorting inspection.* From `b8037bad0` on the row could also have `sorting`. That form is not taken: such a decision names a class and is never a pass. I read this in the code and did not run it.

**C2, `342302750`. A different opinion on a decision that the history keeps as a frozen row was not found.**

- *What was wrong.* After good, undo, good, the inspection's reader turns the last row into the frozen one, and `_answers` took only decisions and repeats. The ledger's reader still called the row a decision. So the inspection was read again at every start and nothing was entered.
- *The rule.* `opinions._decided` says what decision a second person could answer with a row. For a frozen row it is what its author said with it (`plain`). Both readers ask this one function. That they also give the same answer is compared over the whole corpus: `test_the_record_and_the_inspection_say_the_same_of_an_answer_beside_them` puts a different opinion beside every decision of every photo in the fifteen files.
- *What stays.* The frozen pass is still no pass, and an agreement with it does not make it one. The first person's new verdict does not end the different opinion, and no second start enters it twice. In a trial inspection it is the same.
- *One consequence I took from your first sentence.* An agreement with a frozen **reject** counts as the second person's defect opinion, as it does for any other reject. Before, it was not seen.
- *Found and not built.* The versions before `b8037bad0` (2026-12-14), the first published snapshot of 2026-12-04 included, also offered an **undo row** that had brought a decision back to a second person. A different opinion about such a row is still not found. The photo itself is 재검 after the update, but nobody is asked to settle, and one new good ends it. The published version of 2026-12-17 never offers such a row. This is a form of its own and needs your ruling.

**C3, `be96a56a3`. A dispute on a line record did not send an earlier pass of the same picture back.**

- *The rule.* `reject` and `disputed` are the words of a line record that say a defect opinion (`carried.AGAINST_PASSES`). The act and the comparison of a start both ask for them with the order number. `review` still holds a pass at the exits and sends nothing back.
- *The order number.* A withdrawal by another person and a word that turns from `review` into `disputed` get a number of their own when the person acts. So the pass between the two goes back too. **A reject that somebody calls good keeps its number**: it is the same word against the pass, and a pass given knowing of it stays that person's answer.
- *The first start.* An index before 9 called every wait `review`. Its number is that of the objection when the record stood as decided until then, and it is kept. Where the record had already waited for a second person, nobody knows when the objection came. It counts as new, and the pass is asked for again: one re-check too many at most.
- *Found on the way and repaired in the same commit: a pass that was sent back could stay a pass.* The act writes the ledger's record at once and queues the photo; the inspection file follows in the background. If the word that did it had ended by then (settled as 합격, taken back), the file was left alone. The ledger said 재검, the inspection said 합격, every answer was refused with 409, and a start wrote the pass back into the ledger. A reject in another inspection had the same gap before this round. Now a queued pass goes back whatever became of the word, and a start keeps such an entry of the queue.
- *The ledger row between the act and the inspection file.* An act on the line leaves the inspection file to the next reader or to the retry loop. Until then the lists show the row that the act itself wrote, and it did not say that the photo had been a pass (`당시 판정`). It says so now, as the inspection writes it.
- *`carried.VERSION` stays 9.* The first comparison of 9 writes `disputed` for every line record and compares the passes in the same transaction. 9 is in no released tree. An index that a development version already made with 9 is compared only when something else asks for it.

**The table of section 20 has three rows more:**

| Entry of `CONDITIONS` | Counts, tabs, filters | List of what to confirm |
| --- | --- | --- |
| `rejected_elsewhere`, a dispute on a line record of the picture came after the pass | follow, as after a reject | in the list |
| `rejected_elsewhere`, the person passed the photo again knowing the dispute | do not follow: 합격 | in none; strict mark, point (d) |
| `rejected_elsewhere`, a line record of the picture only waits (`review`) | do not follow: 합격 | in none; strict mark, point (d) |

All three are states of the exits table, so every exit is asked too. The table is 재검 at every exit in all three.

**The smaller points.**

- *S1.* The two assertions of `test_who_stands_behind_the_new_good_after_a_start` are back in the form that holds now. The same person's repeated good is no longer refused with 409. Since round 3c it is an entry like their first one (200), and the wait goes on. The second person's entry names the entry nobody can read (1), not the first person's good (2).
- *S2.* The sentence that every `receivedAt` since `5c7b68e00` is a measured arrival was wrong; it is corrected in section 24 and in `pass_stops.basis`. *Earlier than the arrival:* a watch that read a file only at a second attempt stored the start of the watch, so every release since then stops the pass, which can only be one stop too many. *Later than the arrival:* an uploaded photo got the time when its inspection was made, and a stop is missed only where a hold ended between the start of the upload and that moment. The published version and those before it knew no hold, so none ended before their inspections were made.
- *S2, one way exists, and I built nothing.* The unpublished versions from `13a9e40c9` (2026-12-19, 16:49) to before `35a772bff` (2026-12-20, 11:51) had holds and still stored the later time. If a hold ended there during an upload, the pass of that upload does not meet the stop. No published version is concerned.

New tests of C3: `test_line_dispute_2026_12_24.py` (16 cases: the act and the start; the dispute taken back; settled as 합격; the `review` case; a pass given knowing of the dispute; the first start of an earlier index).

**Every changed expectation of C1 to C3:**

| Test | Before | Now |
| --- | --- | --- |
| `test_differences_kept_beside_the_inspection` `[True-False]`, `[False-True]` | strict marks | pass: 재검, and a manager is asked |
| `test_a_line_objection_and_an_earlier_photo` | strict mark | passes. Its line about the photo asked for `decision: REVIEW`, the hold shown over a standing pass. The pass is taken back now, so the photo has no decision, and the line reads `decision or verdict`. You had this by mail |
| `test_line_join_2026_12_23.py`, line 495 (now 496); ruled by you on 2026-12-24 | `assert recounted == [{rule}]` | `assert recounted == [{rule, own}]`, with `own = recorded(project, first)["fieldAssignment"]["key"]` read before `damage()`. Since J6-4 a record whose assignment names no rule is read by every rule of its model, so the model's present rule is counted again as well. One count more, in the strict direction. Commit `b70f03f28` |
| `with_agreements` in `test_earlier_records_2026_12_24.py` | without the trial state | the call has the new argument `trial`; no expectation changed |
| `act_on` (a helper in `test_history_entries_line_2026_12_24.py`) | always states that the part was checked | sends it again without the statement where the line branch refuses one because there is a photo |
| `test_who_stands_behind_the_new_good_after_a_start` | - | two assertions back (S1) |

### The gate of R117 once more

On the development server, on the processor only, with a load of 8 to 25 from other work. The records come from the published version (`888996cf5`), as in section 24: this time 1,562 records, and the same ones 58 times. Before is `3dc735c86`, now is `0139c5348`; at the large folder both ran side by side, each on its own copy.

| Records of one rule | First start: before | now | of it, one count: before | now | An unchanged start: before | now |
| --- | --- | --- | --- | --- | --- | --- |
| 1,562 | 6.5 to 25 s | 10 to 30 s | 0.1 s | 0.1 s | 0.7 to 0.8 s | 0.7 to 0.9 s |
| 90,596 | 463 s | 465 s | 8.7 s | 9.0 s | 14.4 to 15.1 s | 13.6 to 15.9 s |

| Records of one rule | One confirmation of a photo: before | now | of it, the count now | One confirmation of a line answer: before | now | of it, the count now |
| --- | --- | --- | --- | --- | --- | --- |
| 1,562 | 172 to 381 ms | 177 to 252 ms | 0.6 to 1.0 ms | 68 to 76 ms | 61 to 84 ms | 0.6 to 1.0 ms |
| 90,596 | 192 ms | 212 to 222 ms | 1.1 to 1.8 ms | 76 ms | 74 to 96 ms | 0.8 to 1.2 ms |

These are medians, of 20 confirmations each; at 90,596 records also of 60 line answers for both. **The gate is met:** the count is 1 to 2 ms at both sizes, a confirmation costs about the same in both folders, and the comparison of a start did not become slower with `disputed`.

**A record whose assignment names no rule, in the same measurement (your question).** Newly made folders of the same kind (1,562 records, and 58 times as many: 90,712). The key was taken out of the assignment of 20 line records in the ledger, and a person then decided each of them. Before is `b70f03f28`, now is `26385b7e3`. Medians of 20.

| Records | Rules of the model | One confirmation: before | now | of it, the count: before | now |
| --- | --- | --- | --- | --- | --- |
| 1,562 | 1 | 155 ms | 70 ms | 77 ms | 0.6 ms |
| 90,712 | 1 | **13,574 ms** | 97 ms | 13,399 ms | 1.3 ms |
| 90,712 | 2, half of the records each | not run | 100 ms | not run | 2.1 ms |

Before the repair such a record was far outside the gate: 88 times the small folder. Now it is 1.4 times, and the same as a line record with its rule beside it (104 ms and 70 ms). One case is not in these numbers: a model that came back into service, where a record that leaves a rule is still counted anew.

**Single confirmations waited much longer, and one part of that is not explained.**

- *After a first start, explained and not new.* The repeats that the start took back are returned one by one, each with transactions of its own, and a confirmation then waits for the ledger. In each of six fresh folders one or two of the first five photos took 1.0 to 1.9 s, in three with the version before and in three with this one. In two earlier runs of this head it was 2.8 and 5.4 s; I have no such value of the version before.
- *At 90,596 records, not explained.* With this head one photo took 24 s and one line answer 14 s. The program's stacks two seconds into the 14 s show the answer at `begin immediate`, so it waited for the write lock, and no other thread of the server was writing at that moment. I could not make it happen again: of 23 further photos and 380 further line answers at that folder none reached 1.5 s, and of 360 line answers of the version before neither. That version never showed such a wait there. But its first run after the long queue ended with a line answer of my script that it refused, and in the run beside the 14 s it had already finished the one comparison an upgrade makes, which this head was still making. So I can neither say that this round caused it nor that it did not.
- *The log of a large first start* names `database is locked` three times with both versions: the delivery of notices and mail tries to read while the start holds the ledger, and tries again. With this head `line_answers.recover`, which came with the line branch, is one more such reader.
- *The queue after the first start* still needs long: 1,210 s until the last of about 2,900 repeats was returned, as in section 24.

### Runs

| Run | Head | What | Result |
| --- | --- | --- | --- |
| server | `b532e7b50` | `import backend.team_server`, the three generators, `test_field_tally_2026_12_24.py` | import fine, nothing generated anew, 35 passed |
| server | `b532e7b50` | the two security files the hosted lane leaves out | 7 passed, 1 expected failure |
| server | `b532e7b50`, `8c2a463c5` | the line files, `test_field_evidence.py`, re-check 6 and others | 250 passed, 5 expected failures |
| hosted 51564287840 | `b532e7b50` | list one, 30 files | 901 passed, 41 expected failures, 15 skipped, none failed |
| hosted 51578990625 | `5aee4add6` | list one | 923 passed, 43 expected failures, 15 skipped, none failed |
| hosted 51583336225 | `5aee4add6` | list two, 35 files | 1,246 passed, 3 expected failures, **2 failed**: the two of `test_line_join_2026_12_23.py` above |
| hosted 51591357010 | `4e77b513d` | eight line and count files | 226 passed, 9 expected failures, 1 failed: line 495 above, before your ruling |
| server | before `26385b7e3` | `test_line_join_2026_12_23.py`, `test_field_evidence.py` | 88 passed |
| hosted 51593294100 | `26385b7e3` | list one | 923 passed, 43 expected failures, 15 skipped, none failed |
| server | `26385b7e3` | list three, part b, 13 files | 1,602 passed, **1 failed**: the index over a damaged record, ended by `21c7fae65` |
| server | `26385b7e3` | list three, part c, 11 files | 421 passed, 9 expected failures, none failed |
| server | before `21c7fae65` | `test_v2_operation_trends.py`, `test_field_tally_2026_12_24.py` | 96 passed, 1 failed: the set-up of the new test, corrected in `b5fe81d6f` |
| hosted 51602728617 | `21c7fae65` | list two, and the two files of the row above | 1,344 passed, 3 expected failures, 1 failed: the same set-up |
| server | `b5fe81d6f` | `test_field_tally_2026_12_24.py` | 44 passed |
| hosted 51608573947 | `ae307a32a` | list three, part a, 10 files, and `test_crosscheck_join_3c_2026_12_24.py` | 372 passed, 8 expected failures, none failed |
| server | `ae307a32a` | the three security files the hosted lane leaves out | 8 passed, 2 expected failures |

Three server runs of list three that I stopped myself are not in the table; none had a failure until then.

**What did not run on the last code:** list one and the parts b and c of list three ran at `26385b7e3`. After it only the index and its condition (`21c7fae65`) and one test changed. The two files that concern it ran again. The whole backend suite, the browser journeys and the web checks did not run; no file of `web/` changed.

**Clean-up.** Every process I started on the development server is stopped, and I looked for them by their working folder at the end. That was not so at the end of round 3c, although section 24 said it: one copying script of mine was still there with its helpers (3795172, 3795710, 3795741 to 3795744), and I stopped it by its exact numbers in this round. Once in this round I stopped another of my own test runs than the one I meant (part b instead of c); it ran again from the start. The copies of the tree, the measuring folders and the folder of the earlier writers are deleted. The outputs of the runs are kept on the server under the project's temporary folder. Nothing ran on the Mac except git, small scripts and the two run tools.

## 26. The merge of the batch head `d70dc04fe`

**The merge commit is `63c95293f`.** Its parents are `97e8b455c` (this branch at `7697a0127` and the reviewer's own commit) and `d70dc04fe` (the head of the batch). The common base is `961fd1583`. After the merge come four commits with tests, one that corrects two phrases of the manual (`27f54c311`), and this report. No code of the product was written after the merge, and no expectation of either side was changed to make it pass.

### What the examiner reads first

1. **The batch's code moves files that no receipt names, and I did not change it (your ruling (b), R118).** At a start `live_copies.look` looks into the pass folder of the *live inspections*. A file there that is on no list and in no receipt is compared with the current verdict and moved, if its name carries the number of an inspection of this project (`_lying`, `_strangers`, `_correct`). Two tests of the batch hold that: `test_a_start_finds_the_file_that_is_in_no_list` and `test_a_file_that_is_no_copy_of_its_photo_leaves_the_pass_folder_and_follows_nobody`. My side has no such look, so the two codes do not contradict each other, and I did not have to choose. The files of a *per-verdict copy* without a record are never moved, only shown. The manual now says both, each by its name. If R118 means the live inspections too, that is a change of `live_copies.py`, and yours to decide.
2. The two passages of the manual, with the table of their sentences below.
3. The gate of R117 on the merged tree.

### The conflicts

Two files, one region each. In both the batch's text is the frame.

| File | What stayed | What of mine was brought onto it |
| --- | --- | --- |
| `docs/manual/administrator.md` | the batch's bullets, with its two additional paragraphs (`합격` folder for people only; what could not be confirmed) | the sentences about copies of an earlier version, and the paragraph about per-verdict copies without a record |
| `docs/manual/limits.md` | the batch's item 7 as item 7 | my items 7 to 11 as items 8 to 12 |

Three sentences are not as one of the sides had them:

- `이전 버전에서 만든 사본은 업데이트할 때 한꺼번에 옮기지 않고, 그 사진의 판정이 바뀔 때 옮깁니다.` (batch, from the common base) is not true of either side's code where the copy lies in the pass folder: `list_receipts` puts it on the list at the first start, and the comparison moves it. My sentence stands in its place.
- `기록에는 다른 폴더에 있다고 되어 있거나 기록에 없는 사본이 합격 폴더에 있으면 … 옮깁니다` did not say which copies. It says now that it is those of a live inspection, that they are found by the number in the file name, and that per-verdict copies without a record are not moved.
- My own `이어받은 판정의 원래 판정이 바뀌었거나` gave way to the batch's `이전 버전에서 이어받은 합격이거나`: the first start ends every pass that was carried over, whether or not its source changed.

One sentence is new in `limits.md`, item 8: a pass of a version that did not note the model files is a re-check also when the time is known. That follows from the batch's `model_files_unconfirmed` and my repair of the time together.

### Every sentence about behaviour, and what holds it

| The manual says | Function | Test |
| --- | --- | --- |
| the first start moves an earlier live copy that lies in the pass folder and is no pass now | `live_copies.list_receipts`, `_compare` | `test_copy_folders_follow_2026_12_23.py::test_the_first_start_takes_out_a_pass_of_the_earlier_version_that_is_none_now`, `::test_a_reject_that_had_not_moved_its_file_takes_it_out_at_the_start` |
| one in another folder moves when a person decides the photo again | `live_copies._queue` | `::test_a_file_an_earlier_version_left_in_another_folder_stays_until_somebody_decides`, `::test_an_upgrade_moves_no_earlier_copy_until_its_verdict_changes` |
| a pass carried over from an earlier version becomes a re-check and its live copy leaves the pass folder, once | `carried.end_carried_passes` | `test_crosscheck_paths.py::test_upgrade_that_returns_a_stale_repeat_takes_its_copy_out_of_the_pass_folder_once` |
| a per-verdict copy without a record moves neither at the update nor after a later verdict | `live_copies._unlisted_copies` moves nothing | **new:** `test_manual_earlier_copies_2026_12_25.py::test_a_per_verdict_copy_without_a_receipt_is_shown_and_never_moved` |
| its pass folder is shown as `기록에 없는 합격 사본`; not when the folder was renamed | `live_copies._unlisted_copies`, `_EXPORT` | the same test, both cases |
| a start moves a copy that the record places elsewhere, or a live copy that is on no record, out of the pass folder | `live_copies.look`, `_correct` | `test_copy_folders_follow_2026_12_23.py::test_a_file_that_was_moved_into_the_pass_folder_is_found_there`, `test_join_copy_folders_2026_12_23.py::test_a_start_finds_the_file_that_is_in_no_list` |
| a live copy on no record is found by the inspection number in its name; one of an unknown inspection is only shown | `live_copies._COPY_NAME`, `_unknown_runs` | the same, and `test_copy_folder_mark_2026_12_24.py::test_the_files_of_an_unknown_inspection_are_shown_and_settle_when_they_are_gone` |
| `limits.md` 8: without the time of arrival a model's pass is a re-check; the time in the sample assignment is used | `pass_stops.basis`, `_basis` | `test_earlier_records_2026_12_24.py::test_a_pass_of_the_model_stands_by_the_time_of_its_assignment`, `test_earlier_forms_2026_12_24.py::test_no_other_value_says_when_a_photo_arrived` |
| `limits.md` 8, new: with the time but without the model files it is a re-check | `model_binding.pass_stop` | `test_one_verdict_at_every_exit.py`, the state made by `without_model_files` |
| `limits.md` 9 | as the per-verdict copies above | the same new test |
| `limits.md` 10: a reject taken over from another inspection becomes a re-check when its author takes it back or changes it, never a pass | `carried.stale`, `verdicts.photo` | **new:** `test_manual_earlier_copies_2026_12_25.py::test_a_reject_taken_over_from_another_inspection_ends_with_it_and_leaves_no_pass` |
| `limits.md` 11: an undo brings none of one's own earlier words back | `opinions.reading` | `test_opinions_2026_12_22.py::test_after_an_undo_a_person_has_no_standing_statement`, `test_earlier_forms_2026_12_24.py::test_a_good_after_an_own_undo_is_a_recheck_that_any_reviewer_decides` |
| `limits.md` 12: an entry of a line record that cannot be read: a manager settles the differing pass | `verdicts.line` | `test_history_entries_line_2026_12_24.py::test_what_ends_the_wait_of_a_good_whose_history_cannot_be_read` |

### What git merged by itself

- **`pass_stops.basis`** is the one place where both sides wrote into the same expression: my time of arrival from the assignment, and the batch's `modelFingerprint`. Both are there.
- **Names and keys.** An `ast` walk over the python files that both sides changed finds one name defined twice: `DecisionRecord.handoutStop` in `decision_records.py` (lines 658 and 675, the same type and default). It is so in the base and on both sides; I left it. By hand: `decision_reasons.MESSAGES` has 90 codes of its own and 2 from `INPUT_GUIDANCE`, each once; `pass_stops.CONDITIONS` has 19 conditions, each once, `model_files` right after `line_basis`; `NOT_ASKED` has one entry for each of these 19; `WAYS_OUT` has no key twice.
- **One comment is out of date and not mine:** the head of `live_copies.py` ("A copy of an earlier version has no row in the list. It is not looked for at an upgrade") was true before `list_receipts`. I did not touch the file.
- **Generated files.** Both type files and the assistant's coverage list were made again by their generators at the merge commit: nothing changed.

### The record of a pass, and the reasons in the count (your ruling (c))

- **What judged a photo stays with its record.** New: `test_records_keep_what_judged_2026_12_25.py`. The model files, the designation, the basis of the pass and the time of arrival are the same after a reject, after its undo, after the first start of an update, and after a lost ledger is made again from the inspections; for a line record after a pass, an undo and a reject, each with an update behind it. The writers needed no change.
- **Every reason has its place in the count.** `word()` reads no reason: it reads the sample assignment and what a person said. New in `test_field_tally_2026_12_24.py`: two lists, `NOT_JUDGED` (22 codes: the photo or the request was not judged, so its record has no assignment) and `COUNTED` (70 codes). `test_every_reason_code_has_its_place_in_the_count` fails for a code of `MESSAGES` that is in neither or in both. `test_a_reason_neither_gives_evidence_nor_takes_it_away` puts each of the 92 codes on records of all four streams, without a word, with a good and with a reject, and compares with the same records without a reason. `kept_photo_unused` is among the first, `model_files_unconfirmed` and `model_files_changed` among the second. A photo whose model files are found changed only after it was judged keeps its assignment, so it waits and counts like any other.

### The gate of R117 on the merged tree (your ruling (d))

On the development server, on the processor only, both sides at the same time, each on its own copy, with a load of 32 to 46 from other work (section 25 had 8 to 25). The records come from the published version (`888996cf5`) as before: this time 1,477 records, and the same ones 58 times. Before is `7697a0127` (this branch before the merge), now is `63c95293f`.

| Records of one rule | First start: section 25 | before | now | of it, one count: before | now | An unchanged start: section 25 | before | now |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1,477 (section 25: 1,562) | 10 to 30 s | 14.4 s | 14.0 s | 0.3 s | 0.2 s | 0.7 to 0.9 s | 1.3 s | 1.0 s |
| 85,666 (section 25: 90,596) | 465 s | 471 s | 470 s | 9.0 s | 8.5 s | 13.6 to 15.9 s | 20.6 s | 20.5 s |

| Records of one rule | One confirmation of a photo: section 25 | before | now | of it, the count now | One confirmation of a line answer: section 25 | before | now | of it, the count now |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1,477 | 177 to 252 ms | 233 to 273 ms | 225 to 272 ms | 1.0 to 1.1 ms | 61 to 84 ms | 102 to 122 ms | 104 to 127 ms | 1.3 ms |
| 85,666 | 212 to 222 ms | 291 ms | 285 ms | 1.3 ms | 74 to 96 ms | 131 ms | 134 ms | 1.2 ms |

Medians of 20 confirmations each. **The gate is met:** at 58 times the records a confirmation costs 1.0 to 1.3 times as much, and the count in it stays at 1 to 2 ms. The merge made nothing slower; everything took longer than in section 25 on both sides alike, which is the load of the server. The large folder needs 1,440 s after the first start until its last repeat is returned, with both versions.

*A mistake of mine in this measurement:* the first round of it is thrown away. I had copied two of the four folders after their own paths were written into them, so the version before worked partly in the folders of the version now. I saw it because it refused the first line answer of the script (`revision_conflict`). The numbers above are from four new folders whose paths I compared.

### New tests and one repair of the text

| Commit | What |
| --- | --- |
| `21879c2c8` | every reason code has its place in the count; no reason gives evidence or takes it away |
| `dd6609107` | a record that is written anew keeps what judged it (photo and line) |
| `59ba56e33` | a per-verdict copy of an earlier version without a record is shown and never moved |
| `601e96f5e` | a reject taken over from another inspection ends with that reject and leaves no pass |
| `27f54c311` | the manual only: two phrases of mine stood in the quotation marks that are for words of the screen (a title of the manual, and `_복사`). `manualPhrases.test.ts` found it in the first web run; one of the two is as old as `bcc32e92d` (round 3c), because the web checks did not run in rounds 3c and 3d |

### Marks

`count-marks.py` on the merge commit. Against the batch head `d70dc04fe`: re-check 6 has six marks fewer (J6-1, J6-4, J6-5, J6-6, J6-7, J6-8, all from round 3d), and `test_crosscheck_join_3c_2026_12_24.py` has one more, the reviewer's own on the two cases of R190. Against `97e8b455c`: only what the batch brought or took off itself. The merge took no mark off, and the later commits touch none.

### One wait of 60 seconds ran out, explained: a fault of the test's own helper

`backend/tests/test_unreadable_files_2026_12_24.py::test_a_receiver_that_answers_nothing_does_not_keep_the_project_from_starting` failed once, in hosted 51636160817 (three processes on four cores). It is not the case you have with fx-flaky-2, and its limit is not the cause: this test sets `CORRECTION_SECONDS` to 3.

- **The cause.** `damaged_ledger` gives the ledger back with `write_bytes`, in place, while the server runs. That empties the file first and writes it after. If the server opens it in between, it finds an empty database, which is a valid one, and lays out its tables. The project starts, but the list of the copied files is empty, so nothing knows that the file has to go back to the pass folder. It stays in `재검`, and the test waits in vain.
- **Shown by a run.** With the moment between the two steps made 0.05 s long, one of four runs on the server ended exactly so: started after 1.1 s instead of about 4.3 s, `copy_files` empty, the file in `재검` after 75 s. The hosted log has the same order of messages, and the project did start there.
- **How rare it is.** 147 repeats on the server with the helper as it is all passed (75 beside other work, 72 held to two processor cores). In one of the 72 the project also started after 1.1 s, so the server had met the same moment; there the file found its way back.
- **What it means.** The error is on the safe side: a pass is missing from the pass folder, never the other way. Somebody who writes a kept ledger over the damaged one by hand while the server runs can meet the same moment; whether the product's own restore can, I did not look into. I changed neither the test nor the product. The repair is in the helper: write the kept bytes beside the ledger and put them in its place with `os.replace`.
- **For fx-flaky-2.** `test_one_project_keeps_no_page_from_everybody[ledger-at a start]` gives the ledger back with the same helper, and its last wait asks for the same two things. It may well be the same cause; I did not run that case for it.

### Runs

| Run | Head | What | Result |
| --- | --- | --- | --- |
| server | `63c95293f` | import of the team server, the three generators | nothing generated anew |
| server | `63c95293f` | `test_one_verdict_at_every_exit.py`, whole | 228 passed, 31 expected failures, none failed |
| server | `63c95293f` | `test_earlier_records`, `test_earlier_forms`, `test_crosscheck_join_3c`, `test_field_tally` | 256 passed, 2 expected failures |
| hosted 51624810383 | `63c95293f` | list one, 30 files | 971 passed, 48 expected failures, 15 skipped, none failed |
| server | `63c95293f` and the new tests | the five files `test_review_security_third*` that the hosted lane leaves out | 17 passed, 2 expected failures |
| server | `59ba56e33` | list three, part b, 13 files | 1,613 passed, none failed |
| hosted 51630937998 | `601e96f5e` | the 43 test files of the batch's side that are in none of my lists: copies, model files, stops of a watch, speed, regions, allowed folders | 1,059 passed, 7 expected failures, 2 skipped, none failed |
| hosted 51635659028 | `601e96f5e` | web: types, lint, unit tests, build | **1 failed**: the two phrases of the manual, repaired in `27f54c311` |
| hosted 51636160817 | `601e96f5e` | list two, 37 files | 1,438 passed, 5 expected failures, **1 failed**: the wait of 60 seconds above |
| hosted 51641552933 | `27f54c311` | list three, parts a and c, and the two new files | 897 passed, 19 expected failures, none failed |
| hosted 51646219976 | `27f54c311` | web, once more | all four steps passed |
| hosted 51647520098 | `27f54c311` | the browser journeys against a team server (`web/e2e-team`), all | 100 passed, 3 skipped, none failed |
| hosted 51650482577 | `27f54c311` | `test_unreadable_files_2026_12_24.py`, whole, in one process | 41 passed, none failed |
| server | each before its commit | the new tests | the first two attempts at the test over all codes failed by its own mistakes (it asked for a good that its records did not support, then doubled a number that is a yes or no); the rest passed at once |

**What did not run.** The whole backend suite on the merged tree; the browser lanes `web/e2e` and `web/e2e-http` (my side changes no file of `web/`); no test on a graphics card. The withheld files named after deletion, return and the assistant's door are not in this tree.

**Not in this merge, as you ruled:** R184, R190 and the other late additions.

**Clean-up.** At the end no process of mine ran on the development server; I looked by their working folder and by name. The six copies of the tree and the measuring folder are deleted. The outputs of the runs are kept in the project's temporary folder there, those of the measurement under `gate26`. On the Mac ran only git, small scripts and the two run tools.


## 27. The count asks what the model answered (R208); a second person's reject holds a pass (R220, R228)

### What was wrong

The model calls a photo good, and its files are written while it judges. The verdict then becomes a re-check, which is right. The sample assignment asked for the answer of the model only after that, and for classification and anomaly it read the changed verdict: "would not pass". When a person rejected the part, the count said one caught defect instead of one missed defect. A caught defect is evidence that opens the automatic pass. No pass left by it: the photo itself always went to a person.

The examiner showed two such places. Going through every place that changes a good of the model, I found three more of the same kind (a withdrawn permission, a suspected capture fault, a learned enhancement). I found a second kind as well: where automatic pass is open, a pass that a hold took back was counted neither as a miss nor as a catch.

### The rule in the code

- **The answer is taken once.** `field_evidence.model_answer` is asked directly after the model answered, in `inspection.work` and in `line_inference.evaluate`. The result keeps it as `modelWouldPass`. The sample assignment, the record, the trend and the comparison with later photos read that value. A record of an earlier version has no such value; for it alone the old derivation from its verdict and its assignment stays.
- **Two holds sit inside the prediction itself** (`suspected_capture_fault`, `learned_enhancement_requires_review`). They note a good of the model before they take it back (`field_evidence.keep_answer`).
- **Credit needs proven files.** Where the files changed around the judging and their digest before and after is not the same, the assignment says `filesUnproven`. Such a photo gives no confirmed good and no caught defect, in any stream. A missed defect counts all the same (`field_evidence.word`).
- **A pass that a hold took back is noted** as `passWithheld`, as the line already did for a pass that was not handed over. A later reject says what the reject of a pass that went out says: `observedPassMiss`, which closes the automatic pass.
- **The photo keeps its reason.** A good that was taken back before the draw keeps the reason it was taken back for, and is no pass candidate (`heldModelGood` false), as before.
- `modelWouldPass` is not in the answers of the photo list or of the single prediction, and not in the fingerprint of the evidence. A photo judged again is the same evidence as before the update.

### Every place that changes a good of the model

"Held" means that automatic pass is not open yet, "open" that it is. Each entry is what one **reject** by a person adds, then what one **good** by a person adds.

| Place | Before | Now | What a person's good gives, and why | Test (`test_answer_of_the_model_2026_12_25.py`) |
| --- | --- | --- | --- | --- |
| Folder and live: files written while judging, the same bytes (`changed_evidence`) | held: caught 1. Open: nothing | held: missed 1. Open: `observedPassMiss` | one confirmed good: the digest before and after is the same, so these files judged it | `…judged_while_the_files_changed_is_a_miss`, `…only_for_files_that_are_proven`, `…the_files_took_back…`, `…in_a_live_inspection` |
| Folder and live: other bytes (`model_files_changed`) | held: caught 1. Open: nothing | held: missed 1. Open: `observedPassMiss` and missed 1 | nothing: the digests differ, so nobody can say which files judged it. Before: one confirmed good | the same |
| Folder and live: a stop recorded after the judging and before the result is stored | the same as the row above | the same as the row above | nothing: the comparison after the judging was made by whoever recorded the stop, and it found other files | the same; live: by the same function, not by a run |
| Folder and live: a **reject** of the model, files not proven | caught 1 when a person confirms it | nothing | not a good of the model. It is here because a catch is credit too. With the same bytes it stays caught 1 | `…a_confirmed_reject_of_the_model…` |
| The permission for automatic pass was withdrawn meanwhile (`automatic_pass_override_revoked`) | caught 1 | missed 1 | one confirmed good: the files did not change | `…permission_that_was_withdrawn…` |
| Anomaly: the picture looks like a capture fault | caught 1 | missed 1 | one confirmed good: the files did not change | `…capture_fault…` (good, and good held) |
| A model behind a learned enhancement | caught 1 | missed 1 | one confirmed good: the files did not change | `…learned_enhancement…` |
| A place of the picture is hidden from the model, before the draw (`inspection_region._hold`) | missed 1 | unchanged | one confirmed good | it was right: the hold says itself that it holds a good |
| Folder and live, after the draw, automatic pass open: hidden region, changed region, held criterion, an earlier word of a person on the picture | nothing | `observedPassMiss` | one confirmed good | `…a_hold_after_the_draw…` (hidden region) |
| Folder and live without an assignment: another operating model, another good label, another pass rule | nothing | nothing | nothing: no sample, no evidence. The record and the trend now say that the model had passed it; before they said it had not | `…no_reader_derives_the_answer…` |
| The files had changed before the judging (`model_binding.Changed`) | nothing | nothing | nothing: the model said nothing | unchanged |
| Line: files written while judging | open: nothing. Held: missed 1 | open: `observedPassMiss`, and missed 1 where the files are not proven. Held: missed 1 | the same bytes: one confirmed good. Otherwise nothing; before: one confirmed good | `…the_same_on_the_line` |
| Line: a stop recorded before the record is stored | the same | the same | nothing | the same |
| Line, after the draw, automatic pass open: hidden or changed region, held criterion, another model, rule or label, a reject of the same picture that makes the answer 재검 | nothing | `observedPassMiss` | one confirmed good | by the same two lines as the row before last; not each by a run |
| Line, automatic pass open: the answer repeats a person's reject of the same evidence (불합격), and a person rejects the record as well | nothing | nothing in `955129414`; `observedPassMiss` since the commit of P2 (section 28) | not tried | `…repeats_a_persons_reject…` (on the line, in a folder) |
| Folder, live and line, a project whose good label has to be named first (`normal_label_required`, set inside the prediction) | nothing | nothing | nothing: such a photo gets no assignment. The good is not noted there, and nobody reads it | by reading |
| Line: not delivered, not released, late, capture not proven | `observedPassMiss` | unchanged | as before | the existing tests of the line |
| A photo judged again (another inspection, a resend under a new key) | as its own judging says | as its own judging says | it joins the unit of the same picture. If a photo of the unit that somebody confirmed has unproven files, the unit gives no credit. A reject of the model on unproven files that nobody confirmed is no observation yet: the catch of another photo of the unit counts until somebody confirms it (the examiner's run: caught 1, then 0) | `…only_takes_away` for one photo |
| A decision carried from another inspection | nothing | nothing | nothing: a repeated decision is never evidence. The answer of the model stays with the record | unchanged |
| Comparison of models and evaluation of a candidate (`training_options`, `field_learning`) | not read by the count | unchanged | not read by the count | see "Left as it is" |

The column "Before" is about classification and anomaly for the first four rows. For detection and segmentation the miss was counted before too, because their answer was read from the regions; there the photo showed `pass_candidate_held` in place of the changed files, and shows the changed files now. "Before" is shown by a run on the batch head for the changed files, the stop, the confirmed reject, the withdrawn permission, the hold after the draw, the live inspection and the line. For the capture fault and the learned enhancement it is by reading.

### One place for the answer of the model, and how the held pass candidate comes onto it

- **What the model answered** is asked in one place, `field_evidence.model_answer`, and the count gets it as `wouldPass` of the assignment. **What became of it** is on the assignment as well: `automaticPass` (it went out as a pass), `passWithheld` (a hold took it back; `withheld()` writes it for folder and live, `line_answers` and `record_line` for the line) and `filesUnproven`. `word()` turns the four into what the count reads, and nothing after it asks for a verdict. `field_tally` keeps the parts of `word()` and `summarize` adds them up, so a rule in `word()` holds for both.
- **`_held_candidate`, `heldMiss` and `heldPending`** of rc-line-1 (`8161885e4`, read, neither copied nor merged) belong there too. They stand in `summarize` today, where the kept parts would not see them. They say one thing: a good of the model that did not go out waits for a person like any held candidate, although its draw said "unsampled". In `word()` that is one line: a photo with `stream` "unsampled", `wouldPass` and not `_model_passed(a)` is given the stream "held". Its reject is then in `missed` (`heldMiss`), its waiting in `firstPending` and before every later catch (`heldPending`), with no new field in the kept parts.
- **The number that is ruled.** The second photo of `test_a_reject_of_a_pass_the_line_was_not_given_is_a_miss_of_that_pass[unsampled]` becomes `missed` 1 by that line, and the withheld one stays at `missed` 0 and `observedPassMiss` 1. Tried on a copy on the server with `test_field_tally`, `test_field_evidence` and the new cases: 219 passed, and that one expectation (`missed` 0) is the only one that fails. My commit does not change the number.
- **For its author.** The condition has to be `_model_passed`, not `automaticPass` alone, or the withheld pass is in `missed` too. A confirmed good of such a photo would count in a re-entry period (`complete_good`), which `8161885e4` does not allow. And a test should show that a start makes the parts of an earlier version again.

**Which readers read which number**

| Reader | `missed` | `observedPassMiss` |
| --- | --- | --- |
| the bound that opens automatic pass (`permission`: defects = `caught` + `missed`) | yes: one more miss raises the bound and the number of defects still needed | no |
| the stop (`stop_reason`) | only once `observedPassMiss` is set, for the bound within its own sample | yes: without it a miss stops nothing by itself. `unmeasuredPassMiss` with it: more reviews do not clear the stop |
| the return of a model (`reentry_pending`, `reentry_facts`) | yes | no |
| the rules of the same model (`_announce`, the stops of other rules) | no | yes |
| the notice of a missed defect (`_announce`) | neither: it reads `wouldPass` and `_model_passed` of the photo; whether it is the first one, `observedPassMiss` | |
| screens, reports and the forecast | yes, as `independentMisses` | the evidence page receives it |

So a reject of a held candidate raises the bound that opens the automatic pass. A reject of a pass that a hold took back closes it at once.

- **The order.** The batch head is `7fe50fea4` now, and rc-line-1 goes into the batch first. This round stands on `51d846fe4` and I have not merged rc-line-1. In the coordinator's trial merge `field_evidence.py` is the one file with a conflict. The ruling for that merge: nothing adds `missed` and `observedPassMiss`. Outside the sample a record sets one of the two only; a photo drawn for the audit, a defect under a drift hold and a defect on an unproven photo set both.

### R220: is an earlier record a pass while a defect opinion counts?

Asked by the author of the return: rule 12 of `verdicts.py` says this cannot be. I asked the whole corpus (87,374 photo records and 18,107 line records, counted with their number; the records marked as damaged say nothing and are left out) on `cf73b7300`, with the two-person check as the record has it, forced on and forced off. The opinions were read twice: from the row of the ledger as that version left it, and from the inspection of the photo.

| Two-person check | Shown as a pass, and the **ledger row** says a defect opinion counts | Shown as a pass, and the **inspection** says so |
| --- | --- | --- |
| as the record has it | **50** photos, all `2026-12-22-settlement`, check off | 0 |
| forced on | 0 | 0 |
| forced off | 202: 118 of `2026-12-22-settlement` (the 50 are among them) and the 84 of the next column | **84** photos: 14 forms, 6 each |

No line record is among them. So there are two different things behind the question.

**First: 50 passes that are right, and rows that cannot show it.** That one version left out of its ledger rows what its inspections hold: how a statement was made and what it says of the part (`via`, `opinion`), and what an undo took back. Read alone, such a row has no second good in it.

| History (check off) | Records | Ledger row | Inspection | Rule that decides |
| --- | --- | --- | --- | --- |
| first NG; second OK; manager settles | 15 | a defect opinion counts | none counts | 2: second and the manager said good after the reject |
| the same, the manager undoes and settles again | 9 | counts | none | 2: the same two people |
| first OK; second NG; first OK; manager settles | 9 | counts | none | 2: first and the manager, both after the reject |
| first NG; second disagrees without a verdict; third OK; manager settles | 9 | counts | none | 2: third and the manager |
| repeats another; second OK; the first person takes the original back; second OK | 8 | counts | none | 5: see below |

- By the written rules all 50 are passes, and `opinions.defect_opinion_stands` is right about what it is given. What is wrong is the row. **I did not change the rows and did not make their reading milder.** With the check on, all 50 are a re-check by what the row says; completed rows would make passes of those that two people stand behind. The task was that nothing becomes more favourable to a pass, so that is the coordinator's decision. A start of this version does not write them again (`carried._records` compares the number of entries and not what they say).
- **The last history.** The undo in it is no undo of a person on this photo. The server took back the repeated decision after its original was taken back (rule 5), and wrote that as a `return`. Nobody rejected this photo, and second's own good was stated after it. The row does not say what the entry was, and it is read as a possible reject for that. A return that gives "a defect opinion" as its reason would say something untrue about these 8 photos, and about the other 42 as well.
- **For the return:** ask the inspection and not the row (`photo_history.History.actions()` with `opinions.with_agreements`), or ask `decision_records.reject_agreed`. Both say no for the 50.

**Second: 84 passes that rule 12 forbids.** First rejects. Second agrees with that reject in the two-person check. First then changes their mind and says good. The agreement stands in the catalogue only, and the verdict of the photo is derived from its history, which does not hold it. While the check is on, the photo waits for its second person. **When the check is switched off it was a pass at every exit, on one good against one reject.** This is not about old records alone: the same three steps through the routes of this version gave the same pass.

**The repair, `6435485c3`.** One question, `decision_records.reject_agreed`: is this a person's pass on a photo that was rejected before, where a second person agreed with that reject and their opinion still counts? It is asked with the check on or off by:

- the conditions of a stored pass (lists, search, export, files, notices, trends, the change watch) and the conditions of the photo (`pass_stops`: rows, results file, report, copies);
- the totals of the inspection, of the day and of the trends, and the filters;
- the work list: the photo is there for whoever can end it, not for the person whose good it is already, and it can be decided again without a correction;
- the evidence for automatic passes: such a good is no confirmed good. The recount runs once after the update for a project that has second answers.

It ends as every defect opinion does: second says good, or two other people have said good since. The reason shown is `conflicting_decisions`. The page of the evidence counts such a photo among those that wait for a second person, with the check off too. The rows of the 50 are not held by it.

**The verdict of no record changes with its own check setting**: with the check on these 84 were a re-check before and are one now. No entry of the list of differences (`LISTED`) changed.

**The tests** (`backend/tests/test_second_reject_holds_2026_12_25.py`, 57 cases). `test_no_photo_of_the_corpus_is_a_pass_while_a_defect_opinion_counts` asks it of the whole corpus, for every version and all three settings; it is the one to keep where the corpus arrives. The 84 real records and the 50 rows are each a case with their numbers, and one record is made through the routes and asked at every exit, count and filter.

| Part of the repair taken out | Cases that fail |
| --- | --- |
| the condition of the ledger's stored pass | 18: the corpus with the check off (14 forms), the 84 records, the exits, the trends and the filter of the search |
| the condition of the photo | 2: the exits, a new decision on the photo |
| the totals and the filters of the inspection | 2: the totals, the filter |
| the totals of the day | 1 |
| the trends | 1 |
| the work list | 2: the photo is in the list, and for whom |
| the evidence: no receipt; no recount with the check off; no recount after an update; not "waiting for a person" | 1 each: no evidence for automatic passes |
| the photo can be decided again; the photo offers it | 1 each: it ends when the second person says good |

The case of the 50 rows fails with none of them: it holds the other side, that right passes stay.

### R228: an agreement with a reject that carries no verdict of its own

**It does not show on this head, and nothing is changed for it.** `review_claims.consents` has accepted such an agreement since R115 when it has exactly the form that the versions until 2026-12-19 wrote (`earlier_answer`). `opinions._answers` therefore yields it, and it is that person's defect opinion, placed as late as it can have come.

| Form | Agreements with a reject, without a verdict of their own (check on) | Not yielded | Read as 불합격 now | Read as 재검 now (of them shown as a pass then) | Read as 합격 now |
| --- | --- | --- | --- | --- | --- |
| 2026-12-03, 12-05, 12-09, 12-11 | 64 each | 0 | 47 each | 17 each (15) | 0 |
| 2026-12-13 | 67 | 0 | 50 | 17 (15) | 0 |
| 2026-12-17 (published) | 72 | 0 | 52 | 20 (18) | 0 |
| 2026-12-18 | 72 | 0 | 52 | 20 (17) | 0 |
| 2026-12-19 | 72 | 0 | 48 | 24 (12) | 0 |
| together | 539 | 0 | 390 | 149 (122) | 0 |

- With the check forced off the readings are the same since the repair of R220. Before it, the 48 records "first NG; second agrees; first OK" among them were passes with the check off.
- The six records of the examiner are "first NG; second agrees; the first undoes", three of 2026-12-17 and three of 2026-12-18. They were shown as a pass by their version. Here they are a re-check with the check on and off, with the reason `legacy_history`: what an earlier version's undo left standing is never a pass (`verdicts`, kind `legacy`). The second person's defect opinion counts on them as well.
- **The tests that hold it:** `test_earlier_records_2026_12_24.py::test_the_verdict_is_the_one_that_was_shown_or_its_difference_is_listed` for the verdict, and `test_second_reject_holds_2026_12_25.py::test_the_history_that_was_a_pass_with_the_check_off` for the opinion (48 of its 84 records carry such an agreement).

**What becomes of a kept answer against a pass that `second_check_matches` does not accept.** The corpus has 2,398 answers against passing on photos: 1,034 agreements with a reject and 1,364 disagreements with a pass. All of them are accepted, and all are counted while nobody ended them. **No row below has a record in the corpus.** So I changed one thing at a time in real records and read them with the same function.

| Condition that fails | Records in the corpus | A disagreement with a pass, kept beside the history alone (before `8c7e74bda`): check on / off | An agreement with a reject, and the first person then says good: check on / off |
| --- | --- | --- | --- |
| second's name missing or empty | 0 | held as unclear / **dropped, 합격** | dropped, waits for its second person / **dropped, 합격** |
| the two names are equal after trimming | 0 | the same | the same |
| no verdict, in a form no version wrote | 0 | re-check as unanswered / **dropped, 합격** | the same |
| no verdict, in the form of a trial inspection (the inspection itself is none) | 0 | re-check as unanswered / **dropped, 합격** | the same |
| the action is neither of the two | 0 | held as unclear / **dropped, 합격** | the same |
| `kind`, `source`, `id`, `item`, `run`, photo, decision or first reviewer is another one | 0 each | held as unclear / **dropped, 합격** | the same |
| answered before the decision, or a time without zone or that cannot be read | 0 | held as unclear / **dropped, 합격** | the same |
| the answer is no object | 0 | held as unclear by `inspection_check_outcome` (by reading) / **dropped, 합격** | the same |

- Every version since `8c7e74bda` (2026-12-18) writes a disagreement into the history of the photo too. There every row counts it as a word against the pass, whatever became of the kept answer.
- When the first person takes the reject back by an undo, the photo is a re-check in every row, because an undo brings no pass back.
- 138 more answers belong to an entry whose meaning an earlier version did not keep (`legacy`): 98 agreements and 40 disagreements. These photos read 재검 (79) or 불합격 (59), none 합격.
- **For the coordinator's ruling:** every row with the check **off** drops a word against passing and shows 합격, with 0 records in the corpus. In normal use no version wrote such an answer; it would come from a damaged or changed catalogue. An agreement with a reject on a photo of a real trial inspection, in the form until 2026-12-19, is dropped as well (`earlier_answer` leaves that form out); the corpus has none, and a trial hands out no pass. I repaired none of these rows.

### Left as it is

- **Comparison of models and evaluation of a candidate** (`training_options.model_verdict`, `pass_candidate` and `answer`, `field_learning._at_threshold`). A defect behind a suspected capture fault is not counted as missed there. The count of the field evidence does not read these functions. A change would alter stored evaluations, so it is for the coordinator to decide.
- **The line's reason.** While automatic pass is held, a photo whose files changed shows `pass_candidate_held` instead of the changed files. It did so before; the count is right in both cases.
- **Reasons that go before all others** (`unverifiable_inputs`, for one) still replace the reason of the changed files on the photo.
- **Assignments written before this repair** keep the value they were written with. The answer of the model was not kept then, so nobody can correct them.

### The new tests, and what each one fails on

`backend/tests/test_answer_of_the_model_2026_12_25.py`, 48 cases. I took the repair apart on a copy on the development server: one part out at a time, the cases that can see it run again.

| Part of the repair taken out | Cases that fail |
| --- | --- |
| the sample asks the answer that was taken once (it asks the verdict again) | 15: the reject of a good judged while the files changed (9), in a live inspection (2), the withdrawn permission, the capture fault (2), and with automatic pass open and the same bytes the pass that was taken back |
| files that are not proven give no credit | 18 of 27: a person's good (2), a confirmed reject of the model (2), a pass taken back (2), the line (4), the rule by itself (8) |
| a stop recorded after the judging counts as "not proven" | 3: a person's good, a confirmed reject of the model, a pass taken back |
| a pass taken back is noted, folder and live | 4: taken back by the files (3), a hold after the draw |
| a pass taken back is noted, line | 4 of 6: the same bytes and other bytes, a person's reject and a person's good |
| the line says that the files are not proven | 4 of 6: other bytes, and a stop recorded later |
| the two holds of the prediction note the good first | 3 of 5: the capture fault (2), the learned enhancement on a good |
| the photo keeps the reason it was taken back for | 12: the reject of a good judged while the files changed (9), the withdrawn permission, the capture fault (2) |
| the record keeps the answer | 1: no reader derives it again |
| the answer is not part of the evidence's fingerprint | 1: the fingerprint is the same with and without the answer |
| the photo list does not show the answer | 3: the reject of a good judged while the files changed, classification |

39 of the 48 cases fail with at least one part taken out. The other 9 pass with each of them out, because they hold the other side: an unchanged model counts as before; a photo whose files were written again with the same bytes gives a person's good and a confirmed reject of the model as before; a miss counts for unproven files too; a learned enhancement turns no reject and no re-check of the model into a good.

With the whole repair taken out (the product of the batch head `51d846fe4`), 41 of the 48 cases fail and 7 pass. Five of the 41 (capture fault, learned enhancement) fail there only because the function they ask does not exist; for them the single parts above are the proof.

**No existing expectation changed.** Two lists of the keys of an assignment name the new key `filesUnproven` (`test_history_entries_2026_12_24.py`, `test_field_tally_2026_12_24.py`), so that their checks of every value cover it as well. The test that compares the first list with what is written draws one more photo for it. The tests of the model files needed nothing.

### Open, with strict marks: R211

`backend/tests/test_waiting_passes_have_a_place_2026_12_25.py`, a commit of its own, tests only. A photo whose row says re-check is still counted or listed by the stored word in these places. 18 cases, each a strict expected failure; I read what each one gives today.

| What is asserted | a person's pass given after a reject of the same picture | a person's pass, a reject nobody can link to its photo | a model's pass held by the drift watch |
| --- | --- | --- | --- |
| today's inspections on the overview count it as waiting | mark | mark | mark |
| the number to do on the overview counts it | mark | mark | mark |
| the page of today has it | mark | mark | mark |
| it is in the work list of the manager, with its reason | mark | mark | mark |
| it is in the work list of somebody who can end the state | mark | mark | mark |
| the totals that the assistant receives | mark | mark | mark |

All 18 fail for the reason they name: the count says one pass and nothing waiting, or the list is empty.

**Can the work lists be built now, without the condition kept with the records?** In part. This is by reading; nothing is built.

- **A person's pass against a reject of the same picture: yes, about 60 lines in `review_queue.py` and its tests.** The ledger has an index of the decisions by picture (`photo_decisions`, `line_words`, `deleted_words`), so the few passes concerned can be selected, asked with `pass_stops.Stops.reason` and listed with their reason, as a record with an unreadable history is today.
- **It is not "the list only, no count".** The page of today makes its numbers from the same rows (`review_queue.entries`), so they would follow at once. The number to do on the overview, today's inspections and the totals of the inspection would still say nothing waits, until point (d).
- **A reject nobody can link: no.** It holds every pass of the project. Each read of the list would have to judge every pass and would list them all. Until point (d) the one entry that helps is the reject itself, which the operation status names already.
- **A model's pass held by a watch: no.** Every pass would have to be asked at each read; that is what point (d) keeps with the records.

### Runs

"First form" is the product before its last correction: the hosted run found that a hand-made assignment without `automaticPass` stopped `record_line` and the folder inspection with a `KeyError`. `955129414` reads it with a default; for every assignment that `assign` writes the two are the same.

| Run | Head | What | Result |
| --- | --- | --- | --- |
| server | first form | the 48 new cases, in two parts | 15 passed and 33 passed |
| server | first form, one part of the repair out at a time | the new cases that see it, 11 rounds | the table above |
| server | first form, with the product of `51d846fe4` | the 48 new cases | 41 failed, 7 passed |
| server | first form | the five files `test_review_security_third*` that the hosted lane leaves out | 17 passed, 2 expected failures |
| server | first form | the marks of R211 | 13 strict expected failures; then without the marks 13 and 6 failures, each read (the later version of the file has 18 cases) |
| server | before the first form | 13 files of the count and the model files | stopped by me after 390 passed, none failed: the hosted lane ran the same files |
| server | first form | the contract files `test_crosscheck_join_3c`, `test_line_dispute`; the model files (`test_model_binding`, `test_model_files_at_a_start`, `test_model_fingerprint`); `test_field_evidence`, `test_records_keep_what_judged`; the marks of R211 | 95 passed, 20 expected failures (18 of them the marks) |
| server | first form | `test_field_tally`, `test_crosscheck_perf_round2` and `round3` | 209 passed, 2 expected failures |
| server | first form | the third contract file, `test_one_verdict_at_every_exit.py`, in three parts | 228 passed, 31 expected failures, as in section 26 |
| hosted 51662957783 | first form | 55 files: the count, copies, drift, regions, earlier records, re-checks 2 to 6 | 1,987 passed, 36 expected failures, 17 skipped, **3 failed**: two by the `KeyError` above, one because the list of written keys had to draw a photo with the new key. All three repaired in `955129414` |
| server | `cf73b7300` | the three repaired cases with the cases of the line and of a pass taken back | 14 passed |
| hosted 51672092687 | `cf73b7300` | 14 files: the count, the model files, the three contract files, `test_crosscheck_mutation`, the new cases, the marks of R211 | 611 passed, 51 expected failures (18 of them the marks), none failed |
| server | `cf73b7300` | 7 files: line capture, commissioning, inference, passes not released, pass stop; settled agreement; missed count | 129 passed |
| hosted 51676069561 | `cf73b7300` | 31 files: line answers, prerequisites, joins, notices, operating model, regions, reviews, trends | 1,440 passed, 3 skipped, none failed |
| server | `cf73b7300` with the one line above, on a copy | `test_field_tally`, `test_field_evidence`, the new cases | 219 passed, 1 failed: the number that is ruled |
| server | `cf73b7300` | the corpus for R220 | the first table of R220 |
| server | R220 before its last correction (two lines that ask an agreed pass once more, taken out as nothing can reach them) | `test_one_verdict_at_every_exit` and the 57 new cases of R220 | 285 passed, 31 expected failures, as before |
| server | the same | 11 files: the corpus of earlier records, opinions, second opinions, joins, settled agreement, one file that the hosted lane leaves out | 469 passed |
| server | the same | 10 files: the marks of R211, the 48 cases of R208, merges, re-checks, label quality | 126 passed, 20 expected failures (18 of them the marks) |
| server | `6435485c3` | the 57 new cases of R220, one part of the repair out at a time, 12 rounds | the table of R220 |
| server | `6435485c3` | the new cases, `test_review_claims`, `test_second_check_draw`; `test_settled_agreement`, `test_second_opinion_in_review` | 75 passed and 27 passed |
| server | `6435485c3` | the corpus for R228 | the tables of R228 |
| hosted 51682802620 | `6435485c3` | 60 files: verdicts, counts, trends, copies, notices, reports, lines, the enumeration of verdicts, re-checks | 3,697 passed, 34 expected failures, 18 skipped, none failed |
| hosted 51690247794 | `6435485c3` | the exits table, the corpus of earlier records, opinions, joins, the 48 cases of R208, the marks of R211 | 567 passed, 49 expected failures (18 of them the marks), none failed |
| server | before the first form | the new tests, first attempt | 35 failed by mistakes of the tests themselves (unknown inputs, a missing folder). It also showed that a photo with a reason that goes before all others was named a pass candidate; that is repaired |

**What did not run.** The whole backend suite; the 55 files of the first hosted run once more on `cf73b7300` (of them the count's files and the three repaired cases ran again); the web and browser lanes (no file of `web/` changed and the list of fields of the API is the same); a real model on a graphics card. How often files of a model are written during judging in practice is not measured.

**Clean-up.** No process of mine is left on the development server, and my copies of the tree there are deleted. The outputs of the runs are kept in the project's temporary folder. On the Mac ran only git, small scripts that read files, and the two run tools.

## 28. An answer that nobody can read holds the pass with the check off too (R239); the same picture elsewhere; a repeated reject on the line; the call for the return; R240

Four commits of the product: `d429610c4` (R239), `b8ff16001` (the same picture elsewhere, P1), `3efebd7ad` (the repeated reject on the line, P2) and `eaf434a54` (two errors of `d429610c4`, and two expectations). `b91ed396b` holds the texts (P4).

### R239: what was wrong and the rule

The two-person check keeps what the second person answered. Every row of the table of R228 in section 27 said the same: with the check on, an answer that cannot be matched with its decision leaves the photo a re-check; switched off, the answer was left out and the photo was a pass. **The reading with the check off is now the reading with the check on, row by row**, with the same reason (`record_unmatched` or `second_check_pending`), and it ends the same way.

- **One question, `decision_records.unclear_answer`**, asked only while the check is off, for a person's pass on an inspected photo. `opinions._unclear` finds the answers: `second_check_matches` does not accept it, or it accepts a different opinion in a form that no version wrote and the history holds no later word of its author. Then the record is read as with the check on, and what that says is the reason.
- **How it ends:** two people have said good after the last such answer. That is a new decision and a second person, as with the check on. One more good of the same person is not enough.
- `decision_records.held_by_answer` puts the two holds by a kept answer together: `reject_agreed` (R220) first, then `unclear_answer`. Every place that asked `reject_agreed` in `6435485c3` asks it now, so nothing new had to be connected: stored passes, the photo, the totals of the inspection, of the day and of the trends, the work list, the evidence for automatic passes, and the new decision on the photo.
- **The candidates** for the queries were passes with a reject in their history. A damaged answer can belong to a pass that nobody rejected, so they are now a person's passes about which an answer is kept (`review_claims.answered_photos`). A project without second answers asks nothing more than before.
- **The same picture in another inspection.** With the check on, a pass that waits is no word that lets the same picture pass elsewhere. `carried.unconfirmed` says the same now with the check off, for an answer that nobody can read. For an agreed reject the rule is stronger; it is the next part.
- **Not changed:** every row with the check on; an agreement about a photo of a real trial inspection, in the form until 2026-12-19 (`review_claims.earlier_trial_agreement`).

**The corpus.** All 2,398 answers against passing are accepted. No answer of any photo is an unclear one, with the check as recorded, off and on, so no photo changes its verdict, and no entry of `LISTED` changed. Four of the 2,398 belong to records whose row in the ledger was lost (`record_damaged`); they are read from the inspection.

**Three things the table did not say.**

- **A different opinion that the first versions wrote as an undo.** They entered it into the history as an undo by the second person. With one more field in the kept answer, everything is still known: who, what and when, and the history holds that person's word. Such a photo reads as its undamaged record does, and with the check off that is a pass if the first person has said good since. With an unreadable answer it is held like all the others.
- **A pass that a manager settled** stays one where two people stand behind it, as with the check on. The rows of `2026-12-22-settlement` that do not say so (the 50 of R220) read as a re-check as soon as an answer beside them is damaged. That is the reading with the check on too. No record of the corpus has a damaged answer.
- **A damaged agreement with a pass** holds the photo as well: nobody can say that it was one.

An answer under a number that the history does not have, and a list of answers that is no list, belong to no decision. They are left out as before.

**Two errors of mine in `d429610c4`, repaired in `eaf434a54`.** The hosted run found them; my own cases had not. With the check off the new question reads the record of every photo that a second person answered about, and two damaged forms stopped it:

- a row that SQLite reads and no strict reader does (a trailing comma): the work list failed for the whole project;
- a history that is a number: the reading failed. The case for it showed a third place, older than this work: switching the check failed over such a history (`field_evidence.changed_at`). It is repaired too.

Each has a case. The work list and the readings answer, the photo is a re-check, and the photo beside it stays a pass. The first one is a pass again after the next start, which writes the row again from the whole inspection. Until then it is a re-check (`record_behind`) that, with the check off, **no work list names**. A photo without a second answer, which this work does not touch, is in the same place.

**Changed expectations,** both in the reviewer's files, as the coordinator ruled:

| Test | Before, check off | Now | Ruling and reason |
| --- | --- | --- | --- |
| `test_crosscheck_join_recheck_4_2026_12_24.py::test_white_space_and_revision`, the value U+200B | a pass | the re-check it is with the check on | R239: the kept agreement names another first person than the history, so it cannot be matched with its decision |
| `test_crosscheck_join_recheck_6_2026_12_24.py::test_which_word_the_second_person_agreed_with[0]` | a pass, confirmed good 1 | the re-check it is with the check on, confirmed good 0 | R239: the same |

**The rule reaches no further:** `test_an_agreement_that_matches_its_decision_is_a_pass_with_one_confirmed_good`. The kept agreement names the first person of the history: a pass and one confirmed good, with the check off and on.

### The tests of R239

`backend/tests/test_unclear_answers_hold_2026_12_25.py`, 54 cases. Seventeen kinds of damage to one kept answer, and two forms that no version wrote, are applied to one real record for each version and each way its pass came about, in both columns. Each is read with the check on and off, and the two have to be equal. Two records are made through the routes of this version (an agreement with the pass, and an agreement with a reject before the first person says good). They are asked at the lists, the files, the notices, the copies, the counts and the filters, and followed to their end.

One part of the repair out at a time, on a copy on the server, the 50 cases of `d429610c4` run each time:

| Part of the repair taken out | Cases that fail |
| --- | --- |
| the whole question (`unclear_answer` says nothing) | 47. The three others hold the other side: both columns are there; the corpus does not change; with the check on nothing new is asked |
| the condition of the stored pass | 39: every damaged row, and the exits |
| the condition of the photo | 2: the exits, the end |
| the totals and the filters of the inspection | 3: the exits and counts (2), the end |
| the totals of the day | 2: the exits and counts |
| the trends | 2: the same |
| the work list | 4: the exits and counts, the end |
| for whom it is in the work list | 2: the end |
| the evidence for automatic passes | 2: the other questions, both columns |
| the photo can be decided again | 2: the end |
| the photo offers it | 1: the exits, an agreement with a reject |
| the same picture elsewhere | 2 |
| a record that is `unmatched` | 1 |
| two people have to say good, not one | 45 |
| a different opinion in a form that no version wrote | 2: these two forms |
| the agreement about a real trial | 1 |

Of the four cases that `eaf434a54` added, one fails for each of the three repairs taken out: the row that only SQLite reads (the work list), and the number for a history (the reading, and the change of the check).

### The same picture elsewhere (P1): what was wrong and the rule

After `6435485c3` the photo X, whose reject a second person had agreed with, was held. Another photo Y of the same picture was not: the first person's new good on X was the only word the ledger's index had, so Y passed. **While a second person's reject counts on a photo, no photo of the same picture is a pass**: not by the first or the second person with the check off, not by the model, not by the first person and a third one with the check on, and not on the line.

**I chose (b), the question in `standing`,** in `carried.second_rejects`: for a pass of the same picture it reads the record of X and asks `decision_records.reject_agreed`. If yes, that pass is one that two people disagree about, and Y waits with `conflicting_decisions`. Reasons against a mark in the index row (a):

- The mark would be a second stored copy of a fact that three things change: a word on X, an answer to X, and a settlement by a manager. Each of them would have to rewrite it, and one that is forgotten passes a defect.
- The rows of earlier versions would have to be made again at a start.
- The question itself is `reject_agreed`; there is no other copy of the rule.

The price is one record read for every pass of the same picture. Only a project that keeps second answers pays it. A pass of X that only waits holds Y no more than before.

**What one call of `standing` costs** at 100,000 records, on the development server, median of 60 calls, in milliseconds, before → now:

| Setting, and whose pass Y is | X, 1 photo | 10 photos | 100 photos |
| --- | --- | --- | --- |
| check off, a person's; plain records | 0.018 → 0.041 | 0.050 → 0.254 | 0.363 → 2.388 |
| check off, a person's; records rejected before | 0.018 → 0.079 | 0.052 → 0.612 | 0.366 → 5.503 |
| check off, the model's; plain records | 0.048 → 0.067 | 0.337 → 0.531 | 3.006 → 5.133 |
| check off, the model's; records rejected before | 0.054 → 0.111 | 0.384 → 0.946 | 3.564 → 9.538 |
| check on, a person's; plain / rejected before | | | 0.353 → 2.916 / 5.846 |
| check on, the model's | | | unchanged (the passes wait already) |

**The cases,** `backend/tests/test_rejected_picture_elsewhere_2026_12_25.py`, 15: the examiner's four rows (one of them with the check on); a pass that only waits (2); a pass of the model from before, taken back and given back after a settlement; three ways in which it ends on X (among them a third person who settles it), and Y follows; X in a deleted inspection, unchanged (`deleted_inspection_reject`); a line record of the picture of an inspected photo; the corpus three times, where a photo in a trial inspection is told the same. **There is no direction from a line record to an inspection to test:** a second person's word on a line record is an entry of its own history, which already counts, and no agreement is kept beside it.

**The corpus.** With the check off 84 verdicts change, the 84 of R220 and **none added**. With the check on **0** change. The records of the corpus stand alone, no two of them show one picture, so I also asked for another photo of the same picture as each of the 84: all 84 hold it, in the settings as recorded, off and on.

**Not repaired, only seen:** the rule by file name (the same name, other content) does not know an agreed reject on X. It holds a model's pass by name after a person's own reject, as before.

One part out at a time, on a copy on the server:

| Part taken out | Of the 15 cases |
| --- | --- |
| the whole question | 12 fail; the three others hold the other side: a pass that only waits (2), and the deleted inspection |
| the settings, where the caller gives them only for the deleted rejects | 10 fail |
| the weight on a photo of another use (a trial inspection) | none failed, so I added that question to the three corpus cases in `eaf434a54`. Now those 3 fail |

### An answer that repeats a person's reject, on the line (P2)

If the model says good and the answer repeats what a person said about the same evidence, the answer is 불합격. A folder noted that a pass of the model had been taken back; the line noted it only when the answer was 재검. The condition on the line is now "the model passed it, the answer is no pass, and no automatic pass was given". **It covers 재검 (a hold took the pass back) and 불합격 (a person's reject is repeated).** A person's 불합격 on such a record is `observedPassMiss` 1 and never `missed`. One case on the line stands beside the same case in a folder, and the row of the table in section 27 is corrected.

With the old condition (재검 only) the new case on the line fails and the other 49 of the file pass; the case in a folder passes with both. The part "the answer is no pass" is not seen by any case: I found no way to a 합격 on the line without an automatic pass. It is there so that a pass is never noted as taken back.

### What the screens show (P3)

A build of this version with its server on the development server, the check off, at 1366x768 and 1920x1080, for the administrator who is the first person and for the second person. X: first person 불합격, second person agrees, first person 합격. Y: the same picture in a later inspection, first person 합격. I looked; I changed no page.

**X.**

- The run page shows the badge 재검, the counts 합격 0 and 재검 대기 1, and in the row "합격으로 확정 · … / 당시 판정 합격 · 같은 사진에 합격이 아니라는 사람의 판정이 있습니다." Its heading contradicts that: "모든 사진을 처리했고 재검으로 남은 사진이 없습니다."
- On the page of the photo `합격으로 확정` and `불합격으로 확정` can be pressed by both people. The page contradicts itself there too: "확정함: 재검", "판정을 바꾸려면 먼저 확정을 되돌리십시오" and "남은 재검 없음" stand beside them, and the reason it gives for the re-check is the confidence of the model.
- The administrator also gets the panel `이견 정리`, with the two opinions the wrong way round: "효력이 남아 있는 판정은 재검, 다른 사람의 의견은 합격입니다."

**The work list.** The second person has the new row, with the reason "같은 사진에 사람이 내린 판정이 서로 달라 다시 확인해야 합니다." and the button `재검 확인 시작`. The first person's list is empty, and the overview says that the photo waits for its second confirmation.

**Y.**

- It is 재검 with the reason "같은 사진에 합격이 아니라는 사람의 판정이 있습니다." (`conflicting_decisions`). For the first person the two buttons are disabled and the undo is offered.
- The counts of its inspection still say 합격 1 and 재검 0. That is the stored word, one of the marks of R211.
- **Y is in nobody's work list, and its page neither names X nor links to it. A person cannot find X from Y.** Item 13 of `limits.md` says so and tells the person to look for the earlier inspection of the same picture.

For a ruling: the heading, the wrong reason and the panel on X, and a link from Y to X. All four are texts or pages that `6435485c3` made visible; none of them passes a photo.

### Corrections of text (P4)

- Section 27, the row about a unit with unproven files: the count was right, the sentence was wrong. Corrected.
- `quality.md`, the sentence that switching the check off makes waiting passes final: it now names the two exceptions, an agreed reject and an answer that nobody can read.
- The table of section 27 has the missing row `normal_label_required`.

### The sentences

All of them are in the files now.

- `administrator.md`, at the switch: for R239 "다만 두 번째 사람의 답을 읽을 수 없거나 … 재검으로 둡니다.", and for `6435485c3` "두 번째 사람이 불합격에 동의한 사진도 첫 사람이 합격으로 바꾼 것만으로는 합격이 되지 않으며, …".
- `administrator.md`, among what the server does since this version, one entry each for the update notes: "**읽을 수 없는 두 번째 답이 남은 사진은 두 사람 확인을 꺼도 합격으로 두지 않습니다.**" (R239), "**두 번째 사람이 동의한 불합격은 두 사람 확인을 꺼도 효력이 있습니다.**" (`6435485c3`) and "**두 번째 사람이 동의한 불합격은 같은 사진을 다시 검사해도 효력이 있습니다.**" (P1).
- `limits.md`, item 13: a pass that is a re-check after the upgrade because of the same picture (P1).

### The one call for the return

**For an inspected photo: `decision_records.reject_agreed(record, state)`**, with `record` the row of the ledger and `state` the settings of the project, as the exits give them. It says no for the 50 and yes for the 84. **For a line record: `opinions.defect_opinion_stands(row, state)`.** For a photo that second function is the wrong one: it says yes for the 50.

`held_by_answer` is no replacement for the first. It also says yes where an answer cannot be read, and nobody can say of such an answer that it was a defect opinion. The case of the 50 and the 84 in `test_second_reject_holds_2026_12_25.py` is the one that holds this.

### R240 (b): how a caught defect of an earlier version is told apart

- **Photos: the stored result of the photo in its inspection has no `modelWouldPass`.** The first commit that writes it there is `955129414`.
- **The row of the ledger cannot tell.** It has a field of the same name since the trends were built, derived from the verdict after the hold. In the corpus it is there in 11 of the 15 versions, with a value that proves nothing.
- **Line records keep no such result**, and their row has only that derived field. For them nothing says today whether the answer was kept. If the ruling is "no credit", the assignment needs a mark of its own from the next version on, and an assignment without the mark is an earlier one. That mark would serve photos too, and the count would not have to open the inspection.

| In the corpus, records counted with their number | Photos | Line records |
| --- | --- | --- |
| with a sample assignment, all written before the answer was kept | 56,644 | 10,628 |
| of them a caught defect (a person's reject stands, "would not pass") | 1,811 | 202 |

None of the 1,811 photos names one of the holds that made the count wrong (changed files, a stopped model, a withdrawn permission, a capture fault, a learned enhancement): 1,650 say `low_confidence`, 97 `field_confirmation`, 8 `audit_sample`, 56 nothing. So with "no credit" they would all lose their credit, although none of them shows a sign of the fault. A narrower rule would take the credit only where the stored reason is one of those holds, or is missing. I built neither.

### Not done, as ruled

The 18 strict marks of R211 stand. The comparison of models is as it was (R240 a). rc-line-1 is not merged: I wait for the head that the coordinator names.

### Runs

| Run | Head | What | Result |
| --- | --- | --- | --- |
| server | before `d429610c4` | the 50 cases of R239 while I wrote them | 21 failed and 26 passed, then 18 failed and 29 passed, of the 47 there were: mistakes of the cases, then 50 passed |
| server | `d429610c4` | one part of the repair out at a time, 16 rounds | the table above |
| server | `d429610c4` | `test_second_reject_holds_2026_12_25.py` and two files `test_review_security_third*` that the hosted lane leaves out | 64 passed |
| hosted 51699780790 | `d429610c4` | 103 files | 4,853 passed, 67 expected failures, 21 skipped, **4 failed**: my two errors and the two expectations above |
| server | before `b8ff16001` | the cases of P1 while I wrote them | 10 failed and 7 passed (with the two of P2), then 15 passed; mistakes of the cases |
| server | `3efebd7ad` | the cases of P1 and the file of P2 | 65 passed |
| server | `3efebd7ad` | parts of P1 and P2 out, one at a time | as said there |
| server | `eaf434a54` before the commit | the four new cases, the three cases of the two changed expectations, the two other tests that had failed with their parameters, the three corpus cases | 4, 3, 8 and 3 passed |
| server | `eaf434a54` before the commit | five parts of files, one run | stopped by its time limit of 25 minutes; the hosted run has these files |
| server | `eaf434a54` | the five files `test_review_security_third*`, and the cases of P1 | 32 passed, 2 expected failures |
| server | the tree that became `b8ff16001` and `3efebd7ad` | the look at the pages (P3), one Playwright run at two sizes | 1 passed; what I saw is above |
| hosted 51715808157 | `eaf434a54` | 121 files | **cancelled** by the job's limit of two hours. 56 files (2,745 tests) had finished, none failed |
| hosted 51731467202 | `eaf434a54` | the other 65 files | 1,555 passed, 23 expected failures, 12 skipped, none failed |

The dev server was used for what the hosted lane cannot run, for the rounds with a part taken out, and for the look. Nothing ran on the Mac. Every process I started on the server has ended, and my copies there are removed; the output of the tests is kept in the project's place for it. Not run: the whole suite, and the frontend's own tests, since no file of the frontend changed.

Which 56 files had finished follows from the order in which that lane runs the files and from their number of tests; a cancelled run keeps no result files. Of the 103 files of the run on `d429610c4`, those that name none of the changed functions were not run again on `eaf434a54`.

## 29. A defect opinion that counts on X holds the same picture, wherever and however X stands (R293 to R301, R281); the panel of a disagreement (S476)

X is a photo that people decided, Y another photo of the same picture. The rule of section 28 stays: **while a defect opinion counts on X, no photo of that picture is a pass.** Each point below is a state of X in which nobody asked.

| Point | Commit | X |
| --- | --- | --- |
| R293 | `89e2b594c`, `31e4b9dbb` | in a trial inspection |
| R294 | `56035790d` | its ledger record is lost or nobody can read it |
| R281 | `ebabc54b5` | has another picture and the same file name (the rule by name, for a pass of the model) |
| R295 | `62984abcc` | an earlier version wrote the second person's different opinion as an undo; the catalogue still keeps the answer |
| R299 | `1b88bcbf5` | the correction to R295: an entry at a start makes no reject a re-check |
| R300 | `89ce1ccfa` | as R295, and the catalogue keeps no answer |
| R301 | `55279823f`, `b62beb3d3` | nobody passed it: the first person took their reject back, the second person's agreement with it still counts; also where only the ledger speaks for X |
| R296 | `ec26ed47a` | (the work list) a name that is no text, or regions nobody can read |
| R297 (a) | `ed77a6cfd` | a kept answer names a decision that the history does not have |
| S476 | `0c46da29f`, `1e5145d9f`, `f2afd4449` | (the panel `이견 정리`) |
| P7 | `dfd738a7a` | (the cost of a page) |

The texts are in `0130bc781`, `1df5ac26b`, `a9531709d`, `5d00f2474` and the commit of this section.

### What each one does

- **R293.** `second_rejects` no longer leaves a trial out: an agreed reject there holds the picture in the field like any other reject. X itself, in its trial, is 재검 at the photo, in the results file and in both folders. Before, the photo and the files said 합격 and only the record said 재검. A pass in a trial whose second person is missing is a re-check there too. `31e4b9dbb` repairs an error of the first commit, which the hosted run found: in a project whose settings are lost or hold no model, a person's pass in a trial was a re-check at the photo while its record said 합격.
- **R294.** Where the record of X is lost, damaged, or its history cannot be read, the catalogue is asked alone (`review_claims.answered_against`): any kept answer other than an agreement with a pass holds Y. All damages of the examiner's table, the lost row included, before and after the next start, for a person's pass and for the model's.
- **R281.** The rule by file name asks `second_rejects` as the rule by picture does, and ends as the rule by name ends: with a later word about the name.
- **R295, R299.** At a start `carried.enter_differences` enters such an opinion as the dispute it was, with its author and its time. X then has a row in the index. It is not entered on a photo that is 불합격 now.
- **R300.** Without an answer nothing can be entered. `verdicts.photo` says whether a defect opinion of the history counts on a photo that stands as an earlier version left it (`earlierDefect`, from the same `fold` that decides everything else), and `index_rows` gives such a photo the row of a held one.
- **R301.** The question of R220 (`opinions.agreed_reject_counts`) is asked at three more places, by one line of code that all share: when a person acts on X (`reindex`), at a rebuild (`_scan`), and for a photo that its file does not hold (`record_recovery.without_photo`). X gets the row of a held photo. X's own verdict does not change.
- **R296.** One damaged value takes the work list from nobody any more. The photo itself is held as unknown.
- **R297 (a).** Such an answer holds the pass of X with the check off as it did with the check on. It has no place in the history, so it is placed by its time. Two people who say good after it end it.
- **S476.** The panel names the standing decision first and the other person's opinion second: "효력이 남아 있는 판정은 합격, 다른 사람의 의견은 불합격입니다." I looked at it at 1366x768 and 1920x1080 on a real team server. At 1366x768 the card scrolls and the second line of the sentence starts below its fold. A photo without a standing decision still shows 불합격 and 합격 in that order.

### How X ends

As a held photo ends today. After R300: a person decides X, and where another person's defect opinion counts, that person says good or two others do. After R301: the first person's 합격 alone does not end it (R220); the second person's 합격 does. Where X was a dispute about a reject, Y had been taken back and its person passes it again, as after any reject with which somebody disagreed.

### The corpus

Photos counted with their number. **No photo becomes a pass by any of the points.**

| Point | Photos | X changes | Another photo of the picture, passed by a person |
| --- | --- | --- | --- |
| R295 with R299, entered at a start | 241 disputes of a pass, 159 of a reject | 0 | held by the row of the dispute |
| the other 149 of that form (불합격 now) | not entered | 0, they stay 불합격 | held by R300 |
| the older form (R116, the answer kept beside the history), as accepted earlier | 375 | **134 from 불합격 to 재검** (19 passed and 115 rejected by the first person) | held by the row of the dispute |
| R300, after a rebuild | 3,065 rows (2,428 재검, 637 불합격 by the model) | 0 | 3,065 of 3,065 from 합격 to 재검 |
| R301, after a rebuild | 25 rows (21 재검, 4 불합격 by the model) | 0 | 25 of 25 from 합격 to 재검 |
| R301, every inspection and the index lost | 136 rows (84 that the first person passed again, 52 that nobody passed) | 0 | not asked again |
| R297 (a) | 142 with such an answer | 0, none is a pass | see the limit below |

The corpus holds no two photos of one picture. The last column is a photo I put beside each of them.

R299 stands for the undo form only: there the different opinion is read out of an undo. In the older form the record states it by name, and by R116 it is a dispute that a manager settles. The sentence for the update notes is in `administrator.md`: after the update, photos on which two people of an earlier version disagreed wait for a settlement as a re-check, also when the first decision was a reject.

**Installations that already started on this version.** The index version stays 9. They get the entries of R295 at their next start. **The rows of R300 and R301 they get only when the index version changes, at the end (R270)**, or for a photo as soon as a person acts on it.

A correction: I first told the coordinator 3,079 photos for R300, and that 7 of the 25 of R301 were disagreements. Both were wrong. 3,065 is what the history says. The kept answers of all 25 say "agree" with a 불합격; I had read the name of the step in the corpus.

### Cost

- **R294:** the kept answers are sorted by photo once for each state of the settings: 513 ms for 100,000 answers, then 1.0 µs a question. In verdicts: Y is also held where the record of X is damaged and the different opinion had been settled since.
- **P7:** a list, the ledger's list and the results file, one inspection with that many photos of one picture:

| Rows | Before (ms) | After (ms) |
| --- | --- | --- |
| 100 | 262 / 252 / 255 | 45 / 55 / 42 |
| 500 | 5,931 / 5,997 / 5,905 | 620 / 684 / 612 |

- **R301 at a rebuild:** the 5,252 inspected records of the corpus, median of 7: 522 ms before, 517 ms after. No difference that can be measured.
- **R301 at an undo** (median of 5; only a photo with a 불합격 in its history that goes back to 재검 pays it, for reading the settings):

| Kept answers | `reindex` before → after (ms) | the whole request (ms) |
| --- | --- | --- |
| a handful | 0.2 → 0.5 | 189 → 196 |
| 10,000 | 0.2 → 34 | 350 → 467 |
| 100,000 | 0.3 → 489 | 2,691 → 3,058 |

### Limits, and what is not built

- **R297 (b), the whole store of answers cannot be read** (item 14 of `limits.md`). With the check on every person's pass is 재검, the photo is not offered to a second person, and **no answer of a second person is taken**. With the check off everything answers as if there were no answers, and the passes stay 합격. If the store is only missing, a second person answers normally. It needs more than one condition and a new sentence in the operation status.
- **An answer that nobody can read, or that belongs to no decision, does not hold the same picture** (item 15; the stronger rule is R304). A pass on X is a re-check itself; Y is 합격. I ran it with a damaged answer to a 불합격, a damaged answer to a 합격, and an answer under another number, with the check off and on, on an X that nobody passed: 합격 in all six. In the corpus 138 such photos that nobody passed have no row. All have one form: the second person answered after the first had taken their decision back, so the answer names the undo and says no verdict. No answer is damaged in another way.

| Of the 138 | after a 불합격 was taken back | after a 합격 was taken back |
| --- | --- | --- |
| "agree", 98 | 50 | 48 |
| "disagree", 40 | 20 | 20 |

- **267 photos** of the corpus (first 합격, second person agrees, first person takes it back) read as a defect opinion of the first person only when the kept agreement is read with the old undo. For the same steps this version counts none. They get no row.
- **A real disagreement with a reject that is then taken back** was a dispute before R301 already, and held the picture. R301 adds nothing there; a case holds that.

### One part of each repair taken out

On copies on the development server. The number is the cases that fail, of those that were chosen for the part.

| Part taken out | Fail | Of |
| --- | --- | --- |
| R293, the exits of X in its trial | 3 | 7 |
| R293, the trial holds the field | 3 | 7 |
| R294, the catalogue alone | 6 | 13 |
| R294, only for a lost row, not for a damaged one | 4 | 13 |
| R294, an agreement with a pass is no such answer (the other side) | 7 | 13 |
| R281 | 3 | 5 |
| R295, the entry | 1, the corpus | 7. The six stories pass, because R300 holds the picture there too |
| R295, only an opinion that counts | 1, the corpus | 7 |
| R299 | 1, the corpus | 1 |
| R300, the condition | 3 | 9 |
| R301, whole | 3 | 4 |
| R301, when a person acts | 2 | 4 |
| R301, at a rebuild | 3 | 4 |
| R301, where only the ledger speaks | 3 | 5 |
| R301, there also for a photo somebody passed | 1, the corpus | 5 |
| R296, the name | 2 | 3 |
| R296, the regions | 2 | 3 |
| R296, the name in the list | 3 | 3 |
| R297, the answer without its decision | 3 | 8 |
| R297, its time | 3 | 8 |
| P7 | 1 | 1 |

S476 was not taken out. Its unit cases name both orders.

### Expectations

No assertion of a reviewer's test was changed. `web/src/manualPhrases.test.ts` got one entry: the sentence about the held picture comes from the server (`pass_stops.py`). It had been missing since `b8ff16001`, where I had not run the frontend's tests.

### Runs

As the coordinator decided, the wide list is not finished on this head. It runs once, on the merged head.

| Where | Head | What | Result |
| --- | --- | --- | --- |
| hosted 51764727388 | `31e4b9dbb` | the frontend: types, lint, unit tests, build | passed |
| hosted 51766352747 | `31e4b9dbb` | the wide list, part 1: 53 files | 1,656 passed, 31 expected failures, 4 skipped, **1 failed**: `test_team_relocation.py::test_installation_round_trip` |
| hosted 51770944405 | `31e4b9dbb` | part 2: 53 files | 1,777 passed, 23 expected failures, 12 skipped, none failed |
| | | **part 3: 53 files** | **not run** on this head, except the three files of it that ran on the server (below) |
| server | `31e4b9dbb` | `test_rejected_picture_elsewhere_2026_12_25.py`: R293, R294, R281, R295, R299, R300, R301, P7 | 59 passed |
| server | `31e4b9dbb` | `test_unclear_answers_hold_2026_12_25.py`: R296, R297 (part 3) | 62 passed |
| server | `31e4b9dbb` | `test_second_reject_holds_2026_12_25.py`: R220 (part 3) | 57 passed |
| server | `31e4b9dbb` | `test_earlier_records_2026_12_24.py`, `test_earlier_forms_2026_12_24.py` (the second is of part 3) | 202 passed |
| server | `31e4b9dbb` | `test_record_recovery_2026_12_23.py` | 57 passed |
| server | `31e4b9dbb` | `test_carried_decisions.py` and `test_verdict_enumeration.py` without the cases named `real_stack` or `every_sequence` (part 1 and part 2 hold both files whole) | 133 passed |
| server | `31e4b9dbb` | the five files `test_review_security_third*`, which the hosted lane leaves out | 17 passed, 2 expected failures |
| server | the tree of `1e5145d9f`, before the formatting | `web/e2e-team/waiting-pass.spec.ts` with the step of S476, at two sizes | 1 passed |
| server | see above | one part of each repair out at a time, 22 rounds | the table above |
| hosted 51751133053 | `89ce1ccfa` | the frontend | failed: the format of two files and the sentence of the manual, both repaired |
| hosted 51756327689 | `a9531709d` | part 1 | 9 failed: 8 by the error that `31e4b9dbb` repairs (`test_camera_preview_upgrade.py` 6, `test_legacy_decision_projection.py` 2), and the one below |

- **The one failure is older than this round.** `test_team_relocation.py::test_installation_round_trip` stops at line 63: after a restore the model gives no prediction. I ran it on the server on `66aa830b4`, the head before this round: it fails at the same line. It is on the list of known failures and is repaired in the batch (`775563168`).
- `test_record_recovery_2026_12_23.py::test_a_row_that_becomes_no_text_while_the_server_runs` failed once on the server beside four other runs: a request came without its list. It passed alone twice, in the whole file on `31e4b9dbb`, and in the hosted part 2. I take it for the answer 503 while the project is compared again under load; I did not prove that.
- Not run: part 3 apart from the files named above, the whole suite, the other browser tests.
- Nothing ran on the Mac. My processes on the server have ended and my copies there are removed. The output of the tests stays in the project's place for it.

## 30. The name that was used twice (P7); the merge of the batch head `0d7cc6f5a`; one count; the raw records of a waiting pass

| Commit | What |
| --- | --- |
| `e28a3b013` | the repair of P7, on `5ccec04ab` |
| `9ff3f4816` | the merge of `0d7cc6f5a` (tree `4a399c1db611`): rc-guard-1, rc-line-1, rc-admin-1, ft-lineorig-1 |
| `2af7ea85e` | cases for the count where both sides meet; no code |
| `13874e64b`, `998791b87`, `453658868` | the raw records of `GET /decisions` |

### P7: the failure of part 3 on `31e4b9dbb` (run 51776226465) was mine

`pass_stops._rejected` gave the name `known` to the memory of what was asked, and below it to the row of the index that is read for a photo of an earlier version without the identity of its picture. The memory was then a row, and the question ended as "could not be read". The photo was 재검, never 합격, but with `pass_unconfirmed` in place of `conflicting_decisions`, and nobody was told. The row is now named `indexed`.

Every place that hands `known=` on:

- `pass_stops._rejected`, the call for a line record: the memory of these `Stops`, a dict.
- `pass_stops._rejected`, the call for a photo: the same dict, also when there is no row.
- `carried.standing` hands on what it was given, or a new dict for None. It is the only caller of `carried._standing`.
- The other callers of `carried.standing` hand on nothing and get a new dict for each question: `carried.py` (2), `inspection.py` (2; the `**use` of the first holds `trial` and `sorting` only), `line_inference.py` (4).
- `_standing` in `live_copies.py` and `report_tables.py` are other functions without this parameter.

The new case asks two photos of an earlier version without the identity in one page. On the code of `5ccec04ab` it fails with the wrong reason, and so does the case the coordinator named. With the repair both pass, and the agreed reject is looked up once for the two photos. The whole file of the exits has 259 cases there, not 251: 228 passed, 31 expected failures.

### The merge

Four files met, as measured before. Everything else came together without a conflict. I compared every line that either side had added under `backend/api` and `web/src` with the result: only the lines of `word()` below are different.

- **`field_evidence.word`** keeps both sides. Unproven files of the model are in `drift`, so they also bar the part (`barred`), next to `waits` and `heldMiss`. One thing I kept apart: `passMiss` reads the change watch and the unproven photo of a line as before, **not** the unproven files. With them in the same name, a reject of a held candidate would have become a pass that nobody gave. A case fails if that is changed.
- **`line_inference.record_line`**: `filesUnproven` is taken from the item beside `linePixels`, and the ledger is opened on `directory`, which the kept photo uses.
- **The manual**: the text of the batch, with the sentences of this branch about a second person's reject and an unreadable answer in their places.
- Still there: `held_by_answer` at every exit, `ANSWERED` with its parameter, `catalogue=` in both calls of `_rejected`, the guard in `changed_at`, `readable` in the work list.
- **One test of this branch changed:** `test_answer_of_the_model_2026_12_25.py` opens the photo of a line before it passes it. The batch refuses such a pass without it, and its own tests do the same. The expected numbers are as they were.

### One rule for the count

`word()` is the only place that says what one record is in the count. Nothing adds `missed` and `observedPassMiss`: the gate reads `caught + missed` and `missed`, and takes `observedPassMiss` as a stop of its own. The stored count is written by one function, `_keep`, as before: for a decision (`refresh`), for everything else that changes a record (`recount_withdrawals`), and at a start (`finish`). The merge added no other writer.

What a person's 불합격 on a good answer of the model gives (`test_count_of_both_sides_2026_12_25.py`; the parts equal `summarize` at every step). The last two columns are the places of point 2a, for a rule whose gate was closed before:

| The good answer | `observedPassMiss` | `missed` | `heldMiss` | the stop names the record | told by a notice |
| --- | --- | --- | --- | --- | --- |
| a candidate held again after the gate was open | 0 | 1 | 1 | – | – |
| before the gate opened | 0 | 1 | 0 | – | – |
| passed | 1 | 0 | 0 | yes | no |
| passed, a record of the first version (no `automaticPass`) | 1 | 0 | 0 | **no** | no |
| drawn for the sample | 1 | 1 | 0 | yes | yes |
| change watch, in the settings of the assignment | 1 | 1 | 1 | yes | yes |
| change watch, in the policy of the review | 1 | 1 | 1 | yes | **no** |
| change watch, in the record | 1 | 1 | 1 | yes | yes |
| unproven files | 0 | 1 | 1 | – | – |
| unproven files, and the pass was taken back | 1 | 1 | 0 | yes | no |
| unproven photo of a line | 1 | 1 | 1 | yes | yes |
| pass not given to the line | 1 | 0 | 0 | yes | no |
| **the answer repeats a person's 불합격** | **1** | **0** | **0** | yes | no |

The bold row is the one the examiner asked for. It is also run through the line and through a folder in `test_answer_of_the_model_2026_12_25.py`.

### The three places that repeat a part of the rule (point 2a)

`_answered_good` did not change, so none of the three had to change.

| Place | What it asks today | Can it ask `word()`? |
| --- | --- | --- |
| `stop_notice` | SQL over the records of the rule, for the first one with: `wouldPass`, 불합격 of a person, and one of drawn for the sample, `automaticPass`, `passWithheld`, one of the three change watches, or `capture`. For an overdue sample: drawn, not decided or not agreed, past its time. | **Yes, for a miss.** It is `passMiss`. SQL would still narrow to `wouldPass` and 불합격, and `word()` would decide. That would also find the record of the first version, which it does not find today: the gate is closed and its reason is shown, without a link to the record. An overdue sample is not a question of `word()` alone, because of the time. |
| `_announce` | A new miss that is drawn for the sample, or passed by the model under a rule of goods only, or under the change watch (assignment or record), or on an unproven photo. Otherwise only that the gate closed. | **In part.** `passMiss` would also tell a pass that was observed while the gate was closed already, under every rule and with the change watch of the review's policy. These are more notices than today, so it is a decision and not a tidying. |
| `_required_photo` | Of the assignment and the verdict: drawn; held and not excluded; a candidate held again and not excluded; a drawn reject of the held period. "Not said" if the assignment does not say it. | **In part.** For the first three it is `waits`, without the excluded ones that were not drawn; a case compares the two in 72 combinations. The draw of a reject and "not said" are not in the count. |

I changed none of them.

### The readers of `independentDefects` and `independentMisses` (point 2b)

Both come from `permission()` alone: `caught + missed`, and `missed`. A case holds that a caught defect, a missed candidate and an observed pass give 1/0, 2/1 and 2/1 with the reason `unmeasured_pass_miss`. None of the readers counts again:

- `routes._release_revision`: both are part of what a confirmation is bound to. A changed count makes an older confirmation void, as before.
- `routes._evidence_view`: both, and `caught` as their difference, which is `caught` of the count.
- `routes.py`, the permission by a manager: both are copied into the confirmation.
- `designation.approval_basis`: both are kept with the event as `fieldDefects` and `fieldMissed`.
- `report_cover.py`, the bar and the line of the report: "부품 n개", "놓친 불량 m개".
- `web/src/domain/fieldNotice.ts`: the basis of the notice that the gate opened.
- `web/src/api/passEvidence.ts`: copied for the evidence page.
- `routing_forecast.py` and `evidence_outlook.py` (the seam `8254e4cf9`) read the same two of the gate.

### Points 2c, 2d and 3

- **A resend tells the count.** It is the one writer of `initialVerdict` that is no decision (`line_answers.keep_first`), and it calls `recount_record`. A case: an earlier version kept 재검 as the first answer, a person said 불합격, one catch; the resend brings the first 불합격 back and the catch is gone. The others save the record with a decision, or belong to a start, which counts every rule.
- **`barred` holds only while the first 불합격 counts**, because `word()` asks `rejected_first` each time.
- **`web/src/api/fake/fieldEvidence.ts` is a second copy of the count** for the demonstration screens. It knows none of `heldMiss`, `waits` or `barred`, nor unproven files. It is a candidate for removal. I did not touch it.
- **`test_evidence_outlook.py`** passes on the merged tree with its 11 expected failures. This branch did not change how `summarize` ties photos into parts.
- **The kept photo of a line is no part of the count:** a line record undecided, 불합격 and 합격, each counted again with its photo there, damaged and lost. The same count every time, and equal to a full count.

### R300, R301 and the entries at a start, on the merged tree (point 4)

The cases that hold these numbers passed unchanged (`test_rejected_picture_elsewhere_2026_12_25.py`, 60 of 60; `test_earlier_records_2026_12_24.py`, 106 of 106). The index version is 9.

| Way | Rows |
| --- | --- |
| entered at a start, an opinion in the form of an undo | 241 (합격, now 재검) + 159 (불합격, now 재검); 149 left out |
| R116's form | 216 / 19 / 25 / 115, together 375; 134 go from 불합격 to 재검 |
| R300, what the photo itself says | 3,065 (2,428 재검, 637 불합격) |
| R301, where only the ledger speaks | 25 (21, 4) |
| X unchanged; the same picture held | 3,090 of 3,090 |

None of them is a pass, and nothing is weaker but the 134 of R116's form.

### The raw records of a waiting pass (point 5)

It was small. For a person who must not know that a pass waits, `GET /decisions` now gives the record of a photo nobody decided:

| Key | An inspected photo: undecided / with a waiting pass, before | Now, both | A line record: undecided / with a waiting pass, before | Now, both |
| --- | --- | --- | --- | --- |
| `humanVerdict` | null / null | null | **missing / null** | null |
| `carriedDecision` | **null / missing** | null | **null / missing** | missing |
| `initialVerdict` | **there / missing** | there | missing / missing | missing |

For an inspected photo the record with the waiting pass changed. For a line the **undecided** record changed: this reader gets `humanVerdict` on every line record, and an empty `carriedDecision` on none. I had it the other way round first. The wide list then failed in two tests of the line branch that name what the record with a waiting pass has and has not (`test_line_join_2026_12_23.py::test_a_hidden_line_record_keeps_what_an_earlier_version_stored_to_itself`, `test_line_confirmation_join_2026_12_24.py::test_a_waiting_record_says_neither_that_nor_how_often_somebody_decided`). I changed the code and neither of the tests. The answer for a reader who is told of waiting passes is not different.

The cases compare each key in JSON and in JSON lines for both kinds, and then **the whole record**: the same photo before and after the first person passed it reads the same, with the keys in the same order. 12 of the 16 cases fail without the repair; the other four are keys that were right for that kind. The sentence of `limits.md` point 7 is true as it stands.

I ran three more photos to see whether anything else differs before and after the first person's pass. Two things do, both older than this repair and neither of the three keys. I changed neither:

- **A photo the model rejected and the first person passed** goes from 불합격 to 재검, which every reader is told. Its `reasons` are then empty, and no undecided photo reads like that.
- **A photo that an earlier decision on the same picture held** loses that reason: `source_decision_waiting` becomes the reason of the model, `pass_candidate_held`. One record alone does not tell it; somebody who kept the answer from before can see it. By reading, `initialVerdict` can change from 재검 to 합격 in the same way where automatic pass is open; I did not run that.

A 불합격 that waits for its second person is everybody's verdict and is told as before.

### Strict marks

Counted by the lines that set or use a mark: 42 on this branch, 60 in the batch, 61 after the merge.

- **One came off**, by rc-line-1, which repaired its cause: `test_an_answer_on_a_record_first_answered_with_a_reject_opens_no_automatic_pass`.
- **All others of this branch are there.** The 18 of R211 stand (`test_waiting_passes_have_a_place_2026_12_25.py`), the one file the batch did not have.
- **New for this branch, all from the batch:** `test_evidence_outlook.py` (11), `test_crosscheck_guard_2026_12_22.py`, `test_first_opinion_join_2026_12_24.py`, `test_photo_hold_gap_2026_12_22.py`, `test_shown_photo_2026_12_22.py`, `test_review_security_third_rc_guard_1_2026_12_22.py`. No mark of the batch is lost.

### Expectations

No assertion of any test was changed. `test_answer_of_the_model_2026_12_25.py` opens the photo first, as said above.

### Runs

The wide list is the 188 files that name one of the functions of this work, in three parts of 63, 63 and 62. It ran once, whole, while the raw records were still being put right. The two later commits change only what `decision_response` gives to a reader who must not know of a waiting pass, so the files that read `GET /decisions` ran again.

| Where | Head | What | Result |
| --- | --- | --- | --- |
| server | the tree of `e28a3b013` | `test_one_verdict_at_every_exit.py` whole, 259 cases | 228 passed, 31 expected failures |
| server | the tree of `e28a3b013` | `test_rejected_picture_elsewhere_2026_12_25.py` | 60 passed |
| server | `5ccec04ab` with the new case | that case, and the one the coordinator named | both fail |
| hosted 51787635401 | `13874e64b` | the frontend: types, lint, unit tests, build | passed |
| hosted 51788074736 | `13874e64b` | the wide list, part 1 | 2,063 passed, 18 expected failures, 1 skipped, none failed |
| hosted 51796147150 | `998791b87` | part 2 | 3,048 passed, 39 expected failures, 3 skipped, **2 failed**: the test of `carriedDecision` above, twice |
| server | `13874e64b` | part 3, in five processes | 2,368 passed, 91 expected failures, 12 skipped, **1 failed**: the test of `humanVerdict` above |
| hosted 51804710952 | `453658868` | 45 files: those that read `GET /decisions` and hold a line record, the first opinions, the exits whole | 3,158 passed, 38 expected failures, 3 skipped, none failed |
| server | `998791b87` | 38 files of parts 1 and 3 that read `GET /decisions` | 1,186 passed, 9 expected failures |
| server | `453658868` | the raw records (16 cases) and the two tests named above | passed |
| server | `453658868` | the three generators | nothing generated anew |
| server | `453658868` | the seven files `test_review_security_third*` that the hosted lane leaves out | 23 passed, 3 expected failures |
| server | `13874e64b` | `test_earlier_records_2026_12_24.py` | 106 passed |
| server | `13874e64b`, one of the selections the tree of `9ff3f4816` | the exits whole, 387 cases on the merged tree, in four overlapping selections | none failed, 30 expected failures (31 before the merge) |
| server | the tree of `9ff3f4816` | the tally, the field evidence, the outlook, the counts on the pages, the reasons of a round | 499 passed, 11 expected failures |
| server | the tree of `9ff3f4816` | the line files outside the wide list, among others | 266 passed, 11 expected failures |
| server | `13874e64b` | `test_release_gate.py`, `test_field_export_layouts.py`; the photo of a line that needs a look, the busy key and the burst of a line | 59 passed; 10 passed |

- **One selection ran into my time limit** and I do not count it: most of the line files with a date, on the tree of the merge. 356 cases had passed and none failed after 50 minutes. All of those files are in the wide list or ran again.
- `test_answer_of_the_model_2026_12_25.py`, three cases of the line, failed before the test opened the photo first. They passed after it.
- Parts taken out: without `filesUnproven` in `drift` and `barred` one case fails; with `filesUnproven` also in `passMiss` another one; without the repair of the raw records 12 of 16.
- Not run: the whole suite, the browser tests.
- Nothing ran on the Mac. My processes on the server have ended and my copies there are removed.

## 31. Twelve expectations of the generated table; the team spec; an index of its own for each store of answers; half of R304; limits 14 and 15

(On the merged trunk the items 13, 14 and 15 of `limits.md` that this report names have the numbers 21, 22 and 23.)

No merge. On top of `8b71e6897`:

| Commit | Point | What |
| --- | --- | --- |
| `78e9e2ead` | 1 | `web/e2e-team/waiting-pass.spec.ts`: the first person opens the photo before the pass |
| `e620cc04e` | 0 | twelve expectations of the generated table |
| `6602c1a59` | 2 | the index of the second persons' answers stays with the answers it was made from |
| `6b83ebc58` | 3 | an answer nobody can match holds the same picture once somebody passed its photo; limit 15 |
| `db56dca0c` | 4 | limit 14 |

### Point 0: the rule is R239, and it is older than the merge

- **The four fail every time.** On `8b71e6897` and on the merge `9ff3f4816`, each with the same three values. The raw-record commits have nothing to do with it.
- **The rule is R239** (`d429610c4`), not R297. The second person's kept answer names the first person of the decision it agrees with. The table puts another name into the entry of that decision, so nobody can match the two, and the pass waits with the two-person check off as it did with the check on. The decision itself is in the history, so R297 is not asked.
- **Proof:** with the old table and R239 taken out all four pass. With the old table and R297 taken out all four fail as before.
- I had changed two older tests for the same reason in section 28 and did not run these four files then. That was my omission.
- **Changed expectations: 12**, three names (`'1'`, `a text`, `no offset`) in the author of the good that the pass rests on, in four cases with the check off. From "stands" to "waits"; in `[another record-0-0]` it is the changed record itself that waits now, and the pass that rests on it waited already. Each name has its reason beside it in `ANOTHER`. The cases with the check on, and every other key and value, are as they were.

### Point 2: not the project in the name, but no name at all

The settings do not say which project they are of, and the functions that ask for the index get the settings alone. A path in the settings would be saved with them and travel into a copy. So the index is kept on the answers themselves (`review_claims.Answers`, made where the settings are read). It ends with them and nobody else can find it. That also covers a project that is restored at its own place, where the name of the project would be the same.

- **The case** makes a project and a copy of its folder that agree in the number of the saved settings, in the number of answers and in the first and last key. On the old code today's numbers say 3 passed and 0 waiting, where 2 and 1 are right.
- **The price:** the index is made once for each time the settings are read, and no longer once for each saved state. For 10,000 answers that is about 4 ms beside about 13 ms for reading them, in a small measurement outside the product.

### Point 3: the half of R304

`carried.second_rejects` asks `unclear_answer` as well. It is not quite the line the examiner tried: that one asks with the setting as it is, and `unclear_answer` says nothing while the two-person check is on. **With the check on, a pass of the same picture by two people stayed 합격.** The other photos now ask as if the check were off, because what holds X with the check on is only that its second person is missing, and that says nothing about them.

- **The case** has X's reject without an author, and with another author, each with the check off and on. All four fail on the old code. With the examiner's line the two with the check on fail.
- **It reaches as far as an agreed reject does:** a person's pass, the model's, a line record, and by R281 the model's pass of another picture under the same file name. The case runs the first two.
- **How it ends:** as X ends. Where the inspection too says that nobody, or somebody else, gave the reject, that is a settlement (rule 10 of `verdicts.py`). Where only the ledger lost the name, the next decision on X writes it again from the inspection.
- **No record of the earlier versions changes:** none of their passes has such an answer (`test_every_answer_of_the_corpus_is_read_and_no_photo_changes`).
- **What is left of R304**, in limit 15: a photo with such an answer that nobody has passed does not hold the same picture. The 138 photos of the corpus are of this kind.

### Marks

By the counting tool: expected failures 99, skips 121, web 17, the same on `8b71e6897` and here. None moved. No assertion changed but the twelve above.

### Runs

All on `db56dca0c` unless the row says otherwise. Nothing failed there.

| Where | What | Result |
| --- | --- | --- |
| server, `8b71e6897` | the four history files and the one for lines | 64 passed, 2 expected failures, **4 failed**: the four of point 0 |
| server, `9ff3f4816` | the four cases | all four fail; the same cases with the check on pass where they were in the selection |
| server | the four history files and the one for lines | 68 passed, 2 expected failures |
| server | the rejected picture (65 cases), the second reject, unclear answers, raw records, ended copies, the line confirmation, the shared reasons, the last question before a copy, my files of the count | 926 passed, 13 expected failures, 12 skipped |
| server | `test_one_verdict_at_every_exit.py` whole, 387 cases | 357 passed, 30 expected failures |
| server | `test_earlier_records_2026_12_24.py` | 106 passed |
| server | the seven files `test_review_security_third*` | 23 passed, 3 expected failures |
| server | `web/e2e-team/waiting-pass.spec.ts`, on the commit of point 1 and again on the last head | passed both times |
| server | the two web tests that read the manual | 124 passed |
| hosted 51828146091 | 79 files that name the changed functions | **cancelled at its limit of two hours**, too many for one run. One of its three processes had ended: 26 files, 1,065 passed, 10 expected failures, 3 skipped. I count nothing of the other two |
| hosted 51843314344 | 30 of the files that were left | 683 passed, 37 expected failures |
| server | the other 14 | 854 passed, 10 expected failures |
| server | 47 more files that read the settings or use the second person | 2,556 passed, 12 expected failures |

- **Two of the nine sets of the examiner are not in this tree:** the files of the one moment came to the batch after `0d7cc6f5a`. They have to run on the merge.
- Not run: the whole suite, the other browser tests, types and lint of the whole frontend (the changed spec was linted and its format checked).
- Nothing ran on the Mac but the small measurement of point 2, which is a script of a second. My processes on the server have ended and my copies there are removed. The output of the tests stays in the project's place for it.
