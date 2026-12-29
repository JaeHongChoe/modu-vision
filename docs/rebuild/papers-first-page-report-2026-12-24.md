# Report: the first page of a signed paper says only what is true and names what its figures are of (branch `fx-papers-1`, 2026-12-24)

Base: `ft-resultcounts-1` at `23885b822`. One commit per point, in the order of the task. The rows are S333, S332, S321, S337, S340, S338, S342, S341 and S343. The repository has no `AGENTS.md`; the rules followed are those of the task and of `CONTRIBUTING.md`.

New logic is in `backend/api/v2/report_first_page.py`. The backend tests are in `backend/tests/test_papers_first_page_2026_12_24.py` (called "the test file" below).

**Second round.** The branch was examined at `807fbaa7c` and came back with six points. They are built in the commits after it, one per point. The table names them; the sections below describe the final state.

| Point | Commit | Test (in the test file, unless another file is named) |
| --- | --- | --- |
| P1 (a): photos whose result was withdrawn have a sentence and a number of their own | `56c249d6f` | `test_passes_whose_model_was_stopped_have_a_sentence_and_a_number_of_their_own` |
| P1 (b): a pass that a partial two-person check had not drawn counts as a pass that stood. Corrected by Q1 below | `2d596f049` | `test_a_pass_an_earlier_version_left_without_a_history_is_taken_back`; the other tests are replaced by those of Q1 and Q3 |
| P2: two opinions against each other are a disagreement in whatever order they came | `9123fdb79` | `test_a_good_and_a_defect_opinion_are_a_disagreement_in_whatever_order_they_came` (both orders) |
| P3: what was inspected outside the chosen period is counted in records | `6e923639a` | `test_what_was_inspected_outside_the_period_is_counted_in_records`, `SheetFigures.test.tsx` |
| P4: the evaluation sheet page and the line of the saved ledger file were looked at. The look found that the file was named `project_…` when the ledger page was opened directly; the name now comes from the project list as well | `cd8bb7837` | `web/e2e/line.spec.ts` (결정 기록: yyyy-mm-dd 기간 …), section 4 |
| P5: the first page says when nobody can tell whether something changed | `2db4ce15d` | `test_a_model_whose_training_kept_no_record_says_that_a_change_cannot_be_told`, `test_the_page_of_a_deleted_model_says_that_a_change_cannot_be_told` |
| P6: the values of the four tiles stay the same after a label change | `871f70147` | `test_the_first_page_of_a_model_report_says_that_its_figures_are_of_the_training_time` |
| Small: 한 사람 이상이 불합격으로 판정했습니다 | `ec8ab0030` | `test_a_settlement_and_a_dispute_are_told_with_their_verdicts_and_the_leads_reason` |

**Third round.** The branch was examined again at `1e330f501` and came back with three points.

| Point | Commit | Test |
| --- | --- | --- |
| Q1: every pass of the released version stood until the next row, whatever its second check was set to. This corrects P1 (b) | `0a364182e` | `test_every_pass_of_the_released_version_stood_and_is_taken_back` (1, 30, 99 and 100 %), `test_a_pass_of_the_released_version_stood_until_the_next_row` (no action, frozen, `unverified`), `test_a_pass_the_released_version_took_over_from_another_inspection_is_not_counted` |
| Q2: one person who undid and decided again disagreed with nobody | `e63aac05d` | `test_who_undid_and_decided_again_in_the_released_version_disagreed_with_nobody` (seven histories, each before and after this version has kept the rows) |
| Q3 (a): the passes of which nobody can say whether they stood have a line of their own and a mark in their rows | `e8a268190` | `test_a_pass_nobody_can_say_of_whether_it_stood_has_a_line_of_its_own` (cut record, time of the pass, time of the setting), `test_a_pass_nobody_can_say_of_is_not_counted_among_the_photos_sent_back`, `test_a_setting_that_cannot_be_known_is_neither_on_nor_off` |

## 1. Points, places and tests

### S333. The note about passes taken back counts passes only (`ad7fb686d`)

`report_first_page.TakenBack` reads each photo of the inspection once. A photo counts as a pass of this inspection in two cases:

- The inspection itself passed it, and no earlier inspection held it.
- A person passed it here and that pass stood: one person was enough at that time, a second person agreed, or a manager settled it as good.

Two kinds of photo are never counted as "taken back":

- a pass that has only ever waited for its second person,
- a decision taken over from another inspection.

**Passes of the released version.** In the release of 2026-12-17 the second check held no pass back, at any setting, 100 % too. Its report, its CSV and its pass folder took the verdict from the decision alone; the open second check stood in a column beside it. Under this version the same passes wait for a second person, so they are passes that were taken back.

- A row without an action of its own is from that version. The history shows it in three forms: no action, a row that was kept frozen (`LEGACY`), or an action marked `unverified`, which stands for a decision without a history. Such a pass stood until the next row, whatever the setting was.
- A decision taken over from another inspection stays excluded. The released version wrote it as the first decision and cleared the mark of its origin with the next action. The branch therefore also excludes a first decision that is older than the inspection itself, because nobody can decide in an inspection before it exists. One case remains: a decision that was made in the other inspection after this one had been created, and was then taken over and undone. It is counted as given here.
- A row with an action is from this version, or from a build of 2026-12-20 to 2026-12-23. It is read by the setting: 1 to 99 % counts as on for every pass. Those builds still drew a share of the passes, and a pass they had not drawn stood; it is not counted. They were never released.

**Passes of which nobody can say.** For a row with an action the setting at that time decides. It cannot be known when the pass is older than the first entry of a record that was cut at 10,000 entries, or when the time of the pass, of the next row or of a change of the setting cannot be read. These photos are in no other number. They have a line directly below the passes, and their rows say 합격 여부 확인 불가 in 당시 판정. The line appears only when the answer is really open: when the kept record is whole and the setting was the same all along, no time is needed to answer. A photo that also has another proof of a pass (a second person agreed) is counted as a pass.

**A result that was withdrawn** (a stopped model, a picture format that cannot be read) is none of these. Such photos have a sentence with their own number, broken down by the state their row shows in 처리 상태. The report counts exactly the rows with these states.

Photos that only went back to a person have their own sentence and their own number. The numbers count different photos and are never added. `report_tables.py:798` creates the reader, `:873` fills the columns 당시 판정 and 지금 합격으로 내보내지 않는 이유, and `report_cover.py:1085` writes the sentences. Every photo of the first sentence has 당시 판정 and a reason in its row. For a pass that waits for its second person the reason is the state 두 사람 확인 대기, as at every other exit of the product. For every other photo it is in the column 지금 합격으로 내보내지 않는 이유.

| Case of the task | Test |
| --- | --- |
| (a) three passes stand, three photos are re-check because of an earlier inspection | `test_photos_an_earlier_inspection_sends_back_are_no_passes_taken_back` |
| (b) a pass, then the two-person check is switched on | `test_a_pass_that_waits_since_the_check_was_switched_on_is_taken_back` |
| (c) both kinds | `test_both_kinds_in_one_inspection_are_two_sentences_with_two_numbers` |
| a pass that only waited | `test_a_pass_that_has_only_waited_for_its_second_person_was_never_taken_back` |
| when one person was enough | `test_when_one_person_was_enough` (8 cases), `test_a_setting_that_cannot_be_known_is_neither_on_nor_off` |

In case (c) the two waiting rejects of the earlier inspection are repeated as 불합격 in the later one, so that inspection has one photo sent back and not three. This is how the product already repeats a reject; no rule was changed.

One meaning of the table did not change: 당시 판정 can still say 합격 for a photo that the model called good while an earlier hold stopped it. Such a photo is not in the number of the first sentence.

### S332 and S321. A figure of the training time says so (`c73c98fc4`)

**Paper.** `report_tables.py:416` asks `since_training` what changed. This replaces the function `data_change`, and the row 데이터 변경 keeps its words. `of_training_time` then marks the first page: each figure tile, the chart of the stored evaluation and the line 저장 평가. It adds one line about the change and one about the latest evaluation. `report_cover.py:829` (deleted models), `:961` and `report_sorting.py:242` call it. The tables behind stay frozen.

**Page.** `TrainingTimeNote.tsx` is called in one line in `StoredEvaluation` (`ProjectRoute.tsx:288`). It reads the same data through the same message functions as the lead's page.

| Case | Test |
| --- | --- |
| nothing changed; a label corrected and not evaluated again; evaluated again; corrected once more after that | `test_the_first_page_of_a_model_report_says_that_its_figures_are_of_the_training_time` |
| only photos added: the page does not say that the figures are wrong | `test_added_photos_alone_do_not_make_the_figures_wrong` |
| the words of the paper are those of the result page | `test_the_change_is_said_in_the_words_of_the_result_page` and the same list in `TrainingTimeNote.test.tsx` |
| the first tile already shows the later evaluation (`재평가`) | `test_a_figure_of_the_later_evaluation_is_not_called_one_of_the_training_time` |
| inspector, viewer and labeller on the page | `TrainingTimeNote.test.tsx` (15 tests) |

**When nobody can tell.** The table says 데이터 변경 미측정 when the training kept no record of its photos, and for a deleted model. The figures get no mark then, because nothing is known to have changed. The first page now says in one line that a change cannot be told. For a deleted model the first page goes through `of_training_time` too, so its figures are marked when the stored evaluation is known to be out of date.

**What `stale` means.** It is not the same fact. `stale` is set when the stored evaluation of a model of an older or patch-based kind no longer matches the present data. It has no count, and it is not the comparison of labels. Its own foot note stays. When `stale` is set and no count is known, the figures are marked and the line about the latest evaluation appears, but no number of changed photos is given. Four assertions of `test_sorting_report_separates_prediction_quality_from_review_workload` now expect the mark for that reason.

`test_wrong_photo_keeps_its_photo_after_it_is_moved` in `test_api_v2.py` compares the workbook without its first sheet, because the first page now tells the change and the frozen tables do not. That the figures of the first page do not move with a label change is held by my own test: it compares the value and the denominator of the four tiles before and after.

### S337. Settlement and dispute are told completely (`c022972fe`)

`report_first_page.Disputes` rewrites the rows of 판정 변경 이력 from what the record of each action holds, and adds the column 사유 when a lead gave a reason. The first page counts disputed photos by the rule of `verdicts.unsettled`: a good and a defect opinion of two people stood against each other at some time, or a dispute was open. The order does not matter, so a pass that somebody rejects on the review page counts as well as a reject that somebody passes. A person who changes their own mind is no disagreement. This holds for the rows of the released version too: after an undo the product keeps the last such row frozen and reads it as an open dispute. For this line a frozen decision is what its row says, one person's opinion (`_plain`). `opinions.py` was not changed, so the review page still reads it as before. A photo stays counted when an opinion is taken back later, because the line says 달랐던. Tests: `test_a_settlement_and_a_dispute_are_told_with_their_verdicts_and_the_leads_reason` and `test_an_answer_of_the_second_check_list_shows_the_verdict_it_disagrees_with`.

**Why the walk's third disputed photo was not matched.** The line of second-check records reads only the answers given in the second-check list. In the walk, an inspector rejected the photo and the lead passed it directly on the review page. That is a dispute in the history, but it writes no answer of the list, so the old line could not see it. The first test above repeats this course: the photo is counted as disputed while the line of the list is absent. I repeated the course; I did not read the walk's own data.

The old line stays, with a label that says what it counts: 두 사람 확인 목록의 답. The information table behind keeps its label 두 사람 확인 이력.

### S340. The first page names the zone of its times (`e29824c26`)

`in_zone` adds the label that the tables behind use to 생성 시각 (model, inspection, evaluation sheet) and to 기간 (model, inspection). The zone itself did not change. Tests: `test_the_times_of_every_first_page_name_the_zone_the_tables_name`, `test_the_times_of_a_model_report_name_the_zone`, and one assertion in the evaluation sheet test of S341. `test_model_report_retained_summary_and_disk_refusal` expected the zone once in the file and now expects it three times.

### S338. Each number names what it counts (`119437f4a`)

Photos and inspection records are named apart in the tiles of the evaluation sheet, on the page and on paper. I went one step beyond the example of the task: 처음 재검, 판정한 사진 and 확인 대기 also count records, so they now say 건 and 검사 기록, as does the tile of the re-check time. The counts are the same; only the unit changed. What was inspected outside the chosen period is also a count of records and says so in one wording on the first page, in the table 평가 결과 and on the page. The manual page `docs/manual/evaluation-sheet.md` says the same. Tests: `test_the_evaluation_sheet_counts_photos_and_inspection_records_apart` and `SheetFigures.test.tsx`.

### S342. One rounding rule (`9df0df14c`)

`half_up` in `report_evaluation.py` and `halfUp` in `messages.evaluation.ts` use the same arithmetic. The same 14 durations and 7 hour values stand in `test_a_duration_is_rounded_half_up` and in `SheetFigures.test.tsx`: 62.5 s is 1분 3초, 0.25 s is 0.3초, 59.95 s is 1분 0초 and 3599.5 s is 1시간 0분.

### S341 and S343 (`d2192f0d2`)

**Evaluation sheet.** `good_in_deleted_runs` counts the good photos whose records of the selection are all of deleted inspections. A photo that was also inspected in an inspection that still exists is not counted. A sheet made before this change has no such number and says nothing. Test: `test_the_evaluation_sheet_says_how_many_good_photos_are_of_a_deleted_inspection`.

**Ledger file.** The saved file is named like the other files, with project, chosen span and time (`web/src/domain/ledgerFile.ts`, used in `lineHooks.ts`). A file of search results says 결정 기록 검색. The project's name comes from the project list when no page of the project itself was opened before (`cd8bb7837`). **The content does follow the span:** the page sends the start and the end that were applied, and the server filters by both. What is exported did not change. Tests: `ledgerFile.test.ts` and the ledger tests in `web/e2e/line.spec.ts` and `web/e2e/trends.spec.ts`.

## 2. Every Korean sentence, and when it appears

N, M and K stand for numbers.

| Sentence or label | Where and when |
| --- | --- |
| 판정한 뒤의 변경으로 합격 N장을 재검으로 표시했습니다. 당시 판정과 이유는 ‘사진별 판정’에 있습니다. | inspection report; N passes of this inspection are re-check now |
| 판정 당시의 두 사람 확인 설정을 알 수 없어 당시 합격이었는지 확인할 수 없는 재검 사진이 N장 있습니다(당시 판정 ‘합격 여부 확인 불가’). 이 사진은 위의 합격 수에 넣지 않았습니다. | inspection report; N passes of which nobody can say whether they stood. The second sentence appears only when the sentence about passes stands above |
| 합격 여부 확인 불가 | 사진별 판정, 당시 판정; the same photos |
| 이견, 되돌린 판정, 앞선 검사의 판정 등 판정 기록의 사유로 사람이 다시 확인해야 하는 사진이 N장 있습니다. 사진별 이유는 ‘사진별 판정’의 이유 열에 있습니다. | inspection report; N photos went back to a person without having been a pass here |
| 판정 결과를 더 이상 쓰지 않아 원본을 다시 확인해야 하는 사진이 N장 있습니다(모델 사용 중지 · 원본 재검 필요 M장, 사진 형식 확인 필요 K장). 사진별 상태는 ‘사진별 판정’의 처리 상태 열에 있습니다. | inspection report; the result of N photos was withdrawn. Only the states that occur are named |
| 이 검사에서 두 사람의 의견이 달라 다시 확인해야 합니다. | reason column; an open dispute of this inspection |
| 앞선 검사에서 같은 사진이나 같은 이름의 사진에 사람이 확인할 판정이 남아 있어 다시 확인해야 합니다. | reason column; held at intake and the record names no other reason |
| 학습 당시 이름표 · (figure or chart) | model report; before each figure of the training time |
| (value) (학습 당시 이름표) | model report; the line 저장 평가 and, for sorting models, the lines about automatic sorting |
| 저장 평가는 학습 당시 이름표로 낸 값입니다. | model report; under the chart of the evidence for automatic pass |
| 학습 후 변경: 학습 후 사진 N장의 이름표나 파일이 바뀌었습니다. 이 보고서의 평가 수치는 학습 당시 이름표로 낸 값이며 현재 이름표의 수치가 아닙니다. 평가 사진 가운데 바뀌었거나 삭제된 사진은 M장입니다. | model report; M evaluated photos changed. The first sentence varies with the kind of change, in the words of the result page |
| … 재평가를 뺀 평가 수치는 학습 당시 이름표로 낸 값이며 … | the same, when the first tile already shows the later evaluation |
| … 로 낸 값입니다. 평가에 쓴 사진의 이름표와 파일은 바뀌지 않았습니다. | the same, when only other photos changed |
| … 로 낸 값이며 현재 이름표의 수치가 아닐 수 있습니다. | the same, when the evaluated photos are not known |
| 학습 후 변경: 학습 후 사진이나 이름표가 바뀌었는지 확인할 수 없습니다. 이 보고서의 평가 수치는 학습 당시 이름표로 낸 값이며 현재 이름표의 수치가 아닐 수 있습니다. | model report; the table says 데이터 변경 미측정 |
| 다시 평가한 결과: 이 모델을 현재 이름표로 다시 평가하지 않았습니다. | model report; something changed and there is no later evaluation |
| 다시 평가한 결과: 마지막 평가 (시각) · 시험 사진 N장 중 M장 사용 · 불량 사진 K장 중 놓친 불량 N장 · 과검출 N장 · 재검 N장 | model report; there is a later evaluation |
| 이 평가 뒤에 시험 사진 N장이 다시 바뀌었습니다. | added to the line above when photos changed after that evaluation |
| 채점하지 못한 사진이 있습니다. 원본과 모델을 확인한 뒤 다시 평가하십시오. / 평가할 사진이 남지 않았습니다. / 평가 결과를 확인할 수 없습니다. / 부분 평가 | in the same line; the later evaluation has no usable or only partial figures |
| 의견이 달랐던 사진: N장 · 이 가운데 담당자가 이견을 정리한 사진 M장 | inspection report; at least one disputed photo |
| 합격으로 정리한 이견: N장 (사진 번호 …) · 한 사람 이상이 불합격으로 판정했습니다. | inspection report; a settlement ended as a pass although one person or more had rejected. The numbers appear for ten photos or fewer |
| 두 사람 확인 목록의 답 | inspection report; label of the existing line of second-check answers |
| 합격 의견 / 불합격 의견 / (판정)에 동의하지 않음 | 판정 변경 이력; the opinion against the first verdict |
| 불합격 · 합격 의견 | 판정 변경 이력, 이전 판정 of a settlement; the first verdict and the opinion against it |
| 합격 (불합격 의견이 남아 재검) | 판정 변경 이력; settled as good while the reject was not withdrawn |
| 서로 다른 사진 N장 중 · 검사 기록 M건 중 확인 대기 K건 | evaluation sheet, page and paper |
| 고른 기간 밖에 같은 모델과 기준의 검사 기록 N건이 있습니다(사람 확인 전 M건). | evaluation sheet, page and paper; a period was chosen and there are records outside it. The table 평가 결과 says 검사 기록 N건 (사람 확인 전 M건) |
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
| Inspection of ten photos with all three sentences | 합격 3장을 재검으로 표시했습니다; 판정 기록의 사유로 사람이 다시 확인해야 하는 사진이 2장; 원본을 다시 확인해야 하는 사진이 3장 있습니다(모델 사용 중지 · 원본 재검 필요 2장, 사진 형식 확인 필요 1장); 의견이 달랐던 사진 3장, among them a pass that another person rejected |
| Third round: inspection report of 15 photos with all four lines, opened at 1366x768 and 1920x1080 | 합격 4장을 재검으로 표시했습니다; directly below it 당시 합격이었는지 확인할 수 없는 재검 사진이 5장 있습니다(당시 판정 ‘합격 여부 확인 불가’). 이 사진은 위의 합격 수에 넣지 않았습니다; then 2장 and 3장 of the two other lines. The four photos are the released version's, one of them undone and decided again; the line 의견이 달랐던 사진 counts 2장 and not that one. In the table exactly five rows say 합격 여부 확인 불가 in 당시 판정, on two lines of the cell. At both sizes the page is 1,118 wide, each of the four lines stands on one line and nothing scrolls sideways |
| Evaluation sheet page, 1366x768 and 1920x1080 | The four tiles stand in one row with equal width (224) and height (114). Each text needs two lines; nothing is cut. 사진 구분 says 양품으로 확인 72장 가운데 12장은 삭제한 검사에만 기록이 있어 검사 화면에서 다시 열 수 없습니다 on one line of the column 설명. With a period chosen, 평가 근거 begins with 고른 기간 밖에 같은 모델과 기준의 검사 기록 130건이 있습니다(사람 확인 전 0건). The page does not scroll sideways |
| 결정 기록 page after a download, both sizes | The line under the buttons (판정 기준 분류 …_결정 기록 2026-12-24_2026-12-24_0223.csv · 46건) and the message at the bottom right (… 파일을 내려받았습니다.) each stand on one line, with a project name of 17 characters. The page does not scroll sideways |
| First inspection: three passes given before the two-person check was switched on, one open dispute, one dispute settled as good, one reject that waits | 합격 3장을 재검으로 표시했습니다; 다시 확인해야 하는 사진이 1장; 의견이 달랐던 사진 2장 · 이견을 정리한 사진 1장; 합격으로 정리한 이견 1장 (사진 번호 5). The table shows 당시 판정 합격 and the state 두 사람 확인 대기 for the three, and the reason of the dispute for the one |
| The same pictures inspected again | No sentence about passes taken back; 다시 확인해야 하는 사진이 5장, and five rows with a reason. The sixth photo waits because the model held it, and has none |
| Evaluation sheet | 서로 다른 사진 9장 중 · 검사 기록 10건 중 확인 대기 5건; 판정한 검사 기록 10건 중; 양품으로 확인 3장 가운데 3장은 삭제한 검사에만 기록이 있어 … |
| Result page as an inspector, 1366x768 and 1920x1080, not evaluated again | 학습 당시 이름표 · 학습 후 사진 1장의 이름표나 파일이 바뀌었습니다, directly above the headline. Nothing runs over the width |
| The same after the later evaluation | One more line: 마지막으로 다시 평가한 결과 · (time) · 시험 사진 6장 중 6장 사용 · 놓친 불량 · 과검출 · 재검 |

The first pages of the XLSX files say the same sentences in the first sheet. The evaluation sheet was read as HTML only; its XLSX is covered by the test of S341.

I also measured the first page in print layout. One A4 page has room for 1,024 units. The tallest page was the first inspection with 966 (898 without the new lines); the model report evaluated again had 838 (720 without). Every page fits on one sheet.

The second round was measured in the same way: the inspection with all three sentences takes 960, the evaluation sheet with a chosen period 877 and the model report without a training record 776 of 1,024 units. In the third round the inspection with all four lines takes 990.

Looking at the captures led to six corrections before the final code:

1. The three waiting passes showed the wrong reason 판정 근거가 달라져 …. The reason is now their state 두 사람 확인 대기.
2. Two labels were so long that they pushed the list together and made the page longer. They are shorter now.
3. The tile 처음 재검 called inspection records photos.
4. When the later evaluation misses defects, the first tile is already the figure of that evaluation, while the sentence called every figure one of the training time. The sentence now leaves that figure out.
5. The saved ledger file was called `project_…` when the ledger page was opened directly (second round).
6. The new line was a little too long and broke inside its last word. It is shorter now (third round).

## 5. What ran

Nothing was run on the Mac. The whole backend suite was not run. What ran is my own test file and the existing tests of the reports, the evaluation sheet, the two-person check and the verdict at every exit, 34 files together. "Server" is the development server, "hosted" is GitHub Actions. Each row names the round or the code it is of.

| Lane | What | Result |
| --- | --- | --- |
| Hosted, final code | the 34 files | **No result yet.** Run 51509495948 on `7e53835ff` was still running when this was written |
| Hosted, `1e330f501` | the same 34 files, in one process | run 51499688650: 1,166 passed, 0 failed, 33 expected failures. An earlier run of that head (51489355918) broke off because the hosted machine lost its connection |
| Server, third round | `test_papers_first_page_2026_12_24.py` | 63 passed |
| Server, third round | `test_api_v2_reports.py`, `test_api_v2_report_cover.py` | 89 passed |
| Server, third round | the new tests without their repair | Q1 7 of 8 fail, Q2 8 of 14, Q3 5 of 5; see below |
| Hosted, second round | `mvg web` (type check, lint, unit tests, build) | run 51498206839 succeeded |
| Hosted, second round | `mvg http` (`evaluation-sheet.spec.ts`) | run 51498763333: 8 passed, 0 failed |
| Server, second round | `test_evaluation_sheets.py`, `test_evaluation_sheet_basis.py`, `test_crosscheck_resultcounts_2026_12_22.py` | 146 passed, 1 expected failure |
| Server, second round | the tests of that round against the code of `807fbaa7c` | 12 failed, at least one per point |
| Server, second round | Playwright `line.spec.ts` and `trends.spec.ts` (`-g "결정 기록\|검색"`) | 6 passed; the 결정 기록 test fails with the code before `cd8bb7837` (the name began with `project`) |
| Server, second round | vitest `src/screens/operation src/screens/help` (before `cd8bb7837`) and `src/api src/domain` (after it) | 244 and 1,179 passed; type check and lint without errors |
| Server, second round | `web/e2e-http/evaluation-sheet.spec.ts` | 7 passed, 1 failed; see below |

The third round changed no web file, so the web results of the second round hold.

**Each test fails without its repair.** For each point of the third round I ran its tests with the code of the commit before it. The tests that pass there as well are the cases both versions answer alike: a check at 1 %, where the old draw had taken none of the five photos, and the histories in which two people really disagreed. P6 of the second round has no repair in the code; for it I let one figure of the first page change with the label, and the test found it.

**The first round** ran on the code of `d2192f0d2`: hosted run 51461210987, 35 files, 1,138 passed, 0 failed, 33 expected failures; hosted web run 51466295560 succeeded; the whole vitest on the server, 217 files, 2,163 passed.

**One browser test fails now and then, and I did not repair it.** It is `web/e2e-http/evaluation-sheet.spec.ts:195`, "부품 번호가 없는 불량 사진은 프로젝트에 한 장씩 찍는다고 확인한 동안만 센다", at line 261. It failed once on the server in this round and passed in the hosted run. After the click the page still shows the stored sheet with the same words, so the test goes on too early. The wait of `ft-evalsheet-1` is a condition and comes before this branch.

## 6. At the merge

The new sentences stand away from the figure 놓친 불량 정정 of the inspection report. That figure stays the first tile, with the same name and the same count. The new lines about disputes are the last lines of the summary list, and the two sentences about photos are the last notes under the charts.

Positions are lines of the base `23885b822` for this branch and lines of the common ancestor for the other branches. They show closeness, not exact overlap. `ft-evalsheet-1` has no common ancestor for four of the files; it was compared with the base directly.

| File (my hunks) | Branches that change it, nearest first |
| --- | --- |
| `report_tables.py` (16, 19, 374, 408, 429, 431, 777, 808, 820, 860, 883, 923, 925, 927, 929) | `fx-evalinput-1` (429, 553), `fx-evalsplit-1` (155, 358, 429, 556), `ft-evalsheet-1` (16, 483, 496, 842, 868, 870), `rc-explain-1` (433, 560), `au-copy-1` (14, 479, 492, 786, 843, 869, 871), `rc-drift-1` (29, 108, 724), `ft-regionalign-1` (705, 894), `fx-secondlabel-1` (127), `rc-guard-1`, `fx-secondcheck-1`, `fx-undokeys-1` and `fx-lowwindow-1` (566 to 588) |
| `report_cover.py` (12, 825, 956, 973, 976, 1006, 1082) | `ft-evalsheet-1` and `au-copy-1` (11, 1018, 1024, 1058, 1066 and earlier lines), `lk-series-1` (11, 36), `fx-evalinput-1` (22, 37, 824, 911, 940; its 824 stands beside my 825 and git joins them without a conflict), `fx-evalsplit-1` (29, 481 to 514, 891, 911), `rc-drift-1` (35, 495 to 500, 897, 915), `ft-regionalign-1` (577, 591) |
| `report_sorting.py` (4, 240) | `ft-evalsheet-1` and `au-copy-1` (60 to 102) |
| `report_evaluation.py` (7, 47, 51, 59, 203, 235, 237, 254, 258, 262, 274) | `ft-evalsheet-1` (6, 30, 67, 279, 281, 285) |
| `evaluation_sheets.py` (166, 626, 639) | `ft-evalsheet-1` (165 and 32 others) |
| `messages.evaluation.ts` (35, 38, 40, 209, 240, 244, 247, 250, 272, 324) | `ft-evalsheet-1` (60, 91, 114, 119, 168) |
| `ProjectRoute.tsx` (2, 286) | `fx-secondlabel-1`, `ft-labelask-1`, `fx-classboard-1` and `fx-labelio-1` (10, 87 to 94), `fx-evalinput-1` (72, 80, 313 and later), `fx-secondcheck-1`, `fx-undokeys-1` and `fx-lowwindow-1` (59, 684 to 711) |
| `SheetFigures.tsx` (7, 108, 112, 218), `SheetFigures.test.tsx` (9, 123, 168, 415) | `ft-evalsheet-1` changes only the test (70, 234) |
| `web/src/api/generated.ts` (4610), `src/renderer/services/generated/apiTypes.ts` (4341) | many; one line each. Generate both again after the join |
| `docs/manual/evaluation-sheet.md` (29, 30) | `ft-evalsheet-1` (28 and others) |
| `test_api_v2.py` (764, 765) | `ft-labelask-1`, `fx-classboard-1`, `fx-labelio-1` and `fx-secondlabel-1` (724), `ds-simple-1` (824) |
| `test_api_v2_reports.py` (372, 374, 377, 478) | `rc-explain-1` (354), `fx-evalinput-1` and `fx-evalsplit-1` (352), `ft-evalsheet-1` (321), `au-copy-1` (319) |
| `line.spec.ts` (226, 229) | `fx-deploy-1` (278), `au-copy-1`, `fx-startfolders-1` |
| `trends.spec.ts` (363, 392, 397, 412), `lineHooks.ts` (1, 5, 134, 136), `web/e2e-http/evaluation-sheet.spec.ts` (84) | none close |

Six places need care:

1. **`report_tables.py`, line 429.** `rc-explain-1`, `fx-evalinput-1` and `fx-evalsplit-1` add an early `return _unproven_model(...)` there. My two lines that set `since` and `cover_facts["result"]` must stand before that return. Otherwise the first page of such a model does not tell the change.
2. **`report_tables.py`, line 16.** My change adds `report_first_page` to an import that `ft-evalsheet-1` writes in another form. `reason_message` is no longer imported there, because its only use moved.
3. **`report_cover.inspection_cover`** takes `returned=` in the place of `stopped=`. A branch that still passes `stopped=` fails at once with a `TypeError`.
4. **`fx-secondcheck-1`** moves an agreement that was taken back to another key. `TakenBack._agreed` must then also read `review_claims.undone_answers(state, key)`. Otherwise a pass that stood by two people and was taken back that way is in no sentence. It needs a test: agree, take the agreement back, report says 합격 1장.
5. **`ft-regionalign-1`** changes the same line of `report_tables.py` (a conflict). Both stay: `report_first_page.SECOND_ANSWERS` as the label, and its lines about 현재 검사 영역.
6. **`ft-evalsheet-1`** conflicts in `docs/manual/evaluation-sheet.md`. The lines of this branch with 건 and 검사 기록 win, and its sentence about `확인 대기` is added: 합격으로 확정했어도 지금 합격을 보류한 사진은 `확인 대기`에 들어갑니다. In `evaluation_sheets.py` `classify` keeps its own form there, and `good_in_deleted_runs` stays.

`check_was_off` is now `one_person_was_enough`, which answers None when nobody can say; no other branch uses it. `report_first_page.TakenBack` takes the time the inspection was created as well. `report_first_page.Disputes` takes the project state and the inspection id as well.

## 7. Left for later

- **S341, the page 결정 기록.** The sentence 삭제한 검사의 결정 기록도 포함합니다 with its number belongs into `DecisionsPanel.tsx`, which seven waiting branches change. The answer of the ledger page also has no such number yet, and `decision_records.py` was not to be changed.
- **The example report.** `report_sample.py` and `sampleReport.ts` show fixed times without a zone. `fx-evalsplit-1`, `ft-evalsheet-1` and `au-copy-1` change them.
- **Other kinds of model on the result page.** For patch-based, segmentation and anomaly models `StoredEvaluation` returns earlier, outside the lines I was allowed to change. Readers get no note there. The lead's pages of these kinds have none either.
- **The row 되돌림 of 판정 변경 이력** still reads — → — when an opinion was taken back. The task named settlements and different opinions only.
- **한 교대 동안 가장 많은 처음 재검** and the limit of a shift still say 장, as the setting they are compared with does. When the limit is exceeded, this figure stands on the first page (한 교대의 처음 재검이 최대 N장으로 한도 M장을 넘었습니다) beside the tile 처음 재검, which counts the same records in 건.
- **Models of text reading and image restoration.** Their first page returns before the change is asked (`report_tables.py`, `make_model`), so their figures carry no mark and no word after a change. Moving the call before the return is not enough. A later evaluation of a text model stores characters and strings, which the line 다시 평가한 결과 cannot read and would call 평가 결과를 확인할 수 없습니다. A restoration model has pairs of pictures and no labels, so 학습 당시 이름표 would be wrong, and it cannot be evaluated again at all. Both need sentences of their own.
- **Inspections that only sort by class** have no passes, so their first page has none of the three sentences. A stopped model is named there only in 처리 상태 of each row.
