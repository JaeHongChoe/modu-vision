# sf-run-1: the inspection result page and the list of inspections (2026-12-24)

Branch `JaeHongChoe/sf-run-1`, base `33d72e021`, first examined at `9a0588787`. What changed
after the examination is in the section "After the examiner"; the sentences it corrects are corrected in their places.

Built: S366, S370 (page), S307, S18 (page half), S198/S72/S365, S228, S14. One commit per row.
Stopped: S67. Not built, as the task says: S68.

All new sentences are in the new file `web/src/messages.sfRun.ts`. No existing message file, no manual page and no
generated file was changed. Only files named by the batch and new files were changed, and two lines of
`useRunRows.ts` (the examiner's patch, D2 below). The browser cases of all rows are in
`web/e2e/run-page.spec.ts`. They use a build of the real pages whose requests can be refused or altered
(`web/e2e/fault-app.ts`, `web/e2e/fault-api.ts`), because the usual browser suite has no network to interrupt.

## What needs a decision or another branch

1. **`OperationScreen.tsx:74` can still replace an open review (rest of S198).** It shows an error block whenever the
   project cannot be read. The case that happened in practice is closed (see S198), but one short gap is left: the
   connection drops in the 1.5 seconds between a saved decision and the read of the project that follows it. The file is
   changed by ft-linetime-1, ft-evalsheet-1 and ft-resultcounts-1, so I did not touch it. It needs one condition: keep
   the page when `project.data` exists and `keepsPage(project.error)` is true (`web/src/screens/inspection/keepRead.ts`).
   `WorkingPage` in `ProjectRoute.tsx` (its `if (p.error)` block) has the same rule and needs the same condition.
2. **S370, the printed report.** The report still prints ranges such as "1~10,000,011번" after a restore. They come from
   `backend/api/v2/report_tables.py:616-627` (`ranges` and `tables`), which is outside this batch.
3. **S18, the event half.** The number in the deletion event (`backend/api/v2/lifecycle.py:623`) waits for ft-lineorig-1
   with S177.
4. **S67** is described at the end, with the eight assertion lines.

## S366: longer waits after an error

- Before: while an inspection could not be read, the page asked again every second for an open inspection and for a full
  disk (507), and every 10 seconds for a finished one.
- Now: it waits 5, then 10, then 30 seconds, and stays at 30. One successful read brings back 1 second (open) or
  10 seconds (finished). "다시 시도" reads at once.
- Files: new `web/src/api/inspectionPolling.ts`; `web/src/api/hooks.ts:40` and `:914`. The list of inspections keeps its
  own interval; the row names only the single inspection.
- Tests: `web/src/api/inspectionPolling.test.ts` (4) and the browser case "검사를 읽지 못하는 동안 5초, 10초로 …".

## S370: photos of the last watch period

- Before: "접수 없음" was shown when the last photo number equalled the total. After a restore the numbers jump by
  10,000,000, so an empty last period was shown as "사진 10,000,037번부터".
- Now: when a period starts after a number larger than the total, the page asks for the first photo of that period.
  No photo and nothing left to process gives "접수 없음"; a photo gives "이 시각부터 접수한 사진" next to the start time.
  While the answer is not known, the page says nothing about photos. Inspections without a jump read as before and
  send no additional request.
- Files: `web/src/domain/inspection.ts:62-101`, `web/src/screens/inspection/WatchHistory.tsx`, and one line each in
  `RunView.tsx:263` and `ProjectRoute.tsx:818`.
- Limit: a jump inside the last period is not recognised, because the total is then still larger than the number before
  it. The page says "사진 11번부터", which is true but does not show the jump.
- Tests: `web/src/domain/watchRange.test.ts` (3) and two browser cases (with and without a photo).
- Seen at 1366x768 and 1920x1080: each period is one line, the third says "접수 없음" or "이 시각부터 접수한 사진".

## S307: name and number open the inspection

- Before: in the list for inspectors and viewers only "열기" was a link.
- Now: name and number are one link to the same page. "열기" stays.
- File: `web/src/screens/access/ProjectRoute.tsx:445-448`.
- Tests: `web/src/screens/access/LimitedRuns.test.tsx` (1) and one browser case.
- Seen at 1366x768 and 1920x1080, as inspector and as viewer: the name is in the usual link colour, underlined under the
  pointer, on one line, and the row keeps its height.

## S18: the deletion question names the open re-checks (page half)

- Before: the question did not say that re-checks were still open.
- Now, when some are open: "이 검사에는 남은 재검 N장이 있습니다. 검사를 삭제하면 이 사진의 판정을 확정할 수 없습니다.", followed by
  the usual text. With none open the question is unchanged.
- File: `web/src/screens/inspection/RunLifecycle.tsx:159`.
- Tests: `web/src/messages.sfRun.test.ts` (1) and one browser case.
- Seen at 1366x768 and 1920x1080: the question has six lines, the new sentence comes first, and both buttons are in view.

## S198, S72, S365: a failed read (one commit)

- **S198, before:** any failed read replaced the page and closed the open review. **Now:** what was read stays. A line with
  the error, "화면에는 마지막으로 읽은 내용을 표시합니다." and "다시 시도" appears. This covers the
  manager's page, the inspector's and viewer's page, and a photo opened from a link or an assignment. The page is replaced
  only when nothing was read, when the inspection does not exist, or when the person may not read it.
- Two further causes were found and closed. A failed decision made the page read the project again, and that failure
  closed the review; the project is now read only after the inspection can be read again (`hooks.ts:1027-1035`). A failed
  read of the photo list closed the inspector's review (`ProjectRoute.tsx:772-788`).
- **S72, before:** a missing inspection gave two different sentences and a retry that could not help. **Now:** every role
  reads "이 검사를 찾을 수 없습니다. 검사 목록에서 다시 여십시오." with the button "검사 목록" and no retry.
- **S365, before:** managers and administrators read only "이 검사를 불러오지 못했습니다." **Now:** they read the reason the
  server gives; the general sentence is left for an error without one.
- Files: new `RunReadError.tsx`, `keepRead.ts` and `run-read-error.css` in `web/src/screens/inspection/`;
  `RunView.tsx:109-120`; `ProjectRoute.tsx:507-560`, `:772-788`, `:844`; `hooks.ts`.
- Tests: `RunReadError.test.tsx` (4), `web/src/api/evidenceWhileUnread.test.ts` (1), and five browser cases: review kept
  for the manager, for the inspector and for a linked photo (each also presses a decision while disconnected when the
  photo allows it, and compares the button position), the missing inspection for two roles, and the server's reason.
- Seen: at 1366x768 and 1920x1080 the line stands in the empty right part of the tab row, also when scrolled, and covers
  nothing there. A linked photo has no tabs. There the first form of the line covered the end of the sentence
  "자동 합격 보류 중 …" and the link "근거 보기" at 1366 px; it now has its own line above the photo (see "After the
  examiner"). At 420 px the line covers the tab row.
- Seen, S72: administrator and inspector get the same block with "검사 목록" and "오늘로" at both sizes. Seen, S365: the
  same block with the server's sentence and "검사 목록", "다시 시도" and "오늘로" at both sizes.
- An unsaved decision or typed text is S66 and was not changed.

## S228: "확인 시작" keeps its place at the end

- Before: the progress card disappeared at the end and everything below moved up.
- Now: a page that watched the inspection run keeps the card in the same box with a full bar and "사진을 모두 처리했습니다.".
  The introduction keeps room for two lines. An inspection opened after its end has no card, as before.
- Files: `RunView.tsx:137-139`, `:285`, `:350`, `:375-382`; new `run-progress.css`.
- Test: the browser case compares the box of the button before and after the end at 1366x768 and 1920x1080; it is equal.
- Seen: only the texts, the bar and the stop button change. In the examined state "확인 시작" was below the first screen at
  1366x768 before and after the end, with the assistant panel closed as well (top at 754 px, 14 of its 40 px in view).
  The card is lower now and the button is whole in view with the panel closed; see "After the examiner".
- An inspection stopped by a person keeps the card too, but its text and the row for the next inspection change; an equal
  position is not promised there.

## S14: thumbnail and reason in the inspector's and viewer's list

- Before: this list had neither, so a person opened each photo to learn why it was there.
- Now: both lists draw the thumbnail and the reason from one new file, `web/src/screens/inspection/RowParts.tsx`. The
  column with the name is now headed "파일" and the thumbnail "사진", as in the manager's list.
- The reason stays hidden for audit samples in every list. The rule was moved, not rewritten. This list still has no mark
  that a photo is an audit sample; the row did not ask for one.
- Files: `ProjectRoute.tsx:859`, `:876-878`, `:900`; `RunView.tsx:1032`; new `inspector-results.css`.
- Tests: `RowParts.test.tsx` (4) and one browser case each for administrator, inspector and viewer.
- Seen: in the first picture at 1366 px the new column broke file names in two. A minimum width was added; the names now
  stay on one line at 1366 and 1920 px, and a long reason takes two lines at 1366 px.

## S67: stopped by the coordinator's decision

The change would be in `web/src/screens/inspection/RunView.tsx`. The line numbers are those of the base, with those of this
branch in brackets.

- 552 (562) and 578 (588): `label: M.reviewPending(run.reviewCount)` becomes the name without the number. After the merge
  of au-copy-1 that is its `M.filterPending`.
- 587 (597): `label: M.unprocessed(unprocessed)` becomes the name without the number, "처리하지 못한 사진".

These eight assertion lines have to change with it. au-copy-1 and ft-resultcounts-1 change them too:

- `web/e2e/adopt.spec.ts` 106, 130, 145
- `web/e2e/apply.spec.ts` 279, 361
- `web/e2e-team/second-check.spec.ts` 576, 624
- `web/e2e-http/apply.spec.ts` 852

My own browser cases do not read these labels, so they need no change when the row is built or when au-copy-1 and
ft-resultcounts-1 change the words.

## S68: not built

It stays a row of the later batch, as the task says.

## Sentences for the manual

None is required. The manual picture `images/inspection-pace.png` shows a running inspection and is still right. One
sentence would help inspectors: "연결이 끊기면 화면은 마지막으로 읽은 내용을 유지합니다. ‘다시 시도’로 다시 읽은 뒤 판정하십시오."

## What was run before the examination

| Where | What | Result |
|---|---|---|
| Hosted, run 51589386524, commit `0a115c296` | `mvg web`: typecheck, lint, unit tests, build | passed |
| Hosted, run 51588878541, commit `0a115c296` | `mvg browser` with `run-page.spec.ts` | 15 passed, 0 failed, 0 skipped |
| Hosted, run 51583385204, commit `defed3bca` | `mvg browser` with the 22 specs listed below | 191 passed, 0 failed, 0 skipped |
| Hosted, run 51584151917, commit `defed3bca` | `mvg http` (real backend) with status-reads, watch-markers, lifecycle, line, viewer | 18 passed, 0 failed, 0 skipped |
| Development server, commit `0a115c296` | `run-page.spec.ts`, three times | 45 passed, 0 failed |
| Development server, commit `defed3bca` | all unit tests of `web/` | 2,068 passed in 213 files, 0 failed |
| Development server, `web/src` of the base | `run-page.spec.ts` against the old code | 14 failed as intended, 1 passed |

The 22 browser specs: run-page, adopt, apply, copy-result, evidence, lifecycle, line, narrow, model-names, progress-time,
project-access, review-dwell, review-steady, review-state, review-volume, second-check, today, work-layout, viewer,
crosscheck-review-guard, crosscheck-verdict-second, operation. After `defed3bca` only `run-page.spec.ts` changed.

The hosted web lane ran three times (also run 51582940756 on `defed3bca` and run 51587459248 on `be9edb24e`, both passed),
because the spec was corrected after the first run. Two failures of my own new cases led to those corrections:

- On the development server, "검사가 끝나도 ‘확인 시작’이 움직이지 않는다: 1920" failed once. The case went back at the moment the
  address changed, before the list was drawn. I reproduced that moment on purpose: in 1 of 8 tries the page had never been
  left, so it rightly kept its card; with a normal wait it happened in 0 of 8. The case now waits for the list.
- Hosted run 51588049691 on `be9edb24e`: 14 passed, 1 failed, "검사 삭제 확인은 남은 재검 장수를 말한다". The case read the number of
  re-checks while the inspection was still running. It now reads it after the end.

The one case that passes on the old code is the manager's list of S14. That list was not to change.

The pictures were taken on the development server at 1366x768 and 1920x1080, some also at 420 and 900 px. They are outside
the repository.

A trial merge of this branch with every local branch that changes the same source files gave no conflict that the base does
not have as well. That is a check of the text only; the merged trees were not tested.

Not run then: the whole browser suites, the team server specs (`web/e2e-team`), and any backend test, because no backend
file was changed. The missing team specs are why the fault R1 was not found here.

## After the examiner

Pages and tests: commits `6cd2bca1a` (R1), `c24d6ee8b` (F2) and `c4ac036c9` (F1).

### R1: an inspector's open review stayed only while its first photo was in the list

- The fault came with `256f87a2d`. After the last decision the re-check list and the reject list are read again, one answer
  after the other. A rejected first photo is in neither for a moment, so the review closed and opened again at that photo:
  no end message, and the last decision could not be taken back with Z.
- Repair (`ProjectRoute.tsx:772-798`): for somebody who decides, the review is drawn while a photo is open and the list is
  not loading, and it starts at that photo, as on the base. Only the condition on a failed read stays away.
- The read-only photo of a viewer could meet the same moment when another person decided the photo. The page now keeps the
  row that was found last while the lists are being read again (the end of that wait came with D2 below).
- Two new browser cases let the re-check list answer 1.5 seconds before the reject list. Inspector: the review stays on its
  photo, "재검 사진을 모두 확정했습니다" appears, and Z takes the last decision back. Viewer: the photo stays open and then
  shows "불합격". With the earlier condition put back, both fail.

### F1: "확인 시작" is whole in view at 1366x768

- The card that stays at the end is 102 px high instead of 146 px (`run-progress.css`): less space above and below, and
  between its three lines. No text and no order changed.
- Measured with the assistant panel closed, before and after the end alike: the button is at 710 to 750 px of 768. At
  1920x1080 it is at the same height, with the panel open or closed.
- **With the assistant panel open at 1366x768 the button is still below the first screen** (766 to 806 px), because the
  narrower page puts it under its text. The card would have to give up another 38 px, more than one of its three lines.
  I did not do that.
- The browser case closes the panel, and now also asks that the whole button is in view after the end, at both sizes.

### F2: the notice on a linked photo covers nothing

- The notice has its own line above the review (`run-read-error.css`). The photo gives up that height, and everything in the
  review moves down by 54 px when the notice appears. I wrote here that this cannot put one button under a pointer that
  aimed at another. That holds for the two decision buttons, not for kinds; see D1 below.
  In the tab row the notice is as it was and moves nothing.
- New browser case at 1366x768 with the assistant panel open: no text lies under the notice, "근거 보기" can be pressed, and
  both decision buttons are whole in view. The older case of a linked photo in the same file compared the position of the
  button; for the linked photo it now asks that the notice ends above the review.
- Seen at 1366x768 and 1920x1080 with the panel open and closed, and at 1366x600, where the notice, the heading and both
  decision buttons are in view.

### R2: the looks

S18, S307, S370, S72 and S365 were looked at on the development server at 1366x768 and 1920x1080. What I saw stands in each
section; nothing had to be changed. The two sentences the examiner named are corrected in S198 and S228.

### Runs after the examination

| Where | What | Result |
|---|---|---|
| Hosted, run 51604267018, commit `c4ac036c9` | `mvg team` with second-check, waiting-pass, review-claude-guard | 5 passed, 0 failed, 0 skipped |
| Hosted, run 51605376580, commit `c4ac036c9` | `mvg browser` with run-page, review-steady, progress-time, narrow, apply, viewer, project-access, second-check, work-layout | 99 passed, 0 failed, 0 skipped |
| Hosted, run 51607417307, the same pages and tests with this report | `mvg web`: typecheck, lint, unit tests, build | passed |
| Development server, the same pages and tests | `run-page.spec.ts` | 18 passed, 0 failed, 0 skipped |
| Development server, earlier condition of R1 put back | the two new cases of R1 | 2 failed as intended |

Not run again: the other team specs, `mvg http` and the other browser specs of the first list.

The remaining gap of S198 in `OperationScreen.tsx` and `WorkingPage` is row S382 and was not touched.

`AGENTS.md` is not tracked at this base. I read the copy in the main checkout, and `CONTRIBUTING.md`.

The working copy on the development server was removed again after the last run. No process that I started is still running.

## After the second examination (12acafda6)

One commit for each point: D1 `5710dc8d1`, D2 `aeb8f6277`, D3 `26e593d55`, D4 `69759a78b`.

### D1: nothing that records moves under a pointer that did not move

- **When the connection comes back,** the line keeps its height until the review is left and says "최신 내용을 다시
  불러왔습니다." The sentence does not speak of the connection, because the same line also follows other errors of reading.
  The case of the linked photo compares the place of the button before and after that moment again.
- **When the notice appears: found.** With the connection failing once and the server answering the press, a press at that
  moment was recorded on the control that had moved under the pointer: aimed at kind 3, recorded kind 1, at both sizes, with
  4 and with 12 kinds.
- **Built** (`movedUnder.ts`): when the height of the line changes, presses below it are refused until the pointer has left
  the control that came under it, or until 0.4 s after the changed page was drawn (`MIN_DWELL_MS`, no new number).
- My reading of "until the pointer has moved": a shake of the hand inside the same control does not count, because it would
  end the protection before most presses. A touch has no resting place, so it waits the 0.4 s. Keys are not refused, they
  have no place. A refused press shows no sentence of its own; the notice has just appeared.
- **The case** runs at both sizes with 4 and 12 kinds. It opens the example inspection as one that sorts by kinds, so the
  buttons are the page's own and not copies; only the answer to the decision is written down by the test. The press at the
  appearance (with a shake of 2 px) is dropped, a press after moving to the aimed kind is taken at once, and a press at the
  moment the notice goes records the aimed kind. The presses are sent by script in the same frame, not by a real mouse.

### D2: the kept row ends

The examiner's patch is taken as it is; I read it and found it right. The row can be missing from every list only while a
list is being read or is about to be. It adds two lines to `useRunRows.ts`, a file that is not in my batch and that
rc-perf-1, rc-explain-1, fx-evalinput-1 and fx-evalsplit-1 also change. New case: the rejected photo stands on the next page
of the rejects, and the viewer's photo closes.

### D3: the case for the covered sentence

It runs with the assistant panel closed and open. On `9a0588787` the closed one fails with "자동 합격 보류 중 …" and "근거 보기",
the open one passes there. Both pass on the head.

### D4 (S390): "확인 시작" waits for the list after the end

- New hook `useStartWait.ts`, used by `RunView.tsx` and by `Rows` in `ProjectRoute.tsx`. After the end the button is off and
  the page says "확인할 사진을 불러오는 중입니다. 잠시 후 확인을 시작할 수 있습니다." (an existing sentence). While a run is going
  nothing changes.
- The wait ends with the first list read after the end. Later readings, for example after a colleague's decision, do not
  switch the button off again.
- The review that opens by itself from the first page ("재검 N장 · 확인 시작") used the same first photo, so it waits too. That
  was not asked for in words. Its cases, and a gap they showed, are under E1 below.
- A failed reading ends the wait with the error the page already shows. The manager's button stays off then; the inspector's
  button is not shown while there is an error, as before.
- Cases for manager and inspector: the answer is held back, the button stays off and in its place, and the review then opens
  on the first open photo of the full list. A second pair covers the failed reading.

### Runs and looks

| Where | What | Result |
|---|---|---|
| Hosted, run 51622539500, commit `69759a78b` | `mvg web` | passed |
| Hosted, run 51623076482, commit `69759a78b` | `mvg browser` with run-page, review-steady, review-state, review-dwell, progress-time, narrow, apply, viewer, project-access, second-check, work-layout, today, lifecycle | 142 passed, 0 failed, 0 skipped |
| Hosted, run 51623860248, commit `69759a78b` | `mvg team` with second-check, waiting-pass, review-claude-guard, line-review, photo-work, roles | 26 passed, 0 failed, 0 skipped |
| Development server, commit `69759a78b` | `run-page.spec.ts` | 28 passed, 0 failed |
| Development server, `web/src` of `12acafda6` | the cases of D1, D2, D3 and the held-back list of D4 | 8 failed as intended, 2 passed (D3, repaired there already) |
| Development server, only the refusal of D1 taken out | the four cases with kinds | 4 failed as intended |
| Development server, `web/src` of `9a0588787` | the two cases of D3 | closed failed as intended, open passed |

Earlier runs on the development server failed through my own tests: two assertions compared the button before and after a
press that opens another photo, and the case of D2 first looked for a wrong word. Both are corrected.

Looked at on the development server at 1366x768 and 1920x1080, assistant panel closed: the linked photo and the linked photo
with 12 kinds before, during and after the notice; both pages of D4 during the run, while waiting and after. Nothing had to
be changed. Not looked at then: the pages with the panel open (see E2 below), and the viewer's page of D2, whose
look did not change.

Not run: `stage.spec.ts` (it is not on this branch), `low-window.spec.ts` (the same), a trial merge, `mvg http`, and any
backend test. The working copy on the development server was removed. No process that I started is still running.

## Two points after that (c951e1f4d)

One commit for each point: E1 `62efedb04`, E2 `b65974ba0`.

### E1: the review that opens by itself

- **The cases showed that it did not wait.** Somebody looks at an inspection while it runs, goes to another page, the
  inspection ends, and "재검 N장 · 확인 시작" leads back. The page then still holds the inspection as it was read before, "in
  progress", so it opened the review at once on the old list. The button itself was right.
- Repaired: the review opens by itself only after this page has read the inspection once, and after the list where the
  inspection has ended.
- **A failed reading behaved differently.** The button is off while the list cannot be read, but the review opened by itself
  on the old list. The case shows that it opened; that it would also have opened with the inspection already read as ended
  I know from reading the code only. It now follows the button. When "다시 시도" succeeds, the review opens on the first open photo.
- If the inspection itself cannot be read, the page goes on with what it had read, as before: the notice stands above it, and
  the review may open on the old list. I left that as it is; it has no case.
- Four cases, a held-back list and a failed list, each through two real buttons: the manager's line on the first page, and
  "운영 현황" of an inspector. The button of the list that hands out photos opens one named photo and is not concerned.

### E2: the line of the notice has one height

- With the assistant panel open at 1366x768 the usual sentence of a lost connection takes one line, as the new sentence does.
  A longer sentence of the server takes two. The line then grew from 42 to 46.4 px and the decision buttons moved by 4.4 px.
- The line now always has the height of two lines (four in a window up to 760 px wide), whichever sentence stands in it. A
  still longer sentence scrolls inside the line. The hidden copy of the old sentence that kept the height is gone.
- The buttons therefore move down by 58 px instead of 54 px when the notice appears. The refusal of D1 covers that moment.
- Opening or closing the panel or changing the window still lays out the rest of the page anew, for example the heading above
  the photo. The line no longer adds to that.
- Case at both sizes with the panel open: short sentence, long sentence, new sentence; then the panel closed and the window at
  1000 px. The height of the line is the same throughout, and in one layout the button does not move with the sentence.
- Looked at on the development server at 1366x768 and 1920x1080 with the panel open and closed, and at 390x844, each with the
  three sentences. Nothing had to be changed.

### Runs

| Where | What | Result |
|---|---|---|
| Hosted, run 51632373684, commit `b65974ba0` | `mvg web` | passed |
| Hosted, run 51632884093, commit `b65974ba0` | `mvg browser` with `run-page.spec.ts` | 34 passed, 0 failed, 0 skipped |
| Development server, commit `b65974ba0` | `run-page.spec.ts` | 34 passed, 0 failed |
| Development server, `web/src` of `c951e1f4d` | the four cases of E1 | 4 failed as intended |
| Development server, `web/src` of `c951e1f4d` | the two cases of E2 | 2 failed as intended |

Not run again: `mvg team` and the other browser specs of the section before.

The working copy on the development server was removed. No process that I started is still running.

## After the third examination (113672046)

One commit for the product and its cases: `ffb6feb37`.

### R1: a pointer on its way

- The refusal ended as soon as the pointer was over another control. A pointer that was on its way to kind 3 when the notice
  appeared therefore recorded kind 1, which had come to that place.
- `movedUnder.ts` no longer looks at where the pointer was. Every pointer press on what moved is refused until 0.4 s
  (`MIN_DWELL_MS`) after the changed page was drawn. Keys and assistive technology are taken as before.
- "What moved" is asked with both conditions: inside the parent of the line and after the line in the document, and not the
  line itself. The assistant panel, the header, and anything placed before the line stay usable at once.
- A refused press shows nothing. It lasts 0.4 s, and a sentence would move the page again.
- 58 px instead of 54 px (E2) is covered by the same refusal.

### Cases, each at 1366x768 and 1920x1080

**Presses with 12 kinds** (real pointer; the finger and the first two frames are made in the page). An attempt that comes later
than 0.38 s is not counted and is made again.

| Press | `c951e1f4d` | New head |
|---|---|---|
| on its way to kind 3, 0.13 s | kind 1 recorded | nothing |
| on its way, 0.25 s | kind 1 recorded | nothing |
| leaves the control and comes back, 0.13 s | kind 1 recorded | nothing |
| on its way, pressed in time and held until 0.7 s | kind 1 recorded | nothing |
| on its way, two presses at once | the first was taken; the second met the next photo | nothing |
| resting; first two frames; finger at 0.08 s | nothing | nothing |
| pressed before the notice and released after it | not reached | nothing |
| on its way, 0.5 s; finger at 0.55 s | not reached | the kind under the pointer |
| key 3; Enter on a button with the focus | not reached | recorded at once |

"Not reached": on the old code the test stops at the two presses. The shaking pointer is in the older cases
with 4 and 12 kinds. Those also press a second control at once and again after 0.5 s; that second part passes on the old code
too, so it proves nothing about R1. The table above does. A click without a pointer (assistive technology) has no case of its
own; the code for it did not change.

**Every control of the page.** At the first frame with the notice, and again about 0.15 s later, each visible button, link, input
and label is pressed once by the test. Moved must mean refused, in its place must mean taken. No exception was found.

| Page | Moved, all refused | In place, all taken |
|---|---|---|
| pass and reject | 16 | 27 |
| 12 kinds | 25 | 27 |
| settlement of a disagreement | 23 | 27 |
| viewer | 6 | 21 |
| second check (agree, other opinion) | 12 | 27 |

- Moved: previous, next, back to the list, the controls of the photo, the decision buttons, "근거 보기", the fields and the button
  of the settlement, the opinion and "맡기 해제" of the second check, the switches of the overlay, the link to the large photo.
- In place: header, project tabs, the assistant panel (open), and a button that the test puts before the line. The page itself
  has no control there today.
- The settlement is put into the answer by the test, because the example data have none.
- On `c951e1f4d` all ten fail, only because the panel is refused. With "inside the parent" alone, the two that I ran (pass and
  reject) fail, only because the button before the line is refused.
- Left out of the table: controls that show only after another press or on other photos (the form that closes a photo that could
  not be processed, undo after a decision, the open brightness menu, closed folds, the blind form of the second check). They
  stand inside the same section after the line, so the rule reaches them; no case shows it.

**The panel with the real pointer.** "도우미 접기", pressed as soon as the notice is there, folds the panel.

### If the inspection itself cannot be read

- The person sees the notice "… 화면에는 마지막으로 읽은 내용을 표시합니다." and below it the review, opened on the first open photo
  of the list as last read. That may not be the first photo of the new list.
- A press there can record a verdict if the server answers the decision. It is recorded for the photo that is shown, never for
  another one: the press belongs to the photo that has been drawn for 0.4 s, and it carries the revision of that photo.
  Only the order of the photos can differ, so I built nothing.
- One case through each of the two buttons: the inspection is refused, the list is held back, a reject is recorded for the photo
  shown; the new list arrives, the review stays on its photo, and the next reject is again recorded for the photo shown.

### Runs

| Where | What | Result |
|---|---|---|
| Hosted, run 51637454917, commit `ffb6feb37` | `mvg web` | passed |
| Hosted, run 51637936972, commit `ffb6feb37` | `mvg browser` with run-page, second-check, project-access, crosscheck-explain, label-quality, today, calibration, evidence, field, field-evidence, review-state | 123 passed, 0 failed, 0 skipped |
| Hosted, run 51638663957, commit `ffb6feb37` | `mvg team` with second-check, photo-work | 12 passed, 0 failed, 0 skipped |
| Development server, commit `ffb6feb37` | `run-page.spec.ts` | 50 passed, 0 failed |
| Development server, `web/src` of `c951e1f4d` | the 20 cases of the notice and of the old list | 12 failed as intended (2 presses, 10 tables), 8 passed (4 older cases with kinds, 2 panel with the real pointer, 2 old list) |
| Development server, "inside the parent" alone | the table of pass and reject | 2 failed as intended |

A first run on the development server had 1 failure of 24, in my test: it opened photo 5 before the inspection had processed it.

Not run: `stage.spec.ts` and `low-window.spec.ts` (neither is on this branch), a trial merge, `mvg http`, any backend test. No
look at the pages: nothing visible changed.

The working copy on the development server was removed. No process that I started is still running.

## On the batch (c8231b831)

The branch was brought to `c8231b831` by a fast-forward. The repair is one commit, `87f31b0c7`.

### The cause

- One sentence moves the button in both cases: "사진이 없는 기록은 부품 처리 내용을 적고 닫습니다." It stands in the note beside "확인 시작"
  when the list holds a photo that could not be processed. It came with commit `4112c188f` (in xg-perf-3 and xg-perf-4) and
  reached the batch through rc-perf-1.
- The card let its content break into rows. The longer note no longer fitted beside the button, so the button went to the left end
  of a second row, 77 px lower at 1366 px. While the list is read the note is short and the button came back up: that is the jump.
- Checked by a run: with only that sentence taken out the button stands where it stood on my head, with the panel closed.
- The box of replaced photos, the closed records and `regionHeld` have no part in it.

### What the measurement showed besides

- **With the panel open at 1366 px the button wrapped without that sentence too**, so already on my own head. My cases had the panel closed.
- **With every note on the page the button was below the first screen at 1366x768**, also without that sentence: bottom edge at
  902 px, with the panel open at 978 px.
- **On the inspector's page the button moved 72 px to the right when the inspection ended**, because the words before it changed.

### The rule and the repair

The next step of a person comes first. A note breaks its lines or stands below; the button does not move.

- `apply.css`: the card has one row. The button stays at the top right, and a long note breaks beside it.
- `RunView.tsx`: the notes about second checks, held passes and held rejects stand below the card. Before, the first stood above
  the counts and the others between the counts and the card. The counts still come before the card, as `review-steady.spec.ts` asks.
- `ProjectRoute.tsx`: on the inspector's page the button is the first of its row.
- No sentence was removed or changed, and no control went to another page.

### The place of the button at 1366x768

Bottom edge in px, the first screen ends at 768. "Every note": region of the inspection, second checks, held passes, held rejects.

| Page | Batch: running / list is read / after | Repaired, all three |
|---|---|---|
| administrator, panel closed | 826 / 750 / 826 | 685 |
| administrator, panel open | 826 / 750 / 826 | 685 |
| administrator, every note, panel closed | 978 / 902 / 978 | 705 |
| administrator, every note, panel open | 999 / 922 / 999 | 705 |
| inspector | 327, moves 72 px sideways | 327, does not move |
| inspector, every note | 347, moves 72 px sideways | 347, does not move |

The manager had the same numbers as the administrator on the batch; on the repaired page the cases below cover the manager. At 1920x1080
the button was in view before too, and only the inspector's moved.

### Cases

- Twelve new ones: administrator, manager and inspector, both sizes, panel closed and open, each with every note. In all three
  states the button is whole in view and its box is the same.
- On `web/src` of `c8231b831` eight of the twelve fail as intended: administrator and manager at 1366 px, the inspector at both sizes.
- The two cases that failed on the batch pass unchanged.
- The table of controls on five pages again, both sizes: no control that moved was taken, none in its place was refused.
  Moved 16, 25, 23, 6 and 12 as before; in place 27, 27, 27, 20 and 27 (the viewer's page has one less than on my head).

### Runs

| Where | What | Result |
|---|---|---|
| Development server, commit `87f31b0c7` | `run-page.spec.ts` | 62 passed, 0 failed |
| Development server, the same source before the commit | run-page, review-steady, adopt, narrow | 102 passed, 0 failed |
| Development server, `web/src` of `c8231b831` | the twelve new cases | 8 failed as intended, 4 passed |
| Hosted, run 51650187010, commit `87f31b0c7` | `mvg web` | passed |
| Hosted, run 51651869924, commit `87f31b0c7` | `mvg browser` with run-page, stage, today, folder-choice, operation, result-fixes, review-steady, adopt, narrow, lifecycle, line, second-check, project-access, evidence | 229 passed, 1 failed, 0 skipped |
| Hosted, run 51654758580, commit `87f31b0c7` | `mvg team` with roles, second-check, line-review, photo-work | 24 passed, 0 failed, 0 skipped |

The one failure is `result-fixes.spec.ts`, "모델 비교 표의 이름 칸은 도우미를 연 1366 화면에서도 제 폭을 지킨다" (line 108): it waits for the open
assistant panel, which starts closed on the batch. It was known and is not of this branch. The seam for it, `60e8a6abe`, came to the
batch after the commit that this branch was brought to, so it was not run here.

Looked at: administrator and inspector at 1366x768 and 1920x1080, panel closed and open, across the three states. Nothing more had to
be changed. The pictures stayed on the development server; three reduced sheets were on this machine for the look and are deleted.

### Not covered

- **A watched folder.** While it is watched, the card with the state of the watching stands above the counts, and "확인 시작" is
  below the first screen for administrator and manager at 1366x768 (bottom edge 954 px, 1,095 px on the batch). When the watching is stopped
  that card goes and the button moves up by 356 px. This was so before the batch. To change it, that card with "일시 정지" and "감시 중지"
  would have to stand below the start card, which needs a decision. The inspector's button is in view there too.
- A stopped inspection with unprocessed photos, and a trial inspection, each add one more line above the button. Not measured.
- Not run: `mvg http`, any backend test, the whole browser suite.

The working copy on the development server was removed at the end; the pictures are still there. No process that I started is still running.

## S415: a watched folder (51d846fe4)

The rule: the next step of a person comes first; a secondary control or a note stands below; the button does not move. The branch was
fast-forwarded to the batch head `51d846fe4`. Product and cases: `73962d6a8`.

### What changed

- The page of a run now reads: heading and lead, progress card (not for a watched folder), counts, start card, then everything else.
  "Everything else" of a watched folder is, from the top: the card of the watching with "일시 정지" and "감시 중지", the pace, the note of a
  stopped watching, the box of replaced photos, the box of skipped photos, the second checks, the held notes, the list.
- The lead still says that the folder is watched. It uses the width of the page and keeps two lines in every state, because its
  sentence is one line while the folder is watched and two after the stop. No sentence was removed or changed.
- When somebody else decides the last open re-check while the folder is watched, the place of the start card stays empty until the
  watching ends or the review is opened. Without this "일시 정지" would come up to the place at which a person aims for "확인 시작".

### "확인 시작", top and bottom edge in px

The numbers are the same for the panel closed and open and for administrator and manager. "All notes" means region, second checks, two held notes,
replaced and skipped photos together.

| State | 1366x768 | 1920x1080 |
|---|---|---|
| Watching, paused, stopped; no note | 539 to 579 in all three | 539 to 579 in all three |
| Watching, paused, stopped; all notes | 559 to 599 in all three | 559 to 599 in all three |
| Before (`51d846fe4`), watching, 1366x768 | bottom 954, with all notes 1,095; 356 px higher after the stop | |

The card of the watching begins at 657 px (677 with all notes) at 1366x768 and at 637 px (657) at 1920x1080. Both of its buttons are
whole in the first screen at both sizes; its figures and its text are partly below it at 1366x768.

### What lies under the pointer afterwards

Pressed with the real pointer, on the page that was not scrolled. The answer is the same at both sizes, panel closed and open, with and without the notes.

| Pressed | What lies there afterwards |
|---|---|
| "일시 정지" | "다시 시작", the same button of the same card as before; it continues the watching and touches no verdict |
| "감시 중지" | the question of the dialog first; after the stop no control: the page between the note of the stopped watching and the next note |
| "중지" in the dialog | after the stop no control |
| the place of "일시 정지" after the stop | no control |

### The two states that were not measured

A trial inspection with a region and second checks that is stopped with six photos left, so both states at once. On `51d846fe4` the button moved, because the row
"처리하지 못한 사진은 …" with "새 검사 준비" came into the progress card above it. By the same rule, in the same commit, that row now stands below the start
card (808 px at 1366x768, 788 px at 1920x1080). The button stays at 690 to 730 px while the inspection runs and after it is stopped, at both sizes, and is whole in the first screen.
The row went below the start card for every stopped inspection of a folder, a trial or not.

### Cases

- 25 new ones in `run-page.spec.ts`: 16 for the watched folder (administrator and manager, both sizes, panel closed and open, no note and all notes), 8 for the
  stopped trial inspection, 1 for the last re-check decided by somebody else.
- With the page and the style sheet of `51d846fe4` 24 of the 25 fail as intended. The one that passes there is the last one: on the old order the card of the watching stood above the
  button, so nothing came up to it. It guards the new order.
- No existing assertion was changed. `review-steady.spec.ts` fixes the order counts, start card, list, folds; the new order keeps it, and it passes.
- The table of controls on five pages again, both sizes: no control that moved was taken, none in its place was refused. Moved 16, 25, 23, 6 and 12; in place 27, 27, 27, 20
  and 27, as before. The inspector and the viewer have a page of their own for a run, which this commit does not touch.

### Runs

| Where | What | Result |
|---|---|---|
| Development server, commit `73962d6a8` | run-page, review-steady, line, folder-choice | 122 passed, 0 failed |
| Development server, page and style sheet of `51d846fe4` | the 25 new cases | 24 failed as intended, 1 passed |
| Development server, before the commit | typecheck, and lint of the changed files | no error |
| Hosted, run 51662713269, commit `73962d6a8` | `mvg web` | passed |
| Hosted, run 51663655204, commit `73962d6a8` | `mvg browser` with run-page, review-steady, line, folder-choice, today, lifecycle, stage, operation, adopt, narrow, second-check | 223 passed, 0 failed, 0 skipped |
| Hosted, run 51669411609, commit `73962d6a8` | `mvg http` with line, watch-markers, operation-unprocessed, operation (a watched folder against the real backend) | 12 passed, 0 failed, 0 skipped |

Looked at, as administrator: watching, paused and stopped, no note and all notes, panel closed and open, and the trial inspection before and after its stop, all at 1366x768 and 1920x1080.
Nothing more had to be changed. The pictures stayed on the development server; reduced sheets were on this machine for the look and are deleted.

### Not covered

- When the first re-check of a watched folder appears, the start card comes in above the card of the watching and moves that card down. A pointer that aims at "감시 중지" at that
  moment can meet "확인 시작", which opens the review and records nothing.
- An error after a stop that failed adds a line to the progress card of a folder run, above the button. An interrupted watching was not measured.
- Not run: any backend test, `mvg team`, the whole browser suite.

The working copy on the development server was removed at the end; the pictures are still there. No process that I started is still running.
