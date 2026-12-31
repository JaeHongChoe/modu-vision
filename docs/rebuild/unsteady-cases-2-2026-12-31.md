# Unsteady cases, second round · 2026-12-31

"The server" is the development server (CPU only, shared, load about 23 to 48 during these runs). "Hosted" is the project's own test runs on rented machines. Every count is of the repaired version unless it says otherwise.

| Case | Cause | Product or case | Repair | After the repair |
|---|---|---|---|---|
| 1. `test_release_lock_copies.py` · `long_ago` | A round of the server's own notice loop went on in a ledger that the case had just turned into an earlier one | Case. A related gap in the product (B) | The case holds the only sender. B: what the process remembers ends with the ledger file | 20 of 20 (10 × 2) |
| 2. `test_assistant_reads_change_nothing` | The maintenance loop opens the reservations every 10 s and leaves SQLite's two side files while they are open. No row is written | Case | The maintenance look is held out of the comparison | 18 of 18 with the look forced every 3 s |
| 3. `test_no_page_compares_photos` · `[anomaly]` | A job that ends between the look for its result and the lock was made again | Product (A) | The look is repeated once a job has ended meanwhile | 20 × 31 = 620 passed |
| 4. `test_reused_number_file_after_registration` | The case wrote the late photo in place, so the watcher could meet half of it | Case | Written beside and renamed, as the manual asks of the camera software | Variants whole: 6 of 6. 20 repeats of the affected cases, together with those of case 8: 360 passed |
| 5. `test_a_part_whose_photo_cannot_be_dated` | On Windows the doctor met the status file while it was being replaced, took the collector for stopped and opened the camera a second time | Product (C) | The doctor opens a camera only where the collector is known to be stopped. E: the same for the PLC | Pre-check with the Windows refusal put in place: passed. `test_doctor.py`: 82 passed, 2 skipped. **Windows proof open** |
| 6. `test_one_damaged_byte_in_the_ledger_ends_no_card` | Two causes. The approval met the comparison that the damage had started. And the case removed the ledger's indexes under the running server | Case, and a small product fault (D) | It waits until the project is compared. The indexes stay. D: the run says why it ended | 40 of 40 (20 × 2) |
| 7. R755 · `test_model_files_unreadable` | Repaired in the first round | – | None | 20 of 20 runs, 980 passed |
| 8. R768 · the manual's program | The case slept 2 ms between scans and took the machine's time for the ladder's | Case | One scan for each read of the gateway, with the time that passed | 28 of 28, and 20 repeats without a failure (counted in case 4). **Windows proof open** |
| 9. R769 · `label-confirmation` | Team suite: one round of training sometimes gives a model with one answer for every photo. Other suite: the model recognised the wrongly labelled photos | Case | Only photos of the test set get the wrong label, before the one training. The team suite trains until it settles | Hosted: team suite 3 of 3, http suite 2 of 2 |
| 10. R771 · `patch.spec.ts` | The helper returned the model before when the second training had not ended well | Case (helper) | The helper names such a training and fails | Hosted: passed in the run of the http specs |
| 11. R781 · `calibration.spec.ts:259` | The first round dropped the whole policy while the model files were read | Product, caused by R755 | Only an allowance is unknown. Every hold and stop on record is told at once | Server cases 3 of 3, whole file 58 of 58. The page held back and not held back, before and after the merge: 4 of 4 |
| 12. `test_a_stop_is_said_where_people_look` | The same lines as R781 | Product, caused by R755 | The same repair. The case is as it was | 12 of 12 before the merge, 12 of 12 after it, once each with the files held back |
| 13. `test_decision_summary` · ten pages | 10,000 records were written past the index and no server runs in the case. A request helps for 4 s at most, then answers 503 | Case. The product is right | It waits until the records are read, then one request has to answer | 26 of 26 in the file, 1 of 1 with the help of a request cut to .3 s, where the old case failed |
| 14. R790 · `test_a_repaired_project_costs_a_look_at_one_file` | The case moved the project folder while the server's notice loop was writing the ledger | Case. The project answers again by itself after about 5 s | The folder is exchanged only while no thread has a database in it open | Joint head: 2 of 20 runs red. Repaired: 20 of 20 |
| 15. R797 · `test_a_photo_that_lay_in_the_folder_is_copied_as_a_re_check_until_a_person_passes_it` and R800 · `test_a_locked_inspection_file_is_no_damaged_project` | An inspection file that was only being written was answered as one that is lost | **Product** | A first notice waits, and a told pass and its copy stay, until three looks in a row over 10 s met a writer | Before 4 of 40 and 8 of 60 red. After 84 of 84 and 91 of 91 green |
| 16. R804 · `test_two_told_passes_when_the_first_comparison_never_finishes_successfully` | The case read the second notice before it had arrived | Case | It waits until both receivers have heard something | 32 of 32 |
| 17. R798 · the history of the decision records | One failed read in the background took the table and the open history away | **Product** | What was read stays, and the failure is told above it | Forced failure: old page red 1 of 1, new page 7 of 7 |
| 18. R801 · "unable to open database file" | Why the opening failed in the rehearsal is not shown. Beside it: the help of a request that did not open once ended the page | **Product** | The help is tried again while the page waits | Forced failure: old product red, new product green |
| 19. The pair of cases about reads of the assistant | Two files of others changed: the maintenance round and the clock of the session | Case | None new. Both were repaired earlier | 18 of 18, reversed 18 of 18, after a neighbour 30 of 30 |

## 1. One number and no message each, and finding B

The notice `passes_changed` with `setting-<time>` comes from the server's own loop. The loop keeps in memory what it read last of a ledger. The case turns the ledger into one of an earlier version while the server runs. A round that had already passed its first look then compares the new state with the old memory. With a round held at that place the old file failed 2 of 2. What failed there was "the sender does not come to an end" (hundreds of single notices), not literally the extra notice that was reported. The mechanism is the same, the exact picture of the report was not reproduced.

A customer does not get it by an upgrade: that is a new process with an empty memory, and the delivery lock keeps the two apart.

**B.** The memory outlived an exchanged ledger. By reading, one act of the product puts a ledger in place under a running server: a missing file is made new (`decision_records.attach`). A restore goes to a new folder, and a server restore needs the service stopped. No act puts an older ledger there. What a person would see after the new one was made was not measured.

Changed lines, for the author of the long waits: `backend/api/v2/notice_follow.py` 303–307 in `follow`, and nothing else in that module. `backend/api/v2/decision_records.py` 202–211, the two functions `known_file` and `same_file`. The new case `test_what_a_running_server_knew_of_a_ledger_is_not_said_of_another_one_in_its_place` is red without the five lines.

Other things remembered for each project or ledger, by reading, all unchanged:

| Memory | After an exchange |
|---|---|
| `decision_records._sure`, `_pending_mark` | This is what notices the exchange |
| `decision_records._unmatched_seen`, `unstarted._ledgers`, `ledger_mark._checked` | Tied to the state of the file, so read again |
| `carried._built`, `_stale`, `_behind` | Asked again by `ledger_exchanged` |
| `record_wait._ledger_files` | Notices it and reads the records until the next start |
| `carried._unindexed` | **Survives** until a comparison puts a record aside. The repeats of the line are then read without an index: slower, not different |
| `line_answers._unreleased` | **Survives**. It then updates a key the other ledger does not have, which changes nothing. If that ledger holds the same key undecided, it is marked refused |
| `line_answers._open` | **Survives** for the requests that are being answered at that moment |
| `drift_watch._SEEN` | **Survives** up to its throttle or the next change of its signature |
| `record_recovery._no_text` | **Survives** until the comparison that the exchange starts |
| `ledger_mark._losses`, `_unwritten`, `_unreadable` | About the receipt beside the ledger, not about its rows. Meant to survive |
| `carried._failed`, `_failures`, `unstarted._suspects`, `_corrected`, `evaluation_orientation._again` | Only times of a next try |
| `decision_records._uninterpreted`, `line_answers._unusable`, `drift_watch._named` | Only which record the log named already |

## 2. The two side files

`JobLedgerMaintenance` reads the reservations every 10 s (`leases.list()`). Where no write-ahead log exists SQLite has to open the file for writing to read it, and leaves `-wal` and `-shm` beside it while it is open. The database itself is unchanged and no row is written. It is not the card.

The third variant seen on a hosted machine (`[without_frozen_results-admin]`, after `[older_inspection_file-member]` and `[without_designation_history-member]`) is the same function and the same two files. The loop runs on its own clock, so any of the variants can meet it. It depends on the moment, not on what ran before. The repair is in the function and holds for all variants.

The change of the first round does not close this. With the look forced every 3 s and .3 s long, the version before it failed 4 of 4 and the version after it 4 of 4. The repaired case passed 18 of 18.

## 3. Two evaluation jobs, and finding A

`evaluated` looked for the result first and took the lock afterwards. A job that stored its result and left in between was made a second time. The person waits twice, the result is the same.

`_anomaly_predict` also turned `NotKnownYet` ("the evaluation is being made") into a failed prediction. A time per photo could then be measured over photos that were never judged. It now lets it through.

The look is repeated outside the lock on purpose. Reading a result can wait for a project whose own request waits for this lock.

Each repair undone on its own gives a red case (1 of 1 each).

**The handlers on paths that can raise `NotKnownYet`, by reading:**

- Let it through, unchanged: classification and detection in `_predict_from`, `segmentation.predict`, patch, `missed_evidence.or_unknown`, `training_options.py` 1225, `unseen_comparison.py` 420, the assistant's tools (`aside`).
- `model_timing.after_training` logs "skipped" and stores no time.
- Turn it into "no facts", none or incomplete, unchanged: `designation.py` 1732, `model_use.py` 352, `training_options.py` 1996, 2024, 2040, 2046, `inspection_region.py` 590, `unseen_comparison.py` 374.
- Would turn it into a processing error but run outside a page, where it is not raised: `inspection.py` 1469, 1682, `acceleration.py` 730. `package_example.py` 80 is the exported program.
- No other handler of the same one-line kind was found.

**A time that was already stored this way** cannot be recognised: the file has no mark of it. It is not measured again by itself, because the measurement after a training runs only where there is none. A new measurement started by a person replaces it.

## 4. The late photo of a reused number

With the write of the late photo slowed down, the old version failed in 2 variants (`server-passes-late-original-old`, `server-rechecks-late-original-old`). In the same run the 6 others passed, among them every repaired one. After that the cases of the manual and of the reused number ran 20 times, 18 cases each: 360 passed, 0 failed.

## 5. The photo that cannot be dated, and finding C

The doctor read the collector's status file once. On Windows a file that is just being replaced refuses to be opened. The doctor took that for "no collector" and opened the camera the collector held.

Now it reads again for at most 2 s, and only on the sharing error. If the file still cannot be read, or the state is old, it asks the service manager. Only "stopped" lets it open the camera. Otherwise the row fails with the sentence that the state is not known and why, and nothing is opened. `docs/manual/line-connection.md`, section 5, says so.

With the refusal of Windows (error 32) put into the pre-check on the development server, the repaired doctor passed. After C and E `test_doctor.py` gave 82 passed, 2 skipped, and the six neighbouring files 269 passed, 9 skipped. With the reading put back to the old way 10 of the 14 cases that ask for it were red.

**What the hosted Windows run must show** (workflow "Windows line PC", job `line-pc`, or job `line-pc-windows` of the main workflow): `test_commission_timing.py::test_a_part_whose_photo_cannot_be_dated_is_photographed_again` passes, that is the row `camera` of the pre-check passes, and the camera cases of `test_doctor.py` pass. Five runs are proposed. Until then the proof is open.

**E, the same weakness at the PLC, repaired.** `plc_check` read the gateway's status once and took a file that was being replaced for a stopped gateway. It then opened a second connection to the PLC. By reading only. The Windows moment itself was not measured: it cannot be produced on the development server, and the case puts the refusal of Windows at the reading function.

- There is one reading now, `_read_status`. The rows `plc`, `camera`, `spool` and `mqtt` and the age of an old file all use it. `commission.py` uses it with a single look, because it asks again itself.
- The PLC connection is opened only where the service manager says that the gateway is stopped (`line_platform.service_runs`, which was `collector_runs`).
- A file that is refused, half written or no status gives "확인 필요", the reason, and the request to run the check again. `plc` and `camera` then fail. `spool` and `mqtt` open nothing towards the gateway and warn.
- **What changes for a person:** where the service manager cannot be asked (another account, no user session), the check no longer reads the PLC itself. The row says so. A gateway started by hand, not as a service, whose status has gone old counts as stopped, as before.
- The way the collector and the gateway connect is unchanged. No setting was added.
- **One older case had to follow.** `test_review_line_windows_2026_12_18.py::test_control_a_protected_windows_site_passes_every_local_check` plays Windows on Linux, and its stand-in for PowerShell answered every question with a list of rights. The doctor now also asks whether the service is stopped, so the row broke off with an error and the case failed on the hosted line run. My earlier neighbour runs had left this file out. The stand-in now answers "Stopped". The product is unchanged by this. Two more cases of the file only ask that the check fails, and would have been met by that error alone.

## 6. One damaged byte

**The run that ended `failed`.** The damage makes the running server compare the project again. An approval that falls into that time gets 503 from the project itself, and the run ends. With the comparison held open at the approval 2 of 2 failed. Where it ended in .3 s or came before the approval the run ended `done`. The case now waits until the project is compared.

**The second cause** showed in the repeats of that first repair: 36 passed, 4 failed, all `[cut off]`, with "malformed JSON". SQLite refuses to index a text that is cut off, so the case removed the indexes over the ledger first. The running server saw them gone and made them again, either before the row was written (the case failed) or after (the server failed). A damaged page leaves the indexes where they are. A start of the server is safe too: it puts such rows aside on a connection of its own before any index is made. So this is no fault of the product. `spoil` now writes the row and leaves the indexes and the schema number as they were, in one transaction.

Before this second repair 36 of 40 passed. After it 40 of 40 did. `test_record_recovery_2026_12_23.py` as a whole: 120 passed. Its cases for a text that is cut off ran 5 times: 45 passed.

**D, repaired.** A run that ends because the server is preparing the project's records now carries the reason `assistant_records_preparing` and the sentence: "서버가 이 프로젝트의 기록을 정리하는 중이어서 요청을 실행하지 않았습니다. 바뀐 내용은 없습니다. 잠시 뒤 같은 요청을 다시 보내십시오."

- Where the same run had already carried something out, the sentence says that only the last act changed nothing, and points to the record of the work. Otherwise it would deny what was done.
- The state stays `failed`. The other states are `done`, `budget`, `cancelled` and `interrupted`. None of them means "did not start, ask again".
- It covers the two codes `upgrade_check_running` and `records_preparing`, from every route and from the card's own reading. The run does not try again by itself.
- With the subscription provider such a refusal used to be handed to the model, and the run could go on to an ordinary ending. It now ends the run, as 409 and 507 do.
- No table and no settings key was added.

**What the page needs, not changed.** `web/src/assistant/RunTimeline.tsx` shows its own general sentence for a reason it does not know. The server's sentence is in the record but **the person does not see it yet**. The page needs an ending for `assistant_records_preparing` that shows `last.text`, as `reviewItem` does, with a title such as "기록 정리 중", and its case in `RunTimeline.test.ts`.

## 8. R768 · the ejection by the manual's program

The case called the ladder every 2 ms and gave it that time. On Windows such a sleep takes about 15 ms, and a busy machine takes longer. The missed window is the watch over the gateway's heartbeat, .5 s in the case.

Measured on the development server with the old loop at several sleeps. The longest time without a heartbeat is what matters:

| Sleep per scan | Longest gap | Events |
|---|---|---|
| 2 ms | .58 s | heartbeat stopped |
| 10 ms | .90 s | heartbeat stopped, then the next part abandoned |
| 15 ms | .94 s | the same |
| 18 ms | 1.01 s | the same |
| 20 ms | 1.08 s | the same |
| 25 ms | 1.12 s | heartbeat stopped twice, then a part without a waiting gateway |
| 30 ms | 1.20 s | heartbeat stopped twice |
| 50 ms | 1.65 s | heartbeat stopped twice |

So the window can be missed on Linux as well. In all of them the reject of the first part was ejected as a reject and no reject passed.

**Can a reject leave as a pass after "heartbeat stopped" or "abandoned"?** By reading, no. The program passes a part only with result 1, no error, the same session and occurrence, and the answer complete. A stopped heartbeat makes it decide 3 (recheck). After it gave a part up the gateway answers recheck or reject. Measured as well: the 8 runs above, and a stall of the gateway at 20 places. No reject became a pass.

Two cases drove the ladder by a sleep and shared the weakness: this one and `test_review_claude_line_2026_12_22.py::test_manual_ladder_after_the_gateway_died` (5 variants). Both are repaired. `test_commission.py` and the simulated line give their programs the real time. The other sleeps in these files wait for a condition.

## 9. R769 · the confirmation of a label

The case needs a trained model that finds some defects and misses others. The two specs train with **different engines**, and they failed for different reasons. I had treated them as one, and twice named a cause that a later measurement disproved.

**`web/e2e-http`: the product's own training** (`frozen_resnet18`). The wrongly labelled green photos of my first repair were also in the training set. Green photos differ only in the place of one black dot, and the model told them apart by it. It missed no defect.

**`web/e2e-team`: the short test profile** of the server (a network without learned weights). `fast` is exactly one round there. After one round some models give every photo the same answer: all good, or all defect.

Measured on hosted machines, each line with real trainings:

| Suite | Set | Result |
|---|---|---|
| team, one round | Old photos, five seeds | 6, 15, 6, 15 and 0 of 15 missed |
| team, one round | First repair, wrong labels in every part | 17 of 18 missed the wanted 6. Once 0 of 24, with all 24 good photos rejected |
| team, one round | The same with twice the photos | 17 of 18. Once 48 of 48 missed |
| team, one round | Wrong labels only in the test set, 160 and 160 photos | 32 of 36. Four models gave one answer to every photo |
| team, one round | The same, 320 and 280 photos | 18 of 18 |
| team, until it settles | Wrong labels only in the test set, 80 and 80 photos | **6 of 6** missed exactly the 4 |
| team, until it settles | The same, 160 and 152 photos | 6 of 6 missed exactly the 8 |
| http | First repair | 0 of 6. Every training missed none of 24 |
| http | Wrong labels only in the test set, 160 and 152 photos | **8 of 8** missed exactly the 8 |
| http | The same, 320 and 280 photos | 4 of 4 |

**The repair.** The split of a photo is set when it is imported and stays when its label changes. So the case imports clean green and red parts and then calls some green photos of the test set defects, through the same request as the page: 4 in the team suite, 8 in the other. It checks that all of them are still in the test set. No photo that the model learns from has a wrong label. The team suite trains with `precise`, which ends when the validation no longer improves (42 to 104 s). There is one training, no search for a seed, no repeat, and the model is trained in the run. The claims are unchanged. A failure now also says the number of false alarms.

A second weakness was found on the way: the helper `train` in `two-people.ts` read the latest model of the project the moment the job had ended. In one hosted measurement the results it then asked for held no list of mistakes. I did not see what the server answered, so an unregistered model is my reading and not a proof. The helper now waits until the trained model is the latest one, as the helper of the other suite already did.

Not changed, and they train one round as well: `good-label`, `confirmed-pass` and `review-pages` in `web/e2e-team`. `web/e2e-http/training-rounds.spec.ts` searches for a seed.

## 10. R771 · the second training

The server gave no earlier job: 6 of 6 requests made a new one. Five trainings that finished were the project's latest model as soon as they were `done`. One that was stopped left the earlier model as the latest, and the old helper returned that one as if it were new.

So the helper was at fault. It now fails with the job, its state and its error, and waits until the latest model is the one of this job. **Why the second training did not end well that night is not known.** The log does not say it. The next time the helper will.

`trainFast` is called 70 times in 44 specs, all covered by the change. Three compare the two numbers and could have shown it: `patch.spec.ts` 165, `operation-review-order.spec.ts` 28, `region.spec.ts` 181.

## 11. R781 · the start page and a recorded stop

The first round (R755) made the start page say "not known" until the model files were read. It threw away the whole policy for that time. The note "자동 불합격 중지" was missing until then, and so was a recorded hold of the passes.

Measured on the development server with the reading of the model files held back for 60 s:

| | Before the repair | After |
|---|---|---|
| `calibration.spec.ts:259` | Failed at line 271, `.held-note` not there | Passed, also without holding back |
| The new server case | Failed | Passed |

**The second sighting** (`test_a_model_whose_files_changed_is_not_shown_as_operating`) comes from the same lines. On the development server it failed as written, with the reading of the report (`True == None`). The policy of that moment says: passes held, no field evidence, evaluation not known because the files are being read. Nothing in those files could take this hold away.

**The rule now**, in `home_summary.py`: the function `_held_without_evaluation` and its use in `summarize`.

- The policy is kept while the files are read.
- A hold with a reason of its own is told at once: a missed defect, an overdue check, a drift, a changed region, a missing good label, a model without evidence.
- "Not known" stays where the pass would be open, or where only the stored evaluation is missing. The page could otherwise say "held" and "open" a moment later.

One claim of the R755 case changed with it (`test_home_waits_for_the_files_of_a_recorded_evaluation`). It asked for "not known" for a model whose passes are held before and after the files are read. It now asks for the hold, and as before for no criterion until the files are read.

| Field of the home row | Kind | While only the files are read, before | Now |
|---|---|---|---|
| `automaticRejectHeld` | Stop | None, **lost** | As recorded |
| `automaticPassHeld` | Hold | None, **lost** | True where a reason of its own holds. Otherwise not known |
| `latestFieldNotice` (missed defect, overdue check, the last notice of the rule) | Notice | None, **lost** | As recorded |
| `trainingHold` (why a retrained model is held) | Hold | None, **lost** | Told together with the hold |
| `passCriterion` | What the evaluation allows, may wait | None | The same |
| `passAuthority`, `passReason` | Why a pass is open, may wait | None | The same |
| `automaticPassUnknown` | The mark of "not known" | True | True only where no hold is told |

`latestInputNotice`, `ledgerLoss`, `copyFolderHold` and all counts are read elsewhere and were never lost.

**Can a kept answer carry the None on?** No, but the point is real. After the merge of 9655fc8228 the start page keeps an answer while no file of the project changes, for up to 60 to 120 s. The end of the reading changes no file, so a kept "not known" would be handed on. Two places prevent it. The merged work keeps no answer while a list waits for model files (`listed_files.waits()`). `summarize` also keeps none that has no policy, and I extended that to an answer that waits for the files (`if facts is None or awaited`), because my repair keeps the policy.

Measured with files left alone for long: both cases passed 3 of 3. With both lines removed both cases are red, which shows that the answer would be kept. With only my line removed they still passed, so the merged line is enough in these cases. Mine covers a second look that fails when no reading is under way. That situation on its own was not shown red.

**Still open, not changed:** where `run_policy` itself raises `NotKnownYet` (the evaluation of a detection, segmentation or anomaly model is being made), there are no facts at all. `automaticPassHeld` is then "not known" and `latestFieldNotice` is missing until that job ends. The notice belongs to a rule whose cut-off comes from this very evaluation, so it needs more than this function. It was so before the first round, and `test_a_kept_evaluation_is_awaited_and_not_made_again` asks for "not known" there. The reject stop exists only for classification.

## 12. The case beside R781

See section 11.

## 13. The summary of the decisions

The case writes 10,000 records straight into the ledger, past the index, and starts no server, so nothing reads them behind the pages. A request reads some itself, for 4 s at most, and then says that the records are being prepared (503 `records_preparing`). That is right: the figures would be incomplete.

On the hosted machine the whole case took 5.97 s including those 4 s. The records were not ready when it ended, so the log does not say how long they would have needed. With the help of a request cut to .3 s on the development server the old case fails with the same 503, and the new one passes. On the final hosted run the repaired case passed in 6.38 s in all, which suggests that well under a second was missing after the 4 s there.

The case now asks once and accepts the answer or exactly this 503. It then does what the running server does behind the pages, until the records are read. After that a single request has to give the exact figures.

## 14. R790 · the folder that is exchanged under a running server

Measured on the development server, load 25 to 36, on the joint head a0a14abe4e and on this branch with that head merged.

**Cause.** `put_back` waits for the inspection workers only. The server's rounds write in the folder as well. In 40 exchanges with a record of who has files open, 3 failed. In all 3 the notice loop (`InspectionWebhook`) was in the middle of a write when the folder was moved, so the ledger's open journal was copied along. The new reader began to roll it back, and the old connection, which knows its journal only by the path, deleted it there. SQLite then says "disk I/O error" (`SQLITE_IOERR_DELETE_NOENT`), the comparison breaks off, and the request gets 503 `upgrade_check_failed`.

Made on purpose, with a writer that ends 0 to 57 ms after the exchange: the old case met the 503 at up to 16 of 20 moments, the repaired one at none of 20.

**Is it a product fault? No: the project does not stay at 503.**

- *A later request ends it.* In all 3 failed exchanges the same request was answered 5.15 to 5.28 s after the exchange. In the runs made on purpose the project came back every time. A failed comparison is made again 5 s later at the earliest (`carried.RETRY_SECONDS`).
- *Nobody has to ask.* The follow-up loop makes the comparison again. The new case `test_a_comparison_that_broke_off_once_is_made_again_without_a_request` breaks one comparison off, gets the 503, sends nothing more, and waits until the project is compared. The second comparison began about 6 s after the first.
- *A restart is not needed.* None was made in any of these runs.
- By reading only: after two failures in a row the project counts as not started, and the same loop starts it again. The manual says what else follows from two failures in a row: its passes become a re-check and receivers are corrected. That was not seen in any run.

The new case passes before and after the repair, because the product was right. It is red when the step of the loop that compares again is taken out. With only one of its two conditions removed (`_failed`) it stays green, because the project is also noted in `_behind`.

**Repair.** Only the case file. `put_back` moves the folder when no thread has a database below it open, looks again after the move, and moves it back and waits if one was opened in between. The claim of the case is unchanged. `carried.py` and every other product file are untouched.

**Rate.** The whole file, 20 times, four at a time: joint head 18 green and 2 red (always this case), this branch 20 green (9 cases each, 180 passed). The two red runs in a row that were reported are more than this rate suggests. The line and the log are the same, but I did not have those runs. I did not look for the join that matters: 12 green runs on the older heads do not differ reliably from 2 red of 20.

**What stays true for a customer.** A folder that is exchanged while the server runs can meet the same moment, and a copy taken during a write contains that write's open journal. If the old connection deletes this journal before it is rolled back, the copy can keep half a write. That was not seen here and is by reading only. Nothing of the kind can happen while the service is stopped, and the manual asks for that when a backup is taken.

## 15. R797 and R800 · an inspection file that is only being written

Measured on the development server. "Before" is the joint head a907586cb1, "after" is this branch with 7eaebbeef7 merged.

**Cause, one for both.** While a connection commits, SQLite locks the inspection file for a few milliseconds. `carried.follows` answered `inspection_unavailable` to whoever asked in that moment, the same word as for a file that is lost. Three places acted on it: the notice that is being sent, the comparison of the copies, and the correction of notices that were sent.

| | R797 | R800 |
|---|---|---|
| What the case saw | Two held photos after the restore instead of one | The copy of a passed photo in the 재검 folder |
| What had happened | The first notice of a photo that had just been passed was 재검. 합격 followed 1.2 to 1.3 s later. The backup was made in between | The comparison took the copy out of the pass folder while the file was locked and put it back when the lock was gone, .3 to .4 s after the case looked |
| Untrue for the customer | Yes. The receiver read "이 사진의 검사 파일이 없거나 읽을 수 없어 합격으로 두지 않습니다. 부품을 새로 검사하거나 서버 관리자에게 백업 복원을 요청하십시오." Nothing was wrong with the file | The sentence on the first page was right in every run: it never called the project damaged. The folder was wrong for that moment. The receiver heard nothing |
| Trace | 2 of 28 first notices were 재검, both with the only reason `inspection_unavailable` | `_carry_out` → `_compare_due` → `_compare_passes` → `_compare` queued the move in 9 of 13 traced runs |

The two held photos themselves were true. The restored server knew only 재검 for that photo, so it holds the pass until a person decides, and the page says so. What was untrue is the notice before the backup.

**Repair (product).** The test files' existing cases are unchanged.

- *One function says what busy is:* `record_wait.busy`, the database's own answers "busy" and "locked". A missing file, a file that is no database and one that does not open are not busy and act at once, as before.
- *A first notice waits.* It is asked again after 5 s, like that of a project that is being changed. Nothing is told as a pass that was not read.
- *A pass that was told, and its copy, stay.*
- *Until three looks in a row have met a writer and the first of them is 10 s old* (`unstarted.BUSY_LOOKS`, `BUSY_SECONDS`), counted for each photo over all paths together. Looks less than 1 s apart count once. A look at the same photo that finds the file free ends the count, a retry does not. So two writers an hour apart end no pass. After the limit the pass is taken back as before.
- *Such a photo is looked at again in every round*, by the copies and by the correction of notices. Without this the next look would have come with the turn of all copies (60 s, longer in a large project). If the ledger is locked when these photos are asked for, that is written to the log and the round of the project goes on.
- *A person's reject acts at once*, as before.

| During the busy time | Before | Now, up to the limit | After the limit |
|---|---|---|---|
| Receiver, first notice | 재검 with the sentence above | Nothing yet | 재검, as before |
| Receiver, pass already told | Nothing in the traced runs | Nothing | 재검, then 합격 when the file is free |
| Copy | 재검 folder, then back | Pass folder | 재검 folder, then back |

**How often each path looks at one photo.** The file was kept locked, with the product's own intervals:

| Path | Next look | Pass taken back after the first look | Measured |
|---|---|---|---|
| First notice | 5 s, at the next pass of the sender | At its third look, 10 to 15 s | 재검 told 12.4 s after the lock |
| Told pass, correction of the notice | 2 s | 10 to 12 s | 재검 told 12.9 s after the lock |
| Copy in the pass folder | First look with the turn of all copies, 60 s. Then 5 s | 10 to 15 s, and at most one round for the move | Out 15.2 and 15.3 s after the lock with a receiver. Without one the first look came after 54.7 s and the copy was out 65.6 s after the lock |

So a pass stands at most about 15 s after the first look that could not confirm it. Counted from the start of the lock it is about 75 s for a copy without a receiver. The 60 s before the first look are not new: a file that is lost is noticed no earlier. When the file was free again the copy was back after .4 to .7 s.

**Rate.**

| | Before | After |
|---|---|---|
| R797 | 4 red of 40, load about 25 | 84 of 84 green, 22 of them on the final version, load 23 to 33 |
| R800 | 8 red of 60, load about 25 | 91 of 91 green, 25 of them on the final version, load 23 to 33 |

**New cases** in `test_unreadable_files_2026_12_24.py`: two looks that met a writer an hour apart move no copy and tell nobody anything, and the third does; the first notice waits; a file that is busy at every look, with pauses between, ends at the limit; a photo that met a writer is looked at in every round; a lost file and one that is no database are taken for lost at once.

**What stays.** After the limit the receiver still reads the sentence of a lost file, also when the file is only locked for that long. While a file is busy, another reason that would end the pass is not looked at, so such a reason can act up to about 15 s later. A person's reject is excepted.

## 16. R804 · the second of two told passes

**Not the fault of section 15.** The case makes the comparison of a project fail on purpose. The project then counts as not started, no pass of it stands, and both receivers have to hear 재검: `heard == [["재검"], ["재검"]]`. A red run shows one 재검 and one empty list, in either order. The empty list is a notice that had not arrived yet.

Measured in 38 runs, load 23 to 35: every 재검 carried the reason `pass_unconfirmed`, which `decision_records._published` gives while the settings count as lost. The busy answer and `inspection_unavailable` were not met once. In 25 of these runs the case was held open at the moment it looks. In 3 of them the second notice was still missing and came 4.1 to 4.3 s later, while the comparison went on failing.

**Repair (case).** It waited for the folder of one photo and then read both receivers once. Now it waits, while the comparison still fails, until each has heard something new, whatever that is. The last check is unchanged, so a 합격 or a second notice is still red.

**Rate.** Before, by the coordinator: 1 red of 6 on a0a14abe4e, none of 6 on each of two newer heads. After: 32 of 32 green, load 24 to 33. With a wrong word in the last check it is red (1 of 1).

## 17. R798 · the history that goes while it is open

**Cause (product).** The page of the decision records reads the day and the list again in the background, when the window gets the focus and at intervals. One failed answer was enough to take the table away, and with it the open history, the photo and the words being typed. The focus had no button to return to. The red run ends with exactly that: `toBeFocused`, "element(s) not found".

**Repair (product).** What was read stays. The failure is told above it, with "아래에는 마지막으로 읽은 결정 기록을 표시합니다." Whoever has lost the right to the project (403, 404) still sees nothing of it.

**Rate.** The failure is forced in the new case `web/e2e-http/records-stay.spec.ts`: old page red 1 of 1, new page green 7 of 7. How often a background read fails by itself in the rehearsal I did not measure.

## 18. R801 · a ledger that does not open once

**What was found.** The page of the operation trends has the ledger open and, while its index is not complete, opens it a second time to help. If this second opening failed once, the page ended with 503 `record_file_unreadable`, whose sentence asks for a backup to be put back. The records were in order.

**Repair (product).** The help that did not open is tried again while the page waits. Only if it never opened is that error told.

**What I could not show.** Why the opening failed in the rehearsal. Its log is no longer there. About 70,000 openings beside commits and rollbacks gave only "locked". With no file number left the same words appear, but I have no proof that this was the case there. The one line of the log had no failed request beside it, which points to the background fill. That one tries again after 5 s, so probably no page said anything untrue.

**Rate.** The failure is forced in the new case in `test_list_waits_2026_12_30.py`: with the old product the variant "once" is red, with the new one it is green.

## 19. The pair of cases about reads of the assistant

**Cause.** Two files changed while only reads were asked. `resource_leases` belongs to the maintenance round of a neighbour's server, and no read writes a row there. The account file followed the clock of the session (R664).

**Repair: none new.** Both were repaired earlier: each case has its own stores (`58f9367142`, on the joint head with `e27fa3b655`), and the clock of the session stands still.

**Rate.** Before I looked further 10 of 10 green. On this branch the whole file has 18 passed in its order, 18 reversed, and 30 with the neighbour `test_a_lost_evaluation_starts_one_job` before it.

## What a reader should try

- **R798:** the second page of the records while the background read fails. A failed read after the words of the search were changed: the old list must not stand under the new words. A project that is removed while its history is open.
- **R801:** a ledger that is really damaged, met by the help first: the page must still ask for the backup. A disk with no file number left for longer than the page waits.
- **R797, R800:** a person's reject while the file is being written. Two writers with a free moment between that nobody looks at. A restart during the busy time: the count begins again. A project without a receiver.
- **A:** a job that fails, not only one that ends well, between the look and the lock. Two pages that ask for different models at that moment. A prediction asked while the evaluation is being cancelled.
- **B:** a ledger overwritten in place, with the same file identity. It is noticed only by its tables, and a lost setting is noticed one round late. An upgrade that adds a table must not drop the memory.
- **C:** the doctor under another account, whose own service manager says "inactive". A collector started by hand that cannot write its status. A status file that cannot be read for longer than 2 s.
- **D:** a run whose first act was stored and whose second meets the comparison. A write that the server refuses with 503 after it had stored part of it: the sentence would then be wrong. By reading there is none, because these two codes are given before anything is stored.
- **E:** a gateway that is just starting and has written no status yet. An old status together with a service that is `deactivating`. A PLC that accepts one connection, with the doctor run twice at once.

## Checks

Product code of the final state: `d1cd2a8c8a`. After it only a test file of the line PC changed (`f6d80a5c12`), then this report.

| Check | Where, on which commit | Passed | Failed | Expected failures | Skipped |
|---|---|---|---|---|---|
| 219 backend files, every one that uses what I changed | Hosted, `d1cd2a8c8a` | 10,689 | 9 | 95 | 43 |
| The withheld files, in four parts | Development server, `d1cd2a8c8a` | 41 | 0 | 2 | 0 |
| Line PC on Linux, whole | Hosted, `f6d80a5c12` | 1,185 | 0 | 0 | 74 |
| The repaired file and four neighbours (`test_doctor.py`, `test_windows.py`, `test_mqtt_output.py`, `test_review_commission_2026_12_19.py`) | Development server, `f6d80a5c12` | 228 | 0 | 0 | 13 |
| Web: types, lint, unit tests, build | Hosted, `d1cd2a8c8a` | 3,911 | 0 | 12 | 0 |
| 44 http specs | Hosted, `f6d80a5c12` | 185 | 1 | 0 | 2 |
| 7 team specs | Hosted, `f6d80a5c12` | 8 | 0 | 0 | 0 |

**The nine failed backend cases do not come from this branch.** I ran them on the development server on `d1cd2a8c8a`, and again with the backend product files of this branch put back to 9655fc8228. Both times the same nine failed and the 48 other cases run with them passed. They fail every time, so they are not unsteady. I repaired none of them.

- `backend/tests/test_crosscheck_lineorig_round2_2026_12_22.py::test_remove_with_open_second_check` and `backend/tests/test_team_assistant.py::test_controls_and_scope`: the answer of a project removal has three new fields (`correctionIds`, `correctionMessage`, `undeliveredCorrections`) and these two cases still compare it with the old set. The cases need the new fields.
- `backend/tests/test_unreadable_files_2026_12_24.py::test_an_inspection_file_that_does_not_open_is_waited_for_one_round[no_right]`, `[a_folder]` and `[closed_place]`, and `::test_a_file_that_opens_in_the_next_round_moves_nothing`: the pass file leaves the pass folder in the first round. The cases ask for one round of waiting. Whether the product or the cases are right has to be decided.
- `backend/tests/test_unreadable_files_2026_12_24.py::test_one_project_keeps_no_page_from_everybody[inspection-at a start]`: the notice that the case expects is not among the stopped projects of the start page. Cause not looked for.
- `backend/tests/test_one_project_stops_no_start_2026_12_23.py::test_no_pass_leaves_in_any_round_before_the_last_step_of_the_start`: it waits 30 s in vain. Cause not looked for.
- `backend/tests/test_review_verdict_third_2026_12_19.py::test_rv3_5_a_watch_copy_of_a_photo_rejected_during_the_backup_leaves_the_pass_folder_after_the_restore`: the pass folder is empty before the restore already, so the set-up of the case no longer comes about. Cause not looked for.

Six of the nine had already failed in an earlier hosted run of another state (`e340d4a507`): all but the two of the removal and `test_a_file_that_opens_in_the_next_round_moves_nothing`.

**The failed http case is a fault of the case and depends on what ran before it.** `web/e2e-http/data-write-conflicts.spec.ts:105`, "삭제 확인 중 바뀐 프로젝트 이름과 수량을 다시 보여 준다". The start page shows five projects, those in operation first. In that part of the run `calibration.spec.ts` had left many of them, and the new project was behind "프로젝트 모두 보기 (22개)". On the development server it passed 15 of 15 alone and 3 of 3 with its whole file, and failed 1 of 1 after `calibration.spec.ts`, where the page showed exactly this. Not repaired, because it is not one of the cases of this task. Proposed: the case types the name into "이름으로 찾기" when that field is there.

**Not run:** the hosted Windows jobs (cases 5 and 8, finding E), the whole backend suite, and the http and team specs outside the two lists. No screen changed, so there are no captures.

### After R790

The joint head a0a14abe4e is merged into this branch. On top of it only the file of case 14 changed (`872722b3cc`).

| Check | Where, on which commit | Passed | Failed | Expected failures | Skipped |
|---|---|---|---|---|---|
| 220 backend files, those above and the one of case 14 | Hosted, `872722b3cc`, in two runs | 10,789 | 7 | 122 | 32 |

The first run left 17 files out, because two names in my list had run together, and the second run made up for them (380 passed, 5 expected failures, 2 skipped).

The seven are seven of the nine above. The two of the project removal are green since the merge. Not repeated on the merged head: the withheld files, line, web, http and team.

### After R797, R800 and R804

7eaebbeef7 is merged into this branch. The last product and test change is `3022c4ded9`.

| Check | Where, on which commit | Passed | Failed | Expected failures | Skipped |
|---|---|---|---|---|---|
| 201 backend files, every one that uses what I changed | Hosted, `3022c4ded9` | 9,020 | 3 | 59 | 34 |
| The withheld file | Development server, `3022c4ded9` | 3 | 0 | 8 | 0 |
| The 8 cases of a busy or lost inspection, three times at once | Development server, `3022c4ded9` | 24 | 0 | 0 | 0 |
| The file of the R804 case, whole | Development server, `4c54029e5d` | 37 | 0 | 3 | 0 |

**The three failed cases do not come from this repair.**

- `backend/tests/test_release_lock_exits.py::test_the_lock_is_the_last_condition_and_is_about_the_models_own_pass_only`: the exit is `completion_signal` where the case expects `release`.
- `backend/tests/test_stored_values_2026_12_26.py::test_damaged_photos_and_records_between_readable_neighbours`: `inspection.failed` meets a stored list where it expects a word and ends with `TypeError: unhashable type: 'list'`. A page with such a damaged record is then not given, so this one looks like a fault of the product.
- `backend/tests/test_review_verdict_third_2026_12_19.py::test_rv3_5_a_watch_copy_of_a_photo_rejected_during_the_backup_leaves_the_pass_folder_after_the_restore`: known, see above.

I ran the first two on the development server with my product changes and again with `backend/api` put back to 7eaebbeef7. Both failed both times with the same messages. I repaired neither.

**The hosted customer life**, run 52946015352, on `5414225d97` (the product of `3022c4ded9`). FAILED lines counted in the whole logs. The summary of the tool shows only a part of them:

| Job | FAILED lines | What they are |
|---|---|---|
| ubuntu-22.04, A | 55 | All about the correction warning |
| ubuntu-24.04, A | 55 | The same 55 |
| ubuntu-22.04, B | 8 | The correction warning of photos 1 to 8 |
| ubuntu-22.04, C | 3 | The automatic return in the step `port` |
| ubuntu-24.04, C | 4 | The same three and `kill-install: missing recovery command in journal` |

I compared them line by line with four other full runs of the same day (52916445976, 52922155484, 52933930065, 52935483223). They have the same lines in every job, except the last one, which only this run has.

**The line that only this run has.** The case ends an update by force, starts the service, waits 4 s and looks once in the journal for the command that returns to the old version. That text is written by the first step of the start (`deploy/require-data`, `deploy/prepared.py`), with the standard library only and before any file of this repair is loaded, and this branch changes nothing in `deploy` or `scripts`. The return that followed worked: the old version ran again, with 5 projects and 6 rows. The step stands in 33 kept logs and the line is missing in this one alone. So the line is unsteady and not from this repair. Why it was missing is not shown, because the journal is not kept: it may have been written after the 4 s, or the journal may not have counted a process that ended at once to the service. The case is not repaired. Proposed: it waits until the text is there, with a limit.
