# Report: labels out of the product and back in (branch `fx-labelio-1`, 2026-12-24)

Base: `d07536ddf`. This report is written for somebody who did not follow the work. It covers the import half of S252, and S262, S263, S264, S265, S276, S280 and S282. The whole backend suite was not run; section 9 lists what ran.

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
- **A record without a mark never removes a label**, also with both replace choices, unless it is a confirmation of "불량 없음" that the person imports as confirmed.
- **What was unconfirmed in the export stays unconfirmed**, also with "as confirmed labels" (`sourceUnconfirmed` in the preview).
- **Who may label an existing photo through an import** did not change: the person who added it, a manager or an administrator. Photos under another person's review, proposals that wait for an answer, photos held for the field check, photos waiting for an expert, and a defect that a model missed and that would become good are not touched. The preview lists them with the reason.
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
| `routes.py` 2184 and `report_tables.py` 127 ("학습 데이터 검토자") | Names the importer among the reviewers of the training data. That person did vouch for the labels. Whether the report should say "가져온 이름표" instead is left for later. |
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
| `backend/assistant/label_preview.py` | 66 | nobody |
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

One seam to look at: `fx-startfolders-1` adds its line at the end of a successful import. An import into existing photos ends in the same place, so the line also runs when no photo was added. The sentences `duplicate*`, `attached` and `appliedAgain` of `web/src/messages.site.ts` are partly unused now; that file was closed to me.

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

I corrected four things after looking: a photo confirmed without a defect was also listed as a photo without a label; the result was shown before the names were answered; the sentence about joining kinds appeared for equal names; the number column wrapped. I did not take pictures again after these last corrections; the browser specs ran again on them. The segmentation import was tested but not looked at.
