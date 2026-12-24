# Report: the whole photo and the verdict buttons in view together (branch `fx-lowwindow-1`, 2026-12-24)

Rows S169, S166, S205, S219, S236, S237 and the room for S170. Base: `fx-secondcheck-1` at `483f32f8d` with `fx-stage-1` at `7991e488d` merged into it (`6685ce68d`); "before" below means that merge. After my work both branches were merged again, each with a merge commit of its own and without a conflict: the stage at `fafbafe41`, then the second check at `4c1eb8729`. The head of the code is `0a6bb6b46`; this report follows it.

A person who passes a part must have had the whole photo in front of them, and the button they press must not move under their hand. Before this branch a pass was taken while half of the photo was off the screen, in a window of 911x412 the verdict buttons were not on the screen at all, and the buttons moved when the text above them had another number of lines.

## 1. What lay under the old place of each verdict button

**No other verdict's button ever came under a resting pointer, before or after this branch.** "합격" and "불합격" stand beside each other and moved only up and down, so the fault of the first priority did not happen in any move I could produce. A second press on the same spot could miss the button or hit text; it could not give the opposite verdict.

A script opened the page on the invented data, noted the centre of both buttons, made the next move and asked the browser what was then under those two points. It walked all 36 photos of an inspection with marked areas, a whole first review up to its closing box, and a whole second check, at 1366x668 and at 1920x980.

| Move | Before: how far the buttons moved | Before: what was under "합격" / under "불합격" | Now |
| --- | --- | --- | --- |
| Next photo, the reason has one line more | 20.2 px down | the same button / the same button, near its upper edge | 0 px, the same buttons |
| Next photo, the photo has marked areas or an earlier verdict | 77.7 px down | the words "재검으로 온 이유" / the text of the reason | 0 px |
| Back to a photo without them | 77.7 px and 142.1 px up | grey explaining text / the same | 0 px |
| First press of a pass, first review | 0 px | the same buttons | 0 px |
| "방금 확정" appears, first review | 0 px | the same buttons | 0 px |
| The closing box appears | 85.4 px down | the words "재검으로 온 이유" / the text of the reason | 0 px |
| First press of a pass, second check, 1366x668 | 55 px and 144 px up: the page scrolled the sentence into view | the sentence of the second press, or empty card / the same, or the line "방금 기록" | 0 px |
| Next photo, second check, 1366x668 | 55 px and 144 px down | text or empty card | 0 px |
| End of the second check, 1920x980 | the buttons leave | **the button "되돌리기"** / the line "방금 기록" | empty card / empty card |

The last row is the only case where another button came under the pointer: a second click on the last "합격" could have taken that answer back. At the end of the check nothing lies there now.

Where the first review shows the form for a photo that could not be processed, "불합격으로 마감" stands near the old place of "불합격으로 확정". It is off until a reason is typed, and it also records a reject.

## 2. The points

Lines are those of the head of the code. `low-window.spec` is `web/e2e/low-window.spec.ts`; each of its four tests runs at the six windows 1366x768, 1093x614, 911x512, 1920x1080, 1536x864 and 1280x720, each less 100 px of height for the bars of the browser. `guard.spec` is `web/e2e/review-claude-guard.spec.ts`.

### Point 1. A pass needs the whole photo area, a reject does not

`photoInView` (`useConfirmGate.ts:26`) puts 25 points on the photo's box. The outer ones now touch its four edges (6 px inside, because of the round corners). All 25 must be on the screen and uncovered, and the box must not leave the window. An enlarged photo is measured on the same box, so the whole area in which it is moved about must be visible. The time of 0.4 s starts when the last covered point becomes visible, and a pass that was already pressed is dropped when a part is covered before the button is released (`confirmGate.ts`, `whole`, `admit`, `stillShown`).

A reject is taken while only a part is visible. **My reading of "a reject is never held back": it is not held back by this rule.** It still needs a photo that has been drawn, at least one visible point of the 25, 0.4 s, and a released key, because three existing tests ask for that (for example "도우미 창이 사진을 완전히 가린 동안에는 확정 키를 받지 않는다").

Who counts as a reject: "불합격으로 확정" and its key F; closing a photo that could not be processed; in the second check "불합격", agreeing with a first reject and disagreeing with a first pass (`recordsReject`, `SecondInspectionCheck.tsx:55`). Disagreeing with a first reject takes that reject away and is treated like a pass. A review by kinds has no reject; every kind needs the whole photo. Every other caller is treated like a pass, so nobody gets the easier rule by forgetting to ask.

The sentence is "사진 전체가 화면에 보이지 않아 합격을 받지 않습니다. 창을 넓히거나 사진을 가린 창을 닫으십시오." (`messages.lowwindow.ts`). The approval card of the helper says the same with "승인" and asks to move the conversation.

Tests:

- one row of points behind the bar at the top, pass refused and reject taken: `guard.spec:113`;
- all points in view, pass taken; one corner covered, pass refused, reject open: `guard.spec:141`, at 910x512;
- an enlarged photo at 910x512: `guard.spec:172`;
- the same on the line review page, on a real team server: `web/e2e-team/line-review.spec.ts`;
- the order of events without a browser: four new tests in `confirmGate.test.ts`, one in `SecondInspectionCheck.test.ts`.

### Points 2 and 3. Everything in view, nothing moves

The verdict buttons stand at the **lower edge of the side column**, whose lower edge has a constant distance from the edge of the window. The text above them (file name, verdict, reason, settings, explanations) lies in one box, `.review-info`, which shrinks and scrolls. From the bottom up: buttons, form, marked areas, sentence of a second press or refusal, "방금 확정", text. So the reserved place of point 3 is the text box: a sentence or a line takes room from it and never from the buttons or the photo.

**I left the preferred shape, a bar over the whole width at the lower edge.** Height is what is missing in a low window, and such a bar would have taken about 60 px of height from the photo at every size. The side column has that room already, and its lower edge is as fixed as that of a bar.

The box of the photo has no least height any more in this layout (`--fit-floor: 0`, `useFitHeight.ts`). Its height is no longer rounded either: the rounding moved the buttons by up to 1 px between two photos.

The closing box lies over the upper part of the side column, on room that the text gives up. The photo does not move.

For photos with marked areas each area has one row, name on the left and its two buttons on the right, and the list comes before its explanation. The settlement form puts the reason and the button in one row when the window is lower than 800 px.

The most crowded column is that of a photo with marked areas and an earlier verdict. **My first version was wrong there:** at 1366x768 and 1280x720 at full height the line with the keys left 18 px and 8 px for the text, so the file name was cut and the automatic verdict and the reason were out of sight until a person scrolled. My earlier measurements were made at the heights less 100 px, where that line is hidden, and did not show it. Now the file name, the verdict and the reason are in view at all six windows, at full height and less 100 px; the one exception is 911x412, where the reason is reached by scrolling. While the page waits for a second press the file name and the verdict stay in view, at 911x412 only the file name.

Tests: `low-window.spec:77` (closure form, verdict buttons, one line against four lines of reason, second press, "방금 확정", both together, closing box; positions compared to the hundredth of a pixel), `:251` (marked areas; file name, verdict and reason at both heights, also with the second press waiting; and the way to a photo without them), `:304` (settlement with its second press, and a notice does not cover the form).

### Point 4. The second check

The same shape (`SecondInspectionCheck.tsx:416`, `:435`, `:485`): the question is first, the buttons with their sentences stay at the lower edge, the note field and the explanations follow the text and are reached by scrolling. Test: `low-window.spec:167`: early press refused with its sentence wholly in view (S205), second press, recorded line, end of the check.

### Point 5. Size of the photo's box

Width x height in px, measured with the helper closed. "Seen" is the part of the old height that was on the screen without scrolling.

| Window (less 100 px) | First review before | now | change of height / width | Second check before | now | change of height / width |
| --- | --- | --- | --- | --- | --- | --- |
| 1366x768 | 954x420 | 954x526.9 | **+106.9** / 0 | 954x449 | 954x535 | **+86** / 0 |
| 1093x614 | 681x300, seen 283 | 653x405 | +105 / −28 | 681x300 | 653x381 | +81 / −28 |
| 911x512 | 499x300, seen 181 | 471x303 | +3 / −28 | 499x300, seen 209 | 471x279 | −21 / −28 |
| 1920x1080 | 1508x732 | 1508x732.6 | **+0.6** / 0 | 1508x761 | 1508x761.2 | **+0.2** / 0 |
| 1536x864 | 1124x516 | 1124x516.6 | +0.6 / 0 | 1124x545 | 1124x545.2 | +0.2 / 0 |
| 1280x720 | 868x372 | 868x478.9 | +106.9 / 0 | 868x401 | 868x487 | +86 / 0 |

Measured again after the two merges: every value is the same.

It did not shrink at 1366x768 or at 1920x1080. In the two lowest windows the side column is 40 px wider, so that the buttons and sentences need fewer lines; the photo's box is 28 px narrower there. Only the second check at 911x512 has a lower box than before, and there 91 px of the old one were off the screen. A line under the head, such as the hold of automatic passes, costs 12 px in a high window and 44 px in the two lowest ones, because the line for the order is hidden there.

Verdict buttons are lower in the first review when the window is lower than 690 px: 46 px instead of 62, with name and key in one row.

## 3. Which parts give way, and where a person finds them

| Window height | Part | Where it is found |
| --- | --- | --- |
| every height | explanations beside the photo | in the same column, by scrolling |
| below 800 px | explaining sentence of the settlement and the hint under its reason | in a higher window |
| below 1000 px, only for a photo with marked areas | the line with the keys in the place of "방금 확정" | the button "?" at the top, and "? 모든 단축키" in the column |
| below 690 px | tabs "현황 · 검사 · 모델 · 기록" | on the list, one press on "목록으로" |
| below 690 px, for every photo | the line with the keys in the place of "방금 확정" | the button "?" at the top, and "? 모든 단축키" in the column |
| below 690 px | "검사 …에서 이어받음" behind the state of an area | the sentence about the earlier inspection in the same column, or a higher window |
| below 560 px | the line on the order of the photos | the tooltip of the position between "이전" and "다음" |
| below 560 px | the explaining words of the closing box; its title and button stay | in a higher window |
| below 560 px | the headings "찾은 영역별 확인" and "이견 정리" | in a higher window |

Warnings under the head, such as the hold of automatic passes, never give way.

## 4. Does anything of mine lie over the photo's box?

**No, at none of the six windows.** Buttons, sentences, "방금 확정", the refusal and the closing box all lie inside the side column. So nothing of mine carries `data-over-photo`, and the head does not carry it either. I put `data-keep-clear` on the two forms, so that a notice, which the stage already keeps off the photo, keeps off these forms too.

The helper is not mine. At 1093 px and below it lies over the photo; a pass is refused then, with the sentence.

## 5. Other pages that use the changed parts

- **Line review** (`LineReview.tsx`): the same place of the buttons at the lower edge, and the sentence above them. My first version broke this page (the buttons moved by 28 px and a sentence lay over the file name). I saw it in the pictures, corrected it, and `web/e2e-team/line-review.spec.ts` now compares the positions at 911x412.
- **A photo opened from the evidence of automatic passes**: looked at, right.
- **The read-only photo page** (`ProjectRoute.tsx`) has no verdict buttons. Its column scrolls as before, and the photo has the new height. Looked at on a temporary team server, right.
- **Narrow windows** (below 1061 px and higher than 600 px): photo and column stay one above the other. The verdict buttons now come directly under the photo; at 420x800 they are 171 px higher than before, at 1024x668 258 px. The size of the photo's box is unchanged.
- **Reviews by kinds**: looked at with 4 and 12 buttons. All 12 are in view at 1366x668. At 911x412 eight are in view and the group scrolls.
- **The box and area editors** use `useFitHeight` too. They do not set `--fit-floor`, so their height is calculated as before; their tests ran.

## 6. Existing tests that expect something else now

| Test | Expected before | Expects now | What it still protects |
| --- | --- | --- | --- |
| `review-state.spec.ts`, "한 장씩 확인에서 거꾸로 이동한 초점을 고정한 확정 단추가 가리지 않는다" | the fixed buttons at the upper edge of the column, the focused checkbox below them | the buttons at the lower edge, the focused checkbox wholly above them | the buttons never cover the focused control |
| `review-state.spec.ts`, "이전 판정 유지와 재검토 필요: …" | the button "영역 1 해제" below the verdict buttons | above them | both wholly in view, no overlap |
| `work-layout.spec.ts`, "한 장씩 확인: 사진, 확정 단추, 이전·다음 단추가 한 화면에 들어온다" | `.review-side` scrolls | `.review-info` inside it scrolls | the text can be read to its end with the buttons in view, and the next photo starts at the top |
| `review-claude-guard.spec.ts`, helper of all its tests | the photo is ready at once | it is scrolled into view first (at 420x800 a notice pushes 18 px of it below the window) | unchanged |

## 7. At the merge

Files that only my branch changes: `confirmGate.ts`, `useFitHeight.ts`, their tests, `messages.lowwindow.ts`, `low-window.spec.ts`. Changed on branches I am built on, by no waiting one that I know of: `useConfirmGate.ts`, `SettlePanel.tsx` (3 hunks: import, class and `data-keep-clear` of the form, the refusal sentence), `ArmedNote.tsx`, `SecondInspectionCheck.tsx`, `workscreen.css` (the block from "사진 칸은 왼쪽" to "편집기 이동 줄의"), `review-claude-guard.spec.ts`. `apply.css` is not touched.

**`ReviewMode.tsx`** (`rc-perf-1`, `rc-explain-1` with the two branches built on it, `ft-resultcounts-1`, `fx-smallrows-1`, `au-copy-1`, `fx-undokeys-1`). I ran a trial merge with each. My hunks: the import of the sentence; the third argument of `useConfirmGate` (`:447`); the wrapper `<div className="review-info">` from `:908` to `:1053`; the class `review-check` (`:1055`); the closure form (`:1063-1100`, reject and `data-keep-clear`); the verdict buttons (`:1123-1148`); the refusal sentence (`:1159`). **Two blocks that stood below the buttons moved up into the wrapper**: from the note on the confidence to the controls of the model's map, and from the link to the preview to the line "…더 보기". Git shows a change of another branch inside them as a conflict with an empty side of mine. Taking my side silently would lose that change:

- `fx-smallrows-1`: its `PhotoWindowLink` has to replace the `<a>` in the moved block.
- `rc-explain-1`: its line `otherPhoto={otherPhoto}` has to go into the moved `ExplanationControls`.
- `rc-perf-1` and `rc-explain-1`: in the closure form keep their `withoutPhoto` branch and my `guard.point(rowKey, { reject: true })`; keep their block `row.handled` beside `row.partCheck`.
- `ft-resultcounts-1`: only the imports conflict. Its closing box with the class `waiting` keeps its words in low windows; my rule hides the words only without that class. Its height should be looked at once, because the box has a fixed height of 188 px (64 px below 560 px) and scrolls beyond that.
- `au-copy-1` and `fx-undokeys-1`: no conflict in this file.

**`LineReview.tsx`** (`fx-linehard-1`, `ft-lineorig-1`, `au-copy-1`, `fx-winline-1`), changed with the coordinator's permission: `:18` import; `:156` third argument `'f'` of `useConfirmGate`; `:437` the condition under which a button is off; `:441-443` `{ reject: !pass }`; `:473` the sentence. The trial merge with `fx-winline-1` has two conflicts, and the base has the same two without me; the other three have none.

**`RunTimeline.tsx`** (`rc-astra-1`): `:3` import, `:794` the sentence; no conflict. **`review-state.spec.ts`** (`rc-admin-1`, `ft-resultcounts-1`, `au-copy-1`, `fx-startfolders-1`) and **`work-layout.spec.ts`** (`fx-startfolders-1`): no conflict. **`line-review.spec.ts`** in `web/e2e-team` (`ft-resultcounts-1`, `au-copy-1`): two inserted blocks, no conflict. **`SecondInspectionCheck.test.ts`** (`rc-explain-1`): one conflict in the imports, which the base has without me.

**The manual, `docs/manual/inspector.md` line 96, is wrong now** and waits for the merge, because many branches change that file. It says "사진 칸은 화면에 남은 높이를 채웁니다. 오른쪽 칸이 길면 그 안에서 아래로 내려 사유와 단추를 확인합니다. 키 목록은 `?`로 엽니다." Proposed: "사진 칸은 화면에 남은 높이를 채웁니다. 확정 단추는 오른쪽 칸의 아래 끝에 늘 보이고, 그 위의 설명이 길면 그 안에서 아래로 내려 읽습니다. 합격은 사진 칸 전체가 화면에 보일 때만 받습니다. 불합격은 사진의 일부만 보여도 받습니다. 키 목록은 `?`로 엽니다." In a window below 1061 px that is higher than 600 px the buttons are under the photo instead.

## 8. What ran

No check ran on the Mac.

**After the two merges**

| Where | What | Code | Result |
| --- | --- | --- | --- |
| Development server | browser specs `low-window`, `review-claude-guard`, `review-state`, `work-layout`, `second-check`, `stage`, `review-steady`, `viewer`, `crosscheck-*`, `adopt`, `evidence` | `62edce319` | 178 passed, 0 failed, 9 skipped (they only take pictures) |
| Development server | team server: `line-review`, `second-check`, `second-check-undo` | `62edce319` | 5 passed |
| Development server | `tsc`, `eslint` on the changed folders | `62edce319` | no error |
| Development server | all unit tests | `62edce319` | 2198 passed, 1 failed |
| Development server | all unit tests | `0a6bb6b46` | 2199 passed |
| Hosted, run 51488534816 | types, style check, unit tests, build | `0a6bb6b46` | passed |
| Hosted, run 51489079079 | browser specs `low-window`, `review-claude-guard`, `review-state`, `work-layout`, `second-check`, `stage`, `review-steady` | `0a6bb6b46` | 130 passed, 0 failed |

The one failure was `src/styles/hygiene.test.ts`: a class name of mine, `check-more`, had no style. It was there since my first commit, and I had only run the unit tests of `src/screens`, which do not contain this test. The name is removed; that is the whole difference between the two commits. The merges bring server files of the second check; I changed none and ran no server tests.

**Before the merges**

**Hosted, all browser specs on the fake adapter, commit `5705ba642`, run 51459815443: 573 passed, 2 failed, 53 skipped.**

- `review-state.spec.ts :: 한 장씩 확인에서 거꾸로 이동한 초점을 고정한 확정 단추가 가리지 않는다`: **mine.** The focused checkbox was cut by a fraction of a pixel at the edge of the scrolling text. It passed on the development server, whose fonts give other heights. Looking for the cause led to the crowded column described under points 2 and 3. Both are corrected in `80897a45d`. It passes on the hosted machines since then (run 51489079079).
- `training-state.spec.ts :: 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`: not from this branch. The report of `fx-stage-1` names the same failure on the older commit `b7b1ccc33`. It passes on the development server.

**Development server:**

| What | Code | Result |
| --- | --- | --- |
| `low-window`, `review-state`, `work-layout` | `80897a45d` | 48 passed |
| team server: `second-check-undo` | `80897a45d` | 1 passed |
| `tsc`, `eslint` on the changed folders | `80897a45d` | no error |
| `low-window`, `review-state`, `work-layout`, `second-check`, `review-claude-guard`, `review-steady`, `stage`, `training-state`, `crosscheck-*`, `adopt` | a state shortly before `80897a45d` | 144 passed, 7 failed |
| team server: `line-review`, `second-check`, `second-check-undo` | the same state | 5 passed |
| unit tests of `src/screens` | before `5705ba642` | 353 passed |

Of the 7 failures six were one mistake in my new test, which waited for the sentence of the second press to go away by itself; it stays. The seventh was `review-state.spec.ts :: 이전 판정 유지와 재검토 필요: …`: I had hidden the number of the earlier inspection at 720 px of height, where that test expects it. It is shown there again. All seven are in the 48 that pass now.

## 9. What I looked at

After the merges I made the pictures again at the six windows and viewed three at full size: second press at 1366x768, marked areas at 1920x1080, second check at 1366x768. They are right.

Pictures on the development server, with the invented data, at the six windows: first review (ordinary photo, form for a photo that could not be processed, second press, "방금 확정", closing box, marked areas with a reason of four lines, settlement and its second press) and second check (first photo, recorded line). At 1366x768 and 1920x1080 I viewed pictures of the first review and the second check at full size. The line review I looked at on a temporary team server with photos made by the test.

## 10. Left open

- **Many marked areas.** Two areas are wholly in view at every window. By calculation three fit at 1366x768 when their states need two lines; beyond that the list of areas scrolls. The same holds for more than eight kinds at 911x412.
- **Narrow windows that are not among the six** need scrolling in some cases before the whole photo is in view, for example a phone in upright position with a notice above the photo. The page says why the pass is refused.
- **Settlement on the line review page in a low window**: the form is reached by scrolling the column; its verdict buttons stay in view. I did not look at this case.
- **Whether a pass should be allowed at the size the photo has in a low window** was not my task (S110, S210).

**Left for later:** the entry `notInView` in `web/src/messages.review.ts` ("사진의 절반 이상이 보여야 …") has no user any more and can be removed. I left the file alone because many branches change it.

`CONTRIBUTING.md` was followed. The file `AGENTS.md` named in the task is not in this tree.
