# The second person for labels, and the request to change a label (2026-12-24)

Branch `JaeHongChoe/fx-secondlabel-1`, on top of `JaeHongChoe/ft-labelask-1` at 665c57706. First half (sections 1 to 5, at 8b383f74c): rows S283, S284, S286, S287, S288, S297 and S298. After the examiner's entry: section 6. Second half (sections 7 to 12): rows S193, S289, S295, S296, S299 and the expert's answer of S297. Nothing was merged or pushed to `main`.

Two people look at a label in two places. In the *second check* (`두 사람 확인`) the second person marks the photo without seeing the first person's label, and then agrees or rejects. In a *label change request* (`이름표 변경 확인`) one person asks for a label to be changed and a different person settles it. Before this branch both could end with a defect that nobody had looked at closely, or with a found defect that disappeared without a word.

## 1. What changed, point by point

**Point 1, the photo is shown as on the labelling page (S283).** `web/src/screens/access/SecondLabel.tsx:294` uses the photo stage of the other pages, with its percentage, zoom, brightness and overview. Heading, file name and instructions moved into the side column, so the photo has the width and height of the window. For the synthetic photo of 4,900 by 3,700 pixels the fitted scale is 13.78 % at 1366x768 (labelling page: 13.59 %) and 22.22 % at 1920x1080 (labelling page: 22.03 %). Above 2,048 pixels the page loads a preview first and then the photo at its own resolution, like the editors. The first person's marks stay hidden until mine are submitted. Test: the browser test `두 번째 확인` at both window sizes.

**Point 2, two presses on a reduced photo (S283).** `web/src/screens/access/SecondLabel.tsx:206` and `web/src/screens/access/useSeenAtFullSize.ts:14`. The first press stores nothing and shows the sentence with `100%로 보기`; the second press submits. After the photo was at 100 % or more, the ordinary question is asked. Choices of mine:

- "At 100 %" counts only when the photo at its own resolution is loaded. While it is still loading, an enlarged preview shows no more than the reduced one, and the page then says that the original resolution is not loaded yet.
- A second press within 0.7 seconds is ignored, and so is a held Enter key, so that a double click is not two decisions.

Test: the same browser test.

**Point 3, outlines never cover the place (S298).** `web/src/screens/access/LabelCanvas.tsx:293` for boxes and `web/src/components/OutsideOutline.tsx:12` for areas. The outline is 2 screen pixels wide at every scale and lies outside the mark: the first person's dashed amber line with a gap of 3 pixels, mine in blue with a gap of 7. Areas are filled only with `영역 채우기`, which is off when the page opens. O hides and shows the outlines. A mark that is only a few pixels on the screen gets a finer dash (boxes) or a whole line (areas), because a long dash leaves only fragments around it. If the first person's area cannot be loaded, the page says so and neither decision can be taken. Test: the browser test compares the pixels inside the mark with and without the outline. It found one real fault while I worked: the gap of a dashed area outline was broken, so the line touched the defect. That is repaired.

**Point 4, a rejected label is never lost (S284).** `backend/api/v2/label_quality.py:701`. A classification or anomaly photo that arrived with a confirmed label kept `reviewed` true after a rejection, so it counted as confirmed without a label and nobody was asked again. It now becomes false. A photo whose label was given in the product never had the field; there the field is removed, and the missing label speaks. An agreement with a photo without a label is refused (`label_missing`). Tests: `backend/tests/test_second_label_2026_12_24.py:63` (a photo from a server folder), `backend/tests/test_second_label_2026_12_24.py:116`, `backend/tests/test_second_label_2026_12_24.py:133`, and the browser test `종류 분류의 반려`, in which the first person's `오늘` lists the photo and the enlarged photo shows reason, comment and earlier label.

**Point 5, no highlighted button when the results differ (S287).** `web/src/screens/access/ReviewAssignment.tsx:617` and `web/src/screens/access/SecondLabel.tsx:520`. The sentence of the decision appears when the first person marked a defect that mine lack. `동의` is highlighted only when a result exists, reaches the threshold, and neither person has a mark that the other lacks; `반려…` never is. The warning of the opposite case stays. Test: `두 번째 확인`.

**Point 6, a defect only the second person found is kept or disowned (S288).** A new request, `POST /projects/{id}/review/label-check/agree` at `backend/api/v2/label_quality.py:603`, carries the answer `add` or `wrong`. The ordinary agreement is refused while such a defect is unanswered (`second_marks_unanswered`). `backend/api/v2/label_quality.py:648` adds the box or paints the area in the same transaction as the agreement. The added box carries the second person as its author; a mask stores no author for each area, so there the record of the check and `reviewedBy` name the person. The answer stays in the record of the check, and `이름표 품질` > `일치 점수` shows it; the file name there opens the photo (`web/src/screens/access/LabelQuality.tsx:267`). Choices of mine:

- An area is painted only on the background, so no pixel of the first person changes. If another kind already lies there, adding is refused (`marks_overlap`).
- A label with an added mark was seen whole by one person only. It therefore waits for one more person, and the question says so.
- Adding is refused while a request to correct the marks of the same photo is open.
- For photos with one label for the whole photo there is nothing to add; there the choice stays agree (with a comment) or reject.

Tests: `test_an_agreement_adds_my_box_with_me_as_its_author`, `test_an_agreement_says_that_my_mark_was_wrong`, `test_there_is_nothing_to_answer_when_the_label_has_all_my_marks`, `test_only_the_person_who_took_the_check_can_answer`, `test_an_agreement_paints_my_area_and_keeps_every_pixel_of_the_first_person`, `test_an_area_on_a_different_kind_is_not_painted_over_the_first_person`, `test_each_area_is_compared_by_itself`, `test_a_comparison_stored_before_this_rule_asks_the_same_question`, `test_marks_are_not_added_while_a_request_to_correct_them_is_open` in the backend file, and both answers in the browser test.

**Point 7, a request that deletes marks is settled on the marks, with a reason (S286).** `web/src/screens/access/removedMarks.tsx:97` opens the editor framed on the marks. Marks far apart are shown one at a time with `이전 표시` and `다음 표시`; some surroundings are always in the picture. The outline lies 4 screen pixels outside the mark and O hides it. `backend/api/v2/label_requests.py:736` refuses a confirmation that deletes marks without a reason of two characters (`correction_reason_required`), for `불량 없음` and for corrected marks that leave a place. On the page `변경 확정` is not highlighted in these cases (`web/src/screens/access/ReviewAssignment.tsx:320`). Tests: `backend/tests/test_second_label_2026_12_24.py:308`, `backend/tests/test_second_label_2026_12_24.py:330`, `test_areas_are_counted_as_deleted_only_when_nothing_of_them_is_left`, and the browser test `표시를 지우는 요청` for boxes and for areas.

*Keys while such a request is open.* The marks are locked until the decision, because a moved mark changes the photo and would void the request. In the browser and on the captures taken after the keys were pressed: C, a number key, the arrow keys, Delete, the space bar, a click and a drag change no mark, and Shift+N (`불량 없음`) stores nothing. In the box editor `불량 없음` is greyed out. In the area editor Shift+N shows the usual sentence that a photo with painted areas cannot be saved as without defects. The request stays open and the revision of the photo stays the same; the test reads both from the server.

**Point 8, `오늘` says what was recorded (S297).** `web/src/screens/access/ReviewAssignment.tsx:225` shows one line in the existing message at the bottom right for an agreement, a rejection and a settled request, for example `plate.png: 이름표 변경을 확정했습니다. 불량 표시 1개를 삭제했습니다.` `TodayQueue.tsx` did not have to change. Tests: all three browser tests read their line.

The sentences are in `web/src/messages.secondlabel.ts`. The drawing of outlines and frames is in `web/src/domain/markOutline.ts` with six unit tests.

## 2. What I looked at

I looked at full-size captures of the two-account browser test on the development server, at 1366x768 and 1920x1080: the second check of a box photo (opened, first press, both kinds of difference, question, `오늘`), the comparison of an area photo, a rejection in a classification project seen by both people, requests that delete a box and an area, and the table of `일치 점수`. The defect is 12 pixels wide on a photo of 4,900 by 3,700.

Can a person see a defect of about 10 pixels before deciding?

| Page | What I saw |
| --- | --- |
| Second check, opened | Hardly. The defect is a dot of 1 to 2 screen pixels at 14 % and about 3 at 22 %. This is why the first press does not submit. After `100%로 보기` it has its real size, but the person still has to move across the photo. |
| Comparison after submitting | Yes, because the outline leads to it. The picture opens fitted, at 11 % and 20 %, slightly smaller than before, since the bar with score and comment needs height. Zoomed in, the outline leaves the defect free. |
| Request that deletes marks | Yes. The defect opens about 60 to 160 screen pixels wide with its surroundings, and O shows the bare photo. |
| Rejected classification photo, enlarged | Reason, comment and earlier label are readable. The photo opens at 11 % and the defect is a dot until the person zooms. |

## 3. At the merge (first half; the second half adds section 8)

Existing files with changes, and the waiting branches that change the same file:

| File | Waiting branches | Note |
| --- | --- | --- |
| `backend/api/v2/label_quality.py` | ft-lineorig-1 | Base lines 353 to 357 are untouched; the trial merge has no conflict in this file |
| `backend/api/v2/label_requests.py`, `backend/tests/test_label_requests.py`, `LabelQuality.tsx`, `ReviewAssignment.tsx` | ft-labelask-1, my base; fx-classboard-1 only because it stands on the same base | Two existing tests now send a reason with a confirmation that deletes marks |
| `SecondLabel.tsx`, `LabelCanvas.tsx`, `web/src/api/labelQuality.ts`, `web/src/api/fake/labelQuality.ts`, `web/src/styles/labelQuality.css`, `web/e2e/label-quality.spec.ts` | nobody | |
| `web/src/screens/data/DetectionEditor.tsx`, `web/src/screens/data/MaskCanvas.tsx` | fx-labeledit-1 | See the next table |
| `web/src/api/generated.ts`, `src/renderer/services/generated/apiTypes.ts` | many | Make them again with both generators |

Trial merges of this branch with fx-labeledit-1 (0e1a88a21) and fx-stage-1 (a56c2d609) conflict only in the two generated files. With ft-lineorig-1 (246223e77) there is one more conflict, in `backend/api/v2/review_queue.py`, a file this branch does not change: it comes from the base.

Every hunk in the two editors. All act only while a claimed `불량 없음` request is open on this photo (`removed.on`); the logic is in `removedMarks.tsx`.

| Place | What it does |
| --- | --- |
| `web/src/screens/data/DetectionEditor.tsx:73`} | Imports the hook. |
| `web/src/screens/data/DetectionEditor.tsx:208` | Gives the hook the boxes in photo pixels. |
| `web/src/screens/data/DetectionEditor.tsx:236` | Locks the boxes until the decision. |
| `web/src/screens/data/DetectionEditor.tsx:733`} | Opens the stage on the marks and puts the steps between marks into its toolbar (`key`, `initialFrame`, `toolbarEnd`). |
| `web/src/screens/data/DetectionEditor.tsx:755` | Does not reuse or store the remembered view of the editor. |
| `web/src/screens/data/DetectionEditor.tsx:760` | Adds the class that draws the outlines outside the boxes and hides the handles. |
| `web/src/screens/data/MaskCanvas.tsx:16`} | Four imports. |
| `web/src/screens/data/MaskCanvas.tsx:168` | Renames the received `disabled`, so that the lock can be added to it. |
| `web/src/screens/data/MaskCanvas.tsx:223` | Traces the stored areas for the hook, locks painting and decides whether outlines replace the paint. |
| `web/src/screens/data/MaskCanvas.tsx:251` | Traces the mask when it is loaded. |
| `web/src/screens/data/MaskCanvas.tsx:275` and `web/src/screens/data/MaskCanvas.tsx:294` | Draw the canvas again when the stage is opened anew. |
| `web/src/screens/data/MaskCanvas.tsx:729`} | Opens the stage on the marks, as in the box editor. |
| `web/src/screens/data/MaskCanvas.tsx:740` | Does not reuse or store the remembered view. |
| `web/src/screens/data/MaskCanvas.tsx:748` | Names the outlines, not the paint, when O has hidden them. |
| `web/src/screens/data/MaskCanvas.tsx:785` | Shows no paint while the outlines are drawn. |
| `web/src/screens/data/MaskCanvas.tsx:793` | Draws the outlines. |

**Run again `web/e2e-team/second-label.spec.ts` after fx-labeledit-1 is in, and once more after fx-stage-1 is in.** The stage is rewritten there, so look at the first frame of a request that deletes marks again. One percentage in the browser test is read from the text of `.zs-zoom` (the photo there has a known size).

**One function answers "was the photo shown at 100 %?".** It is `web/src/screens/access/useSeenAtFullSize.ts:14`, with one caller in the first half (two now, see section 8), `web/src/screens/access/SecondLabel.tsx:165`. Today it reads the attribute `data-zoom`, asks that the original has arrived (the class `ready` on `.zs-detail`, or the loaded photo when there is no separate original), and gives back `scale`, `seen` and `showActual` (Shift+0). After fx-stage-1 is in, only its inside has to change to the values of the stage: `largestScaleBrowserPixels >= 1` and `originalNotSeen === null`. It does not ask how much of the photo was on the screen.

**Keys bound by these pages.** Second check, before submitting: 1 to 9 choose the kind of defect (and change the kind of the chosen mark), Delete and Backspace remove the chosen mark or the last corner, Enter closes an area, Escape drops an unfinished drawing and the choice. Comparison: O shows and hides the outlines. The only letter is O; N, L and G are not bound. The two editors bind no new key, and nothing was changed in the enlarged photo of the photo board.

**Manual.** `docs/manual/labelling-guide.md` is also changed by au-manual-b and fx-labelio-1, so I did not touch it. Section 4 needs: step 2, the scale buttons are now `맞춤` and `100%` (not 2배, 4배); step 3, on a reduced photo without a mark the first press only warns, and the second one submits; step 4, O hides the outlines and `영역 채우기` fills areas; step 5, a defect only I marked is answered with `이름표에 더하기` or `내 표시가 틀렸습니다`. In the section on label change requests, step 5: `변경 확정` that deletes marks needs a reason too, and the marks cannot be edited while a `불량 없음` request is being decided. The picture `label-check.png` has to be made again.

## 4. Left for later

- **Photos rejected before this branch.** A sorted photo rejected earlier still has no label and `reviewed` true. It can no longer be agreed with, but it is still offered as a second check and is not offered to its first person. The rule is in `review_claims.needs_label`, which other branches are changing. The repair: in `backend/api/v2/review_queue.py`, both places that ask `needs_label`, add `or (project["task"] in ("classification", "anomaly") and photo.get("label") is None)`, and the same in the claim rule of `review_claims.py`.
- The rule of two presses covers boxes and areas, as decided. A second check with one label for the whole photo (classification, anomaly) can still be submitted from the reduced photo.
- In the second check with one label for the whole photo, a second person without the right to export receives only the preview of a photo above 2,048 pixels. `100%` then enlarges the preview and shows no finer detail. The checks of boxes and areas are not affected: they load the photo at its own resolution for everybody.
- For a request to correct marks (`불량 표시 고치기`) the marks to be deleted are not known when the page opens, so the ordinary editor opens. The reason is asked for after the server has counted the deleted marks.
- The line on `오늘` disappears after about three seconds, like every message of the product.
- The demonstration without a server (the fake adapter) never asks the question of point 6, because its data comes from files of other branches.

## 5. What was run for the first half

Hosted machines, all on the final code 3eed47b97 (only this report was committed after it):

| Lane | Run | Result |
| --- | --- | --- |
| Web: typecheck, lint, unit tests, build | 51420793613 | success |
| Two accounts on a team server: `second-label`, `label-quality`, `label-correction`, `label-confirmation` | 51421311943 | 12 passed |
| Backend: the 15 test files that name the two changed modules, their routes, or the list of routes | 51422555676 | 1,550 passed, 0 failed, 0 skipped |
| Browser without a server: `label-quality`, `project-access`, `review-state`, `manual-capture`, `second-check`, `contracts` | 51418810667 | 47 passed, 24 skipped (`manual-capture` runs only when pictures are asked for) |
| Browser without a server, the changed editors: `editor-history`, `editor-input`, `editor-layout`, `viewer`, `label-drafts`, `prelabel` | 51428814389 | 64 passed |
| Browser with a real server: `label-quality`, `label-confirmation`, `photo-work` | 51419759869 | 26 passed |
| Browser with a real server, the changed editors: `editor-history`, `viewer`, `label-drafts`, `prelabel`, `work-layout`, `oriented`, `assist`, `organize`, `label-timing` | 51430955612 | 59 passed, 4 skipped, 1 failed |

The failed case is `web/e2e-http/oriented.spec.ts`, "회전 박스: 그리고 돌리고 머리 방향을 정하고, 내보내고, 학습해 축 정렬 크롭까지", at line 243. It compares the position of a count with the zone names in the results chart after a training, a page this branch does not change. On the development server the whole file passed on the same code (2 passed). The report of the verdict branch (`verdictout-report-2026-12-23.md` on its branch) describes the same line failing on a hosted machine and passing on the server. I did not look for the cause on the hosted machine.

Development server: `second-label.spec.ts` on 3eed47b97, 8 passed, with the captures described in section 2.

Earlier runs that failed, and what was wrong: the backend run 51412582181 (1,500 passed, 2 failed) had two faults in the preparation of my own tests; the web run 51414949801 had formatting and one undefined class name; the two-account run 51417675248 (11 passed, 1 failed) showed the broken gap of the dashed area outline described under point 3. All three are repaired.

The 15 backend files: `test_acceptance_object_ids.py`, `test_acceptance_outbound.py`, `test_automation_catalog.py`, `test_crosscheck_labelask_2026_12_22.py`, `test_crosscheck_review_guard_2026_12_20.py`, `test_embedded_label_quality.py`, `test_label_quality.py`, `test_label_quality_immutable_basis.py`, `test_label_requests.py`, `test_missed_evidence.py`, `test_project_roles.py`, `test_second_label_2026_12_24.py`, `test_acceptance_route_matrix.py`, `test_assistant_route_metadata.py`, `test_draft_adoption_undo.py`.

Every process I started has ended by itself, and no server of mine is left on the development server. My working copy there was removed.

The whole backend suite was not run. No check ran on the Mac.

## 6. After the examiner's entry

The six points came first, each in its own commit.

| Point | Commit | What it does now |
| --- | --- | --- |
| 1. No mark goes that was never shown | f93fa5092 | `변경 확정` stores nothing while a mark of the request was not shown. The press opens the next mark that was not shown and the line says how many are left. After the last one it says `지울 표시를 모두 보았습니다. 확정하려면 다시 누르십시오.`, and the next press confirms. `web/src/screens/access/ReviewAssignment.tsx:320`, `web/src/screens/access/removedMarks.tsx:29` |
| 2. An open area is not lost | 60f2949b5 | `내 표시 제출` with one corner or more stores nothing, keeps the corners and names their number. Enter with fewer than three corners no longer drops them; only Esc does. `web/src/screens/access/SecondLabel.tsx:447` |
| 4. A box that is too small | 47548b66e | A drag that ends below 4 screen pixels says so and advises to zoom in. |
| 5. Lock and new revision | 6ed483fa5 | Shift+N in the area editor says `이 사진의 표시를 지우는 요청이 열려 있습니다. 요청을 먼저 결정하십시오.` A new test, `test_my_marks_are_not_added_to_a_label_that_changed_meanwhile`, shows that `agree` with `add` is refused after a new revision, for boxes and areas. |
| 6. From a defect to the good label | 5d59afa0d | Refused without a reason of two characters, with the same code `correction_reason_required` (`backend/api/v2/label_requests.py:711`). `변경 확정` is not highlighted before the reason is there. An agreement against my own 불량 is as before. |
| 3. Browser tests and captures | 456f5b63a | `web/e2e-team/second-label-marks.spec.ts`; the tools shared with `second-label.spec.ts` moved to `web/e2e-team/small-defect.ts`. |

**What counts as shown.** The whole frame of the mark (the mark with its surroundings) lies inside the photo area, at no less than nine tenths of the scale it was opened with, with the photo loaded at its own resolution, for 700 ms without a break. The time is one constant, `READ_FIRST` (`web/src/screens/access/useSeenAtFullSize.ts:7`); the two presses on a reduced photo use the same one. If the original cannot be loaded and the page says so, the photo that is on the screen counts. A mark passed over with `다음 표시` stays unseen. Presses closer together than 700 ms and a held Enter are not acts of their own, so they neither walk on nor confirm.

**A fault found by the new test.** At 1366x768 the photo area of the box editor becomes lower after the photo is opened (the bar above grows). The frame of the first mark was then cut, and the mark was never counted. The mark is now opened once more in the lower area, in commit bb8b2ba9b (`web/src/screens/access/removedMarks.tsx:139`).

**The change 2배 to 100%.** `web/e2e/label-quality.spec.ts`, first half: old, the button `2배` is pressed and has `aria-pressed` true; new, the button `100%` is pressed, with the same check.

**What I saw**, at 1366x768 and at 1920x1080:

- (a) Several marks far apart: `지울 표시 1/3`, `이전 표시` and `다음 표시` stand in the bar of the photo, in a second row at 1366 for boxes. Each mark opens 60 to 170 screen pixels wide with its surroundings. The line with the number that is left stands beside the buttons.
- (b) The question in an area project and the refusal when another kind lies there: question, both answers and the refusal are visible together, without scrolling.
- (c) While the original is loading, the photo at 100 % is soft and the sentence says why. The button `100%로 보기` stood there although the photo was at 100 % already; it is now shown only on a reduced photo.
- (d) `먼저 확인한 사람의 영역을 불러오지 못했습니다` stands in the middle of the empty photo area with `다시 시도`; `동의` and `반려…` are grey.
- (e) Both warnings stand one above the other, at both sizes in view without scrolling.
- I also changed the colour of the line `지울 표시를 모두 보았습니다`: it was red like a refusal and is now plain.

One thing I saw and left: a request for one label per photo opens the enlarged photo, whose own row still has `정상으로 이동`. The button is active for the person who settles the request. I did not press it; by the code a change of the label there asks no reason and makes the request void. The row belongs to the photo board. Whether it should wait for the request is a decision for you.

## 7. Second half

**S193, an imported label is not the importer's confirmation.** `backend/api/v2/label_quality.py:746` decides it: a photo with `labelSource` and without `reviewedAt`. `이름표 품질` > `사람별 작업량` counts it as `가져온 이름표 n` under the number of confirmed photos (`web/src/screens/access/LabelQuality.tsx:469`). The time of a first confirmation is empty for it and the existing fallback is used. The model report has a line of its own, `가져온 이름표` / `가져온 사람: …`, and the importer is no longer among `학습 데이터 검토자`; a training that starts now stores `importedBy` beside `reviewedBy` (`backend/api/v2/label_quality.py:752`). A training recorded before keeps the names it has. Tests through the routes, with an import whose confirmation is ticked: `test_an_import_with_the_confirmation_ticked_counts_apart_and_no_importer_is_a_reviewer` (table per person, model report, table file) and `test_a_model_trained_on_imported_labels_alone_names_no_reviewer`.

**S289, the switch says what it does to labels.** Below the text of `두 사람 확인` the settings say `켜면 이름표도 확인한 사람과 다른 사람이 한 번 더 확인합니다.` and how many labels will wait, and how many of them were imported, before the switch is touched (`web/src/screens/access/LabelChecksWaiting.tsx:19`, `GET /label-quality/waiting`). When it is on, the line says how many wait now. Test: the number told before is the number that waits after (`test_the_labels_that_would_wait_are_told_before_the_check_is_on`).

**S295 and S297, the answer reaches the person who asked.**

- *오늘* of the asker shows `내가 물은 내용의 답`: project, photo, answer, who answered and when, the question, `사진 열기` and `확인했습니다`. The answer leaves `오늘` when the asker has marked it as read; it stays with the photo (`web/src/screens/access/ExpertAnswers.tsx:10`).
- *On the photo* the open question stands above the photo with the name of the asker and the time, for everybody who opens it; an answer the asker has not read stands in the same place, and earlier answers are folded (`web/src/screens/access/PhotoQuestions.tsx:55`).
- *Confirming while a question is open: the page asks plainly.* I chose the question over waiting, because the person who labels may have found the answer, and a lock would stop the work until the 담당자 has time. The question names the asker and the text; `답을 기다리기` is the safe answer (Esc does the same) and leaves the photo unconfirmed, `답 없이 확인` confirms. Drawn boxes and areas are kept in both cases. One place asks for every way of confirming in the product's pages (`web/src/screens/access/AskedPhotoGuard.tsx:32`): boxes, areas, moving one or many photos to a label, and the confirmation of proposals. The person who holds the question is not asked. It is a question of the page: the server does not refuse a confirmation while a question is open.
- *The page of the 담당자* names the asker and the time. A photo with marks opens on the marks, like a request that deletes marks; a photo without marks opens at 100 %. An answer of two characters is required (`답 (필수)`, `답 보내기`). On a photo not yet seen at 100 % the first press only warns (`useSeenAtFullSize` and `useSecondPress`, the same two functions as in the second check). After sending, `오늘` says that the answer was sent and to whom.
- An installation used by one person keeps its memo as it was: nobody answers there.

New module `backend/api/v2/expert_questions.py:70` with three requests: `GET /review/questions`, `GET /review/questions/answers`, `POST /review/questions/read`. The questions and answers themselves are stored where they were. Tests: `test_the_answer_reaches_the_person_who_asked_with_who_and_when`, `test_answers_of_every_project_come_in_one_request_and_none_of_a_closed_one`, `test_an_unknown_photo_has_no_questions`, and `web/e2e-team/second-label-answers.spec.ts`.

*A limit.* C pressed within about 0.4 seconds after a box was drawn is saved together with the box; the photo then stays unconfirmed without the question.

**S296, one name.** The request is called `이름표 확인 요청` everywhere in `web/src/messages.labelRequests.ts`: the button on a wrong result, the heading and the button of the dialog, the message after sending, the name on the page that settles it, the tab in `이름표 품질` and its empty text. The question to the 담당자 is called `전문가 확인 요청` on its button too (it was `확인 요청`). Held files that still have an old name are listed under "At the merge".

**S299, small areas: see section 9.**

## 8. At the merge, second half

**These belong together.** The two changes of S193 (table per person, model report) and the sentence of fx-labelio-1, `가져온 사람이 표시하거나 확인한 작업으로는 세지 않습니다.`, are true only together. A merge of that branch without this one shows a false sentence.

Small hunks in files that waiting branches change too:

| Place | What it does |
| --- | --- |
| `backend/api/v2/routes.py:2185` and `backend/api/v2/routes.py:2199` | A training stores reviewers and importers apart. |
| `backend/api/v2/report_tables.py:128` | The line of the importer in the model report and its table file. |
| `web/src/screens/access/ProjectSettings.tsx:52`} and `web/src/screens/access/ProjectSettings.tsx:1455` | The sentence at the switch. |
| `web/src/screens/StartScreen.tsx:10`} and `web/src/screens/StartScreen.tsx:231` | The answers in `오늘`. |
| `web/src/screens/access/ProjectRoute.tsx:108` | The question before a confirmation wraps the pages of a project; the same file passes the marks of a request to the bar. |
| `web/src/screens/data/SegmentationEditor.tsx:273`, `web/src/screens/data/SegmentationEditor.tsx:348` | Shift+N names the open request. |
| `web/src/screens/data/SegmentationEditor.tsx:326`, `web/src/screens/data/SegmentationEditor.tsx:355` | The message after a saved area while a question is open; no message `불량 없음` for a photo that was not confirmed. |
| `web/src/screens/data/DetectionEditor.tsx:755`, `web/src/screens/data/MaskCanvas.tsx:740`, `web/src/screens/data/MaskCanvas.tsx:226` | The photo of a claimed question opens on its marks, like that of a request. Nothing is locked there. |

**fx-labeledit-1.**

- *Lock.* Boxes are safe: `confirmBoxes` and `markNoDefect` ask `locked`, which contains `removed.on`. Areas are not. The lock sits in `MaskCanvas` only, and the new C there (`confirmPhoto` in `SegmentationEditor.tsx`) asks `reviewable`. On a photo that is not confirmed yet, C would confirm it, raise the revision and void the open request. Give C, Shift+N and the button the same lock: `if (marksHeld) return toast(RM.decideFirst);`. Add one case: an open request on an unconfirmed photo, C, Shift+N and the button, then the revision and the state of the request read from the server.
- *Question.* That branch rewrites the saving in `SegmentationEditor.tsx`, so the trial merge conflicts there. In its `confirmPhoto` an answer `답을 기다리기` comes back as a photo that is not confirmed; it must then say `Q.savedOpen`, not `S.emptyMask`. Its own drawing no longer confirms, so the question then comes only at the confirmation.
- `web/e2e-team/second-label-marks.spec.ts` and `web/e2e-team/second-label-answers.spec.ts` run again, too.

**Run again after fx-labeledit-1 is in, and once more after fx-stage-1 is in:** `web/e2e-team/second-label.spec.ts`, `second-label-marks.spec.ts`, `second-label-answers.spec.ts`.

**fx-stage-1.** `useSeenAtFullSize` now has two callers, `web/src/screens/access/SecondLabel.tsx:165` and `web/src/screens/access/ReviewAssignment.tsx:121`. `removedMarks.tsx` reads the stage itself, too, because it asks about one place in the photo and not about the photo: `.zs-viewport` with `data-zoom`, `.zs-content`, `.zs-photo`, `.zs-detail` with `ready`, `.zs-status.warn` (`web/src/screens/access/removedMarks.tsx:29`). If that branch renames one of these, the marks would never count as shown; `second-label-marks.spec.ts` shows it at once.

**Old names in files I may not change.** `web/src/messages.access.ts`: `queue.kinds.correction` is `이름표 변경 확인` (the name in `오늘`) and has to become `이름표 확인 요청`; `expertCheck.send`, `확인 요청`, is no longer used and can go. The browser tests of this branch accept both names in `오늘`. A comment in `TodayQueue.tsx:24` carries the old name.

**Manual.** `docs/manual/labelling-guide.md`: the section `오판정 사진의 이름표 확인 요청` has the old button (steps 1 and 2: `확인 요청`), the old name in `오늘` (step 4: `이름표 변경 확인`) and the old tab (`이름표 품질`의 `확인 요청`); step 5 needs the rule that every mark has to be shown, and the reason for a change to the good label. `docs/manual/quality.md` 559 and 602 name `확인 요청`. New text is needed for the question to the 담당자: where the answer appears, what happens when an asked photo is confirmed, that an answer is required; for the table per person: `가져온 이름표`; for the switch `두 사람 확인`: labels go to a second person as well. The picture of the request dialog and of `사람별 작업량` have to be made again.

**Generated files and lists.** Both generators, and `docs/rebuild/assistant-coverage.md`, after the last merge.

**Photos rejected before this branch.** They are still offered as a second check, and not to their first person. Not in this half. The exact change, checked on the development server: the test below passes with it and fails without it (it fails at the kind of the row, `second` in place of `photo`).

```diff
diff --git a/backend/api/v2/photo_pages.py b/backend/api/v2/photo_pages.py
index 2d6ca4235..32b391db9 100644
--- a/backend/api/v2/photo_pages.py
+++ b/backend/api/v2/photo_pages.py
@@ -200,7 +200,7 @@ def replace(db, project, state):
 def write_metadata(db, project, state):
     from .routes import _counts, _duplicates
 
-    review_claims.reconcile_label_claims(db, state)
+    review_claims.reconcile_label_claims(db, state, project["task"])
     from .label_requests import settle
     settle(db, state)
     counts = _counts(state, project)
diff --git a/backend/api/v2/review_claims.py b/backend/api/v2/review_claims.py
index ed65f014c..5ab151b50 100644
--- a/backend/api/v2/review_claims.py
+++ b/backend/api/v2/review_claims.py
@@ -40,12 +40,15 @@ def may_confirm(first, actor):
     return two_people(first, actor)
 
 
-def needs_label(photo):
-    """Same completion rule for the queue and its exclusive editing claim."""
-    return not photo.get("reviewed", bool(photo.get("label"))) or bool(photo.get("pendingLabel"))
+def needs_label(photo, task=None):
+    """Same completion rule for the queue and its exclusive editing claim.
 
+    A sorted photo rejected before 2026-12-24 kept ``reviewed`` without a label: it needs one again."""
+    return (not photo.get("reviewed", bool(photo.get("label"))) or bool(photo.get("pendingLabel"))
+            or (task in ("classification", "anomaly") and photo.get("label") is None))
 
-def reconcile_label_claims(db, state):
+
+def reconcile_label_claims(db, state, task=None):
     """End only finished editing claims, in the catalogue transaction that saves the label.
 
     Previously a completed task disappeared from the manager's list but still blocked corrections
@@ -66,7 +69,7 @@ def reconcile_label_claims(db, state):
             else:
                 row = db.execute("SELECT body FROM photos WHERE id=?", (pid,)).fetchone()
                 photo = json.loads(row[0]) if row else None
-            if photo is None or not needs_label(photo):
+            if photo is None or not needs_label(photo, task):
                 del claims[item]
         elif kind == "proposal":
             from .prelabel import batches_for
diff --git a/backend/api/v2/review_queue.py b/backend/api/v2/review_queue.py
index 9596ce5af..38a857aac 100644
--- a/backend/api/v2/review_queue.py
+++ b/backend/api/v2/review_queue.py
@@ -308,7 +308,7 @@ def _run_photo(identifier):
     return run, photo
 
 
-def training_label_checks(state, request):
+def training_label_checks(state, request, task=None):
     """Current project totals, including labels the person starting training cannot review themselves."""
     percent = review_claims.percent(state)
     actor = getattr(request.state, "team_actor", None)
@@ -318,7 +318,7 @@ def training_label_checks(state, request):
     decided = state.get("reviewResults", {})
     agreements = state.get("labelAgreements", {})
     for pid, photo in state["photos"].items():
-        if photo.get("inputIssue") or not photo.get("reviewedBy") or review_claims.needs_label(photo):
+        if photo.get("inputIssue") or not photo.get("reviewedBy") or review_claims.needs_label(photo, task):
             continue
         key = review_claims.second_key("photo", pid, photo.get("revision", 0), percent)
         if key is None:
@@ -485,7 +485,7 @@ def entries(project, state, request, *, photos=None, catalog=None, only_line=Fal
             if p.get("inputIssue"):
                 continue
             fields = dict(photoId=pid, photoName=p.get("file"))
-            if review_claims.needs_label(p):
+            if review_claims.needs_label(p, project["task"]):
                 rejection = label_quality.active_rejection(state, pid, p)
                 yield row("photo", pid, **fields, **({"rejection": rejection} if rejection else {}))
             else:
diff --git a/backend/api/v2/routes.py b/backend/api/v2/routes.py
index 504ae5846..2e568ef32 100644
--- a/backend/api/v2/routes.py
+++ b/backend/api/v2/routes.py
@@ -1886,7 +1886,7 @@ def training_estimate(project_id: str, request: Request, speed: Literal["fast","
     from . import review_queue, training_device
     # The training screen states an unusable GPU before anyone presses start (same sentence as the preflight).
     device = training_device.problem(request) if project["task"] in ("classification", "detection", "segmentation", "anomaly") else None
-    checks = review_queue.training_label_checks(state, request) if project["task"] in (
+    checks = review_queue.training_label_checks(state, request, project["task"]) if project["task"] in (
         "classification", "anomaly", "detection", "segmentation") else {}
     from . import duplicate_labels
     init = initialization(project["task"])
diff --git a/backend/tests/test_second_label_2026_12_24.py b/backend/tests/test_second_label_2026_12_24.py
index edb536809..93ecd8f18 100644
--- a/backend/tests/test_second_label_2026_12_24.py
+++ b/backend/tests/test_second_label_2026_12_24.py
@@ -147,6 +147,26 @@ def test_nobody_agrees_with_a_photo_without_a_label(team):
     assert refused.status_code == 409 and refused.json()["code"] == "label_missing"
 
 
+def test_a_photo_rejected_before_this_rule_returns_to_its_first_person(team):
+    app, client = team
+    path, photo = setup(app, client, "classification", labels=("scratch", "정상"), size=(64, 64))
+    as_user(client, "member")
+    client.patch(f"{path}/photos/{photo['id']}", json={"label": "scratch", "revision": 0}).raise_for_status()
+    project, _ = stored(app, path)
+    with store.project_lock(project), moves.journaled(project), store.transaction(project) as state:
+        store.move_photo(project, state, photo["id"], None)
+        state["photos"][photo["id"]]["reviewed"] = True
+    for name in ("admin", "member"):
+        as_user(client, name)
+        rows = [i for i in client.get(path + "/review").json()["items"] if i.get("photoId") == photo["id"]]
+        assert [i["kind"] for i in rows] == ["photo"], name
+    # The claim to label it again outlives the next stored change of the project.
+    act(client, path, rows[0]["id"], "claim").raise_for_status()
+    client.post(path + "/labels", json={"name": "dent"}).raise_for_status()
+    kept = [i for i in client.get(path + "/review").json()["items"] if i.get("photoId") == photo["id"]]
+    assert kept[0]["claimedBy"] == "member"
+
+
 # ---------------------------------------------------------------- a defect only the second person found (S288)
```

## 9. Small areas (S299)

**The rule.** An area of the first person and an area of the second that meet each other and nothing else, both at most 32 pixels long, count as the same mark when neither reaches further than 2 pixels outside the other. For long marks (longer than about 7/4 of their thickness) and marks less than 4 pixels thick it is 1 pixel, and for a line of one pixel 0. The pixels in which the two outlines differ then count as agreed. Everything else is compared as before. The table of the page keeps the painted pixels, and a sentence says that the rule was used. It is `outline_only` in `backend/api/v2/label_quality.py:336`, the last commit of the code, ce0da43f4, alone; only this report was committed after it, because it names the commit. `git revert ce0da43f4` takes the rule out without a conflict.

**Numbers** from 32 pairs of my own drawing, 4 to 30 pixels, limit 50 %. The overlap is the score of today.

| Two people outlined the same defect | Overlap | Today | With the rule |
| --- | --- | --- | --- |
| Dot of 4, 1 px off | 39.1 % | below | same |
| Dot of 4, tight and 1 px loose | 44.4 % | below | same |
| Dot of 4, tight and 2 px loose | 25.0 % | below | same |
| Dot of 5, 2 px off | 42.9 % | below | same |
| Dot of 6, 2 px off both ways | 26.3 % | below | same |
| Dot of 6, tight and 2 px loose | 31.6 % | below | same |
| Dot of 8, 2 px off both ways | 40.5 % | below | same |
| Dot of 10, outline and a dab 2 px off | 46.7 % | below | below |
| Dot of 12, outline and dab | 61.6 % | reached | reached |
| Scratch of 14x2, 1 px off | 33.3 % | below | same |
| Scratch of 20x3, slanted, two strokes | 17.5 % | below | below |
| Spot of 15, 3 px off | 54.2 % | reached | reached |
| Spot of 20, outline and dab | 62.6 % | reached | reached |
| Spot of 24, 4 px off | 58.9 % | reached | reached |
| Spot of 28 and dab of 27, 10 px off (the case of the row) | 29.2 % | below | below |
| Spot of 30, outline and dab | 71.8 % | reached | reached |

| Two defects beside each other, each person marked one | Overlap | Today | With the rule |
| --- | --- | --- | --- |
| Dots of 4, 1 px apart: tight / 1 px loose / 2 px loose | 0 / 9.1 / 23.1 % | below | below |
| Dots of 4, 2 px apart, 2 px loose | 14.3 % | below | below |
| Dots of 4, corner to corner, 2 px loose | 14.3 % | below | below |
| Dots of 6, 1 px apart, 2 px loose | 17.6 % | below | below |
| Dots of 9, 1 px apart, dabs of 28 and 27 | 47.3 % | below | below |
| Scratches of 14x1, 2 px apart, 1 px loose | 20.0 % | below | below |
| Scratches of 20x1, 3 px apart, 2 px loose | 25.0 % | below | below |
| Dots of 8, 2 px apart, 2 px loose | 9.1 % | below | below |
| Dots of 12, 2 px apart, dabs of 24 | 26.3 % | below | below |
| Dot of 4 inside the dab of 12 of another | 6.0 % | below | below |
| Scratches of 14x1, 2 px apart, 2 px loose | 42.9 % | below | below |
| Scratches of 6x1, 2 px apart, 2 px loose | 42.9 % | below | below |
| Specks of 1x1 up to 4x1, 2 px apart, 2 px loose | 42.9 % | below | **same** |

**Your condition is not met in one case, please decide.** The last line: two specks one pixel wide and at most 4 pixels long, with one free pixel between them, each marked 2 pixels loose. The two marks have exactly the shape of two outlines of one dot of 5 pixels that are 2 pixels off, so no rule can refuse the one and accept the other. Each of the two marks covers both specks, so no defect is without a mark, but two defects are recorded as one. For marks drawn evenly around their defects this is the only kind of case, because two defects with a free pixel between them lie at most 2 pixels from each other, middle to middle, only when they are one pixel wide. With marks drawn very unevenly, each reaching from its own defect right up to the other one, it can also happen with wider dots; from marks of about 12 pixels on, the limit of today already accepts that. If you read your condition without any exception, drop the commit; everything else stays. An earlier form of the rule also accepted the long scratches of the table (14x1); long marks now get 1 pixel, and no pair of the first table was lost by it.

**What it does not solve.** The case that raised the question stays below the limit. A dab and an outline 10 pixels apart have the same geometry as the marks of two dots of 9 pixels beside each other (the line with 47.3 %, which even overlaps more). No rule that looks only at the two marks can accept the first and refuse the second.

**Rules I tried and dropped**, on the first 28 pairs: the middle of each mark lies in the other (accepts the dots of 9 pixels beside each other); an overlap that allows 2 pixels at the edge (accepts 9 of the 12 different pairs); the same with a third of the smaller mark in common (accepts 4); 2 pixels for thin marks too (accepts scratches 2 pixels apart).

**Boxes** are unchanged. The score of two boxes is limited in the same way for tiny ones; the row speaks of areas only.

## 10. Changed expectations of existing tests

| Test | Old | New | Why |
| --- | --- | --- | --- |
| `test_label_requests.py`, four calls (lines 90, 482, 617, 623); `test_crosscheck_labelask_2026_12_22.py`, three (282, 320, 421); `test_missed_evidence.py`, one (31) | the request from a defect to the good label is confirmed without a note | the same call with `note="확대해 보니 반사광입니다."` | point 6 of the entry; what is asserted afterwards is unchanged |
| `web/e2e-team/label-confirmation.spec.ts` | `변경 확정` goes through at once | the first press shows `불량을 양품으로 바꾸는 사유를 두 글자 이상 적으십시오.`, then the reason is typed | point 6 |
| The same file, `web/e2e-team/label-correction.spec.ts`, `web/e2e-http/label-confirmation.spec.ts`, `web/e2e/label-confirmation.spec.ts`, `web/e2e/review-steady.spec.ts`, `LabelRequest.test.tsx`, `crosscheckLabelAsk.test.tsx` | button `확인 요청`; heading `이름표 확인을 다른 사람에게 요청합니다` | `이름표 확인 요청` for both | S296 |
| `web/e2e-team/photo-work.spec.ts`, the test of two questions on one photo | button `확인 요청`; the 담당자 has `의견`, may leave it empty, and presses `확인 완료` | button `전문가 확인 요청`; `답 (필수)`, an empty answer is refused and the question stays open, `답 보내기` | S295 and S296 |
| The same file, two places | the text `전문가 확인 요청` | the heading of the fold with this text (the button has the same words now) | S296 |
| `web/e2e/label-quality.spec.ts` 111 to 113 (first half) | button `2배` pressed, `aria-pressed` true | button `100%`, the same check | S283 |
| `web/e2e-team/second-label.spec.ts` | the row in `오늘` is looked for in the first five rows | the whole list is opened first | other cases on the same server fill the list; no change of the product |

No test was removed, skipped or marked as an expected failure.
## 11. Second half: runs, and what was not run

**Development server** (project's own port range, never the team demo; one run at a time):

| Run | What | Result |
|---|---|---|
| 1 | generators; `test_second_label_answers_2026_12_24.py`, `test_label_quality.py`, `test_api_v2_reports.py`, `test_review_claims.py` | 60 passed, 1 failed (`test_the_labels_that_would_wait_are_told_before_the_check_is_on`) |
| 2 | the examiner's six points: four backend files; team specs | 165 passed, 1 failed; specs 16 passed, 6 failed |
| 3 | generators, `tsc`, `eslint`; `test_second_label_answers_2026_12_24.py` and the test of point 6; the repair of section 8; team specs of marks and answers | generators no difference, `tsc` and `eslint` clean, 8 passed; repair test 1 passed with the patch and 1 failed without it; specs 17 passed, 4 failed |
| 4 | the same specs and their neighbours, 29 cases | 26 passed, 3 failed |
| 5 | `test_small_mark_agreement_2026_12_24.py` and `test_label_quality.py`; `tsc`, `eslint`; seven team specs: second-label-marks, second-label-answers, second-label, label-confirmation, label-correction, photo-work, label-quality | 35 passed; clean; **42 passed**, 0 failed |
| 6, final code | the ten backend files that name the agreement; `tsc`, `eslint`; second-label, second-label-answers, label-quality | 1501 passed; clean; **16 passed**, 0 failed |
| 7, final code | `test_small_mark_agreement_2026_12_24.py`; `tsc`, `eslint`; second-label-marks, photo-work, label-confirmation, label-correction | 22 passed; clean; **26 passed**, 0 failed |

Causes of the failures before run 5. One was a fault of the product: at 1366x768 the photo area of the box editor becomes lower after the mark has opened, so the mark never counted as shown and the request could not be settled. It needed three attempts; the commit "Open a mark again when the photo area became lower, and count it as shown" holds the last one. The others were faults of my tests: a request of a new test refused with 409, a request sent before signing in again (403, `test_the_good_label_in_place_of_a_defect_needs_a_reason_like_a_deleted_mark[anomaly-defect-good-None]`), a wrong pixel count and a wrong sentence, a confirmation while another person held the photo, and a search on `오늘` in a list that shows five rows.

After run 5 the code changed in three places: the call of `training_importers` in `routes.py` became one line, so that ds-simple-1 merges without a conflict there, nine files were formatted, and the last commit (S299) became stricter for long marks. Runs 6 and 7 are on the final code.

**Hosted machine** (no graphics card, none of the server's model files):

| Lane | Run | Result |
|---|---|---|
| web (typecheck, lint, unit tests, build) | 51439654104, earlier code | failed: three type errors, format of nine files |
| web | 51440307238, earlier code | typecheck, unit tests and build passed; lint failed on the format of the same nine files |
| pytest, 47 files | 51441150351, earlier code | cancelled by my next call, nothing counted |
| pytest, 50 files that name the changed modules or requests | 51444181386, final code but for the last commit | 2719 passed, 1 failed, 32 expected failures, 16 skipped |
| web | 51453221805, the same | passed: typecheck, lint, unit tests, build |
| browser, 14 specs (label-quality, label-confirmation, review-steady, project-access, review-state, second-check, contracts, manual-capture, editor-history, editor-input, editor-layout, viewer, label-drafts, prelabel) | 51453952869, the same | 130 passed, 24 skipped |
| http, 11 specs (label-quality, label-confirmation, photo-work, editor-history, viewer, label-drafts, prelabel, work-layout, assist, organize, label-timing) | 51457301722, the same | 84 passed, 4 skipped |
| pytest, the file of the failure alone, one process | 51460492181, the same code | the same test failed again |
| pytest, 10 files that name the agreement | 51461369523, final code | 1501 passed |

The one failure is `test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`: `deploy/install` ends with 1 on the hosted machine, also when the file runs alone. On the development server the class passes (9 passed, code before the last change of S299). This branch changes nothing under `deploy/` or `scripts/`. I did not look for the cause and did not run it on the base commit there.


**Not run.** The whole backend suite, no model training on a graphics card, no engine lane, no Windows or macOS lane, and nothing on this Mac. The patch of section 8 for photos rejected earlier was tested on the development server alone and is not in the branch. The hosted lanes web, browser and http were not repeated after the last commit became stricter (that change is in one function of the backend and its test). The team lane on the hosted machine was not used in this half.

**Trial merges** (`git merge-tree`, no test ran on a merged tree). Compared with the first half, the second half adds one conflict: fx-labeledit-1 (6559b919b) in `web/src/screens/data/SegmentationEditor.tsx`. ds-simple-1 conflicts in `web/src/api/generated.ts` only, which is generated. No new conflict with fx-stage-1 (ff9088e9c), ft-lineorig-1 (246223e77), fx-labelio-1 (24f9bb8bd), rc-guard-1 (d2cfe0b3a), fx-secondcheck-1 (132c329ee), ft-evalsheet-1 (35a9233fe), ft-resultcounts-1 (23885b822), au-copy-1 (101758927), fx-classboard-1 (1583b0e5d), fx-proposals-1 (b9d584cb8), fx-evalinput-1 (1f7a000df), fx-evalsplit-1 (5adefef90), rc-explain-1 (705511fc7), fx-smallrows-1 (c203356b2), fx-signin-1 (6436fadea).

**What I looked at**, full size, at 1366x768 and 1920x1080, from the captures of run 5 and, where the screen did not change afterwards, of an earlier run:

- both sizes: several marks apart (boxes and areas), the question and the refusal in an area project, the original still loading, the area that failed to load, both warnings, a box too small, an open area at submitting, the reason for a defect that becomes the good label, the open question above the photo, the question before an asked photo is confirmed, the page of the 담당자, the answer on `오늘` and on the photo, imported labels in `사람별 작업량`, the number of labels that will wait in the settings;
- 1366x768 only: the question in the enlarged photo of a classification project, and the settings after the switch is chosen.

**Letters my pages bind.** Only `O` (outlines on and off). Besides it 1 to 9 (kind), Delete and Backspace (remove a mark), Enter (close an area) and Escape. N, L and G are free.

**Processes.** Every server and browser of my runs ended with its run. Nothing of mine runs on the development server or on the Mac; I stopped no process.
