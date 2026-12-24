# Report: the key after an undo or a step back (branch `fx-undokeys-1`, 2026-12-24)

Rows S180 and S234. Base: `fx-secondcheck-1` at `483f32f8d`.

In the one-by-one review ("한 장씩 확인") the list changes its order after every verdict. A decided photo moves behind the waiting ones. This had three effects:

- `Z` took back the verdict of the previous photo while the page stayed on the next one. The next `P` or `F` then decided a photo the person had not meant.
- "이전" was switched off right after a verdict, because the open photo was again the first of the list.
- The position ("n / m") changed twice at one verdict, for example 1, 2, 1.

Now the page follows the photo, not the place in the list. No server file was changed.

## 1. The points, where they are and what proves them

Short names of the tests:

- "unit": `web/src/domain/reviewSteps.test.ts` (17 tests).
- "browser": `web/e2e/undo-keys.spec.ts`, invented data in the built page, every test at 1366x768 and at 1920x1080 (6 tests, 12 runs).
- "team": `web/e2e-team/undo-keys.spec.ts`, a real team server with two people and generated photos. It counts what the page sends to the server.

In the browser and team tests the undo is followed by `P` and `F` every 15 ms for 300 ms. The keys are sent inside the page, so they also arrive before the page has redrawn.

| Point | Where | Proved by |
| --- | --- | --- |
| 1. After an undo the open photo is the one taken back, as if newly opened | `undoOrDispute` (`ReviewMode.tsx:335`) and `openPhoto` (`:309`), which clears the reason field and the armed second presses. `go` uses the same function. The visible time starts again because the photo has no key while the undo is under way (`rowKey`, `:490`). | browser, the two tests "…되돌리면 그 사진이 열리고…" (key and button); browser, "되돌린 뒤 남은 여덟 장은…", which names the order of all eight photos after the undo: No. 10, 20, 30, 25, 15, 5, 13, 26; team, step "Z 다음의 키" |
| 1. A refused undo | The page opens the photo before the answer arrives and stays there. A photo that has left the list is read by its number and shown (`useReviewSteps.ts:55`). | team, step "거절된 되돌리기" (the server's 409 is simulated) |
| 1. A dispute keeps its two presses; the first one opens the photo | `undoOrDispute` (`ReviewMode.tsx:335`), `askedOn` (`:207`), `askedUnseen` (`:209`); `intoView` (`useReviewSteps.ts:17`) scrolls the question into the side panel | team, step "이견으로 남는 되돌리기" (the answer "this undo is a dispute" is simulated) |
| 2. "이전" and "다음" | `previousStep` and `nextStep` (`reviewSteps.ts:68`, `:76`), called at `ReviewMode.tsx:360`; the order of verdicts is `decidedHere` (`reviewSteps.ts:28`) | unit, group "이전·다음"; browser, "이전은 방금 판정한 사진을…"; team, step "이전으로 연 사진은…" |
| 2. Read-only, with the reason in one sentence | `mine` (`ReviewMode.tsx:723`), text `readOnly` in `web/src/messages.steps.ts` | the same browser and team tests; they also ask that the sentence and the undo button are inside the window |
| 3. No key decides a photo that was not visible for 0.4 s | `closeGate` (`ReviewMode.tsx:504`) closes the gate in the same moment in which another photo is opened | all tests with the repeated keys; the team test finds one DELETE and no POST |
| 4. Position and buttons change at most once per verdict | `awaitingList` and `settledOrder` (`reviewSteps.ts:111`, `:125`); explanation of the number at `ReviewMode.tsx:801` | unit, group "목록 위치"; browser, "목록 위치와 이전·다음 단추는…", which records every change of the text and of both buttons |
| 5. The second check | `closedUntil` (`SecondInspectionCheck.tsx:225`) | browser, "두 사람 확인: 되돌린 답의 사진이…", including the last photo, where the page has nowhere else to go |

**The new browser spec fails on the old page.** I ran it at 1366x768 with `ReviewMode.tsx` and `SecondInspectionCheck.tsx` of the base, in the server copy only: 5 of 5 failed, for example "expected No. 10, received No. 15" after the undo. The test with the eight photos was written later and was not part of that run.

### Faults of my own first version, found by these tests

- A key in the same instant as the undo still decided the photo being left, because the page had not redrawn. `closeGate` and `closedUntil` repair this.
- On a slower hosted machine the position still went 2, 3, 2. Between the server's answer and the new list there is a short moment in which the photo jumped back to the front. `awaitingList` covers it. A unit test holds this case, and the browser test then passed 16 times in a row on the development server.
- With the two-person check on, the undo button was below the lower edge at 1366x768. The text was shortened and both specs now ask for the button.
- After the first press of a dispute had moved the page, a quick second `Z` would have recorded a dispute about a photo just opened. The second press now counts only after 0.4 s. I found this by reading; the team test now repeats `Z` for 300 ms and finds nothing sent.
- At 1366x768 the last line of the question before a dispute was cut off. It is now brought into view, and the team test asks for it.

## 2. What I decided where the task left room

- **How far back "이전" goes.** To every photo this person decided in this window, the latest first. After the oldest one it goes on to waiting photos that stand before the starting photo in the list, that is, photos the person skipped. Then it is off. Photos after the starting photo are reached with "다음".
- **"이전" after browsing with "다음".** It opens the photo decided last, not the one looked at last. This is the literal rule of the task. Before the first verdict it is the previous photo of the list, as before.
- **What "다음" does at the end.** It ends on the photo the person came from. From there it is the next photo of the list, as before. If that photo has left the list, the first photo without a verdict is opened.
- **`Z` on a photo opened by "이전"** takes back that photo's verdict, not the last one. The line under the buttons names the same photo. "닫기" is not offered there, because the line speaks of the open photo.
- **What the position counts.** It is the place of the open photo in the whole list, not the number of verdicts. While a person works through the photos it can stay at "1 / 10", because each decided photo moves to the back. The explanation at the number now begins with "지금 사진이 목록에서 놓인 자리이며, 판정한 장수가 아닙니다." The number goes down only when the page returns to a skipped photo or after an undo. A photo that is no longer in the list shows "바로 연 사진".
- **The last photo.** When nothing is left, the page stays on the photo just decided and keeps its present text. The new sentence appears only on photos opened by "이전".
- **A refused undo in the second check.** The page stays on the open photo, and the existing sentence names the other one. For 0.4 s after the refusal no answer is taken.

## 3. At the merge

Three existing files were changed. In trial merges on 2026-12-24 none of the seven branches below had a conflict in these files: `ft-resultcounts-1`, `fx-smallrows-1`, `fx-lowwindow-1` (`5705ba642`), `fx-secondcheck-1` (`132c329ee`), `rc-guard-1`, `fx-stagepages-1` (`e829a2053`), `au-copy-1`. `rc-explain-1`, `rc-perf-1`, `fx-evalinput-1` and `fx-evalsplit-1` conflict in `ReviewMode.tsx` with the base already.

**`web/src/screens/inspection/ReviewMode.tsx`** (also changed by all eleven branches above):

- three imports at the end of the block;
- the properties `rows` and `prepended` are read under other names, and `useReviewSteps` gives back the list the page uses;
- `undoOrDispute` moved below `go`; `openPhoto` is new and `go` calls it;
- `rowKey` is empty during an undo; two lines after `guard`; one condition in the effect that clears the armed presses;
- the two branches for previous and next in the key handler, and the two buttons;
- the explanation of the position; the grey text beside "확정함"; one `ref` on the question before a dispute; the condition around "닫기".

`decide` and `record` were not touched, and nothing was put around the confirming buttons.

**`web/src/screens/access/SecondInspectionCheck.tsx`** (also `rc-guard-1`, `fx-secondcheck-1`, `fx-lowwindow-1`, `fx-stagepages-1`): one import, the value `closedUntil`, one line each in the success, the refusal and the start of the undo, and the first line of `act`.

**`web/e2e/apply.spec.ts`, line 349** (allowed by the coordinator, own commit; `who-changes` lists `ft-resultcounts-1`, `au-copy-1`, `fx-startfolders-1`, `fx-labeledit-1`):

- old: `page.getByText(/(합격|불합격)으로 확정해 서버에 기록했습니다\./).first(),`
- new: `page.getByText(/(합격|불합격|처리 불가 마감)으로 확정해 서버에 기록했습니다\./).first(),`

The spec presses `Z` and then decides eight photos. It now starts at the photo taken back, so the last of the eight is an unreadable photo that is closed.

**To check at the merge:**

- `ft-resultcounts-1` changes what `claimed` holds. `decidedHere` keeps the order in both versions (unit, "답을 받으면 claimed에서 풀리는 화면에서도…"). `awaitingList` needs `claimed` only until the list has the answer, so the browser test of the position must be run again after that merge.
- The second round of `fx-secondcheck-1` was not merged here, because no hand-off had arrived.

**The manual.** `docs/manual/inspector.md` is changed by many branches, so I left it. Proposed text for the section on the one-by-one review:

- Item 4, after the sentence on the buttons: "이 창에서 판정한 사진이 있으면 `이전`은 마지막에 판정한 사진부터 거꾸로 엽니다. 이렇게 연 사진은 읽기만 하며, 바꾸려면 `확정 되돌리기`(`Z`)를 누르십시오. `다음`을 누르면 보던 사진으로 돌아옵니다. `12 / 450`은 지금 사진이 목록에서 놓인 자리이며, 판정한 장수가 아닙니다."
- Item 5, after the first sentence: "되돌린 사진이 바로 열리며, 사진이 0.4초 이상 보인 뒤부터 다시 판정할 수 있습니다."

## 4. Left for later

- **`LineReview.tsx` does not have this fault** (read, not changed). After a verdict the page stays on that photo until "다음 사진 확인", and `Z` takes back that same photo. There is no "이전". Every entry, also an undo, raises the record's number (`line_inference.py`, `line_action`), and the visible time hangs on that number, so it starts again.
- A photo with a dispute, opened by "이전", shows "기록하는 중" on this base. That line belongs to `ft-resultcounts-1`.
- If a disputed photo opened by the first press cannot be shown at all, the second press is not taken. The person can open it from the list and record the dispute there.

## 5. What was run

Nothing was run on the author's own computer. "Final code" is commit `3cf4837fe`; only this report came after it.

| What | Where | Code | Result |
| --- | --- | --- | --- |
| Type check, lint, all unit tests, build (`mvg web`) | hosted, run 51461494447 | final | passed |
| 24 browser spec files with invented data (`mvg browser`) | hosted, run 51460022931 | final | 211 passed, 0 failed, 0 skipped |
| Type check, lint of the changed files, unit file | development server | final | passed, 17 unit tests |
| `e2e/undo-keys.spec.ts` | development server | final | 12 passed |
| The position test, 8 times at each size | development server | final | 16 passed |
| `e2e-team/undo-keys.spec.ts` | development server | final | 1 passed |
| Real backend: `apply`, `review-pace`, `review-state`, `today-single`, `work-layout` (`e2e-http`) | development server | final | 13 passed |
| Team server: `crosscheck-guard`, `line-review`, `review-claude-guard`, `second-check`, `second-check-undo`, `waiting-pass` (`e2e-team`) | development server | `3ab5ed5f8`, one commit earlier | 8 passed |

The commit between `3ab5ed5f8` and the final code only brings the question before a dispute into view.

The 24 files of the hosted browser run: `undo-keys`, `review-steady`, `apply`, `second-check`, `review-dwell`, `review-state`, `review-volume`, `work-layout`, `adopt`, `today`, `viewer`, `evidence`, `explanation`, `field-evidence`, `crosscheck-verdict-second`, `crosscheck-review-guard`, `review-claude-guard`, `crosscheck-explain-2026-12-20`, `clock-independence`, `contracts3`, `operation`, `help-report`, `photo-screen-toast`, `line`.

An earlier hosted browser run (51453062123, commit `d08636426`) failed in three tests: the position test at both sizes, which was a fault of mine, and "시작 → 끝난 뒤에도 재검이 남으면 끝났다고 하지 않고 → 재검을 한 장씩 확정하면 끝난다" in `apply.spec.ts`, whose line 349 was then changed. Both are described above. Runs 51452631794, 51457900559 and 51459103126 were cancelled because I started a newer one.

**The whole backend suite was not run**, and no backend test was run on its own, because no server file was changed. No test fails on the final code in anything I ran.

## 6. What I looked at

I looked at pictures of the first review on a real team server on the development server, with generated photos, at 1366x768 and 1920x1080, with the two-person check off and on. The pictures were made by the team test and are not in the repository.

- **Two-person check off, "이전" after two passes.** The heading names the photo just decided. Under the pale, inactive buttons it reads "확정함: 합격 · (이름) · (시각)", "저장됨", then "방금 판정한 사진입니다. 바꾸려면 확정 되돌리기(Z)를 누르십시오." Below it: "No. 5 · 합격으로 확정해 서버에 기록했습니다." and the undo button. The position reads "7 / 7".
- **After `Z`.** The photo taken back is open, both buttons are active, the position is "1 / 7", and the number of waiting photos is back at 7. The notice names the same photo.
- **After a refused undo.** The page stays on the photo the notice names. The position reads "바로 연 사진".
- **Two-person check on.** The photo opened by "이전" reads "확정함: 재검" with the same sentence, and the line below says that the pass was recorded and the present verdict is a re-check. The words "확정함: 재검" are the ones `fx-secondcheck-1` replaces. For the second person the agreement is shown, and after the undo the same photo is open again.
- **A dispute after the first `Z`.** The photo is open, the button reads "다른 의견으로 기록", and the whole question up to "기록하려면 한 번 더 누르십시오." is visible at 1366x768. In this state the grey text still says "판정을 바꾸려면 먼저 확정을 되돌리십시오", as on any decided photo. I left it.
- The undo button is inside the window at both sizes in every state where the photo opened by "이전" is shown.

## 7. Processes

I started no server that stays. The test servers were started by the test scripts on free ports and ended with them. I stopped no process. The pictures and my working copy on the development server have been removed.
