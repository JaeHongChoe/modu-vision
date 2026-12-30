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
