**Verdict: do not sign.** Two MAJOR findings. W1 is older than this repair, but the repair removes the only re-check the receiver would have seen in one of its orders; W2 comes from the repair.

Read: the nine commits fabf52466e to 95360b163d, on 99d4fd249c. Cases: `backend/tests/test_crosscheck_notices_2026_12_30.py`.

| No. | Severity | Place | Input | Answer of the product | Required | Case |
|---|---|---|---|---|---|---|
| W1 | MAJOR (release as shipped) | `backend/api/v2/pass_stops.py:617` (`_actions_read`: a deleted inspection has nothing unread) with `backend/api/v2/carried.py:2539` (`_as_it_reads` returns for a deleted inspection) and `backend/api/v2/lifecycle.py:642` (`delete_inspection` does not ask whether a photo is still to be compared) | A person's pass whose action nobody can read any more; its inspection is archived, and deleted before the comparison was made or after it failed | The record in the ledger still says 합격, and after the deletion nothing holds it. Comparison pending: the receiver gets 합격 and never a 재검. Notice not deferred (as before R661), or comparison failed: 재검 first, then 합격 with a higher `noticeRevision` | The photo stays a re-check after the deletion: compare what is named (`carried.OWED`) before the deletion is stored, or refuse the deletion until that was possible | `test_an_inspection_deleted_before_its_comparison_tells_no_pass` (three orders) |
| W2 | MAJOR by its effect; the trigger is rare | `backend/api/v2/carried.py:2425` (`comparing_action`) with `:2300` (`_later`) | A page names the photo while the server cannot start a thread; later the worker starts for another project | `_later` empties `_tasks`, but `_named` keeps the photo. The worker is alive, so `comparing_action` answers yes, although no work is queued. The 재검 is put off by 5 s again and again and is not counted as held (`held=0`). It ended in the case only when new background work of the same project was queued | The notice waits only while work for its project is queued or running. Otherwise it is due | `test_a_mark_without_work_does_not_keep_the_recheck` |

## A. One notice at a time (R661)

- Holds, by cases: a comparison that fails leaves the 재검 due, and the next word has a higher revision (release shipped and opened). A stop of the server while the notice waits loses nothing: the queue and the mark in the folder survive, and the next start sends one complete 재검. A file locked by another writer delays the 재검 by about 6 s with the shipped loops running (6.1 s and 6.2 s in two runs on the development server, load about 24 when the first of them started).
- Holds, by reading: the record is read and `comparing_action` asked under the project lock that the comparison needs, so no old record is taken for a new one. `_claim` gives other content a new revision. Mail carries operating alerts and no verdicts. A line record never enters this wait (`actions_read` is asked of inspected photos only).
- A wait that ends but can be long: the one worker serves all projects in turn, so a notice also waits for named photos of other projects. Not measured. `carried.idle(drop=True)` leaves the same mark as W2, but only while the service stops.

## B. Session renewal (R664)

- Holds, by cases: a run started 10 s before the absolute limit does not move the limit, and after it the answer is 401. A clock set back by 200 s renews nothing, by 400 s ends the session (`CLOCK_SLACK` is 300 s). A disabled member gets 401.
- By reading: every request other than GET and HEAD renews, not only the start of a run (`backend/team_server.py:371`). The timers and `refetchInterval` reads I followed in `web/src` use GET. Without a press the training page sends two POSTs for a time estimate (`web/src/api/hooks.ts:1575`, `:1590`), when it opens or the choice changes, not on a timer. Automatic saves follow an edit.
- A running assistant sends its own requests with the person's cookie, so a run that writes can renew the session after the person left. The absolute limit still ends it. I did not measure how long such a run can last.

## C. The changed tests and the shared fixture (R672, R688)

- The product is safe in the unfavourable order. In operation nobody confirms by hand: the loop of the drift watch does, after a full window of 200 photos of that input. Under the shipped watch with its loop running, the first three photos of a new line are 재검 with `drift_collecting`, and no 합격 is sent. A confirmation lost while a photo is scored gives 재검 with `drift_calculation_failed`.
- The author's case for the unfavourable order does reach the product: it confirms inside `predict`, after the policy was frozen, and expects 재검 with `pass_candidate_held`. That is right.
- With the fault put back (an unlearned defect label stops nothing), one changed case of each of four files still fails: F4, the edge labels, the last photo (`patch_photo`), the refused key. They fail on the reason: another hold (`pass_candidate_held`) keeps the photo a re-check there. The questions are the same as before.
- The fixture replaces `drift_watch.tick` for the whole test. Its cases therefore say nothing about the watch working beside a label or a card; the `real_watch` cases do.

## D. The journey (R662) and the startup cases (R684)

- By reading: the journey fails if a pass leaves while automatic pass is closed, for any prediction and confidence. The reason is checked only for a good prediction from 0.6 on.
- By reading: the old `server` fixture was shared by the whole module, so projects damaged by earlier cases were named in the log at the next start, where the case expects exactly one. That is a fault of the tests. In the product each project is looked at on its own worker; the start waits at most 30 s for the first looks. The case with a good project beside a damaged one is kept.

## E. The author's new cases

- Each fails without its rule, shown by cases: the single notice when nothing is deferred, the failed comparison when the notice is always deferred, the renewal when `touch` does nothing.
- Missing before this reading: a deletion while the comparison is owed (W1), and a mark without work (W2).

## Runs

Development server (`mvr`), one process, because `xdist` is not installed in the backend environment there now. Final file, whole: 17 passed, 4 expected failures (W1 three, W2 one), 0 failed. The four findings with `--runxfail`: 4 failed, each with the answer in the table. An earlier version of the file: 9 passed, 4 failed (the same findings before they were marked, and one wrong status code of my own case, 404 for 405). Two starts before that ran no test (no `python` on the path, no `xdist`). Of the author's cases seven ran, only inside my file and only with a rule taken away.

## Not checked

The author's files as a whole, the journey end to end, the startup cases of R684 by a run, the whole backend suite, hosted and browser runs, sign-out in one tab while a run works in another, a member removed from a project or given a lower role during a run, a project (not an inspection) deleted while a notice waits, and the wait under a long queue of the worker.

# Second reading: W1 and W2 after the repair

**Verdict: do not sign.** W1 and W2 are closed in every order they were reported in. W3 is what W1 left open: the same false pass, for a photo no exit had met before the deletion. The page and the assistant do not reach it. A direct call of the documented API does.

Read: `93ffdba077` (W1) and `71919d3d63` (W2), merged as 8e7a545d0d, on the joint head 3b9deb924a. No product file was changed.

| No. | Severity, for whom | Place | Input | Answer of the product | Required | Case |
|---|---|---|---|---|---|---|
| W3 | MAJOR by its effect, narrow reach. For the receiver, and for whoever deletes inspections by a script | `backend/api/v2/carried.py:2560` (`settle_before_removal` takes photos only from `_found`, and reads the history only if the file `.read-again` exists), `backend/api/v2/pass_stops.py:626` ("read and archived before it was deleted") | A person's pass whose action cannot be read; no exit has read the photo since. Archive, then `DELETE /inspections/{jid}` without `expectedReviewCount` | The inspection is gone. The ledger and the day's count say 합격. A queued 합격 is sent, one already received is never corrected | Read the histories (`photo_history.unreadable(db)`) at every deletion, not only when something was named before | `test_an_inspection_deleted_before_anybody_met_the_photo_leaves_no_pass` (`no page`, two orders) |
| W4 | MINOR. For who deletes a project | `backend/api/v2/decision_records.py:3142` (`settle_removal`) with `:3187` (`_waiting_action`) | The receiver has the 합격 of such an unmet photo and answers normally. The project is deleted | `_corrections` meets the photo only after the settlement, so its correction is deferred for the comparison. The first approval is refused with 409 and "전송하지 못한 판정 정정 통보가 1건", although nothing was tried. After the comparison the second approval succeeds and the 재검 has arrived | Settle such photos before the corrections are collected (the repair of W3 would do it) | `test_a_project_with_a_photo_nobody_met_is_deleted_at_the_first_approval` |
| W5 | MEDIUM. For the administrator who must tell the receiver's side by hand | `backend/api/v2/project_removal.py:143` (`write_record`), `web/src/api/http/index.ts:743` (`deleteProject`) | The notice was switched off, the project deleted with corrections not delivered | `removed.undeliveredCorrections` is only in the HTTP answer. The web client drops it, `deleted-projects.jsonl` does not have it, and the project is gone. The receiver keeps passes that were taken back, and nobody is told | Keep the number in the record of the deletion and say it in the message after the deletion; better also before the approval | `test_the_number_of_undelivered_corrections_stays_with_the_deletion` |
| W6 | MINOR. For the operator | `backend/api/v2/decision_records.py:3199` (`held=1`) with `:2890` (`NOTICES_HELD`) | A notice waits up to five seconds for the comparison; the operation page is read meanwhile | "프로젝트 설정을 읽을 수 없어 합격 통보를 보류했습니다…" with the reason `project_unreadable`. The settings are readable | A reason and sentence of its own, or do not count this short wait there | `test_the_sentence_of_the_five_seconds_names_the_comparison` |
| W7 | MINOR, by reading only. For a project manager who is no server administrator | `backend/api/v2/decision_records.py:3184` (the sentence), `web/src/screens/admin/AdminScreen.tsx` (administrators only) | A manager is refused with `corrections_pending` | "설정에서 통보를 해제하십시오". The server lets a manager switch the notice off, but the page for it opens for server administrators only | Say who can do it, or give managers the page | none |

## W1 and W2

- **W1 closed** for every photo that was met: comparison pending, notice not deferred, comparison failed, and after a restart (only `.read-again` names the photo). The first three ran with the release as shipped and opened, the restart only as shipped. With `settle_before_removal` taken out the case fails again with 재검 and then 합격.
- **W2 closed**, twice over: a name counts only with a task of its project, and the wait has one deadline in the ledger. With both taken out the case fails again with no notice at all. I did not try either protection alone.
- Both were taken out by a patch inside `test_the_cases_of_w1_and_w2_fail_without_their_repair`, so the proof stays in the file.

## The four changes in my file

1. The import of the assistant merge file is optional, and its one case is skipped where that file is absent: same question. It ran here.
2. The mark of W2 is gone, the body is unchanged: same question.
3. The mark of W1 is gone, and the case is stronger: exactly one 재검 with both reasons, an empty queue, the day's count, the ledger row and the work list; also with the release opened.
4. The stop of the server while a notice waits now has a real task beside the name. That is needed, because a bare name defers nothing any more. Same question.

## The five questions

1. **Order of deletion.** Apart from W3 I found no order that leaves a pass or two different last notices. A refused project deletion, by either way (compared, or ledger only with the limit set to 0), with or without a restart before the later comparison, ends in 재검 with the same two reasons; a repeated notice has the same text and the same or a higher revision. The product cannot take a deletion back. Only a backup from before it can: the restored server told 재검 with a higher revision than the deletion had, and its day count is 재검. **2,000 photos:** the author measured 1.9 s under the lock (5.6 s before). I did not measure a whole deletion of 2,000 photos; the removal of the files comes on top. My run of the author's case passed (100 photos: 0.37 s, load 24).
2. **A receiver that never answers** holds the project until somebody switches the notice off. The sentence names that way, but see W7. The number stays nowhere (W5). One approval sends for one second and then finishes the notice it is at; a notice can take 6 s (`webhook_transport.DELIVERY_SECONDS`), and the project lock is held for that time. 2,000 told records, of which 1,999 needed a correction, took 1.41 s in one approval (load 20) and left 1,995 for the ordinary sender. By reading: if the inspection file itself cannot be opened, the correction can never be written, so switching off is the only way although the receiver works; the sentence blames the delivery.
3. **The five seconds** limit the wait of the notice, not a request and not the comparison. The work goes on, and its complete result follows with a higher revision. At the end the page says nothing special: the count of held notices goes back; during the wait it gives the wrong cause (W6). The mark can be dropped while work is owed only in the harmless direction: the 재검 leaves early and complete. The photo stays named in `_found` and in `.read-again`.
4. **Rights.** Labeller, inspector and viewer get 403 before anything is counted or sent, with no word about corrections, and cannot switch the notice off. A manager gets the count. A person outside the project was not tried by a case.
5. **The release as shipped.** Passes given by a person, the notice address, both deletions, the refusal and the five seconds are all reachable: W3 to W7 are all in the shipped release. Line passes and automatic passes stay closed, so their corrections are not reachable.

## Runs of the second reading

Development server (`mvr`), one process. My file as committed: 39 passed, 5 expected failures (W3 two, W4, W5, W6), 0 failed; in the same run `test_opened_server` 4, `test_service_text_encoding` 5, `test_release_gate` 59 passed (107 passed, 5 xfailed in all). The author's file `test_notices_third_2026_12_30.py`: 25 passed, in the run before that. In that run and the earlier ones two of my own new cases failed on their own setup (the copies of one photo wait for a second person; a page of the restored server that my setup could not open). I corrected those cases; they are not findings.

## Not checked in the second reading

A browser (W5 and W7 are read from the web source), a receiver over a real connection, a complete deletion of 2,000 photos, a second address entered between a pass and its correction, two approvals at the same moment, the whole backend suite, the hosted lane.

# Third reading: W3 to W7 after the repair

**Verdict: not signed.** W3 to W7 are closed as reported, and I found no order left in which a receiver keeps a wrong pass; but the repair of W3 makes a project with one unreadable inspection file impossible to delete (W8), and in two situations the person who deletes is still not told of the corrections that are lost (W9, W10).

Read: fa611565bd, 927caa3042, 915204a993, 1aa3d620b4 and b924811470 on the joint head e702f46855. No product file was changed in this branch.

## 1. Closed or not

The proof is a group rollback, not one repair at a time: `carried.py`, `decision_records.py`, `lifecycle.py` and `project_removal.py` as they were before fa611565bd, in the working copy on the server only. Nothing else had changed in these four files since. For the web the changes of 927caa3042 in the two adapters were taken back.

| No. | State | Fails before, passes after |
|---|---|---|
| W3 | closed | `test_an_inspection_deleted_before_anybody_met_the_photo_leaves_no_pass` (`no page`, queued and received) |
| W4 | closed for the page and the API; for the assistant see W13 | `test_a_project_with_a_photo_nobody_met_is_deleted_at_the_first_approval` |
| W5 | closed for the page, the answer and the record; for the assistant see W9 | `test_the_number_of_undelivered_corrections_stays_with_the_deletion`, `test_the_three_counts_agree`, and one case each in `adapter.test.ts` and `fake.test.ts` |
| W6 | closed | `test_the_sentence_of_the_five_seconds_names_the_comparison` |
| W7 | closed; the right is unchanged | the author's `test_project_approval_settles_what_the_receiver_is_owed` (`retry`, `disabled`) asks for the new sentence |

The author's changes in my file only remove the four marks of W3 to W6. No assertion was changed, so each is as strong as before.

## 2. New findings

| No. | Severity, for whom | Place | Input | Answer of the product | Required | Case |
|---|---|---|---|---|---|---|
| W8 | MEDIUM, comes from the repair of W3. For who deletes a project | `backend/api/v2/carried.py`, `settle_before_removal`: the new reading of the histories stands outside the `try` that catches a file nobody can read | The file `run.sqlite` of one inspection is damaged. The project is deleted, with or without a receiver, and no pass was ever told | 503 `record_file_unreadable` at every approval: restore a backup. Before the repair the same project was deleted (200). `ending_holds` states the rule: "unavailable counts must not prevent removal" | Settle such an inspection from the ledger (its passes become 재검), or count its corrections as unknown, and let the deletion go on | `test_a_project_with_a_broken_inspection_can_still_be_deleted` (two) |
| W9 | MEDIUM. For who deletes a project through the assistant | `backend/api/v2/project_removal.py` (`Review.counts`), `backend/assistant/project_deletion.py` (`receipt`), `web/src/assistant/removal.ts` | The notice is off and one correction is owed; the deletion is approved on the assistant's card | Neither the card nor the result names the lost correction. Only the record on the server has it. This is W5 on the other way to delete | The same number and sentence on the card and in the result | `test_the_card_of_the_assistant_names_the_corrections` |
| W10 | MEDIUM. For who approves | `backend/api/v2/decision_records.py`: `_corrections` skips a record nobody can read; `undelivered_on_removal` and `settle_removal` take a missing ledger for an empty one | (a) The ledger record of the photo is damaged. (b) The ledger file is gone, which the product itself logs as lost | (a) The preview says 0, so the page says nothing; the deletion and the record say 1. (b) 0 at all three places, although a pass was told and taken back | Unknown (`null`), for which the page already has a sentence | `test_an_unreadable_record_is_not_counted_as_nothing_owed`, `test_a_lost_ledger_is_not_counted_as_nothing_owed` |
| W11 | MINOR. For who approves | `backend/api/v2/decision_records.py`, `settle_removal` | The corrections cannot be counted. The fault is put in by the case, as in the author's own | The page says the number is unknown and offers the approval. The approval ends in 500 without a reason. The older code failed there too, but nothing had offered it | Delete with the number unknown in the answer and the record, or refuse with a reason | `test_a_count_that_cannot_be_read_is_unknown_at_every_place` |
| W12 | MINOR. For who approves | `backend/api/v2/routes.py`, `delete_project`: name, photos, models and holds are compared with what was shown, this number is not | The preview shows 0 because a receiver is set. The notice is switched off before the approval arrives | 200, and one correction is lost that the person was not shown. The message afterwards does name it | 409 `project_removal_changed`, as for the other numbers | `test_an_approval_holds_for_the_corrections_it_was_shown` |
| W13 | MINOR. For who deletes through the assistant | `backend/api/v2/decision_records.py`, `settle_removal`, before `project_removal.guard_removal` | As W4, approved on the assistant's card. The case calls the two functions in the order of the route, not the assistant itself | The correction arrives, then the approval is refused with `revision_changed`: the settlement changed the ledger that the card was compared with | Compare the card once before the settlement and allow for what the settlement itself changes | `test_the_first_approval_through_the_assistant_stands` |

A remark without a number: the number after the deletion is shown in a message that closes after 3.2 s (`web/src/components/Toast.tsx:201`), together with two other sentences. Neither the message nor the preview says which decisions are meant, and after the deletion nobody can look them up. Read only, not tried in a browser.

What I looked for and did not find: a doubled or missing correction from the wider reading, or a photo named twice. An inspection whose own file is damaged was refused with the same 503 before the repair when it is deleted alone. The reading of all histories took 0.02 to 0.04 s for 2,000 healthy photos and 0.31 s for 20,000 (load 18 to 26), under the project lock.

## 3. `notice_pass_due` in the upgrade comparison

Leaving it out of the settings comparison is right. The table is made by the upgrade itself, from `notice_told` and the queue, which are left out as well, so a comparison would report a change nobody made. It decides no right and no verdict. It does decide something: which decisions are asked about when a project is deleted, so whether a correction is queued, whether the deletion is refused with `corrections_pending`, and the number of W5. It also decides whether an identical 재검 the receiver already has is dropped (`carried._already_told`). A lost row would therefore lose a correction without a word, and the comparison would not show it; the same holds for `notice_told`.

## 4. The preview of W5

- It sends nothing and plans nothing: with the receiver on and off, three previews of a project with a damaged history nobody had met left the ledger, the inspection, every other file of the project, the queue, the named photos and the tasks as they were.
- The three counts agree when they can be read (1, 1, 1). They do not agree for a damaged record (0, 1, 1), and they agree on a wrong 0 for a lost ledger (W10). An unknown count is unknown in the preview only; the deletion then fails, so no record can say unknown (W11).
- With a receiver set the preview says 0 by design, because the deletion is refused until every correction has arrived. W12 is the gap in that.

## Runs of the third reading

Development server (`mvr`), one process each.

- Final file: 50 passed, 8 expected failures (W8 two, W9, W10 two, W11, W12, W13), 0 failed, 0 skipped. In the same run `test_notices_third_2026_12_30.py` 27, `test_opened_server` 4, `test_service_text_encoding` 5, `test_release_gate` 59, `test_upgrade_changes_2026_12_23.py` 101 and `test_upgrade_comparison.py` 55 passed. Together 301 passed, 8 expected failures, 0 failed, 0 skipped.
- Group rollback of the four backend files, my file (before its new marks) and the author's: 55 passed, 30 failed, 0 skipped. Of the 30, 16 are the author's and 14 mine: five are W3 to W6, three are my new cases that pass after the repair, six are W9 to W13. The two cases of W8 passed there, which shows that W8 is new.
- Web unit tests, three files: 68 passed. With the two adapters rolled back 66 passed, 2 failed.

## Not checked in the third reading

A browser, the assistant as a running service, a receiver over a real connection, each repair taken out alone, an upgrade of a real older installation, the whole backend suite, the hosted lane.
