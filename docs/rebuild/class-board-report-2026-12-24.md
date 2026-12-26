# Sorting photos into kinds: what was changed, and how it was checked (2026-12-24)

This report is for a reader who was not part of the work. It covers the board on which people sort the photos of a
classification project into kinds (사진과 이름표), and the enlarged photo that opens from it (크게 보기).

The rule behind every point: a defect must not be missed. A photo of a defect must never be stored as 양품 without
the person meaning it, and having seen what they replaced.

The work covers the rows S246, S249, S251 with S194, S253, S254 and S255 (sections 1 to 7), and S267, S268 and S269
(section 8, with what was changed after the examiner's entry). The branch is `fx-classboard-1`, built on `ft-labelask-1` at 665c57706. Nothing was merged.

## 1. What a person notices now

- A number key means the same kind for as long as the enlarged photo is open. If somebody adds a kind meanwhile, it
  gets the next free number and the page says which.
- A label that came with an import and that nobody has checked is shown on the board and in the enlarged photo.
  Giving the same label confirms it. Giving another label asks first.
- Moving more than ten photos at once asks first and says how many of them were never displayed. The move can be
  taken back.
- In the enlarged photo, "이전" opens the photo that was just labelled, and Z takes the last label back.
- A key that is pressed while a label is being saved is applied to the photo it was pressed on, or the page says that
  it was not applied.
- Creating the first kind no longer ends on "요청한 사진을 찾을 수 없습니다".

## 2. Point by point

"Unit" is `web/src/domain/labelWalk.test.ts`. "Backend" is `backend/tests/test_class_board_2026_12_24.py`. "Browser"
is `web/e2e-http/class-board.spec.ts` (real backend) and "team" is `web/e2e-team/class-board.spec.ts` (team server
with two accounts). Every browser and team test runs at 1366x768 and at 1920x1080.

### 2.1 A key means one kind (S246)

The server now sends the kinds in the order in which they were created (`backend/api/v2/label_order.py`). Until now
the order was alphabetical, so a kind whose name sorts first took key 1 and pushed all others on by one. The board, the
buttons and the keys all use the one order. The enlarged view also holds its own list of keys while it is open
(`holdKeys` and `keyOf` in `web/src/domain/labelWalk.ts`).

What was chosen where the decision left room:

- **One order everywhere: creation.** What this changes: in new projects the board no longer lists kinds
  alphabetically. A project from an earlier version keeps the order its board showed until now, because an update must
  not move a key either. New kinds go to the end there too.
- A kind keeps its place when it is renamed on the server. Inside a view that is already open, a kind that somebody
  else renames appears as a new kind at the end, and its old number stays empty. An empty number does nothing.
- There are nine keys. A tenth kind has no key, and the message says so.
- The order travels as a list, because a browser always puts names like "2" and "10" first in an object.
- The page learns of a kind added by somebody else when it next reads the project, which is at the latest after the
  next label. Until then the new kind has no button and no key.

Tests: unit "숫자 키"; backend, the four tests on the order; browser (a), which presses 3 after 기포 was added and reads
이물 from the server; team, 30 photos sorted while a second account adds a kind.

### 2.2 An imported label is seen (S249)

The board says how many photos carry an imported label and which ones, for example "가져온 이름표가 있는 사진 2장 · 미확인
(긁힘 2장)". It also names imported labels for which no kind exists yet. Each photo shows "가져온 이름표: 긁힘 · 미확인" under
its thumbnail and in the head of the enlarged view. Another label asks "가져온 이름표는 '긁힘'입니다. '양품'으로
바꾸시겠습니까?"; nothing is stored before the answer (`moveQuestion`, and `moveTo` in `ClassificationBoard.tsx`).

- The question also comes for two to ten photos if at least one of them carries a different imported label.
- Suggestions that came from the line (`labelSource` "field") are not counted here. They have their own screen.

Tests: unit "옮기기 전의 물음"; backend, the test on the imported label; browser (b), which also presses a key while the
question is open and proves that nothing is stored.

### 2.3 Many photos ask first and can be taken back (S251)

More than ten photos ask "사진 76장을 '양품'으로 옮깁니다. 이 가운데 16장은 화면에 표시된 적이 없습니다." A photo counts as displayed
when its thumbnail was drawn on this page or when it was opened enlarged. It does not mean that somebody scrolled to it.

After the move a bar at the bottom of the page offers "되돌리기" and stays until it is closed. It was first placed at the
top of the board. The pictures showed that somebody who has scrolled down would not see it there. While photos are
selected, the selection bar takes its place. Up to ten photos offer the same in the short message, which is visible for
eight seconds.

**The undo is one request**, `POST /api/v2/projects/{id}/photos/move/undo` (`backend/api/v2/label_undo.py`). A second
ordinary move could not do it: a move confirms what it stores, so a photo nobody had checked would come back as checked
and its imported label would be lost.

**What happens when it fails halfway:** the server writes all photos in one step and uses the same journal as the
ordinary move. A failure leaves every photo as the move left it. The page then says "한 장도 바뀌지 않았습니다" when the server
refused with a reason, and "되돌리기의 결과를 받지 못했습니다" when no answer arrived, because then it cannot know.

**When only a part can be taken back:** a photo that somebody changed after the move keeps its present label. The
person reads the numbers: "사진 12장 가운데 11장의 이름표를 되돌렸습니다. 1장은 옮긴 뒤에 바뀌어 지금 이름표를 유지했습니다."

**Who may take a move back:** only the person who made it. A recorded miss cannot become good through an undo without
the second person that rule asks for.

**What an undo does not bring back.** If the move ended somebody's claim on a photo (맡은 사진), the claim stays ended.
The correction record that the move wrote (`labelCorrections`) stays as well, so the history shows a correction whose
label no longer stands. The bar with "되돌리기" goes away at the next move, also when that move is a small one; after
that, this move can no longer be taken back from the page.

**How long the record of a move is kept, and what is in it.** It can be used for 24 hours. Rows older than that are
deleted at the next move in the same project, so in a project where nobody moves anything they stay on the disk longer.
The record is the table `label_undo` in the catalogue of the project. For each photo it holds: the photo's id, the
revision after the move, the time, the user name of the person, the earlier label, the earlier file name, the label that
was given, the earlier revision, how many renames the project had, and the earlier values of `split`, `labelSource`,
`pendingLabel`, `reviewed`, `reviewedBy` and `reviewedAt`. It holds no picture.

Tests: seven backend tests, among them a failure in the middle, a photo changed since, another person, and a viewer;
browser (c) with 76 photos, compared with the server before and after; browser, 12 photos of which one was changed since.

### 2.4 Z and "이전" (S194, S254)

A photo that was labelled in this view keeps its place in the view although it left the list on the board. "이전" therefore
opens it, "다음" returns the same way, and the position ("2 / 6") no longer shrinks. The photo shows its label, and a
line says which photo Z will take back. Z takes back the last label given in this view, opens that photo, and can be
pressed again for the one before (`viewOrder`, `nextToLabel`, `takenBack`, `web/src/screens/data/useLabelWalk.ts`).

- After a label the next photo **without a label from this view** opens. If none follows, the view stays on the photo
  just labelled. Before, it went back to an earlier photo or closed, and Z would then have had nothing to act on.
- The view forgets its path when it is closed.

Tests: unit "이전과 다음" and "되돌리기"; browser (e).

### 2.5 A key during a save (S253)

The first of the two allowed ways was built, because it can be proved. One key is kept if it was pressed on **another**
photo than the one being saved. It is stored for that photo and for the revision that was on the screen. All other keys
are refused with a visible sentence: a key on the photo that is being saved, a second waiting key, a key that would need
a question, and a key pressed before the photo was visible (`pressDuringSave`).

A key on the photo being saved is refused because it may have been meant for the next photo. If the first save fails,
the kept key is not stored either, and the page says so. It also says so when the person leaves the page first.

Tests: unit "저장하는 동안 누른 키"; browser (d), which holds back the server's answer; browser, a first save that fails.

### 2.6 No error page after a stored label (S255)

**Cause.** Every write on the board answers with a freshly read board, and that contains only the first 60 photos of each
kind. A photo opened from 오늘 can lie behind them. `DataScreen.tsx` read "not in the part that was loaded" as "not in the
project" and replaced the page. The label had been stored correctly.

**Repair.** The page remembers that it found the requested photo once. After that, its absence from a loaded part is no
error (`DataScreen.tsx` 131 and 233-236). A photo that was never found still gives the message.

Test: team, a photo at place 66 of 70, taken over from 오늘, then three kinds created. With the old `DataScreen.tsx` the
same test fails at both sizes right after the first kind.

## 3. Keys of the enlarged photo

1 to 9 (kinds), S (select), Z (take back), the arrows, `[`, `]`, Home, End and Esc. N, L and G are not used, so they stay
free for the photo stage. This branch does not ask anywhere whether a photo was seen at full size.

## 4. At the merge

Line numbers are those of the base 665c57706. A trial merge with ds-simple-1, ft-evalsheet-1, ft-resultcounts-1 and
au-copy-1 gives no conflict in the hand-written files of this list.

| File | My lines | Lines of waiting branches |
| --- | --- | --- |
| `ClassificationBoard.tsx` | 5, 26, 50, 61, 175, 194, 231, 304-307, 340, 435-491, 580, 594, 636, 649, 773, 946, 955, 1098, 1103, 1223, 1268-1295 | ds-simple-1: 52, 80, 223, 316, 700, 706, 1027, 1050-1060, 1216-1226, 1244, 1248. ft-evalsheet-1, ft-resultcounts-1, au-copy-1: 52, 80, 223, 700, 706, 1216-1226 |
| `DataScreen.tsx` | 130, 232 | the same four: 19, 452, 495, 499-515 |
| `web/src/api/types.ts` | 10, 102, 276, 907 | ds-simple-1: 61, 280, 919, 993. ft-evalsheet-1: 2, 891, 993. ft-resultcounts-1: 2, 655, 690, 693, 891, 993. au-copy-1: 34, 175, 993, 1065, 1068, 1145. ft-lineorig-1, ft-linetime-1: 56, 879. rc-explain-1, fx-evalinput-1, fx-evalsplit-1: 7, 579-656, 887, 1132, 1180 |
| `web/src/api/http/serverTypes.ts` | 102, 134 | rc-explain-1, fx-evalinput-1: 212. fx-evalsplit-1: 15, 118, 212 |
| `web/src/api/http/mapping.ts` | 257, 262, 273, 293 | ds-simple-1: 296. ft-resultcounts-1: 5, 10, 433, 468, 530-577. rc-explain-1, fx-evalinput-1, fx-evalsplit-1: 533, 541 |
| `web/src/api/http/index.ts` | 19, 559 | ft-lineorig-1, ft-linetime-1: 13, 1844. rc-explain-1, fx-evalinput-1, fx-evalsplit-1: 24, 66, from 1147. ds-simple-1: 47, 247-466, 619 on. Others from 619 on |
| `backend/api/v2/routes.py` | 1324 (`photo_counts`), 1391 (`_record_corrections`) | ds-simple-1: 1297, 1303, 1675. fx-evalsplit-1: 1260, 1440. rc-guard-1, fx-secondcheck-1: 1473 |
| `backend/api/v2/photo_pages.py` | 212 | ds-simple-1: 194, 206, 251. rc-drift-1: 216. rc-astra-1: 246, 249, 260 |
| `backend/api/v2/__init__.py` | 137, directly after `label_requests` | insertions for other routers near the same place |
| `web/e2e-http/photo-work.spec.ts` | 564, 617, 658-662 | ds-simple-1: 138, 362, 374 |
| `web/e2e/data-ux.spec.ts` | 75 | ds-simple-1: 131 |
| `web/e2e-http/label-confirmation.spec.ts` | the helper `moveAll`: it moves 100 photos, which now asks first (S251), so it answers the question | nobody |
| `web/src/components/PhotoLightbox.tsx` | 26, 27, 162, 165, 289 | nobody |
| `web/src/styles/data.css` | 614 | fx-labelio-1: 831. Merges without a conflict |
| `generated.ts`, `apiTypes.ts` | generated | many. Run both generators again after the merge |

- `photo_counts` in `routes.py` was changed instead of `view_counts` in `photo_pages.py`, so that `photo_pages.py` has one
  hunk only. The coordinator was told. No answer to that detail had arrived.
- ds-simple-1 shows its question about 양품 in the same bar at the bottom as "되돌리기". After the merge, look at the two side
  by side at 1366x768.
- No sentence in `messages.ts` was changed, and none became unused.

Expected values changed in existing browser specs (S254 with S194, allowed by the coordinator):

| Place | Before | Now |
| --- | --- | --- |
| `photo-work.spec.ts` 564 | `2 / ${6 - i}` | `${i + 2 - round * 2} / ${6 - round * 2}` |
| `photo-work.spec.ts` 617 | `4 / 4` | `5 / 5` |
| `photo-work.spec.ts` 658 | `part-2.png` | `part-3.png` |
| `photo-work.spec.ts` 659 | `toHaveText` | `toContainText`, same sentence: the line about Z now follows it |
| `photo-work.spec.ts` 662 | `2 / 2` | `4 / 4` |
| `data-ux.spec.ts` 75 | `1 / ${before - 1}` | `2 / ${before}` |

The checks of what the server stored, and of the number of writes, are unchanged. In `label-confirmation.spec.ts` the helper
that moves 100 photos now answers the new question (S251).

## 5. What was run

The whole backend suite was not run. "Server" is the development server.

| What | Where | Result |
| --- | --- | --- |
| The 37 backend test files that name a changed module or the move of photos | hosted, run 51415092947, at b1e2a9d9b (the backend did not change after it) | 2079 passed, 0 failed, 13 skipped |
| Nine backend files closest to the change: class_board, label_requests, crosscheck_labelask, acceptance_route_matrix, v2_photo_work, v2_photo_organize, api_v2_upload_controls, api_v2_label_exchange, acceptance_kill_label | server | 182 passed |
| Web typecheck, lint, all unit tests | server | clean; 2082 passed in 210 files |
| `e2e-team`: class-board, photo-work, roles, label-confirmation | server | 23 passed |
| `e2e-http`: class-board, label-confirmation | server | 15 passed |
| `e2e-http`: photo-work, all 22 cases | server | 22 passed |
| `e2e-http`: organize, exchange, data-readiness, folders, patch, today-single | server | 57 passed. In the same run label-confirmation failed, because its move of 100 photos now asks first. The spec was adapted and passes in the row above |
| `e2e`: data-ux, smoke, contracts, photo-screen-toast, toast-bars, viewer, organize, photo-work, label-quality, exchange, work-layout, label-confirmation, narrow | server | 79 passed |
| `e2e-http`: journey, photo-work, class-board, label-timing | hosted, run 51429254688, at 969ada139 | 54 passed, 1 failed (see below) |
| The failed journey case alone | server | 1 passed |
| Counter-check: the team test with the old `DataScreen.tsx` | server | 2 failed, as intended |
| `mvg web` (typecheck, lint, unit tests, build) | hosted | run 51427839189, at 969ada139: passed |

The one hosted failure is "이상 영역 찾기: 양품 학습, 시험, 기준 미리 보기와 기록된 자동 합격 예외 허용" in `journey.spec.ts`. The hosted
machine has no engine for that training, and the same case fails there on the base (run 51168269356).

## 6. What I looked at

Synthetic photos at 1366x768 and 1920x1080, as pictures taken by the browser tests on the development server. I judged
pictures, I did not operate the screens by hand. The pictures are not in the repository.

- **30 photos sorted while a second account adds a kind.** The new key is named under the photo and the other buttons do
  not move. The board afterwards shows ten photos in each of the three kinds and the empty fourth one at the end.
- **An import of labels and the board afterwards.** The line with the count stands above the kinds. At 1366x768 the
  thumbnails themselves are below the visible part, so there the line is what a person sees first. The question over the
  enlarged photo is readable and the safe answer has the focus.
- **The large move and its undo.** The question shows both numbers. Two faults were found in the pictures and repaired:
  the undo stood at the top of the page, out of sight after scrolling, and then its bar was laid out in three rows.
  Now it is one row at both sizes, also with the long sentence about a partial undo.

## 7. Left for later

- The fake backend (`web/src/api/fake`) has no undo, so the button does not appear there. Another branch changes its file.
- The labelling guide in the manual does not describe the new keys and questions. `au-manual-b` changes that file.
- If a label was stored but reading the board afterwards fails, the page still reports the move as failed. This was so
  before this branch.
- Records of moves older than a day are deleted only at the next move in the project (see 2.3).

## 8. After the examiner's entry

The examiner sent the branch back at 8b2e6a5c9. Every point below is a commit of its own. The new browser cases are in
`web/e2e-http/class-board.spec.ts`, run at both sizes and read what was stored from the server. No server file and no
existing expected value was changed.

| Point | Commit | What it does |
| --- | --- | --- |
| The last photo | 2a1dbc2f1 | A digit key no longer overwrites the label just given |
| The double click | 238f3f05f | The second click never labels the next photo |
| The rare states | 561b1c75f | Browser assertions for their sentences |
| This report | dd937aee8 | Undo, `data.css`, `label-confirmation.spec.ts` (2.3 and 4) |
| S268 | 61145d6e9 | The conflict panel names the photo and its present label |
| S269 | d89141b81 | Each "선택한 N장 이동" button has its own name |
| S267 | a56f7f677 | The empty page says that a server folder can be used |
| The team test | c6d5616c4 | It leaves nothing behind for later tests (8.6) |

Second return, at a8b6275f0:

| Point | Commit | What it does |
| --- | --- | --- |
| End and Home; the double click on "되돌리기" | f87a7c76e | Neither key ends the rule of 8.1 without leaving the photo. One double click takes back one label |
| Photos of a conflict that were not read | 4067d4f57 | The panel gives their number |
| The reason for staying | deb0bb620 | The line is true when more photos follow |

### 8.1 The last photo

When no photo follows, the view stays on the photo that was just labelled. From that moment a line says: "이 목록의 마지막
사진입니다. 이 사진에는 방금 '긁힘'을 붙였습니다. 바꾸려면 Z로 되돌린 뒤 다시 붙이거나 아래 이름표 단추를 누르십시오." A digit key then stores
nothing and sends nothing. The same line turns into the refusal, begins with "누른 키는 적용하지 않았습니다." and is announced as
an alert. The rule is `afterGiving` and `refusedAtStay` in `web/src/domain/labelWalk.ts`.

- A click on a label button works as before. So does Enter or Space on a focused button, because that is a named button.
- The rule ends with Z and with leaving the photo. End on the last photo and Home on the first do not leave it. **A photo that is opened again with "이전", or the last photo after
  going away and coming back, takes a new label from a digit key, as every labelled photo does.**
- The view can also stay on a photo that is not the last one, when all later photos were labelled in this view, or when
  the next page of photos has not arrived. The rule holds there too. The line then begins with the reason (`stayReason`):
  "이어서 이름표를 붙일 사진이 없습니다.", "다음 사진을 아직 읽지 못했습니다.", or, when the photos arrived after the label was stored,
  "다음 사진은 → 키로 여십시오." The last two follow a failed read and last only a moment. They are covered by unit tests, not
  by a browser case.

Cases: two photos (refusal of 2, 1 and 3 in a row, End and then 2, Z, a new label, a refusal again, a click, "이전", and back), and a list of
one photo. Both count the requests the page sent.

### 8.2 The double click

A click counts for the photo and the button on which its series of clicks began. The browser counts the series
(`event.detail`), so there is no time constant of ours (`strayClick` in `labelWalk.ts`). The page says: "앞 사진에서 이어 누른
것이어서 이 사진에는 이름표를 저장하지 않았습니다. 붙이려면 단추를 다시 누르십시오."

- The price: somebody who clicks the same button photo after photo, faster than the double-click time of the
  computer, reads this sentence instead of labelling. The digit keys have no such limit.
- If the second click comes while the first label is still being saved, the button is off. Nothing is stored and nothing
  is said, because the photo has not changed yet.
- A double click on "되돌리기" in the enlarged photo takes back one label. The page says: "이어 누른 것이어서 이름표를 더 되돌리지
  않았습니다. 하나 더 되돌리려면 단추를 다시 누르십시오." To ignore a click that began on another photo was not enough. On the last
  photo the first click takes back the label of the photo that is open, so the photo does not change. The series is
  therefore tied to the label that the button takes back (`aim` in `PhotoLightbox.tsx`). The case covers both ways.

### 8.3 The second half

**S267.** The empty page of a classification project shows "이름표가 있는 폴더 가져오기", in the place and the pattern of "박스가 있는
폴더 가져오기" in detection, with one sentence on folders of the server. It opens the import drawer that was already there. The
case imports a photo from a registered folder and reads its label from the server.

**S268.** The refusal of the server carries neither the file nor the label. It did not need a new field: the page reads the
board again after a refusal, and that answer has both. Photos whose revision rose since the move was sent are named:
"p-40.png · 그사이 '양품'으로 바뀌었습니다. 전에는 이름표가 없었습니다." (`web/src/domain/moveConflict.ts`).

- A photo that is not among the photos the board loads first is read by itself, three at most. In a move of many photos of
  which more than three are outside that part, or when a read fails, the panel says how many are left: "지금 이름표를
  확인하지 못한 사진이 1장 더 있습니다."
- The sentence does not say who changed the photo, because no answer says it.
- Two faults were found on the way and repaired. After a conflict in the enlarged photo the focus went back to the
  thumbnail, and on a scrolled board the panel stayed out of sight. Then the fixed head of the page covered its first
  line. The panel is now brought to the middle, and the test checks that nothing covers it.

**S269.** The name for a screen reader is, for example, "선택한 3장을 '긁힘'으로 이동". The visible text is unchanged.

### 8.4 What I looked at

Pictures from the browser tests with synthetic photos, at 1366x768 and 1920x1080.

| State | What I saw |
| --- | --- |
| The last photo, staying and refusing | One line at both sizes, larger than the message about the saved label above it. The refusal is red. In the first pictures it was smaller than the line it replaced and the photo moved by three pixels; repaired |
| The double click | The red sentence names photo 2, above it the message about photo 1. Photo 2 shows "이름표 없음" |
| The undo refused with a reason | At 1366 the bar has two lines and fits just above the lower edge; at 1920 one line. "되돌리기" is still offered |
| The undo without an answer | One line, no "되돌리기", only "닫기" |
| The question for several photos | Three sentences in three lines; the count of the differing labels is in the middle |
| An imported label without a kind | One line above the kinds, at both sizes |
| A tenth kind | The sentence is readable. With nine kinds "되돌리기" moves to a second row at 1366; at 1920 all are in one row. The tenth kind has no button in the enlarged photo, so its photos are moved on the board |
| The kept key that was not stored | Two red lines, one for each photo |
| The conflict panel | The file and the label are in the second line. The whole panel is visible at both sizes |
| The conflict panel with three names and a number | Seven lines and the two buttons, all visible without scrolling at both sizes |
| "선택한 N장 이동" | Unchanged to the eye |
| The empty page and the drawer | At 1366 everything down to the sentence about the server is visible without scrolling |

### 8.5 At the merge

New since section 4. A trial merge with ds-simple-1, ft-evalsheet-1, ft-resultcounts-1, au-copy-1, fx-labelio-1 and
fx-secondlabel-1 gives no conflict in a hand-written file that this branch changes.

| File | My new lines (base) | Waiting branches |
| --- | --- | --- |
| `ClassificationBoard.tsx` | 34, 46, 257, 288, 757, 1098 and inside the hunks of section 4 | as in section 4 |
| `DataScreen.tsx` | 371 | as in section 4 (nearest: 452) |
| `ImportStates.tsx` | 6, 36, 40, 60-61 | nobody |
| `PhotoLightbox.tsx` | 11, 18, 27, 102, 165, 289 | nobody |
| `data.css` | 614 | fx-labelio-1: 831 |

### 8.6 What was run

No backend file changed, so no backend test was run again. This first table belongs to the first return; the product did
not change between a56f7f677 and a8b6275f0. The runs of the second return follow below.

| What | Where | Result |
| --- | --- | --- |
| `mvg web` (typecheck, lint, unit tests, build) | hosted, run 51440469765, at a56f7f677 | passed |
| `e2e-http`: class-board, data-readiness, photo-work, label-confirmation, photo-import-checks, journey | hosted, run 51441084475, at 1583b0e5d | 109 passed, 1 failed: the anomaly case of section 5, which cannot end on a hosted machine |
| That case alone | server | 1 passed. An earlier try failed because two of my runs shared one folder for results |
| `e2e-http`: organize, exchange, folders, patch, today-single, label-quality | server | 50 passed |
| `e2e`: the 13 specs of section 5, explanation, enhancement | server | 86 passed |
| `e2e-team`: class-board, label-correction, photo-work, label-quality | hosted, run 51444569284, at 1583b0e5d | 13 passed, 1 failed (see below) |
| The same four, after the repair | server, at c6d5616c4 | 14 passed |

The failed team case was "분류의 첫 불량과 두 번째 양품을 첫 사람의 누락으로 세지 않고 반려 의견을 사진과 함께 연다" in `photo-work.spec.ts`. The
cause was the test of this branch, not the product. `e2e-team/class-board.spec.ts` left two projects with waiting photos
on the shared team server. They took four of the five rows that the queue on 오늘 shows first, and the row of the other
test was folded away. The test now deletes its projects (c6d5616c4). `photo-work.spec.ts` was not changed.

After the second return, all at 95f282f30, which contains every change to the product and to the tests:

| What | Where | Result |
| --- | --- | --- |
| `mvg web` | hosted, run 51452946262 | passed |
| `e2e-http`: class-board, 20 cases at two sizes | hosted, run 51454120329 | 40 passed |
| `e2e-team`: class-board, label-correction, photo-work, label-quality | hosted, run 51456769855 | 14 passed. This is the hosted proof for c6d5616c4 |
| `e2e-http`: photo-work, data-readiness | server | 32 passed |
| `e2e`: data-ux, viewer, photo-work, contracts, explanation | server | 38 passed |

### 8.7 Seen, not changed

- The server builds some of its refusals from two halves that do not fit in Korean ("이름표를 되돌릴" + "할 수 없습니다"). It
  concerns `_refuse_while_busy` in `routes.py` and about ten callers, `label_undo.py` of this branch among them. The page
  replaces these sentences with its own, so people read them only in other clients.
- Read in the code, not tried: when the next page of photos cannot be read, the enlarged photo asks for it again as soon
  as the failure arrives (the effect with `onNearEnd` in `PhotoLightbox.tsx`). While the server keeps failing, the
  requests and the messages would repeat without a pause. This was so before this branch.
