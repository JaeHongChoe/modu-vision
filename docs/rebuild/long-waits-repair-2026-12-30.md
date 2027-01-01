# 판정 장부를 오래 기다리는 문제와 합격 취소 · 2026-12-30

합격 취소를 저장하기 전에 해당 사본을 합격 폴더에서 먼저 꺼냅니다. 폴더가 응답하지 않아도 취소는 저장합니다. 이때 사본이 남았다는 경고와 수신처가 취소 통보를 아직 확인하지 않았다는 경고는 따로 표시할 수 있습니다. 어느 한쪽이 끝나도 다른 쪽 경고는 남습니다.

## LL1–LL9와 운영 현황 검사

[잠금 순서](lock-order-2026-12-29.md)와 [교차 확인 결과](crosscheck-longlocks-2026-12-30.md)를 기준으로 수정했습니다. 아래 측정은 모두 개발 서버에서 `mvr`로 실행했습니다.

| 항목 | 원인과 수정 | 확인한 사례 |
|---|---|---|
| LL1·LL2, R741 | 사본 한 장을 꺼낼 때 장부와 검사 파일을 다시 열었고 실패하면 프로젝트별 60초 주기까지 기다렸습니다. 본인의 합격 취소, 같은 사진을 다른 검사에서 불합격 처리한 경우, 앞서 합격한 사진을 재검으로 돌리는 경우 모두 이미 확보한 쓰기 권한으로 이름을 먼저 바꿉니다. 사본의 등록 정보와 파일을 대조하고 기존 파일을 덮어쓰지 않습니다. 승인 전 모의 실행에서는 옮기지 않습니다. | `test_the_file_leaves_with_the_first_round_after_the_lock`, `test_a_locked_inspection_does_not_keep_a_withdrawn_file` |
| LL1·LL2, 중단과 재시도 | 이름을 바꾼 직후 저장이 취소되면 기록은 합격이고 파일은 재검입니다. 다시 시작해도 합격 폴더로 되돌리지 않습니다. 실패한 이동은 장부에 남기고 5초마다 다시 시도합니다. 진행 중인 작업은 중복 예약하지 않습니다. 이동 확인에는 출발지와 목적지를 먼저 사용합니다. 합격 폴더 안으로 내보낼 때는 잠긴 검사 파일을 기다리지 않습니다. | `test_stop_after_withdrawal_before_commit_leaves_the_copy_out`, `test_a_refused_rename_warns_the_reviewer_and_retries_in_each_short_round`, `test_a_manager_recalling_passes_learns_of_a_blocked_folder` |
| LL3 | 먼저 잠금을 얻은 사람이 기다릴 수 있는 시간이 끝나면 뒤에 온 요청도 거절됐습니다. 쓰기를 시작하기 전 예약에 실패하면 각 요청이 처음부터 가진 시간 중 남은 만큼 다시 기다립니다. 쓰기 시작 후 커밋에 실패하면 묶음 전체를 취소합니다. | `test_a_late_leader_does_not_refuse_a_fresh_peer`, `test_a_fresh_peer_rejoins_and_stores_exactly_once` |
| LL4 | 검토 속도 표에만 남은 행은 집계에서 뺍니다. 판정 행이 있고 내용이 비었거나 손상된 경우는 계속 손상으로 셉니다. | `test_a_pace_row_without_its_decision_says_nothing`, `test_dirty_pace_keeps_damaged_records` |
| LL5, R727 | 두 버전에서 같은 합격 후보였던 사진 수를 관리자용 응답의 `UpgradeModelCheck.heldCandidates`에도 넣었습니다. `unchanged`에 포함된 수입니다. 집계 전 보고서는 값이 없거나 `null`입니다. | `test_the_page_of_the_administrator_names_the_held_candidates` |
| LL6 | 5 ms 간격으로 쓰기 예약을 거듭하면 일반 작성자가 끼어들지 못했습니다. `BEGIN IMMEDIATE`가 충돌할 때만 다음 시도 전 5, 10, 20, 40, 80, 이후 최대 100 ms를 남은 시간 안에서 기다립니다. 읽기와 대기 시간 0인 호출은 그대로입니다. | `test_reservations_leave_widening_gaps_for_ordinary_writers` |
| LL7·LL8 | 한 검사의 두 재시도가 시작 시각 하나를 지워 실시간 검사가 멈췄습니다. 각 구간이 따로 시작 시각을 보관하고 없어져도 종료 처리가 검사를 막지 않습니다. 같은 서버에서 검사를 다시 시작하면 앞선 합계가 이어집니다. 분 단위 로그와 장시간 시험의 예외 수집에는 같은 중복 삭제가 없었습니다. 시계나 기록기가 고장 나도 검사와 로그 읽기를 계속하도록 했습니다. | `test_two_waits_of_one_watch_do_not_stop_it`, `test_the_times_go_on_when_a_watch_goes_on`, `test_bad_trace_and_log_do_not_stop_the_next_line` |
| LL9 | 수신처가 합격을 받은 뒤 취소 통보를 확인하지 않은 상태를 판정별로 보관합니다. 재시도 중에도 유지하고 현재 판정의 취소 통보가 확인되거나 다시 합격하면 지웁니다. 전송 주기는 그대로입니다. | `test_the_person_sees_that_the_correction_is_not_delivered`, `test_receiver_warning_lasts_until_the_correction_is_accepted` |
| 운영 현황 | 시험용으로 만든 두 표에 `arrivals`가 빠졌습니다. 실시간 검사 도입 때부터 만든 표이므로 시험에서 실제 폴더 검사를 시작하고 멈춘 뒤 확인합니다. | `test_status_reads_the_watch_after_a_commit` |

### 이동 시간과 쓰기 대기

| 개발 서버에서 실행한 조건 | 판정별 복사 | 실시간 검사 |
|---|---:|---:|
| 측정 부하 | 21.60→21.15 | 21.13→20.57 |
| 합격 폴더에서 꺼낸 시간 | 34.6 ms | 39.3 ms |
| 합격 취소 요청 전체 | 273 ms | 261 ms |
| 저장 직후 장부를 잠갔을 때 파일이 나갈 때까지 추가 대기 | 0 ms | 0 ms |
| 잠금 해제 후 이동 기록 확인 | 247 ms | 236 ms |
| 목적지 장애 해소 후 자동 재시도와 이동 기록 확인 | 0.52초 | 5.12초 |

한 트랜잭션에서 첫 이동을 기다리는 시간은 합쳐서 250 ms입니다. 일괄 재검은 폴더에 다녀오면 장부를 놓고 다음 사진을 처리합니다. 5초는 재시도 간격입니다. 저장 장치가 응답하지 않거나 파일을 계속 잠근 동안에는 완료 시각을 보장할 수 없습니다.

LL6은 작성자 여섯이 각각 20 ms 동안 파일을 잡고 0.3초씩 쉬는 동안 일반 작성자가 15회 썼습니다. 고정 간격에서는 부하 18.56→18.35에서 최장 4.232초, 간격을 늘린 경우 부하 18.35에서 최장 0.079초였습니다. 두 번 모두 일반 쓰기 거절은 0건이었습니다. 그동안 다른 여섯 작성자가 완료한 쓰기는 각각 51건과 6건입니다. 한 차례씩 측정한 값이며 고정 간격에서 화면의 2초 한도를 넘겼습니다.

### 업데이트 직후의 수신처 경고

`cf7513eb87`을 합친 뒤 `backend/upgrade_changes.py`의 판정 장부 목록에 `notice_corrections`를 등록했습니다(수정 `e765f6a41b`). 수신처의 확인을 기다리는 판정 번호만 보관합니다. 접근 권한과 판정에는 영향이 없고 설정 비교에서 제외합니다.

1. `notice_pass_due`를 먼저 준비합니다. `notice_corrections`가 없을 때만 생성과 첫 채우기를 한 트랜잭션에서 처리합니다.
2. `notice_pass_due`에 있고 `notice_told`에 합격 또는 `OK`가 기록됐거나 수신 확인이 불확실한 판정 중, 현재 합격이 아닌 것을 넣습니다. 현재 기록이 사라졌거나 읽히지 않아도 경고를 남깁니다. 전송 대기열에만 있었던 합격, 취소 통보가 확인된 판정, 지금도 합격인 판정은 제외합니다.
3. 다음 시작부터는 다시 채우지 않습니다. `test_upgrade_recovers_the_receivers_outstanding_correction`에서 미전송, 확인 실패, 확인 완료, 대기열에만 있던 합격, 현재 합격, 지운 뒤 재시작을 구분합니다. `test_an_older_ledger_builds_pass_receipts_before_the_warnings`는 두 표가 모두 없던 장부를 엽니다.

개발 서버 부하 24.71에서 합성 판정 1,000,000건 중 수신처에 보낸 합격 100,000건, 취소 1,000건을 준비했습니다. 첫 장부 열기는 0.173초였고 이 중 표 생성과 채우기에 0.169초가 걸렸습니다. 경고 1,000건을 복구했습니다. 자료 준비를 마친 뒤 장부를 처음 여는 구간만 측정했습니다.

## 화면에서 경고를 읽는 방법

두 필드의 형식은 `string | null`이며 생략할 수 있습니다. 경고가 없으면 필드가 없거나 `null`입니다. 서버가 보낸 다음 문장을 그대로 표시합니다.

| 필드 | 문구 |
|---|---|
| `passCopyWarning` | 합격 폴더에서 사본을 옮기지 못했습니다. 합격 폴더에 남은 사본을 출하에 사용하지 마십시오. 서버가 다시 시도합니다. 운영 현황에서 확인하십시오. |
| `correctionWarning` | 수신처에서 합격 취소 통보를 받았는지 아직 확인되지 않았습니다. 해당 부품을 출하하지 마십시오. 운영 현황에서 통보 상태를 확인하십시오. |

아래 주소 앞에는 모두 `/api/v2/projects/{project_id}`가 붙습니다.

| 응답 | 주소 | 경고 범위 |
|---|---|---|
| `InspectionPhoto` | `POST` 또는 `DELETE /inspections/{jid}/photos/{pid}/decision`, `POST /inspections/{jid}/photos/{pid}/settlement`, `PUT /inspections/{jid}/photos/{pid}/regions/{index}/decision` | 방금 한 판정 또는 취소 |
| `LineConfirmed`, `LineDecision` | `PUT /line-decisions/{decision_id}/confirmation`, `PUT /line-decisions/{decision_id}/settlement` | 방금 한 라인 판정 또는 취소 |
| `DriftWatch` | `POST /drift/watch/recheck` | 방금 재검으로 돌린 판정 |
| 사진 목록 | `GET /inspections/{jid}/photos`, `GET /inspections/{jid}/rows` | `items` 중 해당 사진 |
| 검사 상세 | `GET /inspections/{jid}` | 해당 검사에 남은 경고 |
| 운영 현황 | `GET /operations-status` | 프로젝트 전체에 남은 경고 |

사본이 합격 폴더에서 나간 사실을 확인하면 사본 경고가 사라집니다. 운영 현황에서는 `passCopyIssues.inPassFolder`가 0보다 클 때 표시합니다. 위치가 불확실하거나 파일을 찾지 못한 경우에는 `passCopyIssues`의 별도 조치 안내를 유지합니다. 수신처 경고는 해당 범위에서 마지막 취소 통보가 확인되거나 해당 판정이 다시 합격하면 사라집니다.

운영 현황은 화면이 열려 있는 동안 15초마다 다시 읽습니다. 검토 화면에서도 처음 열 때와 열어 둔 동안 검사 상세나 운영 현황을 다시 읽어야 합니다. 서버가 변경을 따로 보내지 않으며 이동과 통보 결과는 사진의 `changedAfter`만으로 알 수 없습니다. 경고가 바뀌면 해당 사진이 있는 목록을 다시 읽습니다. 검사 목록, 라인 기록 조회, 변화 감시 조회와 `GET /decisions`에는 이 문구가 없습니다. 다른 판정의 응답에 경고가 없거나 조회가 실패했을 때는 앞선 경고를 지우지 않습니다.

## 앞선 장부 작업

개발 서버에서 합성 자료로 측정했습니다. B·D·F는 각 20쌍의 중앙값과 최댓값이며 단위는 초입니다. 부하는 각 측정 구간의 값입니다.

| 항목 | 수정과 결과 |
|---|---|
| A | 인덱스를 갖춘 기준 버전에서 15.1초 점유가 재현되지 않았습니다. 부하 17.49~17.57에서 검토 580건은 0.431초, 라인 10만 건은 0.00034초였습니다. 부하 32.50~32.68에서 검토 설정 저장은 0.728초에 성공했습니다. 별도 수정은 하지 않았습니다. |
| B | 운영 현황의 검사 사양 첫 읽기를 재시도합니다. 저장 중 조회가 부하 23.71~25.28에서 0.271/0.613, 수정 후 부하 37.42~38.22에서 0.243/0.671이었습니다. |
| C | 장부 식별과 앞선 재검 기록은 판정 장부를, 변화 감시의 순번 확인은 별도 파일을 기다렸습니다. 부하 23.36~23.77에서 5초 뒤 실패했던 세 경우 모두 첫 충돌 후 다시 읽었습니다. |
| D | 장부 10만 건의 이전 판정 순번을 쓰기 전에 해석하고 정렬합니다. 한 번에 2,048건씩 준비합니다. 부하 17.49~23.40에서 3.064/4.351, 수정 후 부하 37.52~42.71에서 1.238/1.586이었습니다. 쓰기 점유는 0.181/0.220이었습니다. |
| E | 합격 폴더로 내보내는 단계 밖에서는 사진을 대조할 때 두 차례에 걸쳐 합계 5초까지 기다립니다. 복원 후 합격 사본이 저절로 돌아오지 않는 R670 사례는 20회 모두 통과했습니다. |
| F | 검토 속도 계산에 필요한 이력만 읽고 커서를 닫은 뒤 해석합니다. 부하 27.35~32.57에서 10만 건 중 사람 판정 10%를 두고 1.977/2.116에서 0.743/1.014로 줄었습니다. |
| G, R697 | 저장한 판정에는 다음 작성자를 기다리지 않고 응답합니다. 검토 배정 해제에 실패해도 저장 결과를 돌려줍니다. 라벨 추가 시 변화 감시 순번 작업을 최대 1.5초 기다립니다. 이전 장시간 실행의 장부 열기 오류 890건과 연결 오류 491건은 남은 로그로 작성자를 특정할 수 없었습니다. |
| H | 관리자 검사 상세의 `watchTimings`에서 서버 시작 이후 누계와 최장 시간을 봅니다. 지연 중에는 1분마다 기록합니다. 장시간 시험에서 서비스 로그 전체와 예외 종류별 최초 호출 위치, 발생 횟수와 처음·마지막 시각을 보존합니다. 예외 표에서 경로, 코드 본문과 오류 문장은 제외합니다. |
| R722·R727·R729 | 업데이트 비교가 장부 사용 중 응답을 받으면 `Retry-After`를 따르며 30초 안에 최대 다섯 번 다시 요청합니다. 기한이 끝나면 재시도를 안내하고 종료값 5를 돌려줍니다. 두 버전에서 같은 합격 후보인 사진은 LL5처럼 따로 셉니다. 서비스 쓰기 제한 기록이 없으면 관리자 안내의 ‘서비스 쓰기 제한’에 따라 `deploy/install-service`를 다시 실행하도록 알립니다. |

H의 20분 측정에서는 CPU 3개를 사용했습니다. 부하 20.92에서 시작해 17.43~44.08, 평균 26.70이었습니다. 사진 3초, 라인 요청 2초, 사람 판정 10초 간격으로 사진 400장, 예측 396건, 라인 요청 600건, 판정 120건, 취소 7건을 처리했습니다. HTTP 503과 종료 시 대기 건수는 모두 0이었습니다. 사진 처리 누계 92.809초 중 저장이 76.853초, 예측이 13.797초, 프로젝트와 장부 대기는 각각 0.166초와 0.140초였습니다. 재시도는 없었습니다. 이 측정에서는 이전 12시간 실행의 지연이 재현되지 않았습니다.

## 확인 범위

`59692dee7f`의 LL1–LL9 확인은 개발 서버 `mvr`에서 21개 파일을 실행했습니다. 392건 통과, 실패와 건너뜀 0건, 기존 예상 실패 1건이었습니다. 이 중 교차 확인 48건이 모두 통과했습니다. 이번 추가 작업은 업데이트와 통보, LL9, 정적 검사를 대상으로 했습니다. 전체 백엔드와 12시간 운전은 다시 실행하지 않았습니다. 화면 표시는 별도 작업입니다.

안내서 문안은 다음과 같습니다.

> 합격을 취소한 사본을 옮기지 못하면 서버가 약 5초마다 다시 시도하므로 운영 현황에서 사본 이동과 합격 취소 통보를 확인하고 해당 부품은 출하하지 마십시오.

## 두 번째 확인 · LL10–LL14와 합친 뒤의 세 회귀

기준은 공동 작업본 `b766914bb6`에 삭제 승인과 정정 통보를 맞춘 `0abbc9f717`을 합친 `e679df15d4`입니다. 위의 ‘업데이트 직후의 수신처 경고’ 중 첫 채우기 조건을 아래와 같이 넓혔습니다.

### 업데이트 비교와 사본

- R767(`607c3bec81`). 업데이트를 되돌려도 라인 폴더의 파일은 복구할 수 없습니다. `MODU_UPGRADE_COMPARISON`이 켜져 있으면 `live_copies.line_outputs_allowed`가 변경을 막습니다. 판정 저장 전 이동, 장부가 없을 때 검사별 영수증에 따른 이동, 대기열 처리와 두 재시도 주기, 중단된 복사 정리와 시작 때 폴더 대조, 실시간 검사와 판정별 복사 공개, 보관 기한에 따른 삭제에 적용합니다. 임시 파일 회수, 다른 이름으로 옮겨 두기, 되돌리기 도구가 쓰는 공통 이름 변경과 삭제도 막습니다. 대기열은 남으므로 실제 시작 때 이동합니다. 비교 도구는 원래 입력과 통보 작업을 시작하지 않습니다. 직접 호출에 대비해 `deliver`와 `_deliver_one`도 즉시 반환하므로 삭제 직전의 정정 통보도 나가지 않습니다.
- R770(`c47a3c917`). 개발 서버 `mvr` 부하 31.23에서 최초 합격 사본 1개, 백업 중 불합격을 저장하기 전 이동 직전 1개, 이동 후 0개였습니다. 최초 복사가 성공했고 백업 직후에 파일을 찾는 준비 조건이 실패했습니다. 기존 시험은 저장 뒤의 이동만 멈췄습니다. 폴더가 첫 이동을 거부하고 재시도 전에 서버가 중단되는 조건을 만들고, 복원한 서버가 사본을 처리한다는 검사를 유지했습니다.
- R772(`2c464ce485`). 개발 서버 `mvr` 부하 22.83에서 `PassWithdrawalRetry`가 5초 차례를 쓰자 `DecisionFollowUp`이 건너뛰었습니다. 웹훅과 메일은 각각 0.25초와 1초였습니다. 시험은 스레드마다 한 번씩 실행하고 두 프로젝트에 모두 긴급 이동을 넣습니다. 긴급 이동도 첫 장부 열기가 끝나지 않은 프로젝트만 건너뜁니다. 첫 프로젝트는 방문하지 않고 둘째에서 복사, 긴급 이동, 후속 확인, 라인, 입력, 변화 감시, 웹훅과 메일을 각각 한 번 실행하는지 확인합니다.

### 수신처의 확인과 실제 판정

`ab96d8108f`에서 `decision_records.correction_warnings`가 수신처에 합격이 전해졌을 가능성과 현재 합격 여부를 대조합니다. 첫 채우기, 판정 변경, 설정 변경, 수신처에 보낼 때의 대조, 손상된 기록의 재검 처리와 위의 세 조회 범위가 같은 경고 목록을 씁니다. 사진은 해당 번호, 검사는 해당 검사 범위, 운영 현황은 프로젝트에서 미확인 건이 하나라도 있는지를 읽습니다. 화면 응답에 들어가는 필드와 문구는 위와 같습니다.

- LL10. 저장된 합격이라도 현재 설정에서 두 번째 사람의 확인이 필요하면 경고합니다. 설정을 바꿀 때 사람 판정 색인을 한 번에 최대 200건씩 대조합니다. 합격이 다시 유효해지거나 현재 통보의 수신이 확인되면 지웁니다. 과거 통보에 대한 응답으로 새 경고를 지우지 않습니다. 발송 대기열에만 넣었던 합격은 수신처에 제시한 기록이 없어 경고하지 않습니다.
- LL11. 복원 시 이전에 재검 통보를 받았다는 확인은 백업 뒤의 합격을 배제할 수 없습니다. `restore_notices._tell_again`에서 불확실한 영수증을 다시 대조 대상으로 두고, 백업의 경고 목록을 폐기합니다. 첫 열기에서 새로 채웁니다. 통보를 거부해도 경고는 남습니다.
- LL12. 2026-12-23 이전의 통보 이력이 없는 장부에서는 과거 수신 여부를 알 수 없는 판정을 미확인으로 둡니다. 첫 화면부터 현재 합격이 아닌 해당 사진과 검사, 프로젝트 운영 현황에 ‘해당 부품을 출하하지 마십시오’가 표시될 근거가 있습니다. 이력이 없다는 이유만으로 과거 사진을 새 주소에 일괄 전송하지 않습니다. 이미 대기 중이던 정정 통보는 계속 처리합니다.
- 개발 서버 `mvr` 부하 28.38→28.59에서 합성 판정 100만 건이 모두 재검이고 통보 이력이 없을 때 첫 장부 열기 2.446초, 경고 100만 건이었습니다. 운영 현황과 검사에서 경고 유무를 읽는 두 색인 조회는 합계 0.074 ms였습니다. 전체 페이지 시간은 아닙니다. 전부 미확인이면 개별 경고만으로 우선순위를 정할 수 없습니다. 개별 출하 금지는 유지하고 운영 현황에는 이력 없음과 최근 통보 실패를 나눠 건수와 함께 표시하고, 상세 목록은 한 번에 100건씩 읽도록 제안합니다.
- LL13·LL14(`127f7d69e3`). 저장 전 이동한 파일의 키를 이동 스레드에 남겨 늦게 끝난 이동도 다음 회차에 대조합니다. 대기 중인 이동이 없는데 등록 위치가 여전히 합격이면 시작 때와 같은 폴더 대조로 위치 불일치를 알립니다. 이동을 임의로 취소하지 않습니다. 첫 채우기는 저장점에서 먼저 쓰기 권한을 얻고 표가 있는지 다시 확인합니다. 읽기 잠금을 잡은 채 쓰기로 바꿀 때 발생한 즉시 거절이 없어지고, 다른 열기는 호출자의 남은 대기 한도 안에서 기다립니다. 읽기 전용 삭제 미리보기와 실제 삭제는 기존의 원본 영수증 대조를 유지합니다.

`test_correction_on_each_page_at_change_and_upgrade`는 취소, 같은 사진의 다른 불합격, 두 사람 확인, 복원, 이력 없음, 대기열에만 있던 합격, 정정 확인, 유지된 합격을 세 조회에서 대조하고 첫 채우기 뒤 반복합니다. 두 번째 교차 확인 파일에서는 엄격한 예상 실패 표시 13건만 해제했습니다. 첫 파일과 두 파일의 검증 조건은 그대로입니다.

### 합류 뒤 드러난 차이와 재현

개발 서버에서 `mvr`로 합류 전 `41c4c96def`의 사례 13개를 대조했습니다. 12건 통과, AC3 한 건만 예상 실패였습니다. `test_decision_summary.py::test_summary_includes_last_line_and_watch_beyond_ten_pages`는 이 대조에서 합류 전과 뒤 모두 통과했지만 아래 전체 파일 실행에서는 한 번 503을 받았습니다. 검사 조회의 장부 열기가 한 번 늘어난 문제는 제 변경에서 생겼습니다. `d54840f30a`에서 검사 파일을 읽기 전 이미 연 장부로 처리했습니다.

- R773. 개발 서버 부하 34.09→33.26에서 합격 사본의 이름을 바꾼 뒤 저장 장치의 동기화를 붙잡았습니다. 시험 시작 9.998초에 이름을 한 번 바꾸고 10.240초에 판정 쪽의 대기가 끝났습니다. 같은 폴더가 아직 응답하지 않아 기록 쪽이 10.432초에 실패를 썼습니다. 두 번째 이름 변경은 없었습니다. `ecd7b318ac`에서 사본별로 진행 중인 이동을 찾아 잠금 없이 저장 장치의 한도 20초 중 남은 시간만 기다립니다. 250 ms는 판정 저장 쪽의 한도입니다.
- R774. 같은 실행에서 첫 회차의 `inspection_unavailable`에 `waited_for=True`, `unreadable=False`인 채로 이동했습니다. 시작 중에는 첫 화면과 운영 현황이 서로 다른 회차를 보았습니다. `9bec39a88c`에서 같은 사진에 별도 불합격이 없다면 첫 회차는 기다립니다. 다음 회차에 열리면 움직이지 않습니다.
- R775. 사람이 재검 사본을 합격으로 옮기고 원래 자리에 다른 파일을 둔 경우입니다. 이름이 겹쳐 다른 이름으로 나온 사본의 기록을 합격 경로에서만 찾아 다음 합격 때 `copy_not_on_record`로 남았습니다. `9bec39a88c`에서 이전 기록의 실제 경로를 따라갑니다. 다른 파일은 그대로 둡니다.
- 이동 중 파일이 바뀐 네 사례. 폴더를 여는 동안 원본을 다른 곳에 두고 같은 이름으로 쓴 파일까지 바로 옮겼습니다. `ac2f53ea2b`에서 처음 본 파일과 실제 연 파일이 다르면 그 시도는 중단하고 운영 현황에 대기와 교체 사유를 남깁니다.
- R779. 두 프로젝트 모두 사본이 먼저 나갔고 10건 모두 기록됐습니다. 두 건씩 기록할 때 마지막 한 건씩은 개별 경로를 타서 여섯 번 중 네 번만 관찰됐습니다. `8a72c939b2`에서 모든 묶음을 `_record_left`에 보냅니다. 한 건이면 필요한 두 폴더만 열고 검사 파일이 바쁠 때 즉시 두 번 시도하지 않도록 그 안에서 `_settle_file`로 대조합니다. 두 프로젝트의 이동 순서와 기록 횟수를 확인하는 시험은 그대로입니다.
- R780. 기존 시험은 저장 후 처리만 멈춰서 거절을 설치하기 전에 이미 파일 5개가 실제 불합격 폴더로 이동했습니다. `38e78d742b`에서 첫 시도와 재검으로의 우회를 저장 장치가 모두 거절하게 했습니다. 세 시험의 기존 검증은 그대로입니다. `test_a_reject_folder_that_takes_nothing_holds_no_file_in_the_pass_folder`는 불합격 폴더가 열리자 다음 시도에 재검에서 불합격으로 다섯 건이 한 번씩 이동하고, 재검 목록과 대기 줄이 사라지며 두 기록도 모두 일치하는지 봅니다.
- R780 음성 대조. 첫 시도 실패 후 재시도할 대기열 행을 지운 임시 변이로 `backend/tests/test_ended_copies_leave_first_2026_12_25.py`의 아래 세 시험을 각각 `[watch]`, `[export]`로 실행했습니다. `test_a_reject_folder_that_takes_nothing_holds_no_file_in_the_pass_folder`는 재검 대신 합격에 5건, `test_a_file_taken_before_its_turn_is_reported_and_the_others_leave`는 다른 4건도 합격에 남음, `test_a_file_that_waits_in_the_review_folder_is_not_counted_as_in_the_pass_folder`는 대기 줄 없음으로 각각 두 건씩 실패했습니다. 변이는 제품에 포함하지 않았습니다.

### 외부 폴더에서 확인한 순서

- AC3. `inspection.py:4393`의 `take_back`이 `live_copies.py:1426`에서 `_before_commit`을 부릅니다. `live_copies.py:3633,3660,3875,3890`에서 이동한 다음 `inspection.py:4403`의 `review_write`를 나가며 `decision_records.py:649`의 트랜잭션을 커밋합니다. 폴더가 거부하거나 한도를 넘기는 경우는 경고와 재시도 대상입니다. `test_crosscheck_admin_copy_folders_2026_12_23.py`에서는 AC3의 예상 실패 표시 한 줄만 지웠습니다.
- R776. 시작 실패 때 재검으로 이동했지만 한 건도 묶음 경로를 쓰면서 `_into`만 보는 시험이 기록을 놓쳤습니다. `8de46b299a`의 관찰 지점은 `live_copies._rename`입니다. 대상 디렉터리의 장치와 파일 번호를 실제 파일의 상위 폴더와 대조해 폴더 이름을 읽습니다. 수신처 기록, 이동 순서와 대기 한도는 그대로입니다.
- `backend/api/v2`에서 판정 폴더 사이의 이동은 `live_copies.py`의 일반 이동과 충돌 회피(`_deliver` → `_give`), 저장 전과 재시도 및 영수증에 의한 이동(`_renamed_out`), 대조 중 발견한 파일의 이동(`_taken_out`), 재확인 후 합격 진입과 원위치 복귀(`_Copy.enter`, `_Copy.back`)가 모두 `_rename`을 거칩니다. 감시의 첫 공개(`_appear`), 같은 폴더 안에서 교체 사본을 구분하거나 원래 이름으로 되돌리는 `_replaced`, `_went_out`, 보관 정리 중 복귀(`inspection_retention._put_back`)도 같습니다. 별도 `os.rename`은 판정별 복사 묶음의 공개, 비공개 임시 이름으로 회수하거나 보관하는 단계에 씁니다. 판정 폴더 간 이동은 없습니다.
- `dba3e018ed`에서 `live_copy_returns.leftFile`에 이동 당시 장치, 파일 번호, 크기, 수정 시각을 남깁니다. 교체 사본에 다른 이름을 붙인 뒤 기록 전에 멈추면 이 값과 이동 계획으로 위치를 확인합니다. `test_after_a_stop_between_its_new_name_and_the_record_the_copy_is_reported_as_replaced`는 재시작 직후와 다시 합격하고 두 번째 시작 뒤에 파일 번호로 찾은 위치와 교체 표시를 함께 대조합니다. 중단 없는 대조는 `test_another_file_under_the_name_of_the_copy_leaves_with_the_reject_and_is_told`입니다. 계획이 없거나 이름과 내용만 같고 다른 파일이면 `test_a_similar_name_without_proof_of_the_move_gives_no_location`에서 위치 없는 분실로 확인합니다. 이전 기록과 장치를 건너 복사한 파일은 새 이름만으로 위치를 단정하지 않습니다.
- `8a72c939b2`의 음성 대조 세 건은 모두 예상대로 실패했습니다. `backend/tests/test_one_project_stops_no_start_2026_12_23.py::test_no_pass_leaves_in_any_round_before_the_last_step_of_the_start`에서 재검으로 가는 이동을 막으면 대기 한도를 넘겼고, 같은 사본을 돌려놓고 한 번 더 옮기면 [재검, 재검, 합격]이 관찰됐습니다. `backend/tests/test_replaced_copy_2026_12_25.py::test_after_a_stop_between_its_new_name_and_the_record_the_copy_is_reported_as_replaced`에서 재시작 때 이동 계획을 읽지 않으면 위치가 없어 실패했습니다. 세 변이는 임시 시험 도구에서만 적용했습니다.

### 이동 중 다른 사람이 저장한 파일

첫 시도의 폴더를 여는 사이에 파일이 바뀌면 처음 본 파일에 대한 확인은 새 파일에 적용되지 않습니다. 아직 작성 중일 수도 있어 그 시도에서는 손대지 않습니다. 운영 현황은 대기 중, 사유 `replaced`, 위치 합격으로 표시합니다. 다음 시도에서 새로 확인한 파일은 이름에 해당하는 사진이 더는 합격이 아니므로 합격에서 꺼냅니다. 목적지에 같은 이름이 있으면 그 파일을 그대로 두고 별도 이름으로 옮깁니다. 재검이나 불합격 폴더에서 실제 이름과 위치를 교체 항목으로 알리고 해당 대기 줄을 지웁니다.

독립된 재시도 스레드는 회차가 끝나면 5초를 기다립니다. 정상적으로 한가하면 다음 회차까지 대기 0~5초이며, 앞선 회차의 작업과 스레드 배정, 폴더 응답 시간은 따로 듭니다. 저장 장치가 계속 거절하거나 장부를 열 수 없으면 **파일이 남는 시간의 절대 상한은 없습니다**. 이때도 경고와 재시도는 계속됩니다. 시작과 분 단위 대조도 같은 `_carry_out` → `_leave` → `_ways_out` → `_renamed_out`과 사후 대조를 거칩니다.

개발 서버에서 기존 시험의 분 단위 대조만 멈추면 첫 상태와 파일 확인 사이에 짧은 재시도가 들어올 수 있었습니다. 두 검사 사이에 직접 실행하면 4건 모두 파일이 이미 이동해 실패했고, 자연 실행 20건 중 2건은 상태를 읽을 때 이미 불합격으로 이동했습니다. `24460ee690`에서는 첫 시도만 확인하는 동안 짧은 재시도를 멈추고 원래 두 검증을 그대로 적용한 뒤 목적지에 같은 이름의 파일을 넣고 재시도를 실행합니다.

- `backend/tests/test_copy_moves_2026_12_24.py::test_the_line_of_a_file_that_was_saved_during_the_move`의 `[a person rejects-watch]`, `[a person rejects-sorted]`, `[a label changes-watch]`, `[a label changes-sorted]` 모두 통과했습니다. 재시도를 생략한 변이 4건은 합격에 파일이 남아 실패했고, 목적지 파일을 덮어쓰게 한 변이 4건도 기존 파일이 사라져 실패했습니다.
- `test_a_replacement_leaves_by_the_same_rule_in_a_full_comparison`은 시작과 분 단위 대조에서 감시와 판정별 복사 4건을 확인합니다. 원본의 내용, 새로 쓴 파일의 내용과 실제 경로, 먼저 있던 목적지 파일의 내용, 대기 건수 0을 대조했습니다. 바로 아래 사본 시험과 기존 이름 충돌 시험의 내용은 그대로입니다.

### 이번 차수의 실행 범위

개발 서버 `mvr`에서 제품 코드 `8a72c939b2`로 92개 파일, 이동 중 저장 시험만 추가한 `24460ee690`에서 해당 파일 1개를 실행했습니다. 장부와 통보 및 저장소 이전, 교차 확인 두 파일, 정적 검사 네 파일, `live_copies`를 언급하는 77개 파일을 포함합니다. 파일별 첫 전체 실행 합계는 93개 파일, 통과 3,773건, 실패 3건, 예상 실패 28건, 건너뜀 0건입니다. 아래 표에서 재실행과 의도적인 실패 대조는 제외했습니다.

- LL14. `2c464ce485`에서 `test_upgrade_recovers_the_receivers_outstanding_correction`의 6개 조건을 30회씩 실행했습니다. 개발 서버 부하 23.30→27.77에서 180건 모두 통과했습니다. 두 번째 교차 확인 파일은 38건, 첫 파일은 48건 모두 통과했습니다.
- AC3. `8a72c939b2`에서 `test_reader_at_withdrawal`만 선택해 연속 20건 통과했습니다. 파일 전체에서도 통과했습니다. 같은 파일에서 다른 예상 실패가 3건 있었습니다.
- 합류 기준은 `b766914bb6` 뒤에 `0abbc9f717`을 합친 `e679df15d4`입니다. `ff3195d2b2`는 포함하지 않습니다. `8a72c939b2`에서 `backend/tests/test_removal_notices.py::test_real_assistant_approval_and_delivery[missing]`가 다른 설정 변경으로 412를 한 번 받았습니다. `backend/tests/test_decision_summary.py::test_summary_includes_last_line_and_watch_beyond_ten_pages`도 같은 실행에서 `records_preparing`으로 503을 한 번 받았습니다. `24460ee690`에서 각각 기본 설정과 `-p no:mv_free_apps`로 파일 전체를 한 번씩 다시 실행해 두 번 모두 삭제 통보 25건, 판정 요약 26건이 통과했습니다. 두 문제는 각각 삭제 통보와 첫 화면 준비 작업에서 다룹니다.
- `backend/tests/test_release_lock_copies.py::test_files_that_were_taken_long_ago_are_one_number_and_no_message_each[with a list]`는 첫 실행에서 60회 발송 안에 대기열 처리가 끝나지 않았습니다. `8a72c939b2`에서 같은 파일을 플러그인 없이 다시 실행해 13건 통과했습니다. `24460ee690`에서 파일 전체를 세 번 더 실행한 결과는 기본 설정 12건 통과와 1건 실패, 기본 설정 13건 통과, 플러그인 없이 12건 통과와 1건 실패입니다. 첫 실패는 `backend/tests/test_release_lock_copies.py::test_files_that_were_taken_long_ago_are_one_number_and_no_message_each[without a list]`에서 업데이트 300건 외에 설정 변경 102건도 메일에 잡혔고, 마지막 실패는 앞서 적은 `[with a list]`에서 180건이 추가됐습니다. 합류 전 `41c4c96def`에서는 기본 설정과 플러그인 없이 각각 13건 모두 통과했고, 두 조건을 따로 8회씩 더 실행한 16건도 통과했습니다.

| 개발 서버 mvr · 파일명에서 .py 생략 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| `test_complete_counts_2026_12_29` | 15 | 0 | 0 | 0 |
| `test_copy_folder_mark_2026_12_24` | 20 | 0 | 0 | 0 |
| `test_copy_folders_follow_2026_12_23` | 168 | 0 | 0 | 0 |
| `test_copy_moves_2026_12_24` | 168 | 0 | 0 | 0 |
| `test_copy_notices_are_told_2026_12_25` | 22 | 0 | 0 | 0 |
| `test_copy_receipts_2026_12_22` | 8 | 0 | 0 | 0 |
| `test_copy_retention_2026_12_22` | 72 | 0 | 0 | 0 |
| `test_copy_waiting_receipt` | 26 | 0 | 0 | 0 |
| `test_crosscheck_admin_copy_folders_2026_12_23` | 21 | 0 | 3 | 0 |
| `test_crosscheck_allowed_folders_round2_2026_12_22` | 34 | 0 | 0 | 0 |
| `test_crosscheck_allowed_folders_round3_2026_12_22` | 10 | 0 | 0 | 0 |
| `test_crosscheck_deletion_2026_12_24` | 26 | 0 | 0 | 0 |
| `test_crosscheck_deletion_recheck_2026_12_24` | 24 | 0 | 0 | 0 |
| `test_crosscheck_deletion_recheck_2_2026_12_24` | 5 | 0 | 0 | 0 |
| `test_crosscheck_drift_merge_2026_12_29` | 18 | 0 | 3 | 0 |
| `test_crosscheck_drift_round2_2026_12_22` | 24 | 0 | 1 | 0 |
| `test_crosscheck_existing_verdictout_2026_12_22` | 3 | 0 | 0 | 0 |
| `test_crosscheck_held_2026_12_28` | 13 | 0 | 0 | 0 |
| `test_crosscheck_join_2026_12_23` | 29 | 0 | 2 | 0 |
| `test_crosscheck_join_recheck_2026_12_23` | 14 | 0 | 1 | 0 |
| `test_crosscheck_join_recheck_2_2026_12_23` | 30 | 0 | 2 | 0 |
| `test_crosscheck_join_recheck_3_2026_12_23` | 33 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_2026_12_30` | 48 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_second_2026_12_30` | 38 | 0 | 0 | 0 |
| `test_crosscheck_notices_2026_12_30` | 58 | 0 | 0 | 0 |
| `test_crosscheck_openmarks_2026_12_30` | 105 | 0 | 0 | 0 |
| `test_crosscheck_paths` | 42 | 0 | 0 | 0 |
| `test_crosscheck_rounds_sixth_2026_12_26` | 57 | 0 | 0 | 0 |
| `test_crosscheck_seams_2026_12_29` | 11 | 0 | 0 | 0 |
| `test_crosscheck_upgrade_merge_2026_12_28` | 27 | 0 | 0 | 0 |
| `test_crosscheck_verdict_round5_2026_12_22` | 27 | 0 | 0 | 0 |
| `test_crosscheck_verdict_round6_2026_12_22` | 62 | 0 | 1 | 0 |
| `test_decision_summary` | 25 | 1 | 0 | 0 |
| `test_deleted_reject_2026_12_23` | 60 | 0 | 0 | 0 |
| `test_drift_join_2026_12_23` | 25 | 0 | 0 | 0 |
| `test_ended_basis_compares_at_once_2026_12_25` | 8 | 0 | 0 | 0 |
| `test_ended_copies_leave_first_2026_12_25` | 52 | 0 | 0 | 0 |
| `test_evaluation_sheets` | 76 | 0 | 0 | 0 |
| `test_every_shared_reason_ends_in_a_round_2026_12_25` | 60 | 0 | 0 | 0 |
| `test_first_opinion_reader_2026_12_23` | 27 | 0 | 0 | 0 |
| `test_interrupted_copies_2026_12_23` | 7 | 0 | 0 | 0 |
| `test_join_admin_2026_12_26` | 44 | 0 | 0 | 0 |
| `test_join_copy_folders_2026_12_23` | 66 | 0 | 0 | 0 |
| `test_join_repaired_copies_2026_12_24` | 15 | 0 | 0 | 0 |
| `test_journey_notices_2026_12_30` | 65 | 0 | 0 | 0 |
| `test_last_question_before_a_copy_2026_12_25` | 18 | 0 | 0 | 0 |
| `test_life_sentences_2026_12_30` | 82 | 0 | 0 | 0 |
| `test_lock_order_2026_12_29` | 22 | 0 | 1 | 0 |
| `test_long_copy` | 2 | 0 | 0 | 0 |
| `test_long_status` | 1 | 0 | 0 | 0 |
| `test_manual_earlier_copies_2026_12_25` | 4 | 0 | 0 | 0 |
| `test_no_project_waits_for_another_2026_12_25` | 7 | 0 | 0 | 0 |
| `test_notice_fields_2026_12_23` | 32 | 0 | 0 | 0 |
| `test_notice_follow_2026_12_23` | 179 | 0 | 0 | 0 |
| `test_notices_third_2026_12_30` | 27 | 0 | 0 | 0 |
| `test_one_damaged_record_2026_12_29` | 22 | 0 | 0 | 0 |
| `test_one_project_stops_no_start_2026_12_23` | 20 | 0 | 0 | 0 |
| `test_one_verdict_at_every_exit` | 434 | 0 | 14 | 0 |
| `test_opened_server` | 4 | 0 | 0 | 0 |
| `test_pass_copy_place_2026_12_22` | 22 | 0 | 0 | 0 |
| `test_pass_copy_publications_2026_12_22` | 25 | 0 | 0 | 0 |
| `test_per_verdict_copy_files_2026_12_23` | 8 | 0 | 0 | 0 |
| `test_queue_in_parts_2026_12_25` | 17 | 0 | 0 | 0 |
| `test_quiet_ledger_2026_12_23` | 7 | 0 | 0 | 0 |
| `test_release_gate` | 59 | 0 | 0 | 0 |
| `test_release_lock_copies` | 12 | 1 | 0 | 0 |
| `test_released_folder_copies_2026_12_22` | 19 | 0 | 0 | 0 |
| `test_removal_notices` | 24 | 1 | 0 | 0 |
| `test_replaced_copy_2026_12_25` | 23 | 0 | 0 | 0 |
| `test_restore_followup` | 53 | 0 | 0 | 0 |
| `test_restore_seams_2026_12_29` | 17 | 0 | 0 | 0 |
| `test_return_copies_2026_12_24` | 51 | 0 | 0 | 0 |
| `test_return_copy_findings` | 7 | 0 | 0 | 0 |
| `test_return_unknown_copies_2026_12_25` | 35 | 0 | 0 | 0 |
| `test_return_unread_ledger_2026_12_29` | 34 | 0 | 0 | 0 |
| `test_return_waiting_pass_2026_12_24` | 88 | 0 | 0 | 0 |
| `test_review_claude_allowed_folders_2026_12_22` | 33 | 0 | 0 | 0 |
| `test_review_verdict_fixes_2026_12_18` | 40 | 0 | 0 | 0 |
| `test_review_verdict_third_2026_12_19` | 9 | 0 | 0 | 0 |
| `test_round6_cut_2026_12_23` | 9 | 0 | 0 | 0 |
| `test_seams_second_2026_12_29` | 43 | 0 | 0 | 0 |
| `test_service_text_encoding` | 5 | 0 | 0 | 0 |
| `test_site_time_guard` | 71 | 0 | 0 | 0 |
| `test_status_reads_the_ledger_first_2026_12_29` | 2 | 0 | 0 | 0 |
| `test_storage_waits_2026_12_24` | 10 | 0 | 0 | 0 |
| `test_unmatched_records_2026_12_23` | 124 | 0 | 0 | 0 |
| `test_unread_notices_2026_12_23` | 24 | 0 | 0 | 0 |
| `test_unreadable_files_2026_12_24` | 53 | 0 | 0 | 0 |
| `test_upgrade_changes_2026_12_23` | 101 | 0 | 0 | 0 |
| `test_upgrade_first_start_2026_12_23` | 17 | 0 | 0 | 0 |
| `test_upgrade_opinions_corpus` | 13 | 0 | 0 | 0 |
| `test_upgrade_return_losses_2026_12_24` | 72 | 0 | 0 | 0 |
| `test_verdict_round5_fixes_2026_12_22` | 4 | 0 | 0 | 0 |

### W13 · 시작하지 못한 프로젝트의 합격 사본

`174be3053d`에서 장부가 열리지 않아 검사 영수증으로만 대조하는 경우에도 `left_by_receipts`가 전체 대기 건수와 함께 다음 페이지의 시작 위치를 돌려줍니다. `GET /operations-status/pass-copies?offset=20`은 운영 현황과 같은 프로젝트 확인을 거쳐 같은 범위의 사본을 읽습니다. 프로젝트를 확인할 권한을 알 수 없으면 목록을 돌려주지 않습니다. 처리 확인 요청과 기존 응답 형식은 그대로입니다.

- `test_join_repaired_copies_2026_12_24.py::test_a_stopped_project_lists_all_waiting_receipts[21]`은 손상된 장부와 이동하지 못한 영수증을 두고 운영 현황에 1~20번과 `next=20`, 이어서 21번 하나와 `next=null`이 오는지 봅니다. 양쪽 모두 21건 대기입니다. `[20]`에서는 첫 응답부터 다음 페이지가 없습니다. `test_who_is_not_known_to_work_in_the_project_reads_no_name`에서는 다음 페이지도 익명 상태에서 볼 수 없음을 확인했습니다.
- 이 추가 변경 뒤 개발 서버 `mvr`로 12개 파일을 다시 실행했습니다. 통과 463건, 실패·예상 실패·건너뜀 각 0건입니다. 위 표에서 `test_join_repaired_copies_2026_12_24`만 15건에서 17건으로 늘었습니다. 나머지는 `test_no_project_waits_for_another_2026_12_25` 7건, `test_pass_copy_publications_2026_12_22` 25건, `test_long_status` 1건, `test_one_project_stops_no_start_2026_12_23` 20건, 두 장부 교차 확인 파일 48건과 38건, `test_copy_moves_2026_12_24` 168건, `test_opened_server` 4건, `test_release_gate` 59건, `test_service_text_encoding` 5건, `test_site_time_guard` 71건입니다.

### 합류 전과 후에 대조한 업데이트 메일

`test_release_lock_copies`의 대량 사본 시험은 실행 중인 서비스에서 `notices.forget`으로 통보 표를 없애 이전 버전을 만듭니다. 이때 다른 스레드의 `notice_follow.follow`가 마지막 `first_start`를 이미 통과했다면 새로 생긴 표의 미완료 업데이트를 모른 채 `_place`와 `_queue`에서 설정 변경도 비교할 수 있습니다. 다음 회차는 같은 사진을 업데이트에 다시 넣습니다.

개발 서버의 임시 대조 시험에서 `opened_release`를 사용하고 마지막 `first_start`가 끝나자마자 통보 표를 교체했습니다. 합류 전 `41c4c96def`와 `174be3053d`에서 각각 사진 1장과 300장으로 대조했습니다.

- `backend/tests/test_ll_overlap_probe.py::test_overlap[True]`는 네 번 모두 메일이 두 건이라 실패했습니다. 사진 한 장이면 두 버전 모두 설정 변경 1건과 업데이트 1건이었습니다. 300장이면 두 버전 모두 60회 안에 발송 처리가 끝나지 않았고, 업데이트 300건 외에 설정 변경이 합류 전 200건, 이번 버전 103건으로 잡혔습니다. 수신처에 전달된 집계 통보는 네 번 모두 업데이트 한 건이었습니다.
- 회차 사이에 표를 바꾼 `test_overlap[False]`는 네 번 모두 통과했습니다. 임시 대조는 위 표의 합계에서 제외했습니다. 일반 시험에서 실패한 세 번의 정확한 스레드 순서는 기록하지 않아 같은 원인으로 단정할 수 없습니다. 서비스 중단 없이 표를 바꾸는 동안의 중복은 합류 전에도 재현됐습니다. 실제로 서비스를 중단하고 업데이트할 때의 중복은 입증되지 않았습니다. 기존 시험은 변경하지 않았습니다. 준비 단계의 통보 표 교체 동안 발송 잠금을 잡아 이전 회차가 끝난 뒤에만 교체하도록 제안합니다.

이번 차수에서는 백엔드 전체, 웹, 브라우저, 실제 라인과 외부 수신 장치는 실행하지 않았습니다. W13 뒤에는 관련 12개 파일을 다시 실행했습니다. 개발 서버에서 시작한 시험은 모두 종료됐고 작업 폴더의 프로세스 목록에는 확인용 셸만 남았습니다. `mvr --drop`으로 작업 폴더와 임시 폴더를 정리했습니다.

## R799

### 업데이트와 복귀

개발 서버에서 `test_upgrade_receipt_history.py`의 A(불합격과 그 취소), B(수신처 없는 재검 8건), C(장부를 연 뒤 시작 실패와 자동 복귀)를 대조했습니다. `a0a14abe4e`는 3건 통과, `d3600af3a7`는 3건 실패였습니다. `ab96d8108f`만 되돌리면 A와 B만 통과했고 `127f7d69e3`의 첫 쓰기 예약과 이동 복구 또는 `607c3bec81`만 각각 되돌려도 세 건 모두 실패했습니다. `waiting_records.schema`에서 변경 번호를 만들지 않으면 C만 통과했습니다. `a2fabe8867`이 추가한 파생 표 `trend_waiting_changes`를 복귀 도구가 몰랐습니다. `c60d7b84dc`에서 장부 목록에 넣었습니다. 사람이 남긴 기록은 계속 복귀를 막습니다.

### 첫 통보를 확인하는 근거

`notice_follow._create`는 업데이트 집계 대상을 먼저 정합니다. 수신 이력이 없던 장부에서 `legacy_notices.seed`는 아래 근거로 과거 합격을 배제할 수 있을 때만 미확인 목록에서 뺍니다. `decision_records.correction_warnings`는 현재 합격이 아닌 건을 사진·검사·운영 현황에 표시합니다. 이전에 측정한 재검 100만 건 전부에 경고가 생기던 결과는 수정 전 수치입니다. 대용량 시간은 다시 재지 않았습니다.

| 확인 대상 | 12월 4일판과 17일판의 근거 및 처리 |
|---|---|
| LL21 수신처 | 두 판의 주소·등록자(`hook_actor`)·발송 시도·대기열과 17일판의 주소 변경 번호를 봅니다. 복원한 장부에서 이 근거를 쓸 때의 두 가지 한계는 아래 LL28에 적었습니다. |
| 사람과 라인의 판정 | 두 판 모두 모든 `overrideHistory`의 `previous`와 `decision`, 현재·승계된 판정을 봅니다. 라인은 첫 수정 전에 판정을 따로 둡니다(`line_inference.py` 296/527행). 수정 전에는 저장한 라인 응답이 첫 통보입니다. 1차 불합격과 2차 취소까지 불합격·재검뿐인 사진에는 경고가 없습니다. |
| LL19·20 모델 판정 | 4일판은 `initialVerdict`가 없어 `modelVerdict`를 봅니다. 17일판도 취소가 첫 판정을 바꿀 수 있어 둘 다 봅니다. 17일판 `decision_records.py` 139~171행은 통보 없이 예측을 철회합니다. 검사 파일의 `withdrawn_records` 원문과 이후 사람의 판정을 모두 확인합니다. 원문을 기다리지 않고 읽지 못한 경우, 두 판정이 모두 없는 경우, 모르는 형식은 미확인입니다. 손상 본문은 `damaged_decisions`로도 셉니다. |
| LL22 승계된 불합격 | 두 판 `inspection.py` 357~377/711~740행이 먼저 이전 불합격을 적용합니다. `decision_records.py` 98/251행이 그 말을 모델보다 먼저 택합니다. 출처가 남고 이력이 비어 있으며 지금도 승계된 불합격이면 첫 통보부터 불합격입니다. |
| LL23 확인과 재전송 | 두 판 `decision_records.py` 75/124행은 수신처가 있으면 저장할 때 통보를 넣습니다. 332~335/827~836행의 주소 변경은 대기열과 시도를 지웁니다. 374~381/952~974행에서 판정은 2xx 때만 빠집니다. 17일판의 횟수·기한 만료는 경보에만 적용됩니다. 시도 또는 발송 예약이 남은 합격도 확인합니다. |

두 번째 수정에서는 번호 1부터 끊김 없는 발송 확인을 근거로 삼았습니다. 복원한 장부에는 이 조건을 적용할 수 없어 세 번째 수정에서 없앴습니다(LL24). 주소가 없으면 다시 등록해야 보낼 수 있습니다.

LL12는 업데이트 대조 중 사람의 새 판정까지 집계해 발송 전에 확인된 것으로 표시했습니다. `a907586cb1`에서도 두 경우 모두 재현됐습니다. 라벨을 바꾸면 수신처에는 합격만 남고, 불합격은 전달돼도 집계와 중복됐습니다. `5c99a4038a`에서 사진·영역·라인의 실제 판정과 같은 트랜잭션으로 미완료 대조에서 해당 건만 뺍니다. `test_a_withdrawal_while_the_upgrade_count_waits_has_its_own_receipt`는 대조 목록을 연 뒤 멈춰 503 거절과 204 확인의 실제 수신 내용, 세 화면의 경고, 집계 제외를 확인합니다.

### 확인 범위

- 네 번째 교차 확인은 `4e02d5ba43`에서 예상 실패 처리를 끄면 통과 26건, 실패 10건이었습니다. LL19~23의 예상 실패 표시만 뺐습니다. `test_published_receipts`는 두 공개 커밋의 실제 저장·통보 함수를 읽고 최초 통보부터 대조합니다. 모델과 주변 색인은 대역이며 공개 커밋이 없는 스냅숏에서는 건너뜁니다.
- `test_notice_follow_2026_12_23.forget`에서 현장 평가용 불합격 97건에 공개판이 남기는 출처와 판정을 채웠습니다. 원래는 둘 다 없어 97건을 다시 전송했습니다. 전체 통과 172건·실패 7건, 플러그인을 빼도 같은 7건 실패였습니다. 단언은 그대로입니다. 새 `test_an_unknown_first_verdict_is_not_proof_of_a_reject`도 미확인 경고를 확인합니다.
- 고객 운영 재현 `mvg workflow customer-life.yml`은 52908786123, 52920286349, 52953807054, 최종 **52968619112**(`331089d420`, 제품 `9ee3d4da4f`) 모두 5/5 성공했습니다. 네 실행 모두 A 22.04, A 24.04, B 22.04, C 22.04, C 24.04 순서로 전체 로그의 `FAILED`는 **0 / 0 / 0 / 0 / 0**줄입니다. 임시 실행 조건은 되돌렸습니다.
- 개발 서버 `mvr` 최종 `c4527def71`에서 부하 31.72→35.19, 네 프로세스 동시 실행으로 **통과 542, 실패 0, 예상 실패 4, 건너뜀 0**입니다. 교차 확인 네 파일과 통보·업데이트 이력·공개판·업데이트 목록·사본 영수증 5개 파일 외에 LL12 세 경우를 각각 20회 더 실행해 모두 통과했습니다. 아래 표는 반복 60건을 빼고 이전 전체 실행도 파일별로 한 번만 더했습니다. 나머지 파일은 `5d78de3798`, `76a286e48b`, `30beada152`에서 실행했습니다.

| 개발 서버 mvr 파일 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| `test_copy_waiting_receipt` | 26 | 0 | 0 | 0 |
| `test_crosscheck_join_recheck_3_2026_12_23` | 33 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_2026_12_30` | 48 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_fourth_2026_12_31` | 36 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_second_2026_12_30` | 38 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_third_2026_12_31` | 42 | 0 | 4 | 0 |
| `test_notice_follow_2026_12_23` | 179 | 0 | 0 | 0 |
| `test_opened_server` | 4 | 0 | 0 | 0 |
| `test_pass_releases_2026_12_25` | 79 | 0 | 0 | 0 |
| `test_published_receipts` | 2 | 0 | 0 | 0 |
| `test_release_gate` | 59 | 0 | 0 | 0 |
| `test_release_lock_exits` | 110 | 1 | 1 | 0 |
| `test_service_text_encoding` | 5 | 0 | 0 | 0 |
| `test_site_time_guard` | 71 | 0 | 0 | 0 |
| `test_upgrade_changes_2026_12_23` | 101 | 0 | 0 | 0 |
| `test_upgrade_receipt_history` | 10 | 0 | 0 | 0 |
| `test_upgrade_return_2026_12_22` | 34 | 0 | 0 | 0 |
| 합계 | 877 | 1 | 5 | 0 |

`backend/tests/test_release_lock_exits.py::test_the_lock_is_the_last_condition_and_is_about_the_models_own_pass_only`는 플러그인을 빼도 실패했습니다. `5f9e3ed23a`가 `release` 다음에 `completion_signal`을 넣어 뒤에서 두 번째라는 가정이 맞지 않습니다. 잠금과 시험은 건드리지 않았습니다. 세 번째 교차 확인의 예상 실패 4건은 LL16~18로 다음 차수입니다.

<details>
<summary>이전 실패와 대조 내역</summary>

- LL12의 `backend/tests/test_crosscheck_longlocks_third_2026_12_31.py::test_a_pass_from_before_the_history_is_withdrawn_later`는 앞선 반복에서 20/20, 20/20, 19/20이었습니다. 마지막 한 번은 합격 영수증과 세 경고가 그대로 남았습니다. 거짓 수신 확인과 달리 왜 20회 안에 발송되지 않았는지는 확인하지 못했습니다. 플러그인을 뺀 재실행 1회와 최종 20회는 통과했습니다. 직접 만든 두 경우는 실행 중 표를 삭제하던 준비에서 40회 중 1회, 이어 8회 대조가 끝나지 않았습니다. 실제 대조 목록을 연 직후에 멈추도록 바꾼 뒤 두 묶음 모두 각 20/20입니다.
- 1차 수정의 개발 서버 141개 파일(`0447782535`, `5ad02ae158`)은 통과 5,320, 실패 6, 예상 실패 48, 건너뜀 0이었습니다. 아래 처음 세 건은 재실행에서 통과했습니다. 뒤 세 건은 플러그인을 빼거나 전면에서 다시 실행해도 실패했습니다. `baaf91fb25` 이후 백업이 직접 `systemctl`로 중지해 시험의 `teamctl` 기록에는 작업과 시작만 남았습니다. 백업 절차는 바꾸지 않았습니다.

- `backend/tests/test_copy_folders_follow_2026_12_23.py::test_a_copy_made_for_a_download_is_found_by_its_receipt[an older one is put back-taken back]`
- `backend/tests/test_unreadable_files_2026_12_24.py::test_a_locked_inspection_file_is_no_damaged_project`
- `backend/tests/test_lock_order_2026_12_29.py::test_a_commit_changes_no_answer`
- `backend/tests/test_rollback_set_aside_2026_12_22.py::test_a_backup_that_is_cut_starts_the_service_again[INT]`
- `backend/tests/test_rollback_set_aside_2026_12_22.py::test_a_backup_that_is_cut_starts_the_service_again[HUP]`
- `backend/tests/test_rollback_set_aside_2026_12_22.py::test_a_backup_that_is_cut_starts_the_service_again[TERM]`

수정 전 대조에서 실패한 경우

- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_receiver_that_the_first_release_removed`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_what_never_was_a_pass_gets_no_warning[a repeated reject of a photo the model would pass]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_model_pass_of_the_first_release[rejected]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_model_pass_of_the_first_release[and undone]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_correction_that_was_confirmed_before_the_update`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_person_hears_of_a_pass_that_the_receiver_still_holds[rejected in the first release]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_pass_that_the_published_version_withdrew_by_itself[model of old inputs]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_person_hears_of_a_pass_that_the_receiver_still_holds[withdrawn by the published version]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_pass_that_the_published_version_withdrew_by_itself[model of old inputs, rejected]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_pass_that_the_published_version_withdrew_by_itself[unreadable photo]`
- `backend/tests/test_upgrade_receipt_history.py::test_a_withdrawal_while_the_upgrade_count_waits_has_its_own_receipt[a label changes]`
- `backend/tests/test_upgrade_receipt_history.py::test_a_withdrawal_while_the_upgrade_count_waits_has_its_own_receipt[a person rejects]`
- `backend/tests/test_upgrade_receipt_history.py::test_offline_update_does_not_invent_a_receiver_for_eight_reviews`
- `backend/tests/test_upgrade_receipt_history.py::test_a_start_that_cannot_listen_can_return_after_opening_the_ledger`
- `backend/tests/test_upgrade_receipt_history.py::test_upgrade_does_not_warn_for_a_reject_or_its_withdrawal`
- `backend/tests/test_published_receipts.py::test_each_published_first_notice[December 17]`
- `backend/tests/test_published_receipts.py::test_each_published_first_notice[December 4]`

현장 평가용 준비 자료를 보완하기 전에 실패한 경우

- `backend/tests/test_notice_follow_2026_12_23.py::test_after_the_number_each_record_is_told_again`
- `backend/tests/test_notice_follow_2026_12_23.py::test_what_an_upgrade_changes_is_told_with_one_number[as it was left-False]`
- `backend/tests/test_notice_follow_2026_12_23.py::test_what_an_upgrade_changes_is_told_with_one_number[as it was left-True]`
- `backend/tests/test_notice_follow_2026_12_23.py::test_what_an_upgrade_changes_is_told_with_one_number[with every record compared again-False]`
- `backend/tests/test_notice_follow_2026_12_23.py::test_a_number_counts_each_record_that_it_covers_once`
- `backend/tests/test_notice_follow_2026_12_23.py::test_three_model_passes_wait_for_orientation_at_upgrade`
- `backend/tests/test_notice_follow_2026_12_23.py::test_what_an_upgrade_changes_is_told_with_one_number[with every record compared again-True]`

초기 준비에서 `backend/tests/test_upgrade_receipt_history.py::test_an_old_receiver_may_still_hold_only_the_passes`는 실제 시작과 같은 손상 분리 절차를 넣은 뒤, `backend/tests/test_upgrade_receipt_history.py::test_an_overruled_automatic_pass_waits_for_the_receivers_confirmation`은 다른 경보와 구분해 해당 판정의 전송을 기다린 뒤 통과했습니다. `backend/tests/test_copy_waiting_receipt.py::test_correction_on_each_page_at_change_and_upgrade[no history-True]`는 한 번 실패하고 기본 설정과 플러그인을 뺀 재실행에서 각각 통과했습니다.

</details>

백엔드 전체와 별도 웹·브라우저 시험, 실제 고객 장비는 실행하지 않았습니다. 서버에서 시작한 시험은 모두 끝났고 작업 폴더에서 확인용 셸 외에 남은 프로세스는 없었습니다. `mvr --drop`으로 정리했습니다.

### R799 세 번째 수정 · LL24~28과 R827

- **LL24** · 12월 4일판은 복원했는지 표시하지 않습니다. 발송 시도가 순서대로 모두 성공해도 백업 시점의 기록일 수 있어 `_confirmed`를 없앴습니다. 이전 장부에서 합격을 배제할 수 없는 건은 현재 판정을 다시 통보합니다. 네 번째 교차 확인의 LL23 사례(수정 전 209~216행)는 처음부터 경고가 없다는 조건을 바꿨습니다. 처음에는 경고가 있습니다. 불합격을 통보해 503을 받으면 경고가 남고 다시 보내 204를 받으면 사라집니다. 같은 파일의 다른 변경은 LL24 두 건, LL25 두 건, LL26 세 건의 예상 실패 표시 제거뿐입니다.
- **LL25** · 12월 4일판 `run_record` 94~129행은 분류 표시와 예측 이름을 저장하지 않았고, 분류 결과도 재검으로 통보했습니다. `test_the_first_sorting_writer_left_an_ordinary_review`는 당시 함수로 기록을 만들고 검사 파일에서 분류 방식을 확인합니다. 현재 목록과 같은 값(사람이 이름을 붙였으면 ‘분류 · A’, 이름이 없으면 ‘재검’)을 보내며 확인을 받아야 경고가 끝납니다. 예측 이름이 남은 형식도 `test_old_sorting_offers_what_the_list_shows`로 확인했습니다.
- **LL26** · 시작 대조 자체의 재작성은 집계에 남깁니다. 그 뒤 새로 내린 판정과 동의·취소는 통보를 넣는 트랜잭션에서 `decided`로 미완료 집계에서 뺍니다. 같은 사진에 내린 다른 판정은 사진 식별값으로, 두 사람 확인 설정은 그 설정을 적용하는 묶음에서 처리합니다. 별도 파일에 쓰는 설정은 대조를 시작한 시점의 설정과 집계 직전의 설정을 같은 장부 쓰기 안에서 대조합니다. 원 판정 대조가 끝난 뒤 처리하는 승계 합격의 재검 전환도 업데이트 작업이므로 `carried.upgrading_notice`가 그 한 건을 구분합니다. 기존 `notice_changes`에 내부 열 `opening`만 추가했고 통보·응답 필드, 표, 파일은 늘지 않았습니다.
- `test_the_comparison_only_counts_the_upgrade`에서 두 번째 동의는 합격을 통보했고, 양품 이름표 또는 합격 기준의 수정 번호를 올리면 모델 합격을 재검으로 바꿔 개별 통보했습니다. 이름표를 유지한 채 사진 한 장을 제외하거나 사람이 합격시킨 검사를 삭제한 경우에는 기존 합격이 유지됐습니다. 다섯 경우 모두 업데이트 집계는 0건입니다. 다른 제외·삭제 조건까지 일반화하지 않았습니다.
- **LL27** · 전체 회귀의 백엔드 단계(`ci.yml`)에서 기존 공개판과 12월 두 판을 깊이 1로 가져옵니다. 두 판의 시험은 건너뜀 목록에 없습니다. 목록 시험은 개발 서버에서도 해당 단계와 같은 이력(현재 커밋과 공개판 세 개)으로 하위 시험을 실행합니다. 실제로 가져오기에 실패했고 해당 커밋이 없을 때만 그 사유로 건너뛸 수 있습니다. `c896b65202`에서 공개 저장소로부터 세 커밋을 받아 전체 이력과 깊이 1에서 각각 목록 파일 174건, 공개판 4건, LL24 두 건이 모두 통과했습니다. 별도 시험에서 로컬 저장소에 연결할 수 없게 하자 목록 시험 1건 통과, 공개판 4건은 가져오기 실패로 건너뛰었습니다. 공개 회귀 결과를 합칠 때는 실행되지 않은 시험을 계속 알립니다.
- **LL28** · 12월 4일판에서 주소를 지우거나 바꾼 뒤 전송 시도 없이 12월 17일판 이상에서 백업하면 주소와 등록자가 빠집니다. 이 백업을 복원하고 주소를 다시 등록하기 전에 업데이트하면 과거 수신처의 존재를 알 수 없습니다. 또 모든 이력 판단은 복원하지 않은 장부를 전제로 합니다. 복원한 장부에는 백업 뒤 발송한 합격이 없을 수 있습니다. 두 한계와 새 주소로의 정정, 발송 속도를 설치 안내와 사용 한계에 적었습니다. 속도는 네 번째 교차 확인 1b 4절의 개발 서버 측정값입니다. 부하가 따로 적혀 있지 않으며 다시 재지 않았습니다.
- `test_a_finished_comparison_cannot_take_back_a_record`는 끝난 대조에 판정이 다시 들어가지 않는지 확인합니다. R821은 시험에서만 20회 연속 시도 대신 60초 한도로 확인을 기다립니다.
- **R827** · 개발 서버에서 장부 교체 사례는 `2e90769fb5`에서 10/10 통과, `d7775fd2af`에서 10/10 실패, 준비를 고친 `70231ec527`에서 10/10 통과했습니다(시작 부하 25.90, 28.27, 30.80). 실패할 때마다 60회에 집계 한 건과 현장 평가용 임시 기록 97건 중 59건을 통보했습니다. 그다음 38건도 수신이 확인돼 대기열이 비었습니다. 전송 속도 때문에 생긴 실패가 아닙니다. 공개판의 불합격 기록에 있던 출처와 판정을 준비할 때 채웠고 대기 횟수와 단언은 유지했습니다. `test_a_replaced_ledger_still_offers_an_uncertain_correction`은 실제로 과거 합격이 하나 있으면 정정을 한 번 보내고 확인 후 경고가 사라지는지도 확인합니다.

**개발 서버 실행 결과** · `mvr`에서 파일별 마지막 전체 실행을 한 번씩 셌습니다. 제품 코드 `09042bdc72`에서 12개 파일은 703건 통과, 1건 실패, 예상 실패 4건입니다. 통보 추적 파일은 단독 실행했습니다(부하 21.70→24.45, 나머지 11개 파일 19.13→38.25). 실행 목록 관련 4개 파일은 `c896b65202`, 공통 검사 4개는 `d7775fd2af`에서 실행했습니다. 총 20개 파일에서 **1,064건 통과, 1건 실패, 예상 실패 5건, 건너뜀 0건**입니다. 깊이 1 대조, 가져오기 실패 재현과 반복 시험은 합계에서 뺐습니다.

남은 실패는 `backend/tests/test_release_lock_exits.py::test_the_lock_is_the_last_condition_and_is_about_the_models_own_pass_only`입니다. 합류한 코드에서 마지막 조건이 `release` 대신 `completion_signal`이었습니다. 플러그인을 빼도 같았고 다른 작업에서 수정 중이므로 여기서는 바꾸지 않았습니다.

<details>
<summary>파일별 결과와 수정 전 실패</summary>

| backend/tests 파일 | 통과 | 실패 | 예상 실패 | 건너뜀 |
|---|---:|---:|---:|---:|
| `test_copy_waiting_receipt` | 48 | 0 | 0 | 0 |
| `test_crosscheck_late_eighth_2026_12_31` | 9 | 0 | 0 | 0 |
| `test_crosscheck_late_ninth_2026_12_31` | 30 | 0 | 1 | 0 |
| `test_crosscheck_late_seventh_2026_12_30` | 9 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_2026_12_30` | 48 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_fourth_2026_12_31` | 64 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_second_2026_12_30` | 38 | 0 | 0 | 0 |
| `test_crosscheck_longlocks_third_2026_12_31` | 43 | 0 | 3 | 0 |
| `test_joined_outcomes_2026_12_30` | 174 | 0 | 0 | 0 |
| `test_notice_follow_2026_12_23` | 179 | 0 | 0 | 0 |
| `test_opened_server` | 4 | 0 | 0 | 0 |
| `test_published_receipts` | 4 | 0 | 0 | 0 |
| `test_release_gate` | 59 | 0 | 0 | 0 |
| `test_release_lock_copies` | 15 | 0 | 0 | 0 |
| `test_release_lock_exits` | 110 | 1 | 1 | 0 |
| `test_service_text_encoding` | 5 | 0 | 0 | 0 |
| `test_site_time_guard` | 71 | 0 | 0 | 0 |
| `test_upgrade_changes_2026_12_23` | 101 | 0 | 0 | 0 |
| `test_upgrade_receipt_history` | 18 | 0 | 0 | 0 |
| `test_upgrade_return_2026_12_22` | 35 | 0 | 0 | 0 |

`ae129942ce`에서 예상 실패 표시를 무시하고 네 번째 교차 확인을 실행했습니다(부하 29.98). 57건이 통과하고 아래 7건이 실패했습니다. 수정 후 64건이 모두 통과했습니다.

- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_pass_that_was_told_after_the_backup_that_was_restored[entered after the backup]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_pass_that_a_person_ends_while_the_upgrade_compares[the second check is switched on]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_every_entry_is_offered[sorting-a person named the class]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_every_entry_is_offered[sorting-nobody decided]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_pass_that_a_person_ends_while_the_upgrade_compares[the agreement is taken back]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_pass_that_a_person_ends_while_the_upgrade_compares[the picture is rejected elsewhere]`
- `backend/tests/test_crosscheck_longlocks_fourth_2026_12_31.py::test_a_pass_that_was_told_after_the_backup_that_was_restored[in the backup]`

`70231ec527`에서 통보 추적 176건 통과, 3건 실패였습니다. 플러그인을 뺀 대조 6건에서도 아래 세 건이 실패했습니다. 시작 시 승계 합격을 재검으로 바꾸는 마지막 저장까지 업데이트로 구분한 뒤 179건 모두 통과했습니다.

- `backend/tests/test_notice_follow_2026_12_23.py::test_after_the_number_each_record_is_told_again`
- `backend/tests/test_notice_follow_2026_12_23.py::test_what_an_upgrade_changes_is_told_with_one_number[with every record compared again-True]`
- `backend/tests/test_notice_follow_2026_12_23.py::test_what_an_upgrade_changes_is_told_with_one_number[with every record compared again-False]`

- LL27 · `backend/tests/test_joined_outcomes_2026_12_30.py::test_every_test_on_the_list_is_there_and_is_skipped`는 전체 이력에서 공개되지 않은 두 커밋까지 읽어 R808의 두 경우가 실행되면서 실패했습니다. 목록을 바꾸지 않고 하위 시험에서만 공개 회귀와 동일한 이력을 사용했습니다. 전체와 얕은 이력에서 각각 180건이 통과했습니다. 공개판을 가져오지 못한 경우에만 허용하는 사유는 `Could not fetch the published notice writers from the public repository`입니다.
- R827 · `backend/tests/test_release_lock_copies.py::test_what_a_running_server_knew_of_a_ledger_is_not_said_of_another_one_in_its_place`의 이전 버전 대조는 처음에 배포용 묶음에 빠진 시험용 파일 때문에 10건 모두 준비에 실패했습니다. 해당 버전의 파일을 복구해 다시 실행한 결과로 위의 통과 수를 냈습니다.

</details>

백엔드 전체와 웹·브라우저 시험, 실제 장비, 호스팅 환경의 고객 운용 시나리오는 이 작업에서 실행하지 않았습니다. 고객 운용 시나리오는 합류 후 확인합니다. 서버에서 시작한 시험은 모두 끝났고 작업 폴더에는 확인용 셸만 남았습니다. `mvr --drop`으로 정리했습니다.
