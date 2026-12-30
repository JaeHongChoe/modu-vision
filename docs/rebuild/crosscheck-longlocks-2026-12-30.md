# Cross-check of the long waits · 2026-12-30

**Not signed as a whole.** Commit H can end a live watch (LL7), and R741 describes a photo that stays in the pass folder with no limit on how long (LL1, LL2). Both are being repaired. B, C, D, E, R722, R729 and RV2-2 are signed. F, G and R727 are signed with the minor findings LL3 to LL5.

Reader's base: `bae7f5aef5`. No product file was changed. Cases: `backend/tests/test_crosscheck_longlocks_2026_12_30.py`; open findings are strict expected failures. Paths without a folder are in `backend/api/v2`. All measurements: development server, synthetic inputs.

| No. | Severity | For whom | What happens | Place | From these commits |
|---|---|---|---|---|---|
| LL7 | major | the operator of a live watch, also in the shipped release | The clocks of H keep one start per stage. If two retry pauses of one watch overlap, the second end raises `KeyError: 'retry'`; the inspection goes to `failed` and judges nothing until a person starts it again. It needs two busy files within the 10 s pause and a page opened in between. No false pass. | `watch_timing.py` `Times.end`; `inspection.py` `launch_later`, `_commit_state` | yes (H) |
| LL1 | major | whoever takes parts from the pass folder | The file of a withdrawn or rejected pass stays in 합격 while the ledger is locked, without a limit, and up to about 60 s after the lock ends. | `live_copies.py:171`, `:3788`, `:5656` | no, older |
| LL2 | major | the same person | One withdrawn file also waits for a lock on its own inspection, which the move does not need. Two files leave without it. | `live_copies.py:3489`, `:3525` | no, older |
| LL9 | medium | the person who withdraws a pass | Nothing on the photo, the inspection or the record says that the receiver still holds 합격. The three are the same before and after the delivery of the correction. | `decision_records.py:3205` (no field reports it) | no, older |
| LL3 | minor | a second reviewer in the queue | A leader near the end of its own 30 s refuses fresh requests that came after it. They get 503 and nothing is stored. | `inspection.py:3976` | yes (G) |
| LL5 | minor | the administrator who approves an update | Held candidates (R727) are named in the text output but are missing on the page. | `upgrade_comparisons.py:33`, `UpgradeComparisonCard.tsx:91` | yes (R727) |
| LL6 | observation | other writers under heavy load | The 5 ms retry gets turns ahead of writers that wait as SQLite does. See section 3. Real reach was not shown. | `record_wait.py:42` | made wider by C, G |
| LL4 | nit | the reader of the review pace | A pace row without its decision gives `[true, []]`; it was skipped before. No real way to such a row was found. | `review_pace.py:83` | yes (F) |
| LL8 | nit | the administrator reading the timings | The field says "since this service started", but a watch that ended and goes on starts at zero. | `watch_timing.py` `Watches.start` | yes (H) |

## The release question

**1. When a wait runs out, no answer says 0, none, empty or 합격.** Shown by cases for the first four rows of this list and for the update; the others were read.

| Caller | Answer when the wait ends |
|---|---|
| `drift_watch.py:570` `ledger_state`, `:1625` `note_recalls_left`, `:625` `number` | the busy error is raised, also when the wall clock jumps by a day |
| `drift_gate.py:55` `_write`, `:110` `number` | raised |
| `live_copies.py:619` `_digests` | busy is raised, the file does not enter 합격 |
| `inspection.py:4006`, `:4034` | 503 `decision_store_busy`, nothing stored |
| `upgrade_comparison.py:409` `RecordsBusy` | exit 5, no report and no hint to approve |
| `drift_watch.py:287` `unwatched` | "failed", so the photo is held |
| `operations_status.py:546` `watch_sources` | page: 503 `record_file_in_use`; alerts: marked unavailable |
| `errors.py:41` | 503 `record_file_in_use`, Retry-After 5 |

**2. R741: yes, the copy can stay in 합격 while the verdict is 재검 or 불합격** (LL1, LL2), in the shipped and in the opened release. The end of the lock and then the next round end it. Everything else follows the stored verdict (8 cases: shipped and opened, live and later copy):

- Day numbers, list and inspection count no pass. The export and the printed report give 재검 or 불합격 as the current verdict. 합격 appears only in the columns 당시 판정 and 자동 판정, which are the earlier answers.
- A new copy goes to the folder of the stored verdict. The operation page counts the waiting file (`inPassFolder`).
- **Notice.** No notice says 합격 after the withdrawal. The correction needs the same ledger lock: one try waits 30.0 s and sends nothing, and the loop tries again for as long as the lock lasts. After a 12 s lock the 재검 left 0.35 s after its end (2 of 2). If the lock is there first, the withdrawal itself is refused with 503 and nothing is stored.
- **Is a lasting lock said on the operation page? Yes.** With readers locked out as well, the page answered `record_file_in_use` after 5.0 s. With only writers locked out, it named 판정 통보 기록 with the cause "다른 작업이 기록 파일을 사용하고 있습니다" after 45.2 s.
- **Does the person who withdrew see that the correction is not delivered? No** (LL9). Only the count in the settings of the notice address shows a waiting notice.

**3. E: no file enters 합격 while its digest cannot be read** (4 cases), and publication waited 0 s (4 cases).

## The other questions

**1. Lock order: kept.** The guard of the lock-order test does not itself reach the copy move of E, the numbering of an older ledger (D) or the queue of RV2-2. My case puts the guard on these three and finds no violation. H holds no file of its own. Places where two files are held together:

| Place | Files | Wait inside |
|---|---|---|
| RV2-2, `carried.py:2151` | inspection and ledger, both reserved | at most 100 ms for the commit |
| D, `drift_watch.py:738`, only after two attempts | ledger reserved, inspections read | 0 |
| E, `live_copies.py:3410` | none; the wait of at most 5 s is before the ledger | not applicable |

**2. G.** Two persons on one photo at the same time: one 200, one 409, one entry under the right person. At the end of the 30 s the person gets 503 and nothing is stored. A claim that could not be ended stays with its owner and ends by itself after 30 minutes.

**3. Waits.** Every wait of these commits ends, also when the wall clock jumps; they use the monotonic clock. On fairness: six writers held a file for 20 ms each with 0.3 s pauses. An ordinary writer with a limit of 5 s was refused 9 of 15 times beside the 5 ms retry (load 24.4) and 0 of 15 times without it (load 22.4). A shorter repeat gave 1 of 8 and 0 of 8 (load 17.9 and 16.7), so the effect grows with the load and its size is not certain. A refused writer reports busy; nothing is lost.

**4. R722, R727.** A candidate is counted as held only when both versions offer it for the same reason. A real lost pass and a new candidate stay findings. When the comparison meets a busy file, the real `deploy/upgrade` returned 5 and the old version was serving afterwards, in all three steps (check, capture, compare).

**5. H.** Only administrators, or an installation without accounts, get the timings. The log line has the inspection's ID and numbers, no path or name. It is about 450 characters, at most once a minute for each watch that is behind: about 0.65 MB a day. The product writes no log file of its own; the service log follows the rotation of the system journal (`docs/deploy.md:417`). The missing rotation in the author's report concerns only the acceptance tool `day_run.py`. How the disk guard reacts to a growing journal was not tested.

**6. Second start of a watch (asked later): safe by itself.** A set in the process and a lock on `.worker.lock` allow one worker per watch. Four pages kept asking while three stores failed: four photos, one prediction at a time, one record per photo, in order. This was run without the clocks, because of LL7.

## The author's tests with their repair taken out

One commit at a time, product files only, in this checkout, put back afterwards. For every repair at least one case fails without it. These still pass and therefore do not guard the repair:

- E: `test_watch_enters_the_gap_between_commits` (3 cases; they guard C)
- F: `test_dirty_pace_keeps_damaged_records`
- G: `test_open_or_reserve_between_commits[preview]` and `[attach]`
- R729: `…older_unit[MODU_SERVICE_WRITE_RESTRICTION=unrestricted]` (the case where nothing may be said)

`test_watch_timing.py` cannot be imported without H, so it was not judged. R741 changed only tests. The hooks seen in these tests are patches inside the tests; none was found that a running server can reach.

**`test_crosscheck_locks_merge_2026_12_29.py`:** 3 passed, and 3 passed with `--shipped-release`. Lines 44 and 62 open the switch only to prepare older data and close it before the assertions, so they do not hide a fault of the closed state. They open only one of the two switches, and `--shipped-release` does not reach them; `opened_release` would do both.

## Runs

All on the development server, at most 4 processes in one run.

| Run | Result |
|---|---|
| my cases, `test_crosscheck_longlocks_2026_12_30.py` | 39 passed, 9 expected failures (LL1 twice, LL2, LL3, LL4, LL5, LL7, LL8, LL9) |
| `test_lock_order_2026_12_29.py`, `test_opened_server.py`, `test_service_text_encoding.py`, `test_release_gate.py` | 90 passed, 1 expected failure (`test_commit_does_not_wait_for_its_reader[other_name]`, known before) |
| `test_crosscheck_locks_merge_2026_12_29.py`, plain and with `--shipped-release` | 3 passed each |
| the author's `test_copy_waiting_receipt.py` | 4 passed |

**Not run:** the whole backend suite, the web tests, a browser, the 12-hour run, native Windows, the hosted lane. The two busy errors of LL7 and the three of the second start were injected; the locks of the other cases are real.

---

# Second reading: the repair of LL1 to LL9

**Not signed.** LL1 to LL8 are closed. LL9 is closed for a pass that a person withdraws and for one rejected through the same photo elsewhere. LL11 and LL12 hold the signature: in both, a receiver can still hold 합격 for a photo that is 재검, and nobody is told.

Read at `e7c3a3c1d1`, which holds the hand-in `4e3d2afbb1`. No product file was changed. New cases: `backend/tests/test_crosscheck_longlocks_second_2026_12_30.py`; open findings are strict expected failures.

LL11 and LL12 are major by the rule given for this round (a missing warning is not accepted, and nobody else is told). By effect alone I would call them medium, because the correction itself is still sent and tried again.

| No. | Severity | For whom | What happens | Place |
|---|---|---|---|---|
| LL12 | major | the person responsible after an update from a version before 2026-12-23 | Such a ledger has no list of what was told. Only records that are 합격 now are written into it, so a pass withdrawn before the update gets no warning although its correction waits in the queue. The operation page has no word of it. | `notice_follow.py` `_create`; `decision_records.py` `_correction_receipts` |
| LL11 | major | the person responsible after a restore | The backup says 재검, confirmed. The restore marks it as not sure, because 합격 may have been told since, and tells it again. Until the receiver confirms, there is no warning, also after 20 refused attempts. It is the same whether the backup has the new table or not. | `restore_notices.py` `_tell_again`; `_correction_receipts` asks `notice_pass_due`, where the confirmed record is gone |
| LL10 | medium | the person who relies on the photo page | Raising the second check to 100 % ends a told pass without rewriting its record. Photo, inspection and operation page give no `correctionWarning`, and the first fill leaves it out. The operation page does name the photo in `passesChanged`, so it is not hidden. | `decision_records.py` `save`, `_correction_receipts` |
| LL14 | minor | whoever opens the first page after the update | Two first openings at once: one is refused immediately with "database is locked", without its wait (every pair tried). Without `e765f6a41b` both succeed. The table is complete, and the next opening works. | `_correction_receipts`: it reads the table list first and then has to write |
| LL13 | minor | the person whose withdrawal was refused | If the commit fails after the rename, the record says 합격 and the file lies in 재검. Three full rounds show nothing; after a restart the operation page names it. The next word on the photo repairs it. | `live_copies.py` `_before_commit` |

## 1. LL1 to LL9

The marked cases of my first file are the proof. They failed at `d04445850c`, before the repair, and pass now. That is a rollback of the whole group, not of single commits.

| No. | State | Proof |
|---|---|---|
| LL1, LL2 | closed | three marked cases, now passing |
| LL3, LL4, LL5, LL7, LL8 | closed | one marked case each, now passing |
| LL6 | closed as an observation | It had no failing case. The author's case only fails without the repair because it replaces a function that did not exist before. My measurements are in section 2. |
| LL9 | closed for the two causes above, open for LL10, LL11 and LL12 | my marked case passes. Without `e765f6a41b`, four of the author's update cases fail |

**The author's changes to my first file.** Beside the marks there are three, and all are right:

- The export and report case puts a real obstacle into the target folders and removes it at the end. Without it the file would leave at once and the case would test nothing. Its assertions are the same.
- The receiver case now expects the withdrawn file in 재검. That is what the repair of LL2 promises.
- One import for the obstacle.

## 2. What is new in the changed places

**LL1 and LL2, a stop between rename and commit**

- *Record 합격, file out:* the file is not put back by itself. After a restart it is shown to a person, before that it is not (LL13). A withdrawal, a reject or a new confirmation puts file and record together again (6 cases).
- *Record withdrawn, file in the pass folder:* this happens when the folder does not answer within 250 ms. The answer carries the warning, and the file leaves later. A rename that lands late never left a withdrawn photo in the pass folder (3 cases).
- *The short round* placed no file whose digest could not be read. Twelve rounds during one slow rename gave one rename in all.

**LL9, the first fill**

| State | Warning |
|---|---|
| withdrawn, or rejected through the same photo elsewhere; correction not sent or refused | yes |
| current record missing or unreadable (author's case) | yes |
| correction confirmed, pass only queued, pass still valid (author's cases) | no, right |
| ended by the second check | **no, LL10** |
| told as not sure after a restore | **no, LL11** |
| ledger without the list of what was told | **no, LL12** |

- Cut off in the middle (process killed before the release): the table is not there, and the next opening fills it whole. A second opening adds and removes nothing.
- Two processes at once: LL14. It also happens inside one service, between the delivery loop and a page. It made the author's `test_upgrade_recovers_the_receivers_outstanding_correction` fail twice here, once as `[only queued]` and once as `[still passed]`.
- Time: 0.150 s and 0.184 s for 1,000 warnings among 100,000 told passes and 1,000,000 decisions (load 25.2 and 23.2). The server was not quiet. This agrees with the author's 0.173 s.

**LL9, when the warning ends.** Only a confirmed correction of the present state or a newer pass ends it. A failed attempt, a start, a restore of that state, a change to 불합격, a second withdrawal and the answer to an older correction all leave it. By reading only: after a change of the receiver's address, the confirmation of the new receiver ends it as well.

**LL6.** Reads keep their 5 ms. Among six ordinary writers, 0 of 30 reservations were refused, with a worst wait of 0.714 s and 0.096 s in two runs (load 25), and no read answered zero. When the time runs out the busy error is raised as before.

**LL7 and LL8.** The protection covers only the bookkeeping. With a broken clock and with a broken table, the error of the work came through unchanged. One question to the database for the timings is also protected; the work uses the same connection next and meets a real fault there. The totals of ended watches are now kept without a limit until the service stops; they are small.

## 3. Runs

Development server, at most 4 processes at a time.

| Run | Result |
|---|---|
| my first file, 48 cases | 48 passed |
| my second file, 38 cases | 25 passed, 13 expected failures (LL10 three, LL11 two, LL12 two, LL13 three, LL14 three), run in parts |
| lock order, opened server, text encoding, release gate | 90 passed, 1 expected failure (known before) |
| the author's cases: `test_copy_waiting_receipt.py`, `test_long_decision`, `test_long_ledger_waits`, `test_long_pace`, `test_long_status`, `test_watch_timing`, `test_day_run_traces` | 36 passed, 1 failed by LL14 |

No case was skipped. **Not run:** the whole backend suite, the web tests, a browser, the 12-hour run, native Windows, the hosted lane. A complete restore was not run either: LL11 calls the step of the restore that marks the notices. LL12 removes the later tables from a ledger of today; no ledger of an old installation was used.
