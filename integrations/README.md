# 생산 라인 연동

[설치·배선·주소표·시운전·검증 결과](../docs/rebuild/line-gateway.md)

| 경로 | 용도 |
|---|---|
| python | Python 3.11 이상 라인 PC용 SDK. `python -m pip install ./integrations/python` |
| dotnet/Modu.Line | .NET 8 클래스 라이브러리. 라인 PC 프로젝트에서 ProjectReference로 참조 |
| dotnet/Checks | .NET SDK 검사. `dotnet run --project integrations/dotnet/Checks` |
| cpp | libcurl 기반 C++17 단일 사진 검사 예제 |
| gateway | 독립 PLC 서비스, TOML 예시 및 systemd 사용자 유닛 |
| tests | TCP 시뮬레이터, SDK 거부·재시도, 공개 HTTP API 장시간 시험 |
| [DEPENDENCIES.md](DEPENDENCIES.md) | 사용 파일별 의존성·라이선스 |
