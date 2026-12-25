# 라인 PC와 PLC에서 사진 한 장 검사하기

라인 PC가 사진을 이미 가지고 있으면 SDK(`integrations/python`, `integrations/dotnet/Modu.Line`, `integrations/cpp/inspect.cpp`)로 추론 API를 바로 호출합니다. PLC가 검사 시점을 결정하는 설비에는 같은 라인 PC에서 카메라 수집기(`integrations/collector/collector.py`, `modu-collector.service`)와 PLC 게이트웨이(`integrations/gateway/gateway.py`, `modu-line.service`) 두 독립 프로세스를 함께 실행해 같은 단조 시계(`time.monotonic()`)와 스풀 폴더로 부품과 사진을 묶습니다(수집기를 쓰지 않을 때만 게이트웨이의 `image` 파일 경로를 사용). 두 프로그램은 자체 판정을 만들지 않으며 프로젝트에 발급한 라인 키(`MODU_LINE_KEY`)로 공개 추론 API를 호출합니다. 생산 설비, 실물 PLC, 현장 카메라와 배출기는 이번 서버 시험에 사용하지 않았습니다.

## 연결과 설치

Windows 10/11 x64에서는 [설명서 2절의 Windows 절차](../manual/line-connection.md#2-설치)와 [Windows 점검표](line-windows.md)를 따릅니다. Windows 서비스 중지 시에도 게이트웨이가 비준비 프레임을 쓰고 진행 중인 요청을 정리합니다. 아래 설치 예시와 서버 검증 기록은 Linux 기준입니다.

[라인 연결 설명서 2절 설치](../manual/line-connection.md#2-설치)에 따라 같은 라인 PC에 카메라 수집기와 PLC 게이트웨이를 설치합니다. 그 절에 있는 해시 고정 휠 19개(`integrations/gateway/constraints-linux-py313.txt`)의 오프라인 설치 명령, 파일 권한(`site.toml`·`camera.toml`·`key.env` 0600, `modu-line.service`·`modu-collector.service` 0644)과 서비스 시작 순서를 따르십시오. Python SDK(`integrations/python/modu_line`)는 별도 패키지 빌드 없이 `$HOME/.local/share/modu-line/gateway/modu_line`으로 복사됩니다. [사용한 의존성](../../integrations/DEPENDENCIES.md)에서 배포본의 파일 내역을 확인할 수 있습니다.

1. [라인 API 키와 장비 연결](../manual/administrator.md#4-라인-api-키와-장비-연결)에서 지정한 운영 모델과 프로젝트를 확인하고 라인 키를 발급해 `$HOME/.config/modu-line/key.env`에 `MODU_LINE_KEY=` 한 줄로 저장합니다(권한 0600). 서명·암호화 OPC UA를 쓰면 같은 `key.env`에 `MODU_LINE_PLC_PASSWORD=`도 넣습니다. RTSP·ONVIF 카메라 암호는 `$HOME/.config/modu-line/camera.env`(권한 0600)의 `MODU_CAMERA_PASSWORD=`에 둡니다. 점검 명령은 `key.env`와 같은 폴더의 `camera.env`(`--camera-env`로 다른 위치 지정)를 수집기 서비스처럼 읽고, 서명·암호화 OPC UA에서 `MODU_LINE_PLC_PASSWORD`가 `key.env`에 없으면 `key-file` 항목이 실패합니다. HTTPS 서버의 인증서 이름과 신뢰할 CA 파일(`certificate`, 생략 시 운영 체제 신뢰 저장소)을 확인합니다.
2. [수집기 설정](../manual/line-connection.md#3-카메라-수집기-설정)(`camera.toml`)과 [게이트웨이 설정](../manual/line-connection.md#4-plc-게이트웨이-설정)(`site.toml`)을 확인하고 [점검 명령](../manual/line-connection.md#5-점검-명령)(`doctor.py site.toml --camera camera.toml`)을 실행합니다. PLC에 맞는 통신 방식(`mode` 8종)과 주소는 [PLC 연결](../manual/line-connection.md#6-plc-연결)을 참조하십시오.
3. 게이트웨이의 사진 입력은 `spool`과 `image` 중 **하나만** 설정합니다.
   - **카메라 수집기(`spool`, 기본)**: 수집기와 같은 절대 스풀 경로(기본 `/home/LINE_USER/.local/state/modu-line/spool`)를 지정합니다. PLC가 트리거를 올리면 게이트웨이가 부품의 결과 기록 행을 디스크에 저장하고, 발생별 고유 토큰(`{실행}-{순번}-{부품}`)을 `armed.json`에 기록한 뒤 `준비`를 알립니다. 하드웨어 트리거 카메라는 PLC가 `준비`를 받은 뒤 촬영 신호를 한 번 내고, 소프트웨어 트리거와 자유 촬영(`settle_s`)은 수집기가 등록 이후 사진만 `<token>.jpg`로 전달합니다(`mirror_folder`를 지정하면 실시간 검사 감시 폴더에도 사본 저장). 수집기는 사진보다 먼저 촬영 방식을 `<token>.source`에 적습니다. 촬영 방식과 관계없이 모델의 합격은 `capture_unproven` 사유의 재검입니다.
   - **외부 사진 경로(`image`, 수집기 미사용)**: `{trigger}`가 한 번 포함된 절대 파일 경로를 지정합니다(최대 32 MiB). HTTP·HTTPS 사진 주소는 지원하지 않으며 설정에 있으면 시작하지 않습니다. 사진은 PLC가 `준비`를 받은 뒤에 촬영해 저장합니다. 임시 이름으로 새 파일을 만들어 쓰고 저장을 마친 뒤 최종 이름으로 한 번에 바꿉니다. 등록하기 전에 저장된 사진은 그 부품에 쓰지 않고 `unattributed/`로 옮겨 부품 번호 없이 검사합니다([규칙과 한계](../manual/line-connection.md#4-plc-게이트웨이-설정)). [시운전 체크리스트](../manual/line-connection.md#8-시운전-체크리스트)로 사진과 실제 부품이 일치하는지 대조하십시오.

## PLC 주소와 신호 순서

명령 9워드와 상태 18워드의 배치, 신호 순서, PLC 예제는 [설명서 6.1절](../manual/line-connection.md#61-한-사이클), 방식별 주소와 이전 버전에서 바뀐 주소는 [6.2절](../manual/line-connection.md#62-방식별-주소), 오류 번호별 조치는 [7절](../manual/line-connection.md#7-오류-코드별-조치)에만 적습니다. 이 문서에 표를 다시 두지 않습니다. 코드에서는 `integrations/gateway/handshake.py`가 배치와 표시 규칙을, `families.py`의 `AREAS`가 기본 주소를 정합니다.

- **요청의 정체**: PLC가 쓰는 세션과 발생 번호의 짝이 트리거입니다. 게이트웨이는 처리한 짝을 다시 받지 않습니다. 부품 번호는 표시용 값이며 되풀이될 수 있습니다.
- **여러 워드의 게시**: 쓰는 쪽은 시작 표시, 내용, 완료 표시를 서로 다른 전문 세 개로 보냅니다. 읽는 쪽은 두 표시가 다르면 버립니다. 게이트웨이는 새 명령을 세 번 읽어 앞뒤 표시가 같을 때만 받습니다. 한 번에 여러 워드를 읽거나 써도 PLC 스캔 사이에 나뉠 수 있기 때문입니다.
- **받은 결과**: PLC가 같은 부품 번호, 세션, 발생 번호, 프로그램 번호로 단계 3과 받은 결과(워드 7)를 써야 PLC가 무엇을 받았는지 압니다. 그 밖은 모두 미확인이며 전달하지 못했다고 알리지 않습니다. `receipts.py`가 부품마다 한 줄을 `receipts.sqlite3`에 저장하고 보낸 결과와 대조합니다.
- **저장 확인**: 대기 응답의 발생 번호는 그 발생의 받은 결과가 디스크에 있을 때만 PLC의 번호이고, 나머지는 0입니다(`Receipts.holds`). PLC는 이 대기를 읽은 뒤에만 다음 부품을 요청합니다.
- **프로그램 번호**: 워드 8을 읽어 부품마다, 그리고 시운전 기록에 남깁니다. 이 번호로 판단하는 것은 아직 없습니다. 라인은 양산 번호와 시험 번호 두 개를 등록합니다.
- **시간**: `poll`(`0.01 <= poll < watchdog / 3`), `watchdog`(0.1~30초), `deadline`(`poll < deadline <= 120`). `send_margin`(기본 0.3초와 `deadline`의 10분의 1 중 작은 값)만큼 먼저 부품을 닫습니다.
- **정상 정지**: `SIGTERM`을 받으면 오류 1의 비준비 상태를 남깁니다.

## 합격 차단

이 버전은 어떤 카메라와 파일 방식에서도 PLC에 합격을 쓰지 않습니다. 사용자가 읽을 설명은 [설명서 첫머리](../manual/line-connection.md)에 있습니다.

- 낮추는 곳은 `gateway.py`의 `serve()` 안 `finish()` 한 곳입니다. 결과 코드를 계산하기 전에 낮추므로 PLC 워드, 상태 파일, MQTT가 같은 값에서 만들어집니다. 사유는 `capture_unproven`입니다.
- 촬영 증거는 `Inspector.evidence()`가 답하며 지금은 항상 없음입니다. 도착 시각, 파일 시각, 촬영 번호, 안정 시간은 증거로 받지 않습니다.
- 모든 추론 요청에 `capture=unproven`을 붙입니다. 이 항목을 아는 서버는 합격으로 답하지 않습니다. 모르는 서버가 합격으로 답하면 게이트웨이가 재검으로 낮추고 `POST /api/v2/projects/{프로젝트}/line-answers/not-delivered`로 요청 키, 결정 ID, 사유를 알립니다. 서버가 확인하지 않으면 5초에 한 건씩만 다시 보냅니다.
- 합격 쓰기 경로의 나머지 조건(기한, 준비 확인, 다른 부품)은 증거를 대신하는 시험용 게이트웨이 `integrations/tests/proven_gateway.py`로 계속 시험합니다. 제품은 이 파일을 불러오지 않습니다.

## 스풀 폴더

| 폴더 | 내용 | 지우는 때 |
|---|---|---|
| `taken/` | 지금 검사 중인 사진 | 검사가 끝나면 옮김. 옮기지 못했거나 게이트웨이가 갑자기 꺼졌으면 `unattributed/`로 옮겨 그 부품의 사진으로 다시 보냄 |
| `inspected/` | 서버가 답한 사진 | 최근 `keep_frames`장만 유지 |
| `unattributed/` | 서버가 아직 받지 못한 부품의 사진과, 어느 부품의 것인지 알 수 없는 사진. 이름 끝 `.run-production` 또는 `.run-{실행 번호}`가 찍은 때의 구분 | 부품 사이에 검사한 뒤 `inspected/`로 옮김. 앞의 것은 그 부품의 요청 키와 번호로, 뒤의 것은 부품 번호 없이 보냄. 다른 구분의 사진은 그 구분으로 돌아올 때까지 기다림. 서버가 거절한 사진은 그대로 남음 |
| `held/` | 운영과 시운전 가운데 언제 찍었는지 알 수 없는 사진 | 지우지도 보내지도 않음. 점검 명령이 장수를 알리고 사람이 확인 |
| `refused/` | 서버가 내용 때문에 거절한 사진과 보고의 이름, 사유, 시각(`refusals.py`) | 점검 명령의 `--send-again`, 또는 그 사진을 옮기거나 바꾸었을 때 |
| `undelivered/` | 전달하지 못했다고 서버에 아직 알리지 못한 합격 | 서버가 받으면 삭제. 거절하면 `refused/`에 적고 남겨 둠 |
| `discarded/` | 이전 버전이 남긴 사진 | 지우지 않음. 점검 명령이 알림 |

`receipts.sqlite3`에는 표가 두 개 있습니다. `parts`는 PLC가 무엇을 받았는지, `results`는 부품마다 하나인 **결과 기록**입니다. PLC 결과 워드, MQTT 알림, 상태 파일은 모두 `results`의 그 행에서 만듭니다. 규칙과 규칙이 닿지 않는 곳은 `gateway.py` 첫머리에 적었습니다.

- 부품의 행은 사진을 요청하기 전에 저장합니다. 저장할 때까지 `준비`를 쓰지 않으며, 부품 기한까지 저장하지 못하면 사진 없이 재검입니다. 그래서 프로세스가 언제 끝나도 찍힌 사진에는 돌아갈 부품이 있습니다.
- 결과는 출력하기 전에 디스크에 저장합니다. 불합격이 한 번 기록되면 재시작, 다른 부품의 늦은 응답, 파일 읽기 오류, 가득 찬 대기열 가운데 무엇도 재검으로 바꾸지 못합니다. 새로 시작한 게이트웨이는 PLC가 같은 발생 번호를 유지하는 동안 그 불합격을 다시 씁니다.
- 디스크가 부품 기한까지 쓰기를 거절하면 불합격은 PLC에만 메모리에서 바로 내보내고, 사진을 남겨 두었다가 같은 요청 키로 다시 물어 기록합니다.
- 기록 파일이 없어지거나 깨지면 PLC가 유지하던 부품은 재검입니다. 이때 불합격은 서버 기록에만 남습니다.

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

사진 한 장마다 영문 대소문자, 숫자와 `._:-` 기호로 1~128자의 요청 키를 정합니다. 라인 키가 달라도 요청 키는 프로젝트 전체에서 구분합니다. 장비별 순번만 쓰면 다른 장비나 다른 사진이 이미 사용한 키와 겹쳐 요청이 거절됩니다(HTTP 409, `idempotency_conflict`). 라인 키를 새로 발급해 교체하면 이전 라인 키로 보낸 요청 키로는 재전송할 수 없습니다. SDK는 키를 생략하면 호출마다 새 키를 만들고 그 호출 안에서 재시도할 때 같은 키를 씁니다. 장비를 재시작한 뒤에도 같은 검사를 재전송하려면 호출 전에 키를 만들어 부품과 함께 기록하십시오. 한 프로젝트 안에서 같은 요청 키로 재전송할 때는 모델 경로, 파일 이름, 사진 바이트, 추론 제한과 `partId`·`bundleId` 값을 유지합니다. 같은 부품을 여러 장 찍는다면 Python의 `part_id`에는 공통 번호를, `request_id`에는 사진마다 다른 요청 키를 지정합니다. 인증에 쓰는 라인 키를 회수하면 재전송도 인증 단계에서 거절됩니다.

- `model_not_designated`(HTTP 409)로 처음 보낸 요청이 거절되면 새 판정과 요청 키가 기록되지 않습니다. 오류 세부의 `activeModelId`와 `activeModelDisplayName`을 대조하고 현재 운영 모델에 같은 키와 사진을 보냅니다. 이전 모델을 명시한 요청은 과거 키 사용 여부와 관계없이 이 응답을 받을 수 있습니다.
- 이미 사용한 요청 키로 다른 모델이나 조건을 보내면 `idempotency_conflict`(HTTP 409)가 발생합니다. 자동으로 새 키를 발급하지 말고 기존 결정 기록을 확인하십시오. `redesignation_confirmation_required`(HTTP 409)는 이전 운영 시기의 자동 합격을 다시 쓸 수 없다는 뜻입니다. 운영 모델을 확인하고 새 요청 키로 다시 검사하십시오.
- 같은 서버 프로세스에 미완료 요청이 있으면 `decision_pending`(HTTP 503)을 반환합니다. 서버를 재시작한 뒤에는 확정 기록이 없는 요청을 같은 키와 같은 조건으로 다시 처리할 수 있습니다. 부품은 재검으로 보내고 [라인 판정 재전송](../manual/administrator.md#라인-판정-재전송)에 따라 기록을 대조하십시오.

.NET 8에서 `dotnet run --project integrations/dotnet/Checks`로 실패 처리·동일 키 재시도·응답 확인을 시험합니다. C++ 예제는 C++17, libcurl, nlohmann/json, OpenSSL(`libcrypto`) 헤더를 사용합니다. 예를 들어 `c++ -std=c++17 integrations/cpp/inspect.cpp -lcurl -lcrypto -o inspect`로 빌드한 뒤 `./inspect "$MODU_INFER_URL" part-417.jpg batch7-part417`를 실행합니다. 키와 CA는 `MODU_LINE_KEY`, `MODU_LINE_CA` 환경 변수에서 읽고 멀티파트 파일 이름은 `"image.jpg"`로 전송합니다(다른 도구와 같은 요청 키로 재시도할 때 파일 이름 차이에 주의). 종료 코드 0은 유효한 결정 JSON을 받았다는 뜻이므로 반드시 `verdict` 값을 읽습니다(실패 시 재검 JSON 출력 및 종료 코드 1). 두 예제의 통합 빌드·검증은 `python -m scripts.rebuild.verify_examples --work <새 폴더> --include <헤더 폴더> --dotnet <dotnet 실행 파일>`로 실행합니다.

## 현장 시운전 체크리스트

상세 절차와 반나절 현장 점검표는 [라인 연결 설명서 8절](../manual/line-connection.md#8-시운전-체크리스트)·[9절](../manual/line-connection.md#9-현장-반나절-점검)을 따릅니다.

- [ ] `"$dest/venv/bin/python" "$dest/gateway/doctor.py" "$cfg/site.toml" --camera "$cfg/camera.toml"` 점검 명령의 여덟 항목(`config`, `key-file`, `certificate`, `line-key`, `clock`, `plc`, `spool`, `camera`)이 `pass`인지 확인합니다. `camera` 항목은 이 버전이 합격을 내보내지 않는다는 `warn`입니다. PLC가 접속하는 방식(`modbus-server`, `opcua-server`, `ethernet-ip-io`)은 서비스 시작 전에 `plc` 항목이 설정·포트·OPC UA 파일만 확인하고(연결과 하트비트는 확인하지 못했다고 명시) 통과하며, 서비스를 시작한 뒤 같은 명령을 다시 실행해 연결과 하트비트를 확인합니다.
- [ ] 설비 정지 상태에서 장치 번호·주소 기점·워드 수(명령 7, 상태 18)·바이트 순서·시간 설정을 대조하고, 부품 번호 1로 한 번 요청해 게이트웨이 로그의 `part=1`을 확인합니다.
- [ ] `camera.toml`의 노출(`exposure_us`), 이득(`gain_db`), 픽셀 형식(`pixel_format`)이 카메라에 반영되었는지 확인하고, 알려진 합격 부품이 `capture_unproven` 사유의 재검인지 확인합니다.
- [ ] 완료까지 요청이 유지되는지, 대기 확인 없이 다음 발생 번호로 요청하거나 요청이 올라간 채 게이트웨이를 재시작하면 오류 2와 재검인지 확인합니다. PLC를 다시 시작할 때마다 세션이 1 느는지 확인합니다.
- [ ] 알려진 불합격·재검 부품과 합격 부품(PLC 결과는 재검)에 대해 PLC 출력, 부품 번호(`partId`), 게이트웨이 `token`, 서버 결정 기록의 `decisionId`를 한 건씩 대조합니다.
- [ ] 카메라 케이블 분리·미발행(오류 3), 한 부품 두 장 촬영·키 회수·잘못된 인증서(오류 4), 추론 지연, PLC 케이블 분리, 게이트웨이·수집기·PLC 재시작을 각각 시험해 배출 시점 이전에 재검이 확정되는지 측정합니다.
- [ ] 번호 순환(65535 → 1)과 재가동 뒤에도 이전 부품의 결과나 사진이 새 부품의 결과로 나오지 않는지 확인합니다.
- [ ] 실제 목표 택트에서 10분 이상 흘려 처리량, 최대 완료 지연, 배출기 반응 및 수동 재검 동선을 확인한 뒤 생산에 연결합니다.

## 서버 검증 조건

2026-12-14 기준 프로토콜 8종·카메라 수집기·오프라인 설치·점검 명령의 전체 검증 결과와 2시간 지속 실행 수치(명령 2워드·상태 13워드를 쓰던 이전 방식)는 [라인 연결 검증 장부](line-connection-2026-12-14.md)와 [설명서 10절 측정값](../manual/line-connection.md#10-측정값)에 기록되어 있습니다.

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
- PLC 주기는 결과 프레임을 쓴 뒤 알림을 메모리 큐에 넣기만 합니다(기다리지 않음). 저장 스레드 하나가 넣은 순서대로 SQLite 대기열에 저장합니다(잠금 대기 2초, 최대 3번). 그래도 저장하지 못한 알림은 개수를 세어 로그, 상태 파일 `mqtt.lost`, 점검 명령 경고, 다음 메시지의 `missed`로 알립니다. 발행 스레드는 커밋된 첫 행만 QoS 1, RETAIN 0으로 전송하고 PUBACK 뒤에 삭제합니다. 모든 부품 결과(기한 초과, 검사 오류, 부품 번호 불일치, 사진 두 장, 코드 문제, 대기 확인 없는 트리거의 재검과 PLC 연결 문제의 준비 안 됨 포함)를 검사 시도 식별자 `cycle`과 함께 알립니다. 대기열마다 `stream` 식별자를 만들어 순번과 함께 보냅니다. 연결마다 새 클라이언트와 임의 식별자를 써서 재접속 전 행을 지연 건으로 구별합니다. 판정이 준비된 때부터 발행까지 1초가 넘으면(PLC 쓰기, 저장, 브로커 지연 포함) 지연 건입니다. 알림의 `partId`는 서버 응답이 아니라 게이트웨이가 읽은 코드 또는 코드를 쓰지 않을 때의 트리거 번호이며, `missed`는 누락 직후 첫 메시지에 담깁니다. 대기열이 가득 차면 가장 오래된 재검부터 밀어내 누락으로 세고, 불합격은 밀어내지 않습니다. 저장하지 못한 불합격은 결과 기록에 `told=0`으로 남아 저장될 때까지 다시 넣습니다. 손실 로그는 별도 스레드가 씁니다. 응답을 받기 전에 끊기면 같은 순번이 다시 도착할 수 있습니다. PLC 쓰기 직후의 전원 차단으로 알림이 누락될 수 있습니다. MES가 누락을 합격으로 해석해서는 안 됩니다.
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
