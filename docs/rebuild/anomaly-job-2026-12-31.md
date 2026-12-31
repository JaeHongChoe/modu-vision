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
  changed, which is true. One sentence deserves a decision: a comparison of a model from before with one from after says
  `같은 사진·이름표·설정으로 학습한 모델들입니다.` (`messages.record.ts:306`). Its words are true, but it does not say that
  the order differed.

## Questions of the coordinator

**A detector trained before the repair** keeps its mark: it is taken away only when the check runs again at the end of a
training. The model list and the result go on saying `학습 성과를 자동으로 확인하지 못했습니다. 검증 사진의 결과를 직접 확인한
뒤 사용하십시오.` Every detector that reached the check since both changes of 2026-12-25/26 met (`7f22cd8839`, `184cda4b52`)
carries it; older ones have neither check nor mark. Nothing was changed for these models.

**What a person reads.** After nothing learned: `불량 위치가 정확히 표시되어 있는지 확인하고 불량이 잘 보이는 사진을 늘려 다시
학습하십시오.` Without a threshold: `… 직접 박스를 그려 확인한 뒤 다시 학습하십시오.` Both ask for a change first. The card of the
failed training has beside them the button `다시 학습`, which starts with the same photos and gives the same result
(`messages.ts:1031`). For a failure of unknown cause the text is `다시 학습하십시오.` alone (`messages.trainingState.ts:115`). Both are
left as they are.

**A customer's server without a GPU** needs no more memory or time for this. It needs the approved pretrained file; without
it, enough photos in which the defect can be seen, and enough rounds.

## Open

- **Finding for a decision:** on a CPU the default stops a detector that starts from nothing after 10 rounds without
  improvement, often before it finds anything. The product says so now instead of keeping an empty model, but the training
  is lost. A longer patience for a start from nothing would help customers without a pretrained file.
- The three findings above: the button that repeats, the sentence on comparisons, the drift reference by ID.
- **An older red case, not repaired:** `test_quality_real_data.py::test_finetuned_checkpoint_keeps_passes_withheld_without_crossfit`
  (line 131) is red with and without this branch's product changes (run 52922394198; `mvr`). After a new threshold the
  answer's `ordinaryThreshold` is 1.0 instead of 0.6; the field came with `e9829b284d` (2026-12-29). It needs the training
  engine, so a run without one skips it.

## Runs on the last state

The whole backend suite was not run.

- Development server, the 79 test files that name what changed, without the engines: 2636 passed, 0 failed, 76 skipped, 25
  expected failures. The withheld security files: 34 passed, 0 failed, 2 expected failures.
- Development server, 14 of these files with both engines: 472 passed, 0 failed, 1 expected failure (Q78).
- Hosted engine set (`mvg engine`): run 52952286770, 20 files: 807 passed, 1 failed (the older case above),
  5 skipped.
- Typecheck and lint of `web/`: exit 0 (run 52940335633, the same `web/` as the hand-in).
