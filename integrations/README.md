# 생산 라인 연동

[설치·주소표·시운전·오류 코드(설명서)](../docs/manual/line-connection.md) · [입회 시운전과 인쇄용 기록](../docs/manual/commissioning.md) · [검증 기록](../docs/rebuild/line-connection-2026-12-14.md)

| 경로 | 용도 |
|---|---|
| python | Python 3.11 이상 라인 PC용 SDK. `python -m pip install ./integrations/python` |
| dotnet/Modu.Line | .NET 8 클래스 라이브러리. 라인 PC 프로젝트에서 ProjectReference로 참조 |
| dotnet/Checks | .NET SDK 검사. `dotnet run --project integrations/dotnet/Checks` |
| cpp | libcurl 기반 C++17 단일 사진 검사 예제 |
| gateway | 독립 PLC 서비스, 점검 명령(`doctor.py`), TOML 예시, systemd 사용자 유닛, 해시 고정 잠금 파일. Modbus TCP, OPC UA(익명 또는 서명·암호화), MELSEC MC 3E(바이너리·ASCII), XGT FEnet, EtherNet/IP 명시적 메시지와 암시적 I/O(클래스 1 어댑터) |
| collector | 독립 카메라 수집기. GenICam(GenTL), RTSP, ONVIF 프로브, UVC. 이 버전은 어떤 카메라의 부품도 자동 합격하지 않음. 수집기는 판정하지 않고 게이트웨이의 스풀(라인 요청)과 감시 폴더 사본으로 넘김 |
| tests | PLC·카메라 시뮬레이터, 고장 주입, 독립 구현과의 바이트 대조, 측정·장시간 시험, 오프라인 설치·systemd·설명서 명령 시험 |
| [DEPENDENCIES.md](DEPENDENCIES.md) | 사용 파일별 의존성·라이선스 |

## Windows 라인 PC

Windows 10/11 x64의 [설치·설정·점검·제거](../docs/manual/line-connection.md#2-설치)는 관리자 권한의 Windows PowerShell 5.1과 모든 사용자용 일반 CPython 3.13 x64를 사용합니다. 설치 전에 빠른 시작을 끄고 PC를 다시 시작하십시오. `windows/install.ps1`이 해시를 고정한 휠로 오프라인 설치하고 게이트웨이와 수집기를 Windows 서비스로 등록합니다. `windows/uninstall.ps1`은 서비스를 중지하고 등록을 해제합니다. 검사 서버는 Linux에서 실행합니다. Windows 실기 검증은 [점검표](../docs/rebuild/line-windows.md)를 따르십시오.

- .NET 8 SDK로 `dotnet build integrations/dotnet/Checks -c Release -warnaserror`와 `dotnet run --project integrations/dotnet/Checks -c Release --no-build`를 실행합니다.
- C++ 예제는 x64용 MSVC 개발자 명령 프롬프트에서 빌드합니다. libcurl(CAINFO_BLOB을 지원하는 TLS 빌드), nlohmann/json, OpenSSL 헤더와 라이브러리를 준비하고 `INCLUDE`, `LIB`, `PATH`에 해당 폴더를 추가한 뒤 `cl /std:c++17 /EHsc /utf-8 integrations\cpp\inspect.cpp libcurl.lib libcrypto.lib`를 실행합니다. 동적 라이브러리는 같은 아키텍처를 사용합니다. CA 파일은 `MODU_LINE_CA`로 지정합니다.
- Windows 시험은 GitHub Actions에서 `Windows line PC`를 수동으로 실행합니다. Windows 서비스 등록 시험은 기존 설치가 없는 일회용 실행기에서만 실행합니다. 실행기는 빠른 시작 설정을 끄고 두 서비스의 가상 계정이 수정할 수 있는 보호된 시험 폴더를 준비합니다. 일반 사용자 임시 폴더에서는 NTFS 소유자·상위 경로 검사를 통과하지 못할 수 있습니다.

## C++·C# 예제 빌드 확인

`python -m scripts.rebuild.verify_examples --work <새 폴더> --include <헤더 폴더> --dotnet <dotnet 실행 파일>`이 두 예제를 빌드하고 동작을 확인합니다. 시스템에 아무것도 설치하지 않으며 컴파일러, 헤더(libcurl의 `curl/`, nlohmann/json의 `nlohmann/json.hpp`), .NET 8 SDK 경로를 인자로 받습니다. 공유 라이브러리에 버전 없는 링크(`libcurl.so`)가 없으면 `--curl-lib`로 파일을 지정합니다.

- C++: `-std=c++17 -Wall -Wextra -Werror`로 빌드한 뒤 127.0.0.1의 시험 수신기를 상대로 정상 결정, 불합격 전달, 사진 지문 불일치, 잘못된 결정 번호, 알 수 없는 판정, JSON이 아닌 응답, 503 뒤 같은 요청 키로 재전송, 401, 잘못된 요청 번호, 키 없음을 확인합니다. 실패는 모두 `재검`과 종료 코드 1이어야 합니다.
- C#: `Modu.Line`을 Release·경고를 오류로 빌드하고 `Checks`를 실행합니다.

2026년 12월 12일 개발 서버(Ubuntu 22.04, g++ 11.4, libcurl 7.81 헤더, nlohmann/json 3.10.5, OpenSSL 3, .NET SDK 8.0)에서 13개 단계를 모두 통과했습니다.

## 같은 요청 키로 다시 보낸 응답

서버는 같은 요청 키의 재전송에 처음 응답을 되풀이하지 않고 그 판정 기록의 현재 판정을 돌려줍니다. 처음 응답이 합격이었더라도 사람이 불합격으로 고친 뒤에는 `불합격`이 돌아옵니다. 처음 응답 뒤에 판정이 바뀐 응답에는 `changedAfterFirstReply`(`firstVerdict`, `firstReasons`)가 들어 있습니다. 판정한 사람과 시각, 판정 변경 이력은 응답에 담지 않습니다. 사람이 불합격을 되돌려도 기록은 모델의 자동 합격으로 돌아가지 않습니다. 앞서 다른 사람이 확정한 판정이 있으면 그 판정이, 없으면 `재검`이 재전송의 응답입니다. 자동 합격이 답으로 남아 있는 기록도 다른 검사에서 같은 사진에 사람이 내린 판정이 이를 부정하면 재전송의 응답은 `재검`(사유 `conflicting_decisions`)입니다. 아무도 고치지 않은 자동 합격의 재전송도 같습니다. 두 경우 모두 서버는 그 판정 기록을 `재검`으로 바꾸고 `line_pass_withdrawn` 알림을 보내며, 사람이 그 기록을 확정할 때까지 재전송의 응답은 `재검`입니다. 변화 감지가 자동 합격을 보류한 뒤 담당자가 그 전의 합격을 다시 확인하도록 보낸 기록도 `재검`(사유 `drift_recheck`)입니다. 사람의 합격을 이어받은 `합격`은 그 판정이 바뀐 뒤 재전송하면 `재검`(사유 `source_decision_changed`)이고, 서버는 그 판정 기록을 `재검`으로 바꾼 뒤 운영 알림 `line_pass_withdrawn`(`decisionId`, `name`, `partId`, `reason`)을 보냅니다.

- 합격 응답에 모델 번호(`modelId`)나 판정 기준(`policyVersion`)이 없으면 Python SDK는 재검(사유 `answer_incomplete`)을 돌려줍니다. `Decision.decision_id`는 그대로입니다.
- 응답의 `partId`는 서버가 그 요청 키로 저장한 부품 번호입니다. 처음 응답과 재전송에 똑같이 들어 있고, 부품 번호 없이 보낸 요청은 null입니다. Python SDK(`inspect_bytes`, `inspect_file`의 `part_id`)는 이 값이 보낸 번호와 같을 때만 합격을 돌려주고 `Decision.part_id`에 담습니다. 다르거나 없으면 `재검`(사유 `part_unverified`, `decision_id`는 유지)을 돌려줍니다. 부품 번호를 보내지 않았는데 응답에 번호가 있어도 같습니다. 불합격과 재검은 대조하지 않고 그대로 돌려줍니다. 게이트웨이는 SDK의 결과에서 합격의 `part_id`가 트리거 번호와 같은지 한 번 더 확인합니다. .NET 라이브러리와 C++ 예제는 부품 번호를 보내지 않으므로 바뀌지 않았습니다.
- Python SDK, .NET 라이브러리, C++ 예제는 그 밖에 응답의 `verdict`, `decisionId`, `photoHash`, `reasons`, `regions`만 읽으므로 재전송에서도 현재 판정을 그대로 돌려줍니다. `changedAfterFirstReply`는 읽지 않습니다. 처음 응답으로 이미 배출했는지 확인해야 하는 장비는 응답 본문에서 이 항목을 직접 확인하십시오.
- 처음에 합격으로 답한 요청의 판정 기록을 찾을 수 없으면 HTTP 409 `decision_record_missing`이 오고, 세 구현 모두 `재검`으로 처리합니다.
- [설명서: 같은 요청 키로 다시 보낼 때](../docs/manual/line-connection.md#64-같은-요청-키로-다시-보낼-때)

## 서버 없이 판정하는 장치

라인 예제는 서버에 사진을 보내 판정을 받습니다. 서버 없이 장치에서 판정하려면 `운영` → `모델` → `모델 패키지`를 내려받아 `predict.py`를 씁니다. ONNX Runtime을 설치할 수 있는 Python 3.10 이상 장치라면 같은 그래프와 판정 기준으로 판정하며, 서버 원장을 조회할 수 없으므로 합격 후보는 모두 재검으로 나옵니다. ARM 장치(예: NVIDIA Jetson)는 그 장치용 ONNX Runtime 배포본을 설치하십시오. 가속 실행(OpenVINO, TensorRT)은 그 장치에서 `python predict.py --check <실행 방식> <사진 폴더>`를 통과한 뒤에만 `--runtime`으로 쓰입니다. ARM·Jetson 장치에서의 실행은 개발 환경에서 확인하지 못했습니다.


## 입회 시운전 예행 연습

현장에서는 [시운전 설명서](../docs/manual/commissioning.md)에 따라 PLC 담당자가 `gateway/commission.st`를 설비에 맞게 옮깁니다. `gateway/commission.py`는 실제 수집기와 게이트웨이 서비스를 제어합니다. 점검 영역과 생산 영역을 분리하고 생산을 중지한 경우에만 실행하십시오.

개발 환경에서는 같은 순서를 다음과 같이 재현할 수 있습니다. 게이트웨이와 수집기의 의존성, pytest를 설치한 시험용 가상 환경에서 실행하십시오. 브로커 시험에 필요한 amqtt와 그 의존성은 휠 해시로 고정한 시험 잠금 파일로 설치합니다(Windows는 `tests/constraints-windows-py313.txt`).

```sh
python -m pip install --only-binary=:all: --require-hashes -r integrations/tests/constraints-linux-py313.txt
export PYTHONPATH=integrations/python:integrations/gateway:integrations/collector:integrations/tests
export MODU_COMMISSION_SAMPLE="$(mktemp -d)/sample"
python -m pytest -q integrations/tests/test_commission.py
```

모의 PLC 8개 방식에서 별도 프로세스로 게이트웨이를 실행합니다. 모의 카메라가 보낸 합성 JPEG는 실제 수집기의 판독기를 거칩니다. MQTT 시험은 로컬 TLS 브로커와 구독자를 띄우고, 위 변수에 지정한 새 폴더에 모의 장치용 `commission.md`와 `commission.html`을 남깁니다. 시험에서는 운영체제의 서비스 관리자 대신 시험용 프로세스와 수집기를 정지·재시작합니다. 검사 서버의 응답은 미리 지정한 값입니다. 이 결과로 실물 설비 성능을 판단할 수 없습니다.
