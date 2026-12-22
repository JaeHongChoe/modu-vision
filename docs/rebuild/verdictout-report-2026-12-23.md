# Report: a pass that waits leaves nowhere as a pass (branch `fx-verdictout-1`, 2026-12-23)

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
| Line passes drawn for a second person (V10) | `d332c2563` | `test_crosscheck_paths.py::test_lowering_the_share_to_nothing_hides_no_line_pass_that_was_drawn` |
| Refusal text (V11) | `ea4ad1fc1` | web unit tests |
| Correcting one's own reject on a repeat; damaged record; preview | `2fdcb69fe` | `test_carried_decisions.py::test_a_reject_given_by_mistake_on_a_repeat_is_corrected_with_one_answer` |
| SC-fx-verdictout-1-1 comparison off the event loop | `88f74f950` | `test_review_security_third_c_fx_verdictout_1_2026_12_23.py` |

Not done here: V7 (publishing a live copy holds the project lock and the ledger write lock) keeps its strict mark for the trunk. In the candidate the name was chosen outside any lock and only the project lock was held around the rename, for automatic and repeated passes, since `35a772bff`. Both locks around choosing the name and moving the file are held since `ad4237d52`. V9 was in `c6b7214b4`; V12 needs nothing.

## 2. Functions

`decision_records.show_verdict`; `pass_stops.Stops(project, state, ledger).reason(record)` and `.photo(...)`; `copy_verdict.copy_verdict(label, item, facts, now) -> (label, reason)`; `opinions.reading(record, state)` with `standing_opinions`, `defect_opinion_stands`, `undisputed_defect_stands(record, state) -> bool`, `undisputed_good_stands`; `verdicts.capture_unproven(item) -> bool`; `carried.ready`, `require_ready`, `compare`; `operation_trends.held_as(row)`; `decision_records.CannotTell` with the held reason `project_unreadable`. API field: `handoutStop {code, message}`.

The comparison of a project (`carried.compare`) runs on one thread per project. A request waits at most `START_WAIT_SECONDS` (3 s) from its start on a worker thread (`access.enforce`), never on the event loop, and is then refused with 503 `upgrade_check_running`. After a failure the next try is `RETRY_SECONDS` (5 s) later; until then the answer is 503 `upgrade_check_failed`.

## 3. Undo as an exit

The model's own pass never returns after a person acted (photo: `decision_undone`; line: re-check, or reject when the first answer was one). What can still return on this head:

| What returns | Asked at the undo | Asked at every exit afterwards | Test |
| --- | --- | --- | --- |
| Photo: a person's own earlier pass | a defect opinion on the same picture | `second_person`, `rejected_elsewhere` | rows of `STATES` |
| Photo: a repeated pass whose confirmation is undone | whether the original still stands | `basis`, `settings`, `inspection_region`, `change_watch`, `rejected_elsewhere` | `test_an_undo_that_brings_a_repeated_pass_back_is_asked_what_changed_since` (8 cases) |
| Photo: a settlement as good is undone | - | the reject stands again | `test_the_undo_of_a_settlement_brings_back_the_reject_never_a_pass` |
| Line: a repeated pass whose confirmation is undone | the original, the same picture, the second check | `change_watch` in list and notice | `test_an_undo_that_brings_a_repeated_line_pass_back_is_asked_of_the_hold` (2 cases) |
| Assistant | the same routes in the same process | the same | `test_assistant_decision_preview.py` |

Open: a line resend asks `line_inference.py`'s own conditions; the approval card of an undo does not name a stop. Rule C2 removes the first, second and fourth row: an undo then leaves a reject when one still stands and a re-check otherwise.

## 4. Places the cut-down settlement rule touches

- **C1, no carried pass:** `carried.py` (`apply`, `standing`, `supported`, `copy_reason`, `repeat_withdrawn`, `original_changed`, `_queue_passes`, `_queue_unsupported`, `derive_line`, `adopt_lines`, `unlinked`, `_original`, `source_facts`, `single_line_passes`, `list_single_line_passes`); `verdicts.py` (`photo`, `line`, `_line_stands`, `repeat_ended`); `photo_history.History._repeated`; `pass_stops.py` (kind `REPEATED` in `CONDITIONS`, `_of_record`, `photo`, `_kept`); `inspection.py` (`work`, `photo_action`, `change_decision`); `live_copies.take_back`; `decision_preview._inspection_after`. In the tests: the repeated rows of `STATES`, `NOT_ASKED` and `SINCE_THE_REPEAT`.
- **C2, an undo never brings a pass back:** `verdicts.py` (`fold`, `undo_action`, `photo`, `line`); `inspection.py` (`photo_action`, `undo_inspection`, `return_unsupported`); `line_inference.py` (`restore_held`, `after_undo`, `line_action`; not edited here); `decision_preview.py` (`_line_after`, `_from_line`, `_inspection_after`); the rows of section 3.
- **C3, off or every pass:** `review_claims.py` (`percent_trail`, `draw_percent`, `checking`, `second_key`, `inspection_check_outcome`, `unconfirmed_passes`); `carried.single_line_passes`; `team_upgrade_precheck.py` (`drawn_percent`, `single_person_line_passes`); `review_queue.py` (`review_settings_raise`, `entries`); `second_check_raise.py`; `test_second_check_draw_2026_12_22.py`.
- **C4, no claim that the second person is blind:** this branch stores and shows no such statement. It reads the setting in `decision_records.hidden_review`, `review_claims.hidden_checks`, `operation_trends.search_decisions`, `inspection.status`, `inspection.inspection_results`, `field_learning.send_candidate` and `decision_preview.decision_preview`. The texts `앞선 판정을 가리고 확인` and `앞선 판정 가림` in `web/src/messages.access.ts` and `messages.workscreen.ts` come from the base.

"Still waits for its second person" is one function today, `review_claims.inspection_check_outcome`: the list, the counts and the notices reach it through `decision_records.current_check` (as `needs_second_check` does), the copies through `review_claims.unconfirmed_passes`. `pass_stops` is given the answer and does not compute it. On a line record the state is stored (`lineSecondCheck`). A reject is drawn for the second check on this head as in the base; that a caught defect does not wait belongs to C3.

## 5. The join with the finished cut

Conflicts today with `957a4f587`: `carried.py`, `verdicts.py`, `inspection.py`, `inspection_contract.py`, `web/src/domain/inspection.ts`. Both sides set `carried.VERSION` to 5, so the joined tree needs 6. The exits table must then also say that a file in the pass folder of a per-verdict copy is taken back when the second check is turned on, and that a model's pass is a re-check while a person's word on an identical picture is not a confirmed pass.

**Changes with the join (ruling of 2026-12-23).** Wherever one current verdict is read, a pass that may not leave now will read 재검 with its reason: list, search and their filters, photo lists and rows, CSV, JSONL, the table for signature and its processing state, counts, the review queue, the assistant and the answer to a change. What was said at the time moves to a field or column named as history. On this head these exits still give the pass of that time with `handoutStop`; only notices, sorted folders and live folders give 재검.

For the other branches:

- fx-linehard-1: the first line answer and the resend call `Stops(project, state, ledger).reason(record)`; the two rows `line_answer` and `line_resend` are strict expected failures until then. On this head a stop does not rewrite the listed verdict and `handoutStop` names it; the ruling below changes that, and one function then does it for every exit. Reading settlements brought back by an undo and a person's own line pass against a later reject elsewhere are also its part.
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

Only the setup changed in `test_v2_operation_trends.py::test_trends_days_pareto_and_hold`, `test_waiting_pass_outputs_2026_12_22.py::test_webhook_retry_after_reject` and `::test_the_folder_of_a_copy_is_one_decision_that_takes_further_conditions`, and in `test_nothing_reads_a_line_record_before_it_is_compared[the check failed]`, which waits for the next try. Web: the settlement case of `e2e/adopt.spec.ts`, `reviewOpinion.test.ts`, `RunTimeline.test.ts`, `inspection.test.ts`.

## 8. What was run

Product code last changed at `88f74f950`; later commits are documents only.

| Lane | Head | What | Result |
| --- | --- | --- | --- |
| `mvg` run 51119857300 | `c48bf8ac9` | 88 backend files | 3,223 passed, 1 failed, 10 expected failures, 19 skipped |
| `mvg` run 51144450023 | `5baf90bfa` | 12 backend files | 485 passed, 0 failed, 9 expected failures, 15 skipped |
| `mvg` run 51142328937 | `88f74f950` | web: typecheck, lint, 2,027 unit tests, build | passed |
| `mvg` run 51142887011 | `88f74f950` | team browser: `waiting-pass`, `second-check`, `line-review` | 5 passed |
| `mvl` | `88f74f950` to `f96de3cbb` | 90 backend files, one call per file, the enumeration in parts | 3,230 passed, 4 failed, 10 expected failures, 30 skipped |
| `mvr` | `88f74f950` | http browser: `line-review`, `review-state` | 9 passed |
| `mvr` | `88f74f950` | `test_one_verdict_at_every_exit.py` | 99 passed, 4 expected failures |
| `mvr` | `88f74f950` | `test_review_security_third_c_fx_verdictout_1_2026_12_23.py` | 5 passed |
| `mvr` | `88f74f950` | `test_review_security_third_fx_verdictout_1_2026_12_22.py` | 1 passed, 1 expected failure, 0 failed, 0 skipped |
| `mvr` | `88f74f950` | the three training cases of `test_crosscheck_paths.py` | 3 passed |
| `mvr` | `59674d8dc` | browser with the fake backend, 10 spec names | 88 passed |

The one hosted failure is `test_tls_and_supplied_pair`, which fails there on the base as well. The four `mvl` failures pass hosted and come from the Mac: `test_api_v2.py::test_same_class_across_korean_folder_spellings_keeps_its_first_name[NFC]` and `[NFD]`, `test_crosscheck_allowed_folders_2026_12_20.py::test_exact_filesystem_names`, `test_inspection_runs.py::test_inspection_upload_limit_counts_photo_bytes_and_bounds_multipart`.

Not run: the whole backend suite, the other browser specs, anything on a GPU, and the join with the finished cut.
