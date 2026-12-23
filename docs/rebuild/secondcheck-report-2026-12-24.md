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
| 1. A pass in the second check asks twice where the first review does; a reject is one press | One function for both, `passAsksTwice` (`web/src/domain/reviewOpinion.ts:112`), used at `ReviewMode.tsx:496`, which hands the sentence to the second check through the confirm guard (`passAsks`, `ReviewMode.tsx:500`). Second press: `act` (`SecondInspectionCheck.tsx:279`) | check spec, "모델이 불량으로 본 사진의 첫 합격에 동의하려면 한 번 더 누른다" (nothing is sent by the first press); `reviewOpinion.test.ts`; team walk (one press does not record the pass of an earlier rejected photo, a different opinion is one press) |
| 2. An earlier reject of a person asks twice, in both forms and in 다시 확인 | Server: `REJECTED_BEFORE` and `attach_earlier` (`inspection.py:1960`, `:1968`), field `rejectedBefore`. Page: `EarlierVerdict.tsx:15` and `passAsksTwice` | `test_a_photo_says_that_somebody_rejected_it_before_and_never_who`; team walk, first and second person |
| 3. 다시 확인 names the person's own earlier verdict | Field `ownEarlierVerdict` from `attach_earlier`; `EarlierVerdict.tsx:15` | `test_a_person_is_told_their_own_earlier_verdict_and_nobody_elses`; team walk, step "다시 연 사진은 본인의 앞선 판정만 말한다" |
| 4. One line says what was recorded | `line` (`SecondInspectionCheck.tsx:350`), sticky at the bottom of the side panel (`apply.css:369`) | check spec, "Z는 방금 기록한 답을 되돌리고 그 사진을 다시 연다"; team walk |
| 5. Undo of one's own last answer | Server: `own_agreement` and `undo_agreement` (`review_queue.py:959`, `:983`), `take_answer_back` (`review_claims.py:254`), called by `undo_inspection` (`inspection.py:2915`). Page: `undo` (`SecondInspectionCheck.tsx:221`) | `test_the_undo_of_an_agreement_takes_the_copy_out_of_the_pass_folder_and_the_pass_waits_again`, `test_the_undo_of_an_agreement_keeps_both_entries_and_corrects_the_receiver`, `test_the_undo_of_an_agreement_with_a_reject_leaves_the_reject`, `test_the_undo_of_a_pass_that_disputed_a_reject_leaves_the_reject`, `test_only_the_latest_entry_of_a_photo_is_taken_back`; check spec; team walk |
| 6. A settlement as a pass asks twice, on a photo seen for 0.4 s | `SettlePanel.tsx:159`; number of rejects: `settlement_state` (`opinions.py:133`); visible time: `Settlement.visibleMs` (`inspection.py:2936`) | adopt spec, "담당자는 이견이 남은 사진에서 남길 판정과 사유를 기록해 이견을 정리한다"; `test_the_visible_time_goes_with_the_settlement`; team walk |
| 7. No settlement while another person holds the photo | Server: the start of `settle_inspection` (`inspection.py:2942`, 409 `claimed`). Page: `Held` (`SettlePanel.tsx:143`) | `test_a_photo_somebody_else_holds_is_not_settled`; team walk |
| 8. The undo of a settlement | `canUndo` (`inspection.py:1955`); `SettlementUndo` (`SettlePanel.tsx:31`). The undo route itself needed no change | `test_the_undo_of_a_settlement_works_for_whoever_made_it`, `test_a_settlement_is_not_taken_back_after_somebody_answered_it`; adopt spec; team walk |
| 9. The reason stays free text | unchanged | |

A pass that is taken back leaves the pass folder through `live_copies.take_back`. Its correction is queued through `decision_records.announce`, which the agreement itself uses and which calls `queue_notice`.

A taken-back agreement counts as an agreement nowhere (`test_an_agreement_that_was_taken_back_is_no_agreement_anywhere`). The inspection report lists it as "동의 후 되돌림" with its time.

## 3. Hunks in files shared with other branches

- `web/src/screens/inspection/ReviewMode.tsx`: the import of `EarlierVerdict`; two names in the import from `reviewOpinion`; the pass conditions replaced by `passAsksTwice` together with `checkGuard`; one line `<EarlierVerdict>` under `<RecordedVerdict>`; the value of `ConfirmGuardContext.Provider`; the properties of `LastSettlement` and `SettlePanel`, and `visibleMs` in the settlement request.
- `web/src/screens/inspection/LineReview.tsx`: one property, `asks`, on `SettlePanel`.
- `web/src/screens/access/ProjectRoute.tsx`: `ClaimedReview` only, four small places: the import of `saidDecision`; `opened`, `item` and the state `answered`; the condition that calls a photo changed by somebody else; the property `onAnswered` on `SecondInspectionCheck`. A photo that the person has just answered or taken back is no longer reported as changed by somebody else. The third place also repairs an older defect, see section 4.
- `backend/api/v2/report_tables.py`: `inspection_checks` only: the total, the rows of taken-back agreements and the summary.
- `backend/api/v2/review_claims.py` was not on the list of the task and not on the forbidden one: `undone_answers`, `take_answer_back`, and `inspection_check_version`, which now also changes when an answer is taken back.
- `web/src/screens/inspection/useConfirmGate.ts`: one optional property on the guard's type.

- `web/src/styles/apply.css`: one rule, the recorded line of the second check at the bottom of the side panel.
- New files: `EarlierVerdict.tsx` (rulings 2 and 3) and `ArmedNote.tsx` (the sentence of a second press, scrolled into view in the side panel), both in `web/src/screens/inspection/`.

No file on the forbidden list was changed. `access.py` and `line_inference.py` were not changed.

## 4. What the browsers found, and what was changed for it

- **A waiting pass always opened as "changed" in the form that shows the first opinion.** The page compared the first person's word with the photo's present decision. For a pass that waits for its second person the server says re-check there, so on a real server the check could not be opened from 오늘. This was so before this branch. The page now compares what the first person said (`saidDecision`).
- **A disputed photo has another number in the list** (`blocked/…` instead of `inspection/…`). The undo tries both when it takes the photo again.
- **Very fast answers.** When the server answered at once, the page lost the answer it was to name. The answer is now handed on with the step to the next photo, and the undo waits while an answer is being stored.
- **At 1366x768 the recorded line and the sentence of the second press were below the visible part of the side panel.** The line now stays at the bottom of the panel, the sentence is scrolled into view, and the note field is below the buttons.

@@RUNS@@

## 7. Left open

- **The assistant's card for an undo.** `_from_inspection` in `backend/assistant/decision_preview.py` (the line `view["recordedAs"] = …`) asks the photo's history, which does not hold a second person's agreement. For somebody who takes back their own agreement it answers `disagreement`. The coordinator asked me not to change that file. The wrong sentences are `disagreement` and `disagreementNote` in `web/src/messages.assistantLocal.ts`: "다른 의견으로 기록 · …" and "되돌리기가 아닙니다. 다른 사람이 확정한 판정이므로 되돌리지 않고 …".
- **The line page.** Its settlement has the second press and the 0.4 s. It has no refusal while another person holds the record, no visible time in the request and no undo, because `line_inference.py` was not to be changed. That is left to row R30.
- **A reject given in the ordinary review.** With the usual setting an inspector gets a waiting pass as an ordinary re-check. Their pass can be taken back there. Their reject becomes a dispute, and the ordinary review offers no undo line for it, as before.
- **A second check opened from 오늘 after its author took back a dispute** has an older number than the photo and opens as "changed". This was so before. The page's own undo goes around it.
- **A different opinion is not told back as a reject.** In the form that shows the first opinion the second person presses 다른 의견, and the product keeps that as a word against the pass that did not say 불합격 (`stated` in `opinions.py`). When such a person opens the photo again, the page says that it was rejected before, and does not say "앞서 직접 불합격으로 판정하신". In the hidden form they pressed 불합격 themselves, and the page names it.
- **The picture** `docs/manual/images/second-check.png` was taken before this change and does not show the new line.
- `AGENTS.md`, which the task names, is not in the tree; I followed `CONTRIBUTING.md`.
