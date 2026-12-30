# Report: the key after an undo or a step back (branch `fx-undokeys-1`, 2026-12-24)

Rows S180 and S234. Base: `fx-secondcheck-1` at `483f32f8d`; its second and third round (`4c1eb8729`) are merged in `85605a5cb`. Section 2 is the second round of this work, after the examination of `b84555f62`.

In the one-by-one review ("한 장씩 확인") the list changes its order after every verdict. A decided photo moves behind the waiting ones. This had three effects:

- `Z` took back the verdict of the previous photo while the page stayed on the next one. The next `P` or `F` then decided a photo the person had not meant.
- "이전" was switched off right after a verdict, because the open photo was again the first of the list.
- The position ("n / m") changed twice at one verdict, for example 1, 2, 1.

Now the page follows the photo, not the place in the list. No server file was changed.

## 1. The points, where they are and what proves them

Short names of the tests:

- "unit": `web/src/domain/reviewSteps.test.ts` (18 tests).
- "browser": `web/e2e/undo-keys.spec.ts`, invented data in the built page, every test at 1366x768 and at 1920x1080 (10 tests, 20 runs).
- "team": `web/e2e-team/undo-keys.spec.ts`, a real team server with two people and generated photos. It counts what the page sends to the server.

In the browser and team tests the undo is followed by `P` and `F` every 15 ms for 300 ms. The keys are sent inside the page, so they also arrive before the page has redrawn.

| Point | Where | Proved by |
| --- | --- | --- |
| 1. After an undo the open photo is the one taken back, as if newly opened | `undoOrDispute` (`ReviewMode.tsx:338`) and `openPhoto` (`:312`), which clears the reason field and the armed second presses. `go` uses the same function. The visible time starts again because the photo has no key while the undo is under way (`rowKey`, `:494`). | browser, the two tests "…되돌리면 그 사진이 열리고…" (key and button); browser, "되돌린 뒤 남은 여덟 장은…", which names the order of all eight photos after the undo: No. 10, 20, 30, 25, 15, 5, 13, 26; team, step "Z 다음의 키" |
| 1. A refused undo | The page opens the photo before the answer arrives and stays there. A photo that has left the list is read by its number and shown (`apart` in `useReviewSteps.ts`). | team, step "거절된 되돌리기" (the server's 409 is simulated) |
| 1. A dispute keeps its two presses; the first one opens the photo | `undoOrDispute` (`ReviewMode.tsx:338`), `askedOn` (`:207`), `photoSeen` (`:211`); `intoView` (`useReviewSteps.ts:27`) scrolls the question into the side panel | team, step "이견으로 남는 되돌리기" (the answer "this undo is a dispute" is simulated) |
| 2. "이전" and "다음" | `previousStep` and `nextStep` (`reviewSteps.ts:68`, `:76`), called at `ReviewMode.tsx:364`; the order of verdicts is `decidedHere` (`reviewSteps.ts:28`) | unit, group "이전·다음"; browser, "이전은 방금 판정한 사진을…"; team, step "이전으로 연 사진은…" |
| 2. Read-only, with the reason in one sentence | `mine` (`ReviewMode.tsx:744`), texts `readOnly` and `readOnlyWaiting` in `web/src/messages.steps.ts` | the same browser and team tests; they also ask that the sentence and the undo button are inside the window |
| 3. No key decides a photo that was not visible for 0.4 s | `closeGate` (`ReviewMode.tsx:508`) closes the gate in the same moment in which another photo is opened | all tests with the repeated keys; the team test finds one DELETE and no POST |
| 4. Position and buttons change at most once per verdict | `awaitingList` and `settledOrder` (`reviewSteps.ts:112`, `:126`); explanation of the number at `ReviewMode.tsx:822` | unit, group "목록 위치"; browser, "목록 위치와 이전·다음 단추는…", which records every change of the text and of both buttons |
| 5. The second check | `closedUntil` (`SecondInspectionCheck.tsx:226`) | browser, "두 사람 확인: 되돌린 답의 사진이…", including the last photo, where the page has nowhere else to go |

**The new browser spec fails on the old page.** I ran it at 1366x768 with `ReviewMode.tsx` and `SecondInspectionCheck.tsx` of the base, in the server copy only: 5 of 5 failed, for example "expected No. 10, received No. 15" after the undo. The test with the eight photos was written later and was not part of that run.

### Faults of my own first version, found by these tests

- A key in the same instant as the undo still decided the photo being left, because the page had not redrawn. `closeGate` and `closedUntil` repair this.
- On a slower hosted machine the position still went 2, 3, 2. Between the server's answer and the new list there is a short moment in which the photo jumped back to the front. `awaitingList` covers it. A unit test holds this case, and the browser test then passed 16 times in a row on the development server.
- With the two-person check on, the undo button was below the lower edge at 1366x768. The text was shortened and both specs now ask for the button.
- After the first press of a dispute had moved the page, a quick second `Z` would have recorded a dispute about a photo just opened. The second press now counts only after 0.4 s. I found this by reading; the team test repeats `Z` for 300 ms and finds nothing sent.
- At 1366x768 the last line of the question before a dispute was cut off. It is now brought into view, and the team test asks for it.

## 2. The second round: what was sent back, and what I found on the way

| Point | Commit | What it does | Proved by |
| --- | --- | --- | --- |
| R1. One act takes back one verdict | `e6a774460` | After an undo the next one is taken only when the reopened photo has been visible for 0.4 s (`undoHeld`, `photoSeen`, `undoWaits` in `ReviewMode.tsx`). Both undo buttons are off until then. `onePress` (`useReviewSteps.ts:17`) ignores a click with a count above 1 and a held Enter. | browser, three tests "…눌러도 한 장만 되돌리고 그 사진에 머문다": `Z` twice 150 ms apart, a double click, Enter held for 1 s. Each ends on photo B with one verdict taken back; a new `Z` then takes back C |
| F1. The wait holds for every photo not yet seen | `e6a774460` | The second press of a dispute asks the same `photoSeen`, also when the page did not move | team, step "이견으로 남는 되돌리기", the part with "다음" |
| F2. `Z` before the verdict is stored | `6fa3da05a`, `4b3b003c5` | One notice per press: "판정을 저장하는 중입니다. 저장된 뒤 다시 누르십시오.", in the first review and in the second check | team, steps "저장되기 전의 Z는…" and "두 사람 확인: 저장되기 전의 Z와…" |
| F3. Ways of the gate without a test | `307826af7` | Tests only | team, step "연결이 끊겨 실패한 되돌리기…" and the refused undo in the second check (the 409 is simulated); browser, "이전이나 다음을 누르자마자…" (`P` and `F` right after "이전" and "다음") |
| Merge of `4c1eb8729` | `85605a5cb` | No conflict. Every undo says which record the row showed (`undoRecords`) | team: `records=disagreement` is sent for a dispute; two undos that the real server refuses, see below |
| The undo speaks of the row as it is now | `b19831c97` | An agreement does not raise the record number. At the same number the row read again is now the newer one (`latestRow` in `useDecisions.ts`, `own` in `useReviewSteps.ts`, `verdictToTakeBack`) | unit, group "되돌리기"; team, step "두 번째 의견의 되돌리기" |

The two real refusals: the second person takes the agreement back in another window, then presses `Z` here. With the first opinion hidden the server answers 409 `no_decision`; with it shown, 409 `undo_records_changed`. In both cases one request is sent, nothing is recorded and the page stays on that photo.

**The R1 tests against the code before the change** (the six page files of `85605a5cb`, in the server copy only): 4 of 20 runs fail, `Z` twice and the double click at both sizes. Enter held passes there too, because the page already refused repeated keys. That test guards the behaviour, it does not show a fault. The test with the keys right after "이전" and "다음" also passes there, as expected for F3.

**Two faults found by the longer tests**

- "다음" did not end on the photo the person came from when that photo was decided in this window and had left the list. The page opened the first undecided photo instead. Repaired in `d4c7b0517` (`nextStep`), with a unit test.
- After the merge the undo button of a photo opened by "이전" was partly below the edge at 1366x768. Two things pushed it: the longer line "합격 의견을 냈습니다 · 두 번째 확인을 기다립니다", and the note "모델 판단과 다르게 확정". Repaired in `970775f4b`: a shorter sentence there ("바꾸려면 확정 되돌리기(Z)를 누르십시오."), and the button is brought into view when the photo opens. The team test asks for sentence and button on all three photos.

## 3. What I decided where the task left room

- **How far back "이전" goes.** To every photo this person decided in this window, the latest first. After the oldest one it goes on to waiting photos that stand before the starting photo in the list, that is, photos the person skipped. Then it is off. Photos after the starting photo are reached with "다음".
- **"이전" after browsing with "다음".** It opens the photo decided last, not the one looked at last. This is the literal rule of the task. Before the first verdict it is the previous photo of the list, as before.
- **What "다음" does at the end.** It ends on the photo the person came from. From there it is the next photo of the list, as before. If that photo has left the list and was not decided here, the first photo without a verdict is opened.
- **`Z` on a photo opened by "이전"** takes back that photo's verdict, not the last one. The line under the buttons names the same photo. "닫기" is not offered there, because the line speaks of the open photo.
- **What the position counts.** It is the place of the open photo in the whole list, not the number of verdicts. While a person works through the photos it can stay at "1 / 10", because each decided photo moves to the back. The explanation at the number now begins with "지금 사진이 목록에서 놓인 자리이며, 판정한 장수가 아닙니다." The number goes down only when the page returns to a skipped photo or after an undo. A photo that is no longer in the list shows "바로 연 사진".
- **The last photo.** When nothing is left, the page stays on the photo just decided and keeps its present text. The new sentence appears only on photos opened by "이전".
- **A refused undo in the second check.** The page stays on the open photo, and the existing sentence names the other one. For 0.4 s after the refusal no answer is taken.

## 4. At the merge

Trial merges of the final code on 2026-12-24 with `ft-resultcounts-1` (`ca74daa7f`), `fx-lowwindow-1` (`52e7a9cae`), `fx-stagepages-1` (`0a5a187ee`), `fx-smallrows-1` (`6b84cd7c2`), `au-copy-1` (`101758927`) and `rc-guard-1` (`d2cfe0b3a`) show no conflict in any file changed here. `rc-explain-1` and `rc-perf-1` conflict in `ReviewMode.tsx`, and they do so with `4c1eb8729` alone as well. A merge without a conflict is not a check of the behaviour: see the two parts below.

Four existing files were changed.

**`web/src/screens/inspection/ReviewMode.tsx`** (changed by most branches):

- three imports at the end of the block;
- the properties `rows` and `prepended` are read under other names, and `useReviewSteps` gives back the list the page uses;
- `undoOrDispute` moved below `go`; `openPhoto` is new and `go` calls it; the values `undoHeld`, `photoSeen` and `storing`;
- `rowKey` is empty during an undo; after `guard` the lines on the wait and on bringing the undo button into view; one condition in the effect that clears the armed presses;
- in the key handler the branches for previous, next and `Z`; the two step buttons; `disabled` and the click of the two undo buttons;
- the explanation of the position; the grey text beside "확정함"; two `ref`s; the condition around "닫기".

`decide` and `record` were not touched, and nothing was put around the confirming buttons.

**`web/src/screens/inspection/useDecisions.ts`**: `latestRow` compares with `>` in place of `>=`, with its comment. It is the same change as in `ft-resultcounts-1`.

**`web/src/screens/access/SecondInspectionCheck.tsx`**: two imports, the value `closedUntil`, one line each in the success, the refusal and the start of the undo, the notice in `undoLast`, and the first line of `act`.

### With `ft-resultcounts-1`: the read-only rule wins

There `claimed` holds only the requests under way, so a photo that stayed or became a re-check could be decided again after "이전". The following hunk keeps it read-only. **It is written, not run**, because that branch is not merged here. The way to change such a photo is the undo. A photo that waits again is decided when it is opened from the list or comes again in the order of waiting photos (`opened.from` is `null` in both cases).

```diff
--- web/src/screens/inspection/ReviewMode.tsx
   const { opened, show, rows, prepended, decided, recorded } = useReviewSteps({
     …
     claimed,
+    visited,
     saved,
     latest,
   });
     …
-  const rowPending = row !== undefined && canDecide(row) && !claimed.has(row.id) && !locked;
+  /** '이전'으로 되짚어 연, 이 창에서 판정한 사진은 읽기만 한다. 재검으로 남았거나 돌아온 사진도 같다. */
+  const lookedAt = row !== undefined && opened.from !== null && visited.has(row.id);
+  const rowPending =
+    row !== undefined && canDecide(row) && !claimed.has(row.id) && !lookedAt && !locked;
     …
                 ) : claimed.has(row.id) ? (
                   <span className="muted">{M.recording}</span>
+                ) : lookedAt && isPending(row) ? (
+                  <span className="muted">{ST.waitsAgain}</span>
                 ) : processFailed ? (
--- web/src/screens/inspection/useReviewSteps.ts
   claimed,
+  visited,
   saved,
     …
   claimed: ReadonlySet<number>;
+  /** 보내는 중이거나 저장된, 이 창에서 판정한 사진 */
+  visited: ReadonlySet<number>;
     …
-      (r) => awaitingList(r, claimed, saved),
+      (r) => awaitingList(r, visited, saved),
     …
-  }, [loaded, claimed, saved, rank, prepended, extra]);
+  }, [loaded, visited, saved, rank, prepended, extra]);
--- web/src/messages.steps.ts
+  /** 이전으로 연 사진이 다시 재검 대기이다 */
+  waitsAgain: '이 사진은 다시 확인을 기다립니다. 목록에서 열면 판정할 수 있습니다.',
```

- `decidedHere` keeps `claimed`. With `visited` a photo decided a second time would not move to the end of the order.
- `storing` needs no change: it asks for claimed photos without an answer.
- **First condition, no verdict that does not stand.** `own` is `null` when the row has no decision or needs a review, so the line under the buttons names nothing. Without `waitsAgain` the page would say "아직 검사 결과가 없어 판정을 확정할 수 없습니다.", which is wrong here. A pass that waits for the second person is a recorded opinion and keeps "합격 의견을 냈습니다 · 두 번째 확인을 기다립니다" and its undo.
- **Second condition, a record closed without a photo** (`close` of `rc-perf-1` and `rc-explain-1`). The server keeps its decision empty, and `close` does not set the last verdict. So `own` and the line are empty and no undo is offered when "이전" opens it. This is from reading; it needs a test at that merge. The line of the closed record must stand before `waitsAgain`.
- To run after that merge: both `undo-keys` specs, above all "목록 위치와 이전·다음 단추는…", and one new test: a photo that stayed a re-check, opened by "이전", takes no `P` and no `F`, and takes them when opened from the list.

### With `fx-lowwindow-1`

There `confirmGate.open` means that the whole photo is in view, and `rejectOpen` that a part of it is. `photoSeen`, `undoWaits` and the effect that ends the wait read `open`. With `rejectOpen` in these three places a photo that is only partly in view does not hold back the undo. That is my proposal; without it the undo waits until the whole photo is in view.

### Other files

**`web/e2e/apply.spec.ts`, line 349** (allowed by the coordinator, own commit; `who-changes` lists `ft-resultcounts-1`, `au-copy-1`, `fx-startfolders-1`, `fx-labeledit-1`):

- old: `page.getByText(/(합격|불합격)으로 확정해 서버에 기록했습니다\./).first(),`
- new: `page.getByText(/(합격|불합격|처리 불가 마감)으로 확정해 서버에 기록했습니다\./).first(),`

The spec presses `Z` and then decides eight photos. It now starts at the photo taken back, so the last of the eight is an unreadable photo that is closed.

**The manual.** `docs/manual/inspector.md` is changed by many branches, so I left it. Proposed text for the section on the one-by-one review:

- Item 4, after the sentence on the buttons: "이 창에서 판정한 사진이 있으면 `이전`은 마지막에 판정한 사진부터 거꾸로 엽니다. 이렇게 연 사진은 읽기만 하며, 바꾸려면 `확정 되돌리기`(`Z`)를 누르십시오. `다음`을 누르면 보던 사진으로 돌아옵니다. `12 / 450`은 지금 사진이 목록에서 놓인 자리이며, 판정한 장수가 아닙니다."
- Item 5, after the first sentence: "되돌린 사진이 바로 열리며, 사진이 0.4초 이상 보인 뒤부터 다시 판정할 수 있습니다."

## 5. Left for later

- **`LineReview.tsx` does not have this fault** (read, not changed). After a verdict the page stays on that photo until "다음 사진 확인", and `Z` takes back that same photo. There is no "이전". Every entry, also an undo, raises the record's number (`line_inference.py`, `line_action`), and the visible time hangs on that number, so it starts again.
- On this base a photo that waits again, because its verdict became a dispute or the agreement was taken back in another window, shows "기록하는 중" and cannot be decided until the review is opened again. `claimed` still holds it. `ft-resultcounts-1` ends this.
- A dispute about a photo that cannot be shown at all is not taken on the second press. The buttons for the undo are off in the same case after an undo. This is the literal meaning of "not before the photo was seen".

## 6. What was run

Nothing was run on the author's own computer. "Final code" is commit `307826af7`; only this report came after it.

| What | Where | Result |
| --- | --- | --- |
| Type check, lint, all unit tests, build (`mvg web`) | hosted, run 51493892334 | passed |
| 24 browser spec files with invented data (`mvg browser`) | hosted, run 51495409495 | 219 passed, 0 failed, 0 skipped |
| Team server: `undo-keys`, `second-check`, `second-check-undo` (`e2e-team`), each twice | development server | 10 passed |
| Team server: `waiting-pass`, `review-claude-guard`, `crosscheck-guard`, `line-review` | development server | 4 passed |
| Real backend: `apply`, `review-pace`, `review-state`, `today-single`, `work-layout` (`e2e-http`) | development server | 13 passed |
| `e2e/undo-keys.spec.ts` with the page files of `85605a5cb` (the counter-check of section 2) | development server | 4 of 20 failed, as intended |

All on the final code, except the counter-check, which ran with its last test file and the older page files.

The 24 files of the hosted browser run: `undo-keys`, `review-steady`, `apply`, `second-check`, `review-dwell`, `review-state`, `review-volume`, `work-layout`, `adopt`, `today`, `viewer`, `evidence`, `explanation`, `field-evidence`, `crosscheck-verdict-second`, `crosscheck-review-guard`, `review-claude-guard`, `crosscheck-explain-2026-12-20`, `clock-independence`, `contracts3`, `operation`, `help-report`, `photo-screen-toast`, `line`.

On the way to the final code the team spec failed several times: for the two faults named in section 2 and for wrong assumptions in the test itself. One start of the first three team specs ended before any test, because two page builds ran at the same moment; they were then run alone.

**No backend test was run on its own**, neither the whole suite nor the tests that came with `4c1eb8729`. No server file was changed here; the merge brings those of `fx-secondcheck-1` unchanged.

## 7. What I looked at

Pictures from the team test on a real team server with generated photos. They are not in the repository. I did not look at every state at both sizes; the sizes are named.

- **The new sentence** "판정을 저장하는 중입니다. 저장된 뒤 다시 누르십시오.", in the first review and in the second check, at 1366x768 and 1920x1080: one notice at the lower right, on one line, readable in full. At 1366x768 it covers the lowest part of the side panel while it is shown, like every notice.
- **"이전" with the two-person check on**, both sizes: "합격 의견을 냈습니다 · 두 번째 확인을 기다립니다 · (이름) · (시각)", "저장됨", "바꾸려면 확정 되돌리기(Z)를 누르십시오." and the undo button. At 1366x768, with the note "모델 판단과 다르게 확정", the panel is moved up a little: the button is whole, and the file name at the top is partly hidden.
- **The second person's "이전"**, 1366x768: the agreement, the reason and the undo button are inside the window. After the undo the same photo is open and both buttons are active.
- **A dispute after the first `Z`**, 1366x768: the button reads "다른 의견으로 기록" and the whole question is visible. The grey text still says "판정을 바꾸려면 먼저 확정을 되돌리십시오.", as on any decided photo. I left it.
- In the first round (`3cf4837fe`), both sizes, two-person check off: "이전" after two passes, the photo after `Z`, and the page after a refused undo.

## 8. Processes

I started no server that stays. The test servers were started by the test scripts on free ports and ended with them. I stopped no process. The pictures and my working copy on the development server have been removed.
