# 라인 PC와 PLC에서 사진 한 장 검사하기

라인 PC가 사진을 이미 가지고 있으면 SDK(`integrations/python`, `integrations/dotnet/Modu.Line`, `integrations/cpp/inspect.cpp`)로 추론 API를 바로 호출합니다. PLC가 검사 시점을 결정하는 설비에는 같은 라인 PC에서 카메라 수집기(`integrations/collector/collector.py`, `modu-collector.service`)와 PLC 게이트웨이(`integrations/gateway/gateway.py`, `modu-line.service`) 두 독립 프로세스를 함께 실행해 같은 단조 시계(`time.monotonic()`)와 스풀 폴더로 부품과 사진을 묶습니다(수집기를 쓰지 않을 때만 게이트웨이의 `image` 경로·URL을 사용). 두 프로그램은 자체 판정을 만들지 않으며 프로젝트에 발급한 라인 키(`MODU_LINE_KEY`)로 공개 추론 API를 호출합니다. 생산 설비, 실물 PLC, 현장 카메라와 배출기는 이번 서버 시험에 사용하지 않았습니다.

## 연결과 설치

Windows 10/11 x64에서는 [설명서 2절의 Windows 절차](../manual/line-connection.md#2-설치)와 [Windows 점검표](line-windows.md)를 따릅니다. Windows 서비스 중지 시에도 게이트웨이가 비준비 프레임을 쓰고 진행 중인 요청을 정리합니다. 아래 설치 예시와 서버 검증 기록은 Linux 기준입니다.

[라인 연결 설명서 2절 설치](../manual/line-connection.md#2-설치)에 따라 같은 라인 PC에 카메라 수집기와 PLC 게이트웨이를 설치합니다. 그 절에 있는 해시 고정 휠 19개(`integrations/gateway/constraints-linux-py313.txt`)의 오프라인 설치 명령, 파일 권한(`site.toml`·`camera.toml`·`key.env` 0600, `modu-line.service`·`modu-collector.service` 0644)과 서비스 시작 순서를 따르십시오. Python SDK(`integrations/python/modu_line`)는 별도 패키지 빌드 없이 `$HOME/.local/share/modu-line/gateway/modu_line`으로 복사됩니다. [사용한 의존성](../../integrations/DEPENDENCIES.md)에서 배포본의 파일 내역을 확인할 수 있습니다.

1. [라인 API 키와 장비 연결](../manual/administrator.md#4-라인-api-키와-장비-연결)에서 지정한 운영 모델과 프로젝트를 확인하고 라인 키를 발급해 `$HOME/.config/modu-line/key.env`에 `MODU_LINE_KEY=` 한 줄로 저장합니다(권한 0600). 서명·암호화 OPC UA를 쓰면 같은 `key.env`에 `MODU_LINE_PLC_PASSWORD=`도 넣습니다. RTSP·ONVIF 카메라 암호는 `$HOME/.config/modu-line/camera.env`(권한 0600)의 `MODU_CAMERA_PASSWORD=`에 둡니다. 점검 명령은 `key.env`와 같은 폴더의 `camera.env`(`--camera-env`로 다른 위치 지정)를 수집기 서비스처럼 읽고, 서명·암호화 OPC UA에서 `MODU_LINE_PLC_PASSWORD`가 `key.env`에 없으면 `key-file` 항목이 실패합니다. HTTPS 서버의 인증서 이름과 신뢰할 CA 파일(`certificate`, 생략 시 운영 체제 신뢰 저장소)을 확인합니다.
2. [수집기 설정](../manual/line-connection.md#3-카메라-수집기-설정)(`camera.toml`)과 [게이트웨이 설정](../manual/line-connection.md#4-plc-게이트웨이-설정)(`site.toml`)을 확인하고 [점검 명령](../manual/line-connection.md#5-점검-명령)(`doctor.py site.toml --camera camera.toml`)을 실행합니다. PLC에 맞는 통신 방식(`mode` 8종)과 주소는 [PLC 연결](../manual/line-connection.md#6-plc-연결)을 참조하십시오.
3. 게이트웨이의 사진 입력은 `spool`과 `image` 중 **하나만** 설정합니다.
   - **카메라 수집기(`spool`, 기본)**: 수집기와 같은 절대 스풀 경로(기본 `/home/LINE_USER/.local/state/modu-line/spool`)를 지정합니다. PLC가 트리거를 올리면 게이트웨이가 발생별 고유 토큰(`{실행}-{순번}-{부품}`)을 `armed.json`에 기록한 뒤 `검사 중`을 1로 알립니다. 하드웨어 트리거 카메라는 PLC가 `검사 중` 1을 확인한 뒤 촬영 신호를 한 번 내고, 소프트웨어 트리거와 자유 촬영(`settle_s`)은 수집기가 등록 이후 사진만 `<token>.jpg`로 전달합니다(`mirror_folder`를 지정하면 실시간 검사 감시 폴더에도 사본 저장).
   - **외부 사진 경로(`image`, 수집기 미사용)**: `{trigger}`가 한 번 포함된 절대 파일 경로 또는 HTTP/HTTPS URL을 지정합니다(최대 32 MiB). 파일 방식은 먼저 임시 이름으로 쓰고 저장을 마친 뒤 최종 이름으로 한 번에 바꿉니다. 게이트웨이는 읽은 파일을 즉시 `inspected/`로(기동 시 남아 있거나 미검사로 닫힌 파일은 `discarded/`로, 각각 최근 `keep_frames`개 기본 200개 보존) 옮기므로 PLC가 번호를 재사용하기 전에는 반드시 새 사진을 발행합니다. URL 방식도 부품 번호별로 완성된 원본 한 장을 반환해야 합니다. [시운전 체크리스트](../manual/line-connection.md#8-시운전-체크리스트)로 사진과 실제 부품이 일치하는지 대조하십시오.

## PLC 주소표

모든 방식에서 PLC는 명령 2워드를 쓰고 게이트웨이는 상태 13워드를 씁니다. 게이트웨이는 PLC의 명령 워드를 쓰지 않습니다. 각 워드는 0~65535 범위의 16비트 값입니다(OPC UA는 `UInt16`, EtherNet/IP 명시적 태그와 암시적 조립체는 같은 16비트 비트열을 담는 부호 있는 16비트 `INT`).

- **Modbus TCP (`modbus-server`, `modbus-client`)**: 장치 번호는 1이며 주소는 **PDU 기준 0부터** 표시합니다. 장비 설정 프로그램이 40001/30001 표기를 쓰면 HR 0은 40001, IR 0은 30001입니다. `modbus-server`는 PLC가 게이트웨이에 접속해 명령을 FC16으로 함께 쓰고 상태를 FC04로 13워드 읽습니다. `modbus-client`는 게이트웨이가 PLC에 접속해 HR 0부터 2워드를 FC03으로 읽고 HR 2부터 13워드를 FC16으로 씁니다.
- **OPC UA (`opcua-server`)**: 종단점은 `opc.tcp://GATEWAY:PORT/modu/`, 네임스페이스 URI는 `urn:modu:line:v1`(접속 시 URI로 인덱스 조회)이며 문자열 NodeId `Command`는 `UInt16[2]`, `Status`는 `UInt16[13]`입니다. 구독 또는 읽기에서 배열 전체의 한 샘플을 사용합니다. `opcua_certificate`·`opcua_key`·`opcua_trust`를 비우면 설비 전용망용 익명 서버로 동작하고, 세 항목과 `key.env`의 `MODU_LINE_PLC_PASSWORD`를 설정하면 `Basic256Sha256` 서명·암호화 채널에서 신뢰 폴더(`opcua_trust`)의 유효한 클라이언트 인증서와 사용자 `plc`만 허용합니다([설명서 6.3절](../manual/line-connection.md#63-opc-ua)).
- **MELSEC·XGT·EtherNet/IP (`melsec-3e`, `melsec-3e-ascii`, `xgt-fenet`, `ethernet-ip`, `ethernet-ip-io`)**: 아래 방식별 주소표를 따르며, 명시적 주소 방식 4종은 `site.toml`의 `command`, `status`(및 EtherNet/IP `route`)로 주소를 바꿀 수 있습니다.

| 항목 | `modbus-server` | `modbus-client` | `opcua-server` | 값 |
|---|---|---|---|---|
| 트리거 | HR 0 | HR 0 | `Command[0]` | 0 대기, 1~65535 부품 번호 |
| PLC 하트비트 | HR 1 | HR 1 | `Command[1]` | 일정 주기로 증가, 65535 다음 0 |
| 응답 번호 | IR 0 | HR 2 | `Status[0]` | 이 상태가 가리키는 트리거 |
| 검사 중 | IR 1 | HR 3 | `Status[1]` | 1 검사 중, 0 완료 또는 대기 |
| 결과 코드 | IR 2 | HR 4 | `Status[2]` | 1 합격, 2 불합격, 3 재검 |
| 게이트웨이 하트비트 | IR 3 | HR 5 | `Status[3]` | 정상 순회마다 1 증가, 16비트 순환 |
| 오류 코드 | IR 4 | HR 6 | `Status[4]` | 아래 오류 표 참조 |
| 최근 결정 ID | IR 5~12 | HR 7~14 | `Status[5..12]` | 128비트를 상위 워드부터 저장. 각 워드를 4자리 16진수로 이어 붙이면 API `decisionId` |

| `mode` | 역할·기본 포트 | 명령 2워드(PLC 쓰기) | 상태 13워드(게이트웨이 쓰기) | 설정 키·비고 |
|---|---|---|---|---|
| `modbus-server` | 게이트웨이 TCP 서버 | 게이트웨이 HR 0~1 (FC16) | 게이트웨이 IR 0~12 (FC04) | 장치 번호 1, PDU 0 기준(`example.toml` 예시 포트 1502) |
| `modbus-client` | 게이트웨이가 PLC 접속 | PLC HR 0~1 (FC03 읽기) | PLC HR 2~14 (FC16 쓰기) | 장치 번호 1 |
| `opcua-server` | 게이트웨이 TCP 서버 | `Command` `UInt16[2]` | `Status` `UInt16[13]` | `opc.tcp://GATEWAY:PORT/modu/`, 익명 또는 `Basic256Sha256` 서명·암호화 |
| `melsec-3e`, `melsec-3e-ascii` | 게이트웨이가 PLC 접속(예: TCP 5000) | 기본 `D100`~`D101` | 기본 `D102`~`D114` | `command`, `status` 변경 가능(`D`, `W`, `R`, `ZR` 및 16배수 비트 장치), 일괄 읽기 `0401`·쓰기 `1401` |
| `xgt-fenet` | 게이트웨이가 PLC 접속(TCP 2004) | 기본 `%DB200`~`%DB203` (`%DW100`~`%DW101`) | 기본 `%DB204`~`%DB229` (`%DW102`~`%DW114`) | `command`, `status` 연속 바이트 주소(`%DB…`, `%MB…` 등) |
| `ethernet-ip` | 게이트웨이가 PLC 접속(TCP 44818) | 기본 태그 `ModuCommand` `INT[2]` | 기본 태그 `ModuStatus` `INT[13]` | `command`, `status`, 백플레인 `route`(기본 `"1,0"`, 경로 없으면 `""`) |
| `ethernet-ip-io` | 게이트웨이 어댑터(TCP `port` 예: 44818, UDP `io_port` 기본 2222) | 출력 조립체 `150`, `INT` 2개(32비트 Run/Idle 헤더 뒤) | 입력 조립체 `100`, `INT` 13개 | 구성 조립체 `151`(크기 0), 입력 유니캐스트, 전자 키 미사용, 제조사 번호 0 |

재시작 시 최근 결정 ID는 0입니다. 결정 응답을 받으면 새 ID로 바뀌며 같은 연결의 대기 중에도 보존합니다. 부품 번호에 응답하는 프레임에는 그 부품의 ID만 쓰므로 기한 초과, 검사 오류, 대기 확인 없는 트리거의 프레임에서는 0입니다. 현재 부품에 대한 정상 완료(`검사 중 = 0`, `오류 코드 = 0`) 프레임에서만 해당 ID를 사용합니다.

## PLC 한 사이클

- 기본 `poll` 0.05초(`0.01 <= poll < watchdog / 3`), `watchdog` 2초(`0.1 ~ 30`), `deadline` 7초(`poll < deadline <= 120`)입니다. `send_margin`(기본 0.3초와 `deadline`의 10분의 1 중 작은 값)만큼 먼저 촬영 대기, 요청, 합격 쓰기를 끝내며, 그때까지 PLC가 확인하지 않은 합격은 기한 초과 재검으로 기록합니다. PLC는 트리거와 관계없이 예를 들어 250 ms마다 하트비트를 증가시킵니다. PLC 자체에도 게이트웨이 하트비트 감시 타이머와 부품별 완료 타이머(`deadline`보다 길고 배출기 이동 시간보다 짧게)를 둡니다.
- 기동·복구 시 배출 분기를 재검으로 두고 트리거 0을 씁니다. 연결한 뒤 게이트웨이 하트비트가 실제로 변하고 응답 번호 0, 검사 중 0, 오류 0인 대기 확인을 받아야 합니다(게이트웨이가 `SIGTERM`으로 정상 정지할 때는 `[0, 0, 3, 0, 1, …]` 비준비 프레임을 남깁니다).
- 부품이 촬영 위치에 오면 다음 부품 번호를 쓰고 완료를 받을 때까지 유지합니다. 짧은 펄스는 사용할 수 없으며 한 번에 한 부품만 검사합니다. 수집기(`spool`)의 하드웨어 트리거 카메라는 `응답 번호 = 부품 번호`이고 `검사 중 = 1`이 처음 참이 된 스캔에서 카메라 트리거를 한 번 내고, `image` 방식은 트리거에 대응하는 사진이 기한 안에 완성되어야 합니다.
- PLC가 보관한 미완료 번호와 응답 번호가 같고, 검사 중 0, 오류 0, 하트비트 정상이며 해당 부품의 기한 안일 때만 결과를 **한 번** 소비합니다. 결과 1이면 합격, 2이면 불합격, 3 및 그 밖의 값(또는 오류 코드가 0이 아닌 모든 경우)이면 재검으로 보냅니다. 매 스캔에서 유지된 합격 값을 반복 소비하면 안 됩니다.
- 부품별 기한 초과, 연결 중단, 하트비트 정체는 **PLC 자체에서 재검을 확정**합니다. 뒤늦은 합격 응답은 폐기합니다. 게이트웨이는 끊어진 케이블을 통해 PLC 메모리를 갱신할 수 없습니다.
- 완료 후 트리거를 0으로 내리고 다음 대기 확인을 받습니다. 대기 확인 없이 다음 번호를 올리거나 게이트웨이 기동 시 이미 트리거가 올라와 있으면 게이트웨이는 해당 번호에 오류 2와 재검(3)을 내고 재동기화를 기다립니다.

| 오류 | 현상 | 작업자 조치 |
|---|---|---|
| 0 | 통신 정상. 결과 코드 3이면 모델 또는 정책이 재검으로 판정함 | 결과 코드와 서버 결정 기록의 `reasons` 확인 |
| 1 | 기동·연결 복구·PLC 하트비트 정체 또는 이전 요청 정리 중 | 현재 부품 재검. 트리거 0 대기와 양방향 하트비트·서비스 상태 확인 |
| 2 | 대기 확인 없이 새 트리거가 올라왔거나 게이트웨이 기동 때 트리거가 이미 올라와 있었음 | 현재 부품 재검. 트리거를 0으로 내리고 대기 확인 후 올리는지 래더 순서 확인 |
| 3 | 부품 완료 기한(`deadline`) 초과(카메라 사진 미도착·지연 또는 서버 응답 지연) | 현재 부품 재검(늦게 끝난 결과는 출력하지 않음). 수집기 로그의 `closed without a frame`, 트리거 배선, 서버 응답 시간 확인 |
| 4 | 사진 읽기·변환 실패, 한 부품에 사진 두 장(`<token>.ambiguous`), 인증·네트워크·서버 응답 검증 실패 | 현재 부품 재검. `doctor.py` 점검 명령으로 키·인증서·시각·스풀을 확인하고 게이트웨이·수집기 로그와 서버 기록 대조 |

게이트웨이는 매 부품 요청에 발생별 고유 토큰(`{실행}-{순번}-{부품}`)을 `Idempotency-Key`(`request_id`)로, 부품 번호를 `partId`(`part_id`)로, `{부품}.jpg`를 파일 이름으로 보냅니다. 서버가 연결된 상태에서 재검을 결정하면 실제 `decisionId`와 사유가 남고, 통신 단절로 응답을 받지 못하면 SDK의 `decision_id`는 `null`입니다. 서버가 이미 기록했을 수도 있으므로 게이트웨이 로그의 `token`, `partId`, 시각, 사진 이름(`{부품}.jpg`)과 사진 해시로 결정 기록을 대조합니다. 사진 해시만으로 같은 부품이라고 단정하지 마십시오.

## 라인 PC SDK

멱등 헤더(`Idempotency-Key`)를 지원하는 팀 HTTPS 서버에 사용합니다. URL은 `/api/v2/projects/PROJECT/models/MODEL/infer` 추론 POST 경로 전체입니다. `certificate`는 서버 인증서를 발급한 신뢰할 CA PEM 파일 경로이며(생략하면 운영 체제 신뢰 저장소 사용), TLS 호스트 이름 검증을 유지합니다. `timeoutSeconds` 쿼리는 서버 추론 한도(기본 5초, 최대 30초), Python SDK의 `timeout`은 연결이나 읽기 등 각 통신 작업에 적용합니다(C# `HttpClient.Timeout`과 C++ `CURLOPT_TIMEOUT_MS` 8000 ms는 각 요청 시도의 제한). PLC의 `deadline`은 사진 읽기와 재시도까지 포함합니다. 게이트웨이 없이 Python SDK만 단독으로 쓰는 라인 PC(Python 3.11 이상, 표준 라이브러리만 사용)에서는 `python -m pip install ./integrations/python`으로 설치할 수 있습니다.

```python
import os
from pathlib import Path
from modu_line import Client

line = Client(os.environ["MODU_INFER_URL"], os.environ["MODU_LINE_KEY"],
              certificate="/etc/modu/site-ca.pem", timeout=8, retries=1)
result = line.inspect_file(Path("part-417.jpg"), request_id="batch7-part417")
# 메모리 사진은 line.inspect_bytes(data, "part-417.jpg", request_id="batch7-part417")
print(result.verdict, result.reasons, result.regions, result.decision_id)
# 부품 번호를 함께 보내면: line.inspect_file(path, request_id="batch7-part417", part_id="417")
# 합격은 응답의 partId가 보낸 번호와 같을 때만 돌아옵니다(result.part_id). 다르면 재검(part_unverified)입니다.
```

```csharp
using Modu.Line;
using var line = new Client(new Uri(url), key, certificate: caPath, timeout: 8, retries: 1);
var result = await line.InspectBytesAsync(cameraBytes, "part-417.jpg", requestId: "batch7-part417");
// 파일은 await line.InspectFileAsync(path, requestId: "batch7-part417")
Console.WriteLine($"{result.Verdict} {result.DecisionId}");
```

URL의 모델 자리에 `operating`을 쓰면 새 요청을 받을 때의 운영 모델로 판정합니다. 같은 요청을 재전송하면 이전 모델의 판정이 돌아올 수도 있습니다. 응답의 `decisionId`, `modelId`와 결정 기록을 대조하십시오. 재전송에 실패하거나 기한을 넘기면 부품은 재검으로 보냅니다. 뒤늦은 합격 응답을 배출에 쓰지 마십시오.

사진 한 장마다 영문 대소문자, 숫자와 `._:-` 기호로 1~128자의 요청 키를 정합니다. 라인 키가 달라도 요청 키는 프로젝트 전체에서 구분합니다. 장비별 순번만 쓰면 같은 키에 다른 사진이 들어가거나 다른 장비의 판정을 받을 수 있습니다. SDK는 키를 생략하면 호출마다 새 키를 만들고 그 호출 안에서 재시도할 때 같은 키를 씁니다. 장비를 재시작한 뒤에도 같은 검사를 재전송하려면 호출 전에 키를 만들어 부품과 함께 기록하십시오. 한 프로젝트 안에서 같은 요청 키로 재전송할 때는 모델 경로, 파일 이름, 사진 바이트, 추론 제한과 `partId`·`bundleId` 값을 유지합니다. 같은 부품을 여러 장 찍는다면 Python의 `part_id`에는 공통 번호를, `request_id`에는 사진마다 다른 요청 키를 지정합니다. 인증에 쓰는 라인 키를 회수하면 재전송도 인증 단계에서 거절됩니다.

- `model_not_designated`(HTTP 409)로 처음 보낸 요청이 거절되면 새 판정과 요청 키가 기록되지 않습니다. 오류 세부의 `activeModelId`와 `activeModelDisplayName`을 대조하고 현재 운영 모델에 같은 키와 사진을 보냅니다. 이전 모델을 명시한 요청은 과거 키 사용 여부와 관계없이 이 응답을 받을 수 있습니다.
- 이미 사용한 요청 키로 다른 모델이나 조건을 보내면 `idempotency_conflict`(HTTP 409)가 발생합니다. 자동으로 새 키를 발급하지 말고 기존 결정 기록을 확인하십시오. `redesignation_confirmation_required`(HTTP 409)는 이전 운영 시기의 자동 합격을 다시 쓸 수 없다는 뜻입니다. 운영 모델을 확인하고 새 요청 키로 다시 검사하십시오.
- 같은 서버 프로세스에 미완료 요청이 있으면 `decision_pending`(HTTP 503)을 반환합니다. 서버를 재시작한 뒤에는 확정 기록이 없는 요청을 같은 키와 같은 조건으로 다시 처리할 수 있습니다. 부품은 재검으로 보내고 [라인 판정 재전송](../manual/administrator.md#라인-판정-재전송)에 따라 기록을 대조하십시오.

.NET 8에서 `dotnet run --project integrations/dotnet/Checks`로 실패 처리·동일 키 재시도·응답 확인을 시험합니다. C++ 예제는 C++17, libcurl, nlohmann/json, OpenSSL(`libcrypto`) 헤더를 사용합니다. 예를 들어 `c++ -std=c++17 integrations/cpp/inspect.cpp -lcurl -lcrypto -o inspect`로 빌드한 뒤 `./inspect "$MODU_INFER_URL" part-417.jpg batch7-part417`를 실행합니다. 키와 CA는 `MODU_LINE_KEY`, `MODU_LINE_CA` 환경 변수에서 읽고 멀티파트 파일 이름은 `"image.jpg"`로 전송합니다(다른 도구와 같은 요청 키로 재시도할 때 파일 이름 차이에 주의). 종료 코드 0은 유효한 결정 JSON을 받았다는 뜻이므로 반드시 `verdict` 값을 읽습니다(실패 시 재검 JSON 출력 및 종료 코드 1). 두 예제의 통합 빌드·검증은 `python -m scripts.rebuild.verify_examples --work <새 폴더> --include <헤더 폴더> --dotnet <dotnet 실행 파일>`로 실행합니다.

## 현장 시운전 체크리스트

상세 절차와 반나절 현장 점검표는 [라인 연결 설명서 8절](../manual/line-connection.md#8-시운전-체크리스트)·[9절](../manual/line-connection.md#9-현장-반나절-점검)을 따릅니다.

- [ ] `"$dest/venv/bin/python" "$dest/gateway/doctor.py" "$cfg/site.toml" --camera "$cfg/camera.toml"` 점검 명령의 여덟 항목(`config`, `key-file`, `certificate`, `line-key`, `clock`, `plc`, `spool`, `camera`)이 모두 `pass`인지 확인합니다. PLC가 접속하는 방식(`modbus-server`, `opcua-server`, `ethernet-ip-io`)은 서비스 시작 전에 `plc` 항목이 설정·포트·OPC UA 파일만 확인하고(연결과 하트비트는 확인하지 못했다고 명시) 통과하며, 서비스를 시작한 뒤 같은 명령을 다시 실행해 연결과 하트비트를 확인합니다.
- [ ] 설비 정지 상태에서 장치 번호·주소 기점·워드 수(명령 2, 상태 13)·바이트 순서·시간 설정을 대조하고, 트리거에 1을 써 게이트웨이 로그의 `part=1`을 확인합니다.
- [ ] `camera.toml`의 노출(`exposure_us`), 이득(`gain_db`), 픽셀 형식(`pixel_format`)이 카메라에 반영되었는지 확인하고, 자유 촬영 카메라는 여러 번 다시 연결하며 잰 노출부터 도착까지의 지연 가운데 가장 긴 값보다 크게 `settle_s`를 정합니다.
- [ ] 좁은 펄스 대신 완료 응답까지 트리거가 유지되는지, 트리거를 0으로 내리지 않고 다음 번호를 올리거나 트리거가 올라간 채 게이트웨이를 재시작하면 오류 2와 재검으로 향하는지 확인합니다.
- [ ] 알려진 합격·불합격·재검 부품에 대해 PLC 출력, 부품 번호(`partId`), 게이트웨이 `token`, 서버 결정 기록의 `decisionId`를 한 건씩 대조합니다.
- [ ] 카메라 케이블 분리·미발행(오류 3), 한 부품 두 장 촬영·키 회수·잘못된 인증서(오류 4), 추론 지연, PLC 케이블 분리, 게이트웨이·수집기·PLC 재시작을 각각 시험해 배출 시점 이전에 재검이 확정되는지 측정합니다.
- [ ] 번호 순환(65535 → 1)과 재가동 뒤에도 발생별 토큰(`spool`) 또는 `inspected/`·`discarded/` 이동(`image`)으로 이전 부품 사진이 재사용되지 않는지 확인합니다.
- [ ] 실제 목표 택트에서 10분 이상 흘려 처리량, 최대 완료 지연, 배출기 반응 및 수동 재검 동선을 확인한 뒤 생산에 연결합니다.

## 서버 검증 조건

2026-12-14 기준 프로토콜 8종·카메라 수집기·오프라인 설치·점검 명령의 전체 검증 결과와 2시간 지속 실행 수치는 [라인 연결 검증 장부](line-connection-2026-12-14.md)와 [설명서 10절 측정값](../manual/line-connection.md#10-측정값)에 기록되어 있습니다.

- 개발 서버는 Ubuntu 22.04 x86_64였습니다. 라인 PC 설치는 `constraints-linux-py313.txt`에 잠근 휠 17개를 네트워크가 분리된 `unshare -rn` 환경에서 `--no-index --require-hashes`로 설치하고 `integrations/python/modu_line`을 게이트웨이 폴더에 복사해 확인했습니다(`integrations/tests/test_install.py`, `install_smoke.py`). C++17 예제(g++ 11.4, libcurl 7.81, nlohmann/json 3.10.5, OpenSSL 3)와 .NET 8 C# 라이브러리(`Modu.Line`, `Checks`)는 `python -m scripts.rebuild.verify_examples`로 빌드·실행해 13개 단계를 모두 통과했습니다(`integrations/README.md`).
- PLC 프로토콜 8종(`modbus-server`, `modbus-client`, `opcua-server` 익명 및 `Basic256Sha256` 서명·암호화, `melsec-3e`, `melsec-3e-ascii`, `xgt-fenet`, `ethernet-ip`, `ethernet-ip-io`)을 로컬 TCP·UDP 소켓과 고장 주입 프록시로 연결해 19가지 고장 행렬(170건, `test_faults.py`)과 1시간 무작위 고장(`fault_hour.py`), 독립 오픈소스 구현과의 바이트 대조(`test_crosscheck.py`, `test_implicit.py`)를 통과했습니다. 카메라 수집기는 소스 빌드 Aravis 가짜 GigE 카메라(`test_gige.py`), MediaMTX·LGPL FFmpeg 기반 RTSP H.264·MJPEG 스트림(`test_rtsp.py`), 점검 명령 43건(`test_doctor.py`)으로 검증했습니다. 라이선스 원문과 해시는 `integrations/DEPENDENCIES.md`에 기록했습니다.
- `integrations/tests/systemd_check.py`로 `modu-line.service`와 `modu-collector.service` 두 유닛에 `systemd-analyze --user verify`를 실행하고, 사용자 systemd에 임시 유닛으로 두 서비스를 함께 띄워 RTSP 카메라·Modbus(`modbus-client`) 시뮬레이터로 11개 부품 판정, `SIGKILL` 뒤 자동 재시작(`Restart=on-failure`), 상태 파일 권한 `0600`(`UMask=0077`), 정지 시 대기 프레임(`[0, 0, 3, 0, 1, …]`) 기록을 확인했습니다(현재 코드에서 사진 미도착은 기한까지 대기한 뒤 오류 3 `E_DEADLINE`과 재검 3을 출력하며, 초기 2026-12-02 단일 유닛 시험 당시의 즉시 누락 오류 4와 다름). `loginctl enable-linger` 부팅 자동 시작, UVC 장치, 실물 PLC·카메라·배출기는 시험하지 않았습니다.
- 장시간 시험(`integrations/tests/test_soak.py`)은 PLC 트리거를 쓰기 직전부터 동일한 응답 번호와 완료 상태를 읽을 때까지의 왕복 시간을 측정합니다. 매 부품마다 생성 JPEG 한 장을 폴더에 쓰고 실제 라인 키로 POST한 뒤 결정 목록과 부품별 `decisionId`·결과 코드를 대조합니다. 프로토콜별 소켓 지연·분당 처리량과 2시간 지속 실행은 `integrations/tests/test_measure.py`(`MODU_MEASURE_SECONDS`)로 측정합니다.

개발 서버의 재현 명령은 다음과 같습니다. 해시 고정 잠금 파일(`constraints-linux-py313.txt`)은 게이트웨이와 수집기의 휠 19개를 모두 포함하므로 `-c` 제약이 아니라 `--require-hashes -r`로 설치합니다(오프라인 휠 폴더가 있으면 `--no-index --find-links "$MODU_WHEELS"`를 추가). `MODU_CPP_EXAMPLE`에 빌드한 C++ 예제의 절대 경로를 넣으면 `test_client.py`의 응답 유실 재시도 시험을 C++에도 적용하고, 가짜 GigE·RTSP·독립 프로토콜 대조 도구 변수를 모두 설정하면 `integrations/tests` 346건이 실행됩니다.

```sh
"$VISION_AI_PYTHON" -m venv "$TMPDIR/line-env"
"$TMPDIR/line-env/bin/python" -m pip install --require-hashes -r integrations/gateway/constraints-linux-py313.txt
"$TMPDIR/line-env/bin/python" -m pip install --only-binary=:all: --require-hashes -r integrations/tests/constraints-linux-py313.txt
sh integrations/tests/server-test.sh -q integrations/tests backend/tests/test_line_inference.py --basetemp="$TMPDIR/release"
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MODU_SOAK_TRAIN=1 MODU_SOAK_SECONDS=1200 \
  sh integrations/tests/server-test.sh -sq integrations/tests/test_soak.py --basetemp="$TMPDIR/model"
```

초기 라인 API·게이트웨이 검증(2026-12-02)에서는 집중 시험 18건과 Python·웹 API 유형 생성기의 `--check`를 통과했고, 2026-12-14 확장 검증(`5315e4e6`)에서는 `integrations/tests` 346건 통과(건너뜀 0, 실패 0)와 `backend/tests/test_line_inference.py`(서버 오류·응답 유실 시 동일 키 재사용, 진행 중인 동일 요청 503, 내용이 달라진 요청 409, 용도가 다른 모델의 반복 거부 422 포함)를 확인했습니다.

### 2026-12-02 장시간 시험 결과

초기 단일 프로토콜(`test_soak.py`, `TemplateFrames` 파일 입력) 측정 기록이며, 프로토콜 8종별 120초 측정과 각 2시간 지속 실행 기록은 [라인 연결 검증 장부의 측정 절](line-connection-2026-12-14.md#측정)을 참조하십시오.

| 경과 | 트리거 | 결정 원장 | 누락 | 중복 | p50 | p95 | p99 | 최대 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,201.93초 | 342 | 342 | 0 | 0 | 1.814초 | 4.790초 | 7.273초 | 10.278초 |

CPU 분류 모델, 생성 JPEG, 로컬 Modbus TCP, 20 ms 폴링에서 측정했다. 서버 추론 한도는 15초, 게이트웨이 기한은 20초, 하트비트 감시는 5초였다. 같은 개발 서버에서 다른 시험도 실행 중이었다. 원장의 342건은 모두 모델·정책 버전이 있는 재검(REVIEW)이었고 PLC도 전부 코드 3이었다. 합격을 주입한 통신 시뮬레이터에서는 정상 응답과 늦은 합격 폐기를 별도로 시험했다. 최대 지연은 기본 기한 7초보다 길었다. 실제 부품의 배출 기한이 짧다면 이 장시간 시험값으로 합격 배출을 승인할 수 없다.

예비 시험에서는 PLC 시뮬레이터가 응답 대기 중 하트비트를 갱신하지 않아 기한이 끝났고, 첫 모델 시험에서는 HTTP 제한이 게이트웨이 제한보다 짧아 원장에 기록된 결정을 제때 읽지 못했다. 위 표는 하트비트 갱신과 기한을 맞춘 뒤 처음부터 다시 실행한 결과이다.

### 백엔드 전체 회귀

초기 게이트웨이 도입 시점(2026-12-02, 커밋 `dea2ec45`)의 회귀 기록이다(2026-12-14 라인 연결 병합 시점 커밋 `5315e4e6`의 백엔드 7,565 통과·웹 944 통과 기록은 [라인 연결 검증 장부 마지막 확인](line-connection-2026-12-14.md#마지막-확인) 참조). 코드 커밋 `dea2ec45`의 별도 서버 체크아웃에서 루트와 web의 `npm ci`를 끝내고 `bash scripts/rebuild/run_backend_tests.sh`를 실행했다. 실행 중 소스 동기화는 하지 않았다. CPU 전용 8개 샤드의 합계는 **5,496 통과, 60 건너뜀, 26 실패**, 경과 2,482초였다. 라인 API 시험은 이 실행에서 통과했다. 실패는 다른 학습·패키지 내보내기·런타임 프로세스·취소·기한 시험에 있었다. 일부 하위 프로세스가 60초 제한을 초과했다. 앞선 단일 프로세스 실행은 거부된 모델의 멱등 키 처리 결함을 발견해 312건 통과 시점에서 중단했으며 위 집계에서 제외했다.

실패한 노드 ID 26개만 새 pytest 임시 디렉터리에서 순차 재실행한 결과 **26 통과, 491.78초**였다. 전체 회귀 첫 실행의 실패 기록은 그대로 유지한다. 전체 스위트를 두 번째로 실행하지 않았다.

## 부품 코드와 MQTT 결과 알림

[수집기와 게이트웨이 설정](../manual/line-connection.md#3-카메라-수집기-설정)을 참고하십시오. 두 기능은 기본으로 꺼져 있습니다.

- 수집기는 요청 토큰이 일치하는 사진에 한해 판독합니다. 첫 번째 카메라는 검사 사진을 공개하기 전에 판독 결과를 원자적으로 저장합니다. 별도 카메라는 같은 토큰으로 병렬 촬영하고 판독 결과만 전달합니다. 코드를 읽지 못하거나 서로 다르면 부품 번호 없이 검사 사진을 보내고 라인 판정을 재검으로 제한합니다. 서버의 부품 번호 응답을 확인할 수 없는 합격도 재검입니다. 구버전 서버와 연결할 때는 이 동작을 먼저 확인하십시오.
- PLC 주기는 결과 프레임을 쓴 뒤 알림을 메모리 큐에 넣기만 합니다(기다리지 않음). 저장 스레드 하나가 넣은 순서대로 SQLite 대기열에 저장합니다(잠금 대기 2초, 최대 3번). 그래도 저장하지 못한 알림은 개수를 세어 로그, 상태 파일 `mqtt.lost`, 점검 명령 경고, 다음 메시지의 `missed`로 알립니다. 발행 스레드는 커밋된 첫 행만 QoS 1, RETAIN 0으로 전송하고 PUBACK 뒤에 삭제합니다. 모든 부품 결과(기한 초과, 검사 오류, 부품 번호 불일치, 사진 두 장, 코드 문제, 대기 확인 없는 트리거의 재검과 PLC 연결 문제의 준비 안 됨 포함)를 검사 시도 식별자 `cycle`과 함께 알립니다. 대기열마다 `stream` 식별자를 만들어 순번과 함께 보냅니다. 연결마다 새 클라이언트와 임의 식별자를 써서 재접속 전 행을 지연 건으로 구별합니다. 판정이 준비된 때부터 발행까지 1초가 넘으면(PLC 쓰기, 저장, 브로커 지연 포함) 지연 건입니다. 알림의 `partId`는 서버 응답이 아니라 게이트웨이가 읽은 코드 또는 코드를 쓰지 않을 때의 트리거 번호이며, `missed`는 누락 직후 첫 메시지에 담깁니다. 손실 로그는 별도 스레드가 씁니다. 응답을 받기 전에 끊기면 같은 순번이 다시 도착할 수 있습니다. PLC 쓰기 직후의 전원 차단으로 알림이 누락될 수 있습니다. MES가 누락을 합격으로 해석해서는 안 됩니다.
- 브로커는 시험 잠금 파일(`integrations/tests/constraints-linux-py313.txt`, Windows는 `constraints-windows-py313.txt`)로 시험용 가상 환경에만 설치하십시오. `integrations/tests/test_mqtt_output.py`가 루프백에서 브로커를 열고 TLS 인증, 중단·재연결, 확인 응답 지연·유실과 중복 전송을 시험합니다. 실제 브로커 없이 실행할 수 있습니다.

### 판독 시간 측정

개발 서버에서 `integrations/tests/bench_part_code.py`로 측정했습니다. JPEG 품질 90, 흰 바탕에 합성한 코드 하나 또는 빈 화면입니다. 한 번 예열한 뒤 각 100회, JPEG 압축 해제와 전체 화면 검색을 포함한 CPU 시간의 경과값입니다. 카메라 전송·디스크·서버 판정은 제외했습니다.

| 종류 | 960×540 중앙값 / p95 (ms) | 1920×1080 중앙값 / p95 (ms) |
| --- | --- | --- |
| DataMatrix | 6.00 / 6.46 | 13.08 / 15.34 |
| QR 코드 | 7.61 / 10.79 | 15.88 / 21.11 |
| Code 128 | 7.88 / 13.02 | 18.42 / 23.20 |
| 코드 없음 | 5.81 / 6.83 | 16.12 / 18.22 |

검사 사진 자체를 읽으면 이 시간이 더 걸립니다. 별도 카메라 판독이 먼저 끝나면 추가 대기가 없으며, 뒤늦게 끝나면 검사 사진 도착 뒤 기본 최대 100 ms 또는 남은 기한의 1/4까지 기다립니다. 실제 소재, 반사, 초점, 해상도에 따라 달라지므로 현장에서 다시 측정하십시오.
