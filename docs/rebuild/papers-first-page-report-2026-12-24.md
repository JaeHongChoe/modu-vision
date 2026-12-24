# Report: the first page of a signed paper says only what is true and names what its figures are of (branch `fx-papers-1`, 2026-12-24)

Base: `ft-resultcounts-1` at `23885b822`. One commit per point, in the order of the task. The rows are S333, S332, S321, S337, S340, S338, S342, S341 and S343. The repository has no `AGENTS.md`; the rules followed are those of the task and of `CONTRIBUTING.md`.

New logic is in `backend/api/v2/report_first_page.py`. The backend tests are in `backend/tests/test_papers_first_page_2026_12_24.py` (called "the test file" below).

## 1. Points, places and tests

### S333. The note about passes taken back counts passes only (`ad7fb686d`)

`report_first_page.TakenBack` reads each photo of the inspection once. A photo counts as a pass of this inspection in two cases:

- The inspection itself passed it, and no earlier inspection held it.
- A person passed it here and that pass stood: the two-person check was off, a second person agreed, or a manager settled it as good.

Three kinds of photo are never counted as "taken back":

- a pass that has only ever waited for its second person,
- a decision taken over from another inspection,
- a photo whose result was withdrawn because of its input (its row names that in 처리 상태).

Photos that only went back to a person have their own sentence and their own number. The two numbers are never added. `report_tables.py:798` creates the reader, `:873` fills the columns 당시 판정 and 지금 합격으로 내보내지 않는 이유, and `report_cover.py:1084` writes the sentences. Every photo of the first sentence has 당시 판정 and a reason in its row. For a pass that waits for its second person the reason is the state 두 사람 확인 대기, as at every other exit of the product. For every other photo it is in the column 지금 합격으로 내보내지 않는 이유.

| Case of the task | Test |
| --- | --- |
| (a) three passes stand, three photos are re-check because of an earlier inspection | `test_photos_an_earlier_inspection_sends_back_are_no_passes_taken_back` |
| (b) a pass, then the two-person check is switched on | `test_a_pass_that_waits_since_the_check_was_switched_on_is_taken_back` |
| (c) both kinds | `test_both_kinds_in_one_inspection_are_two_sentences_with_two_numbers` |
| a pass that only waited | `test_a_pass_that_has_only_waited_for_its_second_person_was_never_taken_back` |
| when the check was off | `test_when_the_two_person_check_was_off` (8 cases) |

In case (c) the two waiting rejects of the earlier inspection are repeated as 불합격 in the later one, so that inspection has one photo sent back and not three. This is how the product already repeats a reject; no rule was changed.

One meaning of the table did not change: 당시 판정 can still say 합격 for a photo that the model called good while an earlier hold stopped it. Such a photo is not in the number of the first sentence.

### S332 and S321. A figure of the training time says so (`c73c98fc4`)

**Paper.** `report_tables.py:416` asks `since_training` what changed. This replaces the function `data_change`, and the row 데이터 변경 keeps its words. `of_training_time` then marks the first page: each figure tile, the chart of the stored evaluation and the line 저장 평가. It adds one line about the change and one about the latest evaluation. `report_cover.py:960` and `report_sorting.py:242` call it. The tables behind stay frozen.

**Page.** `TrainingTimeNote.tsx` is called in one line in `StoredEvaluation` (`ProjectRoute.tsx:288`). It reads the same data through the same message functions as the lead's page.

| Case | Test |
| --- | --- |
| nothing changed; a label corrected and not evaluated again; evaluated again; corrected once more after that | `test_the_first_page_of_a_model_report_says_that_its_figures_are_of_the_training_time` |
| only photos added: the page does not say that the figures are wrong | `test_added_photos_alone_do_not_make_the_figures_wrong` |
| the words of the paper are those of the result page | `test_the_change_is_said_in_the_words_of_the_result_page` and the same list in `TrainingTimeNote.test.tsx` |
| the first tile already shows the later evaluation (`재평가`) | `test_a_figure_of_the_later_evaluation_is_not_called_one_of_the_training_time` |
| inspector, viewer and labeller on the page | `TrainingTimeNote.test.tsx` (15 tests) |

**What `stale` means.** It is not the same fact. `stale` is set when the stored evaluation of a model of an older or patch-based kind no longer matches the present data. It has no count, and it is not the comparison of labels. Its own foot note stays. When `stale` is set and no count is known, the figures are marked and the line about the latest evaluation appears, but no number of changed photos is given. Four assertions of `test_sorting_report_separates_prediction_quality_from_review_workload` now expect the mark for that reason.

`test_wrong_photo_keeps_its_photo_after_it_is_moved` in `test_api_v2.py` compares the workbook without its first sheet, because the first page now tells the change and the frozen tables do not.

### S337. Settlement and dispute are told completely (`c022972fe`)

`report_first_page.Disputes` rewrites the rows of 판정 변경 이력 from what the record of each action holds, and adds the column 사유 when a lead gave a reason. The first page counts disputed photos from that history. Tests: `test_a_settlement_and_a_dispute_are_told_with_their_verdicts_and_the_leads_reason` and `test_an_answer_of_the_second_check_list_shows_the_verdict_it_disagrees_with`.

**Why the walk's third disputed photo was not matched.** The line of second-check records reads only the answers given in the second-check list. In the walk, an inspector rejected the photo and the lead passed it directly on the review page. That is a dispute in the history, but it writes no answer of the list, so the old line could not see it. The first test above repeats this course: the photo is counted as disputed while the line of the list is absent. I repeated the course; I did not read the walk's own data.

The old line stays, with a label that says what it counts: 두 사람 확인 목록의 답. The information table behind keeps its label 두 사람 확인 이력.

### S340. The first page names the zone of its times (`e29824c26`)

`in_zone` adds the label that the tables behind use to 생성 시각 (model, inspection, evaluation sheet) and to 기간 (model, inspection). The zone itself did not change. Tests: `test_the_times_of_every_first_page_name_the_zone_the_tables_name`, `test_the_times_of_a_model_report_name_the_zone`, and one assertion in the evaluation sheet test of S341. `test_model_report_retained_summary_and_disk_refusal` expected the zone once in the file and now expects it three times.

### S338. Each number names what it counts (`119437f4a`)

Photos and inspection records are named apart in the tiles of the evaluation sheet, on the page and on paper. I went one step beyond the example of the task: 처음 재검, 판정한 사진 and 확인 대기 also count records, so they now say 건 and 검사 기록, as does the tile of the re-check time. The counts are the same; only the unit changed. The manual page `docs/manual/evaluation-sheet.md` says the same. Tests: `test_the_evaluation_sheet_counts_photos_and_inspection_records_apart` and `SheetFigures.test.tsx`.

### S342. One rounding rule (`9df0df14c`)

`half_up` in `report_evaluation.py` and `halfUp` in `messages.evaluation.ts` use the same arithmetic. The same 14 durations and 7 hour values stand in `test_a_duration_is_rounded_half_up` and in `SheetFigures.test.tsx`: 62.5 s is 1분 3초, 0.25 s is 0.3초, 59.95 s is 1분 0초 and 3599.5 s is 1시간 0분.

### S341 and S343 (`d2192f0d2`)

**Evaluation sheet.** `good_in_deleted_runs` counts the good photos whose records of the selection are all of deleted inspections. A photo that was also inspected in an inspection that still exists is not counted. A sheet made before this change has no such number and says nothing. Test: `test_the_evaluation_sheet_says_how_many_good_photos_are_of_a_deleted_inspection`.

**Ledger file.** The saved file is named like the other files, with project, chosen span and time (`web/src/domain/ledgerFile.ts`, used in `lineHooks.ts`). A file of search results says 결정 기록 검색. **The content does follow the span:** the page sends the start and the end that were applied, and the server filters by both. What is exported did not change. Tests: `ledgerFile.test.ts` and the ledger tests in `web/e2e/line.spec.ts` and `web/e2e/trends.spec.ts`.

## 2. Every Korean sentence, and when it appears

N, M and K stand for numbers.

| Sentence or label | Where and when |
| --- | --- |
| 판정한 뒤의 변경으로 합격 N장을 재검으로 표시했습니다. 당시 판정과 이유는 ‘사진별 판정’에 있습니다. | inspection report; N passes of this inspection are re-check now |
| 이견, 되돌린 판정, 앞선 검사의 판정 등으로 사람이 다시 확인해야 하는 사진이 N장 있습니다. 사진별 이유는 ‘사진별 판정’의 이유 열에 있습니다. | inspection report; N photos went back to a person without having been a pass here |
| 이 검사에서 두 사람의 의견이 달라 다시 확인해야 합니다. | reason column; an open dispute of this inspection |
| 앞선 검사에서 같은 사진이나 같은 이름의 사진에 사람이 확인할 판정이 남아 있어 다시 확인해야 합니다. | reason column; held at intake and the record names no other reason |
| 학습 당시 이름표 · (figure or chart) | model report; before each figure of the training time |
| (value) (학습 당시 이름표) | model report; the line 저장 평가 and, for sorting models, the lines about automatic sorting |
| 저장 평가는 학습 당시 이름표로 낸 값입니다. | model report; under the chart of the evidence for automatic pass |
| 학습 후 변경: 학습 후 사진 N장의 이름표나 파일이 바뀌었습니다. 이 보고서의 평가 수치는 학습 당시 이름표로 낸 값이며 현재 이름표의 수치가 아닙니다. 평가 사진 가운데 바뀌었거나 삭제된 사진은 M장입니다. | model report; M evaluated photos changed. The first sentence varies with the kind of change, in the words of the result page |
| … 재평가를 뺀 평가 수치는 학습 당시 이름표로 낸 값이며 … | the same, when the first tile already shows the later evaluation |
| … 로 낸 값입니다. 평가에 쓴 사진의 이름표와 파일은 바뀌지 않았습니다. | the same, when only other photos changed |
| … 로 낸 값이며 현재 이름표의 수치가 아닐 수 있습니다. | the same, when the evaluated photos are not known |
| 다시 평가한 결과: 이 모델을 현재 이름표로 다시 평가하지 않았습니다. | model report; something changed and there is no later evaluation |
| 다시 평가한 결과: 마지막 평가 (시각) · 시험 사진 N장 중 M장 사용 · 불량 사진 K장 중 놓친 불량 N장 · 과검출 N장 · 재검 N장 | model report; there is a later evaluation |
| 이 평가 뒤에 시험 사진 N장이 다시 바뀌었습니다. | added to the line above when photos changed after that evaluation |
| 채점하지 못한 사진이 있습니다. 원본과 모델을 확인한 뒤 다시 평가하십시오. / 평가할 사진이 남지 않았습니다. / 평가 결과를 확인할 수 없습니다. / 부분 평가 | in the same line; the later evaluation has no usable or only partial figures |
| 의견이 달랐던 사진: N장 · 이 가운데 담당자가 이견을 정리한 사진 M장 | inspection report; at least one disputed photo |
| 합격으로 정리한 이견: N장 (사진 번호 …) · 한 사람은 불합격으로 판정했습니다. | inspection report; a settlement ended as a pass although one person had rejected. The numbers appear for ten photos or fewer |
| 두 사람 확인 목록의 답 | inspection report; label of the existing line of second-check answers |
| 합격 의견 / 불합격 의견 / (판정)에 동의하지 않음 | 판정 변경 이력; the opinion against the first verdict |
| 불합격 · 합격 의견 | 판정 변경 이력, 이전 판정 of a settlement; the first verdict and the opinion against it |
| 합격 (불합격 의견이 남아 재검) | 판정 변경 이력; settled as good while the reject was not withdrawn |
| 서로 다른 사진 N장 중 · 검사 기록 M건 중 확인 대기 K건 | evaluation sheet, page and paper |
| 재검률 N% · 판정한 검사 기록 M건 중 | evaluation sheet, page and paper |
| 사람이 확인한 재검 기록 N건 중 M건의 측정값 | evaluation sheet, page and paper |
| 양품으로 확인 N장 가운데 M장은 삭제한 검사에만 기록이 있어 검사 화면에서 다시 열 수 없습니다. | evaluation sheet, page and paper; M is not 0 |
| 결정 기록 (기간), 결정 기록 검색 (기간) | file name; 기간 is `2026-12-01~2026-12-05`, `2026-12-01`, `2026-12-01부터`, `2026-12-05까지` or `전체 기간` |

The reason 사람이 내린 판정을 되돌렸습니다 … is an existing sentence of the product. It now also stands beside a pass of this inspection that was undone.

## 3. Access

The server gives no role anything new. `GET /projects/{id}` and `GET …/models/{id}/evaluations` were already readable by every role of a project, and the first one already carried the changed photos as a count and as lists of photo ids, without names or paths. The page for inspectors, viewers and labellers now shows the count. It shows no ids.

The preview and the stored evaluation sheet have one more number (`goodInDeletedRuns`) for everybody who could already read them.

## 4. What I looked at

I built a synthetic day on the development server, with generated pictures and two accounts, and read every first page as HTML and the model and inspection pages as XLSX. The captures were kept outside the repository and were deleted with my working copy on the server.

| Paper or page | What it reads |
| --- | --- |
| Model report, nothing changed | As before; only the two times carry (UTC). No word about the training time |
| Model report, one label corrected after training | 학습 당시 이름표 before the four figures and the first chart; 학습 후 사진 1장의 이름표나 파일이 바뀌었습니다 … 평가 사진 가운데 바뀌었거나 삭제된 사진은 1장입니다; 이 모델을 현재 이름표로 다시 평가하지 않았습니다 |
| The same model, evaluated again | The same mark and sentence; 마지막 평가 (time and zone) · 시험 사진 6장 중 6장 사용 · 불량 사진 4장 중 놓친 불량 0장 · 과검출 0장 · 재검 6장. The training-time figures count 3 defect photos, the later line 4 |
| First inspection: three passes given before the two-person check was switched on, one open dispute, one dispute settled as good, one reject that waits | 합격 3장을 재검으로 표시했습니다; 다시 확인해야 하는 사진이 1장; 의견이 달랐던 사진 2장 · 이견을 정리한 사진 1장; 합격으로 정리한 이견 1장 (사진 번호 5). The table shows 당시 판정 합격 and the state 두 사람 확인 대기 for the three, and the reason of the dispute for the one |
| The same pictures inspected again | No sentence about passes taken back; 다시 확인해야 하는 사진이 5장, and five rows with a reason. The sixth photo waits because the model held it, and has none |
| Evaluation sheet | 서로 다른 사진 9장 중 · 검사 기록 10건 중 확인 대기 5건; 판정한 검사 기록 10건 중; 양품으로 확인 3장 가운데 3장은 삭제한 검사에만 기록이 있어 … |
| Result page as an inspector, 1366x768 and 1920x1080, not evaluated again | 학습 당시 이름표 · 학습 후 사진 1장의 이름표나 파일이 바뀌었습니다, directly above the headline. Nothing runs over the width |
| The same after the later evaluation | One more line: 마지막으로 다시 평가한 결과 · (time) · 시험 사진 6장 중 6장 사용 · 놓친 불량 · 과검출 · 재검 |

The first pages of the XLSX files say the same sentences in the first sheet. The evaluation sheet was read as HTML only; its XLSX is covered by the test of S341.

I also measured the first page in print layout. One A4 page has room for 1,024 units. The tallest page was the first inspection with 966 (898 without the new lines); the model report evaluated again had 838 (720 without). Every page fits on one sheet.

Looking at the captures led to four corrections before the final code:

1. The three waiting passes showed the wrong reason 판정 근거가 달라져 …. The reason is now their state 두 사람 확인 대기.
2. Two labels were so long that they pushed the list together and made the page longer. They are shorter now.
3. The tile 처음 재검 called inspection records photos.
4. When the later evaluation misses defects, the first tile is already the figure of that evaluation, while the sentence called every figure one of the training time. The sentence now leaves that figure out.

## 5. What ran

Nothing was run on the Mac. The whole backend suite was not run. What ran is my own test file and the existing tests of the reports, the evaluation sheet and the verdict at every exit, 35 files together. "Server" is the development server, "hosted" is GitHub Actions.

| Lane | What | Result |
| --- | --- | --- |
| Server, on `e83dce1b8` | all 35 files | 1,137 passed, 1 failed, 33 expected failures |
| Server, final code | `test_papers_first_page_2026_12_24.py` | 29 passed |
| Server, final code | `test_api_v2_reports.py`, `test_api_v2_report_cover.py`, `test_crosscheck_resultcounts_2026_12_22.py` | 126 passed, 1 expected failure |
| Server, final code | `test_one_verdict_at_every_exit.py`, in two parts | 179 passed (36 and 143), 27 expected failures |
| Server, final code | `test_evaluation_sheets.py`, `test_evaluation_sheet_basis.py` | 109 passed |
| Hosted, final code | all 35 files | 1,138 passed, 0 failed, 33 expected failures (run 51461210987) |
| Server | whole vitest, 217 files | 2,163 passed |
| Server | `tsc --noEmit`, `npm run lint` | clean |
| Server | Playwright `line.spec.ts` and `trends.spec.ts` (`-g "결정 기록\|검색"`) | 6 passed |
| Server | `web/e2e-http/evaluation-sheet.spec.ts` | 7 passed, 1 failed; see below |
| Hosted, final code | `mvg web` | typecheck, lint, unit tests and build succeeded (run 51466295560) |

**The one backend failure is settled.** `backend/tests/test_one_verdict_at_every_exit.py::test_every_exit_says_the_same[waits for its second person]` failed on `e83dce1b8`. I had written a reason into the column 지금 합격으로 내보내지 않는 이유 for a pass that waits for its second person, and the product keeps that column for stops. I took my part back and left the test as it was. Only `report_first_page.py` and my test file changed after that run. The web files did not change after the vitest run.

**One browser test fails now and then, and I did not repair it.** It is `web/e2e-http/evaluation-sheet.spec.ts:195`, "부품 번호가 없는 불량 사진은 프로젝트에 한 장씩 찍는다고 확인한 동안만 센다", at line 261. Repeated alone it passed 2 of 3 times. With the wait that `ft-evalsheet-1` already has in this test, it passed 3 of 3 times. This points to the test going on before the page is ready, but six runs are not a proof, and I did not run it on the base without my changes. The repair comes with `ft-evalsheet-1`.

Two hosted runs give no result for the list, because a newer call of mine cancelled them: 51452321071, and 51453121614 (711 passed and 0 failed up to then). Run 51445633277 on the first version of point 1, 14 files, had 580 passed, 0 failed and 30 expected failures.

## 6. At the merge

The new sentences stand away from the figure 놓친 불량 정정 of the inspection report. That figure stays the first tile, with the same name and the same count. The new lines about disputes are the last lines of the summary list, and the two sentences about photos are the last notes under the charts.

Positions are lines of the base `23885b822` for this branch and lines of the common ancestor for the other branches. They show closeness, not exact overlap. `ft-evalsheet-1` has no common ancestor for four of the files; it was compared with the base directly.

| File (my hunks) | Branches that change it, nearest first |
| --- | --- |
| `report_tables.py` (16, 19, 374, 408, 429, 431, 777, 808, 860, 883, 923, 925, 927, 929) | `fx-evalinput-1` (429, 553), `fx-evalsplit-1` (155, 358, 429, 556), `ft-evalsheet-1` (16, 483, 496, 842, 868, 870), `rc-explain-1` (433, 560), `au-copy-1` (14, 479, 492, 786, 843, 869, 871), `rc-drift-1` (29, 108, 724), `ft-regionalign-1` (705, 894), `fx-secondlabel-1` (127), `rc-guard-1`, `fx-secondcheck-1`, `fx-undokeys-1` and `fx-lowwindow-1` (566 to 588) |
| `report_cover.py` (12, 956, 973, 976, 1006, 1082) | `ft-evalsheet-1` and `au-copy-1` (11, 1018, 1024, 1058, 1066 and earlier lines), `lk-series-1` (11, 36), `fx-evalinput-1` (22, 37, 824, 911, 940), `fx-evalsplit-1` (29, 481 to 514, 891, 911), `rc-drift-1` (35, 495 to 500, 897, 915), `ft-regionalign-1` (577, 591) |
| `report_sorting.py` (4, 240) | `ft-evalsheet-1` and `au-copy-1` (60 to 102) |
| `report_evaluation.py` (7, 47, 51, 59, 203, 235, 238, 254, 258, 274) | `ft-evalsheet-1` (6, 30, 67, 279, 281, 285) |
| `evaluation_sheets.py` (166, 626, 639) | `ft-evalsheet-1` (165 and 32 others) |
| `messages.evaluation.ts` (35, 38, 40, 209, 240, 244, 247, 250, 324) | `ft-evalsheet-1` (60, 91, 114, 119, 168) |
| `ProjectRoute.tsx` (2, 286) | `fx-secondlabel-1`, `ft-labelask-1`, `fx-classboard-1` and `fx-labelio-1` (10, 87 to 94), `fx-evalinput-1` (72, 80, 313 and later), `fx-secondcheck-1`, `fx-undokeys-1` and `fx-lowwindow-1` (59, 684 to 711) |
| `SheetFigures.tsx` (7, 108, 112, 218), `SheetFigures.test.tsx` (9, 123, 415) | `ft-evalsheet-1` changes only the test (70, 234) |
| `web/src/api/generated.ts` (4610), `src/renderer/services/generated/apiTypes.ts` (4341) | many; one line each. Generate both again after the join |
| `docs/manual/evaluation-sheet.md` (29, 30) | `ft-evalsheet-1` (28 and others) |
| `test_api_v2.py` (764, 765) | `ft-labelask-1`, `fx-classboard-1`, `fx-labelio-1` and `fx-secondlabel-1` (724), `ds-simple-1` (824) |
| `test_api_v2_reports.py` (372, 374, 377, 478) | `rc-explain-1` (354), `fx-evalinput-1` and `fx-evalsplit-1` (352), `ft-evalsheet-1` (321), `au-copy-1` (319) |
| `line.spec.ts` (226, 229) | `fx-deploy-1` (278), `au-copy-1`, `fx-startfolders-1` |
| `trends.spec.ts` (363, 392, 397, 412), `lineHooks.ts`, `web/e2e-http/evaluation-sheet.spec.ts` (84) | none close |

Three places need care:

1. **`report_tables.py`, line 429.** `rc-explain-1`, `fx-evalinput-1` and `fx-evalsplit-1` add an early `return _unproven_model(...)` there. My two lines that set `since` and `cover_facts["result"]` must stand before that return. Otherwise the first page of such a model does not tell the change.
2. **`report_tables.py`, line 16.** My change adds `report_first_page` to an import that `ft-evalsheet-1` writes in another form. `reason_message` is no longer imported there, because its only use moved.
3. **`report_cover.inspection_cover`** takes `returned=` in the place of `stopped=`. A branch that still passes `stopped=` fails at once with a `TypeError`.

## 7. Left for later

- **S341, the page 결정 기록.** The sentence 삭제한 검사의 결정 기록도 포함합니다 with its number belongs into `DecisionsPanel.tsx`, which seven waiting branches change. The answer of the ledger page also has no such number yet, and `decision_records.py` was not to be changed.
- **The example report.** `report_sample.py` and `sampleReport.ts` show fixed times without a zone. `fx-evalsplit-1`, `ft-evalsheet-1` and `au-copy-1` change them.
- **Other kinds of model on the result page.** For patch-based, segmentation and anomaly models `StoredEvaluation` returns earlier, outside the lines I was allowed to change. Readers get no note there. The lead's pages of these kinds have none either.
- **The row 되돌림 of 판정 변경 이력** still reads — → — when an opinion was taken back. The task named settlements and different opinions only.
- **한 교대 동안 가장 많은 처음 재검** and the limit of a shift still say 장, as the setting they are compared with does.
