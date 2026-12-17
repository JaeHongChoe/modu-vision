# 생산 라인 연동

[설치·주소표·시운전·오류 코드(설명서)](../docs/manual/line-connection.md) · [검증 기록](../docs/rebuild/line-connection-2026-12-14.md)

| 경로 | 용도 |
|---|---|
| python | Python 3.11 이상 라인 PC용 SDK. `python -m pip install ./integrations/python` |
| dotnet/Modu.Line | .NET 8 클래스 라이브러리. 라인 PC 프로젝트에서 ProjectReference로 참조 |
| dotnet/Checks | .NET SDK 검사. `dotnet run --project integrations/dotnet/Checks` |
| cpp | libcurl 기반 C++17 단일 사진 검사 예제 |
| gateway | 독립 PLC 서비스, 점검 명령(`doctor.py`), TOML 예시, systemd 사용자 유닛, 해시 고정 잠금 파일. Modbus TCP, OPC UA(익명 또는 서명·암호화), MELSEC MC 3E(바이너리·ASCII), XGT FEnet, EtherNet/IP 명시적 메시지와 암시적 I/O(클래스 1 어댑터) |
| collector | 독립 카메라 수집기. GenICam(GenTL), RTSP, ONVIF 프로브, UVC. 판정하지 않고 게이트웨이의 스풀(라인 요청)과 감시 폴더 사본으로 넘김 |
| tests | PLC·카메라 시뮬레이터, 고장 주입, 독립 구현과의 바이트 대조, 측정·장시간 시험, 오프라인 설치·systemd·설명서 명령 시험 |
| [DEPENDENCIES.md](DEPENDENCIES.md) | 사용 파일별 의존성·라이선스 |

## C++·C# 예제 빌드 확인

`python -m scripts.rebuild.verify_examples --work <새 폴더> --include <헤더 폴더> --dotnet <dotnet 실행 파일>`이 두 예제를 빌드하고 동작을 확인합니다. 시스템에 아무것도 설치하지 않으며 컴파일러, 헤더(libcurl의 `curl/`, nlohmann/json의 `nlohmann/json.hpp`), .NET 8 SDK 경로를 인자로 받습니다. 공유 라이브러리에 버전 없는 링크(`libcurl.so`)가 없으면 `--curl-lib`로 파일을 지정합니다.

- C++: `-std=c++17 -Wall -Wextra -Werror`로 빌드한 뒤 127.0.0.1의 시험 수신기를 상대로 정상 결정, 불합격 전달, 사진 지문 불일치, 잘못된 결정 번호, 알 수 없는 판정, JSON이 아닌 응답, 503 뒤 같은 요청 키로 재전송, 401, 잘못된 요청 번호, 키 없음을 확인합니다. 실패는 모두 `재검`과 종료 코드 1이어야 합니다.
- C#: `Modu.Line`을 Release·경고를 오류로 빌드하고 `Checks`를 실행합니다.

2026년 12월 12일 개발 서버(Ubuntu 22.04, g++ 11.4, libcurl 7.81 헤더, nlohmann/json 3.10.5, OpenSSL 3, .NET SDK 8.0)에서 13개 단계를 모두 통과했습니다.

## 서버 없이 판정하는 장치

라인 예제는 서버에 사진을 보내 판정을 받습니다. 서버 없이 장치에서 판정하려면 `운영` → `모델` → `모델 패키지`를 내려받아 `predict.py`를 씁니다. ONNX Runtime을 설치할 수 있는 Python 3.10 이상 장치라면 같은 그래프와 판정 기준으로 판정하며, 서버 원장을 조회할 수 없으므로 합격 후보는 모두 재검으로 나옵니다. ARM 장치(예: NVIDIA Jetson)는 그 장치용 ONNX Runtime 배포본을 설치하십시오. 가속 실행(OpenVINO, TensorRT)은 그 장치에서 `python predict.py --check <실행 방식> <사진 폴더>`를 통과한 뒤에만 `--runtime`으로 쓰입니다. ARM·Jetson 장치에서의 실행은 개발 환경에서 확인하지 못했습니다.
