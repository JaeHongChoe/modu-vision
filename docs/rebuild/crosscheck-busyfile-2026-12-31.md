# Reading the busy inspection repair · 2026-12-31
Not signed. An older model pass remained good at the receiver after 300 s of busy checks. Independent stops also waited.
Scope is the six product files of ba09f0525f on 78a5c29e06. Locations below refer to the merged tree.

| Finding | Input and result on the development server | Expected |
|---|---|---|
| BF1 MAJOR | `pass_stops.py:306–309,382–389,909–945`. Close the release, return a drift hold or add an unlinked reject. With the file free, publication answers that stop. Locked, the notice and folder both stay 합격 until 10 s and the receiver then hears inspection_unavailable. | Apply the independent stop in the same turn. |
| BF2 MAJOR | `pass_stops.py:345–347,398–403,519–528`, `notice_follow.py:684`. A valid older model record lacks passBasis. Its first read in _kept raises busy before follows. It becomes UNREADABLE, with no count. At 0, 5, 10, 60 and 300 s follow leaves the receiver on 합격 while the folder ends on 재검. | Track the busy inspection and correct the receiver at 10 s. This older path predates the patch. |
| BF3 MEDIUM | `unstarted.py:695–721`, `live_copies.py:5951–5973`. A decision disappears after a busy look. Even after correction and retry at 300 s its key stays scheduled. See idle cost below. | Stop scheduling vanished photos. |
| BF4 MEDIUM | `pass_stops.py:604`, `notice_follow.py:645–652`. Long intermittent contention on a running watch alternated 15 rechecks and 15 passes for one earlier photo. | Decide whether to require stable recovery before announcing another pass. The current rule itself allows this sequence. |
| BF5 MAJOR | `notice_follow.py:339–340,416–433`. With orientation checking active and 5,000 told rows, follow omits the busy IDs. The copy switched to 재검 but the receiver still held 합격 at 20 s despite ≥3 looks. Turning checking off corrected it on the next turn. | Ask busy IDs alongside each page, including during orientation checks. |
| BF6 MAJOR | `pass_stops.py:602–604`, `unstarted.py:716–721`. A delayed reader clears a newer first look. At 0, 5, 10 the receiver still holds 합격 and only gets 재검 at 15. | Retain observations newer than the read and correct at 10. |

## 1. When a pass ends

`carried.py:2062–2086` reads a separate file with zero timeout. The callback records the busy run locally.
Only a call to `Stops.momentary` on that object records a busy photo globally (`pass_stops.py:300–321`).
At the first look with **both** elapsed time ≥10 s and count ≥3 the grace ends. The observation time is
when momentary asks, potentially later than the SQLite error. There is no upper wall-clock bound.
A slow project, a stopped loop, a locked ledger, earlier deliveries or failed transport can all extend the time.
The decision to stop, moving a file and successful delivery are separate events.

| Path | Ideal seconds from that path's first busy look, isolated |
|---|---|
| First notice | 0, 5, 10. No send until 10, then 재검. Due is set 5 s after each attempt, with dispatcher polling on top (`decision_records.py:63,3559–3568,3692`). |
| Copy already given | 0, 5, 10. The short list precedes the 60 s retry gate (`live_copies.py:5946–5975`). The sleep is 5 s **plus** a serial sweep (`carried.py:111,3665–3691`). Settlement can wait another 10 s and leave work running. |
| Previously told pass | 0, 2, 4, 6, 8, 10 on idle slow rounds with a hook (`notice_follow.py:355–367,381–400`). Recheck is queued on that turn. A pending outbox row has its own schedule. |
| Decision list or line | 0 s grace for a new answer. The list uses reason directly (`decision_records.py:2199–2203`). A line record skips inspection_there. Neither adds a busy look. A request alone promises no eventual correction of a past notice. |

With continuous busy readings in time order, the shared counter never delays any one path's threshold.
Greedy acceptance of the first timestamp ≥1 s after the last accepted one maximizes the count. Two turns
0.9 s apart count once in each pair spaced 5 s apart. Ignored looks do not move the last timestamp,
and still test the age. Each output must itself look again. With a different phase and ideal delivery,
the next turn after age 10 is less than 5 s later for copies or a pending first notice, less than 2 s for
ordinary follow. A readable look at the same pass can erase the streak even if it was a page request.

Development server, mvr, starting load 22.65. Five cases passed with a second connection holding
BEGIN EXCLUSIVE, one optional CPU measurement skipped. Seconds above are controlled monotonic
times for the counter, with actual ledger, folder and transport-boundary assertions. First delivery
also checks the real due timestamp. A restart of the counter at 9 gave withdrawal at 19.

Separate real-time samples with both default service loops, one photo, no time substitution,
development server mvr. First notice at **10.76 s**, copy in review at **14.82 s** (load 26.69 → 26.92).
Already told pass corrected at **11.12 s**, copy at **12.80 s** (29.06 → 28.99).
Polling resolution 50 ms. Incidental inspection waits capped at 200 ms, comparison timeout still zero.
Repeat mvr sample, first notice **10.69 s** and copy **14.74 s** (load 34.05 → 32.91),
previously told correction **11.19 s** and copy **13.36 s** (31.46 → 30.42).
These are individual observations, not maxima.

## 2. Which non-passes get through

**A refuted for a stable record.** `decision_records.py:3059–3071` asks current_answer exclusively
for source api. The ledger is read again at 3121. `pass_stops.py:340–341,378–390,909–910`
makes the first record a LINE and restricts inspection_there to PHOTO. Even a line decision with
a source inspection is a LINE. A former repeat can be stopped earlier. A refusal when answering
a resend is also distinct from current_answer (`line_inference.py:1124–1141`).
The new return at 3163 would swallow a non-pass injected into a PHOTO by a stub of _answered.
That stub would violate its contract. Replacing the ledger row with a different source between
reads would also require changing the identity, outside an ordinary decision update.

The line test makes the first answer unknown at the first_answer boundary with the release opened,
then compares the real current answer, webhook payload and HTTP resend while another connection
writes an inspection. The other cases start with a delivered pass. A reject or undo on that same
photo must commit before the exclusive writer starts. A reject of the same picture elsewhere
exercises the separate check at `pass_stops.py:309,837–874`. Lost settings use the start's loss
decision at `pass_stops.py:1099–1114`, upstream of inspection_there. All four and the line control delivered a non-pass on the first turn. The drift hold, release lock
and unlinked reject controls instead reproduced BF1.

## 3. What the busy stop hides

Order is `pass_stops.py:904–948`, ordinary first-match evaluation at 378–395. “Waits” below means
the given PHOTO pass can stand through the grace despite that ground. This applies to the comparison
itself. Direct actions that change the record or queue a move have their own paths.

* **ledger_agrees** waits. The version comparison needs the file. An inconclusive history,
  missing ledger pass or second person's hold can be read from the ledger (634–674), though
  show_verdict and pass_held already intercept several such cases before the stop list.
* **actions_read** needs the inspection's history for a ledger-only question. An open photo
  can already supply the unread flag (645–659). **basis** can test absence on the supplied
  facts, but legacy automatic records try to fetch it before this list (345–347, 509–544).
* **unlinked_reject** waits even with an unmatched reject in the ledger. **rejected_elsewhere**
  can use the ledger and pixel identity. It is asked separately by momentary, so an actual
  conflicting or deleted reject does not wait. A reject with no known picture is outside that check.
* **settings**, **inspection_region**, **model_files**, **change_watch**, **stored_evaluation**,
  **region_evaluated**, **field_evidence**, **release**, **completion_signal** can all stop
  an automatic pass using the saved basis and intake, catalogue, model files, watch, evidence or
  release setting alone (696–835, 877–885). All wait behind a busy inspection. A temporarily
  silent watch or recount can also grant its own wait. Changed settings and lost settings differ.
* **line_basis**, **line**, **being_written**, **line_offered** use line facts without the photo's
  inspection. They never follow a busy inspection stop in the same ordinary record check.

## 4. Entry lifetime

**B confirmed by inspection.** `unstarted.py:695–721` never expires an entry, even at the
limit. A busy pass still needs a later check for recovery. Permanent loss also keeps the entry.
Only `pass_stops.py:602–605` clears one photo when a look reaches inspection_there and the result
is anything except UNAVAILABLE, including BEHIND. Merely archiving does not mean deletion.
A deleted inspection is treated as readable on its next applicable check (614–615,
`inspection.py:180–181`). A non-pass, removed row, or earlier stop bypasses this cleanup.
Project removal drops the folder from enumeration but does not clear the process dictionary.
`unstarted.forget` clears projects under the service root on start. No periodic pruning.

An idle project with stale keys pays to enumerate them, read settings and query copies on every
eligible retry, and for an extra lookup on normal notice rounds with a hook. No receiver means
no notice lookup (`notice_follow.py:348–358`). With no told rows or queued work there need not
be a notice round at all. CPU sampling uses default periods and a hook with one unrelated told
review, absent stale rows, no requests, in-process application, process CPU across all threads.

Development server mvr, one 120 s sample per size (`MEASURE_BUSY_IDLE=1`, one passed).
In order of 0, 1, 100 and 5,000 keys the process used **0.944, 1.006, 1.051 and 1.375 CPU s**
(0.79%, 0.84%, 0.88%, 1.15% of one core). All four had 24 copy-loop calls to busy_photos.
Notice calls numbered 60, 60, 59, 60. One-minute loads at sample boundaries were
26.16 → 24.46 → 26.54 → 35.13 → 34.19. The largest sample used 0.431 CPU s more
than baseline. Load varied. No confidence interval or estimate for a large matching ledger.

## 5. Alternation

There is no damping after recovery. A readable pass resets the counter, an unreadable stretch
that reaches the threshold changes the verdict, and the next readable comparison can restore it.
The cases schedule 60 notice turns at 5 s intervals in 300 logical seconds. The writer is a second
SQLite connection, also for the run that has a live folder watch. A running watch is not in itself
evidence that SQLite refused any particular read. These are controlled schedules, not an estimate
of normal lock durations or an upper bound on notice volume. Counts exclude the initial pass.

Development server mvr at starting loads 23.94 before and 30.96 after. In each 20 s cycle with
only the first turn busy, **30 → 0** notices. With the first three turns busy on the running watch,
**30 → 30**, each time 15 pairs of 재검 and 합격. Continuous exclusive lock gave **1 → 1** recheck,
with a pass on the first free look at second 300 on both builds. An unlocked interval with no lookup
does not itself reset anything.

## 6. Orientation checks and drift

**C refuted as a regression.** During orientation checking, `live_copies.py:1719–1735` asks
`but` under `but_for_the_check`, assuming unresolved orientations are upright. A non-pass there
returns directly. Only a pass there needs the ordinary `stops` answer to distinguish a pass from
an orientation-only hold. Thus the object remembering a busy read is `but`. The same choice is
made in _asked_again after a listed copy changed between comparison and write (1814–1848).
Drift silence uses the same state and project silent-round count in either object
(`drift_watch.py:356–365`). The notice path during orientation has its own separate query (BF5).
The drift tests on both builds kept the file and notice on the first silence and changed both
on the second, with and without an orientation check.

## 7. Service lifetime

The server owns the delivery and follow-up threads (`backend/main.py:354–360,395–407`).
An inspection runs in a thread of that process (`inspection.py:310–332`), sharing memory with
requests and the movers. The worker's writes and ordinary pass questions are not themselves
counter increments. Delivery calls follow and publication, and a copy comparison can call
momentary, including one started by a request or at service start. The upgrade comparison uses
a client without server loops (`backend/upgrade_comparison.py:488–505,1192`). Delivery and copy
settlement additionally refuse that mode (`decision_records.py:2786`, `live_copies.py:221–225,5540`).
A restore invalidates derived marks for a new start (`backend/team_restore.py:705–720`).
Neither offline tool maintains a second live counter for a receiver.

Each start clears the root (`inspection.py:831–837`). From its next eligible look the same
10 s and three observations apply anew. During startup, separate unconfirmed-project and
restore safeguards can withdraw earlier. There is no cumulative deadline across starts.
The test exercises the real forget call, not a second server on shared data.

## 8. Threads

`unstarted.py:702–721` serializes increments, list creation and the pop. A missing key before
taking the guard can simply mean the clear ran first. Two clearing threads cannot cause KeyError.
But the pop has no observation version. Moving the initial dictionary lookup into the lock alone
would still let a previously successful reader erase a newer failure. The test pauses a decision-list
reader after its connection closes and before not_busy, then takes the first busy look in delivery.
The Stops instances in the three comparison callers are local (`decision_records.py:3148`,
`notice_follow.py:622`, `live_copies.py:1759–1762,1841`). Reusing one on the same photo
reuses the answer, including across the threshold. I found no sharing of a momentary cache
between those threads. Distinct checks at least one second apart count separately by design.

## 9. Author cases

`test_unreadable_files_2026_12_24.py:630–749` adds six nodes and removes no assertion.
Several depend directly on new internals. Failure on an older build for a missing attribute alone
does not prove a wrong verdict. `test_crosscheck_join_recheck_4_2026_12_24.py:325–359`
adds only a 30 s wait on both lengths while rebuild still fails. The sliced histories must still equal
`[["재검"], ["재검"]]`. A second receiver getting 합격 satisfies the wait and fails the comparison,
as does an extra notice before the snapshot. Later arrivals are outside both old and new assertions.
No mutation of an existing test. A single before/after run cannot establish the author's repetition rates.

Before control, mvr at load 23.94, 78a5c29e06 backend API extracted in a temporary directory,
same tests, other backend sources unchanged. 5 passed, 6 failed, 1 expected failure (BF4),
117 deselected, 0 skipped. R804 and both brief drift cases passed. Exact failures and causes follow.

* `backend/tests/test_unreadable_files_2026_12_24.py::test_a_notice_waits_while_the_inspection_is_being_written` returned a notice immediately.
* `backend/tests/test_unreadable_files_2026_12_24.py::test_a_photo_met_while_it_was_written_is_looked_at_in_every_round` moved the copy immediately.
* `backend/tests/test_unreadable_files_2026_12_24.py::test_a_file_that_is_being_written_ends_no_pass_until_that_lasts` lacked LOOK_APART.
* `backend/tests/test_unreadable_files_2026_12_24.py::test_the_limit_of_a_busy_file_is_not_started_again_by_a_retry` lacked BUSY_SECONDS.
* `backend/tests/test_unreadable_files_2026_12_24.py::test_a_lost_or_damaged_file_is_not_taken_for_a_busy_one[no file]` lacked _busy after the correct recheck.
* `backend/tests/test_unreadable_files_2026_12_24.py::test_a_lost_or_damaged_file_is_not_taken_for_a_busy_one[no database]` likewise.

## 10. Changes versus the integration head

* `carried.py:2045,2083` adds an optional callback only for the busy OperationalError path.
  Missing files, symlinks, unreadable runs and non-databases do not set it.
* `pass_stops.py:234,300–321,597–626` records that source of UNAVAILABLE and reuses a per-pass
  decision. `unstarted.py:67–69,82,289,695–721` adds the process counter and list.
* `decision_records.py:3163` defers a notice. `notice_follow.py:355–358` adds matching told IDs to
  the ordinary round. The orientation branch was not changed.
* `live_copies.py:1789,1842–1848,5946–5973` uses the answering object, rechecks a changed
  copy, and compares busy IDs before the usual gate. A just-listed receipt is expressly excluded
  from the ordinary grace check. No schema, on-disk counter, new thread or new reason text.

### Controls refined during verification

The first full reader run (mvr, load 30.96) had 20 passed, 6 expected failures, 1 skipped and
two strict unexpected passes. Both repeated with `-p no:mv_free_apps` (load 22.59, 2 failed).
`backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_no_more_work_after_undo`
reads the photo for its revision while free. This clears the entry and is now a positive control.
The disappearance case separately removes a decision without a successful photo read.
`backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_notice_while_orientation_check_runs`
used 1,000 rows, which the initial 200-row steps traversed within the sample. The larger
case uses 5,000 to put the first photo outside the remaining pages for the full observation.

### Final reader run

Development server mvr, test head ebf7ea64a, starting load 30.02. Whole
`backend/tests/test_crosscheck_busyfile_2026_12_31.py` had 21 passed, 0 failed,
8 strict expected failures (three BF1 and one apiece BF2–BF6), 1 skipped (idle sample already
run separately). All six findings reproduced. The two comparison runs used unchanged product files.

The whole `backend/tests/test_unreadable_files_2026_12_24.py` passed on mvr, 59 passed,
0 failed, 0 skipped, 0 expected failures, starting load 33.57. This includes all six red controls above.

The whole `backend/tests/test_crosscheck_join_recheck_4_2026_12_24.py` had 37 passed,
3 expected failures, 0 failed and 0 skipped on mvr at starting load 30.28. R804 passed on both builds.
Across the three full files on the repaired build this is 117 passed, 11 expected failures,
1 optional skip, 0 failed. The idle run adds one pass. Only report text changed after the final
test code. No product file, script or existing test changed in this review.

### Limits and cleanup

No whole backend suite, hosted run, UI, GPU, external delivery, actual offline upgrade, restore or
process restart. No repetition of the author's 84 and 91 runs. The two default-thread samples used
wall time. The schedules for alternation, counter limits, stale keys and interleaving used controlled
time with actual SQLite locking. A live watch was held by an extra connection, without measuring
the frequency of contention caused by ordinary intake. CPU figures apply to absent keys.
Project removal and the other unexercised condition branches were read in code.

All mvr runs were serial. The foreground pytest processes (reader, CPU, two-node retry,
before control, final reader and two author files) exited, including their test applications.
The temporary baseline tree was removed on exit. The checkout and temp folder process list
showed zero remaining workers before `mvr --drop` removed both. No persistent listener or detached job.

## 11. Second reading · 2027-01-01

**Not signed.** A new copy can reach the pass folder while a recheck stands (BF7), and a known stop can wait for a recount (BF8).
Read `e17bd59fc82750b2594ee7ec651745ff3bbfe1b3`, including join 92
(`e17dc772a8`, author `69986eb910`). Line numbers in this section refer to that stack.
The verdict at the top of the file is for the first reading.

### Disposition

- BF1 closed for the original three conditions. The real recount blocks comparison before the conditions run, tracked separately as BF8.
- BF2 closed. The legacy pass without a basis changes at 10 s and stays on recheck through 300 s at both exits.
- BF3 closed. Even under lock, the next retry drops a vanished record and removal drops the project.
- BF4 closed for the original watch schedule. One recheck, one later pass. Recovery exceptions are BF7 and BF9.
- BF5 closed. During orientation checking the receiver now gets the correction even off the current page of 5,000 rows.
- BF6 closed. The delayed earlier read leaves the newer look intact and correction occurs at 10 s.

| New finding | Reproduction and observed effect | Expected |
|---|---|---|
| BF7 MAJOR | `pass_stops.py:295–298,400–416`, `inspection.py:3439,5096,5124,5243,5268`, `copy_verdict.py:61`. Withdraw at 10, read successfully at 11 and request another sorted copy at 12. The decision list, original copy and receiver say 재검. The inspection photo says OK and the export publishes a real file under 합격. Its receipt counts one pass. A later comparison moves the file to 재검 before the request returns. The observer reads the directory immediately after the real rename, when a receiver can already take the file. | Keep the photo and the new publication on 재검 until 21. The ten-second check in `Stops.reason` is missing from `Stops.photo`, used for both planning and the last check. |
| BF8 MAJOR | `notice_follow.py:350–351,418–419,494–512`, `field_reviews.py:345–346`. A change to 100% second checks starts a recount. Close the automatic release while it is pending. Direct publication says `automatic_pass_not_offered`, the copy moves to 재검, but five notice turns through logical second 60 leave the receiver on 합격. Completing the recount makes the next turn correct it. | Tell the receiver in the first turn. Both follow branches return before checking any independent ground when the settings changed and evidence is pending. This guard predates the join. |
| BF9 MEDIUM | `unstarted.py:726–727,769–783`, `pass_stops.py:358–366,684–688`, `decision_records.py:2210`. After withdrawal at 10 a read at 11 starts recovery. At 20 the same file is verifiably busy, either to a second photo's notice or to the decision page for the same photo. The first photo passes again at 21. A read starts the interval for the run, but a writer clears it only for the particular photo submitted to `momentary`. A page never submits one. | Under §21 and limit 41 the known interruption breaks continuous readability. With the next free read at 21, wait through 31. This needs no extra busy count for the page. |

BF7 concerns the handoff of a photo currently held for review. There is no evidence the sample
itself was defective. BF8 is a dispatch delay independent of the correctness of `Stops._first`.
The case lowers the inline threshold to zero, gives another judged photo a synthetic field assignment
and holds the background recount worker. The pending marker, change detection, copy and delivery
are real. The release switch is forced as in the ruling. The elapsed 60 s is a controlled schedule
of calls, and the wait depends on completion of the count.

### What the changed cases still prove

Against `561589b906`, every edit of the reader's file is in the author's §21 table.

- Six strict marks came off eight cases, including the three grounds of BF1. No other changes
  to the checks for BF1, BF3 (disappearing decision), BF5 or BF6.
- `test_idle_cost` line 58 now checks zero at the end of each sample. Correct for BF3.
  Keeping the original size would demand that vanished records remain scheduled. This measures
  the cost of seeding and draining stale keys. It cannot give the cost of continuously locked
  live photos. It has no initial count assertion. The author's `test_an_idle_project_keeps_no_photo`
  separately establishes a starting count of 101 and zero after one round.
- The notice and copy tests retain the busy boundary and now require a full recovery interval
  from 11 to 21. The notice also checks 20.999. The old record test adds an exact comparison
  at every look through 300. Both changes strengthen those checks under the new rule.
- `five_minutes` still freezes the five-minute history before the looks at 300, 305 and 310.
  The watch must now give exactly one correction during the run and exactly one pass afterwards.
  The old even-pair check could accept no corrections at all. The external writer cases still
  check their original intervals.

In `test_drift_join_2026_12_23.py:665–732`, the two older cases now suppress **all** objections
after the watch until an event is set. This isolates the tests of retained pictures, settings and
the restart position across pages of two. Their assertions still test those properties. Their old
premise included an independent stored evaluation refusal and required it to wait, contrary to BF1.
The new `test_what_changed_while_the_watch_is_silent_is_told_at_once_when_it_ends_the_pass`
retains the actual miss and raised threshold, disables the slow sweep and requires one immediate
correction, both queues clear, and no repeat after the watch answers.

The author's table matches `pass_stops.py:424–447,1012–1054` for ordinary passes. A busy file
leaves out the file checks and, for a legacy model record, the six checks needing its missing basis.
The ledger can still object. A silent watch leaves the stored and regional evaluations, field evidence,
other rejects and release for photos, and the write, other rejects and both release gates for the line.
Recounting only occurs on the photo path. An independent reject or release still wins. A real drift
hold and first-round silence are different answers of one condition. Two temporary objections alone
leave a pass standing. The author's matrix injects each subsequent objection into the condition list.
It exercises the decision function, without proving that the dispatcher reaches it.

### Other paths read

- R797 and R800 use the same photo key for notices and copies. Five seconds between first-notice
  retries, two between ordinary notice pages and five between copy sweeps are nominal periods.
  Work and contention add time. Three looks at least a second apart and age ≥10 s are required.
  The historical immediate return and delayed independent stops in §§15 and 20 are superseded by §21.
- R813, `decision_records.py:3235–3247`. A different non-pass reason now cancels the moment.
  A forced unknown first answer tests that branch. The ordinary examples change the stored answer or
  stop earlier. The author's controls cover a matching reason and a pass during silence. A line
  answer has no inspection file to open.
- R804, `test_crosscheck_join_recheck_4_2026_12_24.py:355–359`. Both histories must grow while
  the fault persists. A wrong second verdict or an extra notice already in either captured slice
  fails the unchanged exact comparison. It cannot detect an extra delivery after that snapshot.
- R798, `DecisionsPanel.tsx:102–132,164–187,250,360–365,416–445`. Page two keeps the same query
  key including its cursor and can keep the table and open row on a failed refresh. Changed words
  hide the list until applied. Search includes the new words in its key, and placeholder results
  are suppressed. A denied or missing project removes the table with its open row on the next
  corresponding error. The stale warning is for a failed list read. A date-only refresh failure
  with cached data silently keeps it. The operation-day hook treats a bare HTTP 404 as a legacy
  server, whereas a deleted project returns the structured `not_found`. The author's browser case
  covers a first page, draft words, 503 and 403. Page two and a submitted new search were read in code.
- R843, `compare-unseen.spec.ts:42–100,259–300`. The test still requires a completed table,
  a differing photo, an enlarged view, two panes and two overlays. It still fails with zero
  differences. Its diagnostics distinguish no result from a result with zero differences and
  from nonempty differences missing on screen. `fixed_detector_fixture.py:38–52` replaces the
  first trained detector's graph with one fixed box, measures again and replaces its saved evidence.
  The second detector and both segmenters retain their training. Positive difference coverage
  remains. This case never asserts that a completed empty list is correctly rendered.
- `docs/manual/limits.md:79–80` and §21 agree on 40 for a duplicate and 41 for contention.
  The five backend test files naming the manual refer to other limits in comments or case labels.
  The release and help tests check other wording and links. No check found that pins 40 or 41.

### BF3 idle sample

Development server mvr, optional `test_idle_cost` alone at `e17bd59fc8`, 1 passed,
0 failed, 0 skipped, starting load 31.23. The default service loops ran, with a local
transport stand-in. Each two-minute sample ended at zero keys and had 24 copy turns.

| Absent keys seeded | Process CPU seconds | Load at endpoints | Notice turns |
|---:|---:|---:|---:|
| 0 | 0.936 | 32.89 → 32.58 | 59 |
| 1 | 0.935 | 32.58 → 39.90 | 60 |
| 100 | 0.925 | 39.90 → 33.49 | 59 |
| 5,000 | 0.970 | 33.49 → 32.40 | 60 |

### R801 and the hand merge

`operation_trends.py:520–527,533–595`. No fault found in the joined condition. Each
`test_fill_after_a_failed_step` calls the trends route on a populated ledger with an unfinished
index and a recorded failure. The page connection stays open. Only the helper's SQLite attach
is redirected when the test needs an opening error. Times are controlled seconds, with 0.12 s
between tries and no new attempt with ≤0.25 s left.

| Earlier failure followed by this request's own attempt | Response |
|---|---|
| (a) Every second opening returns SQLite CANTOPEN | Tries through the available budget, then 503 `record_file_unreadable` at 4 s. The recorded failure remains. |
| (b) Opens but the work exceeds the request's allowance | After one pause, 503 `storage_unavailable`. It says the list and counts are unavailable, asks the administrator to check space and file permissions and promises automatic retry after correction. |
| (c) Opens and completes the lookup | 200 with 30 days and no preparation notice after one pause. The earlier failure is cleared. |
| (d) CANTOPEN once, then opens | The second attempt decides. Completion gives (c), excess work gives (b), both after two pauses. |
| A real non-database on the helper's first attach | SQLite NOTADB, one try, immediate 503 `record_file_unreadable` with backup advice. |

The non-opening tests use mode=rw on an absent path, giving the real SQLite code without
exhausting descriptors on the shared server. This checks the helper's branch, not a machine
where the first connection or another required file cannot open either.

### Development runs while building the cases

All node IDs below are in `backend/tests/test_crosscheck_busyfile_2026_12_31.py`.
The first focused mvr run at load 29.14 gave 10 passed, 2 strict expected failures (publication
and the second photo), 9 failed, 2 teardown errors, 30 deselected and 0 skipped.
Repeating the eleven affected nodes with `-p no:mv_free_apps` at load 23.63 gave
2 passed, 9 failed, 2 teardown errors, 40 deselected and 0 skipped. Same outcomes.
These were fixture and scheduling errors, excluded from the product findings.

- The lock prevented writing the copy receipt. A comparison alone did not finish this work.
  The cases now explicitly retry the pending move before checking recovery.
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_restart_during_recovery`
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_repeated_short_recoveries`
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_busy_page_during_recovery`
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_copy_without_receiver`
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_copy_recovers_first_among_many_told_photos`
- The stand-in predictor provided no field assignment. Isolated conditions now inject the
  recount answer directly and the project test supplies a synthetic sample using the assignment function.
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_independent_stop_during_recount[reject-model]`
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_independent_stop_during_recount[drift-model]`
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_independent_stop_during_recount[release-model]`
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_follow_when_a_new_setting_starts_a_recount[model]`
- Both long-ledger assertions passed. The short request allowance stayed in effect during fixture
  teardown and broke its inspection listing. The allowance now ends with the request and the index
  is finished before teardown.
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_fill_after_a_failed_step[long]`
  - `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_fill_after_a_failed_step[once-then-long]`

### Final runs and limits of the second reading

Development server mvr, test commit `fa1c0c019e`, load 27.54 at start. The entire
`backend/tests/test_crosscheck_busyfile_2026_12_31.py` had **46 passed, 4 strict expected
failures, 1 optional skip, 0 failed, 0 errors**. The skipped idle sample passed separately.
No product or test changes after this run. Cases use made-up images and intercept delivery locally.

With `--runxfail -p no:mv_free_apps`, load 24.46, all four failed at their intended
`Gap` comparisons, 0 passed, 0 skipped, 47 deselected, 0 errors.

- BF7 `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_publications_during_recovery` showed OK and published 합격.
- BF8 `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_follow_when_a_new_setting_starts_a_recount[model]` heard only 합격 during the count.
- BF9 `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_writer_seen_by_another_photo_restarts_recovery` heard 합격 again at 21.
- BF9 `backend/tests/test_crosscheck_busyfile_2026_12_31.py::test_busy_page_during_recovery` heard 합격 again and regained the pass copy at 21.

The two default-thread wall-clock samples, measured from the first busy look on mvr, gave
10.67 s to the first recheck notice and 15.03 s to the copy move (load 28.17 → 27.71),
11.09 s to correct an earlier notice and 13.11 s to move its copy (31.68 → 31.89).
The other schedules below use controlled time on the same full run.

- A person's reject still acted immediately. The forced independent line refusal came through
  in one turn during watch silence. Isolating the recount condition also let release, rejection
  and drift act in that turn. BF8 explains why the real dispatch can differ.
- Two locks separated by an unobserved gap ended the pass at 10. With no receiver the copy
  also withdrew at 10, remained on recheck at 20.999 and returned at 21.
  The clock for this schedule first observed a free file at 11.
- Repeated interruptions at 9.999 s on the same photo withheld the pass through all three
  cycles. Resetting service memory during recovery discarded that history, allowing the next
  successful comparison to return the pass. A person passing the model's photo at 12 produced
  another recheck for that new decision. The copy followed it and the pass returned at 21.
- Of 5,000 told rows, one had a live pass and the others were reviews. When the copy returned
  first at 21, it removed the entry. The receiver waited safely on recheck until slow turn 101,
  logical second 221 (50 rows per page, including an empty turn before wrapping).
- Deleting the project with the lock held cleared its keys. Both records and operation day
  then returned structured 404 `not_found`.

Read the requested report sections, cases and paths. No whole backend suite, hosted run,
browser, other authors' test runs, real training, actual service restart, process-wide descriptor
exhaustion or external delivery in this reading. The 5,000 rows were not 5,000 locked images.
Excluded A–E, R812, the completion reason and R847 as assigned. All five serial pytest processes
and their applications exited. The scoped process listing found zero remaining processes.
`mvr --drop` removed the development checkout and temporary area.
