# Report: single rows of the screen-fix list (branch `fx-smallrows-1`, 2026-12-24)

The task was to close single rows of the screen-fix list, one commit per row, only in files that no waiting branch changes. An eighth row (S17) was added at the end. The base is `d07536ddf`.

| Row | Outcome | Commit |
| --- | --- | --- |
| S174 transcript CSV | closed | `2d5dcb2b2` |
| S204 "90 more photos" in the reject banner | left: the page does not receive the two numbers | none |
| S8 member without a project | premise wrong, sentence open | none |
| S9 progress bar of an inspector | closed | `d8c76be3a` |
| S109 stop notice without a name | closed | `c9bd3a48b` |
| S79 list of pretrained files | closed, except the rotated-box file, which waits for `fx-evalinput-1` | `80e918717` |
| S43 state of a training in the project list | closed | `dd9797971` |
| S17 assistant panel at 1366 px | left out: larger than a small commit | none |

New sentences are in `web/src/messages.smallrows.ts`.

## S174: the transcript CSV

**Before.** The file was read as UTF-8 without a check. A file saved by a Korean spreadsheet program in its default form (CP949) was imported with replacement characters instead of Korean text. The template had no byte order mark, so the same program opened it in the wrong encoding.

**After.** `web/src/domain/csvText.ts` reads the bytes strictly as UTF-8, with or without the mark. If they are not UTF-8 it reads them strictly as CP949, and the page adds one line that says so. If they are neither, nothing is imported and the page advises saving as "CSV UTF-8". The template starts with the mark. The screen is `CsvImport` in `web/src/screens/reading/ReadingResult.tsx` (lines 470 to 511).

**Tests.** `web/src/domain/csvText.test.ts` has the byte cases (UTF-8 with and without the mark, CP949, neither) and the template's first three bytes. `web/e2e/reading.spec.ts` walks the same outcomes in a browser. Characters that exist only in CP949 are checked only there: Node's own decoder drops the first byte of such a character, a browser does not.

**Seen** at 1366x768 and 1920x1080: the import in UTF-8, the import in CP949 with its line below the result, and the refusal in red below the buttons.

**One limit.** The CP949 line stands beside a successful import. When the server refuses the rows for another reason, only the server's reason is shown.

## S204: "90 more photos" in the reject banner

**Left as it is.** The banner (`web/src/screens/operation/RejectSafetyNotice.tsx`) receives two records, `RejectSafety` (`backend/api/v2/calibration.py:489`) and `RejectStop` (`backend/api/v2/operations_status.py:50`). Neither carries the number of confirmed photos or the number that is needed. `samples` in both records counts something else, the photos of the reject sample.

**What the row needs.** Either of these:

- Two fields for the active model on `RejectSafety`: the confirmed photos counted as `calibration.proposal` counts them, and the minimum. `backend/api/v2/calibration.py` is changed by `fx-linehard-1`, `rc-line-1`, `rc-drift-1`, `ft-regionalign-1`, `fx-evalsplit-1` and `fx-winline-1`.
- A second request from the banner to `GET /projects/{id}/models/{modelId}/calibration`, which already returns `confirmed`, `minimumPhotos` and `ready`. That is one more request on every page that shows the banner, and only the calibration page makes it today.

**To decide with it.** The reject limit also needs a minimum of confirmed photos that the model took for defects (`confirmedRejectCandidates`, `minimumRejectCandidates`). A banner that counts only the photos could say "ready" too early.

## S8: a member without a project

**Premise wrong, sentence open.** The row says that the role cannot create a project. The access rule says the opposite: a member who sees no project may create the first one (`may_create_project` in `backend/api/v2/access.py:145`, `docs/rebuild/auth.md:82`, `backend/tests/test_project_creation_rule.py`). The cards therefore stay, and nothing was changed.

What is missing is one sentence for a person who expects to be added to a project that exists. The first guide has such a line, but it is gone once the person closes the guide. I looked at the page after closing it: it then speaks only about creating a project.

The page is drawn by `web/src/screens/StartScreen.tsx`, which `ds-simple-1`, `ft-evalsheet-1`, `ft-resultcounts-1` and `au-copy-1` change. The place is line 139, the paragraph with `H.leadFirst`. Proposed sentence, below that paragraph and only on a team server:

> 이미 있는 프로젝트에서 일할 예정이면 관리자나 프로젝트 담당자에게 역할을 요청하십시오. 새 프로젝트는 직접 관리할 때만 만드십시오.

## S9: the progress bar of an inspector

**Before.** An inspector's bar showed "학습" as an empty step before "결과 확인", which was done. That reads as an open task, although this person never trains.

**After.** The step is not drawn for a role without the `operate` action. This is the smallest truthful form: the bar shows the steps of the person's own work, and no new mark has to be explained. It also applies to labellers and viewers, for the same reason. A person who opens the training page by its address still sees the step, because it is where they are. Lines: `web/src/App.tsx:129`, `web/src/components/JourneyHeader.tsx:49`.

**Test.** `web/src/components/JourneyHeader.test.tsx`, four cases.

**Seen** at both sizes: the inspector's bar without the step, and the administrator's bar of the same project with it.

## S109: a stop notice without a project name

**Before.** A reader who may not see the project's name read that a project had stopped, and nothing about what to do.

**After.** One sentence follows: if a project they work in is missing from the list or does not open, they pass the notice to the administrator and ask for a check. It gives no name and no number of people (`web/src/screens/operation/StoppedNotice.tsx:27`). The administrator still reads the name, without this sentence.

**Test.** `web/src/screens/operation/StoppedNotice.test.tsx`, one new case for both readers.

**Seen** on the start page: for an inspector with a project at both sizes, and for a member without one at 1366x768. For the picture the notice was put into the server's answer by the browser script; no project was damaged for it.

## S79: the list of pretrained files

**Before.** `deploy/register-pretrained` approves YOLOX-S as well, but the page listed only YOLOX-Tiny and SegNeXt-T, because the page and the command read two different lists.

**After.** Both read `PINNED_WEIGHTS` of `backend/engine/training_recipes.py`. The page lists YOLOX-S with its state, source and licence text, and it can be uploaded and approved there (`backend/pretrained_registry.py`).

YOLOX-S is not needed for operation, so:

- its card says that it is not required and what changes once it is approved, and a missing file has no warning colour (`web/src/screens/admin/PretrainedPanel.tsx:28` to `40`);
- the tile on the administration summary counts only the two needed files. This is the one hunk in `backend/api/v2/server_setup.py` that the coordinator allowed: lines 484 and 491 to 493.

**Nearest hunks of waiting branches in `server_setup.py`** (line numbers of the base): `ft-adminops-1` and `ft-upgradecmp-1` at 487, which is two lines above mine and may need a merge by hand; `rc-perf-1`, `rc-explain-1`, `fx-evalinput-1` and `fx-evalsplit-1` at 459; the join at 447; `au-manual-a` at 386; `ft-lineorig-1` at 219.

**Tests.** `backend/tests/test_pretrained_file_list.py`:

- the page's list equals the files the command compares its argument with;
- each listed file can be approved by the command and by an upload;
- both needed files approved and YOLOX-S missing gives 2 of 2;
- YOLOX-S approved and the needed files missing gives 0 of 2.

Nothing is downloaded; files of a few bytes stand in for the published ones. `web/e2e-http/admin-setup.spec.ts` has a new case for the cards and now finds a card by its model name.

**Seen** at both sizes: YOLOX-S missing, with a wrong hash, and approved; the page when the list cannot be read; the summary tile with 0 of 2. The states other than "missing" were put into the server's answer by the browser script.

**What the merge of `fx-evalinput-1` has to add.** That branch lets the command approve a third kind of file, for rotated boxes. The strict expected failure `test_the_page_lists_the_rotated_box_file` names it. The merge has to:

1. put the file into the list the registry reads, and give it an entry in `RECIPES` with publisher and licence;
2. take its state from `rotated_weight_state`, because the file stays where `MODU_RFDETR_OBB_WEIGHTS` points and is not in the common folder; only its approval is recorded there. Uploads need a decision for the same reason;
3. mark it as not needed, so that the summary tile does not count it, and give the card its own text (`isOptional` in the panel names only YOLOX-S);
4. remove the expected-failure mark and `ROTATED_BOX_FILE` from the test.

**Still open in files of other branches.** `docs/manual/administrator.md` and `docs/deploy.md` name only two files. The fake backend of the web tests (`web/src/api/fake/setup.ts`) still lists two.

## S43: the state of a training in the project list

**Before.** The project list calls `training_history.refresh_latest` with a request that names no project. The engine needs the project's scope for two things:

- For a waiting training it refused the question. The server logged "Could not refresh the latest training" each time the list was read.
- For a training that only the job ledger still knew, for example after a restart, it answered as if there were no record. The list then saved "학습 기록을 찾을 수 없습니다" as the cause over the real one.

**After.** The reader gives the request the project's scope when it has none, in the same form as the middleware does for a request that names a project (`_scoped` in `backend/api/v2/training_history.py:251`). `routes.py` is unchanged.

**Tests.** `backend/tests/test_training_state_in_project_list.py` reads the list on a team server with a signed-in account, with a waiting, a running, a failed and an interrupted training. With the reader of the base in place, three of the four cases fail (on the development server); the running one passes there too.

**Not repaired.** Wrong causes that the old reader already saved stay as they are.

## S17: the assistant panel at 1366 px

**Left out.** The coordinator allowed dropping this row if it was larger than a small commit, and it is. The product change itself is small (`AssistantDock.tsx`, `assistant.css`, a key handler). No product page positions itself by the panel's width. What makes the row larger is what rests on the panel being open, or standing beside the work, between 1180 and 1599 px. I found this by reading; I did not build the change.

- `web/e2e-assistant/journey.spec.ts` opens its browser at 1440 px with the panel stored as open, and most of its cases use the panel without opening it. All of those need a wider window or an opening step. `au-copy-1` changes the file. The hosted lane has no command for this folder, so it needs the development server.
- `web/e2e/manual-capture.spec.ts` takes the manual's picture of the folded editor at 1366 px from a panel stored as open. Six branches change it.
- `docs/manual/quality.md:60` explains the folding with that same example. Seventeen branches change it.
- `web/e2e/editor-layout.spec.ts` and `web/e2e-assistant/editor-layout.spec.ts` check that folding at 1366 px. Both are free, but somebody has to decide what they should check when the panel lies over the editor.

**To decide with it.** Esc already has a meaning on pages below the panel: in the one-by-one review it ends the review (`web/src/screens/inspection/ReviewMode.tsx:588`), and in the editors it drops a selection or a drawing. The panel has no Esc handler today at any width. It has to take the key first while it lies over the page, and leave it alone while a Korean syllable is being composed.

## What ran

Hosted lane (GitHub Actions). The runs on `80e918717` cover the code as it stands; the report was committed after them.

| Run | Commit | What | Result |
| --- | --- | --- | --- |
| 51400561105 | `80e918717` | web: type check, lint, unit tests, build | passed (the lane prints no count) |
| 51402671998 | `80e918717` | the two new backend files and `test_server_setup.py` | 66 passed, 1 expected failure |
| 51396607759 | `67c9a23ed` | 14 backend files (listed below) | 1,490 passed, 1 failed, 1 expected failure |
| 51403736077 | `80e918717` | `web/e2e`: reading, reading-draft, admin-setup, install-guidance, project-header, viewer, today | 44 passed |
| 51398880861 | `8aafddbb3` | `web/e2e-http/admin-setup.spec.ts` | 12 passed, 1 skipped (it needs the publisher's original file) |
| 51404296661 | `80e918717` | `web/e2e-team`: team-start, admin-setup, roles, first-guide | 34 passed, 1 failed |

`67c9a23ed` and `8aafddbb3` are earlier forms of the S79 commit. The product code of the backend is the same in all three. After them only a test, a browser spec and the formatting of one message changed.

The failures:

- `backend/tests/test_pretrained_file_list.py::test_the_page_lists_the_files_the_command_approves` in run 51396607759 was a mistake in my new test. It is corrected and passes in run 51402671998.
- `admin-setup.spec.ts :: 관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다` in run 51404296661 fails on hosted machines because pretrained files are switched off there. The same case passes on the development server (1 passed).
- The first web run (51395507741, on `67c9a23ed`) failed on the formatting of one file and on `src/domain/csvText.test.ts > 전사 CSV의 글자 > CP949로 저장한 파일은 한글을 그대로 읽고 그렇게 읽었다고 말한다`, for the Node decoder described under S174. Both are corrected.

The 14 backend files, all under `backend/tests/`: `test_training_state_in_project_list.py`, `test_pretrained_file_list.py`, `test_v2_training_failures.py`, `test_server_setup.py`, `test_training_failure_wording.py`, `test_project_creation_rule.py`, `test_one_project_stops_no_start_2026_12_23.py`, `test_dense_training_receipts.py`, `test_dense_auto.py`, `test_unread_notices_2026_12_23.py`, `test_project_roles.py`, `test_training_center_recovery.py`, `test_crosscheck_perf_2026_12_20.py`, `test_api_v2_audit_contract.py`.

The whole backend suite was not run, and neither was the whole browser suite. No request or response model changed, so the type generators were not needed.

The pictures were taken on the development server with a script that is not in the repository. They stay outside the repository. No process of mine is left running, and my working copy on the development server was removed.
