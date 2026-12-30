# 라인 PC 판정 경로 독립 검토 · 2026-12-20

**판정은 배포 보류입니다.** 앞 부품을 찍은 사진으로 다음 부품이 합격했습니다. 같은 부품을 다시 검사했을 때 PLC는 재검을 받았지만 MES에는 첫 합격이 유효하게 남기도 했습니다. 부품 번호가 일치한다는 서버 응답만으로는 사진과 실물의 일치까지 확인할 수 없습니다.

검토 기준은 `83a1980ad6212cfeb802c04f8db826623c11dad7`입니다. `2631b16ae..478a4aa2d`의 라인 결과 경로와 그 경로가 사용하는 기존 코드를 함께 확인했습니다. 기존 코드에서 이어진 문제도 구분해 적었습니다. 시운전 도구는 검토에서 제외했습니다. 제품 코드는 바꾸지 않았습니다.

중대는 불량품이 통과할 수 있거나 놓친 불량이 가려지는 경우입니다. 그 밖의 문제는 경미로 분류했습니다. 재현 시험은 `integrations/tests/test_crosscheck_line_2026_12_20.py`에 있습니다. 각 항목의 마지막 안전 조건만 `strict=True, raises=Finding`으로 표시했습니다. 사진 생성, 서버 연결, 시험 준비 단계의 예외는 예상 실패로 처리하지 않습니다.

## PLC가 검사한 부품과 사진

| 번호 | 심각도 | 재현 결과 및 근거 |
| --- | --- | --- |
| L1 | 중대 | 1번이 촬영 후 시간 초과로 닫혔습니다. 2번이 등록된 뒤 코드 카메라는 새 번호를 전달했고, 검사 카메라는 **1번 때 찍은 첫 프레임**을 뒤늦게 전달했습니다. 서버는 옛 사진과 새 번호를 함께 받았고 PLC는 2번 합격을 받았습니다. 기존 시각 보정은 첫 프레임의 지연 전체를 보정값으로 삼고 하드웨어 트리거는 시각 안정 여부를 확인하지 않습니다. `integrations/collector/collector.py:170–186,328–338,346–367`, `integrations/gateway/gateway.py:245–270,384–402`. 시험 `test_previous_exposure_after_timeout`. |
| L2 | 중대 | 최종 확인 직후에도 수집기가 읽는 등록 파일에 같은 토큰이 살아 있습니다. 이때 다른 사진을 넣으면 검사 카메라와 코드 카메라 모두 두 번째 사진 표시를 남겼는데, 종료 처리가 그 표시를 치우고 PLC에 합격을 썼습니다. 종료 함수 진입 시점에 실제 수집기 쓰기를 끼워 넣어 순서를 고정했습니다. `integrations/collector/collector.py:107–115,131–135`, `integrations/gateway/gateway.py:214–229,378–382,600–620`. 시험 `test_second_frame_during_close` 두 경우. |
| L3 | 중대 | 서버가 기한 안에 답했어도 등록 해제와 파일 정리가 끝난 시점에는 기한을 넘길 수 있습니다. 종료를 기한보다 30 ms 늦춰 보니 그 뒤에야 PLC 합격 쓰기가 시작됐습니다. 검사 완료 확인 전에 한 번 기한을 비교하고 전송 직전에는 다시 확인하지 않습니다. `integrations/gateway/gateway.py:214–229,588–607,619–620`. 시험 `test_deadline_during_disarm`. |
| L4 | 중대 | 기존 파일 방식에서 재시작 전에 남은 사진만 두고 새 촬영 없이 같은 트리거를 올려도 합격했습니다. 폴더에 `{trigger}`가 있으면 치환 전 폴더를 검색하고, 파일명에 대괄호가 있으면 정리할 때만 패턴 문자로 해석합니다. 읽을 때는 실제 경로를 씁니다. `integrations/gateway/gateway.py:90–95,297–313,334–345`. Windows의 폴더 치환은 `integrations/gateway/line_platform.py:307–310`에서 거부합니다. 시험 `test_restart_trigger_template`. |
| L11 | 중대 | 한 사진에 문자 인코딩을 명시한 QR 코드 두 개를 넣었습니다. 판독기가 구별한 두 문자열은 `Ã©`와 `é`였지만 원시 바이트는 둘 다 `C3 A9`였습니다. 두 코드를 모두 UTF-8로 변환하고 집합으로 합쳐 한 번호로 합격했습니다. 명시된 인코딩이 UTF-8이 아닌 표식도 충돌로 잡히지 않습니다. `integrations/collector/part_code.py:10–19`, `integrations/collector/collector.py:119–128`. 시험 `test_two_different_codes_same_octets`. |
| L12 | 중대 | 기존 HTTP 사진 주소에서 `#` 뒤에만 `{trigger}`를 넣어도 설정이 통과합니다. 두 트리거 모두 시험 카메라에 같은 경로를 요청했고 이전 사진으로 다음 부품이 합격했습니다. 식별자가 서버까지 전달되지 않습니다. `integrations/gateway/gateway.py:90–95,347–359`. Windows는 `integrations/gateway/line_platform.py:233–237`에서 HTTP 사진 주소를 금지합니다. 시험 `test_http_camera_fragment`. |

## MES가 적용하는 최종 판정

[연결 설명서](../manual/line-connection.md) 281–297행에 따라 같은 부품 번호에서는 같은 `stream`의 가장 큰 `sequence`를 사용했습니다. 재검·불합격·준비 안 됨은 통과시키지 않고, 지연된 합격을 현재 부품에 적용하지 않았습니다.

| 번호 | 심각도 | 재현 결과 및 근거 |
| --- | --- | --- |
| L5 | 중대 | 같은 QR 번호 X를 두 번 보냈습니다. 첫 응답은 X로 합격했고 두 번째 응답은 Y 또는 빈 번호였습니다. 클라이언트는 두 번째 합격을 재검으로 바꿨습니다. 그러나 게이트웨이는 자신이 읽은 X 대신 응답에 담긴 번호를 알림에 썼습니다. X의 가장 큰 순번은 여전히 첫 합격입니다. `integrations/python/modu_line/__init__.py:81–91`, `integrations/gateway/gateway.py:386–388,505–515,605`, `integrations/gateway/mqtt_output.py:125–134`. 시험 `test_latest_for_part_after_wrong_echo`. |
| L6 | 중대 | 부품 코드를 쓰지 않을 때는 트리거가 부품 번호입니다. 사진이 오지 않으면 트리거가 7이어도 시간 초과 재검의 `partId`가 비어 있어 7의 이전 합격을 갱신하지 못합니다. 식별자를 사진을 가져온 뒤에만 채웁니다. `integrations/gateway/gateway.py:112–117,240–244,384–387,513–515,588–593`. 시험 `test_no_code_timeout_has_trigger_identity`. |
| L7 | 중대 | SQLite 읽기 트랜잭션으로 저장 완료를 1초 넘게 지연했습니다. 같은 부품의 다음 불합격까지 저장한 뒤 발행했는데 앞선 합격이 `late=false`였습니다. 저장 시작 전에만 경과 시간을 검사하고 발행 시점에는 연결 식별자만 비교합니다. 최신 불합격이 도착하기 전까지 오래된 합격이 현재 결과로 보입니다. `integrations/gateway/mqtt_output.py:136–154,203–215`. 시험 `test_late_commit_before_newer_reject`. |
| L8 | 중대 | 기록 스레드를 멈춘 채 대기열을 한 칸으로 줄여 1·2번 합격 뒤 3번 불합격을 누락시켰습니다. 4번을 추가하자 1·2·4번의 `missed`는 각각 1·0·0이었습니다. 실제 누락 직후인 4번에는 대조하라는 신호가 없었습니다. 기록 시 전역 누락 수를 먼저 꺼내는 구조입니다. `integrations/gateway/mqtt_output.py:142–153,160–169,182–188`. 시험 `test_overflow_location`. |
| L10 | 중대 | 상태 파일과 대기열에 같은 한글·공백 경로를 지정해도 설정이 통과합니다. 확인 응답을 받지 못한 불합격 한 건이 있던 데이터베이스가 첫 상태 저장으로 JSON 파일로 교체됐습니다. `integrations/gateway/gateway.py:87–89,431–445,621–624,705–717`, `integrations/gateway/mqtt_output.py:24–46`. 시험 `test_outbox_and_status_file_alias`. |
| L14 | 중대 | 판정이 준비된 뒤 PLC 쓰기 완료를 1초 넘게 늦춰도 합격 알림이 `late=false`였습니다. L7과 달리 SQLite는 즉시 저장했습니다. 전송이 끝난 뒤에야 지연 시간 측정을 시작합니다. `integrations/gateway/gateway.py:505–520,605–620`, `integrations/gateway/mqtt_output.py:147–149,167`. 시험 `test_late_plc_ack_before_submit`. |
| L15 | 경미 | 검사 사진 두 장이 읽기 전에 도착하면 안전하게 재검하지만 사유가 `second_frame` 대신 `inspection_error`입니다. 같은 표시를 읽는 시점에 따라 일반 예외와 사유가 있는 예외로 갈립니다. `integrations/gateway/gateway.py:273–278,389–390,600–601,614–617`. 시험 `test_early_second_photo_reason`. |

## PLC 주기와 운영체제

- **L9 · 경미**. 대기열을 열 수 없는 상태와 가득 찬 상태에서 손실 로그 쓰기를 320 ms 동안 막았습니다. 결과 프레임은 먼저 갔지만 그다음 상태 프레임 간격이 200 ms 감시 기한을 넘었습니다. 두 경로 모두 PLC 스레드에서 로그를 씁니다. `integrations/gateway/gateway.py:517–523,619–625`, `integrations/gateway/mqtt_output.py:160–169,182–188,262–267`. 시험 `test_logging_on_plc_thread` 두 경우.
- **L13 · 경미**. 관리자와 시스템에만 권한을 준 폴더를 Windows 접근 제어 목록으로 모의했습니다. 게이트웨이 서비스에 대기열 파일 생성 권한이 없어도 관리자 권한의 점검은 통과했습니다. 경로 보호 검사에서 서비스의 수정 권한까지 요구하는 곳은 스풀뿐입니다. MQTT 점검은 점검 명령을 실행한 계정으로 대기열을 엽니다. `integrations/gateway/line_platform.py:114–130,271–284`, `integrations/gateway/doctor.py:557–569`. 시험 `test_windows_doctor_outbox_without_service_access`. 브로커 연결은 성공으로 가정했습니다. 실제 Windows 서비스에서의 실행 결과는 아닙니다.

정상 경로에서 브로커 주소 조회와 TLS 연결은 전송 스레드가 맡고, SQLite 기록은 별도 기록 스레드가 맡습니다. PLC 주기에서 직접 이 작업을 기다리는 호출은 찾지 못했습니다. 다만 시작할 때 대기열을 여는 작업은 PLC 연결보다 먼저 실행됩니다. 송신 스레드가 공유하는 로그 출력이 막히거나 같은 디스크의 상태·사진 쓰기가 늦어지는 상황까지 격리되지는 않습니다. 근거는 `integrations/gateway/mqtt_output.py:55–75,87–121,160–180,223–236` 및 `integrations/gateway/gateway.py:619–625,693–725`입니다.

## 반대 사례와 한계

- `test_late_answer_and_old_spool_do_not_pass`에서 일반 스풀의 이전 사진은 시작할 때 격리됐습니다. 기한 250 ms 뒤에 도착한 서버 합격 응답은 PLC와 알림의 재검을 뒤집지 못했습니다. L3은 서버가 제때 답한 뒤 정리가 늦어진 경우입니다.
- `test_restart_replay_does_not_supersede_latest`에서 같은 부품의 합격과 불합격을 저장하고 대기열을 다시 열었습니다. 두 건 모두 지연으로 발행됐습니다. 첫 메시지를 중복 적용해 보아도 최대 순번은 불합격이었습니다. `test_mqtt_output.py:105–152`의 실제 루프백 TLS 브로커 중단 및 확인 응답 유실 시험도 함께 실행했습니다.
- `test_crash_after_plc_before_handover`는 별도 프로세스가 불합격을 PLC에 쓴 다음 기록 스레드로 넘기기 직전에 강제 종료됩니다. 다시 열면 앞선 합격만 지연으로 남습니다. 설명서 297행에 명시된 유실 구간입니다. 지연 알림을 현재 부품에 적용하지 않는 조건에서 이를 별도 결함으로 세지 않았습니다.
- L5는 로컬 HTTP 응답과 TLS 브로커 수신까지 확인했습니다. 두 메시지의 순번은 1과 2였고 둘 다 지연 표시가 없었습니다. L7과 L14는 실제 SQLite 저장과 전송 함수를 사용하고 브로커 확인 응답을 모의했습니다. L9는 디스크 부족에 해당하는 예외와 대기열 포화, 지연되는 로그 출력을 주입했습니다. 개발 서버의 디스크를 실제로 채우거나 외부 DNS를 변경하지 않았습니다.
- 별도로 QR·DataMatrix·Code 128을 두 개씩 조합한 합성 사진 9종은 서로 다른 일반 문자열을 모두 충돌로 처리했습니다. L11은 문자 인코딩을 명시한 표식에 한정한 재현입니다. 한글과 공백이 있는 경로에서 L4와 L10을 확인했습니다. 실제 PLC, 현장 카메라, 외부 MES, Windows 서비스 계정, 전원 차단 장비는 사용하지 않았습니다.

## 안전 조건을 없애도 통과하는 기존 시험

기존 파일은 그대로 두고 별도의 시험 프로세스 안에서만 세 조건을 동시에 바꿨습니다. `Inspector.confirm`은 항상 참을 반환하게 했고, 합격 외 모든 알림의 `partId`를 지웠고, 저장 지연 판정 기준은 무한대로 늘렸습니다.

| 시험과 근거 | 놓치는 조건 |
| --- | --- |
| `integrations/tests/test_part_code.py:56–91`의 `test_http_inspection_and_code_binding` | 9개 경우 모두 판정 후 확인이 참인 상황만 다룹니다. 마지막 확인 뒤 새로 생긴 두 번째 사진 표시를 닫기 전에 반영하는지는 알 수 없습니다. |
| `integrations/tests/test_review_mqtt_code_2026_12_19.py:115–154`의 `test_rm2_every_line_verdict_is_notified` | 3개 경우 모두 트리거 목록과 마지막 재검만 확인합니다. 재검이 첫 합격과 같은 부품 번호에 기록됐는지 확인하지 않습니다. |
| `integrations/tests/test_mqtt_output.py:422–436`의 `test_unarmed_trigger_is_notified` | 트리거와 재검 사유만 대조합니다. |
| `integrations/tests/test_mqtt_output.py:330–363`의 `test_outbox_stalled_for_seconds_never_delays_the_plc` | 전송 스레드를 시작하지 않아 처음부터 연결 식별자가 비어 있습니다. 지연 판정을 없애도 저장된 식별자가 비어 있다는 검사가 통과합니다. |

또한 `integrations/tests/test_collector.py:197–211`은 시각 보정을 위해 미리 다섯 장을 넣습니다. L1의 첫 장 지연은 이 조건에서 발생하지 않습니다. `integrations/tests/test_part_code.py:201–223`은 두 번째 코드가 도착한 뒤 확인 함수를 한 번 더 부릅니다. 실제 PLC 경로의 L2에서는 그 호출이 없습니다.

위 세 조건을 동시에 약화한 개발 서버 실행에서 **14건이 모두 통과**했습니다. 수정은 그 프로세스 종료와 함께 사라졌습니다. 전체 시험은 원래 제품 코드로 실행했습니다.

## 실행 결과

중대 12건, 경미 3건입니다. 매개변수를 나눈 재현 시험은 총 19건입니다. 개발 서버의 Linux 환경에서 시험한 HEAD는 `2c0199b08b85f4119a6248f92486bf0fca956d2d`입니다. 이 커밋은 기준 커밋에 시험 파일만 추가합니다.

| 범위 | 통과 | 건너뜀 | 일반 실패 | 예상 실패 | 경고 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 새 파일 단독 | 3 | 0 | 0 | 19 | 1 |
| `integrations/tests` 전체 | 505 | 43 | 0 | 26 | 3 |
| 안전 조건을 약화한 별도 시험 | 14 | 0 | 0 | 0 | 0 |

전체 574건은 1,069.34초가 걸렸습니다. 예상 실패 26건 중 기존 시험이 7건입니다. 건너뛴 43건은 독립 프로토콜 도구 미설정 16건, 가상 GigE 장치 및 생산자 미설정 11건, RTSP 시험 도구 미설정 9건, Windows 전용 7건입니다. 개발 서버에 해시를 고정한 게이트웨이 및 시험 의존성을 설치하고 오프라인 설치 시험용 휠을 준비한 뒤 다음 명령을 실행했습니다.

```sh
export MODU_WHEELS="$TMPDIR/line-wheels" OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
sh integrations/tests/server-test.sh -q -rsf --tb=short integrations/tests --basetemp="$TMPDIR/line-full"
```

초안에서 `integrations/tests/test_crosscheck_line_2026_12_20.py::test_late_answer_and_old_spool_do_not_pass`가 한 번 실패했습니다. 시험 서버에서 지연 시간만 설정하고 지연 모드를 켜지 않아 즉시 답한 것이 원인이었습니다. 시험 설정을 바로잡은 뒤 단독 실행과 전체 실행에서 통과했습니다.

시험을 위해 시작한 설치·검사 프로세스, 루프백 HTTP 서버와 MQTT 브로커, 강제 종료 시험의 자식 프로세스가 모두 종료됐습니다. 전체 시험과 별도 시험이 끝날 때 작업 폴더 기준으로 프로세스를 조회해 조회용 셸과 필터만 남은 것을 확인했습니다. 개발 서버의 작업 폴더와 임시 폴더는 `mvr --drop`으로 삭제했습니다.

## 조치: 대기열과 알림(L5–L10, L13, L14)

아래 여덟 항목의 재현 시험 열 건에서 예상 실패 표시를 지웠고, 모두 그대로 통과합니다.

- **L5, L6**: 모든 알림의 `partId`는 게이트웨이 자신의 식별자입니다. 부품 코드를 쓰면 게이트웨이가 읽은 코드, 쓰지 않으면 트리거 번호이며 서버가 돌려준 번호는 쓰지 않습니다. 합격·불합격 판정뿐 아니라 기한 초과, 검사 오류, `second_frame`, `camera_clock_unverified`, 대기 확인 없는 트리거, 준비 안 됨에도 같은 규칙을 적용합니다. 코드를 쓰는데 코드를 읽기 전에 끝난 결과는 비어 있습니다.
- **L7, L14**: 지연은 판정이 준비된 때부터 발행 직전까지 잽니다. 대기열 행에 준비 시각을 저장하고 저장할 때와 발행할 때 모두 확인하므로 PLC 쓰기, 저장, 브로커 지연이 모두 포함됩니다. 1초를 넘긴 합격은 `late=true`이며 설명서는 지연된 합격을 적용하지 않도록 정합니다.
- **L8**: `missed`는 실제 누락 직후 처음 제출되거나 저장된 메시지에 한 번 담깁니다. 대기열 앞에서 잃은 건은 다음 제출 건이, 저장 스레드에서 잃은 건은 그 스레드가 다음에 저장하는 건이 알립니다. 설명서에 `missed`가 0보다 크면 어떤 합격도 적용하기 전에 게이트웨이 상태와 PLC 기록으로 대조하도록 적었습니다.
- **L9**: 대기열의 손실 로그는 별도 스레드가 씁니다. PLC 주기에서는 로그를 쓰지 않고, 제출 실패는 상태 파일의 개수로만 남깁니다.
- **L10**: 설정은 상태 파일(임시 파일 포함), 대기열(SQLite 부속 파일 포함), 스풀 폴더가 서로 같거나 스풀 안에 있으면 거부합니다. 링크, 짧은 이름, 대소문자, 유니코드 형식을 풀어 비교합니다. 이에 맞춰 시험 도우미의 대기열을 스풀로 쓰는 임시 폴더 옆 폴더로 옮겼습니다.
- **L13**: Windows 점검 명령은 대기열 폴더와 기존 대기열 파일에서 게이트웨이 서비스 계정(`NT SERVICE\ModuLine`) 자체의 수정 권한을 확인합니다. 점검을 실행한 관리자 계정의 권한은 근거가 되지 않습니다.
- **약한 시험 세 건**: `test_rm2_every_line_verdict_is_notified`는 재검이 앞선 합격과 같은 부품 번호로 기록되었는지, `test_unarmed_trigger_is_notified`는 트리거 번호가 부품 번호로 들어갔는지, `test_outbox_stalled_for_seconds_never_delays_the_plc`는 발행 스레드가 연결된 상태에서도 늦게 저장된 행이 현재 건으로 남지 않는지 확인합니다. 개발 서버의 작업 사본에서만 조건을 없애 확인했습니다. 판정 없는 알림의 부품 번호를 지우면 앞의 두 시험 네 건이 실패하고, 저장 시 지연 확인을 없애면 세 번째 시험이 실패합니다. 되돌린 뒤 다섯 건 모두 통과했습니다.

