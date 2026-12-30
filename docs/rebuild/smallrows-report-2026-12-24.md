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

The [second round](#second-round) below closes S204 and six more points, and holds the notes for the merge. The [third round](#third-round) closes S317.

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

# Second round

The coordinator accepted the first round at `80e918717` and decided the open rows. This round has one commit per row on the same branch.

| Row | Outcome | Commit |
| --- | --- | --- |
| S204 "90 more photos" in the reject banner | closed | `96f6e38cb` |
| Card of YOLOX-S (the examiner's point) | closed | `e9d442f51` |
| S302 a share of missed defects is rounded down | closed | `f42659571` |
| S303 title of the segmentation result | left: its file belongs to a waiting branch | none |
| S304 state of the approved file on the start page of a training | closed | `3c7b6c300` |
| S305 an empty ground of an approval | confirmed by a test, no change in the product | `1a4463012` |
| S306 title of the photo window | closed | `dabb40395` |
| S307 number in the list of inspections | closed | `fe13a7c11` |

## S204, second round

**Before.** The banner "자동 불합격 중지" offered "기준 다시 맞추기" from the first day, although the server refuses a new limit before enough photos are confirmed.

**After.** On the page "운영 현황" the banner asks for the calibration of the active model (`web/src/screens/operation/RejectSafetyNotice.tsx:55` and `90` to `98`). It shows how many photos are missing and then both pairs of numbers from the server, for example:

> 기준을 다시 맞추려면 확인한 사진이 96장 더 필요합니다.
> 모델이 불량으로 본 사진 가운데 확인한 사진이 6장 더 필요합니다.
> 확인한 사진 4장 / 최소 100장 · 그중 모델이 불량으로 본 사진 4장 / 최소 10장

The button says "기준 다시 맞추기" only if `ready` is true and both minimums are met. The server's `ready` looks at the first pair only, so the banner compares the second pair itself. In every other case the button says "기준 맞춤 보기". `calibration.py` is unchanged.

- While the answer is on its way or has failed, the banner is the same as before, including its button.
- If the server offers no calibration for the model (`available` is false), the banner names no number and the button says "기준 맞춤 보기".
- The short form of the banner on the inspection pages makes no second request.
- If the list of stops cannot be read and only the operation status reports the stop, the banner also stays as it was.

**Tests.** `web/src/screens/operation/RejectSafetyNotice.test.tsx` has five cases: both pairs short, only the second short, both met, no answer or a failed one, and no calibration for the model. `web/e2e-http/reject-stop.spec.ts` compares the sentences with the server's own numbers. Its fixture had a model without a pass cut-off, for which the server offers no calibration. It now has one, and its confirmed photos carry a prediction.

**Seen** at both sizes: both pairs short, only the second short, both met, and the request failed. For the last three the browser script changed the server's answer.

## The card of YOLOX-S

In the state "승인 대기" the card now ends with: "승인하면 이후의 모든 자동 검출 학습에서 GPU 서버의 장치 메모리가 충분할 때 쓰는 모델이 YOLOX-Tiny에서 YOLOX-S로 바뀝니다." The condition is part of the sentence because `backend/engine/dense_auto.py` keeps YOLOX-Tiny without a GPU or with too little memory. The text is in `web/src/messages.smallrows.ts:21`; the cards of the two needed files keep the common text.

**Test.** The case for the cards in `web/e2e-http/admin-setup.spec.ts` puts all files into that state and expects the sentence on this card only. **Seen** at both sizes.

## S302: a share of missed defects

**Before.** The card of the result cut the share off (1 of 7 was 14.2%). The tile and the sentence of the cut-off card rounded to the nearest value (14.3%, but 1 of 3 was 33.3%).

**After.** `shareText` in `web/src/domain/resultDecision.ts:31` always rounds up to one decimal, and all three places use it: `DecisionStrip.tsx:309`, and `tileMissed` and `missedCost` in `web/src/messages.evalcharts.ts:103` and `113`. 1 of 7 is 14.3% and 1 of 3 is 33.4% everywhere. If a few defects of many were found, it says "99.9% 초과" and not 100%.

**Other places I checked.**

- The upper bounds of the miss rate (result page, evidence, reports) were already rounded up.
- The calibration page, the trends and the reports give missed defects as numbers and not as shares.
- `web/src/messages.weak.ts:31` shows the share of defects that were *found*, rounded to a whole percent. 199 of 200 found therefore reads 100%. This is the same kind of fault seen from the other side, but the row speaks of shares of misses, so I left it. The rotated-box card (`OrientedViews.tsx:13`) has its own rule for that case. (Closed in the third round as S317.)

**Tests.** `resultDecision.test.ts` checks every fraction up to 400 defects: never below the true share, and less than 0.1 points above it. `DecisionStrip.test.tsx` (new) checks that the card and the lines below agree. `web/e2e/evaluation-charts.spec.ts` checks the tile and the sentence. **Seen** at both sizes: the cut-off card with 14.3% twice. The result card itself has no share in the sample of the fake backend, because that sample does not say how many defects there were; it is covered by the unit test.

## S303: the title of the segmentation result

**Left as it is.** The title is chosen in `web/src/screens/result/SegmentationReview.tsx:236` to `251`. `fx-evalsplit-1` rewrites exactly these lines and the counting above them, and `ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1` and `au-copy-1` change the same file.

**What the row needs:**

1. `fx-evalsplit-1` merged first, because it decides whether the title counts test or validation photos.
2. A number from the server. A region counts as found from an overlap of 10% (`backend/engine/segmentation_runtime.py:29`), and the overlap is then thrown away. The page receives only the regions that were found or missed. `compare` has to keep the overlap of each found region, and the saved evaluation has to carry it. Models evaluated earlier will not have it, so the title needs its present form for them.
3. A decision which limit the title uses. The server has only the 10% above. With that limit, areas that overlap by 15 or 28% do count as found, so the title today already agrees with it. A stricter limit for the title has to be named.

## S304: is the approved file there

**Before.** The start page of a detection training said "운영 시 승인된 파일 필요" and nothing about this server. A segmentation training had no such notice.

**After.** The first box of the detection notice has a second line with the state of the file: "승인된 파일 있음", "승인된 파일 없음", "파일은 있으나 승인 전", "설치된 파일이 승인 대상과 다름" or "서버 설정에서 사용 안 함". All but the first are in the warning colour (`web/src/components/TrainingNotices.tsx:237`). The page for creating a project uses the same notice, so it has the line as well. If the state cannot be read, the line is missing and the rest stays.

A segmentation training gets the notice "운영 검사에는 승인된 사전 학습 파일이 필요합니다" with the same states (`web/src/components/PretrainedPath.tsx:63`, `web/src/screens/TrainScreen.tsx:281`). It is not shown when the training would start without the file: the existing warning then gives the reason and the next step, and two boxes would say the same.

**Test.** One case in `web/e2e/training-state.spec.ts` for both kinds, with and without the file. **Seen** at both sizes in those four states. The three remaining states were not looked at.

The finding also says that a segmentation training has no advice on the number of photos. The decision does not ask for it, so nothing was added.

## S305: an empty ground

**Confirmed.** `backend/tests/test_pretrained_file_list.py::test_an_empty_ground_approves_no_file_on_either_way` sends an empty text, spaces, and line breaks for each of the three files, once after an upload and once for a file copied to the server. Each time the server answers 422 `licence_note_required` and no approval is written.

## S306: the title of the photo window

**Before.** The window showed "image (1404×1070)" for every photo, because the address of a photo ends in "image".

**After.** The window has the file name as its title (`web/src/components/PhotoWindowLink.tsx`, used in `web/src/screens/inspection/ReviewMode.tsx:1267`). It is still the browser's own photo view.

**Limits.** The title is set by the page that opens the window. A window opened with the middle button or with Ctrl keeps the old title, and so does a window after it has been reloaded. A lasting title would need the file name in the address of the photo, which is a change in the server's routes.

**Tests.** `PhotoWindowLink.test.tsx` has two cases. `web/e2e-http/lifecycle.spec.ts` opens the window from a real inspection and reads its title.

## S307: the number in the list of inspections

The number is a link to the inspection, the same target as "열기" (`web/src/screens/inspection/StartView.tsx:490`). A deleted inspection cannot be opened, so its number stays plain text. **Test:** `web/e2e-http/lifecycle.spec.ts`, for an existing and a deleted inspection. **Seen** at both sizes.

## At the merge

This list replaces the merge notes of the first part.

I merged the branch head on trial (`git merge-tree`, nothing written) with each waiting branch. No conflict lies in a file that this branch changes. The conflicts that git reports with some branches are in files this branch does not touch.

- **`server_setup.py`** (first round): `ft-adminops-1` and `ft-upgradecmp-1` change line 487, two lines above my hunk. Git merges it, but the result should be read once.
- **`fx-evalinput-1`** has to add the rotated-box file to the page, in the four steps listed under S79. Two more places depend on it now:
  - The start page of a detection training looks at the first detection file in the list, which must stay YOLOX-Tiny. A test checks the order.
  - A project with rotated boxes needs the other file, so the state line must then look at that one (`usePretrainedOnServer` in `web/src/components/PretrainedPath.tsx:55`).
- **`fx-evalsplit-1`** opens the way for S303, see above.
- **`docs/manual/auto-pass.md:278`** says that a person who may designate models sees "기준 다시 맞추기". It should add that the button has this name only once enough photos are confirmed, and that the banner says how many are missing. Twelve branches change the page, so I left it.
- **`docs/manual/administrator.md` and `docs/deploy.md`** still name two pretrained files, and the fake backend (`web/src/api/fake/setup.ts`) still lists two (first round).
- **S8** goes in with `au-copy-1`; **S17** stays out.

## What ran in the second round

Hosted lane (GitHub Actions). `e0ff5635c` and `dabb40395` differ only in the place of one test inside `web/e2e/training-state.spec.ts`.

| Run | Commit | What | Result |
| --- | --- | --- | --- |
| 51414094833 | `e0ff5635c` | web: type check, lint, unit tests, build | passed (the lane prints no count) |
| 51414936393 | `dabb40395` | `web/e2e`: training-state, evaluation-charts, result-decision, admin-setup, apply, adopt, calibration, operation, review-state, train, today, smoke | 101 passed, 1 failed |
| 51415591396 | `dabb40395` | `web/e2e-http`: reject-stop, calibration, lifecycle, admin-setup, operation, evaluation-charts, missed-counts, journey, training | 61 passed, 1 failed, 1 skipped |
| 51424714870 | `dabb40395` | `test_pretrained_file_list.py`, `test_server_setup.py`, `test_day_one_calibration.py`, `test_calibration_evidence.py`, `test_deleted_reject_2026_12_23.py` | 219 passed, 1 expected failure |
| 51426024361 | `dabb40395` | `web/e2e-team`: admin-setup, first-guide, roles | 26 passed, 1 failed |

The three failures are known from hosted machines, and none comes from this branch:

- `training-state.spec.ts :: 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`: with the fonts of the hosted machine the start button is cut off at 1366x768. A hosted run of `b7b1ccc33`, a commit below the base of this branch, fails at the same line with the same measurement (0.826 of the button visible), so the new line in the notice does not make it worse. `ds-simple-1` fixes the button to the bottom of the window. On the development server the case passes.
- `journey.spec.ts :: 이상 영역 찾기: 양품 학습, 시험, 기준 미리 보기와 기록된 자동 합격 예외 허용`: the engine for this kind of training is not installed there. I did not repeat it on the development server.
- `admin-setup.spec.ts :: 관리자: 요약은 서버의 계정·백업·사전 학습 상태와 같고, 구성원은 승인 정보를 읽기만 한다` (team): pretrained files are switched off there. It passed on the development server in the first round and was not repeated.

An earlier web run failed on `src/styles/hygiene.test.ts > 전역 스타일 위생 > className 문자열이 정의되지 않은 클래스를 쓰지 않는다`, for the way I had written a condition. That is corrected.

On the development server: `web/e2e/training-state.spec.ts` (6 passed) and `web/e2e-http/reject-stop.spec.ts` (1 passed), before the last small corrections, and the pictures at 1366x768 and 1920x1080. The scripts for the pictures and the pictures themselves are not in the repository.

The whole backend suite and the whole browser suite were not run. No request or response model changed, so the type generators were not needed. No process of mine is left running, and my working copy on the development server was removed.

# Third round

One more row, on top of the second round.

| Row | Outcome | Commit |
| --- | --- | --- |
| S317 a share of found defects is rounded up | closed | `dbf5c17c1` |

S303 stays left. Decided for it: the title keeps the rule of the server (found from an overlap of 10%), and the criterion stands visibly beside the title. It is built with the merge of `fx-evalsplit-1`.

## S317: a share of found defects

**Before.** The result page rounded the share of found defects to the nearest whole percent, so 199 of 200 found read "100%". The other places rounded to the nearest value as well, with one or two decimals.

**After.** `foundText` stands beside `shareText` in `web/src/domain/resultDecision.ts:45`. It writes one decimal, rounded down, and "100%" only when every defect was found. Nothing found is "0%", and less than 0.1% is "0.1% 미만". 199 of 200 is 99.5%. The share of found and the share of missed defects on one page now add up to 100%: 35 of 62 found is 56.4%, and 27 of 62 missed is 43.6%.

It is used in every place of `web/` that writes such a share, except the sample data named below:

- **Result page of a detection or segmentation model:** photos and single defects (`web/src/messages.weak.ts:104` and `106`).
- **Pre-drawn boxes:** "불량 위치를 찾은 비율" (`web/src/domain/prelabel.ts:35`). `budgetRowText` in line 128 follows, although no page calls it.
- **Rotated-box model:** the columns "위치 적중" and "회전 IoU 0.5 재현율" (`web/src/screens/result/OrientedViews.tsx:14`). Their own rule is gone, and with it "99.9% 초과", which now reads 99.9%.
- **Training curves:** the line "재현율" (`web/src/screens/train/TrainingCurves.tsx:155`). The other scores in that chart keep their two decimals. A line of `CurveChart` can now have its own way of writing a value.

**Left in `web/`, because these are shares of right answers and not of found defects:**

- **Accuracy of a classification model** (`web/src/api/http/mapping.ts:558` and `569`): the nearest whole percent, so 199 of 200 right reads "100%". `ft-resultcounts-1` replaces both lines and writes "99% 초과" there. The sample data of the fake backend (`web/src/api/fake/results.ts`) has shares of found defects of the old kind; the same branch removes them.
- **Accuracy in the assistant** (`web/src/assistant/modelSummary.ts:114`): the nearest whole percent, but never "100%" with a wrong answer.
- **Accuracy of text reading** (`web/src/domain/reading.ts:178`): the nearest tenth, so 1,999 of 2,000 reads "100.0%".

**Tests.** `resultDecision.test.ts` checks every fraction up to 400: never above the true share, less than 0.1 points below it, the same text when only the ratio is known, and together with the missed share exactly 100%. New or changed cases are in `prelabel.test.ts` and `TrainingCurves.test.tsx`, and `web/e2e/contracts3.spec.ts` reads "(56.4%)" on the page.

**Seen** at 1366x768 and 1920x1080: the result page of a detection and of a segmentation model, and the table of a rotated-box model. The pre-drawn boxes and the curves were not looked at.

## Shares that the server writes

I only looked; nothing on the server was changed. No report, CSV or sentence of the current server (`backend/api/v2`) writes a share of found defects. They give found and missed defects as numbers. What comes near:

| Place | What it writes | Rounding |
| --- | --- | --- |
| `backend/api/v2/report_cover.py:81` (`percent`), used for "일치율" in line 782 and in `report_sorting.py:191` | share of rightly classified photos, in the report and its table files | nearest tenth, but "99.9% 초과" and "0.1% 미만" at the ends |
| `backend/api/v2/report_cover.py:1158` (`fmt_pct`), used in lines 1114 and 1115, and the chart texts of `paired` (line 1162) | accuracy of text reading | nearest tenth without a guard: 1,999 of 2,000 reads "100.0%" |
| `backend/api/routes_report.py:79` | every score of the older HTML report, among them the mean recall of a classification model | four decimals, nearest. The value is already rounded that way in `backend/engine/classification/metrics.py:83` and `102`, so 0.99996 reads "1.0000" |
| `backend/engine/zero_escape_analyzer.py:302` | recall in the answer of the older threshold search | four decimals, nearest |

These answers carry the exact ratio and leave the rounding to the page: `localization_gate.py:66`, `prelabel_metrics.py:55`, `oriented_metrics.py:60`, `training_curves.py:41`, `routes_model_comparisons.py:263`. The assistant's language model receives the two shares of the pre-drawn boxes as exact ratios (`backend/assistant/runtime.py:818`) and may round them in its own words. The CSV exports of verdicts, inspections and snapshots have no such share.

**Two possible rows:**

- **Text reading:** one guard for `fmt_pct`, the chart texts and `web/src/domain/reading.ts:178`. Eight waiting branches change `report_cover.py`.
- **The older screens in `src/renderer`:** `EvaluationStudio.tsx:1012` writes the recall of a class to the nearest tenth, line 555 writes scores with four decimals, and `ModelComparisonPanel.tsx:437` writes rates to the nearest tenth. The task named the code in `web/`, so I left them.

## At the merge, third round

The list "At the merge" above still holds. I repeated the trial merge with every waiting branch that exists (`fx-undokeys-1` and `fx-lowwindow-1` do not yet): no conflict in a file that this branch changes. `fx-evalsplit-1` changes the sentence that holds the share of found photos (`messages.weak.ts`), and git merges both changes. If `ft-resultcounts-1` or `ft-evalsheet-1` later write a share of found defects, `foundText` is the function for it.

## What ran in the third round

Hosted lane (GitHub Actions), both runs on `dbf5c17c1`:

| Run | What | Result |
| --- | --- | --- |
| 51429407459 | web: type check, lint, unit tests, build | passed (the lane prints no count) |
| 51431053377 | `web/e2e`: contracts3, result-decision, prelabel, oriented, training-curves, training-state, apply, work-layout, compare-photos | 60 passed, 1 failed |

The failure is `training-state.spec.ts :: 불량 위치 검출은 유형 선택과 학습 전에 필요한 것과 품질이 모자랄 때 하는 일을 말한다`, at the same line as in the second round (the start button at 1366x768, see there). I did not repeat it on the development server this round.

On the development server: the formatting check of the changed files, and the pictures. The pictures were taken before I moved two lines to avoid conflicts with `fx-evalinput-1` and `fx-evalsplit-1`; the texts on the pages are the same.

No backend test, no `web/e2e-http` or `web/e2e-team` spec, and neither whole suite was run, because no server file changed. No process of mine is left running, and my working copy on the development server was removed.

# What I looked at

A follow-up to S304, asked for by the examiner: the page for creating a project (`web/src/screens/StartScreen.tsx:975`), with "불량 위치 검출" chosen, as an administrator, at 1366x768 and 1920x1080. No code was changed.

The bundle ran on the development server with the fake backend. That backend knows only "approved" and "missing", so for the other two states I changed its answer in the server's copy. The change is not in the repository.

| State of the file | Line in the first box | Yellow notice above it |
| --- | --- | --- |
| approved | "승인된 파일 있음", normal colour | none |
| missing | "승인된 파일 없음", warning colour | "승인된 사전 학습 파일이 없습니다" |
| not the approved file | "설치된 파일이 승인 대상과 다름", warning colour | the same |
| there, but not approved | "파일은 있으나 승인 전", warning colour | the same |

**No fault.** In all four states, at both sizes, the state stays on one line and inside its box. That includes the longest one, which I also looked at with the assistant panel closed. The three boxes keep the same height, nothing is cut off, and the page does not scroll sideways. "프로젝트 만들기" stays visible above the notices.

At 1366x768 with the yellow notice, the boxes begin near the lower edge of the window right after the choice, so the state is read after scrolling. The new line adds one line of small text to the height of the boxes.

**Do the two notices repeat each other?**

- **File missing: yes.** The yellow notice says "승인된 사전 학습 파일이 없습니다", and the first box below it says "승인된 파일 없음". The line adds nothing here. The yellow notice also gives the consequence and the button.
- **The other two states: no.** Only the line says that a file is there and what is wrong with it. The yellow notice speaks as if there were no file and asks to register one, so it is the less exact of the two.

I left both as they are. If the repetition is to go, the line can be left out on this page when the file is missing; the start page of a training has to keep it.

Not looked at: the state "서버 설정에서 사용 안 함", and the page as a member without administrator rights.
