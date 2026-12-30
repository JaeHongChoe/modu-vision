# Report: proposed boxes (branch `fx-proposals-1`, 2026-12-24)

**Head of the code: `44202c3aa` (second round, section 9).** Base: `d07536ddf`. Sections 1 to 8 describe the first round, whose code head was `e139a3158`; line numbers in them are of that head. Where the second round changed something, the sentence says so.

The work covers what a person meets when a machine has already drawn boxes on a photo in `사진과 이름표`. There are two kinds of such boxes. One kind comes from a trained model (`사전 박스`). The other comes from similar places in the photos or from photos that were already confirmed (`초안`). No server file was changed.

Paths without a folder are in `web/src/screens/prelabel/`. "The new browser spec" is `web/e2e-http/proposal-boxes.spec.ts`. It runs against a real backend core. Every one of its cases with a size in the title runs at 1366x768 and at 1920x1080.

## 1. The points

| Point | State | Where | Test that proves it |
| --- | --- | --- | --- |
| S285 the confirm button says what it stores | built | `ProposalViews.tsx` 294–322, `useProposalReview.ts` 131–148 and 224, `web/src/messages.proposals.ts` 32–41 | (a) `사전 박스 네 개를 모두 제외하면 확인 단추와 답이 불량 없음으로 저장한다고 말한다`; `목록을 읽은 뒤 다른 사람이 박스를 지운 사진은 불량 없음이라고 말하기 전에는 확인되지 않는다` |
| S294 the buttons keep their place | built | `ProposalViews.tsx` 86–166 and 194–277, `web/src/styles/proposals.css` | (b) `하나를 채택해도 아래 단추는 그 자리에 있고, 다음 사진은 맨 위에서 시작한다` |
| S293 one name for each kind | built, except in files of waiting branches | section 2 | (c) `사전 박스와 초안이 함께 있으면 이름과 순서를 말하고, 모두 채택은 강조하지 않는다` |
| The lost first press of `모두 채택` | cause found, repaired | `web/src/screens/data/LabelDrafts.tsx` 165–181 and 248–261 | `사전 박스를 채택해 덮인 초안은 목록에서 빠지고, 모두 채택은 한 번에 보이는 초안만 저장한다`; `목록에 보이던 초안을 다른 곳에서 먼저 처리했으면 아무것도 저장하지 않고 이유를 말한다` |
| S274 numbers on the dashed boxes | built | `web/src/screens/data/LabelDrafts.tsx` 1089–1105, `web/src/styles/drafts.css` 52–55 | (d) `초안 한꺼번에 확인: 점선 박스의 번호가 목록의 번호와 같다` |
| S300 hide boxes below a limit | not built, as agreed; one sentence added instead | section 4 | `찾은 불량보다 잘못된 박스가 많은 기준은 만들기 단추 옆에서 말한다`; `proposalRules.test.ts` |
| S301 | left as it is | – | – |

### S285: what the button stores

While the photo has no box, the button reads `불량 없음으로 확인 완료` and the key is still C. The sentence above it says: "이 사진에는 채택한 사전 박스가 없습니다. 불량이 없으면 '불량 없음으로 확인 완료'를 누르고, 불량이 있으면 박스를 그리십시오." After the confirmation the panel says "…님이 불량 없음으로 확인했습니다." and no longer asks for anything.

With boxes on the photo the button keeps its wording, `사진 확인 완료`. The answer now names the number of boxes: "…님이 확인을 완료했습니다. 저장된 박스는 2개입니다." That number is read from the server's record, not from the screen.

One more case was closed. If another person deletes a photo's last box after the page was loaded, the page still shows that box and the button says `사진 확인 완료`, but the server would store a photo without a box. The button now compares the number of boxes on the screen with the number the server reported. If they differ it confirms nothing, reads the photo again and says why. The person then sees `불량 없음으로 확인 완료` and can decide again. The comparison is by number of boxes only; a box that was moved elsewhere is not noticed here.

### S294: the place of the buttons

- The panel now has one row for each proposed box, with its own `채택` and `제외` (since the second round these decide only in the marked row, section 9). A decided row stays, says `채택함`, `고쳐서 채택함` or `제외함`, and its buttons are off.
- The room for the sentence and the confirm button under the list has a fixed height. Notices that disappear after a decision (overlap warnings, the sentence about the two kinds) keep their room while the photo is open.
- With more than four boxes the list scrolls inside its own frame, and the marked row is always brought into sight.
- On each photo the panel starts at its top.
- **One movement is intended.** When the last box of a photo is decided and the confirm button would lie below the window, the panel scrolls just far enough to show it. At 1366x768 this happens with four boxes (42 pixels); with two boxes nothing moves.

### The cause of the lost first press of `모두 채택`

The server leaves out a `초안` that covers a saved box of the same kind (overlap of one half or more; `valid_drafts` in `backend/api/v2/label_drafts.py`). When a person accepted a box of the model, such a `초안` was gone on the server, but the page did not read its list again and still showed it. `모두 채택` then sent every number on the list, including the one that no longer existed. The server refuses the whole photo in that case, so nothing was stored. The page read the list again, the numbers changed, and the second press worked.

This was shown on the unchanged page: hosted run 51411770563, the page listed three and the server had two.

The repair has two parts. The page reads the list again as soon as the saved boxes of the photo change. If a press is still refused, for example because a colleague was faster, the page says that nothing was stored, how many entries are gone and how many are left. It says so beside the list and as a message, with the file name.

## 2. The two words

| Word | Meaning |
| --- | --- |
| `사전 박스` | a box a trained model has drawn and nobody has accepted yet |
| `초안` | a mark made from similar places or from confirmed photos that nobody has accepted yet |

`제안` is no longer used for either of them in the places below.

| Place | Before | Now |
| --- | --- | --- |
| Label on the photo | 제안 1 · 우선 | 사전 박스 1 · 우선 |
| Count above the list | 확인 대기 1개 / 제안 2개 | 확인 대기 1개 / 전체 2개 |
| Spoken line for screen readers | 제안 1 · 긁힘 · 점수 93% | 사전 박스 1 · 긁힘 · 점수 93% |
| Names of the arrow buttons | 이전 제안, 다음 제안 | 이전 사전 박스, 다음 사전 박스 |
| Button that hides the others | 선택한 제안만 | 선택한 사전 박스만 표시 |
| Sentence for a photo without a box | 이 사진에는 제안이 없습니다. … | 이 사진에는 채택한 사전 박스가 없습니다. … |
| Hint while boxes are being changed; hint before the confirmation; explanation of 우선 and 추가; notice of the upper limit | 제안 | 사전 박스 |
| Line above the editor | 제안이 없는 사진도 … | 사전 박스가 없는 사진도 … |
| Help text of the limits, count of photos at the upper limit, message after a stop | 제안 | 사전 박스 |
| `초안` | no text used another name in the files changed here | the numbers now also stand on the dashed boxes of `초안 한꺼번에 확인` |

Where a photo has both kinds, the panel says: "모델이 만든 사전 박스를 먼저 모두 확인한 뒤, 비슷한 곳으로 만든 초안을 열어 확인하십시오." The `초안` stay folded behind `별도 초안 도구`. `모두 채택` is an ordinary button and is never highlighted.

The new texts are in the new file `web/src/messages.proposals.ts`, because the older text files belong to waiting branches.

## 3. Changed expectations in existing specs

`web/e2e/prelabel.spec.ts` (the lines `fx-evalsplit-1` changes were not touched):

| Line now | Old | New |
| --- | --- | --- |
| 26, 76 | `제안이 없는 사진도 직접 확인하십시오` | `사전 박스가 없는 사진도 직접 확인하십시오` |
| 56–58 | `어느 불량의 위치도 짚지 못한 제안만 잘못된 박스로 셉니다` | `어느 불량의 위치도 짚지 못한 사전 박스만 잘못된 박스로 셉니다` |
| 59–61 | `같은 불량을 여러 번 짚은 제안은 여기에 포함되지 않습니다` | `같은 불량을 여러 번 짚은 사전 박스는 여기에 포함되지 않습니다` |
| 65 | `제안이 상한에 걸린 사진 2장` | `사전 박스 수가 상한에 걸린 사진 2장` |
| 101 | not `이미 만든 제안` | not `이미 만든 사전 박스` |
| 129, 141 | `제안 1 · 우선` | `사전 박스 1 · 우선` |
| 132 | `제안 1 · 긁힘 · 점수 93%` | `사전 박스 1 · 긁힘 · 점수 93%` |
| 134, 139, 179 | `제안 2 · 추가` | `사전 박스 2 · 추가` |
| 135 | `제안 2 · 찍힘 · 점수 74%` | `사전 박스 2 · 찍힘 · 점수 74%` |
| 136 | button `선택한 제안만` | button `선택한 사전 박스만 표시` |
| 140 | button `이전 제안` | button `이전 사전 박스` |
| 149 | comment: the three buttons are 채택, 제외, 수정 후 채택 | comment: the three buttons under the list are 이전, 다음, 수정 후 채택. The expectation (three buttons) is unchanged. |
| 247–249 | `이 사진에는 제안이 없습니다.` | `이 사진에는 채택한 사전 박스가 없습니다.` |
| 253 | `worker님이 확인을 완료했습니다.` | `worker님이 불량 없음으로 확인했습니다.` |

`web/e2e-http/prelabel.spec.ts`: line 200 as lines 26 and 76 above; line 225 as line 247 above.

## 4. S300: which limits exist

Each generated batch stores two values.

- **`threshold`** is the limit of the setting the person chose ("잘못된 박스 사진당 평균 N개 이하"). The server calculates it from the validation photos. The model's boxes below it are never made, so there is nothing below it to hide.
- **`certainThreshold`** is the limit of the strictest setting (one wrong box per photo on average). It hides nothing. It only decides the order: boxes at or above it are `우선`, the others `추가`.

A model that is weak on every photo gets a very low `threshold`, because even at a low limit the average of wrong boxes stays under the chosen number. That is the reported case of 33 out of 43 boxes with a score between 1 and 12 %. Hiding these boxes would remove found defects without anybody seeing it, so nothing is hidden.

Before this branch, the page that makes the boxes gave the numbers and no conclusion: how many defects of the validation photos were found, the average of wrong boxes per photo, how many boxes to expect, and "새 사진의 결과는 다를 수 있습니다."

The place was in files of this branch and small, so the sentence was built. It appears when the validation photos gave more wrong boxes than found defects:

> 이 기준으로 검증 사진에서 잘못된 박스가 33개, 위치를 찾은 불량이 10개였습니다. 사전 박스의 대부분이 틀릴 수 있으므로 사진 전체를 보며 불량을 직접 표시하고, 확인한 불량 사진이 늘면 다시 학습하십시오.

Both numbers come from the server's own count (`proposalRules.ts`, `PrelabelPanel.tsx` 95–99, 168, 178); no new limit was invented. The sentence stands beside the start button, and inside `다시 만들기` once boxes exist.

## 5. At the merge

### Existing files this branch changed

Line numbers are those of this branch. "Waiting" names other branches that change the same file, asked with `who-changes` on 2026-12-24.

| File | Places | Waiting |
| --- | --- | --- |
| `web/src/screens/prelabel/ProposalViews.tsx` | 1–350, most of the file | nobody |
| `web/src/screens/prelabel/useProposalReview.ts` | 2, 5–6, 9, 24, 65, 74–75, 135–148, 191, 206–209, 223, 292–296 | nobody |
| `web/src/screens/prelabel/PrelabelPanel.tsx` | 17, 20, 88, 95–99, 163, 168, 178, 254, 279 | nobody |
| `web/src/screens/data/LabelDrafts.tsx` | 3, 16, 165–182, 249–259, 274, 500–510, 654, 1089–1105 | nobody |
| `web/src/styles/drafts.css` | 52–55 | nobody |
| `web/e2e-http/prelabel.spec.ts` | 200, 225 | nobody |
| `web/e2e/prelabel.spec.ts` | section 3 | `fx-evalsplit-1`, three lines after line 84; no common line |

New files: `web/src/messages.proposals.ts`, `web/src/styles/proposals.css`, `proposalRules.ts`, `proposalRules.test.ts`, `web/e2e-http/proposal-boxes.spec.ts`, `web/e2e-http/proposal_fixture.py`.

### Where the two presses of S245 connect

**Without a change at the merge, the second press of S245 is skipped for photos with `사전 박스`.** On `fx-labeledit-1` (read at `d25fc296d`) the question for a photo seen at reduced size is `reduced.pass()`, and `markNoDefect` in `DetectionEditor.tsx` asks it. That covers `불량 없음` and Shift+N. The button `불량 없음으로 확인 완료` and the key C on a photo with `사전 박스` do not go through `markNoDefect`. They call `confirm()` in `useProposalReview.ts` line 224.

The proposed join is small:

1. `useProposalReview` takes one more option, for example `beforeNoDefect?: () => boolean`.
2. `confirm()` asks it when the photo has no box on the screen, and stores nothing when the answer is no (since the second round the place is `store()`, line 256, and the return value for nothing is `null`; section 9.6).
3. `DetectionEditor.tsx` hands over `beforeNoDefect: () => reduced.pass()`.

With this join Shift+N asks in two places, which does no harm. On the first press `markNoDefect` gets a no and stops. On the second press `pass()` answers yes both times. The notice of that branch is shown on the photo while it has no box, so the panel needs no text of its own.

Two places in the new browser spec change with that branch: in case (a) the first C asks and the second one stores, unless the photo was seen at 100 %; and a box placed with `+ 박스 추가` is stored only after Enter or a move.

### With the photo stage (`fx-stage-1`)

**"Was this photo seen at full size?"** This branch does not ask that question anywhere: it reads neither `data-zoom` nor the text of `.zs-zoom`. After the join above, `confirm()` in `useProposalReview.ts` is the only place of the panel that needs the answer. It should get it from the one function of `fx-labeledit-1` (`useSeenAtFull` in `web/src/components/useReducedPhoto.tsx`, reached through `pass()`). When that function is switched to the values of the stage, nothing in the files of this branch changes.

**Keys.** This branch binds no new letter. These are the letters its files bind, all of them only in the box and area editors, where the stage does not take N, L or G:

| File | Where | Keys |
| --- | --- | --- |
| `useProposalReview.ts` 270–276 | box editor, photo with `사전 박스` | A accept, E change and accept, R refuse, N next, P previous, C confirm; while a box is being changed also Enter, Esc, the arrows and the turning keys |
| `web/src/screens/data/LabelDrafts.tsx` 428–447 | box and area editor | A accept, Shift+A accept all, X refuse, F find similar places, Esc; G only in the area editor (box to area) |

L is not bound.

### The line `불량이 없으면 '불량 없음'을 누르십시오` in the list of saved boxes

It is in `DetectionEditor.tsx` and was not touched. The coordinator gives it to `fx-labeledit-1`, which already shows "불량 없음으로 확인한 사진입니다." for a confirmed photo without a box. Until that branch is merged, the old line still stands below the panel after a confirmation.

### Places that still say `제안`, in files of waiting branches

Still shown to people:

- `web/src/messages.site.ts` 41 (the server's refusal of a confirmation while boxes are undecided) and 95 (`이 기준에서는 표시할 제안이 없습니다.`). Line 166 uses `제안하다` as a verb in a warning.
- `web/src/messages.editor.ts` 148 (`제안 수 중앙값 …`). The file is free, but `web/src/domain/prelabel.test.ts`, which belongs to `fx-evalsplit-1`, and `web/e2e/prelabel.spec.ts` line 63 check this text. Lines 135, 143 and 151 use `제안하다` as a verb and can stay or change with it. The manual test checks line 151.
- `web/src/messages.ts` 1868 (a message of the assistant).
- `docs/manual/quality.md` 216–222, the section `사전 박스`. It also still describes `확인 대기 0개 / 제안 4개`, `이 사진에는 제안이 없습니다.` and `선택한 제안만`, which the page no longer says, and it does not know the button `불량 없음으로 확인 완료`. `web/src/screens/help/manual.test.ts` 2606–2627 and 2664–2670 fix the old wording and have to change together with it. Lines 61 and 81 and `docs/manual/limits.md` 19 use the word as well.

No longer shown on any screen: `web/src/messages.site.ts` 76, 91, 94, 98, 110, 115, 122, 129, 130, 131, 133, 134, 139, 145, 148, 149 and 152, and `web/src/messages.editor.ts` 153 and 156. They can be deleted with the manual change; tests still read 94, 122 and 139.

`web/src/messages.assist.ts` uses `제안` for a third thing, the region of the point-and-box tool (`보조 도구`). It was not part of this task.

## 6. Left for later

- The list of saved boxes, lower in the same column, grows by one row when a box is accepted, so what stands below that list moves. It belongs to `DetectionEditor.tsx`.
- S301.
- More points from the second round are at the end of section 9.

## 7. What was run

| What | Where | Code | Result |
| --- | --- | --- | --- |
| First case of the new browser spec on the unchanged page | hosted, run 51411770563 | `52fc2bc6c` | 1 failed, as intended: it shows the cause in section 1 |
| New browser spec, `label-drafts`, `prelabel`, `editor-history` (`web/e2e-http`) | hosted, run 51412867788 | `a70377779` | 45 passed, 4 failed, all in the new spec: one real fault (the confirm button was below the small window) and three cases with a wrong expectation of mine. All four were repaired afterwards. |
| The same four specs | hosted, run 51415608813 | `33fa46a94` | 48 passed, 1 failed: `1366x768 › 사전 박스 네 개를 모두 제외하면 확인 단추와 답이 불량 없음으로 저장한다고 말한다`. See below. |
| The new browser spec (12 cases) | development server | `e139a3158` | 12 passed |
| Type check, lint, format check | development server | `e139a3158` | passed |
| Web unit tests | development server | `e139a3158` | 2,052 passed in 207 files, no type errors |
| `web/e2e`: `prelabel`, `label-drafts`, `editor-history`, `editor-input`, `editor-layout`, `oriented`, `work-layout`, `reading-draft`, `photo-screen-toast`, `help-report` (these runs build the page first) | development server | `e139a3158` | 102 passed |
| The same four specs of `web/e2e-http` | hosted, run 51419282488 | `e139a3158` | 51 passed |

**The failure in run 51415608813 was a small real fault.** The panel scrolled until the lower edge of the confirm button lay exactly on the edge of the window. The browser rounds the scroll position to whole pixels, so with the fonts of the hosted machine a fraction of the last pixel was cut. It was reproduced on the development server with rows made a fraction of a pixel higher (three of six heights cut the button by up to half a pixel). The panel now leaves 8 pixels under the button, and all six heights show it in full.

The whole backend suite was not run; no backend file changed. The whole browser suite was not run either; the specs above are those that touch the changed screens.

## 8. What I looked at

I looked at pictures of the running page, taken on the development server in a browser at 1366x768 and 1920x1080. No model was trained. The boxes were written into the project the way the new spec does it (`proposal_fixture.py`), as the server would store them after a finished run; the photos were drawn by the spec. The pictures are not in the repository.

| Photo | What I saw |
| --- | --- |
| Four boxes, all refused | Four grey rows that say `제외함`, the sentence, and the blue button `불량 없음으로 확인 완료 C` in full. At 1366x768 the panel had moved up by 42 pixels to show the button; at 1920x1080 it had not moved. |
| The same photo after C | "…님이 불량 없음으로 확인했습니다." in place of the button, and the green mark with 0 on the photo in the strip. At 1920x1080 the grey line below, in the list of saved boxes, is cut off by the edge of the window. |
| Two boxes, before and after accepting the first | The first row turns grey and says `채택함`, the second gets the frame and the keys A and R. The rows and the buttons below are in the same place in both pictures. |
| One accepted, one refused | `사진 확인 완료 C` stands directly under the arrow buttons. Below it is an empty strip of about 70 pixels, the room kept for the longest hint. |
| Twelve boxes, the last one marked | The list has scrolled inside its frame, row 12 with its two buttons is in sight. |
| Both kinds | `사전 박스 1 · 우선` on the photo, the sentence about the order above the row, and `별도 초안 3개 보기` as a closed button (seen at 1920x1080; at 1366x768 it is further down the column). |
| Both kinds, `초안` opened | Labels `초안 1` to `초안 3` on the photo match the list. `모두 채택` looks like `모두 제외`, not highlighted. |
| `초안 한꺼번에 확인` (1366x768 only) | The dashed boxes carry 1, 2 and 3, the same numbers as the list under the picture. |
| Before making boxes, with a weak model | The yellow sentence stands between the facts and the start button. It takes two lines at 1366x768 and one at 1920x1080, and the photo is still visible below. |

Two things I noticed and changed after the first look: the confirm button was below the window at 1366x768 with four boxes, and the three buttons under the list took two lines. The table describes the page after both changes. The pictures of refused boxes and of one accepted box at 1366x768 were looked at again on the last head; the others are from `33fa46a94` or `f0312a56c`, before the 8 pixels were added.

The development server's copy of this branch was removed at the end, and no process that I started is left.

## 9. Second round

The examiner sent the branch back for two points and a look. The coordinator decided them and added S311 and the first sentence of S312.

### 9.1 A key stores nothing the page does not say

The editing panel on the right can be folded by hand, and it folds by itself when the window is narrow or the assistant is open. The keys stayed on, so R for every box and then C stored the photo as `불량 없음` while no button, sentence or answer was on the page. A new case shows this on the code of the first round.

What happens now while the panel is not on the page:

| The photo | C does | The page says |
| --- | --- | --- |
| no saved box, every `사전 박스` refused | stores nothing | "불량 없음으로 저장하지 않았습니다. 이 사진의 사전 박스를 모두 제외했습니다. 불량이 없으면 편집 칸을 펼쳐 확인하거나 Shift+N을 누르십시오." |
| no saved box for another reason (the model found nothing, or the last box was deleted) | stores nothing | the same, with "이 사진에는 저장된 박스가 없습니다." in the middle |
| no saved box, already confirmed | stores nothing again | "불량 없음으로 확인했습니다." |
| saved boxes | stores as before | "확인을 완료했습니다. 저장된 박스는 2개입니다." |

- Shift+N is unchanged: it stores, and the editor says `불량 없음` itself.
- The panel reports to the hook that it is drawn (`ProposalViews.tsx` 165, `useProposalReview.ts` 111–118). The rule is in `useProposalReview.ts` 150–178, the key in 263–268.
- No way to open the panel is handed to the hook, so the notice has no button for it. The arrow to unfold the panel is at the top right.
- `confirm()` and `confirmByKey()` now return what was stored: `null` for nothing, `{ boxes: 0 }` for `불량 없음`, `{ boxes: n }` for n boxes. The number is the server's answer.

**A, E and R with the panel folded** act on the box that is marked on the photo, as before. Without the list the person sees this:

- After A, the dashed box becomes a solid one that carries only the name of its kind.
- After R, the box disappears.
- After both, the next open box is framed and carries its number, for example `사전 박스 2 · 우선`.
- After E, the box can be moved and Enter accepts it, but the explanation of the keys is in the folded panel.
- How many boxes are still open can only be counted on the photo. When none is left, no dashed box is on the photo.

Test: `편집 칸을 접으면 C는 불량 없음을 저장하지 않고 이유를 말하며, 박스가 있으면 저장하고 박스 수를 말한다`, at both sizes, with every result read from the server.

### 9.2 Only the marked box is decided

`채택` or `제외` in a row that is not marked now only marks that row. The box gets its frame and number on the photo, and with `선택한 사전 박스만 표시` on it is the one that is drawn. Nothing is stored. The button stays in its place, so a second press decides. The buttons of rows that are not marked are a little lighter and explain this in their tooltip (`ProposalViews.tsx` 242–252).

After a decision the mark goes to the next open row below the decided one. If there is none below, it goes to the first open row (`useProposalReview.ts` 101–109).

Test: `고르지 않은 줄의 제외는 그 사전 박스를 고르기만 하고, 한 번 더 눌러야 저장한다`, at both sizes. It also fails on the code of the first round.

### 9.3 S311: the drawer `초안 한꺼번에 확인`

- The button is no longer highlighted and says what one press stores: `선택한 초안 채택 (초안 47개 · 사진 12장)`.
- Above ten photos it asks first: "사진 12장의 초안 47개를 채택하시겠습니까? 이 가운데 사진 8장은 이 목록에서 아직 화면에 나오지 않았습니다. …" The first choice is `목록으로 돌아가기`.
- A photo counts as shown when its picture has loaded and at least half of it stayed inside the window for 0.3 seconds (`LabelDrafts.tsx` 1075–1094). The first version counted any moment. The hosted run found the fault: while the drawer opens, the row of buttons is one line high for about 20 milliseconds, so the third row of photos is more than half visible and then moves down. Two photos that no one could have seen were counted as shown.
- The answer is "초안 47개를 채택하고 0개를 제외했습니다. 사진 12장에 저장했습니다.", in the drawer and as a notice. If nothing was stored it says "저장한 것이 없습니다." and why.
- While the question is open, the keys of the editor behind it do nothing. Before this change, A would have accepted a `초안` behind such a question (`LabelDrafts.tsx` 82).
- The selection at the start is unchanged.

Tests: `초안 한꺼번에 확인: 열 장이 넘으면 화면에 나오지 않은 사진 수를 말하고 먼저 묻는다` (both sizes; it counts the pictures in the window itself and compares, and it first runs through the whole list and back in a moment, which must not count; with the first version of the drawer it fails at both sizes) and `초안 한꺼번에 확인: 열 장까지는 묻지 않고 저장한다` (eleven photos ask, ten do not).

### 9.4 S312, first sentence

When a photo without an open row is opened, the panel shows the confirm button, or the answer if it was confirmed already (`ProposalViews.tsx` 115–132). Photos with open rows still start at the top. The case with four refused boxes now leaves the photo, returns and looks for the button.

### 9.5 Changed expectations

| File, line | Old | New |
| --- | --- | --- |
| `web/e2e/prelabel.spec.ts` 256 | no button `/사진 확인 완료/` | no button `/확인 완료/` (stricter) |
| `web/e2e/prelabel.spec.ts` 133–134 | – | added: the marked row visibly says `우선 · 93%` |
| `web/e2e-http/proposal-boxes.spec.ts` | the cases of the changed list, of the numbers and of the deleted box ran at one size | they run at both sizes, and their titles begin with the size |
| `web/e2e/label-drafts.spec.ts` 263–266 (outside my list, allowed by the coordinator) | the press on `선택한 초안 채택` stored at once | the case selects eleven photos, so it now meets the question of S311. Added after the press: the question names `사진 11장의 초안` and the number, the list still holds its eleven photos, then the press on the accept button of the question. No existing expectation of the case is changed or removed. |

The check of the eleven photos in that case shows that the question stands over an unchanged list. The proof that nothing is stored before the answer is in `web/e2e-http/proposal-boxes.spec.ts`, which reads the boxes from the server.

### 9.6 At the merge

Line numbers of `DetectionEditor.tsx` are those of `fx-labeledit-1` at `2f2893789`.

1. **C confirms and opens the next photo.** The editor's C skips photos with `사전 박스` today (`confirmBoxes`, line 590, and the key, line 656), and the hook of this branch handles C itself (`useProposalReview.ts` 320). At the join:
   - The editor handles C for both. On a photo with `사전 박스` it calls **`review.confirmByKey()`**, not `review.confirm()`. Only `confirmByKey` knows whether the panel is folded. With `confirm()` the fault of 9.1 would come back.
   - If the result is `null`, the editor stays on the photo. Otherwise it goes on, and its line names `boxes` for the photo it left.
   - Line 320 of the hook goes, otherwise one press confirms twice. The notice in line 266 goes too, because the editor's line replaces it.
   - The button of the panel (`ProposalViews.tsx`, `onClick={() => void review.confirm()}`) does the same through a function the editor hands over.
2. **The second press of S245.** As in section 5: `beforeNoDefect: () => reduced.pass()`. The place is `store()` in `useProposalReview.ts` 256, which the button, C and Shift+N all pass through.
3. **No confirmation while a box is being drawn.** `settle` (line 201) refuses while a placed box is not stored, but not while one is being drawn. It should ask `unfinished()` (line 583), which covers both and says why. `unfinished` is declared after `settle`; that works, because `settle` runs only after a press.
4. **Specs.** The new cases press C and expect to stay on the photo. They change with point 1.
5. **`web/e2e/label-drafts.spec.ts`.** This branch adds four lines after line 262. `au-copy-1` has one hunk at line 244 of the same case. Both are needed.

Files changed in this round, all of them already in the table of section 5: `ProposalViews.tsx`, `useProposalReview.ts`, `LabelDrafts.tsx`, `messages.proposals.ts`, `proposals.css`, `drafts.css`, `web/e2e/prelabel.spec.ts`, `web/e2e-http/proposal-boxes.spec.ts`, and `web/e2e/label-drafts.spec.ts`, which is not in that table. The hunks in `LabelDrafts.tsx` are now also at 12, 82, 850–854, 878–902, 935–941, 974–995, 1023, 1057, 1067–1094 and 1117–1130.

`docs/manual/quality.md` 149 describes the drawer and does not know the question above ten photos.

### 9.7 What was run

| What | Where | Code | Result |
| --- | --- | --- | --- |
| The new browser spec (22 cases), type check, lint | development server | `0dc6b8e76` | passed |
| Its 10 cases about `초안`, and `web/e2e/label-drafts.spec.ts` (7 cases), type check, lint of the changed files | development server | `44202c3aa` | passed |
| The case of the drawer above ten photos, with the drawer of `0dc6b8e76` | development server | older drawer | failed at both sizes, as it should |
| The two new cases of 9.1 and 9.2, with the source of the first round | development server | older source | 4 failed, as they should |
| `web/e2e-http`: `proposal-boxes`, `label-drafts`, `prelabel`, `editor-history`, `label-timing` | hosted, run 51426639095 | `0dc6b8e76` | 60 passed, 1 failed: the fault of the drawer described in 9.3 |
| The same five specs | hosted, run 51430230395 | `1407fc41c` (the code of `44202c3aa` and this report) | 61 passed |
| Lint and format check of the whole web part, web unit tests | development server | the code of `44202c3aa` | passed; 2,052 passed in 207 files, no type errors |
| The same ten specs of `web/e2e` as in the first round | development server | `44202c3aa` | 102 passed |

The whole backend suite and the whole browser suites were not run. No server file was changed.
The development server's copy of this branch was removed at the end, and no process that I started is left.

### 9.8 What I looked at

Pictures from the new browser spec on the development server, each at 1366x768 and 1920x1080, of the code of `0dc6b8e76`; the pictures of the drawer were taken again on `44202c3aa` and the question at 1920x1080 viewed again. The boxes were again written by the fixture, not by a trained model.

| Picture | What I saw |
| --- | --- |
| Panel folded, all refused, C | The notice stands in one line at the lower right, over the edge of the photo. No green mark appears in the photo strip. |
| Panel folded, two boxes accepted, C | The short notice with the number 2, and the green mark with 2 in the strip. |
| Panel folded, after the first R | The next box is framed and says `사전 박스 2 · 우선`; the third is dashed. |
| A row marked by a press on `제외` | Row 2 has the frame and the keys A and R. Only box 2 is drawn on the photo. The count still says four open. |
| The drawer with twelve photos | `선택한 초안 제외` and `선택한 초안 채택 (초안 47개 · 사진 12장)` stand together at the right. At first the second one had fallen alone to the left edge; that was repaired. |
| The question of the drawer | Both numbers in the title, 8 photos not shown yet at both sizes. The accept button has red letters, as in every such question of the product. |
| The answer of the drawer (1920x1080) | The sentence under the buttons, and "확인할 초안이 없습니다." below it. |
| The message of a changed list | The notice at the bottom. At 1920x1080 the same sentence is also visible below the list; at 1366x768 that place is further down the panel, so there only the notice tells it. |
| `boxesDiffer` | The notice; the panel already shows `불량 없음으로 확인 완료 C` again. |
| The weak-model sentence inside `다시 만들기` | It stands between the four settings and the start button. At 1366x768 the open fold fills the window and the start button is cut at the lower edge. |
| A photo with four refused boxes opened again (1366x768) | The confirm button is in full. While the page reads the boxes again, the line `사전 박스를 불러오는 중…` stands above the list for a moment. |

### 9.9 Left for later

- The notices disappear after 3.2 seconds, the time of every notice without a button. The notice for a folded panel has three short sentences; pressing C again shows it again. With a function that opens the panel it could carry a button and stay for 8 seconds.
- With the panel folded, nothing says how many boxes are still open, and C does nothing silently while one is open.
- `선택한 초안 제외` does not ask first, also above ten photos.
- `초안` in the list of one photo (`별도 초안`) can still be accepted or refused in a row that is not marked. All of them are drawn with their numbers there.
