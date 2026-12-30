# 라인 합격 차단과 PLC 신호 순서 변경 · 2026-12-22

**이 버전은 라인에 불합격과 재검만 내보냅니다. 카메라와 사진 파일 방식 어느 것도 PLC에 합격을 내지 않습니다.** 모델의 합격은 사유 `capture_unproven`의 재검입니다. 사진이 바로 그 트리거의 부품을 촬영한 것인지 증명하는 연결이 없기 때문입니다.

[교차 점검](crosscheck-line-2026-12-22.md)의 X1~X16, X22, X23을 고쳤습니다. X17~X21은 검사 서버 쪽 작업이며 이 변경에 들어 있지 않습니다.

모든 결론은 모의 카메라, 모의 PLC, 루프백 통신에 근거합니다. 실물 카메라와 PLC에서는 확인하지 않았습니다.

## 업데이트할 때 알아야 할 것

- **PLC 프로그램을 함께 바꿔야 합니다.** 명령은 2워드에서 9워드로, 상태는 13워드에서 18워드로 늘었고 기본 주소가 바뀌었습니다. 새 명령 워드 7과 8은 받은 결과와 프로그램 번호입니다. 이전 PLC 프로그램으로는 검사가 시작되지 않고 PLC의 부품 타이머가 재검을 정합니다.
- 바뀐 주소와 교체 순서는 설명서의 [이전 버전에서 바뀐 주소](../manual/line-connection.md#62-방식별-주소)와 [설치 담당자가 확인할 것](../manual/line-connection.md#업데이트할-때-설치-담당자가-확인할-것)에 있습니다.
- 시운전 점검 연결의 읽기 영역은 18워드에서 24워드로 늘었습니다([라인 시운전 기록](../manual/commissioning.md)). 요청 2워드의 주소는 그대로입니다.
- 이전 버전에서 한글이나 공백이 든 이름 때문에 검사되지 못하고 `unattributed/`에 남아 있던 사진은 언제 찍었는지 이름에 적혀 있지 않으므로 업데이트한 뒤 `held/`로 옮기고 자동으로 검사하지 않습니다. 점검 명령이 장수를 알립니다. 사람이 확인하십시오.
- 합격 부품이 모두 재검으로 쌓입니다. 재검 인력과 자리를 준비해야 합니다.

## 사진을 받는 방법별 합격 가능 여부

| 방법 | PLC 합격 | 근거 |
|---|---|---|
| GenICam 하드웨어 트리거 | 없음 | 도착 시각과 카메라 시각은 일정한 지연을 구별하지 못함(X1) |
| GenICam 소프트웨어 트리거 | 없음 | 재시작 앞뒤의 응답을 구별하지 못함(X2) |
| GenICam, RTSP, ONVIF, UVC 자유 촬영 | 없음 | `settle_s`는 사람이 적은 값이며 측정값이 아님(X5). 수집기는 연결마다 지연의 상한을 구해 등록 전 사진을 막지만(R11) 카메라나 중계 서버 안의 지연은 알 수 없음 |
| `image` 사진 파일 | 없음 | 파일 시각은 촬영 시각이 아님(X4) |
| 부품 코드를 함께 읽는 경우 | 없음 | 코드가 맞아도 새로 촬영한 사진이라는 증거는 아님 |
| 같은 요청의 재전송, 시운전 | 없음 | 위와 같은 한 곳에서 낮춤 |
| SDK(Python, .NET, C++)로 서버를 직접 부르는 프로그램 | 게이트웨이 밖 | 응답에 합격이 올 수 있음. 설명서 6.4절에 PLC 신호로 쓰지 말라고 적음 |

## 교차 점검 항목별 결과

"합격 차단으로 닫힘"은 새 PLC 합격이 나갈 수 없다는 뜻입니다. 원인이 남아 있으면 오른쪽 칸에 적었습니다. `CC`는 `test_crosscheck_line_2026_12_22.py`, `HS`는 `test_handshake.py`, `NP`는 `test_no_pass.py`, `PL`은 `test_no_photo_lost.py`입니다.

| 번호 | 바뀐 동작 | 시험 | 남는 것 |
|---|---|---|---|
| X1 | 합격 차단으로 닫힘. 앞 부품의 노출임을 알 수 있는 사진은 따로 두고 부품 번호 없이 검사 | CC `test_hardware_photo_of_closed_part`, `test_hardware_previous_exposure_passes_an_unphotographed_part`, PL `test_a_photo_no_part_can_claim_is_inspected_and_its_reject_is_told` | 지연이 일정하게 밀린 사진은 다른 부품의 불합격이나 재검으로 기록될 수 있음 |
| X2 | 합격 차단으로 닫힘. 등록 이전 사진은 응답으로 세지 않음 | CC `test_software_restart_during_exposure`, `test_software_old_frame_while_waiting` | X1과 같음 |
| X3 | 표시를 남기지 못하면 첫 사진도 승인하지 않음 | CC `test_duplicate_before_marker_lock` | 부품을 닫은 뒤 온 두 번째 사진은 그 부품의 결과를 바꾸지 않고 따로 검사됨 |
| X4 | 합격 차단으로 닫힘. 등록 때 이미 있던 파일은 그 부품에 쓰지 않음 | CC `test_reused_number_file_after_registration`, `test_file_rule_preserved_and_coarse_timestamps` | 등록 뒤 복사된 옛 사진은 구별하지 못함 |
| X5 | 합격 차단으로 닫힘. 코드 카메라를 포함해 자유 촬영에는 `settle_s`가 필수 | CC `test_free_camera_pass`, `test_free_requires_settle`, `test_doctor_free_code_camera_without_settle` | X1과 같음 |
| X6 | 기한이 지나면 상태에서 합격이 사라짐. PLC가 받은 결과를 알린 것만 전달로 셈 | CC `test_first_plc_read_after_deadline`, HS `test_only_the_received_result_says_what_the_plc_took` | 연결이 끊긴 동안은 미확인. 연결이 돌아오면 PLC가 유지한 값을 읽어 정함 |
| X7 | 세션과 발생 번호의 짝이 트리거. 여러 워드는 시작·완료 표시 사이에 게시 | CC `test_delayed_pass_after_both_restart`, `test_3_5_3_between_gateway_reads`, HS `test_only_a_new_occurrence_starts_a_part`, `test_a_reader_never_returns_a_mixture_of_two_commands`, `test_a_status_block_is_whole_or_its_marks_differ` | 세션이 정전 유지되지 않으면 성립하지 않음. 65,535세션 뒤에는 번호가 되풀이됨 |
| X8 | 예제의 `Eject`는 결과를 받은 스캔에서만 재검이 아님 | CC `test_ladder_scan_immediately_after_handoff` | 없음 |
| X9 | PLC가 단계 3을 쓰지 않은 결과는 전달로 세지 않음 | CC `test_unread_pass_when_plc_moves_on` | 없음 |
| X10 | 받은 불합격은 사진 두 장, 기한 초과, 마감 실패, PLC 쓰기 실패 뒤에도 판정과 결정 ID를 유지 | CC `test_preserve_reject_on_failed_handoff`, PL `test_a_reject_survives_a_fault_after_the_answer`, HS `test_a_late_reject_is_delivered_for_its_own_occurrence_only`, `test_a_reject_is_written_again_after_a_lost_connection` | PLC가 요청을 내린 뒤 온 불합격은 MQTT와 기록에만 남음 |
| X11 | 판정 없는 부품에서는 모델 정보도 비움 | CC `test_status_after_repeated_number` | 없음 |
| X12 | Python SDK가 이름으로 지정한 모델과 다른 모델의 응답을 재검으로 바꿈 | CC `test_wrong_model_echo` | .NET 라이브러리와 C++ 예제에는 이 확인이 없음 |
| X13 | 통지와 등록 해제가 같은 코드를 씀 | CC `test_code_between_notice_and_release` | 없음 |
| X14 | 수신처를 바꾸거나 비정상 종료한 뒤에도 누락 수를 유지 | CC `test_change_recipient_with_loss`, `test_change_recipient_equal_pending_count` | 디스크 고장으로 누락 기록도 쓰지 못하면 로그에만 남음 |
| X15 | 보내지 않은 합격과 그 정정이 함께 있으면 정정만 보냄 | CC `test_reconnect_with_withdrawn_pass`, NP `test_stored_passes_are_set_aside_and_the_rejects_beside_them_are_sent` | 이미 보낸 합격은 바뀌지 않음 |
| X16 | 제한 시간이 호출 전체에 적용됨 | CC `test_response_in_two_chunks` | .NET과 C++는 재시도마다 제한 시간을 새로 셈 |
| X22 | 서버가 받지 않은 유일한 사진은 `keep_frames`와 관계없이 보관하고 나중에 검사 | CC `test_server_unreachable_no_retained_evidence`, PL `test_a_photo_the_server_never_got_is_kept_and_inspected_later`, `test_a_crash_while_the_server_judges_leaves_the_photo_for_the_next_run` | 서버가 오래 끊기면 폴더가 커짐. 점검 명령이 수를 알림 |
| X23 | PLC가 포기한 부품은 정상 요청으로 보내지 않음. 이미 저장된 합격은 전달하지 못했다고 서버에 알림 | CC `test_closed_while_frame_read_is_pending`, PL `test_a_pass_that_was_not_delivered_is_reported_until_the_server_confirms` | 받는 경로가 없는 이전 서버에서는 기록에 합격이 남음. 게이트웨이가 계속 알리고 점검 명령이 수를 표시 |

업데이트 전후의 전환은 다음과 같이 확인했습니다.

- PLC에 남은 이전 상태 워드와 상태 파일의 이전 마지막 결과: NP `test_the_product_answers_reject_or_recheck_on_every_protocol`(8개 방식).
- 저장된 MQTT 합격: NP `test_stored_passes_are_set_aside_and_the_rejects_beside_them_are_sent`.
- 이전 PLC 프로그램: NP `test_a_plc_program_of_the_version_before_never_starts_a_part`.
- 시운전: `test_commission.py`의 방식별 시험이 PLC가 결과 1을 한 번도 읽지 않았음을 확인합니다.

## 받은 결과와 프로그램 번호

라인 합격 설계의 교차 점검(`crosscheck-line-pass-design-2026-12-22.md`) D1과 마지막 표 20~22행을 기준으로 만들었습니다. 규칙은 [설명서 6.1절](../manual/line-connection.md#61-한-사이클)에 있습니다. `RR`은 `test_received_result.py`입니다.

| 규칙 | 시험(`RR`) |
|---|---|
| 부품 번호, 세션, 발생 번호, 프로그램 번호가 모두 같은 단계 3만 증거. 나머지는 미확인 | `test_everything_else_is_unknown`, `test_a_change_without_marks_and_a_dead_plc_say_nothing_yet` |
| 받은 결과는 그 발생에서 PLC가 정할 수 있었던 결과와 비교 | `test_what_the_plc_may_have_chosen`, `test_a_wrong_received_result_is_kept_and_the_answers_go_on` |
| 20행: 기한이 지난 뒤나 단절 뒤에 읽어도 PLC가 받은 값을 그대로 기록 | `test_what_was_taken_before_the_deadline_is_read_after_it`, `test_a_new_session_reports_nothing_and_an_earlier_reply_stays` |
| 21행: 어느 순간에 게이트웨이를 다시 시작해도 PLC가 유지한 값을 읽거나 미확인으로 둠 | `test_a_restart_at_any_point_reads_the_plc_or_leaves_it_open` |
| 22행: 저장한 기록은 바뀌지 않음 | `test_a_stored_reply_is_never_replaced` |
| **PLC의 발생 번호가 든 대기는 저장했다는 뜻뿐** | `test_waiting_carries_the_occurrence_only_when_the_outcome_is_stored`, `test_no_waiting_and_no_next_part_before_the_receipt_is_stored` |
| 규칙을 지키는 PLC는 끝없이 기다리지 않음. 게이트웨이가 모르는 부품의 받은 결과도 저장하고 답함 | `test_a_held_result_without_an_open_part_is_stored_and_released`, `test_a_plc_that_holds_nonsense_is_not_released` |
| 설명서의 PLC 예제가 같은 규칙을 지킴 | `test_the_ladder_of_the_manual_goes_on_only_after_stored` |
| 프로그램 번호가 바뀌면 PLC가 부품을 재검으로 끝내고 새 세션을 시작. 시험 번호에는 스위치와 투입 차단이 모두 필요 | `test_the_ladder_ends_the_part_when_its_program_number_changes`, `test_the_test_number_needs_the_switch_and_the_cut_infeed` |
| 차이는 종류마다 한 번, 확인할 때까지 서버에 알림 | `test_the_manager_is_told_once_per_kind_until_somebody_acknowledges`, `test_a_commissioning_run_tells_nobody` |

서버에 알리는 경로는 `POST /api/v2/projects/{프로젝트}/line-answers/received-different`이며 **서버에는 아직 없습니다.** 항목은 `requestKey`, `decisionId`, `part`, `session`, `occurrence`, `program`, `written`(배열), `received`, `kind`(`as_pass` 또는 `other`), `at`, `message`입니다. 서버는 기록을 바꾸지 않고 라인 키의 관리자에게 알리기만 하면 됩니다. 404이면 게이트웨이가 1분마다 다시 보내고 점검 명령이 알리지 못했다고 표시합니다.

**표시가 먼저, 완료 표시가 마지막에 보이는가**는 방식마다 다릅니다.

| 방식 | 게이트웨이가 확인할 수 있는가 |
|---|---|
| `modbus-client`, `melsec-3e`, `melsec-3e-ascii`, `xgt-fenet`, `ethernet-ip` | 예. 게이트웨이가 PLC 메모리를 세 번 읽어 앞뒤 표시를 비교합니다. PLC 프로그램이 시작 표시, 내용, 완료 표시 순서로 쓴다는 조건입니다 |
| `modbus-server`, `opcua-server`, `ethernet-ip-io` | 아니요. PLC가 보내므로 나누어 보내면 워드 7, 8이 표시보다 늦을 수 있습니다. 9워드를 한 번에 보내는 일관된 블록 전송이 필요하며, 할 수 없으면 이 방식을 쓰지 마십시오. 늦게 온 값은 0으로 보여 미확인이 됩니다(`test_a_received_result_that_arrives_after_its_marks_is_unknown_not_a_result`) |

`test_the_two_words_are_never_seen_before_their_marks`는 여덟 방식의 모의 PLC에서 워드를 하나씩 나누어 쓰며 확인합니다. 실물 PLC의 전송 순서는 확인하지 않았습니다.

만들지 않은 것: 라인별 승인, 부품 도중 번호가 바뀔 때 새 합격을 막는 일, 세션 번호를 다 쓴 뒤의 재승인, 전체 인수 시험. 합격을 내보내는 판에 속합니다.

## 현장 근거, 학습, 기준값

판정 기록의 `capture` 항목은 값이 `unproven` 하나이고, 없으면 보낸 쪽이 아무 말도 하지 않은 것입니다. 불합격과 재검 기록에 모두 남습니다. 이 사진은 다른 부품의 것일 수 있습니다. **부품에 관한 사실**이므로 목록과 건수를 포함한 어디에서도 합격이 아닙니다. 사람이 합격으로 확정해도 같습니다. 그 판정은 의견으로 남고 기록은 재검(`capture_unproven`)입니다. 사람의 불합격은 그대로 불합격입니다. 이 판정 규칙은 서버의 판정 함수에 들어가며, 이 브랜치에는 그 코드가 없습니다. 다른 코드는 `field_evidence.capture_unproven(기록)`으로 읽습니다.

| 쓰는 곳 | `capture`가 있는 기록 |
|---|---|
| 현장 근거(`field_evidence.py`) | 확인한 양품, 잡아낸 불량, 표본 확인의 유리한 수에서 뺌. 같은 부품 번호의 다른 사진이 증명됐더라도 그 묶음은 넣지 않음. 모델이 합격으로 보았을 사진에서 사람이 불량을 확인하면 놓친 불량으로 세고 알림 |
| 기준값 맞추기(`calibration.confirmed_rows`) | 모델이 양품으로 본 불량만 사용. 합격 기준을 올릴 수만 있음. 사람이 양품으로 확인한 것은 같은 사진의 이전 불량 판정을 바꾸지 않음 |
| 자동 불합격 중지 판단(`calibration.sampled_rejects`) | 세지 않음. 라인 요청에는 모두 `capture`가 붙으므로 이 버전에서는 **라인 사진만으로 자동 불합격이 중지되지 않음**. 과한 불합격은 사람이 확인해야 함 |
| 학습 후보와 고정 평가 사진(`field_learning.record`) | HTTP 409 `capture_unproven`으로 거절 |
| 사람 판정의 이어받기(`carried.py`) | 라인 기록의 판정은 원래 다른 사진으로 이어지지 않음. 시험으로 고정 |

현장 근거를 세는 규칙 두 가지도 고쳤습니다. 라인, 폴더, 실시간 검사에 모두 해당합니다.

- **사진 사이의 연결을 먼저 계산하고 셀 답을 나중에 고릅니다.** 이전에는 답이 없는 자동 불합격을 연결 전에 빼서, 그 사진이 잇던 한 부품을 두 번 세었습니다(`test_field_evidence.py::test_a_reject_nobody_answered_still_ties_the_parts_it_links`). 답이 없는 사진이 새 연결을 만들어도 다시 셉니다.
- **사람의 확인을 기다리는 합격 후보는 표본 안팎과 관계없이 뒤의 적중을 보류시키고, 불량으로 확인되면 놓친 불량입니다.** 자동 합격이 열렸다가 다시 보류된 뒤에는 이런 후보가 표본 밖으로 남아 있을 수 있습니다. 이전에는 이 후보가 기다리는 동안에도 적중이 97개에 이르면 자동 합격이 열렸습니다(`test_a_pass_candidate_that_waits_holds_later_catches_whatever_its_sampling_state`, `test_a_held_pass_candidate_confirmed_as_a_defect_is_a_miss_whatever_its_sampling_state`). 자동 합격으로 이미 나간 사진에서 찾은 불량은 이전과 같이 `observedPassMiss`로 자동 합격을 중지합니다.

이전 규칙으로 저장한 수는 서버를 업데이트할 때 한 번 다시 셉니다. 그 결과 자동 합격이 닫히는 프로젝트가 있을 수 있으며 관리자 화면에 수가 표시됩니다.

시험은 `backend/tests/test_line_capture_evidence.py`입니다. `capture`를 기록에 남기는 코드는 검사 서버 쪽 작업에 있습니다. 병합하기 전에는 이 규칙이 적용될 기록이 없습니다. 평가표를 만드는 기능이 병합되면 같은 함수로 제외해야 합니다.

## 사유 코드의 종류

촬영이 잘못된 것과 응답이 불확실한 것은 한 코드로 쓰지 않습니다. 이전에는 사진이 오지 않은 부품과 응답이 늦은 부품이 모두 `deadline`이었습니다. 이제 앞의 것은 서버와 같은 이름인 `no_photo`입니다. PLC 오류 워드는 둘 다 3입니다.

| 종류 | 코드 |
|---|---|
| 이 버전의 제한 | `line_pass_not_released`(서버가 붙임. 라인 경로에서 합격을 내보내지 않음) |
| 부품과 사진에 관한 사실 | `capture_unproven`, `no_photo`, `second_frame`, `camera_clock_unverified`, `code_unreadable`, `code_conflict`, `code_configuration`, `image_unavailable`, `unattributed_photo` |
| 응답을 믿을 수 없음 | `deadline`, `server_unavailable`, `invalid_response`, `answer_incomplete`, `answer_unconfirmed`, `part_unverified`, `model_unverified`, `commissioning_unconfirmed`, `http_숫자` |
| 요청하지 않았거나 전달하지 못함 | `withdrawn`, `not_armed`, `plc_unconfirmed`, `plc_sync` |
| 게이트웨이 내부 | `inspection_error`, `invalid_filename` |

서버가 200으로 답하면서 붙인 사유는 그대로 전달합니다. 409는 요청 자체가 잘못됐다는 뜻이므로 `http_409` 재검이고 다시 보내지 않습니다. 이 표에는 나중에 생긴 중지(변화 감지 보류, 운영 모델 교체 등)가 없습니다. 중지는 서버가 판단합니다.

`capture_unproven`은 모델의 합격을 낮췄을 때만 붙습니다. 이전에는 게이트웨이가 모델의 재검과 불합격에도 이 사유를 맨 앞에 붙여, 시운전이 모델이 재검으로 판정한 부품을 합격 기준 부품으로 인정할 수 있었습니다. 시험은 `test_no_pass.py::test_only_a_lowered_pass_says_so`와 `test_commission.py::test_a_good_reference_part_is_a_recheck_whatever_the_camera`입니다.

## 시운전에서 PLC가 받는 값

시운전도 운영과 같은 게이트웨이와 같은 상태 워드를 씁니다. 합격(1)은 받지 않습니다. 시운전만의 합격 값이나 강제 출력은 없습니다.

| PLC가 받는 값 | 누가 정하는가 | 서버의 실제 응답 |
|---|---|---|
| 불합격(2), 결정 ID | 서버의 불합격 | 필요 |
| 재검(3), 오류 0, 결정 ID | 서버의 재검. 모델의 합격도 여기에 해당 | 필요 |
| 재검(3), 오류 3·4·5, 결정 ID 0 | 게이트웨이. 기한 초과, 사진 두 장, 대기하지 않은 트리거 등 | 필요 없음 |
| 준비 안 됨, 검사 중 | 게이트웨이. 하트비트 정지와 재시작 시험 | 필요 없음 |

서버의 판정은 시운전 실행 번호가 붙은 기록으로만 남아 운영 기록, 건수, 재검 목록에 들어가지 않고, 알림은 시운전 주제로만 나갑니다. 게이트웨이가 정한 값에는 결정 ID가 없어 서버 기록이 없습니다. PLC가 1을 한 번이라도 읽으면 점검 프로그램(`commission.st`)의 표시가 남아 시운전이 실패합니다.

## 합격 앞의 검사

이 버전은 합격을 쓰지 않지만 검사는 그 자리에 있습니다. 부품 번호, 모델 번호, 판정 기준이 모두 있어야 합니다. MQTT 알림이 요구하던 것과 같습니다. 서버가 합격으로 저장했는데 게이트웨이가 재검으로 바꾼 것은 이유와 관계없이 전달하지 못했다고 서버에 알립니다. 이전에는 SDK가 바꾼 경우(기한, 부품 번호, 모델) 가운데 일부를 알리지 않고 다음 시작 때에야 알렸습니다. MQTT에는 PLC가 받은 합격만 나가므로 MQTT 전송 실패는 전달 실패로 알리지 않습니다.

## 이전에 만든 것 가운데 없앤 것

- 요청 항목 `lineHold`와 사유 `free_run_camera`, `camera_trigger_unknown`, `photo_time_unconfirmed`, 서버의 해당 코드와 시험(`backend/tests/test_line_hold.py`). `capture=unproven` 한 항목이 대신합니다.
- 촬영 방식별 합격 예외와 파일 시각으로 합격을 허용하던 규칙.
- 서버가 답하지 않은 사진을 옮기던 `discarded/` 폴더. 이전 버전이 남긴 폴더는 지우지 않습니다.

## 다시 쓴 시험

합격 쓰기 경로의 나머지 조건(기한, 준비 확인, 다른 부품)은 촬영 증거를 대신하는 시험용 게이트웨이(`integrations/tests/proven_gateway.py`)로 계속 시험합니다. 제품은 이 파일을 불러오지 않습니다.

| 시험 | 이전에 지키던 것 | 지금 지키는 것 |
|---|---|---|
| `test_review_claude_line_2026_12_22.py`의 파일 시각 시험들 → `test_a_photo_file_never_passes_a_part` | 등록 뒤에 만든 파일만 합격 | 파일 시각과 관계없이 합격 없음, 불합격은 유지 |
| 같은 파일 `test_photo_path_mode_reuses_an_old_photo` | 옛 파일은 재검, 새 파일은 합격 | 옛 파일은 부품에 쓰지 않고 따로 검사, 새 파일도 합격 없음 |
| 같은 파일의 PLC 예제 시험들 | 시험 안에 옮겨 적은 예제 해석기로 확인 | 설명서의 ST를 그대로 실행(`iec.py`) |
| `test_part_code.py`의 합격 시험들, `test_faults.py`, `test_opcua_security.py`, `test_protocols.py`, `test_families.py`, `test_implicit.py`, `test_client.py`, `test_soak.py`의 코드 시험 | 제품 게이트웨이가 맞는 부품에 합격을 씀 | 시험용 증거가 있을 때만 같은 조건을 확인. `test_a_read_code_alone_is_no_pass`를 추가해 코드만으로는 합격이 없음을 확인 |
| `test_mqtt_output.py`, `test_review_mqtt_code_2026_12_19.py`의 합격 시험들 | 합격 뒤 멈추면 정정을 보냄 | 시험용 증거로 같은 것을 확인. 비정상 종료 뒤 저장된 합격은 재검으로 보냄 |
| `test_commission.py`의 방식별 시험 | 합격 기준 부품이 PLC에서 1 | 같은 부품이 재검이고 첫 사유가 `capture_unproven`. PLC 쪽은 제공하는 `commission.st`를 그대로 실행 |
| `test_doctor.py`의 카메라 항목 | 트리거 카메라는 통과 | 모든 카메라가 경고 |
| `test_soak.py::test_soak` | PLC 결과가 서버 판정과 같음 | 서버 판정이 합격이면 PLC는 재검, 나머지는 같음 |
| `test_measure.py`, `install_smoke.py`, `systemd_check.py`, `test_rtsp.py` | 합격이 합격으로 나옴(`test_rtsp.py`는 `free_run_camera` 재검) | 합격은 `capture_unproven` 재검, 불합격은 불합격. 결정 ID를 부품마다 대조 |
| `test_gige.py::test_camera_restart_mid_part_never_attaches_an_old_frame`, `::test_whole_line_with_the_real_collector` | 카메라를 연 뒤 첫 사진도 그 부품의 사진. 합격 20건 | 첫 사진은 부품 없이 따로 검사하고 그다음 부품부터 사진이 붙음. 다시 연결한 뒤에도 같음. 합격 없음, 결정 ID는 부품마다 대조. 시험용 카메라는 바쁜 컴퓨터에서 사진을 잃으므로 어느 부품이 사진을 받지 못했는지는 수집기 기록과 하나씩 맞춤 |
| `test_client.py::test_a_pass_is_returned_only_for_the_part_the_server_names` | 부품 번호가 맞는 합격만 사용 | 그대로이고, 모델 번호와 판정 기준이 없는 합격도 재검 |
| `test_faults.py::test_two_frames_for_one_part_is_recheck` | 같은 부품의 두 번째 사진은 재검 | 그대로. 시험용 카메라가 `taken/`도 보도록 고침. 두 번째 사진을 같은 이름으로 쓰는 프로그램도 게이트웨이가 직접 거름(`test_no_pass.py::test_a_second_photo_under_the_same_name_is_a_second_frame`) |
| `test_handshake.py::test_a_result_counts_as_delivered_only_when_the_plc_took_it` → `test_only_the_received_result_says_what_the_plc_took` | 응답 없음, 다음 부품, 재시작, 기한 초과를 전달하지 못한 것으로 기록 | 같은 경우를 미확인으로 기록하고 서버에 알리지 않음. 받은 결과가 있을 때만 전달 또는 미전달 |
| `test_handshake.py::test_only_a_new_occurrence_starts_a_part` | 단계 3 뒤의 대기는 오류 0 | 받은 결과를 함께 써야 오류 0과 자신의 발생 번호로 대기 |
| `test_crosscheck_line_2026_12_22.py::test_ladder_scan_immediately_after_handoff` | 결과를 넘긴 스캔 뒤 부품 번호가 0, 배출은 재검 | 부품 번호와 단계 3을 유지. **배출이 재검이라는 단언은 그대로** |
| `test_review_claude_line_2026_12_22.py::test_sample_ladder_starts_every_part_as_a_recheck` | 예제 문장 `Eject := 1` | 예제 문장 `Decided := 1`과 `Eject := Decided`. 실행 결과의 단언은 그대로 |
| `test_crosscheck_line_2026_12_22.py`(교차 점검자 시험) | 예상 실패 표시 24개 | 표시를 지움. 상태 워드 수를 상수로 바꾸고, X4의 빠른 카메라 시계 사례는 사진 없음(기한 초과)도 재검으로 셈. 나머지 단언은 그대로 |
| `test_no_photo_lost.py::test_a_server_without_the_call_is_not_flooded_and_one_refusal_holds_up_nobody` | 409로 거절된 보고 하나는 계속 기다리고 나머지는 전달 | 나머지는 그대로 전달. 거절된 보고는 한 번만 보내고 따로 둠 |
| `test_no_photo_lost.py`의 요청 키 단언, `test_no_pass.py::test_a_count_nobody_took_is_not_zero` | 키가 `apart-`와 파일 이름 | 키가 `apart-`와 해시. 상태 파일의 새 항목도 비교 |
| `backend/tests/test_crosscheck_verdict_second_2026_12_19.py::test_new_key_does_not_reset_line_review[reject]` | 예상 실패(X18). 라인 불합격 뒤 같은 사진을 새 키로 보내면 자동 합격 | 예상 실패 표시만 지움. 확인된 놓친 불량이 자동 합격을 보류하므로 재검(`pass_candidate_held`). `[undo]`는 여전히 예상 실패 |
| `web/src/screens/help/manual.test.ts`의 설치 절과 모의 장치 시험 | 옛 제목(`PLC 주소표`)과 옛 RTSP 시험 이름 | 새 제목과 새 이름. 단언은 그대로 |

## 서버가 받지 않는 사진과 보고

보안 점검에서 나온 문제입니다. 부품 번호 없이 보내는 사진의 요청 키를 파일 이름으로 만들어, 한글이나 공백이 든 이름은 서버가 매번 거절했고 게이트웨이는 5초마다 끝없이 다시 보냈습니다. 그 사진은 검사되지 않았고 어디에도 표시되지 않았습니다.

| 규칙 | 시험(`test_no_photo_lost.py`, 첫 행은 `test_review_security_third_rc_line_1_2026_12_22.py`도) |
|---|---|
| 요청 키는 파일 이름과 내용의 해시. 같은 파일은 언제나 같은 키 | `test_any_file_name_gives_a_key_the_server_takes`, `test_a_photo_named_as_long_as_a_folder_can_hold_stops_nothing` |
| 같은 이름으로 다시 저장한 사진은 다른 키이므로 이전 사진의 답을 받지 않음. 기다리는 사진을 덮어쓰지 않음 | `test_a_new_photo_under_a_used_name_never_gets_the_earlier_answer`, `test_a_waiting_photo_is_never_overwritten_by_one_of_the_same_name` |
| 내용 때문에 거절된 것은 한 번만 보내고, 세고, 사유를 보이고, 사람이 다시 보냄. 재시작해도 같음 | `test_a_refused_photo_is_put_aside_counted_and_sent_again_by_hand`, `test_a_refused_report_is_put_aside_and_sent_again_by_hand` |
| 키가 거절되면 모두 멈추고 사진은 옮기지 않음. 그 부품은 재검 | `test_a_refused_key_stops_the_sending_and_moves_no_photo`, `test_a_part_whose_key_is_refused_gets_no_pass_and_says_so_at_once` |
| 프로젝트 상태 때문인 409는 간격을 늘리며 다시 보냄 | `test_a_state_of_the_project_puts_no_photo_aside` |
| 운영 사진과 시운전 사진은 섞이지 않음. 사진 이름이 찍은 때의 구분을 지니고, 시운전을 시작할 때 기다리던 운영 사진은 `unattributed/`에서 기다렸다가 운영으로 돌아온 뒤 검사. 구분을 알 수 없는 사진은 `held/`에서 사람을 기다림 | `test_photos_of_production_and_of_a_commissioning_run_never_mix`, `test_photos_the_camera_software_left_belong_to_the_run_before` |
| 따로 보내는 사진은 3초에 한 장 이하 | `test_photos_that_fail_leave_the_requests_of_the_minute_to_the_parts` |

## 서버 기록 없이 끝나는 사진

라인에는 재검이 나가고 MQTT 알림에는 남습니다. 서버 결정 기록에는 남지 않습니다.

- 수집기가 풀지 못한 카메라 사진.
- 서버가 거절한 사진(HTTP 422 등). 사진은 `unattributed/`에 남고 점검 명령이 건수와 사유를 실패로 표시합니다. 서버가 판정할 수 없는 사진을 기록하도록 바뀌면 줄어듭니다.
- 시운전이 끝날 때까지 차례가 오지 않은 시운전 사진(어느 시험의 것인지 확인되지 않은 것). `inspected/`로 옮기고 게이트웨이 로그에 장수를 남깁니다. 양산 투입이 끊긴 상태의 시험 부품 사진입니다.
- `image` 방식에서 비어 있거나 32 MiB를 넘는 파일.
- 요청하지 않았는데 코드 카메라가 보낸 사진.
- 잠겼거나 읽을 수 없는 스풀 파일. 파일은 남아 있고 다음 순회에 다시 시도합니다.

## 알려진 한계

약속이 아니라 이 버전에서 지키지 못하는 것입니다.

- 지연이 일정하게 밀린 카메라에서는 불합격이 다른 부품에 붙을 수 있습니다. 합격은 나가지 않지만 불량 부품이 재검으로, 양품이 불합격으로 갈 수 있습니다.
- 서버에 요청한 뒤 답을 받기 전에 게이트웨이가 비정상 종료하면, 서버에 저장된 합격이 있었는지 게이트웨이는 알 수 없습니다. `capture`를 아는 서버는 합격을 저장하지 않으므로 이전 서버에서만 해당합니다.
- PLC가 결과를 받은 순간 연결이 끊기면 MQTT에는 먼저 재검이 나갑니다. 연결이 돌아와 PLC가 받은 값을 읽으면 정정하지만, 게이트웨이를 다시 시작한 뒤에는 정정하지 않습니다. 합격이 없는 이 버전에는 해당하는 부품이 없습니다.
- 받은 결과는 PLC 프로그램이 적은 값입니다. 배출기의 실제 움직임은 확인하지 않습니다.
- 규칙과 달리 결과 없이 단계 0으로 돌아간 PLC에는 저장 확인이 가지 않습니다. 0이나 3보다 큰 받은 결과를 유지하는 PLC도 같으며, PLC를 다시 시작하거나 값을 고쳐야 다음 부품으로 갑니다.
- `receipts.sqlite3`가 없는 상태에서 PLC가 유지하던 받은 결과는 저장하지만, 보낸 값을 모르므로 합격(1)만 잘못으로 가려냅니다.
- 세션 번호는 65,535번 뒤 되풀이됩니다. PLC가 `Session`을 정전 유지하지 않으면 재시작 앞뒤를 구별하지 못합니다.
- 시작·완료 표시는 PLC와 통신 장치가 쓴 순서대로 보인다는 조건에서 성립합니다. 실물 PLC에서 확인해야 합니다.
- MELSEC의 `R`과 `ZR`은 파일 레지스터 블록 0을 가정하고 겹침을 검사합니다.
- 감시 폴더 사본(`mirror_folder`)은 PLC 순환 밖입니다. 그 폴더의 판정은 PLC에 전달되지 않습니다.
- 새 신호 순서와 저장 확인에 드는 디스크 쓰기의 처리 시간은 재지 않았습니다. 설명서 10절의 표는 이전 순서의 값입니다.

## 설명서에서 고친 문장

아래 문장은 위의 방법별 표보다 많은 것을 약속하고 있었습니다.

| 위치 | 이전 문장의 뜻 |
|---|---|
| `line-connection.md` 첫머리 | 운영 모델이 그 부품의 사진을 합격으로 판정했을 때만 PLC에 합격이 나감 |
| 같은 문서 1절과 표의 합격 칸 | 하드웨어·소프트웨어 트리거 카메라는 자동 합격 |
| 같은 문서 3절 `camera.trigger`와 자유 촬영 설명 | 자동 합격이 필요하면 트리거 카메라를 쓰라는 안내 |
| 같은 문서 4절 `image` | 등록 뒤에 저장한 파일이면 합격 |
| 같은 문서 6.1절 상태 워드와 순환 4단계, 기한 설명 | 결과 1이면 합격으로 배출. 합격은 기한 전에 확인된 것만 |
| 같은 문서 7.2절 `camera`, 8절 점검 항목 | 트리거 카메라는 통과, 합격 부품은 합격 |
| `commissioning.md` | 시운전 중 실제 합격 신호가 나옴. 자유 촬영만 재검 |
| `README.md`, `integrations/README.md`, `line-gateway.md` | 트리거 카메라는 라인에서 자동 합격 |
| `line-connection.md` 6.4절 | 합격을 더는 내줄 수 없는 재전송은 HTTP 409. 사람이 합격으로 확정하면 라인 기록도 합격 |
| 점검 명령의 카메라 안내 | 자동 합격이 필요하면 소프트웨어 트리거로 바꾸라는 안내 |
