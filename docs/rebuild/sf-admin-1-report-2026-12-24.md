# Report: screens of the managing person (branch `sf-admin-1`, 2026-12-24)

Seven groups of rows of the screen-fix list, one commit each. The base is `acbebd38e`. No backend file and no existing message file was changed. New sentences are in `web/src/messages.sfAdmin.ts`.

| Row | Outcome | Commit |
| --- | --- | --- |
| S10 order of the operating page | closed | `c8855bedc` |
| S223 operating and trial inspections as two numbers | closed | `9f9d4eec2` |
| S48/13-24 and S70 one row of conditions, search by verdict | closed, except the name of the tab | `d41122413` |
| S186 "download started" | closed for the decision records; two other places wait | `0c6c90230` |
| S188 result and undo beside the role | closed | `2ad2da673` |
| S48/13-20 each line of the summary opens its card | closed, with three limits named below | `3e5dba528` |
| S48/13-22 folded example, fields as high as their text | closed | `87c740148` |

`AGENTS.md`, which the task names, exists neither in the tree nor in the history. I followed `CONTRIBUTING.md` and `DESIGN.md`.

## Changed assertions in existing specs

The first four files are the places the coordinator allowed. No waiting branch changes the fifth file, so it was free. Each assertion still checks the same fact. None of them concerns a verdict, a pass rule or a count of misses.

| File and line | Old | New | Row |
| --- | --- | --- | --- |
| `web/e2e/operation.spec.ts:62` | `today.getByText('검사', { exact: true })` is visible | `today.getByText('운영 검사', { exact: true })` is visible | S223 |
| `web/e2e-http/trends.spec.ts:680` | the list of today's numbers has no number of trial inspections | the same list with `'10장 이상'` as its second entry | S223 |
| `web/e2e-http/trends.spec.ts:694` | `today` contains `비운영 검사 10장` | the second tile reads `10장 이상비운영 검사` | S223 |
| `web/e2e-http/operation.spec.ts:635` | `decisions.csv 파일을 내려받았습니다.` | `내려받기를 시작했습니다. decisions.csv (1건)` | S186 |
| `web/e2e-http/backup-status.spec.ts:701` | link to `/admin/line-keys` | link to `/admin/line-keys#webhook-title` | S48/13-20 |
| `web/e2e-http/line-example.spec.ts:38-40` | the card is the parent of the example | the card is the `.card` that has the example, and the test opens the fold first | S48/13-22 |
| `web/e2e-http/line-example.spec.ts:291-292` | the same | the same | S48/13-22 |

In `trends.spec.ts` the number now says "10장 이상" (at least 10) because that page read only the first 10,000 records, like every other number in the same row. Before, the sentence below said the same with other words.

## S10: the missing operating model comes first

**Before.** On the operating page the operational notices (failed deliveries, expiring keys and so on) stood above the notice that no operating model is designated. With a few failed deliveries that notice was below the first view.

**After.** The notice of the missing model stands directly below the heading, and the other notices follow. Only the order changed. The button "결과 확인으로" was already there.

**Lines.** `web/src/screens/operation/OperationOverview.tsx:227` and `:310`.

**One thing to know.** A project that has no model at all shows a different card ("no model yet"). There the notices still stand above it, as before, because the row speaks of the missing operating model.

**Tests.** `web/src/screens/operation/OperationOverview.test.tsx`, first case. `web/e2e-http/sf-admin.spec.ts`, first case: six failed deliveries at 1366x768, and the notice and its button are completely in view.

**Seen** at 1366x768 and at 1920x1080 with six failed deliveries: the notice is the first box below the heading at both sizes.

## S223: operating and trial inspections are two numbers

**Before.** The first number of "오늘 검사" was labelled "검사" and left out trial inspections. Thirty photos inspected before a model was designated gave "0장", with a sentence below that mentioned them.

**After.** The number is labelled "운영 검사", and beside it stands a number of its own, "비운영 검사". It appears only on a day with trial inspections. The sentence below begins with "비운영 검사는 합격, 불합격 등 다른 수에 넣지 않습니다."

**The two pages mean the same set.** Both read the same mark, `trial`, of the same records. The count of today adds a record with this mark to `counts.trial` and skips it for every other number (`backend/api/v2/decision_records.py:819`). The trends page leaves out the records with this mark (`_apply` in `backend/api/v2/operation_trends.py`, first line of the function). The trends page shows no number of its own for them. The browser case checks both sides: 30 trial inspections on the operating page, and a total of 0 from the trends of the same project.

**Lines.** `web/src/screens/operation/OperationOverview.tsx:1770-1786` and `:1811`, `web/src/styles/site.css:1181`.

**Tests.** `OperationOverview.test.tsx`, second case. `web/e2e-http/sf-admin.spec.ts`, first case, second half: the six numbers after 30 real trial inspections, and the two tiles on one line.

**Seen** at both sizes: six tiles in one row, at 1366x768 and at 1920x1080.

## S48/13-24 and S70: one row of conditions, search by verdict

**Before.** Period and search were two cards, one below the other, and the table started below the first view. The verdict could not be chosen. It was only taken over from the address when a person came from the trends page.

**After.** One card holds the period, the search word, its field and the verdict (전체, 합격, 불합격, 재검) in one row above the table. At 1366x768 the row stays one line, too. With the assistant panel open beside it, the period and the search become two lines, each complete. At 700 px single controls go to the next line, never a label without its field. On the project's page the first row of the table is in view at 1366x768. The conditions apply when the person presses 조회, 검색 or Enter. They are then in the search query, in the address and in the exported file alike. The address can be copied, and it opens the same table again. After the search the keyboard focus stays on the control that was used.

**Lines.** `web/src/screens/admin/DecisionsPanel.tsx:79-300` and `:665-770`, new `web/src/screens/admin/recordsAddress.ts`, `web/src/styles/site.css:329` and `:1172`.

**Things to know.**
- Both buttons, 조회 and 검색, are still there and do the same. Specs that I may not change press each of them. One button would be enough.
- While a condition is chosen but not applied, the export buttons are off, as they already were for the search word.
- "건너뜀" is offered only to a person who comes from a page that asks for it.

**Tests.** `web/src/screens/admin/recordsAddress.test.ts`. `web/e2e/sf-admin.spec.ts`, first three cases: one line at 1920, first table row in view at 1366x768, whole controls at 700, address and focus, and a walk with Tab at 1366x768 on which no focused control is covered. `web/e2e-http/sf-admin.spec.ts`, second case: a real server, the exported CSV file is opened and its verdict column holds only the chosen verdict, with as many lines as the table.

**Seen** at both sizes, on the project's page and on the page of the administrator, without a condition and with a verdict.

**The name of the tab was not changed.** The page is called 결정 기록, its tab 기록. The tab reads `A.tabs[t]` in `web/src/screens/operation/OperationScreen.tsx:130`, which comes from `web/src/messages.operation.ts:299`. Both files are held by waiting branches (`OperationScreen.tsx` by `ft-linetime-1`, `ft-evalsheet-1` and `ft-resultcounts-1`). What it still needs:
- one new text in a message file, and line 130 with its import in `OperationScreen.tsx`;
- the lines of the specs that name the tab: `web/e2e/operation.spec.ts` 43, 93, 154, 195; `web/e2e-http/operation.spec.ts` 450, 614; `web/e2e-team/second-check.spec.ts` 775.

## S186: the download has started, not finished

**Before.** "decisions.csv 파일을 내려받았습니다." The page cannot know that: the browser may still ask where to save the file, or refuse it.

**After.** The short message reads "내려받기를 시작했습니다. decisions.csv (61건)". The line below the buttons says the same and stays.

**Lines.** `web/src/screens/admin/DecisionsPanel.tsx:207` and `:435`.

**Tests.** `web/src/messages.sfAdmin.test.ts`. `web/e2e/sf-admin.spec.ts`, second case, and `web/e2e-http/sf-admin.spec.ts`, second case. The changed line of `web/e2e-http/operation.spec.ts` checks the short message.

**Seen** at both sizes after a real export.

**Two other places still say that the file was downloaded.** Waiting branches hold them, so I did not change them:
- `web/src/screens/result/ReportButton.tsx:173` (`M.downloaded`), held by `ft-evalsheet-1` and `ft-resultcounts-1`;
- `web/src/screens/data/SegmentationEditor.tsx:400` (`M.exportDone`), held by nine branches, among them `fx-labeledit-1` and `fx-secondlabel-1`.

The old texts stay in their message files.

## S188: the result of a role change beside the role

**Before.** The result of a change stood below the whole table, away from the row. The control was switched off during the save, so the keyboard focus was lost. The former role could only be found by memory.

**After.** The result stands below the control in the same row, with "되돌리기" beside it. The focus stays on the control, and a screen reader announces the result politely. The undo saves the former role by the same route as every other change. If that fails, the row says "역할을 되돌리지 못했습니다." with the reason, and the saved role stays. There is no separate save button.

A person who takes away their own right to manage sees the plain result above the closed page, without an undo, because they no longer have the right to change it back.

**Lines.** `web/src/screens/access/ProjectSettings.tsx:1110-1390` and `:117`, new `web/src/screens/access/roleChange.ts`.

**Tests.** `web/src/screens/access/roleChange.test.ts`. `web/e2e/sf-admin.spec.ts`, fourth case: result in the row, focus, undo, undo to the default role. `web/e2e-team/sf-admin.spec.ts`: a real team server, an undo that the server refuses, an undo that works, and a manager who takes away their own role.

**Seen** at both sizes: the row with result and undo, and the page of the manager who gave up the role.

## S48/13-20: each line of the summary opens the card where it is done

**Before.** The lines of the tile 알림 were plain text. The tile had one button, which always opened the top of 라인 연동.

**After.**
- Lines about the backup open the backup card, and the line about the disk opens the storage page, whose first card is the disk.
- Failed, held and retried deliveries and suspended rejects open the notices on the operating page of the project. Stopped inputs open its status card. Mail settings and held webhooks open their cards on 라인 연동, with the project chosen.
- When several projects are concerned, the line does not guess. It opens the list of these projects in the same tile and puts the focus there.
- After a restore the button opens the webhook card, where the test delivery is.
- The GPU tile opens the settings card when the choice of GPUs is what is missing.

**Lines.** `web/src/screens/admin/AdminSummary.tsx:183`, `:210` and `:381-402`, new `web/src/screens/admin/summaryLinks.ts`, `web/src/screens/admin/GpuPanel.tsx:228` (no waiting branch changes this file), and the two targets on the operating page, `OperationOverview.tsx:173` and `:1355`.

**Three limits.**
- The server counts the alerts by kind and names the projects only together, not per kind. That is why several projects lead to the list and not to one page. A better answer needs a field per kind in `backend/api/v2/operations_status.py`, which this task was told not to change.
- In the tiles of storage, users and pretrained files the button opens the page and not a card. The targets would have to be set in `web/src/screens/admin/StoragePanel.tsx`, `web/src/screens/TeamSession.tsx` and `web/src/screens/admin/PretrainedPanel.tsx`, which waiting branches hold. Those tiles have one destination each, so their lines were not turned into a second link to the same page.
- The lines about output folders that wait for an administrator are not on this base. They come with `ft-upgradecmp-1` as plain texts in the details of the storage tile, with the button to `/admin/storage#copy-reports-title`. `details` still takes plain texts, so that branch needs no change for this one.

**Tests.** `web/src/screens/admin/summaryLinks.test.ts`. `web/e2e-http/sf-admin.spec.ts`, third case: four lines are pressed one after another, the address is right, the card has the focus and nothing covers it. Then two projects, and the list opens.

**Seen** at both sizes: the summary with six lines, the notices on the operating page after a press, and the settings card of the GPU page.

## S48/13-22: folded example, fields as high as their text

**Before.** The example program with its rules took about one and a half screens in the middle of 라인 연동. The field for the key name stopped growing at eight lines, and the field for the mail addresses had a fixed height, so longer text scrolled inside the field.

**After.** The example and its rules are behind "예제 프로그램과 호출 규칙 보기", closed at first. The line that says which model the example uses, or that there is none, stays outside. Both fields are as high as what is written in them.

**Lines.** `web/src/screens/admin/LineKeysPanel.tsx:812`, `web/src/styles/site.css:272`.

**Tests.** `web/src/screens/admin/LineKeysPanel.test.tsx`. `web/e2e-http/sf-admin.spec.ts`, fourth case: the fold is closed, opens, and neither field scrolls inside.

**Seen** at both sizes: closed, open, a long key name, and the mail card.

## Sentences the manual still needs

I changed no manual page. These sentences are proposals for the person who joins the branches:
- 운영 현황: "오늘 검사는 운영 검사와 비운영 검사를 따로 셉니다. 비운영 검사는 운영 모델로 지정하기 전에 한 검사이며 합격, 불합격 등 다른 수에 넣지 않습니다."
- 결정 기록: "기간, 검색어, 판정을 고른 뒤 조회하십시오. 내려받는 파일에도 같은 조건을 적용합니다. 주소를 복사하면 같은 조건으로 다시 열 수 있습니다."
- 사람과 역할: "역할을 바꾸면 결과가 그 사람의 줄에 보입니다. 잘못 바꿨으면 되돌리기를 누르십시오. 자신의 담당자 역할을 내려놓은 뒤에는 되돌릴 수 없습니다."
- 라인 연동: "예제 프로그램은 ‘예제 프로그램과 호출 규칙 보기’를 펼치면 나옵니다."

## What was run

The code of this branch is final at `87c740148`. The commit after it adds only this report.

**Hosted lane, on `87c740148`, one run at a time**

| Run | What | Result |
| --- | --- | --- |
| 51602928154 | `mvg web`: types, lint, unit tests, build | success, 2,250 unit tests in 225 files |
| 51603648968 | `mvg browser`: all of `web/e2e` | 556 passed, 1 failed, 53 skipped |
| 51605799020 | `mvg team`: all of `web/e2e-team` | 99 passed, 0 failed, 3 skipped |
| 51608173892 | `mvg http`: the 64 specs of `web/e2e-http` that open a changed page | 377 passed, 0 failed, 2 skipped |

The one failure is `training-state.spec.ts :: 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`, line 182: the start button of the training page is not completely in view at 1366x768. This branch does not change that page. The stage report and the small-rows report of 2026-12-24 and the verdict-outputs report of 2026-12-23 name the same failure on other commits. I did not run it on this base myself.

The specs of `web/e2e-team` that open a changed page are accounts, admin-setup, allowed-folders, first-guide, help, label-quality, line-resume, line-review, manual-capture, photo-work, rehearsal, review-claude-guard, roles, second-check, sf-admin, signin, sso, team-start and waiting-pass. The run held the whole folder of 21 files.

The 64 specs of `web/e2e-http` are: acceleration, admin-recovery, admin-setup, alert-mail, allowed-folders, apply, backup-status, calibration, contracts, criterion-change, criterion-restriction, crosscheck-drift, data-readiness, designate-field-comparison, editor-history, enhancement, evaluation-charts, evaluation-figures, explanation, field, folders, input-upgrade, journey, label-quality, lifecycle, line-confirm-click, line-example, line-keys, line-review, line, missed-counts, model-description, model-selection, operation-reentry, operation-review-order, operation-samples, operation-unprocessed, operation, operations-retry, oriented, patch, progress-time, queue-recovery, region, reject-stop, report-cover, review-pace, review-state, routing, setting-criteria, sf-admin, status-reads, storage-admin, storage-refusal, synthetic, today-single, training-curves, training-navigation, training-retry, training, trends, viewer, watch-markers, work-layout.

**Development server**

- The security tests that the hosted lane leaves out (`backend/tests/test_review_security_third*`, four files) on `87c740148`: 12 passed, 2 expected failures.
- Just before the commits, on the same content of the files: types and lint without a message, 132 unit tests of the changed folders, 69 cases of `web/e2e` and 14 of `web/e2e-http` (each with one throwaway case that only took the pictures), and 1 of `web/e2e-team`. All passed.
- Counter-check: the new tests with the old `web/src`. All nine new browser cases fail (four in `web/e2e`, four in `web/e2e-http`, one in `web/e2e-team`), and both unit cases of the operating page fail. The first real-server case covers S10 and S223 together and stops at S10 there. S223 alone is held by its unit case. The other new unit tests import modules that do not exist without the change.

**Pictures.** Every changed page was looked at in both sizes, 1366x768 and 1920x1080, as said in each row. The pictures were taken from the committed content and are not in the repository.

**Not run.** The whole backend suite was not run, because no backend file changed. The 20 other specs of `web/e2e-http`, the assistant specs and the line programs were not run.

**Processes.** One early run of `web/e2e-http` on the development server had matched the whole folder, because the filter was the name of the worktree. I stopped that one process of mine by its number after 37 passed cases. Its result is not used here. One waiting command was stopped before it had started. No process of this work is left running, and no server was left open.
