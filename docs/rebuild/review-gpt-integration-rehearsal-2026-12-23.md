# 통합 예행 병합 해소 검토 · 2026-12-23

**아래 사항을 수정한 뒤 병합 해소 기록을 재사용하십시오.** `bd4e411eb`, `4c40667b2`, `a84d8b238`, `8fd7874a4`, `6442e12c3`, `f8cea76d1`, `aa4c4b29e`의 결과를 그대로 출하하면 안 됩니다. 특히 운영 모델 파일이 바뀐 뒤의 재전송과 사본, 보류 뒤의 통보를 먼저 막아야 합니다. 원인이 충돌 표시 밖에 있는 경우도 있어 충돌을 다시 풀기만 해서는 해결되지 않습니다.

검토 기준은 `b7b1ccc33..30de03781`의 첫 부모 이력입니다. 27개 병합에서 지정한 14개 파일의 충돌 146곳을 대조했습니다. 줄 번호는 `30de03781` 기준이며 파일명만 있는 제품 코드 경로는 `backend/api/v2/` 아래입니다. ‘중대’는 잘못된 합격, 가려야 할 정보 공개, 두 경로의 불일치를 뜻합니다. ‘경미’에는 안전하게 멈추지만 작업을 계속할 수 없는 경우도 포함합니다.

## 바로잡을 사항

### 1. 중대 · 변경이 확인된 운영 모델의 합격을 라인에 다시 보냅니다

`bd4e411eb` rc-perf-1 × fx-linehard-1 · `line_inference.py:288–289, 495–512, 553–581, 954, 1010–1017`, `model_binding.py:72–97`, `decision_records.py:1525–1543`

- 기존 라인 코드는 첫 응답과 재전송 직전에 저장된 합격을 다시 확인합니다. rc-perf-1은 지정 당시와 판정 당시, 현재 파일이 같은지 입증할 수 없거나 변경이 기록되면 자동 합격을 중단하도록 했습니다.
- 병합 결과는 모델 지문과 지정 차수를 저장하지만 `automatic_pass_stop`이 `model_binding.pass_stop`을 호출하지 않습니다. 운영 현황에는 파일 변경이 표시돼도 같은 키에 합격을 다시 답합니다.
- 자동 합격 한 건을 받은 뒤 운영 모델의 `changedAt`을 기록하고 같은 키로 다시 보냅니다. 파일 검사 함수는 `model_files_changed`를 주지만 응답은 합격입니다. 시험은 `test_latched_model_change_stops_resend`입니다.
- 모델 자체의 합격에만 이 검사를 적용하고 지문이 없을 때도 재검하십시오. 통보용 프로젝트를 구성할 때도 지문을 읽을 모델 경로가 필요합니다. 2절의 후속 `d4f5e8945`가 통보 함수를 다시 썼습니다.

### 2. 중대 · 모델 변경 뒤에도 사본의 목적지가 합격 폴더입니다

`bd4e411eb` rc-perf-1 × fx-verdictout-1 · `inspection.py:508–527, 599–616, 3135–3178, 3221–3238`, `copy_verdict.py:67–82`, `model_binding.py:72–97`

- 기존 사본 코드는 게시 시점에도 유효한 합격만 합격 폴더에 둡니다. rc-perf-1은 앞서 내린 자동 합격을 내보낼 때도 파일 변경을 확인하도록 했습니다.
- 실시간 사본과 요청 사본이 함께 쓰는 조건은 두 사람 확인, 검사 영역, 변화 감지까지입니다. 복사 직전 재조회도 같은 세 조건만 묻습니다.
- 변화 감지를 알림 전용으로 두고 가린 영역이 없는 자동 합격 한 장에 파일 변경 기록을 둡니다. `pass_stop`은 중단을 요구하지만 복사 함수는 합격을 고릅니다. 시험은 `test_latched_model_change_stops_sorted_copy`입니다. 목적지 선택을 검사했으며 파일을 실제 외부 폴더에 쓰지 않았습니다.
- 판정 당시의 지문과 지정 차수를 사진별로 조회하고 게시 직전까지 대조하십시오. 후속 `d4f5e8945`가 복사 조건과 호출부를 다시 썼습니다.

### 3. 중대 · 변화 감지 보류 후에도 실시간 검사 통보가 합격입니다

`4c40667b2` rc-drift-1 × fx-verdictout-1 · `decision_records.py:435, 825–849, 1521–1525, 1562–1589, 1612–1629`, `drift_watch.py:316–327`

- 기존 통보 코드는 보낼 시점의 유효 판정을 다시 읽습니다. rc-drift-1은 접수 때부터 한 번이라도 보류된 입력의 자동 합격을 내보내지 않습니다.
- `intake`를 저장해도 `_answered`는 라인 기록만 검사하고 다른 기록은 `show_verdict`에 맡깁니다. 이 함수에는 변화 감지 조건이 없습니다. 같은 사진의 사본은 재검입니다.
- 실시간 자동 합격 한 건을 저장한 뒤 `drift_watch.place`로 보류합니다. `closed_since_intake`는 `drift_hold`, `_published`의 발송 본문은 합격입니다. 시험은 `test_watch_notice_after_hold`입니다.
- 폴더와 실시간 검사의 자동 합격 및 이어받은 합격도 발송 직전에 보류를 확인하십시오. 후속 `d4f5e8945`가 `_answered`와 `_published`를 다시 썼습니다.

### 4. 중대 · 검사 영역 일부를 가린 뒤에도 폴더 검사 통보가 합격입니다

`a84d8b238` ft-regionalign-1 × fx-verdictout-1 · `decision_records.py:1521–1525, 1568–1589`, `inspection_region.py:267–305`, `line_inference.py:522–525`

- 기존 통보는 과거 본문을 현재 상태로 갱신합니다. ft-regionalign-1은 판정 이후 검사 영역이 바뀌거나 가린 곳이 있으면 새 사본·재전송·통보를 재검으로 보냅니다.
- 라인은 `outlived_record`를 호출하지만 폴더와 실시간 검사 통보에는 연결되지 않았습니다. 과거 이력을 유지하는 목록과 달리 통보는 지금 부품을 내보낼 수 있는지가 중요합니다.
- 전체 영역에서 합격한 폴더 검사 한 건을 저장한 뒤 사각형 한 곳을 가립니다. 영역 검사는 `inspection_region_hidden`이지만 발송 본문은 합격입니다. 시험은 `test_run_notice_after_mask`입니다.
- 발송 직전에 원장의 정책과 현재 영역을 비교하고 설정을 읽지 못하면 보류하십시오. 후속 `d4f5e8945`가 통보 본문 구성부를 다시 썼습니다.

### 5. 중대 · 재전송에서 촬영 미확인을 알린 사진이 검출 실적으로 남습니다

`8fd7874a4` rc-line-1 × fx-linehard-1 · `line_inference.py:995–1017`, `line_answers.py:208–227`, `field_evidence.py:872–878, 927–933, 994–1013`

- fx-linehard-1은 재전송에서 처음 알려진 촬영 미확인도 같은 요청에 계속 적용합니다. rc-line-1은 그 사진의 놓친 불량은 유지하되 검출 실적과 확인한 양품 수에는 넣지 않습니다.
- `mark_unproven`은 요청 키에만 씁니다. 원장은 기존 합격을 회수할 때만 바뀌며 사람의 판정 이력이 있으면 그마저 건너뜁니다. 현장 근거는 원장을 읽습니다.
- 모델이 자동 합격시키지 않았고 사람이 불합격으로 확인한 한 건이 검출 1건인 상태에서 같은 키에 촬영 미확인을 기록합니다. 요청 키에는 미확인이 남지만 검출 수는 1에서 0으로 줄지 않습니다. 시험은 `test_unproven_on_retry_revokes_favourable_evidence`입니다.
- 요청 키와 원장을 함께 갱신하고 해당 규칙의 유리한 근거를 다시 계산하십시오. 놓친 불량은 지우지 않습니다. 후속 `6941e225c` 범위에서 `capture_unproven` 정의가 바뀌었으므로 실제 통합본에서도 이 사례로 확인해야 합니다.

### 6. 중대 · 비율 변경과 판정이 겹치면 두 번째 사람에게 첫 합격이 보입니다

`6442e12c3` ft-resultcounts-1 × fx-verdict-6·rc-guard-1 · `inspection.py:1872–1884, 1908–1921, 1960–1972, 1987–1995`, `review_claims.py:185–209, 255–263`, `review_queue.py:640–656`

- 앞선 두 브랜치는 한 번 뽑힌 사진의 첫 판정을 비율을 내려도 계속 가립니다. ft-resultcounts-1은 현황을 읽는 동안 집계 조건이 바뀌면 다시 읽습니다.
- 다시 읽을지 결정하는 `check_settings`는 현재 비율과 가림 여부, 두 번째 의견만 비교합니다. 실제 추첨은 비율 변경 이력도 봅니다. 비율이 원래 값으로 돌아오면 변경을 놓칩니다.
- 비율 0%에서 조회 요청을 접수하고, 100%로 올려 첫 사람이 합격한 다음 0%로 내립니다. 먼저 접수된 요청이 그제야 검사 파일을 읽으면 합격 1장, 확인 대기 0장입니다. 새로 조회하면 재검 1장, 확인 대기 1장입니다. 시험은 `test_percentage_round_trip_during_status_keeps_new_first_pass_hidden`입니다.
- 재조회 비교에 `percent_trail`의 이력과 이력이 불완전한 시작 시점을 함께 넣으십시오. 후속 `d4f5e8945`가 이력 계산과 현황을 일부 다시 썼습니다.

### 7. 중대 · 보류 사진 한 장에서 확인한 합격이 −1장으로 나옵니다

`4c40667b2` rc-drift-1 × fx-verdictout-1 · `operation_trends.py:161–193, 436–457, 493–507`

- fx-verdictout-1은 두 번째 확인을 기다리는 합격을 확인 완료에서 대기로 옮깁니다. rc-drift-1은 다른 사람의 불량 의견이 남으면 마지막 판정이 합격이어도 놓친 불량으로 셉니다.
- `_apply`에서 이미 놓친 불량으로 분류해 합격 수에 넣지 않은 사진을 `held_waiting`이 다시 합격에서 뺍니다.
- 예전 원장 한 건에 모델의 합격 후보, 첫 사람의 불합격, 다른 한 사람의 합격을 두고 그 합격이 두 번째 확인을 기다리게 합니다. 보류 1장에 확인 합격 −1, 확인 불합격 1, 대기 1이 나옵니다. 시험은 `test_waiting_pass_with_standing_miss_is_not_subtracted_twice`입니다.
- 원래 `held_ok`에 든 행만 옮기십시오. 후속 `d4f5e8945`가 해당 보정 구간을 다시 썼습니다.

### 8. 중대 · 합격으로 검색하면 재검 행이 나오고 재검 검색에서는 빠집니다

`f8cea76d1` fx-linehard-1 × fx-verdictout-1, 이후 `d444b5b49` rc-guard-1 · `operation_trends.py:575–590, 605–625`, `decision_records.py:1032–1041`, `line_inference.py:598–628`

- fx-verdictout-1은 현재 표시하는 판정으로 대상을 찾습니다. fx-linehard-1은 라인에서 지금 자동 합격할 수 없는 기록을 목록과 내려받기에서 재검으로 표시합니다.
- 검색은 저장 당시 합격 중 사람의 확인을 기다리는 행만 다시 검사합니다. 쪽을 자른 뒤에야 응답에서 라인의 현행 보류를 확인합니다. rc-guard-1이 더한 가림 조건도 이 차이를 해소하지 않습니다.
- 라인 자동 합격 한 건을 만든 뒤 현재의 자동 합격 조건이 보류를 반환하도록 둡니다. 합격 검색 결과에 그 행이 재검으로 실리고 재검 검색 결과에는 없습니다. 시험은 `test_search_filters_by_the_verdict_it_displays`입니다.
- 검색 대상과 쪽 경계를 정하기 전에 화면과 같은 판정 규칙을 적용하십시오. 후속 `d4f5e8945`가 `decision_response`를 다시 썼습니다.

### 9. 경미 · 되돌려 살아난 판정의 두 번째 동의 저장이 중단됩니다

`4c40667b2` rc-drift-1 × fx-verdict-6 · `decision_records.py:390–401, 761–789`, `field_reviews.py:39–62, 82–89`, `field_evidence.py:762–767`

- fx-verdict-6은 되돌리기 후 실제로 살아난 판정의 번호로 동의를 찾습니다. rc-drift-1은 동의한 사람과 판정 번호를 원장에 남깁니다.
- `_check`는 살아난 판정을 찾지만 `_keep_opinion`은 이력의 맨 끝을 다시 씁니다. 1번 합격에 동의한 뒤 같은 사람이 2번 불합격을 주고 3번에서 되돌리면, 1번의 동의를 확인하고도 3번의 동의 키를 찾아 `KeyError`로 중단합니다. 현장 근거의 의견 비교도 맨 끝 번호를 봅니다.
- 같은 `checked_entry`를 저장과 근거 계산에 사용하십시오. 초기 단위 재현에서 3번 키 예외를 확인했습니다. 최종 시험 파일은 중대 항목 여덟 건으로 제한했습니다.

### 10. 경미 · 복원 명령이 데이터 폴더 안의 서비스 설정 파일을 돌려놓지 않습니다

`aa4c4b29e` ft-upgradecmp-1 × au-manual-a·ft-adminops-1 · `backend/team_restore.py:765–777`, `backend/service_environment.py:239–253, 274–281`, `backend/upgrade_readiness.py:26–49`

- 백업은 서비스 설정 파일 자체와 그 파일에 지정한 보호 파일을 모두 뺍니다. 복원 명령은 백업에서 뺀 현장 설정을 폴더 이동 전에 찾아 보존합니다.
- `exclude`는 `secret_files` 결과의 첫 목록만 출력합니다. 데이터 폴더 안에 서비스 환경 파일만 두고 별도 보호 파일은 지정하지 않으면, 환경 파일은 두 번째 목록에만 남습니다. 복원 뒤 해당 파일은 이전 폴더에만 있어 재시작할 때 지정 경로에서 찾지 못합니다.
- 두 목록 모두에서 내부 경로를 수집하십시오. 별도 `deploy/rollback` 경로는 `backend/team_rollback.py:114–126`에서 이미 둘 다 취급합니다. 이 항목은 코드 대조 결과이며 실제 서비스 복원은 하지 않았습니다.

## 두 부모의 규칙이 함께 남은 부분

예행의 1절 순서로 각 병합의 자동 결과와 해소 차이를 읽고, 양쪽 부모와 달라진 파일을 추려서 충돌이 있던 함수와 앞뒤 호출을 대조했습니다. 표의 괄호는 읽은 충돌 구역 수입니다. 충돌이 없는 호출부의 문제는 앞의 항목 번호로 연결했습니다. 여기서 확인한 것은 해당 조건의 보존 여부입니다. 파일 전체의 정확성을 보증하지 않습니다.

| 파일 | 구역 | 병합별 구역 | 함께 보존된 조건과 예외 |
| --- | ---: | --- | --- |
| `inspection.py` | 41 | 4c40667b2(7) a84d8b238(10) 047b0595a(9) bd4e411eb(1) d444b5b49(3) 27daf30eb(4) 6b5823510(7) | 등록 경로와 열린 폴더의 일치, 게시 전 사진별 복사 계획 재검사, 변화 감지 잠금, 사본 기록, 사진 열람 확인이 남았습니다. 설명용 모델과 실제 판정 모델을 구별합니다. 2·6번은 별도 보완이 필요합니다. |
| `line_inference.py` | 34 | 4c40667b2(9) a84d8b238(1) bd4e411eb(9) c7c99deb5(9) cbf45b9b8(2) d444b5b49(2) f1b23ff9b(2) | 판정 기록 실패 시 되돌리기와 자원 반환, 부품을 지정한 요청의 판정 이어받기 제한, 촬영 상태와 사진 보관, 익명 요청의 차수, 시운전 실적 제외가 남았습니다. 게시 직전과 같은 키 재전송을 함께 보았습니다. 1·5번이 예외입니다. |
| `decision_records.py` | 11 | f8cea76d1(1) 4c40667b2(4) bd4e411eb(1) d444b5b49(5) | 통보의 예정 시각·차수·식별자와 확인 이력의 행동·표시 시간·부품 확인을 보존합니다. 가려야 할 두 번째 의견을 제거합니다. 1·3·4·8·9번이 남습니다. |
| `field_evidence.py` | 7 | 8fd7874a4(1) 4c40667b2(4) 82a14f29f(1) 6442e12c3(1) | 원장에 촬영 미확인이 있으면 유리한 근거를 빼고 놓친 불량을 남깁니다. 재지정 전의 부담과 읽기 전용 미리 보기도 유지합니다. 미확인이 뒤늦게 들어오는 5번과 의견 차수 9번이 예외입니다. |
| `review_queue.py` | 9 | c7c99deb5(1) d444b5b49(5) 8e4f324ea(3) | 대기 여부, 사진 유무, 확인 권한과 추첨 이력을 함께 봅니다. 사진을 열 때 쓸 값도 전달합니다. |
| `operation_trends.py` | 9 | 4c40667b2(1) a84d8b238(1) c7c99deb5(2) d444b5b49(2) f1b23ff9b(1) 6442e12c3(2) | 전송과 놓친 불량, 첫 판정과 현재 판정을 구별합니다. `FILL_REVISION`을 두 부모의 9·8보다 큰 10으로 올려 이전 집계를 다시 만듭니다. 7·8번을 보완해야 합니다. |
| `carried.py` | 1 | c7c99deb5(1) | 라인 판정을 이어받을 때 보관 사진의 지문을 확인합니다. 새 저장소 연결은 후속 수정으로 완성됐습니다. |
| `access.py` | 4 | bd4e411eb(1) d444b5b49(1) 3db0d1589(1) aa4c4b29e(1) | 관리자 작업의 권한 구분과 감사 이력을 함께 남겼습니다. 빠졌던 현장 수치 가림은 아래 후속 수정에서 채웠습니다. |
| `drift_watch.py` | 3 | 4c40667b2(3) | 보류를 기록하는 동안 라인 합격을 멈추고 상태를 다시 확인합니다. 기존 원장 식별자를 만들 때의 트랜잭션은 후속 수정이 필요합니다. |
| `operations_status.py` | 5 | 4c40667b2(2) bd4e411eb(2) 3db0d1589(1) | 미전달과 변화 감지 재검을 구분하고 같은 프로젝트의 지연 작업에만 이름을 붙입니다. 백업 시각이 미래인 경우도 검사합니다. |
| `designation.py` | 4 | bd4e411eb(1) 82a14f29f(1) 27daf30eb(1) 8e4f324ea(1) | 지정 파일 정보, 변화 감지 위치, 평가 방향, 놓친 불량 갱신이 함께 남습니다. 예행 4.2절의 확인 번호 없는 동시 지정 문제는 별개입니다. |
| `watch.py` | 3 | 047b0595a(1) bd4e411eb(2) | 입력 폴더 확인과 교체 전 사진의 접수 당시 변화 감지 상태를 유지합니다. 앞선 접수 상태가 없을 때 합격으로 추정하지 않습니다. |
| `backend/team_restore.py` | 9 | c7c99deb5(1) 6b5823510(6) 3db0d1589(1) aa4c4b29e(1) | 이전 폴더 제외, 달라진 라인 사진과 백업 제외 파일의 별도 기록, 인증서 쌍 및 권한 처리가 남습니다. 재복사 명령에 10번이 남습니다. |
| `backend/assistant/decision_preview.py` | 6 | d444b5b49(4) 82a14f29f(2) | 전용 화면에서만 할 수 있는 동의·반대·판정을 거절합니다. 프로젝트와 읽는 사람의 가림 상태를 함께 넘기고 숨긴 결정을 뺍니다. |

세 파일 86곳과 나머지 11개 파일 60곳입니다. 나머지 10개 병합 `cae110c81`, `cbde30b82`, `fbca8160f`, `7c0ac221a`, `c310a473b`, `52295bf67`, `8b2ab7c7e`, `5dc1f922c`, `68ceffa77`, `d89046667`에는 이 14개 파일의 충돌 구역이 없습니다. 두 판정 브랜치에서 처음 들어온 조건은 뒤의 병합에서 비교 기준으로 삼았습니다. 1·2번은 예행 4.2절에도 지적된 연결 누락입니다. 이미 있던 호출을 해소자가 지웠다는 증거는 없습니다.

## 다시 기록한 여덟 파일과 예전 해소를 둔 한 파일

공용 기록을 바꾸거나 다시 병합하지 않고 예행 7절의 파일과 실제 수정 커밋을 비교했습니다. 다음은 재사용할 때 남아야 하는 내용입니다.

| 파일 | 확인한 수정과 재사용 조건 |
| --- | --- |
| `drift_watch.py` | `20e2b2f03`이 `ledger_schema`에서 처음 원장 식별자를 넣을 때만 자신이 연 트랜잭션을 끝냅니다. 호출자가 연 작업은 확정하지 않습니다. `06c5dca23`은 시험 수정입니다. 후속 `f866f8452`가 같은 함수를 건드립니다. |
| `operations_status.py` | `20e2b2f03`이 `model_binding`을 가져오도록 해 변경 시각 조회를 복구했습니다. 1·2번의 합격 중단은 별도입니다. |
| `carried.py` | `0e1d69a61`이 `kept_photo`로 파일과 예전 원장을 모두 읽고 지문이 맞는 사진만 사용합니다. |
| `decision_records.py` | `2e7bde98a`의 `without_hidden`은 삭제된 검사에서 이미 대기인 사진을 중복 이동하지 않습니다. |
| `access.py` | `2e7bde98a`가 `FIELD_FIGURES`에 부품 검출 수와 놓친 불량 관련 세 수치를 추가했습니다. |
| `administrator.md` | `27702aeb9`에서 원 판정·양품 이름표 변경으로 인한 과거 합격의 재전송을 200 재검으로 정리했습니다. 처음부터 잘못 지정한 모델의 거절은 남습니다. |
| `drift-watch.md` | `5bfd3dee2`에서 보류 중 재전송 응답과 복사 위치를 재검으로 맞췄습니다. |
| `test_operating_model.py` | `72984a6d7`은 등록 폴더 대역을 `OpenedFolder`로 바꿉니다. 지정되지 않은 모델의 거절 검증은 그대로입니다. |
| `inspection.py` | **예전 해소만 적용해서는 안 됩니다.** 예행 기준으로는 `2e7bde98a`의 `review_count += len(hidden)`이 `hidden -= waiting`보다 먼저 와야 합니다. 4.1절 1번의 여섯 사례가 모두 이를 검출합니다. 새 판정 브랜치와 합칠 때에는 같은 한 장을 정확히 한 번만 더하고 6번의 변경 이력도 다시 확인하십시오. |

충돌이 없던 `copy_verdict.py`의 설정 읽기 실패 처리 등은 커밋 단위로 별도 대조해야 합니다. 공용 `rr-cache`에 실제 저장된 바이트와 새 브랜치에서의 자동 재적용 결과는 확인하지 않았습니다.

## 예행 4.1절의 열 가지 수정과 시험의 검출력

기존 시험 14개 함수를 매개변수별로 나누어 30건을 골랐습니다. 같은 프로세스에서 매번 새 시험 환경을 만들고, 임시 pytest 플러그인으로 해당 함수나 목록만 메모리에서 되돌린 뒤 시험마다 원상복구했습니다. 표의 ‘실패’는 해당 수정이 없을 때 기존 시험이 차이를 찾아냈다는 뜻입니다. 제품 파일과 기존 시험 파일을 바꾸지 않았습니다.

| 번호 | 실제 해소와 남은 범위 | 수정 전 동작을 넣은 방법과 결과 |
| ---: | --- | --- |
| 1 | `2e7bde98a`가 같은 시점의 검사와 실시간 검사에서 첫 합격과 첫 불합격의 대기 장수·다음 작업을 같게 합니다. 설정이 두 번 바뀌는 6번 발견 사항은 남습니다. | 직전 `inspection.status`로 교체하면 일반 검사 4건, 실시간 2건 모두 실패합니다. |
| 2 | 같은 커밋이 삭제된 검사의 확정 합격 수를 남겨 두고 아직 이동하지 않은 합격만 재검으로 옮깁니다. | 직전 `without_hidden`으로 교체하면 1건 실패합니다. |
| 3 | 같은 커밋이 가리는 현장 수치에 새로 생긴 네 항목을 포함합니다. | `caughtParts`, `missedRecords`, `missedRecordsOfOtherRules`, `missUnknownRecords`를 함께 빼면 두 권한에서 각각 실패합니다. 네 필드 각각에 대한 단독 검출력은 재지 않았습니다. |
| 4 | `27daf30eb`에서 지도 제공 여부와 같은 사진 조회가 비율 변경 이력을 봅니다. | 두 번째 부모의 `withhold`로 되돌리면 1건 실패합니다. 시험은 추첨 결과를 대체해 주소 가림을 확인합니다. 실제 이력 계산 및 지도 본문까지의 검증과 구별해야 합니다. |
| 5 | 현장 수치를 가릴 때 예측 응답의 `progress`도 비웁니다. | 응답에서 `progress=None`만 빼면 가림 1건 실패, 허용 1건 통과입니다. |
| 6 | 서버 설정·갱신 비교·사진 화소 파일과 평가표 폴더가 백업 대상입니다. 뒤의 두 항목은 `5bfd3dee2`, `72984a6d7`에서 보완됐습니다. | `team_contents.ROOT`와 `V2`에서 네 항목을 빼면 대상 목록 10건 중 4건과 예전 백업 복원 1건이 실패합니다. 무관한 6건은 통과합니다. |
| 7 | `3db0d1589`가 설정 파서의 이름·값 쌍을 받아 백업 시각이 있는 환경도 읽습니다. | 두 번째 부모의 `unit_settings`로 교체하면 튜플에서 `partition`을 호출해 1건 실패합니다. |
| 8 | `27daf30eb`의 설명 지도와 `aa4c4b29e`의 갱신 비교가 예전 원장과 파일 저장소를 모두 읽습니다. | 각 두 번째 부모의 `_kept_picture`·`waiting_rows`, `photo_bytes`·`judged`로 교체했습니다. 갱신 비교 1건은 실패합니다. 설명 지도 2건은 **둘 다 통과**합니다. 예전 `mes.field_images`에만 사진을 넣으므로 새 저장소 조회 누락을 잡지 못합니다. |
| 9 | `aa4c4b29e`에서 복원은 폴더 이동 전 경로를 읽고 갱신 되돌리기는 별도 명령을 사용합니다. 원래 순서는 바로잡았으나 일반 복원의 환경 파일 누락은 발견 사항 10번에 남습니다. | 준비 화면과 문서 대조 시험 2건은 Linux 전용이라 양쪽 모두 건너뛰었습니다. 구문 검사와 되돌림 문장 일치만으로는 일반 복원의 경로 조회 순서를 입증할 수 없습니다. 수정 제거 시 실패 여부는 미확인입니다. |
| 10 | `16a0dd270`에서 기준 없음과 수집 중 상태를 변화 감지 조건에 반영합니다. | 직전 `pass_progress.conditions`를 넣으면 1건 실패합니다. 기준 없음이 기타 사유로 분류되는 것을 잡습니다. 조합 시험에서 수집 중만 따로 되돌려 검출하지는 않았습니다. |

8번은 별도로 시험의 사진 저장 대역만 바꾸어 사진을 새 보관 폴더에만 넣고 화소 캐시를 비웠습니다. 예행 코드는 같은 파일과 다른 형식의 같은 화소를 모두 가렸습니다. 수정을 제거하면 지문이 같은 파일은 계속 가렸지만 다른 형식의 같은 화소에서는 `second_check` 사유가 사라졌습니다. 이 두 가지를 새 저장소에서도 계속 시험해야 합니다.

## 실행 내역과 한계

전부 Mac의 `mvl`에서 한 번에 한 프로세스로 실행했습니다. 개별 시험의 실패 조건은 이 예행 커밋에서 확인한 코드와 합성 자료로만 판정했습니다.

| 실행 | 통과 | 예상 실패 | 실패 | 건너뜀 |
| --- | ---: | ---: | ---: | ---: |
| 새 시험 초기 8건 | 0 | 7 | 1 | 0 |
| 처음 사본 시험만 플러그인 없이 재확인 | 0 | 0 | 1 | 0 |
| 최종 `backend/tests/test_review_gpt_rehearsal_merges_2026_12_23.py` | 0 | 8 | 0 | 0 |
| 기존 시험 30건, 예행 그대로 | 28 | 0 | 0 | 2 |
| 같은 실행의 30건, 해당 수정만 제거 | 9 | 0 | 19 | 2 |
| 추가 파일 저장 대조, 예행 그대로 | 2 | 0 | 0 | 0 |
| 추가 파일 저장 대조, 해당 수정만 제거 | 1 | 0 | 1 | 0 |

새 시험은 모두 `strict=True`이며 마지막 비교에서 발생한 전용 예외만 예상 실패로 받습니다. 준비 중 예외는 실패합니다. 최종 8건은 위 중대 항목 순서입니다. 처음 두 차례의 실패는 모두 `backend/tests/test_review_gpt_rehearsal_merges_2026_12_23.py::test_latched_model_change_stops_sorted_copy`의 엄격한 예상 실패가 뜻밖에 통과한 경우입니다. `-p no:mv_free_apps`에서도 같았습니다. 변화 감지 기준이 비어 모델 파일 확인 전에 재검됐으므로 변화 감지 보류만 꺼서 분리했습니다. 최초 여덟 항목 중 동의 차수의 단위 시험은 더 심각한 비율 변경 사례로 교체했습니다.

실제 판정 서버·장비·외부 수신기를 사용하지 않았습니다. 1번은 시험용 라인 요청, 2번은 복사 경로 결정, 3·4번은 통보 직전 본문, 5번은 요청 키 저장과 근거 조회, 6번은 요청이 받은 상태를 보관했다가 나중에 조회하는 순서로 재현했습니다. 7번은 과거 형식의 합성 원장입니다. 8번은 현재 합격 중단 함수의 응답만 보류로 고정했습니다. 이 시험들이 실제 파일 이동·통신·동시 부하까지 검증하지는 않습니다.

기존 시험의 실패는 모두 의도적으로 수정을 제거한 경우입니다. 아래는 임시 매개변수까지 포함한 실패 식별자입니다.

```text
backend/tests/test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_the_second_person_which_verdict_is_hidden[reverted-inspector-review]
backend/tests/test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_the_second_person_which_verdict_is_hidden[reverted-inspector-model-reject]
backend/tests/test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_the_second_person_which_verdict_is_hidden[reverted-manager-review]
backend/tests/test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_the_second_person_which_verdict_is_hidden[reverted-manager-model-reject]
backend/tests/test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_it_for_a_live_inspection[reverted-inspector]
backend/tests/test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_it_for_a_live_inspection[reverted-manager]
backend/tests/test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_that_a_miss_was_charged[reverted-inspector]
backend/tests/test_review_claude_guard_2026_12_22.py::test_no_read_route_tells_that_a_miss_was_charged[reverted-manager]
backend/tests/test_first_opinion_unseen_2026_12_22.py::test_a_deleted_inspection_keeps_the_first_opinion_hidden[reverted]
backend/tests/test_integration_seams_2026_12_22.py::test_a_map_stays_withheld_after_the_percentage_is_lowered[reverted]
backend/tests/test_integration_seams_2026_12_22.py::test_the_progress_beside_the_forecast_is_hidden_with_the_field_figures[reverted-True]
backend/tests/test_integration_seams_2026_12_22.py::test_the_list_of_backup_contents_knows_what_other_branches_write[reverted-root-server-settings]
backend/tests/test_integration_seams_2026_12_22.py::test_the_list_of_backup_contents_knows_what_other_branches_write[reverted-root-upgrade-comparison.json]
backend/tests/test_integration_seams_2026_12_22.py::test_the_list_of_backup_contents_knows_what_other_branches_write[reverted-project-photo-pixels.sqlite]
backend/tests/test_integration_seams_2026_12_22.py::test_the_list_of_backup_contents_knows_what_other_branches_write[reverted-project-evaluation-sheets]
backend/tests/test_crosscheck_evalsheet_2026_12_22.py::test_restore_of_older_backup[reverted]
backend/tests/test_integration_seams_2026_12_22.py::test_the_backup_timer_reads_a_unit_with_an_environment_file[reverted]
backend/tests/test_upgrade_comparison.py::test_the_photo_of_a_line_record_is_found_with_its_bytes[reverted]
backend/tests/test_pass_progress.py::test_a_held_model_never_lists_every_condition_as_met[reverted]
backend/tests/test_explanation_access_2026_12_22.py::test_a_waiting_line_record_hides_the_same_picture[reverted-other_file]
```

건너뛴 두 시험은 `backend/tests/test_server_care_2026_12_22.py`의 `test_the_readiness_page_shows_the_installation_and_changes_nothing` 및 `test_the_rollback_on_the_screen_is_the_one_of_the_document`이며 각 시험의 `head`와 `reverted` 두 경우입니다. 별도 Linux 되돌림 인수 시험, 개발 서버, 전체 백엔드 시험, 브라우저, 모델 학습, 실제 복원·백업·배포는 실행하지 않았습니다. 로컬 시험 프로세스는 모두 끝났고 서버에서 시작한 작업이나 만든 작업 사본은 없습니다.

새 커밋은 변경된 함수 위치만 대조했습니다. 후속 코드가 위 문제를 해결했는지는 판정하지 않았습니다. 공용 기록의 재생, 14개 파일 밖의 충돌 전수 검토, 각 브랜치 단독 결함, 예행 4.3절 및 부록 B의 사유 분류 재시험은 범위에서 제외했습니다. 설명서는 7절의 두 수정 위치만 확인했습니다. 화면과 생성 파일은 검토하지 않았습니다.
