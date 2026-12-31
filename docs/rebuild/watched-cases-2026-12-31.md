# Watched failures, 2026-12-31

Starting tree `142e1b1115`. Counts are passes / attempts on **mvr**, serial then concurrent, with no retries or skips unless stated. Concurrent browser repetitions use separate contexts and projects against the same HTTP server. A dash means no change to test. Controlled probes are counted separately from unmodified cases. Commit IDs identify the investigation on this branch.

| Case | Verdict | Before | After | Commit |
| --- | --- | --- | --- | --- |
| 1 · data-readiness:222 | TEST | 6/16 stalled | 16/16 stalled, full 10/10 + 10/10 | 3b3b40f305 |
| 2 · training-curves:49 | TEST | 6/6 + 5/5 | 4/4 loaded | ae56cccd4c |
| 3 · F45 | UNKNOWN | 25/25 + 30/30 | — | e11a476195 |
| 4 · damaged ledger [cut off] | dropped | — | — | 3b81169ca8 |
| 5 · restart[last_write_failed] | TEST | 25/25 + 36/36 | 36/36 loaded | 653a8c79fe |
| 6 · check off | TEST | 3/3 early, 0/3 late | 20/20 + 18/18 | 43160f1b1a |
| 7 · held | TEST | 0/3 forced overlap | 12/12 + 12/12 | c651e4411a |
| 8 · prelabel | UNKNOWN | 3/3 + 3/3 | — | d7d99e438a |
| 9 · masked region | TEST | 15/18 old predicate | 6/6 + 6/6 | 7e7139d7b1 |
| 10 · initial empty argv | TEST | 60/60 + 268/270 | 270/270 loaded | 22c54058e0 |

## 1 · 사진을 확인하고 돌아오면 새 장수와 학습 조건이 도착해야 시작할 수 있다

After opening the seventeenth photo, the test presses Shift+N once and expects the reviewed count to rise from 16 to 17. The old test waited for the enabled button, idle stage and 400 ms after paint. Those establish elapsed time for `useOneConfirmPerAct`. They do not establish that the view qualifies in `useReducedPhoto.pass`. `ZoomStage` credits at most 100 ms per pair of visible observations, so a stalled frame can leave the view short. A first press then shows a question without saving. It clears when enough time accrues. The original screenshot alone would miss it.

The window listener in `DetectionEditor` ignores consumed events, text/select or covered focus, modifiers other than Shift, repeats, a missing photo and incompatible editor states. Loading, changed marks, gestures, proposals and existing boxes also guard confirmation. A failed write or stale counter would require a request. The fixture uses a fresh project, an empty final photo and no proposals. It intercepts the estimate only **after** the count changes. No change to product handling or to the already merged `waitForSeen` repair (`3c6f586450`).

On mvr, three workers, a temporary copy scheduled a 320 ms main-thread stall 70 ms after the stage became idle. Compared through the count step, the old ordering prompted 7/10 and then 3/6 times. The second probe filtered PUT /annotation and reread photos after the prompt disappeared. All three prompted attempts had zero PUTs and 16 reviewed. The other three had one PUT and 17 reviewed. In both batches the key reached a focused window (H1 target), with zero share seen on prompt attempts. Waiting for positive share first reached 17 in 10/10 and 6/6, the latter all with one PUT. The complete merged case passed 10/10 alone and 10/10 alongside the first probe. No historical browser trace was replayed. An initial interpreter override failed before test collection and was removed.

## 2 · 학습 곡선은 끝난 뒤에도 남고, 처리 시간은 잰 장치·사진 크기와 함께 모델 목록·패키지 화면에 보인다

Yes, `090c0b0216` folded the outer curves panel but kept the abort, click and alert assertion in the inner details. `TrainScreen → useTrainingAction` starts the list when there is a latest model. Opening `SingleFitValidation` enables the same `useModels` query. A settled result is stale immediately (no stale interval set). An outstanding read for that key is shared. The test installed the abort after navigation. Under overlap no new request crossed that route, so no error could appear. The component prioritizes loading and error over stored metrics. This is a live read that can predate the click, with no guarantee of a snapshot at click time. No reuse of a settled answer without refreshing was seen.

On mvr, the original prefix through retry and metric checks passed 6/6 alone and 5/5 with three workers. In a temporary copy, fetch the real list before opening, hold delivery until the inner status appears, then release with the abort armed. Four of five showed status without metrics, **zero aborts**, valid metrics and no alert, then one abort and an alert on reopening. One probe stopped before opening because it counted two initial requests. The trace showed one before the train navigation and one after it.

Limiting the hold to the train page reproduced that sequence 4/4 more times. The repaired prefix passed 4/4 beside it. Open successfully, wait for metrics, close until the metrics leave the DOM, then deny the next read and require both interception and an alert with no metrics. This checks a warm cache. No timeout or retry change. Probes omitted the later 60-round training and packaging steps. The old hosted runs lacked route counters, so their exact timing remains unverified.

## 3 · F45

`backend/tests/test_evaluation_sheet_basis.py::test_one_person_cannot_settle_a_missed_defect_as_good[the-one-user-corrects]`. In mvg 52116167360, chosen backend tests 4/6, the log records 404 for `save_good_label` and neither POST status nor the 404 body. The helper did get an ETag before PATCH. A missing project and a missing label can both return 404. Refusal of **only** the second (defect) label would not remove good. No photo retention threshold is involved.

The fixture creates an app and project in a unique temporary directory. It writes a finished job and designation synchronously before either POST. `_create_label` holds the project lock from read through write. `photo_pages.next_revision` rejects stale state inside the transaction. `connection` commits the metadata row before returning 201. Readiness, access, busy, duplicate, validation, stale-revision and storage errors can prevent success. A later deletion, rename or project replacement is distinct from losing a write and the fixture schedules none. The numbering guard added on December 29 postdates this failure. No success-then-missing path established here.

The helper already asserts 201 twice and exposes the response on failure (`7dbf04dbb3`). On recurrence capture the two response codes and label sets, independent catalogue labels and state revision after each, the GET ETag, PATCH error code/body and any concurrent writer for this directory. No historical filesystem or exact job ordering replayed.

Mvr concurrent run used three processes × ten target repetitions, beside the full file (105/105, including this node once). In each targeted process an additional disposable probe forced receiving busy on good only. All 3/3 produced 409, 201, then 404, establishing that the old setup could mask a refusal. After adding good and a third label, 3/3 stale writes failed 409, an independent SQLite connection saw all three, and choosing good succeeded. No evidence that receiving was busy in the hosted fixture. UNKNOWN, no further repair.

## 4 · test_one_damaged_byte_in_the_ledger_ends_no_card[cut off]

Dropped per exclusion. [Second unsteady list, case 6](unsteady-cases-2-2026-12-31.md) already owns this exact node, under its function name rather than the filename. No modifications, load run or independent verdict. A serial mvr command was already in flight when the overlap was identified.

That command finished 20/20. No further run of this file.

## 5 · backend/tests/test_crosscheck_linetime_round2_2026_12_22.py::test_restart[last_write_failed]

The child stores a request, enables query-only mode and queues another request before exit. The failed final transaction must leave running=1. Unexpected exit, the 15 s subprocess limit, missing initial write, clean exit despite a lost request, or a read before restart registration can fail the check. [The observed reason](edge-rules-2026-12-27.md) was `writing`. With default until, only an unfinished/failed flush adds it here. A first normal read asks the shared recorder to open this path in its worker, but only waits two seconds. Until the first open commits the gap, the regular reader cannot report `stopped`. It correctly marks the interval incomplete.

Mvr, three processes × 12 repetitions, plus one disposable probe each. After child exit, hold BEGIN IMMEDIATE from a second connection, check running=1, ask for the read before releasing the writer. Before the repair 3/3 gave writing without stopped, then stopped on the next read after release. The original source of the scheduling or storage delay is unknown. The existing isolated recorder fixture now opens the file synchronously before reading. Same obstruction during read, 3/3 gave both reasons on that first read. Timeouts and the child failure injection are unchanged. No retry was added.

The repaired file ran alongside the loaded mvr checks, 37/37. The historical machine was not replayed.

## 6 · backend/tests/test_unmatched_withheld_2026_12_25.py::test_with_the_check_off_nothing_is_withheld

The old assertion in `360926f4f6` required the first person's name specifically on /photos after disabling the second check on a damaged action. A reader finding the unreadable action schedules `carried._read_named`. That comparison returns the unsupported pass to review. Current photos then cease showing the actor, even for a manager. The record retains history. The 13 requests in `said_by_the_first` are sequential but are not a single snapshot. A failed request, unfinished comparison, missing name in history, divergent responses or a hidden ledger row would also fail the current test.

In three disposable mvr probes, suppress scheduling with the existing `at_once` helper, check the old predicate, restore scheduling and force the comparison. Name on /photos 3/3 before and 0/3 after. History still visible and equal to the manager's in 3/3. Existing repair `2e086ae7c9` compares first, checks equality across exits and requires the ledger to be unhidden. No new edit. Loaded mvr used three processes × six and the whole file (70/70). The older binary was not run.

## 7 · backend/tests/test_card_ends_no_model_hold_2026_12_29.py::held

The first `before` inference must return 합격. The old setup trained a stand-in, created the key and inferred immediately. A synthetic confirmation on demand races an empty service round. A newer look committed between `drift_gate.number` and `finish` supersedes the fixture's look. A real incomplete input should be held. Release settings, model evidence, unfinished comparison and line readiness also gate the first answer. The distinct `reviewers` fixture in the file is not the setup for this node.

On mvr, `test_an_unread_model_is_no_hold_of_the_photos` exercised held 12/12 alone, 12/12 across three processes plus 15/15 in the whole file. In a disposable reconstruction of the old setup, finish a newer empty look immediately before each synthetic confirmation. All 3/3 returned 재검, reason `drift_collecting`. At one byte below 1/5 with no interference, all 3/3 returned 합격. The temporary `backend/tests/test_watch_held.py::test_watch_held[False]` then failed 3/3 because it asked for the storage reason on the ordinary decision list without draining the writer.

With the probe corrected to drain and query line-originals, mvr without mv_free_apps passed 6/6 (three collecting, three passes with `disk_low`). The diagnostic changed, so this is not a plugin comparison. Test disk usage is simulated. Actual development volume free was 312 GiB at serial start and 310 GiB at both loaded and diagnostic starts. No volume filled. The historical reason is unavailable. Existing fix `95360b163d` suppresses the tick, waits for comparison, then confirms both inputs before inference. No new change.

## 8 · 사전 박스: 예산 계산, 만들기, 편집기에서 채택·제외·확인을 서버에 남긴다

Only test in `web/e2e-http/prelabel.spec.ts`, now :21. On `ed2b455a0b` and `101e805329`, :63 asserted fewer than four unusable fits (now :61). On `54c3def591` :63 reloads after retraining. On `0c2a7e00b5` it looked up the target image. No head, error or trace supplied. A missing seed photo, failed navigation and four null calibrations are different failures. The four-fit check is reached only after the awaited API reports ready and positive truth. A missing budget entry throws before that check. No wait or repeated click can populate a null threshold from the stored result.

`seedDetection` uses a fresh project with 160 synthetic photos, awaits every upload and annotation. `trainFast` waits for the job and latest model. The test separately checks the null response UI. No new retry added. A rare sequence of four poor CPU fits cannot be inferred from one historical line number.

Mvr ran the whole case three times serially and three with three workers. A separate mvr boundary check passed 4/4 (three disposable probes and `test_api_v2_prelabel.py::test_calibration_ties_empty_and_location_metrics`). For 20 validation photos with truth, zero predictions or four tied false boxes per photo both gave ready/null for budget 3 four times in a row, while three tied false boxes admitted the score. This shows a test assumption, not which model was trained then. No forced four-model training failure or historical replay. Preserve the SHA, stack, model/job IDs, each raw budget vector and failure trace next time. No change without that evidence.

## 9 · 가린 곳이 있는 프로젝트에는 자동 합격이 없다: 그릴 때와 검사할 때 말하고, 합격 후보를 재검과 그 이유로 답한다

`812715a5d8` starts this test at :563, now :525. The failure [recorded for this case](ft-regionalign-1-2026-12-22.md) is the inspection reason. A mask only changes a would-be pass. Thirty photos in one upload used random ID order for the old training split. The good image could already be below threshold. The case awaits training, save, reevaluation and two verdicts. A stale region, wrong image or incomplete inspection would also invalidate the comparison. The other test at :181 was excluded.

Mvr, three workers, isolated archive of `812715a5d8`, same original setup and browser path through the verdicts, adding the masked prediction check from `42da34278c`. All 18/18 probes agreed with the pre-mask candidate status. 15 candidates returned inspection_region_hidden and 3 non-candidates returned low_confidence (confidence 0.9768, 0.8921, 0.916). Zero automatic passes. Earlier diagnostic of the same title used the old image helper, which ignored its third argument. Predicting the masked reason from the **unmasked** image gave 11 passed, 2 failed, 2 interrupted, 3 unstarted. One archive setup also stopped before testing for missing manual assets.

Restoring only the old upload on the joint backend gave 12/12 candidates at 0.9989, so a current-only replay missed the failure. The complete current case passed 6/6 alone and 6/6 with those probes. Already repaired in `42da34278c`, shared in `c8c5aa5bea`. Upload a pair at a time and verify both original and masked candidates before testing the reason. No additional change or historical post-verdict UI replay.

## 10 · Initial argv admission

`backend/tests/test_runtime_deadline_admission.py::test_initial_empty_argv_admits_only_later_exact_actual_owned_command`. The real first read in the parent can precede publication of the child's argv. The fixture counted this natural empty sample as one of its controlled samples. A changed launch, a premature exit, a reader error or a later mismatch would not establish this specific zero-length pair with successful subsequent completion. Real children, isolated directories, nonces, stop markers and command comparisons remain unchanged.

Mvr, six parameters × ten serial repetitions, then three processes × 15 repetitions per parameter alongside a fourth process forcing the first parent read empty. Before the change, 268/270 ordinary loaded and 0/6 injected passed. Without mv_free_apps, 267/270 and 0/6. The changed helper reads again only while the first real root argv is empty and that child is alive. No control sample is consumed by that observation. The original (6, 0) assertion still counts exactly one or three; the later exact match and signal restrictions are unchanged. All child launches in this file pass through the helper, including the stop-marker, pending fault, unresolved, descendant and cancellation cases. The idempotent stop-marker test launches no child. No change to product code, deadlines, or the sibling files.

Natural failures on mvr before the edit, with full IDs below. The second occurred with and without mv_free_apps. The first was with the plugin, the last two without.

- `backend/tests/test_runtime_deadline_admission.py::test_initial_empty_argv_admits_only_later_exact_actual_owned_command[1-restore]`
- `backend/tests/test_runtime_deadline_admission.py::test_initial_empty_argv_admits_only_later_exact_actual_owned_command[1-initial_parent_args_alias]`
- `backend/tests/test_runtime_deadline_admission.py::test_initial_empty_argv_admits_only_later_exact_actual_owned_command[1-mutated_args]`
- `backend/tests/test_runtime_deadline_admission.py::test_initial_empty_argv_admits_only_later_exact_actual_owned_command[1-initial_status_args_alias]`

Temporary forced first-empty probes, each failed once with and once without the plugin before the edit.

- `backend/tests/test_watch_publication.py::test_watch_publication[1-restore]`
- `backend/tests/test_watch_publication.py::test_watch_publication[1-initial_parent_args_alias]`
- `backend/tests/test_watch_publication.py::test_watch_publication[1-mutated_args]`
- `backend/tests/test_watch_publication.py::test_watch_publication[1-initial_status_args_alias]`
- `backend/tests/test_watch_publication.py::test_watch_publication[3-restore]`
- `backend/tests/test_watch_publication.py::test_watch_publication[1-mutated_args_alias]`

After the edit, both settings gave 270/270 natural and 6/6 forced under the same process arrangement. No other ten runtime_deadline consumers were requested.

## Final checks

On mvr at `22c54058e0`, the three deadline files (admission, identity, tree) and the eight standing checks passed 260/260. The latter were `test_label_save_form_2026_12_29`, `test_upgrade_report_words_2026_12_30`, `test_every_test_has_a_lane_2026_12_30`, `test_repository_checks`, `test_opened_server`, `test_service_text_encoding`, `test_release_gate`, `test_site_time_guard`. Web typecheck and lint passed. Vitest, four workers, 428 files, 4,190 passed, 15 expected failures, zero unexpected failures or skips. All lasting edits are test or report changes. No UI, API model, product file or workflow changed.

No whole backend suite or whole hosted run. All development-server checks went through the queue. Browser repetitions used the built web client and isolated HTTP servers, with separate projects and no retries. Unless indicated, loaded backend repetitions used three pytest processes on the same file with distinct temporary roots. Full file counts include the named case and are not added into the targeted totals.

Mvr withheld checks on the same code head included all 15 matching Python test files (third and fourth security review and home-load groups), three processes, 44 passed and 10 expected failures. The withheld big-view HTTP file with the clock wrapper passed 7/7, including the site midnight check. No skips or unexpected failures. No detached measurements. The pytest, child, Node, Vite, Playwright, browser and HTTP server processes ended with their runs. Checked the process list and working directories and found no remaining worker process or listener on the two preview ports. Removed all disposable probes and dropped the mvr checkout and its temporary tree.

Focused hosted checks at `9a4f955bd0` (same test code). Mvg pytest run 52968460122 passed 74/74 across the changed line-timing and admission files. Mvg HTTP run 52970861628 passed 1/1 in training-curves. Both completed, zero skips, errors or expected failures. During the hosted queue the complete training-curves file also passed 1/1 on mvr, one worker. The repeated process and port check found nothing left running and the recreated checkout was dropped. No hosted work remains pending.
