# Backend test processors · 2026-12-30

**One of five files averaged over two cores before the limit. None did afterwards.** Photo inspection used 88% less CPU time. On the development server (24 logical CPUs, 16 physical cores), `mvr` timed one fresh pytest per file serially, GPU hidden, OpenMP and OpenBLAS at two. Cores = GNU time (user + system, including waited children) / elapsed. Load is the one-minute average at batch boundaries. File names omit `backend/tests/test_` and `.py`.

| Before · file | Path opening the pool | Wall s | CPU s | Cores | Load |
|---|---|---:|---:|---:|---|
| photo_hold_gap_2026_12_22 | Folder and line classifier, default ONNX session | 766.37 | 5062.02 | 6.61 | 34.52→34.34 |
| inspection_throughput_equivalence | Fresh classifier and patch sessions | 20.92 | 10.70 | 0.51 | 20.29→22.79 |
| model_input_orientation_2026_12_22 | Isolated frozen fit, then classifier | 72.10 | 36.22 | 0.50 | same |
| model_binding_2026_12_22 | Training, then bound classifier | 48.54 | 63.84 | 1.32 | same |
| classification | Torch forward and backward | 10.15 | 10.70 | 1.05 | 22.99→23.00 |

| After · same path, load 23.04→21.82 | Wall s | CPU s | Cores | Wall change |
|---|---:|---:|---:|---:|
| photo_hold_gap_2026_12_22 | 824.51 | 605.11 | 0.73 | +7.6% |
| inspection_throughput_equivalence | 20.79 | 7.82 | 0.38 | −0.6% |
| model_input_orientation_2026_12_22 | 68.95 | 27.99 | 0.41 | −4.4% |
| model_binding_2026_12_22 | 44.69 | 32.54 | 0.73 | −7.9% |
| classification | 11.30 | 12.01 | 1.06 | +11.3% |

Photo baseline f2572c36f3 predates the merge. Other baselines used bae7f5aef5 setup. Final runs used 7c17d261ce. Loads differed. Pinning whole processes slowed equivalence and orientation 22% and 25% (load 22.77→26.81). Tests now cap each library at two threads (f9efb4d18a). Pools can overlap. Set `MODU_TEST_THREADS=3` for a named case run separately.

## Product, unchanged

Under `backend/engine`, `getitune_runtime.py:59,67` → `inspection_session.py:75` and export verification `getitune_fit.py:378` leave [ONNX Runtime defaults](https://onnxruntime.ai/docs/performance/tune-performance/threading.html) in place. Each session can spin on 4/8/24 threads on 4/8/24 **physical** cores. At load 19.86→20.05 with 20 logical CPUs allowed throughout, a classifier added 15 threads before and one after. OpenCV reported 20→2, Torch intra/inter 2/16→2/2. All 130 generated labels and scores matched exactly. No changed count or order surfaced.

These counts apply to all three core counts.

* **Four** for Torch in `getitune_fit.py:184`, `dense_patch_fit.py:351`, `patchcore_fit.py:142`, `enhancement_train.py:85`, `worker_preflight.py:324` and for ONNX in `patch_runtime.py:39`, `patchcore_runtime.py:15`, `segmentation_runtime.py:74`, `enhancement_runtime.py:32,61`.
* **Three** in `frozen_classifier_fit.py:52`, **two** in `ocr_train.py:63,83` and by default in `anomalib_fit.py:127,186` (OpenMP), **one** in `backend/training_cli.py:46`. The isolated fit ignores PYTHONPATH (`getitune_adapter.py:220`). Loader workers default to zero (`dataset_loaders.py:1583`, `getitune_fit.py:156`, `rfdetr_fit.py:88`).
* `backend/api/routes_training.py:588,796` controls training admission and queue priority. `shared_scheduler.py:317` bypasses the family lease for CPU. Under `backend/api/v2`, `line_inference.py:35` has one worker, `evaluation_jobs.py:53` four. No CPU time is reserved for the line. A four-thread fit can occupy four cores. Concurrent line latency was not measured.

**Verification.** `mvg pytest` 52719135557 had 1,224 passed, 20 skipped, 18 xfailed, one failure. `backend/tests/test_site_time_guard.py::test_the_places_no_syntax_shows_are_still_there` also failed with the original setup. `docs/rebuild/site-time-exceptions.json:33` names `pending_rows` after the call moved to `_watched_rows` (`inspection.py:532`). Full backend deferred to integration.

<details>
<summary>Runs and scope</summary>

* Final `mvr` timings including `native_thread_limits` had 262 passed, 14 xfailed. The three-thread override passed (1). Three focused files covering native pools, disk and worker failure also passed (10). All 14 withheld `test_review_security_third*` and `test_review_security_fourth*` files had 41 passed, 2 xfailed. No other skips or failures in those runs. The original-setup probe and site-time guard with `-p no:mv_free_apps` had 71 passed, one failure above. No test process remained. Removed server checkout with `mvr --drop`.
* Earlier pinned `mvg pytest` 52698881460 and 52716489377 had respectively 1,087/1,097 passed, 17/17 skipped, 14/18 xfailed and the same single failure each. `mvg engine` 52703591530 passed all three training-round cases. Final engine check 52722642187 for training rounds and detection was pending at handoff.
* The 54 files in the final hosted selection were `native_thread_limits`, `photo_hold_gap_2026_12_22`, `model_input_orientation_2026_12_22`, `inspection_throughput_equivalence`, `training_rounds_engine`, `model_binding_2026_12_22`, `anomaly_session_reuse`, `classification`, `anomaly`, `anomaly_offline_reconstruction`, `training_engine`, `training_review_regressions`, `automated_trials`, `automl_trainer`, `core_execution_recipes`, `core_cohort_recipes`, `service_s4_05_calibration`, `segmentation`, `v2_model_timing`, `v2_enhancement`, `flow_runtime_process`, `training_recipes_isolated`, `acceptance_gpu_loss`, `engine_lazy_imports`, `getitune_journey`, `isolated_worker_imports`, `photo_check_2026_12_22`, `acceleration`, `steady_disk`, `opened_server`, `service_failure_matrix`, `acceptance_rollback_2026_12_22`, `server_care_systemd_2026_12_22`, `service_s1_05`, `source_ci_model_lanes`, `studio_cli_workflow`, `upright_everywhere_2026_12_22`, `browser_project_mode`, `crosscheck_late_fourth_2026_12_30`, `crosscheck_verdict_second_2026_12_19`, `every_shared_reason_ends_in_a_round_2026_12_25`, `finished_apps_are_freed`, `line_pass_not_released_2026_12_22`, `project_migration`, `release_gate`, `release_lock_line`, `select_tests`, `service_s0_08`, `service_s1_09`, `site_time_2026_12_24`, `site_time_guard`, `start_count_2026_12_29`, `test_store_isolation`, `v2_operation_trends`.

</details>
