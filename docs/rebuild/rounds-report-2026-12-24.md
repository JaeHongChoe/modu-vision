# Report: a training never keeps a round that gives every photo the same answer (S151, S152; branch `fx-rounds-1`, 2026-12-24)

A "round" is one pass over the training photos (회차). After some rounds the engine judges the validation photos, and the training keeps the model of one of those rounds. "Missed" is a defect taken for a good part. "Rejected" is a good part taken for a defect. The "feature model" is the ready-made network behind the default fast classifier (빠른 분류). In every pair below the first number is missed defects and the second is rejected good photos.

**Three rounds of work.** Sections 1 to 9 describe the first round. The second round changed the rule, the sentence, the sample and the step list; section 10 describes it. Section 11 lists what was open after it, with what has been done since. Section 12 describes the third round, which followed the measurements; where it differs from an earlier section, section 12 holds.

## 1. The short version

- A round that gives all validation photos one answer is no longer kept. If only such rounds exist, the training ends as failed and says "학습하지 못했습니다" with what to do next.
- The comparison table puts a model that took every good photo for a defect last, with a red mark that says so.
- The decided order can now keep a round that misses a defect where a round without a miss existed. In trainings on photos with hard-to-see defects that happened in 4 of 12 runs. The round kept there misses 1, 1, 2 or **6 of 10** defects; the old order kept a model that rejected every good photo. Section 2 has every run.
- **Three things needed a decision or a change elsewhere** (section 6): the product's own sample ended as failed on an installation without the feature model's file (solved in the second round); an automatic search stops as a whole when its first candidate ends this way; and tests in files held by waiting branches fail until they are changed (six backend cases, six browser cases).

## 2. What was kept before, and what is kept now

All runs used the product's engine script on the CPU, EfficientNet-B0 without a pretrained file, and drawn photos. "Before" is what the old order (fewest missed, then fewest rejected, then earliest) picks from the same list of rounds; the training itself does not depend on the order.

**Faint defects**: 40 photos of each kind, 10 of each in validation, 20 rounds, 128 px. The defects run from a clear mark to one that can hardly be seen.

| Seed | Validated rounds (missed, rejected) | Kept before | Kept now |
| --- | --- | --- | --- |
| 1 | (10,0) (0,10) (2,10) (2,7) (6,3) | (0,10) rejects everything | **(2,7)** |
| 2 | (10,0) (3,2) (1,9) (1,10) (1,1) | (1,1) | the same |
| 3 | (10,0) (0,10) (1,5) (2,9) (4,6) | (0,10) rejects everything | **(1,5)** |
| 4 | (10,0) (0,5) (4,4) (2,7) (5,0) | (0,5) | the same |
| 5 | (10,0) (4,7) (0,9) (5,8) (2,1) | (0,9) | the same |
| 6 | (10,0) (9,0) (2,6) (7,0) (7,0) | (2,6) | the same |
| 7 | (10,0) (3,8) (5,1) (5,1) (7,2) | (3,8) | the same |
| 8 | (10,0) (2,9) (7,3) (5,2) (2,9) | (2,9) | the same |
| 9 | (10,0) (1,8) (0,7) (7,0) (7,0) | (0,7) | the same |
| 10 | (10,0) (0,10) (8,2) (6,2) (8,0) | (0,10) rejects everything | **(6,2)** |
| 11 | (10,0) (1,10) (2,8) (6,5) (6,1) | (1,10) | the same |
| 12 | (10,0) (1,5) (0,10) (4,4) (5,3) | (0,10) rejects everything | **(1,5)** |

So in 4 of 12 runs a round with missed defects is now kept where a round without a miss existed, and in all four that round rejected everything. Seed 10 is the uncomfortable one: the model now kept misses 6 of 10 defects. It is what the decided order gives, because no other round missed fewer. A person who reads only "a model was made" would not see it; the counts are in the model's record and in the results.

The rule of the first round removed only rounds with exactly one answer; since the second round it also removes a round that finds no defect. None of the rounds kept in these tables is of that kind. Seeds 5, 8 and 11 keep models that are nearly as useless: (0,9), (2,9) and (1,10) of 10. That is unchanged from before and outside what was decided.

**Clear defects**: 45 photos of each kind with a black square on the defects, 12 of each in validation, 25 rounds, 224 px, seeds 1 to 6. Every run had a round with (0,0), and before and now keep the same one. The new order changed nothing in 6 of 6.

**One defect that is the very picture of a good photo**: 12 photos of each kind for training, 4 of each in validation, one of the validation defects identical to a good photo, two clear colours, 40 rounds, 64 px. 24 runs: six seeds with each of four class weights. A model that has learned these photos misses exactly that one defect. In 13 of 24 runs the old order kept (0,4), which rejects everything, and the new order keeps **(1,0)**: one of four defects missed, no good photo rejected. In the other 11 runs no round rejected everything, and before and now keep the same (1,0).

**Single runs**

| Photos | Validated rounds | Kept before | Kept now |
| --- | --- | --- | --- |
| 16 of each kind, two colours, 64 px, 30 rounds | (0,4) (0,4) (0,0) (0,0) (0,0) (0,1), 4 of each | (0,0) | the same |
| 48 of each, two colours, 64 px, 15 rounds | (0,12) (0,12) (0,0), 12 of each | (0,0) | the same |
| 112 of each, two colours, default 5 rounds, 224 px | (0,27), 28 of each | (0,27) | the same |
| 16 of each, two colours, one defect that looks good, 30 rounds (first form of the engine test) | (0,4) (0,4) (1,4) (0,4) (1,0) (1,0) (1,0), 4 of each | (0,4) rejects everything | **(1,0)** |
| 16 of each, both kinds the same picture, default 5 rounds | (0,4) | (0,4) rejects everything | **no model, failed** |
| Two colours, 5 rounds, two runs; and 64 px, 20 rounds, one run | (0,4) each time | (0,4) rejects everything | **no model, failed** |

The last row matters. Those photos are easy to tell apart, but a network that starts from nothing needs about a hundred steps before its answers differ. Without the pretrained file, short trainings on few photos therefore now end as failed where they used to hand over a model that rejects everything.

## 3. Each point, where it is, and the test that proves it

| Point | Where | Test |
| --- | --- | --- |
| 1. No round with a single answer is kept; otherwise the order as before | `backend/engine/training_rounds.py`: `tells_nothing` (called `same_answer` in the first round), `kept_round`; called in `backend/engine/getitune_fit.py:287-291` | `test_training_rounds.py::test_the_kept_round_tells_the_two_kinds_apart`, `::test_the_round_kept_so_far_is_the_round_kept_at_the_end`; with the engine `test_training_rounds_engine.py::test_a_round_with_a_missed_defect_beats_the_round_that_rejects_everything`, which also judges the validation photos again with the exported model |
| 2. No round left: failed, with a reason | `getitune_fit.py:356-359` ends with exit code 23 (since the second round 24 when the training started from learned weights) and writes no model; `backend/api/v2/training_history.py:77-79` turns that code into the sentence; the sentence is `NOTHING_LEARNED` in `training_rounds.py` and `web/src/messages.rounds.ts` | `test_training_rounds.py::test_no_round_is_kept_when_none_tells_the_kinds_apart`, `::test_a_training_without_a_kept_round_fails_with_a_reason_and_a_next_step`, `::test_members_read_the_reason_too_but_no_worker_text`; with the engine `::test_a_training_that_only_gives_one_answer_ends_as_failed_with_the_reason`; in the browser `web/e2e-http/training-rounds.spec.ts`, first test |
| 3. The kept round records its counts | `getitune_fit.py:291`: `checkpoint_selection` has `epoch`, `missed`, `rejected`, `defects` as before, and now `goods` | the engine test of point 1 |
| 4. Validation photos of one kind | section 4 | `test_training_rounds.py::test_with_defects_alone_only_a_round_that_finds_none_is_dropped`, `::test_validation_photos_without_a_defect_decide_nothing`; with the engine `::test_validation_photos_of_one_kind_still_end_with_a_model` |
| 5. Comparison table | `web/src/domain/comparisonOrder.ts`; `web/src/screens/train/ComparisonView.tsx` | `comparisonOrder.test.ts` (the walk's case, ties, unknown counts), `ComparisonView.test.tsx`, `training-rounds.spec.ts`, second test |

Failure is reported the way every engine failure is: a non-zero exit code. The failure code sent to the page is `unknown`, because the list of codes is in a file held by a waiting branch. Non-administrators normally do not see the detail of an `unknown` failure. They do see this one, because it is the product's own sentence and contains nothing of the server (`training_history.py:205-207`).

In the table, the red mark appears only where the counts prove it: every good photo of the comparison was judged and every one was taken for a defect. If a model without that mark is not the one with the fewest misses, nobody gets "놓친 불량 공동 최소". The caution about re-checks now says which model it is about, once for each such model. When the compared models have different correct answers, the table does not rank and I left its order alone.

## 4. Validation photos of one kind only

- **Only defects** (changed in the second round). A round that finds none of the defects is not kept, and a training with only such rounds ends as failed. Among the others the round with the fewest missed defects is kept, the earliest of equals. A model that calls every photo a defect is therefore still kept here: without a good photo it cannot be told from a model that learned. In the first round nothing was dropped in this case.
- **Only good photos.** `kept_round` returns nothing, so `getitune_fit.py:362` takes the round GetiTune chose by its own score. The training does not fail.
- **No good label chosen** (sorting into kinds): the counts stay at zero and GetiTune's own choice is used, as before.

## 5. What the search and `automatic_training.winner` have to call later

- `search_jobs.select` (`backend/api/v2/search_jobs.py:262`) should drop candidates for which `training_rounds.tells_nothing` is true, before `rank` and before `automatic_training.winner`. If none is left, it should finish as failed with the sentence of `NOTHING_LEARNED`. `tells_nothing` needs `missed`, `rejected`, `defects` and `goods`. The candidate's validation record calls the second one `flaggedGood` and does not hold the number of good photos.
- This matters because the default fast classifier, the patch model and segmentation do not train through `getitune_fit.py`'s classification counts. My rule never sees them, so a search can still pick one that rejects everything.
- `search_jobs.run` (line 330-340) ends the whole search as failed when the **first** candidate fails, and goes on only after later ones. See section 6.

## 6. What needs a decision or a change in a file I may not touch

1. **The product's sample** (solved in the second round, section 10 point 2). "샘플로 시작" trains 24 photos for five short rounds. With the feature model's file on the server it trains the fast classifier and ends well (run on the development server). Without that file it trains a network from nothing, and it now ends as failed (run on the hosted machine). Before, it handed over a model that gave every photo one answer. A first-time user on a bare installation meets this. I changed the sample's test so that it expects each outcome in its case; whether the sample may need the file, or needs a longer recipe, is for the owner of the product.
2. **Automatic search.** If candidate 1 learns nothing, the search ends there and the other candidates are never trained, although one of them might learn. In `search_jobs.py:332`, `index > 0` would have to let a first candidate that learned nothing pass on as well, and `winner`, which takes the first row as its baseline, would have to cope with its absence.
3. **The page line that shows the sentence.** `web/src/components/TrainingNotices.tsx`, `FailureReason`, lines 110-122 (held by `ds-simple-1`). The page already shows the full sentence, but as one text under the label "할 일", since the server sends cause and next step together. To show them apart: add a code such as `nothing_learned` to `FailureCode` (`backend/api/v2/response_models.py:29`), regenerate the API types, return it from `training_history.explain`, and give `causes` in `web/src/messages.trainingState.ts` the entry `rounds.failure.reason` with `rounds.failure.nextFromNothing` or `nextFromWeights`.
4. **Tests in held files.** They train on photos nothing can be learned from, or for too few steps, and expect a model. They fail once this branch is joined, until they are changed.
   - Backend, with a tested change ready in `rounds-held-tests-2026-12-24.patch` beside this report (`git apply` it): `test_automatic_training.py::test_budget_from_training_endpoint[2]` and `[4]`, `test_automatic_training_restart.py::test_automatic_training_continues_after_a_restart_and_candidates_get_test_photos`, `test_v2_enhancement.py::test_classification_recipe_training_and_prediction`, `test_assistant_product_journeys.py::test_build_from_folder_report_misses_and_download_package` and `::test_search_three_and_keep_fewest_misses`. The patch uses the new helper `backend/tests/learnable_photos.py`.
   - Browser (a tested change exists since the second round, section 10 point 4): `web/e2e-http/training.spec.ts:84`, `operation.spec.ts:839` and `enhancement.spec.ts:163` expect two models after an automatic training and now get one; `training-curves.spec.ts:112` trains three rounds; `status-reads.spec.ts:330` starts a search that now ends as failed; `progress-time.spec.ts:154`, see the next point. The three-round training needs 30 to 40 rounds with learning rate 0.01. The automatic ones need about 160 photos of each kind in two clear colours, because the automatic plan takes no other recipe (that number worked in the backend tests).
5. **What those browser tests show about the product.** Without the pretrained file, the second candidate of an ordinary automatic training learned nothing in projects of 20 to 120 photos. Such a training used to end with two models to compare and now ends with one, plus a failed candidate that says why. Also, when the **last** candidate fails, the step list on the training page went from "검증" back to "모델 학습 · 학습 준비 중" for a moment. The second round repaired that (section 10 point 5).
6. **Leftovers to delete when free.** `sortComparison` and `bestMarks` in `web/src/domain/training.ts`, and `compareOrder`, `compareCriterionOrder` and `reviewMostly` in `web/src/messages.ts`, have no user but their own tests.

Also worth knowing: `scripts/rebuild/journey_smoke.py`, a hand-run script, trains on photos that are the same in both classes and will stop at "failed" on a machine without model files. Research scripts that call `getitune_fit.py` directly will meet exit codes 23 and 24. Models made before this change have no `goods` in their record.

## 7. What I ran

The code of the last commit is the code that the last engine run and the last `training-rounds.spec.ts` run used; I only rearranged the commits afterwards. The other rows ran on earlier states of this branch, which differ from it only in tests and documents.

"Server" is the development server, on its CPU. "Hosted" is a hosted machine with four cores and no GPU; the number is its run. Its engine job has no model files at all. Its browser jobs have the feature model's file, but no pretrained file for the network.

| What | Where | Result |
| --- | --- | --- |
| `test_training_rounds.py`, `test_training_rounds_engine.py`, `test_v2_training_failures.py`, `test_training_failure_wording.py`, `test_v2_training_curves.py`, `test_isolated_worker_imports.py`, `test_dense_auto.py`, `test_acceptance_model_import.py`, `test_crosscheck_perf_2026_12_20.py`, `test_service_s4_04_selection.py`, `test_yolox_scratch_start.py`, `test_quality_real_data.py`, `test_v2_training_options.py`, `test_quality_default_classifier.py` | server | 220 passed |
| `test_training_rounds_engine.py`, `test_getitune_journey.py`, `test_quality_real_data.py`, `test_v2_training_options.py::test_advanced_journey`, and with the patch on top the held cases of `test_v2_enhancement.py` and all of `test_assistant_product_journeys.py` | server | 46 passed |
| The three held automatic cases with the patch, and `test_sample_project.py`, with the feature model switched off | server | 7 passed; with the feature model the three also pass |
| Engine tests before any older test was changed | hosted, 51397262480 | 149 passed, 12 failed, 3 skipped: ten older trainings on photos nothing can be learned from, the sample, and my own engine test, which depended on the machine's rounding |
| The same after the first repair | hosted, 51418608345 | 71 passed, 2 failed, 2 skipped: 20 rounds were too few for one small training on that processor, and my engine test needed a reject-everything round that did not come. The small recipe now has 40 rounds, and the engine test goes through fixed seeds until one shows such a round |
| Engine tests as they are now: `test_training_rounds_engine.py`, `test_getitune_journey.py`, `test_quality_real_data.py`, `test_v2_training_options.py`, `test_sample_project.py` | hosted, 51428889635 | 73 passed, 2 skipped |
| Web: typecheck, lint, unit tests, build | hosted, 51417762275 | passed |
| Browser specs with the stand-in backend: `train`, `compare-photos`, `contracts`, `training-failure-wording`, `training-state`, `today` | hosted, 51422128382 | 41 passed, 1 failed: `training-state.spec.ts` (불량 위치 검출은 유형 선택과 …), which checks that the start button of the defect-location page fits in the window. I did not touch that page; the whole file passes on the server (5 passed) |
| `training-rounds.spec.ts` as it is now | server | 2 passed |
| 34 browser specs of `web/e2e-http` that train or mark a good label | hosted, 51406521346 | 126 passed, 9 failed: the six of section 6 point 4; the second test of `training-rounds.spec.ts`, which relied on what a tiny model answers and was changed; `journey.spec.ts` (이상 영역 찾기), which that machine cannot run; `trends.spec.ts` (운영 추이), next row |
| `training-rounds.spec.ts` and `trends.spec.ts` | hosted, 51425106430 | 10 passed. After that run I only raised the rounds of its two small trainings from 20 to 30 |
| Team server specs that train: `line-resume`, `line-review`, `photo-work`, `rehearsal`, `review-claude-guard`, `second-check`, `team`, `waiting-pass` | hosted, 51415116500 | 18 passed, 1 skipped |

The training runs of section 2 were direct calls of the engine script on the server; the script that made them was temporary and is not in the repository. While I worked, one browser run of mine on the server hung on a wrong wait in my own test. I ended its two processes by their numbers. No process of mine is left, and my working copy on the server is removed.

Not run: the whole backend suite (as told), `test_getitune_cuda.py` and any other GPU run.

## 8. What I looked at

Screens from `training-rounds.spec.ts`, taken against a real server at 1366x768 and 1920x1080.

- **Comparison table, both sizes.** The usable model is first with "놓친 불량 공동 최소" and "동률 중 과검출 최소". The other is last with the red "✕ 양품 3장을 모두 불량으로 봄", and the caution below the table names that model. Nothing is cut off or pushed out of the table. The answers on this page are staged: both models were really trained, and the test rewrites their answers in the server's reply. The training no longer produces such a model, and what a tiny model answers differs from machine to machine.
- **Failed training, both sizes, and the start page "오늘", both sizes.** The full sentence is readable, wraps in two lines, and the button to the training page is below it. The label "할 일" stands before the cause as well; point 3 of section 6 removes that.

## 9. Open

- What section 11 lists.
- Nearly useless rounds such as (0,27) of 28 are still kept (section 2). Whether "nearly every good photo rejected" should count as "learned nothing" was not part of the decision.
- All counts come from drawn photos. I ran nothing on customer photos.
- `AGENTS.md` was not in this tree; I followed `CONTRIBUTING.md` and the code guide.

## 10. Second round

Policy behind every point: a defect must not be missed, and some over-inspection is acceptable. The two commits that matter for the rule are "A training never keeps a round that finds no defect …" and "A round that finds no defect is not kept either when every validation photo has one".

### Point 1: a round that finds no defect is never kept

`tells_nothing` in `backend/engine/training_rounds.py` decides it. A round is dropped when it missed every defect, whatever it did with the good photos, or when it called every photo a defect. If no other round is left, the training ends as failed. A round that misses only some of the defects can still be kept.

| Validation photos | Validated rounds (missed, rejected) | Kept in the first round | Kept now |
| --- | --- | --- | --- |
| 10 defects, 10 good | (0,10) (10,1) | (10,1), a model that misses every defect | no model, failed |
| 10 defects, 10 good | (10,0) (0,10) (10,3) | (10,3), the same | no model, failed |
| 10 defects, 10 good | (0,10) (9,0) (10,3) | (9,0) | (9,0) |
| 4 defects, no good photo | (4,0) (4,0) | (4,0), a model that misses every defect | no model, failed |
| 4 defects, no good photo | (4,0) (1,0) (0,0) | (0,0) | (0,0) |
| no defect | any | not decided here, the engine's own choice | the same |

Tests: `test_training_rounds.py::test_a_round_that_finds_no_defect_is_never_kept`, `::test_with_defects_alone_only_a_round_that_finds_none_is_dropped`, `::test_validation_photos_without_a_defect_decide_nothing`. The engine test `::test_validation_photos_of_one_kind_still_end_with_a_model` now trains 40 rounds instead of 5: after 5 rounds the small network may still call everything good, and that is now a failure.

**What this branch does not cover.** The rounds are counted in `getitune_fit.py` (`on_validation_batch_end`) only where the training knows which label is the good one (`normal_ids`). Only a classification training is given that (`getitune_adapter.py:118`, from `routes.py`, where `normal_classes` is set for the task `classification`).

| Project and trainer | Does the rule reach it |
| --- | --- |
| Classification with a good label (양품/불량, or several kinds with one good label), EfficientNet-B0 or B3 through `getitune_fit.py` | yes |
| Classification without a good label (종류 분류) | no: nothing is a defect there, no round is counted |
| Classification with the fast classifier (`frozen_classifier_fit.py`) or a patch model (`patch_classifier_fit.py`, `dense_patch_fit.py`) | no: they do not have such rounds |
| **Defect positions** (불량 위치 검출), through `getitune_fit.py`, `oriented_fit.py` or `rfdetr_fit.py` | **no: no round is counted at all.** The kept round is the one with the best `val/mar_100`, a score of the engine. A detection model that finds not one defect still comes out of the training as trained |
| Defect areas (불량 영역 분할), through `getitune_fit.py` or a patch model | no, for the same reason |
| Unusual areas (이상 영역 찾기), `patchcore_fit.py`, `anomalib_fit.py` | no: it learns from good photos only |

The second half of S151, at the merge, therefore has to judge the finished candidates by their validation answers for all these kinds.

### Point 2: the product's sample ends with a model (way a)

The sample now trains with its own recipe when two things are true: the server has no pretrained file for the network that will be trained, and nobody chose settings (one click, or a candidate of the automatic training). The recipe is input size 128, 4 photos at a time, learning rate 0.01, 60 rounds, no early stop. Every value is inside the ranges a customer can choose in 고급 학습. The sample is offered under the same conditions as before. The code is `backend/api/v2/sample_recipe.py`, called at one place in `_start_training` (`routes.py`). A person who chooses settings for the sample gets exactly those. If somebody adds photos to the sample, the number of steps stays about the same, so the training does not get longer without limit. The training times of the sample are kept apart from those of other projects, because the training page estimates a training from earlier ones of the same size. The default recipe of customers' own trainings is unchanged.

**Choosing the recipe** (development server, engine script alone, four cores for each run, 9 photos of each kind for training and 3 of each for validation, a different division for each seed):

| Recipe | Seed | Wall time | Validated rounds (missed, rejected), of 3 and 3 | Kept |
| --- | --- | --- | --- | --- |
| **128 px, 4 at a time, rate 0.01, 60 rounds (chosen)** | 1 | 49 s | (3,0) (3,0) (3,0) (0,3) (0,3) (0,3) (0,3) (0,1), then seven times (0,0) | (0,0) |
| | 2 | 36 s | (3,0) (0,3) (0,3) (0,2) (0,3) (3,3) (0,3), then eight times (0,0) | (0,0) |
| | 3 | 36 s | (3,0) (0,0) (0,0) (0,3) (0,3) (0,0) (0,0) (0,1) (0,1), then six times (0,0) | (0,0) |
| 224 px, 4 at a time, rate 0.0049, 40 rounds | 1 | 62 s | (3,0) (3,0) (0,3) (0,0) (0,0) (0,3) (0,3) (0,2) (0,0) (0,0) | (0,0) |
| | 2 | 57 s | (3,0) (3,0) (0,3) (0,0) (0,3) (0,0) (3,0) (0,3) (0,3) (0,3) | (0,0) |
| | 3 | 55 s | (3,0) (3,0) (0,3) (0,3) (0,3) (0,3) (0,0) (0,3) (0,3) (0,0) | (0,0) |
| 224 px, 4 at a time, rate 0.01, 40 rounds | 1 | 189 s | (3,0) (3,0) (1,0) (0,3) (0,2) (0,2) (0,0) (1,0) (0,0) (0,3) | (0,0) |

All seven finished runs end with a model that tells the kinds apart. The chosen recipe is the fastest, and it is the only one whose answers stay right until the end; the others still jump between good and useless in the last rounds and depend on luck. Two more runs of the last recipe did not finish: my script had put them on the same four cores, where they held each other up, and I stopped them. The 189 seconds of its first run were measured on those shared cores too, so they say nothing about the recipe.

**The chosen recipe on the hosted machine** (four cores, no model file, run 51441903187; the whole way through the product: make the sample, press start, wait for the end):

| Seed | Wall time | Kept round | Its answers on the sample's 3 defects and 3 good photos (missed, rejected) |
| --- | --- | --- | --- |
| 1 | 54.0 s | 16 | (0,0) |
| 2 | 52.5 s | 8 | (0,0) |
| 3 | 51.4 s | 20 | (0,0) |
| 4 | 49.8 s | 20 | (0,0) |
| 5 | 49.9 s | 20 | (0,0) |
| 6 | 49.7 s | 20 | (0,0) |
| the product's own seed | 49.8 s | not read out | a model, the test passed |
| automatic training, two candidates | 102.9 s | not read out | both candidates ended with a model |

An earlier run on another hosted machine (51437088868) had seven seeds, one single training and one automatic training. All ended with a model. That machine was slower: a whole test took 82 to 88 seconds for one training and 171 seconds for the automatic one, including the start of the program. So way (a) holds: every run ends with a model that tells the two kinds apart, and one training stays well within 180 seconds. An automatic training is two trainings, and its test allows twice that time.

The lists of all validated rounds could not be read back from the hosted machine; for those of the engine script see the table before.

Tests: `test_sample_project.py::test_the_sample_ends_with_a_model_wherever_it_is_offered` runs one training and the automatic training, each with and without the feature model, expects a model in all four and prints the wall time; the two cases with the feature model are skipped on a machine that does not have its file. `::test_the_sample_recipe_fills_in_only_what_nobody_chose` holds the conditions. In the browser, `training-rounds.spec.ts` starts the sample with its button and expects both candidates to end with a model.

**Proposal, not built: another default for small projects without the file.** Five rounds at 8 photos a time are far too few steps for a network that starts from nothing. In the first round clearly different photos needed about 160 of each kind to be learned by the ordinary automatic training. The sample recipe learns from 9 of each kind because it makes about 300 small steps. If a customer's project has fewer than about 160 training photos of each kind and no file is installed, a floor of about 300 steps with 4 photos at a time and learning rate 0.01 would be the matching default. What speaks for it: the numbers above. What is missing: these are drawn photos with an obvious defect. On faint defects (section 2) 20 rounds gave weak models whatever the recipe, so this needs a measurement on real photos first.

### Point 3: what the failure sentence advises

The engine now ends with one of two exit codes, so the record itself says how the training started: 23 without learned weights, 24 with a pretrained file or an earlier model's weights. The sentences are in `training_rounds.py` and `web/src/messages.rounds.ts`; `comparisonOrder.test.ts` holds the two places equal.

- The cause, for both. Old: "학습하지 못했습니다. 모든 회차의 모델이 검증 사진 전체에 같은 판정을 내려 보관할 모델이 없습니다." New: "학습하지 못했습니다. 양품과 불량을 가려낸 회차가 없어 보관할 모델이 없습니다." I changed the cause because the old one is not true for a round like (10,3).
- What to do, without a file: "이 학습은 사전 학습 파일 없이 진행했습니다. 먼저 관리자에게 파일 설치를 요청하십시오. 관리자는 ‘고급 학습’의 모델 목록에서 설치 상태를 확인할 수 있습니다. 그다음 이름표를 확인하고 양품과 불량의 차이가 분명한 사진을 늘려 다시 학습하십시오. 그래도 같으면 학습 강도를 ‘꼼꼼하게’로 정하십시오."
- What to do, with a file: "이름표를 확인하고 양품과 불량의 차이가 분명한 사진을 늘려 다시 학습하십시오. 그래도 같으면 학습 강도를 ‘꼼꼼하게’로 정하십시오."
- Old, for both: "이름표를 확인하고 양품과 불량 사진을 늘린 뒤 학습 강도를 ‘꼼꼼하게’로 정해 다시 학습하십시오. 반복되면 서버의 사전 학습 파일 상태를 관리자와 확인하십시오."

**Where an administrator finds the state.** The page 관리 → 사전 학습 파일 lists only the files for defect positions and defect areas, so the sentence does not send anybody there. The model list in 고급 학습 says it for classification: under "빠른 분류" it reads that the server has no training environment or no pretrained file, and under "분류 경량형" that the fast classifier is not installed. That page had no entry before a project had its first model, which is exactly the case here. `web/src/screens/train/ImproveEntry.tsx` (held by nobody) now shows a small entry "사전 학습 파일 설치 상태" below a training that failed with this sentence. The test that walks this is the first one of `training-rounds.spec.ts`.

Both gaps named here were closed in the third round (section 12). `docs/deploy.md` says that classification trains without pretrained weights and does not name the file that EfficientNet-B0 would use, so an administrator can install the fast classifier by the guide (`MV_ENABLE_ANOMALY=1`), but not that file. And in the narrow column of 학습 기록 the sentence takes fourteen lines; the other failures there are shorter.

### Point 4: the tests in files other branches hold

Two patches lie beside this report. Neither is applied on this branch. Apply each with `git apply` once the branches in the table are in. If a file has moved on, the change is small enough to be made by hand.

**`rounds-held-tests-2026-12-24.patch`** (backend)

| File | Held by | What changes |
| --- | --- | --- |
| `backend/tests/test_automatic_training.py` | `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `au-copy-1` | learnable photos, 160 of each kind for two candidates and 40 for four. Those projects have test photos, so `split` is `test` and `usedForSelection` is false in both. **New third case**: the product's sample, 24 photos and so no test photos, with `split` `val` and `usedForSelection` true. That is what the old case with four candidates covered |
| `backend/tests/test_automatic_training_restart.py` | `ds-simple-1` | 160 learnable photos of each kind |
| `backend/tests/test_v2_enhancement.py` | `ds-simple-1` | learnable photos and a recipe of 40 rounds instead of 1 |
| `backend/tests/test_assistant_product_journeys.py` | `ds-simple-1`, `fx-flaky-2` | the same for two journeys |

**`rounds-held-browser-tests-2026-12-24.patch`** (web, `web/e2e-http`). It uses `colourImage` in `images.ts`, which is on this branch.

| Test | Held by | Old expectation | New expectation |
| --- | --- | --- | --- |
| `training.spec.ts` (고급 학습 …) | `ds-simple-1` | 20 photos, two models after the automatic training; then 2 rounds of 고급 학습 | the same two models, with 320 photos in two clear colours; then 5 rounds |
| `operation.spec.ts` (후보의 지정 검토와 비교 …) | `ft-resultcounts-1`, `au-copy-1`, `fx-startfolders-1` | two models from 120 photos | two models from 320 photos in two clear colours |
| `enhancement.spec.ts` (화질 개선에서 후보를 …) | `au-copy-1` | two models from 64 photos | two models from 320 photos in two clear colours |
| `training-curves.spec.ts` (학습 곡선은 …) | `ds-simple-1`, `au-copy-1` | a training of 3 rounds ends with a model, and the page shows 3 of 3 | a training of 60 rounds with learning rate 0.01 does, and the page shows 60 of 60 |
| `status-reads.spec.ts` (후보 시험은 모델 목록을 …) | `fx-startfolders-1` | a search of two candidates ends well with 40 photos | the same with 320 photos in two clear colours |
| `progress-time.spec.ts` (자동 학습과 검사 …) | `fx-startfolders-1` | the step list never goes backwards | **unchanged, not in the patch**: point 5 repairs what it found |

No expectation about the product was weakened: in every case the product's answer is the old one once the photos can be learned. The waiting times in these tests are longer, because the trainings are.

### Point 5: the step list does not go backwards

A failed job does not say how far it came, so the list put it back to its beginning. `trainingSteps.ts` now treats a failed candidate of an automatic training as a candidate that has ended. After the last one the list stays at "검증" with "검증 결과를 확인하고 있습니다."; after an earlier one it stays at "모델 학습" until the next candidate starts. A failed candidate no longer reads "학습 단계 완료". Tests: `trainingSteps.test.ts` (후보가 실패해도 단계 목록은 뒤로 가지 않는다), and in the browser the third test of `training-rounds.spec.ts`.

### What I ran in the second round

"Server" and "hosted" mean the same as in section 7. "With the patches" means that the two patches lay on top of the branch; the patched files are, byte for byte, what the committed patches give. Two scratch commits with a temporary seed test were taken out again. After the hosted run 51458264647 one test changed (see the row about it); no product file changed after any of these runs, only that test and documents.

| What | Where | Result |
| --- | --- | --- |
| Seven seeds of the sample recipe through the product, `test_sample_project.py`, `test_training_rounds_engine.py` | hosted, 51437088868 | 16 passed, 2 skipped (the sample with the feature model, whose file is not there). Before the ruling about photos with defects only |
| Six seeds with their kept rounds, `test_sample_project.py`, `test_training_rounds_engine.py`, and with the patches `test_automatic_training.py` and `test_automatic_training_restart.py` | hosted, 51441903187 | 32 passed, 2 skipped (the same two) |
| `test_training_rounds.py`, `test_training_rounds_engine.py`, `test_sample_project.py` (all four cases), `test_v2_training_failures.py`, `test_training_failure_wording.py` | server | 72 passed |
| With the patches: `test_automatic_training.py`; and `test_v2_training_curves.py` | server | 28 passed |
| With the patches: `test_automatic_training_restart.py`; and `test_v2_training_options.py` | server | 56 passed |
| With the patches: `test_v2_enhancement.py`; and `test_getitune_journey.py` | server | 23 passed, 1 skipped (the restoration engine is optional) |
| With the patches: `test_assistant_product_journeys.py` | server | 22 passed |
| `test_quality_real_data.py`, `test_quality_default_classifier.py`, `test_service_s4_04_selection.py`, `test_isolated_worker_imports.py` | server | 18 passed |
| Web unit tests of `src/screens/train`, `src/domain`, `src/screens/help` | server | 843 passed |
| The six browser cases of the first report: five with the patch, `progress-time.spec.ts` unchanged | server | 6 passed |
| `training-rounds.spec.ts`, first and fourth test, with the feature model and with it switched off | server | 2 passed each time |
| `training-rounds.spec.ts`, third test (step list); `contracts.spec.ts` (샘플로 시작) with the feature model switched off | server | passed |
| The whole files `training`, `operation`, `enhancement`, `training-curves`, `status-reads`, `progress-time` with the patch, and `training-rounds`, `contracts` | hosted, 51458264647 | 29 passed, 1 failed. All patched and unchanged held cases passed. The failure was in my own new test, `training-rounds.spec.ts` 샘플은 사전 학습 파일이 있든 없든 자동 학습의 두 후보가 모두 모델로 끝난다. The sample is one project per user, and `contracts.spec.ts` had already trained it in the same run, so the page rightly offered "다시 학습" and not "학습 시작". The test now deletes a sample that is there and starts from an untrained one |
| After that repair, on one server process: `contracts.spec.ts` (샘플로 시작), then the sample test of `training-rounds.spec.ts` | server | 2 passed |
| After that repair: the whole files `training-rounds` and `contracts` | hosted, 51469391055 | 9 passed |
| Web: typecheck, lint, all unit tests, build | hosted, 51468721335 | all steps passed; the tool prints no count of the tests |
| Browser specs with the stand-in backend: `train`, `training-state`, `training-failure-wording`, `today` | hosted, 51471751110 | 28 passed, 1 failed: `training-state.spec.ts` 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다, line 158, "the start button fits in the window at 1366x768". It is the failure of the first round (section 7) |
| That one case, three times | server | 3 passed |

The case that fails on the hosted machine is not new with this branch: `docs/rebuild/verdictout-report-2026-12-23.md` records the same failure at the same line in hosted run 51237645990, on a commit without my changes, and this branch does not change that page. Why the page is taller on the hosted machine I did not look into. I also tried the case on the server with my changes to `web/src` taken out; that start failed because the page could not be built that way, so this comparison gives no result.

One browser start on the server failed at once because another run used the same port; I started it again on its own port. Two measuring trials of mine that held each other up were ended by their process numbers.

Not run: the whole backend suite (as told), any GPU run, and the whole `web/e2e-http` folder.

When I finished I looked for processes of this branch on the server and on my own machine and found none. The branch's working copy and temporary folder on the server are deleted; the pictures below are kept.

### What I looked at

Pictures at 1366x768 and 1920x1080, from `training-rounds.spec.ts` against a real server. They are kept in the folder `captures/fx-rounds-1-round-two` inside the project's development folder on the development server; its subfolder `without-feature-model` has the same walk with the feature model switched off.

- **Failed training** (`failed-train`, `failed-home`, `failed-entry`, `failed-models`). The sentence is readable, four lines at 1366 on the training page and two on the start page at 1920. The new entry stands below the training record and opens the model list. With the feature model switched off, the list says under "빠른 분류" that the training environment is not installed.
- **Sample** (`sample-start`, `sample-running`, `sample-result`). Without the feature model it ends on the result page with 6 of 6 validation photos right. The guide text "30초에서 몇 분" on the training page is still true.
- **Step list after a failed last candidate** (`steps-last-failed`). The first three steps are done and "검증" is the current one. The moment is short, so the test holds the last real answer of the server while the picture is taken.

## 11. At the merge

**State after the third round:** points 1 to 4 and point 7 are done (section 12). Points 5 and 6 are as they were.

1. **The merge is not complete without the second half of S151.** It is built when this branch is merged, once `backend/api/v2/search_jobs.py` is free of `ds-simple-1` and `ft-regionalign-1`:
   - `search_jobs.py:332`: an automatic search must go on when its **first** candidate learns nothing. Today it ends there.
   - `search_jobs.select` (262) must drop every candidate that gave one answer or missed every defect, for every kind of trainer, before `rank` and before `automatic_training.winner`. If none is left the search ends as failed with the sentence.
   - `automatic_training.winner` takes the first row as its baseline and must work without it. That file is held by `fx-evalinput-1`, `fx-evalsplit-1`, `ft-labelask-1`, `fx-classboard-1` and `fx-secondlabel-1`.
2. **What `select` needs from the record of each candidate.** `tells_nothing` takes `defects`, `goods`, `missed` and `rejected`. The validation record that `training_options._score` writes has `missed`, `flaggedGood` (the rejected good photos) and `total`, but neither the number of defects nor the number of good photos. `_score` has the photos at hand when it writes the record, so `defects` and `goods` can be added there once for classification, defect positions, defect areas and unusual areas. The trainers themselves need no change for that. In a model's own record only EfficientNet classification has `goods` (`checkpoint_selection`, since this branch). `training_options.py` is held by eight branches.
3. **The failure code.** `nothing_learned` in `FailureCode` (`response_models.py`, held by eleven branches), the generated API types, `training_history.explain`, and the entry in `messages.trainingState.ts`, so that cause and next step are shown apart (section 6 point 3).
4. **The two patches** of section 10 point 4, after the branches named there.
5. **Files of this branch that other branches change too.**
   - `backend/api/v2/training_history.py`: also changed by **`fx-smallrows-1`**. The first report did not name it. This branch changes the import, one pattern, `explain` and `visible_run`.
   - `backend/api/v2/routes.py`: one import, three lines in `_start_training` and two in `_duration_basis`. Also changed by `rc-drift-1`, `ft-regionalign-1`, `rc-perf-1`, `ft-lineorig-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-astra-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `lk-series-1`, `fx-classboard-1`, `fx-secondlabel-1` and `fx-labelio-1`.
   - Every other product file of this branch is changed by nobody else, as far as the tool that lists it shows today.
6. **Unused functions to delete when free:** `sortComparison` and `bestMarks` in `web/src/domain/training.ts`, and `compareOrder`, `compareCriterionOrder` and `reviewMostly` in `web/src/messages.ts`. Only their own tests use them.
7. **Manual.** The table of failure causes in `docs/manual/pilot.md` (held by `au-manual-a`, `ft-adminops-1`, `ft-upgradecmp-1`, `ft-resultcounts-1`, `au-copy-1`) has no row for this failure. A row with the cause and the order "file, photos, 꼼꼼하게" belongs there, and in `docs/deploy.md` a sentence that `MV_ENABLE_ANOMALY=1` also installs the fast classifier's file.

## 12. After the measurements (third round, 2026-12-25)

The measurements are in `docs/rebuild/small-project-without-pretrained-2026-12-24.md` of the branch `gv-gpu-1`, cited here as "measured, section n". That file arrives with a later merge; section 19 of it is at d4d0eee76. The trunk was merged once, before everything below. Where this section and sections 10 or 11 differ, this section holds.

"The file" means the pretrained file of the model in question. "From nothing" means a training that starts without one.

### What changed, one commit each

1. **One length for a classification training from nothing (R161 a), and the sample's own settings (R101).** Whatever strength arrives, the server trains with the settings of 꼼꼼하게 and with `max(25, smallest multiple of 5 that gives at least 100 steps)` rounds. The number 100 is one constant, `MINIMUM_STEPS` in `backend/api/v2/scratch_recipe.py`. The page does not offer the strength then and says why. An automatic training from nothing has one candidate, because a second one would be the same training. A number of rounds that a person typed stays; under 100 steps one sentence says so before the start. The settings of the sample project hold only while every labelled photo in it is one the product brought.
2. **The pages say the truth about the missing file (R161 b, S360):** before the start, on the result page of a model trained from nothing, at every model of the list in 고급 학습, and in `docs/deploy.md`.
3. **The second half of S151.** Described below.
4. **The narrow column of 학습 기록 (S359)** shows the cause only. The button "할 일 보기" opens cause and advice below the row.
5. **Detection from nothing, and what 800 photos did on real boards (R161 d, R198).**
6. **Three or more labels take the fast classifier (R197, row R224).** Same conditions as for two labels. All labels are fitted at once with the ordinary line of 0.60. The automatic pass stays held, and the reason names the number of labels, not missing photos. The constant is now `FROZEN_MAX_TRAIN_PHOTOS`.

### The second half of S151

- **An automatic search goes on when its first candidate fails**, for whatever reason, and also when only its evaluation fails. `automatic_training.winner(rows, baseline=False)` then chooses without a baseline: the fewest missed defects, and the first of equals.
- **`search_jobs.select` drops every candidate that missed every defect or gave every good photo the answer of the defects**, for every trainer, before `rank` and before `winner`. The dropped candidate is shown as failed with the sentence. If none is left, the search ends as failed with the same sentence.
- **The same check stands where a single training ends (R100)**, in the new file `backend/engine/finished_model.py`. `getitune_adapter.train` calls it for the patch, segmentation, detection and anomaly trainers; EfficientNet classification has its own check in the engine since the first round. It reads validation photos only, never test photos. If the check itself fails to run, that is logged and the model is kept.
- **`validation_metrics` writes `defects` and `goods`**, and also `rejectedGoods`.
- **One good photo proves nothing (R102).** A model that finds every defect and rejects the only good photo is kept. The rule needs at least two good photos before "rejected all of them" counts.
- **The failure has a code, `nothing_learned`**, in `FailureCode`, the generated types, `training_history.explain` and `messages.trainingState.ts`. Cause and advice are shown apart.

Limits of the check, which are choices of mine:

- For detection and segmentation a model that placed at least one defect correctly is not dropped for rejecting every good photo. It learned something, and the page already warns about its rejects.
- A photo sent to 재검 counts as found, because a person sees it.
- The check uses validation photos. The count "7 of 24 trainings marked nothing" (measured, section 12) is from test photos, so the number of trainings that now end as failed can differ from 7.
- A project of kinds without a good label has no "good" to compare with. It is not judged.
- A manual search now also goes on after a candidate that learned nothing. That was not asked for. Any other failure still ends it.

### Every sentence that changed

| Where | Before | After | Measured fact behind it |
| --- | --- | --- | --- |
| 학습, before a classification start from nothing | nothing about the file; "학습 설정은 사진에 맞게 자동으로 지정됩니다." | "사전 학습 파일 없이 처음부터 학습합니다", then the cause (for example "이 서버에는 ‘빠른 분류’ 모델의 사전 학습 파일이 없습니다.", or, where the file is there and only the environment that reads it is missing, "이 서버에는 ‘빠른 분류’ 모델의 학습 환경이 설치되어 있지 않습니다."), then "이렇게 만든 모델은 사진을 늘려도 자동 합격이 열리지 않으며, 모델이 양품으로 본 사진은 모두 사람이 확인해야 합니다.", then whom to ask | section 4.1: no such model can open the automatic pass, with any number of photos |
| the same place, instead of the strength | the choice 빠르게 / 보통 / 꼼꼼하게 | "이 학습은 짧으면 모델 없이 끝나기 쉬우므로 학습 강도를 고르지 않습니다. 사진 수에 맞춰 최대 n회차까지 한 번 학습합니다." | section 11: 32 of 48 ended without a model at 50 to 75 steps, 0 of 48 at 100 or more |
| 고급 학습, a typed number of rounds under 100 steps | nothing | "학습이 짧습니다. 사전 학습 파일 없이 n회차만 학습하면 대개 모델 없이 끝납니다. 최대 회차를 m 이상으로 정하거나 비워 두십시오." | section 11, the same numbers |
| 고급 학습, every model | the state of the file at some models only | "사전 학습 파일: 있음", "사전 학습 파일: 없음" or "사전 학습 파일을 쓰지 않는 모델" | no measurement; what the server has |
| 결과, a model trained from nothing | "판정 기준을 정할 불량 사진이 모자라, 모델이 양품으로 본 사진도 사람이 확인합니다." with the advice to add defect photos | "사전 학습 파일 없이 만든 모델이라 사진을 늘려도 자동 합격이 열리지 않습니다. 모델이 양품으로 본 사진은 모두 사람이 확인합니다." with "다시 학습할 때 사전 학습 파일을 사용하십시오. 서버에 파일이 없으면 관리자에게 설치를 요청하십시오." The same reason stands in the report cover and at a photo in 재검 | section 4.1 |
| 결과, an EfficientNet model that had its file | the same sentence about too few defect photos | "합격 기준을 정하지 않는 종류의 모델이라 사진을 늘려도 자동 합격이 열리지 않습니다. …" with the advice to train "빠른 분류" in a project with two labels | only the fast classifier fits a pass line, and only for two labels (section 15) |
| 결과, a fast classifier with three or more labels | the same sentence about too few defect photos | "이름표가 3개 이상인 모델에는 합격 기준을 정하지 않아 사진을 늘려도 자동 합격이 열리지 않습니다. …" with "합격 기준은 양품과 불량, 이름표가 2개인 분류에서만 정합니다. 불량 사진이 모자라서 보류한 것이 아닙니다." | section 15 |
| 결과, the line under the verdict for these three | the general line for a held pass | "이 모델은 사진을 늘려도 자동 합격이 열리지 않습니다." | sections 4.1 and 15 |
| 학습 실패, cause | "학습하지 못했습니다. 양품과 불량을 가려낸 회차가 없어 보관할 모델이 없습니다." | "학습하지 못했습니다. 검증 사진에서 양품과 불량을 가려내지 못해 보관할 모델이 없습니다." | wording only: the fast classifier and the anomaly model have no rounds |
| 학습 실패, advice | ended with "그래도 같으면 학습 강도를 ‘꼼꼼하게’로 정하십시오." | that sentence is gone. For detection and segmentation the advice speaks of marked positions: "불량 위치가 정확히 표시되어 있는지 확인하고 불량이 잘 보이는 사진을 늘려 다시 학습하십시오." | section 11: at 20 photos each 꼼꼼하게 failed 12 of 12 times; now every start from nothing has its settings |
| 학습 실패, for a person who switched the weights off | "관리자에게 파일 설치를 요청하십시오." | "사전 학습 가중치를 쓰지 않도록 선택한 학습입니다. 고급 학습에서 사전 학습 가중치를 켜고 다시 학습하십시오. 그래도 같으면 …" | no measurement; the file is there |
| 검출, before a start without the approved file | "이 상태로 학습한 모델은 불량 위치를 거의 찾지 못하며, 품질 확인에서 운영 사용이 막힐 수 있습니다." | "파일 없이 학습한 모델은 불량을 거의 찾지 못할 수 있으며, 그 결과로 검출 성능을 판단할 수 없습니다. 실제 기판의 불량 사진 160장으로 학습한 모델은 시험 불량 사진 120장 중 42~71장을 합격으로 보았습니다." The first sentence also stands beside the rule in the confirmation | section 12 |
| 검출, card and first line | "불량 종류마다 사진 100장 이상 권장" | "불량 종류마다 사진 100장이 시작점", and "… 100장은 시작점이며 그보다 많아도 모자랄 수 있습니다." | section 16 |
| 검출, 자세히 | the easy result (3 of 120), then "종류가 여럿이거나 불량이 작으면 더 많은 사진이 필요합니다." | the easy result, and beside it "불량이 여러 종류인 실제 기판 사진으로 시험했을 때, 불량 사진 800장으로 학습한 모델도 시험 불량 사진 120장 중 12~23장을 합격으로 보았습니다. 사진을 늘려도 모자랄 수 있으므로 이런 모델이 합격으로 본 사진은 모두 사람이 확인해야 합니다." | section 16: 12, 23 and 13 of 120 |
| 검출, 자세히, the next line | nothing | "불량의 종류를 구분할 필요가 없으면 이름표를 하나만 만들어 모든 불량의 박스를 그 이름표로 그리십시오. 같은 사진 800장을 이름표 하나로 학습했을 때는 시험 불량 사진 120장 중 3~6장을 합격으로 보았습니다. 이름표가 하나여도 모자랄 수 있으므로 모델이 합격으로 본 사진은 모두 사람이 확인해야 합니다. 이 시험들은 현장 성능을 보장하지 않습니다." | section 19: 4, 6 and 3 of 120, and 6 when the first seed was trained again; the measure is 2 |
| 고급 학습, use of "빠른 분류" | "이름표가 2개이고 …"; "사진이 더 많거나 이름표가 3개 이상이면 분류 경량형을 기본으로 사용합니다." | "이름표가 2개 이상이고 …"; "이름표가 3개 이상이면 합격 기준을 정하지 않으므로 자동 합격을 보류합니다." | section 15 |
| 학습, a classification start **with** the file and fewer than 40 photos of a label | nothing | "사진이 적습니다. 가장 적은 이름표는 ‘…’ n장입니다. 이름표마다 40장보다 적으면 쓸 만한 모델이 나오지 않는 경우가 많습니다. 이름표 3~4개에 실제 기판 사진을 20장씩 넣은 시험에서는 학습 6번 모두 불량을 많이 놓치거나 양품을 많이 걸렀습니다." | section 15: 0 of 6 |
| 학습 기록 | cause and advice in the narrow column | the cause, and "할 일 보기" | none; S359 |

The manuals say the same (`quality.md`, `glossary.md`, `labelling-guide.md`, `limits.md`), and the table of causes in `pilot.md` has a row for this failure.

Two places where my wording differs from the brief:

- The brief says that all photos are confirmed by a person. The product rejects confident defects by itself and only samples them, so the pages say "모델이 양품으로 본 사진은 모두 사람이 확인합니다".
- **The few-photos sentence is a proposal.** It appears for two labels as well, as the ruling reads. Its numbers come from three and four labels, and the sentence says so. With two labels and easy surface photos the file gave a usable model 3 of 3 times at 20 each (measured, section 1), and 1 of 3 times with photos of an object. If you want it for three or more labels only, that is one condition in `TrainScreen.tsx`.

### What others meet in the shared files

- **`search_jobs.py`, for `ds-simple-1`:** `select` has a second parameter `project` and two new functions above it (`learned_nothing`, `_learned_nothing_text`); the two branches for a failed candidate and for a failed evaluation in `run`; the calls of `select` in `run`; and in `recover_project` the block that ended a search because of its first candidate is gone.
- **`automatic_training.py`:** `winner` has the parameter `baseline` and one changed condition; `candidates` returns one candidate for a start from nothing. `evaluation_rows` is untouched.
- **`training_options.py`:** `_score` and `validation_metrics` write three more counts, and the constant has a new name.

### Assertions that changed

Each is named with its reason in the commit that changed it. In short: the shorter training for photos added to the sample is gone; the sample has one candidate without the feature model; a lost first candidate no longer ends an automatic search after a restart; the sentences above; and the default for three labels is the fast classifier.

**Tests that need a detector trained from nothing.** Such a detector learns nothing in the time a test has on a processor; with photos that can be learned and 13 minutes it still did not. The product now keeps no such model, so tests about what follows the training had nothing to start from. Their training child therefore leaves the new check out, by the means of `test_acceptance_gpu_loss.py`. Their expectations are unchanged, and the product has no switch for this.

- Backend, fixture `unlearned_is_kept`: `test_cpu_journey`, `test_oriented_worker_journey`, `test_other_models`, `test_real_model_passes_nothing_by_itself_and_repeats_only_a_standing_decision`, `test_a_trained_model_judges_the_same_after_the_move`, `test_draft_boxes_wait_for_human_then_train` and `test_detection_exports_recall_checkpoint_and_limited_evaluation`.
- Browser cases against a real server (`web/e2e-http/global-setup.ts`): left out for detection only. The check of a classification runs there as in the product, and `training-rounds.spec.ts` looks at its result.
- The check itself is held by `backend/tests/test_finished_model.py`, for every trainer.

### Runs of the third round

"Server" is the development server, "hosted" the hosted lane. Every test below ran at least once on the code as it is now, or on code that differs from it only in tests, in the layout of the start page described below, or in this report.

| What | Lane | Result |
| --- | --- | --- |
| Types, lint, format, unit tests of the web part | server | clean; 253 files, 2,363 tests passed |
| The changed backend test files without the long training journeys | server | 284 passed, 1 skipped, 1 failed: `test_assistant_product_journeys.py::test_draft_boxes_wait_for_human_then_train`, a detector from nothing. Repaired; that file with `test_quality_real_data.py` and `test_finished_model.py`: 58 passed |
| Training journeys with the feature model: a restart in an automatic training, a training that gives one answer, the real models of `test_crosscheck_paths`, all kinds after a move | server | 23 passed; without the feature model 2 passed |
| Segmentation, enhancement, synthesis, the budget of candidates with the feature model | server | 39 passed, 2 skipped |
| All changed backend test files | hosted, 51725176592 | 370 passed, 41 skipped (no engine there) |
| Training journeys without any pretrained file | hosted, 51694629018, 51710131766, 51722023345 | the last run: 40 passed, 3 skipped. The first one had 4 failures and the second 3, all repaired; its 12 errors are described below |
| Browser cases against a real server: `enhancement`, `missed-counts`, `review-pace`, `prelabel`, `lifecycle` | server | 9 passed |
| `patch`, `review-state`, `training-retry`, `lifecycle` | server | 14 passed |
| `training-facts`, `training-rounds`, `missed-counts`, `review-pace`, `enhancement`, `journey`, `status-reads`, `model-selection`, `review-state`, `training-navigation`, `explanation`, `contracts` | hosted, 51715036618 | 61 passed, 1 skipped, 1 failed: `training-rounds.spec.ts` 양품을 모두 불량으로 본 모델은 …, described below |
| `training-rounds`, `training-curves`, `training`, `operation`, `patch`, `lifecycle` | hosted, 51725844632 | 14 passed, 1 failed: `training-rounds.spec.ts` 자동 학습의 마지막 후보가 실패해도 …, described below. The case that failed in the run before passed |
| `training-rounds`, `training-facts` with the feature model, after the last repair | server | 10 passed |
| Browser cases against a team server, nine files that train or review | hosted, 51707721296 | 37 passed |
| Browser cases with the stand-in backend: `training-state`, `train`, `sf-train`, `today` | server | 31 passed |
| Types, lint, unit tests, build | hosted, 51732422866 | passed |
| `training-state`, `train`, `sf-train`, `admin-setup`, `today`, `training-failure-wording` with the stand-in backend | hosted, 51734247615 | 39 passed. The run before it, 51733079494, had 38 passed and 1 failed: the start button, described below |

Things these runs showed:

- **A fault of mine, repaired.** The longer text before a detection start pushed the start button out of the window at 1366x768. `training-state.spec.ts` failed for it on the hosted lane and then on the server. The registration button and the confirmation now share one row, and in a window up to 840 pixels high the number of photos and its caption stand on one line, on every start page. The same case had failed on the hosted lane in rounds one and two, where the fonts are wider and hid 8 of the 48 pixels of the button. It passes there now for the first time.
- **A small training from nothing does not always learn, also with more than 100 steps.** In `training-rounds.spec.ts` a training of 48 small photos with 30 rounds ended twice without a model, once on the server and once on the hosted lane, with different seeds. The reason of the first was not recorded; the second had exit code 23, which means nothing learned. The case needs two finished models, so it now tries further seeds. This is a processor with 4 photos a step and photos of 64 pixels, not the measured setting, but it is a reminder that the rule of 100 steps is measured on a GPU only.
- **The case of the last candidate that fails** (자동 학습의 마지막 후보가 실패해도 단계 목록은 검증 칸에 머문다) counted on a training that learns nothing. With at least 100 steps such a training sometimes does learn on its photos, whose shade follows the label a little. The case already holds the server's real answer for a moment; it now marks the last candidate as failed in that held answer. What it checks on the page is unchanged. That both candidates end with an expected state is no longer asserted, only that the search ends well with two candidates.
- **A test of the trunk with a race, not changed.** `test_model_identity_after_a_move_2026_12_24.py` archives a server folder while the server may still write `.v2-training-times.sqlite`. In run 51710131766 the archive met the temporary journal of that file, and 12 cases ended as errors in their shared preparation. The file passed before and after. Its owner may want to retry the archive.

The pictures of the changed pages at 1366x768 and 1920x1080 are on the server under `captures/fx-rounds-1-round-three`. I looked at the start notes, the detection note with its details, the result pages, the model cards, the failed training, the history with its advice open, and the first page. Nothing was cut off after the repair. The pictures of the start pages at 1366x768 that were taken before the last change show the taller boxes; the newest ones are in the folder `detection-start`.

No process of mine is left on the server or on the Mac.

### What I did not do

- Trainings on a processor were not measured in this round. They are now: with the product's own length 0 of 12 on a processor with 8 threads ended without a model (100 steps at 20 photos a label, 225 at 50; median 118 s, 66 to 215 s), and 0 of 24 on a GPU (100, 125 and 225 steps at 20, 50 and 100 photos; median 47 s, 27 to 237 s). `small-project-without-pretrained-2026-12-24.md`, section 23.
- No training on the GPU. The measurement on the final head is the GPU worker's.
- The sentence for a segmentation start without the file is unchanged, because nobody measured it.
- The advice about one label is a sentence only. No training joins labels, and no default changed.
- No pass line for three labels.
- The stand-in backend of the browser tests still shows EfficientNet for projects with several kinds, because the tests of the training curves need a model with rounds.
- The whole backend suite did not run, as told.

## 13. Fourth round (2026-12-25)

The examiner accepted `b94aea1f9` and asked for a small round. The GPU worker's measurement on that head arrived during it. Each point is one commit.

### What changed

- **R283: no candidate from nothing beside one that has its file.** With only the fast classifier's file installed, automatic training planned one fast candidate and one to three from nothing. Now one function, `automatic_training.from_nothing`, asks for each candidate whether it would start from nothing, and such a candidate is left out while the default has its file. The fast classifier supports no training option, so further candidates on its file would be the default again. They are left out too, and the plan has one candidate. With both files the plan is as before; with none it has one candidate, as before. The page then offers no strength, says why, and counts the candidates that are planned.
- **R284: a dropped candidate is no model at any door.** When the comparison finds that a candidate learned nothing, the training behind it is marked as failed as well (`search_jobs.drop_unlearned`). The list, a judgement of a photo and the designation refuse it, also after a restart.
- **S478: one answer to "why can this pass not open, and what would open it".** `classification_gate.missing_cutoff_reason` gives the reason and `cutoff_remedy` the way out. The result page, the designation dialog, the settings, the report and the reason in 재검 read these two. The labels come first for every kind of model. Retraining is advised only in a project with exactly two labels, and it names the model that derives a cutoff, 빠른 분류, because the file of EfficientNet opens nothing. The first card of the result page took the reason only from the forecast of the review work. While that was loading, and for good when the request failed, the card said "자동 합격의 근거가 아직 모자랍니다." beside the true reason. It now reads the reason the page already has, and a browser case blocks the forecast to hold it.
- **S479: the true reason for one candidate.** The mechanism and the sentence came with R283, because the plan had to know the reason. The commit named S479 holds the browser check of the sentence.
- **S484: the advice about a missing file fits the reader.** The start notice and the advice after a training that learned nothing now share one source, `askForFile` in `messages.rounds.ts`. The server sends the sentence for a member; the page says it to an administrator in the administrator's words.
- **S485: "can end" instead of "mostly ends"** for a short training from nothing.
- **Measured numbers** replace "unmeasured" in `scratch_recipe.py` and in section 12. The floor of 100 steps stays.
- **The last candidate that fails:** the browser case asserts again how both candidates ended. The rule itself is held by `backend/tests/test_search_after_a_failed_candidate.py`.

### Something the tests of S478 showed

A model without a cutoff has a threshold of 100%. A photo it calls good with a confidence of 0.9999 is therefore recorded as `low_confidence`, and only a rounded 1.0 as `pass_candidate_held`. The page said of the first that the confidence was below the threshold, although no confidence would have helped. Both now give the reason of the model. A photo the model called a defect without being sure keeps the old sentence. The recorded codes did not change, because other rules read them.

### Every sentence that changed

| Where | Before | Now |
| --- | --- | --- |
| 학습, one candidate because the others have no file (R283) | the choice of 학습 강도 | "이 서버에서는 비교할 다른 후보를 사전 학습 파일로 시작할 수 없어 기본 모델 1개만 학습합니다. 학습 강도는 고르지 않습니다." |
| 다시 학습, same case | the choice | "다시 학습 · 기본 모델 1개를 학습합니다. 이전 고급 학습 조건을 자동으로 불러오지 않습니다." |
| 후보 시험, after one candidate from nothing (**S479, a proposal**) | "후보를 비교할 조건이 갖춰지지 않아 기본 설정으로 한 번 학습했습니다." | "사전 학습 파일 없이 처음부터 학습할 때는 설정이 하나여서 비교 없이 한 번 학습했습니다." |
| 후보 시험, after one candidate with its file | the same old sentence | "이 서버에서는 비교할 다른 후보를 사전 학습 파일로 시작할 수 없어 기본 설정으로 한 번 학습했습니다." |
| 재검, a photo called good by a model without a cutoff | "모델은 합격으로 보았습니다. 자동 합격 근거가 갖추어질 때까지 합격 후보는 사람이 확정합니다." or "모델의 확신도가 판정 기준에 못 미쳐 사람이 판정합니다." | "이름표가 3개 이상인 모델에는 합격 기준을 정하지 않으므로 재검으로 보냈습니다.", "사전 학습 파일 없이 만든 모델은 합격 기준을 정하지 못하므로 재검으로 보냈습니다." or "합격 기준을 정하지 않는 종류의 모델이므로 재검으로 보냈습니다." Also in the decision record, the notice and the table |
| 근거 보기, 운영 모델 지정, 설정: two labels | "다시 학습할 때 사전 학습 파일을 사용하십시오. …" for a model from nothing | "고급 학습에서 ‘빠른 분류’ 모델로 다시 학습하십시오. 합격 기준은 이 모델만 학습하면서 정합니다. 서버에 이 모델의 사전 학습 파일이 없으면 관리자가 먼저 설치해야 합니다." |
| the same places: three or more labels | the same advice for a model from nothing | "합격 기준은 양품과 불량, 이름표가 2개인 분류에서만 정합니다. 불량 사진이 모자라서 보류한 것이 아닙니다." |
| 모델 결과 보고서, first page | "기준: 최소 30장", the line 현장 확인 and the figure 자동 합격 근거의 충족 정도 | none of the three. 보류 사유 is the reason, followed by "자동 합격을 열려면 ‘빠른 분류’ 모델로 다시 학습하십시오." or "사진을 늘려도 자동 합격은 열리지 않습니다." |
| 현장 검사 보고서, first page | the number needed, no reason | the same reason and way out |
| 학습, before a start from nothing with three or more labels | "이렇게 만든 모델은 사진을 늘려도 자동 합격이 열리지 않으며, …" | "이름표가 3개 이상인 모델은 사전 학습 파일이 있어도 자동 합격이 열리지 않으며, 모델이 양품으로 본 사진은 모두 사람이 확인해야 합니다." |
| the same notice, when the missing file is not that of 빠른 분류 | the same | "이 모델은 사전 학습 파일이 있어도 자동 합격이 열리지 않으며, …" |
| 학습 실패, 할 일 보기 and 오늘, for an administrator (S484) | "먼저 관리자에게 파일 설치를 요청하십시오. 관리자는 ‘고급 학습’의 모델 목록에서 …" | "먼저 배포 안내서에 따라 이 파일을 설치하십시오. ‘고급 학습’의 모델 목록에서 설치 상태를 확인할 수 있습니다." |
| the same, for a member | "먼저 관리자에게 파일 설치를 요청하십시오." | "먼저 관리자에게 이 파일의 설치를 요청하십시오." |
| 고급 학습, a short length typed (S485) | "… 회차만 학습하면 대개 모델 없이 끝납니다." | "사전 학습 파일 없이 n회차만 학습하면 모델 없이 끝날 수 있습니다. 최대 회차를 m 이상으로 정하거나 비워 두십시오." |
| 학습, before a start from nothing (S485, the same claim) | "이 학습은 짧으면 모델 없이 끝나기 쉬우므로 학습 강도를 고르지 않습니다. …" | "이 학습은 짧으면 모델 없이 끝날 수 있으므로 학습 강도를 고르지 않습니다. …" |

`limits.md` says in point 7 of its first section that earlier models are not judged by the new check. For the update notes I propose: "학습이 끝날 때 모델이 양품과 불량을 가려내는지 확인합니다. 업데이트 전에 학습한 모델은 이 확인을 거치지 않았으며, 다시 평가해도 확인하지 않습니다."

### Limits of this round

- An inspection that ran before this version keeps the general sentence in 재검, because its record does not hold the reason of the model.
- Before a start from nothing with three labels the page still asks for the file. It helps the training there, and the sentence beside it says that it does not open the pass.
- The assistant and the interface for programs give every reader the member's sentence of S484.
- **A correction to section 12:** the fixture `unlearned_is_kept` leaves the check out for every kind of training in those tests, not for detectors only. In the browser cases it is left out for detection only, as written there.

### Runs of the fourth round

"Server" is the development server, "hosted" the hosted lane. Nothing ran on the Mac. After a run only the things named in its row or below changed.

| What | Lane | Result |
| --- | --- | --- |
| Ten backend files: day-one routing, report cover, training rounds, finished model, review share, hold reasons across paths, one verdict at every exit, reports, carried inspections, line timing | server | 542 passed, 31 expected failures |
| Training journeys with the fast classifier's file: `test_automatic_training`, `test_sample_project`, `test_automatic_training_restart`, `test_training_rounds_engine` | server | 30 passed |
| `test_v2_training_options`, `test_quality_default_classifier` | server | 50 passed |
| 19 backend files of the changed parts | hosted, 51756769859 | 667 passed, 17 skipped |
| Trainings on the processor engine, five files | hosted, 51768807330 | 43 passed, 3 skipped |
| Types, lint, format, unit tests of the web part | server | clean; 253 files, 2,365 tests passed |
| Types, lint, unit tests, build | hosted, 51758336212 and 51787178253 | passed |
| 16 browser files with the stand-in backend | hosted, 51759878122 | 176 passed |
| `training-failure-wording`, `training-state` with the stand-in backend | server | 10 passed |
| `training-facts`, `training-rounds` against a real server, with the fast classifier's file | server | 10 passed; `training-facts` again after the last change of the page: 6 passed; its two cases of the reasons again, after they were extended to three more pages: 2 passed |
| `training-facts` and the sample case without any file | server | 5 passed, 1 skipped; 1 passed |
| 20 browser files against a real server | hosted, 51762449926 | 72 passed, 1 skipped, 7 failed: see below, all repaired |
| 41 browser files that start a training | hosted, 51778456992 | 162 passed, 2 skipped, 2 failed: see below, both repaired |
| `operation`, `synthetic` after the repair | hosted, 51785449218 | 7 passed |
| `training-facts` as it is now | hosted, 51787614964 | 6 passed |
| Five browser files against a team server | hosted, 51783292691 | 21 passed, 1 skipped |

The whole backend suite did not run.

**Nine browser cases failed on the hosted lane, and none of them is on the list of known failures.** They are cases of the tests, not of the product, and each is repaired in a commit of its own cause:

- `training`, `progress-time`, `operation` and two cases of `status-reads` counted on two automatic candidates, or on 빠르게, on a server that has only the file of the fast classifier. R283 plans one there. They now name their project with "(여러 후보)", the mark this round introduced for such cases, and their expectations are unchanged. A third case of `status-reads` accepts the button 새 학습 시작 without a strength.
- `sf-train` and `synthetic` trained one round and got no model. This comes from the second round of this branch, and I had not run the two files then. The server names the reason `NothingLearned` for `synthetic`. They train 5 rounds on 320 photos and 30 rounds now; `synthetic` passed ten of ten on the server.
- `journey` (불량 위치 검출) failed by chance since the third round. The split of its 12 photos follows their random ids. With some splits two candidates are compared, and the comparison drops a detector that learned nothing, as the product should. The browser server left this check out only at the end of a training, and now also in the comparison. The case passed five of five after that.

**All nine passed again on the hosted lane after the repairs.** Run 51778456992 has seven of the repairs in its tree, and those seven cases passed there. Its two failures are the last two cases, in `operation` and `synthetic`; they passed in run 51785449218.

### Pages looked at

Each at 1366x768 and at 1920x1080. The pictures are on the server under `captures/fx-rounds-1-round-four`; those of a server without any file are in its folder `nothing`.

- 학습 시작 with one candidate because the others have no file, for two and three labels and for the sample; the same page without any file (R283, S478, S485).
- 후보 시험 after one candidate, with both reasons (S479).
- 결과 확인 with 근거 보기 open, 운영 모델 지정 closed and with its details open, one photo in 재검, and the first page of 모델 결과 보고서; each for three labels and for a model from nothing (S478).
- 설정 with its sentence on 자동 합격, 다시 학습 with one candidate, and the first page of 현장 검사 보고서; each for three labels and for a model from nothing (S478, R283).
- 학습에 실패했습니다, 할 일 보기 in 학습 기록, and 오늘; each for an administrator and for a member (S484).
- 고급 학습 with three rounds typed (S485).

The look found three things. The start notice still said "끝나기 쉬우므로", and the first card of the result page gave another reason while the forecast was loading; both are repaired. The sentence for a single candidate was below the edge of the first picture at 1366x768, so it was taken again at its place. The pictures of the start without any file, for two and three labels, are older than the word "끝날 수 있으므로"; the new word was looked at on the start page of the sample. The decision record was not looked at; it takes its sentence from the same place as the photo in 재검, and tests assert it.

### What is left

- The sentence of S479 and the sentence for the update notes are proposals.
- R285 ("2 b") and R286 (a third label added to a model of two labels) are on the coordinator's lists.
- The advice to use 빠른 분류 was not followed to an open pass in one run; that takes more verified defects than a test has.

No process of mine is left on the server or on the Mac.

## 14. Fifth round, 25 December 2026

This round answers the examiner's verdict on `a6bbecbca` and the eight points of the coordinator, with a ninth that came during the work. Each point is one commit. No other branch was merged.

### What was built

- **A stored value of another form (R1, S478).** `policy` counts only when it is an object, `reason` only when it is text, and an unknown remedy gives the sentence of no remedy. One such record no longer takes a list, a file or a report from anybody. The examiner's four rows are cases through the routes. **More than the reason was still open** (corrected in the sixth round; this sentence named only the csv of the decision list). A `policy`, a `passCriterion` or a `rule` of another form still stopped the csv of the decision list, the pages, the file and the report of an inspection. `reasons` of another form stopped the decision list in all three forms and the list of 재검. All of it was so at `b94aea1f9`, and section 15 repairs it.
- **A search for which the server chooses (R283, second half).** The server asks `automatic_training.from_nothing` for each candidate it would choose, as the one button does. With the file of 빠른 분류 only, fewer than two are left and the search is refused with 422. The sentence says that all candidates would start from nothing, that an administrator installs the file of 분류 경량형 first, and that the one button trains now. Where the setting of the server keeps the file away, it names the setting. Without any file of this kind the choice stays. The catalogue carries the same sentence in `searchRefusal`, so 후보 시험 shows it in place of the number of trainings, and its button cannot be pressed. 직접 지정 still works, and `limits.md` says so in one sentence.
- **The reason of a photo (S478).** The list of current verdicts and the result file take the policy of each photo, read once for a file or a page. This holds in both directions of a changed model, in the list, the rows, the file and the view of a hidden opinion.
- **재검 for a line photo that was not kept.** It now shows the reason of its record.
- **First page of the report.** It adds "서버에 이 모델의 사전 학습 파일이 없으므로 관리자가 먼저 설치해야 합니다." when the file is not there. A report is made in the server itself, so the state is at hand.
- **A candidate of a comparison is no model before its answer (R322).** One function does decide it for every door. `_job_state_view` shows such a training as still running (`search_jobs.hold`), and all lists read the `last_state` that this view keeps. Two other places asked the engine directly: the list of models, which now asks the view, and the curve of a training, which is no door. Only the search sees that the training has ended. Its answer and the state of the candidate are written in one step. When the search ends without an answer, the candidate is settled as no model; the same holds after a restored backup or when the record of the search is lost. Models from before this version carry no such mark and stay as they were.
- **The case of preflight (point 9).** See "Cases that depended on the machine".

### More than 5,195 training photos

Up to that number 빠른 분류 is the default of the one button. Above it, with the file of 빠른 분류 and without the one of EfficientNet, this is what happens:

- **The one button** trains one EfficientNet model from nothing. The page says before the press that it starts from nothing, and that the pass does not open.
- **The advice 빠른 분류 can be followed.** 고급 학습 → 빠른 분류 has no limit of photos; 5,195 is only the limit of the default. A case asks the preflight with that choice for 5,196 training photos: it is accepted, and nothing starts from nothing.
- **One sentence would have been wrong there and is not used:** the refusal of 후보 시험 names "학습 화면에서 기본 모델 1개" as the way to train now. Above the limit it names 고급 학습 → 빠른 분류 instead. The case holds this too.
- **For the coordinator:** the one button still chooses the model from nothing there, although a model with its file could be trained. Changing the default needs a measurement of 빠른 분류 at that size, so I left it.

### Cases that depended on the machine

`test_training_preview_and_estimate_never_submit` compared the whole answer of preflight. Since `8ac4a5d92` that answer holds `fromNothing`: the facts of the start without the file, and `null` with it. So the case failed on every machine and not only on one without the file; I had not run this file on the development server either. It now sets the state of the file itself and holds both answers.

I looked for every case that compares a whole answer of preflight, estimate, the catalogue or a search. There is no second one of this kind: the other whole comparison, the estimate in the same case, is the same with and without the file. The hosted lane has no such file and the development server has the one of 빠른 분류; the changed files and their neighbours passed on both (see the runs).

### Measurements

Development server, load 13 to 17. Median of five, two rounds each.

| 20,000 photos | Before | After |
| --- | --- | --- |
| Result file, folder inspection, held photos | 0.27 s | 0.27 to 0.29 s |
| Result file, folder inspection, passes | 0.44 to 0.47 s | 0.44 to 0.45 s |
| Result file, live inspection with 11 changes of the model, held photos | 0.27 to 0.28 s | 0.29 to 0.30 s |
| Result file, live inspection with 11 changes of the model, passes | 0.60 s | 0.46 to 0.49 s |
| Catalogue of the models, file of 빠른 분류 only | 0.34 to 0.36 s | 0.73 to 0.85 s, measured before one of its four questions was saved |
| Catalogue of the models, both files | 0.29 to 0.30 s | 0.30 to 0.36 s |

The result file grows by at most 0.03 seconds. The catalogue of the final code was measured only at load 33, where every value was higher: 0.80 to 0.82 s before and 1.08 to 1.56 s after with the file of 빠른 분류 only, and no growth with both files. The page asks for it once when 고급 학습 opens.

### Cases

| Point | Cases | What they hold |
| --- | --- | --- |
| R1 | `test_reason_of_the_photo.py` | the four rows of the examiner's table, through the list, the files and the report |
| R283 | `test_search_the_server_chooses.py` | the four rows of files, each with 2 and 4 trainings, for the search and the catalogue; named candidates; the setting of the server; more than 5,195 photos |
| R283, form | `status-reads.spec.ts`, two cases | 1366x768 and 1920x1080: the sentence before the press, the button that cannot be pressed, the same answer from the server, 직접 지정 that still starts |
| S478 | `test_reason_of_the_photo.py` | a live inspection whose model changed, both directions, at the four places; the line photo that was not kept |
| First page | `test_api_v2_report_cover.py` | with and without the file |
| R322 | `test_candidate_before_its_answer.py` | ten cases of the rule: the view, the door of the line, the answer, a stop before the scoring, a failed scoring, a lost record, a restored backup, a model from before |
| R322, real trainings | the same file, two journeys | in the window six doors refuse with the sentence, the operating model stays, the candidate is in no list; a restart in the window; a stop in the window |

For a line request the answer in the window is 재검 with the code `model_not_ready`, as for every model that cannot judge. No photo is lost by it.

In the first draft of R322 the search could not score its own candidate, because the scoring asks the same door again further in. The existing journey of R284 showed it. The search now names the candidate for its own thread.

### Runs of the fifth round

"Server" is the development server with the file of 빠른 분류, "hosted" the hosted lane. Nothing ran on the Mac. The rows marked "final" ran on the code as it is now; after them only this report changed.

| What | Lane | Result |
| --- | --- | --- |
| 105 backend files of the changed parts and their neighbours, before the last repair of R322 | hosted, 51797846240 | 4,084 passed, 60 skipped, 10 expected failures |
| 18 backend files of the changed parts, final | hosted, 51821809929 | 351 passed, 15 skipped |
| 20 backend files, final | server | 466 passed |
| Training journeys, seven files, no file of any kind, final | hosted, 51802781473 | 92 passed, 4 skipped |
| Training journeys with the file: `test_automatic_training`, `test_automatic_training_restart`, `test_sample_project`, the journey of `test_v2_training_options`, final | server | 28 passed |
| The two journeys through the window with the file, final | server | 2 passed |
| 12 browser files against a real server, final | hosted, 51808533808 | 81 passed, 1 skipped, 1 failed: `training.spec.ts`, see below |
| `training.spec.ts` alone, final | hosted, 51819312698 | 1 passed |
| `training`, `status-reads`, `progress-time`, `training-rounds`, final | server | 17 passed |
| Six browser files with the stand-in backend, final | hosted, 51822372379 | 52 passed |
| Types, lint, unit tests, build, final | hosted, 51822763035 | passed |

The whole backend suite did not run.

**The one failure was the time limit.** `training.spec.ts` waited 600 seconds for its first two trainings. Most other cases with trainings took 1.2 to 3 times as long on that machine as in the last round. The file passed alone on another hosted machine and on the server, with the same code. An earlier run of `test_advanced_journey` on the server ended at its limit of 420 seconds while the load was about 40; it passed there later at load 8.

### Pages looked at

The pictures are on the development server under `captures/fx-rounds-1-round-five`, each at 1366x768 and at 1920x1080.

- 후보 시험 with 서버가 고름 on a server with the file of 빠른 분류 only. The browser server keeps the other file away by its setting, so the picture shows the sentence of the setting. The sentence with the file is of the same length and is held by the backend cases.
- The first page of 모델 결과 보고서 and of 현장 검사 보고서 for a model from nothing, on a server without any file (folder `nothing`).

Nothing was cut off.

### What is left

- Other stored values of another form, and the one button above 5,195 training photos: both are done in section 15.
- Named candidates can still start from nothing, because a person chose them (`limits.md`).
- While a candidate waits for its comparison, the curve of its training already says that it has ended. The curve is no door.
- S492 and R323 are not mine.

No process of mine is left on the server or on the Mac.

## 15. Sixth round, 26 December 2026

The examiner accepted the fifth round. This small round takes four of the open rows (R356, R351, R358, R359) and one decision of the coordinator about the one button (R357). Each point has its own commits. No other branch was merged.

### What was built

- **The server plans no model whose file is missing (R356).** `search_choices` leaves out a classification model without its file while the server starts classification from files. With the file of 분류 경량형 alone, the search for which the server chooses now plans 경량형 at 128 and 224 pixels; with a budget of 4 it plans three candidates (also 320), because one model has only three sizes. **The automatic training in the same state** never planned 정밀형: it compares 빠른 분류, or 경량형 where the file of 빠른 분류 is missing, with 경량형 in its three other settings. The same case holds that. A server that is told to use the files (`MODU_GETITUNE_PRETRAINED=1`) and has none of them now refuses this search with a sentence that names the missing file.
- **Stored values of another form (R351).** The new file `stored_values.py` holds the one check. It is asked where the recipe of an inspection is read, where a pass criterion is read, and where the reasons of a kept record are read. A policy that is no object, a criterion that is no object, a rule that is no text and a reason that is no text count as not kept. Nothing is caught around a reader, and nothing that is stored is changed. The number of the policy (`policyRevision`) is the same for every reader, so a photo of such an inspection can still be decided. Section 14 named one open place; that sentence is corrected.
- **The one button above 5,195 training photos (R357).** It takes 분류 경량형 when the file of 경량형 is there, otherwise 빠른 분류 when its file is there, and starts from nothing only when neither is there. The estimate, the check before the start, the automatic training at every strength and the refused search follow, because all of them ask the same function. The setting `MODU_GETITUNE_PRETRAINED=1` does not count as the file: without the file of 경량형 빠른 분류 stays the default there too. The refused search ends with the one button at every size; its other ending is gone. Without any file the start page now names the file of 빠른 분류 at every size, since this file alone is enough. The catalogue, `README.md`, `quality.md`, `deploy.md`, `STATUS.md` and `quality-defaults.md` say the new rule.
- **직접 지정 (R358).** Both halves were built. The form begins with the default model of the project. A candidate that starts from nothing says why with the sentence of a single training, and below the candidates one note gives the limit of such a model and what to do. The facts come from the server with the estimate of each candidate. When the file of 경량형 is there and the one of 정밀형 is not, a chosen 정밀형 also says that its file is missing. Such a candidate can still be started, because a person chose it.
- **`model_not_ready` (R359).** The sentence is "학습이 끝나지 않았거나 학습 결과 파일이 없는 모델이어서 판정하지 않았습니다." No case holds that every code of a door has a sentence, so I did not add one.

### Is 빠른 분류 fit for a large number of photos?

I measured the trainer itself on the development server, on three processor cores, with generated photos of 96x96 pixels:

| Training photos | Time | Highest use of memory |
| --- | --- | --- |
| 5,250 | 84 s | 1.6 GB |
| 20,000 | 296 s | 8.5 GB |

Time is no reason against it. Memory is none at these sizes, but it grows by about 0.46 GB for each 1,000 photos, because all features are held at once. By this line, which I did not measure further, a server with 16 GB would reach its limit at about 35,000 training photos. This is the number for the coordinator: up to there I see no reason against the default, and above it the trainer should first learn to work in parts. The limit was there before for whoever chose 빠른 분류 in 고급 학습.

### Cases

Every new or changed backend case was also run against the program of `ed2b413bd` and failed there, except the states that were right before.

| Row | Cases | What they hold |
| --- | --- | --- |
| R356 | `test_search_the_server_chooses.py` | the file of 경량형 alone, with and without the file of 빠른 분류, with budgets of 2 and 4, for the search, the catalogue and the automatic training; a server told to use files it does not have |
| R351 | `test_reason_of_the_photo.py` | all six rows of the examiner's table: the decision list as json, jsonl and csv, also for one inspection; 재검; the detail, the photos, the rows, the file and the report of an inspection; a decision on a photo of such an inspection |
| R357 | `test_search_the_server_chooses.py` | 5,196 training photos in the four states of files: the one button, the estimate, the check before the start, three strengths of the automatic training, the catalogue and the search; the setting to use files without the file |
| R358 | the same file, `training.test.ts`, `status-reads.spec.ts` | the estimate of a candidate gives the facts of the check before the start; the first two candidates; the form at 1366x768 and 1920x1080 |
| R359 | `test_crosscheck_perf_2026_12_20.py` | the answer of the line carries the sentence |

These expectations changed, each in the commit of its point or in a commit that names it:

- `test_reason_of_the_photo.py`: the csv is now asked for in every case of a kept record. Before, it was left out for a policy that is no object. Stricter.
- `test_quality_default_classifier.py`: the number of photos decides only beside the file of 경량형. Without it 빠른 분류 stays the default. The case now also says that this file is there, because the setting alone does not count.
- `test_training_from_nothing.py`: above that number the page names the file of 빠른 분류, no longer the one of 경량형.
- `test_search_the_server_chooses.py`: the case of the refused search above that number expected 고급 학습 as the way on. It now expects the one button.
- `test_v2_training_options.py`: the changed sentence of the catalogue.
- `test_api_v2_audit_contract.py`: the whole answer of the estimate holds the facts of a start from nothing. Stricter.
- `status-reads.spec.ts`: the first case of the search form chooses its two candidates itself, because the form no longer opens with two sizes of 경량형 there.

Marks: 162 lines with skip, 39 with xfail and 16 with importorskip in the backend tests, and 54 skips and similar marks in the web tests, the same numbers before and after. None moved.

### Runs of the sixth round

| Lane | What | Result |
| --- | --- | --- |
| Server, new cases against the program of `ed2b413bd` | `test_reason_of_the_photo.py` | 15 failed as expected, 11 passed |
| | `test_search_the_server_chooses.py` | 8 failed as expected, 12 passed |
| | `test_quality_default_classifier.py`, `test_training_from_nothing.py` | 2 failed as expected, 34 passed |
| | `test_crosscheck_perf_2026_12_20.py`, the cases with `error or write` | 1 failed as expected, 4 passed |
| Server, code of `e52a7476f` to `dfbafcb27` | `test_reason_of_the_photo.py` | 26 passed |
| | the search, the default classifier, from nothing, crosscheck_perf, operation trends | 150 passed |
| | `test_one_verdict_at_every_exit.py`, hold reasons, second opinion, decision summary, review claims (the queue), label queue | 296 passed, 31 xfailed |
| | audit contract, training options, candidate before its answer, automatic training, with real trainings | 82 passed, 1 failed: the whole answer of the estimate, repaired in `a0b730fb4` |
| Server, code of `a0b730fb4` | `test_api_v2_audit_contract.py` | 10 passed |
| | web: types, eslint, vitest for `src/domain`, `src/screens/train` and `src/api` | no error; 1,343 passed |
| | browser file `status-reads.spec.ts` | 11 passed |
| Server, the setting without the file, against the program of `4688d75e0` | the new case of `test_search_the_server_chooses.py` | 1 failed as expected |
| Server, code of the last commit of R357 | the search and the default classifier | 22 passed |
| | from nothing and training options | 84 passed |
| | audit contract and automatic training | 22 passed |
| Server, `68bffdde2`, the wide selection | 271 further backend files that read a changed part, one process for each file, four at a time | 7,577 passed, 66 xfailed, 34 skipped, 2 failed and 12 errors in three files, see below |
| Server, those three files again, on `68bffdde2` and on `ed2b413bd` | `test_model_identity_after_a_move_2026_12_24.py` whole, and the failed cases of the other two | 18, 1 and 2 passed on each of the two programs |
| Hosted, `68bffdde2` | the seven changed test files of the backend, `test_candidate_before_its_answer.py` and the report cover (run 51845318316) | 240 passed, none failed, 8 skipped, because a hosted machine has no training engine |
| | the web job: types, lint, all unit tests, build (run 51845570158) | success |

The report cover file ran on the server together with from nothing and the training options: 136 passed and 1 failed, the old sentence of the catalogue, repaired in the commit of R357. I also ran the script of the examiner against the new program: 95 reads and the reports with every value of another form gave nothing worse than the untouched record. A kept record of the line with such values was read through 10 doors with the same result, and its verdict was always 재검. This script is not in the tree.

Three files did not pass in the wide selection. None of the failures came back in the second run, on either program:

- `test_model_identity_after_a_move_2026_12_24.py`: 12 cases ended in their preparation. The removal of the folder of an earlier case stopped with "Directory not empty".
- `test_copy_folders_follow_2026_12_23.py::test_a_publication_the_server_did_not_finish_gets_its_receipt_at_the_start`: the database answered "disk I/O error" at a commit.
- `test_patch_classification.py::test_region_journey[detection]`: the training of the case ended as failed. The output of the test cut the reason off, and its folder is gone, so I cannot name the cause.

I did not find the causes. I read the first two as effects of the machine or of the cases, because the lines in which they stopped are not changed in this round; the third I can only call not repeated. Whoever sees one of them again at the gate should keep the output.

A first try of the wide selection on the hosted lane was cancelled by the time limit of 120 minutes there and gives no result. The whole backend suite did not run in this round.

### Pages looked at

I looked at the form of 후보 시험 in the pictures of the browser file: 직접 지정 at 1366x768 in the light theme and at 1920x1080 in both themes, and the refused search at both sizes in the light theme. The first candidate is 빠른 분류, the cause stands under its candidate, the note stands above the button, and nothing is cut off. The browser file made eight pictures; I did not look at the other three, all in the dark theme.

### What is left

- The codes `unsupported_model`, `model_deleted`, `line_model_mode` and `not_found` have no sentence in the list of the line either. The task named one code, so I left them.
- (Closed in section 16.) A person can name 정밀형 as a candidate while only the file of 경량형 is there. The form says so, but the start is not refused, and the engine would then try to fetch the file.
- (Closed in section 16.) A server told to use files (`MODU_GETITUNE_PRETRAINED=1`) that has neither the file of 경량형 nor the one of 빠른 분류 still lets the one button and the automatic training take 경량형 as if its file were there, at every number of photos. It was so before.
- The memory of 빠른 분류 above about 35,000 training photos, as written above.
- The fixed waits of 600 seconds in the browser files (the examiner's N5) are not part of this round.

No process of mine is left on the development server or on this machine, and my working copy on the server is removed. One of my commands wrote a small file with counts into the temporary folder of the server's system, outside the project's folder, and removed it at once.

## 16. Seventh round, 26 December 2026

The check of the sixth round sent it back with six required points. Each has its own commit. No other branch was merged.

### What was built

- **A model starts from its own file (R379; rows 16, 17 and 18).** `training_options.starts_from_file(model)` is the one question. It says yes when the file of that model is there and the setting `MODU_GETITUNE_PRETRAINED` is not 0. Any other value of the setting, also 1, means the same as no setting. The choices of the catalogue, the check before the start, the estimate, the plan of the automatic training, the candidates the server chooses, a named candidate and `resolve` ask it; `routes._pretrained` is gone. With the file of 분류 정밀형 alone, this model starts from it. A named candidate without its file is accepted and starts from nothing, and the form says so before the start. A person who asks for the file of a model that has none is refused, as before.
- **`pretrainedAvailable` stays the plain fact that the file is there.** The settings page prints it as "file there" or "no file". On a server with the setting 0 the new question would have made it say that an installed file is missing.
- **No training fetches a file.** The file can go away between the accepted start and the training. The engine adapter now looks once more and ends such a training with a sentence that names the model, because the library would fetch what it does not find. YOLOX-Tiny, SegNeXt and an automatically chosen YOLOX-S had a check of their own.
- **Reasons stored as one text (rows 03 and 04).** `"changed_evidence"` is read as that reason: the record is blocked again, and an old sorting record does not show its label again.
- **`model_not_ready` in the lists (row 22).** It is now in `test_line_timing.FAILURES` and in `test_field_tally_2026_12_24.NOT_JUDGED`. The third list of this kind is in the product: `pass_invariant.FAILURES`, the reasons with which no finished result carries a pass. The code is there now, with a case.
- **The preparation of the moved installation (row 24)** waits for the measurement in the background before it packs and removes the folder. That was the cause of the twelve errors of section 15.
- **The size shown for 경량형 (row 21)** is 224. The catalogue took the settings of the default model for every classification model, so beside 빠른 분류 the number of rounds and the batch were wrong too. Each of the two EfficientNet models now shows the settings of its own training, from the function that starts it.
- **The rows of the decision list** are counted again in `test_reason_of_the_photo.py`: three on the page, three lines, and four lines in the table with its headings.

### Cases

All new cases were run on the program of `cbd3ca2d5` first and failed there, except the states that were right before.

| Row | Cases |
| --- | --- |
| R379 | `test_search_the_server_chooses.py`: 24 states (빠른 분류 there or not, four states of the two files, no setting, 1 and 0) with every place that asks; the named candidate without its file; the file that went away, for both models. `test_quality_real_data.py`: the function itself, with real files |
| 03, 04 | `test_reason_of_the_photo.py`: the reason as a list and as one text, for the review and for the sorting record |
| 21 | `test_search_the_server_chooses.py`: the size, the rounds and the batch shown for both models in 16 states |
| 22 | the two named files, and `test_crosscheck_fixes.py` for the third list |
| 24 | `test_model_identity_after_a_move_2026_12_24.py`: a slowed measurement has ended when the packing begins |

These expectations changed, each in the commit of its row:

- `test_search_the_server_chooses.py`: the case "a server told to use files it does not have chooses none" is gone, because the setting 1 no longer means that. The state is one of the 24. The estimate of 정밀형 with its file alone no longer names the file of 경량형; the 24 states hold the new rule.
- `test_reason_of_the_photo.py`: a reason stored as one text was expected to be dropped, and is now expected to be read.
- `test_quality_real_data.py`: 1 is expected to mean the same as no setting.
- `test_training_from_nothing.py`, `test_quality_default_classifier.py`, `test_api_v2_audit_contract.py`: their preparation says which file is there, no longer what the removed function answers. What they expect is the same. For this reason some of their old cases also fail on `cbd3ca2d5` in their new form.

Marks: 162 lines with skip, 39 with xfail and 16 with importorskip in the backend tests before and after. None moved.

### Runs of the seventh round

| Lane | What | Result |
| --- | --- | --- |
| Server, new cases against the program of `cbd3ca2d5` | `test_search_the_server_chooses.py` | 31 failed as expected, 32 passed |
| | `test_reason_of_the_photo.py`, `test_crosscheck_fixes.py` | 3 failed as expected, 116 passed |
| | the case of the preparation, without the wait | 1 failed as expected |
| | the two lists as they were, the default classifier, from nothing | 13 failed as expected, 36 passed |
| Server, `104e10e01` | the search, the default classifier, from nothing, `test_crosscheck_fixes.py` | 189 passed |
| | the reasons and the audit contract | 39 passed |
| | the case of the preparation | 1 passed |
| | `test_field_tally_2026_12_24.py`, `test_line_timing.py` | 214 passed |
| Server, `104e10e01`, the files that read the change | 59 files of the training choices, the plans, the estimates and the reasons, one process for each file | 1,414 passed, 8 skipped, 1 failed: `test_api_v2_segmentation.py::test_engine_journey`, see below |
| Server, that case again, side by side on `104e10e01` with the new browser line and on `cbd3ca2d5` | `test_engine_journey` | 1 passed on each, in 168 and 163 seconds |
| Hosted, `104e10e01` (run 51876300201) | the web job: types, lint, all unit tests, build | success |
| Server, with the new browser line | format and lint of the two changed web files; the two cases of the form in `status-reads.spec.ts` | no error; 2 passed |

`test_engine_journey` trains a real segmentation. In the first run it was in round 4 of 50 when its 626 seconds had passed; the load of the server was about 44 then, from several workers. With a load of 16 it needed less than three minutes on both programs, so I count the failure to the load.

### Page looked at

The form of 후보 시험 with 직접 지정, at 1366x768 and at 1920x1080 in the light theme. 분류 경량형 shows "기본값 (224픽셀)", its cause stands below it, and nothing is cut off. The pictures are on the server under `captures/fx-rounds-1-round-seven`. That server runs with the setting 0; the sentence for a missing file was not looked at again.

### What is left

- **Row 19, the estimate of the two models that can be the default, is not a few lines, so I left it.** The history of times is kept by a description of the training, and this description does not name the default model. The estimate of the page would have to plan the one-button training, with its split, to know it, and two other places have to write the same key.
- With the file of 정밀형 alone and without 빠른 분류, the one button still trained 경량형 from nothing. Section 17 ends that.
- `training_history_unavailable` is also a reason without a judgment and was not in `pass_invariant.FAILURES`. Section 17 adds it.
- The examiner's file `test_crosscheck_rounds_sixth_2026_12_26.py` reads `routes._pretrained`, which no longer exists. Whoever runs it on this head has to change that line.
- `test_patch_classification.py` did not run, because it has a row of its own. The whole backend suite did not run either.

No process of mine is left on the development server or on this machine, and my working copy on the server is removed.


## 17. The merge with the joint tree, 26 December 2026

The joint tree (`b6c0914b0`) is merged into this branch in one merge commit. Six small commits follow it: the two of R384 and the four points of the second look (R385).

### The ten conflicts

| File | What the merged file holds |
| --- | --- |
| `decision_records.py` | the imports of both sides |
| `inspection.py` | the imports of both; a photo with an unreadable action is taken out of the settled ones first, and the recipe is read through `stored_values.run_spec`; a photo that belongs to no record is "unmatched" before its stops are asked for its own recipe |
| `report_tables.py` | `asked` as the third value of `_standing`, with `asked.heading`, together with `stored_values.run_spec` |
| `review_queue.py` | the imports of both |
| `routing_forecast.py` | the imports of both |
| `training_options.py` | `answer_counts` and `foreignGood` side by side |
| `test_model_identity_after_a_move_2026_12_24.py` | my case; the wait for the measurement stands once, at the place where the joint tree has it |
| `docs/manual/limits.md` | my points 7 and 8; those of the joint tree are now 9 and 10 |
| `DecisionStrip.tsx` | the stopped inspection first, then my branch "never opens" |
| `PassEvidence.tsx` | the imports of both |

More places had to change although `git` saw no conflict:

- `evidence_outlook.py` is new in the joint tree and did not know the three reasons of this branch: a model trained from nothing, a model without a pass criterion, and more than two labels. It has a sentence for each now, and it does not count photos towards an evidence that such a model can never reach. Its case and `design-recheck-guidance-2026-12-22.md` have the three reasons too.
- `review_queue.py` explains a pass that a second answer holds. This new call of `reason_message` gets `judged`.
- `test_search_after_a_failed_candidate.py`: one case gave its photos invented digests. The joint tree compares every photo with its digest before an evaluation, so the photos have their real one now. What the case expects is the same.
- `pass_stops.REASONS` did not know `model_not_ready`, the reason of this branch. It stands there now as a reason that ends one record. The joint tree's own case about shared reasons found this.
- `test_masked_frozen_photos_2026_12_25.py` expected two candidates of the automatic training. With the rules of this branch the server plans one candidate where 빠른 분류 has no file, and two where it has. The case expects the planned number now, and its photos can be learned in a short training. Its question, the test photos beside a masked region, is the same.
- `test_assistant_comparison_preview.py` was already wrong on this branch before the merge: it needed two candidates that the server no longer chooses. It names them itself now. What it expects of the comparison is the same.

**A call without `judged`.** The joint tree added two calls of `reason_message`. The one that has none is in `field_learning._why`: it writes the fixed reason that a second person has not answered yet. No reason of the model can stand behind that one.

**Stand-in models.** None of my stand-ins needed a new expectation or a new `passGate`. Those that are meant as trained models already name their good class (`FakeClassifier` in `test_day_one_routing.py` and `test_quality_review_share.py`). Two cases have models without a record of it (`test_v2_enhancement.py`, `test_crosscheck_perf_2026_12_20.py`); neither asks about a pass, and both passed unchanged.

### The two commits of R384

- **The one button trains the model whose file is there.** With the file of 분류 정밀형 alone and without 빠른 분류 it trains 정밀형 from this file. `training_options.default_network` is the one answer, for the page, the estimate, the check before the start and the training itself. The engine reads the name of the model from the settings of the server too; before, it took 경량형 for every training without settings. The 24 states have their expectation for the one button. In consequence the automatic training compares four candidates of 정밀형 where only its file is there, also beside 빠른 분류. Before, it trained one model there. Two cases depended on what the machine has installed and no longer do: `test_sample_project.py` looks into an empty folder for the files, and one case of `test_invalid_setting` in `test_v2_training_options.py` says itself that the file is missing. The development server has the file of 정밀형, which is why they failed there.
- **`training_history_unavailable` is in `pass_invariant.FAILURES`**, with its line in the case.

### The four points of the second look

1. **No training process opens a connection to another machine (rows 27 and 28).** `backend/engine/stay_offline.py` is the one place. It refuses every connection and every search for an address that is not this machine, whichever library asks, and it takes away the settings of a proxy. To the library this is a machine without a network, so a file in its own folder is still found. When a training ends because of that, or because the library failed while it loaded the pretrained file, the person reads "‘분류 정밀형’ 모델의 사전 학습 파일이 없거나 손상되었습니다. 파일을 설치한 뒤 다시 학습하십시오." The second look in the adapter is gone; a file that is missing at the start is now noticed by the engine itself, some seconds later. This replaces what section 16 says about the adapter.
   - These can fetch: `getitune_fit.py` (경량형 with requests, 정밀형 with torch.hub, the dense models with torch.hub) and the older trainer behind `training_cli` (torchvision, and the hub of the model names). `anomalib_fit.py`, `rfdetr_fit.py`, `frozen_classifier_fit.py`, `patch_classifier_fit.py` and `patchcore_fit.py` check their file first, but their libraries could fetch as well. All seven use the one place. The training of character reading and the one of image improvement load no such library.
   - **The older trainer behaves differently now.** It used to fetch the file of its model during the first training. It ends with the sentence instead. The separate download that a person starts beforehand still works, because it does not run in a training process.
   - An empty file counts as missing in `training_options.available`, for every model.
2. **`model_not_ready` is in the four lists** (row 31): `inspection.failed`, the counts of an inspection, `training_options._scorable` and `UNJUDGED` of the web. An inspection keeps the counts it was made with. `training_history_unavailable` is in none of these four lists; I was not asked to add it.
3. **The start refuses what the look before it refuses** (row 30). `pretrained=true` for a model without its file is answered with 422 and the same sentence, by the single start and by the search with named candidates, before a job exists.
4. **A waiting candidate keeps its start** (row 29). The candidates that the server chose with a file are stored with `pretrained=true`, those of a classification also with the name of the model. If the file is gone when their turn comes, that candidate ends with the sentence and the search goes on, also the one that is not automatic. The list of candidates shows `pretrained` only where it is switched off, because its own file is the normal start of a model. The first candidate of an automatic training is the one button itself; it has no settings and begins together with the order, so nothing is stored for it.

### The runs

Everything ran on the development server, except where the table says hosted. The load was below 40 at each start.

| What | Result |
| --- | --- |
| The new cases on the merge alone, without the six commits | `test_search_the_server_chooses.py`: 16 failed, 53 passed. `test_crosscheck_fixes.py` and `test_search_after_a_failed_candidate.py`: 4 failed, 112 passed. These are the failures that the commits end. |
| The files of the task, 149 files, first pass (123 files) | 3,334 passed, 8 skipped, 44 xfailed, 5 failed, 1 error; one long file was cut at my limit of 50 minutes |
| Second pass: the repeats, the rest of the long file and the last 26 files | 862 passed, 1 skipped, 14 xfailed, 1 failed |
| Browser with the real server, `training-facts.spec.ts` and `status-reads.spec.ts` | 17 passed |
| Vitest, `training.test.ts` and `inspection.test.ts` | 123 passed |
| Generated types and coverage, made again from the merged tree | no difference; the typecheck has no error |
| Prettier and eslint on the five changed web files | no error |

The two passes overlap, so their totals cannot be added.

**The failures of the first pass:**

- `test_assistant_comparison_preview.py::test_comparison_names_the_holdout_before_opening_it`, `test_every_shared_reason_ends_in_a_round_2026_12_25.py::test_every_reason_of_the_product_says_whom_it_ends`, `test_masked_frozen_photos_2026_12_25.py::test_an_automatic_training_with_a_masked_region_shows_its_test_photos`, `test_sample_project.py::test_the_sample_ends_with_a_model_wherever_it_is_offered[automatic-without the feature model]` and `test_v2_training_options.py::test_invalid_setting[setting8]`: the causes and the corrections stand above. All passed in the second pass.
- The error was in `test_join_copy_folders_2026_12_23.py::test_a_pass_the_project_holds_leaves_the_pass_folder_when_that_is_back`: its preparation missed a time limit under load. Alone it passed.
- The long file is `test_one_verdict_at_every_exit.py`. Of its 388 cases 295 had ended (271 passed, 24 xfailed). The second pass ran the functions from line 1100 on, which hold the other 93, and all passed.

**The failure of the second pass is an older race and is still there.** `test_review_verdict_fixes_2026_12_18.py::test_an_inspection_writes_no_verdict_after_the_service_has_stopped` found one result that was written after the service had stopped. I repeated the case 16 times on this tree and 16 times on the joint tree without this branch: it failed once on each. I did not change it. Somebody should decide whether the product or the case has to wait for the photo that is being judged at the stop.

**The marks.** Lines in `backend` with a skip, with `xfail`, with `mark.xfail` and with `importorskip`, and lines in `web` with skip, only, fixme or todo:

| Tree | skip | xfail | mark.xfail | importorskip | web |
| --- | --- | --- | --- | --- | --- |
| common base | 157 | 39 | 17 | 16 | 50 |
| this branch before the merge | 162 | 39 | 17 | 16 | 54 |
| joint tree | 163 | 62 | 36 | 18 | 53 |
| the merge | 168 | 62 | 36 | 18 | 57 |
| the last commit | 169 | 62 | 36 | 18 | 57 |

The merge has exactly the marks of both sides. The one new skip is in `test_no_training_fetches_a_file.py`: its cases with the real engine need the interpreter of the engine. They ran on the development server.

**The pages.** I looked at pictures of the decision strip, the reason of a photo in 재검 and the form of 후보 시험 at 1366x768 and 1920x1080, and at the opened 근거 보기 at 1366x768. Nothing is cut off or overlaps, and the strip, the line about 자동 합격 and the reason of the photo give the same cause.

### What is left

- Row 19, the estimate for the two models that can be the default, stays a named limit.
- The whole backend suite did not run, and `test_patch_classification.py` did not run, because it has a row of its own.
- The hosted web job runs once on the last commit. Its result is in the message that ends this task.
