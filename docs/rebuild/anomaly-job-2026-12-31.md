# Trainings that end `failed` on the hosted machines (R789, R793, R795)

2026-12-31, branch `fx-anomalyjob-1`, on the stack head `a907586cb1`. All numbers are from hosted runs named by their
number, or from the development server (`mvr`).

## Causes

**R789** (`test_synthesis_model_record`, "a training job ends failed"). The job said `nothing_learned`, and it was right.
The case marked photos as good that showed the same red square as the defects. In validation the model then rejected all
good photos (`defects 3, goods 3, missed 0, rejected 3`), and the product keeps no such model (R100). It ended so only in
some runs because the input was ordered by the random photo ID (R795): every run was another draw. The processor type,
memory and time have nothing to do with it; my first guess (type of processor or region) was wrong.

**R793** (`prelabel.spec.ts`, "four trainings in a row give no usable model"). The four trainings were one: the same
project, input order and seed give the same model, byte for byte. A short training from nothing finds nothing in a small
share of the draws, and the case repeated that same draw four times.

**Behind both: the check for detectors never ran.** `backend/engine/finished_model.py` opened the detector without the
task of its project, so the check ended in `KeyError: 'task'`, left the mark `learning-check-failed` and kept the model as
`done`. All 30 of 30 detectors of run 52887920240 carried the mark.

**R795.** The training input was ordered by the photo ID, which is new with every upload.

## Evidence

| Run | What | Result |
| --- | --- | --- |
| 52839452172, 52866272051 | the lanes as reported | R789 red in both; R793 red in the second |
| 52878952144 | the R789 case unrepaired, 18 turns on 6 machines | `patch_resnet18-syntheticOnly` red 3 times, `nothing_learned`; `segnext_t-mixed` 0 |
| 52878952144 | three trainings in one detection project | same weights on 6 of 6 machines; 1 of 12 projects without a threshold, in all 3 trainings |
| 52887920240 | good photos as they were, 1 round | nothing learned in 6 of 48 projects (4 of 24 and 2 of 24); 8 rounds: 0 of 48 |
| 52887920240 | good photos without the square | 0 of 96 |
| 52887920240 | pre-box recipe, 30 projects | 1 without a threshold; with the 12 above 2 of 42 |
| 52900689459 | the R789 cases repaired, 4 machines, twice each | 8 of 8 turns green, both parameters each time |

`test_finished_model.py` on the development server: with the real `Detector` 2 failed, 26 passed without the repair of the
check, 28 passed with it.

## The detector's check now works: what the browser specs show

Trainings that end as nothing learned, k of n projects.

| Spec | Photos/defects, setting before | Before | Setting now | Now |
| --- | --- | --- | --- | --- |
| `prelabel` | 160/112, fast | 1 of 18 | unchanged; each attempt has photos of its own | 0 of 12 |
| `missed-counts` | 80/56, fast | 4 of 18 | all 50 rounds | 0 of 8 |
| `lifecycle`, `review-pace`, `review-state` (3), `stage-pages`, `viewer` | 40/28, fast | 12 of 24 | all 50 rounds | 0 of 36 |
| `enhancement` | 32/20, 1 and 2 rounds | 24 of 24 | 40/30, 80 and 90 rounds | 0 of 36 |
| `label-correction` (team, boxes) | 32, 2 rounds | 8 of 8 | 60 rounds, defects that can be seen beside those that cannot | 0 of 10 |
| `compare-unseen` (detection) | 30 and 22 rounds | 0 of 16 | unchanged | |
| `oriented` | 40 rounds | 0 of 8 | unchanged | |

"Before" is run 52893843436. "Now" is run 52926635008, which holds the R795 repair, with photos of their own in every
project; the 40/28 row and `label-correction` count run 52907383213 (before R795; its last jobs were cut off and are
not counted) too: 0 of 24 and 0 of 8 there. All specs of the table were green in both runs. R795 did not change the
rates visibly: the fast setting on 40/28 still learned nothing in 3 of 12. For `enhancement` 60 rounds on 32/20 were
not enough: 0 of 12 before R795, 1 of 12 after it. It has 24 photos to learn from instead of 16 now, and more rounds
(run 52940335633: 0 of 36, the spec itself 4 of 4 green on two machines). Since R795 a spec's photos give the same
input in every run, so its training is no new draw each time; the draws above come from photos of other colours.

More rounds alone did not help. With 30 or 50 rounds 4 of 36 (40/28) and with 40 or 60 rounds 14 of 24 (32/20) still learned
nothing (run 52900689459): 60 rounds ended after the same 68 seconds as 40. The training stops when validation has not improved for 10
rounds, and a detector that starts from nothing scores 0 for its first rounds. The specs therefore set the ordinary
setting `patience` to 50. With only that added to the fast setting 3 of 12 still learned nothing.

Two backend cases with a real detector were affected too (run 52907383213): the one-button case of
`test_certifying_cohort_2026_12_22.py` red 6 of 6 (its photos show no defect at all) and the detection case of
`test_evaluation_after_a_move_2026_12_25.py` red 1 of 6. The first uses the fixture `unlearned_is_kept` now, which leaves
the check out for journeys about what follows a training; the second trains all its rounds. Both were green 6 of 6
afterwards (run 52922394198).

## What changed

Product:

- `backend/engine/finished_model.py`: the detector is opened with its task, so that the check runs.
- `backend/api/v2/detection.py`, `segmentation.py`, `anomaly.py`, `backend/engine/getitune_adapter.py`: R795, below.

Tests:

- `backend/tests/training_end.py`: `require_done` says the code and the message of the job and of each candidate. Used by
  every training wait of the anomaly lane's files.
- `test_crosscheck_late_tenth_2026_12_31.py`: the mark on Q77 is gone, its assertion is unchanged. Its **sample test** ends
  through `require_done` now: a bare `assert ..., dictionary` cannot pass there, because pytest shortens the dictionary
  before its error.
- `test_v2_synthetic_defects.py`, `test_automatic_training.py`: the good photos show no defect.
- `prelabel.spec.ts`: up to four attempts, each in a new project with photos of its own. It ends red after four, and at
  once for any other failure. With a product that never gives a
  threshold it was red after the four attempts, with the message meant for it (run 52922394198).
- `oriented.spec.ts` was red 3 of 8 for another reason: when the model misses photos the card's large line gives their
  number, and the prohibition stands in the badge `운영 검사 불가`. The spec knew only the two other sentences.
  `missed-counts.spec.ts` had the same gap. Both accept the badge now.

## R795: the training input

The same photos with the same labels and settings now give the same input. `store.draw_order` is used as it is.

| Place | Fault | |
| --- | --- | --- |
| `detection.py:247` | yes | repaired; rotated boxes are read from the same input |
| `segmentation.py:353` | yes | repaired |
| `anomaly.py:349` | yes | repaired |
| `getitune_adapter.py:193`, quick classification | yes | the folds for the pass line are drawn over groups named by the smallest photo ID; named by the first picture's digest now |
| `dataset_loaders.py:540`, other classification and patches | no | by class folder and file name |
| `ocr_learning.py:112`, reading | no | by digest |
| `enhancement.py:232`, restoration | no | in the order of the request, scenes by name |
| `routes.py:2587`, `automatic_training.py:92`, `training_options.py:328` | no | counts and quantiles, no input |
| pre-box limits, evaluations | no | read the order of the training's own input; each photo is judged by itself |
| `drift_reference.py:140` | not an order, left | an older model without a recorded reference measures the first photos by ID when there are more than its limit |
| `label_queue.py:97` | not a training, left | reference photos of the review queue |

`test_same_photos_same_input_2026_12_31.py` uploads the same photos three times in different orders and compares what the
training process is given: 7 failed before, 7 passed after (`mvr`). On two hosted machines the same
photos, uploaded twice in different orders, trained to the same weights, byte for byte, for detection and segmentation
(run 52926635008).

For a customer with models already:

- A new training after the update can give another model than one before it, although nobody changed a photo, label or
  setting. This is so once; later repeats agree.
- Existing models are untouched: they keep their own record and folder. The two folders whose name comes from the state
  carry a new form (`detection-v5-`, `model-input-segmentation-v2-`), or an unchanged project would have found its old
  folder and kept the old order. A folder of the old form stays as long as a model names it.
- `signature`, `splitDigest` and the manifest digest do not contain the order. `stale` still means that photos or labels
  changed, which is true. One sentence stays by decision (below): a comparison of a model from before with one from after says
  `같은 사진·이름표·설정으로 학습한 모델들입니다.` (`messages.record.ts:306`). Its words are true, but it does not say that
  the order differed.

## The patience of a detector that starts from nothing

`getitune_fit.default_patience`: a detection training without a pretrained file and without earlier weights waits as many
rounds as it has, so it is never ended before it found something. A chosen `patience` stays, and so does every training
with a file or earlier weights. The settings page shows the number that is used (`patienceWithWeights` is the other one), and
the range of the setting goes to 200 for detection, as the rounds do.

**Which state is kept:** the best round by validation (`val/mar_100`), not the last one. More rounds cannot make the kept
model worse by that measure.

**Why 10 rounds were often fewer.** On a small set the engine validates only every few rounds and divides the patience by
that interval, with at least 5 validations. With 28 training photos the old default ended a training near round 28 of 36.
The fast setting on 160 photos has 10 rounds in all, so the old default could never end it early.

Hosted machines without a graphics card, the product's own defaults, every training in a project with photos of its own
(run 52975879243). "Nothing learned" is k of n; "all rounds" is how many trainings ran to their end; the times are the longest one.

| Photos/defects, setting | Nothing learned, before | after | All rounds, before | after | Longest, before | after |
| --- | --- | --- | --- | --- | --- | --- |
| 32/20, fast (42 rounds) | 9 of 12 | 1 of 12 | 3 of 12 | 12 of 12 | 149 s | 249 s |
| 40/28, fast (36 rounds) | 3 of 12 | 0 of 12 | 9 of 12 | 12 of 12 | 214 s | 279 s |
| 40/28, precise (50 rounds) | 4 of 12 | 0 of 12 | 8 of 12 | 12 of 12 | 350 s | 352 s |
| 40/28, fast, `yolox_s` | 0 of 6 | 0 of 6 | 6 of 6 | 6 of 6 | 160 s | 220 s |
| 160/112, fast (10 rounds) | 1 of 12 | 3 of 12 | all | all | 226 s | 286 s |
| 160/112, precise (50 rounds) | 0 of 4 | 0 of 4 | 1 of 4 | 4 of 4 | 984 s | 694 s |

- **Ended early and learned nothing were the same trainings** in the three rows of the small sets: 9, 3 and 4 before.
- **The longest time hardly grows.** Before, too, a training that improved in time ran all its rounds. What takes longer is the one that used to end
  early with nothing: on the same type of processor (40/28, precise) 208 s before, about 347 s now, and it ends with a model.
- **Times of different rows and columns are not comparable** unless the machine is the same: hosted machines differ. 40/28 precise ran on the same type
  both times (350 and 352 s for all 50 rounds). At 160/112 precise the "after" machine was the faster one.
- 160/112 with the fast setting has 10 rounds, so the old default could never end it early. The rule changes nothing there: both
  halves trained the same photos for the same 10 rounds with the same patience of 10. The 1 and the 3 come from two types of processor, which
  do not give the same weights.

**Other kinds.** Classification from nothing has a length rule of its own (`scratch_recipe`; 0 of 36 learned nothing). Patches,
anomaly and the rotated `rfdetr` always start from a file. Segmentation from nothing keeps its default: 0 of 12 learned nothing (40/28, fast, the same run), so the fault does not show there.

**Specs that set `patience` to 50.** With the new default these could go back to it: the users of `site-helpers.ts`
`SHORT_DETECTOR` (`missed-counts`, `lifecycle`, `review-pace`, `review-state`, `stage-pages`, `viewer`, `enhancement`), the team
spec `label-correction`, and in the backend `test_evaluation_after_a_move_2026_12_25.py`. They keep their number of rounds. All
are left as they are; none is about the default.

**The attempts of `prelabel`.** They are still needed: its set (160/112, fast) is the one row that the new default cannot change, and
its first attempt gave no model in 1 of 12 projects before and 3 of 12 after, 4 of 24 together. Every first attempt that ended with a
model had a threshold. The spec itself was green in run 52968886446.

## The button `다시 학습`

It is neither removed nor locked. For the two causes it says that the same photos and settings give almost the same result.
"Almost" is measured: on the processor the same photos and settings gave the same weights in 3 of 3 turns, on the
graphics card of the development server different weights in 3 of 3 turns, for detection and segmentation alike.

## Two decisions without a change

- **The comparison of models before and after the update** keeps its sentence. The update notes say that the first
  training after the update can differ once, for all kinds, and why; and that a detector trained with a version between
  2026-12-25 and this update says that its learning was not checked, and passes nothing, until it is trained again.
- **The drift reference by ID** stays: inside one project the IDs do not change, so every look measures the same photos, and a
  choice by a random ID is not a biased choice.

## AJ1: a model whose learning could not be checked passes no photo

The mark `learning-check-failed` (`finished_model.CHECK_FAILED`) was only a warning. It is a condition of a pass now:
`Condition("learning_check", by=(OWN,), every=True, ends=LASTS)` for a photo and for a line answer, asked of the model that
judged, once per round. A pass that a person gave is not asked.

- **Place.** After `model_files` and before `line`, not only before `field_evidence`: on a line the evidence of the field is
  asked by `line`, which stands earlier. More evidence never ends this hold, a new training does. `completion_signal` was
  not touched.
- **When a photo is judged** the reason is given at once (`inspection.hold_pass`, also for the single photo;
  `line_inference._record_line`), also in place of `pass_candidate_held` and of `unverified_empty_detection`, a
  detector's own word for a photo without boxes (`pass_invariant.LACKS_EVIDENCE`).
- **A model folder that cannot be read** is no model without a mark: the error is raised, as for the model files.
- **Sentence:** `이 모델은 학습 성과를 자동으로 확인하지 못했습니다. 합격 후보는 사람이 확인합니다. 다시 학습하십시오.`

Registries that needed the reason:

| Registry | For |
| --- | --- |
| `pass_stops.CONDITIONS`, `REASONS` | every exit, the reasons that a round can end |
| `decision_reasons.MESSAGES`, `messages.designated.ts`, `messages.ts` | the sentence, on the server and on the page |
| `held_now.MODEL_PAGE`, `held_now.model_stops`, `messages.access.ts` | the work list, with the way to the model page |
| `pass_progress.conditions`, `messages.counts.ts` | the page of the conditions for an automatic pass |
| `line_timing.JUDGED_REASONS` | a line answer that was judged |
| `upgrade_comparison.TOLD` and the candidates it sets aside | the comparison before an upgrade |
| `field_evidence.HELD_REASONS` | records without `modelWouldPass`: the model had found the photo good |
| `inspection.hold_for_drift`, the same tuple in `_record_line` | a hold of the drift watch still goes first |
| `test_field_tally` `COUNTED`, `STATES` of `test_one_verdict_at_every_exit.py`, the round of the shared reasons, two page unit files | tests |

**With the lock closed, before and after the mark** (`test_with_the_lock_closed_only_the_named_reason_changes`, detection and
segmentation, with and without evidence of the field):

| Exit | Verdict, before and after | Reason before | Reason after |
| --- | --- | --- | --- |
| Photo page, list, single photo | 재검, same | `pass_candidate_held`; for a single photo without boxes also `unverified_empty_detection` | the new sentence |
| Counts of the inspection, photos that wait | same numbers | | |
| CSV, ledger | 재검, same columns | the sentence of `pass_candidate_held` | the new sentence |
| Copies | folder `재검`, same | | |
| Line answer | the request is refused (`line_not_offered`), same | | |
| A pass kept from an earlier version, every exit incl. the report | 재검, same | `automatic_pass_not_offered`; without a recorded digest of the model `model_files_unconfirmed` | the new sentence; without a digest unchanged |

So your expectation holds: the named reason changes, no count and no folder does. The last row is the state list of
`test_one_verdict_at_every_exit.py`, which `test_release_lock_exits.py` reads with the lock closed.

**Pages that say what a model may do.** `modelStanding.ts` `unchecked` and the models panel already warned. Their longer text
ended with "check the results yourself, then use it"; it has a third sentence now: `합격 후보는 사람이 확인합니다.` The manual says it in `auto-pass.md` and `line-connection.md`.

**When the mark cannot be saved** the error is no longer swallowed: the training ends `failed`. A full disk reads
`서버 저장 공간이 부족했습니다.` with the way to the storage page (`training_history._DISK`); any other error reads `학습이 예상하지
못한 오류로 끝났습니다.`

## AJ2: what the photos hold orders the classification input

`getitune_adapter.in_draw_order` puts the rows of each class in each split into `store.draw_order` (digest, file name, ID),
for ordinary classification, the frozen network and patches over classes. The digest comes from the manifest beside the
photos, and from the file itself for a folder without one. `frozen_classifier_fit.py` sorted by file name again; it takes
the rows in the order given.

**No new folder form is needed.** The snapshot folder holds the same files as before; the order is written only into the
input recipe of each training (`getitune-input.json`). An existing model keeps its recorded rows, and a new training writes
its own. Detection and segmentation needed one because their folder itself holds the ordered annotation file.

After a restore an evaluation reads the photos from the folder, by file name. It now follows the model's own list
(`automatic_training.in_own_order`), so that the evaluation is the same record as before the restore.

`test_same_photos_same_input_2026_12_31.py` covers classification and patches too, and uploads the same photos under other
file names.

## AJ3: an anomaly check that could not be made

A validation photo without a valid score made the check answer "nothing to compare". It is a check that was not made now
and leaves the mark. Validation without a defect stays as it was: nothing to compare.

| Kind | The same pattern? |
| --- | --- |
| Classification | no: a missing prediction raises, and a prediction is always a class |
| Detection | no: a photo that cannot be evaluated raises, which leaves the mark; no confidence means "no box found" |
| Segmentation | no: a photo that cannot be scored ends the training; an empty score counts as missed, not as nothing |
| Patches | no: a failed prediction and a missing verdict both raise |

## The comparison of the customer journey

I expected the new reason in the answers of the life. It cannot appear there today, for two reasons:

- The journey trains only `goodbad` and `kinds`, both classification; the detection, segmentation and anomaly projects hold
  photos alone. The published version (2026-12-17) has no end check at all, so none of its models carries the mark.
- A pass of the published version has no digest of its model. `model_files` stands earlier in `CONDITIONS`, so such a photo says
  `model_files_unconfirmed` also with a mark (state "no model files kept, and never checked").

So the rules for photos, rows, CSV, decisions, search, queue, home and trends (`STOP`) stay as they are, and the new reason
in one of them is a difference. The three places that took any reason, or none, are bound to the model now. The
mark is asked of the data folder (`carries_the_mark`), not of an answer of the server.

| Answer | Rule |
| --- | --- |
| `/models`, `learningCheckFailed` | true exactly for a model with the mark; it was fixed to false |
| Notice of a pass that leaves as a re-check (`held_reasons`) | the new code only if the `modelId` of the notice carries the mark |
| A photo read again in step `continue` (`another_photo`) | the new code only if the model of the inspection carries the mark |

Should the published version move to one between 2026-12-25 and this update with a detector in the journey, then these rules take
the marked model and `STOP` needs a second look, because its passes then have a digest.

## Smaller items

- **`unlearned_is_kept`:** `test_only_these_journeys_train_without_the_learning_check` names its ten users and fails for an
  eleventh, however it asks (argument, mark, name or source).
- **`local_training_worker.py:840`:** no request of the web product ends there. Every plan of `/api/v2` names `getitune` or
  `anomalib`; only the profiles `legacy` and `smoke` (`MODU_V2_TRAINING_PROFILE`, a test setting) do not.
- **`routes_training.py:632`:** no request either. It needs `local_execution='embedded'` and the older route
  `/api/training/start`; the team server passes only `/api/v2/` on to that application (`team_server.py`, `target = self.core`).
- **Patience on a processor:** from nothing the shown value and the used one are the number of rounds. With a pretrained
  file the automatic plan names none and the engine waits its own 10 rounds, the 10 that is shown; the same for
  classification with 5. `test_yolox_scratch_start.py` reads this from the engine's six recipes, so an engine with another
  number is seen.

## Questions of the coordinator

**A detector trained before the repair** keeps its mark: it is taken away only when the check runs again at the end of a
training. The model list and the result go on saying `학습 성과를 자동으로 확인하지 못했습니다. 검증 사진의 결과를 직접 확인한
뒤 사용하십시오.` Every detector that reached the check since both changes of 2026-12-25/26 met (`7f22cd8839`, `184cda4b52`)
carries it; older ones have neither check nor mark. Nothing was changed for these models.

**What a person reads.** After nothing learned: `불량 위치가 정확히 표시되어 있는지 확인하고 불량이 잘 보이는 사진을 늘려 다시
학습하십시오.` Without a threshold: `… 직접 박스를 그려 확인한 뒤 다시 학습하십시오.` Both ask for a change first. The card of the
failed training has beside them the button `다시 학습`; what it says now stands in its own section above. For a failure of
unknown cause the text is `다시 학습하십시오.` alone (`messages.trainingState.ts:115`), which is left as it is.

**A customer's server without a GPU** needs no more memory or time for this. It needs the approved pretrained file; without
it, enough photos in which the defect can be seen, and enough rounds.

## Open

- **Red on the merged base, not mine.** These are red on `b8c66041c4` without this branch's later changes too (`mvr`):
  - `test_line_timing.py::test_every_reason_of_the_product_is_placed`: `no_completion_signal` (`5f9e3ed23a`) is in no list of the line's
    reasons. `test_release_lock_exits.py::test_the_lock_is_the_last_condition_and_is_about_the_models_own_pass_only`:
    `completion_signal` stands after the lock. Both belong to the lane of R812.
  - `test_crosscheck_explain_round3_2026_12_22.py::test_photo_cache_after_restore`, all three (`image?size=512`, `view/base.jpg`,
    `view/0/0/0.jpg`): the picture of a photo that was replaced on the disk is refused with 409, and the case expects to see it.
- `test_v2_training_options.py::test_advanced_journey` is red on the merged base with the engine: `heldPasses` is missing in the answer that
  makes an evaluation, and stands in the list.
- **The older red case** `test_quality_real_data.py::test_finetuned_checkpoint_keeps_passes_withheld_without_crossfit` passes on the merged
  head with the engine. It was red in the first round, before the merge.

## Runs of the second round

The whole backend suite was not run. The groups you named, by the number of test files: `finished_model` 11, `frozen_classifier_fit` or
`dataset_loaders` 52, `customer_api` 13, the new reason 5, `upgrade_comparison` 22; with the changed files and the always-files 108 in all.

- **Hosted, 102 of the 108 files** (run 53000026109): 4371 passed, 5 failed. Four are the red cases of the base above (the fifth of them was
  not in this part). The other was the new condition without a row in `NOT_ASKED`; repaired, and green afterwards (24 passed, `mvr`).
- **Development server, the 6 files left out there**, because I had put one withheld file on the hosted list: 152 passed, 1 failed (the
  timing case of the base). Only the name of that file stood in the workflow, not its content.
- **Pages** (the same hosted run): 4294 unit tests passed, 1 failed (`messages.release.test.ts`: my sentence sounded like a promise), lint red
  for one line. Both repaired. Typecheck and lint of the whole folder
  and the three page files are green on the development server; the whole page suite was not repeated after these two lines.
- **The patience part before the merge** (run 52968886446): 429 page files green, 66 tests with pictures, `prelabel` and `oriented` green, backend
  parts 3 to 7 without a failure; parts 0 to 2 and `compare-unseen` in run 52975879243, green.
- **Engine set** (`mvg engine`, once, 29 files): run 53012865265 on `8e6dc63f84`: 1020 passed, 3 failed, 19 skipped.
  - Two were mine, `test_evaluation_after_a_move_2026_12_25.py::test_a_trained_model_is_evaluated_the_same_after_a_restore`
    (`efficientnet_b0`, with and without a masked region): the order after a restore (AJ2). Repaired; with the engine on the development
    server 2 passed, and the files `same_photos_same_input` and `training_after_a_move` 31 passed. The set was not run again after this repair.
  - `test_v2_training_options.py::test_advanced_journey` is red on the merged base too (`mvr`): the answer that makes an evaluation says
    `heldPasses: null`, the list says 5. Not mine, left.
  - The older red case (`test_finetuned_checkpoint_keeps_passes_withheld_without_crossfit`) passes on this head.
- The customer life itself was not run.

## Runs of the first round

The whole backend suite was not run.

- Development server, the 79 test files that name what changed, without the engines: 2636 passed, 0 failed, 76 skipped, 25
  expected failures. The withheld security files: 34 passed, 0 failed, 2 expected failures.
- Development server, 14 of these files with both engines: 472 passed, 0 failed, 1 expected failure (Q78).
- Hosted engine set (`mvg engine`): run 52952286770, 20 files: 807 passed, 1 failed (the older case above),
  5 skipped.
- Typecheck and lint of `web/`: exit 0 (run 52940335633, the same `web/` as the hand-in).

## Life rules for the patience names (R832)

After an update the settings dialog of a detector starting from nothing proposes all rounds for `개선 없이 기다릴 회차`
(`SettingsView`, `defaultPatience`). I found no promise of 10 in the pages or documents of the published version
(`888996cf5f`). Its `web/src/messages.ts` explains when training stops without naming a number.

The rules in `scripts/acceptance/customer_api.py` cover the update and both restores.

- In training, `ADDED` requires `patienceWithWeights` to equal the published `defaults.patience` where that was a number on a
  detection network outside `training_options.PATCH_MODELS`. Elsewhere only null is allowed if the name appears.
  `ADDED` sees only additions, so `catalogue_says` also reports a missing number.
- For enhancement, `CATALOGUE` requires `none`. All ten entries of `enhancement.catalogue` leave the name unset. The route uses the
  shared `CatalogueResponse`, whose `CatalogueModel` writes null even for restoration.
- Training, `UPDATED` names the two places. `catalogue_says` checks each entry even when the old answer would agree.
  A detector's patience range equals its range of rounds. With `defaults.pretrained` false its waiting time equals its
  own current `defaults.epochs`, otherwise it keeps the published number. Patches and other tasks keep both published
  values. The rotated RF-DETR has neither setting. All these predictions fit the comparison.

I read the estimate, training list, stored `requestedSettings` and enhancement recipe. None copies these catalogue
changes into a saved choice or another answer.

**Cases.** In `backend/tests/test_acceptance_guards_2026_12_30.py` each case first requires the valid answers to pass.
The old rules failed there with the three reported differences. The new rules accept those answers and reject each
single change. These are the red node IDs relative to that file.

```
test_catalogue_patience_after_update[compare]
test_catalogue_patience_after_update[restore-1]
test_catalogue_patience_after_update[restore-2]
test_catalogue_patience_uses_the_published_number
test_catalogue_patience_rejects_one_wrong_value[other-weight]
test_catalogue_patience_rejects_one_wrong_value[missing]
test_catalogue_patience_rejects_one_wrong_value[scratch]
test_catalogue_patience_rejects_one_wrong_value[weighted]
test_catalogue_patience_rejects_one_wrong_value[range]
test_catalogue_patience_rejects_one_wrong_value[patch]
test_catalogue_patience_rejects_one_wrong_value[patch-range]
test_catalogue_patience_rejects_one_wrong_value[rotated]
test_catalogue_patience_rejects_one_wrong_value[classifier]
test_catalogue_patience_rejects_one_wrong_value[class-default]
test_catalogue_patience_rejects_one_wrong_value[enhancement]
```

**Development server (`mvr`), one run at a time.** The first pair wrote explicit nulls on the other training entries.
The second pair left those names out as the training route does and added `[missing]`. Each pair used the same tests
before and after the rule change. The first invocation with plain `python` found no interpreter and ran no tests.

| Selection | Starting load | Passed | Failed | Expected failures | Skipped | Setup errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| First cases, before | 20.42 | 0 | 14 | 0 | 0 | 0 |
| First cases, after | 20.46 | 14 | 0 | 0 | 0 | 0 |
| Final cases, before | 21.04 | 0 | 15 | 0 | 0 | 0 |
| Final cases, after | 21.28 | 15 | 0 | 0 | 0 | 0 |
| All 13 files naming `customer_api`, including the historical installations | 20.79 | 1589 | 0 | 12 | 0 | 6 |
| Those six alone with `-p no:mv_free_apps` | 27.21 | 0 | 0 | 0 | 0 | 6 |
| Upgrade report words, every test has a lane, repository checks, anomalib catalogue, both homeload files, kept figures leave, one exit rights, fourth security review | 22.90 | 109 | 0 | 2 | 0 | 0 |
| All 13 `test_review_security_third*` files | 25.07 | 34 | 0 | 2 | 0 | 0 |
| **35 whole files, each counted once** | | **1732** | **0** | **16** | **0** | **6** |

Both runs stopped at `ninth_installation` in `backend/tests/test_crosscheck_life_2026_12_30.py:2392` for these six cases.
The fixture reads `site.port` before startup. Commit `dc5c4cb810` removed that attribute from `rollback.Site`.
The installation now reads its address after the service starts. I left this separate fixture unchanged.

```
test_ninth_returning_without_a_recheck[printed-2ab0b5103d]
test_ninth_returning_without_a_recheck[printed-16984d9803]
test_ninth_returning_without_a_recheck[current-2ab0b5103d]
test_ninth_returning_without_a_recheck[current-16984d9803]
test_ninth_unsealed_next_step
test_ninth_resume_preview_checks_which_service_runs
```

I ran no hosted life, whole backend suite or browser. No product code changed. All eight pytest commands ended.
The process list showed nothing left in the checkout or scratch folder before `mvr --drop` removed both.
