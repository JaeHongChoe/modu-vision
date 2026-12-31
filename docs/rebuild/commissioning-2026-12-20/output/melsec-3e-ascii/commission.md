# 라인 시운전 기록

모의 장치 시험 · 실물 검증 전

## 시험 조건

| 항목 | 기록 |
|---|---|
| 종합 | 통과 |
| 시작 시각 (UTC) | 2026-12-20T02:19:05+00:00 |
| 실행 환경 | Linux · Python 3.13.18 |
| PLC 통신 / 점검 연결 | melsec-3e-ascii / melsec-3e-ascii |
| 카메라 / 부품 코드 | genicam / photo |
| 부품 기한 / 하트비트 감시 | 5 s / 0.65 s |
| 설치 버전 | pymodbus 3.11.4 · asyncua 1.1.8 · zxing-cpp 3.0.0 · paho-mqtt 2.1.0 · pillow 13.0.0 |
| 시운전 실행 번호 | 1a89f3f20f9b8519 |
| 전체 소요 시간 | 37.5 s |
| 카메라 시각 확인 | 10회 |
| 트리거부터 결과까지 (3/3건) | 중앙값 1367.7 ms　·　95백분위수 1369.1 ms　·　최대 1369.1 ms |

## 단계별 결과

| 항목 | 확인 | 관찰 내용 | 시간 (ms) |
|---|---|---|---|
| 사전 점검 | 통과 | 세부 점검 내역 참조 | 59.7 |
| 서버 시운전 기간과 게이트웨이 시운전 모드 | 통과 | 서버 시운전 기간 열림 · 게이트웨이 시운전 모드 · 실행 번호 1a89f3f20f9b8519 | 357.8 |
| 시운전 허가와 대기 확인 | 통과 | PLC 스캔과 양쪽 하트비트 확인 | 9442.6 |
| 기준 부품 1 · 합격 | 통과 | 합격 · 상태 워드 1 / 0 / 1 / 0 · 결정 ID와 결과·오류 워드 일치 · 모델 job_d130e3800b8042c493f3269dc52e6ad6 · 모델 버전 2026-12-20T02:12:50.249Z · 판정 기준 b7cac594728f3e1671180856e3dd1fd1b2afc7da4a771e0db9354a3f8e9018d7 | 1369.1 |
| 기준 부품 2 · 불합격 | 통과 | 불합격 · 상태 워드 2 / 0 / 2 / 0 · 결정 ID와 결과·오류 워드 일치 · 모델 job_d130e3800b8042c493f3269dc52e6ad6 · 모델 버전 2026-12-20T02:12:50.249Z · 판정 기준 b7cac594728f3e1671180856e3dd1fd1b2afc7da4a771e0db9354a3f8e9018d7 | 1367.7 |
| 기준 부품 3 · 재검 | 통과 | 재검 · 상태 워드 3 / 0 / 3 / 0 · 결정 ID와 결과·오류 워드 일치 · 모델 job_d130e3800b8042c493f3269dc52e6ad6 · 모델 버전 2026-12-20T02:12:50.249Z · 판정 기준 b7cac594728f3e1671180856e3dd1fd1b2afc7da4a771e0db9354a3f8e9018d7 | 1357.1 |
| PLC 하트비트 중단 | 통과 | 검사 중 확인 후 준비 안 됨 · 상태 워드 0 / 0 / 3 / 1 · 결과·오류 워드 일치 | 915.3 |
| 검사 중 게이트웨이 재시작 | 통과 | 검사 중 확인 후 재검 · 상태 워드 5 / 0 / 3 / 2 · 결과·오류 워드 일치 · 카메라 작동 중 재검사 없음 | 6458.2 |
| 코드를 읽을 수 없는 부품 | 통과 | 재검 · 상태 워드 6 / 0 / 3 / 0 · 결정 ID와 결과·오류 워드 일치 · 모델 job_d130e3800b8042c493f3269dc52e6ad6 · 모델 버전 2026-12-20T02:12:50.249Z · 판정 기준 b7cac594728f3e1671180856e3dd1fd1b2afc7da4a771e0db9354a3f8e9018d7 | 1385.5 |
| MQTT 수신 대조 | 통과 | 시운전 주제에서 PLC와 4건 일치 · 운영 주제 발행 없음 · QoS 1 · 구독 및 대조 시간 | 3.1 |
| 서비스와 대기 상태 복구 | 통과 | 트리거 0 · 대기 확인 · 게이트웨이 운영 모드 복귀 · 설정 유지 | 411.0 |

## 사전 점검 내역

| 점검 항목 | 확인 |
|---|---|
| 설정 | 통과 |
| 키 파일 | 통과 |
| 인증서 | 통과 |
| 라인 키 | 통과 |
| 시각 | 통과 |
| PLC | 통과 |
| 스풀 | 통과 |
| 카메라 | 통과 |
| 부품 코드 | 통과 |
| MQTT 연결 | 통과 |

## 시험하지 않은 항목

| 번호 | 항목 |
|---|---|
| 1 | 정상 운전 프로그램이 결과·오류 워드와 응답 번호를 처리하는 방식. 시운전은 시운전 전용 PLC 프로그램으로 진행하므로, 정상 운전 프로그램이 오류가 0이 아닌 결과와 응답 번호가 다른 결과를 합격으로 보지 않는지는 따로 확인해야 합니다. |
| 2 | 실제 배출·분류 동작 |
| 3 | 한 부품에서 서로 다른 부품 코드가 읽히는 경우와 한 부품의 사진 두 장 |
| 4 | 검사 서버 중단과 응답 지연 |
| 5 | 통신선 단선과 PLC 전원 차단 |
| 6 | 하드웨어 트리거 신호의 펄스 폭과 카메라 입력의 최소 펄스 폭 |

## 설정과 실행 파일

| 파일 | SHA-256 |
|---|---|
| site.toml | c240b8076065034b3444434821a6d930956be92774207e4789d80ebae00b1a7b |
| camera.toml | 3aff6f056445e6679068b1f8069a5f86e7261dd584eae41496ee5b74b95915c8 |
| commission.toml | a2b3c2ebff09b773fc62983b40984adfd7602ae9d21dee6833f789ca9b973488 |
| gateway/commission.py | be1caecca854368cb58bf35c084134babc785d39795f0caec3c788027735f4fa |
| gateway/commission_io.py | d1b62b5d023e0e11a4630db96f6f8c7ee20e0df650241a425bb313e266213b1b |
| gateway/commission_report.py | f06b0bcf64115be91e124e8b29f2533eebf665840cab19e09a5fd6fb18607213 |
| gateway/doctor.py | 58fe7e9e0b349acae8e3fcf0fba6ad9d851f9cbf76fe66061d9e748159a08ce8 |
| gateway/enip.py | 070cb570dd2165769109e635db7ae1bd44c0f15da959a125d1b4a8e8aa4fd5df |
| gateway/enip_io.py | 7c661f57b4a29deb09ce1f457fab9248dbf840a74934543da9a33b65d4dd7395 |
| gateway/families.py | a94efc4b26d17eab30263abea8362fa307c8a603089c9a0f3c5905566c1186c8 |
| gateway/gateway.py | 2ce084d96fe88614d8b717d74069c1f123a70359b4c2082c3499e86cc5d478a7 |
| gateway/line_platform.py | 134f268b32c410c258855f8717e797ff1b3fe273ba7e67d37fba600feb10b117 |
| gateway/melsec.py | 5aff6dfc4123e8ccdd6e98fae0ec5600ca5d41facfc7bd6c9a29d3dd6f415e33 |
| gateway/mqtt_output.py | 7da9d8ab50ec468efeae14382aef57528b314151d9ffa9192aca90abbed2792f |
| gateway/protocols.py | d9e19968c77baa474830a48a0e3bb297806b6844b8fd13c81d2cb70d7a3a1700 |
| gateway/windows_service.py | fc44a8ffb1e68edf5b75666bab0aef10b8ff8fd4e55afe05defdb44d939428bd |
| gateway/xgt.py | a326cf69b0a81ebf68eec36b8a1a310e15e16a88d2edeed28d64179340a4923c |
| collector/__init__.py | 83cc8ba8c6e4b424f3717ea6848664ebdcdea9016f63e95cb63104bf4c0fe5cf |
| collector/collector.py | ed9de5f568d9abea5f1e8d46e962d6363eec172b63f7a61c4e4bf4e5777c51b9 |
| collector/part_code.py | 7e94841944854686b2ee085b3bf5f1c10b8495719737e858080c37ddc0921c88 |
| collector/pixels.py | d8b26d1bcfaa0f78de982b9305ced8538b4370531f9c018e4d3b6192cc8e769d |
| collector/sources.py | e1c52b1ed37f2555f1a045d54f1002284e30f767e4b7eaf4bbff5da60ce8d889 |
| modu_line/__init__.py | 2353f12f4180f7c167d8948d1226db98672978438cb5c3336b6d28ba8cde3472 |

시간은 시운전 요청부터 PLC에서 결과를 읽을 때까지 측정했습니다. 통계는 기준 부품만 포함합니다. 상태 워드 순서는 응답 번호 / 검사 중 / 결과 / 오류입니다. 시운전 기록만으로 자동 합격이나 출하를 승인하지 마십시오.

## 입회 확인

PLC 기종 / 펌웨어 ______________________________

카메라 기종 / 펌웨어 ___________________________

설비 담당자 ____________________　날짜 ____________

품질 담당자 ____________________　날짜 ____________

입회자 ________________________　날짜 ____________
