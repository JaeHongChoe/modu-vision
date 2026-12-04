# 라인 PC와 PLC에서 사진 한 장 검사하기

라인 PC가 사진을 가지고 있으면 SDK로 바로 호출한다. PLC가 검사 시점을 결정하는 설비에는 카메라와 같은 망에 게이트웨이를 둔다. 게이트웨이는 독립 프로세스이며 프로젝트에 발급한 라인 추론 키로 공개 API를 호출한다. 생산 설비, 실물 PLC, 현장 카메라와 배출기는 이번 시험에 사용하지 않았다.

## 연결과 설치

1. 웹에서 검사할 프로젝트와 모델을 정하고 프로젝트의 라인 추론 키를 발급한다. HTTPS 서버의 인증서 이름과 신뢰할 CA 파일을 확인한다.
2. PLC가 Modbus TCP 클라이언트이면 게이트웨이를 `modbus-server`로 두고 PLC가 게이트웨이 주소에 접속한다. PLC가 서버이면 `modbus-client`로 두고 게이트웨이 설정에 PLC 주소를 넣는다. 두 경우 모두 장치 번호는 1이다.
3. OPC UA는 게이트웨이가 서버이다. PLC 클라이언트가 `opc.tcp://게이트웨이:포트/modu/`에 접속한다. PLC 프로토콜은 전용 설비망에서 사용한다. 예제 OPC UA 연결은 익명이며 채널 암호화와 PLC 신원 인증을 구성하지 않는다.
4. 카메라는 부품 번호에 대응하는 파일을 임시 이름으로 쓴 뒤 원자적으로 최종 이름으로 바꾼다. 그 뒤 PLC가 트리거를 올린다. URL 방식도 부품 번호별로 완성된 원본 한 장을 반환해야 한다. PLC가 번호를 재사용하기 전에는 반드시 새 사진을 발행한다. 게이트웨이는 카메라 촬영 시각이나 물리적 부품의 동일성을 판별할 수 없다.

아래 명령은 저장소 루트에서 Linux 서비스 계정으로 실행한다. 라이선스 파일은 설치된 패키지에 보존한다. 예제는 Python 3.13용이다. [의존성 원문 및 확인한 파일](../../integrations/DEPENDENCIES.md)

```sh
dest="$HOME/.local/share/modu-line"
cfg="$HOME/.config/modu-line"
mkdir -p "$dest/gateway" "$cfg" "$HOME/.config/systemd/user"
python3.13 -m venv "$dest/venv"
"$dest/venv/bin/python" -m pip install ./integrations/python \
  -c integrations/gateway/constraints-linux-py313.txt -r integrations/gateway/requirements.txt
cp -R integrations/gateway/. "$dest/gateway/"
install -m 600 integrations/gateway/example.toml "$cfg/site.toml"
install -m 644 integrations/gateway/modu-line.service "$HOME/.config/systemd/user/"
```

`site.toml`에서 mode, host, port, inference_url, image를 설정한다. 서버 모드의 host는 바인드할 로컬 주소이다. certificate는 HTTPS 추론 서버의 PEM CA 경로이며 생략하면 OS 신뢰 저장소를 사용한다. image 예시는 `/srv/camera/parts/{trigger}.jpg`, `https://camera.example/parts/{trigger}.jpg`이다. URL 사진 원본은 시스템 CA로 검증한다. 사진 크기 한도는 32 MiB이다.

서비스 계정만 읽을 수 있게 `$HOME/.config/modu-line/key.env`를 권한 0600으로 만들고 `MODU_LINE_KEY=발급받은키` 한 줄을 넣는다. 설정 후 사용자 서비스를 시작한다. 무인 부팅이 필요한 현장은 해당 계정의 로그인 전 사용자 서비스 시작 정책을 확인한다.

```sh
systemctl --user daemon-reload
systemctl --user enable --now modu-line.service
systemctl --user status modu-line.service
journalctl --user -u modu-line.service
```

## PLC 주소표

모든 값은 무부호 16비트이다. Modbus 주소는 **PDU 기준 0부터** 표시한다. 장비 설정 프로그램이 40001/30001 표기를 쓰면 HR 0은 40001, IR 0은 30001이다. 서버 모드의 명령은 FC16으로 함께 쓰고 상태는 FC04로 13워드를 한 번에 읽는다. 클라이언트 모드에서는 게이트웨이가 PLC HR 0부터 2워드를 FC03으로 읽고 HR 2부터 13워드를 FC16으로 쓴다.

OPC UA 네임스페이스 URI는 `urn:modu:line:v1`이다. 인덱스는 접속 시 URI로 찾는다. 문자열 NodeId `Command`는 PLC가 쓰는 UInt16[2], `Status`는 PLC가 읽는 UInt16[13]이다. 구독 또는 읽기에서 배열 전체의 한 샘플을 사용한다.

| 항목 | 게이트웨이 Modbus 서버 | PLC Modbus 서버 | OPC UA | 값 |
|---|---|---|---|---|
| 트리거 | HR 0 | HR 0 | Command[0] | 0 대기, 1~65535 부품 번호 |
| PLC 하트비트 | HR 1 | HR 1 | Command[1] | 일정 주기로 증가, 65535 다음 0 |
| 응답 번호 | IR 0 | HR 2 | Status[0] | 이 상태가 가리키는 트리거 |
| 검사 중 | IR 1 | HR 3 | Status[1] | 1 검사 중, 0 완료 또는 대기 |
| 결과 코드 | IR 2 | HR 4 | Status[2] | 1 합격, 2 불합격, 3 재검 |
| 게이트웨이 하트비트 | IR 3 | HR 5 | Status[3] | 정상 순회마다 1 증가, 16비트 순환 |
| 오류 코드 | IR 4 | HR 6 | Status[4] | 아래 표 참조 |
| 최근 결정 ID | IR 5~12 | HR 7~14 | Status[5..12] | 128비트를 상위 워드부터 저장. 각 워드를 4자리 16진수로 이어 붙이면 API decisionId |

재시작 시 최근 ID는 0이다. 결정 응답을 받으면 새 ID로 바뀌며 같은 연결의 대기 중에도 보존한다. 오류가 발생하면 이전 ID가 남을 수 있다. 현재 부품에 대한 정상 완료 프레임에서만 해당 ID를 사용한다.

## PLC 한 사이클

- 기본 poll 0.05초, watchdog 2초, deadline 7초이다. PLC는 트리거와 관계없이 예를 들어 250 ms마다 하트비트를 증가시킨다. PLC 자체에도 게이트웨이 하트비트 감시 타이머와 부품별 완료 타이머를 둔다. 실제 스캔 주기와 배출기까지의 이동 시간을 기준으로 최종 타이머를 정한다.
- 기동·복구 시 배출 분기를 재검으로 두고 트리거 0을 쓴다. 연결한 뒤 게이트웨이 하트비트가 실제로 변하고 응답 번호 0, 검사 중 0, 오류 0인 대기 확인을 받아야 한다.
- 사진이 준비되면 다음 부품 번호를 쓰고 완료를 받을 때까지 유지한다. 짧은 펄스는 사용할 수 없다. 한 번에 한 부품만 검사한다.
- PLC가 보관한 미완료 번호와 응답 번호가 같고, 검사 중 0, 오류 0, 하트비트 정상이며 해당 부품의 기한 안일 때만 결과를 한 번 소비한다. 1이면 합격, 2이면 불합격, 3 및 그 밖의 값이면 재검으로 보낸다. 매 스캔에서 유지된 합격 비트를 반복 소비하면 안 된다.
- 부품별 기한 초과, 연결 중단, 하트비트 정체는 **PLC 자체에서 재검을 확정**한다. 뒤늦은 합격 응답은 폐기한다. 게이트웨이는 끊어진 케이블을 통해 PLC 레지스터를 갱신할 수 없다.
- 완료 후 트리거를 0으로 내리고 다음 대기 확인을 받는다. 다음 부품을 먼저 올리면 게이트웨이는 새 번호에 오류 2와 재검을 낸다. 게이트웨이 재기동 시 이미 올라와 있던 트리거도 재검 처리하고 재동기화한다.

| 오류 | 현상 | 작업자 조치 |
|---|---|---|
| 0 | 통신 정상. 모델 자체가 재검을 낼 수도 있음 | 결과 코드와 결정 기록의 reasons 확인 |
| 1 | 시작·연결 복구·상대 하트비트 정체 또는 이전 요청 정리 중 | 현재 부품 재검. 0 대기와 양방향 하트비트 회복 확인 |
| 2 | 대기 확인 없이 새 트리거를 받음 | 현재 부품 재검. PLC의 트리거 유지·초기화 순서 확인 |
| 3 | 검사 완료 기한 초과 | 현재 부품 재검. 늦게 끝난 결과는 출력하지 않음 |
| 4 | 사진 읽기, 인증, 네트워크, 응답 검증 등 실패 | 현재 부품 재검. 원본·URL·키·CA 및 서버 기록 확인 |

서버가 연결된 상태에서 재검을 결정하면 실제 결정 ID와 사유가 있다. 통신 단절로 응답을 받지 못하면 SDK의 ID는 null이다. 서버가 이미 기록한 상태일 수도 있으므로 시간·사진 이름·해시로 결정 목록을 대조한다. 사진 해시만으로 같은 부품이라고 단정하지 않는다.

## 라인 PC SDK

멱등 헤더가 추가된 서버부터 사용한다. URL은 추론 POST 경로 전체이다. 인증서는 신뢰할 CA 파일이며 TLS 호스트 이름 검증을 유지한다. `timeoutSeconds` 쿼리는 서버 추론 한도(기본 5초, 최대 30초), SDK의 timeout은 HTTP 시도 한 번의 제한이다. PLC의 deadline은 사진 읽기와 재시도까지 포함한다.

```python
import os
from pathlib import Path
from modu_line import Client

line = Client(os.environ["MODU_INFER_URL"], os.environ["MODU_LINE_KEY"],
              certificate="/etc/modu/site-ca.pem", timeout=8, retries=1)
result = line.inspect_file(Path("part-417.jpg"), request_id="batch7-part417")
# 메모리 사진은 line.inspect_bytes(data, "part-417.jpg", request_id="batch7-part417")
print(result.verdict, result.reasons, result.regions, result.decision_id)
```

```csharp
using Modu.Line;
using var line = new Client(new Uri(url), key, certificate: caPath, timeout: 8, retries: 1);
var result = await line.InspectBytesAsync(cameraBytes, "part-417.jpg", requestId: "batch7-part417");
// 파일은 await line.InspectFileAsync(path, requestId: "batch7-part417")
Console.WriteLine($"{result.Verdict} {result.DecisionId}");
```

SDK는 호출마다 새 요청 키를 만들고 그 호출의 모든 재시도에 같은 키를 쓴다. 라인 PC가 재시작 후에도 동일한 검사를 재전송하려면 요청 키를 부품과 함께 저장한다. 프로젝트 안에서 키를 재사용할 때 모델, 파일 이름, 사진 바이트, 추론 제한이 같아야 한다. 완료된 요청은 원래 결정을 돌려주고 조건이 다르면 HTTP 409이다. 아직 확정되지 않은 키는 HTTP 503이다. 접수 직후 서버가 강제 종료되어 확정 기록이 없으면 그 키는 계속 보류된다. 이 부품은 재검으로 보내고 운영자가 이력을 대조한다. 키는 1~128자의 영문자·숫자 또는 `._:-`이다. 키를 회수하면 과거 요청 재전송도 인증 단계에서 거부된다.

.NET 8에서 `dotnet run --project integrations/dotnet/Checks`로 실패 처리·동일 키 재시도·응답 확인을 시험한다. C++ 예제는 C++17, libcurl, nlohmann/json, OpenSSL 헤더를 사용한다. 예를 들어 `c++ -std=c++17 integrations/cpp/inspect.cpp -lcurl -lcrypto -o inspect`로 빌드한 뒤 `./inspect "$MODU_INFER_URL" part-417.jpg batch7-part417`를 실행한다. 키와 CA는 MODU_LINE_KEY, MODU_LINE_CA에서 읽는다. 종료 코드 0은 유효한 결정 JSON을 받았다는 뜻이므로 반드시 verdict 값을 읽는다.

## 현장 시운전 체크리스트

- [ ] 설비 정지 상태에서 장치 번호·주소 기점·배열 길이·바이트 순서·시간 설정을 대조한다.
- [ ] 좁은 펄스 대신 확인 응답까지 트리거가 유지되는지, 이전 트리거가 남아 있을 때 재기동하면 해당 부품이 재검으로 향하는지 확인한다.
- [ ] 알려진 합격·불합격·재검 사진에 대해 PLC 물리 출력, 검사 대상 부품 번호, 포털 결정 ID를 한 건씩 대조한다.
- [ ] 카메라 지연·미발행, 키 회수, 잘못된 인증서, 추론 지연, 케이블 분리, PLC·게이트웨이 재부팅을 각각 시험한다. 배출 시점 이전에 재검이 확정되는지 측정한다.
- [ ] 번호 순환과 장비 재가동 뒤 같은 사진 이름에 이전 부품이 남지 않는지 확인한다.
- [ ] 실제 목표 택트에서 처리량, 최대 완료 지연, 압축 사진 크기, 배출기 반응 및 수동 재검 동선을 확인한 뒤 생산에 연결한다.

## 서버 검증 조건

- 개발 서버는 Ubuntu 22.04 x86_64였다. Python wheel을 빌드한 뒤 별도 설치 경로에서 import했다. C++17 예제는 서버의 libcurl 7.81과 libcrypto에 링크했고, 응답을 끊었다가 복구하는 HTTP 시험에서 같은 요청 키로 같은 사진을 다시 보낸 뒤 유효한 결정을 받았다. .NET SDK는 서버에 없어 C# 라이브러리와 검사는 빌드·실행하지 못했다.
- Modbus 양방향 역할과 OPC UA 서버를 실제 로컬 TCP 소켓으로 연결했다. 시뮬레이터가 트리거를 바꾸거나 연결을 끊고, 늦은 합격을 반환하거나 사진 오류를 발생시켰다. 합격 유지·재소비, 기한 초과 뒤 합격 전환이 없음을 검사했다. 라이선스 원문과 시험 버전은 통합 폴더에 기록했다.
- 설치 경로를 임시 디렉터리로 치환하여 `systemd-analyze --user verify`를 실행했다. 서버의 실제 사용자 systemd에서 일시 유닛으로 게이트웨이 프로세스를 띄워 Modbus로 대기 확인과 사진 누락(트리거 12, 검사 중 0, 재검 3, 오류 4)을 읽은 뒤 종료했다. 계정 로그인 전 자동 시작과 현장 재부팅은 시험하지 않았다.
- 장시간 시험은 PLC 트리거를 쓰기 직전부터 동일한 응답 번호와 완료 상태를 읽을 때까지의 왕복 시간을 측정한다. 매 부품마다 생성 JPEG 한 장을 폴더에 쓰고, 실제 라인 키로 POST한 뒤, 관리자의 결정 목록과 부품별 ID·결과 코드를 대조한다. 폴더 생성·트리거 전 대기 시간은 지연에 포함하지 않는다. 시뮬레이션은 단일 PLC·단일 게이트웨이이다. 생산 모델의 정확도, 현장 네트워크 지연 및 최대 택트는 측정 대상에서 제외했다.

개발 서버의 재현 명령은 다음과 같다. 시험 전용 저장소를 사용하며 카메라 원본과 운영 프로젝트가 필요하지 않다. `MODU_CPP_EXAMPLE`에 빌드한 예제의 절대 경로를 넣으면 같은 응답 유실 시험을 C++에도 적용한다.

```sh
"$VISION_AI_PYTHON" -m venv --system-site-packages "$TMPDIR/line-env"
"$TMPDIR/line-env/bin/pip" install -c integrations/gateway/constraints-linux-py313.txt -r integrations/gateway/requirements.txt
sh integrations/tests/server-test.sh -q integrations/tests backend/tests/test_line_inference.py --basetemp="$TMPDIR/release"
OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MODU_SOAK_TRAIN=1 MODU_SOAK_SECONDS=1200 \
  sh integrations/tests/server-test.sh -sq integrations/tests/test_soak.py --basetemp="$TMPDIR/model"
```

연동·라인 API 집중 시험 18건이 통과했다. Python API 유형과 웹 API 유형을 모두 재생성하고 두 생성기의 `--check`를 통과했다. 서버 오류나 응답 유실 때 같은 키를 재사용하는 경로, 진행 중인 동일 요청(503), 내용이 달라진 요청(409), 용도가 다른 모델의 반복 거부(422)를 확인했다.

### 2026-12-02 장시간 시험 결과

| 경과 | 트리거 | 결정 원장 | 누락 | 중복 | p50 | p95 | p99 | 최대 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1,201.93초 | 342 | 342 | 0 | 0 | 1.814초 | 4.790초 | 7.273초 | 10.278초 |

CPU 분류 모델, 생성 JPEG, 로컬 Modbus TCP, 20 ms 폴링에서 측정했다. 서버 추론 한도는 15초, 게이트웨이 기한은 20초, 하트비트 감시는 5초였다. 같은 개발 서버에서 다른 시험도 실행 중이었다. 원장의 342건은 모두 모델·정책 버전이 있는 재검(REVIEW)이었고 PLC도 전부 코드 3이었다. 합격을 주입한 통신 시뮬레이터에서는 정상 응답과 늦은 합격 폐기를 별도로 시험했다. 최대 지연은 기본 기한 7초보다 길었다. 실제 부품의 배출 기한이 짧다면 이 장시간 시험값으로 합격 배출을 승인할 수 없다.

예비 시험에서는 PLC 시뮬레이터가 응답 대기 중 하트비트를 갱신하지 않아 기한이 끝났고, 첫 모델 시험에서는 HTTP 제한이 게이트웨이 제한보다 짧아 원장에 기록된 결정을 제때 읽지 못했다. 위 표는 하트비트 갱신과 기한을 맞춘 뒤 처음부터 다시 실행한 결과이다.

### 백엔드 전체 회귀

코드 커밋 `dea2ec45`의 별도 서버 체크아웃에서 루트와 web의 `npm ci`를 끝내고 `bash scripts/rebuild/run_backend_tests.sh`를 실행했다. 실행 중 소스 동기화는 하지 않았다. CPU 전용 8개 샤드의 합계는 **5,496 통과, 60 건너뜀, 26 실패**, 경과 2,482초였다. 라인 API 시험은 이 실행에서 통과했다. 실패는 다른 학습·패키지 내보내기·런타임 프로세스·취소·기한 시험에 있었다. 일부 하위 프로세스가 60초 제한을 초과했다. 앞선 단일 프로세스 실행은 거부된 모델의 멱등 키 처리 결함을 발견해 312건 통과 시점에서 중단했으며 위 집계에서 제외했다.

실패한 노드 ID 26개만 새 pytest 임시 디렉터리에서 순차 재실행한 결과 **26 통과, 491.78초**였다. 전체 회귀 첫 실행의 실패 기록은 그대로 유지한다. 전체 스위트를 두 번째로 실행하지 않았다.
