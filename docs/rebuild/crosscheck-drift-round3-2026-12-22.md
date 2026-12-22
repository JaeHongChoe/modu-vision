# 변화 감지 3차 교차 검토 · 2026년 12월 22일

**병합하지 마십시오.** 감시 작업이 보류를 결정했어도 저장 전에 합격이 나갈 수 있습니다. 사람이 찾은 불량이 다른 합격선의 놓침 상한에서 빠지는 경우도 있습니다. 이번에 재현한 22개 항목 중 중대 21개, 경미 1개입니다. 같은 원인에서 파생된 경로와 이미 문서에 적힌 예외를 포함합니다. 앞선 검토의 판정 확정·라인 수정만 합쳐서는 닫히지 않습니다.

검토 기준은 `5ec8fe115`입니다. [이전 검토의 수정 결과](review-claude-drift-2026-12-22.md#수정-결과)를 먼저 읽고 `391effefc` 이후 변경과 그 전에 들어간 C1·C3·C4·C7·C8 수정을 대조했습니다. 제품 코드를 바꾸지 않았습니다. 아래 경로는 별도 표시가 없으면 `backend/api/v2/` 기준입니다. [재현 시험](../../backend/tests/test_crosscheck_drift_round3_2026_12_22.py)은 모두 제품의 감시 규칙(`real_watch`)을 씁니다. 예상 실패는 재현 조건을 통과한 다음 안전 조건을 어겼을 때만 인정합니다.

가장 먼저 막을 곳은 T3·T5·T18의 보류 감지부터 저장까지입니다. 보류를 감지한 뒤에는 다른 계산이 끝나거나 재시작하더라도 그 보류가 사라지지 않아야 합니다. 그다음 복사와 재전송에도 같은 입력의 상태를 적용하고, 사람이 발견한 놓침은 원래 합격 후보와 연결해 다시 세어야 합니다. T7과 T16은 이전 문서가 설명한 동작입니다. 이번 검토에서는 입력을 감시할 수 없을 때 합격을 내보내지 않는다는 기준을 우선했습니다.

## 합격이 나가는 경로

| 경로 | 접수와 확인 | 남은 문제 |
|---|---|---|
| 사진 올리기, 등록 폴더 1회 검사 | `inspection.py:1081–1094,1140–1155,1290–1300`에서 번호를 저장합니다. `765–771,844–852,890–893`에서 사진별로 확인하고 해제 전에 접수한 사진은 다음 창에서 뺍니다. | 저장 직전 대기 표시, 등록 이름 재사용, 감시 공백 |
| 실시간 판정과 이어받기 | `watch.py:143–154,184–190,229–245`에서 직전 전체 탐색의 번호를 파일과 함께 저장합니다. `inspection.py:357–409,844–852`에서 새 모델의 정책과 이어받은 합격도 확인합니다. | 대기 표시는 번호에 남지 않습니다. |
| 실시간 복사 | `inspection.py:475–523`에서 사진을 판정한 모델과 번호를 확인하고, 가로막은 사진은 `pass_recall.py:16–52`를 거쳐 재검으로 돌립니다. | T2 |
| 끝난 검사 복사, 도우미의 복사 | `inspection.py:2570–2583,2661–2708,2730–2741`에서 복사 계획과 공개 직전에 현재 보류를 확인합니다. | T1 |
| 라인 첫 응답과 시운전 | `line_inference.py:523–539,354–376,458–497,656–661`에서 접수한 모델·번호를 확인합니다. 시운전은 같은 판정을 하고 운영 기록을 되돌립니다. | T3 |
| 라인 재전송 | `line_inference.py:562–604`에서 재전송 접수 때 번호를 읽습니다. 이 부품을 직접 확인한 합격은 보류 중 거절하고 대기 중 허용합니다. | T4, T19 |
| 한 장 판정, 도우미가 요청한 판정 | `routes.py:2965–3003`에서 사진을 받기 전과 응답 직전에 번호를 확인합니다. | T7 |

도우미가 시작하는 등록 폴더 검사와 실시간 검사는 같은 경로를 거칩니다. `backend/assistant/operation_preview.py:12–14,73–84`와 `runtime.py:1074–1075,1203`을 읽고 기존 승인 시험을 대조했습니다. 도우미가 직접 보류를 풀거나 일괄 재검을 실행하는 도구는 제외돼 있습니다(`backend/assistant/route_policy.py:59–65`).

## 중대 · 보류와 입력 확인

| 번호와 시험 | 재현 결과와 근거 |
|---|---|
| T1 · `test_finished_copy` | 복사를 시작한 뒤 보류 기록 대기, 감시 종료 표시, 기준 소실, 번호 손상, 보류 후 해제를 각각 끼웠습니다. `inspection.py:2661–2669,2706–2708,2731–2741`은 두 번 다 현재 보류만 읽어 자동 합격을 공개합니다. 설명서가 허용하는 해제 뒤 새 복사와 달리, 같은 복사 도중 보류가 시작되고 끝난 경우입니다. |
| T2 · `test_live_copy` | 실시간 판정 뒤 임시 파일을 쓰는 동안 보류가 대기하거나 감시 종료 표시가 켜지거나 기준이 없어지면 합격 폴더에 사진이 생깁니다. `inspection.py:499–514`의 `overlaps`는 `unwatched`를 보지 않습니다. |
| T3 · `test_waiting_during_line_commit` | 라인이 프로젝트 잠금을 잡고 최종 조건을 읽은 뒤 장부에 저장하기 전에 감시 작업이 보류를 감지하면 첫 응답이 합격입니다. `line_inference.py:370–373,425–441,458–489`은 앞에서 읽은 값을 씁니다. `drift_watch.py:681–686`의 대기 표시는 잠금 밖에서 바뀝니다. 기존 시험은 대기 중 표시만 확인하고 실제 응답을 받지 않았습니다. |
| T4 · `test_replay_on_another_key` | 첫 라인에서 나갔던 합격을 해제 후 다른 라인 키로 다시 요청합니다. 원래 키는 아직 409인데 확인을 마친 다른 키로 같은 요청을 보내면 합격입니다. `line_inference.py:244–258,562–568,596–604`에서 요청 식별에 라인 키가 없고 현재 요청의 입력만 확인합니다. |
| T5 · `test_pending_lost` | 실제 2단계 창을 계산한 뒤 잠금 대기로 저장하지 못하게 했습니다. 재시작 직후를 모사해 메모리를 비우거나, 모델 식별자가 같은 별도 프로젝트가 계산을 끝내거나, 다음 200장이 정상으로 바뀌면 보류·해제 기록 없이 합격합니다. `drift_watch.py:67–72,249–253,681–707`은 모델 식별자만으로 대기 표시를 지웁니다. `backend/main.py:324–330`에서 기존 검사 재개가 감시 시작보다 빠릅니다. |
| T6 · `test_reuse_folder_name` | 등록을 삭제하거나 이름을 바꾼 뒤 다른 폴더를 옛 이름으로 등록하면 새 폴더 첫 장이 합격합니다. `inspection_folders.py:580–585,589–615`에 별도 등록 식별자가 있고 `inspection.py:1296–1300`이 실제 폴더도 확인하지만 `drift_watch.py:377–381`에는 이름만 남습니다. |
| T7 · `test_predict_uses_another_input` | 라인만 확인을 마친 상태에서 한 장 올리면 OK입니다. `routes.py:2998–3003`이 입력을 생략해 `drift_watch.py:235–246`에서 어떤 입력 하나라도 통과하면 열립니다. 이전 문서에 적힌 의도된 예외이지만 입력별 200장 원칙을 벗어납니다. 이 응답은 장부나 사후 재검 대상에도 남지 않습니다. |
| T14 · `test_status_failure` | 상태 조회에서 계산이 실패해 확인 필요가 떴는데 뒤이어 올린 사진은 합격합니다. `drift.py:500–512,544–549`는 조회 안에서만 실패를 표시하고 `drift_watch.py:671–680`은 백그라운드 계산이 실패해야 표시를 저장합니다. |
| T15 · `test_missing_ledger` | 기존 장부를 읽을 수 없는 위치로 옮기면 감시 목록에서 빠집니다. 새 장부에 사진 한 장만 있어도 이전 창의 확인이 남습니다. `drift_watch.py:211–225,759–770,692–701,846–853`은 장부의 동일성과 순번 후퇴를 확인하지 않습니다. |
| T16 · `test_restore_before_hold` | 200장을 확인한 뒤 백업하고 보류를 건 다음 옛 백업을 복원했습니다. 복원 직후 첫 사진이 합격합니다. `backend/team_restore.py:587–602,1273`은 파생 기록을 다시 읽게 하지만 보류 번호와 확인 상태도 과거로 돌아갑니다. 설명서에 보류가 사라진다고 명시된 한계입니다. 과거 백업에 없는 보류를 복구할 수 없다면 복원 뒤 새 사진으로 다시 확인해야 합니다. |
| T17 · `test_missing_legacy_run` | 이전 폴더 검사의 사진 200장이 장부에 남고 검사 파일이 사라진 상태로 업데이트하면 올린 사진은 한 장도 없는데 그 입력이 열립니다. `drift_watch.py:362–364,397–402,411–420`은 읽지 못한 1회 폴더 검사를 올린 사진으로 분류합니다. |
| T18 · `test_concurrent_ticks` | 먼저 시작한 정상 계산을 멈추고 다음 계산이 보류를 감지한 채 잠금에서 시간 초과하도록 했습니다. 이전 계산이 끝나면 현재 창이 여전히 2단계인데 대기 표시가 사라집니다. `drift.py:258–264`와 `drift_watch.py:737–770` 두 곳에서 계산하며 `689–707`은 더 최근 계산의 대기 표시인지 확인하지 않습니다. |
| T19 · `test_carried_replay_after_release` | 사람의 합격을 이어받은 라인 응답이 보류 중에는 거절되지만 해제 직후 같은 요청에 다시 합격합니다. `line_inference.py:227–230,596–604`은 이어받은 합격과 이 부품을 직접 확인한 합격 모두에 같은 사유를 사용합니다. |
| T21 · `test_counter_collision` | 접수 때 번호 1, 저장 번호 손상, 다음 보류·해제 순서에서 다시 1이 됩니다. `drift_watch.py:198–207,279–288`에서 읽을 수 없는 값을 0으로 놓고 증가시키므로 과거 접수와 충돌합니다. 번호 비교 자체의 재현이며 실제 자동 합격에는 다른 조건도 충족해야 합니다. |
| T22 · `test_notice_cleanup_stalls_another_project` | 첫 프로젝트의 알림을 대기열에 넣은 다음 프로젝트 잠금을 잡았습니다. 두 계산 경로가 모두 알림 정리에서 1.5초 이상 기다리는 사이, 이미 2단계인 다른 프로젝트의 새 사진이 합격했습니다. 잠금을 풀자 보류가 걸렸습니다. `drift_watch.py:611–620,707–711`은 정리할 때 `633–648`의 0.5초 제한을 적용하지 않습니다. 이 시험은 두 스레드에서 실제 계산 함수를 같은 순서로 호출해 잠금 시점을 맞췄습니다. |

## 중대 · 재검과 놓침 기록

| 번호와 시험 | 재현 결과와 근거 |
|---|---|
| T8 · `test_miss_after_recall` | 이미 나간 라인 합격을 일괄 재검으로 돌리고 보류를 해제한 뒤 사람이 불량으로 확정하면 놓침은 0건입니다. `drift_watch.py:939–943`에서 `carried.py:539–540,617–632`로 넘어가며 최초 자동 합격 표시가 사라집니다. 재검으로 보낼 때는 아직 사람의 판정 이력이 없어 `decision_records.py:143–148`의 보류 중 확인 표시도 없습니다. `field_evidence.py:774–785,844–847`에서 두 조건 모두 빠집니다. R12와 같은 원인이지만 새 일괄 재검이 먼저 표시를 지우는 별도 경로입니다. |
| T9 · `test_interrupted_recall` | 라인 두 건 중 첫 건 저장 후 중단하고 다시 실행하면 두 건 모두 재검이지만 감사 기록에는 한 건만 남습니다. `drift_watch.py:919–946`에서 검사별·라인 건별로 저장한 뒤 모두 끝나야 `drift.py:624–625`에서 담당자와 장수를 기록합니다. |
| T10 · `test_recheck_attribution` | 다른 담당자가 빈 목록에 다시 요청해도 앞선 담당자의 작업이 마지막 담당자의 시각과 이름으로 바뀝니다. 여러 번 보낸 장수도 합산해 마지막 사람에게 돌립니다. `drift_watch.py:949–960`, `web/src/screens/operation/DriftWatch.tsx:311–314`, `web/src/messages.drift.ts:158–159`와 [표시 재현](../../web/src/screens/operation/DriftWatch.round3.test.tsx)을 대조했습니다. |
| T11 · `test_recovered_audit_hides_held_miss` | 다른 합격선에 반영되던 보류 중 놓침이 같은 원래 합격선에서 표본 놓침을 하나 더 찾자 사라집니다. 원래 합격선은 적발 177건으로 놓침 2건을 포함해도 목표 5%를 충족하지만 다른 합격선은 97건뿐입니다. `field_evidence.py:257–261`은 표본 놓침이 있는 합격선 전체를 제외하고, `267–291,358–368`은 원래 합격선의 상한이 충족되면 공통 중지도 풉니다. 더 많은 불량을 발견했는데 다른 합격선이 열립니다. |
| T12 · `test_same_miss_two_cutoffs` | 같은 부품, 같은 사진을 두 합격선에서 확인하면 독립 놓침 2건입니다. `field_evidence.py:241–264,623–644,804–810`에서 한 합격선 안에서는 묶지만 다른 합격선에는 점수만 넘겨 두 번 셉니다. 불필요하게 막는 방향이지만 독립 부품 수가 실제와 달라집니다. |
| T20 · `test_disputed_miss` | 보류 중 불량을 찾았는데 다른 사람이 이의를 제기하거나 합격으로 고쳐 두 번째 사람을 기다리는 동안 놓침이 0건입니다. 첫 합격 의견에 두 번째 사람이 불량 의견을 낸 경우도 같습니다. `line_inference.py:828–876`의 이력은 남지만 `verdicts.py:329–359`는 미결 상태의 현재 판정을 비우고 `field_evidence.py:756–776`는 그 값만 셉니다. 직접 판정을 철회한 경우와 해결되지 않은 이견을 구별해야 합니다. |

## 업데이트

- **경미 T13 · `test_concurrent_upgrade`**. 두 연결이 처음 동시에 순번을 만들면 두 번째 연결은 잠금 획득 후 이미 만들어졌는지 다시 확인하지 않아 `drift_order.id` 중복 오류가 납니다(`drift_watch.py:389–408`). 두 번째 계산은 실패하지만 첫 연결이 저장한 번호는 남습니다.
- `test_interrupted_upgrade_and_recount`는 이전 결정의 입력 폴더를 읽는 시점과 근거 재계산 직후에 예외를 냅니다. `drift_watch.py:384–408`의 쓰기 트랜잭션과 `field_evidence.py:136–167`의 저장점이 각각 미완료 변경을 되돌립니다. 다시 두 번 열었을 때 두 결정에 순번 두 개, 놓침 한 건, 재계산 기록 한 건을 확인합니다.
- `test_large_upgrade_with_line`은 라인 형태의 작은 합성 기록 100,000건과 적발 근거 97건을 넣었습니다. 첫 실행에서 순번을 매기는 데 0.155초, 순번 부여 시작부터 라인의 합격 응답까지 0.441초 걸렸습니다. 최종 실행에서는 각각 0.180초와 0.403초였고 역시 합격으로 답했습니다. 순번을 매기는 동안 같은 장부를 쓰는 라인 요청은 `line_inference.py:244–246`에서 기다립니다. 모델 추론 시간 제한은 이 대기 뒤에 적용됩니다(`618–626`). 장부 연결의 잠금 대기는 15초입니다(`decision_records.py:118–120`). 검사마다 파일을 여는 비용, 실제 생산 기록 크기, 15초 초과는 측정하지 않았습니다.

## 확인한 동작과 범위

- 보류 번호가 정상일 때 시계 역행과 이력 삭제는 번호 비교를 무력화하지 못했습니다. 이미 저장된 보류가 있으면 C1·C2·C3, 기존 실시간 검사의 대기 파일(C4), 라인 첫 응답과 같은 요청 재전송은 차단됐습니다. 보류 중 만든 백업과 보류 전 백업은 구별해야 합니다.
- 입력별로 199장과 200장 경계를 확인합니다. 올린 사진은 하나의 입력이고 같은 등록 폴더를 실시간과 한 번 검사로 읽으면 같은 입력입니다. 새 라인 키는 새 요청과 같은 요청 모두 다른 키의 확인 이력만으로 열리지 않습니다. 여러 모델을 거친 실시간 검사는 각 사진의 정책을 읽습니다. 계산 실패를 백그라운드에서 감지한 경우, 기존 모델에 기준이 없는 경우, 사진 크기만 크게 달라진 경우의 보류를 확인합니다. 설정에서 알리기만 선택하면 감시가 새 보류를 만들지 않는 것은 명시된 선택입니다.
- C5·C6은 입력별 집계와 측정 누락 5% 기준으로 바뀌었습니다. C7의 별도 반복 작업은 손상된 다른 프로젝트나 응답하지 않는 알림 수신기의 영향을 줄입니다. 프로젝트 쓰기 잠금은 0.5초씩 시도하며 10초 뒤 감시 불가로 표시합니다. 감시 작업 정체는 60초가 지나야 표시합니다. T1·T2는 실제 스레드를 종료하지 않고 제품이 쓰는 종료 표시를 켰습니다. 정체가 표시되기 전까지 합격을 막는다는 보장은 없습니다.
- 일괄 재검은 원인 입력과 모델이 같은 기록 중 추정 시작 순번 이상인 자동 합격만 고릅니다. 추정할 수 없으면 최근 비교 창 전체입니다. 직접 확인한 합격, 이어받은 합격, 시험 검사, 종류별 분류는 제외합니다. 삭제 등으로 검사 파일이 없으면 보낼 수 없는 수에 넣습니다. 화면 목록은 기본 200건, 최대 500건이고 일괄 처리는 전체입니다(`drift_watch.py:865–893`, `drift.py:600–626`). 관리자·프로젝트 담당자만 실행하고 보류 식별자를 확인합니다(`access.py:477`, `drift.py:462–469`). 실시간 사본은 재검으로 옮기고 이미 내보낸 판정별 사본, CSV와 라인 응답은 되돌리지 않습니다. 장부 변경은 웹훅이 설정돼 있으면 발신 대기열에 넣습니다(`decision_records.py:149–154`). 별도 회수 알림은 생략합니다(`drift_watch.py:941–942`).
- 목표 5%에서 놓침 0건은 적발 97건, 놓침 1건은 적발 126건과 놓침 1건을 합친 127건입니다. `sequential_gate.py:7–23`의 역산과 독립적으로 `0.4^놓침 × (0.98/0.95)^적발 ≥ 20`을 경계 양쪽에서 확인합니다. 직접 정정·철회는 다른 합격선에도 반영되고, 검사 영역이 달라져 비교할 수 없는 점수는 보수적으로 셉니다. 다른 모델로는 이전하지 않습니다. 같은 판정을 이어받은 기록은 추가 근거가 되지 않습니다.
- `backend/conftest.py:85–100`의 대역은 명시적 보류는 남기지만 200장 외에 기준 없음, 계산 실패, 감시 정체, 쓰기 대기도 한꺼번에 없앱니다. 검토 기준 커밋에서 `real_watch`를 요청한 기존 파일은 2차 교차 검토와 선행 검토 두 개뿐입니다. 그 안에 라인·이어받기·실시간 복사 통합 사례가 있습니다. 독립적인 라인·판정 확정·복사 시험 묶음은 이 조건을 보장하지 않습니다. 제품의 전체 경로에서 이 대역을 사용하는 코드는 찾지 못했습니다.
- `test_crosscheck_drift_2026_12_20.py`의 계산 대역 이동, 누락 10장, 해제 직후 전체 탐색 대기와 `test_drift_watch.py`의 해상도 2단계·밝기 주의 수정은 새 규칙에 맞습니다. 해제 직후 바로 다음 합격을 기대하는 기존 시험은 200장 대역에서만 성립합니다. `test_crosscheck_line_concurrency_2026_12_22.py`에는 이력 밖으로 밀린 경우가 추가됐습니다. 2차 R8 시험 자체는 두 프로세스가 이미 동작하면 합격이 나온다고 명시하는 쪽으로 바뀌었습니다. 시작 차단은 별도 `test_server_lock.py`와 `backend/main.py:296–303`이 맡습니다.

## 개발 서버 시험

제품 기준은 `5ec8fe115`입니다. `68424abe2`에서 3차 교차 검토와 웹 시험을 추가했고 `342482b05`에서 감시 종료와 알림 정리 중 잠금 대기를 추가했습니다. 초기 3차 시험은 `5ec8fe115`에 첫 시험 커밋과 같은 파일을 얹어 4건 통과, 30건 예상 실패였습니다. 아래 합계에는 최종 실행만 포함했습니다.

| 파일 | 시험 기준 | 통과 | 예상 실패 | 건너뜀 | 실패·오류 |
|---|---|---:|---:|---:|---:|
| `test_crosscheck_drift_round3_2026_12_22.py` | `342482b05` | 4 | 33 | 0 | 0 |
| `test_crosscheck_drift_round2_2026_12_22.py` | `68424abe2` | 22 | 3 | 0 | 0 |
| `test_review_claude_drift_2026_12_22.py` | `68424abe2` | 68 | 2 | 0 | 0 |
| `test_drift_watch.py` | `68424abe2` | 26 | 0 | 0 | 0 |
| 백엔드 합계 | | 120 | 38 | 0 | 0 |
| `DriftWatch.round3.test.tsx` | `68424abe2` | 0 | 1 | 0 | 0 |

웹 시험 파일의 ESLint와 Prettier 검사를 통과했습니다. 기존 예상 실패는 R11·R12·R13과 C9·C10입니다. 제품에서 실패할 것으로 표시한 시험이므로 예상 실패는 결함 재현을 뜻합니다.

개발 서버에서 실행 전 부하와 GPU 사용률을 확인하고 1분 부하가 40을 넘을 때는 기다렸습니다. 첫 시도에서는 기본 파이썬 명령이 없어 프로젝트 지정 실행 경로로 바꿨습니다. 웹은 설치된 시험 실행기가 없어 잠금 파일로 의존성을 오프라인 설치한 뒤 실행했습니다. 부하 확인용 대기 명령, pytest와 시험 서버·하위 프로세스, npm 설치, Vitest, Prettier, ESLint는 모두 종료됐습니다. 작업 사본과 임시 폴더에서 남은 프로세스 0개를 확인했고 `mvr --drop`으로 두 폴더를 지웠습니다. GPU 작업은 하지 않았습니다.

## 남은 한계

실제 카메라·PLC·외부 수신, 실부하, Windows 잠금과 공유 파일 시스템, 생산 모델 추론, 전체 백엔드·브라우저 묶음은 확인하지 않았습니다. 서버 잠금 전용 시험과 12월 20일 교차 검토 파일은 코드만 읽었습니다. 합성 사진과 모델 대역을 사용했습니다. T5에서 두 프로젝트는 같은 모델 식별자를 쓰도록 만들었습니다. 실제로 서로 다른 프로젝트의 새 모델 식별자가 충돌할 빈도는 측정하지 않았습니다. T5의 재시작은 프로세스 메모리 초기화 모사이며 T16은 백업·복원 함수를 사용합니다. T20은 최초 판정과 보류 해제에 실제 API를 쓰고 이후 이견은 판정 이력·저장 함수에 직접 입력했습니다. 일부 시험은 200장 확인을 마친 초기 상태를 직접 저장하고 이후의 입력 확인과 보류는 제품 함수에 맡겼습니다. 검토 중 제품 코드와 API 형식을 변경하지 않았습니다.

<details>
<summary>예상 실패 시험 전체</summary>

```text
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_finished_copy[waiting]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_finished_copy[baseline]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_finished_copy[number]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_finished_copy[released]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_finished_copy[ended]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_live_copy[waiting]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_live_copy[baseline]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_live_copy[ended]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_waiting_during_line_commit
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_replay_on_another_key
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_pending_lost[restart]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_pending_lost[other-project]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_pending_lost[next-window]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_reuse_folder_name[rename]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_reuse_folder_name[remove]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_predict_uses_another_input
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_miss_after_recall
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_interrupted_recall
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_recheck_attribution
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_recovered_audit_hides_held_miss
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_same_miss_two_cutoffs
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_concurrent_upgrade
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_status_failure
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_missing_ledger
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_restore_before_hold
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_missing_legacy_run
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_concurrent_ticks
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_carried_replay_after_release
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_disputed_miss[dispute]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_disputed_miss[pending]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_disputed_miss[second-ng]
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_counter_collision
backend/tests/test_crosscheck_drift_round3_2026_12_22.py::test_notice_cleanup_stalls_another_project
backend/tests/test_crosscheck_drift_round2_2026_12_22.py::test_audit_after_reject
backend/tests/test_crosscheck_drift_round2_2026_12_22.py::test_line_miss_after_release
backend/tests/test_crosscheck_drift_round2_2026_12_22.py::test_replay_after_held_miss
backend/tests/test_review_claude_drift_2026_12_22.py::test_a_damaged_project_does_not_end_the_alert_loop
backend/tests/test_review_claude_drift_2026_12_22.py::test_a_line_part_does_not_inherit_the_pass_of_another_part
T10 두 담당자가 보낸 누적 장수를 마지막 담당자가 모두 보냈다고 표시하지 않는다
```

</details>
