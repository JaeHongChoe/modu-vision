# Report: a training never keeps a round that gives every photo the same answer (S151, S152; branch `fx-rounds-1`, 2026-12-24)

A "round" is one pass over the training photos (회차). After some rounds the engine judges the validation photos, and the training keeps the model of one of those rounds. "Missed" is a defect taken for a good part. "Rejected" is a good part taken for a defect. In every pair below the first number is missed defects and the second is rejected good photos.

## 1. The short version

- A round that gives all validation photos one answer is no longer kept. If only such rounds exist, the training ends as failed and says "학습하지 못했습니다" with what to do next.
- The comparison table puts a model that took every good photo for a defect last, with a red mark that says so.
- In 4 of 12 trainings on photos with hard-to-see defects, the old order kept a model that rejected every good photo. The new order keeps another round there, and that round misses 1, 1, 2 or **6 of 10** defects. Section 2 has every run.
- **Three things need a decision or a change elsewhere** (section 6): the product's own sample ends as failed on an installation without the feature model's file; an automatic search stops as a whole when its first candidate ends this way; and tests in files held by waiting branches fail until they are changed (six backend cases, six browser cases).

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

The rule removes only rounds with exactly one answer. Seeds 5, 8 and 11 keep models that are nearly as useless: (0,9), (2,9) and (1,10) of 10. That is unchanged from before and outside what was decided.

**Clear defects**: 45 photos of each kind with a black square on the defects, 12 of each in validation, 25 rounds, 224 px, seeds 1 to 6. Every run had a round with (0,0), and before and now keep the same one. The new order changed nothing in 6 of 6.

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
| 1. No round with a single answer is kept; otherwise the order as before | `backend/engine/training_rounds.py`: `same_answer`, `kept_round`; called in `backend/engine/getitune_fit.py:287-291` | `test_training_rounds.py::test_the_kept_round_tells_the_two_kinds_apart`, `::test_the_round_kept_so_far_is_the_round_kept_at_the_end`; with the engine `test_training_rounds_engine.py::test_a_round_with_a_missed_defect_beats_the_round_that_rejects_everything`, which also judges the validation photos again with the exported model |
| 2. No round left: failed, with a reason | `getitune_fit.py:356-359` ends with exit code 23 and writes no model; `backend/api/v2/training_history.py:77-79` turns that code into the sentence; the sentence is `NOTHING_LEARNED` in `training_rounds.py` and `web/src/messages.rounds.ts` | `test_training_rounds.py::test_no_round_is_kept_when_every_one_gives_a_single_answer`, `::test_a_training_without_a_kept_round_fails_with_a_reason_and_a_next_step`, `::test_members_read_the_reason_too_but_no_worker_text`; with the engine `::test_a_training_that_only_gives_one_answer_ends_as_failed_with_the_reason`; in the browser `web/e2e-http/training-rounds.spec.ts`, first test |
| 3. The kept round records its counts | `getitune_fit.py:291`: `checkpoint_selection` has `epoch`, `missed`, `rejected`, `defects` as before, and now `goods` | the engine test of point 1 |
| 4. Validation photos of one kind | unchanged, section 4 | `test_training_rounds.py::test_validation_photos_of_one_kind_do_not_decide_that_nothing_was_learned`; with the engine `::test_validation_photos_of_one_kind_still_end_with_a_model` |
| 5. Comparison table | `web/src/domain/comparisonOrder.ts`; `web/src/screens/train/ComparisonView.tsx` | `comparisonOrder.test.ts` (the walk's case, ties, unknown counts), `ComparisonView.test.tsx`, `training-rounds.spec.ts`, second test |

Failure is reported the way every engine failure is: a non-zero exit code. The failure code sent to the page is `unknown`, because the list of codes is in a file held by a waiting branch. Non-administrators normally do not see the detail of an `unknown` failure. They do see this one, because it is the product's own sentence and contains nothing of the server (`training_history.py:205-207`).

In the table, the red mark appears only where the counts prove it: every good photo of the comparison was judged and every one was taken for a defect. If a model without that mark is not the one with the fewest misses, nobody gets "놓친 불량 공동 최소". The caution about re-checks now says which model it is about, once for each such model. When the compared models have different correct answers, the table does not rank and I left its order alone.

## 4. Validation photos of one kind only

Nothing changed here.

- **Only defects.** `same_answer` is false when a kind is absent (`training_rounds.py`). The round with the fewest missed defects is kept, the earliest of equals. A model that rejects everything is therefore kept. In the engine test: 4 defects, 0 goods, kept with (0,0).
- **Only good photos.** `kept_round` returns nothing, so `getitune_fit.py:362` takes the round GetiTune chose by its own score. The training does not fail.
- **No good label chosen** (sorting into kinds): the counts stay at zero and GetiTune's own choice is used, as before.

## 5. What the search and `automatic_training.winner` have to call later

- `search_jobs.select` (`backend/api/v2/search_jobs.py:262`) should drop candidates for which `training_rounds.same_answer` is true, before `rank` and before `automatic_training.winner`. If none is left, it should finish as failed with `NOTHING_LEARNED`. `same_answer` needs `missed`, `rejected`, `defects` and `goods`. The candidate's validation record calls the second one `flaggedGood` and does not hold the number of good photos.
- This matters because the default fast classifier, the patch model and segmentation do not train through `getitune_fit.py`'s classification counts. My rule never sees them, so a search can still pick one that rejects everything.
- `search_jobs.run` (line 330-340) ends the whole search as failed when the **first** candidate fails, and goes on only after later ones. See section 6.

## 6. What needs a decision or a change in a file I may not touch

1. **The product's sample.** "샘플로 시작" trains 24 photos for five short rounds. With the feature model's file on the server it trains the fast classifier and ends well (run on the development server). Without that file it trains a network from nothing, and it now ends as failed (run on the hosted machine). Before, it handed over a model that gave every photo one answer. A first-time user on a bare installation meets this. I changed the sample's test so that it expects each outcome in its case; whether the sample may need the file, or needs a longer recipe, is for the owner of the product.
2. **Automatic search.** If candidate 1 learns nothing, the search ends there and the other candidates are never trained, although one of them might learn. In `search_jobs.py:332`, `index > 0` would have to let a first candidate with `NOTHING_LEARNED` pass on as well, and `winner`, which takes the first row as its baseline, would have to cope with its absence.
3. **The page line that shows the sentence.** `web/src/components/TrainingNotices.tsx`, `FailureReason`, lines 110-122 (held by `ds-simple-1`). The page already shows the full sentence, but as one text under the label "할 일", since the server sends cause and next step together. To show them apart: add a code such as `nothing_learned` to `FailureCode` (`backend/api/v2/response_models.py:29`), regenerate the API types, return it from `training_history.explain`, and give `causes` in `web/src/messages.trainingState.ts` the entry `rounds.failure.reason` with `rounds.failure.next`.
4. **Tests in held files.** They train on photos nothing can be learned from, or for too few steps, and expect a model. They fail once this branch is joined, until they are changed.
   - Backend, with a tested change ready in `rounds-held-tests-2026-12-24.patch` beside this report (`git apply` it): `test_automatic_training.py::test_budget_from_training_endpoint[2]` and `[4]`, `test_automatic_training_restart.py::test_automatic_training_continues_after_a_restart_and_candidates_get_test_photos`, `test_v2_enhancement.py::test_classification_recipe_training_and_prediction`, `test_assistant_product_journeys.py::test_build_from_folder_report_misses_and_download_package` and `::test_search_three_and_keep_fewest_misses`. The patch uses the new helper `backend/tests/learnable_photos.py`.
   - Browser, not changed and not tried by me: `web/e2e-http/training.spec.ts:84`, `operation.spec.ts:839` and `enhancement.spec.ts:163` expect two models after an automatic training and now get one; `training-curves.spec.ts:112` trains three rounds; `status-reads.spec.ts:330` starts a search whose first candidate now fails; `progress-time.spec.ts:154`, see the next point. The three-round training needs about 20 rounds with learning rate 0.01. The automatic ones need about 160 photos of each kind in two clear colours, because the automatic plan takes no other recipe (that number worked in the backend tests).
5. **What those browser tests show about the product.** Without the pretrained file, the second candidate of an ordinary automatic training learned nothing in projects of 20 to 120 photos. Such a training used to end with two models to compare and now ends with one, plus a failed candidate that says why. Also, when the **last** candidate fails, the step list on the training page goes from "검증" back to "모델 학습 · 학습 준비 중" for a moment (`web/src/screens/train/trainingSteps.ts:22`). The rule for that was there before; this change makes it easier to meet.
6. **Leftovers to delete when free.** `sortComparison` and `bestMarks` in `web/src/domain/training.ts`, and `compareOrder`, `compareCriterionOrder` and `reviewMostly` in `web/src/messages.ts`, have no user but their own tests.

Also worth knowing: `scripts/rebuild/journey_smoke.py`, a hand-run script, trains on photos that are the same in both classes and will stop at "failed" on a machine without model files. Research scripts that call `getitune_fit.py` directly will meet exit code 23. Models made before this change have no `goods` in their record.

## 7. What I ran

@@RUNS@@

Not run: the whole backend suite (as told), `test_getitune_cuda.py` and any other GPU run.

## 8. What I looked at

Screens from `training-rounds.spec.ts`, taken against a real server at 1366x768 and 1920x1080.

- **Comparison table, both sizes.** The usable model is first with "놓친 불량 공동 최소" and "동률 중 과검출 최소". The other is last with the red "✕ 양품 3장을 모두 불량으로 봄", and the caution above names that model. Nothing is cut off or pushed out of the table. The useless model on this page is staged: both models were really trained, and the test rewrites the answers of one in the server's reply, because the training no longer produces such a model.
- **Failed training, both sizes, and the start page "오늘", both sizes.** The full sentence is readable, wraps in two lines, and the button to the training page is below it. The label "할 일" stands before the cause as well; point 3 of section 6 removes that.

## 9. Open

- The points of section 6.
- Nearly useless rounds such as (0,27) of 28 are still kept (section 2). Whether "nearly every good photo rejected" should count as "learned nothing" was not part of the decision.
- All counts come from drawn photos. I ran nothing on customer photos.
- `AGENTS.md` was not in this tree; I followed `CONTRIBUTING.md` and the code guide.
