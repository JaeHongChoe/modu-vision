# Joining the label confirmation branch with the verdict branch (2026-12-23)

Merge commit `3fcfa6a17` joins `99eb857f0` (this branch) with `112d56bf6` (the joined verdict branch). The feature itself is described in `ft-labelask-1-2026-12-22.md`.

## 1. Conflicts

One file had text conflicts, in three places.

| Place in `backend/api/v2/review_queue.py` | Kept | Rule |
| --- | --- | --- |
| imports | both | - |
| the models `LabelCorrection` (here) and `Disagreement` (joined) | both | - |
| `entries.second`, who may be asked for a second check | the joined signature and its present setting (`review_claims.percent`, off or every pass), with this branch's `review_claims.may_confirm` as the test of the second person | C3 for the setting; the stricter side for the person |

Generated files were taken from the joined side and made again: `web/src/api/generated.ts`, `src/renderer/services/generated/apiTypes.ts`, `docs/rebuild/assistant-coverage.md`. The coverage table was behind the code on both sides, so it also gains rows of other features (290 operations, 179 tools).

## 2. Changes the rules asked for

- `review_claims.may_confirm` now reads two people exactly as the settlement does (`verdicts.two_people`): two names, neither blank, different after trimming. Before, `" admin "` counted as somebody other than `admin`, so one account written in two ways could have confirmed its own request.
- `labelRenames` belongs to the part `labels` of the approval comparison. A refusal after a rename names the labels; before, it also named `그 밖의 프로젝트 설정`, a setting nobody had changed.
- The browser tests save the good label with the settings revision they have just read (`saveGoodLabel` in `web/e2e-team/two-people.ts`, and the same in the single-user test).

**Exits (C5, one current verdict).** This feature shows, files and sends labels, never the verdict of an inspected photo, and it does not ask `pass_stops`. It needs no row in the exits table, no entry in `CONDITIONS` or `NOT_ASKED`, and no alert kind. `test_every_way_out_has_a_row` passes.

**C1, C2, C4.** The feature carries no pass and undoes no verdict. The confirming person sees the request, its reason and who asked, and nothing here says otherwise.

## 3. Lines addressed to this branch

| Line | State |
| --- | --- |
| `labelRenames` missing from the names of the approval comparison | done, with a test |
| `web/e2e-team/label-confirmation.spec.ts:44` changes the good label without the revision it read | done |
| the shared helper `save_good_label` in `test_crosscheck_labelask_2026_12_22.py` | left for the merge turn: the helper arrives with ds-simple-1. A helper of the same name in this file already sends the revision |
| the anomaly engine fixture in `test_missed_evidence.py` and `test_label_requests.py` | left for the merge turn: the author of ds-simple-1 applies it |

## 4. Tests

No expectation of an existing test was loosened in this round. `test_acceptance_object_ids.py::test_identifiers_of_one_project_are_missing_identifiers_in_another` failed because it had no object for this branch's `request_id`. That gap was in the branch before the merge; the file had not been run. Project A now holds a label request, so the detail, the withdrawal and a request that names another project's photo are checked like every other identifier. No strict mark was removed, relabelled or left: the test files of this branch have none.

New in `test_label_requests.py`: `test_only_two_different_named_people_make_a_confirmation` (seven cases) and `test_a_renamed_label_is_named_as_a_label_when_an_approval_no_longer_fits`.

## 5. Runs

Head of the product code: `3fcfa6a17`. `225d06599` only formats one browser test, and `21e32d028` changes only one backend test.

| Lane and run | Commit | What | Result |
| --- | --- | --- | --- |
| hosted backend 51229533438 | `225d06599` | 91 files: this branch's own, the exits table, and every file that reads the review queue, the claims, the approval comparison or the photo catalogue, with the changed test files of the joined branch | 3,494 passed, 4 failed (from the joined head, below), 31 expected failures, 24 skipped |
| hosted backend 51236167277 | `225d06599` | 23 further files that name these modules or the review routes | 318 passed, 1 failed (this branch's own, corrected in `21e32d028`), 2 skipped |
| hosted backend 51238190573 | `21e32d028` | the corrected file and 12 files that list every route or assistant tool | 216 passed, 1 skipped |
| development server | `3fcfa6a17` | the two security test files that are kept out of the public snapshot | 6 passed, 1 expected failure |
| hosted web 51213659805 | `225d06599` | types, lint, unit tests, build | success |
| hosted single-user browser 51237465182 | `225d06599` | `web/e2e-http/label-confirmation.spec.ts` | 1 passed |
| hosted team browser 51186538866 | `3fcfa6a17` | five specs: `label-confirmation`, `label-correction`, `second-check`, `waiting-pass`, `review-claude-guard` | 6 passed, 2 failed (from the joined head, below) |

**From the joined head** (on the coordinator's list of known failures):

- `backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_raise_during_read`
- `backend/tests/test_inspection_carry.py::test_worker_carry_block_and_resolution`
- `backend/tests/test_inspection_carry.py::test_running_inspection_uses_new_target_on_next_photo`
- `backend/tests/test_inspection_carry.py::test_review_can_confirm_or_overturn_an_automatic_detection_reject`
- `web/e2e-team/waiting-pass.spec.ts`, "두 사람 확인을 기다리는 합격은 검사 표에서 재검이고, 두 번째 사람이 동의하면 합격이다". It fails at the same line on `112d56bf6` itself (run 51216485383).
- `web/e2e-team/review-claude-guard.spec.ts`, "가려진 불합격을 검사자가 화면에서 합격으로 덮어쓰지 못한다". Three short trainings gave no photo judged as a reject. It passed once on `112d56bf6` (run 51216485383), so that run does not show the same failure there. It was not run a second time here.

**Not used as evidence.** Run 51189283490 reached the two-hour limit of its machine at 92 %, and run 51217633040 ended when its machine was shut down. Neither gave a result.

**Not run after the merge.** The other single-user browser tests (`web/e2e-http`), the browser tests with fake data (`web/e2e`), and the lane for tests that train with the CPU engine (`mvg engine`). Before the merge the chosen files of these lanes passed on this branch (section 7 of the design note).


# Second merge: the joined branch at `3b8020416`

Merge commit `b71a6aa4c` joins `dccec56d2` (this branch) with `3b8020416`. It holds only the merge. This branch's own changes follow in separate commits, so that the difference can be read apart. The joined branch is still being repaired after `3b8020416`; that difference is not part of this report.

## 6. Conflicts

| File | Hunks | This branch | The joined branch | Kept | Rule |
| --- | --- | --- | --- | --- | --- |
| `backend/api/v2/review_queue.py` | 1, the import lines | `label_requests` in the long import | `live_copies` beside `second_check_raise` | both names | both are used; no behaviour is decided here |
| `docs/rebuild/api-v2.md` | 1 | the bullets of the label requests, after the old text of `PUT /review/settings` | a longer text of `PUT /review/settings` | the joined text, then this branch's bullets | the joined text describes the present setting |
| `web/src/api/generated.ts` | generated | - | - | the joined side, then made again from the merged code | generated files are never merged by hand |

The rest of `review_queue.py` merged without a conflict and was read against the joined side: the kind `correction`, its model, the call in `entries.pending`, the branch in `_act`, and `review_claims.may_confirm` in `entries.second` are the only differences. They stand inside the joined blocks, which are unchanged.

## 7. What changed after the merge

**One record that cannot be interpreted is held and named (`735d52c30`).** Before, one odd row stopped more than itself. The missed-defect record is read inside every commit that writes a job, at the start, and by evaluations, training, exports and label saves; label requests are read by every commit and by the review queue.

| What cannot be read | What happens to it | What goes on |
| --- | --- | --- |
| a row, or a whole part, of a stored result | the model is named in the log and counted in `recordedMisses.unreadModels`; the result page says that more misses may exist | every other row counts; the commit is stored |
| the marks of a recorded miss | the miss stays. If the photo's own label no longer shows a defect, it counts as a miss without being scored, and no training learns from it | the other records |
| the facts beside a recorded miss (which class was good) | only the recorded class itself still counts as the defect | the other records |
| the agreement of two people | it ends nothing: the miss stays open | the other records |
| an open label request | listed under `unreadable`, nobody can confirm it, it changes no label. If it may have been a correction of marks, the photo counts as not labelled yet, unless the copy made with the request says what the marks were | every other request and photo. A new request on the same photo, confirmed by a second person, ends the hold |
| a finished label request | listed under `unreadable` in its place. `total` counts it, so no page is cut short | the rest of the page |
| the previous evaluation of a model | the new one says `labelChanges: null` (shown as not recorded) | the new evaluation |

**A text that is not UTF-8 (`1bb110cf2`).** SQLite refuses a whole reading for one such text, so one damaged byte still stopped everything above. The rows of the tables of this branch, and the jobs at a start, are now read as bytes and decoded one by one (`missed_evidence.rows_of`). If the hash of a recorded picture is damaged, nobody can tell which original belongs to it, and `model_manifests.collect` removes no original picture in that project. That holds until the row is restored.

**The step at a start.** `designation.migrate_all` runs one step of this branch for every project (`missed_evidence.refresh_at_start`). It now stands after the pass policy steps and has its own guard. If it raises, the log names the project folder, the pass policy of that project and every other project are handled as ever, and the next reading of the record reads the results. A test starts the application for real with two projects and lets the step raise in one of them.

**The result of a model that only sorted (`51e8af135`).** The result page of a model trained without a good class answered 500 once a good label was chosen, if the model had wrong photos. The fault was in this branch before both merges (`mistake_kinds` got the project settings without the class names). The single-user browser test `journey.spec.ts`, which had no run after the first merge, found it. It is corrected, with a backend test that fails without the correction.

**In `review_queue.py`** the open requests are now read once for all photos (`label_requests.by_photo`) instead of once for every photo. The answer is the same.

**A request that stays stuck.** If the original label of an open correction of marks is unreadable, that one request can be neither withdrawn, kept nor confirmed (409 `label_request_damaged`), and its photo counts as not labelled. It needs the backup. This was so before; new is that nothing else stops.

## 8. Lines addressed to this branch, and the rules for every branch

| Line or rule | State |
| --- | --- |
| 46: the revision in `label-confirmation.spec.ts`, `labelRenames` | done in the first round (section 3) |
| 310: the shared helper `save_good_label` | left for the merge turn: it arrives with ds-simple-1 |
| 311: the anomaly engine fixture in two test files | left for the merge turn: the author of ds-simple-1 applies it |
| 312, 339, 810, 814, 840, 843, 947, 1026, 1057 | information; nothing to do here |
| 816: `web/e2e` label-confirmation and review-steady, `web/e2e-http` journey and result-correction, the hosted engine lane | done (section 10) |
| 854: `missed_evidence.scan` inside the creation transaction; 1027: `_start_training` with fx-evalsplit-1 | the builder's |
| each step at a start is guarded for each project and names it | done (section 7) |
| one record that raises is held and named | done (section 7) |
| a page never drops an entry after it was cut | followed: unreadable requests are placed before the cut and count in `total` |
| a test of a decision sends what the screen sends | not applicable: no test file of this branch sends `override` |
| keys of `evidence.details` | not applicable: this branch reads no stored evidence of an inspected photo |
| a reader that shows a photo's verdict asks `pass_stops` | not applicable: this branch shows labels, never the verdict of an inspected photo |
| 다시 평가 as a remedy after an upgrade | no text of this branch advises it. The sentences that name it: in `labelling-guide.md`, "이때 모델 기록에 장수가 나오므로 `현재 이름표로 다시 평가`나 모델 비교로 함께 채점하십시오" and "확정한 뒤 `현재 이름표로 다시 평가`를 누르면 새 결과가 `다시 평가한 기록`에 추가됩니다"; on the model record, "모델 비교와 다시 평가에는 불량으로 들어갑니다". All three speak of labels, not of stored figures after an upgrade |

## 9. Tests

- **Expectation changed:** one. `LabelRequest.test.tsx` expects `원본이나 기록을 읽을 수 없어 놓친 불량으로 계산` instead of `원본이 없어 놓친 불량으로 계산`, because the count now also holds photos whose recorded marks cannot be read.
- **Test data completed, assertions unchanged:** the stand-in answers in `LabelRequest.test.tsx` and `crosscheckLabelAsk.test.tsx` send the new list `unreadable`.
- **Strict marks:** the test files of this branch have none, so none was removed, relabelled or left.
- **New:** in `test_missed_evidence.py`, unreadable result rows, marks, facts and agreements, one damaged byte in each text column of the record, the start with two projects, and the result of a model that only sorted; in `test_label_requests.py`, unreadable open and finished requests, corrections of marks, and an unreadable previous evaluation; two cases in `LabelRequest.test.tsx`.

## 10. Runs

`1bb110cf2` is the last commit that changes product code or tests. The commits after it change only this report. The web code did not change after `c0bc5d6b7`.

| Lane and run | Commit | What | Result |
| --- | --- | --- | --- |
| hosted backend 51354662353 | `1bb110cf2` | 54 files: this branch's own, `test_one_verdict_at_every_exit.py`, the joined branch's changed files that read the review queue or this branch's code, and the files that list every route or tool | 3,271 passed, 0 failed, 36 expected failures, 15 skipped |
| hosted engine 51368879866 | `1bb110cf2` | the real training in `test_missed_evidence.py` | 1 passed |
| hosted team browser 51369916963 | `1bb110cf2` | `label-confirmation`, `label-correction` | 3 passed |
| hosted single-user browser 51371140628 | `1bb110cf2` | `journey`, `result-correction`, `label-confirmation` | 20 passed, 1 failed (the anomaly case, below) |
| hosted backend 51344642358 | `44603e218` | 52 files that read a model's results | 1,316 passed, 1 failed (`TestInstall`, below), 32 expected failures, 52 skipped |
| hosted single-user browser 51340022641 | `51e8af135` | the three files above and `review-state` | 25 passed, 1 failed (the anomaly case) |
| hosted web 51329234843 | `c0bc5d6b7` | types, lint, unit tests, build | success |
| hosted browser with fake data 51329935150 | `c0bc5d6b7` | `label-confirmation`, `review-steady` | 19 passed |
| hosted team browser 51334784956 | `c0bc5d6b7` | `label-confirmation`, `label-correction`, `second-check`, `waiting-pass`, `review-claude-guard` | 8 passed |
| server, `own2-*.txt` | the content of `1bb110cf2` | the three test files of this branch, without the real training | 49, 53 and 42 passed |
| server, `security-1.txt` | `6dcb619a5` | the two security files kept out of the public snapshot | 6 passed, 1 expected failure |
| server, `journey-anomaly-1.txt` | `44603e218` | the anomaly case of `journey.spec.ts` | 1 passed |

The server files are in the result folder of this branch there.

**Failures, all named:**

- `web/e2e-http/journey.spec.ts`, "이상 영역 찾기: 양품 학습, 시험, 기준 미리 보기와 기록된 자동 합격 예외 허용": on the list of known failures (no anomaly engine on a hosted machine). It passes on the server.
- `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`: on the same list. It was not run on the server here.
- `web/e2e-http/journey.spec.ts`, "종류 분류: 이름표 셋으로 학습하고, 판정은 예측한 이름표만 보여 준다": this branch's own fault. It failed in run 51330541632 and three times on the server (`journey-kinds-1.txt`, `journey-kinds-2.txt`), and passes since `51e8af135` (`journey-kinds-3.txt` and the two hosted runs).
- Five unit tests in run 51311106909 lacked the new list in their stand-in answers. They pass since `6dcb619a5`.

`waiting-pass` and `review-state`, expected to pass after this merge, pass. The task names `waiting-pass` under `web/e2e-http`; it exists only in `web/e2e-team`.

**Pages looked at**, at 1366 x 768 and 1920 x 1080, on a real server after a real training. The unreadable entries were added to the server's answers for the picture.

- `이름표 품질` > `확인 요청`, with one open request and two unreadable ones: the sentence stands between the totals and the table, with the photo names below it in small type. The totals count only the readable requests.
- `결과 확인` > `다시 평가한 기록`, with all three reasons: each stands on its own line in the column `쓴 시험 사진`. At 1366 the last one wraps once. Nothing is cut off or overlaps.

**Not run:** the whole backend suite, the other browser files, and `apply`, `viewer`, `line-review` and `line` of `web/e2e-http`, which are also expected to pass after the merge but show nothing of this branch. No test was run again without its correction except the one for the result page (`own-kinds-without-fix.txt`: it fails).

## 11. Left

- The two items of the merge turn (section 8), and the difference of the joined branch after `3b8020416`.
- A correction of marks whose original label is unreadable needs the backup (section 7).
