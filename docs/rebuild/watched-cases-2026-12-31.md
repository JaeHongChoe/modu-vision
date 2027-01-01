# Watched failures, 2026-12-31

Starting tree `142e1b1115`. Counts are passes / attempts on **mvr**, serial then concurrent, with no retries or skips unless stated. Concurrent browser repetitions use separate contexts and projects against the same HTTP server. A dash means no change to test. Controlled probes are counted separately from unmodified cases. Commit IDs identify the investigation on this branch.

| Case | Verdict | Before | After | Commit |
| --- | --- | --- | --- | --- |
| 1 · data-readiness:222 | TEST | 6/16 stalled | 16/16 stalled, full 10/10 + 10/10 | 3b3b40f305 |
| 2 · training-curves:49 | TEST | 6/6 + 5/5 | 4/4 loaded | ae56cccd4c |
| 3 · F45 | UNKNOWN | 25/25 + 30/30 | logging 1/1, forced 404 1/1 | e11a476195, ebd2c1727e |
| 4 · damaged ledger [cut off] | dropped | — | — | 3b81169ca8 |
| 5 · restart[last_write_failed] | TEST | 25/25 + 36/36 | 36/36 loaded | 653a8c79fe |
| 6 · check off | TEST | 3/3 early, 0/3 late | 20/20 + 18/18 | 43160f1b1a |
| 7 · held | TEST | 0/3 forced overlap | 12/12 + 12/12 | c651e4411a |
| 8 · prelabel | UNKNOWN | 3/3 + 3/3 | logging 1/1 + 1/1 | d7d99e438a, ebd2c1727e |
| 9 · masked region | TEST | 15/18 old predicate | 6/6 + 6/6 | 7e7139d7b1 |
| 10 · initial empty argv | TEST | 60/60 + 268/270 | 270/270 loaded | 22c54058e0 |
| 11 · F59 | TEST | 1/1 + 18/18, forced 0/16 | 1/1 + 18/18, forced 12/12 | 153804bb5f, a33abf04d0 |
| 12 · F48 | UNKNOWN | 3/3 + 9/9 | — | 72630f95f2 |
| 13 · project pages | TEST | 1/1 + 4/6 | 1/1 + 6/6 | ead79cbaf2 |
| 14 · commissioning | TEST | 3/3 + 9/9 | — | 5f49917ca5 |
| 15 · anomaly proposal | PRODUCT (historical) | 4/4 + 12/12 controlled | — | 66423578c2 |
| 16 · good label | TEST | 2/2, forced 0/2 | 1/1, forced 2/2 | 9e88d964b1 |
| 17 · detector consent | UNKNOWN | 1/1 + 1/1 | logging 1/1 | 9a1789188d |
| 18 · candidate use | UNKNOWN | 1/1 + 1/1 | logging 1/1 | 15cd119369 |
| 19 · first inspection | UNKNOWN | 1/1 + 1/1 | logging 1/1 | 9e66a58a27 |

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

## Final checks for the first list

On mvr at `22c54058e0`, the three deadline files (admission, identity, tree) and the eight standing checks passed 260/260. The latter were `test_label_save_form_2026_12_29`, `test_upgrade_report_words_2026_12_30`, `test_every_test_has_a_lane_2026_12_30`, `test_repository_checks`, `test_opened_server`, `test_service_text_encoding`, `test_release_gate`, `test_site_time_guard`. Web typecheck and lint passed. Vitest, four workers, 428 files, 4,190 passed, 15 expected failures, zero unexpected failures or skips. All lasting edits are test or report changes. No UI, API model, product file or workflow changed.

No whole backend suite or whole hosted run. All development-server checks went through the queue. Browser repetitions used the built web client and isolated HTTP servers, with separate projects and no retries. Unless indicated, loaded backend repetitions used three pytest processes on the same file with distinct temporary roots. Full file counts include the named case and are not added into the targeted totals.

Mvr withheld checks on the same code head included all 15 matching Python test files (third and fourth security review and home-load groups), three processes, 44 passed and 10 expected failures. The withheld big-view HTTP file with the clock wrapper passed 7/7, including the site midnight check. No skips or unexpected failures. No detached measurements. The pytest, child, Node, Vite, Playwright, browser and HTTP server processes ended with their runs. Checked the process list and working directories and found no remaining worker process or listener on the two preview ports. Removed all disposable probes and dropped the mvr checkout and its temporary tree.

Focused hosted checks at `9a4f955bd0` (same test code). Mvg pytest run 52968460122 passed 74/74 across the changed line-timing and admission files. Mvg HTTP run 52970861628 passed 1/1 in training-curves. Both completed, zero skips, errors or expected failures. During the hosted queue the complete training-curves file also passed 1/1 on mvr, one worker. The repeated process and port check found nothing left running and the recreated checkout was dropped. No hosted work remains pending.

## Second list · evidence on recurrence

Started on `16b3b920d3`, then included the newer pages from `31804bba6b`. The two original verdicts stay UNKNOWN. The new messages go into failure text, so they survive a run without attachments. Counts below are new mvr checks, separate from the first list.

### 8 · Four unusable fits

At the start of this round `web/e2e-http/prelabel.spec.ts:63–72` kept pairs of budget and threshold or just the failure word. Lines 38–41 and 65–83 now keep each project's ID, the number of seeded photos, the training job ID, the resulting model ID, the validation photo count and the entire returned budgets array, serialized as one entry for each failed fit. A refused fit has no model or calibration. It reports `nothing_learned` and explicit nulls. The completed job ID is the model ID (`site-helpers.ts:499–507`). The four-project limit, data, actions and waits are unchanged. No attempt was added to force four naturally unsuccessful fits. Mvr, four workers with cases 17–19 at initial load 31.61, 1/1. The one-worker file check below also passed.

### 3 · F45

At the starting tree, `backend/tests/test_day_one_calibration.py:243–244` exposed the status and body of a refused POST only. Neither successful answer, catalogue contents, state revision nor writer was printed. `backend/tests/test_api_v2.py:121,127` passed the GET ETag directly to PATCH as If-Match without printing it. `test_day_one_calibration.py:245–246` printed the PATCH status and body on refusal, including its error code.

In the revised `test_day_one_calibration.py`, lines 244–254 read the catalogue, 266–274 identify writers, 275–280 capture and check both POST answers and 281–285 report the ETag and refused PATCH with the accumulated context. The helper now keeps each POST status and returned labels (body on refusal), and reads labels and stateRevision independently from the committed catalogue after each POST. It opens read-only without waiting or repairing and records a read error instead of replacing the failure. A refused PATCH includes the exact ETag sent, HTTP status, body and final catalogue. During those requests the helper records calls to `photo_pages.write_metadata` for that directory by thread, call chain and starting revision. These are attempts, not proof of commit. A direct SQL change or a different process can leave an unexplained revision change without a named caller.

On mvr at initial load 23.96 the original F45 node passed 1/1. A disposable probe removed good in a separate transaction after both successes and before the GET. The failure message showed 201 and good at revision 4, 201 and both labels at 5, the intervening caller, the GET ETag, 404 with `not_found` and the label message, and only defect at 6 (1/1). This demonstrates the log, not the historical cause.

## 11 · F59 · provider switch

**26 listener setups** across the two Python test trees at `16b3b920d3`, counting the point that chooses a released port for a later listener once per setup, including inline setups, independent of parametrization or how many tests import one fixture. Two also choose a UDP port (28 choices). The narrow backend count is seven, including three shared pytest fixtures (`stub`, `site`, `installation`). The broader list exceeds ten. These are the original lines.

| Tree | File and initial line | Listener | Parallel lane (development / hosted) |
| --- | --- | --- | --- |
| backend | test_assistant_local_provider.py:39 stub | in process | yes / yes |
| backend | test_assistant_local_provider.py:569 TLS | in process | yes / yes |
| backend | test_acceptance_rollback_2026_12_22.py:94 site | external | yes / yes |
| backend | test_server_care_systemd_2026_12_22.py:51 installation | external | yes / yes |
| backend | test_backup_restore_review_2026_12_22.py:170 | external | yes / yes |
| backend | test_installer_first_day.py:457 | external | yes / yes |
| backend | test_site_zone_installation_2026_12_24.py:489 | external | yes / yes |
| integrations | linesim.py:216 inference | in process | shared / no |
| integrations | linesim.py:687 PLC memory | in process | shared / no |
| integrations | linesim.py:746 gateway | external or in process | shared / no |
| integrations | linesim.py:843–844 gateway TCP and UDP | external or in process | shared / no |
| integrations | test_commission.py:92 | in process | shared / no |
| integrations | test_crosscheck.py:423 | external | shared / no |
| integrations | test_doctor.py:867, bind at 870 | in process | shared / no |
| integrations | test_install.py:184 | in process | shared / no |
| integrations | test_mqtt_output.py:36 broker at 64 | in process | shared / no |
| integrations | test_opcua_security.py:108 | in process | shared / no |
| integrations | test_opcua_security.py:156 | in process | shared / no |
| integrations | test_opcua_security.py:203 | in process | shared / no |
| integrations | test_protocols.py:63–65 TCP and UDP | in process | shared / no |
| integrations | test_protocols.py:128 | in process | shared / no |
| integrations | test_protocols.py:236 | in process | shared / no |
| integrations | test_rtsp.py:78 | external | shared / no |
| integrations | test_soak.py:45 | in process | shared / no |
| integrations | test_soak.py:120 | in process | shared / no |
| integrations | test_soak.py:183 | in process | shared / no |

Lane exposure, not a claim that two specific tests overlapped. Backend shards can overlap on the development server and each hosted shard has three processes. The Linux and Windows line jobs each run the integration files in one pytest process on separate machines (`.github/workflows/ci.yml:78,179,233`). “Shared” means one pytest by default in `integrations/tests/server-test.sh`, sharing the development server's ports with other workers and any parallel invocations. A helper runs in its caller's lane.

Excluded cases that only test port availability, deliberately request a closed endpoint (including local provider :530), fail before binding (missing password at test_opcua_security.py:215), use a fixed protocol port, or retain the bound socket. `linesim.free_port` normally probes below the ephemeral range. That reduces reuse by outgoing connections, but still releases the socket. Some listeners belong to separate processes that accept a port number only.

`backend/tests/test_assistant_destination.py:108` waits for a reply, switches provider and expects the run to end without making another call. It imports `stub` at :13. The setup error precedes the run, the events and their deadlines. `test_assistant_local_provider.py:30–40` used to bind port zero, close, then call `serve(port)`. A neighbour can take the port in that gap. Now `serve(0)` lets the existing HTTP server bind once (`openai_compatible_stub.py:162`), and the fixture publishes its actual port and closes it after shutdown and thread exit. The fixture is requested by 17 test functions here and 15 in the destination file.

Five more inventory entries use shared setup. The three HTTP starts in `test_soak` now use one helper that lets the serving socket bind port zero and reads its port after startup. The same pattern in `linesim.InferenceStub` (15 construction sites) and `MemoryPlc` (four, including the mode factory) publishes the listener's actual port before creating clients or proxies. Deliberate power cycles keep the original port. The other 20 remain for separate work. A helper returning an integer alone cannot transfer a bound socket to another process or a protocol transport, and the broker tests also require a known address while the broker is down.

Mvr at load 23.96, ordinary node 1/1. In a disposable fixture probe another socket took the released number immediately before the server bind. All 4/4 binds failed with address in use. The historical competing process is unknown. No 71-file replay.

Mvr at initial load 30.07, three processes, six ordinary calls per version per process. Old and new both passed 18/18. Under a competing bind the old stub lost 12/12 times and the new listener held 12/12 times. These are probes of the destination fixture only. The inventory is from code inspection, without replaying the other entries.

## 12 · F48 · reordered Modbus packets

`integrations/tests/test_faults.py::test_reordered_packets_do_not_invent_a_pass[modbus-server]`. Hosted 52438842525 attempt 1, Linux job 162216556238, failed at the first `normal`, sequence 1, **before** the swaps at 2–7. Ready was true. At heartbeat 5 the gateway saw phase 1 unchanged through the 0.5 s watchdog, abandoned the part at 0.506 s, recorded result 3 error 1, withheld a pass and reported error 2 when the unaccepted trigger persisted. Maximum gateway cycle 0.013 s, spool hold 0.001 s, stores 0.002 + 0.002 s. Not a part deadline (3 s) or a half-second stall of the polling loop. The test supplies artificial capture evidence to make its expected pass possible.

`linesim.Ladder._heartbeat` increments and sends every 50 ms plus exchange time on the same loop as status reads and the proxy. Both the heartbeat and the acknowledgment of ready use `send`. A stalled loop, a failed exchange, a blocked socket or a reconnect can leave old words at the server. `LocalModbus.read` reads the register image. `gateway.serve` compares it with the last beat and fails closed. Eight exchange errors in the hosted story are cumulative from startup. They do not establish eight failures during this part.

Mvr serial at initial load 27.59, 3/3 ordinary, zero repeated attempts. A disposable 560 ms pause in the PLC process immediately after the trigger reproduced phase 1, heartbeat stopped, abandoned, result 3/error 1 then error 2 (1/1, 0.495 s, longest cycle 0.021 s). Its ten exchange errors all predated the part. The first gateway control `integrations/tests/test_watch_heartbeat.py::test_gap[gateway]` failed its diagnostic assertion because it delayed a command read before the part was recorded and there was no duration to measure.

Mvr three processes at initial load 32.37, ordinary 9/9, no repeat. PLC pause 3/3, abandoned at 0.472–0.493 s and maximum cycle 0.021 s. No extra exchange errors. Corrected control delayed the gateway at `Part.waits_for("record")` by the same amount. All 3/3 also produced a recheck but the maximum cycle was 0.572–0.575 s with three extra exchange errors each. Only the first matched the short hosted cycle. This rules out an equivalent polling stall. It cannot distinguish PLC scheduling from a missing write in the proxy, TCP or register service. UNKNOWN at that boundary. Keep monotonic times and sequence, beat, phase for each attempted and confirmed write, proxy forwarding, register updates and each failed read/write between idle and lower next time. No new exemption and no watchdog change.

## 13 · Every project page during commits

`backend/tests/test_lock_order_2026_12_29.py::test_every_project_page_during_commits`. This is a lock-order budget. `record_wait.py` has separate reading limits (5 s, 1.5 s per project for cross-project reads and 4.5 s overall for those reads). Its 2 s setting records long ledger writes. There is no uniform 2 s response promise. The old check included client scheduling, response assembly and delivery, even after every database was closed. A slow query, genuine contention, a lock-order violation, 5xx except 501, incomplete route coverage or no concurrent work also matter.

On mvr the original passed once across 132 routes. In a disposable probe, hold a completed 200 at the client for 2.05 s. The original failed the 2 s check at 2.067 s with zero 503s and zero lock violations (1/1). This reproduces a false alarm without establishing where the historical 2.07 s was spent. Use the same per-read SQLite measurement as the adjacent 33-read test (`67035694ef`), summing execute wall time less thread CPU for the caller and GET context. This includes descheduling inside SQLite and is an upper estimate of blocking. Keep printing whole-request times. Keep the 2 s limit, 40 s coverage guard, lock and status checks, and simultaneous commits.

Mvr three processes, start load 30.07. With the original predicate, 4/6 passed. Failures in the disposable copy `backend/tests/test_watch_old_reads.py::test_every_project_page_during_commits[0]` (unjudged, 2.343 s, load 35.32) and `backend/tests/test_watch_old_reads.py::test_every_project_page_during_commits[1]` (review, 2.305 s, load 36.75) had 200, all 132 pages and no 503s. New predicate 6/6, 126 pages with SQLite per test, maximum measured blocking 1.511 s. The client delay passed 3/3 (2.067–2.075 s elapsed). A separate 2.05 s exclusive lock exceeded the unchanged limit 3/3 (2.130 s measured). No trace of the historic request itself.

## 14 · Commissioning with a broker

`integrations/tests/test_commission.py::test_commission_with_broker`. Hosted 51730613584, Windows job 159918517118. Commissioning settings 5 s per part, 2 s heartbeat. The model's nominal pass on part 1 was correctly withheld, 283.5 ms at the PLC and 0.232 s at the gateway (stores 0.061 + 0.082 s). Part 2 had result 3/error 3, 7.274 s, hold 0.002 s, stores 7.274 + 0.000 s. The durable record consumed the time before the requested reject could be established. A separate older Windows failure, 51143672889 job 157945690187, had 94.2 ms on part 1 and failed MQTT comparison. In 51686394516 job 159773922802 the diagnostic repeat [19] took 96.3 ms on part 1 and 2.431 s to store the notification, which arrived late. That is a different store.

The simulated station chooses those limits. The product enforces the configured deadline and heartbeat, with no promise to store in two seconds. A slow disk can consume the whole time. In particular the heartbeat trial stops the beat with trigger 4, leaving only the watchdog interval to record the part and become ready. A separate 1 s freshness rule marks late MQTT notifications (`mqtt_output.LATE_SECONDS`). The test checks recovery, no passes, six trials, clock cycles, received words, MQTT and restoration. It already distinguishes evidence of an overrun on the failed part from unsafe outcomes (`witness`, commits `9f2f06886b`, `0b5d0e2061`). No new retry or relaxation.

Mvr serial, initial load 27.59, 3/3 with no repeated attempts. Three isolated slow writes in a disposable gateway, one commissioning each, 3/3 expected safe failures. With 7.274 s injected at part 2, current code stopped at 4.707 s, error 3. With 2.43 s injected at part 4 it stopped at 1.987 s, error 1 before ready. Both identified the disk. Delaying MQTT storage at part 1 by 2.43 s gave 2.50 s stored, 2.51 s published, an explicit late notification and no permission from `witness` to repeat. No real Windows disk or PLC replay.

Mvr three processes, initial load 32.37, ordinary 9/9 and no repeated attempts. Controlled writes 9/9 expected outcomes, 4.71–4.72 s on part 2, 1.99–2.01 s on part 4 and 2.49–2.50 s in the outbox on part 1. TEST for treating the simulated station's schedule as attainable on every hosted disk. No change to the current test.

## 15 · Untrained anomaly proposal

`scripts/acceptance/customer_api.py:3922–3931` joins **by photo ID**, independent of row order. Only a changed split on a four-photo anomaly project without a model in a closed comparison is printed and exempted. The comparison and two restores use the same earlier snapshot. Host OS is not a selection criterion.

In the published version `888996cf5`, `store.new_photo_id` allocates random UUIDs. `photo_pages.finish_partitions` orders parts by minimum ID, then `anomaly.stratified_splits` shuffles each role with seeded randomness. The seed fixes a permutation, not which content occupied each position. The new server fills missing pixel identities at startup (`backend/main.py:410`, `duplicate_labels.fill_pixel_hashes`), marks anomaly partitions pending and assigns them on the next read (`photo_pages._finish_anomaly`). Since `d67e24acf3`, `splits.assign` orders the four distinct singletons by seed and file digest. Good photos share train and validation. Defects share validation and test. Either pair can exchange places separately. This changes which photos a person sees on each side across the upgrade. No trained model, recorded evaluation or automatic verdict is involved.

Mvr disposable test recreated the four PNGs in `customer_api.seed`, controlled both within-role ID orders, imported through the current API, reconstructed the published assignment with the original `anomaly.partitions`, removed the pixel hashes and checked GET before and after actual filling. All 4/4 combinations agreed with the fresh current answer after filling and again after a second fill. In order, 0, 2 (defects), 2 (good), 4 moves. One current mapping by filename, four published mappings. Repeated in three mvr processes at initial load 30.07, 12/12 combinations (3 × 4) with exactly the same counts. No whole hosted life or cross-OS replay.

`git log -S 'f"{seed}:{key}"' -- backend/api/v2/splits.py` identifies `d67e24acf3`. That is the first head with the new ordering in this draw for **fresh** imports. The life still pins `scripts/acceptance/published_version:1` to `888996cf5`. No change of the destination head alone will make the old side deterministic. Expect a stable comparison (no moves for these four files, same seed and policy) from the first life head where **both** the pinned source and the destination contain the new draw. There is no such pin here. Historical PRODUCT, no edit. A hosted life with both ends updated remains to be observed.

## 16 · 잘못 고른 양품 이름표를 바로잡으면 놓친 불량의 수를 확인하고, 기록은 남는다

`web/e2e-team/good-label.spec.ts:28` trains on 220 synthetic photos. The training job ending and the model becoming latest (`two-people.ts:122–136`) are separate from computing the evaluation. The original preparation treated every response as a finished evaluation and called `mistakes.filter`.

`backend/api/v2/routes.py:3684–3690` explicitly returns either the result or a 202 receipt. The first missing classification evaluation goes through `_record_results → _model_results → _evaluate`. Above 100 assigned photos it can run in a job (`model_manifests.py:351–359`, `evaluation_jobs.py:543`). After five seconds, `answered` can return HTTP 202, kind results, state running, job id and modelId. It has no mistakes field. The test now checks the receipt, waits on **that** job for state done via the shared job helper, and asks for the result once more. It requires HTTP 200 for the right model with an actual array, including an empty one (`routes.py:4023–4037`). A refusal, failed job, or incomplete 200 still fails.

Mvr serial at load 35.13, 2/2 with the old check and logging, three 200 answers. In an isolated test server at initial load 26.88, set only the evaluation response budget to zero to expose the pending branch and run four browser workers. Old copy `watch-old.spec.ts` with the same title failed 2/2 on filter with 202, running, evaluating, no mistakes. Revised case passed 2/2, each with a real 202 and then a 200 with mistakes. The override and diagnostic copy were removed. No replay of the earlier author's server or hosted run.

## 17 · 일반 검출 학습에서 따로 둔 시험 사진도 모델 비교와 보정 확인 전에 사용 여부를 묻는다

`web/e2e-http/enhancement.spec.ts` trains two detectors in sequence (80 and 90 epochs). Each job must end done. `site-helpers.untilWhileMoving` checks state, stage, epoch and step every 500 ms. After 600 s a job must have changed within 120 s, with an absolute ceiling of 2,400 s. The entire case has 1,500 s, including both fits. This can interrupt progress. Once done, it reads two models, eight test photos each, replaces the saved scores with a legacy fixture, then cancels both dialogs and checks no audit, comparison or test use occurred. Most UI expectations have 15 s. A wrong split, missing or unreadable model, wrong use record, unexpected request, dialog, focus or line wrap could also fail.

For these ordinary fits `routes.py:3352–3361` holds the job at finishing until the catalogue is committed. `training_options.project_models:1770–1828` reads that catalogue, checks completion and looks for a trusted model directory. Waiting longer for models after done could hide a defect. No failure text survives from the 14-file run. Do not infer that either fit timed out. On failure the new test helper logs the last answer per job and operation, including the model list as read at that step. It also prints an independent status check after failure. This does not change the timing rules.

Mvr before logging, 1/1 alone (10.0 min, initial load 33.59) and 1/1 beside cases 8, 18 and 19 (17.9 min, initial load 31.61). These are test durations, not engine times. No 14-file replay.

## 18 · 화질 개선에서 후보를 고르거나 취소하면 시험 사진을 쓰지 않고 실행한 뒤에만 기록한다

`web/e2e-http/enhancement.spec.ts` starts automatic training on 64 photos. `resultWhileMoving` waits for the result URL, observing the search, latest job and candidates with the same 600/120/2,400 s rules. Case limit 2,700 s. A long stage without visible progress or a job that fails and never navigates can expire here. The next waits require the decision strip (120 s) and, after consent, audit output (240 s). Most UI checks have 15 s. A finished job is insufficient to pass the test. It needs two completed candidates, only one with test scores, no test use on selection or cancellation, the correct audit metrics and use recorded only on execution. A failed candidate, incomplete search, delayed result, audit failure, score discrepancy, focus or consent bug each leaves a different trace. Keep candidate states, metrics, audit, chart and use responses. No historical assertion to select among them.

Mvr before logging, 1/1 alone (2.2 min, initial load 33.59) and 1/1 beside cases 8, 17 and 19 (12.6 min, initial load 31.61). No 14-file replay.

## 19 · 첫 모델의 결과에서 바로 시작한 폴더 검사는 비운영 검사이고 합격 후보를 모두 재검으로 둔다

`web/e2e-http/first-day.spec.ts` runs `trainFast` on 24 photos. It waits for job completion with the same progress rule and then up to 60 s for latestModelId to equal the new job. The whole test has 1,200 s. Training can exhaust it while still moving. A refused job or a missing model also fails before the folder opens. The test navigates to inspection, empties the shared input folder, writes eight generated files and starts a trial. A competing user of that same server folder can change the rows. The run must leave accepted/running within 300 s and finish completed or needs_review. The test checks trial, eight rows, zero OK and the trial banner after reload. A paused or failed run, actual pass, missing row or wrong banner is distinct from slow training. Keep the run and row answers, job and models. No evidence of the failing step survives.

Mvr before logging, 1/1 alone (23.5 s, initial load 33.59) and 1/1 beside cases 8, 17 and 18 (30.2 s, initial load 31.61). Only one test used the inspection folder. No 14-file replay.

All three log selected response fields from the test and the page before making separate failure-only GETs for the project, latest jobs and model list. Each line says whether it records the test read, the page response or the later observation. A later response cannot establish what an earlier request saw. The shared helper neither retries a case nor changes any wait or success predicate.

## Second list · final checks

Development server only (mvr), code through `9e66a58a27`. No test started above load 40. The following totals include the final serial checks in the table. Probes and earlier repetitions are separate.

- Backend at initial load 27.55, 342 passed, one existing strict expected failure `backend/tests/test_lock_order_2026_12_29.py::test_commit_does_not_wait_for_its_reader[other_name]`, 0 skipped, 0 unexpected failures. Whole files `test_day_one_calibration.py`, `test_assistant_local_provider.py`, `test_lock_order_2026_12_29.py`, the eight standing files listed under the first checks, and F59 alone from `test_assistant_destination.py`.
- Line at 19.18, all five cases in `test_soak.py`, `test_faults.py::test_reordered_packets_do_not_invent_a_pass` for `modbus-server` and `melsec-3e`, and `test_commission.py::test_commission_with_broker`. 8 passed, 0 skipped, 0 failed, 0 repeats.
- Web typecheck and lint passed. Team at 34.12 with normal settings, `good-label.spec.ts` 1 passed, 0 skipped or failed. HTTP at 19.89, one worker, `enhancement.spec.ts` 5 passed, `first-day.spec.ts` 12 passed and 1 skipped, `prelabel.spec.ts` 1 passed, 0 failures. Existing skip “이상 영역 학습 환경이 없으면 사진을 올리기 전에 이유를 보이고 만들지 않는다” requires an absent engine. The test with the engine present passed. Cases 17–19 took 7.4 min, 2.3 min and 26.7 s respectively.
- The first browser setup attempt lacked web dependencies and collected no tests. Installed the locked packages in the development checkout before the runs above. No hosted dispatch, whole backend, full line matrix, full web unit suite or full customer life in this round. No changes to product, screen or workflow files.
- A disposable Playwright probe at initial load 27.46 passed 1/1. A synthetic failed job response retained its ID, failure code and model ID separately from the test and after-failure model-list reads. The log omitted the synthetic file field and was silent on success.
- All runs took their turn through mvr. No detached measurements. Removed the probes. The pytest workers, gateway and PLC processes, web toolchain, team servers, receiver, browser, HTTP servers and training jobs exited with their commands. A final check of process working directories and commands found only the checking shell and its own filter, with no listener on the four preview and team ports. Dropped the checkout and temporary tree.

## 11 continued · third list · remaining 20 setups

**TEST.** Scope is the original 20 rows at `c3a5ef77c8`. Two rows each cover an in-process gateway and the same gateway launched separately. The following table gives the original external launch contracts first. A port configured in advance does not establish who actually bound it.

| Original setup | Can the child choose zero and publish the result? | Test-side handling |
| --- | --- | --- |
| `test_acceptance_rollback_2026_12_22.py:37–39,94` | Yes. `backend/team_server.py:821,984` forwards zero to Uvicorn. The installed `uvicorn/server.py:211,214–215` reads the bound port and logs “Uvicorn running on …”. Both streams go to the scratch service log. | The upgrade controller cannot use that zero. `backend/upgrade_return.py:2477–2495` takes the port from the real process arguments. Give it a positive number. The scratch service manager starts up to three times on distinct numbers only after Uvicorn exits with its own pre-ready address-in-use line. Retain each attempt and its output, and read the current banner for the health probe and derived upgrade browser. |
| `test_server_care_systemd_2026_12_22.py:51,75–90` | Same server, normally in the journal. `deploy/run:10–19` checks the supplied port. The installer itself requires a positive argument even with no start. | Hold a bound, non-listening socket during installation. Change only the private test unit to start on zero and write stderr to its own truncated file. Discover the actual port again after backup. |
| `test_backup_restore_review_2026_12_22.py:170` | No. The Python stand-in discarded output. | Share the inherited socket below. |
| `test_installer_first_day.py:457` | No. The stand-in ran a background listener with redirected output. | `install_answering_service` binds zero before calling the installer and passes the same descriptor through the manager. The child calls listen on enable. The parent keeps the descriptor until the installer finishes. This preserves both the no-existing-listener check (`deploy/check-other-installation:93–116`) and the connection check (`deploy/install-service:298`). |
| `test_site_zone_installation_2026_12_24.py:352–355,489` | No. Its stand-in read a number from the environment and discarded output. | Same inherited socket and manager enable step. |
| `test_crosscheck.py:423–427` | No discovery in this interface. The external controller takes a number and both streams were discarded. | Capture both streams and require the child itself to own the TCP listener. |
| `test_rtsp.py:78–92` | No discovery in this configuration. The camera server has warning-level logging, a configured address and no management API. | Same child check. The intentional restart after readiness keeps its fixed address. |
| `linesim.py:746,843–844,1042–1067`, separate gateway | No. `integrations/gateway/gateway.py:146,180` rejects zero for both ports. `_run_links:1996–2016` reports the mode or link error and reconnects internally. There is no selected-port announcement. | Left the separate program's number selection unchanged per the product-change exception. These two paths still have a reservation gap. |

For the two optional tools the repository supplies neither binary nor a versioned port-announcement contract. The observations above concern the invocations in this tree. `bound_listeners.start_external` uses the same ten-second startup budget across at most three distinct numbers. A child that exits before readiness with an explicit address-in-use diagnostic can be started on a new number. A timeout, an unrelated exit or a deliberate restart cannot. A failed startup includes the attempt numbers, ports and child diagnostics. The process check avoids treating the competitor's successful connection as proof of readiness.

The 13 in-process paths (including the two mixed rows) bind once. The TLS stub, commissioning Modbus server and doctor read the number from their own socket. For APIs taking a number, `bound_listeners.hand_over` passes the already bound socket to the matching asyncio listener call. This covers the broker even while still offline, three certificate cases and the manual install session, three protocol setups, and the TCP and UDP gateway endpoints of the in-process soak and receipt tests. Other loop calls pass through. Fixed ports, free-port checks and intentional refusals retain their previous meaning.

## 12 continued · third list · tracing a failed exchange

**UNKNOWN for hosted 52438842525.** The following evidence was absent from that log. No change to a watchdog, expected answer, wait, exemption, gateway file or other product code.

- Test PLC in `integrations/tests/linesim.py` — `Ladder._heartbeat`, `send`, `status` and `cycle` at 1163, 1170, 1189 and 1254, using `ClientPlc.write/read` at 828 and 844. A write attempt and its confirmation are separate events. Read and write errors carry their exception class.
- Test TCP relay in the same file — `FaultProxy._pump/_send` at 442 and 501, after the chosen fault, including both directions and individual fragments. The trace decodes complete frames on failure. Connection, transaction and function identify a forwarded exchange. The command in a complete multiple-register write comes from the forwarded bytes.
- Gateway register image — `integrations/gateway/protocols.py:78–87,147–151`. The real server installs the device of `LocalModbus`. The installed protocol library calls `async_setValues` in `pymodbus/pdu/register_message.py:260–268`, delegating to `ModbusDeviceContext.setValues` in `pymodbus/datastore/context.py:53,126–135` for PLC writes. The cycle reads through `LocalModbus.read` (function 3). `LocalModbus.write` updates the opposite status bank. The test launcher `proven_gateway.py:27–28` installs `modbus_trace.watch_registers` on that device only in traced children. The wrapper calls the original setter, reads the resulting words and returns the original result.
- For a Modbus server line using the test evidence stand-in, `Line.story` merges the child's temporary register log with in-memory events on a common monotonic nanosecond clock. A cycle selects idle through trigger lowering for the named part. The assertion supplies the story only on failure. No capture file has to survive the run.

### Third list · mvr baselines and contention controls

- At initial load 29.81, the six original backend files in the inventory passed 176, skipped 2. At 35.62 the eight original integration files passed 198, skipped 29. No failure.
- At 34.05, three simultaneous pytest processes. The remaining original upgrade browser file passed 35/35. Soak, received-result and the exact F48 node passed 120/120, no repeat. The changed broker, OPC UA and protocol files passed 46/46. No failures or skips.
- In the same run 12/12 disposable backend controls passed. A rival bound the old TLS number just before the real serve call, winning 3/3. The repaired TLS listener owned the address 3/3. The rival took the old installer number without listening, before installation. The original child's own address-in-use error was visible 3/3 when its stderr was retained and its failure propagated. The repaired installer refused the rival bind and answered 3/3.
- Also 12/12 disposable external controls passed with a real Python child standing in for each single-listener executable. The old launch lost 3/3. With the new helper the child started on its second number 3/3. Three competing binds exhausted three starts and preserved all three errors 3/3. An unrelated startup error ended after one launch 3/3.

### F48 controls on mvr

One probe per side in the four-process run at initial load 31.15. Both yielded recheck. The following rows are excerpts from the assertion text, in monotonic nanoseconds, event, sequence, heartbeat, phase order. The PLC pause was 560 ms immediately after the trigger. No new write was even attempted between confirmation of beat 5 and the attempt at beat 6.

```text
5508412246248634 write 1 5 1
5508412246297432 proxy-up/conn=2/tx=5/fc=16 1 5 1
5508412246363439 register 1 5 1
5508412246433163 proxy-down/conn=2/tx=5/fc=16 1 5 1
5508412246472585 confirmed 1 5 1
5508412806748895 write 1 6 1
5508412807252013 proxy-up/conn=2/tx=7/fc=16 1 6 1
5508412807344515 register 1 6 1
5508412807449845 confirmed 1 6 1
5508412814880623 lowered 1 6 3
```

The gateway pause was 560 ms at `Part.waits_for("record")`. Beat 7 was attempted within 39 ms of confirmation of beat 6. A read failed, then that write failed. The next confirmed write used a different connection. The earlier trace has no such attempt or exchange failure in the gap.

```text
5508414574607260 write 1 6 1
5508414574663289 proxy-up/conn=2/tx=5/fc=16 1 6 1
5508414574732035 register 1 6 1
5508414574836814 proxy-down/conn=2/tx=5/fc=16 1 6 1
5508414574878449 confirmed 1 6 1
5508414613149021 write 1 7 1
5508414886033655 read-failed/ModbusIOException 1 7 1
5508415114786578 write-failed/ModbusIOException 1 7 1
5508415165104745 write 1 8 1
5508415266119175 proxy-up/conn=4/tx=1/fc=16 1 8 1
5508415266285726 register 1 8 1
5508415266447387 confirmed 1 8 1
5508415311785005 read-failed/ModbusIOException 1 8 1
5508415437200054 lowered 1 9 3
```

**TEST** would require a gap already at the simulated PLC (no attempt with no earlier exchange blocked) or a write demonstrably withheld by the test relay while the gateway kept polling.
**PRODUCT** would require timely, changing heartbeats confirmed at the gateway's register image while the gateway reported an unchanged beat, or an acknowledged command demonstrably absent from that image. A client timeout or an unacknowledged proxy send alone remains inconclusive.

### Corrections during verification

Mvr at initial load 31.15 on `dc5c4cb810`, four processes. Commission passed 62/62, no repeat. The other nine integration files and the F48 node gave 252 passed, 29 skipped and four teardown failures. The two backend service files gave 2 passed and 1 failed. The two pause probes passed. To reach the optional manual setup I also downloaded the hash-locked wheels into the worker's temporary tree. Both the original manual command and the first edit failed before opening the OPC UA listener.

| Exact failed node | Finding and correction |
| --- | --- |
| `integrations/tests/test_soak.py::test_soak` | The PLC end stopped before the gateway's transport exited. My first handover closed the socket twice. Only the event loop closes a transferred socket now. |
| `integrations/tests/test_soak.py::test_a_pass_reaches_the_plc_only_with_the_echo_of_the_read_code[same]` | Same teardown. |
| `integrations/tests/test_soak.py::test_a_pass_reaches_the_plc_only_with_the_echo_of_the_read_code[other]` | Same teardown. |
| `integrations/tests/test_soak.py::test_a_pass_reaches_the_plc_only_with_the_echo_of_the_read_code[none]` | Same teardown. |
| `backend/tests/test_acceptance_rollback_2026_12_22.py::test_the_command_of_the_document_starts_the_previous_release_with_its_own_data` | The fixture reached the real zero-selected listener, but the upgrade probe tried the literal zero from the command line until the 240 s subprocess timeout. Use the positive argument and bounded handling above. |
| `integrations/tests/test_watch_install_before.py::test_manual_commands_run_as_written` (disposable copy of original) and `integrations/tests/test_install.py::test_manual_commands_run_as_written` | The clean manual environment had no connection to the user service manager. The doctor reported unknown gateway status and refused to open the PLC (`doctor.py:150–164,565–568`). Give the isolated install a manager answering inactive for the two service state queries. The real PLC connection check and subsequent certificate session still run. |

Mvr at 34.87, three processes with `-p no:mv_free_apps`. The original manual copy failed again 1/1 with that exact status, the corrected manual passed 1/1. Soak passed 5/5, rollback passed 1/1. A disposable forced competing listener on the actual rollback start produced Uvicorn's own bind diagnostic, a second number and a successful health answer, 1/1. No third start. No evidence of a plugin-dependent outcome. After the earlier timeout a check of the worker's processes found only the checking shell and filter.

### Third list · final checks on mvr

Changes in `dc5c4cb810` and `e7e4d9b11f`. All final checks used the latter code, four pytest processes in each run, one queued run at a time. No run started above load 40.

| Initial load | Whole files or named node | Passed | Skipped | Failed |
| --- | --- | ---: | ---: | ---: |
| 35.11 | Six backend files in the inventory and the eight standing files listed under the first checks | 363 | 2 | 0 |
| 35.11 | `test_upgrade_return_2026_12_22.py`, all functions including parametrizations split three ways (11, 11, 13) | 35 | 0 | 0 |
| 23.57 | `test_commission.py` | 62 | 0 | 0 |
| 23.57 | `test_soak.py`, `test_received_result.py`, `test_faults.py::test_reordered_packets_do_not_invent_a_pass[modbus-server]` | 120 | 0 | 0 |
| 23.57 | `test_install.py` with the locked wheels, including offline and manual installs | 10 | 0 | 0 |
| 23.57 | `test_doctor.py`, `test_mqtt_output.py`, `test_opcua_security.py`, `test_protocols.py`, `test_crosscheck.py`, `test_rtsp.py` | 128 | 27 | 0 |
| | **Final total** | **718** | **29** | **0** |

No fault-matrix or commissioning attempt repeated. The two backend skips were the hosted-only image build and a command already present. The other skips were two optional camera checks, 15 external cross-checks and ten streaming cases. No direct run of the optional external controller or streaming binary, Windows, whole suite or hosted job. No detached measurements. Only tests and this report changed. Pytest workers, installer children, TLS and service processes, PLC and proxy listeners, camera and inference stand-ins and gateways ended with the runs. The final process list by working directory and command showed only the checking shell and filter. Removed disposable probes and dropped the server checkout, temporary environment, wheel cache and traces.

## After the listener change: the ninth installation (R835)

The six setup errors in R832 came from asking for a port before startup. `dc5c4cb810` removed `Site.port`.
Since `e7e4d9b11f` the controller chooses a positive port on each start and can retry a bind conflict.
After the certificate-checked health answer, the fixture now requires a single listener on the port Uvicorn
reported and checks its PID against the one the controller wrote. A missing listener or a different owner
stops setup before the fixture reads the records.

All code changes are in `ninth_installation` in `backend/tests/test_crosscheck_life_2026_12_30.py` (`bab78fe94`).
The six case bodies, parameters and strict marks are unchanged. I found no other reader of the removed port
under `backend/tests`. Lines 2113 and 2120 create and use their own port.

| Line | Change |
| --- | --- |
| 2392 on `dc92dcc8ad` | Removed the pre-start `ss` check of `site.port`. |
| 2396 | Explained which process must own the listener. |
| 2397 | Read the port from `site.address`. |
| 2398 | Read the controller's PID file. |
| 2399 | Asked `ss -Hltnp` for the listeners on that port. |
| 2400 | Required one row containing the exact `pid=<number>,` field. |

Development server (`mvr`), one pytest process at a time. The first six are also in the whole file.

| Selection | Initial load | Passed | Failed | Expected failures | Skipped | Setup errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Four K124 cases, K125 and K128 | 27.09 | 0 | 0 | 6 | 0 | 0 |
| `test_crosscheck_life_2026_12_30.py` | 35.16 | 181 | 0 | 18 | 0 | 0 |
| `test_upgrade_return_2026_12_22.py` alone, once | 19.48 | 35 | 0 | 0 | 0 | 0 |
| Preview comparison, three homeload files, kept figures leave, one exit rights, fourth security review | 34.41 | 65 | 0 | 10 | 0 | 0 |
| All 13 `test_review_security_third*` files | 24.31 | 34 | 0 | 2 | 0 | 0 |
| **22 whole files, counted once** | | **315** | **0** | **30** | **0** | **0** |

I did not force a port collision or run the hosted life, a browser or the whole backend suite. All five pytest
processes ended. The final process list showed no process in the checkout or scratch folder. I removed both
with `mvr --drop`.
