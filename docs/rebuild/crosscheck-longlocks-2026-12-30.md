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

---

# Third reading: the repair of LL10 to LL14, the namesake rule and the pages of a stopped project

Read by the same reader (Claude; the author's model family is GPT). Read at `a907586cb1`; the author's tested commit is `174be3053d`, the report `cc5dbc1413`. No product file was changed. New cases: `backend/tests/test_crosscheck_longlocks_third_2026_12_31.py`.

**Verdict: not signed. R799 holds the signature until it is repaired.** Apart from it nothing holds: LL10 to LL14 are closed, the namesake rule passed every case, and I found no other major defect. Three new findings are listed below, one medium and two minor.

| No. | Severity | Who is affected | What happens | Place |
|---|---|---|---|---|
| R799 | holds the signature | every site after an update or a restore | Known from the hosted run and not found by me: correction warnings on decisions that never were a pass, warnings that stay after the receiver has every correction, and no automatic return when a new release cannot start. | the author has it |
| LL18 | medium | the inspector who withdraws a pass | A copy from a version that did not note its folder lies in 합격 and cannot be moved. The list says that it waits, with no place. Nothing says that it can be in the pass folder: no warning, no count, no alert. | `live_copies.py` `_IN_PASS` |
| LL16 | minor | who opens a ledger from before 2026-12-23 with two processes at once | All but one can be refused at once with "database is locked", without their wait. This is LL14 in the older table `notice_told`. The next opening works. | `notice_follow.py` `_create` |
| LL17 | minor | who reads a long list page by page | A page starts at a count. When copies leave the list between two pages, as many others are left out. | `live_copies.py` `left_by_receipts`; by reading also `issues` |

LL18 does not hold the signature: the copy is on the operation page as waiting, so a person is told that something is wrong with it. The page only leaves out where it can be.

**LL15 is an observation, not a finding.** A photo that was never a pass in the backup can have been passed after it, and the receiver told 합격. After the restore no page names this photo, and a 재검 or 불합격 that was already confirmed is not told again. The restored server cannot know of the pass. The restore and `docs/deploy.md` say in general that the receiver's record is the newer one. A warning on each such photo would break the first rule of R799, so four cases now expect none.

## R799 and my cases

I read the line in `notice_follow._create` that marks every decision of an older ledger as uncertain, and took it for a warning too many, which was accepted. That was my mistake: a warning that never ends is something else.

| Rule of R799 | My cases |
|---|---|
| a decision that never was a pass gets no correction warning | They agree. LL10 to LL12 use only photos with a pass in their history, and the LL15 cases expect no warning. |
| the warning ends when the receiver has confirmed the correction of the present state, also without the older history | They agree: `test_what_ends_the_warning` and `test_a_pass_from_before_the_history_is_withdrawn_later`. |
| what a first start reserves or fills for itself does not stop the automatic return | No case of mine touches the return. The repair of LL14 writes at the first opening, so it belongs to this question, and a repair of LL16 would too. |

The repair of R799 must keep two of my groups green. LL11: after a restore, a photo with a pass in its history is warned of until the receiver confirms again. LL12: an older ledger whose correction was not sent or was refused is warned of.

## 1. LL10 to LL14

The 13 marked cases of my second file failed at `f55a0d9445` and pass now. This is a rollback of the whole group, not of single commits. Each finding also has a new neighbour:

| No. | State | Neighbour | Result |
|---|---|---|---|
| LL10 | closed | a second person confirms the pass and the warning ends; the first fill cannot read the settings | both pass. In the second one the comparison before the next delivery puts the warning back. |
| LL11 | closed | the photo was never a pass in the backup | no warning, which is right by R799 (see LL15) |
| LL12 | closed; the repair reaches too far (R799) | the pass stood at the upgrade and is withdrawn later | passes: warned at once, kept through refused attempts, ended by the confirmation |
| LL13 | closed | the rename lands late, under another name, after a refused commit (both kinds) | passes: the operation page names the copy as lying in 불합격 |
| LL14 | closed for the list of corrections | two and four processes at once; the same with a ledger without `notice_told` | the first passes, the second is open as LL16 |

**My two older files.** The first is unchanged. In the second only marks changed: five marks, which covered the 13 cases, are gone. There is no other change.

## 2. The three regressions after the join, and the changed cases

The repairs are right, and the cases that found the first two were not changed. For the proof I took the author's five commits on the copies out as a group (`ecd7b318ac`, `9bec39a88c`, `ac2f53ea2b`, `dba3e018ed`, `8a72c939b2`) and ran the cases against that.

| Regression | Without the five commits | With them |
|---|---|---|
| R773, a slow drive was recorded as failed too early | 1 case of `test_pass_copy_place_2026_12_22` fails | passes |
| R774, a copy moved in the first round while its inspection was only closed for a moment | 6 cases of `test_unreadable_files_2026_12_24` fail | pass |
| R775, a copy that a person had moved kept its old writing record | no case that I ran turned red | right by reading only |

R774 does not weaken a withdrawal: the copy waits for one round, and a reject of the same photo elsewhere still takes it out at once.

The author also changed other cases of the copies:

| Changed case | Same meaning? |
|---|---|
| file saved during the move, four cases | yes. The first check is the same; the retry is held back until it was made, and what follows is new. |
| copy after a stop between its new name and the record | **changed**: it expected "missing" and now expects "replaced" with the place. This follows the rule that the record names the true place. A new case keeps "missing" where nothing proves the file. |
| `reject` in `test_ended_copies_leave_first` | yes. The drive now really refuses the first move; before, only the later step was stopped. |
| copy rejected during a backup | yes. The refused move is now made on purpose and counted. |
| no pass leaves before the last step of a start | yes, and stricter: it counts every rename and not only one path. |
| loops leave an opening ledger alone | yes, and stricter: one more step is counted. |

## 3. The namesake rule

All 24 cases passed. Without the five commits of section 2, the 22 cases of the table fail. Each compares every file in the output folder before and after, by file number, bytes and time.

| Condition | Cases | Result |
|---|---|---|
| waiting, reason replaced, place 합격, and the warning, before the retry | both acts, both kinds | holds |
| leaves 합격 at the next attempt; the record says replaced and names the true place | both acts, both kinds, name free and taken | holds |
| nothing deleted, rewritten or covered; the product's own copy untouched | the same | holds |
| a second writer during the retry | both acts, both kinds | holds. The newest file left in the same call, and the earlier one kept the name its writer gave it. |
| a stop between move and record, at two places | both kinds, name free and taken | holds after the next start |
| a stop after the first attempt, before its record | both kinds | holds; the status is right from the decision on |

One more neighbour: when the photo is passed again before the retry, the foreign file stays in 합격 and the page lists it as waiting. That is right, because the name belongs to a pass again.

## 4. The list of a stopped project

- *Several pages:* 45 copies come as 20, 20 and 5, each once, with the right total on every page.
- *Empty:* an offset past the end gives no items and no next page. When nothing waits any more, the answer is empty.
- *Changing between two pages:* LL17. After five copies of the first page had left, the second page skipped numbers 21 to 25. The total fell from 45 to 40, so a reader can notice it. By reading, the operation page drops its later pages when it reads the status again, so the gap lasts until then.

## 5. The open question: `passCopyWarning`

In every state below the file was really in the pass folder when the pages were read. `passCopyWarning` was missing on all three pages (photo, inspection, operation) each time.

| State | On the operation page | Alert to the receiver |
|---|---|---|
| released (the folder is not registered any more) | listed | yes, names the pass folder and the file |
| no folder on record, the copy lies in the folder connected before | listed as missing | yes, says that the copy is not in the pass folder and that the part has to be checked |
| waiting, another folder is connected | listed, `folderChanged` | yes, says that the copy can still be in the original pass folder |
| waiting, folder never noted (LL18) | listed, without a place | **no** |

I could not build the state "unconfirmed" with the file still in the pass folder: with the registered folder connected, the file left. An existing case shows the state with the file in 불합격. By reading, its sentence and its alert both tell a person to look in the original pass folder.

Not covered by the warning, but rightly so: a copy that has left and only waits for its record, and one whose folder has not confirmed the write yet.

**My recommendation** is the coordinator's leaning: warn while the file is not known to be out. The strongest reason is a share that is unmounted. If it does not answer, the warning is there; if it leaves an empty folder behind, the warning is gone, although the file lies in the same place. Only LL18 has a strict mark, because in the other states a person is told.

## 6. `test_release_lock_copies`

The product is right and the fixture was wrong. A delivery round holds the file lock `alert-delivery.lock` until it ends, in whatever process it runs. So a real upgrade, which is another process, cannot get into the middle of a round. The old fixture exchanged the notice tables without asking for that lock. My case `test_nobody_else_holds_the_delivery_while_a_round_is_on` shows that the lock is held through the whole round.

The smallest change is to hold that lock from the exchange of the tables until the numbers are read. **It is already in the joined tree**: `7943f38c1a` from another lane added `the_only_sender`, and the author's stack did not have it yet. With it the file passed here: 14 of 14, once, at a load of about 28 to 33. I did not repeat the author's probe with the old fixture.

## 7. Runs

Development server, at most 4 processes at a time, load 20 to 39.

| Run | Result |
|---|---|
| my third file, 46 cases | 42 passed, 4 expected failures (LL16 two, LL17 one, LL18 one), run in parts |
| my second file | 38 passed |
| my first file | 48 passed |
| `test_copy_waiting_receipt` | 26 passed |
| lock order, opened server, text encoding, release gate | 90 passed, 1 expected failure (known before) |
| `test_replaced_copy`, `test_join_repaired_copies`, `test_review_verdict_third` | 49 passed |
| `test_copy_moves`, `test_complete_counts` | 183 passed |
| `test_release_lock_copies` | 14 passed |
| `test_ended_copies_leave_first` | 52 passed |
| `test_one_project_stops_no_start` | 20 passed |
| `test_crosscheck_admin_copy_folders`, `test_unmatched_records` | 145 passed, 3 expected failures (known before) |
| `test_released_folder_copies`, `test_return_copy_findings` | 26 passed |
| `test_pass_copy_place` | 22 passed |
| `test_unreadable_files`, 11 cases of 53 | 11 passed |
| `test_join_copy_folders`, 15 cases of 66 | 15 passed |

No case was skipped. Some of my own cases failed in earlier runs because they were set up wrongly; they were corrected, and the table has the last run of each. The author's total of 93 files was not repeated. **Not run:** the whole backend suite, the web tests, a browser, native Windows, the hosted lane. A complete restore was not run: the LL11 and LL15 cases call the step of the restore that marks the notices. The older ledgers are ledgers of today with tables removed; no ledger of an old installation was used.

---

# Fourth reading, part 1: the repair of R799

Read at `c2e4aaea4b`, which holds the author's branch at `5ad02ae158`. The author had not handed in, so there was no report to read. No product file was changed. New cases: `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py`. The author's round on LL15 to LL18 was not read.

**Verdict: the joint branch may not take this repair yet. LL19 and LL20 hold it, and so does the red LL12 case that the coordinator reported.** In LL19 and LL20 the receiver holds a pass that was withdrawn, and no page says so. The old condition warned in both.

| No. | Severity | What happens | Repair, as I see it |
|---|---|---|---|
| LL19 | **major** | The release of 2026-12-17 withdraws the model's pass by itself when the photo or the model's inputs turn out unusable (`withdraw_prediction`). It sends no notice. It also sets `initialVerdict` to 재검, `modelVerdict` to REVIEW, and clears `carriedDecision`. A pass without a person's OK in its history keeps none of the marks. | The ledger keeps only the reason. The text from before is in `withdrawn_records` of the inspection. Either read it there, or treat these reasons as uncertain. The second also warns of some that never were a pass. |
| LL20 | **major** | Records of the release of 2026-12-04 have no `initialVerdict`. When a person rejected the model's pass there, the history holds only NG. If the receiver has not taken the correction, nothing warns. | Where `initialVerdict` is missing, `modelVerdict` OK is the mark. |
| LL21 | medium | The release of 2026-12-04 removed a receiver together with its queue and its attempts, and had no `hook_revision`. Only `hook_actor` stays, and the guard does not ask it. | Ask `hook_actor` too. |
| LL22 | medium | The `initialVerdict` of an inspection is the model's answer. A photo whose earlier reject was repeated, and which the model would pass, was 불합격 from its first notice on. It gets a warning. This breaks rule 1. | Do not count `initialVerdict` where the history is empty and the repeated decision is NG. |
| LL23 | medium | A correction that the receiver confirmed before the update is warned of. Nothing sends it again (`_differing` skips a row without a delivery history), so only a new verdict ends the warning. | See section 3. |

LL21 goes in the same direction as LL19 and LL20. I call it medium because someone removed that receiver on purpose and it needs the first release. The coordinator may rank it higher.

## 1. The ways a pass left, and the marks

| Way | Is this table about it? | Mark | Result |
|---|---|---|---|
| Notice to the receiver's address: a person's pass | yes | `overrideHistory`, both `decision` and `previous`, also at an earlier revision | warned |
| the same: the model's pass of an inspection, 2026-12-17 | yes | `initialVerdict` | warned; **missing after LL19** |
| the same: the model's pass of an inspection, 2026-12-04 | yes | none | **LL20** |
| the same: a line answer that a person changed | yes | `initialVerdict`, written by both releases at the first word | warned |
| the same: a repeated pass | yes | `humanVerdict`, `carriedDecision`; after a person's word, the first row of the history | warned |
| the same: a notice still in the queue after an attempt | yes | `attempts` or `due` | warned, also when the record is gone |
| The answer to the line's own request | no | - | Only a transport to an address writes `notice_told`, in this version too. The line's answers have their own record. |
| Mail | no | - | Mail carries alerts, no verdict of one photo. |
| Files: copies in 합격 and exports | no | - | The copies have their own list (`copy_files`). A table that somebody downloaded is followed by nobody. |

The three leads:

- *Sorting:* a class leaves as "분류 · name", so it is no 합격, also when the class has that name. The old condition left sorting out as well. By reading only: a record that the first release told as 합격 for a class named OK, and that the second wrote again as sorting, is left out by both conditions.
- *A pass at an earlier revision:* found, through the history. LL19 and LL20 are the two forms where the present record shows none.
- *A record removed or written anew:* neither published release deletes a decision or gives it another number. A damaged record is found through `damaged_decisions`.

By reading only: the release of 2026-12-04 did not move `due` before it sent. A stop in the middle of a send leaves a queue row that looks untouched. The record itself still has its marks.

## 2. Can all four tables be empty?

| Installation | What stays | Result |
|---|---|---|
| receiver removed under 2026-12-17 | `hook_revision` | warned; a pass that still stands is warned of when it ends later |
| backup restored | the attempts; the address and `hook_actor` are deleted | warned |
| receiver removed under 2026-12-04 | only `hook_actor` | **LL21** |

If a backup of the third installation is restored, `hook_actor` is gone too, and nobody can know. The clean-up of the attempts keeps the last 20, so it never empties the table.

## 3. The end of a warning

- *Not confirmed:* the warning stayed through a restart, a refused attempt, a list made anew as at a second update, and the restore step that marks the notices.
- *Confirmed after the update:* it ended on all three pages, and it did not come back when the list was made anew.
- *After a return and another update:* the older ledger gives the same warning again. This was tested with a copy of the ledger file, not with a complete return.
- *Confirmed before the update:* it does not end (LL23). Both releases delete a decision's notice only when the receiver took it, or when the address changes. An empty queue at an address that was never changed therefore means that the receiver has the correction. Where the address was changed, it stays unknown and the warning is right.

## 4. What never was a pass

A reject at revision 1 and a re-check at revision 2 give no warning. The same holds for a person's reject, a held reject, a held candidate, a repeated reject, sorting and two forms of the first release. LL22 is the one exception I found.

## 5. `trend_waiting_changes`

It holds a number, a record's name and a random mark, and only triggers on `trend_waiting` write it. That table is made from the decisions, so the work itself is always in a table that the return compares. After the first opening alone the return went through. With a person's reject recorded, `trend_waiting_changes` had one more row and the return was refused.

## 6. Runs

Development server, load 23 to 39.

| Run | Result |
|---|---|
| fourth file, 36 cases | 26 passed, 10 expected failures, 0 failed, 0 skipped |
| author's new file | 6 passed |
| second file, with LL11 and LL12 | 38 passed |
| third file, 46 cases, first run | 41 passed, 1 failed, 4 expected failures (LL16 two, LL17, LL18) |
| that failed case after its correction | passed |
| the 8 cases of LL19 to LL21 with the condition of `a907586cb1` | 8 passed: the repair opens these gaps |
| the cases of rule 1 and LL23 with that condition | 10 failed, 1 passed: the repair closes 8 of them, LL22 and LL23 stay |

- *The failed case* was `test_a_first_fill_that_cannot_read_the_settings`. It gave the comparison only five rounds, which were too few under load. It drops only the list of corrections, so the repaired lines do not run in it. It passed unchanged when repeated. It now waits up to 40 rounds.
- *The LL12 case* `test_a_pass_from_before_the_history_is_withdrawn_later` failed in the coordinator's run on the same commit. Here it passed in 5 of 5 runs, so its result is not stable. I did not look for the cause, as asked. It holds until it is explained.
- No other case of mine changed its result. The repair does not close LL16, LL17 or LL18.
- **Not run:** the whole backend suite, web, browser, native Windows, the hosted lane, a complete restore, an upgrade of a real old installation. The ledgers of the published releases are built from their code in this repository. Two cases of LL19 and LL20 go through a real inspection, a receiver and the three pages.

# Fourth reading, part 1b: the second attempt at R799

Read at `d0f295c50e`, which holds the author's branch at `75be39084b` with the product commit `9ee3d4da4f`. No product file was changed. New cases are at the end of `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py`. The author's round on LL15 to LL18 was not read. All measurements: development server, synthetic inputs.

**Verdict: the joint branch may not take the second attempt yet, and LL24 alone holds it: after a restore by the release of 2026-12-04, the receiver can keep a withdrawn 합격 and nobody is told.** The repair is small: take out `_confirmed` and always offer.

| No. | Severity | What happens | Repair, as I see it |
|---|---|---|---|
| LL24 | **major** | `_confirmed` takes delivery attempts that run without a gap from number 1 as proof that the receiver has the correction. The backup of 2026-12-04 keeps the address, the person who entered it and the attempts, and its restore leaves no mark. Sequence: a correction is confirmed, a backup is made, a person passes the photo and the receiver takes 합격, the backup is restored, the update runs. The entry then says 불합격, confirmed. There is no warning and no offer, and the receiver holds 합격. The same happens when the address was entered after the backup and again after the restore. Two cases, built with the published functions. | Drop `_confirmed`. Only ledgers with at most 20 notices could ever use it, so the price is at most 20 repeated notices. |
| LL25 | medium | The release of 2026-12-04 did not mark its sorting records. They are entered and warned of, but `_differing` has no answer for them, so they are never offered. By reading, a new class does not end the warning either. This breaks ruling D. Two cases. | Recognise the sorting inspection from its own file, or let the offer send what the listing shows. |
| LL26 | medium | The rest of LL12. While the upgrade compares, three acts leave the pass in the comparison: an agreement is taken back, the same picture is rejected in another inspection, the second check is switched on. The record is then counted as changed by the upgrade, which is untrue. Its own correction is never sent. The receiver gets only the number (`passes_changed`), and the warning stays until somebody gives a new verdict (ruling D). Three cases. | Call `decided` wherever a notice of a decision is queued (`queue_notice`, `announce`), and for the records that another photo or a setting ends. |
| LL27 | minor | `test_published_receipts` skips in the full regression. `ci.yml` fetches one published commit, `888996cf5f`, at depth 1, and the case needs `1eb724fa74` and `9613fe3bc0`. See section 7. | Fetch these two commits in the backend lane as well. |
| LL28 | minor | The limit of ruling C is not stated exactly, a second limit is not stated, and the manual names neither. See section 6. | Correct the sentence and add it to the manual. |

LL26 is not major by the rule of this task: the record stays in the list of warnings that the photo, the inspection and the operation page read, so people are told. It comes close, because the receiver is never told which photo it is.

**LL23 was partly my mistake.** I wrote that such a series proves the delivery. It does so only for a ledger that was never restored, and no ledger says whether it was. `test_a_correction_that_was_confirmed_before_the_update` holds the same ledger as LL24 and asks for no warning. When LL24 is repaired, that case has to ask instead that the offer ends the warning.

## 1. The proofs against the published code

I read each branch of `_history` that answers False against both releases.

| Branch | Holds? |
|---|---|
| sorting | Yes. A class leaves as "분류 · name". Records of 2026-12-04 do not carry the mark (LL25). |
| a repeated reject with its source and no history | Yes, both releases, folder runs and live watches: the repeated word is stored before the first notice, in one transaction. |
| a line answer without an edit | Yes. The stored answer was the only notice. |
| the first verdict, or the model's where it is missing | Yes. An undo on 2026-12-17 can rewrite the first verdict; the model's own verdict is asked first. |

No branch is wrong within the life of one ledger. **All of them assume that the ledger was not put back.** If a published release restored a backup, a pass given after that backup is not in it, and a record with only rejects is proven "never a pass". The ledger holds no trace of this. The release of 2026-12-17 leaves `last-restore.json` in the backup folder. The limit is as old as the backups, but the table does not name it (LL28).

Entered although no pass left, accepted by ruling A: untouched line failures without `modelVerdict`, held line passes, and repeated rejects of 2026-12-04 that needed a review.

## 2. and 3. `_confirmed`, `_original` and `_withdrawn`

- `_confirmed` is wrong: LL24.
- `_original`: 14 forms of the older text, among them locked, no table, no row, no file and links. Only the whole text answers; every other form ends in a warning. Each read took less than 2 s, and no file was changed.
- Return after a first opening that read such a text: works, and nothing is left beside `run.sqlite`.

## 4. The offer

- **What ends the warning.** A 재검 or 불합격 goes out as an ordinary notice. Its 2xx answer ends the warning. A 503, a restart, a list made anew and the restore step were covered in part 1 and by the author's `test_an_uncertain_withdrawal_without_a_queue_is_offered_again`; both pass here. I made no new case for a second update between offer and confirmation.
- **Does the upgrade call them changed? No.** Its counts stayed 0 and 0, and `passesChanged` was empty, in all four runs.

| Entries | First opening | `seed` | Longest answer of a page | Sent | Most waiting | A person's new reject meanwhile |
|---|---|---|---|---|---|---|
| 1,000, history | 0.51 s | 0.05 s | 1.29 s | all 1,000 in 294 s | 996 | 0.8 s, 2 notices before it |
| 1,000, withdrawn text | 0.58 s | 0.16 s | 1.27 s | all 1,000 in 351 s | 996 | 0.7 s, 2 before it |
| 100,000, history | 10.65 s | 1.77 s | 5.1 s | 371 in 420 s | 74,029 | 0.6 s, 1 before it |
| 100,000, withdrawn text | 15.23 s | not caught | 10.72 s | 614 in 420 s | 99,501 | 0.5 s, 1 before it |

- With 100,000 entries the pages answered 503 during the opening. In the withdrawn form they answered nothing else until my measurement ended, about 1 s after the opening.
- At the measured pace, 100,000 offers take about 19 to 31 hours. This is calculated, not run. The warning counts all of them until then. A person's new decision does not wait behind them.
- In the last row another loop of the service ran `seed`, so I have only the wait for it.
- By reading: when a removed address is entered again, the standing corrections go to the new address. The manual tells this for a changed address only.

## 5. LL12 and R821

**Ways a person can act while the first start compares:**

| Act | Reaches `decided` in the transaction of its notice? |
|---|---|
| verdict of a photo, also in a disagreement; region; line | yes |
| agreement taken back; agreement of the second person | no. The first is shown (LL26), the second is read. |
| the same picture rejected elsewhere; the second check switched on | no, shown (LL26) |
| other labels and settings; exclusion of a photo; removal of an inspection | no, by reading |
| removal of a project | it queues its corrections itself |
| restore | it sets its own marks |

**The red LL12 case.** `test_a_pass_from_before_the_history_is_withdrawn_later`, copied with its state kept, passed 60 of 60 times beside other runs at a load of 18 to 25. With an opening of the ledger forced between any two of its 22 drops it also passed 22 of 22 times. So I did not reproduce the failure itself.

What I can say about it: its end state was a queued 재검 that no round sends, a pass receipt and three warnings. I can produce that state reliably by dropping `notice_told` while `notice_changes` stays. `_open` then adds the record to a comparison that is already marked done. `_next_notice` holds the 재검 until that comparison has judged the record, which never happens. Only a test that drops tables one by one gets there: no published release has any of these tables, and `_create` makes them all in one transaction. So I take the failure for a fault of the case's set-up, but I have not shown which interleaving led to it. If the state ever arose in an installation, the correction would never be sent. A cheap guard is to let `_open` add nothing to a finished comparison.

A second silent state ends by itself: while the comparison of the start is owed, no round offers anything. The follow-up loop then makes it without a request, and the correction left after 4.6 s (`test_a_correction_while_the_comparison_of_the_start_is_owed`).

**R821: the correction is sent later. It is not lost.**

1. *Which call:* `notice_follow.schema` calls `_create` from whichever loop or request opens the ledger first. The error goes up to the loop, is logged, and the next round tries again.
2. *Two forms, both made on purpose:*

| Missing | The refusal | The page meanwhile | After the lock ended |
|---|---|---|---|
| every notice table, as at a real update | after 15.0 s, in each of four loops | 503 `upgrade_check_running` | sent after 1.0 s, entry confirmed, warning gone |
| the receipts alone, as in the coordinator's case | at once, 0.0 s (LL16) | 503 `record_file_in_use` | sent after 9.6 s, the same |

3. *The coordinator's case waits too short, by reading.* It makes its 20 rounds without a pause. A refusal of the second form costs no time, so one short lock can use up all 20.
4. *What the second attempt changes:* `seed` runs inside that creation and holds the write lock longer: 0.05 s for 1,000 records, 1.77 s for 100,000. It is one transaction, so a refusal leaves nothing half filled.

My first version of the first form heard nothing for 90 s. That was a fault of the case: it kept the memory of a process that had already compared, and a real update is a new process.

## 6. The limit of ruling C

The stated sentence is not exact. The backup of 2026-12-04 does *not* remove the person who entered the address, so with the tools of that release the trace stays. The trace is lost only in this order: the address was removed or changed under 2026-12-04 with no attempt since; a backup was then made by 2026-12-17 or newer, which takes the address and that person out; that backup is restored and updated before an address is entered again.

It is not the only limit: section 1 has the restored ledger. The manual and `docs/deploy.md` tell an administrator neither.

## 7. Where `test_published_receipts` runs

| Place | Result |
|---|---|
| development server | runs, 2 passed |
| `ci-fast.yml` on a pull request, if the file is selected as related | has the whole history, by reading |
| `ci.yml`, full regression | skips. The job "every test ran in some lane" then turns red, because the skip is not listed. |
| snapshot branches for the hosted lane | shallow checkout: skips, and nothing turns red |

So a snapshot without history does let a new form through unnoticed. All of this is by reading; no hosted run was made. The two LL24 cases read one published commit and skip in the same places. My other cases build their ledgers by hand and always run.

## 8. Runs

| File, on `d0f295c50e` | Passed | Failed | Expected failures |
|---|---|---|---|
| `test_crosscheck_longlocks_2026_12_30` | 48 | 0 | 0 |
| `test_crosscheck_longlocks_second_2026_12_30` | 38 | 0 | 0 |
| `test_crosscheck_longlocks_third_2026_12_31` | 43 | 0 | 3 (LL16 two, LL17) |
| `test_crosscheck_longlocks_fourth_2026_12_31`, the 36 old cases | 36 | 0 | 0 |
| the same file with part 1b | 57 | 0 | 7 (LL24 two, LL25 two, LL26 three) |
| `test_published_receipts` | 2 | 0 | 0 |
| `test_upgrade_receipt_history` | 10 | 0 | 0 |
| `test_notice_follow_2026_12_23`, alone | 179 | 0 | 0 |

No skips. **Changed cases:** one case of the third file, `test_a_first_fill_that_cannot_read_the_settings`, failed in the first run. The fault was in my set-up: a loop could make the list again before the case blocked the settings. It is corrected and passes. The mark of LL18 was already taken off by another merged branch, so three marks are left in that file, not four.

**The ten former marks:**

| Marks | Result |
|---|---|
| LL19 (three), LL20 (two), LL21, LL22 | green for the right reason |
| the two cases with a receiver and the pages | green for the right reason |
| LL23 | green for a wrong reason: it rests on `_confirmed` (LL24) |

**Not run:** the whole backend suite, web, browser, native Windows, any hosted lane, and a real old installation.

# Fifth reading: the third attempt at R799

Read at `8a7f36d5d9` (join 88), which holds the author's hand-in `ad62600dec` with the product commit `09042bdc72`. No product file was changed. New cases are at the end of `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py`. All measurements: development server, synthetic inputs.

**Verdict: LL24 is repaired, but LL29 holds the third attempt by the rule of this task: a part that was told as 합격 and was later put in the class NG gets no warning and, after a change of the address, no offer.** It needs a class named OK and both earlier releases in turn, so you may rank it lower. The repair is one condition in `seed`.

| No. | Severity | What happens | Repair, as I see it |
|---|---|---|---|
| LL29 | **major by the rule, narrow** | The release of 2026-12-04 told a sorting class named OK as 합격. If a person then named the class NG under 2026-12-17, that release wrote the record anew with the sorting mark. `seed` skips every record with this mark. While the correction is refused, no page warns; it still goes out later. If the address was changed meanwhile, the queue is empty and nothing is ever sent or said. Two cases, built with both published writers. | In `seed`, do not skip a sorting record whose history or present class is OK. |
| LL30 | medium | If the catalogue is busy for a moment when the comparison opens, or when a page of it is counted, every record that differs becomes a notice of its own. The upgrade's number stays 0. The receiver hears the right verdict, but the people get no number, no list and no message, although the upgrade ended passes. Six cases. | Keep the mark unknown and ask again in the next round, instead of taking "unknown" for "changed". |
| LL31 | medium | The same class OK, still as the first release wrote it: the upgrade counts it as a pass that became 재검. The receiver gets the number, and the entry says 재검, confirmed. The class is never sent. The number is untrue. One case, in a real project. | Leave sorting records out of the comparison, and let the ordinary round offer the class. |
| LL32 | medium | The rest of LL18. The copy whose folder was never noted now warns on all three pages and is counted. No alert goes to the receiver. One case. | Send the alert for this state too. |
| LL33 | minor | The pace in the two manuals gives "371 to 614 in the first 7 minutes" for 100,000 corrections. An administrator cannot plan with it. See section 6. | Add "about a day" and what it depends on. |

## 1. LL24

- **Is it closed? Yes**, for records that say whether the part is good. I found no further ledger of one release in which a pass left and nothing offers the present verdict, apart from the two stated limits and LL29.
- **The price.** Every entry that is not proven is offered once. A ledger with 1,000 such decisions queues 1,000 offers. That was measured in part 1b and is not changed by this attempt, because `_confirmed` could only ever save 20.
- **Are they called changed by the update? No**, for these records. The list of the comparison is filled before the uncertain entries are added. LL31 is the exception.

## 2. LL25

- **Content.** The writer of 2026-12-04 knew three words only: 합격, 불합격 and 재검. "분류 · A" came with 2026-12-17. A receiver built for the first release meets a word it does not know. That is harmless where it holds 재검, and not where it holds 합격 for a class OK.
- **A refused offer stays due.** Shown by the author's cases with 503 and then 204; they pass here.
- **The new line in `_deliver_one`.** I could not build a record whose correction it ends wrongly. It acts only on the newest revision of the record, and a notice with the sorting mark always carries the class. Your lead is real, but the fault is in front of this line: LL29 and LL31.

## 3. LL26

**(i) What the upgrade itself changes.** By reading, two kinds of work queue a notice while `first_start` compares, without a person and outside `upgrading_notice`:

| Who | When |
|---|---|
| the line, asking again for an answer (`line_answers`) | the new version refuses the pass that it gave before |
| the background worker that reads put-off inspections again (`_read_named`) | the inspection was in use when the start compared |

In both, `decided` takes the record out of the total. The receiver gets the right 재검 on its own, and the upgrade's number is too small by these records. Not run. The flush of returned passes is covered by the author's change. A recall by the drift watch also leaves the total, rightly: it is not the upgrade's doing. Restore and the copy loop queue nothing here.

**(ii) What people do.** All four acts of LL26 and the author's five pass. Can a pass leave by exclusion or removal without `decided`? Yes: neither act calls it. Both change the stored settings, so `_changed_since_opening` catches the record in the transaction that counts it. I found no such act that ends a pass and leaves the settings as they were.

With automatic passing closed, as shipped, a pass of the model that ends meanwhile is always counted as the upgrade's. That is right, because this version ends it in any case.

**(iii) The mark of the settings.**

| Mark is missing | Upgrade's number | Receiver | People |
|---|---|---|---|
| never | 1, right | the number | number and list |
| at the opening | 0 | 재검, singly | nothing |
| at the count | 0 | 재검, singly | nothing |
| both | 0 | 재검, singly | nothing |

The results are the same with automatic passing open and closed. So a busy catalogue makes every differing record an individual notice, never none (LL30). Passes inherited from another inspection are the exception and stay in the number. A mark missing at the opening stays missing for the whole comparison, also over a restart. Any real change of a setting during the comparison has the same effect on records that the upgrade ended. In a first opening of an older ledger with nothing busy, the mark was there.

**(iv) After a restart.** By reading: the list, `done=0` and the mark are all in the ledger, so the comparison goes on and `decided_elsewhere` works as before.

## 4. The column `opening`

Neither published release has the table `notice_changes` at all, so nothing can read it by position. The table is in the inventory of the return (`upgrade_changes.py`), which goes by table names, and the return cases pass. Rule 3 holds.

## 5. LL27

| Checkout | List and published writers | The two LL24 cases |
|---|---|---|
| whole history | 178 passed | 2 passed |
| depth 1, writers fetched | 178 passed | 2 passed |
| depth 1, fetch fails, flag set | 174 passed, 4 skipped with the reason | 2 skipped with the same reason |
| depth 1, nobody fetched, no flag | 4 failed (published writers only, the list was not run) | 2 failed |

- **Could the cases stay unrun without a red? Not in the full regression.** The job "every test ran in some lane" reads the skip with its reason. The test is not on the list, so the job is red. This is by reading; no hosted run was made.
- **For your snapshot tool:** its backend lane fetches neither commit. The last row is what it will show: red, not skipped. It needs the same fetch.
- My own LL24 cases still skipped silently in a shallow checkout. They now follow the same rule.

## 6. LL28

Both limits are exact against the order of events in part 1b, section 6, and stand in both documents. The step to take (compare the receiver's own record with the history before shipping) can be done.

The sentence on the pace cannot be used as it stands. From "1,000 in 5 to 6 minutes" a reader expects about 9 hours for 100,000. The measured start gives 19 to 31 hours. It should say "about a day", that this is calculated, and that it depends on the server's load and on the receiver. The load of my measurement was 31 to 43.

## 7. The stop in the middle of `_open`

Not possible: the row and its list are one transaction, in both callers (a savepoint in `_create`, `begin immediate` in `first_start`). By reading.

## 8. R827

The preparation is right. A published record of a caught reject has a source, `modelVerdict` NG and 불합격, and those three were missing. The case still shows what its name says: a ledger of an earlier version is put in the place of the running one, and its ended passes are counted once. The author's new case beside it shows that an uncertain record is still offered.

## 9. LL18 and the four states of the pass copy

| State | Photo | Inspection | Operation page | Alert |
|---|---|---|---|---|
| released | yes | yes | yes | yes |
| no folder on record | yes | yes | yes | yes |
| another folder is connected | yes | yes | yes | yes |
| folder never noted (LL18) | yes | yes | yes | **no** (LL32) |

The mark of LL18 went green for the right reason, but it asked only that a person hears of it somewhere. Your ruling asks for the alert as well. LL16 and LL17 were not read again.

## 10. Runs

| File, on `8a7f36d5d9` | Passed | Failed | Expected failures | Skipped |
|---|---|---|---|---|
| `test_crosscheck_longlocks_2026_12_30` | 48 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_second_2026_12_30` | 38 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_third_2026_12_31` | 43 | 0 | 3 (LL16 two, LL17) | 0 |
| `test_crosscheck_longlocks_fourth_2026_12_31`, the 64 old cases | 64 | 0 | 0 | 0 |
| the same file, 16 new cases | 6 | 0 | 10 (LL29 two, LL30 six, LL31, LL32) | 0 |
| `test_published_receipts` | 4 | 0 | 0 | 0 |
| `test_upgrade_receipt_history` | 18 | 0 | 0 | 0 |
| `test_release_lock_copies` | 15 | 0 | 0 | 0 |
| `test_copy_waiting_receipt` | 55 | 0 | 0 | 0 |
| `test_joined_outcomes_2026_12_30` | 174 | 0 | 0 | 0 |

The new cases needed a second run: two imports were missing in my file, and the class of LL31 had no mark yet. The old cases were not touched by that.

**The seven former marks:** LL24 two, LL25 two and LL26 three are all green for the right reason. **The author's change in my file:** read line by line. It is what the report says: the LL23 case turned round as you ruled, and seven marks removed. No other condition changed.

**Not run:** `test_notice_follow_2026_12_23` (you run it), the whole backend suite, web, browser, any hosted lane, and a real old installation.
