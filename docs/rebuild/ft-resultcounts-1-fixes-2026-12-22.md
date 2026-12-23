# 집계 교차 점검의 조치 보고 (2026-12-22)

대상은 [교차 점검](crosscheck-resultcounts-2026-12-22.md)의 지적 열네 건과 평가 검토 7번입니다. 정의와 이유는 [설계 문서](ft-resultcounts-1-2026-12-22.md) 6절과 7절에 있습니다. 판정, 기준, 임계값, 판정에 쓰는 수는 바꾸지 않았습니다.

## 지적별 상태

| 지적 | 상태 | 남은 일과 맡은 곳 |
|---|---|---|
| C3, C4, C5, C6, C7, C9, C11, C13, C14 | 고침 | 해당 시험 13건의 예상 실패 표시를 지웠고 모두 통과. 다만 C9 시험은 마지막 확인을 2026-12-22에 뺐으므로 그 통과가 지적을 확인하지 않음. 지적은 웹 시험 `useDecisions.crosscheck.test.ts`(`remaining`이 200인지 확인)가 확인함 |
| 화면 스타일 점검(`hygiene.test.ts`) | 고침 | 없음 |
| C1, C2 | 닫힘 | 줄기 기반(`eb22b4286`)을 합쳐 17건이 모두 통과하고 예상 실패 표시를 지움 |
| C8, C10 | 닫힘 | 2026-12-23의 결정으로 모든 독자가 같은 수를 봄. 마지막 절에 적음 |
| C12 | 맡은 곳에 남김 | 합격 관문을 맡은 작업이 통합 뒤에 다룸 |

받아들이지 않은 지적은 없습니다. 합친 뒤에 남은 예상된 실패는 C12 한 건입니다.

두 번째 사람을 기다리는 합격은 출구 규칙(`pass_stops`)이 재검으로 읽고, `review_counts.inspected`는 그 값을 그대로 셉니다. 도우미의 진행 표시(`web/src/assistant/inspectionProgress.ts`)는 확인 대기에 들어 있지 않은 두 번째 확인만 따로 알립니다.

### 판단한 것

- 두 번째 확인을 기다리는 첫 합격은 확인 대기 하나로 셉니다. 첫 불합격은 불합격으로 둡니다. 확인 대기로 옮기면 놓친 불량이 덜 보입니다.
- 종류 분류 검사에서 두 번째 사람을 기다리는 첫 분류는 확인 대기로 세지 않습니다. 공용 판정 함수와 같습니다.
- 삭제한 검사의 목록에는 `삭제 당시 확인 대기 N장`이라고 적습니다. 지금 확인할 일이 남은 수로 읽히지 않게 하기 위해서입니다.
- 사진 한 장이 재검으로 돌아간다는 문장의 `재검 대기`는 그대로 두었습니다. `messages.evaluation.ts:114`는 평가표 작업의 몫이라 고치지 않았습니다.
- `evaluation_sheets.py:563`은 두 번째 사람을 기다리는지를 `inspected`에 넘기지 않습니다. C3의 고침은 `initial_verdict`를 거쳐 적용됩니다.
- 사용 설명서의 검사자 쪽 화면 그림 하나에는 예전 이름이 남아 있습니다.

## 두 파일에서 바꾼 줄

줄 번호는 이 브랜치 기준입니다.

- `backend/api/v2/pass_progress.py`: 53–54, 130–134, 142–143, 173, 184–198, 200–201, 204–205, 212–215, 222, 274–275, 281–282, 284–285, 그리고 쓰지 않게 된 `import json` 삭제.
  - `hasRecords`(C7), 읽지 못한 근거의 구분과 한 번만 읽은 근거(C6), 분모가 없는 놓침(C11), 관문의 표본에 든 부품만 세는 속도(C5).
- `backend/api/v2/operation_trends.py`: 83–90, 92–101, 153–154, 180, 252–255, 258–261, 290–291, 294–296.
  - 처음 판정의 보존과 되돌리기(C3), 색인 개정 번호 7→8.

## 첫 판정을 가리는 함수를 부를 자리 (C8, C10)

- C8: `routing_forecast` 경로가 `pass_progress.build`의 결과를 답하는 곳. `progress.fieldMissed`와 여기서 나온 `raised`, `required`, `pace`, `field.missed`를 함께 가려야 합니다. `fieldMissed`는 `pass_progress.py:276`에서 들어갑니다. 가릴 사람은 `access.py:96`의 `review_reader`입니다.
- C10: 삭제한 검사의 요약을 저장하는 `lifecycle.py:612`와, 그 요약(`info["summary"]`)을 답하는 `inspection.py:1729-1749`(`_inspection_page`).

## 본선을 병합할 때 할 일

앞서 적었던 세 가지(정리 시험, `operation_trends.py`의 두 호출, 예상 실패 표시)는 마지막 절의 병합에서 마쳤습니다. 아래 한 가지가 남습니다.

### 사진 없는 재검을 처리로 닫았을 때 (`handled`)

처리로 닫은 재검은 판정한 사진과 `counts.REVIEW`에는 남고 확인 대기에서만 빠집니다. 고칠 자리는 다음과 같으며, 각각 시험을 더합니다.

- `review_counts.inspected`: 확인 대기와 수율에서 빠짐
- `report_tables.make_inspection`, `report_cover.py`, `report_sorting.py`, `report_sample.py`
- `operation_trends.py`: 확인 대기, 보류 목록, 삭제한 검사, 라인 재검
- `evaluation_sheets.py:563`에서 `inspected`를 부르는 곳 (평가표 작업)
- `web/src/assistant/inspectionProgress.ts`의 `buckets()`: `counts.REVIEW`와 `reviewCount`가 같아야 한다는 조건을 `REVIEW ≥ 확인 대기`로 바꿈. 그대로 두면 수량을 확인할 수 없다고 답함
- 용어집의 `확인 대기`와 설명서 `reports.md`

`useDecisions.ts`, `ReviewMode.tsx`, 홈 요약은 `isPending`과 `reviewCount`를 읽으므로 따로 고치지 않아도 됩니다.

## 이번 출시의 정리 규칙이 닿는 자리

규칙은 넷입니다. (1) 합격은 다른 기록으로 이어받지 않고 불합격만 이어받습니다. (2) 되돌리면 재검으로 돌아가고 합격이 되살아나지 않습니다. (3) 두 번째 확인은 끄거나 모든 합격에 적용하며 비율과 추첨이 없습니다. (4) 두 번째 사람이 앞선 판정을 보지 않았다고 주장하지 않습니다.

이 브랜치는 네 가지에 기대는 기능을 새로 만들지 않았습니다. 아래는 본선에서 이을 자리입니다. 파일은 따로 적지 않으면 `backend/api/v2/` 아래입니다.

| 규칙 | 자리 | 할 일 |
|---|---|---|
| 1 | `operation_trends.py` `repeated_decision`, `initial_verdict` | 이어받은 판정을 처음 판정으로 세지 않는 함수. 불합격과 예전 기록에 계속 필요하므로 그대로 둠 |
| 1 | `web/src/messages.assistantLocal.ts:327` `inherited`, 용어집 `이전 판정을 이어받음`, 설명서 `inspector.md:83` | 문구를 불합격만 이어받는 것으로 바꿈 |
| 2 | `operation_trends.py` `_reconcile(keep_first)`, `record`, `initial_verdict`, `report_tables.py` `held_at_intake` | 되돌려도 처음 판정은 바뀌지 않는다는 규칙. 새 규칙과 맞으므로 그대로 둠 |
| 2 | `review_counts.py` `inspected` | 되돌린 사진은 지금 판정이 재검이면 확인 대기로 셈. 고칠 것 없음 |
| 2 | `web/src/assistant/decisionApproval.ts:139,243`(`undoPass`), `messages.assistantLocal.ts:319-333`(`sameUndo`, `undoPass`, `automatic`) | 합격이나 자동 판정으로 돌아간다는 안내가 틀리게 됨. 재검으로 돌아간다고 바꿈. 이 브랜치가 쓴 문장은 아님 |
| 3 | `review_counts.py` `verdict_now(awaiting)`, `inspected`의 넷째 값 | 지움. 부르는 곳이 없었고, 현재 판정은 `pass_stops`가 정함 |
| 3 | `review_claims.py` `second_key`, `inspection_check_outcome(s)`, `check_settings` | `secondCheckPercent`를 읽음. 켬과 끔으로 바꿈. `check_settings`는 홈과 검사 화면이 한 시점으로 세는 데 쓰므로 새 설정 값도 넣어야 함 |
| 3 | `routing_forecast.py` `forecast`(215), `field_evidence.py` `current_controls`(210) | 표본 확인 비율과 `secondCheckPercent` 중 큰 값을 씀. 두 번째 확인을 여기서 빼고 표본 확인 비율만 남김 |
| 3 | `routing_forecast.py` `reject_draw`, `field_batch`, `review_counts.py` `routed_counts(percent)`, `pass_progress.py` `opened` | 위에서 구한 비율을 받음. 표본 확인 비율로는 계속 필요함. 켜져 있을 때 합격마다 드는 두 번째 확인은 `사람이 확인할 양`에 들어 있지 않음 |
| 3 | `report_tables.py` `make_inspection`(767-778, 878), `web/src/assistant/inspectionProgress.ts` | 두 사람 확인의 대상, 대기, 동의 장수. 비율 없이 장수만 쓰므로 그대로 쓸 수 있음 |
| 3 | `web/src/messages.routing.ts:91,150`, `messages.evidence.ts:421,457`, `messages.assistantLocal.ts:346`, 용어집 `표본 확인`과 `두 사람 확인`, `reports.md:70` | 비율과 추첨을 말하는 문구를 바꿈 |
| 4 | `review_claims.py` `check_settings`, `blind_reader`, `hidden_checks`, `inspection.py`의 `_status_at_one_moment`, `_inspection_page` | `secondCheckBlind`에 따라 가림. 가림을 보장한다고 말하는 곳은 없음 |
| 4 | 이 문서의 C2, C8, C10과 해당 시험 | 가림 자체를 다룸. 근거 규칙의 다음 부분과 함께 다시 정함 |

`report_tables.py`의 `blind_sample`은 무작위 표본에 모델 판단을 보이지 않는 표시입니다. 두 번째 확인과는 관계가 없습니다.

시험 가운데 `test_review_counts.py`와 `test_crosscheck_resultcounts_2026_12_22.py`는 `secondCheckPercent`를 0과 100으로만 바꿉니다. 끔과 켬으로 옮기면 됩니다.

## 전체 시험에서 이 브랜치로 분류된 항목

- **하위 프로세스의 분리(`photo_identity.py:51`): 고침, 커밋 `94809b767`.** 고치기 전의 파일로 `test_every_owned_child_is_launched_through_session_isolation`이 실패하고 고친 뒤에 통과하는 것을 확인했습니다. 파일은 평가표 브랜치의 커밋 `23a2a6bb6`에서 왔고 병합으로 이 브랜치에 들어왔습니다. 평가표 브랜치에서 따로 고치면 같은 줄이 겹칩니다.
- Windows의 낮은 우선순위는 이제 그 프로세스가 스스로 정합니다. Windows에서 실행해 보지는 않았습니다.
- 글자 인코딩: 이 브랜치에 해당하는 줄이 없고 `test_service_text_encoding.py`가 통과합니다.
- 같은 줄에 있는 `backup_drill.py:210`과 `upgrade_readiness.py:201`은 목록대로 `ft-adminops-1`의 몫이며 이 브랜치에는 없습니다.

## 시험

`mvg`는 GitHub Actions, `mvr`는 개발 서버, `mvl`은 이 Mac입니다. 백엔드 전체 시험은 돌리지 않았습니다.

| 시험 | 실행 | 대상 | 통과 | 실패 | 예상된 실패 | 건너뜀 |
|---|---|---|---:|---:|---:|---:|
| 관련 백엔드 23개 파일 | `mvg` 51140795537 | `c457e1861` | 602 | 0 | 21 | 2 |
| 웹 형식·문법 검사, 단위 시험, 빌드 | `mvg` 51168893319 | `949e12453` | 2,080 | 0 | 0 | 0 |
| 가짜 서버 브라우저 17개 파일 | `mvg` 51150146964 | `c457e1861` | 170 | 0 | 0 | 0 |
| 팀 서버 브라우저 5개 파일 | `mvg` 51142475822 | `c457e1861` | 18 | 1 | 0 | 0 |
| 실제 서버 브라우저 13개 파일 | `mvg` 51154538033 | `c457e1861` | 51 | 4 | 0 | 1 |
| 고친 `lifecycle.spec.ts` | `mvg` 51169702195 | `949e12453` | 1 | 0 | 0 | 0 |
| 학습이 오래 걸린 실제 서버 브라우저 15건 | `mvr` | `0b4f923fc`, `94809b767` | 13 | 2 | 0 | 0 |

`c457e1861` 뒤로 바뀐 것은 삭제한 검사의 문구 하나, 관리자 설명서의 한 문장, 시험 두 파일입니다. 예상된 실패 21건은 이 교차 점검의 20건과 평가표 교차 점검의 1건입니다.

실패한 시험은 다음과 같습니다.

| 시험 | 실행 | 원인 |
|---|---|---|
| `roles.spec.ts:557` | 팀 서버 | 그 기계에 이상 탐지 엔진이 없어 프로젝트를 만들지 못함(409). 개발 서버에서는 `8f6f4d178`로 통과 |
| `lifecycle.spec.ts:28` | 실제 서버, 개발 서버 | **이 브랜치의 결함.** 이름을 하나로 바꾸면서 삭제한 검사에 지금 확인할 일이 남은 것처럼 적음. `f53708e32`와 `949e12453`에서 고침 |
| `operation-samples.spec.ts:9`, `operation-review-order.spec.ts:6` | 실제 서버 | 기준 커밋에서도 그 기계에서 실패하는 시험. 개발 서버에서는 통과 |
| `evaluation-sheet.spec.ts:195` | 실제 서버(두 번) | 평가표 작업의 시험. 개발 서버에서는 통과. 서버는 바뀐 확인으로 평가표를 만드는 요청을 거절하므로 판정의 결함은 아님. 화면이 새 값을 먼저 다시 읽어 충돌 안내가 없었던 것으로 추정하며 확인하지는 않음 |
| `apply.spec.ts:103` | 개발 서버 | 붐비는 서버에서 학습이 끝나지 않음. `mvg` 51154538033에서는 통과 |

개발 서버의 15건은 마지막 결과로 셌습니다. 6건은 처음에 학습이 끝나지 않아 서버 사본에서만 대기 시간을 늘려 다시 돌렸고, 그중 5건이 통과했습니다. 남은 실패 2건은 `lifecycle.spec.ts:28`과 `apply.spec.ts:103`입니다.

## evaluation review 7

세 경우 모두 사실이었고 고쳤습니다. 경우마다 `web/src/api/http/mapping.test.ts`에 시험이 있습니다.

1. 큰 숫자와 제목은 놓친 불량(불량 사진 중), 과검출(양품 사진 중) 순서입니다. 정확도는 보조 수치입니다.
2. 평가 사진이 20장보다 적으면 장수만 적고, 어느 칸에도 비율이 없습니다.
3. 모델을 고르는 데 쓴 사진이면 `metrics`를 포함해 어느 칸에도 비율이 없습니다.

어느 묶음인지는 검사 유형이 아니라 서버가 이름 붙인 묶음으로 정합니다. 함께 찾은 세 곳도 고쳤습니다. 제목이 전체 정답 수였고, 설명이 늘 `검증`이라고 했으며, 도우미의 모델 요약이 어느 묶음에나 비율을 적었습니다.

- 평가표 브랜치는 `mapping.ts`를 고치지 않아 겹치는 줄이 없습니다.
- 종류 분류 모델 보고서의 `일치율`과 학습 회차별 그래프는 아래 마지막 절에서 고쳤습니다.

## 일치율 결정과 화면 점검의 세 지적 (2026-12-23)

네 항목 모두 `3613731ea`에 그대로 있었고 고쳤습니다. 판정, 기준, 판정에 쓰는 수는 바꾸지 않았습니다.

| 항목 | 커밋 | 고친 것 | 시험 |
|---|---|---|---|
| 일치율 | `b0f3de85d` | 운영 중인 모델과 삭제한 모델의 보고서 모두, 모델 선택에 쓰지 않은 시험 사진이 20장 이상일 때만 비율을 적음. 그 밖에는 `n장 중 m장 일치` | `test_sorting_report_prints_a_share_only_for_enough_photos_that_did_not_choose_the_model`(10건) |
| 학습 곡선 | `27b163b57` | 검증 점수 그림의 제목 옆에 모델을 고르는 데 쓴 검증 사진이라고 적음 | `TrainingCurves.test.tsx` |
| 5-1 | `475a8f20d` | 95% 범위를 한 줄에만 적음 | `passProgress.test.ts` |
| 5-2 | `475a8f20d` | 줄지 않으면 화살표 대신 말과 이유 | `passProgress.test.ts` |
| 5-3 | `72572051f` | 두 번째 사람을 기다리는 불합격의 처리 상태를 `불합격으로 확정 · 두 사람 확인 대기`로 적음 | `test_signed_report_does_not_call_a_reject_finished_while_its_second_person_is_awaited` |

- **일치율.** 평가 사진의 구분이 기록에 없으면 비율을 적지 않습니다. 재검 기준과 사진별 확신도의 %는 정답 비율이 아니므로 그대로 둡니다.
- **5-1에서 남긴 줄.** 설명서(`auto-pass.md` 6절)가 설명하는 하루 확인량의 범위(`messages.calibration.ts`의 `dailyRange`)를 남기고 `messages.counts.ts`의 범위를 지웠습니다. 두 수가 달랐던 이유는 서로 다른 양이었기 때문입니다. 9장이 모두 재검이면 지금의 양은 재검 비율의 구간 그대로 664~1,000장입니다. 허용한 뒤의 양은 그 구간에 5% 표본 확인을 더해 681~1,000장이었습니다. 이제 허용한 뒤의 예상에는 범위가 없습니다.
- **5-3의 불합격은 합친 뒤에도 두 번째 사람을 기다립니다.** `cf2375e84`에서 같은 시험을 돌리면 그 행이 `처리 완료`와 `대기`를 함께 적습니다. 두 번째 확인이 켜져 있으면 `review_claims.inspection_check_outcome`이 불합격 확정에도 대기를 돌려주기 때문입니다. 두 번째 확인을 합격에만 두려면 판정 쪽 함수를 바꿔야 하며 이 브랜치의 몫이 아닙니다.
- **병합할 때.** `report_tables.py`의 처리 상태 줄은 두 브랜치가 모두 고쳤습니다. `state or settled_state(final, by_photo.get(pid))`를 남기십시오. 저쪽의 `확정 대기`는 이 브랜치의 이름인 `확인 대기`로 둡니다.

시험은 모두 `mvg`에서 돌렸습니다. `f734a7517`은 `d3dc2ad57`에서 설명서의 따옴표만 바꾼 커밋입니다.

| 시험 | 실행 | 대상 | 결과 |
|---|---|---|---|
| 관련 백엔드 7개 파일 | 51174334951 | `d3dc2ad57` | 통과 192, 실패 0, 예상된 실패 20 |
| 웹 형식·문법 검사, 단위 시험, 빌드 | 51175119840 | `f734a7517` | 모두 통과. 앞선 실행 51173679991은 설명서 문구 하나로 실패했고 `f734a7517`에서 고침 |
| 실제 서버 브라우저 4개 파일 | 51175665853 | `f734a7517` | 통과 22, 실패 0 |
| 가짜 서버 브라우저 6개 파일 | 51177296615 | `f734a7517` | 통과 45, 실패 0 |

## 줄기 기반의 병합 (2026-12-23)

`eb22b4286`을 병합 커밋 `0930df325`로 합쳤습니다. 겹친 파일은 열한 개이고, 어느 시험도 느슨하게 하지 않았습니다.

| 겹친 파일 | 남긴 것 | 규칙 |
|---|---|---|
| `backend/api/v2/line_inference.py` | 저장하지 못한 기록은 판정을 주지 않는 저쪽 흐름. 기록이 끝난 바로 뒤에 평가표의 비교 기록을 남기는 줄은 유지 | C5, 한 현재 판정 |
| `backend/api/v2/operation_trends.py` | 양쪽 호출. 비율은 `review_counts.rates` 한 곳에서만 계산 | 수의 정의는 한 곳 |
| `backend/api/v2/report_cover.py` | 양쪽 인자. 장수는 `review_counts.inspected`로 셈 | 한 현재 판정 |
| `backend/api/v2/report_tables.py` | 저쪽의 보류와 이 브랜치의 접수 때 보류. 처리 상태는 `state or settled_state(...)`, 이름은 `확인 대기` | 불합격은 바로 불합격이고 두 번째 확인은 그 옆의 상태 |
| `backend/api/v2/routing_forecast.py` | 두 번째 확인은 `review_claims.percent`로 읽음 | C3 |
| `backend/tests/test_crosscheck_resultcounts_2026_12_22.py` | 이 브랜치의 시험. 정리 시험은 담당자가 정리하는 저쪽 것 | C1, C2, C4 |
| `docs/manual/inspector.md` | 4단계는 `확인 대기 N장`, 5단계는 되돌리면 재검 | C2 |
| `web/src/messages.ts` | `처리 완료 · 확인 대기`와 저쪽의 당시 판정 문구 | 한 이름, 한 현재 판정 |
| `web/src/screens/inspection/ReviewMode.tsx` | 저쪽의 장수(`openReviewCount`). 요약에서 빼는 계산은 이때 되살리지 않았고, 2026-12-23에 보낸 시각으로 견주는 계산으로 되살림(마지막 절) | C9 지적 |
| `web/src/manualPhrases.test.ts` | 양쪽 항목 | 없음 |
| `web/src/api/generated.ts` | 저쪽 것을 두고 다시 생성 | 생성 파일 |

### 합친 뒤에 고친 것

- **첫 화면 요약.** 설정이 계속 바뀌는 프로젝트가 하나 있으면 전체가 503이었습니다. 이제 나머지를 세고 그 프로젝트는 `uncounted`에 이름을 적습니다. 화면은 `자동 합격 상태 미확인`과 이유를 보입니다. 권한이 없는 사람에게는 이름을 알리지 않습니다. 업데이트 뒤의 비교가 끝나지 않은 프로젝트는 전과 같이 503입니다.
- **도우미의 검사 조회.** 두 번째 사람을 기다리는 합격이 `확인 대기`와 `두 사람 확인 대기`에 모두 들어가던 것을 한 번만 셉니다. 어느 쪽이든 남아 있으면 끝났다고 하지 않습니다.
- **비율로 뽑는다는 문장.** 두 사람 확인은 끄거나 켜는 설정이므로 화면 문구 네 곳과 설명서 두 곳을 고쳤습니다. 표본 확인 비율과 견주어 큰 값을 쓴다는 설명(`auto-pass.md` 86, 121, 225, 286줄, `messages.routing.ts` 95, 154줄)은 켬이 100%이므로 사실이며 그대로 두었습니다.
- **`review_counts.verdict_now`.** 부르는 곳이 없어 지웠습니다.
- **`review_claims.check_settings`.** 저장된 숫자 대신 `percent`로 읽습니다.

### 기대가 바뀐 시험

| 시험 | 바뀐 것 | 규칙 |
|---|---|---|
| `test_one_verdict_at_every_exit.py`의 `test_the_cards_the_tabs_and_the_files_of_one_inspection_add_up`, `test_a_named_condition_reaches_every_exit_of_an_inspected_photo` | 보고서 항목의 이름 `현재 재검` → `확인 대기`. 값은 그대로 | C13 지적 |
| `test_review_counts.py`의 `test_a_photo_held_at_its_inspection_was_sent_to_a_person_whatever_happens_later` | 보류한 합격의 지금 판정이 `OK`가 아니라 `REVIEW`이고 `recordedVerdict`가 `OK` | 한 현재 판정 |
| 같은 파일의 `test_a_first_pass_waits_for_its_second_person_and_a_first_reject_stands` | 지금 판정을 `pass_stops.current`로 구해 넘김. 장수는 그대로 | 한 현재 판정 |
| `test_crosscheck_resultcounts_2026_12_22.py`의 `test_disagreement_and_settlement` | 담당자의 명시적 정리로 바꿈(저쪽 것) | C1 |
| `web/e2e-http/apply.spec.ts` 2건 | 단추 이름 `영역 1 불량 확인`, 결과 파일의 두 열과 그 자리 | 한 현재 판정 |

예상 실패 표시는 C1 15건과 C2 2건을 지웠습니다. C8과 C10은 `Part B (C4):`로 바꾸어 남겼고, C12는 합격 관문과 함께 남겼습니다.

### 병합 차례에 남긴 것

- 사진 없는 재검을 처리로 닫았을 때(`handled`)의 여섯 자리: 그 상태를 만드는 브랜치가 들어온 뒤.
- 평가표 미리 보기가 결정 기록 전체를 읽는 지적: 평가표 작업의 몫.
- 가려진 사람에게 보이는 현장 근거의 수(C8): 근거 규칙의 다음 부분.
- `messages.assistantLocal.ts`의 `automatic`: 되돌리면 앞선 판정이 다시 적용된다고 적습니다. 합격에는 맞지 않지만 이 브랜치의 문장이 아닙니다.

### 병합 뒤의 시험

모두 `mvg`에서 돌렸습니다. 백엔드 전체 시험은 돌리지 않았습니다.

| 시험 | 실행 | 대상 | 통과 | 실패 | 예상된 실패 | 건너뜀 |
|---|---|---|---:|---:|---:|---:|
| 관련 백엔드 74개 파일 | 51189951503 | `b26fc8ba1` | 2,076 | 10 | 32 | 6 |
| 추이를 읽는 백엔드 14개 파일 | 51235256621 | `8de1f8827` | 463 | 3 | 27 | 0 |
| 웹 형식·문법 검사, 단위 시험, 빌드 | 51212052570 | `8de1f8827` | 모두 | 0 | 0 | 0 |
| 가짜 서버 브라우저 13개 파일 | 51204011609 | `b26fc8ba1` | 143 | 1 | 0 | 0 |
| 팀 서버 브라우저 8개 파일 | 51215118965 | `8de1f8827` | 21 | 2 | 0 | 0 |
| 실제 서버 브라우저 11개 파일 | 51218039576 | `8de1f8827` | 50 | 2 | 0 | 1 |
| 고친 `apply.spec.ts` | 51237443023 | `57b212398` | 2 | 0 | 0 | 0 |

앞선 웹 실행 51187034381은 `StartScreen.tsx`의 줄 나눔 하나로 멈췄고 `8de1f8827`에서 고쳤습니다.

이 병합에서 생긴 실패와 조치입니다.

- `test_v2_operation_trends.py`의 `test_a_waiting_pass_leaves_the_passed_only_when_it_was_counted_there` 2건: 배정 기록이 없는 보류 사진이 보류 장수에서 빠졌습니다. `8de1f8827`에서 고쳤고 51235256621에서 통과합니다.
- `apply.spec.ts` 2건: 합쳐 들어온 단추 이름(`영역 1 불량 확인`)과 결과 파일의 두 열(`당시 판정`, `지금 합격으로 내보내지 않는 이유`)을 시험이 따르지 않았습니다. `57b212398`에서 시험을 고쳤고 51237443023에서 통과합니다. 규칙은 한 현재 판정입니다.

줄기 기반에서 온 실패입니다. 백엔드 8건은 `eb22b4286` 자체에서도 실패하는 것을 확인했습니다. 브라우저 3건은 조율 담당의 목록에 있는 것이며 기반에서 따로 돌리지 않았습니다.

| 시험 | 실행 |
|---|---|
| `test_inspection_carry.py` 3건(`test_worker_carry_block_and_resolution`, `test_running_inspection_uses_new_target_on_next_photo`, `test_review_can_confirm_or_overturn_an_automatic_detection_reject`) | 51189951503 |
| `test_review_verdict_fixes_2026_12_18.py::test_the_upgrade_follows_withdraws_or_marks_unverified_each_line_pass_of_an_earlier_version` | 51189951503 |
| `test_inspection_runs.py::test_grouped_rejection_returns_every_copy_before_the_next_stale_pass_can_commit` | 51189951503, 51235256621 |
| `test_inspection_runs.py::test_overlapping_review_commits_verify_every_revision_and_keep_both_ledgers_atomic` 2건 | 51189951503, 51235256621 |
| `test_crosscheck_paths.py::test_upgrade_that_returns_a_stale_repeat_takes_its_copy_out_of_the_pass_folder_once` | 51189951503 |
| `web/e2e/line.spec.ts:151` | 51204011609 |
| `web/e2e-team/waiting-pass.spec.ts:138`, `web/e2e-team/review-claude-guard.spec.ts:100` | 51215118965 |

`web/e2e-http/review-state.spec.ts:310`도 옛 단추 이름 `영역 1 확인`을 찾습니다. 이 병합이 건드리지 않은 파일이라 고치지 않았고 돌리지도 않았습니다.

확인하지 못한 것이 둘 있습니다. 첫 화면에서 세지 못한 프로젝트를 보이는 줄은 서버 응답과 쪽 읽기만 시험했고 화면을 그려 확인하지는 않았습니다. `apply.spec.ts`를 고친 뒤 바뀐 것은 이 문서뿐이라 다른 시험을 다시 돌리지 않았습니다.

### 이 브랜치 앞으로 온 메모

| 메모 | 상태 |
|---|---|
| 홈 요약은 세지 못한 프로젝트를 표시하고 나머지를 준다 | 함 |
| 쓰지 않는 `verdict_now` | 지움 |
| `state or settled_state(...)`와 `확인 대기`, 병합 단계 세 가지 | 함 |
| C8, C10은 `Part B (C4):`로, C12는 합격 관문과 함께 남김 | 함 |
| 두 번째 확인은 불합격에도 계속 묻는다 | 바꾼 것 없음 |
| 평가표 미리 보기의 읽는 양 | 남김: 평가표 작업의 코드 |
| 가려진 사람의 실시간 합계(G9) | 검사 상태는 이미 확인 대기로 셈. 현장 근거의 수는 C8로 남김 |
| 처리로 닫은 재검(D21) | 남김: 그 상태를 만드는 브랜치 뒤 |
| 부품 확인 설계 표 2.9의 행 | 남김: 라인 전환 작업 |
| `pass-progress.spec.ts`의 엔진 확인 | 남김: 마지막 병합 뒤 |
