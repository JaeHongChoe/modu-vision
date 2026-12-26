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


## 판정 정리 가지의 마무리 판을 합친 기록 (2026-12-23)

`3b8020416`을 병합 커밋 `e1f17f4e3`(부모 `ac0f7afb9`, `3b8020416`)으로 합쳤습니다. `bec3532ed`에서 더한 제품 변경 세 가지는 모두 도로 뺐습니다. 두 가지는 합친 가지가 고치는 중이고, 예상 속도의 고침은 제 판단이 틀렸습니다. 확정 이력이 빈 기록은 관문이 이미 미확인으로 보아 그 줄에 닿지 않습니다. 병합 커밋 뒤에 제품 코드가 달라진 것은 한 장씩 확인의 `확인 대기` 수 하나입니다(아래). 나머지 커밋은 시험과 문서만 바꿉니다. 겹친 파일은 열두 개이고, 두 개는 생성 파일입니다. 어느 시험도 느슨하게 하지 않았습니다.

### 핵심 파일 `inspection.py`: 겹친 자리마다

| 자리 | 이 브랜치 | 합친 쪽 | 남긴 것 | 규칙 |
|---|---|---|---|---|
| `_inspection_page`, 상태를 읽는 줄 | 답을 계산한 설정으로 읽는 사람을 정해 `reader=`로 넘김 | `reader`를 없애고 `tell_waiting`을 넘김 | 합친 쪽. 목록 하나를 같은 설정으로 세는 이 브랜치의 반복(`list_inspections`)은 그대로 | 12절: 수와 지금 판정은 누가 읽어도 같다 |
| 같은 자리의 예외 | `ApiV2Error`와 `sqlite3.OperationalError`를 함께 잡음 | `ApiV2Error`만 잡고, 읽을 수 없는 검사는 `unstarted.UNREADABLE`에서 이름을 남기고 나머지를 답함 | 합친 쪽 | 읽을 수 없는 하나가 나머지를 막지 않는다 |
| `inspection_status` | `_status_at_one_moment`: 세는 동안 설정이 바뀌면 다시 읽음 | `status`를 한 번 부르고 `tell_waiting`을 넘김 | 이 브랜치의 함수. 그 안에서 합친 쪽의 인자로 부름 | 한 답은 한 시점의 자료 |
| `cancel_inspection` | 위와 같은 함수 | `status`를 한 번 부름 | 이 브랜치의 함수 | 위와 같음 |

글자로는 겹치지 않았지만 그대로 두면 오류가 나는 자리가 하나 있었습니다. `_status_at_one_moment`가 없어진 인자 `reader=`를 넘기고 있어 `tell_waiting=`으로 바꾸었습니다. 확정, 되돌리기, 정리의 경로는 건드리지 않았습니다.

### 나머지 겹친 파일

| 파일 | 남긴 것 | 규칙 |
|---|---|---|
| `backend/api/v2/home_summary.py` 2곳 | 양쪽. 세지 못한 프로젝트(`uncounted`)와 시작하지 못한 프로젝트(`stoppedProjects`)를 함께 답함 | 하나가 나머지를 막지 않고 이름을 남긴다 |
| `backend/api/v2/reports.py` 2곳 | 합친 쪽의 `_inspection_report`, `_write`, `publish`. 평가표 보고서도 같은 `publish()`로 끝남 | 합친 쪽의 구성을 두고 변경을 그 안에 넣는다 |
| `backend/tests/test_crosscheck_resultcounts_2026_12_22.py` 2곳 | C8과 C10의 표시와 `needs_progress`를 모두 뺌. 본문은 합친 쪽 | 모든 독자에게 같은 수 |
| `docs/manual/inspector.md` | 4단계는 이 브랜치, 5단계는 합친 쪽 | 확인 대기의 이름, 두 사람 확인 중의 정리 |
| `web/e2e-http/apply.spec.ts` | 합친 쪽의 더 엄격한 비교(마지막 칸이 빈칸) | 없음 |
| `web/src/api/gpu.ts` | 양쪽 항목 | 없음 |
| `web/src/messages.access.ts` | 이 브랜치의 `확인 대기` 문장과 합친 쪽의 새 문장 두 개 | 이름은 하나 |
| `web/src/messages.labelQuality.ts`, `web/src/messages.ts` | 합친 쪽 | 재검 전체와 첫 판정의 수를 나눠 적음 |
| `apiTypes.ts`, `web/src/api/generated.ts` | 합친 쪽을 두고 다시 생성 | 생성 파일 |

### 글자로 겹치지 않았지만 바꾼 것

- **평가표(`evaluation_sheets.py`).** 없어진 `decision_records.require_unmasked_summary`를 부르고 있어, 첫 의견을 가리는 동안 검사자에게 모든 평가표 경로가 오류로 끝날 자리였습니다. 목록, 미리 보기, 저장한 평가표의 수치는 누구에게나 같습니다. 보고서를 만드는 경로만 `require_unmasked_document`로 거절합니다. 다른 보고서와 같고, 만든 파일의 내려받기도 이미 같은 규칙으로 막혀 있기 때문입니다.
- **`review_claims.blind_reader`.** 부르는 곳이 없어 지웠습니다. 읽는 사람은 `access` 한 곳에서만 정합니다.

### 실행에서 찾아 고친 것: 연달아 확정하는 동안 멈추던 확인 대기 수

제 앞선 고침의 잘못입니다. C9(같은 한 장을 두 번 뺌)를 고치며 요약에서 빼는 계산을 모두 없앴습니다. 요약 요청은 확정이 잠시 멎을 때까지 묶이므로, 100장이 넘는 검사를 키보드로 확정하면 수가 거의 줄지 않았습니다. `web/e2e-http/review-state.spec.ts:439`가 105번 가운데 91번 멈춘 것으로 잡았고, 이 시험은 바꾸지 않았습니다.

`useDecisions.ts`의 `remainingReview`에 합친 쪽의 계산을 되살리되, 응답이 온 시각 대신 **보낸 시각**을 요약을 받은 시각과 견줍니다.

- 요약을 받은 뒤에 보낸 확정은 그 요약에 들어 있을 수 없으므로 뺍니다.
- 요약보다 먼저 보낸 확정은 응답이 늦게 와도 빼지 않습니다. 이미 들어갔는지 알 수 없기 때문입니다. 다음 요약이 올 때까지 한 장 많게 보일 수 있고, 적게 보이지는 않습니다.
- 되돌리기는 응답이 온 시각으로 견줍니다. 이것도 어긋나면 많은 쪽입니다.

C9의 웹 시험은 요약이 응답보다 먼저 온 경우를 그대로 넣어 200장을 확인하고, 앞서 뺐던 합친 쪽의 단위 시험 두 건을 되살렸습니다.

### 합친 가지에서 찾았고 그쪽이 고치는 것

`3b8020416`의 첫 화면에는 결함이 두 개 있습니다. 같은 때에 그 가지도 찾아 고치고 있으므로(전달 메모의 19:36), 이 브랜치에서 `bec3532ed`로 고쳤던 것을 `62c096710`에서 뺐습니다. **그쪽 판을 합치기 전까지 이 브랜치에도 두 결함이 있습니다.**

- `siteHttp.ts`의 `getHome`이 `stoppedProjects`를 버려, 시작하지 못한 프로젝트의 안내가 화면에 나오지 않습니다.
- 시작하지 못한 프로젝트를 쪽을 자른 뒤에 빼므로, 그 쪽이 짧아지고 화면이 다음 쪽을 읽지 않습니다.

그쪽이 고칠 때 함께 볼 것이 둘 있습니다.

- `siteHttp.ts`의 쪽 세기는 이 브랜치의 `uncounted`도 더합니다. 세지 못한 프로젝트는 쪽의 자리를 차지하므로 이 덧셈이 남아야 합니다.
- `homeHooks.ts`의 `useProjectChanges`는 요약과 프로젝트 목록의 개수를 견줍니다. 시작하지 못한 프로젝트가 목록에는 있고 요약에는 없으면 개수가 늘 달라, 목록 전체를 15초마다 다시 읽습니다.

### 기대가 바뀐 시험

| 시험 | 전 | 지금 | 규칙 |
|---|---|---|---|
| `test_evaluation_sheets.py::test_a_reviewer_who_still_owes_a_blind_second_opinion_…` | 수치를 거절 | 두 사람의 수치가 같고, 보고서만 거절 | 2026-12-23: 합계는 거절하지 않는다 |
| `test_crosscheck_evalsheet_2026_12_22.py::test_a_blind_reader_is_refused_alike_by_every_route` (이름은 `…gets_every_figure_and_no_report`) | 목록·미리 보기·평가표·보고서가 모두 403 | 수치는 가릴 것이 없을 때와 같은 답, 보고서의 만들기와 내려받기는 403 | 같음 |
| 같은 파일의 `test_blind_refusal_is_independent_of_first_answer` | 예상 실패 표시 | 표시 없이 통과. 두 독자가 읽은 합계가 같고 확인 대기 1장이라는 확인을 더함 | 같음 |
| 같은 파일의 준비 함수 `blind_project` | 보기 전용 | 검사자. 보기 전용에게는 이제 아무것도 가리지 않아 시험할 것이 없음 | 12절: 읽는 사람의 역할 |
| `test_crosscheck_resultcounts_2026_12_22.py`의 `test_blind_field_miss`, `test_blind_archived_summary` | 예상 실패 표시(C8, C10) | 표시 없이, 누구에게나 같은 수 | 같음 |
| `test_crosscheck_join_2026_12_23.py::test_25_photos_and_archive` | 보고서 항목 `현재 재검` | `확인 대기`. 값은 그대로 | C13 지적 |
| `test_api_v2_reports.py::test_signed_report_does_not_call_a_reject_finished_…` | 두 번째 사람의 동의를 값 없이 저장 | 제품이 저장하는 대로 동의한 값을 함께 저장. 확인하는 것은 그대로 | J2: 값이 없는 동의는 동의가 아니다 |
| `test_crosscheck_resultcounts_2026_12_22.py`의 `test_raise_during_read` | 이미 확정한 사진을 `override=True`로 바꿈 | 화면처럼 되돌린 뒤 다시 확정. 확인하는 것은 그대로 | (a) 화면이 보내는 것만 보냄 |

### 예상 실패 표시

| 표시 | 상태 | 이유 |
|---|---|---|
| C8, C10 | 지움 | 모든 독자에게 같은 수를 준다는 결정으로 닫힘 |
| `test_crosscheck_evalsheet_2026_12_22.py`의 가려진 독자 | 지움 | 거절하던 함수가 없어짐 |
| C12 | 남김. `open, the build that opens automatic pass, Part A:`로 맡은 곳을 적음 | 자동 합격을 여는 판에서 다룸 |

### 모든 브랜치의 규칙

| 규칙 | 상태 |
|---|---|
| (a) 시험은 화면이 보내는 것을 보낸다 | 함. `test_raise_during_read`를 고침. `web/e2e-http/field.spec.ts:125`는 재검인 사진에도 `override`를 보내지만 확정을 시험하는 자리가 아니라 준비이고 이 브랜치의 코드가 아니어서 두었음 |
| (b) 읽을 수 없는 기록 하나가 나머지를 막지 않는다 | 첫 화면, 검사 목록, 추이(`_reconcile`, `prepare`는 기록마다 따로 처리)는 함. 평가표의 `read_records`는 읽을 수 없는 기록이 있으면 평가표 전체를 거절함: 평가표 작업의 코드라 그 차례에 남김 |
| (c) 저장된 근거의 항목은 `.get`으로 읽는다 | 이 브랜치의 코드에서 `evidence.details`를 색인으로 읽는 곳은 없음. `held_at_intake`와 `_run_pixels`는 `json_extract`로 읽어 없으면 빈 값이 됨. 예상 속도는 확정 이력을 색인으로 읽지만 이력이 빈 기록은 그 전에 걸러짐. 고칠 것이 없어 시험도 더하지 않음 |
| (d) 사진의 판정을 보이는 곳은 `pass_stops`에 묻는다 | 보고서와 검사 상태는 합친 쪽의 `_standing`과 `status`를 거침. 평가표의 재검 수(`evaluation_sheets.py`의 `counted`)는 아직 저장된 판정을 읽음: `ft-evalsheet-1`이 `i["now"]`로 고쳤고 먼저 병합되므로 그 줄을 남길 것 |
| (e) 업그레이드 뒤의 `다시 평가` | 해당하는 문장 없음. `messages.evaluation.ts:78`과 `:141`은 새 부품으로 새 평가표를 만들라는 뜻이며 저장된 수치가 바뀐다고 하지 않음. 바꾸지 않음 |
| (f) 시작할 때 프로젝트마다 도는 단계 | 이 브랜치가 더한 것은 없음. 화소 비교는 사진을 검사하거나 평가표를 열 때, 추이의 다시 세기(`FILL_REVISION` 8)는 추이를 읽을 때, 복원 상태는 평가표를 열 때 그 프로젝트에서만 돎 |

### 이 브랜치 앞으로 온 줄

| 줄 | 상태 |
|---|---|
| 3 평가표 미리 보기가 원장을 모두 읽음 | 병합 차례에 남김: `ft-evalsheet-1`이 계산을 하나로 하고 다시 씀 |
| 3 첫 화면이 세지 못한 프로젝트 | 함. 쪽의 자리를 차지하고 이름을 알리므로 19:36의 새 규칙과도 맞음 |
| 3 가려진 독자의 합계(G9) | 해당 없음: 수를 가리지 않는다는 나중 결정이 대신함 |
| 3 부품 확인 설계 표 2.9 | 병합 차례에 남김: 라인 전환 작업 |
| 42 `blind_reader`, `verdict_now` | 함: 둘 다 지움 |
| 85 처리로 닫은 재검(D21) | 병합 차례에 남김: 그 상태를 만드는 `rc-perf-1`이 들어온 뒤 |
| 144 한 현재 판정 | 함. 평가표의 한 줄은 규칙 (d)에 적은 대로 남김 |
| 251 `pass-progress.spec.ts`의 엔진 조건 | 해당 없음: 아래 실행에서 건너뛰지 않고 돎 |
| 287, 307, 381, 382, 385, 819, 832 | 해당 없음: 앞선 판의 기록 |
| 312, 840, 843 병합 순서와 `ds-simple-1`의 여덟 커밋 | 병합 차례에 남김: `ds-simple-1`이 먼저 들어옴 |
| 316 병합 단계 세 가지 | 함. C8과 C10의 표시는 나중 결정으로 없어짐 |
| 339, 947 겹치는 파일 수, 다른 브랜치의 짝 | 해당 없음 |
| 382 `state or settled_state(...)`, `확인 대기` | 함: 합친 뒤에도 그대로 |
| 385 두 번째 확인은 불합격에도 묻는다 | 함: 바꾼 것 없음 |
| 439 역할에 따라 다른 수를 기대하는 시험 | 함: 위 표 |
| 820 첫 화면의 새 줄을 그려 확인하지 않음 | 병합 차례에 남김: 화면 점검 |
| 833 평가표의 없어진 함수, C12의 표시, C9 문장 | 함 |
| 834 `i["now"]`를 남길 것 | 병합 차례에 남김: 위 (d) |
| 1026 | 함: 되돌리기의 문장 `automatic`은 합친 쪽이 이미 고침 |

### 실행

| 범위 | 실행 또는 개발 서버의 파일 | 머리 | 결과 |
|---|---|---|---|
| 백엔드 약 57개 파일(이 브랜치의 시험, `test_one_verdict_at_every_exit.py`, 겹친 파일을 건드리는 합친 쪽의 시험) | 51308205557 | `bec3532ed` | 3,113 통과, 4 실패, 예상 실패 34, 건너뜀 6 |
| 위의 4건과 고친 시험이 든 백엔드 9개 파일 | `/tmp/ft-resultcounts-1/backend-fixed-1.txt`, `backend-fixed-2.txt`, `backend-fixed-3.txt` | `5756689a4` | 258 통과, 실패 0, 예상 실패 3 |
| 웹 형식·문법 검사, 단위 시험, 빌드 | `web-final.txt` | `5756689a4` | 모두 통과, 단위 시험 2,110 |
| 웹 형식·문법 검사, 단위 시험 | `web-c9.txt` | `b31f2273c` | 모두 통과, 단위 시험 2,112 |
| 가짜 서버 브라우저 25개 파일 | 51331316044 | `dfaf71aa3` | 232 통과, 실패 0, 건너뜀 0 |
| 팀 서버 브라우저 7개 파일(`waiting-pass`, `line-review` 포함) | 51329709902 | `5756689a4` | 22 통과, 실패 0, 건너뜀 0 |
| 실제 서버 브라우저 14개 파일 | 51324430572 | `5756689a4` | 62 통과, 1 실패, 1 오류, 건너뜀 0 |
| 실제 서버 브라우저 `review-state`, `trends`, `line-review` | 51332130286 | `dfaf71aa3` | 16 통과, 1 오류 |
| 위에서 실패한 두 시험을 따로 | `http-review-state.txt`, `http-trends.txt` | `b31f2273c` | 각각 1 통과 |

개발 서버의 파일은 모두 `/tmp/ft-resultcounts-1/`에 있습니다. 같은 곳의 `web-bec3532ed.txt`, `web-build-bec3532ed.txt`, `npm-ci.txt`는 앞선 실행과 설치의 기록이고, `backend-fixed.txt`는 시작하지 못한 실행입니다.

백엔드의 실패 4건은 모두 이 브랜치의 시험에 있었고 고친 뒤 통과합니다. 두 건은 필요 없던 고침의 시험이라 고침과 함께 뺐고, 나머지는 기대가 바뀐 시험의 표에 있습니다. 예상 실패 3건은 C12와, 라인 계약 작업이 맡은 J6, J6b입니다.

실제 서버 브라우저에서 나온 두 건입니다.

- `review-state.spec.ts:439`: 이 브랜치의 잘못이었고 고쳤습니다(위의 확인 대기 수). 따로 돌린 실행과 51332130286에서 통과합니다.
- `trends.spec.ts:110`: **호스팅 장비에서 두 번 모두 오류로 끝났고, 개발 서버에서 따로 한 번 돌리면 통과합니다.** 두 번 모두 시험을 멈춘 것은 678번째 줄의 비교가 아니라, 시험이 `operations-status` 대신 세운 응답의 `route.fulfill: Route is already handled!`(575번째 줄)입니다. 이 브랜치의 코드가 없는 합친 가지의 실행 51261894121도 같은 줄에서 같은 오류로 멈췄으므로, 이 브랜치가 만든 결함은 아닙니다. 다만 합친 가지는 전체 실행 세 번 가운데 한 번이고 이 브랜치는 두 번 모두여서, 이 브랜치에서 더 자주 나는지는 알지 못합니다. 이 판에서는 원인을 끝까지 밝히지 않았고 시험을 고치지 않았습니다. **뒤에 밝혀 고쳤습니다(`6ddfbc06a`).** 647번째 줄의 `unrouteAll`이 답하는 중인 대역 둘을 기다릴 때, 먼저 끝난 쪽에서 Playwright 1.63.0이 가로채기를 끄고 남은 요청을 스스로 넘기므로 그 대역의 답이 거절됩니다. `'wait'`를 `'ignoreErrors'`로 바꾸었고 기대하는 값은 바꾸지 않았습니다. 호스팅 장비에서 이 파일을 세 번 돌려 모두 통과했습니다(51337364101, 51338142375, 51339066310, 각 8건).

합친 뒤 통과해야 한다고 알려진 `waiting-pass`, `review-state` 2건, `apply` 2건, `viewer`의 20 MP, `line-review` 2건, `line`은 모두 통과했습니다.

돌리지 못했거나 확인하지 못한 것입니다.

- 백엔드 전체 묶음은 돌리지 않았습니다. 지시대로 파일을 골라 돌렸습니다.
- 확인 대기 수를 고친 뒤 실제 서버 브라우저는 세 파일만 다시 돌렸고, 팀 서버 브라우저와 웹 빌드는 다시 돌리지 않았습니다.
- 첫 화면에서 세지 못한 프로젝트를 보이는 줄은 그려진 화면으로 확인하지 않았습니다.

## Round after the live walk (2026-12-24)

작은 공장의 하루를 사람처럼 걸은 점검(머리 `23885b822`)에서 온 네 가지입니다. 한 가지에 커밋 하나씩, 정한 순서대로 넣었고 마지막에 시험만 바꾼 커밋이 둘 있습니다. 확정, 되돌리기, 정리의 경로와 `verdicts.py`, `carried.py`, `decision_records.py`는 바꾸지 않았습니다. 느슨하게 한 시험은 없습니다.

| 순서 | 커밋 | 내용 |
|---|---|---|
| 1 | `52746817f` | S162, S229, S291: 한 장씩 확인의 `확인 대기`와 저장 중 표시 |
| 2 | `0301a106e` | S334: 삭제한 검사에 남은 합격 |
| 3 | `cafa93b14` | S336: 다른 모델을 지정한 뒤의 두 문장과 이전 모델의 놓친 불량 |
| 4 | `8d534b1a9` | S325: 삭제한 검사의 사진도 센다는 말 |
| 시험 | `5e4811587`, `3b53cc1db` | 2, 3, 4를 진짜 백엔드에서 두 크기로 확인하는 시험 두 개. 뒤의 것은 짧은 학습의 결과에 기대지 않게 고침 |

### 1. 한 장씩 확인 (S162, S229, S291)

저장 중 표시는 이제 "이 사진에 대한 내 요청이 가는 중"만 뜻합니다. 답이 무엇이든, 실패해도, 답이 오면 끝납니다. 머리의 수는 지금 재검인 사진을 모두 셉니다.

| 파일 | 자리 | 무엇 |
|---|---|---|
| `web/src/screens/inspection/useDecisions.ts` | `decisionMarks`, `sent` | 표시를 순수 함수 하나로 옮김(보냄, 기록됨, 실패, 되돌림, 목록이 바뀜). 답을 받기 전의 두 번째 누름은 `sent`가 막음 |
| `web/src/screens/inspection/reviewTally.ts` (새 파일) | `waitOf`, `reviewTally`, `reviewClosing` | 재검인 사진을 세고 누구를 기다리는지 나눔. 마침 안내를 보일 때를 정함 |
| `web/src/screens/inspection/ReviewWaits.tsx` (새 파일) | 전체 | 마침 안내의 줄 |
| `web/src/screens/inspection/ReviewMode.tsx` | 266-336, 717, 824-848 | 위의 함수를 부르는 줄만 바꿈. 되돌리기와 `이전` 단추는 건드리지 않음 |
| `web/src/screens/inspection/SecondCheckNotice.tsx` | `pendingReason` | 확정 단추를 누를 수 없는 이유 |
| `web/src/domain/reviewOpinion.ts` | `passConfirmation` | 자신이 불량으로 확인한 영역을 먼저 말함 |
| `web/src/domain/inspection.ts` | `isRecheck` | 재검인지 묻는 한 곳 |
| `web/src/messages.reviewleft.ts` (새 파일), `web/src/styles/apply.css` 895 | | 문구, 마침 안내의 색 |

정한 대로 하면서 고른 것입니다.

- 불합격은 누르는 순간 수에서 빠지고 옆에 `판정 N장 저장 중`이 나옵니다. 합격은 답이 올 때까지 셉니다. 두 사람 확인 중에는 합격이 재검을 끝내지 않기 때문입니다.
- 머리의 문장은 예시의 "다른 사람의 확인" 대신 "두 번째 사람의 확인"이라고 합니다. 그 합격을 직접 확인할 수 있는 담당자가 읽어도 맞는 말입니다.
- 두 번째 의견을 낼 수 있는 검사자에게는 몇 장이 두 번째 확인을 기다리는지 말하지 않습니다. 앞선 판정이 있음을 알리게 되기 때문입니다. 자신이 합격으로 확정한 사진만 나눠 말합니다.
- 판정을 기록했으나 재검으로 남은 사진은 다음 사진으로 저절로 열리지 않습니다. 열면 다시 판정할 수 있고 수에는 들어 있습니다.
- 재검을 다 읽지 않은 긴 목록에서는 서버가 센 수(`reviewCount`)를 씁니다.

시험: `useDecisions.test.ts`(재검으로 답한 합격, 기다리는 불합격, 다른 의견, 저장 실패, 되돌리기, 빠른 두 번 누름), `reviewTally.test.tsx` 11개, `web/e2e-team/review-waiting.spec.ts`(여섯 장, 두 크기, 사진마다 1초 뒤 서버의 재검 수와 머리의 수를 견줌, 자신의 합격에 두 번째 확인을 보내면 409, 두 번째 사람의 동의와 다른 의견).

받아들인 뒤 고친 것: 마침 안내는 검사 요약의 재검 수가 목록의 수보다 많으면 나오지 않습니다. 다른 사람이 돌려보낸 사진은 요약보다 늦게 오므로, 그 사이에 옛 수로 끝났다고 말하지 않기 위해서입니다. 요약이 자신의 불합격보다 늦으면 안내가 그만큼 늦게 나옵니다. 다 읽지 않은 목록에도 같은 조건을 씁니다.

### 2. 삭제한 검사에 남은 합격 (S334)

| 파일 | 자리 | 무엇 |
|---|---|---|
| `backend/api/v2/operation_trends.py` | `_waiting_passes`, `_deleted_reviews` | 전체 합계에서 기다리는 합격을 빼던 규칙을 함수 하나로 옮겨 삭제한 검사에도 같은 규칙을 씀 |
| `backend/api/v2/second_check_raise.py` 87-96, `review_queue.py` 158 | `preview`, `RaisePreview.deleted` | 켜기 전 안내의 수 |
| `backend/api/v2/field_evidence.py` 760, 1085 | `_deleted_second_checks` | 운영 현황이 말할 원인의 수. `deletedReview`가 참일 때만 냄 |
| `web/src/messages.deleted.ts` (새 파일), `messages.access.ts` 8, 166, 174 | | 문구 |
| `web/src/screens/operation/OperationOverview.tsx` 1034 | `Todo` | 원인을 아는 경우의 문장 |

이 합격을 재검으로 바꾸는 규칙은 그대로이고, 문장은 두 사람 확인을 끄라고 하지 않습니다.

시험: `test_passes_of_a_deleted_inspection_that_wait_are_counted_and_named_before_the_switch`, `test_a_deleted_run_whose_passes_wait_for_a_second_person_names_that_cause`, `messages.second.test.ts`, `web/e2e-team/second-check-switch.spec.ts`(켜기 전 안내), `web/e2e-http/operation-after-changes.spec.ts`(켠 뒤의 두 화면).

운영 현황의 원인 문장은 현장 근거가 실제로 막힌 경우에만 나옵니다. 그 합격보다 뒤에 온 사진에서 불량을 확인한 경우입니다. 그렇지 않으면 `삭제한 검사의 확인 대기 N장` 줄만 나옵니다. 앞선 판과 같은 조건입니다.

### 3. 다른 모델을 지정한 뒤 (S336)

이전 운영 모델의 줄은 **새 집계 규칙 없이** 만들었습니다. 모델별 합계(`mes.trend_totals`)의 `held`와 `held_ng`를 지금 모델이 아닌 모델에 대해 더한 수입니다. 비운영 검사는 이 합계에 들어가지 않으므로 여기 있는 모델은 모두 판정할 때 운영 모델이었습니다.

| 파일 | 자리 | 무엇 |
|---|---|---|
| `backend/api/v2/operation_trends.py` | `EarlierModels`, `_earlier_models` | 조회 기간에 이전 모델이 보류 중 합격으로 본 장수와 그중 사람이 불합격으로 확정한 장수 |
| `web/src/messages.designated.ts` (새 파일) | `designatedModel` | 모델의 이름과 지정 시각, 빠진 기록, 이전 모델의 줄 |
| `web/src/screens/operation/useOperatingModel.ts` (새 파일) | `operatingModelOf` | 지정 이력에서 번호와 마지막 지정 시각을 읽음. 이력을 읽지 못하면 시각을 말하지 않음 |
| `web/src/messages.operation.ts` 11, 600 | `field` | 한 자리 |
| `web/src/messages.trends.ts` 1, 159 | `hold.none` | 한 자리 |
| `TrendsScreen.tsx` 698-735, `TrendsSummary.tsx` 106, `PartialTrends.tsx` 39, `PassCriterionCard.tsx` 224, 272, `OperationOverview.tsx` 105, 162 | | 그리는 자리. 읽지 못한 기록이 있어 표를 접어 둔 때에도 이전 모델이 놓쳤을 불량은 접기 전에 보임 |

시험: `test_a_miss_of_the_model_before_stays_in_the_report_after_another_is_designated`(기간 밖, 비운영, 모델이 불량으로 본 사진은 세지 않음), `messages.designated.test.ts`, `PartialTrends.test.tsx`, `TrendsSummary.test.tsx`, `web/e2e-http/operation-after-changes.spec.ts`. `web/e2e/trends.spec.ts:464`의 정규식은 문장이 바뀐 만큼만 고쳤습니다.

### 4. 삭제한 검사도 센다는 말 (S325)

`operation_trends.py`의 `_deleted_photos`가 `deletedPhotos`를 냅니다. 전체 검사 장수(`totals.total`)와 같은 조건으로 센 그 일부입니다. `messages.trends.ts` 27과 `TrendsSummary.tsx` 67에서 말합니다. 시험은 `test_deleted_inspections_retain_totals_but_identify_unavailable_reviews_and_evidence`에 더한 두 줄, `TrendsSummary.test.tsx`, `operation-after-changes.spec.ts`입니다. 설명서는 `administrator.md` 294와 `inspector.md` 86에 적었습니다.

### 새 문장과 나오는 경우

| 화면 | 문장 | 나오는 경우 |
|---|---|---|
| 한 장씩 확인, 머리 | `확인 대기 6장` 옆에 `이 중 3장은 두 번째 사람의 확인을 기다립니다` | 일부가 두 번째 확인을 기다림 |
| 같은 자리 | `모두 두 번째 사람의 확인을 기다립니다` | 남은 재검이 모두 그럼 |
| 마침 안내 | `직접 확정할 사진을 모두 확인했습니다` / `재검 사진 N장이 남아 있습니다.` | 이 사람이 확정할 것은 없고 재검은 남음 |
| 마침 안내의 줄 | `두 번째 사람의 확인을 기다리는 사진 N장: 처음 판정한 사람이 아닌 다른 사람이 ‘오늘’에서 확인합니다.` | 기다리는 합격이 있음 |
| 〃 | `의견이 갈린 사진 N장: 프로젝트 담당자가 해당 사진의 ‘이견 정리’에서 남길 판정을 정합니다.` | 의견이 갈림, 담당자가 아닌 사람 |
| 〃 | `의견이 갈린 사진 N장: 해당 사진을 열고 ‘이견 정리’에서 남길 판정을 기록하십시오.` | 의견이 갈림, 담당자 |
| 〃 | `판정을 기록했으나 재검으로 남은 사진 N장: 해당 사진을 열어 이유를 확인하십시오.` | 다른 까닭으로 재검에 남음 |
| 〃 | `합격으로 확정한 뒤 재검이 된 사진 N장: 해당 사진을 열어 이유를 확인하십시오.` | 합격이 뒤에 재검이 되었고 여기서 다시 확정할 수 없음 |
| 〃 | `다른 사람이 맡아 확인하는 사진 N장` | 다른 사람이 맡음 |
| 확정 단추 아래 | `직접 합격으로 확정한 사진입니다. 두 번째 확인은 다른 사람이 해야 하므로 여기에서 다시 확정할 수 없습니다. 판정을 바꾸려면 먼저 확정을 되돌리십시오.` | 자신의 합격이 기다림 |
| 〃 | `다른 사람이 합격으로 확정한 사진이므로 여기에서 다시 확정할 수 없습니다. 두 번째 확인은 ‘오늘’에서 맡아 진행하십시오.` | 다른 사람의 합격이 기다림 |
| 합격 확정 전 | `이 사진에서 직접 불량으로 확인하신 영역이 N곳 있습니다. 그 확인이 남아 있는 동안에는 합격으로 확정해도 재검으로 유지됩니다.` | 자신이 불량으로 확인한 영역이 있음 |
| 프로젝트 설정, 두 사람 확인을 켜기 전 | `이 중 N건은 삭제한 검사의 기록이므로 해당 검사에서 확인할 수 없고, 재검으로 남습니다.` (전부이면 `이 중 N건 모두 …`) | 재검이 되는 합격에 삭제한 검사의 것이 있음 |
| 운영 현황, 지금 할 일 | `두 사람 확인을 켠 상태에서는 한 사람이 합격으로 확정한 사진도 두 번째 확인을 마쳐야 합격입니다. 삭제한 검사에 두 번째 확인을 받을 수 없는 합격이 N장 있어 현장 근거를 모두 반영할 수 없습니다. 관리자와 삭제 전 백업을 확인하십시오. 복구할 수 없으면 프로젝트 담당자가 다른 모델을 검증한 뒤 지정하십시오.` | 그 합격이 현장 근거를 막음 |
| 운영 현황, 자동 합격 기준 | `현재 운영 모델(번호 · 시각 지정)에 대해 현장에서 확인한 불량 부품이 아직 없습니다. 놓친 불량은 미측정입니다.` / `… 불량 부품 N개 중 놓친 불량은 M개입니다.` | 언제나. 이력을 읽지 못하면 시각이 빠짐 |
| 운영 추이, 보류 기간 대조 | `최근 7일 동안 자동 합격을 보류한 상태에서 현재 운영 모델(번호 · 시각 지정)이 합격으로 판단한 사진이 없습니다.` | 지금 모델의 기록이 기간에 없음 |
| 위의 두 문장 뒤 | `이전 운영 모델의 기록은 이 수에 포함하지 않습니다.` | 이전에 다른 운영 모델이 있었음 |
| 운영 현황의 운영 추이 칸, 운영 추이 | `이전 운영 모델의 보류 기간 대조: 합격으로 판단한 사진 N장 중 M장을 사람이 불합격으로 확정했습니다.` (둘 이상이면 `이전 운영 모델 2개의 …`) | 기간에 이전 모델이 보류 중 합격으로 본 사진이 있음. M이 1 이상이면 붉은 글씨 |
| 운영 추이, 안내 | `삭제한 검사의 결정 기록도 포함합니다.` | 언제나 |
| 운영 현황의 운영 추이 칸 | `삭제한 검사 N장 포함` | 기간에 삭제한 검사의 사진이 있음 |

### At the merge

숫자는 `23885b822`의 줄 번호입니다. 새 파일은 겹치지 않습니다. 생성 파일 `apiTypes.ts`와 `web/src/api/generated.ts`는 합친 뒤 다시 만듭니다. 검토와 예행용 가지(`xg-*`, `vw-*`, `int-*`, `ci-*`, `ds-releaselock-1`)는 적지 않았습니다.

| 파일 | 바꾼 자리 | 바꾸는 다른 가지 |
|---|---|---|
| `ReviewMode.tsx` | 66, 69, 85, 161, 166, 266-278, 325-336, 717, 824-834, 843-848 | `rc-explain-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `rc-perf-1`, `fx-secondcheck-1`, `rc-guard-1`, `fx-smallrows-1`, `au-copy-1`. 가장 가까운 줄은 앞의 넷의 82, 94, 168, 861-863 |
| `useDecisions.ts` | 1-51, 112-294의 대부분 | `rc-explain-1`, `rc-perf-1`, `fx-evalinput-1`, `fx-evalsplit-1`: 아래 |
| `SecondCheckNotice.tsx` | 9, 18, 70 | `rc-explain-1`, `rc-guard-1`, `fx-secondcheck-1`, `fx-evalinput-1`, `fx-evalsplit-1` |
| `domain/reviewOpinion.ts` | 11, 115 | `rc-explain-1`, `rc-perf-1`, `fx-secondcheck-1`, `fx-evalinput-1`, `fx-evalsplit-1`. `fx-secondcheck-1`은 `passConfirmation`을 다시 씀: 자신이 확인한 불량을 먼저 말하는 갈래를 그 안의 첫 갈래로 옮길 것 |
| `domain/inspection.ts` | 293 | `au-copy-1`, `rc-explain-1`, `rc-perf-1`, `rc-guard-1`, `fx-secondcheck-1`, `fx-evalinput-1`, `fx-evalsplit-1` |
| `styles/apply.css` | 895 | `rc-explain-1`, `rc-perf-1`, `fx-secondcheck-1`, `fx-evalinput-1`, `fx-evalsplit-1` |
| `field_evidence.py` | 759, 1067 | `ds-driftgate-1`, `ds-driftsimple-1`, `ds-linecontract-1`, `ds-partcheck-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `fx-linehard-1`, `fx-verdictout-1`, `fx-winline-1`, `rc-drift-1`, `rc-explain-1`, `rc-line-1`, `rc-astra-1`, `lk-series-1` |
| `operation_trends.py` | 391, 403, 421, 454-489, 525-536, 546, 555 | `au-copy-1`, `rc-guard-1`, `fx-secondcheck-1`, `ft-evalsheet-1`, `ft-lineorig-1`, `ft-regionalign-1`, `rc-regionalign-1`, `ds-linecontract-1`, `fx-linehard-1`, `fx-winline-1`, `rc-drift-1`, `rc-astra-1` |
| `review_queue.py` | 158 | `rc-guard-1`, `fx-secondcheck-1` 등 여러 가지. 모델에 항목 하나를 더함 |
| `second_check_raise.py` | 87, 90, 96 | `fx-verdictout-1`, `rc-drift-1` |
| `response_models.py` | 519 | `rc-guard-1`, `fx-secondcheck-1` 등. 항목 하나 |
| `messages.access.ts` | 8, 166, 174 | `au-copy-1`, `rc-guard-1`, `fx-secondcheck-1`, `rc-admin-1`, `ft-labelask-1`, `fx-classboard-1`, `fx-labelio-1`, `fx-secondlabel-1` |
| `messages.operation.ts` | 11, 600-603 | `au-copy-1`, `rc-explain-1` 등 열여섯 가지 이상. 가장 가까운 줄은 `au-copy-1`의 544와 649라 글자로 겹치지 않음 |
| `messages.trends.ts` | 1, 27, 159-160 | `au-copy-1`의 18, 69 |
| `OperationOverview.tsx` | 65, 86, 105, 162, 1034 | `au-copy-1`, `ds-simple-1`, `ft-evalsheet-1`, `ft-lineorig-1`, `ft-linetime-1`, `fx-deploy-1`, `fx-evalinput-1`, `fx-evalsplit-1`, `rc-explain-1`, `rc-perf-1` |
| `TrendsScreen.tsx` | 40, 43, 698, 725, 735 | `au-copy-1`, `ft-evalsheet-1` |
| `PassCriterionCard.tsx` | 8, 140, 143, 224, 272 | `fx-evalsplit-1`, `ft-regionalign-1`, `rc-regionalign-1` |
| `api/passEvidence.ts` 88, 156, `api/projectAccess.ts` 122, `api/fake/access.ts` 182 | 항목 하나씩 | 앞은 `au-copy-1`, `fx-evalsplit-1`; 가운데는 `rc-guard-1`, `fx-secondcheck-1` 등; 뒤는 `rc-guard-1`, `fx-secondcheck-1` |
| `administrator.md` 294, `inspector.md` 86 | 문장을 더함 | 설명서를 고치는 가지 대부분 |
| `test_crosscheck_resultcounts_2026_12_22.py` 477, `test_field_evidence.py` 103, `test_v2_operation_trends.py` 314, 435, 445 | 시험을 더함 | `au-copy-1`과 `ft-evalsheet-1`; `ds-driftgate-1`, `rc-guard-1`, `fx-secondcheck-1` 등; `ft-lineorig-1`, `fx-verdictout-1` |
| `PartialTrends.tsx`, `TrendsSummary.tsx`, `useDecisions.test.ts`, `messages.second.test.ts`, `web/e2e/trends.spec.ts` | | 없음 |

**사진 없는 기록의 닫기(`useDecisions.ts`).** 네 가지(`rc-explain-1`, `rc-perf-1`, `fx-evalinput-1`, `fx-evalsplit-1`)가 `close`를 더하며, 없어진 `setClaimed`, `setInFlight`, `settle`, `setSaved`, `release`를 부릅니다. 합칠 때는 `sent.current`로 두 번째 누름을 막고 `mark({type:'sent'})`, `mark({type:'stored'})`, `mark({type:'failed'})`를 부르십시오. 닫기가 성공해도 표시가 끝나야 합니다. 끝나지 않으면 S162가 돌아옵니다. `sent`에는 `OK`가 아닌 `choice`를 넘기고, 성공과 실패의 답 모두에서 `sent.current`를 지우십시오. 또 `isRecheck`(`domain/inspection.ts`)는 `isPending`처럼 닫은 기록을 빼야 합니다(`!row.handled`). 빠지면 닫은 기록이 `확인 대기`에 계속 남고 `합격으로 확정한 뒤 재검이 된 사진`으로 적히며, 형식 검사는 이것을 알리지 않습니다. 그래서 이 조건과 `reviewTally.test.tsx`의 시험을 이 브랜치에 미리 넣었습니다. `handled`는 이 브랜치에 없던 항목이라 네 가지와 같은 자리에 같은 글자로, 없어도 되는 항목으로 더했습니다(`web/src/api/inspection.ts`). 이 브랜치의 서버는 아직 보내지 않습니다.

**되돌리기 단추(`fx-undokeys-1`).** 읽기 전용 규칙이 이깁니다. 이 창에서 판정한 사진을 `이전`으로 다시 열면 재검으로 남았더라도 `P`와 `F`를 받지 않고, 바꾸려면 되돌립니다. 목록에서 연 사진은 지금처럼 판정할 수 있습니다. 자리는 `ReviewMode.tsx`의 `rowPending`이며, `이전`으로 연 사진(`opened.from !== null`)에 `!visited.has(row.id)`를 더하고 그쪽 `awaitingList`에는 `claimed` 대신 `visited`를 넘깁니다.

**첫 화면의 쪽 세기(`home_summary.py`, `siteHttp.ts` 283).** 이 브랜치의 코드는 바꾸지 않았습니다. 규칙은 하나여야 합니다: **서버가 지나간 프로젝트마다 자리 하나.**

- 지금 이 브랜치는 쪽을 먼저 자르고, 웹은 `items + uncounted`를 셉니다. 자른 프로젝트는 둘 중 하나에 꼭 들어가므로 두 수가 같습니다.
- `fx-verdictout-1`의 반복은 요약을 만들지 못한 프로젝트를 건너뛰고 다음 프로젝트로 그 자리를 채웁니다. 이때 서버는 `limit + 건너뛴 수`만큼 지나가고 웹은 `limit`만큼만 옮깁니다. `leave_out`은 그 요청에서만 빼므로 다음 쪽의 목록에는 다시 들어 있습니다. 잃는 프로젝트는 없지만 건너뛴 수만큼 다음 쪽에 또 오고, 웹의 `Map`이 지웁니다.
- 이쪽에 필요한 것: 쪽을 먼저 자르고(`islice(started, offset, offset + limit)`), 요약을 만들지 못한 프로젝트도 자리를 차지하게 하고, 답에 지나간 수 `places`를 넣습니다. 웹은 `(p) => p.places ?? p.items.length + (p.uncounted?.length ?? 0)`로 셉니다. `leave_out`과 `stoppedProjects`는 그대로 둡니다. 바쁜 프로젝트(`settings_changing`)를 잡는 갈래는 `except Exception`보다 앞에 있어야 합니다. 그렇지 않으면 `uncounted`에 이름이 나오지 않습니다.
- `places`는 목록에서 꺼낸 프로젝트의 수입니다. 요약이 없는(`None`) 프로젝트(`home_summary.py` 115, 119, 178)도 셉니다. `items + uncounted + stopped`로 대신할 수 없습니다. 이 경로의 `items`를 세는 다른 곳도 모두 `places`를 씁니다.
- 건너뛰는 반복을 남긴다면 바쁜 프로젝트도 `seen`에 넣고, `len(seen) == limit` 확인을 그 갈래 뒤에도 거치게 해야 합니다. 지금 이 브랜치의 갈래는 `continue`로 끝나 그 확인을 건너뜁니다.
- 증명할 시험: 프로젝트 103개, 첫 쪽 안에 하나는 바쁘고 하나는 요약에서 예외. 서버 시험은 `offset`을 `places`만큼 옮겨 모두 읽었을 때 나머지 101개가 `items`에 **겹침 없이** 한 번씩 오는지, 바쁜 것은 `uncounted`에, 예외가 난 것은 `stoppedProjects`에 있는지 봅니다. 웹 시험은 첫 쪽의 `items`가 98개, `uncounted`가 1개, `places`가 100일 때 다음 쪽을 `offset=100`으로 읽는지 봅니다(`siteFolders.test.ts`의 183-207 옆).

### 실행

| 범위 | 실행 | 머리 | 결과 |
|---|---|---|---|
| 웹 형식, 문법, 단위 시험, 빌드 | 51466757541 | `3b53cc1db` | 통과 |
| 팀 서버 `second-check-switch`, `review-waiting` | 51464841018 | `3b53cc1db` | 2 통과 |
| 실제 서버 `operation-after-changes` | 51465677375 | `3b53cc1db` | 1 통과 |
| 백엔드 8개 파일 | 51459810611 | `5e4811587` | 314 통과, 예상 실패 1 |
| 실제 서버 `operation-after-changes`, `review-state`, `today-single`, `trends`, `region`, `operation-reentry` | 51455655386 | `5e4811587` | 23 통과 |
| 가짜 서버 `trends`, `project-access`, `evidence`, `field-evidence`, `apply`, `review-state` | 51463449912 | `5e4811587` | 77 통과 |
| 팀 서버 5개 파일 | 51452344185 | `5e4811587` | 6 통과, 1 실패(아래) |
| 가짜 서버 10개 파일(`review-dwell`, `review-steady`, `review-volume`, `second-check`, `clock-independence` 등 포함) | 51448154051 | `cafa93b14` | 108 통과 |
| 팀 서버 `review-waiting`, `second-check`, `waiting-pass`, `review-claude-guard` | 51445433491 | `52746817f` | 6 통과 |

위는 모두 호스팅 장비의 실행입니다. `5e4811587` 뒤에는 시험 파일 둘만 바뀌었고, `cafa93b14` 뒤의 제품 변경은 4번입니다. 빠른 연속 확정(`review-state.spec.ts:439`)은 시험을 바꾸지 않고 통과합니다.

실패 한 건은 새 시험의 약점이었습니다. 짧게 학습한 모델이 양품을 모두 불량으로 보아 재검이 0장이었습니다. 켜기 전의 안내를 보는 시험은 모든 사진을 사람에게 보내게 했고, 보류된 합격이 필요한 `operation-after-changes`는 그런 모델이 나올 때까지 다른 사진으로 새 프로젝트에서 다시 시작합니다(최대 여섯 번). 기대하는 문장과 수는 그대로입니다. 고친 뒤 개발 서버에서 둘 다 세 번씩 돌려 모두 통과했고, 호스팅 장비에서도 통과했습니다.

개발 서버에서는 형식 검사와 고른 시험만 돌렸습니다(3번 뒤 `test_field_evidence.py`와 `test_v2_operation_trends.py` 98 통과).

### 눈으로 본 것

개발 서버에서 1366x768과 1920x1080으로 보았고, 그림은 저장소에 넣지 않고 지웠습니다.

- **한 장씩 확인, 두 사람 확인을 켠 상태.** 여섯 장 중 세 장을 합격으로 확정: `확인 대기 6장`, `이 중 3장은 두 번째 사람의 확인을 기다립니다`. 머리는 한 줄이고 사진의 위치(위에서 284)와 크기가 첫 장부터 그대로입니다. 나머지를 불합격으로 확정: `확인 대기 3장`, `모두 두 번째 사람의 확인을 기다립니다`와 마침 안내. 자신의 합격을 다시 열면 단추 아래에 이유가 나옵니다. 두 번째 사람(1366만 봄): `의견이 갈린 사진 2장: …`. 마침 안내가 나오면 사진이 그만큼 아래로 내려갑니다. 확정할 것이 끝난 뒤이고 앞선 판의 안내도 같은 자리였습니다.
- **삭제한 뒤.** 운영 현황 `삭제한 검사 6장 포함`, 운영 추이 `삭제한 검사의 결정 기록도 포함합니다.`
- **켜기 전.** `합격 5건이 재검이 됩니다. 한 사람이 확정한 합격 5건은 두 번째 확인을 기다립니다. 이 중 5건 모두 삭제한 검사의 기록이므로 해당 검사에서 확인할 수 없고, 재검으로 남습니다.`
- **켠 뒤.** 운영 현황에 원인 문장, `삭제한 검사의 확인 대기 5장`, `확인 대기 중 5장은 삭제한 검사의 기록입니다.`
- **다른 모델을 지정한 뒤.** 두 화면에 붉은 글씨로 `이전 운영 모델의 보류 기간 대조: 합격으로 판단한 사진 6장 중 1장을 사람이 불합격으로 확정했습니다.` 자동 합격 기준과 운영 추이의 두 문장은 새 모델의 번호와 지정 시각을 말합니다.

### 남긴 것

- 첫 화면의 쪽 세기는 합칠 때의 일입니다(위).
- `deletedPhotos`와 기다리는 합격의 수는 추이를 읽을 때마다 삭제한 검사의 기록을 훑습니다. 삭제한 검사가 아주 많은 프로젝트에서 걸리는 시간은 재지 않았습니다.
- 한 장씩 확인에서 자신의 합격을 다시 열면 `당시 판정 합격` 아래에 `확정함: 재검 · 이름 · 시각`이 나옵니다. 앞선 판부터 있던 문장이고 지금 판정을 말하지만, 사람이 재검으로 확정했다고 읽힐 수 있습니다. 이번 네 가지에 없어 고치지 않았습니다.
- 운영 현황의 `삭제한 검사로 집계 보류`(`E.field.deletedCount`) 뒤에 마침표가 없어 다음 문장과 붙어 읽힙니다. 앞선 판부터 그렇습니다.
- 백엔드 전체 묶음은 돌리지 않았습니다.

개발 서버에서 시작한 프로세스는 모두 끝났고 작업 폴더를 지웠습니다. `/tmp/ft-resultcounts-1/`에는 앞선 절이 적은 실행 기록만 남아 있습니다.
