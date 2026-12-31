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
