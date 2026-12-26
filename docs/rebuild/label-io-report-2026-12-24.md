# Report: labels out of the product and back in (branch `fx-labelio-1`, 2026-12-24)

Base: `d07536ddf`. This report is written for somebody who did not follow the work. It covers the import half of S252, and S262, S263, S264, S265, S276, S280 and S282. The whole backend suite was not run; section 9 lists what ran. **Section 11 is the second round**, after the examiner's return; sections 1, 3, 4, 5 and 8 are corrected where it changed them.

The new code is in two files: `backend/api/v2/label_pairing.py` (what an export says about its photos, how an import pairs with them, who labelled, which photos of the project may be labelled) and `web/src/screens/data/LabelImportReport.tsx` (the parts of the preview). The new sentences are in `web/src/messages.labelio.ts`. Test names without a file are in `backend/tests/test_v2_label_io_round_trip.py`.

## 1. What was decided, where it is, and what proves it

| Point | Where | Proved by |
| --- | --- | --- |
| **S252.** Every imported box carries `origin: "import"`, `importedBy`, `importedAt`, `importId`; every labelled photo carries `importOrigin` (who, when, receipt, format, and who confirmed it where it came from, when that account exists here). `createdBy` is filled only when the file names the author of the box at that place and the account exists here. The importer is never the author. | `label_exchange.py` `photo_labels`; `label_pairing.py` `box_authors`, `origin`, `accounts` | `test_round_trip_restores_places_authors_and_confirmed_empty_photos` (four cases) |
| **S252, counting.** The filter "확인한 사람" and its numbers leave out photos whose label came with an import and that nobody has confirmed here since. They have an entry of their own, "가져온 이름표". | `photo_tags.py` `VOUCHED`, `where`, `photo_facets` | the same test; `test_a_confirmation_by_hand_after_an_import_counts_for_the_person` |
| **S262.** With an export, a photo is found by its content first, then by its exported name, then by its original name. Without photos, the labels are paired with the photos of the project. The preview says which way was used. | `label_pairing.py` `own_records`, `pair`, `offer`, `settle` | the round trip test; `test_exchanged_names_follow_the_content`; `test_a_photo_changed_since_the_export_takes_no_label` |
| **S263.** The export writes `confirmedEmpty: true` for a photo confirmed without a defect. "As confirmed labels" restores it without a second tick; "as unconfirmed" leaves it unconfirmed and the preview says "확인된 불량 없음 n장은 미확인으로 가져옵니다." Only this record of ours restores a confirmation. A photo without marks in a file of another tool arrives unconfirmed unless the person ticks the choice that was there before. The preview says how many photos have no mark and what becomes of them. | `label_pairing.py` `exported`; `label_exchange.py` `plan` | the round trip test; `test_an_unopened_photo_and_another_tools_photo_without_marks_stay_unconfirmed` |
| **S264, S265.** Photos that are in the project already get the labels; no copy is made. A second copy needs its own choice. A photo that has a label, confirmed or not, keeps it, and the preview counts the two kinds separately. Replacing is off by default, and replacing a confirmed label needs a second choice. The marks of the file and the marks already there are never both left on one photo. | `label_exchange.py` `plan`, `run`, `attach_labels`; `label_pairing.py` `Stored`, `refusal`, `attach` | `test_an_export_into_its_own_project_adds_no_photo` (four cases), `test_labels_go_to_the_photos_of_a_registered_folder`, `test_new_and_existing_photos_in_one_import`, `test_a_label_already_there_stays_until_two_choices_replace_it`, `test_a_record_without_a_mark_takes_no_label_away`, `test_a_second_copy_needs_its_own_choice`, `test_classification_labels_move_the_photos_that_are_there` |
| **S265, names.** A name the project does not have is asked: a new kind, or the same as one of the project's kinds, which are shown beside it. The server refuses to store anything before every name has its answer (422 `label_names`). | `label_exchange.py` `plan`, `unanswered`; `web/src/domain/exchange.ts` | `test_unknown_names_are_asked_and_nothing_is_stored_before_the_answer` |
| **S276.** Every YOLO line that cannot be read is listed with file, line and what is wrong, the first 50 with the total. The person leaves those files (and their photos) out, or stops. The server refuses before that choice. | `label_exchange.py` `yolo_faults`, `load_rows`, `unanswered` | `test_every_faulty_yolo_line_is_listed_and_leaving_the_files_out_imports_the_others`, `test_the_list_of_faulty_lines_ends_at_fifty_with_the_total` |
| **S280.** The line that says that a preview or an import is running stays at the lower edge of the drawer, wherever the drawer is scrolled to. | `web/src/styles/data.css` `.exchange-progress` | `web/e2e-http/label-io.spec.ts`, second test; `web/e2e/exchange.spec.ts`, "진행 문장은…" |
| **S282.** In a classification project the list of registered folders says how many sub-folders each one has. A folder without any is marked and comes last. The new read route looks at one level only, at most 2,000 entries of each of at most 200 folders, and does not follow links. | `label_exchange.py` `label_import_folders`, `folder_contents`; `folderOptions` in `web/src/domain/exchange.ts` | `test_the_folder_list_says_which_folder_holds_folders`; unit test "분류의 등록 폴더는…"; `web/e2e/exchange.spec.ts`, "분류의 등록 폴더 목록은…" |
| What was right stays right: boxes over the edge are clipped and counted, boxes outside are listed, masks come back exactly. | unchanged code | `test_edges_outside_boxes_and_polygons_are_as_before`, `test_a_mask_comes_back_exactly_with_the_original_photo` |

The tests the task asked for: (a) the round trip test; (b) `test_an_export_into_its_own_project_adds_no_photo`; (c) `test_labels_go_to_the_photos_of_a_registered_folder`; (d) `test_unknown_names_…`; (e) `test_every_faulty_yolo_line_…`; (f) the last row above; the browser spec at 1366x768 is `web/e2e-http/label-io.spec.ts` (five tests against the real backend).

## 2. How "the same file" is decided

By the rule the product already has for duplicates (`duplicate_labels`): equal file bytes (SHA-256), or equal decoded pixels. For equal pixels two conditions were added, because here a place in the photo is stored: the size must be the same, and the stored file must have no turn mark (EXIF orientation). A turned file with the same pixels is shown differently, so a box would land at another place (`test_a_twin_with_a_turn_mark_is_not_the_same_photo`). The name never makes two photos the same.

- If the project holds the same photo more than once, the copy with the same photo id or name is taken. If that does not leave exactly one, the photo gets no label and is listed.
- If the files hold the same photo more than once and all copies have the same label, the first stands for all. If the labels differ, all copies are left out and listed.
- An export of an earlier version has no content hash. There the name and the size of the photo decide, as for a file of any other tool.

## 3. Behaviour chosen here, with the reason

- **The importer is not the author.** The pages that count a person's work must not count an import. Some other tools credit the importing person; that is why we do not.
- **The default of the interface changed** from `add` (a copy of every photo) to `attach`. A program that relied on copies must send `duplicatePolicy: "add"`.
- **Unknown names are asked only when the project has kinds.** In a project without any kind every name is new, and there is nothing to compare with.
- **A label file that cannot be read keeps its photo out as well.** Otherwise the photo would arrive as if nobody had labelled it.
- **A record without a mark takes a mark away in one case only:** when our own export says that the photo was confirmed as "불량 없음" (`confirmedEmpty`), the person imports as confirmed, and has chosen to replace labels (with the second choice where the label is confirmed). The preview gives these photos a line and a list of their own (`clearedPhotos`). An empty record of another tool never removes a mark, whatever is ticked. The first version of this report claimed this for every record; the code did not keep it.
- **What counts as a mark.** Boxes, mask pixels and the label of a classified photo; also a name that waits for an answer (`pendingLabel`, `importedImageLabels`), in every task, and a label that a second person sent back. Such photos are kept and counted as unconfirmed until the replace choice.
- **The tick "이 사진 n장을 모두 확인했으며 불량이 없습니다."** covers only files of other tools. A photo that our own export calls unconfirmed is not in the tick or its number; the preview says that it stays unconfirmed (`unconfirmedEmpty`).
- **What was unconfirmed in the export stays unconfirmed**, also with "as confirmed labels" (`sourceUnconfirmed` in the preview).
- **Who may label an existing photo through an import** did not change: the person who added it, a manager or an administrator. Photos under another person's review, proposals that wait for an answer, photos held for the field check, and photos waiting for an expert are not touched. Since the third round (section 12) the same holds in every task for a defect that a model missed and that the file would take away, and for a photo whose label waits for a second person. The preview lists them with the reason.
- **An imported confirmation has no time.** `reviewedBy` names the person who imported "as confirmed", because the two-person check needs a first person. `reviewedAt` stays empty, and that is how a reader can tell the two apart.
- **An export now holds account names and content hashes** (`reviewedBy`, `reviewedAt`, `boxAuthors`, `sha256` in `photos.json` and in the image records of the COCO file). The export drawer says so. Somebody who hands an export to another company hands over these names too.

## 4. Who reads the author fields, and what an empty author does

| Reader | With an empty author or an imported confirmation |
| --- | --- |
| `routes._photo_view` (`boxAuthors`) | Lists only boxes that have `createdBy`. An imported box without an author is not listed. |
| `label_quality.py` line 499 (work per person) | **Still counts an imported confirmation for the importer**, because it counts every `reviewedBy`. It needs: skip a photo that has `labelSource` and no `reviewedAt`. This is S193, another worker's file, and was not changed. |
| `label_quality.py` lines 409 and 529 (time of the first confirmation) | No time is found; the existing fallback is used. |
| `review_queue.py` 312 and `second` (two-person check) | The importer is the first person of an imported confirmation. The check is offered to another person and never to the importer. This is wanted: somebody other than the importer looks at it. |
| `field_learning.py` 363 (confirmed field photos since the last training) | Only photos that came from the field are counted. An imported confirmation has no time, so it is not "after" the last training and is not counted. In a project without a trained model there is no such time, and it counts as confirmed. |
| `photo_tags.py` (filter and numbers) | Changed here, see section 1. |
| `routes.py` 2184 and `report_tables.py` 127 ("학습 데이터 검토자" of the model report) | **Still counts the importer** as a reviewer of the training data. It needs the same rule as `label_quality.py` 499: skip a photo that has `labelSource` and no `reviewedAt`. Not changed here. |
| `prelabel.py`, `smartlabel.py`, `label_drafts.py`, `segmentation.py` | Only write or clear the fields. |

The waiting branch `ft-labelask-1` brings further readers (`label_requests.py`, `missed_evidence.py`). They need the same rule.

## 5. At the merge

I tried the merge with sixteen waiting branches, without writing anything. **Only the two generated files conflict** (`src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts`). Do not merge them by hand: run `python scripts/generate_api_types.py` and `python scripts/generate_web_api_types.py` on the merged tree.

| File | What changed (line numbers of the base) | Waiting branches that change the same file |
| --- | --- | --- |
| `backend/api/v2/access.py` | one line after 540 | most of them; `fx-startfolders-1` after 636 |
| `backend/api/v2/label_exchange.py` | after 34, 39; 48–78 (options and preview); 421, 447, 491 (faulty lines); 582–594 (`photo_labels`); 643–696 (`attachment_targets` is gone, `attach_labels` is new); 697–870 (`plan`); after 887 (`unanswered`); 925–965 (`run`); the folder route before `require_label_task` | `rc-astra-1` (17–31, 106–108, 151–154), `rc-admin-1` (218–221, 488, 918–919), `fx-startfolders-1` (one line near the end of `execute`) |
| `backend/api/v2/label_export.py` | 17 (import), 96 (record) | `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1` |
| `backend/api/v2/photo_tags.py` | after 242; 252; 534; 556 | `rc-astra-1` (690, 943) |
| `backend/assistant/approval_labels.py` | two lines after 33 | `rc-astra-1`, `rc-guard-1`, `fx-secondcheck-1`, `ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1` |
| `backend/assistant/label_preview.py` | 66; 73–93 (the numbers) | nobody |
| `backend/api/v2/routes.py` | two lines after 2404 (`_job_state_view`) | nearest: 2330 (`ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1`) and 2497 (`rc-astra-1`; the coordinator's note says 2470) |
| `web/src/assistant/approvalPreview.ts` | 373 | `rc-astra-1` (346) |
| `web/src/assistant/describe.ts` | 342 | `rc-astra-1` (303, 401), `au-copy-1` (247) |
| `web/src/assistant/labelPreview.ts` and its test, `backend/tests/test_assistant_data_boundary.py` | several places | nobody |
| `backend/tests/test_api_v2_label_exchange.py` | 70 | `rc-admin-1` (at the end) |
| `backend/tests/test_v2_label_import_duplicates.py` | expectations changed by the decisions | nobody |
| `docs/rebuild/api-v2.md` | 723, 727, 729, 731, 733 | many, none of these lines |
| `docs/manual/labelling-guide.md` | a section without a number after section 8, so that section 9 keeps its number and its line | `ft-labelask-1`, `au-manual-b`, `fx-classboard-1`, `fx-secondlabel-1` |
| `web/src/api/exchange.ts` | after 30; after 58 | `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1` (49), `ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1` (44) |
| `web/src/api/http/siteHttp.ts` | after 62; after 96 | `rc-admin-1`, `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `ft-resultcounts-1`, `ft-labelask-1`, `fx-startfolders-1`, `fx-classboard-1`, `fx-secondlabel-1` |
| `web/src/screens/data/LabelExchange.tsx` | imports after 43; state 84–186; 250–260; 360–368; 441; 459; 478–527 (the choices moved to `LabelImportReport.tsx`); 546–571; 606–672; 712–744; 772; 822; 847 | `ft-labelask-1`, `fx-classboard-1`, `fx-secondlabel-1` (41, 783), `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1` (867) |
| `web/src/styles/data.css` | at the end | `fx-classboard-1` |
| `web/e2e-http/photo-import-checks.spec.ts` | 473–491, 583–588 | `au-copy-1` (298, 350, 580) |
| `web/src/api/siteHooks.ts`, `web/src/domain/exchange.ts` and its test, `web/src/api/fake/exchange.ts`, `web/src/api/http/exchangeHttp.test.ts`, `web/e2e/exchange.spec.ts` | several places | nobody |

Not visible as a conflict, but to be read together:

- **`fx-startfolders-1`, `inspection_folders.record_import`** (read at `a4c776c90`, where it asks only whether photos were added). The call moves out of `execute`, but **not to the line after `routes._import` in `run`: there it would wait for itself.** The registry of folders is opened with `begin immediate`. `inspect_folder` and `start_watch` hold it while `start` takes the project lock (`model_manifests.pin`, `stage_run`). `run` holds the project lock. An import and the start of a folder inspection in the same project would then each hold what the other needs, until SQLite gives up after 30 seconds; `record_import` catches that error, so the folder would stay unrecorded without a word to anybody. I read this in the code; I did not run it.
  - **Where it belongs on this head:** in `from_folder` of `import_labels_folder`, inside `with server_entries(...)`, around the call: `try: return run(...)` / `finally: inspection_folders.record_import(request, project, body, jid)`. No `await` is needed, because `from_folder` already runs in a worker thread. Drop the `try`/`finally` in `execute`; its argument `folder_request` stays for the claim.
  - **What it may rely on there:** the project lock is released; the folder is still open; the job is committed with `added` when photos were stored, also after `label_import_incomplete` and after an error that comes behind the commit inside `routes._import`; for a preview or an import that stored nothing `job_entry` finds no job or no `added`, and nothing is recorded. An upload and the assistant's staged files never come this way.
  - **What it may not rely on yet:** the claim of the folder after a half-stored import. `attach_after_import` calls `receiving.finish(project, jid, True)`, which ends the claim before `from_folder` returns; an administrator could rename or remove the folder in between. Move that call into `execute`: `receiving.finish(project, jid, getattr(exc, "code", None) == "label_import_incomplete")` in its `except`, and delete the line in `attach_after_import`. The test `test_a_failure_between_the_two_halves_says_what_is_stored_and_the_same_files_finish_it` watches the job after it.
  - A test to add there: a folder import whose second half fails marks the folder, and the repeated import, which adds nothing, takes nothing back.
- **The sentence "가져온 사람이 표시하거나 확인한 작업으로는 세지 않습니다."** (drawer, guide, section 6) is true only when `label_quality.py` 499 and `routes.py` 2184 skip an imported confirmation. Both go to the second half of `fx-secondlabel-1` (S193). **Ship the three together.**
- **`backend/tests/test_crosscheck_labelask_2026_12_22.py`** is changed here in one test (`test_exchange_cannot_attach_over_confirmed_defect`, section 12). `ft-labelask-1` and `fx-classboard-1` hold the file as it was, `fx-secondlabel-1` changes three other lines of it (a note with `agree`). Keep the new expectation of this branch: the old one is red as soon as the import of this branch is there.
- **An export without account names** is a row of its own (S315, second half).
- **A refused import card still draws its approve button, greyed out.** `RunTimeline.tsx` does this for every request that cannot be approved, and three waiting branches change that file. To remove the button there: draw it only when `!warning`.
- **When an import started by the assistant stops half way,** its page says only "요청을 수행할 수 없어 멈췄습니다". A line in `RunTimeline.tsx` alone does not help, because the code of the answer does not reach the page. Needed together (`RunTimeline.tsx` is changed by `rc-astra-1`, `rc-guard-1` and `fx-secondcheck-1`):
  1. `backend/assistant/runtime.py`, beside `STALE_LABEL_PREVIEW` (1139): an answer 500 with the code `label_import_incomplete` is rejected with a sentence of its own, and beside 2024 that sentence sets `extra["reason"] = "label_import_incomplete"`;
  2. `RunTimeline.tsx` 892: `else if (last?.code === 'label_import_incomplete') key = 'labelImportIncomplete';`
  3. the words, beside `labelPreviewChanged`: title "이미 있는 사진의 이름표를 저장하지 못했습니다", body "새 사진은 추가했습니다. 같은 자료로 새로 요청해 미리보기부터 다시 실행하면 나머지 이름표를 저장합니다. 이미 추가한 사진은 다시 추가하지 않습니다."

The sentences `duplicate*`, `attached` and `appliedAgain` of `web/src/messages.site.ts` are partly unused now; that file was closed to me.

## 6. For the update notes

> 이름표 가져오기가 바뀌었습니다. 이 프로그램에서 내보낸 이름표를 원래 사진과 함께, 또는 이름표만 다시 가져올 수 있고, 불량 없음 확인도 함께 돌아옵니다. 프로젝트에 이미 있는 사진은 복사하지 않고 이름표를 넣으며, 이미 이름표가 있는 사진은 직접 고르지 않으면 바꾸지 않습니다. 사람별 작업 수에 가져온 이름표가 섞이지 않도록, 가져온 사람을 이름표의 작성자로 기록하지 않습니다. 프로젝트에 없는 이름과 읽을 수 없는 줄은 저장하기 전에 묻습니다. API로 가져오는 프로그램에서 같은 사진을 하나 더 추가하려면 `duplicatePolicy: "add"`를 보내야 합니다.

## 7. An installation that imported labels before

Stored records are not rewritten.

- Boxes imported before have no origin and no author. They look like boxes drawn by hand before authors were kept.
- Photos imported before as confirmed have the importer in `reviewedBy` and no time. The filter "확인한 사람" now shows them under "가져온 이름표" and no longer under the importer.
- Photos that got their labels through the earlier "기존 사진에 이름표만 추가" have a time as well. They still count for the importer; nothing in the record tells them apart.
- An export made before this version can be imported by name and size. It does not say which photos were confirmed without a defect, so those need the tick as before.

## 8. Left for later

- **Boxes drawn by hand carry no author at all.** Only accepted proposals write `createdBy`. An export can therefore name the person who confirmed the photo (kept as `importOrigin.sourceReviewer`), but not who drew most boxes. This needs `routes.py`, which was closed.
- **The screens do not show the origin** of a box or photo; `routes._photo_view` would have to return it.
- **A box that a person moves keeps its `createdBy` and `origin`** (`detection.update` keeps the fields of the box). This was so for accepted proposals before.
- **The work count per person** needs the rule in section 4 (S193).
- **Merging two kinds that exist already** is not part of this. It needs: one choice of the kind that stays, a count of the photos and boxes concerned, a refusal while a training or an inspection runs, the definition of the kind that goes, and a way back.
- **The registered folder list** is asked anew each time the drawer opens. With 200 folders on a slow network drive this can take a while; the list shows the plain names until the answer comes.

## 9. What ran, and where

**The whole backend suite was not run.** Nothing was run on the Mac. The code commits are `3ed3211bb` and `54aced379`; the second one changes only the web screens, one browser spec and two documents, so a backend run of the first holds for both.

| What | Where | Result |
| --- | --- | --- |
| 28 backend test files: every file that names a changed module or route, and the route, access and report tests (list below) | hosted run 51416678407, on `3ed3211bb` | 1,779 passed, 5 skipped, 1 expected failure, **1 failed** (see below) |
| `test_v2_label_io_round_trip.py` | development server, on `54aced379` | 26 passed |
| Type check, lint, formatting, all web unit tests | development server, on `54aced379` | clean; 2,053 passed |
| The same with the build | hosted run 51422657736, on `54aced379` | passed |
| `label-io`, `exchange`, `photo-import-checks` against the real backend (`web/e2e-http`) | development server, on `54aced379` | 28 passed |
| `apply` against the real backend | development server, on `54aced379` | 2 passed |
| `exchange`, `oriented`, `editor-input`, `today`, `help-report`, `contracts3-capture` with the fake backend (`web/e2e`) | development server and hosted run 51420285160, on `54aced379` | 57 passed and 4 skipped in both; the 4 are the picture cases, which run only on request |
| `label-quality`, `photo-work` against a team server (`web/e2e-team`) | hosted run 51421219228, on `54aced379` | 10 passed |
| Both generators with `--check` | development server, on `54aced379` | current |

The failed case is `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`. It installs the service with a self-signed certificate and touches nothing of this branch. It fails on hosted machines for an earlier base (`b7b1ccc33`) as well; the presumed cause, noted there, is a host name too long for the certificate. On the development server it passes with this branch.

One earlier run had nine failures in `exchange`, `editor-input` and `oriented` (fake backend). It ran beside a backend suite of mine. Alone on the development server, and on the hosted machines, all of them pass.

The browser spec found one real defect during the work: "새 종류" stored a name with a space as it is displayed, with a middle dot. It is fixed in `54aced379`, and the spec covers it.

The backend files of the hosted run: `test_acceptance_admission`, `test_acceptance_route_matrix`, `test_access_review`, `test_admin_folder_labels`, `test_api_v2_detection`, `test_api_v2_label_exchange`, `test_api_v2_reports`, `test_api_v2_segmentation`, `test_assistant_data_boundary`, `test_assistant_prelabel_preview`, `test_assistant_registered_labels`, `test_assistant_write_values`, `test_crosscheck_allowed_folders_2026_12_20`, `test_crosscheck_astra_fix_2026_12_20`, `test_crosscheck_fixes`, `test_crosscheck_verdict_round5_2026_12_22`, `test_label_format_audit_2026_12_19`, `test_new_user_access`, `test_project_roles`, `test_review_astra_walk_2026_12_19`, `test_review_upgrade`, `test_v2_label_import_duplicates`, `test_v2_label_import_matching`, `test_v2_label_io_round_trip`, `test_v2_model_kinds`, `test_v2_oriented`, `test_v2_photo_organize`, `test_waiting_pass_outputs_2026_12_22`.

## 10. What I looked at

On the development server, with the real backend and drawn test pictures, at 1366x768 and 1920x1080:

- the export of a detection and of a classification project;
- the own export back into its project (COCO and YOLO): four photos already there, two confirmed and one unconfirmed label kept, the import button off;
- both replace choices;
- an export with its original photos into a new project, as confirmed and as unconfirmed;
- the list of faulty lines with its two buttons, and the unknown names with their choices;
- the progress line at the lower edge of the drawer;
- a classification import that moves existing photos to their kinds, and the list of registered folders.

I corrected four things after looking: a photo confirmed without a defect was also listed as a photo without a label; the result was shown before the names were answered; the sentence about joining kinds appeared for equal names; the number column wrapped. I did not take pictures again after these last corrections; the browser specs ran again on them. The segmentation import was tested but not looked at (looked at in the second round, section 11).

## 11. Second round

The examiner returned `884f26abb`. The direction: an import must never take a defect away from a photo, or confirm a photo as 불량 없음, without a person having chosen exactly that. The code commits are `7679fe2e5` (server, points 1, 2, 3, 5, 6), `bdab21aa8` (assistant, point 4) and `c963bceb5` (drawer, points 2, 5, 7). Test names without a file are in `test_v2_label_io_round_trip.py`.

| Point | What the product does now | Commit | Proved by |
| --- | --- | --- | --- |
| **1. A waiting name is a mark** | `has_marks` counts `pendingLabel` and `importedImageLabels` in every task. The photo is kept, counted under 미확인, and changed only by the replace choice. I added one case of the same kind: a label that a second person sent back also counts. | `7679fe2e5` | `test_a_waiting_name_is_a_mark_until_a_person_chooses_to_replace_it` (six cases, through the route; brings the removed assertion back), `test_an_own_confirmation_leaves_a_waiting_name_and_a_label_sent_back` |
| **2a. Our own "not confirmed"** | Stays unconfirmed, is outside the tick and its number, and the preview says "내보낼 때 확인하지 않았던 사진이어서 미확인으로 둡니다." | `7679fe2e5`, `c963bceb5` | `test_the_tick_confirms_no_photo_that_our_export_says_nobody_confirmed`; `web/e2e-http/label-io.spec.ts`, sixth test |
| **2b. An empty record of another tool** | Deletes no mark, with every choice on. | `7679fe2e5` | `test_another_tools_empty_record_deletes_no_mark_whatever_is_ticked` |
| **2c. Our own "불량 없음"** | Replaces marks only by the replace choice, and the second choice for a confirmed label. The preview and the result say for how many photos the marks go. | `7679fe2e5`, `c963bceb5` | `test_an_own_confirmation_deletes_marks_only_by_choice_and_the_preview_counts_it`; the same browser test |
| **3. Protections through the route** | No change in the product. | `7679fe2e5` | `test_a_protected_photo_keeps_its_label_with_every_choice_on` (`claimed`, `not_yours`, `proposal`, `holdout`, `expert`, `missed_defect`), `test_two_records_for_one_photo_label_nothing_and_are_listed` (`ambiguousPhotos`) |
| **4. The assistant** | Card and receipt give the photos that get labels, new, kept, replaced, replaced although confirmed, and those whose marks are deleted. Unknown names and faulty lines are **refused on the card** with the sentence that sends the person to 이름표 가져오기; I did not rebuild the questions in the card. The same holds when there is nothing to import. | `bdab21aa8` | `test_assistant_data_boundary.py::test_card_and_receipt_count_the_photos_that_were_there`; `web/src/assistant/labelPreview.test.ts` (one case for names, one for faulty lines, three for the numbers) |
| **5. A failure between the two halves** | The answer (500 `label_import_incomplete`) and the job (`error`) say the same sentence: "새 사진 n장은 추가했지만 이미 있는 사진 m장의 이름표는 저장하지 못했으니, 같은 자료로 미리보기부터 다시 실행해 나머지를 저장하십시오." The job also lists the photos (`import.skipped`, reason `labels_not_stored`), so the drawer says it even when the connection was cut. | `7679fe2e5`, `c963bceb5` | `test_a_failure_between_the_two_halves_says_what_is_stored_and_the_same_files_finish_it` (answer, `GET jobs/{id}`, the repeated import, no photo twice, the numbers of the second preview); browser spec, last two cases |
| **6. Evaluation photos** | No change in the product; see below. | `7679fe2e5` | `test_an_import_onto_an_evaluation_photo_outdates_the_evaluation_as_a_change_by_hand` |
| **7. The names table** | The first column is as wide as its longest word, up to 15rem. Only a single word longer than that is divided. | `c963bceb5` | the look |

**Why not one commit for both halves (point 5).** The photos are stored by `routes._import`, which commits by itself and which many waiting branches change; for classification, attaching also moves files with a journal. One commit would mean rebuilding both. One gap stays: if the server stops in the moment between the commit of the photos and the note in the job, the job does not say what is missing. The repeated import finishes it all the same.

**The three small edits** in `routes.py`, `approvalPreview.ts` and `describe.ts` were allowed by the coordinator. One condition is met only in effect: the refused card "has no approve button". The button is drawn greyed out and cannot be pressed (the tests check this); see section 5.

### Changed expectations, old and new

| Test | Old | New | Decision |
| --- | --- | --- | --- |
| `test_v2_label_import_duplicates.py`, protections | `assert not targets(dict(photo, pendingLabel="scratch"))` | first round: removed, **without a word in this report**. Now: the photo is in `keptUnconfirmed` and unchanged, through the route | point 1 |
| the same test | `assert not targets(dict(photo, split="test"))` | `assert refusal(dict(photo, split="test")) is None`: an import may label a photo of the test part, as a person can by hand | S264; next section |
| the same file, the same files imported again | 409 at the preview | a preview with 0 attached, 0 new, 2 `keptConfirmed`; 409 `duplicates_only` when applied | S264, S265 |
| the same file, four cases of files that match several photos or none | 409 | counts of attached, new and repeated photos: (1,0,0), (2,0,0), (1,0,1), (1,1,0) | S264 |
| the same file, first test | `not report["canAttach"]` | `report["canAttach"]`: one of the photos is in the project without a label | S264 |
| the same file, protections | `attachment_targets` returned no photo | `refusal` returns the reason (`not_yours`, `proposal`, `expert`, `holdout`, `claimed`, `unreadable`); equally strict | S264 |
| `test_api_v2_label_exchange.py` 70 | no policy sent | sends `duplicatePolicy="add"` | S265, new default |
| `web/e2e-http/photo-import-checks.spec.ts` | 12장 | 9장: three records without a mark change nothing | S263 |
| `web/e2e/exchange.spec.ts` | default "중복 사진 건너뛰기"; 7장/1장 | default "이미 있는 사진에 이름표 넣기"; 1장/7장 | S265 |
| `test_v2_label_io_round_trip.py`, round trip (second round) | the photo exported as unconfirmed is in `emptyRecords` | it is in `unconfirmedEmpty`, and `emptyRecords` is empty | point 2a |
| `test_assistant_data_boundary.py`, three tests (second round) | the exact set of eight numbers | the same eight and the new ones | point 4 |
| `web/src/assistant/labelPreview.test.ts` (second round) | `missingPreview` compared as a constant | compared with the same sentence written out | point 4; the text did not change |

### An evaluation photo that gets another label

The product learns it from the photos, not from the import. `model_manifests.changes` compares every stored photo with the inputs that were frozen when the model was trained and measured. The project page, the answer of each edit and the answer of an import show the result (`inputChanges`), and the model report has the row "데이터 변경 · 있음". **Models without frozen inputs are outside this comparison**: `model_manifests.changes` skips them, so the project page says nothing about them, after an edit by hand and after an import alike. For detection and segmentation `detection.signature` still marks their results as `stale`, in the results and in the model report. For such a classification model it is the engine's own check of the data that notices the change, not the revision of the photo. The test changes the label of a test photo once by hand and once by an import, and finds the same photo, the same kind of change and the same count in both. It covers a model with frozen inputs only.

### What ran in the second round

Everything below ran on `c963bceb5`, the last commit with code; this report is the only thing after it. The whole backend suite was not run. Nothing was run on the Mac.

| What | Where | Result |
| --- | --- | --- |
| 34 backend test files: the 28 of section 9, every other file that names the import or export of labels, and the files for frozen model inputs, training options, label quality, field learning, the job routes and the review guard | hosted run 51437364974 | 1,951 passed, 11 skipped, 1 expected failure, **1 failed**: `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`, which fails on hosted machines for every branch (section 9) |
| Type check, lint, all web unit tests, build | hosted run 51440553626 | passed |
| `label-io`, `exchange`, `photo-import-checks` against the real backend | hosted run 51441053366 | 31 passed |
| `exchange`, `oriented`, `editor-input`, `today`, `help-report`, `assistant-local`, `crosscheck-review-guard` with the fake backend | hosted run 51442106565 | 70 passed |
| `label-quality`, `photo-work` against a team server | hosted run 51442814634 | 10 passed |

Before the commits, on the development server with the same code: `test_v2_label_io_round_trip.py` 47 passed, `label-io.spec.ts` 8 passed, both generators current with `--check`.

The trial merge was repeated with the sixteen branches of section 5 and with `main`. The three small edits and the other changes of this round add no conflict: in the files of this branch only the two generated files conflict.

### What I looked at in the second round

On the development server, with the real backend and drawn pictures, at 1366x768 and 1920x1080, after the last change to the code:

- a segmentation import from another tool: names to choose, answered names, the result, the board; one name of 22 characters without a space stays in one piece;
- the own segmentation export back: labels kept, then both replace choices, the line and the list of the photo whose marks are deleted, the line of the photos that were not confirmed when exported, and the result;
- a classified project whose photos wait for an answer: four kept, the import button off;
- the assistant's card that can be approved, the refused one and the receipt. These three were drawn with made-up numbers, not by a run of the assistant.

## 12. Third round

The examiner accepted `4a351d593` and asked for one seam, one look and corrections of this report.

**The merge.** `46d7f3524` merges `ft-labelask-1` at `665c57706`. Two files conflicted, both generated: `src/renderer/services/generated/apiTypes.ts` and `web/src/api/generated.ts`. Both generators ran on the merged tree on the development server, their result is committed, and `--check` finds nothing to change. No conflict was resolved by hand.

### Point 1: an import does not pass by the second person

Commit `f878c656f`. The old call `routes.missed_corrections` no longer exists on the merged tree.

| What | Where |
| --- | --- |
| A photo whose label waits for a second person is protected with the reason `label_request` | `label_exchange.plan` |
| A photo whose recorded miss the file would take away is protected with the reason `missed_defect`, in all three tasks, whatever is ticked | `label_pairing.takes_a_miss_away`, called by `plan`; the rule is `label_requests.refuse_missed_to_good` of `ft-labelask-1`, the one an edit by hand meets |
| The numbers of the preview (kinds, replaced, cleared, confirmed) no longer count such a photo | `leave` in `plan` |
| The sentences | `protectedReason` in `web/src/messages.labelio.ts`; guide and `api-v2.md` say the same |

- `missed_defect`: "모델이 찾지 못한 불량이어서 가져오기로 바꾸지 않습니다. ‘결과 확인’의 이 사진에서 ‘확인 요청’에 사유를 적으십시오. 다른 사람이 확정하면 바뀝니다."
- `label_request`: "이름표 확인 요청이 확인 대기입니다. 확정되거나 요청을 취소한 뒤에 가져오십시오." It has a reason of its own, because a request can also be made for a photo that no model missed.

Decided here:

- **The file is judged as if it were confirmed.** The rule of an edit by hand looks only at confirmed labels. An import "as unconfirmed" would otherwise take the defect away, and one press on 확인 would finish it.
- **The same defect drawn again at its place is allowed**, as by hand. Only a file that empties the photo, calls it good or puts the marks elsewhere is refused.
- **A request that is outdated or cannot be read does not protect the photo.** That is the rule of `ft-labelask-1`; a recorded miss protects it all the same.
- The import opens, answers and closes no request.

Tests, through the route, in `test_v2_label_io_round_trip.py`: `test_no_import_passes_by_the_second_person` (three tasks, each with a recorded miss and with an open request; the tick and both replace choices on; label, miss and request unchanged, the photo in `protectedPhotos`, another photo of the same file changed) and `test_a_miss_stays_when_its_marks_are_gone_or_the_file_has_them_elsewhere`. With the rule taken out in a scratch copy all seven fail. A classification import with confirmed labels onto existing photos is `test_classification_labels_move_the_photos_that_are_there`.

Changed expectations of this round:

| Test | Old | New | Reason |
| --- | --- | --- | --- |
| `test_crosscheck_labelask_2026_12_22.py::test_exchange_cannot_attach_over_confirmed_defect` (from `ft-labelask-1`; changed with the coordinator's word) | `assert refused(reply, "preview_changed")` at the preview | the preview answers 200 with `attachedPhotos` 0, `newPhotos` 0 and `keptConfirmed` `["part.png"]`; applied with its `previewToken`: `assert refused(applied, "duplicates_only")`. The last line, the photo is unchanged, stays | S264, S265: a file whose photos are all labelled already gets a preview that says so |
| `test_v2_label_io_round_trip.py::test_a_failure_between_the_two_halves_says_what_is_stored_and_the_same_files_finish_it` | the job's `import` has `added` and `skipped` | and `recordedDefects: 0` | the key comes with the merge |

### Point 2: the drawer after a half-stored import

A scratch copy on the development server failed once between the two halves; the copy is deleted and nothing of it was committed. Real backend, a detection project with five photos: two without a label, one confirmed, one with an open request, one with a recorded miss. The folder held these five and two new ones, with both replace choices on. At 1366x768 and 1920x1080, each once with the answer of the server and once with the connection cut. The words were the same in all four.

| Step | What the drawer says |
| --- | --- |
| Preview | "이름표를 넣을 기존 사진 3장 · 새로 추가할 사진 2장", "이름표를 바꿀 사진 1장 (그중 확인한 사진 1장)", "이름표를 넣을 수 없는 기존 사진 2장" with the two sentences above |
| After the failure | In red, above the buttons and in view without scrolling: "새 사진 2장은 추가했지만 이미 있는 사진 3장의 이름표는 저장하지 못했으니, 같은 자료로 미리보기부터 다시 실행해 나머지를 저장하십시오." 다시 미리보기 is the blue button, 가져오기 is off. The line "아직 등록하지 않았습니다" and the lists of the preview are gone; the chosen folder and choices stay |
| 다시 미리보기, same files | "이 프로젝트에 이미 있는 사진 7장", "이름표를 넣을 기존 사진 5장 · 새로 추가할 사진 0장", "이름표를 바꿀 사진 3장 (그중 확인한 사진 3장)", the same two protected photos; the button reads 이름표만 가져오기 |
| Result | "기존 사진 5장에 이름표를 저장했습니다. 새로 추가한 사진은 없습니다.", "이름표를 바꾼 사진 3장 (그중 확인한 사진 3장)" |

Seven photos are stored, none twice. The two protected ones kept their marks. **Nothing is cut** in either size: I looked at the pictures, and a script that compares every element with its box found only the hidden heading for screen readers. No code was changed for this point.

Seen, and left as it is: with both replace choices on, the repeated import counts the two photos of the first half under "이름표를 바꿀 사진", although the file holds the marks they already have. They are stored again with the same marks. Without the choices they are kept.

### Points 3 and 4

The two sentences are corrected in section 11, "An evaluation photo that gets another label". The notes for `record_import` and for the assistant's page are in section 5. Two findings there differ from the direction: the line directly after `routes._import` would reverse the order of two locks, and the assistant's page needs a line in `runtime.py` as well.

### The trial merge

Repeated with every branch that had a commit in the last three days. Besides the generated files there are conflicts in `docs/rebuild/api-v2.md`, `backend/api/v2/access.py`, `backend/api/v2/routes.py`, `backend/api/v2/label_export.py` and `docs/manual/labelling-guide.md`. I opened those with `int-rehearsal-1`, `rc-guard-1`, `fx-secondcheck-1`, `ds-driftgate-1`, `fx-evalinput-1` and `rc-explain-1`: every passage comes from `ft-labelask-1` or from the older base of this branch, none from a line written here.

### What ran in the third round

The whole backend suite was not run. Nothing was run on the Mac. The product code is that of `f878c656f` in every run; after it only one test and this report changed.

| What | Where | Result |
| --- | --- | --- |
| 38 backend test files: the 34 of the second round, `test_label_requests`, `test_missed_evidence`, `test_crosscheck_labelask_2026_12_22`, `test_assistant_photo_edits` | hosted run 51448362774 on `f878c656f` | 2,155 passed, 11 skipped, 1 expected failure, **2 failed**: `backend/tests/test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair` (fails on hosted machines for every branch, section 9) and `backend/tests/test_crosscheck_labelask_2026_12_22.py::test_exchange_cannot_attach_over_confirmed_defect` (the old expectation, changed in `7b0b185f1`) |
| `test_crosscheck_labelask_2026_12_22` and `test_v2_label_io_round_trip` again, with the changed expectation | hosted run 51461963083 on `ea1f99f0f` | 96 passed, 0 failed, 0 errors, 0 expected failures, 0 skipped |
| Type check, lint, all web unit tests, build | hosted run 51453566265 on `9f2e8d1e3` | passed |
| `label-io`, `exchange`, `photo-import-checks`, `label-confirmation` against the real backend | hosted run 51455278580 on `ea1f99f0f` | 32 passed |
| `exchange`, `label-confirmation` with the fake backend | hosted run 51458244361 on `ea1f99f0f` | 10 passed |
| `label-confirmation`, `label-quality` against a team server | hosted run 51460065913 on `ea1f99f0f` | 2 passed |

Every process started for this round has ended, and the checkout on the development server is removed.
