# Report: result pages, printed rate, designation dialog and model comparison (branch `sf-result-1`, 2026-12-24)

Base: `33d72e021`. Batches T3 and T4 of the screen-fix plan. All nine rows are built as far as they were released for today; two rows have a second half that waits for another branch (sections 2 and 8). New sentences are in one new file, `web/src/messages.sfResult.ts`. No existing message file, no manual page and no generated file was changed.

"Before" below was seen by running the new browser tests with the web source of the base. Pages were looked at on the development server at 1366x768 and 1920x1080, in the light theme. The dark theme was not looked at.

| Row | Commit |
| --- | --- |
| S48/13-43 | `f2c918e4a` |
| S240, first half | `f225fdcd5` |
| S48/13-38 | `b5cecfad5` |
| S319 | `78527ced8` |
| S373 | `423c47a56` |
| S148, label | `a0a3c6515` |
| S2 (closes S44) | `4c7f3a6ed` |
| S4, style half (closes S46) | `b7bc189a7` |
| S45 | `1b7f5078b` |

## 1. S48/13-43: the red belongs to the bad figure

Before, a result with no missed photo and three photos whose place was not found showed a large red "0 / 19장" and the three only in a small line. Now "0 / 19장" is in the normal text colour, and "3장" stands under it in the same size and in red, with its name below. The field still counts as bad for everything that reads `bad`. When photos were missed, nothing changes. The comment above `denseMissedFigure` is corrected.

- Files: `DecisionStrip.tsx` (`places` in `MissedFigure`, lines 205 to 232), `styles/result.css` (`.is-zero`, `.decision-places`).
- Tests: `DecisionStrip.test.ts`; `web/e2e/result-fixes.spec.ts`, first case.

## 2. S240, first half: the line about the inspection area keeps its place

Before, the sentence "검사 영역을 확인하고 있습니다." vanished after the check, and at 1366 everything below it moved up by 32 pixels. Now the sentence stays in the page unseen and hidden from screen readers, so the figures do not move.

- Files: `ResultModelLine.tsx` (line 124), `styles/result.css` (`.result-region-kept`).
- Tests: `ResultModelLine.test.tsx`; `web/e2e-http/result-line.spec.ts`. At 1920 the line fits beside the model name, so nothing moved there before either; that case passes on the base too.
- **Still open:** the caption in `ReviewView.tsx` and `ScoreBlock.tsx`, after ft-resultcounts-1.
- **Seen, not changed:** the model-name line above it is loaded on its own. When it arrives after the figures, a longer text replaces "평가한 모델의 이름을 확인하는 중…" and moves the page once, by the same 32 pixels at 1366. The browser test waits for that line first. This is not in the row.

## 3. S48/13-38: the slider follows the score

Before, the slider counted the selectable values, so its position had nothing to do with the axis of the chart. Now its range is the axis of the chart. A click or drag takes the selectable value nearest to that score, and the arrow keys go to the next selectable value.

- Files: `domain/thresholdPreview.ts` (`selectableThresholds`, `nearestThreshold`, `thresholdByKey`), `ThresholdPreview.tsx` (around line 576).
- Tests: `domain/thresholdSlider.test.ts`; `result-fixes.spec.ts`, second case.
- Seen: at 71% the knob stands at 71% of the bar. The bar is not as wide as the plot, so the knob is not exactly below the line in the chart. The result of oriented boxes (`OrientedViews`) has a slider of its own, which I did not check.

## 4. S319: never 100.0% with an error left

`fmt_pct` and the bar texts of `paired` in `report_cover.py` now use the guard of `percent()`: with an error left they say that the rate is over 99.9% and never print 100.0%. `percent` in `domain/reading.ts` follows the same rule at both ends. Confidences on the reading list keep their old rounding through the new `confidenceText`, used in `Readings.tsx` (no waiting branch changes that file).

- Tests: `domain/readingPercent.test.ts`, `backend/tests/test_reading_accuracy_rounding.py`.
- **No browser case.** The example data has no reading result that close to 100%, and the files of that data belong to waiting branches. The proof for this row is the unit test and the backend test only.

## 5. S373: a second question before an easier pass

Before, a threshold for anomaly results was saved at once, whichever way it moved, and so was the return to the automatic value. Now:

- A value that makes a pass easier opens a question. It names the old and the new threshold, how many more stored test and validation photos would have been pass candidates, and how many of those are defects.
- The return to the automatic value always asks. If this page cannot compute the automatic value, the question says so.
- A stricter value is saved as before. No path has fewer questions than before.

- Files: `domain/anomaly.ts` (`automaticPassThreshold`, `addedPassPhotos`; no waiting branch changes that file), `AnomalyReview.tsx` (lines 683 to 753 and `looserText`).
- Tests: `domain/anomalyLooser.test.ts`; `result-fixes.spec.ts`, third case; `web/e2e-http/result-fixes.spec.ts`, first case (the return to the automatic value, against the real server).
- **For the merge with au-copy-1:** that branch removes the import of `ConfirmDialog` from `AnomalyReview.tsx`. It must be put back: `import { ConfirmDialog } from '../../components/Dialogs';`.

## 6. S148: the reason is marked as optional

When the dialog does not require a reason, the field is now named "지정 사유 (선택)". A model that cannot be designated at all keeps "지정 사유", because its field is locked.

- File: `DesignateDialog.tsx` (lines 586 to 591).
- Test: `web/e2e-http/result-fixes.spec.ts`, second case. The stored evaluations of the test data all warn, so the test replaces the warning in the server's answer; it checks the label and does not send the designation.
- **Sentence for the manual (batch L16):** "지정 창이 경고하면 사유를 적어야 지정할 수 있습니다. 경고가 없으면 사유를 비워 둘 수 있습니다."

## 7. S2: designation dialog (closes S44)

Before, with a current model, the row titles stood one syllable per line ("놓/친/불/량"), and the column of the current model was cut off at the edge of the table. Now the row titles stay on one line, the cells wrap between words, both models are visible, and the review-load card moves below the table. Without a current model, table and card stand side by side as before.

I added one thing because of the look: at 1366x768 the confirm button was below the visible part of the dialog, before and after the change. The two buttons now stay at the bottom edge of the dialog.

- File: `styles/result.css` (from line 1449). The rule for screens under 730 pixels is gone; the wrapping replaces it.
- Test: `web/e2e-http/result-fixes.spec.ts`, "지정 창의 줄 이름과 수가 …" at both sizes.

## 8. S4, style half: comparison table (closes S46)

Before, on the width that the assistant leaves at 1366, the model name broke into five lines ("사진 / 분류 · / 2026- / 12-24 / 12:25") and the number into two. Now the name column keeps at least fourteen characters. When the table is wider than its frame, it scrolls inside the frame and the page does not.

The price: in a classification comparison with missed or misclassified defects on that width, the button "운영 모델로 지정…" is partly outside the frame until the table is scrolled. With the example data and the assistant open, everything still fits.

- File: `styles/apply.css` (line 677).
- Tests: `result-fixes.spec.ts`, fourth case (1366 with the assistant open); `web/e2e-http/result-fixes.spec.ts` at 1000 (the width left beside the assistant; the test server has no assistant), 1366 and 1920. The case at 1920 passes on the base too.
- **Still open:** the `ComparisonView.tsx` half, after fx-rounds-1.

## 9. S45: a way on when models cannot be compared

Before, picking models of different comparison groups only said that they cannot be compared. Now the link "고정한 사진으로 모델 비교" follows, with "평가 사진을 고정한 뒤 학습한 모델만 나타납니다." It also shows when the picked model has no partner or when no two models share a group. It does not show when the partner is only hidden by the candidate filter. The link leads to the page "현장에서 배운 것", which holds that comparison; there a model is compared with the operating model.

- File: `ModelsPanel.tsx` (lines 178 to 184 and 260 to 265).
- Test: `web/e2e-http/result-fixes.spec.ts`, "비교 묶음이 다르면 …" at both sizes. The test gives the two stored models different groups in the server's answer.

## 10. What ran

On the development server:

| What | Result |
| --- | --- |
| Whole web unit suite | 210 files, 2059 passed |
| Type check, eslint | no findings |
| Example-data browser specs `result-fixes`, `result-decision`, `evaluation-charts`, `operation`, `compare-photos`, `model-names`, `narrow`, `reading`, with a temporary capture file | 70 passed |
| Real-server browser specs `result-fixes`, `result-line`, `missed-counts`, `score-histogram`, `evaluation-charts` | 19 passed, 1 failed |
| `result-line` again after the correction of the test | 2 passed |
| `test_reading_accuracy_rounding`, `test_api_v2_report_cover`, `test_api_v2_reports`, `test_missed_count_surfaces`, `test_crosscheck_resultcounts_2026_12_22`, `test_report_flow_contract` | 129 passed, 12 skipped, 2 expected failures |

The one failure was "검사 영역을 확인하는 동안과 확인한 뒤 결과의 자리가 같다 (1366)": the test measured before the model name had arrived (section 2). The test now waits for it; the product code did not change.

With the web source of the base, all four cases of `web/e2e/result-fixes.spec.ts` fail, and so do all cases of the two real-server specs except the two at 1920 named above. Of the new unit tests, those for the slider, the reading rates, the anomaly threshold and the area line fail there. With the old `report_cover.py`, 3 of the 10 cases of the new backend test fail, and all 10 pass on the branch. The changed `DecisionStrip.test.ts` was not run against the old code.

The hosted runs on the final head are in the message that closes the task. **The whole backend suite was not run.**

## 11. Notes for the examiner

- `AGENTS.md`, which the task names, is not in the tree; I followed `CONTRIBUTING.md`. The texts of 13-38 and 13-43 of the walk report were not on the branches I searched; I worked from the plan, its table and the ruling.
- Some server runs held several test commands in one call instead of one call each.
- No process of mine is left running, and the server copy of this branch is removed.

## 12. After the examiner

The examiner asked for two repairs on `2ea901b17`.

**R-1, `988d9a6f9`: the merged web source compiles again.** `percent` in `domain/reading.ts` read "0.1% 미만" and "99.9% 초과" from `messages.rotated.ts`. fx-smallrows-1 deletes both there, so the merged source stopped at the type check although git showed no conflict. The two texts are now in `messages.sfResult.ts` (`rate`), and `reading.ts` reads them there. What the page prints is the same; `readingPercent.test.ts` checks it and was not changed.

**R-2, `c6a0b33f3`: the fixed buttons no longer cover the control with the focus.** In the designation dialog at 1366x768, Tab from the reason field goes to "자세히: 바뀌는 것과 판정 기준". That control stood wholly under the button bar, and only an empty blue frame was visible behind the buttons. The dialog now has a `scroll-padding-bottom` in `styles/result.css`. It is the height of the bar (a button of 40 px and the padding of the bar, which both rules read from one variable) and 8 px for the focus frame, together 64 px.

- Test: the case "지정 창의 줄 이름과 수가 …" in `web/e2e-http/result-fixes.spec.ts` now also presses Tab from the reason field, at both sizes, and compares the control with the bar. Without the new line it fails at 1366: the control ends at 751 px and the bar begins at 695 px. At 1920 nothing was covered, and the case passes either way.
- Seen on the development server: at 1366 the dialog scrolls, and the control with its blue frame stands whole above the buttons. At 1920 nothing moves.

Development server: type check clean, all 9 cases of `web/e2e-http/result-fixes.spec.ts` passed. That spec needs a real server, so its hosted run is `mvg http`, not `mvg browser`. The hosted runs on the final head are in the message that closes this task. I did not build the merged tree myself; the examiner did that with the same repair of R-1.
