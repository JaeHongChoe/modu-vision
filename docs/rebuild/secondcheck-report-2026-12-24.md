# Report: the last press before a part leaves (branch `fx-secondcheck-1`, 2026-12-24)

Rows S178, S181, S189 and the page half of S122. Base: `rc-guard-1` at `a403cf565`.

A part can leave after three presses of a person: the first pass, the second person's pass, and a manager's settlement of a dispute as a pass. Only the first one was protected against a slip. Now all three are, the second person sees what was recorded, and both later presses can be taken back.

## 1. What the undo did before and does now

"Undo" here is `DELETE …/photos/{pid}/decision`. The table is about a second person who takes back their own last answer.

| First person | Second person's answer | Before | Now |
| --- | --- | --- | --- |
| pass or reject | the same | The route knew only the first person's decision, so it recorded a **disagreement** with it. The agreement stayed on record. | Only the agreement is taken back. The first person's decision waits for a second person again. The answer and its undo stay on record with names and times. For a pass, the copy leaves the pass folder and a receiver that was told of the pass gets its correction. |
| reject | pass (a dispute) | The word was taken back and the reject stood. | The same. |
| pass | reject (a dispute) | The word was taken back and the photo stayed a re-check (`decision_undone`). | The same, by rule 6 of `verdicts.py`: no undo brings a pass back. The page now says so in one sentence instead of sounding as if the photo waited as before. |

**Who can give the remaining look at a site with only two inspectors.** After the last row the photo needs a pass and then the check of another person. The second inspector passes it, and the first inspector may be the other person. No third person is needed. `test_the_undo_of_a_reject_given_as_the_second_person_leaves_the_photo_in_re_check` walks this.

An agreement can be taken back only while it is the latest entry of the photo. After somebody else has said something, the undo is a disagreement again, as on any decision of another person, and the second-check page refuses to send it.

## 2. The rulings

Server tests are in `backend/tests/test_secondcheck_undo_2026_12_24.py` unless another file is named. The browser specs with invented data are `web/e2e/second-check.spec.ts` ("check spec") and `web/e2e/adopt.spec.ts` ("adopt spec"). The walk of two inspectors and a lead on a real team server is `web/e2e-team/second-check-undo.spec.ts` ("team walk").

| Ruling | Where | Proved by |
| --- | --- | --- |
| 1. A pass in the second check asks twice where the first review does; a reject is one press | The conditions are one function, `passAsksTwice` in `web/src/domain/reviewOpinion.ts`, used by `ReviewMode.tsx` for both. `ReviewMode.tsx` hands the sentence to the second check through the confirm guard (`passAsks`). Second press: `act` in `SecondInspectionCheck.tsx` | check spec, "모델이 불량으로 본 사진의 첫 합격에 동의하려면 한 번 더 누른다"; `reviewOpinion.test.ts`; team walk |
| 2. An earlier reject of a person asks twice, in both forms and in 다시 확인 | Server: `REJECTED_BEFORE` and `attach_earlier` in `inspection.py`, field `rejectedBefore`. Page: `EarlierVerdict.tsx` and `passAsksTwice` | `test_a_photo_says_that_somebody_rejected_it_before_and_never_who`; team walk, first and second person |
| 3. 다시 확인 names the person's own earlier verdict | Field `ownEarlierVerdict` from `attach_earlier`; `EarlierVerdict.tsx` | `test_a_person_is_told_their_own_earlier_verdict_and_nobody_elses`; team walk, step "다시 연 사진은 본인의 앞선 판정만 말한다" |
| 4. One line says what was recorded | `line` in `SecondInspectionCheck.tsx` | check spec, "Z는 방금 기록한 답을 되돌리고 그 사진을 다시 연다"; team walk |
| 5. Undo of one's own last answer | Server: `own_agreement` and `undo_agreement` in `review_queue.py`, `take_answer_back` in `review_claims.py`, called by `undo_inspection`. Page: `undo` in `SecondInspectionCheck.tsx` | `test_the_undo_of_an_agreement_takes_the_copy_out_of_the_pass_folder_and_the_pass_waits_again`, `test_the_undo_of_an_agreement_keeps_both_entries_and_corrects_the_receiver`, `test_only_the_latest_entry_of_a_photo_is_taken_back`; check spec; team walk |
| 6. A settlement as a pass asks twice, on a photo seen for 0.4 s | `SettlePanel.tsx`; number of rejects: `settlement_state` in `opinions.py`; visible time: `Settlement.visibleMs` in `inspection.py` | adopt spec, "담당자는 이견이 남은 사진에서…"; `test_the_visible_time_goes_with_the_settlement`; team walk |
| 7. No settlement while another person holds the photo | Server: first lines of `settle_inspection` (409 `claimed`). Page: `Held` in `SettlePanel.tsx` | `test_a_photo_somebody_else_holds_is_not_settled`; team walk |
| 8. The undo of a settlement | `canUndo` from `attach_settlements`; `SettlementUndo` in `SettlePanel.tsx`. The undo route itself needed no change | `test_the_undo_of_a_settlement_works_for_whoever_made_it`, `test_a_settlement_is_not_taken_back_after_somebody_answered_it`; adopt spec; team walk |
| 9. The reason stays free text | unchanged | |

A pass that is taken back leaves the pass folder through `live_copies.take_back`. Its correction is queued through `decision_records.announce`, which the agreement itself uses and which calls `queue_notice`.

A taken-back agreement counts as an agreement nowhere (`test_an_agreement_that_was_taken_back_is_no_agreement_anywhere`). The inspection report lists it as "동의 후 되돌림" with its time.

## 3. Hunks in files shared with other branches

- `web/src/screens/inspection/ReviewMode.tsx`: the import of `EarlierVerdict`; two names in the import from `reviewOpinion`; the pass conditions replaced by `passAsksTwice` together with `checkGuard`; one line `<EarlierVerdict>` under `<RecordedVerdict>`; the value of `ConfirmGuardContext.Provider`; the properties of `LastSettlement` and `SettlePanel`, and `visibleMs` in the settlement request.
- `web/src/screens/inspection/LineReview.tsx`: one property, `asks`, on `SettlePanel`.
- `web/src/screens/access/ProjectRoute.tsx`: `ClaimedReview` only. A photo that the person has just answered or taken back is not reported as changed by somebody else (`ownAnswer`).
- `backend/api/v2/report_tables.py`: `inspection_checks` only: the total, the rows of taken-back agreements and the summary.
- `backend/api/v2/review_claims.py` was not on the list of the task and not on the forbidden one: `undone_answers`, `take_answer_back`, and `inspection_check_version`, which now also changes when an answer is taken back.
- `web/src/screens/inspection/useConfirmGate.ts`: one optional property on the guard's type.

No file on the forbidden list was changed. `access.py` and `line_inference.py` were not changed.

@@RUNS@@

## 6. Left open

- **The assistant's card for an undo.** `_from_inspection` in `backend/assistant/decision_preview.py` (the line `view["recordedAs"] = …`) asks the photo's history, which does not hold a second person's agreement. For somebody who takes back their own agreement it answers `disagreement`. The coordinator asked me not to change that file. The wrong sentences are `disagreement` and `disagreementNote` in `web/src/messages.assistantLocal.ts`: "다른 의견으로 기록 · …" and "되돌리기가 아닙니다. 다른 사람이 확정한 판정이므로 되돌리지 않고 …".
- **The line page.** Its settlement has the second press and the 0.4 s. It has no refusal while another person holds the record, no visible time in the request and no undo, because `line_inference.py` was not to be changed. That is left to row R30.
- **A reject given in the ordinary review.** With the usual setting an inspector gets a waiting pass as an ordinary re-check. Their pass can be taken back there. Their reject becomes a dispute, and the ordinary review offers no undo line for it, as before.
- **A second check opened from 오늘 after its author took back a dispute** has an older number than the photo and opens as "changed". This was so before. The page's own undo goes around it.
- **The picture** `docs/manual/images/second-check.png` was taken before this change and does not show the new line.
- `AGENTS.md`, which the task names, is not in the tree; I followed `CONTRIBUTING.md`.
