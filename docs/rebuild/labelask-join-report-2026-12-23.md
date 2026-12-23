# Joining the label confirmation branch with the verdict branch (2026-12-23)

Merge commit `3fcfa6a17` joins `99eb857f0` (this branch) with `112d56bf6` (the joined verdict branch). The feature itself is described in `ft-labelask-1-2026-12-22.md`.

## 1. Conflicts

One file had text conflicts, in three places.

| Place in `backend/api/v2/review_queue.py` | Kept | Rule |
| --- | --- | --- |
| imports | both | - |
| the models `LabelCorrection` (here) and `Disagreement` (joined) | both | - |
| `entries.second`, who may be asked for a second check | the joined signature and its present setting (`review_claims.percent`, off or every pass), with this branch's `review_claims.may_confirm` as the test of the second person | C3 for the setting; the stricter side for the person |

Generated files were taken from the joined side and made again: `web/src/api/generated.ts`, `src/renderer/services/generated/apiTypes.ts`, `docs/rebuild/assistant-coverage.md`. The coverage table was behind the code on both sides, so it also gains rows of other features (290 operations, 179 tools).

## 2. Changes the rules asked for

- `review_claims.may_confirm` now reads two people exactly as the settlement does (`verdicts.two_people`): two names, neither blank, different after trimming. Before, `" admin "` counted as somebody other than `admin`, so one account written in two ways could have confirmed its own request.
- `labelRenames` belongs to the part `labels` of the approval comparison. A refusal after a rename names the labels; before, it also named `그 밖의 프로젝트 설정`, a setting nobody had changed.
- The browser tests save the good label with the settings revision they have just read (`saveGoodLabel` in `web/e2e-team/two-people.ts`, and the same in the single-user test).

**Exits (C5, one current verdict).** This feature shows, files and sends labels, never the verdict of an inspected photo, and it does not ask `pass_stops`. It needs no row in the exits table, no entry in `CONDITIONS` or `NOT_ASKED`, and no alert kind. `test_every_way_out_has_a_row` passes.

**C1, C2, C4.** The feature carries no pass and undoes no verdict. The confirming person sees the request, its reason and who asked, and nothing here says otherwise.

## 3. Lines addressed to this branch

| Line | State |
| --- | --- |
| `labelRenames` missing from the names of the approval comparison | done, with a test |
| `web/e2e-team/label-confirmation.spec.ts:44` changes the good label without the revision it read | done |
| the shared helper `save_good_label` in `test_crosscheck_labelask_2026_12_22.py` | left for the merge turn: the helper arrives with ds-simple-1. A helper of the same name in this file already sends the revision |
| the anomaly engine fixture in `test_missed_evidence.py` and `test_label_requests.py` | left for the merge turn: the author of ds-simple-1 applies it |

## 4. Tests

No expectation of an existing test was loosened in this round. `test_acceptance_object_ids.py::test_identifiers_of_one_project_are_missing_identifiers_in_another` failed because it had no object for this branch's `request_id`. That gap was in the branch before the merge; the file had not been run. Project A now holds a label request, so the detail, the withdrawal and a request that names another project's photo are checked like every other identifier. No strict mark was removed, relabelled or left: the test files of this branch have none.

New in `test_label_requests.py`: `test_only_two_different_named_people_make_a_confirmation` (seven cases) and `test_a_renamed_label_is_named_as_a_label_when_an_approval_no_longer_fits`.

## 5. Runs

Head of the product code: `3fcfa6a17`. `225d06599` only formats one browser test, and `21e32d028` changes only one backend test.

| Lane and run | Commit | What | Result |
| --- | --- | --- | --- |
| hosted backend 51229533438 | `225d06599` | 91 files: this branch's own, the exits table, and every file that reads the review queue, the claims, the approval comparison or the photo catalogue, with the changed test files of the joined branch | 3,494 passed, 4 failed (from the joined head, below), 31 expected failures, 24 skipped |
| hosted backend 51236167277 | `225d06599` | 23 further files that name these modules or the review routes | 318 passed, 1 failed (this branch's own, corrected in `21e32d028`), 2 skipped |
| hosted backend 51238190573 | `21e32d028` | the corrected file and 12 files that list every route or assistant tool | 216 passed, 1 skipped |
| development server | `3fcfa6a17` | the two security test files that are kept out of the public snapshot | 6 passed, 1 expected failure |
| hosted web 51213659805 | `225d06599` | types, lint, unit tests, build | success |
| hosted single-user browser 51237465182 | `225d06599` | `web/e2e-http/label-confirmation.spec.ts` | 1 passed |
| hosted team browser 51186538866 | `3fcfa6a17` | five specs: `label-confirmation`, `label-correction`, `second-check`, `waiting-pass`, `review-claude-guard` | 6 passed, 2 failed (from the joined head, below) |

**From the joined head** (on the coordinator's list of known failures):

- `backend/tests/test_crosscheck_resultcounts_2026_12_22.py::test_raise_during_read`
- `backend/tests/test_inspection_carry.py::test_worker_carry_block_and_resolution`
- `backend/tests/test_inspection_carry.py::test_running_inspection_uses_new_target_on_next_photo`
- `backend/tests/test_inspection_carry.py::test_review_can_confirm_or_overturn_an_automatic_detection_reject`
- `web/e2e-team/waiting-pass.spec.ts`, "두 사람 확인을 기다리는 합격은 검사 표에서 재검이고, 두 번째 사람이 동의하면 합격이다". It fails at the same line on `112d56bf6` itself (run 51216485383).
- `web/e2e-team/review-claude-guard.spec.ts`, "가려진 불합격을 검사자가 화면에서 합격으로 덮어쓰지 못한다". Three short trainings gave no photo judged as a reject. It passed once on `112d56bf6` (run 51216485383), so that run does not show the same failure there. It was not run a second time here.

**Not used as evidence.** Run 51189283490 reached the two-hour limit of its machine at 92 %, and run 51217633040 ended when its machine was shut down. Neither gave a result.

**Not run after the merge.** The other single-user browser tests (`web/e2e-http`), the browser tests with fake data (`web/e2e`), and the lane for tests that train with the CPU engine (`mvg engine`). Before the merge the chosen files of these lanes passed on this branch (section 7 of the design note).

