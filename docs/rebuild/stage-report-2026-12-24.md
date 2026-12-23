# Report: the photo stage of the review (branch `fx-stage-1`, 2026-12-24)

**Head of the code: `7991e488d`**, on top of `d07536ddf`. The first round ended at `b7d5b5cb3`. An examiner sent it back because two values could say "seen" for something that was not on the screen. The second round (`a56c2d609`) corrects that. The third round closes five narrower ways the examiner still found; it has its own section, "Third round". The points below describe the state after it. What ran in each round is in the section "What ran".

The photo stage (`ZoomStage`) is the part of the screen that shows one photo with its zoom, its brightness and its small overview. The notices are the dark boxes that say "recorded" or "undone". This branch changes only these two parts. A person who confirms a pass now sees each photo as it was taken, no notice and no overview lies on the place they look at, and the stage can say how large and how much of the photo was on the screen.

**When a pass is allowed has not changed.** The pages that take a verdict are not changed either. They get points 1 to 4, 7 and 8 without a change of their own. The values and functions of points 5 and 6 are ready, but no page asks for them yet; the section "What the page has to do" says where they go.

Line numbers are those of the head of the code. `stage.spec` is `web/e2e/stage.spec.ts`. Its first group opens the real review page on the fake adapter. Its second group opens a small test page (`web/e2e/stage-bench.tsx`) with the real stage, the real notices and the real styles.

## The points

### 1. Brightness and contrast start at the original with every photo (S121)

The setting belongs to one photo and is put back while the next photo is being drawn, so the new photo is never painted once with the old brightness (`web/src/components/ZoomStage.tsx:246-250`). The store that kept the setting per screen is gone. Going back to a photo also starts at the original. The panel with the sliders stays open if it was open.

Tests: `stage.spec:183` (300 % is gone on the next photo and on the way back, real review page), `stage.spec:275` (the same on the test page, and the value `adjusted`), `web/e2e/viewer.spec.ts:162` (the box editor).

**An existing test expects something else now.** `web/e2e/viewer.spec.ts:162` had the title "... 사진을 넘겨도 유지되고 원래대로 돌린다". It pressed `]` and expected the text "보기 조정 중 · 밝기 160% · 대비 140%" on the next photo. It now has the title "... 원래대로 돌리고 사진을 넘기면 남지 않는다", and after `]` and after `[` it expects no filter on the photo and no text "보기 조정 중". The decision S121 asks for this change. The check of the button "원래대로" is kept.

### 2. A slider never keeps the keyboard (S197)

When the mouse lets go of a slider, the keyboard goes back to the photo. A key the slider does not use itself goes to the page at once, also when the slider was reached with the Tab key (`ZoomStage.tsx:1046-1071`). Arrow keys, Home, End, Page Up and Page Down stay with the slider while it is being used by keyboard; otherwise it could not be moved without a mouse.

Tests: `stage.spec:200` (F directly after the slider records the reject), `stage.spec:292`.

### 3a. A notice lies beside the photo

`noticeSpot` in `web/src/components/Toast.tsx:75-121` chooses the place. The usual place at the bottom right stays if it covers no photo. Otherwise the notice goes into the column to the right of the photo, then to the left, then above, then below. It also keeps off the confirm buttons. If nothing is free, it takes the place that covers the least of the photo. It is placed again when the text, the photo or the window changes size and when something scrolls (`Toast.tsx:192-241`).

A page without a photo stage gets the same place as before. A page can protect another photo with the attribute `data-photo-box` and another control with `data-keep-clear`.

Tests: `stage.spec:239` (real review page, at 1366x768 and 1920x1080, a short and the widest notice, no overlap with the photo box or the buttons), `stage.spec:500` (test page), `web/src/components/Toast.test.ts`.

### 3b. The overview moves out of the way (S130, S110)

The overview stays in view while the photo is enlarged and cannot be closed. It leaves a corner when the edge of the photo comes so near that the part under the overview could not be moved out from under it (`web/src/domain/stageView.ts:226-254`). When all corners are equally good or bad it stays where it is. It is no longer hidden in narrow windows.

Tests: `stage.spec:343`, and "전체 사진 그림의 모서리" in `web/src/domain/stageView.test.ts:182-261`. One of these proves that no place of the photo is covered in every view.

**In the labelling editors (S266).** A walk through the labelling tools found that the overview hid the lower right corner of the photo in the box editor and the area editor at every enlargement, and that the photo could not be moved out from under it. The cause was in the stage: the overview was fixed to the lower right. It now leaves the corner there too, at every enlargement, however little the photo can move. When I checked this, a tolerance I had added the same day could have kept the overview in its corner just above the fitted size, where the photo moves by only a few pixels. I removed it.

I checked it with a photo of 5,000x4,000 pixels at 1366x768 on a real backend, in the box editor of a detection project and the area editor of a segmentation project. A script went through every step of the "확대" button up to 3,200 % and one scale just above fitted, 18 scales in the box editor and 19 in the area editor. At each it moved the photo to all four corners. **Every corner of the photo came into view, clear of the overview.** The editor files are not changed.

Two limits: the overview still covers a part of the photo at any moment, so a person has to move the photo to see what is under it. And in the area editor the short hint about a tool lies on the lower part of the photo while it is shown; I did not check corners against that hint.

Tests: `stage.spec:1006` (box editor) and `stage.spec:1014` (area editor), with the sample photos; `web/src/domain/stageView.test.ts:221` for all corners, four photo sizes and three window sizes.

### 4. Every photo opens fitted, and the last place comes back only when asked

The stage remembers the last scale and place a person chose, per screen name (`adjustScope`), until the page is reloaded (`ZoomStage.tsx:37-41`, `268-283`). `backToLast()` or the key **L** goes there (`ZoomStage.tsx:420-428`). On a photo of another size the place is the same fraction of width and height. Steps of the tour of point 5 are not remembered as a place.

Two exceptions are kept on purpose. The box editor and its assist tool show the same photo in two stages, and the zoom goes from one to the other. The panel for made-up defects opens enlarged on the area the person has just asked for.

Tests: `stage.spec:212` (real review page), `stage.spec:315`.

### 5. Functions and keys

| Function | Key | What it does |
|---|---|---|
| `goTo(scale, area?)` | **G**, only when the page gives `needed` | Goes to the scale, with the area in the middle, or the middle of the photo. Returns `false` when the size of the original is not known. |
| `backToLast()` | **L** | Goes to the last scale and place. Returns `false` when there is none. |
| `nextPart()` | **N** | Shows the next part at the present scale in reading order. After the last part it returns to the fitted view. Returns `'part'`, `'fitted'` or `'none'` (the photo is not enlarged). |
| `fit()` | **0** (as before) | Fitted view. |
| `retryOriginal()` | none; the button "다시 받기" | Asks again for every part of this photo's original that did not arrive, wherever the view is. Returns whether there was anything to ask. |

The code is in `ZoomStage.tsx:404-450` and `646-692`, the parts in `stageView.ts:310-340`. The keys work only in stages for looking, not in the editors, where letters belong to the editor. Holding a key down does nothing more than one press, because parts would otherwise fly past unseen. They work with the Korean keyboard switched on.

Neighbouring parts overlap by a few per cent, and side by side by the width of the overview, so that what lies under the overview in one part is free in another. The overview shades quietly what has been on the screen at the present size or larger.

Tests: `stage.spec:333` (G), `stage.spec:382` (N visits the whole photo, ends fitted, 100 %), `stageView.test.ts:140-180` (90 combinations of photo, window and scale).

### 6. One object with the values

`StageValues` (`stageView.ts:353-380`) is made by the pure function `stageValues` (`stageView.ts:382-422`). A page reads it with `stage.current.values()`.

| Value | Meaning |
|---|---|
| `fittedScaleBrowserPixels`, `scaleBrowserPixels`, `largestScaleBrowserPixels` | Browser pixels for one pixel of the original: fitted, now, and the largest used on this photo. Below a browser zoom of 100 % they are lowered by the ratio (see "Third round", point 4). `null` when the size of the original is not known. |
| `timesFitted`, `enlarged` | Known even without the size of the original. |
| `shareSeenAtThisScale` | 0 to 1, the share of the photo that was on the screen for 0.4 s at the present scale or larger. |
| `shareSeenAtAskedScale` | The same for the scale asked for in `values(scale)` or `needed`. `null` when none was asked for or the size is not known. |
| `partNeverSeenAtThisScale` | The photo is enlarged now and some part was never on the screen at this size. |
| `adjusted`, `adjust` | Whether brightness or contrast is changed, and to what. |
| `originalNotSeen` | `null`, `'not-loaded'`, `'size-unknown'` or `'preview-only'`. |
| `window` | Size of the browser window. |
| `devicePixelRatio` | Pixels of the monitor for one browser pixel, at this moment. |

The share is measured on a grid of at most 200 cells along the long side. A cell counts only when all of it was visible. The share is exactly 1 only when no cell is missing.

The stage does not draw boxes or masks itself; the page hands them in. So "a fill overlay is on" is **not** in this object. The page knows it.

**What could be known about "really on the screen".** Time counts only while

- the photo is drawn and the resolution needed at that scale has arrived for the whole visible part. One missing part of the original is enough: nothing counts for that view. A preview that is smaller than the page said counts as a preview;
- the browser tab is the visible one;
- no dialog of the product lies on top;
- the place is inside the window and not under the overview, a panel of the stage, or anything else that lies over the photo: the header, the tabs of the operation pages, an open menu, the assistant panel with its veil, an element with `data-over-photo`, and whatever the hit test finds (see "Third round", point 2);
- the place is in the part of the page that is on the screen when the page is enlarged with two fingers.

The visible part is asked for anew at every count, about every 0.07 s. Only what was visible at two counts in a row gets the time between them. So a page that grows and pushes the photo below the window is noticed without a scroll. The values lag behind the screen by at most about 0.1 s, towards "not seen".

**What could not be known.**

- Another program's window may cover part of the browser. The browser does not say so.
- Whether the person looked at the screen.
- Something that lies on the photo, takes no pointer events and has no mark counts as free. So can a thing of a few millimetres that no point of the hit test meets. Both need the mark `data-over-photo`.
- Browser pixels are not always the pixels of the monitor. Above 100 % (150 %: one browser pixel is one and a half of the monitor) the monitor shows more than the value says; this gives nothing extra. Below 100 % (50 %: two pixels of the original share one of the monitor) the value is lowered accordingly.

The share starts anew each time a photo is opened. When a person goes on and comes back before the next photo was drawn, nothing counts either until the picture of this photo has loaded again. In the first round such a return could count at once, because the stage took the photo for drawn.

The code is in `web/src/components/stageLook.ts` (what is visible) and `ZoomStage.tsx:854-956` (when it counts).

Tests: `stage.spec:343` (one corner gives the share of that corner, and "part never on screen" is true), `stage.spec:412` (nothing grows while the tab is hidden or a dialog is on top), `stageView.test.ts:32-138` and `285-351`. For the second round: `stage.spec:761` (the stage is pushed below the window without a scroll), `stage.spec:782` (a part cut off by an inner scrolling box), `stage.spec:797` (half of the stage under an element with `data-over-photo`, and under one with `data-assistant-panel`), `stage.spec:981` (the real assistant with its veil in a narrow window).

### 7. The original did not arrive (S123)

When the parts of the original fail, `originalNotSeen` is `'not-loaded'` and the toolbar says "원본 미수신" ("원본 일부 미수신" where the present view is complete), with the whole sentence in the tooltip and for a screen reader. The value belongs to the photo. It stays when the view, the marks or the addresses change, until another photo is opened, or until each part that failed has come. The button stands beside the warning and calls `retryOriginal()`. A missing part is not drawn: the reduced photo shows in its place.

When the request for the size fails (503), it is `'size-unknown'`. Before, the stage called the preview "100 %". Now no percentage is shown at all: the scale reads "맞춤" or "맞춤의 1.2배", the button reads "미리 보기 크기", and the toolbar says "미리 보기입니다. 원본은 보지 못했습니다." (`ZoomStage.tsx:845-852`, `1294-1327`, `1342-1360`; the sentences are in `web/src/messages.stage.ts`). The sentence waits half a second, so that it does not flash while the size is still on its way. The value does not wait: while the answer is open, the page is told "not seen".

Tests: `stage.spec:432` (503 for the size) and `stage.spec:458` (parts fail). For the second round, each for the way with tiles and the way with one detail photo: `stage.spec:550` (nothing arrives: the whole photo walked at 100 % gives a share of 0 and `'not-loaded'`, the same after the marks and addresses changed and after fitted and back) and `stage.spec:579` (a failing retry changes nothing, a successful one clears the value and the share grows). `stage.spec:622`: one tile of many fails.

### 8. Size of the controls (C5) and no blank between photos (C4)

All controls of the stage are at least 24 by 24 pixels (`web/src/styles/zoom.css:172` for the sliders; the buttons already were). The old photo stays until the new one is drawn (`ZoomStage.tsx:1030-1044`, `1216-1225`). Boxes of the new photo are not laid on the old one, and time does not count meanwhile.

Tests: `stage.spec:500`, `stage.spec:475`.

These places are in files of the pages, so I left them:

- `web/src/components/HeatmapOverlay.tsx:31`: the switch of the explanation map is a check box of 13 by 13 pixels. Three other branches are changing this file.
- `web/src/screens/inspection/ReviewMode.tsx:1233`: the switch of the marks, the same kind of check box.
- `ReviewMode.tsx:1395`: the page shows an empty box until the first answer about the size of a photo. This happens once, on the first photo.
- `web/src/screens/access/ProjectRoute.tsx:705`: `key={item.id}` builds the whole review anew for each second check, so the old photo cannot stay.
- The box and mask editors build their stage anew for each photo.

## What the page has to do

This is for whoever changes `ReviewMode.tsx`, `LineReview.tsx` and the second check. Nothing below is done yet.

**1. Take hold of the stage.** Give both uses of the stage in `ReviewImage` (`ReviewMode.tsx:1398` and `1415`) and the one in `LineReview.tsx:340` these properties:

```tsx
const stage = useRef<StageHandle>(null);
<ZoomStage stageRef={stage} needed={needed} onValues={setSeen} ... />
```

`ReviewImage` has to pass them on; `ProjectRoute.tsx:615` uses it too. `StageHandle` comes from `components/ZoomStage`, `StageValues` from `domain/stageView`.

**2. Give the needed scale.** `needed = { scale, area }`. `scale` is browser pixels for one original pixel: if the smallest defect is `d` pixels wide in the original and has to be 12 pixels on the screen, it is `12 / d`. `area` is the box marked by the model in original pixels, or `null`. Without `needed` the key G does nothing.

**3. Read the values when the key is pressed.** Call `stage.current?.values()` inside `decide` (`ReviewMode.tsx:508`), next to `confirmPass`. Do not use the last `onValues` for this: it comes 0.1 s after things have settled and is meant for what is always visible, such as a line "68 % seen". If `stage.current` is `null`, no stage is open and the page should treat the photo as not seen.

| The decision | The value | Where today's code would take it |
|---|---|---|
| Second press when only a part was looked at (S179) | `partNeverSeenAtThisScale` (it already includes "enlarged") | One more reason beside `confirmPass`, `ReviewMode.tsx:493-500`. It has to be read at the press, not while drawing. Proposed sentence: "사진의 일부만 보았습니다." |
| Second press when the original was not seen (S123) | `originalNotSeen !== null` | The same place. Proposed sentence: "원본은 보지 못했습니다." |
| Large photo never seen at the needed size | `shareSeenAtAskedScale?.share`; `null` means it cannot be told and should count as not seen | The same place; the hint at `ReviewMode.tsx:1263` can say it before the press |
| What the server records (S128) | `fittedScaleBrowserPixels`, `scaleBrowserPixels`, `largestScaleBrowserPixels`, the shares, `adjusted`, `originalNotSeen`, `window`, `devicePixelRatio` | The call of `record` at `ReviewMode.tsx:520`, plus "fill overlay on" from the page's own `showOverlay` (`:413`) and `mapUrl` (`:419`) |

Read the values once and use the same object for the question and for the record. In `LineReview.tsx` the photo is the original file, so the scales are always those of the original.

**4. Name the keys.** N, L and G are not in the list of shortcuts, because `web/src/messages.workscreen.ts:53` is being changed by other branches. Proposed rows:

- `['N', '확대한 크기로 다음 부분 보기 (끝나면 화면에 맞춤)']`
- `['L', '마지막으로 본 배율과 자리로']`
- `['G', '필요한 배율로 보기']`, only where the page gives `needed`

The review page must not use N, L or G for itself. Today it uses J, K, O, P, F and Z.

**5. Correct the manual.** These files are being changed by other branches, so I left them:

- `docs/manual/quality.md:57` says a changed brightness also applies to the other photos of the screen. That is no longer true.
- `docs/manual/quality.md:53` says the overview is at the bottom right. It can now move.
- `docs/manual/inspector.md:88` and `:90` do not know N, L and G, nor that brightness starts anew with each photo.

## At the merge

Other branches of this round read the shown scale from the stage as it was at `d07536ddf`. This is what stays and what is new.

| Question | At `d07536ddf` | Now |
|---|---|---|
| Which scale is shown? | The attribute `data-zoom` on `.zs-viewport` (four decimals), and the text in `.zs-zoom` | Both are still there. `data-zoom` means the same. New: `stage.current.values().scaleBrowserPixels`. |
| The size of the original is not known | `data-zoom` and the text were the scale of the preview, and the text called it a percentage | `data-zoom` is still the scale of the preview. The text is "맞춤" or "맞춤의 1.2배", so code that reads a number with `%` from it finds none. `scaleBrowserPixels` is `null`. |
| Was this photo shown at 100 %? | Not offered. A page had to watch `data-zoom` itself. | `values().largestScaleBrowserPixels >= 1`. It is `null`, so not true, when the size is not known. |
| How much of it was on the screen at 100 %? | Not offered | `values(1).shareSeenAtAskedScale?.share`, 0 to 1 |
| Did the original arrive? | Not offered | `values().originalNotSeen === null` |

Five things to know when merging and connecting a page:

- In `stage.spec.ts`, `openReview` starts an inspection from "서버 폴더" without choosing a folder. After `fx-startfolders-1` it needs one more line there: `await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고')`. `openSecondCheck` in the same file (new in the third round) needs the same line.
- `goTo(scale)` and all scales in `values()` have the same meaning. The toolbar and `data-zoom` still show browser pixels. At a browser zoom of 50 % the button "100%" therefore gives a counted scale of 0.5, and `goTo(1)` shows the photo at 200 % of the toolbar.
- `data-zoom >= 1` alone is not proof that the original was seen: it is also 1 for a preview whose original size is unknown. Ask `values()` instead.
- `largestScaleBrowserPixels` says only that the scale was used, even for a moment and even if the original had not arrived. For "looked at in full size" use the share at scale 1 and `originalNotSeen`.
- The largest scale and the share belong to one opening of one photo. They start anew when the photo is opened again, and when the box editor changes to its assist tool. A photo smaller than the stage is fitted above 100 %, so it counts as shown at 100 % from the start.

The exports `setViewAdjust` and `useViewAdjust` of `ZoomStage.tsx` are gone, because no brightness is carried any more. Nothing else in the product used them. The property `adjustScope` is now only the name under which the last place is kept.

## For later branches

- **`data-over-photo`**: put this attribute on an element that can lie over a photo and takes no pointer events, or is very small. The stage then counts nothing under its box. Other things are found without it. The notices carry it already.
- `retryOriginal()` is offered to pages in `StageHandle`. A page needs no button of its own.

## Files outside the brief's list

- `web/src/messages.viewer.ts`: four texts that nothing used any more are removed, and the sentence `detailFailed` is shorter, so that it fits beside its button.
- `web/e2e/viewer.spec.ts`: the changed expectation described under point 1.

## Third round

Commits: `604a4a7cc` (points 1 to 6 with their tests), `544201a3d` (fewer points in the hit test), `7991e488d` (the short warning in a narrow toolbar). Every new browser test was also run against the source of `44503b7df`: all 15 that ask for a repair fail there and pass now. The tests for a pixel ratio of 1 and 1.5 guard what was already right.

| Point | What it does now | Tests |
|---|---|---|
| 1. More than 64 tiles in view | The list of visible tiles is not cut any more. All are fetched, nearest to the middle first, at most 12 at a time, and such a view becomes sharp. It counts only when every one of them is there. | `stage.spec:718`, `web/src/domain/zoom.test.ts:210` |
| 2. Things over the photo that nobody marked | See below. | `stage.spec:839` (menu), `:859` (a small box; a child hanging out of a marked box; a strip of 6 pixels from above), `:944` (the real header, the real tabs), `stageView.test.ts:106-138` |
| 3. The page enlarged with two fingers | Only what lies inside `window.visualViewport` counts. | `stage.spec:880` (page scale 2 set through the browser's own interface) |
| 4. Browser zoom below 100 % | What is counted and reported as scale is multiplied by `min(1, devicePixelRatio)`. | `stage.spec:911` (0.5, 1 and 1.5), `stageView.test.ts:90-104`, `:329` |
| 5. The flag goes only when the part that failed has come | The stage remembers for each photo which parts failed. `retryOriginal()` asks for all of them wherever the view is; parts outside the view are fetched without being shown and do not count as seen. | `stage.spec:653` (retry where nothing is missing, and in the fitted view), `:683` (moving away while the part is on its way) |
| 6. The cut warnings | "원본 미수신" and "원본 일부 미수신". The whole sentence is in the tooltip and is read by a screen reader. | `stage.spec:1032` (first review, second check, box editor, area editor, each at 1,092, 1,366 and 1,920) |

**The way chosen for point 2.** Two ways together.

- *A list of selectors in the stage* for what is known: `header.top`, `.op-tabs`, `[role="menu"]`, the assistant panel and its veil. They are subtracted from the first count on. No page file had to be changed.
- *A hit test as the general net* for everything else. At each count the stage asks `document.elementFromPoint` at up to 64 points of the visible part: 48 inside, 16 along the edges. If something that does not belong to the stage is on top, its box is subtracted, and also the box of the menu or panel it belongs to. The points move at each count, so after four counts they are four times as dense in both directions. What was found is remembered while it lies over the photo, also when the view changes.

The points are not those of the grid, because of the cost. One point costs about 0.0085 ms, and the grid has up to 32,000 cells. Measured in the browser of the development server at 1920x1080 with the first review open: **0.88 ms per count on average, 1.0 ms at the median** (134 counts), of which about 0.52 ms is the hit test. With 84 points it was 1.0 ms on average, so I took fewer. The numbers come from a clock with steps of 0.1 ms.

What the net does not catch: a thing without pointer events, and a thing so small that no point meets it. In a stage of 1,506x778 pixels a box of 190x44 pixels is always met within four counts, and a strip along an edge at once. In a much larger window the points lie further apart. A thing found only at the fourth count has given the places under it up to about 0.3 s, which alone is not enough to count as seen.

**Point 4 in both directions.** Below 100 % the value is lowered: at 50 % the button "100%" gives a scale of 0.5, and `goTo(1)` goes to 200 % of the toolbar, where one pixel of the original has one pixel of the monitor. Above 100 %, and on a monitor with a higher density, the monitor shows more than the value says; this gives nothing extra. The toolbar itself still shows browser pixels, so at 50 % it says "100%" while the value says 0.5.

**Changed expectations.** `stage.spec:579`: in the fitted view "다시 받기" was switched off and `retryOriginal()` returned `false`. Now the button is on and the function returns `true`, because the part is asked for wherever the view is. This is the decision of the third round. The text on the toolbar is shorter; the old sentences are still in the page for screen readers.

**In a narrow toolbar** (stage under 860 pixels wide) the value of the pixel under the pointer gives way while the original is loading or missing. Otherwise the toolbar would wrap and the photo would move by 22 pixels.

**What the values carry now**, complete: `fittedScaleBrowserPixels`, `scaleBrowserPixels`, `largestScaleBrowserPixels`, `timesFitted`, `enlarged`, `partNeverSeenAtThisScale`, `shareSeenAtThisScale`, `shareSeenAtAskedScale` (`scale` and `share`, or `null`), `adjusted`, `adjust` (`brightness`, `contrast`), `originalNotSeen`, `window` (`width`, `height`), and new `devicePixelRatio`. The handle has `values`, `goTo`, `backToLast`, `nextPart`, `fit` and `retryOriginal`.

**Not done.** No page asks for the values, as before. The manual is not changed. Touch was not tried on a real device: the test sets the page scale through the browser. Edge and Firefox were not tried.

## Who uses the stage and the notices

**The stage** has ten uses. "Looked" means I opened it myself; "tests" means the existing browser tests of that page ran on this branch.

| Page | What it gets | Checked |
|---|---|---|
| First review (`ReviewMode.tsx`), also shown by `ProjectRoute.tsx` for the second check | Points 1 to 4, 7, 8 and the keys N and L | Looked; `stage.spec`; its own tests |
| Review of line photos (`LineReview.tsx`) | The same. The photo is the original file, so the size is known as soon as it has loaded. It shares the "last place" with the first review, because both use the name `inspection-review`. | Tests |
| Large view (`PhotoLightbox.tsx`) | The same | Looked; tests |
| Second label (`SecondLabel.tsx`) | The same | Tests |
| Box editor (`DetectionEditor.tsx`) | Points 1, 2, 3 and 8. No letter keys. | Looked; tests |
| Mask editor (`MaskCanvas.tsx`) | As the box editor | Tests |
| Assist tool (`AssistEditor.tsx`) | As the box editor. The zoom comes over from the editor for the same photo; the brightness no longer does. | Tests |
| Inspection area (`RegionSetup.tsx`) | As the box editor | Looked; tests |
| Made-up defects (`SyntheticPanel.tsx`) | Still opens enlarged on the area asked for | Tests |

**The notices** are used by about thirty pages and panels through one provider. All of them get the new placing. On a page without a photo stage nothing changes; the existing tests of the photo board (`photo-screen-toast`, `toast-bars`, `photo-work`) still hold. I looked at the photo board and at the inspection area.

## What ran

**Third round.**

| Lane | Commit | Run | Result |
|---|---|---|---|
| Hosted, web: typecheck, lint and formatting, unit tests, build | `7991e488d` | 51444282475 | All green; 2,172 unit tests in 208 files |
| Hosted, all browser specs on the fake adapter | `7991e488d` | 51444866637 | 542 passed, 1 failed, 53 skipped |
| Hosted, browser specs on a real backend: `viewer`, `work-layout`, `operation`, `synthetic`, `editor-history`, `photo-work` | `7991e488d` | 51446108418 | 65 passed, 0 failed |
| Hosted, browser specs on the team server: `line-review`, `second-check`, `photo-work` | `7991e488d` | 51448119714 | 13 passed, 0 failed |

The one failure is again `training-state.spec.ts :: 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`, which also fails on the older commit `b7b1ccc33` that this branch is built on.

An earlier run of `stage.spec.ts` and `viewer.spec.ts` on `604a4a7cc` (51442547627: 49 passed, 5 failed) found one fault of mine in the product, the toolbar that wrapped in the first review and the second check at 1,092 pixels, and two in the new tests. All are corrected. On the development server ran the measurement of the cost, the comparison with the old source and the look. Nothing ran on the Mac. The backend suite was not run: no backend file is changed.

**Second round.**

| Lane | Commit | Run | Result |
|---|---|---|---|
| Hosted, web: typecheck, lint and formatting, unit tests, build | `a56c2d609` | 51432515081 | All green; 2,166 unit tests in 208 files |
| Hosted, all browser specs on the fake adapter | `a56c2d609` | 51433100201 | 525 passed, 1 failed, 53 skipped |
| Hosted, browser specs on a real backend: `viewer`, `work-layout`, `operation`, `synthetic`, `editor-history`, `photo-work` | `a56c2d609` | 51435043407 | 65 passed, 0 failed |

The one failure is the same as in the first round and not from this branch: `training-state.spec.ts :: 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`. It also fails on the older commit `b7b1ccc33`, which this branch is built on.

The web lane failed once before, on `2d6b3c404`: the style check refused a class name of the new button that no style used. It is removed.

**First round.**

In both rounds nothing was run on the Mac, and the whole backend suite was not run: no backend file is changed. The team lane was not run again in the second round.

| Lane | Commit | Run | Result |
|---|---|---|---|
| Hosted, web: typecheck, lint and formatting, unit tests, build | `b7d5b5cb3` | 51417359017 | All green; 2,165 unit tests in 208 files |
| Hosted, all browser specs on the fake adapter | `b7d5b5cb3` | 51413235626 | 515 passed, 1 failed, 53 skipped |
| Hosted, browser specs on a real backend: `viewer`, `work-layout`, `operation`, `synthetic`, `editor-history` | `b7d5b5cb3` | 51418095489 | 43 passed, 0 failed |
| Hosted, browser specs on a real backend: those five and `review-state`, `photo-work`, `field`, `line-review`, `explanation` | `b9f1fd1ad` | 51402561266 | 80 passed, 0 failed |
| Hosted, browser specs on the team server: `line-review`, `second-check`, `photo-work` | `b9f1fd1ad` | 51409180345 | 13 passed, 0 failed |

Between `b9f1fd1ad` and `b7d5b5cb3` only the rule for the overview's corner when all corners are blocked and its tests changed.

The one failure of the browser lane is not from this branch: `training-state.spec.ts :: 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`. It expects the button "학습 시작" of the training page to be inside the window at 1366x768. The same test fails in the hosted run of the older commit `b7b1ccc33`, which this branch is built on.

Earlier runs on this branch found faults of my own, which are corrected: a notice that only grew longer was not placed again, and with the size request failing the preview was not sized by itself.

On the development server I ran only the looks described below. They were temporary scripts and are not in the repository.

## What I looked at

**Third round.** Commit `7991e488d`, the real product on the development server with a real backend and photos of 5,000x4,000 pixels, at 1366x768, 1920x1080 and 1092x614, in the first review, the box editor and the area editor.

- One tile missing: share 0, "원본 미수신". Moved to a complete part: the share grows, "원본 일부 미수신". "다시 받기" there with the server still failing: warning and value stay. "다시 받기" in the fitted view with the server answering: both are gone, without going back to the place.
- No text was cut in any of the three pages at any of the three widths, and the toolbar stayed one line of 36 to 40 pixels.
- At 1092x614 the photo reached 16 pixels below the window when the page opened. The fitted view then counted as seen to 94 %, not to 100 %, which is right.
- The second check I did not open with a real backend. It shows the same component; its toolbar is measured in `stage.spec:1032` on the fake adapter.

**Second round.** The real product on the development server with a real backend and a photo of 5,000x4,000 pixels, at 1366x768 and at 1920x1080, in the first review and in the box editor. I looked at commit `2d6b3c404`; after it only an unused class name of the button was removed.

- One tile of many answered with 503: the share seen was 0 and the value `'not-loaded'`. The reduced photo stood in the place of the missing tile; no broken picture appeared.
- Back to the fitted view: the warning stayed, the button was switched off, and the fitted view counted as seen in full, because the reduced photo serves it.
- All tiles answered with 503: the share was 0. After "다시 받기", with the server answering again, the warning and the value were gone and the share grew.
- The warning and its button stay in one line of the toolbar, and the photo does not move when they appear. In the box editor at 1366x768 the sentence is cut to "원본을 받지 못…"; the whole sentence is in the tooltip. In the first try the toolbar wrapped at 1366x768 and the photo dropped by 22 pixels; this is corrected and tested.

**First round.**

I opened the real product on the development server with a real backend and a small trained model, and inspected two made-up photos of 5,000x4,000 and 1,600x1,200 pixels in the first review, at 1366x768 and at 1920x1080. The pictures are not in the repository.

**First review, both window sizes.**

- Each photo opened fitted (11 % and 32 % at 1366x768; the 5,000x4,000 photo at 19 % at 1920x1080), with brightness at 100 %, also after I had set the photo before to 300 %.
- At 100 % in the bottom right corner of the photo the overview moved to the top right, and the dark mark in that corner lay free. N went to the next part, and the overview showed quietly in blue-grey which parts had been on the screen. L brought the 100 % and the corner back on the other photo.
- The short notice and the longest one lay in the column to the right of the photo, 8 pixels away from it, under the confirm buttons. At 1366x768 the notice covers the lower part of the explaining text in that column for its three seconds.
- With the size request answered by 503 the toolbar said that the original was not seen, and no percentage was shown. The label made the toolbar 13 pixels taller, so the photo dropped when it appeared. This is corrected and tested.

**Other pages**, on the fake adapter:

- Photo board: the notice "사진 1장을 제외했습니다." lay at its usual place above the bar at the bottom. With the assistant panel open it covers a part of that panel's input, as before.
- Inspection area: the short notice and the longest one lay below the photo and covered neither the photo nor the save button. At 1366x768 the longest one covers the row for the photo number under the photo.
- Large view: photo fitted, toolbar in one line. The sample photos of the fake adapter carry no size, so the sentence "원본은 보지 못했습니다" appears there and in the inspection area. A real server sends the size with the photo.
- Box editor enlarged to 300 % on the middle: at 1366x768 the overview had jumped to the top right without a reason. This is corrected and tested; it now stays at the bottom right.

**Box editor and area editor**, on the real backend, with the photo of 5,000x4,000 pixels at 1366x768: at 100 % in the lower right corner the overview stood at the top right, and a dark mark 28 pixels from the edge lay free.

## What is left open

- The pages do not use the values and functions yet (see "What the page has to do"). Until they do, a pass on a photo of which only a part was seen, or whose original did not arrive, is confirmed as before.
- The places in page files listed under point 8.
- The shortcut list and the manual.
- Opening the brightness panel makes the photo 75 pixels lower in the review, as before. In the editors the panel floats over the photo.
- A notice raised while a dialog such as the large view is open lies under that dialog, as before.
