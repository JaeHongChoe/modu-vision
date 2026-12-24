# Report: the last press before a part leaves (branch `fx-secondcheck-1`, 2026-12-24)

Sections 1 to 7 describe the first round. The second round is section 8, the third section 9.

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
| 5. Undo of one's own last answer | Server: `own_agreement` and `undo_agreement` (`review_queue.py:959`, `:983`), `take_answer_back` (`review_claims.py:254`), called by `undo_inspection` (`inspection.py:2915`). Page: `undo` (`SecondInspectionCheck.tsx:221`) | `test_the_undo_of_an_agreement_takes_the_copy_out_of_the_pass_folder_and_the_pass_waits_again`, `test_the_undo_of_an_agreement_keeps_both_entries`, `test_a_receiver_that_was_told_the_pass_is_told_once_that_the_part_waits_again`, `test_a_pass_that_was_taken_back_before_it_was_sent_is_never_sent`, `test_the_undo_of_an_agreement_with_a_reject_leaves_the_reject`, `test_the_undo_of_a_pass_that_disputed_a_reject_leaves_the_reject`, `test_only_the_latest_entry_of_a_photo_is_taken_back`; check spec; team walk |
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

## 5. What I ran

The whole backend suite was **not** run. No check ran on the Mac.

| What | Where | Run | Result |
| --- | --- | --- | --- |
| Page checks: typecheck, lint, unit tests, build (`3d67f86a5`, the last commit with code) | hosted | 51436511629 | passed |
| Team walks on a real server (`3d67f86a5`): second-check-undo, second-check, waiting-pass, crosscheck-guard, review-claude-guard | hosted | 51437096750 | 7 passed |
| Browser specs with invented data (`3d67f86a5`): second-check, adopt | hosted | 51438646416 | 19 passed |
| Browser specs against the real core (`3d67f86a5`): review-state, calibration, line-review | hosted | 51441348346 | 25 passed |
| 15 backend test files that name `review_queue`, the one server module changed after the 92-file run (`3d67f86a5`) | hosted | 51444449657 | 1873 passed, 1 failed, 28 errors, 14 expected failures, 3 skipped; every failure is in the first file named below |
| 92 backend test files that name a changed module (`e9c908b42`) | hosted, 3 processes | 51416663357 | 3891 passed, 6 failed, 28 errors, 54 expected failures, 19 skipped |
| `test_review_security_third_fx_verdictout_1_2026_12_22.py`, which the hosted tool leaves out | development server | – | 1 passed, 1 expected failure |
| `test_secondcheck_undo_2026_12_24.py`, `test_day_one_routing.py` (`3d67f86a5`) | development server | – | 59 passed |
| Nine browser specs with invented data (`7c5471f51`): second-check, adopt, crosscheck-review-guard, review-claude-guard, review-dwell, review-state, review-steady, project-access, label-quality | hosted | 51406180985 | 81 passed |
| The new team walk, first complete pass (`14121b901`) | hosted | 51415250747 | 1 passed |

**The failures of run 51416663357, one by one.**

- **Not from this branch.** `backend/tests/test_crosscheck_guard_2026_12_22.py`: 28 errors and `test_holding_other_blind_checks`, all "503" from the decision request that follows the restoring of a copied project folder. On the base `a403cf565` the same file gives the same list, name by name: 1 failed, 23 passed, 11 expected failures, 28 errors on both. The file therefore proves little about this branch or its base until it is repaired. (Repaired since by `rc-guard-1`; see section 8.)
- **Not from this branch.** `backend/tests/test_review_verdict_fourth_fixes_2026_12_20.py::test_a_second_person_who_takes_a_disagreement_back_is_asked_again` is answered 422 `part_check_not_for_photos`. The base fails in the same way. (Repaired since; see section 8.)
- **The hosted machine only.** `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`: `deploy/install` ends with 1 there. It passes on the development server with this branch and with the base.
- **From this branch, repaired.** `backend/tests/test_day_one_routing.py::test_second_opinion_releases_just_the_current_reject_for_evidence`: the new undo took the person's name from another helper than the rest of the undo route. Both give the same name in the product; the test replaces one of them.
- **Two wrong expectations in my own new tests, repaired.** One read the stored text of the queue, which is written anew when it is sent. Two new tests now ask at the receiver itself. The other took the model's verdict in a row for the person's.

Earlier hosted runs of this branch that failed, all repaired since: 51388066742 (backend), 51396120044 (lint), 51397506926 (browser), and 51398295337, 51400712225, 51401987917, 51407050829, 51408195368, 51409683549, 51410872259, 51412156185, 51413751361 (the new team walk while it was being written).

## 6. What I looked at

With invented data, at 1366x768 and 1920x1080, each as a picture: the second check in the hidden form with the recorded line and the sentence of the second press; the same photo opened again after Z; the finished check with its undo; the shown form waiting for the second press; a photo opened again after a different opinion was taken back; the settlement waiting for its second press; the settled photo with its undo; the settlement panel while somebody else holds the photo; and an ordinary re-check that names the person's own earlier verdict and an earlier reject. For the last two the invented server was made to say so by a temporary change that is not in the branch.

At 1366x768 the first pictures showed the recorded line and the sentence of the second press below the visible part of the panel. After the change named in section 4 everything that a person needs for the decision can be read at both sizes without scrolling. I did not photograph the settlement on the line page.

## 7. Left open

- **The assistant's card for an undo.** `_from_inspection` in `backend/assistant/decision_preview.py` (the line `view["recordedAs"] = …`) asks the photo's history, which does not hold a second person's agreement. For somebody who takes back their own agreement it answers `disagreement`. The coordinator asked me not to change that file. The wrong sentences are `disagreement` and `disagreementNote` in `web/src/messages.assistantLocal.ts`: "다른 의견으로 기록 · …" and "되돌리기가 아닙니다. 다른 사람이 확정한 판정이므로 되돌리지 않고 …".
- **The line page.** Its settlement has the second press and the 0.4 s. It has no refusal while another person holds the record, no visible time in the request and no undo, because `line_inference.py` was not to be changed. That is left to row R30.
- **A reject given in the ordinary review.** With the usual setting an inspector gets a waiting pass as an ordinary re-check. Their pass can be taken back there. Their reject becomes a dispute, and the ordinary review offers no undo line for it, as before.
- **A second check opened from 오늘 after its author took back a dispute** has an older number than the photo and opens as "changed". This was so before. The page's own undo goes around it.
- **A different opinion is not told back as a reject.** In the form that shows the first opinion the second person presses 다른 의견, and the product keeps that as a word against the pass that did not say 불합격 (`stated` in `opinions.py`). When such a person opens the photo again, the page says that it was rejected before, and does not say "앞서 직접 불합격으로 판정하신". In the hidden form they pressed 불합격 themselves, and the page names it.
- **The picture** `docs/manual/images/second-check.png` was taken before this change and does not show the new line.
- `AGENTS.md`, which the task names, is not in the tree; I followed `CONTRIBUTING.md`.

## 8. Second round

Four small things and one point of the examiner (P1), each a commit of its own. `ReviewMode.tsx` got one argument in one call, no mark-up and no handler.

| Thing | What changed | Proved by |
| --- | --- | --- |
| The two repaired guard files | `rc-guard-1` merged at `d2cfe0b3a`. The 28 errors and 2 failures that section 5 calls "not from this branch" are gone. | Hosted run 51449860807: 37 passed, 31 expected failures, nothing else |
| S230, the person who agreed | They read "이 판정에 동의했습니다 · their own name". Everybody else reads "다른 사람이 이 판정에 동의했습니다", as before. The server says only "this opinion is yours" (`secondOpinionOwn`), and only to the person themselves; the name on the page is the reader's own account, so no answer carries a name it did not carry before. | `test_only_the_person_who_agreed_is_told_that_the_agreement_is_theirs` (first person, second person, third reader, check switched off); `SecondCheckNotice.test.tsx`; team walk, step "동의한 본인에게만 본인의 동의라고 말한다" |
| S231, the decided line | First what the person did, then what the photo is: "합격 의견을 냈습니다 · 두 번째 확인을 기다립니다 · name · time". No line says that 재검 was confirmed. (`decidedLine` in `messages.review.ts`) | `SecondCheckNotice.test.tsx`; team walk |
| S238, first half | The state of the second check has no loading text any more. While it is read again the last answer stays; before the first answer the photo's own row speaks. With the check switched off the line says nothing of it. | `SecondCheckNotice.test.tsx` with a server that never answers; team walk, which watches the line from the press on and finds one text |
| P1, the same undo sent twice | See below. | `test_the_same_undo_sent_twice_takes_the_agreement_back_and_says_nothing_else`, `test_an_undo_records_what_its_sender_expects_or_nothing`, `test_an_undo_without_a_word_of_what_it_expects_is_a_disagreement_with_somebody_elses_decision` |

**P1.** `DELETE …/decision` takes an optional `records` with the value `undo` or `disagreement`, the word the photo's row already carries as `undoRecords`. When the request would record the other one, nothing is recorded and the answer is 409 `undo_records_changed`. All three undos of the page send it: the first review, the second check, the settlement.

**A client that does not say what it expects** keeps today's behaviour with one exception. An undo on another person's decision is documented as a disagreement, and the repeat of every other undo carries an old number and gets `revision_conflict`. Only the undo of an agreement leaves the number as it was. So whoever has taken an agreement back at this number is read as expecting an undo, and the repeat is refused. If they do want to disagree afterwards, they say `records=disagreement`, as the page does. I did not refuse every silent request, because that would break existing callers without preventing any other false record. In the hidden form the answer stays 409 `no_decision`, so nobody learns there that a pass waits.

**Left out: the sentence for a person who pressed 다른 의견.** It needs more than the message and one condition in `EarlierVerdict.tsx`. The row of a disputed photo does not say who disagreed, and the server names a person's own earlier verdict only when they stated one (합격 or 불합격). It would take a new value in the server's answer, in the contract and in the generated types.

**More hunks in shared files**, in addition to section 3:

- `backend/api/v2/inspection.py`: two lines in `attach_second_checks` (S230); for P1 the keyword `records` and one line in `change_decision`, and the parameter with its two uses in `undo_inspection`.
- `backend/api/v2/inspection_contract.py` and `web/src/api/generated.ts`: `secondOpinionOwn`.
- `backend/api/v2/review_claims.py` (`own_opinion`, `took_back`, `require_records`) and `review_queue.py` (`undo_agreement`, `expected_records`).
- `backend/assistant/approval_values.py`: `records` stands beside `revision` as a value that is checked and not shown on the card.
- `web/src/screens/inspection/ReviewMode.tsx`: the fourth argument of the one call of `decidedLine`. `useDecisions.ts` and `SettlePanel.tsx`: `records` in the undo request.

At the merge with `rc-drift-1` an undone answer must not count again in `opinions.py` (`_agreed`, `agreements`, `kept`).

**What I looked at**, at 1366x768 with invented data and a temporary change that is not in the branch: the waiting pass, the agreement as the first person and as the person who agreed, and the check switched off. The lines wrap inside the side panel and nothing is cut off. At 1366x768 the decided line of a waiting pass takes two lines.

### What I ran

The whole backend suite was **not** run. No check ran on the Mac. All runs below except the first are on `132c329ee`, the last commit with code.

| What | Where | Run | Result |
| --- | --- | --- | --- |
| The two repaired guard files (`f0342cfeb`) | hosted | 51449860807 | 37 passed, 31 expected failures |
| Page checks: typecheck, lint, unit tests, build | hosted | 51453731856 | passed |
| Team walks: second-check-undo, second-check, waiting-pass, crosscheck-guard, review-claude-guard | hosted | 51457692783 | 7 passed |
| Browser specs with invented data: second-check, adopt, review-steady, field-evidence, review-state | hosted | 51459677587 | 55 passed |
| 102 backend test files that name a changed module or the undo | hosted, 3 processes | 51461068801 | 4038 passed, **2 failed**, 74 expected failures, 22 skipped |
| `test_review_security_third_fx_verdictout_1_2026_12_22.py`, which the hosted tool leaves out | development server | – | 1 passed, 1 expected failure |
| `test_first_opinion_unseen_2026_12_22.py`, after its failure above | development server | – | 31 passed |

The two failures of run 51461068801:

- `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`: the hosted machine only, as in section 5.
- `backend/tests/test_first_opinion_unseen_2026_12_22.py::test_taking_back_a_reject_of_somebody_else_is_the_second_opinion_and_the_photo_a_recheck`: most likely a chance match in the test. It stores a visible time of 617 ms and then asks that the three digits "617" stand nowhere in nine answers. Those answers also carry random ids and hashes, up to about 250 characters each. A leak of the stored value would show every time. In six repeats on the development server I searched all nine answers: neither "617" nor `visibleMs` was in any of them. The hosted log cuts the answer off before the match, so I could not see the match itself. The test is not of this branch and I left it as it is; it can fail again by chance until it asks for the field instead of the digits.

## 9. Third round

The examiner sent `a06a087c2` back with three points.

**R1. Only an agreement is told as one's own.** `secondOpinionOwn` asked who gave the latest stored second answer, not what the answer was. It is now true only when the outcome `agreed` of the decision that stands rests on an agreement the asking person gave as the second person (`agreed_by` in `review_claims.py`). In the ordinary case that is the agreement with the photo's latest decision. In every other case the photo's whole history is read, with the same reading that decides whether a settled pass is agreed.

*The state the examiner named.* First person passes, second rejects in the second check, first passes again, a manager settles as a pass. Nobody gets the field now. The new test on the old code shows that the person told "이 판정에 동의했습니다" could also be the first one: their pass over the reject is stored as a second answer too.

*The second state: can the answer found be an agreement with an earlier decision that no longer stands?* Yes, in two ways, and they differ:

- The author of the agreement **rejected the photo afterwards** in the ordinary review. Their stored answer still says `agree`, but they hold another opinion now and the settled pass does not rest on them. The field is false. Asking only whether the answer's `action` is `agree` would have missed this one.
- **Somebody else** disputed the pass after the agreement, and the pass was then given again and settled. The person who agreed never said otherwise, and their good is still among those the settled pass counts. The field stays true. This holds also where the goods of the two others would have been enough without theirs.

A region answer changes nothing here, as before. Tests, each asking all three people on a team server: `test_nobody_who_rejected_the_photo_is_told_that_they_agreed`, `test_an_agreement_its_author_went_back_on_is_not_told_as_theirs`, `test_an_agreement_a_settled_pass_rests_on_stays_its_authors`. All three fail on the code of `a06a087c2`.

**R2. The kept answer goes with the decision beside it.** While the second check is read again, the last answer stays only if the photo's decision is the same as well; otherwise the photo's own row speaks (`whileRead` in `SecondCheckNotice.tsx`). One case in `SecondCheckNotice.test.tsx` covers both directions, after an agreement and after it was taken back.

**R3. The look**, on a throwaway team server with generated pictures, at 1366x768 and 1920x1080: the waiting pass as the first person; the agreement as the first person and as the person who agreed; the photo of R1 as the person who rejected it. That person now reads "확정함: 합격 · the manager's name · time" and "두 사람 확인 동의 · … · 다른 사람이 이 판정에 동의했습니다.", with the button "다른 의견으로 기록" below. The first person and the manager read the same sentence on that photo. The lines wrap inside the side panel at both sizes, and no line of the decision is cut off.

**Hunks in shared files:** one changed line in `backend/api/v2/inspection.py` (`attach_second_checks`), and a comment in `inspection_contract.py`. `ReviewMode.tsx` is unchanged.

R4 (the assistant's card after an agreement was taken back) goes with row R49, not here.

**What I ran.** The whole backend suite was **not** run, and no check ran on the Mac. All on `248cbddb5`, the last commit with code, on the hosted lane:

| What | Run | Result |
| --- | --- | --- |
| `test_secondcheck_undo_2026_12_24.py` (with the three new cases), `test_crosscheck_resultcounts_2026_12_22.py` | 51483191613 | 50 passed, 2 expected failures, 12 skipped (the skipped ones need modules that are not in this branch) |
| Page checks: typecheck, lint, unit tests, build | 51483895509 | passed |
| Team walk `second-check-undo.spec.ts` | 51484827289 | 1 passed |

**After the acceptance of `4c1eb8729`** (`e60fa800d`): `agreed_by` asks which tables the inspection's file has, as `_settled_outcomes` does, and answers False when the file cannot be read that way, so it can no longer fail the list of photos. By reading, no file of an earlier version reaches that part without a table: without `status_items` or `decisions` no photo has the outcome `agreed`, and the list reads `run` before any photo; only a damaged table could have raised an error there.
`test_an_agreement_a_settled_pass_rests_on_stays_its_authors` now also asks copies of its file without each of these tables, and a file whose tables have another form. Hosted run 51488015261: 26 passed.
