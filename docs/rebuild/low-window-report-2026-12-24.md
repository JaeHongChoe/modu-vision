# Report: the whole photo and the verdict buttons in view together (branch `fx-lowwindow-1`, 2026-12-24)

Rows S169, S166, S205, S219, S236, S237 and the room for S170. Base: `fx-secondcheck-1` at `483f32f8d` with `fx-stage-1` at `7991e488d` merged into it (`6685ce68d`); "before" below means that merge. After my work both branches were merged again, each with a merge commit of its own and without a conflict: the stage at `fafbafe41`, then the second check at `4c1eb8729`. The first review sent `52e7a9cae` back for one point (section 1). The second round ended at the code `8a9405dee`. The third round gives the whole class one rule in the gate (section 11); its code is `839be065d`, and this report follows it. Line numbers in sections 2 and 7 are those of `8a9405dee` unless section 11 is named.

A person who passes a part must have had the whole photo in front of them, and the button they press must not move under their hand. Before this branch a pass was taken while half of the photo was off the screen, in a window of 911x412 the verdict buttons were not on the screen at all, and the buttons moved when the text above them had another number of lines.

## 1. What lay under the old place of each verdict button

**Between two ordinary photos no other verdict's button ever came under a resting pointer.** "합격" and "불합격" stand beside each other and moved only up and down, so the fault of the first priority did not happen in any move I could produce. A second press on the same spot could miss the button or hit text; it could not give the opposite verdict.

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

The last row is the only case in this table where another button came under the pointer: a second click on the last "합격" could have taken that answer back. At the end of the check nothing lies there now.

**This branch itself brought the fault of S166 in, and the examiner found it (R1).** The table compares only the two verdict buttons with each other. I did not ask what other buttons do in the states without them, and I had measured only the heights less 100 px. At `52e7a9cae`:

- **"불합격으로 마감"** (closing a photo that could not be processed) lay on the place where the next photo has "합격으로 확정", in every window higher than 800 px. The examiner pressed it: two more presses on the same spot recorded the next photo as passed, and a photo the model holds for good needs one. That is a wrong verdict by pressing the same place again, priority 1. My report said only that the button stands near the old place of "불합격으로 확정". By reading, the places did not coincide before this branch moved the verdict buttons to the lower edge.
- **"확정 되돌리기" of a photo that is already closed** lay there too, at all 17 windows with the column beside the photo, low ones included. Such a photo has neither verdict buttons nor the closing form, so its undo came down to the lower edge. The new test found this one.
- **In the stacked layout** (1000x900 and 820x1180) "불합격으로 마감" did not touch the place of the pass, but "확정 되돌리기" and "다른 의견으로 기록" of a closed photo overlapped it by 3.5 px.
- **"이견 정리 기록"** never lay on that place. But for a closed photo with a disagreement both forms are open, and in some windows higher than 800 px the settlement form was squeezed until its button could be reached only by scrolling. That was against point 2.

Now "불합격으로 마감" stands at the right, over "불합격으로 확정", at every height and also in the stacked layout. A closed photo keeps the place of the verdict buttons empty. The settlement form has its reason and button in one row in windows up to 1100 px high.

**The test for the whole class** is `low-window.spec:450`, `:516` and `:569`. It takes the place of "합격으로 확정" on an ordinary photo and then collects **every** button of the side column and of the closing box, not a list of names, so that a later button is included. None may touch that place unless it gives a pass itself. States: closing form; after closing, with and without the line "방금 확정"; a closed photo opened again; a rejected photo opened again; the closing box; a photo confirmed by another person and its second press; the settlement with each choice and after it; marked areas; 4 and 12 kinds. Windows: the six at full height and less 100 px, 1440x900, 1600x900, 1366x801, and stacked 1000x900 and 820x1180.

With the page of `52e7a9cae` the test fails:

- `:450` for "불합격으로 마감" at the four windows of the examiner's table (1920x1080, 1920x980, 1536x864, 1366x801) and at 1440x900 and 1600x900, with the same boxes, and for the undo of a closed photo at all 17 windows beside the photo;
- `:516` because the settlement button is out of sight in at least one window (the test stopped at the first). The two stacked windows showed only after that was repaired.

## 2. The points

Lines are those of the head of the code. `low-window.spec` is `web/e2e/low-window.spec.ts`; each of its first four tests runs at the six windows 1366x768, 1093x614, 911x512, 1920x1080, 1536x864 and 1280x720, each less 100 px of height for the bars of the browser. `guard.spec` is `web/e2e/review-claude-guard.spec.ts`.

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

For photos with marked areas each area has one row, name on the left and its two buttons on the right, and the list comes before its explanation. The settlement form puts the reason and the button in one row up to 1100 px of height, the closing form at every height.

The most crowded column is that of a photo with marked areas and an earlier verdict. **My first version was wrong there:** at 1366x768 and 1280x720 at full height the line with the keys left 18 px and 8 px for the text, so the file name was cut and the automatic verdict and the reason were out of sight until a person scrolled. My earlier measurements were made at the heights less 100 px, where that line is hidden, and did not show it. Now the file name, the verdict and the reason are in view at all six windows, at full height and less 100 px; the one exception is 911x412, where the reason is reached by scrolling. While the page waits for a second press the file name and the verdict stay in view, at 911x412 only the file name.

Still cut there: the line "처음 재검한 이유" of such a photo, at 1366x768 in the middle of its first line and at 1366x668 at its last line. It is reached by scrolling. What the test reads is the sentence about the earlier inspection above it.

Tests: `low-window.spec:77` (closure form, verdict buttons, one line against four lines of reason, second press, "방금 확정", both together, closing box; positions compared to the hundredth of a pixel), `:251` (marked areas; file name, verdict and reason at both heights, also with the second press waiting; and the way to a photo without them), `:304` (settlement with its second press, at both heights together with the closing form, and a notice does not cover the form).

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
| up to 1100 px | explaining sentence of the settlement and the hint under its reason | in a higher window |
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

The helper is not mine. Below 1180 px it brings a dimming layer over the whole page, so no point of the photo can be reached: **the pass and the reject are both refused** (measured by the examiner at 1093x514 and 911x412). That is right as it is and was so before; closing the helper ends it. From 1280 px on it stands beside the photo and both work.

## 5. Other pages that use the changed parts

- **Line review** (`LineReview.tsx`): the same place of the buttons at the lower edge, and the sentence above them. My first version broke this page (the buttons moved by 28 px and a sentence lay over the file name). I saw it in the pictures, corrected it, and `web/e2e-team/line-review.spec.ts` now compares the positions at 911x412.
- **A photo opened from the evidence of automatic passes**: looked at, right.
- **The read-only photo page** (`ProjectRoute.tsx`) has no verdict buttons. Its column scrolls as before, and the photo has the new height. Looked at on a temporary team server, right.
- **Narrow windows** (below 1061 px and higher than 600 px): photo and column stay one above the other. The verdict buttons now come directly under the photo; at 420x800 they are 171 px higher than before, at 1024x668 258 px. The size of the photo's box is unchanged.
- **Reviews by kinds**: looked at with 4 and 12 buttons. All 12 are in view at 1366x668. At 911x412 eight are in view and the group scrolls. What the new test found with 4 and 12 kinds: no other button touches the place of the pass. It measures the group in the shape of a review by kinds on an ordinary photo, because the invented data had no such review that could be run. The invented data have one now (`?review=kinds-4`, `kinds-12`), which section 11 uses. Three things this test does not forbid:
  - With 12 kinds at 911x412 the group started at its top on every photo, so after scrolling the same spot was another kind (F1 of the examiner). Pressed and seen in the third round: the offset went from 108 px to 0. **Repaired**, section 11.
  - With 12 kinds the rows are squeezed at some heights: at 1366x768 they touch, and at 1536x864 two neighbours overlap by 3 px where one name needs two lines.
  - **In a review by kinds "불합격으로 마감" lies on one of the kinds**, because the kinds fill the whole width. A second press on the spot could then record that kind for the next photo. Pressed in the third round. **The button still lies there; the press is not taken**, section 11.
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

**From the examiner's trial merges with the heads of now:**

- `fx-stagepages-1`: conflicts in `useConfirmGate.ts` (import), `ReviewMode.tsx` (the moved block) and `SecondInspectionCheck.tsx` (the whole block of answers). Its side has the old condition without `{ reject }`; taking it would hold rejects back. Keep my block and carry its `passNotice` text into it.
- `rc-explain-1` and the two branches on it: beside what stands above, conflicts in the preload, in the map and `imageSrc`, in `decidedLine`, in `SecondInspectionCheck.test.ts` and in `SecondCheckNotice.tsx`.
- `fx-undokeys-1`: no conflict, but its `photoSeen` and `undoWaits` (`ReviewMode.tsx:509` and `:511` there) read `confirmGate.open`, which means the **whole** photo with my branch. An undo that waits for the photo would then wait while a part is hidden, and the sentence would speak of a pass. **Rule, decided by the coordinator: an undo asks the strict question only when what it lets stand is a pass; otherwise it asks the question of a reject (a part in view). A refused undo gets a sentence of its own.** The builder or that branch's author builds it at the merge. Run `low-window.spec` after that merge, because the branch changes `SettlePanel`.
- **A trap without a conflict:** a new child of `.review-side` outside `.review-info` does not shrink and pushes the buttons out of the column in a low window. New text belongs into `.review-info`.
- A new button in the side column is checked by `low-window.spec:450`, `:516` and `:569` only in the states these tests open. A new state needs a line there.

**The manual, `docs/manual/inspector.md` line 96, is wrong now** and waits for the merge, because many branches change that file. It says "사진 칸은 화면에 남은 높이를 채웁니다. 오른쪽 칸이 길면 그 안에서 아래로 내려 사유와 단추를 확인합니다. 키 목록은 `?`로 엽니다." Proposed: "사진 칸은 화면에 남은 높이를 채웁니다. 확정 단추는 오른쪽 칸의 아래 끝에 늘 보이고, 그 위의 설명이 길면 그 안에서 아래로 내려 읽습니다. 합격은 사진 칸 전체가 화면에 보일 때만 받습니다. 불합격은 사진의 일부만 보여도 받습니다. 키 목록은 `?`로 엽니다." In a window below 1061 px that is higher than 600 px the buttons are under the photo instead.

**The third round** (the rule of section 11) has its merge notes in section 11, under "For the merges".

## 8. What ran

No check ran on the Mac.

**After the first review (R1)**

| Where | What | Code | Result |
| --- | --- | --- | --- |
| Hosted, run 51497618620 | types, style check, unit tests, build | `8a9405dee` | passed |
| Hosted, run 51498237869 | browser specs `low-window`, `review-claude-guard`, `review-state`, `work-layout`, `second-check`, `review-steady` | `8a9405dee` | 80 passed, 0 failed |
| Development server | `low-window`, with `tsc` and `eslint` | `8a9405dee` | 27 passed, no error |
| Development server | team server: `line-review` | `8a9405dee` | 1 passed |
| Development server | `low-window`, `review-claude-guard`, `review-state`, `work-layout`, `second-check`, `review-steady` | shortly before: the settlement form still compact only up to 1000 px | 80 passed |
| Development server | all unit tests; team server: `second-check-undo` | the same state | 2199 passed; 1 passed |
| Development server | the new test against the page of `52e7a9cae` | test only | 2 of 3 fail, as section 1 says; the one on kinds passes |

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

Run 51454747330 (all browser specs) was cancelled by a newer run: 268 passed, 4 failed, 2 errors up to then. The run below replaced it.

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

After the repair of R1, at full size: the closing form at 1920x1080, 1366x801, 1366x768 and stacked 1000x900; a closed photo at 1366x801 and 1000x900; the settlement together with the closing form at 1366x801. They are right. A closed photo shows an empty strip where the verdict buttons would be; that is intended.

After the merges I made the pictures again at the six windows and viewed three at full size: second press at 1366x768, marked areas at 1920x1080, second check at 1366x768. They are right.

Pictures on the development server, with the invented data, at the six windows: first review (ordinary photo, form for a photo that could not be processed, second press, "방금 확정", closing box, marked areas with a reason of four lines, settlement and its second press) and second check (first photo, recorded line). At 1366x768 and 1920x1080 I viewed pictures of the first review and the second check at full size. The line review I looked at on a temporary team server with photos made by the test.

## 10. Left open

- **Many marked areas.** Two areas are wholly in view at every window. By calculation three fit at 1366x768 when their states need two lines; beyond that the list of areas scrolls. The same holds for more than eight kinds at 911x412.
- **Narrow windows that are not among the six** need scrolling in some cases before the whole photo is in view, for example a phone in upright position with a notice above the photo. The page says why the pass is refused.
- **Settlement on the line review page in a low window**: the form is reached by scrolling the column; its verdict buttons stay in view. I did not look at this case.
- **Whether a pass should be allowed at the size the photo has in a low window** was not my task (S110, S210).

**Left for later:** the entry `notInView` in `web/src/messages.review.ts` ("사진의 절반 이상이 보여야 …") has no user any more and can be removed. I left the file alone because many branches change it.

`CONTRIBUTING.md` was followed. The file `AGENTS.md` named in the task is not in this tree.

## 11. Third round: a press at the place of the last recorded act

### The rule as built

A press with the pointer on a control that records or takes back is not taken when all three hold:

1. the last act recorded or taken back in this window was made with the pointer;
2. the pointer has not left the place of that press: a mouse or a pen has not been more than 8 px away since then, a touch lies within 24 px of it;
3. the control is another act.

With a mouse or a pen only a move ends it, never time and never the number of presses; having been away once is enough, also when the pointer comes back. With touch the press is taken once the sentence has stood in view for `QUESTION_READ_MS`; "in view" is measured in the browser (`IntersectionObserver`), so a sentence below the edge of the window does not count. Keys, Enter on a button and presses of assistive technology have no place and are taken. A press that only arms a button does not count as an act.

It lives in `confirmGate.ts` (`LastAct`, without React) and `useConfirmGate.ts` (one instance for the window, because every photo and page has a gate of its own). `confirmButtonHandlers` now requires the name of the act by its type, so a new verdict button cannot forget it. Other controls ask `takes(act)`. The page calls `acted(act)` where it sends the record.

- **`QUESTION_READ_MS`** is not in the tree I am built on. It exists on `fx-labeledit-1` (`web/src/components/useReducedPhoto.tsx:12`, 1000 ms). I defined it with the same value beside `MIN_DWELL_MS`; the two must become one at the merge.
- **An act counts when it is sent**, not when the server has answered. If the server refuses, the place still belongs to that act until the pointer moves.
- **A touch that was taken after the wait** makes the place free for that control. Otherwise the second press of a pass that asks twice would be refused again, without end.
- **A refused press takes back the armed state** of a pass. Otherwise the armed pass would wait behind another sentence.
- **Agreement** ("동의") is one act by the name of the control, as the task lists it, although it stands for a pass on one photo and a reject on the next. Three agreements in a row stay fast. Whether that should differ is a decision, not a fault I can prove.

The sentences are in `messages.lowwindow.ts`. For touch the sentence does not speak of moving the pointer: "… 단추를 확인한 뒤 다시 누르십시오." The approval card speaks of the request: "방금 누른 단추와 다른 단추가 …".

### The five pages

| Page | Has the rule | Controls | Where the sentence stands |
| --- | --- | --- | --- |
| First review (`ReviewMode.tsx`, `CarryPanel.tsx`) | yes | both verdicts, every kind, "불합격으로 마감", "확정 되돌리기" and "다른 의견으로 기록" at both places, confirming and dismissing a marked area | `.decide-status` |
| Second check (`SecondInspectionCheck.tsx`) | yes | both answers in both forms, "되돌리기" | `.check-status`; at the end of the check below the line of the last answer |
| Settlement (`SettlePanel.tsx`) | yes | settling as pass and as reject, "이견 정리 되돌리기" | `.decide-status` of the page it stands on |
| Line review (`LineReview.tsx`) | yes | both verdicts, "확정 되돌리기", the settlement | `.decide-status` |
| Assistant's timeline (`RunTimeline.tsx`) | yes | approving and rejecting a request. Two approvals that record different verdicts are different acts; approvals of requests without a verdict are the same act | below the two buttons |

Buttons that record no verdict and take none back are not part of it: next photo, close, "맡기 해제", to today.

**F1**: the group of kinds keeps its scroll offset from photo to photo and across a photo without kinds, while the list of kinds is the same.

### Tests

- **Unit**, `confirmGate.test.ts`, 9 new: all three conditions refuse, five times and minutes apart, for mouse and pen; any two of them do not; a move of 8 px does not end it, 9 px does, also after coming back; a drag; keys and assistive technology; arming; touch before and after the reading time, with the sentence out of view in between, and 24 against 25 px.
- **Browser**, `web/e2e/same-place.spec.ts`, 11 tests, new:
  - closing with "불합격으로 마감" put back over the pass, four more presses a second apart, at 1366x668 and 1920x980: no verdict, the sentence each time, no button moves, 8 px is still the same place, after 30 px the pass is taken;
  - the same reject on three photos without moving: three records;
  - after an undo a verdict at its place is refused, and the key `F` is taken;
  - the second check with the two answers exchanged, at both sizes;
  - settling at the place where a different opinion was recorded, as pass and as reject;
  - a review by four kinds: closing, then the same spot, without any added style;
  - a review by twelve kinds at 911x412: the same spot is the same kind on three photos and after a photo without kinds;
  - touch: refused, refused again at once, taken after the reading time; elsewhere taken at once;
  - the approval card, with the sentence wholly in view.
- **Team server**, `web/e2e-team/line-review.spec.ts`: one inserted block, the undo put over the verdict just pressed.
- `low-window.spec:450`, `:516` and `:569` are unchanged.

**Seen to fail on the code before this round** (`d57874340`, with only the invented review by kinds and the sentences copied in): 10 of the 11 fail; the one that passes is the fast way. In the closing test the four presses recorded the next photo: "No. 20 · 합격으로 확정해 서버에 기록했습니다.", at both sizes. In the twelve kinds the offset is 0 instead of 108. The settlement test first failed there at a mistake of its own; corrected and run again on the old code, it fails for the missing refusal.

### What ran

Nothing ran on the Mac. `839be065d` differs from `42fe522f6` only in the approval card's sentence (scrolled into view) and its test.

| Where | What | Code | Result |
| --- | --- | --- | --- |
| Hosted, run 51504181605 | browser specs `low-window`, `review-claude-guard`, `review-state`, `work-layout`, `second-check`, `review-steady`, `same-place` | `839be065d` | 91 passed, 0 failed |
| Hosted, run 51505913910 | types, style check, unit tests, build | `839be065d` | passed |
| Hosted, run 51506457798 | real backend: `line-confirm-click`, `line-review`, `operation`, `review-pace`, `review-state`, `viewer`, `work-layout` | `839be065d` | 19 passed, 0 failed |
| Development server | team server: `line-review`, `second-check`, `second-check-undo`, `review-claude-guard` | `839be065d` | 6 passed |
| Development server | `same-place`, `assistant-local`; all unit tests; `tsc`, `eslint` | the content of `839be065d` | 21 passed; 2208 passed; no error |
| Development server | `low-window`, `same-place`, `second-check`, `review-state` | `42fe522f6` | 56 passed |
| Development server | 27 other browser specs, among them every other one that presses a verdict or opens the photo-by-photo review except `manual-capture`, which was not run | `42fe522f6` | 267 passed, 0 failed, 18 skipped |
| Hosted, run 51502003054 | types, style check, unit tests, build | `42fe522f6` | passed |

The full hosted browser run was not repeated in this round. The review by kinds in the browser tests uses the invented data, not the real backend.

### What I looked at

The sentence at full size at 1366x768 and 1920x1080 in the first review and in the second check, and the side column at 1366x668 and 911x412. It is wholly in view, three lines (two at 911x412), above the line of the last record. A script compared the boxes of all buttons of the column before and after the refusal at 1366x768, 1366x668, 1920x1080, 1920x980 and 911x412: none moves. In the stacked layout (1000x900) the verdict buttons stay, and what is below the sentence moves down: "확정 되돌리기" by 28 px, in the second check "되돌리기" by 32 px. The other refusals there do the same. I also looked at the line review at 820x700 with the undo laid over the verdict: right. On the approval card the picture showed that the sentence can lie below the edge of the assistant's panel. It is now scrolled into view there, which can move the card's buttons by the height of the sentence; the test checks that it is wholly in view, and I did not take that picture again.

### For the merges

**Lines of `useConfirmGate.ts` to keep** (at `839be065d`): the instance and its four listeners with `acted`, `kindAct` and `placeNoteShown` (`:21-42`), `PointedPress` (`:83-86`), the state `refused` (`:107`) and its reset when the photo changes, `takes` (`:213`), `takes(kind.act)` in `point` (`:234`), clearing it in `press`, `refused` and `takes` in the returned object (`:248-256`), and `kind: PointedPress` without a question mark in `confirmButtonHandlers` (`:308`). If a merge makes `kind` optional again, a button without the rule passes the type check.

**Trial merges with today's heads:** `fx-stagepages-1` conflicts in `useConfirmGate.ts` (import), `ReviewMode.tsx`, `SecondInspectionCheck.tsx` and `LineReview.tsx`; `fx-undokeys-1` (`0cd99977f`) in `ReviewMode.tsx` and `SecondInspectionCheck.tsx`; `fx-labeledit-1` in no file.

- **`fx-undokeys-1`.** The two protect against different things and both are needed. `onePress` drops the second click of a double click and a held Enter; its `undoWaits` and `closedUntil` wait for the photo after an undo. Neither knows the place, and this rule knows no time. In `ReviewMode.tsx` both undo buttons become `{...onePress(() => pressUndo(row))}` and `{...onePress(() => pressUndo(last.row))}`. In its new `undoOrDispute` the line `acted(undoAct(target))` goes after `if (!undo(target)) return false;`, not on the ways that return earlier (waiting, arming). The key `Z` goes on calling `undoOrDispute` directly. An undo there opens the photo it was for, so its verdict buttons can come under the pointer: that is the case the rule refuses.
- **`fx-stagepages-1`.** The first press that `useSeenPass` answers with `ask: true` records nothing: `acted` belongs after that return, directly before `record(…, pressed.seen)`, `save.mutate` and `onSettle`. The second press of the same button is the same act and is taken. `passNotice` keeps its place; `<PlaceNote>` stands before it as the first child of `.decide-status`. The effect that disarms on `refused` has to stay, or the sentence of the armed pass and this one stand together.
- **`fx-labeledit-1`.** Merges without a conflict and then holds `QUESTION_READ_MS` twice. Let `useReducedPhoto.tsx` import it from `confirmGate.ts`, as it does with `MIN_DWELL_MS`.
- **`rc-perf-1`, `rc-explain-1`**, closure form: keep `guard.point(rowKey, { reject: true, act: 'closure' })` and `acted('closure')`.
- A new control that records or takes back a verdict needs `takes` and `acted`. For buttons that do not use `confirmButtonHandlers` nothing forces this.

My hunks in the callers: `ReviewMode.tsx` `:91-116`, `:223`, `:434`, `:477-484`, `:562`, `:1101-1103`, `:1125`, `:1185`, `:1196`, `:1246`, `:1273`, `:1347`, `:1378`; `CarryPanel.tsx` `:76-112`; `SettlePanel.tsx` `:35-46`, `:96-142`, `:205-241`, `:293`; `LineReview.tsx` `:30`, `:159-191`, `:447-457`, `:516`; `SecondInspectionCheck.tsx` `:141-144`, `:291-304`, `:373-401`, `:464-486`; `RunTimeline.tsx` `:672`, `:704`, `:805-829`. In `workscreen.css` the block on `.place-note`. In the invented data `inspection.ts` and `index.ts` (`?review=kinds-N`); without that word nothing changes.
