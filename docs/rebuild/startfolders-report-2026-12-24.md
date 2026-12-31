# Report: no folder is chosen for the person (branch `fx-startfolders-1`, 2026-12-24)

## Merge of the trunk's side head (R177)

Merge commit `eee69d0bd`: `b98134cec` (this branch) and `acbebd38e` (side head), nothing else. Repairs after it: `4a77d7b27` (one watch per folder) and `42b407a0c` (the facts of a folder). Line numbers below are of `42b407a0c`.

### The three regions of `backend/api/v2/inspection.py`

| Region | From the side head | From this branch |
| --- | --- | --- |
| `start` | the whole form, `copy_identity` | `folder_id`. Both are given by keyword only now (`*` in the signature), so a call by position is an error instead of a wrong value |
| `stage_run` | the same | the same |
| `start_watch` | everything: `use`, both names reserved before a folder is opened, `_watch_input`, `overlap`, `confirmed`, `copy_identity` | the id of the registration |

**The id.** `registry.registered` of the side head already keeps the id of the row it looked up (`OpenedFolder.registration`). `start_watch` and `inspect_folder` take the id from there, so name, folder and id come from one look under one hold of the registry. The ruling names `registry.folder_id(...)`; that would have been a second look. The function has no caller left on this branch and is removed. When `rc-drift-1` comes, its own copy arrives once and not twice.

### What git did not mark

- `inspect_folder` was merged without a conflict and used the name `db`, which that function no longer has: every folder inspection would have ended with an error. Corrected in the merge commit.
- `folder_facts.py` called `open_directory` without `own`: every folder would have shown as closed, and nothing could have been started from the page (M1 of the examiner). Corrected in `42b407a0c`. The count also refuses a folder with the product's own data mounted below it, as `folder_sources` does; a new test holds it.
- Two stand-ins of `registry.registered` (`test_operating_model.py`, `test_operations_stage2.py`) gave a plain pair and a stand-in for `folder_id`. They now give an `OpenedFolder`. No expectation changed.

**Callers.** `start` has three in the whole tree: `inspect_uploaded`, `inspect_folder` and `start_watch`, all in `inspection.py`. `stage_run` has one, `start`. None passes one of the ids by position, none gives an argument twice. Three tests replace `inspection.start`; they take any arguments, or are called by the upload only.

### One mechanism against two watches (ruling 3)

- **A, side head:** `_watch_input` with `_watch_starts`: a set in the process, then the comparison with the job ledger.
- **B, this branch before the merge:** the write transaction of the registry was held from the comparison until the job was in the ledger.
- **B2, now:** the same comparison once more while the job is written, with the registry held for that moment only (`_only_watch`).

| Case | Can it happen | A | B | Now | Test |
| --- | --- | --- | --- | --- | --- |
| Two starts at one moment, one process | yes | closed, answered at once | closed; the second waited up to 30 s for the registry | A | `test_a_start_waits_for_its_project_without_the_registry[watch]` |
| A start while another has looked but not written, one process; also when the folder at the path was replaced meanwhile | yes | closed | closed | A | the same, and `test_one_watch_per_input_path` (side head) |
| A second server program that writes its job after our look | only beside the installed service, see below | **open** | closed | B2 | `test_another_program_that_was_faster_is_seen_when_the_job_is_written` |
| A second server program that looks while we write | the same | **open** | closed | B2 | `test_another_program_waits_until_the_job_is_written` |
| The program ends after its job is written, and another one starts | yes | closed by the ledger | closed by the ledger | both | `test_a_watch_of_an_ended_program_still_holds_its_folder` |
| The program ends between the look and the job | yes | nothing is left behind | nothing is left behind | both | `test_a_program_that_ended_before_its_job_was_written_leaves_the_folder_free` |
| A command of `deploy/` | no | | | | `teamctl`, `backup`, `restore` and the others start no watch, and those that write the data take the lock of the installation (`test_second_service_cannot_enter_data_lock`) |

**Can a second program run?** The team server holds the lock of the installation (`team_restore.data_lock`) as long as it runs, and the local web version has its own. `python -m backend.main`, the entry of the desktop version, takes neither. Somebody who starts it on the data of a running service gets this case. It is not a supported way to run the product, but B closed it.

**Both stay**, and the comment above `_watch_starts` says why. A answers the second person at once while the first start still waits for its project; it sees one process only. B2 sees every process; it answers only when the job is written. B itself could not stay: it held the registry while the start waited for the project.

### The order of locks (ruling 4)

Project, then folder registry, then job ledger. The comment is in `stage_run`, where all three meet. An import holds its project for as long as it reads files, and opens the registry inside. I read every place that opens the registry: none takes a project lock while it holds it. `test_a_start_waits_for_its_project_without_the_registry` holds a project, starts a folder inspection or a watch in it, and opens the registry meanwhile, as `record_import` does; `test_a_start_that_waits_for_its_project_leaves_other_folders_readable` of the side head stays as it was.

### Specs

`web/e2e/stage.spec.ts` came with the side head and pressed 검사 시작 without a chosen folder, at two places. Both choose `2라인 입고` now, the folder that used to be selected by itself (`4b196f5c4`). I searched every browser spec for a start without a choice; there is no other. The generated API types did not change; `assistant-coverage.md` got the row of the photo count (`04ba593ba`).

No expectation was changed on either side, and there is no new expected failure.

### What ran

| Where | What | Result |
| --- | --- | --- |
| development server, the state of `42b407a0c` | the seven nearest test files | 302 passed |
| development server, `04ba593ba` | the 120 test files that import `inspection`, `inspection_folders`, `watch`, `live_copies` or `folder_facts`, or reach a start or a folder by its address | 4,666 passed, 17 skipped, 62 expected failures, 0 failed |
| development server, `04ba593ba` | types and all unit tests of the web part | 2,257 passed |
| hosted 51603793883, `04ba593ba`; 51617620426, `184b5b46c` | `mvg web` | passed, both |
| hosted 51618147950, `184b5b46c` | `mvg pytest`, 118 of the 120 files; the tool keeps two out of public snapshots, they ran on the development server only | 4,647 passed, 29 skipped, 61 expected failures, 2 failed: (a) and (b) below |
| hosted 51631792220, `4b196f5c4` | `mvg pytest`: the file of (b) and `test_one_watch_per_folder_2026_12_24.py` | 47 passed |
| hosted 51604413541, `04ba593ba` | `mvg browser`, all specs | 554 passed, 53 skipped, 11 failed: ten cases of `stage.spec.ts` (above), and `training-state.spec.ts` "불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다", known on the hosted machines (row S347) |
| hosted 51616760567, `184b5b46c` | `mvg browser stage` | the same ten failed: my first correction named a folder that the example data does not have |
| hosted 51631269985, `4b196f5c4` | `mvg browser`: stage, folder-choice | 65 passed |
| hosted 51606292954, `04ba593ba` | `mvg http`, 16 specs: start-folders, watch-markers, folders, apply, line, operation, lifecycle, work-layout, progress-time, review-state, status-reads, allowed-folders, region, journey, viewer, reject-stop | 92 passed, 1 skipped |
| hosted 51615267385, `04ba593ba` | `mvg team`, 7 specs: allowed-folders, rehearsal, roles, second-check, line-resume, help, admin-setup | 33 passed, 1 skipped (`rehearsal.spec.ts`, needs the dedicated installation) |

- (a) `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`: the installer test, known on the hosted machines.
- (b) `backend/tests/test_unreadable_files_2026_12_24.py::test_one_project_keeps_no_page_from_everybody[ledger-at a start]`: a wait of 60 s ran out. The same case failed once before on a hosted machine, on another branch (run 51453198949). It passed in the wide run on the development server, in three repeats there, and in the hosted repeat. I did not look for the cause of the delay, and I did not repeat it on the side head alone.

After `04ba593ba` only `stage.spec.ts` changed. `copy-result` is a spec of the example data and is in `mvg browser`.

### What I looked at

A real server, 1366x768 and 1920x1080. A watch runs on 1라인 입고 in one project; then both start pages with this folder, in the same project and in another one.

- **Watch page, same project:** the box "선택한 입력 폴더를 사용하는 실시간 검사가 있습니다 …" with 열기 is above step 1, and the start is off. At 1366x768 the box is at 416 to 531, the choice at 641 to 681 and the start row begins at 687: all three are in view together. While the page still loads the list of inspections, for about half a second, the start is off without the box.
- **Watch page, other project:** nothing is said before the start, because the list of inspections belongs to one project. After 실시간 검사 시작: "실시간 검사를 시작하지 못했습니다. 이 입력 폴더를 사용하는 실시간 검사가 이미 있습니다.", in view right above the start row at both sizes.
- **Folder inspection:** the start stays on in both projects, as before; one folder may be inspected once while it is watched, and that inspection finished. In the same project the running watch is shown above the cards. The choice and the button are wholly in view at both sizes.

**Seen, not changed:** in the same project the row of the watch page says "시작하면 이 사진들도 검사합니다" while the start is off; the reason is only in the box above step 1. The box and the button are in view together at the top of the page, but not when the page is scrolled down. It was so before the merge.

### At the next merges

New conflict only `web/e2e/copy-result.spec.ts` with `au-copy-1`, known. `rc-drift-1`: its `start_watch` and `inspect_folder` ask `registry.folder_id(db, ...)`; there `opened.registration` stays, and its function is needed only where it fills a missing `folderId` in a run file. Its line with the stand-in for `folder_id` in two tests does no harm.

### Not run

The whole backend set (the 120 files are what this merge can reach); `rehearsal.spec.ts` on its installation; a real network drive; a second program with a real port, the tests use a second process that answers one request. The pictures stay on the development server, outside the repository, until the merge.

## The branch before the merge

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

- One conflict is known: `web/e2e/copy-result.spec.ts` with `au-copy-1`. Both sides stay: the two lines that choose the input folder and the copy target, and the wording of `au-copy-1`. A trial merge (`git merge-tree`) of the head of the second half with every other waiting branch showed no conflict that the base did not already have. The third round adds two conflicts and several points: see section 21.
- These specs of waiting branches need the same line after they press 서버 폴더: `web/e2e-http/first-day.spec.ts` line 124 (`ft-resultcounts-1`), `web/e2e/review-claude-guard.spec.ts` line 9 (`rc-guard-1`), `web/e2e/stage.spec.ts` lines 137 and 168 (`fx-stage-1`) and the second place in `web/e2e/explanation.spec.ts`, line 154 (`rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`).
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
- What the mark at a folder means, for `docs/manual/inspector.md` (the parts on starting an inspection) and `docs/manual/administrator.md` (the part on registered folders): "‘학습 사진을 가져온 폴더’ 표시는 이 프로젝트의 사진을 서버 폴더 가져오기로 그 폴더에서 가져왔다는 뜻입니다. 검사한 사진을 이름표 후보로 보내 학습에 사용해도 이 표시는 붙지 않습니다."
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

A network drive that is gone can keep a program waiting for minutes. Before this branch the list of folders did not touch the drives; now it does. So each folder is asked on a thread of its own, the answer is waited for at most 2 seconds for the whole list, and the registry is not locked during that wait. (Corrected in the third round: the allowed root folders of the installation, `roots()`, are still resolved inside the registry's write lock before the wait. A root on a drive that hangs holds up the list and the registry for as long as it hangs. `rc-admin-1` resolves them once at the start, which closes this at the merge.) How long a question is joined changed in the third round, see section 18. A folder that has not answered by then is `unreadable`. The cost: while a drive hangs, every page that reads this list waits up to 2 seconds for it.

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

One gap: if the process ends between the last step of an import and the record, or the record cannot be written, the import stays valid and the folder is not marked: `training` is **false** for a project younger than the records, not null. The second case is written to the server's log. Nothing is preselected because of it; it is left for later.

## 12. The copy folder of an inspection

**Replaced in the third round (section 17): the folder is found by the id of the registration, not by the identity of the folder. The following describes the head `ce88fad54`.**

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

What I did not decide (decided in the third round, section 19): with more than 5,000 photos a folder inspection is refused by the server after the start. The page shows "5,000장 이상" and, below it, the existing sentence about 5,000 photos at once, but the start button stays on.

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

# Third round

| Commit | Content |
| --- | --- |
| `475adec61` | looking up the copy folder never replaces the answer of the route (section 16) |
| `9fc539262` | the copy folder is found by the id of the registration (section 17) |
| `a37b776f1` | an import that fails after it stored photos marks the folder too (section 20) |
| `927611133` | questions to a drive that hangs, and the proof of more than 5,000 photos (sections 18 and 19) |
| `a4c776c90` | the pages: more than 5,000 photos, a folder that does not answer, the long path (sections 18 and 19) |
| `0f8865afb` | the new block has class names of its own (section 19), and one locator of the new spec |
| `19e3df824` | `web/e2e-http/watch-markers.spec.ts`: only the third start of one case (section 22) |
| `014c7262d` | `backend/tests/test_operations_stage2.py`: one line in a stand-in (section 22) |
| `2782b81d2` | `backend/tests/test_operating_model.py`: the same line in the other stand-in (section 22) |
| `b8eeaec38` | formatting of the changed start in `watch-markers.spec.ts` |

The server part of "more than 5,000 photos" is in the commit of the questions, because both change the same lines of the count.

## 16. The answer of a status, a pause or a stop

`with_own_output` in `folder_facts.py`. The route runs outside the guard, so its own errors pass unchanged. Whatever goes wrong in the lookup, the answer goes out with `ownOutput: null`. Every cause (kind of error and its text) is written to the server's log once; after 100 different causes the memory starts again. The lookup now waits 1 second for a locked registry instead of 5, because a stop must not wait for it.

An inspection without a record in the job ledger could **not** be answered before this branch: `status()` asks `registered_job` first, which refuses with `inspection_history_unavailable` (409). So there is no such case to add; that refusal is unchanged.

Tests: status, pause and stop, each with a registry that is not a database, one that is locked, a spec without the id, an error in the lookup and an error of the ledger inside the lookup (15 cases). Each compares the whole answer with the route's own answer plus `ownOutput: null`, and the stop ends as `aborted`. One case checks that 404 and 409 of the routes stay the same.

## 17. The copy folder by the id of the registration (R1)

- `inspect_folder` and `start_watch` hand over the id of the registration, and the job's spec keeps it as `folderId`. `ownOutput` is the registration with this id if it exists and still has a copy folder.
- A registration cannot be pointed at another input or copy folder while it keeps its id. The only statement that changes a registration sets `name` and `outputName`; a new path needs a new registration.
- The id is random for a registration made on the page. For one taken over from the old configuration file it is computed from its name and its two paths. That happens once for a registry, so it is not given to other folders either.
- No answer from the identity or the name is left. An inspection from before this change, and a folder removed and registered again, give null.

Tests: renamed: found; removed and its name given away: null; another registration that has the same number and the same name: null; without the id: null; registered again: null; no copy folder: null; status, pause, resume and stop of one live inspection carry the same value.

The mark of the training photos is still decided by the identity of the folder, as decided for the second half. A new folder that gets the number of a removed one could therefore be marked wrongly. That changes a word and the order of the list, and selects nothing.

## 18. A drive that hangs (R2)

- A question is joined for **5 seconds** (`JOIN_SECONDS`; the page waits 2 for the list and 2.5 for a count). After that the next asker starts a new one.
- At most **6** unanswered questions per folder, list and count together (`OPEN_QUESTIONS`). Beyond that no thread is started, and the answer is "did not answer", until one of the six returns. The limit has a price: if a drive is replaced in such a way that the six old threads never return, this folder stays closed until the server restarts. A thread that hangs in the system cannot be ended.
- A thread that does not start leaves nothing behind.
- A folder counts as not opened until it was opened; any error in the thread keeps it so, in the list and in the count. An unexpected error is written to the log once.
- The page tells "did not answer" from "cannot be opened" without a new field: `unreadable` and `photosMore` together mean that the time ran out before the folder opened. The sentence is "이 폴더가 응답하지 않아 검사를 시작할 수 없습니다. 서버 관리자에게 폴더의 연결 상태 확인을 요청한 뒤 다시 확인하십시오." The start is off, and 폴더 다시 확인 works again at most 5 seconds after the last question.

Tests, with an event that blocks the opening: a drive that works again while the old threads still hang; the limit of threads; a thread that does not start; an unknown error (a function that got a new argument).

## 19. The pages

**More than 5,000 photos.** The count has a new field `tooMany`. It is true only when a photo beyond 5,000 was seen, never when the time ran out, not even with exactly 5,000 counted by then. `photos` and `photosMore` alone could not tell the two apart. The folder inspection is then off and says "이 폴더에는 사진이 5,000장보다 많아 한 번에 검사할 수 없습니다. 사진을 5,000장 이하의 폴더로 나누어 등록한 뒤 다시 선택하십시오.", with 폴더 다시 확인 beside it. The live inspection has no limit on the number of photos (`watch.scan` takes them one after the other), so it stays on and says that these photos are inspected too.

**The long path.** It is on one line, shortened in the middle; its last 24 characters always stay. The whole path is the title, and one click selects all of it for copying. 폴더 다시 확인 stands beside the sentence. For a folder that cannot be inspected the hint about 5,000 photos and 4 GiB is left out. A folder with the mark of the training photos no longer repeats its name under the list.

**A class name used twice.** My block first used the class `folder-path`, which the dialog of 관리 > 서버 폴더 already has. My rule cut the paths of that dialog. Two cases of `folders.spec.ts` on the hosted machine found it. The block now uses `folder-facts-path` and `folder-facts-answer`, and both cases pass.

**What I looked at**, development server with a real server, paths of 164 to 173 characters with spaces and Korean letters, 1366x768 and 1920x1080:

| Folder inspection at 1366x768 | Lower edge of 검사 시작 (window: 768) |
| --- | --- |
| 12 photos | 756 |
| 5,100 photos | 748, off |
| cannot be opened | 748, off |
| folder of the training photos | 756 |

I looked again after the class names had changed: the same numbers, and the pictures are right at both sizes. The folder that does not answer was looked at with the built-in example data only: 748, off, with its own sentence.

- In all of them the path is one line and ends inside the card. The first version ran out of the card on the right; I saw it in the pictures and corrected it, and a browser case now checks it.
- In the live inspection the block is complete in the window, and the sentence for the closed folder is one line with 폴더 다시 확인 beside it. 실시간 검사 시작 is at the end of a long page and was never in the first window.
- **Not in view at that head, solved in section 23:** with the assistant panel open the page is narrower and the button moves below the sentence beside it. At 1366x768 it is then below the edge or only its upper edge is visible, also for a folder with a short path. A folder name of more than 20 characters adds a line under the list, which moves the button down by about 28 pixels, so it is partly below the edge. Both come from parts outside my component. The class `sticky`, which the product already has for such a bar, would keep the button in view in every case; it is one word in `StartView.tsx`, and I did not add it without a decision.

## 20. An import that fails after it stored photos

`execute` now records in a `finally` and `record_import` reads the number of added photos from the stored job instead of from the answer. So an import that raises any error after its photos were stored marks the folder, without knowing the error. The error itself is not changed. On `fx-labelio-1` the job of such an import keeps the same number, so its `label_import_incomplete` is covered by this code; its own test has to be made at the merge. Tests: an error after the photos were stored: true; an error before: false.

## 21. At the merge, third round

- **`rc-admin-1` and `ds-releaselock-1`, REQUIRED, no conflict in git:** `open_directory` there needs the argument `own`. `folder_facts.py` (`_Question.answer`) has to pass `own=folders.own_folders(request)`, resolved by the caller before the thread starts, and `_entries` needs the check that `folder_sources` gets there for every sub-folder. Until then every folder shows as closed and nothing can be started from the page; it is never shown as open. `test_start_folders_2026_12_24.py` has to run on that merge.
- `rc-admin-1` also resolves the allowed root folders once at the start; this closes the gap named in section 10.
- **New conflicts in `backend/api/v2/inspection.py`** with `rc-admin-1` (the signatures of `start` and `stage_run`, and `start_watch`) and with `fx-deploy-1` (`start_watch`). `rc-drift-1` has the same conflicts with both. Keep `folder_id` beside `copy_identity`, and `folder_id=registry.folder_id(...)` in the new form of `start_watch`; on `rc-admin-1` that function holds no registry connection there, so the id has to be read where the name is looked up.
- **`rc-drift-1`** keeps the same id under the same name. I used its lines, so `inspection.py` merges without a conflict. `inspection_folders.py` then has the function `folder_id` twice, word for word the same: delete the one before `record_import`. `rc-drift-1` fills a missing `folderId` in the run file by the present name of the folder; `ownOutput` must keep reading the job ledger, never the run file.
- `fx-labelio-1`: `label_exchange.py` merges without a conflict, and the merged `execute` contains the new lines. This replaces the point in section 8 that `record_import` reads the answer of the import.
- **Files of others that I changed with permission in this round**, each in a commit of its own, checked with `git merge-tree`:
  - `web/e2e-http/watch-markers.spec.ts` (the third start of one case): no conflict with `au-copy-1`, `rc-perf-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`.
  - `backend/tests/test_operations_stage2.py` (one line, the same as on `rc-drift-1` at the same place): no conflict with `rc-drift-1`, `fx-linehard-1`, `rc-perf-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `au-copy-1`, `fx-winline-1`, `lk-series-1`. The line is there once in every merged file.
  - `backend/tests/test_operating_model.py`, line 392, `monkeypatch.setattr(inspection.registry, "folder_id", lambda *_: None)`, the same as on `rc-drift-1` at the same place: no conflict with `rc-drift-1`, `rc-perf-1`, `rc-astra-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ds-simple-1`. The line is there once in each of the seven merged files.
  - Where a merge shows one of these two lines twice or as a conflict, the line is kept once: both sides add the same text.
- Lines of the third round in files that waiting branches change: `inspection.py` 983-987, 1109-1110, 1143-1144, 1347, 1373; `inspection_folders.py` 485-510; `label_exchange.py` 1026-1029; `StartView.tsx` 262; `WatchStartView.tsx` 73, 205; `test_operations_stage2.py` 137; `test_operating_model.py` 392 (allowed under the ten-line rule for held files); `watch-markers.spec.ts`, the third start of its case.
- The text for `api-v2.md` in section 8 changes: the count also answers `tooMany` ("5,000장을 넘는 사진을 실제로 세었을 때만 true이다. 시간이 다 되어 멈춘 수로는 true가 되지 않는다."), "`unreadable`과 `photosMore`가 함께 true이면 폴더가 시간 안에 응답하지 않은 것이다.", and `ownOutput` is "그 검사를 시작한 폴더 등록에 딸린 복사 폴더의 지금 이름이며, 등록이 없어졌거나 복사 폴더가 없거나 등록 번호를 남기기 전의 검사이면 null이다."

## 22. What ran in the third round

### Changed expectations

- `web/e2e-http/watch-markers.spec.ts`, "서버 폴더를 다 읽지 못하면 합계 대신 원인과 새 검사 준비를 안내한다". Its third start has 5,001 photos, which the page now refuses. The case checks that refusal and starts the same inspection through the server's address. Everything it expects afterwards is unchanged.
- `backend/tests/test_operations_stage2.py` and `backend/tests/test_operating_model.py`: one line each. Both replace the registry by a stand-in without a database, and the start now reads the id of the registration from it. No expectation changed. No other file in `backend/tests` replaces the registry in this way.

### What ran

| Where | What | Result |
| --- | --- | --- |
| development server, `a4c776c90` | the 115 backend test files that name a changed module, in three parts | 4,185 passed, 21 skipped, 39 expected failures, 3 failed (d) |
| hosted run 51470181443, `b8eeaec38` | `mvg pytest`: `test_operating_model.py`, `test_operations_stage2.py` and the new file | 200 passed |
| hosted run 51468720018, `014c7262d` | `mvg pytest`: `test_operations_stage2.py` and the new file | 108 passed |
| hosted run 51469671884, `b8eeaec38` | `mvg web` (types, lint, unit tests, build) | passed |
| hosted run 51468252233, `014c7262d` | `mvg web` | failed at the formatting of `watch-markers.spec.ts`, corrected in `b8eeaec38` |
| hosted run 51448385232, `a4c776c90` | `mvg web` | passed |
| hosted run 51460558522, `014c7262d` | `mvg browser`, all specs | 504 passed, 53 skipped, 1 failed (a) |
| hosted run 51462459263, `014c7262d` | `mvg http`, 13 specs about folders, inspections and imports | 75 passed |
| hosted run 51470845136, `b8eeaec38` | `mvg http`: `watch-markers.spec.ts` and `start-folders.spec.ts` | 6 passed |
| hosted run 51459102370, `a4c776c90` | `mvg team`: roles, line-resume, allowed-folders | 14 passed |
| development server, `2782b81d2` with the formatting | types and lint of the whole web part; `folder-choice.spec.ts` | clean; 8 passed |

Earlier runs of this round on `a4c776c90`, whose causes are corrected: 51448970140 (`mvg browser`: 503 passed, 53 skipped, (a), and a locator of my new spec) and 51450218871 (`mvg http`: 71 passed, the two cases of the class name, the case with 5,001 photos, and (b)).

- (a) and (b) are the cases of section 14. (b) passed in run 51462459263.
- (d) `backend/tests/test_operations_stage2.py::test_a_b_a_holds_real_intake_paths[folder]` and `[watch]`, and `backend/tests/test_operating_model.py::test_watch_and_line_refuse_a_model_never_designated`: the stand-ins above, before their line was added. The hosted runs after it pass.

The 115 files ran once, on `a4c776c90`. After that only class names, one locator and test files changed. The whole backend suite was not run. No process of mine is left running, and my working copy on the development server is removed.

## 23. The start row stays in view

Decided by the coordinator after the third round, by the rule of row S347. One commit: `655f7cbbe`.

**The row.** Both start pages use the class the product already has, `footbar sticky` (`data.css` 569), at `StartView.tsx` 384 and `WatchStartView.tsx` 373. A second class, `start-bar` in `folders.css`, only keeps the button beside the text, so a long sentence no longer pushes it to a line of its own.

**What moved, so that the row covers nothing a person has to read.** At a height of 650 the row lies where the sentence about the folder was. So that sentence is now in the row, beside the button, on both pages: the number of photos, more than 5,000 photos, cannot be opened, does not answer, and 폴더 다시 확인. The path stays under the choice, and the mark of the training photos stays in the list. When a folder is refused, the general sentence about errors is left out of the row; a message that the model may not be used is always shown.

Other reasons for a start that is off would have been hidden too:

- An error of the storage stood between the cards and the button; it is now above the cards.
- A start that fails, and a choice of files that cannot be uploaded, scroll their message into view above the row.
- In the live inspection, the messages about a number out of range and an empty name pattern are in the row.
- The focus of the keyboard does not stop under the row (`scroll-padding-bottom`).

**The live inspection** got the same row; the long form does not make it wrong. A person can now start without scrolling past steps 2 to 4. Their preset values are valid, and what the start does with the photos already there is said beside the button. One reason is still only in step 4: a copy folder that was removed while the page was open.

**Test.** `web/e2e/folder-choice.spec.ts`, "시작 막대: …", four cases: 1366x768 and 1366x650 with the assistant panel, 1366x650 and 1280x720 without. Each goes through both pages and five folders, one of them with a name of 30 characters and more than 5,000 photos. The button, the choice, the sentence and 폴더 다시 확인 have to be wholly in the window, and nothing may lie on their corners or their middle. The path has to end inside its card. `start-folders.spec.ts` checks the button on the live page too now, with 5,100 real files. The older cases of both files look for the sentence at its new place; no wording changed.

**What I looked at**, development server, 1366x768, 1366x650, 1280x720 and 1920x1080, with and without the panel, nothing chosen, a short name, and a name of 30 characters, on both pages (example data); the failed start, the refused upload and the wrong number on a real server at 1366x650.

| Window | Lower edge of the button, folder inspection | live inspection |
| --- | --- | --- |
| 1366x768 | 703 to 760 | 760 |
| 1366x650 | 633 to 642 | 642 |
| 1280x720 | 703 to 712 | 712 |
| 1920x1080 | the row stands under the cards, as before | 1072 |

- The button is wholly in view in all of them, at the top of the page.
- At 1280x720 the panel does not stand beside the page; the page is the same with and without it.
- Three faults of my first version showed up here and are corrected: the long path pushed the card of the live page under the panel; the next sentence lay on the lower part of the click area of 폴더 다시 확인; and with the panel the row was four lines high at 1366x650.
- **Covered at 1366x650 until the page is scrolled:** the hints under the choice, and the path if the name of the folder is longer than 20 characters (with the panel, half of the path with a short name). The name itself is always in view, in full.

**What ran**

| Where | What | Result |
| --- | --- | --- |
| development server, the state of `655f7cbbe` | types and lint of the whole web part; unit tests of the inspection screens, the styles and the API | clean; 515 passed |
| development server, the same | `folder-choice.spec.ts` | 12 passed |
| hosted run 51474044864, `655f7cbbe` | `mvg web` (types, lint, unit tests, build) | passed |
| hosted run 51474542239, `655f7cbbe` | `mvg browser`, all specs | 508 passed, 53 skipped, 1 failed: (a) of section 14, the training page (row S347) |
| hosted run 51475589602, `655f7cbbe` | `mvg http`: start-folders, watch-markers, apply, line, folders, operation, lifecycle, work-layout | 43 passed |

Merges: no new conflict; `StartView.tsx` with `fx-smallrows-1` and `WatchStartView.tsx` with `au-copy-1` merge cleanly. The lines given for these two files in section 21 move: `StartView.tsx` 40-46, 156-157, 270, 290, 295, 316, 359, 384-394; `WatchStartView.tsx` 27-33, 217, 348, 373-392. No process of mine is left running, and my working copy on the development server is removed.

## 24. Fourth round

Two commits on top of `4e26f406c`: `c3d7ff429`, and `46ed83436`, which corrects a fault of the first (see "What ran"). They answer the examiner's R3 and the three smaller points the coordinator decided with it.

**1. The settings are said beside the button** (`WatchStartView.tsx` 389-398, text in `watchSettings.ts` and `arrivalRule` in `messages.folders.ts`). A person can start without scrolling to steps 2 to 4, so the start row says in one line what the start will do, composed from the values as they stand. With the preset values:

> 사진이 들어오는 방식: 기본, 5초 동안 바뀌지 않으면 판정 · 판정한 사진을 복사할 폴더: 복사하지 않음

| Way of arrival | What the line says makes a file be judged |
| --- | --- |
| 기본 | 5초 동안 바뀌지 않으면 판정 |
| 이름 바꾸기 | 임시 이름 패턴(\*.tmp\*)과 맞지 않는 파일이 5초 동안 바뀌지 않으면 판정 |
| 완료 표시 | 완료 표시 파일을 확인한 뒤 5초 동안 바뀌지 않으면 판정 |

- The conditions are those of `scan` in `watch.py`: every way keeps the waiting time, and with 완료 표시 it begins only when the marker was found.
- The names of the two items are the title of step 2 and the label of the choice in step 4, so each fact has one wording on the page.
- Two things of `scan` are not in the line. The preset pattern `*.tmp*` is skipped in the other two ways as well; the line names the pattern only where a person can change it. The number of tries is left out; a photo that never opens goes to 재검.
- The line, and the general sentence about errors, are there only while the values and the folder allow a start. Otherwise the row gives only the reason. A message that the model may not be used is always shown.

**2. The removed copy folder** (`WatchStartView.tsx` 379-388). The reason, and 복사하지 않음으로 변경 when no copy folder is left, moved from step 4 into the row. They are in one place only; the choice in step 4 still asks to choose again.

**3. The running inspection** (`StartView.tsx` 158-178). The box is above the cards of the folder inspection, where the storage error is. Its text and its button are the same.

**4. The record of an import** (`inspection_folders.py`, `record_import`, 498-508). The reading of the job is inside the guarded part, with the same three kinds of error. An answer of the store that there is no such job is still passed over without a log entry, as before; that is a preview or an import that stored nothing. `test_an_import_stays_finished_when_its_job_cannot_be_read_for_the_record` makes the reading fail in three ways; each time the import answers 200, has its photo, and is not marked as failed. The folder then carries no mark of the training photos, and a disk or database error is in the log.

### Changed expectations

| Where | Change | Equal or stricter |
| --- | --- | --- |
| `folder-choice.spec.ts`, "시작 막대: …", four sizes: the list of the folders | two copy folders instead of none, so that a copy folder can be chosen | equal: the assertions on the five input folders are the same |
| the same, every folder that can be used, live page | the new line also has to be wholly in view and uncovered | stricter |
| the same, every other folder, and the folder page | the new line must not be there | stricter |
| the same, new part | exact text for the three ways, with and without a copy folder; a number out of range; the removed copy folder with its reason, its button and the start that is off; the running inspection above the cards. The parts named must be wholly in view and uncovered, except for the number, where the text is checked | stricter |

No other expectation changed. The unit test `watchSettings.test.ts` (2 cases) and the backend test of point 4 are new.

### What ran

| Where | What | Result |
| --- | --- | --- |
| development server, the state of `c3d7ff429` | format, lint and types of the web part; unit tests of the inspection screens and `operationApproval` | clean; 55 passed |
| development server, the same | the tests on imports and photos in `test_start_folders_2026_12_24.py` | 12 passed |
| development server, the same | `folder-choice.spec.ts`, `line.spec.ts` and the four cases of the temporary spec for the look | 21 passed |
| hosted run 51482511519, `c3d7ff429` | `mvg web` | **failed**: 1 of 2068 unit tests, `src/styles/hygiene.test.ts > 전역 스타일 위생 > className 문자열이 정의되지 않은 클래스를 쓰지 않는다` |
| hosted run 51483376476, `c3d7ff429` | `mvg browser`: folder-choice, line | 17 passed |
| hosted run 51485370088, `c3d7ff429` | `mvg pytest`: the 28 files that reach `inspection_folders.py` | 634 passed, 11 skipped, 1 expected failure, 1 failed: `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`, the installer test that is known to fail on the hosted machines |
| hosted run 51487663227, `c3d7ff429` | `mvg http`: line, start-folders, apply | 4 passed |
| development server, the state of `46ed83436` | format, lint and types; all unit tests; `folder-choice.spec.ts` | clean; 2068 passed; 12 passed |
| hosted run 51489937859, `46ed83436` | `mvg web` (types, lint, unit tests, build) | passed |
| hosted run 51490481509, `46ed83436` | `mvg browser`: folder-choice, line | 17 passed |

The failure of the first commit was mine: the new line had a class name that no style sheet defines, and my own run had left out the style tests. `46ed83436` removes the class, and the browser spec finds the line by its text. The page looks the same, because the class had no style. Nothing in the backend changed after `c3d7ff429`, so the backend run and the real-server run were not repeated.

The whole backend set is started by the coordinator on the new head.

### What I looked at

Development server, example data, 1366x650 and 1920x1080, each with and without the assistant panel: nothing chosen, the three ways of arrival, a copy folder with a name of 30 characters, the removed copy folder with another one left and with none left, and the running inspection. The numbers are pixels from the top of the window.

| Window | What I saw |
| --- | --- |
| 1366x650 with the panel | 기본: the line is one row of text. 이름 바꾸기 with the long copy folder, and 완료 표시 with a copy folder: two rows of text; the start row begins at 549 and the button is at 576 to 624, wholly in view. The folder choice (510 to 550) is readable; its lower border touches the row. |
| 1366x650 without the panel | 기본 and 완료 표시: one row of text, the start row begins at 569. 이름 바꾸기 with the long copy folder: two rows of text, 549. |
| 1366x650, copy folder removed | The reason is red, the start is off. With the panel and no copy folder left, 복사하지 않음으로 변경 is under the reason and the row begins at 553; the choice is free. |
| 1920x1080, with and without the panel | Every sentence is one row of text, the row begins at 999 and the button is at 1016 to 1064. It covers a part of step 2 until the page is scrolled. The reason and its button are side by side. |

- **Covered at 1366x650 until the page is scrolled:** the path under the choice, and, when the line has two rows, also the line "선택한 폴더 …". The name is in the choice itself, in full.
- **The running inspection at 1366x650:** the box is at 356 to 471 and pushes the cards down to 503. The folder choice is then under the row until the page is scrolled, while the row already says how many photos the chosen folder has. At 1920x1080 everything is in view.
- My first version was four lines high when the copy folder was gone, and covered half of the folder choice. That is why the general sentence is left out while the start is off.

The pictures stay on the development server, outside the repository, until the merge.

### Manual text proposed

For `docs/manual/administrator.md`, the part on the registered folders, after step 6. The file is not edited here.

> **네트워크 드라이브가 복구된 뒤에도 응답하지 않는다고 나올 때** 서버에서 폴더가 열리는데도 검사 시작 화면에 `이 폴더가 응답하지 않아 검사를 시작할 수 없습니다.`가 계속 나오면 `폴더 다시 확인`을 한 번 더 누르십시오. 그래도 같으면 진행 중인 작업을 확인한 뒤 서비스를 다시 시작하십시오. 서버는 폴더마다 확인 요청을 최대 6개까지 기다립니다. 연결이 끊긴 동안 보낸 요청 6개가 끝나지 않고 남아 있으면 그 폴더를 새로 확인하지 않습니다.

The button on the page is called 폴더 다시 확인 (`folderFacts.recheck`); the task called it 연결 상태 확인, so the text uses the name on the page.

### At the merge

- No new conflict: the branch still has the ones known from section 21 and before, `inspection.py` with `rc-admin-1` and `fx-deploy-1`, and `copy-result.spec.ts` with `au-copy-1`. `inspection_folders.py`, `StartView.tsx` and `WatchStartView.tsx` merge without a conflict with every waiting branch that changes them.
- Section 21: the function `folder_id` that has to be deleted once with `rc-drift-1` is still the one before `record_import`.
- Section 23: its sentence that one reason is still only in step 4 no longer holds. Of its line numbers these moved: `StartView.tsx` 156-178, 291, 311, 316, 337, 358, 383-393; `WatchStartView.tsx` 27-33, 40, 85-86, 220, 341, 366-405.
- No process of mine is left running, and my working copy on the development server is removed.
