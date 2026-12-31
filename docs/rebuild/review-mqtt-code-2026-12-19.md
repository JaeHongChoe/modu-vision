# MQTT 결과 알림과 부품 코드 식별 독립 검토 · 2026-12-19

> **조치(가지 `JaeHongChoe/fx-mqtt-code`).** RM-1~RM-7을 모두 고쳤고 재현 시험은 표시 없이 보통 시험으로 통과합니다(본문은 그대로).
>
> - RM-1: PLC 주기는 결과 프레임을 쓴 뒤 알림을 메모리 큐에 넣기만 하고(`Outbox.submit`), 저장 스레드가 따로 저장합니다. 4초 동안 저장이 멈춰도 부품 세 개가 제때 답하고 상태 프레임 간격이 유지되는 시험(`test_outbox_stalled_for_seconds_never_delays_the_plc`)을 더했습니다. 판정 뒤 1초가 넘어 저장된 알림은 `late=true`입니다.
> - RM-2: 기한 초과, 검사 오류, 부품 번호 불일치(`part_unverified`), 사진 두 장, 대기 확인 없는 트리거(`not_armed`)는 재검, PLC 연결 문제로 결과를 전하지 못한 부품과 PLC 쓰기에 실패한 결과는 준비 안 됨(`plc_sync`)으로 알립니다. 모든 메시지에 검사 시도 식별자 `cycle`이 있습니다. 설명서에 MES 규칙(한 부품 번호는 가장 나중 메시지만 유효, 합격이 아니면 합격이 아님)을 한 문장으로 적었습니다.
> - RM-3: 대기열마다 `stream` 식별자를 만들어 모든 메시지에 순번과 함께 넣습니다.
> - RM-4: 잠금 대기 2초, 최대 3번 시도 뒤에도 저장하지 못하면 개수를 세어 로그, 게이트웨이 상태 파일(`mqtt.lost`), 점검 명령 경고, 다음 메시지의 `missed`로 알립니다. 대기열을 열지 못한 게이트웨이는 모든 알림을 잃은 것으로 세고 점검 명령이 실패합니다.
> - RM-5: 코드 문제가 있어도 불합격은 불합격으로 두고 코드 사유를 더합니다. 합격만 재검이 됩니다. 시운전의 코드 시험에는 합격 부품을 쓰도록 시운전 설명서를 고쳤습니다.
> - RM-6: pybind11, libzint, libzueci, paho-mqtt의 EDL·EPL 원문을 `integrations/DEPENDENCIES.md`에 기록했습니다.
> - RM-7: amqtt와 의존성을 Linux·Windows 시험 잠금 파일에 휠 해시로 고정하고 Windows CI 시험 설치에 포함했습니다.
> - 4절의 지켜지지 않던 두 규칙(판정 직전 늦은 두 번째 코드 사진, 서버가 다른 번호를 돌려준 합격의 MQTT 저장 거부)에 시험을 더했습니다. 시험용 포트는 운영 체제가 임시로 나눠 주는 범위 밖에서 고르고, 시험용 중계기가 자기 대상 포트를 잡으면 실패하게 해 7절의 OPC UA 포트 충돌(중계기가 게이트웨이 포트를 잡아 자기에게 연결)을 막았습니다.

> **판정: 고친 뒤 병합.** PLC에 합격이 잘못 가는 경로는 찾지 못했습니다. MQTT 저장이 PLC 주기를 멈추는 문제(RM-1)와 실패 경로의 재검이 MES에 전혀 알려지지 않는 문제(RM-2), 이 중대 결함 두 건을 병합 전에 고쳐야 합니다. 경미 결함은 다섯 건입니다.

검토 대상은 작업 가지 `feat/line-mqtt-code-identity`의 커밋 `f0cd0bd2f`이고, 비교 기준은 `rebuild/web-simple`의 `57a9a62d7`입니다(`git diff 57a9a62d7...f0cd0bd2f`). 게이트웨이의 MQTT 결과 알림(`integrations/gateway/mqtt_output.py`), 수집기의 부품 코드 판독(`integrations/collector/part_code.py`, `collector.py`), 게이트웨이의 부품 번호 결합(`gateway.py`의 `SpoolFrames.identity`, `Inspector`), SDK의 부품 번호 응답 확인(`integrations/python/modu_line/__init__.py`), 점검 명령, 잠금 파일과 설명서를 봤습니다.

- 검토자는 이 코드를 쓰지 않았습니다. 설명서와 커밋 설명의 주장은 코드와 개발 서버 시험으로 확인했습니다.
- 판단 기준은 하나입니다. **불량 부품은 합격으로 통과시키면 안 되고, 과검은 허용합니다.**
- 제품 코드는 고치지 않았습니다. 더한 것은 이 문서와 재현 시험 `integrations/tests/test_review_mqtt_code_2026_12_19.py`뿐입니다. 시험은 모두 `xfail(strict=True)`입니다. 지적을 고치면 통과로 바뀌어 실패하므로 그때 표시를 지우십시오.
- 심각도: **중대**는 불량이 통과할 수 있거나, 비밀이 새거나, PLC 응답 경로가 늦어지는 결함입니다. 나머지는 **경미**입니다.
- 위치(파일과 줄)는 `f0cd0bd2f` 기준입니다.

## 1. 결론: 고친 뒤 병합

**PLC에 합격이 가는 경로에서는 결함을 찾지 못했습니다.** 코드를 읽지 못했거나, 두 코드가 다르거나, 설정이 맞지 않거나, 서버가 부품 번호를 돌려주지 않은 부품은 모두 재검이 됩니다. 현재 기준 서버처럼 `partId`를 지우는 서버에서는 모든 합격이 `part_unverified` 재검이 되는 것도 확인했습니다(6절). 비밀 처리와 휠 해시에도 문제가 없습니다.

그러나 MQTT 쪽에 중대 결함 두 건이 있습니다. **병합 전에 고쳐야 합니다.**

- **RM-1 (중대)** PLC 주기가 MQTT 대기열의 SQLite 저장이 끝날 때까지 멈춥니다. 개발 서버 디스크에서 부품 하나당 중앙값 69 ms, 최대 172 ms 동안 PLC 상태 프레임과 하트비트 응답이 갱신되지 않습니다. 디스크가 멈추면 그 시간만큼 PLC 경로가 멈춥니다.
- **RM-2 (중대)** 기한 초과, 검사 오류, 두 번째 사진, **부품 번호 불일치**로 라인에 재검을 보낸 부품은 MQTT 알림이 전혀 없고 순번도 건너뛰지 않습니다. MES는 이 부품이 검사되었다는 사실을 알 수 없습니다. 같은 부품 번호의 이전 합격 알림이 그 번호의 마지막 기록으로 남습니다.

경미 결함 다섯 건(RM-3~RM-7)은 뒤따라 고쳐도 됩니다. RM-5(코드 문제로 모델의 불합격이 재검으로 약해짐)는 처리 방식을 정해 주셔야 합니다.

## 2. 지적 사항

| ID | 심각도 | 요약 | 재현 시험 |
| --- | --- | --- | --- |
| RM-1 | 중대 | PLC 주기가 대기열 저장(fsync)을 기다림 | `test_rm1_outbox_write_never_stalls_the_plc_cycle` |
| RM-2 | 중대 | 실패 경로의 재검은 알림이 없고 순번 공백도 없음 | `test_rm2_every_line_verdict_is_notified[inspection_error, deadline, second_frame]` |
| RM-3 | 경미 | 대기열을 새로 만들면 순번이 1부터 다시 시작하고 구별할 식별자가 없음 | `test_rm3_recreated_outbox_is_a_distinguishable_stream` |
| RM-4 | 경미 | 대기열이 0.1초 넘게 잠겨 있으면 알림이 공백 없이 사라짐 | `test_rm4_busy_outbox_does_not_lose_the_notification` |
| RM-5 | 경미 | 코드 문제가 있으면 모델의 불합격이 재검으로 바뀜 | `test_rm5_unreadable_code_keeps_a_reject` |
| RM-6 | 경미 | zxing-cpp 확장 모듈에 들어 있는 제3자 코드의 라이선스가 기록되지 않음 | `test_rm6_zxing_bundled_licences_recorded` |
| RM-7 | 경미 | 시험용 MQTT 브로커가 해시로 고정되지 않았고 Windows CI에서는 브로커 시험이 모두 건너뜀 | `test_rm7_test_broker_pinned_with_hashes` |

`--runxfail`로 돌려 아홉 건 모두 준비 단계를 통과한 뒤 마지막 제품 단언에서 실패하는 것을 확인했습니다(7절).

### RM-1 (중대) PLC 주기가 대기열 저장을 기다림

- `integrations/gateway/gateway.py:569-573`: PLC에 결과 프레임을 쓴 직후 `await asyncio.to_thread(publisher.record, *notification)`로 저장이 끝날 때까지 `serve()`가 다음 PLC 읽기, 상태 쓰기, 하트비트 응답(`status[3]`)을 하지 않습니다. 별도 스레드에서 실행되지만 `await`하므로 PLC 주기는 그동안 멈춥니다.
- `integrations/gateway/mqtt_output.py:96-97`: 저장마다 새 연결을 열고 `PRAGMA synchronous=FULL`(기본 롤백 저널)로 커밋합니다. 커밋 한 번에 fsync가 여러 번 일어납니다. 잠금 대기는 최대 0.1초입니다.
- 개발 서버(공유 디스크, 부하 약 45)에서 `Outbox.record()`를 200번 연속 호출한 결과 중앙값 **69.49 ms**, 95백분위수 92.11 ms, 최대 171.78 ms였습니다. 라인 PC의 SSD에서는 짧겠지만 Windows 백신 검사, 디스크 오류, 다른 프로그램의 잠금이 있으면 길어지고, 상한이 없습니다.
- 재현 시험은 저장이 1초 걸리는 디스크를 흉내 냅니다. `poll` 0.01초인데 결과를 쓴 뒤 상태 프레임 사이 간격이 **1.08초**가 됩니다.
- 영향: 그동안 다음 트리거를 읽지 못해 다음 부품의 검사 기한을 잡아먹고, PLC 쪽 하트비트 감시가 게이트웨이를 끊긴 것으로 볼 수 있습니다. 결과는 과검 쪽이지만 “MQTT가 PLC 경로를 늦추면 안 된다”는 결정과 어긋납니다. 기존 `test_mqtt_output.py::test_slow_broker_never_gates_the_plc`는 브로커 지연만 시험하고 저장 지연은 시험하지 않습니다.
- 권고: PLC 주기는 알림을 메모리 큐에 넣기만 하고 기다리지 않게 하십시오. 저장은 한 전용 스레드가 순서대로 하면 “PLC 응답 뒤 저장, 저장 뒤 발행” 순서와 순번 순서가 유지됩니다.

### RM-2 (중대) 실패 경로의 재검은 알림도 순번 공백도 없음

- `gateway.py:559`: 알림은 서버 판정을 그대로 PLC에 쓴 경우에만 만듭니다. 아래 경로는 라인에 재검(3)을 보내지만 알림이 없습니다.
  - 기한 초과 `E_DEADLINE`: `gateway.py:543-546`
  - 검사 중 예외 `E_FAILED`: `gateway.py:562-566`. 여기에는 **부품 번호를 확인하지 못한 합격**(`gateway.py:385`, “the pass does not name this part”)과 판정 직전에 발견한 두 번째 사진(`gateway.py:554`)이 포함됩니다.
  - 준비 확인 없이 올라온 트리거 `E_UNARMED`: `gateway.py:508`, `539`
- `mqtt_output.py:92`, `115`: 순번은 저장할 때 SQLite `AUTOINCREMENT`로 정합니다. 알림을 만들지 않은 부품에는 순번도 없으므로 공백이 생기지 않습니다. 설명서(`docs/manual/line-connection.md:285`)는 “순번이 건너뛰면 대조하라”고 하지만 이 경우 건너뛰는 순번이 없습니다. 같은 문서 291행은 서버 오류와 기한 초과에서 알림이 없을 수 있다고만 적었고, 부품 번호 불일치와 두 번째 사진은 적지 않았습니다.
- 영향: 부품 X가 한 번 합격 알림을 받은 뒤(재작업, 재투입, 재검 뒤 재검사) 같은 번호로 다시 검사되어 위 경로로 재검이 되면, MES가 가진 X의 마지막 기록은 이전 **합격**입니다. 설명서의 “누락을 합격으로 처리하지 마십시오”는 MES가 누락을 알아야 지킬 수 있습니다. 부품 코드를 쓰지 않으면 `partId`는 PLC 트리거 번호이고, 이 번호는 65,536개마다, PLC가 다시 시작할 때마다 되풀이되므로 같은 번호의 충돌은 평상시에 일어납니다.
- 재현 시험은 첫 부품 합격(알림 1건) 뒤 같은 부품 번호의 두 번째 부품을 세 실패 경로로 재검시킵니다. 라인은 재검(3)을 받지만 대기열에는 첫 합격 1건만 있습니다.
- 권고: 라인에 보낸 모든 결과(실패 경로의 재검 포함)를 트리거 번호, 가능한 경우 부품 번호, 오류 코드와 함께 알리십시오. 부품 번호를 모르면 `partId`를 비우고 재검으로 보내면 됩니다.

### RM-3 (경미) 다시 만든 대기열의 순번을 MES가 구별할 수 없음

- `mqtt_output.py:92`, `130`: 메시지에는 대기열을 구별하는 값이 없습니다. 연결 세대(`epoch`)는 내부에서 `late` 계산에만 쓰고 보내지 않습니다.
- 대기열 파일을 지우거나 백업에서 되살리거나 라인 PC를 다시 설치하면 순번이 1(또는 백업 시점)부터 다시 시작합니다. 설명서 285행대로 “같은 주제에서 같은 순번은 한 번만 반영”하는 MES는 이전 최대 순번에 이를 때까지 새 판정을 **중복으로 보고 버립니다**. 버려지는 판정에는 불합격도 있습니다. 설명서 291행은 순번이 사라진다고만 적었고 MES가 이를 알아낼 방법은 없습니다.
- 재현 시험: 대기열을 지우고 다시 만든 뒤 보낸 불합격 메시지가 이전 합격 메시지와 순번(1)이 같고, 이를 구별할 필드가 없습니다.
- 권고: 대기열을 만들 때 임의의 대기열 식별자를 저장해 모든 메시지에 넣고, MES는 (주제, 대기열 식별자, 순번)으로 중복을 거르도록 설명서를 바꾸십시오.

### RM-4 (경미) 대기열이 잠시 잠기면 알림이 공백 없이 사라짐

- `mqtt_output.py:96`: 잠금 대기가 0.1초입니다. 다른 쓰기가 0.1초 넘게 잠그면 `record()`는 `database is locked`로 실패하고, `gateway.py:570-573`은 로그만 남깁니다. 순번을 받기 전에 실패하므로 공백도 없습니다.
- 잠금을 거는 쪽의 예: 서비스가 도는 동안 점검 명령을 실행하면 `doctor.mqtt_check`가 `Outbox(settings)`를 열어 `CREATE TABLE IF NOT EXISTS`·`INSERT OR IGNORE` 쓰기 트랜잭션을 엽니다. 발행 스레드의 삭제 커밋(fsync 포함), 백업 프로그램, 백신 검사도 같습니다.
- `mqtt_output.py:103-106`: 모델 ID나 판정 기준 식별자가 없는 합격도 같은 방식으로 알림 없이 사라집니다. PLC에는 이미 합격이 갔습니다. 합격으로 읽히지는 않지만 MES는 누락을 알 수 없습니다(RM-2와 같은 이유).
- 재현 시험: 다른 연결이 0.3초 동안 배타 잠금을 잡은 사이 `record()`가 예외로 끝나고 행이 남지 않습니다.
- 권고: RM-1의 전용 저장 스레드에서 성공할 때까지 다시 시도하고, 끝내 실패하면 상태 파일에 표시하십시오.

### RM-5 (경미) 코드 문제가 있으면 모델의 불합격이 재검으로 바뀜

- `gateway.py:381-383`: `code_unreadable`, `code_conflict`, `code_configuration`이면 서버 판정과 관계없이 `verdict="재검"`으로 바꿉니다. 서버가 **불합격**을 돌려줘도 PLC에는 재검(3)이, MQTT에는 재검이 갑니다. 불합격 사유는 `reasons` 뒤쪽에만 남습니다.
- 결정 사항은 “코드를 읽지 못하면 라인은 그 부품에 합격을 받지 않는다”입니다. 불합격까지 약하게 할 이유는 없습니다. 재검대에서 사람이 모델이 찾은 불량을 놓치면 통과할 수 있으므로 기준(과검 허용, 불량 통과 금지)에 비추어 불합격을 유지하는 편이 맞습니다.
- 재현 시험: 코드가 없는 검사 사진에 서버가 불합격을 돌려주면 결과가 불합격이어야 합니다. 현재는 재검입니다.
- **결정 필요**: 코드 문제가 있을 때 불합격을 그대로 둘지(권고), 현장 운영상 재검대로 모아야 해서 재검으로 바꿀지 정해 주십시오.

### RM-6 (경미) zxing-cpp 확장 모듈의 제3자 코드 라이선스 기록 누락

- 개발 서버에서 잠금 파일 해시 그대로 받은 두 휠을 열어 확장 모듈을 문자열 검색했습니다. Linux `zxingcpp.cpython-313-x86_64-linux-gnu.so`에는 `pybind11` 12건, `libzint`·`zueci` 각 1건, Windows `zxingcpp.cp313-win_amd64.pyd`에는 `pybind11` 7건, `libzint` 1건이 있습니다. pybind11과 libzint/libzueci는 BSD-3-Clause이고 바이너리 재배포에도 저작권 고지가 필요합니다.
- 두 휠에는 Apache-2.0 `LICENSE` 하나뿐이고, `integrations/DEPENDENCIES.md:11`, `:62`와 `integrations/windows/WHEEL-NOTICES.md`도 Apache-2.0만 적었습니다.
- paho-mqtt 휠의 `licenses/LICENSE.txt`(156바이트)는 EPL-2.0과 EDL-1.0 원문을 가리키는 안내문뿐이고 원문은 휠에 없습니다. `DEPENDENCIES.md:10`, `:61`이 EDL-1.0(BSD-3-Clause)을 적용한다고 적었으므로 그 원문을 함께 보관해야 합니다.
- 권고: 두 구성품의 고지를 기록하고, 배포 묶음에 넣을 고지 원문을 정하십시오.

### RM-7 (경미) 시험용 브로커가 해시로 고정되지 않음

- `docs/rebuild/line-gateway.md`의 안내는 `pip install amqtt==0.11.3`(해시 없음, 의존 패키지 미고정)입니다. 다른 시험 도구는 `integrations/tests/constraints-windows-py313.txt`에 해시로 고정되어 있습니다.
- `integrations/tests/test_mqtt_output.py:46`은 amqtt가 없으면 브로커 시험을 건너뜁니다. Windows CI(`.github/workflows/line-windows.yml:39`, `:50`)는 시험 잠금 파일만 설치하므로 **TLS 검증, 인증, 재연결, PUBACK 유실 시험이 Windows에서 한 번도 돌지 않습니다.** Windows가 평문을 거부하는 규칙은 브로커 없이 시험되지만, Windows의 실제 TLS 연결은 확인되지 않습니다.
- 권고: amqtt와 의존 패키지를 시험 잠금 파일에 해시로 고정하고, Windows CI에서 건너뜀이 없도록 하십시오.

## 3. 확인했고 문제가 없던 것

### 3.1 PLC 합격과 부품 번호

- 코드 판독 결과는 요청 토큰(`{run}-{counter}-{seq}`, 부품마다 새 값)으로 이름 지은 파일에만 기록되고(`collector.py:107-129`), 게이트웨이는 토큰이 다르면 `code_unreadable`로 봅니다(`gateway.py:248-249`). 부품을 닫을 때 남은 코드 파일은 모두 버립니다(`gateway.py:207-211`). 부품 사이에 부품 번호가 이어지는 경로는 찾지 못했습니다.
- 코드 카메라는 검사 카메라와 같은 사진 채택 규칙을 씁니다(`collector.py:328-338`). 촬영 시각이 부품 등록보다 앞선 사진, 기한 뒤에 온 사진은 버립니다. 같은 토큰에 코드 사진이 두 번 오면 `.codeambiguous`가 생기고, 판정 직전 확인(`gateway.py:366-370`)이 재검으로 바꿉니다. 한 사진에 서로 다른 코드가 둘이면 `code_conflict`입니다(`part_code.py:13-15`).
- 코드가 없거나 읽지 못하거나 다르거나 두 설정이 다르면 사진은 서버로 보내되(`partId` 없이) 결과는 재검입니다(`gateway.py:381-383`). 합격은 서버가 돌려준 부품 번호가 보낸 번호와 정확히 같을 때만 남습니다. SDK가 먼저 확인하고(`modu_line/__init__.py:86-89`), 게이트웨이가 한 번 더 확인합니다(`gateway.py:384-385`).
- 현재 기준 서버(`partId`를 돌려주지 않음)에서는 실제 HTTP 응답으로 합격이 `part_unverified` 재검이 되는 것을 `test_soak.py::test_code_pass_requires_the_http_response_to_echo_the_identity`가 확인하고, 이번 전체 실행에서 통과했습니다. 서버가 다른 번호를 돌려주면 합격은 재검이 되고, 불합격·재검은 그대로 둡니다.
- MQTT 합격 알림은 부품 번호, 모델 ID, 판정 기준 식별자가 모두 있고 서버가 돌려준 번호가 보낸 번호와 같을 때만 저장됩니다(`mqtt_output.py:103-106`).
- 남는 위험(코드로 막을 수 없는 것): 두 부품이 한 화면에 있고 그중 하나의 코드만 읽히면 그 번호를 씁니다. 장치 시각이 없는 카메라를 하드웨어 트리거로 쓰면 도착 시각으로 판단합니다(검사 카메라도 기존부터 같습니다). 설명서에 코드 카메라의 화각에 한 부품만 들어오도록 설치하라는 문장을 더하는 것을 권합니다.

### 3.2 순서와 중복

- 순번은 SQLite `AUTOINCREMENT`라 게이트웨이를 다시 시작해도 줄지 않습니다. 한 번에 한 건만 보내고 PUBACK을 받은 뒤 지웁니다(`mqtt_output.py:121-138`). 재연결 전에 저장된 건과 대기열 뒤에 선 건은 `late=true`입니다. PUBACK을 잃으면 같은 순번이 `late=true`로 다시 갑니다(기존 시험이 실제 브로커로 확인).
- `time`은 서버의 판정 시각(없으면 저장 시각)이고 순서는 순번만 따르므로 시계가 바뀌어도 순서는 바뀌지 않습니다.
- 대기열을 다시 만드는 경우는 RM-3, 알림이 없는 부품은 RM-2를 보십시오.

### 3.3 PLC 경로 지연

- 브로커 연결, DNS 조회, TLS 핸드셰이크, PUBACK 대기는 모두 발행 스레드에서만 일어납니다(TCP 연결 3초, CONNACK·PUBACK 각 5초 제한). 시작 때 대기열을 열지 못하면 MQTT 없이 PLC 검사를 계속합니다(`gateway.py:646-652`). PLC 경로를 늦추는 것은 RM-1의 저장 대기뿐입니다.

### 3.4 비밀

- 브로커 암호는 키 파일의 `MODU_LINE_MQTT_PASSWORD`로만 받고, 설정 파일의 다른 키(암호 포함)는 거부합니다(`mqtt_output.py:21-24`). 로그와 점검 결과에는 예외 이름만 남습니다. 유언 메시지가 없고 `retain`은 거짓입니다. 클라이언트 식별자는 라이브러리가 만들고 암호와 무관합니다. 대기열 파일에는 주소, 포트, 주제, 계정 이름만 있고 암호는 없습니다. 수집기 서비스와 카메라 프로그램은 `key.env`를 읽지 않습니다.

### 3.5 Windows와 Linux 규칙

- Windows는 `key.env`의 MQTT 암호를 다른 키와 같은 방식으로 읽고 지웁니다(`windows_service.py:79-82`). 평문 연결은 Windows와 CA를 지정한 설정에서 거부하고(`mqtt_output.py:36-37`), Linux에서는 점검 명령에 경고가 나옵니다. Windows는 CA 파일과 대기열 파일(저널 포함)의 권한을 시작 전과 점검 때 확인합니다(`line_platform.py:278-284`).
- 점검 명령은 MQTT 암호가 없거나 브로커 인증·인증서 확인에 실패하거나 두 설정 파일의 `part_code`가 다르거나 `--camera`가 없으면 실패합니다. 실패를 통과로 바꾸는 경로는 찾지 못했습니다. 참고로 `part-code`와 `mqtt` 항목은 예외를 잡는 반복문 밖에서 실행되므로(`doctor.py:590-600`) 예상하지 못한 예외는 실패 행 대신 추적 정보로 끝납니다. 종료 코드는 여전히 0이 아니므로 결함으로 세지 않았습니다.

### 3.6 의존성

- 두 잠금 파일 모두 19개 판에 해시 19개입니다. 개발 서버에서 `--only-binary=:all: --require-hashes`로 Linux 설치와 Windows(`win_amd64`, CPython 3.13) 내려받기가 모두 해시 검증을 통과했습니다. zxing-cpp Linux 휠은 `manylinux_2_27/2_28`로 잠금 파일의 glibc 2.34 조건 안에 있고, 실행 의존 패키지가 없습니다. paho-mqtt는 순수 Python 휠입니다. 라이선스 기록의 빈틈은 RM-6입니다.

## 4. 안전 규칙을 지워도 통과하는 시험

개발 서버 사본에서만 규칙을 하나씩 지우고 관련 시험 35건(`test_part_code.py`, `test_mqtt_output.py`, `test_client.py`, `test_soak.py::test_code_pass_requires_the_http_response_to_echo_the_identity`)을 돌렸습니다. 기준 실행은 35건 모두 통과입니다. 저장소의 제품 코드는 바꾸지 않았고, 실행 뒤 서버 사본도 되돌렸습니다. `test_faults.py`는 한 번에 수십 분이 걸려 이 대조에서 뺐습니다.

| 지운 규칙 | 위치 | 결과 |
| --- | --- | --- |
| A. 판정 직전 확인에서 늦게 도착한 두 번째 코드 사진(`.codeambiguous`)을 재검으로 바꿈 | `gateway.py:368-370` | **35건 모두 통과.** 이 규칙을 지키는 시험이 없습니다. 기존 시험의 `duplicate` 경우는 두 번째 코드 사진이 부품 번호를 읽기 전에 도착하므로 `identity()`에서 걸립니다. |
| B. 서버가 돌려준 번호가 보낸 번호와 다른 합격은 MQTT에 저장하지 않음 | `mqtt_output.py:103-104`의 `part != decision.part_id` | **35건 모두 통과.** 시험은 번호가 없는 합격만 봅니다. |
| C. SDK가 번호를 돌려주지 않은 합격을 `part_unverified` 재검으로 바꿈 | `modu_line/__init__.py:86-89` | 2건 실패: `test_soak.py::test_code_pass_requires_the_http_response_to_echo_the_identity`가 잡습니다. 함께 실패한 `test_mqtt_output.py::test_slow_broker_never_gates_the_plc`는 SDK를 쓰지 않으므로 부하(약 40) 때문인 시간 초과로 봅니다. 이 시험은 Linux에서 서버 고정 장치가 있을 때만 돕니다. |
| D. 게이트웨이가 부품 번호를 확인하지 못한 합격을 오류로 처리 | `gateway.py:384-385` | 3건 실패: `test_part_code.py::test_code_pass_needs_the_exact_echo[None]`, `[other]`, `[7]`. |
| C와 D를 함께 | | 4건 실패(위 3건과 `test_soak.py`의 시험). Windows에서는 `test_soak.py`가 제외되므로 3건입니다. |

그 밖에 대역만 확인하는 시험:

- `test_mqtt_output.py::test_slow_broker_never_gates_the_plc`: 검사를 람다로 바꾸고 저장 지연은 넣지 않으므로 RM-1이 있어도 통과합니다.
- `test_mqtt_output.py::test_mqtt_transport_and_secret_rules[False]`: `doctor.CHECKS`와 `doctor.mqtt_check`를 바꿔 끼우므로 경고 행이 있는지만 봅니다. `mqtt_check`가 실패를 통과로 바꿔도 통과합니다.
- `test_mqtt_output.py::test_windows_mqtt_paths_checked_before_opening_the_queue`, `test_part_code.py::test_doctor_and_camera_paths[True]`: `require`와 `require_output`을 기록 함수로 바꾸므로 호출되었는지만 봅니다. 권한 판단과 “대기열을 열기 전”이라는 순서는 시험하지 않습니다.
- Windows에서는 `conftest.py`가 `test_soak.py`를 제외하고 브로커 시험은 건너뛰므로(RM-7), SDK의 부품 번호 응답 확인은 Windows에서 실제 서버 응답으로 시험되지 않습니다.

## 5. 정해 주셔야 할 것

- RM-5: 코드 문제가 있을 때 모델의 불합격을 유지할지(권고) 재검으로 모을지.
- RM-2: 실패 경로의 재검도 알릴지(권고). 알리지 않기로 하면 설명서에 “MES는 PLC 트리거 기록과 대조하지 않으면 누락을 알 수 없다”고 분명히 적고, 같은 부품 번호의 이전 합격을 쓰지 말라고 해야 합니다.

## 6. 기존 서버와의 호환

현재 기준 서버는 응답에서 `partId`를 지웁니다. 이 가지의 SDK는 부품 코드를 쓰지 않는 기존 설정에서도 트리거 번호를 `partId`로 보내고 응답에 같은 값이 있을 때만 합격을 남기므로, **서버 쪽 가지(`partId` 응답)가 병합되기 전에 이 가지를 라인 PC에 배포하면 모든 합격이 재검이 됩니다.** 안전한 쪽이고 과제 설명과 같지만, 배포 순서는 서버 먼저여야 합니다.

## 7. 실행한 시험

모두 개발 서버의 이 작업 사본에서 돌렸습니다. 시험 환경은 `constraints-linux-py313.txt`(해시 고정 19개)와 `amqtt==0.11.3`을 설치한 가상 환경입니다. H100 서버와 팀 시연 서버는 쓰지 않았습니다.

- 재현 시험만: 9건 모두 `xfailed`. `--runxfail`로 다시 돌려 아홉 건 모두 제품 단언에서 실패하는 것을 확인했습니다(RM-1 상태 프레임 간격 1.08초, RM-2 대기열 `[1] == [1, 2]` 세 경우, RM-3 식별자 없음, RM-4 `database is locked`, RM-5 `재검 == 불합격` 불일치, RM-6·RM-7 기록 없음).
- `integrations/tests` 전체(부하 약 35~40, nice 10): **458 통과, 45 건너뜀, 9 예상 실패(xfail), 1 실패**, 1,155초.
  - 실패: `integrations/tests/test_faults.py::test_missing_camera_frame_is_recheck[opcua-server]`. 시험이 빈 포트로 고른 루프백 포트에 OPC UA 서버가 `address already in use`로 열리지 못해 라인이 대기 상태에 이르지 못했습니다. 공유 서버의 포트 충돌로 보고, 이 시험 하나(8개 경우)를 따로 세 번 돌려 세 번 모두 8건 통과했습니다. 이 가지의 변경과 관계는 찾지 못했습니다.
  - 건너뜀 45건은 모두 이 환경에 없는 외부 도구 때문입니다. 독립 프로토콜 대조 도구 16건(`test_crosscheck.py` 15, `test_implicit.py` 1), 가짜 GigE 카메라 11건(`test_gige.py` 10, `test_doctor.py` 1), RTSP 서버 9건(`test_rtsp.py` 8, `test_doctor.py` 1), 오프라인 휠 폴더 2건(`test_install.py`), Windows 전용 7건(`test_windows.py`). 브로커 시험(`test_mqtt_output.py`)은 amqtt를 설치했으므로 건너뛰지 않고 통과했습니다.
- 4절의 규칙 제거 대조: 기준 35건 통과, 규칙별 결과는 4절 표와 같습니다.
- `Outbox.record()` 지연 측정: 200회, 중앙값 69.49 ms, p95 92.11 ms, 최대 171.78 ms(RM-1).
- 휠 확인: Linux 잠금 파일 설치와 Windows(`win_amd64`, CPython 3.13) 내려받기 모두 `--only-binary=:all: --require-hashes` 통과, 각 19개.
- 돌리지 않은 것: 백엔드 전체 시험(이 가지는 백엔드를 바꾸지 않음), 실물 PLC·카메라·브로커, Windows 실행, 서버 쪽 가지(`partId` 응답)와의 결합 시험.
