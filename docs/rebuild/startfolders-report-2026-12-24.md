# Report: no folder is chosen for the person, first half (branch `fx-startfolders-1`, 2026-12-24)

Row S184 of the list of screen fixes. Base: the joined verdict branch at `d07536ddf`. This half changes pages only. No server file is changed.

| Commit | Content |
| --- | --- |
| `386ce3c92` | the pages, their tests, the new browser spec, and the specs no other branch changes |
| `0e78dec54` | 25 files that waiting branches also change: only lines that choose a folder (section 7) |

## 1. Before and now

Before, `useFolderChoice` selected the first folder of the list as soon as the list arrived. The server sorts the list by name, so the first name won.

| Page | Before | Now |
| --- | --- | --- |
| Start page of an inspection, 서버 폴더 | first name selected, 검사 시작 live | 선택하지 않음; the line "선택한 폴더가 없습니다. 목록에서 폴더를 선택하십시오."; 검사 시작 not live until a folder is chosen |
| Start of the live inspection | first name selected, 실시간 검사 시작 live | the same as above for the input folder. The folder for the copies was already empty (복사하지 않음) and stays so, without the line, because empty is a valid choice there |
| 판정별 폴더로 복사 of an inspection | first target by name selected, 복사 live | the target registered together with the input folder of this inspection; if there is none, 선택하지 않음, the line, and 복사 not live |

One registration on the server has one name, an input folder and, if wanted, a folder for copies. "The run's own target" therefore means: the target whose registration name equals the inspection's input folder (`InspectionRun.folder`). Similar names do not count. An inspection of uploaded photos has no input folder, so nothing is selected.

## 2. The points, the code and the tests

Browser cases are in `web/e2e/folder-choice.spec.ts`. Unit tests are in `web/src/screens/inspection/useFolderChoice.test.tsx` (U) and `web/src/components/FolderSelect.test.tsx` (F).

| Point | Code | Proof |
| --- | --- | --- |
| Start page: two folders, nothing selected, start not live; a choice makes it live and that folder is inspected | `useFolderChoice.ts:16-26`, `StartView.tsx:75` | "폴더 검사: 폴더 두 개 중 아무것도 고르지 않고 시작을 막으며, 고른 폴더를 검사한다" |
| Live inspection: the same | `useFolderChoice.ts:16-26` | "실시간 검사: 폴더 두 개 중 아무것도 고르지 않고 시작을 막는다" |
| Exactly one folder: nothing selected on both pages | the same | "등록한 폴더가 하나뿐이어도 두 시작 화면에서 고르지 않는다"; U "폴더가 여럿이어도 하나뿐이어도 이름으로 고르지 않는다" |
| Copy target: the run's own, also when it is not the first name | `useFolderChoice.ts:27-44`, `InspectionScreen.tsx:12` | "판정별 복사: 대상 두 개 중 이 검사의 입력 폴더에 등록한 것을 고르고, 첫 이름을 고르지 않는다"; U "검사 화면에서는 그 검사의 입력 폴더에 등록한 복사 폴더이거나 비어 있다" |
| Copy target: none when only other lines have one; line shown, copy not possible | `useFolderChoice.ts:16-26`, `FolderSelect.tsx:16-52` | "판정별 복사: 다른 라인의 대상만 있으면 고르지 않고 막으며, 다른 검사로 옮기면 고른 대상을 이어 쓰지 않는다"; F "고르지 않은 폴더는 그렇게 보이고, …" |
| A target chosen for one inspection is not carried to another inspection or project | `useFolderChoice.ts:33-42` | second half of the same browser case |
| A chosen folder whose registration is removed is not replaced, not even by the run's own | `useFolderChoice.ts:16-26` | U "사람이 고른 폴더를 따르고, 등록이 해제되면 검사의 폴더로도 바꾸지 않는다"; the existing steps in `web/e2e-http/apply.spec.ts` and `line.spec.ts` |
| Lists where empty is allowed get no line | `FolderSelect.tsx:16-21` | F "비워 두는 것도 선택인 목록에는 안내하지 않는다" |

The point about carrying a choice over was not in the task. The old hook kept the choice while the address changed from one inspection to another without the page being built anew, which would again have been a target of another line selected by itself.

To see that the browser cases measure the change, the five cases were run once with the four product files of the base: all five failed, for example with `Expected: "2라인 입고"`, `Received: "1라인 입고"` for the copy target.

The fake server of the browser specs has one copy target. The cases that need other registrations replace that one list in the served bundle, because the files of the fake server belong to waiting branches; a case fails with its own message if the list is not found.

## 3. RunView and WatchStartView, which were not changed

`RunView.tsx` still calls `useFolderChoice(outputs)` and `WatchStartView.tsx` still calls `useFolderChoice(inputs)` and `useFolderChoice(outputs, false)`.

- `InspectionScreen.tsx`, the parent of all three pages, now says which project and which inspection is open. The hook reads the input folder of that inspection from the data RunView has already loaded; it sends no request. On the two start pages no inspection is open, so there is nothing to select.
- The second argument used to mean "select the first". It now means "the run's own may be selected".
- Both files put a disabled empty entry into the list when nothing is chosen, with the words "… 다시 선택하십시오". "다시" is wrong for a first choice. `FolderSelect.tsx` now shows such an entry as 선택하지 않음, puts the one line under the list and connects it to the list for screen readers. The sentences `folderAgain` and `outputAgain` in `web/src/messages.ts` are no longer visible in these three lists for a missing choice; they can be removed when that file is free.
- When the target's name is long, 복사 used to move below the list at the moment of the choice. It now stays beside the list (`web/src/styles/folders.css`).

## 4. What the page knows before the start

`GET /projects/{project}/inspection-folders` sends `input` (names), `output` (names) and `outputNames`. It carries no path, no number of photos and no mark for the folder of the training photos. So nothing is shown beside the choice and nothing was invented; the training folder is still offered in the list like any other, in the order of the names. It is no longer selected by itself.

A suggestion of the person's earlier choice was allowed but not required. It is not built: the list of inspections does not say who started an inspection, so the page cannot tell "the same person".

## 5. What the second half needs from the server

On `GET /projects/{project}/inspection-folders`, a new list beside the three present fields, so that older readers keep working:

| Field | Type | Use |
| --- | --- | --- |
| `inputs[].name` | string | the same name as in `input` |
| `inputs[].path` | string or null | shown under the choice; null if this role may not see paths |
| `inputs[].photos` | integer or null | number of files with a supported ending now, sub-folders included; null if it was not counted, never 0 for "unknown" |
| `inputs[].photosMore` | boolean | true if counting stopped at a limit; the page then says "5,000장 이상" |
| `inputs[].countedAt` | time or null | when it was counted |
| `inputs[].unreadable` | boolean | the folder cannot be opened now |
| `inputs[].training` | boolean or null | photos of this project were imported from this folder; the page marks it and puts it last; null if unknown |
| `inputs[].output` | boolean | this registration also has a folder for copies |

Counting every folder for each reading of the list can be slow on a network drive. `photos`, `photosMore`, `countedAt` and `unreadable` may therefore come from a second address for one folder, asked only after the choice. For "how many files are there already" in the live inspection the same number is enough: the live inspection judges the files that are already there.

For the import of labels from a registered folder the server notes the folder's name on the receipt of the import (`label_exchange.py`, `execute`). I did not check whether these receipts are kept for good, so `training` may need a record of its own.

On the status of an inspection (`GET .../inspections/{run}`):

| Field | Type | Use |
| --- | --- | --- |
| `ownOutput` | string or null | the name of the target that belongs to the input folder this inspection really read. The page compares names today. If an administrator removes a registration and gives its name to another folder, the name matches although the folder is a different one. The server keeps the identity of the folder for new inspections (`folderIdentity`, `watchFolderIdentity`) and can tell. |
| `startedBy` | person or null | only if the suggestion of the earlier choice is wanted |

## 6. What ran

All on the code head `0e78dec54`. The commit with this report changes nothing else.

| Where | What | Result |
| --- | --- | --- |
| hosted, `mvg web`, run 51405727905 | typecheck, lint, unit tests, build | success, 2,057 unit tests passed in 208 files (8 of them new) |
| hosted, `mvg browser`, run 51395828746 | all of `web/e2e` | 501 passed, 53 skipped, 1 failed (below) |
| hosted, `mvg http`, run 51397136507 | `apply`, `line`, `operation`, `progress-time`, `review-state`, `status-reads`, `watch-markers`, `folders`, `calibration` of `web/e2e-http`, against a real server | 70 passed |
| hosted, `mvg team`, run 51404669220 | `rehearsal`, `roles`, `line-resume`, `allowed-folders` of `web/e2e-team` | 14 passed, 1 skipped: `rehearsal.spec.ts` "isolated CUDA team installation" |
| development server, `mvr` | `folder-choice.spec.ts` | 5 passed; with the product files of the base 5 failed, as intended |
| development server, `mvr` | the failed case below, three times on this head and three times on the base | 3 passed, 3 passed |

The one failed case is `web/e2e/training-state.spec.ts` "불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다" (line 158: 학습 시작 is not completely inside the page at 1366x768). It is about the training page, which this branch does not touch, and it fails on the hosted machine on other branches too (for example run 51237645990 of `fx-verdictout-1`).

An earlier version of the new spec failed once on the development server because the case expected other words in the heading of an inspection; the expectation was corrected, not the product.

The whole backend suite was not run and no backend test was: no server file is changed.

No process of mine is left running, and my working copy on the development server is removed.

I looked at the start page (nothing chosen and chosen), the start of the live inspection (nothing chosen) and the copy part of a finished inspection (no target, and the run's own target with a long name) at 1366x768 and 1920x1080, with the fake server and one long folder name. In each the empty state reads 선택하지 않음 with the line directly under the list, the button is pale, and nothing is cut off. At 1366x768 검사 시작 lies partly below the edge of the page, as it did before. In the live inspection the button is four cards below the folder list, so a person at the button does not see why it is not live; a word beside the button needs `WatchStartView.tsx` and belongs to the second half.

## 7. Specs that had to choose a folder

Every spec that opened 서버 폴더 and pressed 검사 시작 relied on the old selection. Specs no other branch changes are in the first commit. These 25 files are in the second commit, with the coordinator's permission, and contain only lines that choose a folder:

`web/e2e-http/apply.spec.ts`, `web/e2e-http/line.spec.ts`, `web/e2e-http/operation.spec.ts`, `web/e2e-http/review-state.spec.ts`, `web/e2e-team/rehearsal.spec.ts`, `web/e2e/adopt.spec.ts`, `web/e2e/apply.spec.ts`, `web/e2e/contracts3.spec.ts`, `web/e2e/copy-result.spec.ts`, `web/e2e/crosscheck-explain-2026-12-20.spec.ts`, `web/e2e/crosscheck-review-guard.spec.ts`, `web/e2e/evidence.spec.ts`, `web/e2e/explanation.spec.ts`, `web/e2e/help-report.spec.ts`, `web/e2e/line.spec.ts`, `web/e2e/manual-capture.spec.ts`, `web/e2e/project-access.spec.ts`, `web/e2e/reading.spec.ts`, `web/e2e/review-dwell.spec.ts`, `web/e2e/review-state.spec.ts`, `web/e2e/review-steady.spec.ts`, `web/e2e/second-check.spec.ts`, `web/e2e/smoke.spec.ts`, `web/e2e/today.spec.ts`, `web/scripts/capture-screens.ts`.

Three expectations were changed on purpose. `web/e2e-http/apply.spec.ts`, `web/e2e/apply.spec.ts` and `web/e2e-team/rehearsal.spec.ts` asserted that the first folder is already selected (`toHaveValue(...)`); they now choose it. No other assertion was changed or removed. The line in `rehearsal.spec.ts` has not been executed: that spec needs the dedicated GPU installation and restarts its service, so every lane I may use skips it.

## 8. At the merge

- One conflict is known: `web/e2e/copy-result.spec.ts` with `au-copy-1`. Both sides stay: the two lines that choose the input folder and the copy target, and the wording of `au-copy-1`. A trial merge with every other waiting branch showed no conflict that the base did not already have.
- Two specs of waiting branches need the same line after they press 서버 폴더: `web/e2e-http/first-day.spec.ts` line 124 (`ft-resultcounts-1`) and `web/e2e/review-claude-guard.spec.ts` line 9 (`rc-guard-1`).
- Further specs that came in meanwhile are found by running the browser lanes on the merged head, not from this list.

## 9. Open

- `web/e2e-team/rehearsal.spec.ts` has to run once on the dedicated installation (section 7).
- The second half (section 5): path, number of photos, the mark and the place of the training folder, and the number of files already there in the live inspection. Until then S184 is not closed completely.
- The manual is not changed, because every page concerned belongs to waiting branches. Needed: in `docs/manual/inspector.md`, step 2 of the part on copying: "이 검사의 입력 폴더에 등록한 복사 폴더가 있으면 그 폴더가 선택되어 있습니다. 없으면 선택하지 않은 상태이며, 폴더를 선택해야 `복사`를 누를 수 있습니다." In the parts on starting a folder inspection and a live inspection: "입력 폴더는 자동으로 선택되지 않습니다. 폴더를 선택해야 시작 단추를 누를 수 있습니다."
- Pictures of the manual that show a selected folder on the start pages or in the copy part have to be taken again with the next round of captures.
