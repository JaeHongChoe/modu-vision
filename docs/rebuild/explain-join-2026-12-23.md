# Report: third-review fixes and the join with the verdict branch (branch `rc-explain-1`, 2026-12-23)

The findings R1 to R18 are in `crosscheck-explain-round3-2026-12-22.md`. The joined base is `112d56bf6`, merged in `bef877bcc`.

## 1. Findings

| Finding | State | Commit or mark |
| --- | --- | --- |
| R1 to R5, R7 to R10, R13, R15, R16, R18 | closed | `1c9131f70`, screen cases `0ef5f55b8` and `c29ca3345`; R1 and R2 also `e73ca67de` |
| R12, the present export | closed | `1c9131f70` |
| R6 | mark stays | `Part B (C4):` the first verdict is not hidden from the second person in this release |
| R11, R17, the older trainer of R12 | mark stays | `outside this release (earlier local start):` the team server forwards only `/api/v2/` addresses to the core |
| R14 | mark stays | known limit, left as ruled |

The reviewer's tests lost only their marks. One line of R7 changed: its precondition said that an accelerated session was opened once, and it now says never, because acceleration is a measurement only. The test asserts that exchanging the file never brings an accelerated runtime into use and that the answers stay those of the reference.

The map request reads the model file once when the file is older than a few seconds, and not at all while the stored identity still matches. A file written moments ago is read several times for one request. So is every file on Windows, where no change time is available.

## 2. What a user sees

- A model whose evaluation read photos in another orientation: `다시 평가 필요`, the reason, and `이전 평가 기록 · 현재 검사 성능 아님` beside kept figures.
- No map, with the reason: `평가할 때의 모델 파일 기록이 없어 표시할 수 없습니다. 다시 평가하면 볼 수 있습니다.`, `평가한 뒤에 모델 파일이 바뀌어 표시할 수 없습니다. 다시 평가하면 볼 수 있습니다.`, `다시 평가한 판정이 저장된 판정과 달라 표시할 수 없습니다.`, `화면의 사진과 지도를 만든 사진이 달라 표시할 수 없습니다. 사진을 다시 여십시오.`
- An export of labels: `방향 정보가 있는 사진 N장은 제외했습니다.` with the reason.
- Every photo opens without the map. When it is turned on, an open orange line runs around the area and nothing is filled. A scratch inside keeps 5.0:1, as without the map.

## 3. The merge

| File | Kept | Rule |
| --- | --- | --- |
| `approval_revision.py` | both exclusions (`stateRevision`, `mapNotes`) | neither is something a person approves |
| `inspection.py` (photo list) | the current verdict, and the map withheld from a possible second person | one current verdict at every exit; the withheld map is an earlier decision |
| `label_export.py` | the joined rule for an unapproved class, and the turned photos left out | the stricter of the two for each photo |
| `line_inference.py`, `routing_forecast.py` | both imports | - |
| `api-v2.md` | both sentences | - |
| `access.py`, `decision_reasons.py`, `decision_records.py`, `inspection_contract.py`, `inspection_counts.py`, `web/src/api/{fake/index,fake/inspection,hooks,http/index,inspection,types}.ts`, `generated.ts`, `apiTypes.ts` | the text `rc-perf-1` chose for the same join (`b88c91523`), with this branch's own lines on top | these conflicts are between that branch's code and the join, so both turns bring the same text. The generated files were made again and did not change |

Taken over from the same commit, without a text conflict: the condition `model_files` in `pass_stops.py`, `modelFingerprint` in the basis of a pass, and its rows in the exits table. Nothing that `rc-perf-1` added after `f72d24697` was taken, except the stand-ins of two tests (`952a1875b`, and from `8f2703a06` the enumeration's) and a branch name without its prefix (`c9cfa3454`).

Changed in the merge:

- `explanation_access.py` asks `review_claims.checking` whether the two-person check is on (C3). A setting that cannot be read counts as on.
- The notice kind `model_files_changed` names its fields in `notice_body.ALERTS`.
- An evaluation that read photos in another orientation also stops passes given earlier, of an inspection and of the line, through the conditions `stored_evaluation` and `line`. Tested in `test_a_pass_given_before_the_photos_were_examined_is_held_wherever_it_leaves`.

Tests changed by the merge; no assertion was changed:

| Test | Change | Rule |
| --- | --- | --- |
| `test_region_changed_after_pass`, `test_replay_after_excluding_part_of_photo`, `test_replay_and_new_request_after_exclusion` | strict mark C10 removed | the join asks the region again at a resend |
| the line passes in `test_crosscheck_paths.py`, `test_drift_hold_paths.py` and `test_verdict_enumeration.py` | the record names the model files and the designation, as the line writes them | a pass that does not say what judged it is held |
| the field passes in `test_crosscheck_paths.py`, one case of `test_inspection_carry.py`, `test_hold_reasons_across_paths.py` | the stand-in model has a file | the same |
| `test_v2_model_manifests.py`, one case | the project has a models folder, as every real one | - |

## 4. Failures that are not from this branch

From the joined head, as listed by the coordinator; they leave with its final head.

- `web/e2e/line.spec.ts:151` (`결정 기록: …`, no cell `합격`), shown by the browser run in section 8.

The backend tests below were run at `112d56bf6` itself and fail there too. For `line-review`, the same steps were repeated there through the API, with the same answer; the browser spec itself was not run there.

- `test_inspection_carry.py`: `test_worker_carry_block_and_resolution`, `test_running_inspection_uses_new_target_on_next_photo`, `test_review_can_confirm_or_overturn_an_automatic_detection_reject`.
- `test_crosscheck_resultcounts_2026_12_22.py::test_raise_during_read`: its strict mark passes now.
- `web/e2e-http/line-review.spec.ts`, two cases: a person's pass is listed as a re-check with `pass_unconfirmed`. `line_review_fixture.py` seeds a project without any model, and `pass_stops.settings_kept` reads that as lost settings. A model record in the fixture is enough.

Two cases of `web/e2e-http/review-state.spec.ts` expect a carried pass, which C1 removed. They were not run at `112d56bf6`; the joined branch replaced them in `e5d2b5a8b`, which is later than the merged head.

## 5. Notes addressed to this branch

| Note | State |
| --- | --- |
| Account prefix of branch names | done; one place in the second review's document |
| `_digest()` replaced by `model_files.file_digest()` | done; the old name stays as an alias because a test of the second review calls it |
| `test_dispute_new_decision_and_agreement` must open the photo | not needed at this head: it passes unchanged. To be looked at again at the merge turn |
| A single source for the hidden reader (SB-rc-explain-1-1) | left for the merge turn, with `rc-guard-1` |
| SB-rc-explain-1-2, SB-rc-explain-1-3 | done: map notes have a list and limit of their own, one line per account and picture; pictures are compared by a hash stored at intake |
| `save_good_label` in two test files | left for the merge turn, after `ds-simple-1` |
| Pictures compared through `ft-lineorig-1`'s functions | left for the merge turn |

## 6. Found beyond the review

- The model list still gives the figures stored at training (`metrics.val.missed`) for a model whose evaluation needs repeating. It is not one of the places the review named.
- Existing evaluations have no record of the model files, so their maps need a new evaluation first. Opening automatic pass again needs new training.
- For older models, each evaluation photo is read once at the first start. The time this takes was not measured.
- A line record refused as busy or timed out has no stored picture hash and is matched by the hash of its file only.


## 7. Three explanations of the walk (J3, J7, J8)

### J7: a pass an earlier version had carried

The list, the one-by-one review and the home screen say the same sentence, the one of the decision record:

> 다른 기록의 합격을 이어받았던 사진입니다. 이 버전부터 합격은 이어받지 않으므로 사람이 다시 판정해야 합니다.

- The screens had the reason (`returnedFor: carried_pass_ended`) and still fell through to "근거가 달라". That sentence is now said only when the server gives no other reason. `source_decision_waiting` had the same fault and is corrected with it.
- The home screen had no reason to show. The review queue now sends it for photos sent back (`reason`, `reasonText`), and `group.sameReason` says whether it holds for the whole group. If the reasons are mixed, the screen says `첫 사진 · ` before the first one's. Without a reason the old sentence stays.

### J8: a decision taken back, and the number in the head of a run

A photo the model had sent to a person, after a pass or a reject on it was taken back, in the list and in the one-by-one review:

> 사람의 확정을 되돌린 사진이므로 다시 판정합니다.

The model's reason stays below it under `처음 재검한 이유`. The head of a run with six re-checks of which one keeps the run open:

> 목록에서 사진별 재검토 사유를 확인하십시오. 재검 6장 가운데 1장은 다시 판정하기 전에는 검사가 끝난 것으로 보지 않습니다.

When all of them keep it open, the sentence is `사진 6장을 다시 판정해야 합니다.` as before.

**Missing code.** The joined branch gives no reason code for this photo. `verdicts.photo` returns it to the model's re-check without `returnedFor: decision_undone` (the last branch, for a photo whose own verdict was a re-check). No code was invented. The screens tell the case from fields that exist: no decision stands, and the photo has two or more records (`undoneToRecheck`). Three limits follow:

- Whether a pass or a reject was taken back is not known, so the sentence does not say it.
- The decision record, the files and the home screen still give only the model's reason.
- `needsReviewCount` does not count the photo, and the run can be closed with it as an ordinary re-check.

### J3: a pass that waits for its second person

The first inspector, managers and administrators see in the one-by-one review:

> 한 사람이 합격으로 판정했습니다. 다른 사람이 확인할 때까지 재검입니다.
>
> 합격으로 판정함 · (이름) · (시각)
>
> 두 사람 확인 대기 · 다른 사람도 합격으로 판정하면 합격이 되고, 의견이 갈리면 재검으로 남습니다.

The model's reason follows as `처음 재검한 이유`. No pass that is a re-check now is called `확정함: 재검` any more, whatever holds it. A reject that waits keeps its earlier sentence, because it does go back to re-check on a different opinion.

A person who can still decide second gets no such sign. For them the photo is an ordinary re-check, also when the pass had been taken back and given again.

Tests: `web/src/domain/inspection.test.ts`, `SecondInspectionCheck.test.ts`, `backend/tests/test_recheck_reasons_2026_12_23.py`, one assertion added to `test_carried_decisions.py`, and `web/e2e-team/recheck-reasons.spec.ts` with a real team server, a trained model and two accounts. J7 was not walked in a browser: its data needs an installation of the earlier version. Its sentence is tested in the unit tests and at the review queue.

## 8. Results

The full backend suite was not run in this fix round. The last code change is `41b11fb9f`; the commit after it (`3f7dbdbcc`) changes test files only.

| Lane | Head | Run | Result |
| --- | --- | --- | --- |
| Backend, 92 files: the changed ones and those that read what changed | `41b11fb9f` | hosted 51223677340 and 51227564260 | 3,412 passed, 26 skipped, 47 expected failures, 11 failed (below) |
| Backend: the two corrected files, `test_model_bundle_2026_12_22.py`, the withheld security files | `3f7dbdbcc` | development server | 218 passed, 1 xfailed |
| Training tests, 14 files | `c976669d7` | development server | 279 passed, 6 skipped |
| Web: types, lint, unit tests | `41b11fb9f` | development server | no error; 2,072 passed |
| Browser, whole suite with the fake backend | `41b11fb9f` | development server | 501 passed, 53 skipped, 1 failed (from the joined head, section 4) |
| Browser with a real backend: `explanation`, `operation-samples`, `evaluation-charts`, `evaluation-figures`, `line-review`, `review-state` | `f5d064f1d` | development server | 26 passed, 4 failed (section 4) |
| Browser with a team server: `recheck-reasons`, `second-check`, `line-review` | `41b11fb9f` | hosted 51222637355 | 5 passed |

The 11 failures of the two backend runs:

- Four are from the joined head (section 4).
- Three cases of `test_model_bundle_2026_12_22.py` import a withheld security file, which is not in the public snapshot. They pass on the development server.
- Three cases of `test_hold_reasons_across_paths.py` and `test_real_stack_every_sequence_on_a_line_record` were this branch's: their stand-in models did not say which files gave the pass, so the pass was held. Corrected in `3f7dbdbcc`, without a change of an assertion.

Without a result: hosted run 51216039447 (158 backend files at `c976669d7`) was ended by the machine after about 35 minutes. The two runs of 92 files cover the files this branch changed and those that read what it changed. The rest of the longer list has no hosted result; most of it was run in parts on the merged head before, without a failure of this branch left open. `waiting-pass.spec.ts` and `review-claude-guard.spec.ts` were not run here; the coordinator lists them as failing from the joined head.
