# Report: training that waits or runs, and time figures (branch `sf-train-1`, 2026-12-24)

The task was batch T2 of the screen-fix plan: four rows, one commit per row. The base is `acbebd38e`. All new sentences of the screens are in one new file, `web/src/messages.sfTrain.ts`; no existing message file and no manual page was changed.

| Row | Outcome | Commit |
| --- | --- | --- |
| S144 a waiting training promised an end within minutes | closed | `34b9654d7` |
| S155 the device of a running training (server and page) | closed | `7aabb83a8` |
| S157 what the processing time leaves out | closed | `44e7c38a6` |
| S48 and 13-36 a time measured on this server in the model list | closed; the time of real inspections is not shown | `b3a38f808` |

## S144: a training that waits

**Before.** While the training of the sample project waited for the device, the page said "30초에서 몇 분 안에 끝납니다" under the card. For other projects it said that a training may take several minutes or more. Nothing said how many trainings were ahead.

**Now.** As long as the training waits, the line under the card says so, for every project. There are four forms:

- with a number: "이 학습은 이 서버의 앞선 학습 2건 다음 순서로 대기 중입니다. 차례가 되면 시작합니다."
- with a measured time, one more sentence: "앞선 학습이 끝나기까지 약 14분 걸릴 것으로 예상합니다(이 서버에서 같은 조건으로 끝난 학습 기준)."
- with nothing ahead: "이 서버에 앞선 학습은 없으며, 장치가 배정되면 시작합니다."
- when the server gives no number (an older server, or a queue that cannot be read): "이 학습은 대기 중입니다. 장치가 배정되면 시작합니다."

When the training starts, the earlier line comes back.

**How the number is made.** `JobScheduler.trainings_ahead` in `backend/engine/job_scheduler.py` takes the trainings of all projects that hold the device now, and the queued ones that the scheduler would take first. Its order is the scheduler's own: priority, then the project and the person with fewer running jobs, then age. So the number can change when somebody else submits a job; it is the state of this moment, not a promise. Inspections and photo imports are not counted.

**What leaves the server.** Only `trainingsAhead` and `trainingsAheadSeconds` (`backend/api/v2/waiting_trainings.py`, two lines in `_training_view` of `routes.py`, two fields in `response_models.py`). No name, id or project of another training is returned. The log names only the type of an error.

**When a time is given.** Every training ahead must have earlier trainings of the same basis that finished on this server. One without them leaves the time out. It is also left out when a training on the device has already taken longer than the earlier ones, when it is being stopped, and when more than one training holds a device, because their times do not add up.

**Tests.** `backend/tests/test_sf_train_waiting.py`: the order across projects; a member who cannot open either of the two projects ahead gets the number 2 and none of their names, ids or folders; the time only when all are measured; the cases without a time; a queue that cannot be read. `web/src/messages.sfTrain.test.ts`: the four sentences. `web/e2e/sf-train.spec.ts`: the sample project waits and does not show the old sentence. `web/e2e-http/sf-train.spec.ts`: the sentence with number and time.

**Seen.** At 1366x768 and at 1920x1080, each time in two forms. In the sample project (fake server) the line reads "이 학습은 대기 중입니다. 장치가 배정되면 시작합니다." and the promise of minutes is absent. In a project of a real server the line reads with "2건" and "약 14분" and takes two centred lines below the card. At 1366x768 both forms are visible without scrolling. For the second form the browser test replaced the queue fields of the job answer, because the test server cannot be made to wait at a chosen moment; the figures 2 and 14 minutes are therefore test values.

## S155: the device of a running training

**Before.** `_job_device_name` in `backend/api/routes_training.py` read the device of a running training from its start order. A training on the server's GPU has no device there, so the page said "장치는 서버가 지정합니다." until the end. After the end the device came from `model_meta.json`, which anomaly detection does not write and which the rotated-box engine writes without a device.

**Now.** Every training process writes the device it really uses into its own `status.json` when it starts. The server reads that file for a running training of every model family, checks that it belongs to this job, and accepts only a device name (`cpu`, `mps`, `cuda`, `cuda:N`). The receipt of a finished training keeps the same value. The page shows the device in the second step. While a running training has not reported one, the page says "이 학습이 사용하는 장치를 확인하고 있습니다." (`web/src/api/http/mapping.ts`).

**The adapter file.** `backend/engine/getitune_adapter.py` was not changed. Its waiting changes are near the place where the receipt could have been written, and the change was not needed: the receipt is written in `routes_training.py`, which nobody else changes. Anomaly detection and the rotated-box engine are covered by that.

**Tests.** `backend/tests/test_sf_train_device.py`: four task types on two devices, a status of another job, a device value that is no device name, a training inside the server process, the receipt with and without `model_meta.json`. The device is written there by the same callback that the adapter calls; no GPU training was run. `web/src/messages.sfTrain.test.ts` and `web/e2e-http/sf-train.spec.ts` check both texts of the page.

**Seen.** At 1366x768 and at 1920x1080, on a real server: "이 학습이 사용하는 장치를 확인하고 있습니다." and then "서버 지정 장치: GPU (작업 내 번호 0)" under "서버 장치 준비". The training was a real one on the CPU; the browser test replaced the device field of the answer to show the two texts. A real training on a GPU was not looked at.

## S157: what the processing time leaves out

**Before.** Beside the median of a model's processing time stood nothing. A longer text below the table said what is measured, but not that a real inspection takes longer.

**Now.** Beside the number: "사진 접수, 사본 저장, 기록 저장 시간은 포함하지 않습니다. 실제 검사에서는 이보다 오래 걸립니다." No factor is printed. The place is `TimingFacts` in `web/src/screens/train/ModelTimingView.tsx`, which the model page and the package page both use. `messages.timing.ts` was not touched.

**Tests.** `web/src/messages.sfTrain.test.ts` (the sentence stands in the same cell as the number and has no figure) and a browser case in `web/e2e/sf-train.spec.ts`.

**Seen.** At 1366x768 and at 1920x1080, on the model page (fake server and real server) and on the package page (fake server). On the model page number and sentence stand on one line. On the package page with the assistant open the sentence breaks into three lines at 1366x768 and two at 1920x1080, and nothing is cut off.

## S48 and 13-36: the time in the model list

**Before.** The model list of the training settings showed only the catalogue value, measured once on small generated photos: "참고 속도 1.91ms/장", with its condition below.

**Now.** If this server has measured a model of the same kind, the card shows that time and its condition instead: "이 서버에서 측정한 판정 시간 38.0 ms/장 · 크기 42.0 MiB", below it the device, the photo size, the input size and the number of photos. Otherwise the catalogue value stays as it was. Below the list stands once that taking the photo in, the copies and the records are not in the measured time and that a real inspection takes longer.

**Which record is taken.** The newest record of this project; if it has none for that kind, the newest one of another project with the same task type that the person can open. Records of projects the person cannot open are never used, and the name of the person who measured is removed. The photo size of the other project may differ, so it is always shown.

**Where records come from.** The server measures a model after a single training, when a person asks for it, and when models are compared. The automatic search also compares its candidates, on the validation photos. After one press of "학습 시작" the kinds it tried therefore have a time, sometimes from few photos (five in the test project). The number of photos stands on the card.

**How it is asked.** `GET /projects/{id}/training/estimate?measuredTimes=true` returns the times (`model_timing.measured_times`). A route of its own would have needed `access.py` and files of the assistant that waiting branches change. The query is optional and the answer without it is unchanged. The server reads at most 100 projects and the 30 newest records of each.

**Not done: the time of real inspections.** The decision allowed a measured time of real inspections beside S157's sentence. The files of this batch hold no such time per kind of model. It would need a figure from the inspection runs (accepted until recorded, per photo) kept with the model, in the inspection code that other branches change.

**A project the person cannot open.** `backend/tests/test_sf_train_measured.py::test_the_own_project_comes_first_then_other_projects_of_the_task_the_person_can_open` holds that a time measured there is not in the answer to that person: neither the time, nor the kind, nor the model's id.

**Tests.** `backend/tests/test_sf_train_measured.py` (newest record, own project first, a closed project and another task type left out, anomaly models, damaged files), `web/src/api/http/trainingInsightHttp.test.ts` (an older server gives no times), `web/src/messages.sfTrain.test.ts`, `web/e2e/sf-train.spec.ts` (one measured card beside a catalogue card) and `web/e2e-http/sf-train.spec.ts` (a project that never trained shows the time measured in another project; a kind that no spec trains has no record on the server and shows exactly the catalogue text).

**One line of an existing spec changed.** `web/e2e-http/training.spec.ts` expected the catalogue text on the EfficientNet card (line 138). By then the automatic search of that test has compared this model, so the card now shows the measured time. The coordinator allowed the change at this place, although `ds-simple-1` also changes the file; the two changes join without a conflict. The test now expects that the server holds a record for this kind and that the card shows exactly its figure. A form with two possible texts was dropped, because one of them would never run: on the development server the record was there with the source "comparison", and on the hosted machine the unchanged line failed also when the spec ran alone (runs below).

**Seen.** At 1366x768 and at 1920x1080, with the fake server and with a real one. In the real walk a model was trained and measured in one project; a second project that had never trained showed "이 서버에서 측정한 판정 시간 15.6 ms/장 · 크기 16.1 MiB" with "CPU 20스레드 · 사진 64×64 · 입력 128×128픽셀 · 20장의 중앙값", beside a card that kept its catalogue value. In the first look the sentence below the list touched the next box and did not say which time it meant; both were corrected and looked at again. With a real server at 1366x768 that sentence is below the visible part, because a third model card stands above it.

## What ran, and where

Nothing was tested on the Mac. "Hosted" is the hosted lane for focused checks (four cores, no GPU, no model files of the server).

On `dfab05c50`, which has the final product code:

| Lane | What | Run | Result |
| --- | --- | --- | --- |
| hosted | 96 backend test files related to `routes_training.py`, `model_timing.py`, `job_scheduler.py`, the adapter and the response models | 51601026249 | 1706 passed, 22 skipped |
| hosted | typecheck, lint, unit tests, build | 51604299353 | success |
| hosted | 17 specs of `web/e2e` that open the changed pages | 51604965184 | 155 passed, 1 failed |
| hosted | team server: `rehearsal`, `roles`, `team`, `team-start`, `signin` | 51605695739 | 37 passed, 2 skipped |
| hosted | real server: 20 specs of `web/e2e-http` that open the changed pages | 51606808309 | 70 passed, 1 failed, 1 skipped |
| hosted | `training.spec.ts` alone, unchanged | 51613104023 | 1 failed, the same line |
| development server | `backend/tests/test_review_security_third*` (withheld from the hosted lane) | | 12 passed, 2 expected failures |
| development server | `sf-train.spec.ts` with the fake server | | 3 passed |

After that commit only two browser specs of `web/e2e-http` changed. On the final code commit `b3a38f808`:

| Lane | What | Run | Result |
| --- | --- | --- | --- |
| hosted | `sf-train.spec.ts` and `training.spec.ts` | 51617620218 | 2 passed |
| hosted | typecheck, lint, unit tests, build | 51619135350 | success |

**The two failures.**

- `training.spec.ts :: 고급 학습: 설정으로 학습하고, 이어 학습의 거절 이유를 보며, 모델을 비교·지정하고, 후보 시험을 복구·중지한다`: caused by S48, corrected as described there. On the development server the whole spec passed with the measured text (1 passed).
- `training-state.spec.ts :: 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`: not from this branch. The start button is cut off at 1366x768 with the fonts of the hosted machine; the older commit `b7b1ccc33` fails there too, and `docs/rebuild/smallrows-report-2026-12-24.md` describes it. On the development server the spec passed with this branch (12 of 12, each test twice).

An earlier form of the `training.spec.ts` line, with two possible texts, also passed on the hosted machine together with `sf-train.spec.ts` (run 51613994949, 2 passed, commit since replaced).

**Not run.** The whole backend suite; the whole browser, team and real-server folders; any training on a GPU; the new tests against the old code (they use fields, texts and functions that the old code does not have).

## Open

- A time of real inspections per kind of model (S48, see there).
- The device of a real GPU training was not looked at on a page. It is held by tests with the status file that a training writes.

## Sentences for the manual

The manual was not changed. It needs these sentences, in Korean and in the matching places:

- Training page: "학습이 장치를 기다리는 동안에는 이 서버의 모든 프로젝트에서 앞선 학습이 몇 건인지 표시합니다. 다른 프로젝트의 이름은 표시하지 않습니다. 예상 시간은 앞선 학습과 같은 조건의 학습이 이 서버에서 끝난 적이 있을 때만 표시합니다."
- Training page: "학습을 시작하면 실제로 사용하는 장치를 표시합니다. 장치를 확인하기 전에는 확인 중이라고 표시합니다."
- Advanced settings: "모델 목록의 처리 시간은 이 서버에서 같은 종류의 모델을 측정한 기록이 있으면 그 값을, 없으면 참고 속도를 표시합니다. 두 값 모두 측정 조건을 함께 표시합니다."
- Model page: "한 장 처리 시간에는 사진 접수, 사본 저장, 기록 저장 시간이 들어 있지 않습니다. 실제 검사에서는 이보다 오래 걸립니다."

## Notes for the merge

- `web/src/api/generated.ts` is generated. After a merge that also changes response models, run `generate_api_types.py` and `generate_web_api_types.py` again instead of joining the text.
- `backend/api/v2/routes.py`: the signature and an early return at the top of `training_estimate`. `ds-simple-1`, `fx-evalinput-1`, `fx-evalsplit-1` and `fx-secondlabel-1` change lines further down in the same function.
- `backend/api/v2/waiting_trainings.py` reads earlier durations through `progress_estimate.history`. `ds-simple-1` changes `durations.estimate`; `history` keeps its signature, and a read that fails leaves the time out.
- `web/src/screens/train/SettingsView.tsx`: `fx-evalinput-1` and `fx-evalsplit-1` change other places of the file; one line of `fx-evalsplit-1` is in the same model card.
- `AGENTS.md` is not tracked in this worktree; I followed the copy of the main checkout.
- After this work the working copy and the captures on the development server were removed, and no process of this task was left there or on the Mac.
