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

# Fourth reading: W8 to W13 after the repair, and the two repairs of the first approval

**Verdict: not signed.** W8 to W13 are closed as reported, but a project whose decision ledger has a damaged page can never be deleted, on the page or through the assistant (W14, W15), and a deletion goes on over undecided photos that its preview did not show (W16).

Read: the joined head ff3195d2b2 with 2553d5736a, 3d199795dd, d0e557e677, 129bd781ee, 2bd787205a and bbb60cc4d0. No product file was changed in this branch.

## 1. Closed or not

The proof is one group rollback, not one repair at a time: the backend changes of 2bd787205a, 129bd781ee and 2553d5736a taken back together, in the working copy on the server only. In `_open_work` the list lane's `verdict_sql()` stayed and only the author's cast went. All eight cases of W8 to W13 failed there with the answers of the third reading, and all pass now.

| No. | State | Fails before, passes after |
|---|---|---|
| W8 | closed | `test_a_project_with_a_broken_inspection_can_still_be_deleted` (`none`, `answers`) |
| W9 | closed | `test_the_card_of_the_assistant_names_the_corrections` |
| W10 | closed. My cases accept a refusal too; that the deletion succeeds with unknown is proven by the author's `test_known_delivery_and_unknown_loss` | `test_an_unreadable_record_is_not_counted_as_nothing_owed`, `test_a_lost_ledger_is_not_counted_as_nothing_owed` |
| W11 | closed for the fault it named; W14 is the same dead end by another fault | `test_a_count_that_cannot_be_read_is_unknown_at_every_place` |
| W12 | closed for the corrections; not for the other two numbers, see W16 | `test_an_approval_holds_for_the_corrections_it_was_shown` |
| W13 | closed | `test_the_first_approval_through_the_assistant_stands` |

The author's change in my file removes marks only. No assertion was changed.

## 2. New findings

| No. | Severity, for whom | Place | Input | Answer of the product | Required | Case |
|---|---|---|---|---|---|---|
| W14 | MAJOR. For who deletes a project | `backend/api/v2/decision_records.py`, `settle_removal`: every error of `_settle_and_send` becomes 409 "look again" | No receiver, one correction owed. One page of `decisions` or of `notice_pass_due` is damaged; or a decision is no JSON in a ledger without the indexes over the text | The preview says unknown and offers the approval. The approval of exactly that is 409 `project_removal_changed` every time, though nothing changed. The assistant ends in 422, for the text in an unnamed 409. No way out in the product | The approval of unknown deletes, and the record says unknown | `test_a_project_with_a_damaged_ledger_can_be_deleted` (`decisions`, `notice_pass_due`, `body, no index`) |
| W15 | MEDIUM. For who deletes a project after an update | `backend/api/v2/routes.py`, `_project`: a failed comparison is let through only when the ledger cannot be opened (`receiver is None`) | The ledger of a version before `notice_told` (2026-12-23) holds one decision that is no UTF-8 | The first preview is 200 with unknown. The approval and every later preview are 503 `upgrade_check_failed`; so is the project itself, and the assistant ends in 503 | The deletion is let through whenever the comparison failed | the same, `earlier ledger` |
| W16 | MEDIUM. For who approves | `backend/api/v2/project_removal.py`, `Review.accepts`; `routes.py`, `delete_project` | (a) Assistant: the card says that open work is unknown; the index restores the decision and one photo is undecided. (b) Page: the dialog says nothing is left; then one photo becomes undecided | Both are deleted at the first approval. The record says 1. The assistant's reply and result do not say it; the page's answer has it, and the web client drops it | Refused with the new number, or the result says it. A number that becomes 0 may go on | `test_open_work_that_was_not_shown_is_not_deleted_in_silence` |
| W17 | MINOR. For who approves | `Review.accepts`: `recovered` need only have grown | A restored decision is changed between its restoration and the approval (its verdict, or when it was opened) | Deleted; the change is not noticed, because the restored text was never on the card. A change of another decision is refused | The restored text is compared with what its inspection gives | `test_a_restored_decision_that_is_changed_before_the_approval_is_noticed`. The change is written into the ledger by the case; I found no page that makes it without touching the inspection |
| W18 | MEDIUM. For who approves | `backend/api/v2/approval_revision.py`, `project_removal._catalogue`, `queue_state` | Something that runs without a person writes between card and approval; the orders are in section 5 | 412 at the first approval | Not compared, or as the lost ledger is now | `test_the_first_approval_stands_when_no_person_changed_anything` (five orders), `test_what_a_start_prepares_does_not_change_the_card` |
| W19 | MINOR. For who deletes through the assistant | `project_removal._read`: raised again when the receiver could be read | One page of `outbox`, `failed_alerts`, `mail_outbox` or `mail_route` is damaged | 422 at every request, "ask the administrator". The page deletes the same project at once; the sentence does not say so | A card that says unknown, or a sentence that names the page | `test_the_assistant_deletes_what_the_page_deletes` |
| W20 | MINOR. For the receiver | `decision_records._queue_corrections` sends the stored text | The owed decision is stored in the earlier spelling and a receiver is set | The correction says `NG` or `REVIEW`; the pass before it said 합격 | 불합격, 재검 | `test_the_correction_of_a_removal_speaks_the_words_of_every_notice` |
| W21 | MINOR. For who deletes and loses the answer | `web/src/assistant/useAssistantRun.ts:247`; `web/src/screens/StartScreen.tsx:1080` | The answer of the approval is lost. (a) A project manager in the assistant, who may not read the history of a deleted project. (b) The start page | (a) "The result could not be confirmed"; the correction sentence of the card is gone. (b) "서버에 연결하지 못했습니다"; the project is gone from the list and nothing is said of the corrections | The sentence of the card or dialog stays until it is closed | `web/e2e-assistant/crosscheck-notices.spec.ts`: `member lost` (two sizes), `오늘 화면 lost` |

W14, W15, W17 and W19 use damage that a case writes into the file. Whether W14 and W15 are older than the repair I cannot say: the older code has no `correctionIds`, so these cases stop there for another reason. The five orders of W18 were refused before the repair too, four of them as 그 밖의 프로젝트 설정.

## 3. One number at every place

Corrections (number, decisions, sentence) come from `corrections_on_removal` at each place, and I found them equal, known or unknown: preview, details of the 409, answer, line of `deleted-projects.jsonl`, card, reply to the approval, result event and final text of the assistant, dialog and closing message of the start page. No place says 0 or nothing for unknown corrections, except after a lost answer (W21).

The other two numbers (second checks, undecided photos) are not carried as far. The preview, the card and the record say `null` for unknown; the answer leaves the two keys out; the assistant's reply and result never have them; no approval on the page is compared with them (W16).

**The statement settled at the join is right.** Preview, answer and record were equal in all five fields for `OK`, `NG`, `REVIEW`, a word nobody knows (unknown), a line decision, and a line decision with a human verdict, each with and without a receiver: `test_every_stored_form_is_counted_the_same_at_the_three_places`, 12 cases. A body that is no UTF-8 is unknown at all three; one that is no JSON is unknown where the deletion succeeds, see W14.

**The recount table** (3b e) changes nothing. With it absent, made in between and present the whole preview was equal, also with an undecided photo: `test_the_recount_table_changes_no_number_of_the_preview`. The author's `first_approval` compares the three correction fields only, fewer than rule 2 names; that is how W16 was not seen.

## 4. The two repairs of the first approval

- **3a (a)** The removal goes on: W16. **(b)** Beside the two numbers only the restored text itself can differ (W17). A change of another decision was refused. **(c)** Yes, there are such states: W14, W15 and, for the assistant alone, W19. The sentence of the 422 names the administrator, not what the administrator can do.
- **Ledger that lacks several older tables.** Seven combinations, readable and damaged, page and assistant (28 runs of a probe). Readable: always deleted. Damaged: 503 whenever `notice_told` was among the missing (W15). With one damaged decision and no `photo_decisions` the first approval on the page was 409 and the second succeeded. With `notice_pass_due` and `notice_told` both gone and no receiver set, the preview says 0: nothing in such a ledger tells what a receiver ever got. I report this and do not count it.
- **3b (a)** `driftWatch` holds the model, a level, times and numbers of photos, for all inputs and for each. No card rests on it. Releasing a hold, the settings of the watch and a new reference are not offered to the assistant (`route_policy.py`, `direct`); the pages send `holdId`, `revision` or the operating model. The assistant only reads the state of the watch. No start says that it is allowed because the watch is quiet.
- **3b (b)** One place writes `restarted`: `drift_watch._start_again`. The cause is `ledger`, `store` or `restored`, none by a person's hand in the watch. Only `ledger` is dropped; the other two are still compared.
- **3b (c)** A hold, a history or a start without the number differs from 0, and the refusal names 변화 감지 보류 횟수.
- **3b (d)** Each of the six parts stops all three tools by its own name and never as 그 밖의 프로젝트 설정; so do folder upload, watch start, designation, re-evaluation, fine-tuning, the recipe and a tool nobody has listed. (b) to (d): `test_the_six_named_parts_of_the_watch_stop_an_approval_by_their_name`, at the comparison itself; through the assistant's own route for the deletion only. Tools that bind less (labels, photos, one model, one decision, the drift limits) do not compare these parts, as before.

## 5. What writes without a person

"Compared" is for the deletion; T marks an order that refuses a training and a folder inspection too, by the parts of the approval.

| Writer | What it writes | Compared | Judgement |
|---|---|---|---|
| Watch, ledger lost | start, number 0, one history line | no longer | right |
| the same with 200 history lines | the line pushes the oldest one out | yes, T: 변화 감지 보류 이력 | W18 |
| Watch, its own store unreadable | the same line with cause `store` | yes, T: 변화 감지 보류 이력 | W18; no more material than the lost ledger |
| Watch, after a restore | the same line with cause `restored` | yes, T | right: a person restored |
| Watch, caution | puts a notice into `driftNotices`, takes it out when it is queued | yes, T: 변화 감지 통보 대기 내역 | W18; not material |
| Watch, hold | hold, number, history, notice | yes, T, by name | right, material |
| Watch, interrupted recall | history and access history | yes, T for the history | read only; a person began it, the time is the server's |
| Pixel digests behind a start | `uprightPixels`, the photo records | yes, T: 그 밖의 프로젝트 설정 | W18; not material, and the sentence names nothing |
| Answers prepared behind a start | tables `photo_answers`, `photo_writes` in the catalogue | yes, the general sentence | W18; not material |
| Delivery loop | the queue | yes, the general sentence | W18 when a waiting notice has arrived. A notice given up is material |
| Carried comparison, index | decisions, `damaged_decisions` | yes, restored rows excused | W16, W17 |
| Recount of field credit | its table and marks | no | right |
| Reference built again after the orientation check | `driftReference`, `driftWatch` | yes, T, by name | right; read only |
| Missed defects of earlier results | tables `missed_*` in the catalogue | yes | as the prepared answers; read only |
| End of a training or evaluation | the job | yes; training tools excuse it | right for a deletion; read only |
| Folder watch, resumed inspections | the inspection, decisions | yes | right: new decisions |
| Retention, pass copies, originals | files | yes for the originals, not for progress | right; read only |
| Backups | nothing in the project | no | right |
| Start: designation, pass rule, model files noted | state and jobs | yes | done before the first request; read only |

In the probe the look of the watch, index, comparison, missed defects, retention, upgrade comparison and server care changed nothing of a healthy project, and the first approval stood.

## 6. The other questions

- **Other ways out (4).** What the author says of the single inspection, the restore, the move and the other cards agrees with the code. One way is not in its list, and it is the one its own refusal recommends: switching the notice off, or changing the address, deletes the queued corrections. Both confirmations say how many notices wait and that decision notices are deleted, not that some of them take back a pass. Nothing is lost by it alone: the ledger keeps what is owed, and the preview of the deletion then names it. No number for this.
- **The page (6).** On the start page the result stayed for 12 seconds and until it was closed, for two lost and for unknown, at 1366 and 390 wide. In the assistant it stayed at both widths for an administrator, also after a lost answer, and for a manager whose answer arrived. See W21 for the rest. The number 2 is put into the server's answers by the spec.
- **The two contracts (7)** still compare the whole answer; three keys came. No assertion became weaker.
- **Refused starts of the watch in a setup.** None in my runs (load 22 to 36, up to four processes).

## Runs of the fourth reading

Development server (`mvr`).

- Joined head, four processes: my file 74 passed, 20 expected failures; `test_removal_notices.py`, `test_notices_third_2026_12_30.py` and `test_assistant_project_removal.py` 82 passed; `test_team_assistant.py`, `test_crosscheck_lineorig_round2_2026_12_22.py`, `test_opened_server.py`, `test_service_text_encoding.py` and `test_release_gate.py` 165 passed, 1 skipped (it needs a real provider key). Together 321 passed, 20 expected failures, 0 failed, 1 skipped.
- Group rollback, marks ignored: the cases of W8 to W13 with `test_the_three_counts_agree` 8 failed, 1 passed; `test_removal_notices.py` 38 failed, 1 passed (`test_index_recovery_during_approval[amendment]`); my new cases 35 failed, 1 passed. The last count proves little: most of them stop at a field that the older code does not have.
- Before the final cases, two probe files that are not kept, for the 28 combinations of tables, 17 kinds of damage and 14 writers. Their numbers are in the text above.
- Web unit tests, five files: 232 passed.
- Mocked browser: `e2e/crosscheck-notices.spec.ts` (new) 4 and `e2e/lifecycle.spec.ts` 7 passed.
- Assistant browser cases against the team server with the stand-in provider: `e2e-assistant/crosscheck-notices.spec.ts` (new) 7 passed and 3 expected failures (W21). ESLint, `tsc --noEmit` and Prettier pass; Prettier changed only the layout of the two specs after the run.

## Not checked in the fourth reading

Every order of simultaneous events: only the orders named here, one after the other. A real older installation, a real disk fault, a receiver over a real connection, a move of the data folder, `journey.spec.ts`, each repair taken out alone, the whole backend suite, the hosted lane.

## Repairs after the fourth reading

Work from 9f6496d252. The reader's three files keep all their assertions. Only the expected-failure marks in the Python and assistant cases were removed.

| Finding | Commit and function | Former failure checked on the development server |
|---|---|---|
| W14 | daf6d709f, `corrections_on_removal`, `settle_removal`, `guard_removal` | `test_a_project_with_a_damaged_ledger_can_be_deleted` for both damaged tables and a ledger without JSON indexes. A failed read gives an unknown number. The record names the unreadable parts. |
| W15 | daf6d709f, `_project`, `admitted`, `removal_preview` | The same test with an earlier ledger and `test_approve_unknown_from_both_previews[older]`. A failed comparison still closes the project. The deletion and the assistant's internal reads for its card can proceed. |
| W16 | daf6d709f, 52d33bf5b and 6b6b999eb, `accepts_statements`, `delete_project`, `receipt`, `removalStatement` | `test_open_work_that_was_not_shown_is_not_deleted_in_silence` on both routes and `test_open_work_requires_one_new_dialog`. The page echoes both work counts in expectedHolds. The three numbers can fall or resolve from unknown to zero. Otherwise a change requires another approval. |
| W17 | daf6d709f, `_from_inspection`, `_decision_rows` | `test_a_restored_decision_that_is_changed_before_the_approval_is_noticed` for the verdict and opening time. Compare with the row derived from the inspection before allowing reconstruction. |
| W18 | 95d686fd0, `parts`, `keep_displaced`, `deliveries`, `Review.accepts` | All five orders of `test_the_first_approval_stands_when_no_person_changed_anything` and `test_what_a_start_prepares_does_not_change_the_card`. |
| W19 | daf6d709f and 52d33bf5b, `_read`, `removalPreview` | `test_the_assistant_deletes_what_the_page_deletes` and `test_approve_unknown_from_both_previews` for the queue, failures, mail queue and mail route. |
| W20 | 4615cbc30, `notice_body.decision` | `test_the_correction_of_a_removal_speaks_the_words_of_every_notice`. NG and REVIEW become 불합격 and 재검. An unrecognized verdict gives 재검 as in stored_values.record. Sorting labels have their own meaning. |
| W21 | 52d33bf5b, `ResumeBlock`, `useAssistantRun`, `removalStatement` | `member lost` at both widths and `오늘 화면 lost`. The result stays open, says that the answer could not be confirmed and labels the preserved text as the preview. |

### Parts outside an approval

The list is in approval_revision. Everything else remains compared, including a new part.

- driftWatch and driftWatchStart are measurements and a cursor. A ledger or store restart resets the cursor. Its history entry carries the digest of displaced entries at the limit. A restore, hold, release, reference, settings and unidentified events still count.
- A drift_watch caution in driftNotices or in the outgoing queue reports a measurement. A hold changes what can pass and remains bound.
- uprightPixels and pixelSha256 are computed from the retained photo. The file hash and labels remain bound.
- photo_answers prepares the first save. photo_writes tracks its progress.
- missed_truths copies evaluation answers. missed_defects indexes earlier misses. missed_scans tracks that scan.
- original_transfer tracks a copy, transfer_rate its speed, suffixes a file-name lookup and training_keys a training-input lookup.
- Retry times, partial mail receipts and delivery of a waiting notice are progress. New ordinary deliveries and the set of abandoned deliveries still count.

### Overlap at the join

- `createFakeApi` gained pass-copy warnings on the joint head. This lane returns the two work counts from its nested removalCounts.
- The joint change in `StartScreen` distinguishes projects being prepared. This lane changes only the result in `ResumeBlock`. No shared function in useAssistantRun changed between 760d065ad177 and 9f6496d252. The merge was a fast-forward.


### Development server verification

- `mvr` probe before the work-count comparison was added, 21 passed. On 52d33bf5b, 15 files in four processes, 704 passed, 11 failed and 1 skipped. All 20 new marked cases passed after their marks were removed.
- The preview omitted unreadable actions from the work tally. The first approval therefore saw an extra undecided photo after settlement. 6b6b999eb uses the inspection evidence in a read-only preview and updates the exact subscription reply. The first run's failures follow, relative to backend/tests.

- `test_removal_notices.py::test_real_assistant_approval_and_delivery[settled]`
- `test_assistant_subscription.py::test_subscription_ends_with_the_server_receipt_when_a_project_is_removed`
- `test_notices_third_2026_12_30.py::test_preview_counts_an_unseen_correction_without_sending_or_naming_it[opened_release]`
- `test_notices_third_2026_12_30.py::test_project_approval_settles_what_the_receiver_is_owed[shipped-accepted]`
- `test_notices_third_2026_12_30.py::test_removal_corrects_a_pass_already_received[opened_release-unreadable]`
- `test_notices_third_2026_12_30.py::test_project_approval_settles_what_the_receiver_is_owed[shipped-never configured]`
- `test_notices_third_2026_12_30.py::test_project_approval_settles_what_the_receiver_is_owed[opened_release-never configured]`
- `test_notices_third_2026_12_30.py::test_removal_corrects_a_pass_already_received[shipped-unreadable]`
- `test_notices_third_2026_12_30.py::test_project_approval_settles_what_the_receiver_is_owed[opened_release-accepted]`
- `test_notices_third_2026_12_30.py::test_preview_counts_an_unseen_correction_without_sending_or_naming_it[shipped]`
- `test_crosscheck_notices_2026_12_30.py::test_a_project_with_a_photo_nobody_met_is_deleted_at_the_first_approval`

On 6b6b999eb, the same 15 whole files through `mvr`, four processes, with `-p no:mv_free_apps` after the correction. 715 passed, 0 failed, 1 skipped (test_team_assistant.py::test_live_provider needs a real provider). These are passes by file under backend/tests.

| Files in order | Passed in order |
|---|---|
| test_crosscheck_notices_2026_12_30.py, test_removal_notices.py, test_notices_third_2026_12_30.py | 94, 57, 27 |
| test_assistant_project_removal.py, test_assistant_subscription.py, test_team_assistant.py | 16, 15, 46 |
| test_crosscheck_lineorig_round2_2026_12_22.py, test_notice_fields_2026_12_23.py, test_journey_notices_2026_12_30.py | 51, 32, 65 |
| test_upgrade_changes_2026_12_23.py, test_upgrade_comparison.py | 101, 72 |
| test_opened_server.py, test_service_text_encoding.py, test_release_gate.py, test_site_time_guard.py | 4, 5, 59, 71 |

- Web through `mvr`. First five unit files, 236 passed. On 6b6b999eb all three generator checks, ESLint and Prettier passed. Vitest reported 416 files, 3,983 passed, 12 expected failures and no failed assertions. Vitest exited 1 and tsc exited 2 for the same existing TS2739 in UpgradeComparisonCard.tsx at 543,47. That file was left untouched.
- Chromium through `mvr`. The mock server used a temporary config with a direct Vite build because of that type error. e2e/crosscheck-notices.spec.ts 4 passed and e2e/lifecycle.spec.ts 7 passed. Against the team server with the stand-in provider, e2e-assistant/crosscheck-notices.spec.ts 10 passed including the three formerly marked cases.
- Extra captures through `mvr`. Inspected the approval and lost-answer result at 1366×768 and 1920×1080 on the start page and in the manager's assistant. Both numbers, the server sentence with two test identifiers and the label for the earlier preview fit. The shorter assistant panel scrolls. The temporary capture spec passed three cases and timed out on `member lost 1920`. Opening at 1366 and resizing before approval passed separately.
- The same temporary `member lost 1920` timed out again alone before the card capture. At that width the panel opens automatically. Waiting for the operations page and the visible panel instead of toggling immediately passed at 1920 from the start. These extra probes did not change a checked-in browser case.
- All pytest, generator, web, browser and fixture processes ended. Only the checking shell remained in the work and temporary folders, with no test listener. Ran `mvr --drop`.
- Untested here are the full backend suite, other browser journeys, hosted checks, a physical disk failure, a live provider or receiver and every concurrent ordering. The lost-answer browser fixtures supply the two correction identifiers. No new table, separate store or project setting was added.

### Join after the fourth-reading repairs

Merged a0a14abe4e into 7f5542de9a without conflict at f10973e45b. Counts below are corrections, second checks, undecided photos, in that order.

- The ruling on I4 and I5 in [the earlier reading](crosscheck-integration-repairs-2026-12-27.md#repairs) says “집계·검색 조건·삭제 수는 다음 기록을 쓰거나 색인을 다시 채울 때까지 이전 상태일 수 있습니다. 시험 검사 수만 세기 위해 원본을 열지 않습니다.” This allows the old count while the individual decision already says 재검. In both cases the score was edited outside the product. The ledger, action history and queues remained readable, and deletion had no action to settle. Rule B therefore leaves these counts known. Rule A rechecks the same ledger counts at approval. It does not require a fresh reading of each original score.
- ddf63155b9 restores the counting rule in `_open_work`. The run-mode read collects unreadable action IDs once per inspection for the preview, without scheduling work. An unreadable inspection still projects withdrawal of all its known passes. Checks for a notice or an individual verdict still use the original evidence. No older integration assertion changed.
- Development-server probes through the page route returned HTTP 200 for both score edits. Each had 0/0/1 at preview, in the reply and in the deletion record on f10973e45b. With the repair each had 0/0/0 at all three places. The separate two-photo case with one unreadable action had 0/0/1 at all three places.
- 1c79e4ee64 checks the complete 412 text in `test_removal_is_refused_after_any_change_of_the_project`. The five approvals below reach the last check. Each leaves the project intact.

| Case | Observation |
|---|---|
| `test_count_limits_auxiliary_inspection_reads` | Two opens for one run. The trace shows `_sorting` and `follows`. The third open from `_actions_read` via `_original` is gone. |
| `test_trial_removal_skips_originals_after_an_external_edit` | Trial decision list changes from 합격 to 재검. The two work counts remain 0/0. |
| `test_external_edit_is_seen_before_the_search_and_counts_are_refilled` | Operating decision and CSV say 재검. The existing pass filter still finds the row, the day still counts one pass, and work is 0/0 until refresh. |
| `[line_decision]` | 412, 0/0/5 after a new line re-check. |
| `[photo_verdict]` | 412, 0/0/3 after a person rejects one photo. |
| `[model]` | 412, 0/0/4 after replacing the model file. |
| `[tag]` | 412, 0/0/4 after adding a tag. |
| `[inspection]` | 412, 0/0/5 after another inspection. |

On 1c79e4ee64, `mvr` on the development server ran four pytest processes, one run per whole file. All 17 files together gave 766 passed, 0 failed, 0 expected failures and 1 skipped. The previous 15 include the reader and account for 716 passes and the one skip. Counts below are in file order, relative to backend/tests.

| Files | Passed | Failed | Expected failures | Skipped |
|---|---|---|---|---|
| test_crosscheck_integration_repairs_2026_12_27.py | 23 | 0 | 0 | 0 |
| test_assistant_cards_match_writes_2026_12_22.py | 27 | 0 | 0 | 0 |
| test_crosscheck_notices_2026_12_30.py | 94 | 0 | 0 | 0 |
| test_removal_notices.py, test_notices_third_2026_12_30.py | 58, 27 | 0 | 0 | 0 |
| test_assistant_project_removal.py, test_assistant_subscription.py, test_team_assistant.py | 16, 15, 46 | 0 | 0 | 1 (`test_live_provider`, no live provider) |
| test_crosscheck_lineorig_round2_2026_12_22.py, test_notice_fields_2026_12_23.py, test_journey_notices_2026_12_30.py | 51, 32, 65 | 0 | 0 | 0 |
| test_upgrade_changes_2026_12_23.py, test_upgrade_comparison.py | 101, 72 | 0 | 0 | 0 |
| test_opened_server.py, test_service_text_encoding.py, test_release_gate.py, test_site_time_guard.py | 4, 5, 59, 71 | 0 | 0 | 0 |

The separate diagnostic run on the merge had 7 passes and 6 reproduced failures (the open limit and the five 412 messages above). Two instrumented cases printed the three counts in place of checking the old pair. After the repair five focused probes passed. Only the final whole-file run above counts the original assertions. No full backend, web or hosted run in this round. All pytest processes exited. Only the checking shell remained before `mvr --drop` removed the work and temporary directories.

# Fifth reading: W14 to W21 after the repair

**Verdict: not signed.** W14 to W21 are closed, but three findings meet the stop rule: a deletion drops a correction that is owed and does not name it (W22), one damaged page of the ledger can leave a project that nothing shown deletes (W23), and an approval on the page can cover a correction that the dialog did not show (W25). The list for the coordinator holds 3 more items (W24, W26, W27).

Read: the joint head a0a14abe4e with the author's fifth round 7f5542de9a, merged as ce4fe44b3b. No product file was changed in this branch.

## 1. Closed or not

The proof for W14 to W20 is one group rollback: the backend part of 95d686fd09, 4615cbc300, daf6d709f1 and 6b6b999eb3 taken back together, in the working copy on the server only. All 20 cases that were marked failed there, with the answers of the fourth reading. All 20 pass now. Each repair alone was not taken out.

| No. | State | Fails before, passes after |
|---|---|---|
| W14 | closed for the damage it named; W23 is the same dead end by other tables | `test_a_project_with_a_damaged_ledger_can_be_deleted` (`decisions`, `notice_pass_due`, `body, no index`) |
| W15 | closed | the same, `earlier ledger` |
| W16 | closed | `test_open_work_that_was_not_shown_is_not_deleted_in_silence` (`assistant`, `page`) |
| W17 | closed | `test_a_restored_decision_that_is_changed_before_the_approval_is_noticed` (both) |
| W18 | closed | `test_the_first_approval_stands_when_no_person_changed_anything` (five orders), `test_what_a_start_prepares_does_not_change_the_card` |
| W19 | closed for its four tables; W27 is a finer damage of the queue | `test_the_assistant_deletes_what_the_page_deletes` (four) |
| W20 | closed | `test_the_correction_of_a_removal_speaks_the_words_of_every_notice` (`NG`, `REVIEW`) |
| W21 | closed | `member lost` (two sizes) and `오늘 화면 lost`. The web part was not rolled back; the proof of "before" is their strict expected failure of the fourth reading |

I read every line that the author changed in my files. Only expected-failure marks went; the parameter lines of the first case kept their names. Every assertion is as strong as before.

## 2. The rulings

| Ruling | True | Where not |
|---|---|---|
| A, one rule for three statements | the numbers: at the dialog, the card, the approval, the check at the rename, the answer and the record | `project_removal.accepts_statements` compares the named decisions only when the number is equal: W25 |
| B, unknown is shown and can be approved | on the page and in the assistant for the tables that the round names | `web/src/assistant/removal.ts`, `removalPreview`: W27. And an approved unknown also excuses the sending of what is known: W22 |
| C, restored text equals its inspection | `_from_inspection`, asked by the one place that builds the card and its comparison | none found |
| D, one place for the approval values | `approval_revision` (`PROGRESS`, `_history`, `_caution`, `deliveries`); the deletion takes the same list | none found |
| E, one function for the word | `notice_body.decision`, through which every decision notice leaves; an unknown word becomes 재검 | none found |
| F, the sentence stays | start page and assistant | none found |

## 3. New findings

"Stop" is the number of the harm in the stop rule.

| No. | Severity, for whom | Place | Input | Answer of the product | Required | Case |
|---|---|---|---|---|---|---|
| W22, stop 1 | MAJOR. For the receiver of the parts | `decision_records.py`: `corrections_on_removal` reads six tables and makes the number unknown; `settle_removal` goes on after any database error when the approved number is unknown | The receiver answers, one correction is owed and its decision can be read. One page of `outbox`, `failed_alerts`, `mail_outbox`, `mail_route`, `mail_failed` or `mail_accepted` is damaged | Deleted at the first approval. The receiver keeps 합격. The dialog, the answer and the record say "unknown" and name no decision, because a decision with a receiver is left out of the names | The correction is sent, or the decision is named before the approval. For the four mail tables it can be sent: the delivery loop sends it from the same ledger (`test_the_dispatcher_sends_that_correction_from_the_same_ledger`, 4 passed) | `test_a_correction_the_server_knows_is_sent_or_named` (6). New in this round: with the round taken back all six meet the requirement |
| W23, stop 3 | MAJOR. For who deletes a project | `settle_removal` and `_settle_and_send`: `connection()` prepares the ledger for writing and fails, while the number is known | One page is damaged: of `drift_fill`, `ledger_identity`, `live_copy_returns`, `restored_numbers` or `trend_lookup_fill`; or, with a receiver and one correction owed, of `alert_first_failure` or `hook_revision` | The dialog shows known numbers. Every approval is a 500. Switching the notice off is a 503 too, and two more approvals are 500. The assistant ends in the general sentence | The approval of what is shown deletes, or the number becomes unknown and that can be approved | `test_one_damaged_page_of_the_ledger_leaves_a_way_out` (7). Older than this round: it fails with the round taken back too |
| W25, stop 2 | MEDIUM. For who approves on the page | `project_removal.accepts_statements`: a smaller number is accepted without comparing the decisions | Four photos, no receiver. The dialog names photos 1 and 2. Then 1 and 2 are a pass again, 3 (told as a pass) and 4 are rejected | Deleted at the first approval. The dialog never named photo 3; only the answer does | A smaller number is accepted when its decisions are among those shown; otherwise a new dialog | `test_a_smaller_number_of_other_corrections_is_shown_first`. New in this round. All steps use the product's own routes |
| W24, list | MEDIUM. For who deletes | `settle_removal`, the 409: `summary(project, state)` is called with the state of `store.metadata`, which has no `jobs` | A known number and any database error in the settlement, here one damaged page of `decision_revisions`, `manual_alert_round` or `notice_told` | `KeyError`, so a 500 without a sentence. Before this round it was the 409 with its sentence. Switching the notice off is a way out here, and nothing says so | A refusal with a sentence | `test_a_settlement_that_fails_is_a_refusal_with_a_sentence` (3) |
| W26, list | MEDIUM. For who deletes through the assistant | `backend/assistant/runtime.py`: 409 `corrections_pending` has no sentence of its own | A healthy project, one correction owed, the receiver answers 503 | "요청을 처리하지 못해 멈췄습니다." The page says that a notice waits and that the administrator can switch it off | The page's sentence. Not counted as stop 3: the page shows the step, and the deletion works when the receiver answers | `test_the_assistant_says_that_a_correction_waits`. Older than this round |
| W27, list | MINOR. For who deletes through the assistant | `project_removal._read` with `web/src/assistant/removal.ts` | The rows of `outbox` are damaged and their number is not; nothing is owed | The card has no queue numbers and no sentence, and the panel offers only the refusal: "삭제 범위를 확인할 수 없습니다" | The line that the queue cannot be read, and the approval. Not counted as stop 3, like W19: in the probe the page deleted a project with this damage and one correction owed | `test_a_queue_that_cannot_be_read_gives_a_card_that_can_be_approved`; `web/src/assistant/crosscheckRemoval.test.ts`. New in this round |

W22, W23, W24 and W27 use damage that a case writes into the file. W25 and W26 need none.

## 4. What the changed places let through

- **Sweep.** The first page of every table of the ledger was damaged, one at a time, with the receiver off (one correction lost) and on (one owed), on the page and through the assistant, up to three approvals each. Results other than a deletion are W23 and W24, and with a receiver also `delivery_attempts`, `notice_corrections` and `alert_round_start`: a 500, then `corrections_pending`, although the receiver had the correction. I did not try to switch the notice off for these three. Deletions without the correction are W22, and also `hook`, `decisions` and `notice_pass_due`, where the receiver, the decision or the receipt itself cannot be read; there the ruling lets unknown be approved and I count nothing.
- **Inspection folder.** Replaced by a link, by a file, or with a damaged file: deleted at the first approval on the page, receiver off and on, and the owed correction was sent.
- **Open work, (0, 0) or (0, 1).** For a photo that a person passed and whose stored result was changed from outside, the dialog says 1 undecided photo, and so do the answer and the decision list. The review queue is empty and the totals of the day do not count it as waiting; that is older. I hold (0, 1) for right, for a trial inspection too: a trial record that says 재검 was counted before.
- **Known red at the join** and with the author, not numbered here: three cases of `test_crosscheck_integration_repairs_2026_12_27.py` and five parameters of `test_assistant_cards_match_writes_2026_12_22.py`. I did not run these two files.

## Runs of the fifth reading

Development server (`mvr`), merged head with my new cases.

- Final run, four processes: my file 98 passed, 19 expected failures; `test_removal_notices.py` and `test_notices_third_2026_12_30.py` 84 passed; `test_assistant_project_removal.py`, `test_assistant_subscription.py` and `test_team_assistant.py` 77 passed, 1 skipped (it needs a real provider key); `test_crosscheck_lineorig_round2_2026_12_22.py`, `test_notice_fields_2026_12_23.py`, `test_journey_notices_2026_12_30.py`, `test_opened_server.py`, `test_service_text_encoding.py` and `test_release_gate.py` 216 passed. Together 475 passed, 19 expected failures, 0 failed, 1 skipped.
- Group rollback: the cases of W14 to W20 20 failed, and `test_a_project_with_a_damaged_ledger_can_be_deleted[body]` passed as before. Of the new cases, the 11 of W22, W24, W25 and W27 passed against their marks, the 7 of W23 and the one of W26 failed as marked, and the 4 controls passed.
- An earlier run of the new cases alone had 1 failed, 4 passed and 18 expected failures. `manual_alert_round` was marked W23 there and has a way out; it is a case of W24 now.
- Web: 53 unit files, 666 passed and 2 expected failures (one is W27). `tsc --noEmit`, and ESLint and Prettier on the files named to them, pass. Mocked browser 11 passed. Assistant browser cases against the team server with the stand-in provider 10 passed.
- Three probe files are not kept; their results are in the text above.

## Not checked in the fifth reading

The whole backend suite, the hosted lane, a real disk fault, a real receiver, damage of a page that is not the first of its table (except the rows of the two queues), damage of the catalogue, two damaged pages at once, simultaneous events, W25 through the assistant, and each repair taken out alone.

## Sixth round

Merged a907586cb1, which includes da984b0c38. The fifth reader's assertions are unchanged. The only changes in those two files remove six strict decorators covering 19 Python cases and one Vitest expected-failure mark.

- W22–W24, 7c65889b81. `_removal_read` can read original receipts if a migration copy fails. `_removal_losses` asks about the receiver, queues and decision receipts independently. Only when a known correction requires a send does SQLite check the ledger's pages with `quick_check(1)`. A damaged write path makes the total unknown and puts the known decision numbers in the preview. The normal sender still tries the corrections. Its write reservation uses a separate connection from the reads that corruption can roll back. A correction does not start unrelated alert retries.
- `settle_removal` rechecks what is owed after a database exception. An unreadable count by itself cannot waive a known delivery. An unapproved loss gets a 409 with the full project summary, including jobs, and instructions. The last check at the rename still compares the statements. With the receiver off there is no need to open a sender transaction.
- W25, f4f823b93e. `accepts_statements` checks the remaining decision IDs even if a number fell. A newly named decision requires another approval.
- W26 and W27, f4f823b93e and e7117e97c1. The assistant passes through the page's `corrections_pending` sentence. `Review.counts` explains an unreadable queue even with zero corrections. `removalPreview` keeps the zero, the queue warning and the approval.
- a4d8b40922 supersedes the earlier interpretation of I4 and I5 for removal. `_open_work` now checks the same original scores and actions as the individual verdict. `_sorting` shares its connection with `ask_inspection` so the mode, mark and original need at most two opens in the reader's case. In `test_crosscheck_integration_repairs_2026_12_27.py` only line 150 of `test_trial_removal_skips_originals_after_an_external_edit` and line 225 of `test_external_edit_is_seen_before_the_search_and_counts_are_refilled` changed, both to (0, 1). The older review queue and day totals are unchanged.

### Evidence on the development server

- `mvr`, group rollback to a907586cb1. All 19 newly unmarked cases of `test_crosscheck_notices_2026_12_30.py` failed. The exact cases are listed below. These backend changes were rolled back together. An initial uncommitted run of the two changed integration expectations and the open limit showed three passes. Replacing just the original count and mode functions in an isolated copy of those tests reproduced both (0, 0) failures above, with the limit passing, both with and without the app cleanup plugin. Restoring only the old web function gave one pass and one failure in `crosscheckRemoval.test.ts`, “W27: 정정 통보가 0건이고 전송 대기 수만 모를 때도 승인할 수 있다”. The first web attempt lacked Vitest. The server checkout was prepared with npm ci before this rollback.
- `mvr`, 7c65889b81, focused checks without the cleanup plugin. All 19 reader cases and 14 removal cases passed. The four sweep cases covered the first page of each of 103 installed tables in turn, with the receiver off and on, on the page and through the assistant. All 412 approvals deleted without a 500 or a refusal. For each of the four damaged mail tables both routes delivered the reject to the configured receiver. When the receiver, receipt or decision itself could not be read the sweep required an explicit unknown. For all other unsent corrections it required the decision number before approval and in the record.

| Failing test on rollback | Parameter IDs |
|---|---|
| `test_a_correction_the_server_knows_is_sent_or_named` | `[outbox]`, `[failed_alerts]`, `[mail_outbox]`, `[mail_route]`, `[mail_failed]`, `[mail_accepted]` |
| `test_one_damaged_page_of_the_ledger_leaves_a_way_out` | `[off-drift_fill]`, `[off-ledger_identity]`, `[off-live_copy_returns]`, `[off-restored_numbers]`, `[off-trend_lookup_fill]`, `[on-alert_first_failure]`, `[on-hook_revision]` |
| `test_a_settlement_that_fails_is_a_refusal_with_a_sentence` | `[decision_revisions]`, `[manual_alert_round]`, `[notice_told]` |
| `test_a_smaller_number_of_other_corrections_is_shown_first` | — |
| `test_the_assistant_says_that_a_correction_waits` | — |
| `test_a_queue_that_cannot_be_read_gives_a_card_that_can_be_approved` | — |

- `mvr`, e7117e97c1. The extra case for a database failure after a known preview and the exact same 409 sentence through the page and the assistant passed alone. All three generator checks, tsc, ESLint and Prettier passed. Web units across 421 files gave 4,072 passed, 0 failed, 12 expected failures and 0 skipped.
- Chromium on the development server, team mode, stand-in provider. I supplied the unreadable queue fields to a manager's real card and inspected the captures at 1920×1080 and 1366×768. Zero corrections and the queue warning are separate, legible lines. The approval was enabled after reading to the end. The temporary capture `member arrives 1920` passed. `member arrives 1366` failed first because the panel was closed and then because the card had not been scrolled to the end. Opening the panel and scrolling as in the reader's spec passed. No fixture change was kept.

### R802

- In `web/e2e-assistant/journey.spec.ts` the common expected value at line 2441 now includes `secondChecks: 0` and `undecided: 0`. Both approval replies and the stored result keep their complete object comparisons (formerly 2467, 2483 and 2558).
- Both counts were already present. In `backend/api/v2/project_removal.py`, lines 108–146 count open work, lines 53–55 and 93–102 give it to the card and lines 506–512 to the page. `backend/assistant/runtime.py` 1754–1765 supplies the reviewed counts. `web/src/assistant/removal.ts` 52–65 renders the work counts and correction status.
- `backend/assistant/project_deletion.py` 42–50 reads the actual deletion reply. `backend/assistant/runtime.py` 1495–1500 copies both counts into the stored step and 2171–2174 states them in the final answer. `web/src/assistant/useAssistantRun.ts` 288 and 471 use the stored step or the direct receipt respectively. Both call `web/src/messages.lifecycle.ts` 309–325, also used by the page at 343 and `StartScreen.tsx` 1076.
- `mvg assistant` on 1bc62c1722, run 52909605565. The full panel set passed on the hosted team servers, with 62 passed, 0 failed, 0 expected failures and 0 skipped. This includes “삭제 응답을 잃은 관리자는 본인이 승인한 삭제의 저장된 결과를 대조한다” and “담당자가 기록 변경 뒤 다시 승인하면 삭제 결과만 받고 지난 요청은 열 수 없다”.

### Sixth-round verification

`mvr` on e7117e97c1, four processes on the development server. The 69 whole backend files gave 1,902 passed, 0 failed, 4 expected failures and 17 skipped. All 117 reader cases, 23 integration cases and 31 card comparisons passed. The five new tests include the four sweeps and the failure inserted after approval was requested. R802 changed only the browser expectation and report after this run.

<details>
<summary>Results by file under backend/tests</summary>

| File | Passed | Failed | Expected failures | Skipped |
|---|---:|---:|---:|---:|
| `test_assistant_access_changes.py` | 20 | 0 | 0 | 0 |
| `test_assistant_after_the_join_2026_12_29.py` | 12 | 0 | 0 | 0 |
| `test_assistant_approval_delivery.py` | 98 | 0 | 0 | 0 |
| `test_assistant_approval_door_2026_12_24.py` | 86 | 0 | 0 | 0 |
| `test_assistant_card_details.py` | 4 | 0 | 0 | 0 |
| `test_assistant_cards_match_writes_2026_12_22.py` | 31 | 0 | 0 | 0 |
| `test_assistant_cards_name_things_2026_12_29.py` | 9 | 0 | 0 | 0 |
| `test_assistant_codex_mcp.py` | 0 | 0 | 0 | 4 |
| `test_assistant_codex_permissions.py` | 0 | 0 | 0 | 2 |
| `test_assistant_codex_tools.py` | 0 | 0 | 0 | 5 |
| `test_assistant_collection_pages.py` | 6 | 0 | 0 | 0 |
| `test_assistant_commit.py` | 11 | 0 | 0 | 0 |
| `test_assistant_comparison_preview.py` | 6 | 0 | 0 | 0 |
| `test_assistant_data_boundary.py` | 15 | 0 | 0 | 0 |
| `test_assistant_decision_preview.py` | 36 | 0 | 0 | 0 |
| `test_assistant_deletions.py` | 5 | 0 | 0 | 0 |
| `test_assistant_destination.py` | 27 | 0 | 0 | 0 |
| `test_assistant_embeddings.py` | 7 | 0 | 0 | 0 |
| `test_assistant_good_label_2026_12_24.py` | 7 | 0 | 0 | 0 |
| `test_assistant_job_preview.py` | 42 | 0 | 0 | 0 |
| `test_assistant_live_replay.py` | 1 | 0 | 0 | 0 |
| `test_assistant_local_provider.py` | 58 | 0 | 0 | 0 |
| `test_assistant_operation_preview.py` | 41 | 0 | 0 | 0 |
| `test_assistant_photo_edits.py` | 33 | 0 | 0 | 0 |
| `test_assistant_prelabel_preview.py` | 12 | 0 | 0 | 0 |
| `test_assistant_product_journeys.py` | 22 | 0 | 0 | 0 |
| `test_assistant_project_changes.py` | 22 | 0 | 0 | 0 |
| `test_assistant_project_removal.py` | 16 | 0 | 0 | 0 |
| `test_assistant_reading_preview.py` | 7 | 0 | 0 | 0 |
| `test_assistant_reads_change_nothing_2026_12_22.py` | 18 | 0 | 0 | 0 |
| `test_assistant_registered_labels.py` | 16 | 0 | 0 | 0 |
| `test_assistant_replies.py` | 65 | 0 | 0 | 0 |
| `test_assistant_review_cards_2026_12_29.py` | 10 | 0 | 0 | 0 |
| `test_assistant_route_metadata.py` | 2 | 0 | 0 | 0 |
| `test_assistant_second_check_2026_12_22.py` | 10 | 0 | 0 | 0 |
| `test_assistant_settings_preview.py` | 36 | 0 | 0 | 0 |
| `test_assistant_subscription.py` | 16 | 0 | 0 | 0 |
| `test_assistant_subscription_launch.py` | 0 | 0 | 0 | 5 |
| `test_assistant_subscription_sandbox.py` | 2 | 0 | 0 | 0 |
| `test_assistant_task_preview.py` | 14 | 0 | 0 | 0 |
| `test_assistant_tool_disclosure.py` | 1 | 0 | 0 | 0 |
| `test_assistant_transcript_preview.py` | 6 | 0 | 0 | 0 |
| `test_assistant_trends.py` | 6 | 0 | 0 | 0 |
| `test_assistant_undo_second_answer_2026_12_24.py` | 21 | 0 | 0 | 0 |
| `test_assistant_write_values.py` | 16 | 0 | 0 | 0 |
| `test_copy_notices_are_told_2026_12_25.py` | 22 | 0 | 0 | 0 |
| `test_copy_removal_question_2026_12_24.py` | 11 | 0 | 0 | 0 |
| `test_crosscheck_assistant_door_2026_12_25.py` | 7 | 0 | 0 | 0 |
| `test_crosscheck_assistant_door_2026_12_25_names.py` | 4 | 0 | 0 | 0 |
| `test_crosscheck_assistant_merge_2026_12_29.py` | 6 | 0 | 4 | 0 |
| `test_crosscheck_integration_repairs_2026_12_27.py` | 23 | 0 | 0 | 0 |
| `test_crosscheck_lineorig_round2_2026_12_22.py` | 51 | 0 | 0 | 0 |
| `test_crosscheck_notices_2026_12_30.py` | 117 | 0 | 0 | 0 |
| `test_journey_notices_2026_12_30.py` | 65 | 0 | 0 | 0 |
| `test_local_host_remote_assistant.py` | 19 | 0 | 0 | 0 |
| `test_notice_fields_2026_12_23.py` | 32 | 0 | 0 | 0 |
| `test_notice_follow_2026_12_23.py` | 179 | 0 | 0 | 0 |
| `test_notice_numbers_2026_12_29.py` | 9 | 0 | 0 | 0 |
| `test_notices_third_2026_12_30.py` | 27 | 0 | 0 | 0 |
| `test_opened_server.py` | 4 | 0 | 0 | 0 |
| `test_release_gate.py` | 59 | 0 | 0 | 0 |
| `test_removal_ledger_pages.py` | 5 | 0 | 0 | 0 |
| `test_removal_notices.py` | 58 | 0 | 0 | 0 |
| `test_service_text_encoding.py` | 5 | 0 | 0 | 0 |
| `test_site_time_guard.py` | 71 | 0 | 0 | 0 |
| `test_team_assistant.py` | 46 | 0 | 0 | 1 |
| `test_unread_notices_2026_12_23.py` | 24 | 0 | 0 | 0 |
| `test_upgrade_changes_2026_12_23.py` | 101 | 0 | 0 | 0 |
| `test_upgrade_comparison.py` | 84 | 0 | 0 | 0 |

</details>

The sweep used one known correction per project, a test receiver and one damaged table root at a time. It does not establish the result of several simultaneous faults, all delivery races or the lock time of `quick_check` on large ledgers. The full backend suite and delivery to an outside receiver were not run.

On 1bc62c1722, `mvr` confirmed tsc, ESLint and Prettier again and ran `crosscheckRemoval.test.ts` with 2 passed, 0 failed, 0 expected failures and 0 skipped. All pytest, generator, web check, browser and temporary team server processes finished. Only the checking shell remained in the development checkout and none of the test ports was listening. Removed the checkout and temporary directory with `mvr --drop`.

# Sixth reading: W22 to W27 after the repair

**Verdict: not signed.** W22 to W27 are closed for the cases that named them, but the removal names five decisions at most, and three findings behind that limit meet the stop rule: with six corrections owed one damaged page leaves no way out (W28), a dialog with an unknown number hides that it names only some of them (W29), and an approval covers a correction exchanged behind the five names (W30). The list for the coordinator holds 3 more items (W31, W32, W33).

Read: 7eaebbeef7 with the author's sixth round d9141d867a, merged into this branch by fast-forward. No product file was changed in this branch.

## 1. Closed or not

The proof is one group rollback of the product part of the round (`git diff a907586cb1 d9141d867a` over `backend/api`, `backend/assistant` and `web/src/assistant/removal.ts`), taken back together in the working copy on the server only. Each repair alone was not taken out.

| No. | State | Fails before, passes after |
|---|---|---|
| W22 | closed up to five corrections; beyond that W28 and W29 | `test_a_correction_the_server_knows_is_sent_or_named` (6) |
| W23 | closed up to five corrections; the same dead end with six is W28 | `test_one_damaged_page_of_the_ledger_leaves_a_way_out` (7) |
| W24 | closed | `test_a_settlement_that_fails_is_a_refusal_with_a_sentence` (3) |
| W25 | closed up to five corrections; beyond that W30 | `test_a_smaller_number_of_other_corrections_is_shown_first` |
| W26 | closed | `test_the_assistant_says_that_a_correction_waits` |
| W27 | closed | `test_a_queue_that_cannot_be_read_gives_a_card_that_can_be_approved`, and `W27` in `web/src/assistant/crosscheckRemoval.test.ts` |

I read every line that the author changed in my files: six strict marks and one `it.fails` went, nothing else. Every assertion is as strong as before.

## 2. Ruling 1: is it one rule

Mostly. What is owed, and what is known of it, is decided in one place, `decision_records._removal_losses`, for the dialog, the card, the settlement and the last check. Whether the write path works is asked of the whole file (`quick_check`) and not table by table, and `settle_removal` treats every database error alike. Two things are still made by hand:

- the list of six queue tables in `_removal_losses`. It turns the number into "unknown" although the server has just counted the corrections, also when no receiver is set and none of these tables matters. This is the input of W29;
- the number of names. `CORRECTION_EXAMPLES = 5` is a limit for a sentence, and since this round it is also the list that a failed send is compared with. This is W28.

### Sweeps

One project for each entry, one correction owed, the first page of the table damaged. "Ends" means deleted, within at most three approvals, then the notice switched off, then two more.

| Sweep | Cases | Result |
|---|---:|---|
| One table, 104 tables, receiver off and on, page and assistant | 416 | all deleted at the first approval; no 500 |
| Two tables at once, all 91 pairs of 14 tables, receiver off and on, page and assistant | 364 | all deleted at the first approval; no 500 |
| Damaged between the dialog and the approval, 104 tables, receiver off and on, page and assistant | 416 | all deleted at the first or second approval; no 500 |
| Damaged after the first check of the approval, before the settlement, page | 208 | the same |
| One table, and the receiver answers 503, page | 104 | 101 end in a deletion, most of them after the notice was switched off; 3 do not (W31) |

In every deletion the correction was sent, or its decision was named in the last dialog and in the record, except when `notice_pass_due` was one of the damaged tables (W33). The refusals between dialog and approval name the new numbers. The 14 tables of the pairs: `hook`, `hook_revision`, `notice_pass_due`, `notice_told`, `decisions`, `decision_revisions`, `damaged_decisions`, `outbox`, `mail_outbox`, `delivery_attempts`, `alert_first_failure`, `drift_fill`, `photo_decisions`, `line_words`. So the neighbour with two damaged tables gave no finding of its own.

## 3. Ruling 2

`test_an_approval_of_the_page_covers_the_decisions_of_the_dialog`. Up to five corrections the ruling holds: (1, 2) then (1, 3), or then (3), is refused with the new names. A pure decrease is refused too, by another count of the same dialog (fewer pictures are held by a reject); that asks once more than needed and I count nothing. With seven owed it does not hold: W30. The assistant refuses each of these, because its card is bound to the whole ledger (`test_the_assistant_asks_again_after_any_other_decision`).

## 4. The assistant against the page

The three counts are the same at every place, with each count at 1 and with each unknown: `test_the_assistant_tells_the_three_counts_of_the_page` (dialog, card, final sentence, stored result and record of the deletion) and the new case in `crosscheckRemoval.test.ts` (what the panel and the page make of them).

| Place | Lines |
|---|---|
| Source of all | `backend/api/v2/project_removal.py` 53, `statements`, over `corrections_on_removal` and `_open_work` |
| Dialog of the page | `project_removal.summary` 498; `web/src/messages.lifecycle.ts` 309 and 339 |
| Card | `project_removal.Review.counts` 93; `backend/assistant/runtime.py` 1787; `web/src/assistant/removal.ts` 63 to 65 |
| Stored result | `backend/assistant/project_deletion.py` 42 to 50; `runtime.py` 1517 to 1521 |
| Final sentence | `runtime.py` 2193 to 2196; in the panel `web/src/assistant/useAssistantRun.ts` 288 and 471 |

The words differ a little and the numbers do not: the card says "확정하지 않은 재검 N건", the page and the result say "판정하지 않은 재검 N장".

## 5. New findings

"Stop" is the number of the harm in the stop rule.

| No. | Severity, for whom | Place | Input | Answer of the product | Required | Case |
|---|---|---|---|---|---|---|
| W28, stop 3 | MAJOR. For who deletes a project | `decision_records.settle_removal`: `pending.keys() <= set(approved.ids)`, and `ids[:CORRECTION_EXAMPLES]` in `_removal_losses` | The receiver answers, six corrections are owed, one page is damaged: of `drift_fill`, `outbox`, `delivery_attempts` or `alert_first_failure` (cases), or of `hook_revision`, `ledger_identity`, `live_copy_returns`, `restored_numbers` or `trend_lookup_fill` (probe) | Every approval is 409 "정정 통보를 전송하지 못했습니다. 판정 번호를 다시 확인하십시오. 서버 관리자는 설정에서 통보를 해제할 수 있습니다." The new dialog shows the same five names. Switching the notice off is a 503. Approvals after it are 409 | The dialog names every decision that it asks to waive, or says how many it does not name, and the failed send is compared with that | `test_one_damaged_page_with_many_corrections_leaves_a_way_out` (4; with five owed the same damage is deleted) |
| W29, stop 2 | MAJOR. For the receiver of the parts | `_removal_losses` with `CorrectionLoss.fields`: the rest is said only when the number is known | No receiver is set, seven corrections are owed and every decision can be read; one page of `outbox` or `hook` is damaged | The dialog says that the number is unknown, names five and asks to tell the receiver of the changed decisions. Two decisions that the server knows are named nowhere: not in the dialog, the answer or the record. Deleted at the first approval. The healthy ledger says "외 2건" | As W28 | `test_the_dialog_says_that_it_does_not_name_every_correction` (2, and the healthy control) |
| W30, stop 2 | MEDIUM. For who approves on the page | `project_removal.accepts_statements`: compares the five names, and the number for the rest | No damage, no receiver, eight photos told as a pass. The dialog shows seven corrections, 1 to 5 by name and "외 2건". Then 7 is a pass again and 8 is rejected | Deleted at the first approval. Photo 8 was no correction when the dialog was read, and neither the dialog nor the record names it | The approval is compared with all decisions that the dialog counted | `test_an_approval_of_the_page_covers_the_decisions_of_the_dialog`, last parameter |
| W31, list | MEDIUM. For who deletes | `decision_records.configure`, the switch that the refusal names | One correction owed, the receiver answers 503, and one page of `hook_actor`, `alert_first_failure` or `input_stopped` is damaged | `corrections_pending`; switching the notice off is a 503 | The step that the refusal names works. Not counted as stop 3: it needs a receiver that is gone as well, and the other step of the sentence leads on. When the receiver answers the next retry, the approval deletes | `test_a_receiver_that_is_gone_can_be_switched_off` (3) |
| W32, list | MINOR. For who deletes through the assistant | `backend/assistant/runtime.py` 1251: every `project_removal_changed` gets the sentence of a change | Six corrections owed, a page of `decision_revisions` damaged | "확인한 뒤 … 바뀌어 삭제하지 않았습니다", although nothing changed. The page says that the notice can be switched off, and here that works | The page's sentence, as for W26. Not counted as stop 3: the page shows the step | `test_the_assistant_names_the_way_out_of_a_failed_send` |
| W33, list | MEDIUM. For the receiver of the parts | `_removal_losses` reads the receipts only from `notice_pass_due` | One page of `notice_pass_due` is damaged; `notice_corrections` can be read and holds the decision | "Unknown", no name, deleted | The decision is named from the second table. Not counted as a stop: the dialog says that the number is unknown and asks to tell the receiver, and in the fifth reading I held an unreadable receipt for unknown. By the letter of ruling 1 the server still knows it, so this one is for the coordinator to rule | `test_a_correction_that_a_second_table_names_is_named` |

W28, W29 and W30 are one cause at three places. W30 needs no damage.

**New or older.** With the author's round taken back, W28 with `outbox` does not appear (the correction was lost in silence then, W22); with `drift_fill`, `delivery_attempts` and `alert_first_failure` the dead end was there before (W23) and stays for six corrections. W29, W30 and W33 are older than this round, and W31 for `hook_actor` and `input_stopped`. I had not found them in the fifth reading, where every case owed one correction or two. W32 came with the round: the page answered 500 there before.

**Cost of `quick_check`, not a finding.** With one correction owed and 200,000 more decisions (874 MB) one check took 0.4 s and one approval ran it twice. The dialog itself took 16 s there, the approval 32 s; the check is not the reason. The file was in the memory of the server; a cold disk was not measured.

## Runs of the sixth reading

Development server (`mvr`).

- Final run, four processes: `test_crosscheck_notices_sixth_2026_12_31.py` 11 passed, 12 expected failures; `test_crosscheck_notices_2026_12_30.py` 117 passed; `test_removal_notices.py`, `test_notices_third_2026_12_30.py` and `test_removal_ledger_pages.py` (the author's sweep) 90 passed; `test_assistant_project_removal.py`, `test_assistant_subscription.py`, `test_team_assistant.py`, `test_crosscheck_integration_repairs_2026_12_27.py` and `test_assistant_cards_match_writes_2026_12_22.py` 132 passed, 1 skipped (it needs a real provider key). Together 350 passed, 0 failed, 12 expected failures, 1 skipped.
- Web: 37 unit files (`src/assistant` and `messages.lifecycle.test.ts`) 513 passed, 0 failed, 1 expected failure. `tsc --noEmit`, and ESLint and Prettier on my file, pass.
- Group rollback: the 19 cases of W22 to W27 failed, all that were run. `W27` in `crosscheckRemoval.test.ts` failed and its 3 neighbours passed. Of the new file 10 passed, 9 failed as marked, and 4 failed because that code fails in another way: `[6-outbox]`, `[5-drift_fill]`, W31 `[alert_first_failure]` and W32.
- Two earlier runs of the new file had 7 failed and then 1 failed. These were mistakes of my cases (the wait before a retry, the search for the stored result, a decrease that another count refuses), corrected before the final run.
- The probe files with the sweeps are not kept; their results are in section 2.

## Not checked in the sixth reading

The whole backend suite, the hosted lane, the browser cases (the author's hosted assistant run stands), a real disk fault, a real receiver, pairs of tables outside the 14, a damaged page that is not the first of its table, damage of the catalogue, simultaneous events, `quick_check` from a cold disk, W28 and W29 through the assistant, and each repair taken out alone.

## Seventh round

Merged 66556e22f0. The sixth reader's Python file changed only to remove the marks for 12 cases. The merged web file already had four ordinary cases, including the two new count comparisons. It had no expected failure to remove and is unchanged.

### What an approval covers

- W28–W30, 014f310318 and 14a03701d9. `_removal_losses` sorts every known waived decision ID and binds each to the notice revision and the decision bytes. This detects a new decision even when forwarding was off and the notice number did not advance. An exact reconstruction from the inspection keeps its original identity. `CorrectionLoss.identity` hashes the complete sequence. The page echoes this value in `expectedHolds`, including when the other holds are unknown. An assistant approval carries the server's review. A different set or revision requires another approval. During settlement, delivery can reduce what would be lost. The final check also recognizes an exact re-check written by that settlement, as detailed below.
- `CorrectionLoss.fields` limits the sentence and the preview's `correctionIds` to five. If more are known, both screens offer an expandable list from `allCorrectionIds`. Unknown totals say how many known entries are omitted from the sentence and that there may be others. The page reply, assistant receipt, stored result and deletion record use all known IDs in `correctionIds`. An unknown total stays unknown. The failed-send check uses the complete set and revisions.
- W33, 014f310318, 146e09341b and 97187a7656. A broken primary receipt read also consults the warning index, prior deliveries and queued passes. Those names do not prove a verdict. A readable primary source takes precedence over stale warnings. An unreadable recovery index cannot erase a readable decision revision.
- W31, 014f310318 and 146e09341b. A damaged optional attribution read is rolled back after reading the settings, revision and queue. If corruption aborts the ordinary switch-off, `configure` can disconnect without touching unrelated tables. It checks the same preconditions, refuses to skip a restore audit and rotates the settings revision. The normal setup still clears the former receiver's decisions before a new receiver can get them.
- W32, 014f310318 and 97187a7656. An unreadable notice number cannot prove which revision the sender tried. A failed send without that proof returns 409 `correction_send_failed` with the administrator's switch-off step. The assistant passes the same sentence through. A changed set still gets a new review.

### Timing on the development server

`mvr`, one Python test process, warm synthetic ledger, one correction due, test receiver, team application with a stand-in evaluator and `opened_release` for the line. The temporary test timed the real approval routes. While `_open_work` ran in a second thread it sent a fresh line request, fetched the first decisions page of the other project and replayed a line request on the same server. Every response was 200 and both probes finished before removal returned. The numbers below are seconds.

| Ledger and one-minute load | Step | Total | Open work | First correction read including page check | Fresh line | Other page | Replay |
|---|---|---:|---:|---:|---:|---:|---:|
| 200,000 decisions, 920,539,136 bytes, pass-heavy, 20.7–21.2 | Dialog | 15.046 | 14.578 | 0.451 | 0.235 | 0.013 | 0.069 |
| Same | Approval | 31.219 | 14.675 + 15.329 | 0.425 | 0.243 | 0.013 | 0.061 |
| 200,001 decisions, 920,543,232 bytes, reject-heavy, 25.3–25.9 | Dialog | 3.288 | 2.529 | 0.742 | 0.215 | 0.008 | 0.058 |
| Same | Approval | 6.101 | 2.481 + 2.425 | 0.461 | 0.216 | 0.014 | 0.078 |

The pass-heavy approval spent 30.004 seconds in two open-work scans. Each candidate pass needs its current stops checked in Python. The sender took 0.693 seconds including another 0.417-second correction read. The first line and page before removal took 0.499 and 0.012 seconds. Neither concurrent limit was crossed. During preview the chosen row shows “보류 확인 중…” and the project menus are disabled. The dialog opens once the numbers arrive. No cold disk, physical fault, real model or external network latency was measured.

### Checks

- Group rollback on 66556e22f0 with only the marks removed, `mvr`, 11 passed, 12 failed, 0 expected failures, 0 skipped. No separate per-fix rollback. These were the failures in `test_crosscheck_notices_sixth_2026_12_31.py`:
- `test_one_damaged_page_with_many_corrections_leaves_a_way_out[6-drift_fill]`
- `test_one_damaged_page_with_many_corrections_leaves_a_way_out[6-alert_first_failure]`
- `test_a_receiver_that_is_gone_can_be_switched_off[alert_first_failure]`
- `test_an_approval_of_the_page_covers_the_decisions_of_the_dialog[first4-later4-409]`
- `test_a_receiver_that_is_gone_can_be_switched_off[input_stopped]`
- `test_the_dialog_says_that_it_does_not_name_every_correction[hook]`
- `test_one_damaged_page_with_many_corrections_leaves_a_way_out[6-outbox]`
- `test_one_damaged_page_with_many_corrections_leaves_a_way_out[6-delivery_attempts]`
- `test_a_receiver_that_is_gone_can_be_switched_off[hook_actor]`
- `test_the_assistant_names_the_way_out_of_a_failed_send`
- `test_the_dialog_says_that_it_does_not_name_every_correction[outbox]`
- `test_a_correction_that_a_second_table_names_is_named`

- Initial focused checks without the app cleanup plugin, `mvr`, 210 passed, 5 failed, 0 expected failures, 0 skipped. All 23 sixth-reader cases passed. The optional attribution read repeated its SQLite error at commit in `test_removal_correction_set.py::test_switch_off_when_receiver_is_gone`. A stale warning changed the total to unknown in `test_crosscheck_notices_2026_12_30.py::test_every_stored_form_is_counted_the_same_at_the_three_places` for `[line-off]`, `[line-on]`, `[line, person-off]` and `[line, person-on]`. Both causes were corrected in 146e09341b.
- `mvr` web on 0b47d5c7b6. All 426 unit files ran, 4,183 passed, 0 failed, 3 expected failures, 0 skipped. Both type generators ran and only the web output changed. The three generator checks, tsc, ESLint and Prettier passed. The first baseline command found no Python on the default path. All Python checks used the development server's backend environment explicitly.
- Temporary Chromium check, `mvr`, 2 passed, 0 failed, 0 expected failures, 0 skipped. Inspected full-size captures of the page dialog and assistant approval at 1366×768 and 1920×1080. A manager's real team session received a simulated unknown total and 200 known IDs. Both lists opened and showed 200 entries, the page scrolled to the last, and the action buttons stayed accessible. The smaller assistant panel scrolls. No captures or temporary test code are tracked.
- Hosted `mvg assistant`, 14a03701d9, run 52932975557. All 62 passed, 0 failed, 0 expected failures, 0 skipped. The workflow-only branch entry in 0b47d5c7b6 was removed in ec60f14b29.
- Hosted `mvg workflow customer-life.yml`, 0b47d5c7b6, run 52935483223. Five jobs, 0 passed, 5 failed, 0 expected failures, 0 skipped. All failed at Customer installation. `life (ubuntu-24.04, A)` and `life (ubuntu-22.04, A)` flagged `correctionWarning` in operations status, inspection and inspection photos. `life (ubuntu-22.04, B)` reported that field on eight photos at offline update. `life (ubuntu-24.04, C)` and `life (ubuntu-22.04, C)` reported port recovery exit 3, the wrong revision and a mismatch at `customer_api.py:4317`. No failure named a removal field. This life run failed with the known R799 faults on the old base and was not repeated at the coordinator’s direction.
- `mvr` on 97187a7656. Across 71 whole Python files, 1,944 passed, 3 failed, 1 setup error, 4 expected failures and 17 skipped. The 104-table switch-off sweep passed. With `hook` or `hook_revision` damaged, the refusal led to an approvable deletion. The other 102 switched off, including all three settings reads with the actual revision headers. The four removal sweeps also passed. The new cases exercised both routes with 6, 7 (unknown total) and 200 corrections. Addition, removal, exchange, changed notice number and changed decision bytes past the first five all required fresh approval.
- `test_notices_third_2026_12_30.py::test_preview_counts_an_unseen_correction_without_sending_or_naming_it[shipped]` and `[opened_release]` returned 409. The approved comparison itself stores the re-check it projected. Fix e8e7cb00a reads that exact revision in the comparison transaction, only for an ID already covered. A later edit, even of the same ID, still refuses. `test_assistant_destination.py::test_provider_switch_while_waiting_for_a_reply_stops_before_the_next_action` could not bind the fixture port. `test_upgrade_changes_2026_12_23.py::test_every_table_and_store_of_the_product_is_placed` named `trend_waiting_changes`, added by a2fabe8867 in the merged base. No table or store was added by this round.

<details>
<summary>Development server results by whole file on 97187a7656</summary>

| File under backend/tests | Passed | Failed | Setup errors | Expected failures | Skipped |
|---|---:|---:|---:|---:|---:|
| `test_assistant_access_changes.py` | 20 | 0 | 0 | 0 | 0 |
| `test_assistant_after_the_join_2026_12_29.py` | 12 | 0 | 0 | 0 | 0 |
| `test_assistant_approval_delivery.py` | 98 | 0 | 0 | 0 | 0 |
| `test_assistant_approval_door_2026_12_24.py` | 86 | 0 | 0 | 0 | 0 |
| `test_assistant_card_details.py` | 4 | 0 | 0 | 0 | 0 |
| `test_assistant_cards_match_writes_2026_12_22.py` | 31 | 0 | 0 | 0 | 0 |
| `test_assistant_cards_name_things_2026_12_29.py` | 9 | 0 | 0 | 0 | 0 |
| `test_assistant_codex_mcp.py` | 0 | 0 | 0 | 0 | 4 |
| `test_assistant_codex_permissions.py` | 0 | 0 | 0 | 0 | 2 |
| `test_assistant_codex_tools.py` | 0 | 0 | 0 | 0 | 5 |
| `test_assistant_collection_pages.py` | 6 | 0 | 0 | 0 | 0 |
| `test_assistant_commit.py` | 11 | 0 | 0 | 0 | 0 |
| `test_assistant_comparison_preview.py` | 6 | 0 | 0 | 0 | 0 |
| `test_assistant_data_boundary.py` | 15 | 0 | 0 | 0 | 0 |
| `test_assistant_decision_preview.py` | 36 | 0 | 0 | 0 | 0 |
| `test_assistant_deletions.py` | 5 | 0 | 0 | 0 | 0 |
| `test_assistant_destination.py` | 26 | 0 | 1 | 0 | 0 |
| `test_assistant_embeddings.py` | 7 | 0 | 0 | 0 | 0 |
| `test_assistant_good_label_2026_12_24.py` | 7 | 0 | 0 | 0 | 0 |
| `test_assistant_job_preview.py` | 42 | 0 | 0 | 0 | 0 |
| `test_assistant_live_replay.py` | 1 | 0 | 0 | 0 | 0 |
| `test_assistant_local_provider.py` | 58 | 0 | 0 | 0 | 0 |
| `test_assistant_operation_preview.py` | 41 | 0 | 0 | 0 | 0 |
| `test_assistant_photo_edits.py` | 33 | 0 | 0 | 0 | 0 |
| `test_assistant_prelabel_preview.py` | 12 | 0 | 0 | 0 | 0 |
| `test_assistant_product_journeys.py` | 22 | 0 | 0 | 0 | 0 |
| `test_assistant_project_changes.py` | 22 | 0 | 0 | 0 | 0 |
| `test_assistant_project_removal.py` | 16 | 0 | 0 | 0 | 0 |
| `test_assistant_reading_preview.py` | 7 | 0 | 0 | 0 | 0 |
| `test_assistant_reads_change_nothing_2026_12_22.py` | 18 | 0 | 0 | 0 | 0 |
| `test_assistant_registered_labels.py` | 16 | 0 | 0 | 0 | 0 |
| `test_assistant_replies.py` | 65 | 0 | 0 | 0 | 0 |
| `test_assistant_review_cards_2026_12_29.py` | 10 | 0 | 0 | 0 | 0 |
| `test_assistant_route_metadata.py` | 2 | 0 | 0 | 0 | 0 |
| `test_assistant_second_check_2026_12_22.py` | 10 | 0 | 0 | 0 | 0 |
| `test_assistant_settings_preview.py` | 36 | 0 | 0 | 0 | 0 |
| `test_assistant_subscription.py` | 16 | 0 | 0 | 0 | 0 |
| `test_assistant_subscription_launch.py` | 0 | 0 | 0 | 0 | 5 |
| `test_assistant_subscription_sandbox.py` | 2 | 0 | 0 | 0 | 0 |
| `test_assistant_task_preview.py` | 14 | 0 | 0 | 0 | 0 |
| `test_assistant_tool_disclosure.py` | 1 | 0 | 0 | 0 | 0 |
| `test_assistant_transcript_preview.py` | 6 | 0 | 0 | 0 | 0 |
| `test_assistant_trends.py` | 6 | 0 | 0 | 0 | 0 |
| `test_assistant_undo_second_answer_2026_12_24.py` | 21 | 0 | 0 | 0 | 0 |
| `test_assistant_write_values.py` | 16 | 0 | 0 | 0 | 0 |
| `test_copy_notices_are_told_2026_12_25.py` | 22 | 0 | 0 | 0 | 0 |
| `test_copy_removal_question_2026_12_24.py` | 11 | 0 | 0 | 0 | 0 |
| `test_crosscheck_assistant_door_2026_12_25.py` | 7 | 0 | 0 | 0 | 0 |
| `test_crosscheck_assistant_door_2026_12_25_names.py` | 4 | 0 | 0 | 0 | 0 |
| `test_crosscheck_assistant_merge_2026_12_29.py` | 6 | 0 | 0 | 4 | 0 |
| `test_crosscheck_integration_repairs_2026_12_27.py` | 23 | 0 | 0 | 0 | 0 |
| `test_crosscheck_lineorig_round2_2026_12_22.py` | 51 | 0 | 0 | 0 | 0 |
| `test_crosscheck_notices_2026_12_30.py` | 117 | 0 | 0 | 0 | 0 |
| `test_crosscheck_notices_sixth_2026_12_31.py` | 23 | 0 | 0 | 0 | 0 |
| `test_journey_notices_2026_12_30.py` | 65 | 0 | 0 | 0 | 0 |
| `test_local_host_remote_assistant.py` | 19 | 0 | 0 | 0 | 0 |
| `test_notice_fields_2026_12_23.py` | 32 | 0 | 0 | 0 | 0 |
| `test_notice_follow_2026_12_23.py` | 179 | 0 | 0 | 0 | 0 |
| `test_notice_numbers_2026_12_29.py` | 9 | 0 | 0 | 0 | 0 |
| `test_notices_third_2026_12_30.py` | 25 | 2 | 0 | 0 | 0 |
| `test_opened_server.py` | 4 | 0 | 0 | 0 | 0 |
| `test_release_gate.py` | 59 | 0 | 0 | 0 | 0 |
| `test_removal_correction_set.py` | 18 | 0 | 0 | 0 | 0 |
| `test_removal_ledger_pages.py` | 5 | 0 | 0 | 0 | 0 |
| `test_removal_notices.py` | 58 | 0 | 0 | 0 | 0 |
| `test_service_text_encoding.py` | 5 | 0 | 0 | 0 | 0 |
| `test_site_time_guard.py` | 71 | 0 | 0 | 0 | 0 |
| `test_team_assistant.py` | 46 | 0 | 0 | 0 | 1 |
| `test_unread_notices_2026_12_23.py` | 24 | 0 | 0 | 0 | 0 |
| `test_upgrade_changes_2026_12_23.py` | 100 | 1 | 0 | 0 | 0 |
| `test_upgrade_comparison.py` | 89 | 0 | 0 | 0 | 0 |

</details>

### Join checks

- Before the merge, `mvr` on e8e7cb00a0, app cleanup plugin disabled. The eight files gave 377 passed, 1 failed, 0 expected failures, 0 skipped. The one failure was `test_upgrade_changes_2026_12_23.py::test_every_table_and_store_of_the_product_is_placed` above, with 100 other cases passing. Both earlier 409 cases passed in `test_notices_third_2026_12_30` (27). `test_removal_correction_set` (20) includes both outcomes after settlement, the switch-off sweep and matching the refusal word for word. Also passed `test_crosscheck_notices_sixth_2026_12_31` (23), `test_crosscheck_notices_2026_12_30` (117), `test_removal_notices` (58), `test_assistant_project_removal` (16) and `test_assistant_subscription` (16).
- Merged 78a5c29e06 without conflicts at 1cfaa65fc0. No edits to the upgrade inventory or the seeding of notice history. The customer-life workflow has no entry for this branch.
- Hosted `mvg assistant`, 1cfaa65fc0, run 52954266497. All 62 passed, 0 failed, 0 expected failures, 0 skipped.
- On the coordinator’s instructions I stopped the 459-file selection by its four pytest process IDs and the standalone `test_one_verdict_at_every_exit.py` by its process ID. Their incomplete logs showed 494 passed, 0 failed, 5 expected failures, 3 skipped and 86 passed, 0 failed, 3 expected failures, 0 skipped respectively. These partial counts are excluded below. The coordinator runs the longer file at integration. The assistant runtime search matched 33 files, above the requested limit. I did not run the whole backend suite.
- Known on the merged base, outside the narrowed rerun, were R809 (three cases in `test_rollback_set_aside_2026_12_22.py`), R812 (`test_release_lock_exits.py::test_the_lock_is_the_last_condition_and_is_about_the_models_own_pass_only`) and the high-load `test_lock_order_2026_12_29.py::test_every_project_page_during_commits`. The timing-sensitive `test_crosscheck_longlocks_third_2026_12_31.py::test_a_pass_from_before_the_history_is_withdrawn_later` passed here.
- Development server `mvr`, 1cfaa65fc0, 29 whole Python files. The narrowed selection gave 1,157 passed, 0 failed, 0 setup errors, 23 expected failures, 0 skipped. Both notice readings, the new correction cases and all eight guards passed.

<details>
<summary>Joined backend results by file</summary>

| File | Passed | Failed | Setup errors | Expected failures | Skipped |
|---|---:|---:|---:|---:|---:|
| `test_assistant_cards_match_writes_2026_12_22.py` | 31 | 0 | 0 | 0 | 0 |
| `test_assistant_project_removal.py` | 16 | 0 | 0 | 0 | 0 |
| `test_assistant_trends.py` | 6 | 0 | 0 | 0 | 0 |
| `test_crosscheck_integration_repairs_2026_12_27.py` | 23 | 0 | 0 | 0 | 0 |
| `test_crosscheck_late_2026_12_30.py` | 24 | 0 | 0 | 0 | 0 |
| `test_crosscheck_lineorig_round2_2026_12_22.py` | 51 | 0 | 0 | 0 | 0 |
| `test_crosscheck_listwaits_2026_12_30.py` | 87 | 0 | 0 | 9 | 0 |
| `test_crosscheck_longlocks_fourth_2026_12_31.py` | 26 | 0 | 0 | 10 | 0 |
| `test_crosscheck_longlocks_third_2026_12_31.py` | 42 | 0 | 0 | 4 | 0 |
| `test_crosscheck_notices_2026_12_30.py` | 117 | 0 | 0 | 0 | 0 |
| `test_crosscheck_notices_sixth_2026_12_31.py` | 23 | 0 | 0 | 0 | 0 |
| `test_crosscheck_writes_data_2026_12_29.py` | 32 | 0 | 0 | 0 | 0 |
| `test_field_learning_stops.py` | 42 | 0 | 0 | 0 | 0 |
| `test_label_save_form_2026_12_29.py` | 2 | 0 | 0 | 0 | 0 |
| `test_late_requests_2026_12_30.py` | 23 | 0 | 0 | 0 | 0 |
| `test_late_requests_second_2026_12_30.py` | 169 | 0 | 0 | 0 | 0 |
| `test_list_waits_2026_12_30.py` | 27 | 0 | 0 | 0 | 0 |
| `test_notices_third_2026_12_30.py` | 27 | 0 | 0 | 0 | 0 |
| `test_opened_server.py` | 4 | 0 | 0 | 0 | 0 |
| `test_record_recovery_2026_12_23.py` | 120 | 0 | 0 | 0 | 0 |
| `test_release_gate.py` | 59 | 0 | 0 | 0 | 0 |
| `test_removal_correction_set.py` | 20 | 0 | 0 | 0 | 0 |
| `test_removal_notices.py` | 58 | 0 | 0 | 0 | 0 |
| `test_repository_checks.py` | 20 | 0 | 0 | 0 | 0 |
| `test_service_text_encoding.py` | 5 | 0 | 0 | 0 | 0 |
| `test_site_time_guard.py` | 71 | 0 | 0 | 0 | 0 |
| `test_upgrade_receipt_history.py` | 6 | 0 | 0 | 0 | 0 |
| `test_upgrade_report_words_2026_12_30.py` | 4 | 0 | 0 | 0 | 0 |
| `test_every_test_has_a_lane_2026_12_30.py` | 22 | 0 | 0 | 0 | 0 |

</details>

- Development server `mvr`, 1cfaa65fc0. All 428 web unit files ran, 4,191 passed, 0 failed, 15 expected failures, 0 skipped. Both API type checks, the assistant coverage generator check, TypeScript, ESLint and Prettier passed.
- The final process listing showed only the checking shell. No pytest, browser, test server, web checks or listeners remained in use by this work. Removed the development checkout and scratch data with `mvr --drop`.

# Seventh reading: W28 to W33 after the repair

**Verdict: signed.** W28 to W33 are closed for the cases that named them, and I found no correction that is lost or sent in a wrong word, no approval that covers a decision the person was not shown, and no state without a way out behind one unreadable page. The list for the coordinator holds nine items (W37 to W45). W37 is the nearest to a stop, and section 5 says why I did not count it as one.

Read: the local stack 9e02d08494 with the author's seventh round 80ec19cb9c, merged into this branch by fast-forward. No product file was changed in this branch.

## 1. Closed or not

I took each repair out alone in a copy on the server, and then the whole round (the product part of 014f310318, 146e09341b, 97187a7656 and e8e7cb00a0 taken back together).

| No. | State | Fails with only this repair taken out | Is the group rollback enough |
|---|---|---|---|
| W28 | closed | `test_six_named_corrections_need_no_switch_off` (4) | No. The four old cases stay green without it, because the switch-off that W31 repaired leads on as well. The new case asks for the deletion without the switch |
| W29 | closed | `test_the_dialog_says_that_it_does_not_name_every_correction` (2) | Yes |
| W30 | closed | `test_an_approval_of_the_page_covers_the_decisions_of_the_dialog`, last parameter | Yes |
| W31 | closed for its three tables; the page has a neighbour, W44 | `test_a_receiver_that_is_gone_can_be_switched_off` (3) | Yes |
| W32 | closed | `test_the_assistant_names_the_way_out_of_a_failed_send` | Yes |
| W33 | closed | `test_a_correction_that_a_second_table_names_is_named` | Yes |

The recognition of the comparison's own re-check (e8e7cb00a0) taken out alone turns no case of my file red. It rests on the author's `test_only_the_revision_written_by_settlement_is_covered`.

I read each changed line of the two files. In mine only strict marks went. In `test_removal_notices.py` the comparison of dialog, answer and record now also asks for every number beyond five. Every assertion is as strong as before or stronger.

## 2. What an approval covers

- **Not in the digest.** `_removal_revision` holds the notice number and the bytes of the decision. Not in it: the column `at`, what the receiver was told (`notice_told`), the queue, the address, and the settings that turn a stored pass into a re-check. None of these changes which decision is lost. The numbers of open work are compared beside it. An unreadable number and a missing one give the same digest, but the body still counts.
- **Numbers that the pattern leaves out.** A decision whose number does not match (a space, Korean letters, 129 characters) is counted but neither named nor bound (probe: 5 counted, 2 named). The product makes only hexadecimal numbers and `<inspection>-<photo>`, so I found no input of the product for it.
- **`settled`.** It reads whatever stands in the comparison's transaction. A change of an already named decision between the check of the approval and that transaction is taken for the comparison's own: shown by a probe that writes the ledger directly. I found no writer in the product that can do it. The routes that save a decision take the project's lock, and a person's save sent at that moment waited until the project was gone. By reading and one probe, not by a case for each writer.
- **Requests without a set.** `test_only_a_request_without_any_number_needs_no_set`: every request with a name, a number or the holds, but without the set, is refused when corrections with numbers exist (8 forms). One request is not: `DELETE` with no parameter at all. It showed nobody anything. Its answer and the record name all corrections. The assistant's approval carries its own review.
- **Three nulls in `holds`.** The server turns them into no holds in the deletion record; the page's `removalWarning` says that the number is unknown. The card of the assistant does not read `holds`. I found no reader that takes null for 0.

## 3. The way out with a damaged record

The second transaction checks the settings revision, the queue revision, the address that was approved and a restore that waits. It takes away the address and changes the revision. It leaves the queue, the delivery history, the note of the stopped input and the name of who set it up.

A receiver that is set up afterwards gets nothing of the former one. With each of `hook_actor`, `alert_first_failure`, `input_stopped` and `delivery_attempts` damaged, setting a new address is refused (503) and nothing is sent. What stays behind is told wrongly: W39. The sentence for a restore that waits is wrong too: W40.

## 4. `correction_send_failed`

It is said when `decision_revisions` cannot be read, when the send fails and the decisions differ from the approved ones, and when a page is damaged after the check of the approval. In all 1,508 cases of the sweep the receiver did not have the correction when the sentence was said, so it is true there. The assistant says the same words. The switch-off works after it in every case but one pair (W45). The settings page itself does not always offer it (W44).

One change on the page: this refusal has its own code now, so the page shows the sentence and no longer opens the dialog with the new numbers. The person opens it again.

## 5. New findings

All on the list; none holds the signature.

| No. | Severity, for whom | Place | Input | Answer of the product | Case |
|---|---|---|---|---|---|
| W37 | MEDIUM. For who deletes a project that still inspects | `_removal_losses`: when the join over the decisions fails, every told pass is a name, and the approval is bound to the set | One leaf page of `decisions` is damaged. A pass is told between each dialog and its approval | Every approval on the page is 409 "삭제할 자료가 바뀌었습니다", also the fourth. The healthy project is deleted at the first. Partly older: with the round taken back, the same case was refused in 2 of 3 runs and did not show the finding in the third. By reading, only the first five names counted there, and whether a new pass came among them depended on its random number. Now each new pass counts | `test_a_project_that_goes_on_inspecting_can_be_deleted[True]` |
| W38 | MEDIUM. For the receiver of the parts | The same place, and the title of `CorrectionList.tsx` | The same page damaged, nine told passes, all stand | All nine are named, passes that can be read included. The list is titled "확인된 정정 통보의 판정 번호 전체" and the text asks to tell the receiver of the changed decisions. With 20,000 told passes: 20,003 names, 0.8 MB, 3.5 s | `test_a_pass_that_stands_is_not_named_as_a_correction[True]` |
| W39 | MINOR. For the administrator | `configure`, second transaction; `messages.line.ts`, `held` | Switched off with `hook_actor`, `alert_first_failure` or `input_stopped` damaged | The old correction stays counted. The settings say "운영 알림 1건의 전송을 보류했습니다. 수신 주소를 저장하면 보류한 알림을 이 주소로 전송합니다". It is no operating alert and never goes to the next address | `test_nothing_waits_for_a_receiver_that_was_switched_off` (3) |
| W40 | MINOR. For the administrator | `configure`: a restore that waits raises the error of an unreadable page | A restored project whose address is not entered yet, `hook_actor` or `input_stopped` damaged, "통보 끝내기" | "통보 설정을 읽을 수 없어 해제하지 못했습니다", although the settings were just shown. The step that the sentence names does work | `test_a_restore_that_waits_is_not_called_unreadable` (2) |
| W41 | MEDIUM. For anybody in the project | Every route that waits for the lock of a project that is then gone | A save, a second dialog or a second deletion sent during a deletion | 503 "기록 파일을 읽을 수 없습니다. 관리자가 파일의 권한을 확인하거나 백업에서 복원해야 합니다". The project was deleted. Nothing is stored | `test_a_save_during_a_deletion_learns_of_the_deletion` |
| W42 | MEDIUM. For who has to tell the receiver | `StartScreen.tsx`, the window after the deletion; `AssistantPanel.tsx` | 200 corrections owed, deleted | The window names five and "외 195건" and asks to tell the receiver. The list was in the dialog, which is closed. The answer holds all 200, and after that only the file on the server | `W42` in `crosscheckRemoval.test.ts` (2, over the source) |
| W43 | MEDIUM. For who deletes | `StartScreen.tsx`, `useDeleteProject` | A large project is approved | The dialog closes and nothing says that the deletion runs, for as long as it takes. The project stands in the list with its menu. A second try meets W41 | `W43` in `crosscheckRemoval.test.ts` (over the source) |
| W44 | MEDIUM. For the administrator | `webhook_state` reads `failed_alerts` | The receiver answers 503, one page of `failed_alerts` is damaged | The deletion names the settings. Reading them is a 503, so the page offers no switch. The bare request works | `test_the_settings_page_can_switch_off_a_receiver_that_is_gone[failed_alerts]` |
| W45 | MEDIUM. For who deletes | `settle_removal` and `configure` | `decision_revisions` and `hook_revision` are both damaged, the receiver answers | The deletion says: switch the notice off. The switch says: look at the deletion or restore a backup. Neither goes on. In the sixth reading this pair was deleted at the first approval | `test_the_two_refusals_do_not_send_the_person_in_a_circle` (2 pages) |

**Why W37 is on the list.** One unreadable page is enough, and the shown step, confirming again, does not lead on while passes are told. It does lead on in the first pause: the same case then deletes at once. I judged W31 the same way when the other step depended on the receiver. If the coordinator reads the rule more strictly, W37 is the one that would hold the signature. The assistant refuses such an approval in a healthy project too, because its card is bound to the whole ledger.

W44 needs a receiver that is gone as well (as W31), W45 needs two damaged pages.

## 6. The sentence and the list

Dialog, card, stored result and deletion record agree for a known number, an unknown number, 6, 7 and 200 (the author's `test_all_names_survive_approval`, both routes, and my three counts). What the person reads after the deletion does not hold the list: W42.

The sweep of the sixth reading on this code, one project for each case, 104 tables:

| Sweep | Cases | Result |
|---|---:|---|
| One table, receiver off and on, page and assistant | 416 | all deleted; 414 at the first approval, `decision_revisions` with the receiver on only after the switch-off (2) |
| All 91 pairs of 14 tables, the same four ways | 364 | 362 deleted, 344 at the first approval, 18 after the switch-off; 2 not (W45, page and assistant) |
| Damaged between the dialog and the approval | 416 | all deleted; `decision_revisions` with the receiver on only after the switch-off (2), the others at the first or second approval |
| Damaged after the check of the approval, page | 208 | all deleted; `decision_revisions` with the receiver on only after the switch-off (1) |
| One table and the receiver answers 503, page | 104 | all deleted, 91 after the switch-off; one of these only by a bare request (W44) |

1,508 cases, no 500, and no correction that was neither sent nor named in the last dialog and in the record.

## 7. Time

Measured, one ledger of 200,003 decisions (1.0 GB), load 34 to 37, with three other processes of mine: dialog 60 s, approval 116 s with two scans of 58 s. That is about four times the author's numbers. My copied decisions have no photo in their inspection, which makes each stop dearer, so I do not set my seconds against the author's. What waits does not depend on it:

| Request during the approval | Waited |
|---|---|
| The other project, the list of projects, the photos of an inspection of the same project | 0.1 s or less |
| The lock of the same project, which a line answer and each save need | 115.6 s, the whole approval |
| The list of inspections, a second dialog and a second deletion of the same project | 115.6 s, then W41 |

- Opening the dialog holds the same lock: 59 s here. So a look at the dialog, without deleting, stops the line answers and saves of that project for one scan. This is older than the round. The author's line request was answered in 0.24 s, but the report does not say to which project it went. I measured the lock, not a real line request.
- A second deletion did no harm: one record, one deletion.
- A closed tab, by reading: the route runs in a worker thread to its end, and the folder is renamed in one step, so nothing is left half done. The result is then shown nowhere.
- The second scan, by reading: it repeats the first over the whole ledger. The lock is held between them, and only the settlement writes decisions there. When the settlement wrote no decision, the first numbers still hold. A scan of the changed decisions, or a check that the ledger is unchanged, would do. The assistant's route scans five times by reading (before the approval, the check of the route, before and after the settlement, the last check).

## Runs of the seventh reading

Development server (`mvr`).

| File | Passed | Failed | Expected failures | Skipped |
|---|---:|---:|---:|---:|
| `test_crosscheck_notices_2026_12_30.py` | 117 | 0 | 0 | 0 |
| `test_crosscheck_notices_sixth_2026_12_31.py` | 33 | 0 | 10 | 0 |
| `test_removal_correction_set.py` | 20 | 0 | 0 | 0 |
| `test_removal_notices.py` | 58 | 0 | 0 | 0 |
| `test_notices_third_2026_12_30.py` | 27 | 0 | 0 | 0 |
| `test_assistant_project_removal.py` | 16 | 0 | 0 | 0 |
| Together | 271 | 0 | 10 | 0 |

- Web: `src/assistant/crosscheckRemoval.test.ts` 4 passed, 0 failed, 3 expected failures, 0 skipped. `tsc --noEmit`, and ESLint and Prettier on this file, pass.
- Rollbacks: the cases named in section 1 failed. The other cases that failed there are new ones of this reading that ask for something the taken-out part made.
- Two earlier runs of my new cases had 2 failed each, both in W37's case: a mistake of mine (the re-checks of the other photos left first), corrected before the final run.
- The probe files with the sweep, the timing and the rollbacks are not kept.

## Not checked in the seventh reading

`test_one_verdict_at_every_exit`, the whole backend suite, the hosted lane, the browser cases, a real line request during a deletion, a closed browser tab, a cold disk, a real disk fault, pairs of tables outside the 14, leaf pages of other tables than `decisions`, and W37 to W39 through the assistant.

## Eighth round

Started from 7e05f96fe0. Only the strict marks changed in the two reader files.

- W37–38. If the receipt join fails, `_individual_receipts` looks up each decision separately and `_check_receipts` applies the same test as for a healthy join. A readable pass that stands drops out. A pass that cannot be checked goes in `unverifiedDecisionIds`, with its own explanation. Only known corrections go in `correctionIds`. The approval digest binds both membership and group, as well as the decision and revision. The page and assistant say how many were added and ask the operator to pause inspection and open the dialog again. The page compares its own list even if the server's bounded cache of recent names has expired. That cache gives the reason only and cannot authorize a deletion.
- W39–40. After a fallback disconnect, `webhook_state` counts only operating alerts that can go to the next address. The restore refusal in `configure` says it could not record the end of the held deliveries and names the removal and backup options.
- W41. A request scoped to a project whose folder disappeared during its wait now gets the ordinary project 404. A line request checks after taking the lock, before opening a ledger. An unreadable file in a project that still exists keeps its storage error.
- W42–43. The page and assistant retain the two lists, including the last number, with copy and text download and the location of `deleted-projects.jsonl`. While deletion runs the row says 삭제 중… and its menu is disabled. A lost reply keeps the preview marked as such and reports whether the refreshed list still includes the project.
- W44. An unreadable failed-alert archive yields a null failure count. The administrator can disconnect with the settings revision and the digest of all pending deliveries. A changed queue still refuses. A new address cannot be saved from this partial reading.
- W45. When both the decision revision and the settings revision cannot be read, a failed send can be waived only for the exact names and revisions covered by the approved unknown. A failure of the decision revision alone still names the working disconnect.
- A parameterless DELETE has no previously shown set to echo by design. The answer and record still give the lists. A person approving a preview echoes its digest. The assistant carries its own review. No new customer-life comparison key was found for these removal-only lists. The existing webhook count can be unknown on damage.

### W46. Requests to the same project

Development server, one run each with `opened_release`, a synthetic 898,134,016-byte ledger of 200,003 decisions, actual line and retention PUT requests through the team test client, test model, warm filesystem. Both requests start as the work scan begins. Approval uses a fresh preview after the concurrent writes. Seconds include the whole HTTP request.

| Reading | Load (1 min) | Dialog | Line | Save | Approval | Line | Save |
|---|---|---:|---:|---:|---:|---:|---:|
| Before | 22.4–31.3 | 5.194 | 5.369 (200) | 5.212 (200) | 11.983 | 12.004 (missing file exception) | 11.969 (503) |
| After | 25.0–27.5 | 8.019 | 0.264 (200) | 0.138 (200) | 6.561 | 6.535 (404) | 6.534 (404) |

The work scans took 5.157 s for preview and 5.795 + 6.095 s for approval before, 7.985 s and 6.424 s after. Opening took longer but released the project. The row indicates that the count is being read. The page and assistant now read in batches of 256 without a long preview transaction. Approval alone holds the project lock, reads the correction set again and reserves the ledger through the rename. Within that lock `counting_work` reuses known work counts while the SQLite data version, ledger file and inspection stamps agree. A commit or uncertain reading can require a recount. These timings cover the page with no outstanding send. They do not bound cold storage, a long receipt scan or transport, assistant fingerprinting or a project with settlement writes.

### Writers of the decisions

Static inventory of direct SQL and the paths that call `decision_records.save`. The SQLite reservation serializes writers while held. A writer that takes only SQLite does not wait for the project lock.

| Writer | Protection at the write |
|---|---|
| `inspection.review_write`, `_commit_review`, `_commit_state`, `pass_recall.send_back` → `run_record` and `carried.first_record` | Project lock and the inspection/ledger write transaction. First record may remove the previous row. |
| `inspection._watched_rows`, `record_stopped`, `skipped_frame` | Inspection writer tracking and the inspection/ledger transaction, with the project lock for commits. Catch-up rows use the transaction without an extra project lock. Active inspection protects against deletion. |
| `carried._save`, `_records`, `_place`, `_reread`, `_compare_photos`, `settle_from_ledger` | Comparison and deletion take the project lock. Background comparison also uses the line writer gate. Run reservation or immediate ledger transaction. |
| `record_recovery.set_aside` | Startup comparison under the line writer gate and project lock, then immediate ledger transaction. |
| `inspection_counts._upgrade` → `withdraw_prediction`, `preview_repair._project_record` | Upgrade serialization and `reserve_run` on the attached ledger. No independent project lock in these helpers. |
| `line_inference._record_line`, `current_answer` and line reviews | Project lock and immediate ledger transaction. Recording also holds the drift gate. |
| `line_answers._write`, `_still_no_pass`, `keep_refusal`, `_unanswered`, `_findings`, `_recovered` | Project lock and immediate ledger transaction for changes to decisions. |
| `line_answers.keep_reject`, `line_inference._record_unread` | Immediate ledger transaction without a project lock here. The former can supplement a late line result. The latter records a non-pass. Neither reconstructs an inspection decision. |
| `field_reviews._keep_agreements`, `_mark_held`, `field_evidence._announce` | Caller’s ledger transaction during a save or recount. Review transactions and background recount take the project lock. |
| `decision_records.attach_preview` | Only the private migration copy changes. |

The inventory and overlapping save do not prove every interleaving. No product writer was found that can replace the inspection decision between its approval and its own settlement. The approval still checks the final set.

### Eighth-round checks

Backend and generated types e8fc43ba5b, web 944522ca54. Development server (`mvr`) only.

Before the repairs, removing the marks on 7e05f96fe0 gave 33 passes and 10 failures in `test_crosscheck_notices_sixth_2026_12_31.py` (a separate temporary measurement also passed in that invocation). The failed cases follow. All ten passed after the repairs.

- `test_a_project_that_goes_on_inspecting_can_be_deleted[True]` and `test_a_pass_that_stands_is_not_named_as_a_correction[True]`.
- `test_nothing_waits_for_a_receiver_that_was_switched_off[hook_actor]`, `test_nothing_waits_for_a_receiver_that_was_switched_off[alert_first_failure]` and `test_nothing_waits_for_a_receiver_that_was_switched_off[input_stopped]`.
- `test_a_restore_that_waits_is_not_called_unreadable[hook_actor]` and `test_a_restore_that_waits_is_not_called_unreadable[input_stopped]`.
- `test_a_save_during_a_deletion_learns_of_the_deletion`, `test_the_settings_page_can_switch_off_a_receiver_that_is_gone[failed_alerts]` and `test_the_two_refusals_do_not_send_the_person_in_a_circle[tables1]`.

`crosscheckRemoval.test.ts` gave 4 passes and 3 failures before, 7 passes after. The failures were “W42: 삭제한 뒤에도 직접 알릴 판정 번호를 모두 볼 수 있다 (화면)”, “W42: 삭제한 뒤에도 직접 알릴 판정 번호를 모두 볼 수 있다 (도우미)” and “W43: 승인한 프로젝트를 삭제하는 동안 그 사실을 화면에 표시한다”.

| Final backend files | Passed |
|---|---:|
| test_crosscheck_notices_2026_12_30.py | 117 |
| test_crosscheck_notices_sixth_2026_12_31.py | 43 |
| test_removal_correction_set.py | 20 |
| test_removal_notices.py | 58 |
| test_notices_third_2026_12_30.py | 27 |
| test_assistant_project_removal.py | 16 |
| test_removal_pairs.py | 8 |

289 passed, 0 failed, 0 expected failures, 0 skipped. The four files naming `settle_removal` or `CorrectionLoss` are already in this list. The pair sweep covered 91 pairs of 14 tables four times. Both routes removed 91/91 with the receiver off, and 91/91 with it on, 81 directly and 10 after switching it off on each route. No 500 or loop. The file also tests a separate list of unreadable decisions on both routes, a changed pending queue and a real concurrent decision during preview.

Web units gave 232 passed, 0 failed, 0 expected failures, 0 skipped. `CorrectionList.test.tsx` 2, `crosscheckRemoval.test.ts` 7, `RunTimeline.test.ts` 162, `adapter.test.ts` 58, `contract.test-d.ts` 3. TypeScript, ESLint, Prettier and checks for both API generators and assistant coverage passed.

Temporary Chromium checks on the team test server used simulated 200-ID replies and a null failure count. The first run had 3 passes and 3 failures. “오늘 화면 arrives 1366” and “오늘 화면 arrives 1920” used a five-ID preview in place of a full reply. “admin arrives 1920” timed out. The second run had 7 passes and 1 failure, “admin arrives 1920”. The probe clicked the wide panel toggle before reading its state. With the journey's toggle check and the proper full reply, 8 passed, 0 failed, 0 expected failures, 0 skipped. I inspected the deletion row, received and lost replies, assistant receipt, webhook settings and disconnect confirmation at 1366×768 and 1920×1080. Long IDs wrap in the dock. The clipboard and downloaded file included number 200. The browser did not send a webhook.

The final checks used only the development server. The temporary timing probe passed once before and once after. The earlier exploratory approval probe started the concurrent requests on the refresh and was discarded. All test clients, browsers and test servers ended. No listener or test process remained when checked. No whole backend suite, long every-exit file, hosted run, real disk failure or production receiver. Run the hosted assistant set on the joined head because the removal answer changed.

# Eighth reading: W37 to W46 after the repair

Read at the local stack 5779dd9366 with the author's commits e8fc43ba5b, 944522ca54 and 649cbdf513. Strict marks in `backend/tests/test_crosscheck_notices_sixth_2026_12_31.py`, parts 9 to 11, and in `web/src/assistant/crosscheckRemoval.test.ts`.

**Not signed.** W47 holds the signature: with one unreadable index page a deletion is approved, and recorded, without the number of a told pass that the server could not verify and still knows. The seventh round named it. W48 also weakens a correction that is known.

## 1. Closed or not

| No. | State | The case that failed before and passes now |
|---|---|---|
| W37 | closed | `test_a_project_that_goes_on_inspecting_can_be_deleted[True]` |
| W38 | closed for passes on readable pages; its repair brings W47 and W48 | `test_a_pass_that_stands_is_not_named_as_a_correction[True]` |
| W39 | closed | `test_nothing_waits_for_a_receiver_that_was_switched_off` (3) |
| W40 | closed | `test_a_restore_that_waits_is_not_called_unreadable` (2) |
| W41 | closed; W49 is its other side | `test_a_save_during_a_deletion_learns_of_the_deletion` |
| W42 | closed | two cases of `crosscheckRemoval.test.ts` |
| W43 | closed for the window that approved | one case of `crosscheckRemoval.test.ts` |
| W44 | closed for the switch; W50 and W51 are left | `test_the_settings_page_can_switch_off_a_receiver_that_is_gone[failed_alerts]` |
| W45 | closed | `test_the_two_refusals_do_not_send_the_person_in_a_circle[tables1]` |
| W46 | closed; W53 is new with it | `test_a_decision_during_the_preview` (3) |

The first nine carried strict marks at cad79bf6f6 and failed there. They pass without the marks now. The case of W46 fails with e8fc43ba5b taken out of the server copy and passes with it. In the same comparison the cases of W47, W48, W49, W53 and W54 passed: these five came with this round. W51 was hidden by the 503 of W44.

## 2. The preview without the lock

Each event was put between the reading of the rows and the counting of the work.

| During the preview | Receiver off | Receiver on |
|---|---|---|
| a person rejects a told pass | page 409, assistant 412, both "1건 추가", pause and open again; the next approval goes through | approval goes through and the reject is sent |
| the same, and then passes it again | goes through, nothing is owed | goes through, nothing is owed |
| a pass is told | not possible | goes through, the pass stands |
| a new inspection ends | shown count already holds it, goes through | the same |
| a re-check is decided | page goes through, assistant 412 | page goes through |
| another administrator deletes | 200 with zeros for a project that is gone (W53), then 404 | the same |

No deletion lost a correction that was not named. The page still does not say that a verdict which owes no correction was given meanwhile; it never named the number of decisions, before this round either. The assistant refuses then, without a number, because no correction was added. For a decision that is revised and not added both sentences only say that something changed.

## 3. Who waits behind the approval

Fourteen requests waited and got 404 `not_found`, "프로젝트를 찾을 수 없습니다.": a verdict, retention, name, review settings, an upload, an import, a line photo with and without a request key, the report of a pass that was not delivered, a second deletion, a second preview, the holds, the project. The archive of an inspection got 404 with its own sentence. No folder of the project came back. Requests that need only the ledger (the switch of the notice, its settings, a new line key, the decisions) were answered at once.

The line's client gets HTTP 404 and no verdict. The SDK makes of it `재검` with the reason `http_404` and the refusal `not_found` and does not send again. No part can be passed on it. The author's 6.5 s are for 200,003 decisions in a ledger of 898 MB without photos and without a pending send. I did not measure again.

## 4. The new 404

| The folder | A waiting save | The next request |
|---|---|---|
| deleted | 404 | 404 |
| renamed by hand | 404 | 404, as before this round |
| its share answers with an error | 503 | not changed |
| the folder of all projects is away | 404 (W49) | 500 for the project, 503 for the list |

`removed()` asks only for the project's folder. It does not ask whether the folder above it is there, or whether `deleted-projects.jsonl` names the project.

## 5. Decisions that cannot be read

The title says what they are, the approval is bound to the names and to the group, and both receipts and the record keep them. If such a decision can be read again before the approval, the approval is refused once (409) whether it is a pass that stands or a correction, with the receiver on and off. The next dialog says 0, or names it as a correction, and that approval goes through. With the receiver on the reject is sent. The same holds in the other direction, when a page breaks after the dialog. The two exceptions are W47 and W48.

## 6. The pages, by reading

Both lists are complete on the receipt, with copy and a text file, until the window is closed; the sentence names `deleted-projects.jsonl`. Without a secure connection the copy fails and the sentence leads to the file. While the deletion runs the row says 삭제 중… and every row menu is off in that window; another window shows nothing and gets 404. After a lost answer the list is read again (W52). With an unknown number of failed alerts the switch-off is offered with a true sentence. The shared dialog is used, no new style is written into an element, and the Korean is formal.

## 7. The pairs

The author's sweep asserts for each of the 91 pairs, in all four ways, that the project is gone, that a first refusal names the switch and the switch answers 200, and that the correction was sent or its number stands in the dialog and in the record. It only prints how many pairs needed the switch (0, 0, 10, 10), not which, and it accepts the number in either group. So a known correction in the wrong group stays green (W48). It damages root pages of tables and no index page (W47).

## 8. `failedCount` null

The route is `GET /api/v2/projects/{p}/decision-webhook`. The page takes null. The assistant does not (W51). `customer_api.py` compares the field like any other: it is no added field, so it needs no rule in `ADDED`, and it is null only in a damaged ledger, which the life does not have. The life does not ask for `removal-holds` and does not read `unverifiedDecisionIds`. `docs/rebuild/api-v2.md` does not name either change.

## 9. The changed tests

The marks in my file came off without another change. `test_removal_correction_set.py` is stronger. In `test_removal_notices.py` one place is weaker: `fields()` still compares only `correctionIds`, which is now empty there, so the case no longer compares the list of numbers between dialog, receipt and record, only the sentence.

## 10. Findings

**W47, HIGH, holds the signature (a removal that covers something the person was not shown).** `decision_records._individual_receipts`. A told pass whose record was damaged once and written again is named in the dialog as not verified. If the page of `sqlite_autoindex_damaged_decisions_1` cannot be read, the lookup answers "not damaged", the rebuilt pass counts as one that stands, and its number is in neither list. The dialog says only that the number of corrections is unknown. The approval goes through, and the receipt and the record name nothing. An unreadable lookup must put the decision into the group that could not be verified. Case: `test_a_told_pass_that_cannot_be_verified_keeps_its_number[True-off]`, `[True-on]`.

**W48, HIGH, a correction that is weakened.** `_removal_losses`, `confirmed = pending.keys() - uncertain`. The receiver has a pass, a person rejected the photo, the record was damaged once and is whole again. Every list says 불합격. The dialog says that the record cannot be read and that it could not be checked whether a wrong pass is left, and the sentence "변경된 판정을 수신처에 직접 알려 주십시오." is gone. After the deletion nobody can compare any more. The current verdict is known, so the number belongs to the corrections. With the receiver on the reject is sent. I count this under the first stop as well. If a number under a wrong title is enough for you, it is MEDIUM. Case: `test_a_reject_that_can_be_read_is_handed_over_as_a_correction[True]`.

**W49, MEDIUM.** `errors.removed` and `line_inference._infer`. The folder of all projects is not mounted for a moment while a save or a line photo waits. The answer is 404, the project is not found, and nothing was deleted. The SDK repeats a 503 and not a 404. Case: `test_only_a_deleted_project_is_not_found[share away]`.

**W50, MEDIUM.** `WebhookPanel.tsx`. With an unreadable table of failed alerts no address can be saved, and the sentence names no step. Before this round the settings showed the sentence of the server, which names the backup. The operations status still answers with it, so this is no state without a way out. Case: `W50` in `crosscheckRemoval.test.ts`.

**W51, MEDIUM.** `backend/assistant/runtime.py`, `configure`. The same damage: the assistant refuses the switch-off with "통보 설정이나 전송 대기 내역이 바뀌었습니다". Nothing changed, and the same request ends the same way each time. The settings page can switch off. Case: `test_the_assistant_says_why_it_does_not_switch_off[True]`.

**W52, MINOR.** `StartScreen.tsx`. After a lost answer the list is read once. While the deletion still runs it says "다시 읽은 목록에 프로젝트가 있습니다." and the list is not read again, so a deletion that succeeds a moment later looks refused. Case: `W52` in `crosscheckRemoval.test.ts`.

**W53, MINOR.** `lifecycle.removal_holds`. One correction is owed. A second administrator opens the dialog, and the first one deletes the project while it is read. The second dialog says 0 corrections for a project that is gone. Its approval gets 404, so nothing is lost. Case: `test_a_preview_that_outlives_its_project_counts_nothing`.

**W54, MEDIUM (from R829).** `errors.removed`, called for the deletion itself. The folder is put aside and a later step of the same request fails with an `OSError` or an SQLite error. The answer was a 500 and is now 404 "프로젝트를 찾을 수 없습니다." The page treats only a 5xx or a lost answer as an unknown result and then keeps the numbers of the dialog on screen. After the 404 it shows one short notice, so the person loses the list of a deletion that took place. The usual write errors of `write_record` are caught there, so this needs a rarer fault. The new 404 should not apply to the request that deletes. Case: `test_a_deletion_that_failed_behind_the_rename_is_not_unknown`.

## 11. A stop behind the rename (R829)

`test_a_server_that_stops_behind_the_rename_starts_without_the_project` stops the server between the rename and the record. After the next start and the one after it the project answers 404 and is not in the list, a line photo gets 404 and no verdict, and the same request number gets 410 `request_item_deleted`. The red case of `test_late_requests_2026_12_30.py` fails only because the exception now becomes the 404 of W54. No start writes such a deletion down: the set-aside folder stays, and `deleted-projects.jsonl` has no line for it, although the page names that file. By reading, this is older than this round.

## Runs of the eighth reading

Development server, load 25 to 38.

| File | Passed | Failed | Expected failures | Skipped |
|---|---:|---:|---:|---:|
| test_crosscheck_notices_2026_12_30.py | 117 | 0 | 0 | 0 |
| test_crosscheck_notices_sixth_2026_12_31.py | 53 | 0 | 7 | 0 |
| test_removal_correction_set.py | 20 | 0 | 0 | 0 |
| test_removal_notices.py | 58 | 0 | 0 | 0 |
| test_removal_pairs.py | 8 | 0 | 0 | 0 |
| test_notices_third_2026_12_30.py | 27 | 0 | 0 | 0 |
| test_assistant_project_removal.py | 16 | 0 | 0 | 0 |
| together | 299 | 0 | 7 | 0 |

The sixth file ran in parts: 43 old cases, 15 new ones, and the two of R829 afterwards. In an earlier run of it four cases of W47 failed by a mistake in my own setup, which is corrected. After that a control assertion of W47 was reworded and its four cases ran again.

Added for R829: `test_late_requests_2026_12_30.py`, 22 passed, 1 failed (`test_a_project_whose_deletion_was_cut_off_stays_deleted`), 0 expected failures, 0 skipped.

Web unit `crosscheckRemoval.test.ts`: 7 passed, 0 failed, 2 expected failures, 0 skipped. TypeScript, ESLint and Prettier passed.

## Not checked in the eighth reading

`test_one_verdict_at_every_exit`, the whole backend suite, the hosted lane, browser cases, the times of the author, a real unmounted share, index pages of other tables, W47 and W48 through the assistant, and how long a share that does not answer holds the error handler.
