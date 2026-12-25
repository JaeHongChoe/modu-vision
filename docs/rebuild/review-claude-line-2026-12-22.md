# 라인 PC 판정 경로 재검토 · 2026-12-22

> **이 문서는 `f7204f305`까지의 기록입니다.** 이후 [교차 점검](crosscheck-line-2026-12-22.md)에서 문제 23건이 더 나왔고, 모든 카메라의 자동 합격을 막고 PLC 신호 순서를 바꿨습니다. 지금 동작은 [라인 합격 차단과 PLC 신호 순서 변경](line-no-pass-2026-12-22.md)에 있습니다. 아래의 RL4, RL16 조치와 13워드 설명은 더 이상 제품의 동작이 아닙니다.

**이 검토에서 확인한 문제 16건을 고쳤으나, 이후 교차 점검에서 앞 부품의 사진과 결과로 합격하는 경우가 더 나왔습니다.**
RL4와 RL16은 결정을 받아 고쳤습니다. 사진 경로 방식은 등록 뒤에 저장된 것이 확인된 파일만 쓰고 사진 주소는 없앴습니다. 자유 촬영 카메라의 부품은 합격으로 내보내지 않습니다. 파일 시각으로 가릴 수 없는 경우는 [남는 한계](#남는-한계)에 있습니다.
모든 결론은 모의 시험에 근거합니다. 실제 카메라와 PLC에서는 확인하지 않았습니다.

검토 기준은 `b7b1ccc33`의 `integrations/`, `backend/api/v2/line_inference.py`, `backend/api/v2/line_keys.py`이고 비교 시작점은 `83a1980ad`입니다. 아래 표의 줄 번호도 `b7b1ccc33` 기준입니다. 재현 시험은 `integrations/tests/test_review_claude_line_2026_12_22.py`에 있습니다. RL1~RL10은 `72277fe61`, RL11과 RL12는 `53fe909d8`, RL13~RL15는 `add51b103`에서 `strict=True, raises=Finding` 예상 실패로 먼저 넣고, 고칠 때마다 표시만 지웠습니다. 준비 단계의 예외는 예상 실패로 처리되지 않습니다.

중대는 불량품이 통과할 수 있거나, 기록이 사라지거나 사실과 달라지거나, 보안 성질이 약해지는 경우입니다. 그 밖은 경미입니다.

## 검토자에 대한 주의

검토를 시작한 `b7b1ccc33`은 완료로 볼 수 없는 상태였습니다. L1~L15의 재현 시험은 모두 통과했지만 문제 16건(중대 13, 경미 3)이 더 있었습니다.

이 검토는 "다른 계열 모델의 두 번째 검토"로 배정됐습니다. 그러나 L1~L15를 고친 커밋(`7eb058c8a`, `a3a2b241e`, `f10701ea0`, `645d4abf3`, `f6e390b46`)에는 모두 Claude 공동 작성자 표기가 있습니다. 표기가 맞다면 게이트웨이와 수집기 수정에 대해서는 **작성자와 검토자가 같은 계열**입니다. 표기가 없는 커밋은 문제를 처음 찾은 `2c0199b08`과 이후 서버 쪽 커밋입니다. 다른 계열의 확인이 필요하다면 이 문서의 수정까지 포함해 따로 배정해야 합니다.

## 발견한 문제

| 번호 | 심각도 | 현장에서 보이는 모습 | 근거 | 재현 시험 |
| --- | --- | --- | --- | --- |
| RL1 | 중대 | 라인이 30분 멈췄다가 다시 돌 때, 시간 초과로 닫힌 부품의 사진이 늦게 도착하면 다음 부품의 사진으로 쓰여 합격합니다. 연속 촬영 카메라가 1초 뒤처진 채로 계속 보내면 몇 분 뒤부터는 부품이 오기 전 장면이 그 부품의 사진이 됩니다. 시계 확인은 두 경우 모두 "정상"입니다. 지연 기준값이 경과 시간의 0.5 %만큼 올라가므로 30분이면 9초, 200초면 1초의 지연을 시계 오차로 받아들입니다. L1과 결과가 같고 조건이 다릅니다. | `integrations/collector/collector.py:215-232` | `test_late_exposure_after_a_line_pause`, `test_stream_that_stays_behind_is_never_taken_as_current` |
| RL2 | 중대 | 기동 뒤 카메라가 항상 한 장씩 늦게 넘기면, 처음 몇 개는 재검이지만 그다음부터 모든 부품이 **바로 앞 부품의 사진**으로 판정됩니다. 간격이 일정하면 늦는 시간도 일정하므로 "다섯 장의 지연이 서로 같다"는 조건을 그대로 통과합니다. | `integrations/collector/collector.py:228-232,397-408` | `test_camera_that_stays_one_photo_behind` |
| RL3 | 중대 | 시각 정보가 없는 카메라를 소프트웨어 트리거로 쓸 때, 연결 직후 요청하지 않은 사진이 한 장 들어오면 그 뒤 시간 초과된 부품의 늦은 사진을 다음 부품이 받습니다. 받은 사진 수와 트리거 수만 비교하므로 요청하지 않은 한 장이 빠진 응답을 메운 것으로 계산됩니다. 두 조건이 겹쳐야 합니다. | `integrations/collector/collector.py:412,476` | `test_unrequested_photo_does_not_settle_an_unanswered_trigger` |
| RL4 | 중대 | 사진 경로 방식(`image`)에서 옛 사진으로 합격합니다. 파일은 부품이 닫힌 뒤 늦게 저장된 사진이 폴더에 남아 있다가 같은 번호가 다시 올 때 쓰입니다. HTTP는 카메라 서버가 이전 사진을 계속 제공하면 PLC와 게이트웨이를 다시 켜 번호가 1부터 시작할 때 쓰입니다. 어느 쪽도 사진이 이번 촬영분인지 확인하지 않습니다. 스풀 방식에는 해당하지 않습니다. | `integrations/gateway/gateway.py:408-465` | `test_photo_path_mode_reuses_an_old_photo` 두 경우 |
| RL5 | 중대 | 합격했던 부품 X를 다시 검사했는데 카메라가 X를 읽고도 사진이 두 장 오거나 검사 사진이 오지 않으면, PLC는 재검을 받지만 MES 알림에는 부품 번호가 없습니다. MES에는 X의 이전 합격이 유효하게 남습니다. L5·L6과 같은 결과입니다. | `integrations/gateway/gateway.py:322,358-374,489,633,719` | `test_recheck_names_the_code_a_camera_already_read` 두 경우 |
| RL6 | 중대 | 알림을 저장하지 못한 채 게이트웨이를 다시 켜면 다음 알림의 `missed`가 0입니다. 불합격 알림이 사라졌다는 사실을 MES가 알 수 없습니다. 대기열을 열지 못해 실행 내내 알림을 잃은 경우도 같습니다. 누락 수를 메모리에만 둡니다. | `integrations/gateway/mqtt_output.py:129-131,322-350`, `integrations/gateway/gateway.py:849-856` | `test_loss_is_announced_after_a_restart` 세 경우 |
| RL7 | 중대 | PLC가 결과를 읽기 전에 멈추거나 통신이 끊기거나 게이트웨이가 꺼지면, PLC는 자체 시간 초과로 그 부품을 재검으로 보냅니다. MES에는 합격이 남고 정정 알림이 오지 않습니다. 특히 PLC가 읽으러 오는 서버 방식에서는 게이트웨이가 자기 메모리에 쓴 것만으로 전달을 마친 것으로 봅니다. | `integrations/gateway/gateway.py:640-646,680-692,770-788` | `test_pass_the_plc_never_took_is_withdrawn` 세 경우 |
| RL8 | 중대 | 설명서의 PLC 예제는 새 부품을 시작할 때 배출 변수 `Eject`를 되돌리지 않습니다. 앞 부품이 합격이면 다음 부품을 검사하는 동안 `Eject`가 1(합격)로 남습니다. 배출 장치가 `Step`을 함께 보지 않으면 판정 전에 합격 쪽으로 보낼 수 있습니다. | `docs/manual/line-connection.md:383-393` | `test_sample_ladder_starts_every_part_as_a_recheck` |
| RL9 | 경미 | 판정 없이 재검이 된 부품의 상태 워드에 앞 부품의 결정 ID가 그대로 남습니다. PLC나 SCADA가 ID를 함께 저장하면 재검 기록이 앞 부품의 판정에 연결됩니다. 결과 워드는 재검이므로 불량이 통과하지는 않습니다. 개발 문서에는 주의가 있으나 설명서에는 없습니다. | `integrations/gateway/gateway.py:578,692,695` | `test_recheck_frame_has_no_foreign_decision_id` 세 경우 |
| RL10 | 중대 | 한 부품에서 카메라가 두 번 촬영됐고 첫 사진이 깨져 있으면 두 번째 사진을 유일한 사진으로 받아 판정합니다. 두 장이면 어느 것이 그 부품인지 알 수 없으므로 재검이어야 합니다. 이중 촬영과 깨진 사진이 겹쳐야 하므로 가능성은 낮습니다. | `integrations/collector/collector.py:425-452,506-509` | `test_unreadable_first_photo_still_counts_as_the_first` |
| RL11 | 중대 | 게이트웨이 PC가 꺼지면 설명서의 PLC 예제는 대기 단계에서 멈추고 `Eject`에 마지막 합격이 남습니다. 그 뒤에 오는 모든 부품이 합격 출력을 만납니다. 모의 시계로 30초 동안 계속 유지됐고 풀리는 조건이 없습니다. RL8을 고친 뒤에도 남아 있던 별도의 경로입니다. | `docs/manual/line-connection.md:377-400` | `test_manual_ladder_after_the_gateway_died`(`idle-next-part-later`, `after-pass`) |
| RL12 | 중대 | MQTT 수신처를 바꾸고 `outbox`를 그대로 두면 PLC 검사는 계속되지만 이후 알림을 모두 잃습니다. 로그와 점검 명령에만 나타납니다. | `integrations/gateway/mqtt_output.py:133-140`, `integrations/gateway/gateway.py:849-856` | `test_change_of_mqtt_recipient_keeps_notifying` |
| RL13 | 중대 | 판정은 기한 안에 나왔지만 PLC 통신이 느려 쓰기가 기한 뒤에 끝나도 합격으로 세고 MES에 합격을 알립니다. 시험에서는 기한 0.4초인 부품의 합격이 0.62초에 전달됐습니다. PLC가 자체 타이머로 재검을 정한 뒤라면 PLC와 MES의 결과가 다릅니다. | `integrations/gateway/gateway.py:610-614,735-760` | `test_pass_written_past_the_deadline_is_a_late_recheck` |
| RL14 | 경미 | 통신을 다시 시도할 때 제한 시간을 처음부터 다시 셉니다. SDK를 직접 쓰는 장비는 정한 시간이 지난 뒤 합격을 받을 수 있습니다. 서버는 부품에 남은 시간을 알 수 없습니다. 게이트웨이는 자체 기한으로 늦은 답을 버리므로 경미로 분류했습니다. | `integrations/python/modu_line/__init__.py:48-53,90-139` | `test_retry_keeps_the_first_deadline`, `test_request_carries_the_remaining_time_of_the_part` |
| RL15 | 경미 | 판정 없이 재검이 된 부품의 번호 옆에 앞 부품의 결정 ID가 게이트웨이 상태 파일에 남습니다. PLC 워드의 같은 문제는 RL9입니다. | `integrations/gateway/gateway.py:601-608,743-748` | `test_status_file_never_pairs_a_part_with_another_decision` 두 경우 |
| RL16 | 중대 | 자유 촬영(RTSP·ONVIF·UVC)에서 노출부터 도착까지 늘 걸리는 시간이 `settle_s`보다 길면, 정상 영상에서도 부품이 오기 전 장면을 그 부품의 사진으로 씁니다. 기본값은 0.2초인데 수집기는 이 시간을 잴 수 없고 설정이 맞는지도 알리지 않습니다. 설명서의 시운전 항목에서 직접 재라고 안내할 뿐입니다. 이 시간은 다시 연결할 때마다 달라집니다. 루프백 RTSP 서버 시험에서 대개 0.14~0.21초였으나 일부 연결에서는 0.34초와 0.47초였고, 0.3초 설정으로 부품 등록 0.15초 전까지의 사진이 쓰였습니다. | `integrations/collector/collector.py:392-395`, `integrations/collector/example.toml:16` | `test_free_run_with_a_constant_delay_longer_than_settle` |

RL3의 반대 사례로 `test_unanswered_software_trigger_makes_an_undated_photo_a_recheck`를, RL7의 반대 사례로 `test_pass_the_plc_released_stays_a_pass`를 함께 넣었습니다. 두 시험은 수정 전 코드에서도 통과합니다.

RL11과 RL12는 설명서 점검에서 코드만 읽고 넘긴 단서를 실행해 확인한 것입니다.

RL1의 두 번째 시험은 `72277fe61`에서 잘못된 이유로 실패했습니다. 모의 영상의 카메라 시각이 거꾸로 가서 시계가 다시 시작된 것이었습니다. 영상이 1초 멈췄다가 늦은 채로 이어지도록 고쳤고, 고친 시험이 수정 전 수집기에서도 실패하는 것을 확인했습니다.

## 조치

| 번호 | 커밋 | 바뀐 동작 |
| --- | --- | --- |
| RL1 | `33b054b74`, `870c4abdc`, `cdd83e1cb` | 기준값에서 0.02초 안의 사진만 기준값을 움직입니다. 사진이 없던 긴 정지 뒤의 지연이면 시계 확인을 처음부터 다시 합니다. 트리거로 찍는 카메라가 3초 이상 계속 늦으면 카메라를 다시 엽니다. 연 직후의 밀린 영상이 한 장씩 따라잡는 동안에는 시계를 확인된 것으로 보지 않습니다 |
| RL2 | `e5232f41f` | 시계를 확인하기 전에 사진이 빠진 부품이 있으면 다음 사진을 재검으로 처리하고 카메라를 다시 엽니다. 이 규칙을 끄면 하드웨어·소프트웨어 트리거 시험이 모두 실패합니다 |
| RL3 | `6ef1415bf` | 요청한 사진만 촬영 명령의 응답으로 셉니다 |
| RL4 | `021bd2ec1`, 이후 대체 | 사진 주소를 없애고, 만든 시각과 쓴 시각이 부품 등록 뒤인 파일만 씁니다. 그 밖에는 사유 `photo_time_unconfirmed`로 재검이며 서버에도 기록합니다 |
| RL5 | `23bb073eb` | 합격이 아닌 결과에는 카메라가 읽은 하나뿐인 코드를 부품 번호로 넣습니다 |
| RL6 | `37123d8d8` | 알리지 못한 누락 수를 저장해 다음 실행의 첫 메시지에 담습니다. 비정상 종료 뒤에는 1 이상입니다 |
| RL7 | `7f4dbde6f` | 합격 뒤 PLC가 트리거를 내리기 전에 하트비트, 연결, 게이트웨이가 멈추면 같은 `cycle`로 "준비 안 됨"을 보냅니다 |
| RL8 | `3cbeeae79`, `681657a44` | 예제가 새 부품 전에 `Eject`를 0으로 되돌립니다 |
| RL9 | `8ffdf26d4`, `149ddd61c` | 부품에 응답하는 프레임에는 그 부품의 결정 ID만 씁니다. 대기 중에는 기존 약속대로 최근 ID를 유지합니다 |
| RL10 | `b03269bd1` | 하드웨어 트리거에서는 깨진 사진도 그 부품의 첫 사진으로 셉니다 |
| RL11 | `681657a44` | 예제의 `Eject`는 결과를 넘기는 동안에만 합격이고 대기 단계의 모든 스캔에서 재검입니다 |
| RL12 | `732c9b8b7` | 새 수신처용 대기열과 `stream`을 따로 만들어 계속 알립니다. 이전 알림은 새 수신처로 보내지 않고, 남은 수를 상태 파일, 점검 명령, 첫 메시지의 `missed`로 알립니다 |
| RL13 | `3fc96d3ed` | 게이트웨이는 기한보다 `send_margin`만큼 먼저 멈춥니다. 그때까지 PLC가 확인하지 않은 합격은 재검(사유 `deadline`)으로 기록하고 `late`에 셉니다 |
| RL14 | `026135d08` | 재시도를 포함한 전체 시간이 처음 정한 기한을 넘지 않습니다. 요청마다 남은 시간을 질의 항목 `remainingMs`(정수 밀리초)로 보냅니다 |
| RL15 | `9d5bee2d3` | 판정이 없는 부품에서는 상태 파일의 결정 ID를 비웁니다. 마지막 부품의 재검 사유를 `lastReasons`에 남깁니다 |
| RL16 | `021bd2ec1`, 이후 대체 | `settle_s`를 필수로 하고, 자유 촬영 카메라의 모델 합격을 사유 `free_run_camera`의 재검으로 바꿉니다 |

**RL1의 첫 조치는 잘못되어 다시 고쳤습니다.** `33b054b74`는 늦어진 영상을 다시 열었는데, 컴퓨터가 바쁘면 그 순간의 지연을 정상 지연으로 다시 배웠습니다. 실제 RTSP 서버를 쓰는 시험에서 부품 등록 0.026초와 0.063초 전의 사진이 쓰여 드러났습니다. `870c4abdc`에서 영상은 다시 열지 않고 사진 자체의 시각으로 계산하게 했습니다. 부하가 비슷한 조건에서 처음 코드와 고친 코드를 번갈아 다섯 번씩 실행한 결과는 다음과 같습니다.

| 시험 | 처음 코드(`b7b1ccc33`) | 고친 코드 |
| --- | --- | --- |
| `test_every_part_gets_a_frame_made_after_it_was_armed[mjpeg]` | 5회 중 1회 실패(등록 0.224초 전 사진) | 5회 중 0회 실패 |
| `test_whole_line_with_the_real_collector`(모의 GigE 카메라) | 5회 중 5회 실패 | 5회 중 2회 실패(합격이어야 할 부품이 재검) |

다섯 번의 결과로 문제가 없다고 단정할 수 없습니다. 이후 실행에서도 RTSP 시험은 간헐적으로 실패했으므로 원인을 따로 쟀습니다.

**남은 RTSP 실패의 원인은 RL16입니다.** 같은 시험 세 가지를 두 영상 형식으로 네 번 실행하면서 사진마다 실제 지연(만든 시각부터 도착까지)과 수집기가 가정한 지연을 기록했습니다. 24건 중 3건이 실패했고 부품 15개가 등록 0.001~0.151초 전 사진을 받았습니다. 15개 모두 그 연결에서 늘 걸리는 지연이 0.335~0.474초로 설정값 0.3초보다 길었고, 수집기가 가정한 지연은 그 값과 0.005초 안에서 같았습니다. 시계 계산의 오차가 아니라 설정값이 짧은 경우입니다. 시계는 연결이 늘 같은 만큼 늦는지, 카메라가 원래 그만큼 걸리는지 구별할 수 없습니다.

**라인 동시 요청 설계의 교차 점검에서 넘겨받은 항목.** 예제의 `Eject` 초기화는 RL8과 RL11, 앞 부품의 결정 ID는 RL9와 RL15에서 고쳤습니다. 설명서 예제가 자체 타이머가 끝난 스캔부터 합격을 받지 않는 것은 `test_manual_ladder_enforces_its_own_deadline`으로 확인했습니다. 바쁨, 추론 시간 초과, 일반 재검은 PLC에서 모두 결과 3, 오류 0입니다. 13워드에 남는 자리가 없고 새 오류 번호는 기존 설비의 경보와 결정 ID 사용 조건(오류 0)을 바꾸므로 추가하지 않았습니다. 설명서에 구별할 수 없다는 점과 이유를 확인하는 곳을 적었습니다.

**기존 시험을 바꾼 곳.** RL14 때문에 네 시험 파일의 SDK 대역 함수가 새 인자 `deadline`을 받도록 했습니다. RL7 때문에 `test_logging_on_plc_thread`, `test_late_plc_ack_before_submit`, `test_outbox_stalled_for_seconds_never_delays_the_plc`의 모의 PLC가 게이트웨이를 멈추기 전에 트리거를 내리도록 했습니다. 단언은 그대로입니다. RL12 때문에 `test_outbox_never_retargets_old_messages_or_sends_an_unidentified_pass`의 마지막 단언은 바뀌었습니다. 이전에는 수신처 변경을 거부하는 예외를 기대했고, 지금은 이전 알림이 이전 대기열에만 있고 새 대기열은 비어 있으며 `stream`이 다르다는 것을 확인합니다.

## 게이트웨이가 꺼졌을 때 PLC가 옛 결과를 알아보는 방법

상태 13워드의 배치와 뜻은 모든 통신 방식에서 같습니다. PLC에 주는 수단은 네 가지입니다. 게이트웨이 하트비트(상태 3), 부품 번호의 반환(상태 0), 새 부품을 받을 때와 대기 중에 3으로 되돌아가는 결과(상태 2), 오류(상태 4)입니다.

| 방식 | 게이트웨이가 꺼지면 | 확인한 방법 |
| --- | --- | --- |
| `modbus-client`, `melsec-3e`, `melsec-3e-ascii`, `xgt-fenet`, `ethernet-ip` | 마지막 13워드가 PLC 메모리에 그대로 남습니다. 합격일 수 있습니다. 게이트웨이가 쓰는 방식이므로 PLC에는 통신 오류도 나타나지 않습니다 | 코드 읽기 |
| `modbus-server`, `opcua-server` | PLC의 읽기가 실패합니다. PLC 쪽에 복사해 둔 마지막 값은 PLC 프로그램이 지우지 않으면 남습니다 | 코드 읽기, PLC 동작은 확인하지 않음 |
| `ethernet-ip-io` | PLC의 I/O 연결이 시간 초과됩니다. 입력 값을 유지할지는 PLC 설정에 달려 있습니다 | 코드 읽기, PLC 동작은 확인하지 않음 |

- **결과 워드만 읽으면 안전하지 않습니다.** 합격 직후 꺼지면 1이 남습니다. 게이트웨이가 꺼진 뒤에는 제품이 이를 지울 방법이 없습니다.
- 설명서 예제는 네 수단을 모두 확인하므로 옛 결과를 새 부품의 결과로 읽지 않습니다. 대기 중, 검사 중, 합격 직후에 꺼진 경우와 이어서 PLC도 다시 켠 경우에 새로 합격한 부품은 없었습니다.
- 그러나 예제의 **출력 변수**가 마지막 합격을 유지했습니다(RL11). 설명서를 글자 그대로 따른 프로그램이 배출기에 `Eject`를 연결했다면 뒤따르는 부품이 통과합니다. 지금은 예제 자체가 이를 막습니다.
- 시험은 설명서의 예제 문장을 직접 읽어 실행하고, 실제 게이트웨이 순환과 연결합니다. 통신은 방식별 프로토콜이 아니라 메모리의 13워드로 대신했습니다. 기존 시험의 PLC 대역(`linesim.Ladder`)은 설명서 예제와 다른 프로그램이어서 이 문제를 찾지 못했습니다.

## L1~L15 조치 확인

`2c0199b08`과 `b7b1ccc33`의 교차 검토 시험을 비교했습니다. 예상 실패 표시 15개가 지워졌고, 충돌 시험의 대역 함수에 새 인자 `ready_at`이 추가된 것 외에는 달라진 줄이 없습니다. 단언을 느슨하게 하거나 시험 입력만 따로 처리한 흔적은 찾지 못했습니다. "확인"은 이 시험의 통과와 코드 읽기를 뜻하며, 모두 모의 시험입니다.

| 번호 | 닫은 커밋 | 확인 방법 | 상태 |
| --- | --- | --- | --- |
| L1 | `7eb058c8a`, `a3a2b241e` | `test_previous_exposure_after_timeout` 통과, 시계 코드 읽기 | 보고된 경우만 닫혀 있었음. 시계를 확인한 뒤에도 같은 결과가 나왔고(RL1, RL2, RL3) 이번에 고침 |
| L2 | `7eb058c8a`, `a3a2b241e` | `test_second_frame_during_close` 두 경우 통과, 잠금 순서 읽기 | 닫힘 |
| L3 | `7eb058c8a` | `test_deadline_during_disarm` 통과 | 정리 때문에 늦는 경우는 닫힘. PLC 쓰기가 늦는 경우는 RL13으로 이번에 고침 |
| L4 | `7eb058c8a` | `test_restart_trigger_template` 두 경우 통과 | 보고된 재시작 경로는 닫힘. 같은 결과에 이르던 RL4도 이번에 고침 |
| L5 | `f10701ea0` | `test_latest_for_part_after_wrong_echo` 두 경우 통과(실제 MQTT 브로커) | 닫힘 |
| L6 | `f10701ea0` | `test_no_code_timeout_has_trigger_identity` 통과 | 부품 코드를 쓰지 않을 때 닫힘. 코드를 쓸 때는 RL5로 이번에 고침 |
| L7 | `f10701ea0` | `test_late_commit_before_newer_reject` 통과 | 닫힘 |
| L8 | `f10701ea0` | `test_overflow_location` 통과 | 실행 중에는 닫힘. 재시작 뒤는 RL6으로 이번에 고침 |
| L9 | `f10701ea0` | `test_logging_on_plc_thread` 두 경우 통과 | 닫힘 |
| L10 | `f10701ea0` | `test_outbox_and_status_file_alias` 통과 | 닫힘 |
| L11 | `7eb058c8a` | `test_two_different_codes_same_octets` 통과 | 닫힘 |
| L12 | `7eb058c8a` | `test_http_camera_fragment` 통과 | 닫힘. 이후 RL4의 결정으로 사진 주소 자체를 없앰 |
| L13 | `f10701ea0` | `test_windows_doctor_outbox_without_service_access` 통과. Windows 동작은 Linux에서 대역으로 시험 | 닫힘(모의) |
| L14 | `f10701ea0` | `test_late_plc_ack_before_submit` 통과 | 닫힘 |
| L15 | `7eb058c8a` | `test_early_second_photo_reason` 통과 | 닫힘 |

## 살펴보고 문제를 찾지 못한 부분

코드를 읽어 확인했으며, 따로 적은 것 외에는 새 시험을 만들지 않았습니다.

- 상태 워드 일부만 읽힌 경우의 기본 결과, 대기 없이 바뀐 트리거, 하트비트 정지는 모두 재검이 됩니다. PLC에 남은 이전 메모리도 처음에는 코드만 읽고 문제없다고 보았으나, 예제를 실행해 보니 출력 변수에 문제가 있었습니다(RL11).
- 기한이 지난 뒤 돌아온 서버 응답은 그 부품의 결과를 바꾸지 못합니다.
- 스풀 잠금 안에서 등록 해제와 두 번째 사진 확인을 함께 처리합니다. 잠금을 얻지 못하면 재검입니다.
- 멜섹, XGT, EtherNet/IP의 요청과 응답 짝 맞추기, 재연결 뒤 도착한 이전 TCP 쓰기.
- 시운전 채널과 운영 채널의 발행 주제 분리, 서버의 시운전 허용 시간.
- 서버의 요청 키 재전송, 부품 번호 반환, 사진 해시 비교, 라인 키의 저장 방식.
- Windows 서비스 시작 인자. 실제 Windows에서는 실행하지 않았습니다.

## 결정과 적용

**RL4: 사진 경로(`image`) 방식.** 검토에서 제안한 1안을 더 엄격하게 적용하기로 결정했습니다.

- HTTP·HTTPS 사진 주소를 모든 운영 체제에서 없앴습니다. 설정에 남아 있으면 게이트웨이가 시작하지 않고 점검 명령이 대신 쓸 방법을 알려 줍니다.
- 파일은 만든 시각과 쓴 시각이 모두 부품 등록 뒤일 때만 씁니다. 미래 시각의 허용 한도는 0.05초입니다. 시각이 거친 파일 시스템은 그만큼(1~2초 단위는 2초, 0.01초 단위는 0.01초) 이르게 보고, 이전 시각을 유지한 복사본은 쓴 시각이 만든 시각보다 이른 것으로 가려냅니다. 다른 PC가 제공하는 폴더는 부품마다 확인용 파일을 만들어 시계 차이를 잽니다. 확인할 수 없으면 모두 재검이며 사유는 `photo_time_unconfirmed` 하나입니다.
- 이 사유는 게이트웨이 로그, 상태 파일, MQTT 알림과 서버 결정 기록에 같은 값으로 남습니다. 사용하지 않은 사진은 서버에 보내지 않고, 빈 파일과 `lineHold`를 보내 재검만 기록합니다. 서버에 기록하지 못해도 PLC에는 같은 사유의 재검이 나갑니다.
- 점검 명령은 폴더의 시각을 확인하고, 게이트웨이가 실행 중이면 마지막 부품 하나로 저장 순서를 확인합니다.

**RL16: 자유 촬영.** 1안(`settle_s` 필수)에 더해, 이번 버전에서는 자유 촬영 카메라의 부품을 합격으로 내보내지 않기로 결정했습니다. 값을 정해도 지연이 늘어나는 연결은 막지 못한다는 것이 위의 측정 결과이기 때문입니다.

- `settle_s`의 기본값을 없앴습니다. 자유 촬영인데 값이 없으면 수집기와 점검 명령이 재는 방법을 알리고 실패합니다.
- 모델의 합격은 사유 `free_run_camera`의 재검으로 바뀌고, 모델의 불합격은 그대로입니다. 별도 코드 카메라가 자유 촬영이어도 같습니다. 촬영 방식을 알 수 없으면(이전 수집기가 실행 중인 경우 등) `camera_trigger_unknown`으로 재검입니다.
- 부품마다 지연을 재는 기능은 없습니다. 자유 촬영의 자동 합격은 그 기능이 생긴 뒤에야 다시 검토할 수 있습니다.

**다시 쓴 시험.** 이전에 확인하던 내용을 함께 적습니다.

| 시험 | 이전에 확인하던 내용 | 지금 확인하는 내용 |
| --- | --- | --- |
| `test_rtsp.py::test_every_part_gets_a_frame_made_after_it_was_armed` → `test_steady_stream_serves_every_part_and_passes_none` | 모든 부품이 합격이고 사진이 모두 등록 뒤에 만들어짐 | 부품마다 판정이 나오고 합격은 없으며 사유가 `free_run_camera`임. 사진 시각은 참고로만 기록 |
| `test_rtsp.py::test_publisher_stall_never_hands_an_old_frame_to_a_new_part` → `test_publisher_stall_passes_no_part_and_the_line_recovers` | 영상이 멈췄다 이어진 뒤에도 등록 전 사진을 쓰지 않음. RL16 때문에 간헐적으로 실패 | 합격이 없고 라인이 다시 판정을 받음. **영상 멈춤 뒤 사진이 등록 뒤에 만들어졌는지는 실제 RTSP 서버로 더 이상 단언하지 않습니다.** 시각 계산은 `test_collector.py`의 대역 영상으로 계속 확인 |
| `test_rtsp.py`의 나머지 시험 | 모의 게이트웨이로 부품과 사진의 짝을 확인 | 실제 게이트웨이의 `Inspector`와 `SpoolFrames`로 실행하며 합격이 없음을 함께 확인 |
| `test_rtsp.py::test_stream_delay_is_recorded_for_several_connections`(새 시험) | 없음 | 연결마다 지연을 재서 기록만 함 |
| `test_review_claude_line_2026_12_22.py::test_free_run_with_a_constant_delay_longer_than_settle` | 예상 실패: 등록 전 사진을 쓰지 않음 | 등록 전 사진이 쓰여도 모델 합격이 재검이 됨 |
| 같은 파일 `test_photo_path_mode_reuses_an_old_photo` | 예상 실패 2건: 파일과 HTTP에서 옛 사진을 쓰지 않음 | 파일은 같은 상황에서 재검과 고정 사유, 새 사진은 합격. HTTP는 `test_a_photo_address_no_longer_starts_a_gateway`로 옮겨 시작 거부를 확인 |
| `test_protocols.py`의 HTTP 카메라 시험 → `test_photo_file_uses_current_trigger_and_refuses_missing_image` | HTTP 주소에서 현재 번호의 사진을 받고, 없거나 큰 사진은 재검 | 같은 내용을 파일로 확인 |
| `test_part_code.py::test_the_photo_address_carries_the_trigger_to_the_camera_server` → `test_a_photo_address_is_refused_and_says_what_to_use` | 질의 문자열의 번호가 카메라 서버에 전달됨 | 주소를 거부하고 대신 쓸 방법을 알림 |
| `test_crosscheck_line_2026_12_20.py::test_http_camera_fragment`(L12) | `#` 뒤에 번호를 둔 주소를 거부 | 모든 사진 주소를 거부 |
| `test_windows.py::test_linux_loopback_photo_warning_preserves_http_support` → `test_no_platform_takes_a_photo_address` | Linux의 루프백 주소는 경고 뒤 허용 | 어느 운영 체제에서도 거부 |
| `test_doctor.py`의 정상 라인과 RTSP 점검 | RTSP 카메라가 `pass` | 정상 라인은 하드웨어 트리거 카메라이고, RTSP 카메라는 자동 합격하지 않는다는 `warn` |

`test_soak.py`, `test_client.py`, `test_collector.py`, `test_install.py`는 준비 단계만 바꾸었습니다(사진을 등록 뒤에 저장, `settle_s` 지정, 스풀의 촬영 방식 지정). 단언은 그대로입니다.

**사용할 수 없는 사진이 서버 기록 없이 끝나는 곳.** 라인에는 모두 재검이 나가며 MQTT 알림에는 남습니다. 서버 결정 기록에는 남지 않습니다. 이번에 고치지 않았습니다.

- 수집기가 카메라 사진을 풀지 못한 경우: 첫 사진으로 세고 버리므로 부품은 기한 초과(`deadline`)로 끝납니다. 원인은 수집기 로그에만 있습니다.
- 서버가 사진을 거절한 경우(16비트 사진의 422와 그 밖의 HTTP 오류): SDK는 `http_422` 같은 사유를 돌려주지만 결정 ID가 없어 게이트웨이는 오류 4로 처리하고, 알림의 사유는 `inspection_error`가 됩니다. HTTP 코드는 알림에 남지 않습니다. 수집기는 사진을 JPEG로 바꾸므로 `spool` 방식에서는 16비트 사진이 서버에 가지 않습니다. `image` 방식에서는 카메라 프로그램이 저장한 16비트 PNG가 그대로 갑니다.
- `image` 방식에서 사진이 비어 있거나 32 MiB를 넘는 경우: 서버에 보내지 않고 `inspection_error`입니다.
- `spool` 방식에서 서버에 요청하지 않는 경우: 사진 없음(`deadline`), 요청 전에 발견한 두 번째 사진(`second_frame`), 시각 확인 전 사진(`camera_clock_unverified`), 잠기거나 읽지 못한 스풀 파일(`inspection_error`)입니다.

반대로 기록은 있으나 라인과 다른 경우가 있습니다. 부품 코드 문제(`code_unreadable`, `code_conflict` 등)로 라인이 재검을 보낸 부품은 서버 기록이 합격일 수 있습니다. `lineHold`는 이번에 정한 세 사유만 전달합니다.

## 남는 한계

코드와 규약에서 추론한 것이며 시험으로 재현하지 않았습니다.

- `image` 방식은 파일 시각만 봅니다. 카메라 프로그램이 등록 뒤에 옛 사진을 새 파일로 저장하거나, 앞 부품의 장면을 이번 번호로 저장하면 구별하지 못합니다. 한 부품에 온 두 번째 사진도 알리지 않습니다. 게이트웨이를 다시 시작하기 전에 놓친 사진이 다시 시작한 뒤 저장되는 경우도 같습니다.
- 만든 시각을 알려 주지 않는 폴더(일부 네트워크 폴더)에서는 `image` 방식의 모든 부품이 재검입니다. 다른 PC가 제공하는 폴더, FAT·exFAT 폴더, Windows의 파일 이름 재사용(만든 시각을 물려받음)은 실제 환경에서 확인하지 않았습니다.
- 자유 촬영의 합격 금지는 게이트웨이와 서버의 규칙입니다. 장비가 SDK로 자유 촬영 사진을 직접 보내면 적용되지 않습니다.
- 카메라 경로가 **첫 사진부터** 한 장 밀려 있고 부품 간격이 0.02초 안에서 일정하면 시각만으로는 구별할 수 없습니다. 부품 번호를 읽는 방식이나 현장에서 번호를 적은 부품을 차례로 흘려 확인해야 합니다.
- 중단한 PLC 쓰기가 이미 반영됐는지 게이트웨이는 알 수 없습니다. PLC 타이머가 남아 있으면 PLC는 그 합격을 쓰고 MES에는 재검이 남을 수 있습니다. 실제 PLC의 스캔과 통신 시간에 맞는 `send_margin`은 현장에서 재야 합니다.
- `integrations/cpp`와 `integrations/dotnet` 예제에는 전체 기한과 `remainingMs`를 넣지 않았습니다.
- 초당 0.5% 이하로 천천히 늘어나는 지연은 시계 오차와 구별되지 않습니다.
- PLC가 자체 시간 초과로 재검을 정한 순간에 합격이 도착하면 MES에는 합격이 남을 수 있습니다. 규약에 PLC의 수신 확인 워드가 없습니다.
- RL7은 PLC가 이미 합격을 읽고 배출한 뒤 트리거를 내리기 전에 멈춘 경우에도 "준비 안 됨"을 보냅니다. 사람이 한 번 더 확인하는 쪽입니다.
- 디스크 고장으로 누락 기록 파일도 쓰지 못하면 RL6의 신호는 로그에만 남습니다.
- 라인이 몇 분 이상 멈춘 뒤에는 카메라와 PC의 시계 차이 때문에 몇 부품이 재검이 될 수 있습니다.

## 확인하지 않은 부분

- **실제 카메라, 실제 PLC, 실제 네트워크 지연.** RL1과 RL2의 뒤처짐이 특정 기종에서 얼마나 자주 생기는지는 모릅니다. 시험은 정해진 시각의 사진을 넣는 대역 카메라입니다.
- 실제 Windows 서비스 계정과 파일 권한, 실제 MES의 알림 처리.
- `integrations/gateway/doctor.py`는 검색으로만 보았고 전체를 읽지 않았습니다.
- 전원 차단 직후 디스크의 실제 기록 상태.
- 판정 확정, 취소, 정산 규칙은 이번 범위에서 제외했습니다.

## 시험 실행 결과

### 수정 전 `b7b1ccc33`

개발 서버에서 제품 코드를 바꾸지 않고 실행했습니다.

| 대상 | 결과 |
| --- | --- |
| `test_review_claude_line_2026_12_22.py`, 연속 3회 | 매회 2 통과, 19 예상 실패, 0 실패, 0 건너뜀 |
| `test_crosscheck_line_2026_12_20.py`, `test_collector.py`, `test_part_code.py`, `test_mqtt_output.py`, `test_review_mqtt_code_2026_12_19.py`, `test_commission.py`, `test_review_commission_2026_12_19.py` | 151 통과, 0 실패, 0 예상 실패, 0 건너뜀 |

### 수정 후 `9cca77263`

개발 서버에서 실행했습니다. 실행 중 서버 부하는 40~57이었습니다(24코어, 다른 사용자와 공유). 이후 커밋 `82c3b2b63`은 점검 명령의 문구 하나("폐기"를 "회수"로)만 바꾸었고, 그 커밋에서 `test_doctor.py`를 다시 실행해 44 통과, 2 건너뜀(카메라 도구 경로를 지정하지 않음)이었습니다.

| 대상 | 통과 | 예상 실패 | 건너뜀 | 실패 |
| --- | --- | --- | --- | --- |
| `test_faults.py` | 170 | 0 | 0 | 0 |
| `test_commission.py` | 20 | 0 | 0 | 0 |
| `test_review_claude_line_2026_12_22.py`, `test_crosscheck_line_2026_12_20.py`, `test_collector.py`, `test_part_code.py`, `test_mqtt_output.py`, `test_review_mqtt_code_2026_12_19.py` | 166 | 3(RL4 두 건, RL16 한 건) | 0 | 0 |
| `test_protocols.py`, `test_families.py`, `test_implicit.py`, `test_opcua_security.py`, `test_client.py`, `test_replay.py`, `test_review_commission_2026_12_19.py` | 84 | 0 | 1 | 0 |
| `test_windows.py`, `test_doctor.py`, `test_review_line_windows_2026_12_18.py`, `test_crosscheck.py`, `test_soak.py`, `test_measure.py` | 154 | 0 | 22 | 0 |
| `test_rtsp.py`(실제 RTSP 서버와 ffmpeg) | 7 | 0 | 0 | 1 |
| `test_gige.py`(모의 GigE 카메라) | 7 | 0 | 0 | 3 |
| 합계 | 608 | 3 | 23 | 4 |

건너뛴 23건은 Windows가 필요한 7건과 별도 교차 확인 도구가 필요한 16건입니다. 실패한 4건은 다음과 같습니다.

- `integrations/tests/test_rtsp.py::test_publisher_stall_never_hands_an_old_frame_to_a_new_part[h264]`: 부품 등록 0.144초 전 사진. 이 실행에서는 지연을 재지 않았으므로 RL16이라는 것은 추정입니다. RL16의 `settle_s`가 정해지기 전에는 RTSP 시험이 간헐적으로 실패합니다.
- `integrations/tests/test_gige.py::test_exposure_gain_and_pixel_format_are_applied[Mono16]`
- `integrations/tests/test_gige.py::test_software_trigger_gives_exactly_one_frame_per_trigger`
- `integrations/tests/test_gige.py::test_free_run_stream_stop_and_restart`

GigE 시험 3건은 모의 카메라의 사진이 도착하지 않아 실패했습니다. 세 시험은 `sources.py`와 `pixels.py`만 사용하며 두 파일은 이번에 바꾸지 않았습니다. 비슷한 부하(39.8)에서 `b7b1ccc33`으로 세 시험만 한 번 실행했을 때도 세 건이 모두 같은 단언에서 실패했습니다. 부하가 낮은 상태에서는 실행하지 못했습니다.
