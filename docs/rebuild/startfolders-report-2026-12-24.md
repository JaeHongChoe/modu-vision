# Report: no folder is chosen for the person (branch `fx-startfolders-1`, 2026-12-24)

Row S184 of the list of screen fixes. Base: the joined verdict branch at `d07536ddf`. Sections 1 to 7 are the first half (pages only, accepted at `0e78dec54`). Sections 10 to 15 are the second half: what the server tells about a folder, and what the pages show of it. Sections 8 and 9 hold for both.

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

- One conflict is known: `web/e2e/copy-result.spec.ts` with `au-copy-1`. Both sides stay: the two lines that choose the input folder and the copy target, and the wording of `au-copy-1`. A trial merge (`git merge-tree`) of the head of the second half with every other waiting branch showed no conflict that the base did not already have.
- Two specs of waiting branches need the same line after they press 서버 폴더: `web/e2e-http/first-day.spec.ts` line 124 (`ft-resultcounts-1`) and `web/e2e/review-claude-guard.spec.ts` line 9 (`rc-guard-1`).
- Further specs that came in meanwhile are found by running the browser lanes on the merged head, not from this list.
- The generated files (`web/src/api/generated.ts`, `src/renderer/services/generated/apiTypes.ts`) come from the two generators and are generated again after the merge. `docs/rebuild/assistant-coverage.md` is not changed here: it was already behind at the base (its generator adds thirteen rows of other work besides the one of this branch), so it is generated once at the end.
- Hunks of the second half in files that waiting branches change too:

| File | Lines on this branch | What |
| --- | --- | --- |
| `backend/api/v2/inspection.py` | 51 | import of `folder_facts` |
| | 66, 73, 77-81 | the list endpoint also answers `inputs`; the new address for the number of photos |
| | 1374, 1852, 1864 | one decorator line each on `watch_control`, `inspection_status`, `cancel_inspection`: the answer gets `ownOutput` |
| `backend/api/v2/inspection_contract.py` | 7, 198, 229 | import; `ownOutput` on `InspectionStatus` after `folder`; `inputs` on `InspectionFolders` between `input` and `output` |
| `backend/api/v2/inspection_folders.py` | 8, 50, 348, 355, 485 | logger; two small tables after `migration`; `record_import` before `label_input` |
| `backend/api/v2/label_exchange.py` | 1027 | one line in `execute`, after the import and before the claim on the folder ends. See the point on `fx-labelio-1` below |
| `backend/api/v2/access.py` | 637 | `inspection_folder_photos: read` |
| `backend/assistant/route_policy.py` | 38 | the new address is for the page, not for the assistant |
| `web/src/api/inspection.ts` | 5, 102, 162 | types `ownOutput`, `inputs` |
| `web/src/api/http/index.ts` | 1676, 1684 | `inputs` of every page of the list is passed on |
| `web/src/api/http/siteHttp.ts` | 24, 194 | import and one entry |
| `web/src/api/fake/index.ts` | 102, 2561, 2599 | import; `inputs` in the list; `ownOutput` in the status. The third place was not in my request to the coordinator; without it no browser case could offer a copy folder |
| `web/src/screens/inspection/StartView.tsx` | 40, 77, 97, 245, 257, 263 | the block under the choice, the order of the list, one condition of the start button |
| `web/src/screens/inspection/WatchStartView.tsx` | 27, 73, 197, 206, 212, 396 | the same |
| `backend/tests/test_inspection_runs.py` | 58 | one line in an expected value, see "Changed expectations" in section 14 |

- `fx-labelio-1` and `backend/api/v2/label_exchange.py`: both branches change the end of an import from a server folder. Git reports no conflict. The line of this branch also runs when no photo was added; `record_import` then looks at the number of added photos in the answer (`job.import.added`) and records nothing when it is 0. It does not read the policy for photos that are already there, so it stays right when `fx-labelio-1` makes `attach` the default and lets it add new photos.
- `backend/tests/test_inspection_runs.py` is changed by `rc-perf-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-explain-1`, `fx-evalinput-1` and `fx-evalsplit-1`. `git merge-tree` of `2e251a462` with each of the six shows no conflict in this file, and each merged file contains the line once.

- `docs/rebuild/api-v2.md` belongs to many waiting branches and is not changed. Needed in the table at `GET /inspection-folders` and in the last point of the part on registered folders: "`inputs[]`는 입력 폴더마다 `{name,path,unreadable,training,output}`이다. `path`는 관리자에게만 보내고 다른 역할에는 null이다. `training`은 이 프로젝트의 사진을 그 폴더에서 가져왔는지이며, 알 수 없으면 null이다. `GET /inspection-folders/photos?folder=<이름>`은 `{photos,photosMore,countedAt,unreadable}`을 반환한다. 사진 5,000장 또는 2초에서 세기를 멈추며, 이때 `photosMore`가 true다. 세지 못한 수는 null이다. 검사 상태의 `ownOutput`은 그 검사가 실제로 읽은 입력 폴더에 딸린 복사 폴더의 등록 이름이며, 알 수 없으면 null이다."

## 9. Open

- `web/e2e-team/rehearsal.spec.ts` has to run once on the dedicated installation (section 7).
- The manual is not changed, because every page concerned belongs to waiting branches. Needed: in `docs/manual/inspector.md`, step 2 of the part on copying: "이 검사의 입력 폴더에 등록한 복사 폴더가 있으면 그 폴더가 선택되어 있습니다. 없으면 선택하지 않은 상태이며, 폴더를 선택해야 `복사`를 누를 수 있습니다." In the parts on starting a folder inspection and a live inspection: "입력 폴더는 자동으로 선택되지 않습니다. 폴더를 선택해야 시작 단추를 누를 수 있습니다."
- Pictures of the manual that show a selected folder on the start pages or in the copy part have to be taken again with the next round of captures. The start pages now also show the path and the number of photos.

# Second half: what the page says about a folder before the start

| Commit | Content |
| --- | --- |
| `ccd82caae` | the server part and its tests |
| `c44b283d8` | the pages, their unit tests and browser specs |
| `547c46a40` | the same behaviour with fewer changed places, so that no new conflict arises |
| `74b1d9a0b` | an import is recorded when it added photos, whatever the policy for photos that are already there |
| `2e251a462` | two older tests expect the additional field `inputs[]` |

## 10. What the server answers

The new module is `backend/api/v2/folder_facts.py`.

| Field | Answer |
| --- | --- |
| `inputs[].path` | The rule the product already has: server paths are for administrators only (`server_setup._is_admin`, used for the pretrained files and like the administrator's list of folders). Every other role, the manager of a project included, gets null. An installation without accounts counts as administrator, as everywhere. |
| `inputs[].unreadable` | The folder is opened, by the same safe steps as for an inspection. |
| `inputs[].training` | See section 11. |
| `inputs[].output` | This registration also has a folder for copies. |
| `photos`, `photosMore`, `countedAt`, `unreadable` of one folder | `GET /projects/{project}/inspection-folders/photos?folder=<name>`. The rules are those of the folder inspection: sub-folders included, links skipped, the same endings. It stops when a photo beyond 5,000 is found (exactly 5,000 is an exact number) or after 2 seconds. If nothing was reached in the 2 seconds, `photos` is null. A sub-folder that cannot be opened makes the folder `unreadable`, because a folder inspection would accept no photo then. |
| `ownOutput` of an inspection | See section 12. |

A network drive that is gone can keep a program waiting for minutes. Before this branch the list of folders did not touch the drives; now it does. So each folder is asked on a thread of its own, the answer is waited for at most 2 seconds for the whole list, the registry is not locked meanwhile, and a question that is still open is joined and not asked again. A folder that has not answered by then is `unreadable`. The cost: while a drive hangs, every page that reads this list waits up to 2 seconds for it.

The assistant gets none of this: its filter passes only fields it knows, which a test checks for the path, and the new address is not one of its tools.

## 11. The folder of the training photos

Receipts of imports are not kept: the slot of an import is removed when it succeeds. So the folder is recorded at the import from now on, by the identity of the folder (device and number of the directory), in the registry file of the folders, which is part of the backup.

| Answer | When |
| --- | --- |
| true | photos of this project were imported from this folder, also after the registration was renamed, or removed and registered again |
| false | no such import, and the project is younger than the records, or the installation has never had a registry before |
| null | the project is older than the records; or another folder is at the path than at the registration; or the folder was never opened |

Ways by which photos of a project come from a registered folder:

- **The import from a server folder** (`POST /label-imports/folder`), with labels and without. It is the only import that reads a registered folder; the plain import of photos takes uploads only. Covered. What decides is that the import added photos, not the policy it was sent with. A preview, and an import that only brings labels for photos the project already has, add none and are not recorded.
- **A photo of an inspection sent to the label candidates** (`field_learning.send_candidate`). It was read from a line's input folder by an inspection and is copied from there into the training photos. Not covered, on purpose: it would mark the folder of the daily work as the folder of the training photos and put it last. If it is wanted, it needs one line there with the identity from the job ledger.

One gap: if the process ends between the last step of an import and the record, or the record cannot be written, the import stays valid and the folder is not marked. The second case is written to the server's log.

## 12. The copy folder of an inspection

The identity of the folder an inspection really read is in the job ledger, for folder inspections and for live inspections. The run file of a folder inspection drops it after the intake. `ownOutput` is the registration with a copy folder whose saved identity is the same. No folder is opened for it and the registry is not locked.

- A renamed registration is found. A removed one whose name went to another folder is not: the name matches, the folder does not, the answer is null.
- If several registrations fit, the one with the name of the inspection's folder is taken; otherwise null.
- Null as well for inspections without a saved identity, and for registrations made before identities were kept, until their first import of labels saves one.
- The answers to 중지, 일시 정지 and 다시 시작 carry it too, because the page keeps the last answer it got.

The page uses only this (`useFolderChoice.ts`) and compares no names any more.

## 13. What the pages show

New: `web/src/screens/inspection/InputFolder.tsx`, the texts in `web/src/messages.folders.ts`.

- Under the choice: "서버 경로 …" for administrators, then "이 폴더에 사진 12장이 있습니다.", "… 사진 5,000장 이상이 있습니다." or, not counted, "이 폴더의 사진 수를 확인하지 못했습니다." with the button 폴더 다시 확인.
- Live inspection: "이 폴더에 이미 사진 12장이 있습니다. 시작하면 이 사진들도 검사합니다." With the arrival mode 완료 표시 the second sentence is "시작하면 이 가운데 완료 표시가 있는 사진도 검사합니다.", because photos without the mark are not inspected then. This wording is mine.
- A folder that cannot be opened: "이 폴더를 열 수 없어 검사를 시작할 수 없습니다. …"; the start button stays off.
- While the number is being asked (at most about 2.5 seconds) the page says so and the start button is off, so that nobody starts before the sentence about the photos is there. If the question itself fails, for example on an older server, the start is not blocked; the server checks the folder again at the start.
- The number of the folder before never stays: each folder has its own question and no answer is kept.
- A folder with `training` true is "이름 (학습 사진을 가져온 폴더)" and last. It can be chosen.

What I did not decide: with more than 5,000 photos a folder inspection is refused by the server after the start. The page shows "5,000장 이상" and, below it, the existing sentence about 5,000 photos at once, but the start button stays on.

## 14. Tests and what ran

The new cases are in `backend/tests/test_start_folders_2026_12_24.py` (21 cases), `web/e2e/folder-choice.spec.ts` (8), `web/e2e-http/start-folders.spec.ts` (1, real server), `useFolderChoice.test.tsx`, `foldersHttp.test.ts` and `InputFolder.test.tsx`. They cover every point the task names: the limit of files and the limit of time, an unreadable folder, a role that may not see paths, `training` true, false and null, `ownOutput` after the name went to another folder, and the page at 1366x768 in both kinds of inspection. Names with spaces and Korean letters are used throughout.

### Changed expectations

Two older tests compared the whole list of folders and failed because the list now has the field `inputs[]`, which was decided for S184. The expected values got that entry with all its fields; the comparison stays exact, and nothing else in the tests changed.

- `backend/tests/test_inspection_runs.py::test_sorting_folder_recovery_and_copy[False]` and `[True]`
- `backend/tests/test_api_v2_home_operations.py::test_folder_registration_permissions_and_paths`

### What ran

| Where | What | Result |
| --- | --- | --- |
| development server, `547c46a40` | the 115 backend test files that name a changed module | 4,158 passed, 21 skipped, 39 expected failures, 3 failed: the three above, before their expectation was changed |
| development server, `2e251a462` | the new backend file and the two files with changed expectations | 61 passed |
| development server, `2e251a462` | the 12 backend files that name the import of labels or `record_import` | 316 passed, 1 skipped, 1 expected failure |
| hosted run 51430507654, `74b1d9a0b` | `mvg pytest`, 66 files that name a changed module | 2,969 passed, 38 skipped, 38 expected failures, 3 failed: the two cases of `test_sorting_folder_recovery_and_copy` before their expectation was changed, and (c) |
| hosted run 51440879983, `2e251a462` | `mvg pytest`: the new file, the two with changed expectations, and the file of (c) | 96 passed, 1 expected failure, 1 failed (c) |
| hosted run 51416726104, `547c46a40` | `mvg web` (types, lint, unit tests, build) | passed, 2,064 unit tests |
| hosted run 51417458968, `547c46a40` | `mvg browser`, all specs | 504 passed, 53 skipped, 1 failed (a) |
| hosted run 51419551680, `547c46a40` | `mvg http`, 13 specs about folders, inspections and imports | 74 passed, 1 failed (b) |
| hosted run 51425930797, `547c46a40` | `mvg team`: roles, line-resume, allowed-folders | 14 passed |
| development server, `2e251a462` | `watch-markers.spec.ts`, three times, because of (b) | 5 passed each time |

The two commits after `547c46a40` change one condition in `inspection_folders.py` and tests, nothing of the web part.

- (a) `web/e2e/training-state.spec.ts` "불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다" (line 158). The same failure as in section 6, on a page this branch does not touch. On the development server the whole file passed three times (15 of 15) on `2e251a462`.
- (b) `web/e2e-http/watch-markers.spec.ts` "결과를 여는 중 지정이 바뀌면 다른 모델의 수치와 단일 사진 판정을 섞지 않는다" (line 72: a message was not there within 5 seconds). It passed three times of three on the development server. I take it for the slowness of the hosted machine, but did not prove that.
- (c) `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`: `deploy/install` ends with 1 on the hosted machine. It fails there at the base too (hosted whole set of `b7b1ccc33`, an ancestor of this branch), this branch changes nothing under `deploy/`, and the file passed on the development server.

The whole backend suite was not run. No process of mine is left running, and my working copy on the development server is removed.

## 15. What I looked at

On the development server with a real server and a trained model: both start pages at 1366x768 and 1920x1080 with nothing chosen, a folder with 12 photos, one with 5,100 files of one byte, one whose permissions were taken away after the registration, and the folder of the training photos; then the copy part of the finished inspection.

- Every folder showed its path and the texts above; the start button was off only for the closed folder and with no choice.
- The live inspection started on the folder with 12 photos and judged those 12. A folder inspection of the same folder offered its own copy folder.
- At 1366x768 the block under the choice is visible without scrolling on both pages. On the page of the folder inspection a long path takes a second line; then 검사 시작 is partly below the edge of the window, and for the closed folder it is below it.
