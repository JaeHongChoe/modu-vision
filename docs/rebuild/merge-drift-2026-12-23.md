# 변화 감지 브랜치에 합쳐진 줄기의 바탕을 합친 기록 (2026-12-23)

`8837ca0d5`(변화 감지 3차)에 `eb22b4286`(모든 출구에서 한 가지 판정)을 진짜 병합 커밋 `01a1101b5`로 합쳤다. 두 쪽이 함께 바꾼 파일은 31개이고 그중 13개가 충돌했다. 형제 브랜치는 합치지 않았다.

## 규칙

- **C1** 합격은 다른 기록으로 이어지지 않는다. **C2** 되돌리기는 합격을 살리지 않는다. **C3** 두 사람 확인은 끄거나 모든 합격에 적용한다. **C4** 두 번째 사람이 첫 판정을 모른다고 말하지 않는다. **C5** 합격의 확인과 내보내기는 잠금 안의 한 단계다.
- **V4** 불량으로 확인한 영역은 불량 의견이다. **V8** 보류는 `pass_stops.CONDITIONS`의 한 항목이다. **V12** 의견을 정리하는 합격에는 사진을 연 기록이 필요하다.

## 충돌한 파일

| 파일 | 고른 것 | 규칙 |
|---|---|---|
| `backend/api/v2/drift.py` | 줄기의 날짜별 집계에 내 거르기를 더했다. 증명되지 않은 라인 사진은 `verdicts.capture_unproven` 하나로 묻는다 | 하나의 판정 |
| `backend/api/v2/operations_status.py` | 사유 목록은 두 쪽의 합집합 | 없음 (더하기) |
| `backend/api/v2/operation_trends.py` | 놓침은 내 `missed_defect`, 증명되지 않은 사진의 양품은 판정이 아니라 의견. 채우기 번호는 큰 쪽인 9 | 엄격한 쪽 |
| `backend/api/v2/decision_records.py` | 줄기의 이력과 통보에, 접수할 때 읽은 변화 감지의 상태(`intake`)와 두 사람의 동의(`secondOpinions`)를 기록에 남긴다. 둘은 목록, 파일, 통보에 나가지 않는다 | C5, V8 |
| `backend/api/v2/field_reviews.py` | 내 의견 읽기를 없애고 카탈로그의 동의를 `opinions.agreements`로 기록에 옮긴다 | 의견은 `opinions.py`만 |
| `backend/api/v2/line_inference.py` | 두 쪽의 물음을 모두 묻는다. 재전송은 변화 감지(409)를 먼저, 줄기의 `automatic_pass_held`를 다음에 묻는다 | C5, 엄격한 쪽 |
| `backend/api/v2/inspection.py` | 두 복사 모두 줄기의 구조. 게시 직전에 프로젝트 잠금과 변화 감지의 잠금 안에서 한 번 더 묻는다. 내 거절(`_refuse_held_passes`)은 없앴고 보류된 합격은 사진마다 `재검` 폴더로 간다 | C5, V8 |
| `docs/manual/auto-pass.md` | 줄기의 문장(합격은 이어받지 않습니다) | C1 |
| `docs/manual/line-connection.md` | 두 쪽의 문장을 모두 둔다 | 없음 (더하기) |
| `docs/rebuild/api-v2.md` | 되돌리기는 줄기의 문장, 변화 감지의 사유는 내 문장 | C2 |
| `web/src/messages.operation.ts` | 두 쪽의 이름을 모두 둔다 | 없음 (더하기) |
| `src/renderer/services/generated/apiTypes.ts`, `web/src/api/generated.ts` | 줄기 쪽을 두고 스크립트로 다시 만들었다 | 만든 파일 |

충돌하지 않았지만 고친 파일:

| 파일 | 바꾼 것 | 규칙 |
|---|---|---|
| `backend/api/v2/pass_stops.py`, `copy_verdict.py` | 변화 감지의 조건은 `CONDITIONS`의 `change_watch` 하나다. 기록에 남긴 접수 때의 상태로 `drift_watch.closed_since_intake`를 묻는다. 접수 때의 상태가 없는 이전 기록은 재검(`pass_basis_unknown`)이다. 모델의 합격에만 묻는다 | V8 |
| `backend/api/v2/opinions.py`, `field_evidence.py` | 동의를 기록에서도 읽는다(`opinions.kept`). `field_evidence`에 따로 있던 의견 읽기를 없앴다 | 의견은 `opinions.py`만, V4 |
| `backend/api/v2/calibration.py` | `verdicts.capture_unproven`을 부른다 | 하나의 판정 |
| `backend/api/v2/pass_recall.py` | 이어받은 합격을 위한 갈래를 없앴다 | C1 |
| `backend/api/v2/drift_watch.py` | `ledger_schema`가 스스로 연 거래를 닫는다 | 예행 2 |
| `backend/api/v2/report_cover.py`, `report_tables.py`, `report_files.py`, `report_workbook.py` | 보류의 사유는 "보류 사유"로 적는다. 예외와 보류를 함께 적는 열은 "자동 합격 예외·보류 사유"다. 이 열 이름은 CSV에서도 바뀐다 | 화면 점검 S24 |

## 기대가 바뀐 시험

| 시험 | 바뀐 기대 | 규칙 |
|---|---|---|
| `test_review_claude_drift_2026_12_22.py`: `a_live_pass_withheld…`, `a_copy_that_waited_through_a_designation…`, `photos_that_reached_the_live_folder_during_a_hold…`, `a_manager_sends_the_earlier_passes…`, `a_file_found_after_a_hold_came_and_went…` | 보류 뒤에도 사진의 `verdict`가 합격이던 것을, `verdict`는 재검이고 `recordedVerdict`는 합격인 것으로 바꿨다 | C5, V8 |
| 같은 파일: `a_repeated_pass_withheld…` | 이어받은 합격이 없으므로 그 사진은 처음부터 재검(`pass_candidate_held`)이다. 합격 폴더로 가지 않는다는 단언은 그대로다 | C1 |
| `test_crosscheck_drift_round2_2026_12_22.py`: `roles_and_assistant_copy`, `assistant_copy_across_approval` | 보류 중 복사는 409가 아니라 성공이고 사진은 `재검` 폴더에 있다. 합격 폴더가 비었다는 단언은 그대로다 | C5 |
| 같은 파일: `delayed_copy_after_history_rollover` | 위와 같이 재검과 당시 합격 | C5, V8 |
| `test_crosscheck_drift_round3_2026_12_22.py`: `carried_replay_after_release` | 기대는 그대로다. 이어받은 합격은 이전 버전이 답한 것으로 만들고, 부품 번호 없이 보낸다 | C1 |
| `test_drift_hold_paths.py`: `the_hold_stops_a_line_pass…` | 해제 뒤 보류 전의 라인 합격은 재검으로 읽히고 당시 합격이 함께 나온다 | V8 |
| `test_unproven_photo.py`: `the_comparison_of_held_passes…[OK]` | 비교에서 빼던 것을 확인 대기 1건으로 센다. 양품 의견은 판정 칸이 아니라 이력에서 읽는다 | 하나의 판정 |
| `test_field_misses.py`: `a_second_check_counts_only_with_the_name_of_somebody_else` | 한 경우의 기대가 바뀌었다. 두 번째 사람이 동의한 뒤 첫 사람이 같은 양품을 한 번 더 말하면, 이전에는 동의가 옛 판정에 대한 것이 되어 놓침으로 남았고(놓침), 이제는 동의가 그대로 서서 놓침이 아니다(놓침 아님). 첫 병합은 이 단언을 지우고 표에 적지 않았다. 셋째 병합에서 새 결과를 단언으로 되돌려 넣었다. 다른 사람의 판정이나 없는 판정에 한 동의는 세지 않는다는 단언은 더한 것이다. 기록의 모양은 카탈로그의 동의와 같게 했다 | 의견은 `opinions.py`만 |
| `test_crosscheck_line_concurrency_2026_12_22.py` | 기대는 그대로다. 보류를 `drift_watch.place`로 만든다 | 없음 (준비 단계) |
| `test_one_verdict_at_every_exit.py`: `held and released since it arrived`, `the hold cannot be read` | 기대는 그대로다. 보류와 해제를 실제 경로로 한다. 행 세 개를 더했다: 비교 기준 없음, 접수 때의 상태 없음, 사람의 합격과 끝난 보류 | V8 |
| `test_operations_stage2.py`, `manual.test.ts` | 열 이름 "자동 합격 예외·보류 사유" | S24 |

## 예상 실패 표시

| 시험 | 처리 | 이유 |
|---|---|---|
| X7 | 없앰 | 중간 비율은 저장되지 않거나 모든 합격으로 읽는다(C3). 끈 뒤에는 이전 버전의 기록이 재검으로 읽힌다(C1) |
| X18 되돌린 경우 | 없앰 | 줄기에서 이미 닫혔고 합친 뒤에도 통과한다 |
| C9 | 없앰 | 합격을 이어받지 않는다(C1). 응답이 `재검`이고 `carriedDecision`이 없다는 단언을 더했다 |
| C10 | 없앰 | 줄기의 통보 작업에서 닫혔다 |
| `test_one_verdict_at_every_exit.py`의 `field evidence`(증명되지 않은 라인 사진의 양품) | 없앰 | rc-line-1의 몫으로 적혀 있었으나 이 브랜치의 `summarize`가 닫는다 |
| R11 | 남김 | 결정 c와 반대되는 기대다. 결과는 불합격이므로 합격이 나가지 않는다. 맡은 곳: 이 브랜치 |
| T12 | 남김 | 철회한 지적이다. 판정 기록이 둘이고 서버는 두 부품과 구별할 수 없다. 더 세는 쪽이라 문을 열지 않는다. 맡은 곳: 이 브랜치 |
| 추첨 `an_audited_part_keeps_its_audit…`, `test_crosscheck_drift_2026_12_20.py`의 두 번째 값 | 남김 | 2026-12-22 결정으로 철회했다. 번호로 추첨을 넘기지 않는다. 맡은 곳: 이 브랜치 |

## 덧붙인 지시의 줄마다

| 줄 | 처리 |
|---|---|
| 끝난 보류 중에 받은 사진을 사람이 합격으로 판정한 경우 | 함. 합격은 서고, 유리한 근거로는 세지 않는다. 출구 표에도 행이 있다 |
| 보류를 `pass_stops`의 한 항목으로 | 함(`change_watch`). `StagedCopy.publish`가 변화 감지의 잠금을 받는 일은 rc-admin-1의 차례에 남는다 |
| 사람의 의견은 `opinions.py`로만 | 함. `HELD_REASONS` 두 벌은 겹친 것이 아니다(이유는 3차 보고서) |
| 부록 C(V12): 사진을 열지 않고 정리하는 시험 1건 | 이 바탕에서는 해당 없음. `test_review_claude_drift_2026_12_22.py`에 그 이유로 실패하는 시험이 없다 |
| D5: 빈 대역 모델을 지정하는 시험에 `stand_in_weights()` | 남김. rc-perf-1을 합친 뒤에야 필요하다 |
| 현재 판정은 어디서나 하나 | 함. 이 브랜치에 따로 읽는 곳은 없다 |
| X7, X18, R11 | 위의 표 |
| `summarize` 863~870줄 | 줄기 쪽을 그대로 두었다. rc-line-1의 몫이다 |
| 재전송을 200 재검으로 | 남김. fx-linehard-1의 함수로 바뀐다. 지금은 409다 |
| 라인 불합격의 `fit_pass`, `passToFail` 알림 | 해당 없음. 라인 계약의 몫이다 |
| 예행 1 `beginning`의 `seq` | 이미 되어 있다 |
| 예행 2 `ledger_schema`의 거래 | 함. 시험을 더했다(`test_drift_gate.py`) |
| 예행 4 설명서 두 문장 | 복사 문장은 고쳤다. 재전송 문장은 fx-linehard-1의 차례에 남는다 |
| 예행 7 `pass_progress.conditions` | 해당 없음. 그 파일이 이 바탕에 없다 |
| 07:49, 08:03, 08:14, 08:20에 더한 규칙(역할과 무관한 숫자, 정정 통보, 두 방향의 복사 폴더, 가림의 범위) | 남김. 줄기의 마지막 상태와 함께 온다. 그 차이를 합칠 때 같은 파일을 다시 돌린다 |

## 시험 결과

마지막 줄을 뺀 모든 결과는 `f19900cc5`에서 얻었다. 그 뒤에는 이 보고서만 바뀌었다. **전체 백엔드 시험은 돌리지 않았다.** 이 Mac에서 돌린 것은 고치는 동안의 확인이며 결과로 세지 않는다.

| 레인과 실행 | 범위 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---|---|---|---|---|
| mvg pytest 51226686616 | 이 브랜치의 시험 파일과 출구 표 등 25개, 바뀐 코드를 읽는 파일 15개 | 1,356 | 4 | 29 | 0 |
| mvg pytest 51221891219 | 판정, 이어받기, 정리, 검토, 통보, 추이 파일 43개 | 802 | 5 | 7 | 12 |
| mvg engine 51230923067 | 실제로 학습하는 파일 5개 | 132 | 4 | 0 | 2 |
| mvg web 51221306862 | 형 검사, 문법 검사, 단위 시험, 묶음 | 성공 | 0 | | |
| mvg browser 51233943872 | `drift-watch`, `operation` | 17 | 0 | 0 | 0 |
| mvg http 51234380278 | `field` | 5 | 0 | 0 | 0 |
| mvr | 공개 레인이 받지 않는 파일 2개 (제품 코드는 `f19900cc5`와 같다) | 6 | 0 | 1 | 0 |

### 실패 13건은 모두 줄기의 바탕에서 온다

이 병합이 만든 실패는 남아 있지 않다.

| 시험 | 실행 | 근거 |
|---|---|---|
| `test_review_verdict_fixes_2026_12_18.py::test_the_upgrade_follows_withdraws_or_marks_unverified_…` | 51226686616 | 알려진 목록. `eb22b4286` 그대로에서도 같은 줄에서 실패하는 것을 확인했다 |
| `test_inspection_runs.py::test_grouped_rejection_returns_every_copy_…` | 51226686616 | 알려진 목록 |
| `test_crosscheck_resultcounts_2026_12_22.py::test_raise_during_read` | 51221891219 | 알려진 목록 |
| `test_crosscheck_verdict_round6_2026_12_22.py::test_settlement_and_dispute_same_revision` | 51221891219 | 알려진 목록 |
| `test_inspection_carry.py` 3건 (`test_worker_carry_block_and_resolution`, `test_running_inspection_uses_new_target_on_next_photo`, `test_review_can_confirm_or_overturn_…`) | 51221891219 | 알려진 목록 |
| `test_inspection_runs.py::test_overlapping_review_commits_…` 2건 | 51226686616 | 코드를 읽은 판단이며 `eb22b4286`에서 돌려 보지는 않았다. 줄기의 `current_verdicts` → `stopped_passes`가 저장하는 중에 프로젝트 설정을 읽는다. 시험의 프로젝트에는 설정 파일이 없어 처음 읽을 때 프로젝트 잠금을 한 번 더 잡고, 시험이 잠금에 놓은 차단기가 깨진다. 이 병합은 그 길을 바꾸지 않았다 |
| `test_crosscheck_paths.py::test_real_model_passes_nothing_by_itself_…` 2건 (`detection-boxes-True`, `segmentation-masks-True`) | 51230923067 | 합격을 이어받는다고 기대한다(C1과 반대). 줄기의 뒤 커밋 `112d56bf6`이 고쳤다 |
| `test_crosscheck_paths.py::test_upgrade_that_returns_a_stale_repeat_…` | 51230923067 | 줄기의 뒤 커밋 `dd31b2845`가 고쳤다 |
| `test_assistant_product_journeys.py::test_draft_boxes_wait_for_human_then_train` | 51230923067 | 줄기의 결함이며 뒤 커밋 `6aeba70e0`이 고쳤다. 줄기 보고서의 설명을 따랐다 |

### 돌리지 않은 것과 결과를 얻지 못한 실행

- 낱말이 겹쳐 목록에 들었던 파일 가운데 이 API를 쓰지 않는 41개, 바뀐 코드를 거의 읽지 않는 14개, 학습 후보 10개는 돌리지 않았다. 레인이 가득 차 있어 바뀐 것을 읽는 파일로 줄였다.
- `mvg team`은 돌리지 않았다. 팀 화면 시험 가운데 변화 감지, 복사, 바뀐 사유 이름을 쓰는 것이 없다.
- 51180914611은 두 시간 동안 288건 뒤에서 멈춰 있어 다음 실행으로 끝냈다. 멈춘 자리는 `test_assistant_decision_preview.py`나 `test_assistant_product_journeys.py`다. 앞의 파일은 따로 돌려 통과했고, 뒤의 파일은 학습 엔진이 있는 레인에서 끝까지 돌았다. 엔진이 없는 레인에서 학습을 기다린 것으로 보이지만 확인하지는 않았다.
- 51212854146은 기계가 스스로 꺼져 결과가 없다.
- 51203562006(`498dcab02`)의 실패 37건 가운데 36건을 고쳤다. 20건은 평가 CSV의 이름을 불러오지 않은 내 잘못이었고, 나머지는 위의 표에 적은 기대와 표시다. 남은 1건은 위의 첫 줄이다.


# 둘째 병합: 줄기의 마지막 상태 `3b8020416`

`d55a1032b`에 `3b8020416`을 진짜 병합 커밋 `961e592c5`로 합쳤다(rebase 없음). 줄기의 보고서 `verdictout-report-2026-12-23.md`의 9~12, 16, 17, 19, 20절과 `553f8f880..3b8020416`의 커밋 설명을 따랐다. 줄기가 만든 블록은 그대로 두고 내 변경을 그 안에 넣었다. 형제 브랜치는 합치지 않았다.

## 핵심 파일의 충돌, 덩어리마다

| 파일, 덩어리 | 줄기 | 이 브랜치 | 남긴 것 | 규칙 |
|---|---|---|---|---|
| `pass_stops.py` 1 | `rejected`와, 합격만 돌려주는 `_given` | 많은 합격을 한꺼번에 내보내기 직전에 묻는 `watch_closed`, `_of_record`의 머리 | `watch_closed`를 줄기의 `rejected`, `_given` 앞에 둔다. `_of_record`는 없앤다 | 줄기의 블록이 남는다 |
| `pass_stops.py` 2 (라인의 합격) | `return Pass(...)` | 접수 때의 상태 `intake` | 줄기의 `return Pass(...)`에 `intake`를 넣는다 | V8 |
| `pass_stops.py` 3 (사진의 합격) | `return Pass(...)` | `_kept`가 `intake`도 돌려준다 | 줄기의 `return Pass(...)`에 `intake`를 넣는다 | V8 |
| `decision_records.py` 1 | `record_recovery` | `opinions` | import 둘 다 | 없음 (더하기) |
| `decision_records.py` 2 (`save`) | 이전 행을 `record_recovery.readable`로 읽는다 | 동의(`opinions.KEPT`)를 다음 기록으로 옮긴다 | 줄기의 읽기, 옮기는 키에 `opinions.KEPT` | 읽을 수 없는 기록이 다른 것을 막지 않는다 |
| `decision_records.py` 3 (`SourceDecisionChanged.reason`) | `record_damaged` | `drift_recheck` | 둘 다 | 없음 (더하기) |
| `decision_records.py` 4 (`OWN_FACTS`) | `modelReason` 등 | `intake`, `opinions.KEPT` | 합집합 | C5, V8 |
| `field_evidence.py` 1 (`read`) | 설정을 바꾸면 어떻게 되는지 묻는 `supposed` | `would_pass_at`과 `read`의 설명 | `supposed`를 먼저 묻고 나머지는 내 것 | 통보 11절 |
| `field_evidence.py` 2 (`apply`) | 미리 보기는 사진을 등록하지 않는다 | 저장하지 않는 `_otherMisses`를 먼저 뺀다 | 둘 다, 빼기가 먼저 | 16절 |
| `inspection.py` 1 (`copy_watch_results`) | `_publish_watch_copy`: 저장된 목록 → 파일 → 게시 | 게시 직전에 변화 감지의 잠금 안에서 한 번 더 묻는다 | 프로젝트 잠금 → `drift_gate.commit` → 줄기의 `_publish_watch_copy(..., gate)`. 그 사이 찾은 변화는 이름을 바꾸기 직전에 `재검`으로 보낸다 | C5, V8 |
| `inspection.py` 2 (`_publish_watch_copy`의 마지막 물음) | 현재 판정의 폴더를 다시 묻는다 | 사람이 판정하지 않은 사진만 변화 감지를 묻는다 | 줄기의 물음에 `gate`를 넘긴다 | 사람의 합격은 보류로 멈추지 않는다 |
| `inspection.py` 3 (`recover_watches`) | 프로젝트마다 막고 이름을 남긴다 | 정지 신호 `stop` | 줄기의 블록에 `stop` | R7-3 |
| `inspection.py` 4 (`sorted_copy`) | 목록에 적고, 확인하고, 이름을 바꾸고, 다시 비교한다 | 변화 감지의 잠금과 `watch_closed` | 줄기의 블록을 내 잠금이 감싸고, 조건에 `watch_closed`를 더한다 | C5 |

나머지 충돌:

| 파일 | 남긴 것 |
|---|---|
| `drift_watch.py` | 내 반복과 `tick`. 줄기의 생각(잠그기 전에 본다)은 `_take_up`을 복사본에 먼저 해 보는 것으로 옮겼다. 저장할 것도 알릴 것도 없으면 프로젝트를 잠그지 않는다 |
| `field_reviews.py` | 라인이 아닌 기록을 모두 도는 내 반복에 줄기의 `json(body)` |
| `operations_status.py` | 사유 둘 다 |
| `docs/manual/auto-pass.md` | 줄기의 문장에, 사진마다 하는 무작위 추첨이라는 내 설명 |
| `apiTypes.ts`, `generated.ts` | 줄기 쪽을 두고 스크립트로 다시 만들었다 |

## 충돌하지 않았지만 고친 것

| 파일 | 무엇을 왜 |
|---|---|
| `second_check_raise.py`, `notice_follow.py`, `home_summary.py`, `evaluation_charts.py`, `training_options.py`, `routes.py` | 설정의 단순 복사본(`dict(state, …)`)은 프로젝트의 폴더를 잃어 변화 감지의 기록을 찾지 못한다. 두 사람 확인을 바꾸기 전의 경고가 합격을 더 많이 세었고, 홈은 감시 중인 입력을 닫힌 것으로 읽었다. `state.extended(…)`로 바꿨다. 홈의 잘못은 첫 병합 전(`8837ca0d5`)부터 이 브랜치에 있었다 |
| `photo_pages.metadata` | 객체가 아닌 설정(`[]`)을 이 브랜치의 `State`가 빈 설정으로 읽었다. 이제 오류이므로 줄기의 `unstarted`가 그 프로젝트를 이름과 함께 알린다 |
| `live_copies.py`, `notice_follow.py`, `decision_records._published` | 변화 감지가 잠깐 답하지 못하면 새로 묻는 합격은 재검이다. 이미 준 파일과 통보는 그대로 두고, 1분 간격의 확인에서 두 번 이어서 답이 없으면 옮기고 정정한다(`drift_watch.silence_round`, 설정을 읽지 못할 때의 `pass_stops.settings_round`와 같은 규칙). 사람의 불합격은 기다리지 않는다(`Stops.momentary`). 설명서에 적었다 |
| `drift.py` | 모양이 다른 기록 하나가 날짜별 집계 전체를 멈추지 않는다. 이름을 남기고 그날의 수에서 뺀다. 측정값만 읽을 수 없으면 세고, 그날은 `unknown`이다 |
| `drift_watch.py` | 읽을 수 없는 기록은 이름을 남기고 판정 없는 사진으로 센다. 몇 장은 아무것도 바꾸지 않고, 많으면 그 입력은 닫힌다 |
| `decision_records.uninterpreted` | 이름이 문자열이 아닌 기록도 이름을 남긴다 |
| `field_evidence.defect_stands`, `field_reviews` | 해석할 수 없는 기록은 이름을 남기고 나머지를 계속한다 |

## R7-3: 시작할 때 프로젝트마다 하는 일

이 브랜치가 시작에 더하는 일은 변화 감지의 첫 확인 하나다. 프로젝트마다 자기 작업에서 돌고 시작은 30초까지만 기다린다. 오류가 난 프로젝트는 로그에 폴더 이름과 원인을 남기고, 그 입력만 닫힌다(모든 출구에서 재검). 다른 프로젝트는 열린다. 서버를 다시 시작하지 않아도 다음 회차에 다시 확인한다. 설정을 읽을 수 없는 프로젝트를 화면에 알리는 일은 줄기의 `unstarted`가 한다. 시험은 `test_drift_join_2026_12_23.py::test_a_project_that_raises_at_the_start_closes_only_its_own_inputs`이다. 두 프로젝트로 서버를 실제로 시작하고, 기록, 설정, 프로젝트 파일의 세 가지 오류를 본다.

## 기대가 바뀐 시험

| 시험 | 바뀐 기대 | 규칙 |
|---|---|---|
| `test_review_claude_drift_2026_12_22.py`: `a_live_pass_withheld…` | 사람이 합격으로 판정하면 파일이 `합격` 폴더로 가고, 되돌리면 `재검`으로 돌아온다. 전에는 `재검`에 남았다 | 복사 폴더는 사람의 합격도 따라간다 |
| 같은 파일: `a_repeated_pass_withheld…` | 첫 파일은 사람의 합격을 따라 `합격`에 있다. 보류된 두 번째 파일은 전처럼 `재검`이다 | 같음 |
| `test_field_misses.py`: `a_defect_opinion_counts…[history19]` | 놓침 → 놓침 아님. 이의를 되돌린 사람의 그 전 불합격도 지난 일이고, 다른 사람은 자기 불합격을 되돌렸다 | 10절 |

준비 단계만 바뀌고 단언은 그대로이거나 늘어난 시험:

| 시험 | 바뀐 준비 |
|---|---|
| `test_field_misses.py`: 동의를 쓰는 4건 | 동의에 그 사람의 판정(`verdict`)을 적는다(J2) |
| `test_review_claude_drift_2026_12_22.py`: `a_project_that_does_not_answer…` | 저장할 것이 있는 확인으로 만들었다. 저장할 것이 없으면 잠긴 프로젝트도 계속 감시된다는 단언을 더했다 |
| `test_crosscheck_drift_round2_2026_12_22.py`: `second_process_during_rename` | 게시하는 동안 아무도 기록을 쓸 수 없다는 단언을 더했다. 변화를 보여 주는 사진은 그 뒤에 기록한다 |
| `test_crosscheck_drift_round3_2026_12_22.py`: `interrupted_upgrade_and_recount` | 업그레이드는 다른 프로세스이므로 열어 본 기억(`forget`)을 지운다 |
| `test_one_verdict_at_every_exit.py`: `no arrival kept` | 손으로 바꾼 검사 파일을 원장이 따라온 것으로 한다(`followed`). 출구 표에 `live_copies._standing` 행을 더했다 |

## 예상 실패 표시

이 병합으로 없앤 표시는 없다. R11, T12, 철회한 추첨 두 건은 위의 첫 병합 표의 이유로 남긴다.

## 덧붙인 지시의 줄마다 (`ADDITIONS-2026-12-23.md`)

| 줄 | 처리 |
|---|---|
| 35 끝난 보류 중의 사진을 사람이 합격으로 판정 | 함. 합격은 서고 유리한 근거로 세지 않는다 |
| 40 보류를 `pass_stops`로 | 함 (`change_watch`) |
| 42 의견은 `opinions.py`로만 | 함 |
| 61 V12, 사진을 열지 않고 정리하는 시험 | 해당 없음. 그 파일에 이 이유로 실패하는 시험이 없다 |
| 144 현재 판정은 하나 | 함 |
| 184, 339, 763, 773 | 알림. 할 일 없음 |
| 271, 481, 679, 755, 806, 947, 1048 | 줄기를 만드는 사람의 줄. 679: 이 브랜치가 새로 저장하는 파일은 `drift-watch.sqlite`이며 백업 목록에 들어야 한다. 806: `copy_watch_results`에서 내 `drift_gate.commit`이 `staged.publish`를 감싸야 한다 |
| 425 마지막 통보는 현재 판정과 같다 | 함. 보류, 비교 기준 없음, 접수 때의 상태 없음은 출구 표의 행이고 통보도 재검이다. 잠깐의 침묵에는 정정이 나가지 않고 두 번째 확인부터 나간다는 시험을 더했다. 이 브랜치의 다른 시험은 받는 쪽의 마지막 통보를 보지 않는다 |
| 439 역할과 무관한 숫자 | 해당 없음. 역할마다 다른 수를 기대하는 시험이 없다 |
| 999, 1112 기록 하나의 오류 | 함. 위의 `drift.py`, `drift_watch.py` |
| 1016, 1044 점수와 판정 항목이 없는 비교 기준 | 남김. 글에 "아직 요청이 아니다"라고 적혀 있고 fx-evalinput-1의 차례에 속한다 |
| 1114 R7-3 | 함. 위의 절 |
| 1132 다시 평가 | 업그레이드 뒤의 해결책으로 권하는 문장은 없다. 가까운 문장은 `docs/manual/drift-watch.md`의 "평가 사진을 늘려 다시 평가하십시오"(비교할 항목이 하나도 없을 때) 하나였다. 코드로 확인하니 틀린 문장이라 셋째 병합에서 고쳤다(아래) |
| 모든 브랜치: `override=True`는 화면이 보낼 때만 | 확인함. 이 브랜치의 새 시험은 보내지 않는다. `test_crosscheck_verdict_second_2026_12_19.py`의 두 곳은 판정이 없고 모델이 판정한 사진이라 화면도 보낸다 |

## 시험 결과 (둘째 병합)

제품 코드와 시험은 `01c9461c1`이 마지막이다. 그 뒤의 커밋은 이 보고서만 바꾼다. **전체 백엔드 시험은 돌리지 않았다.** 이 Mac에서는 아무 시험도 돌리지 않았다.

| 레인과 실행 | 코드 | 범위 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---|---|---|---|---|---|
| mvg pytest 51308098460 | `36cc81e3c` | 이 브랜치, 줄기, 이번 차례에 바뀐 시험 파일 | 2,319 | 25 | 41 | 12 |
| mvg pytest 51325266923 | `01c9461c1` | 바뀐 코드를 읽는 나머지 파일, 위에서 실패한 파일 전부, 고친 코드를 읽는 파일: 75개 | 3,131 | 1 | 39 | 11 |
| mvg engine 51338039958 | `9dfd98bf5` | 실제로 학습하는 파일 5개 | 136 | 0 | 0 | 2 |
| mvg web 51340644294 | `9dfd98bf5` | 형 검사, 문법 검사, 단위 시험, 묶음 | 성공 | 0 | | |
| mvg browser 51341277163 | `9dfd98bf5` | `drift-watch`, `operation`, `review-state`, `line`, `field` | 41 | 0 | 0 | 0 |
| mvg http 51341823182 | `9dfd98bf5` | `apply`, `review-state`, `line-review`, `line`, `viewer`, `field`, `operation`, `crosscheck-drift` | 24 | 0 | 0 | 0 |
| mvg pytest 51350518824 | `c63b40a4f` | 첫 실행에만 있던 파일 39개를 마지막 코드에서 다시 | 1,130 | 0 | 3 | 12 |
| mvg team 51349245497 | `9dfd98bf5` | `waiting-pass`, `second-check` | 4 | 0 | 0 | 0 |
| mvr | `9dfd98bf5` | 공개 레인이 받지 않는 파일 2개와 `test_drift_join_2026_12_23.py` | 20 | 0 | 1 | 0 |

- 첫 실행의 실패 25건은 모두 고쳤고 둘째 실행에서 통과했다. 원인: 폴더를 잃은 설정 복사본 9건, 빈 설정으로 읽힌 `[]` 1건, 줄기의 규칙이 바꾼 기대나 준비 11건, 출구 표에 없던 행 1건, 새 시험의 준비 3건.
- 둘째 실행의 실패 1건은 `test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`이며 공개 레인의 알려진 실패 목록에 있다.
- 둘째 실행과 셋째 실행(51350518824)을 합하면, 이번 차례에 고른 백엔드 시험 파일이 모두 마지막 제품 코드에서 돌았다.
- 첫 병합의 실패 13건은 모두 사라졌다.
- 병합 뒤 통과할 것으로 적혀 있던 화면 시험(`waiting-pass`, `review-state`, `apply`, `viewer`의 20 MP, `line-review`, `line`의 기간)은 위의 두 레인에 들어 있다. `waiting-pass.spec.ts`는 `web/e2e-http`가 아니라 `web/e2e-team`에 있다. `oriented.spec.ts`는 돌리지 않았다.
- 서버의 출력 파일은 `/tmp/rc-drift-1/`에 있다: `test_review_security_third_c_fx_verdictout_1_2026_12_23.txt`, `test_review_security_third_fx_verdictout_1_2026_12_22.txt`, `test_drift_join_2026_12_23.txt`, `drift_gate.txt`, `quiet_ledger_2026_12_23.txt`, `test_v2_drift.txt`, `test_unproven_photo.txt`, `test_settled_agreement_2026_12_23.txt`, 고친 시험의 `fix1.txt`~`fix8.txt`. 같은 폴더의 `drift_join_2026_12_23.txt`와 `drift_join_records.txt`는 고치기 전의 실패를 담고 있다.

# 침묵한 감시의 수정과 셋째 병합: 줄기의 마지막 상태 `d07536ddf`

## 수정 (`a6a34b1cc`)

- 감시가 답하지 못하는 동안 이미 준 합격을 그대로 두는 것은, 그 밖에 합격을 끝내는 것이 없을 때뿐이다(`Stops.momentary`). 같은 사진을 사람이 다른 검사에서 불합격으로 판정했으면 파일도 통보도 기다리지 않는다. 파일, 통보, 보내기 직전의 확인(`_published`)이 같은 질문을 쓴다.
- 감시의 답을 기다리는 기록은 `notice_look`에 남고, 바뀐 설정의 비교는 그 기록을 지나가지 않는다(`notice_follow.WAITS`).
- 60초(`LASTS`)를 없앴다. 설정을 읽지 못할 때와 같은 규칙이다: 1분 간격의 확인에서 두 번 이어서 답이 없으면 잠깐이 아니다(`drift_watch.silence_round`). 확인이 1분마다이므로 실제 길이는 1분에서 2분이고, 멈춘 감시가 침묵으로 세지기까지 최대 10초(`drift_gate.STALL`)가 앞에 붙는다. 설명서에 적었다.
- 침묵은 프로젝트 폴더의 실제 경로로 센다. 폴더가 링크여도, 확인할 때마다 오류가 나도 끝난다.

## 충돌, 덩어리마다

| 파일 | 고른 것 |
|---|---|
| `calibration.py` | 이 브랜치의 머리말(양품임을 증명하지 못한 사진)에 줄기의 `field_evidence.assigned` |
| `decision_records._published` | 줄기의 `settings()`와 `unreadable()` 출구 둘을 두고, 그 뒤에 `stops.momentary`를 묻는다. 이 브랜치의 `settings`(설정 값)는 질문이 `Stops`로 옮겨 가서 필요 없다 |
| `drift.queue_alerts` | 줄기의 `unstarted.logged` 안에서 `Busy`만 조용히 넘긴다 |
| `drift_watch.py` | 이 브랜치의 창과 번호. 접수 시각과 배정은 `assigned`로 읽는다. 해석할 수 없는 배정을 가진 기록은 판정 없는 사진으로 센다 |
| `field_reviews.sync` | `assigned(item)`과 `stream=ANY_INPUT` |
| `inspection.label_now` | 이 브랜치의 마지막 확인에 줄기의 `pass_stops.starting(project)`을 더했다 |
| `notice_follow.py` | 줄기의 읽을 수 없는 기록과 없어진 기록의 규칙(`left join`, `ODD`, `KNOWN`)에 `WAITS`를 더했다 |
| `operation_trends.py` | `would_pass`는 `field_evidence.model_passed`로 옮겼으므로 지웠고, 그 함수와 `missed_defect`가 `assigned`를 읽는다 |
| `pass_stops.py` | `odd`와 `watch_closed`를 모두 두었다. `_given(record, *, kept=True)`에 `intake`가 들어간다. 두 `Pass(...)`가 `assigned`를 읽는다 |

## 충돌하지 않았지만 고친 것

- `field_evidence.summarize`: 이력을 읽을 수 없는 기록(`decision_records.legible`)은 양품 근거도, 잡은 불량도 되지 않는다. 같은 부품의 다른 사진도 그 부품을 근거로 만들지 못한다. 사람이 찾은 불량은 여전히 놓침으로 센다. `defect_stands`의 답은 줄기의 것 그대로다.
- `notice_follow._queue`: 비교와 저장 사이에 감시가 침묵하면 저장하지 않고 같은 기록을 다시 비교한다.
- `live_copies._compare`: 줄기의 `earlier` 건너뛰기는 합격인 파일만, 침묵의 건너뛰기는 재검이 된 파일만 보므로 서로 가리지 않는다. 이전 버전의 파일로도 시험한다.
- `backend/team_restore.py`: 감시의 저장소 `drift-watch.sqlite`를 결정 기록처럼 SQLite로 복사하고 그 저널은 백업에 넣지 않는다. 감시가 1초에 여러 번 쓰므로, 파일을 그대로 읽던 백업이 그 사이 없어진 저널 때문에 실패했다(공개 레인 실행 51383603911의 실패 1건). 백업 목록을 정하는 일은 그 브랜치의 차례에 남는다.
- `docs/manual/drift-watch.md`: 비교할 항목이 하나도 없을 때 "평가 사진을 늘려 다시 평가"하라는 문장은 틀렸다. `다시 평가`는 학습할 때 나눠 둔 시험 사진만 다시 계산해 따로 저장하고, `비교 기준 만들기`는 처음 평가를 읽는다. 양품 사진을 더해 새로 학습한 모델을 지정하라는 문장으로 바꾸고 시험으로 고정했다(`test_v2_model_manifests.py`).

## 시험 결과 (셋째 병합)

제품 코드와 시험은 `96dcdb50c`가 마지막이다. **전체 백엔드 시험은 돌리지 않았다.** 이 Mac에서는 아무 시험도 돌리지 않았다.

| 레인과 실행 | 코드 | 범위 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---|---|---|---|---|---|
| mvg pytest 51363790885 | `a6a34b1cc` | 수정한 코드를 읽는 파일 | 1,267 | 0 | 39 | 0 |
| mvg pytest 51383603911 | `188147fea` | 줄기, 이 브랜치, 병합이 바꾼 시험 파일 65개 | 2,456 | 1 | 43 | 12 |
| mvg pytest 51406126189 | `188147fea` | 바뀐 코드를 읽는 나머지 파일 94개 | 1,666 | 0 | 0 | 20 |
| mvg pytest 51437319808 | `96dcdb50c` | 백업, 복원, 변화 감지 파일 33개 | 700 | 0 | 1 | 1 |
| mvg web 51426198832 | `96dcdb50c` | 형 검사, 문법 검사, 단위 시험, 묶음 | 성공 | 0 | | |
| mvg browser 51427022226 | `96dcdb50c` | `drift-watch`, `operation`, `review-state`, `line`, `field` | 41 | 0 | 0 | 0 |
| mvg http 51427650499 | `96dcdb50c` | 둘째 병합의 8개와 `today-single` | 27 | 0 | 0 | 0 |
| mvg team 51432907067 | `96dcdb50c` | `waiting-pass`, `second-check` | 4 | 0 | 0 | 0 |
| mvg engine 51434073439 | `96dcdb50c` | 실제로 학습하는 파일 5개 | 136 | 0 | 0 | 2 |
| mvr | `188147fea` | 공개 레인이 받지 않는 파일 2개 | 6 | 0 | 1 | 0 |

- 실패 1건은 이 브랜치의 결함(백업과 감시 저장소의 저널)이었고 `96dcdb50c`에서 고쳤다. 그 시험은 51437319808에서 통과했다.
- 51437319808은 결과 없이 끝난 51422007954(공개 레인의 기계가 15분 뒤 종료됨)를 프로세스 하나로 다시 돌린 것이다.
- `oriented.spec.ts`와 다른 화면 시험은 돌리지 않았다.

# 넷째 병합: 고친 줄기 `81e258836`

## 충돌, 덩어리마다

| 파일 | 고른 것 |
|---|---|
| `calibration._reject_counts` | 이 브랜치의 양품 본문 열에 줄기의 `UNSUPPORTED_GOOD`를 더했다 |
| `decision_records.py` | 불러오는 이름만 겹쳤다. `history_entries`와 `opinions`를 모두 둔다 |
| `field_reviews.sync` | 줄기의 `countable`과 `_rebuild`를 두고 `current_controls`에 `stream=ANY_INPUT`을 넘긴다. 손상된 배정은 이름 바꾸기 목록에 넣지 않는다 |
| `field_evidence.py` | `assignments`는 줄기의 `countable`, `_assignments`는 이 브랜치의 발췌에 줄기의 `unsupportedGood`. 놓침의 덩어리(`_charged`, `unknown`, 이력을 읽을 수 있는지)는 이 브랜치의 것이다 |
| `notice_follow._passes` | 한 차례 기다리는 파일이면 `WAITS`로 답한다. 그 기록과 비교하던 자리가 남는다 |
| `opinions.py` | 양쪽 함수를 모두 둔다 |
| `pass_stops._kept` | 값 셋을 돌려주고, 폴더는 `store.run_file`로 묻는다 |
| `test_field_evidence.py` | 줄기의 `say`, `confirm`과 이 브랜치의 `WATCH_OFF` |

이 브랜치의 덩어리에 옮긴 줄기의 규칙: 모델이 합격으로 보았는지를 배정에서 읽는 것은 `missed_defect`(`model_passed`)에, 맨 처음 버전에 없던 `automaticPass`를 읽는 것은 `passed_automatically`에, 근거 없는 양품을 세지 않는 것은 `summarize`의 이 브랜치 덩어리 바로 앞에 있다.

## 충돌하지 않았지만 고친 것

- `field_evidence.summarize`: 라인 기록에는 사진 기록의 `event`와 `pid`가 없다. `_history_read`가 라인 기록은 `history_entries.of_line`에, 사진 기록은 `legible`에 묻는다.
- `field_evidence.assign`: 같은 사진의 손상된 배정은 추첨도 묶음도 물려주지 않고, 접수를 멈추지도 않는다.
- `drift_watch.earlier_passes`: 열리지 않는 검사는 이름을 남기고 그 합격만 보낼 수 없는 것으로 센다. 다른 검사의 합격은 그대로 나열하고 보낸다.
- 이 브랜치가 배정에 더한 `config.watchHeld`를 읽는 쪽(`field_evidence._TEXTS`)과 생성 시험의 목록(`SETTINGS`)에 손으로 넣었다.
- `docs/manual/drift-watch.md`: 감시가 멈춘 1분에서 2분 사이에 생긴 다른 중지가 언제 적용되는지 한 문장을 더했다.

## 시험의 준비만 바꾼 것

줄기는 한 사람의 결정을 `history_entries` 한 곳에서 읽고, 온전하지 않은 기록은 세지 않는다. 손으로 쓴 기록을 `whole_records.drawn`과 온전한 항목으로 바꾸었다: `test_field_misses.py`, `test_unproven_photo.py`, `test_crosscheck_existing_drift_2026_12_22.py`, `test_crosscheck_drift_2026_12_20.py`, `test_crosscheck_drift_round3_2026_12_22.py`, `test_review_claude_drift_2026_12_22.py`, `test_crosscheck_mutation_2026_12_17.py`, `test_inspection_carry.py`, `test_legacy_decision_projection.py`. `test_field_evidence.py`의 `say`는 되돌리기를 되돌리기로 쓴다.

`test_unreadable_files_2026_12_24.py`의 준비도 고쳤다. 서비스가 원장을 쓰는 중에 시험이 원장의 바이트를 읽고, 망가뜨리고, 되돌려 놓았다. 디스크가 느리면 되돌린 파일이 가끔 정말로 망가졌고, 서비스는 그 프로젝트를 옳게 계속 멈추어 두었다. 이제 시험은 그동안 원장의 배타 잠금을 쥔다. 디스크 동기화를 늦춘 개발 서버에서 고치기 전에는 40건 중 1건이 그렇게 실패했고, 고친 뒤에는 108건이 모두 통과했다. 공개 레인의 두 실패는 기록이 남지 않아 같은 원인이라고 미루어 판단한 것이다.

기대를 바꾼 것은 셋이다.

- `test_field_misses.py::test_the_excerpt_and_the_whole_record…`: 모델이 무엇이라 했는지 없는 배정은 이제 배정이 아니므로 발췌에 나오지 않는다. 시험은 그 수를 정확히 센다.
- `test_history_entries_2026_12_24.py::every_value`(b, c, d 파일도 쓴다)의 표 `STILL_A_MISS`: 불합격으로 판정한 사람이 자기 이름으로 거두지 않았고, 이름이 있는 두 사람이 그 뒤에 양품이라고 분명히 말하지도 않았으면, 둘째 확인을 끈 프로젝트에서 합격이 서더라도 그 불합격은 놓침으로 남는다(`opinions.defect_opinion_stands`). 그 기록의 양품은 모델의 근거로 세지 않는다. 줄기의 시험은 이것을 근거로 셌다.
- `test_crosscheck_join_recheck_6_2026_12_24.py::test_which_word_the_second_person_agreed_with[0]`: 같은 규칙으로 1에서 0이 되었다.

## 시험 결과 (넷째 병합)

제품 코드는 병합 커밋 `5f5d4c610`이 마지막이고 그 뒤의 커밋은 시험과 이 보고서만 바꾼다. 시험은 `3eb7f2121`이 마지막이다. **전체 백엔드 시험은 돌리지 않았다.** 이 Mac에서는 아무 시험도 돌리지 않았다.

| 레인과 실행 | 코드 | 범위 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---|---|---|---|---|---|
| mvg pytest 51523233888 | `5f5d4c610` | 이 브랜치가 고친 시험 파일 28개 | 1,181 | 7 | 32 | 0 |
| mvg pytest 51528149902 | `5f5d4c610` | 양쪽이 바꾼 나머지 28개 | 1,196 | 3 | 28 | 2 |
| mvg pytest 51543092634 | `c9c0a3daa` | 고친 파일과 그 준비를 쓰는 파일 38개 | 1,396 | 5 | 21 | 3 |
| mvg pytest 51557324241 | `41b35a57d` | 넓은 묶음의 둘째 절반 66개 | 1,148 | 0 | 6 | 6 |
| mvg pytest 51562378950 | `3eb7f2121` | 넓은 묶음의 첫 절반과 위에서 실패한 파일 71개 | 1,452 | 1 | 4 | 25 |
| mvg web 51579171484 | `3eb7f2121` | 형 검사, 문법 검사, 단위 시험, 묶음 | 성공 | 0 | | |
| mvg browser 51579818704 | `3eb7f2121` | `drift-watch`, `operation`, `review-state`, `line`, `field` | 41 | 0 | 0 | 0 |
| mvg http 51580300912 | `3eb7f2121` | 셋째 병합의 9개 | 27 | 0 | 0 | 0 |
| mvg team 51586820775 | `3eb7f2121` | `waiting-pass`, `second-check` | 4 | 0 | 0 | 0 |
| mvg engine 51587907278 | `3eb7f2121` | 실제로 학습하는 파일 5개 | 137 | 0 | 0 | 2 |
| mvg assistant 51590900962 | `3eb7f2121` | 도우미 화면 5개 전부 | 43 | 0 | 0 | 0 |
| mvr | `3eb7f2121` | 공개 레인이 받지 않는 파일 2개 | 6 | 0 | 1 | 0 |

- 앞의 세 실행의 실패 15건은 모두 시험의 준비이거나 위에 적은 기대였고, 뒤의 실행에서 모두 통과했다. 제품 코드를 고친 것은 없다.
- 51562378950의 실패 1건은 `test_crosscheck_allowed_folders_2026_12_20.py::TestInstall::test_tls_and_supplied_pair`이며 공개 레인의 알려진 실패 목록에 있다.
- 51515854204(56개)와 51554063843(69개)은 프로세스 셋으로 돌다가 공개 레인의 기계가 종료되어 결과가 없다. 같은 파일을 나누거나 프로세스 하나로 다시 돌렸다.
