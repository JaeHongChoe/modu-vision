# 라인 합격 차단과 PLC 신호 순서 변경 · 2026-12-22

**이 버전은 라인에 불합격과 재검만 내보냅니다. 카메라와 사진 파일 방식 어느 것도 PLC에 합격을 내지 않습니다.** 모델의 합격은 사유 `capture_unproven`의 재검입니다. 사진이 바로 그 트리거의 부품을 촬영한 것인지 증명하는 연결이 없기 때문입니다.

[교차 점검](crosscheck-line-2026-12-22.md)의 X1~X16, X22, X23을 고쳤습니다. X17~X21은 검사 서버 쪽 작업이며 이 변경에 들어 있지 않습니다.

모든 결론은 모의 카메라, 모의 PLC, 루프백 통신에 근거합니다. 실물 카메라와 PLC에서는 확인하지 않았습니다.

## 업데이트할 때 알아야 할 것

- **PLC 프로그램을 함께 바꿔야 합니다.** 명령은 2워드에서 7워드로, 상태는 13워드에서 18워드로 늘었고 기본 주소가 바뀌었습니다. 이전 PLC 프로그램으로는 검사가 시작되지 않고 PLC의 부품 타이머가 재검을 정합니다.
- 바뀐 주소와 교체 순서는 설명서의 [이전 버전에서 바뀐 주소](../manual/line-connection.md#62-방식별-주소)와 [설치 담당자가 확인할 것](../manual/line-connection.md#업데이트할-때-설치-담당자가-확인할-것)에 있습니다.
- 시운전 점검 연결의 읽기 영역은 18워드에서 24워드로 늘었습니다([라인 시운전 기록](../manual/commissioning.md)). 요청 2워드의 주소는 그대로입니다.
- 합격 부품이 모두 재검으로 쌓입니다. 재검 인력과 자리를 준비해야 합니다.

## 사진을 받는 방법별 합격 가능 여부

| 방법 | PLC 합격 | 근거 |
|---|---|---|
| GenICam 하드웨어 트리거 | 없음 | 도착 시각과 카메라 시각은 일정한 지연을 구별하지 못함(X1) |
| GenICam 소프트웨어 트리거 | 없음 | 재시작 앞뒤의 응답을 구별하지 못함(X2) |
| GenICam, RTSP, ONVIF, UVC 자유 촬영 | 없음 | `settle_s`는 사람이 적은 값이며 측정값이 아님(X5) |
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
| X6 | 기한이 지나면 상태에서 합격이 사라짐. PLC의 수신 확인이 있어야 전달로 셈 | CC `test_first_plc_read_after_deadline`, HS `test_a_result_counts_as_delivered_only_when_the_plc_took_it` | PLC가 받은 직후 연결이 끊기면 전달하지 못한 것으로 기록 |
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

## 현장 근거, 학습, 기준값

판정 기록의 `capture` 항목은 값이 `unproven` 하나이고, 없으면 보낸 쪽이 아무 말도 하지 않은 것입니다. 불합격과 재검 기록에 모두 남습니다. 이 사진은 다른 부품의 것일 수 있습니다. **부품에 관한 사실**이므로 목록과 건수를 포함한 어디에서도 합격이 아닙니다. 다른 코드는 `field_evidence.capture_unproven(기록)`으로 읽습니다.

| 쓰는 곳 | `capture`가 있는 기록 |
|---|---|
| 현장 근거(`field_evidence.py`) | 확인한 양품, 잡아낸 불량, 표본 확인의 유리한 수에서 뺌. 같은 부품 번호의 다른 사진이 증명됐더라도 그 묶음은 넣지 않음. 모델이 합격으로 보았을 사진에서 사람이 불량을 확인하면 놓친 불량으로 세고 알림 |
| 기준값 맞추기(`calibration.confirmed_rows`) | 모델이 양품으로 본 불량만 사용. 합격 기준을 올릴 수만 있음. 사람이 양품으로 확인한 것은 같은 사진의 이전 불량 판정을 바꾸지 않음 |
| 자동 불합격 중지 판단(`calibration.sampled_rejects`) | 세지 않음. 라인 요청에는 모두 `capture`가 붙으므로 이 버전에서는 **라인 사진만으로 자동 불합격이 중지되지 않음**. 과한 불합격은 사람이 확인해야 함 |
| 학습 후보와 고정 평가 사진(`field_learning.record`) | HTTP 409 `capture_unproven`으로 거절 |
| 사람 판정의 이어받기(`carried.py`) | 라인 기록의 판정은 원래 다른 사진으로 이어지지 않음. 시험으로 고정 |

시험은 `backend/tests/test_line_capture_evidence.py`입니다. `capture`를 기록에 남기는 코드는 검사 서버 쪽 작업에 있습니다. 병합하기 전에는 이 규칙이 적용될 기록이 없습니다. 평가표를 만드는 기능이 병합되면 같은 함수로 제외해야 합니다.

## 사유 코드의 종류

촬영이 잘못된 것과 응답이 불확실한 것은 한 코드로 쓰지 않습니다. 이전에는 사진이 오지 않은 부품과 응답이 늦은 부품이 모두 `deadline`이었습니다. 이제 앞의 것은 서버와 같은 이름인 `no_photo`입니다. PLC 오류 워드는 둘 다 3입니다.

| 종류 | 코드 |
|---|---|
| 부품과 사진에 관한 사실 | `capture_unproven`, `no_photo`, `second_frame`, `camera_clock_unverified`, `code_unreadable`, `code_conflict`, `code_configuration`, `image_unavailable`, `unattributed_photo` |
| 응답을 믿을 수 없음 | `deadline`, `server_unavailable`, `invalid_response`, `answer_incomplete`, `answer_unconfirmed`, `part_unverified`, `model_unverified`, `commissioning_unconfirmed`, `http_숫자` |
| 요청하지 않았거나 전달하지 못함 | `withdrawn`, `not_armed`, `plc_unconfirmed`, `plc_sync` |
| 게이트웨이 내부 | `inspection_error`, `invalid_filename` |

서버가 200으로 답하면서 붙인 사유는 그대로 전달합니다. 409는 요청 자체가 잘못됐다는 뜻이므로 `http_409` 재검이고 다시 보내지 않습니다. 이 표에는 나중에 생긴 중지(변화 감지 보류, 운영 모델 교체 등)가 없습니다. 중지는 서버가 판단합니다.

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
| `test_crosscheck_line_2026_12_22.py`(교차 점검자 시험) | 예상 실패 표시 24개 | 표시를 지움. 상태 워드 수를 상수로 바꾸고, X4의 빠른 카메라 시계 사례는 사진 없음(기한 초과)도 재검으로 셈. 나머지 단언은 그대로 |

## 서버 기록 없이 끝나는 사진

라인에는 재검이 나가고 MQTT 알림에는 남습니다. 서버 결정 기록에는 남지 않습니다.

- 수집기가 풀지 못한 카메라 사진.
- 서버가 거절한 사진(HTTP 422 등). 서버가 판정할 수 없는 사진을 기록하도록 바뀌면 줄어듭니다.
- `image` 방식에서 비어 있거나 32 MiB를 넘는 파일.
- 요청하지 않았는데 코드 카메라가 보낸 사진.
- 잠겼거나 읽을 수 없는 스풀 파일. 파일은 남아 있고 다음 순회에 다시 시도합니다.

## 알려진 한계

약속이 아니라 이 버전에서 지키지 못하는 것입니다.

- 지연이 일정하게 밀린 카메라에서는 불합격이 다른 부품에 붙을 수 있습니다. 합격은 나가지 않지만 불량 부품이 재검으로, 양품이 불합격으로 갈 수 있습니다.
- 서버에 요청한 뒤 답을 받기 전에 게이트웨이가 비정상 종료하면, 서버에 저장된 합격이 있었는지 게이트웨이는 알 수 없습니다. `capture`를 아는 서버는 합격을 저장하지 않으므로 이전 서버에서만 해당합니다.
- PLC가 결과를 받은 순간 연결이 끊기면 MQTT에는 전달하지 못한 재검으로 남습니다.
- 세션 번호는 65,535번 뒤 되풀이됩니다. PLC가 `Session`을 정전 유지하지 않으면 재시작 앞뒤를 구별하지 못합니다.
- 시작·완료 표시는 PLC와 통신 장치가 쓴 순서대로 보인다는 조건에서 성립합니다. 실물 PLC에서 확인해야 합니다.
- MELSEC의 `R`과 `ZR`은 파일 레지스터 블록 0을 가정하고 겹침을 검사합니다.
- 감시 폴더 사본(`mirror_folder`)은 PLC 순환 밖입니다. 그 폴더의 판정은 PLC에 전달되지 않습니다.
- 새 신호 순서의 처리 시간은 재지 않았습니다. 설명서 10절의 표는 이전 순서의 값입니다.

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
| 점검 명령의 카메라 안내 | 자동 합격이 필요하면 소프트웨어 트리거로 바꾸라는 안내 |
