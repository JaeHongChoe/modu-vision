# Report: the review pages use what the photo stage knows (branch `fx-stagepages-1`, 2026-12-24)

**Head of the code: `460abfb6c`.** The branch starts at `8cadbacdf` and holds `fx-stage-1` at `fafbafe41`, merged in two steps (`bd7df01e5`, `b98c3892b`), and `fx-secondcheck-1` at `4c1eb8729`, merged once (`299a0c49a`), and `fx-lowwindow-1` at `ebd6882b8`, merged once (`c113512ec`).

**After the second round the branch was joined with `fx-lowwindow-1`.** The section "The join with `fx-lowwindow-1`" says what that changed; where it differs from an older sentence in this report, that section holds.

**After the examination of the pair** a waiting pass asks the photo stage whether a person moved the photo. The section of that name holds where it differs from an older sentence, above all from "F1".

**The second round.** The head of the first round, `34519cc7d`, was examined and sent back for two required points; three smaller ones came with them. The section "The second round" says what each became, the rest of the report is brought up to date.

The photo stage (`ZoomStage`) is the part of the screen that shows one photo. Since the branch `fx-stage-1` it can say how large the photo is shown, which parts were on the screen and whether the original arrived. This branch makes the three pages where a person confirms a verdict use these values: the review of an inspection (`ReviewMode`, "한 장씩 확인"), the second check (`SecondInspectionCheck`, "두 사람 확인") and the review of a line photo (`LineReview`, "라인 확인").

Three things are new for the person at the screen:

1. A pass on a photo that is enlarged and was seen only in part, or whose original never arrived, is not recorded with the first press. The page says why, and the second press records it.
2. When a review opens, the page says once whether the smallest defect of the project can be seen at the size in which the photo is shown. A mark stays in the tool bar on every photo to which this applies.
3. A manager can state the size of the smallest defect that must be found.

With each confirmation the server now also keeps what was on the screen. **No verdict depends on these values, and no rule about who may pass what has changed.** A person's confirmation is still the only way to 합격, and a reject never asks.

## Words used here

- **Scale**: how many browser pixels one pixel of the original photo takes. 100 % means one to one. At a browser zoom below 100 % the stage counts pixels of the monitor instead, and the tool bar shows the counted scale.
- **Fitted**: the whole photo is visible in its frame. Every photo opens like this.
- **Needed scale**: the scale at which the smallest defect of the project is 12 browser pixels wide on its short side.
- **Armed**: the first press at a pass was made, nothing is recorded, and the page waits for the second press.

## The second round

| Point | What it is now | Commit |
|---|---|---|
| R1 | `web/e2e-http/operation.spec.ts` expects the opening sentence and the mark "축소 표시" where it waited for the removed hint. Only these lines changed. | `bebe431b0` |
| R2 | Values that do not fit are dropped on the server and the decision is stored, a pass and a reject, on the inspection route, in both ways to a second check and in a settlement. The log has one line without the content. A request of the assistant that names `seen` is refused, now by a line of its own (`decision_preview.py`), because the type no longer refuses anything. The page counts a size below 1 px as 1 px, so the needed scale ends at 1,200 %, and keeps the time between the presses inside 24 hours. | `4b3af14c1` |
| D1 | In a mask the largest region of each class counts, from 3 px. The file has a new table, the old one is dropped, so every mask is measured again. The settings card of a project with painted areas says what is not measured. | `e285092f5` |
| D2 | The notice of a settlement to 합격 says the sentences of `part` and `original` too. | `2d114d2f1`, its spec also `62820f6f5` |
| Sentences | (a) and (b) are in the part for the manuals below; (c) is in point 2. | with this report |

**Two faults found while looking, both corrected:**

- **At 1366x768 the notice of a settlement could not be seen at all, also before this branch.** The block with the buttons is held at the top of the right column. With the form of the settlement in it, it is 546 pixels high in a column of 458, so its lower end never came into view, whatever a person scrolled. The second press therefore confirmed a sentence nobody had read. The block is no longer held there when it contains the form (`web/src/styles/seen.css`, one rule, `2d114d2f1`).
- The link from the opening sentence to the settings put the title of the card under the fixed head of the page. The card now stops below it (`e285092f5`), and `web/e2e-http/stage-pages.spec.ts` asks for it.

**Noted for later, not built.** What each would take:

- **R120.** After the wait ended because the original arrived, the next press records at once. `useSeenPass` would have to keep the moment of the arrival and not take a pass for 0.4 seconds after it; the three pages ask it already whether a press is ready.
- **R121.** While the original's tiles are on their way, or hang without failing, the stage gives no reason, one press records, and the record does not say it. The stage has to tell this state (`stageView.ts`, `ZoomStage.tsx`, not changed here); then it is one word in the record and, if it shall ask, one more case of the reason `original`.
- **R122.** Damage deeper in `smallest-defect.sqlite` answers 500 until the file is deleted. The reading in `smallest_mask` has to catch the error, delete the file and measure once more: a few lines and a test. Nothing is lost, all sizes can be measured again.
- **R123.** One stored `seen` takes 380 to 417 bytes in the project's state (measured on typical values). 100,000 agreements add 40 MB, and reading the state takes 0.3 seconds longer, at every request. To keep it outside, an agreement writes it into a table beside the decisions, under the number of the check, in the same step as the answer; no page reads it from the state today, so no reader changes. States that already have it need no conversion.

## The join with `fx-lowwindow-1`

The merge commit is `c113512ec` (`fx-lowwindow-1` at `ebd6882b8` into `707686198`). After it come `d2357ab78` (F1), `6aab76498` (F3) and `6a6dbaf4d` (the place of the opening sentence in the lowest window), `8dd80d9f4` (one test) and `8f209051a` (a missing notice, see below), then this report.

### The points of the join

| Point | Where | How it is |
|---|---|---|
| The notice stands whenever the pass is armed | `web/src/screens/access/SecondInspectionCheck.tsx:503` | with the text of `passNotice`, no longer only with `passAsks` |
| Settling as a pass | `web/src/screens/inspection/SettlePanel.tsx:226` and `:228` | the act is named only after the first press was answered with a notice |
| Settling as a reject | `web/src/screens/inspection/SettlePanel.tsx:247` to `:249` | `guard.takes`, then `acted`, then `onSettle` with what was on the screen |
| A refused press ends the wait | `web/src/screens/inspection/SettlePanel.tsx:211`, `web/src/screens/inspection/ReviewMode.tsx:481`, `web/src/screens/inspection/LineReview.tsx:162`, `web/src/screens/access/SecondInspectionCheck.tsx:162` | |
| `acted` together with `pressed.seen` | `web/src/screens/inspection/ReviewMode.tsx:597`, `web/src/screens/access/SecondInspectionCheck.tsx:332`; on the line page `web/src/screens/inspection/LineReview.tsx:210` | |
| The line with `M.inspectPixels` | `web/src/screens/inspection/ReviewMode.tsx` | not in the file; the moved block is that of `fx-lowwindow-1` |
| Sentences in `.check-status` | `web/src/screens/access/SecondInspectionCheck.tsx:509` | I add none there; those of `fx-lowwindow-1` keep their `<span>` |
| The last rule of `seen.css` | `6aab76498` | removed after looking at 1093x514 and 911x412: the new layout places the form itself |
| `approvalAct` and the helpers of `journey.spec.ts` | `web/src/assistant`, `web/e2e-assistant` | identical with `ebd6882b8` |

### F1. The first press right after enlarging is no longer lost

**The cause is not quite the one that was read from the code.** I traced the losses at 1093x614. About 0.1 seconds after the press the tool bar changes between two lines and one. The frame of the photo goes from 338 to 371 pixels and back to 338 within a few hundredths of a second, between two looks. The frame then has its old size, but the photo stands 16.5 pixels lower, and that counted as moved.

So the asked repair alone was not enough: with "two looks in a row" the notice still went in 1 of 25, 4 of 70 and 11 of 70 quick presses. In my script the press follows the enlarging after about 0.02 seconds, faster than a person.

**As built at `8f209051a`** the hook inferred a movement from the styles of the photo and waited for a settled place after each change of the frame. The examination showed that a pass was then recorded after the photo had been moved. This way of building it is gone; see "After the examination of the pair (`70c53a98f`)".

### F3. A disputed photo can be settled to 합격 at 911x512 and 911x412

| Window | On `707686198` (the examiner) | Merged, before the repair | Now |
|---|---|---|---|
| 911x512 | photo and button never in view together | together with one, two and three sentences | the same, and the photo's box is 57 pixels higher (341 instead of 284) |
| 911x412 | possible after scrolling the column and the page | with two and three sentences the button was out of view after the first press; the form had 92 pixels for 216 | photo, whole notice and button together with one, two and three sentences |

**Two changes in the layout, none in what the guard asks:**

- **In a low window (at least 600 wide, at most 560 high) the opening sentence stands in the side column**, not in a line above the photo (`ReviewSight.tsx`, `sideNote`). That line took 57 pixels from the photo and the form. Closing the sentence now moves neither the photo nor the buttons there. This also repaired six tests of `fx-lowwindow-1` that failed on the merged tree at 911x412.
- **The button of the settlement stays in view when the notice is longer than the form** (`web/src/styles/workscreen.css:846`).

**What a person does not see at once.** On a disputed photo at 1093x514, 911x512 and 911x412 the form takes the room, and the opening sentence is reached by scrolling the text of the side column. The mark "축소 표시" or "확대 필요" with the key G stays in the tool bar. On an ordinary photo the whole sentence is in view when the review opens; at 911x412 the reason for the re-check is then below it, and the lower edge of its two buttons is cut by about 9 pixels. On a photo with marked areas the reason comes first.

**One case where the opening sentence is mostly hidden:** at 911x412, on a photo the model could not process, the form "불합격으로 마감" takes the room and only the first line of the sentence is in view (35 of 104 pixels), the rest by scrolling. The browser fixtures put such a photo first, so a review opens in this state there; I did not check the order on the real server. A pass is not possible on them, and the mark in the tool bar stays on every photo. I left it so.

**Tests.** `web/e2e-team/stage-settle.spec.ts` now runs at 1366x768, 1920x1080, 911x512 and 911x412. With the opening sentence open it asks each time that the photo, the notice and the button are in view together and the page has not scrolled, for one, two and three sentences, and it records two passes and two rejects. `web/e2e/stage-pages.spec.ts` has one new test at 911x412 for the place of the opening sentence.

### Found by the lanes: a refused press without a notice

At `6a6dbaf4d` `operation.spec.ts` failed in the hosted run and in 6 of 6 repeats on the development server. **It was a fault of the merged tree, not of the machine.** The gate counts two times: since any part of the photo is in view, and since the whole photo is. When the second starts later, a press for a pass or a kind in between is refused as "part". That is right, but no notice stood there, because the whole photo was in view by then. Such a press now gets the sentence for a press that came too early (`web/src/screens/inspection/useConfirmGate.ts:212`). **What the gate accepts is unchanged.** The test then passed in 6 of 6 repeats. It had passed on each branch alone; I did not trace why the second count starts later on the merged tree.

### What I looked at

On a real team server with two accounts and photos of 2,400x1,800 pixels. The look was made at `6a6dbaf4d`, before the last change of a notice. I measured every case below and read the pictures of the sizes from 1366x768 down.

| | 1920x1080, 1366x768, 1093x614, 1093x514, 911x512, 911x412 |
|---|---|
| Settlement to 합격, one, two and three sentences, opening sentence not closed (also at 1536x864 and 1280x720) | photo, notice and button in view together, nothing covered, the page does not scroll |
| Settlement to 불합격 | one press. Recorded at 1093x514 and 911x412 in the look and at 1920x1080 and 911x412 in the test. At the other sizes the form before the press is the same as for 합격; I did not record a reject there |
| Second check, agreeing with a pass, with the sentence for a part and with that for the original added | photo, notice and both answers in view |
| First review, before the press and with its notice (from 1366x768 down) | in view; buttons do not move |

**Seen and not changed:** at 911x412 the file name in the side column is cut while the settlement form is open. The tool bar has two lines from 1093 pixels of width down, which takes 33 pixels from the photo. (With the mark "확대 필요" also at 1140. Since `460abfb6c` the number of lines no longer changes during a press.)

### What ran

At `8f209051a`; the backend tests at `8dd80d9f4` and the three files on the server at `6a6dbaf4d`, no backend file differs between them. Nothing ran on the Mac.

| What | Where | Result |
|---|---|---|
| Type check, lint, all unit tests of the web part, build | hosted 51599979327 | green |
| All of `web/e2e` | hosted 51600697324 | 627 passed, 1 failed, 53 skipped |
| `web/e2e-team`: `stage-settle`, `line-review`, `second-check-undo`, `second-check`, `waiting-pass`, `review-claude-guard` | hosted 51603291337 | 8 passed, 0 failed |
| `web/e2e-http`: `stage-pages`, `operation`, `review-state`, `line-review`, `viewer`, `line-confirm-click` | hosted 51593688613 | 21 passed, 1 failed |
| `viewer.spec.ts` of `web/e2e-http` again | hosted 51606399626 | 2 passed, 0 failed |
| The backend test files that name `visibleMs` (without the three below), and `test_smallest_defect_2026_12_24` | hosted 51579927726 | 1,340 passed, 0 failed, 69 expected failures |
| All of `web/e2e-assistant`, run 1 | hosted 51604753149 | 43 passed, 0 failed |
| The three files `backend/tests/test_review_security_third_*` | development server | 6 passed, 3 expected failures (5; 1 and 1; 0 and 2) |

**What did not pass at `8f209051a`:** in `web/e2e` only `training-state.spec.ts`, the known failure named below. In `web/e2e-http` the one error is `viewer.spec.ts`, "20 MP 검사 사진: …": the test lost the connection (`write EPIPE`) while it uploaded the photo, before a page opened. The same happened once in the second round. The repeat passed (last line of `web/e2e-http`).

**The first pass over the lanes, at `6a6dbaf4d`:** web 51566946317 (green), `web/e2e` 51567942657 (626 passed, 2 failed), team 51564360256 (8 passed, 0 failed), http 51574590149 (21 passed, 1 failed), assistant 51572279660 (43 passed, 0 failed). `stage-pages.spec.ts` again at `8dd80d9f4`: 51591437922 (16 passed, 0 failed). The failures and what became of them:

- `training-state.spec.ts`, "불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다": known, not from this branch. The reports of `fx-stage-1` and `fx-lowwindow-1` name it too; it fails on the older commit `b7b1ccc33`, and the second says that `ds-simple-1` repairs it.
- `stage-pages.spec.ts`, "911×412: 여는 안내는 옆 칸에서 다 보이고, …": my own new test. It opened a run whose first photo could not be processed, and there the sentence is mostly hidden (the case above). It had passed before only when it happened to move on to the next photo. The test now opens a run without such a photo (`8dd80d9f4`); 16 of 16 repeats passed on the development server.
- `operation.spec.ts`: a real fault, repaired in `8f209051a` (see above).

The assistant lane was green both times. On the development server `low-window`, `same-place`, `stage-pages`, `review-steady`, `review-state`, `review-dwell` and `second-check` of `web/e2e` passed together with the content of `8f209051a` (112), and 86 unit tests of the review and access pages.

**Not run:** the rest of the backend suite, the other specs of `web/e2e-http` and `web/e2e-team`, and the two scripts that generate the types (the join changes no backend file). `web/e2e-team/stage-pages.spec.ts`, named in the task, does not exist; the specs of this name are in `web/e2e` and `web/e2e-http`, and both ran. I did not look at the line page in a low window; `line-review.spec.ts` compares its positions at 911x412.

## After the examination of the pair (`70c53a98f`)

| Point | What it is now | Commit |
|---|---|---|
| P1 | A waiting pass ends as soon as a person moved the photo or changed its scale. The stage counts these acts; the page compares the number and nothing else. | `668c0f09a`, tests also `5e8c73231` |
| P2 | One browser case holds the sentence of `8f209051a`. | `5ce0fdc07` |
| P3 | The tool bar keeps its lines while the original loads, so the photo no longer jumps by 33 pixels. | `460abfb6c` |

### P1. A pass is no longer recorded after the photo was moved

`StageHandle` has one more function, `moves()`. It gives a number that changes when a person moves the photo or changes its scale. `useSeenPass` keeps the number of the first press. If the number is another one at the second press or at a look in between, the wait is over. `placeOn`, `follow`, `useResizes` and the reading of `.zs-content` are gone, and so is `useSeenPass.test.ts`, which tested only them. The hook has 146 lines instead of 238. No new time was added.

**Every place that sets the view** (`web/src/components/ZoomStage.tsx`; the 15 calls of `setView` on `70c53a98f`). `setView` now means an act of a person and counts; `place` puts the photo anew and does not.

| Line | What sets the view | Kind |
|---|---|---|
| 349 | the view is taken over from another frame when the stage opens | placed anew |
| 363 | the stage opens on a given part (`initialFrame`) | placed anew |
| 365 | fitted, as long as nobody moved the photo | placed anew |
| 368 | the frame has another size: the same centre stays in the middle | placed anew |
| 380 | the size of the original became known: the photo stays inside the frame | placed anew |
| 396 | plus and minus (key and button), Shift+0, the button "100%", double click | person |
| 417 | "맞춤", the key 0, double click, N after the last part, `fit()` | person |
| 438 | `goTo`: the key G, the mark, the button of the opening sentence | person |
| 450 | L, back to the last place | person |
| 472 | N, the next part | person |
| 493 | the wheel | person |
| 617 | two fingers | person |
| 627 | dragging | person |
| 738 | the arrow keys | person |
| 1287 | the small overview picture | person |

One line outside these calls also changes the view: when the size of the original arrives, the scale is converted to it (above line 349). That is placing anew and is not counted.

- **An act that changes nothing is not counted**, for example an arrow key at the edge of the photo or a click without dragging.
- **A `goTo` made by the page itself: there is none.** The only caller is `go` in `web/src/screens/inspection/ReviewSight.tsx`, and only clicks on the mark and on the button of the sentence call it. If a page made one, it would count as a movement.

**The number is never equal by chance.** One counter serves all stages of the window (`web/src/domain/moveCount.ts`), so a stage that opens starts with a number that no stage had before. While no stage is there, the page reads "none", which is also different.

| Page | What happens when the stage goes away during a wait |
|---|---|
| `ReviewMode` | while the page shows `review-image-wait` there is no stage, and the wait ends. The two branches that show a stage keep the same stage |
| `LineReview` | the same; a photo that cannot be loaded ends the wait there as well |
| `SecondInspectionCheck`, `SettlePanel` | they read the stage of the page around them, so the same holds |

A browser case removes the stage and opens it anew between the two presses, once with a movement before it. The second press asks again and records nothing.

**Counts.** Real backend, photos of 3,000x2,400 pixels at 100 %, the notice up for 0.8 seconds, then the acts and P. The number is passes recorded of tries. "New" is the content of `460abfb6c`. Both versions ran at the same time against one server.

| Case | Window | `70c53a98f` | New |
|---|---|---|---|
| (a) N, then P 170 to 300 ms later | 1093x614 | 5 of 60 | 0 of 60 |
| | 1140x700 | 9 of 60 | 0 of 60 |
| (b) the frame changes, a movement within 0.2 s, then P | 1093x614 | 36 of 36 | 0 of 36 |
| | 1366x768 | 36 of 36 | 0 of 36 |
| (c) two changes of the frame, a movement after each, then P | 1093x614 | 35 of 36 | 0 of 36 |
| | 1366x768 | 36 of 36 | 0 of 36 |
| (e) the window edge dragged in 24 steps with 6 movements, then P | 1093x614 | 8 of 16 | 0 of 16 |
| | 1366x768 | 16 of 16 | 0 of 16 |

An earlier set of (a), with the content of `668c0f09a`, that is without P3: 1 of 60 and 6 of 60 on the old head, 0 of 60 and 0 of 60 on the new.

(d), the assistant panel, on the fake adapter:

| Case | Window | `70c53a98f` | New |
|---|---|---|---|
| panel opened, photo moved 30 ms later, then P | 1366x768 | 21 of 24 | 0 of 32 |
| | 1920x1080 | 22 of 24 | 0 of 32 |
| panel opened, photo moved 150 ms later, then P | 1366x768 | 5 of 24 | 0 of 32 |
| | 1920x1080 | 10 of 24 | 0 of 32 |
| panel opened alone, then P (here "recorded" is right) | 1366x768 | 9 of 12 | 15 of 20 |
| | 1920x1080 | 12 of 12 | 20 of 20 |

**The panel opened alone still ends the wait now and then at 1366x768, on both heads.** The cause is not the number. When the panel opens there, the head of the page takes one more line and the photo frame gets its new height one step later. For about 30 ms the lower 28 pixels of the frame are below the window. The gate looks every 150 ms whether the whole photo is in view; when a look falls into that moment, the wait ends and the page asks again. This errs on the safe side, so I left it: the repair belongs to `useFitHeight`, which all editors use. In the test these looks are held while the panel opens; then the pass was recorded in 12 of 12 tries at each size on both heads.

**Tests.**

- `web/e2e/stage.spec.ts`: 22 acts of a person each change the number; placing anew, and acts that move nothing, keep it; the stage opened anew during a wait.
- `web/src/domain/moveCount.test.ts`, 2 cases. The acts are held in the browser and not in a unit test, because the unit tests of this repository have no page to act on.
- `web/e2e-http/stage-pages.spec.ts`: (a), (b), (c) and (e), 8 tries per run at each size.
- `web/e2e/stage-pages.spec.ts`: (d) at both sizes.

**Changed tests.** The two F1 cases "사진 칸의 높이가 달라져 …" have another trigger: the frame really changes and the stage is told about it late, so the photo is placed anew in them. Before, only the hook's own reading was held back, and that reading no longer exists. What they expect is the same. `useSeenPass.test.ts` is removed with the functions it tested. No other expectation changed.

**Two mistakes of mine in the new cases, found by counting.** After a change of the frame N begins at the corner where the photo already is and moves nothing, so (b) and (c) now use the arrow keys. A window that gets lower puts the frame outside for a moment, which ends a wait by itself; with it (c) gave 0 of 36 on the old head too and proved nothing. (b) and (c) now only make the window higher.

### P2. The sentence for a press that came too early

A corner of the photo is covered for 0.9 seconds and uncovered, and P is pressed at once: nothing is recorded and the page says that it was too early. The case passed in 20 of 20 repeats and fails with the gate of `6a6dbaf4d`.

### P3. The photo no longer jumps when N is pressed

**Cause.** While tiles load, the tool bar says "원본 해상도를 불러오는 중…". In a tight bar the value of the pixel was taken out for that time. At these two widths the bar then fitted into one line, and afterwards it needed two again.

**Repair** (`web/src/styles/zoom.css`, and 6 lines in `ZoomStage.tsx`). The pixel value keeps its place, invisible, and the words stand in it. The place of the coordinate is as wide as the longest coordinate of the photo. With "다시 받기" beside the words the older rule stays.

Heights of the photo frame through 20 presses of N, real backend, each tile 80 ms late:

| Window | `70c53a98f` | New |
|---|---|---|
| 1093x614 | 338 and 371, changed 4 times | 338 |
| 1140x700 | 317.75 and 350.75, changed 8 times | 317.75 |
| 1366x768 | 418.75 | 418.75 |
| 1920x1080 | 730.75 | 730.75 |

A second test compares the frame before and during the loading at every seventh width from 911 to 1,920 pixels and at the named ones. I ran it once with every single width; it passed. With the old styles it fails at ten widths from 1,064 to 1,120.

**What I looked at**, at 1093x614, 1140x700, 1366x768 and 1920x1080 on the real backend: the bar while the original loads at all four, and at rest at the first two. No text is cut or covers another. The mark "확대 필요" stands in the second line at the first two sizes, before and during the loading. While the words stand, the coordinate is up to 170 pixels further to the right at these two sizes; the line stays the same.

### For the builders of other branches

- `StageHandle` has one more function, `moves()`. The files that meet it: `web/src/components/ZoomStage.tsx`, `web/src/screens/inspection/useSeenPass.ts`, `ReviewSight.tsx`, `ReviewMode.tsx`, `LineReview.tsx` and the test page `web/e2e/stage-bench.tsx`. An object that stands in for the stage in a test needs the function too.
- In `ZoomStage.tsx` a new way for a person to move the photo has to call `setView`; anything that only places it anew has to call `place`.
- `SeenSource` no longer has `viewport`.
- The trunk is not merged here.

### What ran

On the content of `460abfb6c`. Nothing ran on the Mac.

| What | Where | Result |
|---|---|---|
| Type check, lint, all unit tests of the web part, build | hosted 51647377814 | green |
| `web/e2e`: `low-window`, `same-place`, `stage`, `second-check`, `stage-pages` | hosted 51648287106 | 135 passed, 0 failed |
| The same five | development server | 134 passed, 1 failed |
| `web/e2e-http/stage-pages.spec.ts`, with the new cases | development server | 18 passed |
| `web/e2e-team/stage-settle.spec.ts` | development server | 1 passed |
| Unit tests of `domain`, `inspection`, `access`, `components` and `styles` | development server | 987 passed |

**The one failure** is `stage.spec.ts`, "1366×768: 짧은 알림도 가장 넓은 알림도 …", a test that I did not change. 0.1 seconds after the message appears it measures the confirming buttons, and at times they are not on the page at that moment, right after the verdict was taken back. Repeated 50 times on each head: 2 failed on `70c53a98f`, none on the new one. So it is older than this change; I left it.

**Not run:** the backend suite (no backend file changed), the other specs of `web/e2e`, `web/e2e-http` and `web/e2e-team`, `web/e2e-assistant`, and case (d) on the real backend. I did not measure the counts on the line page, in the second check or in the settlement panel; they use the same hook, and their own tests passed (the line page in `web/e2e-http/stage-pages.spec.ts`).

## The points

### Point 1. The press at a pass (S179, S123)

**What happens now.** When a person presses the key or the button for a pass, the page reads the values of the photo stage at that moment (`web/src/screens/inspection/useSeenPass.ts:86`). A pure function decides which reasons hold (`web/src/domain/passReasons.ts:23`). There are three reasons:

| Name in the record | When | From where |
|---|---|---|
| `part` | the photo is enlarged and a part of it was never on the screen at this scale | the stage's `partNeverSeenAtThisScale` |
| `original` | the original did not arrive, or its size could not be read, or the page offers only a preview | the stage's `originalNotSeen` |
| `judgement` | the pass goes against the model or an earlier person; on the line page always | the rule that was there before |

If no reason holds, the first press records. If at least one holds, the first press records nothing, **one** notice lists all of them, and the second press records. There are never more than two presses, however many reasons hold. The rule is the same in the three pages: `ReviewMode.tsx:585`, `SecondInspectionCheck.tsx:328`, `LineReview.tsx:203`.

- A pass at the fitted view is not asked for the reason `part`. It is asked for `original`.
- A pass is **not** asked merely because the photo was never enlarged. The opening sentence and the mark of point 2 say that; the record of point 3 keeps it.
- A reject never asks, also while a pass is armed.
- A key before the photo was visible for 0.4 seconds records nothing, as before. The second press also counts only 0.4 seconds after the notice appeared.
- "다시 받기" loads the original again. For tiles that did not arrive the button is the one the stage already has. For an original whose size could not be read I added one with the same name to the tool bar (`ReviewSight.tsx:120`).

**When the armed state ends.** It ends when the person moves or zooms the photo, goes to another photo or takes back a verdict. The next press at a pass is then a first press again. It also ends by itself when no reason is left, for example because the original arrived; then one press records.

**Choices I made where there was room.**

- *Moving the photo while armed starts over.* The person looks at something new, so the notice may no longer be true. The cost is one more press for somebody who looks once more and then passes.
- *A new reason while armed is added to the same notice*, and the 0.4 seconds start again so that it can be read. Without this the second press would confirm something the person was never told.
- *A resized window does not count as moving.* The stage counts what a person does to the photo; that the photo is placed anew in a new frame is not counted.
- *If a page has a photo but its values cannot be read, the reason is `original`.* Nothing is known about what was seen, so the page asks instead of passing silently.
- *Sorting into kinds asks nothing.* There is no pass or reject there. The values are still recorded.
- *The panel in which a manager settles two opinions says the same sentences.* A settlement to 합격 always took two presses and a written reason. Its notice now begins with the sentences of `part` and `original` when they hold, and ends with its own (`SettlePanel.tsx`, the same `useSeenPass`). Moving the photo starts it over, and a new reason is said first, as on the other pages. A settlement to 불합격 still takes one press. The record keeps the reasons; on the line page it is not sent, as for the confirmation.

**Tests.** `web/src/domain/passReasons.test.ts` (which reason holds when). `web/e2e/stage-pages.spec.ts:53` and the tests after it at 1366x768 and 1920x1080: part seen, moved, every part seen, reject, two reasons in one notice, second check. `web/e2e-http/stage-pages.spec.ts:260` against a real backend at both sizes, with photos of 2,400x1,800 pixels: tiles that never arrive, "다시 받기", a size that cannot be read, both reasons, and what the server recorded each time. The line page is in the last test of that file. `web/e2e-team/stage-settle.spec.ts`: the settlement on a real team server at both sizes, with the whole photo seen, a part seen, and the original missing as well; the photo moved while the notice stands; a reject with one press; what the server recorded.

### Point 2. The smallest defect and the needed scale (S110, S210, S119, S170, S225 C6)

**The size of the smallest defect.** The server answers `GET /api/v2/projects/{id}/smallest-defect` (`backend/api/v2/smallest_defect.py:190`). There are two sources, and the smaller one counts:

- **Measured on the labels** of confirmed photos, in detection and segmentation projects. For boxes it is the short side of the smallest box; a turned box counts with its own short side. For painted areas the largest connected region of each class counts, with the short side of the box around it, if that is at least 3 pixels; a photo in which no class reaches 3 pixels counts its largest region. The smallest photo counts. The answer names the photo.
- **Stated by a manager** in the project settings, card "찾아야 하는 가장 작은 불량 크기" (`web/src/screens/access/SmallestDefectCard.tsx`). It is a whole number from 1 to 10,000 pixels. An empty field takes it back.

A classification project has labels for whole photos only, so there the size is stated or unknown.

**Photos of different resolutions.** Each photo is measured in its own pixels and nothing is scaled. A box of 9 pixels on a small photo and one of 9 pixels on a large photo count the same. If a project mixes cameras, the smallest number of pixels decides for all photos. That errs on the side of asking for more enlargement.

**A limit of the painted areas.** A painted edge can leave crumbs of a pixel or two, so not every region counts. A small defect beside a larger one **of the same class** in the same photo is therefore not measured. The settings card of such a project says so and names the way out, the stated size. A small defect beside a larger one of another class is measured since the second round. The examiner compared the rules on twelve public sets of masks: today's gives 3 to 9 px, the old one gave 3 to 28 px, and counting every region from 3 px would give 3 px nearly everywhere, so the mark would no longer tell projects apart.

**A label below one pixel counts as one pixel** on the page (`web/src/domain/neededScale.ts`): the original has nothing smaller, and the needed scale would have no end.

**An open review page keeps the size it was given.** It asks again when a review is opened and the last answer is older than a minute; getting the focus does not make it ask, because the application switches that off for all pages (`web/src/main.tsx`). A size that a manager states on another computer, or a new smaller label, therefore counts on an open page only after the review is opened again.

**What it costs with 100,000 confirmed photos** (measured on the development server with a made-up catalogue):

| Case | Time |
|---|---|
| Boxes, first question (three boxes on each photo) | 0.9 s |
| Boxes, the next questions, while the answer is kept | 0.008 s |
| Painted areas, once all sizes are known | 0.26 s, then 0.008 s while the answer is kept |
| Measuring one painted area for the first time, old rule | 0.16 ms at 100x100, 9.7 ms at 1,600x1,200, 86 ms at 5,000x4,000 |
| The same with the new rule and 1, 3, 10 classes in the photo | 10, 13, 18 ms at 1,600x1,200; 109, 160, 258 ms at 5,000x4,000 |

Each painted area is opened once for each revision of its label and its size is kept in a small file of the project. One question measures for at most about 1.5 seconds (the longest took 2.1 seconds) and then says that it is not complete; the page asks again. With 100,000 areas of 1,600x1,200 pixels the first measurement therefore adds up to about 16 minutes while somebody has a review open. During this time the size found so far is used, and with none found yet the page says nothing about the size. After that only changed labels are measured. A kept answer may be up to 20 times as old as it took to make, so for 100,000 boxes a new smallest label counts after at most about 20 seconds.

**Who may state it.** Everybody who may open the project reads the size. Only an administrator or a manager of the project may state it; the route checks this itself (`smallest_defect.py:200`). The change is written into the project's access history with the name, the old and the new value. `access.py` is not changed.

**The needed scale** is 12 divided by the size, **rounded up to a whole per cent** (`web/src/domain/neededScale.ts:21`). A defect of 11 pixels needs 109.09 %; the page says 110 %, G goes to 110 %, the record counts from 110 %, and the tool bar can show 110 %. Without the rounding the page would say 109 %, and a person who stops there would have too little.

What the page says follows from how large the smallest defect is at the fitted view:

| Smallest defect at the fitted view | Sentence once at the opening | Mark in the tool bar | G and the button of the sentence |
|---|---|---|---|
| below 6 browser pixels | "이 프로젝트의 가장 작은 불량은 이 크기에서 보이지 않습니다. 확대하여 확인하십시오." | "확대 필요 G" | go to the needed scale |
| 6 to 12 | "이 프로젝트의 가장 작은 불량은 이 크기에서 알아보기 어렵습니다. 확대하여 확인하십시오." | "확대 필요 G" | go to the needed scale |
| size unknown, photo below 100 % | "사진이 화면에 맞게 n%로 줄어 보입니다. 작은 불량은 확대해야 보입니다." | "축소 표시 G" | go to 100 % |
| 12 or more, or size unknown and photo at 100 % or more | nothing | nothing | G goes to the needed scale, or 100 % |

When the size is unknown, somebody who may state it also reads "찾아야 하는 가장 작은 불량의 크기는 프로젝트 설정에서 정합니다." with a link to the card.

- The sentence appears once when a review opens and stays on that photo until it is closed or the photo is left. It appears again only if a later photo is worse than what was said before. The mark stays on every photo to which it applies.
- The second check and the line page open a new page for each photo. Opening the next one within 30 seconds counts as the same review, so the sentence is not repeated for every photo (`ReviewSight.tsx:32`). The 30 seconds are my choice.
- If the model marked a place, G goes to the first marked place at the needed scale (C6). On photos where the page does not tell the model's opinion, G goes to the middle, because the place would give the opinion away. The heat map of an anomaly model gives no area, so G goes to the middle there too.
- Every photo opens fitted. L brings back the last scale and place. Both come from the stage.
- The percentage at which the photo is shown comes from the stage's values, not from the text in the tool bar. It is rounded down, like the tool bar; below 10 % it has one decimal, which the tool bar has not.
- The hint "원본은 … 픽셀입니다 …" for photos above 2,560 pixels is removed (`messages.ts`, `inspectPixels`; `ReviewMode.tsx`). It named the size of the photo, not what can be seen.
- No sentence says that a pass confirms the absence of defects of some size.

**The 100 % button.** Its label on the page is "100%". When the size of the original is not known it reads "미리 보기 크기". I did not change it.

**A limit that cannot be removed in the page.** If the display of the computer is set above 100 % and the browser zoom below 100 % by the same factor (125 % with 80 %, 150 % with 67 %, 200 % with 50 %), the browser reports a pixel ratio of about 1, as on an ordinary display. The page cannot tell the two apart. "12 browser pixels are what the eye gets" therefore holds only at a browser zoom of 100 % or more. The card in the settings says that the needed scale is counted for a browser zoom of 100 %, a sentence for the manual is below, and the record keeps `devicePixelRatio`.

**Tests.** `web/src/domain/neededScale.test.ts` (labelled, stated and unknown; pixel ratios 1, 1.25, 1.5, 2; the rounding for every size from 1 to 2,000 pixels). `backend/tests/test_smallest_defect_2026_12_24.py` (what counts as labelled, the smaller one, one test for each role). `web/e2e-http/stage-pages.spec.ts:165` opens 5,000x4,000 and 1,600x1,200 photos at both window sizes. In the same file, line 413: at a browser zoom of 50 % (pixel ratio 0.5) a person presses + until the tool bar says 300 %, goes back to the whole photo and passes; no reason of the photo is asked and the record has no mark of a pass without enlargement. Line 450: the same for a defect of 11 pixels and 110 %. `web/e2e/stage-pages.spec.ts:170` states a size in the settings.

### Point 3. The record (S128)

Each confirmation carries, beside the visible time that was already there, an object `seen` (`web/src/domain/seenRecord.ts:9`, on the server `backend/api/v2/seen_values.py`):

| Field | Meaning |
|---|---|
| `fittedScale`, `scale`, `largestScale` | the fitted scale, the scale at the press, the largest scale used on this photo |
| `neededScale` | the needed scale; null if the size of the smallest defect is unknown |
| `shareSeenAtNeededScale` | how much of the photo was seen at the needed scale or larger; null if it is unknown |
| `shareSeenAtScale` | how much of the photo was seen at the scale of the press |
| `passWithoutEnlargement` | "확대 없이 합격": a pass on a photo on which the smallest defect, of **known** size, is below 12 browser pixels at the fitted view and of which no part was seen at the needed scale. Null for a reject and when the needed scale is unknown |
| `originalNotSeen` | why the original was not seen, or null |
| `overlayOn`, `adjusted` | whether boxes or areas lay on the photo; whether brightness or contrast was changed |
| `reasons`, `betweenPressesMs` | what the notice said before the second press, and the time between the presses |
| `windowWidth`, `windowHeight`, `devicePixelRatio` | the window |

**No verdict depends on it.** `test_seen_values_2026_12_24.py:52` sends the same pass with good values, with bad values and without values, and the verdict is the same. If a field is unknown, has a wrong type or is out of range, the whole object is dropped and the decision is stored without it: what decides nothing must not hold back a reject. The log says that it happened, not what was sent. An agreement then has null in this place, as for everything that was not sent. The values survive the recovery of a lost record. A person who must not see the first opinion does not get them.

The object is left out of the description of the route that the assistant reads (`SkipJsonSchema`), as it is for `partChecked`. Otherwise the assistant's approval card would refuse a confirmation because it shows a field without a label.

**Where it lies.** For a verdict it is in the record of the photo (`overrideHistory` in the decisions). For the agreement of a second person it lies in the project's state beside the visible time of that answer, because an agreement writes no verdict of its own.

**The line page does not send it yet.** Its route in `line_inference.py` would silently drop the field, and that file was not to be changed. "At the merge" says which three lines are needed. Until then no line record has these values.

**A photo that is opened again.** What was seen belongs to the photo while it is open; the page keeps no memory of an earlier opening. If the original did not arrive, the person leaves the photo and opens it again, one press at the fitted view records the pass as long as the stage knows of no missing original. The record then says "확대 없이 합격" if the needed scale is known.

### Point 4. The list of keys

The list of keys (the "?" button) names N, L and G on every review page: `web/src/messages.workscreen.ts:28`. The key 0 was already in the part about the photo. The keys themselves belong to the stage; no page binds them.

- N: "확대한 채 다음 부분 보기 (마지막 부분 다음에는 전체 사진)"
- L: "마지막으로 쓴 배율과 자리로 보기"
- G: "가장 작은 불량을 알아볼 수 있는 배율로, 모델이 표시한 자리부터 (크기를 모르면 100%)"

## Every Korean sentence that is new

| Where | Sentence | When |
|---|---|---|
| Notice at a pass | 사진의 일부만 보았습니다. N으로 다음 부분을 보거나 0으로 전체 사진을 보십시오. | enlarged, and a part was never on the screen at this scale |
| Notice at a pass | 원본을 보지 못했습니다. ‘다시 받기’를 누르면 원본을 다시 받습니다. | the original or its size did not arrive; this and the sentence above also in the notice of a settlement to 합격 |
| Notice at a pass | 이 화면은 미리 보기만 제공하므로 원본은 보지 못했습니다. | the page has only a preview |
| Notice at a pass, last sentence | 그래도 양품이 확실할 때만 ‘합격으로 확정’(P)을 한 번 더 누르십시오. | when the notice has no reason of the judgement; that one already ends with the same request. Name and key are those of the button on the page |
| Opening | 이 프로젝트의 가장 작은 불량은 이 크기에서 보이지 않습니다. 확대하여 확인하십시오. | below 6 browser pixels |
| Opening | 이 프로젝트의 가장 작은 불량은 이 크기에서 알아보기 어렵습니다. 확대하여 확인하십시오. | 6 to 12 browser pixels |
| Opening | 사진이 화면에 맞게 n%로 줄어 보입니다. 작은 불량은 확대해야 보입니다. | size unknown and photo below 100 % |
| Opening, only for somebody who may state the size | 찾아야 하는 가장 작은 불량의 크기는 프로젝트 설정에서 정합니다. | together with the sentence above |
| Opening, buttons | n%로 확대 (G), 안내 닫기 | with each opening sentence |
| Tool bar, mark | 확대 필요, 축소 표시 | below 12 browser pixels; size unknown and below 100 % |
| Tool bar, button | 다시 받기 (description: 이 사진의 원본 크기를 다시 묻고 원본을 받습니다.) | the size of the original could not be read |
| Settings, title and field | 찾아야 하는 가장 작은 불량 크기 / 크기(원본 사진의 픽셀) | always |
| Settings, explanation | 검토 화면이 이 크기의 불량을 알아볼 수 있는 배율을 안내합니다. 이름표에서 잰 크기와 다르면 작은 쪽을 씁니다. 비워 두면 이름표에서 잰 크기만 씁니다. | always |
| Settings, explanation | 필요한 배율은 브라우저 배율 100%를 기준으로 계산합니다. 검토하는 동안 브라우저 배율을 100%로 두십시오. | always |
| Settings | 이름표 기준 가장 작은 불량: n px · (name of the photo) | a size was measured |
| Settings | 이름표에서 가장 작은 불량을 재는 중입니다. | still measuring, none found yet |
| Settings | 이름표에서 잰 크기가 없습니다. 위치나 영역을 표시하고 확인한 사진이 있어야 잽니다. | nothing to measure |
| Settings, only in a project with painted areas | 같은 사진에서 같은 유형의 더 큰 불량 옆에 있는 작은 불량은 재지 않습니다. 더 작은 불량을 찾아야 하면 크기를 직접 정하십시오. | always |
| Settings | 1에서 10,000 사이의 정수를 입력하십시오. / 저장했습니다. | wrong input; saved |
| Server, refusal | 프로젝트 담당자만 찾아야 하는 가장 작은 불량의 크기를 정할 수 있습니다. | a role that may not state the size |
| List of keys | the three lines for N, L and G quoted under point 4 | every review page |

**Two help texts corrected, for the term pass.** `web/src/messages.review.ts:186` (the line under the confirm buttons) and `web/src/messages.workscreen.ts:120` (the list of keys) said when a pass takes one press and when two. Since point 1 that was incomplete. Both now read: "모델이 양품으로 본 사진은 한 번, 모델이 불량으로 봤거나 판정하지 못한 사진, 확대한 뒤 일부만 보았거나 원본을 보지 못한 사진 등은 안내가 뜬 뒤 한 번 더". The coordinator compared the old text on 22 branches; no other branch changes it.

## For the manuals (not changed here)

The coordinator confirmed that the sentences stay here and that the manual audit places them.

`docs/manual/inspector.md`, in the part about small defects (step 6), instead of the present explanation of the 2,560 pixels, which stays true only for the button "새 창에서 사진 보기":

> 검토를 열면 가장 작은 불량이 지금 크기에서 보이는지 한 번 안내합니다. `확대 필요`나 `축소 표시`가 도구 막대에 있는 사진은 맞춤 크기만으로 판단하지 말고 `G`를 눌러 필요한 배율로 보십시오. 모델이 표시한 자리가 있으면 그 자리부터 보입니다. `N`은 확대한 채 다음 부분으로 옮기고, `0`은 전체 사진으로, `L`은 마지막으로 쓴 배율과 자리로 돌아갑니다.
>
> 확대한 채 사진의 일부만 보았거나 원본을 받지 못했으면 합격을 처음 누를 때 기록하지 않고 사유를 안내합니다. 안내를 읽고 양품이 확실할 때만 한 번 더 누르십시오. 불합격은 언제나 한 번에 기록합니다.
>
> 검토하는 동안 브라우저 배율을 100%로 두십시오. 브라우저 배율을 100%보다 낮추면 안내보다 더 확대해야 작은 불량이 보일 수 있습니다.

`docs/manual/quality.md`, a new part beside "검사 영역":

> **찾아야 하는 가장 작은 불량 크기.** `프로젝트 설정`에서 원본 사진의 픽셀로 정합니다. 담당자와 관리자만 바꿀 수 있습니다. 검토 화면은 이 크기의 불량이 화면에서 12픽셀이 되는 배율을 안내합니다. 확인한 이름표에서 잰 크기가 더 작으면 그 크기를 씁니다. 이 값은 판정을 바꾸지 않으며, 합격이 그 크기의 불량이 없음을 보증하지 않습니다. 필요한 배율은 브라우저 배율 100%를 기준으로 계산합니다.
>
> 이름표의 크기는 박스의 짧은 변으로 잽니다. 비스듬한 가는 긁힘을 감싼 박스는 짧은 변도 긁힘의 폭보다 훨씬 크므로 잰 크기가 실제보다 큽니다. 영역으로 칠한 이름표도 영역을 감싼 상자의 짧은 변으로 재므로 같습니다. 이런 불량이나, 같은 사진에서 같은 유형의 더 큰 불량 옆에 있는 작은 불량을 찾아야 하면 크기를 직접 정하십시오.

In the table of keys of `quality.md` the line "`사진 보기`" gets `N`, `L` and `G`.

## At the merge

Every file that existed before and is changed here. The files of the photo stage itself came with the merge of `fx-stage-1` and are not listed. The branches are those that the tool `who-changes` names on 2026-12-24. `fx-secondcheck-1` is still named there, but its state `4c1eb8729` is already in this branch; only what it commits later is open.

**The merge of `fx-secondcheck-1` (`299a0c49a`) has one hunk that is unlike both parents:** the parameters of `change_decision` in `backend/api/v2/inspection.py`, which now end in `records=None, seen=None`. That was also the only conflict. `undo_inspection` keeps its parameter `records` and both uses, `attach_second_checks` keeps its call of `review_claims.agreed_by`, and the undo of the second check sends `records` and does not touch `seen`. Running the two scripts that generate the types changes nothing. The files that came with that branch and are not changed here are listed in its own report (`secondcheck-report-2026-12-24.md`).

| File | What changed | Branches that change the same file |
|---|---|---|
| `backend/assistant/decision_preview.py` | half a line: a request that names `seen` is refused | `ft-lineorig-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-astra-1`, `au-copy-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `backend/api/v2/decision_records.py` | `seen` read beside `visibleMs` (2 lines); taken out for the reader who must not see it (1 line) | `fx-linehard-1`, `rc-drift-1`, `rc-perf-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-astra-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `fx-deploy-1`, `fx-winline-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `backend/api/v2/inspection.py` | import of two new files; one line that joins the route of the size; `seen` in `Review` and `Settlement`; the parameter `seen` of `change_decision` and the line that stores it; `seen=body.seen` in two calls | `fx-linehard-1`, `rc-drift-1`, `ft-regionalign-1`, `rc-admin-1`, `rc-perf-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-astra-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `au-manual-a`, `ft-adminops-1`, `ft-upgradecmp-1`, `fx-deploy-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `au-copy-1`, `fx-winline-1`, `lk-series-1`, `fx-startfolders-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `backend/api/v2/record_recovery.py` | a recovered record keeps `seen` (2 lines) | none |
| `backend/api/v2/review_queue.py` | import; `seen` in `Action`; `seen=body.seen` in two calls | `fx-linehard-1`, `rc-drift-1`, `ft-lineorig-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `fx-deploy-1`, `ft-resultcounts-1`, `ft-labelask-1`, `fx-winline-1`, `fx-undokeys-1`, `fx-lowwindow-1`, `fx-classboard-1`, `fx-secondlabel-1`, `fx-labelio-1` |
| `src/renderer/services/generated/apiTypes.ts` | generated: run `scripts/generate_api_types.py` again after the merge | `fx-linehard-1`, `rc-drift-1`, `ft-regionalign-1`, `rc-admin-1`, `rc-perf-1`, `ft-lineorig-1`, `ft-linetime-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `au-manual-a`, `ft-adminops-1`, `ft-upgradecmp-1`, `fx-deploy-1`, `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `fx-winline-1`, `ft-winclient-1`, `fx-startfolders-1`, `fx-undokeys-1`, `fx-lowwindow-1`, `fx-classboard-1`, `fx-secondlabel-1`, `fx-labelio-1` |
| `web/src/api/fake/index.ts` | one property `smallestDefect` and its import | `rc-admin-1`, `rc-perf-1`, `ft-lineorig-1`, `ft-linetime-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ft-upgradecmp-1`, `fx-deploy-1`, `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `fx-startfolders-1`, `fx-undokeys-1`, `fx-lowwindow-1`, `fx-classboard-1`, `fx-secondlabel-1`, `fx-labelio-1` |
| `web/src/api/generated.ts` | generated: run `scripts/generate_web_api_types.py` again after the merge | `fx-linehard-1`, `rc-drift-1`, `ft-regionalign-1`, `rc-admin-1`, `rc-perf-1`, `ft-lineorig-1`, `ft-linetime-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `au-manual-a`, `ft-adminops-1`, `ft-upgradecmp-1`, `fx-deploy-1`, `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `au-manual-b`, `fx-winline-1`, `ft-winclient-1`, `lk-series-1`, `fx-startfolders-1`, `fx-undokeys-1`, `fx-lowwindow-1`, `fx-classboard-1`, `fx-secondlabel-1`, `fx-labelio-1` |
| `web/src/api/http/index.ts` | one property `smallestDefect` and its import; `seen: guard.seen` in the two calls that send a verdict and a settlement | `rc-admin-1`, `rc-perf-1`, `ft-lineorig-1`, `ft-linetime-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `fx-startfolders-1`, `fx-undokeys-1`, `fx-lowwindow-1`, `fx-labeledit-1`, `fx-classboard-1`, `fx-secondlabel-1`, `fx-labelio-1` |
| `web/src/api/inspection.ts` | **interface `DecisionGuard`**: one optional property `seen` beside `visibleMs`, and the import of its type | `ft-regionalign-1`, `rc-perf-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ft-resultcounts-1`, `au-copy-1`, `fx-startfolders-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `web/src/api/types.ts` | one property `smallestDefect` and its import | `rc-admin-1`, `rc-perf-1`, `ft-lineorig-1`, `ft-linetime-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `fx-classboard-1`, `fx-secondlabel-1`, `fx-labelio-1` |
| `web/src/messages.review.ts` | one line in `reviewFlow.keys` (see the note on the term pass) | `fx-linehard-1`, `rc-perf-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ft-resultcounts-1`, `ft-labelask-1`, `au-copy-1`, `fx-winline-1`, `fx-undokeys-1`, `fx-lowwindow-1`, `fx-classboard-1`, `fx-secondlabel-1`, `fx-labelio-1` |
| `web/src/messages.ts` | `inspectPixels` removed (2 lines) | `rc-perf-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-astra-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1`, `au-copy-1`, `ft-winclient-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `web/src/messages.workscreen.ts` | `SEE_KEYS` and one line in each of the six lists of the review pages; the line of the key P in `reviewBinary` (see the note on the term pass) | `rc-guard-1`, `fx-secondcheck-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `web/src/screens/access/ProjectSettings.tsx` | one import and one line beside `RegionCard`, with the property `painted` | `rc-admin-1`, `rc-guard-1`, `fx-secondcheck-1`, `au-copy-1`, `fx-undokeys-1`, `fx-lowwindow-1`, `fx-secondlabel-1` |
| `web/src/screens/access/SecondInspectionCheck.tsx` | `press` before an answer is sent; the notice; the values with the answer; the opening sentence comes through `ReviewMode` | `rc-guard-1`, `fx-secondcheck-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `web/src/screens/inspection/LineReview.tsx` | `useReviewSight` and `useSeenPass`; `press` before a verdict; the notice; the properties of the stage; the panel gets `seen` with the guard | `fx-linehard-1`, `ft-lineorig-1`, `rc-guard-1`, `fx-secondcheck-1`, `au-copy-1`, `fx-winline-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `web/src/screens/inspection/SettlePanel.tsx` | `useSeenPass` in the place of its own rule for the first press; its notice; the fourth value of `onSettle` | `fx-secondcheck-1`, `rc-astra-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `web/e2e-http/operation.spec.ts` | the expectation of the removed hint (R1) | `ft-resultcounts-1`, `au-copy-1`, `fx-startfolders-1`, the join |
| `web/src/screens/inspection/ReviewMode.tsx` | `useReviewSight` and `useSeenPass` after `hasOverlay`; `press` in the function that confirms; the notice; the sentence at the top of `.review-notes`; `ReviewImage` takes `sight` for both stages; the hint about 2,560 pixels removed | `rc-perf-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ft-resultcounts-1`, `au-copy-1`, `fx-smallrows-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `web/src/screens/inspection/useConfirmGate.ts` | one optional property `seen` in `ConfirmGuard` and the import of its type | `rc-guard-1`, `fx-secondcheck-1`, `fx-undokeys-1`, `fx-lowwindow-1` |
| `web/src/screens/inspection/useDecisions.ts` | **function `record()`**: the optional parameter `seen` beside `visibleMs` and the line `seen,` in the guard, and the import of its type | `rc-perf-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ft-resultcounts-1` |

**The photo stage itself** is changed since the examination of the pair: `web/src/components/ZoomStage.tsx` and `web/src/styles/zoom.css`. `StageHandle` has one more function, `moves()`; the files that meet it are named in the section on that examination.

**What the line route needs** (`backend/api/v2/line_inference.py`, not changed; `fx-linehard-1`, `ft-lineorig-1` and `fx-winline-1` work on it):

1. In `LineConfirmation`, beside `visibleMs`: `seen: seen_values.Hidden = None`.
2. Beside `event["visibleMs"] = body.visibleMs`: if `body.seen` is not None and there is a verdict, `event["seen"] = body.seen.model_dump()`.
3. Where `visibleMs` is taken out for a reader who must not see it: the same for `seen`.
4. In `web/src/domain/seenRecord.ts`: `LINE_ROUTE_TAKES_SEEN = true`, and the last lines of the last test in `web/e2e-http/stage-pages.spec.ts`, which expect that nothing is sent.

**`fx-lowwindow-1` is merged**, see the section on the join.

**Not only the text has to agree at the merge.** A branch that adds a new way to confirm a pass on a review page has to call `press` of `useSeenPass` before it records. Otherwise that way has no notice. A branch that changes the order of the hooks in `ReviewMode.tsx` has to keep `hasOverlay`, `useReviewSight` and `useSeenPass` in this order.

## What is not built, and why

- **A strict setting is an open question to the owner.** In such a setting a pass would ask, or be refused, until the whole photo was seen at the needed scale. The default is the behaviour of this branch: the needed scale asks nothing. **So a defect that is too small for the fitted view can still be passed with one press. The page says so in the sentence at the opening and in the mark, and the record says "확대 없이 합격".** If the owner wants it, the reason goes into `web/src/domain/passReasons.ts`: one name in `PASS_REASONS`, one line in `passReasons`, one field in `PassFacts` (the needed scale and the share seen at it, which `useSeenPass` already reads), and one sentence in `web/src/messages.seen.ts`. The three pages do not change. The same place serves S124.
- **The line page does not send the record**, see above.
- **The mark "확대 없이 합격" is stored but shown on no page and in no report.** The brief asked for the record.
- **If the server cannot say the smallest size, the page treats it as unknown.** It then says that the photo is shown reduced. While the answer is on its way, usually for a moment, neither sentence nor mark is there, and a pass in that moment is recorded without a needed scale.

## What I looked at myself

**The review of an inspection.** I opened the real pages on the development server with photos I had made: 5,000x4,000 and 1,600x1,200 pixels, plain grey with a thin grid, no defect. A script opened each case at 1366x768 and 1920x1080, took a picture and measured the boxes. I read six of the 24 pictures myself and the measurements of all. The pictures are not in the repository. This was before the last merge of the photo stage; since then the tool bar rounds its number down, and nothing else in these pictures changes.

| Case | 1366x768 | 1920x1080 |
|---|---|---|
| Size unknown, 5,000x4,000 | "... 10%로 줄어 보입니다 ...", mark "축소 표시" | the same with 18% |
| Size unknown, 1,600x1,200 | the same with 34% | the same with 60% |
| 4 pixels, both photos | "... 보이지 않습니다 ...", "300%로 확대", mark "확대 필요" | the same |
| 24 pixels, 5,000x4,000 | "... 보이지 않습니다 ...", "50%로 확대" | the same |
| 24 pixels, 1,600x1,200 | "... 알아보기 어렵습니다 ...", "50%로 확대" | nothing, 15 browser pixels at the fitted view |
| 60 pixels, 5,000x4,000 | "... 알아보기 어렵습니다 ...", "20%로 확대" | the same, at 10.9 browser pixels |
| 60 pixels, 1,600x1,200 | nothing | nothing |
| Pass, part seen | one notice below the buttons | the same |
| Pass, original missing, fitted | one notice, "원본 미수신" and "다시 받기" in the tool bar | the same |
| Pass, both | one notice with both sentences and one request | the same |

- The opening sentence lies in a line of its own above the photo (since the join in the side column when the window is at most 560 pixels high), the notice in the column on the right. **Neither covers the photo, and no text is cut.** The tool bar stays in one line in every case, also with "다시 받기" and the mark together.
- **The opening sentence costs 48 pixels of height.** At 1366x768 the photo is 418 pixels high instead of 466 while the sentence is open. "안내 닫기" gives them back.
- At 1366x768 the notice with both reasons pushes the help text under the buttons down, so its end has to be scrolled to. The buttons and the notice are fully visible.
- Looking found one fault: the link to the settings stopped with the new card half below the window at 1366x768, because the cards above it filled later. This is corrected (`SmallestDefectCard.tsx`) and has a test.

**The second check and the line page**, after the merge of `fx-secondcheck-1`, on a real server with accounts, with the same two kinds of photo and at both window sizes. The second check was opened by a second person with the role manager, once without the first verdict on the page ("합격", "불합격") and once with it ("판정에 동의", "다른 의견"; only the large photo). A script took 22 pictures of the second check and 16 of the line page and measured the boxes in all of them. I read three pictures of each page myself.

| Case | Second check, 1366x768 | Second check, 1920x1080 | Line page, 1366x768 | Line page, 1920x1080 |
|---|---|---|---|---|
| Size unknown, 5,000x4,000 | "... 11%로 줄어 보입니다 ...", "축소 표시" | the same with 19% | the same with 13% | the same with 20% |
| Size unknown, 1,600x1,200 | the same with 38% | the same with 64% | the same with 43% | the same with 69% |
| 4 pixels, both photos | "... 보이지 않습니다 ...", "300%로 확대", "확대 필요" | the same | the same | the same |
| Pass, whole photo seen | not opened | not opened | one notice with the sentence of the line page only | the same |
| Pass, part seen | one notice: the part, then the sentence about the verdict | the same | the same | the same |
| Pass, part seen and original missing (5,000x4,000) | one notice with all three sentences and one request | the same | not opened | not opened |
| Size of the photo area while the opening sentence is shown | 952x467 | 1506x779 | 952x525 | 1506x837 |

- On both pages neither the sentence nor the notice covers the photo, no visible text is cut, the tool bar stays in one line and the page itself does not scroll. The buttons and the whole notice are visible in every case.
- The request names the button of the page: "‘합격’(P)", "‘판정에 동의’(A)" or "‘합격으로 확정’(P)".
- **At 1366x768 the right column of the second check is longer than the window.** "맡기 해제" always lies below the edge, and the column has to be scrolled to reach it. This is so without a notice too; the notice pushes it further down by 37 to 126 pixels. On the line page this button is at the top and always visible.
- "‘판정에 동의’(A)을 한 번 더 누르십시오" has the wrong particle after the button's name ("을" instead of "를"). The sentence was there before this branch and I did not change it; it belongs to the term pass.

**The second round: the settlement and the settings card**, on a real server with accounts, photos of 2,400x1,800 pixels, both window sizes. I read one picture of the settlement and one of the card myself, and the measurements of all eight.

| Case | 1366x768 | 1920x1080 |
|---|---|---|
| Settlement, whole photo seen | the sentence of the settlement only | the same |
| Settlement, part seen | the sentence of the part, then that of the settlement | the same |
| Settlement, original missing as well | three sentences, one request, notice 137 pixels high | the same |
| Card in a project with painted areas | the new sentence below the measured size, nothing cut | the same |

In every case of the settlement the button "한 번 더 누르면 합격으로 정리" and the whole notice are visible, nothing covers the photo and the page itself does not scroll. In a project without painted areas the card does not have the sentence. The card, reached by the link, stops 16 pixels below the head of the page.

I did not look at a real defect on a real photo or at a screen with a display scale other than 100 %. The missing original on the line page is covered by the tests only.

## What ran

"Server" is the development server. "Hosted" is a machine of the public test service; the number is that of the run. Nothing ran on the Mac.

**The second round:**

| What | Where | Result |
|---|---|---|
| Type check, lint, all unit tests of the web part, build | hosted 51535766123 | green |
| The eleven specs of `web/e2e` named below, and `project-access` | hosted 51516634567 | 153 passed |
| `web/e2e-http`: `stage-pages`, `review-state`, `line-review`, `viewer`, `line-confirm-click`, `operation` | hosted 51531859042 | 22 passed |
| `web/e2e-team`: `second-check`, `second-check-undo`, `line-review`, `waiting-pass`, `review-claude-guard`, `stage-settle` | hosted 51530699292 | 8 passed |
| The 33 backend test files that name `visibleMs` and `test_smallest_defect_2026_12_24` | hosted 51517616353 | 1,340 passed, 69 expected failures |
| `test_acceptance_route_matrix` | server | 6 passed |
| `test_review_security_third_fx_verdictout_1_2026_12_22` | server | 1 passed, 1 expected failure |
| The two scripts that generate the types of the interface | server | no difference to the files in the branch |

The web, http and team runs are at `62820f6f5`. The browser and pytest runs are at `2d114d2f1`; between the two only `web/e2e-team/stage-settle.spec.ts` changed, which neither of them runs.

**Failures on the way:**

- **One answer 409 whose cause I do not know.** In the first hosted team run (51510139109, at `2d114d2f1`; 7 passed, 1 failed) the server refused the first reject of the inspector in the new `stage-settle.spec.ts`. The spec had not kept the code of the answer. I first took it for a photo that the model had decided without a re-check, and changed the spec for that case (`62820f6f5`); the hosted repeat does not support this, there the model asked for a re-check and the request was the same as before. The repeat passed, and so did the runs of the spec on the server. A loop on the server with four trainings and eight photos each gave 32 rejects, all accepted. The spec now prints the server's answer if a reject is refused.
- The first hosted run of `web/e2e-http` (51511085402; 21 passed, 1 error) lost the connection (`EPIPE`) while `viewer.spec.ts` uploaded a photo of 20 megapixels. The spec passed on the server and in the hosted repeat.

**After the merge of `fx-secondcheck-1`** (commit `299a0c49a`):

| What | Where | Result |
|---|---|---|
| Type check, lint, all unit tests of the web part, build | hosted 51488289906 | green |
| The eleven specs of `web/e2e` named below | hosted 51488759035 | 137 passed |
| `web/e2e-http`: `stage-pages`, `review-state`, `line-review`, `viewer`, `line-confirm-click` | hosted 51489484868 | 18 passed |
| `web/e2e-team`: `second-check`, `second-check-undo`, `line-review`, `waiting-pass` | hosted 51492719549 | 6 passed |
| The 33 backend test files that name `visibleMs` (with `test_secondcheck_undo_2026_12_24`; one more only on the server, below) and `test_smallest_defect_2026_12_24` | hosted 51493919143, at `0a5a187ee`, which differs only in this report | 1,323 passed, 69 expected failures |
| `test_review_security_third_fx_verdictout_1_2026_12_22` | server | 1 passed, 1 expected failure |
| The two scripts that generate the types of the interface | server | no difference to the files in the branch |

**After the last merge of the photo stage** (commit `544cd09d8`; `e8ccb5f87` differs from it only in line breaks of two files):

| What | Where | Result |
|---|---|---|
| Type check, lint | server | no findings |
| All unit tests of the web part | server | 2,217 passed |
| `web/e2e`: `stage-pages`, `review-dwell`, `review-state`, `review-steady`, `crosscheck-review-guard`, `review-claude-guard`, `second-check`, `adopt`, `stage`, `viewer`, `line` | server | 137 passed |
| `web/e2e-http/stage-pages` (real backend, a small model trained for it) | server | 6 passed |
| `web/e2e-http`: `stage-pages`, `review-state`, `line-review`, `viewer`, `line-confirm-click` | hosted 51478756363 | 18 passed |
| The eleven specs of `web/e2e` named above, at `e8ccb5f87` | hosted 51482766199 | 137 passed |
| `web/e2e-team`: `second-check`, `second-check-undo`, `line-review`, `waiting-pass`, at `e8ccb5f87` | hosted 51484628472 | 6 passed |

**Before that merge, at `e829a2053` or a commit named here.** The merge changed no backend file.

| What | Where | Result |
|---|---|---|
| The 33 backend test files that name `visibleMs` (one more only on the server, next line) and `test_smallest_defect_2026_12_24` | hosted 51464618780 | 1,316 passed, 69 expected failures |
| `test_review_security_third_fx_verdictout_1_2026_12_22` | server | 1 passed, 1 expected failure |
| `test_acceptance_route_matrix`, `test_project_roles`, `test_assistant_decision_preview` | server | 1,295 passed; no line had to be added to the route matrix |
| The two scripts that generate the types of the interface | server | no difference to the files in the branch |
| `web/e2e-http`: `stage-pages`, `review-state`, `line-review`, `viewer`, `line-confirm-click`, at `4c41de998` | hosted 51458534799 | 16 passed |
| `web/e2e-team`: `second-check`, `second-check-undo`, `line-review`, `waiting-pass` | hosted 51462476910 | 6 passed |
| The eleven specs of `web/e2e` named above, at `c753d5d90` | hosted 51456457552 | 129 passed, 1 failed |

**The failures on the way, and what they were.**

- The one failure in run 51456457552 was my own new test of the second check. It waited for a sentence the page does not have. It is corrected and passes.
- One test of `stage.spec` ("조각: 다시 받기가 성공한 뒤에만 본 것이 늘고 값과 안내가 풀린다") failed once on the server before the last merge. It opens the stage's own test page, without code of this branch. It passed 16 of 16 times when repeated. The author of the stage has corrected the test since (`ff9088e9c`), and it passes after the merge.
- The hosted web check (51463889839) stopped at the formatting of `web/src/screens/inspection/SecondCheckNotice.test.tsx`, a file that came with the base. `fx-secondcheck-1` has formatted it (`f96508ad4`), and **the hosted web check is green since the merge** (51488289906).

**The whole backend suite was not run**, and neither were the browser specs that are not named here.
