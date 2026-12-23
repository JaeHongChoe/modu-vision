# The second person for labels, and the request to change a label (first half, 2026-12-24)

Branch `JaeHongChoe/fx-secondlabel-1`, on top of `JaeHongChoe/ft-labelask-1` at 665c57706. Rows S283, S284, S286, S287, S288, S297 and S298. Nothing was merged or pushed to `main`.

Two people look at a label in two places. In the *second check* (`두 사람 확인`) the second person marks the photo without seeing the first person's label, and then agrees or rejects. In a *label change request* (`이름표 변경 확인`) one person asks for a label to be changed and a different person settles it. Before this branch both could end with a defect that nobody had looked at closely, or with a found defect that disappeared without a word.

## 1. What changed, point by point

**Point 1, the photo is shown as on the labelling page (S283).** `web/src/screens/access/SecondLabel.tsx:285` uses the photo stage of the other pages, with its percentage, zoom, brightness and overview. Heading, file name and instructions moved into the side column, so the photo has the width and height of the window. For the synthetic photo of 4,900 by 3,700 pixels the fitted scale is 13.78 % at 1366x768 (labelling page: 13.59 %) and 22.22 % at 1920x1080 (labelling page: 22.03 %). Above 2,048 pixels the page loads a preview first and then the photo at its own resolution, like the editors. The first person's marks stay hidden until mine are submitted. Test: the browser test `두 번째 확인` at both window sizes.

**Point 2, two presses on a reduced photo (S283).** `web/src/screens/access/SecondLabel.tsx:200` and `web/src/screens/access/useSeenAtFullSize.ts:8`. The first press stores nothing and shows the sentence with `100%로 보기`; the second press submits. After the photo was at 100 % or more, the ordinary question is asked. Choices of mine:

- "At 100 %" counts only when the photo at its own resolution is loaded. While it is still loading, an enlarged preview shows no more than the reduced one, and the page then says that the original resolution is not loaded yet.
- A second press within 0.7 seconds is ignored, and so is a held Enter key, so that a double click is not two decisions.

Test: the same browser test.

**Point 3, outlines never cover the place (S298).** `web/src/screens/access/LabelCanvas.tsx:284` for boxes and `web/src/components/OutsideOutline.tsx:12` for areas. The outline is 2 screen pixels wide at every scale and lies outside the mark: the first person's dashed amber line with a gap of 3 pixels, mine in blue with a gap of 7. Areas are filled only with `영역 채우기`, which is off when the page opens. O hides and shows the outlines. A mark that is only a few pixels on the screen gets a finer dash (boxes) or a whole line (areas), because a long dash leaves only fragments around it. If the first person's area cannot be loaded, the page says so and neither decision can be taken. Test: the browser test compares the pixels inside the mark with and without the outline. It found one real fault while I worked: the gap of a dashed area outline was broken, so the line touched the defect. That is repaired.

**Point 4, a rejected label is never lost (S284).** `backend/api/v2/label_quality.py:652`. A classification or anomaly photo that arrived with a confirmed label kept `reviewed` true after a rejection, so it counted as confirmed without a label and nobody was asked again. It now becomes false. A photo whose label was given in the product never had the field; there the field is removed, and the missing label speaks. An agreement with a photo without a label is refused (`label_missing`). Tests: `backend/tests/test_second_label_2026_12_24.py:62` (a photo from a server folder), `backend/tests/test_second_label_2026_12_24.py:115`, `backend/tests/test_second_label_2026_12_24.py:132`, and the browser test `종류 분류의 반려`, in which the first person's `오늘` lists the photo and the enlarged photo shows reason, comment and earlier label.

**Point 5, no highlighted button when the results differ (S287).** `web/src/screens/access/ReviewAssignment.tsx:516` and `web/src/screens/access/SecondLabel.tsx:504`. The sentence of the decision appears when the first person marked a defect that mine lack. `동의` is highlighted only when a result exists, reaches the threshold, and neither person has a mark that the other lacks; `반려…` never is. The warning of the opposite case stays. Test: `두 번째 확인`.

**Point 6, a defect only the second person found is kept or disowned (S288).** A new request, `POST /projects/{id}/review/label-check/agree` at `backend/api/v2/label_quality.py:554`, carries the answer `add` or `wrong`. The ordinary agreement is refused while such a defect is unanswered (`second_marks_unanswered`). `backend/api/v2/label_quality.py:599` adds the box or paints the area in the same transaction as the agreement. The added box carries the second person as its author; a mask stores no author for each area, so there the record of the check and `reviewedBy` name the person. The answer stays in the record of the check, and `이름표 품질` > `일치 점수` shows it; the file name there opens the photo (`web/src/screens/access/LabelQuality.tsx:267`). Choices of mine:

- An area is painted only on the background, so no pixel of the first person changes. If another kind already lies there, adding is refused (`marks_overlap`).
- A label with an added mark was seen whole by one person only. It therefore waits for one more person, and the question says so.
- Adding is refused while a request to correct the marks of the same photo is open.
- For photos with one label for the whole photo there is nothing to add; there the choice stays agree (with a comment) or reject.

Tests: `test_an_agreement_adds_my_box_with_me_as_its_author`, `test_an_agreement_says_that_my_mark_was_wrong`, `test_there_is_nothing_to_answer_when_the_label_has_all_my_marks`, `test_only_the_person_who_took_the_check_can_answer`, `test_an_agreement_paints_my_area_and_keeps_every_pixel_of_the_first_person`, `test_an_area_on_a_different_kind_is_not_painted_over_the_first_person`, `test_each_area_is_compared_by_itself`, `test_a_comparison_stored_before_this_rule_asks_the_same_question`, `test_marks_are_not_added_while_a_request_to_correct_them_is_open` in the backend file, and both answers in the browser test.

**Point 7, a request that deletes marks is settled on the marks, with a reason (S286).** `web/src/screens/access/removedMarks.tsx:23` opens the editor framed on the marks. Marks far apart are shown one at a time with `이전 표시` and `다음 표시`; some surroundings are always in the picture. The outline lies 4 screen pixels outside the mark and O hides it. `backend/api/v2/label_requests.py:731` refuses a confirmation that deletes marks without a reason of two characters (`correction_reason_required`), for `불량 없음` and for corrected marks that leave a place. On the page `변경 확정` is not highlighted in these cases (`web/src/screens/access/ReviewAssignment.tsx:256`). Tests: `backend/tests/test_second_label_2026_12_24.py:289`, `backend/tests/test_second_label_2026_12_24.py:311`, `test_areas_are_counted_as_deleted_only_when_nothing_of_them_is_left`, and the browser test `표시를 지우는 요청` for boxes and for areas.

*Keys while such a request is open.* The marks are locked until the decision, because a moved mark changes the photo and would void the request. In the browser and on the captures taken after the keys were pressed: C, a number key, the arrow keys, Delete, the space bar, a click and a drag change no mark, and Shift+N (`불량 없음`) stores nothing. In the box editor `불량 없음` is greyed out. In the area editor Shift+N shows the usual sentence that a photo with painted areas cannot be saved as without defects. The request stays open and the revision of the photo stays the same; the test reads both from the server.

**Point 8, `오늘` says what was recorded (S297).** `web/src/screens/access/ReviewAssignment.tsx:171` shows one line in the existing message at the bottom right for an agreement, a rejection and a settled request, for example `plate.png: 이름표 변경을 확정했습니다. 불량 표시 1개를 삭제했습니다.` `TodayQueue.tsx` did not have to change. Tests: all three browser tests read their line.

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

## 3. At the merge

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
| `web/src/screens/data/DetectionEditor.tsx:73` | Imports the hook. |
| `web/src/screens/data/DetectionEditor.tsx:208` | Gives the hook the boxes in photo pixels. |
| `web/src/screens/data/DetectionEditor.tsx:236` | Locks the boxes until the decision. |
| `web/src/screens/data/DetectionEditor.tsx:733` | Opens the stage on the marks and puts the steps between marks into its toolbar (`key`, `initialFrame`, `toolbarEnd`). |
| `web/src/screens/data/DetectionEditor.tsx:755` | Does not reuse or store the remembered view of the editor. |
| `web/src/screens/data/DetectionEditor.tsx:760` | Adds the class that draws the outlines outside the boxes and hides the handles. |
| `web/src/screens/data/MaskCanvas.tsx:16` | Four imports. |
| `web/src/screens/data/MaskCanvas.tsx:168` | Renames the received `disabled`, so that the lock can be added to it. |
| `web/src/screens/data/MaskCanvas.tsx:223` | Traces the stored areas for the hook, locks painting and decides whether outlines replace the paint. |
| `web/src/screens/data/MaskCanvas.tsx:251` | Traces the mask when it is loaded. |
| `web/src/screens/data/MaskCanvas.tsx:275` and `web/src/screens/data/MaskCanvas.tsx:294` | Draw the canvas again when the stage is opened anew. |
| `web/src/screens/data/MaskCanvas.tsx:729` | Opens the stage on the marks, as in the box editor. |
| `web/src/screens/data/MaskCanvas.tsx:740` | Does not reuse or store the remembered view. |
| `web/src/screens/data/MaskCanvas.tsx:748` | Names the outlines, not the paint, when O has hidden them. |
| `web/src/screens/data/MaskCanvas.tsx:785` | Shows no paint while the outlines are drawn. |
| `web/src/screens/data/MaskCanvas.tsx:793` | Draws the outlines. |

**Run again `web/e2e-team/second-label.spec.ts` after fx-labeledit-1 is in, and once more after fx-stage-1 is in.** The stage is rewritten there, so look at the first frame of a request that deletes marks again. One percentage in the browser test is read from the text of `.zs-zoom` (the photo there has a known size).

**One function answers "was the photo shown at 100 %?".** It is `web/src/screens/access/useSeenAtFullSize.ts:8`, with one caller, `web/src/screens/access/SecondLabel.tsx:159`. Today it reads the attribute `data-zoom`, asks that the original has arrived (the class `ready` on `.zs-detail`, or the loaded photo when there is no separate original), and gives back `scale`, `seen` and `showActual` (Shift+0). After fx-stage-1 is in, only its inside has to change to the values of the stage: `largestScaleBrowserPixels >= 1` and `originalNotSeen === null`. It does not ask how much of the photo was on the screen.

**Keys bound by these pages.** Second check, before submitting: 1 to 9 choose the kind of defect (and change the kind of the chosen mark), Delete and Backspace remove the chosen mark or the last corner, Enter closes an area, Escape drops an unfinished drawing and the choice. Comparison: O shows and hides the outlines. The only letter is O; N, L and G are not bound. The two editors bind no new key, and nothing was changed in the enlarged photo of the photo board.

**Manual.** `docs/manual/labelling-guide.md` is also changed by au-manual-b and fx-labelio-1, so I did not touch it. Section 4 needs: step 2, the scale buttons are now `맞춤` and `100%` (not 2배, 4배); step 3, on a reduced photo without a mark the first press only warns, and the second one submits; step 4, O hides the outlines and `영역 채우기` fills areas; step 5, a defect only I marked is answered with `이름표에 더하기` or `내 표시가 틀렸습니다`. In the section on label change requests, step 5: `변경 확정` that deletes marks needs a reason too, and the marks cannot be edited while a `불량 없음` request is being decided. The picture `label-check.png` has to be made again.

## 4. Left for later

- **Photos rejected before this branch.** A sorted photo rejected earlier still has no label and `reviewed` true. It can no longer be agreed with, but it is still offered as a second check and is not offered to its first person. The rule is in `review_claims.needs_label`, which other branches are changing. The repair: in `backend/api/v2/review_queue.py`, both places that ask `needs_label`, add `or (project["task"] in ("classification", "anomaly") and photo.get("label") is None)`, and the same in the claim rule of `review_claims.py`.
- The rule of two presses covers boxes and areas, as decided. A second check with one label for the whole photo (classification, anomaly) can still be submitted from the reduced photo.
- In the second check with one label for the whole photo, a second person without the right to export receives only the preview of a photo above 2,048 pixels. `100%` then enlarges the preview and shows no finer detail. The checks of boxes and areas are not affected: they load the photo at its own resolution for everybody.
- For a request to correct marks (`불량 표시 고치기`) the marks to be deleted are not known when the page opens, so the ordinary editor opens. The reason is asked for after the server has counted the deleted marks.
- A change of a label from a defect to the good label, where no model has missed the defect, still has `변경 확정` highlighted. It deletes no mark, so point 7 does not reach it.
- The line on `오늘` disappears after about three seconds, like every message of the product.
- The demonstration without a server (the fake adapter) never asks the question of point 6, because its data comes from files of other branches.
- Rows S289, S295, S296, S299, S193 and the expert's answer of S297 belong to the second half and were not started.

## 5. What was run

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
