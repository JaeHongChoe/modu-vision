# Seven intermittent failures · 2026-12-30

All new measurements used the development server (`mvr`), CPU only. Load is the one-minute load average. Deliberate boundary cases establish a mechanism without estimating how often it occurs in production.

## 1. R746 · shared test stores

In the recorded order, `backend/tests/test_a_lost_evaluation_starts_one_job_2026_12_25.py::test_eight_requests_at_once_start_one_job[recorded without the file]` changed the session reservation log from absent to zero bytes. Its eight concurrent requests finished. The log survived the next parameter, the following evaluation case, all 14 preview cases and the log case itself. A subsequent training cleared it.

The earlier hosted case failed while building the fixture, before the first tool. An existing `resource_leases.sqlite3-wal` makes the setup omit the reservation store even after the 15 s wait. `ResourceLeases.reading` opens read-only when a log exists and can leave it there with no thread active.

Run the log case twice in one pytest process with the same session store. Before isolation the first passed and left 8,272 bytes in that log, the second failed at the assertion that the store was present (load 13.43). Each comparison now has its own user-data directory and the import-time training manager uses its reservation store. The ledger follows the environment. The before/after comparisons still include both stores. Two overlapping reservation readers, closed with the read-only connection last, left an empty WAL in the shared directory at load 22.18. With that file still present, both successive log cases passed after isolation. This finding concerns the setup of this case only. It does not clear the separate ledger-only scenario in the assistant merge review. The archived account of the two earlier preview failures (`clean-member` and `interrupted_import_and_transfer-admin`) did not identify their changed paths. I could not attribute either one uniquely to the same file. Both were exercised in the full file and in the shuffled order.

## 2. R664 · session clock in the test

`team_server` counts the POST that starts a run as activity. After 60 s `AccountStore.touch` advances last-seen and the idle expiry within the absolute limit, a necessary write for an active session. Polling and the read tool themselves leave the account file alone.

Advancing the fixture clock 60 s between login and `call_every` reproduced the account-file failure on the first run at load 13.43. The branch already froze the clock in the file comparisons (a352e105e6). The separate boundary case now also checks the file changes and their order at 59 s, a poll at 60 s, the starting POST and the tool. No account file was added to an exception list. The same preview passed at +59 s and the separate 60 s boundary case passed (load 22.18).

## 3. Inspection list · test

The individual repeat stays locked for this test. The list can independently return 503 with `records_preparing` when the waiting-record index cannot complete within `operation_trends.begin_complete`'s budget, even with the new short waits. Parsing that refusal as a list hid the status.

With `waiting_records.ready` false and `FILL_SECONDS` zero for just the first list request the real endpoint returned that 503 and the old assertion raised `KeyError: items` (1/1, load 13.43). The test now polls only for that code, using the server's 120 ms interval and four-second budget for starting further requests. It requires 200 and the specific repeat's counts. Other refusals, a missing row or a perpetual 503 fail. The forced first refusal passed after the change (1/1 at load 22.18). No natural failure in 30 runs before the change or 30 after it.

## 4. R755 · Home product defect and neighbour test

A file older than the saved note can pass the list's date shortcut without a digest or a queued read. Certification requires the actual digest, and the normal cache does not yet accept a newly written file. Two equal Home answers could therefore both say no evaluation until another page warmed the cache. A barrier on the single `listed_files` reader could not finish work never submitted to it.

Home now requests the deferred digest when that shortcut would yield `no_evaluation`, and returns its existing unknown state while waiting. No decision rule or stored evidence changed. With digest cache admission held off, the new regression failed on the old product and passed after the change. The neighbour test now requires a known, met criterion, waits behind the reader only if necessary, and still compares the entire set of replies before and after removal.

## 5. Manual quotations · test cost

The message files are parsed as source with a few static imports. Repeated substring scans and wildcard matching dominated the time. The test now reads each manual and referenced server source once, indexes unique labels by adjacent characters, and caches each quotation after the document-specific checks. The original exact, substring and wildcard acceptance rules and all assertions remain, with no timeout change.

| 30 comparisons in one process | Load | Message corpus (ms) | Manual extraction (ms) | Min / median / max (ms) | Failures |
|---|---|---:|---:|---:|---:|
| Before | 13.92–13.01 | 30.9 | 6.6 | 1854 / 1869 / 2098 | 0/30 |
| After, clearing the quotation cache each time | 10.81 | 43.0 | 3.8 | 83 / 85 / 99 | 0/30 |

With no instrumentation the assertion took 120 ms alone at load 25.42 and 125 ms in the whole suite at load 23.56–23.98. The second extraction timer excludes the manual file reads moved to module setup. The corpus timer covers source reading and parsing, not module import or index construction. Neither 30-run sample reproduced the five-second timeout.

## 6. R758 · approval card product defect and test names

There were two defects. Since 4f5fd5dfdd the page renders `target.modelLines` followed by `writeChange.lines`. Only the former names the two models. Checking the latter alone failed again after the numbering change (53.380 s apart, load 23.43). The test now checks both holdout sentences in the latter and each numbered target in order in the former. The old card also compared the whole description including the second and use. The two CPU candidates in one failing search started 57.497 s apart at load 28.14 (1/1 different seconds, also different minutes). An automatic name includes the minute, so crossing it can even give the candidates different names.

`card_models.named` now counts displayed names among all trained models of the project. Each namesake keeps the time and use and gets the shortest distinguishing number starting at six characters. The search test explicitly gives both candidates the same name and still checks both numbers. A fixed one-second difference failed on the old implementation and passes after the change, including a single target with a namesake elsewhere and a shared six-character prefix. Different names receive no number. The isolated file passed with the corrected assertion, 50.335 s apart at load 24.34. A combined run measured 57.220 s apart at load 33.15. Both isolated samples and both concurrent samples crossed seconds. These four training runs establish that the clock boundary is real. The fixed-time regression is the reproducible check.

## 7. Concurrent commit · test measurement

The historical 2.455 s has no per-statement trace. In 30 instrumented runs under load 29.76 to 16.66 all 990 replies agreed, 0/30 crossed two seconds. The slowest decision list took 285 ms wall and 64 ms process CPU beside a 244 ms commit. The slowest report took 973 ms wall and 118 ms process CPU, including two SQLite calls of 229 and 729 ms. A 960 ms decision search spent 930 ms in a SELECT from `pass_stops._inspection` across four commits of 187–210 ms. Several commits and SQLite backoff can matter. No single two-second commit was observed and the earlier outlier cannot be attributed to CPU, disk or a lock with certainty.

The guard still checks lock order and every reply. It records wall time separately and enforces two seconds on the sum of elapsed time less thread CPU inside SQLite execute calls for each reader, including busy retries. This is a conservative estimate for those calls, including disk and descheduling inside SQLite. It excludes HTTP transport, formatting and the writer's own execution. The test requires observed SQL and 33 reads. After the change, 30/30 passed with 990 identical replies at load 22.29–35.98. The largest wall time was 1.457 s and the largest SQLite estimate was 1.430 s.

## Checks

The tested head was `010c1111e8`. On that head `mvr` recorded 1,506 backend passes, 11 skips, 16 expected failures and 8 failures (the same four cases in two orders). These are executions, including repeats. All five requested backend files passed their target cases in isolation and in groups. The isolation runs used the preceding commit for four files as detailed below. At most three pytest processes ran at once.

- On `725ec78284`, separate pytest processes for the five files gave 18 passes for assistant reads, 40 for verdict fixes, 49 for model files, 22 and one expected failure for lock order, and 5 passes and one failure for comparison preview. On `010c1111e8`, the sole change was the comparison assertion. The comparison file passed all 6 with the server cache plugin disabled.
- On `010c1111e8`, 10 passed with the arranged first refusal, adjacent reservation cases, account boundaries, card details and fresh-model regression. Another 60 passed across three processes each repeating the list and lock cases ten times.
- Web unit suite on `010c1111e8`, two workers, 405 files, 3,780 passed and 11 expected failures. This includes the model-number page tests. The manual file alone passed all 8, and the instrumented runs passed 37 each. TypeScript, ESLint and Prettier passed.
- A one-server team browser check with a paused digest reader and two completed model fixtures passed. Viewed Home and the comparison approval card at 1366×768 and 1920×1080. Home read 자동 합격 상태 미확인. The card showed 123456a and 123456b beside the same name, times one second apart, use and the 36-photo scope. Both numbers and actions were visible at both sizes. At 768 px the warning continues below the visible part of the scrolling panel. The separate operation status behind the card displayed only the common six-character prefix. Captures stayed outside the repository.

### Reproduction notes

For the old product, run the two fixed regressions at `876d3a9323` with pytest. For the intermittent cases the measurements used temporary pytest instrumentation. To reproduce the shared-file failure on `cf7513eb87`, parametrize the log case twice in the same process. For the account condition, advance `session_clock[0]` by 60 in the wrapper immediately before `call_every`. For the list, patch the first GET ending in `/inspections` as above and restore the two values before returning the response. No failing assertion was retried.

The deliberately failing nodes were

- `backend/tests/test_assistant_reads_change_nothing_2026_12_22.py::test_no_tool_moves_a_log_that_was_left_beside_a_store[1]` (second invocation)
- `backend/tests/test_assistant_reads_change_nothing_2026_12_22.py::test_no_preview_read_or_refused_card_changes_a_file[without_photo_index-admin]`
- `backend/tests/test_review_verdict_fixes_2026_12_18.py::test_the_inspection_list_does_not_count_a_repeat_still_waiting_to_be_returned_as_a_pass`
- `backend/tests/test_assistant_card_details.py::test_same_name_shows_distinct_training_and_operating_history`
- `backend/tests/test_model_files_unreadable_2026_12_27.py::test_home_waits_for_the_files_of_a_recorded_evaluation`
- `backend/tests/test_assistant_comparison_preview.py::test_comparison_names_the_holdout_before_opening_it` (also temporary parameter `[0]`)

The two initial regression failures ran with 63 passes, including 30 ordinary list reads and 30 concurrent commit cases. The arranged three failures ran with 6 passes. I interrupted the first repeated training measurement by its pytest handle after its first failed search to limit disk use. Its cleanup produced a pytest stash error. No suite count is claimed for it.

### Related coverage on `010c1111e8`

- One-server setup using the existing assistant journey at line 171, one passed. HTTP Home aggregation, three passed. Together with the screen check that is five browser passes.
- The static, approval and related cases had 381 passes, 11 skips for the existing field-settings condition and 13 expected failures. Files under `backend/tests`, without the common `test_` prefix and `.py` suffix, were `assistant_approval_door_2026_12_24`, `assistant_approval_delivery`, `assistant_card_details`, `assistant_cards_name_things_2026_12_29`, `crosscheck_assistant_merge_2026_12_29`, `crosscheck_notices_2026_12_30`, `opened_server`, `service_text_encoding`, `release_gate`, `listed_files_2026_12_28`, `upgrade_report_words_2026_12_30`, `crosscheck_longlocks_2026_12_30`, `crosscheck_heldjoin_2026_12_30`.
- The Home-related files had 265 passes. The files were `assistant_collection_pages`, `copy_notices_are_told_2026_12_25`, `crosscheck_explain_merge_2026_12_28`, `field_evidence`, `home_retrain`, `inspection_runs`, `may_inspect_2026_12_25`, `review_counts`, `review_verdict_third_2026_12_19`, `today_model_action`, `watch_intake_2026_12_30`, `weak_model_no_pass_2026_12_25`.
- For R746 the earlier hosted order up through the error (run 52686859926, part 2) was `crosscheck_paths`, `held_files_2026_12_27`, `no_page_compares_photos_2026_12_25`, `evaluation_identity_2026_12_29`, `api_v2`, `crosscheck_held_2026_12_28`, `one_press_one_thing_2026_12_29`, `label_save_form_2026_12_29`, `a_lost_evaluation_starts_one_job_2026_12_25`, `assistant_reads_change_nothing_2026_12_22`.
- The 14 files excluded from public snapshots had 41 passes and two expected failures.
- The first attempt let the server randomize order. At load 22.59 on entry the verdict, model-file, comparison and lock-order files together had 117 passes and one expected failure. The ten files including assistant reads had 313 passes and four failures. All 14 previews and the log case passed. The trace showed `test_first_results_of_a_new_model_are_told_and_not_kept` leaving an empty reservation WAL. It persisted through the next 12 previews. This test ran after the log case in the hosted order, so it cannot identify that run's first writer. In the other process `test_unwatched_training_can_be_compared_and_described` also left an empty WAL.

With the server shuffle and cache plugins disabled (`-p no:randomly -p no:mv_free_apps`), the same ten files in the recorded order had 313 passes and the same four failures at an initial load of 19.76. All 18 assistant cases passed. The session WAL was present and empty both before and after the log case. No reading tool moved any of the fixture logs.

The four failures all stopped in `test_evaluation_proves_its_photos_2026_12_25.py:112`. The training stand-in expected exit code 3. The worker first reported missing or damaged pretrained classification weights. No model was downloaded and none of the page assertions ran in those cases.

- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_no_page_compares_photos_itself[classification]`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_a_model_is_not_designated_on_a_photo_that_is_another_one[classification]`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_what_is_not_known_yet_never_reads_as_good[classification]`
- `backend/tests/test_no_page_compares_photos_2026_12_25.py::test_the_time_of_a_new_model_is_measured_after_the_job_of_its_page[classification]`

## Limits and cleanup

The whole backend suite was left for integration. No hosted tests, full assistant browser suite or physical installation were run. The browser checks used one team server at a time for the assistant and the standard HTTP test setup for Home. No GPU or pretrained files were requested for download. The original 2.455 s read and the two earlier preview paths remain unverified as described above.

I tracked the pytest, training, web check and browser commands by handle. The first training measurement was interrupted as described above. Other commands exited and the browser fixtures stopped their servers. A final process listing showed only the inspection shell in this checkout. `mvr --drop` removed both the server worktree and its temporary data. No detached measurement or test process remains.
