not fit

# 합류 판정 수정분 두 번째 재검토

## 새로 확인한 차이

중대 9건, 경미 3건입니다. J2-1·5·7은 기존 결정이나 알려진 한계가 실제로 어떤 결과를 주는지 확인한 사례입니다. J2-11은 파일이 바뀌었음을 감지해도 이번 요청에서 합격으로 답하는 별개 문제입니다.

경로는 `backend/api/v2/` 기준입니다. 시험은 `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py`에 있습니다. 예외를 예상 실패로 지정하는 대신 각 시험의 마지막 결과 비교만 엄격한 예상 실패로 지정했습니다.

| 번호·심각도 | 원인 | 순서와 실제 결과 | 최소 수정 |
|---|---|---|---|
| J2-1 중대 · 기존 규칙 판단 필요 | `pass_stops.py:384–392`, `carried.py:346,1893` | 같은 사진을 두 번 검사합니다. 첫 검사에서 다른 사람이 불합격으로 판정하고 검사를 보관·삭제합니다. 재시작 뒤에도 첫 원장은 불합격입니다. 둘째 검사에서 사람이 합격을 주면 사진은 OK, 원장은 합격입니다. `test_deleted_inspection_with_a_reject` | 삭제해도 남겨 두는 원장의 불합격은 같은 화소의 합격을 막는 근거로 유지하십시오. 재사용할 판정과 합격을 막는 판정을 구분하십시오. |
| J2-2 중대 | `decision_records.py:891–915,939–963` | 두 사람이 합격한 기록에서 마지막 판정의 작성자만 빠집니다. 확인을 켜면 원장과 사진 모두 재검이지만 끄면 둘 다 합격입니다. `test_no_actor_in_the_last_opinion` | 이력이 객체인지만 보지 말고 현재 판정의 필수 근거를 확인 설정과 무관하게 검증하십시오. 작성자가 없는 합격은 다시 진술할 때까지 보류하십시오. |
| J2-3 경미 | `review_claims.py:88–99` | 두 번째 확인을 맡은 기록에서 배정 시각이 빠지면 검토 목록과 요약 요청이 모두 `KeyError`로 끝납니다. 프로젝트 목록·프로젝트·설정·운영 현황·원장 요청은 정상입니다. 배정 시각이 해석할 수 없는 문자열이면 첫 시작 뒤 같은 두 요청이 `ValueError`로 끝납니다. `test_claim_with_no_time`, `test_one_odd_claim_during_first_start` | 잘못된 시각을 가진 배정을 따로 표시하고 그 항목만 재배정 대상으로 돌리십시오. |
| J2-4 중대 | `pass_stops.py:487–499`, `live_copies.py:634–647,1411–1423`, `notice_follow.py:313` | 다운로드용 판정별 사본을 만들고 사람이 합격을 확정합니다. 실행 중 설정 본문이 빈 배열이 됩니다. 세 번 대조해도 파일은 합격 폴더입니다. 시작 시와 달리 실행 중에는 문법이 맞는 JSON이면 설정으로 인정합니다. 같은 조건에서 운영 현황은 중단을 알리고 판정 목록은 503입니다. 발송기 세 차례 대조 뒤에도 정정이 없습니다. `test_live_settings_that_are_not_an_object`, `test_a_notice_when_settings_become_an_array` | `settings_kept`에서 객체인지까지 확인하십시오. 알림·사본이 같은 답을 쓰게 하고 두 번째 연속 실패에 재검으로 옮기십시오. |
| J2-5 중대 · R6-A1의 알려진 한계 | `decision_records.py:63–77,99–105`, `pass_stops.py:256–271` | 첫 검사 직후 원장을 보관합니다. 다른 사람이 그 사진을 불합격으로 정한 뒤 같은 파일에 보관한 바이트를 복원합니다. 파일 번호와 스키마 변경 수가 같습니다. 같은 화소로 새 검사를 하고 합격을 주면 첫 사진은 NG인데 새 사진·원장·판정별 사본은 합격입니다. `test_older_ledger_rewritten_in_place` | 원장과 별도로 마지막 판정 세대를 보관하고 불일치할 때 모든 검사를 대조하십시오. 그 전에는 복원 시 서비스를 중지하고 전수 대조 뒤 시작해야 합니다. |
| J2-6 중대 | `notice_follow.py:222–228,337–347,391–400`, `decision_records.py:1825–1826` | 합격을 통보한 뒤 해당 판정 한 행만 원장에서 빠집니다. 수신 기록은 남아 있습니다. 발송기의 정기 대조를 두 번 실행하면 사진은 재검이지만 수신한 것은 합격뿐입니다. `test_correction_for_a_lost_record_before_restart` | 마지막 통보가 합격이면 없는 행을 재검 대상으로 삼으십시오. 두 번째 조회에서도 수신 기록 키를 유지하고 근거가 없는 합격의 정정을 예약하십시오. |
| J2-7 중대 · JR12의 시간차 | `live_copies.py:802–804,855–858,889–932` | 다운로드용 파일을 합격으로 옮기는 작업이 제한을 넘습니다. 그 사이 불합격 요청이 끝나고 사진과 원장은 불합격입니다. 이름 변경 직후 폴더를 읽으면 합격 파일 한 장이 보입니다. 이동 스레드가 정정을 마치면 불합격에만 있습니다. `test_file_visible_when_a_delayed_rename_lands` | 공개되는 이름 변경이 끝날 때까지 판정 변경과의 순서를 보장하십시오. 응답 제한을 유지하려면 지연 중인 변경을 접수 상태로 두고 처리가 끝나야 확정으로 응답하십시오. |
| J2-8 중대 · 이전 사본 | `live_copies.py:588–600`, `second_check_raise.py:134–151` | 예전 감시 사본이 재검에 있고 판정은 합격입니다. 위치가 없는 영수증만 남기고 원장을 잃은 뒤 대조하면 재검에 그대로 있습니다. 두 사람 확인을 켰다가 끄면 새 판정 없이 합격으로 이동합니다. `test_an_earlier_copy_with_unknown_folder_during_two_settings_changes` | 사진에 새 판정이 있을 때까지 예전 사본임을 저장하고 설정 변경에도 합격 폴더에서 나오는 방향만 허용하십시오. |
| J2-9 중대 · 자동 합격 사용 시 | `inspection_evidence.py:145–151,290–292` | 모델이 통과시킨 사진의 `needsReview`가 JSON 논릿값 대신 정수 0입니다. 원본과 같은 사진, 같은 이름의 다른 사진, 다른 이름·화소의 사진을 다시 검사하면 세 장 모두 합격입니다. 규칙상 앞 두 장은 재검입니다. `test_a_number_in_place_of_the_evidence_flag` | 파이썬에서는 논릿값 자료형인지, SQL에서는 `json_type`이 true 또는 false인지 확인하십시오. 첫 배포는 자동 합격이 닫혀 이 순서로 합격이 나가지 않습니다. |
| J2-10 경미 | `field_reviews.py:55,87–96,192–195` | 사람이 한 번 합격을 준 사진의 현장 배정 키가 배열이 됩니다. 두 사람 확인을 켜면 재집계에서 `TypeError`가 납니다. 이어진 목록과 설정 조회는 정상입니다. `test_change_the_setting_over_one_unknown_field_key` | 키를 사용하기 전 구조를 검증하고 해당 표본을 유효 근거에서 빼고 보류 사유를 기록하십시오. |
| J2-11 중대 | `inspection.py:2435–2446,2602,2690–2698`, `decision_records.py:69–76`, `carried.py:1686–1699` | 같은 사진을 두 번 검사한 직후 원장을 보관합니다. 첫 검사에서 다른 사람이 불합격을 줍니다. 둘째 검사에서 합격 요청이 시작된 뒤 저장 트랜잭션이 원장을 열기 직전에 보관 파일로 교체합니다. 응답은 HTTP 200과 OK이고 재시작 뒤 같은 판정은 재검입니다. `test_ledger_replaced_just_before_a_new_answer_is_saved` | 원장 교체를 감지하면 현재 요청도 중지하십시오. 쓰기용 연결을 연 직후 대조 완료 여부를 다시 묻고 준비되지 않았으면 503으로 거절하십시오. |
| J2-12 경미 | `pass_stops.py:193,213–218`, `decision_records.py:1239–1242` | 두 사람의 합격이 있는 원장 행 하나에서 현장 배정이 객체가 아닌 배열입니다. 원장 목록 요청이 `AttributeError`로 끝납니다. 다른 여섯 요청은 정상입니다. `test_one_field_assignment_that_is_not_an_object` | 배정 값을 읽을 때 자료형을 검사하고, 그 한 행의 근거만 미확인으로 표시하십시오. |

J2-1은 이번 변경에서 처음 생겼다고 보지 않습니다. `test_carried_decisions.py:361`과 `test_record_recovery_2026_12_23.py:425`는 삭제된 검사의 영향을 지우는 기존 규칙을 명시합니다. 이번에는 화소와 작성자가 모두 남아 있고 불합격을 철회한 사람이 없는데 삭제만으로 반대 근거가 사라집니다. 이 경우에도 같은 규칙을 적용하면 라인과 자동 합격을 모두 닫아도 한 사람의 합격이 그대로 나갑니다.

J2-7에서 늦은 이동을 마친 스레드가 재확인하라는 지시는 구현되어 있습니다. 하지만 이름 변경으로 파일이 보이는 때와 다음 이동 사이에는 다른 프로그램이 합격 파일을 가져갈 수 있습니다. 시험은 파일을 지우지 않고 실제 이름 변경이 끝난 직후 폴더만 읽었습니다. J2-8은 판정 자체가 합격이어서 잘못된 판정이 나온 사례와 구분됩니다. 이전 버전이 재검에 둔 파일은 이 버전에서 사진을 다시 판정할 때까지 그대로 두라는 R6-A2 보충 지시와 다릅니다.

## 검토 범위와 기존 시험

대상은 `8ed597b03..3b8020416`입니다. 첫 재검토 시험 `backend/tests/test_crosscheck_join_recheck_2026_12_23.py`의 JR1–12는 예상 실패 표시만 삭제됐습니다. JR13의 사유는 “JR13 보고서 네 번째 쓰기 동안 라인 재요청이 기본 제한 시간을 넘깁니다”에서 “JR13 (R16) 보고서 네 번째 쓰기 동안 라인 재요청이 기본 제한 시간을 넘깁니다”로 바뀌었습니다. 두 정상 사례, 준비와 검사문은 모두 같습니다. `mvr`에서 통과 14건, 예상 실패 1건(R16), 실패·건너뜀 0건입니다.

| 항목 | 확인한 동작 |
|---|---|
| JR1·2 | `carried._lacks`가 검사 파일의 판정 키와 원장을, `index_gaps`가 원장과 색인의 화소를 대조합니다. 세 검사에서 같은 사진을 썼습니다. 첫 검사의 불합격이 색인·추이·원장 중 각각 한 곳에만 남아도 재시작 후 나머지 두 건의 합격을 막았습니다. 삭제는 J2-1입니다. |
| JR3·4 | `pass_stops._inspection`이 검사 파일을 열어 `carried.follows`로 변경 표시를 비교합니다. 사람이 합격을 불합격으로 고친 뒤 검사 파일을 깨진 파일로, 이어 합격 당시 파일로 바꿔도 원장은 불합격입니다. 재시작 뒤 사진도 불합격입니다. |
| JR5·6·7 | `second_check_raise.single_passes`와 `notice_follow.expected`가 삭제한 검사를 포함해 계산합니다. `live_copies.to_move`가 실제 파일을 확인합니다. 삭제한 검사의 사본과 알림 각 1건, 이미 가져간 파일 0건은 원래 시험과 맞습니다. 감시·다운로드 사본 중 하나를 가져간 뒤 검사를 삭제하고 설정을 켰다 끄면 매번 사본 1장과 알림 1건을 예고하고 실제로도 일치했습니다. |
| JR8 | 취소 뒤 두 번째 확인을 맡을 수 없는 검사자와 관리자의 원장 응답에 이전 합격이 같습니다. `49caa6d6d`가 사진 목록과 CSV에서도 이전 판정을 가리는 조건을 실제 두 번째 확인자로 좁혔습니다. |
| JR9 | 감시와 다운로드의 사본을 `depends`로 정기 대조합니다. 작성자 시험의 `a_round_of_the_loop`는 예약 시각만 앞당겨 실제 `retry_waiting`을 부릅니다. 연결할 수 없는 불합격, 검사 파일 유실, 같은 사진의 다른 불합격을 두 종류에 각각 적용합니다. |
| JR10·11 | `settings_round`가 연속 실패 횟수를 저장합니다. 다운로드용 사본을 두고 실패·성공·실패·성공·실패·실패·성공 순으로 읽으면 여섯째에만 재검이고 마지막에 합격으로 돌아옵니다. 발송기도 같은 순서에서 여섯째에 재검, 마지막에 합격을 한 번씩 통보했습니다. 설정을 읽지 못하고 시작한 뒤 새로 받은 사람의 합격도 설정 복구 전에는 재검에 머물렀습니다. 파일 자체를 읽지 못할 때와 본문만 배열일 때가 다릅니다(J2-4). |
| JR12 | `_in_time`이 기다리기를 멈춰도 이동을 실행한 쪽에서 `_landed_late`가 다시 확인합니다. 다운로드용 사본의 이동이 늦는 동안 불합격을 주고 취소했을 때, 늦은 이동을 마친 뒤 파일은 재검 한 장이었습니다. 같은 파일을 두 번 연달아 늦추고 각각 불합격으로 바꾸는 경우에도 매번 마지막 파일은 불합격에만 있었습니다. 공개 순간은 J2-7입니다. |
| JR13 | 라인 재요청의 7초 제한은 R16으로 남았습니다. 이번 수정 대상에서 제외했습니다. |
| 정산·시작 | 두 사람 확인을 켜고 첫 합격·다른 사람의 불합격·관리자의 합격 정산 뒤 같은 관리자가 다시 합격, 덮어쓰기, 취소를 차례로 요청했습니다. 재시작까지 합격은 없었습니다. `field_reviews._check`가 `agreed_at`으로 일반 동의와 정산의 시각을 따로 찾습니다. |
| R6-A1~A6 | `attach`가 다른 원장을 만나면 `ledger_exchanged`로 대조 완료 표시를 지웁니다. `list_receipts`는 감시와 다운로드 중 합격 또는 폴더 미상인 영수증을 대조 목록에 넣습니다. `_compare`가 먼저 목록을 모두 읽고 판정을 묻습니다. 설정 파일 손상 시 예외 처리, NaN·Infinity를 읽을 때의 본문 재해석, J4의 503 문구와 409 코드도 확인했습니다. |
| R6-B2 | 승인된 설정 변경을 마친 다음 `second_check_raise.follow`가 승인 검사를 해제합니다. 실제 도우미 요청으로 확인을 켜고 끌 때마다 저장된 후속 작업이 없어지고 감시·다운로드 두 파일이 요청 안에서 함께 이동했습니다. |
| R7-1 | `inspection_evidence.interpreted`와 `_earlier`는 화소 키가 없으면 미상으로 두고, 읽지 못한 근거는 이름과 아는 화소로만 보류합니다. 검사 DB가 손상되면 `_by_ledger`가 읽을 수 있는 원장의 불합격 등을 사용합니다. |
| R7-2 | 원장 마지막 이력이 숫자일 때 두 사람 확인을 켠 상태와 끄고 재시작한 상태 모두 검사자·관리자 검토 목록에 나타났습니다. 하루 요약은 해당 키를 따로 주고 발급한 HTML의 사진 행도 재검입니다. 처음 시작할 때 대조 버전을 낮추고 현장 확인 집계가 없는 상태에서도 해당 기록은 재검이고 옆 사진은 합격입니다. 객체에서 필수 항목만 사라진 경우는 J2-2입니다. |
| R7-3 | `unstarted`는 프로젝트별로 시작 실패를 기록하고 오늘 화면과 운영 현황에 이유를 알립니다. 작성자 시험에서 설정 본문 오류·목록 DB 손상·검사 파일 손상·설치 원장의 행 누락에 대해 다른 프로젝트의 요청도 확인하는지 읽었습니다. |

## 기존 시험의 기대값

- 여덟 사례 중 1·2·3은 `test_one_verdict_at_every_exit.py`에서 손으로 만든 근거와 원장의 검사 변경 표시를 일치시킵니다. 원래 보려던 사유보다 먼저 원장 불일치가 적용되지 않도록 한 준비 변경입니다. 사유와 검색 범위의 검사문은 그대로입니다. 4는 호출 대상을 `live_copies.compare`에서 실제 판정과 이동 경로인 `_compare`와 `_record`로 바꾸고 이미 존재하는 합격 사본은 정기 대조로 확인합니다. 범위가 늘었습니다.
- 5는 `test_legacy_model_inputs.py`의 작업자 확인 후 OK 기대가 그대로입니다. `43749f128`이 이전 입력 보류로 바뀐 검사를 다시 대조하도록 합니다. 6의 영역 아래 수 표시와 7의 예고 0장도 기대가 그대로입니다. 8은 `second-check.spec.ts`에서 확인 도중 필요한 목록 요청까지 막던 부분을 오늘 화면 복귀 뒤로 한정했습니다. 확인 완료 문구 검사는 그대로입니다.
- 앞선 여섯 건과 관련된 변경도 읽었습니다. `test_blind_repeat`의 검사자는 대기 수를 받지 않고 관리자는 1을 확인합니다. 증거 재집계는 새 프로세스처럼 원장 준비 상태만 비웁니다. 승인 후 설정 변경은 저장된 후속 작업과 오류 로그까지 확인합니다. 동시 요청 시험은 같은 단계의 현재 인수를 사용합니다. 빈 원장은 만들지 않는다고 검사합니다. 단축키 시험은 위 8과 같습니다. 실제 모델을 쓴 반복 검사에서는 첫 검사부터 모든 사진이 재검 또는 불합격임을 확인한 다음 두 번째도 같은 판정과 사유인지를 봅니다. 이상 탐지에서는 재검만 허용합니다. 두 경우 모두 기대가 더 엄격해졌습니다.
- 정산 뒤의 합격 답변은 화면처럼 덮어쓰기 인수 없이 보냅니다. 하루 합계 시험은 읽지 못한 기록이 없으면 `unreadable=[]`까지 비교합니다. 둘 다 기존 판정 검사를 유지합니다.

## 실행 기록

개발 서버에서는 `mvr`로 한 번에 한 파일씩 한 프로세스로 실행했습니다. 아래 A–D는 결과에 예상 실패를 표시하기 전 순서별 확인입니다. 포함하지 않은 항목은 선택 제외이며 건너뜀과 다릅니다. A–D에서 사용한 플러그인 제외 옵션은 `-p no:mv_free_apps`입니다.

| 실행 | 통과 | 예상 실패 | 실패 | 건너뜀 | 선택 제외 |
|---|---:|---:|---:|---:|---:|
| mvr 기존 재검토 파일 | 14 | 1 | 0 | 0 | 0 |
| mvr 새 파일 A | 6 | 0 | 3 | 0 | 0 |
| mvr 새 파일 B | 5 | 0 | 1 | 0 | 9 |
| mvr 새 파일 C | 2 | 0 | 9 | 0 | 15 |
| mvr 새 파일 D | 3 | 0 | 4 | 0 | 23 |
| mvr 새 파일 전체 | 16 | 14 | 0 | 0 | 0 |

최종 실행은 기본 플러그인으로 진행했습니다. 중대 9건에 시험 10개, 경미 3건에 시험 4개가 대응합니다. J2-3과 J2-4는 두 순서를 따로 검사합니다. 나머지 16개는 예상 실패 표시가 없습니다. `mvr`은 별도 실행 번호를 주지 않습니다. 개발 서버에서 시작한 pytest 여섯 번은 모두 종료됐고 `mvr --drop`으로 서버 작업 폴더도 정리했습니다.

### 순서별 확인에서 실패로 나온 시험

**mvr A**

- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_claim_with_no_time`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_no_actor_in_the_last_opinion`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_deleted_inspection_with_a_reject`

**mvr B**

- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_live_settings_that_are_not_an_object`

**mvr C**

- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_one_odd_claim_during_first_start`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_ledger_replaced_just_before_a_new_answer_is_saved`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_older_ledger_rewritten_in_place`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_a_number_in_place_of_the_evidence_flag`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_one_of_two_files_taken_before_the_change`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_file_visible_when_a_delayed_rename_lands`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_an_earlier_copy_with_unknown_folder_during_two_settings_changes`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_correction_for_a_lost_record_before_restart`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_change_the_setting_over_one_unknown_field_key`

**mvr D**

- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_ledger_replaced_just_before_a_new_answer_is_saved`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_one_field_assignment_that_is_not_an_object`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_a_notice_when_settings_become_an_array`
- `backend/tests/test_crosscheck_join_recheck_2_2026_12_23.py::test_older_ledger_rewritten_in_place`

C에서 `test_ledger_replaced_just_before_a_new_answer_is_saved`는 다른 스레드에서 만든 메모리 DB를 사용한 준비 오류였습니다. 같은 스레드에서 복원을 끝내고 요청 안에서는 파일 교체만 수행한 D의 결과가 J2-11입니다. C의 `test_one_of_two_files_taken_before_the_change`는 백그라운드 발송과 시험의 발송이 겹칠 수 있어 건수 차이를 판정하지 않았습니다. D에서 시험이 같은 발송기를 단독으로 실행하면 통과했습니다. 같은 파일 덮어쓰기 시험도 복원 중 백그라운드 조회가 끼지 않게 한 뒤 같은 결과를 확인했습니다. 나머지는 각 시험의 마지막 결과 비교에서 확인한 차이입니다.

### 호스팅 실행 범위

`mvg` 실행 `51306037603`은 32분 경과 시점에 진행 중이었습니다. 통과·실패·건너뜀·예상 실패 건수는 아직 모릅니다. CI만 남으면 보고하라는 지시에 따라 로컬에서 이 실행의 결과를 기다리던 프로세스만 종료했습니다. 호스팅 작업은 취소하지 않았습니다. 이 작업 폴더에서 `mvg last`로 결과를 확인할 수 있습니다.

`mvg pytest`에는 검토 대상 커밋 `3b8020416`의 다음 파일과 시험을 지정했습니다. 경로는 `backend/tests/` 기준입니다. 새 재현 시험은 개발 서버에서 별도로 실행했습니다.

- `test_settled_agreement_2026_12_23.py`, `test_one_project_stops_no_start_2026_12_23.py`, `test_unmatched_records_2026_12_23.py`, `test_unreadable_evidence_2026_12_23.py`
- `test_ledger_follows_2026_12_23.py`, `test_copy_folders_follow_2026_12_23.py`, `test_notice_follow_2026_12_23.py`, `test_record_recovery_2026_12_23.py`, `test_join_fixes_2026_12_23.py`, `test_assistant_settings_preview.py`
- `test_legacy_model_inputs.py::test_upgrade_holds_old_model_even_after_the_bad_photo_was_excluded`, `test_crosscheck_join_2026_12_23.py::test_raise_preview_after_a_move`, `test_one_verdict_at_every_exit.py::test_every_way_out_has_a_row`

### 확인하지 않은 범위

- 이 검토는 두 커밋 사이의 수정과 인접 순서에 한정했습니다. 백엔드 전체, 브라우저, 웹 빌드, 모델 학습, GPU, 실제 라인 장치, 대규모 처리 시간은 실행하지 않았습니다. 화면은 API 응답과 시험 코드를 기준으로 검토했습니다. 앞서 실패한 여덟 사례 중 1–3·6·8은 변경 내용을 읽었고 여기서 다시 실행하지 않았습니다. 이 컴퓨터에서 시험은 실행하지 않았습니다.
- 재시작은 직접 작성한 시험에서는 메모리 상태를 비우고 서버의 비교 절차를 다시 호출했습니다. 실제 프로세스를 강제로 종료하거나 실제 외부 저장소를 영구 중단하지 않았습니다. 폴더 지연은 호출 제한보다 길게 기다리게 한 뒤 해제했습니다. 알림은 전송 함수에 시험용 수신기를 연결해 관찰했습니다. 외부로 전송하지 않았습니다.
